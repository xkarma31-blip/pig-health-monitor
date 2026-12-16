#!/usr/bin/env python3
"""
Unit tests for radiometry.py. Stdlib unittest + NumPy only.

    cd backend/thermal-pi && python3 -m unittest discover -s tests -v
    # or
    python3 backend/thermal-pi/tests/test_radiometry.py
"""

from __future__ import annotations

import math
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import radiometry as R          # noqa: E402
import sim_thermal as S         # noqa: E402


def _gaussian_field(base_c, mounds, sigma=2.4):
    """A base_c background plus one Gaussian mound per (row, col, core_c).

    The mound is the scene vocabulary of the regression tests below: an
    animal-shaped bump that falls away in every direction. One helper for all
    of them, so a scene is defined by its geometry and nothing else.
    """
    f = np.full((R.H, R.W), float(base_c))
    rr, cc = np.mgrid[0:R.H, 0:R.W]
    for r, c, t in mounds:
        f = f + (float(t) - float(base_c)) * np.exp(
            -((rr - r) ** 2 + (cc - c) ** 2) / (2 * sigma ** 2))
    return f


class TestRadiometricInversion(unittest.TestCase):

    def test_forward_inverse_round_trip(self):
        """The inverse must recover the object temperature for a range of
        operating points — this is what makes the correction trustworthy."""
        for eps in (1.0, 0.98, 0.95, 0.90):
            for t_refl in (10.0, 25.0, 35.0, 50.0):
                for t_obj in (30.0, 36.0, 38.5, 41.0, 45.0):
                    meas = R.blackbody_equivalent(t_obj, eps, t_refl)
                    back = float(R.true_temperature(meas, eps, t_refl, "full"))
                    self.assertAlmostEqual(back, t_obj, places=6,
                                           msg=f"eps={eps} refl={t_refl} obj={t_obj}")

    def test_kelvin_division_is_the_zero_background_case(self):
        """T/eps^0.25 is not a different correction — it is the full equation
        evaluated at T_refl = 0 K. Proves the shortcut is a special case."""
        eps, t_meas = 0.978, 38.5
        shortcut = float(R.true_temperature(t_meas, eps, -273.15, "kelvin_div"))
        at_zero = float(R.true_temperature(t_meas, eps, -273.15, "full"))
        self.assertAlmostEqual(shortcut, at_zero, places=9)

    def test_emissivity_of_one_needs_no_correction(self):
        for mode in ("full", "kelvin_div", "celsius_div"):
            self.assertAlmostEqual(
                float(R.true_temperature(38.5, 1.0, 30.0, mode)), 38.5, places=9,
                msg=mode)

    def test_reflected_temperature_pushes_the_answer_down(self):
        """A hot surround inflates what the camera sees, so the true object
        temperature is LOWER than the reading — the opposite of the naive
        emissivity shortcut, which only ever pushes up."""
        t_meas, eps = 38.5, 0.978
        cold = float(R.true_temperature(t_meas, eps, 0.0, "full"))
        hot = float(R.true_temperature(t_meas, eps, 55.0, "full"))
        self.assertLess(hot, cold)
        self.assertLess(hot, t_meas)

    def test_clamped_input_never_returns_nan(self):
        """Degenerate input (reading below the reflected floor) must clamp, not
        produce NaN or a complex number mid-pipeline."""
        out = R.true_temperature(-10.0, 0.90, 80.0, "full")
        self.assertTrue(np.isfinite(out))


class TestAuditRegression(unittest.TestCase):
    """Locks in the 2026-11-02 source-audit numbers and settles defect #2."""

    def test_audit_three_modes_at_eps_0978(self):
        d = R.emissivity_diagnostic(38.5, 0.978, 30.0)
        # The legacy code path, exactly as the audit reproduced it.
        self.assertAlmostEqual(d["celsius_div_delta_c"], 0.215, places=2)
        # The audit's recommended "fix".
        self.assertAlmostEqual(d["kelvin_div_delta_c"], 1.74, places=2)
        # The physically complete equation, which neither of them is.
        self.assertTrue(0.10 < d["full_delta_c"] < 0.30, d["full_delta_c"])

    def test_the_audits_recommended_fix_is_wrong_by_an_order_of_magnitude(self):
        d = R.emissivity_diagnostic(38.5, 0.978, 30.0)
        self.assertGreater(abs(d["kelvin_div_delta_c"]), 6.0 * abs(d["full_delta_c"]))
        # i.e. the "correction" is ~10x the real correction, and ~4x the whole
        # 1.5 C fever band.

    def test_double_correction_at_the_configured_emissivity_is_catastrophic(self):
        """mlx_reader.py already hands emissivity to the driver. Redoing it in
        Python would add this much bias."""
        err = R.double_correction_error_c(38.5, 0.95, 30.0)
        self.assertGreater(err, 2.0)
        self.assertLess(err, 6.0)


class TestOptics(unittest.TestCase):

    def test_d110_pixel_footprint_matches_the_source_audit(self):
        """CANON said '6x5 cm at 2 m'; the audit corrected it to 17.9x12.8 cm
        for the specified 110-degree part. Pin the corrected value."""
        px_w, px_h = R.pixel_footprint_m(2.0, 110.0, 75.0)
        self.assertAlmostEqual(px_w * 100.0, 17.85, places=1)
        self.assertAlmostEqual(px_h * 100.0, 12.79, places=1)

    def test_d55_pixel_footprint_is_the_source_of_the_old_6x5_cm_claim(self):
        px_w, px_h = R.pixel_footprint_m(2.0, 55.0, 35.0)
        self.assertAlmostEqual(px_w * 100.0, 6.51, places=1)
        self.assertAlmostEqual(px_h * 100.0, 5.25, places=1)


class TestZoneSegmentation(unittest.TestCase):

    def test_two_disjoint_blobs_give_two_labels(self):
        m = np.zeros((R.H, R.W), dtype=bool)
        m[5:8, 5:8] = True
        m[15:18, 25:28] = True
        lab = R.label_zones(m)
        self.assertEqual(len(np.unique(lab[lab > 0])), 2)

    @staticmethod
    def _n_zones(mask):
        lab = R.label_zones(mask)
        return len(np.unique(lab[lab > 0]))

    def test_touching_edge_on_is_one_zone(self):
        m = np.zeros((R.H, R.W), dtype=bool)
        m[5, 5] = True
        m[5, 6] = True
        self.assertEqual(self._n_zones(m), 1)

    def test_diagonal_touch_is_not_one_zone(self):
        """4-connectivity: two pixels meeting only at a corner stay separate, so
        a diagonal chain of noise cannot merge into one phantom zone."""
        m = np.zeros((R.H, R.W), dtype=bool)
        m[5, 5] = True
        m[6, 6] = True
        self.assertEqual(self._n_zones(m), 2)

    def test_ring_around_a_hole_is_one_zone(self):
        """A hollow blob must count once, not once per boundary pixel."""
        m = np.zeros((R.H, R.W), dtype=bool)
        m[10:15, 10:15] = True
        m[11:14, 11:14] = False
        self.assertEqual(self._n_zones(m), 1)

    def test_min_area_filter_kills_single_pixel_spikes(self):
        field = np.full((R.H, R.W), 30.0)
        field[10, 10] = 45.0          # 1 dead-hot pixel: a spike, not a pig
        self.assertEqual(len(R.extract_zones(field, 40.0, min_area_px=6)), 0)
        field[10:13, 10:13] = 41.0    # 9-pixel blob: plausible
        zs = R.extract_zones(field, 40.0, min_area_px=6)
        self.assertEqual(len(zs), 1)
        self.assertEqual(zs[0]["areaPx"], 9)

    def test_roi_excludes_the_wall(self):
        field = np.full((R.H, R.W), 30.0)
        field[0:3, 5:9] = 48.0        # hot wall in the excluded top rows
        roi = np.ones((R.H, R.W), dtype=bool)
        roi[:4, :] = False
        self.assertEqual(len(R.extract_zones(field, 40.0, roi=roi)), 0)

    def test_span_is_reported_in_centimetres_at_the_configured_distance(self):
        field = np.full((R.H, R.W), 30.0)
        field[10:12, 10:14] = 41.0    # 2 rows x 4 cols
        z = R.extract_zones(field, 40.0, min_area_px=4, distance_m=2.0)[0]
        px_w, px_h = R.pixel_footprint_m(2.0, 110.0, 75.0)
        self.assertAlmostEqual(z["spanWidthCm"], round(4 * px_w * 100, 2), places=2)
        self.assertAlmostEqual(z["spanHeightCm"], round(2 * px_h * 100, 2), places=2)


class TestDriftCompensation(unittest.TestCase):

    def test_uniform_drift_is_removed(self):
        """A known reference temperature lets the correction be exact and
        immediate (alpha=1)."""
        comp = R.ReferenceDriftCompensator(ref_true_c=30.0, alpha=1.0)
        field_true = np.full((R.H, R.W), 30.0)
        frame = field_true + 2.0                 # +2 C self-heating
        out, info = comp.update(frame, 10.0)
        residual = float(np.abs(out - field_true).max())
        self.assertLess(residual, 0.05, f"residual {residual}")
        self.assertAlmostEqual(info["driftBiasC"], 2.0, places=2)

    def test_smoothed_correction_converges(self):
        """With smoothing the estimate must reach the true bias within a few
        frames instead of chasing per-frame thermopile noise."""
        comp = R.ReferenceDriftCompensator(ref_true_c=30.0, alpha=0.5)
        field_true = np.full((R.H, R.W), 30.0)
        out = field_true
        info = {}
        for _ in range(12):
            out, info = comp.update(field_true + 2.0, 0.0)
        self.assertLess(float(np.abs(out - field_true).max()), 0.01)
        self.assertAlmostEqual(info["driftBiasC"], 2.0, places=2)

    def test_frozen_mode_needs_calibration_then_tracks(self):
        comp = R.ReferenceDriftCompensator(ref_true_c=None, calib_frames=4, alpha=0.5)
        info = {}
        for _ in range(4):
            _, info = comp.update(np.full((R.H, R.W), 30.0), 0.0)
        self.assertFalse(info["driftReady"])
        out, info = comp.update(np.full((R.H, R.W), 32.0), 4.0)
        self.assertTrue(info["driftReady"])
        self.assertLess(float(np.abs(out - 30.0).max()), 1.5)

    def test_median_reference_ignores_a_passing_pig(self):
        """A pig crossing the reference region must not lurch the correction:
        that is why the reference statistic is a median, not a mean."""
        comp = R.ReferenceDriftCompensator(ref_true_c=30.0, alpha=1.0)
        frame = np.full((R.H, R.W), 30.0)
        frame[0:2, 10:20] = 39.5                 # pig walks through the top rows
        _, info = comp.update(frame, 0.0)
        self.assertLess(abs(info["driftBiasC"]), 0.01)

    def test_settling_model_recovers_known_constants(self):
        m = R.ShutterSettlingModel()
        t = np.linspace(0, 900, 200)
        A_true, tau_true = 2.4, 140.0
        d = A_true * (1.0 - np.exp(-t / tau_true))
        m.fit(t.tolist(), d.tolist())
        self.assertTrue(m.fitted)
        self.assertAlmostEqual(m.A, A_true, places=1)
        self.assertGreater(m.r2, 0.99)


class TestBaseline(unittest.TestCase):

    def test_static_hot_object_is_absorbed_by_the_baseline(self):
        """Honest trade-off, asserted rather than hidden: a static warm region
        becomes the new normal. That is why the pipeline also keeps an absolute
        fever floor — a feverish zone must not be able to learn itself away."""
        bl = R.PixelBaseline(window=12, warmup=6)
        for _ in range(12):
            f = np.full((R.H, R.W), 30.0)
            f[10:13, 10:13] = 39.0
            bl.push(f)
        base = bl.baseline()
        self.assertIsNotNone(base)
        self.assertAlmostEqual(float(base[11, 11]), 39.0, places=3)
        self.assertAlmostEqual(float(base[11, 11] - base[5, 5]), 9.0, places=3)

    def test_median_baseline_resists_a_part_time_occupant(self):
        bl = R.PixelBaseline(window=10, warmup=5)
        for i in range(10):
            f = np.full((R.H, R.W), 30.0)
            if i % 3 == 0:
                f[10, 10] = 40.0      # present 1/3 of the window only
            bl.push(f)
        b = bl.baseline()
        self.assertIsNotNone(b)
        self.assertLess(abs(float(b[10, 10]) - 30.0), 0.6)


class TestPipelineContract(unittest.TestCase):

    def test_python_side_emissivity_correction_is_refused(self):
        cfg = R.PipelineConfig(eps_here=0.95)
        with self.assertRaises(ValueError) as ctx:
            R.ZoneFeverPipeline(cfg)
        self.assertIn("double", str(ctx.exception).lower())

    def test_driver_round_trip_is_identity_so_python_must_not_repeat_it(self):
        """The simulator's forward+inverse pair must cancel to machine
        precision. If the driver already inverted the equation, a Python
        correction has nothing left to fix."""
        sim = S.ThermalSim(S.SimConfig(noise_sigma_c=0.0, dead_pixels=0,
                                       warmup_drift_c=0.0, ambient_swing_c=0.0))
        delivered, true, _ = sim.frame(0.0)
        err = float(np.abs(delivered.reshape(R.H, R.W) - true).max())
        self.assertLess(err, 1e-6, f"driver round-trip error {err}")

    def test_payload_is_a_superset_of_the_live_telemetry_schema(self):
        """Dropping this into thermal_publish.py must not break the app."""
        legacy = {"deviceId", "timestamp", "pigId", "bodyTemp", "temperature",
                  "center", "hotspot", "max", "min", "ambient", "status",
                  "alerts", "verdict"}
        sim = S.ThermalSim(S.SimConfig(frames=20))
        pipe = R.ZoneFeverPipeline()
        for frame, _, meta in sim.run():
            out = pipe.update(frame, meta["t_s"], meta["ambientC"])
        tel = R.to_telemetry_payload(out, "pi-thermal-01")
        self.assertTrue(legacy.issubset(set(tel)), legacy - set(tel))
        self.assertIn("zones", tel)


class TestFeverDetectionEndToEnd(unittest.TestCase):

    def _run(self, cfg: S.SimConfig, pigs=None):
        sim = S.ThermalSim(cfg, pigs)
        pipe = R.ZoneFeverPipeline()
        rows = []
        for frame, true, meta in sim.run():
            rows.append((meta, pipe.update(frame, meta["t_s"], meta["ambientC"])))
        return sim, pipe, rows

    def test_injected_fever_is_detected(self):
        # SKIN temperatures: healthy ear base ~35 C, a developed fever ~38.4 C.
        cfg = S.SimConfig(frames=110, n_pigs=3, noise_sigma_c=0.12,
                          ambient_swing_c=0.0, warmup_drift_c=0.0,
                          fever_start_s=100.0, fever_rise_c=3.3)
        pigs = [
            S.PigTruth("pig-01", 9.0, 7.0, 35.0),
            S.PigTruth("pig-02", 12.0, 18.0, 35.1, fever=True),
            S.PigTruth("pig-03", 16.0, 27.0, 34.9),
        ]
        _, _, rows = self._run(cfg, pigs)
        late = [p for m, p in rows if m["t_s"] >= 400.0]
        self.assertTrue(late, "no frames past t=400 s")
        flagged = [p for p in late if p["alerts"] & 0x01]
        self.assertGreater(len(flagged), 0, "fever never detected")
        worst = max(late, key=lambda p: p["center"])
        # Must clear the SKIN fever floor (37.5 C), not the old rectal one.
        self.assertGreater(worst["center"], 37.5)
        # and the detected zone must be near the feverish pig, not a random spot
        z = worst["zones"][0]
        self.assertLess(abs(z["peakRow"] - 12), 3)
        self.assertLess(abs(z["peakCol"] - 18), 3)

    def test_healthy_pen_on_a_cool_morning_is_silent(self):
        cfg = S.SimConfig(frames=90, n_pigs=3, fever_rise_c=0.0,
                          ambient_start_c=24.0, ambient_swing_c=0.0,
                          warmup_drift_c=0.0, noise_sigma_c=0.12)
        _, _, rows = self._run(cfg)
        alarms = [p for _, p in rows if p["alerts"]]
        self.assertEqual(len(alarms), 0, f"{len(alarms)} false alarms")

    def test_ambient_swing_alone_does_not_raise_an_alarm(self):
        """The open-air case: 6 C swing over 15 minutes, every pig healthy."""
        cfg = S.SimConfig(frames=90, n_pigs=3, fever_rise_c=0.0,
                          ambient_swing_c=6.0, ambient_period_s=900.0,
                          warmup_drift_c=0.0, noise_sigma_c=0.12,
                          pig_ambient_slope=0.0)
        _, _, rows = self._run(cfg)
        alarms = [p for _, p in rows if p["alerts"]]
        self.assertEqual(len(alarms), 0, f"{len(alarms)} false alarms")


class TestThresholdDomain(unittest.TestCase):
    """Locks the 2026-12-02 move from rectal thresholds to measured skin ones.

    The four config thresholds used to be the bench firmware's RECTAL values
    (38.5 / 39.5 / 40.0 / 41.0) compared against MLX90640 skin pixels. No real
    ear base reaches 40 C — measured healthy ear base is 34.3-34.8 C — so the
    absolute fever floor could never fire on a live animal. These tests pin the
    domain so that mistake cannot come back quietly.
    """

    def test_absolute_floor_equals_the_configured_fever_threshold(self):
        import config
        self.assertAlmostEqual(
            R.PipelineConfig().absolute_fever_floor_c, config.PIG_TEMP_FEVER,
            places=6,
            msg="PipelineConfig.absolute_fever_floor_c and config.PIG_TEMP_FEVER "
                "must not diverge")

    def test_project_config_matches_the_config_module(self):
        import config
        proj = R._load_project_config()
        self.assertAlmostEqual(proj["normal_min"], config.PIG_TEMP_NORMAL_MIN)
        self.assertAlmostEqual(proj["normal_max"], config.PIG_TEMP_NORMAL_MAX)
        self.assertAlmostEqual(proj["fever"], config.PIG_TEMP_FEVER)
        self.assertAlmostEqual(proj["hyperthermia"], config.PIG_TEMP_HYPERTHERMIA)

    def test_thresholds_are_skin_domain_not_rectal(self):
        """Each threshold must sit clearly BELOW its core counterpart. Skin is
        not core; if these ever converge, the domain change has been reverted."""
        import config
        for skin, core in ((config.PIG_TEMP_NORMAL_MAX, config.PIG_CORE_NORMAL_MAX),
                           (config.PIG_TEMP_FEVER, config.PIG_CORE_FEVER),
                           (config.PIG_TEMP_HYPERTHERMIA,
                            config.PIG_CORE_HYPERTHERMIA)):
            self.assertLess(skin, core - 1.0,
                            f"{skin} C is not clearly below its core value {core} C")

    def test_thresholds_are_ordered(self):
        import config
        self.assertLess(config.PIG_TEMP_NORMAL_MIN, config.PIG_TEMP_NORMAL_MAX)
        self.assertLess(config.PIG_TEMP_NORMAL_MAX, config.PIG_TEMP_FEVER)
        self.assertLess(config.PIG_TEMP_FEVER, config.PIG_TEMP_HYPERTHERMIA)

    def test_measured_healthy_ear_base_classifies_normal(self):
        """34.3 C is the lowest measured healthy ear-base mean (PMC7204508) and
        34.8 C is the Soerensen needle-probe value. Both must read NORMAL."""
        pipe = R.ZoneFeverPipeline()
        for t in (34.3, 34.8, 35.2):
            zone = {"peakC": t, "deltaC": 0.0, "deltaHerdC": 0.0,
                    "streakFrames": 99, "areaPx": 12}
            verdict, _ = pipe._classify(zone, True, None)
            self.assertEqual(verdict, "NORMAL", f"{t} C -> {verdict}")

    def test_measured_febrile_skin_temperatures_are_reachable(self):
        """38.5 C is the first febrile day's skin max in the ASFV series and
        39.7 C the plateau. Both must be reachable — that is the whole point of
        moving the thresholds into the skin domain.

        Corroboration is supplied (a 2 C rise AND a 2 C gap to the pennates),
        because a fever call is no longer allowed to rest on temperature alone;
        see test_absolute_temperature_alone_is_not_a_fever below.
        """
        pipe = R.ZoneFeverPipeline()
        for t, want in ((37.6, "FEVER"), (38.5, "FEVER"),
                        (39.7, "HYPERTHERMIA")):
            zone = {"peakC": t, "deltaC": 2.0, "deltaHerdC": 2.0,
                    "streakFrames": 99, "areaPx": 12}
            verdict, _ = pipe._classify(zone, True, None)
            self.assertEqual(verdict, want, f"{t} C -> {verdict}, want {want}")

    def test_absolute_temperature_alone_is_not_a_fever(self):
        """A 39.5 C wall and a 39.5 C pig are the same number in one frame, so
        an uncorroborated absolute reading must be an inspectable hot spot, not
        a fever diagnosis. This is the regression that produced 90 false fever
        frames on the static_warm_wall scenario."""
        pipe = R.ZoneFeverPipeline()
        for t in (37.6, 38.5, 39.4):
            zone = {"peakC": t, "deltaC": 0.0, "deltaHerdC": 0.0,
                    "streakFrames": 99, "areaPx": 12}
            verdict, _ = pipe._classify(zone, True, None)
            self.assertEqual(verdict, "HOTSPOT", f"{t} C -> {verdict}")
            self.assertEqual(zone["corroboration"], "absolute_only")

    def test_hot_region_not_shaped_like_an_animal_is_never_a_fever(self):
        pipe = R.ZoneFeverPipeline()
        zone = {"peakC": 41.0, "deltaC": 4.0, "deltaHerdC": 4.0,
                "streakFrames": 99, "areaPx": 28}
        verdict, _ = pipe._classify(zone, True, None, animal_like=False)
        self.assertEqual(verdict, "HOTSPOT")
        self.assertEqual(zone["reason"], "hot_surface")

    def test_flat_topped_region_is_not_counted_as_an_animal(self):
        """The census is what the herd reference is built from, so a wall that
        gets into it corrupts every herd-relative comparison. A Gaussian animal
        mound falls away in all four directions; an isothermal plate does not."""
        pipe = R.ZoneFeverPipeline()
        f = np.full((R.H, R.W), 26.0)
        f[6:10, 24:31] = 39.5                      # 4x7 sun-baked wall
        flat_peaks = pipe._animal_peaks(f)
        self.assertFalse(any(35.0 < v for _, _, v in flat_peaks),
                         f"wall counted as an animal: {flat_peaks}")

        g = np.full((R.H, R.W), 26.0)
        rr, cc = np.mgrid[0:R.H, 0:R.W]
        g += 9.0 * np.exp(-((rr - 12) ** 2 + (cc - 16) ** 2) / (2 * 2.4 ** 2))
        peaks = pipe._animal_peaks(g)
        self.assertEqual(len(peaks), 1, peaks)
        self.assertAlmostEqual(peaks[0][2], 35.0, places=0)


class TestHerdReferenceAndPixelGuarantees(unittest.TestCase):
    """The herd reference must exist on frame one, and the pixel-level
    fallback must raise an emergency when the frame's hottest point is a
    single hot pixel or a hot animal.

    Each test pins ONE decision rule. The scenes are synthetic on purpose:
    what is being pinned is the DECISION logic, not a camera calibration —
    the shape test and the thresholds remain calibration targets, not
    measured properties of this herd (see config.py).

    Scene vocabulary:
      mound  — a Gaussian animal-shaped bump (falls away in every direction)
      plate  — a flat-topped square (does NOT fall away: an isothermal plate)
    """

    def _herd(self, base_c=26.0, healthy_c=35.0, hot_c=36.8):
        """Three healthy animals plus one hot one, far enough apart that the
        mounds cannot merge into one zone or one census peak."""
        spots = [(7, 6), (7, 22), (17, 6), (17, 22)]
        mounds = [(r, c, healthy_c) for (r, c) in spots[:3]]
        mounds.append((spots[3][0], spots[3][1], hot_c))
        return _gaussian_field(base_c, mounds)

    # -- finding 1: the herd reference must exist on frame one --------------
    def test_herd_relative_layer_is_available_on_frame_one(self):
        """The cross-sectional layer is documented as available on frame one.

        The herd reference was computed only inside the `if ready:` branch, so
        on frame one there was no reference at all: a 36.8 C animal in a
        35.0 C herd fell through to WARMUP instead of FEVER.
        """
        pipe = R.ZoneFeverPipeline()
        p = pipe.update(self._herd(hot_c=36.8), 0.0, 26.0)
        self.assertFalse(p["baselineReady"], "this test must run on frame one")
        self.assertEqual(p["animalCount"], 4)
        self.assertAlmostEqual(p["herdRefC"], 35.0, places=1)
        self.assertEqual(p["status"], "FEVER", p["zones"])
        self.assertEqual(p["alerts"] & 0x01, 0x01)
        hot = [z for z in p["zones"] if z["classification"] == "FEVER"]
        self.assertEqual(len(hot), 1, p["zones"])
        # Below the absolute floor, so this can only have come from the herd.
        self.assertEqual(hot[0]["reason"], "herd_relative")
        self.assertAlmostEqual(hot[0]["deltaHerdC"], 1.8, places=1)

    def test_frame_one_38_2_animal_in_a_35_c_herd_is_a_fever(self):
        """The worked example in radiometry.py's own comment."""
        pipe = R.ZoneFeverPipeline()
        p = pipe.update(self._herd(hot_c=38.2), 0.0, 26.0)
        self.assertEqual(p["status"], "FEVER", p["zones"])
        self.assertEqual(p["alerts"], 0x01)
        self.assertAlmostEqual(p["herdRefC"], 35.0, places=1)

    # -- finding 3: the temporal pixel path needs shape evidence ------------
    def test_flat_topped_rise_is_not_a_fever_on_the_temporal_path(self):
        """A sustained 8 C rise on an 8x8 isothermal plate is a plate, not a pig.

        The pixel_temporal fallback never applied the animal-shape test, so it
        reported FEVER on a hot wall-shaped blob.
        """
        pipe = R.ZoneFeverPipeline()
        warm = np.full((R.H, R.W), 30.0)
        for i in range(12):
            pipe.update(warm, i * 1.0, 30.0)
        plate = warm.copy()
        plate[10:18, 10:18] = 38.0
        # The shape evidence itself: no falloff in any direction.
        self.assertFalse(pipe._falls_away(plate, 13, 13))
        p = None
        for i in range(8):
            p = pipe.update(plate, (12 + i) * 1.0, 30.0)
            # EVERY raised frame is checked, not only the last one: a fever on
            # an intermediate frame is still an MQTT alert, so asserting on the
            # final frame alone would miss it.
            self.assertNotIn(p["status"], ("FEVER", "HYPERTHERMIA"), p["zones"])
            self.assertEqual(p["alerts"], 0, p["zones"])
            self.assertFalse([z for z in p["zones"]
                              if z["classification"] in ("FEVER", "HYPERTHERMIA")],
                             p["zones"])
        self.assertEqual(p["status"], "HOTSPOT", p["zones"])

    # -- finding 4: a pixel at/above 39.5 C is an emergency ------------------
    def test_pixel_zone_reports_hyperthermia_above_39_5_c(self):
        """The pixel-level zone record hard-coded FEVER, so a 40 C pixel lost
        the hyperthermia classification and the 0x03 alert flag."""
        pipe = R.ZoneFeverPipeline()
        corr = np.full((R.H, R.W), 30.0)
        corr[12, 16] = 40.0
        z = pipe._pixel_zone((12, 16), corr, None, pipe.streak, "pixel_floor")
        self.assertEqual(z["classification"], "HYPERTHERMIA")
        self.assertEqual(z["confidence"], 1.0)
        corr[12, 16] = 38.5
        z = pipe._pixel_zone((12, 16), corr, None, pipe.streak, "pixel_floor")
        self.assertEqual(z["classification"], "FEVER")
        self.assertEqual(z["confidence"], 0.9)

    def test_single_hot_pixel_above_39_5_c_raises_the_hyperthermia_flag(self):
        """End-to-end through the pixel fallback: a lone 40 C pixel (below
        min_area_px, so no zone exists) must still raise 0x03."""
        pipe = R.ZoneFeverPipeline()
        f = np.full((R.H, R.W), 30.0)
        f[12, 16] = 40.0
        p = pipe.update(f, 0.0, 30.0)
        self.assertEqual(p["status"], "HYPERTHERMIA", p["zones"])
        self.assertEqual(p["alerts"], 0x03)

    def test_hot_animal_at_40_c_raises_the_hyperthermia_flag(self):
        """End-to-end through the zone path."""
        pipe = R.ZoneFeverPipeline()
        p = pipe.update(self._herd(hot_c=40.0), 0.0, 26.0)
        self.assertEqual(p["status"], "HYPERTHERMIA", p["zones"])
        self.assertEqual(p["alerts"], 0x03)

    # -- finding 5: a warm median is not a camera fault by itself -----------
    def test_warm_median_dense_pen_does_not_suppress_the_animal_alarm(self):
        """A densely stocked pen legitimately raises the ROI median to animal
        temperature. The scene_saturated fault fired on the median alone, so
        the alarm was silenced in exactly the pen where it matters most.

        Scene: a warm pen floor at 34.0 C, three healthy animals at 37.4 C and
        one at 39.2 C. The ROI median lands at 34.39 C -- above
        `animal_floor_c` (34.0), so the old median-only rule called the whole
        scene a camera fault -- while four animal-shaped census cores are
        still present. The fever must survive both on frame one and after the
        rolling baseline has warmed up under the same scene.

        The healthy animals sit at 37.4 C, deliberately just BELOW the 37.5 C
        absolute fever floor: at exactly 37.5 C they would straddle the
        threshold and the test would not show which animal the alarm came
        from. 37.4 C is still above the census floor (frame median + 3.0 C),
        so all four animals remain census cores and the scene keeps its
        premise.
        """
        spots = [(7, 6), (7, 22), (17, 6), (17, 22)]
        mounds = [(r, c, 37.4) for (r, c) in spots[:3]]
        mounds.append((spots[3][0], spots[3][1], 39.2))
        frame = _gaussian_field(34.0, mounds)

        pipe = R.ZoneFeverPipeline()
        first = pipe.update(frame, 0.0, 34.0)
        self.assertGreaterEqual(first["sceneMedianC"], 34.0)
        self.assertIsNone(first["sensorFault"])
        self.assertEqual(first["status"], "FEVER", first["zones"])
        self.assertEqual(first["alerts"] & 0x01, 0x01)
        self.assertGreaterEqual(first["animalCount"], 3)
        # Exactly ONE fever, and it is the 39.2 C animal -- the three healthy
        # animals are below the fever floor and must not be reported as fever.
        fevers = [z for z in first["zones"] if z["classification"] == "FEVER"]
        self.assertEqual(len(fevers), 1, first["zones"])
        self.assertAlmostEqual(fevers[0]["peakRow"], 17, delta=1, msg=str(fevers[0]))
        self.assertAlmostEqual(fevers[0]["peakCol"], 22, delta=1, msg=str(fevers[0]))
        self.assertAlmostEqual(fevers[0]["peakC"], 39.2, places=1, msg=str(fevers[0]))

        # ... and the same must hold once the rolling baseline has warmed up
        # under the same scene.
        p = first
        for i in range(1, 15):
            p = pipe.update(frame, i * 1.0, 34.0)
        self.assertTrue(p["baselineReady"])
        self.assertGreaterEqual(p["sceneMedianC"], 34.0)
        self.assertGreaterEqual(p["animalCount"], 3)
        self.assertIsNone(p["sensorFault"])
        self.assertEqual(p["status"], "FEVER", p["zones"])
        self.assertEqual(p["alerts"] & 0x01, 0x01)

    def test_covered_lens_is_still_a_camera_fault(self):
        """The companion case: a uniform, warm, shapeless field has no census
        peaks, so it must still be reported as a sensor fault."""
        pipe = R.ZoneFeverPipeline()
        p = pipe.update(np.full((R.H, R.W), 42.0), 0.0, 42.0)
        self.assertEqual(p["animalCount"], 0)
        self.assertEqual(p["sensorFault"], "scene_saturated")
        self.assertEqual(p["status"], "CAMERA_FAULT")
        self.assertEqual(p["alerts"], 0)

    # -- finding 2: one hot spot, one zone ----------------------------------
    def test_one_hot_spot_produces_one_zone(self):
        """The pixel_hotspot fallback added a SECOND record for a peak that
        extract_zones had already reported, with the same zoneId: zoneCount
        was inflated and hottestZoneId was ambiguous."""
        pipe = R.ZoneFeverPipeline()
        p = pipe.update(_gaussian_field(26.0, [(12, 16, 37.6)]), 0.0, 26.0)
        self.assertEqual(p["status"], "HOTSPOT", p["zones"])
        self.assertEqual(p["alerts"], 0)
        self.assertEqual(len(p["zones"]), 1, p["zones"])
        self.assertEqual(p["zoneCount"], len(p["zones"]))
        ids = [z["zoneId"] for z in p["zones"]]
        self.assertEqual(len(set(ids)), len(ids), f"duplicate zoneIds: {ids}")
        self.assertEqual(len(p["hotspotZones"]), 1)
        self.assertEqual(p["hotspotZones"][0]["reason"], "pixel_hotspot")


class TestTemporalLayerNeedsShapeEvidence(unittest.TestCase):
    """The temporal (own-history) fever branch must not fire without
    animal-shape evidence, and a hot background must not silence the alarm.

    Same discipline as the other regression classes: one decision rule per
    test, synthetic scenes.

    Rules pinned here:
      - the temporal fever branch accepted a rise with no animal-shape
        evidence, so a flat 8x8 plate that warmed up by 2 C became a
        FEVER with an alert;
      - an empty CONTRAST-FILTERED census was treated as proof of a
        scene fault, so a 38 C background with one 40 C animal was
        reported as CAMERA_FAULT with no alert instead of
        HYPERTHERMIA.
    """

    # -- the temporal layer needs shape evidence ------------------------------
    def test_flat_plate_that_warms_up_is_not_a_fever(self):
        """A flat 8x8 plate that warms by 2 C is a surface, not a pig.

        The temporal branch compared the pixel with its OWN history only. With
        no shape requirement, a 34 C plate that rose to 36 C cleared the 1.5 C
        fever delta, cleared the 5-frame sustain, and raised a fever alarm.
        """
        pipe = R.ZoneFeverPipeline()
        warm = np.full((R.H, R.W), 26.0)
        warm[10:18, 10:18] = 34.0
        for i in range(14):
            pipe.update(warm, i * 1.0, 26.0)
        self.assertTrue(pipe.baseline.ready)

        raised = warm.copy()
        raised[10:18, 10:18] = 36.0
        # The shape evidence itself: no falloff in any direction.
        self.assertFalse(pipe._falls_away(raised, 13, 13))

        p = None
        for i in range(8):
            p = pipe.update(raised, (14 + i) * 1.0, 26.0)
            # Every raised frame is checked: the plate must never alert, not
            # even on one intermediate frame.
            self.assertNotIn(p["status"], ("FEVER", "HYPERTHERMIA"), p["zones"])
            self.assertEqual(p["alerts"], 0, p["zones"])
            self.assertFalse([z for z in p["zones"]
                              if z["classification"] in ("FEVER", "HYPERTHERMIA")],
                             p["zones"])

    def test_animal_shaped_rise_still_becomes_a_fever(self):
        """The companion case: the shape requirement must not silence a real
        animal that warms up by 1.5 C or more against its own baseline."""
        pipe = R.ZoneFeverPipeline()
        base = _gaussian_field(26.0, [(12, 16, 34.0)])
        for i in range(14):
            pipe.update(base, i * 1.0, 26.0)
        hot = _gaussian_field(26.0, [(12, 16, 36.5)])
        self.assertTrue(pipe._falls_away(hot, 12, 16))

        p = None
        alerted = False
        for i in range(8):
            p = pipe.update(hot, (14 + i) * 1.0, 26.0)
            if p["alerts"] & 0x01:
                alerted = True
        # Eventual detection: the alarm has to appear SOMEWHERE in the raised
        # sequence, not only on the last frame.
        self.assertTrue(alerted, p["zones"])
        self.assertEqual(p["status"], "FEVER", p["zones"])
        self.assertEqual(p["alerts"] & 0x01, 0x01, p["zones"])

    # -- an empty census is not proof of a fault ------------------------------
    def test_animal_shaped_peak_survives_a_hot_background(self):
        """A 38 C background with one 40 C animal is an animal, not a fault.

        The scene-fault rule used the STRICT census (peaks at least
        animal_offset_c = 3.0 C above the frame median). This animal stands
        only 2 C above the median, so the strict census was empty and the
        scene was declared saturated: CAMERA_FAULT, zero zones, zero alerts.
        """
        pipe = R.ZoneFeverPipeline()
        f = _gaussian_field(38.0, [(12, 16, 40.0)])
        # The precondition that used to trigger the bug: the strict census is
        # empty even though an animal-shaped core is plainly there.
        self.assertEqual(len(pipe._animal_peaks(f)), 0)
        self.assertTrue(pipe._falls_away(f, 12, 16))

        p = pipe.update(f, 0.0, 38.0)
        self.assertIsNone(p["sensorFault"], p)
        self.assertEqual(p["status"], "HYPERTHERMIA", p["zones"])
        self.assertEqual(p["alerts"], 0x03, p["zones"])

    def test_uniform_hot_field_is_still_a_camera_fault(self):
        """The relaxed shape census must not weaken fault detection: a blind
        or covered field has no shape that falls away in any direction, so it
        still has to be reported as a sensor fault."""
        pipe = R.ZoneFeverPipeline()
        covered = np.full((R.H, R.W), 42.0)
        self.assertEqual(len(pipe._animal_peaks(covered,
                                                contrast_c=pipe.cfg.delta_suspect_c)),
                         0)
        p = pipe.update(covered, 0.0, 42.0)
        self.assertEqual(p["sensorFault"], "scene_saturated", p)
        self.assertEqual(p["status"], "CAMERA_FAULT", p)
        self.assertEqual(p["alerts"], 0)


class TestShapeEvidenceEverywhere(unittest.TestCase):
    """Animal-shape evidence — not census membership — must gate every layer
    that can raise an alarm.

    Rules pinned here:
      - the hot-surface rejection used `not animal_like` (census core only)
        while the temporal layer already accepted `shape_evidence` (census
        core OR local falloff). A 38 C animal-shaped mound on a 35.5 C
        background stands below the strict census threshold (frame median +
        3.0 C), so it was rejected as a hot surface and a sustained 2.5 C rise
        produced no alert;
      - the herd-relative layer did not require animal-shape evidence, so a
        flat 8x8 inanimate surface 1.8 C above the herd reference returned
        FEVER and raised an alert;
      - every frame of a scene is checked, not only the last one: a fever on
        an intermediate frame is still an MQTT alert.

    The scenes are synthetic. They document code behaviour, not a field
    measurement.
    """

    # -- shape evidence, not census membership --------------------------------
    def test_shaped_hot_animal_below_the_census_threshold_reaches_fever(self):
        """A 38 C animal-shaped mound on a 35.5 C background is a pig.

        The strict census needs a local maximum 3.0 C above the frame median,
        so this animal (38.0 C against a 35.5 C median) is NOT a census core
        and `animal_like` was False. The hot-surface rejection used that flag
        alone, so the zone was reported as a 0.4 hot surface even though its
        own 2.5 C sustained rise cleared the temporal layer.
        """
        pipe = R.ZoneFeverPipeline()
        bg = np.full((R.H, R.W), 35.5)
        for i in range(14):
            pipe.update(bg, i * 1.0, 35.5)
        self.assertTrue(pipe.baseline.ready)

        scene = _gaussian_field(35.5, [(12, 16, 38.0)])
        # The two preconditions that used to trigger the bug.
        self.assertEqual(len(pipe._animal_peaks(scene)), 0)
        self.assertTrue(pipe._falls_away(scene, 12, 16))

        p = None
        alerted = False
        for i in range(8):
            p = pipe.update(scene, (14 + i) * 1.0, 35.5)
            if p["alerts"] & 0x01:
                alerted = True
        self.assertTrue(alerted, p["zones"])
        self.assertEqual(p["status"], "FEVER", p["zones"])
        self.assertEqual(p["alerts"] & 0x01, 0x01, p["zones"])
        # It must not be dismissed as a hot surface: the shape test passes.
        self.assertFalse([z for z in p["zones"]
                          if z.get("reason") == "hot_surface"], p["zones"])

    # -- the herd layer needs shape evidence -----------------------------------
    def test_flat_plate_above_the_herd_median_is_not_a_fever(self):
        """An 8x8 isothermal surface 1.8 C above the herd is a surface.

        The surface fails the animal-shape test, so the census excluded it,
        but it still sits above the herd reference: the herd-relative layer
        used that gap alone and returned FEVER with an alert.
        """
        pipe = R.ZoneFeverPipeline()
        scene = _gaussian_field(26.0, [(7, 6, 34.0), (7, 22, 34.0), (17, 6, 34.0)])
        scene[5:13, 12:20] = 35.8                  # the inanimate plate
        # The preconditions: three animal-shaped census cores, no falloff on
        # the plate.
        self.assertEqual(len(pipe._animal_peaks(scene)), 3)
        self.assertFalse(pipe._falls_away(scene, 8, 15))

        p = None
        for i in range(14):
            p = pipe.update(scene, i * 1.0, 26.0)
            # No frame of this scene may raise a fever for the plate.
            self.assertNotIn(p["status"], ("FEVER", "HYPERTHERMIA"), p["zones"])
            self.assertEqual(p["alerts"], 0, p["zones"])
        self.assertTrue(pipe.baseline.ready)
        self.assertAlmostEqual(p["herdRefC"], 34.0, places=1)
        self.assertFalse([z for z in p["zones"]
                          if z["classification"] in ("FEVER", "HYPERTHERMIA")],
                         p["zones"])
        # It is still reported as a suspect hot region (1.8 C over the herd),
        # just never as a fever.
        plate_zones = [z for z in p["zones"]
                       if 5 <= z["peakRow"] <= 12 and 12 <= z["peakCol"] <= 19]
        self.assertTrue(plate_zones, p["zones"])
        self.assertEqual(plate_zones[0]["classification"], "SUSPECT",
                         plate_zones[0])
        self.assertEqual(plate_zones[0]["reason"], "suspect_herd",
                         plate_zones[0])

    # -- every frame is checked ------------------------------------------------
    def test_no_raised_frame_of_a_flat_plate_ever_alerts(self):
        """A plate that warms by 2 C must not alert on ANY frame.

        The earlier version of this test asserted on the final frame only, so
        a fever on an intermediate frame would have passed unnoticed.
        """
        pipe = R.ZoneFeverPipeline()
        warm = np.full((R.H, R.W), 26.0)
        warm[10:18, 10:18] = 34.0
        for i in range(14):
            pipe.update(warm, i * 1.0, 26.0)
        raised = warm.copy()
        raised[10:18, 10:18] = 36.0
        for i in range(10):
            p = pipe.update(raised, (14 + i) * 1.0, 26.0)
            self.assertNotIn(p["status"], ("FEVER", "HYPERTHERMIA"), p["zones"])
            self.assertEqual(p["alerts"], 0, p["zones"])


class TestSceneCensusAndPixelPeakScan(unittest.TestCase):
    """The scene-saturation census and the pixel fallback must look at SHAPE,
    not only at the single hottest pixel.

    Two failures are pinned here:

      - the saturation census was gated by a 1.0 C contrast floor on the RAW
        field, so an animal-shaped peak that stands less than 1.0 C above the
        frame median was invisible to it. A 40.2 C animal on a 39.4 C floor
        was then reported as CAMERA_FAULT with the hyperthermia alarm
        suppressed;
      - the pixel fallback tested only the ROI argmax. When that pixel sits on
        a flat isothermal surface (a wall, a heat-lamp footprint) the shape
        test failed there and the pipeline reported no alert at all, even when
        an animal-shaped peak beside the surface was over the hyperthermia
        threshold.

    The scenes are synthetic. They document code behaviour, not a field
    measurement.
    """

    @staticmethod
    def _plateau_scene():
        """25 C floor, an 8x8 isothermal plateau at 41 C, a 28 C bridge and a
        separate 3x3 animal-shaped mound at 40.2 C (centre 11, 21)."""
        f = np.full((R.H, R.W), 25.0)
        f[10:18, 6:14] = 41.0                  # the plateau (a wall / heat lamp)
        f[11, 14:20] = 28.0                    # the bridge that connects them
        f[10:13, 20:23] = 40.2                 # the mound, centre (11, 21)
        return f

    # -- the saturation census must see a warm-floored animal ----------------
    def test_animal_on_a_warm_floor_is_not_a_camera_fault(self):
        """A 40.2 C animal-shaped peak on a 39.4 C floor is an animal.

        The census that decides "scene_saturated" required a local maximum
        1.0 C above the frame median on the RAW field. This peak stands only
        0.8 C above the median, so the census was empty, the scene was
        declared saturated and the hyperthermia alarm was suppressed with
        CAMERA_FAULT and zero alerts.
        """
        scene = np.full((R.H, R.W), 39.4)
        scene[11:14, 15:18] = 40.2            # 3x3 mound, centre (12, 16)

        pipe = R.ZoneFeverPipeline()
        # The precondition that used to trigger the bug: the relaxed census
        # on the RAW field sees nothing at this contrast.
        self.assertEqual(len(pipe._animal_peaks(
            scene, contrast_c=pipe.cfg.delta_suspect_c)), 0)
        # The shape evidence itself is plainly there.
        self.assertTrue(pipe._falls_away(scene, 12, 16))

        p = pipe.update(scene, 0.0, 39.4)
        self.assertIsNone(p["sensorFault"], p)
        self.assertEqual(p["status"], "HYPERTHERMIA", p["zones"])
        self.assertEqual(p["alerts"], 0x03, p["zones"])
        alerting = [z for z in p["zones"]
                    if z["classification"] in ("FEVER", "HYPERTHERMIA")]
        self.assertEqual(len(alerting), 1, p["zones"])
        self.assertAlmostEqual(alerting[0]["peakRow"], 12, delta=1,
                               msg=str(alerting[0]))
        self.assertAlmostEqual(alerting[0]["peakCol"], 16, delta=1,
                               msg=str(alerting[0]))
        self.assertAlmostEqual(alerting[0]["peakC"], 40.2, places=1,
                               msg=str(alerting[0]))

    # -- the pixel fallback must scan shaped peaks ---------------------------
    def test_animal_beside_a_hotter_plateau_still_raises_hyperthermia(self):
        """A 40.2 C animal-shaped peak must alert even when a hotter 41 C
        plateau is the frame's argmax.

        The pixel fallback read the ROI argmax only. That pixel was on the
        plateau, the shape test failed there, and the pipeline reported a
        single HOTSPOT zone with no alert -- while the hyperthermic animal
        beside it was never examined.
        """
        scene = self._plateau_scene()
        pipe = R.ZoneFeverPipeline()
        # The preconditions: the plateau is the hottest pixel and has no
        # shape; the mound has shape and is over the hyperthermia threshold.
        self.assertFalse(pipe._falls_away(scene, 10, 6))
        self.assertTrue(pipe._falls_away(scene, 11, 21))
        self.assertGreater(scene[10, 6], scene[11, 21])

        p = pipe.update(scene, 0.0, 25.0)
        self.assertIsNone(p["sensorFault"], p)
        self.assertEqual(p["status"], "HYPERTHERMIA", p["zones"])
        self.assertEqual(p["alerts"], 0x03, p["zones"])
        alerting = [z for z in p["zones"]
                    if z["classification"] in ("FEVER", "HYPERTHERMIA")]
        self.assertEqual(len(alerting), 1, p["zones"])
        self.assertAlmostEqual(alerting[0]["peakRow"], 11, delta=1,
                               msg=str(alerting[0]))
        self.assertAlmostEqual(alerting[0]["peakCol"], 21, delta=1,
                               msg=str(alerting[0]))
        self.assertAlmostEqual(alerting[0]["peakC"], 40.2, places=1,
                               msg=str(alerting[0]))
        # The plateau itself must stay a hot surface, never a fever.
        self.assertFalse([z for z in p["zones"]
                          if z["classification"] in ("FEVER", "HYPERTHERMIA")
                          and abs(z["peakCol"] - 6) <= 2], p["zones"])

    # -- control: the plateau alone must stay non-alerting -------------------
    def test_the_plateau_alone_stays_a_non_alerting_hotspot(self):
        """The companion case: scanning more peaks must not turn every warm
        surface into an animal.

        The plateau has no shape that falls away in any direction, so it must
        still be reported as a hot spot with no alarm.
        """
        plate = np.full((R.H, R.W), 25.0)
        plate[10:18, 6:14] = 41.0
        pipe = R.ZoneFeverPipeline()
        self.assertFalse(pipe._falls_away(plate, 13, 9))

        p = pipe.update(plate, 0.0, 25.0)
        self.assertEqual(p["status"], "HOTSPOT", p["zones"])
        self.assertEqual(p["alerts"], 0, p["zones"])
        self.assertFalse([z for z in p["zones"]
                          if z["classification"] in ("FEVER", "HYPERTHERMIA")],
                         p["zones"])

    # -- control: a covered lens must still be a camera fault ----------------
    def test_a_covered_lens_is_still_a_camera_fault(self):
        """Relaxing the census must not disarm the camera-fault rule.

        A uniform, warm field has no shape that falls away in any direction,
        so it must still be reported as a sensor fault with no alert.
        """
        pipe = R.ZoneFeverPipeline()
        p = pipe.update(np.full((R.H, R.W), 42.0), 0.0, 42.0)
        self.assertEqual(p["animalCount"], 0)
        self.assertEqual(p["sensorFault"], "scene_saturated", p)
        self.assertEqual(p["status"], "CAMERA_FAULT", p)
        self.assertEqual(p["alerts"], 0)


class TestPixelPathShapeEvidence(unittest.TestCase):
    """The pixel fallback's shape test has to answer two questions at once,
    and it was answering only one of them.

    Question 1 — "is this hot thing an animal?": the radius-2 fall-off test
    rejects a BROAD core whose neighbours two pixels out are still only
    0.4 C cooler. A 40 C animal on a 38 C background peaked at 40 C with a
    radius-2 drop of 0.3985 C, so the pixel fallback found no peak at all,
    the zone extractor dropped the oversize component, the census accepted
    the core (so no camera fault either) and the frame was reported NORMAL
    with zero alerts.

    Question 2 — "is this hot thing MORE THAN ONE PIXEL?": the same test
    accepts an ISOLATED pixel, because a lone hot pixel falls away steeply
    in every direction. Once the pixel had a sustained rise against its own
    baseline it was corroborated and raised a fever alarm from a single
    pixel of a 768-pixel frame.

    The two questions are separated here:
      - shape = the fall-off test at radius 2 OR at radius 3 (broad core);
      - spatial support = a hot neighbour next to the peak.

    The EMERGENCY carve-out is deliberate and pinned: a lone pixel at or
    above the hyperthermia threshold still raises the flag, because
    TestHerdReferenceAndPixelGuarantees pins that guarantee end to end.
    Below the emergency threshold a lone pixel is a sensor artefact, not an
    animal, and stays an inspectable hot spot with no alarm.

    The scenes are synthetic. They document code behaviour, not a field
    measurement.
    """

    @staticmethod
    def _broad_core_scene(base_c=38.0, peak_c=40.0, centre=(12, 16)):
        """A broad Gaussian core: base_c + (peak_c - base_c)*exp(-d^2/18).

        The exponent is -d^2/18, so the core is ~3 px wide -- wider than the
        radius-2 fall-off test expects of an animal, but a flat plateau has
        no fall-off at ANY radius.
        """
        f = np.full((R.H, R.W), float(base_c))
        rr, cc = np.indices((R.H, R.W))
        d2 = (rr - centre[0]) ** 2 + (cc - centre[1]) ** 2
        return f + (float(peak_c) - float(base_c)) * np.exp(-d2 / 18.0)

    # -- a broad core must still alert ---------------------------------------
    def test_a_broad_core_on_a_warm_background_still_alerts(self):
        """A 40 C animal core on a 38 C background must raise the alarm.

        The radius-2 fall-off test measures 0.3985 C of drop two pixels out,
        just under the 0.4 C the test demands, so the peak was rejected. The
        radius-3 test measures 0.7869 C and accepts it, and the scene census
        already recognised the same core -- so the frame was reported NORMAL
        with zero alerts while the census knew an animal was there.
        """
        scene = self._broad_core_scene()
        pipe = R.ZoneFeverPipeline()

        # The preconditions that made this scene invisible to the fallback.
        self.assertAlmostEqual(float(scene[12, 16]), 40.0, places=4)
        self.assertFalse(pipe._falls_away(scene, 12, 16),
                         "the radius-2 test is what rejected this core")
        self.assertTrue(pipe._scene_census_peaks(scene),
                        "the census already recognises this core")

        p = None
        for i in range(20):
            p = pipe.update(scene, i * 1.0, 38.0)
        self.assertTrue(p["baselineReady"], p)
        self.assertIsNone(p["sensorFault"], p)
        self.assertEqual(p["status"], "HYPERTHERMIA", p["zones"])
        self.assertEqual(p["alerts"], 0x03, p["zones"])
        alerting = [z for z in p["zones"]
                    if z["classification"] in ("FEVER", "HYPERTHERMIA")]
        self.assertEqual(len(alerting), 1, p["zones"])
        self.assertAlmostEqual(alerting[0]["peakRow"], 12, delta=1,
                               msg=str(alerting[0]))
        self.assertAlmostEqual(alerting[0]["peakCol"], 16, delta=1,
                               msg=str(alerting[0]))
        self.assertAlmostEqual(alerting[0]["peakC"], 40.0, places=1,
                               msg=str(alerting[0]))

    # -- a lone sub-emergency pixel must NOT alert ---------------------------
    def test_a_lone_sub_emergency_pixel_does_not_raise_an_alarm(self):
        """One 38.5 C pixel on a 30 C background is a sensor artefact.

        The pixel had a sustained 8.5 C rise against its own baseline, which
        is the corroboration the absolute branch asks for, so it was
        promoted to pixel_floor and raised a FEVER with alert 0x01 from a
        single pixel of a 768-pixel frame. A 32x24 frame sees a whole pen:
        one pig covers many pixels, so one hot pixel is not an animal.

        Below the emergency threshold a lone pixel stays an inspectable hot
        spot (HOTSPOT, no alert).
        """
        pipe = R.ZoneFeverPipeline()
        warm = np.full((R.H, R.W), 30.0)
        for i in range(12):
            pipe.update(warm, i * 1.0, 30.0)

        f = warm.copy()
        f[12, 16] = 38.5
        p = None
        for i in range(8):
            p = pipe.update(f, (12 + i) * 1.0, 30.0)
            # EVERY raised frame is checked: a fever on an intermediate frame
            # is still an MQTT alert.
            self.assertNotIn(p["status"], ("FEVER", "HYPERTHERMIA"), p["zones"])
            self.assertEqual(p["alerts"], 0, p["zones"])
        self.assertGreaterEqual(int(pipe.streak[12, 16]),
                                pipe.cfg.sustain_frames,
                                "the pixel must really have been sustained")
        self.assertEqual(p["status"], "HOTSPOT", p["zones"])

    # -- the emergency carve-out stays ---------------------------------------
    def test_a_lone_pixel_at_the_hyperthermia_threshold_still_raises_the_flag(self):
        """The deliberate exception: at/above 39.5 C a lone pixel still alarms.

        This is the guarantee pinned end to end by
        TestHerdReferenceAndPixelGuarantees. It is kept on purpose: a
        hyperthermic reading that the zone extractor threw away (the
        component was below min_area_px) must not be lost silently. The
        cost is that a defective sensor pixel at 39.5 C or above raises the
        flag -- that trade-off is documented, not accidental.
        """
        pipe = R.ZoneFeverPipeline()
        f = np.full((R.H, R.W), 30.0)
        f[12, 16] = 40.0
        p = pipe.update(f, 0.0, 30.0)
        self.assertEqual(p["status"], "HYPERTHERMIA", p["zones"])
        self.assertEqual(p["alerts"], 0x03, p["zones"])


class TestRoundSixReviewFixes(unittest.TestCase):
    """Three review findings from the 2026-12-03 round, each pinned by a
    synthetic scene.

    1. A small emergency core was declared a camera fault. The scene census
       runs on a 3x3 MEDIAN-SMOOTHED field, so a 2x2 block at 42 C is erased
       by the smoothing; the saturation rule then fired and the alarm was
       suppressed. The fix must keep the small core AND still call a covered
       lens a camera fault.
    2. A FEVER zone masked an isolated emergency pixel elsewhere in the
       frame: the pixel scan was skipped whenever any zone had alerted.
    3. A broad core accepted by the radius-3 test was discarded by the
       hotspot fallback, which repeated only the raw radius-2 test.

    Synthetic scenes: they document code behaviour, not a field measurement.
    """

    def test_a_small_emergency_core_is_not_a_camera_fault(self):
        """A 2x2 block at 42 C on a 34 C background.

        Below min_area_px, so the zone extractor drops it, and too small for
        the median-smoothed census to see. Before the fix the frame was
        reported CAMERA_FAULT with zero flags.
        """
        pipe = R.ZoneFeverPipeline()
        f = np.full((R.H, R.W), 34.0)
        f[12, 12] = f[12, 13] = f[13, 12] = f[13, 13] = 42.0
        p = pipe.update(f, 0.0, 34.0)
        self.assertIsNone(p["sensorFault"], p)
        self.assertEqual(p["status"], "HYPERTHERMIA", p["zones"])
        self.assertEqual(p["alerts"], 0x03, p["zones"])

    def test_a_noisy_covered_lens_is_still_a_camera_fault(self):
        """The companion control for the small-core exemption.

        A covered lens makes the WHOLE frame hot, so the hot area is large
        even though a noise spike can pass the raw fall-off test. The
        exemption must key on the hot AREA, not on the candidate alone:
        otherwise a covered lens becomes a false HYPERTHERMIA.
        """
        rng = np.random.default_rng(20261203)
        pipe = R.ZoneFeverPipeline()
        faults = 0
        hyper = 0
        for i in range(30):
            frame = 42.0 + rng.normal(0.0, 0.30, (R.H, R.W))
            p = pipe.update(frame, i * 1.0, 42.0)
            if p["status"] == "CAMERA_FAULT":
                faults += 1
            if p["status"] == "HYPERTHERMIA":
                hyper += 1
        # Measured before the fix: the fault fires on 287 of 300 noisy
        # covered-lens frames. The remainder are the pre-existing zone-path
        # false alarms documented in the round-5 notes, not a new regression.
        self.assertGreaterEqual(faults, 25, "covered lens lost its camera fault")
        self.assertLessEqual(hyper, 2, "covered lens produced false alarms")

    def test_an_emergency_pixel_is_not_masked_by_a_fever_zone(self):
        """A febrile animal beside an isolated 42 C pixel.

        The animal raises FEVER through the zone path. The 42 C pixel fails
        min_area_px, so it only exists on the pixel path -- and the pixel
        path was skipped because a zone had already alerted. The frame
        reported FEVER with alerts=0x01 and the emergency was lost.
        """
        pipe = R.ZoneFeverPipeline()
        bg = np.full((R.H, R.W), 30.0)
        for i in range(14):
            pipe.update(bg, i * 1.0, 30.0)

        hot = _gaussian_field(30.0, [(12, 10, 38.6)], sigma=1.5)
        hot[12, 28] = 42.0

        fever_frames = 0
        for i in range(14, 34):
            p = pipe.update(hot, i * 1.0, 30.0)
            if any(z["classification"] == "FEVER" for z in p["zones"]):
                fever_frames += 1
                self.assertEqual(
                    p["status"], "HYPERTHERMIA",
                    f"frame {i}: the 42 C pixel was masked by the FEVER zone: "
                    f"{p['zones']}")
                self.assertEqual(p["alerts"], 0x03, p["zones"])
        self.assertGreater(fever_frames, 0,
                           "scenario produced no FEVER zone; it is not faithful")

    def test_a_broad_uncorroborated_core_is_reported_as_a_hotspot(self):
        """A 5x5 patch at 38.8 C with a 39 C centre on a 37.6 C background.

        The radius-3 broad-core test accepts the centre, but the hotspot
        fallback repeated only the raw radius-2 test, which rejects it: the
        radius-2 neighbours are still on the patch, 0.2 C cooler. The frame
        was reported NORMAL with no zones at all.

        The warm-up feeds the SAME hot frame, so the rolling baseline already
        contains the patch and the deviation is zero: the zone path has
        nothing to report (the 640-pixel component is over-size and dropped)
        and the PIXEL fallback is the only path that can produce a verdict.
        With a clean-background warm-up the zone path reports the patch
        itself, the fallback is never exercised, and the test would pass
        without testing the rule it claims to pin.
        """
        pipe = R.ZoneFeverPipeline()
        bg = np.full((R.H, R.W), 37.6)
        hot = bg.copy()
        hot[10:15, 10:15] = 38.8
        hot[12, 12] = 39.0
        for i in range(14):
            pipe.update(hot, i * 1.0, 37.6)

        p = pipe.update(hot, 14.0, 37.6)
        self.assertEqual(p["status"], "HOTSPOT", p["zones"])
        self.assertEqual(p["alerts"], 0, p["zones"])
        self.assertEqual(len(p["zones"]), 1, p["zones"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
