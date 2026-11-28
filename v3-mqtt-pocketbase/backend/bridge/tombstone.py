#!/usr/bin/env python3
"""PigPulse v3 — tombstone + offline reconciliation for the edge bridge.

Why this exists (2026-11-25 / 2026-11-26 findings):
  * A device that stops reporting for a long time is indistinguishable from a
    device that never reported at all. The hygiene guard rejects a telemetry
    payload stored as value=0, but it does nothing for a device with NO
    telemetry packet ever arriving.
  * MQTT Last Will and the broker's keepalive can declare a device "offline",
    but that only tells us the connection is gone. It does not tell us WHEN
    the device stopped reporting, whether it rebooted, or whether the bridge
    every saw a real reading.
  * A retained status topic helps a late subscriber, but the subscriber still
    cannot distinguish "online now" from "was online until T and then died".

The fix is a three-clock model (nuLAB design): keep "measuredAt", "receivedAt"
and "lastSeen" strictly separate, and emit a tombstone — a synthetic device
record with status="offline", downSince, lastSeen and lastUptime — only after a
device has been silent for longer than the grace period. That is the smallest
change that makes a dead pig visibly dead instead of "online, no data yet".

Contract (fail-closed, stdlib only, no MQTT dependency):
  * A device is tombstoned only after offline_grace seconds of silence.
  * observe() is called on every status/LWT and every telemetry receipt.
  * build_tombstone() never raises; it returns a dict ready to write to the
    devices collection or a tombstone/capstone log.
  * Uptime is a monotonic-ish sentinel; a DECREASING uptime value means the
    device rebooted within the grace window (SocketXP pattern).
"""

import time

# Seconds of silence before "offline" is promoted to a tombstone.
OFFLINE_GRACE = 120

# A tombstone is itself a status-style record: keep the envelope identical to
# the devices row so the app needs no new field handling.
TOMBSTONE_STATUS = "offline"


def _now_fallback(now):
    """Accept an epoch-seconds number, or fall back to the wall clock."""
    if now is None:
        return int(time.time())
    if isinstance(now, (int, float)):
        return int(now)
    if hasattr(now, "timestamp"):
        return int(now.timestamp())
    raise TypeError("now must be epoch seconds or a datetime")


class TombstoneRegistry:
    """Process-local, in-memory tombstone state per device."""

    def __init__(self, offline_grace=OFFLINE_GRACE):
        self.offline_grace = offline_grace
        # device_id -> {"last_seen": int, "last_uptime": float|None,
        #               "down_since": int|None, "seen": int}
        self._devices = {}

    # -- public API -----------------------------------------------------

    def observe(self, device_id, uptime=None, now=None):
        """Record one signal from a device (status/LWT or telemetry receipt).

        A telemetry receipt is a signal just like a status/LWT message: it
        says the device woke, sampled, and spoke. It resets the silence clock.
        This is the whole point of the tombstone layer — a device that reports
        again within the grace window is NOT tombstoned.
        """
        now = _now_fallback(now)
        rec = self._devices.setdefault(
            device_id, {
                "last_seen": now,
                "last_uptime": uptime,
                "down_since": None,
                "seen": 0,
            },
        )
        rec["last_seen"] = now
        rec["seen"] += 1

        # A device that was silent and has now spoken is no longer tombstoned.
        if rec["down_since"] is not None:
            rec["down_since"] = None

        if uptime is None:
            return

        old_uptime = rec["last_uptime"]
        if old_uptime is None:
            rec["last_uptime"] = uptime
        elif uptime < old_uptime:
            # Lower uptime => the device rebooted (SocketXP pattern).
            rec["last_uptime"] = uptime

    def tombstoned(self, device_id, now=None):
        """True when the device has been silent >= offline_grace seconds."""
        rec = self._devices.get(device_id)
        if rec is None:
            return False
        now = _now_fallback(now)
        if now - rec["last_seen"] >= self.offline_grace:
            if rec["down_since"] is None:
                rec["down_since"] = now
            return True
        return False

    def is_online(self, device_id, now=None):
        """True while the device has signaled within the grace window."""
        return not self.tombstoned(device_id, now=now)

    def last_seen(self, device_id):
        """Epoch seconds of the last signal from this device, or None.

        None means "never heard from" — the caller needs that distinction:
        a device we never heard from must not be presented as online.
        """
        rec = self._devices.get(device_id)
        return None if rec is None else rec["last_seen"]

    def build_tombstone(self, device_id, now=None):
        """Return the synthetic offline record — the tombstone itself."""
        now = _now_fallback(now)
        rec = self._devices.get(device_id)
        if rec is None:
            return {
                "deviceId": device_id,
                "status": TOMBSTONE_STATUS,
                "lastSeen": now,
                "downSince": now,
                "reason": "never-reported",
                "lastUptime": None,
            }
        down_since = rec.get("down_since") or now
        return {
            "deviceId": device_id,
            "status": TOMBSTONE_STATUS,
            "lastSeen": rec["last_seen"],
            "downSince": down_since,
            "reason": "offline-after-grace",
            "lastUptime": rec.get("last_uptime"),
        }


# Module-level singleton so the edge bridge can use it without plumbing it
# through every call site.
_REGISTRY = None


def registry():
    """Return the shared TombstoneRegistry for the current bridge process."""
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = TombstoneRegistry()
    return _REGISTRY


def record_device_status(device_id, uptime=None, now=None):
    """Convenience: register one signal on the shared registry."""
    return registry().observe(device_id, uptime, now)
