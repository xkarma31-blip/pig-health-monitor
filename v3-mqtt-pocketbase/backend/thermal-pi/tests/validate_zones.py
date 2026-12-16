#!/usr/bin/env python3
"""
End-to-end validation of the zone fever pipeline vs the legacy hotspot scan.

    cd backend/thermal-pi && python3 tests/validate_zones.py

Runs fifteen scenarios through:
  A. the LEGACY path — one scalar: the mean of a 3x3 cluster around the hottest
     pixel, compared against the absolute clinical fever threshold. This is what
     pigpulse_stats.py / mlx_reader.py do today.
  B. the NEW path — drift compensation -> per-pixel rolling baseline ->
     connected-zone deviation -> a three-layer verdict, with the layer that made
     each call recorded in `reason`.

The three layers, and what each one can see that the others cannot:
  1. absolute_floor      peak >= 37.5 C of SKIN temperature (config.PIG_TEMP_FEVER,
                         the midpoint of the measured healthy 36.7 C and the
                         measured fever-onset 38.5 C). No history needed, works
                         on frame one. Sees: a severe fever, a pig feverish
                         since power-on -- but only when the reading is ALSO
                         corroborated. An ordinary FEVER needs animal shape
                         AND herd-relative or temporal corroboration; without
                         animal shape the reading is reported as HOTSPOT,
                         because a single absolute number cannot say the hot
                         thing is a pig. The HYPERTHERMIA threshold (39.5 C)
                         is the deliberate exception: an animal-shaped
                         emergency raises the flag on its own.
  2. herd_relative       peak >= median(core temps of the other animals) + 1.5 C.
                         Simultaneous comparison, so no lag. Sees: one pig
                         rising among pennates, even when its absolute
                         temperature stays under 40 C.
  3. temporal_baseline   peak >= that pixel's own rolling median + 1.5 C.
                         Sees: the whole herd rising together, which layer 2 is
                         blind to by construction.

Writes JSON next to this file. All numbers are model-based: the scene is
synthetic (see sim_thermal.py), so these are algorithm-behaviour results — an
upper bound on a clean model, not field accuracy.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import radiometry as R          # noqa: E402
import sim_thermal as S         # noqa: E402

H, W = R.H, R.W
# The legacy path compares its hottest-3x3 scalar against the same skin-domain
# fever floor the zone path uses, so the two arms of each scenario are scoring
# against one threshold, not two. Read it from the pipeline config rather than
# restating it, so this cannot drift from config.py again.
FEVER_FLOOR = R.ZoneFeverPipeline().proj["fever"]
ALERT = ("FEVER", "HYPERTHERMIA")


def legacy_scalar(frame: np.ndarray) -> dict:
    """Reproduces the current node's reduction: hottest pixel -> 3x3 mean."""
    f = np.asarray(frame, dtype=np.float64).reshape(H, W)
    r, c = np.unravel_index(int(np.argmax(f)), f.shape)
    r0, r1 = max(0, r - 1), min(H, r + 2)
    c0, c1 = max(0, c - 1), min(W, c + 2)
    return {
        "hotspot": float(f[r0:r1, c0:c1].mean()),
        "max": float(f.max()),
        "center": float(f[11:13, 15:17].mean()),
    }


def _verdict(expect: str, observed: str) -> str:
    """Map (what the scenario is, what the pipeline said) to a score.

    HOTSPOT counts as correct for a no-fever scene: the pipeline said "something
    warm is in the field, inspect it" and did NOT claim a pig was febrile. That
    is the honest output for a sun-baked wall, and it is the difference between
    an alarm that costs trust and an advisory that points a human at the wall.
    """
    if expect == "fever":
        return "true_positive" if observed == "fever" else "false_negative"
    if expect == "no_fever":
        return "false_positive" if observed == "fever" else "true_negative"
    if expect == "fault":
        return "true_negative" if observed == "fault" else "false_positive"
    if expect == "flagged":
        return ("false_negative" if observed == "no_fever"
                else "true_negative")
    raise ValueError(expect)


def run_scenario(name: str, cfg: S.SimConfig, pigs=None,
                 pipe_cfg: R.PipelineConfig | None = None,
                 expect: str = "no_fever") -> dict:
    sim = S.ThermalSim(cfg, pigs)
    pipe = R.ZoneFeverPipeline(pipe_cfg)

    legacy_alarms, new_alarms = [], []
    hotspot_series, pig_true_series, t_series = [], [], []
    first_new_alert_t, first_legacy_alert_t = None, None
    correct_zone_hits, total_alert_zones = 0, 0
    reasons: dict[str, int] = {}
    signals: dict[str, int] = {}
    animals, cand_px, zoned_px, coverage = 0, 0, 0, None
    hotspot_frames = 0
    alarm_episodes = 0
    prev_alarm = False
    sensor_fault = None

    truth_fever = [p for p in sim.pigs if p.fever]
    # Ground truth for localisation is EVERY truly febrile animal, not the first
    # one. Scoring an all-febrile herd against a single animal made a correct
    # 4-of-4 detection look like 0.25 accuracy — a metric bug, not a detector bug.
    fever_rcs = [(p.row, p.col) for p in truth_fever]
    # The pigs that are the subject of this scenario. meta["pigs"][i]["fever"]
    # is TIME-AWARE (false before the onset), so it cannot be used to decide
    # which pigs are the febrile ones here.
    fever_ids = {p.pig_id for p in truth_fever}

    t0_max_true = None
    for frame, true_field, meta in sim.run():
        if t0_max_true is None:
            # First-frame maximum over the FEBRILE pigs only. Taking the
            # maximum over every pig made a healthy animal that already sat
            # above the fever floor mark the whole group as pre-existing, and
            # the detection latency of a mixed group was nulled out.
            t0_max_true = max((p["trueC"] for p in meta["pigs"]
                               if p["pigId"] in fever_ids),
                              default=float("nan"))
        leg = legacy_scalar(frame)
        out = pipe.update(frame, meta["t_s"], meta["ambientC"])

        if leg["hotspot"] >= FEVER_FLOOR or leg["max"] >= FEVER_FLOOR:
            legacy_alarms.append(meta["t_s"])
            if first_legacy_alert_t is None:
                first_legacy_alert_t = meta["t_s"]

        if out["alerts"]:
            new_alarms.append(meta["t_s"])
            if first_new_alert_t is None:
                first_new_alert_t = meta["t_s"]
            if not prev_alarm:
                alarm_episodes += 1
            prev_alarm = True
            for z in out["zones"]:
                if z["classification"] in ALERT:
                    total_alert_zones += 1
                    rk = z.get("reason", "?")
                    reasons[rk] = reasons.get(rk, 0) + 1
                    if any(abs(z["peakRow"] - fr) <= 3
                           and abs(z["peakCol"] - fc) <= 3
                           for fr, fc in fever_rcs):
                        correct_zone_hits += 1
        else:
            prev_alarm = False

        if any(z["classification"] == "HOTSPOT" for z in out["zones"]):
            hotspot_frames += 1
        for z in out["zones"]:
            for sig in z.get("layers") or []:
                signals[sig] = signals.get(sig, 0) + 1

        sensor_fault = out.get("sensorFault") or sensor_fault
        hotspot_series.append(leg["hotspot"])
        pig_true_series.append(max((p["trueC"] for p in meta["pigs"]),
                                   default=float("nan")))
        t_series.append(meta["t_s"])
        animals = out["animalCount"]
        truth_animals = len(meta["pigs"])
        cand_px, zoned_px = out["candidatePx"], out["zonedPx"]
        coverage = out["pixelCoverage"]

    hotspot_series = np.asarray(hotspot_series)
    pig_true_series = np.asarray(pig_true_series)
    hs_drift = float(hotspot_series.max() - hotspot_series.min())
    pig_drift = float(np.nanmax(pig_true_series) - np.nanmin(pig_true_series))
    warm = np.asarray(t_series) <= 300.0
    warm_hs = float(hotspot_series[warm].max() - hotspot_series[warm].min()) if warm.any() else 0.0

    observed = "fever" if new_alarms else ("fault" if sensor_fault else
                                          ("hotspot" if hotspot_frames else
                                           "no_fever"))
    # Latency is only meaningful when the fever actually ONSET inside the run.
    # Three ways an animal can already be febrile when the recording starts: no
    # onset delay, no modelled rise (a chronically hot animal), or already above
    # the skin fever floor on frame one.
    preexisting = bool(truth_fever) and (
        cfg.fever_start_s <= 0.0
        or cfg.fever_rise_c <= 0.0
        or (t0_max_true is not None and t0_max_true >= FEVER_FLOOR))
    latency = (None if first_new_alert_t is None or not truth_fever or preexisting
               else round(first_new_alert_t - cfg.fever_start_s, 1))

    return {
        "scenario": name,
        "expectation": expect,
        "observed": observed,
        "verdict": _verdict(expect, observed),
        "frames": len(t_series),
        "fever_present": bool(truth_fever),
        "fever_preexisting": preexisting,
        "legacy_alarm_frames": len(legacy_alarms),
        "new_alarm_frames": len(new_alarms),
        "alarm_episodes": alarm_episodes,
        "hotspot_frames": hotspot_frames,
        "legacy_first_alarm_s": first_legacy_alert_t,
        "new_first_alarm_s": first_new_alert_t,
        "detection_latency_s": latency,
        "legacy_hotspot_span_c": round(hs_drift, 2),
        "true_pig_span_c": round(pig_drift, 2),
        "warmup_hotspot_span_c": round(warm_hs, 2),
        # Undefined (None), not 0.0, when there is nothing to score against:
        # with no alerted zone there is no alert to localise, and with no
        # truly febrile animal (e.g. the double-emissivity scenario) every
        # alerted zone fails the empty ground-truth check by construction.
        # 0.0 would read as "the alerts were all misplaced".
        "zone_localisation_accuracy": (None if (not total_alert_zones
                                                or not fever_rcs)
                                       else round(correct_zone_hits / total_alert_zones, 3)),
        "layers_that_fired": reasons,
        "signals_seen": signals,
        "animal_count": animals,
        "animal_count_truth": truth_animals,
        "census_error": animals - truth_animals,
        "candidate_px": cand_px,
        "zoned_px": zoned_px,
        "pixel_coverage": coverage,
        "final_drift_bias_c": round(pipe.drift.bias_c, 3),
        "baseline_frames": out["baselineFrames"],
        "herd_ref_c": out["herdRefC"],
        "sensor_fault": sensor_fault,
    }


def herd(spread=0.25, n=4):
    """A pen of n pigs around 35.0 C SKIN (ear base) with per-animal variation."""
    rng = np.random.default_rng(11)
    spots = [(9.0, 7.0), (12.0, 18.0), (16.0, 27.0), (14.0, 9.0), (9.0, 22.0)]
    return [S.PigTruth(f"pig-{i+1:02d}", r, c, 35.0 + float(rng.normal(0, spread)))
            for i, (r, c) in enumerate(spots[:n])]


def febrile(pigs, idx=1):
    pigs[idx].fever = True
    return pigs


def all_febrile(pigs):
    for p in pigs:
        p.fever = True
    return pigs


def main() -> int:
    sc = []

    # ---- 1-8: the operating envelope --------------------------------------
    sc.append(run_scenario(
        "healthy_stable_barn",
        S.SimConfig(frames=90, n_pigs=4, fever_rise_c=0.0, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12),
        herd(), expect="no_fever"))

    sc.append(run_scenario(
        "febrile_pig_clean",
        S.SimConfig(frames=110, n_pigs=4, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12,
                    fever_start_s=100.0, fever_rise_c=3.3),
        febrile(herd()), expect="fever"))

    sc.append(run_scenario(
        "ambient_swing_open_air",
        S.SimConfig(frames=90, n_pigs=4, fever_rise_c=0.0, warmup_drift_c=0.0,
                    ambient_swing_c=6.0, ambient_period_s=900.0,
                    noise_sigma_c=0.12),
        herd(), expect="no_fever"))

    sc.append(run_scenario(
        "sensor_warmup_drift",
        S.SimConfig(frames=90, n_pigs=4, fever_rise_c=0.0,
                    warmup_drift_c=2.6, warmup_tau_s=150.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12),
        herd(), expect="no_fever"))

    sc.append(run_scenario(
        "drift_plus_fever",
        S.SimConfig(frames=110, n_pigs=4, warmup_drift_c=2.6, warmup_tau_s=150.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12,
                    fever_start_s=100.0, fever_rise_c=3.3),
        febrile(herd()), expect="fever"))

    sc.append(run_scenario(
        "static_warm_wall_39c",
        S.SimConfig(frames=90, n_pigs=4, fever_rise_c=0.0, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12, wall_patch_c=39.5,
                    wall_patch_rcwh=(6, 24, 4, 7)),
        herd(), expect="no_fever"))

    sc.append(run_scenario(
        "static_hot_wall_44c",
        S.SimConfig(frames=90, n_pigs=4, fever_rise_c=0.0, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12, wall_patch_c=44.0,
                    wall_patch_rcwh=(6, 24, 4, 7)),
        herd(), expect="no_fever"))

    sc.append(run_scenario(
        "double_emissivity_correction",
        S.SimConfig(frames=90, n_pigs=4, fever_rise_c=0.0, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12,
                    double_correct_emissivity=True),
        # Injected data corruption: every pixel is ~+3.9 C biased. The pipeline
        # cannot know the cause, but it must not report a calm, healthy pen.
        herd(), expect="flagged"))

    # ---- 8: layer 2 alone can make the call -------------------------------
    # A cold barn where 40 C is never reached, and one chronically hot animal.
    # The absolute floor is silent by construction; the temporal baseline is
    # silent because nothing is changing. Only the cross-sectional test sees it.
    cold = [S.PigTruth("pig-01", 9.0, 7.0, 34.5),
            S.PigTruth("pig-02", 12.0, 18.0, 34.6),
            S.PigTruth("pig-03", 16.0, 27.0, 34.4),
            S.PigTruth("pig-04", 14.0, 9.0, 34.7),
            # Chronically hot, not newly hot: 1.7 C above its pennates and
            # nowhere near the 37.5 C skin fever floor. Marked febrile so the
            # localisation metric has a ground-truth animal to aim at, but
            # fever_rise_c is 0 so nothing is rising: the temporal layer is
            # blind by construction and the absolute layer is silent. Only the
            # cross-sectional layer can see this animal.
            S.PigTruth("pig-05", 9.0, 22.0, 36.3, fever=True)]
    sc.append(run_scenario(
        "L2_hot_animal_cold_herd",
        S.SimConfig(frames=90, n_pigs=5, fever_rise_c=0.0, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12),
        cold, expect="fever"))

    # ---- 9a: a dense pen — does the census survive merging? ----------------
    # Twenty animals close enough that their fringes merge. Zone count is not an
    # animal count; the local-maxima census must still find them.
    packed = [S.PigTruth(f"pig-{i+1:02d}", 5.0 + 3.0 * (i // 7),
                         3.0 + 4.0 * (i % 7), 35.0)
              for i in range(20)]
    packed[6] = S.PigTruth("pig-07", 5.0, 27.0, 37.9, fever=True)
    sc.append(run_scenario(
        "dense_pen_20_animals",
        S.SimConfig(frames=60, n_pigs=20, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12,
                    fever_start_s=40.0, fever_rise_c=0.8),
        packed, expect="fever"))

    # ---- 9b: the oversize drop, and the test that survives it -------------
    # The camera is covered, or looking at a sun-baked surface: every pixel
    # reads 42 C. One component of 768 px, above max_area_px, so extract_zones
    # returns NOTHING — the zone path and every test built on it go silent, and
    # a blind camera reports a calm empty pen. The pixel-level absolute test has
    # no geometry to defeat. pixelCoverage and sensorFault make the difference
    # between "fever" and "this camera is not seeing a pen" observable.
    sc.append(run_scenario(
        "camera_covered_42c",
        S.SimConfig(frames=60, n_pigs=4, fever_rise_c=0.0, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12,
                    wall_patch_c=42.0, wall_patch_rcwh=(0, 0, 24, 32)),
        herd(), expect="fault"))

    # ---- 10: layer 3 alone can make the call ------------------------------
    # The whole herd rises together and stays under 40 C. Layer 2 is blind (the
    # median rises with them). A 30 s ramp is far shorter than the 120 s
    # baseline window, so the rolling median is still sitting on pre-fever
    # values when the fever peaks and layer 3 sees the full excursion.
    fast_herd = [S.PigTruth(f"pig-{i+1:02d}", r, c, 34.8)
                 for i, (r, c) in enumerate([(9.0, 7.0), (12.0, 18.0),
                                             (16.0, 27.0), (14.0, 9.0)])]
    sc.append(run_scenario(
        "L3_herd_wide_rise_fast",
        S.SimConfig(frames=110, n_pigs=4, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12, fever_start_s=100.0,
                    # +2.2 C keeps the peak at 37.0 C, BELOW the 37.5 C absolute
                    # floor, so layer 3 is provably the layer that fires.
                    fever_rise_c=2.2, fever_ramp_s=30.0),
        all_febrile(fast_herd), expect="fever"))

    # ---- 11/12: the honest gap, and the parameter that closes it ----------
    # Same slow, herd-wide, sub-40 C fever. The only difference is the baseline
    # window: 30 frames (2 min) vs 900 frames (1 h).
    slow_cfg = dict(frames=1500, n_pigs=4, warmup_drift_c=0.0,
                    ambient_swing_c=0.0, noise_sigma_c=0.12,
                    fever_start_s=3600.0, fever_rise_c=2.2, fever_ramp_s=600.0)

    def slow_pigs():
        return [S.PigTruth(f"pig-{i+1:02d}", r, c, 34.8)
                for i, (r, c) in enumerate([(9.0, 7.0), (12.0, 18.0),
                                            (16.0, 27.0), (14.0, 9.0)])]

    sc.append(run_scenario(
        "L3_slow_rise_window_2min",
        S.SimConfig(**slow_cfg), all_febrile(slow_pigs()), expect="fever"))

    sc.append(run_scenario(
        "L3_slow_rise_window_1h",
        S.SimConfig(**slow_cfg), all_febrile(slow_pigs()),
        R.PipelineConfig(baseline_window=900, baseline_warmup=30), expect="fever"))

    # ---- 13: the drift compensator's own failure mode ---------------------
    # An open-air ambient swing looks exactly like sensor drift when the
    # reference region sits in that air. Measures how much real scene change the
    # correction absorbs.
    sc.append(run_scenario(
        "ambient_swing_plus_fever",
        S.SimConfig(frames=110, n_pigs=4, warmup_drift_c=0.0,
                    ambient_swing_c=6.0, ambient_period_s=900.0,
                    noise_sigma_c=0.12, fever_start_s=100.0, fever_rise_c=3.3),
        febrile(herd()), expect="fever"))

    # ---- report -----------------------------------------------------------
    wt = 28
    print("=" * 150)
    print("ZONE FEVER PIPELINE — END-TO-END SCENARIO MATRIX (synthetic MLX90640 scene)")
    print("=" * 150)
    print(f"{'scenario':<{wt}} {'expect':>9} {'observed':>9} {'verdict':>13} "
          f"{'legacy':>6} {'fever':>5} {'eps':>3} {'hot':>4} {'lat_s':>6} "
          f"{'loc':>5} {'pigs':>5} {'cov':>5}  signals")
    print("-" * 150)
    for s in sc:
        lat = s["detection_latency_s"]
        loc = s["zone_localisation_accuracy"]
        cov = s["pixel_coverage"]
        cov_s = f"{cov:.2f}" if cov is not None else "-"
        sig = ", ".join(f"{k}:{v}" for k, v in sorted(s["signals_seen"].items()))
        if not sig and s["sensor_fault"]:
            sig = f"FAULT:{s['sensor_fault']}"
        pigs = f"{s['animal_count']}/{s['animal_count_truth']}"
        print(f"{s['scenario']:<{wt}} {s['expectation']:>9} {s['observed']:>9} "
              f"{s['verdict']:>13} "
              f"{s['legacy_alarm_frames']:>6} "
              f"{s['new_alarm_frames']:>5} "
              f"{s['alarm_episodes']:>3} "
              f"{s['hotspot_frames']:>4} "
              f"{(str(lat) if lat is not None else '-'):>6} "
              f"{(f'{loc:.2f}' if loc is not None else '-'):>5} "
              f"{pigs:>5} {cov_s:>5}  {sig}")
    print("-" * 150)
    print("legacy/fever = frames raising a fever alarm (HOTSPOT and CAMERA_FAULT are NOT")
    print("fever alarms).  eps = distinct alarm episodes.  hot = frames with a hot spot that")
    print("could not be attributed to an animal.  lat_s = seconds after modelled fever onset,")
    print("blank when the animal was already febrile at start.  loc = fraction of alerted zones")
    print("within 3 px of ANY truly febrile animal.  pigs = census/truth in the last frame.")
    print("cov = fraction of the hot scene the zone layer kept.")

    out_path = os.path.join(HERE, "validation_results.json")
    payload = {"results": sc,
               "note": "synthetic scene; algorithm behaviour only, not field "
                       "accuracy. HOTSPOT = an elevated reading that does not "
                       "meet the fever criteria (a warm region not attributable "
                       "to an animal, or an animal-like region without "
                       "corroboration; not a fever alarm). expect/observed/verdict "
                       "are generated from the scenario's own ground truth."}
    if not _export_report(out_path, payload):
        return 1
    return 0


def _export_report(out_path: str, payload: dict) -> bool:
    """Write the JSON report. False (and a message) on an I/O failure.

    The report is the evidence this script produces, so a silent failure to
    write it would leave the previous run's numbers in place and look like a
    fresh result.

    The payload is serialised BEFORE the report file is touched, and the text
    is written to a temporary file that is then renamed over the report. A
    serialisation failure therefore cannot truncate or partially overwrite the
    previous run's evidence, and a crash mid-write cannot leave a half-written
    report in place either.

    The temporary file is created with tempfile.mkstemp in the report's OWN
    directory, so the rename is atomic (same filesystem) and the name cannot
    collide with another run's temporary file. The descriptor is closed before
    the rename, and only THIS invocation's temporary file is removed on
    failure.
    """
    try:
        text = json.dumps(payload, indent=2)
    except (TypeError, ValueError) as exc:
        print(f"\nERROR: could not serialise the report for {out_path}: {exc}",
              file=sys.stderr)
        return False

    tmp_path = None
    fd = None
    try:
        out_dir = os.path.dirname(os.path.abspath(out_path))
        fd, tmp_path = tempfile.mkstemp(prefix=".validation-", suffix=".json",
                                        dir=out_dir)
        with os.fdopen(fd, "w") as fh:
            # os.fdopen owns the descriptor from here on.
            fd = None
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, out_path)
        tmp_path = None
    except (OSError, ValueError) as exc:
        print(f"\nERROR: could not write {out_path}: {exc}", file=sys.stderr)
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return False
    print(f"\nwrote {out_path}")
    return True


if __name__ == "__main__":
    raise SystemExit(main())
