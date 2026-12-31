"""把 Dycast Desktop 的实时转发与 JSONL 录制统一成按秒计时的事件。"""
from __future__ import annotations

import asyncio
import json
import math
import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from aiohttp import WSMsgType, web


def _room_id(value: object) -> str:
    if value is None or value == "":
        return ""
    if not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError("Dycast 房间号必须是数字")
    return str(value)


def _message_room(item: dict) -> str:
    # roomNum 是网址上的房间号，roomId 是平台内部 ID，两者通常不同。
    return _room_id(item.get("roomNum") or item.get("room_id") or item.get("roomId"))


def _count(value: object) -> int | None:
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        return int(value)
    return None


def _seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("Dycast 时间戳无效")
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Dycast 时间戳无效")
    return seconds / 1000 if seconds >= 1e11 else seconds


def translate(message: dict | list) -> list[dict]:
    """实时批次无时间戳时采用接收时刻。只传递观测值，累计量不当作增量。"""
    received = time.time()
    events = []
    for item in message if isinstance(message, list) else [message]:
        if not isinstance(item, dict):
            raise ValueError("Dycast 批次中应为 JSON 对象")
        event = {}
        method = item.get("method")
        room = item.get("room")
        if isinstance(room, dict):
            online = _count(room.get("audienceCount"))
            if online is not None:
                event["online"] = online
        if method in ("WebcastChatMessage", "WebcastEmojiChatMessage"):
            event["comments"] = 1
            if isinstance(item.get("content"), str):
                event["text"] = item["content"]
        elif method == "WebcastMemberMessage":
            event["entered"] = 1
        elif method == "WebcastSocialMessage":
            event["follows"] = 1
        elif method == "WebcastLikeMessage":
            # Dycast 将本次点赞量放在文案里，room.likeCount 是整场累计。
            likes = _count(item.get("count"))
            if likes is None:
                match = re.search(r"点赞了[（(]([0-9]+)[）)]", str(item.get("content", "")))
                likes = int(match[1]) if match else None
            if likes is not None:
                event["likes"] = likes
        elif method == "WebcastGiftMessage":
            gift = item.get("gift")
            if isinstance(gift, dict) and gift.get("repeatEnd") in (None, 0, "0"):
                gifts = _count(gift.get("count"))
                if gifts is not None:
                    event["gifts"] = gifts
        if event:
            event["timestamp"] = _seconds(item.get("timestamp", received))
            if room_id := _message_room(item):
                event["room_id"] = room_id
            events.append(event)
    return events


def _route(payload: dict | list, room_id: str, *, archive: bool = False) -> tuple[str, list[dict]]:
    # 先检查整个批次。若一个连接混入其他房间，整批拒收，防止部分写入。
    for item in payload if isinstance(payload, list) else [payload]:
        if not isinstance(item, dict):
            raise ValueError("消息应为 JSON 对象")
        incoming = _message_room(item)
        if incoming and room_id and incoming != room_id:
            raise ValueError("消息房间号与当前房间不符")
        room_id = room_id or incoming
        if archive and item.get("method") and "timestamp" not in item:
            raise ValueError("录制消息缺少时间戳")
    events = translate(payload)
    if events and not room_id and not archive:
        raise ValueError("缺少房间号，请指定所属直播间")
    if room_id:
        for event in events:
            event["room_id"] = room_id
    return room_id, events


def read_jsonl(path: Path, room_id: str = "") -> Iterator[dict]:
    """离线档案可只绑定到指定场次。文件内出现的房间号必须一致。"""
    room_id = _room_id(room_id)
    with Path(path).open(encoding="utf-8-sig") as source:
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                room_id, events = _route(json.loads(line), room_id, archive=True)
            except json.JSONDecodeError:
                raise ValueError(f"Dycast 第 {number} 行不是有效的 JSON") from None
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"Dycast 第 {number} 行，{exc}") from None
            yield from events


class DycastReceiver:
    """仅监听回环地址，每个 WebSocket 连接单独绑定一个房间。"""

    def __init__(self, port: int, on_event: Callable[[str, dict], None]):
        self.port = port
        self.on_event = on_event
        self._runner: web.AppRunner | None = None
        self._connections: set[web.WebSocketResponse] = set()

    async def start(self) -> None:
        if self._runner is not None:
            return
        app = web.Application()
        for route in ("/", "/dycast", "/{room_id:[0-9]+}", "/dycast/{room_id:[0-9]+}"):
            app.router.add_get(route, self._receive)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", self.port).start()
        except (OSError, asyncio.CancelledError):
            await runner.cleanup()
            raise
        self._runner = runner
        self.port = runner.addresses[0][1]

    async def close(self) -> None:
        if self._runner is None:
            return
        for site in list(self._runner.sites):
            await site.stop()
        await asyncio.gather(*(ws.close(code=1001) for ws in self._connections.copy()))
        await self._runner.cleanup()
        self._runner = None

    async def _receive(self, request: web.Request) -> web.WebSocketResponse:
        # Dycast 的原生中继使用直播站点的 Origin，拒绝其他网页发起的连接。
        if request.headers.get("Origin") not in (None, "https://live.douyin.com"):
            raise web.HTTPForbidden()
        room_id = request.match_info.get("room_id", "")
        socket = web.WebSocketResponse(heartbeat=30)
        await socket.prepare(request)
        self._connections.add(socket)
        try:
            async for frame in socket:
                if frame.type != WSMsgType.TEXT:
                    continue
                try:
                    room_id, events = _route(frame.json(), room_id)
                except (ValueError, OverflowError):
                    await socket.close(code=1008, message=b"Invalid Dycast payload or room")
                    break
                for event in events:
                    self.on_event(room_id, event)
        finally:
            self._connections.discard(socket)
        return socket
