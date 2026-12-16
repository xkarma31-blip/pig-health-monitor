"""Tests for the bridge's status mapping (Task 11 companion fix).

The previous version of this file asserted against inline copies of the
mapping logic instead of the shipped function, so it could not catch a
regression in ``mqtt_bridge.handle_status`` - and its bare pytest-style
functions were never collected by the unittest runner at all.

These tests call the real function with the PocketBase HTTP layer mocked,
so they exercise the shipped mapping end to end.
"""

import json
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.environ.get(
    "PIGPULSE_BRIDGE_DIR",
    os.path.join(os.path.dirname(__file__), '..'),
))

import mqtt_bridge  # noqa: E402


class _FakeResponse:
    """Minimal stand-in for requests.Response."""

    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}

    def json(self):
        return self._payload


class HandleStatusTests(unittest.TestCase):
    """handle_status must map the incoming online flag onto the PB status."""

    def setUp(self):
        self.patched = []

    def _run(self, data, records=None):
        """Call handle_status with the HTTP layer mocked out."""
        records = records if records is not None else [{"id": "rec1"}]
        calls = {"patch": [], "create": []}

        def fake_get(url, **kwargs):
            return _FakeResponse(200, {"items": records})

        def fake_patch(url, **kwargs):
            calls["patch"].append((url, kwargs.get("json")))
            return _FakeResponse(200, {})

        def fake_create(collection, payload):
            calls["create"].append((collection, payload))
            return {"id": "new"}

        # Stub the auth header lookup so the test never touches the network.
        fake_headers = lambda: {"Authorization": "test-token"}

        with mock.patch.object(mqtt_bridge.requests, "get", fake_get), \
             mock.patch.object(mqtt_bridge.requests, "patch", fake_patch), \
             mock.patch.object(mqtt_bridge.pb, "create_record", fake_create), \
             mock.patch.object(mqtt_bridge.pb, "_get_headers", fake_headers):
            mqtt_bridge.handle_status("s3-mic-01", data)

        return calls

    def test_online_true_maps_to_status_online(self):
        data = {
            "online": True,
            "batteryPct": 88,
            "batteryV": 3.98,
            "wifiRssi": -68,
            "uptime": 120,
        }
        calls = self._run(data)

        self.assertTrue(calls["patch"], "the device record was not updated")
        _, patched = calls["patch"][0]
        self.assertEqual(
            patched.get("status"), "online",
            f"Expected status='online' when online=True, got {patched.get('status')}",
        )
        self.assertEqual(patched.get("deviceId"), "s3-mic-01")

    def test_online_false_maps_to_status_offline(self):
        data = {
            "online": False,
            "batteryPct": 88,
            "batteryV": 3.98,
            "wifiRssi": -68,
            "uptime": 120,
        }
        calls = self._run(data)

        _, patched = calls["patch"][0]
        self.assertEqual(
            patched.get("status"), "offline",
            f"Expected status='offline' when online=False, got {patched.get('status')}",
        )

    def test_absent_online_key_preserves_existing_status(self):
        """No online flag -> status must not be invented."""
        data = {
            "batteryPct": 88,
            "batteryV": 3.98,
            "wifiRssi": -68,
            "uptime": 120,
        }
        calls = self._run(data)

        _, patched = calls["patch"][0]
        self.assertNotIn(
            "status", patched,
            "status was overwritten even though the payload had no online key",
        )

    def test_missing_device_record_creates_one(self):
        """A device the bridge has never seen gets a record."""
        data = {"online": True}
        calls = self._run(data, records=[])

        self.assertTrue(calls["create"], "no device record was created")
        collection, payload = calls["create"][0]
        self.assertEqual(collection, "devices")
        self.assertEqual(payload.get("status"), "online")
        self.assertEqual(payload.get("name"), "Device s3-mic-01")

    def test_http_failure_is_swallowed(self):
        """A PocketBase outage must not crash the bridge's MQTT callback."""
        def boom(*args, **kwargs):
            raise OSError("pocketbase is down")

        with mock.patch.object(mqtt_bridge.requests, "get", boom), \
             mock.patch.object(mqtt_bridge.pb, "_get_headers", lambda: {}):
            # Must not raise.
            mqtt_bridge.handle_status("s3-mic-01", {"online": True})


if __name__ == "__main__":
    unittest.main()
