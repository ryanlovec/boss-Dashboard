"""分时表、场次归档和经营周报均使用本地临时数据。"""
from contextlib import closing
from datetime import datetime, timedelta, timezone

import openpyxl
import pytest

from boss_dashboard import analytics, commerce
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor


def test_csv_keeps_product_names_and_prevents_room_double_count(tmp_path):
    path = tmp_path / "经营.csv"
    path.write_text(
        "时间,商品名称,在线,进场,离场人数,商品曝光,商品点击,订单数,支付金额,投流消耗,投流支付金额\n"
        '0," 甲,乙 ",20,3,1,100,10,1,20,1,4\n'
        "0,丙,20,3,1,50,15,2,70,3,12\n"
        "0,,20,3,1,150,25,3,90,4,16\n"
        '00:01:00,"甲,乙",50,8,5,300,10,1,20,2,0\n'
        "00:01:00,丙,50,8,5,50,5,0,0,0,0\n"
        "180,超时,900,,,,,100,9000,90,900\n", encoding="utf-8-sig")
    rows = analytics.read_table(path)
    analytics.save_json(tmp_path / "经营数据.json", rows)
    analytics.save_json(tmp_path / "互动数据.json", [
        dict(time=0, online=99, comments=3, entered=100), dict(time=15, online=22)])
    points = analytics.metrics_for(tmp_path)
    assert [r["time"] for r in points] == [0, 60, 180]
    assert points[0]["comments"] == 3
    assert all("product" not in row for row in points)
    summary = analytics.summarize(points[:2], 120)
    assert (summary["avg_online"], summary["peak_online"]) == (35, 50)
    assert (summary["entered"], summary["left"], summary["net_entered"]) == (11, 6, 5)
    assert (summary["orders"], summary["gmv"], summary["spend"], summary["ad_gmv"]) == (4, 110, 6, 16)
    assert summary["ad_roi"] == pytest.approx(16 / 6)
    report = commerce.statements(points, [], 120, product_rows=rows)
    assert report["funnel"]["click_rate"] == pytest.approx(40 / 500)
    assert report["funnel"]["gmv"] == 110
    assert [r["product"] for r in report["products"]] == ["丙", "甲,乙"]
    assert report["products"][1]["click_rate"] == pytest.approx(20 / 400)
    assert [r["orders"] for r in report["minutes"]] == [3, 1]


def test_xlsx_aliases_and_legacy_table(tmp_path):
    path = tmp_path / "千川.xlsx"
    book = openpyxl.Workbook()
    book.active.append(["秒", "商品", "千川消耗", "千川支付金额", "成交金额"])
    book.active.append([2, "001", 4.5, "1,000.50", None])
    book.active.append([3, "无数值"])
    book.save(path)
    assert analytics.read_table(path) == [dict(time=2, product="001", spend=4.5, ad_gmv=1000.50)]
    path = tmp_path / "旧表.csv"
    path.write_text("time,retention,online,orders,gmv\n0,10%,0,1,7\n", encoding="utf8")
    rows = analytics.read_table(path)
    assert rows == [dict(time=0, retention=.1, online=0, orders=1, gmv=7)]
    report = commerce.statements(rows, [], 1)
    assert report["products"] == []
    assert report["funnel"]["ad_roi"] is None
    assert report["funnel"]["matched_points"] == 0
    assert report["minutes"][0]["online"] == 0


@pytest.mark.parametrize("header,values", [
    ("time,product", "0,商品"),
    ("time,spend", "1,-100"),
    ("time,ad_gmv", "1,NaN"),
])
def test_invalid_import(tmp_path, header, values):
    path = tmp_path / "数据.csv"
    path.write_text(f"{header}\n{values}\n", encoding="utf8")
    with pytest.raises(ValueError):
        analytics.read_table(path)


def test_missing_inputs_cannot_be_paired_across_products_or_times():
    rows = [
        dict(time=0, product="甲", views=100, spend=100),
        dict(time=0, product="乙", clicks=50, ad_gmv=100),
        dict(time=1, product="甲", clicks=1, ad_gmv=999),
        dict(time=2, product="甲", views=10, clicks=0, spend=0, ad_gmv=500),
        dict(time=2, product="丙", views=20, clicks=3, spend=2, ad_gmv=0),
        dict(time=3, gmv=700, spend=10),
        dict(time=3, product="丙", ad_gmv=20),
    ]
    report = commerce.statements(rows, [], 60)
    funnel = report["funnel"]
    assert (funnel["spend"], funnel["ad_gmv"]) == (112, 1619)
    assert (funnel["matched_spend"], funnel["matched_ad_gmv"], funnel["matched_points"]) == (2, 0, 1)
    assert funnel["ad_roi"] == 0
    assert funnel["click_rate"] == pytest.approx(3 / 30)
    assert report["products"][0]["click_rate"] == 0
    assert report["products"][1]["click_rate"] is None
    assert analytics.summarize(rows, 60)["ad_roi"] == 0
    assert analytics.summarize(rows[:4], 60)["ad_roi"] is None


def test_sparse_minutes_pair_flows_and_limit_transcript():
    rows = [
        dict(time=0, online=11, entered=2, left=4, gmv=0),
        dict(time=15, online=4, entered=100),
        dict(time=59.99, left=20),
        dict(time=120, entered=7, orders=1),
        dict(time=130, gmv=90),
    ]
    segments = [
        dict(start=30, text="同分钟靠后"), dict(start=1, text=" "),
        dict(start=2.1, text="原话" * 100), dict(start=60, text="无数据时段"),
        dict(start=121, text="超出录像"),
    ]
    report = commerce.statements(rows, segments, 120)
    first, last = report["minutes"]
    assert (first["time"], first["online"], first["entered"], first["left"]) == (0, 4, 102, 24)
    assert first["net_entered"] == report["funnel"]["net_entered"] == -2
    assert first["quote_time"] == 2.1 and first["quote"] == "原话" * 40
    assert first["gmv"] == 0 and first["orders"] is None
    assert (last["time"], last["orders"]) == (120, 1)
    assert all(last[k] is None for k in ("net_entered", "online", "left", "quote_time", "gmv"))
    assert not last["quote"]
    assert commerce.statements([], segments, 120)["minutes"] == []


def test_weekly_weights_only_matched_payments_and_honors_boundaries(tmp_path, monkeypatch):
    now = datetime(2026, 6, 20, 15, tzinfo=timezone(timedelta(hours=8)))
    first = analytics.summarize([dict(time=0, spend=10, ad_gmv=100, orders=1, gmv=500),
                                 dict(time=1, spend=500), dict(time=2, ad_gmv=900)], 60)
    other = analytics.summarize([dict(time=0, spend=90, ad_gmv=90, orders=2, gmv=600)], 60)
    old = dict(orders=2, gmv=200, spend=10, ad_gmv=100)
    with closing(Database(tmp_path / "看台.sqlite3")) as db:
        aid = db.add_anchor(Anchor(None, "主播", ""))
        for days, summary in [(0, first), (7, other), (1, old), (3, None), (8, first), (14, old),
                              (15, other), (-1, first)]:
            start = (now - timedelta(days=days)).astimezone(timezone.utc)
            monkeypatch.setattr("boss_dashboard.db.utc_now", start.isoformat)
            sid = db.create_session(aid, tmp_path, "", {}).id
            db.update_session(sid, summary=summary)
        weekly = commerce.weekly(db.recent_sessions(-1), now)
    assert weekly["current"] == dict(sessions=3, matched_sessions=2, matched_spend=100,
                                     matched_ad_gmv=190, ad_roi=1.9, orders=5, gmv=1300)
    assert weekly["previous"] == dict(sessions=2, matched_sessions=1, matched_spend=10,
                                      matched_ad_gmv=100, ad_roi=10, orders=3, gmv=700)
    empty = commerce.weekly([])["current"]
    assert empty["sessions"] == empty["matched_sessions"] == 0
    assert empty["orders"] is None and empty["ad_roi"] is None
