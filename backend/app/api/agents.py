"""FastAPI endpoints for VELLAMAI's 7-agent LangGraph orchestration system."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field

from app.api.contracts import Input
from app.api.security import audit, require
from app.intelligence.agents import orchestrator, specialists
from app.intelligence.agents.state import WorkflowState
from app.realtime.hub import hub

router = APIRouter(prefix="/agents", tags=["Multi-agent orchestration (LangGraph)"])


class WorkflowRequest(Input):
    case_id: str | None = None
    zone_id: str | None = None
    report_text: str | None = Field(default=None, max_length=2000)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    people: int | None = Field(default=None, ge=1, le=100000)
    emergency: bool = False
    reported_at: str | None = None
    elevation_m: float | None = Field(default=None, ge=-10, le=500)
    slope_pct: float | None = Field(default=None, ge=0, le=100)
    hist_flood_freq: float | None = Field(default=None, ge=0, le=1)
    max_retries: int = Field(default=2, ge=0, le=4)


class DecisionRequest(Input):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=1000)


class StandaloneAgentRequest(Input):
    report_text: str = Field(default="", max_length=2000)
    zone_id: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    people: int | None = Field(default=None, ge=1, le=100000)
    emergency: bool = False
    reported_at: str | None = None


@router.get("/catalog")
def catalog() -> dict[str, Any]:
    return {
        "framework": "LangGraph",
        "human_in_the_loop": True,
        "agents": orchestrator.AGENT_CATALOG,
        "graph_flow": [
            "orchestrator_intake",
            "emergency_assessment",
            "flood_intelligence",
            "verification",
            "geospatial (skipped if expired)",
            "resource_allocation (skipped if expired)",
            "orchestrator_review",
            "communication",
            "human_approval (LangGraph interrupt)",
            "execute_approved_action (only if approved)",
            "finalize",
        ],
    }


@router.post("/runs", status_code=201)
def create_run(body: WorkflowRequest, request: Request) -> dict[str, Any]:
    actor = require(request, "admin", "officer")
    db = request.app.state.db

    report_text = body.report_text or ""
    lat = body.lat
    lon = body.lon
    people = body.people
    emergency = body.emergency
    zone_id = body.zone_id
    reported_at = body.reported_at

    if body.case_id:
        with db.transaction() as q:
            case = q(
                "SELECT id,zone_id,description,lat,lon,people,emergency,created_at "
                "FROM cases WHERE id=:id",
                id=body.case_id,
            ).fetchone()
        if not case:
            raise HTTPException(404, "Case not found")
        report_text = report_text or case["description"]
        lat = lat if lat is not None else case["lat"]
        lon = lon if lon is not None else case["lon"]
        people = people if people is not None else case["people"]
        emergency = emergency or bool(case["emergency"])
        zone_id = zone_id or case["zone_id"]
        reported_at = reported_at or case["created_at"]

    if not report_text.strip():
        raise HTTPException(422, "Provide report_text or a valid case_id")

    initial: WorkflowState = {
        "case_id": body.case_id,
        "zone_id": zone_id,
        "report_text": report_text,
        "report_lat": lat,
        "report_lon": lon,
        "report_people": people,
        "report_emergency": emergency,
        "terrain_overrides": {
            "elevation_m": body.elevation_m,
            "slope_pct": body.slope_pct,
            "hist_flood_freq": body.hist_flood_freq,
        },
        "max_retries": body.max_retries,
    }
    if reported_at:
        initial["reported_at"] = reported_at

    state = orchestrator.start_workflow(db, initial, actor_id=actor["id"])
    with db.transaction() as q:
        audit(q, actor["id"], "agent.workflow.started", state["run_id"])
    return state


@router.get("/runs")
def list_runs(
    request: Request,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    require(request, "admin", "officer")
    with request.app.state.db.transaction() as q:
        rows = q(
            "SELECT id,thread_id,case_id,zone_id,status,priority_level,priority_score,"
            "requires_human_approval,approval_reason,decision_note,decided_by,decided_at,"
            "created_at,updated_at FROM agent_runs "
            "WHERE (:status='' OR status=:status) ORDER BY created_at DESC LIMIT :limit",
            status=status or "",
            limit=limit,
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    require(request, "admin", "officer")
    with request.app.state.db.transaction() as q:
        run = q("SELECT * FROM agent_runs WHERE id=:id", id=run_id).fetchone()
        if not run:
            raise HTTPException(404, "Workflow run not found")
        steps = [
            {
                "id": s["id"],
                "agent_name": s["agent_name"],
                "step_order": s["step_order"],
                "attempt": s["attempt"],
                "status": s["status"],
                "tool_calls": json.loads(s["tool_calls_json"]),
                "output": json.loads(s["output_json"]),
                "error": s["error"],
                "duration_ms": s["duration_ms"],
                "executed_at": s["executed_at"],
            }
            for s in q(
                "SELECT * FROM agent_steps WHERE run_id=:id ORDER BY step_order ASC, attempt ASC",
                id=run_id,
            ).fetchall()
        ]
    data = dict(run)
    data["state"] = json.loads(data.pop("state_json"))
    data["steps"] = steps
    return data


@router.post("/runs/{run_id}/decision")
def decide(run_id: str, body: DecisionRequest, request: Request) -> dict[str, Any]:
    actor = require(request, "admin", "officer")
    db = request.app.state.db
    try:
        final_state = orchestrator.resume_workflow(
            db,
            run_id,
            action=body.decision,
            note=body.note,
            actor_id=actor["id"],
        )
    except KeyError:
        raise HTTPException(404, "Workflow run not found") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None

    with db.transaction() as q:
        audit(q, actor["id"], f"agent.workflow.{body.decision}d", run_id)
    hub.publish_sync(
        "agent.decision",
        {"run_id": run_id, "decision": body.decision, "status": final_state.get("status")},
        channel="staff",
    )
    if body.decision == "approve":
        hub.publish_sync(
            "alert.published",
            {"title": f"Flood advisory ({final_state.get('priority_level', 'Alert')})", "run_id": run_id},
            channel="public",
        )
    return final_state


@router.post("/invoke/{agent_name}")
def invoke_single(agent_name: str, body: StandaloneAgentRequest, request: Request) -> dict[str, Any]:
    require(request, "admin", "officer")
    db = request.app.state.db
    state: WorkflowState = {
        "report_text": body.report_text,
        "zone_id": body.zone_id,
        "report_lat": body.lat,
        "report_lon": body.lon,
        "report_people": body.people,
        "report_emergency": body.emergency,
    }
    if body.reported_at:
        state["reported_at"] = body.reported_at

    if agent_name == "emergency_assessment":
        out, traces = specialists.run_emergency_assessment_agent(state)
    elif agent_name == "flood_intelligence":
        out, traces = specialists.run_flood_intelligence_agent(state, db)
    elif agent_name == "incident_verification":
        out, traces = specialists.run_verification_agent(state, db)
    elif agent_name == "geospatial_intelligence":
        out, traces = specialists.run_geospatial_intelligence_agent(state, db)
    elif agent_name == "resource_allocation":
        geo, _ = specialists.run_geospatial_intelligence_agent(state, db)
        emerg, _ = specialists.run_emergency_assessment_agent(state)
        state["geospatial_intelligence"] = geo
        state["emergency_assessment"] = emerg
        out, traces = specialists.run_resource_allocation_agent(state, db)
    elif agent_name == "communication_alert":
        emerg, _ = specialists.run_emergency_assessment_agent(state)
        state["emergency_assessment"] = emerg
        out, traces = specialists.run_communication_agent(state)
    else:
        raise HTTPException(404, f"Unknown agent '{agent_name}'")

    return {"agent": agent_name, "output": out, "tool_calls": traces}
