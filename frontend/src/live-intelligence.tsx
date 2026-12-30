import {useState} from "react";
import {CloudRain,Waves,MapPinned,ShieldAlert,ChartSpline,Siren} from "lucide-react";
import {Title,Card,Empty,Link,Stat,Badge} from "./ui";
import {Query,ZoneDetails,Editor,Field,ZonePick,api,val,num,date,staff,type Account,type Zone,type Prediction,type Notice,Action} from "./live";
import {MLRiskPanel} from "./ml-panel";

type WeatherZone={zone_id:string;name:string;source:string;valid_at?:string;temperature_2m:number;relative_humidity_2m:number;wind_speed_10m:number;wind_gusts_10m:number;precipitation:number;rain_next_6h_mm:number;rain_probability_pct:number};
type WeatherFeed={enabled:boolean;status:string;interval_seconds:number;last_attempt:string|null;last_success:string|null;zones:WeatherZone[]};
function WeatherMonitor(){return <Query<WeatherFeed> path="weather-feed">{(feed,reload)=>feed.enabled?<Card title="Continuous weather & hazard monitoring" action={<button onClick={reload}>Refresh display</button>}><p><strong>{feed.status==="live"?"Live weather model":feed.status==="stale"?"Stale last successful fetch":"Simulated exercise weather — provider unavailable or pending"}</strong> · automatic provider check every {feed.interval_seconds/60} minutes. {feed.last_success&&"Last successful fetch: "+new Date(feed.last_success).toLocaleString()}</p><p><small>Open-Meteo model estimates, not local gauges. Rain, humidity and winds are environmental indicators, not verified hazard alerts.</small></p><div className="weather-grid">{feed.zones.map(z=><div key={z.zone_id} className="weather-tile"><div className="between"><strong>{z.name}</strong><CloudRain size={22}/></div><h2>{z.temperature_2m} °C</h2><div className="row">Humidity <b>{z.relative_humidity_2m}%</b></div><div className="row">Wind / gusts <b>{z.wind_speed_10m} / {z.wind_gusts_10m} km/h</b></div><div className="row">Current interval precipitation <b>{z.precipitation} mm</b></div><div className="row">Next 6h model rain <b>{z.rain_next_6h_mm} mm</b></div><div className="row">Peak rain probability <b>{z.rain_probability_pct}%</b></div><small>{z.source}{z.valid_at?" · "+new Date(z.valid_at).toLocaleString():""}</small></div>)}</div><p><small>Risk assessments automatically recompute from fetched rainfall and simulated water/terrain inputs. Not an official flood forecast.</small></p></Card>:null}</Query>}

function Summary({zones}:{zones:Zone[]}){
 const rain=zones.flatMap(z=>z.rainfall?[z.rainfall.value]:[]), levels=zones.flatMap(z=>z.water_level?[z.water_level.value]:[]);
 return <div className="stats"><Stat label="Latest mean rainfall" value={rain.length?(rain.reduce((a,b)=>a+b,0)/rain.length).toFixed(1):"—"} unit="mm" icon={CloudRain} color="blue"/>
 <Stat label="Highest water level" value={levels.length?Math.max(...levels):"—"} unit="cm" icon={Waves} color="teal"/>
 <Stat label="High / Critical risk" value={zones.filter(z=>["High","Critical"].includes(z.latest_assessment?.risk_band||z.prediction?.band||"")).length} icon={ShieldAlert} color="orange"/>
 <Stat label="Configured zones" value={zones.length} icon={MapPinned} color="violet"/></div>;
}
export function Home(){
 return <><section className="hero"><div className="wrap"><div className="location">Chennai, Tamil Nadu · AQUASENTINAL</div><h1>Flood intelligence.<br/><em>Faster response.</em></h1><p>Explore recorded flood risk and coordinate emergency reports across monitored zones.</p><div className="actions"><a href="#map" className="primary"><MapPinned/>Explore flood map</a><a href="#report" className="sos"><Siren/>Report SOS</a></div></div></section>
 <div className="wrap overview"><Query<Zone[]> path="risk-zones">{zones=><Summary zones={zones}/>}</Query><WeatherMonitor/><h2>Explore AQUASENTINAL</h2>
 <div className="tiles"><a href="#map"><MapPinned/>Flood map</a><a href="#prediction"><ChartSpline/>Forecast records</a><a href="#citizen"><ShieldAlert/>Citizen dashboard</a></div></div></>;
}
export function Intelligence({user}:{user:Account|null}){
 return <><Title title="Disaster intelligence" sub="Observations from registered sources. Monitor rainfall, temperature, water levels and prototype risk assessments."/>
 <WeatherMonitor/><Query<Zone[]> path="risk-zones">{(zs,reload)=><><Summary zones={zs}/><div className="split">
 <Card title="Monitored zones">{zs.length?zs.map(z=><ZoneDetails key={z.id} z={z}/>):<Empty>No zones recorded.</Empty>}</Card>
 {staff(user)&&<div><Editor title="Create bounded risk zone" done={reload} submit={f=>api("risk-zones","POST",{name:val(f,"name"),south:num(f,"south"),west:num(f,"west"),north:num(f,"north"),east:num(f,"east")})}>
 <Field name="name" label="Zone name"/>{["south","west","north","east"].map(n=><Field key={n} name={n} label={n+" (decimal degrees)"} type="number" step="any"/>)}</Editor>
 <Editor title="Record environmental observation" done={reload} submit={f=>api("observations","POST",{zone_id:val(f,"zone_id"),kind:val(f,"kind"),value:num(f,"value"),source:val(f,"source"),observed_at:date(f,"time")})}>
 <ZonePick zones={zs}/><label>Measurement<select name="kind"><option value="weather">Air temperature (°C)</option><option value="rainfall">Rainfall (mm)</option><option value="water_level">Water level (cm)</option></select></label>
 <Field name="value" label="Reading" type="number" step="any"/><Field name="source" label="Source / station and measurement interval"/><Field name="time" label="Observation time" type="datetime-local"/></Editor></div>}</div></>}</Query></>;
}
function ForecastChart({rows}:{rows:Prediction[]}){
 const recent=rows.filter(r=>r.issued_at===rows[0]?.issued_at&&r.source===rows[0]?.source).sort((a,b)=>Date.parse(a.valid_at)-Date.parse(b.valid_at));
 if(!recent.length)return null;
 const max=Math.max(1,...recent.map(r=>r.depth_cm)),start=Date.parse(recent[0].valid_at),span=Math.max(1,Date.parse(recent[recent.length-1].valid_at)-start);
 const point=(r:Prediction)=>[50+450*(Date.parse(r.valid_at)-start)/span,180-150*r.depth_cm/max];
 return <><p>Latest forecast series · {recent[0].source}</p><svg className="chart" viewBox="0 0 540 220" role="img" aria-label="Recorded forecast depth in centimetres">
 {[0,.25,.5,.75,1].map(n=><g key={n}><text x="0" y={184-150*n}>{Math.round(max*n)}</text><path d={"M40 "+(180-150*n)+"H515"} stroke="#dce5f0"/></g>)}
 <polyline points={recent.map(r=>point(r).join(",")).join(" ")} fill="none" stroke="#115ce5" strokeWidth="3"/>
 {recent.map(r=><circle key={r.id} cx={point(r)[0]} cy={point(r)[1]} r="5" fill="#115ce5"><title>{new Date(r.valid_at).toLocaleString()} · {r.depth_cm} cm</title></circle>)}
 </svg></>;
}
export function Forecast({user,initial}:{user:Account|null;initial?:string}){
 const [selected,set]=useState(initial||""),[version,refresh]=useState(0),[syncMsg,setSyncMsg]=useState(""),[syncing,setSyncing]=useState(false);
 async function syncLive(){
  setSyncing(true);setSyncMsg("");
  try{
   const r=await api<{zones_synced:number;predictions_inserted:number}>("risk/sync-live-forecasts","POST",{});
   setSyncMsg(`Synced live Open-Meteo forecasts for ${r.zones_synced} zones (${r.predictions_inserted} new forecast records).`);
   refresh(v=>v+1);
  }catch(e){setSyncMsg(e instanceof Error?e.message:"Live sync failed")}
  finally{setSyncing(false)}
 }
 return <><Title title="Flood predictions & ML risk engine" sub="Live Open-Meteo forecast tracking + prototype ML risk assessment (Low / Moderate / High / Critical)."/>
 <Query<Zone[]> path="risk-zones">{zs=>{const zone=zs.find(z=>z.id===selected)||zs[0];return <><div className="split"><Card title="Forecast records" action={staff(user)&&<button className="primary" disabled={syncing} onClick={()=>void syncLive()}>{syncing?"Syncing live…":"Sync live Open-Meteo forecasts"}</button>}>{syncMsg&&<p role="status"><small>{syncMsg}</small></p>}{zone?<><label>Area<select value={zone.id} onChange={e=>set(e.target.value)}>{zs.map(z=><option key={z.id} value={z.id}>{z.name}</option>)}</select></label>
 <Query<Prediction[]> key={zone.id+version} path={"predictions?zone_id="+zone.id}>{rows=>rows.length?<><ForecastChart rows={rows}/>{rows.map(r=><div className="row" key={r.id}><div><strong>{r.depth_cm} cm · {new Date(r.valid_at).toLocaleString()}</strong><p>{r.source} · {r.uncertainty}</p><small>Issued {new Date(r.issued_at).toLocaleString()}{Date.parse(r.valid_at)<Date.now()?" · expired":""}</small></div><Badge level={r.band}/></div>)}</>:<Empty>No forecast recorded for this zone. Click "Sync live Open-Meteo forecasts" to pull live weather tracking.</Empty>}</Query></>:<Empty>Create a zone first.</Empty>}</Card>
 {staff(user)&&<Editor title="Record externally produced forecast" submit={async f=>{await api("predictions","POST",{zone_id:val(f,"zone_id"),depth_cm:num(f,"depth"),band:val(f,"band"),source:val(f,"source"),uncertainty:val(f,"uncertainty"),issued_at:date(f,"issued"),valid_at:date(f,"valid")});set(val(f,"zone_id"));refresh(v=>v+1)}}>
 <ZonePick zones={zs}/><Field name="depth" label="Predicted depth (cm)" type="number" min={0} step="any"/><label>Source-defined risk band<select name="band">{["Unknown","Low","Moderate","High"].map(n=><option key={n}>{n}</option>)}</select></label><Field name="source" label="Forecast source / version"/><Field name="uncertainty" label="Uncertainty / limitations"/><Field name="issued" label="Issued at" type="datetime-local"/><Field name="valid" label="Valid at" type="datetime-local"/></Editor>}</div><MLRiskPanel user={user} zone={zone}/></>}}</Query></>;
}
export function Notifications({user}:{user:Account|null}){
 const [unread,filter]=useState(false);
 return <><Title title="Alerts & notifications" sub="Persisted notices published by authorized staff and assignment updates."/>
 <div className="tabs"><button aria-pressed={!unread} onClick={()=>filter(false)}>All</button><button aria-pressed={unread} onClick={()=>filter(true)}>Unread</button></div>
 <Query<Notice[]> path="notifications">{(rows,reload)=><>{rows.filter(r=>!unread||!r.read).length?rows.filter(r=>!unread||!r.read).map(r=><Card title={r.title} key={r.id}><p>{r.body}</p><small>{new Date(r.created_at).toLocaleString()}</small>{user&&!r.read&&<Action act={()=>api("notifications/"+r.id+"/read","PUT")} done={reload}>Mark read</Action>}{r.zone_id&&<Link to={"map/"+r.zone_id}>View zone</Link>}</Card>):<Empty>No notifications.</Empty>}
 {staff(user)&&<Query<Zone[]> path="risk-zones">{zs=><Editor title="Publish notice" done={reload} submit={f=>api("notifications","POST",{title:val(f,"title"),body:val(f,"body"),zone_id:val(f,"zone_id")||null})}><label>Area<select name="zone_id"><option value="">All areas</option>{zs.map(z=><option key={z.id} value={z.id}>{z.name}</option>)}</select></label><Field name="title" label="Title" maxLength={100}/><label>Notice<textarea name="body" required maxLength={2000}/></label></Editor>}</Query>}</>}</Query></>;
}
