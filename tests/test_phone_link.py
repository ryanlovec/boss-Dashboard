import asyncio
from pathlib import Path
from unittest.mock import Mock, call

import pytest

from boss_dashboard import codex_client, phone_link
from boss_dashboard.iphone import IPhoneClient, IPhoneError

APP = Path("/Applications/iPhoneUse.app")
COMMAND = str(APP / "Contents/MacOS/iphone-use")
CODEX = "/usr/local/bin/codex"
GET = call(CODEX, "get", "iphone-use", "--json")
ADD = call(CODEX, "add", "iphone-use", "--", COMMAND, "mcp")
REMOVE = call(CODEX, "remove", "iphone-use")


def registration(command=COMMAND, env=None):
    return dict(name="iphone-use", enabled=True, transport=dict(
        type="stdio", command=command, args=["mcp"], env=env, env_vars=[], cwd=None))


@pytest.fixture
def mcp(monkeypatch):
    monkeypatch.setattr(phone_link, "_apps", lambda: (APP,))
    monkeypatch.setattr(phone_link, "_installed", lambda app: True)
    monkeypatch.setattr(codex_client, "executable", lambda: CODEX)
    cli = Mock(return_value=None)
    monkeypatch.setattr(phone_link, "_mcp", cli)
    return cli


@pytest.fixture
def link(mcp):
    return phone_link.PhoneLink(IPhoneClient("http://127.0.0.1:7390"))


def test_connect_and_disconnect_read_back_and_are_idempotent(link, mcp):
    mcp.side_effect = [None, None, registration(), registration(),
                       registration(), None, None, None]
    connected = asyncio.run(link.run("connect"))
    assert connected["registered"] and connected["can_disconnect"]
    assert asyncio.run(link.run("connect"))["registered"]
    disconnected = asyncio.run(link.run("disconnect"))
    assert not disconnected["registered"] and disconnected["can_connect"]
    assert not asyncio.run(link.run("disconnect"))["registered"]
    assert mcp.call_args_list == [GET, ADD, GET, GET, GET, REMOVE, GET, GET]


def test_connect_rejects_missing_registration_after_add(link, mcp):
    with pytest.raises(IPhoneError):
        asyncio.run(link.run("connect"))
    assert mcp.call_args_list == [GET, ADD, GET]


def test_foreign_command_is_never_overwritten_or_removed(link, mcp):
    mcp.return_value = registration("/other/iphone-use")
    state = asyncio.run(link.run())
    assert not state["can_connect"] and not state["can_disconnect"]
    for action in ("connect", "disconnect"):
        with pytest.raises(IPhoneError):
            asyncio.run(link.run(action))
    assert mcp.call_args_list == [GET, GET, GET]


def test_unknown_action_never_reaches_cli(link, mcp):
    with pytest.raises((ValueError, IPhoneError)):
        asyncio.run(link.run("connect --env OTHER=value"))
    mcp.assert_not_called()


def test_missing_app_blocks_registration(link, mcp, monkeypatch):
    monkeypatch.setattr(phone_link, "_installed", lambda app: False)
    state = asyncio.run(link.run())
    assert not state["installed"] and not state["can_connect"] and state["message"]
    with pytest.raises(IPhoneError):
        asyncio.run(link.run("connect"))
    assert all(command == GET for command in mcp.call_args_list)


def test_custom_port_is_passed_to_iphone_use(mcp):
    link = phone_link.PhoneLink(IPhoneClient("http://127.0.0.1:7400"))
    mcp.side_effect = [None, None, registration(env={"IPHONE_USE_PORT": "7400"})]
    assert asyncio.run(link.run("connect"))["registered"]
    add = call(CODEX, "add", "iphone-use", "--env", "IPHONE_USE_PORT=7400", "--", COMMAND, "mcp")
    assert mcp.call_args_list == [GET, add, GET]


def test_start_quiet_without_codex_or_opening_another_window(link, mcp, monkeypatch):
    launch = Mock()
    monkeypatch.setattr(phone_link.subprocess, "run", launch)
    assert asyncio.run(link.run("start"))["ok"]
    assert launch.call_args.args[0] == ["/usr/bin/open", "-g", str(APP), "--args", "--resident-quiet"]
    mcp.assert_not_called()
