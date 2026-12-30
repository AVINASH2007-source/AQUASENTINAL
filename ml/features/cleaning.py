"""Data cleaning, validation, deduplication, and audit reporting for flood ML inputs."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from ml.features.schema import PHYSICAL_BOUNDS


def parse_utc(value: str | datetime) -> datetime | None:
    """Parse an ISO-8601 timestamp into timezone-aware UTC datetime."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class CleaningReport:
    input_rows: int = 0
    retained_rows: int = 0
    duplicates_removed: int = 0
    invalid_timestamps: int = 0
    non_finite_values: int = 0
    out_of_range_dropped: int = 0
    outliers_flagged: int = 0
    missing_values_imputed: int = 0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _iqr_bounds(values: list[float], multiplier: float = 3.0) -> tuple[float, float] | None:
    if len(values) < 8:
        return None
    ordered = sorted(values)
    q1 = ordered[len(ordered) // 4]
    q3 = ordered[(3 * len(ordered)) // 4]
    iqr = q3 - q1
    if iqr <= 1e-9:
        return None
    return (q1 - multiplier * iqr, q3 + multiplier * iqr)


def clean_observations(
    records: list[dict[str, Any]],
    *,
    drop_outliers: bool = False,
) -> tuple[list[dict[str, Any]], CleaningReport]:
    """Clean raw environmental observation dicts.

    Deduplicates on (zone_id, kind, source, observed_at), enforces physical range
    bounds, detects extreme IQR outliers, and returns chronologically sorted records.
    """
    report = CleaningReport(input_rows=len(records))
    seen: set[tuple[str, str, str, str]] = set()
    staged: list[dict[str, Any]] = []

    bound_key = {
        "rainfall": "rainfall_1h_mm",
        "water_level": "water_level_cm",
        "weather": "temperature_c",
    }

    for rec in records:
        kind = str(rec.get("kind", "")).strip()
        if kind not in bound_key:
            report.out_of_range_dropped += 1
            continue

        dt = parse_utc(rec.get("observed_at", ""))
        if dt is None:
            report.invalid_timestamps += 1
            continue
        iso = dt.isoformat(timespec="seconds")

        zone_id = str(rec.get("zone_id", "")).strip()
        source = str(rec.get("source", "unknown")).strip()

        raw_val = rec.get("value")
        try:
            val = float(raw_val)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            report.non_finite_values += 1
            continue
        if not math.isfinite(val):
            report.non_finite_values += 1
            continue

        low, high = PHYSICAL_BOUNDS[bound_key[kind]]
        if not (low <= val <= high):
            report.out_of_range_dropped += 1
            continue

        key = (zone_id, kind, source, iso)
        if key in seen:
            report.duplicates_removed += 1
            continue
        seen.add(key)

        staged.append(
            {
                "zone_id": zone_id,
                "kind": kind,
                "value": val,
                "source": source,
                "observed_at": iso,
                "_dt": dt,
            }
        )

    # Outlier detection per (kind).
    by_kind: dict[str, list[float]] = {}
    for item in staged:
        by_kind.setdefault(item["kind"], []).append(item["value"])

    bounds_by_kind = {k: _iqr_bounds(vals) for k, vals in by_kind.items()}
    cleaned: list[dict[str, Any]] = []
    for item in staged:
        bounds = bounds_by_kind.get(item["kind"])
        is_outlier = False
        if bounds is not None and not (bounds[0] <= item["value"] <= bounds[1]):
            report.outliers_flagged += 1
            is_outlier = True
            if drop_outliers:
                continue
        cleaned.append(
            {
                "zone_id": item["zone_id"],
                "kind": item["kind"],
                "value": item["value"],
                "source": item["source"],
                "observed_at": item["observed_at"],
                "outlier_flag": is_outlier,
            }
        )

    cleaned.sort(key=lambda r: r["observed_at"])
    report.retained_rows = len(cleaned)
    return cleaned, report


def clean_feature_matrix(
    rows: list[dict[str, Any]],
    feature_names: tuple[str, ...],
) -> tuple[list[dict[str, Any]], CleaningReport]:
    """Validate and median-impute tabular feature rows for training."""
    report = CleaningReport(input_rows=len(rows))
    if not rows:
        return [], report

    # Compute column medians from finite values.
    medians: dict[str, float] = {}
    for name in feature_names:
        vals: list[float] = []
        for row in rows:
            v = row.get(name)
            try:
                f = float(v)  # type: ignore[arg-type]
                if math.isfinite(f):
                    vals.append(f)
            except (TypeError, ValueError):
                continue
        if vals:
            s = sorted(vals)
            mid = len(s) // 2
            medians[name] = s[mid] if len(s) % 2 else 0.5 * (s[mid - 1] + s[mid])
        else:
            medians[name] = 0.0

    cleaned: list[dict[str, Any]] = []
    for row in rows:
        out = dict(row)
        for name in feature_names:
            v = row.get(name)
            valid = False
            try:
                f = float(v)  # type: ignore[arg-type]
                valid = math.isfinite(f)
            except (TypeError, ValueError):
                f = 0.0
            if not valid:
                out[name] = medians[name]
                report.missing_values_imputed += 1
            else:
                out[name] = f
        cleaned.append(out)

    report.retained_rows = len(cleaned)
    return cleaned, report
