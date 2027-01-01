"""由 verify-mac.py 在独立进程中调用，只在 CI 临时目录交换应用包。"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def check(target, archive, version, build):
    root = Path.cwd().resolve()
    if target != root / "Applications/老板看台.app" or target.resolve() != target:
        raise ValueError("升级验收仅限临时安装目录")
    resources = target / "Contents/Resources"
    sys.path.insert(0, str(resources))
    from boss_dashboard import desktop_updates as updates, update_feed as feed, update_helper as helper

    assert Path(updates.__file__).is_relative_to(resources)
    previous = updates.version(target)
    assert previous == feed.Release("0.9.0", "17.1")
    release = feed.Release(version, build)
    assert feed.newer(release, previous)
    stage = Path(tempfile.mkdtemp(prefix=".boss-update-", dir=target.parent))
    candidate = updates.unpack(archive, stage, release)
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(candidate)], check=True)
    data = root / "data"
    os.environ["CODEX_HOME"] = str(data / "test-account")
    subprocess.run(["/bin/zsh", candidate / "Contents/Resources/scripts/start-mac.command",
                    "--service", data, "prepare"], check=True, timeout=90)
    helper._validate(target, candidate, build)
    helper._exchange(target, candidate)
    assert updates.version(candidate) == previous
    assert updates.version(target) == release
    marker = data / (".update-ready-" + "b" * 32)
    assert not marker.exists()
    child = helper._launch(target, data, marker)
    try:
        assert helper._ready(child, marker, build), "新版应用没有确认启动"
        print(f"17.1 -> {build} verified: original installer, native swap, backup and service ready", flush=True)
    finally:
        helper._stop(child)


if __name__ == "__main__":
    if sys.platform != "darwin" or not os.environ.get("GITHUB_ACTIONS"):
        raise SystemExit("此检查仅用于全新 macOS CI 运行器")
    check(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
