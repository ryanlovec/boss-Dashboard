from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any
from uuid import uuid4

from . import json_data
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
CREATE TABLE IF NOT EXISTS training_models (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source_id INTEGER NOT NULL REFERENCES live_sessions(id),
    name TEXT NOT NULL, revision INTEGER NOT NULL, nodes TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS portals (
    anchor_id INTEGER NOT NULL REFERENCES anchors(id) ON DELETE CASCADE, source TEXT NOT NULL,
    url TEXT NOT NULL, account TEXT NOT NULL, enabled INTEGER NOT NULL,
    state TEXT NOT NULL, message TEXT NOT NULL, updated TEXT NOT NULL,
    PRIMARY KEY(anchor_id,source)
);
CREATE TABLE IF NOT EXISTS portal_sync (
    session_id INTEGER NOT NULL REFERENCES live_sessions(id) ON DELETE CASCADE, source TEXT NOT NULL,
    state TEXT NOT NULL, message TEXT NOT NULL, updated TEXT NOT NULL,
    rows INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL DEFAULT 0,
    PRIMARY KEY(session_id,source)
);
"""

DEFAULTS = dict(dimensions=[], custom_dimensions=[], codex_enabled=True, deepseek_enabled=False, deepseek_key_set=False,
                images_enabled=True, frame_interval=10,
                poll_seconds=20, dycast_port=0, monitoring=True, full_review=False, auto_update=True)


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
                                  "retry_at": "REAL NOT NULL DEFAULT 0", "review_job": "TEXT",
                                  "review_batch": "INTEGER NOT NULL DEFAULT 1",
                                  "review_total": "INTEGER NOT NULL DEFAULT 0",
                                  "manual_review": "INTEGER NOT NULL DEFAULT 0"},
            }.items():
                names = {r[1] for r in self.connection.execute(f"PRAGMA table_info({table})")}
                for name, definition in additions.items():
                    if name not in names:
                        self.connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    def close(self) -> None:
        self.connection.close()

    def training_models(self) -> list[dict]:
        return [dict(row) for row in self.connection.execute(
            "SELECT id,name,source_id,revision,updated_at FROM training_models ORDER BY updated_at DESC,id DESC")]

    def training_model(self, mid: int) -> dict:
        row = self.connection.execute("SELECT * FROM training_models WHERE id=?", (mid,)).fetchone()
        if not row:
            raise ValueError("该话术模型已删除，请刷新后重选")
        return {**dict(row), "nodes": json_data.loads(row["nodes"])}

    def write_training(self, model: dict) -> int:
        """空节点列表只在用户明确删除时传入。版本检查和写入放在同一条语句里。"""
        mid, revision = model["id"], model["revision"]
        nodes = json_data.dumps(model["nodes"])
        with self.connection:
            if not mid:
                cur = self.connection.execute(
                    "INSERT INTO training_models (source_id,name,revision,nodes,updated_at) VALUES (?,?,1,?,?)",
                    (model["source_id"], model["name"], nodes, utc_now()))
                return int(cur.lastrowid)
            if model["nodes"]:
                cur = self.connection.execute(
                    "UPDATE training_models SET name=?,nodes=?,updated_at=?,revision=revision+1 "
                    "WHERE id=? AND revision=?", (model["name"], nodes, utc_now(), mid, revision))
            else:
                cur = self.connection.execute("DELETE FROM training_models WHERE id=? AND revision=?", (mid, revision))
            if not cur.rowcount:
                raise ValueError("话术模型已更新，请刷新后重试")
        return mid if model["nodes"] else 0

    def settings(self) -> dict:
        return DEFAULTS | {row[0]: json_data.loads(row[1]) for row in
                           self.connection.execute("SELECT key,value FROM preferences") if row[0] in DEFAULTS}

    def configure(self, **values) -> None:
        with self.connection:
            self.connection.executemany("INSERT OR REPLACE INTO preferences VALUES (?,?)",
                                        [(k, json_data.dumps(v)) for k, v in values.items() if k in DEFAULTS])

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
                (anchor_id, started, str(directory), json_data.dumps(metadata)))
        return LiveSession(int(cur.lastrowid), anchor_id, started, directory, stream_url)

    def update_session(self, session_id: int, **values) -> None:
        allowed = {"status", "ended_at", "error", "video_path", "transcript_path",
                   "summary", "attempts", "retry_at", "review_job", "review_batch", "review_total", "manual_review"}
        if not values.keys() <= allowed:
            raise ValueError("未知场次字段")
        fields = ",".join(f"{k}=?" for k in values)
        args = [str(v) if isinstance(v, Path) else json_data.dumps(v) if isinstance(v, dict)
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
            # 只补跑旧版因非有限数归档失败的有录像场次。保留原有自动/手动复盘选择。
            migration = self.connection.execute(
                "INSERT OR IGNORE INTO preferences(key,value) VALUES ('archive_nonfinite_recovered','true')")
            if migration.rowcount:
                self.connection.execute("""UPDATE live_sessions SET status='queued', error=NULL,
                    retry_at=0, attempts=0, review_job=NULL, review_batch=1, review_total=0
                    WHERE status='error' AND video_path IS NOT NULL AND video_path<>''
                    AND error LIKE '归档失败，Out of range float values are not JSON compliant%原始文件已保留%'""")

            self.connection.execute("""UPDATE live_sessions SET status='pending_review',
                retry_at=0, error='上次复盘中断，等待 Codex 继续'
                WHERE status='reviewing' AND review_job IS NOT NULL""")
            self.connection.execute("""UPDATE live_sessions SET status='queued',retry_at=0,
                ended_at=COALESCE(ended_at,?) WHERE status IN ('recording','processing','reviewing')""", (utc_now(),))

    def claim_review(self, now: float) -> int | None:
        """手动发起的复盘可以在自动开关关闭时执行；每次只认领一批。"""
        auto = self.settings()["codex_enabled"]
        with self.connection:
            self.connection.execute("BEGIN IMMEDIATE")
            row = self.connection.execute("""SELECT id FROM live_sessions
                WHERE status='pending_review' AND review_job IS NOT NULL AND retry_at<=?
                AND (? OR manual_review) AND NOT EXISTS (
                    SELECT 1 FROM portal_sync WHERE session_id=live_sessions.id
                    AND state IN ('queued','syncing','retry'))
                ORDER BY manual_review DESC,retry_at,id LIMIT 1""",
                (now, auto)).fetchone()
            if row is None:
                return None
            self.connection.execute("UPDATE live_sessions SET status='reviewing',error=NULL WHERE id=?", (row[0],))
            return row[0]

    def request_processing(self, sid: int, manual: bool) -> None:
        with self.connection:
            updated = self.connection.execute("""UPDATE live_sessions SET status='queued',error=NULL,
                retry_at=0,attempts=0,manual_review=?,review_job=NULL,review_batch=1,review_total=0
                WHERE id=? AND status NOT IN ('processing','reviewing','recording','queued')""", (manual, sid))
            if not updated.rowcount:
                raise ValueError("本场正在处理或复盘，请在处理结束后操作")

    def pending(self, now: float) -> int | None:
        row = self.connection.execute("""SELECT id FROM live_sessions WHERE status='queued'
            AND retry_at<=? AND NOT EXISTS (
                SELECT 1 FROM portal_sync WHERE session_id=live_sessions.id AND state IN ('queued','syncing'))
            ORDER BY retry_at,id LIMIT 1""", (now,)).fetchone()
        return row[0] if row else None

    def notes(self, session_id: int) -> list[dict]:
        rows = self.connection.execute("SELECT time,text FROM notes WHERE session_id=? ORDER BY time",
                                       (session_id,))
        return [dict(r) for r in rows]

    def add_note(self, session_id: int, seconds: float, text: str) -> None:
        with self.connection:
            self.connection.execute("INSERT INTO notes(session_id,time,text) VALUES (?,?,?)",
                                    (session_id, seconds, text))
