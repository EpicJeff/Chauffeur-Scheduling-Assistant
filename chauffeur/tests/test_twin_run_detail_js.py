"""Run shape parity, drag fallback, production program keys and stored bake keys."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from test_twin_bake_tier_key_js import fixture
import twin_live_node_rig as rig

ROOT = Path(__file__).resolve().parents[1]

LOAD_SOURCES = r'''
registerHooks({load(url, ctx, next) {
  const loaded = next(url, ctx);
  if (url.endsWith('/three.module.js?program-keys')) {
    return {...loaded, source: String(loaded.source) + '\nexport { WebGLPrograms };'};
  }
  const source = config.sources[url.split('?')[0].split('/').at(-1)];
  return source === undefined ? loaded : {...loaded, source};
}});
'''

DRIVER = r"""
{
const {WebGLPrograms} = await import(file('static/vendor/three-r187/three.module.js')+'?program-keys');
const {buildTwin, boxGeometry} = await import(file('static/twin/twin_generator.js'));
const {createRunDrag} = await import(file('static/twin/run_drag.js'));
const {kitchenStats} = await import(file('static/twin/kitchen_cost.js'));
const {rememberImport, disposeObject} = await import(file('static/twin/twin_library.js'));
const {buildAtlas} = await import(file('static/twin/bake/atlas.js'));
const {atlasJob} = await import(file('static/twin/bake/atlas_transport.js'));
const {bakeLayout} = await import(file('static/twin/bake/baker.js'));
const {releaseBakeSource} = await import(file('static/twin/bake/source.js'));
const tiers = ['low', 'medium', 'high', 'max'];
const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const trianglePositions = mesh => {
  const a = mesh.geometry.attributes.position, index = mesh.geometry.index;
  const rows = [];
  for (let i = 0; i < (index?.count ?? a.count); i += 3) {
    rows.push([0, 1, 2].map(j => new THREE.Vector3()
      .fromBufferAttribute(a, index ? index.getX(i+j) : i+j).toArray()
      .map(v => Math.round(v*1e4)).join(',')).sort().join('|'));
  }
  return hash(rows.sort());
};
const positionHash = mesh => hash(Array.from(mesh.geometry.attributes.position.array));
const partsFor = (out, b, id) => (out.pickObjects.get(b.id+':'+id)?.userData.partObjects || [])
  .map(({object}) => object).filter(o => o.userData.bakePart?.startsWith('kitchen-run-'));
const renderer = {outputColorSpace: THREE.SRGBColorSpace, getRenderTarget: () => null,
  state: {buffers: {depth: {getReversed: () => false}}}, shadowMap: {enabled: false}};
const programs = WebGLPrograms(renderer, {get: () => null}, {has: () => false},
  {precision: 'highp'}, {}, {numPlanes: 0, numIntersection: 0});
const lights = Object.fromEntries(['sun', 'directional', 'point', 'spot', 'spotLightMap', 'rectArea',
  'hemi', 'sunShadowMap', 'directionalShadowMap', 'pointShadowMap', 'spotShadowMap'].map(k => [k, []]));
function programKeys(root) {
  const keys = new Set();
  root.traverseVisible(o => {
    if (o.isMesh && !o.layers.isEnabled(31) &&
        (o.userData.kind === 'run' || o.userData.snapRanges?.some(r => r.kind === 'run'))) {
      for (const material of [].concat(o.material)) {
        keys.add(programs.getProgramCacheKey(programs.getParameters(material, lights, [], {}, o, [])));
      }
    }
  });
  return keys;
}
function signature(out, plan) {
  return plan.buildings.flatMap(b => b.runs.map(r => {
    const parts = partsFor(out, b, r.id);
    assert.ok(parts.length, b.id+':'+r.id+' has geometry');
    return parts.map(o => [o.userData.bakePart, o.userData.runFinishSlot, positionHash(o)]);
  }));
}

const combined = structuredClone(config.plans.kitchen);
for (const [i, name] of ['wetBath', 'builtIns'].entries()) {
  const b = structuredClone(config.plans[name].buildings[0]);
  b.id = name;
  b.position = [(i+1)*60, 0];
  combined.buildings.push(b);
}
const plans = {...config.plans, combined};
const evidence = {};
for (const [name, plan] of Object.entries(plans)) {
  const shapes = {}, costs = {};
  for (const tier of tiers) {
    const out = buildTwin(structuredClone(plan), config.kit, tier, {viewing:true});
    await out.ready;
    const keys = programKeys(out.root);
    costs[tier] = {...kitchenStats(out.root, {tier}), programs: keys.size,
      groups: plan.buildings.flatMap(b => b.runs.map(r => kitchenStats(out.root,
        {building:b.id, run:r.id}).triangles))};
    shapes[tier] = signature(out, plan);
    if (!config.mode && name === 'wetBath' && tier === 'medium') {
      assert.equal(keys.size, 4, 'Medium retains its wet bath material program set');
    }
    releaseBakeSource(out.root);
    disposeObject(out.root);
  }
  if (!config.mode) for (const tier of tiers) {
    assert.deepEqual(shapes[tier], shapes.high, name+' '+tier+' positions in every run slot');
    const {triangles, draws, groups} = costs[tier];
    assert.deepEqual({triangles, draws, groups},
      {triangles:costs.high.triangles, draws:costs.high.draws, groups:costs.high.groups},
      name+' '+tier+' triangles and draws');
    assert.equal(costs[tier].programs, costs.high.programs -
      (tier === 'low' && ['wetBath', 'combined'].includes(name) ? 1 : 0), name+' '+tier+' program count');
  }
  evidence[name] = {costs, high:hash(shapes.high), max:hash(shapes.max)};
}

if (!config.mode) {
  const plan = structuredClone(plans.kitchen);
  const b = plan.buildings[0], r = b.runs.find(r => r.kind === 'island');
  const out = buildTwin(plan, config.kit, 'medium');
  await out.ready;
  const parts = id => partsFor(out, b, id);
  const level = b.rooms.find(room => room.id === r.host.floor).level;
  const drag = createRunDrag({building:b, run:r, parent:out.groups.levels[b.id+':'+level],
    parts:parts(r.id), partsFor:parts, boxGeometry, tier:'medium'});
  assert.ok(drag);
  const changed = structuredClone(plan), preview = changed.buildings[0];
  preview.runs.find(run => run.id === r.id).elements[0].width_in = 42;
  drag.preview(preview);
  const settled = buildTwin(changed, config.kit, 'medium');
  await settled.ready;
  const actual = [];
  drag.group.traverseVisible(o => {
    if (o.isMesh && o.userData.pieceId === r.id) {
      assert.ok(parts(r.id).some(p => p.material === o.material), 'drag borrows the Medium material');
      actual.push(o.userData.bakePart+':'+trianglePositions(o));
    }
  });
  assert.ok(actual.length);
  assert.deepEqual(actual.sort(), partsFor(settled, preview, r.id)
    .map(o => o.userData.bakePart+':'+trianglePositions(o)).sort());
  drag.dispose();
}

const plan = config.keyPlan, b = plan.buildings[0], run = b.runs[0], modelId = 'run-detail-dishwasher';
run.elements[1].model = modelId;
run.materials = {doors:{id:'cabinet-green'}};
b.runs[1].style.door = 'raised';
const vertices = new Float32Array([-.3,0,0, .3,0,0, 0,.8,0, 0,0,-.3, 0,.8,0, .3,0,0]);
const gltf = {asset:{version:'2.0'}, scene:0, scenes:[{nodes:[0]}], nodes:[{mesh:0}],
  meshes:[{primitives:[{attributes:{POSITION:0}}]}], buffers:[{byteLength:vertices.byteLength,
    uri:'data:application/octet-stream;base64,'+Buffer.from(vertices.buffer).toString('base64')}],
  bufferViews:[{buffer:0,byteLength:vertices.byteLength}],
  accessors:[{bufferView:0,componentType:5126,count:6,type:'VEC3',min:[-.3,0,-.3],max:[.3,.8,0]}]};
const record = {id:modelId,kind:'model',model:modelId+'.gltf',files:{[modelId+'.gltf']:{}},size:[.6,.8,.3]};
const kit = {materials:{'cabinet-green':{color:'#457063'}}, manifest:{[modelId]:record}};
rememberImport(record);
globalThis.ProgressEvent ||= class extends Event {};
window.chfBase = 'http://localhost/';
const fetchData = globalThis.fetch;
globalThis.fetch = async url => {
  const path = url?.url || String(url);
  if (path.includes(modelId+'.gltf')) return new Response(JSON.stringify(gltf),{status:200,headers:{'content-type':'model/gltf+json'}});
  if (path.startsWith('data:')) return fetchData(url);
  throw new Error('Unexpected fixture fetch '+url);
};
const keys = {};
const layout = {room:{density:2,page:1024,gutter:2}};
const lamp = {device:'lamp',building:b.id,level:'L1',room:'r',at:[4,6,7],range:25};
for (const tier of tiers) {
  const out = buildTwin(structuredClone(plan),kit,tier,{viewing:true});
  await out.ready;
  const modelLoaded = partsFor(out,b,run.id).some(o => o.userData.bakePart === 'kitchen-run-model');
  assert.ok(modelLoaded,'appliance model actually loaded');
  if (tier === 'high' || tier === 'max' || tier === 'medium' && config.mode !== 'baseline') {
    assert.ok(partsFor(out,b,run.id).some(o => o.userData.bakePart === 'kitchen-run-glass'),
      'authored glass upper has a pane at full detail');
    assert.ok(partsFor(out,b,run.id).some(o => o.userData.bakePart === 'kitchen-run-hardware'),
      'the glazed run has handles at full detail');
  }
  const job = atlasJob(out.root,plan,layout);
  const atlas = buildAtlas(out.root,plan,layout);
  const bake = bakeLayout(atlas,layout,[lamp],undefined,{}, {[modelId]:record});
  assert.ok(bake.entries.lamp?.key,'fixture lamp actually bakes');
  keys[tier] = {atlas:atlas.key,input:job.cacheKey,bake:bake.entries.lamp.key};
  console.log('KEY '+tier+' '+JSON.stringify(keys[tier]));
  releaseBakeSource(out.root);
  disposeObject(out.root);
}
// HEAD position fingerprints cover each run slot at both full-detail tiers.
const originalFullDetail = {
  "kitchen": "c4e5321f3554f08d49b9ab3e864e0700031286a056f7523b32f3f6e813870641",
  "wetBath": "0fa55d16cdc6a0f861dd6f7e6da7ab5b17048bd579127c5bad234bde7d2ee279",
  "builtIns": "e5f651e62eafa803c3e04ae081b40a67f001414d46318596cd126ae8940597ef",
  "appliances": "425d870223ef8fab6d6116fecd1c769616310fc70f1a3f58056a447a1287390f",
  "stackedTall": "5c5b3eaab29a0496a1aff3d4f4c33f3948191efcdde3905450d73a6fc57afb76",
  "combined": "2129345f4ffdbeacd987cb507e19a9a5e83b34e0618a1bd61507c2ea8a0751c3"
};
if (!config.mode) {
  for (const [name, {high, max}] of Object.entries(evidence)) {
    assert.equal(high, originalFullDetail[name], name+' High positions');
    assert.equal(max, originalFullDetail[name], name+' Max positions');
  }
  for (const tier of tiers) {
    assert.equal(keys[tier].atlas, '7a440b18b9ef4e3637107b4ed1be75be', tier+' stored atlas');
    assert.equal(keys[tier].input, '8be2a01e868d8bc4d950ca20008e40d4', tier+' stored worker input');
  }
  assert.equal(keys.high.bake, '692cda7736ce119bb870e299e881134f', 'original High lamp key');
  for (const tier of tiers) assert.equal(keys[tier].bake, keys.high.bake, tier+' exact lamp key');
}
console.log('RUN_DETAIL '+JSON.stringify({evidence,keys}));
}
"""


def main():
    with tempfile.TemporaryDirectory(prefix='chauffeur-run-detail-', ignore_cleanup_errors=True) as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        sys.path.insert(0, str(ROOT))
        from services.twin_model_bridge import flatten
        from tools.demo_seed import (bath_vanities_demo_model, built_ins_demo_model,
                                     kitchen_appliances_demo_model, kitchen_demo_model,
                                     kitchen_stacked_tall_demo_model)
        mode = sys.argv[1] if len(sys.argv) > 1 else ''
        sources = {}
        if mode:
            for name in ('twin_generator.js', 'kitchen_run_geometry.js', 'run_drag.js', 'twin_tiers.js'):
                sources[name] = subprocess.check_output(
                    ['git', 'show', 'HEAD:chauffeur/static/twin/'+name], cwd=ROOT, encoding='utf-8')
            if mode == 'candidate':
                name = 'twin_generator.js'
                sources[name] = sources[name].replace('detail:hostFaces?BAKE_SOURCE_TIER:tier',
                                                      'detail:BAKE_SOURCE_TIER')
        kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        key_plan = fixture(tier_details=True)
        key_plan['site'] = {}
        rig.PRELUDE = rig.PRELUDE.replace('const THREE = await import', LOAD_SOURCES+'\nconst THREE = await import', 1)
        return rig.run(DRIVER, dict(mode=mode, sources=sources, keyPlan=key_plan, kit=kit, plans={
            'kitchen': flatten(kitchen_demo_model()), 'wetBath': flatten(bath_vanities_demo_model(wet=True)),
            'builtIns': flatten(built_ins_demo_model()), 'appliances': flatten(kitchen_appliances_demo_model()),
            'stackedTall': flatten(kitchen_stacked_tall_demo_model()),
        }))


if __name__ == '__main__':
    sys.exit(main())
