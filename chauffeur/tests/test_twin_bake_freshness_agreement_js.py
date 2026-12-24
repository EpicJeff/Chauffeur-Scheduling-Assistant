"""Complete manifest signing and idle editor/pressed runner agreement, per light kind."""
import sys
import test_twin_bake_runtime_js as R

DRIVER = R.RUNTIME_SETUP + r"""
const {lightSource,reachLights}=await import(file('static/twin/bake/reach.js'));
const {cheapSignatures,lightFreshness,lightOccluders}=await import(file('static/twin/bake/freshness.js'));
const {GRID_MASK_RULE}=await import(file('static/twin/bake/grid_layout.js'));
const {copyInputs,placedCopies}=await import(file('static/twin/bake/model_occluders.js'));
const output=d=>d.host.querySelectorAll('output')[0];
const opts=extra=>({mode:'manual',display:false,poll:0,host:new Node('div'),view:{round:42},...extra});
const ready=d=>until(()=>/^Lighting /.test(output(d)?.textContent),'editor inspection ready');
const at=k1.at, point=(id,dx=0)=>({id,shape:'point',ref:'absolute',at:[at[0]+dx,at[1],at[2]]});
await check('plant_receipt_renews_without_render_and_tracks_used_records',async()=>{
 const {setPlantSpecies}=await import(file('static/twin/plant_species.js'));
 const {setPlantMixes}=await import(file('static/twin/plant_mixes.js'));
 const plan=structuredClone(job.plan);
 plan.site={...plan.site,beds:[{id:'bed',plants:{mix:'mix-test'}}]};
 const species={'plant-test':{id:'plant-test',revision:1}};
 const mixes={'mix-test':{id:'mix-test',revision:1,rows:[{plant:{species:'plant-test'}}]}};
 setPlantSpecies(species);setPlantMixes(mixes);
 const d=await context('high',null,[k1],opts({plan,view:{round:42,plantSpeciesLoaded:true,plantMixesLoaded:true}}));
 try{
  await ready(d);await d.controller.start();
  const key=d.controller.state().key,m=d.server.manifests.get(key);
  assert.equal(m.complete,true);
  assert.deepEqual(m.plantRevisions,{plant_mixes:{'mix-test':1},mix_species:{'plant-test':1}});
  const up=()=>assert.match(output(d).textContent,/^Lighting is up to date/);
  const changed=()=>assert.match(output(d).textContent,/A plant or bed mix changed/);
  up();
  d.view.plantMixesLoaded=false;await d.controller.refresh();assert.match(output(d).textContent,/^Checking/);
  d.view.plantMixesLoaded=true;await d.controller.refresh();up();
  setPlantSpecies({...species,unrelated:{id:'unrelated',revision:9}});d.controller.plantsChanged();up();
  setPlantSpecies({'plant-test':{...species['plant-test'],revision:2}});d.controller.plantsChanged();changed();
  const viewer=await context('high',d.server,[k1],{plan,mode:'readonly',parent:true,poll:0});
  try{
   await until(()=>viewer.controller.status().state==='missing','the changed species requests a different atlas');
   assert.equal(viewer.controller.isFresh(k1.device),false);changed();
  }finally{viewer.controller.stop();}
  setPlantSpecies(species);setPlantMixes({'mix-test':{...mixes['mix-test'],revision:2}});d.controller.plantsChanged();changed();
  setPlantMixes(mixes);
  m.plantRevisions={plant_mixes:{'mix-test':null},mix_species:{}};
  await d.controller.refresh();changed();
  delete m.plantRevisions;await d.controller.refresh();
  assert.match(output(d).textContent,/Plants may have changed since this bake/);
  const since=d.server.calls.length, baked=d.controller.state().baked;
  await d.controller.start();
  assert.deepEqual(d.controller.state().baked,baked);
  assert.ok(d.server.writes(since).every(c=>!c.path.endsWith('.png')));
  assert.ok(d.server.manifests.get(key).plantRevisions);up();
 }finally{d.controller.stop();setPlantSpecies({});setPlantMixes({});}
});
const cases=[
 ['room',[k1],{}],
 ['yard',[{device:'yard',yard:true,room:'yard-test',at:[...at]}],{}],
 ['absolute',[],{}],
 ['point',[],{light_fixtures:{'light.point':[point('p')]}}],
 ['line',[],{light_fixtures:{'light.line':[{id:'l',shape:'line',ref:'absolute',path:[at,[at[0]+2,at[1],at[2]]],width_in:1,facing:'down'}]}}],
 ['rect',[],{light_fixtures:{'light.rect':[{id:'r',shape:'area',ref:'absolute',at,size_ft:[2,2],facing:'down'}]}}],
 ['sum',[],{light_fixtures:{'light.sum':[point('s1'),point('s2',1)]}}],
];
for(const [kind,markers,fixtureLayout] of cases) await check('complete_'+kind+'_agrees',async()=>{
 const d=await context('high',null,markers,opts({fixtureLayout}));
 try{
  if(kind==='absolute'){
   const mat=new THREE.MeshStandardMaterial();mat.userData.objectLight={id:'test-lamp',fire:true,fireLightAt:[0,0,0]};
   const mesh=new THREE.Mesh(new THREE.BoxGeometry(.1,.1,.1),mat),group=new THREE.Group();
   group.position.set(at[0],at[2],-at[1]);group.add(mesh);d.out.root.add(group);
  }
  await ready(d);await d.controller.start();
  const key=d.controller.state().key,m=d.server.manifests.get(key);
  assert.equal(m?.complete,true,'bake wrote a complete signed manifest');
  const inputs=bakeLights({...liveLayout(markers),...fixtureLayout},d.out.root,d.view.plan);
  assert.equal(inputs.length,1);const l=inputs[0],entry=m.lights[l.device];
  assert.ok(entry,'fixture must bake a channel, not settle as real-time');
  const source=lightSource(d.view.plan,l),copies=[{id:'furniture:boundary',asset:'chair',at:[source.source.x+source.range+4.8,source.source.y,source.source.z],rot:[0,0,0],scale:[1,1,1],castsShadow:true}];
  const clean=gen.buildTwin(d.view.plan,job.kit,'high');await clean.ready;const atlas=buildAtlas(clean.root,d.view.plan,job.layout);assert.equal(atlas.key,key,'same neutral key');
  const [reached]=reachLights(atlas.room,[l]);
  assert.deepEqual(lightOccluders(d.view.plan,reached,copies),lightOccluders(d.view.plan,l,copies),kind+' authored/reached range hashes agree at the model boundary');
  assert.equal(entry.cheap,cheapSignatures(inputs,m.ownership,m.lights)[l.device],kind+' signed cheap stamp');
  if(kind==='sum')assert.ok(entry.scale>0,'sum has a rendered scale');
  const baker=B.createBaker(d.view,{renderer:d.renderer,atlas,layout:job.layout,lights:inputs,api:d.server.api,
   codec:{encode:async j=>B.encodePage(E,j),decode:async bytes=>B.decodePage(T,bytes)}});
  assert.deepEqual(await baker.staleLights(),[],kind+' runner is current');
  await d.controller.refresh();
  assert.deepEqual(d.controller.state().stale,[],kind+' editor is current after the same complete bake');
  assert.deepEqual(d.controller.state().staleGrids,[],kind+' grid is current');
  // The stored model-shadow receipt is independent of key/location/page stamps.
  // This is the old stuck state: the strip rejects it, but the runner skips it.
  entry.occluders='outdated-model-shadow-receipt';
  await d.controller.refresh();assert.deepEqual(d.controller.state().stale,[l.device]);
  const repair=B.createBaker(d.view,{renderer:d.renderer,atlas,layout:job.layout,lights:inputs,api:d.server.api,
   codec:{encode:async j=>B.encodePage(E,j),decode:async bytes=>B.decodePage(T,bytes)}});
  assert.deepEqual(await repair.staleLights(),[l.device],kind+' runner must repair the strip-stale shadow receipt');
  assert.equal(await repair.bakeNext(),l.device);await repair.settle();await d.controller.refresh();
  assert.deepEqual(d.controller.state().stale,[],kind+' repaired receipt settles the strip');
  assert.deepEqual(await repair.staleLights(),[],kind+' remains current after settle releases caches');
  if(kind==='sum'){
   const saved=d.server.manifests.get(key);delete saved.lights[l.device].scale;delete saved.lights[l.device].gridRule;
   await d.controller.refresh();assert.deepEqual(d.controller.state().stale,[l.device]);
   const sum=B.createBaker(d.view,{renderer:d.renderer,atlas,layout:job.layout,lights:inputs,api:d.server.api,
    codec:{encode:async j=>B.encodePage(E,j),decode:async bytes=>B.decodePage(T,bytes)}});
   assert.deepEqual(await sum.staleLights(),[l.device]);const since=d.server.calls.length;
   assert.equal(await sum.bakeNext(),l.device);await sum.settle();
   assert.ok(d.server.writes(since).some(c=>c.path.endsWith('.png')),'unset scale requires pages, never grid-only');
   assert.ok(d.server.manifests.get(key).lights[l.device].scale>0);await d.controller.refresh();assert.deepEqual(d.controller.state().stale,[]);
  }
 }finally{d.controller.stop();}
});
await check('absolute_lamp_without_receivers_keeps_its_metre_occluder_range',()=>{
 const light={device:'object:lamp',absolute:true,at:[0,0,0],range:18};
 const plan={site:{furniture:[{id:'boundary',kind:'chair',at:[33,0]}]}};
 const room={plan,charts:[],rooms:[],packBanks:()=>[]};
 const [reached]=reachLights(room,[light]);
 assert.deepEqual(reached.receivers,[]);
 assert.equal(reached.range,18*FT);
 const copies=placedCopies(plan),inputs=copyInputs();
 const strip=lightOccluders(plan,light,copies,inputs);
 assert.ok(strip.current,'the boundary model contributes at the full 18 ft range');
 assert.equal(lightOccluders(plan,{...light,range:reached.range},copies,inputs).current,'',
  'another feet-to-metres conversion would lose the boundary model');
 assert.deepEqual(lightOccluders(plan,reached,copies,inputs),strip);
 const {receivers,...withoutReceivers}=reached;
 const runner=B.bakeLayout({room},job.layout,[withoutReceivers]);
 assert.equal(runner.lights[0].range,18*FT);
 assert.equal(runner.lights[0].occluders,strip.current,'the packed runner and idle strip hash the same model');
});
await check('every_freshness_reason_and_exact_proof',()=>{
 const light={device:'test',kind:3},entry={key:'k',location:'loc',channel:0,scale:1,pages:[0],cheap:'c',occluders:'shadow',grid:'g',gridLayout:'layout',gridRule:GRID_MASK_RULE};
 const base={light,entry,expected:{...entry},manifest:{lights:{test:entry}},cheap:'c',occluders:{current:'shadow',legacy:''},present:new Set([0]),pageErrors:new Set(),gridLayout:'layout',presentGrids:new Set(['g'])};
 assert.deepEqual(lightFreshness(base),{fresh:true,gridFresh:true,reason:null});
 for(const [reason,extra] of [
  ['never baked',{entry:null}],['model shadows changed',{occluders:{current:'changed'}}],
  ['page missing',{present:new Set()}],['page damaged',{pageErrors:new Set([0])}],
  ['scale missing',{entry:{...entry,scale:undefined}}],['re-bake pending',{forceRound:'force'}],
  ['grid out of date',{presentGrids:new Set()}],['inputs changed',{expected:{...entry,key:'new'}}],
  ['inputs changed',{expected:undefined,currentInputs:false}],['inputs changed',{expected:undefined,cheap:'changed'}]
 ])assert.equal(lightFreshness({...base,...extra}).reason,reason);
});
await check('one_step_never_renews_another_lights_stale_shadow_receipt',async()=>{
 const d=await context('high',null,null,opts());
 try{
  await ready(d);await d.controller.start();const key=d.controller.state().key,m=d.server.manifests.get(key);
  m.lights.k1.occluders='stale-first';m.lights.c1.occluders='stale-last';await d.controller.refresh();
  assert.deepEqual(d.controller.state().stale,['k1','c1']);
  await d.controller.start();assert.deepEqual(d.controller.state().baked.slice(4),['k1','c1']);
  assert.equal(d.server.manifests.get(key).complete,true);assert.deepEqual(d.controller.state().stale,[]);
 }finally{d.controller.stop();}
});
await check('editor_resume_preserves_finished_channels_after_manifest_401',async()=>{
 let denied=false;
 const d=await context('high',null,null,opts({api:(path,init,next)=>{
  if(!denied&&init?.method==='PUT'&&/bakes\/[0-9a-f]+$/.test(path)&&Object.keys([...d.server.manifests.values()][0]?.lights||{}).length===2){
   denied=true;return Promise.resolve(new Response('',{status:401}));
  }
  return next(path,init);
 }}));
 try{
  await ready(d);await d.controller.start();assert.ok(denied);assert.equal(d.controller.state().paused,true);
  await d.controller.resume();assert.deepEqual(d.controller.state().baked,['k1','k2','h1','c1']);
  assert.deepEqual(d.controller.state().stale,[]);assert.equal(d.controller.state().complete,true);
 }finally{d.controller.stop();}
});
console.log(`${passed}/${ran} passed`);process.exit(passed===ran?0:1);
"""
if __name__ == '__main__':
    R.DRIVER = DRIVER
    sys.exit(R.run())
