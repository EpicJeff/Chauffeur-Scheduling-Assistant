// Run models use the porch mount convention, in a right-handed roomward box.
import * as THREE from '../vendor/three-r187/three.module.js';
import { anchorsOf, copyBackMount, copyDir, copyPoint, mountOf, mountTransform } from './model_anchors.js';
import { fixScale, fixTurnRadians } from './model_parts.js';
import { FT } from './twin_light_math.js';
import { cachedModelRecord } from './twin_library.js';
import { buildKitchenRuns } from './kitchen_run_geometry.js';
import { bathUpperBelowBacksplash, floorPiece, islandFrame, runFrame, kitchenRun, runModelIndex } from './kitchen_runs.js';

// Deck/floor mounts must not tip run fixtures; drawing and warnings share this rule.
const orientation=frame=>{
  const fallbackMount=copyBackMount(frame),mount=mountOf(frame,fallbackMount);
  const upright=Math.abs(copyDir(frame,mount.dir).y)<0.5?frame:{...frame,anchors:[]};
  return mountTransform({at:[0,0,0],normal:[0,-1,0],fallbackMount},upright).quaternion;
};
export function runModelPlacement(copyBox,frame,{width,height,depth,frontMin=null,topMin=null,restOn=null}) {
  const quaternion=orientation(frame),box=copyBox.clone().applyMatrix4(new THREE.Matrix4().makeRotationFromQuaternion(quaternion));
  const size=box.getSize(new THREE.Vector3()).divideScalar(FT);
  // Deck fixtures fit width only; all existing box fits retain width/height.
  // Loaded copies already have the Library fix and must never be enlarged.
  const shrink=Math.min(1,width/size.x,restOn?1:height/size.y),scale=shrink/FT;
  // Depth can push the front proud, but cannot put the back behind its box.
  const front=Math.max(frontMin??depth,size.z*shrink);
  let bottom=topMin===null?0:Math.max(0,topMin-size.y*shrink);
  if(restOn){
    const mount=anchorsOf(frame,'mount')[0];
    bottom=mount?restOn.plane-(copyPoint(frame,mount.at).applyQuaternion(quaternion).y-box.min.y)*scale
      :restOn.top!=null?restOn.top-size.y*shrink:restOn.plane;
  }
  return {quaternion,scale,bottom,position:new THREE.Vector3(-box.getCenter(new THREE.Vector3()).x*scale,bottom-box.min.y*scale,front-box.max.z*scale)};
}

// The cabinet and warnings can fit cached metadata before the mesh loads.
export function runModelRecordPlacement(record,slot) {
  const raw=record?.size;
  if(!Array.isArray(raw)||raw.length<3||!raw.slice(0,3).every(v=>Number.isFinite(v)&&v>0))return null;
  const s=fixScale(record.fix,raw),turn=fixTurnRadians(record.fix);
  const copy=new THREE.Box3(new THREE.Vector3(-raw[0]/2,0,-raw[2]/2),new THREE.Vector3(raw[0]/2,raw[1],raw[2]/2))
    .applyMatrix4(new THREE.Matrix4().makeRotationY(turn).scale(new THREE.Vector3(s,s,s)));
  const fit=runModelPlacement(copy,record,slot);
  const size=copy.clone().applyMatrix4(new THREE.Matrix4().makeRotationFromQuaternion(fit.quaternion)).getSize(new THREE.Vector3()).multiplyScalar(12/FT);
  return {...fit,size,fittedSize:size.clone().multiplyScalar(fit.scale*FT/12)};
}

// This lists candidate slots. Clipping, crowded runs and model fitting can
// leave some undrawn, so no size, geometry or Library record is needed here.
export function visitRunModelSlots(building, visit) {
  for (const run of building.runs || []) {
    if (['ghost','proposal'].includes(run.state) ||
        !run.elements?.some(e => e.model || e.faucet_model || e.upper?.model || e.fixtures?.some(f => f.model))) continue;
    const frame = floorPiece(run) ? islandFrame(building,run) : runFrame(building,run);
    if (!frame?.room) continue;
    const p = kitchenRun(run);
    const add = (index, asset, partFinish = false) => { if (asset) visit({run,index,asset,partFinish}); };
    if (p.kind === 'bath_floor') {
      add(runModelIndex(0,'tub'),p.elements[0].model);
      add(runModelIndex(0,'filler'),p.elements[0].faucet_model);
    } else if (p.kind === 'bath') {
      for (const [i,e] of p.elements.entries()) {
        if (['vanity','vessel_vanity'].includes(e.type)) {
          for (let j = 0; j < e.sinks; j++) {
            add(runModelIndex(i,'basin',j),e.model);
            add(runModelIndex(i,'faucet',j),e.faucet_model);
          }
        } else if (e.type === 'tub') {
          add(runModelIndex(i,'tub'),e.model);
          add(runModelIndex(i,'spout'),e.faucet_model);
        } else if (e.type === 'toilet') add(runModelIndex(i,'toilet'),e.model);
        else if (e.type === 'shower') {
          add(runModelIndex(i,'head'),e.model);
          e.fixtures?.forEach((fixture,j) => add(runModelIndex(i,'fixture',j),fixture.model));
        }
        if (['mirror','medicine'].includes(e.upper.type))
          add(runModelIndex(i,'upper'),e.upper.model,!bathUpperBelowBacksplash(p,e));
      }
    } else if (p.form !== 'table') {
      for (const [i,e] of p.elements.entries()) {
        if (p.kind !== 'built_in' || e.type === 'laundry') add(i,e.model);
        if (e.type === 'sink') add(runModelIndex(i,'faucet'),e.faucet_model);
        if (p.kind === 'kitchen' && ['microwave','hood','chimney_hood'].includes(e.upper.type))
          add(runModelIndex(i,'upper'),e.upper.model);
      }
    }
  }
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
    const fit=runModelRecordPlacement(cachedModelRecord(slot.element.model,kit),slot);if(!fit)return null;
    if(slot.measureOnly)return fit;
    const {size}=fit;
    const e=p.elements[parseInt(slot.index,10)],index=String(slot.index);
    const fixture=index.includes(':fixture:')?e.fixtures?.[Number(index.split(':fixture:')[1])]:null;
    const type=fixture?fixture.kind:/:faucet|:spout|:filler/.test(index)?'faucet':index.includes(':head')?'shower_head':index.includes(':upper')?e.upper.type:e.type;
    const label=type.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase()),fmt=v=>Math.round(v*10)/10;
    if(slot.lowerCabinetTop!=null&&slot.lowerCabinetTop<24/12-1e-6)
      messages.push(`Oven tower lower cabinet drops to ${Math.round(slot.lowerCabinetTop*24)/2} in for the oven model.`);
    // Report the controlling axis, the one that actually sets the uniform fit.
    const axis=slot.restOn||slot.width/size.x<=slot.height/size.y?'width':'height';
    const actual=size[axis==='width'?'x':'y'],limit=slot[axis]*12;
    if(actual>limit+1e-4)messages.push(`${label} model is ${fmt(actual)} in ${axis==='width'?'wide':'tall'}; shrunk to the ${fmt(limit)} in slot.`);
    const depth=size.z*fit.scale*FT,overhang=slot.restOn?Math.max(slot.depth*12,depth)-slot.restOn.front*12:0;
    if(slot.restOn&&overhang>.05)messages.push(`${label} model is ${depth.toFixed(1)} in deep; its front sits ${overhang.toFixed(1)} in past the counter.`);
    if(slot.restOn?.cabinetMin!=null&&fit.bottom<slot.restOn.cabinetMin-1e-6)messages.push('This rangetop model is deeper than the cabinet below it.');
    return fit;
  }},{building,runs:[run],level,group:new THREE.Group(),tier:'low',detail:'low'});
  if(fitMessages.size>=32)fitMessages.delete(fitMessages.keys().next().value);
  fitMessages.set(key,messages);
  return messages.slice();
}
