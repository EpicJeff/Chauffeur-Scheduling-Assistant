import * as THREE from '../vendor/three-r187/three.module.js';
// twin_generator's pick proxy layer; keep this leaf free of a generator cycle.
const PICK_LAYER = 31;

export const pieceHostKey = (building, ref) => JSON.stringify([building, ref.kind, ref.id, ref.porch ?? null]);

// Collect once before seating a batch of children. Include hidden retained
// faces for builds/patches, while placement keeps its visible-only lookup.
export function pieceRenderMeshIndex(root, {includeHidden = false} = {}) {
  const index = new Map();
  root[includeHidden ? 'traverse' : 'traverseVisible'](function collectPieceHostMesh(object) {
    if (!object.isMesh || object.layers.isEnabled(PICK_LAYER) || object.userData.preview || object.userData.ghost) return;
    const keys = new Set();
    for (const data of object.userData.snapRanges || object.geometry?.userData.snapRanges || [object.userData]) {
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
export function pieceRenderMeshes(root, building, ref, {includeHidden = false} = {}) {
  const meshes=[];
  root[includeHidden?'traverse':'traverseVisible'](o=>{
    if (!o.isMesh || o.layers.isEnabled(PICK_LAYER) || o.userData.preview || o.userData.ghost) return;
    const ranges=o.userData.snapRanges || o.geometry?.userData.snapRanges;
    if ((ranges || [o.userData]).some(d=>pieceMeshOwner(d,building,ref))) meshes.push(o);
  });
  return meshes;
}
export function pieceMeshOwner(data, building, ref) {
  return data.buildingId===building && (ref.kind==='porch'
    ? data.pieceId===ref.id || data.parentPieceId===ref.id && data.kind==='porch_post'
    : data.pieceId===ref.id && data.kind===ref.kind && (!ref.kind.startsWith('porch_') || data.parentPieceId===ref.porch));
}
export function pieceRayHit(ray, objects, building, ref) {
  const caster=new THREE.Raycaster();caster.ray.copy(ray);
  return caster.intersectObjects(objects || [],false).find(hit=>{
    if(hit.object.layers.isEnabled(PICK_LAYER))return false;
    const ranges=hit.object.userData.snapRanges || hit.object.geometry?.userData.snapRanges;
    const data=ranges?.find(r=>(hit.faceIndex ?? 0)*3>=r.start && (hit.faceIndex ?? 0)*3<r.start+r.count) || hit.object.userData;
    return pieceMeshOwner(data,building,ref);
  });
}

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
    return pieceMeshOwner(data,owner.building,owner.ref);
  });
  return hit ? {point:[hit.point.x,-hit.point.z,hit.point.y],hit:true} : {point:[...point],hit:false};
}
