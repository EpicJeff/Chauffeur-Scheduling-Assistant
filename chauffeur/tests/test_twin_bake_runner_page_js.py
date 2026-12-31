"""Exercise the runner controller with fake time, HTTP and a bake adapter."""
from pathlib import Path
import subprocess

DRIVER = r'''
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
registerHooks({load(u,c,n){return u.endsWith('.js')?{...n(u,{...c,format:'module'}),format:'module'}:n(u,c);}});
const {credentials, runnerFetch, snapshotAPI, progressReporter, createRunner, installImageAuth, bootRunner, probeThenReload, gpuRenderer, waitForHouse, waitForBake} = await import(pathToFileURL(process.cwd()+'/static/twin/bake_runner.js'));
let passed=0,ran=0;
async function test(name, fn){ran++;try{await fn();passed++;console.log('PASS '+name);}catch(e){console.error('FAIL '+name,e);}}
const response = (v,status=200)=>new Response(JSON.stringify(v),{status});
const job={id:'job1',round:7,key:'exact-key'};
const house={plan:{buildings:[]},round:7,kit_id:'kit',live:{available:true,markers:[]},revision:{round:7},site:{},stage:{radius:50}};
function harness(extra={}){
 let now=0,events=[],delays=[],messages=[],errors=[],reloads=0,disposed=0,cancelled=0,bakes=0,progressCalls=0,finishCalls=0;
 const api=async(path,init={})=>{
  events.push([path,init.body && JSON.parse(init.body)]);
  if(extra.deny?.(path))throw Object.assign(new Error('refused'),{status:401});
  if(extra.timeout?.(path))throw new DOMException('signal timed out','TimeoutError');
  if(path.endsWith('/claim'))return response({job:extra.idle?null:job,...(extra.reload?{reload:true}:{})});
  if(path.endsWith('/house'))return response(house);
  if(path.endsWith('/progress'))return response({cancel:!!extra.cancel},extra.progressStatus?.(++progressCalls)||200);
  if(path.endsWith('/begin-commit')){
   const code=extra.beginReply?.();
   if(code==='lost')throw new TypeError('lost reply');
   return response({commit:extra.commit},code||200);
  }
  if(path.endsWith('/finish'))return response({},extra.finishStatus?.(++finishCalls)||200);
  return response({});
 };
 const runner=createRunner({api,runner:'pc-test',version:extra.version,updateStorage:extra.updateStorage,mount:async(h,a)=>{
  assert.deepEqual(h,house);assert.equal((await a('api/house/live?draft=1')).status,200);
  return {view:{},dispose(){disposed++;}};
 },renderer:()=>extra.renderer||'',bake:async(v,a,progress,signal,{beginCommit})=>{
  bakes++;signal.addEventListener('abort',()=>cancelled++);
  if(extra.key)throw Object.assign(new Error('key-mismatch: '+extra.key),{key:extra.key,parts:extra.parts});
  await progress({done:1,total:2,phase:'bake'},true);
  if(signal.aborted)return;
  if(extra.commit !== undefined && !await beginCommit())return;
  if(extra.moreProgress)await progress({done:1,total:2,phase:'bake'},true);
  await progress({done:2,total:2,phase:'complete'},true);
 },now:()=>now,sleep:async ms=>{delays.push(ms);now+=ms;},status:s=>messages.push(s),reload:()=>reloads++,
 lastError:extra.lastError,rememberError:s=>errors.push(s)});
 return {runner,events,delays,messages,errors,get counts(){return {reloads,disposed,cancelled,bakes};}};
}
await test('one-time code stripped without storing a token; runner default',()=>{
 let clean;const location={href:'https://host/ingress/id/house/twin/bake-runner?runner_code=once&runner=desktop#x'};
 const c=credentials(location,{replaceState:(a,b,u)=>clean=u});
 assert.deepEqual(c,{runner:'desktop'});assert.ok(!clean.includes('runner_code'));assert.ok(clean.includes('runner=desktop'));
 assert.equal(credentials({href:clean},{replaceState(){}}).runner,'desktop');
 assert.equal(credentials({href:'https://host/house/twin/bake-runner'},{replaceState(){}}).runner,'pc');
});
await test('API methods and Request objects use same-origin cookies without a runner header',async()=>{
 const calls=[];const api=runnerFetch({base:'../../',href:'https://host/prefix/house/twin/bake-runner',fetch:async(u,i)=>{calls.push([u,i]);return response({});}});
 await api('api/house/bake-queue/claim',{method:'POST',headers:{'X-Bake-Owner':'lease'}});
 assert.equal(calls[0][0],'https://host/prefix/api/house/bake-queue/claim');assert.equal(calls[0][1].headers.get('X-Bake-Owner'),'lease');
 await api(new Request('https://host/prefix/api/house/models',{headers:{Range:'bytes=0-4'}}));
 assert.equal(calls[1][1].headers.get('Range'),'bytes=0-4');
 await api('https://other.test/image');
 for(const [,init] of calls){assert.equal(init.headers.get('X-Runner-Token'),null);assert.equal(init.credentials,'same-origin');}
});
await test('finish 409 is final without retry delay',async()=>{
 const h=harness({finishStatus:()=>409});assert.equal(await h.runner.step(),'reload');
 assert.equal(h.events.filter(e=>e[0].endsWith('/finish')).length,1);
 assert.deepEqual(h.delays,[]);assert.equal(h.counts.reloads,1);assert.equal(h.counts.disposed,1);
});
await test('snapshot layout, twin and revision never hit network',async()=>{
 const api=snapshotAPI(()=>{throw Error('unexpected network');},house);
 assert.deepEqual(await (await api('api/house/live?draft=1')).json(),house.live);
 assert.deepEqual(await (await api('api/house/twin?draft=1')).json(),house);
 assert.deepEqual(await (await api('api/house/twin/revision?draft=1')).json(),house.revision);
});
await test('idle claims every ten seconds',async()=>{
 const h=harness({idle:true});await h.runner.step();await h.runner.step();assert.deepEqual(h.delays,[10000,10000]);assert.equal(h.counts.bakes,0);
 const [first, second] = h.events.map(([, claim]) => claim.page_id);
 assert.match(first, /^[0-9a-f]{32}$/);
 assert.equal(second, first);
 const another = harness({idle:true}); await another.runner.step();
 assert.notEqual(another.events[0][1].page_id, first);
});
await test('claim sends the page version and an update skips every job step',async()=>{
 const h=harness({version:'page-fingerprint',reload:true});
 assert.equal(await h.runner.step(),'reload');
 assert.equal(h.events.length, 1);
 const [[path, {page_id, ...claim}]] = h.events;
 assert.match(page_id, /^[0-9a-f]{32}$/);
 assert.equal(path, 'api/house/bake-queue/claim');
 assert.deepEqual(claim, {runner:'pc-test',version:'page-fingerprint',kinds:['lightmap','cooked']});
 assert.deepEqual(h.messages,['Updating to the new version']);
 assert.deepEqual(h.delays,[1000]);
 assert.deepEqual(h.counts,{reloads:1,disposed:0,cancelled:0,bakes:0});
});
await test('three consecutive version reloads slow later attempts until a matching claim',async()=>{
 const items=new Map();
 const updateStorage={getItem:k=>items.get(k),setItem:(k,v)=>items.set(k,v),removeItem:k=>items.delete(k)};
 // Each harness represents a fresh document in the same tab.
 for(const delay of [1000,1000,1000,60000,60000]){
  const h=harness({version:'old',reload:true,updateStorage});
  assert.equal(await h.runner.step(),'reload');assert.deepEqual(h.delays,[delay]);
 }
 const refused=harness({version:'old',updateStorage,deny:p=>p.endsWith('/claim')});
 await refused.runner.step();
 const stillOld=harness({version:'old',reload:true,updateStorage});
 assert.equal(await stillOld.runner.step(),'reload');assert.deepEqual(stillOld.delays,[60000]);
 const matching=harness({version:'current',idle:true,updateStorage});
 await matching.runner.step();assert.equal(items.size,0);assert.deepEqual(matching.delays,[10000]);
 const outdated=harness({version:'old',reload:true,updateStorage});
 assert.equal(await outdated.runner.step(),'reload');assert.deepEqual(outdated.delays,[1000]);
});
await test('the queued job reports house files and lighting preparation before the first lamp',async()=>{
 const events=[], statuses=[];let now=0;
 const r=createRunner({runner:'pc',now:()=>now,
  api:async(path,init={})=>{
   if(path.endsWith('/claim'))return response({job});
   if(path.endsWith('/house'))return response(house);
   if(path.endsWith('/progress'))events.push(JSON.parse(init.body).phase);
   return response({});
  },
  mount:async(h,a,report)=>{now+=2000;report(12);return {view:{},dispose(){}};},
  bake:async()=>{now+=2000;},status:s=>statuses.push(s),reload(){}});
 assert.equal(await r.step(),'reload');
 assert.ok(statuses.some(s=>s.includes('Loading the house on the PC')));
 assert.ok(statuses.some(s=>s.includes('12 files requested')));
 assert.ok(statuses.some(s=>s.includes('Preparing lighting on the PC')));
 assert.deepEqual(events.slice(0,3),['loading','loading:12','preparing']);
});
await test('idle shows last error retained across a reload',async()=>{
 let shown;
 const r=createRunner({api:async()=>response({job:null}),runner:'pc',status:s=>shown=s,lastError:'previous bake failed',sleep:async()=>{}});
 await r.step();assert.equal(shown,'idle; last error: previous bake failed');
});
await test('claim, house, progress, finish then dispose and reload',async()=>{
 const h=harness();await h.runner.step();
 assert.deepEqual(h.events.map(e=>e[0].split('/').at(-1)),['claim','house','progress','progress','progress','finish']);
 assert.deepEqual(h.events.at(-1)[1],{runner:'pc-test',ok:true});assert.equal(h.counts.reloads,1);assert.equal(h.counts.disposed,1);
});
await test('runtime key mismatch is reported unchanged',async()=>{
 const parts=[{id:'plan',label:'Authored plan',key:'abc'}];
 const h=harness({key:'other-key',parts});await h.runner.step();assert.equal(h.events.at(-1)[1].ok,false);assert.equal(h.events.at(-1)[1].error,'key-mismatch: other-key');
 assert.deepEqual(h.events.at(-1)[1].mismatch,{key:'other-key',parts});
});
await test('later heartbeat errors clear mismatch diagnostics before finish',async()=>{
 const native=globalThis.setInterval,clear=globalThis.clearInterval;
 try{for(const mode of ['drain','fault']){
  let now=0,tick,progressCalls=0,finished;
  globalThis.setInterval=fn=>(tick=fn,1);globalThis.clearInterval=()=>{};
  const runner=createRunner({runner:'pc',now:()=>now,sleep:async()=>{},status(){},reload(){},
   api:async(path,init={})=>{
    if(path.endsWith('/claim'))return response({job});if(path.endsWith('/house'))return response(house);
    if(path.endsWith('/progress'))return response({},++progressCalls===2?503:200);
    if(path.endsWith('/finish'))finished=JSON.parse(init.body);return response({});
   },mount:async()=>({view:{},dispose(){}}),bake:async(v,a,report)=>{
    now=300000;
    if(mode==='fault')tick();
    try{await report({done:0,total:1,phase:'bake'});}catch{}
    if(mode==='fault'){await Promise.resolve();now+=2000;await report({done:0,total:1,phase:'bake'}).catch(()=>{});}
    throw Object.assign(new Error('key-mismatch: other-key'),{key:'other-key',parts:[{id:'plan',label:'Authored plan',key:'abc'}]});
   }});
  await runner.step();assert.equal(finished.ok,false);assert.equal(finished.error,'The app did not answer for 5 minutes.');
  assert.ok(!Object.hasOwn(finished,'mismatch'),mode+' error must not retain the earlier mismatch');
 }}finally{globalThis.setInterval=native;globalThis.clearInterval=clear;}
});
await test('cancel response aborts bake and finishes false',async()=>{
 const h=harness({cancel:true});await h.runner.step();assert.equal(h.events.at(-1)[1].ok,false);assert.equal(h.counts.bakes,0);
});
await test('the runner asks the claimed job to begin saving and stops on refusal',async()=>{
 for(const commit of [true,false]){
  const h=harness({commit});await h.runner.step();
  assert.deepEqual(h.events.find(([path])=>path.endsWith('/begin-commit')),
    ['api/house/bake-queue/jobs/job1/begin-commit',{runner:'pc-test'}]);
  assert.equal(h.events.at(-1)[1].ok,commit);
  assert.equal(h.counts.cancelled,commit?0:1);
 }
});
await test('begin saving retries lost replies and 5xx at most twice',async()=>{
 for(const losses of [['lost'],[503,'lost'],['lost','lost','lost'],[403]]){
  const replies=[...losses];
  const h=harness({commit:true,beginReply:()=>replies.shift()});
  await h.runner.step();
  const terminal=losses.length===3||losses[0]===403;
  assert.equal(h.events.at(-1)[1].ok,!terminal);
  assert.equal(h.events.filter(([path])=>path.endsWith('/begin-commit')).length,
    terminal?losses.length:losses.length+1);
  assert.deepEqual(h.delays,[1000,3000].slice(0,losses[0]===403?0:losses.length));
  if(losses.length===3)assert.equal(h.events.at(-1)[1].error,'Could not reach the app.');
 }
});
await test('begin saving handles 401 and 409 immediately',async()=>{
 for(const code of [401,409]){
  const h=harness({commit:true,beginReply:()=>code});
  await h.runner.step();
  assert.equal(h.events.filter(([path])=>path.endsWith('/begin-commit')).length,1);
  assert.ok(!h.events.some(([path])=>path.endsWith('/finish')));
  assert.deepEqual(h.delays,code===401?[60000]:[]);
  assert.equal(h.counts.cancelled,1);
 }
});
await test('Cancel during the begin saving retry wait stops the detached save',async()=>{
 let tick, cancel=false, attempts=0, pending, now=0;
 const delay=Promise.withResolvers();
 const native=globalThis.setInterval, clear=globalThis.clearInterval;
 globalThis.setInterval=fn=>{tick=fn;return 1;};globalThis.clearInterval=()=>{};
 const r=createRunner({runner:'pc',now:()=>now,mount:async()=>({view:{},dispose(){}}),
  api:async path=>{
   if(path.endsWith('/claim'))return response({job});
   if(path.endsWith('/house'))return response(house);
   if(path.endsWith('/progress'))return response({cancel});
   if(path.endsWith('/begin-commit')){attempts++;return response({},503);}
   return response({});
  },
  bake:async(v,a,report,signal,{beginCommit})=>{
   pending=beginCommit();
   pending.catch(()=>{});
   await new Promise(resolve=>signal.addEventListener('abort',resolve,{once:true}));
  },
  sleep:async()=>{cancel=true;now+=3000;tick();await delay.promise;},status(){},reload(){}});
 try{
  assert.equal(await r.step(),'reload');
  delay.resolve();
  assert.equal(await pending,false);
  assert.equal(attempts,1);
 }finally{globalThis.setInterval=native;globalThis.clearInterval=clear;}
});
await test('cancel during a light aborts the active bake',async()=>{
 let count=0; // Cancellation after initial heartbeat.
 const calls=[];let aborted=false;
 const r=createRunner({api:async(p,i)=>{calls.push([p,i]);if(p.endsWith('/claim'))return response({job});if(p.endsWith('/house'))return response(house);return response({cancel:p.endsWith('/progress')&&++count===2});},runner:'pc',mount:async()=>({view:{},dispose(){}}),key:async()=>job.key,bake:async(v,a,progress,signal)=>{await progress({done:1,total:2,phase:'bake'},true);aborted=signal.aborted;},sleep:async()=>{},status(){},reload(){}});
 await r.step();assert.ok(aborted);assert.equal(JSON.parse(calls.at(-1)[1].body).ok,false);
});
await test('401 pauses claims for sixty seconds without reload',async()=>{
 for(const suffix of ['/claim','/house','/progress','/finish']){
  const h=harness({deny:p=>p.endsWith(suffix)});await h.runner.step();assert.deepEqual(h.delays,[60000]);assert.equal(h.counts.reloads,0);assert.equal(h.messages.at(-1),'Runner token refused');
 }
});
await test('progress heartbeat throttles, finished lights bypass throttle',async()=>{
 let now=0,calls=[];const p=progressReporter(async s=>calls.push(s),()=>now);
 await p({done:0,total:4,phase:'bake'});now=1999;await p({done:0,total:4,phase:'bake'});assert.equal(calls.length,1);
 now=2000;await p({done:0,total:4,phase:'bake'});now=2001;await p({done:1,total:4,phase:'bake'},true);assert.equal(calls.length,3);
});
await test('progress queue resumes after rejection',async()=>{
 let calls=0;const p=progressReporter(async()=>{if(++calls===1)throw Error('503');});
 await assert.rejects(p({},true));await p({},true);assert.equal(calls,2);
});
await test('single progress 503 recovers and finishes ok',async()=>{
 const h=harness({progressStatus:n=>n===1?503:200});await h.runner.step();assert.equal(h.events.at(-1)[1].ok,true);assert.equal(h.counts.reloads,1);
});
await test('three late reports followed by an accepted report finish successfully',async()=>{
 let reports=0;
 const h=harness({moreProgress:true,timeout:p=>p.endsWith('/progress')&&++reports<=3});await h.runner.step();
 assert.equal(reports,4);assert.equal(h.events.at(-1)[1].ok,true);assert.equal(h.counts.reloads,1);
});
await test('claim, house and finish timeouts use plain wording',async()=>{
 for(const suffix of ['/claim','/house','/finish']){
  const h=harness({timeout:p=>p.endsWith(suffix)});await h.runner.step();
  assert.deepEqual(h.errors,['The app did not answer in time.']);assert.ok(h.messages.every(s=>!s.includes('signal timed out')));
 }
});
await test('an accepted heartbeat resets the five-minute window',async()=>{
 let clock=0, finished, aborted;
 const r=createRunner({runner:'pc',now:()=>clock,status(){},reload(){},sleep:async()=>{},
  api:async(path,init)=>{
   if(path.endsWith('/claim'))return response({job});
   if(path.endsWith('/house'))return response(house);
   if(path.endsWith('/progress')&&![0,150000].includes(clock))throw new TypeError('Failed to fetch');
   if(path.endsWith('/finish'))finished=JSON.parse(init.body);
   return response({});
  },mount:async()=>({view:{},dispose(){}}),bake:async(view,api,report,signal)=>{
   for(clock of [100000,150000,300000,449999]){
    await report({done:1,total:2,phase:'bake'},true);
    assert.equal(signal.aborted,false);
   }
   clock=450000;
   await assert.rejects(report({done:1,total:2,phase:'bake'},true),{message:'The app did not answer for 5 minutes.'});
   aborted=signal.aborted;
  }});
 await r.step();assert.equal(aborted,true);assert.equal(finished.error,'The app did not answer for 5 minutes.');
});
await test('lost job stops without sending finish',async()=>{
 for(const first of [1,2]){
  const h=harness({progressStatus:n=>n===first?409:200});await h.runner.step();
  assert.equal(h.events.filter(e=>e[0].endsWith('/progress')).length,first);
  assert.ok(!h.events.some(e=>e[0].endsWith('/finish')));
  assert.deepEqual(h.counts,{reloads:1,disposed:first-1,cancelled:first-1,bakes:first-1});
 }
});
await test('long stall attempts heartbeat before faulting; only a failed send faults',async()=>{
 for(const fails of [false,true]){
  const native=globalThis.setInterval,clear=globalThis.clearInterval;let tick,now=0,finished,aborted=false,attempts=0;
  globalThis.setInterval=fn=>(tick=fn,1);globalThis.clearInterval=()=>{};
  const r=createRunner({runner:'pc',now:()=>now,status(){},reload(){},sleep:async()=>{},
   api:async(p,i)=>{if(p.endsWith('/claim'))return response({job});if(p.endsWith('/house'))return response(house);if(p.endsWith('/finish'))finished=JSON.parse(i.body);if(p.endsWith('/progress')){attempts++;if(fails&&attempts>1)throw new DOMException('signal timed out','TimeoutError');}return response({});},
   mount:async()=>({view:{},dispose(){}}),bake:async(v,a,report,signal)=>{
    for(const elapsed of [30000,60000,297999,300000]){
     now=elapsed;assert.equal(signal.aborted,false);tick();
    // Drain the timer's attempted heartbeat and its rejection handler.
    try{await report({done:0,total:1,phase:'bake'});}catch{}
     await Promise.resolve();
    }aborted=signal.aborted;
   }});
  try{await r.step();assert.equal(attempts,6);assert.equal(aborted,fails);assert.equal(finished.ok,!fails);if(fails)assert.equal(finished.error,'The app did not answer for 5 minutes.');}
  finally{globalThis.setInterval=native;globalThis.clearInterval=clear;}
 }
});
await test('finish retries then reloads, including exhausted retry budget',async()=>{
 for(const status of [n=>n===1?503:200,()=>503]){
  const h=harness({finishStatus:status});await h.runner.step();assert.equal(h.counts.reloads,1);assert.equal(h.delays[0],10000);
  if(h.delays.length>1){assert.equal(h.delays.reduce((a,b)=>a+b,0),300000);assert.equal(h.delays[1],30000);}
  if(h.delays.length===1){
   assert.deepEqual(h.errors,[]);assert.ok(h.messages.some(s=>s.includes('HTTP 503')));
   const reloaded=harness({idle:true,lastError:h.errors.at(-1)});await reloaded.runner.step();assert.equal(reloaded.messages[0],'idle');
  }else{assert.equal(h.errors.length,1);assert.match(h.errors[0],/HTTP 503/);}
 }
});
await test('probe waits for 200 before exactly one reload; 401 uses sixty seconds',async()=>{
 for(const code of [503,401]){
  let reloads=0,calls=[],delays=[],messages=[],codes=[code,200];
  const location={href:'https://host/house/twin/bake-runner?runner=pc',reload(){reloads++;}};
  await probeThenReload({location,fetch:async(u,i)=>{calls.push([u,i]);return response({},codes.shift());},sleep:async ms=>delays.push(ms),status:s=>messages.push(s)});
  assert.equal(reloads,1);assert.deepEqual(delays,[code===401?60000:10000]);assert.equal(calls[0][0],location.href);
  assert.deepEqual(calls[0][1],{cache:'no-store',credentials:'same-origin'});if(code===401)assert.equal(messages[0],'Runner token refused');
 }
});
await test('software GPU never claims; hardware GPU is named in idle status',async()=>{
 for(const renderer of ['ANGLE SwiftShader','llvmpipe','Microsoft Basic Render Driver','ANGLE WARP']){
  const h=harness({renderer});await h.runner.step();assert.equal(h.events.length,0);assert.deepEqual(h.delays,[60000]);assert.equal(h.messages[0],'No GPU: '+renderer);
 }
 const h=harness({idle:true,renderer:'ANGLE NVIDIA D3D11'});await h.runner.step();assert.match(h.messages[0],/idle; ANGLE NVIDIA D3D11/);
 let released=0;
 assert.equal(gpuRenderer({createElement:()=>({getContext:()=>({getExtension:n=>n==='WEBGL_debug_renderer_info'?{UNMASKED_RENDERER_WEBGL:7}:{loseContext(){released++;}},getParameter:n=>{assert.equal(n,7);return 'NVIDIA';}})})}),'NVIDIA');assert.equal(released,1);
});
await test('WebGL2 unavailable uses an explicit status and never claims',async()=>{
 const unavailable=gpuRenderer({createElement:()=>({getContext:()=>null})});assert.equal(unavailable,null);
 let claims=0,messages=[],delays=[];
 const r=createRunner({renderer:()=>unavailable,api:async()=>{claims++;},status:s=>messages.push(s),sleep:async ms=>delays.push(ms)});
 await r.step();assert.equal(claims,0);assert.deepEqual(messages,['No GPU: WebGL2 unavailable']);assert.deepEqual(delays,[60000]);
});
await test('GPU probe retries software or unavailable and caches hardware for page lifetime',async()=>{
 for(const initial of [null,'ANGLE SwiftShader']){
  let probes=0,claims=0,messages=[],renderers=[initial,'ANGLE NVIDIA D3D11'];
  const r=createRunner({renderer:()=>{probes++;return renderers.shift();},api:async()=>{claims++;return response({job:null});},status:s=>messages.push(s),sleep:async()=>{}});
  await r.step();assert.equal(probes,1);assert.equal(claims,0);
  await r.step();await r.step();assert.equal(probes,2);assert.equal(claims,2);
  assert.deepEqual(messages.slice(1),['idle; ANGLE NVIDIA D3D11','idle; ANGLE NVIDIA D3D11']);
 }
});
await test('house readiness ignores a neighbourhood that never loads',async()=>{
 let settled=0;
 const view={ready:true,yardSettling:true,neighbourhood:{ready:new Promise(()=>{})}};
 await waitForHouse(view,async()=>{settled++;view.yardSettling=false;});
 assert.equal(settled,1);
});
await test('a cancelled claim leaves a pending neighbourhood or yard immediately',async()=>{
 for(const neighbourhood of [null,{ready:new Promise(()=>{})}]){
  const abort = new AbortController();
  const waiting = waitForHouse({neighbourhood,yardSettling:true},async()=>abort.abort(),abort.signal);
  if(neighbourhood)abort.abort();
  await waiting;
 }
});
function bakePoll({states,complete=true,cancelAt=null}){
 let clock=0,index=0,starts=0,reads=0;
 const reports=[];
 const abort=new AbortController();
 const controller={
  state:()=>({key:job.key,done:0,total:0,baked:[],...states[index]}),
  start(){starts++;},
 };
 const run=()=>waitForBake(controller,{expectedKey:job.key,signal:abort.signal,
  report:async state=>reports.push(state),readManifest:async()=>{reads++;return {complete};},
  now:()=>clock,sleep:async ms=>{
   clock+=ms;if(++index===cancelAt)abort.abort();
   assert.ok(index<states.length||abort.signal.aborted,'poll ran past the supplied states');
  }});
 return {run,reports,get starts(){return starts;},get reads(){return reads;}};
}
await test('Saving reports held lamp IDs and still waits for the manifest',async()=>{
 const saving={baking:true,done:2,total:2,baked:['a','a','b'],phase:'Saving'};
 const h=bakePoll({states:[saving,{settled:true}]});
 await h.run();
 assert.deepEqual(h.reports[0],{done:2,total:2,phase:'Saving',baked:2,baked_ids:['a','b']});
 assert.equal(h.starts,0);assert.equal(h.reads,1);
});
await test('startup and active bake wait for settlement, including a house with no lamps',async()=>{
 const h=bakePoll({states:[{checking:true},{baking:true},{settled:true}]});
 await h.run();
 assert.equal(h.starts,0);assert.equal(h.reads,1);
});
await test('an unsettled run or an incomplete manifest gets one retry',async()=>{
 for(const settled of [false,true]){
  const h=bakePoll({complete:false,states:[{settled},{baking:true},...Array(12).fill({settled})]});
  await assert.rejects(h.run(),/The PC bake did not finish every light\./);
  assert.equal(h.starts,1);assert.equal(h.reads,settled?2:0);
 }
});
await test('an unsettled run can succeed on retry at the expected key',async()=>{
 const h=bakePoll({states:[{settled:false},{baking:true},{settled:true}]});
 await h.run();
 assert.equal(h.starts,1);assert.equal(h.reads,1);
 const other=bakePoll({states:[{settled:true,key:'other'},{settled:true,key:'other'}]});
 await assert.rejects(other.run(),/The PC bake did not finish every light\./);
 assert.equal(other.reads,0);
});
await test('cancel returns without a manifest read or retry',async()=>{
 const h=bakePoll({states:[{baking:true}],cancelAt:1});
 await h.run();
 assert.equal(h.starts,0);assert.equal(h.reads,0);
});
await test('house-load and bake errors finish failed with trimmed errors',async()=>{
 for(const fail of ['house','bake']){
  let finished;
  const r=createRunner({runner:'pc',api:async(p,i)=>{
   if(p.endsWith('/claim'))return response({job});
   if(p.endsWith('/house')){if(fail==='house')throw new Error('load failed');return response(house);}
   if(p.endsWith('/finish'))finished=JSON.parse(i.body);
   return response({});
  },mount:async()=>({view:{},dispose(){}}),key:async()=>job.key,bake:async()=>{throw new Error('x'.repeat(500));},status(){},reload(){},sleep:async()=>{}});
  assert.equal(await r.step(),'reload');assert.equal(finished.ok,false);assert.equal(finished.error,fail==='house'?'load failed':'x'.repeat(300));
 }
});
await test('image loader authenticates protected image before assigning blob',async()=>{
 globalThis.document={createElementNS(){return {set src(value){loaded=value;queueMicrotask(()=>this.onload());}};}};
 let fetched,loaded;class ImageLoader{constructor(){this.manager={resolveURL:u=>u,itemStart(){},itemEnd(){},itemError(){}};}load(u,ok){loaded=u;const image={};ok?.(image);return image;}}
 const undo=installImageAuth({ImageLoader},async u=>{fetched=u;return new Response(new Blob(['pixels']));},'https://host/prefix/');
 try{await new Promise((resolve,reject)=>new ImageLoader().load('https://host/prefix/api/house/twin/materials/a/x.png',resolve,undefined,reject));assert.ok(fetched.includes('/api/house/'));assert.ok(loaded.startsWith('blob:'));}finally{undo();}
});
for(const scenario of ['normal','force','mismatch','incomplete','cancel','preparing rebuild','baking rebuild','saving rebuild',
 'two rebuilds','restart limit','restart cancel','stopped','plant cancel',
 'hung upload after abort','slow upload after abort']) await test(`production boot waits for house and manifest; ${scenario}`,async()=>{
 const restarting=scenario.includes('rebuild')||['restart limit','restart cancel'].includes(scenario);
 const abortingSave=scenario.endsWith('upload after abort');
 const force=scenario==='force'||restarting;
 globalThis.bootMismatch=scenario==='mismatch'?{key:'runner-key',parts:[{id:'plan',label:'Authored plan',key:'abc'}]}:null;
 job.force=force;
 let mounts=[],headers=[],urls=[],reloads=0,clock=0,manifestReads=[],finished,claimBody;
 const base='https://host/ingress/';
 registerHooks({load(u,c,n){
  const sources={
   '/twin_view.js':`export async function mountTwin(host,options){globalThis.bootMounts.push(options);const view={ready:true,plan:options.plan,yardSettling:true,neighbourhood:{ready:new Promise(()=>{})},holdDrawing(){globalThis.bootDrawingHeld=true;}};
     globalThis.bootHouseReady=()=>{view.yardSettling=false;};
     globalThis.bootHouseMounted();
     globalThis.replaceRoot=id=>{view.bake?.stop();options.bake.mount(view,{id});};
     globalThis.replaceRoot(0);
     if(globalThis.bootScenario==='plant cancel'){
       await new Promise((resolve,reject)=>options.requiredPlants.addEventListener('abort',()=>reject(options.requiredPlants.reason),{once:true}));
     }
     return Object.assign(view,{dispose(){globalThis.bootHeldAtDispose=globalThis.bootDrawingHeld;globalThis.bootDrawingHeld=false;globalThis.bootDisposals++;}});}`,
   '/bake/runtime.js':`export function mountBake(view,root,options){
     if(view.yardSettling)throw new Error('mounted before the rebuilt yard settled');
     if(root.id&&globalThis.bootSaving)throw new Error('mounted before the old save finished');
     globalThis.bootHeldAtBake=globalThis.bootDrawingHeld;globalThis.bootOptions=options;globalThis.bakeMounts++;
     globalThis.bootControllers.push({root,options});
     let checking=true,settled=false,baked=[],stopped=false,baking=false,saving;
     if(!globalThis.bootCancelJob)setTimeout(async()=>{
       const scenario=globalThis.bootScenario;
       if(scenario==='stopped'){view.bake.stop();return;}
       if(scenario.endsWith('upload after abort')){
         checking=false;baking=true;
         saving=options.api('api/house/bakes/exact-key/0.png',{method:'POST'});
         globalThis.cancelHeartbeat();
         return;
       }
       if(scenario==='restart limit'||root.id===0&&scenario.includes('rebuild')||scenario==='restart cancel'){
         if(scenario==='baking rebuild'||scenario==='two rebuilds'){
           checking=false;baking=true;baked=['one'];await options.onLight({done:1,total:2,baked});
         }
         if(scenario==='saving rebuild'){
           globalThis.bootSaving=true;
           saving=options.api('api/house/bakes/exact-key/0.png',{method:'POST'})
             .then(()=>{globalThis.bootSaving=false;});
         }
         view.yardSettling=true;
         globalThis.replaceRoot(root.id+1);
         if(scenario==='two rebuilds')setTimeout(()=>globalThis.replaceRoot(2),50);
         if(scenario==='restart cancel')globalThis.cancelHeartbeat();
         else setTimeout(()=>{view.yardSettling=false;},80);
         return;
       }
       checking=false;settled=true;globalThis.bootSettled=true;
       baked=options.forceRound?['one','two','one']:globalThis.bootIncomplete?['one','one']:[];
       if (baked.length) options.onLight({done:new Set(baked).size,total:2,baked});
     },300);
     return view.bake = {
       state:()=>({key:'exact-key',done:0,total:0,baked,stale:[],blocked:'',baking,checking,settled,stopped,
         ...(globalThis.bootMismatch?{error:'key-mismatch: runner-key',mismatch:globalThis.bootMismatch}:{})}),
       now(){globalThis.forceRuns++;throw Error('A job must not call now');},
       start(){globalThis.bootRetries++;},
       cancel(){baked=['one'];globalThis.bootCancels++;},stop(){stopped=true;checking=false;return saving;}
     };
   }`,
   '/bake/lightmap_material.js':`throw Error('runner must not import loadAtlas pre-check');`,
   '/bake/key_inputs.js':`throw Error('runner must not import keyInputs pre-check');`,
   '/twin_library.js':`export const base=()=>globalThis.window.chfBase;export function refreshMaterials(){}`
  };
  if(u==='runner-test:three')return {format:'module',shortCircuit:true,source:'export class ImageLoader {load(){}}'};
  for(const [ending,source] of Object.entries(sources))if(u.endsWith(ending))return {format:'module',shortCircuit:true,source};
  return n(u,c);
 },resolve(s,c,n){if(s==='three')return {url:'runner-test:three',shortCircuit:true};return n(s,c);}});
 const progress=[],status={};globalThis.bootMounts=mounts;globalThis.bootDisposals=0;globalThis.bakeMounts=0;
 globalThis.bootScenario=scenario;globalThis.bootControllers=[];globalThis.bootSaving=false;
 globalThis.forceRuns=0;globalThis.bootRetries=0;globalThis.bootCancels=0;globalThis.bootHouseReady=null;
 globalThis.bootDrawingHeld=false;
 globalThis.bootCancelJob=scenario==='cancel';globalThis.bootSettled=false;globalThis.bootIncomplete=scenario==='incomplete';
 globalThis.window={chfBase:'../../',chfRunnerVersion:'rendered-version'};globalThis.document={getElementById:id=>id==='runner-status'?status:{style:{}},createElement:()=>({getContext:()=>({RENDERER:1,getExtension:()=>null,getParameter:()=> 'ANGLE NVIDIA'})})};
 globalThis.location={href:base+'house/twin/bake-runner?runner_code=once&runner=pc-test',reload(){reloads++;}};
 globalThis.history={replaceState(a,b,u){location.href=u;}};const items=new Map();globalThis.sessionStorage={getItem:k=>items.get(k),setItem:(k,v)=>items.set(k,v),removeItem:k=>items.delete(k)};
 if(scenario==='normal')items.set('chf.bake-runner.error','HTTP 409: api/house/bake-queue/jobs/runner-update/house');
 let uploadResolved=false,uploadSignal,releaseUpload,gracePeriods=[];
 globalThis.fetch=async(u,i)=>{
  assert.equal(i.credentials,'same-origin');if(i.headers)headers.push(i.headers.get('X-Runner-Token'));const p=String(u);urls.push(p);
  if(p.endsWith('/claim')){claimBody=JSON.parse(i.body);return response({job});}if(p.endsWith('/house'))return response(house);
  if(p.endsWith('/finish'))finished=JSON.parse(i.body);
  if(p.endsWith('/progress'))progress.push(JSON.parse(i.body));
  if(p.endsWith('/kit/kit'))return response({manifest:{}});
  if(p.endsWith('/progress')&&(scenario==='cancel'&&globalThis.bakeMounts||cancelRequested))return response({cancel:true});
  if(p.endsWith('/0.png')){
   uploadSignal=i.signal;
   return new Promise(resolve=>{
    releaseUpload=()=>{uploadResolved=true;resolve(response({}));};
    if(scenario==='saving rebuild')nativeTimeout(()=>{clock+=10000;releaseUpload();},10);
   });
  }
  if(p.endsWith('/bakes/exact-key')){
   assert.equal(globalThis.bootSettled,true,'read the manifest only after the run settles');
   manifestReads.push(clock);return response({complete:scenario!=='incomplete'});
  }
  return response({});
 };
 const nativeNow=Date.now,nativeTimeout=globalThis.setTimeout,nativeInterval=globalThis.setInterval,
  nativeClear=globalThis.clearInterval,nativeClearTimeout=globalThis.clearTimeout;
 let cancelRequested=false;
 globalThis.setInterval=fn=>{globalThis.cancelHeartbeat=()=>{cancelRequested=true;clock+=2001;fn();};return 1;};globalThis.clearInterval=()=>{};
 if(scenario==='cancel'){globalThis.setInterval=nativeInterval;globalThis.clearInterval=nativeClear;}
 Date.now=()=>clock;globalThis.setTimeout=(fn,ms)=>{
  // House bodies are consumed by the real stream readers within this test.
  if(ms===60000)return nativeTimeout(fn,ms);
  if(ms===30000){
   if(!abortingSave)return nativeTimeout(fn,ms);
   gracePeriods.push(ms);
   if(scenario==='slow upload after abort')nativeTimeout(()=>{clock+=10000;releaseUpload();},10);
   return nativeTimeout(()=>{clock+=ms;fn();},30);
  }
  clock+=ms;queueMicrotask(fn);return 0;
 };
 let watchdog;
 const mounted=new Promise(resolve=>globalThis.bootHouseMounted=resolve);
 try{
  const boot=bootRunner();
  await mounted;
  assert.equal(globalThis.bakeMounts,0);assert.equal(globalThis.bootDrawingHeld,false);globalThis.bootHouseReady();
  if(scenario==='plant cancel')globalThis.cancelHeartbeat();
  if(abortingSave)await Promise.race([boot,new Promise((_,reject)=>{
   watchdog=nativeTimeout(()=>reject(new Error('runner is still waiting for the upload')),1000);
  })]);
  else await boot;
 }finally{nativeClearTimeout(watchdog);Date.now=nativeNow;globalThis.setTimeout=nativeTimeout;globalThis.setInterval=nativeInterval;globalThis.clearInterval=nativeClear;}
 if(abortingSave){
  assert.deepEqual(gracePeriods,[30000]);assert.equal(globalThis.bakeMounts,1);
  assert.equal(uploadResolved,scenario==='slow upload after abort');
  assert.equal(uploadSignal.aborted,scenario==='hung upload after abort');
  if(uploadSignal.aborted){
   const requests=urls.length;
   await assert.rejects(globalThis.bootOptions.api('api/house/bakes/exact-key',{method:'PUT'}),{name:'AbortError'});
   assert.equal(urls.length,requests);
  }
  assert.equal(finished.ok,false);assert.equal(reloads,1);
  return;
 }
 if(scenario==='plant cancel'){assert.equal(finished.ok,false);assert.equal(finished.error,undefined);assert.equal(globalThis.bakeMounts,0);return;}
 assert.equal(reloads,1);assert.equal(globalThis.bootDisposals,1);assert.equal(mounts[0].tier,'max');
 const {page_id, ...claim} = claimBody;
 assert.match(page_id, /^[0-9a-f]{32}$/);
 assert.deepEqual(claim, {runner:'pc-test',version:'rendered-version',kinds:['lightmap','cooked']});
 if(scenario==='normal')assert.equal(items.has('chf.bake-runner.error'),false);
 assert.equal(globalThis.bootHeldAtBake,true);assert.equal(globalThis.bootHeldAtDispose,true);
 assert.equal(globalThis.bootDrawingHeld,false);assert.equal(globalThis.bootOptions.unattended,true);
 for(const name of ['plan','round','site','stage'])assert.deepEqual(mounts[0][name],house[name]);
 assert.equal(globalThis.bootOptions.mode,'auto');assert.equal(globalThis.bootOptions.expectedKey,job.key);
 assert.equal(mounts[0].liveUpdates,false);
 if(restarting||scenario==='stopped'){
  if(scenario==='saving rebuild'){
   assert.equal(uploadResolved,true);assert.equal(uploadSignal.aborted,false);assert.deepEqual(gracePeriods,[]);
  }
  const ids=globalThis.bootControllers.map(c=>c.root.id);
  assert.deepEqual(ids,scenario==='restart limit'?[0,1,2,3,4,5]:scenario==='two rebuilds'?[0,2]:
   ['restart cancel','stopped'].includes(scenario)?[0]:[0,1]);
  for(const {options} of globalThis.bootControllers){
   const first=globalThis.bootControllers[0].options;
   for(const k of ['jobId','forceRound','expectedKey','beginCommit'])assert.equal(options[k],first[k]);
   assert.equal(options.jobId,job.id);assert.equal(options.forceRound,force?job.id:null);
  }
  const failure={'restart limit':'The house kept changing during the bake. Try again.','stopped':'The PC bake stopped before it finished.'}[scenario];
  assert.equal(finished.error,failure);
  assert.equal(finished.ok,!failure&&scenario!=='restart cancel');
  for(const p of progress){
   assert.ok(p.done<=p.total);
   if(p.baked_ids)assert.equal(p.baked,new Set(p.baked_ids).size);
  }
  if(finished.ok){assert.deepEqual(finished.baked_ids,['one','two']);assert.equal(finished.baked,2);}
  return;
 }
 assert.equal(mounts[0].kit.bakeOnly,true);
 assert.deepEqual(await (await globalThis.bootOptions.api('api/house/live?draft=1')).json(),house.live);
 assert.ok(headers.every(h=>h===null));assert.ok(!location.href.includes('runner_code'));assert.equal(items.has('chf.bake-runner.token'),false);
 assert.equal(globalThis.bootOptions.forceRound,force?job.id:null);
 assert.equal(globalThis.forceRuns,0);
 assert.equal(manifestReads.length,scenario==='mismatch'||scenario==='cancel'?0:scenario==='incomplete'?2:1);
 if(scenario==='incomplete')assert.ok(manifestReads[1]-manifestReads[0]>=1000);
 assert.equal(globalThis.bootRetries,scenario==='incomplete'?1:0);
 assert.equal(globalThis.bootCancels,scenario==='cancel'?1:0);
 assert.equal(finished.baked,force?2:['cancel','incomplete'].includes(scenario)?1:0);
 assert.deepEqual(finished.baked_ids,force?['one','two']:['cancel','incomplete'].includes(scenario)?['one']:[]);
 if(force)assert.ok(progress.some(p=>JSON.stringify(p.baked_ids)==='["one","two"]'));
 assert.equal(finished.ok,scenario==='normal'||force);
 if(scenario==='incomplete')assert.equal(finished.error,'The PC bake did not finish every light.');
 if(scenario==='mismatch'){assert.equal(finished.error,'key-mismatch: runner-key');assert.deepEqual(finished.mismatch,globalThis.bootMismatch);assert.equal(finished.ok,false);}
 assert.ok(urls.every(u=>!u.includes('api/house/live')&&!u.includes('api/house/twin/weather-state')&&!u.includes('api/stream')));
});
await test('real catalogue watchers skip streams on runner and retain defaults',async()=>{
 const {watchMaterialCatalogue}=await import(pathToFileURL(process.cwd()+'/static/twin/material_watch.js'));
 const {watchPlantSpecies}=await import(pathToFileURL(process.cwd()+'/static/twin/plant_watch.js'));
 const {watchPlantMixes}=await import(pathToFileURL(process.cwd()+'/static/twin/plant_mix_watch.js'));
 globalThis.window=Object.assign(new EventTarget(),{chfBase:'../../'});globalThis.document=new EventTarget();location.search='';
 let streams=0;globalThis.EventSource=class{constructor(){streams++;}close(){}};
 const api=async()=>response({revision:1,entries:{},species:{},mixes:{}});
 for(const stream of [false,undefined]){
  const view={materialManifest:{},refreshMaterials:async()=>{},refreshPlants:async()=>{},render(){}};
  const options={api,...(stream===false?{stream}: {})};
  const material=watchMaterialCatalogue(view,options),plants=watchPlantSpecies(view,options),mixes=watchPlantMixes(view,options);
  try{await material.check();await Promise.all([plants.ready,mixes.ready]);assert.equal(streams,stream===false?0:1);assert.deepEqual(view.plantMixes,{});}
  finally{material.stop();plants.stop();mixes.stop();}
 }
});
await test('required plant reads retry, reject after three tries and cancel during the wait',async()=>{
 const nativeTimeout=AbortSignal.timeout,nativeTimer=globalThis.setTimeout;
 const keepAlive=nativeTimer(()=>{},10000);
 const deadlines=[],delays=[];
 let releaseDeadline,releaseDelay;
 AbortSignal.timeout=ms=>{deadlines.push(ms);const c=new AbortController();releaseDeadline=()=>c.abort(new DOMException("Timed out","TimeoutError"));return c.signal;};
 globalThis.setTimeout=(fn,ms,...args)=>{
  if(ms===2000){delays.push(ms);if(releaseDelay){queueMicrotask(releaseDelay);return 0;}return nativeTimer(fn,0,...args);}
  return nativeTimer(fn,ms,...args);
 };
 globalThis.window=new EventTarget();globalThis.document=new EventTarget();
 const {watchPlantSpecies}=await import(pathToFileURL(process.cwd()+'/static/twin/plant_watch.js'));
 const {watchPlantMixes}=await import(pathToFileURL(process.cwd()+'/static/twin/plant_mix_watch.js'));
 try{
  for(const [watch,key] of [[watchPlantSpecies,'species'],[watchPlantMixes,'mixes']]){
   for(const variant of ['success','failure','cancel','cancel delay','401','403']){
    let calls=0;deadlines.length=delays.length=0;const controller=new AbortController();
    releaseDelay=variant==='cancel delay'?()=>controller.abort():null;
    const data={[key]:{},revision:1},view={refreshPlants:()=>assert.fail('must finish before building')};
    const watcher=watch(view,{stream:false,required:controller.signal,api:async()=>{
     calls++;
     if(variant==='success'&&calls===3)return response(data);
     if(variant==='401'||variant==='403')return response({},Number(variant));
     if(variant==='cancel delay')return response({},503);
     if(variant==='cancel')queueMicrotask(()=>controller.abort());
     else if(calls===1)queueMicrotask(()=>releaseDeadline());
     if(calls===1)return new Promise(()=>{});
     return response({},503);
    }});
    try{
     if(variant==='failure')await assert.rejects(watcher.ready,{message:'Could not load the plants for this house. Try the bake again.'});
     else if(variant.startsWith('cancel'))await assert.rejects(watcher.ready,{name:'AbortError'});
     else await watcher.ready;
     assert.equal(calls,variant==='success'||variant==='failure'?3:1);
     assert.deepEqual(deadlines,Array(calls).fill(30000));
     assert.equal(delays.length,calls===3?2:variant==='cancel delay'?1:0);
     if(variant==='success'){
      window.dispatchEvent(new Event('focus'));
      document.dispatchEvent(new Event('chf-server-update'));
      document.dispatchEvent(new Event(`chf-plant-${key}`));
      await watcher.check();
      assert.equal(calls,3,'required catalogue stays fixed after its first successful read');
     }
    }finally{watcher.stop();}
   }
   deadlines.length=0;let calls=0;
   queueMicrotask(()=>releaseDeadline());
   const ordinary=watch({refreshPlants:()=>assert.fail('must finish before building')},
    {stream:false,api:()=>{calls++;return new Promise(()=>{});}});
   try{await ordinary.ready;assert.equal(calls,1);assert.deepEqual(deadlines,[3000]);}
   finally{ordinary.stop();}
  }
 }finally{clearTimeout(keepAlive);AbortSignal.timeout=nativeTimeout;globalThis.setTimeout=nativeTimer;}
});
await test('both plant watchers log one invalid catalogue error until a good read',async()=>{
 globalThis.window=new EventTarget();globalThis.document=new EventTarget();
 const {watchPlantSpecies}=await import('./static/twin/plant_watch.js');
 const {watchPlantMixes}=await import('./static/twin/plant_mix_watch.js');
 const log=console.error, errors=[];
 console.error=(...args)=>errors.push(args.join(' '));
 try {
  for(const [watch,key,label] of [[watchPlantSpecies,'species','Plant species'],[watchPlantMixes,'mixes','Plant mixes']]){
   errors.length=0;
   const invalid={revision:1,[key]:{sample:{id:'sample'}}};
   let next=invalid;
   const view={refreshPlants(){}};
   const watcher=watch(view,{stream:false,api:async()=>response(next)});
   try {
    await watcher.ready;
    await watcher.check();
    assert.equal(errors.length,1);
    assert.match(errors[0],new RegExp(label+' catalogue rejected:.*integer revision'));
    next={revision:1,[key]:{}};
    await watcher.check();
    next=invalid;
    await watcher.check();
    assert.equal(errors.length,2);
   } finally { watcher.stop(); }
  }
 } finally { console.error=log; }
});
const {localBakeBridge} = await import('./static/twin/baked/bake_job.js');
function bakedHarness(options = {}) {
 const id = 'a'.repeat(16), bakedKey = 'b'.repeat(32), events = [], statuses = [], storage = new Map();
 const job = {id, round: 7, kind: 'baked', state: 'running', claimed_by: 'pc'};
 const secret = 'S'.repeat(43);
 storage.set('chf.bake-runner.bridge', JSON.stringify({port: 8080, secret}));
 storage.set('chf.bake-runner.baked-message:' + id, 'Scene export reported 1 problem.');
 const updateStorage = {getItem: key => storage.get(key), setItem: (k,v) => storage.set(k,v), removeItem: k => storage.delete(k)};
 let committed = false, state = options.resume || null, deletes = 0, now = 0;
 let health = 0, commit = 0, pollLoss = options.pollLoss, exportFailures = options.exportFailures;
 let putLosses = options.putLosses ?? Number(!!options.putLost), received = false, openLost = options.openLost;
 let finishOffline = options.finishOffline;
 const snapshot = () => state && {id, state, done: +(state === 'receiving' ? received : ['baked','done'].includes(state)), total: 1,
   bakedKey, error: state === 'failed' ? 'Blender failed to finish.' : null};
 const bridge = localBakeBridge(updateStorage, async (url, init) => {
   const path = new URL(url).pathname;
   assert.equal(init.headers['X-Bridge-Secret'], secret);
   assert.equal(init.credentials, 'omit');
   assert.equal(new URL(url).hostname, '127.0.0.1');
   events.push([init.method + ' ' + path]);
   if (path === '/') {
     if (++health <= (options.healthFailures || 0)) throw new TypeError('lost');
     return response({baker: options.baker || 'ready', scripts: options.digest || 'current', job: snapshot()});
   }
   if (init.method === 'DELETE') {
     if (++deletes <= (options.deleteFailures || 0)) throw new TypeError('lost');
     state = null;
     return new Response(null, {status: 204});
   }
   if (init.method === 'PUT') {
     if (putLosses-- > 0) {
       now += options.putTime ?? 0;
       if (!putLosses && options.lastPutStored) received = true;
       throw new TypeError('lost');
     }
     received = true;
     return new Response(null, {status: 204});
   }
   if (path.endsWith('/bake')) { state = 'baking'; if (options.bakeLost) throw new TypeError('lost'); return response({}, 202); }
   if (path.endsWith('/upload')) { assert.ok(committed); state = 'uploading'; if (options.uploadLost) throw new TypeError('lost'); return response({}, 202); }
   if (init.method === 'POST') {
     if (openLost === 'before') { openLost = false; throw new TypeError('lost'); }
     state = 'receiving';
     if (openLost === 'after') { openLost = false; throw new TypeError('lost'); }
     return response({}, 201);
   }
   if (!state) return response({}, 404);
   if (options.gone && state === 'baking') throw new TypeError('gone');
   if (state === 'baking' && pollLoss-- > 0) throw new TypeError('lost');
   const answer = snapshot();
   if (state === 'baking') state = options.failed ? 'failed' : 'baked';
   if (state === 'uploading') state = 'done';
   return response(answer);
 });
 const api = async (path, init) => {
   const tail = path.split('/').at(-1), body = init.body && JSON.parse(init.body);
   events.push([tail, body]);
   if (tail === 'bake-queue') return response({active: options.unowned ? null : job});
   if (tail === 'claim') return response({job: options.idle || options.unowned || options.baker || options.digest ? null : job});
   if (tail === 'house') return response(house);
   if (tail === 'progress') {
     if (body.phase === 'baked:export' && exportFailures-- > 0) return response({}, 503);
     if (options.lostClaim && body.phase === 'baked:light') return response({}, 409);
     events.push(['confirmed', body.phase]);
     return response({cancel: options.cancelAfter && committed});
   }
   if (tail === 'begin-commit') {
     if (++commit <= (options.commitFailures || 0)) return response({}, 503);
     if (options.commitLost) return response({}, 409);
     committed = !options.cancelBefore;
     return response({commit: committed});
   }
   if (tail === 'finish') return finishOffline ? response({}, 503) : response({state: body.ok ? 'done' : 'failed', message: body.message});
   assert.fail(path);
 };
 const newPage = () => createRunner({api, runner:'pc', bridge, bakerScripts:'current', updateStorage,
   sleep: async ms => {now += ms;}, now: () => now, status: text => statuses.push(text), reload() {},
   mount: async (_h, _api, _files, _signal, kind) => {
     assert.equal(kind, 'baked'); events.push(['mount']);
     return {view: {ready:true}, dispose: () => events.push(['dispose'])};
   },
   exportBaked: async () => {
     assert.equal(events.filter(([event]) => event === 'confirmed').at(-1)?.[1], 'baked:export');
     events.push(['export']);
     return {files: {'scene.json': new Uint8Array(8)}, message:'Scene export reported 1 problem.'};
   },
   bake: () => assert.fail('Tried a lamp bake for finished light'),
 });
 return {runner:newPage(), newPage, events, statuses, id, bakedKey, reconnect: () => { finishOffline = false; },
   now: () => now, finish: () => events.find(([e]) => e === 'finish')?.[1]};
}
await test('export waits for the app to acknowledge its phase even after a recent heartbeat', async () => {
 const h = bakedHarness({exportFailures: 2}); await h.runner.step();
 assert.equal(h.events.filter(([event, state]) => event === 'progress' && state.phase === 'baked:export').length, 3);
 assert.ok(h.events.findIndex(([event, phase]) => event === 'confirmed' && phase === 'baked:export') <
   h.events.findIndex(([event]) => event === 'export'));
 assert.ok(h.finish().ok);
});
await test('three unreachable bridge checks allow a lamp claim and the next healthy check restores finished light', async () => {
 const h = bakedHarness({healthFailures: 3, idle: true});
 for (let i = 0; i < 2; i++) await h.runner.step();
 assert.equal(h.events.some(([event]) => event === 'claim'), false);
 await h.runner.step(); await h.runner.step();
 assert.deepEqual(h.events.filter(([event]) => event === 'claim').map(([, {page_id, ...body}]) => body), [
   {runner:'pc', kinds:['lightmap','cooked']}, {runner:'pc', kinds:['lightmap','baked','cooked'], baker:'ready'},
 ]);
});
await test('finished light retries commit through an app outage, and honours Cancel and a lost claim', async () => {
 for (const [end, ok] of [[{}, true], [{cancelBefore:true}, false], [{commitLost:true}, undefined]]) {
   const h = bakedHarness({commitFailures: 8, ...end}); await h.runner.step();
   assert.equal(h.events.filter(([event]) => event === 'begin-commit').length, 9);
   assert.equal(h.finish()?.ok, ok);
 }
});
await test('lost bridge POST replies and polls recover by reading state without sending the POST twice', async () => {
 const h = bakedHarness({bakeLost:true, uploadLost:true, pollLoss: 3}); await h.runner.step();
 const path = '/jobs/' + h.id;
 for (const suffix of ['/bake', '/upload']) {
   const posts = h.events.filter(([event]) => event === 'POST ' + path + suffix);
   assert.equal(posts.length, 1);
   assert.equal(h.events[h.events.indexOf(posts[0]) + 1][0], 'GET ' + path);
 }
 assert.ok(h.finish().ok);
});
await test('uploaded bridge job survives an undelivered finish and reports after reload with no second bake', async () => {
 const h = bakedHarness({finishOffline:true});
 assert.equal(await h.runner.step(), 'reload');
 assert.ok(h.now() >= 300000);
 assert.equal(h.events.some(([event]) => event.startsWith('DELETE ')), false);
 h.reconnect(); await h.newPage().step();
 assert.equal(h.events.filter(([event]) => event === 'claim').length, 1);
 assert.equal(h.events.filter(([event]) => event === 'export').length, 1);
 assert.equal(h.events.filter(([event]) => event === 'finish').at(-1)[1].bakedKey, h.bakedKey);
 assert.ok(h.events.some(([event]) => event.startsWith('DELETE ')));
});
await test('finished light retries a lost file receipt and releases the mount before Blender', async () => {
 const h = bakedHarness({putLost:true});
 await h.runner.step();
 const events = h.events.map(([e]) => e), path = '/jobs/' + h.id;
 assert.equal(events.filter(e => e === 'PUT ' + path + '/scene.json').length, 2);
 assert.ok(events.indexOf('GET ' + path) < events.lastIndexOf('PUT ' + path + '/scene.json'));
 assert.ok(events.indexOf('dispose') < events.indexOf('POST ' + path + '/bake'));
 assert.ok(events.indexOf('begin-commit') < events.indexOf('POST ' + path + '/upload'));
 assert.deepEqual(h.finish(), {runner:'pc', ok:true, bakedKey:h.bakedKey, message:'Scene export reported 1 problem.'});
 assert.ok(h.statuses.some(text => text.startsWith('Baking finished light')));
});
await test('finished light recovers a lost declaration and repeated losses on the same file', async () => {
 for (const openLost of ['before', 'after']) {
   const h = bakedHarness({openLost, putLosses:3, lastPutStored:true});
   await h.runner.step();
   const calls = h.events.map(([event]) => event), path = '/jobs/' + h.id;
   assert.equal(calls.filter(call => call === 'POST ' + path).length, openLost === 'before' ? 2 : 1);
   assert.equal(calls.filter(call => call === 'PUT ' + path + '/scene.json').length, 3);
   assert.equal(calls.filter(call => call === 'POST ' + path + '/bake').length, 1);
   assert.equal(h.finish().bakedKey, h.bakedKey);
   assert.ok(h.now() < 60000);
 }
 const slow = bakedHarness({putLosses:1, putTime:100000});
 await slow.runner.step();
 assert.equal(slow.finish().bakedKey, slow.bakedKey);
 const offline = bakedHarness({putLosses:100});
 await offline.runner.step();
 assert.match(offline.finish().error, /local bake bridge/);
 assert.ok(offline.now() >= 60000 && offline.now() < 65000);
 assert.ok(!offline.events.some(([event]) => event.endsWith('/bake')));
});
await test('no Blender and mismatched launcher scripts claim lamp and cooked jobs', async () => {
 for (const [options, baker] of [[{baker:'no-blender'},'no-blender'], [{digest:'old'},'old-launcher']]) {
   const h = bakedHarness(options); await h.runner.step();
   const [, {page_id, ...claim}] = h.events.find(([e]) => e === 'claim');
   assert.deepEqual(claim, {runner:'pc', baker, kinds:['lightmap','cooked']});
 }
});
await test('bridge gone and Blender failure finish with a plain error', async () => {
 for (const [options, error] of [[{gone:true},/local bake bridge/], [{failed:true},/Blender failed/]]) {
   const h = bakedHarness(options); await h.runner.step();
   assert.equal(h.finish().ok, false);
   assert.match(h.finish().error, error);
   if (options.gone) assert.ok(h.now() >= 60000);
 }
});
await test('Cancel before saving deletes the Blender job and late Cancel finishes it', async () => {
 const early = bakedHarness({cancelBefore:true}); await early.runner.step();
 assert.equal(early.finish().ok, false);
 assert.equal(early.events.some(([e]) => e.endsWith('/upload')), false);
 assert.ok(early.events.findIndex(([e]) => e.startsWith('DELETE ')) < early.events.findIndex(([e]) => e === 'finish'));
 const late = bakedHarness({cancelAfter:true}); await late.runner.step();
 assert.equal(late.finish().ok, true);
});
await test('reloading resumes a baking, baked, uploading or done job without mounting or claiming', async () => {
 for (const resume of ['baking', 'baked', 'uploading', 'done']) {
   const h = bakedHarness({resume});
   await h.runner.step();
   assert.ok(h.finish().ok, resume);
   assert.match(h.finish().message, /1 problem/);
   assert.equal(h.events.some(([e]) => ['claim','mount','house'].includes(e)), false, resume);
 }
});
await test('reloading reports an existing failed bridge job without claiming it again', async () => {
 const h = bakedHarness({resume:'failed'}); await h.runner.step();
 assert.equal(h.finish().ok, false);
 assert.equal(h.finish().error, 'Blender failed to finish.');
 assert.equal(h.events.some(([event]) => ['claim','mount','house'].includes(event)), false);
});
await test('an orphan and a lost claim retry deletion before another claim', async () => {
 for (const options of [{resume:'baking',unowned:true}, {lostClaim:true}]) {
   const h = bakedHarness({...options, deleteFailures:2});
   const deletes = () => h.events.filter(([e]) => e.startsWith('DELETE ')).length;
   const claims = () => h.events.filter(([e]) => e === 'claim').length;
   await h.runner.step(); const initial = claims();
   await h.runner.step(); assert.equal(claims(), initial); assert.equal(deletes(), 2);
   await h.runner.step(); assert.equal(claims(), initial + 1); assert.ok(deletes() >= 3);
 }
});
console.log(`${passed}/${ran} passed`);process.exitCode=passed===ran?0:1;
'''

if __name__ == '__main__':
    result = subprocess.run(['node', '--input-type=module', '-'], input=DRIVER,
                            text=True, cwd=Path(__file__).resolve().parents[1])
    raise SystemExit(result.returncode)
