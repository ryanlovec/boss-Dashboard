import asyncio
import json
import plistlib
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, Mock

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

import pytest
from aiohttp.test_utils import TestClient, TestServer

from boss_dashboard import desktop_updates as updates, update_feed as feed
from boss_dashboard.dashboard import Dashboard
from boss_dashboard.db import Database
from boss_dashboard.service import MonitoringService
from boss_dashboard.server import application

OLD = feed.Release("0.7.0", "12.1")
NEW = feed.Release("0.7.0", "13.1")


def test_native_and_service_versions_match():
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    version = tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]
    assert updates.__version__ == version


def info(release):
    return plistlib.dumps(dict(CFBundleIdentifier="local.boss-dashboard.desktop",
                               CFBundleExecutable="BossDashboard",
                               CFBundleShortVersionString=release.version, BossUpdateBuild=release.build))


def package(archive, release, extra=None):
    with zipfile.ZipFile(archive, "w") as z:
        # 固定使用 17.1 已发布的 ZIP 结构，不能随新版 APP_NAME 一起更名。
        z.writestr("老板看台.app/Contents/Info.plist", info(release))
        z.writestr("老板看台.app/Contents/Resources/BUILD_ID", "20261201-010101-324")
        if extra:
            z.writestr(extra, "")


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    with closing(Database(tmp_path / "boss-dashboard.sqlite3")) as db:
        service = MonitoringService(db, tmp_path)
        updater = service.updates
        updater.target = tmp_path / "老板看台.app"
        updater.current = OLD
        contents = updater.target / "Contents"
        (contents / "Resources").mkdir(parents=True)
        (contents / "Info.plist").write_bytes(info(OLD))
        (contents / "Resources/BUILD_ID").write_text("20261201-010101-123")
        updater.state("idle")
        async def download(release, folder, progress):
            archive = folder / "app.zip"
            package(archive, release)
            progress(100)
            return archive

        monkeypatch.setattr(feed, "latest", AsyncMock(return_value=NEW))
        monkeypatch.setattr(feed, "download", download)
        monkeypatch.setattr(feed, "verify", AsyncMock())
        monkeypatch.setattr(updates, "command", AsyncMock())
        monkeypatch.setattr(updates.codex_client, "run", AsyncMock(return_value=dict(action="install", build=NEW.build)))
        monkeypatch.setattr(updater, "handoff", Mock())
        yield updater


def test_upgrade_requires_provenance_and_correct_codex_target(desktop):
    asyncio.run(desktop.check(None))
    app, version = desktop.handoff.call_args.args
    assert version == NEW and updates.version(app) == NEW
    assert updates.version(desktop.target) == OLD
    assert desktop.progress == 100
    feed.verify.assert_awaited_once()
    assert updates.command.await_count == 2
    model = updates.codex_client.run
    model.assert_awaited_once()
    assert model.call_args.kwargs["material"] == {"current":vars(OLD), "target":vars(NEW)}


def test_app_request_and_manual_install_do_not_require_codex(desktop):
    async def exercise():
        service = desktop.service
        async with TestClient(TestServer(application(Dashboard(service.db, service)))) as client:
            async def send(action, extra=None):
                r = await client.post("/api/update", headers={"X-Boss":"1"}, json={"action":action, **(extra or {})})
                return r.status
            assert await send("disable") == 200 and not desktop.enabled
            assert await send("install") == 400
            assert await send("check") == 200 and await send("check") == 400
            await desktop.check("check")
            desktop.action = None
            assert desktop.stage == "available"
            assert await send("install") == 200
            await desktop.check("install")
            desktop.handoff.assert_called_once()
            updates.codex_client.run.assert_not_awaited()
    asyncio.run(exercise())


def test_signature_failure_blocks_codex_and_install(desktop):
    feed.verify.side_effect = feed.FeedError("无效签名")
    with pytest.raises(feed.FeedError):
        asyncio.run(desktop.check(None))
    updates.codex_client.run.assert_not_awaited()
    updates.command.assert_not_awaited()
    desktop.handoff.assert_not_called()
    assert not list(desktop.target.parent.glob(".boss-update-*"))


def test_codex_cannot_select_another_release_or_command(desktop):
    updates.codex_client.run.return_value = {"action": "install", "build": "1.1"}
    asyncio.run(desktop.check(None))
    desktop.handoff.assert_not_called()
    assert desktop.stage == "available"


def test_rollback_blocks_repeat_and_current_version_uses_no_quota(desktop):
    (desktop.root / ".update-result.json").write_text(json.dumps({"build":NEW.build,"ok":False}))
    asyncio.run(desktop.check(None))
    assert desktop.stage == "available"
    feed.latest.return_value = OLD
    asyncio.run(desktop.check(None))
    assert desktop.stage == "current"
    updates.codex_client.run.assert_not_awaited()
    feed.verify.assert_not_awaited()


def test_recording_top_priority_even_if_it_starts_during_prepare(desktop):
    async def simulate(args, *_):
        if args[-1] == "prepare":
            desktop.service.active[1] = object()
    updates.command.side_effect = simulate
    async def run():
        job = asyncio.create_task(desktop.check(None))
        for _ in range(200):
            if desktop.stage == "waiting":
                break
            await asyncio.sleep(.01)
        assert desktop.stage == "waiting" and not desktop.handoff.called
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
    asyncio.run(run())


@pytest.mark.parametrize("part", ["../bad", "老板看台.app/Contents/../../bad", "Other.app/Contents/file"])
def test_zip_rejects_non_application_paths(tmp_path, part):
    z = tmp_path / "app.zip"
    package(z, NEW, part)
    with pytest.raises(feed.FeedError):
        updates.unpack(z, tmp_path / "stage", NEW)
    assert not (tmp_path / "bad").exists()


def test_zip_rejects_wrong_version(tmp_path):
    z = tmp_path / "app.zip"
    package(z, OLD)
    with pytest.raises(feed.FeedError):
        updates.unpack(z, tmp_path / "stage", NEW)
