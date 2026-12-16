#!/usr/bin/env python3
"""Watchdog for the on-device cough classifier's live audit trail.

Why this exists (measured 2026-11-24):
  26,567 windows were scored over 3.2 days, but one gap lasted 34.06 h while
  the Pi was UP (soak DB: 360 samples/h) and the mic was UP (~3,590 telemetry
  rows/h). The classifier is gated by /run/pigpulse/audio-ok, so when the gate
  fails the service never starts and nothing alerts. This watchdog closes that
  blind spot.

Never connects to TCP :9090 (single client; that would evict the live stream).
It reads the loopback /esp/status endpoint and the JSONL audit trail only.
"""
from __future__ import annotations

import json
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

WINDOWS_LOG = Path("/home/pigpulse/cough/windows.jsonl")
STATUS_URL = "https://127.0.0.1:8080/esp/status"
STATE = Path("/home/pigpulse/.local/state/pigpulse/cough-watchdog.state")
ALERT_TOPIC = "pig/s3-mic-01/alerts"
DEVICE_ID = "s3-mic-01"

STALE_S = 600.0          # no new scored window for 10 min = stalled
ALERT_COOLDOWN_S = 900.0  # repeat alert at most every 15 min
RESTART_COOLDOWN_S = 900.0

OK = "OK"
STALLED = "STALLED"
MIC_DOWN = "MIC_DOWN"


def last_window_ts() -> float | None:
    """Newest valid timestamp in the audit trail, tolerating bad lines."""
    try:
        with WINDOWS_LOG.open("rb") as f:
            # 64 KiB covers ~900 windows; more than enough for a 10 min check.
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            lines = f.read().splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            rec = json.loads(line)
            ts = float(rec["ts"])
            if ts > 0:
                return ts
        except (ValueError, KeyError, TypeError):
            continue
    return None


def mic_connected() -> bool:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(STATUS_URL, timeout=5, context=ctx) as r:
            return bool(json.loads(r.read())["connected"])
    except Exception:
        return False


def read_state() -> dict[str, Any]:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def write_state(state: dict[str, Any]) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, separators=(",", ":")))
        tmp.replace(STATE)
    except OSError:
        pass


def publish(alert_type: str, message: str) -> None:
    payload = {
        "deviceId": DEVICE_ID,
        "type": alert_type,
        "severity": "CRITICAL" if alert_type != "COUGH_RECOVERED" else "INFO",
        "message": message,
        "timestamp": int(time.time() * 1000),
    }
    try:
        subprocess.run(
            ["/usr/bin/mosquitto_pub", "-h", "127.0.0.1",
             "-t", ALERT_TOPIC, "-m", json.dumps(payload, separators=(",", ":"))],
            timeout=10, check=False, capture_output=True,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def systemctl(action: str, unit: str) -> None:
    try:
        subprocess.run(["/usr/bin/systemctl", action, unit],
                       timeout=30, check=False, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


def main() -> int:
    now = time.time()
    state = read_state()
    ts = last_window_ts()
    if ts is None:
        # No audit trail yet: do not alert on a brand-new install.
        print(json.dumps({"status": "NO_LOG", "ts": None}))
        return 0

    age = now - ts
    previous = state.get("status", OK)
    if age <= STALE_S:
        if previous != OK:
            # Recovery is announced once and immediately: the user needs the
            # all-clear now, not after the incident cooldown.
            state.update(status=OK, alert_status=None)
            write_state(state)
            publish("COUGH_RECOVERED", f"cough classifier live again (last window {age:.0f}s old)")
        print(json.dumps({"status": OK, "age_s": round(age, 1)}))
        return 0

    connected = mic_connected()
    status = MIC_DOWN if not connected else STALLED
    last_alert = float(state.get("last_alert", 0) or 0)
    last_restart = float(state.get("last_restart", 0) or 0)

    # State written by a build without incident tracking: the recorded status
    # was already announced (it carries last_alert), so adopt it as the
    # announced status of the running incident instead of re-alerting once
    # right after the upgrade.
    if "alert_status" not in state and previous in (STALLED, MIC_DOWN):
        state["alert_status"] = previous
    alert_status = state.get("alert_status")

    if connected and now - last_restart >= RESTART_COOLDOWN_S:
        # Re-run the gate so /run/pigpulse/audio-ok is re-evaluated, then
        # kick the classifier (ConditionPathExists is checked at start).
        systemctl("restart", "pigpulse-audio-gate.service")
        systemctl("restart", "pigpulse-cough.service")
        state["last_restart"] = now

    state["status"] = status
    state["last_age_s"] = round(age, 1)

    # ONE incident -> ONE CRITICAL announcement. The fault character may flip
    # between STALLED and MIC_DOWN while the same outage lasts; a flip is
    # re-announced only after ALERT_COOLDOWN_S.
    # Measured 2026-11-28/29: the old gate `previous != status or now -
    # last_alert >= ALERT_COOLDOWN_S` turned a single 10 h outage into 38
    # PocketBase rows (~15.8 min apart) and 38 phone notifications.
    if status != alert_status and now - last_alert >= ALERT_COOLDOWN_S:
        if connected:
            msg = (f"cough classifier STALLED: no window for {age / 60:.0f} min "
                   "while mic is connected - attempted gate+classifier restart")
        else:
            msg = (f"cough classifier OFFLINE: no window for {age / 60:.0f} min "
                   "and ESP mic is disconnected - physical check needed")
        state["last_alert"] = now
        state["alert_status"] = status
        # Persist BEFORE publishing: if the publish fails, the next tick must
        # not re-announce the very same fault.
        write_state(state)
        publish("COUGH_CLASSIFIER_STALLED", msg)
    else:
        write_state(state)

    print(json.dumps({"status": status, "age_s": round(age, 1),
                      "mic_connected": connected}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
