import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';

const $ = id => document.getElementById(id);
const color = {cyan:0x67e8f9,purple:0xd19aff,green:0x66efae,red:0xff667e,gold:0xffcc74,dim:0x405872};
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x081522);
scene.fog = new THREE.FogExp2(0x081522,.008);
const camera = new THREE.PerspectiveCamera(48,1,.1,350);
let renderer, orbit;
try {
  renderer = new THREE.WebGLRenderer({antialias:true});
  renderer.setPixelRatio(Math.min(2,devicePixelRatio));
  $('map').append(renderer.domElement);
  orbit = new OrbitControls(camera, renderer.domElement);
  orbit.enableDamping = true;
  orbit.maxPolarAngle = Math.PI * .49;
  orbit.minDistance = 4;
  orbit.maxDistance = 150;
} catch {
  $('map').textContent = 'WebGL is unavailable. You can still use the timeline, statistics and event log.';
}
const world = new THREE.Group();
scene.add(world);
const material = c => new THREE.MeshBasicMaterial({color:c});
const makeDrone = () => {
  const pieces = [
    new THREE.BoxGeometry(.48,.26,.65),
    new THREE.BoxGeometry(1.3,.095,.13).rotateY(Math.PI/4),
    new THREE.BoxGeometry(1.3,.095,.13).rotateY(-Math.PI/4),
    ...[[-.46,-.46],[-.46,.46],[.46,-.46],[.46,.46]].map(([x,z]) =>
      new THREE.CylinderGeometry(.21,.21,.065,12).translate(x,.10,z))
  ];
  const shape=mergeGeometries(pieces);
  for (const piece of pieces) piece.dispose();
  return shape;
};
const droneShape=makeDrone();
const crashShape = mergeGeometries([
  new THREE.BoxGeometry(.95,.15,.18).rotateY(Math.PI/4),
  new THREE.BoxGeometry(.95,.15,.18).rotateY(-Math.PI/4)
]);
const lowMotion=matchMedia('(prefers-reduced-motion: reduce)');
const marker = new THREE.CylinderGeometry(.38,.38,.18,16);
const pad = new THREE.CylinderGeometry(1.2,1.35,.42,6);
const activeColor = new THREE.Color();
const resetCamera = (top=false) => {
  camera.position.set(top?0:36,top?74:38,top?.01:44);
  if (orbit) {orbit.target.set(0,0,0); orbit.update();}
};
resetCamera();
$('overhead').onclick = () => resetCamera(true);
$('reset').onclick = () => resetCamera();

let replay, frameIndex=[], orderById=new Map(), cases=[], meshes={}, clicked=null, registry=[], epoch=0;
let rangeStart=-1, rangeEnd=0, playhead=-1, renderedTick=-Infinity, playing=false, lastTime=0;
let mapBounds=60;
const metrics = ['delivered','medical','crashes','away','weather'];
const text = (id,value) => {$(id).textContent = value;};
const isAir = s => s && s[2] === 'IN_TRANSIT';
const gap = (a,b) => Math.abs(a[0]-b[0]) + Math.abs(a[1]-b[1]);
const place = (obj,xy,height=0) => obj.position.set(xy[0],height,xy[1]);
const describe = evt => evt.type === 'delivered' ? `Delivered #${evt.order} · ${evt.drone}` :
  evt.type === 'crashed' ? `Crash · ${evt.drone}` : `Returned · ${evt.drone}`;

function mesh(shape,c,kind,id) {
  const obj = new THREE.Mesh(shape, material(c));
  world.add(obj);
  if (kind) {obj.userData={kind,id}; registry.push(obj);}
  return obj;
}
function clearWorld() {
  for (const obj of world.children) {
    for (const mat of [obj.material].flat()) mat?.dispose();
    if (obj.userData.dynamic) obj.geometry.dispose();
  }
  world.clear(); registry=[]; meshes={drones:new Map(), orders:new Map(), bases:[]};
}
function buildScene() {
  clearWorld();
  const extents = [...replay.orders.map(o=>o.pos),...replay.bases.map(b=>b.pos)];
  mapBounds = Math.max(36,...extents.flat().map(x=>2*Math.abs(x)+8));
  const grid = new THREE.GridHelper(mapBounds,Math.round(mapBounds/2),0x2b5870,0x1c374e);
  grid.userData.dynamic=true;
  world.add(grid);
  replay.bases.forEach((base,i)=>{
    const obj=mesh(pad,base.closed?color.red:color.gold,'base',i);
    place(obj,base.pos,.14);
    meshes.bases.push(obj);
  });
  for (const order of replay.orders) {
    const obj=mesh(marker, order.medical?color.purple:color.dim,'order',order.id);
    place(obj,order.pos,.1);
    meshes.orders.set(order.id,obj);
  }
  for (const [id,s] of Object.entries(frameIndex.at(-1).drones)) {
    const obj=mesh(droneShape,color.cyan,'drone',id);
    place(obj,s[0]);
    meshes.drones.set(id,obj);
  }
}
function buildFrames() {
  const homes=new Map(replay.bases.flatMap(b=>(b.drones||[]).map(n=>[n,b.pos])));
  const drones=Object.create(null), delivered=new Map(), eventLog=[];
  const cohort=new Set(replay.cohort), [on,off]=replay.window;
  let medical=0, crashes=0, initialIndex=0;
  frameIndex=replay.frames.map(f=>{
    for (const [id,d] of Object.entries(f.drones)) {
      drones[id]=d;
      if (!homes.has(id)) homes.set(id,replay.bases.length===1?replay.bases[0].pos:d[0]);
    }
    for (const evt of f.events) {
      const e={...evt,tick:f.tick};
      eventLog.push(e);
      if (e.type==='crashed') crashes++;
      if (e.type==='delivered') {
        delivered.set(e.order,e);
        if (f.tick>=on && f.tick<=off && cohort.has(e.order)) medical++;
      }
    }
    let away=0;
    for (const [id,d] of Object.entries(drones))
      if (d[2]!=='CRASHED' && gap(d[0],homes.get(id))>1e-6) away++;
    return {...f,drones:{...drones},delivered:new Map(delivered),eventLog, count:eventLog.length,medical,crashes,away,index:initialIndex++};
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
  clicked=null;
  rangeStart=replay.frames[0].tick; rangeEnd=replay.frames.at(-1).tick;
  const slider=$('timeline'); slider.min=rangeStart; slider.max=rangeEnd;
  text('source',custom?'IMPORTED REPLAY':'SIMULATOR TELEMETRY');
  text('scope',custom?'Imported version 1 replay.':cases.find(c=>c.id===replay.case)?.scope || replay.case);
  text('notes',replay.trajectory || '');
  text('away-label',replay.bases.length>1?'Away from bases':'Away from hub');
  const s=replay.summary;
  const need=s.target;
  text('summary',`${s.delivered}/${s.total} delivered · ${s.crashes} crashed · ${s.away} away. Storm medical: ${s.storm_delivered}/${replay.cohort.length}${need ? ` · ${s.storm_delivered>=need?'target reached':'target missed'}` : ''}.`);
  $('play').disabled=false; $('storm').disabled=false; slider.disabled=false;
  stop(); playhead=rangeStart; renderedTick=-Infinity;
  paintAt(playhead);
}

function pick(evt) {
  if (!renderer) return;
  const rect=renderer.domElement.getBoundingClientRect();
  const ray=new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2((evt.clientX-rect.left)/rect.width*2-1,1-(evt.clientY-rect.top)/rect.height*2),camera);
  const hit=ray.intersectObjects(registry).find(h=>h.object.visible);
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
    return text('inspect',d?`${id} · ${d[2].replaceAll('_',' ')} · ${d[1]}% battery · ${d[3]} kg · (${d[0].map(n=>n.toFixed(1)).join(', ')})${d[4]?' · '+d[4]:''}`:id);
  }
  if (kind==='order') {
    const o=orderById.get(id), completed=f.delivered.get(id);
    return text('inspect',`#${id} · ${o.label} · ${o.mass} kg · ${completed?'Delivered at tick '+completed.tick:f.tick<o.request?'Not yet requested':'Not delivered'}`);
  }
  const b=replay.bases[id];
  text('inspect',`${b.name}${b.closed?' · CLOSED':''} · (${b.pos.join(', ')})${b.inventory===undefined?'':` · ${b.inventory} orders staged`}`);
}
function paintAt(at) {
  const i=Math.floor(at)-rangeStart, f=frameIndex[i], next=frameIndex[i+1]||f;
  if (!f) return;
  const mix=at-Math.floor(at);
  for (const [id,m] of meshes.drones) {
    const a=f.drones[id], b=next.drones[id]||a;
    m.visible=!!a && (a[2]==='CRASHED' || isAir(a) || a[3]>0 || a[2]==='CHARGING' ||
      (isAir(b) && mix>0) || clicked?.id===id ||
      (replay.bases.length===1 && gap(a[0],replay.bases[0].pos)>1e-6));
    if (!m.visible) continue;
    const crashed=a[2]==='CRASHED';
    const fraction=crashed?0:mix;
    place(m,[THREE.MathUtils.lerp(a[0][0],b[0][0],fraction),THREE.MathUtils.lerp(a[0][1],b[0][1],fraction)],
      crashed?.32:THREE.MathUtils.lerp(isAir(a)?2.5:.55,isAir(b)?2.5:.55,fraction));
    m.geometry=crashed?crashShape:droneShape;
    const pulse=crashed&&!lowMotion.matches ? 1.15+.2*Math.sin(at*3) : 1;
    m.scale.setScalar(pulse);
    m.rotation.y=crashed?.75:at*.2;
    m.material.color.setHex(crashed?color.red:a[2]==='CHARGING'?color.gold:color.cyan);
  }
  if (f.tick===renderedTick) return;
  renderedTick=f.tick;
  const [on,off]=replay.window;
  const forced=f.tick>=on&&f.tick<=off;
  activeColor.setHex(forced?0x251921:0x081522);
  scene.background.copy(activeColor); scene.fog.color.copy(activeColor);
  for (const [id,m] of meshes.orders) {
    const o=orderById.get(id), done=f.delivered.has(id);
    m.visible=replay.bases.length>1 || f.tick>=o.request;
    m.material.color.setHex(done?color.green:o.medical?color.purple:color.dim);
    m.scale.setScalar(done?1.35:1);
  }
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
    b.onclick=()=>{seek(e.tick); clicked=e.type==='delivered'?{kind:'order',id:e.order}:{kind:'drone',id:e.drone}; inspect(frameIndex[e.tick-rangeStart]);};
    li.append(b);events.append(li);
  }
  if (!f.count) {const li=document.createElement('li');li.textContent='No delivery, return or crash yet.'; events.append(li);}
  inspect(f);
}
function stop() {playing=false; text('play','▶ Play'); $('play').setAttribute('aria-label','Play replay');}
function seek(t) {stop(); playhead=t; paintAt(playhead);}
$('play').onclick=()=>{
  if (!replay) return;
  if (playing) return stop();
  if (playhead>=rangeEnd) seek(rangeStart);
  playing=true;text('play','Ⅱ Pause');$('play').setAttribute('aria-label','Pause replay');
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
  if(playing){playhead=Math.min(rangeEnd,playhead+dt*Number($('speed').value));if(playhead>=rangeEnd)stop();}
  if(replay) paintAt(playhead);
  orbit?.update();renderer?.render(scene,camera);
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
try {
  cases=await json('/api/cases');
  for (const c of cases) $('case').add(new Option(c.label,c.id));
  await load();
} catch(err) {text('scope',`Cannot load cases: ${err.message}`);}
