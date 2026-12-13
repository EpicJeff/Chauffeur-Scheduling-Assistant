"""Hidden-tab scheduling and interrupted bake regressions through production modules."""
import sys
import test_twin_bake_fix1_js as F

R = F.R
DRIVER = F.DRIVER[:F.DRIVER.index("await check(")]
# Unlike the existing synchronous timer tests, exercise the real timer worker.
DRIVER = DRIVER.replace("if (String(url).includes('bake_clock_worker')) throw new Error('use timer fallback');", "")
DRIVER += R.DRIVER[R.DRIVER.index("async function retryClock"):R.DRIVER.index("const outputOf =")]
DRIVER += r"""
await check('clock_recovers_from_worker_errors_and_silent_load',async()=>{
 const saved={Worker,setTimeout,clearTimeout,setInterval,clearInterval},warn=console.warn;
 try{
  for(const mode of ['error','messageerror','silent','constructor','sleep post','every post']){
   const warnings=[];console.warn=(...args)=>warnings.push(args);
   let worker,constructed=0,now=0,next=0;const timers=new Map();
   globalThis.setTimeout=(fn,ms)=>{const id=++next;timers.set(id,{fn,ms,at:now+ms});return id;};
   globalThis.setInterval=(fn,ms)=>{const id=++next;timers.set(id,{fn,ms,at:now+ms,repeat:true});return id;};
   globalThis.clearTimeout=globalThis.clearInterval=id=>timers.delete(id);
   const advance=async ms=>{const end=now+ms;for(;;){
    const due=[...timers].filter(([,t])=>t.at<=end).sort((a,b)=>a[1].at-b[1].at)[0];if(!due)break;
    const [id,t]=due;now=t.at;if(t.repeat)t.at+=t.ms;else timers.delete(id);t.fn();await Promise.resolve();
   }now=end;await Promise.resolve();};
   globalThis.Worker=class {
    constructor(){constructed++;worker=this;if(mode==='constructor')throw new Error('blocked');}
    postMessage(data){if(mode===data.kind+' post')throw new Error('post failed');}
    terminate(){}
   };
   const clock=await import(file('static/twin/bake/bake_clock.js')+'?failure='+mode);
   let slept=false,ticks=0;const pending=clock.sleep(10).then(()=>slept=true),stop=clock.every(20,()=>ticks++);
   if(mode==='silent'){
    await advance(1999);assert.equal(slept,false);assert.equal(ticks,0);
    await advance(1);
   }else if(['error','messageerror'].includes(mode)){
    const fail=worker[mode==='error'?'onerror':'onmessageerror'];assert.equal(typeof fail,'function');fail();
   }
   await advance(10);await pending;assert.equal(slept,true);
   await advance(50);assert.equal(ticks,3);stop();await advance(100);assert.equal(ticks,3,'stop cancels re-armed native timer');
   let later=false;const p=clock.sleep(5).then(()=>later=true);await advance(5);await p;
   assert.ok(later);assert.equal(constructed,1,'failed workers are never retried');assert.equal(timers.size,0);
   if(worker.onerror){worker.onerror();worker.onmessageerror();}
   assert.deepEqual(warnings,[['Bake timers fell back to the page clock:',
    mode==='silent'?'no ready':mode.endsWith(' post')?'post failed':mode==='constructor'?'error':mode]],'one diagnostic per fallback');
  }
 }finally{Object.assign(globalThis,saved);console.warn=warn;}
});
await check('overdue_lease_continuity_and_failure_backoff',async()=>{
 const saved={setInterval,clearInterval},now=Date.now;let tick,clock,count,mode,writes;
 globalThis.setInterval=fn=>{tick=fn;return {};};globalThis.clearInterval=()=>{};Date.now=()=>clock;
 const api=async(path,init)=>{
  assert.ok(init.signal instanceof AbortSignal,'lease requests have a timeout signal');
  if(JSON.parse(init.body).action==='release')return new Response('{}');
  if(++count===1)return new Response('{"held":true,"continued":false}');
  if(mode==='offline')throw new TypeError('offline');
  if(mode==='timeout')throw new DOMException('Timed out','TimeoutError');
  return new Response(JSON.stringify({held:true,...(mode==='legacy'?{}:{continued:mode==='continued'})}));
 };
 try{
  for(mode of ['continued','fresh','legacy','offline','timeout']){
   clock=count=writes=0;
   const run=withBakeLease(api,'key','desk',()=>true,async checkpoint=>{
    clock=65000;await checkpoint();writes++;return 'done';
   });
   if(mode==='continued'){assert.equal(await run,'done');assert.equal(writes,1);}
   else{await assert.rejects(run,e=>e.status===409&&e.lapsed===true);assert.equal(writes,0);}
   await sleep(10); // drain this fake worker's interval registration and stop messages
  }
  // An older server can only extend a timely heartbeat, never prove an overdue lease.
  clock=count=0;mode='legacy';tick=null;
  assert.equal(await withBakeLease(api,'key','desk',()=>true,async checkpoint=>{
   await until(()=>!!tick,'legacy heartbeat registered');clock=20000;tick();await sleep(10);await checkpoint();return 'done';
  }),'done');
  await sleep(10);clock=count=0;
  await assert.rejects(withBakeLease(api,'key','desk',()=>true,async checkpoint=>{
   clock=45000;await checkpoint();
  }),e=>e.lapsed===true);
  await sleep(10);
  // A fresh heartbeat grant also aborts the current step, before a checkpoint writes.
  clock=count=writes=0;mode='fresh';tick=null;
  await assert.rejects(withBakeLease(api,'key','desk',()=>true,async checkpoint=>{
   await until(()=>!!tick,'worker heartbeat registered');
   clock=20000;tick();await sleep(10);await checkpoint();writes++;
  }),e=>e.lapsed===true);assert.equal(writes,0);
  clock=count=0;mode='offline';
  await assert.rejects(withBakeLease(api,'key','desk',()=>true,async checkpoint=>{
   for(clock=40000;clock<50000;clock+=100)await checkpoint();
   assert.ok(count<=5,'fast-failing checkpoints use bounded requests: '+count);
   clock=50000;await checkpoint();
  }),e=>e.lapsed===true);
 }finally{Object.assign(globalThis,saved);Date.now=now;}
});
await check('hidden_readback_is_synchronous_visible_readback_is_async',async()=>{
 for(const hidden of [true,false]){
  const ctx=await setup(),server=fakeServer({leaseRequired:true});let sync=0,async=0;
  const read=ctx.renderer.readRenderTargetPixels,readAsync=ctx.renderer.readRenderTargetPixelsAsync;
  ctx.renderer.readRenderTargetPixels=(...args)=>{sync++;return read(...args);};
  ctx.renderer.readRenderTargetPixelsAsync=(...args)=>{async++;assert.equal(document.hidden,false);return readAsync(...args);};
  document.hidden=hidden;
  try{assert.equal(await makeBaker(ctx,server,[k1]).bakeNext(),'k1');
   if(hidden){assert.ok(sync>0);assert.equal(async,0);}else assert.ok(async>0);
  }finally{document.hidden=false;}
 }
});
await check('lapsed_runtime_retries_fresh_and_keeps_other_desks_receipt',async()=>retryClock(async advance=>{
 const ctx=await setup(),server=fakeServer({leaseRequired:true});let intervened=false,saved,guard=false,freshRead=false;
 document.hidden=true;let desk;
 try{
  desk=await context('high',server,null,{poll:0,host:new Node('div'),api:async(path,init,next)=>{
   const method=init?.method||'GET',manifest=/\/bakes\/[a-f0-9]+$/.test(path);
   if(guard&&manifest&&method==='GET')freshRead=true;
   if(guard&&['PUT','POST'].includes(method)&&!path.endsWith('/lease'))assert.ok(freshRead,'no stale write before a fresh manifest read');
   const response=await next(path,init);
   if(!intervened&&manifest&&method==='GET'&&server.lease.holder){
    intervened=true;await advance(65000);server.lease.holder=null; // A froze beyond server expiry
    const other=makeBaker(ctx,server,[k1,k2,h1,c1],{owner:'desk-b'});
    assert.equal(await other.bakeNext(),'k1');saved=structuredClone(server.manifests.get(ctx.atlas.key).lights.k1);guard=true;
   }
   return response;
  }});
  await until(()=>!!desk.controller.state().error&&!desk.controller.state().baking,'lease lapse becomes retryable failure',120000);
  assert.ok(intervened);assert.equal(desk.controller.state().paused,false);assert.equal(desk.controller.state().retryAttempts,0);
  assert.match(outputOf(desk).textContent,/^Lighting bake paused while this tab was asleep; resuming\./);assert.ok(desk.controller.state().retryAt);
  assert.ok(WORKERS.some(w=>w.url.includes('bake_clock_worker')&&w.posted.some(p=>p.data.kind==='sleep'&&p.data.ms===1000)),
    'retry countdown sleeps through the timer worker');
  assert.equal(freshRead,false,'failed step did not silently reread and continue');
  await advance(5000);await until(()=>desk.controller.state().done===4&&!desk.controller.state().baking,'fresh retry completes');
  assert.ok(freshRead);assert.equal(desk.controller.state().error,null);
  assert.deepEqual(server.manifests.get(ctx.atlas.key).lights.k1,saved,'other desk receipt survives');
  assert.deepEqual(desk.controller.state().baked,['k2','h1','c1']);
 }finally{desk?.controller.stop();document.hidden=false;}
}));
await check('more_than_eight_lapses_with_finished_lights_complete_automatically',async()=>retryClock(async advance=>{
 const server=fakeServer({leaseRequired:true}),list=Array.from({length:10},(_,i)=>light('lapse'+i,job.kitchen,[6+i,6,9.8]));
 let lapses=0,lastDone=-1,desk;
 try{
  desk=await context('high',server,list,{poll:0,host:new Node('div'),api:(path,init,next)=>{
   const done=Object.keys([...server.manifests.values()][0]?.lights||{}).length;
   if(path.endsWith('/lease')&&JSON.parse(init.body).action==='acquire'&&done!==lastDone){
    lastDone=done;lapses++;throw Object.assign(new Error('lease lapsed'),{status:409,lapsed:true});
   }
   return next(path,init);
  }});
  for(let n=1;n<=10;n++){
   await until(()=>lapses===n&&!desk.controller.state().baking&&desk.controller.state().retryAt!==null,'lapse '+n);
   const state=desk.controller.state();assert.equal(state.done,n-1);assert.equal(state.paused,false);assert.equal(state.retryAttempts,0);
   assert.match(outputOf(desk).textContent,/^Lighting bake paused while this tab was asleep; resuming\./);
   assert.doesNotMatch(outputOf(desk).textContent,/Could not bake lighting|Press Resume/);
   await advance(5000);
  }
  await until(()=>desk.controller.state().done===10&&!desk.controller.state().baking,'all ten lights finish');
  assert.equal(desk.controller.state().retryAt,null);assert.equal(desk.controller.state().paused,false);
  assert.equal(desk.controller.state().error,null);assert.deepEqual(desk.controller.state().baked,list.map(l=>l.device));
 }finally{desk?.controller.stop();}
}));
await check('lapse_preserves_budget_and_progress_resets_it',async()=>retryClock(async advance=>{
 const server=fakeServer({leaseRequired:true});let acquisitions=0,desk;
 try{
  desk=await context('high',server,null,{poll:0,host:new Node('div'),api:(path,init,next)=>{
   if(path.endsWith('/lease')&&JSON.parse(init.body).action==='acquire'){
    acquisitions++;
    if(acquisitions<=2||acquisitions===5)throw new Error('offline');
    // Even an anomalous 401 on a lapse must not become an auth pause.
    if(acquisitions===3)throw Object.assign(new Error('lease lapsed'),{status:401,lapsed:true});
   }
   return next(path,init);
  }});
  for(const attempt of [1,2]){
   await until(()=>!desk.controller.state().baking&&desk.controller.state().retryAttempts===attempt,'ordinary failure '+attempt);
   await advance(attempt===1?5000:15000);
  }
  await until(()=>!desk.controller.state().baking&&acquisitions===3,'lapse with an existing budget');
  assert.equal(desk.controller.state().retryAttempts,2);assert.equal(desk.controller.state().paused,false);
  const left=desk.controller.state().retryAt-Date.now();assert.ok(left<=5000&&left>4000,'lapse uses five seconds');
  assert.match(outputOf(desk).textContent,/^Lighting bake paused while this tab was asleep; resuming\./);
  await advance(4000);assert.equal(acquisitions,3,'no early retry');
  await advance(1000);
  await until(()=>!desk.controller.state().baking&&acquisitions===5,'failure after a finished light');
  assert.equal(desk.controller.state().done,1);assert.equal(desk.controller.state().retryAttempts,1,'finished light resets previous failures');
  await advance(5000);await until(()=>desk.controller.state().done===4&&!desk.controller.state().baking,'recovered');
 }finally{desk?.controller.stop();}
}));
await check('a_step_that_always_lapses_falls_back_to_the_counted_budget',async()=>retryClock(async advance=>{
 const server=fakeServer({leaseRequired:true});let lapses=0,desk;
 try{
  desk=await context('high',server,null,{poll:0,host:new Node('div'),api:(path,init,next)=>{
   if(path.endsWith('/lease')&&JSON.parse(init.body).action==='acquire'){lapses++;throw Object.assign(new Error('lease lapsed'),{status:409,lapsed:true});}
   return next(path,init);
  }});
  for(let n=1;n<=3;n++){
   await until(()=>!desk.controller.state().baking&&lapses===n,'quiet lapse '+n);
   assert.equal(desk.controller.state().retryAttempts,0);
   assert.match(outputOf(desk).textContent,/^Lighting bake paused while this tab was asleep/);await advance(5000);
  }
  for(let attempt=1;attempt<=8;attempt++){
   await until(()=>!desk.controller.state().baking&&desk.controller.state().retryAttempts===attempt,'counted lapse '+attempt);
   assert.match(outputOf(desk).textContent,/Could not bake lighting/);
   await advance([5000,15000,60000][attempt-1]||120000);
  }
  await until(()=>!desk.controller.state().baking&&lapses===12,'final counted lapse');
  assert.equal(desk.controller.state().paused,true);assert.match(outputOf(desk).textContent,/Press Resume/);
  await advance(120000);assert.equal(lapses,12,'cap stops a step that always lapses');
 }finally{desk?.controller.stop();}
}));
await check('non_lapse_failures_keep_backoff_and_manual_cap',async()=>retryClock(async advance=>{
 const server=fakeServer();let acquisitions=0,desk;
 try{
  desk=await context('high',server,null,{poll:0,host:new Node('div'),api:(path,init,next)=>{
   if(path.endsWith('/lease')&&JSON.parse(init.body).action==='acquire'){acquisitions++;throw new Error('offline');}
   return next(path,init);
  }});
  for(let attempt=1;attempt<=8;attempt++){
   await until(()=>!desk.controller.state().baking&&desk.controller.state().retryAttempts===attempt,'failure '+attempt);
   const delay=[5000,15000,60000][attempt-1]||120000,left=desk.controller.state().retryAt-Date.now();
   assert.ok(left<=delay&&left>delay-2000);assert.equal(desk.controller.state().paused,false);
   assert.match(outputOf(desk).textContent,/Could not bake lighting/);await advance(delay);
  }
  await until(()=>!desk.controller.state().baking&&acquisitions===9,'final failed attempt');
  assert.equal(desk.controller.state().retryAt,null);assert.equal(desk.controller.state().retryAttempts,8);
  assert.equal(desk.controller.state().paused,true);assert.match(outputOf(desk).textContent,/Press Resume/);
  await advance(120000);assert.equal(acquisitions,9,'cap stops automatic retries');
 }finally{desk?.controller.stop();}
}));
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
  return new Response(status===200?JSON.stringify({held,owner:holder,continued:true}):'',{status});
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
