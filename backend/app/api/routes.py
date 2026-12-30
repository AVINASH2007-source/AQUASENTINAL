import logging
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from app import agents

router = APIRouter()
logger = logging.getLogger("vellamai.api")


class Report(BaseModel):
    client_id: str = Field(min_length=8, max_length=64)
    text: str = Field(min_length=1, max_length=2000)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)

    @model_validator(mode="after")
    def validate_report(self):
        if (self.lat is None) != (self.lon is None) or not self.text.strip():
            raise ValueError("Provide text and either both coordinates or neither")
        return self


class Decision(BaseModel):
    approve: bool
    team_id: int | None = None


def officer(request: Request, x_officer_key: str = Header("")):
    key = request.app.state.settings.officer_key
    if not key or not secrets.compare_digest(x_officer_key.encode(), key.encode()):
        raise HTTPException(401, "Officer key missing or wrong")


@router.get("/health/live")
def live():
    return {"status": "ok"}


@router.get("/health/ready")
def ready(request: Request):
    try:
        request.app.state.db.ready()
    except Exception:
        raise HTTPException(503, "Database unavailable") from None
    return {"status": "ready", "database": request.app.state.settings.mode}


@router.post("/reports")
def create_report(r: Report, request: Request):
    db = request.app.state.db
    with db.transaction() as execute:
        new = execute(
            "INSERT INTO incidents(client_id,text,lat,lon) VALUES(:client_id,:text,:lat,:lon) "
            "ON CONFLICT(client_id) DO NOTHING RETURNING id", **r.model_dump()
        ).fetchone()
    if new is not None:
        try:
            info = agents.extract(r.text)
            with db.transaction() as execute:
                execute(
                    "UPDATE incidents SET people=:people, vulnerable=:vulnerable, "
                    "needs_boat=:boat, priority=:priority, status='awaiting_approval' "
                    "WHERE client_id=:client_id",
                    people=info["people"], vulnerable=int(info["vulnerable"]),
                    boat=int(info["needs_boat"]), priority=agents.priority(info),
                    client_id=r.client_id,
                )
        except Exception as exc:
            logger.error("Report processing failed error=%s", type(exc).__name__)
            with db.transaction() as execute:
                execute("UPDATE incidents SET status='needs_manual_review' "
                        "WHERE client_id=:client_id", client_id=r.client_id)
    return {"received": True}


@router.get("/incidents", dependencies=[Depends(officer)])
def incidents(request: Request):
    with request.app.state.db.transaction() as execute:
        teams = [dict(t) for t in execute("SELECT * FROM teams WHERE available=1")]
        rows = [dict(x) for x in execute("SELECT * FROM incidents ORDER BY priority DESC, id")]
    for row in rows:
        row["recommended"] = (
            agents.recommend(row, teams) if row["status"] == "awaiting_approval" else None
        )
    return rows


@router.post("/incidents/{incident_id}/decision", dependencies=[Depends(officer)])
def decide(incident_id: int, d: Decision, request: Request):
    status = "assigned" if d.approve else "needs_manual_review"
    with request.app.state.db.transaction() as execute:
        if d.approve and d.team_id is None:
            raise HTTPException(422, "Approval requires a team")
        changed = execute(
            "UPDATE incidents SET status=:status, team_id=:team "
            "WHERE id=:id AND status='awaiting_approval' RETURNING needs_boat",
            status=status, team=d.team_id if d.approve else None, id=incident_id,
        ).fetchone()
        if changed is None:
            raise HTTPException(409, "Incident is not awaiting approval")
        if d.approve and execute(
            "UPDATE teams SET available=0 WHERE id=:id AND available=1 "
            "AND (:boat=0 OR has_boat=1) RETURNING id",
            id=d.team_id, boat=changed["needs_boat"],
        ).fetchone() is None:
            raise HTTPException(409, "Team is unavailable or lacks required equipment")
    return {"status": status}
