import json
import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from app.api.contracts import Input
from app.api.security import audit, now, require
from app.geo import providers, spatial

router=APIRouter(prefix="/geo",tags=["Geospatial intelligence"])


class Bounds:
    def __init__(self,s:float=Query(ge=-90,le=90),w:float=Query(ge=-180,le=180),
                 n:float=Query(ge=-90,le=90),e:float=Query(ge=-180,le=180)):
        if not s<n or not w<e:
            raise HTTPException(422,"Invalid geographic extent")
        self.s,self.w,self.n,self.e=s,w,n,e
    def params(self):
        return vars(self)
    def local(self):
        if self.n-self.s>.20000001 or self.e-self.w>.20000001:
            raise HTTPException(422,"Select a local extent at most 0.2 degrees wide")
        return self.s,self.w,self.n,self.e


def external(request):
    if os.getenv("GEO_EXTERNAL", "1" if request.app.state.settings.mode=="demo" else "0")!="1":
        raise HTTPException(503,"External geospatial providers disabled by deployment configuration")


@router.get("/search")
def search(request:Request,name:str=Query(min_length=2,max_length=100)):
    external(request)
    data=providers.fetch(os.getenv("GEO_SEARCH_URL","https://geocoding-api.open-meteo.com/v1/search"),
                         {"name":name,"count":10,"countryCode":"IN","language":"en"},ttl=86400)
    return {"source":"GeoNames via Open-Meteo","status":"actual","items":[
        {"name":r["name"],"region":r.get("admin1"),"lat":r["latitude"],"lon":r["longitude"]}
        for r in data.get("results",[]) if "latitude" in r and "longitude" in r and "name" in r]}


def exercise_points(request, b):
    if not request.app.state.settings.hackathon_mode:
        raise HTTPException(503, "Provider unavailable; no substitute data")
    b.local()
    with request.app.state.db.transaction() as q:
        return [dict(r) for r in q("SELECT id,name,(south+north)/2 AS lat,(west+east)/2 AS lon FROM risk_zones "
                                   "WHERE west<=:e AND east>=:w AND south<=:n AND north>=:s", **b.params())]


@router.get("/rainfall")
def rainfall(request:Request,b:Bounds=Depends()):
    external(request)
    try:
        return {"status":"actual_model_data","source":"Open-Meteo weather model; preceding 24 hourly rain estimates (mm)",
                "items":providers.rainfall(providers.points(*b.local()))}
    except HTTPException as exc:
        if exc.status_code != 503 or not request.app.state.settings.hackathon_mode:
            raise
        from app.intelligence.weather_feed import SOURCE
        points=exercise_points(request,b)
        with request.app.state.db.transaction() as q:
            items=[]
            for point in points:
                source=SOURCE if q("SELECT id FROM observations WHERE zone_id=:id AND source=:source LIMIT 1",id=point["id"],source=SOURCE).fetchone() else "DEMO-SIMULATED-EXERCISE"
                readings=q("SELECT value,observed_at FROM observations WHERE zone_id=:id AND kind='rainfall' AND source=:source ORDER BY observed_at DESC LIMIT 24",id=point["id"],source=source).fetchall()
                if readings:
                    items.append({"lat":point["lat"],"lon":point["lon"],"mm":round(sum(r["value"] for r in readings),1),
                                  "valid_at":readings[0]["observed_at"]})
        return {"status":"exercise_fallback","source":"EXERCISE fallback: latest stored up-to-24 hourly samples (may be simulated or stale)", "items":items}


@router.get("/terrain")
def terrain(request:Request,b:Bounds=Depends()):
    external(request)
    try:
        return {"status":"actual_dem_samples","source":"Copernicus DEM GLO-90 via Open-Meteo; relative-low and gradient are derived sample metrics, not flood predictions",
                "items":providers.terrain(providers.points(*b.local()))}
    except HTTPException as exc:
        if exc.status_code != 503 or not request.app.state.settings.hackathon_mode:
            raise
        from app.intelligence.weather_feed import DEMO_TERRAIN
        items=[]
        for point in exercise_points(request,b):
            if point["name"] in DEMO_TERRAIN:
                elevation,slope,_=DEMO_TERRAIN[point["name"]]
                items.append({"lat":point["lat"],"lon":point["lon"],"elevation_m":elevation,
                              "relative_low":elevation<8,"max_sample_gradient_pct":slope})
        return {"status":"exercise_fallback","source":"SIMULATED terrain samples; not surveyed elevations", "items":items}


@router.get("/waterways")
def water(request:Request,b:Bounds=Depends()):
    external(request)
    return {"status":"actual_osm","source":"OpenStreetMap contributors via Overpass; flood-tagged ways are incomplete mapped reports, not verified hazard boundaries",
            **providers.waterways(*b.local())}


@router.get("/zones")
def zones(request:Request,b:Bounds=Depends()):
    where=("ST_Intersects(boundary,ST_MakeEnvelope(:w,:s,:e,:n,4326))"
           if request.app.state.settings.mode=="postgres" else "west<=:e AND east>=:w AND south<=:n AND north>=:s")
    with request.app.state.db.transaction() as q:
        rows=[dict(r) for r in q("SELECT id,name,south,west,north,east FROM risk_zones WHERE "+where+" ORDER BY name LIMIT 501",**b.params())]
        if len(rows)>500:
            raise HTTPException(422,"Zoom in to display fewer zones")
        for row in rows:
            prediction=q("SELECT band,source,valid_at,issued_at,uncertainty FROM predictions WHERE zone_id=:id AND valid_at>:at "
                         "ORDER BY issued_at DESC,valid_at ASC LIMIT 1",id=row["id"],at=now()).fetchone()
            row["prediction"]=dict(prediction) if prediction else None
            ml_row=q("SELECT id,risk_band,risk_score,confidence,model_name,model_version,data_provenance,"
                     "is_validated,is_synthetic_input,assessed_at FROM risk_assessments "
                     "WHERE zone_id=:id ORDER BY assessed_at DESC,id DESC LIMIT 1",id=row["id"]).fetchone()
            row["latest_assessment"]=dict(ml_row) if ml_row else None
            row["geometry"]={"type":"Polygon","coordinates":[[[row["west"],row["south"]],[row["east"],row["south"]],
                [row["east"],row["north"]],[row["west"],row["north"]],[row["west"],row["south"]]]]}
    return {"status":"database_records","items":rows}


@router.get("/incidents")
def incidents(request:Request,b:Bounds=Depends()):
    require(request,"admin","officer")
    condition=("ST_Intersects(location,ST_MakeEnvelope(:w,:s,:e,:n,4326))"
               if request.app.state.settings.mode=="postgres" else "lat BETWEEN :s AND :n AND lon BETWEEN :w AND :e")
    with request.app.state.db.transaction() as q:
        rows=[dict(r) for r in q("SELECT lat,lon,emergency FROM cases WHERE state NOT IN ('closed','resolved') AND "+condition+" LIMIT 5001",**b.params())]
    if len(rows)>5000:
        raise HTTPException(422,"Zoom in to cluster more than 5000 cases")
    return {"status":"database_records","items":spatial.clusters(rows,**b.params())}


@router.get("/teams")
def teams(request:Request,b:Bounds=Depends(),lat:float|None=Query(None,ge=-90,le=90),lon:float|None=Query(None,ge=-180,le=180),
          radius_m:float=Query(10000,gt=0,le=100000)):
    require(request,"admin","officer")
    if (lat is None)!=(lon is None):
        raise HTTPException(422,"Provide both proximity coordinates")
    postgres=request.app.state.settings.mode=="postgres"
    condition=("ST_Intersects(t.location,ST_MakeEnvelope(:w,:s,:e,:n,4326))" if postgres
               else "t.lat BETWEEN :s AND :n AND t.lon BETWEEN :w AND :e")
    params=b.params()
    if postgres and lat is not None:
        condition+=" AND ST_DWithin(t.location::geography,ST_SetSRID(ST_MakePoint(:lon,:lat),4326)::geography,:radius)"
        params.update(lat=lat,lon=lon,radius=radius_m)
    with request.app.state.db.transaction() as q:
        rows=[dict(r) for r in q("SELECT t.id,t.name,t.lat,t.lon,t.has_boat,p.recorded_at, "
             "CASE WHEN EXISTS(SELECT 1 FROM allocations a WHERE a.team_id=t.id AND a.state<>'completed') THEN 0 ELSE 1 END AS available "
             "FROM rescue_teams t LEFT JOIN team_location_times p ON p.team_id=t.id WHERE t.active=1 AND "+condition+" LIMIT 501",**params)]
    if len(rows)>500:
        raise HTTPException(422,"Zoom in to display fewer teams")
    if lat is not None:
        for row in rows:
            row["distance_m"]=round(spatial.distance_m(lat,lon,row["lat"],row["lon"]))
        rows=sorted([r for r in rows if postgres or r["distance_m"]<=radius_m],key=lambda r:r["distance_m"])
    return {"status":"database_records","items":rows}


class Position(Input):
    lat:float=Field(ge=-90,le=90)
    lon:float=Field(ge=-180,le=180)


@router.put("/teams/{team_id}/position")
def position(team_id:str,body:Position,request:Request):
    actor=require(request,"admin","officer","responder")
    with request.app.state.db.transaction() as q:
        if actor["role"]=="responder" and not q("SELECT account_id FROM team_members WHERE team_id=:id AND account_id=:actor",id=team_id,actor=actor["id"]).fetchone():
            raise HTTPException(404,"Team not found")
        if not q("UPDATE rescue_teams SET lat=:lat,lon=:lon WHERE id=:id AND active=1 RETURNING id",id=team_id,**body.model_dump()).fetchone():
            raise HTTPException(404,"Team not found")
        stamp=now()
        q("INSERT INTO team_location_times(team_id,recorded_at) VALUES(:id,:at) ON CONFLICT(team_id) DO UPDATE SET recorded_at=excluded.recorded_at",id=team_id,at=stamp)
        audit(q,actor["id"],"team.position.updated",team_id)
    return {"recorded_at":stamp,**body.model_dump()}


@router.get("/route")
def route(request:Request,start_lat:float=Query(ge=-90,le=90),start_lon:float=Query(ge=-180,le=180),
          end_lat:float=Query(ge=-90,le=90),end_lon:float=Query(ge=-180,le=180)):
    require(request,"admin","officer")
    external(request)
    if spatial.distance_m(start_lat,start_lon,end_lat,end_lon)>100000:
        raise HTTPException(422,"Route endpoints must be within 100 km")
    base=os.getenv("GEO_OSRM_URL","https://router.project-osrm.org/route/v1/driving").rstrip("/")
    data=providers.fetch(f"{base}/{start_lon},{start_lat};{end_lon},{end_lat}",{
        "overview":"full","geometries":"geojson","alternatives":"true","steps":"false"},ttl=60)
    routes=data.get("routes",[])
    if data.get("code")!="Ok" or not routes:
        raise HTTPException(404,"No road route returned")
    result=[]
    for r in routes[:3]:
        geom=r.get("geometry",{})
        coordinates=geom.get("coordinates",[])
        if geom.get("type")!="LineString" or not 2<=len(coordinates)<=20000:
            continue
        with request.app.state.db.transaction() as q:
            fields="z.id,z.name,z.south,z.west,z.north,z.east"
            query="SELECT "+fields+" FROM risk_zones z WHERE EXISTS(SELECT 1 FROM predictions p WHERE p.zone_id=z.id AND p.valid_at>:at AND p.band='High')"
            if request.app.state.settings.mode=="postgres":
                rows=[dict(z) for z in q(query+" AND ST_Intersects(z.boundary,ST_SetSRID(ST_GeomFromGeoJSON(:geometry),4326))",at=now(),geometry=json.dumps(geom))]
            else:
                rows=[dict(z) for z in q(query,at=now())]
                rows=[z for z in rows if any(spatial.segment_hits(a,b,z) for a,b in zip(coordinates,coordinates[1:]))]
        result.append({"geometry":geom,"distance_m":r["distance"],"duration_s":r["duration"],
                       "known_high_risk_intersections":[z["name"] for z in rows],"status":"avoid_known_high_risk" if rows else "unverified_candidate"})
    if not result:
        raise HTTPException(503,"Route geometry unavailable")
    return {"source":"OSRM / OpenStreetMap road network","warning":"Road candidates only. Floodwater, closures, traffic, boat access and local conditions are not verified. Do not use for dispatch without independent validation.",
            "items":sorted(result,key=lambda r:(bool(r["known_high_risk_intersections"]),r["duration_s"]))}
