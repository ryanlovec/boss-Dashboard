"""用临时场次验证逐句对照、训练、跨场成长及本地 HTTP 入口。"""
import asyncio
from contextlib import closing

import pytest
from aiohttp.test_utils import TestClient, TestServer

from boss_dashboard import ai, analytics, coaching, motion, signals
from boss_dashboard.dashboard import Dashboard
from boss_dashboard.db import Database
from boss_dashboard.models import Anchor
from boss_dashboard.server import application


def line(t, text="看我演示。", length=1, **extra):
    return dict(start=t, end=t + length, text=text, **extra)


def keyed(row, field="metrics"):
    return {item["key"]: item for item in row[field]}


def test_all_sentences_keep_source_time_audio_and_overlapping_actions():
    audio = dict(chars_per_minute=180, pause_before=0, rms_dbfs=-24)
    segments = [line(8, "最后一句。"), line(2, "欢迎！你想看什么？\n用这款演示。", 2, audio=audio),
                line(1, " "), line(2, "一起看。"), line(5, "两人同框")]
    samples, summary = motion._timeline([
        dict(time=t, people=1 if t < 5 else 2, center=0.5, raised=True) for t in range(2, 7)
    ], 10, 1)
    table = signals.timeline(segments, [], 10, dict(samples=samples), [])
    rows = table["rows"]
    assert [r["quote"] for r in rows] == ["欢迎！", "你想看什么？", "用这款演示。", "一起看。", "两人同框", "最后一句。"]
    assert [r["id"] for r in rows] == list(range(1, 7))
    assert [r["line"] for r in rows] == [0, 0, 0, 1, 2, 3]
    for r in rows[:3]:
        assert (r["time"], r["end"], r["shared"]) == (2, 4, 4)
        assert r["audio"] == audio and r["actions"] == ["抬手"] and r["samples"] == 2
        assert "共用字幕时间" in r["caution"] and "同期 4 句" in r["caution"]
    assert rows[4]["samples"] == 1 and not rows[4]["actions"]
    assert rows[5]["samples"] == 0 and not rows[5]["audio"]
    compact = coaching.snapshot(table, dict(samples=samples, summary=summary), {})
    assert (compact["sentences"], compact["with_actions"], compact["paired"]) == (6, 4, 0)
    assert compact["motion"] == {"summary": summary} and "rows" not in compact
    assert len(signals.annotate(segments, table)) == 4


@pytest.mark.parametrize("span", [30, 60, 120])
def test_complete_windows_exclude_current_interval_and_distinguish_zero(span):
    metrics = [dict(time=t, entered=0 if t < 120 else 777 if t == 120 else 3,
                    online=20 if t < 120 else 30, paid=0, spend=None) for t in range(0, 270, 30)]
    table = signals.timeline([line(0), line(128), line(265)], metrics, 270, {}, [], span)
    start, current, end = table["rows"]
    assert table["span"] == span and start["metrics"] == end["metrics"] == []
    pairs = keyed(current)
    assert keyed(current, "during")["entered"]["value"] == 777
    assert pairs["entered"]["before"] == 0 and pairs["entered"]["after"] == 3 * (span // 30)
    assert pairs["online"]["delta"] == 10
    assert pairs["paid"]["delta"] == 0 and "spend" not in pairs
    assert table["rankings"][0]["items"][0]["id"] == current["id"]
    assert not table["rankings"][3]["items"]


def test_shared_minute_has_one_click_target_per_ranking_no_individual_attribution():
    lines = [line(0), line(65, "评论一下？怎么选？"), line(119, "来看看。")]
    metrics = [dict(time=0, entered=1, retention=.40, comments=2, orders=0, spend=5),
               dict(time=60, entered=70, retention=.99, comments=80, orders=60, spend=9),
               dict(time=120, entered=5, retention=.45, comments=4, orders=3, spend=8)]
    table = signals.timeline(lines, metrics, 180, {}, [])
    rows = table["rows"]
    for row in rows[1:]:
        assert row["shared"] == 3 and "投流消耗" in row["caution"] and "共用数据" in row["caution"]
        assert keyed(row, "during")["orders"]["value"] == 60
        assert keyed(row)["orders"]["before"] == 0 and keyed(row)["orders"]["after"] == 3
    assert [g["name"] for g in table["rankings"]] == ["引流", "留人", "互动", "成交"]
    for group, expected in zip(table["rankings"], [4, 5, 2, 3]):
        item, = group["items"]
        assert item["delta"] == expected and rows[item["id"] - 1]["quote"] == "评论一下？"
    assert table["rankings"][1]["items"][0]["unit"] == "个百分点"
    assert signals.annotate(lines, table)[1]["observations"]["changes"]["支付订单"] == [0, 3]
    short = signals.timeline(lines, metrics, 180, {}, [], span=30)
    assert not any(r["metrics"] for r in short["rows"])
    assert "缺少完整前后对照" in short["rows"][1]["caution"]


def test_codex_and_board_use_same_windows_even_when_current_minute_is_the_peak():
    lines = [line(10), line(65), line(125)]
    metrics = [dict(time=0, orders=1), dict(time=60, orders=90), dict(time=120, orders=4)]
    table = signals.timeline(lines, metrics, 180, {}, [])
    batches, *_ = ai._sample(signals.annotate(lines, table), metrics, [], False)
    first, middle, last = batches[0]
    assert "转化" not in first["evidence"] and "转化" not in last["evidence"]
    assert "1 → 4单" in middle["evidence"]["转化"] and "90" not in middle["evidence"]["转化"]
    assert "comparison" not in middle


def test_missing_minute_does_not_change_the_meaning_of_other_windows():
    points = [dict(time=i * 60, online=2, orders=v) for i, v in enumerate([0, 7, 11, None, 9])]
    early, gap = signals.timeline([line(65), line(125)], points, 300, {}, [])["rows"]
    assert keyed(early)["orders"]["before"] == 0 and keyed(early)["orders"]["after"] == 11
    assert keyed(early, "during")["orders"]["value"] == 7
    assert "orders" not in keyed(gap) and "online" in keyed(gap)


def test_fewer_departures_rank_higher_and_increases_become_practice():
    metrics = [dict(time=t*60, left=n) for t, n in enumerate([8, 1, 2, 3, 9])]
    table = signals.timeline([line(62), line(182)], metrics, 300, {}, [])
    first, second = table["rows"]
    assert keyed(first)["left"]["delta"] == -6 and keyed(second)["left"]["delta"] == 7
    group = table["rankings"][1]
    assert group["metric"] == "离场减少" and group["items"] == [dict(id=1, delta=6, unit="人")]
    task, = coaching.training(table["rows"], {})
    assert task["time"] == 182 and "离场" in task["reason"] and "留人" in task["title"]


def test_training_prefers_verified_improvements_and_limits_to_three_different_exercises():
    report = {"findings": [dict(kind="改进", category="动作", time=65, observation="商品离开画面",
                                suggestion="讲解前把商品放回画面中央")]}
    metrics = [dict(time=i*60, orders=v, entered=v, comments=v, retention=v / 10)
               for i, v in enumerate([9, 3, 1])]
    notes = [dict(time=65, label="实物演示", rewrite="请看这个细节。")]
    rows = signals.timeline([line(65)], metrics, 180, {}, notes)["rows"]
    tasks = coaching.training(rows, report)
    assert len(tasks) == len({t["title"] for t in tasks}) == 3
    assert tasks[0]["exercise"] == report["findings"][0]["suggestion"]
    assert tasks[0]["rewrite"] == notes[0]["rewrite"] and tasks[0]["quote"] == "看我演示。"
    assert all(task["goal"] and task["reason"] and task["time"] == 65 for task in tasks)
    assert "同期" in tasks[1]["reason"]


@pytest.fixture
def archive(tmp_path):
    with closing(Database(tmp_path / "看台.sqlite3")) as db:
        hosts = {name: db.add_anchor(Anchor(None, name, "", team=team)) for name, team in
                 [("小林", "一组"), ("小山", "一组"), ("小海", "二组")]}

        def record(name, score, *, description="提问", status="completed", script=True):
            folder = tmp_path / f"{name}-{score}-{description}-{status}"
            folder.mkdir()
            sid = db.create_session(hosts[name], folder, "", {}).id
            db.update_session(sid, status=status, summary={"duration": 180})
            if script:
                analytics.save_json(folder / "导入文字稿.json", {"segments": [line(64, f"{name}的原话。")]})
            radar = [dict(name="互动", description=description, score=score, time=64, reason="明确二选一"),
                     dict(name="镜头", description="展示", score=80, time=64, reason="近景展示")]
            analytics.save_json(folder / "复盘报告.json", {"radar": radar})
            return sid, folder

        past, _ = record("小林", 52)
        record("小林", 60, description="已改口径")
        record("小林", 11, status="pending_review")
        peer, _ = record("小山", 81)
        record("小山", 99, script=False)
        record("小山", 98, description="已改口径")
        record("小海", 100)
        current, folder = record("小林", 71)
        record("小林", 90)
        record("小山", 97)
        yield Dashboard(db, None), current, folder, past, peer


def test_history_uses_only_prior_matching_reviews_and_verifiable_teammate_examples(archive):
    board, current, _, past, peer = archive
    detail = asyncio.run(board.coaching(current, 60))
    trend = next(x for x in detail["growth"] if x["name"] == "互动")
    assert [(p["sid"], p["score"]) for p in trend["points"]] == [(past, 52), (current, 71)]
    assert trend["delta"] == 19
    weak, = detail["recurring"]
    assert weak["name"] == "互动" and weak["count"] == 2
    example, = detail["benchmarks"]
    assert (example["sid"], example["anchor"], example["score"], example["mine"]) == (peer, "小山", 81, 71)
    assert example["time"] == 64 and example["quote"] == "小山的原话。"


def test_http_coaching_supports_legacy_archives_and_updated_motion(archive):
    board, current, folder, _, _ = archive
    analytics.save_json(folder / "经营数据.json", [dict(time=i*60, orders=n) for i, n in enumerate([0, 8, 3])])

    async def exercise():
        async with TestClient(TestServer(application(board))) as client:
            path = f"/api/sessions/{current}/coaching"
            response = await client.get(path + "?span=60")
            assert response.status == 200 and response.headers["Cache-Control"] == "no-store"
            data = await response.json()
            row, = data["rows"]
            assert data["span"] == 60 and row["quote"] == "小林的原话。"
            assert data["motion"]["sample_count"] == 0 and "重新分析" in data["motion"]["message"]
            assert not row["actions"] and data["training"] and keyed(row)["orders"]["delta"] == 3
            assert data["rankings"][3]["items"][0]["id"] == row["id"]
            analytics.save_json(folder / "时间轴.json", [line(64, "补充字幕", audio={"rms_dbfs": -22})])
            analytics.save_json(folder / "动作时间轴.json", dict(source="本机", sample_count=1,
                                samples=[dict(time=64, end=65, people=1, labels=["抬手"])]))
            data = await (await client.get(path + "?span=30")).json()
            row, = data["rows"]
            assert data["span"] == 30 and not row["metrics"] and row["quote"] == "补充字幕"
            assert row["actions"] == ["抬手"] and row["audio"]["rms_dbfs"] == -22
            assert "samples" not in data["motion"]
            assert (await client.get(path + "?span=45")).status == 400

    asyncio.run(exercise())
