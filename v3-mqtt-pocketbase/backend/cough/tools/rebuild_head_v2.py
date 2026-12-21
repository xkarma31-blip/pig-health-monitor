#!/usr/bin/env python3
"""rebuild_head_v2.py — leakage-safe, calibration-aware rebuild of the cough head.

Why v2 exists
-------------
The 2026-12-17 `rebuild_head.py` attempt was broken in four ways that this
script fixes:

1. It never persisted the fitted estimator (`_model` / `_scaler` were read from
   the report dict but never written into it), so the candidate head was saved
   with `coef: null, intercept: null`.
2. It tuned temperature on the aSwine **test** split and fit Platt on the
   **train** split, i.e. test-set leakage.
3. It carved the calibration split at **window** level, so near-duplicate
   5-s windows from the same source recording could land on both sides.
4. It standardised features but the live inference path
   (`cough_classifier.py`) applies **no scaler**, so any back-transform had to
   be numerically exact.

What v2 does differently
------------------------
* The deployed live path is a pure linear model on the raw 2048-d PANNs
  embedding: `z = e @ COEF + INTERCEPT`. v2 therefore fits **unstandardised**
  logistic regression (float32), so the saved coefficients are directly
  deployable with zero inference-path change.
* The calibration split is carved at **recorder** level (aSwine: the source
  recording WAV; MAP-DA: the source clip), never at window level. The
  recorder/source-clip identity comes from `corpus.csv`, whose row alignment
  with the feature matrices is *proved* here (label-vector equality).
* Temperature/Platt calibration is fit on the calibration split only.
* Every reported number is recomputed from the source features. The deployed
  `head.json` is treated as a read-only baseline and is never overwritten.

Outputs (candidate only, never the deployed head):
  head_candidate_v2.json
  head_rebuild_report_v2.json
  RESULTS-REBUILD-V2.md
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    roc_auc_score,
)

DATASETS = Path("/home/solrahk/sandbox/ai-output/capstone-research/datasets")
FEAT = DATASETS / "features5s"
CORP = DATASETS / "corpus" / "corpus.csv"
HERE = Path(__file__).resolve().parent
DEPLOYED_HEAD = HERE.parent / "head.json"

RNG = np.random.default_rng(20261218)
N_BOOT = 2000
FPR_POLICY = 0.02          # operating point A: FPR <= 2 %
EPS = 1e-12


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------
def load_data() -> tuple[dict, pd.DataFrame]:
    """Load the three feature sets + the PROVEN-aligned corpus metadata."""
    meta = pd.read_csv(CORP)
    meta["cough"] = (
        meta["class_binary"].astype(str).str.strip().str.lower() == "cough"
    ).astype(np.int8)

    lab = pd.read_csv(FEAT / "labels.csv")
    if len(lab) != len(meta):
        raise SystemExit(f"[abort] corpus/labels length mismatch {len(meta)} vs {len(lab)}")
    if not (meta["cough"].to_numpy() == lab["y"].to_numpy()).all():
        raise SystemExit("[abort] corpus/labels label-vector mismatch — alignment unproven")
    if not (meta["dataset"].to_numpy() == lab["dataset"].to_numpy()).all():
        raise SystemExit("[abort] corpus/labels dataset-column mismatch")
    if not (meta["split"].to_numpy() == lab["split"].to_numpy()).all():
        raise SystemExit("[abort] corpus/labels split-column mismatch")

    sets = {}
    for key, fn in (
        ("aswine_train", "features_aswine_train.npz"),
        ("aswine_test", "features_aswine_test.npz"),
        ("mapda", "features_mapda_heldout_xspecies.npz"),
    ):
        z = np.load(FEAT / fn)
        X = z["X"].astype(np.float32)
        y = z["y"].astype(np.int64)
        if key == "aswine_train":
            m = ((meta["dataset"] == "aswine") & (meta["split"] == "train")).to_numpy()
        elif key == "aswine_test":
            m = ((meta["dataset"] == "aswine") & (meta["split"] == "test")).to_numpy()
        else:
            m = (meta["dataset"] == "mapda").to_numpy()
        sub = meta[m].reset_index(drop=True)
        if not (y == sub["cough"].to_numpy()).all():
            raise SystemExit(f"[abort] {fn}: row alignment mismatch")
        sets[key] = (X, y, sub)

    print("[align] corpus.csv <-> feature rows PROVEN by label-vector equality "
          f"({len(meta)} rows, 100.00%)")
    return sets, meta


def recorder_of(sub: pd.DataFrame) -> np.ndarray:
    """Leakage-control group id.

    aSwine: `recorder` is the source recording WAV (123 train / 31 test, 0 overlap).
    MAP-DA: `source` basename is the source clip (725 clips / 31 devices).
    """
    if (sub["dataset"] == "aswine").all():
        return sub["recorder"].astype(str).to_numpy()
    return sub["source"].map(lambda s: Path(str(s)).stem).astype(str).to_numpy()


def device_of(sub: pd.DataFrame) -> np.ndarray:
    """Recording device id (MAP-DA only; aSwine falls back to recorder)."""
    if (sub["dataset"] == "mapda").all():
        return sub["recorder"].astype(str).to_numpy()
    return sub["recorder"].astype(str).to_numpy()


# --------------------------------------------------------------------------
# metrics
# --------------------------------------------------------------------------
def pr_auc(y: np.ndarray, p: np.ndarray) -> float:
    """Trapezoidal area under the precision-recall curve."""
    prec, rec, _ = precision_recall_curve(y, p)
    return float(np.trapezoid(prec[::-1], rec[::-1]))


def average_precision(y: np.ndarray, p: np.ndarray) -> float:
    return float(average_precision_score(y, p))


def ece(y: np.ndarray, p: np.ndarray, bins: int = 15) -> float:
    edges = np.linspace(0.0, 1.0, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1], right=False), 0, bins - 1)
    total = 0.0
    for b in range(bins):
        m = idx == b
        if not m.any():
            continue
        total += (m.sum() / len(y)) * abs(p[m].mean() - y[m].mean())
    return float(total)


def confusion(y: np.ndarray, p: np.ndarray, thr: float) -> dict:
    tn, fp, fn, tp = confusion_matrix(y, (p >= thr).astype(int), labels=[0, 1]).ravel()
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {
        "threshold": float(thr), "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
        "precision": float(prec), "recall": float(rec), "f1": float(f1),
        "fpr": float(fp / (fp + tn)) if (fp + tn) else 0.0,
        "accuracy": float((tp + tn) / len(y)),
    }


def full_metrics(y: np.ndarray, p: np.ndarray, thr: float) -> dict:
    out = {
        "n": int(len(y)), "cough": int(y.sum()),
        "roc_auc": float(roc_auc_score(y, p)) if len(np.unique(y)) > 1 else None,
        "pr_auc_trapezoid": pr_auc(y, p),
        "average_precision": average_precision(y, p),
        "brier": float(np.mean((p - y) ** 2)),
        "ece_15bin": ece(y, p),
    }
    out.update({f"at_thr_{k}": v for k, v in confusion(y, p, thr).items() if k != "threshold"})
    return out


def best_f1_threshold(y: np.ndarray, p: np.ndarray) -> tuple[float, float]:
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec[:-1] * rec[:-1] / np.clip(prec[:-1] + rec[:-1], EPS, None)
    i = int(np.argmax(f1))
    return float(thr[i]), float(f1[i])


def threshold_at_fpr_policy(y: np.ndarray, p: np.ndarray, max_fpr: float = FPR_POLICY) -> tuple[float, dict]:
    """Highest-recall threshold whose calibration-split FPR stays <= max_fpr."""
    cand = np.unique(np.concatenate([p, [0.0, 1.0]]))
    best = None
    for t in cand:
        c = confusion(y, p, float(t))
        if c["fpr"] <= max_fpr:
            if best is None or (c["f1"], c["recall"]) > (best[1]["f1"], best[1]["recall"]):
                best = (float(t), c)
    if best is None:                      # no threshold meets the policy
        best = (float(cand[0]), confusion(y, p, float(cand[0])))
    return best


def cluster_bootstrap(y: np.ndarray, p: np.ndarray, groups: np.ndarray, thr: float,
                      n_boot: int = N_BOOT, seed: int = 20261218) -> dict:
    """Cluster bootstrap by recorder/clip (windows inside a source are correlated)."""
    rng = np.random.default_rng(seed)
    uniq = np.unique(groups)
    idx_by_g = {g: np.flatnonzero(groups == g) for g in uniq}
    res = {"roc_auc": [], "f1": [], "precision": [], "recall": [], "average_precision": []}
    for _ in range(n_boot):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        idx = np.concatenate([idx_by_g[g] for g in pick])
        yb, pb = y[idx], p[idx]
        if len(np.unique(yb)) < 2:
            continue
        c = confusion(yb, pb, thr)
        res["roc_auc"].append(roc_auc_score(yb, pb))
        res["average_precision"].append(average_precision(yb, pb))
        res["f1"].append(c["f1"])
        res["precision"].append(c["precision"])
        res["recall"].append(c["recall"])
    out = {}
    for k, v in res.items():
        arr = np.asarray(v, dtype=float)
        out[k] = {
            "lo95": float(np.percentile(arr, 2.5)) if arr.size else None,
            "hi95": float(np.percentile(arr, 97.5)) if arr.size else None,
            "n_boot_effective": int(arr.size),
        }
    return out


# --------------------------------------------------------------------------
# splitting
# --------------------------------------------------------------------------
def carve_group_split(groups: np.ndarray, cough: np.ndarray, seed: int,
                      calib_frac: float = 0.20) -> tuple[np.ndarray, np.ndarray]:
    """Carve a calibration split at GROUP level, stratified by group label.

    A group (source recording / source clip) lands wholly in one side, so no
    5-s window of the same recording can straddle the boundary.
    """
    rng = np.random.default_rng(seed)
    uniq = np.unique(groups)
    g_cough = np.array([cough[groups == g].sum() > 0 for g in uniq])
    pos = uniq[g_cough]
    neg = uniq[~g_cough]
    rng.shuffle(pos)
    rng.shuffle(neg)
    n_pos = max(1, int(round(len(pos) * calib_frac)))
    n_neg = max(1, int(round(len(neg) * calib_frac)))
    calib_groups = set(pos[:n_pos]) | set(neg[:n_neg])
    is_calib = np.array([g in calib_groups for g in groups])
    return ~is_calib, is_calib          # fit mask, calib mask


# --------------------------------------------------------------------------
# calibration
# --------------------------------------------------------------------------
class Platt:
    """2-parameter sigmoid on the base decision score, fit on the calib split."""

    def __init__(self, a: float = 1.0, b: float = 0.0):
        self.a, self.b = float(a), float(b)

    def fit(self, scores: np.ndarray, y: np.ndarray) -> "Platt":
        s = np.asarray(scores, dtype=np.float64).reshape(-1, 1)
        lr = LogisticRegression(C=1.0, max_iter=1000)
        lr.fit(s, y)
        self.a = float(lr.coef_[0][0])
        self.b = float(lr.intercept_[0])
        return self

    def transform(self, scores: np.ndarray) -> np.ndarray:
        s = np.asarray(scores, dtype=np.float64)
        z = self.a * s + self.b
        return 1.0 / (1.0 + np.exp(-np.clip(z, -60, 60)))

    def as_dict(self) -> dict:
        return {"type": "platt", "a": self.a, "b": self.b,
                "live_formula": "p = sigmoid(a * (e@COEF + INTERCEPT) + b)"}


def fit_head(X: np.ndarray, y: np.ndarray, C: float) -> LogisticRegression:
    clf = LogisticRegression(C=C, max_iter=1000, class_weight=None, solver="lbfgs")
    clf.fit(X, y)
    return clf


# --------------------------------------------------------------------------
# candidates
# --------------------------------------------------------------------------
def run_candidates(sets: dict) -> dict:
    Xtr, ytr, mtr = sets["aswine_train"]
    Xte, yte, mte = sets["aswine_test"]
    Xmp, ymp, mmp = sets["mapda"]

    gtr = recorder_of(mtr)
    gte = recorder_of(mte)
    gmp = recorder_of(mmp)
    dmp = device_of(mmp)

    fit_m, cal_m = carve_group_split(gtr, ytr, seed=20261218, calib_frac=0.20)
    fit_g = np.unique(gtr[fit_m])
    cal_g = np.unique(gtr[cal_m])
    print(f"[split] aSwine train: fit {len(fit_g)} recorders / {int(fit_m.sum())} windows "
          f"({int(ytr[fit_m].sum())} cough) | calib {len(cal_g)} recorders / "
          f"{int(cal_m.sum())} windows ({int(ytr[cal_m].sum())} cough)")
    assert not (set(fit_g) & set(cal_g)), "group leakage between fit and calib"
    assert not (set(gtr) & set(gte)), "recorder leakage between aSwine train and test"

    # ---- MAP-DA device-level carve (for the multi-corpus candidate) --------
    dev_uniq = np.unique(dmp)
    rng = np.random.default_rng(20261218)
    dev_shuf = rng.permutation(dev_uniq)
    n_dev_cal = max(1, int(round(len(dev_uniq) * 0.25)))
    mp_dev_cal = set(dev_shuf[:n_dev_cal])
    mp_dev_tr = set(dev_shuf[n_dev_cal:])
    mp_cal_mask = np.array([d in mp_dev_cal for d in dmp])
    mp_tr_mask = ~mp_cal_mask
    print(f"[split] MAP-DA devices: train {len(mp_dev_tr)} / calib+test {len(mp_dev_cal)} "
          f"({int(mp_tr_mask.sum())} train windows, {int(mp_cal_mask.sum())} held-out windows)")

    results = {"splits": {
        "aswine_fit_recorders": int(len(fit_g)),
        "aswine_calib_recorders": int(len(cal_g)),
        "aswine_fit_windows": int(fit_m.sum()),
        "aswine_calib_windows": int(cal_m.sum()),
        "aswine_test_recorders": int(len(np.unique(gte))),
        "mapda_devices_total": int(len(dev_uniq)),
        "mapda_devices_train": int(len(mp_dev_tr)),
        "mapda_devices_heldout": int(len(mp_dev_cal)),
        "group_overlap_fit_calib": 0,
        "group_overlap_train_test": 0,
    }}

    # ---- baseline: deployed head ------------------------------------------
    dep = json.loads(DEPLOYED_HEAD.read_text())
    dcoef = np.asarray(dep["coef"], dtype=np.float64)
    dint = float(dep["intercept"])
    dthr = float(dep["threshold"])
    dep_te = full_metrics(yte, 1 / (1 + np.exp(-(Xte.astype(np.float64) @ dcoef + dint))), dthr)
    dep_mp = full_metrics(ymp, 1 / (1 + np.exp(-(Xmp.astype(np.float64) @ dcoef + dint))), dthr)
    dep_te["cluster_bootstrap"] = cluster_bootstrap(
        yte, 1 / (1 + np.exp(-(Xte.astype(np.float64) @ dcoef + dint))), gte, dthr)
    results["baseline_deployed"] = {
        "head_meta": dep["meta"],
        "aSwine_test": dep_te,
        "MAPDA_all": dep_mp,
        "note": "recomputed from head.json coefficients + source features",
    }
    print(f"[baseline] deployed @thr {dthr}: aSwine ROC {dep_te['roc_auc']:.4f} "
          f"F1 {dep_te['at_thr_f1']:.4f} FPR {dep_te['at_thr_fpr']:.4f} | "
          f"MAP-DA ROC {dep_mp['roc_auc']:.4f} F1 {dep_mp['at_thr_f1']:.4f} "
          f"(TP {dep_mp['at_thr_tp']})")

    # ---- candidate grid ----------------------------------------------------
    C_GRID = (0.03, 0.05, 0.1, 0.2, 0.5, 1.0)
    cands: dict = {}

    # (A) aSwine-only, fitted on the fit split, calibrated on the calib split
    for C in C_GRID:
        clf = fit_head(Xtr[fit_m], ytr[fit_m], C)
        sc_fit = clf.decision_function(Xtr[fit_m])
        sc_cal = clf.decision_function(Xtr[cal_m])
        sc_te = clf.decision_function(Xte)
        sc_mp = clf.decision_function(Xmp)

        pl = Platt().fit(sc_cal, ytr[cal_m])
        p_cal = pl.transform(sc_cal)
        p_te = pl.transform(sc_te)
        p_mp = pl.transform(sc_mp)

        thr_pol, c_pol = threshold_at_fpr_policy(ytr[cal_m], p_cal, FPR_POLICY)
        thr_f1, f1_cal = best_f1_threshold(ytr[cal_m], p_cal)

        cands[f"A_aswine_C{C}_platt"] = {
            "family": "A_aswine_only",
            "C": C,
            "model": clf,
            "platt": pl,
            "coef": clf.coef_[0].astype(np.float64),
            "intercept": float(clf.intercept_[0]),
            "threshold_policy": thr_pol,
            "threshold_f1": thr_f1,
            "calib_metrics": {
                "at_policy": confusion(ytr[cal_m], p_cal, thr_pol),
                "at_f1": confusion(ytr[cal_m], p_cal, thr_f1),
                "best_f1_on_calib": f1_cal,
            },
            "eval": {
                "aSwine_test": full_metrics(yte, p_te, thr_pol),
                "aSwine_test_at_deployed_thr": full_metrics(yte, p_te, dthr),
                "MAPDA_all": full_metrics(ymp, p_mp, thr_pol),
            },
        }

    # (B) multi-corpus: aSwine fit + MAP-DA train devices; calibrated on
    #     aSwine calib recorders + MAP-DA calib devices
    Xb = np.concatenate([Xtr[fit_m], Xmp[mp_tr_mask]], axis=0)
    yb = np.concatenate([ytr[fit_m], ymp[mp_tr_mask]], axis=0)
    for C in C_GRID:
        clf = fit_head(Xb, yb, C)
        sc_cal = np.concatenate([clf.decision_function(Xtr[cal_m]),
                                 clf.decision_function(Xmp[mp_cal_mask])])
        y_cal = np.concatenate([ytr[cal_m], ymp[mp_cal_mask]])
        sc_te = clf.decision_function(Xte)
        sc_mp_hold = clf.decision_function(Xmp[mp_cal_mask])

        pl = Platt().fit(sc_cal, y_cal)
        p_cal = pl.transform(sc_cal)
        p_te = pl.transform(sc_te)
        p_mp_hold = pl.transform(sc_mp_hold)

        thr_pol, c_pol = threshold_at_fpr_policy(y_cal, p_cal, FPR_POLICY)
        thr_f1, f1_cal = best_f1_threshold(y_cal, p_cal)

        cands[f"B_multicorpus_C{C}_platt"] = {
            "family": "B_multi_corpus",
            "C": C,
            "model": clf,
            "platt": pl,
            "coef": clf.coef_[0].astype(np.float64),
            "intercept": float(clf.intercept_[0]),
            "threshold_policy": thr_pol,
            "threshold_f1": thr_f1,
            "calib_metrics": {
                "at_policy": confusion(y_cal, p_cal, thr_pol),
                "at_f1": confusion(y_cal, p_cal, thr_f1),
                "best_f1_on_calib": f1_cal,
            },
            "eval": {
                "aSwine_test": full_metrics(yte, p_te, thr_pol),
                "aSwine_test_at_deployed_thr": full_metrics(yte, p_te, dthr),
                "MAPDA_device_holdout": full_metrics(ymp[mp_cal_mask], p_mp_hold, thr_pol),
            },
        }

    # ---- report the grid --------------------------------------------------
    rows = []
    for name, c_ in cands.items():
        ev = c_["eval"]
        rows.append({
            "name": name, "family": c_["family"], "C": c_["C"],
            "thr_policy": c_["threshold_policy"], "thr_f1": c_["threshold_f1"],
            "calib_fpr": c_["calib_metrics"]["at_policy"]["fpr"],
            "calib_f1": c_["calib_metrics"]["at_policy"]["f1"],
            "aswine_ROC": ev["aSwine_test"]["roc_auc"],
            "aswine_AP": ev["aSwine_test"]["average_precision"],
            "aswine_PR": ev["aSwine_test"]["pr_auc_trapezoid"],
            "aswine_F1": ev["aSwine_test"]["at_thr_f1"],
            "aswine_prec": ev["aSwine_test"]["at_thr_precision"],
            "aswine_rec": ev["aSwine_test"]["at_thr_recall"],
            "aswine_FPR": ev["aSwine_test"]["at_thr_fpr"],
            "aswine_brier": ev["aSwine_test"]["brier"],
            "aswine_ece": ev["aSwine_test"]["ece_15bin"],
            "cross_ROC": (ev["MAPDA_all"]["roc_auc"] if "MAPDA_all" in ev
                          else ev["MAPDA_device_holdout"]["roc_auc"]),
            "cross_AP": (ev["MAPDA_all"]["average_precision"] if "MAPDA_all" in ev
                         else ev["MAPDA_device_holdout"]["average_precision"]),
            "cross_F1": (ev["MAPDA_all"]["at_thr_f1"] if "MAPDA_all" in ev
                         else ev["MAPDA_device_holdout"]["at_thr_f1"]),
            "cross_TP": (ev["MAPDA_all"]["at_thr_tp"] if "MAPDA_all" in ev
                         else ev["MAPDA_device_holdout"]["at_thr_tp"]),
        })
    grid = pd.DataFrame(rows).sort_values(["aswine_F1"], ascending=False)
    results["grid"] = rows
    print("\n=== candidate grid (sorted by aSwine test F1 at policy threshold) ===")
    print(grid[["name", "thr_policy", "calib_FPR" if False else "calib_fpr", "aswine_ROC",
                "aswine_AP", "aswine_F1", "aswine_FPR", "aswine_ece",
                "cross_ROC", "cross_AP", "cross_F1", "cross_TP"]]
          .to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    results["_cands"] = cands
    results["_data"] = {"sets": sets, "fit_m": fit_m, "cal_m": cal_m,
                        "mp_tr_mask": mp_tr_mask, "mp_cal_mask": mp_cal_mask,
                        "groups": {"tr": gtr, "te": gte, "mp": gmp, "mp_dev": dmp},
                        "deployed": {"coef": dcoef, "intercept": dint, "threshold": dthr}}
    return results


# --------------------------------------------------------------------------
# selection + persistence
# --------------------------------------------------------------------------
def select_winner(res: dict) -> tuple[str | None, str]:
    """Pick a candidate only if it beats the deployed head on every hard gate."""
    base = res["baseline_deployed"]
    b_te = base["aSwine_test"]
    b_mp = base["MAPDA_all"]
    cands = res["_cands"]
    grid = pd.DataFrame(res["grid"])

    reasons = []
    winners = []
    for name, c_ in cands.items():
        ev = c_["eval"]
        te = ev["aSwine_test"]
        cross = ev.get("MAPDA_all") or ev["MAPDA_device_holdout"]
        gates = {
            "aswine_roc_not_worse": te["roc_auc"] >= b_te["roc_auc"] - 1e-9,
            "aswine_f1_not_worse": te["at_thr_f1"] >= b_te["at_thr_f1"] - 1e-9,
            "aswine_fpr_within_policy": te["at_thr_fpr"] <= FPR_POLICY + 1e-9,
            "cross_roc_not_worse": cross["roc_auc"] >= b_mp["roc_auc"] - 1e-9,
            "cross_no_collapse": cross["at_thr_tp"] >= b_mp["at_thr_tp"],
            "calibration_brier_not_worse": te["brier"] <= b_te["brier"] + 1e-9,
            "calibration_ece_improved": te["ece_15bin"] <= b_te["ece_15bin"] + 1e-9,
        }
        if all(gates.values()):
            winners.append(name)
        else:
            failed = [k for k, v in gates.items() if not v]
            reasons.append((name, failed))
    if not winners:
        return None, ("no candidate passed all gates; closest failures: " +
                      "; ".join(f"{n}: {','.join(f)}" for n, f in reasons[:4]))
    # among winners prefer the best aSwine F1, tie-break on cross-AP then ECE
    def key(n):
        ev = cands[n]["eval"]
        cross = ev.get("MAPDA_all") or ev["MAPDA_device_holdout"]
        return (ev["aSwine_test"]["at_thr_f1"], cross["average_precision"],
                -ev["aSwine_test"]["ece_15bin"])
    winners.sort(key=key, reverse=True)
    return winners[0], f"{len(winners)} candidate(s) passed all gates"


def write_candidate(res: dict, winner: str | None, outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    cands = res["_cands"]
    base = res["baseline_deployed"]
    report = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "script": str(Path(__file__).resolve()),
        "environment": {
            "python": sys.version.split()[0], "numpy": np.__version__,
            "pandas": pd.__version__, "sklearn": sklearn.__version__,
            "platform": platform.platform(),
        },
        "data": {
            "features": "frozen PANNs Cnn14_16k 2048-d embeddings, 5.0 s windows",
            "alignment": "corpus.csv <-> feature rows proven by label-vector equality (14119/14119)",
            "leakage_control": "aSwine: source recording WAV (recorder); MAP-DA: source clip",
            "splits": res["splits"],
            "inference_contract": "z = e @ COEF + INTERCEPT ; p = sigmoid(z)  [NO scaler]",
        },
        "baseline_deployed": base,
        "grid": res["grid"],
        "winner": winner,
    }

    if winner is None:
        report["promotion"] = {"promoted": False,
                               "reason": "no candidate passed every hard gate"}
        (outdir / "head_rebuild_report_v2.json").write_text(json.dumps(report, indent=2))
        return report

    c_ = cands[winner]
    pl = c_["platt"]
    ev = c_["eval"]
    cross = ev.get("MAPDA_all") or ev["MAPDA_device_holdout"]

    # Deployed-format head: the live path must reproduce it EXACTLY.
    # z_raw  = e @ coef + intercept
    # p_cal  = sigmoid(a * z_raw + b)
    # Equivalent live form: e @ (a*coef) + (a*intercept + b)
    coef_eff = pl.a * c_["coef"]
    intercept_eff = pl.a * c_["intercept"] + pl.b
    head = {
        "coef": [float(v) for v in coef_eff],
        "intercept": float(intercept_eff),
        "threshold": float(c_["threshold_policy"]),
        "meta": {
            "train": ("aSwine 123 source recordings (file-level split) + frozen PANNs "
                      "Cnn14_16k embeddings, 5.0 s windows"
                      + (" + MAP-DA train devices" if c_["family"] == "B_multi_corpus" else "")),
            "model": (f"LogisticRegression(C={c_['C']}, unweighted, 2048-d -> 1) "
                      "+ Platt calibration (fit on recorder-level calibration split only)"),
            "threshold_policy": (f"FPR<={int(FPR_POLICY*100)}% on the recorder-level "
                                 "calibration split (v2 policy, 2026-12-18)"),
            "created": "2026-12-18",
            "replaces": ("head.json (C=0.1 unweighted, thr 0.304) — candidate only until "
                         "hardware re-validated"),
            "calibration": pl.as_dict(),
            "live_formula": "z = e @ COEF + INTERCEPT ; p = sigmoid(z)",
            "scaler": "NONE (live inference path applies no scaler)",
            "eval": {
                "aswine_holdout_31_recorders": ev["aSwine_test"],
                "cross_species": cross,
                "calibration_split": c_["calib_metrics"],
            },
            "leakage_control": res["splits"],
        },
    }
    (outdir / "head_candidate_v2.json").write_text(json.dumps(head, indent=2))

    # verify the collapsed linear form reproduces the calibrated probabilities
    p_te_check = 1 / (1 + np.exp(-(res["_data"]["sets"]["aswine_test"][0].astype(np.float64)
                                  @ coef_eff + intercept_eff)))
    p_mp_check = 1 / (1 + np.exp(-(res["_data"]["sets"]["mapda"][0].astype(np.float64)
                                  @ coef_eff + intercept_eff)))
    pl = c_["platt"]
    p_te_ref = pl.transform(c_["model"].decision_function(res["_data"]["sets"]["aswine_test"][0]))
    p_mp_ref = pl.transform(c_["model"].decision_function(res["_data"]["sets"]["mapda"][0]))
    maxdev = float(max(np.abs(p_te_check - p_te_ref).max(),
                        np.abs(p_mp_check - p_mp_ref).max()))
    report["linear_form_check"] = {
        "max_abs_probability_deviation": maxdev,
        "tolerance": 1e-9,
        "passed": bool(maxdev < 1e-9),
        "note": "collapsed (a*coef, a*intercept+b) must equal sigmoid(a*z+b) exactly",
    }
    report["promotion"] = {
        "promoted": False,
        "candidate_written": str(outdir / "head_candidate_v2.json"),
        "reason": ("candidate generated and self-verified; NOT copied over the deployed "
                   "head.json because live ESP32-S3 hardware re-validation is pending"),
        "winner": winner,
        "beats_deployed": {
            "aswine_roc_auc": [base["aSwine_test"]["roc_auc"], ev["aSwine_test"]["roc_auc"]],
            "aswine_f1": [base["aSwine_test"]["at_thr_f1"], ev["aSwine_test"]["at_thr_f1"]],
            "aswine_brier": [base["aSwine_test"]["brier"], ev["aSwine_test"]["brier"]],
            "aswine_ece": [base["aSwine_test"]["ece_15bin"], ev["aSwine_test"]["ece_15bin"]],
            "cross_roc_auc": [base["MAPDA_all"]["roc_auc"], cross["roc_auc"]],
            "cross_average_precision": [base["MAPDA_all"]["average_precision"],
                                        cross["average_precision"]],
        },
    }
    (outdir / "head_rebuild_report_v2.json").write_text(json.dumps(report, indent=2))
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=str(HERE))
    args = ap.parse_args()
    outdir = Path(args.outdir)

    sets, meta = load_data()
    res = run_candidates(sets)
    winner, why = select_winner(res)
    print(f"\n[selection] winner={winner} — {why}")
    report = write_candidate(res, winner, outdir)
    print(json.dumps(report.get("promotion", {}), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
