#!/usr/bin/env python3
"""
Pi thermal → MQTT publisher. Makes the Pi a first-class pipeline node.

Until this existed the Pi was a private website: it read the MLX90640, drew
a dashboard, and stopped. Every other device in this project (ESP32-S3, and
the retired D0WD) publishes to MQTT, and the existing local_bridge turns that
into PocketBase rows. The Pi published nothing, so its thermal data — the
whole point of a thermal camera — never entered the pipeline and could never
reach the phone.

This closes that by making the Pi publish on exactly the same wire contract
as every other node. NO new bridge code is needed: local_bridge.py already
subscribes to `pig/+/telemetry` and `pig/+/alerts` and writes them to
PocketBase with `synced: false`, which is precisely the flag
backend/workers/cloud_sync.py then ships to the cloud.

Contract (see firmware/include/PigMqttTopics.h):
    pig/{deviceId}/telemetry   -> telemetry collection
    pig/{deviceId}/alerts      -> alerts collection
    pig/{deviceId}/status      -> devices collection (LWT + heartbeat)

Payload keys intentionally match the ESP32-S3 so both device types land in
one collection with one schema. Anything PocketBase does not recognise is
DISCARDED SILENTLY, so a field added here without a migration just vanishes
with no error anywhere.
"""
from __future__ import annotations

import base64
import gzip
import json
import os
import threading
import time

import config
import thermal_alarm_gate

# The Pi is a node like any other. This id is what shows up in the
# `devices` collection and what the app filters on.
#
# 2026-09-30: this was a hardcoded literal that ignored config.DEVICE_ID, so the
# two layers disagreed about this node's identity. It now reads from config, and
# the *default* keeps the previously published id byte-for-byte — the MQTT topic
# and every stored deviceId are unchanged, only the source of truth moved.
DEVICE_ID = config.DEVICE_ID

FRAMES_DIR = os.environ.get("PIGPULSE_FRAMES_DIR", "/home/pigpulse/thermal-pi/data/frames")


def _evidence_from_frame(st: dict) -> dict:
    """Save the exact 32x24 frame that caused an alert and return its evidence.

    The base64 encoding matches the app's existing ThermalLiveView contract:
    byte = floor((temperature - 20) * 12.75), clamped to 0..255.
    Returns an empty dict when the frame is unusable — an alert must never fail
    because evidence capture failed.
    """
    pixels = st.get("pixels")
    if not isinstance(pixels, list) or len(pixels) != 768:
        return {}
    try:
        values = [float(p) for p in pixels]
    except (TypeError, ValueError):
        return {}
    ts_ms = st.get("ts") or int(time.time() * 1000)
    when = time.localtime(ts_ms / 1000.0)
    day = time.strftime("%Y%m%d", when)
    name = time.strftime("%H%M%S", when) + ".csv.gz"
    rel = f"{day}/{name}"
    try:
        folder = os.path.join(FRAMES_DIR, day)
        os.makedirs(folder, exist_ok=True)
        tmp = os.path.join(folder, name + ".tmp")
        with gzip.open(tmp, "wt", newline="") as fh:
            for row in range(24):
                fh.write(",".join(f"{v:.2f}" for v in values[row * 32:(row + 1) * 32]) + "\n")
        os.replace(tmp, os.path.join(folder, name))
    except OSError:
        pass
    byte_frame = bytes(max(0, min(255, int((v - 20.0) * 12.75))) for v in values)
    return {
        "thermalFrameFile": rel,
        "thermalFrameB64": base64.b64encode(byte_frame).decode("ascii"),
        "thermalCenterC": round(float(st.get("center", 0.0)), 2),
        "thermalMaxC": round(float(st.get("max", 0.0)), 2),
        "thermalMinC": round(float(st.get("min", 0.0)), 2),
        "thermalVerdict": str(st.get("verdict", "UNKNOWN")),
        "sourceTs": int(ts_ms),
    }

# A pig is not 38.5 °C because the room is. Publishing every 0.5 s frame is
# 172,800 rows/day per collection, which is how a device ends up starving the
# real telemetry. One summary row per PUBLISH_INTERVAL_S.
PUBLISH_INTERVAL_S = 10.0
STATUS_INTERVAL_S = 60.0

# Only publish once the sensor is actually producing a valid frame. Before
# this, values are placeholder noise from a cold sensor.
MIN_CONFIDENCE_FRAMES = 3

# Absolute physical plausibility band for a frame, in degrees Celsius. A
# marginal I2C link hands back a complete 832-word buffer of identical garbage
# words, so every pixel computes to the same absurd value (the deck once drew
# center=2257 C / max=2440 C). A real pig-surface reading lives well inside this
# band; anything past it is not a measurement and must never become the live
# frame or go on the MQTT wire.
PLAUSIBLE_MIN_C = -40.0
PLAUSIBLE_MAX_C = 80.0


def frame_is_plausible(st: dict) -> bool:
    """True only when every reported temperature is a physically possible C.

    Shared by the web loop and the publisher so the screen and the wire can
    never disagree: a frame rejected here is dropped on both sides. ``center``
    is required (a frame without it is not a frame); ``max``/``min``/``avg``/
    ``hotspot``/``ambient`` are checked whenever present.
    """
    if not isinstance(st, dict):
        return False
    if st.get("center") is None:
        return False
    for key in ("center", "max", "min", "avg", "hotspot", "ambient"):
        val = st.get(key)
        if val is None:
            continue
        try:
            f = float(val)
        except (TypeError, ValueError):
            return False
        if f != f:  # NaN is never a measurement
            return False
        if f < PLAUSIBLE_MIN_C or f > PLAUSIBLE_MAX_C:
            return False
    return True


class ThermalPublisher:
    """Fire-and-forget MQTT publisher with its own reconnecting thread.

    Deliberately does NOT block or raise into the thermal read loop: a broker
    outage must never stop the dashboard from drawing. If MQTT is down the
    frames are simply not published and the next attempt tries again.
    """

    def __init__(self) -> None:
        self.enabled = bool(getattr(config, "THERMAL_PUBLISH_ENABLED", True))
        self._lock = threading.Lock()
        self._client = None
        self._connected = False
        self._frames = 0
        self._published = 0
        self._last_error = ""
        self._last_telemetry = 0.0
        self._last_status = 0.0
        self._started = 0.0
        # Latches so a permanently-sick pig produces ONE alert, not 8,640/hour.
        self._alerted = False

    # ---------------- lifecycle ----------------
    def start(self) -> None:
        if not self.enabled:
            print("[thermal-pub] disabled (THERMAL_PUBLISH_ENABLED=0)", flush=True)
            return
        self._started = time.monotonic()
        threading.Thread(target=self._run, name="thermal-mqtt", daemon=True).start()

    def _run(self) -> None:
        try:
            import paho.mqtt.client as mqtt
        except ImportError as e:
            self._last_error = f"paho-mqtt not installed: {e}"
            print(f"[thermal-pub] DISABLED: {self._last_error}", flush=True)
            return

        broker = getattr(config, "MQTT_BROKER", "127.0.0.1")
        port = int(getattr(config, "MQTT_PORT", 1883))

        while True:
            try:
                # CallbackAPIVersion.VERSION2 is paho 2.x; the compatibility
                # shim keeps this working if the venv ever holds 1.x.
                try:
                    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                         client_id="pigpulse-pi-thermal")
                except AttributeError:
                    client = mqtt.Client(client_id="pigpulse-pi-thermal")
                client.on_connect = self._on_connect
                client.on_disconnect = self._on_disconnect
                client.will_set(
                    f"pig/{DEVICE_ID}/status",
                    json.dumps({"online": False, "deviceId": DEVICE_ID}),
                    qos=1, retain=True,
                )
                with self._lock:
                    self._client = client
                client.connect(broker, port, 60)
                client.loop_forever()
            except Exception as e:  # broker down, auth refused, DNS, …
                self._last_error = str(e)[:200]
                with self._lock:
                    self._connected = False
                    self._client = None
                print(f"[thermal-pub] mqtt error: {self._last_error} "
                      f"(retry in 10 s)", flush=True)
                time.sleep(10)

    def _on_connect(self, client, userdata, flags, rc, properties=None) -> None:
        with self._lock:
            self._connected = (rc == 0)
            if rc == 0:
                self._last_error = ""
        if rc == 0:
            print(f"[thermal-pub] connected as {DEVICE_ID}", flush=True)
            self._publish_status(True)
        else:
            print(f"[thermal-pub] connect refused rc={rc}", flush=True)

    def _on_disconnect(self, client, userdata, *args) -> None:
        with self._lock:
            self._connected = False

    # ---------------- publishing ----------------
    def _publish(self, topic_suffix: str, payload: dict, qos: int = 0,
                 retain: bool = False) -> bool:
        with self._lock:
            client = self._client
            connected = self._connected
        if client is None or not connected:
            return False
        try:
            client.publish(f"pig/{DEVICE_ID}/{topic_suffix}",
                           json.dumps(payload), qos=qos, retain=retain)
            return True
        except Exception as e:
            self._last_error = str(e)[:200]
            return False

    def _capture_frame(self) -> str:
        """Best-effort CCTV snapshot as a data URL for the alert record.

        A missing camera never blocks an alert: returns '' when the snapshot
        cannot be fetched. The frame is what the camera saw at the moment the
        alert fired, so the app can show it next to the alert.
        """
        try:
            import base64
            import ssl
            import urllib.request

            ctx = ssl._create_unverified_context()
            url = getattr(
                config, "CCTV_SNAPSHOT_URL",
                "https://127.0.0.1:8080/cctv?snapshot=1",
            )
            with urllib.request.urlopen(url, timeout=3, context=ctx) as resp:
                data = resp.read()
            if not data:
                return ""
            return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")
        except Exception:
            return ""

    def _publish_status(self, online: bool) -> None:
        # retain=True: the LWT is retained offline, so without a retained
        # online status the broker keeps serving {"online": false} forever
        # (measured 2026-11-28). The retained value must be the latest truth.
        self._publish("status", {
            "deviceId": DEVICE_ID,
            "online": online,
            "status": "online" if online else "offline",
            "type": "thermal",
            "name": "PigPulse Pi 4B (MLX90640)",
            "lastSeen": int(time.time() * 1000),
        }, qos=1, retain=True)

    def publish_frame(self, st: dict, frames_seen: int) -> None:
        """Called from web_server's thermal loop with a frame_stats dict.

        Rate-limited internally, so the caller can just call it every frame.
        """
        if not self.enabled:
            return
        now = time.monotonic()
        self._frames += 1

        # Heartbeat is independent of the data cadence, so a healthy-but-quiet
        # sensor still proves liveness.
        if now - self._last_status >= STATUS_INTERVAL_S:
            self._last_status = now
            self._publish_status(True)

        # Same guard the web loop uses: never put an implausible frame on the
        # wire, even if a future caller forgets to gate first.
        if not frame_is_plausible(st):
            return

        if frames_seen < MIN_CONFIDENCE_FRAMES:
            return

        # --- ALERTS FIRST, and NOT behind the telemetry rate limit. ---------
        # This was a real bug: the alert check used to sit after the 10 s
        # telemetry gate, so a fever onset could not raise an alert for up to
        # 10 s and was never evaluated at all if frames arrived faster than
        # the gate. A pig going from 39.0 C to 40.4 C is the event that
        # matters; it must not wait on a data-rate throttle.
        # The latch means the cost is one int compare per frame, and the
        # network I/O happens only on the transition into a fever state — so
        # a permanently sick pig produces ONE alert, not 8,640 an hour.
        flags = int(st.get("alerts", 0))
        if not flags:
            self._alerted = False
        elif not self._alerted:
            self._alerted = True
            pig = getattr(config, "PUBLISH_PIG_ID", "unassigned")
            # 2026-12-16: quote the measured animal peak, never the scene
            # centre. `alert_body_text` returns "" for an empty pen, and an
            # empty pen must never reach this branch — but if a future caller
            # sets flags by hand, this keeps the alert honest.
            body_text = thermal_alarm_gate.alert_body_text(st)
            if not body_text:
                self._alerted = False
                self._publish_skipped_no_animal = (
                    getattr(self, "_publish_skipped_no_animal", 0) + 1)
            else:
                body = round(float(st.get("animalPeakC", 0.0)), 2)
                # Capture frame at the alert: the CCTV snapshot from the Pi's
                # own web server. Best-effort — a missing camera never blocks
                # an alert.
                frame = self._capture_frame()
                evidence = _evidence_from_frame(st)
                # THERMAL_EVIDENCE is deliberately not in the bridge's
                # suppressed FEVER/HYPERTHERMIA set: the raw body-temperature
                # claim stays out of the database, while the derived verdict
                # and its exact frame are persisted as evidence. The cause text
                # remains in `message`.
                alert = {
                    "deviceId": DEVICE_ID,
                    "timestamp": int(time.time() * 1000),
                    "pigId": pig,
                    "type": "THERMAL_EVIDENCE",
                    "severity": "critical" if flags & 0x02 else "warning",
                    "message": (
                        f"THERMAL EVIDENCE — {pig} animal peak {body_text} "
                        f"({st.get('verdict', 'UNKNOWN')}) — background "
                        f"{st.get('backgroundC', '?')} C, edge "
                        f"{st.get('edgePeakC', '?')} C"
                        f"{', sun load' if st.get('sunLoad') else ''}"
                    ),
                    "bodyTemp": body,
                    "frame": frame,
                }
                alert.update(evidence)
                self._publish("alerts", alert)
                self._published += 1

        # --- TELEMETRY, rate-limited. ---------------------------------------
        if now - self._last_telemetry < PUBLISH_INTERVAL_S:
            return
        self._last_telemetry = now

        center = float(st.get("center", 0.0))
        payload = {
            "deviceId": DEVICE_ID,
            "timestamp": int(time.time() * 1000),
            "pigId": getattr(config, "PUBLISH_PIG_ID", "unassigned"),
            # `bodyTemp` is what the app treats as the pig reading; `center`
            # is the hotspot estimate. Both, so either consumer works.
            "bodyTemp": round(center, 2),
            "temperature": round(float(st.get("avg", center)), 2),
            "center": round(center, 2),
            "hotspot": round(float(st.get("hotspot", center)), 2),
            "max": round(float(st.get("max", 0.0)), 2),
            "min": round(float(st.get("min", 0.0)), 2),
            "ambient": round(float(st.get("ambient", 0.0)), 2),
            "status": st.get("verdict", "UNKNOWN"),
            "alerts": flags,
            "verdict": st.get("verdict", "UNKNOWN"),
            # Jia et al. (2020): humidity + THI must be modelled alongside
            # ambient. Carried so the fever verdict is research-auditable —
            # a high-THI frame flags the verdict as heat-stress-confounded
            # rather than a true fever.
            "humidity": (round(float(st["humidity"]), 1)
                         if st.get("humidity") is not None else None),
            "thi": (round(float(st["thi"]), 1)
                    if st.get("thi") is not None else None),
            "heatStressCon": bool(st.get("heatStressCon", False)),
            # Which thermometer produced `ambient`: the SHT45 air probe, or the
            # MLX90640's own die temperature. The two differ by ~12 C because
            # the die self-heats, so a stored row without this label cannot be
            # told apart from a real air reading. Research-audit requirement.
            "ambientSrc": st.get("ambientSrc"),
            # The radiometry pipeline's verdict (WARMUP/NORMAL/SUSPECT/FEVER/
            # HYPERTHERMIA), computed from drift-corrected zones, not from the
            # raw frame centre. It is published under its own name because the
            # bridge's thermal guard deliberately strips `verdict`/`bodyTemp`
            # (Master, 2026-11-02: a scene temperature must never be stored as
            # a pig temperature). Without this field the fever deliverable was
            # computed, shown on the dashboard, and then thrown away before it
            # reached the database — verified 2026-11-21: rows carried
            # verdict='' while /data said HYPERTHERMIA. A name the guard does
            # not know is the only way to persist the derived claim while
            # keeping the raw claim dropped.
            "pipelineVerdict": st.get("verdict", "UNKNOWN"),
            # 2026-12-16 × alarm authority. `pipelineVerdict` above is now the
            # occupancy-gated verdict, because a relative drift is not a fever:
            # it produced 30,536 FEVER alerts in six days at a median centre of
            # 36-40 C. `radiometryVerdict` keeps the pipeline's own opinion for
            # research audit, and the animal evidence travels with it so every
            # gated row can be re-derived without the frames.
            "radiometryVerdict": st.get("radiometryVerdict",
                                        st.get("verdict", "UNKNOWN")),
            "occupancyState": st.get("occupancyState"),
            "animalPeakC": st.get("animalPeakC"),
            "pigCount": st.get("pigCount"),
            "edgePeakC": st.get("edgePeakC"),
            "backgroundC": st.get("backgroundC"),
            "sunLoad": bool(st.get("sunLoad", False)),
        }
        if self._publish("telemetry", payload):
            self._published += 1

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "connected": self._connected,
            "deviceId": DEVICE_ID,
            "framesSeen": self._frames,
            "published": self._published,
            "intervalS": PUBLISH_INTERVAL_S,
            "uptimeS": int(time.monotonic() - self._started) if self._started else 0,
            "error": self._last_error or None,
        }
