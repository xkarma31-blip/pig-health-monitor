#!/usr/bin/env python3
"""Offline cleanup of saved PigPulse cough clips. NON-DESTRUCTIVE.

Why this exists
---------------
The saved clips in ``clips/YYYYMMDD/*.wav`` come from the RAW stream
(``/esp/stream?rate=native&raw=1``). The Pi's own one-pole high-pass in
``esp_audio_ingest.py`` lives on the *leveled* listener stream only, so the
archived clips contain the full fan/barn rumble: measured low(<150 Hz)/high
energy ratio 1.7-3.5x, plus a persistent ~896 Hz narrowband tone.

This tool applies that same 140 Hz high-pass (adapted to the 16 kHz clip rate)
plus an optional notch at the measured tone, and writes CLEANED COPIES to a
separate directory. Originals are never opened for writing.

Presets
-------
  listening : 140 Hz high-pass + 896 Hz notch. For human ears / dataset review.
  classify  : same filter, intended as a CANDIDATE input to the classifier.
              DO NOT wire into the live pipeline until validated on labeled
              data (the 0.2061 threshold was calibrated on the RAW signal and
              the model is explicitly NOT level-invariant).

Usage
-----
  python3 clean_clips.py --in DIR --out DIR [--preset listening|classify]
                         [--limit N] [--no-notch] [--report]

Both presets are opt-in. Nothing here touches a running service.
"""
from __future__ import annotations

import argparse
import math
import shutil
import wave
from pathlib import Path

import numpy as np

# Matches esp_audio_ingest.py's _LevelAGC._highpass default (ESP_AUDIO_HP_HZ).
HP_HZ = 140.0
# Measured on 2026-11-24 Pi clips: persistent tone, no harmonics present.
NOTCH_HZ = 896.0
NOTCH_Q = 30.0


def one_pole_hp(x: np.ndarray, fc: float, rate: int) -> np.ndarray:
    """y[n] = a * (y[n-1] + x[n] - x[n-1]); same shape as the Pi's filter."""
    rc = 1.0 / (2.0 * math.pi * fc)
    dt = 1.0 / rate
    a = rc / (rc + dt)
    x = x.astype(np.float64)
    y = np.empty_like(x)
    xp = yp = 0.0
    for i in range(x.size):
        cur = a * (yp + x[i] - xp)
        xp, yp = x[i], cur
        y[i] = cur
    return y


def biquad_notch(x: np.ndarray, f0: float, q: float, rate: int) -> np.ndarray:
    """Standard RBJ notch, applied sample-by-sample (no scipy dependency)."""
    w0 = 2.0 * math.pi * f0 / rate
    c = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    b0, b1, b2 = 1.0, -2.0 * c, 1.0
    a0, a1, a2 = 1.0 + alpha, -2.0 * c, 1.0 - alpha
    b0, b1, b2 = b0 / a0, b1 / a0, b2 / a0
    a1, a2 = a1 / a0, a2 / a0
    x = x.astype(np.float64)
    y = np.empty_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i in range(x.size):
        cur = b0 * x[i] + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1 = x1, x[i]
        y2, y1 = y1, cur
        y[i] = cur
    return y


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
        ch = wf.getnchannels()
    a = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if ch == 2:
        a = a[::2]
    return a, rate


def write_wav(path: Path, x: np.ndarray, rate: int) -> None:
    pcm = (np.clip(x, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())


def metrics(x: np.ndarray, rate: int) -> dict:
    n = len(x)
    sp = np.abs(np.fft.rfft(x * np.hanning(n)))
    fr = np.fft.rfftfreq(n, 1.0 / rate)
    lo = fr < 150
    hi = fr > 150
    nt = (fr > NOTCH_HZ - 8) & (fr < NOTCH_HZ + 8)
    return {
        "rms": float(np.sqrt((x * x).mean())),
        "low_high": float(np.sqrt((sp[lo] ** 2).mean())
                          / max(np.sqrt((sp[hi] ** 2).mean()), 1e-9)),
        "tone896": float(sp[nt].max()) if nt.any() else 0.0,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in", dest="src", required=True, type=Path)
    ap.add_argument("--out", dest="dst", required=True, type=Path)
    ap.add_argument("--preset", choices=("listening", "classify"), default="listening")
    ap.add_argument("--no-notch", action="store_true",
                    help="only the 140 Hz high-pass (isolate its effect)")
    ap.add_argument("--limit", type=int, default=0, help="0 = all")
    ap.add_argument("--report", action="store_true", help="print before/after metrics")
    args = ap.parse_args()

    files = ([args.src] if args.src.is_file()
             else sorted(args.src.rglob("*.wav")))
    if args.limit:
        files = files[:: max(1, len(files) // args.limit)][: args.limit]
    if not files:
        raise SystemExit(f"no .wav files under {args.src}")

    agg_before, agg_after = [], []
    written = 0
    for src in files:
        x, rate = read_wav(src)
        y = one_pole_hp(x, HP_HZ, rate)
        if not args.no_notch:
            y = biquad_notch(y, NOTCH_HZ, NOTCH_Q, rate)
        rel = src.relative_to(args.src) if args.src.is_dir() else src.name
        dst = args.dst / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        write_wav(dst, y, rate)
        written += 1
        if args.report:
            agg_before.append(metrics(x, rate))
            agg_after.append(metrics(y, rate))

    print(f"preset={args.preset} notch={not args.no_notch} "
          f"hp={HP_HZ}Hz  files={written}  out={args.dst}")
    if args.report:
        def avg(rows: list[dict], k: str) -> float:
            return sum(r[k] for r in rows) / len(rows)
        for k in ("rms", "low_high", "tone896"):
            b, a = avg(agg_before, k), avg(agg_after, k)
            print(f"  {k:9s} {b:9.4f} -> {a:9.4f}  "
                  f"({(a / b - 1) * 100:+.1f}%)")


if __name__ == "__main__":
    main()
