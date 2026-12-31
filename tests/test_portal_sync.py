"""用独立数据库、合成分段和合成报表测试下播至复盘链路。"""
import asyncio
import json
from contextlib import asynccontextmanager, closing
from unittest.mock import AsyncMock

import pytest
from aiohttp.test_utils import TestClient, TestServer

from boss_dashboard import analytics, portal_browser as browser, review
from boss_dashboard.dashboard import Dashboard
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor, utc_now
from boss_dashboard.server import application
from boss_dashboard.service import MonitoringService

T0 = 1_800_000_000


@pytest.fixture
def example(tmp_path, monkeypatch):
    with closing(Database(tmp_path / "boss-dashboard.sqlite3")) as db:
        aid = db.add_anchor(Anchor(None, "晴天", "https://live.douyin.com/1234", auto_monitor=False,
                                   auto_transcribe=False))
        service = MonitoringService(db, tmp_path)
        f = tmp_path / "场次"
        f.mkdir()
        for name in ("a.ts", "b.ts", "直播录像.mp4"):
            (f / name).write_bytes(b"local")
        analytics.save_json(f / "录制分段.json", [{"start": T0, "file": "a.ts"},
                                                   {"start": T0+180, "file": "b.ts"}])
        analytics.save_json(f / "导入文字稿.json", {"segments": [
            {"start": 0, "end": 1, "text": "小桌面先量宽度"},
            {"start": 120, "end": 123, "text": "量好后再选择"}]})
        async def duration(path):
            return 120 if path.suffix == ".ts" else 240
        monkeypatch.setattr(review, "duration_of", duration)
        monkeypatch.setattr(review.vision, "extract_frames", AsyncMock(return_value=[]))
        db.configure(codex_enabled=False, deepseek_enabled=False)
        sid = db.create_session(aid, f, "", {}).id
        for source, hosts in browser.HOSTS.items():
            db.connection.execute("INSERT INTO portals VALUES (?,?,?,?,1,'ready','',?)",
                                  (aid, source, "https://" + hosts[0] + "/report", "", utc_now()))
        db.connection.commit()
        yield db, service, aid, sid, f


def test_both_sources_aligned_and_unchanged_repeat_does_not_resubmit(example, monkeypatch):
    db, service, aid, sid, f = example
    portals = service.portals
    async def fetch(path, source, url, account, start, end):
        assert (start, end) == (T0, T0+300)
        if source == "douyin":
            return [dict(time=T0+t, online=30+i, entered=8, gmv=50, product="桌板")
                    for i, t in enumerate([0, 60, 120, 135, 180, 240])]
        return [dict(time=T0+t, spend=5, ad_gmv=10) for t in [0, 60, 120, 180, 240]]

    monkeypatch.setattr(browser, "fetch", fetch)
    portals.recover()
    db.recover()
    assert db.pending(T0) is None
    async def exercise():
        await portals.sync(portals._next())
        assert db.pending(T0) is None
        await portals.sync(portals._next())
        assert db.pending(T0) == sid
        db.update_session(sid, status="processing")
        await review.process(db, sid)
        detail = await Dashboard(db, service).detail(sid)
        assert {s["rows"] for s in detail["sync"]} == {4}
        assert detail["session"]["recorded"]
        report = detail["report"]["commerce"]
        assert report["funnel"]["gmv"] == 200 and report["funnel"]["ad_roi"] == 2
        assert report["products"][0]["gmv"] == 200
        assert [r["time"] for r in report["minutes"]] == [0, 60, 120, 180]
        assert report["minutes"][2]["quote"] == "量好后再选择"
        assert report["minutes"][2]["online"] == 34
        material = service.reviews.materials(sid)
        assert material["commerce"]["funnel"]["entered"] == 32
        evidence = material["samples"][0]["evidence"]
        assert "同期 5元（缺完整对照）" in evidence["投流"]
        assert "转化" not in evidence and "流量" not in evidence
        assert "前后各60秒" in material["samples"][1]["evidence"]["投流"]
        portals.schedule(sid, manual=True)
        with pytest.raises(ValueError, match="正在同步"):
            service.reviews.materials(sid)
        while job := portals._next():
            await portals.sync(job)
        assert db.session(sid)["status"] == "pending_review"
        assert service.reviews.materials(sid)["job_id"] == material["job_id"]
    asyncio.run(exercise())
    analytics.save_json(f / "经营数据.json", [dict(time=0, entered=4, spend=1)])
    summary = analytics.summarize(analytics.metrics_for(f), 240)
    assert summary["entered"] == 4 and summary["gmv"] == 200
    assert summary["spend"] == 1 and summary["ad_roi"] is None


def test_delayed_report_resumes_and_refreshes_only_changed_rows(example, monkeypatch):
    db, service, aid, sid, folder = example
    portals = service.portals
    portals.disable(aid, "qianchuan")
    db.finish_session(sid, "queued")
    portals.schedule(sid)
    mock = AsyncMock(side_effect=[browser.ReportPending("暂未生成"), [dict(time=T0, entered=3)]])
    monkeypatch.setattr(browser, "fetch", mock)
    async def exercise():
        await portals.sync(portals._next())
        assert portals.statuses()[sid][0]["state"] == "retry"
        assert portals._next() is None and db.pending(T0) == sid
        await review.process(db, sid)
        db.configure(codex_enabled=True)
        assert db.claim_review(T0) is None
        with db.connection:
            db.connection.execute("UPDATE portal_sync SET due=0")
        await portals.sync(portals._next())
        assert db.session(sid)["status"] == "queued"
        await review.process(db, sid)
        assert db.claim_review(T0) == sid and portals._next() is None
        assert analytics.metrics_for(folder) == [dict(time=0, entered=3)]
    asyncio.run(exercise())


def test_login_rebind_and_api_without_exposing_browser_data(example, monkeypatch):
    db, service, aid, sid, folder = example
    board = Dashboard(db, service)
    monkeypatch.setattr(board.health, "read", AsyncMock(return_value={}))
    portals = service.portals
    portals.disable(aid, "qianchuan")
    db.finish_session(sid, "completed")
    portals.schedule(sid)
    monkeypatch.setattr(browser, "fetch", AsyncMock(side_effect=browser.LoginRequired("请重新登录")))
    class FakePage:
        url = "https://anchor.douyin.com/reports?aavid=23&code=sensitive"
        async def goto(self, *args, **kwargs):
            pass
        async def evaluate(self, script):
            return True
        def is_closed(self):
            return False
        def locator(self, css):
            return self
        async def inner_text(self, **kwargs):
            return "直播复盘 直播记录"
    class Profile:
        pages = [FakePage()]
        def on(self, *args):
            pass
    @asynccontextmanager
    async def fake(*args, **kwargs):
        yield Profile()
    monkeypatch.setattr(browser, "profile", fake)
    async def exercise():
        await portals.sync(portals._next())
        assert portals.statuses(sid)[sid][0]["state"] == "login_required"
        async with TestClient(TestServer(application(board))) as client:
            endpoint = f"/api/anchors/{aid}/portals/douyin"
            assert (await client.post(endpoint, json={"action": "open"})).status == 403
            headers = {"X-Boss": "1"}
            assert (await client.post(endpoint, headers=headers, json={"action":"open"})).status == 200
            await asyncio.sleep(0)
            state = await (await client.get("/api/state")).json()
            assert state["anchors"][0]["portals"][0]["state"] == "binding"
            assert state["sessions"][0]["sync"][0]["state"] == "login_required"
            assert "sensitive" not in json.dumps(state)
            reply = await client.post(endpoint, headers=headers, json={"action":"bind","match":"晴天"})
            assert await reply.json() == {"ok": True}
            assert portals._config((aid, "douyin"))["url"] == "https://anchor.douyin.com/reports?aavid=23"
            assert portals._next()["account"] == "晴天"
            await client.post(endpoint, headers=headers, json={"action":"disable"})
            assert portals._next() is None
            assert portals.statuses()[sid][0]["state"] == "disabled"
            assert (await client.post(f"/api/sessions/{sid}/sync", json={}, headers=headers)).status == 400
    asyncio.run(exercise())


def test_unsupported_footage_and_mixed_accounts(example):
    db, service, aid, sid, folder = example
    imported = db.create_session(aid, folder.parent / "历史导入", "", {}).id
    with pytest.raises(ValueError, match="导入录像"):
        service.portals.schedule(imported, manual=True)
    from boss_dashboard.portal_table import parse_table
    rows = [["时间戳", "主播", "进场"], [T0, "甲", 12], [T0, "乙", 30]]
    assert parse_table(rows, "douyin", T0, T0+90) == []
    for url in ("https://anchor.douyin.com.invalid/report", "https://anchor.douyin.com/login",
                "https://anchor.douyin.com/live?room_id=31", "https://anchor.douyin.com/#/live?date=2025"):
        with pytest.raises(ValueError):
            browser.stable_url(url, "douyin")
