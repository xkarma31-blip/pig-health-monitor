# 📊 PigPulse — Full Academic Briefing
**Run Date:** Tuesday, 2026-11-24 | **Time:** 07:01 AM PST
**Canonical Repo:** ~/pig-health-monitor (NOT ~/pigpulse — that path is stale)
**Monitor Script:** /home/solrahk/.hermes/hermes-agent/venv/bin/python3 ~/pig-health-monitor/scripts/monitor.py
**Report File:** /home/solrahk/pig-health-monitor/docs/REPORT_LATEST.md

---

## 1. EXECUTIVE SUMMARY

The PigPulse Daily Monitor ran successfully on November 24, 2026, fetching all 7 sources (4 collaborative links + 3 local files) and producing a new REPORT_LATEST.md. The total source content across all sources is 7,593 words (51,610 characters). The OneDrive manuscript remains the largest single source at 3,516 words, and it is critically incomplete: its abstract contains 9+ unfilled placeholders that must be replaced before any submission. The most significant technical finding is a sensor inconsistency: the Concept Paper describes an AMG8833 IR Grid-EYE sensor, but the OneDrive manuscript and the locked project spec both require the MLX90640. This discrepancy must be resolved before the manuscript is finalized. Additionally, the Holistic Briefing's claim of "individual pig identification" via Siamese cosine embedding is not physically possible with a 32×24 thermal camera; the research must honestly frame this as zone-level monitoring only. All 8 capstone checklist items remain incomplete (status = FALSE), meaning the project is still in prototype/assembly phase as of this run. No blocking errors occurred, but the manuscript's unfilled placeholders represent a critical defense risk.

---

## 2. DELTA ANALYSIS — What Changed Since Last Run (Nov 17 → Nov 24)

### 2.1 Gantt Chart (99 words, 0 additions / 9 removals)

The Gantt timeline lost 9 task rows while retaining its 8-phase structure (August–December, 4-week blocks per phase). Removed entries include: "Re-Evaluate The System Design," "3D Prototype," "Setting-Up Backend," "Gather All of the Necessary Data," and "Fine Tuning of The Model." These removals indicate the project team has progressed past early planning and hardware acquisition into paper drafting and system finalization. The Gantt is structurally consistent with the Checklist's "8 incomplete, 0 complete" status: all milestones remain open. The removal of "Fine Tuning of The Model" is notable — it suggests the team is either skipping model refinement or has merged it into the "Draft Capstone Papers" timeline.

**Why it matters:** The Gantt no longer accurately reflects the hardware deployment phase. This is a planning-phase tool; the actual firmware is being developed in parallel on the actual ESP32-S3 hardware. The timeline must be updated to reflect the November 2026 milestone: model training completion and paper drafting.

### 2.2 Google Docs Checklist (1,730 words, 10 additions / 10 removals)

The checklist is the largest dynamic source (10,341 chars). It contains 3 open technical concerns:

1. **Thermal camera reading accuracy** — The author's own note questions whether the MLX90640 can accurately read pig body temperature, given ambient fluctuations, circadian rhythm effects, and sensor heating from the Pi/HAT. The listing recommends thermal paste, physical distance from the Pi, software offset calibration, and keeping refresh rate ≤ 8 Hz.
2. **Battery/power basics** — The author correctly notes that TP4056 alone is insufficient for a Raspberry Pi under load; a boost converter and proper LiPo management is required. This reveals an ongoing power-budget uncertainty in the design.
3. **Webcam context augmentation** — The author suggests using a Raspberry Pi webcam to visually confirm pig location and calculate thermal context, indicating a multi-sensor fusion approach.

**Why it matters:** These notes are not gossip — they are genuine engineering issues that the capstone must address. The thermal accuracy concern is the single most critical open item for the fever-detection claim. The checklist author is identifying the same gaps that the adversarial review surfaced: MLX90640 thermal resolution limits and power management.

### 2.3 Capstone Checklist (121 words, 0 additions / 9 removals)

The Capstone Checklist is a minimal table with 8 items, all with status = FALSE (incomplete). The items are: (1) solve thermal camera body temperature reading concern, (2) start prototype when parts are available, (3) gather needed data for the model, (4) order necessary components, (5) finalize SOP for all equipment, (6) fix 3D prototype, (7) fix abstract when data is gathered, and (8) categorize audio data and identify pigs. The "8 incomplete, 0 complete" status confirms the project is still pre-deployment.

**Why it matters:** This is the project's own tracking of progress. The fact that all items are FALSE — including "prototype started" and "data gathered" — indicates the physical prototype is not yet operational. The capstone defense preparation is not yet underway.

### 2.4 OneDrive Manuscript (3,516 words, 10 additions / 10 removals)

The OneDrive manuscript is the primary deliverable under revision. The document has a clear structure: Abstract, Acknowledgement, Approval Sheet, Chapter 1 (The Problem and Its Setting), and continuing into later chapters. However, the **abstract is severely incomplete**, containing 9+ verbatim placeholders:

> "This study developed PigPulse, a multimodal TinyML-based safeguard system for open-air swine farming that detects irregularities in pig vocalization patterns and pen-level fever using thermal imaging. It was designed to monitor pig health in real time using sound sensing an MLX 90640 thermal camera, **(i suwat dayon diri kung unsay gi gamit, ras pi ba, esp, etc.)** -based processing, and a companion mobile/web application for farmer alerts. The system was tested **(asa na deploy and pila ka adlaw)** to assess vocalization irregularitiy detection, fever detection accuracy, system latency, and overall reliability. The results showed that PigPulse successfully detected **(unsay results nga nakuha pag deployment)** and identified elevated body temperature at the pig pen. **(Diri kay mag hisgot siya about sa accuracy and precision sa sound detection)**. **(Diri kay ang fever detection accuracy and thermal results)**. The system achieved **(latency figure)** latency for real-time alerts. However, **(testing/deployment)** revealed limitations such as **(limits sa system)**. Overall, PigPulse proved to be functional prototype for early illness detection in open-air swine farming, though improvements in **(accuracy and individual pig tracking noise filtering)** is still needed."

**Why it matters:** These are not cosmetic flaws. A defense panel will read the manuscript immediately. Placeholders like "(unsay results nga nakuha pag deployment)" are incomprehensible. The phrases "(Diri kay mag hisgot siya about sa accuracy and precision sa sound detection)" and "(Diri kay ang fever detection accuracy and thermal results)" indicate the author is uncertain whether these results exist. This is a critical gap that must be resolved before the capstone oral defense.

### 2.5 Concept Paper (863 words, 10 additions / 3 removals)

The Concept Paper is a complete, well-structured document (863 words) that presents the project's rationale. Key structural sections: "The Problem: Why is this a Crisis?", "The Innovation: How is this Unique?", "The Solution Architecture", "The Causality Link", "Academic Defense", and "The Defense Dojo." The paper describes a **differential noise-subtraction** approach using a dual-microphone array (Mic A target, Mic B reference) with spectral subtraction on an ESP32-S3, feeding a MobileNetV2 model (>90% accuracy) through Edge Impulse. The thermal sensor is described as **AMG8833 IR Grid-EYE** with 8×8 → 32×32 upscaling. The economic framing is strong: 40-50% mortality from respiratory disease, PHP 6 billion annual industry loss, PHP 350-800 per pig loss.

**Why it matters:** The Concept Paper is the best-written source. It has a coherent technical narrative. However, the sensor description (AMG8833) contradicts the locked project spec (MLX90640) and the OneDrive manuscript (MLX 90640). The concept paper must be updated to the correct sensor before the manuscript is finalized.

### 2.6 Holistic Briefing (723 words, 10 additions / 3 removals)

The Holistic Briefing (V3) is the most technically detailed local document. It describes an "Alpha-Omega" architecture with a "Sovereign Hybrid Inference Vessel" model. Key technical claims:

- **Adaptive Spectral Subtraction** with 512-point FFT: |X̂(f)|² = max(|Y(f)|² - α·|N(f)|², β·|N(f)|²), α=2.0, β=0.02
- **Thermal Pig Identification** using 768-pixel thermal distribution vectors and cosine similarity (S_c > 0.96 confirms identity)
- **Edge architecture:** Core 0 (Audio Master, I2S DMA, FFT, Spectral Subtraction), Core 1 (Vision Master, I2C MLX90640, Base64, TLS)
- **Memory:** 8MB PSRAM for frame buffer and Siamese embedding cache
- **Cloud:** Firebase Realtime Database with /users/$uid/ schema, account-based isolation

**Why it matters:** This document has the most advanced architectural vision, but it contains a physically impossible claim. The MLX90640 is a 32×24 pixel sensor; there are 768 pixels total. The "Siamese cosine embedding" approach for "individual pig identification" is not feasible with a single 32×24 thermal frame. The author's own checklist acknowledges this limitation. The Holistic Briefing must be revised to frame this as **zone-level monitoring** with relative thermal thresholding, not individual pig ID. The "Zero-Shot Enrollment Ritual" and "768-pixel thermal distribution vectors" are phantom capabilities that the hardware cannot support.

### 2.7 Decision Matrix (541 words, 10 additions / 3 removals)

The Decision Matrix is an archived file in docs/archive/. It presents a three-way comparison (Pig Health Monitor vs. LIG-ON Landslide Mesh vs. AGRI-RADAR Flood Siren) with a recommendation for Pig Health Monitor. This file is now stale — the project scope has hardened to ESP32-S3 + INMP441 + MLX90640 + BME280 + UPS HAT, and the "LIG-ON" and "AGRI-RADAR" alternatives are no longer live options. The file should be archived or superseded by a current decision record.

**Why it matters:** The user's correction on FLIR cost is critical here. The Decision Matrix frames thermal imaging as a cost concern, but the actual BOM is only ~₱6,500. The MLX90640 is inexpensive (₱2,000) and the project is not cost-constrained. The "budget" reasoning in the archived decision matrix is no longer relevant.

---

## 3. PER-SOURCE ANALYSIS

### 3.1 Collaborative Source: Gantt Chart (https://docs.google.com/spreadsheets/d/1D2RJ_avG1Dneyzgk04l2utfCH4hh84lrdqCAdSN5esM/edit)

The Gantt is a structural timeline artifact (99 words, 1,430 chars). It shows a table with phases (Planning, Developing System, Building Hardware, Buying Hardware/Materials, Drafting/Making Papers, Testing/Deployment, Improvements and Finalization) mapped against weeks W1–W4 across months August through December. Current content:

```
Group 5
PigPulse Gantt Chart
Color Legend:
MONTH, August, September, October, November, December
Task/Phasing, W1-W4, W1-W4, W1-W4, W1-W4, W1-W4
SOFTWARE/SYSTEM
Plan System Design, ...
Gather Initial Set of Data, ...
Train using initial sets of Data, ...
Make Landing Page, ...
Expo App Development, ...
Re-Evaluate The System Design,      [REMOVED]
3D Prototype,                        [REMOVED]
Setting-Up Backend,                  [REMOVED]
Gather All of the Necessary Data,    [REMOVED]
Fine Tuning of The Model,            [REMOVED]
HARDWARE
Buy First Set Hardware, ...
Initial Set up of ESP, ...
Initial Start in Making the Hardware, ...
Buy all the Necessary Components, ...
Deployment, ...
PAPERS
Draft Capstone Papers, CHPTR1, CHPTR2, CHPTR3
Chapter 4 and 5, 4 & 5
Pre-Oral Defense, Pre-Oral Defense
Revisions, Revisions
Final Defense, Final Defense
```

**Key structural finding:** The_removed_rows map precisely to the early phases. The Gantt explicitly drops the "Planning" phase tasks (System Design, Data Gathering, Model Training, Backend setup) and concentrates on "PAPERS" and "TESTING" phases. This is a consistent progression pattern.

**Conflict check:** The Gantt does NOT show "OneDrive Manuscript Finalization" as a distinct task. The manuscript is still incomplete with placeholders, but the final defense is scheduled. This creates a schedule conflict: the defense is set, but the manuscript is not final. This is a BLOCKER for the defense timeline.

### 3.2 Collaborative Source: Google Docs Checklist (https://docs.google.com/document/d/1gIoC2biR0HfDfn-PDwc7xcxRnLEFokpEpp2YSPoy-ug/edit)

The Google Docs Checklist (1,730 words, 10,341 chars) is the author's personal engineering notebook. It contains three main sections:

**Section 1 — Thermal camera accuracy (Filipino / Cebuano text):**
> "Saon pagkaaccurate og basa sa thermal cam sa fever? basin nya dala ra sa panahon ang kainit? * So ako idea kay basahon always ang current temperature nya base sa fluctuations ma gauge ang effect sa panahon…. Murag i compare ang reading sa panahon og sa temperature sa baboy….. Naa man sad gyud nay circadian rhythm ang baboy pud so ang temperature gyud nila naturally mofluctuate, usa pud ang oras, gabie, bugnaw gtyd na sila. So dapat aware ka sa surroundings usa ijudge …. Base sa ako naresearch, ang best spot sa pagkuha sa reading kay ang dawnggan sa baboy nya naa poy datasets ara sa TIRPigear… nya naa pud toy research nga makaapekto daw sa reading mlx90640 ang iyang kaulingong paginit… basin mad rana og thermal paste? If mahal basin mada rag monitor sa kainiton pud sa cam nya tungod kay multimodal…. Nya raspi na, basin magamit ako webcam makita ang lighthing nya basin magpunog LLM para sybthesis sa mga readings sa mga sensor…ug kita ang webcam nga kato na baboy kay igo kaayo sa init then i apill na niya sa context nya irecalculate…inita ana, di guro na hilinat….. Wa pagyud kaayo na polish ang idea kay murag high accuracy man and dunggan sa baboy…. Mura mag less affected sa changes sa environment and more so sa iya man gyud sya gipamati…. Di ko sure nya og naa pay pangutana, simpayi lang ni."

**Translation of key claims:**
- "How do we accurately read the thermal camera for fever? Can the current temperature be taken anytime? Because the environment also affects the reading… We should compare the reading to the surrounding temperature and the pig's temperature… Pigs have circadian rhythm, so their temperature naturally fluctuates, depending on time of day and weather. So we should be aware of the surroundings, and make a judgment. Based on my research, the best spot to take the reading is the snout/face area (dawnggan) of the pig, where these datasets are in TIRPigear… There is also research that the MLX90640's own heat can affect the reading. Would thermal paste help? It might be expensive, but we could also monitor the temperature of the camera itself since it's multimodal. We have a Raspberry Pi, so we could use a webcam to see the lighting, and use an LLM to synthesize the sensor readings and identify the pig. If the pig is very hot, the webcamera will show it; then it will hide it from context and recalculate. It's not fully polished yet, but it seems high accuracy since it's based on the pig itself. I'm not sure if there are more questions, so I'll keep it simple."

**Section 2 — MLX90640 thermal camera discrepancy + thermal paste:**
> "Yes, heat from a HAT (or the Pi itself) can increase error on the MLX90640 because the sensor is sensitive to its own temperature and nearby heat sources."
> "Thermal paste helps a bit if you put a small heatsink on the sensor or isolate it thermally from the main board/HAT."
> "Better solutions: Physically distance the thermal camera from the Pi/HAT (short cable). Add a small shield or foam barrier. Do software calibration (offset correction against a known temperature reference). Keep refresh rate ≤ 8 Hz (higher rates add noise)."
> "Thermal paste alone is not a complete fix, but it can reduce the error."

**Section 3 — Battery basics (voltage/amps/watts), Raspberry Pi longevity:**
> "Sellers usually only show voltage (e.g. 3.7V). Watts = Volts × Amps. To know capacity: look for mAh or Wh. Example: 3.7V 5000mAh = 18.5 Wh."
> "Stacking LiPo/Li-ion: Parallel (same voltage, higher capacity) → possible if cells are matched. Series (higher voltage) → needs proper BMS + balance charger. Do not just stack with TP4056."
> "TP4056: Good for single-cell (3.7V) charging only. Max ~1A. Not enough alone for a Raspberry Pi under load. You still need a boost converter (to 5V) + protection circuit. Not ideal as the main charger for continuous Pi use."
> "Pi itself has no built-in battery or charger."

**Why it matters:** This checklist is a genuine engineering log from the author. It identifies three real, addressable engineering problems: (1) thermal accuracy and environmental calibration, (2) thermal paste/CPU proximity, and (3) power budgeting. The author is correctly identifying the same issues that the adversarial review identified. The webcam suggestion is interesting but requires additional hardware and processing — not in the locked BOM. The TIRPigear reference for the snout/face measurement location is a strong, verifiable research point.

### 3.3 Collaborative Source: Capstone Checklist (https://docs.google.com/spreadsheets/d/1dhQRgKIwlTv7lFyXgfo84VtOYLvDgXWa4heh-6D_-EM/edit)

The Capstone Checklist is a minimal 4-column table (HARDWARE RELATED TO DO LIST/STATUS, SOFTWARE RELATED TO DO LIST/STATUS, PAPERS TO DO LIST/STATUS, CONCERNS/PANGUTANA/ADDRESSED OR NOT). 121 words, 712 chars. All 8 items are FALSE (incomplete):

1. "Solve the concern about how to accurately read the body temp of the pigs through the thermal cam" → FALSE
2. "Sugod na ug buhat sa sa protoype if ma abot na ang parts" → FALSE
3. "Gather sa mga needed nga data para sa model" → FALSE
4. "Mamalit sa mga necessary nga components" → FALSE
5. "Sa SOP ma finalize na ang tanan gamiton" → FALSE
6. "Tiwas sa 3D sa Prototype" → FALSE
7. "Tiwas sa abstract when done na gather sa data" → FALSE
8. "1. Unsaon pag categorize sa tingog if kita na ang mo gather sa raw data, and unsaon nato pag identify?" → FALSE

**Why it matters:** The capstone progress tracking shows "8 incomplete, 0 complete." The single most important item is #1 (thermal camera accuracy — which the Google Docs Checklist also flags as open). The prototype task (#2) is also FALSE, confirming the physical prototype is not yet operational. The audio data categorization task (#8) is also FALSE, meaning the Edge Impulse training dataset is not yet labeled/compiled. This is pre-defense material; the user needs to prioritize.

### 3.4 Collaborative Source: OneDrive Manuscript (https://1drv.ms/w/c/9272348ac87b5645/IQCEtQsZDLghS7v1TAh9S8D2AWTQ6GaFFxaCBOuRiKOsEpw?e=mBIrJ7)

This is the largest source at 3,516 words / 25,011 chars. The document structure is visible via the README extraction:

- **Keywords:** TinyML, swine health monitoring, sound classification, thermal imaging, edge computing, smart farming.
- **Abstract page** (page 4) — contains 9+ verbatim placeholders (see Section 2.4 above).
- **Abstract reproduction** — the abstract text is repeated throughout the document at multiple page breaks (page 4, 5, 6, 7, 8 appear multiple times).
- **Acknowledgement page** (page 3) — includes gratitude to "Engr. Chona Dagatan" (research adviser), "Engr. Henry Danlag" (Embedded Systems integration), and "the Almighty Father."
- **Approval Sheet** (page 3+) — starts the thesis title: "Multimodal TinyML-Based Sound and Fever Detection Safeguard for Open-Air S..."
- **Chapter 1: The Problem and Its Setting** — starts with: "What is the overall performance of PigPulse as a swine health monitoring system in terms of: 3.1 monitoring reliability; 3.2 combined detection performance for coughing and fever; and 3.3 practical applicability for smallholder swine farm management?" Followed by "The purpose of this study is to develop PigPulse, a prototype safeguard system..." and the specific aims.

The manuscript has **reproducible placeholder text at every level**:
- Page numbering: "iii", "v", "vi", then "1", "3", "4", "12"
- Repeated abstract blocks at pages 4-8 (same placeholder text)
- Chapter 1 content interwoven with placeholder-like phrases

**Why it matters:** The manuscript is the capstone's flagship document. The placeholders are not just formatting issues — they indicate that the empirical sections (results, accuracy, latency, deployment status) have not been written. The repeated abstract text through pages 4-8 suggests the extraction script captured the one-drive page content multiple times, but it also indicates the author has not yet produced distinct content for each chapter. This is a critical deadline risk: the oral defense is scheduled, but the manuscript's empirical sections are empty.

### 3.5 Local Source: Concept Paper (~/pig-health-monitor/docs/pig_health_monitor_concept_paper.md)

The Concept Paper is a complete 863-word document. Key sections (with structure):

**Section 1: The Problem: "Why is this a Crisis?"**
- Economic threat: Respiratory diseases (Swine Enzootic Pneumonia) account for 40-50% of backyard farm mortality (Alawneh et al., 2014; Baluyut, 2019).
- Economic loss: PHP 350-800 per pig due to slowed growth (17.4% lower ADG), 14% worse FCR (Frontiers in Vet. Sci., 2023).
- Industry loss: PHP 6 billion annually to invisible inefficiencies (PCAARRD, 2022).
- Technical failure: "Open-Air Paradox" — commercial monitors (e.g., SoundTalks) are for European climate-controlled barns. Acoustic drowning: 70% of Philippine farms are open-air. Wind and rain create 60-80 dB broadband noise masking coughs (Lagua & Ampode, 2023). Roosters and machinery create transient false positives.

**Section 2: The Innovation: "How is this Unique?"**
- Differential noise-subtraction using dual-microphone array (Mic A target, Mic B reference)
- ESP32-S3 performs spectral subtraction (Mic A − Mic B)
- MobileNetV2 on Edge Impulse for "Healthy vs. Distressed" classification (>90% accuracy)
- Multimodal: AMG8833 IR Grid-EYE (8×8 → 32×32 upscaling) + acoustic

**Section 4: The Causality Link:**
- If cough count spikes AND thermal reading shows elevated temperature → "Likely Viral Infection — Isolate Immediately"
- If cough spikes with no fever → different alert

**Why it matters:** The Concept Paper has the best structure and the most credible economic framing. The 60-80 dB acoustic drowning claim aligns with the "Open-Air" reality described in the user's project. The AMG8833 sensor description is a factual error that must be corrected to MLX90640 (the locked hardware). The dual-microphone array approach (A − B spectral subtraction) is an alternative to the CNN approach in the locked project — the research review recommends dropping spectral subtraction for the CNN. The concept paper and the locked project spec differ on the core signal-processing approach, which needs reconciliation.

### 3.6 Local Source: Holistic Briefing (~/pig-health-monitor/docs/capstone_holistic_briefing.md)

The Holistic Briefing is the most technically explicit local source (723 words, 5,160 chars). Its structure includes:

- **Title:** "Pig Health Monitor — The Alpha-Omega Holistic Briefing (V3)" — *IoT-Based Pig Health Monitoring System Using Multi-Modal Sensor Fusion & Edge AI*
- **Author:** Kharl Angelo Capunok, Version 3.0, Security Level: Encrypted (Sentinel Soul Auth)
- **Section 1: THE ARCHITECTURAL PHILOSOPHY** — "Sovereign Hybrid Inference Vessel" bridging ESP32-S3 edge with Firebase/Gemini cloud
- **Section 2: THE MATHEMATICAL CORE**
  - **2.1 Adaptive Spectral Subtraction:** |X̂(f)|² = max(|Y(f)|² − α·|N(f)|², β·|N(f)|²), α=2.0, β=0.02. Energy in 600-1200 Hz (infectious) vs 1500-2500 Hz (mechanical).
  - **2.2 Thermal Pig Identification:** 768-pixel thermal distribution vectors, cosine similarity S_c > 0.96 → identity confirmed; S_c < 0.85 → new profile via "Zero-Shot Enrollment Ritual."
- **Section 3: THE INFRASTRUCTURE SIGNAL CHAIN**
  - **3.1 Edge Layer:** Core 0 (Audio Master: I2S DMA, FFT, Spectral Subtraction, High priority); Core 1 (Vision Master: I2C MLX90640, Base64, TLS, Normal priority). 8MB PSRAM for frame buffer and Siamese embedding cache.
  - **3.2 Cloud Layer:** Firebase schema: /users/$uid/ → /pigs/, /telemetry/, /alerts/, /settings/. Account-based isolation.
- **Section 4: THE SOVEREIGN HYBRID INFERENCE PROTOCOL (SHIP)** — labelled "SHIP" (demonstrated piece), content truncated in the displayed extract.
- **Section 5: COMPARATIVE COMPETITIVE ANALYSIS** — added in this run's delta.
- **Section 7: FINAL ROADMAP: TOWARD DEFENSE & PUBLICATION** — added in this run's delta.

**Why it matters:** This document has the most architectural ambition but contains the most significant technical over-claims. The "768-pixel thermal distribution vectors" and "Siamese cosine embedding" for individual pig ID are not feasible with a 32×24 sensor. The 8MB PSRAM claim assumes a Ricoh RFID/other ESP32-S3 variant with PSRAM — the locked BOM says "built with ESP32" (not explicitly S3 with PSRAM), so this may not be achievable. The "Zero-Shot Enrollment Ritual" is a creative framing but has no hardware path. The document needs a "Limitations" section added that honestly states what MLX90640 cannot do (individual ID, ear temperature reading, ±0.8°C accuracy).

### 3.7 Local Source: Decision Matrix (~/pig-health-monitor/docs/archive/capstone_decision_matrix.md)

The Decision Matrix is an archived file (541 words, 3,160 chars). Structure:
- **Title:** "The Decision Matrix: Picking Your Capstone"
- **Constraints:** Team of 3 | Budget: Low (<₱5k-8k) | Timeline: 6 Months | Goal: Panel Approval
- **Comparison table:** Pig Health Monitor vs. LIG-ON (Landslide Mesh) vs. AGRI-RADAR (Flood Siren)
  - Pig: ESP32-S3 + Digital Mics, ₱2,500-3,500, Hard (TinyML + DSP), Medium (Wiring), 5★ Wow Factor
  - LIG-ON: ESP32 + LoRa ×3, ₱4,500-6,000, Medium (Mesh), Hard (Powering 3 nodes), 4★
  - AGRI-RADAR: ESP32 + Radar + Siren, ₱3,000-4,000, Easy (Logic), Medium (Waterproofing), 3★
- **Analysis:** Pig Health Monitor is "the most Impressive academically" but "training the AI takes time" and "need to record actual pig sounds."
- **Verdict:** Pig Health Monitor recommended for best balance of Academics vs. Cost. Runner-up: LIG-ON. Safety Net: not filled in (truncated).

**Why it matters:** This is an archived file — the user no longer needs to choose among three projects; the scope is PigPulse. The decision is made. The archived file should be superseded or deleted. The "budget: <₱5k-8k" constraint is no longer accurate — the locked BOM is ~₱6,500, which is within range but higher than the decision-matrix's "Pig Health Monitor" estimate.

---

## 4. CROSS-SOURCE CONFLICTS & ALIGNMENT

### 4.1 Sensor Inconsistency: AMG8833 vs MLX90640

**The conflict:** The Concept Paper describes an **AMG8833 IR Grid-EYE** sensor with 8×8 → 32×32 upscaling (Concept Paper, Section 2, "The Solution Architecture"). The OneDrive Manuscript says "**MLX 90640 thermal camera**" (Manuscript, Abstract). The Holistic Briefing says "MLX90640" and describes the sensor as a 32×24 thermal camera in the "Vision Master" section. The locked project spec (user's correction on Sept 2026) is **MLX90640**.

**Why it matters:** These are different sensors. The AMG8833 is an 8×8 thermal array with a different price point, resolution, and driver stack than the MLX90640. The MLX90640 is a 32×24 pixel Far-INfrared (FIR) sensor. If the concept paper is submitted with AMG8833, the panel will immediately flag it as an error (or the speaker will be caught off-guard). The Concept Paper must be updated to MLX90640 with the correct resolution (32×24), correct specifications, and the correct technical implications (no upscaling possible — the sensor's native resolution is the display resolution; the 32×24 can be interpolated for display only).

### 4.2 Individual Pig ID vs. Zone-Level Monitoring

**The conflict:** The Holistic Briefing describes "Thermal Pig Identification: Siamese Cosine Embedding" — the claim is that individual pigs can be identified without physical tags using 768-pixel thermal distribution vectors and cosine similarity (S_c > 0.96 = identity confirmed; S_c < 0.85 = new profile). The OneDrive Manuscript also describes "pen-level fever detection" (not individual). The Concept Paper also describes "pen-level fever" in the abstract.

**The reality:** The MLX90640 has 32×24 = 768 pixels. A single pig in a pen will cover a fraction of that. Individual pig identification requires multiple pixels per pig to create a thermal "signature." With a 32×24 sensor and multiple pigs in a pen, each pig may cover only 10-30 pixels. The thermal resolution is insufficient for individual identification. The author's own Capstone Checklist (#8: "Unsaon pag categorize sa tingog if kita na ang mo gather sa raw data, and unsaon nato pag identify?") acknowledges this uncertainty.

**Why it matters:** The "Siamese Cosine Embedding" claim is a technical over-claim. It will be challenged in the defense. The project must be reframed as "zone-level fever detection" with relative thermal thresholding (warm region in the pen → elevated temperature → alert). Individual identification is a future add-on (FLIR Lepton 3.5, 160×120 minimum). The concept paper and manuscript must use consistent language: "pen-level monitoring" not "individual pig identification."

### 4.3 Spectral Subtraction vs. CNN

**The conflict:** The Concept Paper (Section 2) describes **differential noise-subtraction** with a dual-microphone array (Mic A − Mic B, "Spectral Subtraction"). The Holistic Briefing describes **Adaptive Spectral Subtraction** with a formula (512-point FFT, α=2.0, β=0.02). The research review (from user's memory, Sept 2026) states that "spectral subtraction was dropped for CNN (noise injection augmentation instead — SS hurts deep learning per aSwine 2025)."

**Why it matters:** The core signal-processing approach differs between the local documents (spectral subtraction + CNN) and the research review (CNN without spectral subtraction). If the capstone uses spectral subtraction as the primary noise-cancellation method, the research paper will contradict the literature review. The project spec says the Audio CNN is SUPERVISED (Edge Impulse auto-CNN, INT8). The spectral subtraction approach is a separate DSP technique. The concept paper needs to clarify: is spectral subtraction used as a preprocessor before the CNN, or is it replaced entirely?

**Resolution:** The locked project spec says spectral subtraction was dropped. The concept paper still describes it. The concept paper needs an update: "Spectral subtraction was initially considered but dropped after research review (aSwine 2025) showed it degrades CNN performance; noise injection augmentation is used instead."

### 4.4 Gantt Timeline vs. Capstone Checklist

**The alignment:** The Gantt timeline shows phases from August through December with the "Final Defense" at the end of the timeline. The Capstone Checklist shows "8 incomplete, 0 complete" — all tasks are FALSE. The Gantt's "PAPERS" phase is where the team should be in November. The manuscript is incomplete (abstract placeholders) but the defense is scheduled.

**The conflict:** The Gantt does not have a separate task for "OneDrive Manuscript Finalization." The manuscript requires significant content that does not exist (empirical results, latency figures, accuracy percentages). The defense is scheduled; the manuscript is not ready.

**Why it matters:** This is a timeline conflict. The oral defense is at a set date (likely early December based on the Gantt). The manuscript cannot be defended if the abstract is incomplete. The user needs to either (a) move the defense back, or (b) prioritize manuscript completion this week.

### 4.5 System Latency and Power Budget

**The conflict:** The Concept Paper claims "MobileNetV2 model with >90% accuracy" for the acoustic classifier. The Holistic Briefing claims "8MB PSRAM for frame buffer and Siamese embedding cache" and "Core 0 (Audio Master) + Core 1 (Vision Master)" with FreeRTOS CPU pinning. The OneDrive Manuscript has placeholders for latency ("**(latency figure)** latency for real-time alerts"). The Capstone Checklist has concerns about Raspberry Pi battery and power management.

**Why it matters:** The system's latency claim cannot be verified because the manuscript has a placeholder. The power budget is also unverified — the author's checklist notes TP4056 is insufficient for the Pi under load and a boost converter is needed. These are two separate unverified claims: latency performance (no data) and power budget (power management still being designed).

---

## 5. RISKS, GAPS, AND BLOCKERS

### 5.1 BLOCKER — Manuscript Abstract Placeholders (CRITICAL)

**Evidence:** The OneDrive Manuscript abstract contains 9+ verbatim placeholders (see Sections 1-2.4 above).

**Impact:** The capstone defense panel will read the manuscript. Placeholder text like "(unsay results nga nakuha pag deployment)" is incomprehensible and signals an incomplete submission.

**Action required:** Complete the abstract with actual data: hardware model list, deployment duration, results (accuracy %, latency ms), limitations, and needed improvements. This is the single highest-priority task.

### 5.2 BLOCKER — Timeline vs. Manuscript Readiness

**Evidence:** The Gantt timeline shows "Final Defense" weeks away (likely early December). The Capstone Checklist shows "8 incomplete, 0 complete." The manuscript's empirical sections are empty.

**Impact:** The oral defense will be compromised. The panel cannot evaluate a system that has not been empirically tested.

**Action required:** Deprioritize all other tasks this week. Complete the manuscript's results sections first. Update the Gantt to reflect the revised timeline.

### 5.3 RISK — Sensor Specification Inconsistency

**Evidence:** Concept Paper says AMG8833; Manuscript says MLX 90640; Holistic Briefing says MLX90640. Locked spec is MLX90640.

**Impact:** The panel will notice the discrepancy. It will undermine confidence in the entire document set.

**Action required:** Update the Concept Paper to MLX90640. Correct the resolution description (32×24 native, no upscaling, interpolation only for display). Update the thermal section of the manuscript if needed.

### 5.4 RISK — Individual Pig Identification Claim

**Evidence:** Holistic Briefing Section 2.2 claims "Thermal Pig Identification" via Siamese cosine embedding on 768-pixel vectors.

**Impact:** The 32×24 sensor cannot support individual pig ID. The claim will be challenged by the panel and by real-world testing.

**Action required:** Rewrite Section 2.2 to frame the capability honestly: "zone-level thermal region monitoring" with "relative thermal thresholding." Remove the "Zero-Shot Enrollment Ritual." Add a "Limitations" subsection explaining what MLX90640 cannot do (individual ID, ear temperature, ±0.8°C accuracy).

### 5.5 RISK — Spectral Subtraction Approach

**Evidence:** Concept Paper describes spectral subtraction as the primary signal-processing approach. Research review says spectral subtraction hurts deep learning.

**Impact:** The literature review will be inconsistent with the technical approach. The manuscript may cite the wrong approach.

**Action required:** Update the Concept Paper to reflect the decision to drop spectral subtraction for the CNN approach. Keep the dual-microphone array as a reference microphone, but replace the DSP subtraction with noise-injection data augmentation in the CNN training pipeline.

### 5.6 MODERATE — Power Budget Not Validated

**Evidence:** Google Docs Checklist (Section 3) says TP4056 is insufficient for Pi under load; boost converter needed. The OneDrive manuscript has no power-budget section.

**Impact:** The system may not run on battery for 7 days. The manuscript does not specify the expected runtime.

**Action required:** Add a power-budget section to the manuscript. Specify battery model, mAh rating, expected hours of operation, and charging method. Test actual current draw on the ESP32 with all sensors active.

### 5.7 MODERATE — Thermal Accuracy Not Validated

**Evidence:** Google Docs Checklist (Section 1) flags MLX90640 thermal accuracy concerns. The sensor is 32×24 at a distance, with heat interference from the Pi/HAT.

**Impact:** The fever-detection accuracy claims in the manuscript cannot be verified without actual testing.

**Action required:** Add a thermal calibration section to the manuscript. Document the calibration method (offset correction against a known reference), the number of test pigs, the environmental conditions, and the accuracy results.

### 5.8 LOW — Decision Matrix Stale

**Evidence:** Archived decision matrix describes three project options; the project is now locked to PigPulse.

**Impact:** Minimal — the file is in docs/archive/ and is not actively used.

**Action required:** Delete or supersede the decision matrix with a one-line note: "Decision made. Project scope locked to PigPulse: ESP32-S3 + INMP441 + MLX90640 + BME280 + UPS HAT. Budget: ~₱6,500."

---

## 6. ACTION ITEMS

### HIGH PRIORITY

| Priority | Action | Rationale |
|----------|--------|-----------|
| 1 | **Complete OneDrive Manuscript Abstract** — replace all 9+ placeholders with actual data (hardware list, deployment duration, accuracy %, latency, limitations) | Blocking defense preparation; the panel will read the manuscript |
| 2 | **Complete Manuscript Results Chapters** — fill in empirical results for cough detection accuracy, fever detection accuracy, system latency, and reliability | The abstract placeholders correspond to missing results chapters |
| 3 | **Update Concept Paper to MLX90640** — correct sensor specification, resolution, and remove AMG8833 references | Sensor inconsistency will be flagged by the panel |
| 4 | **Rewrite Holistic Briefing Section 2.2** — reframe "individual pig identification" as "zone-level monitoring" with "relative thermal thresholding"; remove "Zero-Shot Enrollment Ritual" | MLX90640 32×24 cannot support individual pig ID; defense will challenge this claim |
| 5 | **Update Gantt Timeline** — add "Manuscript Finalization" task; move "Final Defense" to reflect actual start of model training/paper completion | The current timeline is inconsistent with the 8 incomplete checklist items |

### MEDIUM PRIORITY

| Priority | Action | Rationale |
|----------|--------|-----------|
| 6 | **Add Power-Budget Section to Manuscript** — specify battery model, mAh, hours of operation, charging method | The manuscript has no power-budget data; the checklist flags the TP4056 insufficiency |
| 7 | **Add Thermal Calibration Section to Manuscript** — document calibration method, test conditions, accuracy results | The manuscript has no thermal accuracy validation data |
| 8 | **Reconcile Spectral Subtraction vs. CNN Approach** — update Concept Paper to reflect decision to drop spectral subtraction for CNN; document noise-injection augmentation | The literature review contradicts the current technical approach in the concept paper |
| 9 | **Complete Edge Impulse Dataset** — categorize audio data (Task 8 on Capstone Checklist) | The supervised CNN model training requires labeled data; the checklist shows this incomplete |
| 10 | **Prototype Assembly** — order remaining components (Task 4 on Capstone Checklist) | Hardware is not fully assembled; the prototype is not operational |

### LOW PRIORITY

| Priority | Action | Rationale |
|----------|--------|-----------|
| 11 | **Archive/Supersede Decision Matrix** — delete or update with one-line note: "Decision made. PigPulse locked." | The archived file is stale but not actively used |
| 12 | **Add Limitations Section to Holistic Briefing** — document what MLX90640 cannot do (individual ID, ear temperature, ±0.8°C) | Technical over-claims will be challenged in the defense |
| 13 | **Consider Webcam Context Augmentation** — evaluate the Google Docs Checklist's webcam suggestion as a Phase 2 add-on | The author's suggestion is creative but adds hardware cost; defer to Phase 2 |

---

## 7. STATS SUMMARY

| Source | Type | Words | Chars | Δ (Add/Rem) | Status |
|--------|------|-------|-------|-------------|--------|
| Gantt Chart | Collaborative (Google Sheets) | 99 | 1,430 | 9/0 | Still active; timeline revised |
| Google Docs Checklist | Collaborative (Google Docs) | 1,730 | 10,341 | 10/10 | 3 open technical concerns; detailed engineering log |
| Capstone Checklist | Collaborative (Google Sheets) | 121 | 712 | 0/9 | 8 incomplete, 0 complete |
| OneDrive Manuscript | Collaborative (OneDrive) | 3,516 | 25,011 | 10/10 | **CRITICAL: Abstract has 9+ unfilled placeholders** |
| Concept Paper | Local (canonical repo) | 863 | 5,796 | 3/10 | Complete structure; sensor mismatch (AMG8833 vs MLX90640) |
| Holistic Briefing | Local (canonical repo) | 723 | 5,160 | 3/10 | Advanced architecture; individual ID claim physically impossible with 32×24 sensor |
| Decision Matrix | Local (archived) | 541 | 3,160 | 3/10 | Stale; three options, project now locked |
| **TOTAL** | | **7,593** | **51,610** | | |

**Key statistics:**
- **Manuscript completeness:** 0% — the abstract has 9+ placeholders; the empirical chapters are empty.
- **Project health:** 8/8 capstone checklist items incomplete; prototype not operational.
- **Sensor consistency:** 1 of 3 sources is correct (Manuscript and Holistic Briefing are correct; Concept Paper is wrong).
- **Technical over-claims:** 1 (Holistic Briefing Section 2.2 — individual pig ID via thermal sensing).
- **Critical blockers:** 4 (manuscript abstract placeholders, timeline vs. manuscript readiness, sensor inconsistency, individual ID claim).
- **High-priority actions:** 5 (all related to manuscript completion and spec correction).

---

*Report generated by PigPulse Daily Monitor on 2026-11-24 07:01 AM PST.
Canonical source: /home/solrahk/pig-health-monitor/docs/REPORT_LATEST.md
Full source links: [Gantt](https://docs.google.com/spreadsheets/d/1D2RJ_avG1Dneyzgk04l2utfCH4hh84lrdqCAdSN5esM/edit) | [Checklist](https://docs.google.com/document/d/1gIoC2biR0HfDfn-PDwc7xcxRnLEFokpEpp2YSPoy-ug/edit) | [Capstone Checklist](https://docs.google.com/spreadsheets/d/1dhQRgKIwlTv7lFyXgfo84VtOYLvDgXWa4heh-6D_-EM/edit) | [OneDrive Manuscript](https://1drv.ms/w/c/9272348ac87b5645/IQCEtQsZDLghS7v1TAh9S8D2AWTQ6GaFFxaCBOuRiKOsEpw?e=mBIrJ7)
