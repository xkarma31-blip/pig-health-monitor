# PigPulse — Data Export, Change and Use Record

Date compiled: 2026-11-30. This record states what was exported, what was changed, when and where it happened, and what each dataset can and cannot support. All times are Philippine time (UTC+8) unless marked UTC.

## 1. What was exported

| Item | Coverage | Pi source | Laptop copy | Telegram delivery |
|---|---|---|---|---|
| Raw MLX90640 frames | 5,753 frames, one per minute, 2026-11-24 to 2026-11-30 | `/home/pigpulse/thermal-pi/data/frames/` and `index.jsonl` | `/home/solrahk/Documents/pigpulse-thermal-frames-20261130.tgz` | message 36373 |
| Thermal telemetry | 179,765 rows, 2026-10-01 to 2026-11-30 | PocketBase `telemetry`, `deviceId=pi-thermal-01` | `Documents/PigPulse_Chapter4_Data/thermal_telemetry.csv` | inside bundle 36375 |
| Alerts | 1,515 rows | PocketBase `alerts` | `alerts_light.csv` (short messages, no frame payloads) | inside bundle 36375 |
| Cough validation | aSwine + MAP-DA metrics, model head, rebuild report, dataset tables | repo and research folders | `Documents/PigPulse_Chapter4_Data/cough_validation/` | inside bundle 36375 |
| Chapter 4 charts | daily thermal, hourly profile, capture gaps | computed from exports | `fig32_daily_thermal.png`, `fig33_hourly_profile.png`, `fig35_capture_gaps.png` | inside docx 36374 |
| Chapter 4 draft | results and discussion | computed from exports | `CHAPTER4_DRAFT.docx` and `.txt` | message 36374 |

## 2. What was changed and backed up

| Date/time | Change | Backup / rollback |
|---|---|---|
| 2026-11-29 13:51 | Hardened thermal reader deployed on Pi. Adds named bus-fault detection, zero-EEPROM rejection, one-byte I2C probe, SDA-stuck guard and FD-leak fix. Live hash `92cd0d37…`. | `/home/pigpulse/thermal-pi/mlx_reader.py.bak-20261129-135137` |
| 2026-11-30 08:39 | Current Expo web bundle deployed to the port-80 portal. Fixed stale app that called the wrong API paths. | `/root/pigpulse-backups/local-app-20261130-083950` |
| 2026-11-30 10:2x | Chapter 3 hardware figure guide produced: hardware flowchart, physical sensing layer, schematic, device views. SMART-WATT used as layout guide only. | `Documents/PigPulse_Chapter3_Hardware_Figures.docx` |
| 2026-11-30 10:3x | Chapter 4 draft and export bundle produced. | `Documents/PigPulse_Chapter4_Data/` |

No database schema was changed. No systemd unit was changed. No firmware was flashed.

## 3. Where and when distinction

The current records do **not** contain a site field. Therefore today's home operation cannot be automatically separated from barn operation.

Manual accounting decision used for the electricity calculation:

- Excluded Sunday 2026-11-29 and Monday 2026-11-30 because the system was at home.
- Counted the pen window as Saturday 2026-11-22 00:00 to Saturday 2026-11-29 00:00.
- Used the union rule: if Pi, ESP or CCTV showed life at a time, all three were counted as running.
- Result: 138.65 h assumed uptime for Pi + ESP + CCTV.
- Router not included in the device list.

Planned future fix, not yet applied:

1. Add `/etc/pigpulse/site.env` with `PIGPULSE_SITE=barn` or `home`.
2. Stamp `site` onto telemetry, alerts, frame index and CCTV segment records.
3. Add a `site` field to PocketBase collections through a migration, subject to approval.
4. Export only `site=barn` rows for capstone cost and results.

## 4. What each dataset is useful for

| Dataset | Useful for | Cannot prove |
|---|---|---|
| Raw thermal frames | replay, heatmap figures, frame-level audit, algorithm checks | temperature accuracy without a reference thermometer |
| Thermal telemetry | trends, verdict distribution, ambient relationship, uptime gaps | clinical fever ground truth |
| Alerts | alert timing, severity counts, notification fields | that every real cough or fever event was captured |
| Cough validation JSON | Chapter 4 model performance on published datasets | field playback accuracy; there was no speaker or observer test |
| Frame index gaps | downtime and capture-gap analysis | cause of every outage without journal evidence |
| Chapter 3 figure guide | thesis figures and descriptions | device dimensions; those are still NOT MEASURED |
| Chapter 4 draft | results and discussion structure | final accuracy claims until reference measurements exist |

## 5. Known limitations and pending fixes

- No calibrated reference thermometer readout and no heated target comparison, so thermal MAE, MAPE and RMSE are not claimed.
- No cough playback speaker, distance, volume or observer labels, so field cough accuracy is not claimed.
- Old enclosure files are outdated; device views must come from the current unit or current CAD.
- Raw frames are retained only 7 days, so periodic export is required.
- Pi audit found one stale `web_server.py`, two hanging admin endpoints, seven differing service files, and ten pending PocketBase migrations. These are not yet applied.
- Laptop repository is on `capstone-remediation-20261113` with uncommitted work; no branch change was made.
