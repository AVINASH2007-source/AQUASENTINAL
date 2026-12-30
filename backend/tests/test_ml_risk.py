"""Tests for VELLAMAI's ML flood prediction & risk assessment pipeline and API."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from ml.features.cleaning import clean_observations  # noqa: E402
from ml.features.engineering import build_features  # noqa: E402
from ml.features.schema import ZoneContext  # noqa: E402

HDR = {"X-Vellamai-Request": "1"}


def _make_client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "ml_test.db"
    settings = Settings(mode="demo", demo_file=db_file)
    return TestClient(create_app(settings))


def _bootstrap_officer(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "officer@test.local", "name": "Test Officer", "password": "strongpassword123"},
        headers=HDR,
    )
    assert reg.status_code == 201, reg.text
    with client.app.state.db.transaction() as q:
        q("UPDATE accounts SET role='officer' WHERE email='officer@test.local'")
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "officer@test.local", "password": "strongpassword123"},
        headers=HDR,
    )
    assert resp.status_code == 200, resp.text


def test_clean_observations_filters_invalid_and_duplicates() -> None:
    raw = [
        {"zone_id": "z1", "kind": "rainfall", "value": 12.5, "source": "s1", "observed_at": "2026-12-01T10:00:00Z"},
        {"zone_id": "z1", "kind": "rainfall", "value": 12.5, "source": "s1", "observed_at": "2026-12-01T10:00:00Z"},
        {"zone_id": "z1", "kind": "rainfall", "value": -5.0, "source": "s1", "observed_at": "2026-12-01T11:00:00Z"},
        {"zone_id": "z1", "kind": "water_level", "value": 80.0, "source": "s1", "observed_at": "bad-timestamp"},
        {"zone_id": "z1", "kind": "water_level", "value": float("nan"), "source": "s1", "observed_at": "2026-12-01T12:00:00Z"},
        {"zone_id": "z1", "kind": "water_level", "value": 95.0, "source": "s1", "observed_at": "2026-12-01T12:00:00Z"},
    ]
    cleaned, report = clean_observations(raw)
    assert len(cleaned) == 2
    assert report.duplicates_removed == 1
    assert report.out_of_range_dropped == 1
    assert report.invalid_timestamps == 1
    assert report.non_finite_values == 1


def test_feature_engineering_trends_and_completeness() -> None:
    base = datetime(2026, 11, 15, 0, 0, tzinfo=timezone.utc)
    obs = []
    for h in range(12):
        ts = (base + timedelta(hours=h)).isoformat(timespec="seconds")
        obs.append({"zone_id": "z1", "kind": "rainfall", "value": 10.0 + h, "source": "g1", "observed_at": ts})
        obs.append({"zone_id": "z1", "kind": "water_level", "value": 60.0 + h * 10.0, "source": "w1", "observed_at": ts})

    ctx = ZoneContext(zone_id="z1", name="Velachery", elevation_m=4.5, slope_pct=0.4, hist_flood_freq=0.8)
    eng = build_features(obs, ctx, reference_time=base + timedelta(hours=11))
    assert eng.rainfall.rain_24h_mm > 150.0
    assert eng.water_trend.rate_cm_hr > 9.0
    assert eng.water_trend.trend_label in {"rising", "rapidly_rising"}
    assert eng.input_completeness == 1.0


def test_risk_api_status_metrics_and_what_if(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        st = client.get("/api/v1/risk/status")
        assert st.status_code == 200
        body = st.json()
        assert body["available"] is True
        assert body["is_validated"] is False
        assert body["risk_classes"] == ["Low", "Moderate", "High", "Critical"]

        metrics = client.get("/api/v1/risk/model-metrics")
        assert metrics.status_code == 200
        m = metrics.json()
        assert len(m["comparison"]) == 3
        assert len(m["selected_metrics"]["confusion_matrix"]) == 4
        assert len(m["limitations"]) >= 4

        # Low-risk dry scenario.
        low = client.post(
            "/api/v1/risk/predict",
            json={
                "rain_1h_mm": 0.0,
                "rain_6h_mm": 1.0,
                "rain_24h_mm": 2.0,
                "rain_72h_mm": 5.0,
                "water_level_cm": 20.0,
                "water_level_rate_cm_hr": 0.0,
                "water_level_delta_6h_cm": 0.0,
                "elevation_m": 18.0,
                "relative_elevation_m": 3.0,
                "slope_pct": 2.5,
                "hist_flood_freq": 0.1,
                "monsoon_season": False,
            },
            headers=HDR,
        )
        assert low.status_code == 200, low.text
        low_data = low.json()
        assert low_data["preview_only"] is True
        assert low_data["is_validated"] is False
        assert low_data["is_synthetic_input"] is True
        assert low_data["risk_band"] == "Low"

        # Extreme storm scenario in low-lying zone.
        crit = client.post(
            "/api/v1/risk/predict",
            json={
                "rain_1h_mm": 65.0,
                "rain_6h_mm": 160.0,
                "rain_24h_mm": 260.0,
                "rain_72h_mm": 380.0,
                "water_level_cm": 240.0,
                "water_level_rate_cm_hr": 24.0,
                "water_level_delta_6h_cm": 120.0,
                "elevation_m": 3.5,
                "relative_elevation_m": -3.5,
                "slope_pct": 0.3,
                "hist_flood_freq": 0.9,
                "monsoon_season": True,
            },
            headers=HDR,
        )
        assert crit.status_code == 200, crit.text
        crit_data = crit.json()
        assert crit_data["risk_band"] in {"High", "Critical"}
        assert crit_data["risk_score"] > low_data["risk_score"]
        assert abs(sum(crit_data["probabilities"].values()) - 1.0) < 0.02


def test_risk_assess_persists_and_attaches_to_zones(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        _bootstrap_officer(client)
        z = client.post(
            "/api/v1/risk-zones",
            json={"name": "Velachery Test", "south": 12.96, "west": 80.20, "north": 12.99, "east": 80.24},
            headers=HDR,
        )
        assert z.status_code == 201, z.text
        zone_id = z.json()["id"]

        now_dt = datetime.now(timezone.utc).replace(microsecond=0)
        for h in range(4):
            ts = (now_dt - timedelta(hours=h)).isoformat()
            assert (
                client.post(
                    "/api/v1/observations",
                    json={"zone_id": zone_id, "kind": "rainfall", "value": 25.0, "source": "gauge-1", "observed_at": ts},
                    headers=HDR,
                ).status_code
                == 201
            )
            assert (
                client.post(
                    "/api/v1/observations",
                    json={"zone_id": zone_id, "kind": "water_level", "value": 150.0 - h * 10.0, "source": "sensor-1", "observed_at": ts},
                    headers=HDR,
                ).status_code
                == 201
            )

        # Unauthenticated assess must fail.
        anon = TestClient(client.app)
        assert anon.post(f"/api/v1/risk/assess/{zone_id}", json={}, headers=HDR).status_code == 401

        assessed = client.post(
            f"/api/v1/risk/assess/{zone_id}",
            json={"elevation_m": 4.2, "slope_pct": 0.4, "hist_flood_freq": 0.85},
            headers=HDR,
        )
        assert assessed.status_code == 201, assessed.text
        a = assessed.json()
        assert a["risk_band"] in {"Low", "Moderate", "High", "Critical"}
        assert a["is_validated"] is False
        assert a["data_provenance"] == "live_observation"

        history = client.get(f"/api/v1/risk/assessments?zone_id={zone_id}")
        assert history.status_code == 200
        assert len(history.json()) == 1

        analysis = client.get(f"/api/v1/risk/zones/{zone_id}/analysis")
        assert analysis.status_code == 200
        an = analysis.json()
        assert an["has_rainfall"] is True
        assert an["has_water_level"] is True
        assert len(an["rainfall_series"]) == 4

        zones_list = client.get("/api/v1/risk-zones").json()
        assert zones_list[0]["latest_assessment"]["risk_band"] == a["risk_band"]

        geo_zones = client.get("/api/v1/geo/zones?s=12.9&w=80.1&n=13.1&e=80.3").json()
        assert geo_zones["items"][0]["latest_assessment"]["risk_band"] == a["risk_band"]
