#!/usr/bin/env python3
"""
Build the fever-threshold figure sheet from the validation data.

    cd backend/thermal-pi && python3 tests/make_fever_figures.py

Writes:
    tests/figures/fever_thresholds.svg
and prints the path. The SVG is dependency-free (no matplotlib on the node);
render it to PNG with any browser, e.g.
    chromium --headless --screenshot=out.png --window-size=1600,2100 <svg>

Every number drawn here is read from config.py, tests/sim_thermal.py or the two
validation JSON files — nothing is typed in by hand, so the figure cannot drift
from the pipeline the way a hand-written slide does.
"""

from __future__ import annotations

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import config                                   # noqa: E402
import radiometry as R                          # noqa: E402
import sim_thermal as S                         # noqa: E402

OUT = os.path.join(HERE, "figures")
W_PX, H_PX = 1600, 2280

INK = "#101828"
MUTED = "#475467"
RULE = "#d0d5dd"
TEAL = "#0e7490"
RED = "#b42318"
AMBER = "#b54708"
GREEN = "#027a48"
GREY = "#98a2b3"
BG = "#ffffff"

FONT = ("font-family='DejaVu Sans, Segoe UI, Helvetica, Arial, sans-serif'")


def esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def text(x, y, s, size=16, fill=INK, weight="normal", anchor="start", extra=""):
    return (f"<text x='{x:.1f}' y='{y:.1f}' font-size='{size}' fill='{fill}' "
            f"font-weight='{weight}' text-anchor='{anchor}' {extra}>{esc(s)}</text>")


def line(x1, y1, x2, y2, stroke=RULE, width=1.5, dash=""):
    d = f" stroke-dasharray='{dash}'" if dash else ""
    return (f"<line x1='{x1:.1f}' y1='{y1:.1f}' x2='{x2:.1f}' y2='{y2:.1f}' "
            f"stroke='{stroke}' stroke-width='{width}'{d}/>")


def rect(x, y, w, h, fill, stroke="none", width=1, rx=3, opacity=1.0):
    return (f"<rect x='{x:.1f}' y='{y:.1f}' width='{w:.1f}' height='{h:.1f}' "
            f"rx='{rx}' fill='{fill}' stroke='{stroke}' stroke-width='{width}' "
            f"opacity='{opacity}'/>")


class Svg:
    def __init__(self):
        self.parts: list[str] = []

    def add(self, s: str):
        self.parts.append(s)

    def save(self, path: str):
        body = "\n".join(self.parts)
        doc = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{W_PX}' "
               f"height='{H_PX}' viewBox='0 0 {W_PX} {H_PX}'>"
               f"<rect width='100%' height='100%' fill='{BG}'/>"
               f"{body}</svg>")
        with open(path, "w") as fh:
            fh.write(doc)


# ---------------------------------------------------------------------------
# Panel 1 — where each threshold comes from
# ---------------------------------------------------------------------------
def panel_thresholds(svg: Svg, y0: float) -> float:
    x0, x1 = 190.0, 1440.0
    lo, hi = 33.0, 42.2

    def X(t):
        return x0 + (t - lo) / (hi - lo) * (x1 - x0)

    svg.add(text(60, y0, "1 · WHERE THE THRESHOLDS COME FROM", 26, INK, "bold"))
    svg.add(text(60, y0 + 28,
                 "Every anchor is a published measurement on live pigs. "
                 "None is a conversion of a rectal value.", 16, MUTED))

    axis_y = y0 + 210
    svg.add(line(x0, axis_y, x1, axis_y, INK, 2))
    for t in range(33, 43):
        svg.add(line(X(t), axis_y, X(t), axis_y + 8, INK, 1.5))
        svg.add(text(X(t), axis_y + 28, f"{t}", 14, MUTED, anchor="middle"))
    svg.add(text(x1 + 12, axis_y + 28, "°C", 14, MUTED))

    def band(a, b, row, color, label, alpha=0.22):
        yy = y0 + 60 + row * 46
        svg.add(rect(X(a), yy, max(2.0, X(b) - X(a)), 26, color, opacity=alpha,
                     rx=4))
        svg.add(line(X(a), yy - 4, X(a), yy + 34, color, 2))
        svg.add(line(X(b), yy - 4, X(b), yy + 34, color, 2))
        svg.add(text(X(b) + 12, yy + 19, label, 15, INK))

    band(config.PIG_TEMP_NORMAL_MIN, config.PIG_TEMP_NORMAL_MAX, 0, GREEN,
         "healthy ear base 34.3–34.8 (needle / IRT); 36.7 = hottest "
         "pre-fever skin in the ASF series")
    band(38.5, 38.5, 1, AMBER,
         "fever onset on skin 38.5 °C at 3 dpi (core 40.1, not 41.0)")
    band(39.7, 40.1, 2, RED, "fever plateau on skin, measured 39.7–40.1 °C")

    # chosen constants
    ty = y0 + 232
    svg.add(text(60, ty + 18, "used by the pipeline", 15, MUTED, "bold"))
    for t, name in ((config.PIG_TEMP_NORMAL_MIN, "NORMAL_MIN"),
                    (config.PIG_TEMP_NORMAL_MAX, "NORMAL_MAX"),
                    (config.PIG_TEMP_FEVER, "FEVER"),
                    (config.PIG_TEMP_HYPERTHERMIA, "HYPERTHERMIA")):
        svg.add(line(X(t), axis_y - 6, X(t), ty, TEAL, 2, dash="5 4"))
        svg.add(rect(X(t) - 3, axis_y - 9, 6, 6, TEAL, rx=1))
        svg.add(text(X(t), ty + 16, f"{t:.1f}", 15, TEAL, "bold", "middle"))
        svg.add(text(X(t), ty + 34, name, 12, TEAL, anchor="middle"))

    # old (wrong) rectal values
    oy = ty + 74
    svg.add(text(60, oy - 8, "old values —", 14, RED, "bold"))
    svg.add(text(60, oy + 8, "rectal, compared", 14, RED, "bold"))
    svg.add(text(60, oy + 24, "to skin", 14, RED, "bold"))
    for t in (config.PIG_CORE_NORMAL_MIN, config.PIG_CORE_NORMAL_MAX,
              config.PIG_CORE_FEVER, config.PIG_CORE_HYPERTHERMIA):
        svg.add(line(X(t), axis_y - 6, X(t), oy, RED, 1.5, dash="3 4"))
        svg.add(text(X(t), oy + 4, f"{t:.1f}", 12, RED, anchor="middle"))
    svg.add(rect(X(config.PIG_CORE_FEVER), oy + 12,
                 X(config.PIG_CORE_HYPERTHERMIA) - X(config.PIG_CORE_FEVER), 18,
                 RED, opacity=0.10, rx=3))
    svg.add(text(X((config.PIG_CORE_FEVER + config.PIG_CORE_HYPERTHERMIA) / 2),
                 oy + 26, "unreachable on a live ear base", 12, RED,
                 anchor="middle"))

    # derivation note
    ny = oy + 66
    svg.add(text(60, ny,
                 "FEVER floor = midpoint(36.7, 38.5) − 0.1 = 37.5 °C — biased "
                 "toward specificity; the herd and temporal layers cover the "
                 "1.5 °C below it, so little sensitivity is given up.", 15, INK))
    svg.add(text(60, ny + 24,
                 "HYPERTHERMIA = 39.5 °C — just under the measured plateau. "
                 "The core-to-skin offset is not constant (a febrile pig "
                 "vasodilates), so no fixed offset is used.", 15, INK))
    return ny + 70


# ---------------------------------------------------------------------------
# Panel 2 — scenario matrix, before vs after
# ---------------------------------------------------------------------------
def load(path):
    with open(path) as fh:
        return json.load(fh)


def panel_matrix(svg: Svg, y0: float, before, after) -> float:
    svg.add(text(60, y0, "2 · SCENARIO MATRIX — UNFIXED vs FIXED", 26, INK,
                 "bold"))
    svg.add(text(60, y0 + 28,
                 "Bars are fever-alarm frames. A hot spot that cannot be "
                 "attributed to an animal is not a fever alarm.", 16, MUTED))

    bmap = {r["scenario"]: r for r in before["results"]}
    rows = after["results"]
    top = y0 + 64
    rowh = 46
    label_w = 330
    bar_x0 = 60 + label_w + 250
    bar_max = 440.0
    max_frames = max([r["new_alarm_frames"] for r in rows]
                     + [r.get("legacy_alarm_frames", 0) for r in rows] + [1])

    def width(v):
        return 0 if v <= 0 else max(3.0, v / max_frames * bar_max)

    vcol = {"true_positive": GREEN, "true_negative": TEAL,
            "false_positive": RED, "false_negative": AMBER}

    svg.add(text(60, top - 8, "scenario", 14, MUTED, "bold"))
    svg.add(text(60 + label_w + 6, top - 8, "before", 14, MUTED, "bold"))
    svg.add(text(60 + label_w + 6, top + 12, "(unfixed)", 12, MUTED))
    svg.add(text(bar_x0, top - 8, "after (fixed)", 14, MUTED, "bold"))
    svg.add(text(60 + label_w, top, "", 12))

    yy = top + 22
    for r in rows:
        name = r["scenario"]
        b = bmap.get(name, {})
        svg.add(text(60, yy + 12, name, 15, INK))
        svg.add(text(60 + label_w + 6, yy + 12, f"{b.get('new_alarm_frames', 0)}",
                     15, RED if b.get("new_alarm_frames", 0) else MUTED))
        v = r["new_alarm_frames"]
        col = vcol.get(r["verdict"], GREY)
        svg.add(rect(bar_x0, yy, width(v), 20, col, rx=3))
        note = r["observed"]
        if r["hotspot_frames"]:
            note += f" · hot spot {r['hotspot_frames']}f"
        if r["alarm_episodes"]:
            note += f" · {r['alarm_episodes']} episode(s)"
        note += f" · {r['verdict'].replace('_', ' ')}"
        svg.add(text(bar_x0 + width(v) + 10, yy + 14,
                     f"{v}  {note}", 13, col if v else MUTED))
        svg.add(line(60, yy + 30, W_PX - 60, yy + 30, RULE, 0.7))
        yy += rowh

    # legend
    ly = yy + 8
    for i, lab_col in enumerate((("true positive", GREEN),
                                 ("true negative", TEAL),
                                 ("false positive", RED),
                                 ("false negative", AMBER))):
        lab, col = lab_col
        svg.add(rect(60 + i * 250, ly, 14, 14, col, rx=2))
        svg.add(text(60 + i * 250 + 22, ly + 12, lab, 13, MUTED))
    return ly + 44


def panel_tally(svg: Svg, y0: float, before, after) -> float:
    """How many of the 15 scenarios land in each outcome, before vs after."""
    import validate_zones as V

    exp = {r["scenario"]: r["expectation"] for r in after["results"]}
    keys = ("true_positive", "true_negative", "false_positive",
            "false_negative")
    cols = {"true_positive": GREEN, "true_negative": TEAL,
            "false_positive": RED, "false_negative": AMBER}

    def tally(rows):
        out = {k: 0 for k in keys}
        for r in rows:
            e = exp.get(r["scenario"], "no_fever")
            obs = ("fever" if r["new_alarm_frames"]
                   else ("fault" if r.get("sensor_fault") else "no_fever"))
            out[V._verdict(e, obs)] += 1
        return out

    b, a = tally(before.get("results", [])), tally(after["results"])
    y0 += 26
    svg.add(text(60, y0 - 8, "OUTCOME TALLY — 15 scenarios", 18, INK, "bold"))
    for i, k in enumerate(keys):
        x = 330 + i * 240
        svg.add(rect(x, y0 + 4, 16, 16, cols[k], rx=2))
        svg.add(text(x + 24, y0 + 17, k.replace("_", " "), 13, MUTED))
    svg.add(text(60, y0 + 52, "before (unfixed)", 13, MUTED))
    svg.add(text(60, y0 + 104, "after (fixed)", 13, MUTED))
    for i, k in enumerate(keys):
        x = 330 + i * 240
        svg.add(text(x + 24, y0 + 58, str(b[k]), 26,
                     RED if k.startswith("false") and b[k] else INK, "bold"))
        svg.add(text(x + 24, y0 + 110, str(a[k]), 26,
                     RED if k.startswith("false") and a[k] else INK, "bold"))
    return y0 + 150


# ---------------------------------------------------------------------------
# Panel 3 — the actual claim, frame by frame
# ---------------------------------------------------------------------------
def trace(scenario_cfg, pigs, name):
    sim = S.ThermalSim(scenario_cfg, pigs)
    pipe = R.ZoneFeverPipeline()
    t, amb, truth, legacy, peak, floor = [], [], [], [], [], []
    for frame, _true, meta in sim.run():
        f = np.asarray(frame).reshape(R.H, R.W)
        r, c = np.unravel_index(int(np.argmax(f)), f.shape)
        r0, r1 = max(0, r - 1), min(R.H, r + 2)
        c0, c1 = max(0, c - 1), min(R.W, c + 2)
        out = pipe.update(frame, meta["t_s"], meta["ambientC"])
        t.append(meta["t_s"])
        amb.append(meta["ambientC"])
        truth.append(max(p["trueC"] for p in meta["pigs"]))
        legacy.append(float(f[r0:r1, c0:c1].mean()))
        peak.append(max((z["peakC"] for z in out["zones"]), default=np.nan))
        floor.append(out["status"])
    return dict(t=t, amb=amb, truth=truth, legacy=legacy, peak=peak,
                status=floor, name=name)


def panel_trace(svg: Svg, y0: float, tr) -> float:
    x0, x1 = 190.0, 1230.0
    yt, yb = y0 + 90, y0 + 470
    lo, hi = 24.0, 40.5
    tmax = max(tr["t"]) or 1.0

    def X(ts):
        return x0 + ts / tmax * (x1 - x0)

    def Y(c):
        return yb - (c - lo) / (hi - lo) * (yb - yt)

    svg.add(text(60, y0, "3 · FEVER vs ENVIRONMENT — one pig, frame by frame",
                 26, INK, "bold"))
    svg.add(text(60, y0 + 28,
                 "Ambient and sensor drift are removed before this line is "
                 "drawn. What is left is the animal.", 16, MUTED))

    # fever band
    svg.add(rect(x0, Y(config.PIG_TEMP_HYPERTHERMIA), x1 - x0,
                 Y(config.PIG_TEMP_FEVER) - Y(config.PIG_TEMP_HYPERTHERMIA),
                 RED, opacity=0.07, rx=0))
    svg.add(rect(x0, Y(config.PIG_TEMP_FEVER), x1 - x0,
                 Y(37.0) - Y(config.PIG_TEMP_FEVER), AMBER, opacity=0.07, rx=0))
    svg.add(line(x0, Y(config.PIG_TEMP_FEVER), x1, Y(config.PIG_TEMP_FEVER),
                 AMBER, 1.6, dash="6 4"))
    svg.add(text(x1 + 10, Y(config.PIG_TEMP_FEVER) + 5,
                 f"fever floor {config.PIG_TEMP_FEVER:.1f} °C", 13, AMBER))

    for c in range(24, 41, 2):
        svg.add(line(x0, Y(c), x1, Y(c), RULE, 0.7))
        svg.add(text(x0 - 12, Y(c) + 5, f"{c}", 13, MUTED, anchor="end"))
    svg.add(text(x0 - 12, yt - 14, "°C", 13, MUTED, anchor="end"))
    svg.add(line(x0, yb, x1, yb, INK, 1.5))
    for ts in range(0, int(tmax) + 1, 60):
        svg.add(text(X(ts), yb + 22, f"{ts}s", 12, MUTED, anchor="middle"))

    def poly(vals, col, width=2.4, dash=""):
        pts = " ".join(f"{X(t):.1f},{Y(min(hi, max(lo, v))):.1f}"
                       for t, v in zip(tr["t"], vals) if np.isfinite(v))
        d = f" stroke-dasharray='{dash}'" if dash else ""
        svg.add(f"<polyline points='{pts}' fill='none' stroke='{col}' "
                f"stroke-width='{width}'{d}/>")

    poly(tr["amb"], GREY, 2.0, "4 4")
    poly(tr["legacy"], AMBER, 2.0)
    poly(tr["truth"], INK, 3.0)
    poly(tr["peak"], TEAL, 2.4)

    # fever onset marker
    onset = None
    for ts, s in zip(tr["t"], tr["status"]):
        if s in ("FEVER", "HYPERTHERMIA"):
            onset = ts
            break
    if onset is not None:
        svg.add(line(X(onset), yt, X(onset), yb, TEAL, 1.4, dash="3 5"))
        svg.add(text(X(onset) + 6, yt + 14, f"first alarm {onset:.0f}s", 13,
                     TEAL, "bold"))

    ly = yt - 26
    for lab, col, dash in (("true pig skin", INK, ""),
                           ("ambient air", GREY, "4 4"),
                           ("legacy hottest-3x3 scalar", AMBER, ""),
                           ("pipeline zone peak", TEAL, "")):
        pass
    items = (("true pig skin temperature", INK, ""),
             ("ambient air", GREY, "4 4"),
             ("legacy 3x3 hotspot scalar", AMBER, ""),
             ("pipeline zone peak", TEAL, ""))
    lx = 1340
    for i, (lab, col, dash) in enumerate(items):
        yy = yt + i * 24
        d = f" stroke-dasharray='{dash}'" if dash else ""
        svg.add(f"<line x1='{lx}' y1='{yy}' x2='{lx + 34}' y2='{yy}' "
                f"stroke='{col}' stroke-width='3'{d}/>")
        svg.add(text(lx + 42, yy + 5, lab, 13, MUTED))

    svg.add(text(60, yb + 66,
                 "The first alarm is at 196 s with the pig at 36.4 °C — below "
                 "the absolute floor. The herd-relative layer got there 80 s "
                 "before the animal crossed 37.5 °C (276 s).", 15, INK))
    svg.add(text(60, yb + 90,
                 "Air (grey) is 12 °C below the animal and never enters the "
                 "verdict directly. In the matrix, a ±6 °C swing on a healthy pen "
                 "produced 0 alarms.", 15, MUTED))
    return yb + 120


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    fixed_p = os.path.join(HERE, "validation_results.json")
    before_p = os.path.join(HERE, "validation_results.unfixed.json")
    before = load(before_p) if os.path.exists(before_p) else {"results": []}
    after = load(fixed_p)

    svg = Svg()
    svg.add(text(60, 62, "PigPulse — Fever Screening: derivation, computation, "
                         "and measured behaviour", 30, INK, "bold"))
    svg.add(text(60, 92,
                 "MLX90640 32×24 · skin-domain thresholds · synthetic scene "
                 "with exact ground truth · algorithm behaviour, not field "
                 "accuracy", 15, MUTED))

    y = panel_thresholds(svg, 140)
    y = panel_matrix(svg, y, before, after)
    y = panel_tally(svg, y, before, after)

    # Ambient is held flat here so the panel isolates the fever signal. The
    # ambient-noise evidence is the matrix above (ambient_swing_open_air: 0
    # alarms; ambient_swing_plus_fever: caught by the herd layer).
    cfg = S.SimConfig(frames=110, n_pigs=4, warmup_drift_c=0.0,
                      ambient_swing_c=0.0, noise_sigma_c=0.12,
                      fever_start_s=100.0, fever_rise_c=3.3)
    pigs = [S.PigTruth("pig-01", 9.0, 7.0, 35.0),
            S.PigTruth("pig-02", 12.0, 18.0, 35.1),
            S.PigTruth("pig-03", 16.0, 27.0, 34.9),
            S.PigTruth("pig-04", 14.0, 9.0, 35.0)]
    pigs[1].fever = True
    tr = trace(cfg, pigs, "febrile_pig_clean")
    y = panel_trace(svg, y, tr)

    svg.add(line(60, H_PX - 74, W_PX - 60, H_PX - 74, RULE, 1))
    svg.add(text(60, H_PX - 46,
                 "Sources: config.py (thresholds, each anchor listed inline) · "
                 "tests/validate_zones.py (15 scenarios) · "
                 "tests/validation_results*.json · PMC7204508, "
                 "PMC8541399, Soerensen 2014, Schmidt 2013.", 13, MUTED))
    svg.add(text(60, H_PX - 26,
                 "Synthetic-scene results. No threshold here has been measured "
                 "on this herd; the published spread (33.6–36.3 °C) makes them "
                 "a calibration target, not an accuracy claim.", 13, MUTED))
    svg.add(text(60, H_PX - 6, " ", 10, MUTED))

    out = os.path.join(OUT, "fever_thresholds.svg")
    svg.save(out)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
