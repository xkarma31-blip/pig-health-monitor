#!/usr/bin/env python3
"""Alarm authority for MLX90640 thermal verdicts.

Why this module exists
----------------------
The live radiometry pipeline (`radiometry.ZoneFeverPipeline`) is a *relative*
classifier: it calls FEVER when a zone rises 1.5 C above its own rolling
baseline or above its pennates, even when the absolute temperature is normal.

Measured 2026-12-16 on the laptop PocketBase mirror (36,590 alerts):

    30,536 THERMAL_EVIDENCE alerts typed FEVER, median centre 36-40 C,
    spread over every hour of the day (00:00-02:00 included, where sunlight
    cannot be the cause). 6,837 alerts on 2026-12-12 alone — roughly one
    alert per 1.3 telemetry rows. The latch re-arms on every NORMAL frame,
    so a flapping relative verdict produces an alert storm.

The same frames scored by animal occupancy (`thermal_occupancy.py`, 11,902
frames, validated at 0 mismatches) yield 34 FEVER and 1 HYPERTHERMIA — two
orders of magnitude fewer, and every one of them is anchored to a measured
animal peak rather than to a relative drift.

Decision (2026-12-16, Master's "fix so actual pig temperatures can be
measured"):

  * An ALARM requires an animal blob (`state == "OCCUPIED"`) whose peak is
    at or above an absolute skin-temperature threshold.
  * An EMPTY_PEN frame can never alarm, however hot the border or the frame
    maximum is. That is the sunlit-wall case: 82.3% of the old
    HYPERTHERMIA frames had no animal in the pen.
  * The radiometry verdict is retained as `radiometryVerdict` for the
    research audit; it is no longer the alarm authority.

Thresholds are the ones already used by the validated occupancy stage:
SUSPECT 38.5 C, FEVER 40.0 C, HYPERTHERMIA 41.0 C.
"""
from __future__ import annotations

from thermal_occupancy import OccupancyResult, analyze_frame, NPIX

# Absolute animal-peak thresholds. These are scene temperatures, not claims
# about a specific pig: 40.0 C is the validated FEVER boundary in
# thermal_occupancy.py, 41.0 C the HYPERTHERMIA boundary.
FEVER_ALERT_C = 40.0
HYPERTHERMIA_ALERT_C = 41.0
SUSPECT_ALERT_C = 38.5

# Alert flag bits, kept identical to the pre-existing wire contract:
#   0x01 = an alert is active, 0x02 = emergency (HYPERTHERMIA) severity.
FLAG_ALERT = 0x01
FLAG_EMERGENCY = 0x02


def alarm_from_occupancy(result: OccupancyResult) -> tuple[str, int]:
    """Return `(verdict, alert_flags)` from animal evidence only.

    The function is deliberately total: every occupancy result maps to a
    verdict, and only an OCCUPIED result with a measured animal peak can
    return non-zero flags.
    """
    if result.state != "OCCUPIED" or result.animal_peak is None:
        return "EMPTY_PEN", 0

    peak = float(result.animal_peak)
    if peak >= HYPERTHERMIA_ALERT_C:
        return "HYPERTHERMIA", FLAG_ALERT | FLAG_EMERGENCY
    if peak >= FEVER_ALERT_C:
        return "FEVER", FLAG_ALERT
    if peak >= SUSPECT_ALERT_C:
        return "SUSPECT", 0
    return "NORMAL", 0


def sun_load(result: OccupancyResult, edge_delta_c: float = 5.0) -> bool:
    """True when the frame border is much hotter than the pen interior.

    Informational only. Measured on the 11,902-frame reference: the old
    HYPERTHERMIA frames had a hot border (edge mean 42.16 C) while the
    interior sat at 38.97 C, which is the signature of sunlight on the pen
    wall rather than an animal. A 5 C gap is deliberately conservative —
    it flags strong solar loading without labelling ordinary warm walls.
    """
    return (float(result.edge_peak) - float(result.background)) >= edge_delta_c


def apply_to_stats(st: dict) -> dict:
    """Replace a frame's verdict and alert flags with occupancy-gated ones.

    Called once per frame from the live thermal loop, before the frame is
    cached, served or published. It is idempotent: a frame that already carries
    `occupancyState` is left alone, so the publisher can call it defensively
    without paying for a second segmentation.

    What it changes
    ---------------
    ``radiometryVerdict``  the pipeline's own verdict, preserved for audit
    ``verdict``            EMPTY_PEN | NORMAL | SUSPECT | FEVER | HYPERTHERMIA
    ``alerts``             0, or 0x01 (alert) / 0x03 (emergency)
    ``animalPeakC``        measured animal peak, or None when the pen is empty
    ``pigCount``           number of animal-sized blobs found
    ``thresholdC``         occupancy threshold actually applied
    ``sunLoad``            border much hotter than the pen interior

    Ambient discipline
    ------------------
    The occupancy threshold is ``max(ambient + 2, background + 2)``. Only a
    live SHT45 air reading may supply that ambient. The MLX90640's internal
    die temperature (published with ``ambientSrc == "mlx-internal"``) tracks
    self-heating, measured 44-52 C while the SHT45/barn read 36-43 C: feeding
    it in raised the threshold to ~53 C and made the gate blind to every
    animal. When the ambient source is not ``sht45`` the gate now passes
    ``ambient=None`` and anchors the threshold on the frame's own robust
    interior background instead.

    A frame without usable pixels is left exactly as it arrived: nothing was
    measured, so nothing is claimed. That matters on the bus-error path, where
    the caller has already built a dict from a partial read.
    """
    if not isinstance(st, dict):
        return st
    if st.get("occupancyState") is not None:
        return st

    pixels = st.get("pixels")
    if not isinstance(pixels, (list, tuple)) or len(pixels) != NPIX:
        st["occupancyState"] = None
        return st
    ambient_src = st.get("ambientSrc")
    if ambient_src in (None, "", "sht45"):
        try:
            ambient: float | None = float(st.get("ambient"))
        except (TypeError, ValueError):
            st["occupancyState"] = None
            return st
    else:
        # "mlx-internal" is the sensor die, not the air; never threshold on it.
        ambient = None

    try:
        result = analyze_frame(pixels, ambient)
    except (TypeError, ValueError):
        st["occupancyState"] = None
        return st

    verdict, flags = alarm_from_occupancy(result)
    if "radiometryVerdict" not in st:
        st["radiometryVerdict"] = st.get("verdict", "UNKNOWN")
    st["verdict"] = verdict
    st["alerts"] = flags
    st["occupancyState"] = result.state
    st["pigCount"] = result.animal_count
    st["animalPeakC"] = (round(float(result.animal_peak), 2)
                         if result.animal_peak is not None else None)
    st["edgePeakC"] = round(float(result.edge_peak), 2)
    st["backgroundC"] = round(float(result.background), 2)
    st["thresholdC"] = round(float(result.threshold), 2)
    st["sunLoad"] = sun_load(result)
    return st


def alert_body_text(st: dict) -> str:
    """The temperature an alert should quote: the pig, never the scene.

    Returns an empty string when there is no animal to quote, which is the
    caller's signal that this frame must not become an alert at all.
    """
    peak = st.get("animalPeakC")
    if peak is None:
        return ""
    return f"{float(peak):.1f} C ({st.get('occupancyState', '?')}, n={st.get('pigCount', 0)})"


__all__ = [
    "FEVER_ALERT_C", "HYPERTHERMIA_ALERT_C", "SUSPECT_ALERT_C",
    "FLAG_ALERT", "FLAG_EMERGENCY",
    "alarm_from_occupancy", "sun_load", "apply_to_stats", "alert_body_text",
]
