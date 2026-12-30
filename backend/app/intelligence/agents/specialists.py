"""The six specialized VELLAMAI agents.

Each agent performs structured, deterministic operations using actual backend
tools (database, geospatial geometry, ML flood prediction engine) and never
invents missing facts.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from app.geo import spatial
from app.intelligence.agents import tools
from app.intelligence.agents.state import WorkflowState

TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def run_emergency_assessment_agent(state: WorkflowState) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Agent 2: Emergency Assessment Agent.

    Extracts structured emergency details from English/Tamil citizen reports.
    Explicitly leaves missing fields unknown (None / 'unknown').
    """
    text = (state.get("report_text") or "").strip()
    low = text.lower()
    language = "ta" if TAMIL_RE.search(text) else "en"

    def has(*words: str) -> bool:
        return any(w in low for w in words)

    # People count: prefer explicit caller field, otherwise parse from text; never guess.
    explicit_people = state.get("report_people")
    count_match = re.search(
        r"\b(\d{1,4})\s*(?:people|persons|members|adults|family|பேர்|நபர்)",
        low,
    )
    people_count = explicit_people if explicit_people is not None else (int(count_match.group(1)) if count_match else None)

    vulnerable_groups: list[str] = []
    if has("elderly", "old", "grandmother", "grandfather", "senior", "வயதான", "பாட்டி", "தாத்தா"):
        vulnerable_groups.append("elderly")
    if has("child", "children", "baby", "infant", "kid", "குழந்தை", "கைக்குழந்தை"):
        vulnerable_groups.append("child_or_infant")
    if has("pregnant", "கர்ப்பிணி"):
        vulnerable_groups.append("pregnant")
    if has("disabled", "wheelchair", "bedridden", "paralysed", "paralyzed", "மாற்றுத்திறனாளி"):
        vulnerable_groups.append("mobility_impaired")
    if has("injured", "bleeding", "hurt", "காயம்"):
        vulnerable_groups.append("injured")

    needs_boat = has(
        "boat", "trapped", "surrounded", "submerged", "roof", "terrace",
        "first floor", "neck deep", "waist deep", "படகு", "சிக்கி", "தண்ணீர்",
    )
    medical_need = has(
        "medical", "medicine", "insulin", "oxygen", "dialysis", "doctor",
        "ambulance", "heart", "fever", "bleeding", "மருத்துவ", "ஆம்புலன்ஸ்",
    )
    immediate_danger = bool(state.get("report_emergency")) or has(
        "trapped", "drowning", "entering", "urgent", "help", "sos", "collapse",
        "electric", "snake", "உதவி", "அவசரம்", "சிக்கி", "வெள்ளம்",
    )

    if needs_boat and immediate_danger:
        incident_type = "water_rescue"
    elif medical_need:
        incident_type = "medical_emergency"
    elif has("food", "water", "drinking", "ration", "உணவு", "குடிநீர்"):
        incident_type = "relief_supply"
    elif has("water", "flood", "rain", "street", "house", "வெள்ளம்", "மழை", "தண்ணீர்"):
        incident_type = "residential_flooding"
    else:
        incident_type = "general_assistance"

    unknown_fields: list[str] = []
    if people_count is None:
        unknown_fields.append("people_affected")
    if state.get("report_lat") is None or state.get("report_lon") is None:
        unknown_fields.append("gps_coordinates")
    if not medical_need:
        unknown_fields.append("medical_requirement_unconfirmed")

    urgency_score = (
        (35 if immediate_danger else 10)
        + (20 if needs_boat else 0)
        + (20 if vulnerable_groups else 0)
        + (15 if medical_need else 0)
        + (min(10, (people_count or 0) * 2))
    )
    urgency_score = min(100, urgency_score)

    if urgency_score >= 75:
        urgency = "Critical"
    elif urgency_score >= 50:
        urgency = "High"
    elif urgency_score >= 25:
        urgency = "Moderate"
    else:
        urgency = "Low"

    output = {
        "incident_type": incident_type,
        "detected_language": language,
        "people_affected": people_count,
        "vulnerable_groups": vulnerable_groups,
        "needs_boat": needs_boat,
        "medical_requirement": "likely" if medical_need else "unknown",
        "immediate_danger": immediate_danger,
        "urgency_score": urgency_score,
        "urgency_level": urgency,
        "unknown_fields": unknown_fields,
        "extraction_method": "deterministic_bilingual_rules",
    }
    return output, [
        {
            "tool": "bilingual_incident_extractor",
            "args": {"language": language, "text_length": len(text)},
            "status": "ok",
            "duration_ms": 0.1,
            "summary": f"type={incident_type} urgency={urgency} ({urgency_score}) people={people_count}",
        }
    ]


def run_flood_intelligence_agent(
    state: WorkflowState,
    db: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Agent 1: Flood Intelligence Agent.

    Resolves the relevant zone, pulls real observations from the DB, and invokes
    VELLAMAI's ML flood prediction engine.
    """
    traces: list[dict[str, Any]] = []
    zone: dict[str, Any] | None = None

    zone_id = state.get("zone_id")
    lat = state.get("report_lat")
    lon = state.get("report_lon")

    if zone_id:
        zone, t = tools.tool_get_zone_info(db, zone_id)
        traces.append(t)
    elif lat is not None and lon is not None:
        zone, t = tools.tool_find_zone_for_point(db, lat, lon)
        traces.append(t)

    if not zone:
        return (
            {
                "zone_id": None,
                "zone_name": None,
                "risk_band": "Unknown",
                "risk_score": 0.0,
                "confidence": 0.0,
                "is_validated": False,
                "data_provenance": "no_matching_zone",
                "warnings": ["Location could not be matched to a configured risk zone."],
            },
            traces,
        )

    obs, t_obs = tools.tool_get_zone_observations(db, zone["id"])
    traces.append(t_obs)

    assessment, t_ml = tools.tool_run_flood_ml_model(
        zone_id=zone["id"],
        zone_name=zone["name"],
        observations=obs,
        terrain_overrides=state.get("terrain_overrides"),
    )
    traces.append(t_ml)

    output = {
        "zone_id": zone["id"],
        "zone_name": zone["name"],
        "observation_count": len(obs),
        "risk_band": assessment.get("risk_band", "Unknown"),
        "risk_score": assessment.get("risk_score", 0.0),
        "confidence": assessment.get("confidence", 0.0),
        "probabilities": assessment.get("probabilities", {}),
        "rainfall_summary": assessment.get("rainfall_summary"),
        "water_trend": assessment.get("water_trend"),
        "top_drivers": assessment.get("top_drivers", []),
        "input_completeness": assessment.get("input_completeness", 0.0),
        "data_provenance": assessment.get("data_provenance", "unknown"),
        "is_validated": False,
        "warnings": assessment.get("warnings", []),
    }
    return output, traces


def run_verification_agent(
    state: WorkflowState,
    db: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Agent 5: Incident Verification Agent.

    Checks timestamp freshness, coordinates, nearby corroborating citizen reports,
    and alignment with Flood Intelligence evidence.
    """
    traces: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    now_dt = datetime.now(timezone.utc)

    reported_dt = _parse_iso(state.get("reported_at"))
    age_hours = (now_dt - reported_dt).total_seconds() / 3600.0 if reported_dt else 0.0

    is_expired = age_hours > 24.0
    is_stale = 6.0 < age_hours <= 24.0
    checks.append(
        {
            "check": "timestamp_freshness",
            "status": "expired" if is_expired else ("stale" if is_stale else "fresh"),
            "detail": f"report age {age_hours:.1f}h",
        }
    )

    lat = state.get("report_lat")
    lon = state.get("report_lon")
    has_coords = lat is not None and lon is not None
    checks.append(
        {
            "check": "location_completeness",
            "status": "pass" if has_coords else "missing",
            "detail": f"{lat:.4f}, {lon:.4f}" if (lat is not None and lon is not None) else "no GPS coordinates provided",
        }
    )

    nearby_count = 0
    if lat is not None and lon is not None:
        nearby, t_near = tools.tool_get_nearby_reports(
            db,
            lat,
            lon,
            exclude_case_id=state.get("case_id"),
            radius_m=1500.0,
        )
        traces.append(t_near)
        nearby_count = len(nearby)
        checks.append(
            {
                "check": "nearby_corroboration",
                "status": "corroborating" if nearby_count > 0 else "none",
                "detail": f"{nearby_count} other active report(s) within 1.5 km",
            }
        )

    flood = state.get("flood_intelligence") or {}
    emergency = state.get("emergency_assessment") or {}
    risk_band = flood.get("risk_band", "Unknown")
    env_supports = risk_band in {"Moderate", "High", "Critical"}
    conflicting = (
        emergency.get("needs_boat") is True
        and flood.get("observation_count", 0) >= 4
        and risk_band == "Low"
        and flood.get("confidence", 0.0) >= 0.70
    )
    checks.append(
        {
            "check": "environmental_alignment",
            "status": "conflict" if conflicting else ("supporting" if env_supports else "inconclusive"),
            "detail": f"zone ML risk={risk_band} (obs={flood.get('observation_count', 0)})",
        }
    )

    if is_expired:
        status = "expired"
        confidence = 0.20
    elif conflicting and nearby_count == 0:
        status = "conflicting_evidence"
        confidence = 0.35
    elif nearby_count >= 1 and env_supports and has_coords:
        status = "corroborated"
        confidence = 0.85
    elif has_coords and (env_supports or nearby_count >= 1):
        status = "partially_verified"
        confidence = 0.62
    else:
        status = "unverified"
        confidence = 0.38

    output = {
        "verification_status": status,
        "evidence_confidence": confidence,
        "report_age_hours": round(age_hours, 2),
        "nearby_corroborating_reports": nearby_count,
        "environmental_conflict": conflicting,
        "checks": checks,
    }
    return output, traces


def run_geospatial_intelligence_agent(
    state: WorkflowState,
    db: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Agent 3: Geospatial Intelligence Agent.

    Ranks active rescue teams by haversine distance and checks whether straight-line
    corridors intersect zones flagged High/Critical by the ML flood engine.
    """
    traces: list[dict[str, Any]] = []
    lat = state.get("report_lat")
    lon = state.get("report_lon")

    teams, t_teams = tools.tool_get_teams_and_availability(db)
    traces.append(t_teams)
    risk_zones, t_zones = tools.tool_get_high_risk_zones(db)
    traces.append(t_zones)

    candidates: list[dict[str, Any]] = []
    for team in teams:
        dist_m: float | None = None
        eta_min: int | None = None
        intersected: list[str] = []
        if (
            lat is not None
            and lon is not None
            and team.get("lat") is not None
            and team.get("lon") is not None
        ):
            dist_m = round(spatial.distance_m(lat, lon, float(team["lat"]), float(team["lon"])))
            # Conservative urban flood travel speed assumption: 18 km/h (300 m/min).
            eta_min = max(5, round(dist_m / 300.0))
            for rz in risk_zones:
                if spatial.segment_hits((team["lon"], team["lat"]), (lon, lat), rz):
                    intersected.append(rz["name"])
        candidates.append(
            {
                "team_id": team["id"],
                "team_name": team["name"],
                "has_boat": bool(team["has_boat"]),
                "available": bool(team["available"]),
                "distance_m": dist_m,
                "estimated_eta_min": eta_min,
                "high_risk_zone_intersections": intersected,
                "route_safety_status": "avoid_known_high_risk" if intersected else "unverified_corridor",
            }
        )

    candidates.sort(key=lambda c: (not c["available"], c["distance_m"] if c["distance_m"] is not None else 10**9))

    output = {
        "incident_coordinates": {"lat": lat, "lon": lon} if (lat is not None and lon is not None) else None,
        "high_risk_zones_count": len(risk_zones),
        "candidate_teams": candidates[:10],
        "routing_warning": (
            "Straight-line proximity and zone-intersection screening only. Actual road passability, "
            "closures, and flood depth must be verified before dispatch."
        ),
    }
    return output, traces


def run_resource_allocation_agent(
    state: WorkflowState,
    db: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Agent 4: Resource Allocation Agent.

    Deterministic weighted constraint-based optimizer matching available teams
    and unreserved inventory to the incident without LLM guesswork.
    """
    traces: list[dict[str, Any]] = []
    resources, t_res = tools.tool_get_available_resources(db)
    traces.append(t_res)

    emergency = state.get("emergency_assessment") or {}
    geo = state.get("geospatial_intelligence") or {}
    flood = state.get("flood_intelligence") or {}

    needs_boat = bool(emergency.get("needs_boat"))
    medical_needed = emergency.get("medical_requirement") == "likely"
    candidates = geo.get("candidate_teams") or []

    scored: list[dict[str, Any]] = []
    unmet_constraints: list[str] = []

    for c in candidates:
        if not c["available"]:
            continue
        if needs_boat and not c["has_boat"]:
            continue
        dist = c["distance_m"]
        dist_score = max(0.0, 40.0 - (dist / 500.0)) if dist is not None else 15.0
        boat_score = 25.0 if (needs_boat and c["has_boat"]) else (10.0 if c["has_boat"] else 0.0)
        corridor_penalty = -12.0 * len(c["high_risk_zone_intersections"])
        risk_bonus = 10.0 if flood.get("risk_band") in {"High", "Critical"} else 0.0
        total = round(max(0.0, dist_score + boat_score + corridor_penalty + risk_bonus + 20.0), 2)
        scored.append(
            {
                **c,
                "allocation_score": total,
                "score_breakdown": {
                    "availability": 20.0,
                    "proximity": round(dist_score, 2),
                    "boat_match": boat_score,
                    "corridor_penalty": corridor_penalty,
                    "risk_priority": risk_bonus,
                },
            }
        )

    scored.sort(key=lambda item: item["allocation_score"], reverse=True)
    recommended_team = scored[0] if scored else None
    if not recommended_team:
        unmet_constraints.append(
            "No available boat-equipped rescue team found."
            if needs_boat
            else "No available active rescue team found."
        )

    # Match unreserved resources heuristically by name keywords.
    recommended_resources: list[dict[str, Any]] = []
    people = emergency.get("people_affected") or 1
    for res in resources:
        rname = str(res["name"]).lower()
        avail = int(res["available"])
        qty = 0
        reason = ""
        if needs_boat and "boat" in rname:
            qty, reason = min(1, avail), "water rescue boat requirement"
        elif medical_needed and any(k in rname for k in ("med", "first aid", "oxygen", "kit")):
            qty, reason = min(1, avail), "medical assistance requirement"
        elif any(k in rname for k in ("life jacket", "vest", "jacket")):
            qty, reason = min(max(1, people), avail), "water safety gear"
        elif any(k in rname for k in ("water", "food", "ration")):
            qty, reason = min(max(1, people), avail), "emergency relief supply"
        if qty > 0:
            recommended_resources.append(
                {
                    "resource_id": res["id"],
                    "name": res["name"],
                    "quantity": qty,
                    "available_before": avail,
                    "reason": reason,
                }
            )

    output = {
        "method": "deterministic_weighted_constraint_optimizer",
        "recommended_team": recommended_team,
        "alternative_teams": scored[1:4],
        "recommended_resources": recommended_resources,
        "unmet_constraints": unmet_constraints,
    }
    traces.append(
        {
            "tool": "weighted_team_resource_optimizer",
            "args": {"needs_boat": needs_boat, "medical": medical_needed, "candidates": len(candidates)},
            "status": "ok" if recommended_team else "unmet_constraints",
            "duration_ms": 0.2,
            "summary": (
                f"recommended '{recommended_team['team_name']}' (score {recommended_team['allocation_score']})"
                if recommended_team
                else "no eligible team available"
            ),
        }
    )
    return output, traces


def run_communication_agent(state: WorkflowState) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Agent 6: Communication and Alert Agent.

    Drafts structured citizen warnings (English + Tamil), rescue team dispatch
    briefing, and officer situation summary. Never sends live alerts directly.
    """
    emergency = state.get("emergency_assessment") or {}
    flood = state.get("flood_intelligence") or {}
    verif = state.get("verification_result") or {}
    alloc = state.get("resource_allocation") or {}
    rec_team = alloc.get("recommended_team")

    zone_name = flood.get("zone_name") or "the reported area"
    risk_band = flood.get("risk_band", "Unknown")
    priority_level = state.get("priority_level", "Moderate")
    v_status = verif.get("verification_status", "unverified")

    citizen_en = (
        f"Flood advisory ({risk_band} risk) for {zone_name}. Avoid flooded roads and "
        "follow instructions from authorized emergency personnel. Wait for confirmed updates."
    )
    citizen_ta = (
        f"{zone_name} பகுதியில் வெள்ள எச்சரிக்கை ({risk_band}). "
        "வெள்ளம் சூழ்ந்த சாலைகளைத் தவிர்க்கவும். அதிகாரப்பூர்வ மீட்புக் குழுவினரின் "
        "அறிவுறுத்தல்களைப் பின்பற்றவும்."
    )
    team_brief = (
        f"[{priority_level}] {emergency.get('incident_type', 'incident')} in {zone_name}. "
        f"People: {emergency.get('people_affected') or 'unknown'}. "
        f"Boat required: {emergency.get('needs_boat', False)}. "
        f"Verification: {v_status}. Verify road passability before entering high-risk zones."
    )
    officer_summary = (
        f"Incident priority {priority_level} (score {state.get('priority_score', 0)}/100) | "
        f"Flood ML risk: {risk_band} (unvalidated prototype) | Verification: {v_status} | "
        f"Recommended team: {rec_team['team_name'] if rec_team else 'none available'}."
    )

    requires_approval = v_status != "expired"
    output = {
        "citizen_alert_en": citizen_en,
        "citizen_alert_ta": citizen_ta,
        "rescue_team_brief": team_brief,
        "officer_summary": officer_summary,
        "requires_human_approval": requires_approval,
        "approval_scope": "public_alert_and_team_dispatch" if requires_approval else "archive_only",
        "draft_only": True,
    }
    return output, [
        {
            "tool": "alert_template_composer",
            "args": {"zone": zone_name, "priority": priority_level, "verification": v_status},
            "status": "ok",
            "duration_ms": 0.1,
            "summary": f"drafted EN/TA citizen alert and team brief (approval_required={requires_approval})",
        }
    ]
