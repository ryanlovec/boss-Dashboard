"""旧版转写含非有限值时，保留原件并恢复本地归档和复盘队列。"""
import asyncio
import json
from contextlib import closing
from unittest.mock import AsyncMock

import pytest
from aiohttp.test_utils import TestClient, TestServer

from boss_dashboard import review
from boss_dashboard.codex_bridge import ReviewTools
from boss_dashboard.dashboard import Dashboard
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor
from boss_dashboard.server import application
from boss_dashboard.service import MonitoringService


LEGACY_ERROR = "归档失败，Out of range float values are not JSON compliant: nan。原始文件已保留"
ORIGINAL = """{"segments":[
    {"start":0,"end":1.5,"text":"欢迎新朋友。","avg_logprob":NaN,
     "diagnostics":[{"scores":[Infinity,-Infinity,1e999,0,-0.25],"label":"NaN"}]},
    {"start":NaN,"end":2,"text":"缺少开始时间。"},
    {"start":3,"end":Infinity,"text":"缺少结束时间。"},
    {"start":4.25,"end":6,"text":"看这里。","avg_logprob":-0.125}
]}""".encode()
EXPECTED = [(0, "欢迎新朋友。"), (4.25, "看这里。")]


def failed_session(db, anchor, folder, error=LEGACY_ERROR, manual=False):
    folder.mkdir()
    video = folder / "直播录像.mp4"
    video.write_bytes(b"original video")
    (folder / "原始文字稿.json").write_bytes(ORIGINAL)
    sid = db.create_session(anchor, folder, "", {}).id
    db.finish_session(sid, "error", video_path=video, error=error)
    db.update_session(sid, manual_review=manual, attempts=1, retry_at=100, summary={"duration": 10})
    return sid


def test_recovery_is_once_only_and_leaves_other_errors_alone(tmp_path):
    path = ReviewTools(tmp_path).path
    with closing(Database(path)) as db:
        anchor = db.add_anchor(Anchor(None, "测试主播", ""))
        sid = failed_session(db, anchor, tmp_path / "旧场次")
        other = failed_session(db, anchor, tmp_path / "其他异常", "归档失败，录像无法解码。原始文件已保留")
        missing = db.create_session(anchor, tmp_path / "无录像", "", {}).id
        db.finish_session(missing, "error", error=LEGACY_ERROR)
        previous = db.session(other)
        db.recover()
        assert db.pending(0) == sid
        assert db.session(other) == previous
        assert db.session(missing)["status"] == "error"
        # 同一场再次遇到同文错误，重启不应形成无限的重试循环。
        db.update_session(sid, status="error", error=LEGACY_ERROR, attempts=1, retry_at=100)

    with closing(Database(path)) as db:
        db.recover()
        assert db.pending(0) is None
        assert db.session(sid)["status"] == "error"
        assert db.session(other) == previous


def strict_json(raw):
    def invalid(token):
        pytest.fail(f"JSON 含非法数值 {token}")

    value = json.loads(raw, parse_constant=invalid)
    json.dumps(value, allow_nan=False)  # 也检查 1e999 这类溢出的合法数字字面量。
    return value


async def read_json(client, path):
    response = await client.get(path)
    body = await response.read()
    assert response.status == 200, body
    return strict_json(body)


@pytest.mark.parametrize("automatic,manual", [(False, False), (False, True), (True, False)])
def test_failed_archive_is_readable_before_and_after_reprocessing(tmp_path, monkeypatch, automatic, manual):
    tools = ReviewTools(tmp_path)
    folder = tmp_path / "历史录像"
    monkeypatch.setattr(review, "duration_of", AsyncMock(return_value=10))
    monkeypatch.setattr(review.vision, "extract_frames", AsyncMock(return_value=[]))
    monkeypatch.setattr(review.motion, "analyze", AsyncMock(return_value={"samples": [], "summary": []}))

    async def exercise(db, sid):
        service = MonitoringService(db, tmp_path)
        path = f"/api/sessions/{sid}"
        async with TestClient(TestServer(application(Dashboard(db, service)))) as client:
            # 首次打开时还没有时间轴，详情必须可以直接读取旧原稿。
            before = await read_json(client, path)
            assert before["session"]["status"] == "error"
            assert [(s["start"], s["text"]) for s in before["segments"]] == EXPECTED
            first = before["segments"][0]
            assert first["avg_logprob"] is None
            assert first["diagnostics"] == [{"scores": [None, None, None, 0, -0.25], "label": "NaN"}]
            assert not (folder / "时间轴.json").exists()
            db.recover()
            assert db.pending(0) == sid
            assert db.session(sid)["error"] is None
            assert bool(db.session(sid)["manual_review"]) == manual
            db.update_session(sid, status="processing")
            await review.process(db, sid)

            detail = await read_json(client, path)
            assert detail["session"]["status"] == "pending_review"
            assert detail["session"]["error"] is None
            assert any("2 条字幕" in warning for warning in detail["report"]["warnings"])
            timeline = strict_json((folder / "时间轴.json").read_bytes())
            assert [(s["start"], s["text"]) for s in timeline] == EXPECTED
            assert timeline[-1]["avg_logprob"] == -0.125
            exported = await read_json(client, path + "/export/json")
            assert exported["segments"] == detail["segments"] == timeline
            analysis = await read_json(client, path + "/analysis")
            coaching = await read_json(client, path + "/coaching")
            material = tools.materials(sid)
            for rows in (analysis, coaching["rows"], material["samples"]):
                assert [(row["time"], row["quote"]) for row in rows] == EXPECTED

    with closing(Database(tools.path)) as db:
        db.configure(codex_enabled=automatic, images_enabled=False, monitoring=False, full_review=True)
        preferences = db.settings()
        anchor = db.add_anchor(Anchor(None, "测试主播", "", auto_monitor=False, auto_record=False))
        sid = failed_session(db, anchor, folder, manual=manual)
        asyncio.run(exercise(db, sid))
        assert db.settings() == preferences
        assert db.claim_review(0) == (sid if automatic or manual else None)
    assert (folder / "原始文字稿.json").read_bytes() == ORIGINAL
    assert (folder / "直播录像.mp4").read_bytes() == b"original video"
