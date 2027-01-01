"""用临时场次走完预筛、批次认领、复盘写回和本地 MCP 协议。"""
import asyncio
import base64
import json
import os
import subprocess
import sys
from contextlib import closing
from unittest.mock import AsyncMock, MagicMock

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from PIL import Image

from boss_dashboard import ai, analytics, codex_bridge, codex_client, credentials, deepseek, review
from boss_dashboard.codex_tools import create_server
from boss_dashboard import exports, review_skill
from boss_dashboard.criteria import COMMERCE_DIMENSIONS, DIMENSIONS
from boss_dashboard.dashboard import Dashboard
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("测试不应访问本机登录状态、钥匙串或外部服务")

    monkeypatch.setattr(credentials, "read", unexpected)
    monkeypatch.setattr(codex_client, "status", unexpected)
    monkeypatch.setattr(codex_client, "run", unexpected)
    monkeypatch.setattr(deepseek.aiohttp, "ClientSession", unexpected)
    monkeypatch.setattr(deepseek, "_pi", AsyncMock(return_value=None))


def transcript(count):
    return [dict(start=i * 2, end=i * 2 + 1, text=f"原话{i}") for i in range(count)]


def frames(folder, count):
    directory = folder / "frames"
    directory.mkdir()
    items = [dict(time=i * 2, file=f"frame-{i}.jpg") for i in range(count)]
    for item in items:
        Image.new("RGB", (4, 4), (item["time"], 20, 50)).save(directory / item["file"])
    return items


def mock_screening(monkeypatch, reply):
    session = MagicMock()
    monkeypatch.setattr(deepseek.aiohttp, "ClientSession", session)
    session.return_value.__aenter__.return_value.post = MagicMock(side_effect=reply)
    return session


def response(content, status=200):
    request = MagicMock()
    reply = request.__aenter__.return_value
    reply.status = status
    reply.json = AsyncMock(return_value={"choices": [{"message": {"content": content}}]})
    return request


def test_screening_sends_only_numbered_quotes_and_retains_each_period(tmp_path, monkeypatch):
    lines = transcript(800)
    for line in lines:
        line.update(text=line["text"] + "甲" * 200, audio={"rms_dbfs": -23})
    metrics = [dict(time=0, orders=0), dict(time=10, orders=47)]
    selected = []

    def select(url, **options):
        assert options["allow_redirects"] is False
        payload = options["json"]
        assert payload["model"] == "deepseek-flash"
        rows = json.loads(payload["messages"][1]["content"])
        assert all(text == lines[i]["text"] for i, text in rows)
        assert not any(k in str(payload) for k in ("orders", "rms_dbfs", ".jpg", "test-key"))
        ref = rows[10][0]
        selected.append(ref)
        return response(json.dumps({"refs": [ref, ref]}))

    session = mock_screening(monkeypatch, select)
    plan = asyncio.run(deepseek.prepare(tmp_path, lines, metrics, frames(tmp_path, 20),
                                        DIMENSIONS, "test-key"))
    assert session.call_args.kwargs["headers"] == {"Authorization": "Bearer test-key"}
    assert len(selected) == 3 and not plan["screening_error"]
    assert "预筛 3 批" in plan["screening"] and "test-key" not in str(plan)
    part, = plan["parts"]
    refs = [row["ref"] for row in part["samples"]]
    assert refs == sorted(set(refs)) and len(refs) <= 35
    assert {0, 4, len(lines) - 1, *selected} <= set(refs)
    assert 0 < len(part["images"]) <= 6


@pytest.mark.parametrize("key, reply, error", [
    ("", None, "未配置 API 密钥"),
    ("bad key", None, "API 密钥格式无效"),
    ("test-key", 401, "密钥无效"),
    ("test-key", 402, "余额不足"),
    ("test-key", 429, "请求受限"),
    ("test-key", asyncio.TimeoutError("server detail"), "请求超时"),
    ("test-key", "server detail", "响应格式无效"),
    ("test-key", '{"refs":[true]}', "返回的片段编号无效"),
    ("test-key", '{"refs":[200]}', "返回的片段编号无效"),
])
def test_screening_falls_back_to_one_local_batch(tmp_path, monkeypatch, key, reply, error):
    if reply is not None:
        def fail(*args, **kwargs):
            if isinstance(reply, Exception):
                raise reply
            if isinstance(reply, int):
                return response("server detail", reply)
            return response(reply)

        mock_screening(monkeypatch, fail)
    lines, images = transcript(100), frames(tmp_path, 100)
    plan = asyncio.run(deepseek.prepare(tmp_path, lines, [], images, DIMENSIONS, key))
    assert plan["screening_error"] == error and "改用本地抽样" in plan["screening"]
    assert "server detail" not in str(plan) and "test-key" not in str(plan)
    part, = plan["parts"]
    assert len(part["samples"]) == 35 and len(part["images"]) == 6
    assert [part["samples"][i]["ref"] for i in (0, -1)] == [0, 99]


@pytest.fixture
def archive(tmp_path, monkeypatch):
    """替代录像解码，走真实的归档、材料生成和 SQLite 队列。"""
    tools = codex_bridge.ReviewTools(tmp_path)
    folder = tmp_path / "场次"
    folder.mkdir()
    (folder / "直播录像.mp4").write_bytes(b"fixture")
    monkeypatch.setattr(review, "duration_of", AsyncMock(return_value=600))
    monkeypatch.setattr(review.vision, "extract_frames", AsyncMock(return_value=frames(folder, 2)))
    with closing(Database(tools.path)) as db:
        anchor = db.add_anchor(Anchor(None, "测试主播", "", auto_transcribe=False))
        sid = db.create_session(anchor, folder, "", {}).id
        analytics.save_json(folder / "导入文字稿.json", {"segments": transcript(180)})
        analytics.save_json(folder / "经营数据.json", [
            dict(time=0, online=10, clicks=0, comments=1),
            dict(time=2, online=23, clicks=9, comments=4),
        ])
        db.configure(full_review=True)
        asyncio.run(review.process(db, sid))
        yield db, tools, sid, folder


def result_for(material, score=80):
    ref = material["samples"][0]["ref"]
    return dict(
        overview=f"第{material['batch']}批",
        findings=[dict(ref=ref, category="话术", observation="介绍商品", suggestion="演示用法")],
        radar=[dict(dimension=d["dimension"], score=score, ref=ref, reason="本批依据", suggestion="")
               for d in material["dimensions"]],
    )


def test_cli_json_utf8_when_parent_uses_legacy_encoding(archive):
    db, tools, sid, _ = archive
    base = [sys.executable, "-m", "boss_dashboard.cli", "--data", str(db.path.parent), "codex"]
    env = dict(os.environ, PYTHONIOENCODING="cp1252", BOSS_DASHBOARD_CODEX_BIN="disabled")
    def invoke(*args, data=None):
        run = subprocess.run([*base, *args], env=env, input=data, capture_output=True, check=True, timeout=30)
        return json.loads(run.stdout.decode("utf-8"))

    assert invoke("list")["sessions"][0]["anchor"] == "测试主播"
    assert invoke("weekly", "--anchor-id", "1")["current"]["sessions"] == 1
    material = invoke("materials", str(sid))
    payload = {k: material[k] for k in ("job_id", "batch")}
    payload["result"] = result_for(material)
    result = invoke("submit", str(sid), data=json.dumps(payload, ensure_ascii=False).encode())
    assert result["next_batch"] == 2
    assert tools.materials(sid)["batch"] == 2


def test_manual_review_without_key_keeps_compact_plan_on_retry(archive, monkeypatch):
    db, tools, sid, _ = archive
    db.configure(codex_enabled=False, deepseek_enabled=True)
    db.request_processing(sid, manual=False)
    asyncio.run(review.process(db, sid))
    assert db.claim_review(0) is None
    assert tools.materials(sid)["total_batches"] == 2

    read = MagicMock(return_value="")
    monkeypatch.setattr(credentials, "read", read)
    db.request_processing(sid, manual=True)
    asyncio.run(review.process(db, sid))
    material = tools.materials(sid)
    assert material["total_batches"] == 1 and len(material["samples"]) == 35
    assert db.claim_review(0) == sid
    db.recover()
    assert db.claim_review(0) == sid
    assert tools.materials(sid, automatic=True) == material
    monkeypatch.setattr(codex_client, "run", AsyncMock(return_value=result_for(material)))
    asyncio.run(codex_bridge.analyze(tools, sid))
    read.assert_called_once_with(tools.root)
    report = tools.report(sid)["report"]
    assert "改用本地抽样" in report["coverage"] and "35/180" in report["coverage"]
    assert any("未配置 API 密钥" in w for w in report["warnings"])
    assert db.session(sid)["manual_review"] == 0


def test_batch_resume_rejects_bad_references_and_stale_results(archive, monkeypatch):
    db, tools, sid, folder = archive
    first = tools.materials(sid)
    job = first["job_id"]
    assert first["total_batches"] == 2
    assert db.claim_review(0) == sid and db.claim_review(0) is None
    with pytest.raises(ValueError, match="未处于待复盘"):
        tools.materials(sid)
    run = AsyncMock(return_value=result_for(first, 70))
    monkeypatch.setattr(codex_client, "run", run)
    asyncio.run(codex_bridge.analyze(tools, sid))
    assert run.await_args.kwargs["material"]["samples"] == first["samples"]
    assert len(run.await_args.kwargs["images"]) == 2
    assert db.claim_review(0) == sid
    db.recover()
    second = tools.materials(sid)
    assert second["job_id"] == job and second["batch"] == 2
    with pytest.raises(ValueError, match="任务已更新"):
        tools.submit(sid, job, 1, result_for(first, 100))
    for group in ("findings", "radar"):
        invalid = result_for(second)
        invalid[group][0]["ref"] = first["samples"][0]["ref"]
        with pytest.raises(ValueError, match="引用"):
            tools.submit(sid, job, 2, invalid)
    assert not (folder / "复盘任务" / job / "结果-2.json").exists()
    assert tools.report(sid)["report"]["source"] == "本地统计"
    assert tools.submit(sid, job, 2, result_for(second, 90))["status"] == "completed"
    report = tools.report(sid)["report"]
    assert report["source"] == "Codex" and report["overview"] == "第1批\n第2批"
    assert [r["score"] for r in report["radar"]] == [None, None, 70, None, 80, 70]
    assert [(f["time"], f["quote"]) for f in report["findings"]] == [
        (m["samples"][0]["time"], m["samples"][0]["quote"]) for m in (first, second)]
    assert "180/180" in report["coverage"] and "2 张关键帧" in report["coverage"]
    db.request_processing(sid, manual=True)
    asyncio.run(review.process(db, sid))
    current = tools.materials(sid)
    assert current["job_id"] != job
    with pytest.raises(ValueError, match="任务已更新"):
        tools.submit(sid, job, 1, result_for(first))
    assert tools.materials(sid) == current


def test_result_validation_and_revoked_image_permission(archive):
    db, tools, sid, folder = archive
    material = tools.materials(sid)
    assert "动作" in material["samples"][0]["evidence"]
    for fields in (dict(dimension=2), dict(score=101), dict(ref=None), dict(time=17)):
        invalid = result_for(material)
        invalid["radar"][0].update(fields)
        with pytest.raises(ValueError):
            tools.submit(sid, material["job_id"], 1, invalid)
    db.configure(images_enabled=False)
    updated = tools.materials(sid)
    assert updated["images"] == [] and all("动作" not in s["evidence"] for s in updated["samples"])
    result = result_for(material)
    result["findings"] += [dict(result["findings"][0], category=c) for c in ("动作", "转化", "互动")]
    job = material["job_id"]
    tools.submit(sid, job, 1, result)
    partial = analytics.read_json(folder / "复盘任务" / job / "结果-1.json", {})
    assert partial["image_count"] == 0
    assert [f["category"] for f in partial["findings"]] == ["话术", "互动"]
    assert "弹幕数" in partial["findings"][1]["evidence"]
    assert [r["score"] for r in partial["radar"]] == [None, None, 80, None, 80, None]


def test_mcp_tools_round_trip(archive, monkeypatch):
    _, tools, sid, folder = archive
    monkeypatch.setattr(codex_client, "status", lambda: {"codex_login": False})

    async def exercise():
        async with create_connected_server_and_client_session(create_server(tools.root)) as client:
            registered = {t.name: t for t in (await client.list_tools()).tools}
            assert set(registered) == {"review_status", "list_sessions", "review_materials",
                                       "submit_review", "read_report", "weekly_report", "training_models",
                                       "compare_training"}
            weekly = await client.call_tool("weekly_report", {"anchor_id": 1})
            assert weekly.structuredContent["current"]["sessions"] == 1
            assert {name for name, t in registered.items() if not t.annotations.readOnlyHint} == {"submit_review"}
            status = await client.call_tool("review_status", {})
            assert status.structuredContent["sessions"] == {"pending_review": 1}
            pending = await client.call_tool("list_sessions", {})
            assert pending.structuredContent["sessions"][0]["session_id"] == sid
            for batch in (1, 2):
                response = await client.call_tool("review_materials", {"session_id": sid})
                assert not response.isError
                material = json.loads(response.content[0].text)
                assert material["batch"] == batch and material["schema"] == ai.REPORT_SCHEMA
                if batch == 1:
                    assert material["images"] == [{"time": 0}, {"time": 2}]
                    assert [part.type for part in response.content] == ["text", "text", "image", "text", "image"]
                    for i, item in enumerate(response.content[2::2]):
                        assert base64.b64decode(item.data) == (folder / "frames" / f"frame-{i}.jpg").read_bytes()
                submitted = await client.call_tool("submit_review", dict(
                    session_id=sid, job_id=material["job_id"], batch=batch, result=result_for(material)))
                assert submitted.structuredContent["status"] == ("pending_review" if batch == 1 else "completed")
            completed = await client.call_tool("read_report", {"session_id": sid})
            assert completed.structuredContent == tools.report(sid)
            assert (await client.call_tool("list_sessions", {})).structuredContent["sessions"] == []

    asyncio.run(exercise())

def test_commerce_skill_select_restore_and_publish(archive):
    db, tools, sid, folder = archive
    dashboard = Dashboard(db, MagicMock())
    custom = [dict(d, name=f"自定{i}") for i, d in enumerate(DIMENSIONS)]
    for axes in [custom, DIMENSIONS, COMMERCE_DIMENSIONS]:
        asyncio.run(dashboard.settings({"dimensions": axes}))
    assert db.settings()["custom_dimensions"] == custom
    db.configure(full_review=False)
    analytics.save_json(folder / "经营数据.json", [
        dict(time=0, online=1, comments=1, spend=0, ad_gmv=0),
        dict(time=2, online=4, comments=2, spend=10, ad_gmv=25, gmv=150),
        *[dict(time=2, product=f"杯子<{i}>", gmv=10*i, views=10, clicks=1) for i in range(5)],
    ])
    db.request_processing(sid, manual=True)
    asyncio.run(review.process(db, sid))
    material = tools.materials(sid)
    assert material["instructions"] == review_skill.INSTRUCTIONS and "不得建议虚构库存" in material["instructions"]
    assert "minutes" not in material["commerce"] and len(material["commerce"]["products"]) == 3
    assert material["commerce"]["funnel"]["gmv"] == 150
    assert "投流" in material["samples"][0]["evidence"]
    assert [s["line"] for s in material["samples"][:2]] == [0, 1]
    answer = result_for(material)
    answer["findings"][0].update(kind="高光")
    answer["radar"][0]["score"] = 95
    tools.submit(sid, material["job_id"], 1, answer)
    report = tools.report(sid)["report"]
    assert report["skill"] == dict(name="老板看台复盘", profile="电商六维", rated=6, score=82.5)
    assert "commerce" not in report["statistics"]
    assert report["commerce"]["minutes"][0]["quote"] == "原话0"
    assert len(report["commerce"]["products"]) == 5
    assert tools.weekly(1)["current"]["ad_roi"] == 2.5
    with pytest.raises(ValueError, match="主播"):
        tools.weekly(999)
    detail = {"session": {"id": sid}, "report": report}
    for fmt in ("html", "md"):
        body = exports.render(fmt, detail)[0].decode()
        for phrase in ("电商六维", "82.5 分", "高光", "投流支付 ROI", "2.50", "杯子&lt;4&gt;"):
            assert phrase in body
    assert exports.render("docx", detail)[0].startswith(b"PK")


def test_missing_opener_and_missing_adjacent_refs_do_not_get_scores(tmp_path):
    plan = ai.prepare(tmp_path, [dict(start=180, end=182, text="点击左下角")],
                      [], [], COMMERCE_DIMENSIONS, False)
    material = dict(plan["parts"][0], dimensions=plan["dimensions"], batch=1)
    result = ai.interpret(material, result_for(material))
    assert result["findings"][0]["kind"] == "观察"
    assert [axis["score"] for axis in result["radar"]] == [None, None, 80, 80, 80, None]
    assert review_skill.scorecard(result["radar"])["score"] is None
    material["samples"][0]["quote"] = ""
    material["samples"][0]["evidence"] = {"流量": "在线 12 → 30"}
    assert review_skill.scorecard(ai.interpret(material, result_for(material))["radar"])["rated"] == 0
