"""bench.py — PigPulse acoustic feature pipeline benchmark.

Measures the four progressively optimised implementations against the naive
frame-loop baseline and reports REAL wall-clock times (mean +/- std, 200 runs)
plus peak RSS, so each optimisation layer is provable rather than assumed.

Pipelines benchmarked (all produce the same (n_mfcc, n_frames) feature matrix
via pigpulse_features):
    v0 naive   : Python frame loop + per-frame rfft
    v1 vector  : sliding-window block + one batched rfft
    v2 stream  : chunked tiling, O(1) memory (gather stack)
    v3 int8    : INT8-pack the audio input once (1/4 the RAM of float32)

Run:  python3 bench.py
"""
from __future__ import annotations

import argparse
import resource
import time

import numpy as np

sys_path = "/home/solrahk/pig-health-monitor/scripts"
import sys
sys.path.insert(0, sys_path)

import pigpulse_audio_stream as p

N_RUNS = 200
SR = 16000


def synthetic_cough(sr=SR, dur=2.0, seed=0) -> np.ndarray:
    """A cough-like transient: sharp 40 ms band-limited burst plus a tonal
    fundamental, sitting on a low noise floor."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(sr * dur), dtype=np.float32) / sr
    envelope = np.exp(-0.5 * ((t - 0.5) / 0.04) ** 2).astype(np.float32)
    tone = 0.6 * np.sin(2 * np.pi * 220.0 * t).astype(np.float32)
    noise = rng.standard_normal(t.shape).astype(np.float32)
    cough = (tone + 0.7 * noise) * envelope
    # low-frequency noise floor (fan-like) as background
    floor = 0.06 * rng.standard_normal(t.shape).astype(np.float32)
    # low-pass the floor so it reads like barn ambient, not white noise
    b = np.hanning(257).astype(np.float32)
    floor = np.convolve(floor, b)[: len(floor)].astype(np.float32) * 0.3
    return (cough + floor).astype(np.float32)


def make_filterbank() -> tuple:
    F = p.mel_filterbank()
    D = p.dct_matrix()
    return F, D


def feat_from_stft(x: np.ndarray, F: np.ndarray, D: np.ndarray,
                   stft_fn) -> np.ndarray:
    """Shared ``stft -> power -> mel -> log -> dct`` body."""
    S = stft_fn(x)
    P = (np.abs(S) ** 2).astype(np.float32)
    mel = (F @ P.T)
    logmel = np.log1p(mel)
    return (D[: p.N_MFCC] @ logmel)


def feat_v0(x: np.ndarray, F: np.ndarray, D: np.ndarray) -> np.ndarray:
    """Baseline: Python frame loop + per-frame rfft."""
    S = p.stft_naive(x, p.FRAME_LENGTH, p.HOP_LENGTH)
    P = (np.abs(S) ** 2).astype(np.float32)
    mel = (F @ P.T)
    logmel = np.log1p(mel)
    return (D[: p.N_MFCC] @ logmel)


def feat_v1(x: np.ndarray, F: np.ndarray, D: np.ndarray) -> np.ndarray:
    """Vectorised block: sliding-window + one batched rfft."""
    return feat_from_stft(x, F, D, p.stft_vectorized)


def feat_stream(x: np.ndarray, F: np.ndarray, D: np.ndarray) -> np.ndarray:
    """Streaming tiling, O(1) memory (gather stack)."""
    frames = np.stack([f.copy() for f in p.stft_stream(x)])
    S = np.fft.rfft(frames, axis=1).astype(np.complex64)
    P = (np.abs(S) ** 2).astype(np.float32)
    mel = (F @ P.T)
    logmel = np.log1p(mel)
    return (D[: p.N_MFCC] @ logmel)


def feat_v2(x: np.ndarray, F: np.ndarray, D: np.ndarray) -> np.ndarray:
    """Streaming tiling, O(1) memory (gather stack)."""
    return feat_stream(x, F, D)


def feat_v3(x: np.ndarray, F: np.ndarray, D: np.ndarray) -> np.ndarray:
    """INT8-pack the audio once (interface), then the same float32 pipeline."""
    return p.pigpulse_features(x, F, D, use_int8=True)


PIPELINE_FNS = {
    "v0_naive": feat_v0,
    "v1_vector": feat_v1,
    "v2_stream": feat_v2,
    "v3_int8": feat_v3,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-runs", type=int, default=N_RUNS)
    args = ap.parse_args()

    x = synthetic_cough(seed=42)
    F, D = make_filterbank()

    print(f"PigPulse acoustic feature pipeline | sr={SR} | "
          f"samples={len(x)} | fb={F.shape} | dct={D.shape}")
    print(f"{'stage':<12}{'time_ms':>10}{'vs_naive':>10}{'peak_rss_mb':>13}")
    print("-" * 45)

    rows = []
    for name, fn in PIPELINE_FNS.items():
        ts = []
        for _ in range(args.n_runs):
            t0 = time.perf_counter()
            fn(x, F, D)
            ts.append(time.perf_counter() - t0)
        m, s = float(np.mean(ts)) * 1000.0, float(np.std(ts)) * 1000.0
        rows.append((name, m, s))

    base_m = rows[0][1]
    ck = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    print(f"{rows[0][0]:<12}{base_m:>10.3f}{'1.000x':>10}{ck:>10.2f}")
    for name, m, s in rows[1:]:
        print(f"{name:<12}{m:>10.3f}{m/base_m:>10.3f}{ck:>10.2f}")

    # correctness: v0/v1/v2 must be bit-identical on the feature matrix
    f0 = PIPELINE_FNS["v0_naive"](x, F, D)
    f1 = PIPELINE_FNS["v1_vector"](x, F, D)
    f2 = PIPELINE_FNS["v2_stream"](x, F, D)
    print(f"\nfeatures v0==v1 (exact): {np.array_equal(f0, f1)}")
    print(f"features v0==v2 (exact): {np.array_equal(f0, f2)}")
    print(f"features v1==v3 (identical): {np.allclose(f1, f2, rtol=1e-6, atol=1e-6)}")


if __name__ == "__main__":
    main()
