import {ShieldCheck,Users,ArrowLeft,LogIn,UserPlus} from "lucide-react";
import {Card,Link,useSaved} from "./ui";
import {api,Editor,Field,Query,ZonePick,val,type Account,type Zone,Action,useQuery} from "./live";

export type Portal="citizen"|"authority";

export function AccountPage({page,portalParam,user,update}:{page:string;portalParam?:string;user:Account|null;update:(u:Account|null)=>void}){
 const demo=useQuery<{enabled:boolean}>("weather-feed");
 const [motion,reduce]=useSaved("reduce",false);
 const portal:Portal|null=portalParam==="citizen"?"citizen":portalParam==="authority"?"authority":null;

 if(page==="profile"){
  return <div className="account"><h1>Profile & settings</h1>
   {user?<Query<Zone[]> path="risk-zones">{zs=><Editor title={user.email+" · "+user.role} submit={async f=>update(await api<Account>("me","PATCH",{name:val(f,"name"),area_id:val(f,"zone_id")||null}))}><Field name="name" label="Display name" initial={user.name}/>{zs.length?<ZonePick zones={zs} current={user.area_id}/>:<p>No zones configured.</p>}</Editor>}</Query>:<Card title="Guest"><Link to="login">Choose Login or Sign up</Link></Card>}
   <Card title="Preferences"><label>Reduce motion<input type="checkbox" checked={motion} onChange={e=>{reduce(e.target.checked);document.body.classList.toggle("reduce",e.target.checked)}}/></label>
   {user&&<Action act={async()=>{await api("auth/logout","POST");update(null);location.hash="home"}}>Sign out</Action>}</Card>
  </div>;
 }

 // If already signed in, prevent switching portals without signing out first.
 if(user){
  const userPortal:Portal=user.role==="citizen"?"citizen":"authority";
  const homeHash=user.role==="citizen"?"citizen":user.role==="responder"?"rescue":"command";
  return <div className="account">
   <Card title={`Signed in (${userPortal==="citizen"?"Citizen Portal":"Disaster Intelligence Portal"})`}>
    <p>You are currently signed in as <strong>{user.name}</strong> ({user.role}).</p>
    <p><small>Sign out before signing into a different dashboard portal.</small></p>
    <div className="actions">
     <a className="primary" href={"#"+homeHash}>Go to my dashboard</a>
     <Action act={async()=>{await api("auth/logout","POST");update(null);location.hash="login"}}>Sign out to switch portal</Action>
    </div>
   </Card>
  </div>;
 }

 // Step 1 (Signup path): Select role before showing registration form.
 if(page==="signup"&&!portal){
  return <div className="wrap" style={{maxWidth:860,margin:"28px auto"}}>
   <a href="#home" className="link" style={{marginBottom:14}}><ArrowLeft size={16}/>Back to home</a>
   <h1 style={{marginBottom:8}}><UserPlus size={26} style={{display:"inline",marginRight:8,color:"#115ce5"}}/>Sign up — select your role</h1>
   <p style={{marginBottom:24}}>Choose who you are to continue to the right registration portal.</p>
   <div className="split" style={{gridTemplateColumns:"repeat(auto-fit,minmax(280px,1fr))",gap:20}}>
    <Card title="I am a Citizen">
     <p><Users size={20} style={{color:"#115ce5",display:"inline",marginRight:8}}/>Create a Citizen account to submit SOS reports, track rescue status, and receive flood alerts.</p>
     <div className="actions"><a className="primary" href="#register">Continue to Citizen Sign up</a></div>
    </Card>
    <Card title="I am from Disaster Intelligence">
     <p><ShieldCheck size={20} style={{color:"#0d2444",display:"inline",marginRight:8}}/>Authorized officer, admin, and responder accounts cannot be self-registered for security. Ask an administrator to provision your account, or sign in if you already have one.</p>
     <div className="actions"><a href="#login/authority">Sign in to Authority Portal</a></div>
    </Card>
   </div>
   <p style={{marginTop:18}}>Already have an account? <a href="#login" className="link" style={{display:"inline-flex"}}>Login instead</a></p>
  </div>;
 }

 // Registration form is strictly for Citizens only.
 if(page==="register"){
  return <div className="account">
   <a href="#signup" className="link" style={{marginBottom:14}}><ArrowLeft size={16}/>Change role</a>
   <h1>Citizen Registration</h1>
   <p><small>Creates a Citizen Portal account only. You will not be able to sign into the Disaster Intelligence portal with this account.</small></p>
   <Editor title="Create citizen account" submitLabel="Sign up" busyLabel="Signing up…" submit={async f=>{
    const body={email:val(f,"email"),password:String(f.get("password")||""),name:val(f,"name")};
    update(await api<Account>("auth/register","POST",body));
    location.hash="citizen";
   }}>
    <Field name="name" label="Display name" maxLength={80}/>
    <Field name="email" label="Email" type="email"/>
    <label>Password (12+ characters)<input name="password" type="password" minLength={12} maxLength={128} autoComplete="new-password" required/></label>
   </Editor>
   <Link to="login/citizen">Already registered? Citizen Login</Link>
  </div>;
 }

 // Step 1 (Login path): Must select role BEFORE showing any login form.
 if(!portal){
  return <div className="wrap" style={{maxWidth:860,margin:"28px auto"}}>
   <a href="#home" className="link" style={{marginBottom:14}}><ArrowLeft size={16}/>Back to home</a>
   <h1 style={{marginBottom:8}}><LogIn size={26} style={{display:"inline",marginRight:8,color:"#115ce5"}}/>Login — select your role</h1>
   <p style={{marginBottom:24}}>Select whether you are a Citizen or part of Disaster Intelligence / Authority. Each portal is strictly isolated—cross-portal logins are blocked.</p>
   <div className="split" style={{gridTemplateColumns:"repeat(auto-fit,minmax(280px,1fr))",gap:20}}>
    <Card title="I am a Citizen">
     <p><Users size={20} style={{color:"#115ce5",display:"inline",marginRight:8}}/>Report flooding or SOS emergencies, track your submitted requests, and view local flood advisories.</p>
     <div className="actions">
      <a className="primary" href="#login/citizen">Open Citizen Login</a>
     </div>
    </Card>
    <Card title="I am from Disaster Intelligence">
     <p><ShieldCheck size={20} style={{color:"#0d2444",display:"inline",marginRight:8}}/>Restricted to authorized officers, administrators, and rescue responders for command, AI coordination, and dispatch.</p>
     <div className="actions">
      <a className="primary" href="#login/authority">Open Authority Login</a>
     </div>
    </Card>
   </div>
   <p style={{marginTop:18}}>New to AQUASENTINAL? <a href="#signup" className="link" style={{display:"inline-flex"}}>Sign up here</a></p>
  </div>;
 }

 const isCitizen=portal==="citizen";
 const portalTitle=isCitizen?"Citizen Portal Login":"Disaster Intelligence Portal Login";
 const targetHash=(u:Account)=>u.role==="citizen"?"citizen":u.role==="responder"?"rescue":"command";

 return <div className="account">
  <a href="#login" className="link" style={{marginBottom:14}}><ArrowLeft size={16}/>Change role</a>
  <h1>{portalTitle}</h1>
  <p><small>{isCitizen?"Only citizen accounts can sign in here. Authority/responder accounts will be blocked.":"Only officer, admin, and responder accounts can sign in here. Citizen accounts will be blocked."}</small></p>
  {demo.value?.enabled&&<Card title="Demo access (this portal only)">
   <div className="actions">
    {(isCitizen?(["citizen"] as const):(["officer","responder","admin"] as const)).map(role=>
     <Action key={role} act={async()=>{
      const acc=await api<Account>("auth/login","POST",{email:role+"@vellamai.demo",password:"VellamaiDemo#2026",portal});
      update(acc);
      location.hash=targetHash(acc);
     }}>Open as {role}</Action>
    )}
   </div>
  </Card>}
  <Editor title={isCitizen?"Citizen credentials":"Authorized staff credentials"} submitLabel="Sign in" busyLabel="Signing in…" submit={async f=>{
   const acc=await api<Account>("auth/login","POST",{email:val(f,"email"),password:String(f.get("password")||""),portal});
   update(acc);
   location.hash=targetHash(acc);
  }}>
   <Field name="email" label="Email" type="email"/>
   <label>Password (12+ characters)<input name="password" type="password" minLength={12} maxLength={128} autoComplete="current-password" required/></label>
  </Editor>
  {isCitizen?<Link to="register">Need a citizen account? Sign up here</Link>:<p><small>Staff accounts are provisioned by an administrator.</small></p>}
 </div>;
}
