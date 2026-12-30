"""FastAPI endpoints for VELLAMAI's ML flood prediction and risk assessment engine."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field

from app.api.contracts import Input
from app.api.environment import check_zone
from app.api.security import audit, require, uid
from app.intelligence import flood_engine
from app.realtime.hub import hub

router = APIRouter(prefix="/risk", tags=["Flood prediction & ML risk engine"])


class TerrainOverride(Input):
    elevation_m: float | None = Field(default=None, ge=-10, le=500)
    relative_elevation_m: float | None = Field(default=None, ge=-100, le=100)
    slope_pct: float | None = Field(default=None, ge=0, le=100)
    hist_flood_freq: float | None = Field(default=None, ge=0, le=1)
    baseline_water_level_cm: float | None = Field(default=None, gt=0, le=1000)


class WhatIfInput(Input):
    rain_1h_mm: float = Field(ge=0, le=400, default=0.0)
    rain_6h_mm: float = Field(ge=0, le=800, default=0.0)
    rain_24h_mm: float = Field(ge=0, le=1500, default=0.0)
    rain_72h_mm: float = Field(ge=0, le=2500, default=0.0)
    water_level_cm: float = Field(ge=0, le=1200, default=40.0)
    water_level_rate_cm_hr: float = Field(ge=-50, le=100, default=0.0)
    water_level_delta_6h_cm: float = Field(ge=-200, le=500, default=0.0)
    baseline_water_level_cm: float = Field(gt=0, le=1000, default=100.0)
    elevation_m: float = Field(ge=-10, le=500, default=8.0)
    relative_elevation_m: float = Field(ge=-100, le=100, default=-1.0)
    slope_pct: float = Field(ge=0, le=100, default=0.8)
    hist_flood_freq: float = Field(ge=0, le=1, default=0.5)
    monsoon_season: bool = True


def deserialize_assessment(row: Any) -> dict[str, Any]:
    data = dict(row)
    return {
        "id": data["id"],
        "zone_id": data["zone_id"],
        "model_version": data["model_version"],
        "model_name": data["model_name"],
        "data_provenance": data["data_provenance"],
        "is_validated": bool(data["is_validated"]),
        "is_synthetic_input": bool(data["is_synthetic_input"]),
        "risk_band": data["risk_band"],
        "risk_score": data["risk_score"],
        "confidence": data["confidence"],
        "probabilities": json.loads(data["probabilities_json"]),
        "top_drivers": json.loads(data["top_drivers_json"]),
        "rainfall_summary": json.loads(data["rainfall_summary_json"]),
        "water_trend": json.loads(data["water_trend_json"]),
        "terrain_summary": json.loads(data["terrain_summary_json"]),
        "input_completeness": data["input_completeness"],
        "warnings": json.loads(data["warnings_json"]),
        "assessed_at": data["assessed_at"],
    }


@router.get("/status")
def status():
    return flood_engine.model_status()


@router.get("/model-metrics")
def model_metrics():
    report = flood_engine.evaluation_report()
    if report is None:
        raise HTTPException(404, "No model evaluation report found. Run training pipeline first.")
    return report


@router.get("/assessments")
def list_assessments(
    request: Request,
    zone_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    with request.app.state.db.transaction() as q:
        rows = q(
            "SELECT id,zone_id,model_version,model_name,data_provenance,is_validated,"
            "is_synthetic_input,risk_band,risk_score,confidence,probabilities_json,"
            "top_drivers_json,rainfall_summary_json,water_trend_json,terrain_summary_json,"
            "input_completeness,warnings_json,assessed_at "
            "FROM risk_assessments WHERE (:zone='' OR zone_id=:zone) "
            "ORDER BY assessed_at DESC, id DESC LIMIT :limit",
            zone=zone_id or "",
            limit=limit,
        ).fetchall()
    return [deserialize_assessment(r) for r in rows]


def preferred_observations(rows):
    """Do not double-count overlapping demo rain and fetched model rain."""
    if any(r["kind"]=="rainfall" and r["source"]=="Open-Meteo weather model" for r in rows):
        return [r for r in rows if not(r["kind"]=="rainfall" and r["source"]=="DEMO-SIMULATED-EXERCISE")]
    return rows


@router.get("/zones/{zone_id}/analysis")
def zone_analysis(zone_id: str, request: Request):
    with request.app.state.db.transaction() as q:
        check_zone(q, zone_id)
        rows = [
            dict(r)
            for r in q(
                "SELECT zone_id,kind,value,unit,source,observed_at FROM observations "
                "WHERE zone_id=:zone ORDER BY observed_at DESC LIMIT 500",
                zone=zone_id,
            ).fetchall()
        ]
    rows = preferred_observations(rows)
    return {"zone_id": zone_id, **flood_engine.analyze_zone_timeseries(rows)}


@router.post("/assess/{zone_id}", status_code=201)
def assess_zone(zone_id: str, request: Request, body: TerrainOverride | None = None):
    actor = require(request, "admin", "officer")
    opts = body or TerrainOverride()
    with request.app.state.db.transaction() as q:
        zone = q("SELECT id,name FROM risk_zones WHERE id=:id", id=zone_id).fetchone()
        if not zone:
            raise HTTPException(404, "Zone not found")
        obs = [
            dict(r)
            for r in q(
                "SELECT zone_id,kind,value,unit,source,observed_at FROM observations "
                "WHERE zone_id=:zone ORDER BY observed_at DESC LIMIT 500",
                zone=zone_id,
            ).fetchall()
        ]

    try:
        result = flood_engine.assess_zone(
            zone_id=zone["id"],
            zone_name=zone["name"],
            raw_observations=preferred_observations(obs),
            elevation_m=opts.elevation_m,
            relative_elevation_m=opts.relative_elevation_m,
            slope_pct=opts.slope_pct,
            hist_flood_freq=opts.hist_flood_freq,
            baseline_water_level_cm=opts.baseline_water_level_cm,
        )
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from None

    record_id = uid()
    with request.app.state.db.transaction() as q:
        q(
            "INSERT INTO risk_assessments(id,zone_id,model_version,model_name,data_provenance,"
            "is_validated,is_synthetic_input,risk_band,risk_score,confidence,probabilities_json,"
            "top_drivers_json,rainfall_summary_json,water_trend_json,terrain_summary_json,"
            "input_completeness,warnings_json,assessed_at,actor_id) "
            "VALUES(:id,:zone_id,:model_version,:model_name,:data_provenance,"
            ":is_validated,:is_synthetic_input,:risk_band,:risk_score,:confidence,:probabilities_json,"
            ":top_drivers_json,:rainfall_summary_json,:water_trend_json,:terrain_summary_json,"
            ":input_completeness,:warnings_json,:assessed_at,:actor_id)",
            id=record_id,
            zone_id=result["zone_id"],
            model_version=result["model_version"],
            model_name=result["model_name"],
            data_provenance=result["data_provenance"],
            is_validated=0,
            is_synthetic_input=1 if result["is_synthetic_input"] else 0,
            risk_band=result["risk_band"],
            risk_score=result["risk_score"],
            confidence=result["confidence"],
            probabilities_json=json.dumps(result["probabilities"]),
            top_drivers_json=json.dumps(result["top_drivers"]),
            rainfall_summary_json=json.dumps(result["rainfall_summary"]),
            water_trend_json=json.dumps(result["water_trend"]),
            terrain_summary_json=json.dumps(result["terrain_summary"]),
            input_completeness=result["input_completeness"],
            warnings_json=json.dumps(result["warnings"]),
            assessed_at=result["assessed_at"],
            actor_id=actor["id"],
        )
        audit(q, actor["id"], "risk.assessed", record_id)

    hub.publish_sync(
        "risk.assessed",
        {"zone_id": result["zone_id"], "risk_band": result["risk_band"], "risk_score": result["risk_score"]},
        channel="public",
    )
    return {"id": record_id, **result}


@router.post("/predict")
def preview_predict(body: WhatIfInput):
    """Non-persisted interactive what-if preview. Always marked synthetic/unvalidated."""
    r1 = body.rain_1h_mm
    r6 = max(body.rain_6h_mm, r1)
    r24 = max(body.rain_24h_mm, r6)
    r72 = max(body.rain_72h_mm, r24)
    intensity_ratio = r1 / (r24 / 24.0 + 0.5)
    rain_accel = (r6 - max(0.0, r24 - r6) / 3.0) / 6.0
    awi = r24 * 0.72 + (r72 - r24) * 0.35
    wl_pct = body.water_level_cm / body.baseline_water_level_cm
    low_lying = 1.0 if (body.elevation_m <= 8.0 or body.relative_elevation_m <= -2.0) else (0.5 if body.elevation_m <= 14.0 else 0.0)

    features = {
        "rain_1h_mm": r1,
        "rain_6h_mm": r6,
        "rain_24h_mm": r24,
        "rain_72h_mm": r72,
        "rain_intensity_ratio": round(intensity_ratio, 3),
        "rain_acceleration": round(rain_accel, 3),
        "water_level_cm": body.water_level_cm,
        "water_level_rate_cm_hr": body.water_level_rate_cm_hr,
        "water_level_accel_cm_hr2": round(0.18 * rain_accel, 3),
        "water_level_delta_6h_cm": body.water_level_delta_6h_cm,
        "water_level_pct_of_baseline": round(wl_pct, 3),
        "elevation_m": body.elevation_m,
        "relative_elevation_m": body.relative_elevation_m,
        "slope_pct": body.slope_pct,
        "low_lying_indicator": low_lying,
        "hist_flood_freq": body.hist_flood_freq,
        "antecedent_wetness_index": round(awi, 2),
        "monsoon_season_flag": 1.0 if body.monsoon_season else 0.0,
    }

    rain_sev = "extreme" if (r24 >= 115 or r1 >= 50) else "heavy" if (r24 >= 64.5 or r1 >= 25) else "moderate" if (r24 >= 15.6 or r1 >= 7.5) else "light" if r24 > 0 else "none"
    wl_trend = "rapidly_rising" if body.water_level_rate_cm_hr >= 15 else "rising" if body.water_level_rate_cm_hr >= 3 else "falling" if body.water_level_rate_cm_hr <= -3 else "stable"

    try:
        result = flood_engine.assess_from_features(
            features,
            zone_id="what-if-preview",
            input_completeness=1.0,
            rainfall_summary={
                "rain_1h_mm": r1,
                "rain_6h_mm": r6,
                "rain_24h_mm": r24,
                "rain_72h_mm": r72,
                "rain_intensity_ratio": round(intensity_ratio, 3),
                "rain_acceleration": round(rain_accel, 3),
                "antecedent_wetness_index": round(awi, 2),
                "sample_count_24h": 0,
                "severity_label": rain_sev,
                "trend_label": "simulated_input",
            },
            water_trend={
                "current_cm": body.water_level_cm,
                "rate_cm_hr": body.water_level_rate_cm_hr,
                "acceleration_cm_hr2": round(0.18 * rain_accel, 3),
                "delta_6h_cm": body.water_level_delta_6h_cm,
                "pct_of_baseline": round(wl_pct, 3),
                "sample_count_12h": 0,
                "trend_label": wl_trend,
            },
            terrain_summary={
                "elevation_m": body.elevation_m,
                "relative_elevation_m": body.relative_elevation_m,
                "slope_pct": body.slope_pct,
                "low_lying_indicator": low_lying,
                "hist_flood_freq": body.hist_flood_freq,
                "source": "user_what_if",
            },
            warnings=["What-if preview only; NOT saved to zone records and NOT a real forecast."],
            data_provenance="user_what_if",
            is_synthetic_input=True,
        )
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from None

    return {"preview_only": True, **result}


@router.post("/sync-live-forecasts", status_code=201)
def sync_live_forecasts(request: Request):
    """Fetch real live hourly precipitation forecasts from Open-Meteo and persist to predictions."""
    actor = require(request, "admin", "officer")
    from datetime import datetime, timezone
    import httpx

    now_dt = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    issued_iso = now_dt.isoformat(timespec="seconds")

    with request.app.state.db.transaction() as q:
        zones = [
            dict(r)
            for r in q("SELECT id,name,south,west,north,east FROM risk_zones ORDER BY name LIMIT 50").fetchall()
        ]
    if not zones:
        raise HTTPException(404, "No risk zones configured")

    inserted_predictions = 0
    inserted_observations = 0
    synced_zones: list[dict[str, Any]] = []
    source_label = "Open-Meteo live forecast (prototype runoff index)"

    for z in zones:
        lat = round((float(z["south"]) + float(z["north"])) / 2.0, 4)
        lon = round((float(z["west"]) + float(z["east"])) / 2.0, 4)
        try:
            resp = httpx.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "hourly": "precipitation,precipitation_probability",
                    "forecast_days": 2,
                    "timezone": "UTC",
                },
                timeout=10.0,
            )
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(503, f"Live Open-Meteo provider unavailable for zone '{z['name']}'") from None

        hourly = data.get("hourly", {})
        times = hourly.get("time", [])
        precip = hourly.get("precipitation", [])
        probs = hourly.get("precipitation_probability", [])

        # Select upcoming 3-hour interval forecast steps (next ~18-24 hours).
        future_steps = []
        for ts_str, p_mm, prob in zip(times, precip, probs):
            try:
                step_dt = datetime.fromisoformat(str(ts_str)).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if step_dt <= now_dt:
                continue
            if (step_dt - now_dt).total_seconds() % 10800 != 0:
                continue
            val = float(p_mm or 0.0)
            prob_pct = int(prob or 0)
            future_steps.append((step_dt, val, prob_pct))
            if len(future_steps) >= 8:
                break

        with request.app.state.db.transaction() as q:
            # Record latest hourly observation if available.
            if precip:
                cur_rain = float(precip[0] or 0.0)
                obs_row = q(
                    "INSERT INTO observations(id,zone_id,kind,value,unit,source,observed_at,recorded_at,actor_id) "
                    "VALUES(:id,:zone,'rainfall',:val,'mm','Open-Meteo live API',:obs_at,:rec_at,:actor) "
                    "ON CONFLICT(zone_id,kind,source,observed_at) DO NOTHING RETURNING id",
                    id=uid(),
                    zone=z["id"],
                    val=cur_rain,
                    obs_at=issued_iso,
                    rec_at=issued_iso,
                    actor=actor["id"],
                ).fetchone()
                if obs_row:
                    inserted_observations += 1

            cum_rain = 0.0
            for step_dt, p_mm, prob_pct in future_steps:
                cum_rain += p_mm
                # Prototype runoff heuristic (NOT a calibrated hydraulic depth prediction).
                depth_cm = round(min(250.0, cum_rain * 1.4 + p_mm * 0.8), 1)
                band = "High" if (depth_cm >= 35 or p_mm >= 15) else ("Moderate" if (depth_cm >= 12 or p_mm >= 4) else "Low")
                uncertainty = (
                    f"Live Open-Meteo precipitation ({p_mm:.1f} mm/h, {prob_pct}% prob). "
                    "depth_cm is a prototype runoff heuristic, NOT a calibrated flood-depth forecast."
                )
                row = q(
                    "INSERT INTO predictions(id,zone_id,issued_at,valid_at,depth_cm,band,source,uncertainty,actor_id) "
                    "VALUES(:id,:zone,:issued,:valid,:depth,:band,:source,:unc,:actor) "
                    "ON CONFLICT(zone_id,source,issued_at,valid_at) DO NOTHING RETURNING id",
                    id=uid(),
                    zone=z["id"],
                    issued=issued_iso,
                    valid=step_dt.isoformat(timespec="seconds"),
                    depth=depth_cm,
                    band=band,
                    source=source_label,
                    unc=uncertainty,
                    actor=actor["id"],
                ).fetchone()
                if row:
                    inserted_predictions += 1

            audit(q, actor["id"], "forecast.live_synced", z["id"])

        synced_zones.append({"zone_id": z["id"], "name": z["name"], "steps": len(future_steps)})

    hub.publish_sync("risk.assessed", {"source": source_label, "zones": len(synced_zones)}, channel="public")
    return {
        "source": source_label,
        "issued_at": issued_iso,
        "zones_synced": len(synced_zones),
        "predictions_inserted": inserted_predictions,
        "observations_inserted": inserted_observations,
        "zones": synced_zones,
    }
