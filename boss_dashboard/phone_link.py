"""按用户指令将 iPhone Use 自带的 stdio MCP 接入本机 Codex。"""
from __future__ import annotations

import asyncio
import json
import os
import plistlib
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import codex_client
from .iphone import IPhoneClient, IPhoneError

_BINARY = "Contents/MacOS/iphone-use"
_NAME = "iphone-use"


def _apps() -> tuple[Path, ...]:
    if sys.platform != "darwin":
        return ()
    return (Path("/Applications/iPhoneUse.app"), Path.home() / "Applications/iPhoneUse.app")


def _installed(app: Path) -> bool:
    binary = app / _BINARY
    if not binary.is_file() or not os.access(binary, os.X_OK):
        return False
    try:
        with (app / "Contents/Info.plist").open("rb") as fp:
            info = plistlib.load(fp)
        return (isinstance(info, dict) and info.get("CFBundleIdentifier") == "ai.new-wave.iphone-use"
                and info.get("CFBundleExecutable") == "iphone-use")
    except (OSError, plistlib.InvalidFileException, ValueError):
        return False


def _mcp(program: str, *args: str) -> dict | None:
    # 从空目录读取用户配置，不加载项目中的 Codex 设置。只查询手机这一项。
    try:
        with tempfile.TemporaryDirectory(prefix="boss-phone-") as work:
            result = subprocess.run(
                [program, "mcp", *args], cwd=work, env=codex_client._environment(),
                stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=False,
            )
    except (OSError, subprocess.TimeoutExpired):
        raise IPhoneError("Codex 命令未完成，请刷新状态并检查 CLI 的执行权限") from None
    if result.returncode:
        if args[0] == "get" and result.stderr.rstrip().endswith(b"No MCP server named 'iphone-use' found."):
            return None
        raise IPhoneError("无法确认 Codex 配置，请检查本机 codex mcp get iphone-use --json 的运行结果")
    if args[0] != "get":
        return None
    try:
        entry = json.loads(result.stdout)
    except (ValueError, UnicodeDecodeError):
        entry = None
    if not isinstance(entry, dict) or entry.get("name") != _NAME:
        raise IPhoneError("Codex 返回的手机配置格式异常，请检查 CLI 版本")
    return entry


def _matches(entry: dict, app: Path, port: int) -> bool:
    transport = entry.get("transport") or {}
    env = transport.get("env") or {}
    return (entry.get("enabled") is True and transport.get("type") == "stdio"
            and transport.get("command") == str(app / _BINARY) and transport.get("args") == ["mcp"]
            and (env == {"IPHONE_USE_PORT": str(port)} or (not env and port == 7390))
            and not transport.get("env_vars") and not transport.get("cwd")
            and all(entry.get(k) is None for k in (
                "enabled_tools", "disabled_tools", "startup_timeout_sec", "tool_timeout_sec"
            )))


class PhoneLink:
    def __init__(self, client: IPhoneClient):
        self.client = client
        self.lock = threading.Lock()

    async def run(self, action: str = "status") -> dict:
        if action not in ("status", "connect", "disconnect", "open", "start"):
            raise ValueError("不支持的手机连接操作")
        return await asyncio.to_thread(self._run, action)

    def _run(self, action: str) -> dict:
        with self.lock:
            apps = _apps()
            port = self.client.port
            app = next((a for a in apps if _installed(a)), None)
            # 手机页独立启动投屏，不要求用户有可用的 Codex 配置。
            if action in ("start", "open"):
                if not app:
                    raise IPhoneError("请先将 iPhoneUse.app 放入「应用程序」，再启动投屏")
                args = ["/usr/bin/open"]
                if port != 7390:
                    args.extend(["--env", f"IPHONE_USE_PORT={port}"])
                if action == "start":
                    args.extend(["-g", str(app), "--args", "--resident-quiet"])
                else:
                    args.append(str(app))
                try:
                    subprocess.run(args, check=True, timeout=8, stdin=subprocess.DEVNULL, capture_output=True)
                except (OSError, subprocess.SubprocessError):
                    raise IPhoneError("无法打开 iPhone Use，请在「应用程序」中手动启动并完成授权") from None
                return {"ok": True}
            program = codex_client.executable()
            entry = _mcp(program, "get", _NAME, "--json") if program and apps else None
            target = next((a for a in apps if entry and _matches(entry, a, port)), None)
            if target and _installed(target):
                app = target
            conflict = entry is not None and target is None
            if action in ("connect", "disconnect"):
                if conflict:
                    raise IPhoneError("已有不同的 iphone-use 配置，已保留，请在 Codex 中管理")
                if not program or not apps:
                    raise IPhoneError("请先在 Mac 上安装 Codex CLI")
                if action == "connect" and not entry:
                    if not app:
                        raise IPhoneError("请先将 iPhoneUse.app 放入「应用程序」")
                    options = ["--env", f"IPHONE_USE_PORT={port}"] if port != 7390 else []
                    _mcp(program, "add", _NAME, *options, "--", str(app / _BINARY), "mcp")
                    entry = _mcp(program, "get", _NAME, "--json")
                    if not entry or not _matches(entry, app, port):
                        raise IPhoneError("未能确认手机工具注册成功，请刷新状态")
                    target = app
                elif action == "disconnect" and target:
                    _mcp(program, "remove", _NAME)
                    if _mcp(program, "get", _NAME, "--json") is not None:
                        raise IPhoneError("无法确认手机工具已移除，请刷新状态")
                    target = None

            if conflict:
                message = "Codex 已有同名的自定义或停用配置。看台会保留它，请在 Codex 中管理。"
            elif target and target != app:
                message = "已注册的 iPhone Use 路径失效，请断开后按实际安装位置重新连接。"
            elif not app:
                message = "请将 iPhoneUse.app 放到 Mac 的「应用程序」文件夹，然后刷新。"
            elif not program:
                message = "请先安装本机 Codex CLI，再重新打开看台。"
            elif target:
                message = "手机工具已注册。保持 iPhone Use 运行，在 Codex 中先让它列出设备。"
            else:
                message = "用 USB 连接 iPhone，在 iPhone Use 中确认投屏并完成输入配对。"
            return dict(installed=bool(app), codex=bool(program), registered=bool(target),
                        can_connect=bool(app and program and not conflict and not target),
                        can_disconnect=bool(target), message=message)
