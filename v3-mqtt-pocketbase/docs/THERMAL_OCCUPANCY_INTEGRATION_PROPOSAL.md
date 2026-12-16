# Thermal Occupancy Stage — Integration Record (APPLIED 2026-12-16)

Date: 2026-12-15, applied 2026-12-16. Status: **live in the frame path.**
`thermal_alarm_gate.py` calls this module once per frame in `web_server.py`,
and the gate now owns `verdict` and `alerts`. The radiometry verdict is kept as
`radiometryVerdict` for audit. Telemetry and alert payloads carry the evidence,
with the schema migration `1800400000_updated_telemetry_add_occupancy_evidence.js`.

Measured after applying it, on the real December alert stream (29,993 stored
frames replayed): 18,274 alerts had no animal in the pen (60.9%), 11,597 had an
animal below 38.5 °C, and **17** reached 40.0 °C — a thermal-alert precision of
0.06%. On the 11,902-frame reference corpus the alerting verdicts fall from
2,807 to 35 (98.8%).

## Original proposal (unchanged, for the rationale)

## New files added

- `backend/thermal-pi/thermal_occupancy.py`
- `backend/thermal-pi/tests/test_thermal_occupancy.py`
- `backend/thermal-pi/validate_occupancy.py`
- this proposal document

## Validation proof

```text
pytest tests/test_thermal_occupancy.py -q
11 passed

python3 validate_occupancy.py /tmp/opencode/all_frames \
  ~/Documents/Chapter4_VisualProof/frame_features_corrected.csv
reference_rows=11902 frames_checked=11902
count_mismatches=0 verdict_mismatches=0 total_mismatches=0
```

The module now exposes `OccupancyConfig` (frozen, tunable thresholds), `blob_areas`, `blob_peaks` and `evidence()` for alert/telemetry payloads. Defaults reproduce the validated reference exactly; no raw frame is written.

The validator reads raw `.csv.gz` frames from the archive and compares the module's `animal_count` and corrected verdict against the independently computed `frame_features_corrected.csv`. It does not write to the archive.

## What the module does

1. Excludes the measured border: rows 0-2 and 21-23, columns 0-2 and 28-31.
2. Computes background as the median of interior pixels.
3. Threshold = max(SHT45 ambient + 2.0 C, background + 2.0 C).
4. Finds 4-connected components with area >= 6 pixels = animal blobs.
5. Emits `EMPTY_PEN` when no blob exists; otherwise `OCCUPIED` with animal count and animal peak.
6. Screening verdict from animal peak only: >=41 HYPERTHERMIA, >=40 FEVER, >=38.5 SUSPECT, else NORMAL.

## Evidence that motivated it

Of 11,902 saved frames:
- HYPERTHERMIA: 82.3% empty pen; mean edge max 42.16 C vs interior max 38.97 C.
- FEVER: 18.8% empty pen.
- Corrected verdicts: NORMAL 8,377; SUSPECT 2,045; EMPTY_PEN 1,445; FEVER 34; HYPERTHERMIA 1.
- COUGH alerts matched to thermal frames within 120 s: 98.1% had animal blobs (mean 1.70 pigs).

This matches published IRT practice: isolate animals from walls/floor/background, treat hot background elements as false detections, and correct for ambient before claiming fever.

## Insertion points, if approved later

1. `backend/thermal-pi/web_server.py:629` after `_frame_history.append(...)`:
   - call `analyze_frame(st["pixels"], ambient_c)` (optionally with a site config)
   - add `result.evidence()` and `thermalFrameFile` to `st`.
2. `backend/thermal-pi/thermal_publish.py:287` beside `"frame": frame`:
   - add the evidence fields from `st` to the alert payload.
3. `backend/bridge/local_bridge.py:440-442` currently suppresses FEVER/HYPERTHERMIA alerts:
   - either lift suppression deliberately or emit a separate `THERMAL_EVIDENCE` type, otherwise no thermal evidence reaches PocketBase.
4. `backend/cough/cough_classifier.py:473`:
   - add `coughClipPath`, `sourceTs`; `p` already exists on the wire.
5. PocketBase migration:
   - add optional fields `site`, `sourceTs`, `thermalFrameFile`, `thermalCenterC`, `thermalMaxC`, `thermalMinC`, `thermalVerdict`, `coughClipPath`, `p`.
   - apply to both Pi and laptop/cloud PocketBase after backups.
6. `backend/workers/readonly_pb_proxy.py:158-161`:
   - add the new names to the alerts allowlist or the app will strip them.

## Deployment gate

Do not deploy until:
- the integration diff is reviewed,
- tests pass on the Pi,
- both PocketBase instances are backed up,
- the frame saver keeps writing the same raw CSV.GZ files (no format change).
