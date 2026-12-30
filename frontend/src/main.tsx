import {useEffect,useRef,useState} from "react";
import {createRoot} from "react-dom/client";
import {Bell, Menu,X,ChevronDown,ArrowUpRight,UserRound,Siren} from "lucide-react";
import "@fontsource/plus-jakarta-sans/latin-400.css";
import "@fontsource/plus-jakarta-sans/latin-600.css";
import "@fontsource/plus-jakarta-sans/latin-700.css";
import "@fontsource/plus-jakarta-sans/latin-800.css";
import "./style.css";
import {Link,useSaved} from "./ui";
import {api,type Account,staff,useQuery} from "./live";
import {Forecast,Notifications,Intelligence} from "./live-intelligence";
import {LandingPage} from "./LandingPage";
import {Dashboard} from "./live";
import {GeoReportMap} from "./GeoReportMap";
import {Command,Resources,Rescue,Users} from "./live-operations";
import {LiveReport} from "./LiveReport";
import {AccountPage} from "./live-account";
import {ApiError} from "./shared/api";
import {useRealtime,requestNotificationPermission} from "./shared/realtime";

const mainLinks={home:"Home",map:"Flood map",prediction:"Predictions",alerts:"Alerts"};
const dashboards={citizen:"Citizen dashboard",intelligence:"Disaster intelligence",rescue:"Rescue teams",resources:"Resources",command:"Authority command"};
const titles:Record<string,string>={...mainLinks,...dashboards,users:"User management",profile:"Profile & settings",login:"Login",signup:"Sign up",register:"Citizen Registration",report:"Report SOS"};
function App(){
 const [route,navigate]=useState(location.hash.slice(1)||"home"),[menu,open]=useState(false),[drop,toggle]=useState(false);
 const [user,login]=useState<Account|null>(null),[authLoading,setAuthLoading]=useState(true),[authError,setAuthError]=useState("");
 const [warning,warn]=useState(false),[reduce]=useSaved("reduce",false);
 const demo=useQuery<{enabled:boolean;status?:string}>("weather-feed");
 const {status:liveStatus,lastEvent}=useRealtime();
 const [notifState,setNotifState]=useState(typeof Notification!=="undefined"?Notification.permission:"unsupported");
 const [page,index]=route.split("/");
 useEffect(()=>{if("serviceWorker" in navigator){navigator.serviceWorker.register("/sw.js").catch(()=>undefined)}},[]);
 useEffect(()=>{api<Account>("me").then(login).catch(e=>{if(!(e instanceof ApiError&&e.status===401))setAuthError(e.message)}).finally(()=>setAuthLoading(false))},[]);
 const header=useRef<HTMLElement>(null);
 useEffect(()=>{
  document.body.classList.toggle("reduce",reduce);
  const change=()=>{navigate(location.hash.slice(1)||"home");open(false);toggle(false);window.scrollTo(0,0);document.querySelector("main")?.focus()};
  const close=()=>{toggle(false);open(false)};
  const outside=(e:MouseEvent)=>{if(!header.current?.contains(e.target as Node))close()};
  const escape=(e:KeyboardEvent)=>{if(e.key==="Escape")close()};
  window.addEventListener("hashchange",change);
  const failure=()=>warn(true);
  window.addEventListener("storage-error",failure);
  document.addEventListener("click",outside);
  document.addEventListener("keydown",escape);
  return ()=>{window.removeEventListener("hashchange",change);window.removeEventListener("storage-error",failure);document.removeEventListener("click",outside);document.removeEventListener("keydown",escape)};
 },[]);
 useEffect(()=>{document.title=(titles[page]||"Not found")+" · AQUASENTINAL"},[page]);
 const nav=(obj:Record<string,string>)=>Object.entries(obj).map(([id,label])=><a key={id} href={"#"+id} aria-current={page===id?"page":undefined}>{label}</a>);
 const citizenLinks={citizen:"Citizen dashboard",map:"Flood map",alerts:"Alerts"};
 const contents=()=>{
  switch(page){
   case "home":return <LandingPage user={user}/>;
   case "login":case "signup":case "register":case "profile":return <AccountPage page={page} portalParam={index} user={user} update={login}/>;
   case "citizen":return !user?<AccountPage page="login" portalParam="citizen" user={user} update={login}/>:user.role!=="citizen"?<div className="account"><h1>Citizen Portal only</h1><p>You are signed in with a <strong>{user.role}</strong> account. Sign out to switch to the Citizen portal.</p><Link to={user.role==="responder"?"rescue":"command"}>Return to Disaster Intelligence</Link></div>:<Dashboard user={user}/>;
   case "map":return !user?<AccountPage page="login" user={user} update={login}/>:<GeoReportMap initial={index} user={user}/>;
   case "prediction":return !user?<AccountPage page="login" user={user} update={login}/>:user.role==="citizen"?<div className="account"><h1>Disaster Intelligence Portal only</h1><p>Flood predictions & ML risk engine are available in the Disaster Intelligence portal.</p><Link to="citizen">Return to Citizen dashboard</Link></div>:<Forecast initial={index} user={user}/>;
   case "alerts":return !user?<AccountPage page="login" user={user} update={login}/>:<Notifications user={user}/>;
   case "intelligence":return !user?<AccountPage page="login" portalParam="authority" user={user} update={login}/>:user.role==="citizen"?<div className="account"><h1>Disaster Intelligence Portal only</h1><p>Citizen accounts cannot access Disaster Intelligence tools. Sign out and sign in with an authorized account.</p><Link to="citizen">Return to Citizen dashboard</Link></div>:<Intelligence user={user}/>;
   case "report":return <LiveReport key={user?.id||"guest"} user={user}/>;
   case "command":return !user?<AccountPage page="login" portalParam="authority" user={user} update={login}/>:<Command user={user}/>;
   case "resources":return !user?<AccountPage page="login" portalParam="authority" user={user} update={login}/>:<Resources user={user}/>;
   case "rescue":return !user?<AccountPage page="login" portalParam="authority" user={user} update={login}/>:<Rescue user={user}/>;
   case "users":return !user?<AccountPage page="login" portalParam="authority" user={user} update={login}/>:<Users user={user}/>;
   default:return <><h1>Page not found</h1><Link to="home">Return home</Link></>
  }
 };
 return <><a className="skip" href="#content" onClick={e=>{e.preventDefault();document.querySelector("main")?.focus()}}>Skip to content</a>
 <header ref={header} onClick={e=>{if((e.target as Element).closest("a")){open(false);toggle(false)}}}><div className="wrap bar">
 <a className="brand" href="#home"><svg viewBox="0 0 42 44" aria-hidden="true"><path fill="#105bea" d="M21 1C17 9 3 18 3 28a18 16 0 0 0 36 0C39 18 25 9 21 1Z"/><path d="M3 25Q10 20 20 25T39 24M4 32Q11 27 20 32T38 31" stroke="white" fill="none" strokeWidth="3"/></svg>AQUASENTINAL</a>
 {user&&<nav className={menu?"open":""}>
  {user.role==="citizen"?nav(citizenLinks):<>
   {nav(mainLinks)}
   <div className="dropdown"><button aria-expanded={drop} onClick={()=>toggle(!drop)}>Dashboards <ChevronDown size={16}/></button>
   {drop&&<div>
    {nav(Object.fromEntries(Object.entries(dashboards).filter(([id])=>id!=="citizen"&&(staff(user)||(id==="rescue"&&user.role==="responder")))))}
    {user.role==="admin"&&<a href="#users">User management</a>}
   </div>}</div>
  </>}
  <a href="#profile" className="mobile">Profile & settings</a>
 </nav>}
 <div className="right">
 {!user?<><a href="#signup" style={{padding:"8px 12px"}}>Sign up</a><a className="sign" href="#login">Login<ArrowUpRight size={17}/></a></>:<>
  {page!=="home"&&<a href="#report" className="sos"><Siren size={18}/>SOS</a>}
  <a href="#alerts" className="bell" aria-label="Notifications"><Bell size={22}/></a>
  <a className="sign" href="#profile"><UserRound size={18}/>Profile</a>
  <button className="mobile" aria-label="Navigation menu" aria-expanded={menu} onClick={()=>open(!menu)}>{menu?<X/>:<Menu/>}</button>
 </>}
 </div></div></header>
 {demo.value?.enabled&&<div className="exercise-banner" role="status"><strong>HACKATHON EXERCISE</strong> · Simulated incidents, rescue resources and water levels. Weather feed: {demo.value.status==="live"?"live model data":demo.value.status==="stale"?"last fetched (stale)":"sample data — provider not connected"}. Prototype forecasts are not emergency warnings. <a href="#login">Switch demo role</a></div>}
 {warning&&<p role="alert">Storage unavailable. Local changes may be lost.</p>}
 <main id="content" tabIndex={-1}><div key={route} className={page==="home"?"landing":"wrap workspace"}>
 {page!=="home"&&<div className="crumb"><span>Chennai • Operational records · <strong style={{color:liveStatus==="connected"?"#066453":liveStatus==="offline"?"#a9182f":"#944800"}}>{liveStatus==="connected"?"Connected":liveStatus==="offline"?"Offline":"Reconnecting…"}</strong>{lastEvent&&lastEvent.type!=="connection.ready"?` · ${lastEvent.type}`:""}</span><div className="actions">{notifState==="default"&&<button onClick={()=>void requestNotificationPermission().then(setNotifState)}>Enable alerts</button>}<a href="#profile">Profile & settings</a></div></div>}
 {authLoading?<p role="status">Checking session…</p>:<>{authError&&<p role="alert">{authError} <button onClick={()=>location.reload()}>Retry</button></p>}{contents()}</>}</div></main>
 <footer><div className="wrap between"><span>AQUASENTINAL · Deployment and data coverage must be verified.</span><a href="#profile">Profile & settings</a></div></footer></>
}
createRoot(document.getElementById("root")!).render(<App/>);
