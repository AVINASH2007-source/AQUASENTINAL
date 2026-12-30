export type Point={lat:number;lon:number};
export type Extent={s:number;w:number;n:number;e:number};
export const localExtent=(p:Point):Extent=>({s:Math.max(-90,p.lat-.04),w:Math.max(-180,p.lon-.04),n:Math.min(90,p.lat+.04),e:Math.min(180,p.lon+.04)});
export function params(e:Extent){return new URLSearchParams(Object.entries(e).map(([k,v])=>[k,String(v)])).toString()}
export const color=(risk:string)=>({Critical:"#8b0a2c",High:"#c52e40",Moderate:"#c77a09",Low:"#168b72",Unknown:"#73839c"}[risk]||"#73839c");
export type Dataset<T>={items:T[];source?:string;status:string};
export type LatestAssessment={id:string;risk_band:string;risk_score:number;confidence:number;model_name:string;model_version:string;data_provenance:string;is_validated:number;is_synthetic_input:number;assessed_at:string};
export type MapZone={id:string;name:string;south:number;west:number;north:number;east:number;prediction:{band:string;source:string;valid_at:string}|null;latest_assessment?:LatestAssessment|null};
export type Rain=Point&{mm:number|null;valid_at:string};
export type Terrain=Point&{elevation_m:number;relative_low:boolean;max_sample_gradient_pct:number};
export type Cluster=Point&{count:number;emergency:number};
export type Team=Point&{id:string;name:string;available:number;recorded_at:string|null;distance_m?:number};
export type Place=Point&{name:string;region?:string};
export type Route={geometry:{type:string;coordinates:number[][]};distance_m:number;duration_s:number;known_high_risk_intersections:string[];status:string};
export type Water={type:"FeatureCollection";features:{type:"Feature";geometry:{type:"LineString";coordinates:number[][]};properties:{name:string;waterway:string|null;flood_tag:boolean}}[];source:string;truncated:boolean;status:string;data_timestamp?:string|null};
