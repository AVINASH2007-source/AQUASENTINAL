import math


def distance_m(a,b,c,d):
    r=math.pi/180
    u=math.sin((c-a)*r/2)**2+math.cos(a*r)*math.cos(c*r)*math.sin((d-b)*r/2)**2
    return 6371008.8*2*math.asin(math.sqrt(min(1,u)))


def clusters(rows, s,w,n,e, cells=12):
    buckets={}
    for p in rows:
        key=(min(cells-1,max(0,int((p["lat"]-s)/(n-s)*cells))),
             min(cells-1,max(0,int((p["lon"]-w)/(e-w)*cells))))
        b=buckets.setdefault(key,{"count":0,"lat":0.0,"lon":0.0,"emergency":0})
        b["count"]+=1
        b["lat"]+=p["lat"]
        b["lon"]+=p["lon"]
        b["emergency"]+=int(p["emergency"])
    for b in buckets.values():
        b["lat"]/=b["count"]
        b["lon"]/=b["count"]
    return list(buckets.values())


def segment_hits(a,b,z):
    # Liang-Barsky segment/rectangle clipping in lon/lat (local non-dateline zones).
    x,y=a
    dx,dy=b[0]-x,b[1]-y
    lo,hi=0.0,1.0
    for p,q in ((-dx,x-z["west"]),(dx,z["east"]-x),(-dy,y-z["south"]),(dy,z["north"]-y)):
        if p==0:
            if q<0:
                return False
        elif p<0:
            lo=max(lo,q/p)
        else:
            hi=min(hi,q/p)
        if lo>hi:
            return False
    return True
