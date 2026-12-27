"""Finishes per building in the generator (plan .superpowers/sdd/
2026-11-07-house-editor-slice-1b-i, Task 4, amendment A9): buildTwin builds
each building's material map from plan.materials overlaid by that building's
own materials, so two buildings with different wall finishes each show their
own, and a role the building does not set keeps the plan's.

Runs static/twin/twin_generator.js under node with the vendored three
(static/vendor/three-r187) resolved for the bare 'three' imports through a
module resolve hook. The kit is the real modern_farmhouse kit with an empty
manifest, so every material is a plain coloured one and nothing is fetched.
Skips (rather than fails) when node is unavailable.

Run from chauffeur/:  env -u HA_BASE_URL python tests/test_twin_materials_js.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback

os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp(prefix='chauffeur_twin_materials_js_'))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from services import twin_library as tl  # noqa: E402

TWIN = os.path.join(ROOT, 'static', 'twin')
VENDOR = os.path.join(ROOT, 'static', 'vendor', 'three-r187')


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


DRIVER = r"""
import { registerHooks } from 'node:module';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
const job = JSON.parse(process.argv[2]);
registerHooks({
  resolve(spec, ctx, next) {
    if (spec === 'three') return { url: pathToFileURL(path.join(job.vendor, 'three.module.js')).href, shortCircuit: true };
    if (spec.startsWith('three/addons/')) return { url: pathToFileURL(path.join(job.vendor, 'addons', spec.slice('three/addons/'.length))).href, shortCircuit: true };
    return next(spec, ctx);
  },
  load(url, ctx, next) {
    if (url.startsWith('file:') && url.endsWith('.js')) return { ...next(url, { ...ctx, format: 'module' }), format: 'module' };
    return next(url, ctx);
  },
});
globalThis.window = globalThis.window || {};
const gen = await import(pathToFileURL(path.join(job.twin, 'twin_generator.js')).href);
const out = gen.buildTwin(job.plan, job.kit, 'low');
// Building id -> material role -> colours used by that building's meshes.
const seen = {};
// Piece keys are `${building id}:${piece id}`; merging may clear userData.
for (const [key, objects] of out.pieces) for (const o of objects) {
  const m = o.material, bid = key.slice(0, key.indexOf(':'));
  if (!m || !m.name || !m.color || !bid) continue;
  ((seen[bid] = seen[bid] || {})[m.name] = seen[bid][m.name] || new Set()).add('#' + m.color.getHexString());
}
console.log(JSON.stringify(Object.fromEntries(Object.entries(seen).map(
  ([bid, roles]) => [bid, Object.fromEntries(Object.entries(roles).map(([role, set]) => [role, [...set].sort()]))]))));
"""


def _node():
    return shutil.which('node')


def _building(bid, x0, materials=None):
    outline = [[0, 0], [20, 0], [20, 15], [0, 15]]
    walls = [{'id': f'{bid}-wall-{i}', 'level': 'L1', 'from': a, 'to': b, 'height': 9, 'thickness': 0.5,
              'exterior': True, 'state': 'settled'}
             for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
    building = {'id': bid, 'name': bid, 'position': [x0, 0], 'rotation': 0,
                'levels': [{'id': 'L1', 'name': 'Main floor', 'elevation': 0, 'ceiling': 9, 'outline': outline}],
                'walls': walls, 'openings': [], 'rooms': [], 'roof': {'sections': []}}
    if materials is not None:
        building['materials'] = materials
    return building


def build(plan):
    d = tempfile.mkdtemp(prefix='twin_materials_js_')
    try:
        with open(os.path.join(d, 'driver.mjs'), 'w', encoding='utf-8') as f:
            f.write(DRIVER)
        job = {'vendor': VENDOR, 'twin': TWIN, 'plan': plan, 'kit': {**tl.kit('modern_farmhouse'), 'manifest': {}}}
        result = subprocess.run(['node', os.path.join(d, 'driver.mjs'), json.dumps(job)],
                                capture_output=True, text=True, timeout=120)
        check(result.returncode == 0, result.stderr[-3000:])
        return json.loads(result.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def scenario_plan_finishes_alone_reach_every_building():
    # Today's behaviour, kept: with no building finishes every building uses the plan's.
    plan = {'units': 'ft', 'materials': {'siding': {'id': 'board_and_batten', 'color': '#112233'}},
            'buildings': [_building('house', 0), _building('shed', 40)], 'site': {}}
    seen = build(plan)
    check(seen['house']['siding'] == ['#112233'] and seen['shed']['siding'] == ['#112233'], seen)


def scenario_building_finishes_overlay_the_plan_per_building():
    plan = {'units': 'ft',
            'materials': {'siding': {'id': 'board_and_batten', 'color': '#112233'},
                          'floor': {'id': 'wood_floor', 'color': '#445566'}},
            'buildings': [_building('house', 0),
                          _building('shed', 40, {'siding': {'id': 'board_and_batten', 'color': '#aa0000'}})],
            'site': {}}
    seen = build(plan)
    check(seen['house']['siding'] == ['#112233'], ('the house keeps the plan siding', seen['house']))
    check(seen['shed']['siding'] == ['#aa0000'], ('the shed shows its own siding', seen['shed']))
    check(seen['house']['floor'] == ['#445566'] and seen['shed']['floor'] == ['#445566'],
          ('a role the shed does not set keeps the plan finish', seen))


def scenario_later_plan_finish_reaches_unanswered_building_role():
    plan = {'units': 'ft', 'materials': {'floor': {'id': 'wood_floor', 'color': '#445566'}},
            'buildings': [_building('house', 0, {'siding': {'id': 'board_and_batten', 'color': '#112233'}})],
            'site': {}}
    before = build(plan)
    plan['materials']['floor']['color'] = '#778899'
    after = build(plan)
    check(before['house']['floor'] == ['#445566'] and after['house']['floor'] == ['#778899'], (before, after))
    check(after['house']['siding'] == ['#112233'], after)


def scenario_authored_maps_scale_and_manual_tint():
    from twin_editor_dom import PRELUDE, run_node
    code, out = run_node(PRELUDE + r"""
const THREE=await import('three'),loads=[];
THREE.TextureLoader.prototype.load=function(url,done){
 loads.push(url);queueMicrotask(()=>done(new THREE.Texture({width:1024,height:1024})));return new THREE.Texture();
};
const {kitMaterial,materialSlot}=await import(file('static/twin/twin_library.js'));
for(const [id,entry]of Object.entries(input.manifest).filter(([,e])=>e.source==='authored')){
 for(const tier of ['high','low']){
  const start=loads.length;
  const material=kitMaterial('preview',{manifest:input.manifest,materials:{preview:{asset:id,color:'#456789'}}},tier);
  await material.userData.ready;
  assert.deepEqual(material.userData.tileFt,entry.params.tile_ft);
  assert.equal(material.color.getHexString(),'456789','hand tint is still permitted, including unpainted brick');
  assert.equal(material.metalness,0);assert.equal(material.roughness,1);
  assert.ok(material.map);assert.equal(material.map.colorSpace,THREE.SRGBColorSpace);
  for(const map of [material.map,material.normalMap,material.roughnessMap].filter(Boolean)){
   assert.deepEqual(map.repeat.toArray(),entry.params.tile_ft.map(v=>1/v));
   assert.equal(map.wrapS,THREE.RepeatWrapping);assert.equal(map.wrapT,THREE.RepeatWrapping);
  }
  assert.equal(!!material.normalMap,tier==='high');assert.equal(!!material.roughnessMap,tier==='high');
  assert.ok(loads.slice(start).every(url=>url.includes('/api/house/twin/library/'+id+'/')));
  assert.ok(loads.slice(start).every(url=>new URL(url,'http://test/').searchParams.get('v')===String(entry.recipe_revision)), 'recipe revision changes browser texture identity');
  material.dispose();
 }
 const automatic=materialSlot({id},'siding',{materials:{},manifest:input.manifest},'high',new Map(),()=>null);
 await automatic.userData.ready;
 assert.equal(automatic.color.getHexString(),'ffffff','catalogue defaults stay neutral in neighbourhood provider');
 assert.deepEqual(automatic.userData.tileFt,entry.params.tile_ft);automatic.dispose();
}
console.log('ok 12 authored Library previews, real tile dimensions, three maps High / albedo Low, hand tint');
""", {'root': ROOT.replace('\\', '/'), 'manifest': tl.manifest()})
    check(code == 0, out)
    print(out.strip())


def scenario_neighbour_finishes_follow_real_material_slots():
    from twin_editor_dom import PRELUDE, run_node
    code, out = run_node(PRELUDE + r"""
const THREE=await import('three'),loads=new Map();
THREE.TextureLoader.prototype.load=function(url,done,progress,fail){
 loads.set(url,{done,fail});return new THREE.Texture();
};
const {kitMaterial,materialSlot}=await import(file('static/twin/twin_library.js'));
const {finishTint,accentTint,watchTintReference}=await import(file('static/twin/neighbourhood/houses.js'));
const channels=hex=>new THREE.Color(hex).toArray();
const srgb=value=>value<=.0031308?12.92*value:1.055*value**(1/2.4)-.055;
const kit=input.kit,roles=new Map();
function roleMaterial(role){
 if(!roles.has(role))roles.set(role,kitMaterial(role,kit,'high'));
 return roles.get(role);
}
let tested=0;
for(const [id,entry] of Object.entries(kit.manifest)){
 if(!entry.mean_color)continue;
 loads.clear();
 const material=materialSlot({id},id==='clay_roof_tiles'?'roof':'siding',kit,'high',new Map(),roleMaterial);
 const flat='#'+material.color.getHexString(),mean=channels(entry.mean_color);
 const finishes=id==='clay_roof_tiles'?[entry.mean_color,'#ad6a49','#3d4143']:[entry.mean_color];
 let reference,mapped,materialTint,updates=0;
 const unwatch=watchTintReference({material,colour:flat,meanColor:entry.mean_color},(...args)=>{
  [reference,mapped,materialTint]=args;updates++;
 });
 function check(stage,attached){
  assert.equal(!!material.map,attached,id+' '+stage);
  assert.equal(mapped,attached,id+' '+stage+' reference');
  const base=material.color.toArray().map((value,i)=>value*(attached?mean[i]:1));
  for(const finish of finishes){
   const target=channels(finish),ratios=target.map((value,i)=>value/(attached?mean[i]:base[i]));
   const expect=(rgb,label)=>rgb.forEach((value,i)=>assert.ok(
    Math.abs(srgb(value*base[i])-srgb(target[i]))<=1/255,
    [id,stage,finish,label,i,srgb(value*base[i]),srgb(target[i])].join(' ')));
   expect(accentTint(finish,reference,id,'house',0,materialTint),'accent');
   if(attached||ratios.every(value=>value>=.6&&value<=1.4)){
    if(attached)assert.ok(Math.max(...ratios)>=.1&&Math.max(...ratios)<=6);
    expect(finishTint(finish,reference,id,'house',mapped,materialTint),'palette');
   }
  }
  if(!attached)expectFlat(base);
 }
 function expectFlat(base){
  const rgb=finishTint(flat,reference,id,'house',mapped,materialTint);
  rgb.forEach((value,i)=>assert.ok(Math.abs(srgb(value*base[i])-srgb(channels(flat)[i]))<=1/255));
 }
 check('before attach',false);
 const requests=[...loads],diffuse=requests.find(([url])=>url.includes('_diff_'));
 assert.ok(diffuse,id);diffuse[1].done(new THREE.Texture());
 await new Promise(resolve=>setImmediate(resolve));
 if(['clay_roof_tiles','bitumen','brown_planks_05'].includes(id))assert.equal(material.color.getHexString(),'b8b0a4');
 check('after attach',true);
 const current=updates;
 material.color.set('#8b9aac');material.dispatchEvent({type:'materialparamschange'});
 assert.equal(updates,current+1,id+' mapped tint changed');
 check('after material tint change',true);
 material.dispatchEvent({type:'materialparamschange'});
 assert.equal(updates,current+1,id+' identical reference');
 const remaining=requests.filter(([url])=>url!==diffuse[0]);
 assert.ok(remaining.length,id+' has a second map to fail');
 remaining.forEach(([,request])=>request.fail(new Error('test map failure')));
 await material.userData.ready;
 assert.equal(material.userData.assetFailed,true,id);
 check('after failure',false);
 unwatch();material.dispose();tested++;
}
assert.equal(tested,Object.values(kit.manifest).filter(entry=>entry.mean_color).length);
assert.ok(tested>=15);
console.log('ok '+tested+' mapped material slots, flat fallback, tint edits and two clay roof finishes');
""", {'root': ROOT.replace('\\', '/'), 'kit': {**tl.kit('modern_farmhouse'), 'manifest': tl.manifest()}})
    check(code == 0, out)
    print(out.strip())


SCENARIOS = (
    scenario_neighbour_finishes_follow_real_material_slots,
    scenario_authored_maps_scale_and_manual_tint,
    scenario_later_plan_finish_reaches_unanswered_building_role,
    scenario_plan_finishes_alone_reach_every_building,
    scenario_building_finishes_overlay_the_plan_per_building,
)


if __name__ == '__main__':
    if not _node():
        print('  skip  node is not available')
        sys.exit(0)
    failed = []
    for fn in SCENARIOS:
        try:
            fn()
        except Exception:
            failed.append(fn.__name__)
            print('  FAIL', fn.__name__)
            traceback.print_exc()
        else:
            print('  ok  ', fn.__name__)
    print(f'{len(SCENARIOS) - len(failed)}/{len(SCENARIOS)} passed')
    sys.exit(1 if failed else 0)
