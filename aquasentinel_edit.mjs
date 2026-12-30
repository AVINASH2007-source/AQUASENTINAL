import fs from 'node:fs/promises';
import {FileBlob,PresentationFile} from 'file:///C:/Program%20Files/WindowsApps/OpenAI.CodexPrimaryRuntime.v26-1221-1159-0_26.1221.1159.0_x64__3k8sg7r9htsxt/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
const p=await PresentationFile.importPptx(await FileBlob.load('HACKwithUP-input.pptx'));
console.log('Imported',p.slides.items.length);
const dir='aquasentinel_slide_media'; const sx=1280/1672,sy=720/941;
function box(n,name,x,y,w,h,txt='',size=16,bold=false,fill='#FFFFFF',typeface='Arial',color='#000000',align='left') {
 const s=p.slides.items[n-1].shapes.add({name,geometry:'rect',position:{left:x*sx,top:y*sy,width:w*sx,height:h*sy},fill,line:{style:'solid',fill:'none',width:0}});
 if(txt){s.text=txt; s.text.style={typeface,fontSize:size+'pt',bold,color,alignment:align,verticalAlignment:'middle',insets:0,wrap:'none'};}
 return s;
}
box(1,'AQUASENTINEL wordmark',47,164,1005,166,'AQUASENTINEL',82,true,'#FFFFFF','Arial Black');
box(3,'Solution header background',30,65,1632,81);
box(3,'Updated solution subtitle',37,66,1550,39,'Introducing AQUASENTINEL — An Intelligent Disaster Management Ecosystem',21.5,true);
box(3,'Updated solution description',37,109,1610,28,'AQUASENTINEL integrates Artificial Intelligence, Machine Learning, Geospatial Intelligence and Multi-Agent Systems to transform flood monitoring into coordinated disaster response.',12.5,false,'#FFFFFF','Arial Narrow');
box(3,'Updated workflow label',51,159,346,38,'How AQUASENTINEL Works',14,true,'#000000','Arial','#FFFFFF','center');
box(4,'Updated key features subtitle',30,65,1590,52,'Intelligent Features That Make AQUASENTINEL Different',22,true);
for(let n of [5,6,7])box(n,'Remove decorative slash',24,0,55,113);
box(8,'Updated conclusion subtitle',43,147,920,47,'AQUASENTINEL — From Flood Prediction to Intelligent Disaster Response.',16,true,'#FFFFFF','Arial Narrow');
box(8,'Updated conclusion paragraph background',43,231,910,177);
const lines=['AQUASENTINEL brings together predictive','intelligence, autonomous AI-agent collaboration','and geospatial awareness to support smarter,','faster and more coordinated disaster management.'];
for(let i=0;i<lines.length;i++)box(8,'Conclusion line '+(i+1),48,234+i*45,900,43,lines[i],20.5,false);
const output=await PresentationFile.exportPptx(p);await output.save('HACKwithUP-AQUASENTINEL.pptx');
console.log('Saved');
for(let i=0;i<p.slides.items.length;i++){try{let blob=await p.export({slide:p.slides.items[i],format:'png',scale:1});await fs.writeFile(dir+'/edited'+(i+1)+'.png',new Uint8Array(await blob.arrayBuffer()));console.log('rendered',i+1)}catch(e){console.error('Render failed',i+1,String(e))}}


