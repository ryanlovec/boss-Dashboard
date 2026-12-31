from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from uuid import uuid4

from .models import Anchor, LiveSession, utc_now


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS anchors (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    room_url TEXT NOT NULL UNIQUE, team TEXT NOT NULL DEFAULT '',
    auto_monitor INTEGER NOT NULL DEFAULT 1, auto_record INTEGER NOT NULL DEFAULT 1,
    auto_transcribe INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anchor_id INTEGER NOT NULL REFERENCES anchors(id),
    started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL,
    directory TEXT NOT NULL, stream_url TEXT NOT NULL, raw_stream_json TEXT,
    video_path TEXT, transcript_path TEXT, error TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_anchor_started
    ON live_sessions(anchor_id, started_at DESC);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES live_sessions(id),
    time REAL NOT NULL, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

DEFAULTS = dict(model="gpt-6-luna", dimensions=[], cloud_enabled=False, images_enabled=False,
                frame_interval=10, poll_seconds=20, dycast_port=0, monitoring=True, full_review=False, max_requests=6)


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        with self.connection:
            for table, additions in {
                "anchors": {"phone_id": "TEXT NOT NULL DEFAULT ''"},
                "live_sessions": {"summary": "TEXT", "attempts": "INTEGER NOT NULL DEFAULT 0",
                                  "retry_at": "REAL NOT NULL DEFAULT 0"},
            }.items():
                names = {r[1] for r in self.connection.execute(f"PRAGMA table_info({table})")}
                for name, definition in additions.items():
                    if name not in names:
                        self.connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    def close(self) -> None:
        self.connection.close()

    def settings(self) -> dict:
        return DEFAULTS | {row[0]: json.loads(row[1]) for row in
                           self.connection.execute("SELECT key,value FROM preferences") if row[0] in DEFAULTS}

    def configure(self, **values) -> None:
        with self.connection:
            self.connection.executemany("INSERT OR REPLACE INTO preferences VALUES (?,?)",
                                        [(k, json.dumps(v)) for k, v in values.items() if k in DEFAULTS])

    @staticmethod
    def _anchor(row: sqlite3.Row) -> Anchor:
        url = row["room_url"]
        return Anchor(row["id"], row["name"], "" if url.startswith("local:") else url,
                      row["team"], bool(row["auto_monitor"]), bool(row["auto_record"]),
                      bool(row["auto_transcribe"]), row["phone_id"])

    def add_anchor(self, anchor: Anchor) -> int:
        now = utc_now()
        with self.connection:
            cur = self.connection.execute(
                """INSERT INTO anchors (name,room_url,team,auto_monitor,auto_record,auto_transcribe,
                   phone_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                (anchor.name, anchor.room_url or f"local:{uuid4()}", anchor.team,
                 anchor.auto_monitor, anchor.auto_record, anchor.auto_transcribe,
                 anchor.phone_id, now, now))
        return int(cur.lastrowid)

    def update_anchor(self, anchor: Anchor) -> None:
        with self.connection:
            self.connection.execute(
                """UPDATE anchors SET name=?,room_url=?,team=?,auto_monitor=?,auto_record=?,
                   auto_transcribe=?,phone_id=?,updated_at=? WHERE id=?""",
                (anchor.name, anchor.room_url or f"local:{anchor.id}", anchor.team, anchor.auto_monitor,
                 anchor.auto_record, anchor.auto_transcribe, anchor.phone_id, utc_now(), anchor.id))

    def delete_anchor(self, anchor_id: int) -> None:
        if self.connection.execute("SELECT 1 FROM live_sessions WHERE anchor_id=?", (anchor_id,)).fetchone():
            raise ValueError("该主播已有直播档案，请关闭自动监控以保留历史数据")
        with self.connection:
            self.connection.execute("DELETE FROM anchors WHERE id=?", (anchor_id,))

    def list_anchors(self) -> list[Anchor]:
        return [self._anchor(r) for r in self.connection.execute("SELECT * FROM anchors ORDER BY id")]

    def get_anchor(self, anchor_id: int) -> Anchor:
        row = self.connection.execute("SELECT * FROM anchors WHERE id=?", (anchor_id,)).fetchone()
        if row is None:
            raise KeyError("主播不存在")
        return self._anchor(row)

    def create_session(self, anchor_id: int, directory: Path, stream_url: str,
                       raw: dict[str, Any]) -> LiveSession:
        started = utc_now()
        # Signed URLs and platform payloads are never needed to resume a local recording.
        metadata = {k: raw[k] for k in ("platform", "title", "anchor_name", "is_live", "quality")
                    if isinstance(raw.get(k), (str, bool, int))}
        with self.connection:
            cur = self.connection.execute(
                """INSERT INTO live_sessions (anchor_id,started_at,status,directory,stream_url,raw_stream_json)
                   VALUES (?,?,'recording',?,'',?)""",
                (anchor_id, started, str(directory), json.dumps(metadata, ensure_ascii=False)))
        return LiveSession(int(cur.lastrowid), anchor_id, started, directory, stream_url)

    def update_session(self, session_id: int, **values) -> None:
        allowed = {"status", "ended_at", "error", "video_path", "transcript_path",
                   "summary", "attempts", "retry_at"}
        if not values.keys() <= allowed:
            raise ValueError("未知场次字段")
        fields = ",".join(f"{k}=?" for k in values)
        args = [str(v) if isinstance(v, Path) else json.dumps(v) if isinstance(v, dict)
                else v for v in values.values()]
        with self.connection:
            self.connection.execute(f"UPDATE live_sessions SET {fields} WHERE id=?", (*args, session_id))

    def finish_session(self, session_id: int, status: str, video_path: Path | None = None,
                       transcript_path: Path | None = None, error: str | None = None) -> None:
        paths = {k: v for k, v in dict(video_path=video_path, transcript_path=transcript_path).items() if v}
        self.update_session(session_id, status=status, ended_at=utc_now(), error=error, **paths)

    def session(self, session_id: int) -> dict:
        row = self.connection.execute("SELECT * FROM live_sessions WHERE id=?", (session_id,)).fetchone()
        if row is None:
            raise KeyError("找不到场次")
        return dict(row)

    def recent_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM live_sessions ORDER BY started_at DESC,id DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]

    def earlier_reviews(self, session: dict) -> list[dict]:
        return [dict(r) for r in self.connection.execute(
            """SELECT id,started_at,directory FROM live_sessions WHERE anchor_id=? AND
               (started_at,id)<(?,?) AND summary IS NOT NULL ORDER BY started_at DESC,id DESC""",
            (session["anchor_id"], session["started_at"], session["id"]))]

    def recover(self) -> None:
        with self.connection:
            self.connection.execute("""UPDATE live_sessions SET status='error',
                error='上次云端复盘未确认结束，为避免重复扣费，请查看报告并手动重试'
                WHERE status='reviewing'""")
            self.connection.execute("""UPDATE live_sessions SET status='queued',retry_at=0,
                ended_at=COALESCE(ended_at,?) WHERE status IN ('recording','processing')""", (utc_now(),))

    def pending(self, now: float) -> int | None:
        row = self.connection.execute("""SELECT id FROM live_sessions WHERE status='queued'
            AND retry_at<=? ORDER BY retry_at,id LIMIT 1""", (now,)).fetchone()
        return row[0] if row else None

    def notes(self, session_id: int) -> list[dict]:
        rows = self.connection.execute("SELECT time,text FROM notes WHERE session_id=? ORDER BY time",
                                       (session_id,))
        return [dict(r) for r in rows]

    def add_note(self, session_id: int, seconds: float, text: str) -> None:
        with self.connection:
            self.connection.execute("INSERT INTO notes(session_id,time,text) VALUES (?,?,?)",
                                    (session_id, seconds, text))
