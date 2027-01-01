"""本机样例匹配。只学人工确认的说法，先找内容再查顺序，避免顺序约束掩盖说反的节点。"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from .training_data import OPTIONS

_ALIASES = [
    (r"各位家人们?|家人们|宝宝们|宝子们|兄弟们|姐妹们|朋友们", ""),
    (r"刚进直播间|刚进来的|刚来到|新来的|刚进来|新朋友", "新进"),
    (r"先别划走|不要划走|别划走|别滑走|不要走|先别走|别走|先留下", "留下"),
    (r"等会儿|一会儿|待会儿?|等一下|接下来", "稍后"),
    (r"小黄车|购物袋|购物车", "购物车"),
    (r"去拍|拍下|直接拍|点购买|购买|拍单|下单", "下单"),
    (r"公屏|弹幕|评论区|留言区|留言", "评论"),
    (r"[扣打回敲]个?[1一]", "扣一"),
    (r"试试看|试一下|做个实验|实测|演示一下", "演示"),
    (r"退换货|退货|包退|可退", "退换"),
    (r"质保|保修", "保修"),
]


_FIGURE = re.compile(r"(?:\d+(?:\.\d+)?|[零一二三四五六七八九十百千两]+)(?:天|年|折|元|块|件|号|包|盒|毫升|公斤|斤|%)")
_NEGATED = re.compile(r"(?:不|无|没|不能|不再)(?:支持|可以|包退|退换|退货|保修|含|防水|适合|能用|允许|提供)")


def _meaning_change(expected, actual):
    if bool(_NEGATED.search(expected)) != bool(_NEGATED.search(actual)):
        return "肯定与否定说法有差异"
    if set(_FIGURE.findall(expected)) != set(_FIGURE.findall(actual)):
        return "价格、数量或期限等具体条件有变化"
    return ""


def _clean(text):
    text = "".join(re.findall(r"[\w]", text.lower()))
    for pattern, replace in _ALIASES:
        text = re.sub(pattern, replace, text)
    return text


def _terms(text):
    return {text[i:i+2] for i in range(len(text)-1)} or {text}


@dataclass
class Candidate:
    score: float
    index: int
    rows: list
    status: str
    basis: str
    gaps: list


class Index:
    def __init__(self, rows):
        self.rows = rows
        self.text = [_clean(r["quote"]) for r in rows]
        self.words = [_terms(t) if t else set() for t in self.text]
        self.by_term = defaultdict(list)
        self.by_label = defaultdict(list)
        for i, row in enumerate(rows):
            for term in self.words[i]:
                self.by_term[term].append(i)
            if row["label"] != "讲解":
                self.by_label[row["label"]].append(i)

    def candidates(self, node, index, sid):
        variants = [node["sample"]["lines"]]
        variants.extend(lines for key, lines in node["corrections"].items() if key != sid and lines)
        labels = {node["purpose"]} if node["purpose"] in OPTIONS else set()
        for learned, lines in enumerate(variants):
            parts = [_clean(r["quote"]) for r in lines]
            text = "".join(parts)
            if not text:
                continue
            expected = _terms(text)
            starts = {i for term in expected for i in self.by_term.get(term, ())}
            # 允许同一段话跨不同数量的字幕。短句不得吞掉无关的上下句。
            for i in starts:
                if not self.text[i]:
                    continue
                actual, observed = "", set()
                for j in range(i, min(len(self.rows), i + max(3, len(lines)+2))):
                    if j > i and self.rows[j]["time"] - self.rows[j-1]["end"] > 20:
                        break
                    if actual and self.text[j]:
                        observed.add(actual[-1]+self.text[j][0])
                    actual += self.text[j]
                    observed.update(self.words[j])
                    exact = actual == text
                    shared = len(observed & expected)
                    similarity = 2*shared/(len(observed)+len(expected))
                    if not exact and (shared < 2 or similarity < .32):
                        if len(actual) > len(text)*2:
                            break
                        continue
                    window = self.rows[i:j+1]
                    same_intent = any(row["label"] in labels and row["label"] != "讲解" for row in window)
                    score = 1.0 if exact else min(.98, similarity + (.08 if same_intent else 0))
                    gaps = [line["quote"] for line, part in zip(lines, parts)
                            if len(part) >= 3 and part not in actual
                            and len(_terms(part) & observed) / len(_terms(part)) < .2]
                    if exact:
                        basis = "命中已确认说法" if learned else "标杆原话或同义说法"
                    else:
                        basis = "已学说法相近" if learned else "原话与目的相近" if same_intent else "原话相近"
                    change = _meaning_change("".join(r["quote"] for r in lines), "".join(r["quote"] for r in window))
                    if change and not gaps:
                        status, basis = "check", change
                        score = min(score, .56)
                    elif gaps and len(gaps) < len(lines):
                        status = "partial"
                    elif score < .57:
                        status = "check"
                    else:
                        status = "matched"
                    yield Candidate(score, index, window, status, basis, gaps)
                    if exact or len(actual) > len(text)*2:
                        break
        # 同一目的仅作为复核线索，不能单凭标签认定内容已经覆盖。
        for label in labels:
            for i in self.by_label.get(label, ()):
                yield Candidate(.25, index, [self.rows[i]], "check", "仅目的相近", [])


def align(script, nodes, session_id):
    sid = str(session_id)
    index = Index(script.rows)
    assigned, occupied, options, stale = {}, set(), [], set()
    for n, node in enumerate(nodes):
        override = node["corrections"].get(sid)
        if override is not None:
            try:
                selected = script.select(override) if override else []
            except ValueError:
                stale.add(n)
            else:
                assigned[n] = Candidate(1, n, selected, "matched" if selected else "missing",
                                        "人工确认" if selected else "人工确认遗漏", [])
                occupied.update(r["id"] for r in selected)
                continue
        options.extend(index.candidates(node, n, sid))

    # 节点不能复用同一句。先分配高证据的短窗口，再给低证据节点找备选。
    options.sort(key=lambda c: (-c.score, len(c.rows), c.index, c.rows[0]["id"]))
    for item in options:
        if item.index in assigned or any(row["id"] in occupied for row in item.rows):
            continue
        assigned[item.index] = item
        occupied.update(r["id"] for r in item.rows)
    for n in range(len(nodes)):
        assigned.setdefault(n, Candidate(0, n, [], "missing", "未找到对应原话", []))
    return [assigned[i] for i in range(len(nodes))], stale


def _issue(kind, title, evidence, advice):
    return dict(kind=kind, title=title, evidence=evidence, advice=advice)


def _delivery(node, new):
    ref = node["sample"]
    if ref["visible"] and new["visible"]:
        missed = set(ref["actions"]) - set(new["actions"])
        extra = set(new["actions"]) - set(ref["actions"])
        if missed or extra:
            advice = node["gesture"] or ("说到卖点时，将商品举到画面中央，停一拍再讲区别。"
                                          if missed & {"展示动作候选", "抬手"} else
                                          "对照回放检查视线与镜头，示范时保持商品和双手在画面内。")
            yield _issue("movement", "肢体动作有差异", f"标杆 {ref['movement']}，新人 {new['movement']}", advice)
    before, after = ref["audio"], new["audio"]
    changes, tips = [], []
    if before.get("rate") and after.get("rate"):
        delta = after["rate"] - before["rate"]
        if abs(delta) >= max(35, before["rate"]*.25):
            changes.append(f"语速{('偏快' if delta > 0 else '偏慢')} {abs(delta):g} 字/分")
            tips.append("把长句拆成两拍，关键词后停一下" if delta > 0 else "删去重复铺垫，先说结论再举例")
    if "relative" in before and "relative" in after:
        delta = after["relative"] - before["relative"]
        if abs(delta) >= 4:
            changes.append(f"相对各自全场的混音声级相差 {abs(delta):g} dB")
            tips.append("先排查背景音乐与收音，再用重音突出关键词")
    if "pause" in before and "pause" in after:
        delta = after["pause"] - before["pause"]
        if abs(delta) >= 1:
            changes.append(f"句前间隔{('多' if delta > 0 else '少')} {abs(delta):g} 秒")
            tips.append("缩短转场空档，接上上一句" if delta > 0 else "留出一拍给观众反应")
    if changes:
        advice = "。".join(([node["expression"]] if node["expression"] else []) + tips)
        yield _issue("expression", "情绪表达与节奏", " · ".join(changes), advice)


def _position(i, nodes, matches):
    def usable(c):
        return c.rows and c.status != "check"

    earlier = [j for j in range(i) if usable(matches[j])]
    later = [j for j in range(i+1, len(nodes)) if usable(matches[j])]
    if not matches[i].rows:
        if earlier:
            return f"在「{nodes[earlier[-1]]['purpose']}」之后补上"
        if later:
            return f"在「{nodes[later[0]]['purpose']}」之前补上"
        return "按标杆顺序补上"
    if not usable(matches[i]):
        return ""
    pos = matches[i].rows[0]["id"]
    for j in reversed(earlier):
        if matches[j].rows[0]["id"] > pos:
            return f"节点提前，应放在「{nodes[j]['purpose']}」之后"
    for j in later:
        if matches[j].rows[0]["id"] < pos:
            return f"节点滞后，应放在「{nodes[j]['purpose']}」之前"
    return ""


def _internal_order(node, sample):
    parts = [_clean(r["quote"]) for r in node["sample"]["lines"]]
    speech = _clean(sample["quote"])
    positions = [speech.index(p) for p in parts if len(p) >= 3 and speech.count(p) == 1]
    return positions != sorted(positions)


def compare(script, nodes, session_id):
    matches, stale = align(script, nodes, session_id)
    items = []
    evaluated = dict(movement=0, expression=0)
    for i, (node, hit) in enumerate(zip(nodes, matches)):
        sample = script.sample(hit.rows, node["metric"]) if hit.rows else None
        position = _position(i, nodes, matches)
        problems = []
        if hit.status == "missing":
            problems.append(_issue("missing", "内容缺失" if hit.basis == "人工确认遗漏" else "疑似缺少内容",
                                   hit.basis, position + "这段话，" + node["goal"]))
        elif hit.status == "partial":
            problems.append(_issue("missing", "内容可能不全", "未对齐的说法 · " + " ".join(hit.gaps),
                                   "补齐上面的要点，再接下一句。"))
        elif hit.status == "check":
            advice = ("先核实本场适用条件，再把正确的限制和承诺讲完整。" if hit.basis.endswith(("差异", "变化"))
                      else "回听后确认这句话能否做到「" + node["goal"] + "」。")
            problems.append(_issue("check", "内容待确认", hit.basis, advice))
        if i in stale:
            problems.append(_issue("check", "新人原话已变化", "原纠正位置失效", "请重新选择本场对应的原话。"))
        if sample and position:
            problems.append(_issue("order", "顺序有误", position, "按标杆顺序重排，再录一遍衔接。"))
        if sample and hit.status != "check":
            if _internal_order(node, sample):
                problems.append(_issue("order", "段内错序", "勾选的几句原话顺序有变化", "按下方跟练原话的顺序重讲这段。"))
            before = node["sample"]
            evaluated["movement"] += int(before["visible"] and sample["visible"])
            evaluated["expression"] += int(any(k in before["audio"] and k in sample["audio"]
                                               for k in ("rate", "pause", "relative")))
            problems.extend(_delivery(node, sample))
        kinds = list(dict.fromkeys(p["kind"] for p in problems))
        items.append(dict(node_id=node["id"], match=sample, status=hit.status, basis=hit.basis,
                          corrected=str(session_id) in node["corrections"], issues=problems, kinds=kinds,
                          practice=" ".join(hit.gaps) if hit.status == "partial" else node["sample"]["quote"]))
    counts = {k: sum(k in item["kinds"] for item in items)
              for k in ("missing", "check", "order", "movement", "expression")}
    counts.update(total=len(items), covered=sum(item["status"] == "matched" for item in items))
    return dict(items=items, counts=counts, evaluated=evaluated)
