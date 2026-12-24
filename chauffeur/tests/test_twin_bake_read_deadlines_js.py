"""An entirely stalled manifest or page cannot strand a mounted viewer."""
import sys
import json
import test_twin_bake_runtime_js as runtime
from test_twin_bake_tier_key_js import fixture


DRIVER = runtime.RUNTIME_SETUP + r"""
const desk=await context('high',null,[k1],{poll:0});
let key, server;
try {
 await until(()=>desk.controller.state().settled,'seed a stored lamp');
 assert.equal(desk.controller.fresh().length,1);
 key=desk.controller.state().key;server=desk.server;
}finally{desk.controller.stop();}

await check('a viewer waits for refused plant revisions and adopts the stored bake after sign-in',async()=>{
 const {watchPlantMixes}=await import(file('static/twin/plant_mix_watch.js'));
 const view={async refreshPlants(){}};
 let denied=true, manifestReads=0, viewer;
 const watcher=watchPlantMixes(view,{stream:false,api:async()=>denied?new Response(null,{status:401}):Response.json({revision:1,mixes:{}})});
 try {
  await watcher.ready;
  viewer=await context('high',server,[k1],{mode:'readonly',parent:true,poll:0,view,
   api(path,init,next){if(path===`api/house/bakes/${key}`)manifestReads++;return next(path,init);}});
  await viewer.controller.refresh();
  assert.equal(manifestReads,0,'unknown plant revisions do not produce a manifest lookup');
  denied=false;await watcher.check();
  await until(()=>viewer.controller.isFresh(k1.device),'viewer adopts the stored lamp after sign-in');
  assert.ok(manifestReads>0);
 }finally{watcher.stop();viewer?.controller.stop();}
});

await check('Low and Medium adopt a Max bake of the detailed runs',async()=>{
 const plan=structuredClone(TIER_PLAN);
 plan.site={};plan.effect_fixtures=[];
 const lamp={device:'vanity-lamp',building:'b',level:'L1',room:'r',at:[9,5,6]};
 const publishedView=()=>({lighting:'abc123abc123abc1',materialManifest:job.kit.manifest,kitMaterials:job.kit.materials});
 const max=await context('max',null,[lamp],{plan,viewing:true,poll:0,view:publishedView()});
 try{
  await until(()=>max.controller.state().settled,'Max stores the detailed-run bake');
  const key=max.controller.state().key;
  assert.ok(max.server.manifests.get(key)?.lights[lamp.device]);
  for(const tier of ['low','medium']){
   const viewer=await context(tier,max.server,[lamp],{plan,viewing:true,mode:'readonly',parent:true,poll:0,view:publishedView()});
   try{
    await until(()=>viewer.controller.state().key,tier+' found its atlas');
    assert.equal(viewer.controller.state().key,key);
    await until(()=>viewer.controller.isFresh(lamp.device),tier+' adopts the Max lamp');
   }finally{viewer.controller.stop();}
  }
 }finally{max.controller.stop();}
});

for(const [watchPath,exported,field,route,entries] of [
 ['plant_watch.js','watchPlantSpecies','plantSpeciesLoaded','plants','species'],
 ['plant_mix_watch.js','watchPlantMixes','plantMixesLoaded','plant-mixes','mixes']
]) await check(`${route} recovers from a refused read`,async()=>{
 const watch=(await import(file('static/twin/'+watchPath)))[exported];
 let status=200,refreshes=0,reads=0;
 const view={async refreshPlants(){refreshes++;}};
 const watcher=watch(view,{stream:false,api:async()=>{
  reads++;
  return status===200?Response.json({revision:1,[entries]:{probe:{id:'probe',revision:1}}}):new Response(null,{status});
 }});
 try{
  await watcher.ready;assert.equal(view[field],true);
  status=route==='plants'?401:403;await watcher.check();
  assert.equal(view[field],false,'refused catalogue is cleared on sign-out');
  status=200;window.dispatchEvent(new Event('focus'));
  await until(()=>reads===3&&view[field], 'focus restores the catalogue');
  assert.equal(refreshes,2,'yard refreshes after clearing and restoring');
 }finally{watcher.stop();}
});

for(const target of ['live','models','atlas','manifest','page','streaming page','streaming atlas']) await check(target,async()=>{
 const nativeSet=setTimeout,nativeClear=clearTimeout, tasks=new Map();
 const nativeFetch=globalThis.fetch,nativeDB=globalThis.indexedDB;
 let now=0,reads=0,signal,stream,saved;
 globalThis.setTimeout=(fn,ms,...args)=>{
  if(![30000,60000,111].includes(ms))return nativeSet(fn,ms,...args);
  const token={};tasks.set(token,{at:now+ms,delay:ms,fn:()=>fn(...args)});return token;
 };
 globalThis.clearTimeout=token=>{if(!tasks.delete(token))nativeClear(token);};
 const advance=async ms=>{
  now+=ms;
  for(const [token,task] of tasks)if(task.at<=now){tasks.delete(token);task.fn();}
  await sleep(20);
 };
 let viewer;
 try {
  if(target.includes('atlas')){
   globalThis.indexedDB=fakeIndexedDB();
   globalThis.fetch=async(url,init)=>{
    if(!String(url).includes('api/house/atlases/')||init?.method)return new Response(null,{status:404});
    if(++reads!==1)return new Response(null,{status:404});
    signal=init?.signal;
    if(target==='streaming atlas')return new Response(new ReadableStream({start(controller){stream=controller;}}));
    return new Promise(()=>{});
   };
  }
  viewer=await context('high',server,[k1],{mode:'readonly',parent:true,poll:111,
   async api(path,init,next){
    const watched=target==='live'?path==='api/house/live':target==='models'?path==='api/house/models':
     target==='manifest'?path===`api/house/bakes/${key}`:
     target.includes('page')&&path.startsWith(`api/house/bakes/${key}/`)&&path.endsWith('.png');
    if(!watched||++reads!==1)return next(path,init);
    signal=init?.signal;
    if(target==='streaming page'){
     const response=await next(path,init);saved=new Uint8Array(await response.arrayBuffer());
     return new Response(new ReadableStream({start(controller){stream=controller;}}),{headers:response.headers});
    }
    return new Promise(()=>{});
   }});
  await until(()=>reads>0,'read is pending');
  assert.ok(signal,'viewer passes an abort signal to '+target);
  if(target.startsWith('streaming')){
   await until(()=>stream,'stream opened');
   for(let i=0;i<3;i++){
    await advance(45000);assert.equal(signal.aborted,false);
    stream.enqueue(saved?.subarray(i,i+1) ?? new Uint8Array([0]));await advance(0);
   }
   if(saved)stream.enqueue(saved.subarray(3));stream.close();
  }else{
   const deadline=['atlas','page'].includes(target)?60000:30000;
   await advance(deadline-1);assert.equal(signal.aborted,false);
   await advance(1);assert.equal(signal.aborted,true);
   assert.equal(viewer.controller.status().state,'offline');assert.equal(viewer.controller.state().error,null);
   await until(()=>[...tasks.values()].some(task=>task.delay===111),'normal poll is scheduled');
   await advance(111);await until(()=>reads>1,'normal poll retries');
  }
  await until(()=>viewer.controller.isFresh(k1.device),'viewer adopts the stored lamp');
 }finally{viewer?.controller.stop();globalThis.setTimeout=nativeSet;globalThis.clearTimeout=nativeClear;
  globalThis.fetch=nativeFetch;globalThis.indexedDB=nativeDB;}
});
await check('page refresh reports baked lighting while pages are already on screen',async()=>{
 let release;
 const renderState={baked:()=>true,found(){},fallback(){},pending:()=>false,arrived(){}};
 const viewer=await context('high',server,[k1],{mode:'readonly',parent:true,poll:0,view:{bakedLighting:renderState},
  async api(path,init,next){
   if(path.endsWith('.png'))await new Promise(resolve=>{release=resolve;});
   return next(path,init);
  }});
 try{
  await until(()=>release,'a page refresh is in progress');
  assert.notEqual(viewer.controller.status().step,'pages');
 }finally{release?.();viewer.controller.stop();}
});
console.log(`${passed}/${ran} passed`);process.exit(passed===ran?0:1);
""".replace('TIER_PLAN', json.dumps(fixture(tier_details=True, alpha_details=True)))

if __name__ == '__main__':
    runtime.DRIVER = DRIVER
    sys.exit(runtime.run())
