# Evidence reproducibility and claim checks

Generated 2026-12-15. This file explains how to verify the Chapter 4 evidence without touching the Pi, PocketBase or raw frames.

## Primary source artifacts

- `EVIDENCE_SUMMARY.json` — combined statistics from Pi exports, saved frames and model artifacts.
- `EVIDENCE_MANIFEST.json` — SHA-256 and byte size for the final deliverables and source-code artifacts.
- `~/Documents/PigPulse_Chapter4_Final/CHAPTER4_COMPLETE_DEFENSIBLE.pdf` — final chapter with 24 figure placements.
- `~/Documents/PigPulse_Weekly_Reports/deep_stats.json` — Week 1 and Week 2 statistics with confidence intervals.
- `~/Documents/PigPulse_Alert_Effectiveness/ALERT_LOG_READABLE.txt` — all 3,075 alert rows in plain text.

## Reproduce the code validation

```bash
cd v3-mqtt-pocketbase/backend/thermal-pi
python3 -m pytest tests/test_thermal_occupancy.py tests/test_thermal_alarm_gate.py -q
# expected: 34 passed (11 occupancy + 23 alarm gate)

python3 validate_occupancy.py /tmp/opencode/all_frames \
  ~/Documents/Chapter4_VisualProof/frame_features_corrected.csv
# expected: reference_rows=11902 frames_checked=11902
#           count_mismatches=0 verdict_mismatches=0 total_mismatches=0
```

The validator reads gzipped CSV frames and never writes to the frame archive. The module `thermal_occupancy.py` is pure Python, uses a frozen `OccupancyConfig`, and exposes `evidence()` for future alert payloads. No production file is changed by these commands.

## Reproduce the 2026-12-16 refresh

Both scripts are read-only on the laptop PocketBase mirror (`deploy/pocketbase/
bin/pb_data/data.db`). They do not need the Pi, which was offline.

```bash
cd v3-mqtt-pocketbase/backend/thermal-pi/tests

python3 paper_windows_from_mirror.py
# recomputes the four paper windows from the mirror
# expected: Pilot Farm A 56,262 rows / Evaluation Farm A 40,629 rows /
#           Evaluation Farm B 28,231 rows (the published 67 was an export
#           artefact) / Evaluation Farm C 0 rows

python3 rescore_dec_alerts.py
# replays every December THERMAL_EVIDENCE frame through the alarm gate
# expected: 29,993 frames rescored, 18,274 empty pen (60.9%),
#           30,616 alerting -> 17 FEVER, 0 HYPERTHERMIA

python3 validate_alarm_gate.py
# same-corpus before/after on 11,902 raw frames
# expected: alerting verdicts 2,807 -> 35 (98.8% reduction)
```

`rescore_dec_alerts.py` depends on `thermalFrameB64` being present. It is
present for 29,993 of 30,616 December alerts. That frame **saturates at
40.0 °C** (`20 + 255/12.75`), so the replay is a valid alert/no-alert test but
cannot separate FEVER from HYPERTHERMIA; use `thermalFrameFile` (the raw
`.csv.gz`, float precision) for any temperature analysis. Measured on a 5,000
alert sample: 88 frames carry the saturation byte while 87 rows carry
`thermalMaxC > 40`.

## Claim checks (check-a-claim format)

### Claim 1
`CLAIM` The actual manuscript required a non-contact infrared thermometer comparison for thermal accuracy.
`SOURCE` `/tmp/opencode/actual-paper.txt`, Chapter 3 Data Collection and Analysis (export of the Google Docs manuscript).
`QUOTE` "To evaluate the accuracy of the thermal camera, measurements obtained from the MLX90640 will be compared with readings from a non-contact infrared thermometer."
`VERDICT` supports
`LABEL` verified-from-source
`CHANGES` A paired thermometer dataset with MAE/RMSE would change the Chapter 4 status from NOT MEASURED to measured.

### Claim 2
`CLAIM` The old FEVER/HYPERTHERMIA frame labels were verified animal fevers.
`SOURCE` `EVIDENCE_SUMMARY.json` / `frame_features_corrected.csv` (11,902 frames).
`QUOTE` "Old fever flags numbered 2807; animal-only corrected flags numbered 35; McNemar p<0.001." (summary statistic read from source JSON)
`VERDICT` contradicts
`LABEL` measured-from-export
`CHANGES` Observer labels or reference thermometer readings paired to those frames would be required to call them verified fevers.

### Claim 3
`CLAIM` Field cough accuracy was measured with observer-labelled farm windows.
`SOURCE` `/tmp/opencode/actual-paper.txt`, Chapter 3 and Chapter 4 final text.
`QUOTE` "During periods without direct observation, the system continues to collect and process sound data through its machine learning component." Chapter 4 states "No observer-labelled field cough windows exist".
`VERDICT` does not address / NOT MEASURED
`LABEL` verified-from-source
`CHANGES` A field observation log with TP/FP/FN/TN per 5-second window would allow field accuracy and false detections per hour.

## Rule for all claims

If a number is not in `EVIDENCE_SUMMARY.json`, `deep_stats.json`, `paper_window_stats.json`, `alert_summary.json`, or the raw export, it is not used in the final chapter. No spec-sheet value is presented as a device readout. No AI-generated estimate is presented as measured.
