"""Inference engine bridging VELLAMAI's ML pipeline (ml/) into FastAPI.

Guarantees explicit provenance tagging: never presents synthetic-trained or
unvalidated prototype assessments as verified real-world flood forecasts.
"""

from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.features.cleaning import clean_observations  # noqa: E402
from ml.features.engineering import (  # noqa: E402
    analyze_rainfall,
    analyze_water_level_trend,
    build_features,
)
from ml.features.schema import (  # noqa: E402
    FEATURE_LABELS,
    FEATURE_NAMES,
    RISK_CLASSES,
    ZoneContext,
    score_to_band,
)
from ml.training.models import expected_risk_score, load_model  # noqa: E402

BUNDLE_PATH = REPO_ROOT / "ml" / "training" / "artifacts" / "model_bundle.json"
REPORT_PATH = REPO_ROOT / "ml" / "evaluation" / "latest_report.json"

_LOCK = threading.Lock()
_CACHED_MTIME: float = -1.0
_CACHED_BUNDLE: dict[str, Any] | None = None
_CACHED_MODEL: Any = None


def _load_bundle() -> tuple[dict[str, Any], Any] | tuple[None, None]:
    global _CACHED_MTIME, _CACHED_BUNDLE, _CACHED_MODEL
    if not BUNDLE_PATH.exists():
        return None, None
    mtime = BUNDLE_PATH.stat().st_mtime
    with _LOCK:
        if _CACHED_BUNDLE is not None and _CACHED_MODEL is not None and _CACHED_MTIME == mtime:
            return _CACHED_BUNDLE, _CACHED_MODEL
        raw = json.loads(BUNDLE_PATH.read_text(encoding="utf-8"))
        model = load_model(raw["model"])
        _CACHED_BUNDLE = raw
        _CACHED_MODEL = model
        _CACHED_MTIME = mtime
        return raw, model


def model_status() -> dict[str, Any]:
    bundle, _ = _load_bundle()
    if bundle is None:
        return {
            "available": False,
            "status": "model_not_trained",
            "message": "No trained model artifact found. Run `python -m ml.training.train_pipeline`.",
        }
    return {
        "available": True,
        "status": "prototype_ready",
        "model_version": bundle["model_version"],
        "model_name": bundle["selected_model_name"],
        "trained_at": bundle["trained_at"],
        "data_provenance": bundle["data_provenance"],
        "is_synthetic_training": bool(bundle.get("is_synthetic", False)),
        "is_validated": bool(bundle.get("is_validated", False)),
        "validation_status": bundle.get("validation_status", "unvalidated_prototype"),
        "risk_classes": bundle["risk_classes"],
        "feature_names": bundle["feature_names"],
        "metrics_summary": bundle["metrics_summary"],
        "limitations": bundle["limitations"],
        "disclaimer": (
            "Prototype ML assessment trained on synthetic benchmark data unless replaced with "
            "verified historical records. NOT an official flood warning or dispatch authorization."
            if bundle.get("is_synthetic", False)
            else "Model outputs require authorized human review before emergency action."
        ),
    }


def evaluation_report() -> dict[str, Any] | None:
    if not REPORT_PATH.exists():
        return None
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


def _compute_drivers(
    features: dict[str, float],
    importances: dict[str, float],
) -> list[dict[str, Any]]:
    """Surface the top human-readable contributing factors for this assessment."""
    # Reference scales for intuitive directionality indicators.
    high_thresholds: dict[str, tuple[float, str]] = {
        "rain_1h_mm": (15.0, "high"),
        "rain_6h_mm": (40.0, "high"),
        "rain_24h_mm": (65.0, "high"),
        "rain_72h_mm": (110.0, "high"),
        "rain_intensity_ratio": (2.0, "high"),
        "rain_acceleration": (2.0, "high"),
        "water_level_cm": (100.0, "high"),
        "water_level_rate_cm_hr": (5.0, "high"),
        "water_level_accel_cm_hr2": (1.0, "high"),
        "water_level_delta_6h_cm": (25.0, "high"),
        "water_level_pct_of_baseline": (1.0, "high"),
        "elevation_m": (7.0, "low"),
        "relative_elevation_m": (-1.5, "low"),
        "slope_pct": (0.8, "low"),
        "low_lying_indicator": (0.5, "high"),
        "hist_flood_freq": (0.6, "high"),
        "antecedent_wetness_index": (70.0, "high"),
    }

    ranked = sorted(importances.items(), key=lambda kv: kv[1], reverse=True)[:5]
    drivers: list[dict[str, Any]] = []
    for name, imp in ranked:
        val = float(features.get(name, 0.0))
        rule = high_thresholds.get(name)
        elevated = False
        if rule is not None:
            thresh, direction = rule
            elevated = (val >= thresh) if direction == "high" else (val <= thresh)
        drivers.append(
            {
                "feature": name,
                "label": FEATURE_LABELS.get(name, name),
                "value": round(val, 3),
                "importance": round(float(imp), 4),
                "status": "elevated" if elevated else "normal",
            }
        )
    return drivers


def _estimate_confidence(probs: list[float], completeness: float) -> float:
    """Combine calibrated top-class probability with input data completeness."""
    top_prob = max(probs)
    # Confidence is honestly scaled down when observations or terrain inputs are missing.
    completeness_penalty = 0.45 + 0.55 * max(0.0, min(1.0, completeness))
    return round(max(0.05, min(0.99, top_prob * completeness_penalty)), 4)


def assess_from_features(
    features: dict[str, float],
    *,
    zone_id: str,
    input_completeness: float,
    rainfall_summary: dict[str, Any],
    water_trend: dict[str, Any],
    terrain_summary: dict[str, Any],
    warnings: list[str],
    data_provenance: str,
    is_synthetic_input: bool = False,
    cleaning_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    bundle, model = _load_bundle()
    if bundle is None or model is None:
        raise RuntimeError("Flood risk model artifact is not trained yet.")

    vector = [float(features[name]) for name in FEATURE_NAMES]
    probs_raw = model.predict_proba_one(vector)
    probs_map = {cls: round(float(p), 4) for cls, p in zip(RISK_CLASSES, probs_raw)}
    risk_score = expected_risk_score(probs_raw)
    top_idx = max(range(len(probs_raw)), key=lambda i: probs_raw[i])
    predicted_band = RISK_CLASSES[top_idx]
    score_band = score_to_band(risk_score)
    confidence = _estimate_confidence(probs_raw, input_completeness)

    all_warnings = list(warnings)
    if bundle.get("is_synthetic", False):
        all_warnings.append(
            "Model was trained on synthetic benchmark data; prediction is NOT validated for live emergencies."
        )
    if is_synthetic_input:
        all_warnings.append("Input includes user-supplied or simulated parameters (what-if preview).")
    if predicted_band != score_band:
        all_warnings.append(
            f"Probability-weighted score ({risk_score:.2f} -> {score_band}) sits near a class boundary vs argmax ({predicted_band})."
        )

    drivers = _compute_drivers(features, bundle.get("feature_importances", {}))

    return {
        "zone_id": zone_id,
        "model_version": bundle["model_version"],
        "model_name": bundle["selected_model_name"],
        "data_provenance": data_provenance,
        "is_synthetic_training": bool(bundle.get("is_synthetic", False)),
        "is_synthetic_input": is_synthetic_input,
        "is_validated": False,
        "risk_band": predicted_band,
        "risk_score": risk_score,
        "confidence": confidence,
        "probabilities": probs_map,
        "top_drivers": drivers,
        "rainfall_summary": rainfall_summary,
        "water_trend": water_trend,
        "terrain_summary": terrain_summary,
        "input_completeness": input_completeness,
        "cleaning_summary": cleaning_summary,
        "warnings": all_warnings,
        "assessed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def assess_zone(
    zone_id: str,
    zone_name: str,
    raw_observations: list[dict[str, Any]],
    *,
    elevation_m: float | None = None,
    relative_elevation_m: float | None = None,
    slope_pct: float | None = None,
    hist_flood_freq: float | None = None,
    baseline_water_level_cm: float | None = None,
) -> dict[str, Any]:
    cleaned, clean_report = clean_observations(raw_observations)
    ctx = ZoneContext(
        zone_id=zone_id,
        name=zone_name,
        elevation_m=elevation_m,
        relative_elevation_m=relative_elevation_m,
        slope_pct=slope_pct,
        hist_flood_freq=hist_flood_freq,
        baseline_water_level_cm=baseline_water_level_cm,
        data_provenance="live_observation",
    )
    engineered = build_features(cleaned, ctx)
    synthetic = any("demo" in o["source"].lower() or "simulat" in o["source"].lower() for o in cleaned)
    provenance = "mixed or simulated exercise inputs" if synthetic else "live_observation" if cleaned else "insufficient_data"
    return assess_from_features(
        engineered.features,
        zone_id=zone_id,
        input_completeness=engineered.input_completeness,
        rainfall_summary=engineered.rainfall.to_dict(),
        water_trend=engineered.water_trend.to_dict(),
        terrain_summary=engineered.terrain_summary,
        warnings=engineered.warnings,
        data_provenance=provenance,
        is_synthetic_input=synthetic,
        cleaning_summary=clean_report.to_dict(),
    )


def analyze_zone_timeseries(raw_observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Return cleaned rainfall & water-level analysis plus chartable time series."""
    cleaned, clean_report = clean_observations(raw_observations)
    rain_obs = [o for o in cleaned if o["kind"] == "rainfall"]
    water_obs = [o for o in cleaned if o["kind"] == "water_level"]

    rain_summary, has_rain = analyze_rainfall(rain_obs)
    water_summary, has_water = analyze_water_level_trend(water_obs)

    return {
        "has_rainfall": has_rain,
        "has_water_level": has_water,
        "cleaning": clean_report.to_dict(),
        "rainfall_summary": rain_summary.to_dict(),
        "water_trend": water_summary.to_dict(),
        "rainfall_series": [
            {"observed_at": o["observed_at"], "value": o["value"], "source": o["source"]}
            for o in rain_obs[-72:]
        ],
        "water_level_series": [
            {"observed_at": o["observed_at"], "value": o["value"], "source": o["source"]}
            for o in water_obs[-72:]
        ],
    }
