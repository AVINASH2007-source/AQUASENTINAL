import {spawn} from 'node:child_process';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {once} from 'node:events';
import assert from 'node:assert/strict';
import {createServer} from 'vite';

const dir=await mkdtemp(join(tmpdir(),'vellamai-test-'));
const browser=spawn(process.env.CHROME_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
 ['--headless=new','--disable-crashpad-for-testing','--disable-gpu','--no-first-run','--disable-background-networking','--disable-extensions','--remote-debugging-port=0','--user-data-dir='+dir,'about:blank'],
 {windowsHide:true,stdio:['ignore','ignore','ignore']});
const api=spawn(process.env.PYTHON_PATH||'.venv/Scripts/python.exe',['-m','uvicorn','app.main:app','--port','8187'],{
 cwd:'../backend',env:{...process.env,DB_MODE:'demo',GEO_EXTERNAL:'0',DEMO_FILE:join(dir,'test.db'),OFFICER_KEY:'test-only'},
 windowsHide:true,stdio:'ignore'});
const server=await createServer({server:{port:5187,host:'127.0.0.1',open:false,proxy:{'/api':{target:'http://127.0.0.1:8187'}}}});
let ws;
try{
 await server.listen();
 let port;
 for(let i=0;i<80&&!port;i++){
   await delay(150);
   try{port=(await readFile(join(dir,'DevToolsActivePort'),'utf8')).split('\n')[0].trim()}catch{}
 }
 assert(port,'Chrome did not start');
 const tabs=await (await fetch('http://127.0.0.1:'+port+'/json')).json();
 ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
 await once(ws,'open');
 let id=0;
 const pending=new Map(),errors=[];
 ws.onmessage=e=>{
   const m=JSON.parse(e.data);
   if(m.method==='Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.text);
   if(pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id)}
 };
 function send(method,params={}){
   return new Promise((resolve,reject)=>{
     const timer=setTimeout(()=>reject(Error('Timeout '+method)),30000);
     pending.set(++id,r=>{clearTimeout(timer);if(r.error)reject(Error(r.error.message));else resolve(r.result)});
     ws.send(JSON.stringify({id,method,params}));
   });
 }
 async function run(expression){
   const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
   if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||expression);
   return r.result.value;
 }
 async function until(expression){
  for(let i=0;i<100;i++){if(await run('Boolean('+expression+')'))return;await delay(130)}
  throw Error(expression+' : '+await run('document.body.innerText.slice(0,400)'));
 }
 async function shot(name){
  if(!process.env.CAPTURE_UI)return;
  await delay(500);
  const r=await send('Page.captureScreenshot',{format:'png'});
  await writeFile('dist/'+name+'.png',Buffer.from(r.data,'base64'));
 }
 async function size(width,height){
  await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<700});
 }
 await send('Runtime.enable');
 await send('Network.enable');
 await send('Network.setBlockedURLs',{urls:['https://tile.openstreetmap.org/*']});
 await size(1380,920);
 await send('Page.navigate',{url:'http://127.0.0.1:5187/'});
 await until('document.querySelector(".hero")');
 await run('document.fonts.ready.then(()=>true)');
 await shot('desktop');
 const paths=['home','login','register','citizen','intelligence','map','prediction','report','rescue','resources','command','alerts','profile'];
 async function go(path){
  await run('location.hash='+JSON.stringify(path));await delay(160);
  await until('document.querySelector("h1") && !document.title.includes("Not found")');
  assert(await run('document.documentElement.scrollWidth<=innerWidth+1'),path+' overflows');
 }
 for(const width of [1380,1024,768,390,320]){
   await size(width,width===1380?920:830);
   for(const path of paths){
    await go(path);
    if(['map','prediction','home'].includes(path)&&width!==320)await shot(path+width);
   }
   console.log('All routes fit',width);
 }
 const click=async selector=>{await run('document.querySelector('+JSON.stringify(selector)+').click()');await delay(180)};
 const fill=async (selector,text)=>{await run(`(()=>{
 const el=document.querySelector(${JSON.stringify(selector)});
 Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set.call(el,${JSON.stringify(text)});
 el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));
 })()`);await delay(120)};
 const expect=text=>until('document.body.innerText.includes('+JSON.stringify(text)+')');
 await size(390,840);
 await go('home');
 await click('.right .mobile');await click('.dropdown button');await click('.dropdown a[href="#citizen"]');
 await expect('Citizen dashboard');
 await go('register');
 await fill('[name=name]','Test Citizen');await fill('[name=email]','citizen@example.test');await fill('[name=password]','Temporary-test-password!');
 await click('form .primary');await expect('Welcome, Test Citizen');
 await go('command');await expect('Your account does not have permission');
 await go('report');await click('.tabs button:nth-child(2)');await fill('textarea','Four people trapped');await fill('form input','Test station');
 await send('Network.enable');
 await send('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
 await click('form .sos');await expect('Delivery unconfirmed');
 assert.equal(await run('JSON.parse(localStorage.getItem("vellamai-v1-queue")).length'),1);
 await send('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});
 await expect('Report received by server');
 assert.equal(await run('JSON.parse(localStorage.getItem("vellamai-v1-queue")).length'),0);
 await go('citizen');await expect('Four people trapped');
 await go('profile');await click('.account .panel:last-child button.primary');await expect('Flood intelligence');
 await go('login');await fill('[name=email]','citizen@example.test');await fill('[name=password]','Temporary-test-password!');
 await click('form .primary');await expect('Welcome, Test Citizen');
 await go('citizen');await expect('Four people trapped');
 console.log('Registration, authentication, role gate, offline receipt and persistence passed');
 // Seed only the disposable test database using the real API and an explicit administrator.
 const {execFileSync}=await import('node:child_process');
 execFileSync(process.env.PYTHON_PATH||'.venv/Scripts/python.exe',['-c',
 'from app.db import open_database; from app.core.config import Settings; from app.api.accounts import insert_account; from app.api.contracts import Registration; db=open_database(Settings.load()); ctx=db.transaction(); q=ctx.__enter__(); insert_account(q,Registration(email="admin@example.test",name="Test Admin",password="Temporary-test-password!"),"admin"); ctx.__exit__(None,None,None); db.close()'],
 {cwd:'../backend',env:{...process.env,DB_MODE:'demo',GEO_EXTERNAL:'0',DEMO_FILE:join(dir,'test.db')},windowsHide:true});
 await go('profile');await click('.account .panel:last-child button.primary');await go('login');
 await fill('[name=email]','admin@example.test');await fill('[name=password]','Temporary-test-password!');await click('form .primary');await expect('Welcome, Test Admin');
 const post=async(path,body)=>JSON.parse(await run(`fetch("/api/v1/"+${JSON.stringify(path)},{method:"POST",headers:{"Content-Type":"application/json","X-Vellamai-Request":"1"},body:JSON.stringify(${JSON.stringify(body)})}).then(async r=>{if(!r.ok)throw Error(await r.text());return r.text()})`));
 const zone=await post('risk-zones',{name:'Test Adyar',south:12.9,west:80,north:13,east:80.2});
 await post('observations',{zone_id:zone.id,kind:'water_level',value:24,source:'Browser fixture',observed_at:new Date(Date.now()-60000).toISOString()});
 await post('predictions',{zone_id:zone.id,depth_cm:30,band:'Moderate',issued_at:new Date(Date.now()-60000).toISOString(),valid_at:new Date(Date.now()+3600000).toISOString(),source:'Test forecast',uncertainty:'Test data'});
 await post('notifications',{zone_id:zone.id,title:'Test notice',body:'Browser fixture'});
 await post('resources',{name:'Test boats',quantity:8});
 await go('map');await expect('Test Adyar');await click('[aria-label="Zoom in"]');await fill('[type=search]','unmapped');await expect('No matching zones');await fill('[type=search]','Adyar');await expect('24 cm');
 await run('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="Rainfall").click()');await expect('External geospatial providers disabled');
 await run('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="Clear overlays").click()');
 const team=await post('teams',{name:'Geo test team',lat:12.95,lon:80.1,has_boat:true});
 await run(`fetch('/api/v1/geo/teams/${team.id}/position',{method:'PUT',headers:{'Content-Type':'application/json','X-Vellamai-Request':'1'},body:JSON.stringify({lat:12.95,lon:80.1})}).then(r=>r.ok)`);
 await post('reports',{client_id:crypto.randomUUID(),text:'Spatial browser fixture',lat:12.95,lon:80.1,emergency:true});
 await run('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="Test Adyar").click()');
 await run('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="Incidents").click()');
 await expect('1 database clusters');
 await run('Array.from(document.querySelectorAll("button")).find(b=>b.textContent==="Nearby teams (10 km)").click()');
 await expect('1 recorded team locations');
 console.log('Staff incident clustering and nearby-team map overlays passed');

 await go('prediction');await expect('30 cm');await go('alerts');await expect('Test notice');await click('.panel button.primary');await expect('Test notice');
 await go('resources');await expect('8 available');await click('.panel .between button.primary:last-child');await expect('7 available');
 await go('command');await expect('Four people trapped');
 console.log('Database-backed map, forecast, notice, stock and command views passed');
 assert.deepEqual(errors,[]);
}finally{
 ws?.close();browser.kill();api.kill();await server.close();
 await rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:200}).catch(()=>{});
}
