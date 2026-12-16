#!/usr/bin/env python3
"""Re-score every December thermal alert with the occupancy alarm gate.

Each THERMAL_EVIDENCE alert stores the exact 32x24 frame that caused it as
768 base64 bytes, encoded as `byte = floor((C - 20) * 12.75)` (see
thermal_publish._evidence_from_frame). 29,993 of the 30,616 December alerts
carry one, so the production alert stream can be replayed through the new
authority without the Pi, without the sensor and without guessing.

Read-only on the PocketBase mirror. Prints the before/after table that
Chapter 4 needs.
"""
from __future__ import annotations

import base64
import bisect
import collections
import datetime
import json
import sqlite3
import sys

sys.path.insert(0, "/home/solrahk/pig-health-monitor/v3-mqtt-pocketbase/"
                   "backend/thermal-pi")

import thermal_alarm_gate as gate  # noqa: E402

DB = ("/home/solrahk/pig-health-monitor/v3-mqtt-pocketbase/deploy/"
      "pocketbase/bin/pb_data/data.db")
TZ = datetime.timezone(datetime.timedelta(hours=8))
WINDOW_START = 1796054400  # 2026-12-01 00:00 +08


def ambient_series(con):
    rows = con.execute(
        "select timestamp, ambient from telemetry "
        "where deviceId='pi-thermal-01' and ambient > 0 and ambient < 60 "
        "order by timestamp")
    ts, vals = [], []
    for t, a in rows:
        ts.append(int(t))
        vals.append(float(a))
    return ts, vals


def nearest(ts, vals, at):
    i = bisect.bisect_left(ts, at)
    if i <= 0:
        return vals[0]
    if i >= len(ts):
        return vals[-1]
    return vals[i - 1]


def decode(frame_b64):
    raw = base64.b64decode(frame_b64)
    if len(raw) != 768:
        return None
    return [b / 12.75 + 20.0 for b in raw]


def main():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    ts, vals = ambient_series(con)
    print(f"ambient series: {len(ts)} points")

    rows = con.execute(
        "select timestamp, thermalFrameB64, thermalCenterC, thermalMaxC, "
        "message from alerts where type='THERMAL_EVIDENCE' "
        "and timestamp >= ? order by timestamp", (WINDOW_START,)).fetchall()
    print(f"thermal alerts in window: {len(rows)}")

    old = collections.Counter()
    new = collections.Counter()
    per_day = collections.defaultdict(
        lambda: {"alerts": 0, "still": 0, "empty": 0, "sun": 0})
    peaks = []
    measured = 0
    no_frame = 0
    for stamp, frame_b64, center, mx, message in rows:
        stamp = int(stamp)
        day = datetime.datetime.fromtimestamp(
            stamp, TZ).strftime("%Y-%m-%d")
        verdict_old = "HYPERTHERMIA" if "HYPERTHERMIA" in (message or "") \
            else "FEVER"
        old[verdict_old] += 1
        per_day[day]["alerts"] += 1

        pixels = decode(frame_b64 or "")
        if pixels is None:
            no_frame += 1
            continue
        measured += 1
        st = {"pixels": pixels, "ambient": nearest(ts, vals, stamp),
              "verdict": verdict_old, "alerts": 0}
        gate.apply_to_stats(st)
        new[st["verdict"]] += 1
        if st["alerts"]:
            per_day[day]["still"] += 1
            peaks.append(st["animalPeakC"])
        if st["occupancyState"] == "EMPTY_PEN":
            per_day[day]["empty"] += 1
        if st.get("sunLoad"):
            per_day[day]["sun"] += 1

    total_old = sum(old.values())
    total_new = new["FEVER"] + new["HYPERTHERMIA"]
    print(f"\nframes rescored: {measured} ({no_frame} alerts had no frame)")
    print(f"old verdicts: {dict(old)}")
    print(f"new verdicts: {dict(new)}")
    print(f"would still alert: {total_new} of {measured} frames "
          f"({100.0 * total_new / max(measured, 1):.2f}%)")
    if peaks:
        peaks.sort()
        print(f"surviving animal peaks: min {peaks[0]:.1f} C, "
              f"median {peaks[len(peaks) // 2]:.1f} C, max {peaks[-1]:.1f} C")
    empties = new["EMPTY_PEN"]
    print(f"empty pen (was alerting): {empties} "
          f"({100.0 * empties / max(measured, 1):.1f}%)")
    sun = sum(d["sun"] for d in per_day.values())
    print(f"sun-load frames: {sun} ({100.0 * sun / max(measured, 1):.1f}%)")

    print("\nper day (alerts -> still alerting, empty pen):")
    for day in sorted(per_day):
        d = per_day[day]
        print(f"  {day}  {d['alerts']:>5} -> {d['still']:>4}   "
              f"empty {d['empty']:>5}  sun {d['sun']:>4}")

    out = {
        "source": DB,
        "window_start": "2026-12-01T00:00+08",
        "thermal_alerts": len(rows),
        "frames_rescored": measured,
        "alerts_without_frame": no_frame,
        "old_verdicts": dict(old),
        "new_verdicts": dict(new),
        "old_alerting": total_old,
        "new_alerting": total_new,
        "reduction_pct": round(100.0 * (total_old - total_new) / total_old, 2),
        "empty_pen_pct": round(100.0 * empties / max(measured, 1), 1),
        "sun_load_pct": round(100.0 * sun / max(measured, 1), 1),
        "per_day": {k: dict(v) for k, v in sorted(per_day.items())},
    }
    path = "/home/solrahk/Documents/PigPulse_Chapter4_Final/RESCORE_20261216.json"
    with open(path, "w") as fh:
        json.dump(out, fh, indent=2)
    print(f"\nwrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
