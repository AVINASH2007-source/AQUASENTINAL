"""End-to-end test: Citizen SOS -> Multi-Agent AI -> Authority Approval -> Rescue -> Resolution."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

HDR = {"X-Vellamai-Request": "1"}


def _register_and_login(app, email: str, name: str, role: str) -> TestClient:
    client = TestClient(app)
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "name": name, "password": "strongpassword123"},
        headers=HDR,
    )
    assert r.status_code == 201, r.text
    if role != "citizen":
        with app.state.db.transaction() as q:
            q("UPDATE accounts SET role=:role WHERE email=:email", role=role, email=email)
    l = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "strongpassword123"},
        headers=HDR,
    )
    assert l.status_code == 200, l.text
    return client


def test_complete_citizen_authority_responder_workflow(tmp_path: Path) -> None:
    app = create_app(Settings(mode="demo", demo_file=tmp_path / "e2e_emergency.db"))
    with TestClient(app):
        admin = _register_and_login(app, "admin@test.local", "Admin User", "admin")
        officer = _register_and_login(app, "officer@test.local", "Cmd Officer", "officer")
        responder = _register_and_login(app, "resp@test.local", "Rescue Lead", "responder")
        citizen = _register_and_login(app, "citizen@test.local", "Meena", "citizen")

        responder_id = responder.get("/api/v1/me").json()["id"]

        # 1. Admin configures zone, observations, teams, responder membership, and inventory.
        zone = admin.post(
            "/api/v1/risk-zones",
            json={"name": "Tambaram East", "south": 12.90, "west": 80.10, "north": 12.95, "east": 80.16},
            headers=HDR,
        )
        assert zone.status_code == 201, zone.text
        zone_id = zone.json()["id"]

        now_dt = datetime.now(timezone.utc).replace(microsecond=0)
        for h in range(4):
            ts = (now_dt - timedelta(hours=h)).isoformat()
            admin.post(
                "/api/v1/observations",
                json={"zone_id": zone_id, "kind": "rainfall", "value": 28.0, "source": "gauge-tb", "observed_at": ts},
                headers=HDR,
            )
            admin.post(
                "/api/v1/observations",
                json={"zone_id": zone_id, "kind": "water_level", "value": 155.0 - h * 9.0, "source": "sensor-tb", "observed_at": ts},
                headers=HDR,
            )

        boat_team = admin.post(
            "/api/v1/teams",
            json={"name": "Tambaram Boat Unit", "has_boat": True, "lat": 12.922, "lon": 80.125},
            headers=HDR,
        ).json()
        admin.post(
            "/api/v1/teams",
            json={"name": "Tambaram Road Unit", "has_boat": False, "lat": 12.921, "lon": 80.121},
            headers=HDR,
        )
        assert (
            admin.post(
                f"/api/v1/teams/{boat_team['id']}/members",
                json={"account_id": responder_id},
                headers=HDR,
            ).status_code
            == 200
        )

        boat_res = admin.post("/api/v1/resources", json={"name": "Rescue Boat", "quantity": 2}, headers=HDR).json()
        vest_res = admin.post("/api/v1/resources", json={"name": "Life Jackets", "quantity": 10}, headers=HDR).json()

        # 2. Citizen submits SOS report in Tamil with GPS.
        sos = citizen.post(
            "/api/v1/reports",
            json={
                "client_id": "citizen-sos-tambaram-001",
                "text": "எங்கள் வீட்டில் 4 பேர் சிக்கியுள்ளனர். வயதானவர் இருக்கிறார். படகு உதவி வேண்டும்.",
                "landmark": "Near Tambaram Lake",
                "lat": 12.920,
                "lon": 80.120,
                "people": 4,
                "emergency": True,
            },
            headers=HDR,
        )
        assert sos.status_code == 201, sos.text

        my_reports = citizen.get("/api/v1/reports").json()
        assert len(my_reports) == 1
        case_id = my_reports[0]["id"]
        assert my_reports[0]["state"] == "received"
        assert my_reports[0]["zone_id"] == zone_id

        # 3. Officer inspects incident & runs live multi-agent recommendation.
        rec = officer.get(f"/api/v1/incidents/{case_id}/recommend")
        assert rec.status_code == 200, rec.text
        rec_data = rec.json()
        assert rec_data["emergency_assessment"]["needs_boat"] is True
        assert rec_data["emergency_assessment"]["detected_language"] == "ta"
        assert rec_data["resource_allocation"]["recommended_team"]["team_name"] == "Tambaram Boat Unit"

        # 4. Officer runs full 7-agent LangGraph workflow -> HITL interrupt -> Approve.
        wf = officer.post("/api/v1/agents/runs", json={"case_id": case_id}, headers=HDR)
        assert wf.status_code == 201, wf.text
        run = wf.json()
        assert run["status"] == "awaiting_approval"

        approved = officer.post(
            f"/api/v1/agents/runs/{run['run_id']}/decision",
            json={"decision": "approve", "note": "Verified and authorizing dispatch"},
            headers=HDR,
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "approved"

        # 5. Officer reviews case and allocates recommended boat team + resources.
        rev = officer.post(
            f"/api/v1/incidents/{case_id}/review",
            json={"version": 1, "needs_boat": True, "people": 4},
            headers=HDR,
        )
        assert rev.status_code == 200, rev.text

        alloc = officer.post(
            f"/api/v1/incidents/{case_id}/allocations",
            json={
                "team_id": boat_team["id"],
                "version": rev.json()["version"],
                "resources": {boat_res["id"]: 1, vest_res["id"]: 4},
            },
            headers=HDR,
        )
        assert alloc.status_code == 201, alloc.text
        alloc_id = alloc.json()["id"]

        # Verify resources are reserved and team is marked unavailable.
        res_list = {r["id"]: r for r in officer.get("/api/v1/resources").json()}
        assert res_list[boat_res["id"]]["reserved"] == 1
        assert res_list[vest_res["id"]]["reserved"] == 4
        teams = {t["id"]: t for t in officer.get("/api/v1/teams").json()}
        assert teams[boat_team["id"]]["available"] == 0

        # 6. Responder views assignment, updates GPS, advances to completed.
        jobs = responder.get("/api/v1/allocations").json()
        assert len(jobs) == 1 and jobs[0]["id"] == alloc_id
        assert (
            responder.put(
                f"/api/v1/geo/teams/{boat_team['id']}/position",
                json={"lat": 12.921, "lon": 80.122},
                headers=HDR,
            ).status_code
            == 200
        )
        for next_state in ("acknowledged", "en_route", "on_scene", "completed"):
            step = responder.post(
                f"/api/v1/allocations/{alloc_id}/progress",
                json={"state": next_state},
                headers=HDR,
            )
            assert step.status_code == 200, step.text

        # Resources released & team available again.
        res_after = {r["id"]: r for r in officer.get("/api/v1/resources").json()}
        assert res_after[boat_res["id"]]["reserved"] == 0
        assert res_after[vest_res["id"]]["reserved"] == 0
        teams_after = {t["id"]: t for t in officer.get("/api/v1/teams").json()}
        assert teams_after[boat_team["id"]]["available"] == 1

        # 7. Officer closes resolved case.
        closed = officer.post(f"/api/v1/incidents/{case_id}/close", headers=HDR)
        assert closed.status_code == 200, closed.text

        # 8. Verify full persisted timeline & analytics & citizen updates.
        timeline = citizen.get(f"/api/v1/incidents/{case_id}/timeline")
        assert timeline.status_code == 200, timeline.text
        tl = timeline.json()
        assert tl["case"]["state"] == "closed"
        assert len(tl["allocations"]) == 1 and tl["allocations"][0]["state"] == "completed"
        assert len(tl["agent_runs"]) == 1 and tl["agent_runs"][0]["status"] == "approved"
        assert len(tl["audit_events"]) >= 8

        assert citizen.get("/api/v1/reports").json()[0]["state"] == "closed"
        assert len(citizen.get("/api/v1/notifications").json()) >= 4

        analytics = officer.get("/api/v1/analytics").json()
        assert analytics["cases_by_state"]["closed"] == 1
        assert analytics["active_allocations"] == 0
