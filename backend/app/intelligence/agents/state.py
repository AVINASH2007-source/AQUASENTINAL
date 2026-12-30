"""Shared typed state passed across all VELLAMAI LangGraph agents."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentStepRecord(TypedDict):
    agent_name: str
    step_order: int
    attempt: int
    status: str  # completed | skipped | failed | retried | interrupted
    tool_calls: list[dict[str, Any]]
    output: dict[str, Any]
    error: str | None
    duration_ms: float
    executed_at: str


class WorkflowState(TypedDict, total=False):
    # Identifiers & inputs
    run_id: str
    thread_id: str
    case_id: str | None
    zone_id: str | None
    report_text: str
    report_lat: float | None
    report_lon: float | None
    report_people: int | None
    report_emergency: bool
    reported_at: str
    terrain_overrides: dict[str, float | None]

    # Agent outputs
    emergency_assessment: dict[str, Any]
    flood_intelligence: dict[str, Any]
    verification_result: dict[str, Any]
    geospatial_intelligence: dict[str, Any]
    resource_allocation: dict[str, Any]
    communication_plan: dict[str, Any]

    # Orchestrator control
    route_decision: str  # full_coordination | escalate_conflict | expired_archive | high_risk_priority
    priority_score: int
    priority_level: str  # Low | Moderate | High | Critical
    requires_human_approval: bool
    approval_reason: str | None
    human_decision: dict[str, Any] | None
    dispatched: bool
    dispatch_result: dict[str, Any] | None
    status: str  # running | awaiting_approval | approved | rejected | completed | failed
    final_summary: str

    # Observability & retries
    execution_log: list[AgentStepRecord]
    errors: list[dict[str, Any]]
    step_counter: int
    max_retries: int
