"""The editor queue against published snapshots, a controllable clock and Low models."""
from twin_live_node_rig import run


DRIVER = r"""
{
const {createLookQueue}=await import(file('static/twin/editor/look_queue.js'));
const {readLookStore,resolveLooks}=await import(file('static/twin/look_set.js'));
const {modelCopies}=await import(file('static/twin/model_looks.js'));
const {withDraft}=await import(file('static/twin/draft_mode.js'));
location.search='?draft=1';
assert.equal(withDraft('api/house/twin'),'api/house/twin?draft=1');
window.chfBase='http://localhost/';
const ids=['import-chair','import-lamp','import-bench','import-plant'];
const [chair,lamp,bench,plant]=ids;
const records=new Map(ids.map(id=>[id,{id,name:id.slice(7),model:'model.glb',size:[1,1,1],parts_version:1,
  parts:['frame','top','base'].map(key=>({key,opaque:true})),materials:{frame:{material:'trim'}}}]));
const materials={oak:{household:true,color:'#eee'},maple:{household:true,color:'#a70'},walnut:{household:true,color:'#750'}};
const style={materials:{trim:{asset:'oak'}},manifest:{},furniture:{}};
const mix={id:'grove',fill:.8,rows:[{id:'row',plant:{asset:plant},height_ft:[2,2],width_ft:[2,2],depth_ft:[2,2],weight:1,clump:[1,1]}]};
const kit={...style,manifest:materials,plantMixes:{grove:mix},plantSpecies:{}};
const published={materials:{trim:{id:'walnut'}},
  buildings:[{id:'house',materials:{trim:{id:'maple'}},items:[{id:'chair',asset:chair,model_materials:{top:{material:'oak'}}}]}],
  light_fixtures:{lamps:[{id:'lamp',shape:'model',model:lamp}]},
  site:{furniture:[{id:'bench',asset:bench,at:[10,10]}],
    beds:[{id:'bed',polygon:[[20,20],[30,20],[30,30],[20,30]],plants:{mix:'grove',seed:1}}]}};
const draft=structuredClone(published);
draft.buildings[0].items[0].texture_density=64;
const plan={buildings:[{id:'house',items:[{id:'chair',asset:chair},{id:'bench',asset:bench}]}]};
const oldKey='0'.repeat(32), oldRow={asset:'old',bytes:12,width:1,height:1,draws:1,triangles:2,density:'auto'};
let time=0, sequence=0;
const timers=new Map();
Object.defineProperty(globalThis,'performance',{value:{now:()=>time},configurable:true});
globalThis.setTimeout=(fn,ms)=>{const id=++sequence;timers.set(id,[time+ms,fn]);return id;};
globalThis.clearTimeout=id=>timers.delete(id);
const flush=()=>new Promise(setImmediate);
async function advance(ms) {
  const end=time+ms;
  for (;;) {
    await flush();
    const next=[...timers].filter(([, [when]])=>when<=end).sort((a,b)=>a[1][0]-b[1][0])[0];
    if (!next) break;
    const [id,[when,fn]]=next;time=when;timers.delete(id);fn();
  }
  time=end;await flush();
}
function gate() { let resolve; const promise=new Promise(done=>{resolve=done;}); return {promise,resolve}; }
function shaped() {
  const root=new THREE.Group(), texture=new THREE.Texture();
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial({map:texture}));
  const disposed=[];
  for (const [name,item] of [['geometry',mesh.geometry],['material',mesh.material],['texture',texture]])
    item.addEventListener('dispose',()=>disposed.push(name));
  root.add(mesh);return {root,disposed};
}
function rig({snapshot=plan,stored={},load,make,save,rejectKey,large=false,halved=false}={}) {
  const reads=[],uploads=[],saves=[],changes=[],loads=[],models=[],results=[];
  let busy=false,mounted=true;
  const api=async(path,init={})=>{
    if (init.method==='PUT') {
      if (path==='api/house/looks') {
        const {add,remove}=JSON.parse(init.body);
        const missing = Object.keys(add).filter(key => rejectKey?.(key));
        stored={...stored};
        for (const key of remove) delete stored[key];
        for (const [key,row] of Object.entries(add)) if (!missing.includes(key)) stored[key]=row;
        saves.push({stored,keepalive:init.keepalive,add,remove});
        await save?.(init);
        return Response.json({version:1,looks:stored,missing});
      } else uploads.push(path.split('/').at(-1).replace('.glb',''));
      return Response.json({});
    }
    reads.push(path);
    if (path==='api/house/twin') return Response.json({plan:snapshot,kit_id:'modern_farmhouse'});
    if (path==='api/house/twin?draft=1') return Response.json({plan:draft,kit_id:'modern_farmhouse'});
    if (path==='api/house/looks') return Response.json({version:1,looks:stored});
    if (path==='api/house/twin/kit/modern_farmhouse') return Response.json(style);
    if (path==='api/house/twin/materials/manifest') return Response.json({revision:1,entries:materials});
    if (path==='api/house/twin/plant-mixes') return Response.json({mixes:{grove:mix}});
    if (path==='api/house/twin/plants') return Response.json({species:{}});
    if (path.startsWith('api/house/models/')) return Response.json(records.get(path.split('/').at(-1)));
    assert.fail(path);
  };
  const q=createLookQueue({api,view:()=>mounted?{}:null,busy:()=>busy,onChange:state=>changes.push(structuredClone(state)),
    load:async(asset,kit,late,opts)=>{
      loads.push({asset,kit,late,opts});
      const shape=shaped();models.push(shape);
      return load ? load(asset,shape.root,opts) : shape.root;
    },
    make:async(model,look,{signal})=>{
      const shape=shaped();results.push(shape);
      await make?.(look,signal);
      return {root:shape.root,bytes:{byteLength:large ? 51*1024*1024 : 12},info:{width:1,height:1,draws:1,triangles:2,halved}};
    },
  });
  return {q,api,reads,loads,uploads,saves,changes,models,results,
    setPlan:p=>{snapshot=p;},setBusy:b=>{busy=b;},setMounted:m=>{mounted=m;}};
}

{
  const release = gate();
  let saves = 0;
  const r = rig({save:async () => {
    if (++saves === 2) await release.promise;
    throw new TypeError('offline');
  }});
  r.q.request('opened');
  await advance(5000);
  assert.equal(r.saves.length,2,'the recovery save is still pending');
  r.q.request('published again');
  await advance(5000);
  release.resolve();
  await advance(0);
  assert.equal(r.reads.filter(path => path === 'api/house/looks').length,2);
  await advance(60000);
  assert.equal(r.reads.filter(path => path === 'api/house/looks').length,2,'no further run without a request');
  r.q.dispose();
}

{
  const r=rig({snapshot:published});
  r.q.request('opened');r.q.request('library');
  await advance(4999);assert.deepEqual(r.reads,[]);
  await advance(1);
  assert.equal(r.reads.filter(path=>path==='api/house/twin').length,1);
  assert.ok(!r.reads.some(path=>path.includes('draft')));
  assert.equal(r.saves.length,1);
  assert.equal(r.saves[0].keepalive,false);
  const stored=r.saves[0].stored;
  globalThis.fetch=(url,init)=>r.api(new URL(url).pathname.slice(1),init);
  const store=await readLookStore(published,kit,{api:r.api,refresh:true});
  const viewer=resolveLooks(published,kit,store);
  const copyIds=['house:chair','fixture:lamp','site:bench',modelCopies(published,kit).find(copy=>copy.asset===plant).id];
  assert.ok(copyIds.every(id=>Object.hasOwn(stored,viewer.keyFor(id))));
  assert.deepEqual(new Set(r.uploads),new Set(viewer.byCopy.values()));
  assert.equal(resolveLooks(draft,kit,store).keyFor('house:chair'),null);
  const find=asset=>r.loads.find(job=>job.asset===asset);
  assert.equal(find(chair).kit.materials.trim.id,'maple');
  assert.equal(find(bench).kit.materials.trim.id,'walnut');
  assert.equal(find(plant).kit.materials.trim.id,'walnut');
  assert.equal(find(lamp).kit.materials.trim.asset,'oak');
  assert.deepEqual(find(chair).opts.lookSource.materials,{top:{material:'oak'}});
  assert.ok(r.loads.every(job=>job.opts.tier==='low' && !job.opts.editor && !job.opts.look && !job.late));
  for(const shape of [...r.models,...r.results]) assert.deepEqual(shape.disposed.sort(),['geometry','material','texture']);
  r.changes.length=0;
  r.q.request('visible');await advance(5000);
  assert.equal(r.saves.length,1,'no manifest update when everything is current');
  assert.deepEqual(r.changes,[]);
  r.q.dispose();
  const stale=rig({snapshot:published,stored:{...stored,[oldKey]:oldRow}});
  stale.q.request();await advance(5000);
  assert.deepEqual(stale.loads,[]);
  assert.deepEqual(stale.saves,[{stored,keepalive:false,add:{},remove:[oldKey]}]);
  stale.q.dispose();
}
{
  const first=gate(),r=rig({make:look=>look.asset===chair?first.promise:null});
  r.q.request();r.setBusy(true);await advance(5000);assert.equal(r.loads.length,0);
  r.setBusy(false);document.dispatchEvent(new Event('wheel'));
  await advance(2999);assert.equal(r.loads.length,0);
  await advance(201);assert.equal(r.loads.length,1);
  r.q.request('same keys');await advance(5000);assert.equal(r.loads.length,1);
  first.resolve();await advance(0);
  assert.equal(r.saves.length,1);assert.equal(r.loads.length,2);
  r.q.dispose();
}
{
  const finish=gate(),r=rig({save:init=>init.keepalive?null:finish.promise});
  r.q.request();await advance(5000);
  assert.equal(r.saves.length,1);
  r.q.dispose();await advance(0);
  assert.deepEqual(r.saves.map(row=>row.keepalive),[false,true]);
  assert.deepEqual(r.saves[1].stored,r.saves[0].stored);
  finish.resolve();await advance(0);
}
{
  const second=gate(),r=rig({stored:{[oldKey]:oldRow},make:look=>look.asset===bench?second.promise:null});
  r.q.request();await advance(5000);
  assert.equal(r.uploads.length,1);assert.equal(r.loads.length,2);
  const signal=r.loads[1].opts.signal;
  window.dispatchEvent(new Event('pagehide'));await advance(0);
  assert.equal(signal.aborted,true);
  assert.deepEqual(r.models[1].disposed.sort(),['geometry','material','texture']);
  assert.equal(r.saves.length,1);assert.equal(r.saves[0].keepalive,true);
  assert.deepEqual(Object.keys(r.saves[0].stored).sort(),[oldKey,r.uploads[0]].sort());
  second.resolve();await advance(0);
  assert.equal(r.uploads.length,1);
  assert.deepEqual(r.results[1].disposed.sort(),['geometry','material','texture']);
}
{
  const first=gate(), r=rig({stored:{[oldKey]:oldRow},make:look=>look.asset===chair?first.promise:null});
  r.q.request();await advance(5000);
  const replacement={buildings:[{id:'house',items:[{id:'lamp',asset:lamp}]}]};
  r.setPlan(replacement); r.q.request('published'); await advance(5000);
  assert.equal(r.loads.length,1);
  first.resolve();await advance(0);
  assert.deepEqual(r.loads.map(job=>job.asset),[chair,lamp]);
  assert.equal(r.saves.length,2);
  assert.deepEqual(r.saves[0].remove,[]);
  assert.ok(Object.hasOwn(r.saves[0].stored,oldKey));
  assert.ok(Object.hasOwn(r.saves[0].stored,r.uploads[0]));
  assert.deepEqual(Object.keys(r.saves[1].stored).sort(),r.uploads.slice().sort());
  assert.deepEqual(r.saves[1].remove,[oldKey]);
  r.q.dispose();
}
{
  let failing=true;
  const r=rig({load:(asset,model)=>{
    if (asset===chair && failing) model.userData.heavyStandIn=true;
    return model;
  }});
  r.q.request();await advance(5000);
  assert.equal(r.q.state().failed[0].name,'chair');
  assert.match(r.q.state().failed[0].reason,/did not arrive/);
  assert.equal(r.uploads.length,1);assert.equal(r.saves.length,1);
  r.q.request();await advance(5000);assert.equal(r.loads.length,2);
  failing=false;
  r.setPlan({buildings:[{id:'house',items:[{id:'chair',asset:chair,texture_density:64}]}]});
  r.q.request();await advance(5000);assert.deepEqual(r.q.state().failed,[]);
  assert.equal(r.loads.length,3);
  r.q.dispose();
}
{
  const r=rig();
  let attempts=0;
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{locks:{request(name,opts,work){
    assert.equal(name,'chf-low-model-looks');assert.equal(opts.ifAvailable,true);return work(++attempts===2 ? {} : null);
  }}}});
  r.q.request();await advance(5000);assert.deepEqual(r.reads,[]);
  r.q.request();await advance(29999);assert.equal(attempts,1);
  await advance(1);assert.equal(attempts,2);assert.equal(r.uploads.length,2);
  r.q.dispose();await advance(60000);assert.equal(attempts,2);
  delete globalThis.navigator;
}
{
  const r=rig();
  let held=0;
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{locks:{async request(name,opts,work){
    held++;try { await work({}); } finally { held--; }
  }}}});
  document.dispatchEvent(Object.assign(new Event('pointerdown'),{pointerId:1}));
  r.q.request();await advance(36500);
  assert.equal(held,1);assert.deepEqual(r.uploads,[]);
  document.dispatchEvent(Object.assign(new Event('pointerup'),{pointerId:1}));
  await advance(3200);assert.equal(r.uploads.length,2);assert.equal(held,0);
  r.q.dispose();delete globalThis.navigator;
}
for (const block of ['busy','hidden','unmounted']) {
  const second=gate(), r=rig({make:look=>look.asset===bench ? second.promise : null});
  let held=0;
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{locks:{async request(name,opts,work) {
    held++;try { await work({}); } finally { held--; }
  }}}});
  const unavailable=on=>{
    if (block==='busy') r.setBusy(on);
    if (block==='unmounted') r.setMounted(!on);
    if (block==='hidden') document.hidden=on;
  };
  r.q.request();await advance(5000);assert.equal(held,1);assert.equal(r.uploads.length,1);
  unavailable(true);
  await advance(30600);assert.equal(held,0);assert.equal(r.saves.length,1);
  assert.deepEqual(r.saves[0].remove,[]);
  assert.equal(r.loads[1].opts.signal.aborted,true);
  second.resolve();unavailable(false);
  await advance(600);assert.equal(r.uploads.length,2);assert.equal(held,0);
  r.q.dispose();delete globalThis.navigator;
}
{
  const r=rig({halved:true});
  r.q.request();await advance(5000);
  assert.deepEqual(r.q.state().halved,['chair','bench']);
  r.q.dispose();
  const oversized=rig({large:true});
  oversized.q.request();await advance(5000);
  assert.deepEqual(oversized.uploads,[]);
  assert.equal(oversized.q.state().failed[0].reason,
    'This merged model is 51 MB. The limit is 50 MB. Lower its texture resolution.');
  oversized.q.dispose();
}
{
  let rejects=true, offline=true;
  const r=rig({rejectKey:()=>rejects, make:look=>{
    if (look.asset===chair && offline) throw new TypeError('offline');
  }});
  r.q.request();await advance(5000);
  assert.deepEqual(r.q.state().failed.map(row=>row.name),['chair','bench']);
  assert.match(r.q.state().failed[1].reason,/file.*missing/i);
  offline=false;rejects=false;
  r.q.request();await advance(5000);
  assert.equal(r.uploads.length,3);assert.deepEqual(r.q.state().failed,[]);
  r.q.dispose();
}

{
  const r=rig(),late=gate();
  const q=createLookQueue({view:()=>({}),busy:()=>false,api:r.api,load:()=>late.promise,
    make:()=>assert.fail('late model was used')});
  q.request();await advance(5000);assert.equal(q.state().running,true);
  q.dispose();assert.equal(q.state().running,false);
  const delivered=shaped();late.resolve(delivered.root);await advance(0);
  assert.deepEqual(delivered.disposed.sort(),['geometry','material','texture']);
  assert.deepEqual(r.saves,[]);
  r.q.dispose();
}
{
  const r=rig();
  const q=createLookQueue({view:()=>({}),busy:()=>false,
    api:(path,init)=>path.startsWith('api/house/models/')?new Response('',{status:403}):r.api(path,init),
    onChange:()=>assert.fail('sign-out displayed a notice')});
  q.request();await advance(5000);
  assert.deepEqual(r.uploads,[]);assert.deepEqual(r.saves,[]);
  q.dispose();r.q.dispose();
}
console.log('Published keys, quiet input, sequential uploads, changes in flight, failures, tab lock and teardown passed.');
}
"""


if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
