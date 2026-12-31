"""在全新 Apple Silicon 运行器上验证已打包应用，使用临时数据，不访问真实直播或 AI。"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.request import urlopen


def verify(base, *, native=False):
    with urlopen(base + "/api/state", timeout=20) as response:
        state = json.load(response)
    assert not state["anchors"] and not state["sessions"]
    assert len(state["settings"]["dimensions"]) == 6
    assert len(state["settings"]["commerce_dimensions"]) == 6
    assert state["settings"]["commerce_dimensions"][0]["name"] == "钩子力"
    assert state["update"]["supported"] is native, state["update"]
    assert not state["settings"]["deepseek_enabled"]
    for tool in ("ffmpeg", "ffprobe", "streamget", "mlx_whisper"):
        assert state["health"][tool], tool
    print("Native service ready, six dimensions and installed media dependencies verified", flush=True)


def check(app, data):
    script = app / "Contents/Resources/scripts/start-mac.command"
    env = dict(os.environ, BOSS_DASHBOARD_CODEX_BIN=str(data / "disabled"))
    command = ["/bin/zsh", str(script), "--service", str(data)]
    # 先确认首次启动不会未经确认安装，再以安装按钮使用的参数启动。
    print("Checking first launch and runtime installation", flush=True)
    startup = subprocess.run([*command, "start"], stdin=subprocess.DEVNULL, env=env, check=False, timeout=30)
    if startup.returncode != 78:
        raise RuntimeError(f"Expected first-run setup, got {startup.returncode}")
    with subprocess.Popen([*command, "install"], env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as backend:
        deadline = threading.Timer(240, backend.kill)
        deadline.start()
        try:
            for line in backend.stdout:
                if line.startswith("BOSS_READY "):
                    verify(line.split()[1])
                    break
                print(line.rstrip(), flush=True)
            else:
                raise RuntimeError("Packaged backend failed to start")
        finally:
            deadline.cancel()
            backend.stdin.close()
            try:
                assert backend.wait(timeout=30) == 0
            except subprocess.TimeoutExpired:
                backend.kill()
                raise RuntimeError("Service did not exit after stdin closed") from None

    print("Checking isolated update environment", flush=True)
    subprocess.run([*command, "prepare"], env=env, check=True, timeout=90)
    # 使用正式安装器同样的升级启动参数，确认服务就绪后才能写回成功。
    marker = data / (".update-ready-" + "a"*32)
    log = data / "native.log"
    print("Checking native relaunch and version acknowledgement", flush=True)
    with log.open("wb") as errors, subprocess.Popen(
        [str(app / "Contents/MacOS/BossDashboard"), "--data", str(data), "--update-ready", str(marker)],
        env=env, stderr=errors,
    ) as native:
        try:
            for _ in range(90):
                trace = log.read_text(errors="replace")
                match = re.search(r"http://127\.0\.0\.1:\d+", trace)
                if match and native.poll() is None:
                    verify(match.group(), native=True)
                    for _ in range(30):
                        if marker.is_file():
                            break
                        time.sleep(0.5)
                    assert marker.read_text().strip() == os.environ["GITHUB_RUN_NUMBER"] + "." + os.environ["GITHUB_RUN_ATTEMPT"]
                    assert native.poll() is None
                    print("AppKit process and child service running", flush=True)
                    return
                if native.poll() is not None:
                    break
                time.sleep(0.5)
            raise RuntimeError("Native app did not start its service\n" + trace[-1800:])
        finally:
            if native.poll() is None:
                native.terminate()
                try:
                    native.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    native.kill()
                    raise RuntimeError("Native quit timed out\n" + log.read_text(errors="replace")[-1200:]) from None
            print("AppKit process exited", flush=True)


if __name__ == "__main__":
    if sys.platform != "darwin" or not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("此检查仅用于全新 macOS CI 运行器")
    from boss_dashboard.desktop_updates import unpack, version
    app = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="老板看台 QA ") as root:
        folder = Path(root).resolve()
        archive = app.parent.parent / "BossDashboard-AppleSilicon.zip"
        expanded = unpack(archive, folder / "stage", version(app))
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(expanded)], check=True)
        (folder / "data").mkdir()
        check(expanded, folder / "data")
