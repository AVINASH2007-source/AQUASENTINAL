"""Tests for WebSocket real-time hub and offline batch sync with conflict resolution."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

HDR = {"X-Vellamai-Request": "1"}


def _make_client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(Settings(mode="demo", demo_file=tmp_path / "rt_test.db")))


def _login_officer(client: TestClient) -> None:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "rt_off@test.local", "name": "RT Officer", "password": "strongpassword123"},
        headers=HDR,
    )
    assert r.status_code == 201, r.text
    with client.app.state.db.transaction() as q:
        q("UPDATE accounts SET role='officer' WHERE email='rt_off@test.local'")
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "rt_off@test.local", "password": "strongpassword123"},
            headers=HDR,
        ).status_code
        == 200
    )


def test_websocket_channels_heartbeat_and_status(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Anonymous WS gets public channel only.
        with client.websocket_connect("/api/v1/ws") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "connection.ready"
            assert ready["channels"] == ["public"]
            assert ready["authenticated"] is False

            ws.send_text("ping")
            pong = ws.receive_json()
            assert pong["type"] == "pong"

            st = client.get("/api/v1/realtime/status")
            assert st.status_code == 200
            assert st.json()["connections"] >= 1

        # Authenticated officer WS gets public + staff + user:<id>.
        _login_officer(client)
        with client.websocket_connect("/api/v1/ws") as ws:
            ready = ws.receive_json()
            assert ready["authenticated"] is True
            assert "public" in ready["channels"]
            assert "staff" in ready["channels"]

            # Publishing a public notification broadcasts alert.published live.
            pub = client.post(
                "/api/v1/notifications",
                json={"title": "Heavy Rain Alert", "body": "Avoid low-lying roads."},
                headers=HDR,
            )
            assert pub.status_code == 201
            event = ws.receive_json()
            assert event["type"] == "alert.published"
            assert event["payload"]["title"] == "Heavy Rain Alert"


def test_offline_sync_idempotency_conflict_and_lww_position(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        _login_officer(client)
        now_dt = datetime.now(timezone.utc).replace(microsecond=0)
        ts_new = now_dt.isoformat()
        ts_old = (now_dt - timedelta(hours=1)).isoformat()

        # 1. Submit offline report -> synced.
        sync1 = client.post(
            "/api/v1/offline/sync",
            json={
                "actions": [
                    {
                        "client_id": "offline-report-0001",
                        "kind": "submit_report",
                        "client_timestamp": ts_new,
                        "payload": {"text": "Water inside house", "landmark": "Adyar", "emergency": True},
                    }
                ]
            },
            headers=HDR,
        )
        assert sync1.status_code == 200, sync1.text
        assert sync1.json()["results"][0]["status"] == "synced"

        # 2. Retry identical payload -> already_synced (idempotent).
        sync2 = client.post(
            "/api/v1/offline/sync",
            json={
                "actions": [
                    {
                        "client_id": "offline-report-0001",
                        "kind": "submit_report",
                        "client_timestamp": ts_new,
                        "payload": {"text": "Water inside house", "landmark": "Adyar", "emergency": True},
                    }
                ]
            },
            headers=HDR,
        )
        assert sync2.json()["results"][0]["status"] == "already_synced"

        # 3. Same client_id with DIFFERENT payload -> conflict detected cleanly.
        sync3 = client.post(
            "/api/v1/offline/sync",
            json={
                "actions": [
                    {
                        "client_id": "offline-report-0001",
                        "kind": "submit_report",
                        "client_timestamp": ts_new,
                        "payload": {"text": "Modified text causing conflict", "landmark": "Adyar", "emergency": False},
                    }
                ]
            },
            headers=HDR,
        )
        assert sync3.json()["results"][0]["status"] == "conflict"

        # 4. Last-write-wins conflict resolution for team GPS positions.
        team = client.post(
            "/api/v1/teams",
            json={"name": "Offline Team", "has_boat": True, "lat": 13.0, "lon": 80.2},
            headers=HDR,
        ).json()
        p_new = client.post(
            "/api/v1/offline/sync",
            json={
                "actions": [
                    {
                        "client_id": "pos-update-new-001",
                        "kind": "team_position",
                        "client_timestamp": ts_new,
                        "payload": {"team_id": team["id"], "lat": 13.01, "lon": 80.21},
                    }
                ]
            },
            headers=HDR,
        )
        assert p_new.json()["results"][0]["status"] == "synced"

        p_old = client.post(
            "/api/v1/offline/sync",
            json={
                "actions": [
                    {
                        "client_id": "pos-update-old-001",
                        "kind": "team_position",
                        "client_timestamp": ts_old,
                        "payload": {"team_id": team["id"], "lat": 12.99, "lon": 80.19},
                    }
                ]
            },
            headers=HDR,
        )
        assert p_old.json()["results"][0]["status"] == "stale_skipped"
