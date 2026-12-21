#!/usr/bin/env python3
"""Pen-occupancy stage for MLX90640 verdicts.

Why
---
A frame maximum is not an animal temperature. Measured on 11,902 saved
PigPulse frames (2026-12-15), 82.3% of old HYPERTHERMIA frames had no animal
blob inside the pen; their heat was on the excluded border (mean edge max
42.16 C vs interior max 38.97 C). This module supplies the missing step:
exclude the border, isolate animal-sized warm components, then compute a
screening verdict from the animal peak only.

Solar / border-artifact rejection (measured 2026-12-18)
-------------------------------------------------------
The first occupancy stage still treated 6-7 px warm patches at the excluded
border as animals: 179 THERMAL_EVIDENCE alerts fired on 2026-12-17 (138 blobs
of 6 px, 39 of 7 px, one of 8 px, one 26 px strip fused to a 45 C border) and
178 of the 179 sat within one cell of the excluded border. On the 11,902-frame
reference the genuine alarm-grade blobs are 65-111 px (median animal blob
61-63 px). A blob is therefore rejected as scene noise when it is smaller than
``min_blob_area`` (10 px), or when it is smaller than ``border_min_area``
(30 px) and lies within ``border_guard_px`` (2 cells) of the excluded border —
the signature of sunlight or a hot border spilling into the pen interior.
On the reference this leaves 9 alarm frames, all 65-111 px blobs, and removes
all 179 Dec-17 border/sun alerts.

It is pure Python (no numpy dependency), never writes to disk, and accepts a
frozen config so thresholds can be tuned without editing logic. Frame
geometry: 24 rows x 32 columns, row-major list of 768 floats.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

WIDTH = 32
HEIGHT = 24
NPIX = WIDTH * HEIGHT

BORDER_ROWS = 3
BORDER_COLS_LEFT = 3
BORDER_COLS_RIGHT = 4
MIN_BLOB_AREA = 10
BORDER_GUARD_PX = 2
BORDER_MIN_AREA = 30
AMBIENT_MARGIN_C = 2.0
BACKGROUND_MARGIN_C = 2.0

FEVER_C = 40.0
HYPERTHERMIA_C = 41.0
SUSPECT_C = 38.5


@dataclass(frozen=True)
class OccupancyConfig:
    border_rows: int = BORDER_ROWS
    border_cols_left: int = BORDER_COLS_LEFT
    border_cols_right: int = BORDER_COLS_RIGHT
    min_blob_area: int = MIN_BLOB_AREA
    border_guard_px: int = BORDER_GUARD_PX
    border_min_area: int = BORDER_MIN_AREA
    ambient_margin_c: float = AMBIENT_MARGIN_C
    background_margin_c: float = BACKGROUND_MARGIN_C
    suspect_c: float = SUSPECT_C
    fever_c: float = FEVER_C
    hyperthermia_c: float = HYPERTHERMIA_C


DEFAULT_CONFIG = OccupancyConfig()


@dataclass(frozen=True)
class OccupancyResult:
    ambient: float
    background: float
    threshold: float
    interior_peak: float
    edge_peak: float
    animal_count: int
    animal_peak: float | None
    animal_area: int
    hot_fraction: float
    state: str
    blob_areas: tuple[int, ...] = field(default_factory=tuple)
    blob_peaks: tuple[float, ...] = field(default_factory=tuple)
    config: OccupancyConfig = DEFAULT_CONFIG

    def as_dict(self) -> dict:
        return {
            "ambient": round(self.ambient, 2),
            "background": round(self.background, 2),
            "threshold": round(self.threshold, 2),
            "interior_peak": round(self.interior_peak, 2),
            "edge_peak": round(self.edge_peak, 2),
            "animal_count": self.animal_count,
            "animal_peak": (round(self.animal_peak, 2)
                            if self.animal_peak is not None else None),
            "animal_area": self.animal_area,
            "hot_fraction": round(self.hot_fraction, 4),
            "state": self.state,
            "blob_areas_px": list(self.blob_areas),
            "blob_peaks_c": [round(x, 2) for x in self.blob_peaks],
        }

    def evidence(self) -> dict:
        """Compact payload extension for an alert or telemetry record."""
        d = self.as_dict()
        return {
            "occupancyState": self.state,
            "animalCount": self.animal_count,
            "animalPeakC": d["animal_peak"],
            "edgePeakC": d["edge_peak"],
            "backgroundC": d["background"],
            "thresholdC": d["threshold"],
            "hotFraction": d["hot_fraction"],
            "blobAreasPx": d["blob_areas_px"],
            "blobPeaksC": d["blob_peaks_c"],
        }


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return 0.0
    mid = n // 2
    return ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0


def _is_border(row: int, col: int, config: OccupancyConfig) -> bool:
    return (row < config.border_rows or row >= HEIGHT - config.border_rows
            or col < config.border_cols_left
            or col >= WIDTH - config.border_cols_right)


def _inner_edge_distance(r0: int, r1: int, c0: int, c1: int,
                         config: OccupancyConfig) -> int:
    """Cells between a blob bbox and the excluded border (0 = adjacent)."""
    top = config.border_rows
    bottom = HEIGHT - config.border_rows - 1
    left = config.border_cols_left
    right = WIDTH - config.border_cols_right - 1
    return min(r0 - top, bottom - r1, c0 - left, right - c1)


def analyze_frame(
    pixels: Iterable[float],
    ambient_c: float | None,
    config: OccupancyConfig = DEFAULT_CONFIG,
) -> OccupancyResult:
    """Return animal occupancy and evidence for one 32x24 thermal frame.

    ``ambient_c=None`` means no trustworthy air thermometer is live (the
    MLX90640 die temperature is self-heated and must not anchor a health
    threshold); the threshold then falls back to the frame's robust interior
    background plus ``background_margin_c``.
    """
    flat = [float(x) for x in pixels]
    if len(flat) != NPIX:
        raise ValueError(f"expected {NPIX} pixels, got {len(flat)}")

    grid = [flat[r * WIDTH:(r + 1) * WIDTH] for r in range(HEIGHT)]
    interior = [(r, c, grid[r][c])
                for r in range(HEIGHT) for c in range(WIDTH)
                if not _is_border(r, c, config)]
    background = _median([v for _, _, v in interior])
    if ambient_c is None:
        effective_ambient = background
        threshold = background + config.background_margin_c
    else:
        effective_ambient = float(ambient_c)
        threshold = max(effective_ambient + config.ambient_margin_c,
                        background + config.background_margin_c)

    mask = {(r, c) for r, c, v in interior if v >= threshold}
    seen: set[tuple[int, int]] = set()
    blobs: list[tuple[int, float]] = []
    for seed in sorted(mask):
        if seed in seen:
            continue
        stack = [seed]
        seen.add(seed)
        cells: list[tuple[int, int]] = []
        while stack:
            r, c = stack.pop()
            cells.append((r, c))
            for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if (nr, nc) in mask and (nr, nc) not in seen:
                    seen.add((nr, nc))
                    stack.append((nr, nc))
        area = len(cells)
        if area < config.min_blob_area:
            continue
        rows = [r for r, _ in cells]
        cols = [c for _, c in cells]
        edge_distance = _inner_edge_distance(min(rows), max(rows),
                                             min(cols), max(cols), config)
        if (edge_distance <= config.border_guard_px
                and area < config.border_min_area):
            # Sunlit wall / border spill: small warm patch fused to the
            # excluded ring. A real animal near the edge is much larger.
            continue
        blobs.append((area, max(grid[r][c] for r, c in cells)))

    edge_peak = max(flat[r * WIDTH + c]
                    for r in range(HEIGHT) for c in range(WIDTH)
                    if _is_border(r, c, config))
    interior_peak = max(v for _, _, v in interior)
    areas = tuple(b[0] for b in blobs)
    peaks = tuple(b[1] for b in blobs)

    if not blobs:
        return OccupancyResult(
            ambient=effective_ambient, background=background,
            threshold=threshold, interior_peak=interior_peak,
            edge_peak=edge_peak, animal_count=0, animal_peak=None,
            animal_area=0, hot_fraction=len(mask) / len(interior),
            state="EMPTY_PEN", config=config,
        )

    best = max(blobs, key=lambda b: b[1])
    return OccupancyResult(
        ambient=effective_ambient, background=background,
        threshold=threshold, interior_peak=interior_peak,
        edge_peak=edge_peak, animal_count=len(blobs),
        animal_peak=best[1], animal_area=best[0],
        hot_fraction=len(mask) / len(interior), state="OCCUPIED",
        blob_areas=areas, blob_peaks=peaks, config=config,
    )


def corrected_verdict(
    result: OccupancyResult,
    config: OccupancyConfig | None = None,
) -> str:
    """Screening verdict from animal evidence only, never from frame max."""
    cfg = config or result.config or DEFAULT_CONFIG
    if result.state == "EMPTY_PEN" or result.animal_peak is None:
        return "EMPTY_PEN"
    peak = result.animal_peak
    if peak >= cfg.hyperthermia_c:
        return "HYPERTHERMIA"
    if peak >= cfg.fever_c:
        return "FEVER"
    if peak >= cfg.suspect_c:
        return "SUSPECT"
    return "NORMAL"


def frame_verdict(
    pixels: Iterable[float],
    ambient_c: float,
    config: OccupancyConfig = DEFAULT_CONFIG,
) -> tuple[OccupancyResult, str]:
    result = analyze_frame(pixels, ambient_c, config)
    return result, corrected_verdict(result, config)


__all__ = [
    "OccupancyConfig", "OccupancyResult", "DEFAULT_CONFIG",
    "analyze_frame", "corrected_verdict", "frame_verdict",
]
