#!/usr/bin/env python3
"""Ambient (SHT45) MQTT watcher — barn temperature/humidity, live on the dashboard.

WHY A SUBSCRIBER, NOT A POLLER:
  The SHT45 hangs off the ESP32-S3 (s3-mic-01), which publishes telemetry every
  ~1 s. The Pi's job here is only to *observe*. It must NOT connect to the ESP's
  TCP :9090 to ask — that port is single-client, and a probe would evict the
  live mic stream. MQTT is made for this: the broker is local, the topic is
  already flowing, and subscribing costs the ESP nothing.

CONTRACT (re-verified 2026-11-02 against the flashed source):
  firmware/esp32s3-mic-ambient/arduino/esp32s3_telemetry/src/esp32s3_telemetry.ino
    publish_telemetry() every 1000 ms:
      {"mic":true,"rms":..,"peak":..,"sr":48000[,"temperature":X,"humidity":Y]}
      ^ the ambient keys exist ONLY while the SHT read is fresh
        (shtValid && millis()-shtLastGood < 5000 ms) — an ESP that is online
        but silent about temperature means the SENSOR is not reporting, which
        is a different fault from the ESP being offline. The state model below
        keeps those two apart on purpose.
    LWT, retained, same topic: {"mic":false,"rms":0,"peak":0,"sr":48000}
      A late subscriber receives this immediately when the ESP is down.
    pi-thermal-01 ALSO publishes pig/pi-thermal-01/telemetry, and its payload
      carries a `temperature` key too — the MLX90640's own ambient estimate,
      NOT the SHT45 (measured on the wire 2026-11-03). Every ESP message,
      live telemetry AND the retained LWT, carries the `mic` key; the Pi's
      thermal telemetry never does. That presence is this watcher's ESP
      signature: messages without it are ignored entirely, so the SHT45 card
      can never be fed by the thermal camera (regression-tested).

STATE MODEL (what /ambient and the dashboard card show):
  mqtt-offline  Pi's broker link is down — nothing can be trusted
  no-data       connected, no ESP telemetry seen yet
  esp-offline   the ESP's last telemetry said mic:false (LWT) or is older
                than OFFLINE_S
  sht-missing   the SHT45 has produced no fresh reading — none at all, or none
                within the last OFFLINE_S while the ESP keeps publishing. The
                firmware attaches the ambient keys only while its read is
                fresh, so a silent sensor and an absent sensor both mean the
                same thing here: not reporting.
  stale         the SHT45 was reporting, but the last good read is older than
                LIVE_S (values stay on screen, marked old)
  live          ambient values are fresh (last good read within LIVE_S)

  NOTE ON THE WIRE (measured on the Pi, 2026-11-03): the ESP attaches the
  ambient keys to only SOME of its ~1 s telemetry messages (bursts of two,
  then one or two keyless ones). The state therefore keys off how long ago
  the last ambient key ARRIVED — never off whether the single latest message
  happened to carry keys. Reading the latest message flips a healthy sensor
  to sht-missing between reads; the regression test covers that.

  FRESHNESS LABELLING (effective 2026-12-18):
    — Every ambient field (temperature, humidity, thi, thiClass) is exposed
      both as a legacy flat key AND as an explicit labelled object.
    — The legacy flat keys (temperature / humidity / thi / thiClass) are
      set to ``null`` when the reading is NOT live; this means a null value
      can never be mistaken for a live number — legacy consumers see null
      instead of a stale number.
    — The explicit labelled objects (temperatureInfo / humidityInfo / thiInfo)
      carry the full freshness metadata: {value, ageS, state, source, isLive}.
    — A top-level ``freshness`` block is provided: {state, stateReason,
      ageS, live, source, updatedAtMs, thresholds:{liveS, offlineS}}.
    — ``ok`` is redefined: true ONLY when the reading is live (isLive===true).
      The old semantic of "ok = live OR stale" is removed; add
      ``isLive`` as the new explicit boolean.  Code that previously checked
      ``snapshot()["ok"]`` must now check ``snapshot()["isLive"]`` or
      ``snapshot()["freshness"]["live"]``.
    — Retained MQTT messages are flagged: source === "retained" and state
      must NOT be "live" (a retained replay is at best stale/unknown).
      The existing retained-replay guard in _on_message is reused.

Singleton contract matches esp_audio_ingest: get() / ensure_started().
"""

from __future__ import annotations

import os
import sys
import threading
import time

import config

# The tolerant parser lives in backend/bridge (single source of truth, shared
# with the Pi bridge and the workers). Resolve it relative to this file so the
# module works both run directly and imported by tests.
_BRIDGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "bridge")
if _BRIDGE_DIR not in sys.path:
    sys.path.insert(0, _BRIDGE_DIR)
# Tolerates the ESP32's trailing-comma telemetry payload. Measured on the Pi
# 2026-11-12: 60 of 61 messages were rejected by the strict parser, so the
# SHT45 readings they carried never reached this card.
from json_lenient import loads_lenient  # noqa: E402

try:
    import paho.mqtt.client as mqtt
except ImportError:  # paho is in requirements.txt; degrade, never crash
    mqtt = None  # type: ignore[assignment]

# Freshness thresholds (seconds).
#   Telemetry arrives every ~1 s; the firmware only includes ambient keys while
#   the SHT read is <5 s old, so 15 s of silence on the ambient keys is already
#   two firmware gate expiries — "stale" is generous on purpose (WiFi hiccups).
LIVE_S = 15.0
#   No telemetry at all for this long => treat the ESP as gone even without an
#   LWT (covers a network partition where the retained will is never published).
OFFLINE_S = 120.0

TOPIC = "pig/+/telemetry"


class AmbientIngest:
    """Last-known ambient state from pig/+/telemetry, with an age clock.

    FRESHNESS LABELLING (see module docstring):
      - Legacy flat keys (temperature / humidity / thi / thiClass) are null
        when the reading is NOT live; they are safe to check for "is this live?"
        because null can never be mistaken for a number.
      - Explicit labelled objects (temperatureInfo / humidityInfo / thiInfo)
        carry {value, ageS, state, source, isLive} — these are the source of
        truth for freshness-aware consumers.
      - A top-level freshness block is provided: {state, stateReason, ageS,
        live, source, updatedAtMs, thresholds:{liveS, offlineS}}.
      - ``ok`` is true ONLY when isLive is true (state == "live").
        The old semantic "ok = live OR stale" is removed.
      - Retained MQTT messages carry source === "retained" and state is
        never "live".
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._client = None
        self._thread: threading.Thread | None = None
        self._connected = False
        self._device: str | None = None
        self._mic_online: bool | None = None
        self._temperature: float | None = None
        self._humidity: float | None = None
        self._last_msg: float | None = None       # monotonic, ESP telemetry
        self._last_ambient: float | None = None   # monotonic, ambient keys only
        self._last_msg_wall: float | None = None  # unix time, for display
        self._last_ambient_wall: float | None = None
        self._msg_count = 0
        self._ambient_count = 0
        self._error = ""
        # Provenance of the values currently held, PER FIELD:
        #   True  -> the value was seeded by an MQTT retained replay
        #             (last-known, NEVER fresh)
        #   False -> the value came from a live (non-retained) publish
        # These drive snapshot()'s source label ("retained" vs "mqtt").
        self._temp_retained: bool = False
        self._hum_retained: bool = False

    # ---- lifecycle -----------------------------------------------------

    def ensure_started(self) -> None:
        if mqtt is None:
            with self._lock:
                self._error = "paho-mqtt not installed"
            return
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run, name="ambient-ingest", daemon=True
        )
        self._thread.start()

    def _run(self) -> None:
        while True:
            try:
                try:
                    client = mqtt.Client(
                        mqtt.CallbackAPIVersion.VERSION2,
                        client_id="pigpulse-pi-ambient",
                    )
                except AttributeError:  # paho 1.x
                    client = mqtt.Client(client_id="pigpulse-pi-ambient")
                client.on_connect = self._on_connect
                client.on_disconnect = self._on_disconnect
                client.on_message = self._on_message
                self._client = client
                client.connect(config.MQTT_BROKER, config.MQTT_PORT, 60)
                client.loop_forever()  # handles its own reconnect after this
            except Exception as e:  # broker down, DNS, refused — retry forever
                with self._lock:
                    self._connected = False
                    self._error = f"{type(e).__name__}: {e}"
            time.sleep(5)

    # ---- MQTT callbacks ------------------------------------------------

    def _on_connect(self, client, userdata, flags, rc, properties=None) -> None:
        ok = rc == 0  # works for VERSION1 int and VERSION2 ReasonCode
        with self._lock:
            self._connected = bool(ok)
            if ok:
                self._error = ""
        if ok:
            client.subscribe(TOPIC, qos=0)

    def _on_disconnect(self, client, userdata, *args) -> None:
        with self._lock:
            self._connected = False

    def _on_message(self, client, userdata, msg) -> None:
        try:
            payload = loads_lenient(msg.payload.decode())
        except (ValueError, UnicodeDecodeError):
            return
        if not isinstance(payload, dict):
            return

        # ESP-signature gate — see CONTRACT in the module docstring. Only the
        # ESP's messages (always `mic`-keyed, LWT included) may feed this
        # card: pi-thermal-01's thermal telemetry also carries `temperature`
        # (the MLX90640's ambient estimate) and must never pass.
        if "mic" not in payload:
            return

        parts = msg.topic.split("/")
        device = parts[1] if len(parts) >= 3 else None
        now = time.monotonic()
        wall = time.time()
        t_present = "temperature" in payload
        h_present = "humidity" in payload
        # MQTT RETAIN=1 on a received message means the broker replayed the
        # last stored payload on subscribe (our initial connect or a reconnect
        # after the broker bounced) — the RETAIN flag on a live publish is
        # cleared for existing subscribers, so True here is always a replay.
        # Its true publish time is unknown: it is last-known, NEVER fresh.
        # Measured 2026-12-17: every thermal-pi restart re-delivered the 10 h
        # old retained S3 payload and /ambient reported state=live with
        # micOnline=true until OFFLINE_S elapsed.
        retained = bool(getattr(msg, "retain", False))

        with self._lock:
            if not retained:
                self._msg_count += 1
                self._last_msg = now
                self._last_msg_wall = wall
            self._device = device
            if "mic" in payload:
                # The retained LWT (mic:false) is still a valid "ESP is down"
                # signal; the retained live payload must not claim online.
                self._mic_online = bool(payload.get("mic"))
            if t_present:
                try:
                    new_t = float(payload["temperature"])
                except (TypeError, ValueError):
                    t_present = False
                else:
                    # A replay seeds display values only if this process has
                    # no live value yet; it never overwrites a fresh reading.
                    if not retained:
                        self._temperature = new_t
                        self._temp_retained = False
                    elif self._temperature is None:
                        self._temperature = new_t
                        self._temp_retained = True
            if h_present:
                try:
                    new_h = float(payload["humidity"])
                except (TypeError, ValueError):
                    h_present = False
                else:
                    if not retained:
                        self._humidity = new_h
                        self._hum_retained = False
                    elif self._humidity is None:
                        self._humidity = new_h
                        self._hum_retained = True
            # Values are kept after they stop arriving (a glitch must not blank
            # the card) — freshness is expressed by the state, not by erasure.
            if (t_present or h_present) and not retained:
                self._ambient_count += 1
                self._last_ambient = now
                self._last_ambient_wall = wall

    # ---- readout -------------------------------------------------------

    def snapshot(self) -> dict:
        """Return the current ambient state with explicit freshness labelling.

        Returns
        -------
        dict
            A dict with the following structure (all keys are always present):

            Legacy flat keys (set to ``null`` when not live):
                temperature, humidity, thi, thiClass

            Explicit labelled objects (always carry metadata):
                temperatureInfo  := {value, ageS, state, source, isLive}
                humidityInfo     := {value, ageS, state, source, isLive}
                thiInfo          := {value, ageS, state, source, isLive}

            Top-level freshness block:
                freshness := {
                    state, stateReason, ageS, live, source,
                    updatedAtMs, thresholds: {liveS, offlineS}
                }

            ``source`` is the PROVENANCE of the held value
            ("mqtt" | "retained" | "none") — never a liveness signal.
            Liveness is ``state == "live"`` / ``isLive`` / ``freshness.live``.
            A retained replay always yields source="retained" and live=False.

            Other fields retained from prior version:
                ok, device, micOnline, msgCount, ambientCount,
                mqttConnected, mqttBroker, lastAmbientWall, error
        """
        now = time.monotonic()
        with self._lock:
            connected = self._connected
            device = self._device
            mic = self._mic_online
            temp = self._temperature
            hum = self._humidity
            last_msg = self._last_msg
            last_amb = self._last_ambient
            last_amb_wall = self._last_ambient_wall
            msg_count = self._msg_count
            ambient_count = self._ambient_count
            error = self._error
            last_msg_wall = self._last_msg_wall
            temp_retained = self._temp_retained
            hum_retained = self._hum_retained

        # Compute ages
        age_msg = (now - last_msg) if last_msg is not None else None
        age_amb = (now - last_amb) if last_amb is not None else None

        # --- State machine (identical logic to prior version) ---
        if not connected:
            state = "mqtt-offline"
        elif mic is False:
            # An explicit mic:false (retained LWT or live) beats any clock:
            # it is the ESP saying it is down, even before a live message.
            state = "esp-offline"
        elif last_msg is None:
            state = "no-data"
        elif age_msg is not None and age_msg > OFFLINE_S:
            state = "esp-offline"
        elif age_amb is None or age_amb > OFFLINE_S:
            state = "sht-missing"
        elif age_amb <= LIVE_S:
            state = "live"
        else:
            state = "stale"

        # --- THI computation (only when both temp and hum exist) ---
        thi = None
        thi_class = None
        if temp is not None and hum is not None:
            thi = round((1.8 * temp + 32.0)
                        - (0.55 - 0.0055 * hum) * (1.8 * temp - 26.0), 1)
            thi_class = ("ok" if thi < 74 else
                         "mild" if thi < 78 else
                         "moderate" if thi < 82 else "severe")

        # --- Freshness-labelled per-field objects ---
        # Each object: {value, ageS, state, source, isLive}
        #   - value: the reading we hold. It is ALWAYS returned when we hold
        #     one (stale values stay visible, they are simply marked), so a
        #     consumer can render "last known" instead of a blank.
        #   - ageS: age of the held reading in seconds (null when unknown)
        #   - state: the current state-machine value
        #   - source: PROVENANCE of the held value, not freshness:
        #       "mqtt"     -> arrived on a live (non-retained) publish
        #       "retained" -> seeded from an MQTT retained replay (last known)
        #       "none"     -> we hold no value for this field
        #   - isLive: true ONLY when state == "live"
        # Freshness is expressed by ``state`` + ``isLive`` + ``ageS``;
        # ``source`` alone must never be used to infer liveness.

        def _make_info(value, age, state_val, retained_flag):
            """Build a {value, ageS, state, source, isLive} dict for one field."""
            if value is None:
                return {
                    "value": None,
                    "ageS": None,
                    "state": state_val,
                    "source": "none",
                    "isLive": False,
                }
            source = "retained" if retained_flag else "mqtt"
            return {
                "value": value,
                "ageS": round(age, 1) if age is not None else None,
                "state": state_val,
                "source": source,
                "isLive": state_val == "live",
            }

        temp_info = _make_info(temp, age_amb, state, temp_retained)
        hum_info = _make_info(hum, age_amb, state, hum_retained)

        # THI is only valid when both temp and hum are present
        if temp is not None and hum is not None:
            thi_val = thi
            thi_age = age_amb
            thi_retained = temp_retained or hum_retained
        else:
            thi_val = None
            thi_age = None
            thi_retained = False
        thi_info = _make_info(thi_val, thi_age, state, thi_retained)

        # --- Top-level freshness block ---
        # {state, stateReason, ageS, live, source, updatedAtMs, thresholds:{liveS, offlineS}}
        freshness_age = age_amb if age_amb is not None else age_msg
        # stateReason: human-readable reason for the state
        if state == "live":
            state_reason = "reading within freshness window"
        elif state == "stale":
            state_reason = f"last ambient read {round(age_amb, 1) if age_amb is not None else '?'} s ago (> LIVE_S={LIVE_S})"
        elif state == "sht-missing":
            state_reason = "no ambient keys in recent ESP telemetry"
        elif state == "esp-offline":
            state_reason = "mic:false signal (ESP reports offline)"
        elif state == "no-data":
            state_reason = "no telemetry received yet"
        else:  # mqtt-offline
            state_reason = "MQTT broker link down"

        freshness = {
            "state": state,
            "stateReason": state_reason,
            "ageS": round(freshness_age, 1) if freshness_age is not None else None,
            "live": state == "live",
            # Provenance of the held reading, NOT freshness:
            #   "retained" -> the value was seeded by an MQTT retained replay
            #                 (last known; live is always false in that case)
            #   "mqtt"     -> the value arrived on a live publish
            #   "none"     -> we hold no reading
            "source": ("retained" if (temp_retained or hum_retained) else
                       ("mqtt" if (temp is not None or hum is not None) else "none")),
            # Wall-clock time of the last ambient read we hold (null if none).
            "updatedAtMs": int(last_amb_wall * 1000) if last_amb_wall else None,
            "thresholds": {
                "liveS": LIVE_S,
                "offlineS": OFFLINE_S,
            },
        }

        # --- ``ok`` redefined: true ONLY when isLive ---
        # The old line was:  "ok": state in ("live", "stale")
        # New:  "ok" mirrors "isLive" at the top level for backwards compat,
        #        but consumers should use "isLive" or "freshness.live".
        is_live = (state == "live")

        return {
            # --- State machine result ---
            "state": state,

            # --- isLive: true ONLY when state == "live" ---
            "isLive": is_live,

            # --- Legacy flat keys (null when not live, source of truth is the
            #     explicit labelled objects below) ---
            "temperature": temp if is_live else None,
            "humidity": hum if is_live else None,
            "thi": thi if is_live else None,
            "thiClass": thi_class if is_live else None,

            # --- Explicit labelled freshness objects ---
            "temperatureInfo": temp_info,
            "humidityInfo": hum_info,
            "thiInfo": thi_info,

            # --- Top-level freshness block ---
            "freshness": freshness,

            # ``ok`` is now an alias for ``isLive`` at the top level.
            # Old code that checked ``snapshot()["ok"]`` will still work but
            # now means "is this live?" only — stale returns false.
            "ok": is_live,

            # --- Remaining fields from prior version ---
            "device": device,
            "micOnline": mic is True and age_msg is not None and age_msg <= OFFLINE_S,
            "ageS": round(age_msg, 1) if age_msg is not None else None,
            "ambientAgeS": round(age_amb, 1) if age_amb is not None else None,
            "lastAmbientWall": last_amb_wall,
            "msgCount": msg_count,
            "ambientCount": ambient_count,
            "mqttConnected": connected,
            "mqttBroker": f"{config.MQTT_BROKER}:{config.MQTT_PORT}",
            "error": error,
        }


_ambient = AmbientIngest()


def get() -> AmbientIngest:
    return _ambient


def ensure_started() -> None:
    _ambient.ensure_started()