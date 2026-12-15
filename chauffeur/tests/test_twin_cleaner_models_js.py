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
assert.deepEqual(dockPark(cleanerRecord('builtin-cleaner-dock')),{at:[0,.012,-.20],turn_deg:180});
assert.equal(cleanerRecord('unknown'),null);
"""
if __name__ == '__main__': raise SystemExit(run(DRIVER))
