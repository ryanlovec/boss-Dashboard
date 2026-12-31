"""分析录像时间轴。经营数据按区间增量统计，在线人数和留存率是采样值。"""
from __future__ import annotations

import bisect
import csv
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from . import json_data

LABELS = {
    "time": "时间", "online": "在线人数", "entered": "进场人数", "left": "离场人数",
    "comments": "弹幕数", "likes": "点赞数", "follows": "新增关注", "gifts": "礼物数",
    "clicks": "商品点击", "orders": "支付订单", "gmv": "支付金额", "retention": "留存率",
    "views": "商品曝光", "cart": "加购人数", "paid": "支付人数", "impressions": "直播曝光",
    "spend": "投流消耗", "ad_gmv": "投流支付金额",
}
SUMS = set(LABELS) - {"time", "online", "retention"}
PRODUCT_SUMS = {"views", "clicks", "cart", "orders", "paid", "gmv", "spend", "ad_gmv"}
ALIASES = {v: k for k, v in LABELS.items()} | {k: k for k in LABELS}
ALIASES.update({"秒": "time", "时间(秒)": "time", "时间戳": "time", "在线": "online",
                "进场": "entered", "订单数": "orders", "商品点击人数": "clicks", "成交金额": "gmv",
                "千川消耗": "spend", "千川支付金额": "ad_gmv", "商品曝光人数": "views",
                "商品": "product", "商品名称": "product", "product": "product"})


def read_json(path: Path, default):
    return json_data.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, value) -> None:
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_text(json_data.dumps(value), encoding="utf-8")
    temp.replace(path)


def seconds(value) -> float:
    if hasattr(value, "hour"):
        return value.hour * 3600 + value.minute * 60 + value.second
    fields = str(value).replace(",", ".").split(":")
    total = 0.
    for part in fields:
        total = total * 60 + float(part)
    if not math.isfinite(total) or not 0 <= total <= 86400 * 7:
        raise ValueError("时间应为相对录像起点的秒数或时分秒")
    return total


def read_transcript(path: Path) -> list[dict]:
    if path.suffix.lower() == ".json":
        data = read_json(path, {})
        rows = data.get("segments", []) if isinstance(data, dict) else data
    else:
        text = path.read_text(encoding="utf-8-sig").replace("\r", "")
        rows = []
        for block in re.split(r"\n\s*\n", text.strip()):
            match = re.search(r"([\d:,.]+)\s*-->\s*([\d:,.]+)[^\n]*\n(.+)", block, re.S)
            if match:
                rows.append(dict(zip(("start", "end", "text"), match.groups())))
    segments = []
    for row in rows:
        start, end = seconds(row["start"]), seconds(row["end"])
        if end < start:
            raise ValueError("字幕结束时间早于开始时间")
        segments.append({"start": start, "end": end, "text": str(row["text"]).strip()})
    if not segments:
        raise ValueError("没有可用的带时间戳文字，请导入 SRT 或含 segments 的 JSON")
    return sorted(segments, key=lambda s: s["start"])


def _table(path: Path) -> Iterable:
    if path.suffix.lower() == ".xlsx":
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            yield from book.active.values
        finally:
            book.close()
    else:
        with path.open(encoding="utf-8-sig", newline="") as f:
            yield from csv.reader(f)


def read_table(path: Path) -> list[dict]:
    rows = _table(path)
    columns = [ALIASES.get(str(h).strip().lower()) for h in next(rows, [])]
    if "time" not in columns or not (set(columns) & (set(LABELS) - {"time"})):
        raise ValueError("表头需要 time 和至少一项指标，如 online、clicks、orders")
    result = []
    for number, cells in enumerate(rows, 2):
        values = {k: v for k, v in zip(columns, cells) if k and v not in ("", None, "-", "—")}
        product = str(values.pop("product", "")).strip()
        if not values or set(values) == {"time"}:
            continue
        try:
            row = {"time": seconds(values.pop("time"))}
            if product:
                row["product"] = product
            for key, value in values.items():
                raw = str(value).strip().replace(",", "")
                num = float(raw.rstrip("%"))
                if key == "retention":
                    if raw.endswith("%"):
                        num /= 100
                    if num > 1:
                        raise ValueError
                if not math.isfinite(num) or num < 0:
                    raise ValueError
                row[key] = num
            result.append(row)
        except (KeyError, ValueError, TypeError):
            raise ValueError(f"经营数据第 {number} 行格式错误。时间用秒，留存率用 0 至 1 的小数或百分号") from None
    if not result:
        raise ValueError("表格为空")
    return sorted(result, key=lambda r: r["time"])


def aggregate(events: Iterable[dict], origin: float | None = None, offset: float = 0.) -> list[dict]:
    bins = {}
    for event in events:
        stamp = event.get("timestamp")
        if stamp is None:
            continue
        if origin is None:
            origin = stamp
        t = math.floor(stamp - origin + offset)
        if t < 0:
            continue
        row = bins.setdefault(t, {"time": t})
        for key in SUMS & event.keys():
            if event[key] is not None:
                row[key] = row.get(key, 0) + event[key]
        if event.get("online") is not None:
            row["online"] = event["online"]
    return [r for _, r in sorted(bins.items()) if len(r) > 1]


def paired_totals(rows: list[dict], base: str, value: str) -> tuple[float | None, float | None, int]:
    """比率只用同时观测到两项且分母有效的数据，保留明确的零支付、零点击。"""
    bases, values = [], []
    for row in rows:
        denominator = row.get("matched_" + base, row.get(base))
        numerator = row.get("matched_" + value, row.get(value))
        if denominator is not None and denominator > 0 and numerator is not None:
            bases.append(denominator)
            values.append(numerator)
    if not bases:
        return None, None, 0
    return round(math.fsum(bases), 2), round(math.fsum(values), 2), len(bases)


def _merge(target: dict, row: dict, increments: set) -> None:
    for key, value in row.items():
        if key in ("time", "product") or value is None:
            continue
        target[key] = target.get(key, 0) + value if key in increments else value


def room_points(rows: list[dict]) -> list[dict]:
    """同一时点，全场行逐项优先。明细中的房间数据只取末次，商品增量才相加。"""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["time"]].append(row)
    points = []
    for t, group in sorted(grouped.items()):
        if len(group) == 1 and not group[0].get("product"):
            points.append(group[0])
            continue
        room, details = {}, {}
        products = []
        for row in group:
            if row.get("product"):
                products.append(row)
                _merge(details, row, PRODUCT_SUMS)
            else:
                _merge(room, row, SUMS)
        point = {"time": t, **details, **room}
        # 折叠明细前配对，防止把甲商品的曝光与乙商品的点击，或全场与单品混算。
        for base, value in (("views", "clicks"), ("spend", "ad_gmv")):
            if base in point and value in point and (base not in room or value not in room):
                paired_base, paired_value, _ = paired_totals(products, base, value)
                point["matched_" + base] = paired_base
                point["matched_" + value] = paired_value
        points.append(point)
    return points


def _metrics_file(path: Path) -> list[dict]:
    return [{k: v for k, v in row.items() if v is not None}
            for row in read_json(path, []) if type(row.get("time")) in (int, float)]


def business_rows(directory: Path) -> list[dict]:
    """手工导入的列优先，避免两个来源重复记账或互相拼凑比率。"""
    explicit = _metrics_file(directory / "经营数据.json")
    manual = {key for r in explicit for key in r} & (LABELS.keys() - {"time"})
    for pair in ({"spend", "ad_gmv"}, {"views", "clicks"}):
        if pair & manual:
            manual.update(pair)
    for source in ("douyin", "qianchuan"):
        for row in _metrics_file(directory / f"后台-{source}.json"):
            values = {k: v for k, v in row.items() if k not in manual}
            if values.keys() - {"time", "product"}:
                explicit.append(values)
    return explicit


def metrics_for(directory: Path) -> list[dict]:
    explicit = business_rows(directory)
    recorded = _metrics_file(directory / "互动数据.json")
    # A manual export replaces the corresponding signal, never sum two copies.
    manual_keys = {k for row in explicit for k in row} - {"time"}
    combined = []
    for row in recorded:
        item = {k: v for k, v in row.items() if k not in manual_keys and v is not None}
        if len(item) > 1:
            combined.append(item)
    return room_points(combined + explicit)


def totals(rows: list[dict], keys: Iterable[str]) -> dict:
    result = {}
    for k in keys:
        values = [r[k] for r in rows if r.get(k) is not None]
        result[k] = round(math.fsum(values), 2) if values else None
    return result


def summarize(rows: list[dict], duration: float) -> dict:
    if any(r.get("product") for r in rows):
        rows = room_points(rows)
    online = [r["online"] for r in rows if r.get("online") is not None]
    summary = {"duration": round(duration, 2), "peak_online": max(online, default=None),
               "avg_online": round(sum(online) / len(online), 1) if online else None}
    summary.update(totals(rows, SUMS))
    spend, revenue, count = paired_totals(rows, "spend", "ad_gmv")
    net = [r["entered"] - r["left"] for r in rows
           if r.get("entered") is not None and r.get("left") is not None]
    summary.update(matched_spend=spend, matched_ad_gmv=revenue, matched_points=count,
                   ad_roi=revenue / spend if spend else None,
                   net_entered=round(math.fsum(net), 2) if net else None)
    return summary


def highlights(metrics: list[dict], segments: list[dict]) -> list[float]:
    ranked = []
    prev = None
    for row in metrics:
        if "online" in row:
            if prev is not None and row["online"] != prev:
                ranked.append((abs(row["online"] - prev) / max(1, prev), row["time"]))
            prev = row["online"]
        if row.get("orders") or row.get("clicks"):
            ranked.append((1, row["time"]))
    phrases = [s["start"] for s in segments if re.search("下单|别划走|价格|上链接|优惠|关注|福利|展示", s["text"])]
    return sorted(set([t for _, t in sorted(ranked, reverse=True)[:12]] + phrases[:8]))


def correlations(segments: list[dict], rows: list[dict], duration: float) -> list[dict]:
    """Use indexed ranges, never allocate a shared conversion to individual sentences."""
    series = defaultdict(list)
    for row in rows:
        for k, value in row.items():
            if k in LABELS and k != "time":
                series[k].append((row["time"], value))
    indexes = {}
    for key, pairs in series.items():
        times, cumulative = [], [0.]
        for t, value in pairs:
            times.append(t)
            cumulative.append(cumulative[-1] + value)
        indexes[key] = times, cumulative
    findings = []
    for n, seg in enumerate(segments):
        start, end = seg["start"], seg["end"]
        item = {"id": n + 1, "time": start, "end": end, "quote": seg["text"], "windows": {}}
        for span in (5, 15, 30, 60, 120, 300):
            if start < span or end + span > duration:
                continue
            window = {}
            for k, (times, sums) in indexes.items():
                a, b = bisect.bisect_left(times, start-span), bisect.bisect_left(times, start)
                c, d = bisect.bisect_left(times, end), bisect.bisect_left(times, end+span)
                if a == b or c == d:
                    continue
                before, after = sums[b]-sums[a], sums[d]-sums[c]
                if k not in SUMS:
                    before, after = before/(b-a), after/(d-c)
                window[k] = [round(before, 4), round(after, 4)]
            if window:
                item["windows"][str(span)] = window
        findings.append(item)
    return findings


def local_report(segments: list[dict], metrics: list[dict], duration: float) -> dict:
    data = correlations(segments, metrics, duration)
    findings = []
    groups = [("entered", "进场"), ("retention", "停留"), ("left", "离场"),
              ("orders", "支付转化"), ("clicks", "商品点击"), ("comments", "互动"),
              ("follows", "关注"), ("online", "在线变化")]
    for key, category in groups:
        span = "60" if key in ("orders", "clicks") else "30"
        candidates = []
        for row in data:
            pair = row["windows"].get(span, {}).get(key)
            if pair and pair[0] != pair[1]:
                candidates.append((abs(pair[1]-pair[0]), row, pair))
        picked = []
        for _, row, pair in sorted(candidates, key=lambda v: -v[0]):
            if any(abs(t-row["time"]) < int(span) for t in picked):
                continue
            picked.append(row["time"])
            fmt = lambda v: f"{v:.1%}" if key == "retention" else f"{v:g}"
            findings.append(dict(time=row["time"], category=category, quote=row["quote"],
                observation=f"{LABELS[key]}由 {fmt(pair[0])} 变为 {fmt(pair[1])}",
                evidence=f"话术前、后各 {span} 秒的已采集样本，时段可能与相邻话术重叠。仅说明关联。",
                suggestion="回放前后片段，核对投流、优惠及商品是否变化。下场固定其他条件后再对比。"))
            if len(picked) >= 10:
                break
    actions = []
    missing = [LABELS[k] for k in ("entered", "retention", "orders") if not any(k in r for r in metrics)]
    if missing:
        actions.append("补充分时数据以分析" + "、".join(missing) + "。")
    if not segments:
        actions.append("导入带时间戳的 SRT 或 JSON，或在 Mac 上启用本地转写。")
    if segments and not findings:
        actions.append("当前没有足够的前后样本或指标变化，暂不判断话术效果。")
    if findings:
        actions.append("优先复看变化明显的时间点，同一笔订单不能重复计入话术贡献。")
    return {"source": "本地统计", "overview": f"录像 {duration/60:.1f} 分钟，{len(segments)} 段文字，"
            f"{len(metrics)} 个数据时间点。在线波动不能单独证明引流、停留或成交。",
            "findings": findings, "actions": actions}
