"""Data collection adapters for VELLAMAI flood prediction ML pipeline.

Explicitly tags provenance so synthetic benchmark data is NEVER confused with
real gauge observations or official historical flood records.
"""

from __future__ import annotations

import csv
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ml.features.schema import FEATURE_NAMES, score_to_band

# Representative Chennai zone profiles for synthetic benchmark generation ONLY.
# Elevation/susceptibility values are illustrative approximations for offline
# pipeline development, NOT survey-grade DEM measurements.
BENCHMARK_ZONES: tuple[dict[str, Any], ...] = (
    {"zone_id": "zone-velachery", "name": "Velachery", "elevation_m": 4.2, "rel_elev": -3.1, "slope_pct": 0.4, "hist_freq": 0.85, "baseline_cm": 95.0},
    {"zone_id": "zone-tambaram", "name": "Tambaram", "elevation_m": 15.0, "rel_elev": -1.5, "slope_pct": 0.9, "hist_freq": 0.68, "baseline_cm": 110.0},
    {"zone_id": "zone-adyar", "name": "Adyar", "elevation_m": 5.5, "rel_elev": -2.4, "slope_pct": 0.6, "hist_freq": 0.78, "baseline_cm": 105.0},
    {"zone_id": "zone-tnagar", "name": "T. Nagar", "elevation_m": 6.8, "rel_elev": -1.8, "slope_pct": 0.7, "hist_freq": 0.62, "baseline_cm": 90.0},
    {"zone_id": "zone-saidapet", "name": "Saidapet", "elevation_m": 5.0, "rel_elev": -2.6, "slope_pct": 0.5, "hist_freq": 0.80, "baseline_cm": 100.0},
    {"zone_id": "zone-sholinganallur", "name": "Sholinganallur", "elevation_m": 3.8, "rel_elev": -3.5, "slope_pct": 0.3, "hist_freq": 0.75, "baseline_cm": 90.0},
    {"zone_id": "zone-ambattur", "name": "Ambattur", "elevation_m": 12.5, "rel_elev": -0.6, "slope_pct": 1.4, "hist_freq": 0.45, "baseline_cm": 120.0},
    {"zone_id": "zone-anna-nagar", "name": "Anna Nagar", "elevation_m": 11.2, "rel_elev": 0.2, "slope_pct": 1.6, "hist_freq": 0.35, "baseline_cm": 115.0},
    {"zone_id": "zone-guindy", "name": "Guindy", "elevation_m": 14.8, "rel_elev": 1.9, "slope_pct": 2.4, "hist_freq": 0.25, "baseline_cm": 130.0},
    {"zone_id": "zone-porur", "name": "Porur", "elevation_m": 13.4, "rel_elev": 0.8, "slope_pct": 1.8, "hist_freq": 0.40, "baseline_cm": 120.0},
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def generate_synthetic_benchmark(
    *,
    n_samples: int = 2400,
    seed: int = 42,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Generate a physically plausible, explicitly labelled synthetic benchmark dataset.

    Models realistic coastal monsoon storm regimes (dry, light drizzle, moderate rain,
    heavy monsoon depression, extreme cyclonic downpour) with correlated rainfall,
    water-level dynamics, terrain susceptibility, and realistic observation noise.

    Returns (rows, metadata). Every row is stamped with data_provenance='synthetic_benchmark'.
    """
    rng = random.Random(seed)
    start_date = datetime(2023, 10, 1, 0, 0, tzinfo=timezone.utc)
    rows: list[dict[str, Any]] = []

    regimes = ("dry", "light", "moderate", "heavy", "extreme")
    regime_weights = (0.28, 0.22, 0.21, 0.17, 0.12)

    for i in range(n_samples):
        zone = BENCHMARK_ZONES[i % len(BENCHMARK_ZONES)]
        regime = rng.choices(regimes, weights=regime_weights, k=1)[0]
        ts = start_date + timedelta(hours=i * 2)
        monsoon = 1.0 if ts.month in {8, 9, 10, 11, 12} else 0.0

        # Sample rainfall by storm regime.
        if regime == "dry":
            r1 = rng.uniform(0.0, 1.5)
            r6 = r1 + rng.uniform(0.0, 4.0)
            r24 = r6 + rng.uniform(0.0, 10.0)
            r72 = r24 + rng.uniform(0.0, 22.0)
            r_accel = rng.gauss(0.0, 0.4)
        elif regime == "light":
            r1 = rng.uniform(1.0, 6.5)
            r6 = r1 + rng.uniform(4.0, 18.0)
            r24 = r6 + rng.uniform(8.0, 32.0)
            r72 = r24 + rng.uniform(15.0, 55.0)
            r_accel = rng.gauss(0.3, 0.8)
        elif regime == "moderate":
            r1 = rng.uniform(5.0, 18.0)
            r6 = r1 + rng.uniform(15.0, 48.0)
            r24 = r6 + rng.uniform(25.0, 75.0)
            r72 = r24 + rng.uniform(35.0, 110.0)
            r_accel = rng.gauss(1.2, 1.5)
        elif regime == "heavy":
            r1 = rng.uniform(15.0, 42.0)
            r6 = r1 + rng.uniform(40.0, 100.0)
            r24 = r6 + rng.uniform(55.0, 145.0)
            r72 = r24 + rng.uniform(70.0, 200.0)
            r_accel = rng.gauss(3.2, 2.2)
        else:  # extreme
            r1 = rng.uniform(32.0, 88.0)
            r6 = r1 + rng.uniform(80.0, 175.0)
            r24 = r6 + rng.uniform(95.0, 260.0)
            r72 = r24 + rng.uniform(110.0, 320.0)
            r_accel = rng.gauss(6.0, 3.0)

        intensity_ratio = r1 / (r24 / 24.0 + 0.5)
        awi = _clamp(r24 * 0.72 + (r72 - r24) * 0.35 + rng.gauss(0.0, 8.0), 0.0, 600.0)

        # Terrain with minor measurement jitter.
        elev = _clamp(zone["elevation_m"] + rng.gauss(0.0, 0.35), 1.0, 40.0)
        rel_elev = zone["rel_elev"] + rng.gauss(0.0, 0.25)
        slope = _clamp(zone["slope_pct"] + rng.gauss(0.0, 0.12), 0.05, 8.0)
        hist = _clamp(zone["hist_freq"] + rng.gauss(0.0, 0.04), 0.05, 0.98)
        low_lying = 1.0 if (elev <= 8.0 or rel_elev <= -2.0) else (0.5 if elev <= 14.0 else 0.0)

        # Coupled water-level response driven by rainfall + terrain + drainage.
        drain_factor = 1.0 + 0.55 * low_lying + 0.35 * hist - 0.04 * slope
        baseline = zone["baseline_cm"]
        wl = _clamp(
            baseline * 0.25 + (0.42 * r24 + 0.28 * r6 + 0.08 * awi) * drain_factor + rng.gauss(0.0, 12.0),
            5.0,
            480.0,
        )
        wl_rate = _clamp(
            (0.32 * r1 + 0.12 * r_accel + 0.04 * r6) * drain_factor - 1.2 * slope + rng.gauss(0.0, 2.8),
            -12.0,
            55.0,
        )
        wl_accel = _clamp(0.18 * r_accel + rng.gauss(0.0, 1.1), -8.0, 14.0)
        wl_delta_6h = _clamp(wl_rate * 4.8 + rng.gauss(0.0, 8.0), -60.0, 220.0)
        wl_pct = wl / baseline

        # Physical latent flood-risk index with non-linear compounding interaction
        # (heavy rain + low elevation + rising water level) + label noise.
        rain_term = _clamp(0.50 * (r24 / 190.0) + 0.30 * (r6 / 110.0) + 0.20 * (r1 / 48.0), 0.0, 1.0)
        water_term = _clamp(0.55 * (wl_pct / 1.8) + 0.30 * (max(0.0, wl_rate) / 22.0) + 0.15 * (max(0.0, wl_delta_6h) / 90.0), 0.0, 1.0)
        terrain_term = _clamp(0.50 * (1.0 - elev / 20.0) + 0.30 * low_lying + 0.20 * (1.0 - min(slope, 4.0) / 4.0), 0.0, 1.0)
        hist_term = _clamp(0.65 * hist + 0.35 * (awi / 240.0), 0.0, 1.0)
        compound = 0.22 * rain_term * water_term * (0.5 + 0.5 * terrain_term)

        latent_score = _clamp(
            0.30 * rain_term
            + 0.32 * water_term
            + 0.16 * terrain_term
            + 0.12 * hist_term
            + compound
            + 0.03 * monsoon
            + rng.gauss(0.0, 0.045),
            0.0,
            1.0,
        )
        label = score_to_band(latent_score)

        # Inject a tiny fraction of missing values (~1.5%) to exercise the cleaner.
        r1_val: float | None = round(r1, 2) if rng.random() > 0.015 else None
        slope_val: float | None = round(slope, 3) if rng.random() > 0.015 else None

        rows.append(
            {
                "zone_id": zone["zone_id"],
                "zone_name": zone["name"],
                "timestamp": ts.isoformat(timespec="seconds"),
                "event_group": f"{ts.year}-{ts.month:02d}",
                "data_provenance": "synthetic_benchmark",
                "is_synthetic": True,
                "label": label,
                "latent_score": round(latent_score, 4),
                "rain_1h_mm": r1_val,
                "rain_6h_mm": round(r6, 2),
                "rain_24h_mm": round(r24, 2),
                "rain_72h_mm": round(r72, 2),
                "rain_intensity_ratio": round(intensity_ratio, 3),
                "rain_acceleration": round(r_accel, 3),
                "water_level_cm": round(wl, 2),
                "water_level_rate_cm_hr": round(wl_rate, 3),
                "water_level_accel_cm_hr2": round(wl_accel, 3),
                "water_level_delta_6h_cm": round(wl_delta_6h, 2),
                "water_level_pct_of_baseline": round(wl_pct, 3),
                "elevation_m": round(elev, 3),
                "relative_elevation_m": round(rel_elev, 3),
                "slope_pct": slope_val,
                "low_lying_indicator": low_lying,
                "hist_flood_freq": round(hist, 3),
                "antecedent_wetness_index": round(awi, 2),
                "monsoon_season_flag": monsoon,
            }
        )

    metadata = {
        "source": "synthetic_benchmark",
        "is_synthetic": True,
        "description": (
            "Physically inspired synthetic coastal monsoon dataset for offline pipeline "
            "verification and prototype demonstration. NOT derived from verified flood "
            "claims or calibrated hydraulic simulations."
        ),
        "n_samples": len(rows),
        "n_zones": len(BENCHMARK_ZONES),
        "seed": seed,
        "feature_count": len(FEATURE_NAMES),
    }
    return rows, metadata


def load_csv_dataset(path: str | Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load an external labeled CSV dataset for training/evaluation."""
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Dataset CSV not found: {csv_path}")
    rows: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            row.setdefault("data_provenance", "historical_csv")
            row.setdefault("is_synthetic", False)
            rows.append(row)
    metadata = {
        "source": f"csv:{csv_path.name}",
        "is_synthetic": False,
        "n_samples": len(rows),
        "feature_count": len(FEATURE_NAMES),
    }
    return rows, metadata
