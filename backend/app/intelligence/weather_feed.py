"""Hackathon-only weather polling. Weather is model data, never a sensor reading."""
import asyncio
import json
import logging
import math
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4

from app.intelligence import flood_engine
from app.realtime.hub import hub

LOG = logging.getLogger("vellamai.weather")
SOURCE = "Open-Meteo weather model"
INTERVAL = 300
FIELDS = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "wind_gusts_10m", "precipitation")
DEMO_TERRAIN = {"Velachery":(4.2,.4,.85),"Tambaram":(15,.9,.68),"Saidapet":(5,.5,.8),
                "Adyar":(5.5,.6,.78),"T. Nagar":(6.8,.7,.62),"Guindy":(14.8,2.4,.25)}


def stamp(dt):
    return dt.isoformat(timespec="seconds")


def parse_time(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def number(value, low, high):
    if not isinstance(value, (int,float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("Invalid weather value")
    return float(value)


def fetch_weather(zones):
    params = {"latitude":",".join(str((z["south"]+z["north"])/2) for z in zones),
              "longitude":",".join(str((z["west"]+z["east"])/2) for z in zones),
              "current":",".join(FIELDS),"hourly":"rain,precipitation_probability",
              "past_days":3,"forecast_days":2,"timezone":"UTC"}
    with urlopen("https://api.open-meteo.com/v1/forecast?"+urlencode(params),timeout=12) as response:
        raw=json.loads(response.read(2_000_000))
    return raw if isinstance(raw,list) else [raw]


def initial_status(db):
    with db.transaction() as q:
        rows=[dict(r) for r in q("SELECT id,name FROM risk_zones ORDER BY name")]
    return {"enabled":True,"status":"sample","interval_seconds":INTERVAL,"last_attempt":None,"last_success":None,
            "zones":[{"zone_id":z["id"],"name":z["name"],"source":"SIMULATED exercise weather",
                      "temperature_2m":29,"relative_humidity_2m":83,"wind_speed_10m":22,"wind_gusts_10m":38,
                      "precipitation":8,"rain_next_6h_mm":42,"rain_probability_pct":80} for z in rows]}


def refresh(db):
    now=datetime.now(timezone.utc)
    at=stamp(now)
    with db.transaction() as q:
        zones=[dict(r) for r in q("SELECT id,name,south,west,north,east FROM risk_zones ORDER BY name LIMIT 50")]
        actor=q("SELECT id FROM accounts WHERE email='officer@vellamai.demo' AND active=1").fetchone()
    if not zones or not actor:
        raise ValueError("Seed database before enabling hackathon weather")
    payload=fetch_weather(zones)
    if len(payload)!=len(zones):
        raise ValueError("Incomplete provider coverage")
    cards=[]
    with db.transaction() as q:
        for z, item in zip(zones,payload):
            current=item["current"]
            limits=((-60,60),(0,100),(0,400),(0,400),(0,400))
            metrics={k:number(current[k],*bounds) for k,bounds in zip(FIELDS,limits)}
            valid=parse_time(current["time"])
            if abs((now-valid).total_seconds())>7200:
                raise ValueError("Stale weather model timestamp")
            hourly=item["hourly"]
            hours=[(parse_time(t),number(v,0,400),number(p,0,100))
                   for t,v,p in zip(hourly["time"],hourly["rain"],hourly["precipitation_probability"])
                   if v is not None and p is not None]
            recent=[(t,v) for t,v,_ in hours if now-timedelta(hours=72)<t<=now]
            future=[(t,v,p) for t,v,p in hours if now<t<=now+timedelta(hours=6)]
            if len(recent)<24 or len(future)!=6:
                raise ValueError("Incomplete rainfall history/forecast")
            for kind,unit,series in (("weather","C",[(valid,metrics["temperature_2m"])]),("rainfall","mm",recent)):
                for t,value in series:
                    q("INSERT INTO observations(id,zone_id,kind,value,unit,source,observed_at,recorded_at,actor_id) "
                      "VALUES(:id,:zone,:kind,:val,:unit,:source,:obs,:at,:actor) "
                      "ON CONFLICT(zone_id,kind,source,observed_at) DO UPDATE SET value=excluded.value,recorded_at=excluded.recorded_at",
                      id=uuid4().hex,zone=z["id"],kind=kind,val=value,unit=unit,source=SOURCE,obs=stamp(t),at=at,actor=actor["id"])
            water=[dict(r) for r in q("SELECT zone_id,kind,value,unit,source,observed_at FROM observations "
                "WHERE zone_id=:zone AND kind='water_level' AND source='DEMO-SIMULATED-EXERCISE' ORDER BY observed_at DESC LIMIT 12",zone=z["id"])]
            rain=[{"zone_id":z["id"],"kind":"rainfall","value":v,"source":SOURCE,"observed_at":stamp(t)} for t,v in recent]
            elev,slope,hist=DEMO_TERRAIN.get(z["name"],(None,None,None))
            result=flood_engine.assess_zone(z["id"],z["name"],rain+water,elevation_m=elev,slope_pct=slope,hist_flood_freq=hist)
            provenance="LIVE WEATHER MODEL + SIMULATED water/terrain (exercise)"
            q("INSERT INTO risk_assessments(id,zone_id,model_version,model_name,data_provenance,is_validated,is_synthetic_input,"
              "risk_band,risk_score,confidence,probabilities_json,top_drivers_json,rainfall_summary_json,water_trend_json,"
              "terrain_summary_json,input_completeness,warnings_json,assessed_at,actor_id) "
              "VALUES(:id,:zone,:version,:model,:source,0,1,:band,:score,:confidence,:prob,:drivers,:rain,:water,:terrain,:complete,:warnings,:at,:actor)",
              id=uuid4().hex,zone=z["id"],version=result["model_version"],model=result["model_name"],source=provenance,
              band=result["risk_band"],score=result["risk_score"],confidence=result["confidence"],prob=json.dumps(result["probabilities"]),
              drivers=json.dumps(result["top_drivers"]),rain=json.dumps(result["rainfall_summary"]),water=json.dumps(result["water_trend"]),
              terrain=json.dumps(result["terrain_summary"]),complete=result["input_completeness"],
              warnings=json.dumps(result["warnings"]+["Simulated water and terrain; not an official warning."]),at=at,actor=actor["id"])
            # Demonstration depth series only: model rainfall drives an illustrative
            # projection from simulated water, not a calibrated inundation model.
            base=max(0,(float(water[0]["value"])-60)*.25) if water else 0
            for horizon in (1,3,6):
                total=sum(v for t,v,_ in future if t<=now+timedelta(hours=horizon))
                depth=round(base+total*.12,1)
                q("INSERT INTO predictions(id,zone_id,issued_at,valid_at,depth_cm,band,source,uncertainty,actor_id) "
                  "VALUES(:id,:zone,:at,:valid,:depth,:band,:source,:uncertainty,:actor) "
                  "ON CONFLICT(zone_id,source,issued_at,valid_at) DO NOTHING",
                  id=uuid4().hex,zone=z["id"],at=at,valid=stamp(now+timedelta(hours=horizon)),
                  depth=depth,band="High" if depth>=35 else "Moderate" if depth>=10 else "Low",
                  source="DEMO projection using Open-Meteo forecast",
                  uncertainty="Illustrative depth based on simulated water level and forecast rain; not a calibrated flood forecast.",
                  actor=actor["id"])
            cards.append({"zone_id":z["id"],"name":z["name"],"source":SOURCE,"valid_at":stamp(valid),**metrics,
                          "rain_next_6h_mm":round(sum(v for _,v,_ in future),1),"rain_probability_pct":max(p for _,_,p in future)})
    return cards


async def poll(application):
    while True:
        old=application.state.weather
        at=stamp(datetime.now(timezone.utc))
        try:
            cards=await asyncio.to_thread(refresh,application.state.db)
            application.state.weather={**old,"status":"live","last_attempt":at,"last_success":at,"zones":cards}
            await hub.broadcast("weather.updated",{"source":SOURCE})
        except Exception as exc:
            LOG.warning("Weather refresh failed: %s",type(exc).__name__)
            application.state.weather={**old,"status":"stale" if old["last_success"] else "sample","last_attempt":at}
        await asyncio.sleep(INTERVAL)
