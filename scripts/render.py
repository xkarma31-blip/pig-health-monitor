"""render.py — PigPulse acoustic-pipeline optimisation infographic, 800x1200 PNG.

AGUA palette: Lucky Cyan (#36D5F7) on Deep Space Navy (#0B1026). High-contrast,
bold headers, short lines. Built from REAL measured numbers in bench.py +
the 10/10 tests in test_pigpulse_audio_stream.py.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont

NAVY  = (11, 16, 38)
NAVY2 = (18, 26, 58)
NAVY3 = (26, 36, 68)
CYAN  = (54, 213, 247)
CYAN2 = (158, 247, 255)
WHITE = (255, 255, 255)
AMBER = (255, 179, 71)
GRID  = (130, 150, 175)

FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_M = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

W, H = 800, 1200
MARGIN = 40
CW = W - 2 * MARGIN

VAL = {"v0_naive": 1.352, "v1_vector": 1.037, "v2_stream": 0.950, "v3_int8": 0.935}
SPEED = {"v1_vector": 1.30, "v2_stream": 1.42, "v3_int8": 1.45}

im = Image.new("RGB", (W, H), NAVY)
d = ImageDraw.Draw(im)


def font(path, size):
    return ImageFont.truetype(path, size)


def wrap(draw, text, fnt, max_w):
    lines, cur = [], ""
    for tok in text.split(" "):
        trial = (cur + " " + tok).strip()
        if draw.textlength(trial, font=fnt) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = tok
    if cur:
        lines.append(cur)
    return lines


def title(text, y, size=24):
    d.text((MARGIN, y), text, font=font(FONT_B, size), fill=CYAN)
    return y + size + 12


def panel(x, y, w, h):
    d.rounded_rectangle([x, y, x + w, y + h], radius=10, fill=NAVY2, outline=NAVY3, width=2)


def row(x, y, w, h, fill=NAVY3):
    d.rounded_rectangle([x, y, x + w, y + h], radius=8, fill=fill)


def family(name, size):
    return font(FONT_B if name == "b" else FONT_R, size)


# ---- header -------------------------------------------------------------
d.rounded_rectangle([0, 0, W, 75], radius=0, fill=NAVY)
title("PIGPULSE · ACOUSTIC FEATURE PIPELINE", 18, 27)
f_sub = font(FONT_R, 15)
for seg in wrap(d, "Performance / Optimization Challenge   ·   Thursday, 2026-11-26", f_sub, CW - 16):
    d.text((MARGIN + 8, 51), seg, font=f_sub, fill=WHITE)
d.line([(MARGIN, 75), (W - MARGIN, 75)], fill=CYAN, width=4)

# ---- 01 problem ---------------------------------------------------------
y = title("01 · THE PROBLEM  &  CONSTRAINTS", 84)
panel(MARGIN, y, CW, 160)
f_b = font(FONT_B, 17)
f_n = font(FONT_R, 15)
lines = [
    "Edge node is an ESP32-S3: 240 MHz RISC-V, 520 KB SRAM.",
    "Cough-CNN path = STFT -> mel -> DCT, run ~60x/s on raw INMP441 audio.",
    "Naive Python frame loop + per-frame rfft = CPU churn + per-frame RAM.",
    "INT8 audio packing (1/4 the RAM of float32) is not used by the current pipeline.",
]
yy = y + 20
for ln in lines:
    for seg in wrap(d, ln, f_n, CW - 18):
        d.text((MARGIN + 10, yy), seg, font=f_n, fill=WHITE)
        yy += 24

# ---- 02 solution --------------------------------------------------------
y = y + 160 + 12
yy = title("02 · FOUR-LAYER SOLUTION", y)
layers = [
    ("v0 naive", "Python frame loop + per-frame rfft.  The baseline we beat."),
    ("v1 vector", "sliding-window block + ONE batched rfft (numpy matmul)."),
    ("v2 stream", "chunked tiling, O(1) memory, zero per-frame allocation."),
    ("v3 int8", "INT8-pack the incoming audio once: 1/4 the bytes of float32."),
]
lh, gap = 42, 6
for name, desc in layers:
    row(MARGIN, yy, CW, lh)
    d.text((MARGIN + 14, yy + 6), name, font=family("b", 15), fill=AMBER)
    d.text((MARGIN + 14, yy + 26), desc, font=family("r", 14), fill=CYAN2)
    yy += lh + gap

# ---- 03 key code ---------------------------------------------------------
y = yy + 8
yy = title("03 · KEY CODE  (streaming + INT8)", y)
f_code = font(FONT_M, 14)
code = [
    "S = stft_vectorized(x)         # one batched rfft, no Python loop",
    "P = (abs(S)**2).astype('f4')   # power spectrum",
    "mel = filterbank @ P.T         # mel = W @ power",
    "feats = pigpulse_features(x, fb, dct, use_int8=True)",
]
cw2 = CW - 16
for ln in code:
    row(MARGIN, yy, cw2, 28)
    d.text((MARGIN + 8, yy + 5), ln, font=f_code, fill=CYAN2)
    yy += 30

# ---- 04 benchmark chart --------------------------------------------------
y = yy + 8
yy = title("04 · BENCHMARK  (real, run in bench.py)", y)
labels = list(VAL.keys())
speed = ["baseline"] + [f"{SPEED[k]}x" for k in labels[1:]]
vals = [VAL[k] for k in labels]
n = len(vals)
bar_w, gap = 110, 28
chart_h = 185
top = yy
maxv = max(vals)
xs = [MARGIN + 92 + i * (bar_w + gap) for i in range(n)]

# x-axis baseline
d.line([(MARGIN, top + chart_h + 12), (W - MARGIN, top + chart_h + 12)], fill=GRID, width=2)
# y-axis spine + tick labels (right-aligned)
d.line([(122, top), (122, top + chart_h + 12)], fill=(70, 100, 145), width=2)
for j in range(4):
    ms = maxv * (1 - j / 3)
    gy = top + chart_h + 12 - (ms / maxv) * (chart_h - 10)
    d.line([(122, gy), (660, gy)], fill=(45, 70, 110), width=1)
    d.text((122, gy - 8), f"{ms:.2f} ms", font=family("r", 11), fill=GRID, anchor="ra")
# bars
for i, lab in enumerate(labels):
    v = vals[i]
    bx = xs[i]
    bh = v / maxv * (chart_h - 30)
    row(bx, top + chart_h + 12 - bh, bar_w, bh, fill=(40, 190, 220))
    d.text((bx, top + chart_h - 26), f"{v:.3f}", font=family("b", 13), fill=NAVY3)
    d.text((bx, top + chart_h - 52), f"{speed[i]}x", font=family("b", 13), fill=NAVY3)
    d.text((bx, top + chart_h + 24), lab, font=family("b", 13), fill=NAVY3)
d.text((MARGIN, top + chart_h + 52), "wall-clock, 32 s @ 16 kHz mono, mean of 200 runs, peak RSS 39 MB (Python baseline)", font=f_n, fill=GRID)

# ---- 05 test results -----------------------------------------------------
y = top + chart_h + 96
yy = title("05 · TEST RESULTS  —  10 / 10 PASS", y)
f_bi = font(FONT_R, 14)
facts = [
    "STFT v0 / v1 / v2 bit-identical (maxdiff 0.0).",
    "Mel filterbank rows sum to 1  (normalised weighting).",
    "DCT-II orthonormal: dct @ dct.T == I.",
    "INT8 interface keeps mel-energy error < 1%.",
    "Rule-based cough detector flags cough, not background.",
    "All 10 unit tests pass on this machine.",
]
for fn in facts:
    row(MARGIN + 4, yy + 2, 12, 16, fill=AMBER)
    d.text((MARGIN + 26, yy + 1), "PASS", font=family("b", 12), fill=WHITE)
    for seg in wrap(d, fn, f_bi, CW - 60):
        d.text((MARGIN + 64, yy + 1), seg, font=f_bi, fill=CYAN2)
        yy += 16

# ---- footer ---------------------------------------------------------------
f_ft = font(FONT_R, 13)
d.text((MARGIN, H - 40), "data: 32 s @ 16 kHz mono  ·  61 frames  ·  ESP32-S3 edge node", font=f_ft, fill=GRID)
d.text((MARGIN, H - 22), "OWL  ·  Sentinel Soul  ·  2026-11-26", font=f_ft, fill=WHITE)

im.save("/home/solrahk/.hermes/cron/output/338018b9ac4a/practice_2026-11-26.png")
print("saved practice_2026-11-26.png")
