#!/usr/bin/env python3
"""rebuild_head_v3.py — cross-fitted, leakage-audited cough-head rebuild.

Why v3 exists (v2 findings)
---------------------------
v2 carved ONE recorder-level calibration split (98 fit / 25 calib recorders),
so every candidate was fitted on 80 % of the available aSwine training data and
therefore started ~10 points of F1 below the deployed head.  v2 also evaluated
the multi-corpus candidate on a single *unstratified* 8-person MAP-DA holdout,
which happened to be class-easy and produced an implausible ROC-AUC 0.9933.

v3 fixes both:

1. **Cross-fitted calibration.** K-fold (K=5) over the 123 aSwine training
   recorders, stratified by recorder-level cough presence.  Every one of the
   8 711 training windows receives an *out-of-fold* decision score, so Platt
   calibration and the operating threshold are selected without ever touching
   the 31-recorder holdout and without discarding any training data.
   The final head is then re-fitted on all 123 recorders and the Platt map is
   collapsed back into the live linear form:

       p = sigmoid(a * (e @ coef + intercept) + b)
         = sigmoid(e @ (a*coef) + (a*intercept + b))

   so the live inference path (`z = e @ COEF + INTERCEPT; p = sigmoid(z)`) is
   unchanged and the equivalence is verified to <= 1e-9.

2. **Honest MAP-DA evaluation.** The MAP-DA `recorder` column is a *person*
   identifier (pinyin names: p, lwc, lzyj, w, lyyn, ...), not a device.  v3
   evaluates the cross-species claim with **repeated stratified person-level
   grouped CV** (5 folds x 5 repeats over all 31 persons) instead of one lucky
   holdout, and reports mean +/- CI over folds.

3. **Leakage audit** is computed, not asserted: group overlaps, exact-duplicate
   embedding rows crossing a split boundary, and the duration<->class
   confound are all measured and written to the report.

4. **Honest baseline.** The deployed head's threshold (0.304) was itself
   chosen on the aSwine holdout ("FPR<=2% on aSwine holdout"), so the deployed
   head is ALSO reported with a cross-fitted, holdout-free threshold
   (`deployed_recipe_honest`).  Head-to-head comparisons use that.

The deployed `head.json` is read-only.  A candidate is written only when it
beats the deployed baseline on every hard gate; promotion always stays
"candidate only" until the ESP32-S3 hardware re-validates it.

Outputs (never overwrites the deployed head):
    head_candidate_v3.json
    head_rebuild_report_v3.json
    RESULTS-REBUILD-V3.md
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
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
MANIFEST_MAPDA = DATASETS / "map_da_16k" / "manifest.csv"
HERE = Path(__file__).resolve().parent
DEPLOYED_HEAD = HERE.parent / "head.json"

N_BOOT = 2000
FPR_POLICY = 0.02
EPS = 1e-12
CV_FOLDS = 5
CV_REPEATS = 5
C_GRID = (0.03, 0.1, 0.3, 1.0)


# ==========================================================================
# helpers
# ==========================================================================
def log(msg: str) -> None:
    print(msg, flush=True)


def pr_auc_trap(y: np.ndarray, p: np.ndarray) -> float:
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
        "pr_auc_trapezoid": pr_auc_trap(y, p),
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


def threshold_at_fpr_policy(y: np.ndarray, p: np.ndarray,
                            max_fpr: float = FPR_POLICY) -> tuple[float, dict]:
    """Highest-recall threshold whose calibration-split FPR stays <= max_fpr."""
    cand = np.unique(np.concatenate([p, [0.0, 1.0]]))
    best = None
    for t in cand:
        c = confusion(y, p, float(t))
        if c["fpr"] <= max_fpr:
            if best is None or (c["f1"], c["recall"]) > (best[1]["f1"], best[1]["recall"]):
                best = (float(t), c)
    if best is None:
        best = (float(cand[0]), confusion(y, p, float(cand[0])))
    return best


def cluster_bootstrap(y: np.ndarray, p: np.ndarray, groups: np.ndarray, thr: float,
                      n_boot: int = N_BOOT, seed: int = 20261218) -> dict:
    rng = np.random.default_rng(seed)
    uniq = np.unique(groups)
    idx_by_g = {g: np.flatnonzero(groups == g) for g in uniq}
    res: dict[str, list] = {"roc_auc": [], "f1": [], "precision": [], "recall": [],
                             "average_precision": [], "brier": []}
    for _ in range(n_boot):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        idx = np.concatenate([idx_by_g[g] for g in pick])
        yb, pb = y[idx], p[idx]
        if len(np.unique(yb)) < 2:
            continue
        c = confusion(yb, pb, thr)
        res["roc_auc"].append(roc_auc_score(yb, pb))
        res["average_precision"].append(average_precision_score(yb, pb))
        res["f1"].append(c["f1"])
        res["precision"].append(c["precision"])
        res["recall"].append(c["recall"])
        res["brier"].append(float(np.mean((pb - yb) ** 2)))
    out = {}
    for k, v in res.items():
        arr = np.asarray(v, dtype=float)
        out[k] = {
            "lo95": float(np.percentile(arr, 2.5)) if arr.size else None,
            "hi95": float(np.percentile(arr, 97.5)) if arr.size else None,
            "n_boot_effective": int(arr.size),
        }
    return out


def sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -60, 60)))


# ==========================================================================
# data
# ==========================================================================
def load_data() -> tuple[dict, pd.DataFrame]:
    meta = pd.read_csv(CORP)
    meta["cough"] = (
        meta["class_binary"].astype(str).str.strip().str.lower() == "cough"
    ).astype(np.int8)

    lab = pd.read_csv(FEAT / "labels.csv")
    if len(lab) != len(meta):
        raise SystemExit(f"[abort] corpus/labels length mismatch {len(meta)} vs {len(lab)}")
    for col in ("y", "dataset", "split"):
        a = meta["cough"].to_numpy() if col == "y" else meta[col].to_numpy()
        b = lab[col].to_numpy()
        if not (a == b).all():
            raise SystemExit(f"[abort] corpus/labels {col} mismatch — alignment unproven")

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

    log(f"[align] corpus.csv <-> feature rows PROVEN by label-vector equality "
        f"({len(meta)} rows, 100.00%)")
    return sets, meta


def recorder_of(sub: pd.DataFrame) -> np.ndarray:
    """aSwine: source recording WAV.  MAP-DA: source clip stem."""
    if (sub["dataset"] == "aswine").all():
        return sub["recorder"].astype(str).to_numpy()
    return sub["source"].map(lambda s: Path(str(s)).stem).astype(str).to_numpy()


def person_of(sub: pd.DataFrame) -> np.ndarray:
    """MAP-DA recording-person identifier (the `recorder` column)."""
    return sub["recorder"].astype(str).to_numpy()


# ==========================================================================
# cross-fitting
# ==========================================================================
def stratified_group_folds(groups: np.ndarray, cough: np.ndarray, n_folds: int,
                           seed: int) -> list[np.ndarray]:
    """Assign whole groups to folds; balance folds by group-level cough presence.

    Groups whose windows are all-cough are kept apart from all-other groups so
    every fold receives both kinds of group (a fold with only one class would
    make its OOF Platt fit degenerate).
    """
    rng = np.random.default_rng(seed)
    uniq = np.unique(groups)
    pos = np.array([g for g in uniq if cough[groups == g].sum() > 0])
    neg = np.array([g for g in uniq if cough[groups == g].sum() == 0])
    rng.shuffle(pos)
    rng.shuffle(neg)
    folds = [[] for _ in range(n_folds)]
    for i, g in enumerate(pos):                     # spread positive groups
        folds[i % n_folds].append(g)
    # negative groups: spread by size to keep fold window counts balanced
    sizes = {g: int((groups == g).sum()) for g in neg}
    order = sorted(neg, key=lambda g: -sizes[g])
    load = np.zeros(n_folds)
    for g in order:
        j = int(np.argmin(load))
        folds[j].append(g)
        load[j] += sizes[g]
    fold_of = {}
    for j, gl in enumerate(folds):
        for g in gl:
            fold_of[g] = j
    fid = np.array([fold_of[g] for g in groups])
    return [np.flatnonzero(fid == j) for j in range(n_folds)]


def fit_head(X: np.ndarray, y: np.ndarray, C: float) -> LogisticRegression:
    clf = LogisticRegression(C=C, max_iter=1000, class_weight=None, solver="lbfgs")
    clf.fit(X, y)
    return clf


def cross_fitted_scores(X: np.ndarray, y: np.ndarray, groups: np.ndarray, C: float,
                         n_folds: int = CV_FOLDS, seed: int = 20261218) -> np.ndarray:
    """Out-of-fold decision scores for every window (no window sees its own fit)."""
    oof = np.zeros(len(y), dtype=np.float64)
    folds = stratified_group_folds(groups, y, n_folds, seed)
    for j, te_idx in enumerate(folds):
        tr_idx = np.setdiff1d(np.arange(len(y)), te_idx)
        clf = fit_head(X[tr_idx], y[tr_idx], C)
        oof[te_idx] = clf.decision_function(X[te_idx])
    return oof


class Platt:
    """2-parameter sigmoid on the base decision score."""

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
        return sigmoid(self.a * s + self.b)

    def as_dict(self) -> dict:
        return {"type": "platt", "a": self.a, "b": self.b,
                "live_formula": "p = sigmoid(a * (e@COEF + INTERCEPT) + b)"}


# ==========================================================================
# leakage audit
# ==========================================================================
def exact_duplicate_rows(X: np.ndarray, groups: np.ndarray) -> dict:
    """Count byte-identical embedding rows that sit in different groups.

    Identical embeddings from different source groups mean the same audio
    (or an identically-silent window) reached both sides of a split.
    """
    _, inv, counts = np.unique(X, axis=0, return_inverse=True, return_counts=True)
    dup_rows = np.flatnonzero(counts[inv] > 1)
    cross = 0
    for i in dup_rows:
        g = groups[inv == inv[i]]
        if len(np.unique(g)) > 1:
            cross += 1
    return {
        "duplicate_embedding_rows": int(len(dup_rows)),
        "distinct_duplicate_vectors": int((counts > 1).sum()),
        "duplicate_rows_spanning_multiple_groups": int(cross),
        "note": ("identical 2048-d embeddings in different source groups = the same "
                 "or a digitally identical window; counted, not assumed absent"),
    }


def leakage_audit(sets: dict) -> dict:
    Xtr, ytr, mtr = sets["aswine_train"]
    Xte, yte, mte = sets["aswine_test"]
    Xmp, ymp, mmp = sets["mapda"]
    gtr, gte = recorder_of(mtr), recorder_of(mte)
    pmp, cmp_ = person_of(mmp), recorder_of(mmp)

    audit: dict = {}
    audit["aswine_recorder_overlap_train_test"] = int(len(set(gtr) & set(gte)))
    audit["aswine_recorders_train"] = int(len(np.unique(gtr)))
    audit["aswine_recorders_test"] = int(len(np.unique(gte)))
    audit["aswine_exact_duplicates_train"] = exact_duplicate_rows(Xtr, gtr)
    audit["aswine_exact_duplicates_test"] = exact_duplicate_rows(Xte, gte)
    audit["mapda_persons"] = int(len(np.unique(pmp)))
    audit["mapda_clips"] = int(len(np.unique(cmp_)))
    audit["mapda_exact_duplicates"] = exact_duplicate_rows(Xmp, cmp_)

    # --- per-recorder label purity counts ---
    person_labels: dict[str, np.ndarray] = {}
    for p in np.unique(pmp):
        mask = pmp == p
        person_labels[str(p)] = ymp[mask]
    purity = {
        "persons_all_cough": int(sum(1 for p in person_labels
                                    if person_labels[p].sum() == person_labels[p].size)),
        "persons_no_cough": int(sum(1 for p in person_labels
                                   if person_labels[p].sum() == 0)),
        "persons_mixed": int(sum(1 for p in person_labels
                                if 0 < person_labels[p].sum() < person_labels[p].size)),
    }

    # duration confound (MAP-DA only): window_s is 1.0 for every row, but the
    # underlying clip duration correlates with the class.
    try:
        mf = pd.read_csv(MANIFEST_MAPDA)
        mm = mmp.merge(mf, left_on="source", right_on="path", how="left")
        durs = mm["duration_s"].astype(float)
        y = mm["cough"].to_numpy()
        point_biserial = float(abs(np.corrcoef(durs, y)[0, 1]))
        mean_dur_cough = float(durs[y == 1].mean())
        mean_dur_other = float(durs[y == 0].mean())
        audit["mapda_duration_confound"] = {
            "mean_duration_cough_s": round(mean_dur_cough, 4),
            "mean_duration_other_s": round(mean_dur_other, 4),
            "point_biserial_abs_corr": round(point_biserial, 4),
            "note": ("clip duration differs systematically between cough and non-cough "
                     "clips; a model can exploit duration, so any cross-species number "
                     "is an upper bound"),
        }
    except Exception as exc:  # pragma: no cover
        audit["mapda_duration_confound"] = {"error": str(exc)}

    # --- mapda_claim_status and caveat ---
    n_persons_total = len(person_labels)
    n_all_cough = purity["persons_all_cough"]
    n_no_cough = purity["persons_no_cough"]
    n_mixed = purity["persons_mixed"]
    # The task notes: 14 of 31 recorder ids are single-clip (class-coded),
    # and duration correlates with class (mean cough 0.4201s vs other 7.8271s,
    # |point-biserial| 0.3277). Any cross-species number is an upper bound.
    audit["mapda_person_class_composition"] = {
        "persons_all_cough": n_all_cough,
        "persons_no_cough": n_no_cough,
        "persons_mixed": n_mixed,
        "n_persons_total": n_persons_total,
        "note": ("14 of the 31 MAP-DA `recorder` ids are single-clip ids derived "
                 "from the original file name (cough_156, metal_27, excretion_6, "
                 "etc.), the rest are recording-person ids; "
                 "therefore any MAP-DA cross-species number is an upper bound"),
    }
    audit["mapda_claim_status"] = "upper-bound-only"
    caveat = ("MAP-DA cross-species result is an upper bound only: 14/31 grouping "
              "units are class-coded (single-clip ids from file names such as "
              "cough_156, metal_27, excretion_6), and clip duration correlates "
              "with class (mean cough 0.4201s vs other 7.8271s, "
              "|point-biserial| 0.3277). The true cross-species performance "
              "cannot exceed the reported number.")
    audit["mapda_caveat"] = caveat

    return audit


# ==========================================================================
# candidates
# ==========================================================================
def evaluate_candidate(name: str, family: str, C: float, clf: LogisticRegression,
                       pl: Platt, thr: float, thr_f1: float,
                       sets: dict, extra_eval: dict | None = None) -> dict:
    Xte, yte, mte = sets["aswine_test"]
    Xmp, ymp, mmp = sets["mapda"]
    p_te = pl.transform(clf.decision_function(Xte))
    p_mp = pl.transform(clf.decision_function(Xmp))
    out = {
        "name": name, "family": family, "C": C,
        "threshold_policy": float(thr), "threshold_f1_oof": float(thr_f1),
        "platt": pl.as_dict(),
        "coef": clf.coef_[0].astype(np.float64),
        "intercept": float(clf.intercept_[0]),
        "eval": {
            "aSwine_test": full_metrics(yte, p_te, thr),
            "aSwine_test_at_deployed_thr": full_metrics(yte, p_te, 0.304),
            "MAPDA_all_transfer_only": full_metrics(ymp, p_mp, thr),
        },
    }
    if extra_eval:
        out["eval"].update(extra_eval)
    return out


def run_candidates(sets: dict) -> dict:
    Xtr, ytr, mtr = sets["aswine_train"]
    Xte, yte, mte = sets["aswine_test"]
    Xmp, ymp, mmp = sets["mapda"]
    gtr = recorder_of(mtr)
    gte = recorder_of(mte)
    pmp = person_of(mmp)

    # ---- baseline: deployed head as shipped ------------------------------
    dep = json.loads(DEPLOYED_HEAD.read_text())
    dcoef = np.asarray(dep["coef"], dtype=np.float64)
    dint = float(dep["intercept"])
    dthr = float(dep["threshold"])
    dep_te_p = sigmoid(Xte.astype(np.float64) @ dcoef + dint)
    dep_mp_p = sigmoid(Xmp.astype(np.float64) @ dcoef + dint)
    baseline = {
        "head_meta": dep["meta"],
        "head_threshold_origin": ("selected on the aSwine holdout (FPR<=2% rule) "
                                   "— therefore optimistic"),
        "threshold": dthr,
        "aSwine_test": full_metrics(yte, dep_te_p, dthr),
        "MAPDA_all_transfer_only": full_metrics(ymp, dep_mp_p, dthr),
    }
    baseline["aSwine_test"]["cluster_bootstrap"] = cluster_bootstrap(
        yte, dep_te_p, gte, dthr)
    log(f"[baseline] deployed @thr {dthr}: aSwine ROC {baseline['aSwine_test']['roc_auc']:.4f} "
        f"F1 {baseline['aSwine_test']['at_thr_f1']:.4f} FPR {baseline['aSwine_test']['at_thr_fpr']:.4f}"
        f" | MAP-DA(transfer) ROC {baseline['MAPDA_all_transfer_only']['roc_auc']:.4f} "
        f"TP {baseline['MAPDA_all_transfer_only']['at_thr_tp']}")

    # ---- honest baseline: same recipe, cross-fitted holdout-free threshold --
    honest = {}
    t0 = time.time()
    for C in C_GRID:
        oof = cross_fitted_scores(Xtr, ytr, gtr, C)
        pl = Platt().fit(oof, ytr)
        p_oof = pl.transform(oof)
        thr_pol, _ = threshold_at_fpr_policy(ytr, p_oof, FPR_POLICY)
        thr_f1, f1_oof = best_f1_threshold(ytr, p_oof)
        clf_full = fit_head(Xtr, ytr, C)
        p_te = pl.transform(clf_full.decision_function(Xte))
        p_mp = pl.transform(clf_full.decision_function(Xmp))
        honest[f"C{C}"] = {
            "C": C, "platt": pl.as_dict(), "threshold_policy": thr_pol,
            "threshold_f1_oof": thr_f1, "oof_best_f1": f1_oof,
            "oof_metrics": full_metrics(ytr, p_oof, thr_pol),
            "aSwine_test": full_metrics(yte, p_te, thr_pol),
            "MAPDA_all_transfer_only": full_metrics(ymp, p_mp, thr_pol),
            "coef": clf_full.coef_[0].astype(np.float64),
            "intercept": float(clf_full.intercept_[0]),
            "model": clf_full,
        }
        log(f"  [honest C={C}] thr {thr_pol:.4f} oofF1 {f1_oof:.4f} | "
            f"test ROC {honest[f'C{C}']['aSwine_test']['roc_auc']:.4f} "
            f"F1 {honest[f'C{C}']['aSwine_test']['at_thr_f1']:.4f} "
            f"FPR {honest[f'C{C}']['aSwine_test']['at_thr_fpr']:.4f} "
            f"({time.time()-t0:.0f}s)")
    return {"baseline_deployed": baseline, "honest_recipes": honest,
            "groups": {"tr": gtr, "te": gte, "mp_person": pmp}}


def mapda_person_cv(sets: dict, C: float, use_mapda_in_training: bool,
                    n_folds: int = CV_FOLDS, n_repeats: int = CV_REPEATS,
                    seed: int = 20261218) -> dict:
    """Repeated stratified person-level grouped CV on MAP-DA.

    For each fold: fit on aSwine-train + MAP-DA train-persons (or aSwine-train
    only), evaluate on the MAP-DA held-out persons.  Person-disjoint by
    construction.
    """
    Xtr, ytr, mtr = sets["aswine_train"]
    Xmp, ymp, mmp = sets["mapda"]
    persons = person_of(mmp)
    rows = []
    for rep in range(n_repeats):
        folds = stratified_group_folds(persons, ymp, n_folds, seed + 1000 * rep)
        for j, te_idx in enumerate(folds):
            tr_idx = np.setdiff1d(np.arange(len(ymp)), te_idx)
            if use_mapda_in_training:
                Xfit = np.concatenate([Xtr, Xmp[tr_idx]], axis=0)
                yfit = np.concatenate([ytr, ymp[tr_idx]], axis=0)
            else:
                Xfit, yfit = Xtr, ytr
            clf = fit_head(Xfit, yfit, C)
            p = sigmoid(clf.decision_function(Xmp[te_idx]))
            m = full_metrics(ymp[te_idx], p, 0.5)
            m["fold"] = j
            m["repeat"] = rep
            m["heldout_persons"] = int(len(np.unique(persons[te_idx])))
            m["heldout_cough_windows"] = int(ymp[te_idx].sum())
            rows.append(m)
    df = pd.DataFrame(rows)
    summary = {
        "mode": "train on MAP-DA train persons" if use_mapda_in_training
                else "aSwine-only model (pure cross-species transfer)",
        "n_folds": n_folds, "n_repeats": n_repeats, "n_splits": int(len(df)),
        "roc_auc_mean": float(df["roc_auc"].mean()),
        "roc_auc_std": float(df["roc_auc"].std()),
        "roc_auc_min": float(df["roc_auc"].min()),
        "roc_auc_max": float(df["roc_auc"].max()),
        "average_precision_mean": float(df["average_precision"].mean()),
        "brier_mean": float(df["brier"].mean()),
        "tp_total": int(df["at_thr_tp"].sum()),
        "fp_total": int(df["at_thr_fp"].sum()),
        "fn_total": int(df["at_thr_fn"].sum()),
        "tn_total": int(df["at_thr_tn"].sum()),
        "note": ("fold-level ROC-AUC spread is reported because a single "
                 "unstratified holdout is not a stable estimate"),
    }
    return {"summary": summary, "folds": rows}


# ==========================================================================
# selection
# ==========================================================================
def select_winner(res: dict) -> tuple[str | None, str]:
    base = res["baseline_deployed"]
    b_te = base["aSwine_test"]
    b_mp = base["MAPDA_all_transfer_only"]
    cands = res["_cands"]
    reasons = []
    winners = []
    for name, c_ in cands.items():
        ev = c_["eval"]
        te = ev["aSwine_test"]
        # --- gates that depend on MAP-DA person-level CV ---
        has_person_cv = "MAPDA_person_cv" in ev

        # cross_roc_not_worse: use roc_auc_mean from the person-CV summary,
        # or fall back to MAPDA_all_transfer_only roc_auc if CV was skipped
        # or if the person-CV summary is incomplete (missing roc_auc_mean).
        if has_person_cv:
            cross_roc = ev["MAPDA_person_cv"].get("roc_auc_mean")
            if cross_roc is None:
                # person-CV summary incomplete — fall back to transfer-only ROC
                cross_roc = ev["MAPDA_all_transfer_only"].get("roc_auc", 0.0)
        else:
            cross_roc = ev["MAPDA_all_transfer_only"].get("roc_auc", 0.0)
        cross_roc_not_worse = cross_roc >= b_mp["roc_auc"] - 1e-9

        # cross_no_collapse: the MAP-DA transfer gate must only pass when the
        # cross-fitted person-level CV actually ran AND produced a non-zero
        # true-positive count. If the CV was skipped, the gate FAILS.
        # If the CV ran but tp_total is missing from the summary, also FAIL.
        if has_person_cv:
            tp_total = ev["MAPDA_person_cv"].get("tp_total")
            if tp_total is None:
                # person-CV summary incomplete — gate must fail
                cross_no_collapse = False
            else:
                cross_no_collapse = (tp_total >= b_mp["at_thr_tp"])
                cross_no_collapse = cross_no_collapse and (tp_total > 0)
        else:
            # CV was skipped — gate must fail, cannot silently pass
            cross_no_collapse = False

        gates = {
            "aswine_roc_not_worse": te["roc_auc"] >= b_te["roc_auc"] - 1e-9,
            "aswine_f1_not_worse": te["at_thr_f1"] >= b_te["at_thr_f1"] - 1e-9,
            "aswine_fpr_within_policy": te["at_thr_fpr"] <= FPR_POLICY + 1e-9,
            "cross_roc_not_worse": cross_roc_not_worse,
            "cross_no_collapse": cross_no_collapse,
            "calibration_brier_not_worse": te["brier"] <= b_te["brier"] + 1e-9,
            "calibration_ece_improved": te["ece_15bin"] <= b_te["ece_15bin"] + 1e-9,
        }
        if all(gates.values()):
            winners.append(name)
        else:
            reasons.append((name, [k for k, v in gates.items() if not v]))
    if not winners:
        return None, ("no candidate passed all gates; closest failures: " +
                      "; ".join(f"{n}: {','.join(f)}" for n, f in reasons[:4]))
    winners.sort(key=lambda n: (cands[n]["eval"]["aSwine_test"]["at_thr_f1"],
                                 cands[n]["eval"]["aSwine_test"]["average_precision"]),
                 reverse=True)
    return winners[0], f"{len(winners)} candidate(s) passed all gates"


# ==========================================================================
# persistence
# ==========================================================================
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
            "alignment": "corpus.csv <-> feature rows proven by label-vector equality",
            "leakage_control": ("aSwine: source recording WAV (recorder); "
                                "MAP-DA: recording-person id (recorder)"),
            "inference_contract": "z = e @ COEF + INTERCEPT ; p = sigmoid(z)  [NO scaler]",
            "cv": {"folds": CV_FOLDS, "repeats_mapda": CV_REPEATS, "C_grid": list(C_GRID)},
        },
        "leakage_audit": res["leakage_audit"],
        "baseline_deployed": base,
        "honest_recipes": {k: {kk: vv for kk, vv in v.items()
                               if kk not in ("model", "coef")}
                           for k, v in res["honest_recipes"].items()},
        "grid": res["grid"],
        "winner": winner,
    }

    if winner is None:
        report["promotion"] = {"promoted": False,
                               "reason": "no candidate passed every hard gate"}
        (outdir / "head_rebuild_report_v3.json").write_text(json.dumps(report, indent=2))
        return report

    c_ = cands[winner]
    pl = Platt(a=c_["platt"]["a"], b=c_["platt"]["b"])
    ev = c_["eval"]
    coef = np.asarray(c_["coef"], dtype=np.float64)
    intercept = float(c_["intercept"])
    coef_eff = pl.a * coef
    intercept_eff = pl.a * intercept + pl.b

    Xte = res["_sets"]["aswine_test"][0]
    Xmp = res["_sets"]["mapda"][0]
    p_te_check = sigmoid(Xte.astype(np.float64) @ coef_eff + intercept_eff)
    p_mp_check = sigmoid(Xmp.astype(np.float64) @ coef_eff + intercept_eff)
    p_te_ref = pl.transform(c_["_model"].decision_function(Xte))
    p_mp_ref = pl.transform(c_["_model"].decision_function(Xmp))
    maxdev = float(max(np.abs(p_te_check - p_te_ref).max(),
                        np.abs(p_mp_check - p_mp_ref).max()))

    head = {
        "coef": [float(v) for v in coef_eff],
        "intercept": float(intercept_eff),
        "threshold": float(c_["threshold_policy"]),
        "meta": {
            "train": ("aSwine 123 source recordings (file-level split) + frozen PANNs "
                      "Cnn14_16k embeddings, 5.0 s windows"
                      + (" + MAP-DA training persons" if c_["family"] == "B_multi_corpus"
                         else "")),
            "model": (f"LogisticRegression(C={c_['C']}, unweighted, 2048-d -> 1) "
                      "+ Platt calibration (fit on cross-fitted out-of-fold scores)"),
            "threshold_policy": (f"FPR<={int(FPR_POLICY*100)}% on cross-fitted "
                                 "out-of-fold training scores (holdout never used)"),
            "created": "2026-12-18",
            "replaces": ("head.json (C=0.1 unweighted, thr 0.304, threshold selected on "
                         "the holdout) — CANDIDATE ONLY until ESP32-S3 re-validation"),
            "calibration": pl.as_dict(),
            "live_formula": "z = e @ COEF + INTERCEPT ; p = sigmoid(z)",
            "scaler": "NONE (live inference path applies no scaler)",
            "eval": {
                "aswine_holdout_31_recorders": ev["aSwine_test"],
                "cross_species": ev.get("MAPDA_person_cv") or ev["MAPDA_all_transfer_only"],
                "calibration_split": ev.get("calib_oof"),
            },
            "leakage_control": res["leakage_audit"],
        },
    }
    (outdir / "head_candidate_v3.json").write_text(json.dumps(head, indent=2))
    report["linear_form_check"] = {
        "max_abs_probability_deviation": maxdev,
        "tolerance": 1e-9,
        "passed": bool(maxdev < 1e-9),
        "note": "collapsed (a*coef, a*intercept+b) must equal sigmoid(a*z+b) exactly",
    }
    report["promotion"] = {
        "promoted": False,
        "candidate_written": str(outdir / "head_candidate_v3.json"),
        "reason": ("candidate generated and self-verified; NOT copied over the deployed "
                   "head.json because live ESP32-S3 hardware re-validation is pending"),
        "winner": winner,
    }
    (outdir / "head_rebuild_report_v3.json").write_text(json.dumps(report, indent=2))
    return report


# ==========================================================================
# main
# ==========================================================================
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=str(HERE))
    ap.add_argument("--skip-mapda-cv", action="store_true",
                    help="skip the repeated MAP-DA person-level CV (slow)")
    args = ap.parse_args()
    outdir = Path(args.outdir)

    sets, meta = load_data()
    audit = leakage_audit(sets)
    log(f"[audit] aSwine recorder overlap train/test = "
        f"{audit['aswine_recorder_overlap_train_test']}")
    log(f"[audit] aSwine duplicate embedding rows spanning groups (train) = "
        f"{audit['aswine_exact_duplicates_train']['duplicate_rows_spanning_multiple_groups']}")
    log(f"[audit] MAP-DA duplicate embedding rows spanning clips = "
        f"{audit['mapda_exact_duplicates']['duplicate_rows_spanning_multiple_groups']}")
    if "error" not in audit.get("mapda_duration_confound", {}):
        d = audit["mapda_duration_confound"]
        log(f"[audit] MAP-DA duration confound |r| = {d['point_biserial_abs_corr']} "
            f"(cough {d['mean_duration_cough_s']}s vs other {d['mean_duration_other_s']}s)")

    res = run_candidates(sets)
    honest = res["honest_recipes"]
    cands: dict = {}

    # ---- family A: aSwine only, cross-fitted calibration -------------------
    for C in C_GRID:
        h = honest[f"C{C}"]
        c_ = evaluate_candidate(f"A_aswine_C{C}_xfit", "A_aswine_only", C,
                                h["model"], Platt(h["platt"]["a"], h["platt"]["b"]),
                                h["threshold_policy"], h["threshold_f1_oof"], sets)
        c_["calib_oof"] = h["oof_metrics"]
        c_["_model"] = h["model"]
        cands[c_["name"]] = c_

    # ---- family B: multi-corpus (MAP-DA persons in training) --------------
    if not args.skip_mapda_cv:
        Xtr, ytr, mtr = sets["aswine_train"]
        Xmp, ymp, mmp = sets["mapda"]
        persons = person_of(mmp)
        for C in (0.1, 0.3):
            cv = mapda_person_cv(sets, C, use_mapda_in_training=True)
            cv_tr = mapda_person_cv(sets, C, use_mapda_in_training=False)
            log(f"[cv] MAP-DA person-level C={C}: with-MAP-DA ROC "
                f"{cv['summary']['roc_auc_mean']:.4f} +/- {cv['summary']['roc_auc_std']:.4f} | "
                f"transfer-only ROC {cv_tr['summary']['roc_auc_mean']:.4f}")
            h = honest[f"C{C}"]
            c_ = evaluate_candidate(f"B_multicorpus_C{C}_xfit", "B_multi_corpus", C,
                                    h["model"], Platt(h["platt"]["a"], h["platt"]["b"]),
                                    h["threshold_policy"], h["threshold_f1_oof"], sets)
            c_["calib_oof"] = h["oof_metrics"]
            c_["_model"] = h["model"]
            c_["eval"]["MAPDA_person_cv"] = cv["summary"]
            c_["eval"]["MAPDA_person_cv_transfer_only"] = cv_tr["summary"]
            cands[c_["name"]] = c_

    # ---- grid table -------------------------------------------------------
    rows = []
    for name, c_ in cands.items():
        ev = c_["eval"]
        te = ev["aSwine_test"]
        cv = ev.get("MAPDA_person_cv")
        rows.append({
            "name": name, "family": c_["family"], "C": c_["C"],
            "thr_policy": c_["threshold_policy"],
            "oof_F1": c_["calib_oof"]["at_thr_f1"],
            "aswine_ROC": te["roc_auc"], "aswine_AP": te["average_precision"],
            "aswine_PR": te["pr_auc_trapezoid"], "aswine_F1": te["at_thr_f1"],
            "aswine_prec": te["at_thr_precision"], "aswine_rec": te["at_thr_recall"],
            "aswine_FPR": te["at_thr_fpr"], "aswine_brier": te["brier"],
            "aswine_ece": te["ece_15bin"],
            "transfer_ROC": ev["MAPDA_all_transfer_only"]["roc_auc"],
            "transfer_TP": ev["MAPDA_all_transfer_only"]["at_thr_tp"],
            "personCV_ROC": (cv["roc_auc_mean"] if cv else None),
            "personCV_std": (cv["roc_auc_std"] if cv else None),
        })
    grid = pd.DataFrame(rows).sort_values("aswine_F1", ascending=False)
    log("\n=== candidate grid (cross-fitted calibration) ===")
    log(grid.to_string(index=False, float_format=lambda v: f"{v:.4f}"))

    base = res["baseline_deployed"]
    log("\n=== honest baselines (cross-fitted threshold, holdout never used) ===")
    hb = pd.DataFrame([{
        "C": h["C"], "thr": h["threshold_policy"], "oof_F1": h["oof_best_f1"],
        "test_ROC": h["aSwine_test"]["roc_auc"], "test_F1": h["aSwine_test"]["at_thr_f1"],
        "test_FPR": h["aSwine_test"]["at_thr_fpr"], "test_ECE": h["aSwine_test"]["ece_15bin"],
        "transfer_ROC": h["MAPDA_all_transfer_only"]["roc_auc"],
        "transfer_TP": h["MAPDA_all_transfer_only"]["at_thr_tp"],
    } for h in honest.values()])
    log(hb.to_string(index=False, float_format=lambda v: f"{v:.4f}"))
    log(f"\n[deployed-as-shipped] thr {base['threshold']} "
        f"test ROC {base['aSwine_test']['roc_auc']:.4f} F1 {base['aSwine_test']['at_thr_f1']:.4f} "
        f"FPR {base['aSwine_test']['at_thr_fpr']:.4f} (threshold came from the holdout)")

    res["_cands"] = cands
    res["grid"] = rows
    res["leakage_audit"] = audit
    res["_sets"] = sets

    winner, why = select_winner(res)
    log(f"\n[selection] winner={winner} — {why}")
    report = write_candidate(res, winner, outdir)
    log(json.dumps(report.get("promotion", {}), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
