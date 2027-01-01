"""按录像时钟索引每句字幕。对照相邻完整窗口，绝不把共享成交拆给个人或单句。"""
from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import accumulate

from .analytics import LABELS, SUMS

_UNITS = {"orders": "单", "gmv": "元", "spend": "元", "ad_gmv": "元", "retention": "%",
          "online": "人", "left": "人", "paid": "人", "entered": "人", "comments": "条",
          "follows": "人", "cart": "人", "gifts": "件"}
_KEYS = ("entered", "online", "retention", "left", "orders", "gmv", "paid", "comments",
         "follows", "likes", "clicks", "spend", "ad_gmv", "cart", "impressions", "views", "gifts")
_INTENTS = [
    ("成交引导", r"下单|拍下|去拍|购物车|上链接|领券|到手价"),
    ("互动提问", r"评论|公屏|扣[一1]|打[一1]|告诉我|[？?]"),
    ("留人预告", r"别划|先别走|等一下|接下来|待会|先别买|马上讲"),
    ("商品演示", r"看这里|看我|实测|演示|对比|试一下|展示"),
    ("信任答疑", r"退货|换货|售后|检测|不适合|保修"),
    ("开场引流", r"欢迎|刚进来|刚来的|新朋友"),
]


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


class _Series:
    def __init__(self, key, values):
        self.key = key
        self.times = [t for t, v in values]
        self.sums = [0., *accumulate(v for t, v in values)]
        gaps = [b-a for a, b in zip(self.times, self.times[1:]) if b > a]
        # 只对有稳定间距的分时报表推断桶宽，不把稀疏事件解释成固定采样。
        step = round(min(gaps)) if len(gaps) > 1 else 0
        self.step = step if (step >= 5 and sum(abs(g-step) < .05 for g in gaps) >= 2
                             and all(abs(g - round(g/step)*step) < .05 for g in gaps)) else 0
        self.base = {"key": key, "name": LABELS[key], "unit": _UNITS.get(key, "次")}

    def _range(self, start, end):
        a = bisect_left(self.times, start)
        b = bisect_left(self.times, end)
        if b <= a:
            return None
        value = self.sums[b] - self.sums[a]
        if self.key not in SUMS:
            value /= b-a
        return round(value * (100 if self.key == "retention" else 1), 3), a, b

    def compare(self, start, end, span, duration):
        left, right = start, max(end, start + .001)
        if self.step:
            # 对齐到原始采样点，跳过覆盖字幕的整个桶，避免本句所在分钟被当成前一分钟。
            i = bisect_right(self.times, start) - 1
            if i >= 0 and start < self.times[i] + self.step:
                left = self.times[i]
            j = bisect_left(self.times, right) - 1
            if j >= 0:
                right = max(right, self.times[j] + self.step)
        observed = self._range(left, right)
        during = self.base | {"value": observed[0]} if observed else None
        if left < span or right + span > duration + .001 or self.step > span:
            return during, None
        prev, nxt = self._range(left-span, left), self._range(right, right+span)
        if not prev or not nxt:
            return during, None
        if self.step and (span % self.step or prev[2]-prev[1] != span//self.step
                          or nxt[2]-nxt[1] != span//self.step):
            return during, None
        return during, self.base | dict(before=prev[0], after=nxt[0], delta=round(nxt[0]-prev[0], 3),
                                       first=self.times[prev[1]], last=self.times[nxt[2]-1],
                                       interval=self.step)


def intent(quote):
    return next((tag for tag, pattern in _INTENTS if re.search(pattern, quote)), "讲解")


def sentences(segments):
    line = -1
    for segment in sorted(segments, key=lambda s: s["start"]):
        text = segment["text"].strip()
        if not text:
            continue
        line += 1
        # 字幕没有逐字时间。多句共享原段落的时间、动作和声音，不能插值伪造精度。
        parts = [p.strip() for p in re.findall(r"[^。！？!?；\n]+[。！？!?；]*|[。！？!?；]+", text) if p.strip()]
        for part in parts or [text]:
            yield dict(line=line, time=segment["start"], end=segment["end"], quote=part,
                       audio=segment.get("audio") or {}, siblings=len(parts))


def series(metrics):
    points = sorted(metrics, key=lambda m: m["time"])
    for key in _KEYS:
        pairs = [(r["time"], r[key]) for r in points if _number(r.get(key))]
        if pairs:
            yield _Series(key, pairs)


def _rankings(rows):
    result = []
    for name, keys in [("引流", ("entered",)), ("留人", ("retention", "left")),
                       ("互动", ("comments", "follows", "likes")), ("成交", ("orders", "paid", "gmv"))]:
        group = {"name": name, "metric": LABELS[keys[0]], "items": []}
        for key in keys:
            changes = [(row, m) for row in rows for m in row["metrics"] if m["key"] == key]
            if not changes:
                continue
            sign = -1 if key == "left" else 1
            group["metric"] = "离场减少" if key == "left" else LABELS[key]
            used = set()
            for row, m in sorted(changes, key=lambda pair: -sign*pair[1]["delta"]):
                # 同一组对照只上榜一次，其余同窗话术仍可在时间轴查看。
                window = m["first"], m["last"]
                if m["delta"]*sign <= 0 or window in used:
                    continue
                used.add(window)
                group["items"].append(dict(id=row["id"], delta=m["delta"]*sign,
                                           unit="个百分点" if key == "retention" else m["unit"]))
                if len(used) == 10:
                    break
            break
        result.append(group)
    return result


def timeline(segments, metrics, duration, motion, notes, span=60):
    if span not in (30, 60, 120):
        raise ValueError("逐句对照支持 30、60 或 120 秒")
    rows = list(sentences(segments))
    signals = list(series(metrics))
    samples = sorted(motion.get("samples", []), key=lambda item: item["time"])
    times = [s["time"] for s in samples]
    notes_at = {n["time"]: n for n in notes}
    starts = [row["time"] for row in rows]
    intervals = [v for v in signals if v.step >= 30]
    coarse = max(intervals, key=lambda v: v.step, default=None)
    for index, row in enumerate(rows, 1):
        start, end = row["time"], row["end"]
        during, metrics_at = [], []
        for signal in signals:
            current, pair = signal.compare(start, end, span, duration)
            if current:
                during.append(current)
            if pair:
                metrics_at.append(pair)
        labels = Counter()
        observed = 0
        for sample in samples[max(0, bisect_right(times, start)-1):bisect_left(times, max(end, start+.001))]:
            if sample.get("end", sample["time"]+1) <= start:
                continue
            observed += 1
            labels.update(sample.get("labels", []))
        shared = bisect_left(starts, max(end, start+.001)) - bisect_left(starts, start)
        warnings = []
        if row["siblings"] > 1:
            warnings.append("同段多句共用字幕时间")
        if coarse:
            i = bisect_right(coarse.times, start) - 1
            if i >= 0 and start < coarse.times[i] + coarse.step:
                lower = coarse.times[i]
                shared = max(shared, bisect_left(starts, lower+coarse.step)-bisect_left(starts, lower))
                warnings.append(f"含 {coarse.step} 秒分时数据，前后对照跳过本句所在时段")
        if shared > 1:
            warnings.append(f"同期 {shared} 句共用数据")
        if any(p["key"] == "spend" and p["delta"] != 0 for p in metrics_at):
            warnings.append("投流消耗也有变化")
        if not metrics_at:
            warnings.append("缺少完整前后对照")
        note = notes_at.get(start, {})
        label = intent(row["quote"])
        row.update(id=index, actions=list(labels), samples=observed, shared=shared, metrics=metrics_at,
                   during=during, label=note.get("label") or label, rewrite=note.get("rewrite", ""),
                   caution=" · ".join(warnings))
    return dict(rows=rows, rankings=_rankings(rows), span=span,
                bucketed=[s.key for s in signals if s.step])


def annotate(segments, table):
    """把本地结果压缩到高价值证据。全场逐句数据留在本地。"""
    by_line = {}
    for row in table["rows"]:
        by_line.setdefault(row["line"], row)
    priority = {item["id"] for group in table["rankings"] for item in group["items"][:3]}
    enriched = []
    for line, segment in enumerate(sorted((s for s in segments if s["text"].strip()), key=lambda s: s["start"])):
        row = by_line[line]
        info = {"label": row["label"]}
        if row["actions"]:
            info["motion"] = row["actions"]
        if row["caution"]:
            info["caution"] = row["caution"]
        if row["metrics"] and (row["id"] in priority or row["actions"]):
            info["changes"] = {m["name"]: [m["before"], m["after"]] for m in row["metrics"]
                               if m["key"] in ("entered", "left", "retention", "comments", "orders", "gmv", "spend")}
        comparison = dict(bucketed=table["bucketed"], span=table["span"],
                          ads={m["key"]: m for m in row["during"] if m["key"] in ("spend", "ad_gmv")},
                          pairs={m["key"]: m for m in row["metrics"]})
        enriched.append({**segment, "observations": info, "priority": row["id"] in priority,
                         "comparison": comparison})
    return enriched
