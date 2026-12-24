"""Authoritative settle and deferred-yard runtime proof; no browser or WebGL."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_building_reuse_js import DRIVER as BUILDING_DRIVER

ROOT = Path(__file__).resolve().parents[1]
# Use the building-reuse rig, real generator, real yard and mounted view. Only
# observe generation/bake entry and optionally hold the yard's async completion.
PREFIX = BUILDING_DRIVER.split("await test(", 1)[0]
PREFIX = PREFIX.replace("return next(spec, ctx);", """
  if (spec === './twin_yard.js') return {url:data(`
    export * from '${file('static/twin/twin_yard.js')}';
    import {buildYard as build} from '${file('static/twin/twin_yard.js')}';
    export async function buildYard(...args) {
      const gate=globalThis.yardGate;globalThis.yardCalls++;
      if(gate) await gate;
      return build(...args);
    }`),shortCircuit:true};
  return next(spec, ctx);""")
PREFIX = PREFIX.replace("return url.startsWith('file:')", """
  if (url.endsWith('/twin_generator.js') || url.endsWith('/twin_view.js')) {
    const loaded=next(url,{...ctx,format:'module'});
    let source=String(loaded.source);
    source=source.replace(/(function\\* generateTwinSteps\\([^\\n]+\\{)\\r?\\n/, '$1\\n if(openingWalls)globalThis.openingPatches=(globalThis.openingPatches||0)+1;else globalThis.generations++;\\n');
    source=source.replace('function startBake() {', 'function startBake() { globalThis.bakeStarts++;');
    source=source.replace('next.editableLevel = null;', 'next.editableLevel = null; globalThis.lastTwin = next;');
    return {...loaded,format:'module',source};
  }
  return url.startsWith('file:')""")
DRIVER = PREFIX + r"""
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
const yard=v=>v.scene.getObjectByName('yard');
const hosts=new WeakMap();
const reset=()=>{globalThis.generations=0;globalThis.openingPatches=0;globalThis.bakeStarts=0;globalThis.yardCalls=0;};
async function mount(plan=fixture(),editable='a:L1'){
 reset();location.search='?test=1';const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);
 const v=await mountTwin(host,{plan,kit,tier:'low',bake:false});
 hosts.set(v,host);
 await v.setEditableLevel(editable);reset();return v;
}
const split=p=>{
 const b=p.buildings[0],old=b.walls.find(w=>w.id==='w1');
 b.walls=b.walls.filter(w=>w!==old);
 b.walls.push({...old,id:'w1a',to:[12,3]},{...old,id:'w1b',from:[12,3]});
};
const effect=()=>({id:'test-fountain',type:'fountain',shape:'point',ref:'ground',at:[20,20,0]});
await test('model_fixture_move_replaces_only_its_copy_and_reuses_buildings',async()=>{
 const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
 const original=GLTFLoader.prototype.loadAsync,fetchBefore=globalThis.fetch;
 const asset='test-settle-lamp';kit.manifest[asset]={model:'model.gltf',files:{'model.gltf':true}};
 window.location={href:'http://test/house/twin'};globalThis.fetch=async url=>String(url).endsWith('api/house/twin/plants')
  ?new Response(JSON.stringify({revision:0,species:{}})):({ok:false,status:404});
 GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial()))});
 let v;
 try{
  const p=fixture();p.light_fixtures={'light.a':[
   {id:'fixture:a',shape:'model',model:asset,at:[20,20,2],ref:'absolute',model_frame:null},
   {id:'fixture:b',shape:'model',model:asset,at:[24,20,2],ref:'absolute',model_frame:null}]};
  v=await mount(p);const a=v.scene.getObjectByName('fixture-model:fixture:a'),b=v.scene.getObjectByName('fixture-model:fixture:b');
  let disposed=0;b.traverse(o=>{o.geometry?.addEventListener('dispose',()=>disposed++);o.material?.addEventListener('dispose',()=>disposed++);});
  const next=structuredClone(v.plan);next.light_fixtures['light.a'][0].at[0]++;
  assert.equal((await v.settle(next)).path,'rebuild');assert.equal(generations,0);
  assert.notEqual(v.scene.getObjectByName(a.name),a);assert.equal(v.scene.getObjectByName(b.name),b);
  assert.equal(disposed,0,'retained copy resources survive release of the old twin');
  assert.deepEqual(lastTwin.buildingsRebuilt,[]);
 }finally{v?.dispose();delete kit.manifest[asset];GLTFLoader.prototype.loadAsync=original;globalThis.fetch=fetchBefore;}
});
await test('applyLights_preserves_model_glow_named_fixture_on_clock_and_mode_changes',async()=>{
 const v=await mount();try{
  const glow=new T.MeshStandardMaterial({name:'fixture',emissiveIntensity:1.7});glow.userData.fixtureModelGlow='fixture:test';
  const plain=new T.MeshStandardMaterial({name:'fixture',emissiveIntensity:1.7});
  v.groups.site.add(new T.Mesh(new T.BoxGeometry(),glow),new T.Mesh(new T.BoxGeometry(),plain));
  v.setLiveLamps(true);assert.equal(glow.emissiveIntensity,1.7);assert.equal(plain.emissiveIntensity,0);
  v.setClock('2026-12-01T05:00:00Z');assert.equal(glow.emissiveIntensity,1.7);
  glow.emissiveIntensity=0;v.setLiveLamps(false);v.setTime('night');
  assert.equal(glow.emissiveIntensity,0);assert.equal(plain.emissiveIntensity,2);
 }finally{v.dispose();}
});
await test('opening_model_change_rebuilds_only_its_building',async()=>{
 const v=await mount();try{
  const other=v.groups.levels['b:L1'],p=structuredClone(v.plan);
  p.buildings[0].openings[0].model='test-door-model';
  const result=await v.settle(p);
  assert.equal(result.path,'rebuild');assert.equal(generations,1);
  assert.deepEqual(lastTwin.buildingsRebuilt,['a']);assert.equal(v.groups.levels['b:L1'],other);
  assert.ok(lastTwin.buildings.get('a').key.includes('test-door-model'));
 }finally{v.dispose();}
});
await test('item_asset_change_rebuilds_only_its_building',async()=>{
 const p=fixture();p.buildings[0].items=[{id:'chair',asset:'test-chair',host:{floor:'room',u:.5,v:.5}}];
 const v=await mount(p);try{
  const next=structuredClone(v.plan);next.buildings[0].items[0].asset='test-chair-new';
  const result=await v.settle(next);
  assert.equal(result.path,'rebuild');assert.equal(generations,1);assert.deepEqual(lastTwin.buildingsRebuilt,['a']);
 }finally{v.dispose();}
});
await test('opening_slide_still_deforms_without_generation',async()=>{
 const v=await mount();try{
  const group=v.groups.levels['a:L1'],old=v.worldBox('door','a'),p=structuredClone(v.plan);
  p.buildings[0].openings[0].at++;
  const result=await v.settle(p);
  assert.equal(result.path,'deform');assert.equal(generations,0);assert.equal(v.groups.levels['a:L1'],group);
  assert.equal(openingPatches,1,'only the affected wall generator runs');
  assert.notDeepEqual(v.worldBox('door','a'),old);
 }finally{v.dispose();}
});
await test('hosted_key_order_does_not_turn_a_slide_into_a_rebuild',async()=>{
 const v=await mount();try{
  const p=structuredClone(v.plan),opening=p.buildings[0].openings[0];opening.at++;
  p.buildings[0].openings[0]=Object.fromEntries(Object.entries(opening).reverse());
  assert.equal((await v.settle(p)).path,'deform');assert.equal(generations,0);
 }finally{v.dispose();}
});
await test('effect_move_swaps_and_disposes_without_building_generation',async()=>{
 const p=fixture();p.effect_fixtures=[effect()];const v=await mount(p);try{
  const old=v.effects.group,geometries=new Map(),materials=new Map();
  old.traverse(o=>{
   if(o.geometry)geometries.set(o.geometry,0);
   for(const m of [].concat(o.material||[]))materials.set(m,0);
  });
  for(const counts of [geometries,materials])for(const resource of counts.keys())
   resource.addEventListener('dispose',()=>counts.set(resource,counts.get(resource)+1));
  const draws=[],render=v.renderer3.render;
  v.renderer3.render=function(scene,...args){draws.push(scene.getObjectByName('effect-fixtures'));return render.call(this,scene,...args);};
  const next=structuredClone(v.plan);next.effect_fixtures[0].at[0]++;
  const result=await v.settle(next);
  assert.equal(result.path,'deform');assert.equal(generations,0);assert.notEqual(v.effects.group,old);
  assert.equal(old.parent,null);assert.equal(v.effects.group.parent,lastTwin.root);
  assert.equal(v.scene.getObjectByName('effect-fixtures'),v.effects.group);
  assert.deepEqual(v.effects.fixtures[0].position,[21,20,0]);
  assert.ok(geometries.size&&materials.size);
  assert.ok([...geometries.values(),...materials.values()].every(n=>n===1),'release every owned resource once');
  assert.equal(v.effects.group.userData.effectFixtures,true);
  assert.ok(draws.includes(v.effects.group),'draw the new effects before settle resolves');
 }finally{v.dispose();}
});
await test('unlit_bubbler_move_and_removal_preserve_matcap_and_dispose_lit_materials_once',async()=>{
 const p=fixture();p.effect_fixtures=[{...effect(),type:'bubbler'}];const v=await mount(p);
 const litMaterials=new Map();let matcapDisposed=0;
 const trackLit=()=>v.effects.group.traverse(o=>{
  for(const m of [].concat(o.material||[]))if(m.isMeshStandardMaterial){
   litMaterials.set(m,0);m.addEventListener('dispose',()=>litMaterials.set(m,litMaterials.get(m)+1));
  }
 });
 try{
  trackLit();assert.ok(litMaterials.size);v.setUnlit(true);
  let matcap;v.groups.levels['a:L1'].traverse(o=>{if(o.material?.isMeshMatcapMaterial)matcap=o.material.matcap;});
  assert.ok(matcap);matcap.addEventListener('dispose',()=>matcapDisposed++);
  for(const remove of [false,true]){
   const next=structuredClone(v.plan),old=v.effects.group;
   if(remove)next.effect_fixtures=[];else next.effect_fixtures[0].at[0]++;
   assert.equal((await v.settle(next)).path,'deform');assert.equal(generations,0);assert.equal(old.parent,null);
   assert.deepEqual({matcap:matcapDisposed,lit:[...litMaterials.values()]},
    {matcap:0,lit:[...litMaterials.keys()].map(()=>1)},'dispose originals once without releasing the shared studio texture');
   v.groups.levels['a:L1'].traverse(o=>{if(o.material?.isMeshMatcapMaterial)assert.equal(o.material.matcap,matcap);});
   if(!remove){
    assert.ok(v.effects.fixtures[0].built.group.children.some(o=>o.material?.isMeshMatcapMaterial),'the replacement is unlit immediately');
    v.setUnlit(false);trackLit();v.setUnlit(true);
   }else assert.equal(v.effects,null);
  }
 }finally{v.dispose();}
 assert.equal(matcapDisposed,1,'the shared texture is released only when the view closes');
 assert.ok([...litMaterials.values()].every(n=>n===1));
});
await test('effects_key_tracks_lamps_only_for_active_wet_effects_with_water',async()=>{
 const {effectsKey}=await import(file('static/twin/effects/index.js'));
 for(const type of ['fire','mist','bubbler'])for(const water of [false,true])for(const orphaned of [false,true]){
  const p=fixture();p.effect_fixtures=[{...effect(),type,orphaned}];
  if(water)p.site.pool={id:'pool',polygon:square(18,18),elevation:0};
  p.light_fixtures={'light.pool':[{shape:'point',ref:'absolute',at:[20,20,-1]}]};
  const next=structuredClone(p);next.light_fixtures['light.pool'][0].at[0]++;
  if(type==='bubbler'&&water&&!orphaned)assert.notEqual(effectsKey(next),effectsKey(p));
  else assert.equal(effectsKey(next),effectsKey(p),`${type}, water=${water}, orphaned=${orphaned}`);
 }
});
await test('unrelated_wall_slide_keeps_effects_group',async()=>{
 const p=fixture();p.effect_fixtures=[effect()];p.buildings[0].roof.sections[0].plate=17;const v=await mount(p);try{
  const old=v.effects,next=structuredClone(v.plan);next.buildings[0].walls[0].from[1]++;next.buildings[0].walls[0].to[1]++;
  const result=await v.settle(next);
  assert.equal(result.path,'patch');assert.equal(generations,0);assert.equal(v.effects,old);
 }finally{v.dispose();}
});
await test('first_effect_added_and_last_removed_on_deform_path',async()=>{
 const v=await mount();try{
  assert.equal(v.effects,null);const p=structuredClone(v.plan);p.effect_fixtures=[effect()];
  assert.equal((await v.settle(p)).path,'deform');assert.ok(v.effects);
  const old=v.effects.group;assert.equal(old.parent,lastTwin.root);
  const next=structuredClone(v.plan);next.effect_fixtures=[];
  assert.equal((await v.settle(next)).path,'deform');assert.equal(v.effects,null);
  assert.equal(old.parent,null);assert.equal(v.scene.getObjectByName('effect-fixtures'),undefined);assert.equal(generations,0);
 }finally{v.dispose();}
});
await test('snapped_effect_refreshes_when_pad_or_pool_host_moves',async()=>{
 for(const kind of ['retaining_wall','pool']){
  const p=fixture(),host={id:'effect-host',polygon:square(20,20),height:2,blend:0};
  if(kind==='pool')p.site.pool=host;else p.site.terraces=[host];
  p.effect_fixtures=[{id:'test-fall',type:'waterfall',shape:'line',ref:'absolute',facing:'out',
   path:[[20,20,3],[26,20,3]],snap:{host:{kind,id:host.id},edge:{from:[20,20],to:[32,20]}}}];
  const v=await mount(p);try{
   const old=v.effects,next=structuredClone(v.plan);
   const changed=kind==='pool'?next.site.pool:next.site.terraces[0];
   changed.polygon[1][1]=14;
   const result=await v.settle(next);
   assert.equal(result.path,'patch','site edits report the scoped site patch');assert.equal(generations,0);assert.notEqual(v.effects.group,old.group);
   assert.notDeepEqual(v.effects.fixtures[0].path,old.fixtures[0].path,'outward placement follows host boundary');
   assert.equal(old.group.parent,null);
  }finally{v.dispose();}
 }
});
await test('ground_referenced_effect_refreshes_when_pad_height_changes',async()=>{
 const p=fixture();p.site.terraces=[{id:'effect-pad',polygon:square(18,18),height:2,blend:0}];
 p.effect_fixtures=[effect()];const v=await mount(p);try{
  const old=v.effects,next=structuredClone(v.plan);next.site.terraces[0].height=3;
  const result=await v.settle(next);
  assert.equal(result.path,'patch','site edits report the scoped site patch');assert.equal(generations,0);assert.notEqual(v.effects.group,old.group);
  assert.deepEqual(v.effects.fixtures[0].position,[20,20,3]);
 }finally{v.dispose();}
});
await test('drag_preview_draws_on_unfocused_level',async()=>{
 const v=await mount(fixture(),null);try{
  assert.equal(lastTwin.editableLevel,null);
  const group=v.groups.levels['a:L1'],snapshots=[];
  group.traverse(o=>{for(const r of o.userData.snapRanges||[])snapshots.push({o,r,
   values:Array.from(o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3))});});
  const owned=snapshots.filter(s=>s.r.pieceId==='w0');assert.ok(owned.length);
  assert.ok(owned.some(s=>s.o.userData.snapRanges.some(r=>r.pieceId!=='w0')),'exercise a shared batch');
  const p=structuredClone(v.plan);p.buildings[0].walls[0].from[1]++;p.buildings[0].walls[0].to[1]++;
  v.rebuildLevel('a','L1',p,{walls:['w0']});
  assert.equal(v.plan,p);assert.equal(v.groups.levels['a:L1'],group);assert.equal(generations,0);
  assert.equal(lastTwin.editableLevel,null);assert.equal(lastTwin.buildings.get('a').model.stale,true);
  for(const s of snapshots){
   const actual=Array.from(s.o.geometry.attributes.position.array.slice(s.r.start*3,(s.r.start+s.r.count)*3));
   if(s.r.pieceId==='w0'){
    const expected=s.values.map((n,i)=>i%3===2?n-1:n);assert.deepEqual(actual,expected);
   }else assert.deepEqual(actual,s.values,'other pieces must stay put');
  }
 }finally{v.dispose();}
});
await test('unfocused_structural_keep_defers_patch_and_invalidates_cached_generation',async()=>{
 const v=await mount(fixture(),null);try{
  const p=structuredClone(v.plan);p.buildings[0].walls[0].from[1]++;p.buildings[0].walls[0].to[1]++;
  v.rebuildLevel('a','L1',p,{walls:['w0']},{keep:true});
  assert.equal(v.plan,p);assert.equal(lastTwin.buildings.get('a').model.stale,true);assert.equal(v.hasPendingPreview(),true);
  assert.equal(lastTwin.editableLevel,null);assert.equal(generations,0);
 }finally{v.dispose();}
});
await test('unfocused_batch_without_ranges_is_skipped',async()=>{
 const v=await mount(fixture(),null);try{
  const batches=[];v.groups.levels['a:L1'].traverse(o=>{
   if(o.userData.merged&&o.userData.snapRanges?.some(r=>r.pieceId==='w0')){
    batches.push({o,values:Array.from(o.geometry.attributes.position.array)});delete o.userData.snapRanges;
   }
  });assert.ok(batches.length);
  const p=structuredClone(v.plan);p.buildings[0].walls[0].from[1]++;p.buildings[0].walls[0].to[1]++;
  v.rebuildLevel('a','L1',p,{walls:['w0']});assert.equal(v.plan,p);
  for(const {o,values} of batches)assert.deepEqual(Array.from(o.geometry.attributes.position.array),values);
 }finally{v.dispose();}
});
await test('item_preview_scale_rotation_and_cancel_match_cold_without_generation',async()=>{
 const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
 const original=GLTFLoader.prototype.loadAsync,fetchBefore=globalThis.fetch;
 const asset='test-preview-object';kit.manifest[asset]={model:'model.gltf',files:{'model.gltf':true}};
 window.location={href:'http://test/house/twin'};globalThis.fetch=async url=>String(url).endsWith('api/house/twin/plants')
  ?new Response(JSON.stringify({revision:0,species:{}})):({ok:false,status:404});
 GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(
  new T.SphereGeometry(1,8,6).scale(1,2,3),new T.MeshStandardMaterial({name:'preview-object'})))});
 let v;
 try{
  const p=fixture();p.buildings[0].items=[
   {id:'moving',asset,host:{floor:'room',u:.3,v:.5}},
   {id:'neighbour',asset,host:{floor:'room',u:.7,v:.5}}];
  v=await mount(p);const group=v.groups.levels['a:L1'],other=v.groups.levels['b:L1'];
  const buffers=[];group.traverse(o=>{if(o.userData.snapRanges?.some(r=>r.pieceId==='moving'))buffers.push({o,g:o.geometry,
   arrays:Object.fromEntries(Object.entries(o.geometry.attributes).map(([name,a])=>[name,a.array]))});});
  assert.ok(buffers.length,'real smooth model geometry');
  const baseline=structuredClone(v.plan);
  for(const properties of [{scale:1.2},{scale:.8,rotation:45},{}]){
   const next=structuredClone(baseline);Object.assign(next.buildings[0].items[0],properties);reset();
   v.rebuildLevel('a','L1',next,{items:['moving']});
   assert.equal(generations,0);assert.equal(v.groups.levels['a:L1'],group);assert.equal(v.groups.levels['b:L1'],other);
   assert.equal(v.hasPendingPreview(),false);
   for(const {o,g,arrays} of buffers){assert.equal(o.geometry,g);for(const [name,array] of Object.entries(arrays))assert.equal(g.attributes[name].array,array);}
   const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
  }
  // Axis-scale has no vertex preview; release replaces only the object's
  // cold owner while retaining both building levels.
  const next=structuredClone(baseline);next.buildings[0].items[0].scale_axes=[1.3,1,1];reset();
  v.rebuildLevel('a','L1',next,{items:['moving']});assert.equal(v.hasPendingPreview(),true);
  assert.equal((await v.settle(next)).path,'patch');assert.equal(generations,0);
  assert.equal(v.hasPendingPreview(),false);assert.equal(v.groups.levels['a:L1'],group);assert.equal(v.groups.levels['b:L1'],other);
  while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
  const settled=await v.verifyParity();assert.equal(settled.ok,true,JSON.stringify(settled.diffs));
 }finally{v?.dispose();delete kit.manifest[asset];GLTFLoader.prototype.loadAsync=original;globalThis.fetch=fetchBefore;}
});
await test('batched_room_drag_reuses_arrays_and_preserves_neighbours',async()=>{
 const plan=fixture();plan.buildings[0].rooms.push({id:'neighbour',level:'L1',polygon:square(20,0),state:'settled'});
 const v=await mount(plan,null);try{
  const group=v.groups.levels['a:L1'],snapshots=[];
  group.traverse(o=>{if(o.userData.snapRanges?.some(r=>r.pieceId==='room'))snapshots.push({o,geometry:o.geometry,
   arrays:Object.fromEntries(Object.entries(o.geometry.attributes).map(([name,a])=>[name,a.array])),
   neighbours:o.userData.snapRanges.filter(r=>r.pieceId!=='room').map(r=>({r,
    values:Object.fromEntries(Object.entries(o.geometry.attributes).map(([name,a])=>[name,
     Array.from(a.array.slice(r.start*a.itemSize,(r.start+r.count)*a.itemSize))]))}))});});
  assert.ok(snapshots.some(s=>s.neighbours.length),'exercise rooms sharing one batch');
  const old=v.worldBox('room','a');
  for(let frame=0;frame<2;frame++){
   const p=structuredClone(v.plan);p.buildings[0].rooms[0].polygon[1][0]++;
   v.rebuildLevel('a','L1',p,{rooms:['room']});assert.equal(v.plan,p);
   for(const s of snapshots){
    assert.equal(s.o.geometry,s.geometry);
    for(const [name,array] of Object.entries(s.arrays))assert.equal(s.o.geometry.attributes[name].array,array);
    for(const {r,values} of s.neighbours)for(const [name,expected] of Object.entries(values)){
     const a=s.o.geometry.attributes[name];
     assert.deepEqual(Array.from(a.array.slice(r.start*a.itemSize,(r.start+r.count)*a.itemSize)),expected);
    }
   }
  }
  assert.notDeepEqual(v.worldBox('room','a'),old);assert.equal(generations,0);
 }finally{v.dispose();}
});
await test('same_topology_deforms',async()=>{
 const v=await mount();try{
  const group=v.groups.levels['a:L1'],old=v.worldBox('room','a'),p=structuredClone(v.plan);
  p.buildings[0].rooms[0].polygon[1][0]=14;
  const result=await v.settle(p,{buildingId:'a',levelId:'L1',touched:{rooms:['room']}});
  assert.equal(result.path,'patch');assert.equal(generations,0);assert.equal(v.groups.levels['a:L1'],group);
  assert.notDeepEqual(v.worldBox('room','a'),old);assert.equal(v.plan,p);
 }finally{v.dispose();}
});
await test('roof_wall_split_patches_and_keeps_selection',async()=>{
 const v=await mount();try{
  const group=v.groups.levels['a:L1'],other=v.groups.levels['b:L1'];
  const p=structuredClone(v.plan);split(p);
  const selection={id:'w1',building:'a',kind:'wall'};
  const result=await v.settle(p,{buildingId:'a',levelId:'L1',selection});
  assert.equal(result.path,'patch');assert.equal(result.selection.id,'w1b');assert.equal(result.selection.building,'a');
  assert.equal(generations,0);assert.equal(v.plan,p);assert.ok(v.worldBox('w1b','a'));
  assert.equal(v.groups.levels['a:L1'],group);assert.equal(v.groups.levels['b:L1'],other);
  while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
for(const kind of ['item','post','lot'])for(const duringBuild of [false,true])
await test(`yard_waits_for_active_${kind}_${duringBuild?'adoption':'build'}`,async()=>{
 const v=await mount();let unblock;
 try{
  let active=!duringBuild;v.isGestureActive=()=>active;
  const old=yard(v),p=structuredClone(v.plan);p.site.fence=[{polyline:[[0,0],[10,0]],height:4}];
  if(duringBuild)globalThis.yardGate=new Promise(r=>unblock=r);
  await v.rebuild(p,{yardLater:true});
  if(duringBuild){
   for(let i=0;i<40&&!yardCalls;i++)await new Promise(r=>setTimeout(r,5));
   assert.equal(yardCalls,1);active=true;globalThis.yardGate=null;unblock();
  }
  await new Promise(r=>setTimeout(r,75));
  assert.ok(yard(v)===old,'active gesture holds adoption');assert.equal(v.yardSettling,true);
  if(!duringBuild)assert.equal(yardCalls,0,'active gesture also holds synchronous yard construction');
  active=false;
  for(let i=0;i<100&&v.yardSettling;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(v.yardSettling,false);assert.notEqual(yard(v),old);
  assert.equal((await v.verifyParity()).ok,true);
 }finally{globalThis.yardGate=null;unblock?.();v.dispose();}
});
await test('yard_later_does_not_hold_ready',async()=>{
 const v=await mount();try{
  const old=yard(v),p=structuredClone(v.plan);split(p);p.site.fence=[{polyline:[[0,0],[10,0]],height:4}];
  globalThis.yardGate=new Promise(()=>{});
  const result=await Promise.race([v.rebuild(p,{yardLater:true}).then(()=>true),new Promise(r=>setTimeout(()=>r(false),250))]);
  assert.equal(result,true,'house ready must not wait for the yard');assert.equal(v.ready,true);
  assert.equal(yard(v),old);assert.ok(old.parent,'complete old yard stays attached');
 }finally{globalThis.yardGate=null;v.dispose();}
});
await test('bake_restarts_once',async()=>{
 for(const change of [p=>p.buildings[0].rooms[0].polygon[1][0]++,split]){
  const v=await mount();try{
   const p=structuredClone(v.plan);change(p);
   await v.settle(p,{buildingId:'a',levelId:'L1'});assert.equal(bakeStarts,1);
  }finally{v.dispose();}
 }
});
await test('unhinted_settle_deforms_every_changed_level',async()=>{
 const v=await mount();try{
  const groups=[v.groups.levels['a:L1'],v.groups.levels['b:L1']],p=structuredClone(v.plan);
  const before=p.buildings.map(b=>v.worldBox('room',b.id));
  for(const b of p.buildings)b.rooms[0].polygon[1][0]=15;
  const result=await v.settle(p);
  assert.equal(result.path,'patch');assert.equal(generations,0);assert.equal(bakeStarts,1);
  for(const [i,b] of p.buildings.entries()){
   assert.equal(v.groups.levels[b.id+':L1'],groups[i]);assert.notDeepEqual(v.worldBox('room',b.id),before[i]);
  }
  assert.equal(v.plan,p);
 }finally{v.dispose();}
});
await test('unhinted_topology_change_and_pieceId_selection',async()=>{
 const v=await mount();try{
  const p=structuredClone(v.plan);split(p);
  const result=await v.settle(p,{selection:{pieceId:'w1',buildingId:'a',kind:'wall'}});
  assert.equal(result.path,'patch');assert.equal(result.selection.pieceId,'w1b');
  assert.equal(result.selection.buildingId,'a');
 }finally{v.dispose();}
});
await test('yard_only_settle_preserves_buildings_and_reuses_yard_parts',async()=>{
 const initial=fixture();initial.site.hardscape=[{kind:'patio',polygon:square(16,0),material:'patio_concrete'}];
 const v=await mount(initial);try{
  const group=v.groups.levels['a:L1'],old=yard(v),p=structuredClone(v.plan);
  const retained=old.children.filter(o=>o.userData.yardPart==='hardscape');assert.ok(retained.length);
  p.site.fence=[{polyline:[[0,0],[10,0]],height:4}];
  const selection={id:'w1',building:'a',kind:'wall'},result=await v.settle(p,{selection});
  assert.equal(result.selection,selection);assert.equal(v.groups.levels['a:L1'],group);assert.equal(generations,0);
  // Yard is allowed to complete after the house/settle promise.
  for(let i=0;i<20&&yard(v)===old;i++)await new Promise(r=>setTimeout(r,5));
  assert.notEqual(yard(v),old);assert.equal(bakeStarts,1);assert.equal(v.plan,p);
  assert.ok(retained.every(o=>o.parent===yard(v)),'unchanged parts are adopted without rebuilding');
 }finally{v.dispose();}
});
await test('removed_wall_without_matching_segment_clears_selection',async()=>{
 const v=await mount();try{
  const p=structuredClone(v.plan);p.buildings[0].walls=p.buildings[0].walls.filter(w=>w.id!=='w1');
  const result=await v.settle(p,{selection:{id:'w1',building:'a',kind:'wall'}});assert.equal(result.selection,null);
 }finally{v.dispose();}
});
await test('hints_do_not_hide_server_room_corrections',async()=>{
 const v=await mount();try{
  const old=v.worldBox('room','a'),p=structuredClone(v.plan);p.buildings[0].rooms[0].polygon[1][0]=14;
  const result=await v.settle(p,{buildingId:'a',levelId:'L1',touched:{walls:['w1']}});
  assert.equal(result.path,'patch');assert.notDeepEqual(v.worldBox('room','a'),old);
 }finally{v.dispose();}
});
await test('batched_room_retriangulation_preserves_neighbours_and_draw_calls',async()=>{
 const plan=fixture();plan.buildings[1].rooms.push({id:'neighbour',level:'L1',polygon:square(20,0),state:'settled'});
 const v=await mount(plan);try{
  const group=v.groups.levels['b:L1'],before=[];
  const capture=()=>{const out=[];group.traverse(o=>{
   for(const r of o.userData.snapRanges||[])if(r.pieceId!=='room')out.push([o,r.pieceId,
    Array.from(o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3))]);
  });return out;};
  before.push(...capture());assert.ok(before.length);
  const meshes=[];group.traverse(o=>{if(o.isMesh)meshes.push(o);});
  const p=structuredClone(v.plan);p.buildings[1].rooms[0].polygon=[[0,0],[14,0],[14,12],[7,14],[0,12]];
  await v.settle(p);assert.deepEqual(capture(),before);
  const after=[];group.traverse(o=>{if(o.isMesh)after.push(o);});assert.deepEqual(after,meshes);
  group.traverse(o=>{if(o.userData.snapRanges){assert.equal(o.geometry.index,null);assert.equal(o.geometry.attributes.position.count%3,0);}});
 }finally{v.dispose();}
});
await test('newer_rebuild_cancels_in_flight_yard_without_stealing_live_parts',async()=>{
 const v=await mount();let unblock;try{
  const p=structuredClone(v.plan);p.site.fence=[{polyline:[[0,0],[10,0]],height:4}];
  globalThis.yardGate=new Promise(r=>unblock=r);
  await v.rebuild(p,{yardLater:true});
  for(let i=0;i<20&&!yardCalls;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(yardCalls,1);const old=yard(v);assert.ok(old.parent);
  globalThis.yardGate=null;const newer=structuredClone(p);newer.site.fence[0].height=6;
  await v.rebuild(newer);const latest=yard(v);assert.notEqual(latest,old);
  let swaps=0;hosts.get(v).addEventListener('twinyardrebuilt',()=>swaps++);
  let disposed=0;latest.traverse(o=>o.geometry?.addEventListener('dispose',()=>disposed++));
  unblock();await new Promise(r=>setTimeout(r,40));
  assert.equal(yard(v),latest);assert.equal(v.plan,newer);assert.equal(disposed,0);assert.equal(swaps,0);
 }finally{globalThis.yardGate=null;unblock?.();v.dispose();}
});
await test('yard_failure_keeps_complete_previous_yard',async()=>{
 const v=await mount();let reject;try{
  const old=yard(v),p=structuredClone(v.plan);p.site.fence=[{polyline:[[0,0],[10,0]],height:4}];
  globalThis.yardGate=new Promise((_,r)=>reject=r);
  await v.rebuild(p,{yardLater:true});
  for(let i=0;i<20&&!yardCalls;i++)await new Promise(r=>setTimeout(r,5));
  reject(Error('yard unavailable'));await new Promise(r=>setTimeout(r,15));
  assert.equal(yard(v),old);assert.ok(old.parent);assert.equal(v.ready,true);
 }finally{globalThis.yardGate=null;v.dispose();}
});
await test('unchanged_host_records_follow_deformed_walls',async()=>{
 const p0=fixture();p0.buildings[0].roof.sections[0].plate=17;const v=await mount(p0);try{
  const old=v.worldBox('door','a'),p=structuredClone(v.plan);p.buildings[0].walls[0].from[1]+=1;p.buildings[0].walls[0].to[1]+=1;
  assert.equal((await v.settle(p,{buildingId:'a',levelId:'L1',touched:{walls:['w0']}})).path,'patch');
  assert.notDeepEqual(v.worldBox('door','a'),old);assert.equal(generations,0);
 }finally{v.dispose();}
});
await test('selection_midpoint_uses_point_zero_five_feet_and_same_level',async()=>{
 for(const offset of [.049,.051]){
  const v=await mount();try{
   const p=structuredClone(v.plan);split(p);const b=p.buildings[0];
   b.walls.find(w=>w.id==='w1b').from[0]+=offset;b.walls.find(w=>w.id==='w1b').to[0]+=offset;
   b.levels.push({id:'L2',elevation:8,ceiling:8,outline:square(0,0)});
   b.walls.unshift({id:'wrong-level',level:'L2',from:[12,0],to:[12,12],height:8,thickness:.5,state:'settled'});
   const result=await v.settle(p,{selection:{id:'w1',building:'a',kind:'wall'}});
   assert.equal(result.selection?.id??null,offset<.05?'w1b':null);
  }finally{v.dispose();}
 }
});
await test('rebuild_reports_adoption_and_supersession_explicitly',async()=>{
 const v=await mount();try{
  const p=structuredClone(v.plan);p.buildings[0].name='Accepted rebuild';
  assert.deepEqual(await v.rebuild(p),{adopted:true});assert.equal(v.plan,p);
  // Even the same object must report rejection when the preview guard fails.
  assert.deepEqual(await v.rebuild(p,{previewCurrent:()=>false}),{adopted:false});
  const older=v.rebuild(p),latest=structuredClone(p);latest.buildings[0].name='Latest rebuild';
  const newer=v.rebuild(latest);
  assert.deepEqual(await older,{adopted:false});assert.deepEqual(await newer,{adopted:true});
  assert.equal(v.plan,latest);
 }finally{v.dispose();}
});
await test('deform_cancels_older_candidate_and_restores_ready',async()=>{
 const v=await mount();try{
  const pending=v.rebuild(v.plan),p=structuredClone(v.plan);p.buildings[0].rooms[0].polygon[1][0]=14;
  const result=await v.settle(p);assert.deepEqual(await pending,{adopted:false});
  assert.equal(result.path,'patch');assert.equal(v.ready,true);assert.equal(v.plan,p);assert.equal(bakeStarts,1);
 }finally{v.dispose();}
});
await test('yard_async_completion_requests_a_frame_after_build_and_settle',async()=>{
 const v=await mount();let draws=0;
 const render=v.renderer3.render;v.renderer3.render=function(...args){draws++;return render.apply(this,args);};
 try{
  let before=draws;yard(v).userData.notify();assert.ok(draws>before,'initial yard completion renders');
  const old=yard(v),p=structuredClone(v.plan);p.site.fence=[{polyline:[[0,0],[10,0]],height:4}];
  await v.settle(p);for(let i=0;i<30&&yard(v)===old;i++)await new Promise(r=>setTimeout(r,5));
  assert.notEqual(yard(v),old);before=draws;yard(v).userData.notify();assert.ok(draws>before,'settled yard completion renders');
  const notify=yard(v).userData.notify;v.dispose();before=draws;notify();assert.equal(draws,before,'disposed view ignores completion');
 }finally{v.dispose();}
});
await test('unattended_view_holds_direct_draws_without_intercepting_bake_draws',async()=>{
 const rendererClass=(await import('three')).WebGLRenderer;
 const previous=rendererClass.prototype.setAnimationLoop;
 rendererClass.prototype.setAnimationLoop=function(fn){this.loop=fn;};
 let view;
 try{
  view=await mountTwin(new Element(),{plan:fixture(),kit,tier:'high',liveUpdates:false,bake:false});
  const renderer=view.renderer3, draw=renderer.render;
  let draws=0, steps=0;
  renderer.render=function(...args){draws++;return draw.apply(this,args);};
  assert.ok(view.ready);assert.equal(typeof renderer.loop,'function');
  view.frameSteps.add(()=>steps++);
  view.render();assert.ok(draws>0);
  view.holdDrawing();
  assert.equal(renderer.loop,null);
  assert.equal(view.looping,false);
  const before=draws;
  view.render();view.setTime('day');yard(view).userData.notify();
  assert.equal(draws,before);assert.equal(steps,0);
  renderer.render(new T.Scene(),new T.Camera());
  assert.equal(draws,before+1,'offscreen bake passes can still draw');
  view.dispose();
  assert.equal(view.frameSteps.size,0);assert.equal(renderer.loop,null);
 }finally{view?.dispose();rendererClass.prototype.setAnimationLoop=previous;}
});
finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(out)
    assert 'Plant species read failed' not in out, 'mounted fixture must serve the species catalogue'
    sys.exit(code or 0)
