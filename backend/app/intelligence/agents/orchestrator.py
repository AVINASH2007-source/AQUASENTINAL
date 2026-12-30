"""Central Orchestrator Agent built with LangGraph StateGraph.

Features:
- Shared typed state across all 6 specialized agents + Central Orchestrator
- Conditional routing (expired -> archive, conflict/critical -> escalate)
- Per-node retry wrapper with error logging
- Human-in-the-loop (HITL) approval using LangGraph interrupt() + Command(resume=...)
- Persistent execution history and audit events in PostgreSQL/SQLite
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Callable
from uuid import uuid4

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.intelligence.agents import specialists
from app.intelligence.agents.state import AgentStepRecord, WorkflowState

# Process-local checkpointer for SQLite demo / tests; Postgres deployments use runtime.py.
_MEMORY_SAVER = MemorySaver()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _with_retry(
    agent_name: str,
    fn: Callable[[WorkflowState], tuple[dict[str, Any], list[dict[str, Any]]]],
    state_key: str,
) -> Callable[[WorkflowState], dict[str, Any]]:
    """Wrap a specialist agent node with retry logic and structured execution logging."""

    def node(state: WorkflowState) -> dict[str, Any]:
        max_retries = int(state.get("max_retries", 2))
        log: list[AgentStepRecord] = list(state.get("execution_log") or [])
        errors: list[dict[str, Any]] = list(state.get("errors") or [])
        step_order = int(state.get("step_counter", 0)) + 1

        last_err: str | None = None
        for attempt in range(1, max_retries + 2):
            t0 = time.monotonic()
            try:
                output, tool_calls = fn(state)
                duration = round((time.monotonic() - t0) * 1000, 2)
                log.append(
                    {
                        "agent_name": agent_name,
                        "step_order": step_order,
                        "attempt": attempt,
                        "status": "completed",
                        "tool_calls": tool_calls,
                        "output": output,
                        "error": None,
                        "duration_ms": duration,
                        "executed_at": _utc_now(),
                    }
                )
                return {
                    state_key: output,
                    "execution_log": log,
                    "errors": errors,
                    "step_counter": step_order,
                }
            except Exception as exc:  # noqa: BLE001
                last_err = f"{type(exc).__name__}: {exc}"
                duration = round((time.monotonic() - t0) * 1000, 2)
                is_final = attempt >= max_retries + 1
                log.append(
                    {
                        "agent_name": agent_name,
                        "step_order": step_order,
                        "attempt": attempt,
                        "status": "failed" if is_final else "retried",
                        "tool_calls": [],
                        "output": {},
                        "error": last_err,
                        "duration_ms": duration,
                        "executed_at": _utc_now(),
                    }
                )
                if not is_final:
                    continue
                errors.append({"agent_name": agent_name, "error": last_err, "at": _utc_now()})

        return {
            state_key: {"error": last_err, "status": "failed"},
            "execution_log": log,
            "errors": errors,
            "step_counter": step_order,
        }

    return node


def _orchestrator_intake(state: WorkflowState) -> dict[str, Any]:
    log: list[AgentStepRecord] = list(state.get("execution_log") or [])
    step_order = int(state.get("step_counter", 0)) + 1
    output = {
        "action": "workflow_started",
        "case_id": state.get("case_id"),
        "zone_id": state.get("zone_id"),
        "has_coordinates": state.get("report_lat") is not None and state.get("report_lon") is not None,
    }
    log.append(
        {
            "agent_name": "central_orchestrator",
            "step_order": step_order,
            "attempt": 1,
            "status": "completed",
            "tool_calls": [],
            "output": output,
            "error": None,
            "duration_ms": 0.1,
            "executed_at": _utc_now(),
        }
    )
    return {
        "status": "running",
        "execution_log": log,
        "step_counter": step_order,
    }


def _orchestrator_review(state: WorkflowState) -> dict[str, Any]:
    """Compute unified priority score, route decision, and HITL requirement."""
    emergency = state.get("emergency_assessment") or {}
    flood = state.get("flood_intelligence") or {}
    verif = state.get("verification_result") or {}

    emerg_score = int(emergency.get("urgency_score", 0))
    risk_bonus = {"Critical": 30, "High": 20, "Moderate": 10, "Low": 0}.get(flood.get("risk_band", ""), 0)
    verif_bonus = {"corroborated": 10, "partially_verified": 5, "conflicting_evidence": -5, "expired": -30}.get(
        verif.get("verification_status", ""), 0
    )
    priority_score = max(0, min(100, round(emerg_score * 0.75 + risk_bonus + verif_bonus)))

    if priority_score >= 75:
        priority_level = "Critical"
    elif priority_score >= 50:
        priority_level = "High"
    elif priority_score >= 25:
        priority_level = "Moderate"
    else:
        priority_level = "Low"

    v_status = verif.get("verification_status", "unverified")
    if v_status == "expired":
        route = "expired_archive"
        requires_approval = False
        reason = None
    elif v_status == "conflicting_evidence":
        route = "escalate_conflict"
        requires_approval = True
        reason = "Conflicting citizen report and environmental risk evidence requires officer review."
    elif priority_level in {"High", "Critical"} or flood.get("risk_band") in {"High", "Critical"}:
        route = "high_risk_priority"
        requires_approval = True
        reason = f"{priority_level} priority / {flood.get('risk_band', 'Unknown')} flood risk requires authorized officer approval before dispatch or public alert."
    else:
        route = "full_coordination"
        requires_approval = True
        reason = "All rescue assignments and public alerts require authorized officer approval."

    log: list[AgentStepRecord] = list(state.get("execution_log") or [])
    step_order = int(state.get("step_counter", 0)) + 1
    output = {
        "priority_score": priority_score,
        "priority_level": priority_level,
        "route_decision": route,
        "requires_human_approval": requires_approval,
        "approval_reason": reason,
    }
    log.append(
        {
            "agent_name": "central_orchestrator",
            "step_order": step_order,
            "attempt": 1,
            "status": "completed",
            "tool_calls": [],
            "output": output,
            "error": None,
            "duration_ms": 0.1,
            "executed_at": _utc_now(),
        }
    )
    return {
        "priority_score": priority_score,
        "priority_level": priority_level,
        "route_decision": route,
        "requires_human_approval": requires_approval,
        "approval_reason": reason,
        "execution_log": log,
        "step_counter": step_order,
    }


def _human_approval_node(state: WorkflowState) -> dict[str, Any]:
    """Pause graph execution using LangGraph interrupt() until an officer decides."""
    comm = state.get("communication_plan") or {}
    alloc = state.get("resource_allocation") or {}
    decision = interrupt(
        {
            "run_id": state.get("run_id"),
            "priority_level": state.get("priority_level"),
            "priority_score": state.get("priority_score"),
            "reason": state.get("approval_reason"),
            "recommended_team": alloc.get("recommended_team"),
            "recommended_resources": alloc.get("recommended_resources", []),
            "officer_summary": comm.get("officer_summary"),
            "citizen_alert_en": comm.get("citizen_alert_en"),
        }
    )
    action = str(decision.get("action", "reject")).lower() if isinstance(decision, dict) else "reject"
    return {
        "human_decision": decision if isinstance(decision, dict) else {"action": action},
        "status": "approved" if action == "approve" else "rejected",
    }


def _execute_approved_action(state: WorkflowState, db: Any) -> dict[str, Any]:
    """Persist approved notification / log outcome after explicit human approval."""
    decision = state.get("human_decision") or {}
    actor_id = decision.get("actor_id")
    comm = state.get("communication_plan") or {}
    flood = state.get("flood_intelligence") or {}
    alloc = state.get("resource_allocation") or {}
    zone_id = flood.get("zone_id")

    notification_id: str | None = None
    if comm.get("citizen_alert_en") and actor_id:
        notification_id = uuid4().hex
        with db.transaction() as q:
            q(
                "INSERT INTO notifications(id,zone_id,recipient_id,title,body,created_at,actor_id) "
                "VALUES(:id,:zone,NULL,:title,:body,:at,:actor)",
                id=notification_id,
                zone=zone_id,
                title=f"Flood advisory ({state.get('priority_level', 'Alert')})",
                body=f"{comm['citizen_alert_en']}\n\n{comm.get('citizen_alert_ta', '')}",
                at=_utc_now(),
                actor=actor_id,
            )

    dispatch_result = {
        "executed": True,
        "notification_id": notification_id,
        "approved_team": (alloc.get("recommended_team") or {}).get("team_name"),
        "note": "Alert published via authorized officer approval. Team allocation record requires explicit field confirmation.",
    }
    log: list[AgentStepRecord] = list(state.get("execution_log") or [])
    step_order = int(state.get("step_counter", 0)) + 1
    log.append(
        {
            "agent_name": "central_orchestrator",
            "step_order": step_order,
            "attempt": 1,
            "status": "completed",
            "tool_calls": [
                {
                    "tool": "publish_approved_notification",
                    "args": {"zone_id": zone_id},
                    "status": "ok" if notification_id else "skipped",
                    "duration_ms": 0.5,
                    "summary": f"notification_id={notification_id}",
                }
            ],
            "output": dispatch_result,
            "error": None,
            "duration_ms": 0.5,
            "executed_at": _utc_now(),
        }
    )
    return {
        "dispatched": True,
        "dispatch_result": dispatch_result,
        "status": "approved",
        "execution_log": log,
        "step_counter": step_order,
    }


def _finalize(state: WorkflowState) -> dict[str, Any]:
    comm = state.get("communication_plan") or {}
    decision = state.get("human_decision")
    if decision and decision.get("action") == "reject":
        final_status = "rejected"
        summary = f"Rejected by officer. {comm.get('officer_summary', '')}"
    elif state.get("dispatched"):
        final_status = "approved"
        summary = f"Approved & executed. {comm.get('officer_summary', '')}"
    elif state.get("route_decision") == "expired_archive":
        final_status = "completed"
        summary = f"Archived (expired report). {comm.get('officer_summary', '')}"
    else:
        final_status = "completed"
        summary = comm.get("officer_summary", "Workflow completed.")
    return {"status": final_status, "final_summary": summary}


def build_workflow_graph(db: Any) -> StateGraph:
    """Build the 7-agent LangGraph StateGraph."""
    builder = StateGraph(WorkflowState)

    builder.add_node("orchestrator_intake", _orchestrator_intake)
    builder.add_node(
        "emergency_assessment",
        _with_retry("emergency_assessment_agent", specialists.run_emergency_assessment_agent, "emergency_assessment"),
    )
    builder.add_node(
        "flood_intelligence",
        _with_retry("flood_intelligence_agent", lambda s: specialists.run_flood_intelligence_agent(s, db), "flood_intelligence"),
    )
    builder.add_node(
        "verification",
        _with_retry("incident_verification_agent", lambda s: specialists.run_verification_agent(s, db), "verification_result"),
    )
    builder.add_node(
        "geospatial",
        _with_retry("geospatial_intelligence_agent", lambda s: specialists.run_geospatial_intelligence_agent(s, db), "geospatial_intelligence"),
    )
    builder.add_node(
        "resource_allocation",
        _with_retry("resource_allocation_agent", lambda s: specialists.run_resource_allocation_agent(s, db), "resource_allocation"),
    )
    builder.add_node("orchestrator_review", _orchestrator_review)
    builder.add_node(
        "communication",
        _with_retry("communication_alert_agent", specialists.run_communication_agent, "communication_plan"),
    )
    builder.add_node("human_approval", _human_approval_node)
    builder.add_node("execute_approved_action", lambda s: _execute_approved_action(s, db))
    builder.add_node("finalize", _finalize)

    builder.add_edge(START, "orchestrator_intake")
    builder.add_edge("orchestrator_intake", "emergency_assessment")
    builder.add_edge("emergency_assessment", "flood_intelligence")
    builder.add_edge("flood_intelligence", "verification")

    def after_verification(state: WorkflowState) -> str:
        verif = state.get("verification_result") or {}
        if verif.get("verification_status") == "expired":
            return "orchestrator_review"
        return "geospatial"

    builder.add_conditional_edges(
        "verification",
        after_verification,
        {"orchestrator_review": "orchestrator_review", "geospatial": "geospatial"},
    )
    builder.add_edge("geospatial", "resource_allocation")
    builder.add_edge("resource_allocation", "orchestrator_review")
    builder.add_edge("orchestrator_review", "communication")

    def after_communication(state: WorkflowState) -> str:
        if state.get("requires_human_approval"):
            return "human_approval"
        return "finalize"

    builder.add_conditional_edges(
        "communication",
        after_communication,
        {"human_approval": "human_approval", "finalize": "finalize"},
    )

    def after_human_approval(state: WorkflowState) -> str:
        if state.get("status") == "approved":
            return "execute_approved_action"
        return "finalize"

    builder.add_conditional_edges(
        "human_approval",
        after_human_approval,
        {"execute_approved_action": "execute_approved_action", "finalize": "finalize"},
    )
    builder.add_edge("execute_approved_action", "finalize")
    builder.add_edge("finalize", END)

    return builder


def compile_in_memory(db: Any):
    return build_workflow_graph(db).compile(checkpointer=_MEMORY_SAVER)


def _persist_run_and_steps(db: Any, state: dict[str, Any], actor_id: str | None) -> None:
    run_id = state["run_id"]
    now_ts = _utc_now()
    with db.transaction() as q:
        exists = q("SELECT id FROM agent_runs WHERE id=:id", id=run_id).fetchone()
        if not exists:
            q(
                "INSERT INTO agent_runs(id,thread_id,case_id,zone_id,status,priority_level,"
                "priority_score,requires_human_approval,approval_reason,state_json,created_at,updated_at,actor_id) "
                "VALUES(:id,:thread_id,:case_id,:zone_id,:status,:priority_level,:priority_score,"
                ":req_approval,:reason,:state_json,:at,:at,:actor)",
                id=run_id,
                thread_id=state["thread_id"],
                case_id=state.get("case_id"),
                zone_id=(state.get("flood_intelligence") or {}).get("zone_id") or state.get("zone_id"),
                status=state.get("status", "running"),
                priority_level=state.get("priority_level", "Low"),
                priority_score=int(state.get("priority_score", 0)),
                req_approval=1 if state.get("requires_human_approval") else 0,
                reason=state.get("approval_reason"),
                state_json=json.dumps(state, default=str),
                at=now_ts,
                actor=actor_id,
            )
        else:
            decision = state.get("human_decision") or {}
            q(
                "UPDATE agent_runs SET status=:status, priority_level=:priority_level,"
                "priority_score=:priority_score, requires_human_approval=:req_approval,"
                "approval_reason=:reason, state_json=:state_json, decision_note=:note,"
                "decided_by=:decided_by, decided_at=:decided_at, updated_at=:at WHERE id=:id",
                id=run_id,
                status=state.get("status", "completed"),
                priority_level=state.get("priority_level", "Low"),
                priority_score=int(state.get("priority_score", 0)),
                req_approval=1 if state.get("requires_human_approval") else 0,
                reason=state.get("approval_reason"),
                state_json=json.dumps(state, default=str),
                note=decision.get("note"),
                decided_by=decision.get("actor_id"),
                decided_at=now_ts if decision else None,
                at=now_ts,
            )

        q("DELETE FROM agent_steps WHERE run_id=:run_id", run_id=run_id)
        for step in state.get("execution_log") or []:
            q(
                "INSERT INTO agent_steps(id,run_id,agent_name,step_order,attempt,status,"
                "tool_calls_json,output_json,error,duration_ms,executed_at) "
                "VALUES(:id,:run_id,:agent_name,:step_order,:attempt,:status,"
                ":tool_calls,:output,:error,:duration_ms,:executed_at)",
                id=uuid4().hex,
                run_id=run_id,
                agent_name=step["agent_name"],
                step_order=int(step["step_order"]),
                attempt=int(step["attempt"]),
                status=step["status"],
                tool_calls=json.dumps(step.get("tool_calls", []), default=str),
                output=json.dumps(step.get("output", {}), default=str),
                error=step.get("error"),
                duration_ms=float(step.get("duration_ms", 0.0)),
                executed_at=step.get("executed_at", now_ts),
            )


def start_workflow(
    db: Any,
    initial_input: WorkflowState,
    *,
    actor_id: str | None = None,
) -> dict[str, Any]:
    """Compile and invoke the 7-agent LangGraph workflow, stopping at HITL interrupt if needed."""
    run_id = uuid4().hex
    thread_id = f"vellamai-{run_id}"
    state_in: WorkflowState = {
        **initial_input,
        "run_id": run_id,
        "thread_id": thread_id,
        "execution_log": [],
        "errors": [],
        "step_counter": 0,
        "max_retries": int(initial_input.get("max_retries", 2)),
        "dispatched": False,
        "reported_at": initial_input.get("reported_at") or _utc_now(),
    }

    graph = compile_in_memory(db)
    config = {"configurable": {"thread_id": thread_id}}
    result = graph.invoke(state_in, config=config)

    # Check whether LangGraph paused at the human_approval interrupt().
    interrupted = "__interrupt__" in result
    final_state = dict(result)
    interrupt_payload: Any = None
    if interrupted:
        final_state["status"] = "awaiting_approval"
        interrupts = final_state.pop("__interrupt__", ())
        if interrupts:
            first = interrupts[0]
            interrupt_payload = getattr(first, "value", first)

    _persist_run_and_steps(db, final_state, actor_id)
    if interrupt_payload is not None:
        final_state["pending_approval"] = interrupt_payload
    return final_state


def resume_workflow(
    db: Any,
    run_id: str,
    *,
    action: str,
    note: str,
    actor_id: str,
) -> dict[str, Any]:
    """Resume a paused LangGraph workflow after explicit officer approve/reject decision."""
    with db.transaction() as q:
        row = q("SELECT thread_id, status FROM agent_runs WHERE id=:id", id=run_id).fetchone()
    if not row:
        raise KeyError("Workflow run not found")
    if row["status"] != "awaiting_approval":
        raise ValueError(f"Run is in state '{row['status']}', not 'awaiting_approval'")

    graph = compile_in_memory(db)
    config = {"configurable": {"thread_id": row["thread_id"]}}
    result = graph.invoke(
        Command(resume={"action": action, "note": note, "actor_id": actor_id, "decided_at": _utc_now()}),
        config=config,
    )
    final_state = dict(result)
    final_state.pop("__interrupt__", None)
    _persist_run_and_steps(db, final_state, actor_id)
    return final_state


AGENT_CATALOG: list[dict[str, Any]] = [
    {"name": "central_orchestrator", "role": "Central Orchestrator Agent", "description": "LangGraph StateGraph coordinator handling routing, retries, shared state, and HITL interrupts."},
    {"name": "flood_intelligence_agent", "role": "Flood Intelligence Agent", "description": "Calls zone observation queries and the ML flood prediction engine (Low/Moderate/High/Critical)."},
    {"name": "emergency_assessment_agent", "role": "Emergency Assessment Agent", "description": "Extracts structured incident details from English/Tamil citizen reports without guessing unknown fields."},
    {"name": "incident_verification_agent", "role": "Incident Verification Agent", "description": "Evaluates timestamp freshness, coordinates, nearby corroboration, and environmental consistency."},
    {"name": "geospatial_intelligence_agent", "role": "Geospatial Intelligence Agent", "description": "Ranks teams by haversine distance and checks High/Critical risk-zone corridor intersections."},
    {"name": "resource_allocation_agent", "role": "Resource Allocation Agent", "description": "Deterministic weighted constraint optimizer matching teams and unreserved inventory."},
    {"name": "communication_alert_agent", "role": "Communication and Alert Agent", "description": "Drafts English/Tamil citizen advisories, team briefings, and officer summaries pending approval."},
]
