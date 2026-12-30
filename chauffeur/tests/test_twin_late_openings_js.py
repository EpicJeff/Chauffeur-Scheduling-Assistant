"""Late hosted models rebuild through the mounted view, using invented houses."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const T=await import('three');
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {rememberImport}=await import(file('static/twin/twin_library.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
window.location={href:'http://house.test/house/editor'};
globalThis.fetch=async()=>new Response('',{status:404});
const nativeSet=globalThis.setTimeout;
globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);
const wait=ms=>new Promise(r=>nativeSet(r,ms));
const held=new Map();
GLTFLoader.prototype.loadAsync=url=>new Promise(resolve=>held.set(decodeURIComponent(url),()=>resolve({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(1,2,.1),new T.MeshStandardMaterial({name:'invented-frame'})))})));
const release=()=>{for(const finish of held.values())finish();held.clear();};
const square=[[0,0],[12,0],[12,12],[0,12]];
let serial=0;
const house=(id,asset)=>({id,position:[id==='a'?0:30,0],base:0,levels:[{id:'L1',elevation:0,ceiling:8,outline:square}],
 walls:square.map((from,i)=>({id:'w'+i,level:'L1',from,to:square[(i+1)%4],height:8,thickness:.5,exterior:true,state:'settled'})),
 rooms:[{id:'r',level:'L1',polygon:square,state:'settled'}],
 openings:['window','door'].map((kind,i)=>({id:'o'+i,model:asset+i,kind,wall:'w0',level:'L1',at:2+i*5,width:3,sill:kind==='door'?0:2,head:7,state:'settled'})),
 items:[],anchors:[],roof:{sections:[],flags:[]}});
const snapshot=view=>{const rows=[];view.groups.levels['a:L1'].traverse(o=>{if(o.isMesh&&!o.layers.isEnabled(1))rows.push({name:o.name,
 position:Array.from(o.geometry.attributes.position.array),index:o.geometry.index?Array.from(o.geometry.index.array):null,
 ranges:o.geometry.userData,owners:o.userData,material:[].concat(o.material).map(m=>[m.name,m.color?.getHex(),m.roughness,m.side])});});return JSON.parse(JSON.stringify(rows));};
async function mount(p,editor,tier,manifest={}){const host=new Element();if(editor){const shell=new Element();shell.className='editor-shell';shell.append(host);}return {host,view:await mountTwin(host,{plan:p,kit:{materials:{},manifest},tier,bake:false})};}

for(const mode of ['staggered','never','editor','dispose'])await test('opening_batch_wait_'+mode,async()=>{
 const asset='import-invented-batch-'+serial+++'-';for(let i=0;i<3;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const b=house('a',asset);b.openings.push({...b.openings[0],id:'o2',model:asset+'2',wall:'w1'});
 const {view,host}=await mount({buildings:[b],materials:{},site:{}},mode==='editor','low');let calls=0;
 host.addEventListener('twinrebuilt',()=>calls++);
 const oldNow=Date.now,oldSet=globalThis.setTimeout,oldClear=globalThis.clearTimeout,timers=new Set();let offset=0;Date.now=()=>oldNow()+offset;
 if(mode==='dispose'){
  globalThis.setTimeout=(fn,ms,...args)=>{let timer;timer=oldSet(()=>{timers.delete(timer);fn(...args);},ms);if(fn.name==='installLateOpenings')timers.add(timer);return timer;};
  globalThis.clearTimeout=timer=>{timers.delete(timer);return oldClear(timer);};
 }
 const callbacks=[0,1,2].map(i=>{const entry=[...held].find(([url])=>url.includes(asset+i));assert(entry);held.delete(entry[0]);return entry[1];});
 try{
  callbacks[0]();await wait(280);
  if(mode==='editor'){assert.equal(calls,1,'editor keeps 200 ms timing');return;}
  assert.equal(calls,0,'viewer holds arrivals for outstanding models');
  if(mode==='dispose'){assert(timers.size);view.dispose();assert.equal(timers.size,0,'disposal clears the collection timer');offset=21000;callbacks[1]();callbacks[2]();await wait(300);assert.equal(calls,0);return;}
  offset=3000;callbacks[1]();await wait(280);assert.equal(calls,0);
  if(mode==='never')offset=20000;
  else{offset=6000;callbacks[2]();}
  await wait(350);assert.equal(calls,1,'one rebuild for all arrivals or the 20 second ceiling');
 }finally{Date.now=oldNow;view.dispose();globalThis.setTimeout=oldSet;globalThis.clearTimeout=oldClear;for(const cb of callbacks)cb();}
});


await test('failed_opening_does_not_hold_arrived_model',async()=>{
 const asset='import-invented-batch-failure-'+serial+++'-';for(let i=0;i<2;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const load=GLTFLoader.prototype.loadAsync;let fail;
 GLTFLoader.prototype.loadAsync=url=>String(url).includes(asset+'1')?new Promise((_,reject)=>fail=reject):load(url);
 let view;try{
  const mounted=await mount({buildings:[house('a',asset)],materials:{},site:{}},false,'low');view=mounted.view;let calls=0;mounted.host.addEventListener('twinrebuilt',()=>calls++);
  release();await wait(300);assert.equal(calls,0);fail(Error('invented terminal failure'));
  // The failed asset remains unavailable, but its pending entry no longer holds
  // the arrived model behind the 20 second collection deadline.
  GLTFLoader.prototype.loadAsync=url=>String(url).includes(asset+'1')?Promise.reject(Error('invented terminal failure')):load(url);
  await wait(600);assert.equal(calls,1);
 }finally{view?.dispose();GLTFLoader.prototype.loadAsync=load;}
});
for(const tier of ['low','medium','high'])for(const editor of [false,true])await test(`late_window_and_door_${tier}_${editor?'editor':'viewer'}`,async()=>{
 const asset='import-invented-late-'+serial+++'-';for(let i=0;i<2;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const p={buildings:[house('a',asset)],materials:{},site:{}};
 const {view,host}=await mount(p,editor,tier);let rebuilds=0;host.addEventListener('twinrebuilt',()=>rebuilds++);
 try{const before=snapshot(view);assert(before.some(o=>o.owners.pendingImport),'slabs survive the readiness deadline');
 release();await wait(600);assert.equal(rebuilds,1,'the two models share one quiet-period rebuild');
 const after=snapshot(view);assert(!after.some(o=>o.owners.pendingImport),'late models replace both slabs');
 const normal=await mount(structuredClone(p),editor,tier);try{assert.deepEqual(after,snapshot(normal.view),'same mesh order, positions, index, owners, ranges and materials as a normal build');}finally{normal.view.dispose();}
 }finally{view.dispose();}
});
for(const change of ['dispose','delete','model','gesture','preview','replace'])await test('late_lifetime_'+change,async()=>{
 const asset='import-invented-life-'+serial+++'-';for(let i=0;i<2;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const p={buildings:[house('a',asset)],materials:{},site:{}};const {view,host}=await mount(p,true,'low');let rebuilds=0;host.addEventListener('twinrebuilt',()=>rebuilds++);
 let gesture=false;view.isGestureActive=()=>gesture;
 try{
 if(change==='dispose')view.dispose();
 if(change==='delete')p.buildings[0].openings=[];
 if(change==='model')for(const o of p.buildings[0].openings)o.model='different';
 if(change==='gesture')gesture=true;
 if(change==='preview')view.rebuildLevel('a','L1',{...p,buildings:[{...p.buildings[0],openings:[]}]});
 if(change==='replace')await view.rebuild({...p,buildings:[]});
 rebuilds=0;release();await wait(400);
 assert.equal(rebuilds,0,'stale/disposed/held models never rebuild');
 if(change==='gesture'){gesture=false;await wait(400);assert.equal(rebuilds,1,'gesture release installs the queued models');}
 }finally{view.dispose();}
});
await test('editor_live_patch_transfers_pending_opening_ownership',async()=>{
 const asset='import-invented-patch-'+serial+++'-';
 for(let i=0;i<2;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const p={buildings:[house('a',asset)],materials:{},site:{}};for(const o of p.buildings[0].openings)delete o.model;
 const {view,host}=await mount(p,true,'low');let rebuilds=0;host.addEventListener('twinrebuilt',()=>rebuilds++);
 try{const next=structuredClone(p);next.buildings[0].openings.forEach((o,i)=>{o.model=asset+i;o.width+=.25;});
 view.rebuildLevel('a','L1',next);await view.openingsSettled();assert(view.acceptPlan(next));
 assert.equal(rebuilds,0,'the live opening patch did not rebuild the building');assert(view.groups.levels['a:L1'].parent.userData.pendingOpeningModels);
 release();await wait(700);assert.equal(rebuilds,1);assert(!view.groups.levels['a:L1'].parent.userData.pendingOpeningModels);
 const normal=await mount(structuredClone(next),true,'low');try{assert.deepEqual(snapshot(view),snapshot(normal.view));}finally{normal.view.dispose();}
 }finally{view.dispose();}
});

await test('ready_building_passes_waiting_building',async()=>{
 const base='import-invented-independent-'+serial+++'-';
 for(const id of ['a','b'])for(let i=0;i<2;i++)rememberImport({id:base+id+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const {view}=await mount({buildings:['a','b'].map(id=>house(id,base+id)),materials:{},site:{}},false,'low');
 let calls=0;const rebuild=view.rebuild;view.rebuild=async(...args)=>{calls++;return rebuild(...args);};
 try{
  for(const [url,finish] of [...held])if(url.includes(base+'a0')||url.includes(base+'b')){held.delete(url);finish();}
  await wait(1000);assert.equal(calls,1,'ready b rebuilds while a has an outstanding model');
  let pending=false;view.groups.levels['b:L1'].traverse(o=>pending ||= !!o.userData.pendingImport);assert(!pending);
 }finally{view.dispose();release();}
});
await test('two_buildings_rebuild_serially_and_retain_the_other_building',async()=>{
 const base='import-invented-pair-'+serial+++'-';
 for(const id of ['a','b'])for(let i=0;i<2;i++)rememberImport({id:base+id+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const p={buildings:['a','b'].map(id=>house(id,base+id)),materials:{},site:{}};
 const {view}=await mount(p,false,'low'),rebuild=view.rebuild;let running=0,max=0,calls=0;
 view.rebuild=async(...args)=>{running++;calls++;max=Math.max(max,running);try{return await rebuild(...args);}finally{running--;}};
 try{release();await wait(1000);assert.equal(calls,2);assert.equal(max,1);for(const id of ['a','b']){
  let pending=false;view.groups.levels[id+':L1'].traverse(o=>pending ||= !!o.userData.pendingImport);assert(!pending);
 }}finally{view.dispose();}
});
await test('record_timeout_then_success_and_404_and_five_attempt_bound',async()=>{
 const {loadModel}=await import(file('static/twin/twin_library.js'));
 const originalFetch=globalThis.fetch,oldLoad=GLTFLoader.prototype.loadAsync,pauses=[];
 GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial()))});
 globalThis.setTimeout=(fn,ms,...args)=>{if([1000,2000,4000,8000].includes(ms))pauses.push(ms);return nativeSet(fn,ms===15000?5:[1000,2000,4000,8000].includes(ms)?20:ms,...args);};
 try{for(const mode of ['success','404','bounded']){
  pauses.length=0;let reads=0,late=0,failures=0;const id='invented-record-'+mode;
  const record={id,model:'original.glb',files:{'original.glb':true}};
  globalThis.fetch=async()=>{reads++;if(mode==='404')return {ok:false,status:404};
   if(mode==='bounded'||reads===1){await wait(15);throw new DOMException('invented timeout','TimeoutError');}
   return {ok:true,json:async()=>record};};
  const first=await loadModel(id,{manifest:{}},model=>{late++;model.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});},{onFailure:()=>failures++});
  assert.equal(first,null);for(let i=0;i<100&&!late&&!failures;i++)await wait(30);
  assert.equal(reads,mode==='404'?1:mode==='bounded'?5:2);assert.equal(late,mode==='success'?1:0);
  assert.equal(failures,mode==='success'?0:1);
  assert.deepEqual(pauses,mode==='404'?[]:mode==='bounded'?[1000,2000,4000,8000]:[1000]);
 }}finally{globalThis.fetch=originalFetch;GLTFLoader.prototype.loadAsync=oldLoad;globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);}
});
await test('record_deadline_then_terminal_failure_uses_manifest_or_finishes_once',async()=>{
 const {loadModel,disposeObject}=await import(file('static/twin/twin_library.js'));
 const oldFetch=globalThis.fetch,oldLoad=GLTFLoader.prototype.loadAsync;
 GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial()))});
 globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:[1000,2000,4000,8000].includes(ms)?10:ms,...args);
 try{for(const mode of ['network','404','timeouts','empty']){
  const id='invented-fallback-'+mode;let reads=0,late=0,failures=0;
  globalThis.fetch=async()=>{reads++;await wait(15);
   if(reads===1||mode==='timeouts')throw new DOMException('invented timeout','TimeoutError');
   if(mode==='404')return {ok:false,status:404};throw Error('invented network error');};
  const record={id,model:'original.glb',files:{'original.glb':true},parts:[]};
  const first=await loadModel(id,{manifest:mode==='empty'?{}:{[id]:record}},model=>{late++;disposeObject(model);},{onFailure:()=>failures++});
  assert.equal(first,null);for(let i=0;i<100&&!late&&!failures;i++)await wait(10);
  assert.equal(late,mode==='empty'?0:1,mode+' delivers the known asset after the record deadline');
  assert.equal(failures,mode==='empty'?1:0);assert.equal(reads,mode==='timeouts'?5:2);
  await wait(30);assert.equal(late+failures,1,'exactly one terminal notification');
 }}finally{globalThis.fetch=oldFetch;GLTFLoader.prototype.loadAsync=oldLoad;globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);}
});
for(const mode of ['network','404','timeouts','empty'])await test('record_failure_clears_mounted_opening_pending_'+mode,async()=>{
 const oldFetch=globalThis.fetch,oldLoad=GLTFLoader.prototype.loadAsync;
 const asset='invented-pending-record-'+serial+++'-',manifest={},reads=new Map();let view;
 for(let i=0;i<2;i++){const id=asset+i;manifest[id]={id,model:'original.glb',files:{'original.glb':true},parts:[]};}
 globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:[1000,2000,4000,8000].includes(ms)?10:ms,...args);
 globalThis.fetch=async url=>{
  const id=decodeURIComponent(String(url).split('/').at(-1));if(!id.startsWith(asset))return new Response('',{status:404});
  const count=(reads.get(id)||0)+1;reads.set(id,count);await wait(15);
  if(count===1||mode==='timeouts')throw new DOMException('invented record timeout','TimeoutError');
  if(mode==='404')return {ok:false,status:404};throw Error('invented record error');
 };
 GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial()))});
 try{
  ({view}=await mount({buildings:[house('a',asset)],materials:{},site:{}},false,'low',mode==='empty'?{}:manifest));
  for(let i=0;i<150&&view.groups.levels['a:L1'].parent.userData.pendingOpeningModels;i++)await wait(20);
  assert(!view.groups.levels['a:L1'].parent.userData.pendingOpeningModels,'no permanent Baked trying-again entry');
  assert.equal(snapshot(view).some(o=>o.owners.pendingImport),mode==='empty','known models replace their placeholders');
 }finally{view?.dispose();globalThis.fetch=oldFetch;GLTFLoader.prototype.loadAsync=oldLoad;globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);}
});
for(const order of ['yard-first','model-first'])await test('late_model_preserves_queued_yard_'+order,async()=>{
 const asset='import-invented-yard-'+serial+++'-';for(let i=0;i<2;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const p={buildings:[house('a',asset)],materials:{},site:{}};const {view,host}=await mount(p,false,'low');
 let yards=0;host.addEventListener('twinyardrebuilt',()=>yards++);
 const next={...p,site:{inventedYardRevision:1}};
 try{
  globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms===0?700:ms,...args);
  if(order==='model-first')release();
  await view.rebuild(next,{yardLater:true});assert(view.yardSettling);
  if(order==='yard-first')release();
  await wait(2200);assert.equal(yards,1,'the deferred yard is adopted');assert.equal(view.yardSettling,false);
  assert.equal(view.plan,next);assert(!snapshot(view).some(o=>o.owners.pendingImport));
 }finally{globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);view.dispose();}
});
for(const order of ['edit-first','model-first','opening-wait','during-rebuild'])await test('late_model_and_inside_wall_'+order,async()=>{
 const asset='import-invented-settle-'+serial+++'-';for(let i=0;i<2;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const p={buildings:[house('a',asset)],materials:{},site:{}};const {view}=await mount(p,true,'low');
 const next=structuredClone(p);next.buildings[0].walls.push({id:'inside',level:'L1',from:[6,0],to:[6,12],height:8,thickness:.5,exterior:false,state:'settled'});
 const rebuild=view.rebuild;let edit,started,unblock;
 try{
  if(order==='during-rebuild'){
   const ready=new Promise(r=>started=r),gate=new Promise(r=>unblock=r);
   view.rebuild=async(...args)=>{started();await gate;return rebuild(...args);};release();await ready;
   edit=view.settle(next);unblock();
  }else{
   // Structural and exposure work yield, while the quiet-period timer is due.
   globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms===0?400:ms,...args);
   if(order==='opening-wait'){
    const preview=structuredClone(p);preview.buildings[0].openings[0].width+=.25;
    next.buildings[0].openings[0].width+=.25;
    view.rebuildLevel('a','L1',preview);edit=view.settle(next);release();
   }
   else if(order==='model-first'){release();await wait(140);edit=view.settle(next);}
   else{edit=view.settle(next);release();}
  }
  const result=await edit;assert.notEqual(result.path,'superseded','the accepted wall edit wins');
  await wait(1800);assert.equal(view.plan,next);assert(view.plan.buildings[0].walls.some(w=>w.id==='inside'));
  const normal=await mount(structuredClone(next),true,'low');try{assert.deepEqual(snapshot(view),snapshot(normal.view),'both inside wall and models match a cold build');}finally{normal.view.dispose();}
 }finally{unblock?.();globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);view.dispose();}
});
await test('late_rebuild_failures_retry_twice_then_clear_pending',async()=>{
 const asset='import-invented-failed-rebuild-'+serial+++'-';for(let i=0;i<2;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const {view}=await mount({buildings:[house('a',asset)],materials:{},site:{}},false,'low');let calls=0;
 view.rebuild=async()=>{calls++;throw Error('invented rebuild failure');};
 try{release();await wait(2400);assert.equal(calls,3);assert(!view.groups.levels['a:L1'].parent.userData.pendingOpeningModels);await wait(500);assert.equal(calls,3);}
 finally{view.dispose();}
});
await test('failure_callback_cannot_delete_a_new_pending_owner',async()=>{
 const {buildTwin}=await import(file('static/twin/twin_generator.js'));
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const asset='import-invented-owner-'+serial+++'-';rememberImport({id:asset+'0',model:'original.glb',files:{'original.glb':true},parts:[]});
 const p={buildings:[house('a',asset)],materials:{},site:{}};p.buildings[0].openings.length=1;
 const oldLoad=GLTFLoader.prototype.loadAsync;let reject;
 GLTFLoader.prototype.loadAsync=()=>new Promise((_,fail)=>reject=fail);
 const twin=buildTwin(p,{materials:{},manifest:{}},'low',{viewing:true});
 try{
  await twin.ready;const model=twin.buildings.get('a').model,[key,pending]=[...model.pendingOpenings][0];
  const replacement={...pending,controller:new AbortController()};model.pendingOpenings.set(key,replacement);
  reject(Error('invented old-owner failure'));await wait(60);
  assert.equal(model.pendingOpenings.get(key),replacement,'an old failure cannot clear its replacement');
 }finally{GLTFLoader.prototype.loadAsync=oldLoad;disposeObject(twin.root);}
});
await test('late_original_still_aligns_a_level_without_an_embedded_anchor',async()=>{
 const {loadModel,disposeObject}=await import(file('static/twin/twin_library.js'));
 const oldLoad=GLTFLoader.prototype.loadAsync;let finish,late;
 const id='import-invented-late-origin';rememberImport({id,model:'original.glb',files:{'original.glb':true,'lod2.glb':true},lods:[{name:'lod2.glb',revision:1}],parts:[]});
 const result=x=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry().translate(x,0,0),new T.MeshStandardMaterial()))});
 GLTFLoader.prototype.loadAsync=url=>String(url).includes('lod2.glb')?Promise.resolve(result(20)):new Promise(resolve=>finish=()=>resolve(result(5)));
 try{assert.equal(await loadModel(id,{manifest:{}},model=>late=model,{tier:'low'}),null);
 for(let i=0;i<80&&!finish;i++)await wait(25);
 assert(!late);assert(finish);finish();for(let i=0;i<80&&!late;i++)await wait(25);
 assert(late);assert.equal(late.userData.modelOffset[0],5,'the original defines the copy origin even after its deadline');
 }finally{GLTFLoader.prototype.loadAsync=oldLoad;if(late)disposeObject(late);}
});
await test('slow_collada_texture_keeps_its_parsed_receiver_and_late_image_source',async()=>{
 const {ColladaLoader}=await import('three/addons/loaders/ColladaLoader.js');
 const {loadModel,disposeObject}=await import(file('static/twin/twin_library.js'));
 const oldLoad=ColladaLoader.prototype.loadAsync,oldNow=Date.now;let offset=0,late;
 const texture=new T.Texture(),id='import-invented-slow-collada';
 rememberImport({id,model:'original.dae',files:{'original.dae':true},parts:[]});
 ColladaLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial({map:texture})))});
 Date.now=()=>oldNow()+offset;
 try{assert.equal(await loadModel(id,{manifest:{}},model=>late=model,{editor:true}),null);
 offset=20000;for(let i=0;i<40&&!late;i++)await wait(25);
 assert(late,'the parsed geometry survives the included-texture deadline');
 const image={width:2,height:2};texture.image=image;texture.needsUpdate=true;
 let seen=false;late.traverse(o=>{if(o.isMesh){assert.equal(o.material.map.image,image);seen=true;}});assert(seen);
 }finally{Date.now=oldNow;ColladaLoader.prototype.loadAsync=oldLoad;if(late)disposeObject(late);}
});
await test('fallback_record_heals_mounted_openings_without_reload',async()=>{
 const oldFetch=globalThis.fetch,oldLoad=GLTFLoader.prototype.loadAsync,asset='invented-mounted-refresh-',manifest={},reads=new Map();
 for(let i=0;i<2;i++)manifest[asset+i]={id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]};
 globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms===30000?350:ms,...args);
 globalThis.fetch=async url=>{const match=String(url).match(/api\/house\/models\/([^/?]+)/);if(!match)return {ok:false,status:404};const id=decodeURIComponent(match[1]);const count=(reads.get(id)||0)+1;reads.set(id,count);if(count===1)throw Error('invented offline');return {ok:true,json:async()=>({...manifest[id],fix:{turn:90,scale:1.2}})};};
 GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(1,2,.1),new T.MeshStandardMaterial()))});
 let view;
 try{
  const p={buildings:[house('a',asset)],materials:{},site:{}};const mounted=await mount(p,true,'low',manifest);view=mounted.view;let rebuilds=0;mounted.host.addEventListener('twinrebuilt',()=>rebuilds++);
  await wait(1100);assert.equal(rebuilds,1,'one ordinary late rebuild installs both real records');
  assert(!view.groups.levels['a:L1'].parent.userData.pendingOpeningModels);
  const normal=await mount(structuredClone(p),true,'low',manifest);try{assert.deepEqual(snapshot(view),snapshot(normal.view));}finally{normal.view.dispose();}
 }finally{view?.dispose();globalThis.fetch=oldFetch;GLTFLoader.prototype.loadAsync=oldLoad;globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);}
});
await test('settle_interrupts_late_rebuild_waiting_for_failed_model',async()=>{
 const oldLoad=GLTFLoader.prototype.loadAsync;let first=true,releaseGood,started;
 const entered=new Promise(resolve=>started=resolve),asset='import-invented-interrupt-';
 for(let i=0;i<2;i++)rememberImport({id:asset+i,model:'original.glb',files:{'original.glb':true},parts:[]});
 const mesh=()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial()))});
 GLTFLoader.prototype.loadAsync=url=>String(url).includes(asset+'0')?new Promise(resolve=>releaseGood=()=>resolve(mesh())):first?Promise.reject(Error('invented failure')):(started(),new Promise(()=>{}));
 const p={buildings:[house('a',asset)],materials:{},site:{}};let view;
 try{
  ({view}=await mount(p,true,'low'));first=false;
  globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?1500:ms,...args);
  releaseGood();await entered;
  const next=structuredClone(p);next.buildings[0].walls[1].height=9;
  const began=Date.now();const edited=view.settle(next);
  // The edit may itself need that unavailable model; remove it from its plan.
  next.buildings[0].openings=next.buildings[0].openings.filter(o=>o.model!==asset+'1');
  await edited;assert(Date.now()-began<1000,'edit does not wait for the late rebuild model deadline');
 }finally{view?.dispose();GLTFLoader.prototype.loadAsync=oldLoad;globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);}
});
for(const mode of ['changed','same','failed','disposed'])await test('fallback_record_background_'+mode,async()=>{
 const {loadModel,disposeObject}=await import(file('static/twin/twin_library.js'));
 const oldFetch=globalThis.fetch,oldLoad=GLTFLoader.prototype.loadAsync,controller=new AbortController();
 const id='invented-background-'+mode,record={id,model:'original.glb',files:{'original.glb':true},parts:[]};
 let reads=0,late=0;const pauses=[];
 globalThis.setTimeout=(fn,ms,...args)=>{if([30000,60000,120000].includes(ms)){pauses.push(ms);return nativeSet(fn,50,...args);}return nativeSet(fn,ms===15000?5:ms,...args);};
 globalThis.fetch=async url=>{if(!String(url?.url||url).includes(id))throw Error('another case');reads++;if(reads===1||mode==='failed')throw Error('invented offline');return {ok:true,json:async()=>({...record,...(mode==='changed'?{fix:{turn:90}}:{})})};};
 GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(),new T.MeshStandardMaterial()))});
 try{
  const model=await loadModel(id,{manifest:{[id]:record}},m=>{late++;disposeObject(m);},{signal:controller.signal});
  assert(model);disposeObject(model);if(mode==='disposed')controller.abort();
  await wait(250);
  assert.equal(reads,mode==='disposed'?1:mode==='failed'?4:2);
  assert.equal(late,mode==='changed'?1:0);
  assert.deepEqual(pauses,mode==='failed'?[30000,60000,120000]:[30000]);
 }finally{controller.abort();globalThis.fetch=oldFetch;GLTFLoader.prototype.loadAsync=oldLoad;globalThis.setTimeout=(fn,ms,...args)=>nativeSet(fn,ms===15000?5:ms,...args);}
});
finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(output)
    sys.exit(code)
