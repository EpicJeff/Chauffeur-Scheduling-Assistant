"""Model fixture copies execute through the drawing helper and real buildTwin."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const T=await import('three');
// Expose the vendored renderer's real key builder without starting WebGL.
registerHooks({load(url,ctx,next){
 if(url!==three+'?program-key-test')return next(url,ctx);
 const loaded=next(url,{...ctx,format:'module'});
 return {...loaded,format:'module',source:loaded.source.toString()+'\nexport {WebGLPrograms};'};
}});
const {WebGLPrograms}=await import(three+'?program-key-test');
const {buildFixtureModels,fixtureModelsKey,fixtureModelHit}=await import(file('static/twin/fixture_models.js'));
const {copyPoint,lotToWorld}=await import(file('static/twin/model_anchors.js'));
const {resolveFixture}=await import(file('static/twin/live/emitters.js'));
const {buildTwin,mergeStatic}=await import(file('static/twin/twin_generator.js'));
const {disposeObject,applyMaterialParams}=await import(file('static/twin/twin_library.js'));
const FT=.3048;
const frame={anchors:[{id:'mount',kind:'mount',at:[0,.2,-.1],dir:[0,0,-1]}],glow:['glass']};
const fixture={id:'fixture:a',shape:'model',model:'sconce',at:[5,6,7],mount_normal:[1,0,0],rotation_deg:90,offset_ft:2,model_frame:frame};
const plan=(rows=[fixture])=>({buildings:[],site:{},light_fixtures:{'light.a':rows}});
const model=()=>{
 const root=new T.Group();
 for(const key of ['glass','shade']){const material=new T.MeshStandardMaterial({emissive:'#ffffff',emissiveIntensity:2});material.userData.partKey=key;
  const mesh=new T.Mesh(new T.BoxGeometry(.2,.3,.1),material);mesh.userData.partKey=key;root.add(mesh);}
 return root;
};
const rendered = root => {const out=[];root.traverse(o=>{if(o.isMesh && o.layers.isEnabled(0))out.push(o);});return out;};
const copies = built => [...built.entries.values()].filter(e=>e.model).map(e=>e.model);
await test('Task94 each-light glow batches isolate preview, One switch shares',async()=>{
 const {mountLightPreview}=await import(file('static/twin/editor/light_preview.js'));
 const renderer={getRenderTarget:()=>null,outputColorSpace:T.SRGBColorSpace,toneMapping:T.ACESFilmicToneMapping,
  state:{buffers:{depth:{getReversed:()=>false}}},shadowMap:{enabled:true,type:T.PCFShadowMap}};
 const programs=new WebGLPrograms(renderer,{get:()=>null},{has:()=>false},{precision:'highp'}, {},{numPlanes:0,numIntersection:0});
 const lights=Object.fromEntries(['sun','directional','point','spot','spotLightMap','rectArea','hemi','sunShadowMap','directionalShadowMap','pointShadowMap','spotShadowMap'].map(k=>[k,[]]));
 Object.assign(lights,{numSpotLightShadowsWithMaps:0,numLightProbes:0});const shaderKeys=[];
 for(const each of [false,true]){
  const a={...fixture,id:'one',rotation_deg:0},b={...fixture,id:'two',at:[8,6,7],rotation_deg:0};
  const p={buildings:[],site:{},light_fixtures:each?{'light.one':[a],'light.two':[b]}:{'light.one':[a,b]}};
  const built=buildFixtureModels(p,{},'high',{load:async()=>model()});await built.ready;
  const scene=new T.Scene();scene.add(built.group);
  const view={scene,tier:'high',groups:{levels:{}},camera:new T.PerspectiveCamera(),frameSteps:new Set(),renderer3:{domElement:{parentElement:new T.EventDispatcher()}},emitterGain:2};
  const preview=mountLightPreview(view,{getPlan:()=>p,getLayout:()=>p});
  try{
   const glows=rendered(built.group).filter(m=>m.material.userData.fixtureModelGlow);
   shaderKeys.push([...new Set(rendered(built.group).map(mesh=>programs.getProgramCacheKey(programs.getParameters(mesh.material,lights,[],scene,mesh,[]))))].sort());
   assert.equal(glows.length,each?2:1);assert.equal(rendered(built.group).length,each?3:2);
   const glow=id=>glows.find(m=>(m.material.userData.fixtureModelGlowIds||[m.material.userData.fixtureModelGlow]).includes(id)).material;
   const first=glow('one'),second=glow('two');assert.equal(first===second,!each);
   preview.set('one',true);for(const step of view.frameSteps)step(0);
   assert.ok(first.emissiveIntensity>0);if(each)assert.equal(second.emissiveIntensity,0,'second light stays dark');
  }finally{preview.stop();disposeObject(built.group);}
 }
 assert.deepEqual(shaderKeys[1],shaderKeys[0],'Each light adds no shader programs');
});
await test('unbatched_own_glow_reuses_its_material_for_weather',async()=>{
 const {setFixtureWeatherOpen}=await import(file('static/twin/fixture_models.js'));
 for(const hosted of [false,true]){
  const source=model();source.children[0].geometry=new T.BoxGeometry(1,1,1,30,30,30);
  const f={...fixture,model_frame:{...frame,glow:[],anchors:hosted?[]:[{id:'screen',kind:'light',shape:'area',size:[1,1],at:[0,0,0],dir:[0,-1,0],glow_part:'glass'}]}};
  const p=plan([f]);if(hosted)p.light_fixtures['light.hosted']=[{id:'hosted',shape:'area',glow_part:'glass',anchor:{host:{kind:'fixture',id:f.id}}}];
  const built=buildFixtureModels(p,{},'low',{load:async()=>source});await built.ready;
  try{
   const entry=built.entries.get(f.id);assert.equal(entry.batched,false,'heavy asset follows unbatched path');
   const own=entry.model.children[0].material;assert.equal(own.userData.ownGlow,true);
   let clones=0;const prior=own.clone;own.clone=function(){clones++;return prior.call(this);};
   const listeners=source.children[0].material._listeners?.materialparamschange?.length || 0;
   setFixtureWeatherOpen(entry.model,.5);setFixtureWeatherOpen(entry.model,1);
   assert.equal(entry.model.children[0].material,own);assert.equal(clones,0,'own-glow gets no second weather copy');
   assert.equal(source.children[0].material._listeners?.materialparamschange?.length || 0,listeners);
   assert.equal(own.userData.fixtureWeatherOpen.value,1);
  }finally{disposeObject(built.group);}
 }
});
await test('room_focus_leaves_CPU_sources_and_pick_shells_untouched',async()=>{
 const {createSelectionFocus}=await import(file('static/twin/selection_focus.js'));
 const {SOURCE_LAYER}=await import(file('static/twin/fixture_models.js'));
 const site=new T.Group(),root=new T.Group();root.add(site);
 const geometry=new T.BoxGeometry(),material=new T.MeshStandardMaterial();
 const groups=geometry.groups;let clones=0,compiles=0;
 material.clone=()=>{clones++;return T.MeshStandardMaterial.prototype.clone.call(material);};
 for(const layer of [30,31]){const mesh=new T.Mesh(geometry,material);mesh.layers.set(layer);site.add(mesh);}
 const focus=createSelectionFocus({compile:()=>{compiles++;},render:()=>{}});
 try{
  await focus.apply(root,{id:'room',building:'b',allowed:[]},0xff0000,0xff00ff,{pieces:new Map(),site});
  for(const mesh of site.children)assert.equal(mesh.material,material,'source/pick material must retain opaque bake ownership');
  assert.equal(geometry.groups,groups,'shared CPU geometry groups are never partitioned');
  assert.equal(clones,0,'no ghost clones');assert.equal(compiles,0,'no proxy warm-up');assert.equal(SOURCE_LAYER,30);
 }finally{focus.dispose();geometry.dispose();material.dispose();}
});
const lodSource=()=>{const source=new T.LOD();for(const distance of [0,15]){const level=model();level.children[1].castShadow=true;source.addLevel(level,distance);}return source;};
const rangePositions=(mesh,range)=>mesh.geometry.attributes.position.array.slice(range.start*3,(range.start+range.count)*3);
const collapsed=values=>values.every((v,i)=>v===values[i%3]);
await test('initial_batch_visibility_ignores_the_temporarily_hidden_owner_and_ancestors',async()=>{
 for(const hideOwner of [false,true]){
  const scene=new T.Scene(),site=new T.Group();scene.add(site);site.visible=hideOwner;
  const built=buildFixtureModels(plan(),{},'high',{load:async()=>model()});site.add(built.group);built.group.visible=!hideOwner;
  await built.ready;
  try{
   site.visible=true;built.group.visible=true;
   for(const mesh of rendered(built.group)){
    assert.equal(mesh.visible,true,'non-LOD batch draws when its owner is revealed');
    assert.ok(!collapsed(rangePositions(mesh,mesh.userData.snapRanges[0])));
   }
  }finally{disposeObject(built.group);}
 }
});
await test('visibility_restore_resyncs_a_batch_rebuilt_while_its_copy_was_hidden',async()=>{
 const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
 const built=buildFixtureModels(plan([fixture,{...fixture,id:'b'}]),{},'high',{load:async()=>model()});await built.ready;
 const scene=new T.Scene();scene.add(built.group);const visibility=createPieceVisibility();
 try{
  visibility.set([fixture.id],[]);visibility.apply(scene);
  const before=[...built.batches.values()][0].root;
  const sibling=built.entries.get('b').model;sibling.removeFromParent();disposeObject(sibling);await Promise.resolve();
  const after=[...built.batches.values()][0].root;assert.notEqual(after,before,'removing a sibling rebuilds the shared batch');
  assert.equal(built.entries.get(fixture.id).model.visible,false);
  visibility.restore(); // No intervening frame/enforce after rebuilding.
  assert.equal(built.entries.get(fixture.id).model.visible,true);
  for(const mesh of rendered(built.group)){
   assert.equal(mesh.visible,true);assert.ok(!collapsed(rangePositions(mesh,mesh.userData.snapRanges[0])),'current batch is restored');
  }
 }finally{visibility.restore();disposeObject(built.group);}
});
await test('adopted_batch_shown_stops_at_new_fixture_models_group_and_unknown_range_is_noop',async()=>{
 const old=buildFixtureModels(plan(),{},'high',{load:async()=>model()});await old.ready;
 const next=buildFixtureModels(plan(),{},'high',{previous:old,load:async()=>model()});await next.ready;
 next.adopt();
 const scene=new T.Scene();scene.add(next.group);next.group.visible=false;
 try{
  const meshes=rendered(next.group);assert.ok(meshes.length);
  for(const mesh of meshes){
   mesh.userData.setRangeVisibility({unknown:true},false);
   mesh.userData.setRangeVisibility(mesh.userData.snapRanges[0],false);
   mesh.userData.setRangeVisibility(mesh.userData.snapRanges[0],true);
   assert.equal(mesh.visible,true,'hidden new fixture-models group must not collapse adopted range');
   assert.ok(!collapsed(rangePositions(mesh,mesh.userData.snapRanges[0])));
  }
 }finally{disposeObject(old.group);disposeObject(next.group);}
});
await test('initial_LOD_buffers_have_no_pending_update_ranges_before_first_upload',async()=>{
 const built=buildFixtureModels(plan([fixture,{...fixture,id:'b'}]),{},'high',{load:async()=>lodSource()});await built.ready;
 try{for(const mesh of rendered(built.group))assert.deepEqual(mesh.geometry.attributes.position.updateRanges,[],
  'the first full buffer upload must not leave build-time ranges for the next LOD switch');
 }finally{disposeObject(built.group);}
});
await test('LOD_initial_batches_only_draw_and_shadow_the_current_level',async()=>{
 const built=buildFixtureModels(plan(),{},'high',{load:async()=>lodSource()});await built.ready;
 try{
  const meshes=rendered(built.group),active=meshes.filter(m=>m.visible);
  assert.equal(active.length,2,'only the current level draws before any renderer LOD update');
  assert.equal(active.filter(m=>m.castShadow).length,1,'only its opaque shade casts the initial shadow');
  assert.ok(active.every(m=>!collapsed(rangePositions(m,m.userData.snapRanges[0]))));
  assert.ok(meshes.filter(m=>!m.visible).every(m=>collapsed(rangePositions(m,m.userData.snapRanges[0]))));
 }finally{disposeObject(built.group);}
});
await test('LOD_sibling_updates_cannot_restore_hidden_copy_and_show_uses_current_LOD',async()=>{
 const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
 const built=buildFixtureModels(plan([fixture,{...fixture,id:'b',at:[80,0,3]}]),{},'high',{load:async()=>lodSource()});await built.ready;
 const visibility=createPieceVisibility(),scene=new T.Scene();scene.add(built.group);scene.updateMatrixWorld(true);
 const [a,b]=copies(built),camera=new T.PerspectiveCamera();
 const moveTo=copy=>{camera.position.copy(copy.getWorldPosition(new T.Vector3()));camera.updateMatrixWorld(true);};
 const hiddenA=()=>{for(const mesh of rendered(built.group))for(const range of mesh.userData.snapRanges.filter(r=>r.fixtureId===fixture.id))
  assert.ok(collapsed(rangePositions(mesh,range)),'hidden A stays collapsed on every level');};
 try{
  moveTo(a);a.update(camera);b.update(camera);
  visibility.set([fixture.id],[]);visibility.apply(built.group);assert.equal(a.visible,false);hiddenA();
  moveTo(b);b.update(camera);hiddenA();a.update(camera);hiddenA();
  assert.equal(a.getCurrentLevel(),1);assert.equal(b.getCurrentLevel(),0);
  visibility.set([],[]);visibility.apply(built.group);
  let shown=0;for(const mesh of rendered(built.group))for(const range of mesh.userData.snapRanges.filter(r=>r.fixtureId===fixture.id))
   if(!collapsed(rangePositions(mesh,range)))shown++;
  assert.equal(shown,2,'restoring A draws its current level immediately, not its old LOD');
  a.visible=false;moveTo(a);a.update(camera);b.update(camera);hiddenA();
  a.visible=true;a.update(camera);
  visibility.set([fixture.id],[]);visibility.apply(built.group);
  a.visible=true;moveTo(b);a.update(camera);b.update(camera);hiddenA(); // Range ownership also holds if another pass reveals the source.
 }finally{visibility.restore();disposeObject(built.group);}
});
await test('LOD_updates_only_visit_and_upload_the_changed_copys_ranges',async()=>{
 const built=buildFixtureModels(plan([fixture,{...fixture,id:'b',at:[80,0,3]}]),{},'high',{load:async()=>lodSource()});await built.ready;
 const scene=new T.Scene();scene.add(built.group);scene.updateMatrixWorld(true);
 const [a,b]=copies(built),camera=new T.PerspectiveCamera();
 const moveTo=copy=>{camera.position.copy(copy.getWorldPosition(new T.Vector3()));camera.updateMatrixWorld(true);};
 try{
  moveTo(a);a.update(camera);b.update(camera);
  let reads=0;for(const level of a.levels){let visible=level.object.visible;Object.defineProperty(level.object,'visible',{
   configurable:true,get:()=>{reads++;return visible;},set:v=>{visible=v;}});}
  for(const mesh of rendered(built.group))mesh.geometry.attributes.position.clearUpdateRanges();
  moveTo(b);b.update(camera);assert.equal(reads,0,'B never scans A LOD bindings');
  for(const mesh of rendered(built.group)){
   const range=mesh.userData.snapRanges.find(r=>r.fixtureId==='b');
   assert.deepEqual(mesh.geometry.attributes.position.updateRanges,[{start:range.start*3,count:range.count*3}]);
  }
 }finally{disposeObject(built.group);}
});
await test('heavy_LOD0_and_animated_assets_keep_the_original_unbatched_path',async()=>{
 for(const [kind,batched] of [['10000',true],['10001',false],['skinned',false],['instanced',false],['morph',false]]){
  const source=new T.Group(),geometry=new T.BufferGeometry(),material=new T.MeshStandardMaterial();
  geometry.setAttribute('position',new T.Float32BufferAttribute(new Float32Array((Number(kind)||12)*9),3));
  if(kind==='morph')geometry.morphAttributes.position=[geometry.attributes.position.clone()];
  const mesh=kind==='skinned'?new T.SkinnedMesh(geometry,material):kind==='instanced'?new T.InstancedMesh(geometry,material,2):new T.Mesh(geometry,material);
  if(kind==='skinned'){mesh.bind(new T.Skeleton([]));}
  if(kind==='10000'||kind==='10001'){
   const lod=new T.LOD();lod.addLevel(mesh,0);lod.addLevel(new T.Mesh(new T.BoxGeometry(),material),15);source.add(lod);
  }else source.add(mesh);
  const built=buildFixtureModels(plan([fixture,{...fixture,id:'b'}]),{},'high',{load:async()=>source});await built.ready;
  try{
   assert.equal(built.batches.size,batched?1:0,kind+' batching eligibility');
   if(!batched)for(const copy of copies(built)){
    const child=copy.children[0],original=child.isLOD?child.levels[0].object:child;
    assert.ok(original.geometry===geometry,'fallback retains source buffer');assert.ok(original.layers.isEnabled(0));
    if(kind==='skinned')assert.ok(original.isSkinnedMesh);if(kind==='instanced')assert.equal(original.count,2);
    if(kind==='morph')assert.equal(original.geometry.morphAttributes.position.length,1);
   }
  }finally{disposeObject(built.group);}
 }
});
await test('selection_bounds_skip_CPU_source_geometry',async()=>{
 const {selectionBoxFor}=await import(file('static/twin/editor/selection_bounds.js'));
 const built=buildFixtureModels(plan(),{},'low',{load:async()=>model()});await built.ready;
 try{
  let visits=0;for(const copy of copies(built))copy.traverse(mesh=>{if(mesh.geometry){mesh.geometry.boundingBox=null;mesh.geometry.computeBoundingBox=()=>{visits++;throw Error('bounds visited proxy');};}});
  built.group.updateMatrixWorld(true);
  assert.ok(selectionBoxFor({yard:built.group,plan:plan(),pieceId:fixture.id,kind:'light_fixture'}));assert.equal(visits,0);
 }finally{disposeObject(built.group);}
});
await test('batch_draw_counts_switch_domains_weather_and_identity',async()=>{
 const counts=[];
 for(const n of [0,1,10]){
  const built=buildFixtureModels(plan(Array.from({length:n},(_,i)=>({...fixture,id:'batch:'+i,at:[i*2,0,3]}))),{},'low',{load:async()=>model()});await built.ready;
  const meshes=rendered(built.group);counts.push(meshes.length);
  console.log('  scene draws',n,meshes.length,'merged bytes',meshes.reduce((n,m)=>n+Object.values(m.geometry.attributes).reduce((n,a)=>n+a.array.byteLength,0),0));
  if(n){assert.equal(meshes.length,2);for(const mesh of meshes){assert.equal(mesh.userData.snapRanges.length,n);assert.equal(mesh.geometry.userData.snapRanges,mesh.userData.snapRanges);}}
  if(n===10){
   const {setFixtureWeatherOpen}=await import(file('static/twin/fixture_models.js'));
   setFixtureWeatherOpen(built.entries.get('batch:0').model,0);setFixtureWeatherOpen(built.entries.get('batch:1').model,1);
   for(const mesh of meshes){const [a,b]=mesh.userData.snapRanges,attr=mesh.geometry.attributes.weatherOpen;
    assert.equal(a.fixtureModel,'batch:0');assert.equal(a.pieceId,'fixture:batch:0');assert.equal(a.fixtureId,'batch:0');assert.ok(a.partKey);
    assert.ok(Array.from(attr.array.slice(a.start,a.start+a.count)).every(x=>x===0));assert.ok(Array.from(attr.array.slice(b.start,b.start+b.count)).every(x=>x===1));
   }
   const {selectionBoxFor}=await import(file('static/twin/editor/selection_bounds.js'));built.group.updateMatrixWorld(true);
   const box=selectionBoxFor({yard:built.group,plan:plan(),pieceId:'batch:0',kind:'light_fixture'});
   assert.equal(box.fixtureId,'batch:0');assert.ok(box.box.getSize(new T.Vector3()).length()<2);
   const ray=new T.Raycaster();ray.layers.set(31);const copy=built.entries.get('batch:0').model;
   const centre=new T.Box3().setFromObject(copy).getCenter(new T.Vector3());ray.set(centre.clone().add(new T.Vector3(0,0,10)),new T.Vector3(0,0,-1));
   const hits=ray.intersectObject(built.group,true);assert.ok(hits.length);assert.equal(hits[0].object.userData.fixtureId,'batch:0');
   const surfaceRay=new T.Raycaster(ray.ray.origin,ray.ray.direction),surfaceHits=surfaceRay.intersectObjects(meshes,false);
   assert.ok(surfaceHits.length);assert.equal(fixtureModelHit(surfaceHits[0]).fixtureId,'batch:0');
   const {modelOccluderMeshes}=await import(file('static/twin/bake/model_occluder_meshes.js'));
   const own='fixture:batch:0',occluders=modelOccluderMeshes(built.group,plan([...built.entries.values()].map(e=>e.fixture)),centre,100,own);
   assert.equal(occluders.filter(m=>m.userData.modelCopyId===own).length,1,'own shade comes from the CPU copy, excluding glow');
   assert.equal(occluders.length,10,'one shade per fixture, without duplicate batch occluders');
   const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js')),visibility=createPieceVisibility();
   const positions=meshes.map(m=>m.geometry.attributes.position.array.slice());visibility.set(['batch:0'],[]);visibility.apply(built.group);
   for(const mesh of meshes){const [a,b]=mesh.userData.snapRanges,attr=mesh.geometry.attributes.position;
    for(let i=a.start+1;i<a.start+a.count;i++)assert.deepEqual(Array.from(attr.array.slice(i*3,i*3+3)),Array.from(attr.array.slice(a.start*3,a.start*3+3)));
    assert.ok(new Set(attr.array.slice(b.start*3,(b.start+b.count)*3)).size>3,'other fixture stays drawn');
   }
   visibility.restore();for(const [i,mesh] of meshes.entries())assert.deepEqual(mesh.geometry.attributes.position.array,positions[i]);
  }
  const geometries=meshes.map(m=>m.geometry);let releases=0;for(const g of geometries)g.addEventListener('dispose',()=>releases++);
  disposeObject(built.group);assert.equal(releases,geometries.length);
 }
 assert.deepEqual(counts,[0,2,2]);
 const p=plan([]);p.light_fixtures=Object.fromEntries(Array.from({length:10},(_,i)=>['light.'+i,[{...fixture,id:'switch:'+i}]]));
 const built=buildFixtureModels(p,{},'low',{load:async()=>model()});await built.ready;
 assert.equal(rendered(built.group).length,11);assert.equal(rendered(built.group).filter(m=>m.material.userData.fixtureModelGlow).length,10);disposeObject(built.group);
 const unlinked=buildFixtureModels({...plan(),light_fixtures:{'':[fixture,{...fixture,id:'unlinked'}]}},{},'low',{load:async()=>model()});await unlinked.ready;
 assert.equal(rendered(unlinked.group).length,3,'unlinked fixtures retain independent glow meshes');disposeObject(unlinked.group);
});
await test('merged_float_attributes_keep_secondary_uvs_manual_matrices_and_shadow_domains',async()=>{
 const source=new T.Group(),material=new T.MeshStandardMaterial();
 for(let i=0;i<2;i++){
  const geometry=new T.BoxGeometry(.2,.3,.1);geometry.setAttribute('uv1',geometry.attributes.uv.clone());
  const mesh=new T.Mesh(geometry,material);mesh.userData.partKey='shade';mesh.castShadow=!!i;
  mesh.matrixAutoUpdate=false;mesh.matrix.makeTranslation(i*3,0,0);source.add(mesh);
 }
 const built=buildFixtureModels(plan([fixture,{...fixture,id:'two',at:[20,0,3]}]),{},'low',{load:async()=>source});await built.ready;
 const meshes=rendered(built.group);assert.equal(meshes.length,2,'shadow domains stay separate even with one material');
 assert.deepEqual(meshes.map(m=>m.castShadow),[false,true]);
 for(const mesh of meshes){assert.equal(mesh.geometry.index,null);assert.ok(mesh.geometry.attributes.uv1.array instanceof Float32Array);assert.equal(mesh.userData.snapRanges.length,2);}
 const boxes=meshes.map(m=>m.geometry.boundingBox);assert.ok(boxes[0].min.distanceTo(boxes[1].min)>2,'manual part transforms are baked');
 disposeObject(built.group);
});
await test('edits_reuse_other_asset_batches_and_late_load_rebuilds_only_its_asset',async()=>{
 const late=new Map(),sources=new Map(),load=async(id,kit,callback)=>{late.set(id,callback);const source=model();sources.set(id,source);return source;};
 const p=plan([fixture,...Array.from({length:9},(_,i)=>({...fixture,id:'same:'+i,at:[10+i,0,2]})),{...fixture,id:'other:1',model:'other',at:[30,0,2]}]);
 const old=buildFixtureModels(p,{},'high',{load});await old.ready;
 const asset=old.entries.get(fixture.id).resource,other=old.entries.get('other:1').resource;
 const otherBatch=old.batches.get(other).root,oldBatch=old.batches.get(asset).root;
 let disposed=0;for(const mesh of rendered(oldBatch))mesh.geometry.addEventListener('dispose',()=>disposed++);
 const changed=structuredClone(p);changed.light_fixtures['light.a'][0].at[0]+=3;
 const start=performance.now(),next=buildFixtureModels(changed,{},'high',{previous:old,load});await next.ready;next.adopt();
 console.log('  move one fixture ms',performance.now()-start);
 assert.equal(next.batches.get(other).root,otherBatch,'unchanged asset batch survives');assert.notEqual(next.batches.get(asset).root,oldBatch);
 disposeObject(old.group);assert.equal(disposed,2);assert.equal(rendered(next.group).length,4);
 const before=next.batches.get(asset).root;late.get('sconce')(model());await Promise.resolve();
 assert.notEqual(next.batches.get(asset).root,before);assert.equal(next.batches.get(other).root,otherBatch);assert.equal(rendered(next.group).length,4);
 const reassigned=structuredClone(changed);reassigned.light_fixtures['light.b']=[reassigned.light_fixtures['light.a'].shift()];
 assert.notEqual(fixtureModelsKey(reassigned),fixtureModelsKey(changed));
 const third=buildFixtureModels(reassigned,{},'high',{previous:next,load});await third.ready;third.adopt();disposeObject(next.group);
 assert.equal(rendered(third.group).length,5,'new switch separates one glow');disposeObject(third.group);
});
await test('LOD_ranges_keep_separate_distances_and_release_observers_across_reuse',async()=>{
 const source=new T.LOD();for(const distance of [0,15])source.addLevel(model(),distance);
 const built=buildFixtureModels(plan([fixture,{...fixture,id:'far',at:[80,0,3]}]),{},'high',{load:async()=>source});await built.ready;
 const scene=new T.Scene();scene.add(built.group);scene.updateMatrixWorld(true);const camera=new T.PerspectiveCamera();
 const [near,far]=copies(built);camera.position.copy(near.getWorldPosition(new T.Vector3()));camera.updateMatrixWorld(true);
 for(const copy of copies(built))copy.update(camera);
 assert.equal(near.getCurrentLevel(),0);assert.equal(far.getCurrentLevel(),1);assert.equal(rendered(built.group).length,4);
 for(const mesh of rendered(built.group))for(const range of mesh.userData.snapRanges){
  const positions=mesh.geometry.attributes.position.array.slice(range.start*3,(range.start+range.count)*3);
  assert.ok(range.fixtureModelBounds.every(Number.isFinite));assert.ok(positions.every(Number.isFinite));
 }
 const p=plan([fixture,{...fixture,id:'far',at:[80,0,3]}]),next=buildFixtureModels(p,{},'high',{previous:built,load:async()=>source});await next.ready;next.adopt();disposeObject(built.group);
 camera.position.copy(far.getWorldPosition(new T.Vector3()));camera.updateMatrixWorld(true);
 for(const copy of copies(next))copy.update(camera);assert.equal(near.getCurrentLevel(),1);assert.equal(far.getCurrentLevel(),0);
 disposeObject(next.group);
});
await test('ten_lit_fixture_copies_share_programs_and_geometries',async()=>{
 const {mountModelLighting}=await import(file('static/twin/bake/model_lighting.js'));
 const {gridLayout}=await import(file('static/twin/bake/grid_layout.js'));
 const {encodeGridChunk}=await import(file('static/twin/bake/grid_chunk.js'));
 const {installStageHaze}=await import(file('static/twin/sky/stage_haze.js'));
 const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
 const renderer={getRenderTarget:()=>null,outputColorSpace:T.SRGBColorSpace,toneMapping:T.ACESFilmicToneMapping,
  state:{buffers:{depth:{getReversed:()=>false}}},shadowMap:{enabled:true,type:T.PCFShadowMap},
  domElement:{parentElement:new EventTarget()}};
 const programs=new WebGLPrograms(renderer,{get:()=>null},{has:()=>false},{precision:'highp'}, {},{numPlanes:0,numIntersection:0});
 const lights=Object.fromEntries(['sun','directional','point','spot','spotLightMap','rectArea','hemi',
  'sunShadowMap','directionalShadowMap','pointShadowMap','spotShadowMap'].map(k=>[k,[]]));
 Object.assign(lights,{numSpotLightShadowsWithMaps:0,numLightProbes:0});
 const key=(mesh,scene)=>programs.getProgramCacheKey(programs.getParameters(mesh.material,lights,[],scene,mesh,[]));
 async function measure(n,asyncCompile=true){
  const source=model();source.children[0].material.map=new T.Texture();
  source.children[0].material.onBeforeCompile=shader=>{shader.fragmentShader+='\n// Library fixture look';};
  source.children[0].material.customProgramCacheKey=()=> 'fixture-library-look';
  for(const mesh of source.children)mesh.geometry.userData.bakeExcluded=true;
  const p=plan(Array.from({length:n},(_,i)=>({...fixture,id:'fixture:'+i,at:[i,0,3]})));
  const built=buildFixtureModels(p,{},'high',{viewing:true,load:async()=>source});await built.ready;
  const originalGlows=rendered(built.group).filter(m=>m.material.userData.fixtureModelGlow).map(m=>m.material);
  const scene=new T.Scene();scene.add(built.group);
  const haze=installStageHaze(scene),weather=installWeatherSurface(scene);
  const prepare=root=>{haze.prepare(root);weather.prepare(root);};prepare(scene);
  const compiled=new Set();
  if(asyncCompile)renderer.compileAsync=async root=>{prepare(root);root.traverse(mesh=>{if(mesh.isMesh)compiled.add(key(mesh,scene));});};
  else delete renderer.compileAsync;
  const layout=gridLayout(p),bytes=await encodeGridChunk({layoutHash:layout.hash,device:'light.a',emitters:1,
   indices:Uint32Array.from({length:layout.count},(_,i)=>i),values:new Uint8Array(layout.count).fill(254)});
  const view={scene,plan:p,renderer3:renderer,render(){}};
  const bridge=mountModelLighting(view,{manifest:{key:'test',lights:{'light.a':{grid:'grid',gridLayout:layout.hash}}},
   layout,fresh:['light.a'],tints:new Map(),lights:[{device:'light.a',absolute:true,at:[0,0,3],range:20}],
   api:async()=>new Response(bytes)});
  try{
   await bridge.update(['light.a']);prepare(scene);
   const meshes=rendered(scene);
   const keys=new Set(meshes.map(mesh=>key(mesh,scene))),geometries=new Set(meshes.map(m=>m.geometry));
   const glows=meshes.filter(m=>m.material.userData.fixtureModelGlow).map(m=>m.material);
   const result={programs:keys.size,geometries:geometries.size,draws:meshes.length,shared:copies(built).every(copy=>
    copy.children.every((mesh,i)=>mesh.geometry===source.children[i].geometry))};
   console.log('  fixture metrics',n,asyncCompile?'async':'sync',JSON.stringify(result));
   assert.equal(bridge.stats().bricks,n,'all parts of one fixture share one world-space brick');
   const shaders=meshes.map(mesh=>{
    const shader={uniforms:{},vertexShader:'#include <project_vertex>',fragmentShader:'#include <lights_fragment_end>'};
    mesh.material.onBeforeCompile(shader,renderer);return shader;
   });
   for(const [j,mesh] of meshes.entries()){
    assert.equal(shaders[j].uniforms.mvCopy.value,0,'merged models use vertex bricks without a copy override');
    for(const [i,r] of mesh.userData.snapRanges.entries()){
     const values=mesh.geometry.attributes.mvBrick.array.slice(r.start,r.start+r.count);
     assert.ok(values.every(x=>x===i+1),'each fixture retains its own brick');
    }
   }
   assert.equal(new Set(glows).size,1,'one entity shares its glow material');
   originalGlows[0].emissive.set('#ff0000');originalGlows[0].emissiveIntensity=3;
   assert.equal(glows[0].emissiveIntensity,3);assert.equal(glows[0].emissive.getHexString(),'ff0000');
   for(let i=0;i<3;i++){bridge.rebuild();await bridge.warm();prepare(scene);}
   assert.deepEqual(new Set(meshes.map(mesh=>key(mesh,scene))),keys,'rebuilds keep program identity');
   source.children[1].material.color.set('#123456');
   source.children[1].material.dispatchEvent({type:'materialparamschange'});await bridge.warm();prepare(scene);
   for(const mesh of meshes.filter(m=>!m.material.userData.fixtureModelGlow))assert.equal(mesh.material.color.getHexString(),'123456');
   assert.deepEqual(new Set(meshes.map(mesh=>key(mesh,scene))),keys,'shared finish refresh keeps program identity');
   if(asyncCompile)assert.deepEqual(compiled,keys,'detached warm-ups use the same programs as the drawn copies');
   bridge.stop();
   for(const mesh of meshes)assert.ok(mesh.geometry.attributes.mvBrick.array.every(x=>x===0),'stop clears vertex indices');
   assert.equal(meshes.find(m=>m.material.userData.fixtureModelGlow).material,originalGlows[0],'stop restores the live owner');
   return result;
  }finally{bridge.stop();weather.dispose();haze.dispose();disposeObject(built.group);}
 }
 for(const asyncCompile of [true,false]){
  const one=await measure(1,asyncCompile),ten=await measure(10,asyncCompile);
  assert.deepEqual(ten,one,'ten copies cost the programs and geometries of one copy');
  assert.ok(ten.shared,'lit copies still use the source BufferGeometry');
 }
});
await test('buildTwin_weather_keeps_ten_two_part_fixtures_on_source_geometry',async()=>{
 const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
 const {mountModelLighting}=await import(file('static/twin/bake/model_lighting.js'));
 const {gridLayout}=await import(file('static/twin/bake/grid_layout.js'));
 const {encodeGridChunk}=await import(file('static/twin/bake/grid_chunk.js'));
 const {writeWeatherOpen,createSkyCover}=await import(file('static/twin/sky/sky_cover.js'));
 const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
 const original=GLTFLoader.prototype.loadAsync,fetchBefore=globalThis.fetch;
 window.location={href:'http://test/house/twin'};globalThis.fetch=async()=>({ok:false,status:404});
 GLTFLoader.prototype.loadAsync=async()=>({scene:model()});
 const kit={materials:{},manifest:{'weather-sconce':{model:'model.gltf',files:{'model.gltf':true}}}};
 try{for(const asyncCompile of [false,true]){
  const p=plan(Array.from({length:10},(_,i)=>({...fixture,model:'weather-sconce',id:'weather:'+i,at:[i?30+i:5,5,2],offset_ft:0,rotation_deg:0})));
  p.buildings=[{id:'cover',position:[0,0],levels:[{id:'L1',elevation:0,ceiling:10,outline:[[0,0],[10,0],[10,10],[0,10]]}],
   walls:[],rooms:[],roof:{sections:[{id:'r',kind:'gable',rect:[0,0,10,10],plate:10,pitch:4,overhang:0,ridge:'x'}]}}];
  const twin=buildTwin(p,kit,'low',{viewing:true});await twin.ready;
  const roots=copies(twin.fixtureModels),meshes=rendered(twin.fixtureModels.group);
  const source=twin.fixtureModels.entries.values().next().value.resource.current.source;
  const sourceGeometries=new Set();source.traverse(o=>{if(o.isMesh)sourceGeometries.add(o.geometry);});
  const geometryCount=()=>new Set(meshes.map(m=>m.geometry)).size;
  console.log('  buildTwin fixture geometries',asyncCompile?'async':'CPU',geometryCount(),'source',sourceGeometries.size);
  let sourceReleases=0;for(const g of sourceGeometries)g.addEventListener('dispose',()=>sourceReleases++);
  assert.equal(meshes.length,2);assert.equal(sourceGeometries.size,2);
  assert.equal(geometryCount(),sourceGeometries.size,'weather pass retains two merged buffers');
  for(const mesh of meshes){assert.ok(!sourceGeometries.has(mesh.geometry));assert.ok(mesh.geometry.attributes.weatherOpen);}
   for(const root of roots)for(const [i,mesh] of root.children.entries())assert.equal(mesh.geometry,[...sourceGeometries][i],'CPU copies retain source buffers');
  const exposure=r=>meshes.map(mesh=>{const range=mesh.userData.snapRanges.find(s=>s.fixtureModel===r.userData.fixtureModel);return mesh.geometry.attributes.weatherOpen.getX(range.start);});
  assert.deepEqual(exposure(roots[0]),[0,0]);assert.deepEqual(exposure(roots[1]),[1,1]);
  const scene=new T.Scene();scene.add(twin.root);const weather=installWeatherSurface(scene);weather.prepare(scene);
  const layout=gridLayout(p),bytes=await encodeGridChunk({layoutHash:layout.hash,device:'light.a',emitters:1,
   indices:Uint32Array.from({length:layout.count},(_,i)=>i),values:new Uint8Array(layout.count).fill(254)});
  const renderer={domElement:{parentElement:new EventTarget()}};
  if(asyncCompile)renderer.compileAsync=async root=>weather.prepare(root);
  const view={scene,plan:p,renderer3:renderer,render(){}};
  const bridge=mountModelLighting(view,{manifest:{key:'weather',lights:{'light.a':{grid:'grid',gridLayout:layout.hash}}},layout,
   fresh:['light.a'],tints:new Map(),lights:[{device:'light.a',absolute:true,at:[0,0,3],range:20}],api:async()=>new Response(bytes)});
  try{
   await bridge.update(['light.a']);await bridge.warm();weather.prepare(scene);
   assert.equal(bridge.stats().bricks,10,'every real fixture copy receives model lighting');
   assert.equal(geometryCount(),2,'model lighting retains the merged buffers');
   const shaders=meshes.map(m=>{const shader={uniforms:{},vertexShader:'#include <project_vertex>\n#include <worldpos_vertex>',fragmentShader:'#include <lights_fragment_end>'};
    m.material.onBeforeCompile(shader,renderer);return shader;});
   for(const [i,mesh] of meshes.entries()){
     assert.equal(shaders[i].uniforms.weatherCopyOpen.value,-1,'weather reads the vertex attribute');
     assert.equal(shaders[i].uniforms.mvCopy.value,0);
     assert.ok(shaders[i].vertexShader.includes('weatherCopyOpen>=0.0?weatherCopyOpen:weatherOpen'));
    }
    assert.deepEqual(exposure(roots[0]),[0,0]);assert.deepEqual(exposure(roots[1]),[1,1]);
   const sourceMaterials=[];source.traverse(o=>{if(o.isMesh)sourceMaterials.push(o.material);});
   sourceMaterials[1].color.set('#123456');sourceMaterials[1].dispatchEvent({type:'materialparamschange'});
   await bridge.warm();weather.prepare(scene);
   for(const r of roots)assert.equal(r.children[1].material.color.getHexString(),'123456','weather and lighting clones follow Library refresh');
   const glowOwner=rendered(twin.fixtureModels.group).find(m=>m.material.userData.fixtureModelGlow).material;
   glowOwner.emissiveIntensity=3;assert.equal(meshes.find(m=>m.material.userData.fixtureModelGlow).material.emissiveIntensity,3);
   const before=meshes.map(m=>m.material),keys=before.map(m=>m.customProgramCacheKey());
   // A moved fixture resamples once at its new centre and writes only its
   // vertex ranges, without relinking any installed material.
   roots[0].position.x+=30;writeWeatherOpen(twin.root,twin.skyCover);weather.prepare(scene);
   assert.deepEqual(exposure(roots[0]),[1,1]);assert.deepEqual(meshes.map(m=>m.material),before);
   assert.deepEqual(meshes.map(m=>m.material.customProgramCacheKey()),keys);
   const slab=createSkyCover(p,new Map([['cover',{coverPositions:[],slabPositions:[20,-10,9,60,-10,9,20,20,9]}]]));
   writeWeatherOpen(twin.root,slab);assert.deepEqual(exposure(roots[1]),[0,0],'slab cover uses the same scalar sampling rule');
   writeWeatherOpen(twin.root,twin.skyCover);assert.deepEqual(exposure(roots[1]),[1,1]);
   assert.equal(geometryCount(),2);
  }finally{
   bridge.stop();
   const released=new Map(meshes.map(m=>[m.material,0]));
   for(const m of released.keys())m.addEventListener('dispose',()=>released.set(m,released.get(m)+1));
   assert.equal(sourceReleases,0);weather.dispose();disposeObject(twin.root);
   assert.equal(sourceReleases,2,'source buffers released once after all ten copies');
   assert.ok([...released.values()].every(n=>n===1),'all rendered batch materials released once');
  }
 }}finally{GLTFLoader.prototype.loadAsync=original;globalThis.fetch=fetchBefore;}
});
await test('removal_and_rebuild_release_pass_clones_but_keep_source_for_siblings',async()=>{
 const source=model(),p=plan([fixture,{...fixture,id:'fixture:b',at:[...fixture.at]}]);let sourceDisposed=0,cloneDisposed=0;
 source.traverse(o=>{o.geometry?.addEventListener('dispose',()=>sourceDisposed++);o.material?.addEventListener('dispose',()=>sourceDisposed++);});
 const load=async()=>source,old=buildFixtureModels(p,{},'low',{load});await old.ready;
 const a=old.entries.get(fixture.id).model,b=old.entries.get('fixture:b').model;
 const replace=root=>{const g=root.children[0].geometry.clone(),m=root.children[1].material.clone();
  g.addEventListener('dispose',()=>cloneDisposed++);m.addEventListener('dispose',()=>cloneDisposed++);
  root.children[0].geometry=g;root.children[1].material=[m,m];};
 replace(a);const changed=structuredClone(p);changed.light_fixtures['light.a'][0].at[0]++;
 const next=buildFixtureModels(changed,{},'low',{previous:old,load});await next.ready;next.adopt();
 disposeObject(old.group);assert.equal(cloneDisposed,2,'rebuild disposes both pass clones');assert.equal(sourceDisposed,0,'rebuild keeps source');
 replace(b);b.removeFromParent();disposeObject(b);disposeObject(b);
 assert.equal(cloneDisposed,4,'removal disposes both pass clones');assert.equal(sourceDisposed,0,'remaining replacement copy owns the source');
 disposeObject(next.group);assert.equal(sourceDisposed,4,'each source resource released once at last copy');
});
await test('CPU_fixture_binding_rebinds_disposal_replacement_and_copy_index',async()=>{
 const {mountModelLighting}=await import(file('static/twin/bake/model_lighting.js'));
 const {gridLayout}=await import(file('static/twin/bake/grid_layout.js'));
 const {encodeGridChunk}=await import(file('static/twin/bake/grid_chunk.js'));
 const source=model();source.remove(source.children[0]);const backing=source.children[0].material;
 source.children[0].material=[backing,backing];source.children[0].geometry.userData.bakeExcluded=true;
 const p=plan([{...fixture,model_frame:{...frame,glow:[]}}]),built=buildFixtureModels(p,{},'low',{load:async()=>source});await built.ready;
 const scene=new T.Scene();scene.add(built.group);const owner=new T.Group();owner.userData.fixtureModel='legacy';scene.add(owner);
  const mesh=source.children[0].clone();mesh.layers.set(0);owner.add(mesh);const original=mesh.material;
 const layout=gridLayout(p),bytes=await encodeGridChunk({layoutHash:layout.hash,device:'light.a',emitters:1,
  indices:Uint32Array.from({length:layout.count},(_,i)=>i),values:new Uint8Array(layout.count).fill(254)});
 let prepared=0;const rejected=[];const onRejection=e=>rejected.push(e);process.on('unhandledRejection',onRejection);
 let rejectReady;backing.userData.ready=new Promise((resolve,reject)=>rejectReady=reject);
 const rendererHost=new EventTarget();
 const bridge=mountModelLighting({scene,plan:p,renderer3:{domElement:{parentElement:rendererHost}},render(){},
  prepareViewingMaterial:(from,to)=>{assert.equal(from,backing);prepared++;to.userData.prepared=true;}},
  {manifest:{key:'cpu',lights:{'light.a':{grid:'grid',gridLayout:layout.hash}}},layout,fresh:['light.a'],tints:new Map(),
   lights:[{device:'light.a',absolute:true,at:[0,0,3],range:20}],api:async()=>new Response(bytes)});
 try{
  await bridge.update(['light.a']);rejectReady(new Error('expected asset failure'));assert.equal(prepared,1);assert.equal(mesh.material[0],mesh.material[1]);
  const first=mesh.material[0];assert.ok(first.userData.prepared);first.dispose();assert.equal(mesh.material,original);
  bridge.rebuild();await bridge.warm();assert.notEqual(mesh.material[0],first,'external disposal rebinds');assert.equal(prepared,2);
  const second=mesh.material[0];mesh.material=original;bridge.rebuild();await bridge.warm();assert.notEqual(mesh.material[0],second,'external replacement rebinds');
  assert.equal(prepared,3);
  const third=mesh.material[0],owner=new T.Group();owner.userData.fixtureModel='new-owner';
  scene.add(owner);owner.add(mesh);rendererHost.dispatchEvent(new Event('twinrebuilt'));await bridge.update(['light.a']);assert.notEqual(mesh.material[0],third,'changed copy index rebinds');assert.equal(prepared,4);
  await new Promise(resolve=>setTimeout(resolve,0));assert.deepEqual(rejected,[]);
 }finally{bridge.stop();delete backing.userData.ready;process.removeListener('unhandledRejection',onRejection);disposeObject(built.group);}
 assert.equal(backing._listeners?.materialparamschange?.length||0,0);
});
await test('mount_lands_on_lifted_fixture_and_glow_is_owned_per_copy',async()=>{
 const source=model(),calls=[],p=plan([fixture,{...fixture,id:'fixture:b',at:[10,6,7]}]);
 source.children[0].material.onBeforeCompile=shader=>{shader.fragmentShader+='library-look';};
 source.children[0].material.customProgramCacheKey=()=> 'library-look';
 const built=buildFixtureModels(p,{materials:{}},'medium',{viewing:true,load:async(...args)=>{calls.push(args);return source;}});
 await built.ready;assert.equal(calls.length,1);assert.equal(calls[0][3].tier,'medium');assert.equal(calls[0][3].editor,false);
 const parent=new T.Group();parent.scale.setScalar(FT);parent.add(built.group);parent.updateMatrixWorld(true);
 assert.equal(copies(built).length,2);
 const [a,b]=copies(built);
 assert.equal(a.userData.fixtureModel,fixture.id);assert.equal(a.name,'fixture-model:'+fixture.id);
 const mount=a.localToWorld(copyPoint(frame,frame.anchors[0].at));
 assert.ok(mount.distanceTo(lotToWorld(resolveFixture(fixture,p).at))<1e-8);
 const glass=a.children[0].material,shade=a.children[1].material;
 assert.equal(glass.userData.fixtureModelGlow,fixture.id);assert.equal(glass.emissiveIntensity,0);
 assert.equal(shade.userData.fixtureModelGlow,undefined);assert.notEqual(glass,b.children[0].material);
 assert.equal(glass.onBeforeCompile,source.children[0].material.onBeforeCompile);assert.equal(glass.customProgramCacheKey(),'library-look');
 assert.equal(source.children[0].material.userData.fixtureModelGlow,undefined);
 mergeStatic(parent);assert.equal(a.children[0].material,glass,'batching preserves the fixture');
});
await test('missing_frame_draws_default_mount_and_pending_load_is_awaited',async()=>{
 let finish;const p=plan([{...fixture,model_frame:null,mount_normal:[0,0,1],rotation_deg:0}]);
 const built=buildFixtureModels(p,{},'low',{load:()=>new Promise(r=>finish=r)});
 let ready=false;built.ready.then(()=>ready=true);await Promise.resolve();assert.equal(ready,false);
 finish(model());await built.ready;
 const root=built.group.children[0],expected=lotToWorld(resolveFixture(p.light_fixtures['light.a'][0],p).at);
 assert.ok(root.position.distanceTo(expected)<1e-8);assert.ok(root.quaternion.angleTo(new T.Quaternion())<1e-8);
});
await test('unlit_import_part_gets_an_emissive_material',async()=>{
 const source=model(),mesh=source.children[0];mesh.material=new T.MeshBasicMaterial({color:'#aabbcc',transparent:true,depthWrite:false,depthTest:false});
 const built=buildFixtureModels(plan(),{},'low',{load:async()=>source});await built.ready;
 const material=built.group.children[0].children[0].material;
 assert.ok(material.isMeshStandardMaterial);assert.equal(material.emissiveIntensity,0);
 assert.equal(material.userData.fixtureModelGlow,fixture.id);assert.equal(material.color.getHexString(),'aabbcc');
 assert.equal(material.depthWrite,false);assert.equal(material.depthTest,false);
});
await test('copies_share_buffers_dark_materials_and_all_textures_until_last_release',async()=>{
 const source=model(),texture=new T.Texture(),counts={geometry:0,texture:0,dark:0,glow:0};
 for(const mesh of source.children){mesh.material.map=texture;mesh.geometry.addEventListener('dispose',()=>counts.geometry++);}
 texture.addEventListener('dispose',()=>counts.texture++);
 source.children[1].material.addEventListener('dispose',()=>counts.dark++);
 const built=buildFixtureModels(plan([fixture,{...fixture,id:'fixture:b'}]),{},'low',{load:async()=>source});await built.ready;
 const [a,b]=copies(built);
 for(let i=0;i<2;i++){
  assert.equal(a.children[i].geometry,b.children[i].geometry);assert.equal(a.children[i].geometry,source.children[i].geometry);
  assert.equal(a.children[i].material.map,texture);assert.equal(b.children[i].material.map,texture);
 }
 assert.equal(a.children[1].material,b.children[1].material);assert.equal(a.children[1].material,source.children[1].material);
 assert.notEqual(a.children[0].material,b.children[0].material);
 a.children[0].material.addEventListener('dispose',()=>counts.glow++);
 assert.deepEqual(counts,{geometry:0,texture:0,dark:0,glow:0});
 a.removeFromParent();disposeObject(a);
 assert.deepEqual(counts,{geometry:0,texture:0,dark:0,glow:1});
 assert.equal(b.children[1].material.map,texture);
 disposeObject(built.group);
 assert.deepEqual(counts,{geometry:2,texture:1,dark:1,glow:1});
});
await test('household_ready_and_refresh_follow_shared_backing_without_cloned_ownership',async()=>{
 const source=model(),shared=source.children[0].material,originalLoad=T.TextureLoader.prototype.load;
 source.children[1].material=shared;
 let finishTexture;
 T.TextureLoader.prototype.load=function(url,done){finishTexture=()=>done(new T.Texture({width:2,height:2}));return new T.Texture();};
 try{
  const ref={id:'test-fixture-household'},entry={revision:1,params:{},maps:{base_color:'materials/fixture-test/base.png'}};
  applyMaterialParams(shared,entry,ref,'fixture','low');
  const built=buildFixtureModels(plan([fixture,{...fixture,id:'fixture:b'}]),{},'low',{load:async()=>source});
  for(let i=0;i<4;i++)await Promise.resolve();
  const glows=copies(built).map(o=>o.children[0].material);
  const forbidden=['releaseMaterialParams','materialId','materialRevision','materialRef','materialKey','ready'];
  for(const glow of glows){assert.equal(glow.map,null);for(const key of forbidden)assert.ok(!Object.hasOwn(glow.userData,key),key);}
  finishTexture();await built.ready;
  assert.ok(shared.map);for(const glow of glows)assert.equal(glow.map,shared.map);
  let disposed=0;shared.addEventListener('dispose',()=>disposed++);shared.map.addEventListener('dispose',()=>disposed++);
  // This is the view refresh loop: only backing materials may carry materialId.
  for(const material of new Set([...built.entries.values()].flatMap(e=>[...e.materials])))if(material.userData.materialId)
   applyMaterialParams(material,{revision:2,params:{tint:'#123456'},maps:entry.maps},ref,'fixture','low');
  await shared.userData.ready;
  for(const glow of glows){assert.equal(glow.map,shared.map);assert.equal(glow.color.getHexString(),'123456');
   for(const key of forbidden)assert.ok(!Object.hasOwn(glow.userData,key),key);}
  assert.equal(disposed,1,'only the backing revision releases its old texture');
  const a=built.group.children[0],glow=a.children[0].material;
  a.removeFromParent();disposeObject(a,{keepMaterials:new Set([shared])});
  assert.equal(disposed,1,'removal cannot release the backing texture or material');
  assert.ok(!shared._listeners?.materialparamschange?.length || shared._listeners.materialparamschange.length===2,'removed glow unsubscribes');
  const color=glow.color.getHexString();shared.color.set('#abcdef');shared.dispatchEvent({type:'materialparamschange'});
  assert.equal(glow.color.getHexString(),color,'disposed glow stays detached');
  disposeObject(built.group,{keepMaterials:new Set([shared])});assert.equal(disposed,1);
 }finally{T.TextureLoader.prototype.load=originalLoad;}
});
await test('late_redraw_clears_stale_material_keys',async()=>{
 let late;const cache=new Map(),source=model();
 const built=buildFixtureModels(plan(),{},'low',{materials:cache,load:async(a,k,onLate)=>{late=onLate;return source;}});await built.ready;
 assert.ok(cache.has('fixture-model:'+fixture.id+':1'));
 const smaller=model();smaller.remove(smaller.children[1]);late(smaller);
 const cached=[...cache].filter(([key])=>key.startsWith('fixture-model:'+fixture.id+':'));
 const entry=built.entries.get(fixture.id);
 assert.equal(cached.length,entry.materials.size);assert.ok(cached.every(([,m])=>entry.materials.has(m)));
});
await test('glow_follows_late_ready_even_without_a_change_event',async()=>{
 const source=model(),shared=source.children[0].material,texture=new T.Texture();let finish;
 shared.userData.ready=new Promise(resolve=>finish=()=>{shared.map=texture;resolve();});
 const built=buildFixtureModels(plan(),{},'low',{load:async()=>source});
 for(let i=0;i<4;i++)await Promise.resolve();
 const glow=built.group.children[0].children[0].material;
 assert.equal(glow.map,null);finish();await built.ready;assert.equal(glow.map,texture);
 disposeObject(built.group);
});
await test('rebuild_and_removal_keep_shared_asset_resources_and_cached_household_materials',async()=>{
 const source=model(),shared=source.children[1].material,texture=new T.Texture();shared.map=texture;source.children[0].material.map=texture;
 shared.userData.materialId='household-test';let releases=0;
 shared.addEventListener('dispose',()=>releases++);texture.addEventListener('dispose',()=>releases++);
 const cache=new Map([['household',shared]]),p=plan([fixture,{...fixture,id:'fixture:b'}]);let loads=0;
 const load=async()=>{loads++;return source;};
 const old=buildFixtureModels(p,{},'low',{materials:cache,load});await old.ready;
 const changed=structuredClone(p);changed.light_fixtures['light.a'][0].at[0]++;
 const next=buildFixtureModels(changed,{},'low',{previous:old,load});await next.ready;next.adopt();
 assert.equal(loads,1);const [a,b]=[...next.entries.values()].map(e=>e.model);
 assert.equal(a.children[1].material,b.children[1].material);assert.equal(a.children[1].geometry,b.children[1].geometry);
 disposeObject(old.group,{keepMaterials:new Set([...next.entries.values()].flatMap(e=>[...e.materials]))});
 assert.equal(releases,0);
 disposeObject(next.group);assert.equal(releases,0,'scene cache still owns the Library material and texture');
});
await test('only_changed_fixture_rebuilds_and_no_model_keys_stay_empty',async()=>{
 const p=plan([fixture,{...fixture,id:'fixture:b'}]),load=async()=>model();
 const old=buildFixtureModels(p,{},'low',{load});await old.ready;
 for(const [field,value] of Object.entries({model:'other',at:[1,2,3],mount_normal:[0,0,1],rotation_deg:45,offset_ft:1,model_frame:{...frame,glow:[]}})){
  const changed=structuredClone(p);changed.light_fixtures['light.a'][0][field]=value;
  assert.notEqual(fixtureModelsKey(changed),fixtureModelsKey(p),field);
  const next=buildFixtureModels(changed,{},'low',{previous:old,load});await next.ready;
  assert.notEqual(next.entries.get(fixture.id).model,old.entries.get(fixture.id).model,field);
  assert.equal(next.entries.get('fixture:b').model,old.entries.get('fixture:b').model,field);
  assert.equal(copies(next).filter(m=>m.parent===next.group).length,1,'retained copy stays in old scene until adoption');
 }
 assert.equal(fixtureModelsKey(plan([])),fixtureModelsKey({buildings:[],site:{}}));
});
await test('failed_load_retries_and_late_copy_tracks_its_adopted_owner',async()=>{
 let late,failures=0;
 const load=async(asset,kit,onLate,opts)=>{late=onLate;opts.onFailure();return null;};
 const old=buildFixtureModels(plan(),{},'low',{load,onFailure:()=>failures++});await old.ready;
 assert.equal(old.group.children.length,0);assert.equal(failures,1);
 const retry=buildFixtureModels(plan(),{},'low',{previous:old,load});await retry.ready;
 assert.notEqual(retry.entries.get(fixture.id),old.entries.get(fixture.id));
 late(model());assert.equal(copies(retry).length,1);
 const next=buildFixtureModels(plan(),{},'low',{previous:retry,load});await next.ready;next.adopt();
 retry.group.userData.disposed=true;late(model());
 assert.equal(copies(next).length,1);assert.equal(copies(retry).filter(m=>m.parent===retry.group).length,0);
 assert.equal(next.group.children[0].children[0].material.userData.fixtureModelGlow,fixture.id);
});
await test('buildTwin_waits_and_adds_fixture_models_to_site',async()=>{
 const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
 const original=GLTFLoader.prototype.loadAsync,fetchBefore=globalThis.fetch;
 window.location={href:'http://test/house/twin'};
 globalThis.fetch=async()=>({ok:false,status:404});
 let loads=0;GLTFLoader.prototype.loadAsync=async()=>{loads++;return {scene:model()};};
 try{
  const kit={materials:{},manifest:{sconce:{model:'model.gltf',files:{'model.gltf':true}}}};
  const first=buildTwin(plan(),kit,'low');await first.ready;
  assert.equal(loads,1);const drawn=[];first.groups.site.traverse(o=>{if(o.userData.fixtureModel)drawn.push(o);});assert.equal(drawn.length,1);
  const next=buildTwin(plan(),kit,'low',{previous:first});await next.ready;next.adoptBuildings();
  const retained=[];next.groups.site.traverse(o=>{if(o.userData.fixtureModel)retained.push(o);});assert.equal(retained[0],drawn[0]);
 }finally{GLTFLoader.prototype.loadAsync=original;globalThis.fetch=fetchBefore;}
});
await test('late_load_after_dispose_releases_new_library_material',async()=>{
 const cache=new Map(),existing=new T.MeshStandardMaterial();
 existing.userData.materialId='shared-brass';cache.set('shared',existing);
 let existingDisposed=0,freshDisposed=0,finishLoad,fresh;
 existing.addEventListener('dispose',()=>existingDisposed++);
 const kit={materials:{},manifest:{late_mat:{kind:'material',color:'#ccbbaa'}}};
 const load=(_asset,modelKit)=>new Promise(resolve=>{finishLoad=()=>{
  fresh=modelKit.modelMaterial('late_mat');
  fresh.addEventListener('dispose',()=>freshDisposed++);
  const root=new T.Group();
  root.add(new T.Mesh(new T.BoxGeometry(.2,.2,.2),fresh));
  root.add(new T.Mesh(new T.BoxGeometry(.2,.2,.2),existing));
  resolve(root);
 };});
 const built=buildFixtureModels(plan(),kit,'low',{materials:cache,load});
 await Promise.resolve();
 disposeObject(built.group,{keepMaterials:new Set([existing])});
 assert.equal(built.group.userData.disposed,true);
 finishLoad();
 await built.ready;
 assert.equal(freshDisposed,1,'late Library material created after dispose is released');
 assert.equal(existingDisposed,0,'pre-existing shared material stays alive');
 assert.equal([...cache.values()].includes(fresh),false,'late material removed from disposed cache');
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
