"""Real yard generation, instanced hand plants, seasons and cost."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX
from test_twin_seasons_js import CENSUS_PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const THREE=await import('three');
THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
const yard=await import(file('static/twin/twin_yard.js'));
const {disposeObject:disposeTestPlant}=await import(file('static/twin/twin_library.js'));
const releaseRoot=(root,keep=new Set())=>{const retired=root.userData.releasePlants(keep);disposeTestPlant(root,{keepMaterials:keep,skipMaterials:retired});};
const {Tree,TreePreset}=await import('@dgreenheck/ez-tree');
const {seasonHash}=await import(file('static/twin/sky/seasons.js'));
const looks=Object.keys(TreePreset).filter(p=>p.startsWith('Bush')).concat(Object.keys(TreePreset).filter(p=>!p.startsWith('Bush'))).slice(0,6);
let generations=0;const generate=Tree.prototype.generate;
Tree.prototype.generate=function(...args){generations++;return generate.apply(this,args);};
const plan=(n,one=false)=>({buildings:[],site:{planting:Array.from({length:n},(_,i)=>({id:'hand-'+i,preset:looks[i%6],height:4,seed:1000+(one?0:Math.floor(i/6)%3),at:[i%20,Math.floor(i/20)]}))}});
const meshes=root=>{const out=[];root.traverse(o=>{if(o.isMesh)out.push(o);});return out;};
const build=(p,t,v,previous)=>yard.buildYard(p,{materials:{}},t,{viewing:v,previous,canPrebake:()=>false});
const measured=async(n,t,v,one=false)=>{
 generations=0;const p=plan(n,one),start=performance.now(),root=(await build(p,t,v)).group;
 const all=meshes(root).filter(o=>{for(let a=o;a;a=a.parent)if(a.userData.yardPart==='plants')return true;return false;});
 const near=all.filter(o=>{for(let a=o;a;a=a.parent)if(!a.visible)return false;return true;});
 const count={ms:Math.round(performance.now()-start),generations,draws:near.length,triangles:near.reduce((n,m)=>n+(m.geometry.index?.count||m.geometry.attributes.position.count)/3*(m.isInstancedMesh?m.count:1),0)};
 console.log('MEASURE '+JSON.stringify({n,t,viewer:v,one,...count}));
 return {p,root,count,all};
};
const high=await measured(300,'high',true);
if(!input.baseline){
 assert.ok(high.count.generations<=18,'300 plants share 18 generations');
 assert.ok(high.count.draws<=36,'one cell, 18 generations with two meshes each');
 assert.ok(high.all.every(o=>o.isInstancedMesh),'viewer trees use instancing');
 const cells=high.root.children.filter(o=>o.userData.handPlantCell);assert.equal(cells.length,1);
 const lod=cells[0];assert.ok(lod.isLOD);assert.equal(lod.levels[1].distance,120*.3048);
 const camera=new THREE.PerspectiveCamera(38);high.root.scale.setScalar(.3048);high.root.updateMatrixWorld(true);
 await lod.userData.ensureBedPlantCards();camera.position.copy(lod.getWorldPosition(new THREE.Vector3())).add(new THREE.Vector3(0,0,150*.3048));camera.updateMatrixWorld();lod.update(camera);
 assert.equal(lod.levels[1].object.visible,true);camera.position.copy(lod.getWorldPosition(new THREE.Vector3()));camera.updateMatrixWorld();lod.update(camera);assert.equal(lod.levels[0].object.visible,true);
 for(const mesh of meshes(lod.levels[0].object))for(let i=0;i<mesh.count;i++){
  const owner=mesh.userData.plantInstances[i],p=high.p.site.planting[owner.yardPlantIndex];
  if(mesh.geometry.attributes.seasonLeaf)assert.ok(Math.abs(mesh.geometry.attributes.plantSeason.getX(i)-seasonHash('hue:'+p.id+':'+p.seed))<1e-6);
 }
 const {buildBedPlantScene}=await import(file('static/twin/bed_plant_scene.js'));
 const {bedPlantLook}=await import(file('static/twin/bed_plants.js'));
 const beforeBed=generations;
 const bed=await buildBedPlantScene({bed:{id:'shared-bed',polygon:[[50,0],[60,0],[60,10],[50,10]]},mix:{revision:900},plants:Array.from({length:17},(_,i)=>({key:'b'+i,seed:Math.floor(i/6),look:bedPlantLook({preset:looks[i%6]}),at:[50+i,5],size:[2,2,3],rotation:0}))},
  {plan:high.p,tier:'high',viewing:false,mats:high.root.userData.materials,makeTree:yard.presetTree,standardTree:()=>{throw Error('bed regenerated a shared hand source');}});
 assert.equal(generations,beforeBed,'17 bed placements add zero generations');disposeTestPlant(bed,{keepMaterials:new Set(high.root.userData.materials.values())});
 const costs=high.root.userData.plantCosts,aim=distance=>{camera.position.set(10*.3048,distance*.3048,-7*.3048);camera.up.set(0,0,-1);camera.lookAt(10*.3048,0,-7*.3048);camera.updateMatrixWorld();};
 aim(40);costs.update(camera);const close=costs.stats();assert.equal(close.hand,300);assert.equal(close.near,300);assert.equal(close.draws,36);assert.equal(close.triangles,high.count.triangles);
 aim(170);costs.update(camera);const far=costs.stats();assert.equal(far.far,300);assert.equal(far.near,0);assert.equal(far.triangles,1200);assert.equal(far.draws,6);
 assert.equal(costs.groups().length,300);assert.ok(Math.abs(costs.groups().reduce((n,g)=>n+g.draws,0)-6)<1e-8);
 const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
 const visibility=createPieceVisibility();visibility.set(['hand-0'],[]);visibility.apply(high.root);costs.update(camera);assert.equal(costs.stats().drawnNow,299);visibility.restore();costs.update(camera);assert.equal(costs.stats().drawnNow,300);
 const {plantsSource}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const source=plantsSource({plants:far,plantGroups:costs.groups(),stats:{triangles:1200,drawCalls:6},tier:'high',frameMs:50});
 assert.ok(source.fixes.some(f=>f.select?.some(p=>p.kind==='planting')),'guard can still select a hand look');
 const {selectionBoxes}=await import(file('static/twin/editor/selection_bounds.js'));
 const boxes=selectionBoxes({yard:high.root,plan:high.p,visible:o=>o.visible});assert.equal(boxes.length,300);
 const {handPlantHit}=await import(file('static/twin/hand_plant_scene.js'));
 const sample=meshes(lod.levels[0].object)[0],hit=handPlantHit({object:sample,instanceId:3});assert.equal(hit.object.userData.pieceId,sample.userData.plantInstances[3].pieceId);
 const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
const {disposeObject:disposeCensusPlant}=await import(file('static/twin/twin_library.js'));
 const season=installSeasons(high.root);season.prepare();
 for(const mesh of meshes(lod))if(mesh.material.userData.seasonFoliage){
  const compile=material=>{const shader={uniforms:{},...THREE.ShaderLib.standard};material.onBeforeCompile(shader,{});return shader;};
  assert.ok(compile(mesh.material).vertexShader.includes('vSeasonLeaf.y=plantSeason.x'));
  assert.ok(mesh.customDepthMaterial&&mesh.customDistanceMaterial);
  for(const material of [mesh.customDepthMaterial,mesh.customDistanceMaterial])assert.ok(compile(material).vertexShader.includes('vSeasonLeaf.y=plantSeason.x'));
 }
 const before=generations;high.p.site.planting[0].at=[41,0];const moved=(await build(high.p,'high',true,high.root)).group;assert.equal(generations,before,'move does not generate');releaseRoot(moved,new Set(high.root.userData.materials.values()));
 const leaf=meshes(lod.levels[0].object).find(m=>m.customDepthMaterial);let retired=0;
 leaf.customDepthMaterial.addEventListener('dispose',()=>retired++);leaf.customDistanceMaterial.addEventListener('dispose',()=>retired++);leaf.geometry.dispose();assert.equal(retired,2,'retiring a shared shell immediately releases its shadow pair');
}
releaseRoot(high.root);
const single=await measured(300,'high',true,true);if(!input.baseline)assert.equal(single.count.generations,6);releaseRoot(single.root);
const low=await measured(1000,'low',true);if(!input.baseline){
 assert.ok(low.count.draws<=12,'six looks need at most twelve draws');
 const a=low.root.children.find(o=>o.userData.pieceId==='hand-0'),b=low.root.children.find(o=>o.userData.pieceId==='hand-6');
 assert.equal(a.seasonLeaves,b.seasonLeaves,'equal Low looks and heights share read-only leaf metadata');assert.notEqual(a.userData.seasonHue,b.userData.seasonHue);
}releaseRoot(low.root);
const editor=await measured(300,'high',false);if(!input.baseline){
 assert.ok(editor.count.generations<=18);const objects=editor.root.children.filter(o=>o.userData.kind==='planting');assert.equal(objects.length,300);
 assert.equal(new Set(objects.map(o=>o.userData.pieceId)).size,300);
 const branch=objects.slice(0,19).flatMap(meshes).filter(m=>m.geometry.attributes.plantBranch);
 assert.ok(branch[0].geometry.attributes.position===branch[18].geometry.attributes.position,'editor branch buffers shared');
 const leaves=objects.flatMap(meshes).filter(m=>m.geometry.attributes.seasonLeaf),a=leaves[0],b=leaves[18];
 for(const key of ['position','normal','uv'])assert.equal(a.geometry.attributes[key],b.geometry.attributes[key],'heavy leaf '+key+' shared');
 assert.equal(a.geometry.index,b.geometry.index);
 assert.notEqual(a.geometry.attributes.seasonLeaf,b.geometry.attributes.seasonLeaf,'hue buffer private');
 assert.notEqual(a.geometry.attributes.weatherOpen,b.geometry.attributes.weatherOpen,'weather buffer private');
 for(const mesh of [a,b]){
  const p=editor.p.site.planting[mesh.parent.userData.yardPlantIndex];
  assert.ok(Math.abs(mesh.geometry.attributes.seasonLeaf.getY(0)-seasonHash('hue:'+p.id+':'+p.seed))<1e-6);
 }
}
releaseRoot(editor.root);
if(!input.baseline){
 const mixed={buildings:[],site:{planting:[{id:'tall-oak',preset:'Oak Medium',height:25,seed:1,at:[20,20]},
  ...Array.from({length:10},(_,i)=>({id:'short-'+i,preset:'Bush 1',height:3,seed:1,at:[12+i,20]}))]}};
 for(const tier of ['medium','high','max']){
  const root=(await build(mixed,tier,true)).group;
  root.scale.setScalar(.3048);root.updateMatrixWorld(true);
  const cells=root.children.filter(o=>o.userData.handPlantCell);
  assert.equal(cells.length,2,'mixed cell splits because short plants carry more than 20% of the triangles');
  await Promise.all(cells.map(o=>o.userData.ensureBedPlantCards()));
  const [tall,short]=cells.sort((a,b)=>a.userData.handPlantEntries.length-b.userData.handPlantEntries.length);
  const camera=new THREE.PerspectiveCamera(38);
  const counts=distance=>{
   camera.position.copy(tall.getWorldPosition(new THREE.Vector3())).add(new THREE.Vector3(0,0,distance*.3048));
   camera.updateMatrixWorld(true);cells.forEach(o=>o.update(camera));
   const draws=[];cells.forEach(o=>o.traverseVisible(m=>{if(m.isMesh)draws.push(m);}));
   return {draws:draws.length,triangles:draws.reduce((n,m)=>n+(m.geometry.index?.count??m.geometry.attributes.position.count)/3*m.count,0)};
  };
  const close=counts(10),middle=counts(200);
  assert.ok(tall.levels[0].object.visible && short.levels[1].object.visible);
  assert.ok(middle.draws<=close.draws && middle.triangles<close.triangles);
  assert.deepEqual(counts(600),{draws:2,triangles:44});
  console.log('MIXED_CELL '+JSON.stringify({tier,close,middle,far:counts(600)}));
  releaseRoot(root);
 }
 const spread=plan(300);spread.site.planting.forEach((p,i)=>p.at=[(i%20)*5,Math.floor(i/20)*5]);
 const root=(await build(spread,'high',true)).group,cells=root.children.filter(o=>o.userData.handPlantCell);
 const draws=cells.reduce((n,c)=>n+meshes(c.levels[0].object).length,0);
 assert.equal(cells.length,6);assert.ok(draws<=cells.length*36&&draws<300,'draw bound is cells times source meshes and materials');releaseRoot(root);
 const tinted=plan(2,true);tinted.site.planting[1].preset=tinted.site.planting[0].preset;Object.assign(tinted.site.planting[1],{tint:'#987654',casts_shadow:false});
 const materials=(await build(tinted,'high',true)).group,near=materials.children.find(o=>o.isLOD).levels[0].object;
 assert.equal(meshes(near).length,4,'different object materials never collapse into one batch');assert.ok(meshes(near).some(m=>!m.castShadow));releaseRoot(materials);
 const kinds=plan(2,true);kinds.site.planting[1].preset=kinds.site.planting[0].preset;kinds.site.planting[0].kind='boxwood';generations=0;
 const kindsRoot=(await build(kinds,'high',true)).group;assert.equal(generations,1,'kind overrides share shape generation');
 const leaves=meshes(kindsRoot).filter(m=>m.material.name==='leaves');assert.equal(leaves.length,2);assert.deepEqual(leaves.map(m=>!!m.material.userData.seasonFoliage).sort(),[false,true],'evergreen override cannot contaminate a shared deciduous source');releaseRoot(kindsRoot);
 const p=plan(1);Object.assign(p.site.planting[0],{seed:7,scale:1.2,scale_axes:[.7,1.4,1.1],pitch:17,roll:-12,rotation:35,elevation:2,mirror_x:true});
 const original=yard.presetTree(p.site.planting[0].preset,7);const authored=meshes(original);
 const edit=(await build(p,'high',false)).group,view=(await build(p,'high',true)).group;
 edit.updateMatrixWorld(true);view.updateMatrixWorld(true);
 const copies=meshes(edit.children.find(o=>o.userData.kind==='planting'));
 for(let i=0;i<copies.length;i++){
  assert.deepEqual(copies[i].geometry.attributes.position.array,authored[i].geometry.attributes.position.array,'seed 7 vertices unchanged');
  // The source is independently generated; compare buffer contents, bounds and the resulting transform.
  const batch=meshes(view).find(m=>m.isInstancedMesh&&!!m.geometry.attributes.seasonLeaf===!!copies[i].geometry.attributes.seasonLeaf);
  assert.deepEqual(batch.geometry.attributes.position.array,copies[i].geometry.attributes.position.array);
  assert.equal(batch.geometry.index.getX(1),copies[i].geometry.index.getX(2),'mirrored draw compensates instance winding');
  const matrix=new THREE.Matrix4();batch.getMatrixAt(0,matrix);matrix.premultiply(batch.matrixWorld);
  assert.ok(matrix.elements.every((v,j)=>Math.abs(v-copies[i].matrixWorld.elements[j])<1e-5),'instance preserves tilt, axes, mirror, yaw and elevation');
 }
 releaseRoot(edit);releaseRoot(view);
}
if(!input.baseline){
 // Exposure copies share positions, never exposure values; cover edits and moves retain scalar parity.
 const {createSkyCover,writeWeatherOpen}=await import(file('static/twin/sky/sky_cover.js'));
 const source=new THREE.BoxGeometry(1,2,1),weatherRoot=new THREE.Group(),weatherMaterial=new THREE.MeshStandardMaterial();
 const weatherMeshes=[0,30].map(x=>{
  const geometry=new THREE.BufferGeometry();geometry.index=source.index;geometry.attributes={...source.attributes};
  const mesh=new THREE.Mesh(geometry,weatherMaterial),holder=new THREE.Group();holder.userData.kind='planting';
  Object.defineProperty(holder.userData,'bedVariants',{value:new Set()});holder.position.set(x,2,-2);holder.add(mesh);weatherRoot.add(holder);return mesh;
 });
 const sheltered=createSkyCover({buildings:[{id:'weather',position:[0,0],levels:[{id:'g',elevation:0,ceiling:10,outline:[[-10,-10],[10,-10],[10,10],[-10,10]]}],rooms:[],walls:[],roof:{sections:[{id:'r',kind:'flat',rect:[-10,-10,10,10],plate:10,overhang:1}]}}]});
 for(const cover of [createSkyCover({}),sheltered,createSkyCover({}),sheltered]){
  writeWeatherOpen(weatherRoot,cover);
  for(const mesh of weatherMeshes){
   const attr=mesh.geometry.attributes.weatherOpen,pos=mesh.geometry.attributes.position;
   for(let i=0;i<pos.count;i++){
    const p=new THREE.Vector3().fromBufferAttribute(pos,i).applyMatrix4(mesh.matrixWorld);
    const expected=cover.staticOpen(p.x,p.y,p.z,false)*cover.slabOpen(p.x,p.y,p.z);
    assert.ok(Math.abs(attr.getX(i)-expected)<1e-6,'fast exposure equals exact scalar queries');
   }
  }
 }
 assert.ok(weatherMeshes[0].geometry.attributes.weatherOpen.array.every(x=>x===0),'sheltered copy remains dry');
 assert.ok(weatherMeshes[1].geometry.attributes.weatherOpen.array.every(x=>x===1),'outside copy remains exposed');
 assert.notEqual(weatherMeshes[0].geometry.attributes.weatherOpen,weatherMeshes[1].geometry.attributes.weatherOpen);
 const openVersion=weatherMeshes[1].geometry.attributes.weatherOpen.version;
 writeWeatherOpen(weatherRoot,createSkyCover({}));
 assert.equal(weatherMeshes[1].geometry.attributes.weatherOpen.version,openVersion,'already-open geometry skips redundant needsUpdate');
 weatherMeshes[1].parent.position.x=0;writeWeatherOpen(weatherRoot,sheltered);
 assert.ok(weatherMeshes[1].geometry.attributes.weatherOpen.array.every(x=>x===0),'moving an exposed copy beneath cover resamples');
 disposeTestPlant(weatherRoot);source.dispose();
 // Build the editor and viewer on one cache; instancing is a creation-time material property.
 const materials=new Map(),p=plan(1),roots=[];
 for(const viewing of [false,true,false]){
  const root=(await yard.buildYard(p,{materials:{}},'low',{viewing,materials,canPrebake:()=>false})).group;roots.push(root);
  const cards=meshes(root);assert.ok(cards.length);
  for(const mesh of cards)assert.equal(!!mesh.material.defines?.PLANT_CARD_INSTANCING,viewing);
  for(const old of roots.filter(r=>r!==root))for(const mesh of meshes(old))if(!mesh.isInstancedMesh)assert.equal(mesh.material.defines?.PLANT_CARD_INSTANCING,undefined);
 }
 for(const root of roots.slice(0,-1))releaseRoot(root,new Set(materials.values()));releaseRoot(roots.at(-1));
 // A non-zero source minimum is required to catch double ground-offset application.
 const p2=plan(1);p2.site.planting[0].elevation=2;
 const root=(await build(p2,'high',true)).group,cell=root.children.find(o=>o.isLOD),entry=cell.userData.handPlantEntries[0];
 assert.notEqual(entry.generation.bounds.min.y,0,'fixture source has a non-zero base');
 await cell.userData.ensureBedPlantCards();root.updateMatrixWorld(true);
 const card=meshes(cell.levels[1].object)[0],matrix=new THREE.Matrix4();card.getMatrixAt(0,matrix);matrix.premultiply(card.matrixWorld);
 const cardBase=new THREE.Vector3(0,0,0).applyMatrix4(matrix);
 assert.ok(Math.abs(cardBase.y-(entry.position.y-entry.carrier.userData.plantBaseOffset))<1e-5,'card bottom equals tree ground point');releaseRoot(root);
 // Controlled idle slots prove pacing, compile holds, retries and disposal without wall-clock races.
 const {instanceHandPlants}=await import(file('static/twin/hand_plant_scene.js'));
 const savedRIC=globalThis.requestIdleCallback,savedCIC=globalThis.cancelIdleCallback,savedTimeout=globalThis.setTimeout,savedClear=globalThis.clearTimeout;
 const idle=[],timers=[];let seq=0;
 globalThis.requestIdleCallback=fn=>{const item={id:++seq,fn,cancelled:false};idle.push(item);return item.id;};
 globalThis.cancelIdleCallback=id=>{const item=idle.find(q=>q.id===id);if(item)item.cancelled=true;};
 globalThis.setTimeout=(fn,ms)=>{const item={id:++seq,fn,ms,cancelled:false};timers.push(item);return item.id;};
 globalThis.clearTimeout=id=>{const item=timers.find(q=>q.id===id);if(item)item.cancelled=true;};
 const flush=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};
 const slot=async()=>{const item=idle.find(q=>!q.cancelled);assert.ok(item);item.cancelled=true;item.fn();await flush();};
 const setup=async(cardFor,allowed=()=>true,looks=[{key:'look0',seasonKind:'deciduous'},{key:'look1',seasonKind:'deciduous'}])=>{
  const group=new THREE.Group(),material=new THREE.MeshStandardMaterial(),geometry=new THREE.BoxGeometry();
  const entries=looks.map((look,i)=>{
   const carrier=new THREE.Object3D();group.add(carrier);
   return {p:{height:3},at:[i,0],id:'idle'+i,index:i,look,seed:1000,hue:.3,carrier,position:new THREE.Vector3(i,0,0),matrix:new THREE.Matrix4(),meshes:[{geometry,material,matrix:new THREE.Matrix4()}]};
  });
  await instanceHandPlants(group,entries,{tier:'high',cardFor,mats:new Map(),cardsReady:()=>{},useVariant:()=>{},canPrebake:allowed});
  const cell=group.children.find(o=>o.isLOD);return {cell,cleanup:()=>{disposeTestPlant(group);geometry.dispose();material.dispose();}};
 };
 const material=new THREE.MeshStandardMaterial();material.defines={PLANT_CARD_INSTANCING:1};
 try{
  let allowed=false,calls=0;const cache=new Map();
  const paced=await setup(async look=>{if(!cache.has(look.key)){calls++;cache.set(look.key,{aspect:1,material});}return cache.get(look.key);},()=>allowed);
  paced.cell.userData.scheduleBedPlantCards();await slot();assert.equal(calls,0);assert.equal(timers.length,0,'compile hold never polls a timer');
  allowed=true;await slot();assert.equal(calls,1);await slot();assert.equal(calls,2,'one new look per idle slot');await slot();assert.ok(paced.cell.levels[1].object.children.length);paced.cleanup();
  const seasonCalls=[];
  const mixed=await setup(async look=>{seasonCalls.push(look.seasonKind);return {aspect:1,material};},()=>true,
    [{key:'shared',seasonKind:'deciduous'},{key:'shared',seasonKind:'evergreen'}]);
  mixed.cell.userData.scheduleBedPlantCards();
  await slot();assert.deepEqual(seasonCalls,['deciduous']);
  await slot();assert.deepEqual(seasonCalls,['deciduous','evergreen'],'season kinds prebake in separate idle slots');
  assert.equal(mixed.cell.levels[1].object.children.length,0,'instancing starts after both pictures prebake');
  mixed.cleanup();
  idle.length=0;timers.length=0;let attempts=0;
  const failing=await setup(async()=>{attempts++;throw Error('card failure');});failing.cell.userData.scheduleBedPlantCards();await slot();
  for(const delay of [1000,5000,30000]){const timer=timers.find(t=>!t.cancelled);assert.ok(timer);assert.equal(timer.ms,delay);timer.cancelled=true;timer.fn();await slot();}
  assert.equal(attempts,4);assert.equal(timers.filter(t=>!t.cancelled).length,0);failing.cleanup();
  // Joining an in-flight failing idle bake counts one failure and preserves the 4-attempt budget.
  idle.length=0;timers.length=0;let joinCalls=0,rejectInFlight=null;
  const joining=await setup(()=>{
   joinCalls++;
   if(joinCalls===1)return new Promise((_,reject)=>{rejectInFlight=reject;});
   return Promise.reject(Error('retry hand failure'));
  });
  joining.cell.userData.scheduleBedPlantCards();await slot();
  assert.equal(joinCalls,1,'idle bake started');assert.equal(typeof rejectInFlight,'function');
  const joined=joining.cell.userData.ensureBedPlantCards();
  await flush();assert.equal(joinCalls,1,'ensure joined in-flight idle bake without starting a parallel bake');
  rejectInFlight(Error('in-flight hand failure'));
  await assert.rejects(joined,/in-flight hand failure/);
  await flush();
  assert.equal(timers.filter(t=>!t.cancelled).length,1,'single failure schedules one retry timer');
  assert.equal(timers.find(t=>!t.cancelled).ms,1000,'first retry delay stays 1 s (full 4-attempt budget kept)');
  for(const delay of [1000,5000,30000]){const timer=timers.find(t=>!t.cancelled);assert.ok(timer);assert.equal(timer.ms,delay);timer.cancelled=true;timer.fn();await slot();}
  assert.equal(joinCalls,4,'all four attempts ran before exhaustion');
  assert.equal(timers.filter(t=>!t.cancelled).length,0,'no fifth retry scheduled after exhaustion');
  const farCam=new THREE.PerspectiveCamera();farCam.position.set(0,0,200);farCam.updateMatrixWorld();
  joining.cell.update(farCam);await flush();assert.equal(joinCalls,4,'exhausted cell does not retry on update');
  joining.cleanup();
  // Low-tier card bake failure schedules zero retry timers.
  idle.length=0;timers.length=0;
  const lowGroup=new THREE.Group(),lowMat=new THREE.MeshStandardMaterial(),lowGeom=new THREE.BoxGeometry(),lowCarrier=new THREE.Object3D();
  lowGroup.add(lowCarrier);
  try{
   await assert.rejects(()=>instanceHandPlants(lowGroup,[{p:{height:3},at:[0,0],id:'low0',index:0,look:{key:'low-look',seasonKind:'deciduous'},seed:1000,hue:.3,carrier:lowCarrier,position:new THREE.Vector3(),matrix:new THREE.Matrix4(),meshes:[{geometry:lowGeom,material:lowMat,matrix:new THREE.Matrix4()}]}],
    {tier:'low',cardFor:async()=>{throw Error('low card failure');},mats:new Map(),cardsReady:()=>{},useVariant:()=>{}}),/low card failure/);
   assert.equal(timers.length,0,'Low build card bake rejection schedules zero timers');
  }finally{disposeTestPlant(lowGroup);lowGeom.dispose();lowMat.dispose();}
  idle.length=0;timers.length=0;let resolve,lateCalls=0;
  const late=await setup(()=>{lateCalls++;return new Promise(r=>resolve=r);});late.cell.userData.scheduleBedPlantCards();await slot();assert.equal(lateCalls,1);
  late.cleanup();resolve({aspect:1,material});await flush();
  const camera=new THREE.PerspectiveCamera();camera.position.set(0,0,100);camera.updateMatrixWorld();late.cell.update(camera);await late.cell.userData.ensureBedPlantCards();
  assert.equal(lateCalls,1,'disposed continuations and updates never start another bake');assert.equal(late.cell.levels[1].object.children.length,0);
  idle.length=0;timers.length=0;
  delete globalThis.requestIdleCallback;
  const held=await setup(()=>{throw Error('held fallback baked');},()=>false);held.cell.userData.scheduleBedPlantCards();
  assert.equal(timers.length,0,'missing rIC fallback does not poll while compile is held');held.cleanup();
 }finally{
  material.dispose();
  if(savedRIC)globalThis.requestIdleCallback=savedRIC;else delete globalThis.requestIdleCallback;
  if(savedCIC)globalThis.cancelIdleCallback=savedCIC;else delete globalThis.cancelIdleCallback;
  globalThis.setTimeout=savedTimeout;globalThis.clearTimeout=savedClear;
 }
 // Viewer fade clones (viewing.js) and tinted/no-shadow clones (objects.js) must
 // preserve PLANT_CARD_INSTANCING so Low instanced cards keep both crossed planes
 // in summer and read per-instance thresholds instead of raw 0/1 plane indices.
 const {createViewing}=await import(file('static/twin/viewing.js'));
 const {installSeasons,seasonState}=await import(file('static/twin/sky/seasons.js'));
 const {cloneMaterial}=await import(file('static/twin/material_clone.js'));
 const lowSeasonPlan={buildings:[],site:{planting:[
  {id:'dec-plain',preset:'Bush 1',height:3,seed:1000,at:[0,0]},
  {id:'dec-tinted',preset:'Bush 1',height:3,seed:1000,at:[5,0],tint:'#c0d0b0'},
  {id:'ever-pine',preset:'Pine Small',height:5,seed:1000,at:[10,0]},
 ]}};
 const lowYard=(await build(lowSeasonPlan,'low',true)).group;
 const lowScene=new THREE.Scene(),siteGroup=new THREE.Group();
 siteGroup.add(lowYard);lowScene.add(siteGroup);
 const lowModel={root:lowScene,groups:{roof:new THREE.Group(),gableFull:new THREE.Group(),gableCut:new THREE.Group(),levels:{},site:siteGroup}};
 const lowView={plan:lowSeasonPlan,scene:lowScene,camera:new THREE.PerspectiveCamera(),controls:{target:new THREE.Vector3()}};
 const lowViewing=createViewing(lowView,lowModel,()=>0,()=>{});
 const lowSeasons=installSeasons(lowScene);lowSeasons.prepare();
 const summer=seasonState(new Date('2026-07-15T12:00:00Z')),december=seasonState(new Date('2026-12-17T12:00:00Z'));
 assert.equal(summer.presence,1,'July presence is 1');
 assert.equal(december.presence,0,'December presence is 0');
 const lowCards=meshes(lowYard).filter(m=>m.isInstancedMesh&&m.userData.plantInstances);
 assert.equal(lowCards.length,3,'plain deciduous, tinted deciduous and evergreen draw separately');
 for(const mesh of lowCards){
  assert.ok(mesh.material.map?.isTexture,'Low viewer card retains its baked map after viewing clone');
  assert.equal(mesh.material.defines?.PLANT_CARD_INSTANCING,1,'Low viewer card retains PLANT_CARD_INSTANCING after viewing/applyObject clones');
  const cloned=cloneMaterial(mesh.material);
  assert.equal(cloned.defines?.PLANT_CARD_INSTANCING,1,'shared cloneMaterial preserves PLANT_CARD_INSTANCING');
  cloned.dispose();
  const owner=mesh.userData.plantInstances[0],deciduous=owner.seasonKind==='deciduous';
  assert.equal(!!mesh.material.userData.seasonFoliage,deciduous);
  const ps=mesh.geometry.attributes.plantSeason,sl=mesh.geometry.attributes.seasonLeaf;
  assert.ok(ps&&sl,'instanced card carries plantSeason and seasonLeaf attributes');
  if(deciduous){
   assert.ok(mesh.customDepthMaterial?.defines?.PLANT_CARD_INSTANCING===1,'shadow depth material inherits PLANT_CARD_INSTANCING');
   assert.ok(mesh.customDistanceMaterial?.defines?.PLANT_CARD_INSTANCING===1,'shadow distance material inherits PLANT_CARD_INSTANCING');
   // Shader computes vSeasonLeaf.x = mix(plantSeason.y, plantSeason.z, seasonLeaf.x)
   // and discards when vSeasonLeaf.x >= seasonFoliage.x.
   const thresholds=[ps.getY(0),ps.getZ(0)];
   for(const plane of [0,1]){
    const t=thresholds[plane];
    assert.ok(t<summer.presence,'summer plane '+plane+' stays visible (threshold < presence 1): '+t);
    assert.ok(t>=december.presence,'December plane '+plane+' discards (threshold >= presence 0): '+t);
   }
  }
 }
 lowViewing.dispose();lowSeasons.dispose();releaseRoot(lowYard);
}
console.log('ok shared hand plants');
"""

PROGRAM_DRIVER = CENSUS_PREFIX + r"""
const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
const {disposeObject:disposeCensusPlant}=await import(file('static/twin/twin_library.js'));
const {installPlantWind}=await import(file('static/twin/sky/wind.js'));
const {TreePreset}=await import('@dgreenheck/ez-tree');
THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
const next=await import(file('static/twin/twin_yard.js'));
const looks=Object.keys(TreePreset).filter(p=>p.startsWith('Bush')).concat(Object.keys(TreePreset).filter(p=>!p.startsWith('Bush'))).slice(0,6);
const plan={buildings:[],site:{planting:Array.from({length:300},(_,i)=>({id:'h'+i,preset:looks[i%6],height:4,seed:1000+Math.floor(i/6)%3,at:[i%20,Math.floor(i/20)]}))}};
const rows=[];
for(const [label,module] of [['viewer',next]]){
 const {group}=await module.buildYard(plan,{materials:{}},'high',{viewing:true,canPrebake:()=>false});
 const scene=new THREE.Scene();scene.environment=new THREE.Texture();scene.add(group);const wind=installPlantWind(scene),seasons=installSeasons(scene);wind.prepare();seasons.prepare();
 const renderer=new Renderer();renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFShadowMap;
 const cache=programs(renderer),lights=makeLights();lights.hemi=[{}];lights.directional=[{}];lights.directionalShadowMap=[{}];
 const keys=new Set(),seen=new Set();let samplers=0;
 group.traverseVisible(o=>{if(!o.isMesh||!o.material?.isMeshStandardMaterial)return;const id=o.material.uuid+':'+!!o.isInstancedMesh;if(seen.has(id))return;seen.add(id);
  const source=programSource(renderer,cache,scene,o,lights);keys.add(source.key);samplers=Math.max(samplers,uniformBudget(source[2]).samplers.length);
 });
 const row={label,programs:keys.size,maxFragmentSamplers:samplers};rows.push(row);console.log('HIGH_CLOSE_PROGRAMS '+JSON.stringify(row));
 const retired=group.userData.releasePlants();disposeCensusPlant(group,{skipMaterials:retired});wind.dispose();seasons.dispose();
}
assert.ok(rows[0].programs<=2,'High close-up stays within two colour programs');
assert.ok(rows[0].maxFragmentSamplers<=5,'High close-up stays within five fragment samplers');
process.exit(0);
"""

def main():
    code, out = run_node(DRIVER, {'root':str(ROOT), 'baseline':'--baseline' in sys.argv}, timeout=300)
    print(out.strip())
    if code not in (None, 0) or '--baseline' in sys.argv:
        return int(code not in (None, 0))
    code, out = run_node(PROGRAM_DRIVER, {'root':str(ROOT)}, timeout=300)
    print(out.strip())
    return int(code not in (None, 0))

if __name__ == '__main__':
    sys.exit(main())
