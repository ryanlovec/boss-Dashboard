"""真实无头浏览器配合本地合成报表。所有页面和下载请求均在导航前拦截。"""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import pytest

from boss_dashboard import portal_browser as browser


START = datetime.fromisoformat("2026-05-01T21:00:30+08:00").timestamp()
END = START + 120
LIST = "https://compass.jinritemai.com/test/history"
DETAIL = "https://compass.jinritemai.com/test/detail/2"
REPORT = "https://qianchuan.jinritemai.com/test/report?aavid=42"
CSV = "https://qianchuan.jinritemai.com/test/report.csv"


@pytest.fixture(scope="module")
def chromium():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as engine:
        return Path(engine.chromium.executable_path).is_file()


@asynccontextmanager
async def local_site(tmp_path, chromium, pages, visited):
    async def respond(route):
        url = route.request.url
        visited.append(url)
        if url not in pages:
            await route.abort()
        elif url == CSV:
            await route.fulfill(body=pages[url].encode("utf-8-sig"), content_type="text/csv",
                                headers={"Content-Disposition": 'attachment; filename="report.csv"'})
        else:
            await route.fulfill(body=pages[url], content_type="text/html; charset=utf-8")

    if chromium:
        (tmp_path / ".engine").write_text("chromium")
    try:
        async with browser.profile(tmp_path, visible=False) as context:
            await context.route("**/*", respond)
            yield context
    except ValueError as exc:
        if not chromium and "无法启动专用浏览器" in str(exc):
            pytest.skip("未安装 Chrome 或 Playwright Chromium")
        raise


def test_persistent_login_and_visible_live_detail(tmp_path, chromium):
    pages = {
        LIST: """
            <h1>历史直播</h1><table>
              <tr><th>开播时间</th><th>抖音号</th><th>操作</th></tr>
              <tr><td>2026-05-01 20:00</td><td>甲</td><td><a href="/wrong">详情</a></td></tr>
              <tr><td>2026-05-01 21:00</td><td>甲</td><td><a target="_blank" href="/test/detail/2">直播详情</a></td></tr>
            </table>
            <script>if (!localStorage.getItem("testLogin")) document.body.innerText = "扫码登录";</script>
        """,
        DETAIL: """
            <h1>分钟明细</h1>
            <table><tr><th>分钟</th><th>在线人数</th><th>进入</th></tr></table>
            <table>
              <tr><td>0</td><td>23</td><td>2</td></tr>
              <tr hidden><td>1</td><td>999</td><td>99</td></tr>
              <tr><td>1</td><td>31</td><td>8</td></tr>
              <tr><td>2</td><td>37</td><td>6</td></tr>
            </table>
        """,
    }
    visited = []

    async def run():
        async with local_site(tmp_path, chromium, pages, visited) as context:
            page = context.pages[0]
            await page.goto(LIST)
            with pytest.raises(browser.LoginRequired):
                await browser.binding(context, "douyin")
            await page.evaluate("localStorage.setItem('testLogin', '1')")
            await page.reload()
            bound = await browser.binding(context, "douyin")
            assert bound == LIST

        async with local_site(tmp_path, chromium, pages, visited) as context:
            page = context.pages[0]
            await page.goto(bound)
            rows = await browser.collect_page(page, "douyin", START, END, "甲")
            # 开播 30 秒后开始录制，分钟数相对真正的开播时刻。
            assert rows == [dict(time=START + 30, online=31, entered=8),
                            dict(time=START + 90, online=37, entered=6)]
            assert visited.count(DETAIL) == 1
            assert all(url in pages for url in visited)

    asyncio.run(run())


def test_direct_report_download_and_filter(tmp_path, chromium):
    pages = {
        REPORT: '<h1>分时数据</h1><a href="/test/report.csv">导出数据</a>',
        CSV: ("统计时间,广告账户,消耗（元）,支付金额,整体成交金额\n"
              "2026-05-01 20:59,甲,88,88,88\n"
              "2026-05-01 21:01,甲一,99,99,99\n"
              "2026-05-01 21:01,甲,12.50,25,100\n"
              "2026-05-01 21:02,甲,4,0,120\n"),
    }
    visited = []

    async def run():
        async with local_site(tmp_path, chromium, pages, visited) as context:
            page = context.pages[0]
            await page.goto(REPORT)
            assert await browser.binding(context, "qianchuan") == REPORT
            rows = await browser.collect_page(page, "qianchuan", START, END, "甲")
            assert visited.count(CSV) == 1
            assert rows == [dict(time=START + 30, spend=12.5, ad_gmv=25),
                            dict(time=START + 90, spend=4, ad_gmv=0)]

    asyncio.run(run())


def test_stop_before_click_on_expired_login_ambiguous_room_or_wrong_host(tmp_path, chromium):
    wrong = "https://compass.jinritemai.com.invalid/test/history"
    history = """
        <h1>历史直播</h1><table>
          <tr><td>2026-05-01 21:00</td><td>甲</td><td><a href="/first">详情</a></td></tr>
          <tr><td>2026-05-01 21:00</td><td>乙</td><td><a href="/second">详情</a></td></tr>
        </table>
    """
    pages = {LIST: history, REPORT: '<h1>登录已过期</h1><a href="/test/report.csv">导出数据</a>', wrong: history}
    visited = []

    async def run():
        async with local_site(tmp_path, chromium, pages, visited) as context:
            page = context.pages[0]
            await page.goto(REPORT)
            with pytest.raises(browser.LoginRequired):
                await browser.collect_page(page, "qianchuan", START, END, "")
            await page.goto(LIST)
            with pytest.raises(ValueError, match="多场直播"):
                await browser.collect_page(page, "douyin", START, END, "")
            with pytest.raises(browser.ReportPending):
                await browser.collect_page(page, "douyin", START, END, "丙")
            await page.goto(wrong)
            with pytest.raises(ValueError, match="官方报表页"):
                await browser.binding(context, "douyin")
            with pytest.raises(browser.LoginRequired):
                await browser.collect_page(page, "douyin", START, END, "甲")
            assert visited == [REPORT, LIST, wrong]

    asyncio.run(run())
