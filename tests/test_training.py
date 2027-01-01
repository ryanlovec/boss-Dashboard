"""真实 SQLite 和本地 HTTP，上下三场使用可复算的合成字幕与信号。"""
import asyncio
from contextlib import closing
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from boss_dashboard.analytics import save_json
from boss_dashboard.codex_tools import create_server
from boss_dashboard.codex_bridge import ReviewTools
from boss_dashboard.dashboard import Dashboard
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor
from boss_dashboard.server import application
from boss_dashboard.training import Training


def line(start, text, rate=180, level=-26, pause=.2):
    return dict(start=start, end=start+4, text=text,
                audio=dict(chars_per_minute=rate, rms_dbfs=level, pause_before=pause))


def motion(at, labels, people=1):
    return [dict(time=t, end=t+1, people=people, labels=labels) for t in range(at, at+4)]


@pytest.fixture
def lab(tmp_path):
    with closing(Database(tmp_path / "boss-dashboard.sqlite3")) as db:
        def record(name, segments, samples=()):
            folder = tmp_path / name
            folder.mkdir()
            aid = db.add_anchor(Anchor(None, name, ""))
            sid = db.create_session(aid, folder, "", {}).id
            db.update_session(sid, status="completed", summary={"duration": 240})
            save_json(folder / "时间轴.json", segments)
            save_json(folder / "动作时间轴.json", {"samples": samples})
            return sid

        record("标杆", [line(15, "欢迎刚进来的朋友。"), line(61, "看我实测防水。现在拿纸巾擦干！"),
                      line(78, "支持七天退货。"), line(105, "点购物车下单。")], motion(61, ["抬手"]))
        record("新人", [line(20, "点小黄车直接拍。"), line(64, "看我实测防水。现在拿纸巾擦干！", 320, -36, 2),
                      line(130, "本店售后无忧。")], motion(64, []))
        record("复训", [line(80, "本店售后无忧。")])
        save_json(tmp_path / "标杆" / "经营数据.json", [
            dict(time=60*i, orders=orders, retention=r) for i, (orders, r) in enumerate(
                [(0, .5), (8, .6), (4, .25), (2, .8)])])
        yield db, Training(db)


def call(engine, action="open", **kwargs):
    return asyncio.run(engine.run(action, kwargs))


def train(engine):
    rows = call(engine, session_id=1)["rows"]
    # 故意倒序添加，存储后按标杆时间排序。
    for i, (purpose, selected) in enumerate([
        ("成交引导", rows[4:]), ("商品演示", rows[1:3]), ("信任答疑", [rows[3]]), ("开场引流", [rows[0]])
    ]):
        call(engine, "save", model_id=int(i > 0), revision=i, name="防水展示", session_id=1, lines=selected,
             goal="查看差别", metric="orders", purpose=purpose, gesture="举到胸前", expression="停一拍",
             observation="只看后台实际数据")
    return call(engine, model_id=1)


def test_selection_reuses_complete_windows_and_preserves_zero(lab):
    _, engine = lab
    rows = call(engine, session_id=1)["rows"]
    sample = call(engine, "preview", session_id=1, lines=[rows[2], rows[1], rows[1]])
    assert sample["quote"] == "看我实测防水。 现在拿纸巾擦干！"
    assert sample["suggestion"]["purpose"] == "商品演示"
    assert sample["audio"]["rate"] == 180
    assert "共用" in sample["caution"] and "分时" in sample["caution"]
    orders = sample["results"]["orders"]
    assert orders["during"]["value"] == 8
    assert orders["pair"]["before"] == 0 and orders["pair"]["delta"] == 4
    assert "-25 个百分点" in sample["results"]["retention"]["text"]
    assert "gmv" not in sample["results"]
    sample = call(engine, "preview", session_id=1, lines=[rows[0], rows[3]])
    assert "中间时段" in sample["caution"] and sample["results"]["orders"]["pair"] is None
    assert sample["results"]["orders"]["during"]["value"] == 8


def test_reordered_missing_action_and_expression(lab):
    _, engine = lab
    model = train(engine)["model"]
    assert [node["id"] for node in model["nodes"]] == [4, 2, 3, 1]
    report = call(engine, model_id=1, session_id=2, compare=True)["report"]
    opening, demo, answer, buy = report["items"]
    assert opening["status"] == "missing" and "之前" in opening["issues"][0]["advice"]
    assert buy["status"] == "matched" and buy["match"]["time"] == 20
    assert "提前" in buy["issues"][0]["evidence"] and "滞后" in demo["issues"][0]["evidence"]
    assert "待验证" in buy["match"]["result"]["text"]
    assert answer["status"] == "check" and answer["match"]["time"] == 130
    assert report["counts"] == dict(total=4, covered=2, missing=1, check=1, order=2, movement=1, expression=1)
    assert {"movement", "expression"} <= set(demo["kinds"])
    assert any("举到胸前" in p["advice"] for p in demo["issues"])
    assert any("偏快" in p["evidence"] and "停一拍" in p["advice"] for p in demo["issues"])


def test_manual_positive_example_teaches_another_session_and_revoke(lab):
    db, engine = lab
    train(engine)
    current = call(engine, model_id=1, session_id=2, compare=True)
    lines = current["rows"][-1:]
    params = dict(model_id=1, session_id=2, node_id=3)
    call(engine, "correct", mode="learn", revision=4, lines=lines, **params)
    with closing(Database(db.path)) as reopened:
        report = call(Training(reopened), model_id=1, session_id=3, compare=True)
        assert report["model"]["nodes"][2]["examples"] == 2
        learned = report["report"]["items"][2]
        assert learned["basis"] == "命中已确认说法" and learned["status"] == "matched"
        assert learned["match"]["visible"] is False and "movement" not in learned["kinds"]
    with pytest.raises(ValueError, match="已将"):
        call(engine, "correct", mode="learn", revision=5, lines=lines, **{**params, "node_id": 1})
    call(engine, "correct", mode="missing", revision=5, **params)
    assert call(engine, model_id=1, session_id=2, compare=True)["report"]["items"][2]["status"] == "missing"
    assert call(engine, model_id=1, session_id=3, compare=True)["report"]["items"][2]["status"] == "check"
    call(engine, "correct", mode="clear", revision=6, **params)
    assert not call(engine, model_id=1, session_id=2, compare=True)["report"]["items"][2]["corrected"]


def test_stale_inputs_rejected_before_writing(lab, tmp_path):
    db, engine = lab
    workspace = train(engine)
    data = dict(model_id=1, session_id=1, revision=4, name="改名", purpose="澄清顾虑", goal="答疑",
                metric="gmv", lines=[workspace["rows"][3]])
    for args, pattern in [({}, "已经用于"), ({"revision": 1}, "已更新"), ({"lines": []}, "勾选"),
                          ({"session_id": 2}, "标杆录屏"), ({"lines": [{"id": -1}]}, "原话"),
                          ({"metric": "bad"}, "有效"), ({"goal": " ", "node_id": 3}, "目标")]:
        with pytest.raises(ValueError, match=pattern):
            call(engine, "save", **{**data, **args})
    call(engine, "save", node_id=3, **data)
    assert engine.catalog()["models"][0]["name"] == "改名"
    with pytest.raises(ValueError, match="另一场"):
        call(engine, model_id=1, session_id=1, compare=True)
    save_json(tmp_path / "标杆" / "时间轴.json", [line(78, "另一句话")])
    assert call(engine, model_id=1)["model"]["nodes"][2]["stale"]
    with pytest.raises(ValueError, match="原话"):
        call(engine, "save", node_id=3, **{**data, "revision": 5})
    with pytest.raises(ValueError):
        call(engine, "remove", model_id=1, revision=5)
    assert call(engine, "remove", model_id=1, revision=5, node_id=1)["model_id"] == 1
    assert call(engine, "remove", model_id=1, revision=6, whole=True)["model_id"] == 0
    assert not engine.catalog()["models"] and db.session(1)["status"] == "completed"


def test_partial_multisentence_and_uncertain_signals(lab, tmp_path):
    db, engine = lab
    train(engine)
    save_json(tmp_path / "新人" / "时间轴.json", [dict(start=64, end=68, text="看我实测防水。")])
    save_json(tmp_path / "新人" / "动作时间轴.json", {"samples": motion(64, ["低头候选"], 2)})
    result = call(engine, model_id=1, session_id=2, compare=True)["report"]
    demo = result["items"][1]
    assert demo["status"] == "partial" and demo["practice"] == "现在拿纸巾擦干！"
    assert demo["kinds"] == ["missing"] and "多人" in demo["match"]["movement"]
    assert len([r for r in result["items"] if r["match"]]) == 1
    db.update_session(2, status="processing")
    assert call(engine, model_id=1, session_id=2, compare=True)["pending"]
    with pytest.raises(ValueError, match="归档"):
        call(engine, "correct", node_id=1, mode="missing", model_id=1, session_id=2, revision=4)


@pytest.mark.parametrize("quote,reason", [("不支持七天退货。", "否定"), ("支持三天退货。", "期限")])
def test_changed_terms_need_confirmation(lab, tmp_path, quote, reason):
    _, engine = lab
    train(engine)
    save_json(tmp_path / "新人" / "时间轴.json", [line(64, quote)])
    result = call(engine, model_id=1, session_id=2, compare=True)["report"]
    answer = result["items"][2]
    assert answer["status"] == "check" and reason in answer["basis"]
    assert result["evaluated"] == {"movement": 0, "expression": 0}


def test_inverted_sentences_within_a_node(lab, tmp_path):
    _, engine = lab
    train(engine)
    save_json(tmp_path / "新人" / "时间轴.json", [line(64, "现在拿纸巾擦干！看我实测防水。")])
    result = call(engine, model_id=1, session_id=2, compare=True)["report"]
    assert result["counts"]["order"] == 1
    assert result["items"][1]["issues"][0]["title"] == "段内错序"
    assert result["evaluated"] == {"movement": 1, "expression": 1}


def test_codex_can_read_compact_comparison_and_one_node(lab, tmp_path):
    from mcp.shared.memory import create_connected_server_and_client_session

    db, engine = lab
    train(engine)
    tools = ReviewTools(tmp_path)
    assert tools.training_models()["models"][0]["id"] == 1
    assert tools.compare_training(1, 2, 2)["nodes"][0]["reference"]["movement"] == "抬手"
    with pytest.raises(ValueError, match="另一场"):
        tools.compare_training(1, 1)
    db.configure(images_enabled=False)

    async def run():
        async with create_connected_server_and_client_session(create_server(tmp_path)) as client:
            models = await client.call_tool("training_models", {})
            assert models.structuredContent["models"][0]["source_id"] == 1
            args = dict(model_id=1, session_id=2)
            outline = (await client.call_tool("compare_training", args)).structuredContent
            assert len(outline["nodes"]) == 4 and "reference" not in outline["nodes"][1]
            detail = (await client.call_tool("compare_training", dict(**args, node_id=2))).structuredContent
            node, = detail["nodes"]
            assert "实测防水" in node["newcomer"]["quote"] and node["newcomer_time"] == 64
            assert "movement" not in node["reference"] and "gesture" not in node
            assert all(issue["kind"] != "movement" for issue in node["issues"])
            assert "corrections" not in node and "directory" not in node
    asyncio.run(run())


def test_training_api_is_local_and_uses_existing_request_guard(lab):
    db, engine = lab
    board = Dashboard(db, SimpleNamespace(updates=SimpleNamespace(restarting=False, requests=0)))

    async def run():
        async with TestClient(TestServer(application(board))) as client:
            assert (await client.post("/api/training/open", json={})).status == 403
            catalog = await (await client.get("/api/training")).json()
            assert catalog["models"] == [] and catalog["presets"]
            headers = {"X-Boss": "1"}
            response = await client.post("/api/training/open", json={"session_id": 1}, headers=headers)
            assert response.status == 200
            row = (await response.json())["rows"][0]
            response = await client.post("/api/training/save", headers=headers,
                                         json=dict(session_id=1, name="训练", purpose="开头", goal="留人",
                                                   lines=[row], metric="online"))
            assert (await response.json())["model_id"] == 1
            response = await client.post("/api/training/open", headers=headers,
                                         json=dict(session_id=2, model_id=1, compare=True))
            assert (await response.json())["report"]["counts"]["missing"] == 1
    asyncio.run(run())
