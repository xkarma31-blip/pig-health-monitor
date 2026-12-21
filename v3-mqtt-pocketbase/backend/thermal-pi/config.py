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

# --- Thermal thresholds (Celsius) — SKIN domain, measured -----------------
#
# 2026-12-02: these four values used to be the bench firmware's RECTAL numbers
# (38.5 / 39.5 / 40.0 / 41.0) compared straight against MLX90640 pixels. That
# is a category error. The camera measures emitted radiance from SKIN, and pig
# skin at the ear base sits roughly 3-5 C below core (vasoconstriction plus the
# thermal gradient across the tissue), so the old floors were above what a real
# animal can read: on live pigs the absolute layer could never fire.
#
# The core values are kept, because they are the veterinary reference every
# threshold is argued against:
PIG_CORE_NORMAL_MIN = 38.5
PIG_CORE_NORMAL_MAX = 39.5
PIG_CORE_FEVER = 40.0
PIG_CORE_HYPERTHERMIA = 41.0
#
# ...and the values actually compared against pixels are now measured skin
# temperatures. Each anchor below is a published ear-base / skin measurement on
# live pigs, not a conversion of the core numbers (the core-to-skin offset is
# NOT constant — it shrinks as fever develops, because a febrile pig vasodilates
# and perfuses the ear harder).
#
#   34.3 C  lowest measured healthy ear-base mean, 34.3 +/- 0.33 C over 4 score
#           groups on commercial slaughter pigs (Front. Vet. Sci. 2020, tail
#           lesion study, PMC7204508). Corroborated by the 34.8 C needle probe
#           under the ear-base skin of a live sow (Soerensen et al. 2014).
#   36.7 C  hottest skin temperature over ear/inguinal/neck before an
#           experimental ASF fever, i.e. the hottest a healthy animal read.
#           PROVENANCE: this is the 0-dpi value of the ASF skin trajectory as
#           summarised in Agriculture 2023, 13(3):520 (secondary citation).
#           PMC8541399 itself reports max Tsk 35.0 C at 2 dpi rising to 38.5 C
#           at 3 dpi. Both are consistent with 36.7 C as a pre-fever ceiling;
#           do not attribute the 36.7 C number to PMC8541399 directly.
#   38.5 C  the first febrile day (3 dpi) in PMC8541399, where Tcore was
#           40.1 +/- 0.4 C (it reached 41.0 C only at 7 dpi). Fever crosses
#           from 36.7 to 38.5 on the skin while core goes 38.9 -> 40.1.
#   39.7 C  the plateau at 5 dpi (39.7-40.1 C through 8 dpi).
#
# So: normal band = the measured healthy range; fever floor = the midpoint of
# the two measured classes (36.7 and 38.5 -> 37.6) biased 0.1 C toward
# specificity, because a false fever on a sun-baked surface costs trust and the
# herd-relative + temporal layers already cover the 1.5 C band below it;
# hyperthermia = just under the measured fever plateau.
#
# NOTE ON ACCURACY: the published healthy ear-base / eye-surface spread runs
# 33.6-36.3 C depending on instrument and site (Schmidt 2013 reports a 2.7 C
# gap between two IR methods on the same pigs). These constants are therefore a
# calibration TARGET, not a measured property of this herd. The pipeline is
# built to depend on them as little as possible: two of its three layers are
# relative (own history, pennates).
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
WIFI_IFACE = _os.environ.get("WIFI_IFACE", "wlan1")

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
#
# CONTRACT, re-verified 2026-11-11 against the source FLASHED to the board
#   firmware/esp32s3-mic-ambient/arduino/esp32s3_telemetry/esp32s3_telemetry.ino
#     #define SAMPLE_RATE 48000                       (line 35)
#     monoBuf[i] = (int16_t)(rawBuffer[i] >> 16)     L/R duplication REMOVED
#     tcp_enqueue((uint8_t *)monoBuf, samplesRead * 2)   <- lands here
#
# 2026-11-11: the firmware now sends TRUE MONO. It used to send S16LE stereo
# with the same sample in both channels — twice the radio airtime for exactly
# zero extra information. This ESP's lwIP is built with a 5760-byte TCP window
# (CONFIG_LWIP_TCP_WND_DEFAULT), so the throughput ceiling is window/RTT:
# ~120 KB/s at the measured 47.7 ms RTT. Stereo needs 192,000 B/s and simply
# does not fit; mono needs 96,000 B/s and does.
#
# The Pi duplicates mono back to stereo in esp_audio_ingest.to_pcm(), so the
# browser worklet, the cough classifier and the WAV recorder are all unchanged.
ESP_AUDIO_ENABLED = True
ESP_AUDIO_RATE = 48000             # firmware SAMPLE_RATE
ESP_AUDIO_FORMAT = "s16le"         # "s16le" (current) | "s32le" (raw I2S words)
ESP_AUDIO_CHANNELS = 1             # 2026-11-11: firmware sends MONO on the wire

# --- Audio LEVEL (2026-11-11) — applied ON THE PI --------------------------
# The level stage moved off the ESP and onto the Pi, because levelling is
# post-processing and post-processing belongs where the CPU is free, not on
# the radio link. The ESP sends the signal exactly as captured.
#
# Measured at the ingest before this stage existed: -46 dBFS RMS, -30 dBFS
# peak. Far too quiet to listen to or to classify.
#
# ESP_AUDIO_TARGET_DBFS  the peak the AGC aims for. -4 dBFS leaves real
#                        headroom for pig vocalisations while keeping the browser
#                        output below hard-clip territory.
# ESP_AUDIO_MAX_GAIN     the ceiling on the digital gain (32 = 30 dB). This
#                        stops a silent barn from turning the microphone's own
#                        noise floor into full-scale hiss.
# ESP_AUDIO_HP_HZ        high-pass corner for fan/rumble energy below the pig
#                        vocal range.
# ESP_AUDIO_LP_HZ        2nd-order low-pass corner for hiss above the useful
#                        barn/cough band. Applied before level detection.
ESP_AUDIO_TARGET_DBFS = -4.0
ESP_AUDIO_MAX_GAIN = 32.0
ESP_AUDIO_HP_HZ = 180.0
ESP_AUDIO_LP_HZ = 3500.0
