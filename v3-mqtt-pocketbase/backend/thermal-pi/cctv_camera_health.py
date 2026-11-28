#!/usr/bin/env python3
"""CCTV camera reachability probe for the Pi dashboard. LOCAL ONLY.

Why: the RTSP recorder has Restart=always, but when the camera itself goes
away (link down, RTSP disabled, factory reset awaiting re-provision) the
recorder just retries forever and the dashboard only shows a broken snapshot.
This probe answers the one question that actually matters for a dead camera:
is the CAMERA reachable, and is RTSP (554) open on it?

It deliberately does NOT publish to pig/+/alerts (the Android app feed).
Camera-link state belongs on the Pi dashboard and in a local log.

Contract: /static/camera-status.json
  {"ts":..., "status":"OK|RTSP_DOWN|UNREACHABLE",
   "host":"192.168.69.2", "rtsp_554":true, "https_443":true,
   "reachable":true, "detail":"..."}
"""
from __future__ import annotations

import json
import os
import socket
import time
from pathlib import Path

HOST = os.environ.get("CCTV_HEALTH_HOST", "192.168.69.2")
RTSP_PORT = int(os.environ.get("CCTV_HEALTH_RTSP_PORT", "554"))
HTTPS_PORT = int(os.environ.get("CCTV_HEALTH_HTTPS_PORT", "443"))
CONNECT_TIMEOUT_S = 3.0

STATUS = Path("/home/pigpulse/thermal-pi/static/camera-status.json")
LOG = Path("/home/pigpulse/thermal-pi/cctv_camera_health.log")
LOG_MAX_BYTES = 1_000_000


def tcp_open(port: int) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=CONNECT_TIMEOUT_S):
            return True
    except OSError:
        return False


def inspect() -> dict:
    rtsp_open = tcp_open(RTSP_PORT)
    https_open = tcp_open(HTTPS_PORT)
    reachable = rtsp_open or https_open

    if not reachable:
        status = "UNREACHABLE"
        detail = f"Camera {HOST} unreachable (no TCP {RTSP_PORT} or {HTTPS_PORT}) - check power and WiFi"
    elif not rtsp_open:
        status = "RTSP_DOWN"
        detail = (f"Camera {HOST} is up but RTSP {RTSP_PORT} is closed - "
                  "RTSP disabled or camera needs re-provisioning")
    else:
        status = "OK"
        detail = f"Camera {HOST} reachable - RTSP {RTSP_PORT} open"

    return {
        "ts": int(time.time()),
        "status": status,
        "host": HOST,
        "rtsp_554": rtsp_open,
        "https_443": https_open,
        "reachable": reachable,
        "detail": detail,
    }


def write_status(payload: dict) -> None:
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATUS.with_suffix(STATUS.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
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


def main() -> int:
    try:
        payload = inspect()
    except Exception as exc:  # noqa: BLE001 - always publish a status file
        payload = {
            "ts": int(time.time()),
            "status": "UNREACHABLE",
            "host": HOST,
            "rtsp_554": False,
            "https_443": False,
            "reachable": False,
            "detail": f"Camera health probe failed: {type(exc).__name__}: {exc}",
        }

    try:
        write_status(payload)
    except OSError as exc:
        print(f"cctv-camera-health: could not write status: {exc}")

    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    line = (f"{stamp} {payload['status']} rtsp={int(payload['rtsp_554'])} "
            f"https={int(payload['https_443'])} {payload['detail']}")
    try:
        write_log(line)
    except OSError as exc:
        print(f"cctv-camera-health: could not write log: {exc}")
    print(line, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
