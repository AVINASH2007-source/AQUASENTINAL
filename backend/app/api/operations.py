import json

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.contracts import Allocation, Membership, Progress, Quantity, Report, Resource, Review, Team
from app.api.security import audit, digest, notify, now, require, uid, user
from app.realtime.hub import hub

router = APIRouter(tags=["Incidents, rescue and resources"])
CASE = "id,zone_id,description,landmark,lat,lon,people,emergency,needs_boat,state,created_at,version"
TEAM = "id,name,lat,lon,has_boat,active"
STEPS = {"issued":"acknowledged","acknowledged":"en_route","en_route":"on_scene","on_scene":"completed"}


@router.post("/reports",status_code=201)
def report(body: Report,request: Request):
    account=user(request,False)
    actor=account["id"] if account else None
    expected=request.headers.get("X-Report-Owner")
    if expected and expected!=(actor or "guest"):
        raise HTTPException(401,"Sign in to the original reporting account")
    proof=digest(json.dumps(body.model_dump(),sort_keys=True))
    with request.app.state.db.transaction() as q:
        zone=None
        if body.lat is not None:
            condition=("ST_Covers(boundary,ST_SetSRID(ST_MakePoint(:lon,:lat),4326))"
                       if request.app.state.settings.mode=="postgres" else
                       "south<=:lat AND north>=:lat AND west<=:lon AND east>=:lon")
            rows=list(q("SELECT id FROM risk_zones WHERE "+condition+" LIMIT 2",lat=body.lat,lon=body.lon))
            if len(rows)==1:
                zone=rows[0]["id"]
        row=q("INSERT INTO cases(id,client_id,payload_hash,reporter_id,zone_id,description,landmark,lat,lon,people,"
              "emergency,state,created_at) VALUES(:id,:client,:proof,:actor,:zone,:text,:landmark,:lat,:lon,:people,"
              ":emergency,'received',:at) ON CONFLICT(client_id) DO NOTHING RETURNING id",
              id=uid(),client=body.client_id,proof=proof,actor=actor,zone=zone,text=body.text,
              landmark=body.landmark,lat=body.lat,lon=body.lon,people=body.people,emergency=int(body.emergency),at=now()).fetchone()
        if not row:
            old=q("SELECT payload_hash,reporter_id FROM cases WHERE client_id=:id",id=body.client_id).fetchone()
            if old["payload_hash"]!=proof or old["reporter_id"]!=actor:
                raise HTTPException(409,"Submission key already used")
        else:
            audit(q,actor,"case.received",row["id"])
            hub.publish_sync("incident.created",{"case_id":row["id"],"emergency":body.emergency,"zone_id":zone},channel="staff")
    return {"received":True}


@router.get("/reports")
def my_reports(request: Request):
    actor=user(request)
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT "+CASE+" FROM cases WHERE reporter_id=:id ORDER BY created_at DESC LIMIT 200",id=actor["id"])]


@router.get("/incidents")
def incidents(request: Request, offset: int=Query(0,ge=0), limit: int=Query(500,ge=1,le=500)):
    require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT "+CASE+" FROM cases ORDER BY CASE WHEN state IN ('resolved','closed') THEN 1 ELSE 0 END, emergency DESC,created_at DESC,id LIMIT :limit OFFSET :offset",limit=limit,offset=offset)]


@router.post("/incidents/{case_id}/review")
def review(case_id: str,body: Review,request: Request):
    actor=require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        row=q("UPDATE cases SET state='review',needs_boat=:boat,people=:people,version=version+1 "
              "WHERE id=:id AND version=:version AND state IN ('received','review') RETURNING "+CASE,
              id=case_id,version=body.version,boat=int(body.needs_boat),people=body.people).fetchone()
        if not row:
            raise HTTPException(409,"Case changed or cannot be reviewed")
        audit(q,actor["id"],"case.reviewed",case_id)
    return dict(row)


@router.post("/incidents/{case_id}/close")
def close_case(case_id: str, request: Request):
    actor=require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        row=q("UPDATE cases SET state='closed',version=version+1 WHERE id=:id AND state='resolved' RETURNING id",id=case_id).fetchone()
        if not row:
            raise HTTPException(409,"Only resolved cases can be closed")
        audit(q,actor["id"],"case.closed",case_id)
    return dict(row)


@router.get("/teams")
def teams(request: Request):
    actor=require(request,"admin","officer","responder")
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT t.id,t.name,t.lat,t.lon,t.has_boat,t.active,CASE WHEN EXISTS("
                                   "SELECT 1 FROM allocations a WHERE a.team_id=t.id AND a.state<>'completed') "
                                   "THEN 0 ELSE 1 END AS available FROM rescue_teams t WHERE :staff=1 OR "
                                   "EXISTS(SELECT 1 FROM team_members m WHERE m.team_id=t.id AND m.account_id=:actor) ORDER BY name",
                                   staff=int(actor["role"]!="responder"),actor=actor["id"])]


@router.post("/teams",status_code=201)
def create_team(body: Team,request: Request):
    actor=require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        row=q("INSERT INTO rescue_teams(id,name,lat,lon,has_boat) VALUES(:id,:name,:lat,:lon,:boat) "
              "ON CONFLICT(name) DO NOTHING RETURNING "+TEAM,id=uid(),name=body.name,lat=body.lat,lon=body.lon,boat=int(body.has_boat)).fetchone()
        if not row:
            raise HTTPException(409,"Team exists")
        audit(q,actor["id"],"team.created",row["id"])
    return dict(row)


@router.post("/teams/{team_id}/members")
def member(team_id: str,body: Membership,request: Request):
    actor=require(request,"admin")
    with request.app.state.db.transaction() as q:
        if not q("SELECT id FROM rescue_teams WHERE id=:id AND active=1",id=team_id).fetchone():
            raise HTTPException(404,"Team not found")
        if not q("SELECT id FROM accounts WHERE id=:id AND active=1 AND role='responder'",id=body.account_id).fetchone():
            raise HTTPException(422,"Active responder required")
        q("INSERT INTO team_members(account_id,team_id) VALUES(:account,:team) ON CONFLICT(account_id) "
          "DO UPDATE SET team_id=excluded.team_id",account=body.account_id,team=team_id)
        audit(q,actor["id"],"team.member.changed",body.account_id)
    return {"team_id":team_id,"account_id":body.account_id}


@router.get("/resources")
def resources(request: Request):
    require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT id,name,quantity,reserved FROM resources ORDER BY name")]


@router.post("/resources",status_code=201)
def create_resource(body: Resource,request: Request):
    actor=require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        row=q("INSERT INTO resources(id,name,quantity) VALUES(:id,:name,:quantity) ON CONFLICT(name) "
              "DO NOTHING RETURNING id,name,quantity,reserved",id=uid(),**body.model_dump()).fetchone()
        if not row:
            raise HTTPException(409,"Resource exists")
        audit(q,actor["id"],"resource.created",row["id"])
    return dict(row)


@router.patch("/resources/{resource_id}")
def update_resource(resource_id: str,body: Quantity,request: Request):
    actor=require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        row=q("UPDATE resources SET quantity=:quantity WHERE id=:id AND reserved<=:quantity AND quantity=:expected "
              "RETURNING id,name,quantity,reserved",id=resource_id,quantity=body.quantity,expected=body.expected_quantity).fetchone()
        if not row:
            raise HTTPException(409,"Resource changed or quantity below reservations")
        audit(q,actor["id"],"resource.updated",resource_id)
    return dict(row)


@router.post("/incidents/{case_id}/allocations",status_code=201)
def allocate(case_id: str,body: Allocation,request: Request):
    actor=require(request,"admin","officer")
    allocation_id=uid()
    with request.app.state.db.transaction() as q:
        case=q("UPDATE cases SET state='assigned',version=version+1 WHERE id=:id AND version=:version "
               "AND state='review' RETURNING needs_boat,reporter_id",id=case_id,version=body.version).fetchone()
        if not case:
            raise HTTPException(409,"Review or refresh the case first")
        # Row lock serializes competing assignments, partial unique indexes provide a second guard.
        team=q("UPDATE rescue_teams SET active=active WHERE id=:id AND active=1 AND (:boat=0 OR has_boat=1) "
               "RETURNING id",id=body.team_id,boat=case["needs_boat"]).fetchone()
        if not team or q("SELECT id FROM allocations WHERE team_id=:id AND state<>'completed'",id=body.team_id).fetchone():
            raise HTTPException(409,"Team unavailable or unsuitable")
        if not q("SELECT account_id FROM team_members WHERE team_id=:id",id=body.team_id).fetchone():
            raise HTTPException(409,"Team requires a responder")
        q("INSERT INTO allocations(id,case_id,team_id,officer_id,state,created_at,updated_at) "
          "VALUES(:id,:case,:team,:actor,'issued',:at,:at)",id=allocation_id,case=case_id,team=body.team_id,actor=actor["id"],at=now())
        for resource,amount in sorted(body.resources.items()):
            if not q("UPDATE resources SET reserved=reserved+:amount WHERE id=:id AND quantity-reserved>=:amount RETURNING id",
                     id=resource,amount=amount).fetchone():
                raise HTTPException(409,"Insufficient available inventory")
            q("INSERT INTO reservations(allocation_id,resource_id,quantity) VALUES(:id,:resource,:amount)",
              id=allocation_id,resource=resource,amount=amount)
        for m in q("SELECT account_id FROM team_members WHERE team_id=:id",id=body.team_id):
            notify(q,"Assignment issued","Review your rescue dashboard.",actor["id"],m["account_id"])
        if case["reporter_id"]:
            notify(q,"Report assigned","An officer assigned your case. Await team acknowledgement.",actor["id"],case["reporter_id"])
        audit(q,actor["id"],"allocation.issued",allocation_id)
    hub.publish_sync("allocation.issued",{"allocation_id":allocation_id,"case_id":case_id,"team_id":body.team_id},channel="staff")
    return {"id":allocation_id,"state":"issued"}


@router.get("/allocations")
def allocations(request: Request, offset: int=Query(0,ge=0), limit: int=Query(500,ge=1,le=500)):
    actor=require(request,"admin","officer","responder")
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT a.*,t.name AS team_name,c.description,c.landmark,c.people,c.lat,c.lon "
                                   "FROM allocations a JOIN cases c ON c.id=a.case_id JOIN rescue_teams t ON t.id=a.team_id "
                                   "WHERE :staff=1 OR EXISTS(SELECT 1 FROM team_members m WHERE m.team_id=a.team_id "
                                   "AND m.account_id=:actor) ORDER BY CASE WHEN a.state='completed' THEN 1 ELSE 0 END,a.created_at DESC,a.id LIMIT :limit OFFSET :offset",
                                   staff=int(actor["role"]!="responder"),actor=actor["id"],limit=limit,offset=offset)]


@router.post("/allocations/{allocation_id}/progress")
def progress(allocation_id: str,body: Progress,request: Request):
    actor=require(request,"responder")
    with request.app.state.db.transaction() as q:
        row=q("SELECT a.id,a.state,a.case_id FROM allocations a JOIN team_members m ON m.team_id=a.team_id "
              "WHERE a.id=:id AND m.account_id=:actor",id=allocation_id,actor=actor["id"]).fetchone()
        if not row:
            raise HTTPException(404,"Assignment not found")
        if STEPS.get(row["state"])!=body.state:
            raise HTTPException(409,"Invalid assignment transition")
        if not q("UPDATE allocations SET state=:state,updated_at=:at WHERE id=:id AND state=:previous RETURNING id",
                 id=allocation_id,state=body.state,at=now(),previous=row["state"]).fetchone():
            raise HTTPException(409,"Assignment changed")
        case=q("UPDATE cases SET state=:state,version=version+1 WHERE id=:id RETURNING reporter_id",
               id=row["case_id"],state="resolved" if body.state=="completed" else "in_progress").fetchone()
        if body.state=="completed":
            for res in q("SELECT resource_id,quantity FROM reservations WHERE allocation_id=:id ORDER BY resource_id",id=allocation_id):
                q("UPDATE resources SET reserved=reserved-:n WHERE id=:id",id=res["resource_id"],n=res["quantity"])
        if case["reporter_id"]:
            notify(q,"Assignment updated",body.state.replace("_"," "),actor["id"],case["reporter_id"])
        audit(q,actor["id"],"allocation."+body.state,allocation_id)
    hub.publish_sync("allocation.updated",{"allocation_id":allocation_id,"case_id":row["case_id"],"state":body.state},channel="staff")
    return {"state":body.state}


@router.get("/incidents/{case_id}/recommend")
def recommend_for_case(case_id: str, request: Request):
    """Run deterministic specialist agents on a persisted case without pausing/mutating."""
    require(request, "admin", "officer")
    db = request.app.state.db
    with db.transaction() as q:
        case = q(
            "SELECT id,zone_id,description,landmark,lat,lon,people,emergency,needs_boat,state,created_at,version "
            "FROM cases WHERE id=:id",
            id=case_id,
        ).fetchone()
    if not case:
        raise HTTPException(404, "Case not found")

    from app.intelligence.agents import specialists
    from app.intelligence.agents.state import WorkflowState

    state: WorkflowState = {
        "case_id": case["id"],
        "zone_id": case["zone_id"],
        "report_text": case["description"],
        "report_lat": case["lat"],
        "report_lon": case["lon"],
        "report_people": case["people"],
        "report_emergency": bool(case["emergency"]),
        "reported_at": case["created_at"],
    }
    emerg, _ = specialists.run_emergency_assessment_agent(state)
    state["emergency_assessment"] = emerg
    flood, _ = specialists.run_flood_intelligence_agent(state, db)
    state["flood_intelligence"] = flood
    verif, _ = specialists.run_verification_agent(state, db)
    state["verification_result"] = verif
    geo, _ = specialists.run_geospatial_intelligence_agent(state, db)
    state["geospatial_intelligence"] = geo
    alloc, _ = specialists.run_resource_allocation_agent(state, db)
    state["resource_allocation"] = alloc
    comm, _ = specialists.run_communication_agent(state)

    return {
        "case_id": case_id,
        "case_state": case["state"],
        "emergency_assessment": emerg,
        "flood_intelligence": flood,
        "verification_result": verif,
        "geospatial_intelligence": geo,
        "resource_allocation": alloc,
        "communication_plan": comm,
    }


@router.get("/incidents/{case_id}/timeline")
def case_timeline(case_id: str, request: Request):
    """Return persisted end-to-end lifecycle events for a case."""
    actor = user(request)
    with request.app.state.db.transaction() as q:
        case = q(
            "SELECT id,reporter_id,zone_id,description,state,emergency,needs_boat,people,created_at,version "
            "FROM cases WHERE id=:id",
            id=case_id,
        ).fetchone()
        if not case:
            raise HTTPException(404, "Case not found")
        if actor["role"] == "citizen" and case["reporter_id"] != actor["id"]:
            raise HTTPException(403, "Forbidden")
        if actor["role"] == "responder":
            assigned = q(
                "SELECT a.id FROM allocations a JOIN team_members m ON m.team_id=a.team_id "
                "WHERE a.case_id=:cid AND m.account_id=:aid LIMIT 1",
                cid=case_id,
                aid=actor["id"],
            ).fetchone()
            if not assigned:
                raise HTTPException(403, "Forbidden")

        allocs = [
            dict(r)
            for r in q(
                "SELECT a.id,a.team_id,t.name AS team_name,a.state,a.created_at,a.updated_at "
                "FROM allocations a JOIN rescue_teams t ON t.id=a.team_id "
                "WHERE a.case_id=:cid ORDER BY a.created_at ASC",
                cid=case_id,
            ).fetchall()
        ]
        runs = [
            dict(r)
            for r in q(
                "SELECT id,status,priority_level,priority_score,decision_note,created_at,updated_at "
                "FROM agent_runs WHERE case_id=:cid ORDER BY created_at ASC",
                cid=case_id,
            ).fetchall()
        ]
        entity_ids = [case_id] + [a["id"] for a in allocs] + [r["id"] for r in runs]
        events = []
        for eid in entity_ids:
            for ev in q(
                "SELECT action,entity_id,created_at FROM audit_events WHERE entity_id=:eid ORDER BY created_at ASC",
                eid=eid,
            ).fetchall():
                events.append(dict(ev))
        events.sort(key=lambda e: e["created_at"])

    return {
        "case": dict(case),
        "allocations": allocs,
        "agent_runs": runs,
        "audit_events": events,
    }
