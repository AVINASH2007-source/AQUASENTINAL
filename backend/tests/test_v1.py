import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.contracts import Registration
from app.api.accounts import insert_account
from app.core.config import Settings
from app.main import create_app

PASSWORD="A-long-test-password!"
HEADERS={"X-Vellamai-Request":"1"}
BASE="/api/v1/"


@pytest.fixture
def system(tmp_path):
    mode="postgres" if os.getenv("TEST_POSTGRES")=="1" else "demo"
    app=create_app(Settings(mode=mode,demo_file=tmp_path/"test.db"))
    with TestClient(app,headers=HEADERS) as admin:
        with app.state.db.transaction() as q:
            owner=insert_account(q,Registration(email=f"{uuid4()}@example.test",name="Admin",password=PASSWORD),"admin")
        assert admin.post(BASE+"auth/login",json={"email":owner["email"],"password":PASSWORD}).status_code==200
        # HTTPS base URL also works with secure session cookies in PostgreSQL.
        with TestClient(app,headers=HEADERS,base_url="https://testserver") as client:
            assert client.post(BASE+"auth/login",json={"email":owner["email"],"password":PASSWORD}).status_code==200
            yield app,client


def create(client,path,data,code=201):
    r=client.post(BASE+path,json=data)
    assert r.status_code==code,r.text
    return r.json()


def citizen(app):
    account=TestClient(app,headers=HEADERS,base_url="https://testserver")
    data=create(account,"auth/register",{"email":f"{uuid4()}@example.test","password":PASSWORD,"name":"Citizen"})
    return account,data


def zone(client):
    return create(client,"risk-zones",dict(name=str(uuid4()),south=12.9,west=80.0,north=13.0,east=80.2))


def test_auth_scope_and_revocation(system):
    app,admin=system
    c,u=citizen(app)
    assert c.get(BASE+"me").json()["role"]=="citizen"
    assert c.get(BASE+"users").status_code==403
    assert c.get(BASE+"incidents").status_code==403
    assert c.post(BASE+"resources",json={"name":"Boat","quantity":2}).status_code==403
    assert c.patch(BASE+"me",json={"name":"New name","area_id":None,"role":"admin"}).status_code==422
    assert admin.patch(BASE+"users/"+u["id"],json={"role":"responder","active":True}).status_code==200
    assert c.get(BASE+"me").status_code==401
    assert c.post(BASE+"auth/login",json={"email":u["email"],"password":PASSWORD}).status_code==200
    assert c.get(BASE+"me").json()["role"]=="responder"
    assert c.post(BASE+"auth/logout").status_code==200
    assert c.get(BASE+"me").status_code==401
    assert c.post(BASE+"auth/login",headers={"X-Vellamai-Request":""},json={"email":u["email"],"password":PASSWORD}).status_code==403
    with app.state.db.transaction() as q:
        row=q("SELECT password_hash FROM accounts WHERE id=:id",id=u["id"]).fetchone()
        assert PASSWORD not in row["password_hash"]


def test_observations_and_forecasts(system):
    _,admin=system
    z=zone(admin)
    observed=datetime.now(timezone.utc)-timedelta(minutes=10)
    for kind,value in [("rainfall",25),("water_level",10),("weather",28)]:
        create(admin,"observations",dict(zone_id=z["id"],kind=kind,value=value,source="Test gauge",observed_at=observed.isoformat()))
    payload=dict(zone_id=z["id"],issued_at=observed.isoformat(),valid_at=(observed+timedelta(hours=2)).isoformat(),
                 depth_cm=15,band="Moderate",source="Test model",uncertainty="Fixture only")
    create(admin,"predictions",payload)
    assert admin.post(BASE+"predictions",json=payload).status_code==409
    record=next(r for r in admin.get(BASE+"risk-zones").json() if r["id"]==z["id"])
    assert record["rainfall"]["value"]==25
    assert record["prediction"]["depth_cm"]==15
    assert admin.post(BASE+"observations",json=dict(zone_id=z["id"],kind="rainfall",value=-1,source="Test",observed_at=observed.isoformat())).status_code==422


def test_transactional_dispatch_and_access(system):
    app,admin=system
    c,u=citizen(app)
    r,member=citizen(app)
    other,_=citizen(app)
    z=zone(admin)
    payload=dict(client_id=str(uuid4()),text="Fixture flood report",emergency=True,people=4,lat=12.95,lon=80.1)
    assert create(c,"reports",payload)=={"received":True}
    assert create(c,"reports",payload)=={"received":True}
    assert other.post(BASE+"reports",json=payload).status_code==409
    assert c.post(BASE+"reports",json={**payload,"text":"changed"}).status_code==409
    case=c.get(BASE+"reports").json()[0]
    assert case["zone_id"]==z["id"] or os.getenv("TEST_POSTGRES")=="1"
    assert other.get(BASE+"reports").json()==[]
    reviewed=create(admin,"incidents/"+case["id"]+"/review",dict(version=case["version"],needs_boat=True,people=4),200)
    team=create(admin,"teams",dict(name=str(uuid4()),has_boat=True))
    resource=create(admin,"resources",dict(name=str(uuid4()),quantity=5))
    assert admin.patch(BASE+"users/"+member["id"],json={"role":"responder","active":True}).status_code==200
    assert r.post(BASE+"auth/login",json={"email":member["email"],"password":PASSWORD}).status_code==200
    create(admin,"teams/"+team["id"]+"/members",{"account_id":member["id"]},200)
    route="incidents/"+case["id"]+"/allocations"
    bad=dict(version=reviewed["version"],team_id=team["id"],resources={resource["id"]:6})
    assert admin.post(BASE+route,json=bad).status_code==409
    good={**bad,"resources":{resource["id"]:4}}
    job=create(admin,route,good)
    assert admin.post(BASE+route,json=good).status_code==409
    assert c.get(BASE+"allocations").status_code==403
    assert len(r.get(BASE+"allocations").json())==1
    assert r.post(BASE+"allocations/"+job["id"]+"/progress",json={"state":"completed"}).status_code==409
    assert admin.patch(BASE+"resources/"+resource["id"],json={"quantity":3,"expected_quantity":5}).status_code==409
    for state in ["acknowledged","en_route","on_scene","completed"]:
        create(r,"allocations/"+job["id"]+"/progress",{"state":state},200)
    res=next(x for x in admin.get(BASE+"resources").json() if x["id"]==resource["id"])
    assert res["reserved"]==0
    assert c.get(BASE+"reports").json()[0]["state"]=="resolved"
    assert c.get(BASE+"notifications").json()
    n=c.get(BASE+"notifications").json()[0]
    assert c.put(BASE+"notifications/"+n["id"]+"/read").status_code==200
    assert other.put(BASE+"notifications/"+n["id"]+"/read").status_code==404
    assert create(admin,"incidents/"+case["id"]+"/close",None,200)
    assert admin.get(BASE+"analytics").json()["cases_by_state"]["closed"]>=1

def test_two_officers_cannot_assign_one_team(system):
    app,admin=system
    responder,member=citizen(app)
    assert admin.patch(BASE+"users/"+member["id"],json={"role":"responder","active":True}).status_code==200
    team=create(admin,"teams",dict(name=str(uuid4()),has_boat=False))
    create(admin,"teams/"+team["id"]+"/members",{"account_id":member["id"]},200)
    citizen_client,_=citizen(app)
    cases=[]
    for i in range(2):
        create(citizen_client,"reports",dict(client_id=str(uuid4()),text=f"Race fixture {i}",emergency=True))
    for case in citizen_client.get(BASE+"reports").json():
        cases.append(create(admin,"incidents/"+case["id"]+"/review",dict(version=case["version"],needs_boat=False),200))
    def assign(case):
        return admin.post(BASE+"incidents/"+case["id"]+"/allocations",json={"version":case["version"],"team_id":team["id"]}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(assign,cases))==[201,409]


def test_openapi_describes_cookie_and_header(system):
    _,admin=system
    docs=admin.get("/openapi.json").json()
    assert docs["components"]["securitySchemes"]["SessionCookie"]["in"]=="cookie"
    operation=docs["paths"][BASE+"incidents/{case_id}/review"]["post"]
    assert operation["security"]==[{"SessionCookie":[]}]
    assert any(p["name"]=="X-Vellamai-Request" for p in operation["parameters"])
