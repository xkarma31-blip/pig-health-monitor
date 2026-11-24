#!/usr/bin/env python3
"""CCTV + cough capture liveness for the Pi dashboard. LOCAL ONLY.

Why: the RTSP recorder has Restart=always, but a wedged ffmpeg can stay alive
while producing no new segments. Nothing alerted on that. This watchdog checks
file timestamps and writes a small JSON file that the dashboard polls.

It deliberately does NOT publish to pig/+/alerts (the Android app feed) —
infrastructure stalls belong on the Pi dashboard and in a local log.

Contract: /static/rec-status.json
  {"ts":..., "status":"OK|STALE|NO_SEGMENTS",
   "cctv_age_s":..., "segments":..., "disk_free_gb":...,
   "cough_age_s":..., "detail":"..."}
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

RECS = Path("/home/pigpulse/cctv/recs")
WINDOWS_LOG = Path("/home/pigpulse/cough/windows.jsonl")
STATUS = Path("/home/pigpulse/thermal-pi/static/rec-status.json")
LOG = Path("/home/pigpulse/.local/state/pigpulse/cctv-watchdog.log")

# Recorder writes one 15-minute segment; 20 min tolerates one late rotation.
CCTV_STALE_S = 1200.0
# Scored windows arrive every 5 s while the classifier is running.
COUGH_STALE_S = 600.0


def newest_age(paths) -> tuple[float | None, int]:
    newest = None
    count = 0
    for p in paths:
        try:
            m = p.stat().st_mtime
        except OSError:
            continue
        count += 1
        if newest is None or m > newest:
            newest = m
    return (time.time() - newest if newest is not None else None), count


def cough_age() -> float | None:
    try:
        with WINDOWS_LOG.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            lines = f.read().splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            ts = float(json.loads(line)["ts"])
            if ts > 0:
                return time.time() - ts
        except (ValueError, KeyError, TypeError):
            continue
    return None


def main() -> int:
    now = time.time()
    age, count = newest_age(RECS.glob("seg_*.mp4"))
    c_age = cough_age()

    if age is None:
        status, detail = "NO_SEGMENTS", "no CCTV segments found in " + str(RECS)
    elif age > CCTV_STALE_S:
        status = "STALE"
        detail = (f"CCTV recorder stalled: newest segment {age / 60:.0f} min old "
                  "(check pigpulse-rtsp-recorder / camera link)")
    else:
        status, detail = "OK", "CCTV recording normally"

    payload = {
        "ts": int(now),
        "status": status,
        "cctv_age_s": round(age, 1) if age is not None else None,
        "segments": count,
        "disk_free_gb": round(shutil.disk_usage(str(RECS)).free / 1e9, 1),
        "cough_age_s": round(c_age, 1) if c_age is not None else None,
        "detail": detail,
    }

    # Atomic replace: the dashboard never reads a half-written file.
    try:
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATUS.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, separators=(",", ":")))
        os.replace(tmp, STATUS)
    except OSError:
        pass

    # Local audit log; transitions only, no MQTT (no Android app alert).
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        last = ""
        if LOG.exists():
            lines = LOG.read_text(errors="replace").splitlines()
            if lines:
                last = json.loads(lines[-1]).get("status", "")
        if last != status:
            with LOG.open("a") as f:
                f.write(json.dumps({"ts": int(now), "status": status,
                                    "detail": detail}, separators=(",", ":")) + "\n")
    except (OSError, ValueError):
        pass

    print(json.dumps(payload, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
