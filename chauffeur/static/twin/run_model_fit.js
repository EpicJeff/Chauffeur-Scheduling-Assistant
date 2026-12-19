// Run models use the porch mount convention, in a right-handed roomward box.
import * as THREE from '../vendor/three-r187/three.module.js';
import { copyBackMount, copyDir, mountOf, mountTransform } from './model_anchors.js';
import { fixScale, fixTurnRadians } from './model_parts.js';
import { FT } from './twin_light_math.js';
import { cachedModelRecord } from './twin_library.js';
import { buildKitchenRuns } from './kitchen_run_geometry.js';
import { floorPiece, islandFrame, runFrame, kitchenRun } from './kitchen_runs.js';

// Deck/floor mounts must not tip run fixtures; drawing and warnings share this rule.
const orientation=frame=>{
  const fallbackMount=copyBackMount(frame),mount=mountOf(frame,fallbackMount);
  const upright=Math.abs(copyDir(frame,mount.dir).y)<0.5?frame:{...frame,anchors:[]};
  return mountTransform({at:[0,0,0],normal:[0,-1,0],fallbackMount},upright).quaternion;
};
export function runModelPlacement(copyBox,frame,{width,height,depth,frontMin=null,topMin=null}) {
  const quaternion=orientation(frame),box=copyBox.clone().applyMatrix4(new THREE.Matrix4().makeRotationFromQuaternion(quaternion));
  const size=box.getSize(new THREE.Vector3()).divideScalar(FT);
  // Loaded copies already have the Library fix. Only width/height can shrink
  // their real metres into the slot's feet; depth never changes their scale.
  const shrink=Math.min(1,width/size.x,height/size.y),scale=shrink/FT;
  // Depth can push the front proud, but cannot put the back behind its box.
  const front=Math.max(frontMin??depth,size.z*shrink);
  const bottom=topMin===null?0:Math.max(0,topMin-size.y*shrink);
  return {quaternion,scale,position:new THREE.Vector3(-box.getCenter(new THREE.Vector3()).x*scale,bottom-box.min.y*scale,front-box.max.z*scale)};
}

// Metadata only: the Python/JS validators intentionally do not know Library
// sizes. These client-side warnings use the same slot builders as drawing,
// without loading a model, creating meshes or requiring a rendered scene.
const fitMessages=new Map();
export function runModelFitMessages(building,run,kit) {
  if(!(run.elements||[]).some(e=>e.model||e.faucet_model||e.upper?.model||e.fixtures?.some(v=>v.model)))return [];
  const ids=[...new Set(run.elements.flatMap(e=>[e.model,e.faucet_model,e.upper?.model,...(e.fixtures||[]).map(v=>v.model)]).filter(Boolean))];
  // Slot builders also read neighbouring runs, walls, openings and room/level geometry.
  // Cached sizes may arrive after the first refresh, without a kit revision change.
  const key=JSON.stringify([run,building,ids.map(id=>{
    const r=cachedModelRecord(id,kit);return [id,r?.revision,r?.size,r?.fix,r?.anchors];
  })]);
  if(fitMessages.has(key))return fitMessages.get(key).slice();
  const f=floorPiece(run)?islandFrame(building,run):runFrame(building,run);
  const level=building.levels?.find(l=>l.id===f?.room?.level);if(!level)return [];
  const p=kitchenRun(run),messages=[];
  buildKitchenRuns({THREE,modelSlotsOnly:true,boxGeometry:(...v)=>new THREE.BoxGeometry(...v),bakeMatrix:(g,m)=>g.applyMatrix4(m),use(){},buildApplianceModel:slot=>{
    const record=cachedModelRecord(slot.element.model,kit),raw=record?.size;
    if(!Array.isArray(raw)||raw.length<3||!raw.slice(0,3).every(v=>Number.isFinite(v)&&v>0))return;
    const s=fixScale(record.fix,raw),turn=fixTurnRadians(record.fix);
    const copy=new THREE.Box3(new THREE.Vector3(-raw[0]/2,0,-raw[2]/2),new THREE.Vector3(raw[0]/2,raw[1],raw[2]/2))
      .applyMatrix4(new THREE.Matrix4().makeRotationY(turn).scale(new THREE.Vector3(s,s,s)));
    const size=copy.applyMatrix4(new THREE.Matrix4().makeRotationFromQuaternion(orientation(record))).getSize(new THREE.Vector3()).multiplyScalar(12/FT);
    const e=p.elements[parseInt(slot.index,10)],index=String(slot.index);
    const fixture=index.includes(':fixture:')?e.fixtures?.[Number(index.split(':fixture:')[1])]:null;
    const type=fixture?fixture.kind:/:faucet|:spout|:filler/.test(index)?'faucet':index.includes(':head')?'shower_head':index.includes(':upper')?e.upper.type:e.type;
    const label=type.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase()),fmt=v=>Math.round(v*10)/10;
    // Report the controlling axis, the one that actually sets the uniform fit.
    const axis=slot.width/size.x<=slot.height/size.y?'width':'height',actual=axis==='width'?size.x:size.y,limit=slot[axis]*12;
    if(actual>limit+1e-4)messages.push(`${label} model is ${fmt(actual)} in ${axis==='width'?'wide':'tall'}; shrunk to the ${fmt(limit)} in slot.`);
  }},{building,runs:[run],level,group:new THREE.Group(),tier:'low'});
  if(fitMessages.size>=32)fitMessages.delete(fitMessages.keys().next().value);
  fitMessages.set(key,messages);
  return messages.slice();
}
