import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from boss_dashboard.iphone import IPhoneClient, IPhoneError


def phone(device_id="id-1", **fields):
    return {"id": device_id, "name": "A", "width": 414, "height": 896,
            "lockState": "notDetected", **fields}


def client_with_status(devices, **fields):
    client = IPhoneClient()
    client._request = AsyncMock(return_value={"devices": devices, **fields})
    return client


def test_usb_without_screen_preserves_count_and_suggests_camera_check():
    client = client_with_status([], capture={"usbAttachedCount": 1, "screens": []})
    status = asyncio.run(client.overview())
    client._request.assert_awaited_once_with("/status")
    assert status["usb_count"] == 1
    assert status["devices"] == []
    assert "相机" in status["message"]


def test_device_without_dimensions_waits_for_screen():
    client = client_with_status([{"id": "id-1", "name": "A"}])
    status = asyncio.run(client.overview())
    assert status["usb_count"] is None
    device, = status["devices"]
    assert device["screen_state"] == "waiting"
    assert not device["connected"]


def test_capture_error_only_affects_matching_physical_device():
    client = client_with_status([phone("id-1"), phone("id-2")], capture={
        "usbAttachedCount": 2,
        "screens": [{"physicalID": "id-2", "captureError": "capture failed"}],
    })
    devices = {d["id"]: d for d in asyncio.run(client.overview())["devices"]}
    assert devices["id-2"]["screen_state"] == "error"
    assert not devices["id-2"]["connected"]
    assert devices["id-1"]["screen_state"] == "ready"
    assert devices["id-1"]["connected"]


def test_usb_touch_requires_current_session():
    client = client_with_status([
        phone("current", input={"backend": "usb", "state": "ready", "sessionCurrent": True}),
        phone("stale", input={"backend": "usb", "state": "ready", "sessionCurrent": False}),
    ])
    devices = asyncio.run(client.overview())["devices"]
    assert {d["id"]: d["touch_ready"] for d in devices} == {"current": True, "stale": False}


def test_bluetooth_pairing_without_ready_pointer_only_allows_viewing():
    client = client_with_status([
        phone("paired", bluetooth=True, input={"backend": "ble"}, pointer={"ready": False}),
        phone("ready", bluetooth=True, input={"backend": "ble"}, pointer={"ready": True}),
    ])
    devices = asyncio.run(client.overview())["devices"]
    assert all(d["connected"] for d in devices)
    assert {d["id"]: d["touch_ready"] for d in devices} == {"paired": False, "ready": True}


def test_paused_screen_blocks_home_before_sending_command():
    client = client_with_status([phone(lockState="paused", bluetooth=True,
                                       input={"backend": "ble"}, pointer={"ready": True})])
    device, = asyncio.run(client.overview())["devices"]
    assert device["screen_state"] == "paused"
    assert not device["connected"]
    client._request.reset_mock()
    with pytest.raises(IPhoneError):
        asyncio.run(client.control("id-1", "home", {}))
    client._request.assert_awaited_once_with("/status")


def test_overview_excludes_private_host_session_and_debug_data():
    client = client_with_status([
        phone(input={"backend": "usb", "state": "ready", "sessionCurrent": True,
                     "session": "private-session"}, debug="private-device-debug"),
    ], bluetoothHosts=[{"name": "private-host"}], debug="private-status-debug")
    payload = json.dumps(asyncio.run(client.overview()))
    assert '"bluetoothHosts"' not in payload
    assert '"session"' not in payload
    assert '"debug"' not in payload
    assert "private-" not in payload
