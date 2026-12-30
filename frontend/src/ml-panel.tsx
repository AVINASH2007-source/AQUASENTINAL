import {useState} from "react";
import {ShieldAlert,Activity,BarChart3,FlaskConical,History} from "lucide-react";
import {Card,Empty,Badge} from "./ui";
import {Query,api,staff,type Account,type Zone} from "./live";
import {color} from "./geo-types";

interface RiskDriver{feature:string;label:string;value:number;importance:number;status:string}
interface RainfallSummary{rain_1h_mm:number;rain_6h_mm:number;rain_24h_mm:number;rain_72h_mm:number;rain_intensity_ratio:number;rain_acceleration:number;antecedent_wetness_index:number;sample_count_24h:number;severity_label:string;trend_label:string}
interface WaterTrend{current_cm:number;rate_cm_hr:number;acceleration_cm_hr2:number;delta_6h_cm:number;pct_of_baseline:number;sample_count_12h:number;trend_label:string}
interface Assessment{
 id?:string;preview_only?:boolean;zone_id:string;model_version:string;model_name:string;
 data_provenance:string;is_validated:boolean;is_synthetic_input:boolean;is_synthetic_training?:boolean;
 risk_band:string;risk_score:number;confidence:number;probabilities:Record<string,number>;
 top_drivers:RiskDriver[];rainfall_summary:RainfallSummary;water_trend:WaterTrend;
 input_completeness:number;warnings:string[];assessed_at:string;
}
interface ModelStatus{
 available:boolean;status:string;message?:string;model_version?:string;model_name?:string;
 trained_at?:string;data_provenance?:string;is_synthetic_training?:boolean;is_validated?:boolean;
 metrics_summary?:Record<string,number>;limitations?:string[];disclaimer?:string;
}
interface ModelComparison{name:string;accuracy:number;macro_f1:number;weighted_f1:number;critical_recall:number;brier_score:number;ece:number;ordinal_mae:number}
interface ClassMetrics{precision:number;recall:number;f1:number;support:number}
interface ModelReport{
 model_version:string;selected_model_name:string;data_provenance:string;is_synthetic:boolean;
 splits:{train:number;val:number;test:number};
 comparison:ModelComparison[];
 selected_metrics:{accuracy:number;macro_f1:number;weighted_f1:number;critical_recall:number;high_or_critical_recall:number;brier_score:number;log_loss:number;ece:number;ordinal_mae:number;per_class:Record<string,ClassMetrics>;confusion_matrix:number[][];class_labels:string[]};
 feature_importances:Record<string,number>;
 limitations:string[];
}
interface SeriesPoint{observed_at:string;value:number;source:string}
interface ZoneAnalysis{
 zone_id:string;has_rainfall:boolean;has_water_level:boolean;
 rainfall_summary:RainfallSummary;water_trend:WaterTrend;
 rainfall_series:SeriesPoint[];water_level_series:SeriesPoint[];
}

function ProbabilityBars({probabilities}:{probabilities:Record<string,number>}){
 const order=["Low","Moderate","High","Critical"];
 return <div style={{display:"grid",gap:10,margin:"14px 0"}}>
  {order.map(cls=>{
   const pct=Math.round((probabilities[cls]||0)*100);
   return <div key={cls}>
    <div className="between"><span style={{fontWeight:700}}>{cls}</span><small>{pct}%</small></div>
    <div style={{height:12,background:"#e9eff7",borderRadius:99,overflow:"hidden"}}>
     <div style={{width:`${pct}%`,height:"100%",background:color(cls),borderRadius:99}}/>
    </div>
   </div>;
  })}
 </div>;
}

function AssessmentSummary({a}:{a:Assessment}){
 return <div>
  <div className="between" style={{marginBottom:10}}>
   <Badge level={a.risk_band}/>
   <strong>Score {(a.risk_score*100).toFixed(1)}% · Confidence {(a.confidence*100).toFixed(1)}%</strong>
  </div>
  <p><small>Model: {a.model_name} ({a.model_version}) · Completeness {Math.round(a.input_completeness*100)}% · {a.is_validated?"Validated":"Unvalidated prototype"} · {a.data_provenance}</small></p>
  <ProbabilityBars probabilities={a.probabilities}/>
  {a.top_drivers.length>0&&<div><h3>Top contributing drivers</h3>{a.top_drivers.map(d=><div className="row" key={d.feature}><span>{d.label} ({d.value})</span><small>{d.status==="elevated"?"Elevated":"Normal"} · imp {d.importance.toFixed(3)}</small></div>)}</div>}
  {a.warnings.length>0&&<div role="alert" style={{marginTop:12,borderRadius:10}}><strong>Limitations & warnings</strong><ul style={{margin:"6px 0 0",paddingLeft:18}}>{a.warnings.map((w,i)=><li key={i}><small>{w}</small></li>)}</ul></div>}
 </div>;
}

function HistoryChart({rows}:{rows:Assessment[]}){
 const ordered=[...rows].reverse();
 if(ordered.length<2)return null;
 const w=540,h=190,padL=44,padR=20,padT=20,padB=28;
 const x=(i:number)=>padL+((w-padL-padR)*i)/Math.max(1,ordered.length-1);
 const y=(v:number)=>h-padB-(h-padT-padB)*Math.max(0,Math.min(1,v));
 return <svg className="chart" viewBox={`0 0 ${w} ${h}`} role="img" aria-label="ML risk score and confidence history">
  {[0,0.25,0.5,0.75,1].map(t=><g key={t}><text x="2" y={y(t)+4}>{Math.round(t*100)}%</text><path d={`M${padL} ${y(t)}H${w-padR}`} stroke="#dce5f0"/></g>)}
  <polyline points={ordered.map((r,i)=>`${x(i)},${y(r.risk_score)}`).join(" ")} fill="none" stroke="#c52e40" strokeWidth="3"/>
  <polyline points={ordered.map((r,i)=>`${x(i)},${y(r.confidence)}`).join(" ")} fill="none" stroke="#115ce5" strokeWidth="2" strokeDasharray="6 4"/>
  {ordered.map((r,i)=><circle key={r.id||i} cx={x(i)} cy={y(r.risk_score)} r="4" fill={color(r.risk_band)}><title>{new Date(r.assessed_at).toLocaleString()} · {r.risk_band} ({Math.round(r.risk_score*100)}%)</title></circle>)}
 </svg>;
}

function MiniLineChart({series,label,unit,stroke}:{series:SeriesPoint[];label:string;unit:string;stroke:string}){
 if(!series.length)return <Empty>No {label.toLowerCase()} observations recorded yet.</Empty>;
 const vals=series.map(s=>s.value),max=Math.max(1,...vals);
 const w=500,h=150,padL=44,padR=16,padT=16,padB=20;
 const x=(i:number)=>padL+((w-padL-padR)*i)/Math.max(1,series.length-1);
 const y=(v:number)=>h-padB-(h-padT-padB)*(v/max);
 return <svg className="chart" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`${label} series in ${unit}`}>
  {[0,0.5,1].map(t=><g key={t}><text x="2" y={y(max*t)+4}>{Math.round(max*t)}</text><path d={`M${padL} ${y(max*t)}H${w-padR}`} stroke="#dce5f0"/></g>)}
  <polyline points={series.map((s,i)=>`${x(i)},${y(s.value)}`).join(" ")} fill="none" stroke={stroke} strokeWidth="2.5"/>
  {series.map((s,i)=><circle key={i} cx={x(i)} cy={y(s.value)} r="3.5" fill={stroke}><title>{new Date(s.observed_at).toLocaleString()} · {s.value} {unit}</title></circle>)}
 </svg>;
}

function ConfusionMatrix({matrix,labels}:{matrix:number[][];labels:string[]}){
 return <div style={{overflowX:"auto"}}><table style={{width:"100%",borderCollapse:"collapse",fontSize:".85rem"}}>
  <thead><tr><th style={{textAlign:"left",padding:6}}>Actual \\ Pred</th>{labels.map(l=><th key={l} style={{padding:6}}>{l}</th>)}</tr></thead>
  <tbody>{matrix.map((row,r)=>{
   const rowSum=Math.max(1,row.reduce((a,b)=>a+b,0));
   return <tr key={labels[r]}><th style={{textAlign:"left",padding:6}}>{labels[r]}</th>{row.map((val,c)=>{
    const alpha=Math.min(0.85,val/rowSum);
    return <td key={c} style={{textAlign:"center",padding:8,border:"1px solid #dce5f0",background:r===c?`rgba(22,139,114,${alpha})`:`rgba(197,46,64,${alpha*0.7})`,color:alpha>0.45?"#fff":"#102442",fontWeight:r===c?800:500}}>{val}</td>;
   })}</tr>;
  })}</tbody>
 </table></div>;
}

export function MLRiskPanel({user,zone}:{user:Account|null;zone?:Zone}){
 const [tab,setTab]=useState<"simulate"|"history"|"analysis"|"metrics">("simulate");
 const [preview,setPreview]=useState<Assessment|null>(null);
 const [assessMsg,setAssessMsg]=useState("");
 const [histRev,setHistRev]=useState(0);
 const [busy,setBusy]=useState(false);

 const [r1,setR1]=useState(24);
 const [r6,setR6]=useState(68);
 const [r24,setR24]=useState(120);
 const [wl,setWl]=useState(135);
 const [wlRate,setWlRate]=useState(9);
 const [elev,setElev]=useState(5.0);
 const [histFreq,setHistFreq]=useState(0.75);

 async function runPreview(){
  setBusy(true);setAssessMsg("");
  try{
   const res=await api<Assessment>("risk/predict","POST",{
    rain_1h_mm:r1,rain_6h_mm:r6,rain_24h_mm:r24,rain_72h_mm:r24*1.35,
    water_level_cm:wl,water_level_rate_cm_hr:wlRate,water_level_delta_6h_cm:wlRate*4.5,
    baseline_water_level_cm:100,elevation_m:elev,relative_elevation_m:elev-8,
    slope_pct:Math.max(0.2,elev*0.12),hist_flood_freq:histFreq,monsoon_season:true
   });
   setPreview(res);
  }catch(e){setAssessMsg(e instanceof Error?e.message:"Prediction preview failed")}
  finally{setBusy(false)}
 }

 async function runZoneAssessment(){
  if(!zone)return;
  setBusy(true);setAssessMsg("");
  try{
   const res=await api<Assessment>(`risk/assess/${zone.id}`,"POST",{});
   setPreview(res);
   setAssessMsg(`Saved assessment: ${res.risk_band} (${Math.round(res.risk_score*100)}%, confidence ${Math.round(res.confidence*100)}%).`);
   setHistRev(v=>v+1);
  }catch(e){setAssessMsg(e instanceof Error?e.message:"Assessment failed")}
  finally{setBusy(false)}
 }

 return <div style={{marginTop:24}}>
  <Query<ModelStatus> path="risk/status">{st=>
   st.available?<div role="alert" style={{borderRadius:12,marginBottom:16}}>
    <strong><ShieldAlert size={16} style={{display:"inline",marginRight:6}}/>ML Risk Engine: {st.model_name} ({st.model_version})</strong>
    <p style={{margin:"4px 0 0"}}><small>{st.disclaimer} · Test Macro-F1: {st.metrics_summary?.macro_f1?.toFixed(3)} · Critical Recall: {st.metrics_summary?.critical_recall?.toFixed(3)} · ECE: {st.metrics_summary?.ece?.toFixed(3)}</small></p>
   </div>:<Empty>{st.message||"ML risk engine not trained."}</Empty>
  }</Query>

  <div className="tabs">
   <button aria-pressed={tab==="simulate"} onClick={()=>setTab("simulate")}><FlaskConical size={16}/>What-if Simulator</button>
   <button aria-pressed={tab==="history"} onClick={()=>setTab("history")}><History size={16}/>Prediction History</button>
   <button aria-pressed={tab==="analysis"} onClick={()=>setTab("analysis")}><Activity size={16}/>Rain & Water Trends</button>
   <button aria-pressed={tab==="metrics"} onClick={()=>setTab("metrics")}><BarChart3 size={16}/>Model Evaluation</button>
  </div>

  {tab==="simulate"&&<div className="split">
   <Card title="Interactive risk assessment preview (unvalidated / what-if)">
    <div style={{display:"grid",gridTemplateColumns:"1fr 1fr",gap:12}}>
     <label>1h Rainfall ({r1} mm)<input type="range" min={0} max={100} value={r1} onChange={e=>setR1(Number(e.target.value))}/></label>
     <label>6h Rainfall ({r6} mm)<input type="range" min={0} max={220} value={r6} onChange={e=>setR6(Number(e.target.value))}/></label>
     <label>24h Rainfall ({r24} mm)<input type="range" min={0} max={350} value={r24} onChange={e=>setR24(Number(e.target.value))}/></label>
     <label>Water level ({wl} cm)<input type="range" min={0} max={350} value={wl} onChange={e=>setWl(Number(e.target.value))}/></label>
     <label>Rise rate ({wlRate} cm/h)<input type="range" min={-10} max={45} value={wlRate} onChange={e=>setWlRate(Number(e.target.value))}/></label>
     <label>Elevation ({elev.toFixed(1)} m)<input type="range" min={1} max={25} step={0.5} value={elev} onChange={e=>setElev(Number(e.target.value))}/></label>
     <label style={{gridColumn:"1 / -1"}}>Historical flood susceptibility ({histFreq.toFixed(2)})<input type="range" min={0} max={1} step={0.05} value={histFreq} onChange={e=>setHistFreq(Number(e.target.value))}/></label>
    </div>
    <div className="actions" style={{marginTop:14}}>
     <button className="primary" disabled={busy} onClick={()=>void runPreview()}>{busy?"Running…":"Run ML what-if preview"}</button>
     {staff(user)&&zone&&<button disabled={busy} onClick={()=>void runZoneAssessment()}>Assess & save zone: {zone.name}</button>}
    </div>
    {assessMsg&&<p role="status">{assessMsg}</p>}
   </Card>
   <Card title="Classification & confidence">
    {preview?<AssessmentSummary a={preview}/>:<Empty>Adjust parameters and run a preview to see Low / Moderate / High / Critical probabilities, confidence, and top drivers.</Empty>}
   </Card>
  </div>}

  {tab==="history"&&<Card title={`Prediction history${zone?" · "+zone.name:""}`}>
   <Query<Assessment[]> key={(zone?.id||"all")+histRev} path={zone?`risk/assessments?zone_id=${zone.id}`:"risk/assessments"}>{rows=>rows.length?<><p><small>Solid line: risk score (0–100%). Dashed line: confidence (0–100%).</small></p><HistoryChart rows={rows}/>{rows.map(r=><div className="row" key={r.id}><div><strong>{(r.risk_score*100).toFixed(1)}% · conf {(r.confidence*100).toFixed(0)}% · {new Date(r.assessed_at).toLocaleString()}</strong><p>{r.model_name} ({r.model_version}) · {r.data_provenance} · completeness {Math.round(r.input_completeness*100)}%</p></div><Badge level={r.risk_band}/></div>)}</>:<Empty>No ML risk assessments recorded yet. Officers can run an assessment from the simulator tab.</Empty>}</Query>
  </Card>}

  {tab==="analysis"&&<Card title={`Rainfall & water-level trend analysis${zone?" · "+zone.name:""}`}>
   {zone?<Query<ZoneAnalysis> path={`risk/zones/${zone.id}/analysis`}>{a=><div className="split">
    <div>
     <h3>Rainfall analysis ({a.rainfall_summary.severity_label} · {a.rainfall_summary.trend_label})</h3>
     <p><small>1h: {a.rainfall_summary.rain_1h_mm} mm · 6h: {a.rainfall_summary.rain_6h_mm} mm · 24h: {a.rainfall_summary.rain_24h_mm} mm · 72h: {a.rainfall_summary.rain_72h_mm} mm · AWI: {a.rainfall_summary.antecedent_wetness_index}</small></p>
     <MiniLineChart series={a.rainfall_series} label="Rainfall" unit="mm" stroke="#115ce5"/>
    </div>
    <div>
     <h3>Water-level trend ({a.water_trend.trend_label})</h3>
     <p><small>Current: {a.water_trend.current_cm} cm · Slope: {a.water_trend.rate_cm_hr} cm/h · 6h Δ: {a.water_trend.delta_6h_cm} cm · Baseline ratio: {a.water_trend.pct_of_baseline}×</small></p>
     <MiniLineChart series={a.water_level_series} label="Water level" unit="cm" stroke="#00897e"/>
    </div>
   </div>}</Query>:<Empty>Select a monitored zone to inspect rainfall and water-level trends.</Empty>}
  </Card>}

  {tab==="metrics"&&<Query<ModelReport> path="risk/model-metrics">{rep=><div className="split">
   <Card title={`Model comparison (${rep.is_synthetic?"synthetic benchmark":"historical"})`}>
    <p><small>Selected: <strong>{rep.selected_model_name}</strong> · Splits: train {rep.splits.train} / val {rep.splits.val} / test {rep.splits.test}</small></p>
    <div style={{overflowX:"auto"}}><table style={{width:"100%",borderCollapse:"collapse",fontSize:".85rem"}}>
     <thead><tr><th style={{textAlign:"left",padding:6}}>Model</th><th>Macro-F1</th><th>Crit Recall</th><th>Brier</th><th>ECE</th><th>Ord MAE</th></tr></thead>
     <tbody>{rep.comparison.map(m=><tr key={m.name} style={{fontWeight:m.name===rep.selected_model_name?800:400,borderTop:"1px solid #dce5f0"}}><td style={{padding:6}}>{m.name}</td><td style={{textAlign:"center"}}>{m.macro_f1.toFixed(3)}</td><td style={{textAlign:"center"}}>{m.critical_recall.toFixed(3)}</td><td style={{textAlign:"center"}}>{m.brier_score.toFixed(3)}</td><td style={{textAlign:"center"}}>{m.ece.toFixed(3)}</td><td style={{textAlign:"center"}}>{m.ordinal_mae.toFixed(3)}</td></tr>)}</tbody>
    </table></div>
    <h3 style={{marginTop:16}}>Confusion matrix (held-out test)</h3>
    <ConfusionMatrix matrix={rep.selected_metrics.confusion_matrix} labels={rep.selected_metrics.class_labels}/>
   </Card>
   <Card title="Feature importance & documented limitations">
    {Object.entries(rep.feature_importances).sort((a,b)=>b[1]-a[1]).slice(0,8).map(([k,v])=><div key={k} style={{marginBottom:8}}>
     <div className="between"><small>{k}</small><small>{(v*100).toFixed(1)}%</small></div>
     <div style={{height:9,background:"#e9eff7",borderRadius:99,overflow:"hidden"}}><div style={{width:`${Math.min(100,v*400)}%`,height:"100%",background:"#115ce5",borderRadius:99}}/></div>
    </div>)}
    <h3 style={{marginTop:16}}>Model limitations</h3>
    <ul style={{paddingLeft:18}}>{rep.limitations.map((l,i)=><li key={i}><small>{l}</small></li>)}</ul>
   </Card>
  </div>}</Query>}
 </div>;
}
