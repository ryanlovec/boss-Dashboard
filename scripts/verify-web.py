"""独立的浏览器验收。用装有 Playwright 和 Chromium 的 Python 运行，服务使用项目 .venv。"""

import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import zipfile
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BRAND = "新天众梦AI主播蒸馏平台"
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
# 独立服务使用随机端口。关闭输入管道后让 host 清理工作线程及数据库。
SERVER = """
import asyncio, logging, sys
from pathlib import Path
from boss_dashboard.runtime import host
from boss_dashboard.db import Database

async def main():
    root = Path(sys.argv[1])
    db = Database(root / 'boss-dashboard.sqlite3')
    db.configure(codex_enabled=False, deepseek_enabled=False, monitoring=False)
    db.close()
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    server = asyncio.create_task(host(root, 0))
    await asyncio.to_thread(sys.stdin.read)
    server.cancel()
    await asyncio.gather(server, return_exceptions=True)

asyncio.run(main())
"""


@contextmanager
def serve(root):
    env = dict(os.environ, BOSS_DASHBOARD_CODEX_BIN=str(root / "disabled"), PYTHONUTF8="1")
    env.pop("BOSS_DASHBOARD_DOUYIN_COOKIE", None)
    with subprocess.Popen(
        [PYTHON, "-u", "-c", SERVER, root],
        cwd=ROOT,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        encoding="utf8",
    ) as child:
        try:
            address = re.search(r"http://127\.0\.0\.1:\d+", child.stdout.readline())
            if not address:
                raise RuntimeError("本机服务未能启动")
            # 长流程中播放器切换会断开旧请求，及时读取日志，避免管道写满阻塞事件循环。
            def read_output():
                for line in child.stdout:
                    if "ERROR" in line:
                        print(line.strip())
            threading.Thread(target=read_output, daemon=True).start()
            yield address.group()
        finally:
            child.stdin.close()
            child.wait(timeout=15)


def exercise_dimensions(page, url):
    def settings():
        return page.request.get(url + "/api/state").json()["settings"]

    initial = settings()
    commerce, defaults = initial["commerce_dimensions"], initial["default_dimensions"]
    assert len(commerce) == len(defaults) == 6 and commerce != defaults
    find = page.locator
    find('#nav [href="#review"]').click()
    editor = find("#radar [data-do=dimensions]")
    preset = find("#sheet [data-value=commerce]")
    reset = find("#sheet [data-value=defaults]")
    custom = find("#sheet [data-value=custom]")
    name = find("#sheet [name=name0]")
    submit = find("#sheet [type=submit]")
    editor.click()
    preset.click()
    expect(name).to_have_value(commerce[0]["name"])
    page.keyboard.press("Escape")
    assert settings()["dimensions"] == initial["dimensions"]
    editor.click()
    name.fill("自定义开场")
    preset.click()
    custom.click()
    expect(name).to_have_value("自定义开场")
    submit.click()
    expect(find("#sheet")).to_be_hidden()
    draft = settings()["dimensions"]
    assert draft[0]["name"] == "自定义开场"
    for button, dimensions in ((reset, defaults), (preset, commerce)):
        editor.click()
        button.click()
        expect(name).to_have_value(dimensions[0]["name"])
        expect(find("#sheet")).to_be_visible()
        submit.click()
        expect(find("#sheet")).to_be_hidden()
        assert settings()["dimensions"] == dimensions
    editor.click()
    custom.click()
    expect(name).to_have_value("自定义开场")
    page.keyboard.press("Escape")
    assert settings()["dimensions"] == commerce and settings()["custom_dimensions"] == draft
    find('#nav [href="#home"]').click()
    print("六维预设、取消、显式保存、还原自定义通过")


def exercise_commerce(page):
    find = page.locator
    expect(find("#radar .plot-heading")).to_contain_text("老板看台复盘 Skill · 电商六维")
    expect(find("#radar .plot-heading")).to_contain_text("0 / 6 项已评")
    expect(find(".skill-score")).to_have_count(0)
    expect(find("#commerce .figures b")).to_have_text(["200", "25", "12.5%", "3", "3", "¥147", "4", "¥40", "¥10"])
    items = page.get_by_role("table", name="商品明细").locator("tbody tr")
    expect(items).to_have_count(2)
    expect(items.filter(has_text="甲款").locator("td")).to_have_text(["甲款", "100", "20", "20%", "2", "1", "¥49"])
    minute = page.get_by_role("table", name="每分钟进出与原话").locator("tbody tr")
    expect(minute.locator("td")).to_have_text(["00:00:00", "24", "18", "+6", "20", "3", "¥147", "开场"])
    minute.get_by_role("button", name="开场").click()
    expect(find("video")).to_have_js_property("currentTime", 1)
    minute.get_by_role("button", name="00:00:00").click()
    expect(find("video")).to_have_js_property("currentTime", 0)
    desktop = page.viewport_size
    page.set_viewport_size({"width": 390, "height": 844})
    assert find("#view").evaluate("e => e.scrollWidth <= e.clientWidth")
    page.set_viewport_size(desktop)
    print("商品漏斗、投流配对、分钟进出与原话定位通过")


def exercise_coaching(page, url):
    # 直接使用前面上传的字幕和分时数据。这段录像只有 12 秒，没有完整的前后窗。
    coach = page.locator("#coach")
    search = coach.get_by_role("searchbox", name="搜索原话或动作")
    lines = coach.locator("[data-quote]")
    contrast = coach.locator(".coach-contrast")
    expect(lines.locator("span")).to_have_text(["开场", "商品展示"])
    search.fill("没有这句")
    expect(lines).to_have_count(0)
    expect(contrast).to_contain_text("没有匹配的原话")
    search.fill("商品")
    expect(lines).to_have_count(1)
    expect(lines).to_have_attribute("aria-pressed", "true")
    expect(contrast.locator("blockquote")).to_have_text("商品展示")
    expect(contrast).to_contain_text("不归因到单句")
    contrast.get_by_role("button", name="回看 00:00:05").click()
    expect(page.locator("video")).to_have_js_property("currentTime", 5)
    search.clear()
    lines.first.click()
    expect(contrast.locator("blockquote")).to_have_text("开场")
    for span in ("30", "120", "60"):
        with page.expect_response(url + "/api/sessions/1/coaching?span=" + span) as response:
            coach.get_by_label("逐句对照时间").select_option(span)
        assert response.value.ok and response.value.json()["span"] == int(span)
        expect(lines).to_have_count(2)
        expect(contrast).to_contain_text("缺少完整前后对照")
    for label, text in (("话术四榜", "暂无可比较的正向变化"), ("成长与榜样", "尚无有效评分"),
                        ("下场训练", "下场验证"), ("预筛用量", "本场未启用 DeepSeek 预筛"),
                        ("原话对照", "2 句")):
        tab = coach.get_by_role("button", name=label, exact=True)
        tab.click()
        expect(tab).to_have_attribute("aria-pressed", "true")
        expect(coach.locator(".coach-content")).to_contain_text(text)
        if label == "话术四榜":
            expect(coach.locator(".ranking-grid h3")).to_contain_text(["引流", "留人", "互动", "成交"])
        if label == "下场训练":
            expect(coach.locator(".coach-drill blockquote").first).to_contain_text("试讲")
    print("逐句搜索、原片回看、三个对照窗口和五个复盘标签通过")


def exercise_progress(page):
    # 页面接收模拟的在途状态，验证实际 SVG 绘制、动画变化及减少动态效果设置。
    panel = page.locator("#review-processing .analysis-live")
    expect(panel).to_be_visible()
    expect(panel).to_have_attribute("data-active", "true")
    expect(panel.get_by_role("status")).to_contain_text("已完成 1 / 3")
    expect(panel.locator("li.now")).to_have_text("Codex 复盘")
    expect(panel.locator("li.past")).to_have_count(6)
    expect(panel.locator("svg .wave line")).to_have_count(11)
    rotor = panel.locator("svg .rotor")
    expect(rotor).to_have_css("animation-name", "scan-spin")
    expect(panel.locator(".scan-stroke")).to_have_css("animation-name", "scan-trace")
    expect(panel.locator(".wave line").first).to_have_css("animation-name", "scan-wave")
    initial = rotor.evaluate("el => getComputedStyle(el).transform")
    page.wait_for_function("t => getComputedStyle(document.querySelector('.analysis-live .rotor')).transform !== t",
                           arg=initial)
    page.emulate_media(reduced_motion="reduce")
    expect(rotor).to_have_css("animation-name", "none")
    assert panel.evaluate("el => el.getAnimations({subtree:true}).length") == 0
    page.emulate_media(reduced_motion="no-preference")
    print("模拟复盘状态的实际进度、SVG 旋转、描边、波形与减少动态效果通过")


def exercise_report_fixture(page, url, details):
    # 模拟不完整和完整的模型响应，只替换浏览器读到的场次详情，未调用模型。
    report = details["report"]
    report.update(source="Codex", findings=[
        dict(kind="高光", category="开场", time=1, quote="开场", observation="开场直入主题"),
        dict(kind="改进", category="讲品", time=5, quote="商品展示", suggestion="补充具体用途"),
    ])
    for d in report["radar"][:5]:
        d["score"] = 80
    report["skill"].update(score=None, rated=5)
    archive = url + "/api/sessions/1"
    page.emulate_media(reduced_motion="no-preference")
    waiting = page.locator("#review-processing .analysis-live")
    expect(waiting).to_have_attribute("data-active", "false")
    expect(waiting.locator(".rotor")).to_have_css("animation-name", "none")
    details["session"]["processing"].update(active=True, detail="Codex 正在复盘第 2 批，共 3 批", done=1, total=3)
    page.route(archive, lambda route: route.fulfill(json=details))
    page.reload()
    exercise_progress(page)
    find = page.locator
    expect(find("#radar .plot-heading")).to_contain_text("5 / 6 项已评")
    expect(find(".skill-score")).to_have_count(0)
    expect(find("#report h3")).to_contain_text(["话术高光", "改进建议"])
    expect(find("#report .advice")).to_contain_text("补充具体用途")
    find("#report .finding").filter(has_text="商品展示").get_by_role("button").click()
    expect(find("video")).to_have_js_property("currentTime", 5)
    for axis, score in zip(report["radar"], [90, 80, 64, 76, 86, 84]):
        axis["score"] = score
    report["skill"].update(score=80, rated=6)
    details["session"]["processing"] = None
    page.reload()
    expect(find(".skill-score")).to_have_text("总分 80 / 100")
    expect(find("#radar .score-shape")).to_have_count(1)
    expect(find("#radar .weak button.active")).to_contain_text("64")
    find("#radar .strong button").click()
    expect(find("#radar .axis-title b")).to_have_text("90")
    find('#radar [data-axis="0"]').press("ArrowRight")
    expect(find("#radar .axis-title b")).to_have_text("80")
    assert find("#radar .radar-beam").evaluate("e=>getComputedStyle(e).transform!=='none'")
    expect(waiting).to_have_count(0)
    page.unroute(archive)
    print("模拟报告的待评、六维总分、高光、改进和证据跳转通过")


def exercise_weekly(page):
    find = page.locator
    find('#nav [href="#team"]').click()
    for days in ("7", "30"):
        find("#period").select_option(days)
        expect(page).to_have_title(f"团队对比 · {BRAND}")
        rows = find("#weekly tbody tr")
        expect(rows.first.locator("td")).to_have_text(["最近 7 天", "4", "¥40", "¥10", "1 / 1", "3", "¥147"])
        expect(rows.last.locator("td")).to_have_text(["前 7 天", "—", "—", "—", "0 / 0", "—", "—"])
    print("千川周报固定为最近 7 天对比前 7 天，缺失值留空")


def exercise_training(page, url, root):
    find = page.locator
    submit = find("#sheet [type=submit]")
    file = find("#sheet [name=file]")
    page.emulate_media(reduced_motion="no-preference")
    find('#nav [href="#training"]').click()
    find("[data-lab=new]").click()

    def upload(sid, lines):
        find(".tr-source [data-lab=upload]").click()
        find("#sheet [name=anchor_id]").select_option("1")
        file.set_input_files(root / "本地验收.mp4")
        submit.click()
        expect(find("#sheet")).to_be_hidden()
        expect(find("[data-lab=transcript]")).to_be_visible(timeout=40000)
        expect(find("[data-picker=session]")).to_have_value(str(sid))
        find("[data-lab=transcript]").click()
        body = "".join(f"{i}\n00:00:0{i*2-1},000 --> 00:00:0{i*2},000\n{text}\n\n"
                       for i, text in enumerate(lines, 1))
        file.set_input_files({"name": "话术.srt", "mimeType": "text/plain", "buffer": body.encode()})
        submit.click()
        expect(find("#sheet")).to_be_hidden()

    def widths():
        previous = page.viewport_size
        for width in (390, 768, 1024, 1440):
            page.set_viewport_size({"width": width, "height": 800})
            for area in ["#view", ".tr-lab", ".tr-source", ".tr-body"]:
                assert find(area).evaluate("el=>el.scrollWidth<=el.clientWidth"), (area, width)
        page.set_viewport_size(previous)

    upload(2, ["欢迎刚进来的朋友。", "看我实测防水。", "拿纸巾擦干。", "点购物车下单。"])
    expect(find("[data-line]")).to_have_count(4, timeout=40000)
    find('[data-line="2"]').check()
    find('[data-line="3"]').check()
    save = find(".tr-editor [type=submit]")
    expect(save).to_be_enabled()
    expect(find("[data-picker=purpose]")).to_have_value("商品演示")
    expect(find(".tr-script video")).to_have_js_property("currentTime", 5)
    find(".tr-editor [name=name]").fill("新品讲解")
    find(".tr-editor [name=goal]").fill("让大家看清防水效果")
    find(".tr-editor [name=gesture]").fill("举起面料")
    find(".tr-editor [name=expression]").fill("放慢语速")
    find(".tr-editor [name=observation]").fill("观众询问颜色")
    widths()
    save.click()
    expect(find("[data-edit]")).to_have_count(1)
    find('[data-line="1"]').check()
    expect(save).to_be_enabled()
    save.click()
    expect(find("[data-edit]")).to_have_count(2)
    find('[data-line="4"]').check()
    expect(save).to_be_enabled()
    save.click()
    expect(find("[data-edit]")).to_have_count(3)
    expect(find("[data-edit] b")).to_have_text(["开场引流", "商品演示", "成交引导"])
    find('[data-edit="1"]').click()
    expect(find(".tr-editor [name=observation]")).to_have_value("观众询问颜色")
    expect(find("[data-line]:checked")).to_have_count(2)
    find(".tr-editor [name=name]").fill("防水实测")
    save.click()
    expect(find("[data-picker=model] option:checked")).to_contain_text("防水实测")
    find('.tr-source [href="#review/2"]').click()
    find('[href="#training/source/2"]').click()
    expect(find("[data-edit]")).to_have_count(3)
    find("[data-lab=compare]").click()
    expect(find('[data-picker=session] option[value="2"]')).to_have_count(0)
    upload(3, ["点小黄车直接拍。", "看我实测防水。", "拿纸巾擦干。", "还有什么想看的？"])
    expect(find("[data-kind=missing] strong")).to_have_text("1", timeout=40000)
    expect(find("[data-kind=order] strong")).to_have_text("2")
    expect(find("[data-kind=movement] strong")).to_have_text("—")
    find("[data-kind=movement]").click()
    expect(find(".tr-none")).to_contain_text("单人画面")
    widths()
    find("[data-kind=order]").click()
    expect(find("[data-focus]")).to_have_count(2)
    expect(find(".tr-detail")).to_contain_text("观众询问颜色")
    for sid in [2, 3]:
        find(f'[data-replay="{sid}"]').click()
        expect(find(".tr-replay")).to_have_js_property("duration", 12)
        assert find(".tr-replay").evaluate("el=>el.currentTime >= 3")
        page.keyboard.press("Escape")
    find("[data-kind=missing]").click()
    find("[data-lab=fix]").click()
    find('[data-line="4"]').check()
    find("[data-lab=learn]").click()
    expect(find("[data-kind=covered] strong")).to_have_text("3")
    page.reload()
    expect(find(".tr-detail")).to_contain_text("人工确认")
    find("[data-lab=undo]").click()
    expect(find("[data-kind=missing] strong")).to_have_text("1")
    find("[data-lab=teach]").click()
    find("[data-lab=delete-model]").click()
    submit.click()
    expect(find("[data-edit]")).to_have_count(0)
    assert not page.request.get(url + "/api/training").json()["models"]
    print("话术训练通过两场录像导入、多选标注、编辑、错序与遗漏、双场回放、纠正、重开、撤回及删除")


def check_brand(page):
    brand = page.locator("#rail .brand")
    expect(brand).to_have_accessible_name(BRAND + "首页")
    expect(brand).to_have_attribute("title", BRAND)
    expect(brand.locator("strong")).to_have_text("新天众梦 AI")
    colors = brand.evaluate("""el => {
        const style = getComputedStyle(el, '::selection')
        return [style.color, style.backgroundColor]
    }""")

    def luminance(color):
        rgb = [int(n) / 255 for n in re.findall(r"\d+", color)]
        assert len(rgb) == 3, color
        channels = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return sum(c * w for c, w in zip(channels, (0.2126, 0.7152, 0.0722)))

    low, high = sorted(map(luminance, colors))
    contrast = (high + 0.05) / (low + 0.05)
    assert contrast >= 4.5, (colors, contrast)
    print(f"品牌全称、侧栏简称及选中文字对比度 {contrast:.2f} 通过")


def exercise(page, url, root):
    faults = []
    http_errors = []
    page.on("pageerror", lambda error: faults.append((page.url, str(error))))
    page.on("response", lambda r: http_errors.append((r.request.method, r.url, r.status)) if r.status >= 400 else None)

    def console(message):
        if message.type in ("warning", "error"):
            faults.append((message.location.get("url"), message.text))

    page.on("console", console)
    page.set_default_timeout(12000)
    page.goto(url)
    find = page.locator
    expect(page).to_have_title(f"直播总览 · {BRAND}")
    check_brand(page)
    expect(find("#view")).to_contain_text("接入第一个直播间")
    expect(find("html")).to_have_css("color-scheme", "dark")
    expect(find(".hero .signal-art")).to_have_css("animation-name", "signal-drift")
    expect(find(".hero .radar [data-axis]")).to_have_count(6)
    page.emulate_media(reduced_motion="reduce")
    expect(find(".hero .signal-art")).to_have_css("animation-name", "none")
    assert find(".hero").evaluate("el => el.getAnimations({subtree:true}).length") == 0
    page.emulate_media(reduced_motion="no-preference")
    for width in [390, 768, 981, 1024, 1141, 1280, 1440, 1920]:
        page.set_viewport_size({"width": width, "height": 800})
        if width > 980:
            label = find("#rail .brand strong")
            expect(label).to_be_visible()
            assert label.evaluate("""el => {
                const rail = el.closest('#rail')
                const bounds = el.getBoundingClientRect()
                return bounds.right <= rail.getBoundingClientRect().left + rail.clientWidth &&
                       el.scrollWidth <= el.clientWidth
            }"""), width
        assert find("#view").evaluate("el => el.scrollWidth <= el.clientWidth")
        assert find(".hero .actions").evaluate("""el=>[...el.children].every(button=>{
            const b=button.getBoundingClientRect(), h=el.closest('.hero').getBoundingClientRect()
            return b.left>=h.left && b.right<=h.right && b.bottom<=h.bottom
        })""")
    page.set_viewport_size({"width": 1280, "height": 720})
    assert page.url == url + "/"
    assert not find("vite-error-overlay, webpack-dev-server-client-overlay, nextjs-portal").count()
    exercise_dimensions(page, url)
    find("[data-do=edit]").click()
    find("#sheet [name=name]").fill("离线验收")
    for key in ("auto_monitor", "auto_record", "auto_transcribe"):
        find(f"#sheet [name={key}]").uncheck()
    submit = find("#sheet [type=submit]")
    submit.click()
    expect(find("#sheet")).to_be_hidden()
    state = page.request.get(url + "/api/state").json()
    (anchor,) = state["anchors"]
    assert not any(anchor[k] for k in ("room_url", "auto_monitor", "auto_record", "auto_transcribe"))
    assert not state["monitoring"] and not state["health"]["codex"]
    assert not any(state["settings"][k] for k in ("codex_enabled", "deepseek_enabled"))
    find("[data-do=import]").click()
    picker = find("#sheet [name=file]")
    expect(find("#sheet [name=anchor_id]")).to_have_value(str(anchor["id"]))
    picker.set_input_files({"name": "坏录像.mp4", "mimeType": "video/mp4", "buffer": b"damaged"})
    with page.expect_response(lambda r: "/api/import?" in r.url) as bad:
        submit.click()
    assert bad.value.status == 400
    expect(find("#error")).to_contain_text("ffprobe")
    expect(submit).to_be_enabled()
    expect(picker).to_be_enabled()
    expect(find(".upload-meter")).to_have_count(0)
    assert not page.request.get(url + "/api/state").json()["sessions"]
    print("损坏录像", find("#error").inner_text(), faults)
    # 只允许这一次故意上传损坏录像的错误。其他请求及页面异常全部保留。
    for item in faults:
        endpoint, message = item
        if endpoint == bad.value.url and message.startswith("Failed to load resource") and "400 (Bad Request)" in message:
            faults.remove(item)
            break

    # 限制上行带宽方便采样。保留真实请求、响应及 XHR 进度事件。
    video = root / "本地验收.mp4"
    cdp = page.context.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send(
        "Network.emulateNetworkConditions",
        dict(offline=False, latency=10, downloadThroughput=-1, uploadThroughput=video.stat().st_size // 4),
    )
    picker.set_input_files(video)
    page.evaluate("""() => {
        window.events = []
        new MutationObserver(() => {
          const bar = document.querySelector('.upload-track')
          if (bar) events.push([bar.parentElement.dataset.phase, Number(bar.ariaValueNow)])
        }).observe(document.querySelector('#sheet'), {attributes:true, subtree:true, attributeFilter:['aria-valuenow']})
    }""")
    submit.click()
    bar = find(".upload-track")
    expect(bar).to_be_visible()
    page.keyboard.press("Escape")
    expect(find("#sheet")).to_be_visible()
    expect(picker).to_be_disabled()
    expect(bar).to_have_attribute("aria-valuenow", re.compile(r"^[1-9][0-9]?$"))
    flow = "e => getComputedStyle(e, '::after').animationName"
    expect(find(".upload-meter")).to_have_attribute("data-phase", "sending")
    assert find(".upload-track i").evaluate(flow) == "upload-flow"
    page.emulate_media(reduced_motion="reduce")
    assert find(".upload-track i").evaluate(flow) == "none"
    assert find(".upload-track i").evaluate("e=>getComputedStyle(e).transitionDuration") == "0s"
    desktop = page.viewport_size
    page.set_viewport_size({"width": 390, "height": 844})
    assert find("#sheet").evaluate("e => e.scrollWidth <= e.clientWidth")
    assert bar.evaluate("""bar => {
        const ratio = Number(bar.style.getPropertyValue('--uploaded'))
        const drawn = bar.querySelector('i').getBoundingClientRect().width / bar.getBoundingClientRect().width
        return 0 < ratio && ratio < 1 && Math.abs(ratio - drawn) < 0.001
    }""")
    page.set_viewport_size(desktop)
    expect(find("#sheet")).to_be_hidden()
    cdp.detach()
    events = page.evaluate("events")
    print("上传字节数", video.stat().st_size, "进度", [n for _, n in events], "结束阶段", events[-2:])
    assert [n for _, n in events] == sorted(n for _, n in events)
    assert events[0][1] == 0 and ["checking", 100] in events and events[-1] == ["accepted", 100]
    expect(page).to_have_url(url + "/#review/1")
    ready = find("#review-status .pending_review")
    expect(ready).to_be_visible(timeout=30000)
    expect(find("video")).to_have_js_property("duration", 12)
    player = find("video")
    player.evaluate("video => video.play()")
    expect(find("#time")).to_have_text("00:00:01")
    player.evaluate("video => video.pause()")
    print("回放秒数", player.evaluate("video => video.currentTime"), "状态", ready.inner_text())
    for action, name, body in [
        (
            "transcript",
            "话术.srt",
            "1\n00:00:01,000 --> 00:00:02,000\n开场\n\n2\n00:00:05,000 --> 00:00:06,000\n商品展示\n",
        ),
        (
            "metrics",
            "分时.csv",
            "时间,在线人数,进场人数,离场人数,支付订单,支付金额,product,views,clicks,cart,spend,ad_gmv\n"
            "0,10,3,2,0,0,甲款,40,8,0,4,8\n4,28,19,5,1,49,甲款,60,12,2,6,32\n"
            "8,20,2,11,2,98,乙款,100,5,1,20,\n",
        ),
    ]:
        find(f"#review-status [data-do={action}]").click()
        picker.set_input_files({"name": name, "mimeType": "text/plain", "buffer": body.encode()})
        submit.click()
        expect(find("#sheet")).to_be_hidden()
        expect(ready).to_be_visible(timeout=30000)
        expect(find(".phrases button")).to_have_count(2)
    expect(find(".summary-strip")).to_contain_text("¥147")
    exercise_commerce(page)
    exercise_coaching(page, url)
    find("#metric").select_option("orders")
    expect(find("#plot circle")).to_have_count(3)
    find("#phrase").fill("商品")
    expect(find(".phrases button:visible")).to_have_count(1)
    find(".phrases button:visible").click()
    expect(find("#time")).to_have_text("00:00:05")
    expect(player).to_have_js_property("currentTime", 5)
    details = page.request.get(url + "/api/sessions/1").json()
    summary = details["session"]["summary"]
    print("本地统计", summary, "关键帧", len(details["frames"]), "控制台", faults)
    assert summary["orders"] == 3 and summary["peak_online"] == 28 and summary["entered"] == 24
    assert details["frames"] and len(details["metrics"]) == 3
    assert not details["report"]["warnings"]
    assert details["report"]["source"] == "本地统计"
    assert not details["session"]["manual_review"]
    assert len(page.request.get(url + "/api/state").json()["sessions"]) == 1
    for fmt in ("txt", "srt", "md", "html", "pdf", "json", "docx"):
        export = page.request.get(url + "/api/sessions/1/export/" + fmt)
        assert export.ok and export.body(), fmt
        if fmt == "docx":
            with zipfile.ZipFile(io.BytesIO(export.body())) as document:
                assert "word/document.xml" in document.namelist()
        elif fmt == "pdf":
            assert "text/html" in export.headers["content-type"]  # 由浏览器打印为 PDF
        elif fmt in ("txt", "srt", "json"):
            assert "商品展示" in export.body().decode("utf-8")
    clip = page.request.get(url + "/api/sessions/1/clip?start=1&end=4")
    assert clip.ok and b"ftyp" in clip.body()[:24]
    print("通过 7 种导出入口及 3 秒视频选段")
    exercise_report_fixture(page, url, details)
    exercise_weekly(page)
    exercise_training(page, url, root)
    assert http_errors == [("POST", bad.value.url, 400)], http_errors
    assert not faults, faults


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="boss-web-") as folder:
        root = Path(folder)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=640x360:rate=25",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440",
                "-t",
                "12",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-c:a",
                "aac",
                root / "本地验收.mp4",
            ],
            check=True,
        )
        with serve(root / "data") as address, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=os.getenv("BOSS_TEST_CHROMIUM"))
            page = browser.new_page()
            print(address, "Chromium", browser.version, page.viewport_size)
            try:
                exercise(page, address, root)
            except Exception:
                print(page.locator("body").inner_text()[-1200:])
                raise
            finally:
                browser.close()
