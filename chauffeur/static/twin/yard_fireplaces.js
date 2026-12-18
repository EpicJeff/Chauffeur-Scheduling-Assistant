// Freestanding yard fireplaces. Canonical record mirrors twin_yard_fireplaces.py.
import { PORCH_FIREPLACE as P, porchFireplace } from './porch_fireplaces.js';
import { recordError as roomRecordError } from './room_fireplaces.js';
import { groundAt, inPolygon, buildingFootprint } from './twin_ground.js';
import { createYardFireplaceContext } from './twin_generator.js';
import { buildFireplaceBody } from './fireplace_body.js';
import { fireplaceModelPlacement } from './effects/fireplace_fixtures.js';
import { loadModel, modelMaterialKit, applyPartMaterials, disposeObject } from './twin_library.js';
import { normaliseModel } from './objects.js';
import * as THREE from 'three';

export const FIELDS=['at','rotation','width_ft','depth_ft','height_ft','chimney','band_in','firebox','mantel','hearth','model','fire','materials'];
const object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const SETTINGS='Choose valid outdoor fireplace settings.';
export function recordError(value){
  if(!object(value)||Object.keys(value).some(k=>![...FIELDS,'id'].includes(k)))return SETTINGS;
  if(!Array.isArray(value.at)||value.at.length!==2||!value.at.every(Number.isFinite))return 'Choose a finite outdoor fireplace position.';
  if('id' in value&&(typeof value.id!=='string'||!/^yard_fire:[0-9]+$/.test(value.id)||/[\r\n]/.test(value.id)))return 'Choose an outdoor fireplace id like yard_fire:0.';
  const r=structuredClone(value);
  for(const [key,lo,hi,def,label] of [['width_ft',3,12,6,'width'],['depth_ft',2,6,3,'depth'],['height_ft',4,12,7,'height']])if(key in r){
    if(!Number.isFinite(r[key])||r[key]<lo||r[key]>hi)return `Choose an outdoor fireplace ${label} from ${lo} to ${hi} ft.`;
    if(r[key]===def)delete r[key];
  }
  if('rotation' in r){if(!Number.isFinite(r.rotation)||r.rotation<0||r.rotation>360)return 'Choose an outdoor fireplace rotation from 0 to 360 degrees.';r.rotation%=360;if(!r.rotation)delete r.rotation;}
  if('chimney' in r){
    if(!object(r.chimney)||Object.keys(r.chimney).some(k=>k!=='height_ft'))return SETTINGS;
    const h='height_ft' in r.chimney?r.chimney.height_ft:5;
    if(!Number.isFinite(h)||h<0||h>12)return 'Choose a chimney height from 0 to 12 ft.';
    if(h===5)delete r.chimney;
  }
  const shared=Object.fromEntries(Object.entries(r).filter(([k])=>!['id','at','rotation','height_ft','chimney','depth_ft'].includes(k)));
  Object.assign(shared,{host:{wall:'yard',side:'left'},at:0});
  const error=roomRecordError(shared);if(error)return error;
  delete shared.host;delete shared.at;
  const out=Object.fromEntries(Object.entries(r).filter(([k])=>['id','at','rotation','height_ft','chimney','depth_ft'].includes(k)));
  for(const k of Object.keys(value))delete value[k];Object.assign(value,out,shared);return null;
}
export function nextId(site){const ids=new Set((site.fireplaces||[]).map(f=>f.id));let n=0;while(ids.has(`yard_fire:${n}`))n++;return `yard_fire:${n}`;}
export function yardFireplace(fp){
  const clamp=(value,lo,hi,fallback)=>Number.isFinite(value)?Math.max(lo,Math.min(hi,value)):fallback;
  const height=clamp(fp?.height_ft,4,12,7);
  return {...porchFireplace(fp),placement:'freestanding',depth_ft:clamp(fp?.depth_ft,2,6,3),height_ft:height,surround_ft:height,chimney:{height_ft:clamp(fp?.chimney?.height_ft,0,12,5)}};
}
export function yardFireplaceOutline(fp,hearth=true){
  const p=yardFireplace(fp),h=hearth&&p.hearth;
  const openingHalf=Math.min(p.firebox.width_in/24,p.width_ft/2-P.fireboxMarginFt);
  const half=Math.max(openingHalf+P.hearthOverhangFt,h&&p.mantel?.style==='full'?openingHalf+(p.band_in/12||P.fireboxMarginFt)+.5:0);
  const a=(fp.rotation||0)*Math.PI/180,c=Math.cos(a),s=Math.sin(a),front=p.depth_ft/2+(h?h.depth_in/12:0);
  const w=p.width_ft/2,d=p.depth_ft/2,points=h?[[-w,-d],[w,-d],[w,d],[half,d],[half,front],[-half,front],[-half,d],[-w,d]]:[[-w,-d],[w,-d],[w,d],[-w,d]];
  return points.filter((p,i)=>Math.hypot(...p.map((v,j)=>v-points[(i+points.length-1)%points.length][j]))>1e-9).map(([x,y])=>[fp.at[0]+x*c-y*s,fp.at[1]+x*s+y*c]);
}
export function yardFireplaceFrame(fp,ground=()=>0){
  const p=yardFireplace(fp),a=(fp.rotation||0)*Math.PI/180,inward=[-Math.sin(a),Math.cos(a)],axis=[Math.cos(a),Math.sin(a)];
  const heights=yardFireplaceOutline(fp,false).map(pt=>ground(...pt));
  return {face:fp.at.map((v,i)=>v+inward[i]*p.depth_ft/2),inward,out:inward.map(v=>-v),axis,length:p.width_ft,depth_ft:p.depth_ft,
    floor:Math.max(...heights),bottom:Math.min(...heights),firebox:{width_ft:Math.min(p.firebox.width_in/12,p.width_ft-2*P.fireboxMarginFt),height_ft:Math.min(p.firebox.height_in/12,p.height_ft-P.fireboxMarginFt),depth_ft:Math.min(P.fireboxDepthFt,p.depth_ft-P.backFt)}};
}
export function yardFireplaceModelKey(fp,frame){
  const p=yardFireplace(fp);return JSON.stringify([fp.at,fp.rotation||0,p.width_ft,p.depth_ft,p.height_ft,p.firebox,p.hearth,p.model,frame.floor]);
}
const pieces=v=>Array.isArray(v)?v:v?[v]:[];
export function fitIssues(plan,fp){
  const poly=yardFireplaceOutline(fp),candidates=[];
  for(const b of plan.buildings||[]){const a=(b.rotation||0)*Math.PI/180,c=Math.cos(a),s=Math.sin(a),pos=b.position||[0,0],shape=buildingFootprint(b);if(shape.length)candidates.push([b.name||'the building',shape.map(p=>[pos[0]+p[0]*c-p[1]*s,pos[1]+p[0]*s+p[1]*c])]);}
  for(const [kind,title] of [['pool','Pool'],['fire_pit','Fire pit'],['fireplaces','Outdoor fireplace']])for(const row of pieces(plan.site?.[kind])){
    if(row===fp||row.id!=null&&row.id===fp.id||['ghost','proposal'].includes(row.state))continue;
    const shape=kind==='fireplaces'?yardFireplaceOutline(row):row.polygon||(kind==='fire_pit'?Array.from({length:32},(_,i)=>[row.at[0]+(row.radius??2)*Math.cos(i*Math.PI/16),row.at[1]+(row.radius??2)*Math.sin(i*Math.PI/16)]):null);
    if(shape)candidates.push([row.name||title,shape]);
  }
  const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
  const issues=[];
  for(const [name,other] of candidates)if(poly.some(p=>inPolygon(other,...p))||other.some(p=>inPolygon(poly,...p))||poly.some((a,i)=>other.some((c,j)=>{const b=poly[(i+1)%poly.length],d=other[(j+1)%other.length];return cross(a,b,c)*cross(a,b,d)<0&&cross(c,d,a)*cross(c,d,b)<0;}))){const message=`The fireplace overlaps ${name}.`;if(!issues.some(i=>i.message===message))issues.push({kind:'overlap',message});}
  return issues;
}

/** Yard-owned context: same body, finishes, bake and pick pipeline as other yard parts. */
export async function buildYardFireplaces(group,plan,kit,tier,{materials=new Map(),ground=(x,y)=>groundAt(plan,x,y),mat=null,surfaceMesh=null,modelsOnly=false,modelTier=tier,viewing=false,liveRoot=group,notify=()=>{},onFireplaceModelLoaded=()=>{}}={}){
  const ctx=createYardFireplaceContext({group,plan,kit,tier,materials,mat,surfaceMesh});
  for(const fp of plan.site?.fireplaces||[]){
    if(['ghost','proposal'].includes(fp.state))continue;
    const parsed=yardFireplace(fp),frame=yardFireplaceFrame(fp,ground),floor=frame.floor;
    if(modelsOnly&&!parsed.model)continue;
    const role=kit.materials?.base?'base':kit.materials?.porch_brick?'porch_brick':'siding';
    const mantelRole=kit.materials?.retaining_timber?'retaining_timber':kit.materials?.door?'door':kit.materials?.fence?'fence':'trim';
    const fireboxMat=ctx.plain('firebox','#161618',{roughness:.95});
    ctx.owner=fp;
    const body=modelsOnly?{fbH:Math.max(0,Math.min(parsed.height_ft-(parsed.hearth?Math.max(1.5,parsed.hearth.raise_in)/12:0),frame.firebox.height_ft))}:buildFireplaceBody(ctx,{frame,parsed,floor,bottom:frame.bottom,cells:{roofEdges:[],heightAt:()=>floor+parsed.height_ft},placement:'freestanding',
      ref:fp.id,seed:fp.id,group,bakePrefix:'yard-fireplace',faces:{roofGroup:group,surface:{polygon:yardFireplaceOutline(fp,false)}},battenObstacles:[],first:{id:'yard',elevation:floor,ceiling:parsed.height_ft},
      sections:[],allSections:[],framing:[],fpSurroundRole:role,fpMantelRole:mantelRole,fireboxMat,upperRole:role,outsideRole:role});
    if(!body||!parsed.model)continue;
    const modelKit=modelMaterialKit(kit,tier,materials,ctx.mat);
    let installed=false;
    const install=(source,late=false)=>{
      if(!source)return;
      if(installed||liveRoot.userData.disposed){disposeObject(source);return;}
      installed=true;
      applyPartMaterials(source,source.userData.modelRecord,fp.model_materials||{},modelKit);
      const record=source.userData.modelRecord||{},fitted=new THREE.Group();fitted.add(normaliseModel(source));
      const size=new THREE.Box3().setFromObject(fitted).getSize(new THREE.Vector3()).toArray();
      const placed=fireplaceModelPlacement({position:[0,0]},0,floor,frame,parsed,record,{fbHeightFt:body.fbH,copySizeMeters:size});
      if(!placed){disposeObject(fitted);return;}
      fitted.scale.set(...placed.feetScale);fitted.quaternion.copy(placed.local.quaternion);fitted.position.copy(placed.feetPosition);
      const owner={kind:'fireplaces',pieceId:fp.id,yardPart:'fireplaces',bakePart:'yard-fireplace-model'};
      Object.assign(fitted.userData,owner);fitted.traverse(o=>{if(o.isMesh)Object.assign(o.userData,owner);});
      (late?liveRoot:group).add(fitted);
      if(!modelsOnly)onFireplaceModelLoaded(fp.id,{frame:record,transform:placed.world,placementKey:yardFireplaceModelKey(fp,frame)});
      if(late)notify();
    };
    install(await loadModel(parsed.model,modelKit,source=>install(source,true),{tier:modelTier,editor:!viewing,source:modelsOnly}));
  }
}
