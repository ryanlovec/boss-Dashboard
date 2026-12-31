import asyncio
from contextlib import closing
from contextvars import copy_context
from unittest.mock import AsyncMock

import pytest

from boss_dashboard import analytics, motion, processing, review, transcriber, vision
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor


def test_progress_queue_and_codex_count_only_submitted_batches():
    row = dict(id=1, directory="a", status="queued", review_batch=2, review_total=3)
    queued = processing.progress(row)
    assert queued["index"] == 1 and not queued["active"] and queued["done"] is None
    assert queued["steps"] == ["录像归档", "语音转写", "关键帧", "动作识别", "逐句对齐", "文字预筛", "Codex 复盘"]
    for status in ("pending_review", "reviewing"):
        state = processing.progress(dict(row, status=status))
        assert state["stage"] == "codex" and state["index"] == 7
        assert state["active"] == (status == "reviewing")
        assert (state["done"], state["total"]) == (1, 3)
        assert "第 2 批" in state["detail"]
    for status in ("completed", "error", "recording"):
        assert processing.progress(dict(row, status=status)) is None


def test_isolated_tasks_and_late_worker_updates():
    rows = [dict(id=1, directory=name, status="processing") for name in ("a", "b")]

    async def run(row, stage):
        with processing.track(row):
            await asyncio.to_thread(processing.update, stage, "处理中", 1, 2)
            await asyncio.sleep(0)
            state = await asyncio.to_thread(processing.progress, row)
            assert (state["stage"], state["done"], state["total"]) == (stage, 1, 2)
            return copy_context()

    async def both():
        return await asyncio.gather(run(rows[0], "frames"), run(rows[1], "motion"))

    stale, _ = asyncio.run(both())
    with processing.track(rows[0]):
        stale.run(processing.update, "motion", "旧任务迟到的消息")
        assert processing.progress(rows[0])["stage"] == "archive"


def test_progress_across_chunks_and_resume(tmp_path, monkeypatch):
    row = dict(id=1, directory=str(tmp_path), status="processing")
    path = tmp_path / "video.mp4"
    path.touch()
    observed = []

    def capture():
        state = processing.progress(row)
        observed.append((state["stage"], state["done"], state["total"]))

    def recognize(*args):
        capture()
        return dict(text="", segments=[])

    async def observe(*args):
        capture()
        return [dict(time=0, people=0)] if args[2] == 0 else []

    async def extract(tool, *args):
        if tool == "ffprobe":
            return b'{"streams":[{}],"format":{"duration":"301"}}'
        capture()

    model = transcriber.LocalTranscriber(chunk_seconds=1)
    monkeypatch.setattr(transcriber, "_audio_frames", lambda _: transcriber.SAMPLE_RATE + 1)
    monkeypatch.setattr(model, "_recognize", recognize)
    monkeypatch.setattr(motion, "_observe", observe)
    monkeypatch.setattr(vision, "_capture", extract)
    with processing.track(row):
        asyncio.run(model._transcribe_chunks(path))
        with pytest.raises(RuntimeError, match="未提取"):
            asyncio.run(vision.extract_frames(path, tmp_path, 5, []))
        for _ in range(2):
            asyncio.run(motion._measure(path, tmp_path, [], 301, 1))
    assert observed == [("transcribe", 0, 2), ("transcribe", 1, 2), ("frames", 0, 2),
                        ("frames", 1, 2), ("motion", 0, 2), ("motion", 1, 2), ("motion", 1, 2)]


def test_review_cancellation_cleanup_and_retry(tmp_path, monkeypatch):
    with closing(Database(tmp_path / "test.db")) as db:
        anchor = db.add_anchor(Anchor(None, "测试", "", auto_transcribe=False))
        sid = db.create_session(anchor, tmp_path, "", {}).id
        db.update_session(sid, status="processing")
        row = db.session(sid)
        (tmp_path / "直播录像.mp4").write_bytes(b"video")
        analytics.save_json(tmp_path / "导入文字稿.json",
                            dict(segments=[dict(start=0, end=1, text="欢迎")]))
        monkeypatch.setattr(review, "duration_of", AsyncMock(return_value=2))
        monkeypatch.setattr(vision, "extract_frames", AsyncMock(return_value=[]))

        async def cancel(*args):
            assert processing.progress(row)["stage"] == "motion"
            raise asyncio.CancelledError()

        monkeypatch.setattr(motion, "analyze", cancel)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(review.process(db, sid))
        assert processing.progress(row)["stage"] == "archive"
        monkeypatch.setattr(motion, "analyze", AsyncMock(return_value=dict(samples=[], summary=[])))
        asyncio.run(review.process(db, sid))
        assert processing.progress(row)["stage"] == "archive"
        state = processing.progress(db.session(sid))
        assert state["stage"] == "codex" and not state["active"] and state["total"] == 1
