import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

AUTH = {"X-Officer-Key": "test-key"}
REPORT = {"client_id": "demo-1001", "text": "4 people trapped", "lat": 13, "lon": 80}


@pytest.fixture
def client(tmp_path):
    settings = Settings(mode="demo", officer_key="test-key", demo_file=tmp_path / "test.db")
    with TestClient(create_app(settings)) as http:
        yield http


def test_health(client):
    assert client.get("/api/health/live").json() == {"status": "ok"}
    response = client.get("/api/health/ready")
    assert response.json() == {"status": "ready", "database": "demo"}
    assert response.headers["x-request-id"]


def test_duplicate_delivery_and_auth(client):
    for _ in range(2):
        assert client.post("/api/reports", json=REPORT).json() == {"received": True}
    assert client.get("/api/incidents").status_code == 401
    rows = client.get("/api/incidents", headers=AUTH).json()
    assert len(rows) == 1
    assert rows[0]["people"] == 4


def test_invalid_location_is_redacted(client):
    response = client.post("/api/reports", json={**REPORT, "lon": None})
    assert response.status_code == 422
    assert REPORT["text"] not in response.text


def test_transaction_rollback(client):
    client.post("/api/reports", json=REPORT)
    path = "/api/incidents/1/decision"
    for team, expected in [(2, 409), (1, 200), (1, 409)]:
        response = client.post(path, headers=AUTH, json={"approve": True, "team_id": team})
        assert response.status_code == expected


def test_unavailable_database(client, monkeypatch):
    def fail():
        raise RuntimeError("private connection details")

    monkeypatch.setattr(client.app.state.db, "ready", fail)
    response = client.get("/api/health/ready")
    assert response.status_code == 503
    assert "private" not in response.text


def test_internal_error_redacted(client, monkeypatch):
    def fail():
        raise RuntimeError("private connection details")

    monkeypatch.setattr(client.app.state.db, "transaction", fail)
    response = client.post("/api/reports", json=REPORT)
    assert response.status_code == 500
    assert "private" not in response.text


def test_invalid_mode_does_not_fall_back(monkeypatch):
    monkeypatch.setenv("DB_MODE", "postgre")
    with pytest.raises(ValueError, match="DB_MODE"):
        Settings.load()


def test_approval_requires_a_team(client):
    client.post("/api/reports", json=REPORT)
    response = client.post("/api/incidents/1/decision", headers=AUTH, json={"approve": True})
    assert response.status_code == 422
