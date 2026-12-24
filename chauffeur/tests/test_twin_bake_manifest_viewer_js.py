"""Mount a viewer against saved pages and compare with the exact layout."""
import sys
from pathlib import Path

import test_twin_bake_runtime_js as runtime
from test_twin_bake_tier_key_js import fixture
from twin_editor_dom import run_node


DRIVER = runtime.RUNTIME_SETUP + r"""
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
let records=[], absoluteLamp=false;
const opts = {plan, poll:0, async api(path,init,next) {
  return path==='api/house/models' ? Response.json({models:records}) : next(path,init);
}, async prepareRoot(root, tier) {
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
const receipt = {lighting:'1122334455667788',round:2};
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
    assert.deepEqual(c.controller.fresh().sort(),ids);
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
await check('global_proof_falls_back_exactly',async()=>{
  await read({manifest:{...saved,key:'0000000000000000'},reach:true});
  await read({view:{lighting:'other'},reach:true});
  await read({manifest:{...saved,complete:false},reach:true});
  await read({manifest:{...saved,complete:false,forceRound:'pending'},reach:true});
  await read({manifest:{...saved,forceRound:'pending'},reach:true});
  await read({view:{materialManifest:{paint:{revision:1,params:{tint:'#234567'}}}},reach:true});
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
await check('open_view_with_changed_lamps_models_or_materials_rechecks_exact_keys',async()=>{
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
  await read({run:async c=>{
    const before=reachCalls;
    c.view.materialManifest={paint:{revision:2,params:{tint:'#234567'}}};
    assert.equal(c.controller.materialsChanged(['paint']),true);
    assert.ok(reachCalls>before);
    await c.controller.refresh();
    assert.deepEqual(c.controller.fresh().sort(),all,'exact keys keep channels for unused materials');
  }});
  await read({run:async c=>{
    const before=reachCalls;
    c.view.materialManifest={paint:{revision:2,params:{tint:'#234567'}}};
    await c.controller.refresh();
    assert.ok(reachCalls>before,'a catalogue update alone also withdraws the receipt proof');
    assert.deepEqual(c.controller.fresh().sort(),all);
  }});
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
await check('absolute_lamp_reach_is_in_metres_in_both_layouts',async()=>{
  absoluteLamp=true;
  const writer=await context('high',null,list,{...opts,view:{...receipt}});
  const previous={server,key,saved};
  try {
    await until(()=>writer.controller.state().settled,'object lamp writer');
    key=writer.controller.state().key;server=writer.server;saved=server.manifests.get(key);
    const ids=[...all,'object:test-lamp'];
    for(const reach of [false,true]) await read({reach,ids,view:reach?{lighting:null}:{},run:c=>{
      const table=uniforms(c).lmTints.value.image;
      assert.equal(table.data[(table.width+2)*4+3],Math.fround(18*gen.FT));
    }});
  } finally {
    writer.controller.stop();absoluteLamp=false;
    ({server,key,saved}=previous);
  }
});
console.log(`${passed}/${ran} passed`);
process.exit(passed===ran?0:1);
"""


def main():
    plan = fixture(True)
    plan["buildings"][0]["runs"].append(
        {"id": "bath", "kind": "bath", "host": {"wall": "w0", "side": "left"}, "at": 7,
         "elements": [{"type": "vanity", "width_in": 36}]}
    )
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
    code, output = run_node(DRIVER, job, timeout=180, below_normal=True)
    print(output, end="")
    return code


if __name__ == "__main__":
    sys.exit(main())
