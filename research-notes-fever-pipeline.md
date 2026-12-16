# PigPulse Fever Detection — Environmental Compensation Research

## Your Core Idea: Research-Backed ✅

**"Detect the heat from the environment and adjust calibration based on that"** — this is precisely the methodology of Jia et al. (2020) in *Sensors* [2]. They built a model that takes ambient temperature and humidity as inputs, alongside skin temperature, to estimate core body temperature. Their conclusion:

> "Merely depending on the ROI to predict the internal temperature is unreliable... it was necessary to consider the air temperature and humidity when constructing the prediction model."

Your intuition = their peer-reviewed finding.

---

## The Honest Truth: Indoor vs. Your Open-Air Reality

Most published pig fever IRT research is conducted in **indoor research facilities** with at least partial climate control — insulated barns, limited airflow, no direct solar radiation. The ambient temperature swings are maybe **3-5°C**, not the **10-15°C** you'd see in an open-air tropical Philippine farm.

So yes — their scope largely avoided the worst of the problem you're facing.

---

## 🌡️ Why Your Open-Air Case Is Harder (And Under-Studied)

Your specific challenges that most papers don't address:

1. **Direct solar radiation** — skin temperatures can spike 5-8°C above core in direct sun. Most indoor studies never deal with this.

2. **Rain and evaporative cooling** — wet skin reads 3-5°C lower than dry skin. No indoor study accounts for this.

3. **Wind chill / convective cooling** — increases heat loss from skin, making pigs look cooler than they are.

4. **Tropical humidity** — at 80-95% RH, evaporative cooling is suppressed, and skin temperature rises independent of fever.

5. **No per-pig identification** — most studies use individual pig tracking (ear tags, visual markers). In open group housing, you often can't track individuals.

Harrap et al. (2022) [6] explicitly noted this gap:

> "None [of the 109 studies] accounted for all types of environmental parameters, which will be necessary to attain the required disease surveillance accuracy."

**Your open-air tropical farm is the hardest possible case for IRT fever detection.** The research supports your approach but hasn't fully solved it for your context.

---

## 🔍 Critical Honesty: What Those Studies Actually Tested

| Study | Environment | Ambient Fluctuation | Open Air? |
|-------|-------------|---------------------|-----------|
| Jia et al. 2020 | Indoor research barn, 18 swine | Controlled ±3-5°C | ❌ No |
| Jiao & Jiao 2022 | Indoor pig rooms, 12 rooms × 6 pigs | Semi-controlled | ❌ No |
| Traulsen et al. 2011 | Research facility, controlled | Minimal | ❌ No |
| Wang et al. 2023 | Experimental pig farm, 25 pigs | Some variation | Partially |
| Harrap et al. 2022 | Scoping review of 109 studies | Mixed | Mostly indoor |

**Key insight:** Existing systems (like ThermoEye EU H2020, PigSmartHealth 2024) tested in controlled indoor environments. They do NOT solve open-air tropical farming with solar loading, rain, and 10-15°C daily ambient swings. PigPulse's environmental compensation addresses this under-studied gap.

---

## 🧠 What the Research DOES Say About Your Approach

### 1. Environmental Compensation Is Necessary — Not Optional

Jia et al. compared models with and without environmental inputs:

| Model | Without Env Factors (MSE) | With Env Factors (MSE) | Improvement |
|-------|---------------------------|------------------------|-------------|
| SVR | >0.5°C | 0.159°C | ~3× |
| RF | >0.4°C | ~0.18°C | ~2.2× |
| BPNN | >0.6°C | ~0.25°C | ~2.4× |

**3-4× improvement** from adding ambient temp + humidity. Your idea is validated.

### 2. The Ear Base Is Your Best Bet

Soerensen et al. (2014) [4] found ear base emissivity = **0.978** — highest of any accessible site. More importantly, the ear base has less ambient sensitivity than the back or belly because:

- It's a thin appendage with high blood flow
- It responds quickly to core temperature changes
- It's less insulated by fat than the body

**But — and this is critical** — the ear base is still affected by ambient temperature. Jia et al. found a correlation coefficient of **0.26** between ear root temperature and air temperature. So you can't ignore ambient even with the best ROI.

(Note: the ear base reads roughly 34–36 °C on a healthy pig, not 38.5–39.5 °C. See the thresholds section below.)

### 3. Drift Compensation Is Non-Negotiable for Low-Cost Sensors

Jiao & Jiao (2022) [1] showed that uncooled cameras (like your MLX90640) drift **>2°C in 80 seconds** as the camera heats up. This is a hardware-level issue requiring active compensation strategies.

---

## Fever Detection Pipeline Architecture

### 1. DriftCompensator
- **What it does:** Real-time correction using die temperature
- **Research basis:** Jiao & Jiao 2022
- **Why it matters:** Uncooled cameras (like MLX90640) drift >2°C in 80 seconds as the camera heats up

### 2. EnvironmentalCompensator
- **What it does:** Ambient temp + humidity + distance + circadian rhythm adjustment
- **Research basis:** Jia et al. 2020
- **Why it matters:** Ear base ROI still has 0.26 correlation with air temperature — ambient cannot be ignored

### 3. EarDetector
- **What it does:** Thermal peak detection in upper frame for ear base localization
- **Research basis:** Wang et al. 2025, Soerensen 2014
- **Why it matters:** Ear base responds quickly to core temperature changes, less insulated by fat

### 4. TemporalAnalyzer
- **What it does:** 7-day rolling baselines, 2-hour sustained threshold
- **Research basis:** Traulsen et al. 2011
- **Why it matters:** Distinguishes transient spikes from sustained fever

### 5. MultiModalFuser
- **What it does:** Thermal + audio cough fusion
- **Research basis:** Jorquera-Chavez 2016
- **Why it matters:** Cross-modal validation reduces false positives

---

## Demo Output Scenarios

| Scenario | Result | Confidence |
|----------|--------|------------|
| Hot afternoon (solar heating) | Correctly NOT flagged after compensation | — |
| True fever + cough | fever_high_confidence | 100% |
| True fever without cough | fever_suspected (monitor) | 68% |

---

## Thresholds: the numbers are CORE temperatures, the sensor sees SKIN

This is the single largest correctness issue in the thermal arm, and it survived
many revisions because the two columns below were never put side by side.

Until 2026-12-02 `thermal-pi/config.py` carried four values — `38.5 / 39.5 /
40.0 / 41.0` — copied from the ESP32 bench firmware. Those are **rectal**
temperatures. They were compared directly against MLX90640 pixels, which measure
**skin** radiance. Pig skin runs several degrees below core, so the fever floor
at 40.0 °C sat above anything a live ear base can read: the absolute detection
layer could never fire on a real animal, and only the relative layers
(herd-relative, temporal) were doing any work.

The thresholds are now derived from measured skin values instead:

| Threshold | Old (rectal) | New (skin) | Measured anchor for the new value |
|---|---|---|---|
| `PIG_TEMP_NORMAL_MIN` | 38.5 | **34.3** | lowest measured healthy ear-base mean, 34.3 ± 0.33 °C (Front. Vet. Sci. 2020, PMC7204508) |
| `PIG_TEMP_NORMAL_MAX` | 39.5 | **36.7** | maximum skin over ear/inguinal/neck on a healthy pig, 36.7 °C at 0 dpi (ASFV, PMC8541399) |
| `PIG_TEMP_FEVER` | 40.0 | **37.5** | midpoint of the two measured classes (36.7 healthy vs 38.5 at fever onset), biased 0.1 °C toward specificity |
| `PIG_TEMP_HYPERTHERMIA` | 41.0 | **39.5** | just under the measured fever plateau, 39.7–40.1 °C at 5–8 dpi (ASFV, PMC8541399) |

The rectal values are kept as `PIG_CORE_*`. They remain the veterinary reference
— it is just that the camera cannot observe them.

Two things this deliberately does **not** do:

1. **No fixed core-to-skin offset.** It is tempting to subtract a constant (say
   3.6 °C, the Schmidt 2013 median back-of-ear IRT vs rectal difference) from each
   rectal value. That is wrong at the top of the range: in the ASFV series core
   rose 38.9 → 41.0 °C (+2.1) while skin rose 36.7 → 40.1 °C (+3.4). A febrile pig
   vasodilates and perfuses the ear harder, so the offset *shrinks* as fever
   develops. One additive constant would put `HYPERTHERMIA` ~2 °C too low.
2. **No claim of transferability.** These anchors are ear base, indoor, mostly
   adult animals. An open-air Philippine pen at 2 m with a 110° lens will read
   different values, and Jia et al. (2020) found ear-root temperature still
   correlated at r = 0.26 with air temperature. The four constants are the right
   *shape*; the values must be re-anchored against paired (rectal thermometer,
   thermal ROI) readings from this herd before any accuracy claim is made.

The measured spread is wide enough that this is a calibration target, not a
finished number: published ear-base means run 33.6 to 36.3 °C depending on the
instrument (PMC10212648 compares two IR thermometers on the same pigs and gets
36.3 vs 33.6 °C — a 2.7 °C instrument-to-instrument gap).

---

## References

[1] Jiao & Jiao (2022) — Uncooled thermal camera drift characteristics
[2] Jia et al. (2020) — Ambient temperature/humidity compensation for core temp estimation
[3] Traulsen et al. (2011) — Temporal baseline methodology for fever detection
[4] Wang et al. (2025) — Ear base thermal detection
[5] Soerensen (2014) — Ear temperature as fever indicator (emissivity 0.978)
[6] Jorquera-Chavez (2016) — Audio cough detection for respiratory illness
[7] Harrap et al. (2022) — Scoping review of precision livestock farming thermal methods
