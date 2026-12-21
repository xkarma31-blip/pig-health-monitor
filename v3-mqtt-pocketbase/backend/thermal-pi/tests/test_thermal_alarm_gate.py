#!/usr/bin/env python3
"""Tests for the thermal alarm authority (occupancy-gated verdicts).

Why these tests exist
---------------------
Measured 2026-12-16 on the laptop PocketBase mirror: 30,536 `THERMAL_EVIDENCE`
alerts typed FEVER in six days, roughly one alert per 1.3 telemetry rows, spread
across every hour including 00:00-02:00 when no sunlight can explain a hot
frame. The same frames scored by animal occupancy give 34 FEVER and 1
HYPERTHERMIA.

The invariant this suite locks down: **no animal evidence, no alarm.** A hot
border, a hot frame maximum or a relative drift can never raise an alert.

Run: python3 -m pytest tests/test_thermal_alarm_gate.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import thermal_alarm_gate as gate
from thermal_occupancy import OccupancyResult, analyze_frame

WIDTH = 32
HEIGHT = 24
COOL = 26.0


def frame(ambient: float = 25.0, animal_c: float | None = None,
          animal_size: int = 20, border_c: float | None = None) -> list[float]:
    """Build a 32x24 frame with an optional interior animal blob.

    The pen interior (rows 3..20, cols 3..27) stays at `COOL` relative to
    ambient so the occupancy stage sees a quiet background. `border_c` paints
    every excluded border pixel, which is how a sunlit wall arrives as data:
    the frame maximum lives on the border, not on an animal.
    """
    bg = ambient + 0.5
    px = [bg] * (WIDTH * HEIGHT)

    def put(r: int, c: int, v: float) -> None:
        px[r * WIDTH + c] = v

    if border_c is not None:
        for r in range(HEIGHT):
            for c in range(WIDTH):
                if r < 3 or r >= HEIGHT - 3 or c < 3 or c >= WIDTH - 4:
                    put(r, c, border_c)

    if animal_c is not None:
        # A compact blob well inside the pen interior, 5x4 = 20 px.
        for r in range(9, 13):
            for c in range(12, 17):
                put(r, c, animal_c)
        assert animal_size == 20

    return px


def result_for(**kwargs) -> OccupancyResult:
    ambient = kwargs.get("ambient", 25.0)
    return analyze_frame(frame(**kwargs), ambient)


# ---------------------------------------------------------------- empty pen ---
def test_empty_pen_never_alarms_even_with_a_scorching_border():
    """The sunlit-wall case: border 55 C, no animal, zero alert flags."""
    res = result_for(border_c=55.0, ambient=25.0)
    assert res.state == "EMPTY_PEN"
    verdict, flags = gate.alarm_from_occupancy(res)
    assert verdict == "EMPTY_PEN"
    assert flags == 0


def test_empty_pen_with_hot_ambient_still_never_alarms():
    """A 42 C afternoon cannot turn a pen with no pigs into a fever."""
    res = result_for(ambient=42.0, border_c=50.0)
    assert res.state == "EMPTY_PEN"
    assert gate.alarm_from_occupancy(res) == ("EMPTY_PEN", 0)


# ------------------------------------------------------------- occupied pen ---
@pytest.mark.parametrize(
    "animal_c, expected_verdict, expected_flags",
    [
        (37.0, "NORMAL", 0),
        (38.4, "NORMAL", 0),
        (38.5, "SUSPECT", 0),
        (39.9, "SUSPECT", 0),
        (40.0, "FEVER", gate.FLAG_ALERT),
        (40.9, "FEVER", gate.FLAG_ALERT),
        (41.0, "HYPERTHERMIA", gate.FLAG_ALERT | gate.FLAG_EMERGENCY),
        (44.0, "HYPERTHERMIA", gate.FLAG_ALERT | gate.FLAG_EMERGENCY),
    ],
)
def test_verdict_and_flags_follow_the_animal_peak(animal_c, expected_verdict,
                                                  expected_flags):
    res = result_for(animal_c=animal_c)
    assert res.state == "OCCUPIED"
    assert gate.alarm_from_occupancy(res) == (expected_verdict, expected_flags)


def test_suspect_is_a_verdict_but_not_an_alarm():
    """SUSPECT must reach the dashboard without lighting the alert lamp."""
    res = result_for(animal_c=39.0)
    verdict, flags = gate.alarm_from_occupancy(res)
    assert verdict == "SUSPECT"
    assert flags == 0


def test_a_hot_border_does_not_raise_the_animal_peak():
    """Border heat is excluded before the peak is computed."""
    plain = result_for(animal_c=37.5)
    sunny = result_for(animal_c=37.5, border_c=52.0)
    assert plain.animal_peak == pytest.approx(sunny.animal_peak)
    assert gate.alarm_from_occupancy(sunny)[1] == 0


# ------------------------------------------------------------------ sun load ---
def test_sun_load_flags_a_hot_border():
    assert gate.sun_load(result_for(animal_c=37.0, border_c=45.0)) is True


def test_sun_load_is_quiet_for_a_shaded_pen():
    assert gate.sun_load(result_for(animal_c=37.0)) is False


# ------------------------------------------------------- stats integration ---
def test_apply_to_stats_overrides_the_radiometry_verdict():
    """The radiometry verdict is demoted to `radiometryVerdict`, never lost."""
    st = {"pixels": frame(animal_c=37.2), "ambient": 25.0,
          "verdict": "FEVER", "alerts": 1}
    gate.apply_to_stats(st)
    assert st["radiometryVerdict"] == "FEVER"
    assert st["verdict"] == "NORMAL"
    assert st["alerts"] == 0
    assert st["occupancyState"] == "OCCUPIED"
    assert st["animalPeakC"] == pytest.approx(37.2, abs=0.15)
    assert st["pigCount"] == 1


def test_apply_to_stats_uses_sht45_ambient_when_live():
    """A live SHT45 reading anchors the occupancy threshold at ambient + 2 C."""
    st = {"pixels": frame(animal_c=37.0), "ambient": 30.0,
          "ambientSrc": "sht45", "verdict": "NORMAL", "alerts": 0}
    gate.apply_to_stats(st)
    assert st["occupancyState"] == "OCCUPIED"
    assert st["thresholdC"] == pytest.approx(32.0)  # max(30+2, 25.5+2)
    assert st["animalPeakC"] == pytest.approx(37.0, abs=0.2)


def test_apply_to_stats_ignores_mlx_internal_ambient_for_threshold():
    """The MLX die temperature (44-52 C measured) must not blind the gate."""
    st = {"pixels": frame(animal_c=41.2), "ambient": 52.0,
          "ambientSrc": "mlx-internal", "verdict": "FEVER", "alerts": 1}
    gate.apply_to_stats(st)
    assert st["occupancyState"] == "OCCUPIED"
    assert st["verdict"] == "HYPERTHERMIA"
    assert st["alerts"] == gate.FLAG_ALERT | gate.FLAG_EMERGENCY
    # Falls back to interior background + 2 C (25.5 + 2), not 52 + 2.
    assert st["thresholdC"] == pytest.approx(27.5)


def test_apply_to_stats_suppresses_a_sunlit_empty_pen():
    """The exact production shape: radiometry says HYPERTHERMIA, gate says no."""
    st = {"pixels": frame(border_c=55.0), "ambient": 43.0,
          "verdict": "HYPERTHERMIA", "alerts": 3}
    gate.apply_to_stats(st)
    assert st["verdict"] == "EMPTY_PEN"
    assert st["alerts"] == 0
    assert st["radiometryVerdict"] == "HYPERTHERMIA"
    assert st["animalPeakC"] is None
    assert st["sunLoad"] is True


def test_apply_to_stats_is_safe_without_pixels():
    st = {"verdict": "FEVER", "alerts": 1}
    gate.apply_to_stats(st)
    assert st["verdict"] == "FEVER"  # untouched: nothing measured, nothing claimed
    assert st["alerts"] == 1
    assert st["occupancyState"] is None


def test_apply_to_stats_is_safe_with_a_short_frame():
    st = {"pixels": [25.0] * 100, "ambient": 25.0, "verdict": "NORMAL",
          "alerts": 0}
    gate.apply_to_stats(st)
    assert st["verdict"] == "NORMAL"
    assert st["occupancyState"] is None


# ------------------------------------------------------------ alert wording ---
def test_alert_body_uses_the_animal_temperature_not_the_scene_centre():
    """A 35 C centre with a 41.2 C pig must report 41.2 C in the alert."""
    st = {"pixels": frame(animal_c=41.2), "ambient": 25.0, "verdict": "FEVER",
          "alerts": 1, "center": 35.0, "hotspotX": 14, "hotspotY": 10}
    gate.apply_to_stats(st)
    body = gate.alert_body_text(st)
    assert "41.2" in body
    assert "35.0" not in body


def test_alert_body_names_the_empty_pen_case():
    st = {"pixels": frame(border_c=50.0), "ambient": 30.0,
          "verdict": "FEVER", "alerts": 1, "center": 44.0}
    gate.apply_to_stats(st)
    assert gate.alert_body_text(st) == ""


# ------------------------------------------------------------ wire contract ---
def _publisher():
    import thermal_publish
    pub = thermal_publish.ThermalPublisher()
    pub.enabled = True
    sent: list[tuple[str, dict]] = []
    pub._publish = lambda suffix, payload, qos=0, **kw: (
        sent.append((suffix, payload)) or True)
    pub._capture_frame = lambda: ""
    return pub, sent


def test_publisher_puts_occupancy_evidence_on_the_wire():
    pub, sent = _publisher()
    st = {"pixels": frame(animal_c=40.4), "ambient": 25.0, "center": 33.0,
          "avg": 27.0, "max": 40.4, "min": 24.0, "hotspot": 40.4,
          "verdict": "FEVER", "alerts": 1}
    gate.apply_to_stats(st)
    pub.publish_frame(st, frames_seen=10)

    telemetry = [p for s, p in sent if s == "telemetry"]
    assert telemetry, "no telemetry published"
    row = telemetry[-1]
    assert row["pipelineVerdict"] == "FEVER"
    assert row["radiometryVerdict"] == "FEVER"
    assert row["occupancyState"] == "OCCUPIED"
    assert row["animalPeakC"] == pytest.approx(40.4, abs=0.2)
    assert row["pigCount"] == 1
    assert row["sunLoad"] is False


def test_publisher_quotes_the_animal_peak_in_the_alert_message():
    pub, sent = _publisher()
    st = {"pixels": frame(animal_c=41.3), "ambient": 25.0, "center": 34.0,
          "avg": 27.0, "max": 41.3, "min": 24.0, "hotspot": 41.0,
          "verdict": "HYPERTHERMIA", "alerts": 3}
    gate.apply_to_stats(st)
    pub.publish_frame(st, frames_seen=10)

    alerts = [p for s, p in sent if s == "alerts"]
    assert len(alerts) == 1
    assert "41.3" in alerts[0]["message"]
    assert "34.0" not in alerts[0]["message"]
    assert alerts[0]["severity"] == "critical"
    assert alerts[0]["bodyTemp"] == pytest.approx(41.3, abs=0.2)


def test_publisher_refuses_to_alert_when_flags_lie():
    """A stale caller setting flags=1 on an empty pen must publish nothing."""
    pub, sent = _publisher()
    st = {"pixels": frame(border_c=52.0), "ambient": 25.0, "center": 44.0,
          "avg": 30.0, "max": 52.0, "min": 24.0, "hotspot": 52.0,
          "verdict": "FEVER", "alerts": 1}
    gate.apply_to_stats(st)
    st["alerts"] = 1          # pretend an old code path overrode the gate
    pub.publish_frame(st, frames_seen=10)

    assert [p for s, p in sent if s == "alerts"] == []
    assert pub._publish_skipped_no_animal >= 1
