"""Canonical feature schema, risk classes, and provenance definitions for VELLAMAI ML."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

RiskBand = Literal["Low", "Moderate", "High", "Critical"]

RISK_CLASSES: tuple[RiskBand, ...] = ("Low", "Moderate", "High", "Critical")
CLASS_TO_INDEX: dict[str, int] = {name: i for i, name in enumerate(RISK_CLASSES)}

# Physical sanity bounds used during data cleaning.
PHYSICAL_BOUNDS: dict[str, tuple[float, float]] = {
    "rainfall_1h_mm": (0.0, 400.0),
    "rainfall_24h_mm": (0.0, 1500.0),
    "water_level_cm": (0.0, 1200.0),
    "temperature_c": (-90.0, 65.0),
    "elevation_m": (-10.0, 500.0),
    "slope_pct": (0.0, 100.0),
    "hist_flood_freq": (0.0, 1.0),
}

# Ordered model feature vector (18 engineered features).
FEATURE_NAMES: tuple[str, ...] = (
    # Rainfall analysis
    "rain_1h_mm",
    "rain_6h_mm",
    "rain_24h_mm",
    "rain_72h_mm",
    "rain_intensity_ratio",
    "rain_acceleration",
    # Water-level trend analysis
    "water_level_cm",
    "water_level_rate_cm_hr",
    "water_level_accel_cm_hr2",
    "water_level_delta_6h_cm",
    "water_level_pct_of_baseline",
    # Terrain & elevation features
    "elevation_m",
    "relative_elevation_m",
    "slope_pct",
    "low_lying_indicator",
    # Historical & contextual features
    "hist_flood_freq",
    "antecedent_wetness_index",
    "monsoon_season_flag",
)

FEATURE_LABELS: dict[str, str] = {
    "rain_1h_mm": "1-hour rainfall (mm)",
    "rain_6h_mm": "6-hour rainfall (mm)",
    "rain_24h_mm": "24-hour rainfall (mm)",
    "rain_72h_mm": "72-hour rainfall (mm)",
    "rain_intensity_ratio": "Rainfall intensity ratio",
    "rain_acceleration": "Rainfall acceleration (mm/h)",
    "water_level_cm": "Water level (cm)",
    "water_level_rate_cm_hr": "Water-level rise rate (cm/h)",
    "water_level_accel_cm_hr2": "Water-level acceleration (cm/h²)",
    "water_level_delta_6h_cm": "6-hour water-level change (cm)",
    "water_level_pct_of_baseline": "Water level vs baseline",
    "elevation_m": "Ground elevation (m)",
    "relative_elevation_m": "Relative basin elevation (m)",
    "slope_pct": "Terrain slope (%)",
    "low_lying_indicator": "Low-lying terrain indicator",
    "hist_flood_freq": "Historical flood susceptibility",
    "antecedent_wetness_index": "Antecedent wetness index",
    "monsoon_season_flag": "Monsoon season flag",
}

PROVENANCE_LABELS = (
    "live_observation",
    "open_meteo_api",
    "synthetic_benchmark",
    "user_what_if",
    "historical_csv",
)

# Prototype score thresholds for converting continuous risk score (0..1) to band.
# NOTE: These are prototype demonstration thresholds, NOT official flood warning standards.
SCORE_THRESHOLDS: tuple[tuple[float, RiskBand], ...] = (
    (0.75, "Critical"),
    (0.50, "High"),
    (0.25, "Moderate"),
    (0.00, "Low"),
)


def score_to_band(score: float) -> RiskBand:
    clamped = max(0.0, min(1.0, score))
    for threshold, band in SCORE_THRESHOLDS:
        if clamped >= threshold:
            return band
    return "Low"


@dataclass(frozen=True)
class RawObservation:
    zone_id: str
    kind: Literal["rainfall", "water_level", "weather"]
    value: float
    observed_at: str  # ISO-8601 UTC timestamp
    source: str
    unit: str = ""


@dataclass(frozen=True)
class ZoneContext:
    zone_id: str
    name: str
    elevation_m: float | None = None
    relative_elevation_m: float | None = None
    slope_pct: float | None = None
    hist_flood_freq: float | None = None
    baseline_water_level_cm: float | None = None
    data_provenance: str = "live_observation"
