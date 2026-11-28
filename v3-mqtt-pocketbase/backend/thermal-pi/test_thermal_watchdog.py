#!/usr/bin/env python3
"""Regression tests for the local thermal watchdog."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


MODULE_PATH = Path(__file__).with_name("thermal_watchdog.py")
SPEC = importlib.util.spec_from_file_location("thermal_watchdog", MODULE_PATH)
assert SPEC and SPEC.loader
watchdog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(watchdog)


HEALTHY = """PigPulse Raspberry Pi 4B MLX90640 Thermal
Sensor ready: yes
Frame valid: yes
Frame count: 123
Measured FPS: 1.97
Frame age s: 0.5
Last error: None
"""


class ThermalWatchdogTests(unittest.TestCase):
    def inspect(self, data, health):
        with patch.object(watchdog, "fetch_data", return_value=(data, None)), patch.object(
            watchdog, "fetch_health", return_value=(health, None)
        ):
            return watchdog.inspect()

    def test_healthy_payload_is_ok(self):
        result = self.inspect({"ok": True, "pixels": [1]}, HEALTHY)
        self.assertEqual(result["status"], "OK")
        self.assertTrue(result["sensor_ok"])
        self.assertTrue(result["frame_valid"])
        self.assertEqual(result["frame_age_s"], 0.5)
        self.assertEqual(result["fps"], 1.97)
        self.assertEqual(result["frame_count"], 123)

    def test_data_ok_false_is_stall(self):
        result = self.inspect({"ok": False, "error": "sensor failed"}, HEALTHY)
        self.assertEqual(result["status"], "STALL")

    def test_invalid_frame_is_stall(self):
        health = HEALTHY.replace("Frame valid: yes", "Frame valid: no")
        result = self.inspect({"ok": True}, health)
        self.assertEqual(result["status"], "STALL")
        self.assertFalse(result["frame_valid"])

    def test_stale_frame_is_stall(self):
        health = HEALTHY.replace("Frame age s: 0.5", "Frame age s: 120.1")
        result = self.inspect({"ok": True}, health)
        self.assertEqual(result["status"], "STALL")

    def test_unavailable_frame_age_is_stall_without_nonstandard_json(self):
        health = HEALTHY.replace("Frame age s: 0.5", "Frame age s: inf")
        result = self.inspect({"ok": True}, health)
        self.assertEqual(result["status"], "STALL")
        self.assertIsNone(result["frame_age_s"])
        json.dumps(result, allow_nan=False)

    def test_service_failure_is_stall(self):
        with patch.object(
            watchdog, "fetch_data", return_value=({}, "connection refused")
        ), patch.object(watchdog, "fetch_health", return_value=("", "connection refused")):
            result = watchdog.inspect()
        self.assertEqual(result["status"], "STALL")
        self.assertIn("unreachable", result["detail"])

    def test_status_write_is_atomic_and_valid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = Path(tmp) / "thermal-status.json"
            with patch.object(watchdog, "STATUS", status):
                watchdog.write_status({"status": "OK", "frame_age_s": 0.5})
            self.assertEqual(json.loads(status.read_text())["status"], "OK")
            self.assertFalse(status.with_suffix(".json.tmp").exists())

    def test_log_rotates_at_one_megabyte(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "thermal-watchdog.log"
            with patch.object(watchdog, "LOG", log):
                log.write_text("x" * watchdog.LOG_MAX_BYTES)
                watchdog.write_log("new run")
            self.assertEqual(log.read_text(), "new run\n")
            self.assertEqual(
                log.with_suffix(log.suffix + ".1").stat().st_size,
                watchdog.LOG_MAX_BYTES,
            )

    def test_main_never_raises_when_inspection_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = Path(tmp) / "thermal-status.json"
            log = Path(tmp) / "thermal-watchdog.log"
            with patch.object(watchdog, "STATUS", status), patch.object(
                watchdog, "LOG", log
            ), patch.object(
                watchdog, "inspect", side_effect=RuntimeError("boom")
            ):
                self.assertEqual(watchdog.main(), 0)
            self.assertEqual(json.loads(status.read_text())["status"], "STALL")
            self.assertIn("watchdog inspection failed", log.read_text())


if __name__ == "__main__":
    unittest.main()
