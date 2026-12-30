from fastapi import APIRouter, HTTPException, Request

from app.api import accounts, environment, operations, geo, risk, agents, realtime
from app.api.contracts import Alert
from app.api.security import audit, notify, require, user
from app.realtime.hub import hub

router=APIRouter(prefix="/v1")
router.include_router(accounts.router)
router.include_router(environment.router)
router.include_router(operations.router)
router.include_router(geo.router)
router.include_router(risk.router)
router.include_router(agents.router)
router.include_router(realtime.router)


@router.get("/notifications",tags=["Notifications"])
def notifications(request: Request):
    account=user(request,False)
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT n.id,n.title,n.body,n.zone_id,n.created_at,CASE WHEN EXISTS("
                                   "SELECT 1 FROM notification_reads r WHERE r.notification_id=n.id AND r.account_id=:actor) "
                                   "THEN 1 ELSE 0 END AS read FROM notifications n WHERE n.recipient_id IS NULL "
                                   "OR n.recipient_id=:actor ORDER BY n.created_at DESC,n.id DESC LIMIT 200",
                                   actor=account["id"] if account else "")]


@router.post("/notifications",status_code=201,tags=["Notifications"])
def publish(body: Alert,request: Request):
    actor=require(request,"admin","officer")
    with request.app.state.db.transaction() as q:
        if body.zone_id:
            environment.check_zone(q,body.zone_id)
        notify(q,body.title,body.body,actor["id"],zone=body.zone_id)
        audit(q,actor["id"],"alert.published",body.zone_id or "all")
    hub.publish_sync("alert.published",{"title":body.title,"zone_id":body.zone_id},channel="public")
    return {"published":True}


@router.put("/notifications/{notification_id}/read",tags=["Notifications"])
def mark_read(notification_id: str,request: Request):
    actor=user(request)
    with request.app.state.db.transaction() as q:
        if not q("SELECT id FROM notifications WHERE id=:id AND (recipient_id IS NULL OR recipient_id=:actor)",
                 id=notification_id,actor=actor["id"]).fetchone():
            raise HTTPException(404,"Notification not found")
        q("INSERT INTO notification_reads(notification_id,account_id) VALUES(:id,:actor) ON CONFLICT DO NOTHING",
          id=notification_id,actor=actor["id"])
    return {"read":True}
