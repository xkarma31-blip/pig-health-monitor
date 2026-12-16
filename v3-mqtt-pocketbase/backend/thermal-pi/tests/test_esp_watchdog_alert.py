"""Regression tests for the ESP watchdog alert path.

The deployed watchdog logged 57 ONLINE<->OFFLINE transitions and published
zero alerts. The reason was a ``NameError`` inside ``_publish_alert``: the
frame helper was referenced before it existed, so every publish attempt
raised before ``mosquitto_pub`` was ever invoked.

These tests drive the real code and assert that:

* the alert path never raises, whatever the camera does;
* the published MQTT payload is the one we expect;
* the alert is still published when the camera snapshot fails.

The script under test can be redirected with ``PIGPULSE_ESP_WATCHDOG_SCRIPT``
so the same suite can be run against a pre-fix copy (RED check).
"""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import types
import unittest


HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = pathlib.Path(
    os.environ.get(
        "PIGPULSE_ESP_WATCHDOG_SCRIPT",
        str(HERE.parent / "esp_watchdog.py"),
    )
)


def _load_watchdog():
    """Import esp_watchdog.py from an explicit path."""
    spec = importlib.util.spec_from_file_location("esp_watchdog_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class _FakeRunner:
    """Capture the argv handed to mosquitto_pub."""

    def __init__(self, returncode: int = 0):
        self.returncode = returncode
        self.calls = []

    def __call__(self, argv):
        self.calls.append(argv)
        return subprocess.CompletedProcess(argv, self.returncode, "", "")


class EspWatchdogAlertPathTests(unittest.TestCase):
    """The alert path must publish or fail cleanly - never raise."""

    def setUp(self):
        self.mod = _load_watchdog()
        self.runner = _FakeRunner()
        self.wd = self.mod.EspWatchdog(
            state_path=str(HERE / "_unused.state"),
            runner=self.runner,
            now_ms=lambda: 1_700_000_000_000,
        )

    def _published_payload(self):
        self.assertTrue(self.runner.calls, "the watchdog published nothing")
        argv = self.runner.calls[-1]
        payload = json.loads(argv[argv.index("-m") + 1])
        return argv, payload

    def test_offline_alert_publishes_without_raising(self):
        """The historic NameError lived exactly here."""
        ok = self.wd._publish_alert("OFFLINE")
        self.assertTrue(ok, "the OFFLINE alert was not published")

        argv, payload = self._published_payload()
        self.assertEqual(argv[argv.index("-t") + 1], self.mod.ALERT_TOPIC)
        self.assertEqual(payload["type"], "MIC_DISCONNECTED")
        self.assertEqual(payload["severity"], "CRITICAL")
        self.assertEqual(payload["deviceId"], self.mod.DEVICE_ID)
        self.assertEqual(payload["timestamp"], 1_700_000_000_000)

    def test_recovered_alert_publishes_without_raising(self):
        ok = self.wd._publish_alert("ONLINE")
        self.assertTrue(ok, "the recovery alert was not published")

        _, payload = self._published_payload()
        self.assertEqual(payload["type"], "MIC_RECOVERED")
        self.assertEqual(payload["severity"], "INFO")

    def test_camera_failure_never_blocks_the_alert(self):
        """A missing camera must not swallow the MIC alert."""
        original = self.mod._capture_frame
        self.mod._capture_frame = lambda: (_ for _ in ()).throw(
            RuntimeError("camera exploded")
        )
        try:
            ok = self.wd._publish_alert("OFFLINE")
        finally:
            self.mod._capture_frame = original

        self.assertTrue(ok, "a camera failure blocked the alert")
        _, payload = self._published_payload()
        self.assertNotIn("frame", payload)

    def test_frame_is_attached_when_the_camera_answers(self):
        original = self.mod._capture_frame
        self.mod._capture_frame = lambda: "data:image/jpeg;base64,QUJD"
        try:
            self.wd._publish_alert("OFFLINE")
        finally:
            self.mod._capture_frame = original

        _, payload = self._published_payload()
        self.assertEqual(payload["frame"], "data:image/jpeg;base64,QUJD")

    def test_publish_failure_is_reported_not_raised(self):
        self.runner.returncode = 1
        ok = self.wd._publish_alert("OFFLINE")
        self.assertFalse(ok, "a failed publish was reported as success")

    def test_capture_frame_helper_exists_in_module(self):
        """A NameError means the helper was called but never defined."""
        self.assertTrue(
            hasattr(self.mod, "_capture_frame"),
            "esp_watchdog defines no _capture_frame helper - "
            "the alert path would raise NameError",
        )
        self.assertTrue(callable(self.mod._capture_frame))

    def test_alert_path_never_raises_for_any_state(self):
        """Sweep every state string the watchdog can hold."""
        for state in ("OFFLINE", "ONLINE", "UNKNOWN", "", "weird"):
            with self.subTest(state=state):
                try:
                    self.wd._publish_alert(state)
                except Exception as exc:  # pragma: no cover - the failure path
                    self.fail(
                        f"_publish_alert({state!r}) raised "
                        f"{type(exc).__name__}: {exc}"
                    )


if __name__ == "__main__":
    unittest.main()
