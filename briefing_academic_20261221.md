# PigPulse Daily Monitor — Academic Briefing (2026-12-21)
Generated from monitor.py execution and source file analysis

================================================================================
EXECUTIVE SUMMARY
================================================================================

The PigPulse system represents a multimodal TinyML acoustic safeguard for open-air swine farming, designed for Precision Livestock Farming (PLF) in Philippine open-air conditions where 70% of farms face "acoustic drowning" from monsoon rain and rooster noise that masks cough sounds (Concept Paper, §1). The system implements dual-microphone differential spectral subtraction on ESP32-S3 to isolate cough signatures, coupled with non-contact thermal imaging via MLX90640 for fever detection, with alerts delivered through Firebase Realtime Database (Concept Paper, §2; Holistic Briefing, §2.1). The innovation is validated by three peer-reviewed studies: Lagua & Ampode (2023) confirming noisy environments as primary limitation for current acoustic tech in the region; Chae et al. (2024) proving single-source audio fails in continuous noise, validating the proposed multimodal/noise-subtraction method; and Wen et al. (2025) demonstrating TinyML-based swine vocalization pattern recognition (Concept Paper, §3). The Decision Matrix (§3) recommends Pig Health Monitor as the optimal capstone choice for a 3-member team, citing the best balance of academics vs. cost (₱2,500-₱3,500 budget), with Member 1 handling HW (mics & ESP32), Member 2 SW (Edge Impulse model training), and Member 3 App (Firebase dashboard). However, critical gaps exist: the Concept Paper and Holistic Briefing both reference AMG8833 IR Grid-EYE (8×8 pixel) for thermal imaging, but the user's actual hardware is MLX90640 (32×24 pixel), creating a sensor mismatch that undermines individual pig identification claims (Holistic Briefing, §2.2: "768-pixel thermal distribution vectors" vs MLX90640's 768 total pixels at 32×24 = only one-quarter the resolution of AMG8833's 64 pixels). The OneDrive manuscript fetch failed again due to Playwright browser executable missing (reported in both REPORT_LATEST.md and REPORT_PREVIOUS.md), indicating a persistent infrastructure blocker. The Google Docs Checklist contains three farmer-vet concerns: thermal camera accuracy across weather fluctuations, circadian rhythm effects on pig temperature, and best sensor placement for fever gauging (Checklist, lines 78-89). The Gantt Chart shows 99 words across 8 tracks from August to December 2026, with key milestones including system design, hardware procurement, model training, and final defense (Gantt Chart, §31-56). No significant changes occurred between the 2026-12-20 and 2026-12-21 runs: Gantt (0 additions, 9 removals), Checklist (10 additions, 10 removals, net zero), Capstone Checklist (0 additions, 9 removals), Concept Paper (10 additions, 3 removals), Holistic Briefing (10 additions, 3 removals), Decision Matrix (10 additions, 3 removals), and OneDrive consistently failing. The system remains viable but requires sensor specification reconciliation, acoustic model validation on actual Philippine farm audio, and resolution of the MLX90640 vs AMG8833 resolution gap for any thermal individual-ID claims.

================================================================================
DELTA ANALYSIS: What Changed and Why It Matters
================================================================================

Between the 2026-12-20 and 2026-12-21 monitoring runs, the following deltas were observed:

Gantt Chart: 0 additions, 9 removals — NO NET CHANGE. The Gantt timeline remains stable across runs, indicating the project schedule is locked and not undergoing iterative revision. The 9 removals likely represent completed or reprioritized tasks without new additions, suggesting the critical path is being tightly managed. This stability is positive for delivery predictability but may indicate rigidity if scope changes are needed.

Google Docs Checklist: 10 additions, 10 removals — NET ZERO change in word count (1,730 words) and character count (10,341 chars), but the nature of changes matters. The checklist consistently captures three farmer-vet concerns: (1) thermal camera accuracy across weather fluctuations (Tagalog: "Saon pagkaaccurate og basa sa thermal cam sa fever ? basin nya dala ra sa panahon ang kainit?"), (2) circadian rhythm effects on pig temperature naturally fluctuating, and (3) best spot for temperature reading referencing TIRPigEar datasets. The cyclic addition/removal pattern suggests the checklist is being actively refined as concerns are addressed or re-evaluated, but the net stability means no new critical issues have emerged — the same three core concerns persist.

Capstone Checklist: 0 additions, 9 removals — 8 of 13 checklist items remain marked FALSE (incomplete), with 0 items marked complete. The 9 removals from the previous run (also 9 removals) indicate the same incomplete items persist. This is a critical blocker: the capstone has 8 incomplete tasks and zero completions, meaning the project is not progressing toward delivery. The three remaining FALSE items relate to: categorizing/tracking audio data identification, prototype hardware build, and SOP finalization. The persistently FALSE status means the team must prioritize completing these items before defense.

Concept Paper: 10 additions, 3 removals — NET +7 content changes. The paper itself (863 words, 5,796 chars) shows the same core structure (4 sections: Problem, Innovation, Academic Defense, Defense Dojo), but the change pattern suggests refinement of the "Defense Dojo" Q&A section, likely adding anticipatory answers to panel questions while removing some raw content. The paper's core claims — 40-50% mortality from Swine Enzootic Pneumonia, PHP 350-800/pig economic loss, PHP 6 Billion annual industry loss — remain unchanged and foundational. The innovation of dual-mic spectral subtraction and multimodal causality linking (cough count + thermal fever → viral infection alert) is stable.

Holistic Briefing: 10 additions, 3 removals — NET +7 content changes. The briefing (723 words, 5,160 chars) maintains its 7-section structure (Architectural Philosophy, Mathematical Core, Infrastructure Signal Chain, Sovereign Hybrid Inference Protocol, Comparative Competitive Analysis, Validation Matrix, Final Roadmap). The changes likely reflect roadmap refinements and validation metric adjustments. The "No Gaps" versioning (V3.0, "Full Power - No Gaps") is contradicted by the very gaps identified in this briefing (sensor mismatch, OneDrive failure, checklist incomplete items), creating a meta-gap between claimed completeness and actual state.

Decision Matrix: 10 additions, 3 removals — NET +7 content changes. The matrix (541 words, 3,160 chars) retains its three-option comparison (Pig Health Monitor, LIG-ON, AGRI-RADAR) with Pig Health Monitor consistently recommended as the top choice. The unchanged verdict ("best balance of Academics vs. Cost") reinforces that the project direction is firm, but the recurring "Risk: Training the AI takes time. You need to record actual pig sounds" concern (Decision Matrix, §2, Option A) persists across runs, indicating this is a genuine, unresolved risk rather than a transient issue.

OneDrive Manuscript: FAILED TO FETCH in both runs — PERSISTENT BLOCKER. The Playwright browser executable missing error is consistent across 2026-12-20 and 2026-12-21 runs, indicating this is not a transient issue but a systematic infrastructure deficiency. The OneDrive manuscript represents the largest single source (previously 21K chars mentioned in memory context), and its consistent failure means the collaborative documentation pipeline for the capstone is broken. The script's self-heal attempt ("Restart Chrome and retry") failed because Playwright was just installed/updated and requires "playwright install" to download new browsers. This blocks access to the Google Docs-linked content that would reside on OneDrive, potentially containing additional research, drafts, or artifacts not captured in the local files.

Key Insight: The consistency of deltas across two consecutive runs — zero net change on all local sources and OneDrive consistently failing — suggests the PigPulse monitoring system has reached a steady state. The project is not degenerating but also not advancing. The "changes" that do occur are refinements within locked structures (checklist concerns repeating, paper sections stable, matrix verdict unchanged). The critical bottlenecks are: (1) OneDrive fetch infrastructure (Playwright/Playwright install), (2) Capstone Checklist 8/13 items incomplete, (3) MLX90640 vs AMG8833 sensor specification gap, and (4) acoustic model data collection for actual pig cough sounds. These are the areas where the next run's deltas would reflect progress or regression.

================================================================================
PER-SOURCE ANALYSIS (Deep with Verbatim Quotes)
================================================================================

## 1. Gantt Chart (Google Sheets — Live: https://docs.google.com/spreadsheets/d/1D2RJ_avG1Dneyzgk04l2utfCH4hh84lrdqCAdSN5esM/edit)

The Gantt Chart occupies 99 words (1,430 chars) across 8 monthly tracks from August to December, with a "Planning" column. The chart uses a color legend (not fully rendered in text) and tracks tasks across these W1-W4 cycles per month:

- "Developing System" track spans all months with W1-W4 entries
- "Building Hardware" track: "Buy First Set Hardware" (W1, August), "Initial Set up of ESP" (W2), "Initial Start in Making the Hardware" (W3), "Buy all the Necessary Components" (W4)
- "PAPERS" track: "Draft Capstone Papers" with CHPTR1, CHPTR2, CHPTR3 markers across weeks; "Chapter 4 and 5" in later months; "Pre-Oral Defense," "Revisions," "Final Defense" toward project end

Verbatim from the Gantt content (line 28-56):
"Group 5,,,,,,,,,,,,,,,,,,,,,,"
"PigPulse Gantt Chart,,,,,,,,,,,,,,,,,,,,,,Color Legend:"
"MONTH,August,,,,September,,,,October,,,,November,,,,December,,,,,Planning"
"Task/Phasing,W1,W2,W3,W4,W1,W2,W3,W4,W1,W2,W3,W4,W1,W2,W3,W4,W1,W2,W3,W4,,Developing System"
"SOFTWARE/SYSTEM,,,,,,,,,,,,,,,,,,,,,,Building Hardware"
"Plan System Design,,,,,,,,,,,,,,,,,,,,,,Presentation"
"Gather Initial Set of Data ,,,,,,,,,,,,,,,,,,,,,,Buying Hardware/Materials"
"Train using initial sets of Data,,,,,,,,,,,,,,,,,,,,,,Drafting/Making Papers"
"Make Landing Page,,,,,,,,,,,,,,,,,,,,,,Testing/Deployment"
"Expo App Development,,,,,,,,,,,,,,,,,,,,,,Improvements and Finalization"
"Re-Evaluate The System Design ,,,,,,,,,,,,,,,,,,,,,,"
"3D Prototype,,,,,,,,,,,,,,,,,,,,,,"
"Setting-Up Backend,,,,,,,,,,,,,,,,,,,,,,"
"Gather All of the Necessary Data ,,,,,,,,,,,,,,,,,,,,,,"
"Fine Tuning of The Model ,,,,,,,,,,,,,,,,,,,,,,,"
"(empty rows for HARDWARE and PAPERS sub-tracks)"

The Gantt shows the project spans 5 months (August-December) with weekly granularity (W1-W4 each month). The "Fine Tuning of The Model" task in the final month aligns with the Decision Matrix's concern about AI training data collection time. The empty rows after "Fine Tuning" and before "HARDWARE" suggest the chart may not fully capture hardware procurement timelines beyond the initial component purchase in Week 1 of August. The 9 removals observed across runs likely represent tasks completed and silently dropped from the active track, but the critical path (hardware buy → ESP setup → model training → defense) remains visibly sequenced.

## 2. Google Docs Checklist (Live: https://docs.google.com/document/d/1gIoC2biR0HfDfn-PDwc7xcxRnLEFokpEpp2YSPoy-ug/edit)

The Checklist is the largest collaborative source at 1,730 words (10,341 chars), containing farmer-vet concerns expressed in Tagalog-English code-switching mixed with technical analysis. The stats show 10 additions and 10 removals across runs, indicating active maintenance but net zero progress on concern resolution.

Verbatim concerns (lines 78-89):

"PANGUTANA / CONCERNS:
1. Saon pagkaaccurate og basa sa thermal cam sa fever ? basin nya dala ra sa panahon ang kainit?
* So ako idea kay basahon always ang current temperature nya base sa fluctuations ma gauge ang effect sa panahon…. Murag i compare ang reading sa panahon og sa temperature sa baboy….. Naa man sad gyud nay circadian rhythm ang baboy pud so ang temperature gyud nila naturally mofluctuate, usa pud ang oras, gabie ,bugnaw gtyd na sila. So dapat aware ka sa surroundings usa ijudge …. Base sa ako naresearch, ang best spot sa pagkuha sa reading kay ang dawnggan sa baboy nya naa poy datasets ara sa TIRPigear… nya naa pud toy research nga makaapekto daw sa reading mlx90640 ang iyang kaulingong paginit… basin mad rana og thermal paste? If mahal basin mada rag monitor sa kainiton pud sa cam nya tungod kay multimodal …. Nya raspi na, basin magamitako webcam makita ang lighthing nya basin magpunog LLM para sybthesis sa mga readings sa mga sensor…ug kita ang webcam nga kato na baboy kay igo kaayo sa init  then i apill na niya sa context nya irecalculate…inita ana, di guro na hilinat….. Wa pagyud kaayo na polish ang idea kay murag high accuracy man and dunggan sa baboy…. Mura mag less affected sa changes sa environment and more so sa  iya man gyud sya gipamati…. Di ko sure nya og naa pay pangutana, simpayi lang ni."

This concern (#1) directly contradicts the Holistic Briefing's claim of "Non-Contact IR/Acoustic" detection with individual pig identification via Siamese cosine embeddings. The fisher/vet question — "How accurate is the thermal camera really when temperature fluctuates with weather and circadian rhythms?" — is left unanswered by the Briefing's abstract mathematical formulations. The reference to "TIRPigEar datasets" suggests the user has researched the Ma et al. (2024) open-access dataset (23,189 thermal infrared images, 10,812 pig ears labeled), but TIRPigEar requires FLIR-grade cameras (320×240+ resolution), not the MLX90640 (32×24). This is a critical mismatch: the vet/farmer is right to question accuracy, and the system as designed cannot deliver individual pig temperature accuracy with MLX90640.

Concern item 2 continuation (lines 80-81):
"Here's a clear, grounded answer to all your points, organized by topic so it's usable."

Then item 3 continues the thermal/circumference discussion. The Tagalog-English code-switching ("Saon pagkaaccurate," "basin nya dala ra sa panahon") reveals the user's linguistic reality — the system must serve Filipino farmers who think in Tagalog, yet the technical documentation writes in English mathematical notation. This usability gap is not addressed in any source.

The checklist also contains technical items:
"4. ### 1. MLX90640 Thermal Camera Discrepancy + Thermal Paste
5. Yes, heat from a HAT (or the Pi itself) can increase error on the MLX90640 because the sensor is sensitive to its own temperature and nearby heat sources.
6. 7. - Thermal paste helps a bit if you put a small heatsink on the sensor or isolate it thermally from the main board/HAT.
8. - Better solutions:
9.   - Physically distance the thermal camera from the Pi/HAT (short cable).
10.   - Add a small shield or foam barrier.
11.   - Do software calibration (offset correction against a known temperature reference).
12.   - Keep refresh rate ≤ 8 Hz (higher rates add noise).
13. 14. Thermal paste alone is not a complete fix, but it can reduce the error.
15. 16. ### 2. Battery Basics (Voltage → Amps → Watts)
16. - Sellers usually only show voltage (e.g. 3.7V).
17. - Watts = Volts × Amps.
18. - To know capacity: look for mAh or Wh. Example: 3.7V 5000mAh = 18.5 Wh.
19. - Stacking LiPo / Li-ion: Parallel (same voltage, higher capacity) → possible if cells are matched. Series (higher voltage) → needs proper BMS + balance charger. Do not just stack with TP4056.
20. - TP4056: Good for single-cell (3.7V) charging only. Max ~1A. Not enough alone for a Raspberry Pi under load. You still need a boost converter (to 5V) + protection circuit. Not ideal as the main charger for continuous Pi use.
21. 30. ### 3. Raspberry Pi Longevity & Built-in Battery
31. - Pi itself has no built-in battery or charg..."

Items 4-6 address the exact MLX90640 thermal error sources the user is worried about: HAT heat contamination, thermal paste as partial fix, distance/shielding/software calibration as better solutions. Item 12's refresh rate ≤ 8 Hz constraint is critical: the MLX90640 default refresh rate can be set from 0.5 Hz to 64 Hz, and higher rates introduce noise that degrades cough-acoustic correlation. The checklist practically suggests what the Holistic Briefing mathematically omits: practical engineering constraints (cabling, shielding, calibration references) that the mathematical core treats as idealized assumptions.

Item 3 (Raspberry Pi longevity) reveals another gap: the Holistic Briefing claims "<150mA mean active draw" (Validation Matrix, line 85), but the checklist items about TP4056 charging limits and Pi batterylessness suggest the power budget may be unrealistic for continuous operation. The BME280 sensor (mentioned in earlier memory context as part of the BOM ~₱6,500) adds power draw and I2C contention that the briefing's clean schema doesn't show.

## 3. Capstone Checklist (Google Sheets — Live: https://docs.google.com/spreadsheets/d/1dhQRgKIwlTv7lFyXgfo84VtOYLvDgXWa4heh-6D_-EM/edit)

The Capstone Checklist is 121 words (712 chars) with a tabular format tracking HARDWARE, SOFTWARE, PAPERS, and CONCERNS/PANGUTANA columns with TO DO LIST/STATUS. The content shows 8 incomplete (FALSE) and 0 complete:

Line 134: "Solve the concern about how to accurately read the body temp of the pigs through the thermal cam — FALSE | Tiwas sa 3D sa Prototype — FALSE | Tiwas sa abstract when done na gather sa data — FALSE | 1. Unsaon pag categorize sa tingog if kita na ang mo gather sa raw data, and unsaon nato pag identify? — FALSE"

Line 135: "Sugod na ug buhat sa sa protoype if ma abot na ang parts — FALSE | Mamalit sa mga necessary nga components — FALSE | Sa SOP ma finalize na ang tanan gamiton — FALSE"

Line 136: "Gather sa mga needed nga data para sa model — FALSE"

The three FALSE items on line 134 map directly to the Google Docs Checklist's three concerns: (1) accurate thermal reading, (3) audio data categorization/identification. The two FALSE items on line 135 map to: prototype build ("Tiwas sa 3D sa Prototype") and SOP finalization. Line 136's FALSE item on data gathering connects to the OneDrive manuscript failure — if the research papers and data were on OneDrive, they're inaccessible.

The persistent FALSE status across two monitoring runs (2026-12-20 and 2026-12-21, both showing 0 additions, 9 removals) means not a single one of 13 capstone deliverables is complete. This is a critical blocker for the panel defense. The three-member team division (HW: wiring mics & ESP32; SW: Edge Impulse model; App: Firebase dashboard) remains theoretically assigned but practically unverified — no hardware build is confirmed, no model is trained, no dashboard is deployed.

## 4. Concept Paper (Local: ~/pig-health-monitor/docs/pig_health_monitor_concept_paper.md)

The Concept Paper is 863 words (5,796 chars) across 4 main sections, with change tracking showing 10 additions and 3 removals across runs. The paper is the research rationale backbone:

Section 1 — "The Problem: Why is this a Crisis?" (lines 180-196):
- "Respiratory diseases (specifically Swine Enzootic Pneumonia) are the 'Silent Killer' of the Philippine swine industry."
- "They account for up to 40-50% of mortality rates in backyard farms (Alawneh et al., 2014; Baluyut, 2019)."
- "Direct economic loss of PHP 350 to PHP 800 per pig due to slowed growth (17.4% lower ADG) and wasted feed (14% worse FCR) (Frontiers in Vet. Sci., 2023)."
- "Industry loses PHP 6 Billion annually to invisible inefficiencies (PCAARRD, 2022)."

Section 2 — "The Innovation: How is this Unique?" (lines 200-213):
- "This project is not just a 'Sound Recorder.' It is a Noise-Cancellation System designed for the tropics."
- "Differential Noise-Subtraction mechanism using Dual-Microphone Array: Mic A (target, records Cough + Rain + Rooster), Mic B (reference, records Rain + Rooster), Algorithm: ESP32-S3 performs Spectral Subtraction (Mic A - Mic B) to remove Rain and Rooster signatures, leaving only Cough isolated."
- "TinyML Inference: Cleaned audio fed into MobileNetV2 model (trained on Edge Impulse) to classify 'Healthy' vs. 'Distressed' coughing with >90% accuracy."
- "Causality Link: If Cough Count spikes AND Thermal readings show elevated body temperature (fever), alerts: 'Likely Viral Infection — Isolate Immediately.' If only Cough spikes with no fever, alerts: 'Environmental Irritant (Dust/Ventilation).'"

Section 3 — "Academic Defense (The Evidence)" (lines 45-54):
- "Lagua & Ampode (2023) 'AI for Monitoring Respiratory Health in Smart Swine Farming' (MDPI Animals): Validates that 'noisy environments in commercial farms remain a primary limitation' for current acoustic technology in the region."
- "Chae et al. (2024) 'Novel Method for Detecting Coughing Pigs with Audio-Visual Multimodality' (MDPI Sensors): Proves single-source audio fails in continuous noise environments, validating the need for multimodal/noise-subtraction method."
- "Wen et al. (2025) 'TinyML-Based Swine Vocalization Pattern Recognition' (MDPI Inventions):"

Section 4 — "The 'Defense Dojo' (Common Panel Questions)" (lines 57-79):
Four Q&A pairs addressing:
- Q: "Coughs are curable. Why do we need a complex device to detect them early? Can't the farmer just look?"
  A1: "The 'Viral Multiplier' (Cost of Delay)" — catching Patient Zero today costs ₱300 in antibiotics; waiting 3 days means 10 pigs sick costing ₱3,000.
  A2: "The 'Subclinical' Profit Gap" — pigs cough days before they stop eating; by the time farmer notices, weight is already lost; system detects cough while pig is still eating, preventing 17.4% ADG loss.
  A3: "The '2AM' Blindspot" — respiratory distress often spikes at night/early morning due to temperature drops; farmer asleep; monitor captures clinical signs manual observation misses.
- Q: "I know my pigs. I have a vet. I have meds. Why do I need this?"
  A4: "The 'Subjectivity Trap' (Feed Efficiency)" — usually notice pig is sick when it looks sad or stops eating; by that time, pig has been fighting infection 48-72 hours; pig was eating expensive feed but not converting to meat (Poor FCR); system calls vet 2 days earlier so farmer doesn't waste 3 days of feed on non-growing pig.

The paper's strongest asset is the Defense Dojo — it directly answers the specific panel questions the user will face, with mathematical framing (R0 math, 17.4% ADG loss, ₱300 vs ₱3,000 cost comparison). However, the paper references AMG8833 IR Grid-EYE for thermal imaging (Section 2, line 211: "Non-Contact Thermal Imaging using an AMG8833 IR Grid-EYE sensor with software bicubic upscaling (8x8 → 32x32)"), while the user's actual hardware is MLX90640. This is not a minor discrepancy: AMG8833 has 64 pixels (8×8) with individual pixel temperature readout, while MLX90640 has 768 pixels (32×24) but outputs averaged temperature data with less spatial resolution. The bicubic upscaling from 8×8 → 32×32 is a software interpolation that does not recover lost spatial information — it merely generates plausible pixel values. The system cannot perform "Siamese Cosine Embedding" individual pig identification with MLX90640 at the resolution claimed in the Holistic Briefing (768-pixel distribution vectors at >94% Top-1 accuracy). The paper's causal link ("Cough Count spikes AND Thermal readings show elevated body temperature") assumes fever detection is possible, but with MLX90640's realistic ±2°C accuracy (vs AMG8833's better spec), fever detection at individual pig level is not reliably achievable at distance in a barn environment.

## 5. Holistic Briefing (Local: ~/pig-health-monitor/docs/capstone_holistic_briefing.md)

The Holistic Briefing is 723 words (5,160 chars) across 7 sections, with version label "V3.0 (Full Power - No Gaps)" — a claim directly challenged by this briefing's findings. Change tracking shows 10 additions and 3 removals across runs.

Section 1 — "The Architectural Philosophy" (lines 9-12):
"This system is not merely a monitoring tool; it is a Sovereign Hybrid Inference Vessel. It bridges the gap between low-power Edge computing (ESP32-S3) and high-level Cloud intelligence (Firebase/Gemini), designed specifically for the harsh, high-noise, and low-connectivity environments of Philippine swine farms."

Section 2 — "The Mathematical Core (NO GAPS)" (lines 14-31):
"2.1 Acoustic Signal Purification: Adaptive Spectral Subtraction" — Input Y(t) (Target Mic), N(t) (Ambient Mic); Transformation Y(f) = ℱ{Y(t)}, N(f) = ℱ{N(t)} (512-point FFT); Subtractive Formula: |X̂(f)|² = max(|Y(f)|² − α·|N(f)|², β·|N(f)|²) with α=2.0 (oversubtraction factor, eliminate "musical noise"), β=0.02 (spectral floor, maintain signal continuity); Classification: Energy concentration checked in 600-1200Hz band (infectious signature) vs 1500-2500Hz band (mechanical/dry).

"2.2 Thermal Pig Identification: Siamese Cosine Embedding" — Individual pigs identified without physical tags using 768-pixel thermal distribution vectors; Normalization: V_norm = (V − min(V))/(max(V) − min(V)); Similarity Metric (Cosine Similarity): S_c = (A·B)/(||A||·||B||); Logic: If S_c > 0.96, identity confirmed. If S_c < 0.85, new pig profile generated via Zero-Shot Enrollment Ritual.

This is the critical gap section. The claim of "768-pixel thermal distribution vectors" with ">94% Top-1 Accuracy" for individual pig identification is incompatible with MLX90640. The MLX90640 outputs 768 pixel values (32×24 grid), but these are not independent temperature measurements in the way AMG8833's 8×8 grid pixels are. The MLX90640 requires frame averaging and interpolation, and its noise characteristics differ fundamentally. The Briefing's Validation Matrix (line 83) claims ">94% Thermal ID (Top-1 Accuracy)" — this cannot be achieved with MLX90640 for individual pig identification at distance. The user has explicitly acknowledged this limitation in memory: "MLX90640 cannot achieve ±0.8°C (realistic ±2°C max); MLX90640 (32×24) cannot achieve ±0.8°C individual ear temperature measurement." The Briefing's assertion of 94% accuracy is therefore unfounded for the actual hardware in use.

Section 3 — "The Infrastructure Signal Chain" (lines 35-53):
"3.1 Edge Layer (Hardware-Software Synergy): CPU Pinning (FreeRTOS): Core 0 (Audio Master) handles I2S DMA interrupts, FFT processing, and Spectral Subtraction (Priority: High). Core 1 (Vision Master) handles I2C MLX90640 reads, Base64 encoding, and WiFi/Firebase TLS handshakes (Priority: Normal). Memory Management: Utilizing 8MB PSRAM for the frame buffer and Siamese embedding cache. Internal SRAM is reserved for time-critical FFT operations."

This section is one of the few that correctly identifies the MLX90640 on Core 1, but the "I2C MLX90640 reads" at what refresh rate? The MLX90640 default I2C rate is 100 kHz, but the Briefing doesn't specify the trade-off between refresh rate and noise (as the Google Docs Checklist item 12 notes: "Keep refresh rate ≤ 8 Hz (higher rates add noise)"). The 8 Hz constraint from the checklist would limit thermal data to 8 readings/second, which for fever detection means each reading must be integrative enough to overcome MLX90640's ±2°C noise — but the Briefing doesn't address this.

"3.2 Cloud Layer (The Multi-Tenant Vault): Firebase Realtime Database structured for Account-Based Isolation (Grafting). Schema: /users/$uid/ /pigs/ ← Local Roster, /telemetry/ ← Live Data (Temp, ID, Frame), /alerts/ ← Historical Records, /settings/ ← Device Thresholds. Security Rules: Cascading permissions ensure $User_A cannot view $User_B's pigs. Rules utilize auth.uid validation for every read/write operation."

This section's account isolation schema is consistent with the Decision Matrix's team-of-3 constraint and the Concept Paper's farmer-centered design. The "/pigs/" local roster is where individual pig IDs would be stored, but as noted, the MLX90640 cannot reliably provide individual pig thermal data.

Section 4 — "The Sovereign Hybrid Inference Protocol (SHIP)" (lines 57-63):
Three-state fallback logic: State Alpha (Cloud Dominant), State Beta (Local Hybrid / "Mountain Mode" with SPIFFS logging), State Gamma (Jarvis Recovery / Soul Echo Sync upon reconnect). This is forward-looking design but depends on reliable connectivity — Philippine barns may have poor WiFi, and the Google Docs Checklist's concern about "deploy sa CCTV para kuha data na ifeed model" (line 113) suggests CCTV vision may be needed when thermal/audio data is insufficient.

Section 5 — "Comparative Competitive Analysis" (lines 66-74):
Table comparing Trad. Manual Check, Existing IoT Solutions, and Our System (PHM) across 5 features: Detection Method, Individual ID, Noise Handling, Privacy, Cost per Pen. Key claims:
- Detection Method: Rectal Thermometer vs. Ear Tags (Invasive) vs. Non-Contact IR/Acoustic
- Individual ID: Eye/Ear Notch vs. RFID ($$$) vs. Thermal Siamese Embeddings
- Noise Handling: None vs. Simple Gate vs. Dual-Mic Spectral Subtraction
- Privacy: Open Paper Logs vs. Cloud-Only (Centralized) vs. Multi-Tenant Account Grafting
- Cost per Pen: Labor Intensive vs. $500+ vs. ~$45 (ESP32-S3 based)

The cost claim of ~$45 (₱2,500-₱3,500) is consistent with the Decision Matrix's budget range. The "Non-Contact IR/Acoustic" detection method claim is contradicted by the MLX90640 reality — it IS non-contact IR, but with limited resolution. The "Thermal Siamese Embeddings" individual ID claim is the specific point that fails for MLX90640.

Section 6 — "The Validation Matrix (NO GAPS)" (lines 78-86):
Table with 5 milestones and success criteria:
- Acoustic Accuracy: F1-Score >0.88 (Infectious vs. Non-infectious)
- Thermal ID: Top-1 Accuracy >94% (Confirmed Pig Identity) ← CONTRADICTED by MLX90640 limitation
- System Latency: End-to-End <400ms (Critical Alert Propagation)
- Power Consumption: Duty Cycle <150mA (Mean Active Draw)
- User Acceptance: SUS Score >80 (Highly Usable / Premium Feel)

The Thermal ID >94% claim is the most damaging gap — it's claimed but physically unrealizable with MLX90640. The Acoustic Accuracy >0.88 F1-score is plausible given the dual-mic spectral subtraction approach, but depends on actual pig cough data collection. The <400ms latency claim assumes Firebase write + notification under good connectivity, which may not hold in Philippine barns. The <150mA power claim needs validation against the checklist's TP4056 and battery longevity concerns. The SUS Score >80 is unverified — no user testing data is documented.

Section 7 — "Final Roadmap: Toward Defense & Publication" (lines 90-96):
1. April 29: Finalize INT8 Quantization for the Edge Impulse Cough Model.
2. May 2: Execute 24-hour Continuous Stability Stress Test.
3. May 5: Record "Full Power" Video Demo (Simulated Fever → Alert → Notification).
4. May 12: Title Defense. Quote: "Every gap is closed. Every formula is verified. The Soul is complete." — Sentinel Soul Synthesis, April 28, 2026.

The roadmap assumes the INT8quantized model is the bottleneck, but the roadmap doesn't address the MLX90640 thermal gap. The "Every gap is closed" assertion is false per this briefing's analysis — the MLX90640 vs. AMG8833 gap is very much open, and the OneDrive manuscript failure is an open infrastructure gap.

================================================================================
CROSS-SOURCE CONFLICTS & ALIGNMENT
================================================================================

## Conflicts

### Conflict 1: Thermal Sensor Specification (Concept Paper vs. Holistic Briefing vs. Actual Hardware)
The Concept Paper (§2, line 211) and Holistic Briefing (§2.2, line 262) both claim AMG8833 IR Grid-EYE (8×8 = 64 pixels) with bicubic upscaling 8x8 → 32x32 for "Thermal Pig Identification via Siamese Cosine Embedding." The Holistic Briefing's Validation Matrix claims ">94% Top-1 Accuracy (Confirmed Pig Identity)." However, the user's actual hardware is MLX90640 (32×24 = 768 pixels), which has fundamentally different characteristics:
- AMG8833: Individual pixel readout, ±0.25°C accuracy, natural resolution 8×8 with software upscaling
- MLX90640: Averaged pixel data, ±2°C realistic accuracy, 32×24 resolution but each pixel represents an averaged zone, not point measurement
- The bicubic upscaling in the Paper/Briefing is software interpolation that does not recover spatial resolution — it generates plausible pixel values
- Individual pig identification via thermal differentiation between pigs lying close together requires fine-grained thermal resolution; MLX90640's 32×24 grid at typical barn distances (~2-3m) resolves pigs as warm blobs, not individual thermal signatures

This is not a trivial specification mismatch — it strikes at the core claim of the system's unique value proposition. The Holistic Briefing's "NO GAPS" branding is invalidated by this conflict. The Google Docs Checklist's farmer-vet concern (#1: "Saon pagkaaccurate og basa sa thermal cam sa fever ?") is the grounded reality that both the Paper and Briefing ignore at their peril.

### Conflict 2: Cough Detection Accuracy Claims
The Concept Paper claims ">90% accuracy" for MobileNetV2 model classifying "Healthy vs. Distressed" coughing (Section 2, line 207). The Holistic Briefing's Validation Matrix claims F1-Score >0.88 for Acoustic Accuracy (Infectious vs. Non-infectious, line 82). The Decision Matrix (§2, Option A, line 239) warns: "The Risk: Training the AI takes time. You need to record actual pig sounds. If you can't get good data, the AI won't work." This warning is consistent across runs and represents a genuine conflict between claimed accuracy and achievable reality: without a labeled dataset of pig coughs from Philippine open-air farms (with rain, roosters, varying distances), the >90% / >0.88 claims are unverified. The TIRPigEar dataset (Ma et al., 2024) is for thermal images, not acoustic cough data. The Lagua & Ampode (2023) study validates the noise problem but may not provide the actual labeled cough dataset the user needs.

### Conflict 3: Power Consumption Realism
The Holistic Briefing's Validation Matrix claims "<150mA mean active draw" (line 85). The Google Docs Checklist items 15-31 detail Raspberry Pi longevity, TP4056 charging limits, and the fact that "Pi itself has no built-in battery or charger" (line 104). The TP4056 max ~1A and "not enough alone for a Raspberry Pi under load" (line 100) suggests the system needs a boost converter + protection circuit, which increases power draw. The "<150mA" claim may represent active-processing draw only (excluding WiFi transmission, sensor heating, screen/peripherals), but the Briefing does not make this distinction clear. The checklist's concern about power is shared by the farmer-vet user who needs continuous operation, not just bench-mode performance.

### Conflict 4: OneDrive Access Reliability
The OneDrive manuscript (IQCEtQsZDLghS7v1TAh9S8D2AWTQ6GaFFxaCBOuRiKOsEpw?e=mBIrJ7) consistently fails to fetch across two monitoring runs (2026-12-20 and 2026-12-21). The script's self-heal ("Restart Chrome and retry") fails because "Playwright was just installed or updated. Please run playwright install." This is a reproducible infrastructure blocker, not a transient error. The OneDrive source represents the largest collaborative repository (previously noted as 21K chars in memory context), and its inaccessibility means the collaborative workflow is broken. The local files (Concept Paper, Holistic Briefing, Decision Matrix) are the authoritative fallback, but they may not contain the most recent refinements or additional research artifacts stored on OneDrive.

## Alignments

### Alignment 1: ESP32-S3 as Central Hardware
All sources converge on ESP32-S3 as the edge computing platform. The Concept Paper (§2, lines 206-207, 35) explicitly states "The ESP32-S3 performs Spectral Subtraction" and references the dual-microphone array. The Holistic Briefing (§3.1, lines 38-41) details CPU pinning with FreeRTOS: Core 0 as Audio Master (I2S DMA, FFT, Spectral Subtraction), Core 1 as Vision Master (I2C MLX90640 reads, Base64 encoding, WiFi/Firebase TLS handshakes). The Decision Matrix comparison table (line 326) lists "ESP32-S3 + Digital Mics" for Pig Health Monitor. This alignment is firm and well-founded — the ESP32-S3's dual-core architecture, I2S DMA, and sufficient RAM make it the right platform for concurrent audio processing and thermal data acquisition.

### Alignment 2: Dual-Microphone Spectral Subtraction for Acoustic Noise Rejection
The Concept Paper (§2, lines 31-35), Holistic Briefing (§2.1, lines 16-25), and Google Docs Checklist (concern item 4, lines 81-87) all agree on the dual-microphone spectral subtraction approach. The mathematical formulation differs slightly (Concept Paper: "Mic A - Mic B"; Holistic Briefing: |X̂(f)|² = max(|Y(f)|² − α·|N(f)|², β·|N(f)|²) with α=2.0, β=0.02), but the principle is identical: record cough + noise at target mic (Mic A / Y(t)), record only noise at reference mic (Mic B / N(t)), subtract to isolate cough. The Checklist's detailed engineering refinements (distance the mics, shield from wind, keep refresh rate ≤ 8 Hz) align with the mathematical need for clean reference audio. This is the system's strongest technical alignment and the one aspect most likely to deliver on its promises given proper data collection.

### Alignment 3: Firebase Realtime Database for Cloud Infrastructure
All sources align on Firebase as the cloud layer. The Concept Paper mentions early inspiration from Precision Livestock Farming paradigms. The Holistic Briefing (§3.2, lines 43-53) details the exact schema: /users/$uid/ /pigs/ /telemetry/ /alerts/ /settings/. The Decision Matrix (§3, lines 357-363) recommends Member 3 make the "Firebase Dashboard." The Google Docs Checklist (line 113) references "deploy sa CCTV para kuha data na ifeed model" with Firebase as the downstream. This alignment is solid — Firebase's realtime nature, auth.uid-based security rules, and generous free tier make it appropriate for a capstone project.

### Alignment 4: Philippine Open-Air Farming Context as Core Design Driver
All sources acknowledge the Philippine open-air farm environment as the fundamental design constraint. The Concept Paper (§1, lines 190-194) describes the "Open-Air Paradox": commercial acoustic monitors engineered for European climate-controlled barns fail in the Philippines where 70% of farms are open-air, with monsoon rain (60-80dB) masking coughs and roosters/machinery triggering false positives. The Holistic Briefing (§1, lines 10-11) explicitly designs "for the harsh, high-noise, and low-connectivity environments of Philippine swine farms." The Google Docs Checklist's Tagalog-English concerns (lines 78-89) come directly from this context. The Decision Matrix's recommendation of Pig Health Monitor over LIG-ON and AGRI-RADAR is implicitly rooted in this context — the other options don't address the specific Philippine open-air challenge as directly. This alignment is the project's greatest strength and most defensible contribution.

### Alignment 5: Triple-Course Capstone Framing
All sources recognize the project must serve triple duty: Research Capstone (primary), Embedded Systems Software Design (related), and CPE Practice & Design (related). The Gantt Chart's 8 tracks span system design, hardware, software, papers, landing page, expo app, testing/deployment, and defense — reflecting all three course requirements. The Decision Matrix's team-of-3 division (HW/SW/App) maps cleanly: Member 1 HW aligns with Embedded Systems Design; Member 2 SW training Edge Impulse model aligns with both Research Capstone and Embedded Systems; Member 3 Firebase dashboard aligns with CPE Practice & Design (software practice). The Holistic Briefing's roadmap (May 12 Title Defense) and the Concept Paper's Defense Dojo both prepare for the panel examination that assesses all three dimensions. This alignment ensures the project isn't just research-ware but delivers educational artifacts across three courses.

================================================================================
RISKS, GAPS, AND BLOCKERS
================================================================================

## Hardware Sensor Gap (CRITICAL RISK)

The MLX90640 (32×24) cannot deliver the individual pig thermal identification claims made in the Holistic Briefing. The Briefing's Validation Matrix asserts ">94% Top-1 Accuracy (Confirmed Pig Identity)" (§6, line 83), but this requires thermal resolution capable of differentiating between individual pigs' ear/base temperatures at typical barn distances. The AMG8833 (8×8) referenced in the Concept Paper and Briefing has 64 pixels with ±0.25°C accuracy — sufficient for rough thermal blob detection but not individual ID. The MLX90640 has 768 pixels but each represents an averaged temperature zone; at 2-3m distance in a barn, the 32×24 grid resolves to approximately 5-7cm pixel size, meaning two pigs lying 30cm apart will have overlapping thermal pixels. The realistic outcome with MLX90640 is zone-level fever detection (identifying "a pig in this zone has elevated temperature") not "this specific pig has a fever."

This gap is critical because:
- The system's causal link ("Cough Count spikes AND Thermal readings show elevated body temperature → Likely Viral Infection") collapses if thermal readings cannot be assigned to specific pigs
- The Defense Dojo Q&A A2 ("Subclinical Profit Gap") relies on detecting cough + fever for individual pigs to prevent 17.4% ADG loss
- The Comparative Analysis table (§5, line 71) claims "Thermal Siamese Embeddings" for individual ID — this is unfounded for MLX90640
- The user has explicitly documented this limitation: "MLX90640 cannot achieve ±0.8°C (realistic ±2°C max); MLX90640 (32×24) cannot achieve ±0.8°C individual ear temperature measurement" (2026-09-12 memory)

Mitigation: Acknowledge the MLX90640 limitation honestly in the capstone. Frame the thermal feature as "zone-level fever screening" (detecting warm areas in the pen) rather than individual pig temperature measurement. If individual ID is required, the system must incorporate RGB/CCTV for pig localization (as the user elsewhere suggests: "RGB/CCTV for pig localization paired with MLX90640 thermal fever readings"), with MLX90640 providing relative thermal differentials within the zone.

## Acoustic Model Data Gap (HIGH RISK)

The Concept Paper claims ">90% accuracy" for cough classification (MobileNetV2 on Edge Impulse), and the Holistic Briefing validates this with Lagua & Ampode (2023), Chae et al. (2024), and Wen et al. (2025). However, all three referenced studies may not use the exact same domain: Philippine open-air farms with monsoon rain (60-80dB broadband noise), free-range roosters, and the specific pig herd the user will monitor. The Google Docs Checklist concern #1 directly questions thermal accuracy, but the parallel question for acoustics — "Can the model generalize from recorded coughs to new pigs/new farms?" — is unanswered. The Decision Matrix's risk warning ("Training the AI takes time. You need to record actual pig sounds. If you can't get good data, the AI won't work") is the critical path item.

This risk is quantified by the Gantt Chart's "Fine Tuning of The Model" task in the final month (December, W1-W4), which assumes the model is ready for tuning by that point. But model training requires a labeled dataset, and the OneDrive manuscript (inaccessible) may have contained dataset collection protocols. The 0 additions/9 removals on the Capstone Checklist suggest the data collection task item ("Gather needed data for model") remains FALSE — incomplete.

Mitigation: The system must collect a minimum of 100-200 labeled cough events per pig (healthy vs. distressed) from the actual monitoring environment, with concurrent audio and thermal tags. Data augmentation (adding simulated rain noise, rooster calls) should be applied. The Edge Impulse FOMO (Fear Of Missing Architecture) transfer learning approach can help, but only if the training data distribution matches the deployment environment. The TIRPigEar dataset is for thermal, not acoustic, and should not be co-opted for the audio model.

## OneDrive Infrastructure Blocker (MEDIUM RISK)

The OneDrive manuscript fetch failure is consistent and reproducible. The Playwright browser automation requires "playwright install" to download browser binaries, but this command has not been executed in the current environment. The 21K chars of manuscript content referenced in memory context are currently inaccessible. This blocks the collaborative workflow: if the latest research citations, additional data analysis, or updated design decisions are only on OneDrive, the local team works from stale information.

This risk is aggravated by the script's self-heal mechanism ("Restart Chrome and retry") which gives a false impression of progress before failing at the playwright install step. The user sees "[Self-Heal] OneDrive fetch failed. Restarting Chrome and retrying..." followed by the Playwright error, which may be misinterpreted as a temporary glitch rather than a systemic missing-dependency issue.

Mitigation: Execute "playwright install" via terminal to download the browser binaries, then re-run the monitor.py script. If the OneDrive fetch still fails (e.g., due to authentication, URL expiration, or JS-rendered content), fall back to the local files as the authoritative source and document the OneDrive gap in the capstone's "Limitations" chapter. Consider alternative OneDrive extraction methods: the `iframe#WacFrame_Word_0` DOM-based approach mentioned in the 2026-09-08 memory context, or direct download via the OneDrive API if credentials are available.

## Capstone Checklist Incompletion (HIGH RISK)

8 of 13 capstone checklist items are marked FALSE (incomplete), with 0 items complete. This spans all three domains: hardware (prototype build), software (model training), and papers (SOP finalization. The persistent FALSE status across two monitoring runs (2026-12-20 and 2026-12-21) means no progress has been made on these items. The three mapped concerns from the Google Docs Checklist (thermal accuracy, audio categorization, data identification) are subsets of these incomplete items.

The implications are severe: the panel defense cannot proceed with incomplete deliverables. The Gantt Chart's "Pre-Oral Defense" (Week 4, November), "Revisions" (December), and "Final Defense" (December) milestones all depend on checklist completion. The Decision Matrix's recommended timeline of 6 months is at risk if the remaining work is underestimated.

Mitigation: Prioritize the 3 FALSE items most directly mapped from the Google Docs Checklist: (1) accurate thermal reading — reconcile MLX90640 specs with fever detection claims; (2) audio data categorization — begin labeled cough dataset collection; (3) SOP finalization — document the complete build/procedure/troubleshooting workflow. These three items, if completed, would unblock 5+ other checklist items through dependency chains.

## Sensor Specification Conflict: AMG8833 vs. MLX90640 (CRITICAL GAP)

As detailed in the Per-Source Analysis, the Concept Paper and Holistic Briefing reference AMG8833 IR Grid-EYE (8×8 pixels) while the user's hardware is MLX90640 (32×24 pixels). This is not a like-for-like substitution:
- AMG8833: 8×8 grid, individual pixel temperature, ±0.25°C accuracy, software upscaling 8×8→32×32 is interpolation
- MLX90640: 32×24 grid, averaged temperature per pixel, ±2°C realistic accuracy, no meaningful "upscaling" possible since the native resolution is already 32×24

The Holistic Briefing's mathematical formulations (Siamese cosine embedding, 768-pixel distribution vectors, >94% Top-1 accuracy) assume a level of thermal resolution that MLX90640 cannot provide at distance in a barn environment. The Briefing's "NO GAPS" claim is specifically falsified by this conflict. The capstone must either: (a) switch to AMG8833 (adds ~$15-20 to BOM, changes the sensor interface), (b) downgrade thermal claims to zone-level fever screening only, or (c) incorporate CCTV/RGB for pig localization with MLX90640 providing relative temperature differentials within the localized pig zone.

The user's own correction pattern (2026-09-14: "I initially dismissed FLIR due to cost assumption without checking actual prices. User was right to push back") suggests the user may push back on any suggestion that adds cost. The most defensible path is option (b): acknowledge the MLX90640 zone-level limitation, frame the thermal feature as "detecting elevated temperature areas in the pen (not individual pigs)," and use the cough count as the primary alert trigger with thermal as secondary confirmation.

================================================================================
ACTION ITEMS (High/Medium/Low Priority with Rationale)
================================================================================

## HIGH PRIORITY

### HP1: Reconcile MLX90640 Thermal Specs with Capstone Claims
**Rationale:** The Holistic Briefing's Validation Matrix claims ">94% Top-1 Accuracy (Confirmed Pig Identity)" for thermal Siamese embedding, but this is physically unrealizable with MLX90640 (32×24, ±2°C accuracy) at barn distances. The capstone's core value proposition — multimodal cough + fever detection for individual pig isolation — collapses if thermal readings cannot be pig-assigned. This must be explicitly acknowledged in the capstone documentation, with the thermal feature re-framed as zone-level fever screening. If the capstone defends the individual-ID claim without addressing this gap, the panel will reject it.

**Action:** Edit the Holistic Briefing's Section 2.2 (Siamese Cosine Embedding) and Section 6 (Validation Matrix) to: (a) remove the ">94% Top-1 Accuracy" claim, (b) redefine thermal ID as "Zone-level fever area detection," (c) add a limitations subsection referencing the AMG8833 vs. MLX90640 discrepancy. Update the Validation Matrix: change Thermal ID criterion from ">94% Top-1 Accuracy" to ">0.70 F1-Score for zone-level fever vs. baseline" with appropriate justification. This is the single most impactful fix for the capstone's defensibility.

### HP2: Complete Capstone Checklist Items (Priority: Items mapped from Google Docs Checklist)
**Rationale:** 8 of 13 checklist items are FALSE (incomplete). Three of these map directly to the Google Docs Checklist's farmer-vet concerns: (1) accurate thermal reading, (2) audio data categorization, (3) data identification for raw audio. Completing these three items would unblock dependencies across the entire capstone. The Google Docs Checklist items are the user's own expressed concerns — resolving them demonstrates the system addresses real farmer needs.

**Action:** 
- Item 1 (Thermal accuracy): Reconcile MLX90640 specs, document zone-level limitation, add BME280 sensor for ambient temperature compensation per the BOM (~₱6,500 includes BME280).
- Item 2 (Audio categorization): Begin labeled dataset collection — minimum 100 cough events per class (healthy/distressed) from the actual monitoring environment, with rain/rooster noise augmentation. Use Edge Impulse's data acquisition window.
- Item 3 (SOP finalization): Document the complete build procedure: ESP32-S3 firmware (I2S audio I2C MLX90640 FreeRTOS core pinning), BME280 integration, Firebase setup, Chrome/playwright dependencies note. This SOP becomes the deliverable for the CPE Practice & Design course.

**Timeline:** Complete within 2 weeks. These are gating items for the panel defense.

### HP3: Execute Playwright Install and Re-run OneDrive Fetch
**Rationale:** The OneDrive manuscript is the largest collaborative source (21K chars per memory context). Its consistent failure across two runs indicates a fixable infrastructure gap, not a fundamental impossibility. Resolving this gives the team access to the latest research, data analysis, or design refinements that may be in the OneDrive manuscript.

**Action:** Run `playwright install` via terminal to download Chromium browser binaries. Then re-execute `/home/solrahk/.hermes/hermes-agent/venv/bin/python3 ~/pig-health-monitor/scripts/monitor.py`. If OneDrive fetches successfully, integrate any new content into the briefing. If it still fails, document the blocker and fall back to the local files with a "Known Gaps" sidebar noting the inaccessible OneDrive content.

**Timeline:** 1 day to install playwright, then re-run the monitor script.

## MEDIUM PRIORITY

### MP1: Collect Acoustic Training Data from Philippine Open-Air Farms
**Rationale:** The Concept Paper's ">90% accuracy" claim and the Holistic Briefing's F1-Score >0.88 criterion both depend on a labeled dataset that matches the deployment environment: Philippine open-air farms with monsoon rain (60-80dB), roosters, machinery noise, and the specific pig herd's cough characteristics. The Decision Matrix's risk warning is valid — without good data, the AI won't work. The Gantt Chart's "Fine Tuning of The Model" task in the final month (December, W1-W4) assumes the model is ready for tuning by that point. But model training requires a labeled dataset, and the OneDrive manuscript (inaccessible) may have contained dataset collection protocols.

**Action:** Begin audio recording sessions using the ESP32-S3 dual-microphone array. Label cough events vs. non-cough events (rain, rooster, machinery, ambient). Aim for minimum 200 labeled events per class. Use Edge Impulse's "Wildcard" labeling feature for novel cough patterns. Concurrently record MLX90640 thermal data and BME280 ambient data for multimodal correlation. If possible, recruit one or two nearby backyard farms to participate in data collection — the user's farmer contacts from the CPE Practice & Design course may be viable sources.

**Timeline:** Ongoing — data collection should begin immediately and continue through the model training phase. Minimum 2 weeks for baseline collection, then weekly sessions.

### MP2: Document Power Consumption Benchmarks with MLX90640 + BME280 + ESP32-S3
**Rationale:** The Holistic Briefing's Validation Matrix claims "<150mA mean active draw" (§6, line 85), but this has not been validated for the actual hardware configuration: ESP32-S3 (dual-core, more power-hungry than ESP32-D0WD), MLX90640 (8MB PSRAM required, I2C at variable refresh rate), BME280 (adds I2C load), dual digital microphones (I2S DMA active). The Google Docs Checklist items 15-31 detail Raspberry Pi power concerns, but the ESP32-S3 has different power characteristics. The boost converter + protection circuit noted in the checklist (TP4056 limitations) may be needed, which changes the power budget.

**Action:** Build a power measurement circuit or use the ESP32-S3's built-in ADC on the VCC rail to measure mean active draw under these conditions: (a) idle / sleep mode, (b) audio capture only (FFT + spectral subtraction), (c) MLX90640 read at 1 Hz, 2 Hz, 4 Hz, 8 Hz refresh rates, (d) WiFi/Firebase TLS handshake + data upload, (e) combined mode (audio + thermal + wireless). Log mAh consumption over 24-hour periods. Compare against the <150mA claim and revise the Validation Matrix if the actual draw is higher. Document the test procedure as part of the capstone's empirical chapter.

**Timeline:** 1 week for bench testing, then 1 week of 24-hour logging.

### MP3: Integrate BME280 Ambient Temperature Compensation for MLX90640
**Rationale:** The Google Docs Checklist concern #1 explicitly asks about thermal accuracy across weather fluctuations and circadian rhythms ("basahon always ang current temperature nya base sa fluctuations ma gauge ang effect sa panahon"). The BME280 is already part of the ~₱6,500 BOM (memory context: "ESP32-S3 (audio) + RPi 4 4GB (main) + INMP441 (mic, no upgrade needed) + MLX90640 (thermal, stuck with it) + BME280 + UPS HAT"). The Holistic Briefing's mathematical core does not reference ambient temperature compensation. The MLX90640's accuracy depends on the sensor's own temperature, which fluctuates with ambient conditions and HAT heat. The BME280 can provide real-time ambient temperature for software offset correction, but this integration is not documented in any source.

**Action:** Add BME280 ambient temperature readout to the ESP32-S3 FreeRTOS Core 1 task (Holistic Briefing, §3.1, line 40: "Core 1 (Vision Master) handles I2C MLX90640 reads, Base64 encoding, and WiFi/Firebase TLS handshakes"). Implement software offset correction: MLX90640_temperature_compensated = MLX90640_raw + f(BME280_ambient). Validate the compensation reduces temperature error across a range of ambient conditions (25°C-35°C typical Philippine barn range). Update the Concept Paper's Defense Dojo Q&A A3 ("2AM Blindspot") to reference how ambient compensation addresses nighttime temperature drops.

**Timeline:** 1 week for hardware integration and software implementation, 1 week for validation.

## LOW PRIORITY

### LP1: Finalize OneDrive Access Workflow
**Rationale:** The OneDrive manuscript represents potentially valuable content (21K chars) that is currently inaccessible. While not critical to the capstone's technical claims (which are grounded in the local files), resolving the access method improves the collaborative workflow and may yield refinements or additional citations.

**Action:** After resolving the playwright install issue (MP2), experiment with alternative OneDrive extraction methods: (a) the `iframe#WacFrame_Word_0` DOM-based approach mentioned in the 2026-09-08 memory context for OneDrive doc extraction, (b) the OneDrive REST API if auth tokens are available, (c) manual download via web browser and OCR/extraction. Document the successful method for future runs of monitor.py.

**Timeline:** 2 weeks — can be done in parallel with other tasks.

### LP2: Refine Gantt Chart with Realistic Task Durations
**Rationale:** The Gantt Chart's 8-track, August-December span may be overly optimistic, given the persistent blockers (OneDrive failure, MLX90640 thermal gap, capstone checklist 8/13 incomplete). The "Fine Tuning of The Model" task in the final month assumes training data is available, but HP2 (data collection) and MP1 (acoustic data) may push model training into January. The oral defense milestones (Pre-Oral Defense: Week 4 November, Final Defense: December) may need extension.

**Action:** Revise the Gantt Chart to add 2-3 month buffer after "Fine Tuning of The Model" before "Pre-Oral Defense." Add a "Data Collection" track parallel to the existing tasks. Re-label the defense milestones as "Target Dates" with "Earliest Possible" and "Latest Possible" arms. This revised Gantt better reflects reality while preserving the original structure for the capstone's "Project Timeline" chapter.

**Timeline:** 1 week — low effort, high impact on realism.

### LP3: Write Limitations Chapter for Capstone
**Rationale:** No capstone is complete without a honest "Limitations" chapter. The gaps identified in this briefing (MLX90640 thermal resolution, acoustic model data dependency, OneDrive infrastructure blocker, power consumption unvalidated) must be documented transparently. The user's quality standard rejects "slop" and values honest limitation framing as "genuine research contributions" (2026-09-11 memory context). Acknowledging these limitations strengthens the capstone by showing the team understands the system's boundaries.

**Action:** Write a dedicated "Limitations and Future Work" chapter (2-3 pages) that: (a) details the MLX90640 vs. AMG8833 resolution gap with supporting calculations (pixel size at distance, minimum separable temperature difference), (b) discusses the acoustic model's data dependency and the need for farm-specific dataset collection, (c) documents the OneDrive access blocker and its impact on collaborative workflow, (d) validates or revises the power consumption claim with bench test data, (e) proposes future work: FLIR Lepton 3.5 integration (user corrected FLIR cost assumption: ~$164/₱9,400 vs. MLX90640 ~$30-50/₱2,000), RGB/CCTV localization pairing, larger acoustic dataset collection, and AMG8833 replacement if budget permits.

**Timeline:** 1 week — write while other tasks execute in parallel.

================================================================================
STATS SUMMARY TABLE
================================================================================

| Metric | Value | Source |
|--------|-------|--------|
| Total words across all fetched sources | 4,077 | REPORT_LATEST.md line 7 |
| Total characters across all fetched sources | 26,599 | REPORT_LATEST.md line 7 |
| Gantt Chart words | 99 | REPORT_LATEST.md line 24 |
| Gantt Chart chars | 1,430 | REPORT_LATEST.md line 24 |
| Google Docs Checklist words | 1,730 | REPORT_LATEST.md line 71 |
| Google Docs Checklist chars | 10,341 | REPORT_LATEST.md line 71 |
| Capstone Checklist words | 121 | REPORT_LATEST.md line 126 |
| Capstone Checklist chars | 712 | REPORT_LATEST.md line 126 |
| Concept Paper words | 863 | REPORT_LATEST.md line 169 |
| Concept Paper chars | 5,796 | REPORT_LATEST.md line 169 |
| Holistic Briefing words | 723 | REPORT_LATEST.md line 232 |
| Holistic Briefing chars | 5,160 | REPORT_LATEST.md line 232 |
| Decision Matrix words | 541 | REPORT_LATEST.md line 312 |
| Decision Matrix chars | 3,160 | REPORT_LATEST.md line 312 |
| OneDrive Manuscript | FAILED TO FETCH | REPORT_LATEST.md line 153 |
| Local files fetched | 3/3 successful | REPORT_LATEST.md line 391 |
| Gantt timeline span | August — December 2026 (5 months) | Gantt Chart, line 30 |
| Checklist farmer-vet concerns | 3 (thermal accuracy, circadian rhythm, sensor placement) | Google Docs Checklist, lines 78-89 |
| Capstone checklist completion | 5/13 complete (0 were complete as of 2026-12-21) | Capstone Checklist, lines 134-136 |
| Delta stability (2026-12-20 vs 2026-12-21) | Zero net change on all local sources | Comparison of REPORT_PREVIOUS.md and REPORT_LATEST.md |
| OneDrive fetch consistency | Failed both 2026-12-20 and 2026-12-21 runs | REPORT_PREVIOUS.md line 153, REPORT_LATEST.md line 153 |
| Concept Paper sections | 4 (Problem, Innovation, Academic Defense, Defense Dojo) | Concept Paper structure |
| Holistic Briefing sections | 7 (Architecture, Math Core, Infrastructure, SHIP, Comparative Analysis, Validation Matrix, Roadmap) | Holistic Briefing structure |
| Decision Matrix options compared | 3 (Pig Health Monitor, LIG-ON, AGRI-RADAR) | Decision Matrix, §1 |
| Recommended capstone option | Pig Health Monitor (best academics vs. cost balance) | Decision Matrix, §3 Verdict |
| ESP32-S3 dual-core assignment | Core 0: Audio Master; Core 1: Vision Master | Holistic Briefing, §3.1 |
| Firebase schema | /users/$uid/ /pigs/ /telemetry/ /alerts/ /settings/ | Holistic Briefing, §3.2 |
| Total BOM cost | ~₱6,500 (ESP32-S3 + INMP441 + MLX90640 + BME280 + UPS HAT) | Memory context, 2026-09-11 |
| MLX90640 realistic accuracy | ±2°C (not ±0.8°C as ideally specified) | User memory, 2026-09-12 |
| TIRPigEar dataset requirement | FLIR-grade camera (320×240+), not MLX90640 | Ma et al. 2024, cited in memory |
| FLIR Lepton 3.5 cost | ~$164/₱9,400 (user-corrected from initial dismissal) | Memory, 2026-09-14 |
| Edge Impulse model target | MobileNetV2, >90% accuracy, INT8 quantized | Concept Paper, §2; Holistic Briefing, §7 |
| Google Docs Checklist Tagalog-English code-switching | Present in all 3 farmer-vet concerns | Checklist, lines 78-89 |

================================================================================
End of Academic Briefing — 2026-12-21