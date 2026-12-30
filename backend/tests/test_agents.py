"""Tests for VELLAMAI's 7-agent LangGraph multi-agent orchestration system."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.intelligence.agents import orchestrator, specialists
from app.intelligence.agents.state import WorkflowState
from app.main import create_app

HDR = {"X-Vellamai-Request": "1"}


def _make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(mode="demo", demo_file=tmp_path / "agents_test.db")))


def _login_officer(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "cmd@test.local", "name": "Cmd Officer", "password": "strongpassword123"},
        headers=HDR,
    )
    assert reg.status_code == 201, reg.text
    with client.app.state.db.transaction() as q:
        q("UPDATE accounts SET role='officer' WHERE email='cmd@test.local'")
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "cmd@test.local", "password": "strongpassword123"},
        headers=HDR,
    )
    assert login.status_code == 200, login.text


def _seed_scenario(client: TestClient) -> dict[str, str]:
    z = client.post(
        "/api/v1/risk-zones",
        json={"name": "Velachery Zone", "south": 12.96, "west": 80.20, "north": 12.99, "east": 80.24},
        headers=HDR,
    )
    assert z.status_code == 201, z.text
    zone_id = z.json()["id"]

    now_dt = datetime.now(timezone.utc).replace(microsecond=0)
    for h in range(4):
        ts = (now_dt - timedelta(hours=h)).isoformat()
        client.post(
            "/api/v1/observations",
            json={"zone_id": zone_id, "kind": "rainfall", "value": 30.0, "source": "g1", "observed_at": ts},
            headers=HDR,
        )
        client.post(
            "/api/v1/observations",
            json={"zone_id": zone_id, "kind": "water_level", "value": 165.0 - h * 10.0, "source": "w1", "observed_at": ts},
            headers=HDR,
        )

    boat_team = client.post(
        "/api/v1/teams",
        json={"name": "Alpha Boat Team", "has_boat": True, "lat": 12.975, "lon": 80.22},
        headers=HDR,
    )
    assert boat_team.status_code == 201, boat_team.text

    road_team = client.post(
        "/api/v1/teams",
        json={"name": "Bravo Road Team", "has_boat": False, "lat": 12.976, "lon": 80.221},
        headers=HDR,
    )
    assert road_team.status_code == 201, road_team.text

    client.post("/api/v1/resources", json={"name": "Rescue Boat", "quantity": 3}, headers=HDR)
    client.post("/api/v1/resources", json={"name": "Life Jackets", "quantity": 20}, headers=HDR)
    client.post("/api/v1/resources", json={"name": "First Aid Medical Kit", "quantity": 10}, headers=HDR)

    # Another nearby citizen report to verify corroboration logic.
    rep = client.post(
        "/api/v1/reports",
        json={
            "client_id": "nearby-corroboration-001",
            "text": "Water entering homes on Velachery main road",
            "lat": 12.974,
            "lon": 80.219,
            "people": 2,
            "emergency": True,
        },
        headers=HDR,
    )
    assert rep.status_code == 201, rep.text
    rep_data = rep.json()
    return {"zone_id": zone_id, "boat_team_id": boat_team.json()["id"], "case_id": rep_data.get("id") or rep_data.get("case_id", "")}


def test_emergency_assessment_agent_bilingual_and_no_guessing() -> None:
    ta_out, _ = specialists.run_emergency_assessment_agent(
        {"report_text": "எங்கள் தெருவில் 4 பேர் சிக்கியுள்ளனர். வயதானவர் இருக்கிறார். உதவி வேண்டும்."}
    )
    assert ta_out["detected_language"] == "ta"
    assert ta_out["people_affected"] == 4
    assert "elderly" in ta_out["vulnerable_groups"]
    assert ta_out["needs_boat"] is True
    assert ta_out["immediate_danger"] is True
    assert "gps_coordinates" in ta_out["unknown_fields"]

    vague_out, _ = specialists.run_emergency_assessment_agent({"report_text": "Water on road."})
    assert vague_out["people_affected"] is None
    assert "people_affected" in vague_out["unknown_fields"]


def test_retry_wrapper_recovers_and_records_errors() -> None:
    calls = {"n": 0}

    def flaky(_state: WorkflowState):
        calls["n"] += 1
        if calls["n"] < 2:
            raise RuntimeError("transient sensor timeout")
        return {"ok": True}, []

    node = orchestrator._with_retry("flaky_agent", flaky, "flood_intelligence")
    res = node({"max_retries": 2, "execution_log": [], "errors": [], "step_counter": 0})
    assert res["flood_intelligence"] == {"ok": True}
    assert [s["status"] for s in res["execution_log"]] == ["retried", "completed"]
    assert res["errors"] == []

    def always_fail(_state: WorkflowState):
        raise ValueError("permanent failure")

    fail_node = orchestrator._with_retry("broken_agent", always_fail, "flood_intelligence")
    fres = fail_node({"max_retries": 1, "execution_log": [], "errors": [], "step_counter": 0})
    assert [s["status"] for s in fres["execution_log"]] == ["retried", "failed"]
    assert len(fres["errors"]) == 1


def test_full_langgraph_workflow_hitl_approve_and_reject(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Catalog is public.
        cat = client.get("/api/v1/agents/catalog")
        assert cat.status_code == 200
        assert len(cat.json()["agents"]) == 7

        # Protected endpoints reject anonymous calls.
        assert client.get("/api/v1/agents/runs").status_code == 401

        _login_officer(client)
        seed = _seed_scenario(client)

        # Standalone agent invocation endpoint.
        inv = client.post(
            "/api/v1/agents/invoke/emergency_assessment",
            json={"report_text": "3 people trapped, grandmother needs insulin, send boat"},
            headers=HDR,
        )
        assert inv.status_code == 200, inv.text
        assert inv.json()["output"]["needs_boat"] is True
        assert inv.json()["output"]["medical_requirement"] == "likely"

        # 1. Start full workflow -> must pause at HITL interrupt().
        run_resp = client.post(
            "/api/v1/agents/runs",
            json={
                "report_text": "4 people trapped in house, elderly grandmother needs help and medical kit, send boat",
                "lat": 12.9745,
                "lon": 80.2195,
                "emergency": True,
                "elevation_m": 4.2,
                "slope_pct": 0.4,
                "hist_flood_freq": 0.85,
            },
            headers=HDR,
        )
        assert run_resp.status_code == 201, run_resp.text
        run = run_resp.json()
        run_id = run["run_id"]
        assert run["status"] == "awaiting_approval"
        assert run["requires_human_approval"] is True
        assert run["verification_result"]["verification_status"] == "corroborated"
        # Deterministic optimizer must pick boat team over closer road team.
        assert run["resource_allocation"]["recommended_team"]["team_name"] == "Alpha Boat Team"
        assert len(run["resource_allocation"]["recommended_resources"]) >= 1
        assert "pending_approval" in run

        # Verify DB persistence of run and all steps.
        detail = client.get(f"/api/v1/agents/runs/{run_id}")
        assert detail.status_code == 200
        step_names = [s["agent_name"] for s in detail.json()["steps"]]
        for expected in (
            "central_orchestrator",
            "emergency_assessment_agent",
            "flood_intelligence_agent",
            "incident_verification_agent",
            "geospatial_intelligence_agent",
            "resource_allocation_agent",
            "communication_alert_agent",
        ):
            assert expected in step_names

        # Approve paused workflow -> publishes approved notification.
        approve = client.post(
            f"/api/v1/agents/runs/{run_id}/decision",
            json={"decision": "approve", "note": "Verified with field control"},
            headers=HDR,
        )
        assert approve.status_code == 200, approve.text
        approved_data = approve.json()
        assert approved_data["status"] == "approved"
        assert approved_data["dispatched"] is True
        assert approved_data["dispatch_result"]["notification_id"] is not None

        notices = client.get("/api/v1/notifications").json()
        assert len(notices) == 1

        # Double-deciding must return 409 Conflict.
        again = client.post(
            f"/api/v1/agents/runs/{run_id}/decision",
            json={"decision": "reject", "note": "too late"},
            headers=HDR,
        )
        assert again.status_code == 409

        # 2. Second workflow -> officer REJECTS -> NO extra notification.
        run2 = client.post(
            "/api/v1/agents/runs",
            json={"report_text": "Flood water rising on street", "lat": 12.974, "lon": 80.22},
            headers=HDR,
        ).json()
        assert run2["status"] == "awaiting_approval"
        rej = client.post(
            f"/api/v1/agents/runs/{run2['run_id']}/decision",
            json={"decision": "reject", "note": "False alarm confirmed by caller"},
            headers=HDR,
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "rejected"
        assert len(client.get("/api/v1/notifications").json()) == 1

        # 3. Expired report (>24h old) -> conditional route skips geo/allocation & completes.
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=36)).isoformat(timespec="seconds")
        exp = client.post(
            "/api/v1/agents/runs",
            json={
                "report_text": "Old photo of flooding",
                "lat": 12.974,
                "lon": 80.22,
                "reported_at": old_ts,
            },
            headers=HDR,
        ).json()
        assert exp["verification_result"]["verification_status"] == "expired"
        assert exp["route_decision"] == "expired_archive"
        assert exp["status"] == "completed"
        assert exp.get("resource_allocation") is None
        assert seed["zone_id"]
