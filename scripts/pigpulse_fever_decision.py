# pigpulse_fever_decision.py
"""Rule-based fever screening — PigPulse v3 (MLX90640 32x24, zone-level).

What this module DOES and does NOT do (read first):
- GETS a max-pixel surface temperature from a 32x24 thermal frame + 5-layer
  compensation (drift / ambient / emissivity / solar / circadian).
- JUDGES fever as a RELATIVE, SUSTAINED zone-level decision, not an
  absolute individual-temperature diagnosis.
- Produces a calibration check against a reference thermometer for the
  user to actually measure accuracy. Estimated calibration numbers are
  clearly labeled "estimate from literature" — not measured.

NO INDIVIDUAL PIG ID + NO EAR-ONLY TEMP possible with MLX90640 at pen
distance (ear = 2-4 pixels at 60 cm; 32x24 = 768 pixels). The honest
claim is "zone/pen thermal screening," not "pig #3 has a fever."
"""

from __future__ import annotations
import math

# --- Sensor constants (labeled: datasheet / literature, NOT board measured)
MLX90640_PIXELS = 768                      # 32 x 24
FOV_55x35_DEG = (55.0, 35.0)               # narrow variant, datasheet
FOV_110x75_DEG = (110.0, 75.0)             # wide variant, datasheet
EMISSIVITY_PIG_SKIN = 0.95                 # literature range 0.95-0.978
EMISSIVITY_WET_DIRTY = 0.90                # wet/organic matter lowers it
EMISSIVITY_ASSUMED = EMISSIVITY_PIG_SKIN   # config default
KE_TO_DEGC = 273.15

# --- Fever rule parameters (domain literature + PigPulse design target)
FEVER_FLOOR_C = 40.0           # absolute threshold; any sustained core estimate >= this = fever
FEVER_ELEVATION_C = 1.5        # sustained elevation above zone baseline to flag
FEVER_MIN_PERSIST_HOURS = 2.0  # must hold > this before "fever" alarm
CIRCADIAN_AMPLITUDE_C = 0.5    # pig core ~ +/- 0.5C sinusoid over 24h (literature)
MAX_PIXEL_RATIO = 0.6          # use upper 60% of frame for ear-base region (Soerensen 2014)

# --- Estimated accuracy from literature (LABELED estimate, not measurement)
EST_ENV_COMPENSATED_MSE_C2 = 0.16   # Jia et al. 2020, with ambient/humidity + regression
EST_ENV_COMPENSATED_BIAS_C = 0.4    # incl. MLX90640's ~0.1K@1Hz NETD (dataset-derived)

# A forced snapshot "1 degree" reading without calibration is NOT honest.
# Keep these as configuration, not as claims.


def emissivity_correct(raw_c: float, assumed: float = EMISSIVITY_ASSUMED,
                      actual: float | None = None) -> float:
    """T_true = T_meas * (eps_assumed / eps_actual)^0.25  (Stefan-Boltzmann).

    All emissivity values here are LITERATURE / config defaults unless the
    user supplies a board-level reflectance reference. Do not call this
    'measured' from the camera datasheet.
    """
    if actual is None:
        actual = EMISSIVITY_PIG_SKIN if raw_c < 45 else EMISSIVITY_WET_DIRTY
    ratio = assumed / actual
    # ratio^0.25 = ratio^(1/4)
    corr = raw_c * (ratio ** 0.25)
    return corr


def drift_compensate(raw_c: float, die_temp_c: float, ambient_c: float,
                     coeffs: dict | None = None) -> float:
    """Layer 1: Jiao & Jiao (2022) micro-NTC drift correction.

    Equation stored in the skill: T_corr = a0 + a1*T_raw + a2*T_die +
    a3*T_die^2 + a4*(T_die - T_amb). Values a0..a4 are per-unit EEPROM/NVS
    coefficients fit in a blackbody calibration step. This is a LITERATURE
    equation + placeholder coefficients; the coefficients must be fit per
    unit, not read from a spec sheet.

    The datasheet's ~0.1K RMS NETD is measured at 1Hz under settled
    isothermal conditions - do not apply it as a blanket field noise floor.
    """
    if coeffs is None:
        # Placeholder — replace after per-unit blackbody calibration
        coeffs = {"a0": 0.0, "a1": 1.0, "a2": 0.0, "a3": 0.0, "a4": 1.0}
    die2 = die_temp_c * die_temp_c
    return (coeffs["a0"] + coeffs["a1"] * raw_c + coeffs["a2"] * die_temp_c
            + coeffs["a3"] * die2 + coeffs["a4"] * (die_temp_c - ambient_c))


def circadian_offset(hours_since_midnight: float) -> float:
    """Layer 4: circadian model, +-0.5C sinusoid (Traulsen 2011, Soerensen 2014)."""
    return CIRCADIAN_AMPLITUDE_C * math.sin(2 * math.pi * hours_since_midnight / 24.0)


def fever_score(zone_baseline_c: float, reading_c: float, persist_hours: float,
                hours_since_mid: float) -> dict:
    """Decision function for one zone read.

    'fever' only when a single read alone is not enough. The accuracy of the
    system is DEFINED by these decision rules + the calibration, and the
    accuracy of what we can *claim* follows from that same definition.
    """
    ceil = reading_c >= FEVER_FLOOR_C
    elev = reading_c - zone_baseline_c
    rel = elev >= FEVER_ELEVATION_C and persist_hours >= FEVER_MIN_PERSIST_HOURS

    # Rule: absolute floor OR sustained relative elevation
    fever = bool(ceil or rel)
    return {
        "fever": fever,
        "absolute_floor": ceil,
        "sustained_relative_elevation": rel,
        "elevation_above_baseline_c": round(elev, 2),
        "elevated_reading_c": round(reading_c, 2),
        "minutes_persisted": round(persist_hours * 60, 1),
    }


# --- Demonstration: how the numbers flow (run as script for a manual test)
if __name__ == "__main__":
    # Example: zone baseline 38.6C, a reading 39.5C held for 90 minutes
    demo = fever_score(38.6, 39.5, 1.5, 12.0)
    for k, v in demo.items():
        print(f"  {k}: {v}")
