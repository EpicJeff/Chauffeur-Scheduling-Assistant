import * as THREE from '../vendor/three-r187/three.module.js';
// twin_generator's pick proxy layer; keep this leaf free of a generator cycle.
const PICK_LAYER = 31;

// All inputs and the ray distance are building-local feet. Only the piece's
// existing render meshes participate; transparent pick boxes never seat items.
export function reseatPiecePoint(point, normal, objects, buildingGroup) {
  buildingGroup.updateWorldMatrix(true,false);
  const inverse=buildingGroup.matrixWorld.clone().invert();
  const meshes=[];
  for(const object of objects || []) {
    if(!object.isMesh || object.layers.isEnabled(PICK_LAYER))continue;
    object.updateWorldMatrix(true,false);
    const mesh=new THREE.Mesh(object.geometry,object.material);
    mesh.matrixWorld.multiplyMatrices(inverse,object.matrixWorld);
    meshes.push(mesh);
  }
  const n=new THREE.Vector3(normal[0],normal[2],-normal[1]);
  const origin=new THREE.Vector3(point[0],point[2],-point[1]).addScaledVector(n,.5);
  const ray=new THREE.Raycaster(origin,n.clone().negate(),0,1);
  const hit=ray.intersectObjects(meshes,false)[0];
  return hit ? {point:[hit.point.x,-hit.point.z,hit.point.y],hit:true} : {point:[...point],hit:false};
}
