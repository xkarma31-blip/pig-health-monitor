#!/usr/bin/env python3
"""Measure what a rendered Herd Chorus file actually contains.

Reads the WAV back off disk (not the in-memory array) and verifies the written
bytes carry the mapping: per-frame notes are measured for fundamental frequency
and envelope ripple, normal frames are checked for want of pitched energy, and
the pipeline's verdict timeline is compared against the voiced notes.

    python3 describe_audio.py --wav out.wav --report report.json [--json m.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path
from typing import Any, Sequence

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sonify_thermal import (SEVERITY, band_energy, envelope_ripple,  # noqa: E402
                            modulation_rate_hz, rms, spectral_peak_hz)

NOTE_BAND = (392.0, 1320.0)      # the ladder's own range
TICK_HZ = 196.0


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as fh:
        sr = fh.getframerate()
        raw = fh.readframes(fh.getnframes())
        ch = fh.getnchannels()
        sw = fh.getsampwidth()
    if sw != 2 or ch != 1:
        raise ValueError(f"expected mono 16-bit, got {ch}ch/{sw*8}bit")
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0, sr


def measure(wav_path: Path, report_path: Path) -> dict[str, Any]:
    audio, sr = read_wav(wav_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    frames = report["frames"]

    notes: list[dict[str, Any]] = []
    silent_frames: list[dict[str, Any]] = []
    for fr in frames:
        for v in fr["voices"]:
            a = int(round(v["t_s"] * sr))
            b = min(len(audio), a + int(round(v["dur_s"] * sr)))
            seg = audio[a:b]
            notes.append({
                "frame": fr["frame"], "verdict": v["verdict"],
                "intended_hz": round(v["hz"], 2),
                "measured_hz": round(spectral_peak_hz(seg, sr, 300.0, 1500.0), 2),
                "ripple": round(envelope_ripple(seg, sr), 4),
                "tremolo_hz": round(modulation_rate_hz(seg, sr), 2)
                if v["tremolo_hz"] > 0 else 0.0,
                "intended_tremolo_hz": v["tremolo_hz"],
                "amp": v["amp"],
                "zone_id": v["zone_id"],
            })
        if not fr["voices"]:
            # a normal frame must not leak pitched energy: only the tick
            a = int(round(fr["frame"] * report["frames"][0]["cycle_s"] * sr))
            b = min(len(audio), a + int(round(fr["cycle_s"] * sr)))
            seg = audio[a:b]
            silent_frames.append({
                "frame": fr["frame"], "verdict": fr["verdict"],
                "note_band_energy": round(band_energy(seg, *NOTE_BAND, sr), 6),
                "tick_band_energy": round(band_energy(seg, 150.0, 260.0, sr), 6),
                "peak": round(float(np.max(np.abs(seg))), 5),
            })

    err_hz = [abs(n["measured_hz"] - n["intended_hz"]) for n in notes]
    by_verdict: dict[str, dict[str, Any]] = {}
    for n in notes:
        key = n["verdict"]
        bucket = by_verdict.setdefault(key, {"count": 0, "hz": [], "ripple": [],
                                             "tremolo": []})
        bucket["count"] += 1
        bucket["hz"].append(n["measured_hz"])
        bucket["ripple"].append(n["ripple"])
        bucket["tremolo"].append(n["tremolo_hz"])
    for key, b in by_verdict.items():
        b["measured_hz_range"] = [min(b["hz"]), max(b["hz"])]
        b["mean_ripple"] = round(float(np.mean(b["ripple"])), 4)
        b["mean_tremolo_hz"] = round(float(np.mean([t for t in b["tremolo"] if t])), 2) \
            if any(b["tremolo"]) else 0.0
        b.pop("hz"), b.pop("ripple"), b.pop("tremolo")

    return {
        "wav": str(wav_path),
        "sample_rate": sr,
        "n_samples": int(audio.size),
        "duration_s": round(audio.size / sr, 3),
        "peak": round(float(np.max(np.abs(audio))), 5),
        "rms": round(rms(audio), 5),
        "crest_factor": round(float(np.max(np.abs(audio)) /
                                    max(1e-12, rms(audio))), 3),
        "note_count": len(notes),
        "warning_tone_count": sum(1 for e in report["events"]
                                  if e["kind"] == "warning_tone"),
        "verdict_histogram": report["histogram"],
        "pitch_fidelity": {
            "max_abs_error_hz": round(max(err_hz), 3) if err_hz else 0.0,
            "mean_abs_error_hz": round(float(np.mean(err_hz)), 3) if err_hz else 0.0,
            "n_measured": len(err_hz),
        },
        "by_verdict": by_verdict,
        "normal_frames_checked_for_leaked_pitch": silent_frames,
        "notes": notes,
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(list(argv) if argv is not None else None)
    m = measure(a.wav, a.report)
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
    brief = {k: v for k, v in m.items()
             if k not in ("notes", "normal_frames_checked_for_leaked_pitch")}
    print(json.dumps(brief, indent=2))
    deltas = [abs(s["note_band_energy"] - s["tick_band_energy"])
              for s in m["normal_frames_checked_for_leaked_pitch"]]
    if deltas:
        print(f"normal frames: {len(deltas)} checked, tick energy > note energy "
              f"in {sum(1 for s in m['normal_frames_checked_for_leaked_pitch'] if s['tick_band_energy'] > s['note_band_energy'])}"
              f" of them")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
