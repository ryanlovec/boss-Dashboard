"""通过同一台 Mac 上运行的 iPhone Use 操作指定设备。"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re

import aiohttp


class IPhoneError(RuntimeError):
    pass


class _HTTPError(IPhoneError):
    def __init__(self, status: int, reason: str):
        super().__init__(f"iPhone Use 请求失败（HTTP {status}），{reason}")
        self.status = status


_WAIT = "请保持手机解锁，在访达中确认已信任这台 Mac，并检查 iPhone Use 的相机权限。授权后可重启投屏。"


def _capture_error(value) -> str:
    return " ".join(value.split())[:180] if isinstance(value, str) else ""


def _device(item: dict, error: str) -> dict:
    width, height = item.get("width"), item.get("height")
    lock = item.get("lockState")
    if error:
        state, message = "error", error
    elif lock == "paused":
        state, message = "paused", "画面超过 5 秒没有更新。请点亮手机，检查数据线后等待恢复。"
    elif lock == "suspected":
        state, message = "locked", "画面疑似锁屏，请在手机上确认并解锁。"
    elif not all(type(v) is int and v > 0 for v in (width, height)):
        state, message = "waiting", _WAIT
    else:
        state, message = "ready", ""

    pointer = item.get("pointer") or {}
    source = item.get("input") or {}
    usb = source.get("backend") == "usb"
    if usb:
        touch = source.get("state") == "ready" and source.get("sessionCurrent") is True
        keyboard = touch and "text" in (source.get("capabilities") or [])
        home = touch and "home" in (source.get("capabilities") or [])
        hint = ("USB 触控正在准备。" if source.get("state") == "preparing" else
                "USB 触控未就绪，请在设备设置中检查兼容性或选择蓝牙。")
    else:
        keyboard = (item.get("bluetooth") is True and pointer.get("state") != "screen-unverified"
                    and source.get("state") not in ("preparing", "failed", "disconnected"))
        home = keyboard
        touch = keyboard and pointer.get("ready") is True
        if pointer.get("state") == "screen-unverified":
            hint = "正在核对手机与画面的对应关系，暂时只能预览。"
        elif pointer.get("needsCalibration"):
            hint = "请在设备设置中完成指针校准。"
        elif item.get("bluetooth"):
            hint = "已连接蓝牙，指针还未就绪。"
        else:
            hint = "请开启 iPhone 辅助触控，在「设备 → 蓝牙设备」完成配对。"
    ready = state == "ready"
    return dict(id=item["id"], name=item.get("name") or item["id"], width=width, height=height,
                screen_state=state, connected=ready, message=message or ("" if touch else hint),
                backend="USB" if usb else "蓝牙", touch_ready=ready and touch,
                keyboard_ready=ready and keyboard, home_ready=ready and home)


class IPhoneClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = base_url or os.environ.get("BOSS_DASHBOARD_IPHONE_URL", "http://127.0.0.1:7390")

    @property
    def port(self) -> int:
        # 仅在调用手机功能时校验配置，避免可选模块配置错误阻断主服务启动。
        match = re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):([0-9]{1,5})/?", self.base_url)
        if not match or not 1 <= int(match[1]) <= 65535:
            raise IPhoneError("iPhone Use 地址必须是 http://127.0.0.1:端口")
        return int(match[1])

    async def _request(self, path: str, *, device: str | None = None,
                       body: dict | None = None) -> dict | bytes:
        url = f"http://127.0.0.1:{self.port}{path}"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
                async with session.request(
                    "POST" if body is not None else "GET", url,
                    json=body, params={"device": device} if device else None,
                    allow_redirects=False,
                ) as response:
                    if response.status != 200:
                        reason = {
                            400: "请确认手机已连接，输入方式已就绪，操作参数有效",
                            404: "请核对设备 ID 及 iPhone Use 版本",
                            409: "设备状态冲突，请检查手机连接和配对",
                            503: "画面或输入尚未就绪，请检查投屏状态",
                        }.get(response.status, "请检查本机 iPhone Use 服务")
                        if response.status == 503 and path == "/screenshot":
                            try:
                                details = await response.json()
                                if isinstance(details, dict):
                                    reason = _capture_error(details.get("error")) or reason
                            except (ValueError, aiohttp.ContentTypeError):
                                pass
                        raise _HTTPError(response.status, reason)
                    if path == "/screenshot":
                        if response.headers.get("X-Device") != device:
                            raise IPhoneError("截图设备与所选设备不符，已丢弃画面")
                        data = await response.read()
                        if response.content_type != "image/jpeg" or not data.startswith(b"\xff\xd8"):
                            raise IPhoneError("未收到有效的 JPEG 手机画面")
                        return data
                    data = await response.json()
                    if not isinstance(data, dict):
                        raise IPhoneError("iPhone Use 响应格式异常，请核对服务版本")
                    return data
        except asyncio.TimeoutError:
            raise IPhoneError("iPhone Use 响应超时，请检查手机当前状态，操作不会自动重试") from None
        except (aiohttp.ContentTypeError, json.JSONDecodeError, UnicodeDecodeError):
            raise IPhoneError("iPhone Use 响应格式异常，请核对本机服务端口") from None
        except aiohttp.ClientError:
            raise IPhoneError("无法连接到本机 iPhone Use，请打开应用并检查端口") from None

    async def overview(self) -> dict:
        # 普通 GET 会唤醒静默模式下已挂起的投屏。USB 数量、采集会话与触控各自独立。
        try:
            result = await self._request("/status")
        except _HTTPError as exc:
            if exc.status != 404:
                raise
            result = await self._request("/devices")
        if not isinstance(result.get("devices"), list):
            raise IPhoneError("iPhone Use 未返回设备列表")
        capture = result.get("capture") or {}
        count = capture.get("usbAttachedCount")
        if type(count) is not int or count < 0:
            count = None
        errors = {s["physicalID"]: _capture_error(s.get("captureError"))
                  for s in capture.get("screens") or [] if isinstance(s, dict) and s.get("physicalID")}
        devices = [_device(item, errors.get(item["id"], "")) for item in result["devices"]
                   if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]]
        message = ""
        if not devices:
            if capture.get("idleSuspended"):
                message = "iPhone Use 正在恢复后台采集，请稍候。"
            elif count == 0:
                message = "请用支持数据传输的 USB 线连接 iPhone，并允许 Mac 连接配件。"
            else:
                message = next((e for e in errors.values() if e), _WAIT)
        return dict(devices=devices, usb_count=count, message=message)

    async def devices(self) -> list[dict]:
        return (await self.overview())["devices"]

    async def screenshot(self, device_id: str) -> bytes:
        if not isinstance(device_id, str) or not device_id.strip():
            raise ValueError("截图需要完整设备 ID")
        return await self._request("/screenshot", device=device_id)

    async def control(self, device_id: str, action: str, params: dict) -> dict:
        if action not in ("tap", "swipe", "type", "home") or not isinstance(params, dict):
            raise ValueError("不支持的手机操作或参数")
        if not isinstance(device_id, str) or not device_id.strip():
            raise ValueError("操作需要完整设备 ID")
        # 上游也接受名字或前缀。只允许完整 ID，避免重新插拔后选中另一台手机。
        device = next((item for item in await self.devices() if item["id"] == device_id), None)
        if device is None:
            raise IPhoneError("目标手机已断开，请刷新设备列表")
        capability = {"home": "home_ready", "type": "keyboard_ready"}.get(action, "touch_ready")
        if not device[capability]:
            raise IPhoneError(device["message"] or "当前输入方式尚不支持这项操作，请检查设备设置")

        def point(suffix: str) -> dict:
            x, y = params.get("x" + suffix), params.get("y" + suffix)
            if not device["width"] or not device["height"]:
                raise IPhoneError("尚未取得手机画面尺寸，请等待投屏就绪")
            if (type(x) not in (int, float) or type(y) not in (int, float)
                    or not 0 <= x < device["width"] or not 0 <= y < device["height"]):
                raise ValueError("操作坐标必须位于手机原始画面内")
            return {"x": x, "y": y}

        body = {"device": device_id}
        if action == "tap":
            body.update(point(""))
        elif action == "swipe":
            duration = params.get("duration_ms", 300)
            if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
                raise ValueError("滑动时长必须是正数，单位为毫秒")
            body.update(points=[point("1"), point("2")], duration=duration / 1000)
        elif action == "type":
            if not isinstance(params.get("text"), str) or not params["text"]:
                raise ValueError("输入文字不能为空")
            body["text"] = params["text"]
        result = await self._request("/" + action, body=body)
        if result.get("ok") is not True or result.get("device") != device_id:
            raise IPhoneError("未收到指定设备的确认，请直接查看手机画面")
        return {"ok": True, "device": device_id}
