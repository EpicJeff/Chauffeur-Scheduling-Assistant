"""Execute the plan watcher with a deterministic browser clock and API."""
import json
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const {watchTwinPlan}=await import(file('static/twin/plan_watch.js'));
let polls=[];globalThis.setInterval=fn=>{polls.push(fn);return polls.length;};globalThis.clearInterval=()=>{};
document.hidden=false;location.search='';
let revision={round:1,site:'a',stage:'a',kit_id:'kit'},reads=[],rebuilds=[],sites=[],stages=[],pending=null,bakeRefreshes=0;
const plan={buildings:[]};
let neighbourhoodReloads=0;
const view={plan,bake:{async refresh(){bakeRefreshes++;}}, reloadNeighbourhood(){neighbourhoodReloads++;},async rebuild(p,options){rebuilds.push([p,options]);this.plan=p;},setSite:s=>sites.push(s),setStage:s=>stages.push(s)};
const api=async path=>{
 reads.push(path);
 const body=JSON.stringify(path.endsWith('/revision')?{...revision}:path.includes('/kit/')?{materials:{},manifest:{}}:{round:revision.round,plan:{buildings:[],tag:revision.round},site:{bearing:revision.site},stage:{radius:100},kit_id:revision.kit_id});
 if(pending){const wait=pending;pending=null;await wait;}
 return new Response(body);
};
const flush=async()=>{for(let i=0;i<20;i++)await new Promise(r=>setImmediate(r));};
let w=watchTwinPlan(view,{api,revision:{...revision},getPlan:()=>view.plan});await flush();
assert.deepEqual(reads,['api/house/twin/revision'],'first unchanged check reads only the revision');
assert.equal(rebuilds.length,0,'same round does not rebuild');
revision.neighbourhood='map-1';let before=reads.length;await w.check();assert.equal(neighbourhoodReloads,1);assert.equal(reads.length,before+1,'map-only revision needs no house snapshot');assert.equal(rebuilds.length,0);
await w.check();assert.equal(neighbourhoodReloads,1,'same map revision is quiet');
revision.round=2;
document.dispatchEvent(new CustomEvent('chf-twin-update'));await flush();
assert.equal(rebuilds.length,1);assert.equal(rebuilds[0][1].yardLater,true);
assert.equal(reads.filter(p=>p.includes('/kit/')).length,0,'same kit is reused');
// A read in flight is followed by exactly one latest check for a trigger burst.
let release;pending=new Promise(r=>release=r);const busy=w.check();
for(let i=0;i<8;i++)w.check();revision.round=3;release();await busy;await flush();
assert.equal(rebuilds.length,2);assert.equal(view.plan.tag,3);
document.hidden=true;revision.round=4;let n=reads.length;
await w.check();window.dispatchEvent(new Event('focus'));polls[0]();await flush();assert.equal(reads.length,n);
document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));await flush();assert.equal(view.plan.tag,4);
revision.round=5;window.dispatchEvent(new Event('focus'));await flush();assert.equal(view.plan.tag,5);
revision.site='b';revision.stage='b';n=rebuilds.length;await w.check();assert.equal(rebuilds.length,n);assert.ok(sites.length);assert.ok(stages.length);
view.setKit=()=>{};revision.kit_id='new-kit';await w.check();assert.equal(reads.filter(p=>p.includes('/kit/')).length,1);await w.check();assert.equal(reads.filter(p=>p.includes('/kit/')).length,1);
n=rebuilds.length;revision.bake='new-bake';await w.check();assert.equal(rebuilds.length,n,'key-only publish keeps geometry');assert.equal(bakeRefreshes,1,'key-only publish refreshes baked lighting');
const lookRefreshes=[];
view.refreshLooks=async ({refresh,retry,readList})=>{lookRefreshes.push({refresh,retry,readList});};
revision.looks='new-looks';before=reads.length;await w.check();
assert.deepEqual(lookRefreshes,[{refresh:true,retry:false,readList:undefined}]);
assert.equal(reads.length,before+1,'looks-only updates skip the snapshot and kit');
view.lookReadIncomplete=true;
await w.check();
assert.deepEqual(lookRefreshes,[{refresh:true,retry:false,readList:undefined},
 {refresh:false,retry:true,readList:undefined}],'the mounted view decides which reads to retry');
view.lookReadIncomplete=false;
await w.check();
assert.equal(lookRefreshes.length,2);

assert.equal(rebuilds.length,n);assert.equal(bakeRefreshes,1);
const bakedKeys=[];
view.refreshBaked=key=>bakedKeys.push(key);
revision.baked='packed-1';
before=reads.length;
await w.check();
assert.deepEqual(bakedKeys,['packed-1']);
assert.equal(reads.length,before+1);
revision.bake='low-only';
await w.check();
assert.deepEqual(bakedKeys,['packed-1']);
assert.equal(bakeRefreshes,2);
delete view.refreshBaked;
w.stop();location.search='?draft=1';reads=[];
w=watchTwinPlan(view,{api:async path=>{reads.push(path);return Response.json(path.includes('/revision')?revision:{...revision,plan:{buildings:[]}});},revision:{...revision,round:-1}});
await flush();assert.ok(reads.includes('api/house/twin/revision?draft=1'));assert.ok(reads.includes('api/house/twin?draft=1'));w.stop();location.search='';
n=reads.length;await w.check();assert.equal(reads.length,n);
const reloadsBeforeSeed=neighbourhoodReloads;
const seeded=watchTwinPlan(view,{api});await flush();await seeded.check();seeded.stop();
assert.equal(neighbourhoodReloads,reloadsBeforeSeed,'first full snapshot seeds the map revision without refetching it');
const editor=watchTwinPlan(view,{api,revision:{...revision},neighbourhoodOnly:true});await flush();
const oldRebuilds=rebuilds.length;revision.round++;revision.neighbourhood='map-2';await editor.check();assert.equal(neighbourhoodReloads,2);assert.equal(rebuilds.length,oldRebuilds,'editor map watcher never replaces the editor plan');editor.stop();n=reads.length;
location.search='?probe=1';w=watchTwinPlan(view,{api});await w.check();window.dispatchEvent(new Event('focus'));await flush();assert.equal(reads.length,n);w.stop();
location.search='';let denied=0;w=watchTwinPlan(view,{api:async()=>{denied++;return new Response('',{status:401});}});await w.check();await flush();await w.check();window.dispatchEvent(new Event('focus'));await flush();assert.equal(denied,1);w.stop();
// Transport failures retry the same revision; apply bugs are logged once per revision.
const errors=[],originalError=console.error;console.error=(...args)=>errors.push(args);
try {
 const initial={round:10,kit_id:'kit',site:'a',stage:'a'};
 let next={...initial,round:11},bodyReads=0,transportFails=true,applyFails=false,applied=[];
 const testView={round:10,lighting:'old'};
 w=watchTwinPlan(testView,{revision:initial,api:async path=>{
  if(path.endsWith('/revision'))return Response.json(next);
  bodyReads++;
  if(transportFails)throw new TypeError('fetch failed');
  return Response.json({...next,lighting:'new',plan:{}});
 },apply:async snapshot=>{if(applyFails)throw new TypeError('broken rebuild');applied.push(snapshot.round);}});
 await flush();assert.equal(bodyReads,1);assert.equal(errors.length,0);
 await w.check();assert.equal(bodyReads,2,'network failure does not advance known');assert.equal(errors.length,0);
 transportFails=false;applyFails=true;
 await w.check();assert.equal(bodyReads,3);assert.equal(errors.length,1,'apply TypeError is logged');
 assert.equal(errors[0][0],'House plan refresh failed:');assert.ok(errors[0][1] instanceof TypeError);
 assert.equal(testView.round,10);assert.equal(testView.lighting,'old','metadata rolls back on apply failure');
 await w.check();assert.equal(bodyReads,3,'bad revision is not rebuilt repeatedly');assert.equal(errors.length,1);
 next={...next,round:12};applyFails=false;
 await w.check();assert.equal(bodyReads,4);assert.deepEqual(applied,[12],'a different revision still applies');w.stop();
 // Both native combined signals and the fallback time out, release busy, and stop promptly.
 const nativeAny=AbortSignal.any,nativeTimeout=AbortSignal.timeout;
 for(const fallback of [false,true]){
  if(fallback){AbortSignal.any=undefined;AbortSignal.timeout=undefined;}
  try {
   let calls=0,signals=[];
   const stalled=(_path,{signal})=>{calls++;signals.push(signal);return new Promise((resolve,reject)=>{
    signal.addEventListener('abort',()=>reject(signal.reason),{once:true});
   });};
   w=watchTwinPlan({}, {api:stalled,timeout:10});
   // Keep node alive: AbortSignal.timeout alone does not keep its event loop alive.
   await new Promise(r=>setTimeout(r,30));await flush();
   assert.equal(calls,1);assert.equal(signals[0].aborted,true,'stalled read times out');
   const retry=w.check();await new Promise(r=>setTimeout(r,30));await retry;
   assert.equal(calls,2,'a later check runs after the timeout');assert.equal(errors.length,1);
   const stopping=w.check();w.stop();await stopping;assert.equal(signals[2].aborted,true);
   assert.equal(errors.length,1,'halt is quiet too');
  } finally {AbortSignal.any=nativeAny;AbortSignal.timeout=nativeTimeout;w.stop();}
 }
} finally {console.error=originalError;w.stop();}
// Exercise the actual mounted viewer, including navigation and camera state.
globalThis.bakeStarts=[];globalThis.mapBuilds=[];globalThis.yardStages=[];globalThis.lookReadOptions=[];
let plantsOffline=false;
globalThis.fetch=async url=>{
 if(String(url).endsWith('/plant-mixes'))return Response.json({revision:0,mixes:{}});
 if(String(url).endsWith('/plants')){
  if(plantsOffline)throw new TypeError('fixture offline');
  return Response.json({revision:0,species:{}});
 }
 if(String(url).endsWith('/materials/manifest'))return Response.json({revision:0,entries:{}});
 return new Response('',{status:404});
};
registerHooks({resolve(spec,ctx,next){
 if(spec==='./look_set.js'&&ctx.parentURL.endsWith('/twin_view.js'))return {url:data(`
  import {readLookStore as read} from '${file('static/twin/look_set.js')}';
  export {resolveLooks} from '${file('static/twin/look_set.js')}';
  export function readLookStore(plan,kit,options){
    const {refresh,retry,readList}=options;globalThis.lookReadOptions.push({refresh,retry,readList});
    return read(plan,kit,options);
  }`),shortCircuit:true};
 if(spec==='./neighbourhood/view.js'&&ctx.parentURL.endsWith('/twin_view.js'))return {url:data(`import {mountNeighbourhood as mount} from '${file('static/twin/neighbourhood/view.js')}';export function mountNeighbourhood(scene,options){return mount(scene,{...options,onChange(handle){if(handle.group.parent)globalThis.mapBuilds.push(handle.group.getObjectByName('neighbourhood-terrain'));options.onChange?.(handle);}});}`),shortCircuit:true};
 if(spec==='./twin_yard.js')return {url:data(`import {Group} from '${three}';export const yardKey=(p,k,t,o)=>JSON.stringify([p.site,t,o.stage]);export const yardMaterialKey=(p,k,t)=>JSON.stringify([p.materials,k.materials,t]);export const yardPartKeys=(p,k,t,o)=>({terrain:JSON.stringify(o.stage)});export async function buildYard(p,k,t,o){globalThis.yardStages.push(o.stage);if(globalThis.slowYard)await new Promise(r=>setTimeout(r,150));const group=new Group();group.name='test-yard';if(globalThis.keyedYard)group.userData.yardKey=yardKey(p,k,t,o);return {group};}`),shortCircuit:true};
 if(spec==='./bake/runtime.js'&&ctx.parentURL.endsWith('/twin_view.js'))return {url:data(`export function mountBake(view){globalThis.bakeStarts.push({round:view.round,lighting:view.lighting});view.bake={stop(){},active:()=>true};}`),shortCircuit:true};
 return next(spec,ctx);
}});
const {mountTwin}=await import(file('static/twin/twin_view.js'));
location.search='?test=1';
const host=new Element();document.body.append(host);
// The raw drawing fixture has room names but no ids; navigation requires saved ids.
for(const b of input.plan.buildings)for(const [i,r]of (b.rooms||[]).entries())r.id??=`test-room-${i}`;
const mounted=await mountTwin(host,{plan:structuredClone(input.plan),kit:{materials:{}},tier:'low',bake:true});
mounted.materialWatcher.stop();
let closed=0;mounted.live={draw(){},stop(){},closeRoom(){closed++;}};
const bld=mounted.plan.buildings[0],floor=bld.levels[0],room=bld.rooms.find(r=>r.level===floor.id);
mounted.setTime('night');mounted.setWeatherPreview('rain');mounted.setSeasonPreview('winter');mounted.setViewMode('wireframe');
for(const nav of [{level:'house'},{building:bld.id,floor:floor.id},{building:bld.id,room:room.id}]){
 assert.equal(mounted.levels.go(nav,{immediate:true,idle:nav.level==='house'}),true,'test navigation resolves');
 if(nav.level==='house'){mounted.camera.position.x+=3;mounted.controls.target.x+=2;mounted.levels.setTilt(.25);}
 mounted.render();
 mounted.setSelection({selected:{kind:'room',building:bld.id,id:room.id},hover:null});
 const saved=mounted.saveView(),beforeClosed=closed;
 const next=structuredClone(mounted.plan);next.buildings[0].name='Refreshed house';
 await mounted.rebuild(next,{yardLater:true});
 assert.deepEqual(mounted.camera.position.toArray(),saved.position.toArray(),'camera position survives');
 assert.deepEqual(mounted.controls.target.toArray(),saved.target.toArray(),'camera target survives');
 assert.deepEqual(mounted.camera.quaternion.toArray(),saved.quaternion.toArray(),'camera look survives');
 assert.deepEqual(mounted.levels.save(),saved.navigation,'navigation and tilt survive');
 assert.equal(mounted.levels.tilt(),saved.navigationTilt,'look-up tilt survives');
 assert.equal(closed,beforeClosed,'open card is never closed during refresh');
 assert.equal(mounted.state.time,'night');assert.equal(mounted.state.weatherPreview,'rain');assert.equal(mounted.state.seasonPreview,'winter');assert.equal(mounted.viewMode(),'wireframe');
 assert.ok(mounted.selectionWorldBounds().length,'selection survives');
}
const extra=structuredClone(mounted.plan);extra.buildings[0].levels.push({...floor,id:'temporary-floor',elevation:100});
await mounted.rebuild(extra,{yardLater:true});mounted.levels.go({building:bld.id,floor:'temporary-floor'},{immediate:true});
await mounted.rebuild(structuredClone(input.plan),{yardLater:true});assert.equal(mounted.levels.snapshot().level,'house','deleted level falls back to overview');
// The room survives, but its level no longer does; normalize must reject the restore.
mounted.levels.go({building:bld.id,room:room.id},{immediate:true});
const oldRoomPose=mounted.saveView();
assert.equal(oldRoomPose.navigation.state.level,'room');
const orphaned=structuredClone(mounted.plan);
orphaned.buildings[0].rooms.find(r=>r.id===room.id).level='deleted-level';
await mounted.rebuild(orphaned,{yardLater:true});
assert.equal(mounted.levels.snapshot().level,'house','orphaned room falls back to overview');
assert.equal(mounted.levels.restore(oldRoomPose.navigation),false,'restore reports the rejected navigation');
assert.notDeepEqual(mounted.camera.position.toArray(),oldRoomPose.position.toArray(),'old room camera is not restored over overview');
const overviewPose=mounted.saveView();mounted.levels.go({level:'house'},{immediate:true,idle:true});
assert.ok(mounted.camera.position.distanceTo(overviewPose.position)<1e-10,'fallback uses house framing');
mounted.levels.go({building:bld.id,floor:floor.id},{immediate:true});
const removed=structuredClone(mounted.plan);removed.buildings=[];
await mounted.rebuild(removed,{yardLater:true});assert.equal(mounted.levels.snapshot().level,'house','deleted focus falls back to overview');
const changedRevision={round:101,site:'fresh',stage:'fresh',kit_id:'kit'};
const planWatcher=watchTwinPlan(mounted,{revision:{...changedRevision,round:100},api:async path=>new Response(JSON.stringify(path.endsWith('/revision')?changedRevision:{...changedRevision,lighting:'saved-lighting',plan:input.plan}))});
await planWatcher.check();await flush();planWatcher.stop();
assert.equal(mounted.round,101);assert.equal(bakeStarts.at(-1).round,101,'rebuild starts bake on the new round');assert.equal(bakeStarts.at(-1).lighting,'saved-lighting');
mounted.dispose();
{
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const {planLooks}=await import(file('static/twin/model_looks.js'));
 const modelId='import-watcher-look', asset={id:modelId,model:'model.glb',files:{'model.glb':{}},parts_version:1,
   parts:[{key:'body',opaque:true},{key:'base',opaque:true}],materials:{body:{material:'felt'}}};
 rememberImport(asset);
 const firstPlan=structuredClone(input.plan), building=firstPlan.buildings[0];
 building.items=[{id:'look-chair',asset:modelId,at:[3,3],level:building.levels[0].id}];
 const kit={materials:{},manifest:{felt:{household:true,revision:1,params:{tint:'#123456'}}}};
 const key=planLooks(firstPlan,{kit,records:new Map([[modelId,asset]])}).byCopy.get(`${building.id}:look-chair`);
 assert.match(key,/^[a-f0-9]{32}$/);
 const lookHost=new Element();document.body.append(lookHost);
 let lookBuilds=0, glbs=0, releaseList, holdList, listStatus=200, recordStatus=200, lists=0, records=0;
 lookHost.addEventListener('twinrebuilt',()=>lookBuilds++);
 const fetchBefore=globalThis.fetch, timer=setTimeout, warnings=console.warn;
 const windowLocation=window.location;
 window.location={href:'http://localhost/'};
 const list={version:1,looks:{[key]:{asset:modelId}}};
 globalThis.fetch=(url,options)=>{
   if(String(url).endsWith('/house/looks')) {
     lists++;
     if(!releaseList)return new Promise(resolve=>{releaseList=()=>resolve(new Response('',{status:502}));});
     if(holdList){const pending=holdList;holdList=null;return pending;}
     return Promise.resolve(listStatus === 200 ? Response.json(list) : new Response('',{status:listStatus}));
   }
   if(String(url).endsWith(`/models/${modelId}`)) {
     records++;
     return Promise.resolve(recordStatus === 200 ? Response.json(asset) : new Response('',{status:recordStatus}));
   }
   if(String(url).endsWith(`/looks/${key}.glb`))glbs++;
   return fetchBefore(url,options);
 };
 globalThis.setTimeout=(fn,ms,...args)=>timer(fn,ms===3000?1:ms,...args);
 console.warn=(...args)=>{if(!String(args[0]).includes(modelId))warnings(...args);};
 let looking;
 try {
   looking=await mountTwin(lookHost,{plan:firstPlan,kit,tier:'low',bake:false,liveUpdates:false});
   globalThis.setTimeout=timer;
   assert.equal(lookBuilds,1);assert.equal(glbs,0,'first picture gets past a slow look list');
   looking.camera.position.x+=2;
   const pose=looking.saveView();
   const arrival=new Promise(resolve=>lookHost.addEventListener('twinrebuilt',resolve,{once:true}));
   releaseList();await flush();
   assert.equal(looking.lookReadIncomplete,true);
   assert.equal(lookBuilds,1);
   const sameRevision={round:1,kit_id:'kit',looks:'good'};
   const lookWatcher=watchTwinPlan(looking,{revision:sameRevision,api:async()=>Response.json(sameRevision)});
   try { await lookWatcher.check();await arrival; }
   finally { lookWatcher.stop(); }
   assert.equal(looking.lookReadIncomplete,false);
   assert.equal(lookBuilds,2);assert.equal(glbs,1,'retrying the first list triggers one look request');
   assert.deepEqual(looking.camera.position.toArray(),pose.position.toArray());
   listStatus=502;
   await looking.refreshLooks();
   assert.equal(lookBuilds,2,'failed list retains the mounted scene');
   assert.equal(looking.lookReadIncomplete,true);
   listStatus=200;
   let readsBefore=[lists,records];
   await looking.refreshLooks({retry:true});
   assert.deepEqual([lists,records],[readsBefore[0]+1,readsBefore[1]],'retry rereads the failed list even with a good cached list');
   assert.deepEqual(lookReadOptions.at(-1),{refresh:false,retry:true,readList:true});
   assert.equal(looking.lookReadIncomplete,false);
   listStatus=200;recordStatus=502;
   await looking.refreshLooks({refresh:true});
   assert.equal(lookBuilds,2,'failed record read retains the last known record');
   assert.equal(looking.lookReadIncomplete,true);
   recordStatus=200;
   await looking.refreshLooks({refresh:true});
   assert.equal(lookBuilds,2,'same resolved map keeps the mounted scene');
   assert.equal(looking.lookReadIncomplete,false);
   let finishOldList;
   holdList=new Promise(resolve=>{finishOldList=resolve;});
   readsBefore=[lists,records];
   const oldRefresh=looking.refreshLooks({refresh:true});
   await looking.refreshLooks({retry:true});
   finishOldList(Response.json({version:1,looks:{}}));
   await oldRefresh;
   assert.deepEqual([lists,records],[readsBefore[0]+2,readsBefore[1]+1],
     'a retry during refresh carries the pending list and record refresh forward');
   assert.deepEqual(lookReadOptions.slice(-2),[{refresh:true,retry:false,readList:true},
     {refresh:true,retry:false,readList:true}]);
   assert.equal(lookBuilds,2,'the superseded list cannot remove a displayed look');
   kit.manifest.felt={...kit.manifest.felt,revision:2,params:{tint:'#bb6633'}};
   await looking.refreshMaterials(['felt']);
   assert.equal(lookBuilds,3,'a live Library edit invalidates the stored look');
   assert.equal(glbs,1,'the stale look is not requested again');
 } finally {
   looking?.dispose();lookHost.remove();globalThis.setTimeout=timer;globalThis.fetch=fetchBefore;console.warn=warnings;window.location=windowLocation;
 }
}
// A published plan uses the real house and deferred-yard swap with a manually
// linked driver and a point-light pool. The renderer records submissions, not
// just the work that survives long enough to link.
const {createPoolWarmup}=await import(file('static/twin/live/viewer_lighting.js'));
const {PointLight}=await import('three');
const rendererProto=globalThis.Renderer.prototype;
const oldLoop=rendererProto.setAnimationLoop, oldNow=performance.now;
let fakeNow=Math.ceil(performance.now()), driver=null; // whole ms: the hold test needs 14999 + 1 to be exact
Object.defineProperty(performance,'now',{configurable:true,value:()=>fakeNow});
rendererProto.setAnimationLoop=function(fn){this.loop=fn;};
rendererProto.createProgramWarmup=function(root, eye, scene, options) {
  if (!driver || root!==driver.view.scene) return [][Symbol.iterator]();
  const set=driver.lamp?.visible ? 'point' : 'hidden';
  const pass=options.include ? set : 'viewing';
  const job={pass, linked:false}; driver.jobs.push(job);
  return [{isReady:()=>job.linked}][Symbol.iterator]();
};
const until=async (check, label)=>{
  for(let i=0;i<120&&!check();i++) await new Promise(r=>setTimeout(r,5));
  assert.ok(check(),label);
};
function oldClones(view) {
  const counts=new Map();
  view.houseRoot.traverse(object=>{
    for(const material of [].concat(object.material||[])) if(material.clippingPlanes?.length&&!counts.has(material)) {
      counts.set(material,0);material.addEventListener('dispose',()=>counts.set(material,counts.get(material)+1));
    }
  });
  assert.ok(counts.size,'real viewing clones');
  return () => [...counts.values()];
}
for(const live of [true,false]) {
  location.search=live?'?test=1&panel=true&perf=1':'?test=1&panel=true';
  plantsOffline=live;
  const host=new Element();document.body.append(host);
  const opened=await mountTwin(host,{plan:structuredClone(input.plan),kit:{materials:{}},tier:'low',bake:true,liveUpdates:false});
  const lamp=live ? new PointLight(0xffffff,1) : null;
  let pool, watcher;
  const meter=()=>host.querySelector('.twin-frame-meter')?.children[0].textContent.split('\n').find(line=>line.startsWith('lighting:'));
  const frame=ms=>{fakeNow+=ms;opened.renderer3.loop();};
  const race=(jobs,index,pass)=>until(()=>jobs[index]?.pass===pass,`${pass} at ${index}: ${jobs.map(j=>j.pass)}`);
  try {
    if(live) {
      frame(501);assert.equal(meter(),'lighting: waiting for plants');
      plantsOffline=false;await opened.plantWatcher.check();
      await until(()=>!!opened.bake,'plant catalogue releases the first bake start');
      lamp.visible=false;opened.scene.add(lamp);
      const withSet=(set,fn)=>{const was=lamp.visible;lamp.visible=set==='point';try{return fn();}finally{lamp.visible=was;}};
      pool=createPoolWarmup({bake:opened.bakedLighting,queued:true,caster:()=> 'point',alternate:()=>[],
        current:()=>lamp.visible?'point':'hidden',show:set=>{lamp.visible=set==='point';opened.shaderLookChanged();},
        compile:(set,options)=>withSet(set,()=>opened.compileBehind(options))});
      pool.intent(true);await until(()=>lamp.visible,'original lamps have linked');
    }
    const retireHouse=oldClones(opened), jobs=[];
    driver={view:opened,lamp,jobs};
    const next=structuredClone(opened.plan);next.site.fence=[{polyline:[[0,0],[10,0]],height:4}];
    next.buildings[0].name='Published plan';
    const rev={round:102,kit_id:'kit',site:'next'};
    watcher=watchTwinPlan(opened,{revision:{...rev,round:101},api:async path=>Response.json(path.endsWith('/revision')?rev:{...rev,plan:next})});
    const published=watcher.check();
    if(live) {
      await race(jobs,0,'hidden');
      assert.equal(jobs.length,1,'held set submits before viewing and lamps');
      const draws=[];
      const render=opened.renderer3.render;
      opened.renderer3.render=function(scene,...args){if(scene===opened.scene)draws.push(lamp.visible);return render.call(this,scene,...args);};
      frame(14999);assert.deepEqual(draws,[],'retains the picture up to the deadline');
      frame(1);assert.ok(draws.length);assert.ok(draws.every(on=>!on),'only the hidden set can draw cold at the deadline');
      jobs[0].linked=true;
    }
    const housePass=live?1:0;
    await race(jobs,housePass,'viewing');
    assert.ok(retireHouse().every(n=>n===0),'house clones stay while the house links');
    jobs[housePass].linked=true;
    await published;
    assert.ok(opened.ready,'view ready without waiting for the lamp program');
    assert.ok(retireHouse().every(n=>n===1),'house clones release after linking');
    if(live) {
      assert.equal(jobs[2].pass,'point');assert.equal(jobs[2].linked,false);
      jobs[2].linked=true;
      frame(501);assert.equal(meter(),'lighting: waiting for the yard');
    } else assert.equal(meter(),undefined,'no meter text without perf=1');
    const retireYard=oldClones(opened);
    await race(jobs,live?3:1,live?'hidden':'viewing');
    assert.ok(retireYard().every(n=>n===0),'yard swap retains the preceding viewing clones');
    if(live) jobs[3].linked=true;
    const yardPass=live?4:1;
    await race(jobs,yardPass,'viewing');
    assert.ok(retireYard().every(n=>n===0),'retains through the viewing warm-up');
    jobs[yardPass].linked=true;
    await until(()=>!opened.yardSettling,'yard settles after its viewing pass');
    assert.ok(retireYard().every(n=>n===1),'yard clones release exactly once');
    if(live) {
      assert.equal(jobs[5].pass,'point');
      frame(501);assert.equal(meter(),'lighting: loading, layout, started 2 times');
      opened.setUnlit(true);frame(501);assert.equal(meter(),'lighting: off (Unlit), started 2 times');
    } else {
      const failed=oldClones(opened), restoreView=opened.restoreView;
      opened.restoreView=()=>{throw new Error('fixture adoption failure');};
      try {
        await assert.rejects(opened.rebuild(opened.plan,{yardLater:true}),/fixture adoption failure/);
        assert.ok(failed().every(n=>n===1),'failed adoption releases the retired viewing clones');
      } finally { opened.restoreView=restoreView; }
      // A second publication can supersede a yard whose viewing pass is still
      // linking. Disposing during the next house swap releases its clones too.
      const retiredAgain=oldClones(opened), superseded=structuredClone(opened.plan);
      superseded.site.fence[0].height++;
      const house=opened.rebuild(superseded,{yardLater:true});
      await race(jobs,2,'viewing');jobs[2].linked=true;await house;
      assert.ok(retiredAgain().every(n=>n===1));
      const retiring=oldClones(opened);
      await race(jobs,3,'viewing');
      assert.ok(retiring().every(n=>n===0));
      const abandoned=oldClones(opened), replacement=opened.rebuild(opened.plan,{yardLater:true});
      await race(jobs,4,'viewing');
      assert.ok(retiring().every(n=>n===1),'superseded yard releases its clones');
      assert.ok(abandoned().every(n=>n===0));
      opened.dispose();await replacement;
      assert.ok(abandoned().every(n=>n===1),'dispose releases the in-flight house clones');
      assert.ok(retiring().every(n=>n===1),'dispose leaves already released clones alone');
    }
  } finally { watcher?.stop();pool?.stop();if(window.__twin===opened)opened.dispose();driver=null; }
}
delete rendererProto.createProgramWarmup;
rendererProto.setAnimationLoop=oldLoop;
Object.defineProperty(performance,'now',{configurable:true,value:oldNow});
// Ready map startup adopts one final-radius build and swaps the yard key once.
location.search='?test=1&neighbourhood=1';
const originalFetch=globalThis.fetch,cacheMap=structuredClone(input.map);
cacheMap.houses.forEach(h=>{h.outline=h.outline.map(([x,y])=>[x+100,y]);h.local.origin[0]+=100;});
let mapReads=0,shownMap=cacheMap;
globalThis.fetch=async url=>{if(String(url).endsWith('api/house/twin/neighbourhood')){mapReads++;return Response.json(shownMap);}return originalFetch(url);};
// A real yard records its key and takes a while: the street's later notices arrive while it is being built.
globalThis.mapBuilds.length=0;globalThis.yardStages.length=0;globalThis.keyedYard=globalThis.slowYard=true;
const mapped=await mountTwin(new Element(),{plan:structuredClone(input.plan),kit:{materials:{}},tier:'low',bake:false});
assert.equal(await mapped.neighbourhood.ready,true);
for(let i=0;i<30;i++){tick();await new Promise(r=>setTimeout(r,10));}
assert.equal(mapReads,1);
// Houses may announce themselves after the plain blocks: one ground mesh means one build.
assert.ok(mapBuilds[0]);assert.equal(new Set(mapBuilds).size,1,'ready payload is built once');assert.equal(mapped.stage.radius,450);
globalThis.slowYard=false;
assert.equal(yardStages.filter(s=>s.neighbourhood).length,1,'one ready yard terrain key change');
assert.equal(yardStages.find(s=>s.neighbourhood).radius,450);
const firstWall=mapped.neighbourhood.group.getObjectByName('neighbourhood-house-wall:lap-siding').material;
let firstRetired=0;firstWall.addEventListener('dispose',()=>firstRetired++);
shownMap=structuredClone(cacheMap);shownMap.stamp='other-wall';shownMap.houses.forEach(h=>h.finish.cladding='brick');
assert.equal(await mapped.neighbourhood.reload(),true);assert.equal(firstRetired,1);
// Let the viewer's deferred yard sync settle before the next independent read.
for(let i=0;i<20;i++){tick();await new Promise(r=>setTimeout(r,10));}
shownMap={...cacheMap,stamp:'original-wall-again'};assert.equal(await mapped.neighbourhood.reload(),true);
assert.notEqual(mapped.neighbourhood.group.getObjectByName('neighbourhood-house-wall:lap-siding').material,firstWall,'provider cache evicts retired materials');
mapped.dispose();assert.equal(firstRetired,1);globalThis.fetch=originalFetch;
// A valid map cannot make a lot-less mount ready, even while a build is pending.
globalThis.fetch=async url=>String(url).endsWith('api/house/twin/neighbourhood')?Response.json(input.map):originalFetch(url);
try {
 const noLot=structuredClone(input.plan);noLot.site={...noLot.site,lot:[]};
 const empty=await mountTwin(new Element(),{plan:noLot,kit:{materials:{}},tier:'low',bake:false});
 try {
  assert.equal(await empty.neighbourhood.ready,false);assert.equal(empty.neighbourhood.group.parent,null);
  assert.equal(empty.stage.neighbourhood,false,'only attached scenery can suppress the yard skirt');
 } finally {empty.dispose();}
 const pending=await mountTwin(new Element(),{plan:structuredClone(input.plan),kit:{materials:{}},tier:'low',bake:false});
 pending.isGestureActive=()=>true;
 try {
  await new Promise(r=>setTimeout(r,60));assert.equal(pending.neighbourhood.group.parent,null);
  assert.equal(pending.stage.neighbourhood,false,'pre-build stage selection cannot publish readiness');
  await pending.neighbourhood.hiddenFor(async()=>{
   pending.isGestureActive=()=>false;assert.equal(await pending.neighbourhood.ready,true);
   assert.equal(pending.neighbourhood.group.parent,null,'capture started before first build had a parent');
   assert.equal(pending.stage.neighbourhood,true,'onChange preserves ready stage while group is hidden for capture');
   assert.equal(pending.stage.radius,450);
  });
  assert.ok(pending.neighbourhood.group.parent,'first build remounts on capture completion');
  assert.equal(pending.stage.neighbourhood,true);
 } finally {pending.dispose();}
} finally {globalThis.fetch=originalFetch;}
console.log('PASS plan watcher');
"""

if __name__ == '__main__':
    from test_twin_neighbourhood_contract_js import ready
    plan = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    code, output = run_node(PRELUDE + DRIVER, {'root': ROOT.as_posix(), 'plan': plan, 'map': ready()})
    print(output)
    raise SystemExit(code)
