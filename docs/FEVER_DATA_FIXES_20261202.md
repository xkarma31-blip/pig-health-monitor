# PigPulse fever screening — data fixes, computation, and what the numbers actually mean

**Date:** 2026-12-02 · **Node:** `pi-thermal-01` (MLX90640, 32×24) ·
**Scope:** the 15-scenario validation matrix, the skin-domain thresholds, and the
verdict logic that consumes them.

**Read this first:** every number below comes from a *synthetic* scene whose
ground truth is exact (`tests/sim_thermal.py`). Nothing here is a measurement on
a real pig, a real barn, or this hardware. These are algorithm-behaviour results.
Field accuracy is still unmeasured, and the last section says exactly what would
have to be done to measure it.

---

## 1. What "the data" is

| File | What it contains |
|---|---|
| `backend/thermal-pi/tests/validation_results.unfixed.json` | the matrix as it stood before this pass (kept, unmodified) |
| `backend/thermal-pi/tests/validation_results.json` | the same 15 scenarios after the fixes |
| `backend/thermal-pi/tests/validate_zones.py` | generates both; every scenario declares its own expected outcome |
| `backend/thermal-pi/tests/figures/fever_thresholds.png` | the figure sheet (derivation, before/after, frame-by-frame trace) |

Each scenario runs the **legacy** path (one scalar: hottest 3×3 mean vs a fixed
threshold) and the **zone pipeline** on the identical frames, so the two columns
are comparable.

---

## 2. Defects found, and what was done about each

These were found by auditing the matrix against its own ground truth. Six were
real defects; one is a limitation that is now labelled instead of hidden.

### D1 — A hot wall was reported as a fever, and counted as a pig

`static_warm_wall_39c` raised a fever alarm on **90 of 90 frames** and the animal
census reported **5 animals in a 4-pig pen** — the 4×7 sun-baked wall was being
counted as a pig. Because the census feeds the herd reference, a wall in the
census also corrupts every herd-relative comparison.

**Cause.** The absolute layer compared a temperature and nothing else. At 32×24
an ear base is 2–4 pixels, so the *value* of a hot pixel says nothing about
*what* is hot. A 39.5 °C wall and a 39.5 °C pig are the same number in one frame.

**Fix — two parts.**

1. *Shape test in the census.* An animal's skin is a curved 3-D body: its
   thermal footprint falls away from the hottest point in **every** direction.
   An isothermal plate does not — 2 px inside a wall the reading is unchanged.
   `_falls_away()` applies that test (`peak_falloff_c = 0.4 °C`,
   `falloff_radius_px = 2`) before a local maximum is accepted as an animal.
2. *Corroboration before diagnosis.* A region above the fever floor is now
   `FEVER` only if it also rises against its own history (`temporal_baseline`)
   or is hotter than identified pennates (`herd_relative`). Temperature alone
   yields `HOTSPOT` — an inspectable finding, **not an alarm**.

**Result:** 90 → **0** fever alarms, census 5 → **4** of 4. The scene is still
reported: 90 frames carry a `HOTSPOT` advisory naming the wall's location.

> Verified in `tests/test_radiometry.py::TestThresholdDomain`:
> `test_absolute_temperature_alone_is_not_a_fever`,
> `test_hot_region_not_shaped_like_an_animal_is_never_a_fever`,
> `test_flat_topped_region_is_not_counted_as_an_animal`.

### D2 — A blind camera was reported as a fever

`camera_covered_42c` (lens covered / sensor looking at a sun-baked surface: the
whole field reads 42 °C) produced **60 fever frames** and `sensorFault: null`.

**Fix.** Scene-level sanity before any fever reasoning: most of a frame is
background and must read well below animal tissue. If the **median** pixel is
animal-warm (`≥ animal_floor_c = 34 °C`), the sensor is not looking at a pen →
`sensorFault = "scene_saturated"`, verdict `CAMERA_FAULT`, no fever alarm.

**Result:** 60 → **0** fever alarms, 60 frames of `CAMERA_FAULT`.

### D3 — The localisation metric was wrong for multi-febrile scenes

`zone_localisation_accuracy` scored every alerted zone against **only the first**
febrile animal. In `L3_herd_wide_rise_fast` all four pigs were febrile and the
pipeline found all four, yet the metric read **0.25**. The detector was right;
the measuring stick was wrong.

**Fix.** Ground truth is the set of *all* truly febrile animals; a zone is correct
if it is within 3 px of any of them. **Result:** 0.25 → **1.00** and
0.21 → **1.00** in the two all-febrile scenarios.

### D4 — No ground-truth score at all

The matrix reported alarm counts but never said whether an alarm was correct.
A reader could not tell a true positive from a false positive without
re-deriving the scenario's intent by hand.

**Fix.** Each scenario now declares `expectation` (`fever` / `no_fever` /
`fault` / `flagged`), and the run derives `observed` and `verdict`
(`true_positive` / `true_negative` / `false_positive` / `false_negative`).
`HOTSPOT` scores as correct for a no-fever scene: the pipeline pointed a human at
something warm and did **not** claim a febrile pig.

### D5 — Alarm frames flattered the detector

90 frames of one continuous false alarm read as "90 errors"; a detector that
alarms once and never stops looked no different from one that alarms on 90
separate events. **Fix:** `alarm_episodes` counts distinct 0→1 transitions,
alongside raw frames.

### D6 — Latency was computed for animals that were already febrile

`L2_hot_animal_cold_herd` reported `-160 s` and `dense_pen` reported `0 s`: the
fever was present at frame one, so "seconds after onset" has no meaning.
**Fix:** `fever_preexisting` is derived from the scenario itself, and
`detection_latency_s` is `null` rather than a negative number.

### D7 — The census was reported without its truth value

The census (`animal_count`) drives the herd reference, so its error is load-
bearing. **Fix:** `animal_count_truth` and `census_error` are recorded per
scenario. This immediately exposed that `dense_pen_20_animals` finds only **9 of
20** animals (it was 11 before the shape test) — real, and now visible.

### D8 — A provenance error in the threshold comment (not a code bug)

`config.py` attributed **36.7 °C** to PMC8541399 at 0 dpi and gave that paper's
3 dpi core temperature as 41.0 °C. Checked against the source: PMC8541399
reports max skin **35.0 °C at 2 dpi → 38.5 °C at 3 dpi**, with core
**40.1 ± 0.4 °C at 3 dpi** (41.0 °C is reached at 7 dpi). The 36.7 °C figure is
the 0-dpi point of the ASF skin trajectory **as summarised in Agriculture 2023,
13(3):520** — a secondary citation. The *numbers* used are unchanged; the
*attribution* is corrected in `config.py` and in the figure.

---

## 3. Where the four thresholds come from

All four are **skin** temperatures, from measurements on live pigs. None is a
conversion of a rectal value.

| Constant | Value | Anchor | Source |
|---|---|---|---|
| `PIG_TEMP_NORMAL_MIN` | 34.3 °C | lowest measured healthy ear-base mean, 34.3 ± 0.33 °C | Front. Vet. Sci. 2020 (PMC7204508) |
| | | 34.8 °C needle probe under ear-base skin, live sow | Soerensen et al. 2014 |
| `PIG_TEMP_NORMAL_MAX` | 36.7 °C | hottest skin before an experimental ASF fever | ASF skin trajectory, as summarised in Agriculture 2023, 13(3):520 |
| `PIG_TEMP_FEVER` | 37.5 °C | midpoint(36.7, 38.5) = 37.6, biased 0.1 °C toward specificity | derived |
| `PIG_TEMP_HYPERTHERMIA` | 39.5 °C | just under the measured 39.7–40.1 °C fever plateau | ASF skin trajectory (see D8) |

The core values are retained as `PIG_CORE_*` (38.5 / 39.5 / 40.0 / 41.0) so the
veterinary reference survives and the domain change stays testable.

**Why no fixed core→skin offset.** The offset is not constant. Across the ASF
series core rises 38.9 → 40.1 °C (+1.2) while the skin maximum rises
35.0 → 38.5 °C (+3.5): a febrile pig vasodilates and perfuses the ear harder.
Applying a constant offset would put HYPERTHERMIA roughly 2 °C too low.

**What the constants are not.** The published healthy ear-base / eye-surface
spread runs **33.6–36.3 °C** depending on instrument and site — Schmidt 2013
reports a **2.7 °C gap between two IR methods on the same pigs**. So these are a
calibration *target*, not a measured property of this herd. The design leans on
them as little as it can: two of the three layers are relative.

---

## 4. How a verdict is computed

Per frame, exactly this order:

```
frame (768 floats, already emissivity-corrected by the Melexis driver)
  │
  ├─ 1. drift compensation      corrected = frame − bias(reference region)
  ├─ 2. per-pixel rolling median (30 frames)  → baseline
  ├─ 3. deviation = corrected − baseline
  ├─ 4. scene sanity: median(corrected) ≥ 34 °C  → CAMERA_FAULT, stop
  ├─ 5. candidates: corrected ≥ min(37.5, median + 1.5)
  ├─ 6. zones: 4-connected components, 6–600 px, inside the ROI
  ├─ 7. census: local maxima that are ≥ median+3 AND fall away in 4 directions
  └─ 8. herd reference = median of the census temperatures
```

then each zone is classified:

| Condition | Verdict | Meaning |
|---|---|---|
| peak ≥ 39.5 and (herd or temporal agrees) | `HYPERTHERMIA` | at the measured plateau, corroborated |
| peak ≥ 39.5, animal-shaped | `HYPERTHERMIA` | emergency, does not wait |
| peak ≥ 37.5 and (herd or temporal agrees) | `FEVER` | above the skin floor *and* corroborated |
| peak ≥ 37.5, not animal-shaped | `HOTSPOT` | warm surface; inspect, do not diagnose |
| peak ≥ 37.5, animal-shaped, no corroboration | `HOTSPOT` | temperature alone |
| Δherd ≥ 1.5 | `FEVER` | hotter than identified pennates |
| Δtemporal ≥ 1.5 for 5+ frames | `FEVER` | hotter than its own recent history |
| Δherd ≥ 1.0 / Δtemporal ≥ 1.0 | `SUSPECT` | watch |
| inside 34.3–36.7 | `NORMAL` | in the measured healthy band |

`Δherd` is measured against the median of the **census**, not of all animal-like
pixels: a blob's Gaussian fringe drags a pixel median ~2.5 °C below the animals'
cores and made every healthy pig look "1.5 °C above the herd" (measured: 90/90
false alarms in a healthy pen).

`confidence` is a reporting weight, not a calibrated probability — it is **not**
used to make decisions.

---

## 5. Why ambient noise does not become a fever

Five mechanisms, and the measurement that backs each:

1. **Per-pixel baseline.** Each pixel is compared with its own 30-frame median.
   An ambient swing moves every pixel together, so deviations stay near zero.
   *Evidence:* `ambient_swing_open_air` (±6 °C air, no fever) → **0 alarms**;
   legacy threshold path also 0, but see (2).
2. **Drift compensation.** Sensor self-heating (Jiao et al. 2022: ±3 °C
   uncorrected, 0.3 °C after) is removed from a reference region.
   *Evidence:* `sensor_warmup_drift` (2.6 °C warm-up) → **0 alarms**, while the
   legacy scalar swallowed the drift and alarmed **31 frames**.
3. **Herd reference from the census.** "What a normal pig reads right now, at
   this ambient, from this distance" — no history needed, so it works on frame
   one and is immune to slow drift.
4. **Absolute floor, corroborated.** The floor exists for the case both relative
   tests miss (feverish since power-on), but it is no longer allowed to convict
   on its own.
5. **Learn-away guard.** A zone cannot vote its own hot pixel into the
   background: the frame is scored against a baseline that excludes it.

*Evidence for (4) under swing:* `ambient_swing_plus_fever` detections come from
`herd_relative` (60 frames), **not** from the absolute layer — which is the
honest limit described in L2 below.

---

## 6. What the matrix says now

**Outcome tally, 15 scenarios**

| | true positive | true negative | false positive | false negative |
|---|---|---|---|---|
| before | 7 | 4 | **3** | 1 |
| after | 7 | **7** | **0** | 1 |

The one remaining false negative is deliberate and unchanged: `L3_slow_rise_window_2min`
is a herd-wide fever rising so slowly that a 2-minute baseline learns it away.
The same scene with a 1-hour baseline (`L3_slow_rise_window_1h`, 900-frame
window) detects it — 404 frames, worst case 396 s after onset. That is the
documented cost of a short window, not a hidden one.

**Key per-scenario deltas**

| scenario | before | after | note |
|---|---|---|---|
| `static_warm_wall_39c` | 90 | 0 | 90 hot-spot advisories, census 4/4 |
| `static_hot_wall_44c` | 90 | 0 | same |
| `camera_covered_42c` | 60 | 0 | now `CAMERA_FAULT` |
| `double_emissivity_correction` | 90 | 6 | injected +3.9 °C corruption; flagged, not silent |
| `L3_herd_wide_rise_fast` loc | 0.25 | 1.00 | metric fix |
| `L3_slow_rise_window_1h` loc | 0.21 | 1.00 | metric fix |

**Latency** (fever onset inside the run): 96 s clean, 96 s with warm-up drift,
32 s for a fast herd-wide rise, 396 s for a slow herd-wide rise with a 1 h window.

The frame-by-frame trace shows *which* layer buys that: in `febrile_pig_clean`
the first alarm lands at **196 s with the pig at 36.4 °C** — 80 s before it
crosses the 37.5 °C absolute floor at 276 s. The herd-relative comparison, not
the threshold, is what detects it, which is why the absolute floor can afford
to be conservative.

---

## 7. Residual limitations — stated, not hidden

- **L1. Not field-validated.** No threshold here was measured on this herd. The
  synthetic scene has no real pig, no hair, no mud, no lying behaviour. Every
  number above is an upper bound on a clean model.
- **L2. The drift compensator cannot separate weather from drift.** Measured on
  this pass: with a ±6 °C air swing, the frozen reference subtracts up to
  **1.8 °C** from every pixel. The absolute floor (37.5 °C) is therefore
  unreachable under a large swing; the fever is still caught by the herd layer
  (60/60 frames), but *only* because pennates are compared with each other.
  Mitigation: an anchored reference (blackbody / thermocouple) via
  `ref_true_c`, or a narrower clamp plus an explicit "reference region moved"
  flag. **Not changed here** — it needs field data to set the clamp honestly.
- **L3. Self-referenced ground truth.** The localisation metric measures the
  detector against the simulator's own animal positions. It validates the
  measurement code; it does not validate the detector against reality.
- **L4. Dense pens undercount.** 9 of 20 animals found (11 before the shape
  test). The shape test trades census recall in crowded pens for rejecting
  inanimate heat sources. Herd-relative still needs only 3 animals, so detection
  is unaffected; the *count* is not a stock count.
- **L5. `HOTSPOT` needs a human.** A 38.5 °C pig that never moves, with fewer
  than 3 pennates visible, produces an advisory rather than a fever verdict.
  That is the deliberate cost of refusing to diagnose from temperature alone.
- **L6. The double-correction scenario is a fault injection, not a detection
  test.** The pipeline cannot know the cause; it reports 6 frames of
  hyperthermia and stops. The *guard* is that `PipelineConfig(eps_here≠1.0)`
  raises at construction.
- **L7. Threshold provenance is mixed.** 34.3 / 34.8 / 38.5 / 39.7–40.1 are
  primary sources; 36.7 is a secondary citation; the published instrument-to-
  instrument spread (33.6–36.3) is larger than some of the bands.

---

## 8. Reproduce

```bash
cd v3-mqtt-pocketbase/backend/thermal-pi

python3 tests/validate_zones.py        # 15 scenarios → validation_results.json
python3 tests/test_radiometry.py       # 39 tests
python3 tests/make_fever_figures.py    # → tests/figures/fever_thresholds.svg

# PNG (no matplotlib on the node):
cd tests/figures && chromium --headless --no-sandbox --disable-gpu \
  --hide-scrollbars --force-device-scale-factor=1.4 --window-size=1600,2280 \
  --screenshot=fever_thresholds.png file://$PWD/fever_thresholds.svg
```

Before/after comparison: this run's `validation_results.json` against
`validation_results.unfixed.json` (kept byte-for-byte from the prior state).

---

## 9. Sources

Read for this report (numbers verified against the text, not from memory):

- **PMC8541399** — *Dynamic Variations in Infrared Skin Temperature of Weaned
  Pigs Experimentally Inoculated with ASFV* (2021). Core 38.9 → 41.0 °C
  (0 → 7 dpi); max skin 35.0 °C (2 dpi) → 38.5 °C (3 dpi); core 40.1 ± 0.4 °C
  at 3 dpi; death 5–8 dpi.
- **PMC7204508 / Front. Vet. Sci. 2020** — *Skin Temperature of Slaughter Pigs
  With Tail Lesions*. Ear-base skin 34.3 ± 0.33 / 34.6 ± 0.34 / 34.7 ± 0.28 °C
  across score groups; quotes Soerensen's 34.8 °C needle-probe maximum on a
  living sow.
- **Soerensen et al. 2014** (Comput. Electron. Agric.) — pig-skin emissivity
  0.96–0.98 at shoulder, udder, ear base; 34.8 °C ear base on a live sow.
- **Schmidt et al. 2013**, J. Swine Health Prod. 21(4):203–209 — back-of-ear IRT
  median 35.19 °C vs rectal median 38.8 °C; same-pig instrument gap 2.7 °C.
- **Agriculture 2023, 13(3):520** — ASF skin trajectory 36.7 → 40.1 °C
  (secondary citation for the 36.7 °C anchor); IR correction method.
- **Sensors 2020, 20(15):4282** — ambient temperature and humidity must be
  modelled with the ROI; ROI alone is unreliable.
- **Jiao et al. 2022**, Front. Phys. 10:893131 — uncooled camera ±3 °C
  uncorrected, 0.3 °C after real-time drift compensation (drift layer).
- **PMC4337315** review — surface/ambient regressions for ear base
  (Wendt: 28.5 + 0.263·T_amb, r = 0.68), i.e. the ambient coupling the
  simulator models with a conservative 0.15 slope.
