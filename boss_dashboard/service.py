from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path

from .db import Database
from .models import Anchor
from .recorder import StreamRecorder
from .streamcap_adapter import DouyinStreamSource
from .transcriber import LocalTranscriber


log = logging.getLogger(__name__)


class MonitoringService:
    def __init__(self, db: Database, storage_root: Path, poll_seconds: int = 20,
                 cookies: str | None = None, proxy: str | None = None):
        self.db = db
        self.storage_root = storage_root
        self.poll_seconds = poll_seconds
        self.source = DouyinStreamSource(cookies=cookies, proxy=proxy)
        self.recorder = StreamRecorder()
        self.transcriber = LocalTranscriber()
        self.stop_event = asyncio.Event()

    async def run(self) -> None:
        self.storage_root.mkdir(parents=True, exist_ok=True)
        workers = [asyncio.create_task(self.monitor_anchor(anchor)) for anchor in self.db.list_anchors()
                   if anchor.auto_monitor]
        if not workers:
            log.warning("没有启用自动监控的主播")
        try:
            await self.stop_event.wait()
        finally:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    async def monitor_anchor(self, anchor: Anchor) -> None:
        active = False
        while not self.stop_event.is_set():
            try:
                snapshot = await self.source.inspect(anchor.room_url)
                if snapshot.is_live and snapshot.record_url and not active and anchor.auto_record:
                    active = True
                    await self._record_one(anchor, snapshot)
                    active = False
                elif not snapshot.is_live:
                    active = False
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("监控主播失败: %s", anchor.name)
                await asyncio.sleep(min(self.poll_seconds * 2, 120))
            await asyncio.sleep(self.poll_seconds)

    async def _record_one(self, anchor: Anchor, snapshot) -> None:
        started = datetime.now().strftime("%Y-%m-%d")
        session_dir = self.storage_root / anchor.name / started / datetime.now().strftime("%H点%M分直播")
        session_dir.mkdir(parents=True, exist_ok=True)
        session = self.db.create_session(anchor.id or 0, session_dir, snapshot.record_url, snapshot.raw or {})
        stop = asyncio.Event()
        recorder_task = None
        try:
            raw_path = session_dir / "原始录像.ts"
            recorder_task = asyncio.create_task(self.recorder.record(snapshot.record_url, raw_path, stop))
            while True:
                await asyncio.sleep(self.poll_seconds)
                latest = await self.source.inspect(anchor.room_url)
                if not latest.is_live:
                    stop.set()
                    break
            await recorder_task
            mp4_path = await self.recorder.remux_mp4(raw_path, session_dir / "直播录像.mp4")
            transcript_path = None
            if anchor.auto_transcribe:
                outputs = await self.transcriber.transcribe(mp4_path, session_dir)
                transcript_path = outputs["txt"]
            self.db.finish_session(session.id, "completed", mp4_path, transcript_path)
        except Exception as exc:
            stop.set()
            if recorder_task is not None and not recorder_task.done():
                try:
                    await asyncio.wait_for(recorder_task, timeout=20)
                except Exception:
                    recorder_task.cancel()
            self.db.finish_session(session.id, "error", error=str(exc))
            log.exception("直播场次失败: %s", anchor.name)

