from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .models import Anchor, LiveSession, utc_now


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS anchors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    room_url TEXT NOT NULL UNIQUE,
    team TEXT NOT NULL DEFAULT '',
    auto_monitor INTEGER NOT NULL DEFAULT 1,
    auto_record INTEGER NOT NULL DEFAULT 1,
    auto_transcribe INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anchor_id INTEGER NOT NULL REFERENCES anchors(id),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    directory TEXT NOT NULL,
    stream_url TEXT NOT NULL,
    raw_stream_json TEXT,
    video_path TEXT,
    transcript_path TEXT,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_anchor_started
    ON live_sessions(anchor_id, started_at DESC);
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def add_anchor(self, anchor: Anchor) -> int:
        now = utc_now()
        cur = self.connection.execute(
            """INSERT INTO anchors
               (name, room_url, team, auto_monitor, auto_record, auto_transcribe,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (anchor.name, anchor.room_url, anchor.team, int(anchor.auto_monitor),
             int(anchor.auto_record), int(anchor.auto_transcribe), now, now),
        )
        self.connection.commit()
        return int(cur.lastrowid)

    def list_anchors(self) -> list[Anchor]:
        rows = self.connection.execute("SELECT * FROM anchors ORDER BY id").fetchall()
        return [Anchor(
            id=row["id"], name=row["name"], room_url=row["room_url"], team=row["team"],
            auto_monitor=bool(row["auto_monitor"]), auto_record=bool(row["auto_record"]),
            auto_transcribe=bool(row["auto_transcribe"]),
        ) for row in rows]

    def get_anchor(self, anchor_id: int) -> Anchor:
        row = self.connection.execute("SELECT * FROM anchors WHERE id = ?", (anchor_id,)).fetchone()
        if row is None:
            raise KeyError(f"主播不存在: {anchor_id}")
        return Anchor(
            id=row["id"], name=row["name"], room_url=row["room_url"], team=row["team"],
            auto_monitor=bool(row["auto_monitor"]), auto_record=bool(row["auto_record"]),
            auto_transcribe=bool(row["auto_transcribe"]),
        )

    def create_session(self, anchor_id: int, directory: Path, stream_url: str, raw: dict[str, Any]) -> LiveSession:
        started = utc_now()
        cur = self.connection.execute(
            """INSERT INTO live_sessions
               (anchor_id, started_at, status, directory, stream_url, raw_stream_json)
               VALUES (?, ?, 'recording', ?, ?, ?)""",
            (anchor_id, started, str(directory), stream_url, json.dumps(raw, ensure_ascii=False)),
        )
        self.connection.commit()
        return LiveSession(int(cur.lastrowid), anchor_id, started, directory, stream_url)

    def finish_session(self, session_id: int, status: str, video_path: Path | None = None,
                       transcript_path: Path | None = None, error: str | None = None) -> None:
        self.connection.execute(
            """UPDATE live_sessions SET ended_at = ?, status = ?, video_path = ?,
               transcript_path = ?, error = ? WHERE id = ?""",
            (utc_now(), status, str(video_path) if video_path else None,
             str(transcript_path) if transcript_path else None, error, session_id),
        )
        self.connection.commit()

    def recent_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM live_sessions ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(row) for row in rows]

