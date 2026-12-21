"""Alert rate utilities for PigPulse cough classifier.

Provides:
- false_detections_per_hour(): Compute false detections per hour given
  prediction results and time window.
- alert_metric(): Precision-style alert metric combining precision and
  false-detection rate for threshold tuning.
"""



import numpy as np


def false_detections_per_hour(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    timestamps: np.ndarray | None = None,
    duration_hours: float | None = None,
) -> float:
    """Compute the number of false detections per hour.

    A "false detection" is a predicted cough event when there was no actual
    cough (FP / (FP + TN) = FPR context). This metric reports how many such
    events occur per hour of audio.

    Parameters
    ----------
    y_true : np.ndarray
        Binary ground truth labels (1 = cough, 0 = non-cough).
    y_pred : np.ndarray
        Binary predictions (1 = cough predicted, 0 = no cough).
    timestamps : np.ndarray, optional
        Timestamp for each label/prediction in hours. If None, duration_hours
        must be provided.
    duration_hours : float, optional
        Total duration of audio in hours. Required if timestamps is None.

    Returns
    -------
    float
        False detections per hour. If duration is 0, returns 0.0.

    Raises
    ------
    ValueError
        If neither timestamps nor duration_hours is provided, or if they
        don't match the array length.
    """
    if len(y_true) != len(y_pred):
        raise ValueError(
            f"y_true and y_pred must have the same length: "
            f"{len(y_true)} vs {len(y_pred)}"
        )

    # Compute false positives: predicted 1 but true 0
    false_positives = int(((y_pred == 1) & (y_true == 0)).sum())

    if duration_hours is None and timestamps is not None:
        # Compute duration from timestamps
        if len(timestamps) < 2:
            raise ValueError("Need at least 2 timestamps to compute duration")
        duration_hours = float(timestamps[-1] - timestamps[0])

    if duration_hours is None:
        raise ValueError(
            "Either timestamps or duration_hours must be provided"
        )

    if duration_hours <= 0:
        return 0.0

    return float(false_positives) / duration_hours


def alert_metric(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    precision: float | None = None,
    recall: float | None = None,
) -> dict:
    """Compute a precision-style alert metric for cough detection.

    The alert metric combines precision (positive predictive value) with
    a penalty for low recall, reflecting the trade-off between alerting
    on real coughs vs. generating false alarms.

    Formula:  alert = precision * (recall / (recall + epsilon))

    where epsilon = 1e-7 prevents division by zero.

    Parameters
    ----------
    y_true : np.ndarray
        Binary ground truth labels.
    y_pred : np.ndarray
        Binary predictions.
    precision : float, optional
        Pre-computed precision. If None, computed from y_true/y_pred.
    recall : float, optional
        Pre-computed recall. If None, computed from y_true/y_pred.

    Returns
    -------
    dict
        {
            "precision": float,
            "recall": float,
            "alert": float,  # precision * recall / (recall + eps)
        }
    """
    eps = 1e-7

    if precision is None or recall is None:
        # Compute precision and recall
        tp = int(((y_pred == 1) & (y_true == 1)).sum())
        fp = int(((y_pred == 1) & (y_true == 0)).sum())
        fn = int(((y_pred == 0) & (y_true == 1)).sum())

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0

    alert = precision * (recall / (recall + eps))

    return {
        "precision": float(precision),
        "recall": float(recall),
        "alert": float(alert),
    }


# ─── Unit tests ────────────────────────────────────────────────────────────

def _test_false_detections_per_hour():
    """Quick self-test for false_detections_per_hour."""
    y_true = np.array([1, 0, 0, 1, 0, 0, 0, 0])  # 2 coughs, 6 non-cough
    y_pred = np.array([1, 0, 1, 0, 0, 0, 0, 0])  # 1 TP, 1 FP, 1 FN, 5 TN

    # 6 seconds of audio with 1 false positive → 1/6 ≈ 0.167 FP/h
    rate = false_detections_per_hour(y_true, y_pred, duration_hours=6.0)
    assert abs(rate - 1.0 / 6.0) < 1e-10, f"Expected 1/6 FP/h ≈ {1.0/6.0}, got {rate}"

    # Test with timestamps spanning 6 seconds with 1 FP → 1/6 FP/h
    timestamps = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0])
    rate2 = false_detections_per_hour(y_true, y_pred, timestamps=timestamps)
    assert abs(rate2 - 1.0 / 7.0) < 1e-10, f"Expected 1/7 FP/h ≈ {1.0/7.0}, got {rate2}"

    # Test zero duration
    rate3 = false_detections_per_hour(y_true, y_pred, duration_hours=0.0)
    assert rate3 == 0.0, f"Expected 0.0 FP/h, got {rate3}"

    # Test with no false positives
    y_pred_all_correct = np.array([1, 0, 0, 1, 0, 0, 0, 0])
    rate4 = false_detections_per_hour(y_true, y_pred_all_correct, duration_hours=4.0)
    assert rate4 == 0.0, f"Expected 0.0 FP/h, got {rate4}"

    print("  - false_detections_per_hour: all sub-tests passed")


def _test_alert_metric():
    """Quick self-test for alert_metric."""
    # Perfect predictions
    y_true = np.array([1, 0, 0, 1, 0, 0])
    y_pred = np.array([1, 0, 0, 1, 0, 0])
    m = alert_metric(y_true, y_pred)
    assert m["precision"] == 1.0, f"Expected precision 1.0, got {m['precision']}"
    assert m["recall"] == 1.0, f"Expected recall 1.0, got {m['recall']}"
    assert abs(m["alert"] - 1.0) < 1e-6, f"Expected alert ~1.0, got {m['alert']}"

    # All negative predictions (no TP, no FP → precision = 0, recall = 0)
    y_pred_all_negative = np.array([0, 0, 0, 0, 0, 0])
    m = alert_metric(y_true, y_pred_all_negative)
    assert abs(m["precision"] - 0.0) < 1e-6, f"Expected precision ~0.0, got {m['precision']}"
    assert abs(m["recall"] - 0.0) < 1e-6, f"Expected recall ~0.0, got {m['recall']}"
    assert abs(m["alert"] - 0.0) < 1e-6, f"Expected alert ~0.0, got {m['alert']}"

    # All predictions positive with some TP and FP
    # y_true = [1, 0, 0, 1, 0, 0]: 2 positives at positions 0, 3
    # y_pred = [1, 1, 1, 1, 1, 1]: 6 predictions, TP at 0 and 3, FP at 1, 2, 4, 5
    # precision = 2/6, recall = 2/2 = 1.0
    y_pred_all_pos = np.array([1, 1, 1, 1, 1, 1])
    m = alert_metric(y_true, y_pred_all_pos)
    # precision = 2/6 ≈ 0.333, recall = 1.0
    assert abs(m["precision"] - 2.0 / 6.0) < 1e-6, f"Expected precision ~0.333, got {m['precision']}"
    assert abs(m["recall"] - 1.0) < 1e-6, f"Expected recall ~1.0, got {m['recall']}"
    # alert = 0.333 * (1.0 / (1.0 + 1e-7)) ≈ 0.333
    assert abs(m["alert"] - 2.0 / 6.0) < 1e-6, f"Expected alert ~0.333, got {m['alert']}"

    # Zero TP case: all FN
    y_pred_all_fn = np.array([0, 0, 0, 0, 0, 0])
    m = alert_metric(y_true, y_pred_all_fn)
    assert abs(m["recall"] - 0.0) < 1e-6, f"Expected recall ~0.0, got {m['recall']}"
    # precision = 0/(0+0) → 0.0 by our definition
    assert abs(m["precision"] - 0.0) < 1e-6, f"Expected precision ~0.0, got {m['precision']}"
    assert abs(m["alert"] - 0.0) < 1e-6, f"Expected alert ~0.0, got {m['alert']}"

    print("  - alert_metric: all sub-tests passed")


if __name__ == "__main__":
    print("Running alert_rate.py self-tests...")
    _test_false_detections_per_hour()
    _test_alert_metric()
    print("\nAll self-tests passed!")
