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
const {atlasJob,atlasJobAsync,packAtlas,applyAtlas}=await import(file('static/twin/bake/atlas_transport.js'));
const {bakeSource,bakeSourceAsync,releaseBakeSource,registerBakeSource}=await import(file('static/twin/bake/source.js'));
const {loadingPause}=await import(file('static/twin/loading_budget.js'));
if(!input.baseline)assert.equal(typeof atlasJobAsync,'function');
if(!input.baseline)assert.equal(typeof bakeSourceAsync,'function');

if(input.regression){
 const {bakeSourceGuard,evictBakeSource}=await import(file('static/twin/bake/source.js'));
 const root=new THREE.Group();let revision=0;
 const make=()=>{const mesh=new THREE.Mesh(new THREE.BoxGeometry(1+revision,1,1),new THREE.MeshStandardMaterial());mesh.userData.merged=true;return new THREE.Group().add(mesh);};
 registerBakeSource(root,make,{signature:()=>revision});
 if(input.regression==='yield'){
  for(const custom of [false,true]){
   const controller=new AbortController();let rejectPause,ticked=false;
   function* steps(){for(let i=0;i<6;i++){if(i===3)assert(ticked,'timer runs between surviving slices');yield 'step';}return make();}
   registerBakeSource(root,make,{makeSteps:steps});
   const a=bakeSourceAsync(root,{signal:controller.signal,pause:()=>new Promise((_,r)=>rejectPause=r)});
   const b=bakeSourceAsync(root,custom?{pause:()=>new Promise(r=>setTimeout(r,0))}:{});
   const rejected=assert.rejects(a,/Atlas cancelled/);setTimeout(()=>ticked=true,0);controller.abort();rejectPause(Error('Atlas cancelled.'));
   await rejected;await b;releaseBakeSource(root);
  }
 }else if(input.regression==='dying'){
  for(const action of ['release','abort']){
   let unblock;const controller=new AbortController();
   const a=bakeSourceAsync(root,{signal:controller.signal,pause:()=>new Promise(r=>unblock=r)});
   const rejected=assert.rejects(a,/Atlas cancelled/);
   if(action==='release')releaseBakeSource(root);else controller.abort();
   const b=bakeSourceAsync(root);unblock();await rejected;await b;releaseBakeSource(root);
  }
 }else if(input.regression==='aborted-join'){
  const controller=new AbortController();
  const a=bakeSourceAsync(root,{signal:controller.signal,pause:async()=>controller.abort()});
  const rejected=assert.rejects(a,/Atlas cancelled/);const b=bakeSourceAsync(root);await rejected;await b;
 }else if(input.regression==='guard'){
  const source=bakeSource(root),valid=bakeSourceGuard(root,source);evictBakeSource(root,source);
  assert.equal(valid(),false,'evicted source invalidates existing guard');assert.equal(bakeSourceGuard(root,source)(),false);
  bakeSource(root);assert.equal(bakeSourceGuard(root,source)(),false,'replaced source is invalid');
  releaseBakeSource(root);bakeSource(root);
  let unblock,entered,held=false;
  const gate=new Promise(r=>unblock=r),copying=new Promise(r=>entered=r);
  const a=atlasJobAsync(root,input.plan,{}, {pause:async name=>{
   if(name==='copy-mesh' && !held){held=true;entered();await gate;}
  }});
  // Both calls acquire the cached source before one changes and evicts it.
  await copying;
  const b=atlasJobAsync(root,input.plan,{}, {pause:async()=>{}});
  revision++;
  const second=await b;unblock();const first=await a;
  releaseBakeSource(root);const fresh=atlasJob(root,input.plan,{});
  assert.deepEqual(first,fresh);assert.deepEqual(second,fresh);

 }else if(input.regression==='early-guard'){
  bakeSource(root);revision++;let copies=0;
  await atlasJobAsync(root,input.plan,{}, {pause:async name=>{if(name==='copy-mesh')copies++;}});
  assert.equal(copies,1,'stale source skipped before copy');
 }else if(input.regression==='retain'){
  const material=new THREE.MeshStandardMaterial();let disposed=0;material.addEventListener('dispose',()=>disposed++);
  const old=new THREE.Group();root.add(old);registerBakeSource(old,()=>new THREE.Group().add(new THREE.Mesh(new THREE.BoxGeometry(),material)));
  bakeSource(root);root.remove(old);const current=new THREE.Group();root.add(current);
  registerBakeSource(current,()=>new THREE.Group(),{retainMaterials:()=>[material]});
  bakeSource(root);releaseBakeSource(root);assert.equal(disposed,0,'current provider retains retired material');
 }
 releaseBakeSource(root);console.log('PASS regression',input.regression);process.exit(0);
}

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
 const second=bakeSourceAsync(out.root);// Callers share the build, with independent cancellation.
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
 assert(late);releaseBakeSource(out.root);assert.deepEqual(changedJob,atlasJob(out.root,plan,{}));
 let released=false;
 await assert.rejects(atlasJobAsync(out.root,plan,{}, {pause:async name=>{if(!released && name==='hash-buffer'){released=true;releaseBakeSource(out.root);}}}),/Atlas cancelled\./);
}
if(!input.baseline){


{
 const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
 const {covered}=await import(file('static/twin/bake/atlas_transport.js'));
 const out=buildTwin(structuredClone(input.plan),kit,'low',{viewing:true});await out.ready;
 const source=bakeSource(out.root),layout={room:{density:1,page:256,gutter:2}};
 const atlas=buildAtlas(out.root,input.plan,layout),data=packAtlas(atlas,covered(source));
 applyAtlas(data,out.root,layout);assert.equal(bakeSource(out.root),source,'atlas binding preserves cache');releaseBakeSource(out.root);
}

{
 const root=new THREE.Group(),material=new THREE.MeshStandardMaterial(),shown=material.clone();
 const mesh=new THREE.Mesh(new THREE.BoxGeometry(),material);mesh.userData.merged=true;root.add(mesh);for(let i=0;i<100;i++)root.add(mesh.clone());
 const {captureBakeMaterials}=await import(file('static/twin/bake/source.js'));captureBakeMaterials(root);root.traverse(o=>{if(o.isMesh)o.material=shown;});
 let swaps=0,pauses=0,ticks=0;mesh.addEventListener('bakepresentationstart',()=>swaps++);
 registerBakeSource(root,()=>root.clone(true));
 const pause=async()=>{pauses++;ticks=0;assert.equal(mesh.material,shown);};pause.due=()=>++ticks>=20;
 await bakeSourceAsync(root,{pause});assert(swaps<=pauses+8,'authored traversal runs per slice, not per alpha step');releaseBakeSource(root);
}

{
 const root=new THREE.Group();registerBakeSource(root,()=>new THREE.Group().add(new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial())));
 const old=bakeSource(root);let disposed=0;old.traverse(o=>o.geometry?.addEventListener('dispose',()=>disposed++));
 root.add(new THREE.Group());assert.notEqual(bakeSource(root),old);assert.equal(disposed,0,'replacing cache does not dispose an atlas-owned source');releaseBakeSource(root);assert.equal(disposed,1,'retired source released once');
}

for(const canonical of [false,true]){
 const root=new THREE.Group();let makes=0,unblock;
 const gate=new Promise(r=>unblock=r),controller=new AbortController();
 const make=()=>{makes++;return new THREE.Group();};registerBakeSource(root,make,{makeCanonical:make});
 const a=bakeSourceAsync(root,{canonical,pause:()=>gate});
 const b=bakeSourceAsync(root,{canonical,signal:controller.signal});controller.abort();
 const rejected=assert.rejects(b,/Atlas cancelled/);unblock();await rejected;await a;
 assert.equal(makes,1);releaseBakeSource(root);
}
{
 const root=new THREE.Group();let calls=0,resources=0,unblock;
 registerBakeSource(root,()=>{const g=new THREE.Group();g.userData.onDispose=()=>calls++;const child=new THREE.Group();child.userData.disposeResources=()=>resources++;g.add(child);return g;});
 const controller=new AbortController();await assert.rejects(bakeSourceAsync(root,{signal:controller.signal,pause:async()=>controller.abort()}),/Atlas cancelled/);
 assert.equal(calls,1);assert.equal(resources,1);releaseBakeSource(root);assert.equal(calls,1);
}
{
 const root=new THREE.Group();let unblock,normal=0,canonical=0;
 const gate=new Promise(r=>unblock=r);registerBakeSource(root,()=>{normal++;return new THREE.Group();},{makeCanonical:()=>{canonical++;return new THREE.Group();}});
 const a=bakeSourceAsync(root,{pause:()=>gate}),b=bakeSourceAsync(root,{canonical:true,pause:()=>gate}),c=bakeSourceAsync(root);
 unblock();assert.equal(await a,await c);await b;assert.equal(normal,1);assert.equal(canonical,1);releaseBakeSource(root);
}

for(const stop of ['complete','return','throw']){
 const {registerCanonicalRunAlpha,filterAlphaSourceSteps}=await import(file('static/twin/bake/alpha_source.js'));
 const root=new THREE.Group(),run=new THREE.Group();run.name='run';root.add(run);
 const source=new THREE.Group(),receiving=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial());receiving.name='run';receiving.userData.merged=true;source.add(receiving);
 let cleaned=0,reads=0;
 registerCanonicalRunAlpha(run,collect=>{
  const mesh=receiving.clone();mesh.material=mesh.material.clone();mesh.material.transparent=true;const geometry=mesh.geometry.clone();mesh.geometry=geometry;
  const p=geometry.attributes.position,get=p.getX.bind(p);p.getX=i=>{assert.equal(cleaned,0,'canonical data read before disposal');reads++;return get(i);};
  collect(mesh);return ()=>{cleaned++;geometry.dispose();};
 });
 const steps=filterAlphaSourceSteps(source,root);let step;
 while(!(step=steps.next()).done){if(reads && stop!=='complete')break;}
 if(stop==='return')steps.return();if(stop==='throw')assert.throws(()=>steps.throw(Error('injected')),/injected/);
 assert(reads>0);assert.equal(cleaned,1,'canonical cleanup on '+stop);
}
{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const out=buildTwin(structuredClone(input.plan),kit,'low',{viewing:true});await out.ready;
 let cancelled=0;out.buildings.values().next().value.model.pendingFireplaceModels.set('invented',{cancel:()=>cancelled++});
 disposeObject(out.root);assert.equal(cancelled,1,'finished building cancels fireplace work');
}
{
 const root=new THREE.Group();let revision=0,changes=0;
 registerBakeSource(root,()=>{const mesh=new THREE.Mesh(new THREE.BoxGeometry(1+revision,1,1),new THREE.MeshStandardMaterial());mesh.userData.merged=true;return new THREE.Group().add(mesh);},{signature:()=>revision});
 const job=await atlasJobAsync(root,input.plan,{}, {pause:async name=>{if(name==='copy-mesh'){revision++;changes++;}}});
 assert.equal(changes,2);releaseBakeSource(root);assert.deepEqual(job,atlasJob(root,input.plan,{}));releaseBakeSource(root);
}

{
 const root=new THREE.Group(),controller=new AbortController();let unblock;
 const gate=new Promise((_,reject)=>unblock=()=>reject(Error('Atlas cancelled.')));
 registerBakeSource(root,()=>new THREE.Group());
 const a=bakeSourceAsync(root,{signal:controller.signal,pause:()=>gate});
 const b=bakeSourceAsync(root);const rejected=assert.rejects(a,/Atlas cancelled/);
 controller.abort();unblock();await rejected;await b;releaseBakeSource(root);
}
// Cache validity is provider/extras identity; pending validity is physical input.


for(const change of ['door','late-model','manifest','atlas-geometry']){
 const plan=structuredClone(input.plan),localKit={materials:{},manifest:{}};
 const out=buildTwin(plan,localKit,'low',{viewing:true});await out.ready;
 const source=bakeSource(out.root);
 if(change==='manifest')localKit.manifest.changed={size:[9,8,7]};
 else if(change==='late-model')out.groups.levels[Object.keys(out.groups.levels)[0]].add(new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial()));
 else {let mesh;out.root.traverse(m=>{if(!mesh&&m.isMesh)mesh=m;});if(change==='door')mesh.position.x+=1;else mesh.geometry=mesh.geometry.clone();}
 assert.equal(bakeSource(out.root),source,change+' preserves cached topology');releaseBakeSource(out.root);
}

{
 const localKit={materials:{},manifest:{}},out=buildTwin(structuredClone(input.plan),localKit,'low',{viewing:true});await out.ready;
 let starts=0,changed=false;
 await bakeSourceAsync(out.root,{pause:async name=>{if(name==='twin-start')starts++;if(!changed){changed=true;localKit.manifest.changed={size:[3,4,5]};}}});
 assert.equal(starts,1,'neutral work ignores kit manifest changes');releaseBakeSource(out.root);
}
for(const change of ['door','provider']){
 const root=new THREE.Group(),door=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial());root.add(door);let makes=0,changed=false;
 const make=()=>{makes++;return new THREE.Group();};registerBakeSource(root,make);
 await bakeSourceAsync(root,{pause:async()=>{if(!changed){changed=true;if(change==='door')door.position.x++;else registerBakeSource(root,make);}}});
 assert.equal(makes,change==='door'?1:2,change+' pending guard');releaseBakeSource(root);
}
{
 const root=new THREE.Group();let advances=0,paused=false;
 function* steps(){for(let i=0;i<100;i++){advances++;yield 'provider-step';}return new THREE.Group();}
 registerBakeSource(root,()=>new THREE.Group(),{makeSteps:steps});let winner;
 const actual=await bakeSourceAsync(root,{pause:async()=>{if(!paused){paused=true;winner=bakeSource(root);}}});
 assert.equal(actual,winner);assert.equal(advances,101,'stop pending generator at the first pause after a synchronous winner');releaseBakeSource(root);
}
for(const stop of ['throw','return']){
 const {buildTwinSteps}=await import(file('static/twin/twin_generator.js'));
 const old=buildTwin(structuredClone(input.plan),kit,'low',{viewing:true});await old.ready;
 const textured=[...old.materials.values()][0];textured.map=new THREE.Texture();
 let disposals=0;const resources=new Set();old.root.traverse(o=>{if(o.geometry)resources.add(o.geometry);for(const m of [].concat(o.material||[])){resources.add(m);for(const v of Object.values(m))if(v?.isTexture)resources.add(v);}});
 for(const resource of resources)resource.addEventListener('dispose',()=>disposals++);
 const changed=structuredClone(input.plan);changed.buildings[0].walls[0].height+=1;
 const steps=buildTwinSteps(changed,kit,'low',{viewing:true,previous:old,reuseMaterials:old.materials});
 let step;while(!(step=steps.next()).done)if(step.value==='sky-cover')break;
 if(stop==='throw')assert.throws(()=>steps.throw(Error('invented rebuild failure')),/invented rebuild failure/);else steps.return();
 assert.equal(disposals,0,stop+' preserves every shown material, texture and geometry');
}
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
    failed = False
    for case in ['yield', 'dying', 'aborted-join', 'guard', 'early-guard', 'retain']:
        code, out = run_node(DRIVER, {'root': str(ROOT), 'plan': plan, 'regression': case}, timeout=300)
        print(case, out)
        failed = failed or bool(code)
    if failed:
        return 1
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
