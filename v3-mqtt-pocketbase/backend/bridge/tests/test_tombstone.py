"""Fail-closed tombstone tests for the edge-bridge offline registry.

The tombstone registry (backend/bridge/tombstone.py) turns "a device is
silent" into a tombstone record that the dashboard can show as dead, instead
of silently showing "online, no data yet".

Run from the repository root:
    python3 -m unittest discover -s backend/bridge/tests -v
"""

import importlib.util
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "tombstone",
    Path(__file__).resolve().parents[1] / "tombstone.py",
)
_tomb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tomb)
TombstoneRegistry = _tomb.TombstoneRegistry
OFFLINE_GRACE = _tomb.OFFLINE_GRACE


def now_ts(days_from_now: float = 0):
    """Frozen UTC epoch seconds. days_from_now=0 is "today at 00:00". """
    import datetime as _dt
    base = _dt.datetime.now(_dt.timezone.utc)
    return int((base + _dt.timedelta(days=days_from_now)).timestamp())


def fresh():
    return TombstoneRegistry(offline_grace=OFFLINE_GRACE)


class TestNewDevice(unittest.TestCase):
    def test_untouched_device_is_not_tombstoned(self):
        reg = fresh()
        self.assertFalse(reg.tombstoned("pi-1"))


class TestObserveAndGrace(unittest.TestCase):
    def test_signals_reset_grace(self):
        reg = fresh()
        reg.observe("pi-1", uptime=100, now=0)
        # 12 h of silence is beyond the 120 s grace window.
        self.assertTrue(reg.tombstoned("pi-1", now=60 * 60 * 12))

    def test_signal_within_grace_clears_offline(self):
        reg = fresh()
        reg.observe("pi-1", uptime=100, now=0)
        # A telemetry receipt within the grace window resets the clock.
        reg.observe("pi-1", uptime=101, now=60)
        self.assertFalse(reg.tombstoned("pi-1", now=100))

    def test_signal_beyond_grace_still_tombstones(self):
        reg = fresh()
        reg.observe("pi-1", uptime=100, now=0)
        # A signal at 200 s resets the clock; the device still spoke.
        reg.observe("pi-1", uptime=101, now=200)
        # 150 s after the last signal — beyond the 120 s grace window.
        self.assertTrue(reg.tombstoned("pi-1", now=350))

    def test_lower_uptime_marks_reboot(self):
        reg = fresh()
        reg.observe("pi-1", uptime=100, now=0)
        reg.observe("pi-1", uptime=50, now=300)
        self.assertTrue(reg.tombstoned("pi-1", now=now_ts(days_from_now=5)))
        ts = reg.build_tombstone("pi-1", now=now_ts(days_from_now=5))
        # uptime dropped 100 -> 50: the tombstone must carry the rebooted sentinel
        self.assertEqual(ts["lastUptime"], 50)


class TestBuildTombstone(unittest.TestCase):
    def test_observable_tombstone_shape(self):
        reg = fresh()
        reg.observe("pi-1", uptime=42, now=now_ts())
        now = now_ts(days_from_now=0.5)
        ts = reg.build_tombstone("pi-1", now=now)
        self.assertEqual(ts["status"], "offline")
        self.assertEqual(ts["lastSeen"], reg._devices["pi-1"]["last_seen"])
        self.assertEqual(ts["reason"], "offline-after-grace")

    def test_never_reported_tombstone(self):
        reg = fresh()
        now = now_ts(days_from_now=0.5)
        ts = reg.build_tombstone("pi-1", now=now)
        self.assertEqual(ts["reason"], "never-reported")
        self.assertEqual(ts["lastUptime"], None)

    def test_missing_device_returns_none_cursor(self):
        reg = fresh()
        self.assertIsNone(reg._devices.get("no-such-device"))


if __name__ == "__main__":
    unittest.main()
