#!/usr/bin/env python3
"""
Radiometry + drift compensation + zone-level fever detection — MLX90640 (32x24).

Additive module for the PigPulse v3 thermal node. It does NOT replace
mlx_reader.py / pigpulse_stats.py; it consumes the same 768-float frame and
emits an extended telemetry payload that is a strict superset of
thermal_publish.py's current one.

Why this exists
---------------
The thermal node currently reduces a whole 32x24 field to a single scalar:
the hottest 3x3 cluster ("center") plus the optical-centre 2x2. That gives one
number for a pen that may hold several pigs, and it has no notion of a
per-pixel baseline, so a 10-15 C open-air ambient swing or the sensor's own
self-heating drift moves that scalar directly.

This module adds three things, each mapped to a published result:

1. RADIOMETRIC INVERSION (standard ITM form).
       T_meas^4 = eps*T_obj^4 + (1-eps)*T_refl^4          (tau_atm ~= 1)
       T_obj = [ (T_meas^4 - (1-eps)*T_refl^4) / eps ]^(1/4)
   Sources: MDPI Sensors 14(7):12305 Eq.(16); FLIR T810442 reference doc Eq.(4);
   Melexis MLX90640 driver's `taTr` term (functions/MLX90640_API.c). The
   shortcut `T/eps^0.25` is the T_refl = 0 K special case of the same equation.

   *** The MLX90640 driver ALREADY owns this correction. *** mlx_reader.py sets
   `dev.emissivity = config.EMISSIVITY` and the driver performs the emissivity
   division plus the taTr reflected-temperature term inside do_compensation().
   Applying it again in Python double-corrects; see double_correction_error_c()
   and the guard in ZoneFeverPipeline. Keeping eps_here = 1.0 is the contract.

2. SELF-HEATING DRIFT COMPENSATION (internal calibration).
   Jiao et al. 2022, Front. Phys. 10:893131 — an uncooled camera drifted with
   +-3 C accuracy, improved to 0.3 C after real-time drift compensation.
   Implemented as a tracked in-frame reference region of stable temperature,
   with an exponential settling model for the startup transient.

3. ZONE DETECTION AGAINST A PER-PIXEL BASELINE.
   Jia et al. 2020 (ambient/humidity must be modelled) + Traulsen et al. 2011
   (temporal baseline, sustained threshold). A pixel's own rolling median is its
   reference, so an ambient swing that moves the whole field is not a fever.
   Zones are connected components of the deviation field, so the output is
   "which part of the pen is hot" instead of "the pen's hottest pixel".

Pure NumPy + stdlib. No SciPy, no OpenCV, no pandas.
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field as dc_field
from typing import Optional, Sequence

import numpy as np

# --- Geometry ---------------------------------------------------------------
W, H, N = 32, 24, 768

# --- Constants --------------------------------------------------------------
T_ZERO_K = 273.15

# Soerensen et al. 2014: pig ear base emissivity. Only used by the *forward*
# model and by the diagnostics; the live correction is owned by the driver.
EPS_EAR_BASE = 0.978
# Reflected-temperature offset. Mirrors config.TA_SHIFT (ESP: MLX_TA_SHIFT 8.0).
# The MLX90640's internal thermopile sees the scene at Ta - TA_SHIFT, which the
# driver turns into the taTr term.
DEFAULT_TA_SHIFT = 8.0

# MLX90640D110 field of view (the specified part — see CANON.md).
#
# NOTE / correction: the "6 x 5 cm pixel at 2 m" figure elsewhere in the project
# belongs to the 55 deg (D55) variant. At 110 deg horizontal / 75 deg vertical
# the on-axis footprint at 2 m is 17.9 x 12.8 cm, exactly as the
# 2026-11-02 source audit recorded.
HFOV_DEG_D110 = 110.0
VFOV_DEG_D110 = 75.0
HFOV_DEG_D55 = 55.0
VFOV_DEG_D55 = 35.0


# =============================================================================
# 1. Radiometry
# =============================================================================
def c2k(t_c):
    """Celsius -> Kelvin (scalar or array)."""
    return np.asarray(t_c, dtype=np.float64) + T_ZERO_K


def k2c(t_k):
    """Kelvin -> Celsius (scalar or array)."""
    return np.asarray(t_k, dtype=np.float64) - T_ZERO_K


def blackbody_equivalent(t_obj_c, eps: float = EPS_EAR_BASE,
                         t_refl_c: float = 30.0):
    """
    Forward model: true object temperature -> apparent (blackbody-equivalent)
    temperature a perfect-emissivity radiometer would report.

        T_meas = [ eps*T_obj^4 + (1-eps)*T_refl^4 ]^(1/4)
    """
    to = c2k(t_obj_c)
    tr = c2k(t_refl_c)
    return k2c((eps * to ** 4 + (1.0 - eps) * tr ** 4) ** 0.25)


def true_temperature(t_meas_c, eps: float = EPS_EAR_BASE,
                     t_refl_c: float = 30.0, mode: str = "full"):
    """
    Inverse radiometric model.

    mode="full"        full Eq. with the reflected-temperature term  <- correct
    mode="kelvin_div"  T_meas / eps^0.25 in Kelvin   (the T_refl = 0 K case)
    mode="celsius_div" T_meas / eps^0.25 in Celsius  (the legacy project code)

    The last two are only kept as diagnostics: they answer "how far off is the
    shortcut at this operating point". Do not use them to correct live data.
    """
    tm = c2k(t_meas_c)
    if mode == "full":
        tr = c2k(t_refl_c)
        arg = (tm ** 4 - (1.0 - eps) * tr ** 4) / eps
        # Non-physical input (T_meas below the reflected floor) would otherwise
        # raise a complex/NaN out of the fractional power. Clamp instead.
        arg = np.maximum(arg, 1.0)
        return k2c(arg ** 0.25)
    if mode == "kelvin_div":
        return k2c(tm / eps ** 0.25)
    if mode == "celsius_div":
        return np.asarray(t_meas_c, dtype=np.float64) / eps ** 0.25
    raise ValueError(f"unknown mode {mode!r}")


def emissivity_diagnostic(t_meas_c: float = 38.5, eps: float = EPS_EAR_BASE,
                          t_refl_c: float = 30.0) -> dict:
    """
    Quantify the three candidate corrections at one operating point.
    Returns a plain dict so it can go straight into a report or a log line.
    """
    full = float(true_temperature(t_meas_c, eps, t_refl_c, "full"))
    kdiv = float(true_temperature(t_meas_c, eps, t_refl_c, "kelvin_div"))
    cdiv = float(true_temperature(t_meas_c, eps, t_refl_c, "celsius_div"))
    return {
        "t_meas_c": t_meas_c,
        "eps": eps,
        "t_refl_c": t_refl_c,
        "full_c": round(full, 4),
        "full_delta_c": round(full - t_meas_c, 4),
        "kelvin_div_c": round(kdiv, 4),
        "kelvin_div_delta_c": round(kdiv - t_meas_c, 4),
        "celsius_div_c": round(cdiv, 4),
        "celsius_div_delta_c": round(cdiv - t_meas_c, 4),
    }


def double_correction_error_c(t_meas_c: float = 38.5, eps: float = 0.95,
                              t_refl_c: float = 30.0) -> float:
    """
    Error injected by correcting for emissivity TWICE: once in the driver
    (as mlx_reader.py does via dev.emissivity) and again in Python using the
    `T_meas / eps^0.25` shortcut.

    Both corrections push the reading the same way, so the errors add. At the
    configured eps = 0.95 this is several degrees — an order of magnitude larger
    than the 1.5 C fever discrimination band.
    """
    once = float(true_temperature(t_meas_c, eps, t_refl_c, "kelvin_div"))
    twice = float(true_temperature(once, eps, t_refl_c, "kelvin_div"))
    return twice - once


def pixel_footprint_m(distance_m: float, hfov_deg: float = HFOV_DEG_D110,
                      vfov_deg: float = VFOV_DEG_D110,
                      w: int = W, h: int = H) -> tuple[float, float]:
    """
    On-axis linear size of one pixel at `distance_m` (rectilinear projection).

    This is the SMALLEST pixel in the frame; off-axis pixels are stretched by
    ~1/cos^2(theta). Honest use: quote it as a lower bound and say so.
    """
    px_w = 2.0 * distance_m * math.tan(math.radians(hfov_deg) / 2.0) / w
    px_h = 2.0 * distance_m * math.tan(math.radians(vfov_deg) / 2.0) / h
    return px_w, px_h


# =============================================================================
# 2. Drift compensation
# =============================================================================
def default_reference_mask(rows: int = 3, shape: tuple[int, int] = (H, W),
                           side_cols: int = 0) -> np.ndarray:
    """
    A frame-border reference region assumed to be thermally stable (barn wall /
    ceiling above the pen). The whole compensation rests on that assumption —
    if the reference region is inside the pen, or lit by sun, this is wrong and
    the caller must supply a real blackbody or a known-stable patch instead.
    """
    mask = np.zeros(shape, dtype=bool)
    mask[:rows, :] = True
    if side_cols:
        mask[:, :side_cols] = True
        mask[:, -side_cols:] = True
    return mask


class ReferenceDriftCompensator:
    """
    Internal-calibration drift removal (Jiao et al. 2022).

    Tracks the median of a reference region. The median is used rather than the
    mean so a pig crossing the reference region does not lurch the correction.

    Two modes:
      anchored  — ref_true_c is a known temperature (blackbody / thermocouple).
      frozen    — no truth available: the first `calib_frames` medians define the
                  zero point, and only DRIFT away from it is removed.

    The method cannot separate sensor drift from real change in the scene, so it
    must not be trusted to do so on its own. Two guards make it fail safe:
      clamp_c  bounds the correction to the plausible self-heating magnitude.
               Sensor self-heating settles within a few degrees; a clamp set at
               the scale of the ambient swing (it was 6.0) silently transfers
               the day's weather onto every pig. Measured: 3.0 C absorbed, pigs
               read 3.5 C low, and a healthy pen alarmed.
      the caller is told refRawBiasC every frame: when the reference region
               moves, the correction is absorbing scene change, and that is the
               honest limit of the method — not something to hide behind a
               larger clamp.
    """

    def __init__(self, ref_mask: Optional[np.ndarray] = None,
                 ref_true_c: Optional[float] = None,
                 alpha: float = 0.2, calib_frames: int = 8,
                 clamp_c: float = 2.5, enabled: bool = True):
        self.ref_mask = default_reference_mask() if ref_mask is None else np.asarray(ref_mask, bool)
        self.ref_true_c = ref_true_c
        self.alpha = float(alpha)
        self.calib_frames = int(calib_frames)
        self.clamp_c = float(clamp_c)
        self.enabled = bool(enabled)
        self._frozen_ref: Optional[float] = None
        self._calib: list[float] = []
        self.bias_c = 0.0
        self.ready = False
        self.history: list[tuple[float, float]] = []   # (t_s, bias_c)

    def reference_median(self, frame_c: np.ndarray) -> float:
        vals = frame_c[self.ref_mask]
        return float(np.median(vals)) if vals.size else 0.0

    def update(self, frame_c: np.ndarray, t_s: float = 0.0
               ) -> tuple[np.ndarray, dict]:
        if not self.enabled or not self.ref_mask.any():
            return frame_c, {"driftBiasC": 0.0, "driftReady": False,
                             "driftMode": "off"}

        med = self.reference_median(frame_c)

        if self.ref_true_c is not None:
            mode = "anchored"
            raw_bias = med - float(self.ref_true_c)
            self.ready = True
        else:
            mode = "frozen"
            if len(self._calib) < self.calib_frames:
                self._calib.append(med)
                self._frozen_ref = float(np.median(self._calib))
                return frame_c, {"driftBiasC": 0.0, "driftReady": False,
                                 "driftMode": "calibrating",
                                 "calibProgress": f"{len(self._calib)}/{self.calib_frames}"}
            raw_bias = med - float(self._frozen_ref)
            self.ready = True

        raw_bias = max(-self.clamp_c, min(self.clamp_c, raw_bias))
        self.bias_c = self.alpha * raw_bias + (1.0 - self.alpha) * self.bias_c
        self.history.append((float(t_s), self.bias_c))
        return frame_c - self.bias_c, {
            "driftBiasC": round(self.bias_c, 4),
            "driftReady": self.ready,
            "driftMode": mode,
            # Diagnostics for the reference region itself. If refMedianC moves on
            # its own, the reference is not thermally stable and the correction is
            # absorbing real scene change rather than sensor drift (measured at up
            # to 3.5 C in the ambient_swing_open_air scenario). A deployment should
            # watch this number; it is the honest limit of the method.
            "refMedianC": round(med, 4),
            "refRawBiasC": round(raw_bias, 4),
        }


class ShutterSettlingModel:
    """
    Exponential self-heating model:  d(t) = A * (1 - exp(-t / tau)).

    Fitted by grid search over tau with a closed-form least-squares amplitude —
    no SciPy needed. Feed it the bias series from ReferenceDriftCompensator to
    get a predictive correction for the first minutes after power-on, when the
    in-frame reference has not yet settled either.
    """

    def __init__(self, tau_candidates: Optional[Sequence[float]] = None):
        self.tau_grid = tuple(tau_candidates) if tau_candidates else tuple(
            float(x) for x in np.logspace(math.log10(3.0), math.log10(900.0), 120)
        )
        self.A = 0.0
        self.tau = 60.0
        self.r2 = 0.0
        self.fitted = False

    def fit(self, times_s: Sequence[float], biases_c: Sequence[float]) -> "ShutterSettlingModel":
        t = np.asarray(times_s, dtype=np.float64)
        d = np.asarray(biases_c, dtype=np.float64)
        if t.size < 4 or float(np.ptp(d)) == 0.0:
            self.fitted = False
            return self

        # Search t0 as well: the drift clock starts when the sensor powers up,
        # not necessarily at the first sample we kept.
        best = (-1.0, 0.0, 60.0, 0.0)
        for tau in self.tau_grid:
            for t0 in (0.0, float(t.min())):
                e = 1.0 - np.exp(-np.maximum(t - t0, 0.0) / tau)
                denom = float(np.dot(e, e))
                if denom < 1e-12:
                    continue
                a = float(np.dot(d, e)) / denom
                resid = d - a * e
                ss_tot = float(np.dot(d - d.mean(), d - d.mean()))
                r2 = 1.0 - float(np.dot(resid, resid)) / ss_tot if ss_tot > 0 else 0.0
                if r2 > best[0]:
                    best = (r2, a, tau, t0)
        self.r2, self.A, self.tau, self._t0 = best
        self.fitted = self.r2 > 0.5
        return self

    def predict(self, t_s: float) -> float:
        if not self.fitted:
            return 0.0
        return self.A * (1.0 - math.exp(-max(t_s - self._t0, 0.0) / self.tau))


# =============================================================================
# 3. Zone segmentation and baseline
# =============================================================================
def label_zones(mask: np.ndarray) -> np.ndarray:
    """
    4-connected component labelling, NumPy only.

    Iterative max-propagation: each cell takes the maximum label of itself and
    its 4 neighbours until the field stops changing. On 32x24 this converges in
    well under 40 sweeps, i.e. microseconds — cheaper than pulling in SciPy.
    """
    mask = np.asarray(mask, dtype=bool)
    if not mask.any():
        return np.zeros(mask.shape, dtype=np.int32)

    h, w = mask.shape
    seeds = (np.arange(h * w, dtype=np.int32).reshape(h, w) + 1)
    lab = np.where(mask, seeds, 0).astype(np.int32)

    while True:
        m = lab.copy()
        m[:-1, :] = np.maximum(m[:-1, :], lab[1:, :])
        m[1:, :] = np.maximum(m[1:, :], lab[:-1, :])
        m[:, :-1] = np.maximum(m[:, :-1], lab[:, 1:])
        m[:, 1:] = np.maximum(m[:, 1:], lab[:, :-1])
        m = np.where(mask, m, 0)
        if np.array_equal(m, lab):
            return lab
        lab = m


def _compact_labels(lab: np.ndarray) -> list[np.ndarray]:
    """Group a raw label field into a list of coordinate arrays."""
    ids = np.unique(lab)
    ids = ids[ids > 0]
    return [np.argwhere(lab == i) for i in ids]


def median3(field: np.ndarray) -> np.ndarray:
    """
    3x3 median filter, NumPy only — no SciPy on the deployment target.

    The median removes single-pixel sensor noise without eroding a blob the
    way a mean would: a 3x3 animal-shaped block survives it unchanged at its
    centre, while an isolated noisy pixel is pulled down to its neighbours.
    That is exactly the trade the scene-saturation census needs — see
    ZoneFeverPipeline._scene_census_peaks.
    """
    padded = np.pad(np.asarray(field, dtype=np.float64), 1, mode="edge")
    stack = np.stack([padded[dr:dr + H, dc:dc + W]
                      for dr in range(3) for dc in range(3)], axis=0)
    return np.median(stack, axis=0)


def extract_zones(field_map: np.ndarray, threshold: float,
                  baseline: Optional[np.ndarray] = None,
                  roi: Optional[np.ndarray] = None,
                  min_area_px: int = 6,
                  max_area_px: Optional[int] = 600,
                  top_k: int = 3,
                  distance_m: float = 2.0,
                  hfov_deg: float = HFOV_DEG_D110,
                  vfov_deg: float = VFOV_DEG_D110,
                  streak_map: Optional[np.ndarray] = None) -> list[dict]:
    """
    Connected components of `field_map >= threshold`, filtered and summarised.

    min_area_px guards against the single-pixel spikes a 768-pixel thermopile
    array throws; the old 3x3 hotspot scan had no such guard.
    """
    field_map = np.asarray(field_map, dtype=np.float64)
    if field_map.shape != (H, W):
        raise ValueError(f"expected {(H, W)} field, got {field_map.shape}")

    mask = field_map >= threshold
    if roi is not None:
        mask = mask & np.asarray(roi, bool)
    if not mask.any():
        return []

    px_w, px_h = pixel_footprint_m(distance_m, hfov_deg, vfov_deg)
    zones: list[dict] = []

    for coords in _compact_labels(label_zones(mask)):
        area = int(coords.shape[0])
        if area < min_area_px:
            continue
        if max_area_px is not None and area > max_area_px:
            continue

        vals = field_map[coords[:, 0], coords[:, 1]]
        order = np.argsort(vals)[::-1]
        k = min(top_k, area)
        peak_idx = order[0]
        peak_r, peak_c = int(coords[peak_idx, 0]), int(coords[peak_idx, 1])
        peak = float(vals[peak_idx])
        topk_mean = float(vals[order[:k]].mean())

        delta = None
        if baseline is not None:
            delta = round(peak - float(baseline[peak_r, peak_c]), 4)

        streak = 0
        if streak_map is not None:
            streak = int(np.median(streak_map[coords[:, 0], coords[:, 1]]))

        rows = int(coords[:, 0].max() - coords[:, 0].min() + 1)
        cols = int(coords[:, 1].max() - coords[:, 1].min() + 1)

        zones.append({
            "areaPx": area,
            "centroidRow": round(float(coords[:, 0].mean()), 2),
            "centroidCol": round(float(coords[:, 1].mean()), 2),
            "peakRow": peak_r,
            "peakCol": peak_c,
            "peakC": round(peak, 4),
            "topKMeanC": round(topk_mean, 4),
            "meanC": round(float(vals.mean()), 4),
            "deltaC": delta,
            "streakFrames": streak,
            # Physical extent of the zone at the given distance. Lower bound:
            # on-axis pixel size, so off-axis zones are larger in reality.
            "spanWidthCm": round(cols * px_w * 100.0, 2),
            "spanHeightCm": round(rows * px_h * 100.0, 2),
        })

    zones.sort(key=lambda z: z["peakC"], reverse=True)
    for i, z in enumerate(zones):
        z["zoneId"] = i
    return zones


class PixelBaseline:
    """
    Rolling per-pixel median background model.

    This is the open-air answer: a pig's fever is a departure from THAT PIXEL's
    own recent history, so a 10-15 C ambient swing that lifts the entire field
    is not a fever. The median (not the mean) means a pig standing in a pixel
    for part of the window does not drag the baseline up with it.
    """

    def __init__(self, window: int = 30, warmup: int = 10):
        self.window = int(window)
        self.warmup = int(warmup)
        self._buf: deque[np.ndarray] = deque(maxlen=self.window)
        self.frames_seen = 0

    def push(self, frame_c: np.ndarray) -> bool:
        self._buf.append(np.asarray(frame_c, dtype=np.float32).copy())
        self.frames_seen += 1
        return self.ready

    @property
    def ready(self) -> bool:
        return len(self._buf) >= self.warmup

    def baseline(self) -> Optional[np.ndarray]:
        if not self._buf:
            return None
        return np.median(np.stack(self._buf, axis=0), axis=0).astype(np.float64)

    def reset(self) -> None:
        self._buf.clear()
        self.frames_seen = 0


# =============================================================================
# 4. Pipeline
# =============================================================================
def _load_project_config() -> dict:
    """Use the live thermal-pi config when importable, else safe duplicates."""
    out = {
        "emissivity": 0.95,
        "ta_shift": DEFAULT_TA_SHIFT,
        # SKIN domain (see config.py). These are fallbacks for when config.py is
        # not importable; they must stay equal to it, and
        # TestThresholdDomain.test_project_config_matches_the_config_module
        # asserts that.
        "normal_min": 34.3,
        "normal_max": 36.7,
        "fever": 37.5,
        "hyperthermia": 39.5,
    }
    try:                       # pragma: no cover - depends on cwd
        import config as _cfg     # type: ignore
        out["emissivity"] = float(getattr(_cfg, "EMISSIVITY", out["emissivity"]))
        out["ta_shift"] = float(getattr(_cfg, "TA_SHIFT", out["ta_shift"]))
        out["normal_min"] = float(getattr(_cfg, "PIG_TEMP_NORMAL_MIN", out["normal_min"]))
        out["normal_max"] = float(getattr(_cfg, "PIG_TEMP_NORMAL_MAX", out["normal_max"]))
        out["fever"] = float(getattr(_cfg, "PIG_TEMP_FEVER", out["fever"]))
        out["hyperthermia"] = float(getattr(_cfg, "PIG_TEMP_HYPERTHERMIA", out["hyperthermia"]))
    except Exception:
        pass
    return out


@dataclass
class PipelineConfig:
    # --- correction ownership ------------------------------------------------
    eps_driver: float = 0.95      # what mlx_reader.py hands the Melexis driver
    eps_here: float = 1.0         # MUST be 1.0; the driver already corrected
    ta_shift_c: float = DEFAULT_TA_SHIFT

    # --- zone detection ------------------------------------------------------
    delta_suspect_c: float = 1.0
    delta_fever_c: float = 1.5
    min_area_px: int = 6
    max_area_px: int = 600
    sustain_frames: int = 5
    # Absolute fever floor, SKIN domain. Must equal config.PIG_TEMP_FEVER: at
    # pen level one pixel spans a whole skin region of a pig (D110 at 2 m:
    # 17.9 x 12.8 cm), so 37.5 C is a surface-region screening value, not a
    # single-site reading. (It was 40.0 — a rectal value, unreachable on pigs.)
    absolute_fever_floor_c: float = 37.5

    # --- cross-sectional (herd) reference ------------------------------------
    # Pixels this far above the frame median are taken to be animal tissue. The
    # median of those pixels is the herd reference: what "normal" looks like in
    # THIS frame, THIS ambient, THIS distance. Needs 2+ animals to be meaningful.
    animal_offset_c: float = 3.0
    herd_min_animals: int = 3
    # Below this, no pixel can be a pig: barn floor, wall and air all read far
    # lower. Environment-relative tests (deviation from the pixel's own history)
    # are gated on it, because a fast ambient swing moves those surfaces by more
    # than the fever band.
    animal_floor_c: float = 34.0

    # --- animal vs. hot surface ----------------------------------------------
    # An animal's skin is a curved three-dimensional body: temperature falls
    # away from its hottest point in EVERY direction across the animal's own
    # footprint. An isothermal plate — sun-baked wall, heat-lamp shade, blackbody
    # reference, or a lens that has fogged over — does not: step a couple of
    # pixels into it and the reading is unchanged.
    #
    # This is a shape test, not a temperature test, and that is the point: at
    # 32x24 an ear base is 2-4 pixels, so the absolute value of a hot pixel
    # carries no information about WHAT is hot. Rejecting flat-topped maxima
    # removes inanimate heat sources from the animal census, which is what the
    # herd-relative layer is computed from.
    #
    # PROVENANCE: reasoned from surface geometry + tested against the synthetic
    # scene only. It has NOT been measured on a live pig; the value is a
    # calibration target, like the thresholds above.
    peak_falloff_c: float = 0.4
    falloff_radius_px: int = 2

    # --- camera-fault (scene saturation) census -------------------------------
    # The scene-saturation rule asks a different question from the animal
    # census: "is there ANY animal-shaped core in this frame, even one that
    # barely stands above the background?" A raw-field contrast floor of
    # delta_suspect_c (1.0 C) answered "no" for an animal on a warm floor,
    # because such an animal stands less than 1.0 C above the frame median,
    # and the frame was then declared a camera fault with the alarm muted.
    #
    # The census that decides saturation therefore runs on a 3x3 MEDIAN-SMOOTHED
    # field (median3) with this contrast floor. The smoothing removes the
    # single-pixel sensor noise that makes a covered lens look like it has
    # cores, while a 3x3 animal-shaped blob survives it unchanged.
    #
    # 0.5 C was chosen by measurement over the scenes that pin this rule:
    # 0.4 C let one noisy covered-lens core through at sigma=0.20, and 0.8 C
    # lost the mound on the warm floor entirely.
    scene_contrast_c: float = 0.5

    # Radius, in pixels, of the fall-off test the scene census applies.
    #
    # 3, not 2, and this is measured rather than guessed. On the median-
    # smoothed field a radius-2 test is too strict for a BROAD animal core:
    # a 40 C Gaussian mound on a 38 C background, once smoothed, still has
    # neighbours only ~0.3 C cooler two pixels out, so the core was rejected
    # and the frame was misreported as CAMERA_FAULT in 202/300 noisy frames
    # (sigma=0.12) and 201/300 (sigma=0.20) -- measured, not hypothetical.
    # At radius 3 the same core is found in every noisy frame.
    #
    # Radius 3 does NOT weaken the rejection of flat surfaces: an 8x8 plateau
    # at 41 C has neighbours at the SAME temperature three pixels out, so it
    # still fails the test (measured: 0 cores in every frame, sigma up to
    # 0.30), and a covered lens at 42 C has no candidate at all.
    #
    # This radius applies ONLY to the scene census. The animal census and the
    # zone-level shape test keep radius 2 (falloff_radius_px).
    scene_falloff_radius_px: int = 3

    # Radius, in pixels, of the BROAD-CORE fall-off test that the pixel
    # fallback accepts as an alternative to the radius-2 test.
    #
    # 3, and this is measured rather than guessed. A broad animal core on a
    # warm background peaks only 0.3985 C above its neighbours two pixels
    # out -- just under the 0.4 C the radius-2 test demands -- so the pixel
    # fallback found no peak at all, the zone extractor dropped the oversize
    # component, the scene census recognised the very same core (so no camera
    # fault either) and the frame was reported NORMAL with zero alerts.
    # At radius 3 the same core measures a 0.7869 C drop and is accepted.
    #
    # Radius 3 does NOT weaken the rejection of flat surfaces: an 8x8
    # isothermal plateau has neighbours at the SAME temperature three pixels
    # out, so it still fails the test.
    #
    # This radius applies ONLY to the pixel fallback's shape test. The animal
    # census and the zone-level shape test keep radius 2 (falloff_radius_px).
    broad_core_radius_px: int = 3

    # Maximum share of the ROI that a HOT region may cover while it still
    # counts as a LOCAL emergency core, and the camera-fault rule therefore
    # may not mute it.
    #
    # 0.05 (5%), and this is measured rather than guessed. A camera fault must
    # not mute a genuine emergency: a 2x2 block at 42 C on a 34 C background
    # is erased by the census's 3x3 median smoothing, the saturation rule
    # fired, and a 42 C reading was reported as CAMERA_FAULT with no flags.
    # The exemption is deliberately narrow: the connected hot region (pixels
    # at or above the hyperthermia threshold) that contains the candidate has
    # to be LOCAL.
    #
    # Measured on the scenes that pin this rule, over the 640-pixel ROI: the
    # 2x2 block covers 4 pixels (0.6%), a lone emergency pixel 1 (0.2%), a
    # 40 C Gaussian core 9 (1.4%), and a covered lens at 42 C the WHOLE ROI
    # (100%) at every noise level from sigma=0.12 to sigma=0.50. 5% separates
    # the two families with an order of magnitude of margin on each side.
    scene_fault_hot_area_max_frac: float = 0.05

    # --- baseline ------------------------------------------------------------
    baseline_window: int = 30
    baseline_warmup: int = 10

    # --- drift ---------------------------------------------------------------
    drift_enabled: bool = True
    drift_alpha: float = 0.2
    drift_calib_frames: int = 8

    # --- optics --------------------------------------------------------------
    distance_m: float = 2.0
    hfov_deg: float = HFOV_DEG_D110
    vfov_deg: float = VFOV_DEG_D110

    # --- region of interest --------------------------------------------------
    # Row range that may contain animals. Everything above is wall/ceiling and
    # is excluded so a sun-baked wall cannot masquerade as a pig.
    roi_row_min: int = 4


class ZoneFeverPipeline:
    """
    frame (768 floats, already radiometrically corrected by the driver)
        -> drift compensation
        -> per-pixel rolling baseline
        -> deviation field -> connected zones
        -> classification (baseline-relative AND absolute floor)

    `update()` returns a dict that is a strict superset of the telemetry payload
    thermal_publish.py emits today, so it can be dropped into that call site
    without breaking the app.
    """

    def __init__(self, cfg: Optional[PipelineConfig] = None,
                 ref_mask: Optional[np.ndarray] = None,
                 ref_true_c: Optional[float] = None,
                 project: Optional[dict] = None):
        self.cfg = cfg or PipelineConfig()
        proj = project if project is not None else _load_project_config()
        self.proj = proj

        # Contract guard: refuse a configuration that double-corrects.
        if abs(self.cfg.eps_here - 1.0) > 1e-9:
            raise ValueError(
                "eps_here must be 1.0: the MLX90640 driver (dev.emissivity in "
                "mlx_reader.py) already performs the emissivity correction. "
                f"Correcting again here would DOUBLE-correct and add ~"
                f"{double_correction_error_c(38.5, self.cfg.eps_here, 30.0):+.2f} C "
                "of bias — larger than the whole fever band."
            )

        self.drift = ReferenceDriftCompensator(
            ref_mask=ref_mask, ref_true_c=ref_true_c,
            alpha=self.cfg.drift_alpha, calib_frames=self.cfg.drift_calib_frames,
            enabled=self.cfg.drift_enabled)
        self.baseline = PixelBaseline(self.cfg.baseline_window, self.cfg.baseline_warmup)
        self.streak = np.zeros((H, W), dtype=np.int32)
        self._roi = np.ones((H, W), dtype=bool)
        self._roi[: self.cfg.roi_row_min, :] = False
        self.settling = ShutterSettlingModel()
        self.samples = 0

    # -- internals ----------------------------------------------------------
    def _candidate_threshold(self, corrected: np.ndarray) -> float:
        """
        Absolute-domain candidate threshold for one frame.

        Take the lower of:
          * the measured skin fever floor (a 38.2 C pig is a candidate
            regardless of how hot the rest of the pen is), and
          * this frame's median + delta_fever, so a pen that is uniformly warm
            does not put every pig above an absolute threshold.
        """
        frame_relative = float(np.median(corrected)) + self.cfg.delta_fever_c
        return min(self.cfg.absolute_fever_floor_c, frame_relative)

    @staticmethod
    def _local_maxima(field: np.ndarray, size: int = 5) -> np.ndarray:
        """Elementwise 5x5 max, numpy only — no scipy on the deployment target."""
        half = size // 2
        padded = np.pad(field, half, mode="edge")
        mx = np.full(field.shape, -np.inf)
        for dr in range(-half, half + 1):
            for dc in range(-half, half + 1):
                mx = np.maximum(mx, padded[half + dr:half + dr + H,
                                           half + dc:half + dc + W])
        return mx

    def _animal_peaks(self, corrected: np.ndarray,
                      contrast_c: float | None = None) -> list[tuple[int, int, float]]:
        """
        One entry per ANIMAL, as (row, col, core_temp).

        Counting animals by connected zone does not work: at the candidate
        threshold (frame median + 1.5 C) the Gaussian fringes of animals a few
        pixels apart merge, so a pen of five produced a single 271 px zone —
        measured, not hypothetical. `herd_min_animals` then saw one animal, the
        reference was never built, and the cross-sectional layer was dead code
        in every scenario.

        A local maximum of the field is one animal, merged or not: each animal
        contributes exactly one core, and fringes cannot be local maxima of
        their own blob. Peaks above frame median + animal_offset_c are animals;
        below that they are floor, wall or noise.

        `contrast_c` overrides that margin. The SHAPE test always applies; the
        caller can therefore ask for "hot regions that fall away in every
        direction" without also demanding that they stand animal_offset_c above
        the frame median.
        """
        med = float(np.median(corrected))
        thr = med + (self.cfg.animal_offset_c if contrast_c is None
                     else float(contrast_c))
        is_peak = (corrected >= self._local_maxima(corrected)) & \
                  (corrected >= thr) & self._roi

        rows, cols = np.nonzero(is_peak)
        cand = sorted(((int(r), int(c), float(corrected[r, c]))
                       for r, c in zip(rows, cols)
                       # A flat-topped maximum is an isothermal surface, not an
                       # animal: see peak_falloff_c.
                       if self._falls_away(corrected, int(r), int(c))),
                      key=lambda t: -t[2])
        # Plateaus and fringe shoulders yield several maxima per animal; keep
        # the brightest and suppress everything within one blob radius.
        keep: list[tuple[int, int, float]] = []
        for r, c, v in cand:
            if all((r - kr) ** 2 + (c - kc) ** 2 > 9 for kr, kc, _ in keep):
                keep.append((r, c, v))
        return keep

    def _shaped_peaks(self, field: np.ndarray, floor_c: float,
                      shape_field: Optional[np.ndarray] = None,
                      extra_radius: Optional[int] = None
                      ) -> list[tuple[int, int, float]]:
        """
        Local maxima at or above `floor_c` that fall away in every direction.

        `_animal_peaks` additionally demands a margin above the frame median,
        because it counts animals against the background. This scan has no
        such margin: it answers "where in this frame is there something hot
        AND shaped like an animal?", which is the question the pixel fallback
        has to ask when the frame's hottest pixel sits on a flat surface.

        `shape_field` is where the animal-shape test is applied. It defaults to
        `field`; the temporal path passes the CORRECTED temperature field,
        because "animal or flat surface" is a question about temperature
        geometry, not about the size of a deviation blob.

        `extra_radius` adds a SECOND, wider fall-off test that a peak may
        pass instead of the radius-2 one (see
        PipelineConfig.broad_core_radius_px for the measurement). It is used
        by the pixel fallback only; the animal census and the zone-level
        shape test keep the radius-2 test unchanged.

        The wide test runs on the MEDIAN-SMOOTHED shape field, exactly as the
        scene census runs its fall-off test on a smoothed field. That is what
        makes it a BROAD-core test rather than a noise test: on a noisy
        8x8 plateau a noise spike falls away by more than 0.4 C three pixels
        out, but the median-smoothed field has no spike to speak of and its
        drop is 0 C, so the spike is rejected. A real broad core survives the
        median, because the median keeps a core that covers three or more
        pixels.

        The wide test contributes its OWN candidate positions, taken from the
        smoothed field's peaks. It cannot be applied to the raw field's peak
        positions instead: measured on the 3x3 mound at 40.2 C on a 39.4 C
        floor, the raw 5x5 local maximum sat on the mound's SHOULDER in most
        frames (the raw peak moves with the noise), and at that position
        neither the radius-2 test nor the radius-3 test found a fall-off. The
        smoothed field's maximum is the mound's CORE in every frame, and the
        core drops 0.8 C three pixels out. So the core is found where the
        core actually is, not where the noise put the raw maximum.

        The radius-2 test still runs on the RAW field, so the round-1
        guarantee (a lone hot pixel is found and, at the emergency
        threshold, alarms) is untouched: the median erases a lone pixel, so
        a lone pixel can only come from the raw candidate set.

        The suppression radius is the same as in `_animal_peaks`, so one
        animal contributes one peak.
        """
        shape_src = field if shape_field is None else shape_field
        smooth_src = median3(shape_src) if extra_radius is not None else None
        is_peak = ((field >= self._local_maxima(field))
                   & self._roi & (field >= floor_c))
        rows, cols = np.nonzero(is_peak)
        cand = [(int(r), int(c), float(field[r, c]))
                for r, c in zip(rows, cols)
                if self._falls_away(shape_src, int(r), int(c))]
        if smooth_src is not None:
            s_peak = ((smooth_src >= self._local_maxima(smooth_src))
                      & self._roi & (smooth_src >= floor_c))
            s_rows, s_cols = np.nonzero(s_peak)
            for r, c in zip(s_rows, s_cols):
                rr, cc = int(r), int(c)
                # The candidate must be hot in the RAW field too: the
                # smoothed field is a shape aid, not the measurement.
                if float(field[rr, cc]) < floor_c:
                    continue
                if self._falls_away_at(smooth_src, rr, cc, extra_radius):
                    cand.append((rr, cc, float(field[rr, cc])))
        cand.sort(key=lambda t: -t[2])
        keep: list[tuple[int, int, float]] = []
        for r, c, v in cand:
            if all((r - kr) ** 2 + (c - kc) ** 2 > 9 for kr, kc, _ in keep):
                keep.append((r, c, v))
        return keep

    def _absolute_corroborated(self, r: int, c: int, peak_c: float,
                               ready: bool, deviation: np.ndarray,
                               herd_ref_c: float | None) -> bool:
        """
        Is an absolute hot pixel supported by something other than its own
        temperature?

        A 39.5 C wall and a 39.5 C pig are the same number in one frame, so
        an uncorroborated absolute reading is an inspectable hot spot, not a
        fever diagnosis. Corroboration is any ONE of:
          - the pixel is at or above the hyperthermia threshold;
          - the pixel has sustained a rise against its own baseline;
          - the pixel stands delta_fever_c above the herd reference.
        """
        return bool(
            peak_c >= self.proj["hyperthermia"]
            or (ready
                and int(self.streak[r, c]) >= self.cfg.sustain_frames
                and float(deviation[r, c]) >= self.cfg.delta_fever_c)
            or (herd_ref_c is not None
                and peak_c >= herd_ref_c + self.cfg.delta_fever_c))

    def _scene_census_peaks(self, corrected: np.ndarray) -> list[tuple[int, int, float]]:
        """
        Animal cores for the CAMERA-FAULT decision, on a smoothed field.

        The camera-fault rule must answer one question: "does this frame
        contain anything animal-shaped at all?". A raw-field contrast floor
        answered it wrongly in both directions:

          - too strict: an animal that stands less than delta_suspect_c above
            the frame median (a 40.2 C animal on a 39.4 C floor) was invisible,
            so the scene was declared saturated and the hyperthermia alarm was
            suppressed with CAMERA_FAULT;
          - too loose on noisy frames: a covered lens at 42 C produced
            single-pixel "cores" in the noise.

        A 3x3 median filter (median3) removes the second problem without
        causing the first: it erases isolated noise pixels but leaves a 3x3
        animal-shaped block unchanged at its centre. The contrast floor is
        then scene_contrast_c (0.5 C) above the SMOOTHED ROI median.

        Measured on the scenes that pin this rule (300 frames each): a
        covered lens at 42 C yields 0 cores at sigma=0.12/0.15/0.20; the
        40.2 C mound on the 39.4 C floor, the 40 C Gaussian on a 38 C
        background, the dense 20-animal pen and the plateau-with-mound scene
        all yield cores in every frame; the plateau alone yields none.

        The fall-off radius is scene_falloff_radius_px (3), not the radius-2
        test the animal census uses: on the smoothed field a broad Gaussian
        core is still ~0.3 C above its neighbours two pixels out, so the
        radius-2 test rejected it and misreported the frame as CAMERA_FAULT in
        202/300 noisy frames (sigma=0.12). Measured at radius 3 the same core
        is found in every noisy frame, while the plateau alone still yields
        zero cores in every frame.

        PROVENANCE: measured on SYNTHETIC scenes, not on a live pen.
        """
        smooth = median3(corrected)
        roi_vals = smooth[self._roi]
        med = float(np.median(roi_vals)) if roi_vals.size else 0.0
        thr = med + self.cfg.scene_contrast_c
        is_peak = ((smooth >= self._local_maxima(smooth))
                   & self._roi & (smooth >= thr))
        rows, cols = np.nonzero(is_peak)
        cand = sorted(((int(r), int(c), float(smooth[r, c]))
                       for r, c in zip(rows, cols)
                       if self._falls_away_at(smooth, int(r), int(c),
                                              self.cfg.scene_falloff_radius_px)),
                      key=lambda t: -t[2])
        keep: list[tuple[int, int, float]] = []
        for r, c, v in cand:
            if all((r - kr) ** 2 + (c - kc) ** 2 > 9 for kr, kc, _ in keep):
                keep.append((r, c, v))
        return keep

    def _falls_away(self, field: np.ndarray, r: int, c: int) -> bool:
        """
        True when the field is measurably cooler `falloff_radius_px` away on
        all four sides.

        An animal contributes a roughly Gaussian mound, so this is true at its
        core. A wall patch, a heat-lamp footprint or any other isothermal plate
        has neighbours at the same temperature inside its own extent, so this
        is false — which is exactly how a 39.5 C wall is kept out of the animal
        census and out of the herd reference.

        Frame edges are skipped rather than failed: there is no evidence either
        way, and rejecting every animal at the frame border would be worse.
        """
        return self._falls_away_at(field, r, c, self.cfg.falloff_radius_px)

    def _falls_away_at(self, field: np.ndarray, r: int, c: int,
                       radius: int) -> bool:
        """
        The fall-off shape test at an explicit radius.

        `_falls_away` is the radius-2 test the animal census and the zone
        classification depend on — its behaviour is unchanged. This variant
        exists for the scene census, which measures its cores on a median-
        smoothed field and therefore needs a wider radius to see the same
        animal (see PipelineConfig.scene_falloff_radius_px for the
        measurement that fixed the radius at 3).
        """
        v = float(field[r, c])
        for dr, dc in ((-radius, 0), (radius, 0), (0, -radius), (0, radius)):
            rr, cc = r + dr, c + dc
            if not (0 <= rr < H and 0 <= cc < W):
                continue
            if float(field[rr, cc]) > v - self.cfg.peak_falloff_c:
                return False
        return True

    def _hot_support(self, field: np.ndarray, r: int, c: int,
                     floor_c: float) -> bool:
        """
        Is the hot thing at (r, c) more than ONE pixel?

        A 32x24 frame sees a whole pen. One D110 pixel spans 17.9 x 12.8 cm
        at 2 m, so a single hot pixel of a 768-pixel frame is a defective
        sensor pixel far more often than it is a pig. A FEVER therefore needs
        spatial support: the peak plus at least one of its eight neighbours
        at or above the same floor.

        Measured on the scene that pinned this: ONE 38.5 C pixel on a 30 C
        background had a sustained 8.5 C rise against its own baseline, which
        is the corroboration the absolute branch asks for, so it was promoted
        to `pixel_floor` and raised a FEVER with alert 0x01 from a single
        pixel. Every one of its neighbours was 30 C, so it has no support and
        now stays an inspectable HOTSPOT with no alarm.

        The EMERGENCY threshold is the deliberate exception and is applied by
        the CALLER, not here: at or above the hyperthermia threshold a lone
        pixel still raises the flag, because
        TestHerdReferenceAndPixelGuarantees pins that guarantee end to end.
        The cost of that exception is that a defective sensor pixel at
        39.5 C or above raises the flag. That trade-off is deliberate and
        documented, not accidental.
        """
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                rr, cc = r + dr, c + dc
                if 0 <= rr < H and 0 <= cc < W \
                        and float(field[rr, cc]) >= floor_c:
                    return True
        return False

    def _local_hot_area(self, field: np.ndarray, r: int, c: int,
                        floor_c: float) -> int:
        """
        Size of the CONNECTED hot region (pixels at or above `floor_c`) that
        contains (r, c), counted inside the ROI.

        This is the locality test the camera-fault rule needs. A covered lens
        is hot EVERYWHERE, so its hot region is the whole ROI; a genuinely hot
        animal is a compact region. Measured over the 640-pixel ROI:

          2x2 block at 42 C on a 34 C background   -> 4 px   (0.6 %)
          lone 42 C pixel on a 34 C background     -> 1 px   (0.2 %)
          40 C Gaussian core on a 38 C background  -> 9 px   (1.4 %)
          covered lens at 42 C, sigma 0.12 -> 0.50 -> 640 px (100 %)

        The fall-off margin does NOT separate the families: the covered lens
        reaches a 3.27 C margin at sigma=0.50, more than the 2x2 block's
        8.00 C / the Gaussian's 4.71 C would suggest is a safe cut-off. The
        AREA does, by an order of magnitude on each side.
        """
        mask = (field >= floor_c) & self._roi
        if not bool(mask[r, c]):
            return 0
        lab = label_zones(mask)
        cid = int(lab[r, c])
        if cid <= 0:
            return 0
        return int(np.count_nonzero(lab == cid))

    def _herd_reference(self, peaks: list[tuple[int, int, float]]) -> float | None:
        """
        Median core temperature of the animals visible in this frame.

        "What a normal pig reads as, right now, at this ambient, from this
        distance" — the baseline that needs no history, so it is available on
        frame one.

        Returns None when fewer than herd_min_animals animals are found: with one
        animal there is nothing to compare against, and with two a single
        febrile pig moves the median halfway, halving its apparent excess to
        ~0.9 C and dropping it below the 1.5 C band. The caller then falls back
        to the temporal and absolute tests alone.
        """
        if len(peaks) < self.cfg.herd_min_animals:
            return None
        return float(np.median([v for _, _, v in peaks]))

    def _has_local_emergency_core(
            self, corrected: np.ndarray,
            abs_peaks: list[tuple[int, int, float]]) -> bool:
        """
        Is there a SHAPED emergency core that is LOCAL to the frame?

        The camera-fault rule must not mute a genuine emergency. Measured
        before the fix: a 2x2 block at 42 C on a 34 C background was reported
        as CAMERA_FAULT with zero flags, because the census runs on a 3x3
        MEDIAN-SMOOTHED field and the smoothing erases a 2x2 block, so the
        saturation rule fired and the alarm was suppressed.

        The exemption is deliberately narrow, and it is keyed on the SIZE of
        the hot region, not on the fall-off margin:

          - a covered lens is hot EVERYWHERE, so its hot region is the whole
            ROI (measured: 640 of 640 pixels at sigma=0.12, 0.20, 0.30 and
            0.50), and it must stay a CAMERA_FAULT;
          - a genuine hot animal is compact (measured: 4 px for the 2x2
            block, 1 px for a lone emergency pixel, 9 px for a 40 C Gaussian
            core on a 38 C background).

        The margin does NOT separate the families: the covered lens reaches a
        3.27 C margin at sigma=0.50, so a margin cut-off alone would let a
        blind camera through. The AREA separates them by an order of
        magnitude on each side (PipelineConfig.scene_fault_hot_area_max_frac).
        """
        roi_area = int(self._roi.sum())
        if roi_area <= 0:
            return False
        max_area = self.cfg.scene_fault_hot_area_max_frac * roi_area
        for (r, c, v) in abs_peaks:
            if v < self.proj["hyperthermia"]:
                continue
            area = self._local_hot_area(corrected, r, c,
                                        self.proj["hyperthermia"])
            if area <= max_area:
                return True
        return False

    def _classify(self, zone: dict, baseline_ready: bool,
                  herd_ref_c: float | None = None,
                  animal_like: bool = True,
                  shape_ok: bool = False) -> tuple[str, float]:
        peak = zone["peakC"]
        delta = zone["deltaC"] if zone["deltaC"] is not None else 0.0
        d_herd = zone.get("deltaHerdC")
        sustained = zone["streakFrames"] >= self.cfg.sustain_frames

        # Animal-shape evidence for THIS zone: a census core lies on it, or the
        # zone's own peak falls away in every direction. Without it a warm
        # surface that rises by the fever band is an isothermal plate, not a pig.
        shape_evidence = bool(animal_like or shape_ok)
        # Both relative layers need it: a plate the census excluded can still
        # sit 1.5 C above the herd median, and can warm against its own history.
        herd_ok = (d_herd is not None and d_herd >= self.cfg.delta_fever_c
                   and shape_evidence)
        temp_ok = bool(baseline_ready and delta >= self.cfg.delta_fever_c
                       and sustained and shape_evidence)
        abs_hot = peak >= self.cfg.absolute_fever_floor_c
        abs_hyper = peak >= self.proj["hyperthermia"]

        # Every signal that fired, not just the winning one. This is what makes
        # a verdict auditable after the fact: "FEVER" alone cannot distinguish
        # a corroborated call from a single-channel one.
        layers = []
        if abs_hyper:
            layers.append("absolute_hyperthermia")
        elif abs_hot:
            layers.append("absolute_floor")
        if herd_ok:
            layers.append("herd_relative")
        if temp_ok:
            layers.append("temporal_baseline")
        zone["layers"] = layers
        zone["animalLike"] = bool(animal_like)

        # A hot region with no animal-shape evidence cannot be attributed to
        # one. This is the 39.5 C sun-baked wall: real, hot, and not a pig. It
        # is reported as an unspecific hot spot for inspection — never as a fever.
        if abs_hot and not shape_evidence:
            zone["reason"] = "hot_surface"
            zone["corroboration"] = "none"
            return "HOTSPOT", 0.4

        if abs_hyper and (herd_ok or temp_ok):
            zone["reason"] = "absolute_hyperthermia_corroborated"
            zone["corroboration"] = "+".join(
                x for x in layers if x != "absolute_hyperthermia") or "absolute_only"
            return "HYPERTHERMIA", 1.0
        if abs_hyper:
            # Animal-shaped and at the measured plateau: an emergency does not
            # wait for a second opinion.
            zone["reason"] = "absolute_hyperthermia"
            zone["corroboration"] = "absolute_only"
            return "HYPERTHERMIA", 0.9
        if abs_hot and (herd_ok or temp_ok):
            # Corroborated: the zone is above the measured skin fever floor AND
            # either hotter than identified pennates or hotter than its own
            # recent history. That is a fever, not merely a warm reading.
            zone["reason"] = "absolute_floor_corroborated"
            zone["corroboration"] = "+".join(
                x for x in layers if x != "absolute_floor") or "absolute_only"
            return "FEVER", 0.95
        if abs_hot:
            # Temperature alone. A 39.5 C wall and a 39.5 C pig are the same
            # number in one frame, so this is a finding, not a diagnosis.
            zone["reason"] = "absolute_uncorroborated"
            zone["corroboration"] = "absolute_only"
            return "HOTSPOT", 0.5
        # Cross-sectional test: hot relative to the pennates, same frame.
        # No lag, no reliance on a stable reference region, no warm-up needed.
        if herd_ok:
            excess = d_herd - self.cfg.delta_fever_c
            zone["reason"] = "herd_relative"
            zone["corroboration"] = "herd_relative"
            return "FEVER", round(min(0.99, 0.55 + 0.1 * excess), 3)

        # Temporal test: hot relative to this pixel's own history. Catches the
        # whole herd rising together, which the cross-sectional test cannot see.
        # The animal-shape requirement applies here independently of the
        # absolute floor: a flat-topped region that warmed up by 1.5 C is a
        # surface, and it must not become a fever on the strength of its own
        # history alone.
        if not baseline_ready:
            zone["reason"] = "warmup"
            return "WARMUP", 0.0
        if temp_ok:
            span = self.cfg.delta_fever_c - self.cfg.delta_suspect_c
            base = min(1.0, (delta - self.cfg.delta_suspect_c) / max(span, 1e-6))
            area_factor = min(1.0, zone["areaPx"] / 12.0)
            zone["reason"] = "temporal_baseline"
            zone["corroboration"] = "temporal_baseline"
            return "FEVER", round(0.6 * base + 0.4 * area_factor, 3)
        if d_herd is not None and d_herd >= self.cfg.delta_suspect_c:
            zone["reason"] = "suspect_herd"
            return "SUSPECT", round(min(0.7, 0.4 + 0.1 * d_herd), 3)
        if delta >= self.cfg.delta_suspect_c:
            zone["reason"] = "suspect_temporal"
            return "SUSPECT", round(min(0.6, 0.3 + 0.1 * zone["streakFrames"]), 3)
        if self.proj["normal_min"] <= peak <= self.proj["normal_max"]:
            zone["reason"] = "normal_band"
            return "NORMAL", 1.0
        zone["reason"] = "out_of_band"
        return "UNKNOWN", 0.0

    # -- public -------------------------------------------------------------
    def update(self, frame_c: Sequence[float] | np.ndarray,
               t_s: float = 0.0,
               ambient_c: float = 25.0,
               humidity_c: float | None = None,
               thi_c: float | None = None) -> dict:
        """
        One pipeline tick. `frame_c` may be a 768 list (the format the rest of
        thermal-pi uses) or a (24, 32) array.

        `humidity_c` (SHT45 RH %) and `thi_c` (Temperature-Humidity Index) are
        carried through for Jia et al. (2020): humidity must be modelled
        alongside ambient, or a humid tropical pen reads every pig as feverish.
        They are recorded on the payload for the research audit trail and used
        to annotate (not override) the verdict — the zone logic stays the
        authority, but a high-THI frame is flagged as heat-stress-confounded.
        """
        arr = np.asarray(frame_c, dtype=np.float64).reshape(H, W)

        corrected, drift_info = self.drift.update(arr, t_s)
        t_refl_c = float(ambient_c) - self.cfg.ta_shift_c

        base = self.baseline.baseline()
        ready = self.baseline.ready
        deviation = (corrected - base) if base is not None else np.zeros((H, W))

        # The current frame is scored against the baseline that EXCLUDES it (so a
        # frame cannot vote its own hot pixel into the background) and only then
        # joins the window. Omitting this line silently disables the entire
        # baseline-relative path: no zone is ever compared with its own history
        # and every verdict falls back to the absolute test. Guarded by
        # test_baseline_is_actually_fed.
        self.baseline.push(corrected)

        # Sustained-deviation accumulator. Spatial and ID-free, so it survives
        # zones splitting and merging between frames.
        hot_now = deviation >= self.cfg.delta_suspect_c
        self.streak = np.where(hot_now, self.streak + 1, 0).astype(np.int32)

        # Candidates come from two fields, each covering the other's blind spot:
        #   absolute  — obvious fever must be visible on frame ONE, before any
        #               baseline exists. Threshold = the lower of the clinical
        #               fever floor and (frame median + delta_fever), so it stays
        #               meaningful in a pen that is uniformly hot or uniformy cool.
        #   deviation — sees a 1-2 C anomaly that the absolute scale hides.
        zones = extract_zones(
            corrected, self._candidate_threshold(corrected), baseline=base,
            roi=self._roi, min_area_px=self.cfg.min_area_px,
            max_area_px=self.cfg.max_area_px, distance_m=self.cfg.distance_m,
            hfov_deg=self.cfg.hfov_deg, vfov_deg=self.cfg.vfov_deg,
            streak_map=self.streak)

        herd_ref_c: float | None = None
        peaks: list[tuple[int, int, float]] = []
        if ready:
            for z in extract_zones(
                    deviation, self.cfg.delta_suspect_c, baseline=None,
                    roi=self._roi, min_area_px=self.cfg.min_area_px,
                    max_area_px=self.cfg.max_area_px, distance_m=self.cfg.distance_m,
                    hfov_deg=self.cfg.hfov_deg, vfov_deg=self.cfg.vfov_deg,
                    streak_map=self.streak):
                z = dict(z)
                # On the deviation field "peakC" is a delta; restore the real
                # absolute temperature and record the delta explicitly.
                z["deltaC"] = round(z["peakC"], 4)
                z["peakC"] = round(float(base[z["peakRow"], z["peakCol"]]) + z["deltaC"], 4)
                z["topKMeanC"] = round(z["peakC"] - (z["deltaC"] - z["topKMeanC"]), 4)
                # A deviation blob that is not animal-warm is the environment
                # moving (ambient swing, draught), not a pig heating up.
                if z["peakC"] < self.cfg.animal_floor_c:
                    continue
                if not any(abs(z["peakRow"] - o["peakRow"]) <= 1 and
                           abs(z["peakCol"] - o["peakCol"]) <= 1 for o in zones):
                    zones.append(z)
            zones.sort(key=lambda z: z["peakC"], reverse=True)
            for i, z in enumerate(zones):
                z["zoneId"] = i

        # The census needs no history: report it during warm-up too, and build
        # the cross-sectional reference from it. The herd layer is documented as
        # available on frame one, so it must not wait for the baseline to warm
        # up — otherwise a 38.2 C animal in a 35 C herd reads HOTSPOT on frame
        # one and only becomes FEVER once the baseline is ready.
        #
        # Cross-sectional reference: the median CORE temperature of the
        # animals in this frame — the median of the per-animal peaks, NOT
        # the median of all animal-like pixels. A blob's Gaussian fringe
        # drags a pixel-median ~2.5 C below the animals' cores, which makes
        # every healthy animal look "1.5 C above the herd" and alarms on
        # every frame (measured: 90/90 false alarms in a healthy pen).
        # Anchored on local maxima, not zones, because a pen of five merges
        # into one zone and the reference would never form.
        peaks = self._animal_peaks(corrected)
        herd_ref_c = self._herd_reference(peaks)
        for z in zones:
            z["deltaHerdC"] = (None if herd_ref_c is None
                               else round(z["peakC"] - herd_ref_c, 4))
            # A zone inherits "this is an animal" only from a census peak on it:
            # that is the only place the shape test (falls away in every
            # direction) has been applied.
            animal_like = any(
                abs(z["peakRow"] - r) <= 2 and abs(z["peakCol"] - c) <= 2
                for r, c, _ in peaks)
            # The same shape test applied at the zone's OWN peak. The census
            # peak is the stronger evidence when it is there; this covers the
            # animal that the census missed because it stood less than
            # animal_offset_c above the frame median.
            shape_ok = self._falls_away(corrected, int(z["peakRow"]),
                                        int(z["peakCol"]))
            verdict, conf = self._classify(z, ready, herd_ref_c, animal_like,
                                           shape_ok)
            z["classification"] = verdict
            z["confidence"] = conf

        alerting = [z for z in zones
                    if z["classification"] in ("FEVER", "HYPERTHERMIA")]
        suspect = [z for z in zones if z["classification"] == "SUSPECT"]
        hotspots = [z for z in zones if z["classification"] == "HOTSPOT"]

        # --- pixel-level guarantees -------------------------------------------
        # Every test above runs on ZONES, and zones are filtered by geometry:
        # extract_zones drops any component above max_area_px, so a pen whose
        # animals all merge into one big cluster (or a camera looking at a warm
        # wall) produces NO zones and therefore no verdict at all — the alarm
        # goes silent exactly when the scene is most abnormal. These two tests
        # read the raw field, so no geometry threshold can suppress them.
        roi_vals = np.where(self._roi, corrected, -np.inf)
        pr, pc = np.unravel_index(int(np.argmax(roi_vals)), (H, W))
        roi_peak_c = float(corrected[pr, pc])

        # The shaped-peak scan is read by three decisions below: the
        # camera-fault exemption, the always-run emergency pass and the
        # corroborated pass. It depends only on the corrected field, so it is
        # computed ONCE here.
        abs_peaks = self._shaped_peaks(
            corrected,
            self.cfg.absolute_fever_floor_c,
            extra_radius=self.cfg.broad_core_radius_px)

        # Scene-level sanity, before any fever reasoning: most of a frame is
        # background (floor, wall, air) and must read far below animal tissue.
        # If the MEDIAN pixel is animal-warm AND the animal census found no
        # core, the sensor is not looking at a pen — a covered lens, or a heat
        # source filling the field. Reporting that as a fever is how a blind
        # camera looks like a sick herd.
        #
        # The census test is the discriminator, not the median alone: a
        # densely stocked pen legitimately raises the median to animal
        # temperature (measured: a 20-animal pen put the ROI median at 29 C
        # with 9 census cores; a covered lens at 42 C put it at 42 C with 0).
        # A blind or covered field has no shape that falls away in every
        # direction, so the census is empty; a packed pen still has cores.
        # Median-only would therefore silence the alarm in exactly the dense
        # pen where an animal alarm matters most.
        #
        # The census used HERE asks a different question from the animal
        # census above: not "how many animals, and how warm is the herd" but
        # "is there ANY animal-shaped core in this frame". A warm floor
        # lifts the whole frame, so the contrast floor has to be measured
        # against the frame's own background and the sensor noise has to be
        # removed first — otherwise a 40.2 C animal on a 39.4 C floor is
        # invisible to the census and the frame is called a camera fault
        # with the alarm muted. See _scene_census_peaks for the measurement.
        roi_med_c = (float(np.median(corrected[self._roi]))
                     if bool(self._roi.any()) else None)
        scene_fault = None
        if roi_med_c is not None and roi_med_c >= self.cfg.animal_floor_c:
            if not self._scene_census_peaks(corrected):
                # A camera fault must not mute a genuine emergency: the
                # census runs on a smoothed field and cannot see a small
                # core, so a 2x2 block at 42 C on a 34 C background was
                # reported as CAMERA_FAULT with zero flags. The exemption is
                # granted only for a LOCAL hot core (see
                # _has_local_emergency_core); a covered lens stays a fault.
                if not self._has_local_emergency_core(corrected, abs_peaks):
                    scene_fault = "scene_saturated"

        dev_vals = np.where(self._roi, deviation, -np.inf)
        dr, dc = np.unravel_index(int(np.argmax(dev_vals)), (H, W))
        dev_peak_c = float(deviation[dr, dc])
        dev_area_px = 0
        pixel_reason = None
        pixel_peak_rc: Optional[tuple[int, int]] = None
        emergency_rc: Optional[tuple[int, int]] = None

        # --- emergency pass: ALWAYS runs -------------------------------------
        # An EMERGENCY reading must never be masked by another zone's alarm.
        # The scan used to be skipped whenever a zone had already alerted, so a
        # febrile animal (FEVER) beside an isolated 42 C pixel reported FEVER
        # with flags 0x01 and the 42 C reading was lost. Measured on that
        # scene: the shaped scan accepted (12,28,42.0) while the frame
        # reported FEVER.
        #
        # The emergency threshold is the deliberate exception to the spatial
        # support rule: a lone pixel at or above the hyperthermia threshold
        # still raises the flag (see _hot_support and
        # TestPixelPathShapeEvidence).
        #
        # A camera fault still wins: a covered lens at 42 C is not an animal.
        if scene_fault is None:
            for (sr, sc, sv) in abs_peaks:
                if sv >= self.proj["hyperthermia"]:
                    emergency_rc = (sr, sc)
                    break
        if emergency_rc is not None:
            pixel_reason = "pixel_floor"
            pixel_peak_rc = emergency_rc

        if not alerting and scene_fault is None and pixel_reason is None:
            # The frame's hottest pixel is not always the animal: a wall, a
            # heat-lamp footprint or a warm plate can be hotter than the pig
            # standing beside it. Reading only the ROI argmax therefore hid
            # the animal completely — the shape test failed on the plate and
            # the pipeline reported no alert at all.
            #
            # So the scan below looks at every SHAPED peak: local maxima whose
            # surroundings fall away in every direction. The shape test is the
            # same one the census applies, applied to the corrected
            # temperature field, so the round-1 guarantee still holds — an
            # isolated hot pixel has no shape and cannot raise an alarm.
            # (abs_peaks was computed above, before the camera-fault rule.)
            #
            # The broad-core radius is accepted as well: a 40 C animal core on
            # a 38 C background peaked only 0.3985 C above its neighbours two
            # pixels out, just under the 0.4 C the radius-2 test demands, so
            # the fallback found no peak at all and the frame was reported
            # NORMAL with zero alerts while the scene census had already
            # recognised the very same core. At radius 3 that core measures a
            # 0.7869 C drop and is accepted; an isothermal plateau still has
            # neighbours at the SAME temperature three pixels out, so it is
            # still rejected.
            # Absolute, so no locality question — but absolute value alone
            # still cannot say the hot thing is an animal. This test exists
            # for the pen whose animals all merge into one oversize cluster
            # (which extract_zones drops), and in that case the pixel has
            # corroboration available: a sustained rise, or a gap to the
            # herd reference. Without either, it is an unspecific hot spot.
            #
            # A FEVER also needs SPATIAL SUPPORT: the hot thing has to be
            # more than one pixel. One 38.5 C pixel on a 30 C background had
            # a sustained 8.5 C rise against its own baseline and was
            # promoted to `pixel_floor`, raising a FEVER with alert 0x01
            # from a single pixel of a 768-pixel frame. A single pixel of a
            # pen-sized frame is a sensor artefact far more often than it is
            # a pig, so the sub-emergency branches now require a hot
            # neighbour. The emergency threshold is the deliberate exception:
            # at or above the hyperthermia threshold a lone pixel still
            # raises the flag (see _hot_support and
            # TestPixelPathShapeEvidence).
            for (sr, sc, sv) in abs_peaks:
                emergency = bool(sv >= self.proj["hyperthermia"])
                supported = self._hot_support(corrected, sr, sc,
                                              self.cfg.absolute_fever_floor_c)
                corroborated = bool(
                    emergency
                    or (supported
                        and ready
                        and int(self.streak[sr, sc]) >= self.cfg.sustain_frames
                        and float(deviation[sr, sc]) >= self.cfg.delta_fever_c)
                    or (supported
                        and herd_ref_c is not None
                        and sv >= herd_ref_c + self.cfg.delta_fever_c))
                if corroborated:
                    pixel_reason = "pixel_floor"
                    pixel_peak_rc = (sr, sc)
                    break
            if pixel_reason is None and abs_peaks:
                # No corroborated peak anywhere in the frame. The hottest
                # SHAPED peak is then reported as an unspecific hot spot for
                # inspection, never as an alarm. A 39.5 C wall and a 39.5 C
                # pig are the same number in one frame.
                #
                # The fallback used to re-test the ROI ARGMAX with the raw
                # radius-2 test, which threw away a broad core the radius-3
                # test had already accepted: on a 5x5 patch at 38.8 C with a
                # 39 C centre the radius-2 neighbours are still on the patch,
                # 0.2 C cooler, so the frame was reported NORMAL with no zones
                # at all. The shaped scan has already done the shape test —
                # including the broad-core variant — so its highest accepted
                # entry is reused instead of testing a different peak a
                # second way.
                sr, sc, sv = abs_peaks[0]
                pixel_reason = "pixel_hotspot"
                pixel_peak_rc = (sr, sc)
            if pixel_reason is None and ready:
                # Temporal branch: the pixel is warm enough to be an animal,
                # and the blob it sits in is the size of an animal. A drift
                # correction or an ambient swing ramps every surface at once,
                # so its deviation blob covers the frame; a fever covers a pig.
                # Rejecting the oversize blob is what keeps this test from
                # being a frame-wide-bias detector.
                #
                # The animal-shape test applies here too, exactly as it does
                # on the absolute path above: a sustained 1.5 C rise on a
                # flat-topped 8x8 square at 38 C is an isothermal plate that
                # got warmer, not a pig with a fever. Without this test the
                # temporal path is a shape-blind detector.
                #
                # The scan is over SHAPED deviation peaks, not over the single
                # deviation argmax, for the same reason as above: the largest
                # deviation can sit on a flat surface while the animal's
                # deviation is the one that is worth reading.
                dev_peaks = self._shaped_peaks(deviation,
                                               self.cfg.delta_fever_c,
                                               shape_field=corrected)
                for (sr, sc, _sv) in dev_peaks:
                    if (int(self.streak[sr, sc]) < self.cfg.sustain_frames
                            or float(corrected[sr, sc]) < self.cfg.animal_floor_c):
                        continue
                    lab = label_zones((deviation >= self.cfg.delta_fever_c)
                                      & self._roi)
                    cid = int(lab[sr, sc])
                    area = int(np.count_nonzero(lab == cid)) if cid > 0 else 0
                    if self.cfg.min_area_px <= area <= self.cfg.max_area_px:
                        pixel_reason = "pixel_temporal"
                        pixel_peak_rc = (sr, sc)
                        dev_area_px = area
                        break
        if pixel_reason:
            px_r, px_c = pixel_peak_rc if pixel_peak_rc is not None else (pr, pc)
            if pixel_reason == "pixel_hotspot":
                # One hot spot, one zone: if extract_zones already reported a
                # zone for this peak, reuse it instead of adding a second
                # record with the same zoneId — two records for one hot spot
                # inflate zoneCount and make hottestZoneId ambiguous.
                existing = next((z for z in zones
                                 if z["classification"] == "HOTSPOT"
                                 and abs(z["peakRow"] - px_r) <= 1
                                 and abs(z["peakCol"] - px_c) <= 1), None)
                if existing is None:
                    pixel_zone = self._pixel_zone(
                        (px_r, px_c), corrected, base, self.streak, pixel_reason)
                    pixel_zone["classification"] = "HOTSPOT"
                    pixel_zone["confidence"] = 0.4
                    pixel_zone["animalLike"] = True
                    pixel_zone["corroboration"] = "absolute_only"
                    pixel_zone["layers"] = ["absolute_floor"]
                    # A zone id must be unique across the payload.
                    pixel_zone["zoneId"] = max(
                        (z["zoneId"] for z in zones), default=-1) + 1
                    hotspots = [pixel_zone] + hotspots
                    zones = [pixel_zone] + zones
                else:
                    existing["reason"] = "pixel_hotspot"
                    existing["corroboration"] = "absolute_only"
                    existing["layers"] = ["absolute_floor"]
            else:
                pixel_zone = self._pixel_zone(
                    (px_r, px_c), corrected, base, self.streak, pixel_reason)
                pixel_zone["zoneId"] = max(
                    (z["zoneId"] for z in zones), default=-1) + 1
                zones = [pixel_zone] + zones
                # APPEND, never replace: the emergency pass runs even when a
                # zone has already alerted, so a FEVER zone and an emergency
                # pixel can coexist in one frame. The final verdict picks the
                # worst by peak temperature, so the emergency wins.
                alerting = [pixel_zone] + alerting

        if scene_fault is not None:
            worst = None
            verdict, flags = "CAMERA_FAULT", 0
        elif alerting:
            worst = max(alerting, key=lambda z: z["peakC"])
            verdict, flags = worst["classification"], 0x01
            if worst["classification"] == "HYPERTHERMIA":
                flags |= 0x02
        elif hotspots:
            # Hot, but cannot be attributed to an animal. Deliberately NOT an
            # alarm: it says "something warm is in the field", which is true of
            # a febrile pig and of a sun-baked wall alike.
            worst = max(hotspots, key=lambda z: z["peakC"])
            verdict, flags = "HOTSPOT", 0
        elif suspect:
            worst = max(suspect, key=lambda z: z["peakC"])
            verdict, flags = "SUSPECT", 0
        else:
            worst = zones[0] if zones else None
            verdict, flags = ("NORMAL" if ready else "WARMUP"), 0

        self.samples += 1
        hot = float(corrected.max())
        mn = float(corrected.min())
        candidate_px = int(((corrected >= self._candidate_threshold(corrected))
                            & self._roi).sum())
        zoned_px = int(sum(z["areaPx"] for z in zones))
        payload = {
            # --- mirror thermal_publish.py's existing keys exactly -----------
            "temperature": round(float(corrected.mean()), 2),
            "center": round(float(worst["peakC"]) if worst else hot, 2),
            "hotspot": round(float(worst["topKMeanC"]) if worst else hot, 2),
            "max": round(hot, 2),
            "min": round(mn, 2),
            "ambient": round(float(ambient_c), 2),
            "humidity": (round(float(humidity_c), 1)
                         if humidity_c is not None else None),
            "thi": (round(float(thi_c), 1)
                    if thi_c is not None else None),
            "status": verdict,
            "alerts": flags,
            "verdict": verdict,
            # --- Jia et al. heat-stress confound -----------------------------
            # A high THI means the whole pen is heat-stressed, not one pig
            # feverish: an absolute fever flag is then a confound, not a
            # diagnosis. Annotated (never overridden) so the research audit
            # can separate true fever from a hot day. See fever-pipeline notes.
            "heatStressCon": (thi_c >= 78.0
                              if thi_c is not None else None),
            # --- new, additive ----------------------------------------------
            "zoneCount": len(zones),
            "zones": zones,
            "hottestZoneId": worst["zoneId"] if worst else None,
            "baselineReady": bool(ready),
            "baselineFrames": self.baseline.frames_seen,
            "herdRefC": (None if herd_ref_c is None else round(herd_ref_c, 3)),
            "driftBiasC": drift_info.get("driftBiasC", 0.0),
            "driftMode": drift_info.get("driftMode", "off"),
            "driftAbsorbedC": drift_info.get("refRawBiasC", 0.0),
            "refMedianC": drift_info.get("refMedianC"),
            "reflectedTempC": round(t_refl_c, 2),
            "emissivityOwner": "driver (mlx_reader.dev.emissivity)",
            "doubleCorrectionGuard": True,
            # --- observability: is the geometry layer throwing data away? -----
            "roiPeakC": round(roi_peak_c, 2),
            "roiPeakRow": int(pr),
            "roiPeakCol": int(pc),
            "animalCount": len(peaks),
            "sceneMedianC": (None if roi_med_c is None else round(roi_med_c, 2)),
            "sensorFault": scene_fault,
            "hotspotZones": [{"zoneId": z["zoneId"], "peakC": z["peakC"],
                              "peakRow": z["peakRow"], "peakCol": z["peakCol"],
                              "reason": z["reason"]} for z in hotspots],
            "candidatePx": candidate_px,
            "zonedPx": zoned_px,
            "devBlobPx": dev_area_px,
            "devPeakC": round(dev_peak_c, 2),
            # < 1.0 means zones represent less of the hot scene than the field
            # says is there: merging, min_area_px, or an oversize drop.
            "pixelCoverage": (round(min(1.0, zoned_px / candidate_px), 3)
                              if candidate_px else None),
        }
        if drift_info.get("calibProgress"):
            payload["driftCalibProgress"] = drift_info["calibProgress"]
        return payload

    def _pixel_zone(self, rc: tuple[int, int], corrected: np.ndarray,
                    base: Optional[np.ndarray], streak: np.ndarray,
                    reason: str) -> dict:
        """
        A zone-shaped record for an alarm raised on a single pixel, so the
        payload schema does not fork and the app can still point at a location.
        Scored on the 3x3 neighbourhood: the configured D110 spans 17.9 x 12.8
        cm per pixel at 2 m, so one pixel is not a robust sample of an animal,
        but the neighbourhood's mean is.
        """
        r, c = rc
        r0, r1 = max(0, r - 1), min(H, r + 2)
        c0, c1 = max(0, c - 1), min(W, c + 2)
        patch = corrected[r0:r1, c0:c1]
        peak = float(corrected[r, c])
        delta = (None if base is None else round(peak - float(base[r, c]), 4))
        # A pixel at or above the hyperthermia threshold is an emergency, not
        # a fever: the zone's classification has to carry that, because the
        # caller derives the alert flags (0x03 = fever + hyperthermia) from
        # the classification of the worst alerting zone.
        hyper = peak >= self.proj["hyperthermia"]
        return {
            "areaPx": int(patch.size), "zoneId": 0,
            "centroidRow": float(r), "centroidCol": float(c),
            "peakRow": int(r), "peakCol": int(c),
            "peakC": round(peak, 4), "topKMeanC": round(float(patch.mean()), 4),
            "meanC": round(float(patch.mean()), 4), "deltaC": delta,
            "streakFrames": int(streak[r, c]), "deltaHerdC": None,
            "spanWidthCm": round(pixel_footprint_m(
                self.cfg.distance_m, self.cfg.hfov_deg, self.cfg.vfov_deg)[0]
                * 100.0, 2),
            "spanHeightCm": round(pixel_footprint_m(
                self.cfg.distance_m, self.cfg.hfov_deg, self.cfg.vfov_deg)[1]
                * 100.0, 2),
            "classification": ("HYPERTHERMIA" if hyper else "FEVER"),
            "confidence": 1.0 if hyper else 0.9, "reason": reason,
        }

    # -- diagnostics ---------------------------------------------------------
    def fit_settling(self) -> ShutterSettlingModel:
        """Fit the self-heating model to the drift series seen so far."""
        if len(self.drift.history) >= 4:
            t = [h[0] for h in self.drift.history]
            d = [h[1] for h in self.drift.history]
            self.settling.fit(t, d)
        return self.settling


# =============================================================================
# 5. Backwards-compatible summary for the existing publish path
# =============================================================================
def to_telemetry_payload(payload: dict, device_id: str, pig_id: str = "unassigned",
                         timestamp_ms: Optional[int] = None) -> dict:
    """
    Wrap a ZoneFeverPipeline result in the exact shape thermal_publish.py sends,
    keeping every legacy field and appending the zone fields under stable names.
    """
    ts = int(time.time() * 1000) if timestamp_ms is None else int(timestamp_ms)
    return {
        "deviceId": device_id,
        "timestamp": ts,
        "pigId": pig_id,
        "bodyTemp": payload["center"],
        "temperature": payload["temperature"],
        "center": payload["center"],
        "hotspot": payload["hotspot"],
        "max": payload["max"],
        "min": payload["min"],
        "ambient": payload["ambient"],
        "status": payload["status"],
        "alerts": payload["alerts"],
        "verdict": payload["verdict"],
        # additive
        "zoneCount": payload["zoneCount"],
        "hottestZoneId": payload["hottestZoneId"],
        "zones": payload["zones"],
        "baselineReady": payload["baselineReady"],
        "driftBiasC": payload["driftBiasC"],
        "reflectedTempC": payload["reflectedTempC"],
    }
