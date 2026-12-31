"""仅用构造的字幕、密钥与离线响应，验证 Pi 处理和按场次复用。"""
import asyncio
import json
import shutil
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from boss_dashboard import deepseek


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.setattr(deepseek, "_PROCESSOR", tmp_path / "pi_processor.mjs")
    monkeypatch.setattr(deepseek.aiohttp, "ClientSession", lambda **kw: pytest.fail("禁止联网"))


def run(folder, lines, key="fake-key"):
    return asyncio.run(deepseek.prepare(folder, lines, [{"time": 0, "orders": 9}], [], [], key))


def reply(ref, hit=1, miss=4):
    notes = [{"ref": ref, "label": "异议处理", "rewrite": "哪个地方没看清？我再演示一遍。", "time": 888},
             {"ref": ref, "label": "其他", "rewrite": "无效分类"},
             {"ref": ref, "label": "异议处理", "rewrite": "fake-key"},
             {"ref": ref + 1, "label": "需求挖掘", "rewrite": "不是已选编号"},
             {"ref": True, "label": "需求挖掘", "rewrite": "布尔值不是编号"}]
    return dict(status=200, content=json.dumps(dict(refs=[ref], notes=notes, extra="未采纳字段")),
                usage=dict(prompt_cache_hit_tokens=hit, prompt_cache_miss_tokens=miss))


def test_exact_cache_rechecks_refs_and_maps_time_from_current_transcript(tmp_path, monkeypatch):
    pi = AsyncMock(return_value=reply(0))
    monkeypatch.setattr(deepseek, "_pi", pi)
    lines = [dict(start=2, text="这一步", audio={"rms_dbfs": 33}), dict(start=10, text="看清没")]
    first = run(tmp_path, lines)
    assert first["cache"] == dict(engine="Pi SDK", requests=1, local_batches=0, covered=6,
                                  hit_tokens=1, miss_tokens=4, hit_rate=20)
    path, = tmp_path.glob(".deepseek-*.json")
    saved = path.read_text(encoding="utf8")
    for value in ("fake-key", "rms_dbfs", "orders", "未采纳字段", "888", "无效分类"):
        assert value not in saved
    assert not list(tmp_path.glob("*.part"))
    lines[0]["start"] = 3.5
    second = run(tmp_path, lines)
    pi.assert_awaited_once()
    assert second["cache"] == dict(engine="本地缓存", requests=0, local_batches=1, covered=6,
                                   hit_tokens=None, miss_tokens=None, hit_rate=None)
    assert second["text_notes"] == [dict(time=3.5, label="异议处理", rewrite="哪个地方没看清？我再演示一遍。")]
    entry = json.loads(saved)
    entry["result"]["refs"] = [73]
    path.write_text(json.dumps(entry), encoding="utf8")
    assert run(tmp_path, lines)["cache"]["requests"] == 1
    path.write_text("{", encoding="utf8")
    assert run(tmp_path, lines)["cache"]["requests"] == 1
    lines[0]["text"] = "那一步"
    assert run(tmp_path, lines)["cache"]["requests"] == 1
    monkeypatch.setattr(deepseek, "_PROMPT", "新规则")
    assert run(tmp_path, lines)["cache"]["requests"] == 1
    assert run(tmp_path, lines, "")["cache"]["engine"] == "本地抽样"
    assert pi.await_count == 5


def test_partial_failure_only_resends_unfinished_or_changed_batch(tmp_path, monkeypatch):
    # 每条连同编号和分隔符正好 10 字，前后各三条。
    monkeypatch.setattr(deepseek, "_BATCH_CHARS", 30)
    lines = [dict(start=i, text=f"句{i}") for i in range(6)]
    pi = AsyncMock(side_effect=[reply(0), {"status": 429}, reply(3), reply(3)])
    monkeypatch.setattr(deepseek, "_pi", pi)
    first = run(tmp_path, lines)
    assert first["screening_error"] == "请求受限"
    assert first["cache"]["requests"] == 2 and first["cache"]["covered"] == 6
    retry = run(tmp_path, lines)
    assert not retry["screening_error"]
    assert retry["cache"]["requests"] == retry["cache"]["local_batches"] == 1
    assert retry["cache"]["covered"] == 12
    assert run(tmp_path, lines)["cache"]["requests"] == 0
    lines[-1]["text"] += "补充"
    changed = run(tmp_path, lines)
    assert changed["cache"]["requests"] == changed["cache"]["local_batches"] == 1
    assert pi.await_count == 4
    assert pi.await_args_list[1] == pi.await_args_list[2]


def test_direct_transport_retains_raw_usage_and_weights_by_token_count(tmp_path, monkeypatch):
    monkeypatch.setattr(deepseek, "_BATCH_CHARS", 12)
    session = MagicMock()
    monkeypatch.setattr(deepseek.aiohttp, "ClientSession", session)
    responses = []
    for data in (reply(0, 3, 1), reply(1, 0, 6)):
        response = MagicMock()
        result = response.__aenter__.return_value
        result.status = 200
        result.json = AsyncMock(return_value={"choices": [{"message": {"content": data["content"]}}],
                                              "usage": data["usage"]})
        responses.append(response)
    session.return_value.__aenter__.return_value.post = MagicMock(side_effect=responses)
    plan = run(tmp_path, [dict(start=i, text="测试文字") for i in range(2)])
    assert plan["cache"] == dict(engine="DeepSeek 直连", requests=2, local_batches=0, covered=8,
                                 hit_tokens=3, miss_tokens=7, hit_rate=30)


@pytest.mark.parametrize("data", [
    {"status": 0}, {"status": 401}, {"status": 200, "content": "服务端报错详情"},
    {"status": 200, "content": '{"refs":[false]}'}, asyncio.TimeoutError("服务端报错详情"),
])
def test_after_send_no_automatic_retry_or_raw_errors(tmp_path, monkeypatch, data):
    pi = AsyncMock(side_effect=[data])
    monkeypatch.setattr(deepseek, "_pi", pi)
    plan = run(tmp_path, [dict(start=0, text="测试")])
    pi.assert_awaited_once()
    assert plan["screening_error"] and plan["cache"]["requests"] == 1
    assert plan["cache"]["hit_rate"] is None and plan["text_notes"] == []
    assert "服务端报错详情" not in str(plan) and "fake-key" not in str(plan)
    assert not list(tmp_path.glob(".deepseek-*.json"))


@pytest.mark.skipif(not shutil.which("node"), reason="需要 Node 执行离线处理器")
def test_real_node_worker_with_offline_pi_module(tmp_path, monkeypatch):
    # 用本地 ES 模块替代网络传输，走完整的 stdin、SDK 调用参数和 usage 回传。
    source = Path(deepseek.__file__).with_name("pi_processor.mjs")
    shutil.copyfile(source, deepseek._PROCESSOR)
    sdk = tmp_path / "node_modules" / "@earendil-works" / "pi-ai"
    sdk.mkdir(parents=True)
    (sdk / "package.json").write_text(json.dumps(dict(type="module", exports={
        "./models": "./index.js", "./providers/deepseek": "./index.js",
    })), encoding="utf8")
    (sdk / "index.js").write_text("""
        import assert from "node:assert/strict";
        export const deepseekProvider = () => "deepseek";
        export const createModels = () => ({
            setProvider(p) { assert.equal(p, "deepseek"); },
            getModel(provider, id) { return id; },
            async complete(model, context, opts) {
                assert.equal(model, "deepseek-flash");
                assert.equal(opts.maxRetries, 0);
                assert.equal(opts.apiKey, "fake-key");
                assert(!process.argv.join(" ").includes(opts.apiKey));
                assert(!JSON.stringify(process.env).includes(opts.apiKey));
                assert.equal(context.tools, undefined);
                assert.deepEqual(JSON.parse(context.messages[0].content), [[0, "你好"]]);
                const body = {};
                opts.onPayload(body);
                assert.equal(body.thinking.type, "disabled");
                assert.equal(body.response_format.type, "json_object");
                globalThis.fetch = async (_, options) => {
                    assert.equal(options.redirect, "error");
                    return {status: 200};
                };
                await opts.fetch("https://api.deepseek.com/chat/completions", {});
                opts.onProviderStreamEvent({usage:{prompt_cache_hit_tokens:7, prompt_cache_miss_tokens:3}});
                return {stopReason:"stop", content:[{type:"text", text:'{"refs":[0]}'}]};
            }
        });
    """, encoding="utf8")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-key")
    plan = run(tmp_path, [dict(start=1.5, text="你好")])
    assert not plan["screening_error"]
    assert plan["cache"]["engine"] == "Pi SDK" and plan["cache"]["hit_rate"] == 70
