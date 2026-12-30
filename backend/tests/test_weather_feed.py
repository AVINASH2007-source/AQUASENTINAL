from datetime import datetime, timedelta, timezone

from app.intelligence import weather_feed
from app.persistence.demo import DemoDatabase


def sample_response():
    now=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)
    return {"current":{"time":now.isoformat(),"temperature_2m":31,"relative_humidity_2m":80,
                       "wind_speed_10m":25,"wind_gusts_10m":40,"precipitation":1},
            "hourly":{"time":[(now+timedelta(hours=h)).isoformat() for h in range(-72,7)],
                      "rain":[2]*79,"precipitation_probability":[70]*79}}


def test_weather_refresh_persists_model_inputs_and_tagged_predictions(tmp_path, monkeypatch):
    db=DemoDatabase(tmp_path/"weather.db")
    with db.transaction() as q:
        q("INSERT INTO accounts(id,email,name,password_hash,role,created_at) VALUES('a','officer@vellamai.demo','Demo','x','officer','2026-01-01')")
        q("INSERT INTO risk_zones(id,name,south,west,north,east) VALUES('z','Velachery',12.9,80.1,13,80.2)")
    monkeypatch.setattr(weather_feed,"fetch_weather",lambda zones:[sample_response()])
    cards=weather_feed.refresh(db)
    assert cards[0]["rain_next_6h_mm"]==12
    assert cards[0]["source"]==weather_feed.SOURCE
    with db.transaction() as q:
        count=q("SELECT COUNT(*) n FROM observations").fetchone()["n"]
        assessment=q("SELECT * FROM risk_assessments").fetchone()
        assert assessment["is_synthetic_input"]==1
        assert assessment["is_validated"]==0
        assert count>=25
    weather_feed.refresh(db)
    with db.transaction() as q:
        assert q("SELECT COUNT(*) n FROM observations").fetchone()["n"]==count


def test_demo_weather_status_is_explicit(tmp_path):
    db=DemoDatabase(tmp_path/"fallback.db")
    with db.transaction() as q:
        q("INSERT INTO risk_zones(id,name,south,west,north,east) VALUES('z','Velachery',12.9,80.1,13,80.2)")
    status=weather_feed.initial_status(db)
    assert status["status"]=="sample"
    assert status["last_success"] is None
    assert "SIMULATED" in status["zones"][0]["source"]
