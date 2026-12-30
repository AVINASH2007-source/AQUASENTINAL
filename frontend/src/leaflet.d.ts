declare module "leaflet" {
 export type LatLngTuple=[number,number];
 export type Bounds={getSouth():number;getWest():number;getNorth():number;getEast():number};
 export type Layer={addTo(target:Map|Group):Layer;bindTooltip(text:string|HTMLElement):Layer;on(type:string,cb:(e:MapEvent)=>void):Layer};
 export type Group={addTo(target:Map):Group;clearLayers():void};
 export type MapEvent={latlng:{lat:number;lng:number}};
 export type Map={setView(latlng:LatLngTuple,zoom:number):Map;fitBounds(bounds:LatLngTuple[],options?:{maxZoom?:number}):Map;
 getBounds():Bounds;getCenter():{lat:number;lng:number};getZoom():number;on(type:string,cb:(e:MapEvent)=>void):Map;
 off(type:string,cb:(e:MapEvent)=>void):Map;remove():void;invalidateSize():Map};
 const L:{map(el:HTMLElement,options?:Record<string,unknown>):Map;tileLayer(url:string,options?:Record<string,unknown>):Layer;
 layerGroup():Group;rectangle(bounds:LatLngTuple[],options:Record<string,unknown>):Layer;
 circleMarker(point:LatLngTuple,options:Record<string,unknown>):Layer;polyline(points:LatLngTuple[],options:Record<string,unknown>):Layer;
 geoJSON(data:unknown,options?:Record<string,unknown>):Layer};
 export default L;
}
