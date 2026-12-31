"""只从后台可见表格或导出文件取本场分时指标。返回北京时间对应的 Unix 秒。"""
from __future__ import annotations

import csv
import io
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZipFile

import openpyxl

from .analytics import ALIASES

_CN = timezone(timedelta(hours=8))
_MAX_BYTES = 16 * 1024 * 1024
_MAX_ROWS, _MAX_COLS, _MAX_CELLS = 50_000, 256, 1_000_000

_DOUYIN = {name: key for name, key in ALIASES.items() if key not in {"spend", "ad_gmv", "time"}}
_DOUYIN.update({
    "实时在线人数": "online", "当前在线人数": "online", "直播间在线人数": "online",
    "进入": "entered", "进入人数": "entered", "进入直播间人数": "entered", "进房人数": "entered",
    "离开": "left", "离开人数": "left", "离开直播间人数": "left", "离场": "left", "出场人数": "left",
    "评论数": "comments", "评论次数": "comments", "点赞次数": "likes", "新增粉丝": "follows",
    "新增关注人数": "follows", "新增粉丝数": "follows", "直播间曝光人数": "impressions",
    "直播曝光人数": "impressions", "直播间商品曝光人数": "views", "直播间商品点击人数": "clicks",
    "商品点击次数": "clicks", "商品曝光次数": "views", "商品加购人数": "cart", "商品名": "product",
    "支付订单数": "orders", "支付单量": "orders", "成交订单数": "orders", "成交人数": "paid",
    "直播间成交金额": "gmv", "支付gmv": "gmv", "直播间支付金额": "gmv",
})
# 千川仅认支付口径，不能把全场成交、结算或 ROI 作为归因支付金额。
_QIANCHUAN = {name: key for name, key in ALIASES.items() if key in {"spend", "ad_gmv"}}
_QIANCHUAN.update({
    "消耗": "spend", "广告消耗": "spend", "投放消耗": "spend",
    "支付金额": "ad_gmv", "广告支付金额": "ad_gmv", "支付gmv": "ad_gmv", "投放支付金额": "ad_gmv",
})
_ACCOUNTS = {"账号", "帐号", "抖音号", "抖音账号", "抖音昵称", "账号名称", "账号id", "主播",
             "主播名称", "主播昵称", "主播账号", "达人昵称", "账户", "账户名称", "账户id",
             "账号昵称", "昵称", "广告账户", "广告账户名称", "千川账号", "account"}
_CLOCK = {"时间", "时间戳", "日期时间", "统计时间", "数据时间", "时刻", "时间点", "时间(分钟)",
          "时间(分)", "分钟时间", "时间段", "time", "timestamp"}
_MINUTES = {"分钟", "第几分钟", "开播分钟", "开播后分钟", "时间(分钟)", "时间(分)", "minute"}
_SECONDS = {"秒", "时间(秒)", "开播后秒数"}
_TIMES = _CLOCK | _MINUTES | _SECONDS
_DATES = {"日期", "统计日期", "date"}
_TOTAL = re.compile(r"^(?:全部|全场|整场|本场|当日)?(?:累计|累积|合计|小计|总计|汇总|总和|total|subtotal)$")
_COARSE = re.compile(r"累计|累积|汇总|按小时|小时级|小时粒度|每小时|分小时|按天|按日|^小时$")


def _text(value) -> str:
    return "" if value is None else unicodedata.normalize("NFKC", str(value)).strip().lstrip("\ufeff")


def _header(value, aliases: dict) -> str:
    name = "".join(_text(value).casefold().split())
    unit = re.fullmatch(r"(.+)\((元|人|次|笔|单|%)\)", name)
    if not unit:
        return name
    key = aliases.get(unit[1])
    if key in {"gmv", "spend", "ad_gmv"}:
        return unit[1] if unit[2] == "元" else name
    if key == "retention":
        return unit[1] if unit[2] == "%" else name
    return unit[1] if key and unit[2] in {"人", "次", "笔", "单"} else name


def _number(value, key: str, *, percentage: bool = False) -> float | None:
    raw = _text(value)
    if key in {"gmv", "spend", "ad_gmv"}:
        raw = raw.removeprefix("¥").removesuffix("元").strip()
    elif key != "retention":
        raw = re.sub(r"[人次单笔]$", "", raw).strip()
    if key == "retention" and (raw.endswith("%") or percentage):
        raw, scale = raw.removesuffix("%"), .01
    else:
        scale = 1
    if not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+", raw):
        return None
    number = float(raw.replace(",", "")) * scale
    if math.isfinite(number) and (key != "retention" or number <= 1):
        return number
    return None


def _timestamp(value, name: str, date, live_start: float | None) -> float | None:
    if isinstance(value, datetime):
        return value.timestamp() if value.tzinfo else value.replace(tzinfo=_CN).timestamp()
    raw = _text(value)
    if name in {"时间戳", "timestamp"} and re.fullmatch(r"\d{10}(?:\d{3})?", raw):
        return float(raw) / (1000 if len(raw) == 13 else 1)
    # “分钟”是从零开始的时间偏移，“第 1 分钟”是开播后的首个区间。
    ordinal = re.fullmatch(r"第\s*(\d{1,5})\s*分钟", raw)
    if live_start is not None:
        if ordinal:
            n = int(ordinal[1])
            return live_start + (n - 1) * 60 if n else None
        if name in _MINUTES and re.fullmatch(r"\d{1,5}(?:\.0+)?", raw):
            n = int(float(raw)) - int(name == "第几分钟")
            return live_start + n * 60 if n >= 0 else None
        if name in _SECONDS and re.fullmatch(r"\d{1,6}(?:\.\d+)?", raw):
            return live_start + float(raw)

    clock = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?", raw)
    if clock and date not in (None, ""):
        raw = f"{_text(date).split(' ')[0]} {raw}"
    elif clock and live_start is not None:
        start = datetime.fromtimestamp(live_start, _CN)
        moment = start.replace(hour=int(clock[1]), minute=int(clock[2]), second=int(clock[3] or 0), microsecond=0)
        if moment < start.replace(second=0, microsecond=0):
            moment += timedelta(days=1)
        return moment.timestamp()
    raw = raw.replace("/", "-").replace("年", "-").replace("月", "-").replace("日", " ").strip()
    full = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})[T ]+(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?", raw)
    if full:
        return datetime(*map(int, full.groups("0")), tzinfo=_CN).timestamp()
    return None


def parse_table(rows: list[list], source: str, session_start: float, session_end: float, *,
                live_start: float | None = None, match: str = "") -> list[dict]:
    """未匹配到直播场次时只接受带完整日期的时间点，并按指定账号筛选。"""
    aliases = {"douyin": _DOUYIN, "qianchuan": _QIANCHUAN}.get(source)
    if not aliases or not rows or session_end < session_start:
        return []
    for index, row in enumerate(rows[:30]):
        headers = [_header(v, aliases) for v in row]
        times = [i for i, name in enumerate(headers) if name in _TIMES]
        metrics = {i: aliases[h] for i, h in enumerate(headers) if h in aliases}
        if times and set(metrics.values()) - {"product"}:
            if any(_TOTAL.fullmatch(h) or h in {"小时", "按小时", "小时级"} for h in headers):
                return []
            break
        if any(_COARSE.search(h) for h in headers):
            return []
    else:
        return []

    accounts = [i for i, name in enumerate(headers) if name in _ACCOUNTS]
    target = _text(match).lstrip("@").casefold()
    if target and live_start is None and not accounts:
        return []
    if not target and any(len({_text(row[i]).casefold() for row in rows[index+1:]
                               if i < len(row) and _text(row[i]) and not _TOTAL.fullmatch(_text(row[i]))}) > 1
                          for i in accounts):
        return []
    time_col = next((i for i in times if headers[i] in _CLOCK), times[0])
    date_col = next((i for i, name in enumerate(headers) if name in _DATES), None)
    modes = [i for i, h in enumerate(headers) if h in {"粒度", "时间粒度", "统计粒度", "统计口径", "数据口径"}]
    percentages = {i for i in metrics if _text(rows[index][i]).endswith("(%)")}
    results = []
    stamps = set()
    for row in rows[index + 1:]:
        if time_col >= len(row) or any(_TOTAL.fullmatch(_text(v).casefold()) for v in row):
            continue
        if any(i < len(row) and _COARSE.search(_text(row[i])) for i in modes):
            continue
        if target and accounts and not any(i < len(row) and _text(row[i]).lstrip("@").casefold() == target
                                           for i in accounts):
            continue
        date = row[date_col] if date_col is not None and date_col < len(row) else None
        try:
            stamp = _timestamp(row[time_col], headers[time_col], date, live_start)
        except (ValueError, OSError, OverflowError):
            continue
        if stamp is None:
            continue
        stamps.add(stamp)
        if not session_start <= stamp <= session_end or (live_start is not None and stamp < live_start):
            continue
        result = {"time": stamp}
        for i, key in metrics.items():
            if i >= len(row) or key in result:
                continue
            if key == "product":
                product = str(row[i]).strip() if row[i] is not None else ""
                if product not in {"", "-", "—", "--"}:
                    result[key] = product
            elif (number := _number(row[i], key, percentage=i in percentages)) is not None:
                result[key] = number
        if result.keys() - {"time", "product"}:
            results.append(result)
    if len(stamps) > 1 and len({t % 3600 for t in stamps}) == 1:
        return []
    return sorted(results, key=lambda r: r["time"])


def _bounded(rows) -> list[list]:
    result, cells = [], 0
    for row in rows:
        cells += len(row)
        if len(result) >= _MAX_ROWS or len(row) > _MAX_COLS or cells > _MAX_CELLS:
            raise ValueError
        result.append(list(row))
    return result


def read_download(path: Path) -> list[list]:
    """读取 CSV 或 XLSX 活动表。拒绝超限文件，忽略公式，错误不带文件路径和原文。"""
    try:
        if path.stat().st_size > _MAX_BYTES:
            raise ValueError
        if path.suffix.lower() == ".csv":
            data = path.read_bytes()
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("gb18030")
            return _bounded(csv.reader(io.StringIO(text, newline=""), strict=True))
        if path.suffix.lower() != ".xlsx":
            raise ValueError
        with ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > 4 * _MAX_BYTES:
                raise ValueError
        book = openpyxl.load_workbook(path, read_only=True, keep_links=False, keep_vba=False)
        try:
            sheet = book.active
            if (sheet.max_row or 0) > _MAX_ROWS or (sheet.max_column or 0) > _MAX_COLS:
                raise ValueError
            return _bounded([None if cell.data_type in {"f", "e"} else cell.value for cell in row]
                            for row in sheet.iter_rows())
        finally:
            book.close()
    except Exception:
        raise ValueError("无法读取后台分时报表，请检查文件格式或大小") from None
