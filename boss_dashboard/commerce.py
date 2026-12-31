"""本地经营复盘。全场成交与投流支付分开统计，缺失值不补零。"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from . import json_data
from . import analytics


def _clicks(rows: list[dict]) -> dict:
    views, clicks, _ = analytics.paired_totals(rows, "views", "clicks")
    return dict(matched_views=views, matched_clicks=clicks, click_rate=clicks / views if views else None)


def _products(rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        if row.get("product"):
            groups[row["product"]].append(row)
    items = []
    for product, samples in groups.items():
        values = analytics.totals(samples, ("views", "clicks", "cart", "orders", "gmv"))
        items.append({"product": product, **values, **_clicks(samples)})
    return sorted(items, key=lambda item: (item["gmv"] is None, -(item["gmv"] or 0)))


def _minutes(points: list[dict], segments: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for point in points:
        groups[int(point["time"] // 60) * 60].append(point)
    quotes = {}
    for segment in segments:
        start = segment["start"]
        minute = int(start // 60) * 60
        text = segment["text"].strip()
        if text and minute in groups and (minute not in quotes or start < quotes[minute][0]):
            quotes[minute] = start, text[:80]

    minutes = []
    for t, rows in groups.items():
        online = next((r["online"] for r in reversed(rows) if r.get("online") is not None), None)
        quote_time, quote = quotes.get(t, (None, ""))
        summary = analytics.summarize(rows, 60)
        values = {key: summary[key] for key in ("entered", "left", "net_entered", "orders", "gmv",
                                               "views", "clicks", "cart", "spend", "ad_gmv", "ad_roi")}
        minutes.append(dict(time=t, online=online, quote=quote, quote_time=quote_time, **values))
    return minutes


def statements(metrics: list[dict], segments: list[dict], duration: float | None,
               product_rows: list[dict] | None = None) -> dict:
    """metrics 用于全场统计。原始导入表只提供商品分组，不能再加到全场。"""
    def within(t):
        return t >= 0 and (not duration or t <= duration)

    samples = [row for row in metrics if within(row["time"])]
    points = analytics.room_points(samples)
    products = samples if product_rows is None else [row for row in product_rows if within(row["time"])]
    summary = analytics.summarize(points, duration or 0)
    funnel = {key: summary[key] for key in ("views", "clicks", "cart", "orders", "gmv", "spend",
              "ad_gmv", "ad_roi", "matched_spend", "matched_ad_gmv", "matched_points",
              "entered", "left", "net_entered")}
    funnel.update(_clicks(points))
    return {"funnel": funnel, "products": _products(products),
            "minutes": _minutes(points, [s for s in segments if within(s["start"])])}


def _period(summaries: list[dict]) -> dict:
    # 只接受本场已经配对的金额。即使两列都有总数，也可能来自完全不同的时段。
    paired = [s for s in summaries if (s.get("matched_spend") or 0) > 0
              and s.get("matched_ad_gmv") is not None]
    amounts = analytics.totals(paired, ("matched_spend", "matched_ad_gmv"))
    spend = amounts["matched_spend"]
    return dict(sessions=len(summaries), matched_sessions=len(paired),
                ad_roi=amounts["matched_ad_gmv"] / spend if spend else None,
                **amounts, **analytics.totals(summaries, ("orders", "gmv")))


def weekly(sessions: list[dict], now: datetime | None = None) -> dict:
    """按开播时刻比较最近 7 天和此前 7 天，场次在分界点归入较新的一周。"""
    now = now or datetime.now(timezone.utc)
    boundary, since = now - timedelta(days=7), now - timedelta(days=14)
    current, previous = [], []
    for session in sessions:
        summary = session.get("summary")
        if not summary:
            continue
        start = datetime.fromisoformat(session["started_at"])
        if not since <= start <= now:
            continue
        if isinstance(summary, str):
            summary = json_data.loads(summary)
        if summary:
            (current if start >= boundary else previous).append(summary)
    return dict(current=_period(current), previous=_period(previous))
