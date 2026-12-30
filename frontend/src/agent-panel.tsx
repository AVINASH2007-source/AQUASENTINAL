import {useState} from "react";
import {Bot,CheckCircle2,XCircle,AlertTriangle} from "lucide-react";
import {Card,Empty,Badge} from "./ui";
import {api,Query} from "./live";

interface TeamRec{team_id:string;team_name:string;has_boat:boolean;distance_m:number|null;estimated_eta_min:number|null;allocation_score:number;high_risk_zone_intersections:string[];route_safety_status:string}
interface ResourceRec{resource_id:string;name:string;quantity:number;reason:string}
interface AgentRunSummary{id:string;case_id:string|null;status:string;priority_level:string;priority_score:number;approval_reason:string|null;created_at:string}
interface StepItem{agent_name:string;step_order:number;attempt:number;status:string;duration_ms:number;error:string|null}
interface AgentRunState{
 run_id:string;status:string;priority_level?:string;priority_score?:number;route_decision?:string;
 approval_reason?:string|null;requires_human_approval?:boolean;dispatched?:boolean;final_summary?:string;
 emergency_assessment?:{incident_type:string;urgency_level:string;urgency_score:number;people_affected:number|null;vulnerable_groups:string[];needs_boat:boolean;medical_requirement:string;detected_language:string;unknown_fields:string[]};
 flood_intelligence?:{zone_name:string|null;risk_band:string;risk_score:number;confidence:number;is_validated:boolean};
 verification_result?:{verification_status:string;evidence_confidence:number;nearby_corroborating_reports:number};
 resource_allocation?:{recommended_team:TeamRec|null;recommended_resources:ResourceRec[];unmet_constraints:string[]};
 communication_plan?:{citizen_alert_en:string;citizen_alert_ta:string;rescue_team_brief:string;officer_summary:string};
 execution_log?:StepItem[];
}

export function CaseAgentPanel({caseId,onUpdated}:{caseId:string;onUpdated?:()=>void}){
 const [run,setRun]=useState<AgentRunState|null>(null);
 const [note,setNote]=useState("");
 const [busy,setBusy]=useState(false);
 const [msg,setMsg]=useState("");

 async function launch(){
  setBusy(true);setMsg("");
  try{
   const res=await api<AgentRunState>("agents/runs","POST",{case_id:caseId});
   setRun(res);
   setMsg(res.status==="awaiting_approval"?"Workflow paused for officer approval (LangGraph HITL checkpoint).":`Workflow status: ${res.status}`);
   onUpdated?.();
  }catch(e){setMsg(e instanceof Error?e.message:"Failed to start multi-agent workflow")}
  finally{setBusy(false)}
 }

 async function decide(decision:"approve"|"reject"){
  if(!run)return;
  setBusy(true);setMsg("");
  try{
   const res=await api<AgentRunState>(`agents/runs/${run.run_id}/decision`,"POST",{decision,note});
   setRun(res);
   setMsg(decision==="approve"?"Approved: bilingual advisory published & audit event recorded.":"Rejected: no public alert sent.");
   onUpdated?.();
  }catch(e){setMsg(e instanceof Error?e.message:"Decision failed")}
  finally{setBusy(false)}
 }

 const recTeam=run?.resource_allocation?.recommended_team;
 return <div style={{marginTop:12,padding:14,background:"#f4f7fc",borderRadius:12,border:"1px solid #dce5f0"}}>
  <div className="between">
   <strong><Bot size={16} style={{display:"inline",marginRight:6}}/>7-Agent LangGraph Intelligence</strong>
   <button disabled={busy} onClick={()=>void launch()}>{busy?"Running…":run?"Re-run AI analysis":"Analyze with AI agents"}</button>
  </div>
  {msg&&<p role="status" style={{margin:"8px 0 0"}}><small>{msg}</small></p>}
  {run&&<div style={{marginTop:12}}>
   <div className="between" style={{marginBottom:8}}>
    <div className="actions">
     <Badge level={run.priority_level||"Unknown"}/>
     <small>Priority {run.priority_score??0}/100 · Status: <strong>{run.status.replaceAll("_"," ")}</strong> · Route: {run.route_decision||"—"}</small>
    </div>
   </div>
   <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(210px,1fr))",gap:10,fontSize:".87rem"}}>
    {run.emergency_assessment&&<div style={{background:"#fff",padding:10,borderRadius:8,border:"1px solid #e4ebf5"}}>
     <strong>Emergency Assessment</strong>
     <p style={{margin:"4px 0"}}>{run.emergency_assessment.incident_type.replaceAll("_"," ")} ({run.emergency_assessment.detected_language.toUpperCase()}) · Boat: {run.emergency_assessment.needs_boat?"Yes":"No"}</p>
     <small>People: {run.emergency_assessment.people_affected??"Unknown"} · Vulnerable: {run.emergency_assessment.vulnerable_groups.join(", ")||"None reported"}</small>
    </div>}
    {run.flood_intelligence&&<div style={{background:"#fff",padding:10,borderRadius:8,border:"1px solid #e4ebf5"}}>
     <strong>Flood Intelligence (ML)</strong>
     <p style={{margin:"4px 0"}}>{run.flood_intelligence.zone_name||"No zone"} · <Badge level={run.flood_intelligence.risk_band}/></p>
     <small>Score {Math.round(run.flood_intelligence.risk_score*100)}% · Conf {Math.round(run.flood_intelligence.confidence*100)}% · Unvalidated</small>
    </div>}
    {run.verification_result&&<div style={{background:"#fff",padding:10,borderRadius:8,border:"1px solid #e4ebf5"}}>
     <strong>Verification</strong>
     <p style={{margin:"4px 0"}}>{run.verification_result.verification_status.replaceAll("_"," ")}</p>
     <small>Evidence conf {Math.round(run.verification_result.evidence_confidence*100)}% · Nearby: {run.verification_result.nearby_corroborating_reports}</small>
    </div>}
    {run.resource_allocation&&<div style={{background:"#fff",padding:10,borderRadius:8,border:"1px solid #e4ebf5"}}>
     <strong>Recommended Team & Resources</strong>
     {recTeam?<p style={{margin:"4px 0"}}>{recTeam.team_name} {recTeam.distance_m!==null?`(${(recTeam.distance_m/1000).toFixed(2)} km · ~${recTeam.estimated_eta_min} min)`:""}</p>:<p style={{margin:"4px 0"}}>No eligible team available</p>}
     {recTeam&&recTeam.high_risk_zone_intersections.length>0&&<small style={{color:"#a9182f"}}><AlertTriangle size={12} style={{display:"inline"}}/> Crosses High/Critical zone: {recTeam.high_risk_zone_intersections.join(", ")}</small>}
     {run.resource_allocation.recommended_resources.length>0&&<div><small>Resources: {run.resource_allocation.recommended_resources.map(r=>`${r.name} ×${r.quantity}`).join(", ")}</small></div>}
    </div>}
   </div>
   {run.communication_plan&&<details style={{marginTop:10}}><summary><small>Drafted EN/TA alerts & briefing</small></summary>
    <p><small><strong>EN:</strong> {run.communication_plan.citizen_alert_en}</small></p>
    <p><small><strong>TA:</strong> {run.communication_plan.citizen_alert_ta}</small></p>
    <p><small><strong>Team brief:</strong> {run.communication_plan.rescue_team_brief}</small></p>
   </details>}
   {run.status==="awaiting_approval"&&<div style={{marginTop:12,padding:10,background:"#fff8e8",borderRadius:8,border:"1px solid #f0d799"}}>
    <p style={{margin:"0 0 8px"}}><small><strong>Human approval required:</strong> {run.approval_reason}</small></p>
    <input placeholder="Officer decision note (optional)" value={note} onChange={e=>setNote(e.target.value)} style={{marginBottom:8}}/>
    <div className="actions">
     <button className="primary" disabled={busy} onClick={()=>void decide("approve")}><CheckCircle2 size={16}/>Approve & publish alert</button>
     <button disabled={busy} onClick={()=>void decide("reject")}><XCircle size={16}/>Reject</button>
    </div>
   </div>}
   {run.execution_log&&run.execution_log.length>0&&<details style={{marginTop:8}}><summary><small>Agent execution trace ({run.execution_log.length} steps)</small></summary>
    {run.execution_log.map((s,i)=><div className="row" key={i}><small>#{s.step_order} {s.agent_name} (attempt {s.attempt})</small><small>{s.status} · {s.duration_ms} ms</small></div>)}
   </details>}
  </div>}
 </div>;
}

export function AgentRunsQueue(){
 return <Card title="Multi-agent workflow runs (persisted)">
  <Query<AgentRunSummary[]> path="agents/runs">{(rows,reload)=>rows.length?<>
   <div style={{marginBottom:8}}><button onClick={reload}>Refresh AI runs</button></div>
   {rows.map(r=><div className="row" key={r.id}>
    <div><strong>{r.priority_level} ({r.priority_score}/100) · {r.status.replaceAll("_"," ")}</strong>
    <p><small>{r.approval_reason||"No approval pending"} · {new Date(r.created_at).toLocaleString()}</small></p></div>
    <Badge level={r.priority_level}/>
   </div>)}
  </>:<Empty>No multi-agent workflow runs yet. Click "Analyze with AI agents" on any incident below.</Empty>}</Query>
 </Card>;
}
