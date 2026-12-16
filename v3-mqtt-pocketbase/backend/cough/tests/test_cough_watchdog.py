#!/usr/bin/env python3
"""Regression tests for cough_watchdog.py - no broker, no hardware.

Measured 2026-11-28/29 on the real Pi: one 10 h classifier outage produced
38 CRITICAL COUGH_CLASSIFIER_STALLED rows in PocketBase, ~15.8 min apart,
because the alert gate was

    previous != status or now - last_alert >= ALERT_COOLDOWN_S

so every status flip bypassed the cooldown and an unchanged incident was
re-announced on every cooldown expiry. The phone turns each of those rows into
a local notification, so the user got spammed about a fault they already knew.

    cd backend/cough/tests && python3 -m unittest test_cough_watchdog -v
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import cough_watchdog as cw  # noqa: E402

NOW = 1_795_907_000.0


class CoughWatchdogAlertTests(unittest.TestCase):

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="coughwd-"))
        self.log = self.tmp / "windows.jsonl"
        self.state = self.tmp / "cough-watchdog.state"
        self.published: list[tuple[str, str]] = []
        self.restarts: list[tuple[str, str]] = []
        self.clock = [NOW]
        self.connected = True

        self._orig = (cw.WINDOWS_LOG, cw.STATE, cw.publish, cw.systemctl,
                      cw.mic_connected)
        cw.WINDOWS_LOG = self.log
        cw.STATE = self.state
        cw.publish = self._publish
        cw.systemctl = self._systemctl
        cw.mic_connected = lambda: self.connected

        self._time_patch = mock.patch.object(cw.time, "time", lambda: self.clock[0])
        self._time_patch.start()

    def tearDown(self):
        self._time_patch.stop()
        (cw.WINDOWS_LOG, cw.STATE, cw.publish, cw.systemctl,
         cw.mic_connected) = self._orig

    # -- helpers ---------------------------------------------------------
    def _publish(self, alert_type: str, message: str) -> None:
        self.published.append((alert_type, message))

    def _systemctl(self, action: str, unit: str) -> None:
        self.restarts.append((action, unit))

    def _write_window(self, ts: float) -> None:
        self.log.write_text(json.dumps({"ts": ts, "p": 0.1}) + "\n",
                            encoding="utf-8")

    def _stale_window(self) -> None:
        self._write_window(self.clock[0] - 3600.0)

    def _fresh_window(self) -> None:
        self._write_window(self.clock[0] - 10.0)

    def _run(self) -> int:
        return cw.main()

    def _types(self) -> list[str]:
        return [t for t, _ in self.published]

    # -- tests -----------------------------------------------------------
    def test_status_flip_does_not_bypass_the_cooldown(self):
        """A STALLED -> MIC_DOWN flip inside the cooldown must stay silent."""
        self._stale_window()
        self._run()
        self.assertEqual(len(self.published), 1, "first incident not announced")
        self.assertEqual(self._types(), ["COUGH_CLASSIFIER_STALLED"])

        self.connected = False
        self.clock[0] += 60
        self._run()
        self.assertEqual(
            len(self.published), 1,
            "a status flip bypassed ALERT_COOLDOWN_S and re-alerted")

    def test_unchanged_incident_is_not_readded_every_cooldown(self):
        """One incident must not produce a CRITICAL row every 15 minutes."""
        self._stale_window()
        self._run()
        self.assertEqual(len(self.published), 1)

        for _ in range(5):
            self.clock[0] += 960.0        # past ALERT_COOLDOWN_S each time
            self._run()
        self.assertEqual(
            len(self.published), 1,
            f"unchanged incident re-alerted {len(self.published) - 1} time(s)")

    def test_new_incident_after_the_cooldown_is_announced(self):
        """De-duplication must not silence a genuinely new incident."""
        self._stale_window()
        self._run()
        self.assertEqual(len(self.published), 1)

        self.clock[0] += cw.ALERT_COOLDOWN_S + 1
        self.connected = False          # STALLED -> MIC_DOWN
        self._run()
        self.assertEqual(
            len(self.published), 2,
            "a new incident after the cooldown was swallowed")

    def test_state_is_persisted_before_publishing(self):
        """The incident must be recorded before the publish, not after."""
        seen: dict = {}

        def spy(alert_type: str, message: str) -> None:
            seen["state"] = json.loads(self.state.read_text(encoding="utf-8"))
            self.published.append((alert_type, message))

        cw.publish = spy
        self._stale_window()
        self._run()
        self.assertIn("state", seen, "publish happened before the state write")
        self.assertAlmostEqual(seen["state"]["last_alert"], self.clock[0], places=3)
        self.assertEqual(seen["state"].get("alert_status"), cw.STALLED)

    def test_recovery_is_announced_once_for_an_announced_incident(self):
        self._stale_window()
        self._run()
        self.assertEqual(self._types(), ["COUGH_CLASSIFIER_STALLED"])

        self._fresh_window()
        self._run()
        self.assertEqual(self._types(),
                         ["COUGH_CLASSIFIER_STALLED", "COUGH_RECOVERED"])

        self._run()
        self.assertEqual(len(self.published), 2,
                         "recovery was announced more than once")

    def test_no_recovery_alert_when_nothing_was_announced(self):
        """A healthy classifier must not emit a recovery nobody asked for."""
        self._fresh_window()
        self._run()
        self.assertEqual(self.published, [])

    def test_recovery_does_not_reopen_the_incident(self):
        """After a recovery, a fresh incident is announced again."""
        self._stale_window()
        self._run()
        self._fresh_window()
        self._run()
        self.assertEqual(len(self.published), 2)

        self.clock[0] += cw.ALERT_COOLDOWN_S + 1
        self._stale_window()
        self._run()
        self.assertEqual(
            len(self.published), 3,
            "a new incident after a recovery was swallowed")


if __name__ == "__main__":
    unittest.main()
