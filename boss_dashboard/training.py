"""话术训练用例。录屏与原话留在本机，只有明确确认的新说法会成为跨场样例。"""
from __future__ import annotations

import asyncio

from .db import Database
from .training_data import METRICS, OPTIONS, Script
from .training_match import compare


def _integer(body, key):
    value = body.get(key, 0)
    if type(value) is not int or value < 0 or value > 2**63 - 1:
        raise ValueError("无效的场次或节点编号")
    return value


def _text(body, key, label, limit=300, required=False):
    value = body.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise ValueError(f"请填写{label}，最多 {limit} 字")
    return value.strip()


def _node(model, nid):
    for node in model["nodes"]:
        if node["id"] == nid:
            return node
    raise ValueError("找不到该节点，请刷新后重试")


def _conflict(lines, existing):
    occupied = {row["id"] for row in existing}
    return any(row["id"] in occupied for row in lines)


def _save(model, body, script):
    name = _text(body, "name", "模型名称", 64, True)
    metric = _text(body, "metric", "目标指标", 24, True)
    if metric not in METRICS:
        raise ValueError("请选择有效的经营指标")
    rows = script.select(body.get("lines"))
    nid = _integer(body, "node_id")
    for other in model["nodes"]:
        if other["id"] != nid and _conflict(rows, other["sample"]["lines"]):
            raise ValueError(f"所选原话已经用于「{other['purpose']}」，请编辑已有节点或换一句")
    model["name"] = name
    node = _node(model, nid) if nid else dict(id=max((n["id"] for n in model["nodes"]), default=0)+1, corrections={})
    node.update(purpose=_text(body, "purpose", "话术目的", 36, True),
                goal=_text(body, "goal", "具体目标", 180, True), metric=metric,
                observation=_text(body, "observation", "人工观察结果"),
                gesture=_text(body, "gesture", "动作要领", 180),
                expression=_text(body, "expression", "情绪表达要求", 180),
                sample=script.sample(rows, metric))
    if not nid:
        model["nodes"].append(node)
    model["nodes"].sort(key=lambda n: n["sample"]["lines"][0]["id"])
    return node["id"]


def _correct(model, body, script, session_id):
    node = _node(model, _integer(body, "node_id"))
    mode, sid = body.get("mode"), str(session_id)
    if mode == "clear":
        node["corrections"].pop(sid, None)
    elif mode == "missing":
        node["corrections"][sid] = []
    elif mode == "learn":
        selected = script.select(body.get("lines"))
        for other in model["nodes"]:
            if other != node and _conflict(selected, other["corrections"].get(sid, [])):
                raise ValueError(f"已将这句话确认给「{other['purpose']}」，请先撤回原纠正")
        node["corrections"][sid] = [dict(id=r["id"], time=r["time"], end=r["end"], quote=r["quote"])
                                    for r in selected]
    else:
        raise ValueError("请选择确认说法、确认遗漏或撤回纠正")
    return node["id"]


def _pending(session):
    return session["status"] in ("queued", "processing", "recording")


def open_workspace(model, source, current, *, include_rows=True):
    """拉取最新可用的标杆声画及经营数据。重转写后不把旧的标注静默移到别的句子。"""
    pending = current and _pending(current)
    reference = Script(source) if source and not _pending(source) else None
    script = None if not current or pending else (reference if current is source else Script(current))
    visible = None
    if model:
        public = []
        for node in model["nodes"]:
            valid = reference is not None and reference.current(node["sample"])
            if valid:
                node["sample"] = reference.sample(reference.select(node["sample"]["lines"]), node["metric"])
            shared = {k: v for k, v in node.items() if k != "corrections"}
            public.append(dict(**shared, stale=not valid, metric_name=METRICS[node["metric"]],
                               examples=1+sum(bool(lines) for lines in node["corrections"].values())))
        visible = {**model, "nodes": public}
    report = None
    if script and script.rows and model and current is not source:
        report = compare(script, model["nodes"], current["id"])
    return dict(model=visible, session_id=current["id"] if current else 0, pending=bool(pending),
                rows=script.transcript() if script and include_rows else [], report=report)


class Training:
    def __init__(self, db: Database):
        self.db = db

    def catalog(self):
        return dict(models=self.db.training_models(), presets=list(OPTIONS.values()),
                    metrics=[dict(key=k, name=v) for k, v in METRICS.items()])

    async def run(self, action, body):
        mid, sid = _integer(body, "model_id"), _integer(body, "session_id")
        model = self.db.training_model(mid) if mid else None
        if action == "open":
            source = self.db.session(model["source_id"]) if model else None
            if body.get("compare", False):
                if not model or sid == source["id"]:
                    raise ValueError("请选择话术模型和另一场新人录屏")
                current = self.db.session(sid) if sid else None
            else:
                current = source or (self.db.session(sid) if sid else None)
            return await asyncio.to_thread(open_workspace, model, source, current)
        if model and _integer(body, "revision") != model["revision"]:
            raise ValueError("话术模型已更新，请刷新后重试")
        if action == "remove":
            if not model:
                raise ValueError("请先选择模型")
            nid = _integer(body, "node_id")
            if nid:
                if len(model["nodes"]) == 1:
                    raise ValueError("这是最后一个节点，请直接删除模型")
                model["nodes"].remove(_node(model, nid))
            elif body.get("whole") is True:
                model["nodes"].clear()
            else:
                raise ValueError("请指定要删除的节点或确认删除整个模型")
            return dict(model_id=self.db.write_training(model))
        session = self.db.session(sid)
        if _pending(session):
            raise ValueError("请等本场归档完成后再选句")
        script = await asyncio.to_thread(Script, session)
        if action == "preview":
            return script.sample(script.select(body.get("lines")))
        if action == "save":
            if model and model["source_id"] != sid:
                raise ValueError("请在模型对应的标杆录屏上选句")
            model = model or dict(id=0, source_id=sid, revision=0, nodes=[])
            node_id = _save(model, body, script)
        elif action == "correct":
            if not model or model["source_id"] == sid:
                raise ValueError("请选择另一场新人录屏进行纠正")
            node_id = _correct(model, body, script, sid)
        else:
            raise ValueError("未知的训练操作")
        if _pending(self.db.session(sid)):
            raise ValueError("本场正在重新归档，请稍后重新选句")
        return dict(model_id=self.db.write_training(model), node_id=node_id)
