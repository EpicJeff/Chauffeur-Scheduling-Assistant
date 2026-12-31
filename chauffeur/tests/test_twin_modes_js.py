"""Real mounted mode controls, combinations, storage and offline behavior under Node."""
import sys
from twin_live_node_rig import run

DRIVER = r"""
const {MODE_STORAGE_KEY}=await import(file('static/twin/live/mode_state.js'));
const {applyObject,lampRecord}=await import(file('static/twin/objects.js'));
const {LampRecords,bindLampRecords,lampRecordsOf}=await import(file('static/twin/lamp_records.js'));
// What a builder does with a lamp it has placed: its record goes to the registry of the group it stands in.
const placeLamp=(group,model,piece,id)=>{
  const records=lampRecordsOf(group)||new LampRecords();
  bindLampRecords(group,records);records.set(id,lampRecord(model,piece,id));group.add(model);
};
const {copyPoint}=await import(file('static/twin/model_anchors.js'));
const {objectLightsOf}=await import(file('static/twin/bake/runtime.js'));
const {mergeStatic}=await import(file('static/twin/twin_generator.js'));
const ids=['lights','climate','energy','security','mowing'];
const checks=[],check=(name,fn)=>checks.push([name,fn]);
const button=id=>document.querySelector(`[data-mode="${id}"]`);
check('mowing mode renders our grass tuft through the shared icon builder',async()=>{
 const {OWN_ICONS}=await import(file('static/twin/live/glance_icons.js'));
 const t=await rig({devices:[]});try{
  const svg=button('mowing').querySelector('svg');
  assert.equal(svg.getAttribute('data-glance-icon'),'mode-mowing');
  assert.ok(OWN_ICONS?.grass?.length);
  assert.deepEqual([...svg.children].map(n=>[n.localName,{d:n.getAttribute('d')}]),OWN_ICONS.grass);
  assert.equal(svg.getAttribute('fill'),'none');
 }finally{t.cleanup();}
});
const event=(node,type,init={})=>node.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,...init}));
const devices=[
 {device_id:'lamp',name:'Lamp',kind:'light',entity_id:'light.a',state:'on',attributes:{brightness:255}},
 {device_id:'thermo',name:'Thermostat',kind:'climate',entity_id:'climate.a',state:'heat',attributes:{current_temperature:68,temperature:72,hvac_action:'heating'}},
 {device_id:'camera',name:'Camera',kind:'camera',entity_id:'camera.a',state:'idle'},
 {device_id:'lock',name:'Door',kind:'lock',entity_id:'lock.a',state:'unlocked'},
 {device_id:'solar',name:'Solar',kind:'power',entity_id:'sensor.solar_power',state:'2000',attributes:{device_class:'power',unit_of_measurement:'W'}},
 {device_id:'panel',name:'Panel',kind:'power',entity_id:'sensor.house_power',state:'2000',attributes:{device_class:'power',unit_of_measurement:'W'}}];
function tagged(t,tag){const out=[];t.view.scene.traverse(o=>{if(o.userData[tag])out.push(o);});return out;}
check('placement survives twenty state notifications and drops on every geometry event',async()=>{
 const t=await rig({devices:[devices[0]],layoutExtra:{light_fixtures:{'light.a':[{id:'ground',shape:'point',ref:'ground',at:[5,5,0]}]}}});
 try {
  t.live.stop();
  const {mountLive}=await import(file('static/twin/live/live.js'));
  const square=[[0,0],[10,0],[10,10],[0,10]];let reads=0;
  const slab={polygon:square};Object.defineProperty(slab,'polygon',{enumerable:true,get(){if(new Error().stack.includes('yard_surface.js'))reads++;return square;}});
  t.view.plan.site={hardscape:[slab]};t.live=await mountLive(t.view,{api:t.api});
  const initial=reads;assert.ok(initial>0,'fixture placement visits paving on mount');for(let i=0;i<20;i++){t.states['light.a'].attributes.brightness=i;await t.live.refresh();}
  assert.equal(reads,initial,'updates never revisit paving');
  assert.ok(Math.abs(t.live.lights().find(l=>l.fixture_id==='ground').intensity-19/255)<1e-10,'the twenty changed brightness readings really reached modes');
  for(const event of ['twinrebuilt','twinyardrebuilt','twinlevelrebuilt','twinfixturemodelsrebuilt']) {
   t.view.plan.site.hardscape=t.view.plan.site.hardscape.length?[]:[slab];
   if(event==='twinfixturemodelsrebuilt')t.view.scene.dispatchEvent({type:event});
   else t.host.dispatchEvent(new CustomEvent(event));
   const at=t.live.lights().find(l=>l.fixture_id==='ground').at;
   assert.ok(Math.abs(at[2]-(t.view.plan.site.hardscape.length ? .45 : 0))<1e-10,event+' refreshes position');
  }
 }finally{t.cleanup();}
});
check('Cycles export excludes the mounted bulb and line glow',async()=>{
 const rows={'light.a':[
  {id:'point',shape:'point',ref:'absolute',at:[0,0,5]},
  {id:'strip',shape:'line',ref:'absolute',at:[0,0,4],path:[[0,0,4],[3,0,4]],width_in:1}
 ]};
 const t=await rig({devices:[devices[0]],layoutExtra:{light_fixtures:rows}});
 try{
  t.live.setMode('lights');
  const root=t.view.scene, plan=t.view.plan;
  const {bakedAtlas}=await import(file('static/twin/baked/layout.js'));
  const {modelCopies,placePoints}=await import(file('static/twin/baked/model_points.js'));
  const {exportScene}=await import(file('static/twin/baked/scene_export.js'));
  const bulb=tagged(t,'bulb')[0], glow=tagged(t,'fixtureGlow')[0];
  assert.ok(bulb?.isMesh && glow?.isMesh);
  async function exported(){
   const atlas=bakedAtlas(root,plan), copies=await modelCopies(root,plan);
   return (await exportScene({root,plan,atlas,copies,points:placePoints(copies,{page:1024}),lamps:t.live.lights()})).scene;
  }
  const mounted=await exported();
  bulb.removeFromParent();glow.removeFromParent();
  const bare=await exported();
  assert.deepEqual(mounted.groups,bare.groups);
  assert.equal(mounted.inputs,bare.inputs);
 }finally{t.cleanup();}
});
check('model_glow_follows_entity_without_bulb_spheres',async()=>{
 const model={id:'fixture:model',shape:'model',model:'sconce',at:[0,0,5],ref:'absolute',model_frame:{anchors:[
  {id:'one',kind:'light',at:[0,1,0],dir:[0,-1,0]}, {id:'two',kind:'light',at:[1,1,0],dir:[0,-1,0]}]}};
 const t=await rig({devices:[devices[0]],layoutExtra:{light_fixtures:{'light.a':[model]}}});
 try{
  t.live.stop();const material=new THREE.MeshStandardMaterial({emissive:'#000000',emissiveIntensity:0});
  material.userData.fixtureModelGlow=model.id;
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(),material);t.view.scene.add(mesh);
  t.view.tier='low';t.view.emitterGain=3;t.live=await liveModule.mountLive(t.view,{api:t.api});t.live.setMode('lights');
  assert.equal(t.live.lights().length,2);assert.ok(t.live.lights().some(l=>l.real));
  assert.equal(tagged(t,'bulb').length,0,'the model is the visible lamp');
  const colour=rgb=>new THREE.Color().setRGB(...rgb.map(v=>v/255),THREE.SRGBColorSpace);
  for(const [on,brightness,rgb] of [[true,128,[30,80,240]],[false,128,[30,80,240]],[true,64,[220,40,10]]]){
   Object.assign(t.states['light.a'],{state:on?'on':'off',attributes:{brightness,rgb_color:rgb,color_mode:'rgb'}});
   await t.live.refresh();assert.ok(material.emissive.equals(colour(rgb)));
   assert.ok(Math.abs(material.emissiveIntensity-(on?brightness/255*3:0))<1e-8);
  }
  t.live.stop();assert.equal(material.emissiveIntensity,0,'stopping leaves the model dark');
 }finally{t.cleanup();}
});
check('panel lamp immediately restores a lit model material',async()=>{
 const model={id:'fixture:panel-lamp',shape:'model',model:'invented-sconce',at:[0,0,5],ref:'absolute',
  model_frame:{anchors:[{id:'bulb',kind:'light',at:[0,1,0],dir:[0,-1,0]}]}};
 const t=await rig({devices:[devices[0]],layoutExtra:{light_fixtures:{'light.a':[model]}}});
 try{
  t.live.stop();const material=new THREE.MeshStandardMaterial({emissive:'#000000',emissiveIntensity:0});
  material.userData.fixtureModelGlow=model.id;t.view.scene.add(new THREE.Mesh(new THREE.BoxGeometry(),material));
  t.view.tier='low';t.view.emitterGain=3;t.live=await liveModule.mountLive(t.view,{api:t.api});t.live.setMode('lights');
  t.view.bakedViewer={fresh:()=>['light.a'],panelTestLamp:()=>()=>{},presentationRevision:()=>0,lamps(){}};
  const before=material.emissiveIntensity,tint=material.emissive.clone();assert(before>0);
  const undo=t.live.panelTestLamp({building:'b',room:'room'});assert(undo);assert.notEqual(material.emissiveIntensity,before);
  undo();assert.equal(material.emissiveIntensity,before,'restored before another live notification');assert(material.emissive.equals(tint));
 }finally{delete t.view.bakedViewer;t.cleanup();}
});
check('fixture_rebind_keeps_linked_object_lamp_materials',async()=>{
 const model={id:'fixture:linked',shape:'model',model:'sconce',at:[0,0,5],model_frame:{anchors:[
  {id:'bulb',kind:'light',at:[0,0,0],dir:[0,-1,0]}]}};
 const t=await rig({devices:[devices[0]],layoutExtra:{light_fixtures:{'light.a':[model]}}});
 try{
  t.live.stop();
  const fixtureMesh=()=>{const material=new THREE.MeshStandardMaterial();material.userData.fixtureModelGlow=model.id;
   return new THREE.Mesh(new THREE.BoxGeometry(),material);};
  const before=fixtureMesh(),object=new THREE.Group();object.add(new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial()));
  applyObject(object,{id:'linked',object_kind:'lamp',light_entity:'light.a',emissive:true,emissive_color:'#ffffff'},{id:'b:linked'});
  t.view.scene.add(before,object);const objectMaterial=object.children[0].material;
  t.live=await liveModule.mountLive(t.view,{api:t.api});t.live.setMode('lights');
  assert.ok(objectMaterial.emissiveIntensity>0,'linked object joins the fixture lamp at mount');
  before.removeFromParent();const after=fixtureMesh();t.view.scene.add(after);
  t.view.scene.dispatchEvent({type:'twinfixturemodelsrebuilt'});
  for(const on of [false,true,false]){
   t.states['light.a'].state=on?'on':'off';await t.live.refresh();
   assert.equal(after.material.emissiveIntensity>0,on,'replacement fixture follows the switch');
   assert.equal(objectMaterial.emissiveIntensity>0,on,'linked object still follows the switch after rebinding');
  }
 }finally{t.cleanup();}
});
check('batched_fixture_glows_follow_shared_and_independent_entities',async()=>{
 const {buildFixtureModels}=await import(file('static/twin/fixture_models.js'));
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 for(const mode of ['shared','independent','zero-share']){
  const shared=mode!=='independent';
  const lights=Array.from({length:10},(_,i)=>({device_id:'lamp'+i,name:'Lamp '+i,kind:'light',entity_id:'light.batch'+i,state:'off',attributes:{brightness:255}}));
  const rows=Object.fromEntries(lights.map((d,i)=>[d.entity_id,[]]));
  for(let i=0;i<10;i++)rows[lights[shared?0:i].entity_id].push({id:'batch'+i,shape:'model',model:'sconce',at:[i*2,0,4],model_frame:{glow:['glass']}});
  if(mode==='zero-share')rows[lights[0].entity_id][9].share=0;
  const t=await rig({devices:lights,layoutExtra:{light_fixtures:rows}});let built;
  try{
   t.live.stop();t.view.plan.light_fixtures=rows;built=buildFixtureModels(t.view.plan,{},'low',{load:async()=>{
    const root=new THREE.Group();for(const partKey of ['glass','shade']){const mesh=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial());mesh.userData.partKey=partKey;root.add(mesh);}return root;
   }});await built.ready;t.view.scene.add(built.group);
   t.live=await liveModule.mountLive(t.view,{api:t.api});t.live.setMode('lights');
   t.states['light.batch0'].state='on';await t.live.refresh();
   const glows=[];built.group.traverse(o=>{if(o.isMesh&&o.layers.isEnabled(0)&&o.material.userData.fixtureModelGlow)glows.push(o.material);});
   assert.equal(glows.length,mode==='zero-share'?2:shared?1:10);
   for(const material of glows)assert.equal(material.emissiveIntensity>0,material.userData.fixtureModelGlowIds.includes('batch0'));
   if(mode==='shared')assert.equal(glows[0].userData.fixtureModelGlowIds.length,10);
   if(mode==='zero-share')assert.ok(glows.find(m=>m.userData.fixtureModelGlowIds.includes('batch9')).emissiveIntensity===0);
   t.live.stop();assert.ok(glows.every(m=>m.emissiveIntensity===0));
  }finally{t.cleanup();if(built)disposeObject(built.group);}
 }
});
check('late_fixture_batch_replacement_keeps_live_glow_and_model_lighting',async()=>{
 const {buildFixtureModels}=await import(file('static/twin/fixture_models.js'));
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const {mountModelLighting}=await import(file('static/twin/bake/model_lighting.js'));
 const {gridLayout}=await import(file('static/twin/bake/grid_layout.js'));
 const {encodeGridChunk}=await import(file('static/twin/bake/grid_chunk.js'));
 const rows={'light.a':[{id:'late-lamp',shape:'model',model:'sconce',at:[0,0,4],model_frame:{glow:['glass'],
  anchors:[{id:'bulb',kind:'light',at:[0,0,0],dir:[0,-1,0]}]}}]};
 for(const asyncCompile of [false,true]){
  const t=await rig({devices:[devices[0]],layoutExtra:{light_fixtures:rows}});let built,bridge,late;
  const source=()=>{const root=new THREE.Group();for(const partKey of ['glass','shade']){
   const g=new THREE.BoxGeometry(.2,.3,.1);g.userData.bakeExcluded=true;
   const mesh=new THREE.Mesh(g,new THREE.MeshStandardMaterial());mesh.userData.partKey=partKey;root.add(mesh);}return root;};
  const meshes=()=>{const out=[];built.group.traverse(o=>{if(o.isMesh&&o.layers.isEnabled(0))out.push(o);});return out;};
  try{
   t.live.stop();t.view.plan.light_fixtures=rows;
   if(asyncCompile)t.view.renderer3.compileAsync=async()=>{};
   built=buildFixtureModels(t.view.plan,{},'high',{load:async(id,kit,publish)=>{late=publish;return source();}});await built.ready;t.view.scene.add(built.group);
   t.live=await liveModule.mountLive(t.view,{api:t.api});t.live.setMode('lights');
   const layout=gridLayout(t.view.plan),bytes=await encodeGridChunk({layoutHash:layout.hash,device:'light.a',emitters:1,
    indices:Uint32Array.from({length:layout.count},(_,i)=>i),values:new Uint8Array(layout.count).fill(254)});
   bridge=mountModelLighting(t.view,{manifest:{key:'late-test',lights:{'light.a':{grid:'grid',gridLayout:layout.hash}}},
    layout,fresh:['light.a'],tints:new Map(),lights:[{device:'light.a',absolute:true,at:[0,0,4],range:20}],api:async()=>new Response(bytes)});
   await bridge.update(['light.a']);await bridge.warm();const before=meshes();
   late(source());await Promise.resolve();await bridge.warm();
   const next=meshes();assert.ok(next.every(m=>!before.includes(m)),'late arrival replaces batch');
   for(const on of [false,true,false,true]){
    t.states['light.a'].state=on?'on':'off';await t.live.refresh();
    const glow=next.find(m=>m.material.userData.fixtureModelGlow).material;
    assert.equal(glow.emissiveIntensity>0,on,'replacement glow follows the live switch');
   }
   for(const mesh of next){
    assert.ok(mesh.geometry.attributes.mvBrick?.array.some(v=>v>0),'replacement has a bound lighting brick');
    const shader={uniforms:{},vertexShader:'#include <project_vertex>',fragmentShader:'#include <lights_fragment_end>'};
    mesh.material.onBeforeCompile(shader,t.view.renderer3);assert.ok(shader.uniforms.mvBricks,'replacement lighting shader is patched');
   }
  }finally{bridge?.stop();t.cleanup();if(built)disposeObject(built.group);}
 }
});
check('lamp_object_light_anchors_match_bake_and_fallback_unchanged',async()=>{
 const t=await rig({devices:[]});
 try{
  t.live.stop();
  const FT=.3048;
  const nearV=(a,b,eps=1e-6)=>b.forEach((v,i)=>assert.ok(Math.abs(a[i]-v)<=eps,`${a} != ${b}`));
  const record={
   fix:{height_m:2,turn:90}, size:[1,1,1],
   anchors:[
    {id:'mount',kind:'mount',at:[0,0,0],dir:[0,-1,0]},
    {id:'bulb1',kind:'light',at:[.2,.3,.1],dir:[0,-1,0]},
    {id:'bulb2',kind:'light',at:[-.4,.7,.3],dir:[0,-1,0]},
   ],
  };
  const makeModel=(rec)=>{
   const group=new THREE.Group(), inner=new THREE.Group();
   inner.position.set(-1.5,-.4,.8);
   const mesh=new THREE.Mesh(new THREE.BoxGeometry(.4,1.2,.4),new THREE.MeshStandardMaterial({color:'#cccccc'}));
   mesh.position.set(1.5,1.0,-.8);
   inner.add(mesh); group.add(inner);
   if(rec) group.userData.modelRecord=rec;
   return group;
  };
  const piece={id:'lamp-a',object_kind:'lamp',emissive:true,emissive_color:'#ffd89a',
   scale:1.4,scale_axes:[1.1,.85,.9],mirror_x:true,mirror_y:false,rotation:37,pitch:8,roll:-6};
  const buildingRoot=new THREE.Group();
  buildingRoot.scale.setScalar(FT);
  buildingRoot.position.set(3*FT,1.5*FT,-4*FT);
  buildingRoot.rotation.y=Math.PI/6;
  const anchored=makeModel(record);
  applyObject(anchored,piece,{id:'b:lamp-a'});
  anchored.position.set(5,2,-6);
  placeLamp(buildingRoot,anchored,piece,'b:lamp-a');
  const plain=makeModel({anchors:[]});
  applyObject(plain,{id:'lamp-b',object_kind:'lamp',emissive:true,emissive_color:'#ffffff',rotation:25},{id:'b:lamp-b'});
  plain.position.set(12,0,-3);
  buildingRoot.add(plain);
  // Also place a merged yard lamp copy to verify mergeStatic preserves anchor light position.
  const yardGroup=new THREE.Group();
  yardGroup.scale.setScalar(FT);
  const yardLamp=makeModel(record);
  applyObject(yardLamp,piece,{id:'site:lamp-y'});
  yardLamp.position.set(-4,1,-8);
  placeLamp(yardGroup,yardLamp,piece,'site:lamp-y');
  t.view.scene.add(buildingRoot);
  t.view.scene.add(yardGroup);
  t.view.scene.updateMatrixWorld(true);
  const c1=copyPoint(record,record.anchors[1].at), c2=copyPoint(record,record.anchors[2].at);
  const centroid=c1.clone().add(c2).multiplyScalar(.5);
  const expectedWorld=anchored.localToWorld(centroid.clone());
  const expectedLot=[expectedWorld.x/FT,-expectedWorld.z/FT,expectedWorld.y/FT];
  const expectedYardWorld=yardLamp.localToWorld(centroid.clone());
  const expectedYardLot=[expectedYardWorld.x/FT,-expectedYardWorld.z/FT,expectedYardWorld.y/FT];
  const plainBox=new THREE.Box3().setFromObject(plain);
  const plainCenter=plainBox.getCenter(new THREE.Vector3());
  plainCenter.y=plainBox.max.y+.05;
  const expectedPlainLot=[plainCenter.x/FT,-plainCenter.z/FT,plainCenter.y/FT];
  mergeStatic(yardGroup);
  t.view.scene.updateMatrixWorld(true);
  t.live=await liveModule.mountLive(t.view,{api:t.api});
  const baked=objectLightsOf(t.view.scene,t.live.layout()).lights;
  const liveLights=t.live.lights();
  const find=(list,id)=>list.find(l=>l.device===id);
  const bakedA=find(baked,'object:b:lamp-a'), liveA=find(liveLights,'object:b:lamp-a');
  assert.ok(bakedA&&liveA,'anchored lamp exists in both bake and live');
  assert.equal(baked.filter(l=>l.device==='object:b:lamp-a').length,1,'one light per lamp object');
  assert.equal(bakedA.range,18); assert.equal(bakedA.absolute,true);
  nearV(bakedA.at,expectedLot,1e-6);
  nearV(liveA.at,bakedA.at,1e-9);
  const bakedY=find(baked,'object:site:lamp-y'), liveY=find(liveLights,'object:site:lamp-y');
  assert.ok(bakedY&&liveY,'merged yard anchored lamp exists in both bake and live');
  nearV(bakedY.at,expectedYardLot,1e-6);
  nearV(liveY.at,bakedY.at,1e-9);
  const bakedB=find(baked,'object:b:lamp-b'), liveB=find(liveLights,'object:b:lamp-b');
  assert.ok(bakedB&&liveB,'no-anchor lamp still exists');
  nearV(bakedB.at,expectedPlainLot,1e-6);
  nearV(liveB.at,bakedB.at,1e-9);
 }finally{t.cleanup();}
});
check('object_lamp_with_anchors_omits_bulb_and_lights_only_glow_parts',async()=>{
 const t=await rig({devices:[devices[0]]});
 try{
  t.live.stop();
  const FT=.3048;
  const nearV=(a,b,eps=1e-6)=>b.forEach((v,i)=>assert.ok(Math.abs(a[i]-v)<=eps,`${a} != ${b}`));
  const bulbSpheres=()=>t.view.scene.children.filter(o=>o.isMesh&&o.material?.isMeshBasicMaterial&&o.geometry?.type==='SphereGeometry');
  const buildLampModel=(record)=>{
   const root=new THREE.Group();
   const poleMat=new THREE.MeshStandardMaterial({color:'#665544'});
   poleMat.userData.partKey='Brass';
   const shadeMat=new THREE.MeshStandardMaterial({color:'#f5eedc'});
   shadeMat.userData.partKey='Shade';
   const pole=new THREE.Mesh(new THREE.BoxGeometry(.1,1.6,.1),poleMat);
   pole.userData.partKey='Brass';
   const shade=new THREE.Mesh(new THREE.BoxGeometry(.3,.3,.3),shadeMat);
   shade.userData.partKey='Shade';
   shade.position.set(0,1.4,0);
   root.add(pole,shade);
   root.userData.modelRecord=record;
   return {root,pole,shade};
  };
  const buildingRoot=new THREE.Group();
  buildingRoot.scale.setScalar(FT);
  const anchoredRecord={
   size:[.5,1.7,.5],
   glow:['Shade'],
   anchors:[
    {id:'lower',kind:'light',at:[.2,1.25,0],dir:[0,-1,0]},
    {id:'upper',kind:'light',at:[-.2,1.51,0],dir:[0,-1,0]},
   ],
  };
  const anchored=buildLampModel(anchoredRecord);
  const floorLamp={id:'floor-lamp',object_kind:'lamp',light_entity:'light.floor',emissive:false,emissive_color:'#ffd89a'};
  applyObject(anchored.root,floorLamp,{id:'b:floor-lamp'});
  anchored.root.position.set(6,0,-8);
  placeLamp(buildingRoot,anchored.root,floorLamp,'b:floor-lamp');
  const plain=buildLampModel({anchors:[]});
  applyObject(plain.root,{id:'plain-lamp',object_kind:'lamp',emissive:true,emissive_color:'#ffd89a'},{id:'b:plain-lamp'});
  plain.root.position.set(14,0,-8);
  buildingRoot.add(plain.root);
  t.view.scene.add(buildingRoot);
  t.view.scene.updateMatrixWorld(true);
  const expectedAnchorWorld=anchored.root.localToWorld(new THREE.Vector3(0,1.38,0));
  const expectedAnchorLot=[expectedAnchorWorld.x/FT,-expectedAnchorWorld.z/FT,expectedAnchorWorld.y/FT];
  t.states['light.floor']={entity_id:'light.floor',state:'off',attributes:{brightness:255,rgb_color:[255,210,140],color_mode:'rgb'}};
  t.view.tier='low';t.view.emitterGain=2;
  t.live=await liveModule.mountLive(t.view,{api:t.api});
  t.live.setMode('lights');
  // 1. Anchored object lamp creates its light at the anchor centroid with NO bulb sphere;
  //    plain object lamp without anchors keeps its bulb sphere.
  const floorLight=t.live.lights().find(l=>l.device==='object:b:floor-lamp');
  const plainLight=t.live.lights().find(l=>l.device==='object:b:plain-lamp');
  assert.ok(floorLight&&plainLight,'both object lamps exist');
  nearV(floorLight.at,expectedAnchorLot,1e-6);
  const spheres=bulbSpheres();
  // devices[0] has 1 marker bulb + plain-lamp has 1 object bulb; floor-lamp adds 0 bulbs.
  const nonMarkerSpheres=spheres.filter(s=>!s.userData.bulb);
  assert.equal(nonMarkerSpheres.length,1,'only the non-anchored object lamp gets a bulb sphere');
  assert.equal(nonMarkerSpheres[0].visible,true,'plain object lamp bulb is visible when on');
  const plainPos=new THREE.Vector3(plainLight.at[0]*FT,plainLight.at[2]*FT,-plainLight.at[1]*FT);
  assert.ok(nonMarkerSpheres[0].position.distanceTo(plainPos)<1e-5,'the lone object bulb belongs to plain-lamp');
  // 2. Bake still finds the anchored lamp at the anchor point when only Shade carries objectLight.
  const bakedFloor=objectLightsOf(t.view.scene,t.live.layout()).lights.find(l=>l.device==='object:b:floor-lamp');
  assert.ok(bakedFloor,'bake still finds anchored lamp');
  nearV(bakedFloor.at,expectedAnchorLot,1e-6);
  // 3. Switching the anchored lamp on/off lights ONLY the glow material (Shade), leaving Brass dark.
  assert.equal(anchored.shade.material.emissiveIntensity,0,'shade starts dark when entity is off');
  assert.equal(anchored.pole.material.emissive.getHexString(),'000000','pole starts dark');
  t.states['light.floor'].state='on';
  await t.live.refresh();
  assert.ok(Math.abs(anchored.shade.material.emissiveIntensity-2)<1e-6,'shade lights up when switched on');
  assert.equal(anchored.pole.material.emissive.getHexString(),'000000','pole stays dark when switched on');
  assert.equal(bulbSpheres().filter(s=>!s.userData.bulb).length,1,'switching on never adds a bulb for anchored lamp');
  t.states['light.floor'].state='off';
  await t.live.refresh();
  assert.equal(anchored.shade.material.emissiveIntensity,0,'shade goes dark when switched off');
  assert.equal(anchored.pole.material.emissive.getHexString(),'000000','pole remains dark');
 }finally{t.cleanup();}
});
check('lamp_heavy_stand_in_branches_match_full_model_in_live_and_bake',async()=>{
 const {rememberImport,loadModel,forgetImport,disposeObject}=await import(file('static/twin/twin_library.js'));
 const t=await rig({devices:[]});
 const prevFetch=globalThis.fetch, prevLocation=window.location, prevProgress=globalThis.ProgressEvent;
 const earlyId='import-'+'7'.repeat(32), fallbackId='import-'+'6'.repeat(32);
 try{
  t.live.stop();
  const FT=.3048;
  const nearV=(a,b,eps=1e-6)=>b.forEach((v,i)=>assert.ok(Math.abs(a[i]-v)<=eps,`${a} != ${b}`));
  const verts=new Float32Array([-.5,0,-.5,.5,0,-.5,.5,0,.5, -.5,0,-.5,.5,0,.5,-.5,0,.5, -.5,1,-.5,.5,1,.5,.5,1,-.5, -.5,1,-.5,-.5,1,.5,.5,1,.5]);
  const unitDoc={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
   meshes:[{primitives:[{attributes:{POSITION:0},material:0}]}],
   materials:[{pbrMetallicRoughness:{baseColorFactor:[1,1,1,1]}}],
   buffers:[{uri:'data:application/octet-stream;base64,'+Buffer.from(verts.buffer).toString('base64'),byteLength:verts.byteLength}],
   bufferViews:[{buffer:0,byteLength:verts.byteLength}],
   accessors:[{bufferView:0,componentType:5126,count:12,type:'VEC3',min:[-.5,0,-.5],max:[.5,1,.5]}]};
  const fix={height_m:2,turn:90}, anchors=[{id:'bulb',kind:'light',at:[.25,.5,.1],dir:[0,-1,0]}];
  window.location={href:'http://house.test/house/twin'};
  globalThis.ProgressEvent ||= class { constructor(type,values){ this.type=type; Object.assign(this,values); } };
  globalThis.fetch=async input=>{
   const url=typeof input==='string'?input:input.url;
   if(url.startsWith('data:')) return new Response(Buffer.from(url.split(',')[1],'base64'));
   return new Response(JSON.stringify(unitDoc),{status:200,headers:{'content-type':'model/gltf+json'}});
  };
  rememberImport({id:earlyId,kind:'furniture',model:'lamp.gltf',files:{'lamp.gltf':true},triangles:300001,size:[1,1,1],fix,anchors});
  rememberImport({id:fallbackId,kind:'furniture',model:'lamp.gltf',files:{'lamp.gltf':true},triangles:300001,fix,anchors});
  const piece={id:'lamp-heavy',object_kind:'lamp',emissive:true,emissive_color:'#ffd89a',
   scale:1.4,scale_axes:[1.1,.85,.9],mirror_x:true,mirror_y:false,rotation:37,pitch:8,roll:-6};
  const buildingRoot=new THREE.Group();
  buildingRoot.scale.setScalar(FT); buildingRoot.position.set(3*FT,1.5*FT,-4*FT); buildingRoot.rotation.y=Math.PI/6;
  const full=await loadModel(earlyId,{},undefined,{tier:'high'});
  const early=await loadModel(earlyId,{},undefined,{tier:'low'});
  const fallback=await loadModel(fallbackId,{},undefined,{tier:'low'});
  assert.equal(early.userData.heavyStandIn,true);
  assert.equal(fallback.userData.heavyStandIn,true);
  for(const [id,m] of [['b:full',full],['b:early',early],['b:fallback',fallback]]){
   applyObject(m,piece,{id}); m.position.set(5,2,-6); placeLamp(buildingRoot,m,piece,id);
  }
  // Also check merged yard path for both stand-in branches.
  const yardGroup=new THREE.Group(); yardGroup.scale.setScalar(FT);
  const fullY=await loadModel(earlyId,{},undefined,{tier:'high'});
  const earlyY=await loadModel(earlyId,{},undefined,{tier:'low'});
  const fallbackY=await loadModel(fallbackId,{},undefined,{tier:'low'});
  for(const [id,m] of [['site:full',fullY],['site:early',earlyY],['site:fallback',fallbackY]]){
   applyObject(m,piece,{id}); m.position.set(-4,1,-8); placeLamp(yardGroup,m,piece,id);
  }
  t.view.scene.add(buildingRoot); t.view.scene.add(yardGroup);
  mergeStatic(yardGroup);
  t.view.scene.updateMatrixWorld(true);
  t.live=await liveModule.mountLive(t.view,{api:t.api});
  const baked=objectLightsOf(t.view.scene,t.live.layout()).lights;
  const liveLights=t.live.lights();
  const at=(list,id)=>list.find(l=>l.device==='object:'+id)?.at;
  for(const prefix of ['b','site']){
   const ref=at(baked,`${prefix}:full`);
   assert.ok(ref,`${prefix}:full exists`);
   for(const kind of ['full','early','fallback']){
    nearV(at(baked,`${prefix}:${kind}`),ref,1e-6);
    nearV(at(liveLights,`${prefix}:${kind}`),ref,1e-6);
   }
  }
  for(const m of [full,early,fallback,fullY,earlyY,fallbackY]) disposeObject(m);
 }finally{
  globalThis.fetch=prevFetch; window.location=prevLocation; globalThis.ProgressEvent=prevProgress;
  forgetImport(earlyId); forgetImport(fallbackId);
  t.cleanup();
 }
});
check('every combination independently controls lights, climate, ribbons, legends and cones',async()=>{
 const t=await rig({devices});try{
  t.live.stop();t.view.tier='medium';const lighting=[];t.view.setLiveLamps=on=>lighting.push(on);
  const b=t.view.plan.buildings[0];b.roof={sections:[{id:'roof',kind:'flat',rect:[-40,-10,40,20],pitch:0,plate:10,overhang:0,level:'L1'}]};
  b.solar_zones=[{id:'z',roof:'roof',plane:[0,0,10],rect:[-30,-5,-10,5]}];
  t.view.plan.site={...t.view.plan.site,mow_zones:[{id:'mow',name:'Lawn',polygon:[[0,0],[10,0],[0,10]]}]};
  t.live=await liveModule.mountLive(t.view,{api:t.api});
  assert.deepEqual(t.live.modes(),ids);assert.equal(t.view.live.mode,'all');
  const cone=tagged(t,'cameraCone')[0],red=tagged(t,'securityAttention'),floors=tagged(t,'lightWash');
  assert.ok(cone&&red.length&&floors.length);assert.ok(t.live.energy().ribbons.some(r=>r.visible));
  const mowing=[];t.view.scene.traverse(o=>{if(o.userData.twinMode==='mowing')mowing.push(o);});assert.equal(mowing.length,2);
  for(let bits=0;bits<32;bits++){
   const enabled=ids.filter((_,i)=>bits&(1<<i));t.live.setModes(enabled);t.live.draw();
   assert.deepEqual(t.live.modes(),enabled);
   for(const id of ids)assert.equal(button(id).getAttribute('aria-pressed'),String(enabled.includes(id)));
   assert.equal(button('all').getAttribute('aria-pressed'),String(bits===31));
   assert.equal(cone.visible,enabled.includes('security'));
   assert.ok(mowing.every(o=>o.visible===enabled.includes('mowing')));
   assert.equal(red.some(o=>o.visible),enabled.includes('security'));
   assert.equal(document.querySelector('.twin-climate-labels').hidden,!enabled.includes('climate'));
   assert.equal(floors.some(f=>f.parent.visible),enabled.includes('climate'));
   assert.equal(t.live.lights().some(l=>l.real),enabled.includes('lights'));
   assert.equal(lighting.at(-1),enabled.includes('lights'));
   assert.equal(t.live.energy().ribbons.some(r=>r.visible),enabled.includes('energy'));
   assert.equal(document.querySelector('.twin-energy-labels').hidden,!enabled.includes('energy'));
   assert.equal(!!document.getElementById('twin-mode-key').querySelector('a'),enabled.includes('energy'));
   assert.equal(t.live.marker('lamp').dim,false,'enabled markers never dim');
   assert.equal(t.sprite('lamp').visible,true,'markers never hide by mode');
   assert.equal(t.live.marker('lock').look,'attention','attention marker remains reachable');
  }
  t.live.setMode('climate');t.states['climate.a'].attributes.hvac_action='idle';await t.live.refresh();
  assert.equal(floors[0].parent.visible,true);assert.equal(floors[0].material.opacity,.35);
  t.live.toggleMode('energy');assert.equal(floors[0].parent.visible,false,'idle grey stays solo-only');
  t.live.setMode('all');assert.deepEqual(t.live.modes(),ids);
  for(const id of ids){t.live.setMode(id);assert.deepEqual(t.live.modes(),[id]);assert.equal(t.live.mode,id);}
  t.live.setMode('unknown');assert.equal(t.live.mode,'all');
  await press(button('all'));assert.deepEqual(t.live.modes(),[]);assert.equal(t.live.mode,'none');
  await press(button('lights'));assert.deepEqual(t.live.modes(),['lights']);
  await press(button('energy'));assert.deepEqual(t.live.modes(),['lights','energy']);assert.equal(t.live.mode,'custom');
  await press(button('all'));assert.deepEqual(t.live.modes(),ids);
 }finally{t.cleanup();}
});
check('every mode off keeps every device marker drawn and controllable',async()=>{
 const devices=[
  {device_id:'lamp',name:'Lamp',kind:'light',entity_id:'light.a',state:'off'},
  {device_id:'thermo',name:'Thermostat',kind:'climate',entity_id:'climate.a',state:'off',attributes:{current_temperature:70,temperature:70,hvac_action:'idle'}},
  {device_id:'power',name:'Power',kind:'power',entity_id:'sensor.power',state:'0',attributes:{device_class:'power',unit_of_measurement:'W'}},
  {device_id:'lock',name:'Door',kind:'lock',entity_id:'lock.a',state:'locked'}];
 const t=await rig({devices});try{
  t.live.setModes([]);t.live.draw();
  for(const device of devices){
   assert.notEqual(t.live.marker(device.device_id).look,'attention','fixture needs no attention');
   assert.equal(t.sprite(device.device_id).visible,true,`${device.device_id} stays drawn with every mode off`);
  }
  await t.tap('lamp');
  assert.deepEqual(t.serviceCalls(),[['light','toggle',{entity_id:'light.a'}]]);
 }finally{t.cleanup();}
});
check('hold touch or mouse solos once; release never toggles; cancellation and desktop shortcuts work',async()=>{
 const t=await rig({devices:[]});try{
  for(const pointerType of ['touch','mouse']){
   t.live.setMode('all');event(button('energy'),'pointerdown',{pointerType});await wait(550);
   assert.deepEqual(t.live.modes(),['energy']);event(button('energy'),'pointerup',{pointerType});event(button('energy'),'click');
   assert.deepEqual(t.live.modes(),['energy']);
   event(button('energy'),'pointerdown',{pointerType});event(button('energy'),'pointerup',{pointerType});event(button('energy'),'click');
   assert.deepEqual(t.live.modes(),[],'the next ordinary tap still works');
  }
  for(const cancel of ['pointercancel','pointerleave','blur']){
   t.live.setMode('all');event(button('lights'),'pointerdown');event(button('lights'),cancel);await wait(550);assert.equal(t.live.mode,'all');
  }
  event(button('security'),'contextmenu',{button:2});assert.deepEqual(t.live.modes(),['security']);
  event(button('security'),'click');assert.deepEqual(t.live.modes(),['security'],'native touch context menu cannot also tap');
  button('climate').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',shiftKey:true,cancelable:true}));assert.deepEqual(t.live.modes(),['climate']);
  button('lights').dispatchEvent(new MouseEvent('click',{shiftKey:true,bubbles:true}));assert.deepEqual(t.live.modes(),['lights']);
  for(const id of ids){assert.match(button(id).title,/Hold.*right-click.*Shift\+click.*Shift\+Enter/);assert.match(button(id).getAttribute('aria-description'),/show only/);}
  event(button('energy'),'pointerdown');t.cleanup();await wait(550);assert.equal(document.getElementById('twin-modes'),null);
 }finally{t.cleanup();}
});
check('device storage round trips custom and empty selections, invalid and throwing storage fall back safely',async()=>{
 const original=window.localStorage, data=new Map();
 window.localStorage={getItem:key=>data.get(key)??null,setItem:(key,value)=>data.set(key,value)};
 try{
  let t=await rig({devices:[]});assert.deepEqual(t.live.modes(),ids);t.live.setModes(['lights','security']);t.cleanup();
  t=await rig({devices:[]});assert.deepEqual(t.live.modes(),['lights','security']);assert.equal(t.live.mode,'custom');t.live.setModes([]);t.cleanup();
  t=await rig({devices:[]});assert.deepEqual(t.live.modes(),[]);t.cleanup();
  for(const value of ['bad json','{}','["removed"]']){
   data.set(MODE_STORAGE_KEY,value);t=await rig({devices:[]});assert.deepEqual(t.live.modes(),ids);t.cleanup();
  }
  Object.defineProperty(window,'localStorage',{configurable:true,get(){throw Error('blocked');}});
  t=await rig({devices:[]});assert.deepEqual(t.live.modes(),ids);t.live.toggleMode('lights');assert.equal(t.live.mode,'custom');t.cleanup();
  Object.defineProperty(window,'localStorage',{configurable:true,writable:true,value:{getItem:()=>null,setItem(){throw Error('quota');}}});
  t=await rig({devices:[]});t.live.setMode('security');assert.deepEqual(t.live.modes(),['security']);t.cleanup();
 }finally{Object.defineProperty(window,'localStorage',{configurable:true,writable:true,value:original});}
});
check('offline fire-only live layer shares the same controls, storage and mode readers',async()=>{
 const previous=window.localStorage,data=new Map([[MODE_STORAGE_KEY,JSON.stringify(ids)]]);
 window.localStorage={getItem:key=>data.get(key)??null,setItem:(key,value)=>data.set(key,value)};
 const t=await rig({devices:[]});try{
  t.live.stop();t.view.plan.effect_fixtures=[{id:'fire',type:'fire',at:[0,0,0],always_on:true}];
  t.live=await liveModule.mountLive(t.view,{layout:{available:false}});assert.ok(t.live?.offlineEffects);
  await press(button('all'));assert.equal(t.live.mode,'none');
  t.live.setModes(['climate','security']);assert.deepEqual(t.live.modes(),['climate','security']);
  t.live.setMode('lights');assert.equal(t.live.mode,'lights');
 }finally{t.cleanup();window.localStorage=previous;}
});


check('many labels read one canvas rect and only write changed values',async()=>{
 const sensor={device_id:'temp',name:'Temperature',kind:'sensor',entity_id:'sensor.temperature',state:'68',
  attributes:{device_class:'temperature',unit_of_measurement:'?F'}};
 const t=await rig({devices:[devices[1],sensor]});
 try{
  t.live.stop();
  const room=t.view.plan.buildings[0].rooms[0];
  for(let i=1;i<12;i++) {
   t.view.plan.buildings[0].rooms.push({...room,id:'room'+i});
   t.layout.rooms.push({...t.layout.rooms[0],room:'room'+i});
  }
  t.live=await liveModule.mountLive(t.view,{api:t.api});t.live.setMode('climate');await t.live.refresh();
  const labels=[...document.querySelectorAll('.twin-climate-labels span')], canvas=t.view.renderer3.domElement;
  assert.ok(labels.length>=12);assert.ok(labels.filter(label=>label.textContent).length>=12);
  let reads=0,writes=0;
  const rect=canvas.getBoundingClientRect.bind(canvas);
  canvas.getBoundingClientRect=()=>{reads++;return rect();};
  for(const label of labels){
   label.style=new Proxy(label.style,{set(obj,key,value){writes++;return Reflect.set(obj,key,value);}});
   for(const key of ['hidden','textContent']){
    const desc=Object.getOwnPropertyDescriptor(label,key);
    const proto=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(label),key);
    let value=label[key];
    Object.defineProperty(label,key,{get(){return desc||!proto?.get?value:proto.get.call(this);},
      set(next){writes++;if(desc||!proto?.set)value=next;else proto.set.call(this,next);}});
   }
  }
  const label=labels.find(label=>label.textContent),before=parseFloat(label.style.left);
  t.live.draw();assert.equal(reads,1);assert.equal(writes,0);
  const old=rect();canvas._rect={left:old.left+27,top:old.top+16,width:old.width*1.25,height:old.height*1.25};
  t.live.draw();assert.equal(reads,2);assert.ok(writes>0);
  const expected=old.left+27+(before-old.left)*1.25;
  assert.ok(Math.abs(parseFloat(label.style.left)-expected)<1e-6);
  writes=0;t.live.draw();assert.equal(reads,3);assert.equal(writes,0);
 }finally{t.cleanup();}
});
check('cleaning label uses visible room card when centroid is clipped',async()=>{
 const t=await rig({devices:[devices[1]]});const oldFetch=globalThis.fetch;
 try{
  t.live.stop();const b=t.view.plan.buildings[0];b.items=[{id:'v',object_kind:'robot_vacuum',vacuum_entity:'vacuum.v',host:{floor:'r',u:.5,v:.5}}];
  t.states['vacuum.v']={state:'docked'};
  globalThis.fetch=async()=>({ok:true,json:async()=>({ha:true,rooms:[{building:'b',room:'r',name:'Kitchen',state:'done'}]})});
  t.view.levels={snapshot:()=>({level:'floor',building:'b',floor:'L1'}),tap:()=>false};
  t.layout.rooms[0].polygon_world=b.rooms[0].polygon;
  t.live=await liveModule.mountLive(t.view,{api:t.api});t.live.setMode('cleaning');await wait(0);t.view.render();
  let wash;t.view.scene.traverse(o=>{if(o.userData.lightWash)wash=o;});assert.ok(wash);
  const group=wash.parent,local=group.localToWorld;
  group.localToWorld=function(p){local.call(this,p);const project=p.project;p.project=function(camera){project.call(this,camera);this.z=2;return this;};return p;};
  t.view.render();const label=document.querySelector('.twin-climate-labels span');
  const card=document.querySelector('[data-room-card]');assert.ok(card && !card.hidden);assert.equal(label.hidden,false,'on-screen card wins over clipped centroid');
  t.view.levels.snapshot=()=>({level:'room',building:'b',floor:'L1',room:'r'});t.view.render();assert.equal(label.hidden,true,'without card the clip test still applies');
 }finally{globalThis.fetch=oldFetch;t.cleanup();}
});
check('viewer warms cleaner path before history or visibility',async()=>{
 const t=await rig({devices:[]});let seen=0;const oldFetch=globalThis.fetch;
 try{
  t.live.stop();t.view.tier='low';t.view.plan.buildings[0].items=[{id:'v',object_kind:'robot_vacuum',host:{floor:'r',u:.5,v:.5}}];
  globalThis.fetch=async()=>({ok:true,json:async()=>({ha:true,rooms:[]})});
  t.view.renderer3.compileAsync=async scene=>scene.traverseVisible(o=>{if(o.userData.cleanerPath==='v'){seen++;assert.equal(o.geometry.drawRange.count,0,'warms before any path points exist');}});
  t.live=await liveModule.mountLive(t.view,{api:t.api});assert.ok(seen>0,'actual modes warm hook compiles path');
  const path=t.view.cleaners.warmObjects()[0];assert.equal(path.visible,false,'warm restores hidden path');
 }finally{globalThis.fetch=oldFetch;t.cleanup();}
});
check('frozen cook mounts the real lamp modes without HA polling or streams',async()=>{
 const t=await rig({devices:[devices[0]]});const saved=t.live.layout();t.live.stop();
 const oldEventSource=globalThis.EventSource,oldTimeout=globalThis.setTimeout;let streams=0,polls=0,reads=[];
 globalThis.EventSource=class{constructor(){streams++;}};
 globalThis.setTimeout=(fn,ms,...args)=>{if(ms===10000)polls++;return oldTimeout(fn,ms,...args);};
 try{
  t.live=await liveModule.mountLive(t.view,{layout:{...saved,available:false},liveUpdates:false,
   api:async path=>{reads.push(path);assert.equal(path,'api/house/twin/light-looks');return {ok:true,json:async()=>({})};}});
  assert(t.live && !t.live.offlineEffects);t.live.setMode('lights');
  assert.equal(t.live.mode,'lights');assert(t.live.lights().length>0);assert(t.live.markers().some(l=>l.name===devices[0].name));
  assert.equal(streams,0);assert.equal(polls,0);assert.deepEqual(reads,['api/house/twin/light-looks']);
 }finally{t.cleanup();globalThis.EventSource=oldEventSource;globalThis.setTimeout=oldTimeout;}
});
let failed=0;for(const[n,f]of checks)try{await f();console.log('  ok '+n);}catch(e){failed++;console.log('  FAIL '+n+' '+e.stack);}
assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);console.log(`${checks.length-failed}/${checks.length} mode checks passed`);process.exit(failed?1:0);
"""
if __name__ == '__main__':
    sys.exit(run(DRIVER))
