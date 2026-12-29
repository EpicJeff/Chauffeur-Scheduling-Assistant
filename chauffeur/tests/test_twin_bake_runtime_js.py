"""Run the bake controller entry point with the existing GPU/worker/server fakes.

This covers failures hidden by runtime.js's graceful-fallback catch. The GPU
pixels and browser worker glue still require test_house_twin_bake_live.py.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_twin_baker_js as B
import test_twin_lightmap_material_js as M

DRIVER = M.DRIVER[:M.DRIVER.index('const checks = [];')]
DRIVER = DRIVER.replace("globalThis.window = {chfBase:'../'};", "globalThis.window = Object.assign(new EventTarget(), {chfBase:'../'});")
DRIVER = DRIVER.replace("const THREE = await import('three');", r"""
let reachCalls = 0;
globalThis.countReach = () => reachCalls++;
registerHooks({load(url, ctx, next) {
  const loaded = next(url, ctx);
  if (!url.endsWith('/bake/reach.js')) return loaded;
  return {...loaded, source:String(loaded.source).replace(
    'export function reachLights(layout, lights, outer = true) {',
    'export function reachLights(layout, lights, outer = true) { globalThis.countReach();')};
}});
const THREE = await import('three');
""")
DRIVER += B.DRIVER[B.DRIVER.index('// --- the fake GPU'):B.DRIVER.index('// --- the house, the lights')]
DRIVER += B.DRIVER[B.DRIVER.index('const building ='):B.DRIVER.index('async function setup')]
DRIVER += r"""
let layoutCalls = 0, receiptLayoutCalls = 0, uncachedLayout = false;
registerHooks({load(url, ctx, next) {
  const loaded = next(url, ctx);
  if (url.endsWith('/bake/runtime.js')) return {...loaded, source:String(loaded.source).replace(
    'const width = displayOnly && !verify ? 4 : 1;',
    'const width = displayOnly && !verify && !globalThis.serialPageReads ? 4 : 1;')};
  if (url.endsWith('/bake/bake_pass.js')) return {...loaded, source:String(loaded.source).replace(
    'const blockers = occluders(view, source, reach, false)',
    'globalThis.shadowRanges?.set(light.device, reach); const blockers = occluders(view, source, reach, false)')};
  if (!url.endsWith('/bake/baker.js')) return loaded;
  return {...loaded, source:String(loaded.source)
    .replace('  let prior, ownershipReset = false;', '  globalThis.countBakeLayout(); let prior, ownershipReset = false;')
    .replace('export function manifestBakeLayout(atlas, layout, lights, manifest, manifestKey, view, records) {',
      'export function manifestBakeLayout(atlas, layout, lights, manifest, manifestKey, view, records) { globalThis.countReceiptLayout();')
    .replace('export function reuseBakeLayout() {', 'export function reuseBakeLayout() { if (globalThis.useUncachedLayout()) return bakeLayout;')};
}});
globalThis.countBakeLayout = () => layoutCalls++;
globalThis.countReceiptLayout = () => receiptLayoutCalls++;
globalThis.useUncachedLayout = () => uncachedLayout;
const B = await import(file('static/twin/bake/baker.js'));
const { mountBake, lightsOf, objectLightsOf, bakeLights } = await import(file('static/twin/bake/runtime.js'));
const { waitForBake } = await import(file('static/twin/bake_runner.js'));
const {applyObject,lampRecord}=await import(file('static/twin/objects.js'));
const {LampRecords,bindLampRecords,lampRecordsOf}=await import(file('static/twin/lamp_records.js'));
// What a builder does with a lamp it has placed: its record goes to the registry of the group it stands in.
const placeLamp=(group,model,piece,id)=>{
  const records=lampRecordsOf(group)||new LampRecords();
  bindLampRecords(group,records);records.set(id,lampRecord(model,piece,id));group.add(model);
};
const { copyPoint } = await import(file('static/twin/model_anchors.js'));
const { ATLAS_TIMEOUT_MS } = await import(file('static/twin/bake/lightmap_material.js'));
let observeEncode = null;
let encodeFinished = null;
class CodecWorker {
  postMessage(job) {
    if(job.kind==='encode')observeEncode?.(job.job);
    setImmediate(async () => {
      try {
        const result = job.kind === 'encode' ? B.encodePage(E, job.job) : job.kind === 'decode' ?
          B.decodePage(T, job.bytes) : M.transcodePage(T, job.bytes, job.format);
        if (job.kind === 'encode') encodeFinished?.();
        this.onmessage?.({ data: { id: job.id, result } });
      } catch (error) { this.onmessage?.({ data: { id: job.id, error: error.message } }); }
    });
  }
  terminate() {}
}
globalThis.Worker = class { constructor(url, options) {
  // Timer-interception cases use the supported no-worker clock fallback.
  if (String(url).includes('bake_clock_worker')) throw new Error('use timer fallback');
  return String(url).includes('codec_worker') ? new CodecWorker() : new FakeWorker(url, options);
}};
globalThis.indexedDB = fakeIndexedDB();
const until = async (fn, what, timeout = 40000) => {
  const start = Date.now();
  while (!fn() && Date.now() - start < timeout) await sleep(50);
  assert.ok(fn(), what);
};
const liveLayout = list => ({ markers: list.map(l => ({ ...l, device_id: l.device, placed: true, kind: 'light' })) });
async function context(tier = 'high', sharedServer = null, placed = null, extra = {}) {
  const out = extra.remount?.out || gen.buildTwin(extra.plan || job.plan, job.kit, tier, {viewing:!!extra.viewing}); await out.ready;
  await extra.prepareRoot?.(out.root, tier);
  if (extra.materialRole) {
    const {applyMaterialParams}=await import(file('static/twin/twin_library.js'));
    for (const material of out.materials.values()) if (material.name===extra.materialRole)
      applyMaterialParams(material,{household:true,revision:1,params:{tint:'#123456'},maps:{}},{id:'material-baked'},extra.materialRole,tier);
  }
  let plan = extra.plan || job.plan;
  if (extra.farSurface) {
    plan=structuredClone(plan);
    plan.buildings.push({id:'far',position:[1000,0],levels:[{id:'L1',elevation:0,ceiling:10}],
      rooms:[{id:'far',level:'L1',polygon:[[0,0],[254,0],[254,254],[0,254]]}]});
    const m = new THREE.Mesh(new THREE.PlaneGeometry(254,254).rotateX(-Math.PI/2).translate(127,0,-127),
      new THREE.MeshStandardMaterial({name:'ground'}));
    m.userData={merged:true,buildingId:'far'}; m.scale.setScalar(gen.FT); m.position.x=1000*gen.FT; out.root.add(m);
    if(extra.farLamp) {
      m.scale.setScalar(1);m.position.x=1000;
      plan.buildings.at(-1).rooms.push({id:'far-lamp',level:'L1',polygon:[[0,0],[10,0],[10,10],[0,10]]});
    }
  }
  const renderer = extra.remount?.renderer || fakeRenderer(); if (!extra.remount) renderer.domElement = new Node('canvas');
  if (extra.maxArrayLayers !== undefined) renderer.getContext = () => ({MAX_ARRAY_TEXTURE_LAYERS: 0x88ff,
    getParameter: name => {assert.equal(name, 0x88ff); return extra.maxArrayLayers;}});
  const scene = extra.remount?.view.scene || new THREE.Scene(); if (!out.root.parent) scene.add(out.root); scene.updateMatrixWorld(true);
  const controls = extra.remount?.view.controls || new THREE.EventDispatcher(); controls.target ||= new THREE.Vector3();
  const view = Object.assign(extra.remount?.view || extra.view || {}, { plan, ready: true, scene, tier, renderer3: renderer, controls, render() {},
    ...(extra.compileBehind ? { compileBehind: options => extra.compileBehind(out.root, options) } : {}) });
  const server = sharedServer || fakeServer(), lights = placed || [k1, k2, h1, c1];
  const defaultApi = (path, init) => path === 'api/house/live' ? Promise.resolve(new Response(JSON.stringify({...liveLayout(lights), ...extra.fixtureLayout}), { status: 200 }))
    : extra.deny && path.endsWith('/lease') ? Promise.resolve(new Response('{"detail":"Requires parent"}', { status: 403 }))
    : server.api(path, init);
  const api = extra.api ? (path,init)=>extra.api(path,init,defaultApi) : defaultApi;
  const host = extra.host || document.getElementById('twin-controls');
  const controller = mountBake(view, out.root, { host, mode: extra.mode || 'auto', parent: extra.parent || false,
    display: extra.display !== false, blocked: extra.blocked || (()=>''), disabledReason: extra.disabledReason || '', layout: job.layout, api, ...(extra.poll !== undefined ? { poll: extra.poll } : {}), ...extra.runtime });
  return { view, controller, server, out, renderer, host };
}
let passed = 0, ran = 0, published = null;
const only = process.argv[3]?.split(','); // names, so a long run can be split across processes
async function check(name, fn) {
  if (only && !only.includes(name)) return;
  ran++;
  try { await fn(); passed++; console.log('  ok   ' + name); }
  catch (error) { console.log('  FAIL ' + name + ' ' + error.stack); }
}
await check('viewer_page_pipeline_preserves_serial_results',async()=>{
  const desk=await context('high',null,null,{poll:0,runtime:{unattended:true}});
  try {
    await until(()=>desk.controller.state().settled,'fixture bake publishes');
    const key=desk.controller.state().key, server=desk.server;
    const pageIds=[...server.pages.keys()].filter(id=>id.startsWith(key+'/')).map(id=>Number(id.split('/')[1])).sort((a,b)=>a-b);
    assert.ok(pageIds.length>=4,'fixture has at least four stored pages');
    async function visit(serial){
      globalThis.serialPageReads=serial;
      let phase='initial', inflight=0, maxInflight=0, last=0;
      let completions=[];
      const wall=await context('high',server,null,{mode:'readonly',poll:0,host:new Node('div'),
        async api(path,init,next){
          const match=path.match(/\/(\d+)\.png$/);
          if(!match||init?.method)return next(path,init);
          const p=Number(match[1]), order=pageIds.indexOf(p);
          maxInflight=Math.max(maxInflight,++inflight);
          try {
            await sleep(order===0 ? 80 : 2);
            if(order===0&&phase==='offline')return new Response('',{status:503});
            if(order===1&&phase==='missing')return new Response('',{status:404});
            if(order===2&&phase==='damaged304')return new Response(null,{status:304,headers:{'X-Bake-Digest':'bad'}});
            if(order===0&&phase==='publication')return new Response(new Uint8Array([1,2,3]),{headers:{'X-Bake-Digest':'newer'}});
            if(order===0&&phase==='fetch_failure')throw new TypeError('disconnected');
            return await next(path,init);
          }finally{inflight--;completions.push(p);}
        }});
      try {
        await until(()=>wall.controller.fresh().length===4,'reader loads fixture pages');
        const results=[];
        for(const step of ['initial','unchanged','offline','missing','damaged304','publication','publication','recover','fetch_failure']){
          phase=step;
          if(step!=='initial')await wall.controller.refresh().catch(error=>{assert.equal(step,'fetch_failure');last++;});
          const snap=wall.controller.snapshot(),held=wall.controller.held();
          results.push({present:snap.present,etags:snap.etags,updates:held.updates,versions:held.versions,
            bytes:held.textures.banks[0].mipmaps.map(mip=>mip.data.slice()),
            error:wall.controller.state().error,stale:wall.controller.state().stale,fresh:wall.controller.fresh()});
          if(step==='initial')assert.equal(completions[0]===pageIds[0],serial,'parallel reads can finish out of order');
        }
        assert.equal(last,1);
        assert.equal(maxInflight,serial ? 1 : 4);
        assert.ok(completions.length>=pageIds.length);
        return results;
      }finally{wall.controller.stop();}
    }
    assert.deepEqual(await visit(false),await visit(true));
  }finally{delete globalThis.serialPageReads;desk.controller.stop();}
});

await check('viewer_starts_bake_programs_before_downloads_finish', async () => {
  const lights = [k1];
  const source = await context('high', null, lights, {mode:'manual', display:false, poll:0});
  try { await source.controller.start(); } finally { source.controller.stop(); }
  const {createBakeExpectation} = await import(file('static/twin/live/viewer_lighting.js'));
  const bake = createBakeExpectation(true, {status() {}});
  let releasePages, releasePrograms, pageStarted = false, warmed = false;
  const pages = new Promise(resolve => { releasePages = resolve; });
  const programs = new Promise(resolve => { releasePrograms = resolve; });
  const viewer = await context('high', source.server, lights, {mode:'readonly', poll:0,
    view:{bakedLighting:bake, warmViewerObjects() {}},
    compileBehind(root, {materials}) {
      assert.ok(materials.size);
      for (const [mesh, material] of materials) assert.notEqual(mesh.material,material);
      warmed = true;
      return programs;
    },
    async api(path, init, next) {
      if (path.endsWith('.png')) { pageStarted = true; await pages; }
      return next(path,init);
    },
  });
  try {
    await until(()=>warmed && pageStarted, 'programs overlap the held page reads', 5000);
    assert.equal(bake.pending(),true);
    const progress=viewer.controller.status();
    assert.equal(progress.state,'loading');assert.equal(progress.step,'pages');
    assert.equal(progress.done,0);assert.ok(progress.total>0);
    assert.deepEqual(viewer.controller.fresh(),[]);
    releasePages();
    await until(()=>viewer.controller.status().step==='shaders','pages alone do not adopt a bake');
    assert.equal(bake.pending(),true);
    releasePrograms();
    await until(()=>!bake.pending(),'the bake commits once pages and programs are available');
    assert.deepEqual(viewer.controller.fresh(),['k1']);
    assert.deepEqual(viewer.controller.status(),{state:'baked',lamps:1,total:1,stale:0});
  } finally {
    releasePages(); releasePrograms(); viewer.controller.stop(); bake.stop();
  }
});
await check('published_bake_status_follows_runtime_outcomes',async()=>{
  const {createBakeExpectation}=await import(file('static/twin/live/viewer_lighting.js'));
  const writer=await context('high',null,null,{poll:0,runtime:{unattended:true}});
  const previousSearch=location.search;
  try {
    await until(()=>writer.controller.state().settled,'fixture bake publishes');
    location.search='?panel=true&perf=1';
    for(const reason of ['success','partial','missing','error','offline','layers','stop','retained']) {
      const status=[], server=reason==='missing' ? fakeServer() : writer.server;
      const bakedLighting=createBakeExpectation(reason!=='retained',{status:loading=>status.push(loading)});
      let link, raw, applied, releaseList;
      const listGate=reason==='missing' && new Promise(resolve=>releaseList=resolve);
      const lamps=reason==='partial' ? [k1,k2,h1,{...c1,at:[27.1,17,9.8]}] : null;
      const host=new Node('div');
      const wall=await context('high',server,lamps,{host,parent:true,mode:'readonly',poll:0,maxArrayLayers:reason==='layers' ? 1 : undefined,
        view:{bakedLighting}, compileBehind(root,{include}){
          const patched=covered(root).filter(include);assert.ok(patched.length);
          assert.ok(patched.every(mesh=>mesh.material.customProgramCacheKey().includes('|lm-')));
          raw=patched;applied=patched.map(mesh=>mesh.material);
          return new Promise(resolve=>link=resolve);
        }, async api(path,init,next){
          if(path==='api/house/live'&&reason==='stop')return new Promise(()=>{});
          if(path==='api/house/live'&&reason==='offline')throw new TypeError('fixture offline');
          if(/^api\/house\/bakes\/[a-f0-9]+$/.test(path)){
            if(listGate)await listGate;
            if(reason==='error')throw new Error('Could not read the bake manifest for "Private name" at https://fixture.invalid/token light.secret');
          }
          return next(path,init);
        }});
      try {
        if(reason==='stop'){
          assert.deepEqual(wall.controller.status(),{state:'loading',step:'layout'});
          wall.controller.stop();
        }
        if(listGate){
          await until(()=>wall.controller.status().step==='bake list','waiting for bake list');
          releaseList();
        }
        if(['success','partial','retained'].includes(reason)){
          await until(()=>!!link,'bake submits the patched shaders');
          assert.ok(raw.every((mesh,i)=>mesh.material!==applied[i]),'old surfaces draw until the baked materials link');
          assert.deepEqual(wall.controller.fresh(),[]);
          assert.deepEqual(wall.controller.status(),{state:'loading',step:'shaders'});link();
          const lamps=reason==='partial'?3:4;
          await until(()=>wall.controller.fresh().length===lamps,'bake adopts matching lamps');
          assert.ok(raw.every((mesh,i)=>mesh.material===applied[i]));
          assert.deepEqual(wall.controller.status(),{state:'baked',lamps,total:4,stale:4-lamps});
        }
        await until(()=>!bakedLighting.pending(),'status settles on '+reason);
        assert.deepEqual(status,reason==='retained' ? [] : [true,false]);
        if(reason==='missing')assert.deepEqual(wall.controller.status(),{state:'missing',key:writer.controller.state().key.slice(0,8)});
        if(reason==='offline')assert.deepEqual(wall.controller.status(),{state:'offline'});
        if(reason==='error')assert.deepEqual(wall.controller.status(),{state:'failed',reason:'Could not read the bake manifest'});
        if(reason==='layers')assert.match(wall.controller.status().reason,/^Baked lighting needs/);
        assert.equal(host.children.length,0,'panel lighting messages stay hidden');
      }finally{releaseList?.();wall.controller.stop();bakedLighting.stop();}
    }
  }finally{location.search=previousSearch;writer.controller.stop();}
});
"""

# Shared setup for focused mounted-runtime checks in neighbouring scripts.
RUNTIME_SETUP = DRIVER
DRIVER += r"""
await check('unattended_startup_layout_reuse_keeps_published_bytes', async () => {
  async function run(bypass, plan, lights, fixtureLayout = null) {
    uncachedLayout = bypass;
    layoutCalls = 0;
    const start = performance.now(), desk = await context('max',null,lights,{plan,fixtureLayout,poll:0,
      runtime:{unattended:true,display:false,jobId:'same-job'}});
    try {
      await until(()=>desk.controller.state().settled || desk.controller.state().error, 'mounted unattended bake');
      assert.equal(desk.controller.state().error,null);
      const n = layoutCalls;
      console.log(`    ${bypass ? 'baseline' : 'reuse'}: ${n} layout calls in ${Math.round(performance.now()-start)} ms`);
      const uv = covered(desk.out.root).map(mesh =>
        new Uint8Array(mesh.geometry.attributes.uv3?.array.buffer || 0).slice());
      return {n, key:desk.controller.state().key, uv, manifest:desk.server.manifests,
        pages:desk.server.pages, grids:desk.server.grids};
    } finally { desk.controller.stop(); uncachedLayout = false; }
  }
  const source = (await import(file('static/twin/bake/reach.js'))).lightSource(job.plan,k1).source;
  const at = [source.x/gen.FT,-source.z/gen.FT,source.y/gen.FT];
  const point = (name,x=0) => ({id:'fixture:'+name,shape:'point',ref:'absolute',at:[at[0]+x,at[1],at[2]]});
  const mixed = {light_fixtures:{
    'light.spot':[{...point('s'),shape:'spot',aim:[at[0]+2,at[1],0],cone_deg:60,softness:.3}],
    'light.area':[{...point('a'),shape:'area',size_ft:[2,2],facing:'down'}],
    'light.line':[{id:'fixture:l',shape:'line',ref:'absolute',path:[at,[at[0]+9,at[1],at[2]]],facing:'down',width_in:.5}],
    'light.sum':[point('one',-1),point('two',1)],
  }};
  const demoBuilding = job.demo.buildings[0], demoRoom=demoBuilding.rooms[0];
  const demoLight = {...k1,building:demoBuilding.id,room:demoRoom.id,level:demoRoom.level,
    at:[...demoRoom.polygon[0].map((p,i)=>(p+demoRoom.polygon[2][i])/2),6]};
  for (const [plan,lights,fixtures] of [[job.plan,[k1,k2,h1,c1]],[job.demo,[demoLight]],[job.plan,[k1],mixed]]) {
    const {n:baseline,...before}=await run(true,plan,lights,fixtures);
    const {n:reused,...after}=await run(false,plan,lights,fixtures);
    assert.deepEqual(after,before);
    assert.ok(reused < baseline, `${reused} layout calls should be fewer than ${baseline}`);
  }
});
await check('unattended_layout_reuse_checks_all_inputs_and_isolates_scales', async () => {
  const atlas = buildAtlas(await house(),job.plan,job.layout), calculate = B.reuseBakeLayout();
  const area = {...c1,kind:3};
  const lights = [k1,k2,h1,area], first = calculate(atlas,job.layout,lights);
  const count = layoutCalls;
  const id = Object.keys(first.entries)[0];
  first.entries[id].scale = 300;
  first.entries[id].pages.length = 0;
  first.lights[0].scale = 300;
  first.ownership.lights[id] = 'bad data';
  const hit = calculate(atlas,job.layout,structuredClone(lights));
  assert.equal(layoutCalls,count);
  assert.notEqual(hit.entries[id].scale,300);
  assert.ok(hit.entries[id].pages.length);
  assert.notEqual(hit.lights[0].scale,300);
  assert.notEqual(hit.ownership.lights[id],'bad data');
  const prior = hit.ownership;
  for (const args of [
    [lights.map((l,i)=>i ? l : {...l,at:[l.at[0]+0.1,...l.at.slice(1)]})],
    [[...lights,{...k1,device:'new-lamp'}]],
    [lights,prior],
    [lights,prior,{[area.device]:{scale:.6}}],
    [lights,prior,{}, {sample:{id:'sample',revision:2}}],
    [lights,prior,{}, {}, {sample:{revision:2,params:{tint:'#abcabc'}}}],
  ]) {
    const before=layoutCalls, latest=calculate(atlas,job.layout,...args);
    assert.equal(layoutCalls,before+1);
    const reference=B.bakeLayout(atlas,job.layout,...args);
    assert.deepEqual(latest.entries,reference.entries);
    assert.deepEqual(latest.ownership,reference.ownership);
  }
});
await check('unattended_mount_starts_independent_catalog_and_layout_reads_together', async () => {
  const hold = Promise.withResolvers(), started = [];
  const desk = await context('max',null,[k1],{poll:0,runtime:{unattended:true},api:async(path,init,next)=>{
    if (path==='api/house/live' || path==='api/house/models') {
      started.push(path);
      await hold.promise;
    }
    return next(path,init);
  }});
  try {
    await until(()=>started.length>0, 'startup reads begin');
    assert.deepEqual(started.sort(),['api/house/live','api/house/models']);
    hold.resolve();
    await until(()=>desk.controller.state().settled || desk.controller.state().error, 'bake settles');
    assert.equal(desk.controller.state().error,null);
  } finally { hold.resolve(); desk.controller.stop(); }
});
await check('state_checking_waits_for_permission_and_manifest', async () => {
  let releasePermission,releaseManifest;
  const permission=new Promise(resolve=>{releasePermission=resolve;}),manifest=new Promise(resolve=>{releaseManifest=resolve;});
  const desk=await context('high',null,null,{mode:'manual',poll:0,api:async(path,init,next)=>{
    if(path.endsWith('/lease'))await permission;
    if(/^api\/house\/bakes\/[0-9a-f]{16,64}$/.test(path))await manifest;
    return next(path,init);
  }});
  try {
    assert.equal(desk.controller.state().checking,true,'permission still pending');
    releasePermission();
    await until(()=>!desk.controller.state().blocked,'permission settled');
    assert.equal(desk.controller.state().checking,true,'manifest still pending');
    releaseManifest();
    await until(()=>desk.controller.state().checking===false,'both checks settled');
  } finally {releasePermission();releaseManifest();desk.controller.stop();}
  const denied=await context('high',null,null,{mode:'manual',deny:true,poll:0});
  try {
    await until(()=>denied.controller.state().blocked==='Only a parent can bake lighting','permission denied');
    assert.equal(denied.controller.state().checking,false,'denial settles startup without a manifest read');
  } finally {denied.controller.stop();}
});
await check('stopped_controller_is_not_checking', async () => {
  const desk = await context('high', null, [k1], {poll: 0, api: () => new Promise(() => {})});
  assert.equal(desk.controller.state().checking, true);
  desk.controller.stop();
  const state = desk.controller.state();
  assert.equal(state.stopped, true);
  assert.equal(state.checking, false);
  assert.ok(!state.blocked?.startsWith('Checking'));
  for (const options of [{mode:'manual',deny:true}, {disabledReason:'Lighting disabled'}]) {
    const desk=await context('high',null,[k1],{...options,poll:0});
    const reason=options.disabledReason || 'Only a parent can bake lighting';
    try {
      await until(()=>desk.controller.state().blocked===reason,'blocked before stop');
      desk.controller.stop();
      assert.equal(desk.controller.state().blocked,reason);
    } finally { desk.controller.stop(); }
  }
});

for (const variant of ['new_root','same_root_defaults','same_root_chosen_finish'])
await check(variant==='new_root' ? 'unattended_rebuild_restores_raw_lamps_and_keeps_published_bytes' : `unattended_remount_${variant}`, async () => {
  const lights = [k1, k2, h1];
  const plan = structuredClone(job.plan);
  if (variant==='same_root_chosen_finish') plan.buildings[0].rooms[0].floor_material={id:'ceramic',color:'#54767e'};
  const {defaultBuildingFinishes}=await import(file('static/twin/bake/source.js'));
  if (variant!=='new_root') assert.equal(defaultBuildingFinishes(plan,job.kit),variant==='same_root_defaults');
  async function run(rebuild) {
    const server = fakeServer({leaseRequired:true}), raw = new Map();
    const saved = [], restored = [];
    let key, waiting;
    const twoSaved = new Promise(resolve => waiting = resolve);
    const options = {
      poll: 0, view: {round:1}, plan,
      runtime: {unattended:true, jobId:'rebuild', forceRound:'rebuild', beginCommit:async()=>true},
      async api(path, init, next) {
        if (!path.includes('/raw/')) return next(path, init);
        if (init?.method === 'POST') {
          saved.push(path); raw.set(path, await bytesOf(init.body));
          return new Response('{}');
        }
        if (!raw.has(path)) return new Response(null,{status:404});
        restored.push(path);
        return new Response(raw.get(path));
      }
    };
    let first, second;
    try {
      first = await context('high', server, lights, {...options, runtime:{...options.runtime,
        async onLight(state){
          if (rebuild && state.baked.length === 2) {
            waiting();
            await new Promise(resolve => first.release = resolve);
          }
        }}});
      key = await first.controller.key();
      if (rebuild) {
        await twoSaved;
        assert.equal(raw.size, 2);
        first.controller.stop();
        first.release();
        second = await context('high', server, lights, {...options, remount:variant==='new_root'?null:first,
          runtime:{...options.runtime,expectedKey:key}});
        if (variant!=='new_root') {
          assert.equal(second.view,first.view);
          assert.equal(second.out.root,first.out.root);
        }
      }
      const desk = second || first;
      await waitForBake(desk.controller, {expectedKey:key, signal:new AbortController().signal, report:async()=>{},
        readManifest:async()=>server.manifests.get(key)});
      assert.equal(new Set(saved).size, lights.length);
      assert.equal(saved.length, lights.length, 'the restored lamps did not render and save raw again');
      if (rebuild) assert.deepEqual(restored, saved.slice(0, 2));
      assert.equal(desk.controller.state().key,key);
      return {key,manifest:JSON.stringify(server.manifests.get(key)), pages:server.pages,
        renders:first.renderer.log.renders + (variant==='new_root' ? second?.renderer.log.renders || 0 : 0)};
    } finally { first?.release?.(); first?.controller.stop(); second?.controller.stop(); }
  }
  assert.deepEqual(await run(true), await run(false));
});

await check('unattended_rebuild_during_page_upload_finishes_manifest', async () => {
  const server = fakeServer({leaseRequired:true}), raw = new Map();
  let started, release, committing = false;
  const uploading = new Promise(resolve => started = resolve);
  const gate = new Promise(resolve => release = resolve);
  const desk = await context('high', server, [k1, k2, h1], {poll:0, view:{round:1},
    runtime:{unattended:true, jobId:'saving-rebuild', async beginCommit(){committing=true;return true;}},
    async api(path, init, next) {
      if (path.includes('/raw/')) {
        if (init?.method === 'POST') { raw.set(path, await bytesOf(init.body)); return new Response('{}'); }
        return raw.has(path) ? new Response(raw.get(path)) : new Response(null,{status:404});
      }
      if (init?.method === 'POST' && path.endsWith('.png')) {
        assert.equal(committing,true);
        const response = await next(path, init);
        started();
        await gate;
        return response;
      }
      return next(path,init);
    }
  });
  try {
    const key = await desk.controller.key();
    await uploading;
    const saving = desk.controller.stop();
    desk.view.bakePlan = structuredClone(desk.view.plan);
    assert.ok(saving instanceof Promise, 'the runner can wait for the stopped controller to finish saving');
    assert.equal(server.manifests.get(key),undefined);
    release();
    await saving;
    const manifest = server.manifests.get(key);
    assert.equal(manifest.complete,true);
    for (const [index, receipt] of Object.entries(manifest.pageIntegrity)) {
      const response = await server.api(`api/house/bakes/${key}/${index}.png`);
      assert.equal(response.headers.get('X-Bake-Digest'),receipt.digest);
      assert.equal((await response.arrayBuffer()).byteLength,receipt.size);
    }
  } finally { release(); desk.controller.stop(); }
});

await check('runner_expected_key_refuses_before_any_bake_write', async () => {
  const desk=await context('max',null,null,{poll:0,runtime:{expectedKey:'wrong-key'}});
  try {
    await until(()=>!!desk.controller.state().error,'mismatch surfaced');
    assert.match(desk.controller.state().error,/key-mismatch:/);
    assert.equal(desk.controller.state().error,'key-mismatch: '+desk.controller.state().mismatch.key);
    assert.ok(desk.controller.state().mismatch.parts.length);
    assert.equal(desk.server.writes().length,0);
    assert.equal(desk.renderer.log.renders,0);
  } finally {desk.controller.stop();}
});
await check('unattended_mount_reports_saved_lamps_before_publication', async () => {
  const server = fakeServer(), raw = new Map(), phases = [];
  const desk = await context('high', server, [k1, h1], {poll: 0,
    api: async (path, init, next) => {
      if (!path.includes('/raw/')) return next(path, init);
      if (init?.method === 'POST') {
        raw.set(path, await bytesOf(init.body));
        return new Response('{}');
      }
      return raw.has(path) ? new Response(raw.get(path)) : new Response(null, {status: 404});
    },
    runtime: {unattended: true, onLight(state) {
      phases.push({phase: state.phase, baked: state.baked, done: state.done, settled: state.settled,
        complete: state.complete, manifest: server.manifests.size, pages: server.pages.size});
    }}
  });
  try {
    await until(() => desk.controller.state().settled || desk.controller.state().error, 'runner settles the batch');
    assert.equal(desk.controller.state().error, null);
    assert.equal(desk.controller.state().complete, true);
    assert.equal(raw.size, 2);
    assert.equal(server.writes().filter(call => call.method === 'PUT').length, 1);
    assert.deepEqual(phases.map(p => p.done), [1, 2, 2]);
    assert.deepEqual(phases.at(-1).baked, [k1.device, h1.device]);
    assert.equal(phases.at(-1).phase, 'Saving');
    assert.ok(phases.every(p => !p.complete && !p.settled && !p.manifest && !p.pages));
  } finally { desk.controller.stop(); }
});
for (const saveFails of [false, true]) {
  await check(saveFails ? 'unattended_partial_publish_failure_stops' : 'unattended_partial_save_cancel_stops', async () => {
    const abort = new AbortController();
    const job = {committing: false, cancel: false};
    let rawWrites = 0, manifestWrites = 0, rendersAtSave;
    const report = async () => { if (job.cancel && !job.committing) abort.abort(); };
    const desk = await context('high', null, [k1, k2, h1, c1], {poll: 0, view: {round: 1},
      runtime: {unattended: true, jobId: 'partial-job', onLight: report,
        async beginCommit() { job.committing = true; return true; }},
      async api(path, init, next) {
        if (path.includes('/raw/') && init?.method === 'POST') {
          if (++rawWrites === 1) return new Response('', {status: 500});
        }
        if (init?.method === 'PUT') {
          if (++manifestWrites !== 1) return next(path, init);
          assert.equal(JSON.parse(init.body).complete, false);
          rendersAtSave = desk.renderer.log.renders;
          job.cancel = true;
          if (saveFails) return new Response('', {status: 500});
          const response = await next(path, init);
          assert.equal(response.ok, true);
          // The queue releases the save boundary after accepting an incomplete manifest.
          job.committing = false;
          return response;
        }
        return next(path, init);
      }});
    abort.signal.addEventListener('abort', () => desk.controller.cancel());
    try {
      const key = await desk.controller.key();
      const wait = waitForBake(desk.controller, {expectedKey: key, signal: abort.signal, report,
        readManifest: async () => desk.server.manifests.get(key),
        async sleep(ms) {
          assert.ok(manifestWrites < 2, 'cancelled partial save continued to a second publish');
          await sleep(ms);
        }});
      if (saveFails) {
        await assert.rejects(wait, /Could not save the bake manifest/);
        assert.equal(job.committing, true);
        assert.equal(desk.server.manifests.has(key), false);
      } else {
        await wait;
        assert.equal(abort.signal.aborted, true, 'the job ends cancelled');
        assert.equal(desk.server.manifests.get(key)?.complete, false);
      }
      await until(() => !desk.controller.state().baking, 'partial bake stopped');
      assert.equal(rawWrites, 1);
      assert.equal(manifestWrites, 1);
      assert.equal(desk.renderer.log.renders, rendersAtSave, 'no later lamp was rendered');
    } finally { desk.controller.stop(); }
  });
}
for (const failure of ['cancel_before', 'cancel', 'upload', 'manifest', 'none', 'readback', 'readback_503', 'readback_competing', 'startup_damage']) {
  await check('unattended_saving_' + failure, async () => {
    const server = fakeServer({leaseRequired: true}), raw = new Map();
    const original = [k1, k2, h1, c1];
    const moved = [{...k1, at: k1.at.map((v, i) => i === 0 ? v + .5 : v)}, k2, h1, c1];
    const base = 'api/house/bakes/';
    const page = (path, init) => init?.method === 'POST' && /\/\d+\.png$/.test(path);
    const complete = path => new RegExp('^' + base + '[0-9a-f]+$').test(path);
    const startJob = async (lights, id, key, intercept, beforeCommit) => {
      const abort = new AbortController();
      const job = {cancel_requested: false, committing: false, publish: true};
      const report = async () => {
        if (job.cancel_requested && !job.committing) abort.abort();
      };
      let rawWrites = 0;
      const desk = await context('high', server, lights, {poll: 0, view: {round: 1},
        runtime: {unattended: true, expectedKey: key, jobId: id, async beginCommit() {
          beforeCommit?.(job);
          if (job.cancel_requested && !job.committing) {
            await report();
            return false;
          }
          job.committing = true;
          return true;
        }},
        api: async (path, init, next) => {
          if (path.includes('/raw/')) {
            if (init?.method === 'POST') {
              rawWrites++;
              raw.set(path, await bytesOf(init.body));
              return Response.json({});
            }
            return raw.has(path) ? new Response(raw.get(path)) : new Response(null, {status: 404});
          }
          const response = intercept ? await intercept(path, init, next, job, report) : await next(path, init);
          if (init?.method === 'PUT' && response.ok && JSON.parse(init.body).complete) raw.clear();
          return response;
        }});
      abort.signal.addEventListener('abort', () => desk.controller.cancel());
      function wait(expectedKey) {
        const deadline = Date.now() + 40000;
        return waitForBake(desk.controller, {expectedKey, signal: abort.signal, report,
          readManifest: async () => server.manifests.get(expectedKey),
          sleep: async ms => {
            assert.ok(Date.now() < deadline, 'PC job did not settle');
            await sleep(ms);
          }});
      }
      async function finish(expectedKey) {
        await wait(expectedKey);
        const saved = server.manifests.get(expectedKey)?.bakeJob === id;
        if (job.cancel_requested) return {state: saved ? 'done' : 'cancelled', published: false};
        return {state: 'done', published: job.publish};
      }
      return {...desk, wait, finish, rawWrites: () => rawWrites};
    };
    let desk;
    try {
      desk = await startJob(original, 'initial');
      const key = await desk.controller.key();
      await desk.wait(key);
      const before = server.manifests.get(key);
      assert.equal(before.complete, true);
      desk.controller.stop();

      let uploads = 0, encodes = 0, firstUpload, changedPage, saved = false, readbacks = 0, injected = false;
      const originalPages = new Map(server.pages);
      if (failure === 'startup_damage') {
        const unreadable = key + '/' + before.lights.k1.pages[0];
        server.pages.set(unreadable, new Uint8Array([0]));
        // The stored bytes agree with the receipt, but the codec cannot open them.
        const receipt = before.pageIntegrity[before.lights.k1.pages[0]];
        const response = await server.api(base + unreadable + '.png');
        receipt.size = 1;
        receipt.digest = response.headers.get('X-Bake-Digest');
      }
      encodeFinished = () => { encodes++; };
      // Make a newly rendered patch byte-different on the fake GPU.
      FILL.value += .22;
      const currentLights = failure === 'startup_damage' ? original : moved;
      desk = await startJob(currentLights, 'changed', key, async (path, init, next, job, report) => {
        if (page(path, init)) {
          const index = ++uploads;
          if (index === 1) firstUpload = encodes;
          if (failure === 'upload' && index === 2) return new Response('', {status: 500});
          const response = await next(path, init);
          if (failure === 'cancel' && index === 1) {
            job.cancel_requested = true;
            await report();
          }
          if (index === 1) changedPage = path.slice(base.length, -4);
          return response;
        }
        if (complete(path) && init?.method === 'PUT') {
          if (failure === 'manifest') return new Response('', {status: 500});
          const response = await next(path, init);
          if (response.ok) {
            saved = true;
            if (failure === 'readback') server.pages.set(changedPage, new Uint8Array([0]));
            if (failure === 'readback_competing') server.pages.set(changedPage, originalPages.get(changedPage));
          }
          return response;
        }
        if (saved && complete(path) && (!init?.method || init.method === 'GET')) {
          readbacks++;
          if (failure === 'readback_competing' && readbacks === 2) {
            const pageId = changedPage.slice(key.length + 1);
            const manifest = structuredClone(server.manifests.get(key));
            manifest.pageIntegrity[pageId] = before.pageIntegrity[pageId];
            manifest.bakeJob = 'other-desk';
            server.manifests.set(key, manifest);
          }
        }
        if (saved && failure === 'readback_503' && !injected && path === base + changedPage + '.png') {
          injected = true;
          return new Response(null, {status: 503});
        }
        return next(path, init);
      }, job => { if (failure === 'cancel_before') job.cancel_requested = true; });
      if (failure === 'upload' || failure === 'manifest' || failure === 'readback') {
        const error = {upload: /could not save the lightmap/i, manifest: /could not save the bake manifest/i,
          readback: /damaged stored page/i}[failure];
        await assert.rejects(desk.wait(key), error);
      } else {
        const outcome = await desk.finish(key);
        assert.deepEqual(outcome, failure === 'cancel_before' ? {state: 'cancelled', published: false}
          : {state: 'done', published: failure !== 'cancel'});
      }
      await until(() => !desk.controller.state().baking, 'interrupted bake releases the lease');
      desk.controller.stop();
      encodeFinished = null;

      if (failure === 'cancel_before') {
        assert.equal(uploads, 0, 'no page writes after a refused commit');
        assert.deepEqual(server.manifests.get(key), before);
        return;
      }
      if (['none', 'cancel', 'readback_503', 'readback_competing', 'startup_damage'].includes(failure)) {
        const after = server.manifests.get(key);
        assert.equal(after.complete, true);
        assert.equal(after.bakeJob, failure === 'readback_competing' ? 'other-desk' : 'changed');
        if (failure.startsWith('readback_')) assert.equal(readbacks, 2);
        if (failure === 'readback_503') assert.ok(injected);
        for (const [p, receipt] of Object.entries(after.pageIntegrity)) {
          const response = await server.api(base + key + '/' + p + '.png');
          assert.equal(response.headers.get('X-Bake-Digest'), receipt.digest);
        }
        if (failure !== 'none') return;
        assert.ok(uploads >= 2 && encodes >= 2, 'multiple pages composed and uploaded');
        assert.equal(firstUpload, encodes, 'every encode finishes before the first upload');
        assert.equal(server.manifests.get(key).bakeJob, 'changed', 'complete write identifies its PC job');
        return;
      }
      assert.ok(uploads > 0, 'interruption hit Saving after a page write');
      const interrupted = server.manifests.get(key);
      if (failure === 'readback') {
        assert.equal(readbacks, 2, 'persistent damage was verified twice');
        assert.equal(interrupted.bakeJob, 'changed');
        assert.equal(interrupted.complete, true);
      } else assert.deepEqual(interrupted, before, 'interruption left the old complete manifest');
      const damaged = new Set();
      for (const [storedPage, receipt] of Object.entries(interrupted.pageIntegrity)) {
        const response = await server.api(base + key + '/' + storedPage + '.png');
        if (response.headers.get('X-Bake-Digest') !== receipt.digest) damaged.add(Number(storedPage));
      }
      assert.ok(damaged.size, 'an overwritten page disagrees with the old receipt');
      assert.equal(raw.size, failure === 'readback' ? 0 : 1, 'the complete PUT clears raw records');
      FILL.value = .08;
      desk = await startJob(moved, 'repair', key);
      await desk.wait(key);
      assert.equal(desk.controller.state().complete, true);
      assert.deepEqual(desk.controller.fresh().sort(), original.map(l => l.device).sort());
      const after = server.manifests.get(key);
      assert.notEqual(after.lights.k1.key, before.lights.k1.key);
      const neighbours = original.slice(1).filter(l => before.lights[l.device].pages.some(p => damaged.has(p)));
      if (failure === 'manifest') assert.ok(neighbours.length, 'fixture shares a damaged page with an untouched lamp');
      for (const light of original.slice(1)) assert.deepEqual(after.lights[light.device], before.lights[light.device]);
      const repairedLamps = failure === 'readback'
        ? original.filter(l => interrupted.lights[l.device].pages.some(p => damaged.has(p))).map(l => l.device)
        : ['k1', ...neighbours.map(l => l.device)];
      assert.deepEqual(desk.controller.state().baked.sort(), repairedLamps.sort());
      assert.equal(desk.rawWrites(), failure === 'readback' ? repairedLamps.length : neighbours.length,
        'only lamps without records were rendered');
      if (failure !== 'readback' && !neighbours.length)
        assert.equal(desk.renderer.log.renders, 0, 'the moved lamp came from its raw record');
      for (const [p, receipt] of Object.entries(after.pageIntegrity)) {
        const response = await server.api(base + key + '/' + p + '.png');
        assert.equal(response.headers.get('X-Bake-Digest'), receipt.digest);
      }
    } finally {
      encodeFinished = null;
      FILL.value = .08;
      desk?.controller.stop();
    }
  });
}
await check('manual_key_prepares_once_without_baking_and_start_uses_that_key', async () => {
  // Keep this atlas cold even when an earlier test populated the shared cache.
  const plan=structuredClone(job.plan);plan.buildings[0].walls[0].from[0]+=.1234567;
  const desk=await context('high',null,null,{plan,mode:'manual',display:false,poll:0,host:new Node('div')});
  try {
    await until(()=>desk.controller.state().stale.length===4,'idle editor ready');
    const before=desk.controller.state(),writes=desk.server.writes().length,renders=desk.renderer.log.renders;
    const NativeWorker=globalThis.Worker;let atlases=0;
    globalThis.Worker=class {constructor(url,opts){if(String(url).includes('atlas_worker'))atlases++;return new NativeWorker(url,opts);}};
    let key;
    try {key=await desk.controller.key();assert.equal(await desk.controller.key(),key);assert.equal(atlases,1);
      assert.equal(desk.controller.keyParts().key,key);assert.ok(desk.controller.keyParts().parts.length);}
    finally {globalThis.Worker=NativeWorker;}
    assert.deepEqual(desk.controller.state(),before,'key lookup leaves bake state alone');
    assert.equal(desk.server.writes().length,writes);assert.equal(desk.renderer.log.renders,renders);
    await desk.controller.start();assert.equal(desk.controller.state().key,key);assert.equal(desk.controller.state().complete,true);
  } finally {desk.controller.stop();}
});
await check('background_history_and_remount_never_replay_finished_jobs', async () => {
  const {createBakeQueue}=await import(file('static/twin/editor/bake_queue.js'));
  let remote={runner:{connected:true},active:null,recent:[{id:'old-failed',state:'failed',error:'old GPU error'},{id:'old-done',state:'done'}]};
  const nativeFetch=globalThis.fetch;let resolveFirst,enqueued=0;
  globalThis.fetch=async(u,i={})=>i.method==='POST'?Response.json({id:`here-${++enqueued}`,state:'queued'}):new Promise(r=>{if(resolveFirst===undefined)resolveFirst=r;else r(Response.json(remote));});
  const queue=createBakeQueue(),background={...queue,round:()=>1,bake:async()=>{}};
  let desk,refreshes=0;
  const mount=async()=>{
    desk=await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),runtime:{background}});
    desk.controller.refresh=async()=>{refreshes++;};
    await until(()=>desk.controller.state().stale.length===4,'idle editor ready');
  };
  const flush=async()=>{for(let n=0;n<20;n++)await new Promise(r=>setImmediate(r));};
  const poll=async()=>{document.dispatchEvent(new Event('visibilitychange'));await flush();};
  try {
    await mount();
    const fallback=()=>desk.host.children[0].children.find(n=>n.textContent==='No background runner connected; baking in this tab.');
    assert.equal(fallback().hidden,true,'unknown runner does not show fallback');
    resolveFirst(Response.json(remote));await flush();assert.equal(refreshes,0);assert.ok(!desk.host.textContent.includes('old GPU error'));
    await queue.enqueue(1,'key',false);remote={...remote,recent:[{id:'here-1',state:'done',round:1,baked:1}]};await poll();await poll();assert.equal(refreshes,1);
    assert.match(desk.host.querySelectorAll('output')[0].textContent,/out of date/);
    assert.match(desk.host.textContent,/Baked 1 lamp/);
    desk.controller.stop();await mount();await poll();assert.equal(refreshes,1,'new mount with same queue does not replay done');
    assert.match(desk.host.textContent,/Baked 1 lamp/);
    queue.begin(1);assert.doesNotMatch(desk.host.textContent,/Baked 1 lamp/);
    await queue.enqueue(1,'key',false);remote={...remote,recent:[{id:'here-2',state:'failed',round:1,error:'new GPU error'}]};await poll();await poll();
    assert.match(desk.host.textContent,/Bake failed: new GPU error/);desk.controller.stop();await mount();await poll();
    assert.match(desk.host.textContent,/Bake failed: new GPU error/);assert.equal(refreshes,1);
  } finally {desk?.controller.stop();queue.dispose();globalThis.fetch=nativeFetch;}
});
await check('background_controls_follow_jobs_refresh_manifest_and_keep_edits_opt_in', async () => {
  let job=null,listener,finishedListener,round=1,connected=false,cancelled=[],presses=0,refreshes=0;
  const background={onFinished:fn=>{finishedListener=fn;return()=>finishedListener=null;},connected:()=>connected,active:()=>job,round:()=>round,
    bake:async()=>presses++,cancel:async id=>cancelled.push(id),subscribe:fn=>{listener=fn;return()=>listener=null;}};
  const desk=await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),runtime:{background}});
  try {
    await until(()=>desk.controller.state().stale.length===4,'editor ready');
    const output=desk.host.querySelectorAll('output')[0],buttons=()=>desk.host.querySelectorAll('button');
    assert.ok(desk.host.children[0].children.some(n=>!n.hidden&&n.textContent==='No background runner connected; baking in this tab.'));
    connected=true;job={id:'pc',round:1,state:'queued',progress:{done:0,total:4}};listener({active:job,recent:[]});
    assert.equal(output.textContent,'Queued on the PC');
    const text=Object.getOwnPropertyDescriptor(Node.prototype,'textContent');let redraws=0;
    Object.defineProperty(output,'textContent',{configurable:true,get(){return text.get.call(this);},set(v){redraws++;text.set.call(this,v);}});
    desk.controller.syncBlocked();desk.controller.syncBlocked();assert.equal(redraws,0,'unchanged queue and round do not redraw');
    delete output.textContent;
    buttons().find(b=>b.textContent==='Re-bake all lighting').dispatchEvent(new Event('click'));await sleep(20);assert.equal(presses,1);
    job={...job,state:'running',progress:{done:0,total:0}};listener({active:job,recent:[]});assert.equal(output.textContent,'Starting on the PC');
    job={...job,cancel_requested:true};listener({active:job,recent:[]});assert.equal(output.textContent,'Cancelling on the PC');
    job={...job,cancel_requested:false};
    job={...job,state:'running',progress:{done:2,total:4}};listener({active:job,recent:[]});assert.equal(output.textContent,'Baking on the PC: 2 of 4');
    round=2;desk.controller.syncBlocked();assert.ok(desk.host.children[0].children.some(n=>!n.hidden&&n.textContent==='Edit made: the PC bake will be replaced on the next Bake'));
    assert.equal(presses,1,'edits never enqueue');
    buttons().find(b=>b.textContent==='Cancel').dispatchEvent(new Event('click'));await sleep(20);assert.deepEqual(cancelled,['pc']);
    // A second desk stands in for the PC uploading its completed manifest.
    const runner=await context('high',desk.server,null,{mode:'manual',display:false,poll:0});
    try {await runner.controller.start();} finally {runner.controller.stop();}
    const remoteWrites=desk.server.writes().length;
    const native=desk.controller.refresh;desk.controller.refresh=async()=>{refreshes++;await native();};
    const done={...job,state:'done'};job=null;listener({active:null,recent:[done]});finishedListener(done);
    await until(()=>output.textContent.startsWith('Lighting is up to date'),'PC manifest refresh');
    listener({active:null,recent:[done]});assert.equal(refreshes,1);
    assert.equal(desk.server.writes().length,remoteWrites);assert.equal(desk.renderer.log.renders,0);
    connected=false;listener({active:null,recent:[done]});
    assert.ok(desk.host.children[0].children.some(n=>n.hidden&&n.textContent==='No background runner connected; baking in this tab.'));
  } finally {desk.controller.stop();assert.equal(listener,null);}
});
await check('background_mismatch_uses_the_expected_editor_atlas_parts', async () => {
  const {createBakeQueue}=await import(file('static/twin/editor/bake_queue.js'));
  let desk, ownParts, id, result;
  const nativeFetch=globalThis.fetch;
  globalThis.fetch=async(url,init={})=>Response.json(init.method==='POST'?{id,state:'queued',round:1}
    :{runner:{connected:true},active:null,recent:result?[result]:[]});
  const queue=createBakeQueue({keyParts:()=>ownParts});
  const background={...queue,round:()=>1};
  const warn=console.warn;let warnings=0;console.warn=()=>warnings++;
  try {
    desk=await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),runtime:{background}});
    await queue.ready();
    await until(()=>desk.controller.state().stale.length===4,'editor ready');
    const key=await desk.controller.key(),own=ownParts=desk.controller.keyParts();
    const batch=own.parts.find(p=>p.id.includes('/batch:'));
    assert.ok(batch,'fixture has receiving batches');
    const parts=own.parts.map(p=>p===batch?{...p,key:'different'}:p);
    warnings=0;
    async function finish(jobId) {
      id=jobId;queue.begin(1);await queue.enqueue(1,key,false);
      result={id,state:'failed',round:1,key,error:'key-mismatch: runner',mismatch:{key:'runner',parts}};
      document.dispatchEvent(new Event('visibilitychange'));
      await until(()=>!!queue.result(),'mismatch result');
    }
    await finish('runtime-mismatch');
    assert.ok(desk.host.textContent.includes(`Bake failed: Bake runner built ${batch.label} differently`));
    assert.equal(warnings,1);
    ownParts=null;
    await finish('rebuilt-mismatch');
    assert.match(desk.host.textContent,/Bake failed: key-mismatch: runner/);
  } finally {console.warn=warn;desk?.controller.stop();queue.dispose();globalThis.fetch=nativeFetch;}
});
await check('manual_key_rejects_saving_and_unknown_lamps', async () => {
  for(const saving of [true,false]) {
    const reason='Saving edits; bake when they land';
    const desk=await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),
      runtime:{blocked:()=>saving?reason:''},api:(path,init,next)=>!saving&&path.startsWith('api/house/live')?Promise.resolve(Response.json({available:false,markers:[]})):next(path,init)});
    try {await assert.rejects(()=>desk.controller.key(),saving?/Saving edits/:/lamps unknown/);assert.equal(desk.server.writes().length,0);}
    finally {desk.controller.stop();}
  }
});
await check('runner_light_callback_can_cancel_before_the_next_light', async () => {
  let desk,notified=[];
  desk=await context('max',null,null,{poll:0,runtime:{onLight:async state=>{notified.push(state.done);desk.controller.cancel();}}});
  try {
    await until(()=>notified.length&&!desk.controller.state().baking,'callback cancellation');
    assert.deepEqual(notified,[1]);assert.equal(desk.controller.state().done,1);
    assert.equal(desk.controller.state().settled,false);
  } finally {desk.controller.stop();}
});
await check('runner_empty_house_receipt_is_opt_in_and_default_auto_path_is_unchanged', async () => {
  const defaultDesk=await context('max',null,[],{poll:0});
  try {
    await until(()=>defaultDesk.controller.state().key&&!defaultDesk.controller.state().blocked,'default mount');
    assert.equal(defaultDesk.server.writes().length,0,'legacy automatic empty layout stays read-only');
  } finally {defaultDesk.controller.stop();}
  const desk=await context('max',null,[],{poll:0,runtime:{allowEmpty:true}});
  try {
    await until(()=>[...desk.server.manifests.values()].some(m=>m.complete===true)&&!desk.controller.state().baking,'empty receipt');
    assert.deepEqual([...desk.server.manifests.values()][0].lights,{});
    assert.equal(desk.controller.state().settled,true);
  } finally {desk.controller.stop();}
});
await check('settled_waits_for_round_stamp_and_resets_on_new_run_and_cancel', async () => {
  let stampStarted, releaseStamp;
  const stamping = new Promise(resolve => stampStarted = resolve);
  const holdStamp = new Promise(resolve => releaseStamp = resolve);
  const desk = await context('max', null, [], {poll:0, runtime:{allowEmpty:true},
    api:async(path, init, next) => {
      if (init?.method === 'PUT' && JSON.parse(init.body).complete) {
        stampStarted(); await holdStamp;
      }
      return next(path, init);
    }});
  try {
    assert.equal(desk.controller.state().settled,false,'startup has no settlement');
    await stamping;
    assert.equal(desk.controller.state().settled,false,'the manifest write is still in flight');
    releaseStamp();
    await until(() => desk.controller.state().settled,'empty bake stamps its round');
    const again = desk.controller.start();
    assert.equal(desk.controller.state().settled,false,'starting another run clears settlement');
    await again;
    assert.equal(desk.controller.state().settled,true);
    desk.controller.cancel();
    assert.equal(desk.controller.state().settled,false,'cancel clears settlement');
  } finally { releaseStamp(); desk.controller.stop(); }
});
await check('unattended_bake_skips_idle_and_intermediate_display_reads', async () => {
  const previous = globalThis.requestIdleCallback;
  async function run(unattended) {
    let idles = 0, displayReads = 0, readsAtLight = [];
    globalThis.requestIdleCallback = callback => { idles++; setImmediate(callback); };
    const desk = await context('high', null, [k1, h1], {poll:0, runtime:{unattended,
      onLight:() => { readsAtLight.push(displayReads); }}, api(path, init, next) {
        if (!init?.method && path.endsWith('.png') && init?.headers && init.headers['If-None-Match'] !== '*') displayReads++;
        return next(path, init);
      }});
    try {
      await until(() => desk.controller.state().settled, 'run finishes and settles');
      const {complete, settled, stale, baked, error, staleGrids, done, total, grid} = desk.controller.state();
      assert.equal(complete, true);
      assert.deepEqual(stale, []);
      assert.deepEqual(staleGrids, []);
      assert.equal(error, null);
      assert.equal(baked.length, 2);
      assert.equal(idles > 0, !unattended);
      assert.equal(readsAtLight[0], 0);
      assert.equal(readsAtLight[1] > 0, !unattended);
      assert.ok(displayReads > readsAtLight[1], 'final display state is loaded');
      return {state:{complete, settled, stale, baked, error, staleGrids, done, total, points:grid.points, bytes:grid.bytes},
        manifests:desk.server.manifests, pages:desk.server.pages, grids:desk.server.grids};
    } finally { desk.controller.stop(); }
  }
  try { assert.deepEqual(await run(true), await run(false)); }
  finally { globalThis.requestIdleCallback = previous; }
});
await check('forced_mount_runs_once_and_resumes_the_same_job', async () => {
  const forceRound = 'forced-job-123';
  let first, resumed, complete;
  first = await context('max', null, null, {poll:0, runtime:{forceRound,
    onLight: state => { if (state.baked.length === 2) first.controller.cancel(); }}});
  try {
    await until(() => first.controller.state().baked.length && !first.controller.state().baking,'first claim interrupted');
    const {key,baked} = first.controller.state();
    assert.deepEqual(baked,['k1','k2']);
    assert.equal(first.server.manifests.get(key).forceRound,forceRound);
    first.controller.stop();
    resumed = await context('max', first.server, null, {poll:0, runtime:{forceRound}});
    await until(() => resumed.controller.state().baked.length && !resumed.controller.state().baking,'same id resumes');
    assert.deepEqual(resumed.controller.state().baked,['h1','c1']);
    const manifest = first.server.manifests.get(key);
    assert.equal(manifest.complete,true);
    assert.ok(Object.values(manifest.lights).every(entry => entry.forceRound === forceRound));
    assert.equal(resumed.controller.state().settled,true);
    resumed.controller.stop();
    complete = await context('max', first.server, null, {poll:0, runtime:{forceRound}});
    await until(() => complete.controller.state().settled,'same id can also resume a completed job');
    assert.deepEqual(complete.controller.state().baked,[]);
  } finally {first.controller.stop();resumed?.controller.stop();complete?.controller.stop();}
});
await check('merged_array_layer_limit_keeps_lights_real_time_and_accepts_the_boundary', async () => {
  const limited = await context('high',null,null,{maxArrayLayers:1,poll:0});
  let count;
  try {
    await until(()=>!!limited.controller.state().error,'layer overflow is observable');
    count=limited.controller.packing().layers.reduce((n,l)=>n+l.length,0);
    assert.ok(count>1);
    assert.match(limited.controller.state().error,/this GPU supports 1.*Using real-time lighting/);
    assert.equal(limited.controller.held(),null,'no oversized array allocated');
    assert.equal(limited.controller.materialsChanged(),false,'material edits can rebuild safely without baked uniforms');
    assert.deepEqual(limited.controller.fresh(),[],'no light loses its live fallback');
    assert.deepEqual(limited.controller.state().stale.sort(),['c1','h1','k1','k2']);
    await limited.controller.now();
    assert.equal(limited.renderer.log.renders,0,'no pointless bake starts');
    assert.equal(limited.controller.state().baking,false);
    assert.ok(!limited.server.calls.some(c=>c.path.endsWith('.png')),'no page fetched or published');
  } finally {limited.controller.stop();}
  const fits=await context('high',null,null,{maxArrayLayers:count,poll:0});
  try {
    await until(()=>!fits.controller.state().baking&&fits.controller.fresh().length===4,'exact layer limit fits');
    assert.equal(fits.controller.held().textures.banks[0].image.depth,count);
    assert.equal(fits.controller.state().error,null);
  } finally {fits.controller.stop();}
});
await check('invalid_ownership_rebuilds_instead_of_throwing_or_trusting_old_pages', async () => {
  const first=await context('high',null,null,{poll:0});let panel,repair;
  try {
    await until(()=>first.controller.fresh().length===4&&!first.controller.state().baking,'initial bake');
    const key=first.controller.state().key,server=first.server;
    first.controller.stop();
    const manifest=structuredClone(server.manifests.get(key));
    manifest.ownership.charts++;
    server.manifests.set(key,manifest);
    panel=await context('low',server,null,{poll:0});
    await until(()=>!!panel.controller.packing(),'reader recovers a layout');
    await panel.controller.refresh();await panel.controller.refresh();
    assert.deepEqual(panel.controller.fresh(),[],'even matching old publications are untrusted on repeated polls');
    panel.controller.stop();
    repair=await context('high',server,null,{poll:0});
    await until(()=>repair.controller.fresh().length===4&&!repair.controller.state().baking,'invalid ownership is rebuilt');
    assert.deepEqual([...repair.controller.state().baked].sort(),['c1','h1','k1','k2']);
    assert.equal(server.manifests.get(key).ownership.charts,manifest.ownership.charts-1);
    assert.ok(server.manifests.get(key).complete);
  } finally {first.controller.stop();panel?.controller.stop();repair?.controller.stop();}
});
await check('one_wall_reuses_stored_pages_and_rebakes_only_reaching_lights', async () => {
  const plan=structuredClone(job.plan),remote=[{device:'remote',building:'far',level:'L1',room:'far-lamp',at:[1005,5,6]}];
  const list=[k1,k2,h1,c1,...remote];
  const desk=await context('high',null,list,{plan,poll:0,farSurface:true,farLamp:true});let next;
  try {
    await until(()=>desk.controller.fresh().length===list.length&&!desk.controller.state().baking,'initial separated-building bake');
    const key=desk.controller.state().key,before=structuredClone(desk.server.manifests.get(key)),bytes=new Map(desk.server.pages);
    const edited=structuredClone(plan),wall=edited.buildings[0].walls[0];
    wall.faces={left:{color:'#224466'},right:{color:'#224466'}};
    desk.controller.stop();const since=desk.server.calls.length;
    next=await context('high',desk.server,list,{plan:edited,view:desk.view,poll:0,farSurface:true,farLamp:true});
    await until(()=>next.controller.state().key===key&&next.controller.packing(),'same stored atlas opens');
    const packed=next.controller.packing();
    const dirty=Object.keys(packed.entries).filter(id=>before.lights[id]?.key!==packed.entries[id].key);
    assert.ok(dirty.length>0&&dirty.length<list.length,'only physical reach becomes stale: '+JSON.stringify(dirty));
    assert.ok(remote.every(l=>!dirty.includes(l.device)),'remote lights remain fresh');
    const changedPages=new Set(dirty.flatMap(id=>packed.entries[id].pages));
    const untouched=[...new Set(remote.flatMap(l=>before.lights[l.device].pages))].filter(p=>!changedPages.has(p));
    assert.ok(untouched.length,'fixture has untouched stored pages: '+JSON.stringify({dirty,changedPages:[...changedPages],remote:remote.map(l=>before.lights[l.device]),pages:before.pages}));
    await until(()=>next.controller.fresh().length===list.length&&!next.controller.state().baking,'local rebake settles');
    assert.deepEqual([...next.controller.state().baked].sort(),dirty.sort(),'no unrelated light rebakes');
    for(const page of untouched) {
      assert.deepEqual(desk.server.pages.get(`${key}/${page}`),bytes.get(`${key}/${page}`),'untouched page bytes');
      assert.ok(!desk.server.calls.slice(since).some(c=>c.path===`api/house/bakes/${key}/${page}.png`&&c.full),'untouched page is not downloaded');
      assert.ok(!desk.server.calls.slice(since).some(c=>c.path===`api/house/bakes/${key}/${page}.png`&&c.method==='POST'),'untouched page is not rebaked');
    }
    console.log('  counts '+JSON.stringify({lights:list.length,rebaked:dirty.length,pages:before.pages,untouchedPages:untouched.length,dirtyPages:changedPages.size}));
  } finally {next?.controller.stop();desk.controller.stop();}
});
await check('material_revision_invalidates_bake_and_refreshes_affected_clones', async () => {
  const desk = await context('high',null,null,{materialRole:'interior_wall'});
  try {
    await until(() => desk.controller.fresh().length === 4 && !desk.controller.state().baking, 'initial bake');
    assert.equal(desk.controller.state().settled,true);
    const mesh = covered(desk.out.root).find(m => m.material.userData.materialId === 'material-baked');
    const clone = mesh.material;
    assert.equal(clone.userData.materialRevision,1,'metadata is present before the initial bake');
    assert.equal(desk.controller.materialsChanged(['unused']), false);
    assert.ok(desk.controller.fresh().length === 4);
    const {applyMaterialParams}=await import(file('static/twin/twin_library.js'));
    // Production updates the retained source first, then refreshes bake clones.
    for (const material of desk.out.materials.values()) if (material.name === mesh.material.name) {
      applyMaterialParams(material,{household:true,revision:2,params:{tint:'#56789a'},maps:{}},{id:'material-baked'},material.name,'high');
    }
    assert.equal(desk.controller.materialsChanged(['material-baked']), true);
    assert.equal(desk.controller.state().settled,false);
    assert.ok(desk.controller.state().stale.length, 'revision marks existing stale state');
    assert.equal(mesh.material,clone);assert.equal(mesh.material.color.getHexString(),'56789a');
    await desk.controller.refresh();
    assert.ok(desk.controller.state().stale.length,'the old publication cannot make the revision fresh again');
  } finally { desk.controller.stop(); }
});

await check('lightmapped_programs_compile_before_any_frame_draws_them', async () => {
  // The first baked light swaps lightmapped copies onto the house. Drawn before
  // their programs compiled, a full house froze the page for seconds.
  let originals = null, release = null, compiled = null;
  const desk = await context('high', null, null, { compileBehind(root) {
    compiled = covered(root).map(m => m.material);
    return new Promise(resolve => { release = resolve; });
  } });
  try {
    originals = covered(desk.out.root).map(m => m.material);
    await until(() => release, 'the first landed light compiles its programs');
    assert.ok(compiled.every((m, i) => m !== originals[i]), 'the compile sees the lightmapped copies');
    const meshes = covered(desk.out.root);
    assert.ok(meshes.every((m, i) => m.material === originals[i]), 'the plain materials stay on screen meanwhile');
    release();
    await until(() => meshes.every((m, i) => m.material === compiled[i]), 'the copies go on once compiled');
  } finally { release?.(); desk.controller.stop(); }
});

await check('every_placed_light_bakes_including_yard_and_fire_pit', async () => {
  // v2.499.839 left yard-room and fire-pit lights out of the bake: yard surfaces were not in
  // the atlas, so they never settled. The yard now bakes (user, 2026-11-13: "It seems silly to
  // have some lights baked and some not"), so they are in.
  const layout={markers:[
    {device_id:'indoor',kind:'light',placed:true,at:[1,2,8],room:'r',building:'b',level:'L1'},
    {device_id:'yard',kind:'light',placed:true,at:[30,40,8],room:'yard_rooms:1',building:null,level:null,yard:true},
    {device_id:'pit-light',kind:'light',placed:true,entity_id:'light.pit',at:[5,5,2],room:'r',building:'b',level:'L1'},
    {device_id:'nowhere',kind:'light',placed:true,at:[5,5,2],room:null,building:null,level:null},
    {device_id:'unplaced',kind:'light',placed:false,at:[1,1,8],room:'r',building:'b',level:'L1'}]};
  assert.deepEqual(lightsOf(layout).map(l=>l.device),['indoor','yard','pit-light']);
  assert.equal(lightsOf(layout)[1].yard,true);
  // Object lamps come from the scene, as live modes.js makes them. A fire pit owns its
  // light-domain marker's light; a lamp object with a marker stays that marker.
  const root=new THREE.Group(), pit=new THREE.Group(); pit.position.set(3,0,-4); root.add(pit);
  const flame=new THREE.MeshStandardMaterial(); flame.userData.objectLight={id:'fire_pit:f',entity:'light.pit',fire:true,fireLightAt:[0,1,0]};
  pit.add(new THREE.Mesh(new THREE.BoxGeometry(1,1,1),flame));
  const lamp=new THREE.MeshStandardMaterial(); lamp.userData.objectLight={id:'b:lamp1',entity:'light.lamp'};
  root.add(new THREE.Mesh(new THREE.BoxGeometry(1,2,1).translate(10,1,-10),lamp));
  const free=new THREE.MeshStandardMaterial(); free.userData.objectLight={id:'b:glow',entity:null};
  root.add(new THREE.Mesh(new THREE.BoxGeometry(1,1,1).translate(-6,.5,6),free));
  const withLamp={markers:[...layout.markers,{device_id:'lamp-marker',kind:'light',placed:true,entity_id:'light.lamp',at:[1,1,4],room:'r',building:'b',level:'L1'}]};
  const all=bakeLights(withLamp,root), ids=all.map(l=>l.device);
  assert.deepEqual(ids,['indoor','yard','lamp-marker','object:fire_pit:f','object:b:glow'],JSON.stringify(ids));
  const fire=all.find(l=>l.device==='object:fire_pit:f');
  assert.equal(fire.absolute,true);assert.equal(fire.range,18);
  assert.deepEqual(fire.at.map(v=>+v.toFixed(6)),[3/FT,4/FT,1/FT].map(v=>+v.toFixed(6)),'the fire light point in lot feet');
});
await check('lamp_object_light_anchors_transform_centroid_and_keep_no_anchor_fallback', async () => {
  const nearV=(a,b,eps=1e-6)=>b.forEach((v,i)=>assert.ok(Math.abs(a[i]-v)<=eps,`${a} != ${b}`));
  const record={
    fix:{height_m:2,turn:90}, size:[1,1,1],
    anchors:[
      {id:'l1',kind:'light',at:[.25,.3,.1],dir:[0,-1,0]},
      {id:'l2',kind:'light',at:[-.35,.9,.5],dir:[0,-1,0]},
      {id:'m',kind:'mount',at:[0,0,0],dir:[0,-1,0]},
    ],
  };
  const root=new THREE.Group(), host=new THREE.Group();
  host.scale.setScalar(FT); host.position.set(2*FT,0,-5*FT); host.rotation.y=Math.PI/4;
  root.add(host);
  const model=new THREE.Group(), inner=new THREE.Group();
  inner.position.set(-.5,-.2,.4);
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(.4,1.2,.4),new THREE.MeshStandardMaterial({color:'#dddddd'}));
  mesh.position.set(.5,.8,-.4); inner.add(mesh); model.add(inner);
  model.userData.modelRecord=record;
  const piece={id:'lamp-anchored',object_kind:'lamp',emissive:true,scale:1.5,scale_axes:[1.2,.75,1],
    mirror_x:true,mirror_y:false,rotation:40,pitch:10,roll:-5};
  applyObject(model,piece,{id:'b:lamp-anchored'});
  model.position.set(6,1,-7); placeLamp(host,model,piece,'b:lamp-anchored');
  const plain=new THREE.Group();
  plain.add(new THREE.Mesh(new THREE.BoxGeometry(.5,1.5,.5).translate(0,.75,0),new THREE.MeshStandardMaterial({color:'#dddddd'})));
  plain.userData.modelRecord={anchors:[]};
  applyObject(plain,{id:'lamp-plain',object_kind:'lamp',emissive:true},{id:'b:lamp-plain'});
  plain.position.set(1,0,-2); host.add(plain);
  root.updateMatrixWorld(true);
  const c=copyPoint(record,record.anchors[0].at).add(copyPoint(record,record.anchors[1].at)).multiplyScalar(.5);
  const expectedWorld=model.localToWorld(c.clone());
  const expectedLot=[expectedWorld.x/FT,-expectedWorld.z/FT,expectedWorld.y/FT];
  const plainBox=new THREE.Box3().setFromObject(plain);
  const plainTop=plainBox.getCenter(new THREE.Vector3()); plainTop.y=plainBox.max.y+.05;
  const expectedPlain=[plainTop.x/FT,-plainTop.z/FT,plainTop.y/FT];
  const {lights}=objectLightsOf(root,{markers:[]});
  assert.deepEqual(lights.map(l=>l.device).sort(),['object:b:lamp-anchored','object:b:lamp-plain']);
  const anchored=lights.find(l=>l.device==='object:b:lamp-anchored');
  assert.equal(anchored.range,18); assert.equal(anchored.absolute,true);
  nearV(anchored.at,expectedLot,1e-6);
  const noAnchor=lights.find(l=>l.device==='object:b:lamp-plain');
  nearV(noAnchor.at,expectedPlain,1e-6);
});
await check('lamp_heavy_stand_in_branches_match_full_model_light_point', async () => {
  const {rememberImport,loadModel,forgetImport,disposeObject}=await import(file('static/twin/twin_library.js'));
  const nearV=(a,b,eps=1e-6)=>b.forEach((v,i)=>assert.ok(Math.abs(a[i]-v)<=eps,`${a} != ${b}`));
  const prevFetch=globalThis.fetch, prevLocation=window.location, prevProgress=globalThis.ProgressEvent;
  const earlyId='import-'+'9'.repeat(32), fallbackId='import-'+'8'.repeat(32);
  const verts=new Float32Array([-.5,0,-.5,.5,0,-.5,.5,0,.5, -.5,0,-.5,.5,0,.5,-.5,0,.5, -.5,1,-.5,.5,1,.5,.5,1,-.5, -.5,1,-.5,-.5,1,.5,.5,1,.5]);
  const unitDoc={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
    meshes:[{primitives:[{attributes:{POSITION:0},material:0}]}],
    materials:[{pbrMetallicRoughness:{baseColorFactor:[1,1,1,1]}}],
    buffers:[{uri:'data:application/octet-stream;base64,'+Buffer.from(verts.buffer).toString('base64'),byteLength:verts.byteLength}],
    bufferViews:[{buffer:0,byteLength:verts.byteLength}],
    accessors:[{bufferView:0,componentType:5126,count:12,type:'VEC3',min:[-.5,0,-.5],max:[.5,1,.5]}]};
  const fix={height_m:2,turn:90}, anchors=[{id:'bulb',kind:'light',at:[.25,.5,.1],dir:[0,-1,0]}];
  window.location={href:'http://house.test/house/twin'};
  globalThis.ProgressEvent ||= class { constructor(type,values){ this.type=type; Object.assign(this,values); } };
  let fetches=0;
  globalThis.fetch=async input=>{
    const url=typeof input==='string'?input:input.url;
    if(url.startsWith('data:')) return new Response(Buffer.from(url.split(',')[1],'base64'));
    fetches++;
    return new Response(JSON.stringify(unitDoc),{status:200,headers:{'content-type':'model/gltf+json'}});
  };
  rememberImport({id:earlyId,kind:'furniture',model:'lamp.gltf',files:{'lamp.gltf':true},triangles:300001,size:[1,1,1],fix,anchors});
  rememberImport({id:fallbackId,kind:'furniture',model:'lamp.gltf',files:{'lamp.gltf':true},triangles:300001,fix,anchors});
  const piece={id:'lamp-heavy',object_kind:'lamp',emissive:true,scale:1.4,scale_axes:[1.1,.85,.9],mirror_x:true,mirror_y:false,rotation:37,pitch:8,roll:-6};
  try {
    const full=await loadModel(earlyId,{},undefined,{tier:'high'});
    fetches=0;
    const early=await loadModel(earlyId,{},undefined,{tier:'low'});
    assert.equal(early.userData.heavyStandIn,true);
    assert.equal(fetches,0,'early stand-in does not fetch the glTF');
    const fallback=await loadModel(fallbackId,{},undefined,{tier:'low'});
    assert.equal(fallback.userData.heavyStandIn,true);
    const root=new THREE.Group(), host=new THREE.Group();
    host.scale.setScalar(FT); host.position.set(2*FT,0,-5*FT); host.rotation.y=Math.PI/4;
    root.add(host);
    for (const [id,model] of [['b:full',full],['b:early',early],['b:fallback',fallback]]) {
      applyObject(model,piece,{id});
      model.position.set(6,1,-7);
      placeLamp(host,model,piece,id);
    }
    root.updateMatrixWorld(true);
    const {lights}=objectLightsOf(root,{markers:[]});
    const atOf=id=>lights.find(l=>l.device==='object:'+id)?.at;
    assert.ok(atOf('b:full')&&atOf('b:early')&&atOf('b:fallback'));
    nearV(atOf('b:early'),atOf('b:full'),1e-6);
    nearV(atOf('b:fallback'),atOf('b:full'),1e-6);
    for (const m of [full,early,fallback]) disposeObject(m);
  } finally {
    globalThis.fetch=prevFetch; window.location=prevLocation; globalThis.ProgressEvent=prevProgress;
    forgetImport(earlyId); forgetImport(fallbackId);
  }
});
await check('auto_placed_light_does_not_change_legacy_bake', async () => {
  const atlas=buildAtlas(await house(),job.plan,job.layout),original=liveLayout([k1,k2,h1,c1]);
  const withAuto=structuredClone(original);
  withAuto.markers.push({...original.markers[0],device_id:'auto',entity_id:'light.auto',placed:false});
  const before=bakeLights(original,null,job.plan),after=bakeLights(withAuto,null,job.plan);
  assert.deepEqual(after,before);
  const a=B.bakeLayout(atlas,job.layout,before),b=B.bakeLayout(atlas,job.layout,after);
  assert.deepEqual(b.entries,a.entries);assert.deepEqual(b.ownership,a.ownership);
});
await check('transcode_failure_is_observable_once_per_page_and_keeps_live_fallback', async () => {
  const desk=await context();
  try {await until(()=>!desk.controller.state().baking&&desk.controller.fresh().length===4,'publish legacy bake');}
  finally {desk.controller.stop();}
  const Worker=globalThis.Worker,log=console.error,errors=[];let wall;
  try {
    console.error=(...args)=>errors.push(args);
    globalThis.Worker=class {constructor(url,options) {
      if(!String(url).includes('codec_worker'))return new Worker(url,options);
      return {postMessage(job){setImmediate(()=>this.onmessage({data:{id:job.id,error:'codec transcode import broke'}}));},terminate(){}};
    }};
    wall=await context('low',desk.server,null,{poll:0});
    await until(()=>wall.controller.state().error,'transcode rejection is exposed');
    await wall.controller.refresh();
    const count=errors.length;assert.ok(count>0);
    assert.match(wall.controller.state().error,/codec transcode import broke/);
    assert.deepEqual(wall.controller.fresh(),[]);assert.equal(wall.renderer.log.renders,0);
    await wall.controller.refresh();await wall.controller.refresh();
    assert.equal(errors.length,count,'polling does not repeat page diagnostics');
  } finally {wall?.controller.stop();globalThis.Worker=Worker;console.error=log;}
});
await check('desk_page_error_survives_run_and_clears_after_successful_transcode', async () => {
  const publisher=await context();
  try {await until(()=>!publisher.controller.state().baking&&publisher.controller.fresh().length===4,'publish stored bake');}
  finally {publisher.controller.stop();}
  const Worker=globalThis.Worker,log=console.error,errors=[];let desk,broken=true;
  try {
    console.error=(...args)=>errors.push(args);
    globalThis.Worker=class {constructor(url,options) {
      if(!String(url).includes('codec_worker'))return new Worker(url,options);
      const worker=new CodecWorker(),post=worker.postMessage;
      worker.postMessage=function(job) {
        if(broken&&job.kind==='transcode')setImmediate(()=>this.onmessage({data:{id:job.id,error:'damaged desk page'}}));
        else post.call(this,job);
      };return worker;
    }};
    desk=await context('high',publisher.server,null,{poll:0});
    await until(()=>desk.controller.state().key&&desk.controller.state().error&&!desk.controller.state().baking,'desk finished automatic run');
    await desk.controller.now(); // run() clears job errors, but must retain page errors.
    assert.match(desk.controller.state().error,/damaged desk page/);
    const output=document.getElementById('twin-bake-controls').children.find(n=>n.tagName==='OUTPUT');
    assert.match(output.textContent,/damaged desk page/);assert.ok(!output.hidden);
    assert.ok(!output.textContent.includes('Try Bake lighting now'));
    const count=errors.length;await desk.controller.refresh();assert.equal(errors.length,count,'page diagnostics are deduplicated on a desk too');
    broken=false;await desk.controller.refresh();
    assert.equal(desk.controller.fresh().length,4);assert.equal(desk.controller.state().error,null);
    assert.ok(!output.textContent.includes('damaged desk page'));
  } finally {desk?.controller.stop();globalThis.Worker=Worker;console.error=log;}
});
await check('failed_mount_retries_from_existing_poll_and_finds_stored_bake',async()=>{
  const desk=await context();
  try {await until(()=>!desk.controller.state().baking&&desk.controller.fresh().length===4,'publish for retrying wall');}
  finally {desk.controller.stop();}
  const log=console.error,errors=[];console.error=(...args)=>errors.push(args);
  try {
    for(const step of ['live','manifest']) {
      let attempts=0,wall;
      const api=async(path,init,next)=>{
        if((step==='live'?path==='api/house/live':/^api\/house\/bakes\/[^/]+$/.test(path))&&++attempts===1)
          throw new TypeError('Failed to fetch '+step);
        return next(path,init);
      };
      try {
        wall=await context('low',desk.server,null,{poll:200,api});
        await until(()=>wall.controller.state().error,'mount failure reported');
        await until(()=>wall.controller.fresh().length===4,'later poll retries '+step+' and reads stored pages');
        assert.ok(attempts>=2);assert.equal(wall.controller.state().error,null);
      } finally {wall?.controller.stop();}
    }
    const Worker=globalThis.Worker;let published=false,throws=0,late;
    try {
      globalThis.Worker=class {constructor(url,options) {
        if(String(url).includes('codec_worker')&&++throws===1)throw new Error('codec mount failed');
        return new Worker(url,options);
      }};
      late=await context('low',desk.server,null,{poll:200,api:async(path,init,next)=>
        !published&&/^api\/house\/bakes\/[^/]+$/.test(path)?new Response(null,{status:404}):next(path,init)});
      await until(()=>late.controller.state().key,'wall waits for stored bake');published=true;
      await until(()=>late.controller.state().error==='codec mount failed','late begin failure is reported by poll');
      await until(()=>late.controller.fresh().length===4,'next poll retries failed begin after pending was cleared');
      assert.equal(late.controller.state().key,desk.controller.state().key,'retry retains the applied atlas and stored bake key');
      assert.equal(late.controller.state().error,null);assert.ok(throws>=2);
    } finally {late?.controller.stop();globalThis.Worker=Worker;}
    let broken=false,wall;
    try {
      wall=await context('low',desk.server,null,{poll:200,api:async(path,init,next)=>{
        if(broken&&/^api\/house\/bakes\/[^/]+$/.test(path))throw new SyntaxError('unexpected manifest structure');
        return next(path,init);
      }});
      await until(()=>wall.controller.fresh().length===4,'wall mounted');broken=true;
      await until(()=>wall.controller.state().error==='unexpected manifest structure','poll reports non-network failure');
      assert.ok(errors.some(args=>args.some(e=>e?.message==='unexpected manifest structure')));
    } finally {wall?.controller.stop();}
    let down=false,dropped=0,quiet;
    try {
      quiet=await context('low',desk.server,null,{poll:200,api:async(path,init,next)=>{
        if(down){++dropped;throw new TypeError('Failed to fetch');}
        return next(path,init);
      }});
      await until(()=>quiet.controller.fresh().length===4,'wall mounted before the network drops');
      const before=errors.length;down=true;
      await until(()=>dropped>=3,'polls continue while offline');
      assert.equal(quiet.controller.state().error,null,'an offline poll is not a bake failure');
      assert.equal(errors.length,before,'an offline poll logs nothing');
      assert.equal(quiet.controller.fresh().length,4,'the last complete pages stay lit');
      down=false;const seen=dropped;
      await new Promise(resolve=>setTimeout(resolve,700));
      assert.equal(dropped,seen);assert.equal(quiet.controller.state().error,null);assert.equal(quiet.controller.fresh().length,4);
    } finally {quiet?.controller.stop();}
  } finally {console.error=log;}
});
await check('worker_failures_are_visible_in_state_and_console', async () => {
  const Worker=globalThis.Worker, db=globalThis.indexedDB, log=console.error, timeout=globalThis.setTimeout, errors=[];
  let c;
  try {
    console.error=(...args)=>errors.push(args);
    for (const mode of ['throw','reject','error','unreadable','hang']) {
      // The silent-worker deadline is the module's own (600 s since the atlas left every browser).
      globalThis.setTimeout=(fn,ms,...args)=>timeout(fn,ms===ATLAS_TIMEOUT_MS&&mode==='hang'?0:ms,...args);
      globalThis.indexedDB=fakeIndexedDB();
      globalThis.Worker=class {
        constructor() { if(mode==='throw') throw new Error('worker module cannot resolve three'); }
        postMessage() { if(mode==='hang') return; setImmediate(()=> mode==='reject' ? this.onmessage({data:{error:'worker reach build rejected'}})
          : mode==='error' ? this.onerror({message:'worker failed importing three'}) : this.onmessageerror()); }
        terminate() {}
      };
      c=await context();
      await until(()=>c.controller.state().error,'worker failure is exposed',5000);
      const reason=c.controller.state().error;
      assert.match(reason,mode==='throw' ? /cannot resolve three/ : mode==='reject' ? /reach build rejected/
        : mode==='error' ? /failed importing three/ : mode==='hang' ? /timed out/ : /unreadable/);
      assert.equal(c.controller.state().key,null);assert.equal(c.controller.state().baking,false);
      assert.ok(errors.some(args=>args.some(x=>(x?.message||String(x)).includes(reason))),'console includes the actual reason');
      assert.deepEqual(c.controller.fresh(),[],'failed atlas keeps real-time fallback');
      c.controller.stop();c=null;
    }
  } finally {c?.controller.stop();globalThis.Worker=Worker;globalThis.indexedDB=db;console.error=log;globalThis.setTimeout=timeout;}
});
await check('controller_auto_bakes_loads_and_forces_a_second_run', async () => {
  const c = await context();
  try {
    await until(() => !c.controller.state().baking && c.controller.fresh().length === 4,
      'the controller must reach a loaded bake: ' + JSON.stringify(c.controller.state()));
    assert.deepEqual([...c.controller.fresh()].sort(), ['c1', 'h1', 'k1', 'k2']);
    assert.equal(c.controller.state().baked.length, 4);
    assert.equal(c.controller.state().stale.length, 0);
    const key = c.controller.state().key, before = structuredClone(c.server.manifests.get(key));
    const reflectionReasons=[];c.view.reflectionsChanged=reason=>reflectionReasons.push(reason);
    c.controller.light('k1', [255, 0, 0], 1); c.controller.light('k1', [255, 0, 0], 1); c.controller.light('k1', [255, 0, 0], 0);
    assert.deepEqual(reflectionReasons,['lamp','lamp'],'changed baked lamp tints use the coalescing path; identical tints do not request');
    assert.ok(covered(c.out.root).some(m => m.material.userData.lmBefore), 'the runtime actually patched materials');
    await c.controller.now();
    assert.equal(c.controller.state().baked.length, 8, 'force bakes all four room lights again');
    const forced = c.server.manifests.get(key);
    const receipts = Object.values(forced.lights).map(e => e.forceRound);
    assert.ok(receipts.every(r => typeof r === 'string' && r === receipts[0]), 'every light completed the same force');
    assert.equal(forced.forceRound, undefined, 'completed force has no pending marker');
    const withoutReceipts = Object.fromEntries(Object.entries(forced.lights).map(([id, {forceRound, ...e}]) => [id, e]));
    assert.deepEqual(withoutReceipts, before.lights, 'keys, slots and baked output stay the same');
    assert.deepEqual(c.server.bad, []);
    assert.ok(c.renderer.log.renders && c.renderer.log.reads, 'the controller ran the GPU entry point');
    const meshes = covered(c.out.root), material = meshes[0].material;
    const shader = { uniforms: {}, vertexShader: '#include <begin_vertex>', fragmentShader: '#include <lights_fragment_end>' };
    material.onBeforeCompile(shader, c.renderer);
    const data = shader.uniforms.lmTints.value.image;
    const p = B.bakeLayout(buildAtlas(await house(), job.plan, job.layout), job.layout, [k1, k2, h1, c1]);
    const slot = p.slots.k1;
    const assignment=slot.assignments.find(a=>p.banks[a.bank].charts.some(c=>c.id===a.chart&&c.room!==slot.room));
    const neighbour=assignment && p.banks[assignment.bank].charts.find(c=>c.id===assignment.chart);
    assert.ok(neighbour !== undefined, 'k1 has neighbouring receiving groups');
    const version = material.version, keyBefore = material.customProgramCacheKey(), programs = c.renderer.info.programs.length;
    c.controller.light('k1', [255, 0, 0], .75);
    const regionTexture=shader.uniforms.lmRegions.value.image;
    const address=neighbour.id*p.banks.length+assignment.bank;
    const owners=regionTexture.data[address*4+3];
    const owner=assignment.channel ? Math.floor(owners/4096) : owners%4096;
    const at = (owner-1)*4;
    assert.equal(owner,1,'neighbour chart points to k1 in the global tint texture');
    assert.equal(data.data[at], .75, 'the neighbouring chart receives the same tint');
    const frameState=JSON.stringify(c.controller.state()), requests=reflectionReasons.length;
    const renders=c.renderer.log.renders, reads=c.renderer.log.reads;
    for(let i=0;i<60;i++) {
      const intensity=.75*(.75+.35*i/59);
      c.controller.light('k1',[255,0,0],intensity,{frame:true});
      assert.equal(data.data[at],Math.fround(intensity));
    }
    assert.equal(reflectionReasons.length,requests,'frame tints never schedule reflection captures');
    assert.equal(JSON.stringify(c.controller.state()),frameState,'frame tints never touch bake state or keys');
    assert.equal(c.renderer.log.renders,renders);assert.equal(c.renderer.log.reads,reads);
    c.controller.light('k1',[255,0,0],.75);
    assert.equal(reflectionReasons.length,requests,'animation preserved the stored steady tint');
    assert.equal(data.data[at],.75);
    c.controller.light('k1', [255, 0, 0], 0);
    assert.equal(data.data[at], 0, 'toggle clears neighbouring texels');
    assert.equal(material.version, version); assert.equal(material.customProgramCacheKey(), keyBefore);
    assert.equal(c.renderer.info.programs.length, programs, 'toggle compiles nothing');
    published = c.server;
  } finally { c.controller.stop(); }
});
await check('controller_pauses_for_pointer_and_two_seconds_still', async () => {
  const c = await context();
  try {
    const event = type => Object.assign(new Event(type), { pointerId: 1 });
    c.renderer.domElement.dispatchEvent(event('pointerdown'));
    await until(() => c.controller.state().baking, 'an automatic run starts');
    assert.equal(c.controller.state().paused, true);
    await sleep(2200);
    assert.equal(c.renderer.log.renders, 0, 'no GPU work while dragging');
    window.dispatchEvent(event('pointerup')); await sleep(1000);
    assert.equal(c.controller.state().paused, true, 'still paused after one second');
    await until(() => !c.controller.state().baking && c.controller.fresh().length === 4, 'resumes after two seconds');
  } finally { c.controller.stop(); }
});
await check('low_controller_and_tier_keys', async () => {
  const c = await context('low');
  try {
    await until(() => c.controller.state().key !== null, 'the atlas worker returns');
    await sleep(1500);
    assert.deepEqual(c.controller.fresh(), []);
    assert.equal(c.renderer.log.renders, 0);
    assert.deepEqual(c.server.writes(), []);
    // B11: identical layouts must have identical keys on the desktop and Pi.
    const high = gen.buildTwin(job.plan, job.kit, 'high'); await high.ready;
    const low = gen.buildTwin(job.plan, job.kit, 'low'); await low.ready;
    assert.equal(buildAtlas(high.root, job.plan, job.layout).key, buildAtlas(low.root, job.plan, job.layout).key);
  } finally { c.controller.stop(); }
});
await check('bank_zero_reserves_unlit_rooms_and_only_changed_banks_expire', async () => {
  const root = await house(), atlas = buildAtlas(root, job.plan, job.layout);
  const first = B.bakeLayout(atlas, job.layout, [k1, k2, k3]);
  const second = B.bakeLayout(atlas, job.layout, [k1, k2, k3, h1, { ...h1, device: 'h2' }, { ...h1, device: 'h3' }],first.ownership);
  assert.deepEqual(first.banks[0].rooms.map(r => r.room).sort(),
    atlas.room.rooms.flatMap((r, i) => r.region ? [i] : []).sort(), 'B12: bank zero includes rooms with no lights');
  const ranking=s=>JSON.stringify(s.assignments.map(a=>[a.chartKey,a.bank,a.channel]).sort((a,b)=>a[0].localeCompare(b[0])));
  for(const id of ['k1','k2','k3']) assert.equal(second.entries[id].key===first.entries[id].key,
    ranking(second.slots[id])===ranking(first.slots[id]),'a key changes exactly when that light\'s own chart slot changes');
  for(const id of ['k1','k2','k3']) assert.equal(second.entries[id].key,first.entries[id].key,'new members below the cap cannot displace survivors');
  assert.equal(second.banks.length,3);
});
await check('partial_bake_loads_on_low_without_writes', async () => {
  assert.ok(published, 'the earlier controller published a bake');
  for (const m of published.manifests.values()) delete m.lights.c1;
  const since = published.writes().length, c = await context('low', published);
  try {
    await until(() => c.controller.fresh().length === 3, 'a panel loads the three complete lights');
    assert.deepEqual(c.controller.fresh().sort(), ['h1', 'k1', 'k2']);
    assert.deepEqual(c.controller.state().stale, ['c1']);
    assert.equal(c.renderer.log.renders, 0);
    assert.equal(published.writes().length, since);
  } finally { c.controller.stop(); }
});
await check('a_bank_page_with_no_light_is_never_held', async () => {
  // A distant room guarantees an unlit reserved page after nearby light spill
  // began covering several pages. That page is neither fetched nor held.
  const desk = await context('high', null, [c1], {farSurface:true});
  let key;
  try {
    await until(() => !desk.controller.state().baking && desk.controller.fresh().length === 1,
      'the Kitchen bake lands: ' + JSON.stringify(desk.controller.state()));
    key = desk.controller.state().key;
  } finally { desk.controller.stop(); }
  const since = desk.server.calls.length, c = await context('low', desk.server, [c1], {farSurface:true});
  try {
    await until(() => c.controller.fresh().length === 1, 'a panel draws the Changing room bake');
    const held = c.controller.held(), bank = held.banks[0];
    assert.equal(held.banks.length, 3);
    assert.ok(held.banks.slice(1).every(b=>b.lit.length===0&&b.layers===0),'unoccupied banks allocate no layers');
    assert.equal(held.textures.banks.length,1,'all logical banks use one physical texture');
    assert.equal(held.textures.banks[0].image.depth,held.banks.reduce((n,b)=>n+b.layers,0));
    assert.ok(bank.pages >= bank.lit.length, 'sparse banks reserve no extra GPU layers: ' + JSON.stringify(bank));
    assert.ok(bank.lit.length >= 1, 'the Kitchen lights hold all their reach pages: ' + JSON.stringify(bank));
    assert.equal(bank.layers, bank.lit.length, 'only lit pages are layers on the GPU: ' + JSON.stringify(bank));
    assert.equal(bank.size, job.layout.room.page, 'the lit layer is a whole page');
    const unlit = Array.from({ length: bank.pages }, (_, p) => p).filter(p => !bank.lit.includes(p));
    const baseline=await context('high',null,[c1]);
    try {
      await until(()=>!baseline.controller.state().baking&&baseline.controller.fresh().length===1,'baseline light bake lands');
      assert.deepEqual(held.banks,baseline.controller.held().banks,'adding a distant unlit room allocates no additional bank pages or GPU layers');
    } finally {baseline.controller.stop();}
    const got = c.server.calls.slice(since).filter(x => x.method === 'GET').map(x => x.path);
    for (const p of unlit) assert.ok(!got.includes(`api/house/bakes/${key}/${p}.png`), `the unlit page ${p} is never fetched: ` + JSON.stringify(got));
    assert.ok(got.includes(`api/house/bakes/${key}/${bank.lit[0]}.png`), 'the lit page is fetched');
    assert.deepEqual([...c.controller.fresh()].sort(), ['c1']);
    assert.deepEqual(c.server.writes(since), [], 'the panel writes nothing');
  } finally { c.controller.stop(); }
});
await check('a_wall_opened_before_the_bake_picks_it_up', async () => {
  // I1: a wall that mounts before any bake polls the key the desk will bake and draws the
  // bake when it lands, without a reload. M1: until then it keeps its own geometry.
  const server = fakeServer(), wall = await context('low', server, null, { poll: 300 });
  try {
    await until(() => wall.controller.state().key !== null, 'the wall computes its atlas key');
    await sleep(1000);
    assert.deepEqual(wall.controller.fresh(), [], 'no bake yet');
    assert.ok(covered(wall.out.root).every(m => !m.geometry.attributes.lmRoom), 'M1: with no bake the wall keeps its own geometry');
    const desk = await context('high', server);
    try {
      await until(() => !desk.controller.state().baking && desk.controller.fresh().length === 4, 'the desk bakes');
      assert.equal(wall.controller.state().key, desk.controller.state().key, 'the wall polls the key the desk bakes');
    } finally { desk.controller.stop(); }
    await until(() => wall.controller.fresh().length === 4, 'the wall picks the bake up without a reload: ' + JSON.stringify(wall.controller.state()));
    assert.ok(covered(wall.out.root).every(m => m.geometry.attributes.lmRoom), 'the atlas is applied once a bake exists');
    assert.equal(wall.renderer.log.renders, 0, 'the wall never bakes');
  } finally { wall.controller.stop(); }
});
let wallServer = null;
async function bakedWall(extra = {}) {
  if (!wallServer) {
    const desk = await context('high', null, [k1, k2, h1, c1]);
    try { await until(() => !desk.controller.state().baking && desk.controller.fresh().length === 4, 'the desk bakes'); }
    finally { desk.controller.stop(); }
    wallServer = desk.server;
  }
  const wall = await context('low', wallServer, [k1, k2, h1, c1], { poll: 0, ...extra });
  await until(() => wall.controller.fresh().length === 4, 'the wall draws the bake');
  return wall;
}
await check('a_poll_with_nothing_new_rebuilds_nothing', async () => {
  // I2: an unchanged manifest and 304 pages rebuild, re-upload and redraw nothing; a
  // changed page updates only its own layer of the array it lives in.
  const wall = await bakedWall(), server = wall.server;
  try {
    await new Promise(r => setTimeout(r, 150)); // the setup's model warm-up redraws once
    let renders = 0, refreshes = 0;
    wall.view.render = () => { renders++; };
    wall.view.live = { refresh: async () => { refreshes++; }, layout: () => liveLayout([k1, k2, h1, c1]) };
    const before = wall.controller.held(), since = server.calls.length;
    await wall.controller.refresh();
    const after = wall.controller.held();
    assert.deepEqual(after.versions, before.versions, 'no array texture is re-uploaded');
    assert.deepEqual(after.ids, before.ids, 'no array texture is replaced');
    assert.equal(renders, 0, 'nothing is redrawn'); assert.equal(refreshes, 0, 'the live layer is not refreshed');
    const gets = server.calls.slice(since).filter(c => c.method === 'GET' && c.path.endsWith('.png'));
    assert.ok(gets.length && gets.every(c => c.inm && !c.full), `every page is asked with its ETag and answers 304: ${JSON.stringify(gets)}`);
    const key = wall.controller.state().key, page = server.manifests.get(key).lights.k1.page;
    // What a render does: the GPU took every flagged layer.
    const arrays = wall.controller.held().textures;
    arrays.banks.forEach(t => t.clearLayerUpdates());
    await server.api(`api/house/bakes/${key}/${page}.png`, { method: 'POST', body: server.pages.get(`${key}/${page}`) });
    await wall.controller.refresh();
    const changed = wall.controller.held();
    assert.deepEqual(changed.ids, before.ids, 'a changed page keeps its array texture');
    assert.ok(changed.versions.banks[0] > before.versions.banks[0], 'the bank array is flagged');
    assert.deepEqual(changed.updates.banks[0], [changed.banks[0].base + changed.banks[0].lit.indexOf(page)], 'only the changed page\'s merged layer uploads');
    assert.deepEqual([...wall.controller.fresh()].sort(), ['c1', 'h1', 'k1', 'k2']);
  } finally { wall.controller.stop(); }
});
await check('lights_moved_while_open_follow_the_layout', async () => {
  // M3: the light list follows the live layer's layout: a light moved while the wall is
  // up stops drawing its old bake at once.
  const wall = await bakedWall();
  try {
    const moved = { ...h1, at: [h1.at[0] + 2, h1.at[1], h1.at[2]] };
    const atlas=buildAtlas(await house(),job.plan,job.layout);
    const before=B.bakeLayout(atlas,job.layout,[k1,k2,h1,c1]),next=B.bakeLayout(atlas,job.layout,[k1,k2,moved,c1],wall.server.manifests.get(wall.controller.state().key).ownership);
    const own=(p,id)=>JSON.stringify(p.slots[id].assignments.map(a=>[a.chartKey,a.bank,a.channel]));
    const expected=['k1','k2','c1'].filter(id=>own(before,id)===own(next,id));
    assert.deepEqual(expected.slice().sort(),['c1','k1','k2'],'the three unmoved lights retain every slot');
    wall.view.live = { refresh: async () => {}, layout: () => liveLayout([k1, k2, moved, c1]) };
    await wall.controller.refresh();
    assert.deepEqual([...wall.controller.fresh()].sort(), expected.sort(), 'only unchanged chart assignments stay fresh');
    assert.ok(!wall.controller.fresh().includes('h1'),'the moved light stops drawing its old bake');
    assert.deepEqual(wall.controller.state().stale.sort(),['k1','k2','h1','c1'].filter(id=>!expected.includes(id)).sort());
  } finally { wall.controller.stop(); }
});
await check('a_reopened_panel_uses_persisted_slots_instead_of_sorting_again', async () => {
  const {encodeSlots}=await import(file('static/twin/bake/slots.js'));
  const atlas=buildAtlas(await house(),job.plan,job.layout),list=[k1,k2,h1,c1],first=B.bakeLayout(atlas,job.layout,list);
  // This is a valid surviving slot from an earlier six-member assignment.
  // Its old neighbours are gone; it must keep the hole rather than compact.
  const assignment=first.slots.k1.assignments[0];assignment.bank=2;assignment.channel=1;
  const ownership=encodeSlots(first.slots,atlas.room.charts.length),server=fakeServer();
  server.manifests.set(atlas.key,{pages:first.pages,lights:{},densities:{room:job.layout.room.density},ownership});
  const desk=await context('high',server);let saved;
  try {
    await until(()=>!desk.controller.state().baking&&desk.controller.fresh().length===4,'desk uses historical channels');
    saved=structuredClone(server.manifests.get(atlas.key));
    assert.ok(desk.controller.held().banks[2].lit.length,'the surviving bank-two slot is really allocated');
  } finally {desk.controller.stop();}
  const panel=await context('low',server);
  try {
    await until(()=>panel.controller.fresh().length===4,'reopened panel reads all four historical slots');
    assert.equal(panel.renderer.log.renders,0,'the panel never re-bakes');
    assert.ok(panel.controller.held().banks[2].lit.length,'reload keeps the non-default slot');
    assert.deepEqual(server.manifests.get(atlas.key),saved,'panel read changes no history or keys');
  } finally {panel.controller.stop();}
});
await check('window_glow_inverts_each_mesh_once', async () => {
  // M2: the window glow looks up charts by room and inverts each mesh's matrix once.
  let inverts = 0;
  const invert = THREE.Matrix4.prototype.invert;
  THREE.Matrix4.prototype.invert = function () { inverts++; return invert.call(this); };
  let wall;
  try { wall = await bakedWall(); } finally { THREE.Matrix4.prototype.invert = invert; }
  try {
    let meshes = 0; wall.out.root.traverse(o => { if (o.isMesh) meshes++; });
    assert.ok(inverts <= meshes * 2, `matrix inversions ${inverts} for ${meshes} meshes`);
  } finally { wall.controller.stop(); }
});
await check('a_child_never_bakes', async () => {
  // M4: the bake lease is parents-only; a child's High view shows no button and never bakes.
  const host = new Node('div');
  const c = await context('high', null, null, { deny: true, host });
  try {
    await until(() => c.controller.state().key !== null, 'the atlas key');
    await sleep(2500);
    assert.equal(c.controller.state().baking, false, 'no run starts');
    assert.equal(c.renderer.log.renders, 0, 'no GPU work');
    assert.deepEqual(c.server.writes(), [], 'nothing is uploaded');
    const find = n => n.id === 'twin-bake-controls' || n.children.some(find);
    assert.ok(!find(host), 'no Bake lighting now for a child');
  } finally { c.controller.stop(); }
});

await check('legacy_sky_metadata_is_ignored_without_fetch_or_gpu_storage', async () => {
  const desk = await context();
  try {
    await until(() => !desk.controller.state().baking && desk.controller.fresh().length === 4, 'room bake completes');
  } finally { desk.controller.stop(); }
  const key = desk.controller.state().key, manifest = desk.server.manifests.get(key);
  // A legacy field must have no influence on light keys, requested pages or textures.
  manifest.sky = {page: 63, channel: 0, pages: 1};
  manifest.densities.sky = 1;
  const since = desk.server.calls.length, wall = await context('low', desk.server, null, {poll: 0});
  try {
    await until(() => wall.controller.fresh().length === 4, 'legacy manifest loads all room lights');
    const held = wall.controller.held();
    for (const section of [held, held.textures, held.versions, held.ids, held.updates])
      assert.ok(!Object.hasOwn(section, 'sky'), 'no sky GPU storage');
    assert.ok(!desk.server.calls.slice(since).some(c => c.path === `api/house/bakes/${key}/63.png`), 'legacy sky page never fetched');
    assert.equal(wall.renderer.log.renders, 0);
  } finally { wall.controller.stop(); }
});
await check('a_missing_secondary_reach_page_keeps_the_light_real_time', async () => {
  const desk = await context(); let key;
  try {
    await until(() => !desk.controller.state().baking && desk.controller.fresh().length === 4, 'desk bake lands');
    key=desk.controller.state().key;
  } finally { desk.controller.stop(); }
  const manifest=desk.server.manifests.get(key), entry=manifest.lights.k1;
  assert.ok(entry.pages.length>1,'fixture: k1 crosses multiple pages');
  const missing=entry.pages[1]; desk.server.pages.delete(`${key}/${missing}`);
  const wall=await context('low',desk.server);
  try {
    await until(() => wall.controller.held() !== null, 'wall atlas loaded'); await sleep(1000);
    assert.ok(!wall.controller.fresh().includes('k1'),'a first page alone cannot make a light fresh');
    assert.ok(wall.controller.state().stale.includes('k1'));
    assert.equal(wall.renderer.log.renders,0,'panel uses the unchanged real-time fallback');
  } finally { wall.controller.stop(); }
});
await check('crowded_charts_keep_all_lights_baked_somewhere', async () => {
  // Forty separate lights crowding the same charts. Lights at exactly one spot now share one
  // channel (shareColocated, owner 2026-11-21), so each sits 0.01 ft from the next: still the
  // same surfaces and the same contention, but forty lights.
  const placed=Array.from({length:40},(_,i)=>({...k1,device:'cap-'+String(i).padStart(2,'0'),at:[k1.at[0]+i*.01,k1.at[1],k1.at[2]]}));
  const desk=await context('high',null,placed);
  try {
    const expected=B.bakeLayout(buildAtlas(await house(),job.plan,job.layout),job.layout,placed);
    assert.equal(Object.keys(expected.entries).length,40,'coincident equal contributors all own charts somewhere');
    await until(()=>!desk.controller.state().baking&&desk.controller.fresh().length===40,
      'all lights finish their owned chart bakes',120000);
    const fresh=new Set(desk.controller.fresh());
    assert.equal(desk.controller.held().banks.length,3);
    assert.equal(desk.controller.state().baked.length,40);
    assert.equal(desk.controller.state().stale.length,0);
    assert.deepEqual([...fresh].sort(),placed.map(l=>l.device));
    const mesh=covered(desk.out.root)[0],shader={uniforms:{},vertexShader:'#include <begin_vertex>',fragmentShader:'#include <lights_fragment_end>'};
    mesh.material.onBeforeCompile(shader,desk.renderer);
    const held = desk.controller.held(), packing = desk.controller.packing(), texture = held.textures.banks[0];
    assert.equal(held.textures.banks.length,1,'three logical banks share one physical texture');
    assert.equal(shader.uniforms.lmBanks.value,texture);
    assert.equal(texture.image.depth,packing.layers.reduce((n,l)=>n+l.length,0));
    assert.equal((shader.fragmentShader.match(/uniform\s+highp\s+sampler2DArray\s+/g)||[]).length,1);
    for (let b=0;b<packing.banks.length;b++) {
      for (const [chart,page] of packing.banks[b].charts) {
        const [x,y]=M.chartAddress(chart,b,packing.banks.length);
        assert.equal(shader.uniforms.lmRegions.value.image.data[(y*1024+x)*4+2],
          held.banks[b].base+Math.max(0,packing.layers[b].indexOf(page)),'chart regions use merged layers');
      }
      for (let layer=0;layer<packing.layers[b].length;layer++) {
        const offset=packing.offsets[b]; // Server page addresses do not change.
        const bytes=desk.server.pages.get(`${desk.controller.state().key}/${offset+packing.layers[b][layer]}`);
        const decoded=await M.transcodePage(T,bytes,texture.format);
        for(let mip=0;mip<texture.mipmaps.length;mip++) {
          const per=decoded.mipmaps[mip].data.length,start=(held.banks[b].base+layer)*per;
          assert.deepEqual(texture.mipmaps[mip].data.slice(start,start+per),decoded.mipmaps[mip].data,
            `bank ${b} layer ${layer}, mip ${mip}: unchanged page bytes at the merged layer`);
        }
      }
    }
    const owners=shader.uniforms.lmRegions.value.image.data;
    const indices=new Set();
    for(let i=3;i<owners.length;i+=4) {indices.add(owners[i]%4096);indices.add(Math.floor(owners[i]/4096));}
    indices.delete(0);assert.equal(indices.size,40,'every light owns chart texels, beyond the six-light local cap');
    assert.ok(mesh.geometry.attributes.lmRoom.array instanceof Int16Array,'compact chart indices are used when they fit');
    assert.equal(mesh.geometry.attributes.lmLightPage,undefined,'the unused base page attribute is released');
    const b=held.banks.findLastIndex(bank=>bank.layers>0), layer=held.banks[b].layers-1;
    assert.ok(b>0,'update exercises a later bank');
    const page=packing.offsets[b]+packing.layers[b][layer],key=desk.controller.state().key,version=texture.version;
    texture.clearLayerUpdates();
    await desk.server.api(`api/house/bakes/${key}/${page}.png`,{method:'POST',body:desk.server.pages.get(`${key}/${page}`)});
    await desk.controller.refresh();
    assert.ok(texture.version>version);
    assert.deepEqual([...texture.layerUpdates],[held.banks[b].base+layer],'later-bank ETag update uploads only its merged layer');
    const snapshot=desk.controller.snapshot(),since=desk.server.calls.length;
    desk.controller.stop();
    const panel=await context('low',desk.server,placed,{view:{bake:{snapshot:()=>snapshot}},poll:0});
    try {
      await until(()=>panel.controller.fresh().length===40,'retained multi-bank pages stay fresh');
      const copy=panel.controller.held().textures.banks[0];
      assert.notEqual(copy.uuid,texture.uuid);
      assert.deepEqual(copy.mipmaps,texture.mipmaps,'every retained merged layer and mip is copied');
      assert.deepEqual(panel.controller.snapshot().bankBase,snapshot.bankBase);
      assert.ok(!desk.server.calls.slice(since).some(c=>c.method==='GET'&&c.path.endsWith('.png')),
        'retained pages with unchanged signatures need no page fetch');
    } finally {panel.controller.stop();}
  } finally {desk.controller.stop();}
});

await check('fixture_groups_bake_twice_settle_and_populate_shape_rows', async () => {
  const {lightSource}=await import(file('static/twin/bake/reach.js'));
  const {MAX_LINE_PIECES}=await import(file('static/twin/live/fixture_geometry.js'));
  const source=lightSource(job.plan,k1).source, at=[source.x/gen.FT,-source.z/gen.FT,source.y/gen.FT];
  const point=(id,x=0)=>({id:'fixture:'+id,shape:'point',ref:'absolute',at:[at[0]+x,at[1],at[2]]});
  const fixtureLayout={light_fixtures:{
    'light.spot':[{...point('s'),shape:'spot',aim:[at[0]+2,at[1],0],cone_deg:60,softness:.3}],
    'light.rect':[{...point('a'),shape:'area',size_ft:[2,2],facing:'down'}],
    'light.sum':[point('one',-1),point('two',1)]}};
  const desk=await context('high',null,[],{fixtureLayout});
  try {
    await until(()=>desk.controller.fresh().length===3&&!desk.controller.state().baking,'fixture groups bake');
    assert.deepEqual(desk.controller.state().stale,[]);
    assert.equal(desk.controller.state().baked.length,3,'one publication per entity');
    const mesh=covered(desk.out.root)[0],shader={uniforms:{},vertexShader:'#include <begin_vertex>',fragmentShader:'#include <lights_fragment_end>'};
    mesh.material.onBeforeCompile(shader,desk.renderer);
    const t=shader.uniforms.lmTints.value;assert.equal(t.image.height,5+3*MAX_LINE_PIECES);assert.equal(t.image.width,3);
    assert.deepEqual([t.image.data[24],t.image.data[28],t.image.data[32]],[1,2,3]);
    assert.ok(t.image.data[34]>0,'the sum scale reaches the shader');
    const manifest=desk.server.manifests.get(desk.controller.state().key);
    const atlas=buildAtlas(await house(),job.plan,job.layout);
    assert.equal(atlas.key,desk.controller.state().key,'second baker uses the identical receiver geometry');
    const again=B.createBaker(desk.view,{renderer:desk.renderer,atlas,layout:job.layout,
      lights:bakeLights(fixtureLayout,null,job.plan),api:desk.server.api,codec:{}});
    assert.deepEqual(await again.staleLights(),[],'second sum run has nothing to bake');
    const reads=desk.renderer.log.reads;
    assert.equal(await again.bakeNext(),null);assert.equal(desk.renderer.log.reads,reads);again.cancel();
    assert.equal(t.image.data[34],Math.fround(manifest.lights['light.sum'].scale),'decode scale is the published manifest value');
    desk.controller.light('light.spot',[255,100,50],1);assert.ok(t.image.data[0]>0);
    await desk.controller.now();
    assert.deepEqual(desk.controller.state().stale,[]);assert.equal(desk.controller.state().baked.length,6);
    assert.deepEqual(desk.controller.fresh().sort(),['light.rect','light.spot','light.sum']);
  } finally {desk.controller.stop();}
});
await check('rect_cap_changes_shading_only',async()=>{
  const {TIERS}=await import(file('static/twin/twin_tiers.js'));
  const {createHash}=await import('node:crypto');
  const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
  const {lightSource}=await import(file('static/twin/bake/reach.js'));
  const source=lightSource(job.plan,k1).source,at=[source.x/gen.FT,-source.z/gen.FT,source.y/gen.FT];
  const fixtureLayout={light_fixtures:Object.fromEntries(Array.from({length:3},(_,i)=>['light.rect'+i,
    [{id:'fixture:a'+i,shape:'area',ref:'absolute',at:[at[0]+i*.1,at[1],at[2]],size_ft:[2,2],facing:'down'}]]))};
  const cap=TIERS.high.bakedRects,server=fakeServer();let c;
  try {
    const captures=[];
    for(const limit of [2,16]) {
      TIERS.high.bakedRects=limit;
      // Give both caps the identical empty bake store. Re-encoding an older
      // lossy page would measure compression drift rather than a tier input.
      server.pages.clear();server.manifests.clear();server.etags.clear();
      const channels=[];observeEncode=job=>channels.push(job.channels.map(hash));
      c=await context('high',server,[],{fixtureLayout,poll:0});
      await until(()=>c.controller.fresh().length===3&&!c.controller.state().baking,'all rect entities land');
      const mesh=covered(c.out.root)[0],shader={uniforms:{},vertexShader:'#include <begin_vertex>',fragmentShader:'#include <lights_fragment_end>'};
      mesh.material.onBeforeCompile(shader,c.renderer);
      const data=[...shader.uniforms.lmTints.value.image.data],key=c.controller.state().key;
      captures.push({inputs:bakeLights(fixtureLayout,null,job.plan),packing:structuredClone(c.controller.packing()),
        manifest:JSON.stringify(server.manifests.get(key)),pages:[...server.pages].map(([key,bytes])=>[key,hash(bytes)]).sort(),
        // Pages encode side by side, so they can finish in either order.
        channels:channels.map(c=>c.join()).sort(),data});
      c.controller.stop();c=null;
    }
    const [low,high]=captures;
    assert.deepEqual(high.inputs,low.inputs);assert.deepEqual(high.packing.entries,low.packing.entries);
    assert.deepEqual(high.packing.slots,low.packing.slots);assert.deepEqual(high.packing.banks,low.packing.banks);
    assert.equal(high.manifest,low.manifest,'manifest text is independent of the cap');assert.deepEqual(high.pages,low.pages);assert.deepEqual(high.channels,low.channels);
    assert.notDeepEqual(high.data,low.data,'the shader uniform list changes');
    const flags=t=>Array.from({length:3},(_,i)=>t[(2*3+i)*4+3]);
    assert.equal(flags(low.data).reduce((a,b)=>a+b,0),2);assert.equal(flags(high.data).reduce((a,b)=>a+b,0),3);
  } finally {c?.controller.stop();TIERS.high.bakedRects=cap;observeEncode=null;}
});
await check('five_mixed_entries_become_fresh_and_force_bake_again',async()=>{
  const {lightSource}=await import(file('static/twin/bake/reach.js'));
  const source=lightSource(job.plan,k1).source,at=[source.x/gen.FT,-source.z/gen.FT,source.y/gen.FT];
  const point=(id,dx=0)=>({id:'fixture:'+id,shape:'point',ref:'absolute',at:[at[0]+dx,at[1],at[2]]});
  const fixtureLayout={light_fixtures:{
    'light.spot':[{...point('s'),shape:'spot',aim:[at[0],at[1],0],cone_deg:60,softness:.3}],
    'light.panel':[{...point('a'),shape:'area',size_ft:[3,2],facing:'down'}],
    'light.line':[{id:'fixture:l',shape:'line',ref:'absolute',path:[at,[at[0]+9,at[1],at[2]]],facing:'down',width_in:.5}],
    'light.sum':[point('one',-1),point('two',1)]}};
  const desk=await context('high',null,[k2],{fixtureLayout,poll:0});
  try {
    await until(()=>desk.controller.fresh().length===5&&!desk.controller.state().baking,'all five entries fresh');
    assert.equal(desk.controller.state().baked.length,5);assert.deepEqual(desk.controller.state().stale,[]);
    for(let i=0;i<3;i++)await desk.controller.refresh();
    assert.equal(desk.controller.state().baked.length,5,'unchanged refresh does not restart the bake');
    const key=desk.controller.state().key,m=desk.server.manifests.get(key);
    const sumScale=m.lights['light.sum'].scale;assert.ok(sumScale>0);
    m.lights['light.sum'].scale*=2;
    const sumPages=m.lights['light.sum'].pages;
    desk.server.fail=(method,path)=>method==='GET'&&sumPages.some(p=>path.endsWith('/'+p+'.png'))?500:null;
    try {
      await desk.controller.refresh();
      assert.ok(desk.controller.state().stale.includes('light.sum'),'old held bytes cannot become fresh with a new scale while replacements are offline');
    } finally {desk.server.fail=null;}
    delete m.lights['light.sum'].scale;
    await desk.controller.refresh();assert.ok(desk.controller.state().stale.includes('light.sum'),'missing scale leaves sum real-time');
    const wall=await context('low',desk.server,[k2],{fixtureLayout,poll:0});
    try {
      await until(()=>wall.controller.fresh().length===4,'reader refuses a sum with no scale');
      assert.ok(wall.controller.state().stale.includes('light.sum'));
    }finally{wall.controller.stop();}
    const oldFill=FILL.value;FILL.value*=4;
    try {
    await desk.controller.now();
    assert.equal(desk.controller.state().baked.length,10);assert.deepEqual(desk.controller.state().stale,[]);
    assert.equal(desk.controller.fresh().length,5);
    const nextScale=desk.server.manifests.get(key).lights['light.sum'].scale;
    assert.ok(nextScale>sumScale,'a later rendered bake publishes its new scale');
    const panel=await context('low',desk.server,[k2],{fixtureLayout,poll:0});
    try {await until(()=>panel.controller.fresh().length===5,'reopened reader adopts rendered scale');}
    finally {panel.controller.stop();}
    } finally {FILL.value=oldFill;}
  }finally{desk.controller.stop();}
});

// Control just the retry clock; GPU/worker/frame scheduling still runs normally.
async function retryClock(work) {
  const nativeSet = globalThis.setTimeout, nativeClear = globalThis.clearTimeout, now = Date.now;
  const tasks = new Map(); let offset = 0;
  globalThis.setTimeout = (fn, ms, ...args) => {
    if (ms !== 1000) return nativeSet(fn, ms, ...args);
    const token = {}; tasks.set(token, () => fn(...args)); return token;
  };
  globalThis.clearTimeout = token => { if (!tasks.delete(token)) nativeClear(token); };
  Date.now = () => now() + offset;
  try { await work(async ms => {
    offset += ms;
    const callbacks = [...tasks.values()]; tasks.clear(); callbacks.forEach(fn => fn());
    await sleep(10);
  }); } finally { globalThis.setTimeout = nativeSet; globalThis.clearTimeout = nativeClear; Date.now = now; }
}
const outputOf = desk => desk.host.querySelectorAll('output')[0];
const buttonsOf = desk => desk.host.querySelectorAll('button');
const signedOut = 'Home Assistant signed this tab out. Open Chauffeur in Home Assistant (or use your usual app address), then press Resume.';

await check('editor_queue_and_runtime_keep_results_current', async () => {
  const {createBakeQueue, startEditorBake} = await import(file('static/twin/editor/bake_queue.js'));
  const round = 5, previousFetch = globalThis.fetch;
  let status = {runner:{connected:false}, active:null, recent:[]};
  globalThis.fetch = async (url, init) => init?.method === 'POST' && String(url).endsWith('/cancel')
    ? Response.json({detail:'Cancel was refused'}, {status:503}) : Response.json(status);
  const queue = createBakeQueue();
  queue.setRound(round);
  const background = {...queue, round:()=>round};
  let desk, release, press;
  const poll = async () => {
    document.dispatchEvent(new Event('visibilitychange'));
    await sleep(0);
  };
  try {
    await queue.ready();
    for (const interrupt of ['stop', 'materialsChanged', 'relight']) {
      release = null;
      let layout = liveLayout([k1, k2, h1, c1]);
      desk = await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),
        view:{live:{layout:()=>layout}},runtime:{background},api:async (path,init,next)=>{
          if (path.endsWith('/lease') && !path.includes('/0000000000000000/') &&
              JSON.parse(init.body).action === 'acquire' && !release)
            await new Promise(resolve=>release=resolve);
          return next(path,init);
        }});
      try {
        press = startEditorBake(queue,desk.controller,()=>round);
        await until(()=>!!release,'real editor press reaches a lease');
        const changedState = {...layout, states:{k1:{state:'on',attributes:{rgb_color:[255,0,0]}}},
          markers:layout.markers.map(m=>({...m,state:'on',rgb_color:[255,0,0]}))};
        assert.deepEqual(bakeLights(layout,desk.out.root,desk.view.plan),
          bakeLights(changedState,desk.out.root,desk.view.plan));
        layout = changedState; await desk.controller.refresh();
        assert.equal(queue.result(),null,'HA state and colour do not interrupt the bake');
        if (interrupt === 'relight') {
          layout = liveLayout([k2,h1,c1]);
          await desk.controller.refresh();
        } else desk.controller[interrupt]();
        const reason = {stop:'The view was rebuilt.',materialsChanged:'A material changed during the bake.',
          relight:'A lamp changed during the bake.'}[interrupt];
        assert.equal(queue.result()?.text,'Bake failed: '+reason+' Press Bake lighting again.');
      } finally {
        desk.controller.stop(); release?.(); await press;
      }
    }
    desk = await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),
      runtime:{background}});
    const first = {id:'first',round,state:'running',created:1};
    status = {runner:{connected:true},active:first,recent:[]};
    await poll();
    assert.equal(queue.result(),null,'another editor starts a new bake');
    assert.match(desk.host.textContent,/Starting on the PC/);
    assert.doesNotMatch(desk.host.textContent,/Bake failed/);
    await assert.rejects(queue.cancel(first.id),/Cancel was refused/);
    await poll();
    assert.equal(queue.result()?.text,'Bake failed: Cancel was refused');
    status.active = null; status.recent = [{...first,state:'done',baked:4}];
    await poll();
    assert.equal(queue.result()?.text,'Baked 4 lamps');
    assert.match(desk.host.textContent,/Baked 4 lamps/);
    const second = {id:'second',round,state:'running',created:2};
    status.active = second;
    await poll();
    assert.equal(queue.result(),null);
    status.active = {id:'third',round,state:'queued',created:3};
    status.recent = [{...second,state:'cancelled'},...status.recent];
    await poll();
    assert.equal(queue.result(),null,'a finish cannot replace newer progress');
    assert.match(desk.host.textContent,/Queued on the PC/);
    assert.doesNotMatch(desk.host.textContent,/Bake cancelled/);
  } finally {desk?.controller.stop();queue.dispose();globalThis.fetch=previousFetch;}
});
await check('joining_local_press_preserves_lamps_already_baked', async () => {
  const results = [];
  let desk, joined = false;
  desk = await context('high',null,null,{mode:'manual',display:false,poll:0,runtime:{
    async onLight() {
      if (!joined) { joined = true; await desk.controller.start(result=>results.push(result)); }
    }
  }});
  try {
    await desk.controller.start(()=>assert.fail('latest press owns the result'));
    assert.deepEqual(results,[{state:'done',baked:4}]);
  } finally {desk.controller.stop();}
});
await check('early_forced_failure_cannot_consult_the_previous_baker', async () => {
  let deny = false;
  const desk = await context('high',null,null,{mode:'manual',display:false,poll:0,api:(path,init,next)=>{
    if (deny && path === 'api/house/models') return Promise.resolve(new Response('',{status:401}));
    return next(path,init);
  }});
  try {
    await desk.controller.start();
    assert.equal(desk.controller.state().baked.length,4);
    deny = true;
    await desk.controller.now();
    assert.ok(desk.controller.state().paused);
    deny = false;
    await desk.controller.resume();
    assert.equal(desk.controller.state().baked.length,8);
  } finally {desk.controller.stop();}
});
await check('ordinary_press_after_a_cancelled_rebake_bakes_nothing_fresh', async () => {
  let armed = false, cancelled = 0;
  const desk = await context('high',null,null,{mode:'manual',display:false,poll:0,api:(path,init,next)=>{
    if (armed && path.endsWith('/lease')) { // before the saved bake records the re-bake, which then resumes by design
      armed = false; ++cancelled; desk.controller.cancel(); }
    return next(path,init);
  }});
  try {
    await desk.controller.start();
    assert.equal(desk.controller.state().baked.length,4);
    armed = true;
    await desk.controller.now(()=>{});
    assert.equal(cancelled,1);
    const before = desk.controller.state().baked.length, results = [];
    await desk.controller.start(result=>results.push(result));
    assert.equal(desk.controller.state().baked.length,before,'the abandoned re-bake must not force every lamp');
    assert.deepEqual(results,[{state:'done',baked:0}]);
  } finally {desk.controller.stop();}
});
await check('ordinary_press_joining_a_rebake_keeps_it_forced', async () => {
  let armed = false; const results = [];
  const desk = await context('high',null,null,{mode:'manual',display:false,poll:0,api:(path,init,next)=>{
    if (armed && path.endsWith('/lease')) { armed = false; desk.controller.start(result=>results.push(result)); }
    return next(path,init);
  }});
  try {
    await desk.controller.start();
    armed = true;
    await desk.controller.now(()=>{});
    assert.equal(armed,false);
    assert.equal(desk.controller.state().baked.length,8,'every lamp is baked again');
    assert.deepEqual(results,[{state:'done',baked:4}]);
  } finally {desk.controller.stop();}
});
await check('abandoned_rebake_never_forces_a_later_press_or_resume', async () => {
  // How the re-bake is withdrawn while its lease is asked for, then what the person presses next.
  for (const [withdraw, press] of [['cancel','start'],['cancel','resume'],['material','start'],['block','start'],['unwinding','start']]) {
    let armed = false, reason = '', queued = null; const results = [];
    const desk = await context('high',null,null,{mode:'manual',display:false,poll:0,blocked:()=>reason,api:(path,init,next)=>{
      if (armed && path.endsWith('/lease')) {
        armed = false;
        if (withdraw === 'material') desk.controller.materialsChanged();
        else if (withdraw === 'block') { reason = 'Save first'; desk.controller.syncBlocked(); reason = ''; desk.controller.syncBlocked(); }
        else desk.controller.cancel();
        if (withdraw === 'unwinding') queued = desk.controller.start(result=>results.push(result));
      }
      return next(path,init);
    }});
    try {
      await desk.controller.start();
      const before = desk.controller.state().baked.length;
      armed = true;
      await desk.controller.now(()=>{});
      assert.equal(armed,false);
      if (queued) { await queued; await until(()=>results.length===1,'the queued press reports'); }
      else if (press === 'start') await desk.controller.start(result=>results.push(result));
      else await desk.controller.resume();
      assert.equal(desk.controller.state().baked.length,before,`${withdraw} then ${press} forced every lamp`);
      assert.equal(desk.controller.state().settled,true,`${withdraw} then ${press} did not finish`);
      if (press === 'start') assert.deepEqual(results,[{state:'done',baked:0}]);
    } finally {desk.controller.stop();}
  }
});
await check('failed_then_cancelled_rebake_does_not_come_back_with_resume', async () => {
  let deny = false;
  const desk = await context('high',null,null,{mode:'manual',display:false,poll:0,api:(path,init,next)=>
    deny && path === 'api/house/models' ? Promise.resolve(new Response('',{status:503})) : next(path,init)});
  try {
    await desk.controller.start();
    deny = true;
    await desk.controller.now(()=>{});
    assert.ok(desk.controller.state().retryAt,'the re-bake is waiting to retry');
    desk.controller.cancel(); deny = false;
    await desk.controller.resume();
    assert.equal(desk.controller.state().baked.length,4);
  } finally {desk.controller.stop();}
});
await check('press_joining_a_retrying_rebake_without_a_report_keeps_it_forced', async () => {
  let deny = false; const results = [];
  const desk = await context('high',null,null,{mode:'manual',display:false,poll:0,api:(path,init,next)=>
    deny && path === 'api/house/models' ? Promise.resolve(new Response('',{status:503})) : next(path,init)});
  try {
    await desk.controller.start();
    deny = true;
    await desk.controller.now();
    assert.ok(desk.controller.state().retryAt);
    deny = false;
    await desk.controller.start(result=>results.push(result));
    assert.equal(desk.controller.state().baked.length,8);
    assert.deepEqual(results,[{state:'done',baked:4}]);
  } finally {desk.controller.stop();}
});
await check('rebake_cancelled_during_startup_does_not_force_the_next_press', async () => {
  const server = fakeServer({leaseRequired:true});
  const seeded = await context('high',server,null,{mode:'manual',display:false,poll:0});
  try { await seeded.controller.start(); } finally {seeded.controller.stop();}
  const desk = await context('high',server,null,{mode:'manual',display:false,poll:0});
  const results = [];
  try {
    const first = desk.controller.now(()=>{});
    desk.controller.cancel();
    await desk.controller.start(result=>results.push(result));
    await first;
    assert.deepEqual(results,[{state:'done',baked:0}]);
  } finally {desk.controller.stop();}
});
await check('rebake_pressed_while_a_bake_finishes_still_runs', async () => {
  let armed = true; const results = [];
  const desk = await context('high',null,null,{mode:'manual',display:false,poll:0,api:(path,init,next)=>{
    // The last manifest write of an ordinary bake: every lamp is stored, the run has not ended.
    if (armed && init?.method === 'PUT' && JSON.parse(init.body).complete === true) {
      armed = false; desk.controller.now(result=>results.push(result)); }
    return next(path,init);
  }});
  try {
    await desk.controller.start();
    assert.equal(armed,false);
    await until(()=>results.length===1,'the re-bake reports');
    assert.equal(desk.controller.state().baked.length,8);
    assert.equal(results[0].state,'done');
  } finally {desk.controller.stop();}
});
await check('unsettled_forced_run_retains_intent_for_the_next_attempt', async () => {
  const server = fakeServer({leaseRequired:true});
  const seeded = await context('high',server,null,{mode:'manual',display:false,poll:0});
  try { await seeded.controller.now(); }
  finally {seeded.controller.stop();}
  const key = seeded.controller.state().key;
  const saved = server.manifests.get(key);
  const force = saved.lights.k1.forceRound;
  assert.ok(force);
  saved.complete = false;
  saved.forceRound = force;
  let competingWrite = false;
  const desk = await context('high',server,null,{mode:'manual',display:false,poll:0,runtime:{forceRound:force},
    async api(path,init,next) {
      if (!competingWrite && path === `api/house/bakes/${key}/lease` &&
          JSON.parse(init.body).action === 'acquire') {
        competingWrite = true;
        delete saved.forceRound;
        delete saved.lights.k1;
        for (const light of Object.values(saved.lights)) delete light.forceRound;
      }
      return next(path,init);
    }});
  const results = [];
  try {
    await desk.controller.start(result=>results.push(result));
    assert.ok(competingWrite,'a newer manifest landed during settlement');
    assert.equal(results[0]?.state,'failed','the in-tab press ends even without settling');
    assert.equal(desk.controller.state().settled,false);
    await desk.controller.start();
    assert.equal(desk.controller.state().settled,true);
    assert.ok(Object.values(server.manifests.get(key).lights).every(light=>light.forceRound===force));
  } finally {desk.controller.stop();}
});
for (const force of [false, true]) await check(force ? 'unsettled_closing_load_preserves_queued_now'
  : 'unsettled_closing_load_preserves_cancel_then_bake', async () => {
  const server = fakeServer({leaseRequired:true}), lights = [k1];
  const seeded = await context('high',server,lights,{mode:'manual',display:false,poll:0});
  try { await seeded.controller.start(); } finally { seeded.controller.stop(); }
  const key = seeded.controller.state().key, saved = server.manifests.get(key);
  const manifestPath = `api/house/bakes/${key}`;
  saved.complete = false;
  let competingWrite = false, closing = false, insideLoad = false, releaseLoad;
  const gate = new Promise(resolve => { releaseLoad = resolve; });
  const desk = await context('high',server,lights,{mode:'manual',display:false,poll:0,
    async api(path,init,next) {
      if (path === `${manifestPath}/lease`) {
        const {action} = JSON.parse(init.body);
        if (!competingWrite && action === 'acquire') {
          competingWrite = true;
          delete saved.lights.k1;
        } else if (competingWrite && action === 'release' && !closing) closing = true;
      }
      if (closing && path === manifestPath && !init?.method) { insideLoad = true; await gate; }
      return next(path,init);
    }});
  const first = [], result = [];
  try {
    const initial = desk.controller.start(value => first.push(value));
    await until(() => insideLoad, 'unsettled run waits inside its closing loadPages');
    assert.equal(desk.controller.state().baking, true);
    if (!force) desk.controller.cancel();
    await desk.controller[force ? 'now' : 'start'](value => result.push(value));
    releaseLoad();
    await initial;
    await until(() => result.length === 1, 'the queued press reports');
    assert.deepEqual(first, force ? [] : [{state:'cancelled'}]);
    assert.deepEqual(result, [{state:'done',baked:1}]);
    assert.equal(desk.controller.state().settled, true);
    assert.equal(server.manifests.get(key).complete, true);
  } finally { releaseLoad(); desk.controller.stop(); }
});
await check('local_press_counts_its_own_lamps_across_retry', async () => retryClock(async advance => {
  const server = fakeServer({leaseRequired:true}); let failed = false;
  server.fail = (method,path) => {
    if (!failed && method === 'POST' && path.endsWith('.png') && Object.keys([...server.manifests.values()][0]?.lights || {}).length === 2) {
      failed = true; return 503;
    }
  };
  const desk = await context('high',server,null,{mode:'manual',poll:0,host:new Node('div')});
  const results=[], report=result=>results.push(result);
  try {
    await desk.controller.start(report);
    assert.ok(desk.controller.state().retryAt);assert.deepEqual(results,[]);
    await advance(5000);
    await until(()=>results.length===1,'retry reports a result');
    assert.deepEqual(results,[{state:'done',baked:4}]);
    await desk.controller.start(report);
    assert.deepEqual(results.at(-1),{state:'done',baked:0});
    await desk.controller.now(report);
    assert.deepEqual(results.at(-1),{state:'done',baked:4});
  } finally {desk.controller.stop();}
}));
await check('local_press_silent_on_edit_and_reports_cancel', async () => {
  let reason='', release;
  const desk=await context('high',null,null,{mode:'manual',poll:0,blocked:()=>reason,host:new Node('div')});
  const original=desk.server.api;
  desk.server.api=async(path,init)=>{
    if(path.endsWith('/lease')&&!release)await new Promise(resolve=>release=resolve);
    return original(path,init);
  };
  const results=[], report=result=>results.push(result);
  try {
    const started=desk.controller.start(report);
    await until(()=>!!release,'bake reached lease');
    reason='Saving edits; bake when they land';desk.controller.syncBlocked();release();
    await started;
    assert.deepEqual(results,[]);
    reason='';desk.controller.syncBlocked();
    const next=desk.controller.start(report);desk.controller.cancel();await next;
    assert.deepEqual(results,[{state:'cancelled'}]);
  } finally {desk.controller.stop();}
});
await check('local_press_waits_for_resume_before_reporting', async () => {
  let denied=false;
  const desk=await context('high',null,null,{mode:'manual',display:false,poll:0,host:new Node('div'),api:(path,init,next)=>{
    if (!denied && path.endsWith('/lease') && !path.includes('/0000000000000000/') && JSON.parse(init.body).action==='acquire') {
      denied=true;return Promise.resolve(new Response('',{status:401}));
    }
    return next(path,init);
  }});
  const results=[];
  try {
    await desk.controller.start(result=>results.push(result));
    assert.equal(desk.controller.state().paused,true);
    assert.deepEqual(results,[]);
    await desk.controller.resume();
    assert.deepEqual(results,[{state:'done',baked:4}]);
  } finally {desk.controller.stop();}
});
await check('failed_third_light_retries_plain_and_keeps_finished_lights', async () => retryClock(async advance => {
  const server = fakeServer({leaseRequired:true}); let failed = false;
  server.fail = (method,path) => {
    if (!failed && method === 'POST' && path.endsWith('.png') && Object.keys([...server.manifests.values()][0]?.lights || {}).length === 2) {
      failed = true; return 503;
    }
  };
  const desk = await context('high',server,null,{poll:0,host:new Node('div')});
  try {
    await until(()=>!!desk.controller.state().error&&!desk.controller.state().baking,'failure on third light');
    const key=desk.controller.state().key, saved=structuredClone(server.manifests.get(key).lights);
    assert.equal(Object.keys(saved).length,2);
    assert.equal(desk.controller.state().done,2); assert.equal(desk.controller.state().total,4);
    assert.match(outputOf(desk).textContent,/Could not bake lighting \(Could not save the lightmap\.\)\. Retrying in 5 s/);
    assert.equal(buttonsOf(desk)[0].textContent,'Re-bake all lighting');
    assert.equal(buttonsOf(desk)[1].textContent,'Resume'); assert.equal(buttonsOf(desk)[1].hidden,false);
    await advance(5000);
    await until(()=>!desk.controller.state().baking&&desk.controller.state().done===4,'retry finishes');
    assert.deepEqual(desk.controller.state().baked,['k1','k2','h1','c1'],'finished lights never re-render');
    for(const id of Object.keys(saved))assert.deepEqual(server.manifests.get(key).lights[id],saved[id]);
    assert.equal(server.manifests.get(key).forceRound,undefined,'retry was plain');
    assert.equal(desk.controller.state().retryAt,null);
    const before=desk.controller.state().baked.length;
    buttonsOf(desk)[0].dispatchEvent(new Event('click'));
    await until(()=>!desk.controller.state().baking&&desk.controller.state().baked.length===before+4,'force button re-bakes all');
    assert.equal(server.manifests.get(key).forceRound,undefined,'completed force clears intent');
  } finally {desk.controller.stop();}
}));
await check('lease_401_pauses_until_resume_and_progress_counts_whole_house', async () => {
  const server=fakeServer(); let denied=false, hold=null, release=null;
  const desk=await context('high',server,[k1,k2,k3,h1,c1],{poll:10,host:new Node('div'),api:async(path,init,next)=>{
    if(path.endsWith('/lease')&&JSON.parse(init.body).action==='acquire') {
      if(Object.keys([...server.manifests.values()][0]?.lights||{}).length===3&&!denied) {denied=true;return new Response('',{status:401});}
      if(hold){await hold;hold=null;}
    }
    return next(path,init);
  }});
  try {
    await until(()=>desk.controller.state().paused&&!desk.controller.state().baking&&!!desk.controller.state().error,'401 pauses');
    assert.equal(outputOf(desk).textContent,signedOut); assert.equal(desk.controller.state().retryAt,null);
    assert.equal(desk.controller.state().done,3);assert.equal(desk.controller.state().total,5);
    const count=server.calls.length;await sleep(150);assert.equal(server.calls.length,count,'poll does not retry a signed-out tab');
    hold=new Promise(resolve=>{release=resolve;});
    const resumed=desk.controller.resume();
    await until(()=>desk.controller.state().baking&&outputOf(desk).textContent==='Baking lights 3 of 5 · Grid 18356 points','three completed, two left');
    assert.equal(desk.controller.state().done,3);assert.equal(desk.controller.state().total,5);
    release();await resumed;
    assert.deepEqual(desk.controller.state().baked,['k1','k2','k3','h1','c1']);
  } finally {release?.();desk.controller.stop();}
});
await check('initial_permission_check_401_offers_resume_without_bypassing_child_refusal', async()=>{
  let denied=true;
  const desk=await context('high',null,null,{poll:10,host:new Node('div'),api:(path,init,next)=>
    denied&&path.endsWith('/lease')?Promise.resolve(new Response('',{status:401})):next(path,init)});
  try {
    await until(()=>desk.controller.state().paused,'permission check pauses');
    assert.equal(outputOf(desk).textContent,signedOut);assert.equal(buttonsOf(desk)[1].hidden,false);
    denied=false;buttonsOf(desk)[1].dispatchEvent(new Event('click'));
    await until(()=>desk.controller.state().done===4&&!desk.controller.state().baking,'resume rechecks permission and bakes');
  }finally{desk.controller.stop();}
});
await check('interrupted_force_retries_same_round_and_survives_reload', async()=>retryClock(async advance=>{
  const desk=await context('high',null,null,{poll:0,host:new Node('div')});let reopened;
  try {
    await until(()=>desk.controller.state().done===4&&!desk.controller.state().baking,'initial bake');
    const key=desk.controller.state().key,server=desk.server;let failed=false;
    server.fail=(method,path)=>{
      const m=server.manifests.get(key);
      if(!failed&&method==='POST'&&path.endsWith('.png')&&m.forceRound&&Object.values(m.lights).filter(e=>e.forceRound===m.forceRound).length===2){failed=true;return 500;}
    };
    await desk.controller.now();
    const marker=server.manifests.get(key).forceRound;assert.ok(marker);
    assert.equal(desk.controller.state().done,2);assert.equal(desk.controller.state().total,4);
    await advance(5000);
    await until(()=>desk.controller.state().done===4&&!desk.controller.state().baking,'force retries remaining two');
    assert.deepEqual(desk.controller.state().baked.slice(4),['k1','k2','h1','c1']);
    assert.ok(Object.values(server.manifests.get(key).lights).every(e=>e.forceRound===marker));
    failed=false;await desk.controller.now();
    const interrupted=structuredClone(server.manifests.get(key));assert.ok(interrupted.forceRound);
    assert.notEqual(interrupted.forceRound,marker);
    desk.controller.stop();server.fail=null;
    reopened=await context('high',server,null,{poll:0,host:new Node('div')});
    await until(()=>reopened.controller.state().done===4&&!reopened.controller.state().baking,'reload finishes force');
    assert.deepEqual(reopened.controller.state().baked,['h1','c1'],'only unfinished force lights render after reload');
    for(const id of ['k1','k2'])assert.deepEqual(server.manifests.get(key).lights[id],interrupted.lights[id]);
    assert.equal(server.manifests.get(key).forceRound,undefined);
    assert.ok(Object.values(server.manifests.get(key).lights).every(e=>e.forceRound===interrupted.forceRound));
    let signedOutOnce=false;
    server.fail=(method,path)=>{
      const m=server.manifests.get(key);
      if(!signedOutOnce&&method==='POST'&&path.endsWith('.png')&&m.forceRound&&Object.values(m.lights).filter(e=>e.forceRound===m.forceRound).length===2){signedOutOnce=true;return 401;}
    };
    await reopened.controller.now();
    const manualRound=server.manifests.get(key).forceRound;
    assert.ok(reopened.controller.state().paused);assert.equal(outputOf(reopened).textContent,signedOut);
    assert.equal(reopened.controller.state().retryAt,null);
    await reopened.controller.resume();
    assert.deepEqual(reopened.controller.state().baked.slice(2),['k1','k2','h1','c1'],'Resume also continues a force without redoing its finished two');
    assert.ok(Object.values(server.manifests.get(key).lights).every(e=>e.forceRound===manualRound));

  }finally{desk.controller.stop();reopened?.controller.stop();}
}));

await check('bake_reads_uploads_and_manifest_401_pause_until_resume',async()=>{
  for(const target of ['read','upload','manifest']){
    const server=fakeServer();let failed=false;
    const desk=await context('high',server,null,{poll:10,host:new Node('div'),api:(path,init,next)=>{
      const method=init?.method||'GET',isPage=path.endsWith('.png'),isManifest=/bakes\/[0-9a-f]+$/.test(path);
      if(!failed&&Object.keys([...server.manifests.values()][0]?.lights||{}).length===2&&
        (target==='read'&&method==='GET'&&isPage||target==='upload'&&method==='POST'&&isPage||target==='manifest'&&method==='PUT'&&isManifest)){
        failed=true;return Promise.resolve(new Response('',{status:401}));
      }
      return next(path,init);
    }});
    try {
      await until(()=>desk.controller.state().paused&&!desk.controller.state().baking,'401 on '+target);
      assert.equal(outputOf(desk).textContent,signedOut);assert.equal(desk.controller.state().retryAt,null);
      assert.equal(Object.keys([...server.manifests.values()][0].lights).length,2,'failed light is never marked saved');
      const count=server.calls.length;await sleep(100);assert.equal(server.calls.length,count);
      await desk.controller.resume();
      assert.deepEqual(desk.controller.state().baked,['k1','k2','h1','c1'],target+' resumes just the unfinished lights');
    }finally{desk.controller.stop();}
  }
});
await check('heartbeat_401_stops_before_upload_and_resume_keeps_saved_light',async()=>{
  const nativeSet=globalThis.setInterval,nativeClear=globalThis.clearInterval;
  const callbacks=new Map();globalThis.setInterval=(fn,ms)=>{if(ms!==20000)return nativeSet(fn,ms);const token={};callbacks.set(token,fn);return token;};
  globalThis.clearInterval=token=>{if(!callbacks.delete(token))nativeClear(token);};
  let expired=false,triggered=false,atFailure=0,rendersAtFailure=0;
  const server=fakeServer();let desk;
  try {
    const expire=()=>{
      if(!triggered&&Object.keys([...server.manifests.values()][0]?.lights||{}).length===1){
        triggered=true;expired=true;atFailure=server.calls.length;rendersAtFailure=desk.renderer.log.renders;for(const fn of callbacks.values())fn();
      }
    };
    desk=await context('high',server,null,{poll:0,host:new Node('div'),api:(path,init,next)=>
      expired&&path.endsWith('/lease')&&JSON.parse(init.body).action==='acquire'?Promise.resolve(new Response('',{status:401})):next(path,init)});
    const idle=desk.controller.idle;desk.controller.idle=async()=>{await idle();expire();};
    await until(()=>desk.controller.state().paused&&!desk.controller.state().baking,'heartbeat pauses current step');
    assert.ok(triggered);assert.equal(outputOf(desk).textContent,signedOut);
    const key=desk.controller.state().key;
    assert.equal(Object.keys(server.manifests.get(key).lights).length,1,'unsaved light has no manifest receipt');
    assert.ok(!server.writes(atFailure).length,'no upload after expired renewal');
    assert.equal(desk.renderer.log.renders,rendersAtFailure,'next sample does not render after expired renewal');
    assert.equal(callbacks.size,0,'heartbeat cleared');assert.equal(server.lease.holder,null,'lease released');
    expired=false;observeEncode=null;await desk.controller.resume();
    assert.deepEqual(desk.controller.state().baked,['k1','k2','h1','c1']);
  }finally{observeEncode=null;desk?.controller.stop();globalThis.setInterval=nativeSet;globalThis.clearInterval=nativeClear;}
});
await check('retry_backoff_cap_and_retries_continue_while_hidden',async()=>retryClock(async advance=>{
  const server=fakeServer();server.fail=(method,path)=>path.endsWith('/lease')&&server.calls.some(c=>c.path.endsWith('/lease'))?500:null;
  // Let the authorization check pass; only acquisition fails.
  const desk=await context('high',server,null,{poll:0,host:new Node('div'),api:(path,init,next)=>
    path.endsWith('/lease')&&JSON.parse(init.body).action==='check'?Promise.resolve(new Response('{}')):next(path,init)});
  try {
    for(let attempt=1;attempt<=8;attempt++){
      await until(()=>!desk.controller.state().baking&&desk.controller.state().retryAttempts===attempt,'retry '+attempt+' scheduled');
      const delay=[5000,15000,60000][attempt-1]||120000;
      const remaining=desk.controller.state().retryAt-Date.now();assert.ok(remaining<=delay&&remaining>delay-2000);
      await advance(delay);
    }
    await until(()=>!desk.controller.state().baking&&desk.controller.state().retryAt===null,'retry cap');
    assert.ok(desk.controller.state().paused);assert.match(outputOf(desk).textContent,/Press Resume/);
    server.fail=null;await desk.controller.resume();assert.equal(desk.controller.state().done,4);
    server.fail=(method,path)=>path.endsWith('/lease')?500:null;await desk.controller.now();
    assert.ok(desk.controller.state().retryAt);
    document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));
    server.fail=null;
    await advance(60001);
    await until(()=>desk.controller.state().done===4&&!desk.controller.state().baking,'hidden retry completes');
    assert.equal(desk.controller.state().retryAt,null);assert.equal(desk.controller.state().paused,false);
    assert.equal(desk.controller.state().error,null);
    document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));
    assert.equal(desk.controller.state().retryAt,null,'completed hidden retry stays complete');
  }finally{document.hidden=false;desk.controller.stop();}
}));
console.log(`${passed}/${ran} passed`); process.exit(passed === ran ? 0 : 1);
"""


def run():
    from tools.demo_seed import demo_plan

    job = {'root': pathlib.Path(B.ROOT).as_posix(), 'plan': B.household_pool_house(),
           'demo': demo_plan(),
           'kit': {**B.tl.kit('modern_farmhouse'), 'manifest': {}},
           'layout': {**B.LAYOUT, 'sky': {'density': 1, 'page': 256, 'gutter': 2}},
           'pool': B.POOL, 'kitchen': B.KITCHEN, 'hall': B.HALL, 'changing': B.CHANGING}
    with tempfile.TemporaryDirectory(prefix='chauffeur_bake_runtime_') as directory:
        driver = pathlib.Path(directory) / 'runtime.mjs'
        data = pathlib.Path(directory) / 'job.json'
        driver.write_text(DRIVER, encoding='utf-8')
        data.write_text(json.dumps(job), encoding='utf-8')
        try:
            result = subprocess.run([B.node(), str(driver), str(data), *sys.argv[1:]], capture_output=True,
                                    text=True, encoding='utf-8', timeout=840)
        except subprocess.TimeoutExpired as exc:
            partial = exc.stdout or ''
            print(partial if isinstance(partial, str) else partial.decode('utf-8', errors='replace'), end='')
            raise
        print(result.stdout, end='')
        if result.returncode:
            print(result.stderr[-4000:], end='')
        return result.returncode


if __name__ == '__main__':
    sys.exit(run())
