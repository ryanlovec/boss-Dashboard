"""在全新 Apple Silicon 运行器上验证已打包应用，使用临时数据，不访问真实直播或 AI。"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen


def verify(base):
    with urlopen(base + "/api/state", timeout=20) as response:
        state = json.load(response)
    assert not state["anchors"] and not state["sessions"]
    assert len(state["settings"]["dimensions"]) == 6
    assert len(state["settings"]["commerce_dimensions"]) == 6
    assert state["settings"]["commerce_dimensions"][0]["name"] == "钩子力"
    assert not state["settings"]["deepseek_enabled"]
    for tool in ("ffmpeg", "ffprobe", "streamget", "mlx_whisper"):
        assert state["health"][tool], tool
    print("Native service ready, six dimensions and installed media dependencies verified", flush=True)


def check(app, data):
    script = app / "Contents/Resources/scripts/start-mac.command"
    env = dict(os.environ, BOSS_DASHBOARD_CODEX_BIN=str(data / "disabled"))
    command = ["/bin/zsh", str(script), "--service", str(data)]
    # 先确认首次启动不会未经确认安装，再以安装按钮使用的参数启动。
    startup = subprocess.run([*command, "start"], stdin=subprocess.DEVNULL, env=env, check=False)
    if startup.returncode != 78:
        raise RuntimeError(f"Expected first-run setup, got {startup.returncode}")
    with subprocess.Popen([*command, "install"], env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as backend:
        try:
            for line in backend.stdout:
                if line.startswith("BOSS_READY "):
                    verify(line.split()[1])
                    break
                print(line.rstrip(), flush=True)
            else:
                raise RuntimeError("Packaged backend failed to start")
        finally:
            backend.stdin.close()
        assert backend.wait(timeout=30) == 0

    # 用真正的 AppKit 进程拉起后台；服务日志在继承的 stderr 上报告随机端口。
    log = data / "native.log"
    with log.open("wb") as errors, subprocess.Popen(
        [str(app / "Contents/MacOS/BossDashboard"), "--data", str(data)],
        env=env, stderr=errors,
    ) as native:
        try:
            for _ in range(90):
                trace = log.read_text(errors="replace")
                match = re.search(r"http://127\.0\.0\.1:\d+", trace)
                if match and native.poll() is None:
                    verify(match.group())
                    time.sleep(2)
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


if __name__ == "__main__":
    if sys.platform != "darwin" or not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("此检查仅用于全新 macOS CI 运行器")
    with tempfile.TemporaryDirectory(prefix="老板看台 QA ") as root:
        check(Path(sys.argv[1]).resolve(), Path(root))
