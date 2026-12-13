"""Editor queue actions and publish chip with fake HTTP/runtime, real modules."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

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
assert.deepEqual(JSON.parse(calls.find(c=>c[1].method==='POST')[1].body),{round:2,key:'atlas-key',publish:false});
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
let listener,job=null,enqueues=[],refreshes=0,cancels=[],instantPosts=[],remoteConnected=true,snapshot={current_round:2,lighting:'new',published:{matches:false,lighting:'old'}};
const remote={connected:()=>remoteConnected,active:()=>['queued','running'].includes(job?.state)?job:null,enqueue:async(...args)=>{enqueues.push(args);job={id:'publish',round:2,publish:true,state:'queued',progress:{done:0,total:3}};listener({active:job,recent:[]});return job;},cancel:async id=>cancels.push(id),subscribe:fn=>{listener=fn;return()=>{listener=null;};}};
const host=document.createElement('div');document.body.append(host);
const chip=createStatusChip(host,{queue:remote,getSnapshot:()=>snapshot,getRuntime:()=>runtime,refresh:async()=>refreshes++,post:async(...args)=>instantPosts.push(args)});
const button=label=>host.querySelectorAll('button').find(b=>b.textContent===label);
button('Publish').click();await flush();assert.deepEqual(enqueues,[[2,'atlas-key',true]]);assert.equal(starts,1);
assert.match(host.textContent,/Publishing on the PC: baking 0 of 3/);
job={...job,state:'running',progress:{done:2,total:3}};listener({active:job,recent:[]});assert.match(host.textContent,/baking 2 of 3/);
button('Cancel').click();await flush();assert.deepEqual(cancels,['publish']);
job={...job,state:'done',publish_result:'published'};listener({active:null,recent:[job]});await flush();assert.equal(refreshes,1);
listener({active:null,recent:[job]});await flush();assert.equal(refreshes,1,'terminal updates handled once');
job={...job,id:'failed',state:'failed',error:'PC lost its GPU'};listener({active:null,recent:[job]});assert.match(host.textContent,/PC lost its GPU/);
job={...job,id:'skipped',state:'done',error:null,publish_result:'skipped-draft-changed'};listener({active:null,recent:[job]});assert.match(host.textContent,/skipped-draft-changed/);
job=null;runtime.state=()=>({complete:true,key:'fresh-key'});chip.update({});
button('Publish').click();await flush();assert.deepEqual(instantPosts.pop(),['publish',{round:2,key:'fresh-key'}]);assert.equal(enqueues.length,1);
runtime.state=()=>({});snapshot.lighting='old';chip.update({});button('Publish').click();await flush();
assert.deepEqual(instantPosts.pop(),['publish',{round:2,key:null}]);assert.equal(enqueues.length,1);
snapshot.lighting='new';remoteConnected=false;chip.update({});button('Publish').click();await flush();
assert.equal(starts,2,'disconnected Publish starts the existing in-tab flow');assert.equal(enqueues.length,1);
chip.dispose();assert.equal(listener,null);console.log('PASS PC Publish, progress, Cancel, completion and errors');process.exit(0);
"""

if __name__ == '__main__':
    code, output = run_node(PRELUDE + DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    raise SystemExit(code)
