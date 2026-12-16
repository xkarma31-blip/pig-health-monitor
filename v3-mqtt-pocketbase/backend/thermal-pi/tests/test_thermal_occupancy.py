#!/usr/bin/env python3
"""Tests for the reversible thermal-occupancy stage. No hardware, no writes."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from thermal_occupancy import (  # noqa: E402
    HEIGHT, WIDTH, DEFAULT_CONFIG, OccupancyConfig,
    analyze_frame, corrected_verdict, frame_verdict,
)


def blank(ambient: float = 30.0) -> list[float]:
    return [ambient] * (WIDTH * HEIGHT)


def set_rect(pixels: list[float], r0: int, c0: int, r1: int, c1: int, value: float) -> None:
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            pixels[r * WIDTH + c] = value


def test_warm_border_only_is_empty_pen() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 0, 0, 2, 31, 45.0)   # hot top border
    set_rect(pixels, 21, 0, 23, 31, 45.0)  # hot bottom border
    before = list(pixels)
    result = analyze_frame(pixels, 30.0)
    assert pixels == before                       # input never mutated
    assert result.state == "EMPTY_PEN"
    assert result.animal_count == 0
    assert result.edge_peak == 45.0
    assert result.animal_peak is None
    assert corrected_verdict(result) == "EMPTY_PEN"


def test_one_animal_blob_is_occupied_and_fevers_use_animal_peak() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 8, 12, 12, 16, 41.0)
    result, verdict = frame_verdict(pixels, 30.0)
    assert result.state == "OCCUPIED"
    assert result.animal_count == 1
    assert result.animal_peak == 41.0
    assert verdict == "HYPERTHERMIA"


def test_fever_threshold_uses_animal_peak_not_frame_max() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 0, 0, 2, 31, 44.0)   # hotter border
    set_rect(pixels, 8, 12, 10, 15, 40.5)  # pig at fever level
    result, verdict = frame_verdict(pixels, 30.0)
    assert result.edge_peak == 44.0
    assert result.animal_peak == 40.5
    assert verdict == "FEVER"


def test_two_pigs_are_counted_separately() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 5, 6, 8, 9, 39.0)
    set_rect(pixels, 15, 20, 18, 23, 38.0)
    result, verdict = frame_verdict(pixels, 30.0)
    assert result.animal_count == 2
    assert result.animal_peak == 39.0
    assert verdict == "SUSPECT"


def test_small_hot_noise_is_not_an_animal() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 10, 10, 10, 11, 44.0)  # 2 pixels only
    result, verdict = frame_verdict(pixels, 30.0)
    assert result.state == "EMPTY_PEN"
    assert verdict == "EMPTY_PEN"


def test_bad_frame_length_rejected() -> None:
    with pytest.raises(ValueError):
        analyze_frame([30.0] * 10, 30.0)


def test_evidence_payload_has_traceable_fields() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 8, 12, 12, 16, 41.0)
    result = analyze_frame(pixels, 30.0)
    ev = result.evidence()
    assert ev["occupancyState"] == "OCCUPIED"
    assert ev["animalCount"] == 1
    assert ev["animalPeakC"] == 41.0
    assert ev["blobAreasPx"] == [25]
    assert ev["blobPeaksC"] == [41.0]
    assert ev["edgePeakC"] == 30.0
    assert ev["backgroundC"] == 30.0


def test_asymmetric_border_excludes_right_column_28() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 0, 28, 23, 31, 44.0)  # right border, including column 28
    result = analyze_frame(pixels, 30.0)
    assert result.state == "EMPTY_PEN"
    assert result.edge_peak == 44.0
    assert result.animal_count == 0


def test_config_override_changes_threshold_and_verdict() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 8, 12, 10, 15, 39.0)
    cfg = OccupancyConfig(ambient_margin_c=1.0, background_margin_c=1.0, fever_c=38.0)
    result, verdict = frame_verdict(pixels, 30.0, cfg)
    assert result.threshold == 31.0
    assert verdict == "FEVER"


def test_two_blobs_keep_separate_evidence() -> None:
    pixels = blank(30.0)
    set_rect(pixels, 5, 6, 8, 9, 39.0)
    set_rect(pixels, 15, 20, 18, 23, 38.0)
    result = analyze_frame(pixels, 30.0)
    assert result.animal_count == 2
    assert sorted(result.blob_peaks) == [38.0, 39.0]
    assert sorted(result.blob_areas) == [16, 16]


def test_default_config_is_unchanged() -> None:
    assert DEFAULT_CONFIG.border_rows == 3
    assert DEFAULT_CONFIG.border_cols_left == 3
    assert DEFAULT_CONFIG.border_cols_right == 4
    assert DEFAULT_CONFIG.min_blob_area == 6
