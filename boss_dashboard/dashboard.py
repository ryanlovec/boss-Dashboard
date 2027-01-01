"""本地看台用例。网页只使用本模块返回的展示字段。"""
from __future__ import annotations

import asyncio
import importlib.util
import shutil
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from . import json_data
from . import analytics, codex_client, commerce, credentials, criteria, deepseek, review
from .db import Database
from .dycast import read_jsonl
from .models import Anchor
from .processing import progress
from .service import MonitoringService, new_directory
from .streamcap_adapter import validate_room_url
from .training import Training


def clean_anchor(anchor: Anchor, fields: dict) -> Anchor:
    updates = {}
    for key in ("auto_monitor", "auto_transcribe", "auto_record"):
        if key in fields:
            if type(fields[key]) is not bool:
                raise ValueError("主播开关必须为布尔值")
            updates[key] = fields[key]
    for key in ("name", "team", "room_url", "phone_id"):
        if key in fields:
            updates[key] = str(fields[key] or "").strip()
    result = replace(anchor, **updates)
    if not 1 <= len(result.name) <= 64:
        raise ValueError("主播名称长度应为 1 至 64 字")
    if result.room_url:
        return replace(result, room_url=validate_room_url(result.room_url))
    return replace(result, auto_monitor=False)


def present(row: dict) -> dict:
    folder = Path(row["directory"])
    try:
        updated = (folder / "复盘报告.json").stat().st_mtime_ns // 1000
    except FileNotFoundError:
        updated = None
    error = row.get("error")
    if error and ("云端复盘" in error or "重复扣费" in error):
        error = "历史复盘未完成，可使用 Codex 重新分析"
    return {**{k: row[k] for k in ("id", "anchor_id", "started_at", "ended_at")}, "error": error,
            "status": row["status"], "report_updated": updated, "processing": progress(row),
            "manual_review": bool(row["manual_review"]),
            "review_batch": row["review_batch"], "review_total": row["review_total"],
            "has_video": bool(row["video_path"] and Path(row["video_path"]).is_file()),
            "has_transcript": (folder / "原始文字稿.json").exists() or (folder / "导入文字稿.json").exists(),
            "has_report": (folder / "复盘报告.json").exists(),
            "recorded": (folder / "录制分段.json").is_file(),
            "has_frames": (folder / "frames" / "index.json").exists(),
            "summary": json_data.loads(row["summary"] or "{}")}


def archive_detail(row: dict, name: str, notes: list) -> dict:
    folder = Path(row["directory"])
    frames = analytics.read_json(folder / "frames" / "index.json", [])
    segments = review.archive_segments(folder)
    session = present(row)
    duration = session["summary"].get("duration")
    report = analytics.read_json(folder / "复盘报告.json", None)
    if report:
        report["warnings"] = [message for message in report.get("warnings", []) if "云端复盘" not in message]
    return {"session": session, "anchor_name": name, "notes": notes,
            "segments": segments,
            "report": report,
            "frames": [{"time": f["time"], "url": f"/api/sessions/{row['id']}/frames/{f['file']}"}
                       for f in frames],
            "metrics": [m for m in analytics.metrics_for(folder) if not duration or m["time"] <= duration]}


def previous_radar(rows: list[dict], current: list[dict]) -> dict | None:
    criteria = [(a["name"], a["description"]) for a in current]
    for row in rows:
        report = analytics.read_json(Path(row["directory"]) / "复盘报告.json", {})
        axes = report.get("radar", [])
        if (any(a.get("score") is not None for a in axes) and
                [(a["name"], a["description"]) for a in axes] == criteria):
            return {"session_id": row["id"], "started_at": row["started_at"], "radar": axes}
    return None


def team_report(anchors: list[Anchor], sessions: list[dict], days: int, dimensions: list[dict]) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    result, findings = [], []
    for anchor in anchors:
        items = [s for s in sessions if s["anchor_id"] == anchor.id and s["summary"]
                 and datetime.fromisoformat(s["started_at"]) >= since]
        stats = [json_data.loads(s["summary"]) for s in items]
        row = {"id": anchor.id, "name": anchor.name, "team": anchor.team, "sessions": len(items)}
        for key in (*analytics.SUMS, "duration", "peak_online", "avg_online"):
            values = [s[key] for s in stats if s.get(key) is not None]
            row[key] = (None if not values else max(values) if key == "peak_online" else
                        round(sum(values) / len(values), 1) if key == "avg_online" else round(sum(values), 2))
        scores = [[] for _ in dimensions]
        for s in items:
            report = analytics.read_json(Path(s["directory"]) / "复盘报告.json", {})
            findings.extend({**item, "session_id": s["id"], "anchor_id": anchor.id}
                            for item in report.get("findings", []))
            for axis in report.get("radar", []):
                for i, d in enumerate(dimensions):
                    if (d["name"] == axis["name"] and d["description"] == axis["description"]
                            and axis.get("score") is not None):
                        scores[i].append(axis["score"])
        row["radar"] = review.pending_radar(dimensions)
        for axis, values in zip(row["radar"], scores):
            if values:
                axis.update(score=round(sum(values)/len(values)), reason=f"{len(values)} 场相同标准的有效均分")
        result.append(row)
    return {"anchors": result, "findings": findings, "weekly": commerce.weekly(sessions)}


class Dashboard:
    def __init__(self, db: Database, service: MonitoringService):
        self.db, self.service = db, service
        self.health = codex_client.Health()
        self.training = Training(db)
        self.deps = {k: bool(shutil.which(k)) for k in ("ffmpeg", "ffprobe")}
        self.deps["pi_sdk"] = deepseek.processor_installed()
        for dep in ("streamget", "mlx_whisper"):
            self.deps[dep] = importlib.util.find_spec(dep) is not None

    async def state(self):
        config = self.db.settings()
        config["dimensions"] = review.dimensions(config["dimensions"])
        config["commerce_dimensions"] = criteria.COMMERCE_DIMENSIONS
        config["default_dimensions"] = criteria.DIMENSIONS
        anchors = []
        for anchor in self.db.list_anchors():
            status = {"monitor_status": "unknown" if anchor.auto_monitor and config["monitoring"] else "paused",
                      "online": None, "error": None}
            status.update(self.service.status.get(anchor.id, {}))
            anchors.append(asdict(anchor) | status | {"portals": self.service.portals.accounts(anchor.id)})
        rows = self.db.recent_sessions(-1)
        sessions = await asyncio.to_thread(lambda: [present(r) for r in rows])
        statuses = self.service.portals.statuses()
        for item in sessions:
            item["sync"] = statuses[item["id"]]
        client = await self.health.read()
        health = {**self.deps, **client, "free_gb": round(shutil.disk_usage(self.db.path.parent).free / 2**30, 1),
                  "dycast": self.service.receiver is not None, "dycast_error": self.service.receiver_error}
        return dict(anchors=anchors, sessions=sessions, health=health, update=self.service.updates.status(),
                    monitoring=config.pop("monitoring"), settings=config)

    async def settings(self, data: dict):
        old = self.db.settings()
        values = {}
        for key, low, high in [("frame_interval", 1, 120), ("poll_seconds", 5, 600),
                               ("dycast_port", 1024, 65535)]:
            if key in data:
                v = int(data[key])
                if not low <= v <= high and not (key == "dycast_port" and v == 0):
                    raise ValueError(f"{key} 应在 {low} 到 {high} 之间")
                values[key] = v
        if "dimensions" in data:
            values["dimensions"] = review.dimensions(data["dimensions"])
            for axes in (old["dimensions"], values["dimensions"]):
                if axes and criteria.profile(axes) == "自定义六维":
                    values["custom_dimensions"] = axes
        for key in ("codex_enabled", "images_enabled", "monitoring", "full_review", "deepseek_enabled"):
            if key in data:
                if type(data[key]) is not bool:
                    raise ValueError("开关必须为布尔值")
                values[key] = data[key]
        if data.keys() - values.keys() - {"deepseek_key", "deepseek_delete"}:
            raise ValueError("设置中包含不支持的字段，请刷新页面")
        key = data.get("deepseek_key", "")
        remove = data.get("deepseek_delete", False)
        if not isinstance(key, str) or type(remove) is not bool:
            raise ValueError("DeepSeek 配置格式错误")
        if remove:
            values["deepseek_enabled"] = False
        if key.strip() or remove:
            await asyncio.to_thread(credentials.change, self.db.path.parent, key.strip(), remove)
            values["deepseek_key_set"] = not remove
        if values.get("deepseek_enabled") and not values.get("deepseek_key_set", old["deepseek_key_set"]):
            raise ValueError("请先填写 DeepSeek API Key 或关闭预筛")
        self.db.configure(**values)
        if values.get("codex_enabled") and not old["codex_enabled"]:
            with self.db.connection:
                self.db.connection.execute("UPDATE live_sessions SET retry_at=0 WHERE status='pending_review'")
            self.service.review_ready.set()
        if old["dycast_port"] != values.get("dycast_port", old["dycast_port"]):
            await self.service.configure_receiver()
        self.service.wakeup.set()
        return {"ok": True}

    def edit_anchor(self, aid, data, action):
        anchor = self.db.get_anchor(aid) if aid else Anchor(None, "", "")
        portals = self.service.portals
        if aid and (action == "delete" or data.get("room_url", anchor.room_url) != anchor.room_url):
            if any(k[0] == aid for k in portals.windows) or (portals.busy and portals.busy[0] == aid):
                raise ValueError("请先关闭绑定窗口或等待后台取数结束")
        if action == "delete":
            self.db.delete_anchor(aid)
        else:
            updated = clean_anchor(anchor, {"auto_record": False} if action == "stop" else data)
            if aid:
                self.db.update_anchor(updated)
                if updated.room_url != anchor.room_url:
                    for account in portals.accounts(aid):
                        portals.disable(aid, account["source"])
            else:
                aid = self.db.add_anchor(updated)
        self.service.wakeup.set()
        return {"id": aid, "ok": True}

    def import_video(self, aid: int, source: Path):
        anchor = self.db.get_anchor(aid)
        folder = new_directory(self.service.storage_root, anchor)
        video = folder / ("原始导入" + source.suffix.lower())
        source.replace(video)
        session = self.db.create_session(aid, folder, "", {})
        self.db.finish_session(session.id, "queued", video_path=video)
        self.service.job_ready.set()
        return {"session_id": session.id}

    def editable(self, sid: int):
        row = self.db.session(sid)
        if row["status"] in ("recording", "processing", "reviewing", "queued"):
            raise ValueError("本场任务仍在运行，请在处理结束后操作")
        return row

    async def supplement(self, sid: int, action: str, file: Path, offset: float = 0.):
        row = self.editable(sid)
        folder = Path(row["directory"])
        room = self.db.get_anchor(row["anchor_id"]).room_url.rsplit("/", 1)[-1]
        if action == "transcript":
            segments = await asyncio.to_thread(analytics.read_transcript, file)
            value = {"segments": segments}
            target = folder / "导入文字稿.json"
        elif file.suffix == ".jsonl":
            value = await asyncio.to_thread(analytics.aggregate, read_jsonl(file, room), None, offset)
            if not value:
                raise ValueError("没有识别到带时间戳的 Dycast 事件")
            target = folder / "互动数据.json"
        else:
            value = await asyncio.to_thread(analytics.read_table, file)
            target = folder / "经营数据.json"
        duration = json_data.loads(row["summary"] or "{}").get("duration")
        points = value["segments"] if action == "transcript" else value
        field = "start" if action == "transcript" else "time"
        if duration and not any(0 <= p[field] <= duration for p in points):
            raise ValueError("导入的时间全部超出本场录像范围，请核对时间基准")
        # 在落盘之前锁定本场，防止等待复盘的旧批次接收新材料。
        self.service.enqueue(sid)
        file.replace(folder / f"导入-{uuid4()}{file.suffix}")
        analytics.save_json(target, value)
        if file.suffix == ".jsonl":
            analytics.save_json(folder / "导入互动.json", {"origin": "第一条事件", "offset": offset})
        return {"ok": True}

    async def detail(self, sid: int):
        row = self.db.session(sid)
        name = self.db.get_anchor(row["anchor_id"]).name
        detail = await asyncio.to_thread(archive_detail, row, name, self.db.notes(sid))
        detail["sync"] = self.service.portals.statuses(sid)[sid]
        axes = (detail["report"] or {}).get("radar")
        detail["previous"] = await asyncio.to_thread(
            previous_radar, self.db.earlier_reviews(row), axes) if axes else None
        return detail

    async def coaching(self, sid: int, span: int):
        from .coaching import detail
        return await asyncio.to_thread(detail, self.db.session(sid), self.db.recent_sessions(-1),
                                       self.db.list_anchors(), span)

    async def team(self, days):
        return await asyncio.to_thread(team_report, self.db.list_anchors(), self.db.recent_sessions(-1),
                                       max(1, min(days, 3650)), review.dimensions(self.db.settings()["dimensions"]))

    async def ask(self, question: str):
        from .ai import ask
        if not 1 <= len(question.strip()) <= 2000:
            raise ValueError("问题长度应为 1 至 2000 字")
        names = {a.id: a.name for a in self.db.list_anchors()}
        context = []
        sessions = self.db.recent_sessions(-1)
        for row in sessions[:50]:
            report = analytics.read_json(Path(row["directory"]) / "复盘报告.json", {})
            if report:
                context.append({"session_id": row["id"], "anchor": names[row["anchor_id"]],
                    "started_at": row["started_at"], "summary": json_data.loads(row["summary"] or "{}"),
                    "report": {k: report.get(k) for k in ("skill", "overview", "actions", "findings", "radar")}})
                if len(context) == 6:
                    break
        if not context:
            raise ValueError("尚无可供分析的复盘报告")
        try:
            answer = await ask(question=question, context=context, weekly=commerce.weekly(sessions))
        except codex_client.CodexUnavailable as exc:
            raise ValueError(str(exc)) from None
        return {"answer": answer}
