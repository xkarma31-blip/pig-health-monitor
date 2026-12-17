# PigPulse Defense Edition Documentation

> **Purpose:** This directory contains defense-edition documentation for PigPulse Chapters 3 and 4, with ALL CCTV/camera/video surveillance content removed per defense architecture requirements. Original source documents are untouched.

---

## What Was Removed ("Removed for the defense edition")

The following CCTV/video surveillance elements were removed from the original documents and replaced with descriptions of the deployed defense architecture:

| Removed Element | Replaced With |
|---|---|
| **Tapo C200C IP Camera** | Omitted entirely; defense architecture uses MLX90640 IR thermal sensor + INMP441 MEMS microphone only |
| **RTSP :554 streams** | Omitted; audio/thermal data flows over TCP (:9090) and MQTT (:1883) only |
| **MJPEG :8091 transcoding** | Omitted; no ffmpeg or video transcoding in the defense pipeline |
| **9 V camera power rail** | Omitted; defense architecture uses 5 V USB-C power only, no 9 V DC adapter |
| **"Branch C: VISUAL CCTV" flow references** | Replaced with "Branch C — Defense Architecture Pipeline" describing sensor modalities |
| **CCTV feeds in dashboard** | Replaced with "without CCTV streams" — dashboard shows thermal maps, cough confidence, THI, alerts via PocketBase Realtime |
| **Camera in hardware table/description/"often missed" bullet** | Replaced with explicit "No CCTV camera" entry |
| **IP camera references in PNG diagram OCR** | Redrawn diagrams with camera elements removed (see diagram notes below) |
| **Full CCTV pipeline descriptions** | Replaced with defense architecture: Raspberry Pi 4B + MLX90640 + ESP32-S3 + INMP441 + GY-SHT45 |

---

## Directory Structure

```
defense-edition/
├── chapter3/
│   ├── PigPulse_Chapter3_Defense_Edition.md    # Chapter 3 defense edition (CCTV-free)
│   └── diagrams/                               # Redrawn PNGs (01, 02a, 02b, 03)
│       ├── 01_hardware_flowchart.png
│       ├── 02a_physical_sensing_layer.png
│       ├── 02b_hardware_block_diagram.png
│       └── 03_schematic_diagram.png
├── chapter4/
│   └── CHAPTER4_DEFENSE_EDITION.txt            # Chapter 4 defense edition (CCTV-free, numeric figures preserved)
├── README.md                                    # This file
└── figures/                                     # Optional: any new rendered diagrams
```

---

## Chapter 3 Defense Edition

**File:** `chapter3/PigPulse_Chapter3_Defense_Edition.md`

- Complete rewrite with all CCTV/video surveillance references removed
- Defense architecture described: Raspberry Pi 4B (`pi-thermal-01`) + MLX90640 IR over I2C-1 at 4 Hz + `thermal_alarm_gate.py` + ESP32-S3 (`s3-mic-01`) + INMP441 I2S audio + TCP :9090 audio ingest + MQTT :1883 + PocketBase :8090 + cloud_sync + Expo app dashboard
- **Zero mentions** of: CCTV, Tapo C200C, IP camera, RTSP :554, MJPEG :8091, ffmpeg transcoding, snapshot/frame capture, video feeds in dashboard
- Thresholds marked with `[MEASURED]` or `[analysis]` citations from backend/thermal-pi/thermal_alarm_gate.py
- Alarm authority: `thermal_alarm_gate` (Pi), not ESP32-S3
- Power supply: 5 V USB-C only; **no 9 V DC adapter** required

---

## Chapter 4 Defense Edition

**File:** `chapter4/CHAPTER4_DEFENSE_EDITION.txt`

- Preserves **every numeric figure verbatim** from the original
- Only CCTV-related sentences removed (the "CCTV JPEG data URL" line and any other CCTV mentions)
- All thresholds, row counts, percentages, latency ms values, model metrics remain identical to original
- Defense-position statements added alongside existing "NOT MEASURED" designations
- Original chapter structure, headings, tables, and formulas fully preserved

---

## Diagram Redrawing

Four flow/block/schematic diagrams were redrawn as new matplotlib/PIL images with camera elements removed:

| Diagram | Original Size | Description |
|---|---|---|
| `01_hardware_flowchart.png` | 2800×3520 | Hardware system flowchart — CCTV elements removed, pipeline arrows preserved |
| `02a_physical_sensing_layer.png` | 2640×2920 | Physical sensing layer diagram — no Tapo C200C, no RTSP/MJPEG |
| `02b_hardware_block_diagram.png` | 2800×1840 | Hardware block diagram — no camera hardware, no 9 V power rail |
| `03_schematic_diagram.png` | 2920×2040 | Schematic diagram — no Tapo C200C entry, no RTSP streams |

Diagram `04` (orthographic views) is **omitted from the defense edition** with explanation in the README, as these are device renderings that may or may not include camera features. The individual view PNGs are referenced but not included in this lightweight defense set.

---

## Verification

- **OCR verification pending:** tesseract/run on all generated PNGs to confirm zero hits of camera/CCTV/Tapo/RTSP/video terms (except in this "Removed for the defense edition" list)
- **git status:** should show ONLY new untracked files under `defense-edition/`
- **git diff --stat:** must be empty (original documents untouched)
- **No new top-level directories in $HOME:** all files under `v3-mqtt-pocketbase/docs/defense-edition/`
- **No sudo, no npm/pip installs** used in creation

---

## Original Documents (untouched)

- `/home/solrahk/pig-health-monitor/v3-mqtt-pocketbase/docs/diagrams/chapter3-hardware/PigPulse_Chapter3_Hardware_Documentation.md` — original Chapter 3 (CCTV-rich, unchanged)
- `/home/solrahk/Documents/PigPulse_Chapter4_Final/CHAPTER4_COMPLETE_DEFENSIBLE.txt` — original Chapter 4 (unchanged)
- `/home/solrahk/Documents/PigPulse_Chapter4_Final/CHAPTER4_REFRESH_20261216.md` — original Chapter 4 refresh (unchanged)

---

## Key Thresholds (from backend/thermal-pi/thermal_alarm_gate.py)

| Threshold | Value | Source |
|---|---|---|
| FEVER_ALERT_C | 40.0 °C | `[MEASURED]` |
| HYPERTHERMIA_ALERT_C | 41.0 °C | `[MEASURED]` |
| SUSPECT_ALERT_C | 38.5 °C | `[MEASURED]` |

Alarm authority: `thermal_alarm_gate.py` running on Raspberry Pi 4B (`pi-thermal-01`), NOT ESP32-S3.