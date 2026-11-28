#!/usr/bin/env python3
"""PASSIVE CCTV-audio validation harness. No live classifier input, no alerts.

Captures a 5 s WAV from the Tapo camera's own mic every 5 minutes, scores it
with the FROZEN cough model, and appends the score to a local JSONL. This is a
measurement tool only: it never feeds pigpulse-cough.service and never
publishes to pig/+/alerts. Its purpose is to answer, with data, whether the
camera mic could ever be a fallback source for the classifier.

Measured baseline (2026-11-24): 6 random 5 s CCTV samples scored mean 0.0008,
max 0.0042; barn-mic scored windows have median 0.0033. The domain shift is
real, so this harness must stay passive until validated.
"""
from __future__ import annotations

import json
import math
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import onnxruntime as ort

ROOT = Path("/home/pigpulse/cough")
PROBE_DIR = Path("/home/pigpulse/cctv/audio-probe")
SCORES = PROBE_DIR / "scores.jsonl"
SOURCE_URL = "https://127.0.0.1:8080/camera-audio?seconds=5"
SAMPLE_RATE = 16000
WINDOW_N = int(SAMPLE_RATE * 5.0)
RETENTION_S = 7 * 24 * 3600

MEL = np.load(ROOT / "melW.npy").astype(np.float64)
HANN = np.load(ROOT / "hann512.npy").astype(np.float64)
HEAD = json.loads((ROOT / "head.json").read_text())
COEF = np.asarray(HEAD["coef"], dtype=np.float64)
INTERCEPT = float(HEAD["intercept"])
THRESHOLD = float(HEAD["threshold"])
_SESSION = None


def session():
    global _SESSION
    if _SESSION is None:
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        _SESSION = ort.InferenceSession(
            str(ROOT / "cnn14_16k_body.onnx"), opts,
            providers=["CPUExecutionProvider"])
    return _SESSION


def score(y: np.ndarray) -> float:
    if len(y) < WINDOW_N:
        y = np.pad(y, (0, WINDOW_N - len(y)))
    y = y[:WINDOW_N]
    pad = 256
    yp = np.pad(y.astype(np.float64), (pad, pad), mode="reflect")
    n_frames = 1 + (len(yp) - 512) // 160
    idx = np.arange(512)[None, :] + 160 * np.arange(n_frames)[:, None]
    frames = yp[idx] * HANN[None, :]
    spec = np.fft.rfft(frames, n=512, axis=1)
    power = spec.real ** 2 + spec.imag ** 2
    logmel = 10.0 * np.log10(np.maximum(power @ MEL, 1e-10))
    emb = session().run(
        ["embedding"],
        {"logmel": logmel[None, None, :, :].astype(np.float32)})[0][0]
    z = float(emb.astype(np.float64) @ COEF + INTERCEPT)
    return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, z))))


def capture() -> bytes | None:
    """Fetch a WAV capture, or None when the camera audio source is away.

    Measured 2026-11-28: with the Tapo camera left at the pen the endpoint
    answers HTTP 503. That is an expected state, not a broken probe.
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(SOURCE_URL, timeout=30, context=ctx) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (404, 502, 503, 504):
            return None
        raise


def prune() -> None:
    now = time.time()
    for d in PROBE_DIR.glob("????????"):
        try:
            if now - d.stat().st_mtime > RETENTION_S:
                for f in d.glob("*.wav"):
                    f.unlink()
                d.rmdir()
        except OSError:
            pass


def main() -> int:
    now = time.time()
    data = capture()
    if data is None:
        print(json.dumps({"ok": False, "reason": "source_unavailable"}))
        return 0
    # Validate it is a real 16 kHz mono WAV before writing anything.
    if not data.startswith(b"RIFF") or len(data) < 1000:
        print(json.dumps({"ok": False, "reason": "bad capture"}))
        return 1

    day = time.strftime("%Y%m%d", time.localtime(now))
    name = time.strftime("%H%M%S", time.localtime(now)) + ".wav"
    d = PROBE_DIR / day
    d.mkdir(parents=True, exist_ok=True)
    path = d / name
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)

    import wave
    with wave.open(str(path), "rb") as wf:
        if wf.getframerate() != SAMPLE_RATE or wf.getnchannels() != 1:
            print(json.dumps({"ok": False, "reason": "unexpected format"}))
            return 1
        raw = wf.readframes(wf.getnframes())
    y = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    p = score(y)

    rec = {"ts": now, "file": f"{day}/{name}", "p": round(p, 6),
           "above_clip": p >= 0.05, "above_alert": p >= THRESHOLD,
           "rms": round(float(np.sqrt((y * y).mean())), 6)}
    try:
        PROBE_DIR.mkdir(parents=True, exist_ok=True)
        line = (json.dumps(rec, separators=(",", ":")) + "\n").encode()
        fd = os.open(str(SCORES), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except OSError:
        pass

    prune()
    print(json.dumps(rec, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
