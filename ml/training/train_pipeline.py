"""End-to-end offline training, validation, calibration, and artifact generation.

Usage:
    python -m ml.training.train_pipeline
    python -m ml.training.train_pipeline --csv path/to/historical.csv
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ml.evaluation.metrics import evaluate_predictions
from ml.features.cleaning import clean_feature_matrix
from ml.features.data_collection import generate_synthetic_benchmark, load_csv_dataset
from ml.features.schema import CLASS_TO_INDEX, FEATURE_LABELS, FEATURE_NAMES, RISK_CLASSES
from ml.training.models import BaselineRiskModel, RandomForestClassifier, SoftmaxClassifier

ML_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = ML_ROOT / "training" / "artifacts"
EVAL_DIR = ML_ROOT / "evaluation"
MANIFEST_DIR = ML_ROOT / "manifests"
MODEL_CARD_DIR = ML_ROOT / "model_cards"

DOCUMENTED_LIMITATIONS: list[str] = [
    "Prototype model trained on an explicitly labelled synthetic coastal monsoon benchmark unless replaced with verified historical flood-gauge records.",
    "Risk classes (Low, Moderate, High, Critical) and score thresholds (0.25 / 0.50 / 0.75) are prototype decision bands, NOT official NDMA/IMD flood warning standards.",
    "Does not perform 2D hydrodynamic/hydraulic flood routing or street-level inundation depth simulation.",
    "Does not include live stormwater drainage blockage, reservoir sluice releases, tidal surge, or pumping-station status.",
    "Missing rainfall, water-level, or DEM elevation inputs degrade confidence and fall back to neutral defaults.",
    "Never use model outputs to automatically trigger public evacuation orders or dispatch rescue teams without authorized human officer review.",
]


def _temporal_split(
    rows: list[dict[str, Any]],
    *,
    train_frac: float = 0.65,
    val_frac: float = 0.15,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Chronological split to prevent temporal leakage across consecutive observations."""
    ordered = sorted(rows, key=lambda r: str(r.get("timestamp", "")))
    n = len(ordered)
    i_train = int(n * train_frac)
    i_val = int(n * (train_frac + val_frac))
    return ordered[:i_train], ordered[i_train:i_val], ordered[i_val:]


def _dataset_hash(rows: list[dict[str, Any]]) -> str:
    payload = json.dumps(rows[:200], sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(f"{len(rows)}:".encode("utf-8") + payload).hexdigest()[:16]


def _write_model_card(
    *,
    version: str,
    best_name: str,
    dataset_meta: dict[str, Any],
    cleaning: dict[str, Any],
    split_sizes: dict[str, int],
    comparison: list[dict[str, Any]],
    best_metrics: dict[str, Any],
    importances: dict[str, float],
    trained_at: str,
) -> str:
    top_feats = sorted(importances.items(), key=lambda kv: kv[1], reverse=True)[:8]
    comp_rows = "\n".join(
        f"| {m['name']} | {m['macro_f1']:.4f} | {m['weighted_f1']:.4f} | {m['critical_recall']:.4f} | {m['brier_score']:.4f} | {m['ece']:.4f} | {m['ordinal_mae']:.4f} |"
        for m in comparison
    )
    feat_rows = "\n".join(
        f"| `{name}` | {FEATURE_LABELS.get(name, name)} | {score:.4f} |"
        for name, score in top_feats
    )
    lim_bullets = "\n".join(f"- {item}" for item in DOCUMENTED_LIMITATIONS)
    synth_note = (
        "> [!WARNING]\n> **Synthetic Benchmark Model — NOT Validated for Live Operations.** "
        "This artifact was trained on simulated coastal monsoon data (`synthetic_benchmark`). "
        "It must NOT be represented as a verified real-world flood forecast.\n"
        if dataset_meta.get("is_synthetic")
        else "> [!IMPORTANT]\n> Verify external dataset provenance, temporal coverage, and local calibration before operational use.\n"
    )
    return f"""# VELLAMAI Flood Risk Model Card — `{version}`

{synth_note}

## Summary
- **Selected model**: `{best_name}`
- **Trained at (UTC)**: `{trained_at}`
- **Risk classes**: `Low`, `Moderate`, `High`, `Critical`
- **Data provenance**: `{dataset_meta.get('source')}` (`is_synthetic={dataset_meta.get('is_synthetic')}`)
- **Validation status**: `unvalidated_prototype` (requires independent historical field validation)

## Data Pipeline
- **Input rows**: {cleaning['input_rows']}
- **Retained rows**: {cleaning['retained_rows']}
- **Missing values imputed (median)**: {cleaning['missing_values_imputed']}
- **Split (chronological)**: Train {split_sizes['train']} / Validation {split_sizes['val']} / Test {split_sizes['test']}

## Model Comparison (Held-Out Test Split)
| Model | Macro-F1 | Weighted-F1 | Critical Recall | Brier Score | ECE | Ordinal MAE |
|---|---:|---:|---:|---:|---:|---:|
{comp_rows}

## Per-Class Test Metrics (`{best_name}`)
| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
""" + "\n".join(
        f"| {cls} | {m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} | {m['support']} |"
        for cls, m in best_metrics["per_class"].items()
    ) + f"""

## Top Feature Importances
| Feature | Description | Importance |
|---|---|---:|
{feat_rows}

## Documented Limitations & Safety Constraints
{lim_bullets}
"""


def run_training(
    *,
    csv_path: str | None = None,
    n_samples: int = 2400,
    seed: int = 42,
    n_trees: int = 35,
) -> dict[str, Any]:
    random.seed(seed)
    trained_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    version = f"vellamai-risk-v1-{trained_at[:10]}"

    if csv_path:
        raw_rows, dataset_meta = load_csv_dataset(csv_path)
    else:
        raw_rows, dataset_meta = generate_synthetic_benchmark(n_samples=n_samples, seed=seed)

    cleaned_rows, cleaning_report = clean_feature_matrix(raw_rows, FEATURE_NAMES)
    labeled_rows = [r for r in cleaned_rows if r.get("label") in CLASS_TO_INDEX]
    if len(labeled_rows) < 60:
        raise ValueError("Need at least 60 labeled rows to train and validate.")

    train_rows, val_rows, test_rows = _temporal_split(labeled_rows)

    def split_xy(subset: list[dict[str, Any]]) -> tuple[list[list[float]], list[int]]:
        X = [[float(r[name]) for name in FEATURE_NAMES] for r in subset]
        y = [CLASS_TO_INDEX[str(r["label"])] for r in subset]
        return X, y

    X_train, y_train = split_xy(train_rows)
    X_val, y_val = split_xy(val_rows)
    X_test, y_test = split_xy(test_rows)

    # 1. Transparent weighted baseline.
    baseline = BaselineRiskModel()

    # 2. Regularized multinomial logistic regression + temperature calibration.
    softmax = SoftmaxClassifier(n_features=len(FEATURE_NAMES), n_classes=len(RISK_CLASSES))
    softmax.fit(X_train, y_train, epochs=240, lr=0.25, l2=0.004)
    softmax.calibrate(X_val, y_val)

    # 3. Random Forest ensemble + temperature calibration.
    rf = RandomForestClassifier(
        n_trees=n_trees,
        max_depth=7,
        min_samples_leaf=6,
        n_features=len(FEATURE_NAMES),
        n_classes=len(RISK_CLASSES),
    )
    rf.fit(X_train, y_train, seed=seed)
    rf.calibrate(X_val, y_val)

    candidates = [baseline, softmax, rf]
    evaluations: dict[str, dict[str, Any]] = {}
    comparison: list[dict[str, Any]] = []

    for model in candidates:
        probs = model.predict_proba(X_test)
        metrics = evaluate_predictions(y_test, probs)
        evaluations[model.name] = metrics
        comparison.append(
            {
                "name": model.name,
                "accuracy": metrics["accuracy"],
                "macro_f1": metrics["macro_f1"],
                "weighted_f1": metrics["weighted_f1"],
                "critical_recall": metrics["critical_recall"],
                "high_or_critical_recall": metrics["high_or_critical_recall"],
                "brier_score": metrics["brier_score"],
                "log_loss": metrics["log_loss"],
                "ece": metrics["ece"],
                "ordinal_mae": metrics["ordinal_mae"],
            }
        )

    # Select best model by Macro-F1, breaking ties by Critical recall.
    best_model = max(
        candidates,
        key=lambda m: (evaluations[m.name]["macro_f1"], evaluations[m.name]["critical_recall"]),
    )
    best_metrics = evaluations[best_model.name]
    importances = best_model.feature_importances()

    split_sizes = {"train": len(train_rows), "val": len(val_rows), "test": len(test_rows)}
    data_hash = _dataset_hash(labeled_rows)

    bundle = {
        "model_version": version,
        "selected_model_name": best_model.name,
        "trained_at": trained_at,
        "data_provenance": dataset_meta["source"],
        "is_synthetic": bool(dataset_meta.get("is_synthetic", False)),
        "is_validated": False,
        "validation_status": "unvalidated_prototype",
        "feature_names": list(FEATURE_NAMES),
        "feature_labels": FEATURE_LABELS,
        "risk_classes": list(RISK_CLASSES),
        "model": best_model.to_dict(),
        "feature_importances": importances,
        "metrics_summary": {
            "accuracy": best_metrics["accuracy"],
            "macro_f1": best_metrics["macro_f1"],
            "weighted_f1": best_metrics["weighted_f1"],
            "critical_recall": best_metrics["critical_recall"],
            "brier_score": best_metrics["brier_score"],
            "ece": best_metrics["ece"],
            "ordinal_mae": best_metrics["ordinal_mae"],
        },
        "limitations": DOCUMENTED_LIMITATIONS,
    }

    report = {
        "model_version": version,
        "selected_model_name": best_model.name,
        "trained_at": trained_at,
        "data_provenance": dataset_meta["source"],
        "is_synthetic": bool(dataset_meta.get("is_synthetic", False)),
        "is_validated": False,
        "dataset": dataset_meta,
        "cleaning": cleaning_report.to_dict(),
        "splits": split_sizes,
        "comparison": comparison,
        "selected_metrics": best_metrics,
        "feature_importances": importances,
        "limitations": DOCUMENTED_LIMITATIONS,
    }

    manifest = {
        "model_version": version,
        "selected_model_name": best_model.name,
        "trained_at": trained_at,
        "dataset_hash": data_hash,
        "data_provenance": dataset_meta["source"],
        "is_synthetic": bool(dataset_meta.get("is_synthetic", False)),
        "seed": seed,
        "python_version": platform.python_version(),
        "feature_count": len(FEATURE_NAMES),
        "feature_names": list(FEATURE_NAMES),
        "risk_classes": list(RISK_CLASSES),
        "split_sizes": split_sizes,
        "hyperparameters": {"n_trees": n_trees, "max_depth": 7, "min_samples_leaf": 6},
    }

    for folder in (ARTIFACT_DIR, EVAL_DIR, MANIFEST_DIR, MODEL_CARD_DIR):
        folder.mkdir(parents=True, exist_ok=True)

    (ARTIFACT_DIR / "model_bundle.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    (EVAL_DIR / "latest_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (MANIFEST_DIR / "latest_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (MODEL_CARD_DIR / "flood_risk_v1.md").write_text(
        _write_model_card(
            version=version,
            best_name=best_model.name,
            dataset_meta=dataset_meta,
            cleaning=cleaning_report.to_dict(),
            split_sizes=split_sizes,
            comparison=comparison,
            best_metrics=best_metrics,
            importances=importances,
            trained_at=trained_at,
        ),
        encoding="utf-8",
    )

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Train VELLAMAI flood risk prediction models.")
    parser.add_argument("--csv", default=None, help="Path to labeled historical CSV dataset.")
    parser.add_argument("--samples", type=int, default=2400, help="Synthetic benchmark sample count.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed.")
    parser.add_argument("--trees", type=int, default=35, help="Random Forest tree count.")
    args = parser.parse_args()

    report = run_training(
        csv_path=args.csv,
        n_samples=args.samples,
        seed=args.seed,
        n_trees=args.trees,
    )
    print(f"[VELLAMAI ML] Trained & saved: {report['selected_model_name']} ({report['model_version']})")
    print(f"[VELLAMAI ML] Data provenance: {report['data_provenance']} (synthetic={report['is_synthetic']})")
    m = report["selected_metrics"]
    print(
        f"[VELLAMAI ML] Test Accuracy={m['accuracy']:.4f} Macro-F1={m['macro_f1']:.4f} "
        f"Critical-Recall={m['critical_recall']:.4f} Brier={m['brier_score']:.4f} ECE={m['ece']:.4f}"
    )


if __name__ == "__main__":
    main()
