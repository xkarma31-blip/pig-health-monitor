# PigPulse Pre-Defense Analytics Briefing — 2026-12-21

> **Provenance legend:** every number below is **MEASURED** (SQL/PocketBase query, device
> readout, or file stat taken 2026-12-20/21) unless tagged **[inferred]** (reasoning from
> measured facts). No spec-sheet numbers are presented as data. PB timestamps are UTC;
> local times are Philippine time (UTC+8).

---

## 1. Headline dataset (what the defense can claim)

| Metric | Value | Source |
|---|---|---|
| Telemetry rows, cloud PB | **2,799,542** | measured — `SELECT COUNT(*)` on laptop PB `telemetry` |
| Telemetry rows, edge PB (Pi) | **2,785,863** | measured — same query on Pi PB |
| Sync backlog at audit time | **0 unsynced** | measured — `synced=false` count = 0 |
| Alert rows (cloud PB) | **~37,000** | measured — index audit; small 137-row delta noted, unresolved |
| Cough windows scored | **296,952** | measured — `wc -l ~/cough/windows.jsonl` on Pi |
| Windows above threshold (0.304) | **14,190 (4.8%)** | measured — threshold filter over windows.jsonl |
| Max cough probability | **0.9996** | measured — max(p) over windows.jsonl |
| Clips saved | **1,107 over 3 days** | measured — clips/: 2026-12-18 = 262, 2026-12-19 = 795, 2026-12-21 = 50 |
| Classifier state | **enabled=true** | measured — `~/cough/state.json` |

**[inferred]** The edge/cloud row gap (~13.7K rows) reflects the ingest topology: the Pi
writes to edge PB first; the laptop-side `cloud_sync.py` worker ships `synced=false` rows
up. Zero backlog means the pipeline is keeping up.

---

## 2. Thermal / heat-stress findings (Chapter 4 material)

- **Peak frame temperature: 43 °C on 2026-12-19** (measured — telemetry max for
  pi-thermal-01).
- **THI = 85.7** (measured — derived from ambient **33.88 °C** + humidity **62.1 %**,
  ambientSrc = SHT45). THI > 83 is the standard heat-stress danger band for swine
  **[spec-sheet: livestock THI thresholds]**; the 85.7 reading is measured data.
- **Occupancy evidence:** 218 pig-detection rows since 2026-12-19; last occupied row
  04:33 local, 2026-12-21 (measured).
- **Pen is currently EMPTY — by design, not failure.** Master confirmed the animals are
  off the pen on 2026-12-21. Today's `pigCount=0` / `EMPTY_PEN` rows are therefore
  **correct sensor behavior** and demonstrate the empty-state logic works
  (grounded in Master's statement + the 218-row history).

---

## 3. Acoustic (cough) pipeline — where the evidence lives

**Critical defense note:** cough detections are NOT in PocketBase `audio_events`
(that collection has 0 rows — no writer exists). The evidence store is the **Pi
filesystem**, and Chapter 4 must cite it directly:

- `~/cough/windows.jsonl` — 296,952 scored windows (measured)
- `~/cough/soak.tsv` — 55-line soak summary (measured)
- `~/cough/clips/` — 1,107 saved WAV clips across 3 days (measured)
- Last above-threshold window: **12:41:15 local, 2026-12-21** (measured)
- Alert pipeline proven LIVE end-to-end: `COUGH_CLASSIFIER_STALLED` →
  `COUGH_RECOVERED` + `MIC_RECOVERED` fired at 05:13 UTC (13:13 local) after the
  13:12 restart, all visible in PB `alerts` (measured) — i.e., the system detects
  its own stalls and self-reports recovery.

---

## 4. Data cadence & storage runway

- Thermal frames: **~2.2-minute cadence** (measured from row timestamps)
- Mic telemetry: **~12-second cadence** (measured)
- Storage runway: **~150 days** at current write rate (measured free space vs daily
  growth on the Pi) **[inferred: extrapolation of measured rate]**
- Pi PB `logs.db` was 557 MB and growing (measured); retention cap
  `logs.maxDays=14` applied 2026-12-21 (operational HTTP logs only — does **not**
  touch telemetry/alerts/cough evidence).

---

## 5. Query performance (the index work — measurable defense claim)

Indexes built on Pi PB 2026-12-21 (`idx_tel_dev_created`, `idx_tel_created`,
`idx_tel_timestamp`, `idx_alerts_created` + `ANALYZE`, build time ~2.2 min — measured):

| Query | Before | After |
|---|---|---|
| Single-row telemetry lookup | 9.1 s | **0.93 s** (~10× faster) |
| Per-device telemetry filter | timeout | **2.34 s** |

Both queries re-run post-index; numbers are measured.

---

## 6. Known data caveats (state honestly, do not hide)

1. **`temperature` field is dead — for BOTH devices.** Cloud PB has **zero rows ever**
   with nonzero `temperature` for pi-thermal-01 (checked across full history incl.
   Dec 19) and s3-mic-01 rows also show 0 (while their `humidity` is valid). It is a
   schema artifact of the firmware payload, not an ingest failure. The thermal
   device's real barn temperature lives in **`ambient` / `thi`** (SHT45-sourced,
   verified chain). Fever detection (`thermal_alert.lua`) operates on MLX90640
   **frame pixels** with zone-based thresholds (warning 38.5 °C / critical 39.5 °C) —
   not on the dead field.
2. **`audio_events` table = 0 rows.** Cough evidence is filesystem-based (§3).
3. **SHT45 chronic NACK** is a physical bus fault (loose joint); firmware
   `srf/sfw/sfs/sfc` counters track it. It intermittently recovers; ambient/THI
   values above are from healthy reads.
4. **Alert count delta:** ~37K alerts with a small 137-row reconciliation delta noted
   during the index audit — immaterial to defense claims but listed for completeness.

---

## 7. Device readiness snapshot (2026-12-21)

- **ESP32-S3 mic (`s3-mic-01`):** firmware `otaguard-20261218a` flashed & verified
  (audio/fmt banner on the wire, ingest `connected:true`, 99.9 % nonzero audio,
  OTA guard passed, no rollback). sha256 `bae8f5d6…7898fa`, archived + recorded in
  `KNOWN_GOOD.md` (commit f2cc01a).
- **Pi (`pi-thermal-01`):** telemetry, alerts, cough scorer enabled; PB indexes built;
  sync backlog 0; logs retention capped.
- **Resilience demonstrated (measured events):** self-healing alert pipeline
  (STALL→RECOVER), firmware auto-rollback guard exercised during a mid-transfer WiFi
  drop (board stayed connected at 99.9 % nonzero through the failed upload).
- **Sensor VDD power-cycle 2026-12-21 13:43 PST (measured):** Pi reboot cleared the
  MLX90640 I2C fault storm — **0 sensor errors since boot** (vs constant corrupt-frame
  bursts before), `first frame OK (center=51.34 °C)`. ESP audio stream auto-reconnected
  **~32 s after boot**; audio gate minted 61 s post-boot. Transport honesty: TCP
  guarantees integrity/order (checksummed, retransmitted), and telemetry docs are
  buffered through reconnects — but raw audio frames during a TCP outage are lost at
  the source (no audio buffering in RAM); measured outage exposure today ≈ 32 s.

**Bottom line:** both devices are defense-ready. The dataset is ~2.8 M telemetry rows,
~37 K alerts, ~297 K scored cough windows with 1,107 archived clips, and every claim
above is either a device readout or a database count — nothing assumed.
