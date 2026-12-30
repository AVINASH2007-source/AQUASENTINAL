from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.geo import providers, spatial
from tests.test_v1 import system, create, citizen, BASE

GEO=BASE+"geo/"
BBOX="s=12.9&w=80&n=13.1&e=80.2"


def test_geospatial_queries(system):
    app,admin=system
    z=create(admin,"risk-zones",dict(name=str(uuid4()),south=12.9,west=80.0,north=13.0,east=80.2))
    rows=admin.get(GEO+"zones?"+BBOX).json()["items"]
    assert z["id"] in [r["id"] for r in rows]
    assert admin.get(GEO+"zones?s=14&w=80&n=15&e=81").json()["items"]==[]
    assert admin.get(GEO+"zones?s=14&w=80&n=12&e=81").status_code==422
    c,_=citizen(app)
    for lat in [12.95,12.951,14.0]:
        create(c,"reports",dict(client_id=str(uuid4()),text="Geo test",lat=lat,lon=80.1,emergency=True))
    assert c.get(GEO+"incidents?"+BBOX).status_code==403
    clusters=admin.get(GEO+"incidents?"+BBOX).json()["items"]
    assert sum(r["count"] for r in clusters)==2
    team=create(admin,"teams",dict(name=str(uuid4()),has_boat=True))
    payload={"lat":12.95,"lon":80.1}
    assert c.put(GEO+"teams/"+team["id"]+"/position",json=payload).status_code==403
    assert admin.put(GEO+"teams/"+team["id"]+"/position",json=payload).status_code==200
    nearby=admin.get(GEO+"teams?"+BBOX+"&lat=12.95&lon=80.1&radius_m=100").json()["items"]
    assert any(r["id"]==team["id"] and r["recorded_at"] and r["distance_m"]==0 for r in nearby)
    assert not any(r["id"]==team["id"] for r in admin.get(GEO+"teams?"+BBOX+"&lat=13&lon=80.1&radius_m=100").json()["items"])
    assert c.get(GEO+"teams?"+BBOX).status_code==403


def test_adapter_contracts_and_route_risk(system,monkeypatch):
    _,admin=system
    monkeypatch.setenv("GEO_EXTERNAL","1")
    z=create(admin,"risk-zones",dict(name=str(uuid4()),south=12.9,west=80.0,north=13.0,east=80.2))
    now=datetime.now(timezone.utc)
    create(admin,"predictions",dict(zone_id=z["id"],issued_at=(now-timedelta(minutes=1)).isoformat(),
        valid_at=(now+timedelta(hours=1)).isoformat(),depth_cm=25,band="High",source="Fixture",uncertainty="Test only"))
    def fixture(url,params,**kw):
        if "/search" in url:
            return {"results":[{"name":"Chennai","admin1":"Tamil Nadu","latitude":13.08,"longitude":80.27}]}
        if "/elevation" in url:
            return {"elevation":[1,2,3,4,5,6,7,8,9]}
        if "/forecast" in url:
            hour=now.replace(minute=0,second=0,microsecond=0)
            return [{"hourly":{"time":[(hour-timedelta(hours=i)).isoformat()[:16] for i in range(23,-1,-1)],"rain":[1]*24}}]*9
        if "overpass" in url:
            return {"elements":[{"id":1,"tags":{"waterway":"river","flood_prone":"yes"},"geometry":[{"lat":12.95,"lon":80.1},{"lat":12.96,"lon":80.12}]}]}
        return {"code":"Ok","routes":[{"geometry":{"type":"LineString","coordinates":[[79.99,12.95],[80.21,12.95]]},"distance":24000,"duration":1800}]}
    monkeypatch.setattr(providers,"fetch",fixture)
    assert admin.get(GEO+"search?name=Chennai").json()["items"][0]["name"]=="Chennai"
    rain=admin.get(GEO+"rainfall?"+BBOX).json()
    assert rain["items"][0]["mm"]==24
    terrain=admin.get(GEO+"terrain?"+BBOX).json()
    assert terrain["items"][0]["relative_low"] and not terrain["items"][-1]["relative_low"]
    assert admin.get(GEO+"waterways?"+BBOX).json()["features"][0]["properties"]["flood_tag"]
    route=admin.get(GEO+"route?start_lat=12.95&start_lon=79.99&end_lat=12.95&end_lon=80.21").json()
    assert z["name"] in route["items"][0]["known_high_risk_intersections"]
    assert route["items"][0]["status"]=="avoid_known_high_risk"
    monkeypatch.setenv("GEO_EXTERNAL","0")
    assert admin.get(GEO+"search?name=Chennai").status_code==503


def test_spatial_math():
    assert 110000<spatial.distance_m(0,0,0,1)<112000
    z={"south":0,"west":0,"north":1,"east":1}
    assert spatial.segment_hits([-1,.5],[2,.5],z)
    assert not spatial.segment_hits([-1,2],[2,2],z)


def test_missing_rain_is_unknown(monkeypatch):
    monkeypatch.setattr(providers,"fetch",lambda *a,**kw:[{"hourly":{"time":[],"rain":[]}}]*9)
    assert all(r["mm"] is None for r in providers.rainfall(providers.points(12,80,12.1,80.1)))
