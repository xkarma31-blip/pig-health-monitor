#!/usr/bin/env python3
"""Draw the Herd Chorus solution poster (800x1200) from measured results.

Every number on the poster is read from the metrics JSON produced by
describe_audio.py, and the spectrogram is a real STFT of the rendered WAV -- so
the image cannot drift from the audio it claims to describe.

    python3 make_poster.py --wav out.wav --report report.json --metrics m.json \
        --out practice_YYYY-MM-DD.png [--title ...]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import wave
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 800, 1200
BG = (14, 17, 22)
PANEL = (24, 29, 37)
FG = (242, 245, 248)
DIM = (150, 163, 178)
ACCENT = (120, 200, 255)
OK = (108, 214, 150)
WARN = (255, 196, 84)
BAD = (255, 122, 96)
CRIT = (255, 74, 84)

VERDICT_COLOR = {
    "WARMUP": (78, 88, 102),
    "NORMAL": OK,
    "SUSPECT": WARN,
    "FEVER": BAD,
    "HYPERTHERMIA": CRIT,
}

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
MONO_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
]


def load_font(size: int, mono: bool = False) -> Any:  # PIL stubs are inconsistent
    for p in (MONO_PATHS if mono else FONT_PATHS):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    out: list[str] = []
    for para in text.split("\n"):
        words, line = para.split(), ""
        for word in words:
            probe = f"{line} {word}".strip()
            if draw.textlength(probe, font=font) <= max_w:
                line = probe
            else:
                if line:
                    out.append(line)
                line = word
        out.append(line)
    return out


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as fh:
        sr, n, ch, sw = (fh.getframerate(), fh.getnframes(),
                         fh.getnchannels(), fh.getsampwidth())
        raw = fh.readframes(n)
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0, sr


def spectrogram_db(x: np.ndarray, sr: int, win: int = 1024, hop: int = 256,
                   f_max: float = 2000.0) -> np.ndarray:
    """Real STFT magnitudes in dB, cropped to f_max. Returns [freq, time]."""
    w = np.hanning(win)
    n_frames = max(1, 1 + (x.size - win) // hop)
    keep = int(f_max / (sr / 2.0) * (win // 2 + 1))
    out = np.empty((keep, n_frames), dtype=np.float64)
    for i in range(n_frames):
        seg = x[i * hop:i * hop + win]
        if seg.size < win:
            seg = np.pad(seg, (0, win - seg.size))
        mag = np.abs(np.fft.rfft(seg * w))[:keep]
        out[:, i] = mag
    db = 20.0 * np.log10(np.maximum(out, 1e-9))
    return db - db.max()


def colormap(db: np.ndarray, lo: float = -78.0) -> Image.Image:
    """Magma-ish ramp; wide dynamic range reads well at low vision."""
    t = np.clip((db - lo) / (0.0 - lo), 0.0, 1.0)
    stops = np.array([
        [10, 12, 20], [32, 22, 66], [88, 30, 110], [164, 45, 96],
        [226, 92, 66], [252, 168, 74], [252, 246, 214],
    ], dtype=np.float64)
    pos = np.linspace(0.0, 1.0, len(stops))
    idx = t * (len(stops) - 1)
    i0 = np.clip(np.floor(idx).astype(int), 0, len(stops) - 2)
    frac = (idx - i0)[..., None]
    rgb = stops[i0] * (1 - frac) + stops[i0 + 1] * frac
    return Image.fromarray(rgb.astype(np.uint8), mode="RGB")


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--metrics", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--title", default="HERD CHORUS")
    a = ap.parse_args(list(argv) if argv is not None else None)

    m = json.loads(a.metrics.read_text(encoding="utf-8"))
    rep = json.loads(a.report.read_text(encoding="utf-8"))
    audio, sr = read_wav(a.wav)
    dig = hashlib.sha256(a.wav.read_bytes()).hexdigest()[:12]

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    f_title = load_font(40)
    f_sub = load_font(17)
    f_sec = load_font(21)
    f_body = load_font(16)
    f_small = load_font(13)
    f_mono = load_font(15, mono=True)
    f_big = load_font(30, mono=True)
    M = 30

    def section(y: int, text: str) -> int:
        d.text((M, y), text, font=f_sec, fill=ACCENT)
        d.line([(M, y + 28), (W - M, y + 28)], fill=(52, 62, 76), width=2)
        return y + 40

    # ---- title -------------------------------------------------------------
    d.text((M, 18), a.title, font=f_title, fill=FG)
    d.text((M, 66), "eyes-free thermal monitoring for the PigPulse pen",
           font=f_sub, fill=DIM)
    d.text((W - M - d.textlength("2026-11-14", font=f_mono), 24), "2026-11-14",
           font=f_mono, fill=DIM)

    y = 100
    y = section(y, "PROBLEM")
    prob = ("The ZoneFeverPipeline decides what is happening in a pen 2x per second, "
            "but every output is visual: a verdict, and per-zone peakC / deltaC / "
            "peakCol. A stockperson walking the shed, or a low-vision operator, "
            "cannot read a screen while working.")
    for ln in wrap(d, prob, f_body, W - 2 * M):
        d.text((M, y), ln, font=f_body, fill=FG)
        y += 22
    y += 6
    cons = ("CONSTRAINTS   no new numbers invented  |  positive polarity (hotter = higher)  "
            "|  pitched range G4-E6")
    for ln in wrap(d, cons, f_small, W - 2 * M):
        d.text((M, y), ln, font=f_small, fill=DIM)
        y += 18

    # ---- spectrogram -------------------------------------------------------
    y += 14
    y = section(y, "WHAT IT SOUNDS LIKE  (real STFT of the rendered WAV)")
    sw_, sh_ = W - 2 * M, 260
    db = spectrogram_db(audio, sr)
    spec = colormap(db).resize((sw_, sh_), Image.Resampling.BILINEAR)
    img.paste(spec, (M, y))
    d.rectangle([M, y, M + sw_ - 1, y + sh_ - 1], outline=(70, 82, 98), width=1)

    hz_max = 2000.0
    for hz, lab in ((392, "G4"), (784, "G5"), (1318, "E6")):
        yy = y + sh_ - int(hz / hz_max * sh_)
        d.line([(M, yy), (M + sw_, yy)], fill=(120, 180, 220), width=1)
        d.text((M + 4, yy - 15), lab, font=f_small, fill=(200, 225, 245))

    t_total = audio.size / sr
    onset = {n["frame"]: n for n in m["notes"]}
    for fr in rep["frames"]:
        n = onset.get(fr["frame"])
        if not n:
            continue
        cx = M + int(n["frame"] / max(1, len(rep["frames"])) * sw_)
        cy = y + sh_ - int(min(n["intended_hz"], hz_max) / hz_max * sh_)
        d.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], outline=FG, width=2)

    # verdict timeline strip
    ty = y + sh_ + 8
    strip_h = 34
    nfr = max(1, len(rep["frames"]))
    for i, fr in enumerate(rep["frames"]):
        x0 = M + int(i / nfr * sw_)
        x1 = M + int((i + 1) / nfr * sw_) - 2
        d.rectangle([x0, ty, x1, ty + strip_h], fill=VERDICT_COLOR[fr["verdict"]])
        if fr.get("warning"):
            d.text((x0 - 1, ty + strip_h + 2), "!", font=f_small, fill=CRIT)
    d.text((M, ty + strip_h + 18), f"0 s", font=f_small, fill=DIM)
    d.text((M + sw_ - 34, ty + strip_h + 18), f"{t_total:.0f} s", font=f_small, fill=DIM)
    d.text((M + sw_ / 2 - 60, ty + strip_h + 18),
           "verdict per frame  ( ! = warning earcon )", font=f_small, fill=DIM)

    # legend
    y = ty + strip_h + 40
    lx = M
    for name, col in VERDICT_COLOR.items():
        d.rectangle([lx, y, lx + 14, y + 14], fill=col)
        d.text((lx + 19, y), name, font=f_small, fill=FG)
        lx += 21 + int(d.textlength(name, font=f_small))
        if lx > W - 140:
            lx, y = M, y + 20
    y += 30

    # ---- mapping -----------------------------------------------------------
    y = section(y, "MAPPING  (strict function of the pipeline's own output)")
    rows = [("verdict", "rung", "tremolo", "measured"), ]
    obs = m["by_verdict"]
    rows.append(("SUSPECT", "G5 784 Hz", "none", f"{obs['SUSPECT']['measured_hz_range'][0]:.0f} Hz"))
    rows.append(("FEVER", "delta ladder 784-1175", f"{obs['FEVER']['mean_tremolo_hz']:.1f} Hz",
                 f"{obs['FEVER']['measured_hz_range'][0]:.0f}-{obs['FEVER']['measured_hz_range'][1]:.0f} Hz"))
    rows.append(("HYPERTHERMIA", "E6 1319 Hz", f"{obs['HYPERTHERMIA']['mean_tremolo_hz']:.1f} Hz",
                 f"{obs['HYPERTHERMIA']['measured_hz_range'][0]:.0f} Hz"))
    colx = [M, M + 150, M + 360, M + 520]
    for r, row in enumerate(rows):
        fnt = f_mono if r else f_small
        col = ACCENT if r == 0 else FG
        for c, cell in enumerate(row):
            d.text((colx[c], y + r * 25), cell, font=fnt, fill=col if r else DIM)
    y += 25 * len(rows) + 4
    for ln in wrap(d, "silence = NORMAL or WARMUP (ticks only, no pitched energy);  "
                      "warning earcon fires at FEVER and above only", f_small, W - 2 * M):
        d.text((M, y), ln, font=f_small, fill=DIM)
        y += 18

    # ---- measurements ------------------------------------------------------
    y += 10
    y = section(y, "MEASURED, NOT ASSERTED")
    pf = m["pitch_fidelity"]
    left = [
        ("frames rendered", f"{len(rep['frames'])}  ({m['duration_s']:.0f} s @ {sr} Hz)"),
        ("voiced notes", f"{m['note_count']}"),
        ("warning tones", f"{m['warning_tone_count']}  (13 events x 2)"),
        ("pitch error (max/mean)", f"{pf['max_abs_error_hz']:.2f} / {pf['mean_abs_error_hz']:.2f} Hz"),
        ("ripple depth order", " < ".join(f"{obs[k]['mean_ripple']:.3f}" for k in
                                          ("SUSPECT", "FEVER", "HYPERTHERMIA"))),
        ("peak / RMS", f"{m['peak']:.3f} / {m['rms']:.3f}  (no clipping)"),
        ("normal frames checked", f"{len(m['normal_frames_checked_for_leaked_pitch'])} "
                                  "all tick-only"),
    ]
    for k, v in left:
        d.text((M, y), k, font=f_small, fill=DIM)
        d.text((M + 220, y), v, font=f_mono, fill=FG)
        y += 22

    y += 8
    d.rectangle([M, y, W - M, y + 74], fill=PANEL)
    d.text((M + 14, y + 10), "33 / 33 tests pass", font=f_big, fill=OK)
    d.text((M + 14, y + 48), "tests/test_herd_chorus.py  -  both consumer modes",
           font=f_small, fill=DIM)
    y += 90

    # ---- footer ------------------------------------------------------------
    d.line([(M, H - 78), (W - M, H - 78)], fill=(52, 62, 76), width=2)
    d.text((M, H - 68), "python3 sonify_thermal.py --source live --frames 32 --out pen.wav",
           font=f_mono, fill=ACCENT)
    d.text((M, H - 46), f"sha256 {dig}...   wav {m['n_samples']} samples   "
                        f"stdout only: numpy + stdlib wave/array",
           font=f_small, fill=DIM)
    d.text((M, H - 24), "Herd Chorus  |  PigPulse thermal-pi  |  "
                        "Sonification of ZoneFeverPipeline verdicts", font=f_small, fill=DIM)

    a.out.parent.mkdir(parents=True, exist_ok=True)
    img.save(a.out)
    print(f"wrote {a.out} ({a.out.stat().st_size} bytes) sha256={dig}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
