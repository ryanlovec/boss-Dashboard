"""导出复盘和带时间轴的文字稿。所有内容在内存中生成。"""
from __future__ import annotations

import io
import json
import math
import re
from datetime import datetime
from html import escape

from .analytics import LABELS, summarize
from .transcriber import _timestamp, _to_srt


_MIME = {
    "html": "text/html", "md": "text/markdown", "json": "application/json",
    "txt": "text/plain", "srt": "application/x-subrip",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _text(value) -> str:
    if value is None:
        return ""
    # 过滤 XML 不能表示的字符，统一行内空白，避免用户文本插入新的字幕块。
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value))
    return " ".join(clean.split())


def _number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _clock(value) -> str:
    if not _number(value):
        return "时间未标注"
    return _timestamp(value).removesuffix(",000").replace(",", ".")


def _date(value) -> str:
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return stamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return _text(value)


def _score(axis: dict) -> str:
    value = axis.get("score")
    return f"{value:g} 分" if _number(value) and value <= 100 else "待评"


def _stats(detail: dict) -> list[tuple[str, str]]:
    metrics = detail.get("metrics") or []
    summary = detail["session"].get("summary") or {}
    observed = [{k: v for k, v in row.items() if _number(v)} for row in metrics]
    values = {**summarize(observed, 0), **summary}
    pairs = []
    if _number(summary.get("duration")):
        pairs.append(("录像时长", _clock(summary["duration"])))
    labels = {"peak_online": "最高在线", "avg_online": "平均在线", **LABELS}
    for key, label in labels.items():
        value = values.get(key)
        if key != "time" and _number(value):
            formatted = (f"{value:,.2f} 元" if key in {"gmv", "spend", "ad_gmv"} else
                         f"{value:.1%}" if key == "retention" else f"{value:,g}")
            pairs.append((label, formatted))
    return pairs


def _commerce(data: dict):
    funnel = data.get("funnel", {})
    products = data.get("products", [])
    rows = []
    if _number(funnel.get("click_rate")):
        rows.append(("配对商品点击率", f"{funnel['click_rate']:.1%}"))
    if funnel.get("net_entered") is not None:
        rows.append(("配对净进场", f"{funnel['net_entered']:+g}"))
    if _number(funnel.get("ad_roi")):
        rows += [("配对投流消耗", f"{funnel['matched_spend']:,.2f} 元"),
                 ("配对投流支付", f"{funnel['matched_ad_gmv']:,.2f} 元"),
                 ("投流支付 ROI", f"{funnel['ad_roi']:.2f}")]
    elif any(_number(funnel.get(k)) for k in ("spend", "ad_gmv")):
        rows.append(("投流支付 ROI", "缺少同一时段、同一口径的支付和正消耗"))
    if rows or products:
        yield "h2", "经营分析"
    if rows:
        yield "stats", rows
    if products:
        yield "h3", f"商品明细　按成交额列出 {min(10, len(products))}/{len(products)} 款"
        for p in products[:10]:
            values = [f"{label} {p[k]:,g}" for k, label in
                      (("views", "曝光"), ("clicks", "点击"), ("orders", "订单")) if _number(p.get(k))]
            if _number(p.get("gmv")):
                values.append(f"成交 {p['gmv']:,.2f} 元")
            yield "p", "　".join([_text(p["product"]), *values])


def _blocks(detail: dict):
    """不同载体共用同一份时间、原话和证据，缺失的分数保留待评状态。"""
    session = detail["session"]
    report = detail.get("report") or {}
    yield "title", f"{_text(detail.get('anchor_name')) or '主播'}的直播复盘"
    dates = [_date(session.get(key)) for key in ("started_at", "ended_at")]
    yield "meta", " 至 ".join(d for d in dates if d) or "场次时间未记录"
    if report.get("source"):
        yield "meta", "分析来源　" + _text(report["source"])
    if skill := report.get("skill"):
        total = _score(skill) if _number(skill.get("score")) else "总分待评"
        yield "meta", f"{_text(skill['profile'])}　已评 {skill['rated']}/6　{total}"
    yield "lead", _text(report.get("overview")) or "本场还没有生成复盘结论。"
    if report.get("coverage"):
        yield "meta", _text(report["coverage"])
    for warning in report.get("warnings") or []:
        yield "warning", _text(warning)
    yield "h2", "本场数据"
    pairs = _stats(detail)
    if pairs:
        yield "stats", pairs
    if not detail.get("metrics"):
        yield "p", "未采集到分时数据，暂时无法对照话术前后的变化。"
    else:
        yield "trends", detail["metrics"]
    yield from _commerce(report.get("commerce") or {})
    coach = report.get("coaching") or {}
    if coach.get("sentences"):
        yield "h2", "逐句对照 · 前后各 60 秒"
        yield "p", f"本地覆盖 {coach['sentences']} 句，{coach['paired']} 句有前后对照，{coach['with_actions']} 句有动作候选。同期变化不代表因果。"
        for item in coach.get("highlights", []):
            yield "h3", f"{_text(item['name'])} · {_clock(item['time'])}　{_text(item['metric'])} {item['delta']:+g}{_text(item['unit'])}"
            yield "quote", _text(item["quote"])
            yield "p", _text(" · ".join([*item["actions"], item["caution"]]).strip(" ·"))
        for task in coach.get("training", []):
            yield "h3", "下场训练 · " + _text(task["title"])
            for k in ("reason", "exercise", "rewrite", "goal"):
                yield "p", _text(task[k])
    axes = report.get("radar") or []
    if axes:
        yield "h2", "维度评估"
        if len(axes) == 6:
            yield "radar", axes
        for index, axis in enumerate(axes, 1):
            when = "　" + _clock(axis["time"]) if _number(axis.get("time")) else ""
            yield "h3", f"{index}. {_text(axis.get('name'))}　{_score(axis)}{when}"
            for key, label in (("description", "评估标准"), ("reason", "依据"), ("suggestion", "建议")):
                if axis.get(key):
                    yield "p", label + "　" + _text(axis[key])
    yield "h2", "关键证据"
    if not report.get("findings"):
        yield "p", "本场暂无可核对的关键片段。"
    for item in report.get("findings") or []:
        label = " · ".join(_text(item[k]) for k in ("kind", "category") if item.get(k))
        yield "h3", f"{_clock(item.get('time'))}　{label}"
        if item.get("quote"):
            yield "quote", _text(item["quote"])
        for key, label in (("observation", "观察"), ("evidence", "依据"), ("suggestion", "建议")):
            if item.get(key):
                yield "p", label + "　" + _text(item[key])
    if report.get("actions"):
        yield "h2", "下场行动"
        for action in report["actions"]:
            yield "bullet", _text(action)
    yield "h2", "复盘备注"
    if not detail.get("notes"):
        yield "p", "本场暂无备注。"
    for note in detail.get("notes") or []:
        yield "p", f"{_clock(note.get('time'))}　{_text(note.get('text'))}"
    if detail.get("segments"):
        yield "h2", "话术时间轴"
        for item in detail["segments"]:
            yield "clip", _line(item)


def _line(segment: dict) -> str:
    return (f"{_clock(segment['start'])} – {_clock(segment['end'])}　"
            f"{_text(segment['text'])}")


def _radar(axes: list[dict]) -> str:
    def point(index: int, radius: float) -> tuple[float, float]:
        angle = index * math.pi / 3
        return 140 + radius * math.sin(angle), 140 - radius * math.cos(angle)

    def polygon(points, style):
        coords = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        return f'<polygon class="{style}" points="{coords}"/>'

    svg = ['<div class="radar"><svg viewBox="0 0 280 280" role="img" aria-label="六维评估雷达图，满分一百分">']
    for radius in range(20, 101, 20):
        svg.append(polygon([point(i, radius) for i in range(6)], "grid"))
    points, labels = [], []
    for i, axis in enumerate(axes):
        x, y = point(i, 100)
        a, b = point(i, 121)
        svg.append(f'<path class="grid" d="M140 140 L{x:.1f} {y:.1f}"/>'
                   f'<text x="{a:.1f}" y="{b + 5:.1f}" text-anchor="middle">{i + 1}</text>')
        score = _score(axis)
        if score != "待评":
            points.append(point(i, axis["score"]))
        labels.append(f'<li>{i + 1}. {escape(_text(axis["name"]))}<strong>{score}</strong></li>')
    if len(points) == 6:
        svg.append(polygon(points, "area"))
    for x, y in points:
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4"/>')
    svg.append('</svg><ol>' + "".join(labels) + '</ol></div>')
    note = "满分 100 分，每圈 20 分。"
    if len(points) < 6:
        note += "待评项留空，只标出已有分数。"
    return "".join(svg) + f'<p class="meta">{note}</p>'


def _trends(rows: list[dict]) -> str:
    """为不同单位分图。长直播按时间顺序保留每组的高低点，控制导出体积。"""
    plots = []
    for key in ("online", "entered", "orders", "gmv", "retention", "comments", "clicks",
                "likes", "follows", "gifts", "left", "views", "paid", "cart", "impressions"):
        data = sorted((r["time"], r[key]) for r in rows if _number(r.get(key)) and _number(r.get("time")))
        if not data:
            continue
        first, last = data[0][0], data[-1][0]
        peak = max(value for _, value in data)
        if len(data) > 800:
            step = math.ceil(len(data) / 400)
            compact = [data[0]]
            for j in range(0, len(data), step):
                group = data[j:j + step]
                compact.extend(sorted((min(group, key=lambda p: p[1]), max(group, key=lambda p: p[1]))))
            data = compact + [data[-1]]
        points = []
        for t, value in data:
            x = 10 + 580 * (t - first) / (last - first) if last > first else 300
            y = 86 - 76 * value / (peak or 1)
            points.append(f"{x:.1f},{y:.1f}")
        high = f"{peak:.1%}" if key == "retention" else f"{peak:,.2f} 元" if key == "gmv" else f"{peak:,g}"
        plots.append(
            f'<figure><figcaption>{LABELS[key]}<strong>最高 {high}</strong></figcaption>'
            f'<svg viewBox="0 0 600 98" role="img" aria-label="{LABELS[key]}变化趋势">'
            '<path class="grid" d="M10 10H590 M10 48H590 M10 86H590"/>'
            f'<polyline points="{" ".join(points)}"/><circle cx="{x:.1f}" cy="{y:.1f}" r="4"/>'
            f'</svg><div class="scale"><span>{_clock(first)}</span><span>{_clock(last)}</span></div></figure>'
        )
        if len(plots) == 3:
            break
    return "".join(plots) + ('<p class="meta">各图纵轴从零到该指标最高值。折线连接采集点，'
                              '长序列保留分组高低点，缺失时段不补零。</p>' if plots else "")


_CSS = """
:root{color-scheme:light dark;--paper:#fff;--ink:#172524;--muted:#516363;--accent:#00695c;
--rule:#dbe4e2;--warn:#944f0f}
@media screen and (prefers-color-scheme:dark){:root{--paper:#12201f;--ink:#edf6f5;--muted:#b0c4c1;
--accent:#81dfc6;--rule:#36504a;--warn:#fac383}}
body{max-width:820px;margin:0 auto;padding:5vw;color:var(--ink);background:var(--paper);
font:16px/1.75 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
h1,h2,h3,dt,dd,p,blockquote{margin:0 0 .5em}h1{font-size:2em;line-height:1.35}
h2{font-size:1.4em;border-top:1px solid var(--rule);padding-top:.8em;margin-top:1.7em}
h3{font-size:1.05em;color:var(--accent);margin-top:1.4em}
.lead{font-size:1.16em;margin:1.2em 0}.meta,dt,.scale{color:var(--muted);font-size:.9em}
.warning{color:var(--warn)}blockquote{border-left:3px solid var(--accent);padding-left:1em}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:.6em}
dd{font-size:1.2em;font-weight:650}dt{margin-bottom:.1em}
figure{margin:1.3em 0}.scale,figcaption,li{display:flex;justify-content:space-between;gap:1em}
ol{list-style:none;padding:0;flex:1}li{border-bottom:1px solid var(--rule);padding:.4em 0}
.radar{display:flex;align-items:center;gap:2em}.radar svg{width:44%;max-height:300px}
svg{display:block;width:100%;font-size:14px;fill:var(--ink)}.grid{stroke:var(--rule);fill:none}
circle{fill:var(--accent)}polyline,.area{stroke:var(--accent);stroke-width:2;fill:none}
.area{fill:var(--accent);fill-opacity:.14}strong{color:var(--accent);white-space:nowrap}
.clip,.scale,dd{font-variant-numeric:tabular-nums}.clip{padding:.5em 0;border-bottom:1px solid var(--rule)}
@media screen and (max-width:540px){.radar{display:block}.radar svg{width:100%}body{font-size:15px}}
@page{size:A4;margin:18mm}
@media print{body{padding:0;font-size:11pt}h1,h2,h3{break-after:avoid}
figure,.radar,blockquote,.clip,dl>div{break-inside:avoid}p{orphans:2;widows:2}}
"""


def _html(detail: dict) -> bytes:
    output = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
              '<meta name="viewport" content="width=device-width,initial-scale=1">',
              '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">',
              '<title>直播复盘</title><style>', _CSS, '</style></head><body><main>']
    for kind, value in _blocks(detail):
        if kind == "radar":
            output.append(_radar(value))
        elif kind == "trends":
            output.append(_trends(value))
        elif kind == "stats":
            output.append("<dl>" + "".join(f"<div><dt>{escape(k)}</dt><dd>{escape(v)}</dd></div>"
                                           for k, v in value) + "</dl>")
        else:
            tag = {"title": "h1", "h2": "h2", "h3": "h3", "quote": "blockquote"}.get(kind, "p")
            prefix = "• " if kind == "bullet" else ""
            output.append(f'<{tag} class="{kind}">{prefix}{escape(value)}</{tag}>')
    return ("".join(output) + "</main></body></html>").encode()


def _markdown(detail: dict) -> bytes:
    prefixes = {"title": "# ", "h2": "## ", "h3": "### ", "quote": "> ", "bullet": "- "}
    blocks = []
    for kind, value in _blocks(detail):
        if kind in ("trends", "radar"):
            continue
        if kind == "stats":
            blocks.append("\n".join(f"- {key}　{metric}" for key, metric in value))
        else:
            safe = re.sub(r"([\\\x60*_\[\](){}|!#~])", r"\\\1", escape(value, quote=False))
            blocks.append(prefixes.get(kind, "") + safe)
    return ("\n\n".join(blocks) + "\n").encode()


def _word(detail: dict) -> bytes:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    page = doc.sections[0]
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Inches(1)
    for name, size in (("Normal", 12), ("Title", 19), ("Heading 1", 15), ("Heading 2", 13)):
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for theme in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme"):
            fonts.attrib.pop(qn("w:" + theme), None)
        fonts.set(qn("w:eastAsia"), "宋体")
        fmt = style.paragraph_format
        fmt.line_spacing, fmt.space_after = 1.1, Pt(6)
        fmt.space_before = Pt(12 if name.startswith("Heading") else 0)
        fmt.keep_with_next = name != "Normal"
    for border in doc.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")
    for kind, value in _blocks(detail):
        if kind in ("trends", "radar"):
            continue
        if kind == "stats":
            table = doc.add_table(rows=0, cols=2)
            table.style = "Light Shading Accent 1"
            for key, metric in value:
                left, right = table.add_row().cells
                left.text, right.text = key, metric
                right.paragraphs[0].alignment = 2
            continue
        style = {"title": "Title", "h2": "Heading 1", "h3": "Heading 2",
                 "bullet": "List Bullet"}.get(kind, "Normal")
        paragraph = doc.add_paragraph(value, style=style)
        if kind == "quote":
            paragraph.paragraph_format.left_indent = Inches(.25)
        elif kind == "meta" and paragraph.runs:
            paragraph.runs[0].font.size = Pt(10)
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()


def render(format: str, detail: dict) -> tuple[bytes, str, str]:
    if format not in _MIME:
        raise ValueError("不支持的导出格式")
    transcript = format in ("srt", "txt")
    session = detail["session"]
    identifier = int(session["id"])
    label = "文字稿" if transcript else "复盘报告"
    filename = f"{label}-场次{identifier}.{format}"
    if transcript:
        segments = detail.get("segments") or []
        if not segments:
            raise ValueError("本场暂无文字稿，请先转写或导入字幕")
        if format == "srt":
            body = _to_srt([dict(s, text=escape(_text(s["text"]), quote=False)) for s in segments])
        else:
            body = "\n".join(_line(s) for s in segments) + "\n"
        data = body.encode()
    elif format == "json":
        # 不导出数据库内部路径、签名地址及本地预览 URL。
        payload = {key: detail.get(key) for key in ("anchor_name", "segments", "metrics", "report", "notes")}
        payload["session"] = {key: session.get(key) for key in (
            "id", "anchor_id", "started_at", "ended_at", "status", "summary")}
        payload["frames"] = [{"time": f["time"]} for f in detail.get("frames") or []]
        data = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode()
    else:
        data = {"html": _html, "md": _markdown, "docx": _word}[format](detail)
    return data, _MIME[format], filename
