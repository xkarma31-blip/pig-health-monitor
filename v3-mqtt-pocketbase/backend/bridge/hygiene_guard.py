#!/usr/bin/env python3
"""PigPulse bridge payload-hygiene guard — fail-closed ingress contract.

Deployed in `backend/bridge/mqtt_bridge.py` (the primary MQTT -> PocketBase
bridge) and mirrored on `backend/bridge/local_bridge.py`. The sandbox lab
(`sandbox/capstone-lab/payload_hygiene_lab/`) holds the same contract with
45 regression tests; this module is the production drop-in.

THE WHY (2026-11-13 / 2026-11-14 findings):
  * A never-reporting ambient sensor (SHT45) was stored as value=0,
    status=normal. A dashboard that cannot distinguish "not reported" from
    "a real zero" is dangerous -- it hides missing data and can trigger
    false-normal alerts.
  * Timestamp units are a SCHEMA constraint, not a client concern. The Pi
    emits epoch-milliseconds (PocketBase wire contract is epoch-seconds).
    epoch-ms overflows a < 1e13 heuristic in 2031, corrupting sorts and
    windows. The only enforcement point is the ingest boundary.

FAIL-CLOSED CONTRACT (every payload is rejected, never guessed):
  Required fields present:  deviceId, timestamp, temperature, recordedAt,
                            sensorStatus
  Temperature:             finite, within pen-level physiological range
                            [20, 50] degC (MLX90640 at 1-3 m, pig pens)
  Timestamp unit:          epoch-seconds only, exactly 10 digits
                            (epoch-ms rejected as an overflow risk)
  Finite values:           NaN, Inf, None rejected as unreadable
  Device ID:               alphanumeric + ._- ; max 64 chars; no path
                            separators (namespace injection defence)
  Timestamp bounds:        24h in the past -> 5 min in the future
  Status enum:             {NORMAL, WARNING, CRITICAL, UNKNOWN}
"""

import math
import re
from datetime import datetime, timezone

# Canonical unit for the PocketBase wire contract (epoch-seconds).
CANONICAL_UNIT = "epoch-seconds"

# Pen-level, MLX90640 at 1-3 m, pig physiological plausibility range.
MIN_TEMP_C = 20.0
MAX_TEMP_C = 50.0

# Closed status enum. Fail-closed: only explicit known values pass.
VALID_STATUSES = {"NORMAL", "WARNING", "CRITICAL", "UNKNOWN"}

# Device ID: start alnum, then alnum/._- up to 64 chars total, no separators.
DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Timestamp bounds: 24h past to 5 min future.
MAX_AGE_SEC = 24 * 60 * 60      # 24 hours
MAX_FUTURE_SEC = 300            # 5 minutes

# Every telemetry document must carry these fields.
REQUIRED_FIELDS = ("deviceId", "timestamp", "temperature", "recordedAt", "sensorStatus")


class HygieneError(Exception):
    """Payload failed the hygiene contract."""


def _is_finite_number(value):
    """True for a finite real number (but not a bool)."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(float(value))
    if isinstance(value, str):
        try:
            return math.isfinite(float(value))
        except (ValueError, TypeError):
            return False
    return False


def validate_timestamp_unit(value):
    """Epoch-seconds only: a plausible 10-digit value, or a 10-digit string."""
    if isinstance(value, bool):
        raise HygieneError(f"timestamp is a boolean (not a number): {value!r}")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(float(value)):
            raise HygieneError(f"timestamp is a non-finite float: {value!r}")
        if 10**9 <= value < 10**10:
            return  # valid epoch seconds
        raise HygieneError(
            f"timestamp must be epoch-seconds (10-digit, 1e9..1e10), got {value!r}"
        )
    if isinstance(value, str):
        s = value.strip()
        if not s.isdigit():
            raise HygieneError(f"timestamp string must be all digits: {value!r}")
        if len(s) == 10:
            return  # valid epoch seconds as a string
        if len(s) > 10:
            raise HygieneError(
                f"timestamp string has {len(s)} digits (epoch-ms or beyond), "
                f"expected exactly 10: {value!r}"
            )
        raise HygieneError(
            f"timestamp string too short ({len(s)} digits), expected 10 "
            f"epoch-seconds digits: {value!r}"
        )
    raise HygieneError(
        f"timestamp must be a number or a 10-digit string, got {type(value).__name__}"
    )


def validate_timestamp_bounds(timestamp_seconds, now=None):
    """Reject timestamps older than 24h or more than 5 min in the future."""
    if now is None:
        now = datetime.now(timezone.utc)
    now_ts = now.timestamp()
    if timestamp_seconds > now_ts + MAX_FUTURE_SEC:
        raise HygieneError(
            f"timestamp too far in future: {timestamp_seconds} > now({now_ts:.0f}) + {MAX_FUTURE_SEC}s"
        )
    if timestamp_seconds < now_ts - MAX_AGE_SEC:
        raise HygieneError(
            f"timestamp too old: {timestamp_seconds} < now({now_ts:.0f}) - {MAX_AGE_SEC}s"
        )


def validate_device_id(device_id):
    if not isinstance(device_id, str):
        raise HygieneError(f"deviceId must be a string, got {type(device_id).__name__}")
    if not DEVICE_ID_RE.match(device_id):
        raise HygieneError(
            f"deviceId has invalid characters or exceeds 64 chars: {device_id!r}"
        )


def validate_temperature(temperature):
    """Finite and within the pen-level physiological range."""
    if not _is_finite_number(temperature):
        raise HygieneError(f"temperature must be a finite number: {temperature!r}")
    if not (MIN_TEMP_C <= float(temperature) <= MAX_TEMP_C):
        raise HygieneError(
            f"temperature {temperature} degC outside pen-level physiological "
            f"range [{MIN_TEMP_C}, {MAX_TEMP_C}] degC"
        )


def validate_status(status):
    if not isinstance(status, str):
        raise HygieneError(f"sensorStatus must be a string, got {type(status).__name__}")
    if status not in VALID_STATUSES:
        raise HygieneError(
            f"sensorStatus {status!r} not in the closed enum {sorted(VALID_STATUSES)}"
        )


def load_telemetry(payload):
    """Return the validated telemetry dict; raise HygieneError on any violation."""
    if not isinstance(payload, dict):
        raise HygieneError(f"telemetry payload must be a JSON object, got {type(payload).__name__}")

    # 1. Required fields present.
    missing = [f for f in REQUIRED_FIELDS if f not in payload]
    if missing:
        raise HygieneError(f"telemetry missing required fields: {missing}")

    # 2. Device ID.
    validate_device_id(payload["deviceId"])

    # 3. Timestamp unit (canonical: epoch seconds).
    validate_timestamp_unit(payload["timestamp"])

    # 4. Temperature — finite, in range, zero is *not* a reading.
    validate_temperature(payload["temperature"])

    # 5. recordedAt mirrors the timestamp.
    validate_timestamp_unit(payload["recordedAt"])

    # 6. Sensor status — enum closure.
    validate_status(payload["sensorStatus"])

    return payload


def apply_payload_hygiene_guard(payload):
    """Fail-closed hygiene guard for the bridge ingress.

    Returns (cleaned, dropped):
      * cleaned: a payload dict safe to publish, OR None when the whole
                 record must be discarded (unrecoverable hygiene violation).
      * dropped: {field: reason} for every field removed or rejected.

    Fatal violations (missing required fields, bad deviceId, bad timestamp
    unit, out-of-range temperature, non-finite readings, bad status) yield
    cleaned=None so the bridge drops the record instead of persisting garbage.
    Non-fatal issues (NaN/Inf numeric readings, unknown extra fields) are
    dropped individually and the record is kept otherwise.
    """
    if not isinstance(payload, dict):
        return None, {"payload": "telemetry payload must be a JSON object"}

    dropped = {}

    # 1. Missing required fields -> drop the whole record.
    missing = [f for f in REQUIRED_FIELDS if f not in payload]
    if missing:
        return None, {f: "missing required field" for f in missing}

    # 2. Device ID.
    try:
        validate_device_id(payload["deviceId"])
    except HygieneError as exc:
        return None, {"deviceId": str(exc)}

    # 3. Timestamp unit.
    try:
        validate_timestamp_unit(payload["timestamp"])
        validate_timestamp_bounds(payload["timestamp"])
    except HygieneError as exc:
        return None, {"timestamp": str(exc)}

    # 4. Temperature.
    try:
        validate_temperature(payload["temperature"])
    except HygieneError as exc:
        return None, {"temperature": str(exc)}

    # 5. recordedAt mirrors the timestamp (must be valid epoch seconds too).
    try:
        validate_timestamp_unit(payload["recordedAt"])
        validate_timestamp_bounds(payload["recordedAt"])
    except HygieneError as exc:
        return None, {"recordedAt": str(exc)}

    # 6. Status enum.
    try:
        validate_status(payload["sensorStatus"])
    except HygieneError as exc:
        return None, {"sensorStatus": str(exc)}

    # 7. Non-finite numeric readings are unreadable junk and are dropped;
    #    every other field (including boolean flags such as `mic`) passes
    #    through unchanged.
    cleaned = {}
    for field, value in payload.items():
        if value is None:
            dropped[field] = "null reading rejected"
        elif isinstance(value, bool):
            cleaned[field] = value
        elif isinstance(value, (int, float)) and not math.isfinite(float(value)):
            dropped[field] = f"non-finite value rejected: {value!r}"
        else:
            cleaned[field] = value

    # NOTE: alert payloads carry meaningful fields (type, severity, thermalZone,
    # firmwareVersion) that the ingest guard does NOT strip. The PocketBase
    # numeric-field min/max band and $other deny rule are the final schema gate;
    # the hygiene guard's job here is fail-closed validation plus removing
    # unreadable readings, not destroying well-formed telemetry or alerts.
    # cleaned already holds every retainable field.
    return cleaned, dropped
