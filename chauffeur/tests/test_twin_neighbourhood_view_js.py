"""Neighbourhood lifecycle and budgets with real vendored THREE, no browser."""
from pathlib import Path
import re
import sys
from twin_editor_dom import run_node
from test_twin_neighbourhood_geometry_js import DRIVER as GEOMETRY

ROOT = Path(__file__).resolve().parents[1]
# Reuse the exact geometry fixture and loader, without running its test suite.
DRIVER = GEOMETRY.split('const data=fixture();')[0].replace(
    "if (spec === 'three')", "if (spec.startsWith('three/addons/')) return {url:pathToFileURL(input.root+'/static/vendor/three-r187/addons/'+spec.slice(13)).href,shortCircuit:true};\n    if (spec === 'three')") + r"""
globalThis.window={chfBase:'../'};
const libraryIds=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/kits/index.json','utf8')).kits;
const templateLoads=libraryIds.reduce((n,id)=>n+(JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/kits/'+id+'.json','utf8')).templates?.length||0),0);
const libraryMix=libraryIds.map(kit=>({kit,weight:1})),kitLoads=libraryIds.length+1+templateLoads;
const THREE=await import('three');
// Observe the real mount's house slices without adding production telemetry.
registerHooks({resolve(spec,ctx,next){
 if(spec==='./plants.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
 export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/plants.js').href}';
 import {woodMesh as mesh} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/plants.js').href}';
 export function woodMesh(...args){if(globalThis.failWoodMesh)throw Error('woods failed');return mesh(...args);}`),shortCircuit:true};
 if(spec==='./yards.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
 export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/yards.js').href}';
 import {yardPlantSteps as place} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/yards.js').href}';
 export function* yardPlantSteps(options){if(globalThis.failYard===options.record.id)throw Error('invented yard failure');globalThis.observeYard?.(options);return yield* place(options);}`),shortCircuit:true};
 if(spec==='./low_houses.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
 export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/low_houses.js').href}';
 import {lowHouseSteps as merge} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/low_houses.js').href}';
 export function* lowHouseSteps(options){if(globalThis.failLowMerge){globalThis.failLowMerge();throw Error('invented merge failure');}return yield* merge(options);}`),shortCircuit:true};
 if(spec==='./light.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
 export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/light.js').href}';
 import {lightBake as bake} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/light.js').href}';
 export function lightBake(type,house){globalThis.observeLight?.(type);return bake(type,house);}`),shortCircuit:true};
 if(spec==='./kits.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
 export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/kits.js').href}';
 import {loadKits as load} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/kits.js').href}';
 export async function loadKits(...args){const result=await load(...args);globalThis.afterKitsLoaded?.();return result;}`),shortCircuit:true};
 if(spec==='./types.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
  export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/types.js').href}';
  import {houseTypes as build,houseTypeSteps as steps,typePlan as plan} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/types.js').href}';
  export function typePlan(type,...args){if(globalThis.throwTypePlan?.(type))throw Error('invented plan failure');return plan(type,...args);}
  export function houseTypes(records,options){const result=build(records,options);if(globalThis.injectDroppedSpecs)result.dropped_specs=3;globalThis.observeHouseTypes?.(options,result);return result;}
  export function* houseTypeSteps(records,options){globalThis.selectionStarted?.(options);const generator=steps(records,options);let n;try{do{n=generator.next();globalThis.duringSelection?.();if(!n.done)yield n.value;}while(!n.done);}finally{generator.return();}const result=n.value;if(globalThis.injectDroppedSpecs)result.dropped_specs=3;globalThis.observeHouseTypes?.(options,result);return result;}`),shortCircuit:true};
 if(spec==='./bake.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
  import {bakeType as bake} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/bake.js').href}';
  export function bakeType(plan,kit,tier,options){if(globalThis.testBake)return globalThis.testBake(plan);globalThis.observeBake?.();globalThis.assertNoGesture?.('build');const guard=options.beforeExtract;return bake(plan,kit,tier,{...options,beforeExtract:async()=>{await guard();globalThis.assertNoGesture?.('extract');}});}`),shortCircuit:true};
 if(spec==='./houses.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
  export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/houses.js').href}';
  import {houseParts as build} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/houses.js').href}';
  export function* houseParts(...args){
   const generator=build(...args),t=globalThis.houseTiming={slices:[],start:performance.now(),active:true,maxHouse:0},start=t.start;
   try{while(true){const before=performance.now(),step=generator.next();t.maxHouse=Math.max(t.maxHouse,performance.now()-before);if(step.done){t.slices.push(performance.now()-t.start);t.active=false;t.total=performance.now()-start;t.houses=step.value.houses;return step.value;}yield step.value;}}
   finally{t.active=false;}
  }`),shortCircuit:true};
 return next(spec,ctx);
}});
globalThis.requestIdleCallback=fn=>{
 globalThis.observeYield?.();
 const t=globalThis.houseTiming;
 if(t?.active){t.slices.push(performance.now()-t.start);t.paused=true;}
 setTimeout(()=>{if(t?.active&&t.paused){t.start=performance.now();t.paused=false;}fn();},0);
};

const {woodAtlasLayout,WOOD_LOOKS}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/plants.js').href);
const testAtlas={texture:new THREE.Texture(),layout:woodAtlasLayout(),aspects:WOOD_LOOKS.map(()=>.75)};
const acquireWoods=()=>({ready:Promise.resolve(testAtlas),release(){}});
const {mountNeighbourhood}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/view.js').href);
const {yardRect}=await import(pathToFileURL(input.root+'/static/twin/yard_bounds.js').href);
const {groundAt}=await import(pathToFileURL(input.root+'/static/twin/twin_ground.js').href);
const plan={buildings:[],site:{lot:ring(-30,-10,60,20),grade_marks:[]}};
const scene=new THREE.Scene(),stage={centre:[0,0],radius:450};
const {materialSlot,kitMaterial}=await import(pathToFileURL(input.root+'/static/twin/twin_library.js').href);
function catalogueFor(){const cache=new Map(),role=r=>{const key='role:'+r;if(!cache.has(key))cache.set(key,kitMaterial(r,input.kit,'high'));return cache.get(key);};return (id,r)=>({material:materialSlot({id},r,input.kit,'high',cache,role),colour:input.kit.manifest[id]?.color||null});}
const isStreetCopies=url=>url.pathname.endsWith('/api/house/twin/street-houses');
const readKitJson=url=>isStreetCopies(url)?{copies:[]}:JSON.parse(readFileSync(url,'utf8'));
const mount=(data=fixture(),options={})=>{const v=mountNeighbourhood(scene,{fetchLightBytes:async url=>readFileSync(url),fetchKitJson:async url=>readKitJson(url),plan,tier:'high',stage,edgeHeight:(x,y)=>groundAt(plan,x,y),acquireWoods,fetchData:async()=>data,...(options.kit?{materialFor:catalogueFor()}:{}),...options});const ready=v.ready;v.ready=ready.then(async result=>{await new Promise(r=>setTimeout(r,10));return result;});for(const name of ['reload','setStage']){const original=v[name].bind(v);v[name]=async(...args)=>{const result=await original(...args);await new Promise(r=>setTimeout(r,10));return result;};}return v;};
async function check(name,fn){if(process.env.VIEW_FILTER&&!process.env.VIEW_FILTER.split('|').some(filter=>name.includes(filter)))return;try{await fn();passed++;console.log('ok',name);}catch(e){failed++;console.log('FAIL',name,e.stack);}}

async function waitWoods(v){for(let i=0;i<1000&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,5));assert.ok(v.group.getObjectByName('neighbourhood-woods'));}
// VIEW_CHECKS: consumers above this boundary share fixtures, not test runs.
const reviewPause=ms=>new Promise(r=>setTimeout(r,ms));
async function reviewSettled(v){for(let i=0;i<2000&&!v.settled;i++)await reviewPause(5);assert.ok(v.settled,JSON.stringify(v.metrics));}
function reviewBake(p,triangles=0){
 const b=p.buildings[0],source={wall:new THREE.BoxGeometry(),roof:new THREE.BoxGeometry()},slots={};
 for(const [key,role]of [['wall','siding'],['roof','roof']]){const r=b.materials[role];slots[key]={slot:key==='wall'?'cladding':'roof',id:r.id,...(r.part?{part:r.part}:{}),...(r.accent?{accent:r.color}:{})};}
 if(triangles)source.wall.setIndex(new THREE.BufferAttribute(new Uint32Array(triangles*3),1));
 return {source,slots,stats:{build_ms:0,extract_ms:0},dispose(){Object.values(source).forEach(g=>g.dispose());}};
}
for(const typed of [false,true])await check('review 1 reused houses retain colour-only repaint '+typed,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];
 const lawn=new THREE.MeshStandardMaterial({color:'#223344'});let bakes=0;
 globalThis.testBake=p=>{bakes++;return reviewBake(p);};
 const v=mount(d,{...(typed?{kit:{}}:{}),getLawnMaterial:()=>lawn,materialFor:()=>({material:null,colour:null})});
 try{await v.ready;await reviewSettled(v);const meshes=v.group.children.filter(m=>m.name.startsWith('neighbourhood-house-'));lawn.color.set('#334455');await v.setStage(stage);await reviewSettled(v);
  const before=bakes;v.setHousePicks(d.houses[0].id,{colours:{wall:'#ff0066'}});await reviewSettled(v);assert.equal(bakes,before,'colour edit never bakes');meshes.forEach(m=>assert.ok(v.group.children.includes(m),'house mesh retained'));
 }finally{v.dispose();lawn.dispose();delete globalThis.testBake;}
});
await check('review 2 swaps exceed draws in place and use light above triangle tolerance',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];let builds=0,huge=false;
 globalThis.observeHouseTypes=()=>builds++;globalThis.testBake=p=>reviewBake(p,huge?390000:0);
 const v=mount(d,{kit:{},viewer:true,materialFor:()=>({material:null,colour:null})});
 try{await v.ready;await reviewSettled(v);const other=v.group.children.filter(m=>m.isBatchedMesh).flatMap(m=>m.userData.instances.filter(i=>i.house===d.houses[1].id).map(i=>[m,i.id]));
  const terrain=v.group.getObjectByName('neighbourhood-terrain');
  for(let i=0;i<30;i++){const m=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial());v.group.add(m);}
  const zero=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial());zero.geometry.setDrawRange(0,0);v.group.add(zero);
  const near=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial());near.userData.woodNear=true;near.userData.activeNearTrees=1;v.group.add(near);
  v.setHousePicks(d.houses[0].id,{materials:{wall:'board_and_batten'}});await reviewSettled(v);
  assert.equal(builds,1,'draw limit never rebuilds a finished street');assert.equal(v.group.getObjectByName(terrain.name),terrain);
  const actual=v.counts().draws-Number(near.visible)-Number(v.group.children.some(m=>m.userData.birds&&m.visible)) + 1;
  assert.equal(v.metrics.picked_draws_over,Math.max(0,actual-30),'same active draws, birds once and no near trees');
  huge=true;v.setHousePicks(d.houses[0].id,{materials:{wall:'stucco'}});await reviewSettled(v);assert.equal(builds,1);assert.ok(v.metrics.houseTriangles<385000,'oversized replacement uses light');
  other.forEach(([m,i])=>assert.ok(m.userData.instances.some(r=>r.id===i&&r.house===d.houses[1].id)&&m.getVisibleAt(i),'neighbour kept'));
 }finally{v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
for(const arrival of ['same','other','map'])await check('review 3 swap poll race '+arrival,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];
 let release,hold=false,builds=0;globalThis.observeHouseTypes=()=>builds++;
 globalThis.testBake=async p=>{if(hold){hold=false;await new Promise(r=>release=r);}return reviewBake(p);};
 const v=mount(d,{kit:{},fetchData:async()=>structuredClone(d),materialFor:()=>({material:null,colour:null})}),id=d.houses[0].id,other=d.houses[1].id;
 try{await v.ready;await reviewSettled(v);const terrain=v.group.getObjectByName('neighbourhood-terrain');hold=true;v.setHousePicks(id,{materials:{wall:'board_and_batten'}});
  for(let i=0;i<1000&&!release;i++)await reviewPause(5);assert.ok(release);
  d.house_colours={stamp:'saved',houses:{[id]:{colours:{},materials:{wall:'board_and_batten'}}}};await v.acceptHouseColours(d.house_colours,id);v.releaseHousePicks(id);
  if(arrival==='other')d.house_colours.houses[other]={materials:{wall:'stucco'}};
  if(arrival==='map')d.stamp='different-map';
  const reload=v.reload();await reviewPause(40);release();await reload;await reviewSettled(v);
  assert.equal(builds,arrival==='map'?2:1);assert.equal(v.group.getObjectByName(terrain.name)===terrain,arrival!=='map');
  if(arrival==='other')assert.equal(v.houseLook(other).materials.wall,'stucco');
 }finally{release?.();v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
// The viewer sends the stage back on every repaint (syncStage). That must
// never read a pick still being swapped in as a street that is out of date.
await check('stage sync on every repaint never rebuilds a street for a material pick',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];
 let builds=0;globalThis.observeHouseTypes=()=>builds++;globalThis.testBake=async p=>{await reviewPause(80);return reviewBake(p);};
 const v=mount(d,{kit:{},fetchData:async()=>structuredClone(d),onChange(h){void h.setStage({...stage});},materialFor:()=>({material:null,colour:null})}),id=d.houses[0].id;
 try{await v.ready;await reviewSettled(v);const first=builds,terrain=v.group.getObjectByName('neighbourhood-terrain');
  for(const wall of ['board_and_batten','stucco','brick']){v.setHousePicks(id,{colours:{wall:'#336699'},materials:{wall}});await reviewPause(60);await v.setStage({...stage});await reviewSettled(v);
   assert.equal(v.houseLook(id).materials.wall,wall);}
  d.house_colours={stamp:'2',houses:{[id]:{colours:{},materials:{wall:'stucco'}}}};v.releaseHousePicks(id);await v.reload();await reviewSettled(v);
  assert.equal(v.houseLook(id).materials.wall,'stucco');
  assert.equal(builds,first,'one house is swapped, the street stays');assert.equal(v.group.getObjectByName(terrain.name),terrain);
 }finally{v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
await check('a swap cancelled by a stage edit that is undone starts again',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];
 let builds=0,release,hold=false;globalThis.observeHouseTypes=()=>builds++;
 globalThis.testBake=async p=>{if(hold){hold=false;await new Promise(r=>release=r);}return reviewBake(p);};
 const v=mount(d,{kit:{},materialFor:()=>({material:null,colour:null})}),id=d.houses[0].id;
 const drawn=()=>v.group.children.some(m=>m.isBatchedMesh&&m.userData.materialId==='board_and_batten'&&m.userData.instances.some(i=>i.house===id));
 try{await v.ready;await reviewSettled(v);const first=builds;hold=true;v.setHousePicks(id,{materials:{wall:'board_and_batten'}});
  for(let i=0;i<1000&&!release;i++)await reviewPause(5);assert.ok(release);assert.equal(drawn(),false);
  void v.setStage({...stage,radius:stage.radius+40});await v.setStage({...stage});release();await reviewSettled(v);
  assert.equal(drawn(),true,'the pick is drawn');assert.equal(builds,first);
 }finally{release?.();v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
for(const tier of ['low','high'])await check('picks of a house that is not drawn never rebuild the street '+tier,async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];const v=mount(d,{tier,fetchData:async()=>structuredClone(d)});
 try{await v.ready;await reviewSettled(v);const terrain=v.group.getObjectByName('neighbourhood-terrain'),old=v.group.children.filter(m=>m.name.startsWith('neighbourhood-house-'));
  d.house_colours={stamp:'2',houses:{'not-drawn':{colours:{wall:'#123456'},materials:{wall:'stucco'}}}};await v.reload();await reviewPause(80);await reviewSettled(v);
  assert.ok(v.group.getObjectByName(terrain.name)===terrain,'street kept');old.forEach(m=>assert.ok(v.group.children.includes(m),'houses kept'));
 }finally{v.dispose();}
});
await check('a cancelled swap of a house the new map lost leaves the street alone',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];const gone=d.houses[0].id;
 let builds=0,release,hold=false;globalThis.observeHouseTypes=()=>builds++;
 globalThis.testBake=async p=>{if(hold){hold=false;await new Promise(r=>release=r);}return reviewBake(p);};
 const v=mount(null,{fetchData:async()=>structuredClone(d),kit:{},materialFor:()=>({material:null,colour:null})});
 try{await v.ready;await reviewSettled(v);hold=true;v.setHousePicks(gone,{materials:{wall:'board_and_batten'}});for(let i=0;i<1000&&!release;i++)await reviewPause(5);assert.ok(release);
  d.stamp='map-2';d.houses=[d.houses[1]];await v.reload();const before=builds,terrain=v.group.getObjectByName('neighbourhood-terrain');
  release();await reviewPause(80);await reviewSettled(v);assert.equal(builds,before);assert.ok(v.group.getObjectByName(terrain.name)===terrain,'street kept');
 }finally{release?.();v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
for(const [tier,fail] of [['high',false],['high',true],['low',false],['low',true]])await check('a material picked while types build reaches a plain house '+tier+' types fail='+fail,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];const id=d.houses[1].id;
 let builds=0,v=null;globalThis.testBake=p=>reviewBake(p);
 globalThis.observeHouseTypes=()=>{if(++builds===1)v.setHousePicks(id,{materials:{wall:'brick'}});if(fail)throw Error('no types today');};
 v=mount(d,{tier,kit:{},fetchLightBytes:async()=>{throw Error('no light');},materialFor:(_,role)=>{if(['walls','roof'].includes(role))return {material:null,colour:null};throw Error('no batch');}});
 const drawn=()=>v.group.children.some(m=>m.name==='neighbourhood-house-wall:brick_red'&&m.userData.shellRanges?.some(r=>r.house===id));
 try{await v.ready;for(let i=0;i<400&&!drawn();i++)await reviewPause(5);assert.ok(drawn(),v.group.children.map(m=>m.name).join());
  await reviewPause(200);const n=builds;await reviewPause(300);assert.equal(builds,n,'no rebuild loop');
 }finally{v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
// Shell meshes that show this house now, by name.
const shellsOf=(v,id)=>v.group.children.filter(m=>m.userData.activeShells?.includes(id)||!m.userData.activeShells&&m.userData.shellRanges?.some(r=>r.house===id)).map(m=>m.name);
await check('a material picked and released while plain houses are made is not kept',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];const id=d.houses[0].id;let v=null,phase=0;
 globalThis.observeYield=()=>{if(v&&!phase){phase=1;v.setHousePicks(id,{materials:{wall:'brick'}});}};
 v=mount(d,{materialFor:key=>{if(key==='brick_red'&&phase===1){phase=2;v.setHousePicks(id,null);}return {material:null,colour:null};}});
 try{await v.ready;for(let i=0;i<300&&shellsOf(v,id).includes('neighbourhood-house-wall:brick_red');i++)await reviewPause(5);await reviewSettled(v);assert.equal(phase,2,'the pick was drawn, then released');
  assert.ok(shellsOf(v,id).includes('neighbourhood-house-wall:siding'),shellsOf(v,id).join());assert.ok(!shellsOf(v,id).includes('neighbourhood-house-wall:brick_red'));
 }finally{v.dispose();delete globalThis.observeYield;}
});
await check('a new map with another cladding builds plain houses once',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id,streets=new Set();
 const v=mount(null,{fetchData:async()=>structuredClone(d),onChange:h=>{const t=h.group.getObjectByName('neighbourhood-terrain');if(t)streets.add(t.uuid);}});
 try{await v.ready;await reviewSettled(v);assert.equal(streets.size,1);d.stamp='map-2';d.houses[0].finish.cladding='stucco';await v.reload();await reviewPause(80);await reviewSettled(v);
  assert.ok(shellsOf(v,id).includes('neighbourhood-house-wall:stucco'));assert.equal(streets.size,2,'one build for the new map');
 }finally{v.dispose();}
});
await check('batches that fail after a house was shown never loop',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32),house(-80,-100,'gable',0,40,32)];for(const h of d.houses)h.finish.cladding='stucco_other';
 let builds=0,thrown=0,v=null;globalThis.observeHouseTypes=()=>builds++;globalThis.testBake=p=>reviewBake(p);
 v=mount(d,{kit:{},materialFor:()=>({material:null,colour:null}),onChange:h=>{if(h.group.children.some(m=>m.isBatchedMesh)&&!h.housesReady){thrown++;throw Error('no paint');}}});
 try{await v.ready;await reviewPause(600);assert.ok(thrown,'the failure happened');assert.equal(builds,1,'no rebuild loop');assert.ok(v.settled);
  for(const h of d.houses)assert.ok(shellsOf(v,h.id).includes('neighbourhood-house-wall:stucco_other'),'plain house shown');
 }finally{v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
await check('a pick on a plain house reaches a Low street whose houses are replaced twice',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const clock=Date.now,lawn=new THREE.MeshStandardMaterial({color:'#336633'}),missing=[];let fail=true,id=null,edit=null,armed=false;
 const file=u=>String(u).split('/').pop();let v=null;
 globalThis.observeHouseTypes=(_,result)=>{
  if(!armed){globalThis.lastTypes=result;return;}
  if(edit)return;v.setHousePicks(id,{materials:{wall:'brick'}});lawn.color.set('#224422');edit=v.setStage(stage);
 };
 v=mount(d,{tier:'low',kit:input.kit,getLawnMaterial:()=>lawn,fetchLightBytes:async url=>{const f=file(url);if(missing.length<2&&!missing.includes(f)&&fail)missing.push(f);if(f===missing[1]||fail&&f===missing[0])throw Error('missing');return readFileSync(url);}});
 try{await v.ready;await waitWoods(v);assert.equal(missing.length,2);
  const byType=new Map(globalThis.lastTypes.types.map(t=>[t.id,t.spec.template]));id=Object.entries(globalThis.lastTypes.assign).find(([,f])=>missing[1].startsWith(byType.get(f.type)+'.'))[0];
  assert.ok(shellsOf(v,id).includes('neighbourhood-house-wall:siding'),'plain before the pick');const before=v.metrics.light_lots;
  armed=true;fail=false;Date.now=()=>clock()+31000;await v.reload();for(let i=0;i<1500&&!edit;i++)await reviewPause(5);assert.ok(edit);await edit;
  for(let i=0;i<1000&&!(v.housesReady&&shellsOf(v,id).includes('neighbourhood-house-wall:brick_red'));i++)await reviewPause(5);
  assert.ok(v.metrics.light_lots>before,'the late file arrived');assert.equal(v.houseLook(id).materials.wall,'brick');assert.ok(shellsOf(v,id).includes('neighbourhood-house-wall:brick_red'),shellsOf(v,id).join());
 }finally{v.dispose();lawn.dispose();Date.now=clock;delete globalThis.observeHouseTypes;delete globalThis.lastTypes;}
});
await check('a refresh that undoes an edit reports a settled street',async()=>{
 const d=fixture(),seen=[];const v=mount(d,{stageFor:()=>stage,onChange:h=>seen.push(h.settled)});
 try{await v.ready;await reviewSettled(v);seen.length=0;void v.setStage({...stage,radius:stage.radius-30});await v.reload();assert.ok(seen.length);assert.equal(seen.at(-1),true);
 }finally{v.dispose();}
});
for(const light of [true,false])for(const cost of [370000,390000])await check('review 2 triangle swap tolerance cost='+cost+' light='+light,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.cover=[];d.houses=[house(0,-100,'gable',0,40,32)];let builds=0,swapping=false;
 globalThis.observeHouseTypes=()=>builds++;globalThis.testBake=p=>reviewBake(p,swapping?cost:0);
 const timeout=globalThis.setTimeout;globalThis.setTimeout=(fn,ms,...args)=>ms===30000?987652:timeout(fn,ms,...args);
 const v=mount(d,{kit:{},fetchLightBytes:async url=>{if(!light)throw Error('no light');return readFileSync(url);},materialFor:()=>({material:null,colour:null})});
 try{await v.ready;const terrain=v.group.getObjectByName('neighbourhood-terrain');swapping=true;v.setHousePicks(d.houses[0].id,{materials:{wall:'board_and_batten'}});
  for(let i=0;i<2000&&v.houseUpdating(d.houses[0].id);i++)await reviewPause(5);
  assert.equal(builds,1,'triangle overflow swaps one house');assert.equal(v.group.getObjectByName(terrain.name),terrain);
  assert.equal(v.metrics.houseTriangles>350000,!light||cost===370000,'10% tolerance, light only when available');
 }finally{v.dispose();globalThis.setTimeout=timeout;delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
await check('review 4 failed batches settle and retry only after picks or map change',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];d.houses[0].finish.cladding='stucco_other';let builds=0,attempts=0;
 globalThis.observeHouseTypes=()=>builds++;globalThis.testBake=p=>reviewBake(p);
 const v=mount(null,{fetchData:async()=>structuredClone(d),kit:{},materialFor:(_,role)=>{if(['walls','roof'].includes(role))return {material:null,colour:null};attempts++;throw Error('review batch failure');}});
 try{await v.ready;assert.match(v.metrics.error,/review batch failure/);assert.ok(v.group.children.some(m=>m.userData.shellRanges),'usable plain shell survives batch failure');await reviewPause(400);const before=builds,count=attempts;await reviewPause(400);assert.equal(builds,before,'no rebuild loop');assert.equal(attempts,count);assert.ok(v.settled);
  await v.reload();await reviewPause(40);assert.equal(attempts,count,'same data never retries');
  v.setHousePicks(d.houses[0].id,{materials:{wall:'board_and_batten'},colours:{wall:'#123456'}});await reviewSettled(v);assert.ok(attempts>count,'new material picks allow one attempt');const after=attempts;
  d.stamp='new-map';await v.reload();await reviewSettled(v);assert.ok(attempts>after,'new map allows another attempt');
 }finally{v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
for(const merged of [false,true])await check('review 6 automatic brick ignores wall tint '+merged,async()=>{
 const d=fixture();d.houses=Array.from({length:merged?16:1},(_,i)=>{const h=house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32);h.finish.cladding=i===0?'brick_red':'wall_'+i;return h;});
 const v=mount(d,{tier:merged?'low':'high'}),id=d.houses[0].id;
 try{await v.ready;await reviewSettled(v);const mesh=v.group.children.find(m=>m.userData.shellRanges?.some(r=>r.house===id)&&m.name.includes(merged?'plain-low':'wall:'));
  assert.ok(mesh);const before=mesh.geometry.attributes.color.array.slice();v.setHousePicks(id,{colours:{wall:'#00ff00'}});await reviewSettled(v);
  assert.ok(mesh.geometry.attributes.color.array.every((v,i)=>v===before[i]),'automatic brick keeps its colours');
 }finally{v.dispose();}
});
for(const overlapping of [false,true])await check('review 8 ack survives yielding picks '+overlapping,async()=>{
 const d=fixture();d.houses=d.houses.slice(0,3);const [a,b]=d.houses.map(h=>h.id),v=mount(d);const now=performance.now;
 try{await v.ready;await reviewSettled(v);let ack,triggered=false;
  performance.now=()=>now.call(performance)+100*(globalThis.reviewClock=(globalThis.reviewClock||0)+1);
  globalThis.observeYield=()=>{if(!triggered){triggered=true;ack=v.acceptHouseColours({stamp:'ack-b',houses:{[b]:{colours:{wall:'#222222'}}}},b);}};
  const houses={[a]:{colours:{wall:'#111111'}}};
  if(overlapping)await v.acceptHouseColours({stamp:'ack-a',houses},a);else{d.house_colours={stamp:'fetch',houses};await v.reload();}
  await ack;assert.ok(triggered);assert.equal(v.data.house_colours.houses[b].colours.wall,'#222222');assert.equal(v.housePicks(b).colours.wall,'#222222');
 }finally{performance.now=now;delete globalThis.observeYield;delete globalThis.reviewClock;v.dispose();}
});
for(const nearFt of [100,450])await check('review budget 22 houses one picked material High near='+nearFt,async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:22},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 d.house_colours={stamp:'one',houses:{[d.houses[0].id]:{materials:{wall:'board_and_batten'}}}};
 const v=mount(d,{kit:input.kit,viewer:true,nearFt,buildNearTree:async()=>({triangles:24,parts:Array.from({length:2},()=>({geometry:new THREE.BoxGeometry(),material:new THREE.MeshStandardMaterial()}))})});
 try{await v.ready;await reviewSettled(v);
  const camera=new THREE.PerspectiveCamera(38);camera.position.set(0,10,0);camera.updateMatrixWorld(true);v.group.updateMatrixWorld(true);v.update(camera);v.updateBirds(10,{precip:'none',rate:0},90,true,false);
  const active=m=>m.isMesh&&m.visible!==false&&(m.isBatchedMesh?m.userData.triangles>0:(!m.isInstancedMesh||m.count>0)&&Math.min(m.geometry.drawRange.count,m.geometry.index?.count??m.geometry.attributes.position.count)>0);
  const rows=v.group.children.filter(active),budget=rows.filter(m=>!m.userData.woodNear&&!m.userData.birds).length+1;
  console.log('REVIEW_22_HOUSE_DRAWS '+JSON.stringify({nearFt,total:v.counts().draws,budget,nearTrees:rows.filter(m=>m.userData.woodNear).length,birds:rows.filter(m=>m.userData.birds).length,warmWindows:rows.filter(m=>m.userData.slot==='glass-lit'||m.name.includes('opening-lit')).length,aliases:v.metrics.materialAliases,full:v.metrics.full_lots,light:v.metrics.light_lots}));
  assert.ok(budget<=30,'automatic finishes remain foldable: '+budget);assert.equal(v.metrics.picked_draws_over,0);
 }finally{v.dispose();}
});
await check('plain material rebuild and merged Low repaint including undo',async()=>{
 for(const tier of ['low','high'])for(const merged of [false,true]){
  if(merged&&tier!=='low')continue;
  const d=fixture();d.houses=merged?Array.from({length:16},(_,i)=>{const h=house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32);h.finish.cladding='wall_'+i;return h;}):[house(0,-100,'gable',0,40,32)];
  const id=d.houses[0].id,v=mount(d,{tier});
  const settle=async()=>{for(let i=0;i<2000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.ok(v.settled);};
  try{await v.ready;const original=[...v.group.children],mesh=merged?v.group.getObjectByName('neighbourhood-house-plain-low'):v.group.children.find(m=>m.userData.shellRanges),saved=mesh.geometry.attributes.color.array.slice();
   for(const wall of ['brick','brick_brown','brick_buff','stucco','lap_siding_smooth']){v.setHousePicks(id,{materials:{wall,roof:'slate'},colours:{wall:'#ff0066'}});await settle();assert.equal(v.houseLook(id).materials.wall,wall);
    if(merged)assert.equal(v.group.getObjectByName('neighbourhood-house-plain-low'),mesh);
    else assert.ok(!v.group.children.includes(mesh));
   }
   v.releaseHousePicks(id);await settle();
   if(merged){assert.equal(v.group.getObjectByName('neighbourhood-house-plain-low'),mesh);assert.deepEqual(mesh.geometry.attributes.color.array,saved);original.forEach(m=>assert.ok(v.group.children.includes(m)));}
   else assert.equal(v.houseLook(id).materials.wall,d.houses[0].finish.cladding);
  }finally{v.dispose();}
 }
});
await check('picked draws exceed thirty without folding a picked finish',async()=>{
 const {MATERIAL_CHOICES}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/colours.js'));
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=Array.from({length:12},(_,i)=>house(-250+(i%6)*90,-100-Math.floor(i/6)*70,'gable',0,40,32));
 d.house_colours={stamp:'all-picked',houses:Object.fromEntries(d.houses.map((h,i)=>[h.id,{materials:{wall:MATERIAL_CHOICES.wall[i%11],roof:MATERIAL_CHOICES.roof[i%6]}}]))};
 globalThis.testBake=p=>{
  const b=p.buildings[0],slots={},source={};
  for(const [key,slot,ref]of [['wall','cladding',b.materials.siding],['porch','porch',b.materials.siding],['roof','roof',b.materials.roof],['trim','trim',{id:'painted_trim'}],['door','door',{id:'painted_trim'}],['garage','garage',{id:'painted_trim'}],['glass','glass',{id:'pane'}]]){
   slots[key]={slot,id:ref.id,...(ref.part?{part:ref.part}:{})};source[key]=new THREE.BoxGeometry();
  }
  return {slots,source,stats:{build_ms:0,extract_ms:0},dispose(){Object.values(source).forEach(g=>g.dispose());}};
 };
 const v=mount(d,{tier:'high',kit:{},nearFt:450,materialFor:()=>({material:null,colour:null})});
 try{await v.ready;assert.equal(v.metrics.full_lots,12);
  const picked=new Set(d.houses.flatMap(h=>Object.values(d.house_colours.houses[h.id].materials)));
  const {KIT_MATERIALS}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/types.js'));const ids=new Set([...picked].map(k=>KIT_MATERIALS[k]));
  for(const [from]of v.metrics.materialAliases)assert.ok(!['cladding','roof','porch'].includes(JSON.parse(from)[0])||!ids.has(JSON.parse(from)[1]),from);
  assert.ok(v.metrics.picked_draws_over>0,JSON.stringify(v.metrics));
 }finally{v.dispose();delete globalThis.testBake;}
});

await check('full material swaps cancel, fail safely, fetch and dispose',async()=>{
 let d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id;
 let release=null,hold=false,fail=false,bakes=0;
 globalThis.testBake=async p=>{
  bakes++;if(hold)await new Promise(r=>release=r);if(fail)throw Error('invented material bake failure');
  const b=p.buildings[0],slots={},source={};for(const [key,role]of [['wall','siding'],['roof','roof']]){
   const r=b.materials[role];slots[key]={slot:key==='wall'?'cladding':'roof',id:r.id,...(r.part?{part:r.part}:{}),...(r.accent?{accent:r.color}:{})};source[key]=new THREE.BoxGeometry();
  }
  return {slots,source,stats:{build_ms:0,extract_ms:0},dispose(){Object.values(source).forEach(g=>g.dispose());}};
 };
 const v=mount(d,{tier:'high',kit:{},fetchData:async()=>structuredClone(d),materialFor:()=>({material:null,colour:null})});
 const wait=async()=>{for(let i=0;i<4000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.ok(v.settled);};
 const visible=()=>v.group.children.filter(m=>m.isBatchedMesh).flatMap(m=>m.userData.instances.filter(i=>i.house===id&&m.getVisibleAt(i.id)).map(i=>[m,i.id]));
 try{
  await v.ready;await wait();assert.equal(v.metrics.full_lots,1);
  const original=visible();assert.ok(original.length);
  globalThis.observeYield=()=>assert.equal(visible().length,original.length,'whole old or whole new house at every wait');
  hold=true;v.setHousePicks(id,{materials:{wall:'board_and_batten'}});
  for(let i=0;i<1000&&!release;i++)await new Promise(r=>setTimeout(r,5));assert.ok(release);assert.equal(v.settled,false);
  original.forEach(([m,i])=>assert.ok(m.getVisibleAt(i)));
  v.setHousePicks(id,{materials:{wall:'stucco'}});v.releaseHousePicks(id);hold=false;release();await wait();
  assert.equal(visible().length,original.length);original.forEach(([m,i])=>assert.ok(m.getVisibleAt(i)));
  fail=true;v.setHousePicks(id,{materials:{wall:'board_and_batten'}});await wait();assert.match(v.metrics.error,/invented material bake failure/);
  const count=bakes;await new Promise(r=>setTimeout(r,30));assert.equal(bakes,count);original.forEach(([m,i])=>assert.ok(m.getVisibleAt(i)));
  fail=false;v.releaseHousePicks(id);d.house_colours={stamp:'new',houses:{[id]:{materials:{wall:'stucco',roof:'slate'},colours:{wall:'#ff0066'}}}};
  await v.reload();await wait();assert.equal(v.houseLook(id).materials.wall,'stucco');assert.ok(v.group.children.some(m=>m.userData.materialId==='white_plaster_02'));
  hold=true;release=null;v.setHousePicks(id,{materials:{wall:'board_and_batten'}});
  for(let i=0;i<1000&&!release;i++)await new Promise(r=>setTimeout(r,5));assert.ok(release);
  v.releaseHousePicks(id);d.house_colours={stamp:'newer',houses:{[id]:{materials:{wall:'painted_brick',roof:'standing_seam'}}}};await v.reload();
  hold=false;release();await wait();assert.equal(v.houseLook(id).materials.wall,'painted_brick');assert.ok(v.group.children.some(m=>m.userData.materialId==='brick_painted'));
  delete globalThis.observeYield;hold=true;release=null;v.setHousePicks(id,{materials:{wall:'board_and_batten'}});
  for(let i=0;i<1000&&!release;i++)await new Promise(r=>setTimeout(r,5));assert.ok(release);v.dispose();release();await new Promise(r=>setTimeout(r,30));assert.equal(v.group.children.length,0);
 }finally{delete globalThis.observeYield;release?.();v.dispose();delete globalThis.testBake;}
});

for(const tier of ['low','medium','high'])await check('material swaps keep neighbours and buffers '+tier,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(80,-100,'gable',0,40,32)];
 globalThis.testBake=()=>{throw Error('use light fixture');};
 const v=mount(d,{tier,kit:{},materialFor:()=>({material:null,colour:null})}),id=d.houses[0].id,other=d.houses[1].id;
 const settled=async()=>{for(let i=0;i<4000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.ok(v.settled,JSON.stringify(v.metrics));};
 const snapshot=()=>v.group.children.filter(m=>m.isBatchedMesh).flatMap(m=>m.userData.instances.filter(i=>i.house===other).map(i=>[m,i.id,m.getMatrixAt(i.id,new THREE.Matrix4()).elements.slice(),m.getColorAt(i.id,new THREE.Color()).toArray(),m.getVisibleAt(i.id)]));
 const size=()=>v.group.children.filter(m=>m.isBatchedMesh).reduce((n,m)=>n+m.geometry.attributes.position.array.byteLength+m.geometry.index.array.byteLength,0);
 try{await v.ready;await settled();const same=v.houseLook(id).materials,own=v.group.children.filter(m=>m.isBatchedMesh).flatMap(m=>m.userData.instances.filter(i=>i.house===id).map(i=>[m,i.id]));v.setHousePicks(id,{materials:same});await settled();own.forEach(([m,i])=>assert.ok(m.userData.instances.some(row=>row.id===i&&row.house===id)));v.releaseHousePicks(id);await settled();
  const before=snapshot(),bytes=size(),low=v.group.children.filter(m=>m.userData.lowHouseOwned);
  const untouched=v.group.children.filter(m=>!m.isBatchedMesh&&!m.userData.lowHouseOwned&&!m.userData.shellRanges);
  for(let n=0;n<100;n++){
   v.setHousePicks(id,{materials:{wall:n%2?'lap_siding_smooth':'brick_buff',roof:n%2?'slate':'standing_seam'},colours:{wall:'#ff0066'}});
   await settled();assert.equal(v.houseLook(id).materials.wall,n%2?'lap_siding_smooth':'brick_buff');
   if(!n)assert.equal(v.houseLook(id).colours.wall,'#bb9d70');
  }
  if(tier!=='low'){
   const after=snapshot();assert.equal(after.length,before.length);
   before.forEach(([mesh,i,m,c,visible],k)=>{assert.equal(after[k][0],mesh);assert.equal(after[k][1],i);assert.deepEqual(after[k][2],m);assert.deepEqual(after[k][3],c);assert.equal(after[k][4],visible);});
   assert.ok(size()<=bytes*2,`${size()} > ${bytes} * 2`);
  }else low.forEach(m=>assert.ok(v.group.children.includes(m)));
  untouched.forEach(m=>assert.ok(v.group.children.includes(m)));
  v.setHousePicks(id,{materials:{wall:'stucco'}});v.setHousePicks(id,{materials:{wall:'board_and_batten'}});v.setHousePicks(id,{materials:{wall:'lap_siding_smooth',roof:'slate'},colours:{wall:'#ff0066'}});await settled();
 }finally{v.dispose();delete globalThis.testBake;}
});

for(const tier of ['low','high'])await check('fetched picks and local holds during traced build '+tier,async()=>{
 let d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];const id=d.houses[0].id;
 let release,held=false,builds=0;const gate=new Promise(r=>release=r);
 globalThis.observeHouseTypes=()=>builds++;globalThis.testBake=()=>{throw Error('use light fixture');};
 const v=mount(d,{tier,kit:{},materialFor:()=>({material:null,colour:null}),fetchData:async()=>structuredClone(d),fetchLightBytes:async url=>{held=true;await gate;return readFileSync(url);}});
 try{
 for(let i=0;i<1000&&!held;i++)await new Promise(r=>setTimeout(r,5));assert.ok(held);
 const shells=v.group.children.filter(m=>m.name.startsWith('neighbourhood-house-'));
 v.setHousePicks(id,{colours:{wall:'#ff0066'}});
 d.house_colours={stamp:'during',houses:{[id]:{colours:{wall:'#ffffff'}}}};
 await v.reload();assert.equal(v.housePicks(id).colours.wall,'#ff0066');assert.equal(builds,1);
 shells.forEach(m=>assert.ok(v.group.children.includes(m)));
 release();await v.ready;assert.equal(builds,1);assert.ok(v.metrics.light_lots>0);assert.equal(v.houseLook(id).colours.wall,'#ff0066');
 const objects=[...v.group.children];v.releaseHousePicks();assert.equal(v.houseLook(id).colours.wall,'#ffffff');
 d.house_colours={stamp:'after',houses:{[id]:{colours:{wall:'#000000'}}}};await v.reload();assert.equal(builds,1);objects.forEach((m,i)=>assert.equal(v.group.children[i],m));
 assert.equal(v.houseLook(id).colours.wall,'#000000');
 }finally{release();v.dispose();delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});

for(const mode of ['normal','slow light','failed light','slow kit','late woods','near trees','reload','edit','no map'])await check('settled getter '+mode,async()=>{
 let release;const gate=new Promise(r=>release=r);let held=false;
 const d=fixture();d.mix=libraryMix;d.houses=[house(0,-100,'gable',0,40,32)];
 const options={kit:input.kit,tier:'low'};
 if(mode==='slow light'||mode==='failed light')options.fetchLightBytes=async url=>{held=true;if(mode==='failed light')throw Error('offline');await gate;return readFileSync(url);};
 if(mode==='slow kit')options.fetchKitJson=async url=>{held=true;await gate;return readKitJson(url);};
 if(mode==='late woods')options.acquireWoods=()=>({ready:gate.then(()=>testAtlas),release(){}});
 if(mode==='near trees'){options.tier='high';options.buildNearTree=async look=>{held=true;await gate;return {triangles:12,parts:[{geometry:new THREE.BoxGeometry(),material:new THREE.MeshStandardMaterial({name:look.id})}]};};}
 let refetch=false;if(mode==='reload')options.fetchData=async()=>{if(refetch)await gate;return structuredClone(d);};
 const nativeTimeout=globalThis.setTimeout;let retry;
 if(mode==='failed light')globalThis.setTimeout=(fn,ms,...args)=>ms===30000?(retry=fn,123456):nativeTimeout(fn,ms,...args);
 const v=mount(mode==='no map'?{status:'none'}:d,options);
 try{
  if(mode==='slow light'||mode==='slow kit'){for(let i=0;i<1000&&!held;i++)await new Promise(r=>setTimeout(r,5));assert.ok(held);assert.equal(v.settled,false);release();}
  await v.ready;
  if(mode==='late woods'){assert.equal(v.settled,false);release();}
  if(mode==='near trees'){for(let i=0;i<2000&&!held;i++)await new Promise(r=>setTimeout(r,5));assert.ok(held);await new Promise(r=>setTimeout(r,200));assert.equal(v.settled,false,'near models are still loading');release();}
  if(mode==='reload'){for(let i=0;i<1000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.settled,true);refetch=true;const pending=v.reload();assert.equal(v.settled,false,'a refresh is still fetching');release();await pending;}
  if(mode==='edit'){const pending=v.setStage({...stage,radius:400});assert.equal(v.settled,false);await pending;}
  if(mode==='failed light'){assert.equal(v.settled,false,'automatic retry is still scheduled');assert.ok(retry);retry();}
  for(let i=0;i<1000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.settled,true);
  assert.equal(Object.getOwnPropertyDescriptor(v,'settled').set,undefined);
 }finally{release();v.dispose();globalThis.setTimeout=nativeTimeout;}
});



await check('woods use live scene lighting without a separate feed on high, low and baked',async()=>{
 for(const tier of ['high','low','baked']){
 const v=mount(fixture(),{tier});
 try{
  await v.ready;await waitWoods(v);
  const cards=v.group.getObjectByName('neighbourhood-woods');
  const {installSeasons}=await import(pathToFileURL(input.root+'/static/twin/sky/seasons.js').href);
  const seasons=installSeasons(scene);seasons.prepare();
  const shader={...THREE.ShaderLib.standard,uniforms:{}};cards.material.onBeforeCompile(shader);
  assert.equal(v.setPlantLight,undefined);
  assert.ok(!Object.keys(shader.uniforms).some(k=>/^bakedPlant(?:Fill|Sun)/.test(k)));
  assert.doesNotMatch(shader.fragmentShader,/bakedPlant(?:Fill|Sun)|woodSunVisibility/);
  assert.match(shader.fragmentShader,/woodFill\(normalize\(mat3\(viewMatrix\) \* bpNormal\)\)/);
  assert.match(shader.fragmentShader,/woodSunRgb = directLight.color \/ PI/);
  assert.match(shader.fragmentShader,/bpSheen \+ reflectedLight.directDiffuse \+ reflectedLight.directSpecular \+ totalEmissiveRadiance/);
  assert.match(shader.fragmentShader,/#include <fog_fragment>/);
  const camera=new THREE.PerspectiveCamera();for(let i=0;i<5;i++)v.update(camera);
  assert.equal(v.group.children.filter(o=>o.name==='neighbourhood-woods').length,1);
  assert.equal(cards.geometry.groups.length,0);assert.ok(cards.userData.textureUnits<=8);seasons.dispose();
 }finally{v.dispose();}
 }
});
await check('settled newest refresh ignores older hanging fetch',async()=>{
 let count=0,release;const gate=new Promise(r=>release=r),d=fixture();
 const v=mount(d,{tier:'low',fetchData:async()=>{if(++count===2)await gate;return structuredClone(d);}});
 try{
  await v.ready;for(let i=0;i<1000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));
  const old=v.reload();assert.equal(v.settled,false);
  await v.reload();for(let i=0;i<1000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(v.settled,true,'newest request owns settled even while old fetch hangs');
  release();await old;assert.equal(v.settled,true);
 }finally{release();v.dispose();}
});
await check('settled getter edit during running build',async()=>{
 let held=false,release;const gate=new Promise(r=>release=r);
 const d=fixture();d.mix=libraryMix;d.houses=[house(0,-100,'gable',0,40,32)];
 const v=mount(d,{tier:'low',kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};held=true;await gate;return readKitJson(url);}});
 try{
  for(let i=0;i<1000&&!held;i++)await new Promise(r=>setTimeout(r,5));assert.ok(held);
  assert.equal(v.settled,false);const pending=v.setStage({...stage,radius:400});assert.equal(v.settled,false);
  release();await Promise.all([v.ready,pending]);
  for(let i=0;i<1000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.settled,true);
 }finally{release();v.dispose();}
});
await check('settled getter failed build',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=[house(0,-100,'gable',0,40,32)];
 globalThis.failLowMerge=()=>{};const v=mount(d,{tier:'low',kit:input.kit});
 try{await v.ready;for(let i=0;i<1000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.match(v.metrics.error,/invented merge failure/);assert.equal(v.settled,true);}finally{globalThis.failLowMerge=null;v.dispose();}
});

await check('regression woods edit starts kit retry without waiting',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=[house(0,-100,'gable',0,40,32)];
 const clock=Date.now;let now=clock(),fail=true,release;const gate=new Promise(r=>release=r);Date.now=()=>now;
 const v=mount(d,{tier:'low',kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(url.pathname.endsWith('/saltbox.json')){if(fail)throw Error('old style failure');await gate;}return readKitJson(url);}});
 try{await v.ready;await waitWoods(v);fail=false;now+=31000;d.woods_mix={oak:1,ash:0,aspen:0,pine:0,brush:.1};
  await Promise.race([v.reload(),new Promise((_,reject)=>setTimeout(()=>reject(Error('woods edit waited for kit')),2000))]);assert.equal(v.woodsMixHand.oak,1);
  release();for(let i=0;i<1500&&v.metrics.error;i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.metrics.error,undefined);
 }finally{release();v.dispose();Date.now=clock;}
});
await check('regression cancel plain merge 500',async()=>{
 globalThis.houseTiming=null; // A preceding check must not trigger this build's cancellation.
 const d=fixture();d.houses=Array.from({length:500},(_,i)=>{const h=house(-380+(i%25)*31,-320+Math.floor(i/25)*32,'gable',0,20,14);h.finish.cladding='wall_'+i;return h;});
 const original=THREE.BufferGeometry.prototype.setIndex;let allocated=0,freed=0,cancelled=false,plainAllocated=false;
 THREE.BufferGeometry.prototype.setIndex=function(a){allocated++;this.addEventListener('dispose',()=>freed++);if(this.attributes.uv&&this.attributes.position.count>10000)plainAllocated=true;return original.call(this,a);};
 let v;globalThis.observeYield=()=>{if(v&&!cancelled&&globalThis.houseTiming?.active===false){cancelled=true;v.dispose();}};
 v=mount(d,{tier:'low'});
 try{assert.equal(await v.ready,false);assert.equal(cancelled,true);assert.equal(plainAllocated,false,'cancel inside merge before GPU geometry');assert.equal(v.group.children.length,0);assert.equal(freed,allocated,'all staged geometries freed once');}
 finally{v.dispose();THREE.BufferGeometry.prototype.setIndex=original;delete globalThis.observeYield;}
});
await check('regression sliced plain merge 500',async()=>{
 const d=fixture();d.houses=Array.from({length:500},(_,i)=>{const h=house(-380+(i%25)*31,-320+Math.floor(i/25)*32,'gable',0,20,14);h.finish.cladding='wall_'+i;return h;});
 const v=mount(d,{tier:'low'});
 try{await v.ready;const mesh=v.group.getObjectByName('neighbourhood-house-plain-low');assert.ok(mesh);assert.ok(v.metrics.plainMergeSteps>1,'large finishes are measured in slices');
  const {houseParts}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/houses.js'));const {neighbourhoodHeight}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/geometry.js'));
  const rect=yardRect(plan),height=neighbourhoodHeight(d,rect,(x,y)=>groundAt(plan,x,y));const gen=houseParts(d,height,{rect,lotRect:[-30,-10,30,10],centre:[0,0],radiusFt:450,tier:'low'});let n;do{n=gen.next();}while(!n.done);
  const positions=[],indices=[];for(const [key,p]of n.value.parts){if(key==='opening-lit')continue;const offset=positions.length/3;positions.push(...p.positions);for(const index of p.indices)indices.push(index+offset);}
  assert.deepEqual(mesh.geometry.attributes.position.array,new Float32Array(positions));assert.deepEqual(Array.from(mesh.userData.shellIndices),indices);
  for(const [attr,key]of [['normal','normals'],['uv','uvs'],['color','colours']]){const values=[];for(const [finish,p]of n.value.parts)if(finish!=='opening-lit')for(const value of p[key])values.push(value);assert.deepEqual(mesh.geometry.attributes[attr].array,new Float32Array(values),attr+' unchanged');}
  console.log('LOW_500 '+JSON.stringify({...v.counts(),longestStepMs:v.metrics.longestStepMs,plainMergeSteps:v.metrics.plainMergeSteps}));
 }finally{v.dispose();}
});
for(const arrival of ['selection','selected','ended','two-refreshes','woods'])await check('regression kit arrival '+arrival,async()=>{
 let d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const clock=Date.now;let now=clock(),fail=true,release,entered,builds=0,paused=false,editStarted=false;const seen=[];
 const gate=new Promise(r=>release=r),loading=new Promise(r=>entered=r);Date.now=()=>now;
 globalThis.selectionStarted=options=>{builds++;seen.push(options.kits.has('saltbox'));};
 globalThis.observeHouseTypes=()=>{if(editStarted&&builds===2&&arrival==='selected'){release();}};
 const v=mount(d,{tier:'low',kit:input.kit,isPaused:()=>paused,fetchData:async()=>d,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(url.pathname.endsWith('/saltbox.json')){if(fail)throw Error('old kit failure');entered();await gate;}return readKitJson(url);}});
 try{await v.ready;await waitWoods(v);fail=false;now+=31000;const refresh=v.reload();await loading;
  if(arrival==='two-refreshes'){const second=v.reload();release();await Promise.all([refresh,second]);}
  else{
   editStarted=true;
   if(arrival==='selection')globalThis.duringSelection=()=>{if(builds===2){release();}};
   let edit;
   if(arrival==='woods'){d={...d,woods_mix:{oak:1,ash:0,aspen:0,pine:0,brush:.1}};edit=v.reload();await Promise.race([edit,new Promise((_,reject)=>setTimeout(()=>reject(Error('woods edit waited for kit')),2000))]);assert.equal(v.woodsMixHand.oak,1);release();}
   else{edit=v.setStage({...stage,radius:440});await edit;if(arrival==='ended'){const second=v.reload();release();await second;}}
   await refresh;await edit;
  }
  for(let i=0;i<1500&&(builds<(['two-refreshes','woods'].includes(arrival)?2:3)||v.metrics.error||!v.metrics.light_lots);i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(builds,['two-refreshes','woods'].includes(arrival)?2:3,'one rebuild for arrival');assert.equal(seen.at(-1),true,'new kits selected');assert.equal(v.metrics.error,undefined);await v.reload();assert.equal(builds,['two-refreshes','woods'].includes(arrival)?2:3);
 }finally{release();v.dispose();Date.now=clock;delete globalThis.observeHouseTypes;delete globalThis.observeYield;delete globalThis.duringSelection;delete globalThis.selectionStarted;}
});
for(const failWoods of [false,true])for(const during of ['selection','merge'])await check('regression replacement keeps houses and woods '+during+' failWoods='+failWoods,async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const clock=Date.now,before=THREE.BufferGeometry.prototype.setIndex;let fail=true,missing,watch=false,edited=false,edit,oldWood,woodFreed=0,blank=false,allocated=0,freed=0;
 const lawn=new THREE.MeshStandardMaterial({color:'#336633'});
 const inspect=h=>{if(!watch)return;if(!h.group.getObjectByName('neighbourhood-house-low-solid')||!h.group.getObjectByName('neighbourhood-woods'))blank=true;assert.ok(h.counts().draws<=15);assert.ok(h.counts().triangles<=80000);};
 let v;const trigger=()=>{if(!watch||edited)return;edited=true;lawn.color.set('#224422');edit=v.setStage(stage);};
 globalThis.observeHouseTypes=()=>{if(during==='selection')trigger();};
 THREE.BufferGeometry.prototype.setIndex=function(a){if(this.attributes.normal?.array instanceof Int8Array){allocated++;this.addEventListener('dispose',()=>freed++);if(during==='merge')trigger();}return before.call(this,a);};
 v=mount(d,{tier:'low',kit:input.kit,getLawnMaterial:()=>lawn,onChange:inspect,fetchLightBytes:async url=>{missing??=String(url);if(fail&&String(url)===missing)throw Error('missing');return readFileSync(url);}});
 let poll;try{await v.ready;await waitWoods(v);oldWood=v.group.getObjectByName('neighbourhood-woods');oldWood.geometry.addEventListener('dispose',()=>woodFreed++);watch=true;globalThis.failWoodMesh=failWoods;poll=setInterval(()=>inspect(v),1);fail=false;Date.now=()=>clock()+31000;await v.reload();await edit;
  for(let i=0;i<1500&&(v.metrics.light_lots!==17||(!failWoods&&v.group.getObjectByName('neighbourhood-woods')===oldWood));i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(edited,true);assert.equal(blank,false,'no plain street or missing woods');assert.equal(v.metrics.light_lots,17);assert.equal(woodFreed,failWoods?0:1);if(failWoods)assert.equal(v.group.getObjectByName('neighbourhood-woods'),oldWood);
 }finally{clearInterval(poll);v.dispose();lawn.dispose();Date.now=clock;THREE.BufferGeometry.prototype.setIndex=before;delete globalThis.observeHouseTypes;delete globalThis.failWoodMesh;}
 assert.equal(freed,allocated,'merged replacement geometries freed once');
});
for(const mapped of [false,true])await check('regression merged plain brick '+mapped,async()=>{
 const d=fixture();d.houses=Array.from({length:40},(_,i)=>{const h=house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32);h.finish.cladding=i===0?'brick_red':'invented_'+i;return h;});
 const v=mount(d,{tier:'low',materialFor:id=>({material:new THREE.MeshStandardMaterial({color:mapped?'#ffffff':'#999999',map:mapped?new THREE.Texture():null})})});
 try{await v.ready;const mesh=v.group.getObjectByName('neighbourhood-house-plain-low'),c=mesh.geometry.attributes.color;const r=mesh.userData.shellRanges.find(r=>r.house===d.houses[0].id),index=mesh.userData.shellIndices[r.start];const expected=new THREE.Color('#a97160').toArray();for(let k=0;k<3;k++)assert.ok(Math.abs(c.array[index*3+k]/expected[k]-1)<=.061,'brick average');}finally{v.dispose();}
});
await check('a style landing while an edit reuses the houses still reaches the street',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const clock=Date.now;let now=clock(),fail=true,release,paused=false;const seen=[],gate=new Promise(r=>release=r),lawn=new THREE.MeshStandardMaterial({color:'#336633'});Date.now=()=>now;
 globalThis.selectionStarted=o=>seen.push(o.kits.has('saltbox'));
 const v=mount(d,{tier:'low',kit:input.kit,getLawnMaterial:()=>lawn,isPaused:()=>paused,fetchData:async()=>d,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(url.pathname.endsWith('/saltbox.json')){if(fail)throw Error('old kit failure');await gate;}return readKitJson(url);}});
 try{await v.ready;await waitWoods(v);assert.deepEqual(seen,[false]);fail=false;now+=31000;
  lawn.color.set('#224422');paused=true;const edit=v.setStage(stage);await new Promise(r=>setTimeout(r,120));
  const arrived=new Promise(r=>{globalThis.afterKitsLoaded=r;});release();await arrived;await new Promise(r=>setTimeout(r,20));paused=false;await edit;
  for(let i=0;i<1500&&(seen.length<2||v.metrics.error||!v.metrics.light_lots);i++)await new Promise(r=>setTimeout(r,5));
  assert.deepEqual(seen,[false,true],'one rebuild, with the new style');assert.equal(v.metrics.error,undefined);
 }finally{release();v.dispose();lawn.dispose();Date.now=clock;delete globalThis.selectionStarted;delete globalThis.afterKitsLoaded;}
});
await check('unchanged refresh during the first selection does not restart it',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 let v,reload,started=0;globalThis.selectionStarted=()=>started++;globalThis.duringSelection=()=>{reload??=v.reload();};
 v=mount(d,{tier:'low',kit:input.kit,fetchData:async()=>d});
 try{const ready=await v.ready;await reload;assert.equal(started,1);assert.equal(ready,true);assert.ok(v.metrics.light_lots>0);}finally{v.dispose();delete globalThis.selectionStarted;delete globalThis.duringSelection;}
});
for(const tier of ['low','high'])await check('an edit just before a bad style file on first load keeps real houses '+tier,async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=[-60,0,60].map(x=>house(x,-100,'gable',0,40,32));
 let release,entered;const gate=new Promise(r=>release=r),loading=new Promise(r=>entered=r);
 const v=mount(d,{tier,kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(url.pathname.endsWith('/saltbox.json')){entered();await gate;throw Error('bad style file');}return readKitJson(url);}});
 try{await loading;const edit=v.setStage({...stage,radius:440});release();await edit;assert.match(v.metrics.error,/bad style file/);assert.equal(v.metrics.plain_lots,0,'every lot has a real house');}
 finally{release();v.dispose();}
});
for(const tier of ['low','high'])await check('a street paused past the style deadline settles '+tier,async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=[house(0,-100,'gable',0,40,32)];
 const clock=Date.now;let now=clock(),fail=true,paused=false;const seen=[];Date.now=()=>now;globalThis.selectionStarted=o=>seen.push(o.kits.has('saltbox'));
 const v=mount(d,{tier,kit:input.kit,isPaused:()=>paused,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(fail&&url.pathname.endsWith('/saltbox.json'))throw Error('bad style file');return readKitJson(url);}});
 try{await v.ready;await waitWoods(v);assert.deepEqual(seen,[false]);
  paused=true;const edit=v.setStage({...stage,radius:440});await new Promise(r=>setTimeout(r,120));fail=false;now+=31000;paused=false;await edit;
  for(let i=0;i<1500&&(!seen.at(-1)||v.metrics.error||v.metrics.plain_lots);i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(seen.at(-1),true);assert.equal(v.metrics.error,undefined);const settled=seen.length;
  for(let i=0;i<4;i++)assert.equal(await v.reload(),true);assert.equal(seen.length,settled,'unchanged refreshes rebuild nothing');
 }finally{v.dispose();Date.now=clock;delete globalThis.selectionStarted;}
});
await check('planting follows houses that arrive during an edit',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>{const h=house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32);h.shrubs=Array(8).fill([0,0,2]);return h;});
 const clock=Date.now,lawn=new THREE.MeshStandardMaterial({color:'#336633'});let missing,fail=true,edit=null,v,fresh;
 const spots=x=>{const p=x.group.getObjectByName('neighbourhood-woods').userData.woodPlants;return Array.from(p.offsets.slice(0,p.count*3));};
 v=mount(d,{tier:'low',kit:input.kit,getLawnMaterial:()=>lawn,fetchLightBytes:async url=>{missing??=String(url);if(fail&&String(url)===missing)throw Error('missing');return readFileSync(url);}});
 try{await v.ready;await waitWoods(v);assert.ok(v.metrics.plain_lots>0);const old=v.group.getObjectByName('neighbourhood-woods');
  globalThis.observeYard=()=>{if(edit||v.metrics.plain_lots)return;lawn.color.set('#224422');edit=v.setStage(stage);};
  fail=false;Date.now=()=>clock()+31000;await v.reload();
  for(let i=0;i<1500&&(!edit||v.group.getObjectByName('neighbourhood-woods')===old);i++)await new Promise(r=>setTimeout(r,5));
  assert.ok(edit,'edited during the yard planting');await edit;delete globalThis.observeYard;assert.notEqual(v.group.getObjectByName('neighbourhood-woods').id,old.id,'planted again');
  fresh=mount(d,{tier:'low',kit:input.kit,getLawnMaterial:()=>lawn});await fresh.ready;await waitWoods(fresh);
  assert.ok(JSON.stringify(spots(v))===JSON.stringify(spots(fresh)),'same planting as a fresh load');
 }finally{v.dispose();fresh?.dispose();lawn.dispose();Date.now=clock;delete globalThis.observeYard;}
});
await check('a woods mix saved while houses are being chosen is drawn',async()=>{
 let d=fixture(),reload=null;d.mix=libraryMix;d.houses=[house(0,-100,'gable',0,40,32)];const wanted={oak:1,ash:0,aspen:0,pine:0,brush:.1};
 let v;globalThis.duringSelection=()=>{if(reload)return;d={...d,woods_mix:wanted};reload=v.reload();};
 v=mount(d,{tier:'low',kit:input.kit,fetchData:async()=>d});
 try{await v.ready;await reload;await waitWoods(v);assert.equal(v.woodsMixHand.oak,1);assert.ok(v.woodsMix.oak>.9,'the new mix, scaled to one');assert.equal(v.woodsMix.pine,0);}
 finally{v.dispose();delete globalThis.duringSelection;}
});
// One style file fails at first, then hangs until released.
function slowStyle(tier,options={}){
 const d=fixture();d.mix=libraryMix;d.houses=[-60,0,60].map(x=>house(x,-100,'gable',0,40,32));
 const clock=Date.now;let fail=true,late=0,release;const gate=new Promise(r=>release=r),seen=[];Date.now=()=>clock()+late;
 globalThis.selectionStarted=o=>seen.push(o.kits.has('saltbox'));
 const v=mount(d,{tier,kit:input.kit,fetchData:async()=>d,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(url.pathname.endsWith('/saltbox.json')){if(fail)throw Error('bad style file');await gate;}return readKitJson(url);},...options});
 return {v,seen,release,due(){fail=false;late=31000;},end(){release();v.dispose();Date.now=clock;delete globalThis.selectionStarted;delete globalThis.duringSelection;}};
}
const settled=async ok=>{for(let i=0;i<800&&!ok();i++)await new Promise(r=>setTimeout(r,5));return ok();};
for(const action of ['stage','reload'])await check('undo supersedes a running street build '+action,async()=>{
 let paused=false;const v=mount(fixture(),{isPaused:()=>paused,stageFor:()=>stage});
 try{
  await v.ready;const old=[...v.group.children];paused=true;
  const edit=v.setStage({...stage,radius:400});await new Promise(r=>setTimeout(r,100));
  const undo=action==='reload'?v.reload():v.setStage({...stage});
  paused=false;await Promise.race([Promise.all([edit,undo]),new Promise((_,reject)=>setTimeout(()=>reject(Error('superseded promise did not settle')),4000))]);
  assert.ok(await settled(()=>v.settled));
  assert.ok(old.every(o=>v.group.children.includes(o)),'undo retains the original drawn street');
 }finally{paused=false;v.dispose();}
});
await check('an unchanged stage leaves woods that are still baking alone',async()=>{
 let give;const atlas=new Promise(r=>give=r),v=mount(fixture(),{acquireWoods:()=>({ready:atlas,release(){}})});
 try{
  await v.ready;assert.equal(v.settled,false);assert.equal(await v.setStage({...stage}),true);
  give(testAtlas);assert.ok(await settled(()=>v.settled),'woods never arrived');
  assert.ok(v.group.getObjectByName('neighbourhood-woods'));
 }finally{give(testAtlas);v.dispose();}
});
await check('an undone edit and a refresh do not wait for a slow style file',async()=>{
 const t=slowStyle('low'),{v}=t;
 try{await v.ready;t.due();let refresh=null;
  globalThis.duringSelection=()=>{if(refresh)return;void v.setStage({...stage,radius:430});void v.setStage({...stage,radius:440});refresh=v.reload();};
  void v.setStage({...stage,radius:440});assert.ok(await settled(()=>!!refresh));
  assert.ok(await settled(()=>v.metrics.light_lots===3),'real houses while the style file still hangs');
  t.release();await refresh;assert.ok(await settled(()=>t.seen.at(-1)&&!v.metrics.error&&v.metrics.light_lots===3),'the late style still arrives');
 }finally{t.end();}
});
await check('an undone edit with planting pending does not wait for a slow style file',async()=>{
 let give;const atlas=new Promise(r=>give=r),t=slowStyle('low',{acquireWoods:()=>({ready:atlas,release(){}})}),{v}=t;
 try{await v.ready;assert.equal(v.metrics.plain_lots,0);t.due();void v.setStage({...stage,radius:430});void v.setStage({...stage});const refresh=v.reload();give(testAtlas);
  assert.ok(await settled(()=>!!v.group.getObjectByName('neighbourhood-woods')),'planted while the style file hangs');
  t.release();await refresh;assert.ok(await settled(()=>t.seen.at(-1)&&!v.metrics.error&&v.metrics.plain_lots===0));
 }finally{t.end();}
});
for(const tier of ['low','high'])await check('a hanging style retry due during a pause leaves real houses '+tier,async()=>{
 let paused=false;const t=slowStyle(tier,{isPaused:()=>paused}),{v}=t;
 try{await v.ready;paused=true;const edit=v.setStage({...stage,radius:440});await new Promise(r=>setTimeout(r,120));t.due();paused=false;
  assert.ok(await settled(()=>t.seen.length===2&&v.metrics.plain_lots===0),'chosen from the styles it has');await edit;assert.deepEqual(t.seen,[false,false]);
 }finally{t.end();}
});
await check('a style landing just before a pending edit builds once',async()=>{
 let builds=0,started=0;const t=slowStyle('low',{getWoodContext:()=>{builds++;return {};}}),{v}=t;
 try{await v.ready;await waitWoods(v);t.due();await v.setStage({...stage,radius:440});await settled(()=>v.metrics.plain_lots===0);
  const landed=new Promise(r=>{globalThis.afterKitsLoaded=r;}),edit=v.setStage({...stage,radius:430});started=builds;t.release();await landed;await edit;
  assert.ok(await settled(()=>t.seen.at(-1)&&!v.metrics.error&&v.metrics.plain_lots===0));assert.equal(builds,started+1,'one build for the edit and the style');
 }finally{t.end();delete globalThis.afterKitsLoaded;}
});
await check('a failed merge of a replacement keeps houses and planting',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>{const h=house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32);h.shrubs=Array(8).fill([0,0,2]);return h;});
 const clock=Date.now;let missing,fail=true,tried=0;const woods=()=>v.group.getObjectByName('neighbourhood-woods'),spots=()=>{const p=woods().userData.woodPlants;return JSON.stringify(Array.from(p.offsets.slice(0,p.count*3)));};
 const v=mount(d,{tier:'low',kit:input.kit,fetchLightBytes:async url=>{missing??=String(url);if(fail&&String(url)===missing)throw Error('missing');return readFileSync(url);}});
 try{await v.ready;await waitWoods(v);const old=woods(),before=spots(),houses=v.group.getObjectByName('neighbourhood-house-low-solid');
  globalThis.failLowMerge=()=>tried++;fail=false;Date.now=()=>clock()+31000;await v.reload();
  assert.ok(await settled(()=>tried&&woods()!==old),'planted again after the failed merge');
  assert.ok(v.group.getObjectByName('neighbourhood-house-low-solid')===houses,'same houses');assert.ok(spots()===before,'same planting');
 }finally{v.dispose();Date.now=clock;delete globalThis.failLowMerge;}
});
await check('automatic light retry covers files outside an in-flight retry',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const clock=Date.now,timeout=globalThis.setTimeout;let now=clock(),retry,gateRelease,holding=false,signal;const gate=new Promise(r=>gateRelease=r),started=new Promise(r=>signal=r);const seen=new Map(),firstDue=now+30000;let first;
 Date.now=()=>now;globalThis.setTimeout=(fn,ms,...args)=>ms===30000?(retry=fn,987651):timeout(fn,ms,...args);
 const v=mount(d,{tier:'low',kit:input.kit,fetchLightBytes:async url=>{const id=String(url),n=(seen.get(id)||0)+1;seen.set(id,n);first??=id;if(n===1){if(id!==first){await new Promise(r=>timeout(r,20));now+=100;}throw Error('first failure');}if(id===first&&holding){signal();await gate;}return readFileSync(url);}});
 try{await v.ready;assert.ok(seen.size>1);now=firstDue+1;holding=true;const reload=v.reload();await started;assert.ok([...seen.values()].some(n=>n===1),'another file was not yet due');retry();gateRelease();await reload;for(let i=0;i<1000&&[...seen.values()].some(n=>n<2);i++)await new Promise(r=>timeout(r,5));assert.ok([...seen.values()].every(n=>n===2),'every file tried once more, including those outside the first retry');}
 finally{gateRelease();v.dispose();Date.now=clock;globalThis.setTimeout=timeout;}
});
await check('persistent kit retry does not rebuild a settled street',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];
 const clock=Date.now;let now=clock(),builds=0,fail=true;Date.now=()=>now;globalThis.observeHouseTypes=()=>builds++;
 const v=mount(d,{tier:'low',kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(fail&&url.pathname.endsWith('/saltbox.json'))throw Error('persistent');return readKitJson(url);}});
 try{await v.ready;await waitWoods(v);const meshes=[...v.group.children];for(let i=0;i<2;i++){now+=31000;await v.reload();await v.setStage(stage);assert.equal(builds,1);assert.deepEqual(v.group.children,meshes);}fail=false;now+=31000;await v.reload();assert.equal(builds,2);assert.equal(v.metrics.error,undefined);}
 finally{v.dispose();Date.now=clock;delete globalThis.observeHouseTypes;}
});
for(const edit of ['stage','map'])await check('a hanging style file does not hold up an edit: '+edit,async()=>{
 let d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];
 const clock=Date.now;let now=clock(),builds=0,fail=true,release;const gate=new Promise(r=>release=r);Date.now=()=>now;globalThis.observeHouseTypes=()=>builds++;
 const p=structuredClone(plan);let grade=0;
 const v=mount(d,{plan:p,tier:'low',kit:input.kit,edgeHeight:()=>grade,fetchData:async()=>d,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(url.pathname.endsWith('/saltbox.json')){if(fail)throw Error('offline');await gate;}return readKitJson(url);}});
 try{await v.ready;await waitWoods(v);const terrain=v.group.getObjectByName('neighbourhood-terrain');fail=false;now+=31000;
  if(edit==='stage'){grade=8;await v.setStage({...stage,radius:440},{plan:p});}else{d={...structuredClone(d),stamp:d.stamp+'-new'};await v.reload();}
  assert.notEqual(v.group.getObjectByName('neighbourhood-terrain'),terrain,'the edit is on screen while the style file hangs');assert.equal(builds,2);assert.ok(v.metrics.light_lots>0);
  release();for(let i=0;i<1000&&builds<3;i++)await new Promise(r=>setTimeout(r,5));assert.equal(builds,3,'the arrival rebuilds once');
  for(let i=0;i<1000&&!(v.metrics.light_lots>0);i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.metrics.error,undefined);
 }finally{release();v.dispose();Date.now=clock;delete globalThis.observeHouseTypes;}
});
await check('missing light full bake accounts for its warm glass draw',async()=>{
 const {litWindows}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/houses.js'));
 const id=Array.from({length:100},(_,i)=>'warm-'+i).find(id=>litWindows(id,['w']).size);const aliases=[];
 for(const warm of [false,true]){
  const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[{...house(0,-100,'gable',0,40,32),id}];
  globalThis.testBake=async()=>{const source={},slots={};for(let i=0;i<30;i++){source['c'+i]=new THREE.BoxGeometry();slots['c'+i]={slot:'cladding',id:'extra_'+i};}const g=new THREE.PlaneGeometry();g.userData.partRanges=warm?[{openingId:'w',start:0,count:6}]:[];source.glass=g;slots.glass={slot:'glass',id:'pane'};return {source,slots,stats:{},dispose(){Object.values(source).forEach(g=>g.dispose());}};};
  const v=mount(d,{kit:input.kit,fetchLightBytes:async()=>{throw Error('no light');}});try{await v.ready;aliases.push(v.metrics.materialAliases.length);assert.equal(v.group.children.some(o=>o.userData.slot==='glass-lit'),warm);}finally{v.dispose();delete globalThis.testBake;}
 }assert.equal(aliases[1],aliases[0]+1,'the arriving warm pass consumes one finish draw');
});
for(const during of ['loading','merging'])for(const action of ['stage','dispose'])await check('Low superseded during '+during+' '+action,async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 let v,signal,release,paused=false,held=false;const reached=new Promise(r=>signal=r),gate=new Promise(r=>release=r);let created=0,freed=0;
 const before=THREE.BufferGeometry.prototype.setIndex;
 THREE.BufferGeometry.prototype.setIndex=function(index){if(during==='merging'&&this.attributes.normal?.array instanceof Int8Array){created++;this.addEventListener('dispose',()=>freed++);if(!held){held=true;paused=true;signal();}}return before.call(this,index);};
 v=mount(d,{tier:'low',kit:input.kit,isPaused:()=>paused,fetchLightBytes:async url=>{if(during==='loading'&&!held){held=true;signal();await gate;}return readFileSync(url);}});
 try{await reached;assert.ok(v.group.children.some(o=>o.userData.shellRanges));const shells=[...v.group.children];let replacement;
  if(action==='dispose')v.dispose();else replacement=v.setStage({...stage,radius:440});
  if(action==='stage')assert.ok(shells.every(o=>v.group.children.includes(o)),'present street survives superseding');
  release();paused=false;await v.ready;if(replacement)assert.equal(await replacement,true);
  if(action==='dispose')assert.equal(v.group.children.length,0);else assert.equal(v.group.children.filter(o=>o.name==='neighbourhood-house-low-solid').length,1);
 }finally{release();paused=false;v.dispose();THREE.BufferGeometry.prototype.setIndex=before;}
 assert.equal(freed,created,'every allocated merged geometry freed exactly once');
});
await check('Low triangle frontier and many plain finishes stay in budget',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=Array.from({length:100},(_,i)=>{const h=house(-350+(i%10)*75,-350-Math.floor(i/10)*-75,'gable',0,40,32);h.finish.cladding='invented_'+i;h.finish.roof_material='roof_'+i;return h;});
 let peak=0,selected;globalThis.observeHouseTypes=(_,s)=>selected=s;
 const v=mount(d,{tier:'low',kit:input.kit,onChange(h){peak=Math.max(peak,h.counts().draws);}});
 try{await v.ready;await waitWoods(v);assert.equal(v.metrics.error,undefined);assert.ok(v.metrics.budget_lots>0);assert.ok(v.metrics.lowHouseTriangles<=40000);assert.ok(v.counts().triangles<=80000);assert.ok(peak<=15);
  const plain=new Set(v.group.children.flatMap(o=>o.userData.activeShells||[]));const dist=f=>Math.hypot(Math.max(0,Math.abs(f.position[0])-30),Math.max(0,Math.abs(f.position[1])-10));
  const ordered=Object.entries(selected.assign).sort(([a,f],[b,g])=>dist(f)-dist(g)||a.localeCompare(b));let frontier=false;
  for(const [id]of ordered){if(plain.has(id))frontier=true;else assert.equal(frontier,false,'one nearest-first frontier');}
  assert.ok(v.group.getObjectByName('neighbourhood-house-plain-low'),'many shell finishes fold without dropping a house');
 }finally{v.dispose();delete globalThis.observeHouseTypes;}
});
await check('Low yards use displayed traced fits and lawn reuses merged houses',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=[house(0,-100,'gable',0,40,32),house(70,-100,'gable',0,40,32)];
 const observed=[];let selected;globalThis.observeYard=o=>observed.push(o);globalThis.observeHouseTypes=(_,s)=>selected=s;
 const lawn=new THREE.MeshStandardMaterial({color:'#336633'}),v=mount(d,{tier:'low',kit:input.kit,getLawnMaterial:()=>lawn});
 try{await v.ready;await waitWoods(v);assert.ok(observed.length);for(const o of observed){assert.equal(o.fit,selected.assign[o.record.id]);assert.ok(o.type.spec.template);assert.ok(o.plan.buildings[0]);}
  const mesh=v.group.getObjectByName('neighbourhood-house-low-solid');lawn.color.set('#224422');await v.setStage(stage);assert.equal(v.group.getObjectByName(mesh.name),mesh);
  await v.hiddenFor(async()=>assert.equal(v.group.parent,null));assert.equal(v.group.parent,scene);v.setWireframe(true);assert.equal(v.group.visible,false);v.setWireframe(false);assert.equal(v.group.visible,true);
 }finally{v.dispose();lawn.dispose();delete globalThis.observeYard;delete globalThis.observeHouseTypes;}
});
for(const count of [17,40])await check('Low merged street adoption and budgets '+count,async()=>{
 const p=structuredClone(plan),d=fixture();d.mix=libraryMix;d.houses=Array.from({length:count},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 let adopted=0,last=null,bakes=0,grade=0,shellsShown=false,afterShellRequests=0;const materials=[];
 globalThis.observeBake=()=>bakes++;
 const v=mount(d,{plan:p,tier:'low',kit:input.kit,edgeHeight:()=>grade,colourFor:(id)=>({meanColor:input.kit.manifest[id]?.mean_color,colour:input.kit.manifest[id]?.color}),materialFor:(id)=>{if(shellsShown)afterShellRequests++;materials.push(id);return {colour:'#999999'};},onChange(h){shellsShown=true;const solid=h.group.getObjectByName('neighbourhood-house-low-solid');if(solid&&solid!==last){last=solid;adopted++;}}});
 try{
  assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);await waitWoods(v);assert.equal(adopted,1);assert.equal(bakes,0);assert.equal(afterShellRequests,0,'merged houses never request library materials after shells');
  assert.ok(v.metrics.light_lots>0);assert.equal(v.metrics.light_lots+v.metrics.plain_lots,count);assert.equal(v.group.children.some(o=>o.isBatchedMesh),false);
  assert.ok(materials.every(id=>d.houses.some(h=>[h.finish.cladding,h.finish.roof_material].includes(id))),'only plain block finishes may request library materials');
  const low=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-low-'));assert.ok(low.length<=2);
  const warm=low.find(o=>o.name.endsWith('-lit'));assert.ok(warm);v.setNightGlow(.7);assert.equal(warm.material.emissiveIntensity,.7);
  assert.ok(low.every(o=>o.userData.noBake&&o.userData.reflectionExclude&&o.userData.neighbourhood&&!o.castShadow&&o.receiveShadow));
  assert.ok(v.counts().draws<=15);assert.ok(v.counts().triangles<=80000);assert.ok(v.metrics.lowHouseTriangles<=40000);
  console.log('LOW_STREET '+JSON.stringify({count,...v.counts(),bufferBytes:v.metrics.bufferBytes,longestStepMs:v.metrics.longestStepMs,lowLongestStepMs:v.metrics.lowLongestStepMs,light:v.metrics.light_lots,plain:v.metrics.plain_lots}));
  await v.reload();assert.equal(adopted,1);d.woods_mix={oak:1,ash:0,aspen:0,pine:0,brush:.1};await v.reload();await waitWoods(v);assert.equal(adopted,1);assert.ok(low.every(m=>v.group.children.includes(m)));
  grade=8;p.site.grade_marks=[{kind:'line',points:[[-30,-60],[30,-60]],heights:[8,8],blends:[40,40]}];await v.setStage(stage,{plan:p});assert.ok(adopted>1,'house grade edit rebuilds merged houses');
  let freed=0;v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-low-')).forEach(o=>o.geometry.addEventListener('dispose',()=>freed++));v.dispose();assert.ok(freed>0);assert.equal(v.group.children.length,0);
 }finally{v.dispose();delete globalThis.observeBake;}
});
await check('unchanged reload after kits arrive keeps active selection',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 let v,reload,started=0;globalThis.afterKitsLoaded=()=>{reload=v.reload();};globalThis.observeHouseTypes=()=>started++;
 v=mount(d,{tier:'low',kit:input.kit});try{assert.equal(await v.ready,true);await reload;assert.equal(started,1);assert.ok(v.metrics.light_lots>0);}finally{v.dispose();delete globalThis.afterKitsLoaded;delete globalThis.observeHouseTypes;}
});
await check('Low missing light arrives without blanking existing houses',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:17},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const clock=Date.now;let missing,fail=true,old=null,blanked=false;
 const v=mount(d,{tier:'low',kit:input.kit,fetchLightBytes:async url=>{missing??=String(url);if(String(url)===missing&&fail)throw Error('missing probe');return readFileSync(url);},onChange(h){if(old&&!h.group.getObjectByName('neighbourhood-house-low-solid'))blanked=true;}});
 try{await v.ready;assert.ok(v.metrics.lightErrors.length);old=v.group.getObjectByName('neighbourhood-house-low-solid');assert.ok(old);const before=v.metrics.light_lots;fail=false;Date.now=()=>clock()+31000;await v.reload();for(let i=0;i<1000&&v.group.getObjectByName(old.name)===old;i++)await new Promise(r=>setTimeout(r,5));assert.equal(blanked,false);assert.ok(v.metrics.light_lots>before);assert.notEqual(v.group.getObjectByName(old.name),old);}finally{v.dispose();Date.now=clock;}
});
for(const count of [17,40])for(const [mixName,mix]of [['first4',libraryMix.slice(0,4)],['suburban-craftsman',[{kit:'suburban_1990s',weight:1},{kit:'craftsman',weight:1}]],['all25',libraryMix]])await check('finish folding street '+count+' '+mixName,async()=>{
 const d=fixture();d.mix=mix;d.houses=Array.from({length:count},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 let peak=0;
 const v=mount(d,{kit:input.kit,onChange:h=>{peak=Math.max(peak,h.counts().draws);}});
 try{
  assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);await waitWoods(v);
  const aliases=v.metrics.materialAliases;
  assert.ok(v.counts().draws<=30,'whole street design budget');
  if(v.metrics.unfoldedDraws<=30)assert.deepEqual(aliases,[],'a street that fits must keep every finish');
  if(aliases.some(([key])=>['cladding','roof'].includes(JSON.parse(key)[0]))){
   for(const slot of ['porch','foundation']){
    const originals=new Set(v.group.children.filter(o=>o.isBatchedMesh&&o.userData.slot===slot).map(o=>o.userData.materialId));
    assert.equal(originals.size,1,slot+' folded before cladding/roof');
   }
  }
  const houses=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));
  const plain=houses.flatMap(o=>o.userData.activeShells||[]);
  console.log('STREET_FINISH_BUDGET '+JSON.stringify({count,mix:mixName,draws:v.counts().draws,peak,triangles:v.counts().triangles,unfolded:v.metrics.unfoldedDraws,aliases,full:v.metrics.full_lots,light:v.metrics.light_lots,plain:v.metrics.plain_lots,plainStarts:plain.length?Math.min(...d.houses.filter(h=>plain.includes(h.id)).map(h=>Math.hypot(Math.max(Math.abs(h.local.origin[0])-30,0),Math.max(Math.abs(h.local.origin[1])-10,0)))):null}));
 }finally{v.dispose();}
});
for(const partial of [false,true])for(const refresh of ['failed','unchanged'])await check('pending terrace edit survives '+refresh+' reload partial='+partial,async()=>{
 const d=fixture(),p=structuredClone(plan);d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=Array.from({length:16},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 let fail=false,signal,paused=false;
 const first=new Promise(r=>signal=r);
 let stoppedOnce=false;
 const v=mount(d,{plan:p,kit:input.kit,fetchData:async()=>{if(fail&&refresh==='failed')throw Error('offline reload');return fail?{...d,attempted_at:'refresh'}:d;},isPaused:()=>paused,
  onChange(h){if(partial&&!stoppedOnce&&h.metrics.light_lots){stoppedOnce=true;paused=true;signal();}}});
 globalThis.testBake=async()=>{throw Error('light probe');};
 try{
  if(partial)await first;else await v.ready;
  const terrain=v.group.getObjectByName('neighbourhood-terrain');
  p.site.terraces=[{polygon:ring(0,0,5,5),height:1,blend:2}];
  const edit=v.setStage(stage,{plan:p});fail=true;const reloading=v.reload();
  if(refresh==='failed')assert.equal(await reloading,false);
  paused=false;assert.equal(await reloading,refresh==='unchanged');
  // Replacement data takes over the pending edit; its build carries the edit.
  assert.equal(await edit,refresh==='failed');await waitWoods(v);
  assert.notEqual(v.group.getObjectByName('neighbourhood-terrain'),terrain,'pending terrain edit completes');
  assert.equal(v.metrics.full_lots+v.metrics.light_lots,16);assert.equal(v.metrics.plain_lots,0);
 }finally{paused=false;v.dispose();delete globalThis.testBake;}
});
await check('failed first load notifies exactly once',async()=>{
 let calls=0;const v=mount(null,{fetchData:async()=>{throw Error('offline');},onChange:()=>calls++});
 try{assert.equal(await v.ready,false);assert.equal(calls,1);assert.equal(v.data,null);}finally{v.dispose();}
});
for(const mode of ['fails','arrives','dispose'])await check('automatic light retry is arrival driven '+mode,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];
 const clock=Date.now,timeout=globalThis.setTimeout;let now=clock(),retry,fetches=0,builds=0,changes=0;
 Date.now=()=>now;globalThis.setTimeout=(fn,ms,...args)=>ms===30000?(retry=fn,987653):timeout(fn,ms,...args);
 globalThis.observeHouseTypes=()=>builds++;
 globalThis.testBake=async()=>{throw Error('probe full failure');};
 const v=mount(d,{kit:input.kit,onChange(h){changes++;now=clock()+31000;h.setStage(stage);},fetchLightBytes:async url=>{
  fetches++;if(fetches===1||mode==='fails')throw Error('probe missing');return readFileSync(url);
 }});
 try{
  await v.ready;await waitWoods(v);assert.equal(builds,1);assert.equal(fetches,1);assert.equal(typeof retry,'function');
  const before=changes,meshes=[...v.group.children];
  if(mode==='dispose'){v.dispose();await new Promise(r=>timeout(r,40));assert.equal(fetches,1);return;}
  now+=31000;retry();
  for(let i=0;i<1000&&(fetches<2||(mode==='arrives'&&(v.metrics.lightErrors.length||v.metrics.light_lots!==1)));i++)await new Promise(r=>timeout(r,10));
  assert.equal(fetches,2);
  if(mode==='fails'){assert.equal(builds,1);assert.equal(changes,before);assert.ok(meshes.every(m=>v.group.children.includes(m)));}
  else{assert.equal(builds,2);assert.equal(v.metrics.light_lots,1);}
 }finally{v.dispose();Date.now=clock;globalThis.setTimeout=timeout;delete globalThis.observeHouseTypes;delete globalThis.testBake;}
});
await check('a late failure is part of the one automatic retry',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:16},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const timeout=globalThis.setTimeout,seen=new Map();let retry,arms=0;
 globalThis.setTimeout=(fn,ms,...args)=>ms===30000?(arms++,retry=fn,987654):timeout(fn,ms,...args);
 globalThis.testBake=async()=>{throw Error('light only');};
 // The real clock stays put: the timer is early for every file.
 const v=mount(d,{kit:input.kit,fetchLightBytes:async url=>{const id=String(url),n=(seen.get(id)||0)+1;seen.set(id,n);if(n===1){await new Promise(r=>timeout(r,seen.size*5));throw Error('first try');}return readFileSync(url);}});
 try{
  await v.ready;await waitWoods(v);assert.ok(seen.size>1);assert.equal(arms,1);retry();
  for(let i=0;i<1000&&(v.metrics.lightErrors.length||v.metrics.light_lots!==16);i++)await new Promise(r=>timeout(r,10));
  assert.deepEqual(v.metrics.lightErrors,[]);assert.equal(v.metrics.light_lots,16);
  assert.ok([...seen.values()].every(n=>n===2),'each failed file is fetched once more');
 }finally{v.dispose();globalThis.setTimeout=timeout;delete globalThis.testBake;}
});
await check('a house without a light file reserves only draws it can use',async()=>{
 const garages=new Set();
 for(const kit of libraryIds){
  if(garages.size===2)break;
  const d=fixture();d.mix=[{kit,weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];let baked=null;
  globalThis.testBake=async plan=>{baked=plan;throw Error('invented bake failure');};
  const v=mount(d,{kit:input.kit,fetchLightBytes:async()=>{throw Error('missing');}});
  try{
   await v.ready;await waitWoods(v);if(!baked)continue;
   const b=baked.buildings[0],garage=(b.openings||[]).some(o=>o.kind==='garage');garages.add(garage);
   const cladding=new Set([b.materials.siding,...b.levels.map(l=>l.materials?.cladding_split?.material),...b.walls.map(w=>w.cladding_split?.material),...(b.chimneys||[]).map(c=>c.material)].filter(Boolean).map(r=>r.id));
   // Its shell stays (the bake failed), so every scene draw was counted.
   assert.equal(v.metrics.plain_lots,1);
   assert.equal(v.metrics.unfoldedDraws,v.counts().draws+cladding.size+1+4+Number(garage),kit+' garage='+garage);
   assert.deepEqual(v.metrics.materialAliases,[]);assert.ok(v.counts().draws<=30);
  }finally{v.dispose();delete globalThis.testBake;}
 }
 assert.equal(garages.size,2,'with and without a garage');
});
await check('same-stamp refresh adopts envelope during a current type build',async()=>{
 let d=fixture(),paused=false,signal;d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];
 const started=new Promise(r=>signal=r);let builds=0,loads=0;
 globalThis.observeHouseTypes=()=>{builds++;paused=true;signal();};
 const v=mount(null,{kit:input.kit,fetchData:async()=>d,isPaused:()=>paused,fetchLightBytes:async url=>{loads++;return readFileSync(url);}});
 try{
  await started;const meshes=[...v.group.children];d={...d,attempted_at:'refresh'};
  assert.equal(await v.reload(),true);assert.equal(v.data,d);assert.ok(meshes.every(m=>v.group.children.includes(m)));
  paused=false;await v.ready;await waitWoods(v);const before=loads;
  assert.equal(await v.setStage(stage),true);assert.equal(builds,1);assert.equal(loads,before);
 }finally{paused=false;v.dispose();delete globalThis.observeHouseTypes;}
});
for(const extra of ['cladding','new-slot'])await check('late full bake settles overflow '+extra,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32)];
 globalThis.testBake=async()=>{
  const source={},slots={};
  for(let i=0;i<31;i++){const key='injected'+i;source[key]=new THREE.BoxGeometry();slots[key]={slot:i===30&&extra==='new-slot'?'invented-slot':'cladding',id:key};}
  return {source,slots,stats:{build_ms:0,extract_ms:0},dispose(){Object.values(source).forEach(g=>g.dispose());}};
 };
 const v=mount(d,{kit:input.kit});
 try{await v.ready;await waitWoods(v);assert.equal(v.metrics.full_lots,1);assert.ok(v.metrics.materialAliases.length,'late finishes fold');
  assert.ok(v.metrics.materialAliases.some(([key])=>JSON.parse(key)[0]==='cladding'));
  if(extra==='new-slot')assert.ok(v.group.children.some(m=>m.userData.slot==='invented-slot'),'a new slot remains drawable');
  else assert.ok(v.counts().draws<=30);
 }finally{v.dispose();delete globalThis.testBake;}
});
for(const all of [false,true])await check('light files retry missing only after thirty seconds all='+all,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=Array.from({length:16},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const clock=Date.now;let now=clock();Date.now=()=>now;
 const attempts=new Map();let firstId;
 globalThis.testBake=async()=>{throw Error('light retry probe');};
 const v=mount(d,{kit:input.kit,fetchLightBytes:async url=>{const id=url.pathname;firstId??=id;const n=(attempts.get(id)||0)+1;attempts.set(id,n);if(n===1&&(all||id===firstId))throw Error('temporary light outage');return readFileSync(url);}});
 const settledWoods=async()=>{await waitWoods(v);await v.group.getObjectByName('neighbourhood-woods').userData.woodNearTrees?.ready;};
 const sameMeshes=(before,message)=>{assert.equal(v.group.children.length,before.length,message);assert.ok(v.group.children.every((o,i)=>o===before[i]),message);};
 try{
  await v.ready;await settledWoods();assert.ok(v.metrics.lightErrors.length);
  const before=new Map(attempts),meshes=[...v.group.children];
  await v.reload();await v.setStage(stage);now+=29999;await v.reload();assert.deepEqual(attempts,before);sameMeshes(meshes,'back-off keeps the settled street');
  // Even a real stage change cannot fetch a failed file during back-off.
  await v.setStage({...stage,radius:449});assert.deepEqual(attempts,before);
  now++;await v.setStage({...stage,radius:449});assert.deepEqual(attempts,before,'unchanged stage never retries');await v.reload();
  for(let i=0;i<1000&&(v.metrics.lightErrors.length||v.metrics.full_lots+v.metrics.light_lots!==16);i++)await new Promise(r=>setTimeout(r,10));
  assert.deepEqual(v.metrics.lightErrors,[]);assert.equal(v.metrics.full_lots+v.metrics.light_lots,16);assert.equal(v.metrics.plain_lots,0);
  for(const [id,n]of attempts)assert.equal(n,all||id===firstId?2:1,'only missing files are fetched again');
  await settledWoods();const recovered=new Map(attempts),good=[...v.group.children];now+=31000;await v.reload();await v.setStage({...stage,radius:449});assert.deepEqual(attempts,recovered);sameMeshes(good,'a healthy street stays intact');
 }finally{v.dispose();Date.now=clock;delete globalThis.testBake;}
});
await check('forty traced lots: light first, twelve full, yards, reuse, failed files and Low',async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=Array.from({length:40},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 let bakes=0,loads=0,active=0,peak=0,shownFirst=null;const order=[],yards=new Set();
 globalThis.observeBake=()=>{shownFirst??=v.metrics.light_lots;bakes++;order.push('full');};globalThis.observeLight=()=>order.push('light');globalThis.observeYard=o=>{if(o.fit)yards.add(o.record.id);};
 const options={kit:input.kit,nearFt:500,fetchLightBytes:async url=>{loads++;peak=Math.max(peak,++active);await new Promise(r=>setTimeout(r,1));active--;return readFileSync(url);}};
 const v=mount(d,options);
 try{
  assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);assert.deepEqual(v.metrics.lightErrors,[]);
  assert.equal(v.metrics.full_lots,12);assert.equal(v.metrics.light_lots,28);assert.equal(v.metrics.plain_lots,0);assert.equal(v.metrics.budget_lots,0);assert.equal(bakes,12);assert.ok(peak<=6);
  assert.equal(shownFirst,28,'every light house is on screen before the first full bake starts');
  assert.ok(order.indexOf('full')>0);assert.ok(order.slice(order.indexOf('full')).every(x=>x==='full'));
  for(let i=0;i<100&&yards.size<40;i++)await new Promise(r=>setTimeout(r,5));assert.equal(yards.size,40);
  const oldLoads=loads;assert.equal(await v.reload(),true);assert.equal(loads,oldLoads);assert.equal(bakes,12);
 }finally{v.dispose();delete globalThis.observeBake;delete globalThis.observeLight;delete globalThis.observeYard;}
 const failed=mount(d,{...options,fetchLightBytes:async()=>{throw Error('missing light');}});
 try{await failed.ready;assert.equal(failed.metrics.full_lots,12);assert.equal(failed.metrics.light_lots,0);assert.equal(failed.metrics.plain_lots,28);assert.ok(failed.metrics.lightErrors.length);}finally{failed.dispose();}
 const low=mount(d,{...options,tier:'low'});
 try{await low.ready;assert.equal(low.group.children.filter(o=>o.isBatchedMesh).length,0);assert.deepEqual(low.metrics.lightErrors,[]);assert.ok(low.metrics.light_lots>0);}finally{low.dispose();}
});
for(const mode of ['over budget','throws'])await check('full bake falls back to light: '+mode,async()=>{
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,40,32),house(60,-100,'gable',0,40,32)];
 let calls=0,disposed=0;
 globalThis.testBake=async()=>{calls++;if(mode==='throws')throw Error('invented bake failure');
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute([0,0,0,1,0,0,0,1,0],3));g.setIndex(Array(350001*3).fill(0));
  return {source:{wall:g},slots:{wall:{slot:'cladding',id:'brick'}},stats:{},dispose(){disposed++;g.dispose();}};};
 const v=mount(d,{kit:input.kit,nearFt:500});
 try{assert.equal(await v.ready,true);assert.equal(v.metrics.full_lots,0);assert.equal(v.metrics.light_lots,2);assert.equal(v.metrics.plain_lots,0);
  if(mode==='over budget'){assert.equal(calls,1);assert.equal(disposed,1);}else assert.match(v.metrics.error,/invented bake failure/);
  assert.ok(v.metrics.houseTriangles<=350000);
 }finally{v.dispose();delete globalThis.testBake;}
});

for(const fail of [false,true])await check('superseded partial street survives slow replacement fetch, fail='+fail,async()=>{
 let d=fixture(),paused=false,signal,release,slow=false;
 d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=Array.from({length:16},(_,i)=>house(-298+(i%8)*85,-100-Math.floor(i/8)*45,'gable',0,40,32));
 const swapped=new Promise(r=>signal=r),gate=new Promise(r=>release=r);
 let v;v=mount(d,{kit:input.kit,nearFt:500,isPaused:()=>paused,
  fetchData:async()=>{if(slow){await gate;if(fail)throw Error('replacement offline');}return d;},
  onChange(h){if(h.metrics.light_lots&&!paused&&!slow){paused=true;signal();}}});
 // At every yield a shell and a visible real instance are mutually exclusive.
 globalThis.observeYield=()=>{if(!v?.group.parent)return;
  const shells=new Set(v.group.children.flatMap(o=>o.userData.activeShells||[]));
  const shown=new Set();for(const m of v.group.children.filter(o=>o.isBatchedMesh))for(const i of m.userData.instances)if(m.getVisibleAt(i.id))shown.add(i.house);
  for(const id of new Set(v.group.children.flatMap(o=>o.userData.shellRanges?.map(r=>r.house)||[])))assert.notEqual(shells.has(id),shown.has(id),id+' has exactly one representation');
 };
 try{
  await swapped;const old=v.group.children.filter(o=>o.isBatchedMesh);assert.ok(old.length);
  const disposed=new Map(old.map(o=>[o,0]));for(const o of old)o.geometry.addEventListener('dispose',()=>disposed.set(o,disposed.get(o)+1));
  const superseded=v.setStage({...stage,radius:stage.radius-1});
  slow=true;const replacement=v.reload();await new Promise(r=>setTimeout(r,70));
  assert.equal(await v.ready,false);for(const o of old){assert.ok(v.group.children.includes(o));assert.equal(disposed.get(o),0);}
  globalThis.observeYield();paused=false;d={...d,stamp:'replacement'};release();
  assert.equal(await replacement,!fail);await superseded;
  for(const o of old)assert.equal(disposed.get(o),1,'the pending stage build retires the partial street even if reload fails');
  if(fail){await waitWoods(v);assert.equal(v.metrics.full_lots+v.metrics.light_lots,16);assert.equal(v.metrics.plain_lots,0);}
  v.dispose();for(const o of old)assert.equal(disposed.get(o),1);v.dispose();for(const o of old)assert.equal(disposed.get(o),1);
 }finally{delete globalThis.observeYield;paused=false;release();v.dispose();}
});

await check('one failing yard preserves woods and other yards',async()=>{
 const d=fixture();d.houses.forEach(r=>r.shrubs=Array(8).fill([0,0,2]));globalThis.failYard=d.houses[0].id;
 const v=mount(d);try{await v.ready;for(let i=0;i<100&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,5));assert.ok(v.group.getObjectByName('neighbourhood-woods'));assert.ok(v.metrics.yardErrors.some(e=>e.id===globalThis.failYard&&e.message==='invented yard failure'));assert.ok(v.metrics.yardShrubs>0);}finally{delete globalThis.failYard;v.dispose();}
});
await check('template loader reaches real view selection and metrics; errors retain the kit',async()=>{
 const t=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/suburban_1990s_a.json'));
 const d=fixture();d.mix=[{kit:'suburban_1990s',weight:1}];d.houses=[house(0,-100,'gable',0,t.frontage_ft,t.depth_ft)];
 d.houses[0].outline=t.plan.buildings[0].footprint.map(([x,y])=>[x,y-100]);
 let observed;globalThis.observeHouseTypes=(options,result)=>observed={options,result};
 const v=mount(d,{kit:input.kit});
 try{
  assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);
  assert.ok(observed.options.templates instanceof Map);assert.equal(observed.result.types[0].spec.template,t.id);
  assert.equal(v.metrics.template_lots,1);assert.equal(v.metrics.fallback_lots,0);
 }finally{v.dispose();delete globalThis.observeHouseTypes;}
 const bad=mount(d,{kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(url.pathname.endsWith('/templates/suburban_1990s_a.json'))throw Error('missing template');return readKitJson(url);}});
 try{assert.equal(await bad.ready,true);assert.match(bad.metrics.error,/suburban_1990s\/suburban_1990s_a: missing template/);assert.ok(bad.group.children.some(o=>o.isBatchedMesh));}
 finally{bad.dispose();}
});
await check('woods arrival during kit adoption does not restart the active build',async()=>{
 let resolveAtlas,arrivals=0;const ready=new Promise(r=>resolveAtlas=r);
 const data=fixture();data.houses=[house(0,-100)];
 const v=mount(data,{kit:input.kit,acquireWoods:()=>({ready,release(){}}),onChange:handle=>{if(handle.group.getObjectByName('neighbourhood-woods'))arrivals++;handle.setStage(stage);}});
 globalThis.afterKitsLoaded=()=>resolveAtlas(testAtlas);
 try{assert.equal(await v.ready,true,'arrival must not cancel the original build');await waitWoods(v);assert.ok(arrivals);assert.ok(v.group.children.some(o=>o.isBatchedMesh));}
 finally{v.dispose();delete globalThis.afterKitsLoaded;}
});
// Combined revisions must adopt current ground, even when houses cannot be reused.
for(const change of ['terraces','grade_marks','lawn','lot','retry'])await check('woods save with '+change+' adopts current ground',async()=>{
 const p=structuredClone(plan);let data=fixture(),colour=null,now=Date.now();
 const clock=Date.now;Date.now=()=>now;
 const v=mount(data,{plan:p,fetchData:async()=>data,getLawnMaterial:()=>colour,
  ...(change==='retry'?{kit:input.kit,fetchKitJson:async()=>{throw Error('retry kit');}}:{})});
 try{
  await v.ready;const oldTerrain=v.group.getObjectByName('neighbourhood-terrain'),oldRoad=v.group.getObjectByName('neighbourhood-roads');
  const houses=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));
  if(change==='terraces')p.site.terraces=[{polygon:ring(0,0,5,5),height:3,blend:2}];
  if(change==='grade_marks')p.site.grade_marks=[{kind:'line',points:[[0,0],[5,0]],heights:[3,3],blends:[2,2]}];
  if(change==='lawn')colour=new THREE.MeshStandardMaterial({color:'#123456'});
  if(change==='lot')p.site.lot=[[ -30,-10],[30,-10],[30,10],[0,8],[-30,10]];
  if(change==='retry')now+=31000;
  data={...data,woods_mix:{oak:100,ash:0,aspen:0,pine:0,brush:0}};await v.reload();
  const terrain=v.group.getObjectByName('neighbourhood-terrain'),road=v.group.getObjectByName('neighbourhood-roads');
  assert.ok(terrain&&road);if(change==='retry'){assert.equal(terrain,oldTerrain);assert.equal(road,oldRoad);}else{assert.notEqual(terrain,oldTerrain);assert.notEqual(road,oldRoad);}
  if(change!=='retry')for(const o of houses)assert.ok(v.group.children.includes(o),'houses retained');
  await v.setStage(stage,{plan:p});
  assert.equal(v.group.getObjectByName('neighbourhood-terrain'),terrain);assert.equal(v.group.getObjectByName('neighbourhood-roads'),road);
  for(const name of ['neighbourhood-terrain','neighbourhood-roads'])assert.equal(v.group.children.filter(o=>o.name===name).length,1);
 }finally{v.dispose();Date.now=clock;colour?.dispose();}
});
await check('failed atlas retries only after thirty seconds and releases once',async()=>{
 let now=Date.now(),asks=0,releases=0;const clock=Date.now;Date.now=()=>now;
 const p=structuredClone(plan),v=mount(fixture(),{plan:p,acquireWoods:()=>{const failed=++asks===1;return {ready:Promise.resolve(failed?null:testAtlas),error:failed?'failed atlas':null,release(){releases++;}};}});
 try{
  await v.ready;assert.equal(asks,1);assert.equal(releases,1);
  p.site.terraces=[{polygon:ring(0,0,5,5),height:1,blend:2}];await v.setStage(stage,{plan:p});assert.equal(asks,1);
  now+=31000;await v.setStage(stage,{plan:p});assert.equal(asks,2);await waitWoods(v);
 }finally{v.dispose();Date.now=clock;}assert.equal(releases,2);
});
await check('hand woods preserve all non-woods meshes across reload',async()=>{
 let data=fixture();const v=mount(data,{fetchData:async()=>data});await v.ready;
 const keep=v.group.children.filter(o=>o.name!=='neighbourhood-woods'&&!o.userData.woodNear);
 data={...data,woods_mix:{oak:100,ash:0,aspen:0,pine:0,brush:0}};
 await v.reload();
 for(const o of keep)assert.ok(v.group.children.includes(o),o.name+' keeps identity');
 assert.deepEqual(v.woodsMix,{oak:1,ash:0,aspen:0,pine:0,brush:0});
 await v.reload();for(const o of keep)assert.ok(v.group.children.includes(o));
 v.dispose();
});
await check('ready mount, merged indexed houses, lighting flags, tags and disposal',async()=>{
 const v=mount();assert.equal(v.group.parent,null,'mount returns before fetch/build');
 assert.equal(await v.ready,true);await waitWoods(v);assert.equal(v.group.parent,scene);assert.equal(v.group.children.length,6);
 const cards=v.group.getObjectByName('neighbourhood-woods');assert.ok(cards);assert.equal(cards.material.alphaTest,.45);assert.equal(cards.material.transparent,false);
 assert.equal(cards.material.userData.seasonFoliage,'card');assert.ok(cards.geometry.attributes.seasonLeaf);
 for(const value of cards.geometry.attributes.seasonLeaf.array)assert.ok(value>=0&&value<=1,'season leaf drop and hue both use 0..1');
 const matrix=new THREE.Matrix4(),position=new THREE.Vector3(),scale=new THREE.Vector3(),rotation=new THREE.Quaternion();
 for(let i=0;i<cards.count;i++){
  cards.getMatrixAt(i,matrix);matrix.decompose(position,rotation,scale);
  assert.ok(Math.abs(scale.x/scale.y-.75)<1e-6&&Math.abs(scale.z-scale.x)<1e-6,'cards retain baked aspect');
  assert.ok(Math.hypot(position.x,position.z)+scale.x/2<=stage.radius+1e-4,'placements stay within radius');
 }
 for(const o of [v.group,...v.group.children]){assert.equal(o.castShadow,false);assert.equal(o.receiveShadow,o.name.startsWith('neighbourhood-house-')||o.name==='neighbourhood-woods');assert.equal(o.userData.distantGround,true);assert.equal(o.userData.noBake,true);assert.equal(o.userData.reflectionExclude,true);}
 const houseMeshes=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));
 assert.equal(houseMeshes.length,3);assert.equal(new Set(houseMeshes.map(o=>o.name)).size,3);
 for(const mesh of houseMeshes){assert.ok(mesh.geometry.index);assert.ok(mesh.geometry.boundingSphere);assert.equal(mesh.material.vertexColors,true);}
 const road=v.group.getObjectByName('neighbourhood-roads');assert.equal(road.material.polygonOffset,true);assert.equal(road.material.polygonOffsetFactor,0);assert.equal(road.material.polygonOffsetUnits,2);
 const counts=v.counts();assert.ok(counts.draws<=6&&counts.programs<=6&&counts.triangles>0);console.log('VIEW_FIXTURE',JSON.stringify(counts));
 v.setWireframe(true);assert.equal(v.group.visible,false);v.setWireframe(false);assert.equal(v.group.visible,true);
 let materials=0,geometry=0;v.group.traverse(o=>{o.material?.addEventListener('dispose',()=>materials++);o.geometry?.addEventListener('dispose',()=>geometry++);});
 v.dispose();assert.equal(v.group.parent,null);assert.equal(v.group.children.length,0);assert.equal(materials,6);assert.equal(geometry,6);v.dispose();
});
await check('only an in-range real-time house lamp can light the neighbourhood terrain',async()=>{
 const {createRealLights}=await import(pathToFileURL(input.root+'/static/twin/live/real_lights.js').href);
 const v=mount();await v.ready;
 const pool=createRealLights({scene,tier:'high'});
 try{
  const terrain=v.group.getObjectByName('neighbourhood-terrain');scene.updateMatrixWorld(true);
  const ft=.3048,position=new THREE.Vector3(29*ft,4*ft,0),point=new THREE.Vector3();
  const vertices=terrain.geometry.attributes.position;let nearest=Infinity;
  for(let i=0;i<vertices.count;i++)nearest=Math.min(nearest,position.distanceTo(point.fromBufferAttribute(vertices,i).applyMatrix4(terrain.matrixWorld)));
  assert.ok(nearest>50*ft&&nearest<70*ft,'the sampled yard extends beyond the lot before the neighbourhood starts');
  const lamp={device:'lot-edge',at:[29,0,4],position,rgb:[255,255,255],intensity:1,distance:70*ft};
  pool.show(true);assert.ok(pool.update([lamp],lamp.at,[]).has(lamp.device));
  const real=scene.children.find(l=>l.isPointLight&&l.intensity>0);
  assert.ok(real?.visible&&real.distance>nearest&&real.layers.test(terrain.layers));
  assert.ok(terrain.material.isMeshStandardMaterial,'default light layers reach its lit material');
  assert.equal(terrain.receiveShadow,false);
  pool.update([lamp],lamp.at,[lamp.device]);assert.equal(real.intensity,0);
  assert.equal(terrain.userData.noBake,true);assert.equal(terrain.geometry.attributes.uv3,undefined);
 }finally{pool.stop();v.dispose();}
});
await check('winter woods use real bare tiles and shared seasons; evergreens keep summer',async()=>{
 const {installSeasons,seasonState}=await import(pathToFileURL(input.root+'/static/twin/sky/seasons.js').href);
 const v=mount();await v.ready;await waitWoods(v);const cards=v.group.getObjectByName('neighbourhood-woods'),seasons=installSeasons(scene);
 seasons.update(seasonState(new Date('2026-01-15'),40));
 const shader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};cards.material.onBeforeCompile(shader);
 assert.equal(shader.uniforms.seasonFoliage,seasons.uniforms.seasonFoliage);assert.equal(shader.uniforms.seasonFoliage.value.x,0);
 assert.match(shader.fragmentShader,/if \(seasonCardBare\) atlasUv.x/);assert.match(shader.fragmentShader,/diffuseColor.a \* bpEdgeFade < 0.20/);
 assert.match(shader.fragmentShader,/step\(0.0,vSeasonLeaf.x\)/);assert.match(cards.material.customProgramCacheKey(),/plant-card-wood-atlas-1/);
 const key=cards.material.customProgramCacheKey();seasons.update(seasonState(new Date('2026-07-15'),40));assert.equal(cards.material.customProgramCacheKey(),key);
 seasons.dispose();v.dispose();
});
await check('failed woods bake leaves houses and no woods',async()=>{
 const v=mount(fixture(),{acquireWoods:()=>({ready:Promise.resolve(null),release(){}})});assert.equal(await v.ready,true);
 assert.ok(v.group.children.some(o=>o.name.startsWith('neighbourhood-house-')));assert.equal(v.group.getObjectByName('neighbourhood-woods'),undefined);v.dispose();
});
await check('terrain adoption during atlas bake keeps pending woods and pauses their arrival',async()=>{
 let resolve,paused=false;const ready=new Promise(r=>resolve=r),p=structuredClone(plan);
 const v=mount(fixture(),{plan:p,isPaused:()=>paused,acquireWoods:()=>({ready,release(){}})});
 try{
  assert.equal(await v.ready,true);assert.equal(v.group.getObjectByName('neighbourhood-woods'),undefined);
  p.site.terraces=[{polygon:ring(0,0,5,5),height:2,blend:2}];assert.equal(await v.setStage(stage,{plan:p}),true);
  paused=true;resolve(testAtlas);await new Promise(r=>setTimeout(r,80));assert.equal(v.group.getObjectByName('neighbourhood-woods'),undefined);
  paused=false;await new Promise(r=>setTimeout(r,80));assert.equal(v.group.children.filter(o=>o.name==='neighbourhood-woods').length,1);
 }finally{v.dispose();}
});
await check('canvas lawn mean keeps native pixels up to 512 and caches by version and colour space',async()=>{
 const saved=globalThis.document,calls=[];
 globalThis.document={createElement:()=>{const canvas={};canvas.getContext=()=>({drawImage:(...args)=>calls.push(args.slice(3)),getImageData:(_x,_y,w,h)=>({data:new Uint8ClampedArray(Array.from({length:w*h*4},(_,i)=>i%8<4?(i%4===3?255:0):255))})});return canvas;}};
 const lawn=new THREE.MeshStandardMaterial({color:'#ffffff'});lawn.map=new THREE.Texture({width:1024,height:16,complete:true});lawn.map.colorSpace=THREE.SRGBColorSpace;
 let v;
 try{v=mount({...fixture(),cover:[]},{getLawnMaterial:()=>lawn});await v.ready;assert.deepEqual(calls,[[512,16]]);
  lawn.color.set('#eeeeee');await v.setStage(stage);assert.equal(calls.length,1);
  lawn.map.needsUpdate=true;await v.setStage(stage);assert.equal(calls.length,2);
  lawn.map.colorSpace=THREE.LinearSRGBColorSpace;await v.setStage(stage);assert.equal(calls.length,3);
 }finally{v?.dispose();lawn.map.dispose();lawn.dispose();globalThis.document=saved;}
});
await check('birds mounted after street, owned, warmed and excluded in editor',async()=>{
 const v=mount(fixture(),{viewer:true,warmBirds:async mesh=>{assert.equal(mesh.visible,false);}});
 try{
  assert.equal(await v.ready,true);for(let i=0;i<2000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.settled,true);const mesh=v.group.getObjectByName('neighbourhood-birds');assert.ok(mesh,'real mount built birds');
  v.updateBirds(0,{precip:'none',rate:0},90,true,false);assert.equal(mesh.visible,true);assert.equal(mesh.count,14);
  assert.equal(mesh.userData.noBake,true);assert.equal(mesh.userData.reflectionExclude,true);
  const before=v.counts().draws;v.updateBirds(0,{precip:'none',rate:0},90,false,false);assert.equal(mesh.visible,false);assert.equal(v.counts().draws,before-1);
  await v.hiddenFor(async()=>{assert.equal(v.group.parent,null);v.updateBirds(1,{precip:'none',rate:0},90,true,false);assert.equal(mesh.visible,false);});
  let freed=0;mesh.addEventListener('dispose',()=>freed++);v.dispose();assert.equal(freed,1);
 }finally{v.dispose();}
 const editor=mount(fixture());try{await editor.ready;assert.equal(editor.group.getObjectByName('neighbourhood-birds'),undefined);}finally{editor.dispose();}
});
await check('viewer reserves a bird draw inside the dense street budget',async()=>{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:60},(_,i)=>house(-310+(i%10)*68,-280+Math.floor(i/10)*100,'gable',0,40,32));
 const v=mount(d,{viewer:true,tier:'high',kit:input.kit});
 try{await v.ready;for(let i=0;i<4000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.settled,true);v.updateBirds(0,{precip:'none',rate:0},90,true,false);
  const birds=v.group.getObjectByName('neighbourhood-birds');assert.ok(birds.visible);assert.ok(v.counts().draws<=30,'birds fit the final street budget');
 }finally{v.dispose();}
});
await check('birds perches include drawn light and merged Low roofs',async()=>{
 const {birdPerchSteps}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/birds.js').href);
 for(const tier of ['high','low']){
  const data=fixture();data.houses=[house(160,155,'gable',0,40,32)];data.cover=[];
  const v=mount(data,{tier,kit:input.kit});try{
   await v.ready;const steps=birdPerchSteps(v.group);let next,longest=0;do{const start=performance.now();next=steps.next();longest=Math.max(longest,performance.now()-start);}while(!next.done);
   console.log('BIRD_RIDGE',tier,next.value.length,'longest extraction step ms',longest);
   assert.ok(v.group.children.some(m=>m.userData.birdRidges?.length),'drawn type metadata');
   assert.ok(next.value.some(p=>!p.tree),'drawn roof supplied ridges');
  }finally{v.dispose();}
 }
});
await check('saved grass species without preview rebuilds ground once; same look keeps it',async()=>{
 const {installGroundLawnMaterial}=await import(pathToFileURL(input.root+'/static/twin/yard_grass.js').href);
 const {applyYardLook}=await import(pathToFileURL(input.root+'/static/twin/yard_look.js').href);
 const lawn=new THREE.MeshStandardMaterial({color:'#ffffff'});installGroundLawnMaterial(lawn);
 const yard=new THREE.Group();yard.add(new THREE.Mesh(new THREE.BoxGeometry(),lawn));applyYardLook(yard,plan);
 const v=mount({...fixture(),cover:[]},{getLawnMaterial:()=>lawn});await v.ready;
 try{
  const src=readFileSync(input.root+'/static/twin/twin_view.js','utf8'),start=src.indexOf('plan = acceptedPlan = nextPlan; view.plan = nextPlan; syncStage(plan); wakeHeldModels();');
  const body=src.slice(start,src.indexOf('const nextEffectsKey',start));
  const commit=new Function('plan','nextPlan','view','syncStage','wakeHeldModels','restoreMode','applyYardLook','yardGroup','applyWaterLook','render','let acceptedPlan;'+body);
  const next={...plan,site:{...plan.site,look:{lawn:{type:'fine_fescue'}}}},pending=[];
  const save=()=>commit(plan,next,{},()=>pending.push(v.setStage(stage)),()=>{},()=>{},applyYardLook,yard,()=>{},()=>{});
  const old=v.group.getObjectByName('neighbourhood-terrain').geometry;save();await Promise.all(pending);const changed=v.group.getObjectByName('neighbourhood-terrain').geometry;assert.notEqual(changed,old);
  pending.length=0;save();await Promise.all(pending);assert.equal(v.group.getObjectByName('neighbourhood-terrain').geometry,changed);
 }finally{v.dispose();yard.children[0].geometry.dispose();lawn.dispose();}
});
await check('lawn hook look invalidation and baked light survive ground rebuilds',async()=>{
 const lawn=new THREE.MeshStandardMaterial({color:'#ffffff'});
 lawn.map=new THREE.DataTexture(new Uint8Array([0,0,0,255,255,255,255,255]),2,1);lawn.map.colorSpace=THREE.SRGBColorSpace;
 const v=mount({...fixture(),cover:[]},{getLawnMaterial:()=>lawn});v.setBakedLight(true);await v.ready;
 const ground=()=>v.group.getObjectByName('neighbourhood-terrain');
 const compile=()=>{const shader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};ground().material.onBeforeCompile(shader);return shader;};
 assert.equal(compile().uniforms.terrainSpecular.value,0);
 const rect=yardRect(plan),p=ground().geometry.attributes.position,c=ground().geometry.attributes.color;
 for(let i=0;i<p.count;i++)if(Math.abs(p.getX(i)-rect[0])<1e-5)assert.ok(Math.abs(c.getX(i)-.5)<1e-6);
 let old=ground().geometry;
 lawn.userData.lawnGroundUniforms={lawnGround:{value:new THREE.Vector4(.7,.8,.6,1)}};
 assert.equal(await v.setStage(stage),true);assert.notEqual(ground().geometry,old);assert.equal(compile().uniforms.terrainSpecular.value,0);
 for(const component of ['w','x']){old=ground().geometry;lawn.userData.lawnGroundUniforms.lawnGround.value[component]+=.1;await v.setStage(stage);assert.notEqual(ground().geometry,old);}
 old=ground().geometry;lawn.userData.lawnGroundUniforms.lawnGround.value=lawn.userData.lawnGroundUniforms.lawnGround.value.clone();await v.setStage(stage);assert.equal(ground().geometry,old);
 v.dispose();lawn.map.dispose();lawn.dispose();
});
await check('terrain takes linear yard lawn albedo and binds dormancy without a map',async()=>{
 const {installSeasons}=await import(pathToFileURL(input.root+'/static/twin/sky/seasons.js').href);
 const lawn=new THREE.MeshStandardMaterial({color:'#aabbcc'});
 lawn.map=new THREE.DataTexture(new Uint8Array([64,128,32,255,128,192,64,255]),2,1);lawn.map.colorSpace=THREE.SRGBColorSpace;
 const v=mount({...fixture(),cover:[]},{getLawnMaterial:()=>lawn});await v.ready;
 const terrain=v.group.getObjectByName('neighbourhood-terrain'),m=terrain.material;
 assert.equal(m.userData.seasonLawn,true);assert.equal(m.map,null);assert.equal(m.userData.materialRole,'solid');
 const decode=n=>n/255<=.04045?n/255/12.92:((n/255+.055)/1.055)**2.4;
 const expected=[(decode(64)+decode(128))/2*lawn.color.r,(decode(128)+decode(192))/2*lawn.color.g,(decode(32)+decode(64))/2*lawn.color.b];
 const p=terrain.geometry.attributes.position,c=terrain.geometry.attributes.color,rect=yardRect(plan);let seen=0;
 for(let i=0;i<p.count;i++)if(Math.min(Math.abs(p.getX(i)-rect[0]),Math.abs(p.getX(i)-rect[2]),Math.abs(-p.getZ(i)-rect[1]),Math.abs(-p.getZ(i)-rect[3]))<1e-5){seen++;expected.forEach((v,k)=>assert.ok(Math.abs(c.array[3*i+k]-v)<1e-6));}
 assert.ok(seen>20);const seasons=installSeasons(scene);seasons.prepare();
 const shader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};
 assert.match(shader.vertexShader,/#include <project_vertex>/);assert.match(shader.fragmentShader,/#include <alphamap_fragment>/);
 m.onBeforeCompile(shader);assert.equal(shader.uniforms.seasonDormancy,seasons.uniforms.seasonDormancy);
 assert.match(shader.vertexShader,/vSeasonWorld=\(modelMatrix\*seasonWorld\).xz/);assert.match(shader.fragmentShader,/diffuseColor.rgb=seasonLawn\(diffuseColor.rgb\)/);
 const {installWeatherSurface}=await import(pathToFileURL(input.root+'/static/twin/sky/weather_surface.js').href);
 const weather=installWeatherSurface(scene);weather.prepare();
 assert.match(m.customProgramCacheKey(),/weather-surface-lawn-1/);
 assert.equal(m.roughness,1);
 const compiled={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};
 m.onBeforeCompile(compiled);assert.equal(compiled.fragmentShader.split('totalSpecular *= terrainSpecular;').length,2);
 assert.throws(()=>m.onBeforeCompile({vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:'void main() {}',uniforms:{}}),/missing totalSpecular/);
 const program=m.customProgramCacheKey();v.setBakedLight(true);assert.equal(compiled.uniforms.terrainSpecular.value,0);
 v.setBakedLight(false);assert.equal(compiled.uniforms.terrainSpecular.value,1);assert.equal(m.customProgramCacheKey(),program);
 const old=terrain.geometry,woods=v.group.getObjectByName('neighbourhood-woods');let retired=0;old.addEventListener('dispose',()=>retired++);
 lawn.color.set('#667744');assert.equal(await v.setStage(stage),true);
 assert.equal(retired,1);assert.notEqual(v.group.getObjectByName('neighbourhood-terrain').geometry,old);
 assert.equal(v.group.getObjectByName('neighbourhood-woods'),woods,'lawn tint edits retain the woods');
 weather.dispose();seasons.dispose();v.dispose();lawn.map.dispose();lawn.dispose();
});
await check('absent, rejected and invalid payloads leave the scene unchanged',async()=>{
 for(const options of [{fetchData:async()=>({status:'none'})},{fetchData:async()=>{throw Error('offline');}},{fetchData:async()=>({status:'ready'})},{fetchData:async()=>({...fixture(),ground:{...fixture().ground,heights_b64:'%%%broken'}})}]){
  const v=mount(null,options);assert.equal(await v.ready,false);assert.equal(v.group.parent,null);assert.equal(v.group.children.length,0);v.dispose();
 }
});
await check('low tier, debounced stage rebuild, cached terrain ownership and off-centre clipping',async()=>{
 const v=mount(fixture(),{tier:'low'});await v.ready;await waitWoods(v);
 const walls=v.group.getObjectByName('neighbourhood-house-wall:siding');assert.equal(walls.material.vertexColors,true);assert.equal(v.group.getObjectByName('neighbourhood-house-trim'),undefined);
 assert.ok(v.group.children.find(o=>o.isInstancedMesh).count<=1500);
 const old=v.group.children.slice(),terrain=old[0].geometry;let disposed=0,terrainDisposed=0;
 old[1].geometry.addEventListener('dispose',()=>disposed++);terrain.addEventListener('dispose',()=>terrainDisposed++);
 const superseded=v.setStage({centre:[50,-25],radius:200});const ready=v.setStage({centre:[75,-30],radius:180});
 await superseded;assert.equal(await ready,true);assert.equal(disposed,1);assert.equal(terrainDisposed,1,'retired terrain is disposed on adoption');
 assert.notEqual(v.group.children[0].geometry,terrain);
 for(const o of v.group.children){
  if(o.isInstancedMesh){const m=new THREE.Matrix4(),p=new THREE.Vector3(),vertices=o.geometry.attributes.position;for(let i=0;i<o.count;i++){o.getMatrixAt(i,m);for(let j=0;j<vertices.count;j++){p.fromBufferAttribute(vertices,j).applyMatrix4(m);assert.ok(Math.hypot(p.x-75,p.z+30)<=180+1e-4);}}}
  else{const p=o.geometry.attributes.position;for(let i=0;i<p.count;i++)assert.ok(Math.hypot(p.getX(i)-75,p.getZ(i)+30)<=180+1e-4);}
 }
 v.dispose();assert.equal(terrainDisposed,1);
});
await check('three grade edits retire terrain and roads but retain house and card objects',async()=>{
 const p=structuredClone(plan),v=mount(fixture(),{plan:p,edgeHeight:(x,y)=>groundAt(p,x,y)});await v.ready;await waitWoods(v);
 const names=['house-wall:siding','house-roof:roof','house-trim','woods'],kept=names.map(n=>v.group.getObjectByName('neighbourhood-'+n));
 const surfaces=[],retired=new Set();let keptDisposals=0;
 for(const o of kept)o.geometry.addEventListener('dispose',()=>keptDisposals++);
 const remember=()=>{const g=v.group.children[0].geometry;surfaces.push(g);g.addEventListener('dispose',()=>retired.add(g));};remember();
 for(let i=1;i<=3;i++){
  const road=v.group.getObjectByName('neighbourhood-roads').geometry;let roadDisposed=0;road.addEventListener('dispose',()=>roadDisposed++);
  p.site.grade_marks=[{id:'grade',kind:'line',points:[[-30,0],[30,0]],heights:[i,i],blends:[40,40]}];
  assert.equal(await v.setStage(stage,{plan:p}),true);remember();assert.equal(roadDisposed,1);
  names.forEach((n,j)=>assert.equal(v.group.getObjectByName('neighbourhood-'+n),kept[j]));
 }
 assert.equal(keptDisposals,0);assert.equal(surfaces.filter(g=>!retired.has(g)).length,1);
 assert.equal(retired.has(v.group.children[0].geometry),false);
 p.site.terraces=[{polygon:ring(-30,-10,60,20),height:5,blend:8}];await v.setStage(stage,{plan:p});remember();
 names.forEach((n,j)=>assert.equal(v.group.getObjectByName('neighbourhood-'+n),kept[j]));
 assert.equal(keptDisposals,0);assert.equal(surfaces.filter(g=>!retired.has(g)).length,1);
 v.dispose();assert.equal(retired.size,5);
});
await check('gesture pauses builders and reload retains the old group until adoption',async()=>{
 let active=false,builds=0,next=fixture();const v=mount(null,{fetchData:async()=>next,isGestureActive:()=>active,onChange:()=>builds++});await v.ready;
 for(let i=0;i<500&&builds<2;i++)await new Promise(r=>setTimeout(r,5));
 const old=v.group.children.slice();active=true;next=fixture();next.stamp='shifted';
 let finished=false;const pending=v.reload().then(r=>{finished=true;return r;});
 await new Promise(r=>setTimeout(r,120));assert.equal(finished,false);assert.equal(builds,2);
 assert.deepEqual(v.group.children,old);assert.equal(v.group.parent,scene);
 active=false;assert.equal(await pending,true);for(let i=0;i<500&&builds<4;i++)await new Promise(r=>setTimeout(r,5));assert.equal(builds,4);assert.notEqual(v.group.children[0],old[0]);v.dispose();
});

await check('an interior terrace edit keeps detailed house batches',async()=>{
 const p=structuredClone(plan),d=fixture(),rect=yardRect(p);
 const {neighbourhoodHeight}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/geometry.js').href);
 const t=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/raised_ranch_b.json'));
 d.mix=[{kit:'raised_ranch',weight:1}];
 d.houses=Array.from({length:6},(_,i)=>{
  const x=(i-2.5)*65,y=-100,lot=house(x,y,'gable',0,t.frontage_ft,t.depth_ft);
  lot.outline=t.plan.buildings[0].footprint.map(([u,v])=>[u+x,v+y]);return lot;
 });
 const edgeHeight=(x,y)=>groundAt(p,x,y),height=neighbourhoodHeight(d,rect,edgeHeight);
 const outside=[];
 for(let x=rect[0]-60;x<=rect[2]+60;x+=5)for(let y=rect[1]-60;y<=rect[3]+60;y+=5)
  if(x<rect[0]||x>rect[2]||y<rect[1]||y>rect[3])outside.push([x,y,height(x,y)]);
 let builds=0;globalThis.observeHouseTypes=()=>builds++;
 const v=mount(d,{kit:input.kit,plan:p,edgeHeight});
 try{
  assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);assert.equal(builds,1);
  const batches=v.group.children.filter(o=>o.isBatchedMesh);
  const shells=v.group.children.filter(o=>o.userData.shellRanges);
  assert.ok(batches.length&&shells.length);
  const edits=[];
  for(const heightFt of [5,7]){
   const x=(rect[0]+rect[2])/2,y=(rect[1]+rect[3])/2;
   p.site.terraces=[{polygon:ring(x-5,y-5,10,10),height:heightFt,blend:2}];
   assert.equal(edgeHeight(x,y),heightFt);
   for(const [u,v,before] of outside)assert.equal(height(u,v),before);
   const start=performance.now(),before=builds;
   assert.equal(await v.setStage(stage,{plan:p}),true);
   edits.push({ms:Math.round(performance.now()-start),builds:builds-before,
    kept:batches.filter(o=>v.group.children.includes(o)).length,total:batches.length,
    shellsKept:shells.every(o=>v.group.children.includes(o))});
  }
  console.log('INTERIOR_TERRACE',JSON.stringify(edits));
  for(const edit of edits){
   assert.equal(edit.kept,edit.total,'same batch objects');
   assert.equal(edit.builds,0,'no type selection');
   assert.ok(edit.shellsKept);
  }
 }finally{v.dispose();delete globalThis.observeHouseTypes;}
});
await check('a grade edit between perimeter samples refreshes the garage orientation',async()=>{
 const p=structuredClone(plan),d=fixture();
 const t=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/raised_ranch_b.json'));
 d.mix=[{kit:'raised_ranch',weight:1}];d.cover=[];d.roads=[];
 d.ground.heights_b64=Buffer.alloc(201*201*2).toString('base64');
 const lot=house(0,-48,'gable',0,t.frontage_ft,t.depth_ft);
 lot.outline=t.plan.buildings[0].footprint.map(([x,y])=>[x,y-48]);d.houses=[lot];
 const rect=yardRect(p),step=(rect[2]-rect[0])/Math.ceil((rect[2]-rect[0])/6);
 const edgeHeight=(x,y)=>y===rect[1]&&x>0?(p.site.grade_marks[0]?.heights[0]??0)*Math.sin(Math.PI*(x-rect[0])/step)**2:0;
 const fits=[];globalThis.observeHouseTypes=(_,result)=>fits.push(result.assign[lot.id].mirror);
 const heights=Array.from({length:Math.ceil((rect[2]-rect[0])/6)},(_,i)=>rect[0]+step*i);
 const perimeterKey=()=>heights.map(x=>Math.round(edgeHeight(x,rect[1])*20));
 const before=perimeterKey(),v=mount(d,{kit:input.kit,plan:p,edgeHeight});
 try{
  assert.equal(await v.ready,true);
  const batches=v.group.children.filter(o=>o.isBatchedMesh);
  assert.ok(batches.length);
  p.site.grade_marks=[{kind:'line',points:[[-30,-60],[30,-60]],heights:[8,8],blends:[40,40]}];
  assert.deepEqual(perimeterKey(),before,'edit is invisible to the sampled shell key');
  assert.equal(await v.setStage(stage,{plan:p}),true);
  assert.deepEqual(fits,[false,true]);
  assert.ok(batches.every(o=>!v.group.children.includes(o)),'changed garage samples replaced the batches');
 }finally{v.dispose();delete globalThis.observeHouseTypes;}
});
await check('woods save with a garage grade between samples keeps current ground',async()=>{
 const p=structuredClone(plan);let d=fixture();
 const t=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/raised_ranch_b.json'));
 d.mix=[{kit:'raised_ranch',weight:1}];d.cover=[];d.roads=[];
 d.ground.heights_b64=Buffer.alloc(201*201*2).toString('base64');
 const lot=house(0,-48,'gable',0,t.frontage_ft,t.depth_ft);
 lot.outline=t.plan.buildings[0].footprint.map(([x,y])=>[x,y-48]);d.houses=[lot];
 const rect=yardRect(p),step=(rect[2]-rect[0])/Math.ceil((rect[2]-rect[0])/6);
 const edgeHeight=(x,y)=>y===rect[1]&&x>0?(p.site.grade_marks[0]?.heights[0]??0)*Math.sin(Math.PI*(x-rect[0])/step)**2:0;
 const fits=[];globalThis.observeHouseTypes=(_,result)=>fits.push(result.assign[lot.id].mirror);
 const heights=Array.from({length:Math.ceil((rect[2]-rect[0])/6)},(_,i)=>rect[0]+step*i);
 const perimeterKey=()=>heights.map(x=>Math.round(edgeHeight(x,rect[1])*20));
 const before=perimeterKey(),v=mount(d,{kit:input.kit,plan:p,edgeHeight,fetchData:async()=>d});
 try{
  assert.equal(await v.ready,true);
  const batches=v.group.children.filter(o=>o.isBatchedMesh);
  assert.ok(batches.length);
  p.site.grade_marks=[{kind:'line',points:[[-30,-60],[30,-60]],heights:[8,8],blends:[40,40]}];
  assert.deepEqual(perimeterKey(),before,'edit is invisible to the sampled shell key');
  d={...d,woods_mix:{oak:100,ash:0,aspen:0,pine:0,brush:0}};await v.reload();
  assert.ok(v.group.getObjectByName('neighbourhood-terrain'));assert.ok(v.group.getObjectByName('neighbourhood-roads'));
  await v.setStage(stage,{plan:p});assert.equal(v.group.children.filter(o=>o.name==='neighbourhood-terrain').length,1);
  assert.deepEqual(fits,[false,true]);
  assert.ok(batches.every(o=>!v.group.children.includes(o)),'changed garage samples replaced the batches');
 }finally{v.dispose();delete globalThis.observeHouseTypes;}
});
await check('grade crossing the rectangle edge rebuilds shells on the new terrain',async()=>{
 for(const tier of ['high','low']){
  const p=structuredClone(plan),d=fixture();d.cover=[];d.roads=[];
  d.ground.heights_b64=Buffer.alloc(201*201*2).toString('base64');d.houses=[house(0,-65,'flat',0,8,4)];
  const v=mount(d,{plan:p,tier,edgeHeight:(x,y)=>groundAt(p,x,y)});await v.ready;
  const rect=yardRect(p),names=['house-wall:siding','house-roof:roof'],old=names.map(n=>v.group.getObjectByName('neighbourhood-'+n));
  let retired=0;for(const o of old)o.geometry.addEventListener('dispose',()=>retired++);
  p.site.grade_marks=[{id:'curb',kind:'line',points:[[-120,-60],[120,-60]],heights:[-8,-8],blends:[40,40]}];
  assert.deepEqual(yardRect(p),rect,'only perimeter grade changes, not rectangle bounds');
  assert.equal(await v.setStage(stage,{plan:p}),true);
  names.forEach((n,i)=>assert.ok(v.group.getObjectByName('neighbourhood-'+n)!==old[i],n+' rebuilt'));assert.equal(retired,names.length);
  const walls=v.group.getObjectByName('neighbourhood-house-wall:siding').geometry,base=Math.min(...Array.from(walls.attributes.position.array).filter((_,i)=>i%3===1))+1;
  const terrain=new THREE.Mesh(v.group.getObjectByName('neighbourhood-terrain').geometry,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
  const hit=new THREE.Raycaster(new THREE.Vector3(0,100,65),new THREE.Vector3(0,-1,0)).intersectObject(terrain)[0];
  assert.ok(hit,'house five feet outside rectangle has terrain beneath it');assert.ok(hit.point.y<-6,'grade reaches the blend band');
  assert.ok(Math.abs(base-hit.point.y)<1,`${tier}: base ${base} follows terrain ${hit.point.y}`);
  terrain.material.dispose();v.dispose();
 }
});
await check('same stamp reload adopts refresh envelope without builders or disposal',async()=>{
 let next=fixture(),changes=0,idleTasks=0;const idle=globalThis.requestIdleCallback;
 globalThis.requestIdleCallback=fn=>{idleTasks++;setTimeout(fn,0);};
 const v=mount(null,{fetchData:async()=>next,onChange:()=>changes++});
 try{
  await v.ready;
  // Wait for card adoption before awaiting its near-model work.
  for(let i=0;i<100&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,5));
  assert.ok(v.group.getObjectByName('neighbourhood-woods'));
  await v.group.getObjectByName('neighbourhood-woods')?.userData.woodNearTrees?.ready;
  const old=v.group.children.slice(),tasks=idleTasks;let disposed=0;
  for(const o of old){o.geometry.addEventListener('dispose',()=>disposed++);o.material.addEventListener('dispose',()=>disposed++);}
  next={...structuredClone(next),refresh:{running:true,error:null,at:'2026-12-11T01:00:00Z'}};
  assert.equal(await v.reload(),true);assert.equal(v.data,next);assert.equal(changes,3,'shells, idle woods, then refresh envelope notify consumers');
  assert.ok(v.group.children.every((o,i)=>o===old[i]),'same render objects retained');assert.equal(idleTasks,tasks,'no builder tasks scheduled');assert.equal(disposed,0);
  assert.equal(await v.setStage(stage),true);assert.equal(idleTasks,tasks,'built payload also adopts the envelope');
  assert.equal(await v.setStage({...stage,radius:400}),true);assert.notEqual(v.group.children[0],old[0],'same stamp with a changed key still builds');
 }finally{v.dispose();globalThis.requestIdleCallback=idle;}
});
await check('losing the lot clears an attached group and notifies readiness',async()=>{
 const p=structuredClone(plan);let attached=[];
 const v=mount(fixture(),{plan:p,onChange:h=>attached.push(!!h.group.parent)});await v.ready;await waitWoods(v);
 const old=v.group.children.slice();let retired=0;for(const o of old)o.geometry.addEventListener('dispose',()=>retired++);
 p.site.lot=[];assert.equal(await v.setStage(stage,{plan:p}),false);
 assert.ok(v.group.parent===null,'lot removal detaches the group');assert.equal(v.group.children.length,0);assert.equal(retired,old.length);assert.deepEqual(attached,[true,true,false]);v.dispose();
});
await check('stage callback resolves the final radius before the single ready build',async()=>{
 let builds=0;const v=mount(fixture(),{stage:{centre:[0,0],radius:150},stageFor:data=>({...stage,radius:Math.min(450,data.radius_ft)}),onChange:()=>builds++});
 await v.ready;await waitWoods(v);assert.equal(builds,2);const p=v.group.children[0].geometry.attributes.position;
 assert.ok([...p.array].some((_,i)=>i%3===0&&Math.abs(p.array[i])>400),'first terrain has the final radius');v.dispose();
});
await check('roads in rectangle outside lot follow full yard grade and hardscape wins offset',async()=>{
 const p={buildings:[],site:{lot:ring(-25,-25,50,50),terraces:[{polygon:ring(-65,-15,20,30),height:5,blend:8}]}};
 const d=fixture();d.roads=[{id:'yard-crossing',cls:'street',width_ft:12,points:[[-200,0],[200,0]]}];
 const v=mount(d,{plan:p,edgeHeight:(x,y)=>groundAt(p,x,y)});await v.ready;
 const road=v.group.getObjectByName('neighbourhood-roads'),a=road.geometry.attributes.position;let seen=0;
 for(let i=0;i<a.count;i++){const x=a.getX(i),y=-a.getZ(i);if(x>-70&&x<-30&&Math.abs(y)<6){seen++;assert.ok(a.getY(i)>=groundAt(p,x,y)+.149);}}
 assert.ok(seen>20);assert.ok(road.material.polygonOffsetUnits>=1);v.dispose();
 const expanded=structuredClone(p);expanded.site.grade_marks=[{blends:[80,120]}];
 assert.deepEqual(yardRect(expanded),[-145,-145,145,145]);
});
await check('dense 500-house fixture stays inside both tier budgets',async()=>{
 const d=fixture();d.houses=Array.from({length:500},(_,i)=>house(-380+(i%25)*31,-320+Math.floor(i/25)*32,['gable','hip','flat'][i%3],0,20,14));
 d.roads=Array.from({length:24},(_,i)=>({id:`dense-${i}`,cls:'street',width_ft:20,points:i%2?[[-600,-360+i*30],[600,-360+i*30]]:[[-360+i*30,-600],[-360+i*30,600]]}));
 d.cover=[{kind:'wood',rings:[ring(-600,-600,1200,1200)]}];
 for(const tier of ['high','low']){
  const start=performance.now(),v=mount(d,{tier});assert.equal(await v.ready,true);const ms=performance.now()-start,n=v.counts();
  const meshes=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));
  const houses={draws:meshes.length,triangles:meshes.reduce((n,o)=>n+o.geometry.index.count/3,0)};
  globalThis.observeYield?.();
 const t=globalThis.houseTiming;
  console.log('VIEW_DENSE',tier,JSON.stringify({houses,whole:n,build_ms:ms,built_houses:t.houses,house_slices:t.slices.length,house_slice_max_ms:Math.max(...t.slices),house_max_atomic_ms:t.maxHouse,house_cpu_ms:t.slices.reduce((a,b)=>a+b,0),house_total_ms:t.total}));
  assert.ok(houses.draws<=12&&houses.triangles<=60000);
  assert.ok(n.draws<=(tier==='high'?25:15)&&n.triangles<=(tier==='high'?120000:50000));v.dispose();
 }
});
await check('dense 500-house fixture with eight openings each stays inside both tier budgets',async()=>{
 const d=fixture();d.houses=Array.from({length:500},(_,i)=>house(-380+(i%25)*31,-320+Math.floor(i/25)*32,['gable','hip','flat'][i%3],0,20,14));
 d.houses.forEach(h=>{h.openings=Array.from({length:8},(_,j)=>({kind:'window',edge:j%4,at_ft:4+Math.floor(j/4)*8,width_ft:3,height_ft:4,sill_ft:2,storey:0}));});
 d.roads=Array.from({length:24},(_,i)=>({id:`dense-${i}`,cls:'street',width_ft:20,points:i%2?[[-600,-360+i*30],[600,-360+i*30]]:[[-360+i*30,-600],[-360+i*30,600]]}));
 d.cover=[{kind:'wood',rings:[ring(-600,-600,1200,1200)]}];
 for(const tier of ['high','low']){
  const v=mount(d,{tier});assert.equal(await v.ready,true);
  const meshes=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));
  const houses={draws:meshes.length,triangles:meshes.reduce((n,o)=>n+o.geometry.index.count/3,0)};
  const n=v.counts(),t=globalThis.houseTiming;
  console.log('VIEW_DENSE_EIGHT_OPENINGS',tier,JSON.stringify({houses,whole:n,built_houses:t.houses,house_slices:t.slices.length,house_slice_max_ms:Math.max(...t.slices),house_max_atomic_ms:t.maxHouse,house_cpu_ms:t.slices.reduce((a,b)=>a+b,0),house_total_ms:t.total}));
  assert.ok(houses.draws<=12&&houses.triangles<=60000);
  assert.ok(n.draws<=(tier==='high'?25:15)&&n.triangles<=(tier==='high'?120000:50000));v.dispose();
 }
});
await check('hiddenFor detaches through wireframe updates and restores even on failure; disposal cannot resurrect',async()=>{
 const v=mount();await v.ready;
 await v.hiddenFor(async()=>{assert.equal(v.group.parent,null);v.setWireframe(false);assert.equal(v.group.parent,null);await v.hiddenFor(()=>assert.equal(v.group.parent,null));assert.equal(v.group.parent,null);});
 assert.equal(v.group.parent,scene);
 await assert.rejects(v.hiddenFor(()=>{throw Error('capture failed');}),/capture failed/);assert.equal(v.group.parent,scene);
 await v.hiddenFor(async()=>v.dispose());assert.equal(v.group.parent,null);
});
await check('catalogue materials cached by role:id, reused through builds and disposed once',async()=>{
 let next=fixture(),calls=[];const made=[];
 const v=mount(null,{fetchData:async()=>next,materialFor:(id,role)=>{calls.push([id,role]);const material=new THREE.MeshStandardMaterial();made.push(material);return {material,colour:'#aabbcc'};}});await v.ready;
 const wall=v.group.getObjectByName('neighbourhood-house-wall:siding'),m=wall.material;let disposals=0;m.addEventListener('dispose',()=>disposals++);
 assert.deepEqual(Array.from(wall.geometry.attributes.color.array.slice(0,3)),[1,1,1]);
 next={...fixture(),stamp:'new'};await v.reload();assert.equal(v.group.getObjectByName(wall.name).material,m);assert.equal(disposals,0);assert.equal(calls.length,2);
 v.dispose();assert.equal(disposals,1);
});
await check('first build completing inside nested capture mounts afterwards and remains ready',async()=>{
 const readiness=[];
 const v=mount(fixture(),{onChange:h=>readiness.push(!!(h.group.parent||h.capturing))});
 assert.equal(v.group.parent,null);
 await v.hiddenFor(async()=>{
  await v.hiddenFor(async()=>{assert.equal(await v.ready,true);assert.equal(v.group.parent,null);assert.equal(v.capturing,true);
   const until=Date.now()+5000;
   while(readiness.length!==2 && Date.now()<until)await new Promise(r=>setTimeout(r,10));
  });
  assert.equal(v.group.parent,null,'nested capture cannot remount early');
 });
 assert.deepEqual(readiness,[true,true]);assert.equal(v.group.parent,scene);assert.equal(v.capturing,false);
 v.dispose();
});
await check('successful adoption retires only unused neighbourhood material instances',async()=>{
 let next=fixture();const shared=new THREE.MeshStandardMaterial(),made=new Map(),disposed=[];
 const v=mount(null,{fetchData:async()=>next,materialFor:(id,role)=>{
  const m=shared.clone();made.set(id,m);m.addEventListener('dispose',()=>disposed.push(id));return {material:m,colour:'#aabbcc'};
 }});
 let sharedDisposed=0;shared.addEventListener('dispose',()=>sharedDisposed++);
 await v.ready;
 const roof=made.get('roof'),old=made.get('siding');
 next=structuredClone(next);next.stamp='new-finish';next.houses.forEach(h=>h.finish.cladding='brick');
 assert.equal(await v.reload(),true);assert.deepEqual(disposed,['siding']);assert.equal(made.get('roof'),roof);assert.equal(sharedDisposed,0);
 assert.notEqual(made.get('brick'),old);assert.equal(v.group.getObjectByName('neighbourhood-house-wall:brick').material,made.get('brick'));
 v.dispose();assert.deepEqual(disposed.sort(),['brick','roof','siding']);assert.equal(sharedDisposed,0);shared.dispose();
});
await check('colour lookup from a cancelled build is retired on the next successful adoption',async()=>{
 let next=fixture(),replacement,unused,disposed=0;
 const v=mount(null,{fetchData:async()=>next,materialFor:(id)=>{
  const m=new THREE.MeshStandardMaterial();
  if(id==='unused'){
   unused=m;m.addEventListener('dispose',()=>disposed++);
   next={...fixture(),stamp:'replacement'};replacement=v.reload();
  }
  return {material:m};
 }});
 assert.equal(await v.ready,true);
 next=structuredClone(next);next.stamp='cancelled';next.houses.forEach(h=>h.finish.cladding='unused');
 assert.equal(await v.reload(),false);assert.ok(unused,'cancelled builder performed its colour lookup');
 assert.equal(await replacement,true);assert.equal(disposed,1);
 assert.ok(v.group.children.every(o=>o.material!==unused));v.dispose();assert.equal(disposed,1);
});
await check('shrubs and front trees share one woods draw; environment bindings reach library materials',async()=>{
 const d=fixture(),h=d.houses[7];h.shrubs=[[0,280,2],[5,280,1]];
 const a=h.outline[0],b=h.outline[1],length=Math.hypot(b[0]-a[0],b[1]-a[1]);
 h.trees=[[(a[0]+b[0])/2+(b[1]-a[1])/length*15,(a[1]+b[1])/2-(b[0]-a[0])/length*15,16]];
 const v=mount(d);await v.ready;
 for(let i=0;i<500&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,10));
 const cards=v.group.getObjectByName('neighbourhood-woods');assert.ok(cards.isInstancedMesh);
 const plants=cards.userData.woodPlants;assert.ok([...plants.shrubs].some(Boolean));
 assert.equal(v.group.children.filter(o=>o.name==='neighbourhood-woods').length,1);
 assert.ok(v.metrics.yardShrubs>0);assert.ok(v.metrics.yardTrees>0);
 assert.equal(cards.geometry.index.count/3,4);
 const {installStageHaze}=await import(pathToFileURL(input.root+'/static/twin/sky/stage_haze.js').href);
 const {installCloudShadow}=await import(pathToFileURL(input.root+'/static/twin/sky/cloud_shadow.js').href);
 const {installWeatherSurface}=await import(pathToFileURL(input.root+'/static/twin/sky/weather_surface.js').href);
 const {installSeasons}=await import(pathToFileURL(input.root+'/static/twin/sky/seasons.js').href);
 const haze=installStageHaze(scene,null),cloud=installCloudShadow(scene,{uniforms:{}}),weather=installWeatherSurface(scene),seasons=installSeasons(scene);
 haze.prepare(v.group);cloud.prepare(v.group);weather.prepare(v.group);seasons.prepare(v.group);
 for(const key of ['wall:siding','roof:roof']){
  const mesh=v.group.getObjectByName('neighbourhood-house-'+key),shader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};
  mesh.material.onBeforeCompile(shader);assert.equal(shader.uniforms.stageRadius.value,1);
  assert.ok(shader.uniforms.stageRing);assert.equal(shader.uniforms.cloudShadowBounds,cloud.uniforms.cloudShadowBounds);assert.equal(shader.uniforms.weatherSurface,weather.uniforms.weatherSurface);
  assert.match(mesh.material.customProgramCacheKey(),key.startsWith('roof')?/weather-surface-roof-1/:/weather-surface-solid-1/);
 }
 const terrain=v.group.getObjectByName('neighbourhood-terrain').material;
 const groundShader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};
 terrain.onBeforeCompile(groundShader);assert.equal(groundShader.fragmentShader.split('totalSpecular *= terrainSpecular;').length,2);
 assert.ok(groundShader.uniforms.stageRadius);assert.ok(groundShader.uniforms.cloudShadowBounds);assert.ok(groundShader.uniforms.weatherSurface);assert.ok(groundShader.uniforms.seasonDormancy);
 const groundProgram=terrain.customProgramCacheKey();v.setBakedLight(true);assert.equal(groundShader.uniforms.terrainSpecular.value,0);assert.equal(terrain.customProgramCacheKey(),groundProgram);
 assert.equal(v.group.getObjectByName('neighbourhood-woods').material.userData.seasonFoliage,'card');
 cloud.dispose();haze.dispose();weather.dispose();seasons.dispose();v.dispose();
});
await check('three claddings, two roofs and openings merge across houses by material key',async()=>{
 const d=fixture(),calls=[];
 d.houses.forEach((h,i)=>{
  h.finish={...h.finish,cladding:'wall-'+i%3,roof_material:'roof-'+i%2};
  h.openings=[{kind:'window',edge:0,at_ft:8,width_ft:3,height_ft:4,sill_ft:2,storey:0}];
 });
 const v=mount(d,{materialFor:(id,role)=>{calls.push(role+':'+id);return {material:new THREE.MeshStandardMaterial(),colour:'#aabbcc'};}});await v.ready;
 const meshes=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));
 assert.equal(meshes.length,8);assert.equal(new Set(meshes.map(o=>o.name)).size,8);assert.equal(calls.length,5);assert.equal(new Set(calls).size,5);v.dispose();
});
await check('missing catalogue swatch never multiplies a dark library roof by another absolute dark tint',async()=>{
 const d=fixture(),roof=new THREE.MeshStandardMaterial({color:'#3b3c3e'});
 d.houses.forEach(h=>h.finish.roof='#3b3c3e');
 const v=mount(d,{materialFor:(id,role)=>role==='roof'?{material:roof,colour:null}:{material:new THREE.MeshStandardMaterial(),colour:'#aabbcc'}});
 assert.equal(await v.ready,true);
 const mesh=v.group.getObjectByName('neighbourhood-house-roof:roof');assert.equal(mesh.material.side,THREE.FrontSide);
 assert.ok(mesh.geometry.attributes.color.array.every(v=>v>=.6),'relative tint has a .6 floor');
 assert.ok(mesh.geometry.attributes.color.array.every(v=>Math.abs(v-1)<1e-5),'same dark finish is applied once');v.dispose();
});
await check('cool glass, dark doors and one warm window draw follow night updates without rebuilding',async()=>{
 // Exercise lighting inside the Low opening reach on both tiers.
 const d=fixture();d.houses=Array.from({length:20},(_,i)=>{const a=i*Math.PI/10;return house(100*Math.cos(a),100*Math.sin(a));});
 d.houses.forEach(h=>{h.openings=Array.from({length:8},(_,j)=>({kind:'window',edge:j%4,at_ft:5+Math.floor(j/4)*8,width_ft:3,height_ft:4,sill_ft:2,storey:0}));h.openings.push({kind:'door',edge:0,at_ft:22,width_ft:3,height_ft:7,sill_ft:0,storey:0});});
 for(const tier of ['high','low']){
  const v=mount(d,{tier});assert.equal(await v.ready,true);
  const glass=v.group.getObjectByName('neighbourhood-house-opening'),lit=v.group.getObjectByName('neighbourhood-house-opening-lit');assert.ok(glass&&lit);
  assert.equal(glass.material.roughness,.15);assert.equal(glass.material.emissive.getHexString(),'1b2733');assert.equal(glass.material.emissiveIntensity,.15);
  assert.equal(lit.material.vertexColors,true);assert.equal(lit.material.emissive.getHexString(),'ffc98a');assert.equal(lit.material.emissiveIntensity,0);
  const cool=new THREE.Color('#3a4651').toArray(),g=glass.geometry.attributes.color;
  assert.ok(Array.from({length:g.count},(_,i)=>cool.every((v,k)=>Math.abs(g.array[3*i+k]-v)<1e-6)).some(Boolean));
  const door=new THREE.Color(d.houses[0].finish.trim).toArray().map(v=>v*.6);
  assert.ok(Array.from({length:g.count},(_,i)=>door.every((v,k)=>Math.abs(g.array[3*i+k]-v)<1e-6)).some(Boolean));
  const before=v.group.children.slice(),geometry=lit.geometry,material=lit.material,counts=v.counts();
  v.setNightGlow(.7);assert.equal(material.emissiveIntensity,.7);v.setNightGlow(3);assert.equal(material.emissiveIntensity,3);v.setNightGlow(0);assert.equal(material.emissiveIntensity,0);
  assert.equal(lit.geometry,geometry);assert.deepEqual(v.group.children,before);assert.deepEqual(v.counts(),counts);assert.equal(material.map,null);assert.equal(material.emissiveMap,null);
  v.setNightGlow(2);assert.equal(await v.setStage({...stage,radius:440}),true);assert.equal(v.group.getObjectByName(lit.name).material.emissiveIntensity,2);v.dispose();
 }
});
await check('reload retirement and late fetch/build cannot revive disposed handles',async()=>{
 let finish;const v=mount(null,{fetchData:()=>new Promise(r=>finish=r)});v.dispose();finish(fixture());assert.equal(await v.ready,false);assert.equal(v.group.parent,null);
 let next=fixture();const live=mount(null,{fetchData:async()=>next});await live.ready;const g=live.group.children[0].geometry;let retired=0;g.addEventListener('dispose',()=>retired++);
 next={...fixture(),stamp:'replacement'};
 live.setWireframe(true);assert.equal(await live.reload(),true);assert.equal(retired,1);assert.equal(live.group.visible,false);live.dispose();
});

await check('typed near ring shows shells first, then swaps, and gestures stop every type build',async()=>{
 const d=fixture();d.houses=[house(0,-78,'gable',27,20,14),house(250,0,'hip',0,20,14)];
 let active=false,first=true,changes=0,shells,typedAtFirst,shown;const shellReady=new Promise(r=>shown=r);
 globalThis.assertNoGesture=()=>assert.equal(active,false,'no type build or extraction during a gesture');
 const v=mount(d,{kit:input.kit,nearFt:100,isGestureActive:()=>active,onChange:h=>{
  changes++;
  if(first){h.setStage(stage);first=false;shells=h.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));typedAtFirst=h.group.children.some(o=>o.isBatchedMesh);active=true;shown();setTimeout(()=>active=false,120);}
 }});
 await shellReady;await new Promise(r=>setTimeout(r,80));
 assert.ok(shells?.length);assert.equal(typedAtFirst,false);assert.equal(v.group.children.some(o=>o.isBatchedMesh),false,'no type work while gesture active');
 assert.equal(await v.ready,true);const batches=v.group.children.filter(o=>o.isBatchedMesh);assert.ok(batches.length);
 const ids=new Set(batches.flatMap(o=>o.userData.instances.map(i=>i.house)));assert.deepEqual([...ids],[d.houses[0].id]);
 for(const o of shells){assert.ok(o.userData.shellRanges.some(r=>r.house===d.houses[1].id)||o.geometry.drawRange.count===0);assert.ok(!o.userData.activeShells.includes(d.houses[0].id));}
 assert.ok(changes>=2);assert.equal(v.metrics.error,undefined);assert.ok(v.metrics.longestStepMs>0);assert.ok(v.metrics.firstViewMs>=v.metrics.longestStepMs);
 let buffers=0,materials=0;const owned=new Set();
 for(const o of v.group.children){o.geometry.addEventListener('dispose',()=>buffers++);if(!owned.has(o.material)){owned.add(o.material);o.material.addEventListener('dispose',()=>materials++);}}
 const expectedBuffers=v.group.children.length,expectedMaterials=owned.size;
 const old=batches.slice();assert.equal(await v.setStage({...stage,radius:420}),true);assert.ok(old.every(o=>o._matricesTexture===null),'rebuild releases batch textures');
 assert.equal(buffers,expectedBuffers);assert.ok(materials<=expectedMaterials);
 const next={...structuredClone(d),stamp:'new-style'};next.style.stamp='new-style';next.houses.forEach(h=>h.finish.cladding='brick');
 // Separate reload handle exercises the same style retirement path.
 let payload=d;const reload=mount(null,{kit:input.kit,nearFt:100,fetchData:async()=>payload});await reload.ready;
 const previous=reload.group.children.filter(o=>o.isBatchedMesh);payload=next;assert.equal(await reload.reload(),true);assert.ok(previous.every(o=>o._matricesTexture===null));reload.dispose();
 v.setNightGlow(2);for(const o of v.group.children.filter(o=>o.userData.slot==='glass-lit'))assert.equal(o.material.emissiveIntensity,2);
 v.dispose();assert.ok(v.group.children.length===0);v.dispose();delete globalThis.assertNoGesture;
});
await check('100 x 150 ft lot selects batched neighbours 40..90 ft beyond its edges',async()=>{
 const p={buildings:[],site:{lot:ring(-50,-75,100,150),grade_marks:[]}};
 const d=fixture();d.houses=[house(110,0),house(-140,0),house(0,115),house(0,-165),house(250,0,'gable',0,20,14)]; // the far one is too small for any traced plan
 assert.ok(d.houses.every(h=>Math.hypot(...h.local.origin)>100));
 const v=mount(d,{plan:p,kit:input.kit});assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);
 const twins=new Set(v.group.children.filter(o=>o.isBatchedMesh).flatMap(o=>o.userData.instances.map(i=>i.house)));
 assert.deepEqual([...twins].sort(),d.houses.slice(0,4).map(h=>h.id).sort());
 for(const o of v.group.children.filter(o=>o.userData.activeShells)){
  assert.ok(o.userData.activeShells.every(id=>id===d.houses[4].id),'typed neighbours replace their shells');
 }
 v.dispose();
});
await check('off-centre lot rectangle flips y into the neighbourhood frame',async()=>{
 const p={buildings:[],site:{lot:ring(-50,20,100,150),grade_marks:[]}};
 // Plan +y is neighbourhood -y: 55 ft past the top edge, versus 320 ft past the bottom.
 const d=fixture();d.houses=[house(0,-225),house(0,300,'gable',0,20,14)]; // the far one is too small for any traced plan
 const v=mount(d,{plan:p,stage:{centre:[0,0],radius:450},kit:input.kit});assert.equal(await v.ready,true);
 const twins=new Set(v.group.children.filter(o=>o.isBatchedMesh).flatMap(o=>o.userData.instances.map(i=>i.house)));
 assert.deepEqual([...twins],[d.houses[0].id]);v.dispose();
});

await check('wall and roof shell ranges follow maps across neighbourhood switches',async()=>{
 const d=fixture(),flat='#f4f1ea',mean='#8e887b',roofFlat='#b8b0a4',roofMean='#5d351d';
 d.houses=[house(0,-100,'gable',0,40,32),house(0,300,'gable',0,40,32)];
 Object.assign(d.houses[0].finish,{wall:flat,roof:'#ad6a49'});
 Object.assign(d.houses[1].finish,{wall:'#858377',roof:'#3d4143'});
 const {tint}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/houses.js').href);
 const {createNeighbourhoodSwitch}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/switch.js').href);
 const source=new THREE.MeshStandardMaterial({color:flat}),roof=new THREE.MeshStandardMaterial({color:roofFlat}),map=new THREE.Texture();
 let bakes=0,assignment;
 globalThis.observeHouseTypes=(_,result)=>{assignment=result.assign;};
 globalThis.assertNoGesture=phase=>{if(phase==='build')bakes++;};
 const sw=createNeighbourhoodSwitch({search:'?neighbourhood=1',mount:()=>mount(d,{kit:input.kit,nearFt:150,materialFor:(id,role)=>
  ['siding','walls'].includes(role)?{material:source,colour:flat,meanColor:mean}:
   role==='roof'?{material:roof,colour:roofFlat,meanColor:roofMean}:{material:new THREE.MeshStandardMaterial(),colour:null}})});
 const check=(actual,expected)=>actual.forEach((value,i)=>assert.ok(Math.abs(value-expected[i])<1e-5,[i,value,expected[i]].join(' ')));
 function checkShells(v,mapped,initialFlat=false){
  for(const [name,finish,base,average,material] of [
   ['wall:siding','wall',flat,mean,source],['roof:roof','roof',roofFlat,roofMean,roof],
  ]){
   const shell=v.group.getObjectByName('neighbourhood-house-'+name);
   const {shellRanges:ranges,shellIndices:indices}=shell.userData,attribute=shell.geometry.attributes.color;
   assert.equal(ranges.length,2,name);assert.equal(indices[ranges[0].start],0,name);
   if(initialFlat)assert.equal(attribute.version,0,name+' already has flat colours');
   for(const [i,{house,start,count}] of ranges.entries()){
    const first=indices[start],end=i+1<ranges.length?indices[ranges[i+1].start]:attribute.count;
    const vertices=new Set(indices.slice(start,start+count));
    assert.equal(vertices.size,end-first,name+' range covers all its vertices');
    const record=d.houses.find(record=>record.id===house);
    const expected=tint(record.finish[finish],mapped?average:base,mapped);
    for(const vertex of vertices){
     assert.ok(vertex>=first&&vertex<end,name+' range owns its vertices');
     const actual=Array.from(attribute.array.slice(vertex*3,vertex*3+3));
     check(mapped?actual.map((value,j)=>value*material.color.toArray()[j]):actual,expected);
    }
   }
  }
 }
 function setMaps(on){
  for(const [m,colour] of [[source,on?'#ffffff':flat],[roof,roofFlat]]){
   m.map=on?map:null;m.color.set(colour);m.dispatchEvent({type:'texturesattached'});
  }
 }
 function released(...materials){
  for(const m of materials)for(const event of ['texturesattached','materialparamschange'])assert.equal(m._listeners?.[event]?.length||0,0);
 }
 try{
  await sw.ready;const v=sw.handle;
  assert.equal(await v.ready,true);
  checkShells(v,false,true);
  const before=bakes,shell=v.group.getObjectByName('neighbourhood-house-wall:siding');
  const batch=v.group.children.find(o=>o.isBatchedMesh&&o.userData.slot==='cladding');
  assert.ok(before&&shell&&batch);
  const count=batch.instanceCount,draws=v.counts().draws;
  const flatBatch=batch.getColorAt(0,new THREE.Color()).toArray();
  setMaps(true);checkShells(v,true);
  const rgb=batch.getColorAt(0,new THREE.Color()).toArray();
  const instance=batch.userData.instances[0];
  check(rgb,tint(assignment[instance.house].palette.wall,mean,true));
  assert.equal(batch.material.map,map);assert.notDeepEqual(rgb,flatBatch);
  setMaps(false);checkShells(v,false);
  check(batch.getColorAt(0,new THREE.Color()).toArray(),flatBatch);
  assert.equal(batch.material.map,null);assert.equal(batch.instanceCount,count);assert.equal(v.counts().draws,draws);
  assert.ok(v.group.children.includes(batch)&&v.group.children.includes(shell));assert.equal(bakes,before);
  await sw.setEnabled(false);assert.equal(v.group.children.length,0);released(source,roof,batch.material);
  setMaps(true);
  await sw.setEnabled(true);assert.notEqual(sw.handle,v);assert.equal(await sw.handle.ready,true);
  checkShells(sw.handle,true);
  setMaps(false);checkShells(sw.handle,false);
 }finally{await sw.stop();delete globalThis.assertNoGesture;delete globalThis.observeHouseTypes;map.dispose();}
 released(source,roof);
});
await check('authored roof and siding reach the finish in batches and far shells when their maps attach',async()=>{
 const map=new THREE.Texture();
 for(const finish of ['#454544','#655d53','#3d4143','#dedbd4']){
  const d=fixture(),cladding='lap_siding_smooth',roof_material='architectural_shingle';
  d.houses=[house(0,-100,'gable',0,40,32),house(0,300,'gable',0,40,32)];
  for(const h of d.houses)Object.assign(h.finish,{cladding,roof_material,wall:finish,roof:finish});
  const wall=new THREE.MeshStandardMaterial(),roof=new THREE.MeshStandardMaterial();
  const reference=(material,id)=>({material,colour:'#ffffff',meanColor:input.kit.manifest[id].mean_color,authoredMap:true});
  globalThis.observeHouseTypes=(_,result)=>{
   for(const row of Object.values(result.assign))Object.assign(row.palette,{wall:finish,roof:finish});
  };
  const v=mount(d,{kit:input.kit,nearFt:150,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};const data=readKitJson(url);if(data.id&&libraryIds.includes(data.id))delete data.templates;return data;},materialFor:(_,role)=>
   ['siding','walls'].includes(role)?reference(wall,cladding):role==='roof'?reference(roof,roof_material):
    {material:new THREE.MeshStandardMaterial(),colour:null}});
  try{
   assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);
   const target=new THREE.Color(finish).toArray(),draws=v.counts().draws;
   for(const attached of [false,true]){
    for(const material of [wall,roof]){material.map=attached?map:null;material.dispatchEvent({type:'texturesattached'});}
    for(const [name,slot] of [['wall:'+cladding,'cladding'],['roof:'+roof_material,'roof']]){
     const shell=v.group.getObjectByName('neighbourhood-house-'+name);
     const range=shell.userData.shellRanges.find(r=>r.house===d.houses[1].id);
     const vertex=shell.userData.shellIndices[range.start],colour=shell.geometry.attributes.color;
     const far=[colour.getX(vertex),colour.getY(vertex),colour.getZ(vertex)];
     const batch=v.group.children.find(o=>o.isBatchedMesh&&o.userData.slot===slot&&o.userData.instances.some(i=>i.house===d.houses[0].id));
     const instance=batch.userData.instances.find(i=>i.house===d.houses[0].id);
     const near=batch.getColorAt(instance.id,new THREE.Color()).toArray();
     for(const [values,expected] of [[far,attached?target:target.map(c=>Math.max(.6,c))],[near,target]])values.forEach((value,i)=>{
      const effective=value*(attached?.8:1);
      assert.ok(Math.abs(effective-expected[i])<=expected[i]*.02,[name,slot,finish,attached,effective,expected[i]].join(' '));
     });
    }
    assert.equal(v.counts().draws,draws);
   }
  }finally{v.dispose();delete globalThis.observeHouseTypes;}
 }
 map.dispose();
});
await check('batched library clones keep late maps, independent night glow, and exact material disposal',async()=>{
 const d=fixture();d.houses=Array.from({length:20},(_,i)=>{const a=i*Math.PI/10;return house(95*Math.cos(a),95*Math.sin(a),'gable',i*18,20,14);});
 const provider=catalogueFor(),sources=new Set();let payload=d;
 const v=mount(null,{kit:input.kit,nearFt:150,fetchData:async()=>payload,materialFor:(id,role)=>{const result=provider(id,role);sources.add(result.material);return result;}});assert.equal(await v.ready,true);
 const batch=v.group.children.filter(o=>o.isBatchedMesh),warm=batch.find(o=>o.userData.slot==='glass-lit'),cool=batch.find(o=>o.userData.slot==='glass');assert.ok(warm&&cool);
 assert.notEqual(warm.material,cool.material);
 for(const mesh of [warm,cool]){
  const shader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};mesh.material.onBeforeCompile(shader);
  assert.match(shader.vertexShader,/vColor.a=1/);assert.match(shader.fragmentShader,mesh===warm?/neighbourLit<.5/:/neighbourLit>.5/);
  assert.ok(mesh.geometry.attributes.neighbourWindow);for(const instance of mesh.userData.instances){assert.ok(instance.litWindows.length<=3);if(mesh===warm)assert.ok(instance.litWindows.length>=1);
   const encoded=new THREE.Vector4();mesh.getColorAt(instance.id,encoded);const decoded=[1,128,16384].map(scale=>Math.floor(encoded.w/scale)%128-1).filter(i=>i>=0);assert.deepEqual(decoded,instance.litWindows);
   const range=mesh.getGeometryRangeAt(instance.geometryId,{}),windows=mesh.geometry.attributes.neighbourWindow;let panes=new Set();for(let i=range.start;i<range.start+range.count;i++)panes.add(windows.getX(mesh.geometry.index.getX(i)));assert.ok([...panes].every(i=>i>=0));for(const i of decoded)assert.ok(panes.has(i),'chosen windows exist in the shared type geometry');}
 }
 v.setNightGlow(2);assert.equal(warm.material.emissiveIntensity,2);assert.equal(cool.material.emissiveIntensity,.15);
 const tex=new THREE.Texture();for(const source of sources){for(const key of ['map','normalMap','roughnessMap','metalnessMap','aoMap','alphaMap'])source[key]=tex;source.dispatchEvent({type:'texturesattached'});}
 v.counts();for(const mesh of batch){assert.equal(mesh.material.vertexColors,false,'baked types have no vertex colour attribute');assert.equal(mesh.material.map,tex);assert.equal(mesh.userData.textureUnits,9);assert.ok(mesh.userData.textureUnits<16);}
 assert.equal(warm.material.emissiveIntensity,2);assert.equal(cool.material.emissiveIntensity,.15);
 const counts=new Map([...sources,...v.group.children.map(o=>o.material)].map(m=>[m,0]));for(const m of counts.keys())m.addEventListener('dispose',()=>counts.set(m,counts.get(m)+1));
 payload={...fixture(),stamp:'shells-only-style',houses:[]};assert.equal(await v.reload(),true);
 v.dispose();v.dispose();for(const count of counts.values())assert.equal(count,1,'provider, clones and surface materials retired once');tex.dispose();
 console.log('BATCH_TEXTURE_UNITS 9 (six library map samplers + matrices + indirect + colour)');
});
await check('kit failures retain shells; valid mix changes rebuild with one kit load',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,62,72)];
 const failed=mount(d,{kit:input.kit,fetchKitJson:async()=>{throw Error('offline kits');}});assert.equal(await failed.ready,true);
 assert.match(failed.metrics.error,/offline kits/);assert.ok(!failed.group.children.some(o=>o.isBatchedMesh));assert.ok(failed.counts().triangles>0);failed.dispose();
 let calls=0,mapGets=0,payload={...d,mix:[{kit:'ranch',weight:1}]};
 const selections=[];globalThis.observeHouseTypes=(options,result)=>selections.push(result.types.map(t=>t.spec.kit));
 const v=mount(null,{kit:input.kit,fetchData:async()=>{mapGets++;return payload;},fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};calls++;return readKitJson(url);}});assert.equal(await v.ready,true);
 const first=v.group.children.filter(o=>o.isBatchedMesh),before=calls;payload={...d,mix:[{kit:'dutch_colonial',weight:1}]};assert.equal(await v.reload(),true);
 assert.equal(mapGets,2,'one neighbourhood GET per revision, no extra map requests');
 assert.deepEqual(selections,[['ranch'],['dutch_colonial']],'same compiled stamp, changed mix rebuilds type selection');
 assert.equal(calls,before);assert.equal(calls,kitLoads);assert.ok(first.every(o=>o._matricesTexture===null));assert.ok(v.group.children.some(o=>o.isBatchedMesh));v.dispose();delete globalThis.observeHouseTypes;
});
await check('a type-selection error recovers without leaving a kit retry pending',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];let calls=0,attempts=0;
 const now=Date.now;let clock=now();Date.now=()=>clock;
 globalThis.observeHouseTypes=()=>{if(++attempts===1)throw Error('transient type selection');};
 const v=mount(d,{kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};calls++;return readKitJson(url);}});
 try{
  assert.equal(await v.ready,true);assert.match(v.metrics.error,/transient type selection/);assert.equal(calls,kitLoads);
  assert.equal(await v.setStage({...stage,radius:451}),true);assert.equal(v.metrics.error,undefined);
  assert.ok(v.group.children.some(o=>o.isBatchedMesh));assert.equal(attempts,2);
  for(let i=0;i<500&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,10));
  assert.ok(v.group.getObjectByName('neighbourhood-woods'));
  const meshes=[...v.group.children];clock+=30001;
  assert.equal(await v.reload(),true);assert.equal(await v.setStage({...stage,radius:451}),true);
  assert.equal(calls,kitLoads);assert.equal(attempts,2,'successful type selection clears retry state');
  assert.equal(v.group.children.length,meshes.length);
  v.group.children.forEach((o,i)=>assert.equal(o,meshes[i],'same-stamp refresh retains each mesh'));
 }finally{v.dispose();Date.now=now;delete globalThis.observeHouseTypes;}
});
await check('rejected kit index retries on a later refresh with the same stamp',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];let calls=0;
 const now=Date.now;let clock=now();Date.now=()=>clock;
 const v=mount(d,{kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(++calls===1)throw Error('transient kit failure');return readKitJson(url);}});
 try{
  assert.equal(await v.ready,true);assert.match(v.metrics.error,/transient kit failure/);
  assert.ok(!v.group.children.some(o=>o.isBatchedMesh));
  const shells=[...v.group.children];assert.equal(await v.reload(),true);assert.equal(calls,1);
  assert.deepEqual(v.group.children,shells,'back-off keeps existing shells');
  clock+=30000;
  assert.equal(await v.reload(),true);assert.equal(calls,kitLoads+1);assert.equal(v.metrics.error,undefined);
  assert.ok(v.group.children.some(o=>o.isBatchedMesh),'retry replaces shells');
 }finally{v.dispose();Date.now=now;}
});
await check('empty, partial and invalid kit files retry with 30-second back-off',async()=>{
 const failingKit='pueblo';
 const kit=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/kits/'+failingKit+'.json','utf8'));
 assert.deepEqual(kit.templates??[],[],'the failing kit must have no templates to skip');
 const now=Date.now;let clock=now();Date.now=()=>clock;
 try{for(const mode of ['empty','all','partial','invalid']){
  const d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];let calls=0,recovered=false;
  const v=mount(d,{kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};
   calls++;const path=url.pathname;
   if(!recovered){
    if(mode==='empty'&&path.endsWith('index.json'))return {version:1,kits:[]};
    if(!path.endsWith('index.json')&&(mode==='all'||path.endsWith('/'+failingKit+'.json'))){
     if(mode==='invalid')return {};throw Error('kit file offline');
    }
   }
   return readKitJson(url);
  }});
  try{
   assert.equal(await v.ready,true);assert.ok(v.metrics.error,mode+' reports failure');
   await waitWoods(v); // They land by themselves, which is not a rebuild.
   assert.equal(v.group.children.some(o=>o.isBatchedMesh),['partial','invalid'].includes(mode));
   const before=calls,meshes=[...v.group.children];
   assert.equal(await v.reload(),true);assert.equal(await v.setStage(stage),true);
   assert.equal(calls,before);assert.ok(v.group.children.length===meshes.length&&meshes.every((o,i)=>o===v.group.children[i]),'back-off avoids same-stamp rebuilds');
   clock+=29999;assert.equal(await v.reload(),true);assert.equal(calls,before);
   // A changed stage still builds without re-fetching during back-off.
   assert.equal(await v.setStage({...stage,radius:451}),true);assert.equal(calls,before);
   clock+=1;assert.equal(await v.setStage({...stage,radius:451}),true);// With every kit failing there are no template requests.
   assert.equal(calls,before+(mode==='empty'?1:mode==='all'?kitLoads-templateLoads:kitLoads),'persistent failure retries after 30 seconds');
   recovered=true;const failedCalls=calls;clock+=30000;
   assert.equal(await v.reload(),true);assert.equal(calls,failedCalls+kitLoads);
   assert.equal(v.metrics.error,undefined);assert.ok(v.group.children.some(o=>o.isBatchedMesh));
   const goodCalls=calls;clock+=30000;assert.equal(await v.reload(),true);assert.equal(calls,goodCalls,'success stays cached');
  }finally{v.dispose();}
 }}finally{Date.now=now;}
});
await check('plan errors retain usable shells and dropped spec counts reach metrics',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32)];
 globalThis.throwTypePlan=()=>true;globalThis.injectDroppedSpecs=true;
 const v=mount(d,{kit:input.kit});
 try{
  assert.equal(await v.ready,true);assert.equal(v.group.parent,scene);
  assert.match(v.metrics.error,/invented plan failure/);assert.equal(v.metrics.dropped_specs,3);
  assert.ok(v.counts().triangles>0);assert.ok(v.group.children.some(o=>o.userData.shellRanges?.length));
  assert.ok(!v.group.children.some(o=>o.isBatchedMesh));
 }finally{delete globalThis.throwTypePlan;delete globalThis.injectDroppedSpecs;v.dispose();}
});
await check('one failing type retains only its shells while good types still batch',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,40,32),house(60,-100,'gable',0,40,32),house(-60,-100,'gable',0,40,32)];
 let failedType,selected;globalThis.observeHouseTypes=(options,result)=>{selected=result;failedType=result.types[0].id;};
 globalThis.throwTypePlan=type=>type.id===failedType;
 const v=mount(d,{kit:input.kit});
 try{
  assert.equal(await v.ready,true);assert.match(v.metrics.error,/invented plan failure/);assert.ok(selected.types.length>=2);
  const batched=new Set(v.group.children.filter(o=>o.isBatchedMesh).flatMap(o=>o.userData.instances.map(i=>i.house)));
  for(const [id,fit]of Object.entries(selected.assign))assert.equal(batched.has(id),fit.type!==failedType,id+' isolated failure');
  assert.ok(v.group.children.some(o=>o.userData.shellRanges?.length),'failed house shell retained');
 }finally{delete globalThis.throwTypePlan;delete globalThis.observeHouseTypes;v.dispose();}
});
await check('an unstretchable template leaves only its own house as a shell',async()=>{
 const d=fixture(),ids=['raised_ranch','suburban_1990s'];
 const {kitForLot}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/kit.js').href);
 d.mix=ids.map(kit=>({kit,weight:1}));
 d.houses=ids.map((kit,i)=>{
  const t=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+(i?'suburban_1990s_a':'raised_ranch_b')+'.json'));
  const x=i*65,y=-100,lot=house(x,y,'gable',0,t.frontage_ft,t.depth_ft);
  lot.outline=t.plan.buildings[0].footprint.map(([u,v])=>[u+x,v+y]);return lot;
 });
 d.seed=0;
 while(!d.houses.every((lot,i)=>kitForLot(d.mix,`${d.seed}|${lot.id}`)===ids[i]))d.seed++;
 const v=mount(d,{kit:input.kit,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};
  const value=readKitJson(url);
  if(/\/templates\/raised_ranch_[^/]+\.json$/.test(url.pathname))
   value.plan.buildings[0].walls[0].unstretchable=[1,2];
  return value;
 }});
 try{
  assert.equal(await v.ready,true);assert.match(v.metrics.error,/stretchPlan: unknown field.*unstretchable/);
  const batched=new Set(v.group.children.filter(o=>o.isBatchedMesh).flatMap(o=>o.userData.instances.map(i=>i.house)));
  assert.deepEqual([...batched],[d.houses[1].id]);
  const shells=new Set(v.group.children.flatMap(o=>o.userData.activeShells||[]));
  assert.deepEqual([...shells],[d.houses[0].id]);
 }finally{v.dispose();}
});
await check('server mix preserves known weights and defaults only without valid entries',async()=>{
 const d=fixture();d.houses=[house(0,-100,'gable',0,62,52)];
 const known=[{kit:'ranch',weight:3},{kit:'dutch_colonial',weight:7}];
 let selected;globalThis.observeHouseTypes=(options,result)=>{selected={mix:options.mix,types:result.types};};
 try{for(const [supplied,expected]of [[[{kit:'future-kit',weight:100},...known],known],[[{kit:'future-kit',weight:1}],null],[[],null]]){
  selected=null;const v=mount({...d,mix:supplied},{kit:input.kit});
  try{
   assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);assert.ok(selected?.types.length);
   assert.deepEqual(selected.mix,expected||libraryMix);
   assert.ok(selected.types.every(t=>selected.mix.some(e=>e.kit===t.spec.kit)));
  }finally{v.dispose();}
 }}finally{delete globalThis.observeHouseTypes;}
});
await check('dense typed budgets measured at every candidate distance on high and low',async()=>{
 const d=fixture();d.houses=Array.from({length:500},(_,i)=>house(-380+(i%25)*31,-320+Math.floor(i/25)*32,['gable','hip','flat'][i%3],0,20,14));
 d.houses.forEach(h=>{h.openings=Array.from({length:8},(_,j)=>({kind:'window',edge:j%4,at_ft:4+Math.floor(j/4)*8,width_ft:3,height_ft:4,sill_ft:2,storey:0}));});
 d.roads=Array.from({length:24},(_,i)=>({id:`dense-${i}`,cls:'street',width_ft:20,points:i%2?[[-600,-360+i*30],[600,-360+i*30]]:[[-360+i*30,-600],[-360+i*30,600]]}));
 d.cover=[{kind:'wood',rings:[ring(-600,-600,1200,1200)]}];
 const results=[];
 const mixed=structuredClone(d);mixed.stamp='dense-mixed';
 mixed.houses=d.houses.map((old,i)=>{
  const [x,y]=old.local.origin,[w,depth]=[[52,36],[40,32],[32,28],[44,30]][i%4],h=house(x,y,'gable',0,w,depth);
  h.storeys=i%2?1.5:2;h.height_ft=h.storeys*h.plate_ft+8;h.sections[0].plate=Math.floor(h.storeys)*h.plate_ft;
  if(i%4===1)h.outline=[[-w/2,-depth/2],[w/2,-depth/2],[w/2,0],[0,0],[0,depth/2],[-w/2,depth/2]].map(([u,v])=>[x+u,y+v]);
  h.openings=structuredClone(old.openings);
  if(i%4===0)h.openings.push({kind:'garage',edge:0,at_ft:12,width_ft:16,height_ft:7,sill_ft:0,storey:0});
  return h;
 });
 const {houseTypes}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/types.js').href);
 const {NEAR_FT,NEAR_MAX,FULL_MIN}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/view.js').href);
 const lotPlan={buildings:[],site:{lot:ring(-50,-75,100,150),grade_marks:[]}};
 const lotDistance=([x,y])=>Math.hypot(Math.max(-50-x,0,x-50),Math.max(-75-y,0,y-75));
 const templates='abcde'.split('').map(c=>JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/suburban_1990s_'+c+'.json')));
 const suburban={...mixed,stamp:'dense-suburban',mix:[{kit:'suburban_1990s',weight:.85},{kit:'ranch',weight:.15}],houses:mixed.houses.map((h,i)=>{
  if(i%4===0)return h;
  const t=templates[i%5],[x,y]=h.local.origin;
  return {...h,outline:(t.plan.buildings[0].footprint||t.plan.buildings[0].levels[0].outline).map(([u,v])=>[x+u,y+v]),front:0};
 })};
 for(const variant of ['default','all25','suburban'])for(const tier of ['high','low']){
  const candidate=variant==='suburban'?suburban:variant==='all25'?{...mixed,mix:libraryMix}:{...mixed,mix:libraryMix.slice(0,4)};
  const data=tier==='low'?{...candidate,houses:[...candidate.houses].sort((a,b)=>Math.hypot(...a.local.origin)-Math.hypot(...b.local.origin)).slice(0,180)}:candidate;
  if(variant==='all25'){assert.equal(data.mix.length,26);assert.ok(data.mix.every(e=>e.weight===1));}
  let selected;globalThis.observeHouseTypes=(options,result)=>selected=result;
  const actualFull=new Set(),seenTwins=new Set();let previousFull=0,peak=0;
  const v=mount(data,{plan:lotPlan,tier,kit:input.kit,onChange(h){
   peak=Math.max(peak,h.counts().draws);
   const ids=new Set(h.group.children.filter(o=>o.isBatchedMesh).flatMap(o=>o.userData.instances.map(i=>i.house)));
   if(h.metrics.full_lots>previousFull)for(const id of ids)if(!seenTwins.has(id))actualFull.add(id);
   previousFull=h.metrics.full_lots||0;for(const id of ids)seenTwins.add(id);
  }});assert.equal(await v.ready,true);assert.equal(v.metrics.error,undefined);
  delete globalThis.observeHouseTypes;
  await waitWoods(v);
  const typed=v.group.children.filter(o=>o.isBatchedMesh),twins=new Set(typed.flatMap(o=>o.userData.instances.map(i=>i.house)));
  const houses=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));
  const row={variant,tier,peak,aliases:v.metrics.materialAliases,unfolded:v.metrics.unfoldedDraws,longestStepMs:v.metrics.longestStepMs,budgetLongestStepMs:v.metrics.budgetLongestStepMs,nearCount:twins.size,template_lots:v.metrics.template_lots,fallback_lots:v.metrics.fallback_lots,houseTriangles:houses.reduce((n,o)=>n+(o.isBatchedMesh?o.userData.triangles:Math.min(o.geometry.drawRange.count,o.geometry.index.count)/3),0),houseDraws:houses.filter(o=>o.isBatchedMesh||o.geometry.drawRange.count>0).length,...v.counts()};
  row.nearTemplateCount=[...twins].filter(id=>selected.types.find(t=>t.id===selected.assign[id].type).spec.template).length;
  row.nearFallbackCount=twins.size-row.nearTemplateCount;
  const plain=[...new Set(houses.flatMap(o=>o.userData.activeShells||[]))];
  Object.assign(row,{full:v.metrics.full_lots,light:v.metrics.light_lots,plain:v.metrics.plain_lots,budget_lots:v.metrics.budget_lots,
   plainStarts:tier==='high'&&plain.length?Math.min(...plain.map(id=>lotDistance(selected.assign[id].position))):null});
  console.log('LOT_DENSE_BUDGET '+JSON.stringify(row));
  if(variant==='suburban'&&tier==='high'){
   // Lots can now borrow a fitting trace instead of taking a volume.
   assert.equal(row.template_lots,Object.keys(selected.assign).length);assert.equal(row.fallback_lots,0);
   assert.ok(row.template_lots>271,'clamped suburban lots increase template coverage');
   assert.equal(row.template_lots+row.fallback_lots,Object.keys(selected.assign).length);
  }
  // Revision 9 budgets the entire High neighbourhood at 30 draws, including
  // streets whose formerly plain lots now have light houses.
  // Volume streets keep their measured caps. Template foundation/porch materials
  // add High draws; template outlines in shells add Low triangles. The template
  // street uses the design budget: High 450k/30, Low 80k/15.
  if(variant!=='suburban')assert.ok(row.draws<=(tier==='high'?30:15),'dense all-kit street retains its draw budget');
  if(tier==='high'){
   const candidates=[...new Set(houses.flatMap(o=>o.userData.shellRanges?.map(r=>r.house)||[]))]
    .map(id=>mixed.houses.find(h=>h.id===id)).filter(h=>lotDistance(h.local.origin)<=NEAR_FT)
    .sort((a,b)=>lotDistance(a.local.origin)-lotDistance(b.local.origin)||a.id.localeCompare(b.id));
   const fullTwins=new Set(typed.flatMap(o=>o.userData.instances.filter(i=>i.type.startsWith('own:')).map(i=>i.house)));
   assert.ok(candidates.length>NEAR_MAX,'fixture exercises the full-bake cap');assert.equal(fullTwins.size,NEAR_MAX);
   assert.equal(twins.size,v.metrics.full_lots+v.metrics.light_lots);
   assert.ok(v.metrics.budget_lots>0);assert.equal(v.metrics.full_lots,FULL_MIN,'full bakes give way before traced houses');
   assert.ok(row.plainStarts>150,'plain shells start far out');assert.equal(plain.length,v.metrics.plain_lots);
   assert.equal(v.metrics.houseTriangles,row.houseTriangles);
   const light=[...twins].filter(id=>!fullTwins.has(id));
   assert.ok(Math.min(...plain.map(id=>lotDistance(selected.assign[id].position)))>=Math.max(...light.map(id=>lotDistance(selected.assign[id].position))));
   assert.deepEqual([...fullTwins].sort(),candidates.slice(0,NEAR_MAX).map(h=>h.id).sort(),'closest lot-edge candidates win');
   assert.equal(actualFull.size,v.metrics.full_lots);
   assert.deepEqual([...actualFull].sort(),candidates.slice(0,actualFull.size).map(h=>h.id).sort(),'actual full houses remain nearest');
   if(variant==='default'){
    // The full reserve and light frontier must not depend on input order or
    // actual full bake sizes; the frontier is selected before those bakes.
    globalThis.testBake=async()=>{throw Error('determinism probe');};
    const reversed=mount({...data,houses:[...data.houses].reverse()},{plan:lotPlan,tier,kit:input.kit});
    try{await reversed.ready;
     const reversedPlain=[...new Set(reversed.group.children.flatMap(o=>o.userData.activeShells||[]))];
     assert.deepEqual(reversedPlain.sort(),[...plain].sort());assert.equal(reversed.metrics.budget_lots,v.metrics.budget_lots);
    }finally{reversed.dispose();delete globalThis.testBake;}
   }
   assert.ok(row.houseTriangles<=350000&&row.houseDraws<=30&&row.triangles<=450000&&row.draws<=30);
  }else{
   assert.equal(twins.size,0);assert.ok(row.triangles<=80000&&row.draws<=15);assert.ok(v.metrics.light_lots>0);assert.ok(v.metrics.lowHouseTriangles<=40000);
   const shells=mount(data,{plan:lotPlan,tier});assert.equal(await shells.ready,true);
   for(let i=0;i<1000&&!shells.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,5));
   assert.ok(shells.counts().triangles<=80000);assert.ok(v.metrics.light_lots>0);shells.dispose();
  }
  v.dispose();
 }
 for(const [fixture,data]of [['small',d],['mixed',mixed]]){
 for(const tier of (fixture==='mixed'?['high']:['high','low']))for(const nearFt of [80,100,120]){
  if(fixture==='mixed'){
   const near=data.houses.filter(h=>Math.hypot(...h.local.origin)<=nearFt);
   assert.ok(near.some(h=>h.openings.some(o=>o.kind==='garage')&&h.outline[1][0]-h.outline[0][0]>=44));
   assert.ok(near.some(h=>h.outline.length===6));assert.ok(near.some(h=>h.outline.length===4&&h.outline[1][0]-h.outline[0][0]>=30&&h.outline[2][1]-h.outline[1][1]>=26));
   assert.ok(near.some(h=>h.storeys===1.5)&&near.some(h=>h.storeys===2));
  }
  const v=mount(data,{tier,kit:input.kit,nearFt});assert.equal(await v.ready,true);await waitWoods(v);const n=v.counts();
  const typed=v.group.children.filter(o=>o.isBatchedMesh),twins=new Set(typed.flatMap(o=>o.userData.instances.map(i=>i.house)));
  const houses=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));
  const triangles=houses.reduce((n,o)=>n+(o.isBatchedMesh?o.userData.triangles:Math.min(o.geometry.drawRange.count,o.geometry.index.count)/3),0);
  const row={fixture,tier,nearFt,twinHouses:twins.size,houseTriangles:triangles,totalTriangles:n.triangles,draws:n.draws,textureUnits:Math.max(0,...typed.map(o=>o.userData.textureUnits)),...v.metrics};
  assert.equal(v.metrics.error,undefined);results.push(row);console.log('BATCH_BUDGET '+JSON.stringify(row));
  assert.ok(row.textureUnits<16);
  if(tier==='low'){assert.equal(twins.size,0);assert.ok(n.draws<=15&&n.triangles<=80000);assert.ok(v.metrics.lowHouseTriangles<=40000);}
  if(tier==='high'&&nearFt>=100){const own=new Set(typed.flatMap(o=>o.userData.instances.filter(i=>i.type.startsWith('own:')).map(i=>i.house)));assert.equal(own.size,NEAR_MAX);}
  v.dispose();
 }
 }
 assert.equal(NEAR_FT,100,'lot-edge reach stays 100 ft; NEAR_MAX now bounds density');
 console.log('CHOSEN_NEAR_FT '+NEAR_FT);
 for(const fixture of ['small','mixed']){const chosen=results.find(r=>r.fixture===fixture&&r.tier==='high'&&r.nearFt===NEAR_FT);assert.ok(chosen.houseTriangles<350000&&chosen.totalTriangles<450000&&chosen.draws<=30);
  // The reserve is an estimate: a nearest house whose real bake would pass
  // 350,000 keeps its light version, and then little of the budget is left.
  if(!chosen.budget_lots)assert.equal(chosen.full_lots,NEAR_MAX);
  else assert.ok(chosen.full_lots===FULL_MIN||chosen.full_lots===FULL_MIN-1&&chosen.houseTriangles>320000,'full houses '+chosen.full_lots+' at '+chosen.houseTriangles);}
});

await check('near woods mount after cards, keep house counts separate, and dispose on rebuild; planting alone waits',async()=>{
 let plants=Array.from({length:3},()=>({preset:'Oak Large'})),calls=0;
 const v=mount(fixture(),{getWoodContext:()=>({latitude:41,plants}),buildNearTree:async look=>{
  calls++;return {triangles:12,parts:[{geometry:new THREE.BoxGeometry(),material:new THREE.MeshStandardMaterial({name:look.id})}]};
 }});
 await v.ready;await waitWoods(v);
 let card=v.group.getObjectByName('neighbourhood-woods');await card.userData.woodNearTrees.ready;
 const controller=card.userData.woodNearTrees;assert.ok(calls>0&&calls<=3);assert.ok(controller.candidates.length<=24);
 const houses=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-')),houseCount=houses.length;
 const camera=new THREE.PerspectiveCamera(38);camera.position.set(0,10,0);camera.updateMatrixWorld(true);v.group.updateMatrixWorld(true);v.update(camera);
 assert.ok(controller.stats.swaps>0);assert.equal(v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-')).length,houseCount);
 const before=v.counts();assert.equal(before.draws,6+controller.meshes.filter(m=>m.visible).length);
 console.log('NEAR_VIEW',JSON.stringify({total:before,nearDraws:controller.meshes.filter(m=>m.visible).length,modelTriangles:controller.stats.triangles}));
 let geos=0,mats=0,instances=0;const count=controller.meshes.length;
 for(const mesh of controller.meshes){mesh.geometry.addEventListener('dispose',()=>geos++);mesh.material.addEventListener('dispose',()=>mats++);mesh.addEventListener('dispose',()=>instances++);}
 plants=Array.from({length:3},()=>({base:'Pine Large',kind:'tree'}));
 assert.equal(await v.setStage(stage,{plan:structuredClone(plan)}),true);assert.equal(v.group.getObjectByName('neighbourhood-woods'),card);assert.equal(geos,0);
 assert.equal(await v.setStage({...stage,radius:440}),true);await waitWoods(v);const next=v.group.getObjectByName('neighbourhood-woods');assert.notEqual(next,card);
 assert.equal(geos,count);assert.equal(mats,count);assert.equal(instances,count);assert.equal(card.parent,null);
 await next.userData.woodNearTrees.ready;v.dispose();assert.equal(next.userData.woodNearTrees.meshes.length,0);assert.equal(v.group.children.length,0);
});

await check('woods surface failure reason reaches the metrics',async()=>{
 for(const [extra,want] of [[{},null],[{surfacePackError:'pack reason'},'pack reason'],[{surfaceBakeError:[null,'bake reason']},'bake reason']]){
  const v=mount(fixture(),{buildNearTree:async()=>{throw Error('unused');},acquireWoods:()=>({ready:Promise.resolve({...testAtlas,...extra}),release(){}})});
  try{await v.ready;for(let i=0;i<500&&v.metrics.woodsSurfaceError===undefined;i++)await new Promise(r=>setTimeout(r,10));assert.equal(v.metrics.woodsSurfaceError,want);}finally{v.dispose();}
 }
});
await check('disposing synchronously as cards arrive cancels their near builder before it allocates',async()=>{
 let builds=0,geos=0,mats=0,releases=0;
 const v=mount(fixture(),{buildNearTree:async()=>{builds++;throw Error('disposed view built a tree');},
  acquireWoods:()=>({ready:Promise.resolve(testAtlas),release(){releases++;}}),
  onChange(handle){const card=handle.group.getObjectByName('neighbourhood-woods');if(!card)return;
   card.geometry.addEventListener('dispose',()=>geos++);card.material.addEventListener('dispose',()=>mats++);handle.dispose();
  }});
 await v.ready;
 // Wait for the cards themselves: a fixed delay failed on a busy PC. Then leave time for a wrong late build.
 for(let i=0;i<500&&!geos;i++)await new Promise(r=>setTimeout(r,10));
 await new Promise(r=>setTimeout(r,20));
 assert.equal(builds,0);assert.equal(geos,1);assert.equal(mats,1);assert.equal(releases,1);assert.equal(v.group.children.length,0);assert.equal(v.group.parent,null);
});


for(const mode of ['terrace while atlas bakes','lawn arrives while atlas bakes','woods save + terrace','woods save only'])await check('no houses: '+mode,async()=>{
 const p=structuredClone(plan);let d=fixture(),colour=null,go;d.houses=[];d.missing=['footprints'];
 const gate=new Promise(r=>go=r),baking=mode.includes('bakes');
 const v=mount(d,{plan:p,fetchData:async()=>d,getLawnMaterial:()=>colour,acquireWoods:()=>({ready:baking?gate.then(()=>testAtlas):Promise.resolve(testAtlas),release(){}})});
 try{
  await v.ready;
  if(mode.includes('terrace'))p.site.terraces=[{polygon:ring(0,0,5,5),height:3,blend:2}];
  if(mode.startsWith('lawn'))colour=new THREE.MeshStandardMaterial({color:'#123456'});
  if(mode.startsWith('woods save')){d={...d,woods_mix:{oak:100,ash:0,aspen:0,pine:0,brush:0}};await v.reload();}
  else await v.setStage(stage,{plan:p});
  go();await new Promise(r=>setTimeout(r,60));await v.setStage(stage,{plan:p});await new Promise(r=>setTimeout(r,60));
  console.log('   children',v.group.children.map(o=>o.name).join(','));
  assert.equal(v.group.children.filter(o=>o.name==='neighbourhood-woods').length,1,'exactly one woods mesh');
 }finally{v.dispose();}
});


for(const mode of ['edit and undo inside the 40 ms debounce','reload answers while an edit is debounced'])await check('atlas still baking: '+mode,async()=>{
 const p=structuredClone(plan);p.site.terraces=[];let d=fixture(),go,slow=0;d.houses=[house(0,-150)];const gate=new Promise(r=>go=r);
 const v=mountNeighbourhood(scene,{plan:p,tier:'high',stage,edgeHeight:(x,y)=>groundAt(p,x,y),fetchData:async()=>{await new Promise(r=>setTimeout(r,slow));return d;},acquireWoods:()=>({ready:gate.then(()=>testAtlas),release(){}}),onChange(h){h.setStage(stage);}});
 const sleep=ms=>new Promise(r=>setTimeout(r,ms));
 try{
  await v.ready;await sleep(80);
  if(mode.startsWith('edit')){p.site.terraces=[{polygon:ring(0,0,5,5),height:3,blend:2}];v.setStage(stage);p.site.terraces=[];v.setStage(stage);}
  else {p.site.terraces=[{polygon:ring(0,0,5,5),height:3,blend:2}];v.setStage(stage);v.reload();p.site.terraces=[];}
  await sleep(200);go();await sleep(200);await v.setStage(stage);await sleep(100);
  console.log('   children',v.group.children.map(o=>o.name).join(','));assert.equal(v.group.children.filter(o=>o.name==='neighbourhood-woods').length,1,'exactly one woods mesh');
 }finally{v.dispose();}
});


await check('view disposed by its own subscriber at adoption releases the atlas',async()=>{
 let asked=0,released=0;
 const v=mount(fixture(),{acquireWoods:()=>{asked++;return {ready:new Promise(()=>{}),release(){released++;}};},onChange(h){if(h.group.parent)h.dispose();}});
 await v.ready;await new Promise(r=>setTimeout(r,30));console.log('   asked',asked,'released',released);assert.equal(asked,released);
});


await check('retry due while the second atlas is still baking: rebuilds per idle setStage',async()=>{
 let now=Date.now(),asks=0,changes=0,go;const clock=Date.now;Date.now=()=>now;const gate=new Promise(r=>go=r);
 const d=fixture();d.houses=[house(0,-150)];
 const v=mount(d,{acquireWoods:()=>{const n=++asks;return {ready:n===1?Promise.resolve(null):gate.then(()=>testAtlas),error:n===1?'bad':null,release(){}};},onChange(h){changes++;h.setStage(stage);}});
 try{
  await v.ready;now+=31000;await v.setStage(stage);const before=changes;
  for(let i=0;i<5;i++)await v.setStage(stage);
  const during=changes-before;await new Promise(r=>setTimeout(r,300));const idle=changes-before-during;
  go();await new Promise(r=>setTimeout(r,100));const at=changes;for(let i=0;i<3;i++)await v.setStage(stage);
  console.log('   asks',asks,'rebuilds for 5 idle calls while baking',during,'self-driven',idle,'after arrival',changes-at,'woods',!!v.group.getObjectByName('neighbourhood-woods'));
  assert.ok(v.group.getObjectByName('neighbourhood-woods'));assert.equal(idle,0);assert.equal(during,0);
 }finally{v.dispose();Date.now=clock;}
});


await check('unattended atlas failure retries once with the clock, preserving ground',async()=>{
 const clock=Date.now,timeout=globalThis.setTimeout;let now=clock(),retry,asks=0,paused=false;
 Date.now=()=>now;globalThis.setTimeout=(fn,ms,...args)=>ms===30000?(retry=fn,987654):timeout(fn,ms,...args);
 const v=mount(fixture(),{isPaused:()=>paused,acquireWoods:()=>({ready:Promise.resolve(++asks===1?null:testAtlas),error:asks===1?'bad':null,release(){}})});
 try{await v.ready;await new Promise(r=>timeout(r,30));const ground=v.group.getObjectByName('neighbourhood-terrain');
 assert.equal(typeof retry,'function');paused=true;now+=30000;retry();await new Promise(r=>timeout(r,70));assert.equal(asks,1);
 paused=false;for(let i=0;i<500&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>timeout(r,10));assert.equal(asks,2);await waitWoods(v);assert.equal(v.group.getObjectByName('neighbourhood-terrain'),ground);
 }finally{v.dispose();Date.now=clock;globalThis.setTimeout=timeout;}
});


await check('retry with no placements clears its deadline',async()=>{
 const clock=Date.now;let now=clock(),asks=0,changes=0,d=fixture();Date.now=()=>now;
 const v=mount(d,{fetchData:async()=>d,acquireWoods:()=>{asks++;return {ready:Promise.resolve(null),error:'bad',release(){}};},onChange(){changes++;}});
 try{await v.ready;await new Promise(r=>setTimeout(r,20));now+=31000;d={...d,cover:[],houses:[]};await v.reload();const before=changes;
 for(let i=0;i<5;i++)await v.setStage(stage);assert.equal(changes,before);assert.equal(asks,1);
 }finally{v.dispose();Date.now=clock;}
});
// Fake wall clock; the 30 s timers are held and fired by hand.
function heldRetry(){
 const clock=Date.now,timeout=globalThis.setTimeout,clear=globalThis.clearTimeout,f={now:clock(),armed:new Map(),id:1e6};
 Date.now=()=>f.now;
 globalThis.setTimeout=(fn,ms,...a)=>{if(ms===30000){f.armed.set(++f.id,fn);return f.id;}return timeout(fn,ms,...a);};
 globalThis.clearTimeout=id=>{if(!f.armed.delete(id))clear(id);};
 f.sleep=ms=>new Promise(r=>timeout(r,ms));
 f.fire=()=>{f.now+=30001;const list=[...f.armed.values()];f.armed.clear();list.forEach(fn=>fn());return list.length;};
 f.woods=async v=>{const count=()=>v.group.children.filter(o=>o.name==='neighbourhood-woods').length;for(let i=0;i<60&&!count();i++)await f.sleep(50);return count();};
 f.restore=()=>{Date.now=clock;globalThis.setTimeout=timeout;globalThis.clearTimeout=clear;};return f;
}
await check('a rebuild inside the 30 seconds keeps the automatic retry',async()=>{
 const f=heldRetry();let asks=0,colour=null;const d=fixture();d.houses=[house(0,-150)];
 const v=mount(d,{getLawnMaterial:()=>colour,acquireWoods:()=>{const n=++asks;return {ready:Promise.resolve(n===1?null:testAtlas),error:n===1?'bad':null,release(){}};}});
 try{await v.ready;await f.sleep(50);assert.equal(f.armed.size,1);
  f.now+=5000;colour=new THREE.MeshStandardMaterial({color:'#123456'});await v.setStage(stage);await f.sleep(50);
  assert.equal(f.armed.size,1,'retry still armed');assert.equal(asks,1);
  assert.equal(f.fire(),1);assert.equal(await f.woods(v),1);assert.equal(asks,2);assert.equal(f.armed.size,0);
 }finally{v.dispose();f.restore();}
});
for(const mode of ['debounce','reload'])await check('atlas fails while superseded, edit undone: '+mode,async()=>{
 const f=heldRetry();let asks=0,released=0,slow=0,fail;const p=structuredClone(plan);p.site.terraces=[];const d=fixture();d.houses=[house(0,-150)];
 const gate=new Promise(r=>fail=r);
 const v=mountNeighbourhood(scene,{plan:p,tier:'high',stage,edgeHeight:(x,y)=>groundAt(p,x,y),fetchData:async()=>{await f.sleep(slow);return d;},
  acquireWoods:()=>{const n=++asks,l={error:null,release(){released++;}};l.ready=n===1?gate.then(()=>{l.error='bad';return null;}):Promise.resolve(testAtlas);return l;}});
 try{await v.ready;await f.sleep(80);
  p.site.terraces=[{polygon:ring(0,0,5,5),height:3,blend:2}];v.setStage(stage);
  if(mode==='reload'){slow=60;v.reload();}
  fail();await f.sleep(5);p.site.terraces=[];if(mode==='debounce')v.setStage(stage);
  await f.sleep(300);assert.equal(released,1,'failed lease released');assert.equal(asks,1);
  assert.equal(f.fire(),1);assert.equal(await f.woods(v),1);assert.equal(asks,2);
 }finally{v.dispose();f.restore();}
});
for(const mode of ['dispose','clear','success','fails again'])await check('automatic retry lifecycle: '+mode,async()=>{
 const clock=Date.now,timeout=globalThis.setTimeout,clear=globalThis.clearTimeout;let now=clock(),retry,scheduled=0,cancelled=0,asks=0,d=fixture();
 Date.now=()=>now;globalThis.setTimeout=(fn,ms,...args)=>ms===30000?(scheduled++,retry=fn,987654):timeout(fn,ms,...args);
 globalThis.clearTimeout=id=>{if(id===987654)cancelled++;else clear(id);};
 const v=mount(d,{fetchData:async()=>d,acquireWoods:()=>({ready:Promise.resolve(++asks===1||mode==='fails again'?null:testAtlas),error:'bad',release(){}})});
 try{await v.ready;await new Promise(r=>timeout(r,20));assert.equal(scheduled,1);
 if(mode==='dispose'){v.dispose();assert.ok(cancelled);}
 else if(mode==='clear'){d={status:'none'};await v.reload();assert.ok(cancelled);}
 else {now+=31000;if(mode==='success')await v.setStage(stage);else retry();await new Promise(r=>timeout(r,150));assert.equal(asks,2);assert.equal(scheduled,1);if(mode==='success')assert.ok(cancelled);}
 }finally{v.dispose();Date.now=clock;globalThis.setTimeout=timeout;globalThis.clearTimeout=clear;}
});


// Non-empty yards exercise the same async ownership paths as woods, with the
// actual fitted plan rather than the old shell's front-wall arrangement.
for(const mode of ['typed','reuse woods edit','kits fail and retry','atlas held then superseded'])await check('yards follow displayed houses: '+mode,async()=>{
 const p=structuredClone(plan);let d=fixture(),selected,failKit=mode==='kits fail and retry',resolveAtlas;
 const h=house(0,-80,'gable',0,50,36);d.roads=[];h.shrubs=Array(8).fill([0,0,2]);h.trees=[[0,-165,20]];d.houses=[h];
 globalThis.observeHouseTypes=(options,result)=>selected=result;
 const v=mount(d,{plan:p,kit:input.kit,fetchData:async()=>d,fetchKitJson:async url=>{if(isStreetCopies(url))return {copies:[]};if(failKit)throw Error('yard kit offline');return readKitJson(url);},...(mode==='atlas held then superseded'?{acquireWoods:()=>({ready:new Promise(r=>resolveAtlas=r),release(){}})}:{})});
 const waitCards=async()=>{for(let i=0;i<1000&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,10));assert.ok(v.group.getObjectByName('neighbourhood-woods'));};
 try{
  assert.equal(await v.ready,true);
  if(mode==='atlas held then superseded'){p.site.terraces=[{polygon:ring(0,0,4,4),height:2,blend:1}];await v.setStage(stage,{plan:p});resolveAtlas(testAtlas);}
  await waitCards();
  if(mode==='reuse woods edit'){const houses=v.group.children.filter(o=>o.name.startsWith('neighbourhood-house-'));d={...d,woods_mix:{pine:1,oak:0,ash:0,aspen:0,brush:0}};await v.reload();await waitCards();for(const o of houses)assert.ok(v.group.children.includes(o));}
  if(mode==='kits fail and retry'){const clock=Date.now;Date.now=()=>clock()+31000;failKit=false;try{await v.reload();}finally{Date.now=clock;}await waitCards();}
  const cards=v.group.getObjectByName('neighbourhood-woods'),plants=cards.userData.woodPlants;
  const indices=Array.from({length:plants.count},(_,i)=>i).filter(i=>plants.shrubs[i]);assert.ok(indices.length);
  const isTyped=v.group.children.some(o=>o.isBatchedMesh&&o.userData.instances.some(i=>i.house===h.id));assert.ok(isTyped);
  const {yardPlants}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/yards.js').href);
  const fit=selected.assign[h.id],type=selected.types.find(t=>t.id===fit.type),mix=v.woodsMix;
  const height=g.neighbourhoodHeight(d,[-30,-10,30,10],(x,y)=>groundAt(p,x,y));
  const expected=yardPlants({record:h,fit,type,height,aspects:testAtlas.aspects,mix,data:d,rect:[-30,-10,30,10],radiusFt:450,centre:[0,0]}).shrubs;
  assert.equal(indices.length,expected.length);
  for(const plant of expected)assert.ok(indices.some(i=>Math.hypot(plants.offsets[i*3]-plant.x,-plants.offsets[i*3+2]-plant.y)<1e-4),'cards use fitted yard coordinates');
 }finally{v.dispose();delete globalThis.observeHouseTypes;}
});
await check('failed atlas clears its deadline when map disappears and returns within thirty seconds',async()=>{
 let d=fixture(),asks=0;const v=mount(d,{fetchData:async()=>d,acquireWoods:()=>({ready:Promise.resolve(++asks===1?null:testAtlas),error:'offline',release(){}})});
 try{await v.ready;await new Promise(r=>setTimeout(r,20));d={status:'none'};await v.reload();d=fixture();await v.reload();for(let i=0;i<500&&!v.group.getObjectByName('neighbourhood-woods');i++)await new Promise(r=>setTimeout(r,10));assert.equal(asks,2);await waitWoods(v);}finally{v.dispose();}
});
console.log(`${passed}/${passed+failed} passed`);if(failed)process.exit(1);
"""

if __name__ == '__main__':
    import json
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    for material_id, entry in manifest.items():
        mapped = (entry.get('source') in {'polyhaven', 'authored'} and entry.get('kind') == 'material'
                  and not (entry.get('source') == 'authored' and material_id in {'brick_red', 'brick_brown', 'brick_buff'})
                  and any('_diff_' in name for name in entry.get('files', {})))
        assert ('mean_color' in entry) == mapped, material_id
        if mapped:
            assert re.fullmatch(r'#[0-9a-fA-F]{6}', entry['mean_color']), material_id
            # The shared tint limit divides by every channel; a zero would black out the others.
            assert all(int(entry['mean_color'][i:i + 2], 16) for i in (1, 3, 5)), material_id
    kit['manifest'] = {key: {**value, 'files': {}} for key, value in manifest.items()}
    # Stream this long lifecycle driver so a timeout retains its last check.
    import subprocess
    captured_run = subprocess.run
    def stream_node(command, **options):
        options['capture_output'] = False
        result = captured_run(command, **options)
        result.stdout = result.stderr = ''
        return result
    subprocess.run = stream_node
    try:
        code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit}, timeout=1500)
    finally:
        subprocess.run = captured_run
    print(out)
    sys.exit(1 if code is None else code)
