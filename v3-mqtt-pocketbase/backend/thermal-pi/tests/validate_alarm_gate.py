#!/usr/bin/env python3
"""Validate the occupancy alarm gate against saved real frames.

Not a unit test: it needs the 2026-11-24..11-30 frame corpus, which only the
laptop has. Run it after changing thresholds to see what the alert rate would
have been.

    python3 tests/validate_alarm_gate.py --frames /tmp/opencode/all_frames

It prints, for the same corpus:
  * what the old relative radiometry verdicts claimed (from the alerts export)
  * what the occupancy gate authorises
The difference is the alert storm this change removes.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import csv
import gzip
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import thermal_alarm_gate as gate  # noqa: E402

AMB_SOURCES = [
    "/home/solrahk/Documents/PigPulse_Chapter4_Data/thermal_telemetry.csv",
    "/home/solrahk/Documents/PigPulse_Week2_Data/thermal_telemetry.csv",
]
INDEX_SOURCES = [
    "/home/solrahk/Documents/PigPulse_Chapter4_Data/index.jsonl",
    "/home/solrahk/Documents/PigPulse_Week2_Data/index.jsonl",
]


def load_ambient() -> tuple[list[int], list[float]]:
    amb: dict[int, float] = {}
    for path in AMB_SOURCES:
        if not os.path.exists(path):
            continue
        with open(path, newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("deviceId") != "pi-thermal-01":
                    continue
                try:
                    ts = int(row["timestamp"])
                    ts = ts // 1000 if ts > 10 ** 12 else ts
                    amb[ts] = float(row["ambient"])
                except (TypeError, ValueError, KeyError):
                    continue
    keys = sorted(amb)
    return keys, [amb[k] for k in keys]


def build_lookup(keys, values):
    def at(ms: int) -> float:
        sec = ms / 1000
        i = bisect.bisect_left(keys, sec)
        if i <= 0:
            return values[0]
        if i >= len(keys):
            return values[-1]
        return values[i - 1]
    return at


def load_index() -> dict:
    index = {}
    for path in INDEX_SOURCES:
        if not os.path.exists(path):
            continue
        with open(path) as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                key = row["file"].replace("/", "_").replace(".csv.gz", "")
                index[key] = row
    return index


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default="/tmp/opencode/all_frames")
    ap.add_argument("--alerts-csv",
                    default="/tmp/opencode/alerts_new_20261216.csv")
    args = ap.parse_args()

    keys, values = load_ambient()
    if not keys:
        print("no ambient telemetry found", file=sys.stderr)
        return 2
    ambient_at = build_lookup(keys, values)
    index = load_index()

    verdicts = collections.Counter()
    states = collections.Counter()
    alerted = collections.Counter()
    analysed = 0

    for key, meta in index.items():
        path = os.path.join(args.frames, key + ".csv.gz")
        if not os.path.exists(path):
            continue
        try:
            with gzip.open(path, "rt") as fh:
                grid = [[float(x) for x in row] for row in csv.reader(fh)]
        except (OSError, ValueError):
            continue
        if len(grid) != 24 or len(grid[0]) != 32:
            continue
        pixels = [v for row in grid for v in row]
        ambient = ambient_at(meta["ts"])
        st = {"pixels": pixels, "ambient": ambient, "verdict": "UNKNOWN",
              "alerts": 0}
        gate.apply_to_stats(st)
        verdicts[st["verdict"]] += 1
        states[st["occupancyState"]] += 1
        if st["alerts"]:
            alerted[st["verdict"]] += 1
        analysed += 1

    print(f"frames analysed        {analysed}")
    print(f"occupancy              {dict(states)}")
    print(f"gate verdicts          {dict(verdicts)}")
    print(f"frames that would alert {sum(alerted.values())}  {dict(alerted)}")
    if analysed:
        for name, count in alerted.items():
            print(f"  {name:<14} {count:>5}  "
                  f"({100.0 * count / analysed:.2f}% of frames)")

    # Same-frame comparison: the corrected feature table already carries the
    # OLD relative verdict and the NEW occupancy verdict for the same files, so
    # this is the only honest before/after. The alerts export covers a
    # different date range and must not be differenced against it.
    candidates = [
        Path("/home/solrahk/Documents/Chapter4_VisualProof/"
             "frame_features_corrected.csv"),
        Path.home() / "Documents" / "Chapter4_VisualProof" /
        "frame_features_corrected.csv",
    ]
    corrected = next((p for p in candidates if p.exists()), candidates[0])
    if corrected.exists():
        old_counts = collections.Counter()
        new_counts = collections.Counter()
        flipped = 0
        paired = 0
        with open(corrected, newline="") as fh:
            for row in csv.DictReader(fh):
                old_v = row.get("verdict") or "?"
                new_v = row.get("corrected_verdict") or "?"
                old_counts[old_v] += 1
                new_counts[new_v] += 1
                paired += 1
                old_alarm = old_v in ("FEVER", "HYPERTHERMIA")
                new_alarm = new_v in ("FEVER", "HYPERTHERMIA")
                if old_alarm and not new_alarm:
                    flipped += 1
        print(f"\nsame-frame reference   {paired} frames "
              f"({corrected.name})")
        print(f"  old verdicts         {dict(old_counts)}")
        print(f"  new verdicts         {dict(new_counts)}")
        old_alarms = old_counts["FEVER"] + old_counts["HYPERTHERMIA"]
        new_alarms = new_counts["FEVER"] + new_counts["HYPERTHERMIA"]
        print(f"  alerting verdicts    {old_alarms} -> {new_alarms}")
        if old_alarms:
            print(f"  reduction            "
                  f"{100.0 * (old_alarms - new_alarms) / old_alarms:.1f}% "
                  f"({flipped} frames suppressed)")

    if os.path.exists(args.alerts_csv):
        old = collections.Counter()
        with open(args.alerts_csv, newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("type") == "THERMAL_EVIDENCE":
                    old[row.get("thermal_verdict") or "?"] += 1
        print(f"\nlive alerts 2026-12-01..16 (different period, context only): "
              f"{dict(old)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
