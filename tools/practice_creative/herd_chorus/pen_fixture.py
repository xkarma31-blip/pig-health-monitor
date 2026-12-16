#!/usr/bin/env python3
"""Synthetic pen frames + a driver for the REAL PigPulse radiometry pipeline.

Two layers, deliberately separate:

1. `build_pen_sequence()` — a synthetic 32x24 thermal sequence: a stable wall
   band (the drift reference), a pen floor warming slowly, and four animal
   blobs. This layer is FIXTURE DATA, not measured pig data. It exists so the
   pipeline can be exercised end to end without a camera.
2. `drive_pipeline()` — imports the canonical
   `v3-mqtt-pocketbase/backend/thermal-pi/radiometry.py` **unmodified** and runs
   the real `ZoneFeverPipeline` over those frames. Every verdict, zone, delta and
   `peakCol` that reaches the sonifier is produced by production code, not by
   this file.

So the audio is a function of the real decision layer; only the photons are
synthetic. Ground truth for the scenario is one table: what each animal's core
temperature is on each frame.

Run as a script to print the verdict stream as evidence:

    python3 pen_fixture.py --frames 32
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

import numpy as np

W, H = 32, 24

# Resolve the canonical pipeline relative to THIS file, never via Path.home().
# Home-relative was wrong twice over: it breaks when the suite runs as a
# different user (root resolves ~ to /root, so all 8 real-pipeline tests errored
# with "canonical radiometry not found at /root/..."), and it breaks on any
# clone that is not literally ~/pig-health-monitor.
#   tools/practice_creative/herd_chorus/pen_fixture.py
#   └─ parents[0] herd_chorus, [1] practice_creative, [2] tools, [3] repo root
_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_THERMAL_PI = (
    _REPO_ROOT / "v3-mqtt-pocketbase" / "backend" / "thermal-pi")

THERMAL_PI_DIR = Path(os.environ.get(
    "PIGPULSE_THERMAL_PI", _DEFAULT_THERMAL_PI))

# --- scene constants --------------------------------------------------------
WALL_C = 25.0          # rows 0-2: the stable reference region (drift anchor)
FLOOR_START_C = 23.0   # pen floor at frame 0
FLOOR_DRIFT_C = 0.6    # floor warms by this much across the whole sequence
HEALTHY_CORE_C = 38.7  # a healthy pig's core (inside the 38.5-39.5 normal band)
# Blob width. 2.0 px keeps the top-3 mean a usable proxy for core temperature
# (a 1.25 px blob put its own top-3 mean 3.3 C below its core, which is not a
# pig, it is a spike) while still resolving one animal per component.
BLOB_SIGMA_PX = 2.0
DEFAULT_NOISE_C = 0.12  # per-pixel sensor noise (MLX90640 NETD is ~0.1 C class)

# (row, col) of the four animals. Centres stay >2 blob radii apart, or the
# Gaussian fringes merge into one oversize component and extract_zones drops it
# (the pipeline's own documented 271 px / five-animal case). Spread across the
# pen width so the sonifier's left-to-right scan order is meaningful.
ANIMALS: tuple[tuple[int, int], ...] = ((7, 5), (18, 5), (7, 26), (18, 26))

# Frames 0-11 build the per-pixel baseline (warmup is 10 frames).
WARMUP_FRAMES = 12

# Scenario schedule: (first frame inclusive, last frame exclusive, core overrides).
# Anything not overridden is a healthy animal; the windows are disjoint, so the
# end of the last window returns the pen to normal.
SCHEDULE: tuple[tuple[int, int, dict[int, float]], ...] = (
    (0, WARMUP_FRAMES, {}),                                # baseline / warmup
    (WARMUP_FRAMES, WARMUP_FRAMES + 6, {0: 40.6}),          # FEVER (absolute floor)
    (WARMUP_FRAMES + 6, WARMUP_FRAMES + 10, {1: 39.9}),     # SUSPECT (+1.2 over herd)
    (WARMUP_FRAMES + 10, WARMUP_FRAMES + 16, {2: 41.3}),    # HYPERTHERMIA (absolute)
)
DEFAULT_FRAMES = 32


def _scenario_cores(n_frames: int) -> dict[int, list[float]]:
    """Core temperature per animal per frame. The ground truth of the fixture.

    With the pipeline's own thresholds — SUSPECT >= 1.0 C over the reference,
    FEVER >= 1.5 C or >= 40.0 C absolute, HYPERTHERMIA >= 41.0 C absolute — the
    schedule above walks the pen through every verdict the sonifier can voice.
    """
    cores: dict[int, list[float]] = {i: [HEALTHY_CORE_C] * n_frames
                                     for i in range(len(ANIMALS))}
    for lo, hi, overrides in SCHEDULE:
        for f in range(max(0, lo), min(n_frames, hi)):
            for animal, core in overrides.items():
                cores[animal][f] = core
    return cores


def build_pen_sequence(n_frames: int = DEFAULT_FRAMES, seed: int = 20261114
                       ) -> list[np.ndarray]:
    """Return `n_frames` of (24, 32) Celsius frames."""
    if n_frames < 16:
        raise ValueError("need at least 16 frames to exercise warmup + an event")
    rng = np.random.default_rng(seed)
    cores = _scenario_cores(n_frames)
    rows, cols = np.mgrid[0:H, 0:W]

    frames: list[np.ndarray] = []
    for f in range(n_frames):
        floor_c = FLOOR_START_C + FLOOR_DRIFT_C * f / max(1, n_frames - 1)
        frame = np.full((H, W), floor_c, dtype=np.float64)

        for (ar, ac), idx in zip(ANIMALS, range(len(ANIMALS))):
            core = cores[idx][f]
            blob = floor_c + (core - floor_c) * np.exp(
                -(((rows - ar) ** 2 + (cols - ac) ** 2) /
                  (2.0 * BLOB_SIGMA_PX ** 2)))
            frame = np.maximum(frame, blob)

        # Stable wall band: the region the drift compensator tracks.
        frame[:3, :] = WALL_C + rng.normal(0.0, 0.05, size=(3, W))
        frame += rng.normal(0.0, DEFAULT_NOISE_C, size=(H, W))
        frames.append(frame)
    return frames


def load_radiometry(path: Path | None = None):
    """Import the canonical pipeline module by file path, unmodified."""
    src = (path or (THERMAL_PI_DIR / "radiometry.py"))
    if not src.is_file():
        raise FileNotFoundError(f"canonical radiometry not found at {src}")
    if str(src.parent) not in sys.path:
        sys.path.insert(0, str(src.parent))   # it imports numpy only
    spec = importlib.util.spec_from_file_location("pigpulse_radiometry", src)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {src}")
    mod = importlib.util.module_from_spec(spec)
    # Register before executing: @dataclass resolves annotations through
    # sys.modules[cls.__module__], which is None until the module is registered
    # (hard failure on Python 3.14).
    sys.modules["pigpulse_radiometry"] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop("pigpulse_radiometry", None)
        raise
    return mod


def drive_pipeline(frames: Sequence[np.ndarray], ambient_c: float = 28.0,
                   radiometry_path: Path | None = None
                   ) -> list[dict[str, Any]]:
    """Run the real ZoneFeverPipeline over the frames; return its payload stream."""
    mod = load_radiometry(radiometry_path)
    pipe = mod.ZoneFeverPipeline()
    payloads: list[dict[str, Any]] = []
    for i, frame in enumerate(frames):
        payload = pipe.update(np.asarray(frame, dtype=np.float64),
                              t_s=float(i), ambient_c=ambient_c)
        payloads.append(payload)
    return payloads


def summarise(payloads: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compact evidence rows: what the pipeline decided, frame by frame."""
    out = []
    for i, p in enumerate(payloads):
        zones = p.get("zones") or []
        out.append({
            "frame": i,
            "verdict": p.get("verdict"),
            "status": p.get("status"),
            "alerts": p.get("alerts"),
            "zoneCount": p.get("zoneCount"),
            "hotspot": p.get("hotspot"),
            "max": p.get("max"),
            "min": p.get("min"),
            "hottestZoneId": p.get("hottestZoneId"),
            "zones": [{
                "zoneId": z.get("zoneId"),
                "classification": z.get("classification"),
                "reason": z.get("reason"),
                "peakC": z.get("peakC"),
                "deltaC": z.get("deltaC"),
                "deltaHerdC": z.get("deltaHerdC"),
                "peakCol": z.get("peakCol"),
                "areaPx": z.get("areaPx"),
            } for z in zones],
        })
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--frames", type=int, default=DEFAULT_FRAMES)
    ap.add_argument("--seed", type=int, default=20261114)
    ap.add_argument("--out", type=Path, help="write the evidence JSON here")
    ap.add_argument("--radiometry", type=Path, help="override pipeline path")
    args = ap.parse_args(list(argv) if argv is not None else None)

    frames = build_pen_sequence(n_frames=args.frames, seed=args.seed)
    payloads = drive_pipeline(frames, radiometry_path=args.radiometry)
    rows = summarise(payloads)
    hist: dict[str, int] = {}
    for r in rows:
        hist[str(r["verdict"])] = hist.get(str(r["verdict"]), 0) + 1

    text = "\n".join(
        f"f{r['frame']:02d} {str(r['verdict']):>13} zones={r['zoneCount']} "
        f"hotspot={r['hotspot']} " +
        " ".join(f"[z{z['zoneId']} {z['classification']}"
                 f" {z['reason']} peak={z['peakC']} d={z['deltaC']}"
                 f" herd={z['deltaHerdC']} col={z['peakCol']} px={z['areaPx']}]"
                 for z in r["zones"])
        for r in rows)
    print(f"pipeline: {THERMAL_PI_DIR / 'radiometry.py'}")
    print(text)
    print("verdict histogram:", json.dumps(hist))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(
            {"frames": rows, "histogram": hist,
             "scenario": {"animals": ANIMALS, "healthy_core_c": HEALTHY_CORE_C,
                          "blob_sigma_px": BLOB_SIGMA_PX,
                          "warmup_frames": WARMUP_FRAMES, "n_frames": args.frames,
                          "seed": args.seed}},
            indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
