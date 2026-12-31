from pathlib import Path

from boss_dashboard.db import Database
from boss_dashboard.models import Anchor
from boss_dashboard.transcriber import _timestamp, _to_srt


def test_anchor_and_session(tmp_path: Path):
    db = Database(tmp_path / "test.sqlite3")
    anchor_id = db.add_anchor(Anchor(None, "主播A", "https://live.douyin.com/test"))
    assert db.get_anchor(anchor_id).name == "主播A"
    session = db.create_session(anchor_id, tmp_path / "session", "https://stream", {"is_live": True})
    db.finish_session(session.id, "completed", tmp_path / "video.mp4", tmp_path / "text.txt")
    assert db.recent_sessions(1)[0]["status"] == "completed"
    db.close()


def test_srt_timestamp():
    assert _timestamp(61.25) == "00:01:01,250"
    assert "00:00:00,000 --> 00:00:01,500" in _to_srt([{"start": 0, "end": 1.5, "text": "测试"}])

