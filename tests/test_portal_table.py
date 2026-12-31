"""以本地样表覆盖登录后可见数据的口径，不访问账号或网络。"""
from datetime import date, datetime, time, timedelta, timezone
from zipfile import ZipFile

import openpyxl
import pytest

from boss_dashboard import analytics, portal_table
from boss_dashboard.portal_table import parse_table, read_download


START = datetime(2026, 5, 1, 23, 59, tzinfo=timezone(timedelta(hours=8))).timestamp()
END = START + 5 * 60


def test_live_metrics_keep_products_and_ignore_unrelated_text():
    rows = [
        ["某场直播"],
        ["分钟", "时间", "在线人数", "净进出", "进入", "离开", "话术", "商品名称", "商品点击人数",
         "支付订单数", "支付金额（元）", "留存率", "投流消耗", "投流支付金额"],
        [1, "00:00", 51, 2, 6, 4, "主播原话", "甲", 5, 1, "￥1,220.50", "25%", 1, 3],
        [1, "00:00", 51, 2, 6, 4, "其他内容", "乙", 2, 0, 0, 0, 2, 6],
        [0, "23:59", 49, 1, 2, 1],
        [2, "00:01", None, 3, "-", "—", "文本", "仅商品名"],
        [6, "00:05", 99, 0, 100, 100],
    ]
    result = parse_table(rows, "douyin", START, END, live_start=START)
    assert result == [
        dict(time=START, online=49, entered=2, left=1),
        dict(time=START + 60, online=51, entered=6, left=4, product="甲", clicks=5,
             orders=1, gmv=1220.50, retention=.25),
        dict(time=START + 60, online=51, entered=6, left=4, product="乙", clicks=2,
             orders=0, gmv=0, retention=0),
    ]
    assert analytics.room_points(result)[1]["clicks"] == 7


def test_without_live_start_require_calendar_and_account_when_requested():
    rows = [
        ["时间", "抖音号", "进入直播间人数", "商品名"],
        ["23:59", "ABC", 1],
        ["2026-05-01 23:58:59", "ABC", 2],
        ["2026-05-01 23:59:00", "@abc", 3],
        ["2026-05-02 00:01:00", "ABC1", 4, "ABC"],
        ["2026年5月2日 00:01", "ABC", 5],
        ["2026/05/02 00:04:01", "ABC", 6],
    ]
    assert parse_table(rows, "douyin", START, END, match="ABC") == [
        dict(time=START, entered=3), dict(time=START + 120, entered=5)]
    missing = [["时间", "在线"], ["2026-05-01 23:59", 1]]
    assert parse_table(missing, "douyin", START, END, match="ABC") == []
    assert parse_table(missing, "douyin", START, END) == [dict(time=START, online=1)]


@pytest.mark.parametrize("column, value, offset", [
    ("分钟", 0, 0), ("分钟", 2, 120), ("第几分钟", 2, 60), ("时间", "第1分钟", 0),
    ("时间(秒)", 90, 90), ("时间", "00:00:15", 75), ("时间", time(0, 2), 180),
])
def test_relative_input_needs_live_start(column, value, offset):
    rows = [[column, "消耗(元)", "支付金额"], [value, "¥ 1.25", 0]]
    assert parse_table(rows, "qianchuan", START, END) == []
    assert parse_table(rows, "qianchuan", START, END, live_start=START) == [
        dict(time=START + offset, spend=1.25, ad_gmv=0)]


def test_recording_begins_after_live_start():
    rows = [["分钟", "商品曝光"], [0, 10], [1, 0], [2, 5]]
    assert parse_table(rows, "douyin", START, END, live_start=START - 60) == [
        dict(time=START, views=0), dict(time=START + 60, views=5)]


def test_mixed_units_and_granularity():
    rows = [["时间戳", "统计粒度", "留存率（%）", "支付金额(%)", "商品曝光(人)"],
            [int(START * 1000), "分钟", 50, 200, 0], [int(START), "小时", 81, 300, 100]]
    assert parse_table(rows, "douyin", START, END) == [
        dict(time=START, retention=.5, views=0)]


def test_payment_requires_explicit_definition_and_distinguishes_zero():
    rows = [
        ["时间", "广告消耗（元）", "商品", "总成交金额", "成交金额", "综合ROI", "结算金额",
         "净结算金额", "累计支付金额", "支付ROI", "gmv", "支付GMV（元）", "在线人数"],
        ["23:59", 0, "甲", 10, 11, 12, 13, 14, 15, 16, 17, "—", 18],
        ["00:00", 1, "乙", 20, 21, 22, 23, 24, 25, 26, 27, 0, 28],
        ["00:01", "-2", "丙", 30, 31, 32, 33, 34, 35, 36, 37, "NaN", 38],
        ["00:02", "inf", "丁", 40, 41, 42, 43, 44, 45, 46, 47, "2.5%", 48],
        ["00:03", 10, "合计", 50, 51, 52, 53, 54, 55, 56, 57, 100, 58],
    ]
    assert parse_table(rows, "qianchuan", START, END, live_start=START) == [
        dict(time=START, spend=0), dict(time=START + 60, spend=1, ad_gmv=0)]


@pytest.mark.parametrize("rows", [
    [], [["时间", "商品"], ["23:59", "甲"]], [["时间", "订单数"], ["合计", 10]],
    [["时间", "累计支付金额"], ["23:59", 10]], [["成交金额"], [10]],
    [["汇总表"], ["时间", "在线人数"], ["23:59", 10]],
    [["小时", "在线人数"], ["23:00", 10]], [["时间", "进场人数"], ["00:00-01:00", 10]],
    [["时间", "在线人数"], ["23:00", 10], ["00:00", 100]],
    [["时间", "在线人数"], ["2026-05-02", 10], ["25:00", 30], ["24时", 10]],
    [["时间", "留存率"], ["23:59", "101%"], ["00:00", "-5%"]],
])
def test_unusable_rows(rows):
    assert parse_table(rows, "douyin", START, END, live_start=START) == []


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-8", "gb18030"])
def test_csv_encodings_and_numbers(tmp_path, encoding):
    path = tmp_path / "后台.CSV"
    path.write_text('日期,时间,千川消耗,千川支付金额\n2026-5-2,0:00,2,"1,200.5"\n', encoding=encoding)
    assert parse_table(read_download(path), "qianchuan", START, END) == [
        dict(time=START + 60, spend=2, ad_gmv=1200.5)]


def test_xlsx_dates_and_formula_skipped(tmp_path):
    path = tmp_path / "分时.xlsx"
    book = openpyxl.Workbook()
    book.active.append(["日期", "时间", "投流消耗", "投流支付金额"])
    book.active.append([date(2026, 5, 2), time(0, 0), 2, "=1+1"])
    book.active.append([None, datetime(2026, 5, 2, 0, 1), 3, 10])
    book.save(path)
    rows = read_download(path)
    assert rows[1][-1] is None
    assert parse_table(rows, "qianchuan", START, END) == [
        dict(time=START + 60, spend=2), dict(time=START + 120, spend=3, ad_gmv=10)]


def test_limits_and_error_redaction(tmp_path, monkeypatch):
    monkeypatch.setattr(portal_table, "_MAX_ROWS", 1)
    monkeypatch.setattr(portal_table, "_MAX_BYTES", 1024)
    path = tmp_path / "敏感帐号.csv"
    path.write_bytes(b"a,b\n1,2\n")
    large = tmp_path / "敏感帐号.xlsx"
    with ZipFile(large, "w", compression=8) as archive:
        archive.writestr("sheet1.xml", b"x" * 5000)
    oversized = tmp_path / "敏感帐号2.csv"
    oversized.write_bytes(b"a" * 1025)
    for file in (path, large, oversized, tmp_path / "敏感帐号.xlsm", tmp_path / "敏感帐号3.csv"):
        with pytest.raises(ValueError) as exc:
            read_download(file)
        assert "敏感帐号" not in str(exc.value)
