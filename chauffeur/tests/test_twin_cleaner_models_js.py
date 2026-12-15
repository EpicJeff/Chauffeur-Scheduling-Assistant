"""Measure actual cleaner assets on the vendored THREE, without a browser."""
from twin_live_node_rig import run
DRIVER = r"""
const {cleanerEntries,cleanerRecord,cleanerKind,builtInCleaner}=await import(file('static/twin/live/cleaner_models.js'));
const {loadModel,modelRecord,disposeObject}=await import(file('static/twin/twin_library.js'));
const {dockPark}=await import(file('static/twin/live/mower_models.js'));
globalThis.fetch=()=>{throw Error('built-ins cannot fetch');};
assert.equal(cleanerEntries.length,3);
for(const [id,kind,size] of [['builtin-robot-vacuum','robot_vacuum',[.34,.09,.34]],['builtin-robot-mop','robot_mop',[.27,.085,.27]],['builtin-cleaner-dock','cleaner_dock',[.30,.15,.30]]]){
 assert.equal(cleanerKind(id),kind);const record=cleanerRecord(id);assert.equal(record.object_kind,kind);
 const model=builtInCleaner(kind),meshes=[];model.traverse(o=>{if(o.isMesh)meshes.push(o);});assert.equal(meshes.length,1);
 const mesh=meshes[0];assert.equal(mesh.geometry.groups.length,0);assert.ok(mesh.material.isMeshStandardMaterial);
 assert.equal(mesh.material.map,null);assert.ok(mesh.material.vertexColors);assert.ok(!mesh.geometry.attributes.uv);
 const triangles=mesh.geometry.attributes.position.count/3;assert.ok(triangles<600);
 const box=new THREE.Box3().setFromObject(model),actual=box.getSize(new THREE.Vector3()).toArray();
 actual.forEach((v,i)=>assert.ok(Math.abs(v-size[i])<.001,kind+' '+actual));assert.ok(Math.abs(box.min.y)<1e-6);
 assert.deepEqual(record.size,size);
 const loaded=await loadModel(id,{},undefined,{tier:'low'});assert.equal(loaded.children[0].geometry,mesh.geometry);
 assert.equal((await modelRecord(id)).object_kind,kind);
 let retired=0;mesh.geometry.addEventListener('dispose',()=>retired++);disposeObject(loaded);assert.equal(retired,0);
 console.log(kind+': '+triangles+' triangles, 1 draw');
}
const park=dockPark(cleanerRecord('builtin-cleaner-dock'));
assert.deepEqual(park,{at:[0,0,-.42],turn_deg:0});
const {dockPose}=await import(file('static/twin/live/robot_pose.js'));
for(const yaw of [0,73,180]){
 const pose=dockPose({object:{},at:[2,3],yaw},cleanerRecord('builtin-cleaner-dock'));
 const mop=builtInCleaner('robot_mop');mop.position.set(pose.at[0]*FT,0,-pose.at[1]*FT);mop.rotation.y=pose.yaw*Math.PI/180;
 mop.updateMatrixWorld(true);
 const front=new THREE.Vector3(0,0,-1).transformDirection(mop.matrixWorld);
 const away=mop.position.clone().sub(new THREE.Vector3(2*FT,0,-3*FT)).normalize();
 assert.ok(front.dot(away)>.999999,'parked mop front points away from dock at yaw '+yaw);
}
assert.ok(park.at[2]+.17 < -.23,'entire parked robot is off the ramp');
const dock=builtInCleaner('cleaner_dock').children[0].geometry.attributes.position;
const baseVertices=Array.from({length:36},(_,i)=>new THREE.Vector3().fromBufferAttribute(dock,i));
assert.ok(baseVertices.every(v=>v.z>=-.190001),'base ends where entry ramp starts');
for(const kind of ['robot_vacuum','robot_mop']){
 const g=builtInCleaner(kind).children[0].geometry,c=g.attributes.color,p=g.attributes.position;
 const luminance=i=>.2126*c.getX(i)+.7152*c.getY(i)+.0722*c.getZ(i);
 assert.ok(Array.from({length:p.count},(_,i)=>i).some(i=>p.getY(i)<.033 && luminance(i)>.45),'light bumper '+kind);
 assert.ok(Array.from({length:p.count},(_,i)=>i).some(i=>p.getY(i)>.08 && luminance(i)>.65),'light top '+kind);
}
assert.equal(cleanerRecord('unknown'),null);
"""
if __name__ == '__main__': raise SystemExit(run(DRIVER))
