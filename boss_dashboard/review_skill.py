"""对话和无人值守复盘读取同一份项目 Skill，不执行上游脚本。"""
from __future__ import annotations

import sys
from pathlib import Path

from .criteria import profile


def _rules() -> str:
    source = Path(__file__).resolve().parents[1] / ".agents" / "skills" / "boss-live-review"
    installed = Path(sys.prefix) / "share" / "boss-dashboard" / "boss-live-review"
    for folder in (source, installed):
        entry = folder / "SKILL.md"
        if entry.is_file():
            rules = entry.read_text(encoding="utf8").partition("## 单场分析\n")[2].strip()
            if rules:
                return rules
    raise RuntimeError("未找到老板看台复盘 Skill，请更新完整项目并重新安装")


INSTRUCTIONS = _rules()


def scorecard(axes: list[dict]) -> dict:
    scores = [a["score"] for a in axes if a.get("score") is not None]
    return {"name": "老板看台复盘", "profile": profile(axes), "rated": len(scores),
            "score": round(sum(scores) / 6, 1) if len(axes) == len(scores) == 6 else None}


def context(statements: dict) -> dict:
    """只向模型附整场漏斗与最多三款商品的汇总，不重复发送分钟表和原话。"""
    def measured(row):
        return {k: v for k, v in row.items() if type(v) in (int, float) and k != "matched_points"}
    funnel = measured(statements.get("funnel", {}))
    products = [dict(measured(item), product=str(item.get("product", ""))[:64])
                for item in statements.get("products", [])[:3]]
    return {"funnel": funnel, "products": products} if funnel or products else {}
