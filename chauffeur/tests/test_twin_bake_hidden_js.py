"""Hidden-tab scheduling and interrupted bake regressions through production modules."""
import sys
import test_twin_bake_fix1_js as F

R = F.R
DRIVER = F.DRIVER[:F.DRIVER.index("await check(")]
# Unlike the existing synchronous timer tests, exercise the real timer worker.
DRIVER = DRIVER.replace("if (String(url).includes('bake_clock_worker')) throw new Error('use timer fallback');", "")
DRIVER += r"""
await check('clock_without_worker_or_failed_constructor',async()=>{
 const saved=globalThis.Worker;
 try{
  for(const Worker of [undefined,class {constructor(){throw new Error('blocked');}}]){
   globalThis.Worker=Worker;
   const clock=await import(file('static/twin/bake/bake_clock.js')+'?fallback='+String(Worker));
   await clock.sleep(1);await clock.yieldTask();
   let ticks=0;const stop=clock.every(2,()=>ticks++);
   await sleep(20);stop();const count=ticks;await sleep(10);
   assert.ok(count>0);assert.equal(ticks,count,'stop cancels the fallback interval');
  }
 }finally{globalThis.Worker=saved;}
});
await check('clock_routes_timers_through_one_lazy_module_worker',async()=>{
 const saved=globalThis.Worker,workers=[];
 class ClockWorker{
  constructor(url,options){assert.match(String(url),/bake_clock_worker.js/);assert.equal(options.type,'module');this.messages=[];workers.push(this);}
  postMessage(data){this.messages.push(data);}
  tick(id){this.onmessage({data:{id}});}
 }
 globalThis.Worker=ClockWorker;
 try{
  const clock=await import(file('static/twin/bake/bake_clock.js')+'?worker');
  assert.equal(workers.length,0,'lazy creation');
  let slept=false,ticks=0;const pending=clock.sleep(123).then(()=>slept=true);
  const stop=clock.every(456,()=>ticks++),w=workers[0];
  assert.equal(workers.length,1);assert.equal(slept,false);
  const [one,repeat]=w.messages;
  assert.equal(one.ms,123);assert.equal(repeat.ms,456);assert.notEqual(one.id,repeat.id);
  w.tick(one.id);await pending;w.tick(repeat.id);w.tick(repeat.id);assert.equal(ticks,2);
  stop();assert.equal(w.messages.at(-1).id,repeat.id);
  w.tick(repeat.id);assert.equal(ticks,2,'late tick after stop is ignored');
  await clock.yieldTask();assert.equal(w.messages.length,3,'yield uses MessageChannel');
 }finally{globalThis.Worker=saved;}
});
await check('lease_worker_heartbeat_and_overdue_checkpoint',async()=>{
 // The runtime fake Worker executes the real timer worker module in its scope.
 const nativeSet=setInterval,nativeClear=clearInterval,now=Date.now;
 let tick,stopped=0,clock=0,count=0,status=200,held=true,holder='desk';
 globalThis.setInterval=(fn,ms)=>{assert.equal(ms,20000);tick=fn;return {};};
 globalThis.clearInterval=()=>stopped++;Date.now=()=>clock;
 const api=async(path,init)=>{
  if(JSON.parse(init.body).action==='release')return new Response('{}');
  count++;
  return new Response(status===200?JSON.stringify({held,owner:holder}):'',{status});
 };
 try{
  for(const failure of [null,409,401,'other','owner']){
   clock=count=0;status=200;held=true;holder='desk';tick=null;
   const run=withBakeLease(api,'key','desk',()=>true,async checkpoint=>{
    await until(()=>!!tick,'worker interval registered');
    assert.ok(WORKERS.some(w=>w.url.includes('bake_clock_worker.js')),'heartbeat uses worker-backed every');
    tick();await sleep(10);await checkpoint();assert.equal(count,2,'heartbeat renewed');
    clock=45000;
    if(typeof failure==='number')status=failure;
    if(failure==='other')held=false;
    if(failure==='owner')holder='another';
    await checkpoint();assert.equal(count,3,'overdue checkpoint re-acquired');return 'finished';
   });
   if(failure)await assert.rejects(run,failure===401?/HTTP 401/:/Lost the bake lease/);
   else assert.equal(await run,'finished');
  }
  await sleep(10);assert.equal(stopped,5,'every heartbeat stopped in finally');
 }finally{globalThis.setInterval=nativeSet;globalThis.clearInterval=nativeClear;Date.now=now;}
});
await check('hidden_runtime_finishes_without_frame_or_idle_callbacks',async()=>{
 const frame=globalThis.requestAnimationFrame,idle=globalThis.requestIdleCallback;
 let desk;document.hidden=true;delete globalThis.requestAnimationFrame;delete globalThis.requestIdleCallback;
 try{
  desk=await context('high',null,null,{poll:0,host:new Node('div')});
  await until(()=>desk.controller.state().done===4&&!desk.controller.state().baking,'every hidden light finished');
  assert.deepEqual(desk.controller.state().baked,['k1','k2','h1','c1']);
  assert.equal(desk.controller.state().error,null);
 }finally{desk?.controller.stop();document.hidden=false;globalThis.requestAnimationFrame=frame;globalThis.requestIdleCallback=idle;}
});
await check('cancel_then_new_baker_skips_finished_light',async()=>{
 const ctx=await setup(),server=fakeServer({leaseRequired:true}),list=[k1,k2,h1,c1];
 let active='k1';const counts={},render=ctx.renderer.render;
 ctx.renderer.render=function(...args){counts[active]=(counts[active]||0)+1;return render.apply(this,args);};
 const first=makeBaker(ctx,server,list,{owner:'first'});
 assert.equal(await first.bakeNext(),'k1');first.cancel();
 const renders=ctx.renderer.log.renders;
 const finishedRenders=counts.k1;assert.ok(finishedRenders>0);
 assert.equal(await first.bakeNext(),null);assert.equal(ctx.renderer.log.renders,renders);
 const saved=structuredClone(server.manifests.get(ctx.atlas.key).lights.k1),rendered=[];
 const codecCount={...codec,encode:async job=>{rendered.push(job);return codec.encode(job);}};
 const next=makeBaker(ctx,server,list,{owner:'next',codec:codecCount});
 assert.deepEqual(await next.staleLights(),['k2','h1','c1']);
 const ids=[];
 for(const id of ['k2','h1','c1']){active=id;ids.push(await next.bakeNext());assert.ok(counts[id]>0);}
 assert.deepEqual(ids,['k2','h1','c1']);assert.equal(await next.bakeNext(),null);
 assert.equal(counts.k1,finishedRenders,'restart adds no renders for the finished light');
 assert.ok(rendered.length>0,'remaining lights rendered and uploaded');
 assert.deepEqual(server.manifests.get(ctx.atlas.key).lights.k1,saved,'finished light receipt unchanged');
 assert.deepEqual(await next.staleLights(),[]);
});
console.log(`${passed}/${ran} passed`);process.exit(passed===ran?0:1);
"""

if __name__ == '__main__':
    R.DRIVER = DRIVER
    sys.exit(R.run())
