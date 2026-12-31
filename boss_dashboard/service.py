from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path

from . import codex_client, review
from .codex_bridge import ReviewTools, analyze
from .analytics import save_json
from .db import Database
from .desktop_updates import DesktopUpdates
from .dycast import DycastReceiver
from .models import Anchor, LiveSession, StreamSnapshot, utc_now
from .portals import Portals
from .recorder import StreamRecorder
from .streamcap_adapter import DouyinStreamSource

log = logging.getLogger(__name__)


def new_directory(root: Path, anchor: Anchor) -> Path:
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", anchor.name).strip(". ")[:64]
    now = datetime.now()
    folder = root / f"{anchor.id}-{safe}" / now.strftime("%Y-%m-%d") / now.strftime("%H点%M分%S秒-%f")
    folder.mkdir(parents=True, exist_ok=False)
    return folder


class MonitoringService:
    def __init__(self, db: Database, storage_root: Path, poll_seconds: int | None = None,
                 cookies: str | None = None, proxy: str | None = None):
        self.db = db
        self.storage_root = storage_root.absolute()
        self.poll_seconds = poll_seconds
        self.cookies = cookies or os.getenv("BOSS_DASHBOARD_DOUYIN_COOKIE")
        self.proxy = proxy
        self.source = None
        self.recorder = None
        self.stop_event = asyncio.Event()
        self.active: dict[int, LiveSession] = {}
        self.status: dict[int, dict] = {}
        self.workers: dict[int, tuple[Anchor, asyncio.Event, asyncio.Task]] = {}
        self.receiver = None
        self.receiver_error = None
        self.wakeup = asyncio.Event()
        self.job_ready = asyncio.Event()
        self.review_ready = asyncio.Event()
        self.portals = Portals(db, self.job_ready, self.review_ready)
        self.updates = DesktopUpdates(self)
        self.reviews = ReviewTools(db.path.parent)
        self.routes: dict[str, int] = {}

    def interval(self):
        return self.poll_seconds or self.db.settings()["poll_seconds"]

    async def inspect(self, anchor):
        if self.source is None:
            self.source = DouyinStreamSource(cookies=self.cookies, proxy=self.proxy)
        return await asyncio.wait_for(self.source.inspect(anchor.room_url), 50)

    async def configure_receiver(self):
        if self.receiver:
            await self.receiver.close()
            self.receiver = None
        self.receiver_error = None
        port = self.db.settings()["dycast_port"]
        if port:
            try:
                receiver = DycastReceiver(port, self.on_event)
                await receiver.start()
                self.receiver = receiver
            except OSError:
                self.receiver_error = "Dycast 接收端口不可用，请更换端口"

    def on_event(self, room: str, event: dict):
        aid = self.routes.get(room)
        if aid is None:
            return
        if "online" in event:
            self.status.setdefault(aid, {})["online"] = event["online"]
        session = self.active.get(aid)
        if session:
            try:
                with (session.directory / "现场互动.jsonl").open("a", encoding="utf8") as f:
                    f.write(json.dumps(event, ensure_ascii=False) + "\n")
            except OSError:
                self.status.setdefault(aid, {})["error"] = "互动数据写入失败，请检查磁盘"

    async def run(self) -> None:
        self.storage_root.mkdir(parents=True, exist_ok=True)
        self.portals.recover()
        self.db.recover()
        await self.configure_receiver()
        jobs = asyncio.create_task(self.postprocess())
        analysis = asyncio.create_task(self.review_pending())
        reports = asyncio.create_task(self.portals.run())
        updates = asyncio.create_task(self.updates.run())
        try:
            while not self.stop_event.is_set():
                self.wakeup.clear()
                self.reconcile()
                try:
                    await asyncio.wait_for(self.wakeup.wait(), timeout=2)
                except asyncio.TimeoutError:
                    pass
        finally:
            self.stop_event.set()
            for _, end, _ in self.workers.values():
                end.set()
            jobs.cancel()
            analysis.cancel()
            reports.cancel()
            updates.cancel()
            await asyncio.gather(jobs, analysis, reports, updates, *(w[2] for w in self.workers.values()),
                                 return_exceptions=True)
            if self.receiver:
                await self.receiver.close()

    def reconcile(self):
        enabled = self.db.settings()["monitoring"]
        desired = {a.id: a for a in self.db.list_anchors() if enabled and a.auto_monitor and a.room_url}
        for aid, (anchor, end, task) in list(self.workers.items()):
            updated = desired.get(aid)
            if task.done():
                if not task.cancelled() and task.exception():
                    log.warning("主播 %s 监控异常，已重新调度", aid)
                self.workers.pop(aid)
                self.status.pop(aid, None)
            elif not updated or anchor.room_url != updated.room_url or anchor.auto_record != updated.auto_record:
                end.set()
        for aid, anchor in desired.items():
            if aid not in self.workers:
                stop = asyncio.Event()
                self.workers[aid] = anchor, stop, asyncio.create_task(self.monitor_anchor(anchor, stop))
        self.routes = {a.room_url.rsplit("/", 1)[-1]: aid for aid, (a, end, _) in self.workers.items()
                       if not end.is_set()}

    async def monitor_anchor(self, anchor: Anchor, stop: asyncio.Event) -> None:
        aid = anchor.id
        op = self.status.setdefault(aid, {})
        while not stop.is_set():
            try:
                snapshot = await self.inspect(anchor)
                if stop.is_set():
                    break
                op.update(monitor_status="live" if snapshot.is_live else "offline", error=None)
                if not snapshot.is_live:
                    op.pop("online", None)
                if snapshot.is_live and snapshot.record_url and anchor.auto_record and not self.updates.restarting:
                    await self._record_one(anchor, snapshot, stop)
            except Exception as exc:
                op.update(monitor_status="error", error=f"监控失败（{type(exc).__name__}），将自动重试")
            try:
                await asyncio.wait_for(stop.wait(), self.interval())
            except asyncio.TimeoutError:
                pass

    async def _record_one(self, anchor: Anchor, snapshot: StreamSnapshot, end: asyncio.Event):
        if self.recorder is None:
            self.recorder = StreamRecorder()
        folder = new_directory(self.storage_root, anchor)
        session = self.db.create_session(anchor.id, folder, snapshot.record_url, snapshot.raw or {})
        self.active[anchor.id] = session
        op = self.status[anchor.id]
        spans = []
        ending = asyncio.create_task(end.wait())
        record_task = None
        stop = asyncio.Event()
        offline = failures = 0
        try:
            while not end.is_set():
                if record_task is None and snapshot.is_live and snapshot.record_url:
                    path = folder / f"原始录像-{len(spans)+1:05}.ts"
                    spans.append(dict(start=time.time(), file=path.name))
                    save_json(folder / "录制分段.json", spans)
                    stop = asyncio.Event()
                    record_task = asyncio.create_task(self.recorder.record(snapshot.record_url, path, stop))
                waiting = [ending] + ([record_task] if record_task else [])
                done, _ = await asyncio.wait(waiting, timeout=self.interval(),
                                             return_when=asyncio.FIRST_COMPLETED)
                if ending in done:
                    break
                if record_task in done:
                    outcome = await asyncio.gather(record_task, return_exceptions=True)
                    record_task = None
                    failures = failures + 1 if isinstance(outcome[0], BaseException) else 0
                    if failures >= 4:
                        op.update(error="拉流连续失败，结束本次录制后重新探测")
                        break
                    op.update(error="录制流已结束，正在重新检测")
                    try:
                        await asyncio.wait_for(end.wait(), min(2 ** failures, self.interval()))
                        break
                    except asyncio.TimeoutError:
                        pass
                try:
                    snapshot = await self.inspect(anchor)
                except Exception:
                    op.update(error="房间状态暂时未知，已有录制保持运行")
                    snapshot = StreamSnapshot(False)
                    continue
                if snapshot.is_live:
                    offline = 0
                    op.update(monitor_status="live", error=None)
                else:
                    offline += 1
                    if offline >= 2 or not record_task:
                        op.update(monitor_status="offline", online=None, error=None)
                        break
        finally:
            stop.set()
            ending.cancel()
            await asyncio.gather(ending, *([record_task] if record_task else []), return_exceptions=True)
            self.active.pop(anchor.id, None)
            self.db.finish_session(session.id, "queued")
            self.portals.schedule(session.id)
            self.job_ready.set()

    def enqueue(self, sid: int, *, manual: bool = False):
        self.db.request_processing(sid, manual)
        self.job_ready.set()

    async def review_pending(self):
        """每次只向 Codex 交付一批。暂停、未登录或额度不足均保留本地结果。"""
        while not self.stop_event.is_set() and not self.updates.restarting:
            self.review_ready.clear()
            sid = self.db.claim_review(time.time())
            if sid is None:
                try:
                    await asyncio.wait_for(self.review_ready.wait(), timeout=10)
                except asyncio.TimeoutError:
                    pass
                continue
            try:
                await analyze(self.reviews, sid)
            except asyncio.CancelledError:
                # 提交线程可能已成功写回，只释放尚未完成的任务。
                with self.db.connection:
                    self.db.connection.execute("""UPDATE live_sessions SET status='pending_review',
                        retry_at=0 WHERE id=? AND status='reviewing'""", (sid,))
                raise
            except Exception as exc:
                message = "未能读取或写回复盘材料，请检查本场档案"
                delay = 300
                if isinstance(exc, codex_client.CodexUnavailable):
                    message, delay = str(exc), exc.retry_seconds
                elif isinstance(exc, ValueError):
                    message = "复盘证据或结构校验未通过，已保留本地报告和当前批次"
                attempts = self.db.session(sid)["attempts"] + 1
                if delay != 60:
                    delay = min(3600, delay * 2 ** min(4, attempts-1))
                self.db.update_session(sid, status="pending_review", attempts=attempts,
                                       retry_at=time.time()+delay, error=message)

    async def postprocess(self):
        # SQLite 保存队列，单个消费者限制本地推理内存，并与监控轮询解耦。
        while not self.stop_event.is_set() and not self.updates.restarting:
            self.job_ready.clear()
            sid = self.db.pending(time.time())
            if sid is None:
                try:
                    await asyncio.wait_for(self.job_ready.wait(), timeout=5)
                except asyncio.TimeoutError:
                    pass
                continue
            attempts = self.db.session(sid)["attempts"] + 1
            self.db.update_session(sid, status="processing", attempts=attempts, error=None)
            try:
                await review.process(self.db, sid)
                self.review_ready.set()
            except asyncio.CancelledError:
                self.db.update_session(sid, status="queued", retry_at=0)
                raise
            except Exception as exc:
                retry = attempts < 3 and not isinstance(exc, (ValueError, FileNotFoundError))
                message = str(exc)[:200] if isinstance(exc, ValueError) else type(exc).__name__
                self.db.update_session(sid, status="queued" if retry else "error",
                    retry_at=time.time() + 10 * attempts, error=f"归档失败，{message}。原始文件已保留")
