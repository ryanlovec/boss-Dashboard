import asyncio
import json
import sys
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import aiohttp
import pytest

from boss_dashboard import update_feed as feed

LATEST = "https://api.github.com/repos/ryanlovec/boss-Dashboard/releases/latest"
BASE = "https://github.com/ryanlovec/boss-Dashboard/releases/download/desktop-14.1/"
ZIP = "BossDashboard-AppleSilicon.zip"
BUNDLE = ZIP + ".sigstore.json"
RELEASE = feed.Release("0.7.0", "14.1")


class Response:
    def __init__(self, body=b"", status=200, target=""):
        self.status = status
        self.headers = {"Location": target}
        self.content = self
        self.body = body
        self.content_length = len(body)

    async def iter_chunked(self, size):
        for start in range(0, len(self.body), size):
            yield self.body[start:start + size]


@pytest.fixture
def http(monkeypatch):
    responses, urls = [], []

    @asynccontextmanager
    async def get(session, url, **kwargs):
        assert kwargs["allow_redirects"] is False
        assert kwargs.get("ssl", True) is True
        urls.append(str(url))
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        yield response

    monkeypatch.setattr(aiohttp.ClientSession, "get", get)
    return responses, urls


@pytest.fixture
def publication():
    return {
        "tag_name": "desktop-14.1", "name": "Boss Dashboard 0.7.0 (14.1)",
        "draft": False, "prerelease": False,
        "assets": [{"name": name, "browser_download_url": BASE + name, "size": 42, "state": "uploaded"}
                   for name in (ZIP, BUNDLE, "BossDashboard.dmg")],
    }


@pytest.mark.parametrize("version,build,expected", [
    ("0.6.9", "999.9", False), ("0.7.0", "13.9", False), ("0.7.0", "14.1", False),
    ("0.7.0", "14.10", True), ("0.7.0", "15.1", True), ("0.10.0", "1.1", True),
])
def test_newer(version, build, expected):
    assert feed.newer(feed.Release(version, build), RELEASE) is expected


def test_latest(http, publication):
    responses, urls = http
    responses.extend([Response(status=404), Response(json.dumps(publication).encode())])
    assert asyncio.run(feed.latest()) is None
    assert asyncio.run(feed.latest()) == RELEASE
    assert urls == [LATEST, LATEST]


@pytest.mark.parametrize("change", [
    lambda p: p.update(tag_name="desktop-14.2"),
    lambda p: p.update(name="Boss Dashboard 0.7.0 (14.1) preview"),
    lambda p: p.update(draft=True), lambda p: p.update(prerelease=True),
    lambda p: p["assets"].pop(1), lambda p: p["assets"].append(p["assets"][0]),
    lambda p: p["assets"][0].update(browser_download_url="https://github.com/other/repo/" + ZIP),
    lambda p: p["assets"][1].update(size=100_000_000),
    lambda p: p["assets"][1].update(state="starter"),
])
def test_refuse_invalid_release(http, publication, change):
    change(publication)
    http[0].append(Response(json.dumps(publication).encode()))
    with pytest.raises(feed.FeedError):
        asyncio.run(feed.latest())
    assert http[1] == [LATEST]


@pytest.mark.parametrize("response", [
    Response(status=403), Response(b"not JSON"), Response(b"a" * 1_048_577),
    Response(status=302, target="https://example.org"), aiohttp.ClientError("private"),
    asyncio.TimeoutError("private"),
])
def test_bad_feed_is_not_no_update(http, response):
    http[0].append(response)
    with pytest.raises(feed.FeedError) as exc:
        asyncio.run(feed.latest())
    assert "private" not in str(exc.value)


def test_download(http, tmp_path):
    responses, urls = http
    target = "https://release-assets.githubusercontent.com/test?signed=a%2Fb%3D"
    archive = b"a" * 262_144
    responses.extend([Response(status=302, target=target), Response(archive), Response(b"bundle")])
    progress = []
    result = asyncio.run(feed.download(RELEASE, tmp_path, progress.append))
    assert result == tmp_path / ZIP and result.read_bytes() == archive
    assert (tmp_path / BUNDLE).read_bytes() == b"bundle"
    assert urls == [BASE + ZIP, target, BASE + BUNDLE]
    assert progress[0] == 0 and progress[-1] == 100 and progress == sorted(progress)
    assert any(0 < x < 100 for x in progress)


@pytest.mark.parametrize("target", [
    "http://release-assets.githubusercontent.com/file",
    "https://release-assets.githubusercontent.com.evil.invalid/file",
    "https://release-assets.githubusercontent.com@evil.invalid/file",
    "https://release-assets.githubusercontent.com:8443/file",
    "file:///tmp/test", "//127.0.0.1/file",
])
def test_reject_untrusted_redirect(http, tmp_path, target):
    http[0].append(Response(status=302, target=target))
    with pytest.raises(feed.FeedError):
        asyncio.run(feed.download(RELEASE, tmp_path, lambda _: None))
    assert http[1] == [BASE + ZIP]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("length", [None, 5, 1_048_577])
def test_bad_signature_download_removes_partial_files(http, tmp_path, length):
    bundle = Response(b"b" * 1_048_577 if length is None else b"b")
    bundle.content_length = length
    http[0].extend([Response(b"archive"), bundle])
    progress = []
    with pytest.raises(feed.FeedError):
        asyncio.run(feed.download(RELEASE, tmp_path, progress.append))
    assert 100 not in progress and not list(tmp_path.iterdir())


def test_reject_injected_tag_before_request(http, tmp_path):
    with pytest.raises(feed.FeedError):
        asyncio.run(feed.download(feed.Release("0.7.0", "../test"), tmp_path, lambda _: None))
    assert not http[1]


@pytest.mark.parametrize("status", [0, 1])
def test_verify_uses_main_workflow_identity(tmp_path, monkeypatch, status):
    archive = tmp_path / ZIP
    archive.write_bytes(b"archive")
    (tmp_path / BUNDLE).write_bytes(b"bundle")
    launch = AsyncMock(return_value=Mock(wait=AsyncMock(return_value=status), returncode=status))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    monkeypatch.setenv("SIGSTORE_STAGING", "1")
    if status == 0:
        asyncio.run(feed.verify(archive))
    else:
        with pytest.raises(feed.FeedError, match="签名验证未通过"):
            asyncio.run(feed.verify(archive))
    assert launch.call_args.args == (
        sys.executable, "-I", "-m", "sigstore", "verify", "identity", "--cert-identity",
        "https://github.com/ryanlovec/boss-Dashboard/.github/workflows/macos.yml@refs/heads/main",
        "--cert-oidc-issuer", "https://token.actions.githubusercontent.com",
        "--bundle", str(tmp_path / BUNDLE), str(archive),
    )
    assert "SIGSTORE_STAGING" not in launch.call_args.kwargs["env"]


def test_missing_signature_stops_install(tmp_path):
    (tmp_path / ZIP).write_bytes(b"archive")
    with pytest.raises(feed.FeedError, match="缺少"):
        asyncio.run(feed.verify(tmp_path / ZIP))


def test_verifier_unavailable_or_timed_out(tmp_path, monkeypatch):
    archive = tmp_path / ZIP
    archive.write_bytes(b"archive")
    (tmp_path / BUNDLE).write_bytes(b"bundle")
    launch = AsyncMock(side_effect=OSError("private"))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    with pytest.raises(feed.FeedError, match="无法运行") as exc:
        asyncio.run(feed.verify(archive))
    assert "private" not in str(exc.value)

    process = Mock(returncode=None, wait=AsyncMock(side_effect=[asyncio.TimeoutError(), -9]))
    launch.side_effect = None
    launch.return_value = process
    with pytest.raises(feed.FeedError, match="超时"):
        asyncio.run(feed.verify(archive))
    process.kill.assert_called_once()
    assert process.wait.await_count == 2
