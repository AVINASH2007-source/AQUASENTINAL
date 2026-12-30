"""Seed clearly labelled Chennai DEMO/EXERCISE data into backend/vellamai.db (SQLite only).

Usage (from repo root):
    backend/.venv/Scripts/python.exe scripts/seed_demo.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.api.security import digest, password_hash  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.intelligence import flood_engine  # noqa: E402
from app.persistence.demo import DemoDatabase  # noqa: E402


def _uid() -> str:
    return uuid4().hex


def _ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


DEMO_ZONES = [
    {
        "name": "Velachery",
        "south": 12.962, "west": 80.205, "north": 12.990, "east": 80.238,
        "rain": [38, 42, 46, 52, 48, 44], "water": [145, 162, 178, 195, 210, 224],
        "elev": 4.2, "slope": 0.4, "hist": 0.85,
    },
    {
        "name": "Tambaram",
        "south": 12.905, "west": 80.100, "north": 12.942, "east": 80.148,
        "rain": [22, 26, 30, 34, 32, 28], "water": [110, 122, 134, 146, 155, 162],
        "elev": 15.0, "slope": 0.9, "hist": 0.68,
    },
    {
        "name": "Saidapet",
        "south": 13.012, "west": 80.212, "north": 13.035, "east": 80.240,
        "rain": [20, 24, 28, 30, 26, 22], "water": [105, 118, 128, 139, 148, 156],
        "elev": 5.0, "slope": 0.5, "hist": 0.80,
    },
    {
        "name": "Adyar",
        "south": 12.992, "west": 80.242, "north": 13.018, "east": 80.270,
        "rain": [10, 12, 14, 16, 15, 12], "water": [72, 78, 84, 90, 94, 96],
        "elev": 5.5, "slope": 0.6, "hist": 0.78,
    },
    {
        "name": "T. Nagar",
        "south": 13.028, "west": 80.224, "north": 13.052, "east": 80.248,
        "rain": [6, 8, 9, 11, 10, 8], "water": [48, 52, 56, 60, 62, 63],
        "elev": 6.8, "slope": 0.7, "hist": 0.62,
    },
    {
        "name": "Guindy",
        "south": 12.998, "west": 80.198, "north": 13.020, "east": 80.222,
        "rain": [1, 2, 2, 3, 2, 1], "water": [22, 24, 25, 26, 25, 24],
        "elev": 14.8, "slope": 2.4, "hist": 0.25,
    },
]

DEMO_TEAMS = [
    ("Velachery Boat Unit", 12.976, 80.222, 1),
    ("Tambaram Boat Unit", 12.924, 80.126, 1),
    ("Adyar Rapid Road Unit", 13.005, 80.255, 0),
]

DEMO_RESOURCES = [
    ("Rescue Boat", 4),
    ("Life Jackets", 30),
    ("First Aid Medical Kit", 15),
    ("Drinking Water Packs", 60),
]


def ensure_account(q, email: str, name: str, role: str, password: str, now_ts: str) -> str:
    row = q("SELECT id FROM accounts WHERE email=:email", email=email).fetchone()
    if row:
        return row["id"]
    aid = _uid()
    q(
        "INSERT INTO accounts(id,email,name,password_hash,role,active,created_at) "
        "VALUES(:id,:email,:name,:pw,:role,1,:at)",
        id=aid, email=email, name=name, pw=password_hash(password), role=role, at=now_ts,
    )
    return aid


def main() -> None:
    settings = Settings.load()
    db_path = settings.demo_file
    db = DemoDatabase(db_path)
    now_dt = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    now_ts = _ts(now_dt)

    with db.transaction() as q:
        officer_id = ensure_account(q, "officer@vellamai.demo", "Demo Command Officer", "officer", "VellamaiDemo#2026", now_ts)
        responder_id = ensure_account(q, "responder@vellamai.demo", "Demo Rescue Lead", "responder", "VellamaiDemo#2026", now_ts)
        citizen_id = ensure_account(q, "citizen@vellamai.demo", "Demo Citizen", "citizen", "VellamaiDemo#2026", now_ts)

        ensure_account(q, "admin@vellamai.demo", "Demo Administrator", "admin", "VellamaiDemo#2026", now_ts)

        zone_ids: dict[str, str] = {}
        for z in DEMO_ZONES:
            existing = q("SELECT id FROM risk_zones WHERE name=:name", name=z["name"]).fetchone()
            if existing:
                zid = existing["id"]
            else:
                zid = _uid()
                q(
                    "INSERT INTO risk_zones(id,name,south,west,north,east) "
                    "VALUES(:id,:name,:south,:west,:north,:east)",
                    id=zid, name=z["name"], south=z["south"], west=z["west"], north=z["north"], east=z["east"],
                )
            zone_ids[z["name"]] = zid

            # Insert 6 hourly simulated observations per kind.
            obs_rows = []
            for idx, (r_val, w_val) in enumerate(zip(z["rain"], z["water"])):
                obs_dt = now_dt - timedelta(hours=len(z["rain"]) - 1 - idx)
                obs_ts = _ts(obs_dt)
                for kind, val, unit in (("rainfall", float(r_val), "mm"), ("water_level", float(w_val), "cm")):
                    q(
                        "INSERT INTO observations(id,zone_id,kind,value,unit,source,observed_at,recorded_at,actor_id) "
                        "VALUES(:id,:zone,:kind,:val,:unit,'DEMO-SIMULATED-EXERCISE',:obs_at,:rec_at,:actor) "
                        "ON CONFLICT(zone_id,kind,source,observed_at) DO NOTHING",
                        id=_uid(), zone=zid, kind=kind, val=val, unit=unit, obs_at=obs_ts, rec_at=now_ts, actor=officer_id,
                    )
                    obs_rows.append({"zone_id": zid, "kind": kind, "value": val, "unit": unit, "source": "DEMO-SIMULATED-EXERCISE", "observed_at": obs_ts})

            q("INSERT INTO observations(id,zone_id,kind,value,unit,source,observed_at,recorded_at,actor_id) "
              "VALUES(:id,:zone,'weather',:val,'C','DEMO-SIMULATED-EXERCISE',:at,:at,:actor) "
              "ON CONFLICT(zone_id,kind,source,observed_at) DO NOTHING",
              id=_uid(), zone=zid, val=round(29 + z["elev"]/20, 1), at=now_ts, actor=officer_id)
            for hour in (1, 3, 6, 12):
                depth = round(max(0, (z["water"][-1]-60)*0.25 + z["rain"][-1]*hour*0.12), 1)
                q("INSERT INTO predictions(id,zone_id,issued_at,valid_at,depth_cm,band,source,uncertainty,actor_id) "
                  "VALUES(:id,:zone,:at,:valid,:depth,:band,'DEMO scenario projection',:uncertainty,:actor) "
                  "ON CONFLICT(zone_id,source,issued_at,valid_at) DO NOTHING",
                  id=_uid(),zone=zid,at=now_ts,valid=_ts(now_dt+timedelta(hours=hour)),depth=depth,
                  band="High" if depth>=35 else "Moderate" if depth>=10 else "Low",
                  uncertainty="Illustrative simulated depth; not a hydrological forecast.", actor=officer_id)

            # Run real ML engine on the zone's observations & store assessment.
            result = flood_engine.assess_zone(
                zone_id=zid,
                zone_name=z["name"],
                raw_observations=obs_rows,
                elevation_m=z["elev"],
                slope_pct=z["slope"],
                hist_flood_freq=z["hist"],
            )
            q(
                "INSERT INTO risk_assessments(id,zone_id,model_version,model_name,data_provenance,"
                "is_validated,is_synthetic_input,risk_band,risk_score,confidence,probabilities_json,"
                "top_drivers_json,rainfall_summary_json,water_trend_json,terrain_summary_json,"
                "input_completeness,warnings_json,assessed_at,actor_id) "
                "VALUES(:id,:zone_id,:model_version,:model_name,:data_provenance,"
                "0,1,:risk_band,:risk_score,:confidence,:probabilities_json,"
                ":top_drivers_json,:rainfall_summary_json,:water_trend_json,:terrain_summary_json,"
                ":input_completeness,:warnings_json,:assessed_at,:actor_id)",
                id=_uid(),
                zone_id=zid,
                model_version=result["model_version"],
                model_name=result["model_name"],
                data_provenance="DEMO-SIMULATED-EXERCISE",
                risk_band=result["risk_band"],
                risk_score=result["risk_score"],
                confidence=result["confidence"],
                probabilities_json=json.dumps(result["probabilities"]),
                top_drivers_json=json.dumps(result["top_drivers"]),
                rainfall_summary_json=json.dumps(result["rainfall_summary"]),
                water_trend_json=json.dumps(result["water_trend"]),
                terrain_summary_json=json.dumps(result["terrain_summary"]),
                input_completeness=result["input_completeness"],
                warnings_json=json.dumps(result["warnings"] + ["DEMO/EXERCISE simulated observations."]),
                assessed_at=result["assessed_at"],
                actor_id=officer_id,
            )
            print(f"  Zone {z['name']:<12} -> {result['risk_band']:<8} (score={result['risk_score']:.2f}, conf={result['confidence']:.2f})")

        # Seed teams & link demo responder to Velachery Boat Unit.
        for name, lat, lon, has_boat in DEMO_TEAMS:
            trow = q("SELECT id FROM rescue_teams WHERE name=:name", name=name).fetchone()
            if not trow:
                tid = _uid()
                q(
                    "INSERT INTO rescue_teams(id,name,lat,lon,has_boat,active) VALUES(:id,:name,:lat,:lon,:boat,1)",
                    id=tid, name=name, lat=lat, lon=lon, boat=has_boat,
                )
            else:
                tid = trow["id"]
            q(
                "INSERT INTO team_location_times(team_id,recorded_at) VALUES(:id,:at) "
                "ON CONFLICT(team_id) DO UPDATE SET recorded_at=excluded.recorded_at",
                id=tid, at=now_ts,
            )
            if name == "Velachery Boat Unit":
                q(
                    "INSERT INTO team_members(account_id,team_id) VALUES(:acc,:team) "
                    "ON CONFLICT(account_id) DO UPDATE SET team_id=excluded.team_id",
                    acc=responder_id, team=tid,
                )

        # Seed resources.
        for name, qty in DEMO_RESOURCES:
            q(
                "INSERT INTO resources(id,name,quantity,reserved) VALUES(:id,:name,:qty,0) "
                "ON CONFLICT(name) DO NOTHING",
                id=_uid(), name=name, qty=qty,
            )

        # Seed 2 sample citizen reports (idempotent on client_id).
        samples = [
            (
                "demo-sos-velachery-001",
                zone_ids["Velachery"],
                "எங்கள் வீட்டில் 4 பேர் சிக்கியுள்ளனர். வயதானவர் இருக்கிறார். படகு உதவி வேண்டும்.",
                "Near Velachery MRTS Station",
                12.974, 80.219, 4, 1,
            ),
            (
                "demo-flood-tambaram-002",
                zone_ids["Tambaram"],
                "Water has entered ground floor apartments. 3 people need evacuation assistance.",
                "Tambaram East Main Road",
                12.922, 80.124, 3, 1,
            ),
        ]
        for cid, zid, desc, landmark, lat, lon, people, emerg in samples:
            q(
                "INSERT INTO cases(id,client_id,payload_hash,reporter_id,zone_id,description,landmark,lat,lon,people,emergency,state,created_at) "
                "VALUES(:id,:cid,:ph,:rep,:zid,:desc,:lm,:lat,:lon,:ppl,:em,'received',:at) "
                "ON CONFLICT(client_id) DO NOTHING",
                id=_uid(), cid=cid, ph=digest(cid), rep=citizen_id, zid=zid,
                desc="[DEMO EXERCISE] "+desc, lm=landmark, lat=lat, lon=lon, ppl=people, em=emerg, at=now_ts,
            )

        # Populate the responder queue without changing an existing exercise's progress.
        for client_id, state in (("demo-assigned-003", "issued"), ("demo-completed-004", "completed")):
            if q("SELECT id FROM cases WHERE client_id=:cid", cid=client_id).fetchone():
                continue
            case_id, allocation_id = _uid(), _uid()
            team_id = q("SELECT team_id FROM team_members WHERE account_id=:id", id=responder_id).fetchone()["team_id"]
            if state == "issued" and q("SELECT id FROM allocations WHERE team_id=:id AND state<>'completed'", id=team_id).fetchone():
                continue
            q("INSERT INTO cases(id,client_id,payload_hash,reporter_id,zone_id,description,landmark,lat,lon,people,emergency,state,created_at) "
              "VALUES(:id,:cid,:hash,:citizen,:zone,:description,'Velachery community centre',12.976,80.222,2,1,:state,:at)",
              id=case_id,cid=client_id,hash=digest(client_id),citizen=citizen_id,zone=zone_ids["Velachery"],
              description="[DEMO EXERCISE] Evacuation drill for two residents.",
              state="assigned" if state=="issued" else "resolved",at=now_ts)
            q("INSERT INTO allocations(id,case_id,team_id,officer_id,state,created_at,updated_at) "
              "VALUES(:id,:case,:team,:actor,:state,:at,:at)",id=allocation_id,case=case_id,team=team_id,
              actor=officer_id,state=state,at=now_ts)
            if state == "issued":
                resource=q("SELECT id FROM resources WHERE name='Life Jackets' AND quantity-reserved>=2").fetchone()
                if resource:
                    q("UPDATE resources SET reserved=reserved+2 WHERE id=:id",id=resource["id"])
                    q("INSERT INTO reservations(allocation_id,resource_id,quantity) VALUES(:a,:r,2)",a=allocation_id,r=resource["id"])

        # Seed 1 clearly labelled demo advisory notification.
        if not q("SELECT id FROM notifications WHERE title LIKE '[DEMO EXERCISE]%' LIMIT 1").fetchone():
            q(
                "INSERT INTO notifications(id,zone_id,recipient_id,title,body,created_at,actor_id) "
                "VALUES(:id,:zid,NULL,:title,:body,:at,:actor)",
                id=_uid(),
                zid=zone_ids["Velachery"],
                title="[DEMO EXERCISE] Simulated Heavy Rainfall Advisory — Velachery",
                body="Simulated exercise data for testing VELLAMAI workflows. Not a real flood warning.",
                at=now_ts,
                actor=officer_id,
            )

    # Execute a real, human-review-only LangGraph run for the seeded exercise report.
    from app.intelligence.agents import orchestrator
    with db.transaction() as q:
        candidate=q("SELECT id,zone_id,description,lat,lon,people,created_at FROM cases WHERE client_id='demo-flood-tambaram-002'").fetchone()
        existing=q("SELECT id FROM agent_runs WHERE case_id=:id LIMIT 1",id=candidate["id"]).fetchone() if candidate else None
    if candidate and not existing:
        orchestrator.start_workflow(db,{"case_id":candidate["id"],"zone_id":candidate["zone_id"],
            "report_text":candidate["description"],"report_lat":candidate["lat"],"report_lon":candidate["lon"],
            "report_people":candidate["people"],"report_emergency":True,"reported_at":candidate["created_at"],
            "max_retries":1},actor_id=officer_id)

    print(f"\nSeeded Chennai demo dataset into {db_path}")
    print("Demo logins (password: VellamaiDemo#2026):")
    print("  Admin    : admin@vellamai.demo")
    print("  Officer  : officer@vellamai.demo")
    print("  Responder: responder@vellamai.demo")
    print("  Citizen  : citizen@vellamai.demo")


if __name__ == "__main__":
    main()
