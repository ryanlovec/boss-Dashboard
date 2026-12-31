import json
import logging
import traceback

import pytest

from boss_dashboard.streamcap_adapter import DouyinStreamSource, StreamProbeError, validate_room_url

ROOM = "https://live.douyin.com/123456"


@pytest.mark.parametrize("url", [
    "http://live.douyin.com/123", ROOM + "/foo", "https://live.douyin.com/",
    "https://live.douyin.com.evil.invalid/123", "https://live.douyin.com@evil.invalid/123",
    "https://evil.invalid@live.douyin.com/123", "https://live.douyin.com/１２３",
])
def test_reject_room_url(url):
    with pytest.raises(ValueError):
        validate_room_url(url)


def test_normalize_room_url():
    assert validate_room_url(f" {ROOM}/?share_token=sample#x ") == ROOM


@pytest.fixture
def probe(monkeypatch):
    pytest.importorskip("streamget")
    import httpx

    requests = []
    room = {"status": 4, "title": "标题"}
    response_data = {"data": {"data": [room], "user": {"nickname": "主播"}}}

    async def send(client, request, **kwargs):
        requests.append(request)
        if request.method == "HEAD":
            return httpx.Response(200, request=request)
        if not response_data:
            raise httpx.ReadTimeout("sensitive_session_cookie")
        return httpx.Response(200, request=request, json=response_data)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    source = DouyinStreamSource(cookies="sessionid=sensitive_session_cookie")
    return source, requests, room, response_data


def test_live_offline_and_empty(probe, caplog):
    source, requests, room, _ = probe
    caplog.set_level(logging.INFO)
    offline = source.inspect_sync(ROOM)
    assert not offline.is_live and offline.anchor_name == "主播"
    assert len(requests) == 1
    media = {"hls": "https://video.invalid/live.m3u8?sign=secret",
             "flv": "https://video.invalid/live.flv?sign=secret", "sdk_params": "{}"}
    room["status"] = 2
    room["stream_url"] = {"stream_orientation": 1, "hls_pull_url_map": {}, "flv_pull_url": {},
                          "live_core_sdk_data": {"pull_data": {}}}

    def inspect():
        room["stream_url"]["live_core_sdk_data"]["pull_data"]["stream_data"] = json.dumps(
            {"data": {"origin": {"main": media}}})
        return source.inspect_sync(ROOM)

    live = inspect()
    assert live.is_live and live.record_url.startswith(media["hls"])
    assert live.title == "标题" and live.anchor_name == "主播"
    assert requests[1].url.host == "live.douyin.com"
    assert requests[1].headers["cookie"] == "sessionid=sensitive_session_cookie"
    assert requests[2].url.host == "video.invalid" and "cookie" not in requests[2].headers
    assert "sign=secret" not in json.dumps(live.raw) + caplog.text
    media["hls"] = media["flv"] = ""
    with pytest.raises(StreamProbeError):
        inspect()


def test_unknown_and_failed_request_are_not_offline(probe):
    source, requests, room, data = probe
    with pytest.raises(ValueError):
        source.inspect_sync("https://invalid.example/1")
    assert not requests
    room["status"] = 0
    with pytest.raises(StreamProbeError):
        source.inspect_sync(ROOM)
    data.clear()
    with pytest.raises(StreamProbeError) as caught:
        source.inspect_sync(ROOM)
    assert "sensitive_session_cookie" not in "".join(traceback.format_exception(caught.value))

