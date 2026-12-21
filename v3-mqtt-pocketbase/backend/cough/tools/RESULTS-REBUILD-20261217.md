========================================================================
PIGPULSE COUGH CLASSIFIER - HEAD REBUILD REPORT
Generated: 2026-12-17
========================================================================

SELECTED CANDIDATE
------------------------------------------------------------------------
Candidate: plain
Threshold: 0.500

aSWINE HOLDOUT METRICS
------------------------------------------------------------------------
  Accuracy:  0.8981
  Precision: 0.3793
  Recall:    0.2167
  F1:        0.2759
  ROC-AUC:   0.7496
  PR-AUC:    0.2502
  FPR:       0.0349
  TP/FP/FN/TN: 44/72/159/1993
  Brier Score: 0.0853
  ECE:       0.0609

MAP-DA CROSS-SPECIES METRICS
------------------------------------------------------------------------
  Accuracy:  0.9146
  Precision: 0.0000
  Recall:    0.0000
  F1:        0.0000
  Brier Score: 0.0852
  ECE:       0.0266
  MAP-DA positives firing at threshold: 2

THRESHOLD SELECTION
------------------------------------------------------------------------
  Best F1 at FPR <= 0.01: 0.3793
  Threshold at FPR <= 0.01: 0.5000
  TP/FP/FN/TN at FPR <= 0.01: 0/0/0/0
  Best F1 ignoring FPR cap: 0.3793

ALL CANDIDATES COMPARISON
------------------------------------------------------------------------
Candidate                       F1   ROC-AUC   PR-AUC      FPR Best@FPR≤0.01
------------------------------------------------------------------------
plain                       0.2759    0.7496   0.2502   0.0349       0.3793
class-weighted              0.3220    0.7377   0.2363   0.1414       0.2455
temperature-scaled          0.2759    0.7496   0.2502   0.0349       0.3793
platt-scaled                0.3068       nan   0.2502   0.0513       0.3457
class-weighted+platt        0.2941       nan   0.2363   0.0562       0.3216

PROVENANCE
------------------------------------------------------------------------
  Dataset/benchmark metrics MEASURED-on-public-data
  Pig-barn field accuracy NOT MEASURED
  No data leakage between splits (asserted)
  Feature standardisation fitted on train only
  Calibration fitted on calibration split, evaluated on test