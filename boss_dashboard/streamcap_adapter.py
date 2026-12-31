from __future__ import annotations

import asyncio
import logging
import re
from contextvars import ContextVar
from types import FunctionType, MethodType
from urllib.parse import urlsplit

from .models import StreamSnapshot


class StreamGetUnavailable(RuntimeError):
    pass


class StreamProbeError(RuntimeError):
    """探测结果不可靠，调用方应保留当前录制并稍后重试。"""


def validate_room_url(room_url: str) -> str:
    match = re.fullmatch(r"https://live\.douyin\.com/([0-9]+)/?(?:[?#].*)?",
                         room_url.strip(), re.IGNORECASE | re.ASCII)
    if not match:
        raise ValueError("请填写抖音直播间地址，格式为 https://live.douyin.com/数字房间号")
    return "https://live.douyin.com/" + match[1]


def _media_url(value: object) -> str:
    if isinstance(value, str) and value and not re.search(r"[\s\x00-\x1f]", value):
        try:
            parts = urlsplit(value)
            if parts.scheme in ("http", "https") and parts.hostname and parts.username is None:
                return value
        except ValueError:
            pass
    return ""


# HTTPX 的 INFO 日志含完整签名地址。只屏蔽本次探测产生的请求日志。
_probing = ContextVar("boss_stream_probe", default=False)


def _allow_log(record: logging.LogRecord) -> bool:
    return not _probing.get()


def _configure_requests(live, cookies: str | None) -> None:
    """StreamGet 4.0.10 的默认请求关闭证书校验，且会把房间 Cookie 送到媒体主机。"""
    import httpx
    from streamget.utils import handle_proxy_addr

    async def room_request(url, proxy_addr, headers):
        if not url.startswith("https://live.douyin.com/webcast/room/web/enter/?"):
            raise StreamProbeError("房间请求地址异常")
        if cookies:
            headers = {**headers, "cookie": cookies}
        async with httpx.AsyncClient(proxy=handle_proxy_addr(proxy_addr), timeout=20) as client:
            response = await client.get(url, headers=headers, follow_redirects=False)
            response.raise_for_status()
            return response.text

    async def media_status(url, proxy_addr, headers):
        if not _media_url(url):
            return False
        try:
            async with httpx.AsyncClient(proxy=handle_proxy_addr(proxy_addr), timeout=10) as client:
                response = await client.head(url, headers={"user-agent": headers["user-agent"]})
                return response.is_success or response.is_redirect
        except httpx.HTTPError:
            return False

    # SDK 没有传输层参数。单独绑定到本实例，保留 SDK 的房间解析与画质选择，
    # 避免覆盖模块级全局变量干扰并发主播或同进程的其他调用。
    for name, transport, replacement in (
        ("_get_web_stream_data", "async_req", room_request),
        ("fetch_stream_url", "get_response_status", media_status),
    ):
        method = getattr(live, name).__func__
        if transport not in method.__code__.co_names:
            raise StreamGetUnavailable("StreamGet 接口不匹配，请安装 streamget==4.0.10")
        bound = FunctionType(method.__code__, {**method.__globals__, transport: replacement},
                             name, method.__defaults__, method.__closure__)
        setattr(live, name, MethodType(bound, live))
    logging.getLogger("httpx").addFilter(_allow_log)


class DouyinStreamSource:
    """房间登录态只用于查询抖音直播间，媒体地址仅在内存中交给录制器。"""

    def __init__(self, cookies: str | None = None, proxy: str | None = None,
                 quality: str = "OD"):
        try:
            from streamget import DouyinLiveStream
        except ImportError as exc:
            raise StreamGetUnavailable(
                "缺少 streamget。请安装 `pip install 'boss-dashboard[stream]'`"
            ) from exc
        self._live = DouyinLiveStream(proxy_addr=proxy)
        _configure_requests(self._live, cookies)
        self.quality = quality

    async def inspect(self, room_url: str) -> StreamSnapshot:
        url = validate_room_url(room_url)
        token = _probing.set(True)
        try:
            data = await self._live.fetch_web_stream_data(url, process_data=True)
            status = data.get("status")
            name, title = str(data.get("anchor_name") or ""), str(data.get("title") or "")
            if status == 4:
                return StreamSnapshot(False, name, title, raw={"is_live": False})
            if status != 2:
                raise StreamProbeError("直播间状态未知，请稍后重新检测")
            stream = await self._live.fetch_stream_url(data, self.quality)
            flv = _media_url(stream.flv_url)
            hls = _media_url(stream.m3u8_url)
            record = _media_url(stream.record_url) or flv or hls
            if not stream.is_live or not record:
                raise StreamProbeError("主播已开播，暂未取得可用直播流")
            return StreamSnapshot(
                True, name, title, record, flv, hls,
                raw={"is_live": True, "has_flv": bool(flv), "has_m3u8": bool(hls)},
            )
        except StreamProbeError:
            raise
        except Exception:
            raise StreamProbeError("无法获取直播信息，请检查网络、房间地址或登录状态") from None
        finally:
            _probing.reset(token)

    def inspect_sync(self, room_url: str) -> StreamSnapshot:
        return asyncio.run(self.inspect(room_url))

