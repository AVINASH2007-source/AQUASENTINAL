import {useEffect,useRef,type ReactNode} from "react";
import {
 CloudRain,Waves,MapPinned,ShieldAlert,Bot,Siren,WifiOff,Radio,
 Route,ShieldCheck,Users,ArrowRight,BrainCircuit,CheckCircle2,MessageSquareWarning,
} from "lucide-react";
import {Stat} from "./ui";
import {Query,type Zone,type Account} from "./live";

function Reveal({children,className="",delay=0}:{children:ReactNode;className?:string;delay?:0|1|2|3}){
 const ref=useRef<HTMLDivElement>(null);
 useEffect(()=>{
  const el=ref.current;
  if(!el)return;
  if(typeof IntersectionObserver==="undefined"){el.classList.add("visible");return}
  const observer=new IntersectionObserver(entries=>{
   for(const entry of entries){
    if(entry.isIntersecting){entry.target.classList.add("visible");observer.unobserve(entry.target)}
   }
  },{threshold:0.12,rootMargin:"0px 0px -40px 0px"});
  observer.observe(el);
  return()=>observer.disconnect();
 },[]);
 const delayClass=delay?` reveal-delay-${delay}`:"";
 return <div ref={ref} className={`reveal${delayClass} ${className}`}>{children}</div>;
}

const AGENTS=[
 {icon:BrainCircuit,name:"Central Orchestrator",desc:"LangGraph StateGraph coordinating retries, conditional routing, and human-in-the-loop checkpoints."},
 {icon:CloudRain,name:"Flood Intelligence",desc:"Runs the calibrated ML risk model across rainfall, water-level trends, and terrain features."},
 {icon:MessageSquareWarning,name:"Emergency Assessment",desc:"Extracts structured incident details from English & Tamil citizen SOS reports without guessing."},
 {icon:CheckCircle2,name:"Incident Verification",desc:"Checks timestamp freshness, GPS, nearby corroborating reports, and environmental alignment."},
 {icon:Route,name:"Geospatial Intelligence",desc:"Ranks rescue teams by proximity and flags corridors intersecting High/Critical risk zones."},
 {icon:ShieldCheck,name:"Resource Allocation",desc:"Deterministic constraint optimizer matching boats, teams, and unreserved emergency stock."},
 {icon:Radio,name:"Communication & Alert",desc:"Drafts bilingual citizen advisories and team briefings pending authorized officer approval."},
];

const FEATURES=[
 {icon:CloudRain,title:"ML Flood Risk Engine",desc:"Classifies zones into Low, Moderate, High, and Critical with calibrated confidence, prediction history, and documented model limitations."},
 {icon:WifiOff,title:"Offline-First Resilience",desc:"Service Worker app shell and IndexedDB queue let citizens report SOS incidents without internet and sync safely on reconnect."},
 {icon:Radio,title:"Real-Time WebSocket Sync",desc:"Live alerts, incident updates, risk reassessments, and team status stream directly to connected dashboards."},
 {icon:ShieldAlert,title:"Human-in-the-Loop Safety",desc:"AI never auto-dispatches teams or public warnings. Every critical action pauses at an officer approval checkpoint."},
 {icon:Route,title:"Risk-Aware Rescue Routing",desc:"Evaluates candidate paths against known High/Critical zones and unverified road status before field dispatch."},
 {icon:Bot,title:"Full Audit Traceability",desc:"Every agent step, tool call, retry, approval decision, and allocation transition is persisted in the database."},
];

function LiveStats({zones}:{zones:Zone[]}){
 const rain=zones.flatMap(z=>z.rainfall?[z.rainfall.value]:[]);
 const levels=zones.flatMap(z=>z.water_level?[z.water_level.value]:[]);
 return <div className="stats">
  <Stat label="Latest mean rainfall" value={rain.length?(rain.reduce((a,b)=>a+b,0)/rain.length).toFixed(1):"—"} unit="mm" icon={CloudRain} color="blue"/>
  <Stat label="Highest water level" value={levels.length?Math.max(...levels):"—"} unit="cm" icon={Waves} color="teal"/>
  <Stat label="High / Critical zones" value={zones.filter(z=>["High","Critical"].includes(z.latest_assessment?.risk_band||z.prediction?.band||"")).length} icon={ShieldAlert} color="orange"/>
  <Stat label="Monitored zones" value={zones.length} icon={MapPinned} color="violet"/>
 </div>;
}

export function LandingPage({user}:{user:Account|null}){
 const dashboardHash=user?(user.role==="citizen"?"citizen":user.role==="responder"?"rescue":"command"):"login";
 return <>
  {/* Hero */}
  <section className="hero">
   <div className="wrap">
    <div className="location"><MapPinned size={16}/>Chennai, Tamil Nadu <span></span> Multi-Agent Disaster AI</div>
    <h1>Flood intelligence.<br/><em>Faster response.</em></h1>
    <p>AQUASENTINAL connects ML flood prediction, 7 cooperating AI agents, offline-first SOS reporting, and human-authorized rescue coordination in one unified platform.</p>
    <div className="actions">
     {user
      ?<a href={"#"+dashboardHash} className="primary">Open my dashboard<ArrowRight size={18}/></a>
      :<><a href="#login" className="primary">Login<ArrowRight size={18}/></a><a href="#signup" className="hero-sub-btn">Sign up</a></>}
     <a href="#report" className="sos"><Siren size={19}/>Report SOS</a>
    </div>
   </div>
  </section>

  {/* Live summary strip */}
  <div className="wrap overview">
   <Reveal><Query<Zone[]> path="risk-zones">{zones=><LiveStats zones={zones}/>}</Query></Reveal>
  </div>

  {/* How it works */}
  <section className="landing-section alt">
   <div className="wrap">
    <Reveal>
     <div className="section-head">
      <span className="section-kicker">How AQUASENTINAL works</span>
      <h2>From raw signal to verified rescue in one workflow</h2>
      <p>AQUASENTINAL does not stop at showing weather charts—it converts fragmented evidence into prioritized, human-approved response actions.</p>
     </div>
    </Reveal>
    <div className="flow-grid">
     <Reveal delay={1}><div className="flow-card"><div className="flow-step">1</div><h3>Understand the Flood</h3><p>Combines rainfall windows, water-level rise rates, terrain elevation, and bilingual English/Tamil citizen SOS reports into clean structured inputs.</p></div></Reveal>
     <Reveal delay={2}><div className="flow-card"><div className="flow-step">2</div><h3>Decide with 7 Agents</h3><p>A LangGraph multi-agent system verifies evidence, estimates ML flood risk, screens routes, and computes deterministic team & resource matches.</p></div></Reveal>
     <Reveal delay={3}><div className="flow-card"><div className="flow-step">3</div><h3>Approve & Coordinate</h3><p>Authorized officers review and approve recommendations at a HITL checkpoint before alerts publish or rescue teams are dispatched.</p></div></Reveal>
    </div>
   </div>
  </section>

  {/* 7 AI Agents */}
  <section className="landing-section">
   <div className="wrap">
    <Reveal>
     <div className="section-head">
      <span className="section-kicker"><Bot size={14}/>LangGraph Orchestration</span>
      <h2>Seven specialized AI agents working on shared state</h2>
      <p>Each agent performs real backend tool calls, geospatial math, ML inference, or deterministic optimization—not generic chatbot replies.</p>
     </div>
    </Reveal>
    <div className="agent-grid">
     {AGENTS.map((a,i)=>{const Icon=a.icon;return <Reveal key={a.name} delay={(i%3+1 as 1|2|3)}><div className="agent-card"><span className="icon blue"><Icon size={22}/></span><h3>{a.name}</h3><p>{a.desc}</p></div></Reveal>})}
    </div>
   </div>
  </section>

  {/* Key Capabilities */}
  <section className="landing-section alt">
   <div className="wrap">
    <Reveal>
     <div className="section-head">
      <span className="section-kicker">Core Capabilities</span>
      <h2>Engineered for real flood conditions</h2>
      <p>Built for degraded networks, unverified reports, limited rescue boats, and high-stakes decisions that demand human oversight.</p>
     </div>
    </Reveal>
    <div className="feature-grid">
     {FEATURES.map((f,i)=>{const Icon=f.icon;return <Reveal key={f.title} delay={(i%3+1 as 1|2|3)}><div className="feature-card"><span className="icon teal"><Icon size={22}/></span><div><h3>{f.title}</h3><p>{f.desc}</p></div></div></Reveal>})}
    </div>
   </div>
  </section>

  {/* Dual Portal CTA */}
  <section className="landing-section">
   <div className="wrap">
    <Reveal>
     <div className="section-head">
      <span className="section-kicker">Get Started</span>
      <h2>Two separate portals for two distinct roles</h2>
      <p>Choose Login or Sign up first, then select your role. Citizen and Disaster Intelligence accounts are strictly isolated and cannot cross-login.</p>
     </div>
    </Reveal>
    <div className="portal-cta-grid">
     <Reveal delay={1}>
      <div className="portal-card">
       <Users size={30} style={{color:"#115ce5"}}/>
       <h3>Citizen Portal</h3>
       <p>For residents seeking emergency help, flood updates, and request tracking.</p>
       <ul>
        <li>Submit English or Tamil SOS reports with GPS</li>
        <li>Works offline with IndexedDB & Background Sync</li>
        <li>Track live rescue progress & local advisories</li>
       </ul>
       <div className="actions">
        <a href="#login" className="primary">Login<ArrowRight size={17}/></a>
        <a href="#signup">Sign up</a>
       </div>
      </div>
     </Reveal>
     <Reveal delay={2}>
      <div className="portal-card authority">
       <ShieldCheck size={30} style={{color:"#7bb4ff"}}/>
       <h3>Disaster Intelligence & Authority</h3>
       <p>For authorized officers, administrators, and rescue field teams.</p>
       <ul>
        <li>Monitor live risk zones & ML assessment history</li>
        <li>Launch 7-agent AI coordination with HITL approval</li>
        <li>Manage rescue teams, boats, inventory & dispatch</li>
       </ul>
       <div className="actions">
        <a href="#login/authority" className="primary">Authority Login<ArrowRight size={17}/></a>
        <a href="#map" style={{color:"#dbe6f5"}}>View public flood map</a>
       </div>
      </div>
     </Reveal>
    </div>
   </div>
  </section>
 </>;
}
