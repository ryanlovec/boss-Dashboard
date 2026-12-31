"""从单场时间轴和同口径历史报告生成训练计划，不额外调用模型。"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from . import analytics, signals


def _metric(row, key):
    return next((m for m in row["metrics"] if m["key"] == key), None)


# 练习只要求改变一件事。目标是下场能检查的观察量，不承诺增长。
_PRACTICE = {
    "引流": ("开场先说清楚适用人群，再用一句话预告演示。", "如果你正在犹豫怎么选，先看这两个区别。", "在同类投流时段比较进场人数，另看曝光是否变化。"),
    "留人": ("在停顿前预告下一个可验证的细节，随后立刻演示。", "先看我把它放近一点，差别就在这里。", "同款讲解后比较留存率，缺留存时单独看离场人数。"),
    "互动": ("把泛泛的求互动换成二选一，并接住一个真实回答。", "你更在意使用体验，还是预算？我按你们关心的先讲。", "比较相同长度的提问前后弹幕数，记录实际回应。"),
    "转化": ("演示完成后只留一个购买路径，先明确适用范围。", "符合刚才这两个条件再选，到商品页核对规格和实付价。", "相同商品、价格和投流条件下比较支付订单，不用点击代替。"),
    "镜头表现": ("拿稳商品，先展示正面，再对着镜头指出细节。", "我把细节放到镜头前，你可以对照自己的使用场景。", "回看连续画面，核对讲到细节时手和商品是否同时入镜。"),
    "话术": ("把一段长讲解拆成需求、证明、适用边界三句。", "先看你的使用场景，我演示一下，再说哪种情况不建议选。", "对照原片复讲一遍，核对原话与展示是否同步。"),
}
_RELATED = {"钩子力": "引流", "节奏感": "留人", "场控力": "互动", "话术转化力": "转化",
            "逼单力": "转化", "流量": "引流", "停留": "留人", "动作": "镜头表现"}


def training(rows, report, prior=()):
    by_time = {}
    for row in rows:
        by_time.setdefault(row["time"], row)
    tasks, used = [], set()

    def add(name, row, reason, practice=""):
        focus = _RELATED.get(name, name)
        if focus in used or len(tasks) >= 3:
            return
        used.add(focus)
        exercise, rewrite, goal = _PRACTICE.get(focus, _PRACTICE["话术"])
        tasks.append(dict(title=name + "练习", time=row.get("time"), quote=row.get("quote", ""),
                          reason=reason, exercise=practice or exercise,
                          rewrite=row.get("rewrite") or rewrite, goal=goal))

    for item in report.get("findings", []):
        if item.get("kind") == "改进" and item.get("time") is not None:
            row = by_time.get(item["time"], item)
            if item.get("quote"):
                row = {**row, "quote": item["quote"]}
            add(item["category"], row, item["observation"], item["suggestion"])
    # 分批复盘回写时仅持有节选，保留全场计算出的指标下降和镜头练习。
    for task in prior:
        name = task["title"].removesuffix("练习")
        focus = _RELATED.get(name, name)
        if len(tasks) < 3 and focus not in used and name != "话术":
            tasks.append(task)
            used.add(focus)
    for name, key, sign in [("转化", "orders", 1), ("留人", "retention", 1), ("留人", "left", -1),
                            ("引流", "entered", 1), ("互动", "comments", 1)]:
        drops = [(row, m) for row in rows if (m := _metric(row, key)) and m["delta"] * sign < 0]
        if drops:
            row, m = min(drops, key=lambda pair: pair[1]["delta"] * sign)
            add(name, row, f"{m['name']}从 {m['before']:g} 变为 {m['after']:g}{m['unit']}，先排查同期其他变化。")
    for axis in sorted((a for a in report.get("radar", []) if a.get("score") is not None),
                       key=lambda a: a["score"]):
        if axis.get("suggestion") and axis.get("time") in by_time:
            add(axis["name"], by_time[axis["time"]], axis["reason"], axis["suggestion"])
    for row in rows:
        if any(t in row["actions"] for t in ("低头候选", "离镜候选", "转头候选")):
            add("镜头表现", row, "本机检测到" + "、".join(row["actions"]) + "，先复看确认是否影响展示。")
            break
    if not tasks and rows:
        row = max(rows, key=lambda r: (bool(r["rewrite"]), len(r["quote"])))
        add("话术", row, "选一段原话做对照练习，现有材料不足以判断它的效果。")
    return tasks


def snapshot(table, motion, report):
    """只在报告中嵌入小结，避免全场原稿和动作序列随 Codex 批次重复传送。"""
    rows = table["rows"]
    highlights = []
    for group in table["rankings"]:
        for item in group["items"][:3]:
            row = rows[item["id"]-1]
            highlights.append(dict(**item, name=group["name"], metric=group["metric"],
                                   time=row["time"], quote=row["quote"], actions=row["actions"],
                                   caution=row["caution"]))
    return dict(sentences=len(rows), paired=sum(bool(r["metrics"]) for r in rows),
                with_actions=sum(bool(r["actions"]) for r in rows), highlights=highlights,
                motion={k: v for k, v in motion.items() if k in ("message", "sample_count", "source", "summary")},
                training=training(rows, report))


def _axis_key(axis):
    return axis["name"], axis.get("description", "")


def _example(record, axis):
    t = axis.get("time")
    if t is None:
        return ""
    folder = Path(record["directory"])
    script = analytics.read_json(folder / "时间轴.json", None)
    if script is None:
        from .review import load_segments
        script = load_segments(folder)
    return next((s["text"] for s in script if s["start"] == t), "")


def history(current, report, sessions, anchors):
    """只比较当前场及以前、同一口径的有效评分；有团队标签时限制在同一团队。"""
    own = current["anchor_id"]
    names = {a.id: a for a in anchors}
    team = names[own].team
    axes = {_axis_key(a): a for a in report.get("radar", [])}
    growth = {k: [] for k in axes}
    counts, repeats, examples = Counter(), Counter(), {}
    order = lambda s: (datetime.fromisoformat(s["started_at"]).timestamp(), s["id"])
    limit = order(current)
    for record in sorted(sessions, key=order, reverse=True):
        aid = record["anchor_id"]
        if (aid not in names or names[aid].team != team or order(record) > limit or counts[aid] >= 30):
            continue
        if record["id"] == current["id"]:
            saved = report
        elif record.get("status") == "completed":
            saved = analytics.read_json(Path(record["directory"]) / "复盘报告.json", {})
        else:
            continue
        rated = [a for a in saved.get("radar", []) if a.get("score") is not None and _axis_key(a) in axes]
        if not rated:
            continue
        counts[aid] += 1
        if aid == own:
            for axis in rated:
                growth[_axis_key(axis)].append(dict(sid=record["id"], date=record["started_at"][:10],
                                                    score=axis["score"]))
            # 并列最高的维度不记作短板，单项孤立评分也不比较。
            if len(rated) > 1:
                low, high = min(a["score"] for a in rated), max(a["score"] for a in rated)
                if low < high:
                    repeats.update(_axis_key(a) for a in rated if a["score"] == low)
        else:
            for axis in rated:
                k = _axis_key(axis)
                mine = axes[k].get("score")
                if mine is None or axis["score"] <= examples.get(k, {}).get("score", mine):
                    continue
                if not (quote := _example(record, axis)):
                    continue
                examples[k] = dict(name=k[0], anchor=names[aid].name, sid=record["id"], score=axis["score"],
                                   mine=mine, time=axis["time"], quote=quote,
                                   practice=axis.get("reason") or "对照原片，比较说法和动作。")
    trends = []
    for k, points in growth.items():
        points.reverse()
        trends.append(dict(name=k[0], points=points,
                           delta=points[-1]["score"] - points[0]["score"] if len(points) > 1 else None))
    return dict(growth=trends, recurring=[dict(name=k[0], count=n,
                text=f"最近 {counts[own]} 场有效复盘中有 {n} 场处于当场相对最低分。")
                for k, n in repeats.most_common() if n >= 2],
                benchmarks=sorted(examples.values(), key=lambda b: b["mine"]-b["score"]))


def detail(current, sessions, anchors, span):
    folder = Path(current["directory"])
    from .review import load_segments
    segments = analytics.read_json(folder / "时间轴.json", None)
    if segments is None:
        segments = load_segments(folder)
    duration = json.loads(current.get("summary") or "{}").get("duration") or 0
    report = analytics.read_json(folder / "复盘报告.json", {})
    motion = analytics.read_json(folder / "动作时间轴.json", {})
    notes = report.get("text_notes") or []
    metrics = [r for r in analytics.metrics_for(folder) if not duration or 0 <= r["time"] <= duration]
    table = signals.timeline(segments, metrics, duration, motion, notes, span)
    info = {k: v for k, v in motion.items() if k in ("message", "sample_count", "source", "summary")}
    if not info:
        info.update(source="尚未检测", message="旧场次可重新分析，补充本机动作检测。", summary=[], sample_count=0)
    return {**table, **history(current, report, sessions, anchors), "training": training(table["rows"], report),
            "motion": info, "cache": report.get("cache") or {}}
