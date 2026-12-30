import {useEffect,useState,useCallback,type ReactNode,type FormEvent} from "react";
import {request} from "./shared/api";
import {Card,Empty,Link,Title,Badge} from "./ui";
import {onRealtimeEvent} from "./shared/realtime";
import {saveSnapshot,loadSnapshot} from "./shared/offlineStore";

export type Account={id:string;email:string;name:string;role:"citizen"|"officer"|"admin"|"responder";area_id:string|null;active:number};
export type Measure={value:number;unit:string;source:string;observed_at:string};
export type Prediction={id:string;zone_id:string;depth_cm:number;band:string;source:string;uncertainty:string;issued_at:string;valid_at:string};
export type LatestAssessment={id:string;risk_band:string;risk_score:number;confidence:number;model_name:string;model_version:string;data_provenance:string;is_validated:number;is_synthetic_input:number;assessed_at:string};
export type Zone={id:string;name:string;south:number;west:number;north:number;east:number;rainfall:Measure|null;water_level:Measure|null;weather:Measure|null;prediction:Prediction|null;latest_assessment?:LatestAssessment|null};
export type Notice={id:string;title:string;body:string;zone_id:string|null;created_at:string;read:number};
export type Case={id:string;zone_id:string|null;description:string;landmark:string|null;lat:number|null;lon:number|null;people:number|null;emergency:number;needs_boat:number;state:string;created_at:string;version:number};
export type Team={id:string;name:string;has_boat:number;available:number;active:number};
export type Resource={id:string;name:string;quantity:number;reserved:number};
export type Job={id:string;case_id:string;team_id:string;state:string;team_name:string;description:string;landmark:string|null;people:number|null};
export const staff=(a:Account|null)=>a?.role==="officer"||a?.role==="admin";
export function api<T>(path:string,method="GET",body?:unknown){
 return request<T>("v1/"+path,{method,body:body===undefined?undefined:JSON.stringify(body)});
}
export function useQuery<T>(path:string){
 const [value,set]=useState<T>(),[error,fail]=useState(""),[busy,wait]=useState(true),[revision,tick]=useState(0);
 const reload=useCallback(()=>tick(n=>n+1),[]);
 const cacheable=path==="risk-zones"||path==="notifications";
 useEffect(()=>{const c=new AbortController();wait(true);fail("");
 request<T>("v1/"+path,{signal:AbortSignal.any([c.signal,AbortSignal.timeout(12000)])})
 .then(data=>{if(!c.signal.aborted){set(data);if(cacheable)void saveSnapshot(path,data)}})
 .catch(async e=>{if(c.signal.aborted)return;if(cacheable){const snap=await loadSnapshot<T>(path);if(snap){set(snap.data);fail("");return}}fail(e.message||"Connection failed")})
 .finally(()=>{if(!c.signal.aborted)wait(false)});
 return()=>c.abort()},[path,revision,cacheable]);
 useEffect(()=>{
  const timer=window.setInterval(reload,30000);
  return()=>window.clearInterval(timer);
 },[path,reload]);
 useEffect(()=>onRealtimeEvent(ev=>{
  if((ev.type==="weather.updated"&&(path==="weather-feed"||path==="risk-zones"||path.startsWith("risk/")||path.startsWith("predictions")))||
     (path==="risk-zones"&&ev.type==="risk.assessed")||
     (path==="notifications"&&ev.type==="alert.published")||
     (path.startsWith("incidents")&&["incident.created","allocation.issued","allocation.updated"].includes(ev.type))||
     (path==="allocations"&&["allocation.issued","allocation.updated"].includes(ev.type))){reload()}
 }),[path,reload]);
 return {value,error,busy,reload};
}
export function Query<T>({path,children}:{path:string;children:(data:T,reload:()=>void)=>ReactNode}){
 const q=useQuery<T>(path);
 if(q.busy&&q.value===undefined)return <Empty>Loading…</Empty>;
 if(q.error)return <Card title="Unable to load"><p role="alert">{q.error}</p><button onClick={q.reload}>Retry</button></Card>;
 if(q.value===undefined)return <Empty>No data returned.</Empty>;
 return <>{children(q.value,q.reload)}</>;
}
export function Action({children,act,done,disabled=false}:{children:ReactNode;act:()=>Promise<unknown>;done?:()=>void;disabled?:boolean}){
 const [busy,wait]=useState(false),[error,fail]=useState("");
 return <div><button className="primary" disabled={busy||disabled} onClick={async()=>{wait(true);fail("");try{await act();done?.()}catch(e){fail(e instanceof Error?e.message:"Request failed")}finally{wait(false)}}}>{busy?"Saving…":children}</button>{error&&<p role="alert">{error}</p>}</div>;
}
export function Editor({title,children,submit,done,submitLabel="Save",busyLabel="Saving…"}:{title:string;children:ReactNode;submit:(f:FormData)=>Promise<unknown>;done?:()=>void;submitLabel?:string;busyLabel?:string}){
 const [busy,wait]=useState(false),[message,tell]=useState(""),[bad,fail]=useState(false);
 async function send(e:FormEvent<HTMLFormElement>){e.preventDefault();const form=e.currentTarget;wait(true);tell("");fail(false);
 try{await submit(new FormData(form));form.reset();tell(submitLabel==="Save"?"Saved.":"Done.");done?.()}catch(err){fail(true);tell(err instanceof Error?err.message:"Request failed")}finally{wait(false)}}
 return <Card title={title}><form onSubmit={send}>{children}<button className="primary" disabled={busy}>{busy?busyLabel:submitLabel}</button><p role={bad?"alert":"status"}>{message}</p></form></Card>;
}
export function Field({name,label,type="text",required=true,initial,...rest}:{name:string;label:string;type?:string;required?:boolean;initial?:string|number;min?:number;max?:number;step?:string;maxLength?:number}){
 return <label>{label}<input name={name} type={type} required={required} defaultValue={initial} {...rest}/></label>;
}
export const val=(f:FormData,key:string)=>String(f.get(key)||"").trim();
export const num=(f:FormData,key:string)=>Number(val(f,key));
export const date=(f:FormData,key:string)=>new Date(val(f,key)).toISOString();
export function ZonePick({zones,name="zone_id",current}:{zones:Zone[];name?:string;current?:string|null}){
 return <label>Risk zone<select name={name} defaultValue={current||""}><option value="">Select zone</option>{zones.map(z=><option value={z.id} key={z.id}>{z.name}</option>)}</select></label>;
}
export function Gate({user,roles,portal,children}:{user:Account|null;roles?:Account["role"][];portal?:"citizen"|"authority";children:ReactNode}){
 const loginTarget=portal?"login/"+portal:"login";
 if(!user)return <Card title="Portal sign-in required"><p>{portal==="authority"?"This dashboard is restricted to Disaster Intelligence / Authority accounts.":"Please select your dashboard portal and sign in to continue."}</p><Link to={loginTarget}>Go to {portal==="authority"?"Disaster Intelligence":"Citizen"} sign in</Link></Card>;
 if(roles&&!roles.includes(user.role))return <Card title="Wrong dashboard portal"><p>Your account ({user.role}) cannot access this portal dashboard. Sign out first to switch portals.</p><Link to={user.role==="citizen"?"citizen":"profile"}>{user.role==="citizen"?"Return to Citizen dashboard":"Account & Sign out"}</Link></Card>;
 return <>{children}</>;
}
export function ZoneDetails({z}:{z:Zone}){
 const band=z.latest_assessment?.risk_band||z.prediction?.band||"Unknown";
 return <div className="zoneInfo"><div className="between"><strong>{z.name}</strong><Badge level={band}/></div>
 {z.latest_assessment&&<p><small>ML risk score {(z.latest_assessment.risk_score*100).toFixed(0)}% · confidence {(z.latest_assessment.confidence*100).toFixed(0)}% · {z.latest_assessment.is_validated?"validated":"unvalidated prototype"} ({z.latest_assessment.data_provenance})</small></p>}
 {[["Rainfall",z.rainfall],["Water level",z.water_level],["Temperature",z.weather]].map(([label,m])=>{const record=m as Measure|null;return <div key={String(label)} className="row"><span>{String(label)}</span><span>{record?record.value+" "+record.unit:"No observation"}{record&&<small style={{display:"block"}}>{record.source} · {new Date(record.observed_at).toLocaleString()}</small>}</span></div>})}
 <Link to={"prediction/"+z.id}>Predictions & ML risk</Link></div>;
}
export function Dashboard({user}:{user:Account|null}){
 return <><Title title={user?"Welcome, "+user.name:"Citizen dashboard"} sub="Recorded environmental observations and submitted reports."/>
 <Query<Zone[]> path="risk-zones">{zs=>zs.length?<ZoneDetails z={zs.find(z=>z.id===user?.area_id)||zs[0]}/>:<Empty>No risk zones have been configured.</Empty>}</Query>
 <div className="actions"><Link to="map">Flood map</Link><Link to="report">Submit emergency report</Link><Link to="alerts">Notifications</Link></div>
 <Card title="My reports">{user?<Query<Case[]> path="reports">{rows=>rows.length?rows.map(r=><div className="row" key={r.id}><div><span>{r.emergency?"[SOS] ":""}{r.description}</span><small style={{display:"block"}}>{new Date(r.created_at).toLocaleString()} · {r.people??"Unknown"} people</small></div><Badge level={r.state==="resolved"||r.state==="closed"?"Low":r.emergency?"Critical":"Moderate"}/><strong>{r.state.replaceAll("_"," ")}</strong></div>):<Empty>No reports yet.</Empty>}</Query>:<Link to="login">Sign in to track your reports</Link>}</Card></>;
}
