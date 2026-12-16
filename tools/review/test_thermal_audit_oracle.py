#!/usr/bin/env python3
"""
Tests for the independent thermal-audit oracle.

Run from the repository root:

    python3 -m unittest tools.review.test_thermal_audit_oracle -v

The live-comparison tests skip cleanly if the live thermal-pi module is not
present; everything else is pure NumPy + stdlib.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import thermal_audit_oracle as O  # noqa: E402


class TestBandModel(unittest.TestCase):
    def test_eps_one_is_identity(self):
        for t in (25.0, 30.0, 38.5, 41.0, 45.0):
            self.assertAlmostEqual(O.band_forward(t, 1.0, 30.0), t, places=9)
            self.assertAlmostEqual(O.broadband_forward(t, 1.0, 30.0), t, places=9)

    def test_band_round_trip(self):
        for eps in (1.0, 0.98, 0.95, 0.90):
            for t_refl in (0.0, 10.0, 30.0, 50.0):
                for t_obj in (30.0, 36.0, 38.5, 41.0, 45.0):
                    meas = O.band_forward(t_obj, eps, t_refl)
                    back = O.band_inverse(meas, eps, t_refl)
                    self.assertAlmostEqual(back, t_obj, places=6,
                                           msg=f"eps={eps} refl={t_refl} obj={t_obj}")

    def test_broadband_round_trip(self):
        for eps in (1.0, 0.98, 0.95, 0.90):
            for t_refl in (0.0, 10.0, 30.0, 50.0):
                for t_obj in (30.0, 36.0, 38.5, 41.0, 45.0):
                    meas = O.broadband_forward(t_obj, eps, t_refl)
                    back = O.broadband_inverse(meas, eps, t_refl)
                    self.assertAlmostEqual(back, t_obj, places=9,
                                           msg=f"eps={eps} refl={t_refl} obj={t_obj}")

    def test_band_shape_residual_is_small_at_pig_temperatures(self):
        rows = O.emissivity_grid(t_obj_c=38.5, eps=0.978,
                                 t_refl_values=(0.0, 10.0, 30.0, 50.0))
        for r in rows:
            self.assertLess(abs(r["forward_band_minus_bb"]), 0.02,
                            f"T_refl={r['t_refl_c']}C: band and T^4 disagree too much")
            self.assertLess(abs(r["band_roundtrip_delta"]), 0.02,
                            f"T_refl={r['t_refl_c']}C: band inverse misses target")
            if r["t_refl_c"] >= 0.0:
                # At realistic barn temperatures the band model, fed the
                # broadband sensor reading, stays within 0.02 C of the target.
                self.assertLess(abs(r["band_of_bb_delta"]), 0.02,
                                f"T_refl={r['t_refl_c']}C: band/T^4 mismatch too large")

    def test_kelvin_shortcut_is_the_zero_reflector_limit(self):
        rows = {r["t_refl_c"]: r for r in
                O.emissivity_grid(t_obj_c=38.5, eps=0.978,
                                  t_refl_values=(-273.15, 0.0, 30.0))}
        zero_k = rows[-273.15]
        zero_c = rows[0.0]
        warm = rows[30.0]
        # At 0 K the audit's 1.74 C is the correct full-equation correction...
        self.assertAlmostEqual(zero_k["full_fixed_delta"], zero_k["kelvin_fixed_delta"], places=3)
        self.assertGreater(zero_k["kelvin_fixed_delta"], 1.7)
        # At a 0 C surround the full correction is 0.72 C, not 1.74 C...
        self.assertLess(zero_c["full_fixed_delta"], 1.0)
        self.assertGreater(zero_c["full_fixed_delta"], 0.6)
        # ...and at a 30 C barn wall it collapses to ~0.18 C while the Kelvin
        # shortcut still says 1.74 C.
        self.assertLess(warm["full_fixed_delta"], 0.5)
        self.assertGreater(warm["kelvin_fixed_delta"], 1.7)
        self.assertGreater(warm["kelvin_fixed_delta"] - warm["full_fixed_delta"], 1.5)


class TestLiveRadiometryDifferential(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live, cls.err = O.load_live_radiometry()

    def test_live_module_is_available(self):
        self.assertIsNotNone(self.live, self.err or "live radiometry.py not importable")

    def test_live_full_inverse_matches_oracle(self):
        if self.live is None:
            self.skipTest(self.err)
        meas = O.broadband_forward(38.5, 0.978, 30.0)
        got = float(self.live.true_temperature(meas, 0.978, 30.0, "full"))
        want = O.broadband_inverse(meas, 0.978, 30.0)
        self.assertAlmostEqual(got, want, places=9)

    def test_live_diagnostic_matches_the_audit_three_modes(self):
        if self.live is None:
            self.skipTest(self.err)
        d = self.live.emissivity_diagnostic(38.5, 0.978, 30.0)
        self.assertAlmostEqual(d["full_delta_c"], 0.1834, places=3)
        self.assertAlmostEqual(d["kelvin_div_delta_c"], 1.738, places=3)
        self.assertAlmostEqual(d["celsius_div_delta_c"], 0.2147, places=3)
        self.assertLess(abs(d["full_delta_c"]), 0.5)
        self.assertGreater(d["kelvin_div_delta_c"], 1.7)

    def test_band_limited_reading_recovers_target(self):
        if self.live is None:
            self.skipTest(self.err)
        meas = O.broadband_forward(38.5, 0.978, 30.0)
        band_back = O.band_inverse(meas, 0.978, 30.0)
        self.assertLess(abs(band_back - 38.5), 0.01)

    def test_double_correction_is_catastrophic_and_guarded(self):
        if self.live is None:
            self.skipTest(self.err)
        err = self.live.double_correction_error_c(38.5, 0.95, 30.0)
        self.assertGreater(err, 2.0)
        self.assertLess(err, 6.0)
        with self.assertRaises(ValueError) as ctx:
            self.live.ZoneFeverPipeline(self.live.PipelineConfig(eps_here=0.95))
        self.assertIn("double", str(ctx.exception).lower())


class TestGeometry(unittest.TestCase):
    def test_d110_and_d55_on_axis_pixels_at_two_metres(self):
        w, h = O.pixel_footprint_m(2.0, 110.0, 75.0)
        self.assertAlmostEqual(w * 100.0, 17.85, places=2)
        self.assertAlmostEqual(h * 100.0, 12.79, places=2)
        w55, h55 = O.pixel_footprint_m(2.0, 55.0, 35.0)
        self.assertAlmostEqual(w55 * 100.0, 6.51, places=2)
        self.assertAlmostEqual(h55 * 100.0, 5.25, places=2)

    def test_footprint_matches_audit(self):
        rows = {r["distance_m"]: r for r in O.geometry_table((2.0,))}
        r = rows[2.0]
        self.assertAlmostEqual(r["d110_footprint_w_m"], 5.71, places=2)
        self.assertAlmostEqual(r["d110_footprint_h_m"], 3.07, places=2)
        self.assertAlmostEqual(r["d55_footprint_w_m"], 2.08, places=2)
        self.assertAlmostEqual(r["d55_footprint_h_m"], 1.26, places=2)

    def test_canon_average_angle_understates_on_axis_pixel(self):
        c = O.canon_average_angle_px_cm(2.0)
        self.assertGreater(c["exact_px_w_cm"], c["approx_px_w_cm"])
        self.assertGreater(c["width_understatement_pct"], 30.0)
        self.assertLess(c["approx_px_w_cm"], 13.0)
        self.assertGreater(c["exact_px_w_cm"], 17.0)


class TestPower(unittest.TestCase):
    def test_battery_reconciliation(self):
        rows = {r["avg_ma"]: r for r in O.power_table()}
        self.assertAlmostEqual(rows[9.4]["runtime_h"], 170.21, places=1)
        self.assertAlmostEqual(rows[30.0]["runtime_h"], 53.33, places=1)

    def test_duty_cycle_current(self):
        self.assertAlmostEqual(O.duty_cycle_current_ma(260, 1.0, 10.0, 310.0),
                               9.355, places=3)
        self.assertAlmostEqual(O.duty_cycle_current_ma(240, 1.0, 10.0, 310.0),
                               8.710, places=3)
        # 9.4 mA is consistent with ~260 mA active plus a ~1 mA sleep floor
        # at the 10 s / 310 s duty cycle.
        self.assertAlmostEqual(O.duty_cycle_current_ma(260, 1.0, 10.0, 310.0), 9.355, places=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
