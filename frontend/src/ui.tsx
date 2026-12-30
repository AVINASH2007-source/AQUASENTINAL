import {useState,type ReactNode} from "react";
import {ArrowRight,type LucideIcon} from "lucide-react";
function read<T>(key:string,fallback:T):T{try{const value=localStorage.getItem("vellamai.ui."+key);return value===null?fallback:JSON.parse(value)}catch{return fallback}}
function save(key:string,value:unknown){try{localStorage.setItem("vellamai.ui."+key,JSON.stringify(value));return true}catch{return false}}

export function useSaved<T>(key:string, initial:T):[T,(value:T)=>void] {
 const [value,set]=useState<T>(()=>read(key,initial));
 return [value,(v:T)=>{set(v);if(!save(key,v))window.dispatchEvent(new Event("storage-error"))}];
}
export function Title({title,sub,children}:{title:string;sub:string;children?:ReactNode}){
 return <div className="pageTitle"><div><h1>{title}</h1><p>{sub}</p></div>{children}</div>
}
export function Card({title,children,action}:{title:string;children:ReactNode;action?:ReactNode}){
 return <section className="panel"><div className="between"><h2>{title}</h2>{action}</div>{children}</section>
}
export function Empty({children}:{children:ReactNode}){return <p className="empty" role="status">{children}</p>}
export function Link({to,children}:{to:string;children:ReactNode}){return <a className="link" href={"#"+to}>{children} <ArrowRight size={16}/></a>}
export function Badge({level}:{level:string}){return <span className={"badge "+level}>{level}</span>}
export function Stat({label,value,unit,icon:Icon,color,series}:{label:string;value:string|number;unit?:string;icon:LucideIcon;color:string;series?:number[]}){
 return <div className={"stat "+color}><span className="icon"><Icon size={23}/></span><div><span>{label}</span><strong>{value} <small>{unit}</small></strong></div>
 {series&&<svg viewBox="0 0 72 35" aria-hidden="true"><defs><linearGradient id={color} x2="0" y2="1"><stop stopColor="currentColor" stopOpacity=".22"/><stop offset="1" stopColor="currentColor" stopOpacity="0"/></linearGradient></defs>
 <path d={"M0 35 "+series.map((y,x)=>"L"+x*6+" "+y).join(" ")+" L72 35Z"} fill={"url(#"+color+")"}/>
 <polyline points={series.map((y,x)=>x*6+","+y).join(" ")} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round"/></svg>}</div>
}
