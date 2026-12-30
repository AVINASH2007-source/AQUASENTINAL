"""Deterministic backend tool-calling layer for VELLAMAI agents.

Every tool performs real operations against the configured database, geospatial
utilities, and ML flood prediction engine, returning both the result and a
structured trace entry for agent auditability.
"""

from __future__ import annotations

import time
from typing import Any

from app.geo import spatial
from app.intelligence import flood_engine


def _trace(name: str, args: dict[str, Any], started: float, status: str, summary: str) -> dict[str, Any]:
    return {
        "tool": name,
        "args": args,
        "status": status,
        "duration_ms": round((time.monotonic() - started) * 1000, 2),
        "summary": summary,
    }


def tool_get_zone_info(db: Any, zone_id: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    t0 = time.monotonic()
    with db.transaction() as q:
        row = q(
            "SELECT id,name,south,west,north,east FROM risk_zones WHERE id=:id",
            id=zone_id,
        ).fetchone()
    result = dict(row) if row else None
    msg = f"found zone '{result['name']}'" if result else "zone not found"
    return result, _trace("get_zone_info", {"zone_id": zone_id}, t0, "ok" if result else "miss", msg)


def tool_find_zone_for_point(db: Any, lat: float, lon: float) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    t0 = time.monotonic()
    with db.transaction() as q:
        rows = [
            dict(r)
            for r in q(
                "SELECT id,name,south,west,north,east FROM risk_zones "
                "WHERE south<=:lat AND north>=:lat AND west<=:lon AND east>=:lon LIMIT 5",
                lat=lat,
                lon=lon,
            ).fetchall()
        ]
    if len(rows) == 1:
        return rows[0], _trace(
            "find_zone_for_point",
            {"lat": lat, "lon": lon},
            t0,
            "ok",
            f"matched zone '{rows[0]['name']}'",
        )
    if len(rows) > 1:
        return rows[0], _trace(
            "find_zone_for_point",
            {"lat": lat, "lon": lon},
            t0,
            "ambiguous",
            f"{len(rows)} overlapping zones; selected '{rows[0]['name']}' for screening",
        )
    return None, _trace("find_zone_for_point", {"lat": lat, "lon": lon}, t0, "miss", "point outside configured zones")


def tool_get_zone_observations(db: Any, zone_id: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.monotonic()
    with db.transaction() as q:
        rows = [
            dict(r)
            for r in q(
                "SELECT zone_id,kind,value,unit,source,observed_at FROM observations "
                "WHERE zone_id=:zone ORDER BY observed_at ASC LIMIT 500",
                zone=zone_id,
            ).fetchall()
        ]
    return rows, _trace(
        "get_zone_observations",
        {"zone_id": zone_id},
        t0,
        "ok",
        f"loaded {len(rows)} observation(s)",
    )


def tool_run_flood_ml_model(
    zone_id: str,
    zone_name: str,
    observations: list[dict[str, Any]],
    terrain_overrides: dict[str, float | None] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    t0 = time.monotonic()
    ov = terrain_overrides or {}
    try:
        result = flood_engine.assess_zone(
            zone_id=zone_id,
            zone_name=zone_name,
            raw_observations=observations,
            elevation_m=ov.get("elevation_m"),
            relative_elevation_m=ov.get("relative_elevation_m"),
            slope_pct=ov.get("slope_pct"),
            hist_flood_freq=ov.get("hist_flood_freq"),
            baseline_water_level_cm=ov.get("baseline_water_level_cm"),
        )
        return result, _trace(
            "run_flood_ml_model",
            {"zone_id": zone_id, "obs_count": len(observations)},
            t0,
            "ok",
            f"ML risk={result['risk_band']} score={result['risk_score']:.2f} conf={result['confidence']:.2f}",
        )
    except RuntimeError as exc:
        return (
            {
                "available": False,
                "risk_band": "Unknown",
                "risk_score": 0.0,
                "confidence": 0.0,
                "warnings": [str(exc)],
            },
            _trace("run_flood_ml_model", {"zone_id": zone_id}, t0, "error", str(exc)),
        )


def tool_get_nearby_reports(
    db: Any,
    lat: float,
    lon: float,
    *,
    exclude_case_id: str | None = None,
    radius_m: float = 1500.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.monotonic()
    with db.transaction() as q:
        rows = [
            dict(r)
            for r in q(
                "SELECT id,description,lat,lon,people,emergency,state,created_at FROM cases "
                "WHERE lat IS NOT NULL AND lon IS NOT NULL AND state NOT IN ('closed') LIMIT 300"
            ).fetchall()
        ]
    nearby: list[dict[str, Any]] = []
    for row in rows:
        if exclude_case_id and row["id"] == exclude_case_id:
            continue
        dist = spatial.distance_m(lat, lon, float(row["lat"]), float(row["lon"]))
        if dist <= radius_m:
            row["distance_m"] = round(dist, 1)
            nearby.append(row)
    nearby.sort(key=lambda r: r["distance_m"])
    return nearby, _trace(
        "get_nearby_reports",
        {"lat": lat, "lon": lon, "radius_m": radius_m},
        t0,
        "ok",
        f"found {len(nearby)} nearby report(s) within {int(radius_m)} m",
    )


def tool_get_teams_and_availability(db: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.monotonic()
    with db.transaction() as q:
        rows = [
            dict(r)
            for r in q(
                "SELECT t.id,t.name,t.lat,t.lon,t.has_boat,t.active, "
                "CASE WHEN EXISTS(SELECT 1 FROM allocations a WHERE a.team_id=t.id AND a.state<>'completed') "
                "THEN 0 ELSE 1 END AS available "
                "FROM rescue_teams t WHERE t.active=1 ORDER BY t.name LIMIT 200"
            ).fetchall()
        ]
    return rows, _trace(
        "get_teams_and_availability",
        {},
        t0,
        "ok",
        f"loaded {len(rows)} active team(s), {sum(r['available'] for r in rows)} available",
    )


def tool_get_available_resources(db: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.monotonic()
    with db.transaction() as q:
        rows = [
            dict(r)
            for r in q(
                "SELECT id,name,quantity,reserved,(quantity - reserved) AS available "
                "FROM resources WHERE (quantity - reserved) > 0 ORDER BY name LIMIT 200"
            ).fetchall()
        ]
    return rows, _trace(
        "get_available_resources",
        {},
        t0,
        "ok",
        f"loaded {len(rows)} resource type(s) with unreserved stock",
    )


def tool_get_high_risk_zones(db: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    t0 = time.monotonic()
    with db.transaction() as q:
        rows = [
            dict(r)
            for r in q(
                "SELECT z.id,z.name,z.south,z.west,z.north,z.east,"
                "(SELECT ra.risk_band FROM risk_assessments ra WHERE ra.zone_id=z.id "
                "ORDER BY ra.assessed_at DESC, ra.id DESC LIMIT 1) AS ml_band "
                "FROM risk_zones z LIMIT 500"
            ).fetchall()
        ]
    flagged = [r for r in rows if r.get("ml_band") in {"High", "Critical"}]
    return flagged, _trace(
        "get_high_risk_zones",
        {},
        t0,
        "ok",
        f"{len(flagged)} zone(s) flagged High/Critical by ML risk engine",
    )
