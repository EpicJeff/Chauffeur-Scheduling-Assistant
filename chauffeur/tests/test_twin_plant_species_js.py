"""Species rendering, selective yard refresh and worker identities, with real EZ-Tree."""
from pathlib import Path
import json
import subprocess
import sys
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const THREE = await import('three');
const {createHash}=await import('node:crypto');
// Texture decoding and WebGL are browser responsibilities; geometry is real.
THREE.TextureLoader.prototype.load = function(url, done) {
 const texture = new THREE.Texture({width:16,height:16}); queueMicrotask(()=>done?.(texture)); return texture;
};
let cardBakes=0;const bakeTrees=[], bakedScenes=new WeakSet();
const render=Renderer.prototype.render;
Renderer.prototype.render=function(scene,...args){const tree=scene.children.find(o=>o.branchesMesh);if(tree&&!bakedScenes.has(scene)){bakedScenes.add(scene);cardBakes++;bakeTrees.push(tree);}return render.call(this,scene,...args);};
const yardHooks=registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(!url.endsWith('/twin_yard.js')) return loaded;
 const source=typeof loaded.source==='string'?loaded.source:new TextDecoder().decode(loaded.source);
 return {...loaded,source:source.replace('  // No lights are read from the bake',
  '  if (options.previous && globalThis.beforeYardBuild) await globalThis.beforeYardBuild();\n  // No lights are read from the bake')};
}});
const yard = await import(file('static/twin/twin_yard.js'));
yardHooks.deregister();
const species = await import(file('static/twin/plant_species.js'));
const {plantSeason} = await import(file('static/twin/sky/seasons.js'));
const {authoredGeometry} = await import(file('static/twin/bake/geometry_key.js'));
// The old yard brings its own objects.js: the two change together.
function baselineUrl(path) {
 const objects='static/twin/objects.js',source=input.baseline[path].replace(/((?:from|import)\s*['"])(\.[^'"]+)(['"])/g,(_,a,s,b)=>{
  const target=new URL(s,file(path)).href;return a+(target===file(objects)?baselineUrl(objects):target)+b;});
 return 'data:text/javascript;base64,'+Buffer.from(source).toString('base64');
}
const baseline=path=>import(baselineUrl(path));
const oldYard = await baseline('static/twin/twin_yard.js');
const oldKey = await baseline('static/twin/bake/geometry_key.js');
const options={branch:{levels:3},leaves:{count:30},bark:{tint:0x246824}};
const record=(id,revision=1)=>({id,name:id,base:'Oak Medium',kind:'tree',season:'evergreen',options,revision});
const registry=(revision=1)=>({A:record('A',revision),B:record('B'),unused:record('unused')});
const plan=()=>({buildings:[],site:{planting:['a1','a2','b','preset'].map((id,i)=>({id,kind:'tree',preset:'Oak Medium',
 ...(i<3?{species:i<2?'A':'B'}:{}),at:[i*4,0],height:12,seed:3}))}});
const vertices=t=>[t.branchesMesh.geometry.attributes.position.count,t.leavesMesh.geometry.attributes.position.count];
const geometry=t=>{const out=[];t.traverse(o=>{if(o.geometry)out.push({attributes:Object.fromEntries(Object.entries(o.geometry.attributes).map(([k,a])=>[k,Array.from(a.array)])),index:Array.from(o.geometry.index?.array||[])});});return out;};
const geometryHash=t=>createHash('sha256').update(JSON.stringify(geometry(t))).digest('hex');
await test('options_and_legacy_geometry',()=>{
 const changed={...options,branch:{levels:1}};
 const preset=yard.presetTree('Oak Medium',3),custom=yard.presetTree('Oak Medium',3,changed);
 assert.notEqual(vertices(custom)[0],vertices(preset)[0]);assert.notEqual(vertices(custom)[1],vertices(preset)[1]);
 assert.deepEqual(geometry(custom),geometry(yard.presetTree('Oak Medium',3,changed)));
 assert.deepEqual(geometry(preset),geometry(oldYard.presetTree('Oak Medium',3)),'no-options byte identity');
 assert.equal(custom.options.bark.tint,0x246824);
 for(const [label,settings] of [['preset',undefined],['species',options]]){
  const start=performance.now(),tree=yard.presetTree('Oak Medium',3,settings),ms=performance.now()-start;
  let triangles=0;tree.traverse(o=>{if(o.geometry)triangles+=(o.geometry.index?.count||o.geometry.attributes.position.count)/3;});
  console.log('MEASURE '+JSON.stringify({label,triangles,leafCards:tree.leavesMesh.geometry.attributes.position.count/4,generationMs:ms}));
 }
});
const objects=g=>g.children.filter(o=>o.userData.yardPart==='plants');
const build=(p,tier,previous=null)=>yard.buildYard(p,{materials:{}},tier,{previous,materials:new Map(previous?.userData.materials)});
const colours=tree=>{const out=[];tree.traverse(o=>{if(o.isMesh)out.push(o.material.color.getHex());});return out;};
await test('unedited_species_matches_preset_at_high',async()=>{
 species.setPlantSpecies({A:{...record('A'),season:'deciduous',options:{}}});
 const p=plan();p.site.planting=p.site.planting.filter((_,i)=>i===0||i===3);
 const trees=objects((await build(p,'high')).group);
 assert.deepEqual(colours(trees[0]),colours(trees[1]),'unedited bark and leaves match preset');
});
await test('untextured_bark_inherits_base_tint_without_explicit_tint',async()=>{
 const {TreePreset}=await import('@dgreenheck/ez-tree');
 const options={bark:{textured:false}};
 const tree=yard.presetTree('Oak Medium',1,options);
 assert.equal(tree.options.bark.tint,TreePreset['Oak Medium'].bark.tint);
 assert.notEqual(tree.branchesMesh.material.color.getHex(),0xffffff);
 assert.equal(yard.presetTree('Oak Medium',1,{bark:{textured:false,tint:0x246824}}).options.bark.tint,0x246824);
 species.setPlantSpecies({A:{...record('A'),options}});
 const p=plan();p.site.planting=p.site.planting.slice(0,1);
 const planted=objects((await build(p,'high')).group)[0];
 assert.equal(colours(planted)[0],TreePreset['Oak Medium'].bark.tint);
});
for(const tier of ['high','low'])await test(tier+'_known_species_overrides_stale_preset_and_bake_season',async()=>{
 species.setPlantSpecies(registry());const stale=plan();stale.site.planting=[stale.site.planting[0]];
 stale.site.planting[0].preset='Bush 1';
 const fresh=structuredClone(stale);fresh.site.planting[0].preset='Oak Medium';
 const start=bakeTrees.length,a=objects((await build(stale,tier)).group)[0],b=objects((await build(fresh,tier)).group)[0];
 assert.equal(geometryHash(a),geometryHash(b),'species base controls geometry');
 assert.equal(a.userData.seasonPreset,'Oak Medium');
 if(tier==='low'){
  assert.equal(geometryHash(bakeTrees[start]),geometryHash(bakeTrees[start+1]),'species base controls Low bake');
  assert.equal(bakeTrees[start].userData.seasonKind,'evergreen','bake takes species season');
 }
});
for(const tier of ['high','low'])await test(tier+'_shares_and_rebuilds_only_changed_species',async()=>{
 species.setPlantSpecies(registry());cardBakes=0;const p=plan(),first=(await build(p,tier)).group,before=objects(first);
 assert.equal(before.length,4);
 const meshes=o=>{const out=[];o.traverse(m=>{if(m.isMesh)out.push(m);});return out;};
 assert.equal(meshes(before[0])[0].material,meshes(before[1])[0].material,'one species material set');
 if(tier==='high'){
  assert.equal(meshes(before[0])[1].material,meshes(before[1])[1].material,'one leaf material');
  assert.equal(meshes(before[0])[0].material.color.getHex(),options.bark.tint,'bark tint survives standard conversion');
 }else {assert.equal([...first.userData.materials.keys()].filter(k=>k==='plant_card:'+JSON.stringify(['A@1',p.site.planting[0].seed??1])).length,1,'one card for A');assert.equal(cardBakes,3,'one bake each for A, B, preset');}
 const baked=cardBakes;
 species.setPlantSpecies(registry(2));const next=(await build(p,tier,first)).group;next.userData.adoptParts();const after=objects(next);
 assert.notEqual(after[0],before[0]);assert.notEqual(after[1],before[1]);
 assert.equal(after[2],before[2]);assert.equal(after[3],before[3]);
 assert.equal(after[0].userData.seasonKind,'evergreen');
 assert.ok(![...next.userData.materials.values()].some(m=>m.userData.plantSpeciesLook==='A@1'),'old revisions are released from caches');
 if(tier==='low')assert.equal(cardBakes,baked+1,'only A rebakes');
});
await test('referenced_species_only_and_legacy_key',()=>{
 species.setPlantSpecies(registry());const p=plan(),key=authoredGeometry(p),yardKey=yard.yardKey(p,{},'high');
 species.setPlantSpecies({...registry(),unused:record('unused',2)});assert.equal(authoredGeometry(p),key);assert.equal(yard.yardKey(p,{},'high'),yardKey);
 species.setPlantSpecies(registry(2));assert.notEqual(authoredGeometry(p),key);assert.notEqual(yard.yardKey(p,{},'high'),yardKey);
 const plain=plan();plain.site.planting.forEach(p=>delete p.species);
 assert.equal(authoredGeometry(plain),oldKey.authoredGeometry(plain));
 species.setPlantSpecies({});assert.equal(authoredGeometry(p),oldKey.authoredGeometry(p));
});
await test('season_override_and_unknown_fallback',async()=>{
 assert.equal(plantSeason('Oak Medium','tree','evergreen'),'evergreen');
 assert.equal(plantSeason('Pine Medium','tree','deciduous'),'deciduous');
 species.setPlantSpecies({});const p=plan(),unknown=(await build(p,'high')).group;
 delete p.site.planting[0].species;const plain=(await build(p,'high')).group;
 assert.deepEqual(geometry(objects(unknown)[0]),geometry(objects(plain)[0]));
});
await test('atlas_worker_receives_referenced_revisions',async()=>{
 const {atlasJob}=await import(file('static/twin/bake/atlas_transport.js'));
 const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
 species.setPlantSpecies(registry(5));const p=plan(),root=new THREE.Group(),layout={room:{page:128,texels:1}};
 root.add(new THREE.Mesh(new THREE.PlaneGeometry(2,2),new THREE.MeshStandardMaterial({name:'floor'})));
 const job=atlasJob(root,p,layout);
 assert.deepEqual(job.plantSpecies,{A:{id:'A',revision:5},B:{id:'B',revision:1}});
 const key=buildAtlas(root,p,layout).key;
 let result;globalThis.self={postMessage:data=>{result=data;}};
 await import(file('static/twin/bake/atlas_worker.js'));
 species.setPlantSpecies({});self.onmessage({data:job});
 assert.equal(result.error,undefined);assert.equal(result.key,key,'worker/main atlas hashes match');
 species.setPlantSpecies(registry(6));assert.notEqual(atlasJob(root,p,layout).cacheKey,job.cacheKey);
 delete globalThis.self;
});
const settle=async()=>{for(let i=0;i<30;i++)await new Promise(r=>setTimeout(r,5));};
await test('watch_initial_failure_recovery_events_poll_and_refusal',async()=>{
 const {watchPlantSpecies}=await import(file('static/twin/plant_watch.js'));
 const oldInterval=globalThis.setInterval,oldClear=globalThis.clearInterval,native=globalThis.EventSource;
 let poll,period,reads=0,refreshes=0,revision=1,status=200,fail=true;const streams=[];
 globalThis.setInterval=(fn,ms)=>{poll=fn;period=ms;return 1;};globalThis.clearInterval=()=>{};
 globalThis.EventSource=class{constructor(url){this.url=url;streams.push(this);}close(){this.closed=true;}};
 const view={refreshPlants:async()=>refreshes++};let watch;
 try {
  watch=watchPlantSpecies(view,{api:async path=>{reads++;assert.equal(path,'api/house/twin/plants');if(fail)throw new TypeError('offline');return new Response(JSON.stringify({revision,species:registry(revision)}),{status});}});
  await watch.ready;assert.deepEqual(species.plantSpeciesMap(),{});assert.equal(period,undefined);
  fail=false;await watch.check();assert.equal(refreshes,1,'a successful retry rebuilds the initial fallback');assert.equal(period,60000);
  revision++;window.dispatchEvent(new Event('focus'));await settle();assert.equal(view.plantSpecies.A.revision,revision);
  revision++;document.dispatchEvent(new CustomEvent('chf-server-update'));await settle();assert.equal(view.plantSpecies.A.revision,revision);
  revision++;document.dispatchEvent(new CustomEvent('chf-plant-species'));await settle();assert.equal(view.plantSpecies.A.revision,revision);
  revision++;await poll();assert.equal(view.plantSpecies.A.revision,revision);
  const n=refreshes;await watch.check();assert.equal(refreshes,n,'same revision skips rebuild');
  await settle();const stream=streams[0];assert.ok(stream);revision++;const before=reads;
  for(let i=0;i<3;i++)stream.onmessage({data:'update'});await settle();assert.equal(reads,before);
  await new Promise(r=>setTimeout(r,1550));await settle();assert.equal(reads,before+1);assert.equal(view.plantSpecies.A.revision,revision);
  status=403;await watch.check();const refused=reads;
  assert.deepEqual(view.plantSpecies,{});assert.deepEqual(species.plantSpeciesMap(),{});
  assert.equal(view.plantSpeciesLoaded,false);assert.equal(period,60000);
  await poll();assert.equal(reads,refused+1);
  status=200;window.dispatchEvent(new Event('focus'));await settle();
  assert.equal(reads,refused+2);assert.equal(view.plantSpecies.A.revision,revision);
  assert.equal(view.plantSpeciesLoaded,true);assert.notEqual(stream.closed,true);
  watch.stop();assert.equal(stream.closed,true);
  let requiredReads=0;
  watch=watchPlantSpecies(view,{required:new AbortController().signal,api:async()=>{
   requiredReads++;return new Response(null,{status:403});
  }});
  await watch.ready;await watch.first;await watch.check();
  window.dispatchEvent(new Event('focus'));await settle();
  assert.equal(requiredReads,1);assert.deepEqual(view.plantSpecies,{});
 }finally{watch?.stop();globalThis.setInterval=oldInterval;globalThis.clearInterval=oldClear;globalThis.EventSource=native;}
});
await test('mounted_editor_and_viewer_wait_then_refresh_selectively',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const saved=globalThis.fetch;
 location.search='?test=1';
 for(const editor of [true,false]){
  let resolve,revision=1;const p=structuredClone(input.plan);p.site=plan().site;
  const response=()=>new Response(JSON.stringify({revision,species:registry(revision)}));
  globalThis.fetch=async url=>String(url).endsWith('api/house/twin/plants')
    ? (revision===1?new Promise(r=>resolve=()=>r(response())):response())
    :String(url).endsWith('api/house/twin/plant-mixes')?new Response(JSON.stringify({revision:1,mixes:{}})):new Response('',{status:404});
  const host=new Element();if(editor){const shell=new Element();shell.className='editor-shell';shell.append(host);}
  let mounted=false,v;
  try{
   const pending=mountTwin(host,{plan:p,kit:{materials:{}},tier:'high',bake:false}).then(x=>{mounted=true;return x;});
   await settle();assert.equal(mounted,false);assert.ok(resolve,'initial species fetch holds mount');resolve();v=await pending;
   assert.ok(v.plantMixWatcher,'editor and viewer both mount the mix watcher');await v.plantMixWatcher.ready;assert.deepEqual(v.plantMixes,{});
   const root=()=>v.scene.getObjectByName('yard'),before=objects(root());assert.equal(before[0].userData.seasonKind,'evergreen');
   revision=2;await v.plantWatcher.check();await settle();const after=objects(root());
   assert.notEqual(after[0],before[0]);assert.notEqual(after[1],before[1]);assert.equal(after[2],before[2]);assert.equal(after[3],before[3]);
  }finally{v?.dispose();}
 }
 globalThis.fetch=saved;
});
await test('an_open_lit_view_restores_its_receivers_before_rebuilding_a_plant_mix',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const saved=globalThis.fetch, p=structuredClone(input.plan), counts=[], remaining=[];
 p.site={...p.site,beds:[{id:'bed',polygon:[[14,0],[18,0],[18,4],[14,4]],plants:{mix:'mix',seed:1}}]};
 let revision=1,v,stopped;
 const mount=(view,root)=>{
  const changes=[];
  root.traverse(mesh=>{
   const old=mesh.material;
   if (!mesh.isMesh || !mesh.userData.buildingId || !old?.isMeshStandardMaterial ||
       old.userData.viewingOpaque===false || old.userData.stoppedBake) return;
   const lit=old.clone();
   view.prepareViewingMaterial?.(old,lit);
   lit.userData.stoppedBake=counts.length+1;
   mesh.material=lit;
   changes.push({mesh,old,lit});
  });
  counts.push(changes.length);
  view.bake={stop(){
   if (stopped===changes) return;
   stopped=changes;
   for(const {mesh,old,lit} of changes) if(mesh.material===lit) mesh.material=old;
   remaining.push(changes.filter(({mesh,lit})=>mesh.material===lit || mesh.material.userData.stoppedBake===lit.userData.stoppedBake).length);
  }};
 };
 globalThis.fetch=async url=>String(url).endsWith('api/house/twin/plants')?Response.json({revision:1,species:{}})
   :String(url).endsWith('api/house/twin/plant-mixes')?Response.json({revision,mixes:{mix:{id:'mix',name:'Mix',revision,fill:.6,rows:[
     {id:'bush',plant:{preset:'Bush 1'},height_ft:[2,3],width_ft:[2,3],depth_ft:[2,3],weight:1,clump:[1,1]}
   ]}}}):new Response(null,{status:404});
 try {
  v=await mountTwin(new Element(),{plan:p,kit:{materials:{}},tier:'high',bake:{mount},liveUpdates:false});
  assert.equal(counts.length,1);assert.ok(counts[0]>0);
  revision++;
  await v.plantMixWatcher.check();
  for(let i=0;i<20 && counts.length<2;i++) await settle();
  assert.deepEqual(counts,[counts[0],counts[0]]);
  assert.deepEqual(remaining,[0]);

  globalThis.beforeYardBuild=()=>{throw new Error('fixture yard failure');};
  revision++;
  await v.plantMixWatcher.check();
  await settle();
  assert.equal(v.yardError?.message,'fixture yard failure');
  assert.equal(counts.length,2,'a failed build leaves the current bake attached');

  let release;
  globalThis.beforeYardBuild=()=>{delete globalThis.beforeYardBuild;return new Promise(resolve=>{release=resolve;});};
  revision++;
  await v.plantMixWatcher.check();
  await settle();
  assert.equal(typeof release,'function');
  revision++;
  await v.plantMixWatcher.check();
  for(let i=0;i<20 && counts.length<3;i++) await settle();
  release();
  await settle();
  assert.deepEqual(counts,Array(3).fill(counts[0]),'only the winning rebuild remounts lighting');
  assert.deepEqual(remaining,[0,0]);
 } finally {delete globalThis.beforeYardBuild;v?.dispose();globalThis.fetch=saved;}
});
await test('mounted_stalled_initial_read_has_deadline_then_recovers',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const saved=globalThis.fetch,any=AbortSignal.any;
 location.search='?test=1';
 try{for(const fallback of [false,true]){
  if(fallback)AbortSignal.any=undefined;
  let reads=0,firstSignal,v,deadline,later,firstAborted=false;
  const p=plan();
  globalThis.fetch=async(url,init)=>{
   if(!String(url).endsWith('api/house/twin/plants'))return new Response('',{status:404});
   reads++;if(reads===1){firstSignal=init.signal;firstSignal.addEventListener('abort',()=>{firstAborted=true;});setTimeout(()=>document.dispatchEvent(new CustomEvent('chf-server-update')),30);return new Promise(()=>{});}
   assert.equal(init.signal.aborted,false,'later read has no expired initial deadline');
   if(reads===2)return new Promise(resolve=>{later=()=>resolve(new Response(JSON.stringify({revision:1,species:registry()})));});
   return new Response(JSON.stringify({revision:1,species:registry()}));
  };
  try{
   v=await Promise.race([mountTwin(new Element(),{plan:p,kit:{materials:{}},tier:'high',bake:false}),
    new Promise((_,reject)=>{deadline=setTimeout(()=>reject(new Error('mount waited beyond species deadline')),10000);})]);
   assert.equal(firstAborted,true,'first read aborts before mount resolves');
   assert.equal(firstSignal.aborted,true);assert.deepEqual(v.plantSpecies,{});
   assert.equal(reads,2,'queued refresh starts without holding the first build');
   const before=objects(v.scene.getObjectByName('yard'));
   const refreshed=v.plantWatcher.check();later();await refreshed;await settle();const after=objects(v.scene.getObjectByName('yard'));
   assert.notEqual(after[0],before[0]);assert.equal(after[3],before[3]);assert.equal(after[0].userData.seasonKind,'evergreen');
  }finally{clearTimeout(deadline);v?.dispose();AbortSignal.any=any;}
 }}finally{globalThis.fetch=saved;AbortSignal.any=any;}
});
await test('later_stalled_read_deadline_unwedges_watcher_and_initial_warn_once',async()=>{
 const {watchPlantSpecies}=await import(file('static/twin/plant_watch.js'));
 const nativeTimeout=AbortSignal.timeout,nativeAny=AbortSignal.any,nativeTimer=globalThis.setTimeout,nativeWarn=console.warn;
 const deadlines=[],warnings=[];let reads=0,refreshes=0,revision=1;
 // Accelerate the actual deadline signal while asserting its production duration.
 // Node does not keep its event loop alive for AbortSignal.timeout by itself.
 const keepAlive=nativeTimer(()=>{},1000);
 AbortSignal.timeout=ms=>{deadlines.push(ms);return nativeTimeout(30);};
 console.warn=(...args)=>warnings.push(args.join(' '));
 const view={refreshPlants:async()=>refreshes++};let watch;
 try{
  watch=watchPlantSpecies(view,{api:async()=>{reads++;if(reads<3)return new Promise(()=>{});return new Response(JSON.stringify({revision:revision++,species:registry()}));}});
  await watch.ready;assert.deepEqual(view.plantSpecies,{});assert.equal(warnings.length,1);assert.match(warnings[0],/^Plant species /);
  await watch.check();assert.equal(reads,2);assert.equal(warnings.length,1,'later timeout is quiet');
  await watch.check();assert.equal(reads,3);assert.equal(refreshes,1);assert.ok(view.plantSpecies.A);
  assert.deepEqual(deadlines,[3000,15000,15000]);
  // Race the response body too: headers arriving cannot keep busy set forever.
  watch.stop();let bodyReads=0;
  watch=watchPlantSpecies(view,{api:async()=>++bodyReads===1?new Response(JSON.stringify({revision:1,species:registry()})):{ok:true,status:200,json:()=>new Promise(()=>{})}});
  await watch.ready;await watch.check();assert.equal(bodyReads,2);await watch.check();assert.equal(bodyReads,3);
  watch.stop();let fallbackReads=0;const fallbackDeadlines=[];
  AbortSignal.any=undefined;
  globalThis.setTimeout=(fn,ms,...args)=>{if(ms===3000||ms===15000){fallbackDeadlines.push(ms);return nativeTimer(fn,20,...args);}return nativeTimer(fn,ms,...args);};
  watch=watchPlantSpecies(view,{api:async()=>++fallbackReads===2?new Promise(()=>{}):new Response(JSON.stringify({revision:fallbackReads,species:registry()}))});
  await watch.ready;await watch.check();await watch.check();assert.equal(fallbackReads,3);
  assert.deepEqual(fallbackDeadlines,[3000,15000,15000],'fallback reads keep the same finite deadlines');
 }finally{clearTimeout(keepAlive);watch?.stop();AbortSignal.timeout=nativeTimeout;AbortSignal.any=nativeAny;globalThis.setTimeout=nativeTimer;console.warn=nativeWarn;}
});
await test('species_thumbnail_uses_options_and_revision',async()=>{
 const previews=[];
 registerHooks({resolve(spec,ctx,next){
  if(spec==='../model_thumbnails.js'&&ctx.parentURL.endsWith('/editor/library.js'))return {url:data(`export function createThumbnailRenderer(){return {render:tree=>{globalThis.speciesPreviews.push(tree);return Promise.resolve('picture');},dispose(){}};}`),shortCircuit:true};
  return next(spec,ctx);
 }});
 globalThis.speciesPreviews=previews;
 const {createThumbnails}=await import(file('static/twin/editor/library.js'));
 const thumbs=createThumbnails({}),entry={id:'A',species:true,base:'Oak Medium',kind:'tree',revision:1};
 const deleted=[],remove=Map.prototype.delete;
 Map.prototype.delete=function(key){if(typeof key==='string'&&key.startsWith('[false,"A",'))deleted.push(JSON.parse(key));return remove.call(this,key);};
 try{
 species.setPlantSpecies({});await thumbs.picture(entry,false);assert.equal(previews.length,1);
 species.setPlantSpecies(registry());await thumbs.picture(entry,false);await thumbs.picture(entry,false);
 assert.equal(previews.length,2,'resolving an initially unknown species invalidates its fallback thumbnail');assert.equal(previews[1].options.leaves.count,30);assert.equal(previews[1].options.seed,1);
 species.setPlantSpecies({...registry(2),A:{...record('A',2),options:{leaves:{count:2}}}});
 await thumbs.picture(entry,false);assert.equal(previews.length,3);assert.equal(previews[2].options.leaves.count,2);
 assert.ok(deleted.some(key=>key[4]===1),'older resolved species thumbnail is evicted');
 species.setPlantSpecies({A:{...record('A',3),options:{}}});
 await thumbs.picture(entry,false);const unedited=previews.at(-1);
 await thumbs.picture({id:'Oak Medium',kind:'tree'},false);
 assert.deepEqual(colours(unedited),colours(previews.at(-1)),'unedited thumbnail colours match preset');
 }finally{Map.prototype.delete=remove;}
 thumbs.dispose();delete globalThis.speciesPreviews;
});
finish();
"""


def main():
    baseline = {p: subprocess.check_output(['git', 'show', '29669dbcb7cfe89636f9b2609a7b7699d5b3fe21:chauffeur/' + p], cwd=ROOT, encoding='utf-8')
                for p in ('static/twin/twin_yard.js', 'static/twin/objects.js', 'static/twin/bake/geometry_key.js')}
    plan = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'baseline': baseline, 'plan': plan}, timeout=300)
    print(out)
    return code or 0


if __name__ == '__main__':
    sys.exit(main())
