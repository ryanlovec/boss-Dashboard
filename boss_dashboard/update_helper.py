"""由旧版独立运行时以 python -I 直接执行。上游已核验候选包签名并安装依赖。"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import plistlib
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path

_APP = "新天众梦AI主播蒸馏平台.app"
_BINARY = Path("Contents/MacOS/BossDashboard")
_BUILD = re.compile(r"[1-9][0-9]{0,9}\.[1-9][0-9]{0,9}")
_NUMBER = r"(?:0|[1-9][0-9]{0,9})"
_VERSION = re.compile(rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}")
_TIMEOUT = 90


class _Rejected(Exception):
    """只传递不含本机路径、账号或原始异常的用户提示。"""


def _bundle(app: Path) -> tuple[str, str, tuple[int, ...]]:
    info = app / "Contents/Info.plist"
    runtime = app / "Contents/Resources/BUILD_ID"
    binary = app / _BINARY
    for path in (info, runtime, binary):
        if not path.is_file() or path.resolve(strict=True) != path:
            raise _Rejected("应用文件缺失或指向其他位置，已取消更新。")
    with info.open("rb") as stream:
        props = plistlib.load(stream)
    if (not isinstance(props, dict) or props.get("CFBundleIdentifier") != "local.boss-dashboard.desktop"
            or props.get("CFBundleExecutable") != binary.name or not os.access(binary, os.X_OK)):
        raise _Rejected("应用标识或启动程序不匹配，已取消更新。")
    version = props.get("CFBundleShortVersionString")
    build = props.get("BossUpdateBuild")
    runtime_id = runtime.read_text(encoding="ascii").strip()
    if (not isinstance(version, str) or not _VERSION.fullmatch(version)
            or not isinstance(build, str) or (build != "0.0" and not _BUILD.fullmatch(build))
            or not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]+", runtime_id)):
        raise _Rejected("应用缺少有效的正式构建编号，已取消更新。")
    return build, runtime_id, tuple(map(int, f"{version}.{build}".split(".")))


def _validate(target: Path, candidate: Path, build: str) -> None:
    stage = candidate.parent
    if (target.name != _APP or candidate.name != _APP or stage.parent != target.parent
            or not re.fullmatch(r"\.boss-update-[a-zA-Z0-9_-]+", stage.name)
            or any(parent.suffix.lower() == ".app" for parent in target.parents)
            or target.is_symlink() or stage.is_symlink() or candidate.is_symlink()):
        raise _Rejected("安装位置或更新目录不匹配，已取消更新。")
    folder = stage.stat()
    if os.name == "posix" and (folder.st_uid != os.getuid() or folder.st_mode & 0o077):
        raise _Rejected("更新目录权限不安全，已取消更新。")
    if target.stat().st_dev != candidate.stat().st_dev:
        raise _Rejected("新旧应用不在同一磁盘卷，已取消更新。")
    _, old_runtime, previous = _bundle(target)
    new, new_runtime, incoming = _bundle(candidate)
    if new != build or old_runtime == new_runtime:
        raise _Rejected("新版构建编号或独立运行目录不匹配，已取消更新。")
    if incoming <= previous:
        raise _Rejected("新版本必须高于当前版本，已取消更新。")


def _running(pid: int) -> bool:
    # Windows 的 os.kill(pid, 0) 会终止进程。此探测只允许在 macOS 使用。
    if sys.platform != "darwin":
        raise _Rejected("应用更新仅支持 macOS。")
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def _wait_for_exit(old_pid: int, service_pid: int) -> None:
    pending = {old_pid, service_pid}
    if len(pending) != 2 or min(pending) <= 1 or os.getpid() in pending:
        raise _Rejected("无法确认旧应用和本机服务，已取消更新。")
    deadline = time.monotonic() + _TIMEOUT
    while pending:
        pending = {pid for pid in pending if _running(pid)}
        if pending:
            if time.monotonic() >= deadline:
                raise _Rejected("旧应用或本机服务仍在运行，未替换应用。请稍后重试。")
            time.sleep(0.2)


def _exchange(target: Path, backup: Path) -> None:
    # Darwin <sys/stdio.h> 的 RENAME_SWAP | RENAME_NOFOLLOW_ANY。
    # 交换失败时两个包均留在原位。成功后旧版直接保存在私有暂存目录中。
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(os.fsencode(target), os.fsencode(backup), 0x02 | 0x10):
        raise OSError(ctypes.get_errno(), "无法交换应用")


def _launch(target: Path, data: Path, marker: Path | None = None) -> subprocess.Popen:
    # 直接启动 AppKit 二进制，保留真实子进程句柄，回滚时不会向同名进程发信号。
    args = [str(target / _BINARY), "--data", str(data)]
    if marker is not None:
        args.extend(["--update-ready", str(marker)])
    return subprocess.Popen(args, cwd=target.parent, start_new_session=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _ready(process: subprocess.Popen, marker: Path, build: str) -> bool:
    deadline = time.monotonic() + _TIMEOUT
    while process.poll() is None:
        try:
            entry = marker.lstat()
            if not stat.S_ISREG(entry.st_mode) or entry.st_size > 64:
                return False
            if entry.st_size:
                return marker.read_bytes().strip() == build.encode("ascii") and process.poll() is None
        except FileNotFoundError:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)
    return False


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def _wait_for_service_release(data: Path) -> None:
    # 新窗口异常退出时，其服务要等管道关闭后才能收尾，避免旧版立即争用数据锁。
    lock = data / "boss-dashboard.lock"
    if sys.platform != "darwin" or not lock.is_file():
        return
    import fcntl

    deadline = time.monotonic() + 20
    with lock.open("r+b") as stream:
        while True:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)


def _install(target: Path, candidate: Path, data: Path, build: str) -> tuple[bool, str, bool]:
    """返回更新结果、提示和是否应重新启动旧版。"""
    old, new = target.stat(), candidate.stat()
    marker = data / (".update-ready-" + secrets.token_hex(16))
    if os.path.lexists(marker):
        raise _Rejected("更新确认文件已存在，已取消更新。")
    try:
        _exchange(target, candidate)
    except OSError:
        return False, "无法替换应用，已保留原版。请检查安装目录权限。", True

    process = None
    try:
        process = _launch(target, data, marker)
        if _ready(process, marker, build):
            return True, f"新天众梦AI主播蒸馏平台已更新至构建 {build}。", False
    except OSError:
        pass
    finally:
        with suppress(OSError):
            marker.unlink(missing_ok=True)

    try:
        if process is not None:
            _stop(process)
        if not (os.path.samestat(target.lstat(), new) and os.path.samestat(candidate.lstat(), old)):
            raise _Rejected("更新期间应用位置发生变化，已停止自动恢复。请检查安装目录。")
        _exchange(target, candidate)
    except (OSError, subprocess.TimeoutExpired):
        return False, "新版启动失败，未能自动恢复。请从安装目录的 .boss-update- 隐藏文件夹恢复原版。", False
    return False, "新版未能正常启动，已恢复原版。", True


def _record(data: Path, ok: bool, message: str, build: str) -> None:
    stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=data, delete=False)
    path = Path(stream.name)
    try:
        with stream:
            json.dump({"ok": ok, "message": message, "build": build}, stream, ensure_ascii=False)
        path.replace(data / ".update-result.json")
    finally:
        path.unlink(missing_ok=True)


def swap_and_launch(*, old_pid: int, service_pid: int, target: Path, candidate: Path,
                    data: Path, build: str) -> bool:
    """等待旧进程退出，交换同卷应用并在新版服务就绪后确认成功。"""
    data = Path(data).resolve()
    if not data.is_dir() or any(part.lower().endswith(".app") for part in data.parts):
        return False
    if not _BUILD.fullmatch(build):
        build = ""
    reopen = False
    try:
        target, candidate = Path(target), Path(candidate)
        if not target.is_absolute() or not candidate.is_absolute() or not build:
            raise _Rejected("更新路径或构建编号无效，已取消更新。")
        target = target.parent.resolve(strict=True) / target.name
        candidate = candidate.parent.parent.resolve(strict=True) / candidate.parent.name / candidate.name
        _wait_for_exit(old_pid, service_pid)
        _validate(target, candidate, build)
        old = target.stat()
        ok, message, reopen = _install(target, candidate, data, build)
    except _Rejected as exc:
        ok, message = False, str(exc)
    except Exception:
        ok, message = False, "无法核验应用或执行更新，请检查安装包与安装位置。"

    # 先发布结果，确保回滚后启动的旧服务可以立即读到提示。
    try:
        _record(data, ok, message, build)
    finally:
        if reopen:
            try:
                _wait_for_service_release(data)
                if os.path.samestat(target.lstat(), old):
                    _launch(target, data)
            except OSError:
                _record(data, False, "更新失败，原版已保留。请手动打开新天众梦AI主播蒸馏平台。", build)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--old-pid", type=int, required=True)
    parser.add_argument("--service-pid", type=int, required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--build", required=True)
    return 0 if swap_and_launch(**vars(parser.parse_args())) else 1


if __name__ == "__main__":
    raise SystemExit(main())
