from fastapi import APIRouter, HTTPException, Request

from app.api.contracts import Observation, Prediction, Zone, utc
from app.api.security import audit, now, require, uid

router = APIRouter(tags=["Geospatial and environmental intelligence"])
ZONE_FIELDS = "id,name,south,west,north,east"


def check_zone(q, zone):
    if not q("SELECT id FROM risk_zones WHERE id=:id",id=zone).fetchone():
        raise HTTPException(404,"Zone not found")


@router.get("/risk-zones")
def zones(request: Request):
    with request.app.state.db.transaction() as q:
        rows = [dict(r) for r in q(f"SELECT {ZONE_FIELDS} FROM risk_zones ORDER BY name LIMIT 500")]
        for row in rows:
            for kind,field in (("rainfall","rainfall"),("water_level","water_level"),("weather","weather")):
                item=q("SELECT value,unit,source,observed_at FROM observations WHERE zone_id=:id "
                       "AND kind=:kind ORDER BY observed_at DESC,CASE WHEN source LIKE 'Open-Meteo%' THEN 0 ELSE 1 END,id DESC LIMIT 1",id=row["id"],kind=kind).fetchone()
                row[field]=dict(item) if item else None
            item=q("SELECT depth_cm,band,source,uncertainty,issued_at,valid_at FROM predictions "
                   "WHERE zone_id=:id AND valid_at>:now ORDER BY issued_at DESC,valid_at ASC LIMIT 1",
                   id=row["id"],now=now()).fetchone()
            row["prediction"]=dict(item) if item else None
            ml_row=q("SELECT id,risk_band,risk_score,confidence,model_name,model_version,data_provenance,"
                     "is_validated,is_synthetic_input,assessed_at FROM risk_assessments "
                     "WHERE zone_id=:id ORDER BY assessed_at DESC,id DESC LIMIT 1",id=row["id"]).fetchone()
            row["latest_assessment"]=dict(ml_row) if ml_row else None
    return rows


@router.post("/risk-zones",status_code=201)
def create_zone(body: Zone,request: Request):
    actor=require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        row=q("INSERT INTO risk_zones(id,name,south,west,north,east) VALUES(:id,:name,:south,:west,:north,:east) "
              "ON CONFLICT(name) DO NOTHING RETURNING "+ZONE_FIELDS,id=uid(),**body.model_dump()).fetchone()
        if not row:
            raise HTTPException(409,"Zone name already exists")
        audit(q,actor["id"],"zone.created",row["id"])
    return dict(row)


@router.get("/observations")
def observations(request: Request,zone_id: str | None=None,kind: str | None=None):
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT id,zone_id,kind,value,unit,source,observed_at FROM observations "
                                   "WHERE (:zone='' OR zone_id=:zone) AND (:kind='' OR kind=:kind) "
                                   "ORDER BY observed_at DESC,id DESC LIMIT 500",
                                   zone=zone_id or "",kind=kind or "")]


@router.post("/observations",status_code=201)
def create_observation(body: Observation,request: Request):
    actor=require(request,"admin","officer")
    unit={"weather":"C","rainfall":"mm","water_level":"cm"}[body.kind]
    with request.app.state.db.transaction() as q:
        check_zone(q,body.zone_id)
        row=q("INSERT INTO observations(id,zone_id,kind,value,unit,source,observed_at,recorded_at,actor_id) "
              "VALUES(:id,:zone_id,:kind,:value,:unit,:source,:observed_at,:at,:actor) "
              "ON CONFLICT(zone_id,kind,source,observed_at) DO NOTHING RETURNING id",
              **body.model_dump(exclude={"observed_at"}),id=uid(),unit=unit,
              observed_at=utc(body.observed_at),at=now(),actor=actor["id"]).fetchone()
        if not row:
            raise HTTPException(409,"Observation already exists")
        audit(q,actor["id"],"observation.created",row["id"])
    return dict(row)


@router.get("/predictions")
def predictions(request: Request,zone_id: str | None=None):
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT id,zone_id,issued_at,valid_at,depth_cm,band,source,uncertainty "
                                   "FROM predictions WHERE (:zone='' OR zone_id=:zone) "
                                   "ORDER BY issued_at DESC,valid_at ASC LIMIT 500",zone=zone_id or "")]


@router.post("/predictions",status_code=201)
def create_prediction(body: Prediction,request: Request):
    actor=require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        check_zone(q,body.zone_id)
        row=q("INSERT INTO predictions(id,zone_id,issued_at,valid_at,depth_cm,band,source,uncertainty,actor_id) "
              "VALUES(:id,:zone_id,:issued_at,:valid_at,:depth_cm,:band,:source,:uncertainty,:actor) "
              "ON CONFLICT(zone_id,source,issued_at,valid_at) DO NOTHING RETURNING id",
              **body.model_dump(exclude={"issued_at","valid_at"}),id=uid(),
              issued_at=utc(body.issued_at),valid_at=utc(body.valid_at),actor=actor["id"]).fetchone()
        if not row:
            raise HTTPException(409,"Prediction already exists")
        audit(q,actor["id"],"prediction.recorded",row["id"])
    return dict(row)


@router.get("/analytics")
def analytics(request: Request):
    require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        counts={r["state"]:r["n"] for r in q("SELECT state,COUNT(*) AS n FROM cases GROUP BY state")}
        return {"cases_by_state":counts,
                "emergencies":q("SELECT COUNT(*) AS n FROM cases WHERE emergency=1").fetchone()["n"],
                "teams":q("SELECT COUNT(*) AS n FROM rescue_teams WHERE active=1").fetchone()["n"],
                "active_allocations":q("SELECT COUNT(*) AS n FROM allocations WHERE state<>'completed'").fetchone()["n"],
                "resources":q("SELECT COALESCE(SUM(quantity),0) AS n FROM resources").fetchone()["n"],
                "observations":q("SELECT COUNT(*) AS n FROM observations").fetchone()["n"]}
