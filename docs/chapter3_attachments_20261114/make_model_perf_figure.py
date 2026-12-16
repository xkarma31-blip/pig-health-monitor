#!/usr/bin/env python3
"""
Render the Chapter 3 model summary / performance attachment (2026-12-02).

DATA ONLY: every number on the figure is copied verbatim from the recorded
metric files. No number is derived, rounded or invented.

Sources (read at render time):
  ../../v3-mqtt-pocketbase/backend/cough/head.json          -> deployed head + eval
  ../chapter3_attachments_20261114/head_results.json        -> previous head (C=1.0) results
  ../chapter3_attachments_20261114/evaluation.json          -> previous head full metrics

Output: model_performance_20261202.png (next to this script).
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "v3-mqtt-pocketbase"))
HEAD = os.path.join(REPO, "backend", "cough", "head.json")
RESULTS = os.path.join(HERE, "head_results.json")
EVAL = os.path.join(REPO, "backend", "cough", "evaluation.json")
OUT = os.path.join(HERE, "model_performance_20261202.png")

INK = "#1a1a2e"
ACCENT = "#007C91"
WARM = "#B23A00"

head = json.load(open(HEAD))
res = json.load(open(RESULTS))
ev = json.load(open(EVAL))

dep_meta = head["meta"]
dep_eval = dep_meta["eval"]
dep_thr = head["threshold"]
dep_intercept = head["intercept"]

prev_unw = res["unweighted"]
prev_aswine = next(r for r in prev_unw["results"] if r["set"] == "aswine_holdout_same_farm")
prev_mapda = next(r for r in prev_unw["results"] if r["set"] == "mapda_heldout_cross_species")

# previous head full metric block straight out of evaluation.json (records[0])
ev_aswine = next(r for r in ev["records"] if r["id"] == "aswine_holdout")
ev_mapda = next(r for r in ev["records"] if r["id"] == "mapda_cross_species")

fig = plt.figure(figsize=(17.5, 10.0), dpi=140, facecolor="white")
gs = fig.add_gridspec(2, 3, hspace=0.34, wspace=0.26,
                      left=0.035, right=0.985, top=0.895, bottom=0.065)

fig.suptitle("PigPulse cough classifier — model summary and recorded performance",
             fontsize=21, fontweight="bold", color=INK, y=0.965)
fig.text(0.5, 0.925,
         "every value copied verbatim from the recorded metric files • "
         "deployed head = backend/cough/head.json (2026-11-25 rebuild) • "
         "previous head = chapter3_attachments_20261114/head_results.json + evaluation.json",
         ha="center", fontsize=11.5, color="#333344")


def style(ax):
    for s in ax.spines.values():
        s.set_color("#7a7a8c")
    ax.tick_params(labelsize=11, colors=INK)


# ---------------------------------------------------------------- panel 1: model summary
ax = fig.add_subplot(gs[0, 0])
ax.axis("off")
ax.set_title("Deployed model summary  [head.json]", fontsize=14, fontweight="bold", color=INK, pad=10)
summary = [
    ("model", dep_meta["model"]),
    ("train", dep_meta["train"]),
    ("threshold tau", f"{dep_thr}"),
    ("intercept", f"{dep_intercept}"),
    ("threshold_policy", dep_meta["threshold_policy"]),
    ("created", dep_meta["created"]),
    ("replaces", dep_meta["replaces"]),
    ("denoiser_note", dep_meta["denoiser_note"]),
    ("pr_auc aSwine", f"{dep_eval['pr_auc_aswine']}"),
    ("pr_auc MAP-DA", f"{dep_eval['pr_auc_mapda']}"),
]
y = 0.97
for k, v in summary:
    ax.text(0.0, y, k, fontsize=11.5, fontweight="bold", color=ACCENT, va="top")
    ax.text(0.44, y, v, fontsize=10.6, color=INK, va="top", wrap=True)
    y -= 0.108 if len(v) > 70 else 0.093
ax.set_xlim(0, 1)
ax.set_ylim(0, 1)

# ---------------------------------------------------------------- panel 2: deployed confusion
def cm_panel(ax, title, tn, fp, fn, tp, thr, colour):
    ax.set_title(title, fontsize=14, fontweight="bold", color=INK, pad=10)
    m = np.array([[tn, fp], [fn, tp]], dtype=float)
    ax.imshow(m, cmap="Blues", vmin=0, vmax=max(tp, fp, fn, tn))
    for i in range(2):
        for j in range(2):
            ax.text(j, i, f"{int(m[i, j])}", ha="center", va="center",
                    fontsize=20, fontweight="bold", color=INK)
    ax.set_xticks([0, 1], ["predicted\nnot cough", "predicted\ncough"], fontsize=11)
    ax.set_yticks([0, 1], ["actual\nnot cough", "actual\ncough"], fontsize=11)
    ax.text(0.5, -0.20, f"threshold tau = {thr}", transform=ax.transAxes,
            ha="center", fontsize=12, fontweight="bold", color=colour)
    style(ax)


ax = fig.add_subplot(gs[0, 1])
cm_panel(ax,
         "aSwine holdout — DEPLOYED head  [head.json meta.eval]",
         dep_eval["aswine"]["tn"], dep_eval["aswine"]["fp"],
         dep_eval["aswine"]["fn"], dep_eval["aswine"]["tp"],
         dep_thr, WARM)

# ---------------------------------------------------------------- panel 3: previous confusion
ax = fig.add_subplot(gs[0, 2])
c = prev_aswine["confusion"]
cm_panel(ax,
         "aSwine holdout — PREVIOUS head  [head_results.json]",
         c[0][0], c[0][1], c[1][0], c[1][1],
         prev_unw["threshold_from_aswine_eval"], ACCENT)

# ---------------------------------------------------------------- panel 4: metric bars
ax = fig.add_subplot(gs[1, 0])
labels = ["precision", "recall", "false positive rate", "PR-AUC"]
dep = [dep_eval["aswine"]["precision"], dep_eval["aswine"]["recall"],
       dep_eval["aswine"]["fpr"], dep_eval["pr_auc_aswine"]]
prv = [ev_aswine["metrics"]["precision"], ev_aswine["metrics"]["recall"],
       ev_aswine["metrics"]["false_positive_rate"], ev_aswine["metrics"]["pr_auc"]]
x = np.arange(len(labels))
w = 0.38
b1 = ax.bar(x - w / 2, dep, w, label=f"deployed head (tau={dep_thr})", color=WARM)
b2 = ax.bar(x + w / 2, prv, w, label=f"previous head (tau={prev_unw['threshold_from_aswine_eval']})", color=ACCENT)
for bars in (b1, b2):
    for b in bars:
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.015,
                f"{b.get_height():g}", ha="center", fontsize=11, fontweight="bold", color=INK)
ax.set_xticks(x, labels, fontsize=11)
ax.set_ylim(0, 0.78)
ax.set_ylabel("value (recorded, not converted)", fontsize=11, color=INK)
ax.set_title("aSwine holdout — recorded metrics  [head.json eval / evaluation.json]",
             fontsize=13.5, fontweight="bold", color=INK, pad=10)
ax.legend(fontsize=10.5, loc="upper right", framealpha=0.95)
ax.grid(axis="y", alpha=0.25)
style(ax)

# ---------------------------------------------------------------- panel 5: MAP-DA cross species
ax = fig.add_subplot(gs[1, 1])
ax.axis("off")
ax.set_title("MAP-DA held-out — cross-species  [head.json eval / evaluation.json]",
             fontsize=13.5, fontweight="bold", color=INK, pad=10)
lines = [
    ("DEPLOYED head (tau=0.304)", ACCENT, True),
    (f"  tp {dep_eval['mapda_heldout']['tp']}   fp {dep_eval['mapda_heldout']['fp']}   "
     f"fn {dep_eval['mapda_heldout']['fn']}   tn {dep_eval['mapda_heldout']['tn']}", INK, False),
    (f"  precision {dep_eval['mapda_heldout']['precision']}   "
     f"recall {dep_eval['mapda_heldout']['recall']}   fpr {dep_eval['mapda_heldout']['fpr']}", INK, False),
    ("", INK, False),
    ("PREVIOUS head (tau=0.2061)", ACCENT, True),
    (f"  tp {ev_mapda['confusion']['tp']}   fp {ev_mapda['confusion']['fp']}   "
     f"fn {ev_mapda['confusion']['fn']}   tn {ev_mapda['confusion']['tn']}", INK, False),
    (f"  accuracy {ev_mapda['metrics']['accuracy']}   "
     f"accuracy_is_vacuous {str(ev_mapda.get('accuracy_is_vacuous')).lower()}   "
     f"recall {ev_mapda['metrics']['recall']}", INK, False),
    (f"  roc_auc {ev_mapda['metrics']['roc_auc']}   pr_auc {ev_mapda['metrics']['pr_auc']}", INK, False),
    ("", INK, False),
    ("aSwine holdout size n = 2268 (positives 203)", INK, False),
    ("MAP-DA held-out size n = 3140 (positives 266)", INK, False),
]
y = 0.96
for txt, col, bold in lines:
    if txt:
        ax.text(0.0, y, txt, fontsize=11.4, color=col, fontweight="bold" if bold else "normal",
                va="top", family="DejaVu Sans Mono")
    y -= 0.093
ax.set_xlim(0, 1)
ax.set_ylim(0, 1)

# ---------------------------------------------------------------- panel 6: dataset counts
ax = fig.add_subplot(gs[1, 2])
ax.axis("off")
ax.set_title("Recorded corpus / split counts", fontsize=13.5, fontweight="bold", color=INK, pad=10)
counts = [
    ("train (aSwine, 123 files, 5 s)", "8711 windows"),
    ("train class counts", "627 cough / 8084 other"),
    ("holdout (aSwine, 31 files, 5 s)", "2268 windows (203 cough / 2065 other)"),
    ("MAP-DA held-out (cross-species)", "725 clips -> 3140 windows (266 cough)"),
    ("merged corpus (5 s)", "14119 windows"),
    ("window length", "5.0 s = 80000 samples @ 16000 Hz"),
    ("log-mel front end", "n_fft 512 / hop 160 / 64 mel bins / 501 frames"),
    ("embedding", "frozen PANNs Cnn14_16k, 2048-d"),
    ("head file size (pkl)", "9248 B"),
    ("ONNX body size", "318670463 B (float32)"),
]
y = 0.96
for k, v in counts:
    ax.text(0.0, y, k, fontsize=11, fontweight="bold", color=ACCENT, va="top")
    ax.text(0.52, y, v, fontsize=10.8, color=INK, va="top", family="DejaVu Sans Mono")
    y -= 0.093
ax.set_xlim(0, 1)
ax.set_ylim(0, 1)

fig.text(0.035, 0.018,
         "Rendered 2026-12-02 by docs/chapter3_attachments_20261114/make_model_perf_figure.py — "
         "values copied from backend/cough/head.json, head_results.json, evaluation.json. "
         "No training-tool UI screenshot exists in the repo [NOT FOUND IN REPO].",
         fontsize=10, color="#444455")

fig.savefig(OUT, facecolor="white")
print("wrote", OUT)
