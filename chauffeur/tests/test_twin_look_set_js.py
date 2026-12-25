from twin_live_node_rig import run


DRIVER = r"""
{
const {readLookStore, resolveLooks} = await import(file('static/twin/look_set.js'));
const {planLooks} = await import(file('static/twin/model_looks.js'));
const {rememberImport} = await import(file('static/twin/twin_library.js'));
const id = 'import-look-test';
const record = {id, model:'model.glb', parts_version:1, parts:['a','b','c','d','e'].map(key=>({key,opaque:true}))};
const plan = {buildings:[{id:'house',items:[{id:'one',asset:id},{id:'two',asset:id}]}]};
const kit = {};
const key = planLooks(plan,{kit,records:new Map([[id,record]])}).byCopy.get('house:one');
assert.match(key,/^[a-f0-9]{32}$/);
let reads = 0;
globalThis.fetch = async () => { reads++; return Response.json(record); };
const read = (looks,options={}) => readLookStore(plan,kit,{api:async()=>Response.json({version:1,looks}),...options});
assert.equal((await read({})).incomplete,false);
for (const api of [
  async()=>{throw new TypeError('offline');},
  async()=>new Response('',{status:502}),
  async()=>Response.json({version:1,looks:[]}),
  async()=>Response.json({version:1,looks:{bad:{asset:id}}}),
]) assert.equal(await readLookStore(plan,kit,{api}),null);
assert.equal(reads,0);
rememberImport(record);
const store = await read({[key]:{asset:id}});
assert.equal(reads,0);
const resolved = resolveLooks(plan,kit,store);
assert.equal(resolved.keyFor('house:one'),key);
assert.equal(resolved.keyFor('house:two'),key);
assert.equal(resolved.keyFor('missing'),null);
assert.equal(resolveLooks(plan,kit,store),resolved,'repeat reuses the resolved set');
assert.equal(resolveLooks(plan,kit,await read({['0'.repeat(32)]:{asset:id}})),null);
assert.equal(resolveLooks(plan,kit,await read({[key]:{asset:id}},{refresh:true})).keyFor('house:two'),key);
assert.equal(reads,1);
const fetchRecord = globalThis.fetch;
globalThis.fetch = async () => new Response('',{status:502});
const incomplete = await read({[key]:{asset:id}},{refresh:true,previous:store});
assert.equal(incomplete.incomplete,true);
assert.equal(resolveLooks(plan,kit,incomplete).keyFor('house:one'),key);
{
  const other = 'import-other-look-test', otherRecord = {...record,id:other};
  const both = structuredClone(plan);
  both.buildings[0].items.push({id:'other',asset:other});
  rememberImport(otherRecord);
  let requests = [];
  globalThis.fetch = async url => {
    const requested = String(url).split('/').at(-1);
    requests.push(requested);
    return requested === id ? new Response('',{status:502}) : Response.json(otherRecord);
  };
  const first = await readLookStore(both,kit,{refresh:true,api:async()=>Response.json({version:1,looks:{[key]:{asset:id}}})});
  assert.deepEqual(requests.sort(),[id,other].sort());
  requests = [];
  globalThis.fetch = async url => { requests.push(String(url).split('/').at(-1)); return Response.json(record); };
  const retried = await readLookStore(both,kit,{retry:true,previous:first,
    api:async()=>assert.fail('record retry should not read the list')});
  assert.deepEqual(requests,[id]);
  assert.equal(retried.incomplete,false);
  assert.equal(retried.records.get(other),first.records.get(other));
  requests = [];
  const rebuilt = await read({[key]:{asset:id}},{previous:first});
  assert.deepEqual(requests,[id],'a regular rebuild also refreshes previously failed records');
  assert.equal(rebuilt.incomplete,false);
}
{
  const timeout = AbortSignal.timeout, caller = new AbortController();
  const deadline = new AbortController();
  let received;
  AbortSignal.timeout = ms => { assert.equal(ms,15000); return deadline.signal; };
  try {
    const pending = readLookStore(plan,kit,{signal:caller.signal,api:(_,{signal})=>{
      received = signal;
      return new Promise((resolve,reject) => signal.addEventListener('abort',()=>reject(signal.reason),{once:true}));
    }});
    deadline.abort();
    assert.equal(received.aborted,true);
    assert.equal(await pending,null);
    const second = new AbortController();
    AbortSignal.timeout = () => second.signal;
    const aborted = readLookStore(plan,kit,{signal:caller.signal,api:async (_,{signal})=>{
      received = signal;
      return Response.json({version:1,looks:{}});
    }});
    caller.abort();
    assert.equal(received.aborted,true);
    assert.equal(await aborted,null);
  } finally { AbortSignal.timeout = timeout; }
}
{
  const {any,timeout} = AbortSignal, timer = setTimeout;
  AbortSignal.any = AbortSignal.timeout = undefined;
  globalThis.setTimeout = (fn,ms,...args) => timer(fn,ms===15000?10:ms,...args);
  try {
    const caller = new AbortController();
    const stalled = (_,{signal}) => new Promise((_,reject) => {
      signal.addEventListener('abort',()=>reject(signal.reason),{once:true});
    });
    assert.equal(await readLookStore(plan,kit,{api:stalled}),null,'fallback deadline aborts the list');
    const pending = readLookStore(plan,kit,{api:stalled,signal:caller.signal});
    caller.abort();
    assert.equal(await pending,null,'fallback forwards cancellation');
    globalThis.fetch = fetchRecord;
    const fresh = await read({[key]:{asset:id}},{refresh:true});
    assert.equal(fresh.incomplete,false,'model record requests also work without native timeout');
  } finally { AbortSignal.any = any; AbortSignal.timeout = timeout; globalThis.setTimeout = timer; }
}
globalThis.fetch = async () => new Response('',{status:404});
const absent = await read({[key]:{asset:id}},{refresh:true,previous:store});
assert.equal(absent.incomplete,false);
assert.equal(absent.records.has(id),false);
globalThis.fetch = fetchRecord;
const changedKey=()=>planLooks(plan,{kit,records:store.records}).byCopy.get('house:one');
const addChangedKey=()=>{
  const newKey=changedKey();
  assert.notEqual(newKey,key);
  store.keys.add(newKey);
  assert.equal(resolveLooks(plan,kit,store).keyFor('house:one'),newKey);
};
plan.buildings[0].items[0].texture_density=64;
addChangedKey();
delete plan.buildings[0].items[0].texture_density;
store.records.set(id,{...record,materials:{a:{material:'oak'}}});
kit.manifest={oak:{revision:1,color:'#123456'}};
addChangedKey();
const materialKey=changedKey();
kit.manifest.oak.color='#654321';
addChangedKey();
assert.notEqual(changedKey(),materialKey,'an in-place catalogue edit changes the stored look choice');
const oldRecordKey=changedKey();
store.records.get(id).lods=[{name:'lod2.glb',revision:2}];
addChangedKey();
assert.notEqual(changedKey(),oldRecordKey,'an in-place record edit changes the stored look choice');
const {buildFixtureModels, fixtureModelsKey} = await import(file('static/twin/fixture_models.js'));
registerHooks({resolve(spec,ctx,next) {
  if (spec === '@dgreenheck/ez-tree') return {url:file('static/vendor/ez-tree/ez-tree.es.js'),shortCircuit:true};
  return next(spec,ctx);
}});
const {yardPartKeys} = await import(file('static/twin/twin_yard.js'));
const variants = new Map([['fixture:a',key],['fixture:b',key],['fixture:d','f'.repeat(32)],['site:chair',key],['site:fire',key]]);
const looks = {byCopy:variants,keyFor:copyId=>variants.get(copyId)??null};
const fixtures = {light_fixtures:{'light.fake':['a','b','c','d'].map((id,i)=>({id,at:[i,0,5],shape:'model',model:record.id}))}};
const options = {viewing:true,looks};
const requests = [];
const built = buildFixtureModels(fixtures,kit,'low',{...options,load:async (asset,_,late,opts)=>{
  requests.push([asset,opts.look]); return new THREE.Group();
}});
await built.ready;
assert.deepEqual(requests,[[id,key],[id,null],[id,'f'.repeat(32)]]);
assert.equal(built.entries.get('a').resource,built.entries.get('b').resource);
assert.notEqual(built.entries.get('c').resource,built.entries.get('d').resource);
assert.notEqual(fixtureModelsKey(fixtures,kit,'low',options),fixtureModelsKey(fixtures,kit,'low',{viewing:true}));
assert.equal(fixtureModelsKey(fixtures,kit,'low',{...options,bakeSource:true}),fixtureModelsKey(fixtures,kit,'low',{viewing:true,bakeSource:true}));
const yard = {site:{furniture:[{id:'chair',asset:id,at:[0,0]}],fireplaces:[{id:'fire',model:id,at:[5,5]}]}};
const ordinary = yardPartKeys(yard,kit,'low',{viewing:true});
const varied = yardPartKeys(yard,kit,'low',options);
assert.deepEqual(Object.keys(ordinary).filter(part=>ordinary[part]!==varied[part]).sort(),['fireplaces','furniture']);
for (const mode of ['bakeSource','modelSource','hostFaces']) {
  assert.deepEqual(yardPartKeys(yard,kit,'low',{...options,[mode]:true}),yardPartKeys(yard,kit,'low',{viewing:true,[mode]:true}));
}
}
"""


if __name__ == '__main__':
    raise SystemExit(run(DRIVER))
