"""Feature engineering for rainfall analysis, water-level trend analysis, and terrain features."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from ml.features.cleaning import parse_utc
from ml.features.schema import FEATURE_NAMES, ZoneContext


@dataclass
class RainfallAnalysis:
    rain_1h_mm: float
    rain_6h_mm: float
    rain_24h_mm: float
    rain_72h_mm: float
    rain_intensity_ratio: float
    rain_acceleration: float
    antecedent_wetness_index: float
    sample_count_24h: int
    severity_label: str
    trend_label: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class WaterLevelTrend:
    current_cm: float
    rate_cm_hr: float
    acceleration_cm_hr2: float
    delta_6h_cm: float
    pct_of_baseline: float
    sample_count_12h: int
    trend_label: str  # rapidly_rising | rising | stable | falling | insufficient_data

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EngineeredFeatures:
    features: dict[str, float]
    rainfall: RainfallAnalysis
    water_trend: WaterLevelTrend
    terrain_summary: dict[str, Any]
    input_completeness: float
    missing_fields: list[str]
    warnings: list[str]

    def vector(self) -> list[float]:
        return [float(self.features[name]) for name in FEATURE_NAMES]


def _linear_slope(points: list[tuple[float, float]]) -> float:
    """Compute OLS slope (dy/dx) for (hours_from_start, value) pairs."""
    n = len(points)
    if n < 2:
        return 0.0
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    num = sum((p[0] - mx) * (p[1] - my) for p in points)
    den = sum((p[0] - mx) ** 2 for p in points)
    if den <= 1e-9:
        return 0.0
    return num / den


def analyze_rainfall(
    rainfall_obs: list[dict[str, Any]],
    *,
    reference_time: datetime | None = None,
) -> tuple[RainfallAnalysis, bool]:
    """Compute multi-window rainfall accumulation, intensity, and acceleration."""
    parsed: list[tuple[datetime, float]] = []
    for obs in rainfall_obs:
        dt = parse_utc(obs.get("observed_at", ""))
        if dt is None:
            continue
        val = float(obs["value"])
        if math.isfinite(val) and val >= 0.0:
            parsed.append((dt, val))
    parsed.sort(key=lambda p: p[0])

    if not parsed:
        return (
            RainfallAnalysis(
                rain_1h_mm=0.0,
                rain_6h_mm=0.0,
                rain_24h_mm=0.0,
                rain_72h_mm=0.0,
                rain_intensity_ratio=0.0,
                rain_acceleration=0.0,
                antecedent_wetness_index=0.0,
                sample_count_24h=0,
                severity_label="no_data",
                trend_label="insufficient_data",
            ),
            False,
        )

    ref = reference_time or parsed[-1][0]
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    def window_sum(hours: float, offset_hours: float = 0.0) -> tuple[float, int]:
        end = ref - timedelta(hours=offset_hours)
        start = end - timedelta(hours=hours)
        vals = [v for dt, v in parsed if start < dt <= end]
        return sum(vals), len(vals)

    r1, _ = window_sum(1.0)
    r6, _ = window_sum(6.0)
    r6_prev, n6_prev = window_sum(6.0, offset_hours=6.0)
    r24, n24 = window_sum(24.0)
    r72, _ = window_sum(72.0)

    # Intensity ratio compares latest 1h rate to 24h average hourly rate.
    avg_24h_rate = r24 / 24.0
    intensity_ratio = r1 / (avg_24h_rate + 0.5)

    # Acceleration compares recent 6h hourly rate to prior 6h hourly rate.
    rain_accel = (r6 - r6_prev) / 6.0 if n6_prev > 0 else 0.0

    # Antecedent wetness index with exponential daily decay (k=0.85 per 24h).
    awi = 0.0
    for dt, val in parsed:
        age_days = (ref - dt).total_seconds() / 86400.0
        if 0.0 <= age_days <= 7.0:
            awi += val * (0.85 ** age_days)

    if r24 >= 115.0 or r1 >= 50.0:
        severity = "extreme"
    elif r24 >= 64.5 or r1 >= 25.0:
        severity = "heavy"
    elif r24 >= 15.6 or r1 >= 7.5:
        severity = "moderate"
    elif r24 > 0.0:
        severity = "light"
    else:
        severity = "none"

    if n24 < 2:
        trend = "insufficient_data"
    elif rain_accel >= 2.0:
        trend = "intensifying"
    elif rain_accel <= -2.0:
        trend = "easing"
    else:
        trend = "steady"

    return (
        RainfallAnalysis(
            rain_1h_mm=round(r1, 2),
            rain_6h_mm=round(r6, 2),
            rain_24h_mm=round(r24, 2),
            rain_72h_mm=round(r72, 2),
            rain_intensity_ratio=round(intensity_ratio, 3),
            rain_acceleration=round(rain_accel, 3),
            antecedent_wetness_index=round(awi, 2),
            sample_count_24h=n24,
            severity_label=severity,
            trend_label=trend,
        ),
        True,
    )


def analyze_water_level_trend(
    water_obs: list[dict[str, Any]],
    *,
    baseline_cm: float | None = None,
    reference_time: datetime | None = None,
) -> tuple[WaterLevelTrend, bool]:
    """Compute water-level rise rate (OLS slope), acceleration, and 6-hour delta."""
    parsed: list[tuple[datetime, float]] = []
    for obs in water_obs:
        dt = parse_utc(obs.get("observed_at", ""))
        if dt is None:
            continue
        val = float(obs["value"])
        if math.isfinite(val) and val >= 0.0:
            parsed.append((dt, val))
    parsed.sort(key=lambda p: p[0])

    if not parsed:
        return (
            WaterLevelTrend(
                current_cm=0.0,
                rate_cm_hr=0.0,
                acceleration_cm_hr2=0.0,
                delta_6h_cm=0.0,
                pct_of_baseline=0.0,
                sample_count_12h=0,
                trend_label="insufficient_data",
            ),
            False,
        )

    ref = reference_time or parsed[-1][0]
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    current_cm = parsed[-1][1]
    start_12h = ref - timedelta(hours=12)
    recent_12h = [(dt, v) for dt, v in parsed if start_12h <= dt <= ref]
    if len(recent_12h) < 2 and len(parsed) >= 2:
        recent_12h = parsed[-4:]

    t0 = recent_12h[0][0]
    pts = [((dt - t0).total_seconds() / 3600.0, v) for dt, v in recent_12h]
    rate = _linear_slope(pts)

    # Acceleration: difference between slope of second half vs first half.
    accel = 0.0
    if len(pts) >= 4:
        mid = len(pts) // 2
        slope_early = _linear_slope(pts[:mid])
        slope_late = _linear_slope(pts[mid:])
        span_hr = max(1.0, (pts[-1][0] - pts[0][0]) / 2.0)
        accel = (slope_late - slope_early) / span_hr

    # 6-hour delta.
    target_6h = ref - timedelta(hours=6)
    prior_candidates = [(abs((dt - target_6h).total_seconds()), v) for dt, v in parsed]
    if len(parsed) >= 2:
        prior_candidates.sort(key=lambda x: x[0])
        delta_6h = current_cm - prior_candidates[0][1]
    else:
        delta_6h = 0.0

    # Baseline ratio (default 100 cm warning baseline if unspecified).
    eff_baseline = baseline_cm if (baseline_cm is not None and baseline_cm > 0) else 100.0
    pct_of_baseline = current_cm / eff_baseline

    if len(recent_12h) < 2:
        trend = "insufficient_data"
    elif rate >= 15.0:
        trend = "rapidly_rising"
    elif rate >= 3.0:
        trend = "rising"
    elif rate <= -3.0:
        trend = "falling"
    else:
        trend = "stable"

    return (
        WaterLevelTrend(
            current_cm=round(current_cm, 2),
            rate_cm_hr=round(rate, 3),
            acceleration_cm_hr2=round(accel, 3),
            delta_6h_cm=round(delta_6h, 2),
            pct_of_baseline=round(pct_of_baseline, 3),
            sample_count_12h=len(recent_12h),
            trend_label=trend,
        ),
        True,
    )


def build_features(
    observations: list[dict[str, Any]],
    zone: ZoneContext,
    *,
    reference_time: datetime | None = None,
) -> EngineeredFeatures:
    """Build the canonical 18-feature vector from cleaned observations and zone terrain."""
    rain_obs = [o for o in observations if o.get("kind") == "rainfall"]
    water_obs = [o for o in observations if o.get("kind") == "water_level"]

    rain, has_rain = analyze_rainfall(rain_obs, reference_time=reference_time)
    water, has_water = analyze_water_level_trend(
        water_obs,
        baseline_cm=zone.baseline_water_level_cm,
        reference_time=reference_time,
    )

    missing_fields: list[str] = []
    warnings: list[str] = []

    if not has_rain:
        missing_fields.append("rainfall")
        warnings.append("No rainfall observations available; rainfall features defaulted to 0.")
    elif rain.sample_count_24h < 4:
        warnings.append(
            f"Sparse rainfall history ({rain.sample_count_24h} sample(s) in 24h); trend estimate is noisy."
        )

    if not has_water:
        missing_fields.append("water_level")
        warnings.append("No water-level sensor observations available; water features defaulted to 0.")
    elif water.sample_count_12h < 2:
        warnings.append("Single water-level reading; rise rate cannot be reliably estimated.")

    has_elev = zone.elevation_m is not None
    if not has_elev:
        missing_fields.append("elevation_m")
        warnings.append("No DEM elevation recorded; using neutral coastal reference (10.0 m).")
    elev = float(zone.elevation_m) if has_elev else 10.0  # type: ignore[arg-type]

    has_rel_elev = zone.relative_elevation_m is not None
    rel_elev = float(zone.relative_elevation_m) if has_rel_elev else 0.0  # type: ignore[arg-type]

    has_slope = zone.slope_pct is not None
    if not has_slope:
        missing_fields.append("slope_pct")
    slope = float(zone.slope_pct) if has_slope else 1.0  # type: ignore[arg-type]

    has_hist = zone.hist_flood_freq is not None
    if not has_hist:
        missing_fields.append("hist_flood_freq")
    hist = float(zone.hist_flood_freq) if has_hist else 0.25  # type: ignore[arg-type]

    # Low-lying indicator: smooth combination of low elevation and low slope.
    low_lying = 1.0 if (elev <= 8.0 or rel_elev <= -2.0) else (0.5 if elev <= 14.0 else 0.0)

    # Northeast monsoon peak in Chennai (Oct–Dec) or SW monsoon tail (Aug–Sep).
    ref_dt = reference_time or datetime.now(timezone.utc)
    monsoon_flag = 1.0 if ref_dt.month in {8, 9, 10, 11, 12} else 0.0

    # Completeness fraction weighted by feature importance to risk prediction.
    weights = [
        (has_rain, 0.30),
        (has_water, 0.30),
        (has_elev, 0.15),
        (has_slope, 0.10),
        (has_hist, 0.15),
    ]
    completeness = round(sum(w for present, w in weights if present), 3)

    features = {
        "rain_1h_mm": rain.rain_1h_mm,
        "rain_6h_mm": rain.rain_6h_mm,
        "rain_24h_mm": rain.rain_24h_mm,
        "rain_72h_mm": rain.rain_72h_mm,
        "rain_intensity_ratio": rain.rain_intensity_ratio,
        "rain_acceleration": rain.rain_acceleration,
        "water_level_cm": water.current_cm,
        "water_level_rate_cm_hr": water.rate_cm_hr,
        "water_level_accel_cm_hr2": water.acceleration_cm_hr2,
        "water_level_delta_6h_cm": water.delta_6h_cm,
        "water_level_pct_of_baseline": water.pct_of_baseline,
        "elevation_m": round(elev, 3),
        "relative_elevation_m": round(rel_elev, 3),
        "slope_pct": round(slope, 3),
        "low_lying_indicator": low_lying,
        "hist_flood_freq": round(max(0.0, min(1.0, hist)), 3),
        "antecedent_wetness_index": rain.antecedent_wetness_index,
        "monsoon_season_flag": monsoon_flag,
    }

    terrain_summary = {
        "elevation_m": round(elev, 2) if has_elev else None,
        "relative_elevation_m": round(rel_elev, 2) if has_rel_elev else None,
        "slope_pct": round(slope, 3) if has_slope else None,
        "low_lying_indicator": low_lying,
        "hist_flood_freq": round(hist, 3) if has_hist else None,
        "source": zone.data_provenance if has_elev else "default_fallback",
    }

    return EngineeredFeatures(
        features=features,
        rainfall=rain,
        water_trend=water,
        terrain_summary=terrain_summary,
        input_completeness=completeness,
        missing_fields=missing_fields,
        warnings=warnings,
    )
