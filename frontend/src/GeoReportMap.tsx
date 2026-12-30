import {useEffect,useRef,useState} from "react";
import L,{type Map as LeafMap,type Group,type LatLngTuple} from "leaflet";
import "leaflet/dist/leaflet.css";
import {Title,Card,Empty} from "./ui";
import {Query,ZoneDetails,staff,type Account,type Zone} from "./live";
import {request} from "./shared/api";
import {color,params,localExtent,type Point,type Extent,type Dataset,type MapZone,type Rain,type Terrain,type Cluster,type Team,type Place,type Route,type Water} from "./geo-types";

const labels=["Rainfall","Rivers & drainage","Terrain & flood tags","Incidents","Rescue teams","Road route"] as const;
type Layer=typeof labels[number];
const tooltip=(text:string)=>{const span=document.createElement("span");span.textContent=text;return span};
function call<T>(path:string,signal?:AbortSignal){return request<T>("v1/geo/"+path,{signal:signal||AbortSignal.timeout(30000)})}
export function GeoReportMap({initial,user}:{initial?:string;user:Account|null}){
 return <><Title title="Geospatial intelligence" sub="Chennai • Sources and data coverage are shown for each layer."/>
 <Query<Zone[]> path="risk-zones">{zones=><MapView initial={initial} zones={zones} user={user}/>}</Query></>;
}
function MapView({zones,initial,user}:{zones:Zone[];initial?:string;user:Account|null}){
 const element=useRef<HTMLDivElement>(null),map=useRef<LeafMap>(),groups=useRef<Record<string,Group>>({});
 const [error,setError]=useState(""),[basemap,setBasemap]=useState("OpenStreetMap tiles loading"),[center,setCenter]=useState<Point>({lat:13.05,lon:80.23});
 const [picked,select]=useState(initial||""),[term,find]=useState(""),[filter,setFilter]=useState("All"),[places,setPlaces]=useState<Place[]>([]),[searchState,setSearchState]=useState("");
 const [status,setStatus]=useState<Record<string,string>>({}),[visible,setVisible]=useState<MapZone[]>([]);
 const [active,setActive]=useState<Layer>(),[routes,setRoutes]=useState<Route[]>([]);
 const [start,setStart]=useState<Point>(),[end,setEnd]=useState<Point>(),[routePick,setRoutePick]=useState<"start"|"end">("start");
 const current=useRef({routePick,active});current.current={routePick,active};
 const pending=useRef<AbortController>(),generation=useRef(0);
 const config=import.meta.env.VITE_GEO_TILE_URL as string|undefined;
 function viewport():Extent{const b=map.current!.getBounds();return {s:Math.max(-90,b.getSouth()),w:Math.max(-180,b.getWest()),n:Math.min(90,b.getNorth()),e:Math.min(180,b.getEast())}}
 function jump(p:Point){map.current?.setView([p.lat,p.lon],13)}
 useEffect(()=>{
  if(!element.current)return;
  const m=L.map(element.current,{scrollWheelZoom:true,zoomControl:true,minZoom:4,maxZoom:18,maxBounds:[[-85,-180],[85,180]]}).setView([13.05,80.23],11);
  map.current=m;
  let missingTile=false;
  L.tileLayer(config||"https://tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',maxZoom:19})
   .on("tileerror",()=>{missingTile=true;setBasemap("Some basemap tiles unavailable • overlays retained")})
   .on("tileload",()=>{if(!missingTile)setBasemap("OpenStreetMap tiles • geographic basemap")}).addTo(m);
  for(const name of ["zones","route-points",...labels])groups.current[name]=L.layerGroup().addTo(m);
  const refresh=()=>{const c=m.getCenter();setCenter({lat:c.lat,lon:c.lng});void refreshZones()};
  m.on("moveend",refresh);
  m.on("click",e=>{const p={lat:e.latlng.lat,lon:e.latlng.lng};if(current.current.active==="Road route"){
    if(current.current.routePick==="start"){setStart(p);setRoutePick("end")}else{setEnd(p);setRoutePick("start")}
  }});
  const selected=zones.find(z=>z.id===initial);
  if(selected)m.fitBounds([[selected.south,selected.west],[selected.north,selected.east]],{maxZoom:13});
  else if(zones.length===1)m.fitBounds([[zones[0].south,zones[0].west],[zones[0].north,zones[0].east]],{maxZoom:13});
  void refreshZones();
  const resize=new ResizeObserver(()=>m.invalidateSize());resize.observe(element.current);
  return()=>{resize.disconnect();pending.current?.abort();map.current=undefined;m.remove()};
 },[]);
 async function refreshZones(){
  if(!map.current)return;
  pending.current?.abort();const controller=new AbortController();pending.current=controller;
  try{const r=await call<Dataset<MapZone>>("zones?"+params(viewport()),controller.signal);if(!controller.signal.aborted){setVisible(r.items);setError("")}}
  catch(e){if(!controller.signal.aborted){setVisible([]);setError(e instanceof Error?e.message:"Zone data unavailable")}}
 }
 useEffect(()=>{void refreshZones()},[zones]);
 useEffect(()=>{
   const g=groups.current["route-points"];if(!g)return;g.clearLayers();
   if(start)dot(g,start,"#115ce5",8,"Start");
   if(end)dot(g,end,"#d42a40",8,"Destination");
 },[start,end]);
 useEffect(()=>{
  const g=groups.current.zones;if(!g)return;g.clearLayers();
  const zoneBand=(z:MapZone)=>z.latest_assessment?.risk_band||z.prediction?.band||"Unknown";
  for(const z of visible.filter(z=>filter==="All"||zoneBand(z)===filter)){
   const band=zoneBand(z);
   const src=z.latest_assessment?`ML ${Math.round(z.latest_assessment.risk_score*100)}% (conf ${Math.round(z.latest_assessment.confidence*100)}%, unvalidated)`:(z.prediction?"Recorded forecast":"No forecast");
   L.rectangle([[z.south,z.west],[z.north,z.east]],{color:color(band),fillOpacity:.19,weight:z.id===picked?4:2})
    .bindTooltip(tooltip(`${z.name} · ${band} · ${src}`)).on("click",()=>select(z.id)).addTo(g);
  }
 },[visible,filter,picked]);
 async function search(){setSearchState("Searching…");setPlaces([]);try{const r=await call<Dataset<Place>>("search?name="+encodeURIComponent(term));setPlaces(r.items);setSearchState(r.items.length?(r.source||"Search results"):"No geographic matches")}catch(e){const local=zones.filter(z=>z.name.toLowerCase().includes(term.toLowerCase()));setPlaces(local.map(z=>({name:z.name,region:"Local exercise zone",lat:(z.south+z.north)/2,lon:(z.west+z.east)/2})));setSearchState(local.length?"Provider unavailable; matching recorded zones":e instanceof Error?e.message:"Search unavailable")}}
 function dot(g:Group,p:Point,fill:string,radius:number,text:string){L.circleMarker([p.lat,p.lon],{radius,color:"#fff",weight:2,fillColor:fill,fillOpacity:.9}).bindTooltip(tooltip(text)).addTo(g)}
 async function loadLayer(name:Layer,nearby=false){
  const ticket=++generation.current;setActive(name);setStatus(s=>({...s,[name]:"Loading…"}));const layer=groups.current[name];layer.clearLayers();
  const b=localExtent(center),query=params(b);
  try{
   let detail="";
   if(name==="Rainfall"){const r=await call<Dataset<Rain>>("rainfall?"+query);if(ticket!==generation.current)return;
    r.items.forEach(p=>dot(layer,p,p.mm===null?"#8a98aa":p.mm>30?"#1554b7":"#69a4eb",p.mm===null?7:Math.min(24,7+Math.sqrt(p.mm)),p.mm===null?"Missing rainfall estimate":p.mm+" mm (sample window) · "+p.valid_at));
    detail=(r.source||"Rainfall")+" · "+r.items.filter(p=>p.mm!==null).length+"/"+r.items.length+" valid samples";
   }else if(name==="Terrain & flood tags"){const r=await call<Dataset<Terrain>>("terrain?"+query);if(ticket!==generation.current)return;
    r.items.forEach(p=>dot(layer,p,p.relative_low?"#d48631":"#318b79",9,p.elevation_m+" m · sampled gradient "+p.max_sample_gradient_pct+"%"+(p.relative_low?" · relative low terrain":"")));
    detail=r.source||"DEM samples";setStatus(s=>({...s,[name]:detail+" · Loading OSM flood tags…"}));
    try{const water=await call<Water>("waterways?"+query);if(ticket!==generation.current)return;
     const tagged=water.features.filter(f=>f.properties.flood_tag);
     L.geoJSON({...water,features:tagged},{style:{color:"#c52e40",dashArray:"6 4",weight:4}}).addTo(layer);
     detail+=" · "+tagged.length+" mapped flood-tagged ways"+(water.truncated?" (partial coverage)":"");
    }catch{detail+=" · OSM flood tags unavailable"}
   }else if(name==="Rivers & drainage"){const r=await call<Water>("waterways?"+query);if(ticket!==generation.current)return;
    for(const feature of r.features.filter(f=>f.properties.waterway)){
      L.geoJSON(feature,{style:{color:"#1376bb",weight:3}}).bindTooltip(tooltip(feature.properties.name+" · "+feature.properties.waterway)).addTo(layer)}
    detail=r.source+(r.data_timestamp?" · OSM updated "+r.data_timestamp:"")+" · "+r.features.filter(f=>f.properties.waterway).length+" mapped waterways"+(r.truncated?" (partial coverage)":"");
   }else if(name==="Incidents"){const r=await call<Dataset<Cluster>>("incidents?"+params(viewport()));if(ticket!==generation.current)return;
    r.items.forEach(p=>dot(layer,p,p.emergency?"#ce3044":"#c77a09",Math.min(25,9+Math.sqrt(p.count)*2),p.count+" open incidents · "+p.emergency+" SOS"));
    detail=r.items.length+" database clusters in loaded viewport";
   }else if(name==="Rescue teams"){const r=await call<Dataset<Team>>("teams?"+params(viewport())+(nearby?"&lat="+center.lat+"&lon="+center.lon+"&radius_m=10000":""));if(ticket!==generation.current)return;
    r.items.forEach(p=>dot(layer,p,p.available?"#138574":"#5a6d91",9,p.name+(p.distance_m!==undefined?" · "+(p.distance_m/1000).toFixed(2)+" km straight-line":"")+" · "+(p.available?"Available":"Assigned")+" · "+(p.recorded_at?new Date(p.recorded_at).toLocaleString():"Undated location")));
    detail=r.items.length+" recorded team locations in loaded viewport"+(nearby?" within 10 km of map centre (straight-line distance)":"");
   }
   setStatus(s=>({...s,[name]:detail}));
  }catch(e){if(ticket===generation.current)setStatus(s=>({...s,[name]:(e instanceof Error?e.message:"Unavailable")+" · no substitute data"}))}
 }
 async function route(){if(!start||!end)return;const ticket=++generation.current;const layer=groups.current["Road route"];layer.clearLayers();setRoutes([]);setStatus(s=>({...s,"Road route":"Loading road candidates…"}));
  try{const r=await call<Dataset<Route>&{warning:string}>("route?"+new URLSearchParams({start_lat:String(start.lat),start_lon:String(start.lon),end_lat:String(end.lat),end_lon:String(end.lon)}));
   if(ticket!==generation.current)return;setRoutes(r.items);r.items.forEach((candidate,i)=>L.polyline(candidate.geometry.coordinates.map(c=>[c[1],c[0]] as LatLngTuple),{color:candidate.status==="avoid_known_high_risk"?"#c52e40":"#115ce5",weight:i===0?5:3,dashArray:"8 6"}).bindTooltip(tooltip(candidate.status.replaceAll("_"," "))).addTo(layer));setStatus(s=>({...s,"Road route":r.warning}))
  }catch(e){if(ticket===generation.current)setStatus(s=>({...s,"Road route":e instanceof Error?e.message:"Route unavailable"}))}
 }
 const selected=zones.find(z=>z.id===picked&&z.name.toLowerCase().includes(term.toLowerCase()))||zones.find(z=>z.name.toLowerCase().includes(term.toLowerCase()));
 const matches=zones.filter(z=>z.name.toLowerCase().includes(term.toLowerCase())&&(filter==="All"||(z.latest_assessment?.risk_band||z.prediction?.band||"Unknown")===filter));
 return <><div className="mapGrid"><div className="panel geoMapPanel"><div ref={element} className="leafletViewport" aria-label="Interactive geographic map"/><div className="legend">{(["Low","Moderate","High","Critical","Unknown"] as const).map(b=><span key={b}><i style={{display:"inline-block",width:10,height:10,borderRadius:99,background:color(b),marginRight:6}}/>{b}</span>)}</div><p role="status">{basemap}</p><p>Risk zones: latest ML prototype assessment (unvalidated, clearly tagged) or operator-recorded forecast band. Database entries may be exercise data; verify their source. Other overlays show the last explicitly loaded area. Refresh after moving the map.</p>
 {error&&<p role="alert">{error}</p>}</div>
 <Card title="Locations"><div className="fields"><input type="search" aria-label="Search zones" placeholder="Search zones or places" value={term} onChange={e=>find(e.target.value)}/><button disabled={term.trim().length<2} onClick={()=>void search()}>Search places</button></div>
 <p role="status">{searchState}</p>{places.map((p,i)=><button className="row" key={i} onClick={()=>jump(p)}>{p.name} · {p.region}</button>)}
 <label>Risk filter<select aria-label="Risk" value={filter} onChange={e=>setFilter(e.target.value)}>{["All","Unknown","Critical","High","Moderate","Low"].map(v=><option key={v}>{v}</option>)}</select></label>
 {selected&&matches.includes(selected)&&<ZoneDetails z={selected}/>}
 {matches.length?matches.map(z=><button className="row" key={z.id} onClick={()=>{select(z.id);map.current?.fitBounds([[z.south,z.west],[z.north,z.east]],{maxZoom:13})}}>{z.name}</button>):<Empty>No matching zones.</Empty>}</Card></div>
 <Card title="Intelligence layers"><div className="actions">{labels.filter(l=>staff(user)||!["Incidents","Rescue teams","Road route"].includes(l)).map(l=><button key={l} disabled={Object.values(status).some(v=>v.includes("Loading"))} aria-pressed={active===l} onClick={()=>{if(l==="Road route"){setActive(l);setStatus(s=>({...s,[l]:"Select two map points. Coordinates will be sent to the configured routing provider."}))}else void loadLayer(l)}}>{l}</button>)}
 {staff(user)&&<button disabled={Object.values(status).some(v=>v.includes("Loading"))} onClick={()=>void loadLayer("Rescue teams",true)}>Nearby teams (10 km)</button>}<button onClick={()=>{generation.current++;for(const name of labels)groups.current[name]?.clearLayers();setStatus({});setActive(undefined);setRoutes([]);setStart(undefined);setEnd(undefined)}}>Clear overlays</button></div>
 <p>Sample extent centred at {center.lat.toFixed(4)}, {center.lon.toFixed(4)} (9 provider grid points, not a continuous flood raster).</p>
 {Object.entries(status).map(([key,message])=><div className="row" key={key}><strong>{key}</strong><p role="status">{message}</p></div>)}
 {active==="Road route"&&<><div className="actions"><button aria-pressed={routePick==="start"} onClick={()=>setRoutePick("start")}>Pick start</button><button aria-pressed={routePick==="end"} onClick={()=>setRoutePick("end")}>Pick end</button><button disabled={!start||!end||Object.values(status).some(v=>v.includes("Loading"))} onClick={()=>void route()}>Request road candidates</button></div><p>Start: {start?start.lat.toFixed(5)+", "+start.lon.toFixed(5):"Select on map"} · End: {end?end.lat.toFixed(5)+", "+end.lon.toFixed(5):"Select on map"}</p>{routes.map((r,i)=><p key={i}>{(r.distance_m/1000).toFixed(1)} km · {Math.round(r.duration_s/60)} min · {r.known_high_risk_intersections.length?"Known high-risk zones: "+r.known_high_risk_intersections.join(", "):"No recorded high-risk intersection; safety unknown"}</p>)}</>}
 </Card></>;
}
