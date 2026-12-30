import os
import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response

from app.api.contracts import Credentials, Profile, Registration, UserUpdate
from app.api.security import (COOKIE, DUMMY, SESSION_SECONDS, audit, digest, email_key, now,
                              password_hash, public_account, require, throttle, uid, user, verify_password)

router = APIRouter(tags=["Authentication and users"])


def insert_account(q, body, role):
    row = q("INSERT INTO accounts(id,email,name,password_hash,role,created_at) "
            "VALUES(:id,:email,:name,:password,:role,:at) ON CONFLICT(email) DO NOTHING "
            "RETURNING id,email,name,role,active,area_id",
            id=uid(), email=email_key(body.email), name=body.name,
            password=password_hash(body.password), role=role, at=now()).fetchone()
    if not row:
        raise HTTPException(409,"Email already registered")
    return public_account(row)


def set_session(request, response, q, account_id):
    current = request.cookies.get(COOKIE)
    if current:
        q("DELETE FROM auth_sessions WHERE token_hash=:hash",hash=digest(current))
    q("DELETE FROM auth_sessions WHERE expires_at<=:now",now=int(time.time()))
    token = secrets.token_urlsafe(32)
    q("INSERT INTO auth_sessions(token_hash,account_id,expires_at) VALUES(:hash,:id,:expiry)",
      hash=digest(token),id=account_id,expiry=int(time.time())+SESSION_SECONDS)
    secure = request.app.state.settings.mode == "postgres" and os.getenv("SESSION_SECURE","1")!="0"
    response.set_cookie(COOKIE,token,max_age=SESSION_SECONDS,httponly=True,secure=secure,samesite="strict",path="/")


@router.post("/auth/register",status_code=201)
def register(body: Registration,request: Request,response: Response):
    ip=request.client.host if request.client else "unknown"
    with request.app.state.db.transaction() as q:
        allowed=throttle(q,"registration:"+ip,20)
    if not allowed:
        raise HTTPException(429,"Too many registration attempts. Try again later.")
    with request.app.state.db.transaction() as q:
        account=insert_account(q,body,"citizen")
        set_session(request,response,q,account["id"])
        audit(q,account["id"],"register",account["id"])
    return account


@router.post("/auth/login")
def login(body: Credentials,request: Request,response: Response):
    email=email_key(body.email)
    ip=request.client.host if request.client else "unknown"
    with request.app.state.db.transaction() as q:
        # Commit throttling even when verification fails.
        by_email=throttle(q,"email:"+email,20)
        by_ip=throttle(q,"ip:"+ip,20)
        allowed=by_email and by_ip
        row=q("SELECT * FROM accounts WHERE email=:email",email=email).fetchone()
    if not allowed:
        raise HTTPException(429,"Too many login attempts. Try again later.")
    verified=verify_password(body.password,row["password_hash"] if row else DUMMY)
    if not verified or not row or not row["active"]:
        raise HTTPException(401,"Invalid credentials")
    if body.portal == "citizen" and row["role"] != "citizen":
        raise HTTPException(403,"This account belongs to Disaster Intelligence / Authority. Please sign in through the Disaster Intelligence portal.")
    if body.portal == "authority" and row["role"] == "citizen":
        raise HTTPException(403,"Citizen accounts cannot sign in to the Disaster Intelligence portal. Please use the Citizen portal.")
    with request.app.state.db.transaction() as q:
        set_session(request,response,q,row["id"])
        audit(q,row["id"],"login",row["id"])
    return public_account(row)


@router.get("/me")
def me(request: Request):
    return user(request)


@router.patch("/me")
def update_profile(body: Profile,request: Request):
    account=user(request)
    with request.app.state.db.transaction() as q:
        if body.area_id and not q("SELECT id FROM risk_zones WHERE id=:id",id=body.area_id).fetchone():
            raise HTTPException(422,"Unknown risk zone")
        row=q("UPDATE accounts SET name=:name,area_id=:area WHERE id=:id "
              "RETURNING id,email,name,role,active,area_id",name=body.name,area=body.area_id,id=account["id"]).fetchone()
    return public_account(row)


@router.post("/auth/logout")
def logout(request: Request,response: Response):
    token=request.cookies.get(COOKIE)
    if token:
        with request.app.state.db.transaction() as q:
            q("DELETE FROM auth_sessions WHERE token_hash=:hash",hash=digest(token))
    response.delete_cookie(COOKIE,path="/")
    return {"signed_out":True}


@router.get("/users")
def users(request: Request):
    require(request,"admin")
    with request.app.state.db.transaction() as q:
        return [public_account(r) for r in q("SELECT * FROM accounts ORDER BY created_at DESC LIMIT 500")]


@router.patch("/users/{account_id}")
def update_user(account_id: str,body: UserUpdate,request: Request):
    actor=require(request,"admin")
    if actor["id"]==account_id:
        raise HTTPException(409,"Cannot change your own administrative access")
    with request.app.state.db.transaction() as q:
        row=q("UPDATE accounts SET role=:role,active=:active WHERE id=:id "
              "RETURNING id,email,name,role,active,area_id",role=body.role,active=int(body.active),id=account_id).fetchone()
        if not row:
            raise HTTPException(404,"User not found")
        q("DELETE FROM auth_sessions WHERE account_id=:id",id=account_id)
        if body.role!="responder" or not body.active:
            q("DELETE FROM team_members WHERE account_id=:id",id=account_id)
        audit(q,actor["id"],"user.access.changed",account_id)
    return public_account(row)
