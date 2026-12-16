#!/usr/bin/env python3
"""Recompute the Chapter 4 weekly windows from the PocketBase mirror.

The published `paper_window_stats.json` was computed from CSV exports that were
cut at 2026-11-30 and 2026-12-07, so the later windows saw almost no data:
`Evaluation Farm B` (Dec 7-14) recorded 67 telemetry rows and 0.1% uptime,
which was an artefact of the export date, not of the farm. The laptop mirror
now holds every synced row through 2026-12-16 10:23, so the same definitions
can be applied to the data that actually exists.

Definitions are copied from paper_window_stats.py so the numbers stay
comparable: a gap is > 60 s between consecutive thermal rows, uptime is
window minus summed gaps, and cough metrics come from COUGH alerts with p > 0.

Read-only. Writes PAPER_WINDOWS_20261216.json beside the chapter.
"""
from __future__ import annotations

import collections
import datetime
import json
import sqlite3
import re
import statistics

DB = ("/home/solrahk/pig-health-monitor/v3-mqtt-pocketbase/deploy/"
      "pocketbase/bin/pb_data/data.db")
TZ = datetime.timezone(datetime.timedelta(hours=8))
OUT = ("/home/solrahk/Documents/PigPulse_Chapter4_Final/"
       "PAPER_WINDOWS_20261216.json")

WINDOWS = {
    "Pilot Farm A": (datetime.datetime(2026, 11, 21, tzinfo=TZ),
                     datetime.datetime(2026, 11, 29, tzinfo=TZ)),
    "Evaluation Farm A": (datetime.datetime(2026, 11, 30, tzinfo=TZ),
                          datetime.datetime(2026, 12, 6, tzinfo=TZ)),
    "Evaluation Farm B": (datetime.datetime(2026, 12, 7, tzinfo=TZ),
                          datetime.datetime(2026, 12, 14, tzinfo=TZ)),
    "Evaluation Farm C": (datetime.datetime(2026, 12, 14, tzinfo=TZ),
                          datetime.datetime(2026, 12, 22, tzinfo=TZ)),
}


def main() -> int:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    tel = con.execute(
        "select timestamp, center, ambient from telemetry "
        "where deviceId='pi-thermal-01' order by timestamp").fetchall()
    alerts = con.execute(
        "select timestamp, type, p, sourceTs, message from alerts "
        "order by timestamp").fetchall()
    data_end = max(int(t[0]) for t in tel)
    print(f"telemetry rows {len(tel)}, alerts {len(alerts)}, "
          f"data ends {datetime.datetime.fromtimestamp(data_end, TZ)}")

    out = {}
    for name, (start, end) in WINDOWS.items():
        sm, em = int(start.timestamp()), int(end.timestamp())
        rows = [(int(t), c, a) for t, c, a in tel if sm <= int(t) < em]
        stamps = [t for t, _, _ in rows]
        gaps = [(b - a) / 3600 for a, b in zip(stamps, stamps[1:])
                if b - a > 60]
        if stamps and stamps[0] - sm > 60:
            gaps.append((stamps[0] - sm) / 3600)
        if stamps and em - stamps[-1] > 60:
            gaps.append((em - stamps[-1]) / 3600)
        window_h = (em - sm) / 3600
        gap_h = sum(gaps)
        uptime_h = window_h - gap_h
        al = [r for r in alerts if sm <= int(r[0]) < em]
        # `p` is 0 in the mirror for older COUGH rows (the column postdates
        # them) but the probability is always in the message text, so parse
        # rather than trust the column. Verified: 2,966 rows have p>0, all
        # 5,814 carry "p=0.xxxx" in the message.
        cough = []
        for ts, typ, p, src, msg in al:
            if typ != "COUGH":
                continue
            val = float(p) if p else None
            if not val:
                hit = re.search(r"p=([0-9.]+)", msg or "")
                val = float(hit.group(1)) if hit else None
            if val:
                cough.append((val, int(ts), int(src) if src else 0))
        lat = []
        for _, ts, src in cough:
            if not src:
                continue
            # The mirror stores `timestamp` in seconds and `sourceTs` in
            # milliseconds (measured: 1797129660 vs 1797129659285). Normalise
            # before differencing or every latency comes out negative.
            a = ts * 1000 if ts < 10 ** 12 else ts
            b = src * 1000 if src < 10 ** 12 else src
            if a > b:
                lat.append(a - b)
        centers = [float(c) for _, c, _ in rows if c]
        ambients = [float(a) for _, _, a in rows if a and 0 < float(a) < 60]
        out[name] = {
            "window_start": start.strftime("%Y-%m-%dT%H:%M%z"),
            "window_end": end.strftime("%Y-%m-%dT%H:%M%z"),
            "window_h": round(window_h, 1),
            "data_end": (datetime.datetime.fromtimestamp(
                data_end, TZ).strftime("%Y-%m-%dT%H:%M%z")
                if data_end < em else None),
            "rows": len(rows),
            "uptime_h": round(uptime_h, 2),
            "uptime_pct": round(100.0 * uptime_h / window_h, 1),
            "gap_h": round(gap_h, 2),
            "center_mean": round(statistics.mean(centers), 2) if centers else None,
            "ambient_mean": (round(statistics.mean(ambients), 2)
                             if ambients else None),
            "alert_count": len(al),
            "alert_types": dict(collections.Counter(r[1] for r in al)),
            "cough_count": len(cough),
            "p_mean": (round(statistics.mean(p for p, _, _ in cough), 4)
                       if cough else None),
            "latency_median_ms": (round(statistics.median(lat), 1)
                                  if lat else None),
            "thermal_alerts": sum(1 for r in al
                                  if r[1] == "THERMAL_EVIDENCE"),
        }

    with open(OUT, "w") as fh:
        json.dump(out, fh, indent=2)
    for name, d in out.items():
        print(f"\n{name}: {d['rows']} rows, uptime {d['uptime_pct']}%, "
              f"{d['gap_h']} h gap, {d['alert_count']} alerts "
              f"({d['thermal_alerts']} thermal), {d['cough_count']} cough "
              f"p_mean {d['p_mean']}, latency {d['latency_median_ms']} ms")
        if d["data_end"]:
            print(f"  NOTE: window truncated — mirror ends {d['data_end']}")
    print(f"\nwrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
