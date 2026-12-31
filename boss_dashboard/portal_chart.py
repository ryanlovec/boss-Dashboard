"""单场报表只有趋势图时，悬停读取可见提示框。只接受完整、连续的分钟序列。"""
from __future__ import annotations

import asyncio
import math
import re

from playwright.async_api import Error

from .portal_table import _text, parse_table

_COARSE = re.compile(r"累计|累积|汇总|合计|总计|近\s*\d+\s*分钟|(?:^|[^第\d])(?:[2-9]|\d{2,})\s*分钟|"
                     r"小时级|每小时|按小时|移动平均")
_TIME = re.compile(r"(?:时间\s*:?\s*)?((?:\d{4}[-年/]\d{1,2}[-月/]\d{1,2}日?[ T]+)?"
                   r"\d{1,2}:\d{2}(?::\d{2})?|第\s*\d{1,5}\s*分钟)")
_VALUE = r"¥?\s*[0-9,.]+[%元人次单笔]?"
_TIP = r"""() => {
    const selectors = '[role=tooltip],[class*="tooltip" i],[id*="tooltip" i],div[style*="pointer-events: none"]';
    const shown = new Set();
    for (const el of document.querySelectorAll(selectors)) {
        const rect = el.getBoundingClientRect();
        const style = getComputedStyle(el);
        if (!rect.width || !rect.height || rect.bottom <= 0 || rect.top >= innerHeight ||
            rect.right <= 0 || rect.left >= innerWidth || style.visibility !== 'visible' ||
            Number(style.opacity) === 0) continue;
        const text = el.innerText?.trim();
        if (text && text.length <= 1200 && /\d[:：]\d\d|第\s*\d+\s*分钟/.test(text)) shown.add(text);
    }
    return [...shown];
}"""


def _tooltip(text: str) -> list[list]:
    """仅识别独立时间行和标签、数值对。数值口径和时间换算交给分时表模块。"""
    text = _text(text)
    if _COARSE.search(text):
        return []
    lines = [s.strip(" \t●•") for s in text.splitlines() if s.strip()]
    times = [match[1] for line in lines if (match := _TIME.fullmatch(line))]
    if len(times) != 1:
        return []
    headers, values = ["时间"], [times[0]]
    pending = ""
    for line in lines:
        if _TIME.fullmatch(line):
            pending = ""
            continue
        pair = re.fullmatch(rf"([^:\s]+?)[:\s]+({_VALUE})", line)
        if pair:
            name, value = pair.groups()
        elif pending and re.fullmatch(_VALUE, line):
            name, value = pending, line
        else:
            pending = line.rstrip(":").strip()
            continue
        pending = ""
        if name in headers:
            return []
        headers.append(name)
        values.append(value)
    return [headers, values] if len(headers) > 1 else []


def _series(tips: set[str], source: str, start: float, end: float, live_start: float) -> list[dict]:
    points = {}
    for text in tips:
        table = _tooltip(text)
        rows = parse_table(table, source, start, end, live_start=live_start)
        if not rows:
            continue
        row = rows[0]
        if "product" in row or points.setdefault(row["time"], row) != row:
            return []
    stamps = sorted(points)
    # 只认逐分钟数据。边缘最多允许不足一分钟，不能插值、补零或放大采样值。
    if len(stamps) < 2 or stamps[0] - max(start, live_start) >= 60 or end - stamps[-1] > 60:
        return []
    if any(b - a != 60 or points[a].keys() != points[b].keys() for a, b in zip(stamps, stamps[1:])):
        return []
    return [points[t] for t in stamps]


async def _read_charts(page, source: str, start: float, end: float, live_start: float) -> list[dict]:
    charts = page.locator("canvas:visible, svg:visible")
    candidates = await charts.evaluate_all("""nodes => nodes.flatMap((el, i) => {
        const box = el.getBoundingClientRect();
        return box.width >= 150 && box.height >= 64 ? [i] : [];
    })""")
    result = []
    if len(candidates) > 5:
        return []
    for index in candidates:
        chart = charts.nth(index)
        await chart.scroll_into_view_if_needed(timeout=1500)
        await page.mouse.move(0, 0)
        static = set(await page.evaluate(_TIP))
        title = await chart.evaluate("""el => (el.closest('figure, [role=figure], [class*="chart" i]') ||
            el.parentElement).innerText || ''""")
        if _COARSE.search(_text(title)):
            continue
        box = await chart.bounding_box()
        if not box:
            continue
        minutes = math.ceil((end - live_start) / 60)
        if minutes > box["width"]:
            continue
        # 对横轴逐点悬停，留出图例和刻度的边距。超时或未覆盖的分钟一律放弃。
        samples = max(48, 2 * minutes)
        tips = set()
        for step in range(samples):
            x = box["x"] + (step + .5) * box["width"] / samples
            await page.mouse.move(x, box["y"] + box["height"] * .5)
            for text in await page.evaluate(_TIP):
                tips.add(text)
        rows = _series(tips - static, source, start, end, live_start)
        if rows:
            if result and result != rows:
                return []
            result = rows
    return result


async def chart_rows(page, source: str, start: float, end: float, live_start: float) -> list[dict]:
    """调用方已确认官方域名、账号及单场开播时间。整个图表回退最多耗时 20 秒。"""
    if live_start is None or end <= max(start, live_start) or source not in {"qianchuan", "douyin"}:
        return []
    try:
        return await asyncio.wait_for(_read_charts(page, source, start, end, live_start), timeout=20)
    except (asyncio.TimeoutError, Error):
        return []
