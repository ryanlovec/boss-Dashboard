from __future__ import annotations

import asyncio
from typing import Any

from .models import StreamSnapshot


class StreamGetUnavailable(RuntimeError):
    pass


class DouyinStreamSource:
    """只封装 StreamGet 的官方公开调用，录制端不依赖网页或桌面投屏。"""

    def __init__(self, cookies: str | None = None, proxy: str | None = None,
                 quality: str = "OD"):
        try:
            from streamget import DouyinLiveStream
        except ImportError as exc:
            raise StreamGetUnavailable(
                "缺少 streamget。请安装 `pip install 'boss-dashboard[stream]'`"
            ) from exc
        kwargs = {}
        if cookies:
            kwargs["cookies"] = cookies
        if proxy:
            kwargs["proxy"] = proxy
        self._live = DouyinLiveStream(**kwargs)
        self.quality = quality

    async def inspect(self, room_url: str) -> StreamSnapshot:
        data: dict[str, Any] = await self._live.fetch_web_stream_data(room_url, process_data=True)
        if not data.get("is_live"):
            return StreamSnapshot(False, anchor_name=str(data.get("anchor_name", "")), raw=data)
        stream = await self._live.fetch_stream_url(data, self.quality)
        record_url = getattr(stream, "record_url", "") or getattr(stream, "flv_url", "") or getattr(stream, "m3u8_url", "")
        return StreamSnapshot(
            True,
            anchor_name=str(getattr(stream, "anchor_name", "") or data.get("anchor_name", "")),
            title=str(getattr(stream, "title", "") or data.get("title", "")),
            record_url=record_url,
            flv_url=str(getattr(stream, "flv_url", "") or ""),
            m3u8_url=str(getattr(stream, "m3u8_url", "") or ""),
            raw=_stream_to_dict(stream, data),
        )

    def inspect_sync(self, room_url: str) -> StreamSnapshot:
        return asyncio.run(self.inspect(room_url))


def _stream_to_dict(stream: Any, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        return {key: getattr(stream, key) for key in (
            "platform", "anchor_name", "is_live", "title", "quality", "m3u8_url",
            "flv_url", "record_url", "live_url", "extra"
        ) if hasattr(stream, key)}
    except Exception:
        return fallback

