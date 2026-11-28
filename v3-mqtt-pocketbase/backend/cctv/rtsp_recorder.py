#!/usr/bin/env python3
"""Pi-side 24/7 RTSP recorder for the Tapo camera (stream copy, no re-encode).

Records the camera's main RTSP stream to 15-minute MP4 segments on the Pi.
Works entirely with the RTSP camera account — no camera control-API password.
- self-heals: relaunches ffmpeg if it dies or stops writing (staleness watch)
- rotates: deletes the OLDEST segments while free space is below a floor
- time-based retention: deletes segments older than RETENTION_H hours
- the segment being written is never a rotation victim

Credentials come from the environment, never from source. Reads either the
REC_* names or the existing TAPO_RTSP_* names from /etc/pigpulse/cctv.env.

Audio note: the camera publishes pcm_alaw 8 kHz on the stream, which the MP4
container refuses — that is the recording-to-zero-bytes failure mode. Video is
copied bit-exact; audio is transcoded to AAC 32k (8 kHz mono, negligible CPU).
"""
import glob
import os
import signal
import subprocess
import sys
import threading
import time

HOST = (
    os.environ.get("REC_RTSP_HOST")
    or os.environ.get("TAPO_RTSP_HOST")
    or "192.168.69.2"
)
USER = (
    os.environ.get("REC_RTSP_USER")
    or os.environ.get("TAPO_RTSP_USER")
    or "pigpulse"
)
PASS = (
    os.environ.get("REC_RTSP_PASS")
    or os.environ.get("TAPO_RTSP_PASS")
    or ""
)
try:
    RTSP_PORT = int(os.environ.get("REC_RTSP_PORT")
                    or os.environ.get("TAPO_RTSP_PORT")
                    or "554")
except ValueError:
    RTSP_PORT = 554
OUTDIR = os.environ.get("REC_DIR", "/home/pigpulse/cctv/recs")
SEG_SECONDS = int(os.environ.get("REC_SEG_SECONDS", "900"))
MAX_STALE_S = int(os.environ.get("REC_MAX_STALE_S", "120"))
FLOOR_MB = int(os.environ.get("REC_FLOOR_MB", "5000"))
RETENTION_H = int(os.environ.get("REC_RETENTION_H", "48"))
# The floor warning used to be printed on every 15 s poll: measured 1514
# "below disk floor" lines in four days, which drowned the journal. Warn at
# most once every 10 minutes, and say WHY the floor is not being met.
FLOOR_WARN_EVERY_S = int(os.environ.get("REC_FLOOR_WARN_EVERY_S", "600"))
# Archive hold: while recs/.archive-hold is fresh, the recorder must not
# delete top-level segments — an offload job may still be pulling them.
# The storage manager owns the pinned pile and honours the same marker.
HOLD_FILE = os.path.join(OUTDIR, ".archive-hold")
HOLD_MAX_H = float(os.environ.get("REC_HOLD_MAX_H", "24"))
# A crash is only ever detected on the 15 s poll tick, so the "fast exit"
# threshold must sit ABOVE the loop cadence. At 10 s it was unreachable and
# a dead camera was hammered with a respawn every 15 s forever.
FAST_EXIT_S = int(os.environ.get("REC_FAST_EXIT_S", "60"))

SHUTDOWN = False


def handle_signal(signum, frame):
    global SHUTDOWN
    SHUTDOWN = True


def log(msg):
    print("RTSP-REC [%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def newest_mtime():
    files = sorted(glob.glob(os.path.join(OUTDIR, "seg_*.mp4")))
    if not files:
        return 0, None
    newest = files[-1]
    return os.stat(newest).st_mtime, newest


def free_mb():
    st = os.statvfs(OUTDIR)
    return st.f_bavail * st.f_frsize // (1024 * 1024)


def hold_active(now=None):
    """True while a fresh archive-hold marker is present.

    A stale marker (older than HOLD_MAX_H) is ignored: a crashed offload job
    must not freeze the disk floor forever.
    """
    if now is None:
        now = time.time()
    try:
        mtime = os.path.getmtime(HOLD_FILE)
    except OSError:
        return False
    return (now - mtime) <= HOLD_MAX_H * 3600


def rotate():
    """Delete oldest segments until free space >= FLOOR_MB.
    Never rotate the newest file: it is the one ffmpeg is writing.
    Returns free MB after rotation."""
    files = sorted(glob.glob(os.path.join(OUTDIR, "seg_*.mp4")))
    free = free_mb()
    if free >= FLOOR_MB:
        return free
    if hold_active():
        # An offload is reading these files right now — deleting one would
        # tear a file out from under the transfer.
        return free
    # never rotate the newest file: it is the one ffmpeg is writing
    removed = 0
    for victim in files[:-1]:
        if free >= FLOOR_MB:
            break
        try:
            os.remove(victim)
            removed += 1
            free = free_mb()
        except OSError:
            pass
    if removed:
        log("rotated %d segment(s) — free now %d MB (floor %d MB)"
            % (removed, free, FLOOR_MB))
    return free


def enforce_retention():
    """Delete segments older than RETENTION_H hours.
    Never delete the newest file (ffmpeg may be writing it).
    Skipped entirely while an archive-hold marker is fresh: the offload job
    may be reading exactly these files right now."""
    if hold_active():
        return 0
    now = time.time()
    cutoff = now - (RETENTION_H * 3600)
    files = sorted(glob.glob(os.path.join(OUTDIR, "seg_*.mp4")))
    if not files:
        return 0
    newest = files[-1]
    removed = 0
    for f in files[:-1]:
        try:
            if os.stat(f).st_mtime < cutoff:
                os.remove(f)
                log("retention expired: %s" % os.path.basename(f))
                removed += 1
        except OSError:
            pass
    return removed


def _drain_stderr(proc):
    """Read ffmpeg's stderr so the pipe can never block ffmpeg.

    The pipe buffer is ~64 KiB. If nothing reads it, a chatty ffmpeg fills it
    and then blocks on write — the recorder would think ffmpeg is healthy
    while it is frozen. Draining in a thread also surfaces the real error in
    the journal instead of losing it to /dev/null.
    """
    try:
        for line in proc.stderr:
            line = line.strip()
            if line:
                log("ffmpeg: %s" % line[-300:])
    except Exception:
        pass


def spawn():
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-rtsp_transport", "tcp",
        "-i", "rtsp://%s:%s@%s:%d/stream1" % (USER, PASS, HOST, RTSP_PORT),
        "-c:v", "copy", "-c:a", "aac", "-b:a", "32k",
        "-avoid_negative_ts", "make_zero", "-fflags", "+genpts",
        "-f", "segment", "-segment_time", str(SEG_SECONDS),
        "-reset_timestamps", "1", "-strftime", "1",
        os.path.join(OUTDIR, "seg_%Y%m%d_%H%M%S.mp4"),
    ]
    # Capture stderr so ffmpeg errors surface in the journal instead of
    # vanishing into /dev/null. A daemon thread drains the pipe (see
    # _drain_stderr) so the 64 KiB pipe buffer can never block ffmpeg.
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, text=True)
    threading.Thread(target=_drain_stderr, args=(p,), daemon=True).start()
    log("ffmpeg spawned pid=%s port=%d" % (p.pid, RTSP_PORT))
    return p


def stop_graceful(p, timeout=10):
    """Ask ffmpeg to finish its current segment, then SIGKILL if it ignores us."""
    if p.poll() is not None:
        return
    try:
        p.send_signal(signal.SIGTERM)
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            p.kill()
            p.wait(timeout=5)
        except Exception:
            pass
    except Exception:
        pass


def main():
    global SHUTDOWN
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    if not PASS:
        sys.exit("no RTSP password: set REC_RTSP_PASS or the cctv.env TAPO_RTSP_PASS")
    os.makedirs(OUTDIR, exist_ok=True)
    p = spawn()
    spawned_at = time.time()
    last_data = time.time()
    wrote = False
    fast_exits = 0  # consecutive exits faster than FAST_EXIT_S = camera likely unreachable
    last_floor_warn = 0.0
    while not SHUTDOWN:
        time.sleep(15)
        if SHUTDOWN:
            break
        free = rotate()
        if free < FLOOR_MB and time.time() - last_floor_warn >= FLOOR_WARN_EVERY_S:
            last_floor_warn = time.time()
            pinned = len(glob.glob(os.path.join(OUTDIR, "pinned", "seg_*.mp4")))
            if hold_active():
                log("WARNING: below disk floor (%d MB < %d MB) — archive-hold "
                    "marker is active, so nothing is deleted while the offload "
                    "runs" % (free, FLOOR_MB))
            elif pinned:
                # The recorder's rotation only ever saw recs/seg_*.mp4, so
                # pinned segments are invisible to it. The storage manager
                # owns them and releases the oldest when the disk is tight.
                log("WARNING: below disk floor (%d MB < %d MB) — %d pinned "
                    "segment(s) hold the space; the storage manager releases "
                    "the oldest" % (free, FLOOR_MB, pinned))
            else:
                log("WARNING: below disk floor (%d MB < %d MB) even after "
                    "rotation" % (free, FLOOR_MB))
        removed = enforce_retention()
        if removed:
            log("retention pruned %d segment(s)" % removed)
        if p.poll() is not None:
            runtime = time.time() - spawned_at
            if runtime < FAST_EXIT_S:
                fast_exits += 1
                backoff = min(15 * (2 ** fast_exits), 300)
                log("ffmpeg exited fast (%.0fs) — backing off %ds"
                    % (runtime, backoff))
                time.sleep(backoff)
            else:
                fast_exits = 0
                log("ffmpeg exited rc=%s — relaunching" % p.returncode)
            p = spawn()
            spawned_at = time.time()
            last_data = time.time()
            wrote = False
            continue
        mt, newest = newest_mtime()
        if mt and mt > spawned_at:
            last_data = mt
            wrote = True
            fast_exits = 0
        stale = time.time() - last_data
        if stale > MAX_STALE_S:
            log("stale for %ds (newest: %s) — relaunching ffmpeg"
                % (int(stale), os.path.basename(newest or "none")))
            stop_graceful(p)
            if not wrote:
                # camera possibly unreachable: never drum a dead camera
                fast_exits += 1
                backoff = min(15 * (2 ** fast_exits), 300)
                log("no data this run — backing off %ds" % backoff)
                time.sleep(backoff)
            p = spawn()
            spawned_at = time.time()
            last_data = time.time()
            wrote = False
    # Shutdown: stop ffmpeg gracefully.
    stop_graceful(p)
    log("shutdown complete")


if __name__ == "__main__":
    main()
