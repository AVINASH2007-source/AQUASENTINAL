import {useCallback,useEffect,useState} from "react";
import {Siren,LocateFixed,WifiOff,RefreshCw} from "lucide-react";
import {request} from "./shared/api";
import {Card,Title} from "./ui";
import {type Account} from "./live";
import {
 enqueueAction,listPendingActions,removeAction,updateActionStatus,
 registerBackgroundSync,classifySyncOutcome,type OfflineActionRecord,
} from "./shared/offlineStore";

type SyncItemResult={client_id:string;status:string;detail?:string;case_id?:string};

export function LiveReport({user}:{user:Account|null}){
 const owner=user?.id||null;
 const [text,setText]=useState(""),[landmark,setLandmark]=useState(""),[people,setPeople]=useState(""),[emergency,setEmergency]=useState(false);
 const [point,setPoint]=useState<{lat:number;lon:number}>(),[gps,setGps]=useState(""),[busy,wait]=useState(false),[note,tell]=useState("");
 const [pending,setPending]=useState<OfflineActionRecord[]>([]);
 const [online,setOnline]=useState(navigator.onLine);
 const [editing,edit]=useState("");

 const reloadQueue=useCallback(async()=>{
  try{setPending(await listPendingActions(owner))}catch{setPending([])}
 },[owner]);

 const sync=useCallback(async()=>{
  if(!navigator.onLine){await reloadQueue();tell("Offline: report queued safely in IndexedDB. It will sync automatically when connected.");return}
  wait(true);
  try{
   const items=await listPendingActions(owner);
   if(!items.length){setPending([]);return}
   const res=await request<{results:SyncItemResult[]}>("v1/offline/sync",{
    method:"POST",
    credentials:owner?"same-origin":"omit",
    body:JSON.stringify({
     actions:items.map(r=>({
      client_id:r.client_id,
      kind:r.kind,
      client_timestamp:r.client_timestamp,
      payload:r.payload,
     })),
    }),
   });
   let syncedCount=0,conflictCount=0;
   for(const outcome of res.results){
    const action=classifySyncOutcome(outcome.status);
    if(action==="remove"){
     await removeAction(outcome.client_id);
     syncedCount+=1;
    }else if(action==="conflict"){
     await updateActionStatus(outcome.client_id,"conflict",outcome.detail||"Conflict detected");
     conflictCount+=1;
    }else{
     await updateActionStatus(outcome.client_id,"error",outcome.detail||"Retry pending");
    }
   }
   await reloadQueue();
   if(conflictCount>0){
    tell(`${syncedCount} synced, ${conflictCount} conflict(s) require review below.`);
   }else if(syncedCount>0){
    tell(`${syncedCount} report(s) synced safely to server. Await officer review.`);
   }
  }catch{
   tell("Sync deferred: network unreachable. Queued reports remain safe in IndexedDB.");
   await registerBackgroundSync();
  }finally{wait(false)}
 },[owner,reloadQueue]);

 useEffect(()=>{
  void reloadQueue();
  void sync();
  const onOnline=()=>{setOnline(true);void sync()};
  const onOffline=()=>setOnline(false);
  const onSwMsg=(e:MessageEvent)=>{if(e.data?.type==="vellamai.bg_sync")void sync()};
  window.addEventListener("online",onOnline);
  window.addEventListener("offline",onOffline);
  navigator.serviceWorker?.addEventListener("message",onSwMsg);
  return()=>{
   window.removeEventListener("online",onOnline);
   window.removeEventListener("offline",onOffline);
   navigator.serviceWorker?.removeEventListener("message",onSwMsg);
  };
 },[sync,reloadQueue]);

 return <><Title title="Emergency reporting" sub="Offline-first reporting backed by IndexedDB & Background Sync. Server receipt does not guarantee dispatch."/>
 <div className="split"><Card title="New report">
 <form onSubmit={async e=>{
  e.preventDefault();
  const clientId=editing||crypto.randomUUID();
  const payload:Record<string,unknown>={
   text:text.trim()||"Immediate help requested",
   landmark:landmark.trim()||null,
   people:people?Number(people):null,
   emergency,
   ...(point?{lat:point.lat,lon:point.lon}:{}),
  };
  try{
   await enqueueAction({
    client_id:clientId,
    owner,
    kind:"submit_report",
    payload,
    client_timestamp:new Date().toISOString(),
    attempts:0,
    status:"pending",
   });
   await registerBackgroundSync();
   edit("");setText("");setLandmark("");setPeople("");setPoint(undefined);
   tell(navigator.onLine?"Queued in IndexedDB. Synchronizing…":"Offline: saved safely on this device.");
   await reloadQueue();
   if(navigator.onLine)await sync();
  }catch{tell("Could not save report to local IndexedDB storage.")}
 }}>
 <div className="tabs"><button type="button" aria-pressed={!emergency} onClick={()=>setEmergency(false)}>Report flooding</button><button type="button" aria-pressed={emergency} onClick={()=>setEmergency(true)}><Siren/>SOS</button></div>
 <label>What is happening?<textarea required={!emergency} maxLength={2000} value={text} onChange={e=>setText(e.target.value)}/></label>
 <label>Landmark or address<input required={!point} maxLength={200} value={landmark} onChange={e=>setLandmark(e.target.value)}/></label>
 <label>People affected (if known)<input type="number" min={1} max={100000} value={people} onChange={e=>setPeople(e.target.value)}/></label>
 <button type="button" onClick={()=>{if(point){setPoint(undefined);setGps("");return}if(!navigator.geolocation){setGps("GPS unavailable");return}setGps("Locating…");navigator.geolocation.getCurrentPosition(p=>{setPoint({lat:p.coords.latitude,lon:p.coords.longitude});setGps("Location attached")},()=>setGps("Location unavailable. Enter a landmark."),{timeout:8000})}}><LocateFixed/>{point?"Remove GPS":"Use my location"}</button><p role="status">{gps}</p>
 <button disabled={busy} className={emergency?"sos":"primary"}>{emergency?"Submit SOS":"Submit report"}</button></form></Card>
 <Card title="Sync & conflict status">
  <p><strong>{online?"Online":"Offline"}</strong> {!online&&<WifiOff size={14} style={{display:"inline"}}/>} · {pending.length} pending in IndexedDB</p>
  <p role="status">{note||"Ready to submit."}</p>
  {pending.length>0&&<button disabled={busy} onClick={()=>void sync()}><RefreshCw size={15}/>Sync now</button>}
  {pending.map(item=><div className="row" key={item.client_id} style={{flexDirection:"column",alignItems:"stretch"}}>
   <div className="between"><strong>{item.status==="conflict"?"Conflict":item.status==="error"?"Retry pending":"Pending"}</strong><small>{new Date(item.client_timestamp).toLocaleTimeString()}</small></div>
   <small>{String(item.payload.text||"")}</small>
   {item.detail&&<small style={{color:"#a9182f"}}>{item.detail}</small>}
   {item.status==="conflict"&&<div className="actions" style={{marginTop:6}}>
    <button type="button" onClick={()=>{
     edit(crypto.randomUUID());
     setText(String(item.payload.text||""));
     setLandmark(String(item.payload.landmark||""));
     setPeople(item.payload.people?String(item.payload.people):"");
     setEmergency(Boolean(item.payload.emergency));
     void removeAction(item.client_id).then(reloadQueue);
    }}>Resubmit as new report</button>
    <button type="button" onClick={()=>void removeAction(item.client_id).then(reloadQueue)}>Discard</button>
   </div>}
  </div>)}
  <p><small>Pending reports persist across browser restarts in IndexedDB and sync automatically on reconnect or Service Worker Background Sync.</small></p>
 </Card></div></>;
}
