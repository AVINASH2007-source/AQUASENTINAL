"""Optional public-data adapters. Never fabricate missing provider data."""
import json
import math
import os
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import HTTPException

CACHE = {}
LOCK = threading.Lock()
MAX_BYTES = 5_000_000


def fetch(url, params, ttl=300, post=False):
    key = (url, urlencode(params), post)
    if not LOCK.acquire(timeout=2):
        raise HTTPException(503,"Geographic provider busy; retry later")
    try:
        cached = CACHE.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        # Serialize public-provider misses to avoid a burst of parallel requests.
        try:
            data = key[1].encode() if post else None
            target = url if post else url + "?" + key[1]
            request = Request(target, data=data, headers={
                "User-Agent": "VELLAMAI-development-geospatial/1.0",
                "Accept": "application/json",
            })
            with urlopen(request, timeout=12) as response:
                raw = response.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES:
                raise ValueError("Response too large")
            parsed=json.loads(raw)
            if not isinstance(parsed, (dict,list)):
                raise ValueError("Unexpected provider response")
            if len(CACHE)>=128:
                CACHE.pop(next(iter(CACHE)))
            CACHE[key]=(time.monotonic()+ttl,parsed)
            return parsed
        except (OSError,ValueError,TimeoutError):
            raise HTTPException(503,"Geographic provider unavailable; no data substituted") from None
    finally:
        LOCK.release()


def points(s,w,n,e):
    return [(s+(n-s)*row/2,w+(e-w)*col/2) for row in range(3) for col in range(3)]


def rainfall(samples):
    response=fetch(os.getenv("GEO_WEATHER_URL","https://api.open-meteo.com/v1/forecast"),{
        "latitude":",".join(str(p[0]) for p in samples),
        "longitude":",".join(str(p[1]) for p in samples),
        "hourly":"rain","past_days":1,"forecast_days":1,"timezone":"UTC"
    })
    from datetime import datetime, timedelta, timezone
    now=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)
    start=now-timedelta(hours=24)
    rows=response if isinstance(response,list) else [response]
    if len(rows)!=len(samples):
        raise HTTPException(503,"Rainfall provider returned incomplete coverage")
    records=[]
    for p,r in zip(samples,rows):
        hourly=r.get("hourly",{})
        values=[v for ts,v in zip(hourly.get("time",[]),hourly.get("rain",[]))
                if start.isoformat(timespec="minutes")[:16] < ts[:16] <= now.isoformat(timespec="minutes")[:16]]
        complete=len(values)==24 and all(isinstance(v,(int,float)) and math.isfinite(v) and v>=0 for v in values)
        records.append({"lat":p[0],"lon":p[1],"mm":round(sum(values),2) if complete else None,
                        "valid_at":now.isoformat()})
    return records


def terrain(samples):
    r=fetch(os.getenv("GEO_ELEVATION_URL","https://api.open-meteo.com/v1/elevation"),{
        "latitude":",".join(str(p[0]) for p in samples),
        "longitude":",".join(str(p[1]) for p in samples)},ttl=86400)
    heights=r.get("elevation",[])
    if len(heights)!=len(samples) or not all(isinstance(h,(int,float)) and math.isfinite(h) for h in heights):
        raise HTTPException(503,"Incomplete elevation coverage")
    result=[]
    for index,(p,h) in enumerate(zip(samples,heights)):
        adjacent=[j for j in range(len(samples)) if abs(j//3-index//3)+abs(j%3-index%3)==1]
        slopes=[]
        for j in adjacent:
            lat,lon=samples[j]
            distance=math.hypot((lat-p[0])*111195,(lon-p[1])*111195*math.cos(math.radians(p[0])))
            if distance>0:
                slopes.append(abs(heights[j]-h)/distance*100)
        result.append({"lat":p[0],"lon":p[1],"elevation_m":h,
                       "relative_low":h<=min(heights)+2 and max(heights)-min(heights)>2,
                       "max_sample_gradient_pct":round(max(slopes,default=0),3)})
    return result


def waterways(s,w,n,e):
    bounds=f"{s},{w},{n},{e}"
    query=f'[out:json][timeout:10];(way["waterway"~"^(river|stream|canal|drain|ditch)$"]({bounds});way["flood_prone"="yes"]({bounds});way["hazard"="flood"]({bounds}););out geom 750;'
    r=fetch(os.getenv("GEO_OVERPASS_URL","https://overpass-api.de/api/interpreter"),{"data":query},ttl=3600,post=True)
    if r.get("remark"):
        raise HTTPException(503,"OSM query incomplete")
    items=r.get("elements",[])
    features=[]
    for item in items:
        tags=item.get("tags",{})
        coords=[[p["lon"],p["lat"]] for p in item.get("geometry",[]) if "lat" in p and "lon" in p]
        if len(coords)<2:
            continue
        flood=tags.get("flood_prone")=="yes" or tags.get("hazard")=="flood"
        features.append({"type":"Feature","geometry":{"type":"LineString","coordinates":coords},
                         "properties":{"name":tags.get("name","Unnamed mapped feature"),
                                       "waterway":tags.get("waterway"),"flood_tag":flood,"osm_id":item["id"]}})
    return {"type":"FeatureCollection","features":features,"truncated":len(items)>=750,
            "data_timestamp":r.get("osm3s",{}).get("timestamp_osm_base")}
