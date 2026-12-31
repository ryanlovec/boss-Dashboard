"""只操作用户绑定的官方报表页面。凭据由独立浏览器配置保管。"""
from __future__ import annotations

import asyncio
import re
import tempfile
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .portal_table import parse_table, read_download
from .portal_chart import chart_rows

LABELS = {"douyin": "抖音后台", "qianchuan": "巨量千川"}
HOSTS = {
    "douyin": ("anchor.douyin.com", "liveservice.douyin.com", "compass.jinritemai.com",
               "creator.douyin.com"),
    "qianchuan": ("qianchuan.jinritemai.com", "qianchuan.oceanengine.com"),
}
CN = timezone(timedelta(hours=8))
LOGIN = re.compile("扫码登录|请先登录|登录已过期|重新登录|登录失效|短信登录|验证码登录|安全验证|拖动滑块|请完成验证")
DETAIL = re.compile(r"^(详情|查看详情|查看数据|数据详情|直播详情|数据分析|直播复盘|查看复盘|复盘|分析详情|大屏回放)$")
DOWNLOAD = re.compile(r"^(导出|导出数据|数据导出|导出明细|下载明细|下载数据|导出报表|下载报表|导出表格|下载表格|导出 ?Excel)$", re.I)
TIMESTAMP = re.compile(r"(?<!\d)(?:(20\d{2})[./年-])?(\d{1,2})[./月-](\d{1,2})日?\s+(\d{1,2}):(\d{2})(?::(\d{2}))?")


class LoginRequired(ValueError):
    pass


class ReportPending(ValueError):
    pass


def allowed(url: str, source: str) -> bool:
    loc = urlsplit(url)
    return loc.scheme == "https" and loc.netloc.lower() in HOSTS[source]


def stable_url(url: str, source: str) -> str:
    """只保存账户与视图选择项。拒绝固定场次、带日期过滤的页面及授权回跳。"""
    if not allowed(url, source):
        raise ValueError("请在专用窗口打开所选平台的官方报表页，再绑定当前页")
    loc = urlsplit(url)
    fragment = urlsplit(loc.fragment)
    for part in (loc, fragment):
        if (re.search(r"login|passport|authorize|callback|/detail/\d+|/room/\d+", part.path, re.I)
                or not re.fullmatch(r"[/\w.~!-]*", part.path)):
            raise ValueError("请绑定会更新的历史列表或分时数据页，不能绑定登录页或单场链接")
    def safe_query(part):
        keep = {}
        for k, v in parse_qsl(part.query):
            if k.lower() in ("roomid", "room_id", "live_id", "liveid", "date", "start_date", "end_date",
                             "starttime", "endtime", "start_time", "end_time"):
                raise ValueError("请返回直播列表并取消固定日期或场次筛选，再绑定")
            if k in ("aavid", "advertiser_id", "advertiserId", "account_id", "shop_id", "author_id",
                     "tab", "type", "mode", "pageType", "tabKey", "from_tab", "dimension", "granularity",
                     "dataType", "report_type", "activeKey", "scene", "role"):
                if re.fullmatch(r"[\w.-]{1,64}", v):
                    keep[k] = v
        return urlencode(keep)
    frag = urlunsplit(("", "", fragment.path, safe_query(fragment), ""))
    return urlunsplit(("https", loc.hostname, loc.path, safe_query(loc), frag))


@asynccontextmanager
async def profile(directory: Path, *, visible: bool):
    from playwright.async_api import Error, async_playwright
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    async with async_playwright() as engine:
        browser = engine.chromium
        # 同一资料目录始终使用同一种浏览器，禁止使用用户的日常 Chrome 配置。
        marker = directory / ".engine"
        channel = marker.read_text().strip() if marker.exists() else "chrome"
        async def launch(name):
            return await browser.launch_persistent_context(
                directory, channel=name, headless=not visible, chromium_sandbox=True,
                locale="zh-CN", timezone_id="Asia/Shanghai", accept_downloads=not visible,
                viewport={"width": 1460, "height": 980}, timeout=15000)
        try:
            try:
                context = await launch(channel)
            except Error:
                if marker.exists() or not Path(browser.executable_path).is_file():
                    raise
                channel = "chromium"
                context = await launch(channel)
        except Error:
            raise ValueError("无法启动专用浏览器，请安装 Google Chrome，关闭占用该配置的窗口后重试") from None
        try:
            marker.write_text(channel)
            context.set_default_timeout(6000)
            yield context
        finally:
            await context.close()


async def visible_page(context):
    for page in reversed(context.pages):
        if not page.is_closed() and await page.evaluate("document.visibilityState === 'visible'"):
            return page
    if len(context.pages) == 1:
        return context.pages[0]
    raise ValueError("请选中要绑定的报表标签页，保持窗口打开后再试")


async def check_page(page, source):
    if not allowed(page.url, source) or re.search(r"/(login|passport)(/|\?|$)", page.url, re.I):
        raise LoginRequired("请在后台取数中重新登录并绑定官方报表页")
    text = await page.locator("body").inner_text(timeout=5000)
    if LOGIN.search(text[:6000]):
        raise LoginRequired("平台要求重新登录或验证，请打开专用窗口手动完成")
    return text


async def binding(context, source):
    page = await visible_page(context)
    url = stable_url(page.url, source)
    text = await check_page(page, source)
    if not re.search(r"直播明细|直播记录|直播复盘|直播列表|直播场次|历史直播|开播时间|直播时间|分时数据|"
                     r"数据报表|统计时间|数据趋势|分钟|投流消耗|支付金额|直播间数据", text):
        raise ValueError("请先进入历史直播列表或分时数据页，等待报表出现后再绑定")
    return url


def live_time(text: str, start: float, end: float) -> float | None:
    """以北京时间匹配开播时间。中途开始录制时，还须有同场结束时刻佐证。"""
    origin = datetime.fromtimestamp(start, CN)
    stamps = []
    for match in TIMESTAMP.finditer(text):
        year, month, day, hour, minute, sec = match.groups()
        try:
            t = datetime(int(year or origin.year), int(month), int(day), int(hour), int(minute),
                         int(sec or 0), tzinfo=CN)
            if not year and (t - origin).days > 180:
                t = t.replace(year=t.year - 1)
        except ValueError:
            continue
        stamps.append(t.timestamp())
    if not stamps:
        return None
    t = stamps[0]
    if len(stamps) > 1 and stamps[1] < start:
        return None
    if start - 180 <= t <= start + 60:
        return t
    if len(stamps) > 1 and t < start < stamps[1] and abs(end - stamps[1]) <= 180:
        return t
    return None


async def detail_page(page, source, start, end, account):
    # 精确限制点击区域与文案。不按“列表第一场”猜测，不点击推广和投放控件。
    rows = page.locator("tr:visible, [role=row]:visible, .live-item:visible, .live-card:visible, "
                        ".record-item:visible, .arco-list-item:visible, .ant-list-item:visible")
    texts = await rows.all_inner_texts()
    options = []
    for i, text in enumerate(texts[:300]):
        stamp = live_time(text, start, end)
        if stamp is None:
            continue
        if account and not re.search(r"(?<![\w])@?" + re.escape(account.lstrip("@")) + r"(?![\w])", text, re.I):
            continue
        button = rows.nth(i).get_by_text(DETAIL)
        if await button.count() == 1:
            options.append((button, stamp, i, text))
    if len(options) > 1:
        raise ValueError("同一时段匹配到多场直播，请重新绑定并指定匹配账号")
    if not options:
        return page, None
    button, stamp, i, text = options[0]
    if await rows.nth(i).inner_text() != text:
        raise ReportPending("直播列表已更新，将重新匹配")
    before = list(page.context.pages)
    await button.click()
    await asyncio.sleep(1.2)
    opened = [p for p in page.context.pages if p not in before]
    if opened:
        page = opened[-1]
    await page.wait_for_load_state("domcontentloaded", timeout=12000)
    await check_page(page, source)
    return page, stamp


# 表头与表体可能分置在两个 table 中，例如使用固定表头的 Arco/Ant。
_GRID = """() => {
 const visible = e => e.getClientRects().length > 0;
 const cell = e => e.innerText.trim().slice(0, 240);
 const grids = [];
 let header = [];
 for (const table of document.querySelectorAll('table,[role=grid],[role=table]')) {
   if (!visible(table)) continue;
   const matrix = [];
   for (const row of table.querySelectorAll('tr,[role=row]')) {
     if (!visible(row)) continue;
     const cells = [...row.querySelectorAll('th,td,[role=cell],[role=columnheader],[role=gridcell]')];
     if (cells.length) matrix.push(cells.slice(0,100).map(cell));
     if (matrix.length > 10000) break;
   }
   if (!matrix.length) continue;
   if (matrix.length===1 && table.querySelector('th,[role=columnheader]')) header = matrix[0];
   else {
      if (!table.querySelector('th,[role=columnheader]') && header.length===matrix[0].length) matrix.unshift(header);
      grids.push(matrix);
      header=[];
   }
 }
 return grids;
}"""


async def _download(page, button):
    from playwright.async_api import TimeoutError
    try:
        async with page.expect_download(timeout=10000) as result:
            await button.click(timeout=4000)
        file = await result.value
    except TimeoutError:
        return []
    suffix = Path(file.suggested_filename).suffix.lower()
    if suffix not in (".xlsx", ".csv"):
        return []
    with tempfile.TemporaryDirectory(prefix="boss-report-") as tmp:
        dest = Path(tmp) / ("report" + suffix)
        await file.save_as(dest)
        return await asyncio.to_thread(read_download, dest)


async def _tables(page, source, start, end, stamp, account):
    def parse(matrix):
        return parse_table(matrix, source, start, end, live_start=stamp, match=account if stamp is None else "")

    await check_page(page, source)
    # 若页面明确存在下一页，优先取全量导出，避免只归档了第一页。
    buttons = page.get_by_text(DOWNLOAD)
    if await buttons.count() == 1 and await buttons.first.is_visible():
        matrix = await _download(page, buttons.first)
        if matrix:
            data = await asyncio.to_thread(parse, matrix)
            if data:
                return data
    page_rows = []
    previous = None
    for _ in range(50):
        await check_page(page, source)
        grids = await page.evaluate(_GRID)
        if grids == previous:
            raise ReportPending("分页尚未加载完成")
        previous = grids
        sets = [rows for grid in grids if (rows := await asyncio.to_thread(parse, grid))]
        if len(sets) > 1:
            raise ValueError("发现多个分时报表，无法确认口径，请绑定单个直播明细视图")
        if sets:
            page_rows.extend(sets[0])
        next_button = page.locator('[aria-label="下一页"]:visible,.ant-pagination-next:visible,'
                                   '.arco-pagination-item-next:visible')
        if await next_button.count() != 1:
            return page_rows
        nxt = next_button.first
        if await nxt.is_disabled() or "disabled" in (await nxt.get_attribute("class") or ""):
            return page_rows
        await nxt.click()
        await asyncio.sleep(0.8)
    raise ValueError("报表页数过多，请将报表范围缩小至单个直播间")


async def collect_page(page, source, start, end, account):
    text = await check_page(page, source)
    page, stamp = await detail_page(page, source, start, end, account)
    if stamp is None and re.search(r"开播时间|直播时间|历史直播|直播记录|直播场次", text):
        if await page.get_by_text(DETAIL).count():
            raise ReportPending("暂未匹配到同一开播时间和账号的直播明细")
    if stamp is not None:
        await asyncio.sleep(0.6)
    rows = await _tables(page, source, start, end, stamp, account)
    if rows:
        return rows
    # 只切换可见的只读报表标签，不使用网页给出的任意操作指令。
    for label in ("分时数据", "分钟明细", "分钟数据", "数据明细", "数据趋势"):
        tab = page.get_by_text(label, exact=True)
        if await tab.count() == 1 and await tab.is_visible():
            await tab.click()
            await asyncio.sleep(1)
            rows = await _tables(page, source, start, end, stamp, account)
            if rows:
                return rows
    if stamp is not None:
        await check_page(page, source)
        rows = await chart_rows(page, source, start, end, stamp)
        if rows:
            return rows
    raise ReportPending("未读到匹配本场的分时明细，可能仍在生成或页面仅提供汇总")


async def fetch(directory: Path, source: str, url: str, account: str, start: float, end: float):
    url = stable_url(url, source)
    async with profile(directory, visible=False) as context:
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=24000)
        # 等待前端框架渲染。空表或正在处理中的报表由持久队列稍后重访。
        from playwright.async_api import TimeoutError
        try:
            await page.locator("tr:visible, [role=row]:visible, canvas:visible, .live-item:visible, "
                               ".live-card:visible, .arco-list-item:visible").first.wait_for(timeout=8000)
        except TimeoutError:
            pass
        await asyncio.sleep(0.8)
        return await collect_page(page, source, start, end, account)
