#!/usr/bin/env python3
"""
Render the 2026-12-06 PigPulse thermal-review practice card.

Reads tools/review/out/thermal_review_2026-12-06.json and writes a
800 x 1200 PNG for the afternoon practice session.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 800, 1200
BG = (14, 17, 22)
CARD = (24, 29, 38)
CARD2 = (30, 37, 48)
WHITE = (238, 242, 246)
MUTED = (154, 166, 182)
CYAN = (76, 201, 240)
YELLOW = (255, 209, 102)
RED = (239, 71, 111)
GREEN = (6, 214, 160)
LINE = (52, 62, 76)

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / name), size)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont,
         max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for word in words:
        candidate = f"{cur} {word}".strip()
        if draw.textlength(candidate, font=fnt) <= max_w:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


def bullets(draw: ImageDraw.ImageDraw, x: int, y: int, width: int,
            items: list[str], fnt: ImageFont.FreeTypeFont,
            accent: tuple[int, int, int], line_h: int = 17,
            gap: int = 8, marker: str = "•") -> int:
    for item in items:
        draw.rectangle([x, y + 3, x + 6, y + 9], fill=accent)
        lines = wrap(draw, item, fnt, width - 16)
        for i, line in enumerate(lines):
            draw.text((x + 14, y + i * line_h), line, font=fnt, fill=WHITE if i == 0 else MUTED)
        y += len(lines) * line_h + gap
    return y


def section_header(draw: ImageDraw.ImageDraw, x: int, y: int, text: str,
                  accent: tuple[int, int, int]) -> int:
    draw.rectangle([x, y, x + 8, y + 24], fill=accent)
    draw.text((x + 20, y - 2), text, font=font("DejaVuSans-Bold.ttf", 21), fill=WHITE)
    draw.line([x, y + 34, W - 40, y + 34], fill=LINE, width=1)
    return y + 46


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", type=Path,
                        default=Path(__file__).resolve().parent / "out" / "thermal_review_2026-12-06.json")
    parser.add_argument("--out", type=Path,
                        default=Path.home() / ".hermes/cron/output/338018b9ac4a/practice_2026-12-06.png")
    args = parser.parse_args()

    data = json.loads(args.json.read_text(encoding="utf-8"))
    live = data["live"]

    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    # Header
    draw.text((40, 30), "PIGPULSE THERMAL AUDIT", font=font("DejaVuSans-Bold.ttf", 30), fill=WHITE)
    draw.text((40, 74), "Sunday Review & Reflection  ·  2026-12-06  ·  independent band-limited oracle",
              font=font("DejaVuSans.ttf", 15), fill=MUTED)
    draw.line([40, 108, W - 40, 108], fill=LINE, width=1)

    y = 130
    y = section_header(draw, 40, y, "THE PROBLEM", RED)
    problems = [
        "Audit 2026-11-02 found the code divides Celsius by ε^0.25: +0.21 °C instead of the Kelvin +1.74 °C.",
        "The Kelvin-only value is the 0 K limit. At a 30 °C reflected temperature the full equation gives +0.18 °C.",
        "The 6 × 5 cm pixel is the 55° variant. The specified 110° part is 17.9 × 12.8 cm per pixel at 2 m.",
        "Battery figures conflict: 9.4 mA → 170 h and 30 mA → 53 h. The duty-cycle model supports ~9.4 mA.",
        "“SS hurts deep learning” is contradicted by SS-ESC 2024 and the 2026 pig-cough spatial-localisation paper.",
    ]
    y = bullets(draw, 40, y, W - 80, problems, font("DejaVuSans.ttf", 14), RED, line_h=18, gap=7)

    y += 8
    y = section_header(draw, 40, y, "SOLUTION APPROACH", CYAN)
    solutions = [
        "Independent 8–14 µm band-limited Planck oracle, NumPy + stdlib only. No SciPy, OpenCV, or pandas.",
        "Differential test against live radiometry.py: full, kelvin_div, celsius_div, plus the pipeline guard.",
        "On-axis D110/D55 pixel geometry at 1–3 m, and a check of the CANON 12 × 10 cm approximation.",
        "Duty-cycle battery reconciliation: 260 mA active + 1 mA sleep at 10 s / 310 s = 9.36 mA average.",
        "Guard test: eps_here ≠ 1.0 is refused; double correction is ~4.07 °C at ε = 0.95.",
    ]
    y = bullets(draw, 40, y, W - 80, solutions, font("DejaVuSans.ttf", 14), CYAN, line_h=18, gap=7)

    y += 6
    y = section_header(draw, 40, y, "CODE HIGHLIGHTS", YELLOW)
    draw.rectangle([40, y, W - 40, y + 150], fill=CARD, outline=LINE)
    code = [
        "T_meas^4 = eps*T_obj^4 + (1-eps)*T_refl^4",
        "T_obj = [(T_meas^4 - (1-eps)*T_refl^4) / eps]^0.25",
        "T/eps^0.25      # only valid at T_refl = 0 K",
        "",
        "if abs(eps_here - 1.0) > 1e-9:",
        "    raise ValueError(\"driver already corrected; double-correction\")",
    ]
    mono = font("DejaVuSansMono.ttf", 14)
    cy = y + 18
    for line in code:
        draw.text((58, cy), line, font=mono, fill=YELLOW if line.startswith("T_") or line.startswith("if") else MUTED)
        cy += 23
    y += 170

    y = section_header(draw, 40, y, "TEST RESULTS", GREEN)
    rows = [
        ("Oracle tests (independent band model)", "15 / 15 pass"),
        ("Live test_radiometry.py", "66 / 66 pass"),
        ("Full thermal suite", "177 run · 2 import errors (paho, pytest)"),
        ("Full vs Kelvin @ 30 °C", "+0.183 vs +1.738 °C"),
        ("Full vs Celsius @ 30 °C", "+0.183 vs +0.215 °C"),
        ("Band-limited vs T^4 @ 30 °C", "0.0009 °C residual"),
        ("D110 pixel @ 2 m", "17.85 × 12.79 cm"),
        ("CANON 12 × 10 cm approximation", "−32.8% width"),
    ]
    row_y = y + 4
    for i, (label, value) in enumerate(rows):
        if i % 2 == 0:
            draw.rectangle([40, row_y, W - 40, row_y + 25], fill=CARD)
        draw.text((56, row_y + 5), label, font=font("DejaVuSans.ttf", 13), fill=WHITE)
        draw.text((W - 260, row_y + 5), value, font=font("DejaVuSans.ttf", 13), fill=GREEN if i < 2 else YELLOW)
        row_y += 25

    # Small bar chart: correction magnitudes at the two operating points.
    chart_y = 970
    draw.text((40, chart_y - 34), "Emissivity correction magnitude (C)",
              font=font("DejaVuSans-Bold.ttf", 14), fill=WHITE)
    base = chart_y + 92
    max_h = 68
    scale = 2.0
    bars = [
        ("Full eq. @30C", 0.1834, GREEN),
        ("Celsius bug @30C", 0.2147, YELLOW),
        ("Kelvin shortcut @0K", 1.7380, RED),
    ]
    bar_w = 150
    gap = 40
    total = len(bars) * bar_w + (len(bars) - 1) * gap
    start_x = (W - total) // 2
    for i, (label, value, color) in enumerate(bars):
        h = max(3, int(value / scale * max_h))
        x = start_x + i * (bar_w + gap)
        draw.rectangle([x, base - h, x + bar_w, base], fill=color)
        draw.text((x + 10, base + 8), label, font=font("DejaVuSans.ttf", 11), fill=WHITE)
        draw.text((x + 10, base - h - 20), f"{value:.3f}", font=font("DejaVuSans.ttf", 11), fill=color)

    # Bottom takeaway.
    y2 = 1090
    draw.rectangle([40, y2, W - 40, y2 + 82], fill=CARD2, outline=CYAN)
    draw.text((58, y2 + 10), "WHAT THIS MEANS", font=font("DejaVuSans-Bold.ttf", 15), fill=CYAN)
    draw.text((58, y2 + 38), "The audit found the right class of bug. The live code already owns the full",
              font=font("DejaVuSans.ttf", 13), fill=WHITE)
    draw.text((58, y2 + 60), "reflected-temperature equation and refuses Python-side double correction.",
              font=font("DejaVuSans.ttf", 13), fill=WHITE)
    draw.text((58, y2 + 82), "The 1.74 C figure is a 0 K bound, not the barn operating point.",
              font=font("DejaVuSans.ttf", 13), fill=YELLOW)

    draw.line([40, 1190, W - 40, 1190], fill=LINE, width=1)
    draw.text((40, 1196), "No hardware claims: modeled values, live-code differential, and spec-sheet numbers only.",
              font=font("DejaVuSans.ttf", 11), fill=MUTED)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    img.save(args.out)
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
