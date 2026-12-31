"""本机档案、SQLite 和 HTTP 共用的 JSON 边界。缺失数值不能当作零。"""
from __future__ import annotations

import json
import math
from numbers import Integral, Real


def _finite(number):
    return number if math.isfinite(number) else None


def clean(data):
    """识别器偶尔返回非有限置信度或 NumPy 标量。只处理值，保留原文与整数精度。"""
    if type(data) in (str, int, bool) or data is None:
        return data
    if isinstance(data, dict):
        return {k: clean(v) for k, v in data.items()}
    if isinstance(data, (tuple, list)):
        return [clean(v) for v in data]
    if isinstance(data, Integral):
        return int(data)
    if isinstance(data, Real):
        return _finite(float(data))
    return data


def loads(raw):
    # 旧版原稿可能含裸 NaN、±Infinity 或指数溢出。原文件留在磁盘上，不就地改写。
    return json.loads(raw, parse_constant=lambda _: None, parse_float=lambda v: _finite(float(v)))


def dumps(data, *, indent=None) -> str:
    try:
        return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=indent)
    except (ValueError, TypeError):
        return json.dumps(clean(data), ensure_ascii=False, allow_nan=False, indent=indent)
