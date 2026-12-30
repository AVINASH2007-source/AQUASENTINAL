"""Evaluation metrics for multi-class flood risk classification and calibration."""

from __future__ import annotations

import math
from typing import Any

from ml.features.schema import CLASS_TO_INDEX, RISK_CLASSES


def evaluate_predictions(
    y_true: list[int],
    y_probs: list[list[float]],
    *,
    n_bins: int = 8,
) -> dict[str, Any]:
    """Compute comprehensive classification, safety, and calibration metrics."""
    n = len(y_true)
    k = len(RISK_CLASSES)
    if n == 0 or len(y_probs) != n:
        raise ValueError("Mismatched or empty evaluation inputs")

    y_pred = [max(range(k), key=lambda c: probs[c]) for probs in y_probs]
    cm = [[0 for _ in range(k)] for _ in range(k)]
    for yt, yp in zip(y_true, y_pred):
        cm[yt][yp] += 1

    accuracy = sum(1 for yt, yp in zip(y_true, y_pred) if yt == yp) / n
    ordinal_mae = sum(abs(yt - yp) for yt, yp in zip(y_true, y_pred)) / n

    per_class: dict[str, dict[str, Any]] = {}
    f1_values: list[float] = []
    weighted_f1_sum = 0.0
    for idx, name in enumerate(RISK_CLASSES):
        tp = cm[idx][idx]
        fp = sum(cm[r][idx] for r in range(k) if r != idx)
        fn = sum(cm[idx][c] for c in range(k) if c != idx)
        support = sum(cm[idx])
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        per_class[name] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "support": support,
        }
        f1_values.append(f1)
        weighted_f1_sum += f1 * support

    macro_f1 = sum(f1_values) / k
    weighted_f1 = weighted_f1_sum / n
    critical_recall = per_class["Critical"]["recall"]
    high_or_crit_idx = {CLASS_TO_INDEX["High"], CLASS_TO_INDEX["Critical"]}
    hc_tp = sum(1 for yt, yp in zip(y_true, y_pred) if yt in high_or_crit_idx and yp in high_or_crit_idx)
    hc_total = sum(1 for yt in y_true if yt in high_or_crit_idx)
    high_or_critical_recall = hc_tp / hc_total if hc_total > 0 else 0.0

    # Multi-class Brier score and Log-Loss.
    eps = 1e-12
    brier_sum = 0.0
    logloss_sum = 0.0
    for yt, probs in zip(y_true, y_probs):
        p_true = max(eps, min(1.0, probs[yt]))
        logloss_sum += -math.log(p_true)
        for c in range(k):
            target = 1.0 if c == yt else 0.0
            brier_sum += (probs[c] - target) ** 2
    brier_score = brier_sum / n
    log_loss = logloss_sum / n

    # Expected Calibration Error (ECE) on top-class confidence.
    bins: list[dict[str, Any]] = []
    ece = 0.0
    for b in range(n_bins):
        lo = b / n_bins
        hi = (b + 1) / n_bins
        members = [
            (max(probs), 1.0 if yp == yt else 0.0)
            for yt, yp, probs in zip(y_true, y_pred, y_probs)
            if (lo <= max(probs) < hi) or (b == n_bins - 1 and max(probs) == 1.0)
        ]
        if members:
            avg_conf = sum(m[0] for m in members) / len(members)
            avg_acc = sum(m[1] for m in members) / len(members)
            ece += (len(members) / n) * abs(avg_conf - avg_acc)
            bins.append(
                {
                    "bin_low": round(lo, 2),
                    "bin_high": round(hi, 2),
                    "count": len(members),
                    "avg_confidence": round(avg_conf, 4),
                    "accuracy": round(avg_acc, 4),
                }
            )
        else:
            bins.append(
                {
                    "bin_low": round(lo, 2),
                    "bin_high": round(hi, 2),
                    "count": 0,
                    "avg_confidence": 0.0,
                    "accuracy": 0.0,
                }
            )

    return {
        "n_samples": n,
        "accuracy": round(accuracy, 4),
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "critical_recall": round(critical_recall, 4),
        "high_or_critical_recall": round(high_or_critical_recall, 4),
        "ordinal_mae": round(ordinal_mae, 4),
        "brier_score": round(brier_score, 4),
        "log_loss": round(log_loss, 4),
        "ece": round(ece, 4),
        "per_class": per_class,
        "confusion_matrix": cm,
        "class_labels": list(RISK_CLASSES),
        "calibration_bins": bins,
    }
