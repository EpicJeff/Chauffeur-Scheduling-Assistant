"""Bed mix scene entry points, real geometry and measured viewer batching."""
from pathlib import Path
import ast
import marshal
import sys
from unittest.mock import patch
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const rendererCost={live:0,max:0,made:0,disposed:0,lost:0,renders:0,onRender:null};
const BaseRenderer=globalThis.Renderer;
globalThis.Renderer=class extends BaseRenderer {
 constructor(...args){super(...args);rendererCost.made++;rendererCost.live++;rendererCost.max=Math.max(rendererCost.max,rendererCost.live);}
 render(...args){rendererCost.renders++;rendererCost.onRender?.();return super.render?.(...args);}
 dispose(){rendererCost.disposed++;super.dispose();}
 forceContextLoss(){rendererCost.lost++;rendererCost.live--;super.forceContextLoss();}
};
const THREE=await import('three');
registerHooks({resolve(spec,ctx,next){
 if(spec==='./twin_library.js')return {url:data(`export * from '${file('static/twin/twin_library.js')}'; import {loadModel as real} from '${file('static/twin/twin_library.js')}'; export const loadModel=(...args)=>globalThis.bedTestLoadModel?globalThis.bedTestLoadModel(...args):real(...args);`),shortCircuit:true};
 return next(spec,ctx);
}});
THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
const yard=await import(file('static/twin/twin_yard.js'));
const mixes=await import(file('static/twin/plant_mixes.js'));
const species=await import(file('static/twin/plant_species.js'));
const {bedPlantRecords}=await import(file('static/twin/bed_plants.js'));
const {authoredGeometry}=await import(file('static/twin/bake/geometry_key.js'));
const {FT}=await import(file('static/twin/twin_generator.js'));
const {BED_SLAB_TOP_FT}=await import(file('static/twin/yard_surface_constants.js'));
const {Tree}=await import('@dgreenheck/ez-tree');
window.location={href:'http://house.test/house/twin'};window.chfBase='../';
const rect=(x,y,w,d)=>[[x,y],[x+w,y],[x+w,y+d],[x,y+d]];
const row=(id,plant)=>({id,plant,height_ft:[2,3],width_ft:[2,3],depth_ft:[2,3],weight:1,clump:[1,1]});
const mix={id:'mix-test',revision:1,fill:.8,inset_ft:.5,rows:[row('a',{preset:'Bush 1'}),row('b',{preset:'Bush 2'}),row('c',{species:'species'}),row('d',{preset:'Bush 3'})]};
species.setPlantSpecies({species:{id:'species',revision:1,base:'Bush 1',season:'deciduous',options:{branch:{levels:1},leaves:{count:10}}}});
mixes.setPlantMixes([mix]);
const plan=()=>({buildings:[],site:{beds:[{id:'bed',polygon:rect(0,0,15,10),elevation:2,plants:{mix:mix.id,seed:1}}]}});
const meshes=o=>{const out=[];o.traverse(m=>{if(m.isMesh)out.push(m);});return out;};
const beds=o=>o.children.filter(m=>m.userData.bedPlantsFor);
const {disposeObject:disposeYard}=await import(file('static/twin/twin_library.js'));
const releaseRoot=(root,keep=new Set())=>{const retired=root.userData.releasePlants(keep);disposeYard(root,{keepMaterials:keep,skipMaterials:retired});};
const build=(p,t='high',viewing=false,previous=null)=>yard.buildYard(p,{materials:{}},t,{viewing,previous,canPrebake:()=>false});
await test('viewer_waits_to_start_lighting_without_holding_the_house',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const nativeTimeout=globalThis.setTimeout,nativeClear=globalThis.clearTimeout,nativeFetch=globalThis.fetch;
 const turn=()=>new Promise(resolve=>nativeTimeout(resolve,10));
 try{for(const scenario of ['late','offline','refused','empty']){
  let reads=0,ready=false,view;const starts=[],timers=new Map();
  globalThis.setTimeout=(fn,ms,...args)=>{
   if(![1000,2000,4000,8000,15000,30000].includes(ms))return nativeTimeout(fn,ms,...args);
   const token={};timers.set(token,{fn,ms});return token;
  };
  globalThis.clearTimeout=id=>{if(!timers.delete(id))nativeClear(id);};
  const fire=ms=>{
   const timer=[...timers].find(([,t])=>t.ms===ms);
   assert.ok(timer,`${scenario} schedules ${ms} ms`);
   timers.delete(timer[0]);timer[1].fn();
  };
  globalThis.fetch=async url=>{
   if(String(url).endsWith('/plants'))return new Response(JSON.stringify({revision:1,species:{}}));
   if(!String(url).endsWith('/plant-mixes'))return new Response('',{status:404});
   reads++;
   if(scenario==='refused')return new Response('',{status:403});
   if(scenario==='offline'||scenario==='late'&&!ready)throw new TypeError('offline');
   return new Response(JSON.stringify({revision:1,mixes:scenario==='late'?{[mix.id]:mix}:{}}));
  };
  try{
   view=await mountTwin(new Element(),{plan:plan(),kit:{materials:{}},tier:'high',liveUpdates:false,
     bake:{mount(v){starts.push(beds(v.scene.getObjectByName('yard')).length);}}});
   if(['refused','empty'].includes(scenario)){assert.deepEqual(starts,[0]);assert.equal(reads,1);continue;}
   assert.ok(view.scene.getObjectByName('yard'),'the house has mounted during the mix retry');
   assert.deepEqual(starts,[]);
   if(scenario==='late'){
    ready=true;fire(1000);
    for(let i=0;i<100&&!starts.length;i++)await turn();
    assert.deepEqual(starts,[1],'lighting starts once, after the yard has its bed plants');
    assert.equal(reads,2);
   }else{
    for(const delay of [1000,2000,4000,8000,15000]){
     fire(delay);await turn();assert.deepEqual(starts,[]);
    }
    fire(30000);await turn();
    assert.deepEqual(starts,[0],'the deadline releases lighting once when retries never succeed');
    assert.ok([...timers.values()].some(t=>t.ms===15000),'keep retrying after the deadline');
   }
  }finally{view?.dispose();}
 }}finally{
  globalThis.setTimeout=nativeTimeout;globalThis.clearTimeout=nativeClear;globalThis.fetch=nativeFetch;
  mixes.setPlantMixes([mix]);
  species.setPlantSpecies({species:{id:'species',revision:1,base:'Bush 1',season:'deciduous',options:{branch:{levels:1},leaves:{count:10}}}});
 }
});
await test('records_missing_mix_blockers_circles_and_memo',()=>{
 const p=plan();assert.deepEqual(bedPlantRecords(p,{}),[]);
 const first=bedPlantRecords(p,mixes.plantMixMap());assert.ok(first[0].plants.length>10);
 assert.equal(bedPlantRecords(p,mixes.plantMixMap()),first);
 p.site.hardscape=[{polygon:rect(0,0,15,10)}];assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);
 p.site.hardscape=[{kind:'path',points:[[0,5],[15,5]],width:12}];assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);
 delete p.site.hardscape;p.site.pool={polygon:rect(0,0,15,10)};assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);delete p.site.pool;
 p.site.porches=[{polygon:rect(0,0,15,10)}];assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);delete p.site.porches;
 p.site.yard_rooms=[{id:'yard',polygon:rect(2,1,10,8)}];
 p.site.devices=[{id:'device',device:'yard-device',host:{yard_room:'yard',u:.5,v:.5}}];p.light_fixtures={'light.garden':[{id:'ground-light',shape:'point',ref:'ground',at:[3,5,0]}]};
 for(const plant of bedPlantRecords(p,mixes.plantMixMap())[0].plants)for(const at of [[7,5],[3,5]])assert.ok(Math.hypot(plant.at[0]-at[0],plant.at[1]-at[1])>=1);
 delete p.site.devices;delete p.light_fixtures;
 delete p.site.hardscape;p.site.planting=[{at:[7,5],height:10,scale:2}];
 for(const plant of bedPlantRecords(p,mixes.plantMixMap())[0].plants)assert.ok(Math.hypot(plant.at[0]-7,plant.at[1]-5)>=3.6);
 p.site.planting=[];p.buildings=[{position:[0,0],levels:[{id:'g',outline:rect(0,0,15,10),elevation:0}]}];
 assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);
});
await test('variants_reused_across_beds_and_rebuilds_transforms_pick_and_seasons',async()=>{
 let generated=0,a,same,b;const generate=Tree.prototype.generate;Tree.prototype.generate=function(...args){generated++;return generate.apply(this,args);};
 try{
  const p=plan();a=(await build(p)).group;const n=generated;
  same=await build(p,'high',false,a);assert.equal(generated,n,'unchanged rebuild uses cached variants');
  p.site.beds.push({...structuredClone(p.site.beds[0]),id:'bed2',polygon:rect(30,0,15,10)});
  b=(await build(p,'high',false,a)).group;
  assert.ok(generated<=16,'at most three variants plus one card per look across both beds');
  for(const bed of beds(b)){
   assert.ok(bed.isLOD);assert.equal(bed.levels.length,2);
   assert.ok(bed.levels[1].hysteresis>0);
   for(const m of meshes(bed))assert.equal(m.userData.kind,'bed');
   const high=bed.levels[0].object;high.updateMatrixWorld(true);
   for(const m of meshes(high)){assert.equal(m.userData.pieceId,bed.userData.bedPlantsFor);assert.ok(m.userData.bedPlantKey);}
   const records=bedPlantRecords(p,mixes.plantMixMap()).find(r=>r.bed.id===bed.userData.bedPlantsFor);
   const {plantCardDistance}=await import(file('static/twin/plant_card_lod.js'));
   assert.equal(bed.levels[1].distance,Math.max(120*FT,plantCardDistance(Math.max(...records.plants.map(p=>p.size[2]))*FT,.08,38)));
   for(const plant of records.plants){
    const holder=high.children.find(o=>o.userData.bedPlantKey===plant.key);assert.ok(holder);
    const box=new THREE.Box3().setFromObject(holder),size=box.getSize(new THREE.Vector3());
    assert.ok(Math.abs(box.min.y-(2+BED_SLAB_TOP_FT))<1e-5);assert.ok(Math.abs(size.y-plant.size[2])<1e-4);
    const localBox=new THREE.Box3();
    for(const mesh of meshes(holder)){
     const matrix=new THREE.Matrix4().makeRotationY(-plant.rotation*Math.PI/180).multiply(mesh.matrix);
     const geometry=mesh.geometry.clone().applyMatrix4(matrix);geometry.computeBoundingBox();localBox.union(geometry.boundingBox);geometry.dispose();
    }
    const localSize=localBox.getSize(new THREE.Vector3());assert.ok(Math.abs(localSize.x-plant.size[0])<1e-4);assert.ok(Math.abs(localSize.z-plant.size[1])<1e-4);
   }
   const carriers=bed.children.filter(o=>o.seasonLeaves);
   assert.equal(carriers.length,records.plants.filter(p=>p.look.seasonKind==='deciduous').length);
   carriers.forEach(c=>assert.ok(c.userData.plantHeight>0));
  }
 }finally{
  Tree.prototype.generate=generate;
  if(b)releaseRoot(b,new Set([...(a?.userData.materials.values()||[]),...(same?.group.userData.materials.values()||[])]));
  if(same)releaseRoot(same.group,new Set(a?.userData.materials.values()||[]));
  if(a)releaseRoot(a);
 }
});
await test('low_crossed_cards_and_high_viewer_flat_draw_cost',async()=>{
 const p=plan(),records=bedPlantRecords(p,mixes.plantMixMap())[0],low=(await build(p,'low')).group;
 assert.equal(meshes(beds(low)[0]).length,2*records.plants.length);
 releaseRoot(low);
 const counts=[];
 for(const n of [10,40]){
  const p=plan();p.site.beds[0].plants.pins=Array.from({length:n},(_,i)=>({row:'a',at:[i%10,Math.floor(i/10)],size:[1,1,1],rotation:0,seed:i}));
  mixes.setPlantMixes([{...mix,fill:0}]);
  const root=(await build(p,'high',true)).group,lod=beds(root)[0];
  await lod.userData.ensureBedPlantCards();
  counts.push(meshes(lod.levels[0].object).length);
  assert.equal(meshes(lod.levels[1].object).length,1);
  releaseRoot(root);
 }
 assert.equal(counts[0],counts[1]);mixes.setPlantMixes([mix]);
});
await test('keys_only_used_mix_and_species_revision_and_blockers',()=>{
 const plain={site:{},buildings:[]};mixes.setPlantMixes([]);const old=yard.yardPartKeys(plain,{},'high'),oldBake=authoredGeometry(plain);
 mixes.setPlantMixes([mix]);assert.deepEqual(yard.yardPartKeys(plain,{},'high'),old);assert.equal(authoredGeometry(plain),oldBake);
 const p=plan(),key=yard.yardPartKeys(p,{},'high'),bake=authoredGeometry(p);
 assert.deepEqual(mixes.plantMixRevisions(p),input.pythonMixRevisions,'Python lighting fingerprint revision shape parity');
 assert.deepEqual(JSON.parse(bake).plant_mixes,{'mix-test':1});assert.deepEqual(JSON.parse(bake).mix_species,{species:1});
 mixes.setPlantMixes([{...mix,revision:2}]);for(const part of ['plants','furniture'])assert.notEqual(yard.yardPartKeys(p,{},'high')[part],key[part]);assert.notEqual(authoredGeometry(p),bake);
 mixes.setPlantMixes([mix]);p.site.pool={polygon:rect(0,0,15,10)};assert.notEqual(yard.yardPartKeys(p,{},'high').plants,key.plants);
});
await test('lazy_cards_swap_at_world_distance_and_survive_bed_adoption',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const p=plan(),old=(await build(p,'high',true)).group,lod=beds(old)[0];
 assert.equal(meshes(lod.levels[1].object).length,0,'High defers card generation');
 p.site.beds.push({...structuredClone(p.site.beds[0]),id:'bed2',polygon:rect(30,0,15,10)});
 const next=(await build(p,'high',true,old)).group;next.userData.adoptParts();assert.ok(next.children.includes(lod));
 const keep=new Set(next.userData.materials.values());old.userData.releasePlants(keep);disposeObject(old,{keepMaterials:keep});
 next.scale.setScalar(FT);next.updateMatrixWorld(true);
 const camera=new THREE.PerspectiveCamera(),at=lod.getWorldPosition(new THREE.Vector3());camera.position.copy(at).add(new THREE.Vector3(0,0,121*FT));camera.updateMatrixWorld();
 lod.update(camera);assert.equal(lod.levels[0].object.visible,true,'near geometry remains until cards finish');
 await Promise.all(beds(next).map(b=>b.userData.ensureBedPlantCards()));lod.update(camera);
 assert.equal(Object.keys(lod.userData).includes('bedPlantWorldBox'),false,'cardsReady reset never leaves an enumerable bedPlantWorldBox');
 assert.equal(lod.levels[1].object.visible,true);assert.equal(lod.levels[0].object.visible,false);
 camera.position.copy(at);camera.updateMatrixWorld();lod.update(camera);assert.equal(lod.levels[0].object.visible,true);
 assert.ok([...next.userData.materials.keys()].some(k=>k.startsWith('plant_card:')),'adopted yard owns late card materials');
 releaseRoot(next);
});
await test('plant_stats_hand_and_bed_frustum_distance_swap_and_reuse',async()=>{
 const p=plan();p.site.planting=[{id:'hand',preset:'Bush 1',height:3,seed:1,at:[20,5]}];
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const root=(await yard.buildYard(p,{materials:{}},'high',{viewing:true,canPrebake:()=>false})).group;
 const parent=new THREE.Group();parent.scale.setScalar(FT);parent.position.set(0,200,0);parent.add(root);
 const lod=beds(root)[0],hand=root.children.find(o=>o.userData.handPlantCell);
 const beforeCards=root.userData.plantCosts.groups().reduce((n,g)=>n+g.authoredTriangles,0);
 await lod.userData.ensureBedPlantCards();
 assert.ok(root.userData.plantCosts.groups().reduce((n,g)=>n+g.authoredTriangles,0)>beforeCards,'late cards refresh the cost index');
 const costs=root.userData.plantCosts,camera=new THREE.PerspectiveCamera(38,1.5,.01,1000);
 const point=new THREE.Vector3(10,2,-5).multiplyScalar(FT).add(parent.position);
 const aim=distance=>{camera.position.copy(point).add(new THREE.Vector3(0,distance*FT,0));camera.up.set(0,0,-1);camera.lookAt(point);camera.updateMatrixWorld();};
 aim(30);costs.update(camera);const close=costs.stats();
 const n=bedPlantRecords(p,mixes.plantMixMap())[0].plants.length;
 assert.equal(close.placed,n+1);assert.equal(close.hand,1);assert.equal(close.bed,n);
 assert.equal(close.drawnNow,n+1);assert.equal(close.near,n+1);assert.equal(close.far,0);assert.ok(close.triangles>1000);
 aim(160);const traverse=root.traverse;root.traverse=()=>{throw Error('frame traversed scene');};
 try{costs.update(camera);}finally{root.traverse=traverse;}
 const fallback=costs.stats();assert.equal(fallback.near,1);assert.equal(fallback.far,n);
 assert.equal(hand.levels[0].object.visible,true,'hand trees stay visible past the card threshold until cards exist');
 await Promise.all([lod.userData.ensureBedPlantCards(),hand.userData.ensureBedPlantCards()]);
 costs.update(camera);
 const far=costs.stats();assert.equal(far.placed,n+1);assert.equal(far.near,0);assert.equal(far.far,n+1);assert.equal(far.drawnNow,n+1);
 assert.equal(hand.levels[1].object.visible,true,'hand cards replace trees once ready');
 assert.ok(far.triangles<close.triangles);assert.ok(far.draws<close.draws);
 camera.lookAt(camera.position.clone().add(new THREE.Vector3(0,10,0)));camera.updateMatrixWorld();costs.update(camera);
 assert.equal(costs.stats().drawnNow,0);assert.equal(costs.stats().triangles,0);
 aim(30);costs.update(camera);assert.deepEqual(costs.stats(),close);
 const next=(await build(p,'high',true,root)).group;next.userData.adoptParts();parent.add(next);
 next.userData.plantCosts.update(camera);assert.deepEqual(next.userData.plantCosts.stats(),close);
 const bedMeshes=meshes(beds(next)[0]);for(const mesh of bedMeshes)mesh.visible=false;
 next.userData.plantCosts.update(camera);const hidden=next.userData.plantCosts.stats();
 assert.equal(hidden.drawnNow,1);assert.equal(hidden.near,1);assert.equal(hidden.far,0);
 const handCosts=next.userData.plantCosts.groups().filter(g=>g.kind==='planting');
 assert.equal(hidden.triangles,handCosts.reduce((n,g)=>n+g.triangles,0));assert.equal(hidden.draws,handCosts.reduce((n,g)=>n+g.draws,0));
 console.log('PLANT_STATS '+JSON.stringify({close,far}));
 const keep=new Set(next.userData.materials.values());
 const retired=root.userData.releasePlants(keep);disposeObject(root,{keepMaterials:keep,skipMaterials:retired});
 const finalRetired=next.userData.releasePlants();disposeObject(next,{skipMaterials:finalRetired});
});
await test('imported_hand_costs_keep_shared_furniture_batches_and_low_geometry_near',async()=>{
 const {createPlantCosts}=await import(file('static/twin/plant_cost.js'));
 const {mergeStatic}=await import(file('static/twin/twin_generator.js'));
 const root=new THREE.Group(),material=new THREE.MeshBasicMaterial();
 for(const [i,kind] of ['planting','planting','furniture'].entries()){
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),material);mesh.position.x=i*2;
  Object.assign(mesh.userData,{kind,pieceId:'import-'+i});root.add(mesh);
 }
 mergeStatic(root);assert.equal(meshes(root).length,1);
 const p={site:{planting:[{id:'import-0',asset:'import-demo'},{id:'import-1',asset:'import-demo'}]}};
 const cost=createPlantCosts(root,p,[],'low'),camera=new THREE.PerspectiveCamera(90,1,.01,1000);
 camera.position.set(2,5,5);camera.lookAt(2,0,0);camera.updateMatrixWorld();cost.update(camera);
 assert.deepEqual(cost.stats(),{placed:2,hand:2,bed:0,drawnNow:2,near:2,far:0,triangles:24,draws:1});
 assert.equal(cost.groups().length,2);assert.deepEqual(cost.groups().map(g=>g.id),['import-0','import-1']);
 root.add(root.children[0].clone());cost.refresh();cost.update(camera);
 assert.equal(cost.stats().near,2);assert.equal(cost.stats().draws,2);assert.equal(cost.stats().triangles,48);
});
await test('hidden_bed_costs_exclude_all_visible_counts',async()=>{
 const root=(await build(plan(),'high',false)).group,camera=new THREE.PerspectiveCamera(90,1,.01,1000);
 camera.position.set(10,30,-5);camera.lookAt(10,0,-5);
 for(const mesh of meshes(beds(root)[0]))mesh.visible=false;
 root.userData.plantCosts.update(camera);const s=root.userData.plantCosts.stats();
 for(const key of ['drawnNow','near','far','triangles','draws'])assert.equal(s[key],0,key);
 releaseRoot(root);
});
await test('part_cost_reduction_labels_live_names_and_import_lod',async()=>{
 const {createPlantCosts}=await import(file('static/twin/plant_cost.js'));
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const saved=species.plantSpeciesMap();species.setPlantSpecies({...saved,'plant-display':{id:'plant-display',name:'Winter shrub'}});
 rememberImport({id:'import-display',name:'Small maple'});
 const root=new THREE.Group(),geometry=new THREE.BoxGeometry(),material=new THREE.MeshBasicMaterial();
 const bed={id:'bed-parts',name:'Original',plants:{fill:.5}},plants=[{at:[0,0],size:[1,1,1],look:{preset:'Bush 1'},pinned:false},{at:[1,0],size:[1,1,1],look:{asset:'import-display'},pinned:true}];
 for(const yardPart of ['plants','furniture']){const o=new THREE.Group();Object.assign(o.userData,{bedPlantsFor:bed.id,yardPart});o.add(new THREE.Mesh(geometry,material));root.add(o);}
 const planting=[{id:'species-hand',species:'plant-display'},{id:'model-hand',asset:'import-display'}];
 for(const p of planting){const lod=new THREE.LOD();lod.addLevel(new THREE.Mesh(geometry,material),0);lod.addLevel(new THREE.Mesh(geometry,material),1);Object.assign(lod.userData,{kind:'planting',pieceId:p.id,yardPart:'furniture'});root.add(lod);}
 const p={site:{beds:[bed],planting}},costs=createPlantCosts(root,p,[{bed,plants,mix:{fill:1}}],'high'),camera=new THREE.PerspectiveCamera(90,1,.01,1000);
 camera.position.set(0,10,10);camera.lookAt(0,0,0);costs.update(camera);
 const groups=costs.groups({...p,site:{...p.site,beds:[{...bed,name:'Renamed'}]}}),parts=groups.filter(g=>g.kind==='beds');
 assert.deepEqual(parts.map(g=>g.reducible),[true,false]);assert.ok(parts.every(g=>g.label==='Renamed'));
 assert.deepEqual(groups.filter(g=>g.kind==='planting').map(g=>g.label),['Winter shrub','Small maple']);assert.equal(costs.stats().far,0);
 species.setPlantSpecies(saved);geometry.dispose();material.dispose();
 const bake=(await yard.buildYard(plan(),{materials:{}},'high',{bakeSource:true,canPrebake:()=>false})).group;assert.equal(bake.userData.plantCosts,undefined);releaseRoot(bake);
});
await test('bed_fill_override_thins_one_bed_without_changing_shared_mix',()=>{
 const p=plan();p.site.beds.push({...structuredClone(p.site.beds[0]),id:'untouched',polygon:rect(30,0,15,10)});
 const before=bedPlantRecords(p,mixes.plantMixMap()),key=authoredGeometry(p);p.site.beds[0].plants.fill=.1;
 assert.notEqual(authoredGeometry(p),key);
 const after=bedPlantRecords(p,mixes.plantMixMap());
 assert.ok(after[0].plants.length<before[0].plants.length);assert.deepEqual(after[1].plants,before[1].plants);
 assert.equal(mixes.plantMixMap()[mix.id].fill,mix.fill);
});
await test('mix_worker_bake_key_parity_including_unresolved_species',async()=>{
 const {atlasJob}=await import(file('static/twin/bake/atlas_transport.js'));
 const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
 const map=species.plantSpeciesMap(),p=plan(),root=new THREE.Group();
 p.site.planting=[{species:'missing',preset:'Bush 1'}];
 mixes.setPlantMixes([{...mix,rows:[...mix.rows,row('missing',{species:'missing'})]}]);
 const job=atlasJob(root,p,{}),key=buildAtlas(root,p,{}).key;
 assert.equal(job.plantSpecies.missing,undefined);assert.equal(job.plantMixes[mix.id].revision,1);
 let result;globalThis.self={postMessage:value=>result=value};
 await import(file('static/twin/bake/atlas_worker.js'));mixes.setPlantMixes([]);species.setPlantSpecies({});self.onmessage({data:job});
 assert.equal(result.error,undefined);assert.equal(result.key,key);
 species.setPlantSpecies(map);mixes.setPlantMixes([mix]);delete globalThis.self;
});
await test('imported_lod_clone_keeps_one_level_for_bed_merge',async()=>{
 const {cloneBedAsset}=await import(file('static/twin/bed_plant_scene.js'));
 const lod=new THREE.LOD();for(const size of [1,2,3])lod.addLevel(new THREE.Mesh(new THREE.BoxGeometry(size,size,size),new THREE.MeshStandardMaterial()),size-1);
 lod.traverse(o=>o.userData.modelLod=true);
 for(const [tier,size] of [['high',1],['medium',2],['low',3]]){
  const clone=cloneBedAsset(lod,tier);assert.equal(meshes(clone).length,1);assert.equal(clone.isLOD,undefined);
  assert.equal(new THREE.Box3().setFromObject(clone).getSize(new THREE.Vector3()).x,size);clone.traverse(o=>assert.equal(o.userData.modelLod,undefined));
 }
});
for (const [key, path, event, module, exportName, registry] of [
 ['mixes','plant-mixes','chf-plant-mixes-changed','plant_mix_watch','watchPlantMixes',mixes.plantMixMap],
 ['species','plants','chf-plant-species-changed','plant_watch','watchPlantSpecies',species.plantSpeciesMap],
]) await test(`${key}_watcher_read_change_failure_and_stop`,async()=>{
 const watchCatalogue=(await import(file(`static/twin/${module}.js`)))[exportName];
 const viewKey=key==='mixes'?'plantMixes':'plantSpecies';
 const record=key==='mixes'?input.routeCatalogue.mixes['mix-test']:{id:'species',base:'Bush 1',revision:1};
 const changed=()=>events++;
 let revision=1, refresh=0, events=0, reads=0, failRefresh=false;
 const good=(entries={[record.id]:{...record,revision}})=>new Response(JSON.stringify({revision,[key]:entries}));
 let reply=()=>good();
 const read=async url=>{assert.equal(url,`api/house/twin/${path}`);reads++;return reply();};
 const view={async refreshPlants(){refresh++;if(failRefresh)throw new Error('refresh failed');}};
 const previous=registry();
 const watch=watchCatalogue(view,{stream:false,api:read});
 const nativeTimeout=AbortSignal.timeout;
 document.addEventListener(event,changed);
 try {
  await watch.ready;
  for(const fail of [()=>new Response('',{status:503}),()=>new Response('',{status:429}),
    ()=>new Promise(()=>{}),()=>{throw new TypeError('offline');},
    ()=>new Response('bad json'),()=>new Response(JSON.stringify({revision:99,[key]:[]})),
    ()=>new Response(JSON.stringify({revision:99,[key]:{[record.id]:null}})),
    ()=>new Response(JSON.stringify({[key]:{}}))]) {
   reply=fail;
   AbortSignal.timeout=ms=>{assert.equal(ms,15000);return nativeTimeout(5);};
   const keepAlive=setTimeout(()=>{},25);
   try { await watch.check(); } finally { clearTimeout(keepAlive); }
   assert.equal(view[viewKey][record.id].revision,1);
   assert.equal(registry()[record.id].revision,1);
   assert.equal(refresh,0);
   assert.equal(events,1);
  }
  reply=()=>good();await watch.check();assert.equal(refresh,0);
  revision++;await watch.check();assert.equal(refresh,1);assert.equal(events,2);
  revision++;failRefresh=true;await watch.check();
  assert.equal(registry()[record.id].revision,revision);assert.equal(refresh,2);assert.equal(events,2);
  failRefresh=false;await watch.check();assert.equal(refresh,3);assert.equal(events,3);
  revision++;reply=()=>good({});await watch.check();assert.deepEqual(registry(),{});assert.equal(refresh,4);
  revision++;reply=()=>good();await watch.check();assert.equal(refresh,5);
  reply=()=>new Response(null,{status:403});await watch.check();
  assert.deepEqual(registry(),{});assert.equal(refresh,6);
  const refusedAt=reads;
  reply=()=>good();await watch.check();assert.equal(reads,refusedAt+1);
  assert.equal(view[viewKey][record.id].revision,revision);assert.equal(refresh,7);
  watch.stop();
  const stoppedAt=reads;await watch.check();assert.equal(reads,stoppedAt);
 } finally {
  watch.stop();AbortSignal.timeout=nativeTimeout;document.removeEventListener(event,changed);
  if(key==='mixes')mixes.setPlantMixes(previous);else species.setPlantSpecies(previous);
 }
});
await test('imported_rows_load_once_fit_on_bed_and_batch_per_bed',async()=>{
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const asset='import-'+ 'e'.repeat(32),vertices=new Float32Array([-1,0,-1,1,0,-1,0,2,1]);
 rememberImport({id:asset,kind:'plant',model:'model.gltf',files:{'model.gltf':true,'mesh.bin':true},triangles:1,size:[2,2,2]});
 const doc={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],buffers:[{uri:'mesh.bin',byteLength:36}],bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,0,-1],max:[1,2,1]}]};
 const oldFetch=globalThis.fetch;let reads=0;
 globalThis.ProgressEvent=class{constructor(type,values){this.type=type;Object.assign(this,values);}};
 globalThis.fetch=async request=>{const url=typeof request==='string'?request:request.url;reads++;return new Response(url.includes('mesh.bin')?Buffer.from(vertices.buffer):JSON.stringify(doc));};
 try{
  mixes.setPlantMixes([{...mix,rows:[row('a',{asset})]}]);const p=plan();
  const editor=(await build(p)).group,records=bedPlantRecords(p,mixes.plantMixMap())[0];
  const bed=beds(editor)[0];assert.equal(bed.userData.yardPart,'furniture');assert.equal(meshes(bed).length,records.plants.length);
  for(const m of meshes(bed)){assert.equal(m.userData.kind,'bed');assert.equal(m.userData.pieceId,'bed');assert.ok(m.userData.bedPlantKey);}
  bed.updateMatrixWorld(true);for(const holder of bed.children){const box=new THREE.Box3().setFromObject(holder);assert.ok(Math.abs(box.min.y-(2+BED_SLAB_TOP_FT))<1e-5);}
  assert.equal(reads,2,'one glTF and one buffer fetch for all instances');
  const viewer=(await build(p,'high',true)).group;assert.equal(meshes(beds(viewer)[0]).length,1);
  releaseRoot(editor);releaseRoot(viewer);
 }finally{globalThis.fetch=oldFetch;mixes.setPlantMixes([mix]);}
});
await test('measured_150_square_foot_bed',async()=>{
 mixes.setPlantMixes([mix]);const p=plan(),q=structuredClone(p);q.site.beds[0].plants.seed=2;
 const pairs=p=>new Set(bedPlantRecords(p,mixes.plantMixMap())[0].plants.map(p=>JSON.stringify([p.look.key,p.seed%3])));
 const first=pairs(p),second=pairs(q);let generations=0,cold,warm,third,coldMs,warmMs;
 const generate=Tree.prototype.generate;
 Tree.prototype.generate=function(...args){generations++;return generate.apply(this,args);};
 try{
  const start=performance.now();cold=(await build(p,'high',true)).group;coldMs=performance.now()-start;
  assert.equal(generations,first.size,'cold build generates only placed look/variant pairs');generations=0;
  const warmStart=performance.now();warm=(await build(q,'high',true,cold)).group;warmMs=performance.now()-warmStart;
  assert.equal(generations,[...second].filter(key=>!first.has(key)).length,'seed 2 generates only previously unseen pairs');generations=0;
  third=(await build(p,'high',true,warm)).group;assert.equal(generations,0,'seed 1 reuses all its cached pairs');
 }
 finally{Tree.prototype.generate=generate;}
 const lod=beds(cold)[0],high=lod.levels[0].object;
 const triangles=meshes(high).reduce((n,m)=>n+(m.geometry.index?.count||m.geometry.attributes.position.count)/3,0);
 await lod.userData.ensureBedPlantCards();
 const far=meshes(lod.levels[1].object);
 assert.ok(meshes(high).length<=6,'High meshes stay bounded by materials');
 assert.ok(far.length<=4,'far meshes stay bounded by looks');
 assert.equal(far.reduce((n,m)=>n+(m.geometry.index?.count||m.geometry.attributes.position.count)/3,0),bedPlantRecords(p,mixes.plantMixMap())[0].plants.length*4,'four triangles per plant at distance');
 console.log('BED_COST '+JSON.stringify({plants:bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,coldYardMs:coldMs,warmYardMs:warmMs,coldHighMs:lod.userData.bedPlantCost.highMs,warmHighMs:beds(warm)[0].userData.bedPlantCost.highMs,triangles,draws:meshes(high).length,farTriangles:far.reduce((n,m)=>n+(m.geometry.index?.count||m.geometry.attributes.position.count)/3,0),farDraws:far.length,...lod.userData.bedPlantCost}));
 // The 300 ms budget is measured in the browser; wall time here swings with machine load, so this only guards gross regressions.
 assert.ok(lod.userData.bedPlantCost.highMs<=1000,'High bed cold build regression guard');
 releaseRoot(third,new Set([...cold.userData.materials.values(),...warm.userData.materials.values()]));
 releaseRoot(warm,new Set(cold.userData.materials.values()));
 releaseRoot(cold);
});
await test('shared_lazy_renderer_queue_and_completion_notification',async()=>{
 await new Promise(resolve=>setTimeout(resolve,5));
 const p=plan();p.site.beds.push(...[30,60].map((x,i)=>({...structuredClone(p.site.beds[0]),id:'extra'+i,polygon:rect(x,0,15,10)})));
 let notified=0,root;root=(await yard.buildYard(p,{materials:{}},'high',{viewing:true,canPrebake:()=>false,notify:()=>{
  notified++;
  const camera=new THREE.PerspectiveCamera();camera.position.z=10000;camera.updateMatrixWorld();root.updateMatrixWorld(true);
  for(const bed of beds(root))bed.update(camera);
 }})).group;
 const before=rendererCost.made;rendererCost.max=rendererCost.live;
 await Promise.all(beds(root).map(g=>g.userData.ensureBedPlantCards()));
 await new Promise(resolve=>setTimeout(resolve,5));
 assert.equal(rendererCost.max,1,'one shared offscreen context across beds and looks');
 assert.equal(rendererCost.made-before,1,'queue reuses one renderer until all looks finish');
 assert.equal(rendererCost.live,0);assert.equal(rendererCost.made,rendererCost.disposed);assert.equal(rendererCost.made,rendererCost.lost);
 assert.equal(notified,3,'one render notification per completed bed');
 assert.ok(beds(root).every(b=>b.levels[1].object.visible),'notification immediately renders ready cards');
 const lowPlan=plan();lowPlan.site.planting=[{id:'hand',at:[30,30],preset:'Bush 1',height:3}];
 const lowBefore=rendererCost.made,lowRoot=(await build(lowPlan,'low')).group;
 assert.ok(rendererCost.made-lowBefore<=2,'Low reuses the plants baker for hand and bed looks, including the neutral yard');
 await new Promise(resolve=>setTimeout(resolve,5));assert.equal(rendererCost.max,1);assert.equal(rendererCost.live,0);
 releaseRoot(root);releaseRoot(lowRoot);
});
await test('cached_low_and_medium_rebuilds_create_no_renderer',async()=>{
 for(const tier of ['low','medium']){
  const p=plan();if(tier==='low')p.site.planting=[{id:'hand-cached',at:[30,30],preset:'Bush 1',height:3,seed:1}];
  const first=(await build(p,tier)).group;first.userData.adoptParts();
  await new Promise(resolve=>setTimeout(resolve,5));
  const before=rendererCost.made;
  p.site.beds[0].plants.seed=17;if(p.site.planting)p.site.planting[0].at=[31,30];
  const next=(await build(p,tier,false,first)).group;
  assert.ok(meshes(beds(next)[0]).length>0,'seed change actually rebuilds bed cards');
  assert.equal(rendererCost.made,before,tier+' fully cached rebuild makes no offscreen renderer');
  assert.equal(rendererCost.live,0);assert.ok(rendererCost.max<=1);
  releaseRoot(next,new Set(first.userData.materials.values()));releaseRoot(first);
 }
});
await test('preset_material_parity_shared_editor_branches_and_wind_merge',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const {mergeStatic}=await import(file('static/twin/twin_generator.js'));
 const p=plan();p.site.planting=[{id:'hand',at:[30,30],preset:'Bush 1',height:3,seed:1000}];
 const root=(await build(p)).group,bed=beds(root)[0],hand=root.children.find(o=>o.userData.pieceId==='hand');
 const handMaterials=new Set(meshes(hand).map(m=>m.material));
 const records=bedPlantRecords(p,mixes.plantMixMap())[0];
 for(const plant of records.plants.filter(p=>p.look.preset==='Bush 1'&&!p.look.options)){
  const holder=bed.levels[0].object.children.find(o=>o.userData.bedPlantKey===plant.key);
  meshes(holder).forEach(m=>assert.ok(handMaterials.has(m.material),'presets share hand planting materials'));
 }
 const all=meshes(bed.levels[0].object),branches=all.filter(m=>m.geometry.attributes.plantBranch);
 assert.ok(new Set(branches.map(m=>m.geometry.attributes.position)).size<branches.length,'branches share variant buffers');
 const bytes=g=>Object.values(g.attributes).reduce((n,a)=>n+a.array.byteLength, g.index?.array.byteLength||0);
 const buffers=new Set(all.flatMap(m=>[...Object.values(m.geometry.attributes).map(a=>a.array.buffer),...(m.geometry.index?[m.geometry.index.array.buffer]:[])]));
 console.log('EDITOR_GEOMETRY '+JSON.stringify({beforeBytes:all.reduce((n,m)=>n+bytes(m.geometry),0),afterBytes:[...buffers].reduce((n,b)=>n+b.byteLength,0),beforeGeometries:all.length,geometryShells:new Set(all.map(m=>m.geometry)).size,uniqueBranchPositionBuffers:new Set(branches.map(m=>m.geometry.attributes.position)).size}));
 const geometries=new Set([...new Set(root.userData.materials.values())].flatMap(m=>[...m.bedVariants?.values()||[]]).flatMap(v=>v.meshes.filter(m=>!m.geometry.attributes.seasonLeaf).map(m=>m.geometry)));let disposed=0;geometries.forEach(g=>g.addEventListener('dispose',()=>disposed++));
 const shellDisposals=[];for(const m of branches)m.geometry.addEventListener('dispose',()=>shellDisposals.push(Object.keys(m.geometry.attributes)));
 mergeStatic(bed.levels[0].object);assert.equal(disposed,0,'merge never disposes variant branches');
 assert.ok(shellDisposals.length,'retired duplicate shells release their private exposure data');
 assert.ok(shellDisposals.every(keys=>keys.every(k=>k==='weatherOpen')),'shared branch GPU attributes survive shell disposal');
 for(const v of [...new Set(root.userData.materials.values())].flatMap(m=>[...m.bedVariants?.values()||[]])){
  assert.equal(v.branchInstances.size,meshes(hand).filter(m=>v.branchInstances.has(m.geometry)).length,'only hand shells remain live');assert.ok(v.retiredBranches.size<=v.meshes.filter(m=>!m.geometry.attributes.seasonLeaf).length,'retired shells are bounded per variant');
 }
 assert.ok(meshes(bed.levels[0].object).some(m=>m.geometry.attributes.plantBranch?.array.some(v=>v>0)),'branch wind retained after merging');
 disposeObject(bed,{keepMaterials:new Set(root.userData.materials.values())});assert.equal(disposed,0,'scene disposal skips variant geometry');
 const retired=root.userData.releasePlants();assert.equal(disposed,geometries.size,'variant owner eventually frees branches');
 disposeObject(root,{skipMaterials:retired});
});
await test('superseded_build_releases_only_unadopted_variants',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const p=plan(),live=(await build(p)).group;live.userData.adoptParts();
 const owners=new Set(live.userData.materials.values()),before=new Set([...owners].flatMap(m=>[...m.bedVariants?.values()||[]]));
 const originalSpecies=species.plantSpeciesMap();species.setPlantSpecies({...originalSpecies,species:{...originalSpecies.species,revision:81}});
 mixes.setPlantMixes([{...mix,revision:81}]);
 const cancelled=(await build(p,'high',false,live)).group;
 const created=[...new Set(cancelled.userData.materials.values())].flatMap(m=>[...m.bedVariants?.values()||[]]).filter(v=>!before.has(v));assert.ok(created.length>0);
 let disposed=0;created.forEach(v=>v.meshes.forEach(m=>m.geometry.addEventListener('dispose',()=>disposed++)));
 const keep=new Set(live.userData.materials.values());cancelled.userData.releasePlants(keep);disposeObject(cancelled,{keepMaterials:keep});
 assert.equal(disposed,created.reduce((n,v)=>n+v.meshes.length,0),'cancelled variants disposed once despite shared materials');
 for(const m of owners)for(const v of m.bedVariants?.values()||[])assert.ok(before.has(v),'no stale variants on live materials');
 releaseRoot(live);
 species.setPlantSpecies(originalSpecies);mixes.setPlantMixes([mix]);
});
await test('pending_sibling_variants_survive_one_build_cancellation',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const p=plan(),live=(await build(p)).group;live.userData.adoptParts();mixes.setPlantMixes([{...mix,revision:91}]);
 const first=(await build(p,'high',false,live)).group,second=(await build(p,'high',false,live)).group;
 const firstVariants=new Set([...new Set(first.userData.materials.values())].flatMap(m=>[...m.bedVariants?.values()||[]]).filter(v=>v.users.has(first)));
 assert.ok(firstVariants.size);assert.ok([...firstVariants].every(v=>v.users.has(second)),'pending siblings share cached variants');
 let disposed=0;firstVariants.forEach(v=>v.meshes.forEach(m=>m.geometry.addEventListener('dispose',()=>disposed++)));
 let keep=new Set([...live.userData.materials.values(),...second.userData.materials.values()]);
 first.userData.releasePlants(keep);disposeObject(first,{keepMaterials:keep});assert.equal(disposed,0,'other pending owner retains variant');
 second.userData.adoptParts();keep=new Set(second.userData.materials.values());live.userData.releasePlants(keep);disposeObject(live,{keepMaterials:keep});assert.equal(disposed,0);
 const finalRetired=second.userData.releasePlants();assert.equal(disposed,[...firstVariants].reduce((n,v)=>n+v.meshes.length,0));disposeObject(second,{skipMaterials:finalRetired});mixes.setPlantMixes([mix]);
});
await test('empty_generator_and_disposed_card_bake_are_quiet',async()=>{
 const {buildBedPlantScene}=await import(file('static/twin/bed_plant_scene.js'));
 const record=bedPlantRecords(plan(),mixes.plantMixMap())[0];
 const empty=await buildBedPlantScene(record,{plan:plan(),tier:'high',viewing:true,mats:new Map(),makeTree:()=>new THREE.Group(),standardTree:()=>{}});
 assert.equal(meshes(empty).length,0,'empty generator never indexes meshes[0]');
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const root=(await build(plan(),'high',true)).group,bed=beds(root)[0];
 const oldError=console.error,errors=[];console.error=(...args)=>errors.push(args);
 try{
  const camera=new THREE.PerspectiveCamera();camera.position.z=10000;camera.updateMatrixWorld();root.updateMatrixWorld(true);bed.update(camera);
  const pending=bed.userData.ensureBedPlantCards();disposeObject(bed,{keepMaterials:new Set(root.userData.materials.values())});await pending;
  assert.deepEqual(errors,[],'normal disposal does not log a bake error');
 }finally{console.error=oldError;root.userData.releasePlants();disposeObject(root);}
});
await test('late_bed_models_batch_once_notify_and_skip_disposed_targets',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const pending=[];globalThis.bedTestLoadModel=async(id,kit,onLate)=>{pending.push(onLate);return null;};
 mixes.setPlantMixes([{...mix,rows:[row('a',{asset:'import-late'})]}]);
 try{
  let notified=0;const old=(await yard.buildYard(plan(),{materials:{}},'high',{viewing:true,notify:()=>{throw new Error('disposed owner notified');}})).group;
  const root=(await yard.buildYard(plan(),{materials:{}},'high',{viewing:true,previous:old,notify:()=>notified++})).group;
  root.userData.adoptParts();const keep=new Set(root.userData.materials.values());old.userData.releasePlants(keep);disposeObject(old,{keepMaterials:keep});
  const camera=new THREE.PerspectiveCamera(90,1,.01,1000);camera.position.set(10,30,-5);camera.lookAt(10,0,-5);
  root.userData.plantCosts.update(camera);assert.equal(root.userData.plantCosts.stats().drawnNow,0);
  const makeSource=()=>new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial());
  let freed=0,materialFreed=0;const source=makeSource();source.geometry.addEventListener('dispose',()=>freed++);source.material.addEventListener('dispose',()=>materialFreed++);
  pending[0](source);assert.equal(meshes(beds(root)[0]).length,1,'one merged bed for all placements');
  assert.equal(Object.keys(beds(root)[0].userData).includes('bedPlantWorldBox'),false,'late model reset never leaves an enumerable bedPlantWorldBox');
  root.userData.plantCosts.update(camera);const costs=root.userData.plantCosts.stats();
  assert.equal(costs.drawnNow,costs.bed);assert.ok(costs.bed>0);assert.ok(costs.triangles>0);assert.equal(costs.draws,1);
  assert.equal(notified,1,'one completion notification per bed, not per plant');assert.equal(freed,1,'late source geometry released');
  assert.equal(materialFreed,0,'adopted bed retains the late source material');
  const {bakeAuthoredMaterial}=await import(file('static/twin/bake/source.js'));
  assert.ok(meshes(beds(root)[0]).every(m=>bakeAuthoredMaterial(root,m)===m.material),'late meshes capture authored bake materials');
  const dead=(await build(plan(),'high',true)).group,target=beds(dead)[0],callback=pending.at(-2);
  disposeObject(target);const late=makeSource();let released=0;late.geometry.addEventListener('dispose',()=>released++);
  callback(late);assert.equal(meshes(target).length,0,'no late placement or merge into disposed bed');assert.equal(released,1,'unused late source disposed');
  dead.userData.releasePlants();disposeObject(dead);const rootLate=makeSource();let rootFreed=0;rootLate.geometry.addEventListener('dispose',()=>rootFreed++);pending.at(-1)(rootLate);assert.equal(rootFreed,1);
  releaseRoot(root);
 }finally{delete globalThis.bedTestLoadModel;mixes.setPlantMixes([mix]);}
});
await test('bed_and_hand_leaf_meshes_match_season_attributes_and_shadow_materials',async()=>{
 const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const compile=(m,kind='standard')=>{const shader={uniforms:{},vertexShader:THREE.ShaderLib[kind].vertexShader,fragmentShader:THREE.ShaderLib[kind].fragmentShader};m.onBeforeCompile(shader,{});return shader;};
 const savedSpecies=species.plantSpeciesMap(),savedMixes=mixes.plantMixMap();
 const boxwood={id:'species-boxwood',revision:1,base:'Bush 1',kind:'boxwood',options:{branch:{levels:1},leaves:{count:10}}};
 const decSpecies={id:'species-dec',revision:1,base:'Bush 1',kind:'shrub',season:'deciduous',options:{branch:{levels:1},leaves:{count:10}}};
 species.setPlantSpecies({...savedSpecies,[boxwood.id]:boxwood,[decSpecies.id]:decSpecies});
 const parityMix={id:'mix-parity',revision:1,fill:0,inset_ft:0,rows:[
  row('p1',{preset:'Bush 1'}),row('p2',{species:decSpecies.id}),row('p3',{species:boxwood.id})]};
 mixes.setPlantMixes([parityMix]);
 try{
  for(const viewing of [false,true]){
   const p={buildings:[],site:{
    beds:[{id:'bed-parity',polygon:rect(0,0,15,10),elevation:0,plants:{mix:parityMix.id,seed:1,pins:[
     {row:'p1',at:[3,5],size:[2,2,2.5],rotation:0,seed:0},
     {row:'p2',at:[7,5],size:[2,2,2.5],rotation:0,seed:0},
     {row:'p3',at:[11,5],size:[2,2,2.5],rotation:0,seed:0},
    ]}}],
    planting:[
     {id:'hand-p1',kind:'shrub',preset:'Bush 1',at:[20,5],height:2.5,seed:1000},
     {id:'hand-p2',kind:'shrub',species:decSpecies.id,preset:'Bush 1',at:[24,5],height:2.5,seed:1000},
     {id:'hand-p3',kind:'boxwood',species:boxwood.id,preset:'Bush 1',at:[28,5],height:2.5,seed:1000},
    ]}};
   const root=(await build(p,'high',viewing)).group,scene=new THREE.Scene();scene.add(root);
   const seasons=installSeasons(scene);seasons.prepare();
   const bed=beds(root)[0],bedLeafMeshes=meshes(bed.levels[0].object).filter(m=>m.material?.name==='leaves');
   assert.equal(bedLeafMeshes.length,3,'one leaf mesh per look on '+viewing);
   const byKey=list=>new Map(list.map(m=>[m.material.userData.plantSpeciesLook||'preset',m]));
   const handLeafMeshes=meshes(root).filter(m=>m.material?.name==='leaves' && (m.userData.plantInstances || m.parent?.userData.kind==='planting'));
   if(viewing)assert.ok(handLeafMeshes.every(m=>m.isInstancedMesh && m.geometry.attributes.plantSeason));
   const handByLook=byKey(handLeafMeshes),bedByLook=byKey(bedLeafMeshes);
   for(const key of ['preset',`${decSpecies.id}@1`,`${boxwood.id}@1`]){
    const h=handByLook.get(key),b=bedByLook.get(key);assert.ok(h&&b,key+' leaf mesh present');
    assert.equal(!!b.material.userData.seasonFoliage,!!h.material.userData.seasonFoliage,key+' seasonFoliage matches hand');
    assert.equal(b.material.userData.plantWind,h.material.userData.plantWind,key+' plantWind matches hand');
    assert.equal(b.castShadow,h.castShadow,key+' castShadow matches hand');
    const ha=h.geometry.attributes.seasonLeaf,ba=b.geometry.attributes.seasonLeaf;
    assert.ok(ba&&ba.count===b.geometry.attributes.position.count,key+' seasonLeaf covers all vertices');
    const xs=attr=>[...new Set(Array.from({length:attr.count},(_,i)=>attr.getX(i)))].sort((a,c)=>a-c);
    assert.deepEqual(xs(ba),xs(ha),key+' per-leaf drop thresholds match hand seed 1000');
    assert.ok(ba.getY(0)>=0&&ba.getY(0)<1,key+' valid season hue');
    if(h.material.userData.seasonFoliage){
     assert.ok(b.customDepthMaterial&&b.customDistanceMaterial,key+' deciduous bed leaves get shadow materials');
     assert.ok(compile(b.customDepthMaterial,'depth').fragmentShader.includes('vSeasonLeaf.x>=seasonFoliage.x'),key+' depth discard');
     assert.ok(compile(b.customDistanceMaterial,'distance').fragmentShader.includes('vSeasonLeaf.x>=seasonFoliage.x'),key+' distance discard');
    }else{
     assert.equal(b.customDepthMaterial,undefined,key+' evergreen bed leaves keep plain depth material');
    }
   }
   seasons.dispose();root.userData.releasePlants();disposeObject(root);
  }
 }finally{species.setPlantSpecies(savedSpecies);mixes.setPlantMixes(Object.values(savedMixes));}
});
await test('hand_and_bed_seed_1000_share_one_card_and_dispose_every_material',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedMixes=mixes.plantMixMap(),dispose=THREE.Material.prototype.dispose;
 const made=new Set(),disposed=new Map();
 THREE.Material.prototype.dispose=function(){disposed.set(this,(disposed.get(this)||0)+1);return dispose.call(this);};
 try{
  const sharedMix={id:'shared-card',revision:1,fill:0,inset_ft:0,rows:[row('a',{preset:'Bush 1'})]};mixes.setPlantMixes([sharedMix]);
  const p={buildings:[],site:{planting:[{id:'shared-hand',preset:'Bush 1',height:3,seed:1000,at:[20,5]}],
   beds:[{id:'shared-bed',polygon:rect(0,0,15,10),plants:{mix:sharedMix.id,seed:1,pins:[{row:'a',at:[3,5],size:[2,2,3],rotation:0,seed:0}]}}]}};
  const renderer=makeLiveRenderer();
  const root=(await yard.buildYard(p,{materials:{}},'high',{viewing:true,canPrebake:()=>false,renderer})).group;
  const hand=root.children.find(o=>o.userData.handPlantCell),bed=beds(root)[0];
  await Promise.all([hand.userData.ensureBedPlantCards(),bed.userData.ensureBedPlantCards()]);
  assert.equal(renderer.stats.renderCalls,1,'concurrent hand and bed requests bake exactly once');
  const cards=[...root.userData.materials].filter(([key])=>key.startsWith('plant_card:'));
  assert.equal(cards.length,1,'one source card cache entry');
  const source=cards[0][1];assert.equal(source.userData.cardSeed,1000);
  assert.ok(meshes(bed.levels[1].object).every(m=>m.material===source),'bed uses the shared source card');
  for(const material of root.userData.materials.values())made.add(material);
  const retired=root.userData.releasePlants();disposeObject(root,{skipMaterials:retired});
  for(const material of made)assert.equal(disposed.get(material),1,'every retained material disposed once');
  assert.equal(disposed.get(source),1,'shared source card is not orphaned or double disposed');
  // A cache populated during the bake wins; the just-finished card must retire.
  const replacement=new THREE.MeshStandardMaterial({map:new THREE.Texture()});
  Object.assign(replacement.userData,{cardSeed:1000,cardAspect:1});
  const before=new Set(disposed.keys());let duplicateRoot;
  const duplicateRenderer=makeLiveRenderer({onRender:()=>duplicateRoot.userData.materials.set('plant_card:'+JSON.stringify(['Bush 1',1000]),replacement)});
  duplicateRoot=(await yard.buildYard({buildings:[],site:{planting:p.site.planting}},{materials:{}},'high',{viewing:true,canPrebake:()=>false,renderer:duplicateRenderer})).group;
  await duplicateRoot.children.find(o=>o.userData.handPlantCell).userData.ensureBedPlantCards();
  assert.equal(duplicateRoot.userData.materials.get('plant_card:'+JSON.stringify(['Bush 1',1000])),replacement);
  const redundant=[...disposed].filter(([m])=>!before.has(m)&&m.name==='plant card: Bush 1');
  assert.equal(redundant.length,1,'redundant source material disposed instead of overwritten');assert.equal(redundant[0][1],1);
  assert.equal(duplicateRenderer.stats.bakeTargets[0]&&duplicateRenderer.stats.seenTargets.get(duplicateRenderer.stats.bakeTargets[0]).disposals,1,'redundant target disposed once');
  const finalRetired=duplicateRoot.userData.releasePlants();disposeObject(duplicateRoot,{skipMaterials:finalRetired});
  assert.equal(disposed.get(replacement),1,'winning cached card disposed once at teardown');
 }finally{THREE.Material.prototype.dispose=dispose;mixes.setPlantMixes(Object.values(savedMixes));}
});
await test('legacy_plant_card_key_migration_preserves_mismatch_and_disposes_once',async()=>{
 const dispose=THREE.Material.prototype.dispose,disposed=new Map();
 THREE.Material.prototype.dispose=function(){disposed.set(this,(disposed.get(this)||0)+1);return dispose.call(this);};
 const p=()=>({buildings:[],site:{planting:[{id:'legacy-hand',preset:'Bush 1',height:3,seed:7,at:[20,5]}]}});
 const oldKey='plant_card:Bush 1',newKey='plant_card:'+JSON.stringify(['Bush 1',7]);
 try{
  for(const [label,cardSeed] of [['undefined',undefined],['matching',7]]){
   const legacy=new THREE.MeshStandardMaterial({map:new THREE.Texture()});
   legacy.userData.cardAspect=1;if(cardSeed!==undefined)legacy.userData.cardSeed=cardSeed;
   const mats=new Map([[oldKey,legacy]]),renderer=makeLiveRenderer();
   const root=(await yard.buildYard(p(),{materials:{}},'low',{viewing:true,materials:mats,renderer,canPrebake:()=>false})).group;
   assert.equal(renderer.stats.renderCalls,0,label+' legacy card avoids rebaking');
   assert.equal(mats.has(oldKey),false,label+' old look-only key removed in place');
   assert.equal(mats.get(newKey),legacy,label+' migrated to seeded key');
   assert.equal([...mats.values()].filter(m=>m===legacy).length,1,label+' retains one owner entry');
   releaseRoot(root);
   assert.equal(disposed.get(legacy),1,label+' legacy card disposed exactly once');
  }
  const mismatched=new THREE.MeshStandardMaterial({map:new THREE.Texture()});
  Object.assign(mismatched.userData,{cardAspect:1,cardSeed:99});
  const mats=new Map([[oldKey,mismatched]]),renderer=makeLiveRenderer();
  const root=(await yard.buildYard(p(),{materials:{}},'low',{viewing:true,materials:mats,renderer,canPrebake:()=>false})).group;
  assert.equal(renderer.stats.renderCalls,1,'mismatching legacy card triggers a fresh bake');
  assert.equal(mats.get(oldKey),mismatched,'mismatching legacy key is not overwritten');
  const baked=mats.get(newKey);assert.ok(baked&&baked!==mismatched,'new seeded card stored under seeded key');
  assert.equal(baked.userData.cardSeed,7);
  releaseRoot(root);
  assert.equal(disposed.get(mismatched),1,'mismatching legacy card disposed once');
  assert.equal(disposed.get(baked),1,'freshly baked seeded card disposed once');
 }finally{THREE.Material.prototype.dispose=dispose;}
});
await test('high_cards_prebake_in_idle_slots_without_crossing_distance',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedRIC=globalThis.requestIdleCallback,savedCIC=globalThis.cancelIdleCallback;
 const queue=[];let seq=0;
 globalThis.requestIdleCallback=fn=>{const id=++seq;queue.push({id,fn,cancelled:false});return id;};
 globalThis.cancelIdleCallback=id=>{const item=queue.find(q=>q.id===id);if(item)item.cancelled=true;};
 try{
  let notified=0;
  const root=(await yard.buildYard(plan(),{materials:{}},'high',{viewing:true,notify:()=>notified++})).group;
  const lod=beds(root)[0];
  assert.equal(meshes(lod.levels[1].object).length,0,'High defers card build until idle');
  assert.ok(queue.some(q=>!q.cancelled),'High schedules idle pre-bake without crossing the switch distance');
  const bakedCards=()=>[...root.userData.materials.keys()].filter(k=>k.startsWith('plant_card:')).length;
  assert.equal(bakedCards(),0,'no cards baked before first idle slot');
  const cardsPerSlot=[];
  let guard=0;
  while(queue.some(q=>!q.cancelled)&&guard++<20){
   const next=queue.find(q=>!q.cancelled);next.cancelled=true;
   const before=bakedCards();
   next.fn({didTimeout:false,timeRemaining:()=>50});
   await new Promise(r=>setTimeout(r,20));
   cardsPerSlot.push(bakedCards()-before);
  }
  assert.ok(cardsPerSlot.length>=4,'at least one idle slot per unique look');
  assert.ok(cardsPerSlot.every(n=>n<=1),'each idle slot bakes at most one look');
  assert.equal(bakedCards(),4,'all four looks baked across idle slots');
  assert.ok(meshes(lod.levels[1].object).length>0,'cards built in idle without crossing the switch distance');
  assert.ok(Number.isFinite(lod.userData.bedPlantCost.cardMs),'cardMs recorded after idle pre-bake');
  assert.ok(notified>=1,'notifies view when idle cards finish');
  root.userData.releasePlants();disposeObject(root);
 }finally{
  if(savedRIC)globalThis.requestIdleCallback=savedRIC;else delete globalThis.requestIdleCallback;
  if(savedCIC)globalThis.cancelIdleCallback=savedCIC;else delete globalThis.cancelIdleCallback;
 }
});
await test('disposal_cancels_pending_idle_card_prebake',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedRIC=globalThis.requestIdleCallback,savedCIC=globalThis.cancelIdleCallback;
 const queue=[];let seq=0,cancelled=[];
 globalThis.requestIdleCallback=fn=>{const id=++seq;queue.push({id,fn});return id;};
 globalThis.cancelIdleCallback=id=>{cancelled.push(id);};
 try{
  const root=(await yard.buildYard(plan(),{materials:{}},'high',{viewing:true})).group,lod=beds(root)[0];
  assert.ok(queue.length>=1,'idle pre-bake scheduled');
  const pendingIds=queue.map(q=>q.id);
  root.userData.releasePlants();disposeObject(root);
  assert.ok(pendingIds.some(id=>cancelled.includes(id)),'disposal cancels scheduled idle handle');
  for(const item of queue)item.fn({didTimeout:false,timeRemaining:()=>50});
  await new Promise(r=>setTimeout(r,20));
  assert.equal([...root.userData.materials.keys()].filter(k=>k.startsWith('plant_card:')).length,0,'disposed bed bakes no cards');
  assert.equal(meshes(lod.levels[1].object).length,0,'disposed bed builds no card meshes');
 }finally{
  if(savedRIC)globalThis.requestIdleCallback=savedRIC;else delete globalThis.requestIdleCallback;
  if(savedCIC)globalThis.cancelIdleCallback=savedCIC;else delete globalThis.cancelIdleCallback;
 }
});
await test('low_bed_cards_yield_between_looks',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedSetTimeout=globalThis.setTimeout;
 let yields=0;
 const yieldCountsAtRender=[];
 globalThis.setTimeout=(fn,ms,...args)=>{
  if(ms===0||ms===undefined)yields++;
  return savedSetTimeout(fn,ms,...args);
 };
 rendererCost.onRender=()=>{yieldCountsAtRender.push(yields);};
 try{
  const root=(await build(plan(),'low',true)).group;
  assert.equal(yieldCountsAtRender.length,8,'two pictures for each of four deciduous looks');
  for(let i=0;i<yieldCountsAtRender.length;i+=2){
   assert.equal(yieldCountsAtRender[i],yieldCountsAtRender[i+1],'both pictures share one bake');
   if(i)assert.ok(yieldCountsAtRender[i]>yieldCountsAtRender[i-1],`Low yielded before look ${i/2}`);
  }
  root.userData.releasePlants();disposeObject(root);
 }finally{rendererCost.onRender=null;globalThis.setTimeout=savedSetTimeout;}
});
function makeLiveRenderer({isWebGL2=true,maxSamples=8,pixelRatio=1,onCompile=null,onRender=null}={}){
 let target=null,face=0,mip=0,clearColor=new THREE.Color('#123456'),clearAlpha=.75,scissorTest=false,currentScissorTest=false;
 const viewport=new THREE.Vector4(0,0,800,600),currentViewport=new THREE.Vector4(0,0,800,600);
 const scissor=new THREE.Vector4(0,0,800,600),currentScissor=new THREE.Vector4(0,0,800,600);
 const seenTargets=new Map(),activePrograms=new Set(),seenMaterials=new Set();
 const stats={compileCalls:0,compileBuilds:0,renderCalls:0,renderBuilds:0,materialsDisposed:0,bakeTargets:[],seenTargets};
 const trackTarget=rt=>{
  if(!rt||seenTargets.has(rt))return;
  const entry={target:rt,samples:rt.samples,disposals:0};
  seenTargets.set(rt,entry);
  rt.addEventListener('dispose',()=>{entry.disposals++;});
 };
 const touchMaterials=(scene,phase)=>{
  scene.traverse(o=>{
   if(!o.isMesh||!o.material)return;
   for(const m of [].concat(o.material)){
    if(!activePrograms.has(m)){
     activePrograms.add(m);
     if(phase==='compile')stats.compileBuilds++;else stats.renderBuilds++;
     if(!seenMaterials.has(m)){
      seenMaterials.add(m);
      m.addEventListener('dispose',()=>{activePrograms.delete(m);stats.materialsDisposed++;});
     }
    }
   }
  });
 };
 const gl={
  SCISSOR_BOX:0x0C10,
  SCISSOR_TEST:0x0C11,
  isContextLost:()=>false,
  getParameter:p=>p===0x0C10?new Int32Array([currentScissor.x,currentScissor.y,currentScissor.z,currentScissor.w]):null,
  isEnabled:cap=>cap===0x0C11?currentScissorTest:false,
 };
 const renderer={
  capabilities:{isWebGL2,maxSamples},
  state:{getParameter:p=>gl.getParameter(p)},
  getContext:()=>gl,
  shadowMap:{enabled:true},
  toneMapping:THREE.ACESFilmicToneMapping,
  localClippingEnabled:true,
  clippingPlanes:[new THREE.Plane(new THREE.Vector3(0,1,0),0)],
  xr:{enabled:true},
  autoClear:false,
  getPixelRatio:()=>pixelRatio,
  setPixelRatio:v=>{pixelRatio=v;},
  getRenderTarget:()=>target,
  getActiveCubeFace:()=>face,
  getActiveMipmapLevel:()=>mip,
  setRenderTarget(rt,f=0,m=0){
   target=rt;face=f;mip=m;
   if(rt){
    trackTarget(rt);
    if([256,512].includes(rt.width)&&rt.height===512&&!stats.bakeTargets.includes(rt))stats.bakeTargets.push(rt);
    currentViewport.copy(rt.viewport);currentScissor.copy(rt.scissor);currentScissorTest=rt.scissorTest;
   }else{
    currentViewport.copy(viewport).multiplyScalar(pixelRatio).floor();
    currentScissor.copy(scissor).multiplyScalar(pixelRatio).floor();
    currentScissorTest=scissorTest;
   }
  },
  getViewport:out=>out.copy(viewport),
  getCurrentViewport:out=>out.copy(currentViewport),
  setViewport(x,y,w,h){
   if(x.isVector4)viewport.copy(x);else viewport.set(x,y,w,h);
   currentViewport.copy(viewport).multiplyScalar(target?1:pixelRatio).round();
  },
  getScissor:out=>out.copy(scissor),
  setScissor(x,y,w,h){
   if(x.isVector4)scissor.copy(x);else scissor.set(x,y,w,h);
   currentScissor.copy(scissor).multiplyScalar(target?1:pixelRatio).round();
  },
  getScissorTest:()=>scissorTest,
  setScissorTest(v){scissorTest=!!v;currentScissorTest=!!v;},
  getClearColor:out=>out.copy(clearColor),
  getClearAlpha:()=>clearAlpha,
  setClearColor(c,a=1){clearColor.set(c);clearAlpha=a;},
  clear(){},
  initRenderTarget(rt){trackTarget(rt);},
  copyTextureToTexture(){},
  async compileAsync(scene,camera){
   stats.compileCalls++;
   if(onCompile)await onCompile(scene,camera,target);
   touchMaterials(scene,'compile');
  },
  render(scene,camera){
   stats.renderCalls++;
   if(onRender)onRender(scene,camera,target);
   touchMaterials(scene,'render');
  },
  stats,
  activePrograms,
  seenMaterials,
 };
 return renderer;
}
function effectiveScissor(renderer){
 const gl=renderer.getContext();
 return Array.from(gl.getParameter(gl.SCISSOR_BOX));
}
await test('seasonal_card_views_share_framing_and_drive_the_same_uv_in_every_pass',async()=>{
 const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
 const p=plan();
 p.site.planting=[{id:'oak1',preset:'Oak Medium',height:25,at:[18,4]},
  {id:'pine',preset:'Pine Small',height:5,at:[22,4]},
  {id:'boxwood',kind:'boxwood',preset:'Oak Medium',height:5,at:[26,4]}];
 for(const viewing of [true,false]){
  const passes=[];
  const renderer=makeLiveRenderer({onRender(scene,camera,target){
   const views=camera.isArrayCamera?camera.cameras:[camera];
   passes.push(views.length);
   if(views.length===1){assert.equal(target.width,256);return;}
   assert.equal(target.width,512);assert.equal(target.height,512);
   const [leafy,bare]=views;
   assert.deepEqual(leafy.projectionMatrix.elements,bare.projectionMatrix.elements);
   assert.deepEqual(leafy.matrixWorld.elements,bare.matrixWorld.elements);
   assert.deepEqual(leafy.viewport.toArray(),[0,0,256,512]);
   assert.deepEqual(bare.viewport.toArray(),[256,0,256,512]);
   const inView=view=>meshes(scene).filter(m=>m.layers.test(view.layers));
   assert.ok(inView(leafy).some(m=>m.geometry.attributes.seasonLeaf));
   assert.deepEqual(inView(bare),inView(leafy).filter(m=>!m.geometry.attributes.seasonLeaf));
  }});
  const root=(await yard.buildYard(p,{materials:{}},'low',{viewing,renderer})).group;
  assert.equal(passes.filter(n=>n===1).length,2,'pine and evergreen override use separate single images');
  assert.equal(passes.filter(n=>n===2).length,5,'oak and four bed looks use two images');
  const seasons=installSeasons(root);seasons.prepare();
  const cardMeshes=meshes(root).filter(m=>m.material?.userData.seasonFoliage==='card');
  assert.ok(cardMeshes.some(m=>!!m.isInstancedMesh===viewing && m.material.name==='plant card: Oak Medium'));
  assert.ok(cardMeshes.some(m=>m.material.name==='plant card: Bush 1'));
  for(const m of cardMeshes){
   const uv=m.geometry.attributes.uv;
   for(let i=0;i<uv.count;i++)assert.ok(uv.getX(i)>=0&&uv.getX(i)<=1);
   for(const [mat,kind] of [[m.material,'standard'],[m.customDepthMaterial,'depth'],[m.customDistanceMaterial,'distance']]){
    const shader={...THREE.ShaderLib[kind],uniforms:{}};mat.onBeforeCompile(shader,renderer);
    assert.equal(shader.uniforms.seasonCardAtlas.value,2);
    assert.equal(mat.map,m.material.map);
    const select=shader.fragmentShader.match(/bool seasonCardBare = ([^;]+);/)[1];
    const isBare=Function('seasonCardAtlas','vSeasonLeaf','seasonFoliage','return '+select);
    const coordinate=shader.fragmentShader.match(/float u = ([^;]+);/)[1];
    const u=Function('clamp','vMapUv','inset','seasonCardBare','return '+coordinate);
    const clamp=(v,a,b)=>Math.min(b,Math.max(a,v));
    for(const presence of [0,.5,1]){
     seasons.update({presence,autumn:1,spring:1,dormancy:0});
     const current=shader.uniforms.seasonFoliage.value;
     assert.equal(current.x,presence);
     for(const threshold of [.25,.75]){
      const bare=isBare(2,{x:threshold},current);
      assert.equal(bare,threshold>=presence);
      for(const mip of [0,1,7,8])for(const x of [0,.25,.5,1]){
       const inset=2**mip/1024,value=u(clamp,{x},inset,bare),start=bare?.5:0;
       assert.ok(value>=start+inset&&value<=start+.5-inset);
      }
     }
    }
    assert.match(shader.fragmentShader,/diffuseColor.a < 0.20/);
    if(kind==='standard')assert.match(shader.fragmentShader,/if \(seasonCardSurface.x > 0.0 && !seasonCardBare\) \{[\s\S]*leafAutumn[\s\S]*seasonFoliage.z[^\n]*\n\}/);
   }
  }
  const textures=[...new Set(cardMeshes.map(m=>m.material.map))];
  const disposed=new Map();for(const t of textures)t.addEventListener('dispose',()=>disposed.set(t,(disposed.get(t)||0)+1));
  releaseRoot(root);
  for(const t of textures)assert.equal(disposed.get(t),1,'shared atlas released once');
 }
 const lone={buildings:[],site:{planting:p.site.planting.slice(0,1)}};
 const fallback=makeLiveRenderer({onRender(scene,camera){
  if(!camera.isArrayCamera)return;
  const bare=camera.cameras[1];
  meshes(scene).find(m=>m.layers.test(bare.layers)).onBeforeRender(fallback,scene,bare);
  throw Error('second picture failed');
 }});
 const root=(await yard.buildYard(lone,{materials:{}},'low',{viewing:true,renderer:fallback})).group;
 const m=meshes(root).find(o=>o.material?.userData.seasonFoliage==='card');
 assert.equal(m.material.userData.seasonCardAtlas,1,'foliage picture survives a failed bare view');
 assert.equal(fallback.stats.renderCalls,2,'one leafy fallback');
 releaseRoot(root);

 const savedSpecies=species.plantSpeciesMap();
 // An Oak preset always emits one tip leaf per branch, including at count zero.
 species.setPlantSpecies({...savedSpecies,'no-leaves':{id:'no-leaves',revision:1,base:'Pine Small',
  season:'deciduous',options:{leaves:{count:0}}}});
 try{
  const plan=structuredClone(lone);plan.site.planting[0].species='no-leaves';
  const renderer=makeLiveRenderer({onRender(_scene,camera,target){
   assert.ok(!camera.isArrayCamera);assert.equal(target.width,256);
  }});
  const root=(await yard.buildYard(plan,{materials:{}},'low',{viewing:true,renderer})).group;
  assert.equal(renderer.stats.renderCalls,1,'a species with no leaf mesh uses its existing picture');
  assert.ok(meshes(root).some(o=>o.material.userData.seasonCardAtlas===0));
  releaseRoot(root);
 }finally{species.setPlantSpecies(savedSpecies);}
});
function effectiveScissorTest(renderer){
 const gl=renderer.getContext();
 return gl.isEnabled(gl.SCISSOR_TEST);
}
await test('live_renderer_retains_warmed_materials_restores_state_and_disposes_on_release',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedRIC=globalThis.requestIdleCallback,savedCIC=globalThis.cancelIdleCallback;
 const queue=[];let seq=0;
 globalThis.requestIdleCallback=fn=>{const id=++seq;queue.push({id,fn,cancelled:false});return id;};
 globalThis.cancelIdleCallback=id=>{const item=queue.find(q=>q.id===id);if(item)item.cancelled=true;};
 const savedMixes=mixes.plantMixMap();
 const twoLookMix={id:'mix-two',revision:1,fill:0,inset_ft:0,rows:[row('a',{preset:'Bush 1'}),row('b',{preset:'Bush 2'})]};
 mixes.setPlantMixes([twoLookMix]);
 try{
  const bakeScenes=new Set();
  const r=makeLiveRenderer({isWebGL2:true,maxSamples:8,onRender(scene){
   bakeScenes.add(scene);
   const lights=scene.children.filter(o=>o.isLight);
   assert.equal(lights.length,1);
   assert.ok(lights[0].isAmbientLight);
   assert.deepEqual(lights[0].color.toArray().map(channel=>channel*lights[0].intensity/Math.PI),[1,1,1]);
   assert.match(THREE.ShaderChunk.lights_physical_pars_fragment,/irradiance \* BRDF_Lambert/);
  }});
  const callerTarget=new THREE.WebGLRenderTarget(64,64);
  const callerPlanes=[new THREE.Plane(new THREE.Vector3(1,0,0),2)];
  r.clippingPlanes=callerPlanes;
  r.setRenderTarget(callerTarget);
  r.setViewport(3,5,29,31);
  r.setScissor(1,2,13,17);
  r.setScissorTest(true);
  const p={buildings:[],site:{beds:[{id:'bed-live',polygon:rect(0,0,15,10),elevation:0,plants:{mix:twoLookMix.id,seed:1,pins:[
   {row:'a',at:[3,5],size:[2,2,2.5],rotation:0,seed:0},
   {row:'b',at:[9,5],size:[2,2,2.5],rotation:0,seed:0},
  ]}}]}};
  const beforeOffscreen=rendererCost.made;
  const root=(await yard.buildYard(p,{materials:{}},'high',{viewing:true,renderer:r,compileAsync:(s,c)=>r.compileAsync(s,c)})).group;
  const lod=beds(root)[0];
  assert.equal(rendererCost.made,beforeOffscreen,'live renderer never spins up an offscreen WebGLRenderer');
  let guard=0;
  while(queue.some(q=>!q.cancelled)&&guard++<10){
   const next=queue.find(q=>!q.cancelled);next.cancelled=true;
   next.fn({didTimeout:false,timeRemaining:()=>50});
   await new Promise(res=>setTimeout(res,20));
  }
  assert.equal(r.stats.renderCalls,2,'rendered both sequential looks on live renderer');
  assert.equal(bakeScenes.size,1,'both looks reuse the same colour bake scene');
  assert.equal(r.stats.compileCalls,1,'second look with identical shader signature skips compileAsync');
  assert.equal(r.stats.renderBuilds,0,'second look triggers zero synchronous program builds during render');
  assert.ok(r.activePrograms.size>0,'retained plain bake materials stay alive across looks');
  assert.equal(r.getRenderTarget(),callerTarget,'caller render target restored');
  assert.deepEqual(r.getCurrentViewport(new THREE.Vector4()).toArray(),[3,5,29,31],'caller effective viewport restored');
  assert.deepEqual(r.getViewport(new THREE.Vector4()).toArray(),[3,5,29,31],'caller viewport restored');
  assert.deepEqual(effectiveScissor(r),[1,2,13,17],'caller effective scissor restored');
  assert.deepEqual(r.getScissor(new THREE.Vector4()).toArray(),[1,2,13,17],'caller scissor restored');
  assert.equal(effectiveScissorTest(r),true,'caller effective scissor test restored');
  assert.equal(r.getScissorTest(),true,'caller scissor test restored');
  assert.equal(r.clippingPlanes,callerPlanes,'caller clippingPlanes restored');
  assert.equal(r.localClippingEnabled,true,'caller localClippingEnabled restored');
  assert.equal(r.xr.enabled,true,'caller xr.enabled restored');
  assert.equal(r.toneMapping,THREE.ACESFilmicToneMapping,'caller toneMapping restored');
  assert.equal(r.shadowMap.enabled,true,'caller shadowMap.enabled restored');
  assert.equal(r.autoClear,false,'caller autoClear restored');
  assert.equal(r.stats.bakeTargets.length,2,'two card targets baked');
  assert.ok(r.stats.bakeTargets.every(rt=>rt.samples===4),'High card targets request 4x MSAA');
  assert.ok(r.stats.bakeTargets.every(rt=>r.stats.seenTargets.get(rt).disposals===1),'MSAA scratch targets released after each bake');
  const pictures=[...r.stats.seenTargets.keys()].filter(rt=>rt.width>=256&&rt.height===512&&!r.stats.bakeTargets.includes(rt));
  assert.equal(pictures.length,2,'two single sample card pictures retained');
  assert.ok(pictures.every(rt=>rt.samples===0&&!rt.depthBuffer&&r.stats.seenTargets.get(rt).disposals===0),'only pictures stay alive');
  const retainedCount=r.seenMaterials.size;
  root.userData.releasePlants();disposeObject(root);
  assert.equal(r.stats.materialsDisposed,retainedCount,'retained plain bake materials disposed on yard release');
  assert.equal(r.activePrograms.size,0,'no retained bake programs remain after release');
  assert.ok(pictures.every(rt=>r.stats.seenTargets.get(rt).disposals===1),'picture targets disposed once when card textures release');
  // Null-target with DPR=2: viewport and scissor stay in logical pixel units (no double-scaling).
  const rDpr=makeLiveRenderer({isWebGL2:true,maxSamples:8,pixelRatio:2});
  rDpr.setRenderTarget(null);rDpr.setViewport(3,5,29,31);rDpr.setScissor(1,2,13,17);rDpr.setScissorTest(true);
  const rootDpr=(await yard.buildYard(p,{materials:{}},'low',{viewing:true,renderer:rDpr})).group;
  assert.equal(rDpr.getRenderTarget(),null,'null target restored');
  assert.deepEqual(rDpr.getViewport(new THREE.Vector4()).toArray(),[3,5,29,31],'DPR=2 logical viewport restored');
  assert.deepEqual(rDpr.getCurrentViewport(new THREE.Vector4()).toArray(),[6,10,58,62],'DPR=2 physical viewport restored without double scaling');
  assert.deepEqual(rDpr.getScissor(new THREE.Vector4()).toArray(),[1,2,13,17],'DPR=2 logical scissor restored');
  assert.deepEqual(effectiveScissor(rDpr),[2,4,26,34],'DPR=2 physical scissor restored without double scaling');
  assert.equal(rDpr.getScissorTest(),true,'DPR=2 scissor test restored');
  rootDpr.userData.releasePlants();disposeObject(rootDpr);
 }finally{
  mixes.setPlantMixes(Object.values(savedMixes));
  if(savedRIC)globalThis.requestIdleCallback=savedRIC;else delete globalThis.requestIdleCallback;
  if(savedCIC)globalThis.cancelIdleCallback=savedCIC;else delete globalThis.cancelIdleCallback;
 }
});
await test('live_renderer_restores_target_effective_scissor_states',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedMixes=mixes.plantMixMap();
 const oneLookMix={id:'mix-scissor',revision:1,fill:0,inset_ft:0,rows:[row('a',{preset:'Bush 1'})]};
 mixes.setPlantMixes([oneLookMix]);
 const p=()=>({buildings:[],site:{beds:[{id:'bed-scissor',polygon:rect(0,0,15,10),elevation:0,plants:{mix:oneLookMix.id,seed:1,pins:[{row:'a',at:[3,5],size:[2,2,2.5],rotation:0,seed:0}]}}]}});
 try{
  // (a) renderer scissor test on, then select a 64x64 target with scissor=[7,9,12,14] and scissorTest=true.
  const rA=makeLiveRenderer({isWebGL2:true,maxSamples:8});
  rA.setScissor(1,2,13,17);
  rA.setScissorTest(true);
  const targetA=new THREE.WebGLRenderTarget(64,64);
  targetA.scissor.set(7,9,12,14);
  targetA.scissorTest=true;
  rA.setRenderTarget(targetA);
  const rootA=(await yard.buildYard(p(),{materials:{}},'low',{viewing:true,renderer:rA})).group;
  assert.equal(rA.getRenderTarget(),targetA,'(a) caller target restored');
  assert.deepEqual(effectiveScissor(rA),[7,9,12,14],'(a) target effective scissor rect preserved');
  assert.equal(effectiveScissorTest(rA),true,'(a) target effective scissor test preserved');
  assert.deepEqual(rA.getScissor(new THREE.Vector4()).toArray(),[1,2,13,17],'(a) renderer scissor left intact');
  rootA.userData.releasePlants();disposeObject(rootA);
  // (b) select that target, then renderer.setScissorTest(false).
  const rB=makeLiveRenderer({isWebGL2:true,maxSamples:8});
  const targetB=new THREE.WebGLRenderTarget(64,64);
  targetB.scissor.set(7,9,12,14);
  targetB.scissorTest=true;
  rB.setRenderTarget(targetB);
  rB.setScissorTest(false);
  const rootB=(await yard.buildYard(p(),{materials:{}},'low',{viewing:true,renderer:rB})).group;
  assert.equal(rB.getRenderTarget(),targetB,'(b) caller target restored');
  assert.deepEqual(effectiveScissor(rB),[7,9,12,14],'(b) target effective scissor rect preserved');
  assert.equal(effectiveScissorTest(rB),false,'(b) renderer setScissorTest(false) override preserved');
  assert.equal(rB.getScissorTest(),false,'(b) renderer scissorTest stays false');
  rootB.userData.releasePlants();disposeObject(rootB);
 }finally{mixes.setPlantMixes(Object.values(savedMixes));}
});
await test('failed_live_bake_disposes_target_once_and_restores_caller_target',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedMixes=mixes.plantMixMap();
 const oneLookMix={id:'mix-fail',revision:1,fill:0,inset_ft:0,rows:[row('a',{preset:'Bush 1'})]};
 mixes.setPlantMixes([oneLookMix]);
 const p=()=>({buildings:[],site:{beds:[{id:'bed-fail',polygon:rect(0,0,15,10),elevation:0,plants:{mix:oneLookMix.id,seed:1,pins:[{row:'a',at:[3,5],size:[2,2,2.5],rotation:0,seed:0}]}}]}});
 const oldError=console.error;console.error=()=>{};
 try{
  for(const mode of ['compile_reject','render_throw']){
   const r=makeLiveRenderer({
    onCompile:mode==='compile_reject'?async()=>{throw new Error('compile boom');}:null,
    onRender:mode==='render_throw'?()=>{throw new Error('render boom');}:null,
   });
   const callerTarget=new THREE.WebGLRenderTarget(64,64);
   r.setRenderTarget(callerTarget);r.setViewport(3,5,29,31);r.setScissor(1,2,13,17);r.setScissorTest(true);
   const root=(await yard.buildYard(p(),{materials:{}},'high',{viewing:true,renderer:r,compileAsync:(s,c)=>r.compileAsync(s,c),canPrebake:()=>false})).group;
   const lod=beds(root)[0];
   await assert.rejects(()=>lod.userData.ensureBedPlantCards(),mode==='compile_reject'?/compile boom/:/render boom/);
   assert.equal(r.stats.bakeTargets.length,1,mode+' created one bake target');
   assert.equal(r.stats.seenTargets.get(r.stats.bakeTargets[0]).disposals,1,mode+' disposed failed target exactly once');
   assert.equal(r.getRenderTarget(),callerTarget,mode+' restored caller target');
   assert.deepEqual(r.getCurrentViewport(new THREE.Vector4()).toArray(),[3,5,29,31],mode+' restored caller viewport');
   assert.deepEqual(effectiveScissor(r),[1,2,13,17],mode+' restored caller scissor');
   assert.equal(effectiveScissorTest(r),true,mode+' restored caller scissor test');
   root.userData.releasePlants();disposeObject(root);
   assert.equal(r.stats.seenTargets.get(r.stats.bakeTargets[0]).disposals,1,mode+' never double-disposed target on release');
  }
 }finally{console.error=oldError;mixes.setPlantMixes(Object.values(savedMixes));}
});
await test('hidden view holds a plant-card draw already waiting on a compile',async()=>{
 const savedMixes=mixes.plantMixMap();
 const mix={id:'mix-hold',revision:1,fill:0,inset_ft:0,rows:[row('a',{preset:'Bush 1'})]};
 mixes.setPlantMixes([mix]);
 const p={buildings:[],site:{beds:[{id:'bed-hold',polygon:rect(0,0,15,10),elevation:0,plants:{mix:mix.id,seed:1,
  pins:[{row:'a',at:[3,5],size:[2,2,2.5],rotation:0,seed:0}]}}]}};
 let draw=true, root;
 const r=makeLiveRenderer({onCompile:()=>{draw=false;}});
 const callerTarget=new THREE.WebGLRenderTarget(64,64);
 r.setRenderTarget(callerTarget);
 try{
  root=(await yard.buildYard(p,{materials:{}},'max',{viewing:true,renderer:r,compileAsync:(s,c)=>r.compileAsync(s,c),
   canPrebake:()=>false,drawPlantCards:()=>draw})).group;
  await beds(root)[0].userData.ensureBedPlantCards();
  assert.equal(r.stats.compileCalls,1);
  assert.equal(r.stats.renderCalls,0);
  assert.equal(r.getRenderTarget(),callerTarget);
  assert.equal(r.stats.seenTargets.get(r.stats.bakeTargets[0]).disposals,1);
 }finally{if(root)releaseRoot(root);callerTarget.dispose();mixes.setPlantMixes(Object.values(savedMixes));}
});
await test('low_tier_cards_request_msaa_clamped_to_max_samples',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedMixes=mixes.plantMixMap();
 const oneLookMix={id:'mix-low-msaa',revision:1,fill:0,inset_ft:0,rows:[row('a',{preset:'Bush 1'})]};
 mixes.setPlantMixes([oneLookMix]);
 try{
  for(const [maxSamples,expected] of [[8,4],[2,2]]){
   const r=makeLiveRenderer({isWebGL2:true,maxSamples});
   const p={buildings:[],site:{
    planting:[{id:'hand-low',at:[25,5],preset:'Bush 2',height:3,seed:1}],
    beds:[{id:'bed-low',polygon:rect(0,0,15,10),elevation:0,plants:{mix:oneLookMix.id,seed:1,pins:[{row:'a',at:[3,5],size:[2,2,2.5],rotation:0,seed:0}]}}]}};
   const root=(await yard.buildYard(p,{materials:{}},'low',{viewing:true,renderer:r})).group;
   assert.equal(r.stats.bakeTargets.length,2,'Low baked hand and bed card targets on live renderer');
   assert.ok(r.stats.bakeTargets.every(rt=>rt.samples===expected),`Low card targets use samples=${expected} for maxSamples=${maxSamples}`);
   root.userData.releasePlants();disposeObject(root);
  }
 }finally{mixes.setPlantMixes(Object.values(savedMixes));}
});
await test('idle_bake_retries_with_backoff_and_stops_after_four_attempts',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const savedRIC=globalThis.requestIdleCallback,savedCIC=globalThis.cancelIdleCallback,savedSetTimeout=globalThis.setTimeout,savedClearTimeout=globalThis.clearTimeout,oldError=console.error;
 const idleQueue=[],timers=[],errors=[];
 let seq=0,timerId=0;
 console.error=(...args)=>errors.push(args);
 globalThis.requestIdleCallback=fn=>{const id=++seq;idleQueue.push({id,fn,cancelled:false});return id;};
 globalThis.cancelIdleCallback=id=>{const item=idleQueue.find(q=>q.id===id);if(item)item.cancelled=true;};
 globalThis.setTimeout=(fn,ms,...args)=>{
  if(ms>=1000){const id=++timerId;timers.push({id,fn,ms,cancelled:false});return id;}
  return savedSetTimeout(fn,ms,...args);
 };
 globalThis.clearTimeout=id=>{
  const item=timers.find(t=>t.id===id);
  if(item)item.cancelled=true;else savedClearTimeout(id);
 };
 const savedMixes=mixes.plantMixMap();
 const oneLookMix={id:'mix-retry',revision:1,fill:0,inset_ft:0,rows:[row('a',{preset:'Bush 1'})]};
 mixes.setPlantMixes([oneLookMix]);
 const p=()=>({buildings:[],site:{beds:[{id:'bed-retry',polygon:rect(0,0,15,10),elevation:0,plants:{mix:oneLookMix.id,seed:1,pins:[{row:'a',at:[3,5],size:[2,2,2.5],rotation:0,seed:0}]}}]}});
 const drainIdle=async()=>{
  let guard=0;
  while(idleQueue.some(q=>!q.cancelled)&&guard++<10){
   const next=idleQueue.find(q=>!q.cancelled);next.cancelled=true;
   next.fn({didTimeout:false,timeRemaining:()=>50});
   await new Promise(res=>savedSetTimeout(res,20));
  }
 };
 try{
  // Case 1: throw once, succeed on retry -> cards appear after retry.
  let attempts=0;
  const r1=makeLiveRenderer({onRender:()=>{if(++attempts===1)throw new Error('transient gpu hiccup');}});
  const root1=(await yard.buildYard(p(),{materials:{}},'high',{viewing:true,renderer:r1,compileAsync:(s,c)=>r1.compileAsync(s,c)})).group;
  const lod1=beds(root1)[0];
  await drainIdle();
  assert.equal(attempts,1,'first idle attempt ran and failed');
  assert.equal(meshes(lod1.levels[1].object).length,0,'no partial cards after failed try');
  assert.equal(timers.filter(t=>!t.cancelled).length,1,'backoff retry scheduled');
  assert.equal(timers[0].ms,1000,'first retry waits 1 s');
  const firstRetry=timers.shift();firstRetry.fn();
  await drainIdle();
  assert.equal(attempts,2,'retry attempt ran and succeeded');
  assert.ok(meshes(lod1.levels[1].object).length>0,'cards appear after retry');
  root1.userData.releasePlants();disposeObject(root1);
  // Case 2: initial attempt + 1 s, 5 s, 30 s retries -> 4 attempts, no fifth try, High stays visible.
  idleQueue.length=0;timers.length=0;errors.length=0;
  let failAttempts=0;
  const r2=makeLiveRenderer({onRender:()=>{failAttempts++;throw new Error('persistent failure');}});
  const root2=(await yard.buildYard(p(),{materials:{}},'high',{viewing:true,renderer:r2,compileAsync:(s,c)=>r2.compileAsync(s,c)})).group;
  const lod2=beds(root2)[0];
  await drainIdle();
  assert.equal(failAttempts,1);assert.equal(timers.length,1);assert.equal(timers[0].ms,1000);
  timers.shift().fn();await drainIdle();
  assert.equal(failAttempts,2);assert.equal(timers.length,1);assert.equal(timers[0].ms,5000);
  timers.shift().fn();await drainIdle();
  assert.equal(failAttempts,3);assert.equal(timers.length,1);assert.equal(timers[0].ms,30000,'third retry waits 30 s');
  timers.shift().fn();await drainIdle();
  assert.equal(failAttempts,4,'four total attempts (initial + 1 s, 5 s, 30 s)');
  assert.equal(timers.filter(t=>!t.cancelled).length,0,'no fifth retry scheduled after fourth attempt');
  assert.equal(errors.length,4,'one error logged per failed attempt');
  root2.scale.setScalar(FT);root2.updateMatrixWorld(true);
  const camera=new THREE.PerspectiveCamera(),at=lod2.getWorldPosition(new THREE.Vector3());
  camera.position.copy(at).add(new THREE.Vector3(0,0,150*FT));camera.updateMatrixWorld();
  lod2.update(camera);lod2.update(camera);
  await new Promise(res=>savedSetTimeout(res,20));
  assert.equal(failAttempts,4,'zooming out after four attempts never triggers a fifth try');
  assert.equal(errors.length,4,'no error spam on subsequent frames');
  assert.equal(lod2.levels[0].object.visible,true,'High geometry stays visible after exhaustion');
  assert.equal(lod2.levels[1].object.visible,false,'cards stay hidden after exhaustion');
  root2.userData.releasePlants();disposeObject(root2);
  // Case 3: zoom-out joining an in-flight idle compile counts a single failure and keeps full retry allowance.
  idleQueue.length=0;timers.length=0;errors.length=0;
  let compileCount=0,rejectFirst=null;
  const r3=makeLiveRenderer({onCompile:()=>{
   compileCount++;
   if(compileCount===1)return new Promise((_,reject)=>{rejectFirst=reject;});
   return Promise.reject(new Error('retry compile boom'));
  }});
  const root3=(await yard.buildYard(p(),{materials:{}},'high',{viewing:true,renderer:r3,compileAsync:(s,c)=>r3.compileAsync(s,c)})).group;
  const lod3=beds(root3)[0];
  root3.scale.setScalar(FT);root3.updateMatrixWorld(true);
  const cam3=new THREE.PerspectiveCamera(),at3=lod3.getWorldPosition(new THREE.Vector3());
  cam3.position.copy(at3).add(new THREE.Vector3(0,0,150*FT));cam3.updateMatrixWorld();
  // Start the idle compile without settling it yet.
  const firstIdle=idleQueue.find(q=>!q.cancelled);
  assert.ok(firstIdle,'idle pre-bake queued');
  firstIdle.cancelled=true;
  firstIdle.fn({didTimeout:false,timeRemaining:()=>50});
  await new Promise(res=>savedSetTimeout(res,20));
  assert.equal(compileCount,1,'idle compile started');
  assert.equal(typeof rejectFirst,'function','idle compile is in flight');
  // Zoom out while idle compile is still in flight.
  lod3.update(cam3);
  await new Promise(res=>savedSetTimeout(res,10));
  assert.equal(compileCount,1,'zoom-out joined in-flight idle bake rather than starting a parallel compile');
  // Reject the shared in-flight compile.
  rejectFirst(new Error('shared compile boom'));
  await new Promise(res=>savedSetTimeout(res,30));
  assert.equal(errors.length,1,'single rejection counts exactly one failure');
  assert.equal(timers.filter(t=>!t.cancelled).length,1,'exactly one retry timer scheduled');
  assert.equal(timers[0].ms,1000,'first retry delay is still 1 s (full retry allowance remains)');
  // Verify the full remaining retry allowance (1 s, 5 s, 30 s) still runs before exhaustion.
  timers.shift().fn();await drainIdle();
  assert.equal(compileCount,2);assert.equal(errors.length,2);assert.equal(timers.length,1);assert.equal(timers[0].ms,5000);
  timers.shift().fn();await drainIdle();
  assert.equal(compileCount,3);assert.equal(errors.length,3);assert.equal(timers.length,1);assert.equal(timers[0].ms,30000);
  timers.shift().fn();await drainIdle();
  assert.equal(compileCount,4,'all four attempts ran');
  assert.equal(errors.length,4,'four total failures before exhaustion');
  assert.equal(timers.filter(t=>!t.cancelled).length,0,'exhausted after 30 s retry');
  root3.userData.releasePlants();disposeObject(root3);
 }finally{
  console.error=oldError;
  globalThis.setTimeout=savedSetTimeout;globalThis.clearTimeout=savedClearTimeout;
  if(savedRIC)globalThis.requestIdleCallback=savedRIC;else delete globalThis.requestIdleCallback;
  if(savedCIC)globalThis.cancelIdleCallback=savedCIC;else delete globalThis.cancelIdleCallback;
  mixes.setPlantMixes(Object.values(savedMixes));
 }
});
await test('no_ric_fallback_respects_can_prebake_and_rearms_once_on_update',async()=>{
 const savedRIC=globalThis.requestIdleCallback,savedCIC=globalThis.cancelIdleCallback;
 const savedSetTimeout=globalThis.setTimeout,savedClearTimeout=globalThis.clearTimeout;
 delete globalThis.requestIdleCallback;delete globalThis.cancelIdleCallback;
 const timers=[];let seq=0;
 globalThis.setTimeout=(fn,ms)=>{const item={id:++seq,fn,ms,cancelled:false};timers.push(item);return item.id;};
 globalThis.clearTimeout=id=>{const item=timers.find(t=>t.id===id);if(item)item.cancelled=true;};
 let root=null;
 try{
  let allowed=false;
  root=(await yard.buildYard(plan(),{materials:{}},'high',{viewing:true,canPrebake:()=>allowed})).group;
  const bed=beds(root)[0];
  root.scale.setScalar(FT);root.updateMatrixWorld(true);
  const cam=new THREE.PerspectiveCamera();
  cam.position.copy(bed.getWorldPosition(new THREE.Vector3()));cam.updateMatrixWorld();
  assert.equal(timers.length,0,'zero timers armed while canPrebake is false');
  for(let i=0;i<4;i++)bed.update(cam);
  assert.equal(timers.length,0,'several update(cam) calls arm zero timers while canPrebake is false');
  allowed=true;
  bed.update(cam);
  assert.equal(timers.length,1,'first update after flipping canPrebake true arms one timer');
  assert.equal(timers[0].ms,50,'fallback timer uses 50 ms delay');
  assert.equal(timers[0].cancelled,false,'armed timer is active');
  for(let i=0;i<4;i++)bed.update(cam);
  assert.equal(timers.length,1,'more updates add no extra timers while one is armed');
  releaseRoot(root);root=null;
  assert.equal(timers[0].cancelled,true,'disposal cancels the pending fallback timer');
  for(let i=0;i<3;i++)bed.update(cam);
  assert.equal(timers.length,1,'update after dispose arms no timer');
 }finally{
  if(root)releaseRoot(root);
  if(savedRIC)globalThis.requestIdleCallback=savedRIC;else delete globalThis.requestIdleCallback;
  if(savedCIC)globalThis.cancelIdleCallback=savedCIC;else delete globalThis.cancelIdleCallback;
  globalThis.setTimeout=savedSetTimeout;globalThis.clearTimeout=savedClearTimeout;
 }
});
await test('bed_plant_pick_maps_hit_point_nearest_centre_and_bed_fill_selects_bed',async()=>{
 const {bedPlantRecords,pickBedPlantAt,bedPlantRefId}=await import(file('static/twin/bed_plants.js'));
 const {createLibrary}=await import(file('static/twin/editor/library.js'));
 const savedMixes=mixes.plantMixMap();
 const m={id:'mix-pick',revision:1,fill:0,inset_ft:0,rows:[row('a',{preset:'Bush 1'}),row('b',{preset:'Bush 2'})]};
 mixes.setPlantMixes([m]);
 try{
  const bed={id:'bed-pick',polygon:rect(0,0,20,20),plants:{mix:m.id,seed:1,pins:[
   {row:'a',at:[4,4],size:[3,3,3],rotation:0,seed:1},
   {row:'b',at:[6,4],size:[3,3,3],rotation:0,seed:2},
  ]}};
  const p={buildings:[],site:{beds:[bed]}};
  const record=bedPlantRecords(p,mixes.plantMixMap())[0];
  assert.equal(record.plants.length,2);
  // Point inside pin:0 footprint only -> pin:0
  assert.equal(pickBedPlantAt(record,[3.2,4])?.key,'pin:0');
  // Explicit hitKey from an unmerged editor mesh wins even when hit point is closer to another plant's centre
  assert.equal(pickBedPlantAt(record,[5.3,4],{hitKey:'pin:0'})?.key,'pin:0');
  // Without hitKey (merged mesh), point inside overlapping footprint closer to pin:1 -> nearest centre wins
  assert.equal(pickBedPlantAt(record,[5.3,4])?.key,'pin:1');
  // Point inside overlapping footprint closer to pin:0 -> nearest centre wins
  assert.equal(pickBedPlantAt(record,[4.7,4])?.key,'pin:0');
  // Point on empty bed fill (outside all plant footprints) -> null (selects bed instead)
  assert.equal(pickBedPlantAt(record,[15,15]),null);
  // Editor build stores bedPlantRecord non-enumerably on bed group and tags each mesh with bedPlantKey
  const editorYard=(await yard.buildYard(p,{materials:{}},'high',{viewing:false,canPrebake:()=>false})).group;
  const editorBed=beds(editorYard)[0];
  assert.equal(Object.keys(editorBed.userData).includes('bedPlantRecord'),false,'bedPlantRecord is non-enumerable');
  assert.equal(editorBed.userData.bedPlantRecord?.bed?.id,bed.id,'bed group reuses its built plant record');
  const editorKeys=new Set(meshes(editorBed).map(m=>m.userData.bedPlantKey).filter(Boolean));
  assert.deepEqual([...editorKeys].sort(),['pin:0','pin:1'],'editor meshes carry exact bedPlantKey');
  releaseRoot(editorYard);
  // Merged bed plant mesh raycast maps hit point to the right plant key (no per-plant bedPlantKey)
  const mergedYard=(await yard.buildYard(p,{materials:{}},'high',{viewing:true,canPrebake:()=>false})).group;
  const scaledRoot=new THREE.Group();scaledRoot.scale.setScalar(.3048);scaledRoot.add(mergedYard);scaledRoot.updateMatrixWorld(true);
  const bedGroup=beds(mergedYard)[0];
  assert.equal(bedGroup.userData.bedPlantRecord?.bed?.id,bed.id,'merged bed group also caches bedPlantRecord');
  const rc=new THREE.Raycaster(new THREE.Vector3(6*.3048,20*.3048,-4*.3048),new THREE.Vector3(0,-1,0));
  const meshHits=[];
  bedGroup.traverse(o=>{if(o.isMesh&&o.visible)o.raycast(rc,meshHits);});
  assert.ok(meshHits.length>0,'ray hits merged bed plant mesh');
  meshHits.sort((a,b)=>a.distance-b.distance);
  const hitPt=[meshHits[0].point.x/.3048,-meshHits[0].point.z/.3048];
  const resolved=pickBedPlantAt(record,hitPt,{hitKey:meshHits[0].object.userData.bedPlantKey});
  assert.equal(resolved?.key,'pin:1','merged mesh hit resolves to pin:1');
  assert.equal(bedPlantRefId(bed.id,resolved.key),'bed_plant:bed-pick:pin%3A1');
  // Ray on empty bed fill misses bed plant meshes completely
  const fillRc=new THREE.Raycaster(new THREE.Vector3(15*.3048,20*.3048,-15*.3048),new THREE.Vector3(0,-1,0));
  const fillHits=[];
  bedGroup.traverse(o=>{if(o.isMesh&&o.visible)o.raycast(fillRc,fillHits);});
  assert.equal(fillHits.length,0,'bed fill click does not hit bed plant meshes');
  releaseRoot(mergedYard);
 }finally{mixes.setPlantMixes(Object.values(savedMixes));}
});
finish();
"""

def main():
    sys.path.insert(0, str(ROOT))
    from services import twin_plant_mixes, twin_plants, twin_lighting_rev
    captured = []
    dumps = marshal.dumps
    def capture(value, version):
        captured.append(value)
        return dumps(value, version)
    with patch.object(twin_plant_mixes, 'get', return_value={'revision': 1, 'rows': [{'plant': {'species': 'species'}}]}), \
            patch.object(twin_plants, 'get', return_value={'revision': 1}), \
            patch.object(twin_lighting_rev.marshal, 'dumps', side_effect=capture):
        twin_lighting_rev.lighting_fingerprint({'site': {'beds': [{'plants': {'mix': 'mix-test'}}]}})
    # Execute the real route function without importing main's startup/services.
    route = next(n for n in ast.parse((ROOT / 'main.py').read_text(encoding='utf-8')).body
                 if isinstance(n, ast.FunctionDef) and n.name == 'house_twin_plant_mixes')
    route.decorator_list = []
    namespace = {}
    exec(compile(ast.Module(body=[route], type_ignores=[]), 'main.py', 'exec'), namespace)
    with patch.object(twin_plant_mixes, 'catalogue', return_value={'revision': 1, 'mixes': [{'id': 'mix-test', 'revision': 1}]}):
        catalogue = namespace['house_twin_plant_mixes']()
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'pythonMixRevisions': captured[-1][1], 'routeCatalogue': catalogue}, timeout=300)
    print(out)
    return 1 if code is None else code

if __name__ == '__main__':
    sys.exit(main())
