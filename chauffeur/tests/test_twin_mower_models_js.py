"""Measure the actual built-in geometry with the vendored THREE under Node."""
from twin_live_node_rig import run

DRIVER = r"""
const T = await import('three');
const {builtInModel,mowerRecord,dockPark} = await import(file('static/twin/live/mower_models.js'));
const park=dockPark(mowerRecord('builtin-mower-dock'));
assert.deepEqual(park,{at:[0,.04,-.20],turn_deg:180});
assert.deepEqual(dockPark({}),{at:[0,.04,0],turn_deg:0});
const mowerBox=new T.Box3().setFromObject(builtInModel('mower'));
const nose=park.at[2]-mowerBox.min.z;
assert.ok(Math.abs(nose-.128)<.01,'turned -Z nose touches charging contacts');
assert.ok(park.at[2]-mowerBox.min.z<.14,'body clears tower Z range');
const {loadModel,disposeObject,modelRecord}=await import(file('static/twin/twin_library.js'));
globalThis.fetch=()=>{throw new Error('built-ins must not fetch');};
for (const [kind, expected, cap] of [['mower',[.44,.28,.65],2500], ['mower_dock',[.45,.42,.865],1200]]) {
 const a=builtInModel(kind), b=builtInModel(kind), meshes=[];
 assert.ok(a.isGroup);a.traverse(o=>{if(o.isMesh)meshes.push(o);});
 assert.equal(meshes.length,1);const mesh=meshes[0];
 assert.ok(!Array.isArray(mesh.material));assert.ok(mesh.material.isMeshStandardMaterial);
 assert.equal(mesh.material.vertexColors,true);assert.equal(mesh.material.map,null);
 assert.equal(mesh.material.roughness,.6);assert.equal(mesh.geometry.groups.length,0);
 assert.equal(mesh.geometry,b.children[0].geometry);
 const triangles=(mesh.geometry.index?.count || mesh.geometry.attributes.position.count)/3;
 assert.ok(triangles<cap);const box=new T.Box3().setFromObject(a);
 const size=box.getSize(new T.Vector3()).toArray(), centre=box.getCenter(new T.Vector3());
 size.forEach((v,i)=>assert.ok(Math.abs(v-expected[i])<expected[i]*.1,kind+' size '+size));
 assert.ok(Math.abs(box.min.y)<1e-6);assert.ok(Math.abs(centre.x)<1e-6);
 if(kind==='mower')assert.ok(Math.abs(centre.z)<1e-6);
 else {assert.ok(Math.abs(box.max.z-.275)<1e-6,'tower side unchanged');
  // Turned 180, the mower's nose meets the tower and its rear sits toward -Z.
  assert.ok(box.min.z+.04<park.at[2]-mowerBox.max.z+.01,'turned rear wheels rest on the plate');}
 assert.equal(mesh.geometry.attributes.color.count,mesh.geometry.attributes.position.count);
 if(kind==='mower') {
  const color=mesh.geometry.attributes.color,position=mesh.geometry.attributes.position;
  const accent=new T.Color('#eb8b35');let front=0;
  for(let i=0;i<color.count;i++)if(Math.abs(color.getX(i)-accent.r)<1e-5 && Math.abs(color.getY(i)-accent.g)<1e-5) {
   assert.ok(position.getZ(i)<0,'orange sensor faces -Z');front++;
  }
  assert.ok(front>0);
 } else {
  const color=mesh.geometry.attributes.color,normal=mesh.geometry.attributes.normal;
  const ramp=new T.Color('#7b888d');let top=0;
  for(let i=0;i<color.count;i++)if(Math.abs(color.getX(i)-ramp.r)<1e-5 && Math.abs(color.getY(i)-ramp.g)<1e-5) {
   assert.ok(normal.getY(i)>0,'ramp top must face upward with FrontSide material');top++;
  }
  assert.equal(top,6);
 }
 console.log(kind+': '+triangles+' triangles, 1 draw, metres '+size.join(' x '));
 const id=kind==='mower'?'builtin-mower':'builtin-mower-dock';
 const loaded=await loadModel(id,{},undefined,{tier:'low'});
 assert.equal(loaded.children[0].geometry,mesh.geometry);
 assert.equal((await modelRecord(id)).object_kind,kind);
 let retired=0;mesh.geometry.addEventListener('dispose',()=>retired++);
 disposeObject(loaded);assert.equal(retired,0,'thumbnail disposal preserves cached geometry');
}
// The existing live warm-up enumerates actual scene materials/geometries,
// including this USE_COLOR standard variant, under the light-rig variants.
const t=await rig({devices:[]});try{
 t.live.stop();t.view.tier='high';
 const models=[builtInModel('mower'),builtInModel('mower_dock')];t.view.scene.add(...models);
 const warmed=new Set();t.view.renderer3.compileAsync=async scene=>scene.traverse(o=>{
  if(models.some(model=>model.children.includes(o)) && o.material?.vertexColors && o.geometry.attributes.color)warmed.add(o);
 });
 t.live=await liveModule.mountLive(t.view,{api:t.api});
 assert.equal(warmed.size,2,'both vertex-coloured built-ins are on the existing warm-up path');
 console.log('mower/dock vertex-colour programs participate in live scene warm-up');
}finally{t.cleanup();}
"""

if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
