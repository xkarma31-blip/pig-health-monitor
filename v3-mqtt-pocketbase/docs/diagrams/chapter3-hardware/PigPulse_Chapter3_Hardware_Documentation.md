# PigPulse Hardware Architecture & Technical Documentation (Chapter 3 Package)

> **Grounded against:** `/home/solrahk/pig-health-monitor/CANON.md`, `esp32s3_telemetry.ino`, `thermal-pi/config.py`, `backend/cough/README.md`, and `enclosure/recovery-20261018/revision-p/`.
> **Note:** Every pin assignment, port, IP address, threshold, and CAD nominal dimension below reflects the verified PigPulse v3 edge architecture (`feat/v3-mqtt-pocketbase`).

---

## 1. Flowchart of the Hardware (Section 3.2.1)

**Figure:** `01_hardware_flowchart.png` (*Figure 3.1. Hardware System Flowchart of the PigPulse Edge Monitoring Platform*)

### Description of the Hardware Flowchart

The PigPulse hardware system flowchart illustrates the end-to-end operational cycle of the multi-modal swine health monitoring platform, from power-on initialization through parallel edge acquisition, local screening, database persistence, and dashboard delivery.

1. **System Power-On & Gateway Initialization:** Upon receiving regulated DC power (5 V USB-C rails for the Raspberry Pi 4 Model B and ESP32-S3, and 9 V DC for the Tapo C200C camera), the Raspberry Pi 4B (`pi-thermal-01`) initializes its standalone 2.4 GHz Wi-Fi Access Point (`"PigPulse"`, subnet `192.168.69.1/24`) using `hostapd` and `dnsmasq`. Simultaneously, the Pi launches its core edge services: the Mosquitto MQTT broker (`:1883`), PocketBase database (`:8090`), thermal radiometry service (`:8080`), ONNX acoustic cough classifier (`:8096`), RTSP-to-MJPEG video transcoder (`:8091`), and local web portal (`:80`).
2. **Sensor Node & Bus Initialization:** The ESP32-S3 node (`s3-mic-01`) initializes its I²S audio interface (`GPIO 4, 5, 6`) for the INMP441 microphone at 48 kHz and its I²C bus (`GPIO 8, 9`, 100 kHz) for the GY-SHT45 environmental sensor (`0x44`). On the Raspberry Pi, `/dev/i2c-1` (`GPIO 2, 3`) initializes the MLX90640 thermal camera (`0x33`, 4 Hz). Both the ESP32-S3 (`192.168.69.15`) and the Tapo C200C (`192.168.69.2`) associate with the `"PigPulse"` Wi-Fi AP. If association or broker connection fails, the ESP32-S3 executes an auto-reconnect loop while preserving buffered audio in its 64 KB ring buffer.
3. **Parallel Multi-Modal Acquisition & Screening:** Once network links are active, three concurrent hardware pipelines execute continuously:
   - **Branch A — Acoustic & Ambient Pipeline (ESP32-S3 → Pi):** The INMP441 captures 24-bit I²S audio, applies a 40 Hz floating-point high-pass DC-blocker filter, converts samples to 48 kHz S16LE mono PCM, and streams frames over TCP (`:9090`) to `esp_audio_ingest`. The Pi computes 5-second Log-Mel STFT spectrograms and evaluates cough probability via the ONNX `Cnn14_16k` backbone and logistic regression head (`head.json`). If `P(cough) >= 0.2061`, the clip is archived and an acoustic event/alert is flagged. In parallel, the GY-SHT45 samples pen ambient temperature and humidity every 2 seconds with CRC-8 verification (retaining cached values on transient I²C NACKs), computes the Temperature-Humidity Index (THI), flags severe heat stress when `THI >= 82`, and publishes telemetry to `pig/s3-mic-01/telemetry`.
   - **Branch B — Thermal Radiometry Pipeline (Pi + MLX90640):** The Pi reads 32×24 (768-pixel) IR frames at 4 Hz over I²C-1 using consensus EEPROM voting and corrupt-frame rejection. The `ZoneFeverPipeline` applies reference drift compensation (`±2.5 °C` clamp), per-pixel baselining, and ROI zone peak extraction. If the ROI peak reaches screening thresholds (`>= 40.0 °C` FEVER or `>= 41.0 °C` HYPERTHERMIA), an elevated surface screening verdict is latched and published alongside live heatmap updates on `:8080` and MQTT (`pig/pi-thermal-01/telemetry`).
   - **Branch C — Visual CCTV Pipeline (Tapo C200C → Pi):** When the camera's RTSP stream (`:554`) answers, `ffmpeg` transcodes H.264 video into a live MJPEG feed (`:8091` / `/cctv`), writes segmented `.mp4` recordings, and supplies JPEG snapshots for critical watchdog alerts.
4. **Local-First Persistence, Optional Sync & User Output:** The `local_bridge` service subscribes to `pig/+/telemetry` and `pig/+/alerts` on Mosquitto and writes indexed records to PocketBase (`:8090`, SQLite WAL) with `synced=false`. The system operates autonomously offline at the barn; whenever a WAN, USB tether, or Tailscale uplink is available, `cloud_sync.py` replicates unsynced records using at-least-once delivery. Finally, the Expo React Native mobile/web dashboard and native Android home-screen widget render live thermal maps, cough confidence, THI comfort status, CCTV feeds, and alerts in a continuous real-time loop.

---

## 2. Physical Sensing Layer & System Block Diagram (Section 3.2.2)

**Figures:**
- `02a_physical_sensing_layer.png` (*Figure 3.2. Physical Sensing Layer, IoT Middleware, and Application Layer Architecture of PigPulse*)
- `02b_hardware_block_diagram.png` (*Figure 3.3. Hardware System Block Diagram of the PigPulse Platform*)

### Description of the Physical Sensing Layer & Block Diagram

The PigPulse system follows a **three-tier edge-first IoT architecture** paired with modular hardware subsystems so that barn monitoring remains fully functional even without internet connectivity:

1. **Physical Sensing Layer (Barn Edge Tier):**
   - **Swine Pen Subjects & Microclimate:** Non-invasive sensors observe pig surface temperature, respiratory cough acoustics, visual pen activity, and ambient pen air conditions without wearable collars or tags.
   - **Sensing Modules:**
     - **MLX90640 IR Thermal Camera (32×24):** Connected directly to the Raspberry Pi 4B over I²C-1 (`0x33`, 3.3 V) to capture pen-level radiometric heat maps at 4 Hz.
     - **INMP441 I²S MEMS Microphone:** Wired to the ESP32-S3 (`GPIO 4, 5, 6`, 3.3 V) to capture 48 kHz digital audio for cough screening.
     - **GY-SHT45 Temperature & Humidity Sensor:** Wired to the ESP32-S3 over I²C (`0x44`, `GPIO 8, 9`, 3.3 V) and mounted in an external ventilated arm to measure representative pen-air temperature, relative humidity, and THI.
     - **Tapo C200C IP Camera:** Connects wirelessly over 2.4 GHz Wi-Fi (`192.168.69.2`) to stream H.264 video via RTSP (`:554`).
   - **Edge Acquisition & Compute Nodes:** The **ESP32-S3 (`s3-mic-01`)** performs real-time I²S DMA capture, DC offset removal, ring buffering, and SHT45 polling, transmitting raw PCM audio over TCP (`:9090`) and JSON telemetry over MQTT (`:1883`). The **Raspberry Pi 4 Model B (`pi-thermal-01`)** hosts the dedicated `"PigPulse"` 2.4 GHz Wi-Fi Access Point (`192.168.69.1`), reads the MLX90640, ingests audio/video streams, and runs local AI inference.

2. **IoT Middleware & Edge AI Processing Layer:**
   - **Message Broker & Bridge:** Mosquitto (`:1883`) routes standardized `pig/{deviceId}/{telemetry,alerts,status}` messages to the Python `local_bridge` service.
   - **Edge AI & Radiometry Engines:** The ONNX `Cnn14_16k` cough classifier (`:8096`) scores 5-second Log-Mel audio windows, while `ZoneFeverPipeline` (`:8080`) performs drift-compensated thermal screening and `ffmpeg` (`:8091`) serves live MJPEG video.
   - **Persistence & Sync:** PocketBase (`:8090`, SQLite WAL mode) stores indexed `telemetry`, `alerts`, `devices`, `pigs`, and `audio_events` collections, alongside `soak.db` system health logs. When an external tether or Tailscale uplink is present, `cloud_sync.py` synchronizes records to the cloud/laptop PocketBase and OpenResty gateway.

3. **Application Layer (User Output Tier):**
   - **PigPulse Mobile & Web Dashboard:** Built with **React Native / Expo** (hosted locally on the Pi Portal at `192.168.69.1:80/app/` and compiled as an Android APK), presenting live thermal readings, cough probabilities, THI status, alerts, and CCTV streams via PocketBase Realtime SSE/REST.
   - **Native Android Home-Screen Widget:** A glanceable Kotlin `AppWidgetProvider` that polls cached state every 30 seconds in the foreground and retains the last reading with explicit freshness timestamps when offline.

4. **Power Supply & Regulation Subsystem (Block Diagram):**
   - Regulated **5 V USB-C (≥ 3 A)** powers the Raspberry Pi 4B (which supplies 3.3 V at Pin 1 for the MLX90640), **5 V USB-C (≥ 2 A, 18 AWG with 1000 µF bulk capacitor)** powers the ESP32-S3 (preventing voltage sag during 19.5 dBm Wi-Fi TX bursts), and a **9 V DC adapter** powers the Tapo C200C CCTV.

---

## 3. Schematic Diagram (Section 3.2.3)

**Figure:** `03_schematic_diagram.png` (*Figure 3.4. Schematic Diagram of the PigPulse Multi-Sensor Hardware System*)

### Hardware Pinout Mapping

| Module / Sensor | Pin / Signal | Connected To | Interface / Notes |
|---|---|---|---|
| **INMP441 MEMS Mic** | `VDD` | ESP32-S3 `3V3` | **3.3 V only** (never 5 V) |
| INMP441 MEMS Mic | `GND` & `L/R` | ESP32-S3 `GND` | `L/R -> GND` selects LEFT I²S slot |
| INMP441 MEMS Mic | `SCK` (BCLK) | ESP32-S3 `GPIO 4` | I²S bit clock (48 kHz) |
| INMP441 MEMS Mic | `WS` (LRCLK) | ESP32-S3 `GPIO 5` | I²S word select |
| INMP441 MEMS Mic | `SD` (DOUT) | ESP32-S3 `GPIO 6` | I²S serial audio data IN |
| **GY-SHT45 Sensor** | `VCC` / `GND` | ESP32-S3 `3V3` / `GND` | **3.3 V only**, addr `0x44` |
| GY-SHT45 Sensor | `SDA` / `SCL` | ESP32-S3 `GPIO 8` / `GPIO 9` | I²C @ 100 kHz (+ 4.7 kΩ pull-ups to 3.3 V) |
| **MLX90640 Thermal** | `VIN` / `GND` | Pi 4B `Pin 1 (3.3V)` / `Pin 6 (GND)` | **3.3 V only**, addr `0x33` |
| MLX90640 Thermal | `SDA` / `SCL` | Pi 4B `Pin 3 (GPIO 2)` / `Pin 5 (GPIO 3)` | `/dev/i2c-1` @ 100 kHz, 4 Hz |
| **Tapo C200C CCTV** | Wireless / Power | Pi AP `192.168.69.1` / `9V DC` | 2.4 GHz Wi-Fi (`192.168.69.2`), RTSP `:554` |

---

## 4. Front, Back, Right, Left, and Top Views of the Device (Section 3.2.4)

**Figures:**
- `04_device_orthographic_views.png` (*Combined 5-View Orthographic Technical Drawing*)
- Individual views: `04a_view_front.png`, `04b_view_back.png`, `04c_view_right.png`, `04d_view_left.png`, `04e_view_top.png`

### Mechanical & Enclosure Overview (CAD Revision P)

- **Nominal CAD Envelope:** `166.0 mm (W, incl. external SHT carrier arm; 130.0 mm main body incl. closure ears) × 48.1 mm (D) × 198.0 mm (H)`. *(Note: CAD Revision P nominal geometry; final physical print fit requires hardware caliper verification.)*
- **Front View (`-Y` Elevation):** Shows the three-part modular stack: (1) top 15° downward-angled MLX90640 thermal hood for wide pen coverage, (2) middle main electronics cover displaying the green PigPulse wordmark and status LED aperture, (3) bottom dual-port acoustic housing with mint accent rings, (4) two left-side M3 split closure ears, and (5) right-extending ventilated GY-SHT45 carrier bracket.
- **Back View (`+Y` Elevation):** Shows the continuous vertical mounting spine with rectangular strap slots for 48 mm barn pole / wall mounting, recessed M3 nut seats, and the horizontal SHT45 mount arm bolted across the upper bridge.
- **Right & Left Side Views (`+X` / `-X` Elevations):** Highlight the 15° downward optical tilt of the thermal module hood, the flush tub-and-lid parting line, the rear mounting spine thickness, the right-side SHT45 standoff bracket, and the left-side split closure ears.
- **Top View (`+Z` Plan):** Shows the thermal hood overhang depth, M3 corner fastener heads, rear mounting spine profile, and lateral offset of the external GY-SHT45 carrier keeping ambient sensing thermally isolated from internal electronics heat.

---

## 5. Component Checklist Review — Suggested Additions ("Ipa Puno")

Since you have already completed your main component list, please verify whether the following **PigPulse v3 hardware/supporting items** are included — and ensure any legacy v2 items (like `ESP32-D0WD`, `Firebase`, or `Li-Po battery` if not physically wired in the barn unit) are updated or marked clearly:

1. **GY-SHT45 Environmental Temperature & Humidity Sensor (I²C, `0x44`)** — Often missed if only the mic and thermal camera were listed; essential for THI heat-stress index and pen microclimate context.
2. **TP-Link Tapo C200C IP CCTV Camera (2.4 GHz Wi-Fi, RTSP `:554`) + 9 V DC Adapter** — Part of the live visual monitoring and alert snapshot pipeline.
3. **USB Wi-Fi Adapter / Dongle (`wlan1`, 2.4 GHz / Dual-Band)** — Used alongside the Raspberry Pi 4B's built-in Wi-Fi (`wlan0`) for AP/WAN role splitting.
4. **Regulated 5 V Power Supplies + 1000 µF Electrolytic Decoupling Capacitor (18 AWG Feed)** — Specifically **5 V ≥ 3 A USB-C** for the Raspberry Pi 4B and **5 V ≥ 2 A** with a **1000 µF bulk capacitor** on the ESP32-S3 to prevent brownout resets during 19.5 dBm Wi-Fi TX peaks.
5. **4.7 kΩ Pull-Up Resistors (×2 or ×4)** — Required on the I²C SDA/SCL lines (to 3.3 V) to prevent address NACKs on the GY-SHT45 / MLX90640 buses.
6. **3D-Printed Modular Enclosure (PETG / ASA Filament) + M3 Stainless Hex Bolts, Nuts, Washers & Pole-Mounting Straps** — Necessary mechanical hardware for barn ammonia/UV resistance and 48 mm pen-post mounting.
7. *(Check/Remove if obsolete in your draft)*: **ESP32-D0WD** (decommissioned; replaced by **ESP32-S3**), **Pi GPIO-wired INMP441** (removed; mic connects to ESP32-S3 instead), and **Li-Po 2000 mAh / ESP-NOW** (poster design concepts, not wired in the live USB-powered Wi-Fi AP rig).
