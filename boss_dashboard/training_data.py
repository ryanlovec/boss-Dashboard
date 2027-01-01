"""复用归档的录像时钟。选中多句只观察一次，不把同一段声音或同一笔订单相加。"""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from statistics import median

from . import analytics, json_data, review, signals


PRESETS = [
    ("开场引流", "点明适用人群，让新进观众了解本场价值", "entered"),
    ("留人预告", "预告马上可验证的看点，让观众留下看完", "retention"),
    ("互动提问", "提出一个具体问题，引导观众在评论区回答", "comments"),
    ("痛点引入", "说出一个使用困扰，让观众确认需求", "retention"),
    ("卖点讲解", "把产品特点对应到一个可感知的好处", "clicks"),
    ("商品演示", "让观众看清使用步骤与前后差别", "clicks"),
    ("信任答疑", "用可核实的事实回应顾虑，说明适用边界", "cart"),
    ("价格说明", "讲清规格、优惠条件和实际到手价", "cart"),
    ("成交引导", "给出清晰购买路径，引导有需求的观众下单", "orders"),
    ("关注引导", "说明持续关注的理由和下次开播内容", "follows"),
    ("讲解", "让观众听懂本段要点并继续观看", "online"),
]
OPTIONS = {label: dict(purpose=label, goal=goal, metric=metric) for label, goal, metric in PRESETS}
METRICS = {key: name for key, name in analytics.LABELS.items() if key != "time"}
_EXTRA = [
    ("成交引导", r"小黄车|点开链接|直接拍|拍[一二三\d]号|去购买|点链接|点击购买|选好规格"),
    ("留人预告", r"别走|不要走|先留下|先别滑|别滑|稍等|别着急|别急|看完|留[下在]"),
    ("互动提问", r"留言|打个|打在|弹幕|扣个|回个|敲个|说一说"),
    ("开场引流", r"进来的|刚进|新来的|第一次来|刚到|家人们好|大家好"),
    ("信任答疑", r"包退|质保|包换|退换|七天|运费险|承诺|保障"),
    ("关注引导", r"关注|粉丝团|下次开播"),
    ("商品演示", r"给[您你大家们]+看|做个实验|实际测|上身|试穿|看一下|仔细看|看效果|看镜头"),
    ("价格说明", r"价格|便宜|到手|优惠|折扣|满减|原价|省了|只要\d|[元块]钱"),
    ("痛点引入", r"是不是也|有没有遇到|困扰|烦恼|担心|痛点|最怕|总是|受不了"),
    ("卖点讲解", r"优点|特点|好处|优势|材质|设计|功能|解决|区别|成分"),
]


def purpose(text):
    base = signals.intent(text)
    if base not in ("讲解", "互动提问"):
        return base
    return next((label for label, pattern in _EXTRA if re.search(pattern, text)), base)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def result_text(key, during, pair):
    if not (during or pair):
        return "待验证 · 没有可用的" + METRICS[key] + "数据"
    parts = []
    if during:
        parts.append(f"同期{during['name']} {during['value']:g}{during['unit']}")
    if pair:
        unit = " 个百分点" if key == "retention" else pair["unit"]
        parts.append(f"前后各 60 秒{pair['name']} {pair['before']:g} → {pair['after']:g}"
                     f"（{pair['delta']:+g}{unit}）")
    else:
        parts.append("缺完整前后对照")
    return " · ".join(parts)


def _line(row):
    return {k: row[k] for k in ("id", "time", "end", "quote")}


def _voice(rows, baseline):
    # 字幕分成多句时，整段语速和混音电平只能取一次。
    segments = list({r["line"]: r for r in rows}.values())
    audio = {}
    for source, key in [("chars_per_minute", "rate"), ("rms_dbfs", "level"), ("pause_before", "pause")]:
        numbers = [r["audio"].get(source) for r in segments]
        valid = [n for n in numbers if _number(n)]
        if valid:
            audio[key] = round(median(valid), 2)
    if "level" in audio and baseline is not None:
        audio["relative"] = round(audio["level"] - baseline, 1)
    info = []
    if "rate" in audio:
        info.append(f"{audio['rate']:g} 字/分")
    if "pause" in audio:
        info.append(f"句前间隔 {audio['pause']:g} 秒")
    if "relative" in audio:
        info.append(f"相对本场 {audio['relative']:+g} dB")
    elif "level" in audio:
        info.append(f"混音 {audio['level']:g} dBFS")
    return audio, " · ".join(info) or "声音待核"


class Script:
    def __init__(self, session):
        folder = Path(session["directory"])
        segments = review.archive_segments(folder)
        self.duration = json_data.loads(session.get("summary") or "{}").get("duration") or 0
        self.rows = list(signals.sentences(s for s in segments if not self.duration or s["start"] <= self.duration))
        notes = analytics.read_json(folder / "复盘报告.json", {}).get("text_notes") or []
        hints = {n["time"]: n.get("label") for n in notes}
        for i, row in enumerate(self.rows, 1):
            hint = hints.get(row["time"])
            label = hint if hint in OPTIONS and row["siblings"] == 1 else purpose(row["quote"])
            row.update(id=i, label=label)
        levels = [(seg.get("audio") or {}).get("rms_dbfs") for seg in segments]
        valid = [v for v in levels if _number(v)]
        self.baseline = median(valid) if len(valid) >= 3 else None
        self.motion = analytics.read_json(folder / "动作时间轴.json", {}).get("samples", [])
        self.series = list(signals.series(r for r in analytics.metrics_for(folder)
                                          if not self.duration or 0 <= r["time"] <= self.duration))

    def transcript(self):
        return [_line(row) | {"label": row["label"]} for row in self.rows]

    def select(self, lines):
        if not isinstance(lines, list) or not lines:
            raise ValueError("请勾选本场的一句或多句原话")
        selected = {}
        for line in lines:
            i = line.get("id") if isinstance(line, dict) else None
            if (type(i) is not int or not 1 <= i <= len(self.rows)
                    or any(line.get(k) != v for k, v in _line(self.rows[i-1]).items())):
                raise ValueError("原话或时间已变化，请刷新后重新选句")
            selected[i] = self.rows[i-1]
        return [selected[i] for i in sorted(selected)]

    def current(self, sample):
        try:
            self.select(sample["lines"])
            return True
        except ValueError:
            return False

    def _movement(self, start, end):
        observations = [m for m in self.motion if m["time"] < max(end, start+.001)
                        and m.get("end", m["time"]+1) > start]
        single = [m for m in observations if m.get("people") == 1 and m.get("reliable", True)]
        actions = sorted({a for m in single for a in m.get("labels", []) if a != "口型变化"})
        reliable = len(single) >= 2 and len(single) == len(observations)
        if any(m.get("people", 0) > 1 for m in observations):
            text = "多人画面 · 动作待核"
        elif not reliable:
            text = "单人采样不足 · 动作待核"
        else:
            text = "、".join(actions) or "采样内未标出明显动作"
        return dict(samples=len(single), actions=actions if reliable else [], visible=reliable, movement=text)

    def sample(self, rows, metric=None):
        start, end = rows[0]["time"], max(r["end"] for r in rows)
        label = Counter(r["label"] for r in rows if r["label"] != "讲解").most_common(1)
        preset = OPTIONS[label[0][0] if label else "讲解"]
        warnings = []
        if any(r["siblings"] > 1 for r in rows):
            warnings.append("同段多句共用字幕时间与声音")
        if rows[-1]["id"] - rows[0]["id"] + 1 > len(rows):
            warnings.append("仅学习勾选原话，画面与经营数据含中间时段")
        results = {}
        for series in self.series:
            during, pair = series.compare(start, end, 60, self.duration)
            if series.step >= 30 and (during or pair):
                warnings.append(f"含 {series.step} 秒分时数据")
            if series.key == "spend" and pair and pair["delta"]:
                warnings.append("投流消耗同时变化")
            if during or pair:
                results[series.key] = dict(during=during, pair=pair, text=result_text(series.key, during, pair))
        if results:
            warnings.append("同期关联，不能单独归因")
        audio, voice = _voice(rows, self.baseline)
        info = dict(lines=[_line(r) for r in rows], time=start, end=end, quote=" ".join(r["quote"] for r in rows),
                    audio=audio, voice=voice, caution=" · ".join(dict.fromkeys(warnings)),
                    **self._movement(start, end))
        if metric:
            info["result"] = results.get(metric) or dict(text=result_text(metric, None, None))
        else:
            info.update(suggestion=preset, results=results)
        return info
