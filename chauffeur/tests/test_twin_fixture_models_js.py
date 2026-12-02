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
const {buildFixtureModels,fixtureModelsKey}=await import(file('static/twin/fixture_models.js'));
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
  const originalGlows=built.group.children.map(copy=>copy.children[0].material);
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
   const meshes=[];scene.traverse(o=>{if(o.isMesh)meshes.push(o);});
   const keys=new Set(meshes.map(mesh=>key(mesh,scene))),geometries=new Set(meshes.map(m=>m.geometry));
   const glows=meshes.filter(m=>m.material.userData.fixtureModelGlow).map(m=>m.material);
   const result={programs:keys.size,geometries:geometries.size,shared:built.group.children.every(copy=>
    copy.children.every((mesh,i)=>mesh.geometry===source.children[i].geometry))};
   console.log('  fixture metrics',n,asyncCompile?'async':'sync',JSON.stringify(result));
   assert.equal(bridge.stats().bricks,n,'all parts of one fixture share one world-space brick');
   const shaders=meshes.map(mesh=>{
    const shader={uniforms:{},vertexShader:'#include <project_vertex>',fragmentShader:'#include <lights_fragment_end>'};
    mesh.material.onBeforeCompile(shader,renderer);return shader;
   });
   for(let i=0;i<n;i++){
    assert.equal(shaders[i*2].uniforms.mvCopy.value,i+1);
    assert.equal(shaders[i*2+1].uniforms.mvCopy,shaders[i*2].uniforms.mvCopy);
    assert.equal(shaders[i*2].vertexShader,shaders[0].vertexShader);
    assert.equal(shaders[i*2].fragmentShader,shaders[0].fragmentShader);
   }
   assert.equal(new Set(glows).size,n,'live glow stays per fixture');
   glows[0].emissive.set('#ff0000');glows[0].emissiveIntensity=3;
   for(const glow of glows.slice(1)){assert.equal(glow.emissiveIntensity,0);assert.notEqual(glow.emissive.getHexString(),'ff0000');}
   // The live controller keeps the original glow owners while warm clones draw.
   originalGlows[0].emissiveIntensity=0;
   assert.equal(glows[0].emissiveIntensity,0);
   originalGlows[0].emissiveIntensity=2;
   assert.equal(glows[0].emissiveIntensity,2);
   for(let i=0;i<3;i++){bridge.rebuild();await bridge.warm();prepare(scene);}
   assert.deepEqual(new Set(meshes.map(mesh=>key(mesh,scene))),keys,'rebuilds keep program identity');
   source.children[1].material.color.set('#123456');
   source.children[1].material.dispatchEvent({type:'materialparamschange'});await bridge.warm();prepare(scene);
   for(const copy of built.group.children)assert.equal(copy.children[1].material.color.getHexString(),'123456');
   assert.deepEqual(new Set(meshes.map(mesh=>key(mesh,scene))),keys,'shared finish refresh keeps program identity');
   if(asyncCompile)assert.deepEqual(compiled,keys,'detached warm-ups use the same programs as the drawn copies');
   bridge.stop();
   for(const shader of shaders)assert.equal(shader.uniforms.mvCopy.value,0,'stop clears copy indices');
   built.group.children.forEach((copy,i)=>assert.equal(copy.children[0].material,originalGlows[i],'stop restores the live owner'));
   return result;
  }finally{bridge.stop();weather.dispose();haze.dispose();disposeObject(built.group);}
 }
 for(const asyncCompile of [true,false]){
  const one=await measure(1,asyncCompile),ten=await measure(10,asyncCompile);
  assert.deepEqual(ten,one,'ten copies cost the programs and geometries of one copy');
  assert.ok(ten.shared,'lit copies still use the source BufferGeometry');
 }
});
await test('mount_lands_on_lifted_fixture_and_glow_is_owned_per_copy',async()=>{
 const source=model(),calls=[],p=plan([fixture,{...fixture,id:'fixture:b',at:[10,6,7]}]);
 source.children[0].material.onBeforeCompile=shader=>{shader.fragmentShader+='library-look';};
 source.children[0].material.customProgramCacheKey=()=> 'library-look';
 const built=buildFixtureModels(p,{materials:{}},'medium',{viewing:true,load:async(...args)=>{calls.push(args);return source;}});
 await built.ready;assert.equal(calls.length,1);assert.equal(calls[0][3].tier,'medium');assert.equal(calls[0][3].editor,false);
 const parent=new T.Group();parent.scale.setScalar(FT);parent.add(built.group);parent.updateMatrixWorld(true);
 assert.equal(built.group.children.length,2);
 const [a,b]=built.group.children;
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
 const [a,b]=built.group.children;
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
  const glows=built.group.children.map(o=>o.children[0].material);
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
  assert.ok(!shared._listeners?.materialparamschange?.length || shared._listeners.materialparamschange.length===1,'removed glow unsubscribes');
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
  assert.equal(next.group.children.length,1,'retained copy stays in old scene until adoption');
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
 late(model());assert.equal(retry.group.children.length,1);
 const next=buildFixtureModels(plan(),{},'low',{previous:retry,load});await next.ready;next.adopt();
 retry.group.userData.disposed=true;late(model());
 assert.equal(next.group.children.length,1);assert.equal(retry.group.children.length,0);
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
