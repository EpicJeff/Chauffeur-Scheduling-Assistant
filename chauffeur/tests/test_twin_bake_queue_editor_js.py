"""Editor queue actions and publish chip with fake HTTP/runtime, real modules."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

REGRESSIONS = r"""
const {createBakeQueue,startEditorBake,startFinishedLightBake,jobMessage}=await import(file('static/twin/editor/bake_queue.js'));
const {createStatusChip}=await import(file('static/twin/editor/status_chip.js'));
const {finishedLightUpgradeNote}=await import(file('static/twin/editor/bake_queue.js'));
const flush=async()=>{for(let i=0;i<20;i++)await new Promise(r=>setImmediate(r));};
const poll=async()=>{document.dispatchEvent(new Event('visibilitychange'));await flush();};
let failures=0;
async function regression(name,fn){try{await fn();console.log('PASS '+name);}catch(e){failures++;console.error('FAIL '+name,e);}}
await regression('old finished light note requires a matching stored bake and keeps runner messages',()=>{
 const note='This light was made by an older version. Bake again for an even lawn in rain and snow.';
 assert.equal(finishedLightUpgradeNote('', {key:'stored'}, true),note);
 assert.equal(finishedLightUpgradeNote('Start the bake runner.', {key:'stored'}, true),'Start the bake runner. '+note);
 assert.equal(finishedLightUpgradeNote('', {key:'stored',pointRule:1}, true),note);
 for(const stored of [null,{key:'stored',fillRule:1}])assert.equal(finishedLightUpgradeNote('',stored,true),'');
 assert.equal(finishedLightUpgradeNote('',{key:'stored'},false),'');
});
await regression('finished light availability, enqueue, cancel and reported result',async()=>{
 let value={runner:{connected:false},active:null,recent:[]},posts=[];
 const job={id:'finished',kind:'baked',round:1,state:'queued'};
 globalThis.fetch=async(url,init={})=>{
   if(init.method!=='POST')return Response.json(value);
   posts.push(JSON.parse(init.body));
   return Response.json(String(url).endsWith('/cancel') ? {...job,state:'cancelled'} : job);
 };
 const q=createBakeQueue(), rt={state:()=>({}),start:()=>assert.fail('Started an in-tab bake')};
 try{
   await q.ready();
   assert.match(q.finishedLightReason(),/Start the bake runner/);
   value.runner={connected:true,baker:null};await poll();
   assert.match(q.finishedLightReason(),/unknown/);
   value.runner.baker='no-blender';await poll();
   assert.match(q.finishedLightReason(),/Blender 5.3 or newer/);
   await assert.rejects(startFinishedLightBake(q,rt,()=>1),/Blender 5.3/);
   value.runner.baker='old-launcher';await poll();
   assert.equal(q.finishedLightReason(),'Run install.ps1 again on the bake PC.');
   assert.deepEqual(posts,[]);
   value.runner.baker='ready';await poll();
   assert.equal(q.finishedLightReason(),'');
   await startFinishedLightBake(q,rt,()=>1);
   assert.deepEqual(posts[0],{round:1,key:'0'.repeat(32),publish:false,force:false,kind:'baked'});
   await q.cancel(job.id);
   assert.equal(q.result().text,'Finished light bake cancelled.');
   value={...value,active:{...job,id:'second',state:'running'}};await poll();
   value={...value,active:null,recent:[{...job,id:'second',state:'done',message:'Scene export reported 2 problems.'}]};await poll();
   assert.equal(q.result().text,'Finished light bake complete. Scene export reported 2 problems.');
 }finally{q.dispose();}
});
await regression('offline lamp bake leaves queued finished light and a failed Cancel names finished light', async () => {
 const job = {id:'finished', kind:'baked', round:1, state:'queued'};
 const posts = [];
 globalThis.fetch = async (url, init={}) => {
   if (init.method !== 'POST') return Response.json({runner:{connected:false}, active:job, recent:[]});
   posts.push(url); return Response.json({detail:'No answer.'}, {status:503});
 };
 const queue = createBakeQueue(); let starts = 0;
 try {
   await startEditorBake(queue, {start:() => starts++}, () => 1);
   assert.equal(starts, 1);
   assert.deepEqual(posts, []);
   await assert.rejects(queue.cancel(job.id), /No answer/);
   assert.equal(queue.result().text, 'Finished light bake failed: No answer.');
 } finally { queue.dispose(); }
});
await regression('queued Publish stays visible and cancellable beside a running finished light job', async () => {
 const job = {id:'finished', kind:'baked', round:1, state:'running'};
 const publish = {id:'publish', kind:'lightmap', round:1, publish:true, state:'queued'};
 let value = {runner:{connected:true}, active:job, recent:[]};
 const posts = [];
 let matches = false, refreshes = 0, reads = 0;
 globalThis.fetch = async (url, init={}) => {
   if (init.method !== 'POST') { reads++; return Response.json(value); }
   posts.push(String(url));
   const cancel = String(url).endsWith('/jobs/publish/cancel');
   value = {...value, queued_publish:cancel ? null : publish};
   return Response.json(cancel ? {...publish,state:'cancelled'} : publish);
 };
 const queue = createBakeQueue(), host = document.createElement('div');
 const chip = createStatusChip(host, {queue, getSnapshot:() => ({published:{matches},current_round:1}),
   refresh:async () => { refreshes++; matches = true; },
   getRuntime:() => ({state:() => ({}), key:async () => 'key'})});
 try {
   await queue.ready();
   const publishButton = host.querySelectorAll('button').find(b => b.textContent === 'Publish');
   value.runner.checking_baker = true; await poll();
   assert.equal(queue.finishedLightReason(), 'Checking the bake PC.');
   publishButton.click(); await flush();
   assert.equal(queue.active().id, job.id);
   await poll();
   assert.match(host.textContent, /Queued on the PC/);
   const cancel = host.querySelectorAll('button').find(b => b.textContent === 'Cancel');
   assert.equal(cancel.hidden, false);
   cancel.click(); await flush();
   assert.match(posts[1], /\/jobs\/publish\/cancel$/);
   assert.equal(queue.active().id, job.id);
   assert.equal(cancel.hidden, true);
   assert.match(host.textContent, /Publish cancelled/);
   publish.id = 'second-publish';
   publishButton.click(); await flush();
   assert.match(host.textContent, /Queued on the PC/);
   document.hidden = true;
   const before = reads;
   value = {...value, active:null, queued_publish:null, recent:[{...publish, state:'done', publish_result:'published'}]};
   await poll();
   assert.equal(reads, before);
   document.hidden = false;
   await poll();
   assert.equal(refreshes, 1);
   assert.match(host.textContent, /Live/);
   assert.equal(publishButton.hidden, true);
   await poll();
   assert.equal(refreshes, 1);
 } finally { document.hidden = false; chip.dispose(); queue.dispose(); }
});
await regression('mismatch names the most specific part, counts peers and logs once',()=>{
 const part=(id,label,key='same')=>({id,label,key});
 const own=[part('plan','Authored plan'),part('building:b','Home'),part('building:b/level:L1','Ground'),
  part('building:b/level:L1/batch:kitchen','Kitchen cabinets on Ground'),part('building:b/level:L1/batch:walls','Walls on Ground')];
 const error='key-mismatch: runner',job={id:'diagnostic',key:'expected',error,mismatch:{key:'runner',parts:own.slice(0,4).map(p=>({...p,key:'different'})).concat(own[4])}};
 let logs=[];const warn=console.warn;console.warn=(...args)=>logs.push(args);
 try{
  assert.equal(jobMessage(job,{key:'expected',parts:own}),'Bake runner built Kitchen cabinets on Ground differently');
  jobMessage(job,{key:'expected',parts:own});assert.equal(logs.length,1);assert.deepEqual(logs[0].slice(1),[own,job.mismatch.parts]);
  const several={...job,id:'several',mismatch:{key:'runner',parts:own.map(p=>({...p,key:'different'}))}};
  assert.equal(jobMessage(several,{key:'expected',parts:own}),'Bake runner built Kitchen cabinets on Ground differently and 1 more');
  const folded=own.filter(p=>!p.id.includes('/batch:')).concat(part('site','Yard and site'));
  const foldedJob={...job,id:'folded-site',mismatch:{key:'runner',parts:folded.map(p=>({...p,key:'different'}))}};
  assert.equal(jobMessage(foldedJob,{key:'expected',parts:folded}),'Bake runner built Ground differently and 1 more');
  const missing={...job,id:'missing',mismatch:{key:'runner',parts:[...own,part('building:b/level:L1/batch:extra','Porch on Ground')]}};
  assert.equal(jobMessage(missing,{key:'expected',parts:own}),'Bake runner sees a part this editor does not: Porch on Ground');
  const absent={...job,id:'absent',mismatch:{key:'runner',parts:own.slice(0,-1)}};
  assert.equal(jobMessage(absent,{key:'expected',parts:own}),'Bake runner does not see a part this editor has: Walls on Ground');
  assert.equal(jobMessage(job),error);assert.equal(jobMessage(job,{key:'new-draft',parts:own}),error);
  assert.equal(jobMessage({...job,mismatch:null},{key:'expected',parts:own}),error);
 }finally{console.warn=warn;}
});
await regression('history is baseline; live and enqueued finishes emit once across subscribers',async()=>{
 let value={runner:{connected:true},active:null,recent:[{id:'old-fail',state:'failed',publish:true,error:'historic error'},{id:'old-done',state:'done',publish:true,publish_result:'published'}]};
 globalThis.fetch=async(u,i={})=>Response.json(i.method==='POST'?{id:'here',state:'queued',publish:true}:value);
 const q=createBakeQueue();let events=[],refreshes=0;const off=q.onFinished(j=>events.push(j));
 const host=document.createElement('div');const chip=createStatusChip(host,{queue:q,getSnapshot:()=>({published:{matches:false}}),getRuntime:()=>({}),refresh:async()=>refreshes++});
 try{
  await flush();assert.deepEqual(events,[]);assert.equal(refreshes,0);assert.ok(!host.textContent.includes('historic error'));
  await q.enqueue(1,'key',true);value={...value,recent:[{id:'here',state:'done',publish:true,publish_result:'published'}]};await poll();
  assert.deepEqual(events.map(j=>j.id),['here']);assert.equal(refreshes,1);
  off();let remount=[];const stop=q.onFinished(j=>remount.push(j));await poll();assert.deepEqual(remount,[]);
  value={...value,active:{id:'live',state:'running',publish:true}};await poll();
  value={...value,active:null,recent:[{id:'live',state:'failed',publish:true,error:'GPU gone'}]};await poll();await poll();
  assert.deepEqual(remount.map(j=>j.id),['live']);assert.match(host.textContent,/Publish failed/);
  assert.doesNotMatch(host.textContent,/GPU gone/);assert.equal(q.result().text,'Bake failed: GPU gone');stop();
 }finally{chip.dispose();off();q.dispose();}
});
await regression('Bake waits for initial read and force travels to enqueue',async()=>{
 let resolve,calls=[],starts=0;globalThis.fetch=async(u,i={})=>i.method==='POST'?(calls.push(JSON.parse(i.body)),Response.json({id:'new',state:'queued'})):new Promise(r=>resolve=r);
 const q=createBakeQueue();
 try{
  assert.equal(q.known(),false);const rt={key:async()=>'key',start:()=>starts++,now:()=>starts++};
  const pending=startEditorBake(q,rt,()=>1,true);await flush();assert.equal(starts,0);assert.deepEqual(calls,[]);
  resolve(Response.json({runner:{connected:true},active:null,recent:[]}));await pending;
  assert.equal(q.known(),true);assert.deepEqual(calls[0],{round:1,key:'key',publish:false,force:true});
  await startEditorBake(q,rt,()=>1);assert.equal(calls[1].force,false);
 }finally{q.dispose();}
});
await regression('unknown Publish waits and uses runner after first read',async()=>{
 let resolve,starts=0,posts=[];globalThis.fetch=async(u,i={})=>i.method==='POST'?(posts.push(JSON.parse(i.body)),Response.json({id:'p',state:'queued',publish:true})):new Promise(r=>resolve=r);
 const q=createBakeQueue(),host=document.createElement('div');
 const chip=createStatusChip(host,{queue:q,getSnapshot:()=>({current_round:1,lighting:'new',published:{matches:false,lighting:'old'}}),getRuntime:()=>({key:async()=>'key',state:()=>({}),start:()=>starts++})});
 try{host.querySelectorAll('button').find(b=>b.textContent==='Publish').click();await flush();assert.equal(starts,0);assert.equal(posts.length,0);
 resolve(Response.json({runner:{connected:true},active:null,recent:[]}));await flush();assert.equal(posts[0].publish,true);assert.equal(starts,0);
 }finally{chip.dispose();q.dispose();}
});
await regression('connected Publish with no bake runtime says so',async()=>{
 globalThis.fetch=async()=>Response.json({runner:{connected:true},active:null,recent:[]});
 const q=createBakeQueue(),host=document.createElement('div');await flush();
 const chip=createStatusChip(host,{queue:q,getSnapshot:()=>({current_round:1,lighting:'new',published:{matches:false,lighting:'old'}}),getRuntime:()=>undefined});
 try{host.querySelectorAll('button').find(b=>b.textContent==='Publish').click();await flush();
 assert.match(host.textContent,/Publish did not start/);
 assert.equal(q.result().text,'Bake failed: Lighting bake is not available on this view.');
 }finally{chip.dispose();q.dispose();}
});
await regression('ready times out at three seconds and two failed polls disconnect',async()=>{
 const native=setTimeout,clear=clearTimeout;let timers=new Map(),id=0,fail=false,resolve;
 globalThis.setTimeout=(fn,ms)=>{timers.set(++id,{fn,ms});return id;};globalThis.clearTimeout=id=>timers.delete(id);
 globalThis.fetch=async()=>new Promise(r=>resolve=r);const unknown=createBakeQueue();
 try{const ready=unknown.ready();const timeout=[...timers.values()].find(t=>t.ms===3000);assert.ok(timeout);timeout.fn();await ready;assert.equal(unknown.connected(),false);assert.equal(unknown.known(),true);
 resolve(Response.json({runner:{connected:true},active:null,recent:[]}));await flush();assert.equal(unknown.connected(),true);
 }finally{unknown.dispose();globalThis.setTimeout=native;globalThis.clearTimeout=clear;}
 globalThis.fetch=async()=>{if(fail)throw Error('offline');return Response.json({runner:{connected:true},active:null,recent:[]});};
 const q=createBakeQueue();try{await q.ready();fail=true;await poll();assert.equal(q.connected(),true);await poll();assert.equal(q.connected(),false);
 fail=false;await poll();assert.equal(q.connected(),true);fail=true;await poll();assert.equal(q.connected(),true);
 }finally{q.dispose();}
});
await regression('offline queued jobs are cancelled before tab fallback, with force preserved',async()=>{
 for(const force of [false,true]){
  let events=[],job={id:'offline',round:1,state:'queued',publish:false};
  globalThis.fetch=async(u,i={})=>{
   if(i.method==='POST'){events.push(u);assert.ok(u.endsWith('/jobs/offline/cancel'));return Response.json({...job,state:'cancelled'});}
   return Response.json({runner:{connected:false},active:job,recent:[]});
  };
  const q=createBakeQueue();
  try{
   await q.ready();
    q.onFinished(job=>assert.equal(q.cancelledForFallback(job.id),true));
   await startEditorBake(q,{active:()=>true,state:()=>({}),start:()=>events.push('start'),now:()=>events.push('force')},()=>1,force);
   assert.equal(q.active(),null);assert.equal(events.length,2);assert.equal(events[1],force?'force':'start');
    assert.equal(q.cancelledForFallback(job.id),true);
  }finally{q.dispose();}
 }
 let starts=0;
 const q={connected:()=>false,active:()=>({id:'q',state:'queued'}),cancel:async()=>{throw Error('cancel failed');}};
 await assert.rejects(()=>startEditorBake(q,{start:()=>starts++},()=>1),/cancel failed/);assert.equal(starts,0);
});
await regression('no runner or queued job leaves blocked handling to the runtime',async()=>{
 let starts=0;
 const q={connected:()=>false,active:()=>null};
 const blocked='Baking needs High or Max quality';
 const rt={state:()=>({blocked}),start:()=>{starts++;throw Error(blocked);}};
 await assert.rejects(()=>startEditorBake(q,rt,()=>1),error=>error.message===blocked&&!error.message.includes('Edit made'));
 assert.equal(starts,1);
});
await regression('fallback rechecks edits only after cancellation and clears failed markers',async()=>{
 let round=1,starts=0;
 const q={connected:()=>false,active:()=>({id:'q',state:'queued'}),cancel:async()=>{round++;}};
 await assert.rejects(()=>startEditorBake(q,{start:()=>starts++},()=>round),/Edit made/);assert.equal(starts,0);
 globalThis.fetch=async(u,i={})=>i.method==='POST'?new Response('refused',{status:409}):Response.json({runner:{connected:false},active:{id:'q',state:'queued'},recent:[]});
 const real=createBakeQueue();
 try{await real.ready();await assert.rejects(()=>startEditorBake(real,{},()=>1),/409/);assert.equal(real.cancelledForFallback('q'),false);}
 finally{real.dispose();}
});
await regression('offline queued publish chip and fallback keep publish in the tab',async()=>{
 let job={id:'offline-publish',round:1,state:'queued',publish:true},bake={},posts=[],events=[],release;
 globalThis.fetch=async(u,i={})=>{
  if(i.method==='POST'){events.push('cancel');return Response.json({...job,state:'cancelled',error:null});}
  return Response.json({runner:{connected:false},active:job,recent:[]});
 };
 const q=createBakeQueue(),host=document.createElement('div');await q.ready();
 const rt={active:()=>true,state:()=>bake,start:async()=>{events.push('start');bake={baking:true,done:1,total:3};await new Promise(r=>release=r);bake={complete:true,key:'ready',stale:[]};}};
 const chip=createStatusChip(host,{queue:q,getSnapshot:()=>({current_round:1,published:{matches:false}}),getRuntime:()=>rt,post:async(...args)=>posts.push(args),refresh:async()=>{}});
 try{
  assert.match(host.textContent,/PC runner offline/);assert.doesNotMatch(host.textContent,/Queued on the PC/);
  const fallback=startEditorBake(q,rt,()=>1,false,start=>chip.publishInTab(start));await flush();chip.update({});
  assert.deepEqual(events,['cancel','start']);assert.match(host.textContent,/Publishing: baking 1 of 3/);
  assert.doesNotMatch(host.textContent,/Publish cancelled/);release();await fallback;await flush();
  assert.deepEqual(posts,[['publish',{round:1,key:'ready'}]]);
 }finally{chip.dispose();q.dispose();}
});
await regression('server codes use shared plain messages',async()=>{
 for(const [code,message] of Object.entries({'skipped-draft-changed':'The draft changed while the PC baked. Publish again.','skipped-not-ready':'The PC bake was not ready to publish.','manifest-incomplete':'The PC bake did not finish every light.',replaced:'Replaced by a newer bake.'})){
  assert.equal(jobMessage({error:code}),message);assert.equal(jobMessage({publish_result:code}),message);
 }
 assert.equal(jobMessage({state:'cancelled'}),'Cancelled on the PC');assert.equal(jobMessage({error:'GPU gone'}),'GPU gone');
});
await regression('witnessed outcomes last until a press or a different round',async()=>{
 let active=null,recent=[],terminal,refuse=false;
 globalThis.fetch=async(url,init={})=>{
   if(init.method==='POST'&&refuse)return Response.json({detail:'Queue unreachable'},{status:503});
   if(init.method==='POST')return Response.json(url.endsWith('/cancel')?terminal:active);
   return Response.json({runner:{connected:true},active,recent});
 };
 const q=createBakeQueue();let notifications=0;
 const off=q.subscribe(()=>notifications++);
 try {
   await q.ready();q.setRound(2);
   const cases=[
     [{state:'done',baked:1},'Baked 1 lamp'],
     [{state:'done',baked:4,publish:true},'Baked 4 lamps'],
     [{state:'done',baked:2,message:'Baked without the shadows of: Test cabinet'},
      'Baked 2 lamps. Baked without the shadows of: Test cabinet'],
     [{state:'done',baked:0,message:'Baked without the shadows of: Test cabinet'},'Lighting was already up to date'],
     [{state:'done'},'Lighting bake finished'],
     [{state:'done',baked:1,cancel_requested:true},'Saving had already started, so this bake was finished.'],
     [{state:'cancelled'},'Bake cancelled'],
     [{state:'cancelled',baked:2},'Bake cancelled. 2 finished lamps are kept for the next bake, but not on the house yet.'],
     [{state:'failed',baked:1,error:'No answer.'},'Bake failed: No answer. 1 finished lamp is kept for the next bake, but not on the house yet.'],
     [{state:'failed',baked:1,error:'Unreadable page.',manifest_saved:true},'Bake failed: Unreadable page.'],
     [{state:'cancelled',baked:2,force:true},'Bake cancelled. The house keeps its earlier lighting.'],
     [{state:'cancelled',baked:2,force:true,partial_manifest_saved:true},'Bake cancelled. Lamps finished before the cancel may already be on the house.'],
     [{state:'cancelled',baked:2,force:true,interrupted_save:true},'Bake cancelled.'],
     [{state:'cancelled',baked:2,force:true,manifest_saved:true},'Bake cancelled.'],
     [{state:'failed',baked:1,error:'The PC stopped while saving the lighting. Bake again.'},
      'Bake failed: The PC stopped while saving the lighting. Bake again. 1 finished lamp is kept for the next bake, but not on the house yet.'],
     [{state:'failed',baked:1,force:true,error:'The PC stopped while saving the lighting. Bake again.'},
      'Bake failed: The PC stopped while saving the lighting. Bake again.'],
     [{state:'failed',baked:1,force:true,error:'No answer.'},'Bake failed: No answer.'],
     [{state:'failed',error:'GPU gone',publish:true},'Bake failed: GPU gone'],
     [{state:'cancelled',error:'replaced'},null],
   ];
   for (const [i,[fields,message]] of cases.entries()) {
     q.begin(2);assert.equal(q.result(),null);
     active={id:String(i),round:2,state:'running',force:fields.force ?? false};
     await q.enqueue(2,'key',false,active.force);
     recent=[{...active,...fields}];active=null;
     document.dispatchEvent(new Event('visibilitychange'));await flush();
     assert.deepEqual(q.result(),message?{state:fields.state,text:message,round:2}:null);
   }
   active={id:'fallback-result',round:2,state:'queued'};await q.enqueue(2,'key',false);
   terminal={...active,state:'cancelled'};await q.cancel(active.id,{fallback:true});
   assert.equal(q.result(),null);
   await assert.rejects(()=>startEditorBake(q,{key:async()=>{throw Error('bad atlas');}},()=>2),/bad atlas/);
   assert.equal(q.result().text,'Bake failed: bad atlas');
   let round=2;
   await assert.rejects(()=>startEditorBake(q,{key:async()=>{q.setRound(++round);return 'old-key';}},()=>round),/Edit made/);
   assert.deepEqual(q.result(),{state:'failed',text:'Bake failed: Edit made: press Bake again when the edits are saved.',round:3});
   refuse=true;
   await assert.rejects(()=>startEditorBake(q,{key:async()=>'key'},()=>round),/Queue unreachable/);
   assert.equal(q.result().text,'Bake failed: Queue unreachable');
   q.begin(round);await assert.rejects(()=>q.cancel('job'),/Queue unreachable/);
   assert.deepEqual(q.result(),{state:'failed',text:'Bake failed: Queue unreachable',round:3});
   const before=notifications;q.setRound(4);q.setRound(3);
   assert.equal(q.result(),null);assert.ok(notifications>before);
 } finally {off();q.dispose();}
});
await regression('cooked results follow the published house while the draft advances',async()=>{
 for(const state of ['done','cancelled','failed']){
  const job={id:'cook-'+state,kind:'cooked',round:1,created:1,state:'queued'};
  let value={runner:{connected:true},active:null,cook_job:job,recent:[]};
  globalThis.fetch=async()=>Response.json(value);
  const q=createBakeQueue();try{
   q.setRound(99);await q.ready();
   assert.equal(q.cookJob().id,job.id);
   value={...value,cook_job:null,recent:[{...job,state,error:state==='failed'?'test error':null}]};
   await poll();
   assert.equal(q.result().text,state==='done'?'Cooked house ready.':state==='cancelled'?'Cooked house cancelled.':'Cooked house failed: test error');
  }finally{q.dispose();}
 }
});
await regression('cancelling cook_job updates cookJob immediately and failed cancel formats as cooked',async()=>{
 const cook={id:'cook-1',kind:'cooked',round:1,state:'queued',waiting_for:'light-1'};
 const light={id:'light-1',kind:'baked',round:1,state:'queued',for_cook:'cook-1'};
 let failCancel=true;
 globalThis.fetch=async(url,init={})=>{
  if(init.method!=='POST')return Response.json({runner:{connected:true,baker:'ready'},active:light,cook_job:cook,lighting_job:null,recent:[]});
  if(failCancel)return Response.json({detail:'Server busy'},{status:503});
  return Response.json({...cook,state:'cancelled'});
 };
 const q=createBakeQueue();
 try{
  await q.ready();
  assert.equal(q.cookJob().id,'cook-1');
  await assert.rejects(q.cancel('cook-1'),/Server busy/);
  assert.equal(q.result().text,'Cooked house failed: Server busy');
  assert.equal(q.result().kind,'cooked');
  failCancel=false;
  await q.cancel('cook-1');
  assert.equal(q.cookJob(),null,'cookJob cleared immediately without waiting for next poll');
  assert.equal(q.result().text,'Cooked house cancelled.');
 }finally{q.dispose();}
});
await regression('a cancelled cook says so while its own light job is still running',async()=>{
 const cook={id:'cook-r',kind:'cooked',round:1,state:'queued',created:1,waiting_for:'light-r'};
 const light={id:'light-r',kind:'baked',round:1,state:'running',created:2,for_cook:'cook-r'};
 globalThis.fetch=async(url,init={})=>init.method==='POST' ? Response.json({...cook,state:'cancelled'})
  : Response.json({runner:{connected:true,baker:'ready'},active:light,cook_job:cook,lighting_job:null,recent:[]});
 const q=createBakeQueue();
 try{await q.ready();await q.cancel('cook-r');assert.equal(q.result().text,'Cooked house cancelled.');}finally{q.dispose();}
});
await regression('waiting cook, unclaimed light job, and person lamp bake show in both strips and both can cancel',async()=>{
 const cook={id:'cook-w',kind:'cooked',round:1,state:'queued',waiting_for:'light-w',progress:{phase:'cooked:light',done:0,total:0}};
 const light={id:'light-w',kind:'baked',round:1,state:'queued',for_cook:'cook-w',progress:{phase:'queued',done:0,total:0}};
 const lamp={id:'lamp-p',kind:'lightmap',round:2,state:'queued',publish:false,progress:{phase:'queued',done:0,total:0}};
 const cancelled=[];
 globalThis.fetch=async(url,init={})=>{
  if(init.method==='POST'){
   const id=String(url).split('/').at(-2);cancelled.push(id);
   if(id==='cook-w')return Response.json({...cook,state:'cancelled'});
   if(id==='lamp-p')return Response.json({...lamp,state:'cancelled'});
  }
  return Response.json({runner:{connected:true,baker:'ready'},active:light,cook_job:cook,lighting_job:lamp,cooked:{cooked:null,current:false},recent:[]});
 };
 const q=createBakeQueue(), host=document.createElement('div');
 const chip=createStatusChip(host,{queue:q,getSnapshot:()=>({current_round:2,published:{round:1,matches:false}}),getRuntime:()=>({state:()=>({})}),refresh:async()=>{}});
 try{
  await q.ready();
  assert.equal(q.cookJob().id,'cook-w');
  assert.equal(q.cookLight().id,'light-w');
  assert.equal(q.lightingJob().id,'lamp-p');
  const pubCancel=host.querySelectorAll('button').find(b=>b.textContent==='Cancel');
  assert.equal(pubCancel.hidden,false);assert.equal(pubCancel.disabled,false);
  pubCancel.click();await flush();
  assert.deepEqual(cancelled,['cook-w']);
  assert.equal(q.cookJob(),null);
  assert.equal(q.lightingJob().id,'lamp-p','cancelling cook keeps person lamp bake visible');
  await q.cancel('lamp-p');
  assert.deepEqual(cancelled,['cook-w','lamp-p']);
  assert.equal(q.lightingJob(),null);
 }finally{chip.dispose();q.dispose();}
});
process.exit(failures?1:0);
"""

DRIVER = r"""
const {createBakeQueue,startEditorBake}=await import(file('static/twin/editor/bake_queue.js'));
const {createStatusChip}=await import(file('static/twin/editor/status_chip.js'));
const flush=async()=>{for(let i=0;i<30;i++)await new Promise(r=>setImmediate(r));};
let status={runner:{connected:true},active:null,recent:[],draft_round:2},calls=[],round=2,starts=0,forces=0,keys=0;
window.chfBase='/ingress/example/';
globalThis.fetch=async(url,init={})=>{
 calls.push([url,init]);
 if(init.method==='POST'){
  if(url.endsWith('/cancel')){status.active={...status.active,cancel_requested:true};return Response.json(status.active);}
  status.active={id:'job',...JSON.parse(init.body),state:'queued',progress:{done:0,total:3}};
  return Response.json(status.active);
 }
 return Response.json(status);
};
const queue=createBakeQueue();await flush();assert.equal(queue.connected(),true);
const runtime={key:async()=>{keys++;return 'atlas-key';},start:async()=>starts++,now:async()=>forces++,active:()=>true,state:()=>({})};
await startEditorBake(queue,runtime,()=>round);assert.equal(starts,0);assert.equal(keys,1);
assert.deepEqual(JSON.parse(calls.find(c=>c[1].method==='POST')[1].body),{round:2,key:'atlas-key',publish:false,force:false});
await startEditorBake(queue,runtime,()=>round,true);assert.equal(forces,0);
await queue.enqueue(2,'atlas-key',true);assert.equal(JSON.parse(calls.at(-1)[1].body).publish,true);
let updates=[];const off=queue.subscribe(value=>updates.push(value));
await queue.cancel('job');assert.ok(calls.some(c=>c[0].endsWith('/jobs/job/cancel')));
queue.dispose();off();
status={runner:{connected:false},active:null,recent:[]};const local=createBakeQueue();await flush();
const before=calls.filter(c=>c[1].method==='POST').length;
await startEditorBake(local,runtime,()=>round);await startEditorBake(local,runtime,()=>round,true);
assert.equal(starts,1);assert.equal(forces,1);assert.equal(calls.filter(c=>c[1].method==='POST').length,before);local.dispose();
let staleEnqueues=0;
const guarded={connected:()=>true,enqueue:async()=>staleEnqueues++};
await assert.rejects(()=>startEditorBake(guarded,{...runtime,key:async()=>{round++;return 'old-key';}},()=>round),/Edit made/);
assert.equal(staleEnqueues,0);assert.equal(starts,1);assert.equal(forces,1);
console.log('PASS connected and fallback Bake, Re-bake and Cancel');
// Poll scheduling is visibility-aware, and an active job uses the faster interval.
const nativeSet=setTimeout,nativeClear=clearTimeout;let timers=new Map(),next=100;
globalThis.setTimeout=(fn,ms)=>{const id=next++;timers.set(id,{fn,ms});return id;};globalThis.clearTimeout=id=>timers.delete(id);
status={runner:{connected:true},active:null,recent:[]};const polled=createBakeQueue();await flush();
assert.deepEqual([...timers.values()].map(t=>t.ms),[5000]);
status.active={id:'j',round:2,state:'running',progress:{done:1,total:3}};
let pollTick=[...timers.entries()][0];timers.delete(pollTick[0]);await pollTick[1].fn();await flush();
assert.deepEqual([...timers.values()].map(t=>t.ms),[2000]);assert.equal(polled.active().progress.done,1);
document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));assert.equal(timers.size,0);
document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));await flush();assert.equal(timers.size,1);
polled.dispose();assert.equal(timers.size,0);globalThis.setTimeout=nativeSet;globalThis.clearTimeout=nativeClear;
assert.ok(calls.every(c=>c[0].startsWith('/ingress/example/api/house/bake-queue')));
console.log('PASS ingress URLs, polling cadence, visibility and disposal');
let releaseRead;
globalThis.fetch=async(url,init={})=>init.method==='POST'?Response.json({id:'new-job',state:'queued'}):new Promise(resolve=>releaseRead=resolve);
const racing=createBakeQueue();await racing.enqueue(2,'atlas-key',false);
releaseRead(Response.json({runner:{connected:false},active:null,recent:[]}));await flush();
assert.equal(racing.active().id,'new-job','an older GET cannot erase an enqueue');racing.dispose();
console.log('PASS enqueue survives an older poll response');
// Real chip, driven by the same queue subscription that receives polling results.
let listener,finishedListener,job=null,enqueues=[],refreshes=0,cancels=[],instantPosts=[],remoteConnected=true,snapshot={current_round:2,lighting:'new',published:{matches:false,lighting:'old'}};
const remote={onFinished:fn=>{finishedListener=fn;return()=>finishedListener=null;},connected:()=>remoteConnected,active:()=>['queued','running'].includes(job?.state)?job:null,enqueue:async(...args)=>{enqueues.push(args);job={id:'publish',round:2,publish:true,state:'queued',progress:{done:0,total:3}};listener({active:job,recent:[]});return job;},cancel:async id=>cancels.push(id),subscribe:fn=>{listener=fn;return()=>{listener=null;};}};
const host=document.createElement('div');document.body.append(host);
const chip=createStatusChip(host,{queue:remote,getSnapshot:()=>snapshot,getRuntime:()=>runtime,refresh:async()=>refreshes++,post:async(...args)=>instantPosts.push(args)});
const button=label=>host.querySelectorAll('button').find(b=>b.textContent===label);
button('Publish').click();await flush();assert.deepEqual(enqueues,[[2,'atlas-key',true]]);assert.equal(starts,1);
assert.match(host.textContent,/Queued on the PC/);
job={...job,state:'running',progress:{done:2,total:3}};listener({active:job,recent:[]});assert.match(host.textContent,/baking 2 of 3/);
job={...job,progress:{done:3,total:3,phase:'Saving'}};listener({active:job,recent:[]});assert.match(host.textContent,/saving 3 of 3/);
button('Cancel').click();await flush();assert.deepEqual(cancels,['publish']);
job={...job,cancel_requested:true};listener({active:job,recent:[]});assert.match(host.textContent,/Cancelling on the PC/);
job={...job,committing:true};listener({active:job,recent:[]});assert.match(host.textContent,/Finishing the save on the PC/);
job={...job,state:'done',publish_result:'published'};listener({active:null,recent:[job]});finishedListener(job);await flush();assert.equal(refreshes,1);
listener({active:null,recent:[job]});await flush();assert.equal(refreshes,1,'terminal updates handled once');
job={...job,id:'failed',state:'failed',error:'PC lost its GPU'};listener({active:null,recent:[job]});finishedListener(job);assert.match(host.textContent,/Publish failed/);
job={...job,id:'skipped',state:'done',error:null,publish_result:'skipped-draft-changed'};listener({active:null,recent:[job]});finishedListener(job);assert.match(host.textContent,/The draft changed while the PC baked. Publish again./);
job=null;runtime.state=()=>({complete:true,key:'fresh-key'});chip.update({});
button('Publish').click();await flush();assert.deepEqual(instantPosts.pop(),['publish',{round:2,key:'fresh-key'}]);assert.equal(enqueues.length,1);
runtime.state=()=>({});snapshot.lighting='old';chip.update({});button('Publish').click();await flush();
assert.equal(instantPosts.length,0);assert.deepEqual(enqueues.at(-1),[2,'atlas-key',true]);assert.equal(enqueues.length,2);
job=null;
snapshot.lighting='new';remoteConnected=false;chip.update({});button('Publish').click();await flush();
assert.equal(starts,2,'disconnected Publish starts the existing in-tab flow');assert.equal(enqueues.length,2);
chip.dispose();assert.equal(listener,null);console.log('PASS PC Publish, progress, Cancel, completion and errors');process.exit(0);
"""

STRIP = r"""
await check('offline_queue_strip_and_tab_progress', async () => {
 let connected=false,listener,result=null,job={id:'offline',round:1,state:'queued',progress:{done:0,total:4}};
 let finishedReason='Run install.ps1 again on the bake PC.', finishedPresses=0;
 const background={connected:()=>connected,active:()=>job,round:()=>1,
   result:()=>result, finishedLightReason:()=>finishedReason, bakeFinishedLight:async()=>{finishedPresses++;},
   subscribe:fn=>{listener=fn;return()=>{};},onFinished:()=>()=>{},cancel:async()=>{},bake:async()=>{}};
 const desk=await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),runtime:{background}});
 try{
  await until(()=>desk.controller.state().stale.length===4,'editor ready');
  const output=desk.host.querySelectorAll('output')[0];
  const finished=desk.host.querySelectorAll('button').find(b=>b.textContent==='Bake finished light');
  assert.equal(finished.hidden,false);assert.equal(finished.disabled,true);
  assert.match(desk.host.textContent,/Run install.ps1 again/);
  finishedReason='';listener({});
  assert.equal(finished.disabled,false);
  finished.dispatchEvent(new Event('click'));
  await until(()=>finishedPresses===1,'finished light action');
  const lampJob=job;
  job={...job,kind:'baked',state:'running',progress:{phase:'baked:light',done:2,total:4}};
  finishedReason='Start the bake runner on the bake PC.';
  listener({});assert.equal(output.textContent,'Baking finished light on the PC (2 of 4)');
  assert.doesNotMatch(desk.host.textContent,/Start the bake runner/,'no setup hint while the PC works');
  finishedReason='';
  job=lampJob;
  listener({});assert.equal(output.textContent,'PC runner offline');
  connected=true;listener({});assert.equal(output.textContent,'Queued on the PC');
  job={...job,state:'running',cancel_requested:true};listener({});
  assert.equal(output.textContent,'Cancelling on the PC');
  job={...job,committing:true};listener({});assert.equal(output.textContent,'Finishing the save on the PC');
  job={id:'offline',round:1,state:'queued',progress:{done:0,total:4}};
  connected=false;listener({});assert.equal(output.textContent,'PC runner offline');
  let release;
  const original=desk.server.api;
  // Hold the first lease while the tab's real controller reports progress.
  desk.server.api=async(path,init)=>{
   if(path.endsWith('/lease')&&!release)await new Promise(r=>release=r);
   return original(path,init);
  };
  const baking=desk.controller.start();
  await until(()=>!!release,'local bake started');listener({});
  assert.match(output.textContent,/Baking lights 0 of 4/);
   job=null;listener({});
   assert.doesNotMatch(desk.host.textContent,/Bake cancelled/);
   assert.match(output.textContent,/Baking lights 0 of 4/);
   result={state:'cancelled',text:'Bake cancelled',round:1};listener({});
   assert.match(desk.host.textContent,/Bake cancelled/);
   // Cooked finish result does not duplicate into the lighting strip remoteNote.
   result={state:'done',kind:'cooked',text:'Cooked house ready.',round:1};listener({});
   assert.doesNotMatch(desk.host.textContent,/Cooked house ready\./);
  desk.controller.cancel();release();await baking;
 }finally{desk.controller.stop();}
});
await check('lighting_strip_shows_and_cancels_person_lamp_bake_while_cook_light_is_active', async () => {
 const light={id:'light-w',kind:'baked',round:1,state:'queued',for_cook:'cook-w',progress:{phase:'queued',done:0,total:0}};
 const lamp={id:'lamp-p',kind:'lightmap',round:1,state:'queued',publish:false,progress:{phase:'queued',done:0,total:0}};
 let lightingJob=lamp, listener, cancelled=[];
 const background={connected:()=>true,active:()=>light,lightingJob:()=>lightingJob,round:()=>1,
   result:()=>null,finishedLightReason:()=>'',bakeFinishedLight:async()=>{},
   subscribe:fn=>{listener=fn;return()=>{};},onFinished:()=>()=>{},
   cancel:async id=>{cancelled.push(id);lightingJob=null;listener({});},bake:async()=>{}};
 const desk=await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),runtime:{background}});
 try{
  await until(()=>desk.controller.state().stale.length===4,'editor ready');
  const output=desk.host.querySelectorAll('output')[0];
  const cancel=desk.host.querySelectorAll('button').find(b=>b.textContent==='Cancel');
  assert.equal(output.textContent,'Queued on the PC');
  assert.equal(cancel.hidden,false);assert.equal(cancel.disabled,false);
  cancel.dispatchEvent(new Event('click'));
  await until(()=>cancelled.length===1,'cancel dispatched');
  assert.deepEqual(cancelled,['lamp-p']);
  assert.equal(cancel.hidden,true);
 }finally{desk.controller.stop();}
});
await check('finished_light_works_from_any_quality', async () => {
 const background={connected:()=>true,active:()=>null,round:()=>1,result:()=>null,finishedLightReason:()=>'',
   bakeFinishedLight:async()=>{},subscribe:()=>()=>{},onFinished:()=>()=>{},cancel:async()=>{},bake:async()=>{}};
 const desk=await context('low',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),runtime:{background}});
 try{
  const button=label=>desk.host.querySelectorAll('button').find(b=>b.textContent===label);
  await until(()=>button('Bake finished light')?.hidden===false,'finished light on Low');
  assert.equal(button('Bake finished light').disabled,false);
  assert.equal(button('Bake lighting').hidden,true);assert.equal(button('Re-bake all lighting').hidden,true);
  assert.match(desk.controller.state().blocked,/High or Max/);assert.equal(desk.controller.state().editing,'');
 }finally{desk.controller.stop();}
});
await check('finished_light_note_reads_layout_once_per_adopted_round_and_clears_on_completion',async()=>{
 const {encodeAtlas}=await import(file('static/twin/bake/atlas_transport.js'));
 const {viewSourceKey}=await import(file('static/twin/baked/source_key.js'));
 let desk,finish,reads=0,manifest=null,source='other',failRead=true;
 const key='a'.repeat(32);
 const background={connected:()=>true,active:()=>null,round:()=>1,result:()=>null,finishedLightReason:()=>'',bakeFinishedLight:async()=>{},subscribe:()=>()=>{},onFinished:fn=>{finish=fn;return()=>{};}};
 desk=await context('low',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),runtime:{background},api:async(path,init,next)=>{
   if(path==='api/house/baked')return Response.json(manifest);
   if(path==='api/house/atlases/baked-'+key){reads++;if(failRead){failRead=false;throw Error('temporary layout failure');}return new Response(await encodeAtlas({version:1,key,page:1024,pages:0,records:{},source}));}
   return next(path,init);
 }});
 try{
  await until(()=>desk.host.querySelectorAll('button').some(b=>b.textContent==='Bake finished light'&&!b.hidden),'ready');
  desk.view.kitMaterials={};desk.view.materialManifest={};
  manifest={layout:key};source=viewSourceKey(desk.view);
  await desk.controller.refresh();await sleep(30);
  assert.equal(reads,1);await desk.controller.refresh();await sleep(30);
  assert.match(desk.host.textContent,/older version/);assert.equal(reads,2);
  await desk.controller.refresh();await sleep(30);assert.equal(reads,2);
  manifest={layout:key,fillRule:1};finish({kind:'baked',state:'done'});await sleep(30);
  assert.doesNotMatch(desk.host.textContent,/older version/);assert.equal(reads,2);
  source='another house';manifest={layout:key};desk.controller.adopt(2);await sleep(30);
  assert.equal(reads,3);assert.doesNotMatch(desk.host.textContent,/older version/);
 }finally{desk.controller.stop();}
});
console.log(`${passed}/${ran} passed`);process.exit(passed===ran?0:1);
"""

if __name__ == '__main__':
    regression_code, regression_output = run_node(PRELUDE + REGRESSIONS, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(regression_output)
    code, output = run_node(PRELUDE + DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    import test_twin_bake_runtime_js as runtime_tests
    runtime_tests.DRIVER = runtime_tests.RUNTIME_SETUP + STRIP
    strip_code = runtime_tests.run()
    raise SystemExit(code or regression_code or strip_code)
