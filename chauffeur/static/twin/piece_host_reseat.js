import * as THREE from '../vendor/three-r187/three.module.js';
import { inPolygon } from './twin_ground.js';
// twin_generator's pick proxy layer; keep this leaf free of a generator cycle.
const PICK_LAYER = 31;
const yardSeats=new WeakMap();
const seatKey=(ref,at,normal)=>JSON.stringify([pieceHostKey(null,ref),at,normal]);
export function clearYardSeats(plan){yardSeats.set(plan,new Map());}
export function cacheYardSeat(plan,ref,at,normal,result){
  if(!yardSeats.has(plan))yardSeats.set(plan,new Map());
  yardSeats.get(plan).set(seatKey(ref,at,normal),result);
}
export function yardSeat(plan,ref,at,normal){return yardSeats.get(plan)?.get(seatKey(ref,at,normal));}

export const pieceHostKey = (building, ref) => JSON.stringify([ref.site===true?null:building, ref.kind, ref.id, ref.porch ?? null,...(ref.site===true?[true,ref.segment ?? null]:[])]);
// Yard render owners use the existing editor collection names. Never infer an
// id from an array index; the frame resolver rejects un-authored pick fallbacks.
export function yardMeshRef(data) {
  if(data.buildingId)return null;
  const kind={hardscape:'pad',retaining_wall:'retaining_wall',fence:'fence',pool:'pool',spa:'spa',fire_pit:'fire_pit',fireplaces:'yard_fireplace'}[data.kind];
  if(!kind || !data.pieceId || data.part==='water' || data.bakePart==='water')return null;
  const segment=data.segment ?? (kind==='retaining_wall'?Number(/^edge:(\d+):/.exec(data.bakePart || data.part || '')?.[1]):undefined);
  if(['fence','retaining_wall'].includes(kind) && !Number.isInteger(segment))return null;
  return {kind,id:data.pieceId,site:true,...(segment!==undefined?{segment}:{})};
}

// Collect once before seating a batch of children. Include hidden retained
// faces for builds/patches, while placement keeps its visible-only lookup.
export function pieceRenderMeshIndex(root, {includeHidden = false, plan = null} = {}) {
  const index = new Map();
  root[includeHidden ? 'traverse' : 'traverseVisible'](function collectPieceHostMesh(object) {
    if (!object.isMesh || object.layers.isEnabled(PICK_LAYER) || object.userData.preview || object.userData.ghost) return;
    const keys = new Set();
    for (const data of object.userData.snapRanges || object.geometry?.userData.snapRanges || [object.userData]) {
      if(data.terrain)for(const pad of plan?.site?.terraces || [])if(pad.id)keys.add(pieceHostKey(null,{kind:'pad',id:pad.id,site:true}));
      if(data.kind==='hardscape')for(const path of plan?.site?.hardscape || [])if(path.id===data.pieceId&&path.kind==='path')for(let segment=0;segment<path.points.length-1;segment++)keys.add(pieceHostKey(null,{kind:'pad',id:path.id,site:true,segment}));
      const yard=yardMeshRef(data);if(yard)keys.add(pieceHostKey(null,yard));
      if (!data.buildingId || !data.pieceId || !data.kind) continue;
      keys.add(pieceHostKey(data.buildingId, {kind:data.kind, id:data.pieceId, ...(data.kind.startsWith('porch_') ? {porch:data.parentPieceId} : {})}));
      keys.add(pieceHostKey(data.buildingId, {kind:'porch', id:data.pieceId}));
      if (data.kind === 'porch_post') keys.add(pieceHostKey(data.buildingId, {kind:'porch', id:data.parentPieceId}));
    }
    for (const key of keys) {
      if (!index.has(key)) index.set(key, []);
      index.get(key).push(object);
    }
  });
  return index;
}

// A piece may share a merged mesh. Filter each triangle by its retained owner,
// and use exactly these render meshes for placement and reseating.
export function pieceRenderMeshes(root, building, ref, {includeHidden = false, plan = null} = {}) {
  const meshes=[];
  root[includeHidden?'traverse':'traverseVisible'](o=>{
    if (!o.isMesh || o.layers.isEnabled(PICK_LAYER) || o.userData.preview || o.userData.ghost) return;
    const ranges=o.userData.snapRanges || o.geometry?.userData.snapRanges;
    if ((ranges || [o.userData]).some(d=>pieceMeshOwner(d,building,ref,plan))) meshes.push(o);
  });
  return meshes;
}
export function pieceMeshOwner(data, building, ref, plan = null) {
  if(ref.site===true&&ref.kind==='pad'&&data.terrain&&plan?.site?.terraces?.some(p=>p.id===ref.id))return true;
  if(ref.site===true&&ref.kind==='pad'&&data.kind==='hardscape'&&data.pieceId===ref.id&&Number.isInteger(ref.segment)&&plan?.site?.hardscape?.some(p=>p.id===ref.id&&p.kind==='path'))return true;
  if(ref.site===true){const r=yardMeshRef(data);return !!r&&r.kind===ref.kind&&r.id===ref.id&&r.segment===ref.segment;}
  return data.buildingId===building && (ref.kind==='porch'
    ? data.pieceId===ref.id || data.parentPieceId===ref.id && data.kind==='porch_post'
    : data.pieceId===ref.id && data.kind===ref.kind && (!ref.kind.startsWith('porch_') || data.parentPieceId===ref.porch));
}
function pathSegmentAt(path,point) {
    let best=-1,distance=Infinity;
    for(let i=0;i<path.points.length-1;i++){
      const a=path.points[i],b=path.points[i+1],d=b.map((v,j)=>v-a[j]),length=d[0]*d[0]+d[1]*d[1];
      const t=Math.max(0,Math.min(1,d.reduce((s,v,j)=>s+v*(point[j]-a[j]),0)/(length || 1)));
      const dist=Math.hypot(...a.map((v,j)=>v+d[j]*t-point[j]));if(dist<distance){distance=dist;best=i;}
    }
    return best;
}
const withinPad=(plan,ref,point)=>{
  const path=ref.site===true&&ref.kind==='pad'&&plan?.site?.hardscape?.find(p=>p.id===ref.id&&p.kind==='path');
  if(path)return pathSegmentAt(path,point)===ref.segment;
  const pad=ref.site===true&&ref.kind==='pad'&&plan?.site?.terraces?.find(p=>p.id===ref.id);
  return !pad || inPolygon(pad.polygon,point[0],point[1]);
};
export function pieceRayHit(ray, objects, building, ref, plan = null) {
  const caster=new THREE.Raycaster();caster.ray.copy(ray);
  return caster.intersectObjects(objects || [],false).find(hit=>{
    if(hit.object.layers.isEnabled(PICK_LAYER))return false;
    const ranges=hit.object.userData.snapRanges || hit.object.geometry?.userData.snapRanges;
    const data=ranges?.find(r=>(hit.faceIndex ?? 0)*3>=r.start && (hit.faceIndex ?? 0)*3<r.start+r.count) || hit.object.userData;
    return pieceMeshOwner(data,building,ref,plan)&&withinPad(plan,ref,[hit.point.x/.3048,-hit.point.z/.3048]);
  });
}

// One cast over deduplicated render meshes; the hit range chooses the owner.
export function sitePieceRayHit(ray, objects, refs, plan) {
  const caster=new THREE.Raycaster();caster.ray.copy(ray);
  const path=refs[0]?.kind==='pad'&&plan?.site?.hardscape?.find(p=>p.id===refs[0].id&&p.kind==='path');
  for(const hit of caster.intersectObjects(objects,false)) {
    const ranges=hit.object.userData.snapRanges || hit.object.geometry?.userData.snapRanges;
    const data=ranges?.find(r=>(hit.faceIndex ?? 0)*3>=r.start&&(hit.faceIndex ?? 0)*3<r.start+r.count) || hit.object.userData;
    const point=[hit.point.x/.3048,-hit.point.z/.3048];
    const segment=path?pathSegmentAt(path,point):null;
    const ref=refs.find(ref=>pieceMeshOwner(data,null,ref,plan)&&(path?ref.segment===segment:withinPad(plan,ref,point)));
    if(ref)return {hit,ref};
  }
  return null;
}

// How far a host face stands off its stored point, along the host normal. A bake signs this number at
// full precision, and any rounding step has an edge that float noise can straddle, so it is never
// rounded: every build must cast on the same canonical faces instead (hostFaceSteps in twin_generator,
// lampSeats in twin_yard), never on whatever the current tier or a patched scene happens to draw.
export const faceSeat = (stored, seated, normal) =>
  seated.reduce((sum, v, i) => sum + (v - stored[i]) * normal[i], 0) / normal.reduce((sum, v) => sum + v * v, 0);

// All inputs and the ray distance are building-local feet. Only the piece's
// existing render meshes participate; transparent pick boxes never seat items.
export function reseatPiecePoint(point, normal, objects, buildingGroup, owner = null) {
  buildingGroup.updateWorldMatrix(true,false);
  const inverse=buildingGroup.matrixWorld.clone().invert();
  const meshes=[];
  for(const object of objects || []) {
    if(!object.isMesh || object.layers.isEnabled(PICK_LAYER))continue;
    object.updateWorldMatrix(true,false);
    const mesh=new THREE.Mesh(object.geometry,object.material);
    mesh.userData=object.userData;
    mesh.matrixWorld.multiplyMatrices(inverse,object.matrixWorld);
    meshes.push(mesh);
  }
  const n=new THREE.Vector3(normal[0],normal[2],-normal[1]);
  const origin=new THREE.Vector3(point[0],point[2],-point[1]).addScaledVector(n,.5);
  const ray=new THREE.Raycaster(origin,n.clone().negate(),0,1);
  const hit=ray.intersectObjects(meshes,false).find(hit=>{
    if(!owner)return true;
    const ranges=hit.object.userData.snapRanges || hit.object.geometry?.userData.snapRanges;
    const data=ranges?.find(r=>(hit.faceIndex ?? 0)*3>=r.start && (hit.faceIndex ?? 0)*3<r.start+r.count) || hit.object.userData;
    return pieceMeshOwner(data,owner.building,owner.ref,owner.plan)&&withinPad(owner.plan,owner.ref,[hit.point.x,-hit.point.z]);
  });
  return hit ? {point:[hit.point.x,-hit.point.z,hit.point.y],hit:true} : {point:[...point],hit:false};
}
