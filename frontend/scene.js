/* The scene translates telemetry into pictures. It never makes dispatch decisions. */
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

const UNIT_BOX=new THREE.BoxGeometry(1,1,1);
const DISC=new THREE.CylinderGeometry(1,1,1,24);
const SPHERE=new THREE.SphereGeometry(1,12,8);
const RING=new THREE.RingGeometry(.79,1,32).rotateX(-Math.PI/2);
const Q=new THREE.Quaternion();
const board=new THREE.Object3D();
const matte=(color,options={})=>new THREE.MeshStandardMaterial({color,roughness:.84,...options});
const bright=(color,options={})=>new THREE.MeshBasicMaterial({color,...options});
const materials={
  ground:matte(0x284039), apron:matte(0x203640), deck:matte(0x2c4954),
  ice:bright(0x65eeff), lamp:bright(0xfabc62), green:bright(0x67efa7),
  med:bright(0xeda6ff), red:bright(0xff6557), regular:bright(0x86accf),
  parcel:matte(0xe3ae61), dark:matte(0x112b39), shadow:bright(0x02080b,{transparent:true,opacity:.27,depthWrite:false}),
};
const move=(o,x,y,z)=>o.position.set(x,y,z);

function box(parent,x,y,z,sx,sy,sz,mat) {
  const m=new THREE.Mesh(UNIT_BOX,mat);
  move(m,x,y,z);m.scale.set(sx,sy,sz);parent.add(m);return m;
}
function disc(parent,x,y,z,rx,h,rz,mat) {
  const m=new THREE.Mesh(DISC,mat);
  move(m,x,y,z);m.scale.set(rx,h,rz);parent.add(m);return m;
}
function hoop(parent,x,y,z,r,mat) {
  const m=new THREE.Mesh(RING,mat);
  move(m,x,y,z);m.scale.setScalar(r);parent.add(m);return m;
}
function label(parent, title, tint, x,y,z, w=5) {
  const canvas=document.createElement('canvas');canvas.width=384;canvas.height=96;
  const ctx=canvas.getContext('2d');
  ctx.fillStyle='#0b2231';ctx.fillRect(4,4,376,88);
  ctx.lineWidth=5;ctx.strokeStyle=tint;ctx.strokeRect(4,4,376,88);
  ctx.font='700 32px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#f3fcff';
  ctx.fillText(title,192,48,340);
  const texture=new THREE.CanvasTexture(canvas);
  texture.colorSpace=THREE.SRGBColorSpace;
  const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map:texture,depthTest:false}));
  sprite.userData.owned=true;
  sprite.scale.set(w,w/4,1);move(sprite,x,y,z);parent.add(sprite);
}
function geometry(parts) {
  const result=mergeGeometries(parts.map(([g,c])=>{
    const colors=new Float32Array(g.attributes.position.count*3), rgb=new THREE.Color(c);
    for(let i=0;i<colors.length;i+=3)rgb.toArray(colors,i);
    g.setAttribute('color',new THREE.BufferAttribute(colors,3));
    return g;
  }));
  for(const [g] of parts) g.dispose();
  return result;
}
const rotorSites=[[-.59,-.52],[.59,-.52],[-.59,.52],[.59,.52]];
const aircraftParts=[
  [new THREE.BoxGeometry(.55,.24,.78),0xddf4fc],
  [new THREE.BoxGeometry(.35,.14,.4).translate(0,.16,-.02),0x133c61],
  [new THREE.BoxGeometry(1.56,.10,.13).rotateY(.72),0x9ec8d5],
  [new THREE.BoxGeometry(1.56,.10,.13).rotateY(-.72),0x9ec8d5],
  [new THREE.BoxGeometry(.37,.09,.20).translate(0,.01,-.43),0x00bbd6],
  ...rotorSites.map(([x,z])=>[new THREE.CylinderGeometry(.125,.125,.15,12).translate(x,.035,z),0x163344]),
];
const airframe=geometry(aircraftParts);
const airMat=matte(0xffffff,{vertexColors:true,metalness:.12});
const bladeMat=matte(0xb1c7cf);
const hoverRing=bright(0x4bfff0,{transparent:true,opacity:.7,depthWrite:false});

function packInstances(parent,geom,mat,rows) {
  const mesh=new THREE.InstancedMesh(geom,mat,rows.length);
  const c=new THREE.Color();
  rows.forEach(([x,y,z,sx,sy,sz,hex],i)=>{
    board.position.set(x,y,z);board.quaternion.copy(Q);board.scale.set(sx,sy,sz);board.updateMatrix();
    mesh.setMatrixAt(i,board.matrix);
    if(hex!==undefined) mesh.setColorAt(i,c.setHex(hex));
  });
  parent.add(mesh);return mesh;
}
const palette=[0x617987,0xa5947d,0x748a8d,0x81909a,0x937c73,0x586d77];
function town(parent,replay) {
  const landmarks=[...replay.bases,...replay.orders];
  const extent=Math.min(220,Math.max(60,...landmarks.map(l=>Math.max(...l.pos.map(Math.abs))*2+22)));
  box(parent,0,-.93,0,extent+8,1.5,extent+8,materials.ground);
  const blocks=[],roofs=[],windows=[],roads=[],lines=[],trees=[];
  const side=Math.ceil(extent/16);
  for(let k=-side;k<=side;k++){
    const r=k*8;
    roads.push([r,-.09,0,1.35,.12,extent+4,0x283742],[0,-.09,r,extent+4,.12,1.35,0x283742]);
    for(let t=-side;t<side;t++){
      lines.push([r,-.015,t*8+4,.07,.018,1.32,0x91a8a2],[t*8+4,-.012,r,1.32,.018,.07,0x91a8a2]);
    }
  }
  for(let ix=-side;ix<side;ix++)for(let iz=-side;iz<side;iz++){
    const noise=Math.abs(Math.sin(ix*72.17+iz*39.68)*7714.75)%1;
    const x=ix*8+4, z=iz*8+4;
    if(landmarks.some(l=>Math.hypot(x-l.pos[0],z-l.pos[1])<(l.name?4.0:1.55))) continue;
    const w=2+noise*1.6,h=.9+noise*2.8,d=2.3+noise;
    blocks.push([x,h/2-.04,z,w,h,d,palette[Math.floor(noise*palette.length)]]);
    roofs.push([x,h+.04,z,w+.18,.19,d+.16,0x3a5965]);
    windows.push([x,h*.57,z+d/2+.012,w*.52,h*.36,.04,noise>.48?0xffd595:0x69a1bf]);
    if(noise>.32)trees.push([x+2.2,.6,z-2.1,.68,.82,.65,noise>.67?0x426751:0x507759]);
  }
  const baseMat=matte(0xffffff);
  const windowMat=bright(0xffffff);
  const urban=packInstances(parent,UNIT_BOX,baseMat,blocks.concat(roofs,roads,lines));
  const panes=packInstances(parent,UNIT_BOX,windowMat,windows);
  const shrubs=packInstances(parent,SPHERE,baseMat,trees);
  urban.userData.owned=panes.userData.owned=shrubs.userData.owned=true;
  return extent;
}

function baseModel(parent,base,index) {
  const station=new THREE.Group();parent.add(station);move(station,base.pos[0],0,base.pos[1]);
  const accent=base.closed?materials.red:materials.ice;
  const apron=box(station,0,.10,0,4.45,.2,4.45,materials.apron);
  disc(station,0,.23,0,1.56,.17,1.56,materials.deck);
  hoop(station,0,.324,0,1.32,accent);
  box(station,-.31,.332,0,.14,.022,.73,accent); box(station,.31,.332,0,.14,.022,.73,accent);
  box(station,0,.332,0,.62,.022,.13,accent);
  for(const x of [-1.96,1.96])for(const z of [-1.96,1.96]){
    box(station,x,.19,z,.19,.26,.19,materials.dark);
    box(station,x,.34,z,.17,.11,.17,base.closed?materials.red:materials.lamp);
  }
  box(station,-1.13,.55,-1.68,1.25,.7,.59,materials.deck);
  box(station,-1.13,.55,-1.37,.9,.29,.035,accent);
  label(station,base.name.toUpperCase()+(base.closed?' · CLOSED':''),base.closed?'#ff6557':'#6be4ef',0,1.84,-.5,4.8);
  apron.userData={kind:'base',id:index};return apron;
}

function orderModel(parent,order) {
  const group=new THREE.Group();parent.add(group);move(group,order.pos[0],.045,order.pos[1]);
  const floor=disc(group,0,.023,0,.61,.047,.61,materials.apron);
  const rim=hoop(group,0,.051,0,.58,order.medical?materials.med:materials.regular);
  const parcel=box(group,0,.12,0,.33,.24,.3,materials.parcel);
  const lid=box(group,0,.25,0,.34,.02,.31,materials.lamp);
  const stripe=box(group,0,.263,0,.06,.015,.31,materials.dark);
  floor.userData={kind:'order',id:order.id};
  return {group,pick:floor,rim,parcel:[parcel,lid,stripe]};
}

function droneModel(parent,id,kind) {
  const unit=new THREE.Group();parent.add(unit);
  const ground=kind==='ground';
  const body=new THREE.Mesh(ground?UNIT_BOX:airframe,ground?materials.deck:airMat);
  if(ground){
    body.scale.set(.65,.41,1.23);
    box(unit,0,.21,-.28,.56,.30,.5,materials.ice);
    for(const x of [-.35,.35])for(const z of [-.39,.39])disc(unit,x,-.05,z,.13,.15,.14,materials.dark);
  }unit.add(body);body.userData={kind:'drone',id};
  const cargo=box(unit,0,-.21,0,.38,.2,.37,materials.parcel);
  const rotors=(ground?[]:rotorSites).map(([x,z])=>{
    const r=new THREE.Group();unit.add(r);move(r,x,.13,z);
    box(r,0,0,0,.49,.022,.06,bladeMat);box(r,0,0,0,.06,.022,.49,bladeMat);
    return r;
  });
  const tail=disc(unit,0,0,.39,.074,.021,.074,materials.lamp);
  const shadow=disc(parent,0,.071,0,.7,.016,.54,materials.shadow);
  const selection=hoop(parent,0,.078,0,.77,hoverRing);
  const trace=new THREE.BufferGeometry();
  trace.setAttribute('position',new THREE.BufferAttribute(new Float32Array(19*3),3));
  const trail=new THREE.Line(trace,new THREE.LineBasicMaterial({color:0x5ee4ed,transparent:true,opacity:.68}));
  trail.frustumCulled=false;trail.userData.owned=true;parent.add(trail);
  const smokeM=bright(0x557283,{transparent:true,depthWrite:false,opacity:.68});
  const smoke=[0,1,2].map(()=>new THREE.Mesh(SPHERE,smokeM));
  const scorch=disc(parent,0,.065,0,.44,.026,.44,bright(0x271916));scorch.userData.owned=true;
  for(const m of smoke){m.userData.owned=true;parent.add(m);}
  return {unit,body,cargo,rotors,tail,shadow,selection,trail,smoke,scorch};
}

export class DeliveryScene {
  constructor(scene, replay) {
    this.group=new THREE.Group();scene.add(this.group);
    this.lights=new THREE.Group();scene.add(this.lights);
    this.ambient=new THREE.HemisphereLight(0xc4edff,0x42534a,2.16);
    this.sun=new THREE.DirectionalLight(0xffe0b4,2.2);
    move(this.sun,-22,34,-15);
    this.lights.add(this.ambient,this.sun);
    this.extent=town(this.group,replay);
    this.bases=replay.bases.map((b,i)=>baseModel(this.group,b,i));
    this.orders=new Map(replay.orders.map(o=>[o.id,orderModel(this.group,o)]));
    this.drones=new Map();
  }
  addDrone(id,kind) {
    const d=droneModel(this.group,id,kind);this.drones.set(id,d);return d.body;
  }
  dispose() {
    const disposed=new Set();
    this.group.traverse(o=>{
      if(!o.userData.owned)return;
      if(o.isLine)o.geometry.dispose();
      if(!o.material || disposed.has(o.material))return;
      o.material.map?.dispose();o.material.dispose();disposed.add(o.material);
    });
    this.group.removeFromParent();this.lights.removeFromParent();
  }
  weather(weather) {
    this.sun.intensity=weather==='STORMY'?.68:weather==='WINDY'?1.65:2.2;
    this.ambient.intensity=weather==='STORMY'?1.48:2.16;
  }
  order(id,{visible,medical,delivered,elapsed}) {
    const o=this.orders.get(id);
    o.group.visible=visible;
    o.rim.material=delivered?materials.green:medical?materials.med:materials.regular;
    o.pick.visible=visible;
    o.rim.scale.setScalar(.58*(delivered&&elapsed<2?1+.4*Math.sin(Math.PI*elapsed/2):1));
    for(const m of o.parcel){m.visible=delivered; m.position.y=(m===o.parcel[0]?.12:m===o.parcel[1]?.25:.263)+Math.max(0,1-elapsed)*.52;}
  }
  drone(id,{visible,x,y,z,yaw,bank,time,air,loaded,crashed,crashAge,selected,history}) {
    const d=this.drones.get(id);
    d.unit.visible=d.body.visible=d.shadow.visible=visible;
    d.selection.visible=visible&&selected;
    d.trail.visible=visible&&history.length>1;
    d.scorch.visible=visible&&crashed&&crashAge>=.8;
    for(const m of d.smoke)m.visible=visible&&crashed&&crashAge>=.45;
    if(!visible)return;
    move(d.unit,x,y,z);
    move(d.shadow,x,.071,z);move(d.selection,x,.078,z);move(d.scorch,x,.065,z);
    d.unit.rotation.set(crashed?Math.sin(Math.min(crashAge,1)*1.6)*.28:air?.08:0,yaw,crashed?Math.min(crashAge,1)*.67:bank);
    d.cargo.visible=loaded&&!crashed;
    d.tail.material=crashed?materials.red:air?materials.ice:materials.lamp;
    for(const [i,r] of d.rotors.entries())r.rotation.y=air&&!crashed?time*(i%2?11:-11):0;
    for(const [i,puff] of d.smoke.entries()){
      const phase=((Math.max(0,crashAge)*.48+i/3)%1);
      move(puff,x+phase*.73,.28+phase*1.75,z+i*.11);
      puff.scale.setScalar(.16+phase*.32);
    }
    if(d.trail.visible){
      const attr=d.trail.geometry.attributes.position;
      for(let i=0;i<history.length;i++)attr.setXYZ(i,...history[i]);
      d.trail.geometry.setDrawRange(0,history.length);
      attr.needsUpdate=true;
    }
  }
}
