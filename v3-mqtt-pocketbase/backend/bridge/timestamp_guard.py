#!/usr/bin/env python3
"""Canonical timestamp units for the PigPulse ingest boundary.

WHY THIS EXISTS
---------------
Two PocketBase instances store the same telemetry stream in different units:

    Pi   (bridge/local_bridge.py:331)  payload["timestamp"] = int(ANCHOR.now_ms())
                                       -> epoch MILLISECONDS  (1.79e12)
    dest (bridge/mqtt_bridge.py:187)   data["timestamp"] = int(time.time())
                                       -> epoch SECONDS       (1.79e9)

Measured 2026-11-14, read-only:

    Pi   :: telemetry  695,028 rows, all in [1e11, 1e15)  -> epoch-ms
    dest :: telemetry  706,329 rows, all in [1e9, 1e11)   -> epoch-s

Nothing in the collection schema records or enforces that convention: on both
instances `timestamp` is a plain `number` field with `options.min = null` and
`options.max = null`. The unit survives only because `cloud_sync.to_dest_timestamp()`
divides by 1000 on one path. Every other writer is free to disagree, and two
consumers make the disagreement invisible-but-fatal:

  * PocketBase `sort=-timestamp&perPage=5` is a RAW NUMERIC sort. It is blind
    to units, so one row in the wrong unit outranks every correct row forever.
  * The app's `telemetryTime()` guesses the unit from magnitude (`< 1e12` ->
    multiply by 1000). It is applied AFTER the server already chose the page --
    it can reorder five fetched rows, never restore a row that fell outside them.

A device whose stamps are in the *smaller* unit therefore drops silently out of
the dashboard's five-row window; a device in the *larger* unit pins itself to
the top and pins stale values on screen as "latest". Both failures return
HTTP 200 with no error anywhere.

This module makes the unit explicit at the boundary: classify by band, convert
to a canonical millisecond value, and REJECT anything that is not an absolute
wall-clock instant (uptime counters, monotonic clocks, micro/nano stamps used
as if they were seconds).
"""

from __future__ import annotations

# ── Unit bands ───────────────────────────────────────────────────────────────
# An absolute epoch instant in each unit, for "roughly 1973 .. 2096":
#   seconds  1e8  .. 4e9
#   millis   1e11 .. 4e12
#   micros   1e14 .. 4e15
# Anything below MIN_ABSOLUTE_S is a relative clock (uptime), not a date.
SECONDS = "epoch-seconds"
MILLIS = "epoch-millis"
MICROS = "epoch-micros"
RELATIVE = "relative-clock"
INVALID = "invalid"
UNKNOWN = "unknown-magnitude"

MS_PER_S = 1_000
MS_PER_US = 1 / 1_000

# Lower bound of a plausible absolute wall-clock instant, in seconds.
# 1e8 s ~ 1973-03-03. Below this, a value cannot be a real acquisition date.
MIN_ABSOLUTE_S = 100_000_000

BANDS = (
    # (unit, lo_inclusive, hi_exclusive) on the RAW value, in its own unit
    (MICROS, 1e14, 6e15),
    (MILLIS, 1e11, 1e14),
    (SECONDS, 1e8, 1e11),
)


class TimeUnitError(ValueError):
    """A timestamp that must not be written or trusted as an acquisition time."""


def _coerce(raw):
    """Return a finite float for a JSON-ish numeric, else None."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        value = float(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
    else:
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value


def classify(raw) -> str:
    """Name the unit of `raw` without converting it."""
    value = _coerce(raw)
    if value is None or value <= 0:
        return INVALID
    if value < MIN_ABSOLUTE_S:          # seconds-scale floor
        return RELATIVE
    for unit, lo, hi in BANDS:
        if lo <= value < hi:
            return unit
    return UNKNOWN


def to_epoch_ms(raw):
    """Convert a classified timestamp to epoch milliseconds.

    Raises TimeUnitError for anything that is not an absolute instant --
    including a relative/uptime counter, which is the firmware `millis()/1000`
    shape in `firmware/src/main.cpp`.
    """
    unit = classify(raw)
    value = _coerce(raw)
    if unit in (INVALID, RELATIVE, UNKNOWN):
        raise TimeUnitError(
            f"{raw!r} classified as {unit}: not an absolute wall-clock instant"
        )
    if unit == SECONDS:
        return int(round(value * MS_PER_S))
    if unit == MILLIS:
        return int(round(value))
    if unit == MICROS:
        return int(round(value / 1_000))
    raise TimeUnitError(f"unhandled unit {unit!r}")


def check(raw, unit=MILLIS, now_ms=None, max_skew_ms=24 * 3600 * 1000):
    """Boundary decision for one timestamp write.

    Returns (ok, epoch_ms_or_None, reason). `unit` is the canonical unit the
    destination collection is configured for; a value in any other unit is
    refused, because PocketBase cannot store a unit and `sort=-timestamp`
    would silently reorder mixed rows.
    """
    if classify(raw) in (INVALID, RELATIVE, UNKNOWN):
        return False, None, classify(raw)
    try:
        ms = to_epoch_ms(raw)
    except TimeUnitError as exc:                     # pragma: no cover
        return False, None, str(exc)
    observed = classify(raw)
    if observed != unit:
        return False, ms, f"unit-mismatch:{observed}!={unit}"
    if now_ms is not None and abs(ms - now_ms) > max_skew_ms:
        return False, ms, "implausible-skew"
    return True, ms, "ok"


def canonical_ms(raw):
    """Convenience: epoch-ms, or None when the value must be refused."""
    try:
        return to_epoch_ms(raw)
    except TimeUnitError:
        return None
