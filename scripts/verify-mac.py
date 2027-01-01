"""在全新 Apple Silicon 运行器上验证已打包应用，使用临时数据，不访问真实直播或 AI。"""
import asyncio
import json
import os
import plistlib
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
    for tool in ("ffmpeg", "ffprobe", "streamget", "mlx_whisper", "pi_sdk", "codex"):
        assert state["health"][tool], tool
    assert not state["health"]["codex_login"]
    assert " login" in state["health"]["login_command"]
    print("Native service ready, six dimensions and installed media dependencies verified", flush=True)


def check(app, data):
    script = app / "Contents/Resources/scripts/start-mac.command"
    env = dict(os.environ, CODEX_HOME=str(data / "test-account"))
    env.pop("BOSS_DASHBOARD_CODEX_BIN", None)
    print("Checking bootstrap with no Homebrew, Node, FFmpeg or host Python on PATH", flush=True)
    subprocess.run(["/bin/zsh", "-f", "-c", """
        setopt ERR_EXIT NO_UNSET PIPE_FAIL
        resources=$1
        runtime_dir="$HOME/Library/Application Support/Boss Dashboard/tools"
        project="$runtime_dir/qa"
        venv="$project/.venv"
        log=/dev/stderr
        setup_note() { print -- "$1"; }
        fail() { print -u2 -- "$1"; exit 1; }
        export PATH=/usr/bin:/bin:/usr/sbin:/sbin
        /bin/mkdir -p "$runtime_dir"
        source "$resources/scripts/runtime-tools.zsh"
        ensure_python
        "$python" -c 'import platform,sys; assert platform.machine()=="arm64" and sys.version_info >= (3,11)'
        ensure_media_tools
        ffmpeg -v error -f lavfi -i color=size=32x32 -frames:v 1 -y "$runtime_dir/qa.mp4"
        ffprobe -v error -show_entries stream=codec_name "$runtime_dir/qa.mp4"
        node --version
        npm --version
        setup_note() { print -u2 -- "Unexpected reinstall: $1"; exit 1; }
        ensure_media_tools
    """, "verify", str(script.parent.parent)], env=env, check=True, timeout=480)
    command = ["/bin/zsh", str(script), "--service", str(data)]
    print("Checking automatic first launch and runtime installation", flush=True)
    with subprocess.Popen([*command, "start"], env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as backend:
        deadline = threading.Timer(600, backend.kill)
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
    ready = subprocess.run([*command, "prepare"], env=env, check=True, timeout=90,
                           stdout=subprocess.PIPE, text=True)
    assert "正在安装" not in ready.stdout, ready.stdout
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


def check_archive(app, folder):
    support = Path.home() / "Library/Application Support/Boss Dashboard"
    build = (app / "Contents/Resources/BUILD_ID").read_text().strip()
    runtime = support / "runtime" / build
    # -I 隔离检出目录和外层测试环境。复用启动器已装好的工具，不再运行引导安装。
    source = Path(__file__).resolve().parents[1]
    client = folder / "VerifyArchive"
    files = [f for f in (source / "macos").glob("*.swift") if f.name != "Application.swift"]
    subprocess.run(["/usr/bin/xcrun", "swiftc", "-parse-as-library", "-swift-version", "5",
                    "-target", "arm64-apple-macos13.0", *files,
                    source / "scripts/verify-archive.swift", "-o", client], check=True, timeout=240)
    env = dict(os.environ, BOSS_DESKTOP_BUNDLE=str(app), HF_HUB_OFFLINE="1", BOSS_QA_CLIENT=str(client),
               PATH=f"{support / 'tools/bin'}:/usr/bin:/bin:/usr/sbin:/sbin")
    print("Checking offline recovery in the installed app runtime", flush=True)
    subprocess.run([runtime / ".venv/bin/python", "-I", Path(__file__).with_name("verify-archive.py").resolve()],
                   cwd=runtime, env=env, check=True, timeout=150)


async def check_previous_release(archive, release, folder):
    """在临时目录里用改名前的签名正式版验收升级，不接触用户安装位置。"""
    from boss_dashboard import update_feed as feed
    from boss_dashboard.desktop_updates import unpack

    previous = feed.Release("0.9.0", "17.1")
    print("Checking signed 17.1 installer against this build", flush=True)
    original = await feed.download(previous, folder / "previous", lambda _: None)
    await feed.verify(original)
    target = unpack(original, folder / "Applications", previous)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(target)], check=True)
    # 单独运行，不让当前检出目录或本轮测试已导入的模块替换 17.1 的更新器。
    subprocess.run([sys.executable, "-I", "-B", Path(__file__).with_name("verify-upgrade.py").resolve(),
                    target, archive, release.version, release.build], cwd=folder, check=True, timeout=240)


if __name__ == "__main__":
    if sys.platform != "darwin" or not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("此检查仅用于全新 macOS CI 运行器")
    from boss_dashboard.desktop_updates import unpack, version
    app = Path(sys.argv[1]).resolve()
    # 发布工作流和 17.1 更新器依赖固定的磁盘文件名，界面显示名可独立变化。
    assert app.name == "老板看台.app"
    assert (app.parent.parent / "老板看台.dmg").is_file()
    assert os.access(app / "Contents/Resources/scripts/start-mac.command", os.X_OK)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert info["CFBundleDisplayName"] == "新天众梦AI主播蒸馏平台"
    with tempfile.TemporaryDirectory(prefix="老板看台 QA ") as root:
        folder = Path(root).resolve()
        archive = app.parent.parent / "BossDashboard-AppleSilicon.zip"
        expanded = unpack(archive, folder / "stage", version(app))
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(expanded)], check=True)
        (folder / "data").mkdir()
        check(expanded, folder / "data")
        check_archive(expanded, folder)
        if os.environ.get("GITHUB_EVENT_NAME") in ("pull_request", "workflow_dispatch"):
            asyncio.run(check_previous_release(archive, version(app), folder))
