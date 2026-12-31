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
                            503: "画面或输入尚未就绪，请解锁手机并检查 USB 投屏",
                        }.get(response.status, "请检查本机 iPhone Use 服务")
                        raise IPhoneError(f"iPhone Use 请求失败（HTTP {response.status}），{reason}")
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

    async def devices(self) -> list[dict]:
        result = await self._request("/devices")
        if not isinstance(result.get("devices"), list):
            raise IPhoneError("iPhone Use 未返回设备列表")
        # 上游枚举当前已接入的投屏设备，蓝牙是否配对和投屏连接是两个独立状态。
        return [
            {"id": item["id"], "name": item.get("name") or item["id"],
             "width": item.get("width"), "height": item.get("height"), "connected": True}
            for item in result["devices"]
            if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]
        ]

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
