# Verbatim code / config excerpts — Chapter 3 data form (2026-11-14, revised 2026-12-02)

Extracted with sed from the live repo (checkout `capstone-remediation-20261113`, not `feat/v3-mqtt-pocketbase`).
Line numbers refer to the source files at this commit.

## B11 — threshold + verdict bands  [backend/cough/cough_classifier.py]
```python
COEF = np.asarray(HEAD["coef"], dtype=np.float64)
INTERCEPT = float(HEAD["intercept"])
THRESH = float(HEAD["threshold"])
META = HEAD["meta"]

```
```python

# ------------------------------------------------------------- aggregation
VERDICT_BANDS = (
    (0.00, "QUIET",    "no window in the last 60 s crossed the threshold"),
    (0.05, "LOW",      "under 5 % of windows crossed the threshold"),
    (0.20, "ELEVATED", "5-20 % of windows crossed the threshold"),
    (1.01, "HIGH",     "over 20 % of windows crossed the threshold"),
)

```

## B12 — window/aggregation constants + gap discard  [backend/cough/cough_classifier.py]
```python
SR = 16000
WINDOW_S = 5.0
WINDOW_N = int(SR * WINDOW_S)          # 80 000 samples
AGG_WINDOW_S = 60.0
UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = 8080
# Pull native 48 kHz when we can downmix locally, so web_server stays cheap.
# 20261111: &raw=1 asks the Pi for the UNBOOSTED stream.
#
# The classifier is calibrated on the raw barn mic (threshold 0.304, FPR<=2%
# on the aSwine holdout, rebuilt 2026-11-25) and its score is NOT level-invariant. With the +32 dB
# level stage it went from a LOW verdict (mean_p 0.005) to HIGH (25% of windows
# over threshold) - false positives from a louder signal, not louder coughs.
UPSTREAM_PATH = ("/esp/stream?rate=native&raw=1" if pcm_downmix is not None
                 else "/esp/stream?rate=16000&raw=1")
LISTEN_HOST = "127.0.0.1"
LISTEN_PORT = 8096
ORT_THREADS = 2                        # the 4 Hz thermal loop keeps the other cores
# The ESP is a real-time 48 kHz source, so 80 000 samples must arrive in ~5 s
# of wall time. When the mic collapses it sends FEWER samples, not silence,
# so a slow-filling window is a window full of gaps and must be thrown away.
GAP_TOLERANCE = 1.25

```
```python
                    ST.buffered = acc.size / SR
                    enabled = ST.enabled
                while acc.size >= WINDOW_N:
                    span = time.time() - acc_t0
                    w = acc[:WINDOW_N].copy()
                    acc = acc[WINDOW_N:]
                    acc_t0 = time.time()
                    if span > WINDOW_S * GAP_TOLERANCE:
                        # 5 s of audio that took far longer than 5 s to arrive:
                        # the source dropped samples, so this window has holes.
                        with ST.lock:
```
```python
            "iso": time.strftime("%H:%M:%S", time.localtime(ts)),
            "p": round(p, 6),
            "above": bool(p >= THRESH),
            "dbfs": round(db(rms), 2),
            "peak_dbfs": round(db(float(np.max(np.abs(w)))), 2),
            "infer_ms": round(ms, 1),
```

## B13 — cough alert latch + MQTT emission  [backend/cough/cough_classifier.py:448-489]
```python
        # Cough alert: same MQTT alerts topic as thermal, so the bridge writes
        # it to PocketBase → cloud sync → app. Throttled to one per minute.
        try:
            alert_threshold = (float(ALERT_THRESHOLD_ENV)
                               if ALERT_THRESHOLD_ENV else THRESH)
        except ValueError:
            alert_threshold = THRESH
        if p >= alert_threshold:
            now_a = time.time()
            with ST.lock:
                due = now_a - ST.last_cough_alert >= COUGH_ALERT_COOLDOWN_S
                if due:
                    ST.last_cough_alert = now_a
            if due:
                msg = (f"Cough window p={p:.4f} >= {alert_threshold:.4f} at "
                       f"{time.strftime('%H:%M:%S', time.localtime(ts))}")
                if rec.get("clip"):
                    msg += f" · clip {rec['clip']}"
                alert = {
                    "type": "COUGH",
                    "deviceId": "s3-mic-01",
                    "severity": "warning",
                    "message": msg,
                    "ts": int(ts * 1000),
                    "p": round(p, 6),
                }
                # Attach the CCTV frame at the moment of the alert, same as the
                # thermal publisher does. Best-effort: a missing camera never
                # blocks the alert, but the app needs the frame to show what was
                # happening when the cough was scored. This is the "frame" field
                # the app's AlertDetail already knows how to render.
                frame = capture_frame()
                if frame:
                    alert["frame"] = frame
                try:
                    subprocess.run(
                        ["mosquitto_pub", "-h", "127.0.0.1", "-t",
                         "pig/s3-mic-01/alerts", "-m", json.dumps(alert)],
                        timeout=5, check=False,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception:
                    pass
```

## B13 / D2 — bridge T2 suppression + timestamp rule  [backend/bridge/local_bridge.py]
```python

        payload.setdefault("deviceId", device_id)
        # A device stamp (or the Pi wall clock) is an opinion, not a fact:
        # the Pi has no RTC and its clock has stepped by days. The anchor's
        # monotonic-carried timeline is the only stamp we trust, so it
        # overwrites any arriving stamp unconditionally (T2 decision).
        payload["timestamp"] = int(ANCHOR.now_ms())
        # Per-device ledger: make barn outages visible in the journal.
        seen = ANCHOR.observe(device_id)
        if seen["is_gap"]:
            log.warning("device %s resumed after %.0f s of silence",
                        device_id, seen["gap_s"])

        if channel == "telemetry":
            # Strip the pig-temperature claim, keep the raw instrument
            # values (T2 decision 2026-11-02).
            payload, dropped = apply_telemetry_guard(payload)
            if dropped:
                log.info("telemetry/%s: dropped semantic fields: %s",
                         device_id, ", ".join(sorted(dropped)))
            _submit("insert", "telemetry", payload)
        elif channel == "alerts":
            # Thermal alert rows are scene-camera claims with impossible
            # values (measured up to 476.89 "degC"). Suppress at ingest;
            # cloud_sync drains the historical backlog the same way.
            if is_thermal_alert(payload):
                log.info("alerts/%s: suppressed thermal claim row", device_id)
                return
            _submit("insert", "alerts", payload)
        elif channel == "audio":
            _submit("insert", "audio_events", payload)
        elif channel == "status":
            _submit("status", device_id, payload)

    except json.JSONDecodeError as e:
        # Keep the first 200 bytes: without them a truncated/esc-less payload
        # is undiagnosable from the error alone (see firmware jsonEscape()).
        log.error(f"Invalid JSON on {msg.topic}: {e} | payload={msg.payload[:200]!r}")
    except Exception as e:
        log.error(f"Error handling message on {msg.topic}: {e}")

```

## C1–C5 — emissivity, criteria, classification  [backend/thermal-pi/radiometry.py]
```python
W, H, N = 32, 24, 768

# --- Constants --------------------------------------------------------------
T_ZERO_K = 273.15

# Soerensen et al. 2014: pig ear base emissivity. Only used by the *forward*
# model and by the diagnostics; the live correction is owned by the driver.
EPS_EAR_BASE = 0.978
# Reflected-temperature offset. Mirrors config.TA_SHIFT (ESP: MLX_TA_SHIFT 8.0).
# The MLX90640's internal thermopile sees the scene at Ta - TA_SHIFT, which the
# driver turns into the taTr term.
```
```python
@dataclass
class PipelineConfig:
    # --- correction ownership ------------------------------------------------
    eps_driver: float = 0.95      # what mlx_reader.py hands the Melexis driver
    eps_here: float = 1.0         # MUST be 1.0; the driver already corrected
    ta_shift_c: float = DEFAULT_TA_SHIFT

    # --- zone detection ------------------------------------------------------
    delta_suspect_c: float = 1.0
    delta_fever_c: float = 1.5
    min_area_px: int = 6
    max_area_px: int = 600
    sustain_frames: int = 5
    # Absolute fever floor, SKIN domain. Must equal config.PIG_TEMP_FEVER: at
    # pen level one pixel spans a whole skin region of a pig (D110 at 2 m:
    # 17.9 x 12.8 cm), so 37.5 C is a surface-region screening value, not a
    # single-site reading. (It was 40.0 — a rectal value, unreachable on pigs.)
    absolute_fever_floor_c: float = 37.5

    # --- cross-sectional (herd) reference ------------------------------------
    # Pixels this far above the frame median are taken to be animal tissue. The
    # median of those pixels is the herd reference: what "normal" looks like in
    # THIS frame, THIS ambient, THIS distance. Needs 2+ animals to be meaningful.
    animal_offset_c: float = 3.0
    herd_min_animals: int = 3
    # Below this, no pixel can be a pig: barn floor, wall and air all read far
    # lower. Environment-relative tests (deviation from the pixel's own history)
    # are gated on it, because a fast ambient swing moves those surfaces by more
    # than the fever band.
    animal_floor_c: float = 34.0

    # --- animal vs. hot surface ----------------------------------------------
    # An animal's skin is a curved three-dimensional body: temperature falls
    # away from its hottest point in EVERY direction across the animal's own
    # footprint. An isothermal plate — sun-baked wall, heat-lamp shade, blackbody
    # reference, or a lens that has fogged over — does not: step a couple of
    # pixels into it and the reading is unchanged.
    #
    # This is a shape test, not a temperature test, and that is the point: at
    # 32x24 an ear base is 2-4 pixels, so the absolute value of a hot pixel
    # carries no information about WHAT is hot. Rejecting flat-topped maxima
    # removes inanimate heat sources from the animal census, which is what the
    # herd-relative layer is computed from.
    #
    # PROVENANCE: reasoned from surface geometry + tested against the synthetic
    # scene only. It has NOT been measured on a live pig; the value is a
    # calibration target, like the thresholds above.
    peak_falloff_c: float = 0.4
    falloff_radius_px: int = 2

    # --- baseline ------------------------------------------------------------
    baseline_window: int = 30
    baseline_warmup: int = 10

    # --- drift ---------------------------------------------------------------
    drift_enabled: bool = True
    drift_alpha: float = 0.2
    drift_calib_frames: int = 8

    # --- optics --------------------------------------------------------------
    distance_m: float = 2.0
    hfov_deg: float = HFOV_DEG_D110
    vfov_deg: float = VFOV_DEG_D110

    # --- region of interest --------------------------------------------------
    # Row range that may contain animals. Everything above is wall/ceiling and
    # is excluded so a sun-baked wall cannot masquerade as a pig.
    roi_row_min: int = 4
``````
```python
    def _classify(self, zone: dict, baseline_ready: bool,
                  herd_ref_c: float | None = None,
                  animal_like: bool = True,
                  shape_ok: bool = False) -> tuple[str, float]:
        peak = zone["peakC"]
        delta = zone["deltaC"] if zone["deltaC"] is not None else 0.0
        d_herd = zone.get("deltaHerdC")
        sustained = zone["streakFrames"] >= self.cfg.sustain_frames

        # Animal-shape evidence for THIS zone: a census core lies on it, or the
        # zone's own peak falls away in every direction. Without it a warm
        # surface that rises by the fever band is an isothermal plate, not a pig.
        shape_evidence = bool(animal_like or shape_ok)
        # Both relative layers need it: a plate the census excluded can still
        # sit 1.5 C above the herd median, and can warm against its own history.
        herd_ok = (d_herd is not None and d_herd >= self.cfg.delta_fever_c
                   and shape_evidence)
        temp_ok = bool(baseline_ready and delta >= self.cfg.delta_fever_c
                       and sustained and shape_evidence)
        abs_hot = peak >= self.cfg.absolute_fever_floor_c
        abs_hyper = peak >= self.proj["hyperthermia"]

        # Every signal that fired, not just the winning one. This is what makes
        # a verdict auditable after the fact: "FEVER" alone cannot distinguish
        # a corroborated call from a single-channel one.
        layers = []
        if abs_hyper:
            layers.append("absolute_hyperthermia")
        elif abs_hot:
            layers.append("absolute_floor")
        if herd_ok:
            layers.append("herd_relative")
        if temp_ok:
            layers.append("temporal_baseline")
        zone["layers"] = layers
        zone["animalLike"] = bool(animal_like)

        # A hot region with no animal-shape evidence cannot be attributed to
        # one. This is the 39.5 C sun-baked wall: real, hot, and not a pig. It
        # is reported as an unspecific hot spot for inspection — never as a fever.
        if abs_hot and not shape_evidence:
            zone["reason"] = "hot_surface"
            zone["corroboration"] = "none"
            return "HOTSPOT", 0.4

        if abs_hyper and (herd_ok or temp_ok):
            zone["reason"] = "absolute_hyperthermia_corroborated"
            zone["corroboration"] = "+".join(
                x for x in layers if x != "absolute_hyperthermia") or "absolute_only"
            return "HYPERTHERMIA", 1.0
        if abs_hyper:
            # Animal-shaped and at the measured plateau: an emergency does not
            # wait for a second opinion.
            zone["reason"] = "absolute_hyperthermia"
            zone["corroboration"] = "absolute_only"
            return "HYPERTHERMIA", 0.9
        if abs_hot and (herd_ok or temp_ok):
            # Corroborated: the zone is above the measured skin fever floor AND
            # either hotter than identified pennates or hotter than its own
            # recent history. That is a fever, not merely a warm reading.
            zone["reason"] = "absolute_floor_corroborated"
            zone["corroboration"] = "+".join(
                x for x in layers if x != "absolute_floor") or "absolute_only"
            return "FEVER", 0.95
        if abs_hot:
            # Temperature alone. A 39.5 C wall and a 39.5 C pig are the same
            # number in one frame, so this is a finding, not a diagnosis.
            zone["reason"] = "absolute_uncorroborated"
            zone["corroboration"] = "absolute_only"
            return "HOTSPOT", 0.5
        # Cross-sectional test: hot relative to the pennates, same frame.
        # No lag, no reliance on a stable reference region, no warm-up needed.
        if herd_ok:
            excess = d_herd - self.cfg.delta_fever_c
            zone["reason"] = "herd_relative"
            zone["corroboration"] = "herd_relative"
            return "FEVER", round(min(0.99, 0.55 + 0.1 * excess), 3)

        # Temporal test: hot relative to this pixel's own history. Catches the
        # whole herd rising together, which the cross-sectional test cannot see.
        # The animal-shape requirement applies here independently of the
        # absolute floor: a flat-topped region that warmed up by 1.5 C is a
        # surface, and it must not become a fever on the strength of its own
        # history alone.
        if not baseline_ready:
            zone["reason"] = "warmup"
            return "WARMUP", 0.0
        if temp_ok:
            span = self.cfg.delta_fever_c - self.cfg.delta_suspect_c
            base = min(1.0, (delta - self.cfg.delta_suspect_c) / max(span, 1e-6))
            area_factor = min(1.0, zone["areaPx"] / 12.0)
            zone["reason"] = "temporal_baseline"
            zone["corroboration"] = "temporal_baseline"
            return "FEVER", round(0.6 * base + 0.4 * area_factor, 3)
        if d_herd is not None and d_herd >= self.cfg.delta_suspect_c:
            zone["reason"] = "suspect_herd"
            return "SUSPECT", round(min(0.7, 0.4 + 0.1 * d_herd), 3)
        if delta >= self.cfg.delta_suspect_c:
            zone["reason"] = "suspect_temporal"
            return "SUSPECT", round(min(0.6, 0.3 + 0.1 * zone["streakFrames"]), 3)
        if self.proj["normal_min"] <= peak <= self.proj["normal_max"]:
            zone["reason"] = "normal_band"
            return "NORMAL", 1.0
        zone["reason"] = "out_of_band"
        return "UNKNOWN", 0.0
``````
```python
    for part of the window does not drag the baseline up with it.
    """

    def __init__(self, window: int = 30, warmup: int = 10):
        self.window = int(window)
        self.warmup = int(warmup)
        self._buf: deque[np.ndarray] = deque(maxlen=self.window)
        self.frames_seen = 0

    def push(self, frame_c: np.ndarray) -> bool:
        self._buf.append(np.asarray(frame_c, dtype=np.float32).copy())
        self.frames_seen += 1
        return self.ready

    @property
    def ready(self) -> bool:
        return len(self._buf) >= self.warmup

    def baseline(self) -> Optional[np.ndarray]:
        if not self._buf:
            return None
        return np.median(np.stack(self._buf, axis=0), axis=0).astype(np.float64)

```

## C1–C5 — thermal config  [backend/thermal-pi/config.py — FULL FILE]
```python
#!/usr/bin/env python3
"""
PigPulse thermal — Raspberry Pi 4B configuration
Port of firmware/esp32d0wd-pigpulse/config.h (thermal section only).

Provenance: values copied from ESP32 config.h / sensors.cpp (bench firmware).
Pi pin map is the only hardware remap (ESP GPIO21/22 → Pi header pins 3/5).
"""

import os as _os

# --- Device -----------------------------------------------------------
# Single source of truth for this node's identity.
# 2026-09-30: this was hardcoded as "PIGPULSE-RPI4B" while thermal_publish.py
# separately hardcoded "pi-thermal-01" and never imported config at all — the two
# layers disagreed and the config value was dead code. The value below is the one
# that was actually being published and stored, so switching to it changes no
# topic and no stored deviceId.
DEVICE_ID = _os.environ.get("DEVICE_ID", "pi-thermal-01")
FIRMWARE_VERSION = "0.1.0-pi"

# --- MLX90640 I2C (Raspberry Pi hardware bus) -------------------------
# Physical header: SDA = pin 3 (GPIO2), SCL = pin 5 (GPIO3) → /dev/i2c-1
I2C_BUS = "/dev/i2c-1"
MLX90640_ADDR = 0x33

# Melexis refresh codes → Hz for mlx9064x-driver frame_rate argument
# ESP config: MLX_REFRESH_RATE 0x03 = 4 Hz
REFRESH_HZ = 4.0

# ESP: MLX_EMISSIVITY 0.95f
EMISSIVITY = 0.95

# ESP: MLX_TA_SHIFT 8.0f (reflected temp guard) — applied to ambient if driver exposes Ta
TA_SHIFT = 8.0

# ESP: MLX_I2C_CLOCK_HZ 100000UL — kernel baud is set in /boot/firmware/config.txt
# dtparam=i2c_arm_baudrate=100000 (raise to 400000 only on short, stable wiring)
I2C_CLOCK_HZ = 100000

# --- Thermal thresholds (Celsius) — from config.h ---------------------
PIG_CORE_NORMAL_MIN = 38.5
PIG_CORE_NORMAL_MAX = 39.5
PIG_CORE_FEVER = 40.0
PIG_CORE_HYPERTHERMIA = 41.0

PIG_TEMP_NORMAL_MIN = 34.3
PIG_TEMP_NORMAL_MAX = 36.7
PIG_TEMP_FEVER = 37.5
PIG_TEMP_HYPERTHERMIA = 39.5

AMBIENT_COMP_ENABLE = True
AMBIENT_COMP_ALPHA = 0.3     # EMA factor
SOLAR_COMP_FACTOR = 0.1      # °C pull-down per °C ambient above 25°C
FRAME_AVERAGE_COUNT = 4

# --- Web --------------------------------------------------------------
WEB_HOST = "0.0.0.0"         # bind all interfaces (client OR AP mode)
WEB_PORT = 8080             # 80 needs root; change only if you have capabilities
STATIC_DIR = "static"

# --- Network mode -------------------------------------------------------
# Field deployment: the Pi is its OWN access point (no WAN, no router uplink).
# Clients join SSID "PigPulse" and reach the dashboard over https://192.168.69.1:8080
# The AP itself is configured OUTSIDE python — hostapd.conf + dnsmasq.conf +
# wlan0-static-ip.service (see backend/systemd/). These values exist only so
# /health can print the correct URL for the operator; they do not configure WiFi.
#   NETWORK_MODE=ap python3 web_server.py
# (`import os as _os` moved to the top of this file on 2026-09-30 so DEVICE_ID
#  could be read from the environment before it is used.)

NETWORK_MODE = _os.environ.get("NETWORK_MODE", "ap").strip().lower()  # ap | client

# Mirrors the live hostapd.conf / dnsmasq.conf / wlan0-static-ip.service values.
# Keep in sync if the AP is ever re-addressed.
AP_SSID = _os.environ.get("AP_SSID", "PigPulse")
AP_IP = _os.environ.get("AP_IP", "192.168.69.1")
WIFI_IFACE = _os.environ.get("WIFI_IFACE", "wlan0")

# --- HTTPS (self-signed; unlocks AudioWorklet on the AP origin) ---------
# Enabled via systemd drop-in (pigpulse-thermal.service.d/tls.conf).
# The phone must accept the cert once: Advanced -> Proceed (unsafe).
TLS_CERT = _os.environ.get("TLS_CERT", "")   # e.g. thermal-pi/tls.crt
TLS_KEY  = _os.environ.get("TLS_KEY", "")    # e.g. thermal-pi/tls.key
# Empty TLS_CERT => plain http on WEB_PORT.

# --- MQTT: publish the Pi as a pipeline node (see thermal_publish.py) ------
# The Pi used to be a private website: it read the sensor, drew a dashboard,
# and stopped. Every other node publishes to MQTT. This makes the Pi publish
# on the same wire contract, so its thermal data reaches PocketBase (via the
# existing local_bridge) and can then be shipped to the cloud.
MQTT_BROKER = _os.environ.get("MQTT_BROKER", "127.0.0.1")
MQTT_PORT = int(_os.environ.get("MQTT_PORT", "1883"))
THERMAL_PUBLISH_ENABLED = _os.environ.get("THERMAL_PUBLISH_ENABLED", "1") != "0"
PUBLISH_PIG_ID = _os.environ.get("PUBLISH_PIG_ID", "unassigned")

# --- Audio: ESP32-S3 barn mic (s3-mic-01) — the ONLY mic ----------------
# There is no Pi GPIO mic. The original ESP32-D0WD is decommissioned and the
# direct-wired INMP441 on the 40-pin header was removed 2026-09-29: it relied
# on dtoverlay=googlevoicehat-soundcard, which needs a physical codec chip
# that this board does not have, so every capture returned bit-exact zeros.
# The firmware pushes raw PCM over TCP :9090; esp_audio_ingest.py receives it.
# CONTRACT, re-verified 2026-09-28 10:30 against the source FLASHED to the board
#   firmware/esp32s3-mic-ambient/arduino/esp32s3_telemetry/esp32s3_telemetry.ino
#     #define SAMPLE_RATE 48000                       (line 46)
#     stereoBuf[i*2] = stereoBuf[i*2+1] = rawBuf[i]   (lines 239-240)  L/R dup
#     tcp_send(stereoBuf, samplesRead * 4)            (line 242)
# If the firmware moves, flip these two keys — ingest/status/UI all follow.
ESP_AUDIO_ENABLED = True
ESP_AUDIO_RATE = 48000             # firmware SAMPLE_RATE
ESP_AUDIO_FORMAT = "s16le"         # "s16le" (current) | "s32le" (raw I2S words)
```

## Firmware build output  [v3-mqtt-pocketbase/firmware/esp32s3-mic-ambient]

### platformio.ini
```ini
[env:esp32-s3]
platform = espressif32@7.0.1
board = esp32-s3-devkitc-1
framework = arduino
monitor_speed = 115200
upload_port = /dev/ttyACM0
lib_deps = knolleary/PubSubClient@^2.8
board_upload.flash_size = 4MB
board_build.partitions = default.csv
```

### KNOWN_GOOD.md build record (known-good-20261113-shtfinal)  [firmware/esp32s3-mic-ambient/docs/KNOWN_GOOD.md:63-64]
```text
Build: espressif32 7.0.1 / Arduino 2.0.17, `board_upload.flash_size = 4MB`.
RAM 116,900 B (35.7%) · Flash 781,485 B (59.6%) · image 781,872 B.
```

### Fresh build output 2026-12-02 (`pio run -e esp32-s3`, exit=0; log /tmp/opencode/pio_build_20261202.log)
```text
RAM:   [=         ]   35.7% (used 116972 bytes from 327680 bytes)
Flash: [======    ]   60.0% (used 786345 bytes from 1310720 bytes)
```
- new `firmware.bin` `786,720 B`, sha256 `d377d2cd6a98cfba8a65e3f8a87bb6c72da0ab3bb54d44b75699e618e5a5e06b`
- artefacts owned by `solrahk` (no root-owned files under `.pio/build/esp32-s3`)
