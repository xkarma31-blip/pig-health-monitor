# Chapter 3.1.4 — Machine Learning Model and Algorithm (four placeholders filled)

**Filled:** 2026-12-03 · **Method:** read-only extraction from the live repo + archived device readouts · **Branch:** `capstone-remediation-20261113`
**Scope:** the four bracketed placeholders of the 3.1.4 paste (Equation 1–4) plus the minimum surrounding-prose corrections required for the inserted values to be true. Nothing else in the prose was rewritten.
**Provenance of the original prose:** the 3.1.4 text existed only in the user's chat paste; no repository file contained it. The verbatim paste is archived at `/tmp/opencode/ch314_paste.md` (recovered from the OpenCode session store).
**Companion documents:** `docs/CHAPTER3_DATA_FORM_GROUNDED_20261114.md` (A–F data form) · `docs/chapter3_attachments_20261114/CODE_EXCERPTS.md` (verbatim code attachments).

**Source tags**

| Tag | Meaning |
|---|---|
| `[CODE file:line]` | repository file, read this session |
| `[MEASURED date]` | device/tool readout on record (archived; not re-read this session) |
| `[DOC file:line]` | repository document |
| `[NOT FOUND IN REPO]` | verified absent from the repo |
| `[CONFLICT]` | two sources disagree — both values listed |

---

## Section text (paste-ready)

## 3.1.4 Machine Learning Model and Algorithm

The PigPulse system uses two different approaches to detect possible early signs of illness among group-housed pigs. For sound-based monitoring, the system applies a machine learning model to classify pig cough sounds from other sounds recorded within the pen. For thermal monitoring, the system uses a rule-based algorithm to identify elevated skin surface temperature based on thermal readings and established temperature thresholds. Both detection processes are performed locally on the Raspberry Pi 4 Model B Rev 1.2. `[MEASURED 2026-11-13 — device readout /proc/device-tree/model; archived in DOC docs/AUDIT_20261113_PI_STATE.md:349–350 — "Machine model: Raspberry Pi 4 Model B Rev 1.2"]`

*Machine Learning-Based Cough Classification*

To support the development of the cough classification model, the study used the aSwine dataset, which contains labeled audio recordings collected from swine farming environments. The dataset consists of 154 audio files containing 10,979 weakly labeled one-second intervals, including 830 intervals labeled as cough and 10,149 intervals labeled as other sounds. These recordings served as the primary basis for training and evaluating the cough classification model. `[CODE backend/cough/evaluation.json:68–74 — "aswine_corpus": n 10979, positives 830, "154 files, 15.46 h"]` The one-second labels are weak interval labels, not event-level cough onsets. `[CODE backend/cough/evaluation.json:7–32 — "aswine_holdout" note]`

The dataset was divided into training and testing sets using an 80:20 file-level splitting approach. A total of 123 recording files were allocated for training, containing 627 cough intervals and 8,084 non-cough intervals. The remaining 31 recording files were allocated for testing, containing 203 cough intervals and 2,065 non-cough intervals. The separation was performed at the recording-file level to prevent audio intervals from the same recording from appearing in both sets. This allowed the model to be evaluated using recordings that were not included during training. `[CODE backend/cough/evaluation.json:74 — "file-level split 123 train / 31 holdout; train 627 cough / 8084 other; holdout 203 / 2065"]` The deployed classifier head was fitted on 8,711 frozen five-second PANNs embeddings drawn from the 123 training files. `[CODE backend/cough/head.json:2055 — "aSwine 123 files, 5s frozen PANNs Cnn14_16k embeddings (8711 windows)"]`

The PigPulse system uses a pretrained audio recognition model known as Pretrained Audio Neural Networks (PANNs), specifically the Cnn14_16k architecture, combined with a logistic regression classifier. Instead of training an entire neural network from the beginning, the study applies transfer learning by using the pretrained model as a feature extractor. The parameters of the pretrained network remain unchanged during training, while the extracted audio features are used to train the logistic regression classifier. This approach allows the system to make use of previously learned acoustic characteristics while adapting the classification process to pig cough recognition. `[CODE backend/cough/evaluation.json — "panns_backbone": "PANNs Cnn14_16k, mAP 0.438"; backend/cough/head.json:2056 — "LogisticRegression(C=0.1, unweighted, 2048-d -> 1)"]` The head is a binary logistic regression over the 2,048-dimensional embedding, fitted with `C=0.1` and no class weighting. `[CODE backend/cough/head.json:2052–2058]`

During actual operation, the INMP441 microphone continuously captures audio signals within the pig pen. The ESP32-S3 receives the audio through the I2S communication interface at a sampling rate of 48,000 Hz. The audio is then transmitted to the Raspberry Pi through a TCP connection over the local Wi-Fi network using a 16-bit mono Pulse Code Modulation (PCM) format. Upon receiving the audio, the Raspberry Pi prepares it for classification by converting it to a sampling rate of 16,000 Hz and processing it into five-second audio windows. `[CODE firmware/esp32s3-mic-ambient/arduino/esp32s3_telemetry/src/esp32s3_telemetry.ino:2, :41, :409, :795–797, :1212–1228 — "MONO on the wire", bytes_per_sec 96000; CODE backend/thermal-pi/pcm_downmix.py:29–54; CODE backend/cough/cough_classifier.py:85–87]` The resampling is a 127-tap Kaiser-windowed sinc low-pass followed by decimation by a factor of three. `[CODE backend/thermal-pi/pcm_downmix.py:29–54, :61–95]`

Each audio window is converted into a log-mel spectrogram, which represents the frequency characteristics of the recorded sound over time. The feature extraction process uses a Fast Fourier Transform (FFT) size of 512, a hop length of 160 samples, and 64 mel-frequency filters covering a frequency range of 50 Hz to 8,000 Hz. The resulting spectrogram contains 501 time frames and 64 mel-frequency bands, which are used as input to the pretrained neural network. `[CODE backend/cough/cough_classifier.py:149–162 — "1 + (80 512 − 512)//160 = 501 frames"; CODE sandbox/ai-output/capstone-research/datasets/panns_repo/pytorch/models.py:2547–2552 — asserts sample_rate 16000, window_size 512, hop_size 160, mel_bins 64, fmin 50, fmax 8000]`

The Cnn14_16k model consists of six convolutional blocks that progressively extract acoustic features from the input spectrogram. These blocks increase the number of feature channels from 64 to 2,048, allowing the model to recognize different characteristics of the recorded sound. After convolution and pooling operations, the model produces a 2,048-dimensional feature representation, also referred to as an audio embedding. This embedding is then passed to the trained logistic regression classifier to determine the probability that the recorded audio window contains a pig cough. `[CODE sandbox/ai-output/capstone-research/datasets/panns_repo/pytorch/models.py:2575–2585 — bn0 64; conv_block1..6 = 64/128/256/512/1024/2048; fc1 = Linear(2048, 2048); CODE backend/cough/cough_classifier.py:165–169]`

The logistic regression classifier calculates the cough probability using the sigmoid function:

**Equation 1 — Logistic Regression Probability**

```
              z = clip ( e · β + β₀ ,  −60 ,  +60 )

        P(cough | e) = 1 / ( 1 + e^(−z) )
```

where **e** is the 2,048-dimensional audio embedding produced by the frozen Cnn14_16k backbone; **β** is the vector of 2,048 fitted logistic-regression coefficients stored in the deployed model head (`backend/cough/head.json`, 1,057 of them non-zero); **β₀** is the fitted intercept, **−0.101839**; and `clip(·, −60, +60)` is the numerical guard applied to the linear score before the exponential. `[CODE backend/cough/cough_classifier.py:172–174 — "z = float(e.astype(np.float64) @ COEF + INTERCEPT)"; "return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, z))))"; CODE backend/cough/head.json:2052 — "intercept": −0.101839; CODE backend/cough/head.json:2–2051 — 2,048 coefficients]`

The calculated probability is compared with a predefined classification threshold. When the probability reaches or exceeds the threshold, the audio window is classified as containing a cough. Otherwise, it is classified as a non-cough audio window.

**Equation 2 — Cough Classification Condition**

```
        ŷ = "cough"   if   P(cough | e) ≥ τ
            "other"   otherwise

                   with  τ = 0.304
```

where **τ** is the classification threshold carried in the deployed model head, **0.304**, selected on the aSwine holdout under a false-positive-rate policy of 2 % or less. `[CODE backend/cough/cough_classifier.py:424 — "above": bool(p >= THRESH); :455 — "if p >= alert_threshold"; CODE backend/cough/head.json:2053 — "threshold": 0.304; :2057 — "threshold_policy": "FPR<=2% on aSwine holdout (2026-11-25 rebuild, Master-approved operating point A)"]`

The notification condition adds the cooldown:

```
        alert  ⇔  ( P(cough | e) ≥ τ_alert )  ∧  ( t_now − t_last_alert ≥ 60 s )
```

where **τ_alert** is `0.304` (equal to **τ** unless the optional environment override `COUGH_ALERT_THRESHOLD` is set, which is unset in production), and **t_last_alert** is the timestamp of the last emitted cough alert. `[CODE backend/cough/cough_classifier.py:451–461 — alert_threshold = THRESH unless ALERT_THRESHOLD_ENV; "due = now_a - ST.last_cough_alert >= COUGH_ALERT_COOLDOWN_S"; CODE backend/cough/cough_classifier.py:80 — COUGH_ALERT_COOLDOWN_S = 60]`

The emitted alert carries `type = "COUGH"`, `severity = "warning"`, the window probability `p`, the timestamp `ts`, and, when the camera snapshot is available, a base64-encoded `frame`; it is published on the MQTT topic `pig/s3-mic-01/alerts`. `[CODE backend/cough/cough_classifier.py:466–487]` Separately, windows with probability at or above **0.05** are archived as WAV clips for later manual labeling; this clip threshold is independent of the classification and alert thresholds. `[CODE backend/cough/cough_classifier.py:76, :432–434]`

In addition to the classification threshold, the system applies a 60-second notification cooldown to prevent repeated cough alerts from being generated within a short period. This means that the system continues analyzing incoming audio, but additional cough notifications are restricted until the cooldown period has elapsed. The cooldown limits repeated notifications rather than preventing the detection or classification of subsequent audio windows.

The trained neural network was exported into the Open Neural Network Exchange (ONNX) format and deployed on the Raspberry Pi using ONNX Runtime. The ESP32-S3 serves as the audio acquisition and transmission device, while the Raspberry Pi performs feature extraction, machine learning inference, and alert generation. This configuration allows the classification process to operate locally without depending on an external server for machine learning inference. `[CODE backend/cough/requirements.txt — numpy==2.5.4, onnxruntime==1.31.1; CODE backend/cough/cough_classifier.py:140–146 — CPUExecutionProvider, ORT_ENABLE_ALL; CODE sandbox/ai-output/capstone-research/datasets/export_panns_onnx.py:111–116 — torch.onnx.export, opset_version 17]` The exported body file `cnn14_16k_body.onnx` is loaded from the deployed bundle on the Pi and is not stored in the repository. `[NOT FOUND IN REPO]` Measured inference time on the Pi for one five-second window with the real 304 MB body was 2,552.9 ms at one intra-op thread, 1,346.1 ms at two, 958.2 ms at three, and 890.2 ms at four; the deployed default is two threads so the 4 Hz thermal loop keeps its share of the same four cores. `[CODE backend/cough/cough_classifier.py:103–111]`

*Rule-Based Thermal Detection Algorithm*

For pen-level fever screening, PigPulse uses the MLX90640 thermal camera connected to the Raspberry Pi. The thermal camera produces a 32 × 24 array containing 768 temperature readings per frame. These readings represent the surface temperatures of objects and animals within the camera's field of view. `[CODE backend/thermal-pi/radiometry.py:60 — W, H, N = 32, 24, 768]`

The camera operates at pen level and resolves surface-temperature patterns across the group rather than the body temperature of an individual pig. One pixel covers a substantial area of animal surface: at the configured 2 m working distance and the camera's 110° horizontal by 75° vertical field of view, the on-axis footprint of a single pixel is 17.9 cm by 12.8 cm, so the sensor integrates across a whole skin region of an animal rather than resolving an individual measurement site. The body temperature of a specific pig is consequently outside what this measurement provides. `[CODE backend/thermal-pi/radiometry.py:176–187 — pixel_footprint_m, "On-axis linear size of one pixel at distance_m (rectilinear projection) … This is the SMALLEST pixel in the frame; off-axis pixels are stretched by ~1/cos^2(theta)"; :73–81 — "At 110 deg horizontal / 75 deg vertical the on-axis footprint at 2 m is 17.9 x 12.8 cm"; :586–588 — distance_m 2.0, hfov_deg HFOV_DEG_D110 110.0, vfov_deg VFOV_DEG_D110 75.0; DOC CANON.md:1285 — individual pig temperature at pen distances is outside the sensor's capability]` `[CONFLICT / UNVERIFIED HARDWARE — CANON.md:1285 records the D110 pixel as "≈ 12×10 cm" and the mounted unit as "expected to be the wide-D110 — unverified"; the code's own pixel_footprint_m() computes 17.9 × 12.8 cm at 2 m on-axis, so both values are listed and the code-derived value is the one used here. The footprint is configuration-derived, not a device readout.]`

To account for the thermal radiation characteristics of the observed surfaces, an emissivity value of 0.95 is applied through the thermal camera driver. The emissivity correction is performed once during the conversion of infrared measurements into temperature values. The corrected readings are then used by the thermal detection algorithm without applying an additional emissivity correction. `[CODE backend/thermal-pi/config.py:31–32 — EMISSIVITY = 0.95; CODE backend/thermal-pi/radiometry.py:529–530 — eps_driver 0.95, eps_here 1.0 ("MUST be 1.0; the driver already corrected"); CODE backend/thermal-pi/radiometry.py:617–625 — guard raises if eps_here ≠ 1.0]`

The thermal detection algorithm identifies potential warm regions within the captured frame by comparing pixel temperatures with a dynamically determined temperature threshold:

```
        T_cand = min ( 37.5 , median(corrected frame) + 1.5 )
```

where 37.5 is the absolute skin-domain fever floor and 1.5 is the fever deviation band, so a uniformly warm or uniformly cool pen still produces meaningful candidates. `[CODE backend/thermal-pi/radiometry.py:639–650 — "frame_relative = float(np.median(corrected)) + self.cfg.delta_fever_c"; "return min(self.cfg.absolute_fever_floor_c, frame_relative)"]` Connected pixels that satisfy the temperature condition are grouped into regions, allowing the system to distinguish potential warm targets from portions of the surrounding background. Regions smaller than 6 pixels and larger than 600 pixels are discarded. The algorithm analyzes the temperature characteristics of these regions, including their peak temperature and the average temperature of their three hottest pixels. `[CODE backend/thermal-pi/radiometry.py:383–388 — min_area_px 6, max_area_px 600, top_k 3; :414–425]`

Because a pixel covers a region of animal surface rather than a single measurement site, the absolute thresholds are applied as a screening and corroboration layer and not as a reading of an individual animal's temperature. The comparison values are skin-surface temperatures taken from published measurements on live pigs at accessible surface sites (ear base, inguinal, and neck) — sites that this pen-level camera does not resolve — and the configuration records them explicitly as a calibration target rather than a measured property of this herd. The decision order below reflects that design: a region that exceeds the absolute floor without support from the herd-relative or temporal-baseline layer is reported only as an unspecific hot spot, which does not raise an alert, while the herd-relative and temporal-baseline layers can each raise a fever finding on their own. The single exception is the hyperthermia threshold, which is placed at the measured fever plateau and is returned on its own as HYPERTHERMIA with confidence 0.9. `[CODE backend/thermal-pi/config.py:57–59 — "Each anchor below is a published ear-base / skin measurement on live pigs, not a conversion of the core numbers"; :87–90 — "these constants are therefore a calibration TARGET, not a measured property of this herd … two of its three layers are relative (own history, pennates)"; CODE backend/thermal-pi/radiometry.py:813–818 — absolute floor alone → HOTSPOT 0.5; :799–804 — absolute hyperthermia alone → HYPERTHERMIA 0.9; :1027–1032 — "absolute value alone still cannot say the hot thing is an animal … Without either, it is an unspecific hot spot"; :1067–1080 — pixel_hotspot → HOTSPOT 0.4; :969–970 — only FEVER and HYPERTHERMIA raise an alert]`

To establish a reference for detecting temperature changes, the system uses a rolling per-pixel median baseline calculated from a window of 30 thermal frames, with an initial warm-up requirement of 10 frames. Unlike a fixed temperature baseline, this approach allows the reference temperature to adjust as new thermal readings become available. `[CODE backend/thermal-pi/radiometry.py:577–578 — baseline_window 30, baseline_warmup 10; :461–493 — PixelBaseline(window=30, warmup=10), per-pixel rolling median]`

The temperature deviation is determined by calculating the difference between the current corrected pixel temperature and its corresponding baseline temperature.

**Equation 3 — Temperature Deviation**

```
        B(r,c)   =  median { T_corr(t − k, r, c) | k = 1 … 30 }

        ΔT(r,c)  =  T_corr(t, r, c) − B(r,c)

        ΔT_zone  =  round( T_peak − B(r_peak , c_peak) , 4 )
```

where **T_corr** is the driver-corrected pixel temperature in degrees Celsius; **B(r,c)** is the rolling per-pixel median of the last 30 corrected frames at that pixel; and **T_peak** is the peak corrected temperature of the region. The frame being scored is deliberately excluded from its own baseline: the deviation is computed against the median that existed before the current frame is pushed into the window, so a hot pixel cannot vote itself into the background. The per-region value is stored as `deltaC`, rounded to four decimal places. `[CODE backend/thermal-pi/radiometry.py:877–887 — "base = self.baseline.baseline()"; "deviation = (corrected - base)"; "The current frame is scored against the baseline that EXCLUDES it … then joins the window"; CODE backend/thermal-pi/radiometry.py:427–429 — "delta = round(peak - float(baseline[peak_r, peak_c]), 4)"]`

The calculated temperature deviation is used to determine whether a region shows a potential temperature abnormality. A deviation of at least 1.0 °C is considered a suspect-level condition, while a deviation of at least 1.5 °C may satisfy the temporal fever screening condition when the required persistence criterion is met. `[CODE backend/thermal-pi/radiometry.py:534–535 — delta_suspect_c 1.0, delta_fever_c 1.5]`

**Equation 4 — Baseline-Relative Temperature Classification**

```
        FEVER_temporal  ⇔  baseline_ready  ∧  ( ΔT_zone ≥ 1.5 °C )  ∧  ( streakFrames ≥ 5 )  ∧  shape_evidence

        base         =  min( 1 , ( ΔT_zone − 1.0 ) / 0.5 )
        area_factor  =  min( 1 , areaPx / 12 )
        confidence   =  round( 0.6 · base + 0.4 · area_factor , 3 )

        SUSPECT_temporal  ⇔  ΔT_zone ≥ 1.0 °C
        confidence        =  round( min(0.6 , 0.3 + 0.1 · streakFrames) , 3 )
```

where **baseline_ready** is true once at least 10 baseline frames have been collected; **streakFrames** is the median of the per-pixel sustained-deviation counters over the region, where a pixel counter increments while that pixel's deviation is at least 1.0 °C and resets to zero otherwise; **areaPx** is the region area in pixels; and **confidence** is the value reported with the verdict. **shape_evidence** is true when the region is animal-shaped, which is the case when either an animal-census core lies on the region or the region's own peak falls away by at least 0.4 °C two pixels away in every direction; a region with no shape evidence cannot become a fever on the strength of its own history alone, because an isothermal surface that warmed by 1.5 °C is a surface and not a pig. `[CODE backend/thermal-pi/radiometry.py:761 — 'shape_evidence = bool(animal_like or shape_ok)'; :766–767 — 'temp_ok = bool(baseline_ready and delta >= self.cfg.delta_fever_c and sustained and shape_evidence)'; :707–729 — _falls_away shape test; :952–963 — animal_like from the animal census and shape_ok at the zone's own peak; :573–574 — peak_falloff_c 0.4, falloff_radius_px 2]` `[CODE backend/thermal-pi/radiometry.py:756 — 'sustained = zone["streakFrames"] >= self.cfg.sustain_frames'; :836–842 — temporal FEVER branch and confidence; :846–848 — temporal SUSPECT branch and confidence; CODE backend/thermal-pi/radiometry.py:538 — sustain_frames 5; :891 — "hot_now = deviation >= self.cfg.delta_suspect_c"; CODE backend/thermal-pi/radiometry.py:431–433 — zone streak = median of the per-pixel streak map]`

For temporal fever detection, the system requires a region to maintain a temperature-deviation streak of at least five frames, together with a temperature deviation of at least 1.5 °C. This condition helps reduce detections caused by temporary temperature fluctuations. The algorithm also incorporates absolute temperature thresholds and herd-relative temperature comparisons to identify potential temperature abnormalities. The absolute temperature thresholds compared against pixels are in the skin-surface domain: a fever floor of 37.5 °C and a hyperthermia threshold of 39.5 °C, with the healthy skin band set at 34.3 °C to 36.7 °C. These are values for a pixel-sized region of animal skin at pen level, not measurements of a single measurement site and not measurements of core body temperature. The corresponding core-temperature veterinary reference values retained in the configuration are 38.5 °C and 39.5 °C for the core normal band, 40.0 °C for core fever, and 41.0 °C for core hyperthermia. `[CODE backend/thermal-pi/config.py:52–55 — PIG_CORE_NORMAL_MIN 38.5, PIG_CORE_NORMAL_MAX 39.5, PIG_CORE_FEVER 40.0, PIG_CORE_HYPERTHERMIA 41.0; CODE backend/thermal-pi/config.py:91–94 — PIG_TEMP_NORMAL_MIN 34.3, PIG_TEMP_NORMAL_MAX 36.7, PIG_TEMP_FEVER 37.5, PIG_TEMP_HYPERTHERMIA 39.5; CODE backend/thermal-pi/radiometry.py:543 — absolute_fever_floor_c 37.5; :769 — 'abs_hyper = peak >= self.proj["hyperthermia"]'; :768 — "abs_hot = peak >= self.cfg.absolute_fever_floor_c"]` `[CONFLICT — resolved by layer: the 40.0 °C and 41.0 °C values are the core veterinary reference and are not compared against MLX90640 skin pixels; the bench firmware previously compared those rectal-domain values directly against pixels, which the 2026-12-02 configuration change corrected. CODE backend/thermal-pi/config.py:41–55]`

The herd-relative layer compares a region against the other identified animals in the same frame, using the median of the per-animal peak temperatures as the herd reference and requiring at least three animals for that reference to exist. Like the temporal layer, it requires the same animal-shape evidence before a region can be called a fever, so a warm surface that the animal census excluded cannot raise a fever by sitting above the herd median:

```
        ΔT_herd  =  T_peak − herd_reference
        herd_reference  =  median { per-animal peak temperatures }

        FEVER_herd      ⇔  ΔT_herd ≥ 1.5 °C  ∧  shape_evidence
        confidence      =  round( min(0.99 , 0.55 + 0.1 · (ΔT_herd − 1.5)) , 3 )

        SUSPECT_herd    ⇔  ΔT_herd ≥ 1.0 °C
        confidence      =  round( min(0.7 , 0.4 + 0.1 · ΔT_herd) , 3 )
```

`[CODE backend/thermal-pi/radiometry.py:745–747 — "if len(peaks) < self.cfg.herd_min_animals: return None"; "return float(np.median([v for _, _, v in peaks]))"; :764–765 — 'herd_ok = (d_herd is not None and d_herd >= self.cfg.delta_fever_c and shape_evidence)'; :821–825 — FEVER_herd branch and confidence; :843–845 — SUSPECT_herd branch and confidence; :950–951 — 'z["deltaHerdC"] = (None if herd_ref_c is None else round(z["peakC"] - herd_ref_c, 4))'; CODE backend/thermal-pi/radiometry.py:550 — herd_min_animals 3]`

The complete decision order applied to every region is:

1. peak at or above 37.5 °C and the region is not animal-shaped → **HOTSPOT**, confidence 0.4 (a hot surface such as a sun-baked wall). `[CODE backend/thermal-pi/radiometry.py:789–792]`
2. peak at or above 39.5 °C and either the herd-relative or the temporal-baseline layer also fires → **HYPERTHERMIA**, confidence 1.0. `[CODE backend/thermal-pi/radiometry.py:794–798]`
3. peak at or above 39.5 °C alone → **HYPERTHERMIA**, confidence 0.9. `[CODE backend/thermal-pi/radiometry.py:799–804]`
4. peak at or above 37.5 °C and either the herd-relative or the temporal-baseline layer also fires → **FEVER**, confidence 0.95. `[CODE backend/thermal-pi/radiometry.py:805–812]`
5. peak at or above 37.5 °C alone → **HOTSPOT**, confidence 0.5. `[CODE backend/thermal-pi/radiometry.py:813–818]`
6. herd-relative layer fires → **FEVER**, confidence as in FEVER_herd above. `[CODE backend/thermal-pi/radiometry.py:821–825]`
7. baseline not yet ready → **WARMUP**, confidence 0.0. `[CODE backend/thermal-pi/radiometry.py:833–835]`
8. temporal-baseline layer fires → **FEVER**, confidence as in Equation 4 above. `[CODE backend/thermal-pi/radiometry.py:836–842]`
9. herd-relative deviation at or above 1.0 °C → **SUSPECT**, confidence as in SUSPECT_herd above. `[CODE backend/thermal-pi/radiometry.py:843–845]`
10. temporal deviation at or above 1.0 °C → **SUSPECT**, confidence as in Equation 4 above. `[CODE backend/thermal-pi/radiometry.py:846–848]`
11. peak between 34.3 °C and 36.7 °C → **NORMAL**, confidence 1.0. `[CODE backend/thermal-pi/radiometry.py:849–851]`
12. otherwise → **UNKNOWN**, confidence 0.0. `[CODE backend/thermal-pi/radiometry.py:852–853]`

Only the FEVER and HYPERTHERMIA verdicts raise an alert; the alert is latched so that a persistently abnormal region produces one notification rather than one per frame, and it is published on the MQTT topic `pig/{deviceId}/alerts` with `type` = `FEVER` (severity `warning`) or `HYPERTHERMIA` (severity `critical`). `[CODE backend/thermal-pi/radiometry.py:969–970; CODE backend/thermal-pi/thermal_publish.py:255–289]`

Unlike the sound classification component, the thermal detection process does not use a trained machine learning model. It relies on corrected thermal measurements, pixel grouping, baseline comparison, temperature thresholds, and temporal conditions to determine whether an abnormal temperature condition is present. When the system identifies an alert condition, a notification is generated and made available through the PigPulse application.

Through these two detection approaches, PigPulse provides continuous monitoring of coughing and elevated skin surface temperature within an open-air pig pen. Although both functions operate on the Raspberry Pi, their detection processes remain independent and generate separate alerts. The system is intended to identify possible indicators of illness rather than confirm clinical fever, diagnose specific diseases, or identify individual affected pigs.

## ▲▲▲ End of section text ▲▲▲

---

## Appendix A — Equation source index

| Equation | Expression in code | Source |
|---|---|---|
| Eq. 1 | `z = float(e.astype(np.float64) @ COEF + INTERCEPT)` → `1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, z))))` | `backend/cough/cough_classifier.py:172–174`; values `backend/cough/head.json:2–2053` |
| Eq. 2 | `above = bool(p >= THRESH)` (`:424`); `if p >= alert_threshold` (`:455`); `due = now_a - ST.last_cough_alert >= COUGH_ALERT_COOLDOWN_S` (`:458`) | `backend/cough/cough_classifier.py:76, :80, :424, :451–487`; τ `backend/cough/head.json:2053` |
| Eq. 3 | `base = self.baseline.baseline()` → `deviation = (corrected - base)` (`:877–879`); `delta = round(peak - float(baseline[peak_r, peak_c]), 4)` (`:429`) | `backend/thermal-pi/radiometry.py:427–429, :461–493, :877–887` |
| Eq. 4 | `_classify()` branches and confidence formulas (`:749–853`) | `backend/thermal-pi/radiometry.py:534–543, :577–578, :639–650, :749–853, :891` |

### Deployed vs superseded cough head — both values kept

| Field | Deployed (`head.json`, 2026-11-25) | Superseded (`head.json.bak-pre-rebuild-20261125`) |
|---|---|---|
| Threshold τ | `0.304` | `0.2061` |
| Regularization | `C=0.1` | `C=1.0` |
| Intercept | `-0.101839` | `-0.03850160539150238` |
| Threshold policy | `FPR<=2% on aSwine holdout` | `F1-optimal on the aSwine holdout` |
| aSwine holdout at that point | precision `0.6204`, recall `0.33`, fpr `0.0199` | precision `0.4106`, recall `0.4975`, fpr `0.0702` |

`[CODE backend/cough/head.json:2052–2059; backend/cough/head.json.bak-pre-rebuild-20261125; backend/cough/evaluation.json:7–32, :111–127]`
Note: the stale in-code comment at `backend/cough/cough_classifier.py:94` still names `0.2061` as "the" calibration threshold. `[CODE backend/cough/cough_classifier.py:94]`

---

## Appendix B — Prose corrections applied (data-only flags)

| # | Paste said | Repo says | Action |
|---|---|---|---|
| B1 | "absolute temperature thresholds … 40.0 °C fever and 41.0 °C hyperthermia" | Skin-domain floors compared against pixels are `37.5` (fever) and `39.5` (hyperthermia); `40.0`/`41.0` are the CORE veterinary reference (`config.py:52–55`) | Replaced in body; both sets kept, layer named |
| B2 | "16-bit mono PCM" (correct) | Wire format `s16le`, `channels:1`, `bytes_per_sec:96000`; `pcm_downmix.py` module docstring still says "48 kHz stereo … 192 KB/s" | Body kept as-is; docstring conflict listed below |
| B3 | (no threshold stated) | Alert threshold may be overridden by `COUGH_ALERT_THRESHOLD`; clip threshold `0.05` | Added as data, both stated |
| B4 | (no inference timing) | Pi-measured per-window latency at 1/2/3/4 threads | Added as data |
| B5 | (model file implied in-repo) | `cnn14_16k_body.onnx` absent from repo | Marked `[NOT FOUND IN REPO]` |
| B6 | (dataset described as labeled 1 s intervals) | Labels are weak 1 s interval labels, not event onsets | Wording fixed to "weakly labeled" |
| B7 | (thermal component implied to read an individual, ear-based measurement) | Pen-level surface-pattern screening; D110 at 2 m = 17.9 × 12.8 cm/px on-axis; the absolute layer is a calibration target and cannot raise an alert on its own | Resolution-limit paragraph and threshold-role paragraph added; two misleading code comments corrected |

### Conflicts left visible (both values, no fix applied)

- **Audio channel description.** Firmware: mono, 96,000 B/s (`…ino:795–797, :1212–1228`). `backend/thermal-pi/pcm_downmix.py:2–18` docstring: "48 kHz stereo → 16 kHz mono … 192 KB/s". The downmixer itself handles both (`process(pcm, channels=2)` averages a duplicated pair; `channels=1` passes through). The Pi's HTTP endpoint upmixes mono to stereo for the browser (`backend/thermal-pi/web_server.py:14, :1468, :1484–1486`).
- **Emissivity.** `0.95` driver-owned (`config.py:32`, `mlx_reader.py:402` `dev.emissivity = config.EMISSIVITY`); `1.0` inside the radiometry layer (`radiometry.py:530`, must be 1.0 or the guard at `:617–625` raises); `EPS_EAR_BASE = 0.978` is forward-model/diagnostics only (`radiometry.py:65–67`); landing page states `0.965`.
- **PANNs mel-band support.** Nominal `50–8000 Hz` (`models.py:2551–2552`). Measured support of the deployed `backend/cough/melW.npy` (shape `(257, 64)`; FFT bin width = 8000/257 = 31.1284 Hz): band 0 non-zero `62.3–155.6 Hz`; band 1 `124.5–186.8 Hz`; band 31 `1618.7–1774.3 Hz`; band 63 `7284.0–7968.9 Hz`. `[MEASURED 2026-12-03 — backend/cough/melW.npy read with numpy]`
- **Cough threshold in code comments.** `0.304` (deployed) vs `0.2061` (comment at `cough_classifier.py:94`, and `evaluation.json` top-level `"threshold": 0.2061`).

---

## Appendix C — Not included, and why

- **No performance figures in the body** (precision/recall/F1/AUC). They exist in `backend/cough/evaluation.json` and are held for the results chapter; the body carries only the operating point. Model-performance attachment remains the script-rendered `model_performance_20261202.png` — no training-tool UI screenshot exists. `[NOT FOUND IN REPO]`
- **No live device numbers in this section.** The Pi was not reachable this session (`192.168.69.1` unreachable; local cough service `:8096` not listening), so every device-side figure quoted here is an archived audit value from 2026-11-13 or a code constant, labelled as such.
- **No live pen-level calibration of the skin thresholds.** The absolute layer's comparison values come from published skin measurements on live pigs, and the configuration records them as a calibration target rather than a property of this herd. `[CODE backend/thermal-pi/config.py:87–90]` The animal-shape test that keeps hot non-animal surfaces out of the animal census requires the field to fall by at least 0.4 °C two pixels away on all four sides. `[CODE backend/thermal-pi/radiometry.py:707–729 — _falls_away; :573–574 — peak_falloff_c 0.4, falloff_radius_px 2]` Two pixels at 17.9 × 12.8 cm per pixel spans roughly 36 cm horizontally and 26 cm vertically, which is close to the scale of a pig's shoulder or flank curvature. `[INFERRED from code constants]` The test is "reasoned from surface geometry + tested against the synthetic scene only … NOT been measured on a live pig", so validating it on live animals is the priority for future work. `[CODE backend/thermal-pi/radiometry.py:570–573]` No new threshold values were substituted for the published anchors, because no measured pen-level calibration was available in this session.
- **The "c20 / something about Shikigami" item** was deferred by the user to a different session and is untouched here.
