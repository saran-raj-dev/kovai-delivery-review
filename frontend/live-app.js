import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {DeliveryScene} from './scene.js';

const $=id=>document.getElementById(id);
const put=(id,value)=>{$(id).textContent=value;};
const sleepMs=400, reduced=matchMedia('(prefers-reduced-motion: reduce)');
const policy=new URLSearchParams(location.search).get('case')||'guarded';
const labels={guarded:'Guarded dispatch',original:'Genorai starter dispatch',batched:'Batched guarded dispatch'};
put('policy',labels[policy]||'Custom dispatch');
if(policy==='guarded')fetch('/api/profile').then(r=>r.json()).then(p=>{if(p.label)put('policy',p.label);}).catch(()=>{});

const scene=new THREE.Scene(), camera=new THREE.PerspectiveCamera(47,1,.1,350);
scene.background=new THREE.Color(0x193344);scene.fog=new THREE.FogExp2(0x193344,.0051);
let renderer,orbit,world;
let mission,frame,previous,timer,busy=false,queuedStorm=false,paused=false,selected;
let orders=new Map(), delivered=new Map(), crash=new Map(), recent=[], headings=new Map(), history=new Map();
let lastFrame=0;
const initialBases=[{name:'Main hub',pos:[0,0]}];
try{
  renderer=new THREE.WebGLRenderer({antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,1.75));renderer.toneMapping=THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure=1.32;
  $('map').append(renderer.domElement);
  orbit=new OrbitControls(camera,renderer.domElement);
  orbit.enableDamping=true;orbit.maxPolarAngle=Math.PI*.49;orbit.minDistance=3;orbit.maxDistance=135;
  camera.position.set(25,23,30);orbit.update();
  world=new DeliveryScene(scene,{bases:initialBases,orders:[]});
  new ResizeObserver(()=>{
    const w=$('map').clientWidth,h=$('map').clientHeight;
    if(w&&h){renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();}
  }).observe($('map'));
}catch{
  put('map','3D is unavailable in this browser. The simulation and live metrics still work.');
  renderer=null;
}

const atHub=s=>s[0][0]===0&&s[0][1]===0;
const inFlight=s=>s[2]==='IN_TRANSIT';
const height=s=>inFlight(s)?3.45:atHub(s)?.63:.46;
const angle=(a,b)=>Math.atan2(a[0]-b[0],a[1]-b[1]);

function draw(now) {
  if(!renderer||!world)return;
  const mixed=reduced.matches?1:Math.min(1,(now-lastFrame)/sleepMs);
  const time=frame?Math.max(0,frame.tick-1+mixed):0;
  if(frame){
    for(const [id,next] of Object.entries(frame.drones)){
      const base=previous?.drones[id]||next;
      const [from,to]=[base[0],next[0]], pos=(i)=>THREE.MathUtils.lerp(from[i],to[i],mixed);
      const crashed=crash.has(id), crashAge=crashed?Math.max(0,time-crash.get(id)+1):0;
      const air=inFlight(base)||inFlight(next);
      const loaded=next[3]>0;
      const visible=crashed||air||!atHub(next)||loaded||next[2]==='CHARGING'||selected===id;
      const y=crashed?(reduced.matches?.25:.25+2.75*(1-Math.min(1,crashAge/1.15))**2):THREE.MathUtils.lerp(height(base),height(next),mixed);
      const trail=visible&&(air||selected===id)?[...(history.get(id)||[]).slice(-10),[pos(0),y,pos(1)]]:[];
      world.drone(id,{visible,x:pos(0),y,z:pos(1),air,loaded,crashed,crashAge,selected:selected===id,
        yaw:headings.get(id)||0,bank:0,time:reduced.matches?0:time,history:trail});
    }
    for(const [id,o] of orders){
      const complete=delivered.has(id);
      world.order(id,{visible:complete||o.request<frame.tick,medical:o.medical,delivered:complete,
        elapsed:complete?(reduced.matches?2:Math.max(0,time-delivered.get(id)+1)):0});
    }
  }
  orbit.update();renderer.render(scene,camera);
}
function loop(now){draw(now);requestAnimationFrame(loop);}
requestAnimationFrame(loop);

let pointer;
renderer?.domElement.addEventListener('pointerdown',e=>{pointer=[e.clientX,e.clientY];});
renderer?.domElement.addEventListener('pointerup',e=>{
  if(!pointer||e.button!==0||!frame||Math.hypot(e.clientX-pointer[0],e.clientY-pointer[1])>5)return;
  const r=renderer.domElement.getBoundingClientRect(), ray=new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2((e.clientX-r.left)/r.width*2-1,1-(e.clientY-r.top)/r.height*2),camera);
  const hit=ray.intersectObjects(Array.from(world.drones.values(),d=>d.body)).find(p=>p.object.visible);
  selected=hit?.object.userData.id; updateInspector();
});

function updateInspector(){
  const d=frame?.drones[selected];
  put('inspector',d?`${selected} · ${d[2].replaceAll('_',' ')} · ${d[1]}% battery · ${d[3]} kg payload${d[4]?' · '+d[4]:''}`:
    'Click a drone to inspect its route status, battery and payload.');
}
function describe(e){
  if(e.type==='storm')return 'Storm began. The dispatcher now sees storm conditions.';
  if(e.type==='clear')return 'Skies cleared. Clear-weather dispatch resumed.';
  if(e.type==='delivered')return `${e.drone} delivered order #${e.order}`;
  if(e.type==='returned')return `${e.drone} returned to the hub`;
  if(e.type==='launched')return `${e.drone} left the hub`;
  return `${e.drone} crashed`;
}

function accept(data){
  if(!frame||data.tick!==frame.tick){
    previous=frame||data;
    for(const [id,to] of Object.entries(data.drones)){
      const from=previous.drones[id]||to;
      if(from[0][0]!==to[0][0]||from[0][1]!==to[0][1]){
        headings.set(id,angle(from[0],to[0]));
        const trail=history.get(id)||[];
        if(atHub(from))trail.length=0;
        trail.push([from[0][0],height(from),from[0][1]]);
        history.set(id,trail.slice(-12));
      }
    }
    lastFrame=performance.now();
  }
  frame=data;
  for(const e of data.events){
    if(e.type==='delivered')delivered.set(e.order,e.tick);
    if(e.type==='crashed')crash.set(e.drone,e.tick);
    recent.unshift(e);
  }
  recent=recent.slice(0,35);
  const list=$('events');
  list.replaceChildren(...recent.slice(0,18).map(e=>{
    const node=document.createElement('li');node.className=e.type;
    node.textContent=`Tick ${e.tick} · ${describe(e)}`;return node;
  }));
  if(!recent.length){const node=document.createElement('li');node.textContent='No dispatch events yet.';list.append(node);}
  put('delivered',`${data.delivered}/${data.total}`);
  put('away',data.away);put('crashes',data.crashes);put('pending',data.pending);
  put('medical',data.storm_started?`${data.medical_in_storm}/${data.medical_cohort}`:'—');
  put('target',data.storm_started?(data.medical_cohort?`30% target: ${data.medical_target}`:'None pending at onset'):'');
  put('tick',`Tick ${data.tick}`);
  const stormy=data.weather==='STORMY';
  $('stage').classList.toggle('storm',stormy);
  scene.background.setHex(stormy?0x343b50:0x193344);scene.fog.color.copy(scene.background);world?.weather(data.weather);
  put('weather',stormy?'ϟ STORM ACTIVE':'◉ CLEAR');
  if(data.finished)put('status','Run finished. Press Restart for a new one.');
  else if(stormy)put('status',`Storm active · ${data.storm_remaining} ticks left.${data.weather_hold?` ${data.weather_hold} orders waiting for better weather.`:' The dispatcher is checking the changed conditions.'}`);
  else if(data.storm_started)put('status','The storm has passed. The same mission continues in clear weather.');
  else put('status','Clear skies. Press Simulate storm whenever you want conditions to change.');
  updateInspector();
}

async function post(path,body={}){
  const response=await fetch('/api/live/'+path,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)});
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||`HTTP ${response.status}`);
  return data;
}
function controls(){
  $('start').disabled=busy;
  $('storm').disabled=!mission||paused||queuedStorm||frame?.storm_started||frame?.finished;
}
function schedule(){
  clearTimeout(timer);
  controls();
  if(mission&&!paused&&!frame?.finished)timer=setTimeout(advance,queuedStorm?0:sleepMs);
}
async function advance(){
  if(busy||paused||!mission)return;
  const action=queuedStorm?'storm':'step';
  busy=true;
  try{
    accept(await post(encodeURIComponent(mission)+'/'+action));
    if(action==='storm')queuedStorm=false;
  }catch(e){paused=true;queuedStorm=false;put('status',e.message);}
  finally{busy=false;schedule();}
}
$('storm').onclick=()=>{
  if(!mission||paused||frame?.storm_started)return;
  queuedStorm=true;controls();
  if(!busy)schedule();
};
$('start').onclick=async()=>{
  clearTimeout(timer);
  if(busy)return;
  busy=true;paused=false;queuedStorm=false;controls();$('storm').disabled=true;
  put('status','Preparing the fleet…');
  try{
    const data=await post('start',{case:policy,previous:mission});
    mission=data.id;frame=null;previous=null;selected=null;
    orders=new Map(data.orders.map(o=>[o.id,o]));
    delivered.clear();crash.clear();headings.clear();history.clear();recent=[];
    if(renderer){
      world?.dispose();world=new DeliveryScene(scene,data);
      for(const id of Object.keys(data.drones))world.addDrone(id);
    }
    put('start','Restart');accept(data);
  }catch(e){paused=true;put('status',e.message);}
  finally{busy=false;schedule();}
};
window.addEventListener('pagehide',()=>{if(mission)fetch('/api/live/'+encodeURIComponent(mission)+'/close',{
  method:'POST',headers:{'Content-Type':'application/json'},body:'{}',keepalive:true}).catch(()=>{});});
controls();
