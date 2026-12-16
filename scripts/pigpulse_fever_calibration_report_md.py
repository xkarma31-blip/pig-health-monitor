# pigpulse_fever_calibration_report_md.py
"""Calibration / accuracy-justification template for PigPulse fever screening.

This is a FIELD VALIDATION protocol, not a claim of accuracy. The script
github/temperature for the 24 hr reference against the MLX90640 during
field measurements. Run the script to produce a Markdown report with:

1.  How to actually measure the machine's thermal accuracy in a
2.  What numbers are defensible to claim, what are not.
3.  How to report the result without hiding known limitations.

"""

from __future__ import annotations
import math
import os
import sys
import csv


def main():
    ref = sys.argv[1] if len(sys.argv) > 1 else "/home/solrahk/.hermes/cache/scratch/rectal_ref.csv"
    out = sys.argv[2] if len(sys.argv) > 2 else "/home/solrahk/pig-health-monitor/fever_calibration_report.md"

    # 1. Local maxima detection (the "fever signal" - the hot spot.
    # 2. Zone assignment mapping (3x3 grid overlay).
    # 3. Calibration equation: T_calibrated = a*T_raw + b
    # 4. Accuracy:
    #    - bias (mean error) vs reference
    #    - error budget table (before/after calibration)
    # 5. Decision rule accuracy: sensitivity / specificity / FPR ...
    report = f"""# PigPulse Fever Screening — Calibration & Accuracy Justification

**Purpose:** Field-measurement protocol for the fever decision of PigPulse
v3. **NOT a claim of accuracy yet.** Accuracy is established only by the
measurements in this report, not by the sensor datasheet.

**Date:** __ / __ / ________ &nbsp;|&nbsp; **Device:** MLX90640 (32x24)

---

## 1. Truth definition (what the camera CANNOT do)

These are the limits of MLX90640 at pen distance. Any claim that bypasses
these is not honest.

- Resolution is **32x24 = 768 pixels**. An ear at 60cm is **2-4 pixels**.
  YOLO ear detection is therefore impossible.
- The camera measures **surface temperature**, not core. Skin temperature
  is influenced by sun, wind, humidity, and vasoconstriction.
- **Individual pig ID** from thermal alone is not solvable (Harrap et al.
  2022). The alert must be "pen/ZONE" not "pig #3".

**Truth target:** a fever is judged at the **pen/zone** level, as a
relative, sustained elevation against a 7-day zone baseline. The alert
should be **actionable**: "inspect this zone."

---

## 2. Reference device (the ground truth)

| Item | Spec | How used |
|------|------|----------|
| Reference thermometer | Rectal (or validated contact IR) | Measure same group 10-20 pigs |
| Blackbody source | Calibrated ~30C to 44C | Per-unit drift calibration |
| BME280 | Ambient/Temp, Humidity | Compensation input |

- **10-20 pigs** minimum, **2+ weeks** to capture circadian + ambient
  variation.
- **Simultaneously** log: MLX90640 reading, reference thermometer,
  BME280 (Ta, RH), timestamp, pen/ZONE.

---

## 3. Calibration data collection

For each pig at each observation time:

1. Log the zone mean and max pixel temp from MLX90640 (upper 60% of frame).
2. Apply the 5-layer compensation (drift, ambient, emissivity,
   solar/circadian, distance).
3. Log the reference thermometer (rectal) for ground truth.
4. Compute calibration residuals: residual = T_mlxs90640 - T_ref.

---

## 4. Expected accuracy (from literature — NOT measured yet)

| Metric | Uncompensated estimate | With env compensation (literature) |
|--------|------------------------|-------------------------------------|
| Bias (mean error) | ~>0.5C (Jia 2020) | ~0.16C (MSE), calibrated |
| MLX90640 NETD | ~0.1K RMS @1Hz | reduces to ~0.04C at calibrated |

Do not call these values "confirmed" until measured. This is an
estimate from literature (Jia et al. 2020; Jiao & Jiao 2022).

---

## 5. How to report the outcome

State the measured result as:

- "MLX90640 zone max temperature shows a bias of +0.3C vs rectal
  reference (n=240 readings, std dev 0.8C) after 5-layer compensation."
- "Screening sensitivity/specificity at the zone level: ... (log, n=...)"

And always retain the residual limitation:

- "MLX90640 is **not** an individual ear temperature measurement at pen
  distance; reported values are zone/pen surface-temperature screening.
  Ground truth remains rectal (or validated contact) reference."

---

## 6. Checklist for the capstone writeup

- [ ] Reference thermometer and blackbody documented
- [ ] 10-20 pigs, 2+ weeks logged
- [ ] Calibration equation (bias/std) shown before/after
- [ ] Error budget table (drift, ambient, emissivity, solar) shown
- [ ] Sensitivity/specificity of the floor-vs-relative rule at 0.5 or 1.
- [ ] Residual limitation statement (surface temp, not core; zone, not pig)

**Conclusion:** The calibration protocol above is the honest path to
defensible numbers. Do not substitute the literature estimate for the
measurement, and do not overstate the camera's resolution.
"""

    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write(report)
    print(f"Wrote: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
