"""独立的浏览器验收。用装有 Playwright 和 Chromium 的 Python 运行，服务使用项目 .venv。"""

import io
import os
import re
import subprocess
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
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
            yield address.group()
        finally:
            child.stdin.close()
            child.wait(timeout=15)


def exercise(page, url, root):
    faults = []
    page.on("pageerror", lambda error: faults.append(str(error)))

    def console(message):
        if message.type in ("warning", "error"):
            faults.append(message.text)

    page.on("console", console)
    page.set_default_timeout(12000)
    page.goto(url)
    find = page.locator
    expect(page).to_have_title("直播总览 · 老板看台")
    expect(find("#view")).to_contain_text("接入第一个直播间")
    assert page.url == url + "/"
    assert not find("vite-error-overlay, webpack-dev-server-client-overlay, nextjs-portal").count()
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
    if len(faults) == 1 and "400 (Bad Request)" in faults[0] and faults[0].startswith("Failed to load resource"):
        faults.clear()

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
            "时间,在线人数,进场人数,支付订单,支付金额\n0,10,3,0,0\n4,28,19,1,49\n8,20,2,2,98\n",
        ),
    ]:
        find(f"#review-status [data-do={action}]").click()
        picker.set_input_files({"name": name, "mimeType": "text/plain", "buffer": body.encode()})
        submit.click()
        expect(find("#sheet")).to_be_hidden()
        expect(ready).to_be_visible(timeout=30000)
        expect(find(".phrases button")).to_have_count(2)
    expect(find(".summary-strip")).to_contain_text("¥147")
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
    assert not faults, faults


if __name__ == "__main__":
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
