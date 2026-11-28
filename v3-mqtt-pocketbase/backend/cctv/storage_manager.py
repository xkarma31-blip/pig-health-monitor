#!/usr/bin/env python3
"""Smart CCTV storage manager: index, alert pinning, time-based retention.

The RTSP recorder keeps a disk-floor rotation (delete oldest when free space
drops below REC_FLOOR_MB). That alone prevents overflow, but it has three gaps
this script closes:

  1. ALERT PINNING - a segment that overlaps an alert is moved to recs/pinned/
     so rotation can never delete the footage of an event a vet will want.
     The recorder globs recs/seg_*.mp4 only, so files under recs/pinned/ are
     invisible to its rotation (they are safe) while still being indexed.

  2. TIME INDEX - every segment is written to recs/index.json with its start /
     end epoch, size and pinned flag, so the app can answer "what was recorded
     at 03:14?" and jump straight to that segment instead of guessing by name.

  3. MAX AGE - unpinned segments older than REC_RETENTION_H are deleted even
     when the disk is not full. Without this, a Pi that gains internet (and so
     stops rotating) would grow the archive without bound until the disk fills.

  4. DISK FLOOR - pinned segments are invisible to the recorder's rotation
     (it globs recs/seg_*.mp4 only), so an alert-heavy week could grow the
     pinned pile until the disk starved: measured 2026-11-28, 78 pinned
     segments / 13 GB on a 29 GB disk with 3.4 GB free and the recorder
     logging "below disk floor" 1514 times in four days. When free space is
     under REC_FLOOR_MB the oldest pinned segments are released first
     (oldest-first, one at a time) until the floor is met again. Every
     release is logged because pinned footage is evidence.

Designed for a systemd timer. Missing PB or camera is never fatal: it prints
one line and exits 0 so the timer never spams failures. --dry-run reports the
plan without changing anything.

Archive hold: while recs/.archive-hold exists and is younger than
REC_HOLD_MAX_H, the floor-driven release is skipped so a running offload
never has the footage pulled out from under it. Age-based retention still
applies. The marker is refreshed by the offload job; remove it to resume
releasing pinned footage immediately.

Env:
  REC_DIR                 segment dir            (default /home/pigpulse/cctv/recs)
  POCKETBASE_URL          PB base URL            (default http://192.168.69.1:8090)
  REC_RETENTION_H         unpinned max age hours (default 48)
  REC_PIN_RETENTION_D     pinned max age days    (default 30)
  REC_PIN_MARGIN_S        alert overlap margin s (default 120)
  REC_FLOOR_MB            disk floor MiB         (default 5000)
  REC_HOLD_MAX_H          archive-hold max age h (default 24)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
import urllib.request

OUTDIR = os.environ.get("REC_DIR", "/home/pigpulse/cctv/recs")
PINNED = os.path.join(OUTDIR, "pinned")
INDEX = os.path.join(OUTDIR, "index.json")
SEG_SECONDS = int(os.environ.get("REC_SEG_SECONDS", "900"))
RETENTION_H = float(os.environ.get("REC_RETENTION_H", "48"))
PIN_RETENTION_D = int(os.environ.get("REC_PIN_RETENTION_D", "30"))
PIN_MARGIN_S = int(os.environ.get("REC_PIN_MARGIN_S", "120"))
# Same default as rtsp_recorder.py so the two agree when neither is given an
# explicit REC_FLOOR_MB. Measured on the Pi 2026-11-28: the recorder process
# env carries only TAPO_RTSP_* — no REC_* — so 5000 MiB is the effective floor.
FLOOR_MB = int(os.environ.get("REC_FLOOR_MB", "5000"))
HOLD_FILE = os.path.join(OUTDIR, ".archive-hold")
HOLD_MAX_H = float(os.environ.get("REC_HOLD_MAX_H", "24"))
PB_URL = os.environ.get("POCKETBASE_URL", "http://192.168.69.1:8090").rstrip("/")


def log(msg: str) -> None:
    print("STORAGE [%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def free_mb() -> int:
    """Free MiB on the filesystem that holds the segment directory."""
    try:
        st = os.statvfs(OUTDIR)
    except OSError:
        return 0
    return st.f_bavail * st.f_frsize // (1024 * 1024)


def hold_active(now: float) -> bool:
    """True while a fresh archive-hold marker is present.

    A stale marker (older than HOLD_MAX_H) is ignored: a crashed offload job
    must not disable the disk floor forever.
    """
    try:
        mtime = os.path.getmtime(HOLD_FILE)
    except OSError:
        return False
    if now - mtime > HOLD_MAX_H * 3600:
        log("archive-hold marker is stale (%.1fh old) — ignoring it"
            % ((now - mtime) / 3600))
        return False
    return True


def seg_start(name: str) -> float | None:
    """Epoch seconds from seg_YYYYMMDD_HHMMSS.mp4, or None if unparseable."""
    try:
        return time.mktime(time.strptime(name[4:17], "%Y%m%d_%H%M%S"))
    except (ValueError, IndexError):
        return None


def fetch_alert_times() -> list[float]:
    """Epoch seconds of every alert in PB (empty list on any failure)."""
    try:
        url = f"{PB_URL}/api/collections/alerts/records?perPage=1000&sort=-timestamp"
        with urllib.request.urlopen(url, timeout=6) as r:
            data = json.load(r)
    except Exception as e:  # network/PB down is not fatal
        log(f"alert fetch failed ({e}); pinning skipped this run")
        return []
    out: list[float] = []
    for it in data.get("items", []):
        ts = it.get("timestamp")
        if ts is None:
            continue
        try:
            v = float(ts)
        except (TypeError, ValueError):
            continue
        # Mixed writers: seeds store epoch seconds, the bridge stores ms.
        if v > 1e12:
            v /= 1000.0
        out.append(v)
    return out


def newest_path() -> str | None:
    files = sorted(glob.glob(os.path.join(OUTDIR, "seg_*.mp4")))
    return files[-1] if files else None


def main() -> int:
    ap = argparse.ArgumentParser(description="PigPulse CCTV storage manager")
    ap.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    args = ap.parse_args()

    os.makedirs(OUTDIR, exist_ok=True)
    if not args.dry_run:
        os.makedirs(PINNED, exist_ok=True)

    alerts = fetch_alert_times()
    now = time.time()
    # While an offload is reading these files, deleting ANY segment — even an
    # unpinned one that aged out — would tear a file out from under the
    # transfer. The marker is refreshed by the offload job and goes stale on
    # its own, so a crashed job cannot freeze retention forever.
    hold = hold_active(now)
    newest = newest_path()  # never pin/delete the segment ffmpeg is writing

    index: dict[str, dict] = {}
    pinned_n = deleted_n = 0

    for path in sorted(glob.glob(os.path.join(OUTDIR, "seg_*.mp4"))):
        name = os.path.basename(path)
        start = seg_start(name)
        if start is None:
            continue
        end = start + SEG_SECONDS
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        overlaps = any(start - PIN_MARGIN_S <= a <= end + PIN_MARGIN_S for a in alerts)
        record = {"start": int(start), "end": int(end), "size": size,
                  "pinned": False, "file": name}

        if path == newest:
            # leave the live segment exactly where it is
            index[name] = record
            continue

        if overlaps:
            dest = os.path.join(PINNED, name)
            record["pinned"] = True
            if not args.dry_run and not os.path.exists(dest):
                os.rename(path, dest)
                pinned_n += 1
            elif args.dry_run:
                log(f"would pin {name}")
            index[name] = record
            index[name]["file"] = os.path.join("pinned", name)
        elif now - end > RETENTION_H * 3600 and not hold:
            if args.dry_run:
                log(f"would delete {name} (age {(now - end) / 3600:.1f}h)")
            else:
                try:
                    os.remove(path)
                    deleted_n += 1
                except OSError:
                    pass
            record["deleted"] = True
            index[name] = record
        else:
            index[name] = record

    # prune pinned older than the pin retention
    surviving_pinned: list[tuple[float, str]] = []
    for path in glob.glob(os.path.join(PINNED, "seg_*.mp4")):
        name = os.path.basename(path)
        start = seg_start(name)
        if start is None:
            continue
        if now - start > PIN_RETENTION_D * 86400 and not hold:
            if args.dry_run:
                log(f"would unpin+delete {name} (pinned age {(now - start) / 86400:.1f}d)")
            else:
                try:
                    os.remove(path)
                    deleted_n += 1
                except OSError:
                    pass
            index[name] = {"start": int(start), "end": int(start + SEG_SECONDS),
                           "size": 0, "pinned": False, "deleted": True,
                           "file": os.path.join("pinned", name)}
        else:
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            index[name] = {"start": int(start), "end": int(start + SEG_SECONDS),
                           "size": size, "pinned": True,
                           "file": os.path.join("pinned", name)}
            surviving_pinned.append((start, path))

    # --- FLOOR-DRIVEN RELEASE OF PINNED FOOTAGE ----------------------------
    # The recorder's rotation only ever saw recs/seg_*.mp4, so pinned
    # segments could grow without bound until the disk starved. When free
    # space is below the floor, release the OLDEST pinned segments first
    # until the floor is met again. The newest pinned segment is kept as
    # evidence. Every release is logged.
    free = free_mb()
    released_n = 0
    if free < FLOOR_MB:
        if hold_active(now):
            log(f"below disk floor ({free} MB < {FLOOR_MB} MB) — release held by "
                f"archive-hold marker; {len(surviving_pinned)} pinned segment(s) "
                f"kept")
        else:
            survivors = sorted(surviving_pinned)
            victims = survivors[:-1]  # keep the newest pinned segment
            if args.dry_run:
                sim_free = free
                for start, path in victims:
                    if sim_free >= FLOOR_MB:
                        break
                    try:
                        size = os.path.getsize(path)
                    except OSError:
                        continue
                    sim_free += size // (1024 * 1024)
                    released_n += 1
                    log(f"would release pinned {os.path.basename(path)} "
                        f"({size / 1e6:.1f} MB, age {(now - start) / 86400:.1f}d)")
                log(f"dry-run: would release {released_n} pinned segment(s) "
                    f"to reach the {FLOOR_MB} MB floor")
            else:
                for start, path in victims:
                    if free_mb() >= FLOOR_MB:
                        break
                    name = os.path.basename(path)
                    try:
                        size = os.path.getsize(path)
                        os.remove(path)
                    except OSError:
                        continue
                    released_n += 1
                    deleted_n += 1
                    free = free_mb()
                    log(f"floor release: pinned {name} ({size / 1e6:.1f} MB, age "
                        f"{(now - start) / 86400:.1f}d) — free now {free} MB")
                    index[name] = {"start": int(start), "end": int(start + SEG_SECONDS),
                                   "size": size, "pinned": False, "deleted": True,
                                   "released": True,
                                   "file": os.path.join("pinned", name)}
            if released_n == 0 and survivors:
                log(f"below disk floor ({free} MB < {FLOOR_MB} MB) and only "
                    f"{len(survivors)} pinned segment(s) left — keeping the "
                    f"newest as evidence")
    pinned_on_disk = len(glob.glob(os.path.join(PINNED, "seg_*.mp4")))

    doc = {"generated": int(now), "segSeconds": SEG_SECONDS,
           "retentionH": RETENTION_H, "pinRetentionD": PIN_RETENTION_D,
           "floorMB": FLOOR_MB, "freeMB": free_mb(),
           "segments": index}
    if not args.dry_run:
        tmp = INDEX + ".tmp"
        with open(tmp, "w") as f:
            json.dump(doc, f, indent=2)
        os.replace(tmp, INDEX)

    log(f"{'DRY-RUN ' if args.dry_run else ''}segments={len(index)} "
        f"pinned={pinned_on_disk} newpin={pinned_n} deleted={deleted_n} "
        f"released={released_n} free={free_mb()}MB floor={FLOOR_MB}MB "
        f"alerts={len(alerts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())