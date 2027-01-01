"""全程使用临时空壳应用和模拟进程。macOS 上实际调用原子交换。"""
import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock

import pytest

from boss_dashboard import update_helper as helper


def _bundle(app, build, runtime):
    contents = app / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    (contents / "Resources/BUILD_ID").write_text(runtime + "\n", encoding="ascii")
    binary = contents / "MacOS/BossDashboard"
    binary.touch(mode=0o755)
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": "local.boss-dashboard.desktop",
        "CFBundleExecutable": "BossDashboard",
        "CFBundleShortVersionString": "0.7.0",
        "BossUpdateBuild": build,
    }))


def _properties(app, **changes):
    info = app / "Contents/Info.plist"
    props = plistlib.loads(info.read_bytes())
    if changes:
        props.update(changes)
        info.write_bytes(plistlib.dumps(props))
    return props["BossUpdateBuild"]


def _result(args):
    return json.loads((args["data"] / ".update-result.json").read_text(encoding="utf-8"))


def _simulate_exchange(target, candidate):
    parked = candidate.with_name("parked")
    target.rename(parked)
    candidate.rename(target)
    parked.rename(candidate)


@pytest.fixture
def update(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    target = root / "老板看台.app"
    stage = Path(tempfile.mkdtemp(prefix=".boss-update-", dir=root))
    candidate = stage / target.name
    data = root / "自选 数据目录"
    data.mkdir()
    _bundle(target, "9.9", "20261108-123456-110")
    _bundle(candidate, "12.1", "20261108-123456-120")
    if sys.platform != "darwin":
        monkeypatch.setattr(helper, "_exchange", _simulate_exchange)
    monkeypatch.setattr(helper, "_running", lambda pid: False)
    monkeypatch.setattr(helper, "_TIMEOUT", 0)
    popen = Mock()
    monkeypatch.setattr(helper.subprocess, "Popen", popen)
    return dict(old_pid=os.getpid() + 1, service_pid=os.getpid() + 2, target=target, candidate=candidate,
                data=data, build="12.1"), popen


def test_success_swaps_only_after_both_exit_and_keeps_backup(update, monkeypatch):
    args, popen = update
    target, backup, data = args["target"], args["candidate"], args["data"]
    _properties(target, CFBundleDisplayName="老板看台")
    _properties(backup, CFBundleDisplayName="新天众梦AI主播蒸馏平台")
    (data / ".update-ready-stale").write_text("12.1")
    probed = []

    def running(pid):
        assert _properties(target) == "9.9"
        probed.append(pid)
        return pid == args["service_pid"] and probed.count(pid) == 1

    monkeypatch.setattr(helper, "_running", running)
    monkeypatch.setattr(helper, "_TIMEOUT", 1)
    child = Mock()
    child.poll.return_value = None

    def launch(command, **options):
        assert command[:-1] == [str(target / "Contents/MacOS/BossDashboard"),
                                "--data", str(data), "--update-ready"]
        marker = Path(command[-1])
        assert marker.parent == data and not marker.exists()
        assert re.fullmatch(r"\.update-ready-[0-9a-f]{32}", marker.name)
        assert _properties(target) == "12.1"
        marker.write_text("12.1", encoding="ascii")
        return child

    popen.side_effect = launch
    assert helper.swap_and_launch(**args)
    assert sorted(probed) == [args["old_pid"], args["service_pid"], args["service_pid"]]
    assert _properties(target) == "12.1" and _properties(backup) == "9.9"
    assert list(data.glob(".update-ready-*")) == [data / ".update-ready-stale"]
    assert _result(args) == {"ok": True, "message": "新天众梦AI主播蒸馏平台已更新至构建 12.1。", "build": "12.1"}
    popen.assert_called_once()
    child.terminate.assert_not_called()


@pytest.mark.parametrize("failure", ["timeout", "wrong-build", "exited", "cannot-start", "hung"])
def test_failed_start_restores_and_launches_only_original_app(update, failure):
    args, popen = update
    target = args["target"]
    child = Mock()
    child.poll.return_value = 7 if failure == "exited" else None
    if failure == "hung":
        child.wait.side_effect = [subprocess.TimeoutExpired("native", 20), -9]
    order = []

    def launch(command, **options):
        order.append(_properties(target))
        if "--update-ready" not in command:
            assert command == [str(target / "Contents/MacOS/BossDashboard"), "--data", str(args["data"])]
            assert _result(args)["ok"] is False
            return Mock()
        if failure == "cannot-start":
            raise OSError("private-account-name")
        if failure == "wrong-build":
            Path(command[-1]).write_text("9.9", encoding="ascii")
        return child

    popen.side_effect = launch
    assert not helper.swap_and_launch(**args)
    assert order == ["12.1", "9.9"]
    assert _properties(target) == "9.9" and _properties(args["candidate"]) == "12.1"
    assert not list(args["data"].glob(".update-ready-*"))
    result = _result(args)
    assert "已恢复" in result["message"] and "private-account-name" not in str(result)
    assert child.terminate.call_count == int(failure not in {"exited", "cannot-start"})
    assert child.kill.call_count == int(failure == "hung")


@pytest.mark.parametrize("case", ["downgrade", "repeat", "older-version", "wrong-build", "other-target",
                                  "other-candidate", "other-identifier", "other-binary", "shared-runtime"])
def test_refuse_invalid_or_unrelated_bundles(update, case):
    args, popen = update
    target, candidate = args["target"], args["candidate"]
    if case in {"downgrade", "repeat"}:
        args["build"] = "9.8" if case == "downgrade" else "9.9"
        _properties(candidate, BossUpdateBuild=args["build"])
    elif case == "older-version":
        _properties(candidate, CFBundleShortVersionString="0.6.0")
    elif case == "wrong-build":
        args["build"] = "13.1"
    elif case == "other-target":
        args["target"] = target.rename(target.with_name("其他.app"))
    elif case == "other-candidate":
        other = target.parent / "Downloads"
        other.mkdir()
        args["candidate"] = candidate.rename(other / candidate.name)
    elif case == "other-identifier":
        _properties(target, CFBundleIdentifier="unrelated.app")
    elif case == "other-binary":
        _properties(candidate, CFBundleExecutable="unrelated")
    elif case == "shared-runtime":
        path = "Contents/Resources/BUILD_ID"
        (candidate / path).write_bytes((target / path).read_bytes())
    before = [os.stat(args[key]) for key in ("target", "candidate")]
    assert not helper.swap_and_launch(**args)
    assert not _result(args)["ok"]
    assert all(os.path.samestat(old, os.stat(args[key])) for key, old in zip(("target", "candidate"), before))
    popen.assert_not_called()


def test_busy_old_service_keeps_both_apps_untouched(update, monkeypatch):
    args, popen = update
    monkeypatch.setattr(helper, "_running", lambda pid: pid == args["service_pid"])
    assert not helper.swap_and_launch(**args)
    assert "仍在运行" in _result(args)["message"]
    assert _properties(args["target"]) == "9.9"
    assert _properties(args["candidate"]) == "12.1"
    popen.assert_not_called()


def test_exchange_failure_reopens_untouched_old_version(update, monkeypatch):
    args, popen = update
    monkeypatch.setattr(helper, "_exchange", Mock(side_effect=PermissionError("sensitive")))
    assert not helper.swap_and_launch(**args)
    assert "sensitive" not in str(_result(args))
    assert _properties(args["target"]) == "9.9"
    popen.assert_called_once()
    assert "--update-ready" not in popen.call_args.args[0]


def test_recovery_never_replaces_app_changed_while_waiting(update):
    args, popen = update
    target = args["target"]

    def launch(*_args, **_kwargs):
        target.rename(target.with_name("moved.app"))
        target.mkdir()
        (target / "用户文件").touch()
        child = Mock()
        child.poll.return_value = 7
        return child

    popen.side_effect = launch
    assert not helper.swap_and_launch(**args)
    assert (target / "用户文件").exists()
    assert _properties(args["candidate"]) == "9.9"
    assert "位置发生变化" in _result(args)["message"]
    popen.assert_called_once()


def test_recovery_leaves_old_app_in_place_if_service_lock_stays_busy(update, monkeypatch):
    args, popen = update
    popen.return_value.poll.return_value = 7
    monkeypatch.setattr(helper, "_wait_for_service_release", Mock(side_effect=BlockingIOError()))
    assert not helper.swap_and_launch(**args)
    assert _properties(args["target"]) == "9.9"
    assert "手动打开" in _result(args)["message"]
    popen.assert_called_once()
