"""Real CPU bake sources keep their bytes and presentation across cooperative steps."""
import sys
import json
import subprocess
from test_twin_bake_tier_key_js import fixture, PREFIX, ROOT
from twin_editor_dom import run_node

DRIVER = PREFIX + r"""
if(input.originalSources)registerHooks({load(url,ctx,next){
 const source=input.originalSources[url];return source===undefined?next(url,ctx):{format:'module',source,shortCircuit:true};
}});
const {createHash}=await import('node:crypto');
const digest=value=>createHash('sha256').update(JSON.stringify(value)).digest('hex');
const THREE=await import('three');
const kit={materials:{},manifest:{}};
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {atlasJob,atlasJobAsync}=await import(file('static/twin/bake/atlas_transport.js'));
const {bakeSource,bakeSourceAsync,releaseBakeSource,registerBakeSource}=await import(file('static/twin/bake/source.js'));
const {loadingPause}=await import(file('static/twin/loading_budget.js'));
if(!input.baseline)assert.equal(typeof atlasJobAsync,'function');
if(!input.baseline)assert.equal(typeof bakeSourceAsync,'function');
for(const tier of ['low','medium','high']){
 const plan=structuredClone(input.plan),out=buildTwin(plan,kit,tier,{viewing:true});await out.ready;
 const {buildYard}=await import(file('static/twin/twin_yard.js'));
 const yard=await buildYard(plan,kit,tier);out.root.add(yard.group);out.root.updateMatrixWorld(true);
 const start=performance.now();const expected=atlasJob(out.root,plan,{});
 const duration=performance.now()-start;
 const sourceBuffers=[];bakeSource(out.root).traverse(m=>{
  if(m.geometry)sourceBuffers.push([m.material?.name,m.matrixWorld.toArray(),Object.entries(m.geometry.attributes).map(([name,a])=>[name,a.itemSize,a.normalized,Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength).toString('base64')]),m.geometry.index&&Buffer.from(m.geometry.index.array.buffer).toString('base64')]);
 });
 console.log('BASE',tier,digest([expected,sourceBuffers]),'ms',duration);
 if(input.baseline)continue;
 assert.equal(digest([expected,sourceBuffers]),input.expected[tier],'unchanged source bytes and atlas job');
 releaseBakeSource(out.root);
 const authored=new Map();out.root.traverse(m=>{if(m.material){authored.set(m,m.material);m.material=m.material.clone();}});
 const presentation=new Map([...authored].map(([m])=>[m,m.material]));
 let pauses=0;const times=[];let last=performance.now();
 const actual=await atlasJobAsync(out.root,plan,{}, {pause:async name=>{
  const now=performance.now();times.push([now-last,typeof name==='string'?name:'weather-open']);
  for(const [m,material] of presentation)assert.equal(m.material,material,'presentation restored');
  if(pauses++===3)buildTwin(structuredClone(input.plan),kit,'medium',{bakeSource:true});
  await new Promise(r=>setImmediate(r));last=performance.now();
 }});
 assert.deepEqual(actual,expected);assert(pauses>10);
 console.log(tier,'steps',pauses,'longest',JSON.stringify(times.sort((a,b)=>b[0]-a[0]).slice(0,10)));
 releaseBakeSource(out.root);
 let unblock;const gate=new Promise(r=>unblock=r);let held=false;
 const first=bakeSourceAsync(out.root,{pause:async()=>{if(!held){held=true;await gate;}}});
 const second=bakeSourceAsync(out.root);assert.equal(first,second,'concurrent callers share work');
 const sync=bakeSource(out.root);unblock();assert.equal(await first,sync);
 releaseBakeSource(out.root);
 for(const action of ['abort','release','dispose']){
  const controller=new AbortController();let fired=false,stepCount=0;
  await assert.rejects(bakeSourceAsync(out.root,{signal:controller.signal,pause:async()=>{
   if(!fired && ++stepCount===100){fired=true;if(action==='abort')controller.abort();else if(action==='release')releaseBakeSource(out.root);else out.root.userData.disposed=true;}
  }}),/Atlas cancelled\./);delete out.root.userData.disposed;
 }
 let changed=false;await bakeSourceAsync(out.root,{pause:async()=>{
  if(!changed){changed=true;const mesh=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial());out.root.add(mesh);}
 }});
 const fresh=atlasJob(out.root,plan,{});releaseBakeSource(out.root);assert.deepEqual(atlasJob(out.root,plan,{}),fresh);
 let late=false;
 const changedJob=await atlasJobAsync(out.root,plan,{}, {pause:async name=>{
  if(!late && name==='copy-mesh'){late=true;plan.buildings[0].walls[0].height+=.25;}
 }});
 assert(late);assert.deepEqual(changedJob,atlasJob(out.root,plan,{}));
 let released=false;
 await assert.rejects(atlasJobAsync(out.root,plan,{}, {pause:async name=>{if(!released && name==='hash-buffer'){released=true;releaseBakeSource(out.root);}}}),/Atlas cancelled\./);
}
if(!input.baseline){
const {buildEffects}=await import(file('static/twin/effects/index.js'));
let reads=0;
const lamps=Array.from({length:60},(_,i)=>({get shape(){reads++;return 'point';},ref:'absolute',at:[i%2?15:70,19,0]}));
const wetPlan=structuredClone(input.plan);wetPlan.light_fixtures={'light.a':lamps.slice(0,30),'light.b':lamps.slice(30)};
wetPlan.effect_fixtures=Array.from({length:8},(_,i)=>({id:'wet'+i,type:'bubbler',at:[15,19,0],ref:'absolute'}));
const effects=buildEffects(wetPlan);
assert.equal(reads,4,'two rows needed for each entity, resolved once across eight wet effects');
for(const row of effects.fixtures)assert.deepEqual(row.lamps,['light.a','light.b']);
const before=reads;buildEffects(wetPlan);assert.equal(reads-before,4,'cache ends with the build call');
// A larger generated test house with eight independent wings. The renderer is
// absent, and the shared loading callback is replaced by a deterministic yield.
const large=structuredClone(input.plan);large.materials={siding:{id:'custom'}};
large.buildings=Array.from({length:8},(_,i)=>({...structuredClone(large.buildings[0]),id:'wing'+i,position:[i*20,0]}));
const big=buildTwin(large,kit,'low',{viewing:true});await big.ready;
const timings=[];let stamp=performance.now();
await atlasJobAsync(big.root,large,{}, {pause:async name=>{const at=performance.now();timings.push([at-stamp,typeof name==='string'?name:'weather-open']);await new Promise(r=>setImmediate(r));stamp=performance.now();}});
console.log('LARGE longest',JSON.stringify(timings.sort((a,b)=>b[0]-a[0]).slice(0,10)));
const syncTimes=[],asyncTimes=[];
for(let i=0;i<5;i++){
 releaseBakeSource(big.root);let start=performance.now();atlasJob(big.root,large,{});syncTimes.push(performance.now()-start);
 releaseBakeSource(big.root);start=performance.now();await atlasJobAsync(big.root,large,{}, {pause:async()=>{}});asyncTimes.push(performance.now()-start);
}
const median=a=>a.sort((a,b)=>a-b)[Math.floor(a.length/2)];
console.log('PERF sync_ms',median(syncTimes),'async_no_yield_ms',median(asyncTimes),'ratio',median(asyncTimes)/median(syncTimes));
// Provider signatures include live model-fit records; two invalidated attempts
// fall back to an atomic synchronous build rather than retrying indefinitely.
{
 const root=new THREE.Group();let revision=0,makes=0;
 const make=()=>{makes++;const group=new THREE.Group();group.add(new THREE.Mesh(new THREE.BoxGeometry(1+revision,1,1),new THREE.MeshStandardMaterial()));return group;};
 registerBakeSource(root,make,{signature:()=>revision});
 const source=await bakeSourceAsync(root,{pause:async name=>{if(name==='source-provider')revision++;}});
 assert.equal(makes,3);assert.equal(bakeSource(root),source);releaseBakeSource(root);
}
for(const action of ['abort','release','dispose','error']){
 const root=new THREE.Group(),material=new THREE.MeshStandardMaterial(),drawn=new THREE.Mesh(new THREE.BoxGeometry(),material);root.add(drawn);
 let sharedDisposes=0;material.addEventListener('dispose',()=>sharedDisposes++);drawn.geometry.addEventListener('dispose',()=>sharedDisposes++);
 const counts=[];
 const make=()=>{const g=new THREE.Group(),geo=new THREE.BoxGeometry();let count=0;counts.push(()=>count);geo.addEventListener('dispose',()=>count++);g.add(new THREE.Mesh(geo,material));return g;};
 registerBakeSource(root,make);
 const controller=new AbortController();let fired=false;
 await assert.rejects(bakeSourceAsync(root,{signal:controller.signal,pause:async()=>{
  if(!fired){fired=true;if(action==='abort')controller.abort();if(action==='release')releaseBakeSource(root);if(action==='dispose')root.userData.disposed=true;if(action==='error')throw Error('step error');}
 }}),action==='error'?/step error/:/Atlas cancelled\./);
 assert.equal(sharedDisposes,0);assert(counts.every(f=>f()===1),'each generated geometry disposed once');
 delete root.userData.disposed;const fresh=bakeSource(root);assert.equal(counts.length,2,'no cancelled source cached');releaseBakeSource(root);
 assert(counts.every(f=>f()===1));assert.equal(sharedDisposes,0);
}
let clock=0,wait=3000;const p=loadingPause({maxSlice:1000,now:()=>clock,wait:async()=>{clock+=wait;}});
clock=20;await p();clock+=999;assert(!p.due());clock++;assert(p.due());
console.log('PASS source slices, bytes, presentation, interleaving, cancellation and longer budget');
}
"""

def main():
    plan = fixture(tier_details=True, alpha_details=True)
    plan['buildings'][0]['chimneys'] = [{'id': 'chimney:0', 'at': [10, 8], 'size_ft': [2, 2], 'top_ft': 3}]
    plan['light_fixtures'] = {'light.pool': [{'at': [15, 19, 0], 'ref': 'absolute'}]}
    paths = subprocess.check_output(['git', 'diff', '--name-only'], cwd=ROOT, text=True).splitlines()
    original = {}
    for name in paths:
        if name.endswith('.js'):
            original[(ROOT.parent / name).as_uri()] = subprocess.check_output(
                ['git', 'show', 'HEAD:' + name], cwd=ROOT, encoding='utf-8')
    code, out = run_node(DRIVER, {'root': str(ROOT), 'plan': plan,
                                 'baseline': True, 'originalSources': original}, timeout=300)
    print(out)
    if code:
        return code
    expected = {line.split()[1]: line.split()[2] for line in out.splitlines() if line.startswith('BASE ')}
    code, out = run_node(DRIVER, {'root': str(ROOT), 'plan': plan, 'expected': expected}, timeout=300)
    print(out)
    return code or 0

if __name__ == '__main__':
    sys.exit(main())
