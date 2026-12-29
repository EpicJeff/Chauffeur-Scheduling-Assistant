"""Review regressions: real modules, invented data, deterministic inactivity clocks."""
import os
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from test_twin_baked_layout_js import run, PREFIX, ROOT
from test_twin_baked_loading_js import _setup

DAYLIGHT_REDRAW = r"""
const h=harness();h.dayReady=false;
await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
// The first sum is complete before daylight marks its tiles for redraw.
h.ready=false;h.dayReady=true;await h.tick();
for(let i=0;i<10;i++) {
 await advance(20000);h.tile();await h.tick();
 assert.equal(h.viewer.status().state,'loading','daylight redraw progress keeps loading alive');
}
h.ready=true;await h.tick();assert.equal(h.viewer.status().state,'ready');h.viewer.dispose();
console.log('PASS daylight redraw: ten tiles over 200 seconds after the first sum settled');
"""

LAST_REFRESH = r"""
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(url.endsWith('/twin_library.js'))return {...loaded,source:loaded.source.toString()+'\nexport {recordRefreshes};'};
 return loaded;
}});
const {loadModel,disposeObject,forgetImport,recordRefreshes}=await import(file('static/twin/twin_library.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
GLTFLoader.prototype.loadAsync=async()=>({scene:new THREE.Group().add(new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial()))});
const nativeSet=globalThis.setTimeout,nativeClear=globalThis.clearTimeout;
const pending=new Map();let serial=0;
globalThis.setTimeout=(fn,ms,...args)=>[30000,60000,120000].includes(ms)?(pending.set(++serial,fn),serial):nativeSet(fn,ms,...args);
globalThis.clearTimeout=id=>pending.has(id)?pending.delete(id):nativeClear(id);
const flush=async()=>{for(let i=0;i<60;i++)await Promise.resolve();};
const failures=[];
for(const success of [true,false]) {
 const id='invented-last-refresh-'+success,controllers=[new AbortController(),new AbortController()];
 const record={id,model:'fallback.glb',files:{'fallback.glb':true},parts:[]};
 let reads=0,finish;const late=[[],[]],models=[];
 globalThis.fetch=async()=>{reads++;if(reads<4)throw Error('invented offline');return await new Promise((resolve,reject)=>finish=()=>success?
   resolve({ok:true,json:async()=>({...record,model:'real.glb',files:{'real.glb':true}})}):reject(Error('invented third refresh failed')));};
 try {
  const load=i=>loadModel(id,{manifest:{[id]:record}},m=>{late[i].push(m);},{signal:controllers[i].signal});
  models.push(await load(0));
  for(let i=0;i<3;i++) {
   const [key,fn]=pending.entries().next().value;pending.delete(key);fn();await flush();
  }
  const refresh=recordRefreshes.get(id);assert.equal(refresh.attempts,3);assert(refresh.inFlight);
  models.push(await load(1));
  const owners=[...refresh.owners];
  // Resolve even if registration is wrong, so neither case leaves a held read.
  finish();await flush();
  assert.equal(owners.length,2,'both houses watch the third refresh');
  assert.equal(refresh.owners.size,0,'both watchers released after success or terminal failure');
  assert.equal(refresh.inFlight,false);assert.equal(pending.size,0);
  if(success) {
   assert.deepEqual(late.map(x=>x.length),[1,1],'both houses receive the real model');
   assert(late.every(x=>x[0].userData.modelRecord.model==='real.glb'));
  } else assert.deepEqual(late.map(x=>x.length),[0,0]);
  console.log('PASS third refresh '+(success?'success replaces both houses':'failure releases both houses'));
 } catch(error) {failures.push(String(success));console.error(error);}
 finally {
  controllers.forEach(c=>c.abort());models.concat(...late).forEach(disposeObject);forgetImport(id);pending.clear();
 }
}
globalThis.setTimeout=nativeSet;globalThis.clearTimeout=nativeClear;
assert.deepEqual(failures,[]);
"""

LINKS = r"""
// Expose the existing helper only in this Node module instance.
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(url.endsWith('/baked/frame.js'))return {...loaded,source:loaded.source.toString()+'\nexport {warmPrograms};'};
 return loaded;
}});
const {warmPrograms}=await baked('frame');
for(const mode of ['warmup','async'])for(const stalled of [false,true]) {
 let at=0,last=0,links=0,aborted=false,seq=0;const timers=new Map(),pending=[];
 const nativeSet=globalThis.setTimeout,nativeClear=globalThis.clearTimeout;
 globalThis.setTimeout=(f,ms)=>{timers.set(++seq,{f,at:at+ms});return seq;};
 globalThis.clearTimeout=id=>timers.delete(id);
 const materials=Array.from({length:4},(_,i)=>new THREE.MeshBasicMaterial({side:i}));
 for(const m of materials)m.userData.bakedFrame=true;
 const batches=materials.map(material=>({mesh:new THREE.Mesh(new THREE.BoxGeometry(),material)}));
 const renderer=mode==='warmup'?{
   shadowMap:{enabled:false},getRenderTarget:()=>null,
   *createProgramWarmup(){for(let i=0;i<4;i++)yield {isReady:()=>!stalled&&at>=(i+1)*50000,getUniforms(){}};}
 }:{compileAsync(){return new Promise(resolve=>pending.push(resolve));}};
 let done=false;
 const result=warmPrograms(renderer,new THREE.Scene(),new THREE.PerspectiveCamera(),batches,
  {due:()=>false,yield:async()=>{}},()=>aborted,new Set(),()=>{links++;last=at;}).then(()=>done=true);
 for(let i=0;i<30&&!done&&!aborted;i++){
   at+=10000;
   if(!stalled&&at%50000===0)pending.shift()?.();
   for(const [id,t]of [...timers])if(t.at<=at){timers.delete(id);t.f();}
   for(let j=0;j<20;j++)await Promise.resolve();
   if(at-last>=120000)aborted=true;
 }
 assert.equal(aborted,stalled,`${mode}: only inactivity expires the deadline`);
 if(!stalled){await result;assert.equal(links,4);assert(at>120000);}
 globalThis.setTimeout=nativeSet;globalThis.clearTimeout=nativeClear;
}
console.log('PASS warmup and compileAsync links: incremental >120 s; stuck 120 s');
"""

BODY = r"""
const {readLoadingBody}=await import(file('static/twin/loading_budget.js'));
for(const stalled of [false,true]){
 let at=0,last=0,count=0,cancelled=false;
 const controller=new AbortController();
 const reader={async read(){at+=stalled?120000:60000;if(at-last>=120000)controller.abort();
  return count++===4?{done:true}:{value:new Uint8Array([count]),done:false};},
  async cancel(){cancelled=true;},releaseLock(){}};
 const read=readLoadingBody({body:{getReader:()=>reader}},{signal:controller.signal,progress:()=>last=at});
 if(stalled){await assert.rejects(read);assert(cancelled);}
 else assert.deepEqual([...new Uint8Array(await read)],[1,2,3,4]);
}
assert.equal((await readLoadingBody({arrayBuffer:async()=>new ArrayBuffer(3)})).byteLength,3);
console.log('PASS body chunks renew progress; stopped body aborts; no-stream fallback');
"""

DOWNLOAD_VIEWER = r"""
for(const stopped of [false,true]) {
 let deliver,cancelled=false;
 const body={getReader:()=>({read:()=>new Promise(r=>deliver=r),async cancel(){cancelled=true;deliver?.({done:true});},releaseLock(){}})};
 const h=harness(body),loading=h.viewer.rebuild({root:h.root,plan:{}});await flush();
 if(stopped){
  await advance(120000);assert.equal(h.viewer.status().step,'failed');assert(cancelled);
 }else{
  for(let i=0;i<4;i++){
   await advance(60000);assert.equal(h.viewer.status().state,'loading');
   deliver({done:false,value:new Uint8Array([i])});await flush();
  }
  deliver({done:true});await loading;await h.tick();assert.equal(h.viewer.status().state,'ready');
 }
 await loading;h.viewer.dispose();
}
console.log('PASS actual points download: four minutes of chunks finish; 120 s stopped body fails');
"""

REUSE = r"""
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
h.a.material={};await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
assert.equal(reused,'accepted chart','finish alone reuses the chart');
nextIdentity='changed world, index, attribute or range';h.a.material={};
await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
assert.equal(reused,null,'viewer rejects a different complete identity');h.viewer.dispose();
console.log('PASS viewer passes the complete stored identity when reusing a receiver');
"""

_download_setup = _setup.replace('function harness(){', 'function harness(body){').replace(
    'return {ok:true,arrayBuffer:', 'return {ok:true,body,arrayBuffer:')
_reuse_setup = ('let reused,nextIdentity="same";\n' + _setup).replace(
    'layoutData,onProgress}', 'layoutData,onProgress,reuseReceiver}').replace(
    'const missingNode=missing',
    'reused=reuseReceiver(a,nextIdentity);const missingNode=missing').replace(
    'return {layoutData:layoutData',
    'return {receivers:new Map([[a,"accepted chart"]]),receiverIdentities:new Map([[a,"same"]]),layoutData:layoutData')

RETAINED = r"""
let h=harness();h.fail=true;
await h.viewer.rebuild({root:h.root,plan:{}});
assert.equal(h.reads,1);assert.equal(h.points,1);
await advance(10000);await advance(60000);
assert.equal(h.reads,1,'decoded layout kept through scheduled retries');
assert.equal(h.points,1);
h.fail=false;await h.viewer.rebuild({root:h.root,plan:{}});
assert.equal(h.reads,2,'decoded layout released after terminal start failure');
assert.equal(h.points,2);h.viewer.dispose();
// A previous rejected layout leaves a geometry-check time behind. It cannot
// make a later terminal start failure retain inputs forever.
const afterRejected=harness();afterRejected.missing='majority';
await afterRejected.viewer.rebuild({root:afterRejected.root,plan:{}});
afterRejected.missing=false;afterRejected.fail=true;
await afterRejected.viewer.rebuild({root:afterRejected.root,plan:{}});
await advance(10000);await advance(60000);
afterRejected.fail=false;await afterRejected.viewer.rebuild({root:afterRejected.root,plan:{}});
assert.equal(afterRejected.reads,2);assert.equal(afterRejected.points,2);afterRejected.viewer.dispose();
console.log('PASS terminal start failure releases decoded inputs, retries retain them');
"""

WATCHERS = r"""
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(url.endsWith('/twin_library.js'))return {...loaded,source:loaded.source.toString()+'\nexport {recordRefreshes};'};
 return loaded;
}});
const {loadModel,disposeObject,forgetImport,recordRefreshes}=await import(file('static/twin/twin_library.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
GLTFLoader.prototype.loadAsync=async()=>({scene:new THREE.Group().add(new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial()))});
globalThis.fetch=async()=>({ok:true,json:async()=>({id:'invented-collected',model:'invented.glb',files:{'invented.glb':true},parts:[]})});
let weak;
await (async()=>{
 const root=new THREE.Group();weak=new WeakRef(root);
 const m=await loadModel('invented-collected',{},model=>{root.add(model);});assert(m);root.add(m);
 disposeObject(root);
})();
for(let i=0;i<12;i++){await new Promise(r=>setTimeout(r,0));globalThis.gc();}
assert.equal(weak.deref(),undefined,'normal record read must release disposed twin');
assert.equal(recordRefreshes.get('invented-collected').owners.size,0);
const nativeSet=globalThis.setTimeout;
globalThis.setTimeout=(f,ms,...args)=>nativeSet(f,[30000,60000,120000].includes(ms)?5:ms,...args);
for(const mode of ['failed','abort','forget','changed']) {
 const id='invented-watch-'+mode,controller=new AbortController();
 const signal=controller.signal,add=signal.addEventListener.bind(signal),remove=signal.removeEventListener.bind(signal);
 const listeners=new Set();
 signal.addEventListener=(name,fn,opts)=>{if(name==='abort')listeners.add(fn);return add(name,fn,opts);};
 signal.removeEventListener=(name,fn)=>{listeners.delete(fn);return remove(name,fn);};
 let reads=0,late=0;
 const record={id,model:'invented.glb',files:{'invented.glb':true},parts:[]};
 globalThis.fetch=async()=>{reads++;if(reads===1||mode==='failed')throw Error('invented offline');return {ok:true,json:async()=>({...record,fix:{turn:90}})};};
 const model=await loadModel(id,{manifest:{[id]:record}},m=>{late++;disposeObject(m);},{signal});
 disposeObject(model);
 // Only count the record watcher: optional model loaders have their own listeners.
 const owners=[...recordRefreshes.get(id).owners];assert.equal(owners.length,1);
 if(mode==='abort')controller.abort();if(mode==='forget')forgetImport(id);
 await new Promise(r=>nativeSet(r,100));
 assert.equal(recordRefreshes.get(id)?.owners.size??0,0);
 assert(!listeners.has(owners[0].abort),'record abort listener removed on every terminal path');
 assert.equal(late,mode==='changed'?1:0);
 if(mode==='failed')assert.equal(reads,4);
 controller.abort();forgetImport(id);
}
globalThis.setTimeout=nativeSet;
console.log('PASS normal read WeakRef collection; bounded failed refresh, abort, forget, late replacement');
"""


def run_gc(script):
    with tempfile.TemporaryDirectory(prefix='a2-review-') as scratch:
        driver = Path(scratch) / 'test.mjs'
        payload = Path(scratch) / 'input.json'
        driver.write_text(PREFIX + script, encoding='utf-8')
        payload.write_text(json.dumps({'root': ROOT.as_posix()}), encoding='utf-8')
        result = subprocess.run([shutil.which('node'), '--expose-gc', str(driver), str(payload)],
                                capture_output=True, text=True, encoding='utf-8', timeout=90)
        print(result.stdout + result.stderr)
        assert result.returncode == 0

if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    for script in [_setup + DAYLIGHT_REDRAW, LAST_REFRESH]:
        run(script)
    for name, script in [('links', LINKS), ('body', BODY), ('retained', _setup + RETAINED)]:
        run(script)
        print('PASS ' + name)
    run_gc(WATCHERS)
    run(_download_setup + DOWNLOAD_VIEWER)
    run(_reuse_setup + REUSE)
