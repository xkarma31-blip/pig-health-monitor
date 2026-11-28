#!/usr/bin/env python3
"""MLX90640 thermal liveness for the Pi dashboard. LOCAL ONLY.

Why: the thermal service can stay reachable while the sensor stops producing
valid frames. This watchdog checks both the service payload and its plain-text
health endpoint, then writes a small JSON file for the dashboard to poll.

It deliberately does NOT publish to pig/+/alerts (the Android app feed).
Thermal stalls belong on the Pi dashboard and in a local log.

Contract: /static/thermal-status.json
  {"status":"OK|STALL", "sensor_ok":true, "frame_valid":true,
   "frame_age_s":0.5, "fps":1.97, "frame_count":123, "last_error":null,
   "checked_at":1700000000, "detail":"Thermal sensor streaming at 1.97 fps"}
"""
from __future__ import annotations

import json
import os
import ssl
import time
import urllib.request
from pathlib import Path

BASE_URL = "https://127.0.0.1:8080"
DATA_URL = f"{BASE_URL}/data"
HEALTH_URL = f"{BASE_URL}/health"
STATUS = Path("/home/pigpulse/thermal-pi/static/thermal-status.json")
LOG = Path("/home/pigpulse/thermal-pi/thermal_watchdog.log")

# A healthy sensor runs at about 2 fps, so a valid frame is never this old.
FRAME_STALE_S = 120.0
HTTP_TIMEOUT_S = 5.0
LOG_MAX_BYTES = 1_000_000

SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.check_hostname = False
SSL_CONTEXT.verify_mode = ssl.CERT_NONE


def fetch_data() -> tuple[dict, str | None]:
    try:
        with urllib.request.urlopen(
            DATA_URL, timeout=HTTP_TIMEOUT_S, context=SSL_CONTEXT
        ) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        if not isinstance(payload, dict):
            return {}, "/data returned a non-object payload"
        return payload, None
    except Exception as exc:  # noqa: BLE001 - watchdog must survive every fault
        return {}, f"/data request failed: {type(exc).__name__}: {exc}"


def fetch_health() -> tuple[str, str | None]:
    try:
        with urllib.request.urlopen(
            HEALTH_URL, timeout=HTTP_TIMEOUT_S, context=SSL_CONTEXT
        ) as response:
            return response.read().decode("utf-8", errors="replace"), None
    except Exception as exc:  # noqa: BLE001 - watchdog must survive every fault
        return "", f"/health request failed: {type(exc).__name__}: {exc}"


def parse_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    value = value.strip().lower()
    if value in ("yes", "true", "1"):
        return True
    if value in ("no", "false", "0"):
        return False
    return None


def parse_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value.strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed != float("inf") else None


def parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return None


def parse_health(text: str) -> dict:
    values = {}
    prefixes = {
        "Sensor ready": "sensor_ready",
        "Frame valid": "frame_valid",
        "Frame count": "frame_count",
        "Measured FPS": "fps",
        "Frame age s": "frame_age_s",
    }
    for line in text.splitlines():
        for prefix, key in prefixes.items():
            marker = prefix + ":"
            if line.startswith(marker):
                values[key] = line[len(marker):].strip()
                break
    if "Last error:" in text:
        last_error = text.split("Last error:", 1)[1].strip()
        values["last_error"] = None if last_error.upper() in ("", "OK", "NONE") else last_error
    return values


def concise_detail(reasons: list[str], last_error: str | None, fps: float | None) -> str:
    error = last_error or ""
    if "no ACK at 0x33" in error:
        return "Thermal sensor stalled: no ACK at 0x33"
    if "not answering status polls" in error:
        return "Thermal sensor stalled: sensor is not answering status polls"
    if "I2C FAULT" in error:
        return "Thermal sensor stalled: I2C fault"
    for reason in reasons:
        if reason.startswith("thermal service unreachable"):
            return "Thermal sensor stalled: thermal service unreachable"
        if reason.startswith("last frame is"):
            return f"Thermal sensor stalled: {reason}"
        if reason == "sensor frame is invalid":
            return "Thermal sensor stalled: sensor frame is invalid"
        if reason == "sensor is not ready":
            return "Thermal sensor stalled: sensor is not ready"
        if reason == "frame age is unavailable":
            return "Thermal sensor stalled: frame age unavailable"
    if fps is not None:
        return f"Thermal sensor streaming at {fps:.2f} fps"
    return "Thermal sensor streaming"


def inspect() -> dict:
    data, data_error = fetch_data()
    health_text, health_error = fetch_health()
    health = parse_health(health_text)

    sensor_ok = parse_bool(health.get("sensor_ready"))
    frame_valid = parse_bool(health.get("frame_valid"))
    frame_age_s = parse_float(health.get("frame_age_s"))
    fps = parse_float(health.get("fps"))
    frame_count = parse_int(health.get("frame_count"))
    health_last_error = health.get("last_error")
    data_ok = data.get("ok") is True

    reasons = []
    if data_error:
        reasons.append("thermal service unreachable: " + data_error)
    if health_error:
        reasons.append("thermal service unreachable: " + health_error)
    if not data_ok and not data_error:
        reasons.append("thermal /data reports ok=false")
    if frame_valid is not True:
        reasons.append("sensor frame is invalid")
    if sensor_ok is not True:
        reasons.append("sensor is not ready")
    if frame_age_s is None:
        reasons.append("frame age is unavailable")
    elif frame_age_s > FRAME_STALE_S:
        reasons.append(f"last frame is {frame_age_s:.1f} s old")
    if any(health.get(key) is None for key in (
        "sensor_ready", "frame_valid", "frame_count", "fps", "frame_age_s"
    )):
        reasons.append("health payload is incomplete")

    data_error_text = data.get("error") if isinstance(data.get("error"), str) else None
    last_error = data_error_text or health_last_error or data_error or health_error
    status = "STALL" if reasons else "OK"
    detail = concise_detail(reasons, last_error, fps)

    return {
        "status": status,
        "sensor_ok": bool(sensor_ok),
        "frame_valid": bool(frame_valid),
        "frame_age_s": round(frame_age_s, 1) if frame_age_s is not None else None,
        "fps": round(fps, 2) if fps is not None else None,
        "frame_count": frame_count,
        "last_error": last_error,
        "checked_at": int(time.time()),
        "detail": detail,
    }


def write_status(payload: dict) -> None:
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATUS.with_suffix(STATUS.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, separators=(",", ":"), allow_nan=False),
        encoding="utf-8",
    )
    os.replace(tmp, STATUS)


def write_log(line: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    try:
        if LOG.exists() and LOG.stat().st_size >= LOG_MAX_BYTES:
            old = LOG.with_suffix(LOG.suffix + ".1")
            try:
                old.unlink()
            except FileNotFoundError:
                pass
            os.replace(LOG, old)
    except OSError:
        pass
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()


def main() -> int:
    try:
        payload = inspect()
    except Exception as exc:  # noqa: BLE001 - always publish a status file
        payload = {
            "status": "STALL",
            "sensor_ok": False,
            "frame_valid": False,
            "frame_age_s": None,
            "fps": None,
            "frame_count": None,
            "last_error": f"watchdog inspection failed: {type(exc).__name__}: {exc}",
            "checked_at": int(time.time()),
            "detail": "Thermal sensor stalled: watchdog inspection failed",
        }

    try:
        write_status(payload)
    except Exception as exc:  # noqa: BLE001 - log the failure, do not raise
        print(f"thermal-watchdog: could not write status: {type(exc).__name__}: {exc}")

    timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    line = f"{timestamp} {payload['status']} {payload['detail']}"
    try:
        write_log(line)
    except Exception as exc:  # noqa: BLE001 - stdout/journal still gets the run
        print(f"thermal-watchdog: could not write log: {type(exc).__name__}: {exc}")
    print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
