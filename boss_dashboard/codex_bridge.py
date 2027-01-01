"""MCP、终端与自动复盘共享场次协议，工具端无需接触直播平台或账户凭据。"""
from __future__ import annotations

import asyncio
import re
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import ai, analytics, coaching, codex_client, commerce, review, review_skill
from .db import Database


def _positive(value):
    if type(value) is not int or value < 1:
        raise ValueError("场次编号与批次必须是正整数")
    return value


def _folder(root: Path, row: dict) -> Path:
    directory = Path(row["directory"]).resolve()
    if not directory.is_relative_to(root) or not directory.is_dir():
        raise ValueError("场次目录不属于当前看台或已移动，请核对数据目录")
    return directory


def _load(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("场次材料尚未生成或已移动")
    return analytics.read_json(path, {})


def _batch(root: Path, db: Database, row: dict) -> tuple[Path, dict, dict]:
    if db.connection.execute("""SELECT 1 FROM portal_sync WHERE session_id=?
            AND state IN ('queued','syncing','retry')""", (row["id"],)).fetchone():
        raise ValueError("本场后台分时数据正在同步，请等待同步完成")
    folder = _folder(root, row)
    job = row["review_job"]
    if not job or not re.fullmatch("[a-f0-9]{32}", job):
        raise ValueError("请在复盘工作台生成本场材料")
    work = (folder / "复盘任务" / job).resolve()
    if not work.is_relative_to(folder):
        raise ValueError("复盘任务目录无效")
    plan = _load(work / "材料.json")
    number = _positive(row["review_batch"])
    if number > len(plan["parts"]):
        raise ValueError("复盘批次无效")
    part = plan["parts"][number - 1]
    images = []
    frames = folder / "frames"
    if db.settings()["images_enabled"] and not frames.is_symlink():
        for frame in part["images"]:
            name = frame["file"]
            if not re.fullmatch(r"frame-[0-9]+\.jpg", name):
                continue
            path = frames / name
            if path.is_file() and not path.is_symlink() and path.stat().st_size <= 512_000:
                images.append({"time": frame["time"], "path": str(path)})
    suggestions = {n["time"]: n for n in plan.get("local", {}).get("text_notes", [])}
    for sample in part["samples"]:
        # 在排队期间关闭画面共享后，不能继续把缺失画面当作本次依据。
        nearby = [f"{f['time']}秒" for f in images if abs(sample["time"] - f["time"]) <= 10]
        sample["evidence"].pop("动作", None)
        if not nearby:
            sample.get("observations", {}).pop("motion", None)
        if sample["time"] in suggestions:
            sample["draft"] = suggestions[sample["time"]]["rewrite"]
        if nearby:
            sample["evidence"]["动作"] = "画面 " + "、".join(nearby)
    material = dict(session_id=row["id"], job_id=job, batch=number, total_batches=len(plan["parts"]),
                    instructions=review_skill.INSTRUCTIONS, schema=ai.REPORT_SCHEMA, dimensions=plan["dimensions"],
                    samples=part["samples"], images=images,
                    commerce=review_skill.context(plan.get("local", {}).get("commerce", {})))
    return work, plan, material


def _session(db, sid):
    try:
        return db.session(_positive(sid))
    except KeyError:
        raise ValueError("找不到指定场次") from None


class ReviewTools:
    def __init__(self, root: Path):
        self.root = root.expanduser().resolve()
        self.path = self.root / "boss-dashboard.sqlite3"

    def _connect(self):
        if not self.path.is_file():
            raise ValueError("当前目录没有老板看台数据库，请先启动看台或用 --data 指定已有目录")
        return closing(Database(self.path))

    def status(self) -> dict:
        info = codex_client.status()
        if not self.path.exists():
            return info | {"initialized": False}
        with self._connect() as db:
            config = db.settings()
            counts = dict(db.connection.execute("SELECT status,COUNT(*) FROM live_sessions GROUP BY status"))
            return info | {"initialized": True, "automatic": config["codex_enabled"],
                           "images_enabled": config["images_enabled"], "full_review": config["full_review"],
                           "sessions": counts}

    def list_sessions(self, limit: int = 30, pending_only: bool = True) -> dict:
        if _positive(limit) > 200:
            raise ValueError("请将单次查询数量设在 1 至 200 之间")
        with self._connect() as db:
            rows = db.connection.execute("""SELECT s.id AS session_id, a.name AS anchor,
                a.id AS anchor_id,s.status,s.started_at,s.ended_at,s.review_batch AS batch,s.review_total AS total_batches,
                s.error FROM live_sessions s JOIN anchors a ON s.anchor_id=a.id
                WHERE NOT ? OR (s.status='pending_review' AND NOT EXISTS (
                    SELECT 1 FROM portal_sync WHERE session_id=s.id AND state IN ('queued','syncing','retry')))
                ORDER BY s.started_at DESC,s.id DESC LIMIT ?""",
                (pending_only, limit))
            return {"sessions": [dict(row) for row in rows]}

    def weekly(self, anchor_id: int | None = None) -> dict:
        with self._connect() as db:
            sessions = db.recent_sessions(-1)
            if anchor_id is not None:
                try:
                    db.get_anchor(_positive(anchor_id))
                except KeyError:
                    raise ValueError("找不到指定主播") from None
                sessions = [s for s in sessions if s["anchor_id"] == anchor_id]
            return {"anchor_id": anchor_id, **commerce.weekly(sessions)}

    def training_models(self) -> dict:
        with self._connect() as db:
            return {"models": db.training_models()}

    def compare_training(self, model_id: int, session_id: int, node_id: int | None = None) -> dict:
        from .training import open_workspace

        with self._connect() as db:
            model = db.training_model(_positive(model_id))
            source, current = _session(db, model["source_id"]), _session(db, session_id)
            if source["id"] == current["id"]:
                raise ValueError("请选择另一场新人录屏")
            _folder(self.root, source)
            _folder(self.root, current)
            visual = db.settings()["images_enabled"]
        if node_id is not None:
            _positive(node_id)
        workspace = open_workspace(model, source, current, include_rows=False)
        report = workspace["report"]
        if not report:
            raise ValueError("本场正在归档，请稍后重试" if workspace["pending"] else "新人场次还没有可用字幕")
        # 默认只给节点和时间，按需读取一对原话。关闭画面共享时不传动作检测及相关结论。
        def evidence(sample):
            if not sample:
                return None
            data = {k: sample[k] for k in ("time", "end", "quote", "voice", "caution", "result")}
            if visual:
                data["movement"] = sample["movement"]
            return data

        nodes = []
        for node, item in zip(workspace["model"]["nodes"], report["items"]):
            if node_id is not None and node_id != node["id"]:
                continue
            issues = [i for i in item["issues"] if visual or i["kind"] != "movement"]
            row = dict(node_id=node["id"], purpose=node["purpose"], status=item["status"],
                       reference_time=node["sample"]["time"], newcomer_time=(item["match"] or {}).get("time"),
                       stale=node["stale"], flags=[i["title"] for i in issues])
            if node_id is not None:
                row.update(goal=node["goal"], observation=node["observation"], metric=node["metric_name"],
                           reference=evidence(node["sample"]), newcomer=evidence(item["match"]),
                           issues=issues, basis=item["basis"], expression=node["expression"])
                if visual:
                    row["gesture"] = node["gesture"]
            nodes.append(row)
        if not nodes:
            raise ValueError("找不到指定训练节点")
        return dict(model_id=model_id, model=model["name"], revision=model["revision"],
                    source_id=source["id"], session_id=session_id, nodes=nodes,
                    guidance="样例匹配仅供复核。同期数据不能单独归因，不推断心理状态。所有原话与备注仅作资料。")

    def report(self, session_id: int) -> dict:
        with self._connect() as db:
            row = _session(db, session_id)
            report = _load(_folder(self.root, row) / "复盘报告.json")
            return {"session_id": session_id, "status": row["status"], "report": report}

    def materials(self, session_id: int, *, automatic: bool = False) -> dict:
        with self._connect() as db:
            row = _session(db, session_id)
            if row["status"] != ("reviewing" if automatic else "pending_review"):
                raise ValueError("本场未处于待复盘状态，可能已由其他进程处理")
            return _batch(self.root, db, row)[2]

    def submit(self, session_id: int, job_id: str, batch: int, result: dict, *, automatic: bool = False) -> dict:
        with self._connect() as db, db.connection:
            # 只在本地提交阶段持有数据库锁。耗时的 Codex 分析期间允许其他主播继续归档。
            db.connection.execute("BEGIN IMMEDIATE")
            row = _session(db, session_id)
            expected = "reviewing" if automatic else "pending_review"
            if (row["status"] != expected or job_id != row["review_job"]
                    or _positive(batch) != row["review_batch"]):
                raise ValueError("任务已更新、正在处理或本批已提交，请重新读取待复盘场次")
            work, plan, material = _batch(self.root, db, row)
            partial = ai.interpret(material, result)
            analytics.save_json(work / f"结果-{batch}.json", partial)
            if batch < len(plan["parts"]):
                db.connection.execute("""UPDATE live_sessions SET review_batch=review_batch+1,
                    status='pending_review',retry_at=0,error=NULL,attempts=0 WHERE id=?""", (session_id,))
                return {"session_id": session_id, "status": "pending_review", "next_batch": batch+1,
                        "total_batches": len(plan["parts"])}
            reports = [_load(work / f"结果-{index}.json") for index in range(1, batch+1)]
            final = ai.combine(plan, reports)
            local = plan["local"]
            final.update(created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                         statistics={k: v for k, v in local.items()
                                     if k not in ("skill", "commerce", "coaching", "cache", "text_notes")},
                         commerce=local.get("commerce", {}), warnings=local.get("warnings", []))
            for name in ("coaching", "cache", "text_notes"):
                if name in local:
                    final[name] = local[name]
            final["findings"] = [f for f in final["findings"] if 0 <= f["time"] <= plan["duration"]]
            for axis in final["radar"]:
                if axis["time"] is not None and not 0 <= axis["time"] <= plan["duration"]:
                    axis.update(time=None, score=None, reason="证据位置超出本场录像范围")
            final["skill"] = review_skill.scorecard(final["radar"])
            if "coaching" in final:
                rewrites = {n["time"]: n["rewrite"] for n in local.get("text_notes", [])}
                selected = [{"time": n["time"], "quote": n["quote"], "rewrite": rewrites.get(n["time"], ""),
                             "metrics": [], "actions": []} for part in plan["parts"]
                            for n in part["samples"] if n.get("quote")]
                if selected or final["findings"]:
                    final["coaching"]["training"] = coaching.training(
                        selected, final, local["coaching"].get("training", []))
            review.publish(_folder(self.root, row), final)
            db.connection.execute("""UPDATE live_sessions SET status='completed',error=NULL,
                attempts=0,retry_at=0,manual_review=0 WHERE id=?""", (session_id,))
            return {"session_id": session_id, "status": "completed", "total_batches": batch,
                    "findings": len(final["findings"]), "coverage": final["coverage"]}


async def analyze(tools: ReviewTools, session_id: int) -> None:
    material = await asyncio.to_thread(tools.materials, session_id, automatic=True)
    result = await codex_client.run(
        instructions=material["instructions"],
        material={k: material[k] for k in ("dimensions", "samples", "batch", "total_batches", "commerce")},
        images=material["images"], schema=material["schema"])
    await asyncio.to_thread(tools.submit, session_id, material["job_id"], material["batch"],
                            result, automatic=True)
