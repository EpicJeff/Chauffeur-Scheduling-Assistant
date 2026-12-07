"""Frame-budgeted yard exposure uses the exact one-shot object writer."""
from pathlib import Path
import json
import sys
from twin_editor_dom import run_node
from test_twin_structure_patch_js import DRIVER as STRUCTURE, replace_checked

ROOT = Path(__file__).resolve().parents[1]
PREFIX = STRUCTURE.split('function stairFixture(', 1)[0]
assert 'String(loaded.source).replace(' in PREFIX, 'inherited module patch hook exists'
PREFIX = PREFIX.replace('String(loaded.source).replace(', 'replaceSource(String(loaded.source),')
PREFIX = replace_checked(PREFIX, '$& globalThis.watchedYardBuilds?.push(plan);',
                         '$& if(globalThis.rejectYardBuild)throw Error("test yard failure"); globalThis.watchedYardBuilds?.push(plan);')
DRIVER = r"""
function replaceSource(source,needle,replacement){
 if(typeof needle==='string'?!source.includes(needle):!needle.test(source))throw Error('Missing module patch: '+needle);
 return source.replace(needle,replacement);
}
""" + PREFIX + r"""
const {createSkyCover,writeWeatherOpen,writeWeatherOpenSliced,retainWeatherRanges}=await import(file('static/twin/sky/sky_cover.js'));
Object.assign(kit,input.houseKit);
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
await test('pending_porch_mask_unions_a_new_opening_buffer_update',()=>{
 const box=new T.BoxGeometry(1,1,1).toNonIndexed(),count=box.attributes.position.count;
 const geometry=new T.BufferGeometry();
 for(const name of ['position','normal']){
  const attr=box.attributes[name],values=new Float32Array(attr.array.length*2);values.set(attr.array);values.set(attr.array,attr.array.length);
  if(name==='position')for(let i=count;i<count*2;i++)values[i*3]+=10;
  geometry.setAttribute(name,new T.BufferAttribute(values,3));
 }
 const mesh=new T.Mesh(geometry,new T.MeshStandardMaterial());new T.Group().add(mesh);
 mesh.userData.kind='trim';mesh.userData.snapRanges=[{buildingId:'b',pieceId:'porch',kind:'porch',start:0,count},
  {buildingId:'b',pieceId:'opening',kind:'opening',start:count,count}];
 const cover={key:'mask-union',staticKey:'mask-union',staticOpen:x=>x>5?1:0,slabOpen:()=>1};
 writeWeatherOpen(mesh,cover);
 assert.ok([...geometry.attributes.weatherOpen.array.slice(count)].every(v=>v===1),'opening starts exposed');
 const retain=retainWeatherRanges(mesh,new Set(['b:porch']));assert.ok(retain);retain();
 const position=geometry.attributes.position;
 for(let i=count;i<count*2;i++)position.setX(i,position.getX(i)-10);
 position.addUpdateRange(count*3,count*3);position.needsUpdate=true;
 writeWeatherOpen(mesh,cover);
 assert.ok([...geometry.attributes.weatherOpen.array].every(v=>v===0),'both the pending porch and newer opening receive exact samples');
 box.dispose();geometry.dispose();mesh.material.dispose();
});
await test('receiver_clipping_prepares_the_lazy_drip_graph_in_slices',async()=>{
 const root=new T.Mesh(new T.BoxGeometry(4,1,4),new T.MeshStandardMaterial());root.userData.kind='porch';
 let prepared=false,yields=0;
 const cover={key:'lazy-clip',staticKey:'lazy-clip',bounds:{x0:-10,x1:10,z0:-10,z1:10,top:10},staticOpen:()=>1,slabOpen:()=>1,
  edgeSteps:function*(){if(prepared)return;for(let i=0;i<20;i++)yield;prepared=true;},
  clipEdges:()=>{assert.ok(prepared,'receiver cannot synchronously build the cold graph');return {outer:[],outerGrid:new Map(),edgeCell:2};}};
 assert.equal(await writeWeatherOpenSliced(root,cover,1,null,{budget:0,yieldFrame:async()=>{yields++;}}),true);
 assert.ok(yields>=20,'graph preparation participates in the exposure budget');
});
await test('detached_bake_transform_matches_parented_sampling_without_per_step_matrix_walks',async()=>{
 const root=new T.Group(),child=new T.Group();root.add(child);child.position.set(4,2,3);child.rotation.y=.3;
 child.add(new T.Mesh(new T.BoxGeometry(4,4,4),new T.MeshStandardMaterial()));
 const matrix=new T.Matrix4().compose(new T.Vector3(20,3,10),new T.Quaternion().setFromAxisAngle(new T.Vector3(0,1,0),.4),new T.Vector3(.3048,.3048,.3048));
 const cold=root.clone(true);cold.traverse(o=>{if(o.geometry)o.geometry=o.geometry.clone();});
 cold.matrixAutoUpdate=false;cold.matrix.copy(matrix);cold.matrixWorldNeedsUpdate=true;
 const samples=()=>{const cover=createSkyCover(input.plan,new Map()),points=[];
  cover.staticOpen=(...p)=>{points.push(p);return p[0]>20?.5:1;};return {cover,points};};
 const expected=samples();writeWeatherOpen(cold,expected.cover);
 const actual=samples(),before=root.matrix.clone();let walks=0;
 const update=root.updateWorldMatrix.bind(root);root.updateWorldMatrix=(...args)=>{walks++;return update(...args);};
 assert.equal(await writeWeatherOpenSliced(root,actual.cover,1,null,{matrixWorld:matrix,budget:0,yieldFrame:async()=>{
  assert.deepEqual(root.matrix,before,'neutral transform is unchanged between slices');
 }}),true);
 assert.equal(walks,1,'one initial matrix walk, independent of the number of checkpoints');
 assert.equal(actual.points.length,expected.points.length);
 actual.points.forEach((p,i)=>p.forEach((v,j)=>assert.ok(typeof v==='number'?Math.abs(v-expected.points[i][j])<1e-10:v===expected.points[i][j],JSON.stringify({i,j,actual:v,expected:expected.points[i][j]}))));
 assert.deepEqual([...child.children[0].geometry.attributes.weatherOpen.array],[...cold.children[0].children[0].geometry.attributes.weatherOpen.array]);
});
await test('fixture_sliced_exposure_is_byte_exact_and_cancellable',async()=>{
 const v=await mount(input.plan);
 try{
  const yard=v.scene.getObjectByName('yard');assert.ok(yard);
  const copy=()=>{yard.updateWorldMatrix(true,true);const root=yard.clone(true);
   root.matrixAutoUpdate=false;root.matrix.copy(yard.matrixWorld);
   root.traverse(o=>{if(o.geometry)o.geometry=o.geometry.clone();});return root;};
  const cover=createSkyCover(input.plan,v.roofSurfaces);
  const bytes=root=>{const rows=[];root.traverse(o=>{if(o.geometry)rows.push([
   Object.entries(o.geometry.attributes).sort().map(([name,a])=>[name,a.itemSize,a.normalized,[...new Uint8Array(a.array.buffer,a.array.byteOffset,a.array.byteLength)]]),o.userData.snapRanges]);});return rows;};
  const one=copy(),sliced=copy();writeWeatherOpen(one,cover);
  let now=0,yields=0,objects=0;
  // A deterministic clock charges each object 1ms. The scheduler may exceed
  // 8ms by at most one object's work, independent of machine speed.
  const result=await writeWeatherOpenSliced(sliced,cover,1,null,{budget:8,now:()=>++now,
   yieldFrame:async()=>{yields++;},onSlice:row=>{objects+=row.objects;assert.ok(row.ms<=11);}});
  assert.equal(result,true);assert.ok(yields>1);assert.ok(objects>1);assert.deepEqual(bytes(sliced),bytes(one));
  // Grass presentation can replace only the geometry shell, retaining every
  // buffer. That must not throw away tens of thousands of exposure samples.
  sliced.traverse(o=>{if(!o.geometry)return;const old=o.geometry,g=new T.BufferGeometry();
   g.attributes={...old.attributes};g.index=o.isInstancedMesh?(old.index?.clone()||new T.BufferAttribute(new Uint16Array([0,1,2]),1)):old.index;g.userData={...old.userData};o.geometry=g;});
  let samples=0;const sample=cover.staticOpen;cover.staticOpen=(...args)=>{samples++;return sample(...args);};
  await writeWeatherOpenSliced(sliced,cover);cover.staticOpen=sample;
  assert.equal(samples,0,'buffer-identical geometry shells reuse exposure');
  let current=true,cancelYields=0;
  const cancelled=copy();writeWeatherOpen(cancelled,cover);
  const changedCover={...cover,key:'cancelled-cover',staticKey:'cancelled-cover',staticOpen:()=>0};
  assert.equal(await writeWeatherOpenSliced(cancelled,changedCover,1,null,{budget:0,isCurrent:()=>current,
   yieldFrame:async()=>{if(++cancelYields===16)current=false;}}),false);
  assert.equal(cancelYields,16,'newer revision stops a partially written vertex run');
  await writeWeatherOpenSliced(cancelled,cover);
  assert.deepEqual(bytes(cancelled),bytes(one),'a cancelled run leaves no reusable partial samples');
  let paused=true,resumed=false;
  assert.equal(await writeWeatherOpenSliced(copy(),cover,1,null,{isPaused:()=>paused,
   yieldFrame:async()=>{resumed=true;paused=false;}}),true);assert.ok(resumed,'gesture resumes after yielding');
  // Exercise the entire fixture house too, with its actual detached transform.
  const houseCopy=()=>{const source=yard.parent.parent;source.updateWorldMatrix(true,true);
   const root=source.clone(true);root.getObjectByName('yard')?.removeFromParent();
   root.matrixAutoUpdate=false;root.matrix.copy(source.matrixWorld);
   root.traverse(o=>{if(o.geometry)o.geometry=o.geometry.clone();});return root;};
  const houseOne=houseCopy(),houseSliced=houseCopy();writeWeatherOpen(houseOne,cover);
  let houseYields=0,houseReady=false;
  const houseWork=writeWeatherOpenSliced(houseSliced,cover,1,null,{budget:0,
   yieldFrame:async()=>{houseYields++;assert.equal(houseReady,false,'readiness waits for last house slice');}})
   .then(result=>{houseReady=true;return result;});
  assert.equal(houseReady,false);assert.equal(await houseWork,true);assert.ok(houseYields>1);
  assert.deepEqual(bytes(houseSliced),bytes(houseOne),'house exposure is byte exact');
 }finally{v.dispose();}
});
await test('yard_idle_and_parity_wait_for_all_exposure_slices',async()=>{
 const v=await mount(input.plan);
 try{
  const bid='pool-house',b=input.plan.buildings.find(b=>b.id===bid),wall=b.walls.find(w=>w.exterior&&w.level==='L1');
  const local=applyLocal(input.plan,{op:'move_wall',building:bid,wall:wall.id,by:1});
  await v.settle(local.plan);assert.equal(v.yardSettling,true);
  assert.equal((await v.verifyParity()).ok,null);
  await idle(v);assert.equal(v.yardSettling,false);
  assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();}
});
await test('new_overlapping_writer_cancels_before_reusing_partial_samples',async()=>{
 const root=new T.Group(),child=new T.Group();root.add(child);
 const geo=new T.BoxGeometry(4,4,4).toNonIndexed(),mesh=new T.Mesh(geo,new T.MeshStandardMaterial());child.add(mesh);
 const cover=createSkyCover(input.plan,new Map()),cold=root.clone(true);
 cold.traverse(o=>{if(o.geometry)o.geometry=o.geometry.clone();});writeWeatherOpen(cold,cover);
 let resume,steps=0;const gate=new Promise(r=>resume=r);
 const older=writeWeatherOpenSliced(child,{...cover,key:'old',staticKey:'old',staticOpen:()=>0},1,null,
  {budget:0,yieldFrame:()=>{steps++;return gate;}});
 assert.equal(steps,1,'older child writer is suspended');
 assert.equal(await writeWeatherOpenSliced(root,cover),true,'new ancestor writer supersedes it');
 resume();assert.equal(await older,false);
 assert.deepEqual([...mesh.geometry.attributes.weatherOpen.array],[...cold.children[0].children[0].geometry.attributes.weatherOpen.array]);
 // An opening's immediate writer must supersede the older house iterator too.
 let resumeSync;const syncGate=new Promise(r=>resumeSync=r);
 const suspended=writeWeatherOpenSliced(root,{...cover,key:'before-opening',staticKey:'before-opening',staticOpen:()=>0},1,null,
  {budget:0,yieldFrame:()=>syncGate});
 writeWeatherOpen(child,cover);resumeSync();assert.equal(await suspended,false,'synchronous opening write owns its new samples');
 assert.deepEqual([...mesh.geometry.attributes.weatherOpen.array],[...cold.children[0].children[0].geometry.attributes.weatherOpen.array]);
 // Excluded subtrees have independent lanes; neither cancels the other.
 let release;const pause=new Promise(r=>release=r);
 const yard=writeWeatherOpenSliced(child,cover,1,null,{budget:0,yieldFrame:()=>pause});
 assert.equal(await writeWeatherOpenSliced(root,cover,1,null,{exclude:child}),true);
 release();assert.equal(await yard,true);
 const edgeCover=createSkyCover(input.plan,new Map()),edges=edgeCover.edgeSteps();
 assert.equal(edges.next().done,false);const finished=edgeCover.clipEdges();
 const resumed=edges.next();assert.equal(resumed.done,true);assert.equal(resumed.value,finished,'synchronous graph wins at next resume');
});
await test('adopting_a_new_yard_does_not_cancel_the_house_writer',async()=>{
 const root=new T.Group(),house=new T.Mesh(new T.BoxGeometry(4,4,4),new T.MeshStandardMaterial());root.add(house);
 let yard=new T.Group();root.add(yard);
 const cover=createSkyCover(input.plan,new Map());
 let release,yields=0;const gate=new Promise(r=>release=r);
 const houseWork=writeWeatherOpenSliced(root,cover,1,null,{exclude:()=>yard,budget:0,
  yieldFrame:()=>{yields++;return gate;}});
 assert.equal(yields,1,'house writer in flight before the swap');
 yard.removeFromParent();yard=new T.Group();
 const mesh=new T.Mesh(new T.BoxGeometry(2,2,2),house.material);yard.add(mesh);root.add(yard);
 const cold=root.clone(true);cold.traverse(o=>{if(o.geometry)o.geometry=o.geometry.clone();});writeWeatherOpen(cold,cover);
 assert.equal(await writeWeatherOpenSliced(yard,cover),true,'adopted yard has its own writer');
 // Force a fresh sample if the house visitor enters the adopted yard. Correct
 // cached output alone would also pass with a stale exclusion snapshot.
 const position=mesh.geometry.attributes.position;
 mesh.geometry.setAttribute('position',position.clone());
 let yardSamples=0;const sample=cover.staticOpen;
 cover.staticOpen=(x,y,z,...args)=>{if(Math.abs(x)<=1&&Math.abs(y)<=1&&Math.abs(z)<=1)yardSamples++;return sample(x,y,z,...args);};
 release();assert.equal(await houseWork,true,'yard swap never cancels in-flight house work');
 cover.staticOpen=sample;assert.equal(yardSamples,0,'house visit skips the new yard before cover sampling');
 const values=r=>{const rows=[];r.traverse(o=>{if(o.isMesh)rows.push([...o.geometry.attributes.weatherOpen.array]);});return rows;};
 assert.deepEqual(values(root),values(cold),'house and adopted yard equal one exposure pass');
});
await test('yard_build_error_keeps_debt_and_explains_parity_readiness',async()=>{
 const v=await mount(input.plan);
 try{
  const bid='pool-house',wall=input.plan.buildings.find(b=>b.id===bid).walls.find(w=>w.exterior&&w.level==='L1');
  const local=applyLocal(input.plan,{op:'move_wall',building:bid,wall:wall.id,by:1});
  globalThis.rejectYardBuild=true;await v.settle(local.plan);
  while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
  assert.equal(v.yardError?.message,'test yard failure');
  assert.equal(v.hasPendingPreview({release:true}),true,'failed yard exposure stays owed');
  const parity=await v.verifyParity();assert.equal(parity.ok,null);
  assert.equal(parity.reason,'The scene is not ready or is rebuilding. Yard error: test yard failure');
  delete globalThis.rejectYardBuild;await v.settle(local.plan);await idle(v);
  assert.equal(v.hasPendingPreview({release:true}),false,'successful retry pays the debt');
  assert.equal((await v.verifyParity()).ok,true);
 }finally{delete globalThis.rejectYardBuild;v.dispose();}
});
finish();
"""

if __name__ == '__main__':
    plan = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    sys.path.insert(0, str(ROOT))
    from services import twin_model_bridge as bridge
    plan = bridge.flatten(bridge.assemble(plan)[0])
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'plan': plan, 'houseKit': kit}, timeout=600)
    print(output, flush=True)
    sys.exit(code)
