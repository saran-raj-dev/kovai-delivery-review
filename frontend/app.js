import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {DeliveryScene} from './scene.js';

const $ = id => document.getElementById(id);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x182d3d);
scene.fog = new THREE.FogExp2(0x182d3d,.0051);
const camera = new THREE.PerspectiveCamera(48,1,.1,350);
let renderer, orbit;
try {
  renderer = new THREE.WebGLRenderer({antialias:true});
  renderer.setPixelRatio(Math.min(1.75,devicePixelRatio));
  renderer.toneMapping=THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure=1.32;
  $('map').append(renderer.domElement);
  orbit = new OrbitControls(camera, renderer.domElement);
  orbit.enableDamping = true;
  orbit.maxPolarAngle = Math.PI * .49;
  orbit.minDistance = 4;
  orbit.maxDistance = 150;
} catch {
  $('map').textContent = 'WebGL is unavailable. You can still use the timeline, statistics and event log.';
}
const cameraOffset=new THREE.Vector3(8,5.5,9);
const lookAt=new THREE.Vector3();
const cameraStep=new THREE.Vector3();
const lightColor=new THREE.Color();
const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
let visual, follow=null, snapFollow=false, clipEnd=null, cameraScale=1;
const resetCamera = (top=false) => {
  follow=null;
  text('follow','Follow a drone');
  camera.position.set(top?0:33*cameraScale,top?79*cameraScale:30*cameraScale,top?.01:43*cameraScale);
  if (orbit) {orbit.target.set(0,0,0); orbit.update();}
};
$('overhead').onclick = () => resetCamera(true);
$('reset').onclick = () => resetCamera();
let replay, frameIndex=[], orderById=new Map(), cases=[], clicked=null, registry=[], epoch=0;
let rangeStart=-1, rangeEnd=0, playhead=-1, renderedTick=-Infinity, playing=false, lastTime=0;
const text = (id,value) => {$(id).textContent = value;};
const isAir = s => s && s[2] === 'IN_TRANSIT';
const gap = (a,b) => Math.abs(a[0]-b[0]) + Math.abs(a[1]-b[1]);
const describe = evt => evt.type === 'delivered' ? `${replay?.planned?'Scheduled drop':'Delivered'} #${evt.order} · ${evt.drone}` :
  evt.type === 'crashed' ? `Crash · ${evt.drone}` : `Returned · ${evt.drone}`;

function buildScene() {
  visual?.dispose(); registry=[];
  if (!renderer) return;
  visual=new DeliveryScene(scene,replay);
  registry.push(...visual.bases,...Array.from(visual.orders.values(),o=>o.pick));
  for(const id of Object.keys(frameIndex.at(-1).drones))registry.push(visual.addDrone(id,replay.vehicles?.[id]));
  cameraScale=Math.max(1,visual.extent/79);
}
function buildFrames() {
  const homes=new Map(replay.bases.flatMap(b=>(b.drones||[]).map(n=>[n,b.pos])));
  const drones=Object.create(null), delivered=new Map(), crashAt=new Map(), eventLog=[];
  const heading=Object.create(null);
  const cohort=new Set(replay.cohort), [on,off]=replay.window;
  let medical=0, crashes=0, initialIndex=0;
  frameIndex=replay.frames.map(f=>{
    for (const [id,d] of Object.entries(f.drones)) {
      const previous=drones[id];
      if(previous&&gap(previous[0],d[0])>.00001)heading[id]=Math.atan2(previous[0][0]-d[0][0],previous[0][1]-d[0][1]);
      drones[id]=d;
      if (!homes.has(id)) homes.set(id,replay.bases.length===1?replay.bases[0].pos:d[0]);
    }
    for (const evt of f.events) {
      const e={...evt,tick:f.tick};
      eventLog.push(e);
      if (e.type==='crashed') {crashes++; crashAt.set(e.drone,f.tick);}
      if (e.type==='delivered') {
        delivered.set(e.order,e);
        if (f.tick>=on && f.tick<=off && cohort.has(e.order)) medical++;
      }
    }
    let away=0;
    for (const [id,d] of Object.entries(drones))
      if (d[2]!=='CRASHED' && gap(d[0],homes.get(id))>1e-6) away++;
    return {...f,drones:{...drones},delivered:new Map(delivered), headings:{...heading}, crashAt:new Map(crashAt),homes,eventLog, count:eventLog.length,medical,crashes,away,index:initialIndex++};
  });
}

function validate(data) {
  if (data.version!==1 || !data.summary || ![data.orders,data.bases,data.frames,data.window,data.cohort].every(Array.isArray) ||
    !data.frames.length || !data.bases.length || data.frames.some((f,i)=>!Number.isInteger(f.tick) || !f.drones || !Array.isArray(f.events) ||
    (i>0 && f.tick!==data.frames[i-1].tick+1))) throw new Error('Expected a version 1 replay with consecutive ticks.');
  return data;
}
function install(data, custom=false) {
  replay=validate(data);
  orderById=new Map(replay.orders.map(o=>[o.id,o]));
  buildFrames(); buildScene();
  clicked=null; resetCamera(); clipEnd=null;
  rangeStart=replay.frames[0].tick; rangeEnd=replay.frames.at(-1).tick;
  const slider=$('timeline'); slider.min=rangeStart; slider.max=rangeEnd;
  text('source',custom?'IMPORTED REPLAY':replay.planned?'PLANNER OUTPUT':'SIMULATOR TELEMETRY');
  text('outcome-label',replay.planned?'Scheduled drops':'Delivered');
  text('away-label',replay.bases.length>1?'Away from bases':'Away from hub');
  text('scope',custom?'Imported version 1 replay.':cases.find(c=>c.id===replay.case)?.scope || replay.case);
  text('notes',replay.trajectory || '');
  text('away-label',replay.bases.length>1?'Away from bases':'Away from hub');
  const s=replay.summary;
  const need=s.target;
  text('summary',`${s.delivered}/${s.total} ${replay.planned?'scheduled (plan only).':`delivered · ${s.crashes} crashed · ${s.away} away. Storm medical: ${s.storm_delivered}/${replay.cohort.length}${need ? ` · ${s.storm_delivered>=need?'target reached':'target missed'}` : ''}.`}`);
  $('play').disabled=false; $('storm').disabled=false; slider.disabled=false;
  $('drop').disabled=!frameIndex.at(-1).eventLog.some(e=>e.type==='delivered');
  $('return').disabled=!frameIndex.at(-1).eventLog.some(e=>e.type==='returned');
  $('crash').disabled=!frameIndex.at(-1).eventLog.some(e=>e.type==='crashed');
  stop(); playhead=rangeStart; renderedTick=-Infinity;
  paintAt(playhead);
}

function pick(evt) {
  if (!renderer) return;
  const rect=renderer.domElement.getBoundingClientRect();
  const ray=new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2((evt.clientX-rect.left)/rect.width*2-1,1-(evt.clientY-rect.top)/rect.height*2),camera);
  const hit=ray.intersectObjects(registry).find(h=>h.object.visible&&h.object.parent.visible);
  clicked=hit?.object.userData || null;
  if (replay) inspect(frameIndex[Math.floor(playhead)-rangeStart]);
}
let startPointer;
renderer?.domElement.addEventListener('pointerdown',e=>{ startPointer=[e.clientX,e.clientY]; });
renderer?.domElement.addEventListener('pointerup',e=>{
  if (e.button===0 && startPointer && Math.hypot(e.clientX-startPointer[0],e.clientY-startPointer[1])<5) pick(e);
});
function inspect(f) {
  if (!clicked || !f) return text('inspect','Click a drone, order or base.');
  const {kind,id}=clicked;
  if (kind==='drone') {
    const d=f.drones[id];
    return text('inspect',d?`${id} · ${d[2].replaceAll('_',' ')} · ${d[1]===null?'':d[1]+'% battery · '}${d[3]} kg · (${d[0].map(n=>n.toFixed(1)).join(', ')})${d[4]?' · '+d[4]:''}`:id);
  }
  if (kind==='order') {
    const o=orderById.get(id), completed=f.delivered.get(id);
    return text('inspect',`#${id} · ${o.label} · ${o.mass} kg · ${completed?(replay.planned?'Scheduled at tick ':'Delivered at tick ')+completed.tick:f.tick<o.request?'Not yet requested':'Not delivered'}`);
  }
  const b=replay.bases[id];
  text('inspect',`${b.name}${b.closed?' · CLOSED':''} · (${b.pos.join(', ')})${b.inventory===undefined?'':` · ${b.inventory} orders staged`}`);
}
const height=(state,home)=>{
  if(replay?.vehicles?.[id]==='ground')return .23;
  if(!state)return .47;
  if(isAir(state))return 3.45;
  return home&&gap(state[0],home)<.001?.63:.46;
};

function animateScene(f,next,at) {
  if(!visual)return;
  const blend=reducedMotion.matches?0:at-Math.floor(at);
  if (follow && !f.drones[follow]) follow=null;
  for(const [id,a] of Object.entries(f.drones)){
    const b=next.drones[id]||a, base=f.homes.get(id), crashed=a[2]==='CRASHED';
    const airborne=isAir(a)||(isAir(b)&&blend>0);
    const selected=clicked?.kind==='drone'&&clicked.id===id;
    const visible=crashed||airborne||selected||id===follow||a[3]>0||a[2]==='CHARGING'||gap(a[0],base)>1e-6;
    const x=THREE.MathUtils.lerp(a[0][0],b[0][0],crashed?0:blend), z=THREE.MathUtils.lerp(a[0][1],b[0][1],crashed?0:blend);
    const crashAge=crashed?at-(f.crashAt.get(id)??at):0;
    const otherHeight=b[2]==='CRASHED'?height(a,base,id):height(b,base,id);
    const y=crashed?(reducedMotion.matches?.25:.25+2.75*Math.pow(1-Math.min(1,crashAge/1.15),2)):
      THREE.MathUtils.lerp(height(a,base,id),otherHeight,blend);
    const startYaw=f.headings[id]??next.headings[id]??0;
    const endYaw=next.headings[id]??startYaw;
    const turn=Math.atan2(Math.sin(endYaw-startYaw),Math.cos(endYaw-startYaw));
    const history=[];
    if(selected||id===follow||airborne){
      for(let j=f.index-(selected||id===follow?17:5);j<=f.index;j++){
        const d=frameIndex[j]?.drones[id];
        if(!d||d[2]==='CRASHED')continue;
        const last=history.at(-1);
        if(!last||Math.abs(last[0]-d[0][0])+Math.abs(last[2]-d[0][1])>.009)history.push([d[0][0],height(d,base,id),d[0][1]]);
      }
      history.push([x,y,z]);
    }
    visual.drone(id,{visible,x,y,z,yaw:startYaw+turn*blend,bank:airborne&&!reducedMotion.matches?turn*.16:0,
      time:reducedMotion.matches?0:at,air:airborne,loaded:a[3]>0,crashed,crashAge,selected,history});
    if(id===follow&&orbit){
      lookAt.set(x,Math.max(y,.5),z);
      if(snapFollow){camera.position.copy(lookAt).add(cameraOffset);orbit.target.copy(lookAt);snapFollow=false;}
      else {
        cameraStep.copy(lookAt).sub(orbit.target).multiplyScalar(reducedMotion.matches?1:.2);
        orbit.target.add(cameraStep);camera.position.add(cameraStep);
      }
    }
  }
  for(const [id,o] of orderById){
    const evt=f.delivered.get(id);
    visual.order(id,{visible:replay.bases.length>1||f.tick>=o.request,medical:o.medical,
      delivered:!!evt,elapsed:evt?(reducedMotion.matches?2:at-evt.tick):0});
  }
}

function paintAt(at) {
  const i=Math.floor(at)-rangeStart, f=frameIndex[i], next=frameIndex[i+1]||f;
  if (!f) return;
  animateScene(f,next,at);
  if (f.tick===renderedTick) return;
  renderedTick=f.tick;
  const [on,off]=replay.window;
  const forced=f.tick>=on&&f.tick<=off;
  lightColor.setHex(f.weather==='STORMY'?0x353948:f.weather==='WINDY'?0x263f4c:0x193344);
  scene.background.copy(lightColor);scene.fog.color.copy(lightColor);
  visual?.weather(f.weather);
  text('phase',forced?'FORCED STORM':'REPLAY');
  text('weather',f.weather); text('tick',f.tick<0?'Start':`Tick ${f.tick}`);
  text('delivered',`${f.delivered.size}/${replay.summary.total}`);
  text('crashes',f.crashes);text('away',f.away);
  text('medical',f.tick<on?'—':`${f.medical}/${replay.cohort.length}`);
  text('target',replay.cohort.length?`30% target: ${replay.summary.target} orders`:'No storm cohort');
  $('timeline').value=f.tick;
  const events=$('events');events.replaceChildren();
  for(const e of f.eventLog.slice(Math.max(0,f.count-16),f.count).reverse()){
    const li=document.createElement('li'), b=document.createElement('button');
    b.textContent=`${e.tick} · ${describe(e)}`;
    b.className=e.type==='crashed'?'red':e.type==='delivered'?'green':'cyan';
    b.onclick=()=>{seek(e.tick);if(e.drone)track(e.drone);else clicked={kind:'order',id:e.order};inspect(frameIndex[e.tick-rangeStart]);};
    li.append(b);events.append(li);
  }
  if (!f.count) {const li=document.createElement('li');li.textContent='No delivery, return or crash yet.'; events.append(li);}
  inspect(f);
}
function stop() {playing=false;clipEnd=null; text('play','▶ Play'); $('play').setAttribute('aria-label','Play replay');}
function seek(t) {stop(); playhead=t; paintAt(playhead);}
function track(id) {
  clicked={kind:'drone',id};
  follow=id;snapFollow=true;
  text('follow','Stop following');
  inspect(frameIndex[Math.floor(playhead)-rangeStart]);
}
function start() {playing=true;text('play','Ⅱ Pause');$('play').setAttribute('aria-label','Pause replay');}
function spotlight(type) {
  if(!replay)return;
  const e=frameIndex.at(-1).eventLog.find(e=>e.type===type);
  if(!e)return;
  seek(Math.max(rangeStart,e.tick-5));
  if(e.drone)track(e.drone);
  clipEnd=Math.min(rangeEnd,e.tick+3);
  start();
}
$('drop').onclick=()=>spotlight('delivered');
$('return').onclick=()=>spotlight('returned');
$('crash').onclick=()=>spotlight('crashed');
$('follow').onclick=()=>{
  if(!replay)return;
  if(follow){follow=null;text('follow','Follow a drone');return;}
  const f=frameIndex[Math.floor(playhead)-rangeStart];
  const active=Object.entries(f.drones).find(([,d])=>isAir(d));
  const first=frameIndex.find((row,i)=>i>=f.index&&Object.values(row.drones).some(isAir));
  if(clicked?.kind==='drone')track(clicked.id);
  else if(active)track(active[0]);
  else if(first) {
    seek(Math.max(rangeStart,first.tick-2));
    track(Object.entries(first.drones).find(([,d])=>isAir(d))[0]);start();
  }
};
$('play').onclick=()=>{
  if (!replay) return;
  if (playing) return stop();
  if (playhead>=rangeEnd) seek(rangeStart);
  start();
};
$('storm').onclick=()=>{if(replay) seek(Math.min(rangeEnd,replay.window[0]));};
$('timeline').oninput=e=>seek(Number(e.target.value));
$('seed-form').onsubmit=e=>{e.preventDefault();load();};
$('case').onchange=()=>load();
$('import').onchange=async e=>{
  const file=e.target.files[0]; if(!file) return;
  ++epoch; stop();
  try { if(file.size>24e6) throw new Error('Select a replay smaller than 24 MB.'); install(JSON.parse(await file.text()),true); }
  catch(err){ text('scope',`Import failed: ${err.message}`); }
  finally { e.target.value=''; }
};
async function json(url) {
  const res=await fetch(url), payload=await res.json();
  if(!res.ok) throw new Error(payload.error||`HTTP ${res.status}`);
  return payload;
}
async function load() {
  const request=++epoch;
  const id=$('case').value, seed=$('seed').value;
  stop(); text('scope','Running simulator…');
  try {
    const data=await json('/api/replay?'+new URLSearchParams({case:id,seed}));
    if(request===epoch) install(data);
  } catch(err) { if(request===epoch) text('scope',`Run failed: ${err.message}. Previous replay retained.`); }
}
new ResizeObserver(()=>{
  const w=$('map').clientWidth, h=$('map').clientHeight;
  if(renderer&&w&&h){renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();}
}).observe($('map'));
function loop(now) {
  const dt=Math.min(.08,(now-lastTime)/1000);lastTime=now;
  if(playing){const end=clipEnd??rangeEnd;playhead=Math.min(end,playhead+dt*(clipEnd===null?Number($('speed').value):2.8));if(playhead>=end)stop();}
  if(replay) paintAt(playhead);
  orbit?.update();renderer?.render(scene,camera);
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
try {
  cases=await json('/api/cases');
  for (const c of cases) $('case').add(new Option(c.label,c.id));
  const requested=new URLSearchParams(location.search).get('case');
  if (cases.some(c=>c.id===requested)) $('case').value=requested;
  await load();
} catch(err) {text('scope',`Cannot load cases: ${err.message}`);}
