#!/usr/bin/env python3
"""
Independent first-principles oracle for the PigPulse MLX90640 thermal review.

This is a review artifact, not production firmware. It exists to answer one
question the 2026-11-02 source audit could not answer on its own: how large is
the emissivity correction when the reflected-temperature term is included, and
how does the live broadband T^4 radiometry compare with a band-limited
8-14 um Planck model?

Implemented from first principles with NumPy + stdlib only. No SciPy, no
OpenCV, no pandas.

Physics
-------
The MLX90640 is a 32 x 24 thermopile array with an 8-14 um bandpass. For a
gray target of emissivity eps and a reflected surround at T_refl, the
band radiance the sensor sees is

    M_band(T_meas) = eps * M_band(T_obj) + (1 - eps) * M_band(T_refl)

where M_band(T) = integral of Planck's spectral radiance over 8-14 um.
The sensor reports the blackbody-equivalent temperature T_meas that would
produce the same band radiance with eps = 1. Inverting gives T_obj.

The live project uses the broadband approximation

    T_meas^4 = eps * T_obj^4 + (1 - eps) * T_refl^4

which is the T^4 limit of the same equation. The oracle computes both and
reports the residual. The difference is small at pig-body temperatures and
large barn ambient temperatures; the reflected-temperature term, not the
band shape, dominates the correction at realistic settings.

Usage
-----
    python3 tools/review/thermal_audit_oracle.py
    python3 tools/review/thermal_audit_oracle.py --json /tmp/oracle.json
    python3 tools/review/thermal_audit_oracle.py --no-live
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Iterable

import numpy as np

# --- Physical constants (SI) ------------------------------------------------
H_PLANCK = 6.62607015e-34
C_LIGHT = 2.99792458e8
K_BOLTZMANN = 1.380649e-23
T_ZERO_K = 273.15

# --- MLX90640 optical model -------------------------------------------------
BAND_MIN_M = 8.0e-6
BAND_MAX_M = 14.0e-6
LAMBDAS = np.linspace(BAND_MIN_M, BAND_MAX_M, 4001)

W_PX, H_PX = 32, 24
D110_HFOV, D110_VFOV = 110.0, 75.0
D55_HFOV, D55_VFOV = 55.0, 35.0

# --- Operating points used in the review -------------------------------------
T_OBJ_C = 38.5
EPS_EAR_BASE = 0.978


def _trapezoid(y: np.ndarray, x: np.ndarray) -> float:
    """NumPy 2.x renamed trapz to trapezoid; keep a fallback."""
    trapz = getattr(np, "trapezoid", None)
    if trapz is None:
        trapz = getattr(np, "trapz", None)
    if trapz is None:
        raise RuntimeError("NumPy has neither trapezoid nor trapz")
    return float(trapz(y, x))


def planck_band_radiance(t_k: float) -> float:
    """Band-integrated Planck radiance (W m^-2 sr^-1) over 8-14 um."""
    if t_k <= 0.0:
        return 0.0
    x = H_PLANCK * C_LIGHT / (LAMBDAS * K_BOLTZMANN * t_k)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        b = (2.0 * H_PLANCK * C_LIGHT**2 / LAMBDAS**5) / np.expm1(x)
    return _trapezoid(b, LAMBDAS)


def _bisect_temperature(target_radiance: float, lo_k: float = 150.0,
                        hi_k: float = 600.0, iterations: int = 100) -> float:
    """Invert M_band(T) = target_radiance by bisection."""
    if target_radiance <= 0.0:
        raise ValueError("target radiance must be positive")
    f_lo = planck_band_radiance(lo_k) - target_radiance
    f_hi = planck_band_radiance(hi_k) - target_radiance
    if f_lo > 0.0 or f_hi < 0.0:
        raise ValueError("target outside the bisection bracket")
    for _ in range(iterations):
        mid = 0.5 * (lo_k + hi_k)
        f_mid = planck_band_radiance(mid) - target_radiance
        if f_mid == 0.0:
            return mid
        if f_mid < 0.0:
            lo_k = mid
        else:
            hi_k = mid
    return 0.5 * (lo_k + hi_k)


def band_forward(t_obj_c: float, eps: float = EPS_EAR_BASE,
                 t_refl_c: float = 30.0) -> float:
    """Band-limited forward model: true object -> sensor-equivalent Celsius."""
    m_obj = planck_band_radiance(t_obj_c + T_ZERO_K)
    m_ref = planck_band_radiance(t_refl_c + T_ZERO_K)
    return _bisect_temperature(eps * m_obj + (1.0 - eps) * m_ref) - T_ZERO_K


def band_inverse(t_meas_c: float, eps: float = EPS_EAR_BASE,
                 t_refl_c: float = 30.0) -> float:
    """Band-limited inverse model: sensor-equivalent -> true object Celsius."""
    m_meas = planck_band_radiance(t_meas_c + T_ZERO_K)
    m_ref = planck_band_radiance(t_refl_c + T_ZERO_K)
    target = (m_meas - (1.0 - eps) * m_ref) / eps
    return _bisect_temperature(target) - T_ZERO_K


def broadband_forward(t_obj_c: float, eps: float = EPS_EAR_BASE,
                      t_refl_c: float = 30.0) -> float:
    """Broadband T^4 forward model (the live project's equation)."""
    t_obj = t_obj_c + T_ZERO_K
    t_refl = t_refl_c + T_ZERO_K
    return (eps * t_obj**4 + (1.0 - eps) * t_refl**4) ** 0.25 - T_ZERO_K


def broadband_inverse(t_meas_c: float, eps: float = EPS_EAR_BASE,
                      t_refl_c: float = 30.0) -> float:
    """Broadband T^4 inverse model (the live project's equation)."""
    t_meas = t_meas_c + T_ZERO_K
    t_refl = t_refl_c + T_ZERO_K
    arg = (t_meas**4 - (1.0 - eps) * t_refl**4) / eps
    arg = max(arg, 1.0)
    return arg**0.25 - T_ZERO_K


def kelvin_division(t_meas_c: float, eps: float = EPS_EAR_BASE) -> float:
    """The audit's proposed Kelvin-only shortcut: T_meas / eps^0.25."""
    return (t_meas_c + T_ZERO_K) / eps**0.25 - T_ZERO_K


def celsius_division(t_meas_c: float, eps: float = EPS_EAR_BASE) -> float:
    """The legacy project bug: Celsius / eps^0.25."""
    return t_meas_c / eps**0.25


def emissivity_grid(t_obj_c: float = T_OBJ_C, eps: float = EPS_EAR_BASE,
                    t_refl_values: Iterable[float] = (-273.15, 0.0, 10.0, 30.0, 50.0)
                    ) -> list[dict]:
    """
    Compare every candidate correction at one object temperature.

    t_refl_values are Celsius; -273.15 is the true 0 K blackbody limit, the
    audit's implicit "no reflection" assumption. 0.0 is a 0 C surround, which
    is a real physical condition and is kept separate from 0 K.
    """
    rows: list[dict] = []
    for t_refl in t_refl_values:
        meas_bb = broadband_forward(t_obj_c, eps, t_refl)
        meas_band = band_forward(t_obj_c, eps, t_refl)
        full_roundtrip = broadband_inverse(meas_bb, eps, t_refl)
        band_roundtrip = band_inverse(meas_band, eps, t_refl)
        band_of_bb = band_inverse(meas_bb, eps, t_refl)

        # Fixed-reading candidates: the sensor reports exactly t_obj_c.
        full_fixed = broadband_inverse(t_obj_c, eps, t_refl)
        kelvin_fixed = kelvin_division(t_obj_c, eps)
        celsius_fixed = celsius_division(t_obj_c, eps)

        rows.append({
            "t_refl_c": t_refl,
            "t_obj_c": t_obj_c,
            "eps": eps,
            "meas_bb": round(meas_bb, 6),
            "meas_band": round(meas_band, 6),
            "forward_band_minus_bb": round(meas_band - meas_bb, 6),
            "full_roundtrip": round(full_roundtrip, 6),
            "full_roundtrip_delta": round(full_roundtrip - t_obj_c, 6),
            "band_roundtrip": round(band_roundtrip, 6),
            "band_roundtrip_delta": round(band_roundtrip - t_obj_c, 6),
            "band_of_bb": round(band_of_bb, 6),
            "band_of_bb_delta": round(band_of_bb - t_obj_c, 6),
            "full_fixed_c": round(full_fixed, 6),
            "full_fixed_delta": round(full_fixed - t_obj_c, 6),
            "kelvin_fixed_c": round(kelvin_fixed, 6),
            "kelvin_fixed_delta": round(kelvin_fixed - t_obj_c, 6),
            "celsius_fixed_c": round(celsius_fixed, 6),
            "celsius_fixed_delta": round(celsius_fixed - t_obj_c, 6),
        })
    return rows


def pixel_footprint_m(distance_m: float, hfov_deg: float, vfov_deg: float,
                     w: int = W_PX, h: int = H_PX) -> tuple[float, float]:
    """On-axis pixel footprint (rectilinear projection), metres."""
    px_w = 2.0 * distance_m * math.tan(math.radians(hfov_deg) / 2.0) / w
    px_h = 2.0 * distance_m * math.tan(math.radians(vfov_deg) / 2.0) / h
    return px_w, px_h


def geometry_table(distances_m: Iterable[float] = (1.0, 1.5, 2.0, 3.0)
                   ) -> list[dict]:
    rows: list[dict] = []
    for d in distances_m:
        pw110, ph110 = pixel_footprint_m(d, D110_HFOV, D110_VFOV)
        pw55, ph55 = pixel_footprint_m(d, D55_HFOV, D55_VFOV)
        rows.append({
            "distance_m": d,
            "d110_px_w_cm": round(pw110 * 100.0, 3),
            "d110_px_h_cm": round(ph110 * 100.0, 3),
            "d55_px_w_cm": round(pw55 * 100.0, 3),
            "d55_px_h_cm": round(ph55 * 100.0, 3),
            "d110_footprint_w_m": round(2.0 * d * math.tan(math.radians(D110_HFOV) / 2.0), 3),
            "d110_footprint_h_m": round(2.0 * d * math.tan(math.radians(D110_VFOV) / 2.0), 3),
            "d55_footprint_w_m": round(2.0 * d * math.tan(math.radians(D55_HFOV) / 2.0), 3),
            "d55_footprint_h_m": round(2.0 * d * math.tan(math.radians(D55_VFOV) / 2.0), 3),
        })
    return rows


def canon_average_angle_px_cm(distance_m: float = 2.0) -> dict:
    """
    The CANON.md approximation: 110/32 = 3.4375 deg/px and 75/24 = 3.125 deg/px,
    then small-angle linear size at the stated distance. This understates the
    on-axis pixel because the rectilinear projection maps pixel edges by tan,
    not by angle.
    """
    px_w = 2.0 * distance_m * math.tan(math.radians((D110_HFOV / W_PX) / 2.0))
    px_h = 2.0 * distance_m * math.tan(math.radians((D110_VFOV / H_PX) / 2.0))
    exact_w, exact_h = pixel_footprint_m(distance_m, D110_HFOV, D110_VFOV)
    return {
        "distance_m": distance_m,
        "approx_px_w_cm": round(px_w * 100.0, 2),
        "approx_px_h_cm": round(px_h * 100.0, 2),
        "exact_px_w_cm": round(exact_w * 100.0, 2),
        "exact_px_h_cm": round(exact_h * 100.0, 2),
        "width_understatement_pct": round((1.0 - px_w / exact_w) * 100.0, 1),
        "height_understatement_pct": round((1.0 - px_h / exact_h) * 100.0, 1),
    }


def duty_cycle_current_ma(active_ma: float, sleep_ma: float, on_s: float,
                         period_s: float) -> float:
    """Average current for a pulsed load with a sleep floor."""
    duty = on_s / period_s
    return active_ma * duty + sleep_ma * (1.0 - duty)


def power_table(battery_wh: float = 2000.0 * 3.7 / 1000.0 * 0.80,
                avg_ma_values: Iterable[float] = (9.4, 30.0),
                voltage_v: float = 3.7) -> list[dict]:
    rows: list[dict] = []
    for avg_ma in avg_ma_values:
        rows.append({
            "battery_wh": round(battery_wh, 4),
            "avg_ma": avg_ma,
            "runtime_h": round(battery_wh / (avg_ma * 1e-3 * voltage_v), 2),
        })
    return rows


def live_path() -> Path:
    """Repository-relative path to the live thermal-pi package."""
    return Path(__file__).resolve().parents[2] / "v3-mqtt-pocketbase" / "backend" / "thermal-pi"


def load_live_radiometry():
    """Import the live radiometry module, if present. Returns (module, error)."""
    path = live_path()
    if not path.exists():
        return None, f"live radiometry.py not found at {path}"
    sys.path.insert(0, str(path))
    try:
        import radiometry as live  # type: ignore
        return live, None
    except Exception as exc:  # pragma: no cover - depends on the deployment
        return None, f"{type(exc).__name__}: {exc}"


def live_comparison() -> dict:
    """Differential test: live radiometry vs the independent oracle."""
    live, err = load_live_radiometry()
    if live is None:
        return {"available": False, "error": err}

    t_meas = 38.5
    eps = 0.978
    t_refl = 30.0
    diag = live.emissivity_diagnostic(t_meas, eps, t_refl)
    meas_bb = broadband_forward(t_meas, eps, t_refl)
    oracle_full = broadband_inverse(meas_bb, eps, t_refl)
    oracle_band = band_inverse(meas_bb, eps, t_refl)
    live_full = float(live.true_temperature(meas_bb, eps, t_refl, "full"))
    live_kelvin = float(live.true_temperature(meas_bb, eps, t_refl, "kelvin_div"))
    live_celsius = float(live.true_temperature(meas_bb, eps, t_refl, "celsius_div"))
    return {
        "available": True,
        "path": str(live.__file__),
        "t_meas_c": t_meas,
        "eps": eps,
        "t_refl_c": t_refl,
        "measured_bb_c": round(meas_bb, 6),
        "live_full_c": round(live_full, 6),
        "live_full_delta_c": round(live_full - meas_bb, 6),
        "live_kelvin_delta_c": round(live_kelvin - meas_bb, 6),
        "live_celsius_delta_c": round(live_celsius - meas_bb, 6),
        "oracle_full_c": round(oracle_full, 6),
        "oracle_full_minus_live_c": round(oracle_full - live_full, 9),
        "oracle_band_of_bb_measured_c": round(oracle_band, 6),
        "oracle_band_minus_obj_c": round(oracle_band - t_meas, 6),
        "nominal_385_diagnostic": diag,
        "double_correction_error_c": round(live.double_correction_error_c(t_meas, 0.95, t_refl), 6),
        "d110_px_w_cm": round(live.pixel_footprint_m(2.0, 110.0, 75.0)[0] * 100.0, 4),
        "d110_px_h_cm": round(live.pixel_footprint_m(2.0, 110.0, 75.0)[1] * 100.0, 4),
        "d55_px_w_cm": round(live.pixel_footprint_m(2.0, 55.0, 35.0)[0] * 100.0, 4),
        "d55_px_h_cm": round(live.pixel_footprint_m(2.0, 55.0, 35.0)[1] * 100.0, 4),
    }


def _print_emissivity(rows: list[dict]) -> None:
    print("\nEmissivity correction at T_obj = 38.5 C, eps = 0.978")
    print("T_refl   meas_bb   full(round)  band(round)  full@38.5  Kelvin   Celsius")
    print("(C)      (C)          (C)          (C)          (C)      (C)      (C)")
    print("-273.15 is 0 K; 0.0 is 0 C.")
    for r in rows:
        print(f"{r['t_refl_c']:>6.1f}  {r['meas_bb']:>8.4f}  {r['full_roundtrip']:>11.4f}  "
              f"{r['band_roundtrip']:>11.4f}  {r['full_fixed_c']:>9.4f}  "
              f"{r['kelvin_fixed_c']:>7.4f}  {r['celsius_fixed_c']:>8.4f}")


def _print_geometry(rows: list[dict]) -> None:
    print("\nOn-axis pixel footprint (cm) and footprint (m)")
    print("dist   D110 WxH (cm)      D55 WxH (cm)       D110 footprint (m)")
    for r in rows:
        print(f"{r['distance_m']:>4.1f}  {r['d110_px_w_cm']:>6.2f} x {r['d110_px_h_cm']:<6.2f}"
              f"      {r['d55_px_w_cm']:>6.2f} x {r['d55_px_h_cm']:<6.2f}"
              f"      {r['d110_footprint_w_m']:.2f} x {r['d110_footprint_h_m']:.2f}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=None,
                        help="write the full result set as JSON")
    parser.add_argument("--no-live", action="store_true",
                        help="skip comparison with the live radiometry module")
    parser.add_argument("--t-obj", type=float, default=T_OBJ_C)
    parser.add_argument("--eps", type=float, default=EPS_EAR_BASE)
    args = parser.parse_args(argv)

    rows = emissivity_grid(t_obj_c=args.t_obj, eps=args.eps)
    _print_emissivity(rows)

    geom = geometry_table()
    _print_geometry(geom)
    print("\nCANON 12x10 cm approximation check at 2 m:")
    print(json.dumps(canon_average_angle_px_cm(2.0), indent=2))

    print("\nBattery reconciliation (2000 mAh @ 3.7 V, 80% DoD):")
    print(json.dumps(power_table(), indent=2))
    print("\nDuty-cycle current (10 s on / 310 s period):")
    for active, sleep in ((260, 1.0), (240, 1.0)):
        avg = duty_cycle_current_ma(active, sleep, 10.0, 310.0)
        print(f"  active {active} mA + {sleep} mA sleep -> {avg:.3f} mA average")

    result = {
        "emissivity": rows,
        "geometry": geom,
        "canon_average_angle": canon_average_angle_px_cm(2.0),
        "power": power_table(),
        "duty_cycle": {
            "260mA_1mA_sleep": duty_cycle_current_ma(260, 1.0, 10.0, 310.0),
            "240mA_1mA_sleep": duty_cycle_current_ma(240, 1.0, 10.0, 310.0),
        },
    }
    if not args.no_live:
        result["live"] = live_comparison()

    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"\nJSON written: {args.json}")

    if not args.no_live:
        live = result.get("live", {})
        print("\nLive radiometry differential:")
        print(json.dumps(live, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
