#!/usr/bin/env python3
"""Persist one raw 32x24 MLX90640 frame per minute for audit/replay.

Measured 2026-11-24: the Pi held frames only in memory (`/data` -> cached
pixels), published derived values to PocketBase (145k telemetry rows), and
kept `vitals.jsonl` timing data - but NO raw frame was ever saved. This closes
that gap with a passive poller; it does not touch the safety-critical thermal
loop or the web server.

Output: data/frames/YYYYMMDD/HHMMSS.csv.gz (24 rows x 32 floats, gzipped)
Index:  data/frames/index.jsonl (ts, file, center/max/min, verdict)
Retention: 7 days.
"""
from __future__ import annotations

import csv
import gzip
import json
import os
import ssl
import time
import urllib.request
from pathlib import Path

SOURCE_URL = "https://127.0.0.1:8080/data"
BASE = Path("/home/pigpulse/thermal-pi/data/frames")
INDEX = BASE / "index.jsonl"
WIDTH, HEIGHT = 32, 24
RETENTION_S = 7 * 24 * 3600


def fetch() -> dict:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with urllib.request.urlopen(SOURCE_URL, timeout=10, context=ctx) as r:
        return json.loads(r.read())


def main() -> int:
    d = fetch()
    pixels = d.get("pixels")
    if not d.get("ok") or not isinstance(pixels, list) or len(pixels) != WIDTH * HEIGHT:
        print(json.dumps({"ok": False, "reason": "no valid frame"}))
        return 0  # never fail the timer on a transient sensor glitch

    now = time.time()
    day = time.strftime("%Y%m%d", time.localtime(now))
    name = time.strftime("%H%M%S", time.localtime(now)) + ".csv.gz"
    folder = BASE / day
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", newline="") as f:
        w = csv.writer(f)
        for row in range(HEIGHT):
            w.writerow(pixels[row * WIDTH:(row + 1) * WIDTH])
    os.replace(tmp, path)

    rec = {
        "ts": d.get("ts", now),
        "file": f"{day}/{name}",
        "center": d.get("center"),
        "max": d.get("max"),
        "min": d.get("min"),
        "verdict": d.get("verdict"),
        "fps": d.get("fps"),
    }
    try:
        fd = os.open(str(INDEX), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            os.write(fd, (json.dumps(rec, separators=(",", ":")) + "\n").encode())
        finally:
            os.close(fd)
    except OSError:
        pass

    cutoff = now - RETENTION_S
    for sub in BASE.glob("????????"):
        try:
            if sub.stat().st_mtime < cutoff:
                for f in sub.glob("*.csv.gz"):
                    f.unlink()
                sub.rmdir()
        except OSError:
            pass

    print(json.dumps(rec, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
