import {useState} from "react";
import {Card,Empty,Title,Badge} from "./ui";
import {api,Query,Action,Editor,Field,val,num,staff,Gate,type Account,type Case,type Job,type Team,type Resource} from "./live";
import {CaseAgentPanel,AgentRunsQueue} from "./agent-panel";

function Review({row,refresh}:{row:Case;refresh:()=>void}){
 return <Editor title="Officer review" done={refresh} submit={f=>api("incidents/"+row.id+"/review","POST",{version:row.version,people:val(f,"people")?num(f,"people"):null,needs_boat:f.has("boat")})}>
 <Field name="people" type="number" min={1} label="People affected (if known)" initial={row.people??""} required={false}/><label><input type="checkbox" name="boat" defaultChecked={!!row.needs_boat}/>Boat required</label></Editor>;
}
function Assign({row,refresh}:{row:Case;refresh:()=>void}){
 return <Query<Team[]> path="teams">{teams=><Query<Resource[]> path="resources">{resources=><Editor title="Authorize team allocation" done={refresh} submit={f=>api("incidents/"+row.id+"/allocations","POST",{team_id:val(f,"team"),version:row.version,resources:Object.fromEntries(resources.filter(r=>num(f,r.id)>0).map(r=>[r.id,num(f,r.id)]))})}>
 <label>Eligible available team<select name="team" required><option value="">Select team</option>{teams.filter(t=>t.active&&t.available&&(!row.needs_boat||t.has_boat)).map(t=><option value={t.id} key={t.id}>{t.name}</option>)}</select></label>
 {resources.map(r=><Field key={r.id} name={r.id} label={r.name+" to reserve ("+(r.quantity-r.reserved)+" free)"} type="number" min={0} max={r.quantity-r.reserved} initial={0}/>)}
 <p>Confirm route, access and equipment independently before authorizing.</p></Editor>}</Query>}</Query>;
}
export function Command({user}:{user:Account|null}){
 const [offset,page]=useState(0);
 return <><Title title="Authority command centre" sub="Review received cases and authorize rescue assignments."/><Gate user={user} roles={["admin","officer"]}>
 <Query<Record<string,unknown>> path="analytics">{(a,reload)=><Card title="Operational totals" action={<button onClick={reload}>Refresh</button>}>{Object.entries(a).map(([k,v])=><div className="row" key={k}>{k.replaceAll("_"," ")}<b>{typeof v==="object"?Object.entries(v as Record<string,number>).map(([state,count])=>state+": "+count).join(" · "):String(v)}</b></div>)}</Card>}</Query>
 <AgentRunsQueue/>
 <Query<Case[]> path={"incidents?limit=100&offset="+offset}>{(rows,reload)=><Card title="Incident queue" action={<div className="actions"><button onClick={reload}>Refresh</button><button disabled={!offset} onClick={()=>page(offset-100)}>Previous</button><button disabled={rows.length<100} onClick={()=>page(offset+100)}>Next</button></div>}>{rows.length?rows.map(row=><article className="notice" key={row.id}><div className="between"><h3>{row.emergency?"SOS · ":""}{row.state.replaceAll("_"," ")}</h3><div className="actions">{row.emergency?<Badge level="Critical"/>:null}<small>{new Date(row.created_at).toLocaleString()}</small></div></div><p>{row.description}</p><p>{row.landmark||"No landmark"} · {row.lat===null?"No GPS":row.lat+", "+row.lon} · {row.people??"Unknown"} people</p>
 {row.state!=="closed"&&<CaseAgentPanel caseId={row.id} onUpdated={reload}/>}
 {row.state==="received"&&<Review row={row} refresh={reload}/>}
 {row.state==="review"&&<details><summary>Review and allocate</summary><Review row={row} refresh={reload}/><Assign row={row} refresh={reload}/></details>}
 {row.state==="resolved"&&<Action act={()=>api("incidents/"+row.id+"/close","POST")} done={reload}>Close resolved case</Action>}</article>):<Empty>No cases received.</Empty>}</Card>}</Query>
 </Gate></>;
}
const next:Record<string,string>={issued:"acknowledged",acknowledged:"en_route",en_route:"on_scene",on_scene:"completed"};
function TeamLocation({team}:{team:Team}){
 return <Editor title={"Record position · "+team.name} submit={f=>api("geo/teams/"+team.id+"/position","PUT",{lat:num(f,"lat"),lon:num(f,"lon")})}>
 <Field name="lat" label="Latitude (WGS84)" type="number" min={-90} max={90} step="any"/>
 <Field name="lon" label="Longitude (WGS84)" type="number" min={-180} max={180} step="any"/>
 <p>Only submit a confirmed current position.</p></Editor>;
}
export function Rescue({user}:{user:Account|null}){
 const [show,set]=useState(false);
 return <><Title title="Rescue team dashboard" sub="Team-specific assignments and confirmed progress."/><Gate user={user} roles={["responder","officer","admin"]}>
 <Query<Team[]> path="teams">{teams=>teams.map(t=><TeamLocation key={t.id} team={t}/>)}</Query><div className="tabs"><button aria-pressed={!show} onClick={()=>set(false)}>Active</button><button aria-pressed={show} onClick={()=>set(true)}>Completed</button></div>
 <Query<Job[]> path="allocations">{(jobs,reload)=><><button onClick={reload}>Refresh assignments</button>{jobs.filter(j=>(j.state==="completed")===show).length?jobs.filter(j=>(j.state==="completed")===show).map(j=><Card key={j.id} title={j.team_name}><p>{j.description}</p><p>{j.landmark||"No landmark"} · {j.people??"Unknown"} people</p><strong>{j.state.replaceAll("_"," ")}</strong>{user?.role==="responder"&&next[j.state]&&<Action act={()=>api("allocations/"+j.id+"/progress","POST",{state:next[j.state]})} done={reload}>{next[j.state].replaceAll("_"," ")}</Action>}</Card>):<Empty>No assignments in this view.</Empty>}</>}</Query></Gate></>;
}
export function Resources({user}:{user:Account|null}){
 return <><Title title="Resource management" sub="Recorded inventory, reservations, rescue teams and membership."/><Gate user={user} roles={["admin","officer"]}>
 <Query<Resource[]> path="resources">{(rows,reload)=><div className="split"><Card title="Inventory">{rows.length?rows.map(r=><div key={r.id} className="notice"><h3>{r.name} · {r.quantity-r.reserved} available</h3><progress max={r.quantity||1} value={r.reserved}/><p>{r.reserved} reserved / {r.quantity}</p><div className="between"><Action disabled={r.quantity<=r.reserved} act={()=>api("resources/"+r.id,"PATCH",{quantity:r.quantity-1,expected_quantity:r.quantity})} done={reload}>− 1</Action><Action act={()=>api("resources/"+r.id,"PATCH",{quantity:r.quantity+1,expected_quantity:r.quantity})} done={reload}>+ 1</Action></div></div>):<Empty>No resources recorded.</Empty>}</Card><Editor title="Add resource" done={reload} submit={f=>api("resources","POST",{name:val(f,"name"),quantity:num(f,"quantity")})}><Field name="name" label="Resource name"/><Field name="quantity" label="Total quantity" type="number" min={0}/></Editor></div>}</Query>
 <Query<Team[]> path="teams">{(teams,reload)=><div className="split"><Card title="Rescue teams">{teams.length?teams.map(t=><div className="row" key={t.id}>{t.name}<span>{t.available?"Available":"Assigned"} · {t.has_boat?"Boat":"No boat"}</span></div>):<Empty>No rescue teams.</Empty>}</Card>
 <Editor title="Register team" done={reload} submit={f=>api("teams","POST",{name:val(f,"name"),has_boat:f.has("boat")})}><Field name="name" label="Team name"/><label><input type="checkbox" name="boat"/>Boat capability</label></Editor>
 {user?.role==="admin"&&<Query<Account[]> path="users">{accounts=><Editor title="Assign responder to team" submit={f=>api("teams/"+val(f,"team")+"/members","POST",{account_id:val(f,"account")})}><label>Team<select name="team" required><option value="">Select team</option>{teams.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select></label><label>Responder<select name="account" required><option value="">Select responder</option>{accounts.filter(a=>a.role==="responder"&&a.active).map(a=><option value={a.id} key={a.id}>{a.name}</option>)}</select></label></Editor>}</Query>}</div>}</Query></Gate></>;
}
export function Users({user}:{user:Account|null}){
 return <><Title title="User management" sub="Manage staff permissions and revoke account access."/><Gate user={user} roles={["admin"]}><Query<Account[]> path="users">{(rows,reload)=>rows.filter(row=>row.id!==user?.id).map(row=><Editor title={row.name+" · "+row.email} key={row.id} done={reload} submit={f=>api("users/"+row.id,"PATCH",{role:val(f,"role"),active:f.has("active")})}>{row.id===user?.id?<p>Your administrator account cannot be modified here.</p>:<><label>Role<select name="role" defaultValue={row.role}>{["citizen","responder","officer","admin"].map(r=><option key={r}>{r}</option>)}</select></label><label><input type="checkbox" name="active" defaultChecked={!!row.active}/>Active</label></>}</Editor>)}</Query></Gate></>;
}
export function StaffMenu({user}:{user:Account|null}){return staff(user)?<a href="#command">Command centre</a>:null}
