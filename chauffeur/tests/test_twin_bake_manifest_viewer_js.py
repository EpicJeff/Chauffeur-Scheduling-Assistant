"""Mount a viewer against saved pages and compare with the exact layout."""
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from subprocess import TimeoutExpired
from pathlib import Path

import test_twin_bake_runtime_js as runtime
from test_twin_bake_tier_key_js import fixture
from twin_editor_dom import run_node


SETUP = runtime.RUNTIME_SETUP.replace(
    "const controller = mountBake(view", "const controller = (extra.mountBake || mountBake)(view"
).replace("const only = process.argv[3]?.split(',');", "const only = job.cases;")
STARTUP_CHECKS = SETUP.index("await check('viewer_page_pipeline_preserves_serial_results'")
FINISH = "console.log(`${passed}/${ran} passed`); process.exit(passed === ran ? 0 : 1);"
VIEWER = r"""
globalThis.shadowRanges=new Map();
registerHooks({resolve(spec,ctx,next) {
  if(spec==='@dgreenheck/ez-tree') return {url:file('static/vendor/ez-tree/ez-tree.es.js'),shortCircuit:true};
  return next(spec,ctx);
}});
const {buildYard} = await import(file('static/twin/twin_yard.js'));
THREE.TextureLoader.prototype.load = function(url, done) {
  const texture = new THREE.Texture({width:16,height:16});
  queueMicrotask(()=>done?.(texture));
  return texture;
};
const {setPlantMixes} = await import(file('static/twin/plant_mixes.js'));
setPlantMixes([{id:'mix',revision:1,fill:.8,inset_ft:.5,rows:[
  {id:'bush',plant:{preset:'Bush 1'},height_ft:[2,3],width_ft:[2,3],depth_ft:[2,3],weight:1,clump:[1,1]}
]}]);
const plan = job.detail;
const list = [
  {device:'kitchen',building:'b',level:'L1',room:'r',at:[4,6,7]},
  {device:'bath',building:'b',level:'L1',room:'r',at:[6,4,7]}
];
const catalogue = {'fixture-paint': {revision:1, params:{tint:'#345678'}}};
let records=[], absoluteLamp=false, modelFailures=0, liveAvailable=true;
const opts = {plan, poll:0, async api(path,init,next) {
  if (path==='api/house/models') {
    if (modelFailures) {modelFailures--;return new Response(null,{status:503});}
    return Response.json({models:records});
  }
  if (path==='api/house/live' && !liveAvailable) return Response.json({available:false});
  return next(path,init);
}, async prepareRoot(root, tier) {
  root.traverse(mesh=>{
    if (mesh.material?.name==='interior_wall') mesh.material.userData.materialId='fixture-paint';
  });
  const caster=new THREE.Mesh(new THREE.BoxGeometry(.1,.1,.1),new THREE.MeshStandardMaterial({name:'test-caster-kit-role'}));
  caster.geometry.userData.bakeExcluded=true;
  root.add(caster);
  const cachedCard=new THREE.MeshStandardMaterial({alphaTest:.5});
  cachedCard.userData.cardSeed=1000;
  const materials=new Map([['plant_card:Bush 1',cachedCard]]);
  const {group} = await buildYard(plan, job.kit, tier, {viewing:true,materials,canPrebake:()=>false});
  root.add(group);
  if (absoluteLamp) {
    const material=new THREE.MeshStandardMaterial();
    material.userData.objectLight={id:'test-lamp'};
    const lamp=new THREE.Mesh(new THREE.BoxGeometry(.1,.3,.1),material);
    lamp.position.set(4*gen.FT,5*gen.FT,-5*gen.FT);
    root.add(lamp);
  }
}};
const receipt = {lighting:'1122334455667788',round:2,kitMaterials:job.kit.materials,materialManifest:catalogue};
const desk = await context('high', null, list, {...opts, view:{...receipt}});
let saved, key, server;
try {
  await until(()=>desk.controller.state().settled && desk.controller.fresh().length===list.length,'exact writer');
  assert.ok(reachCalls > 0, 'automatic writer uses reach');
  key=desk.controller.state().key; server=desk.server;
  saved=structuredClone(server.manifests.get(key));
  assert.ok(saved.complete);
} finally { desk.controller.stop(); }

const all = list.map(l=>l.device).sort();
async function read({tier='high', manifest=saved, placed=list, view={}, mode='readonly',
  reach=false, ids=all, display=true, unattended=false, run}={}) {
  server.manifests.set(key,manifest);
  const before=reachCalls;
  let finished;
  const c = await context(tier,server,placed,{...opts,mode,display,
    view:{...receipt,...view,live:{refresh:async()=>{finished=true;}}},
    runtime:{parent:true,unattended}});
  try {
    await until(()=>display ? finished : !c.controller.state().checking,'viewer finishes applying manifest');
    assert.equal(reachCalls>before,reach,'measured reach calls');
    if (ids) assert.deepEqual(c.controller.fresh().sort(),ids);
    return await run?.(c);
  } finally { c.controller.stop(); }
}
function uniforms(c) {
  const shader={uniforms:{},vertexShader:'#include <begin_vertex>',fragmentShader:'#include <lights_fragment_end>'};
  covered(c.out.root).find(m=>m.material.userData.lmBefore).material.onBeforeCompile(shader,c.renderer);
  return shader.uniforms;
}
function pixels(c) {
  for (const id of all) c.controller.light(id,[23,64,255],.7);
  const shaderUniforms=uniforms(c);
  const bytes = a=>Buffer.from(a.buffer,a.byteOffset,a.byteLength).toString('base64');
  const {banks,slots,layers,offsets}=c.controller.packing();
  return {banks,slots,layers,offsets,
    textures:['lmRegions','lmTints'].map(name=>bytes(shaderUniforms[name].value.image.data)),
    pages:c.controller.held().textures.banks.flatMap(t=>t.mipmaps.map(m=>bytes(m.data)))};
}
await check('stored_layout_all_tiers_and_high_bytes',async()=>{
  const before=server.calls.length, exact=await read({view:{lighting:null}, reach:true,run:pixels});
  assert.ok(Object.values(saved.lights).some(e=>Object.values(e.fill||{}).some(Boolean)),'fixture has room fills');
  for (const tier of ['low','medium','high','max'])
    await read({tier,run:c=>{if(tier==='high') assert.deepEqual(pixels(c),exact);}});
  assert.ok(server.calls.slice(before).every(c=>c.method==='GET'),'viewers never write bake receipts or pages');
});
await check('low_handoff_keeps_textures', async () => {
  await read({tier:'low', run:c => {
    const uniformsBefore = uniforms(c);
    const reads = c.server.calls.length;
    const bytes = c.controller.heldTextureBytes();
    assert(bytes > 0);
    c.controller.setLightingVisible(false);
    assert.equal(uniformsBefore.lmEnabled.value, false);
    assert.equal(c.controller.heldTextureBytes(), bytes);
    c.controller.setLightingVisible(true);
    assert.equal(uniformsBefore.lmEnabled.value, true);
    assert.equal(c.server.calls.length, reads);
    console.log('Resident Low textures for the two-lamp fixture:', bytes, 'bytes');
  }});
});
await check('global_proof_falls_back_exactly',async()=>{
  await read({manifest:{...saved,key:'0000000000000000'},reach:true});
  await read({view:{lighting:'other'},reach:true});
  await read({manifest:{...saved,complete:false},reach:true});
  await read({manifest:{...saved,complete:false,forceRound:'pending'},reach:true});
  await read({manifest:{...saved,forceRound:'pending'},reach:true});
  await read({manifest:{...saved,ownership:{...saved.ownership,charts:-1}},reach:true,ids:[]});
  await read({placed:[...list,{...list[0],device:'added',at:[500,500,7],absolute:true,range:1}],reach:true});
  await read({placed:list.slice(1),reach:true,ids:['bath']});
});
await check('lamp_proof_only_disables_changed_channel',async()=>{
  const changed=(entry)=>({...saved,lights:{...saved.lights,kitchen:{...saved.lights.kitchen,...entry}}});
  await read({placed:[{...list[0],at:[5,6,7]},list[1]],ids:['bath']});
  await read({manifest:changed({occluders:'wrong'}),ids:['bath']});
  for (const mutation of [{location:'wrong'},{channel:1-saved.lights.kitchen.channel},
    {pages:[saved.lights.kitchen.pages[0]+1]}]) {
    const manifest=changed(mutation);
    if (mutation.channel!==undefined) {
      const {cheapSignatures}=await import(file('static/twin/bake/freshness.js'));
      manifest.lights.kitchen.cheap=cheapSignatures(bakeLights(liveLayout(list)),manifest.ownership,manifest.lights).kitchen;
    }
    await read({manifest,ids:['bath']});
  }
});
await check('published_receipt_replaces_an_incomplete_one_in_an_open_view',async()=>{
  await read({manifest:{...saved,complete:false},reach:true,run:async c=>{
    const before=reachCalls;
    server.manifests.set(key,saved);
    await c.controller.refresh();
    assert.equal(reachCalls,before);
    assert.deepEqual(c.controller.fresh().sort(),all);
  }});
});
await check('a_replacing_stop_hides_the_pool_before_unpatching_and_allows_readoption',async()=>{
  const {createBakeExpectation,createPoolWarmup}=await import(file('static/twin/live/viewer_lighting.js'));
  const bakedLighting=createBakeExpectation(true,{status(){}});
  let set='hidden', shown, beforeRestore, original, syncs=0;
  const pool=createPoolWarmup({bake:bakedLighting,queued:true,caster:()=> 'point',current:()=>set,
    show(next){if (set==='point' && next==='hidden') beforeRestore=shown.material;set=next;},
    covered:mesh=>mesh===shown,compile:async()=>true,initialHiddenReady:()=>true,alternate:()=>[]});
  pool.intent(true);
  try {
    await read({view:{bakedLighting,warmViewerObjects:true,compileBehind:async ({materials})=>{
      if (materials?.size && !shown) {shown=materials.keys().next().value;original=shown.material;}
      return true;
    }},run:async c=>{
      assert.equal(set,'point');assert.notEqual(shown.material,original);
      const clone=shown.material;
      c.view.live.syncLighting=()=>{syncs++;assert.equal(shown.material,original);assert.deepEqual(c.controller.fresh(),[]);};
      c.controller.stop({replacing:true});
      assert.equal(beforeRestore,clone,'the pool changed while the clone was still installed');
      assert.equal(shown.material,original);assert.equal(syncs,1);
      delete c.view.live.syncLighting;
      const next=await context('high',server,list,{...opts,mode:'readonly',remount:c,prepareRoot:null});
      try {
        await until(()=>next.controller.fresh().length===all.length,'replacement bake reaches the screen');
        assert.notEqual(shown.material,original);assert.notEqual(shown.material,clone);
        assert.equal(set,'point');
      } finally {next.controller.stop();}
    }});
  } finally {pool.stop();bakedLighting.stop();}
});
await check('open_view_with_changed_lamps_or_models_rechecks_exact_keys',async()=>{
  await read({run:async c=>{
    const before=reachCalls;
    c.view.live.layout=()=>liveLayout([{...list[0],at:[5,6,7]},list[1]]);
    await c.controller.refresh();
    assert.ok(reachCalls>before);
    assert.deepEqual(c.controller.fresh(),['bath']);
  }});
  await read({run:async c=>{
    const before=reachCalls;
    records=[{id:'chair',fix:{height_m:1.5}}];
    try {
      await c.controller.refresh();
      assert.ok(reachCalls>before);
      assert.deepEqual(c.controller.fresh(),[]);
    } finally {records=[];}
  }});
});
await check('unused_materials_preserve_low_and_used_material_changes_can_recover',async()=>{
  const unused={...catalogue,extra:{revision:1,params:{tint:'#234567'}}};
  assert.ok(saved.receiverMaterials?.materials['fixture-paint']);
  assert.equal(saved.receiverMaterials.materials['omitted-siding'],'missing');
  await read({tier:'low',view:{materialManifest:unused}});
  await read({tier:'low',view:{materialManifest:{...catalogue,'omitted-siding':{revision:1}}},reach:true,ids:[]});
  await read({tier:'low',view:{materialManifest:unused},
    manifest:{...saved,receiverMaterials:{...saved.receiverMaterials,mirrors:'changed'}},reach:true,ids:[]});
  await read({tier:'low',run:async c=>{
    const before=reachCalls;
    c.view.materialManifest=unused;
    assert.equal(c.controller.materialsChanged(['extra']),false);
    await c.controller.refresh();
    assert.equal(reachCalls,before);
    assert.deepEqual(c.controller.fresh().sort(),all);
    c.view.materialManifest={...unused,'fixture-paint':{revision:1,params:{tint:'#abcdef'}}};
    await c.controller.refresh();
    assert.ok(reachCalls>before);
    assert.deepEqual(c.controller.fresh(),[]);
    c.view.materialManifest=catalogue;
    await c.controller.refresh();
    assert.deepEqual(c.controller.fresh().sort(),all);
  }});
});
await check('legacy_receipt_keeps_lighting_without_a_rewrite',async()=>{
  const legacy=structuredClone(saved);
  delete legacy.receiverMaterials; delete legacy.lampRules;
  const before=server.calls.length;
  await read({manifest:legacy,tier:'low'});
  await read({manifest:legacy,tier:'low',view:{materialManifest:{...catalogue,extra:{}}},reach:true,ids:[],run:async c=>{
    c.view.materialManifest=catalogue;
    await c.controller.refresh();
    assert.deepEqual(c.controller.fresh().sort(),all);
  }});
  const writes=server.calls.slice(before).filter(c=>c.method!=='GET' && !c.path.endsWith('/lease'));
  assert.deepEqual(writes,[],'the existing receipt and page bytes require no writes');
  assert.deepEqual(server.manifests.get(key),legacy);
});
await check('unused_kit_role_keeps_low_bake_and_used_roles_are_checked',async()=>{
  const view={kitMaterials:{...receipt.kitMaterials,unused:{color:'#123456'}}};
  await read({tier:'low',view});
  assert.ok(saved.lampKitRoles.roles.interior_wall,'record even a used role with no kit entry yet');
  assert.ok(saved.lampKitRoles.roles.stainless,'record the cabinet appliance detail');
  assert.ok(saved.lampKitRoles.roles['test-caster-kit-role'],'record a role outside the receiving atlas');
  assert.ok(!Object.hasOwn(saved.lampKitRoles.roles,'unused'));
  await read({tier:'low',view:{kitMaterials:{stainless:{color:'#123456'}}},reach:true,ids:null});
  await read({tier:'low',view:{kitMaterials:{'test-caster-kit-role':{color:'#123456'}}},reach:true,ids:null});
});
await check('an_unused_role_that_becomes_a_used_finish_alias_is_checked',async()=>{
  const view={kitMaterials:{unused:{asset:'omitted-siding',color:'#123456'}}};
  await read({tier:'low',view,reach:true,ids:null});
});
await check('a_new_preferred_fireplace_role_invalidates_the_saved_proof',async()=>{
  const previous=plan.site.fireplaces, previousFence=plan.site.fence, previousMaterials=job.kit.materials;
  const kitMaterials={door:{color:'#456789'},porch_brick:{color:'#987654'}};
  plan.site.fireplaces=[{id:'test-fireplace',at:[25,18],rotation:0}];
  plan.site.fence=[];
  job.kit.materials=kitMaterials;
  const options={...opts,view:{...receipt,kitMaterials}};
  let writer;
  try {
    writer=await context('high',null,list,options);
    await until(()=>writer.controller.state().settled,'fireplace writer settles');
    const key=writer.controller.state().key, server=writer.server;
    const proof=server.manifests.get(key);
    assert.equal(proof.lampKitRoles.roles.base,'missing');
    assert.equal(proof.lampKitRoles.roles.retaining_timber,'missing');
    assert.equal(B.viewerBakeInputsMatch(proof,writer.view),true);
    for (const role of ['base','retaining_timber']) {
      const view={...writer.view,kitMaterials:{...kitMaterials,[role]:{color:'#abcdef'}}};
      assert.equal(B.viewerBakeInputsMatch(proof,view),false,role+' takes precedence');
    }
    assert.equal(B.viewerBakeInputsMatch(proof,{...writer.view,kitMaterials:{...kitMaterials,fence:{color:'#abcdef'}}}),true,
      'a lower priority role does not displace the door');
    const before=server.calls.length;
    const repeat=await context('high',server,list,{...options,view:{...receipt,kitMaterials}});
    try { await until(()=>repeat.controller.state().settled,'repeat fireplace bake settles'); }
    finally { repeat.controller.stop(); }
    assert.deepEqual(server.writes(before),[]);
  } finally { writer?.controller.stop();plan.site.fireplaces=previous;plan.site.fence=previousFence;job.kit.materials=previousMaterials; }
});
await check('fresh_pages_backfill_missing_role_proof',async()=>{
  const legacy={...saved}; delete legacy.lampKitRoles;
  const before=server.calls.length;
  await read({manifest:legacy,mode:'auto',unattended:true,reach:true,
    run:c=>until(()=>c.controller.state().settled,'legacy writer settles')});
  assert.deepEqual(server.writes(before).map(({method,path})=>[method,path]),[['PUT',`api/house/bakes/${key}`]]);
  assert.deepEqual(server.manifests.get(key),saved,'the normal bake adds only the kit role proof');
});
await check('ordinary_pc_bake_renews_legacy_receipt_once',async()=>{
  const view={kitMaterials:{...receipt.kitMaterials,unused:{color:'#123456'}}};
  const legacy={...saved}; delete legacy.lampKitRoles;
  await read({tier:'low',view,manifest:legacy,reach:true,ids:[]});
  const before=server.calls.length;
  shadowRanges.clear();
  await read({mode:'auto',unattended:true,reach:true,view,manifest:legacy,
    run:c=>until(()=>c.controller.state().settled,'normal PC bake settles')});
  assert.deepEqual([...shadowRanges],[],'no lamp rendered');
  assert.deepEqual(server.writes(before).map(({method,path})=>[method,path]),
    [['PUT',`api/house/bakes/${key}`]]);
  const renewed=server.manifests.get(key);
  assert.notEqual(renewed.lampRules,saved.lampRules);
  assert.deepEqual({...renewed,lampRules:saved.lampRules},saved,'only the whole kit stamp changes');
  await read({tier:'low',view,manifest:renewed});
  const second=server.calls.length;
  await read({mode:'auto',unattended:true,reach:true,view,manifest:renewed,
    run:c=>until(()=>c.controller.state().settled,'second PC bake settles')});
  assert.deepEqual(server.writes(second),[],'the second bake writes nothing');
  assert.deepEqual([...shadowRanges],[],'neither bake rendered a lamp');
});
await check('kit_colours_and_lamp_rule_version_gate_the_quick_path',async()=>{
  assert.match(saved.lampRules,/^[0-9a-f]+$/);
  assert.deepEqual(Object.fromEntries(Object.entries(saved.lights).map(([id,{key,grid}])=>[id,{key,grid}])),{
    kitchen:{key:'f5eb39a6812c3c50534cbe3c7b7dfdd8',grid:'978ae47f1b36393760ed4d55ba492f1b'},
    bath:{key:'84081d43056513732b5911752b8c2b4f',grid:'4010e42a4030dde43eda10bc7e73acec'}
  });
  await read({tier:'low',view:{kitMaterials:{interior_wall:{color:'#fefefe'}}},reach:true,ids:[]});
  const futureVersion=registerHooks({load(url,ctx,next) {
    const loaded=next(url,ctx);
    if(url.endsWith('/bake/runtime.js?future')) return {...loaded,source:String(loaded.source)
      .replace("'./baker.js'","'./baker.js?future'").replace("'./freshness.js'","'./freshness.js?future'")};
    if(url.endsWith('/bake/baker.js?future')) return {...loaded,source:String(loaded.source)
      .replace("'./freshness.js'","'./freshness.js?future'").replace("'../twin_light_math.js'","'../twin_light_math.js?future'")};
    if(url.endsWith('/bake/freshness.js?future')) return {...loaded,source:String(loaded.source).replace(
      "'../twin_light_math.js'","'../twin_light_math.js?future'")};
    if(url.endsWith('/twin_light_math.js?future')) return {...loaded,source:String(loaded.source).replace(
      /BAKE_LIGHT_MATH_VERSION = (\d+)/,(_,n)=>'BAKE_LIGHT_MATH_VERSION = '+(Number(n)+1))};
    return loaded;
  }});
  try {
    const future=await import(file('static/twin/bake/baker.js')+'?future');
    const view={...receipt,plan};
    const legacy={...saved}; delete legacy.lampRules; delete legacy.lampKitRoles;
    for(const manifest of [saved,legacy]) {
      assert.equal(B.viewerBakeInputsMatch(manifest,view),true);
      assert.equal(future.viewerBakeInputsMatch(manifest,view),false);
    }
    const {mountBake: futureMount}=await import(file('static/twin/bake/runtime.js')+'?future');
    // The version-2 bake replaces pages at the same atlas addresses. Keep the
    // version-1 fixture intact for the other viewer checks.
    const futureServer=fakeServer();
    for (const field of ['pages','grids','etags'])
      for (const [name,value] of server[field]) futureServer[field].set(name,value);
    futureServer.manifests.set(key,saved);
    shadowRanges.clear();
    const futureDesk=await context('high',futureServer,list,{...opts,view:{...receipt},mountBake:futureMount});
    try {
      await until(()=>futureDesk.controller.state().settled,'normal bake with version 2 settles');
      assert.deepEqual([...shadowRanges.keys()].sort(),all,'every lamp rendered again');
      const updated=futureServer.manifests.get(key);
      for (const id of all) {
        assert.notEqual(updated.lights[id].key,saved.lights[id].key,id+' page key');
        assert.notEqual(updated.lights[id].grid,saved.lights[id].grid,id+' grid key');
      }
      assert.equal(future.viewerBakeInputsMatch(updated,view),true);
    } finally {futureDesk.controller.stop();}
  } finally {futureVersion.deregister();}
});
await check('editor_marks_version_one_receipt_stale_when_light_math_changes',async()=>{
  const hook=registerHooks({load(url,ctx,next) {
    const loaded=next(url,ctx);
    if(url.endsWith('/bake/runtime.js?editor-v2')) return {...loaded,source:String(loaded.source)
      .replace("'./freshness.js'","'./freshness.js?editor-v2'")};
    if(url.endsWith('/bake/freshness.js?editor-v2')) return {...loaded,source:String(loaded.source)
      .replace("'../twin_light_math.js'","'../twin_light_math.js?editor-v2'")};
    if(url.endsWith('/twin_light_math.js?editor-v2')) return {...loaded,source:String(loaded.source)
      .replace(/BAKE_LIGHT_MATH_VERSION = (\d+)/,(_,n)=>'BAKE_LIGHT_MATH_VERSION = '+(Number(n)+1))};
    return loaded;
  }});
  try {
    const {mountBake: futureMount}=await import(file('static/twin/bake/runtime.js')+'?editor-v2');
    for(const [mount,stale] of [[mountBake,[]],[futureMount,all]]) {
      server.manifests.set(key,saved);
      const editor=await context('high',server,list,{...opts,mode:'manual',display:false,host:new Node('div'),
        view:{...receipt},mountBake:mount});
      try {
        await until(()=>!editor.controller.state().checking && editor.controller.state().key===key,'editor checks persisted bake');
        assert.deepEqual(editor.controller.state().stale.sort(),stale);
      } finally {editor.controller.stop();}
    }
  } finally {hook.deregister();}
});
await check('transient_start_faults_retry_on_low_then_stop_doing_layout_work',async()=>{
  for (const fault of ['models','live']) {
    const before=layoutCalls;
    modelFailures=fault==='models'?1:0;
    liveAvailable=fault!=='live';
    const c=await context('low',server,list,{...opts,poll:25,mode:'readonly',view:{...receipt}});
    try {
      await until(()=>layoutCalls>before,'startup fell back to the exact layout');
      liveAvailable=true;
      await until(()=>c.controller.fresh().length===all.length,'poll recovers on Low');
      const counts=[layoutCalls,reachCalls,receiptLayoutCalls];
      await c.controller.refresh();
      await c.controller.refresh();
      assert.deepEqual([layoutCalls,reachCalls,receiptLayoutCalls],counts);
    } finally {c.controller.stop();liveAvailable=true;modelFailures=0;}
  }
});
await check('realtime_lamps_are_settled_only_while_their_stamps_match',async()=>{
  const {cheapSignatures}=await import(file('static/twin/bake/freshness.js'));
  const {realtimeReason}=B;
  const {decodeSlots,encodeSlots}=await import(file('static/twin/bake/slots.js'));
  const slots={};
  for (const [chart,row] of decodeSlots(saved.ownership,saved.ownership.charts)) {
    const slot=row.get('bath');
    if (slot!==undefined) (slots.bath??={assignments:[]}).assignments.push({chart,bank:Math.floor(slot/2),channel:slot%2});
  }
  const ownership=encodeSlots(slots,saved.ownership.charts);
  const placed=[...list,{...list[0],device:'aaa',at:[-500,-500,7]}];
  const lights={bath:saved.lights.bath};
  const cheap=cheapSignatures(bakeLights(liveLayout(placed)),ownership,lights);
  lights.bath={...lights.bath,cheap:cheap.bath};
  for (const tier of ['low','high']) for (const matches of [true,false]) {
    const realtime={kitchen:{cheap:matches?cheap.kitchen:'wrong',reason:'fallback'},
      aaa:{cheap:matches?cheap.aaa:'wrong',reason:'no reach'}};
    await read({tier,manifest:{...saved,ownership,lights,realtime},placed,ids:['bath'],run:c=>{
      const packed=c.controller.packing();
      assert.deepEqual(packed.fallback,['aaa','kitchen']);
      assert.equal(realtimeReason(packed,'aaa'),'no reach');
      assert.equal(realtimeReason(packed,'kitchen'),'fallback');
      assert.deepEqual(c.controller.state().stale.sort(),matches?[]:['aaa','kitchen']);
    }});
    if (matches) {
      await read({tier,manifest:{...saved,realtime},placed,reach:true,ids:null});
      await read({tier,manifest:{...saved,ownership,lights,realtime:{aaa:realtime.aaa}},placed,reach:true,ids:null});
    }
  }
});
await check('runner_and_editor_keep_exact_bake_layouts',async()=>{
  await read({mode:'auto',unattended:true,reach:true,run:c=>until(()=>c.controller.state().settled,'runner settles')});
  await read({mode:'manual',display:false,run:async c=>{
    const before=reachCalls;
    await c.controller.start();
    assert.ok(reachCalls>before,'a pressed manual bake uses reach');
    assert.ok(c.controller.state().settled);
  }});
});
await check('viewer_uses_the_range_rendered_into_stored_pages',async()=>{
  absoluteLamp=true;
  const point=(id,x)=>({id:'fixture:'+id,shape:'point',ref:'absolute',at:[x,5,7]});
  const fixtureLayout={light_fixtures:{'light.one':[point('one',4)],'light.sum':[point('a',5),point('b',6)]}};
  const yard={device:'yard',yard:true,room:'test-yard',at:[4,2,4]};
  plan.site.yard_rooms=[{id:'test-yard',polygon:[[0,0],[8,0],[8,5],[0,5]]}];
  const placed=[...list,yard], oldLayout=opts.fixtureLayout;
  opts.fixtureLayout=fixtureLayout;
  shadowRanges.clear();
  const writer=await context('high',null,placed,{...opts,view:{...receipt}});
  const previous={server,key,saved};
  try {
    await until(()=>writer.controller.state().settled,'object lamp writer');
    key=writer.controller.state().key;server=writer.server;saved=server.manifests.get(key);
    const order=[...list.map(l=>l.device),'yard','object:test-lamp','light.one','light.sum'];
    const ids=[...order].sort();
    assert.deepEqual([...shadowRanges.keys()].sort(),ids);
    for(const tier of ['low','medium','high','max']) for(const reach of [false,true]) await read({tier,reach,placed,
      view:reach?{lighting:null}:{},ids:reach && (tier==='low'||tier==='medium')?null:ids,run:c=>{
      const table=uniforms(c).lmTints.value.image;
      for(const [index,id] of order.entries())
        assert.equal(table.data[(table.width+index)*4+3],Math.fround(shadowRanges.get(id)),id);
    }});
  } finally {
    writer.controller.stop();absoluteLamp=false;opts.fixtureLayout=oldLayout;delete plan.site.yard_rooms;
    ({server,key,saved}=previous);
  }
});
"""


def run_group(driver, job, cases):
    try:
        return run_node(driver + '\n' + FINISH, {**job, 'cases': cases}, timeout=180)
    except TimeoutExpired as error:
        messages = []
        for output in (error.stdout, error.stderr):
            if isinstance(output, bytes):
                output = output.decode('utf-8', errors='replace')
            messages.append(output or '')
        return 1, ''.join(messages) + 'Timed out running ' + ', '.join(cases) + '\n'


def main():
    plan = fixture(True)
    plan["buildings"][0]["runs"].append(
        {"id": "bath", "kind": "bath", "host": {"wall": "w0", "side": "left"}, "at": 7,
         "elements": [{"type": "vanity", "width_in": 36}]}
    )
    plan["buildings"][0]["materials"] = {"siding": {"id": "omitted-siding"}}
    plan["site"]["beds"][0]["plants"] = {"mix": "mix", "seed": 1}
    plan["site"]["planting"] = []
    plan["site"]["furniture"] = [{"id": "chair", "kind": "chair", "at": [2, 1]}]
    job = {
        "root": Path(runtime.B.ROOT).as_posix(),
        "plan": runtime.B.household_pool_house(),
        "kit": {"materials": {}, "manifest": {}},
        "layout": {"room": {"density": 2, "page": 256, "gutter": 2}},
        "pool": runtime.B.POOL, "kitchen": runtime.B.KITCHEN,
        "hall": runtime.B.HALL, "changing": runtime.B.CHANGING,
        "detail": plan,
    }
    requested = sys.argv[1:]
    batches = []
    for driver, checks in ((SETUP, SETUP[STARTUP_CHECKS:]), (SETUP[:STARTUP_CHECKS] + VIEWER, VIEWER)):
        names = re.findall(r"await check\('([^']+)'", checks)
        names = [name for name in names if not requested or name in requested]
        batches.extend((driver, job, names[i:i + 3]) for i in range(0, len(names), 3))
    if requested and set(requested) != {name for _, _, names in batches for name in names}:
        raise ValueError('Unknown manifest viewer check')
    failed = False
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(run_group, *batch) for batch in batches]
        for result in jobs:
            code, output = result.result()
            print(output, end='', flush=True)
            failed |= code != 0
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
