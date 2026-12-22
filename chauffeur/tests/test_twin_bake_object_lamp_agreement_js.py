"""The editor's lighting strip and the bake runner sign the same inputs for an object lamp.

The runner mounts a viewer (LOD models, live transforms). The editor draws full detail merged
into batches, and an edited editor carries deformed buffers. A lamp whose signed position came
from the drawn scene differed between the two and read "inputs changed" after every bake.
Signed inputs must be identical, not merely near.

Run from chauffeur/:  python tests/test_twin_bake_object_lamp_agreement_js.py  (all checks, in parallel parts)
One check by name:    python tests/test_twin_bake_object_lamp_agreement_js.py "shaker cabinet"
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_twin_hosted_lamp_js as H

DRIVER = H.DRIVER[:H.DRIVER.index('try {\n  // Free building')] + r"""
const { bakeLights } = await import(file('static/twin/bake/runtime.js'));
const { cheapSignatures, lightFreshness } = await import(file('static/twin/bake/freshness.js'));
registerHooks({ resolve(spec, ctx, next) {
  return spec === '@dgreenheck/ez-tree' ? { url: data('export class Tree {}'), shortCircuit: true } : next(spec, ctx);
} });
const { buildYard } = await import(file('static/twin/twin_yard.js'));
const { groundAt } = await import(file('static/twin/twin_ground.js'));
const { pieceHostChecks } = await import(file('static/twin/piece_host_checks.js'));
document.querySelector ||= () => null;

// A decimated level need not keep the original's exact bounds.
const lodDoc = makeLampGltf(sconceVertsBrass, [0, 0.3, 0.1,  -0.05, 0.41, 0.05,  0.05, 0.41, 0.05]);
globalThis.fetch = async input => {
  const url = typeof input === 'string' ? input : input.url;
  if (url.startsWith('data:')) return new Response(Buffer.from(url.split(',')[1], 'base64'));
  return new Response(JSON.stringify(/lod[12]\.glb/.test(url) ? lodDoc : sconceDoc), { status: 200, headers: { 'content-type': 'model/gltf+json' } });
};
// No light point: the lamp's bounds stand in, over every part or only the glowing one.
const { anchors, glow, ...plainLod } = records[ids.sconceLod];
const assets = { 'light point, LODs': ids.sconceLod, 'no light point, LODs': 'import-' + '3'.repeat(32),
  'one glowing part, LODs': 'import-' + '4'.repeat(32), 'no light point, no LODs': ids.sconcePlain };
rememberImport({ ...plainLod, id: assets['no light point, LODs'] });
rememberImport({ ...plainLod, id: assets['one glowing part, LODs'], glow });

const square = (x, y, X, Y) => [[x, y], [X, y], [X, Y], [x, Y]];
const piece = { kind: 'porch_fireplace', id: 'pfire:p1:0', porch: 'p1' };
const hosts = {
  'fireplace face': { piece, at: [.066, 1.3e-6, 5.4], normal: [9.8e-7, .9999999999995, 0] },
  'fireplace mantel top': { piece, at: [.066, .2, 4.6], normal: [0, 0, 1] },
  wall: { wall: 'w-south', side: 'left', at: 6, z: 5.5 },
  floor: { floor: 'r1', u: .3, v: .7 }, ceiling: { ceiling: 'r1', u: .3, v: .7 },
};
function porchPlan(asset, host) {
  const plan = makePlan([{ id: 'lamp', asset, object_kind: 'lamp', emissive: true, rotation: 0, scale: 1,
    scale_axes: [1.25, 1.25, 1.25], state: 'settled', host }], { position: [10.3, 20.7], rotation: 35, base: 2.1 });
  const b = plan.buildings[0], polygon = square(0, -8, 16, 0);
  b.rooms.push({ id: 'p1', kind: 'porch', level: 'L1', polygon, floor_offset_ft: 0, flat_ceiling: true });
  b.porches = [{ id: 'p1', level: 'L1', polygon, floor: 0, columns: [], foundation: { type: 'solid' },
    fireplaces: [{ id: piece.id, placement: 'bump_out', at: [8, -8], width_ft: 6, mantel: {}, hearth: {} }] }];
  return plan;
}
const lampOf = (root, plan) => {
  const found = bakeLights({ markers: [] }, root, plan).filter(l => l.absolute);
  assert.equal(found.length, 1, 'one object lamp'); return found[0];
};
async function built(plan, tier, opts) {
  plan = structuredClone(plan);
  const twin = buildTwin(plan, kit, tier, opts); await twin.ready;
  assert.deepEqual(pieceHostChecks(plan), [], 'the lamp hangs on a drawn face');
  try {
    const lamp = lampOf(twin.root, plan), drawn = objectLightsOf(twin.root, { markers: [] }).lights[0];
    // The plan's answer is where the lamp is drawn. Without a light point the drawn scene answers only roughly:
    // its box is grown around boxes already turned with the building.
    const point = plan.buildings[0].items[0]?.asset === ids.sconceLod;
    nearV(lamp.at, drawn.at, point ? 1e-4 : .15, 'planned light against the drawn one');
    return lamp;
  } finally { disposeObject(twin.root); }
}
const runnerOf = plan => built(plan, 'max', { viewing: true });
// What the idle strip says about a bake signed from `signed` when the editor shows `shown`.
const strip = (signed, shown) => {
  const cheap = l => cheapSignatures([l], null, {})[l.device];
  return lightFreshness({ light: shown, entry: { cheap: cheap(signed), page: 0 }, manifest: { lights: {} }, cheap: cheap(shown) });
};
const differs = (signed, shown, label) => {
  const { fresh, reason } = strip(signed, shown);
  return fresh && JSON.stringify(signed) === JSON.stringify(shown) ? []
    : [`${label}: ${reason}; runner at ${JSON.stringify(signed.at)}, editor at ${JSON.stringify(shown.at)}`];
};

globalThis.Renderer.prototype.getSize ||= function(v) { return v.set(1440, 900); };
globalThis.Renderer.prototype.outputColorSpace ||= THREE.SRGBColorSpace;
let passed = 0, ran = 0, order = 0;
async function check(name, fn) {
  if (ONLY.part ? order++ % ONLY.parts !== ONLY.part - 1 : ONLY.name && !name.includes(ONLY.name)) return;
  ran++;
  try { await fn(); passed++; console.log('  ok   ' + name); }
  catch (error) { console.log('  FAIL ' + name + ' ' + error.stack); }
}
for (const [name, asset] of Object.entries(assets)) await check(`hosted lamp, ${name}: every build signs what the runner signed`, async () => {
  const failures = [];
  for (const [where, host] of Object.entries(hosts)) {
    const plan = porchPlan(asset, host), runner = await runnerOf(plan);
    for (const [who, tier, opts] of [['editor', 'high', { viewing: false }],
      ['editor with its level open', 'high', { viewing: false, editableLevel: 'b1:L1' }], ['medium viewer', 'medium', { viewing: true }]])
      failures.push(...differs(runner, await built(plan, tier, opts), `${where}, ${who}`));
  }
  assert.deepEqual(failures, []);
});
await check('yard lamps on the ground and on a porch deck agree and stand on their surface', async () => {
  const failures = [];
  for (const where of ['ground', 'porch deck']) for (const [name, asset] of Object.entries(assets)) {
    const plan = porchPlan(asset, hosts.wall), [x, , z] = buildingWorldPoint(plan.buildings[0], [4, -3, 0]);
    plan.buildings[0].items = [];
    plan.site = { terraces: [], furniture: [{ id: 'lantern', asset, object_kind: 'lamp', emissive: true,
      at: where === 'ground' ? [-20.3, -11.7] : [x / FT, -z / FT], rotation: 20, scale: 1.3 }] };
    const yard = async (tier, viewing) => {
      const y = await buildYard(plan, kit, tier, { viewing });
      y.group.scale.setScalar(FT); // the twin's root draws the yard in metres
      try { return lampOf(y.group, plan); } finally { disposeObject(y.group); }
    };
    const runner = await yard('max', true);
    failures.push(...differs(runner, await yard('high', false), `${where}, ${name}`));
    const floor = where === 'ground' ? groundAt(plan, -20.3, -11.7) : 2.1;
    assert.ok(runner.at[2] > floor + .3 && runner.at[2] < floor + 3, `${where}, ${name}: light at ${runner.at[2]} ft`);
  }
  assert.deepEqual(failures, []);
});
await check('a lamp moved in the open editor agrees with the runner cold build', async () => {
  location.search = '?test=1&tier=high';
  const failures = [];
  for (const [name, asset] of Object.entries(assets)) {
    const next = porchPlan(asset, { ...hosts.wall, at: 7.3, z: 6.1 }), host = new Element(), shell = new Element();
    shell.className = 'editor-shell'; shell.append(host);
    const view = await mountTwin(host, { plan: porchPlan(asset, hosts.wall), kit, tier: 'high', bake: false });
    try {
      view.materialWatcher?.stop?.();
      await view.settle(next);
      failures.push(...differs(await runnerOf(next), lampOf(view.scene, next), name));
    } finally { view.dispose(); }
  }
  assert.deepEqual(failures, []);
});
await check('a hung lamp follows its host face when the fireplace has moved under it', async () => {
  // The stored point is 3 in behind the drawn face: every build seats the lamp on the face, light included.
  const plan = porchPlan(assets['light point, LODs'], { ...hosts['fireplace face'], at: [.066, -.25, 5.4] });
  const flush = porchPlan(assets['light point, LODs'], { ...hosts['fireplace face'], at: [.066, 0, 5.4] });
  const runner = await runnerOf(plan), editor = await built(plan, 'high', { viewing: false });
  assert.deepEqual(differs(runner, editor, 'sunk host'), []);
  nearV(runner.at, (await runnerOf(flush)).at, 1e-5, 'light on the drawn face');
});
await check('a lamp that really moved still reads stale', async () => {
  const at = u => runnerOf(porchPlan(assets['no light point, LODs'], { ...hosts['fireplace face'], at: [u, 0, 5.4] }));
  assert.equal(strip(await at(.066), await at(.076)).reason, 'inputs changed');
});
// A shaker front is a recessed panel on High and Max, and a flat slab on Medium and Low.
const { runError } = await import(file('static/twin/kitchen_runs.js'));
const cabinetPlan = (asset, extra = {}, element = {}) => {
  const plan = porchPlan(asset, { piece: { kind: 'run', id: 'run:0' }, at: [-.75, 1.9791666666666667, 1.5], normal: [0, 1, 0], ...extra });
  plan.buildings[0].runs = [{ id: 'run:0', host: { wall: 'w-south', side: 'left' }, at: 8, state: 'settled',
    elements: [{ type: 'base', width_in: 36, ...element }], style: { door: 'shaker', hardware: 'bar' } }];
  assert.equal(runError(plan.buildings[0], plan.buildings[0].runs[0]), null, 'the cabinet is drawn');
  return plan;
};
const everyBuild = [['High editor', 'high', { viewing: false }],
  ['High editor with its level open', 'high', { viewing: false, editableLevel: 'b1:L1' }],
  ['Medium editor', 'medium', { viewing: false }], ['Low editor', 'low', { viewing: false }],
  ['Medium viewer', 'medium', { viewing: true }], ['High viewer', 'high', { viewing: true }], ['Low viewer', 'low', { viewing: true }]];
await check('a lamp on a shaker cabinet front signs one seat on every tier', async () => {
  const failures = [];
  for (const [where, extra] of [['on the panel', {}], ['3 in behind the panel', { at: [-.75, 1.73, 1.5] }], ['near the frame', { at: [-1.2, 2, 1.1] }]]) {
    const plan = cabinetPlan(ids.sconceLod, extra), runner = await runnerOf(plan);
    for (const [who, tier, opts] of everyBuild) failures.push(...differs(runner, await built(plan, tier, opts), `${where}, ${who}`));
  }
  assert.deepEqual(failures, []);
});
// Any rounding step has an edge that float noise can straddle. These seats sit on the edges of a 1/64 ft step.
const edges = [1 / 128 - 1e-7, 1 / 128, 1 / 128 + 1e-7, 3 / 128 - 1e-7, 3 / 128 + 1e-7, -1 / 128 - 1e-7, -1 / 128 + 1e-7];
const faceAt = seat => ({ piece, at: [.066, -seat, 5.4], normal: [0, 1, 0] });
const frontAt = (seat, u = -.75) => ({ at: [u, 1.9791666666666667 - seat, 1.5] });
await check('a seat on a rounding boundary signs the same in every build', async () => {
  const failures = [];
  for (const seat of edges) for (const [host, plan] of [['fireplace', porchPlan(ids.sconceLod, faceAt(seat))], ['cabinet', cabinetPlan(ids.sconceLod, frontAt(seat))]]) {
    const runner = await runnerOf(plan);
    for (const [who, tier, opts] of everyBuild.slice(0, 5)) failures.push(...differs(runner, await built(plan, tier, opts), `${host} seat ${seat}, ${who}`));
  }
  assert.deepEqual(failures, []);
});
const openEditor = async (first, next, tier = 'high', path = 'patch') => {
  location.search = '?test=1&tier=' + tier;
  const host = new Element(), shell = new Element(); shell.className = 'editor-shell'; shell.append(host);
  const view = await mountTwin(host, { plan: structuredClone(first), kit, tier, bake: false });
  try {
    view.materialWatcher?.stop?.();
    assert.equal((await view.settle(structuredClone(next))).path, path, 'the edit reuses the open scene');
    return lampOf(view.scene, next);
  } finally { view.dispose(); }
};
await check('a hung lamp moved in the open editor signs the seat of a cold build', async () => {
  const failures = [];
  for (const tier of ['high', 'medium']) for (const seat of edges.slice(0, 3)) for (const [host, first, next] of [
    ['fireplace', porchPlan(ids.sconceLod, hosts['fireplace face']), porchPlan(ids.sconceLod, faceAt(seat))],
    ['cabinet', cabinetPlan(ids.sconceLod), cabinetPlan(ids.sconceLod, frontAt(seat, -.8))]])
    failures.push(...differs(await runnerOf(next), await openEditor(first, next, tier), `${host} seat ${seat}, open ${tier} editor`));
  assert.deepEqual(failures, []);
});
await check('a cabinet edited under its lamp in the open editor signs the seat of a cold build', async () => {
  const first = cabinetPlan(ids.sconceLod), next = cabinetPlan(ids.sconceLod, {}, { forward_in: 3 }), failures = [];
  const runner = await runnerOf(next);
  for (const tier of ['high', 'low']) failures.push(...differs(runner, await openEditor(first, next, tier, 'rebuild'), `open ${tier} editor`));
  assert.deepEqual(failures, []);
  assert.notDeepEqual(runner.at, (await runnerOf(first)).at, 'the front really moved');
});
await check('a hung lamp moved again and again keeps one pick box', async () => {
  // Measuring the host takes the patch past its time slice, so the lamp's model arrives before its level is batched.
  const { PICK_LAYER } = await import(file('static/twin/twin_generator.js')), counts = [];
  for (const tier of ['high', 'low']) {
    location.search = '?test=1&tier=' + tier;
    const host = new Element(), shell = new Element(); shell.className = 'editor-shell'; shell.append(host);
    const view = await mountTwin(host, { plan: cabinetPlan(ids.sconceLod), kit, tier, bake: false });
    const count = () => { let picks = 0, groups = 0; view.scene.traverse(o => { groups += !!o.isGroup; picks += !!o.isMesh && o.layers.isEnabled(PICK_LAYER) && o.userData.pieceId === 'lamp'; }); return [picks, groups]; };
    try {
      view.materialWatcher?.stop?.();
      const opened = count();
      for (const u of [-.8, -.7, -.6]) {
        assert.equal((await view.settle(cabinetPlan(ids.sconceLod, frontAt(0, u)))).path, 'patch');
        const [picks, groups] = count(); counts.push([tier, picks, groups > opened[1]]);
      }
    } finally { view.dispose(); }
  }
  assert.deepEqual(counts, ['high', 'low'].flatMap(tier => Array.from({ length: 3 }, () => [tier, 1, false])));
});
// Every kind of building piece a lamp can hang on, on faces picked from the runner's own geometry.
const { pieceFrame, pieceVector } = await import(file('static/twin/piece_frames.js'));
const { pieceRenderMeshes, pieceMeshOwner } = await import(file('static/twin/piece_host_reseat.js'));
const everyHost = () => {
  const plan = cabinetPlan(ids.sconceLod), b = plan.buildings[0]; b.items = [];
  Object.assign(b.porches[0], { sides: { type: 'screened', lower: 'pickets' }, columns: [{ id: 'post:0', at: [0, -8], size: .5 }],
    stairs: [{ id: 'pstair:0', at: [2.5, -8], width_ft: 3 }], doors: [{ id: 'pdoor:0', at: [16, -4], width_ft: 3 }] });
  b.stairs = [{ id: 'stair:0', level: 'L1', from: [2, 7], to: [9, 7], width: 3, rise_to: 9, risers: 14 }];
  b.chimneys = [{ id: 'chimney:0', at: [10, 8], size_ft: [2, 2], top_ft: 3 }];
  b.roof = { sections: [{ id: 'roof', kind: 'gable', ridge: 'x', rect: [0, 0, 12, 10], plate: 9, pitch: 6, overhang: 1, level: 'L1' },
    { id: 'porch-roof', kind: 'shed', low_side: 'y0', rect: [0, -8, 16, 0], plate: 8, pitch: 2, overhang: 1, level: 'L1' }], flags: [], extensions: [] };
  return plan;
};
const refs = [{ kind: 'run', id: 'run:0' }, { kind: 'stair', id: 'stair:0' }, { kind: 'chimney', id: 'chimney:0' }, { kind: 'porch', id: 'p1' },
  ...[['porch_post', 'post:0'], ['porch_stair', 'pstair:0'], ['porch_door', 'pdoor:0'], ['porch_fireplace', piece.id]].map(([kind, id]) => ({ kind, id, porch: 'p1' }))];
async function facesOf(plan, ref, count) {
  const twin = buildTwin(structuredClone(plan), kit, 'max', { viewing: true }), b = plan.buildings[0], out = []; await twin.ready;
  twin.root.updateMatrixWorld(true);
  const level = twin.groups.levels['b1:L1'].children[0], back = level.matrixWorld.clone().invert(), tri = new THREE.Triangle(), n = new THREE.Vector3(), c = new THREE.Vector3();
  {
    const found = [], frame = pieceFrame(b, ref), yaw = { yaw_deg: -frame.yaw_deg };
    for (const mesh of pieceRenderMeshes(twin.root, 'b1', ref, { includeHidden: true })) {
      const p = mesh.geometry.attributes.position, index = mesh.geometry.index, at = i => index ? index.getX(i) : i;
      const ranges = mesh.userData.snapRanges || mesh.geometry.userData.snapRanges, m = back.clone().multiply(mesh.matrixWorld);
      for (let i = 0; i < (index?.count ?? p.count); i += 3) {
        if (!pieceMeshOwner(ranges?.find(r => i >= r.start && i < r.start + r.count) || mesh.userData, 'b1', ref)) continue;
        tri.setFromAttributeAndIndices(p, at(i), at(i + 1), at(i + 2)); for (const v of [tri.a, tri.b, tri.c]) v.applyMatrix4(m);
        if (tri.getArea() < .05) continue;
        tri.getNormal(n); tri.getMidpoint(c);
        found.push({ piece: ref, at: pieceVector(yaw, [c.x, -c.z, c.y].map((v, j) => v - frame.origin[j])), normal: pieceVector(yaw, [n.x, -n.z, n.y]) });
      }
    }
    assert.ok(found.length >= 3, `${ref.kind} is drawn`);
    for (let k = 0; k < count; k++) out.push(found[Math.floor((k + .5) * found.length / count)]);
  }
  disposeObject(twin.root); return out;
}
for (const ref of refs) await check(`a lamp on a ${ref.kind} takes one seat: cold, on Low, and after an edit`, async () => {
  const plan = everyHost(), failures = [];
  const hung = (host, change = b => b) => { const next = structuredClone(plan); change(next.buildings[0]);
    next.buildings[0].items = [{ id: 'lamp', asset: ids.sconceLod, object_kind: 'lamp', emissive: true, rotation: 0, scale: 1, state: 'settled', host }]; return next; };
  for (const [i, host] of (await facesOf(plan, ref, 3)).entries()) {
    const next = hung(host), runner = await runnerOf(next), name = `${host.piece.kind} face ${i % 3}`;
    for (const [who, tier, opts] of [everyBuild[1], everyBuild[3]]) failures.push(...differs(runner, await built(next, tier, opts), `${name}, ${who}`));
    const before = hung({ ...host, at: host.at.map((v, j) => v + host.normal[j] * .2) });
    failures.push(...differs(runner, await openEditor(before, next, i % 2 ? 'high' : 'low'), `${name}, edited editor`));
    // The host itself edited under its lamp.
    const smaller = { porch_post: b => { b.porches[0].columns[0].size = .4; }, porch_fireplace: b => { b.porches[0].fireplaces[0].width_ft = 5; } }[host.piece.kind];
    if (smaller) failures.push(...differs(runner, await openEditor(hung(host, smaller), next, i % 2 ? 'low' : 'high'), `${name}, edited host`));
  }
  assert.deepEqual(failures, []);
});

// `size` is optional on a model record. Without it the default wall mount comes from the loaded model.
const { size: _size, ...bareNoSize } = records[ids.sconceBare];
const noSize = 'import-' + '5'.repeat(32), noSizeLod = 'import-' + '6'.repeat(32);
rememberImport({ ...bareNoSize, id: noSize });
rememberImport({ ...bareNoSize, id: noSizeLod, files: records[ids.sconceLod].files, lods: records[ids.sconceLod].lods });
const stage = { centre: [0, 0, 0], radius: 60, neighbourhood: false };
async function yardLamp(plan, tier, viewing) {
  const yard = await buildYard(structuredClone(plan), kit, tier, { viewing, stage });
  yard.group.scale.setScalar(FT);
  try { return { lamp: lampOf(yard.group, plan), drawn: objectLightsOf(yard.group, { markers: [] }).lights[0] }; }
  finally { disposeObject(yard.group); }
}
const sitePlan = (asset, host, site) => {
  const plan = porchPlan(asset, hosts.wall); plan.buildings[0].items = [];
  plan.site = { lot: square(-40, -40, 40, 40), terraces: [], ...site,
    furniture: [{ id: 'hung', asset, object_kind: 'lamp', emissive: true, at: [2, 0], rotation: 0, scale: 1, host }] };
  return plan;
};
const fence = { fence: [{ id: 'fence:0', type: 'panel', height: 6, polyline: [[0, -30], [8, -30]] }] };
const fenceFace = at => ({ piece: { kind: 'fence', id: 'fence:0', site: true, segment: 0 }, at, normal: [0, 1, 0] });
await check('a fence lamp whose record has no size bakes where it is drawn', async () => {
  const failures = [], at = {};
  for (const [name, asset] of [['with size', ids.sconceBare], ['no size', noSize], ['no size, LODs', noSizeLod]]) {
    const plan = sitePlan(asset, fenceFace([2, .02, 3]), fence), runner = await yardLamp(plan, 'max', true);
    nearV(runner.lamp.at, runner.drawn.at, 1e-4, `${name}: baked light against the drawn one`);
    at[name] = runner.lamp.at;
    for (const [who, tier, viewing] of [['High editor', 'high', false], ['Medium editor', 'medium', false], ['Low editor', 'low', false], ['Medium viewer', 'medium', true]]) {
      const shown = await yardLamp(plan, tier, viewing);
      nearV(shown.lamp.at, shown.drawn.at, 1e-4, `${name}, ${who}: baked light against the drawn one`);
      failures.push(...differs(runner.lamp, shown.lamp, `${name}, ${who}`));
    }
  }
  assert.deepEqual(failures, []);
  nearV(at['no size'], at['with size'], 1e-4, 'the loaded model gives the recorded size');
});
await check('yard seats on a rounding boundary and on sloped ground agree between tiers and after an edit', async () => {
  const failures = [], slope = { terraces: [{ id: 'pad:0', polygon: square(10, 10, 20.3, 17.7), height: 2, rise_ft: 1.3, blend: 5,
    edges: Array.from({ length: 4 }, () => ({ edge: 'slope' })) }] };
  for (const [where, host, site] of [
    ...edges.map(seat => [`fence seat ${seat}`, fenceFace([2, .02 - seat, 3]), fence]),
    ['pad', { piece: { kind: 'pad', id: 'pad:0', site: true }, at: [3.37, 2.71, .1], normal: [0, 0, 1] }, slope]]) {
    const plan = sitePlan(ids.sconceLod, host, site), runner = (await yardLamp(plan, 'max', true)).lamp;
    for (const tier of ['high', 'medium', 'low']) failures.push(...differs(runner, (await yardLamp(plan, tier, false)).lamp, `${where}, ${tier} editor`));
    const before = structuredClone(plan); before.site.furniture[0].rotation = 10;
    const old = (await buildYard(before, kit, 'high', { viewing: false, stage })).group; old.scale.setScalar(FT); old.updateMatrixWorld(true);
    const warm = (await buildYard(structuredClone(plan), kit, 'high', { viewing: false, stage, previous: old })).group;
    warm.userData.adoptParts?.(); warm.scale.setScalar(FT);
    failures.push(...differs(runner, lampOf(warm, plan), `${where}, edited editor`));
    disposeObject(warm);
  }
  assert.deepEqual(failures, []);
});

// The box around a turned box is larger than the lamp. The turned lit vertices give the real extremes.
const lampRules = await import(file('static/twin/bake/lamp_placement.js')), { placedLamp } = lampRules;
const { resolveObjectLightPosition } = await import(file('static/twin/objects.js'));
const tilted = (asset, extra = {}) => makePlan([{ id: 'lamp', asset, object_kind: 'lamp', emissive: true, state: 'settled',
  position: [4, 5], level: 'L1', roll: 45, scale_axes: [3, 3, 3], ...extra }], { position: [0, 0], rotation: 0, base: 0 });
const eachLit = (root, fn) => root.traverse(o => {
  const m = o.isMesh && [].concat(o.material).find(m => m.userData?.objectLight); if (m) fn(o, m.userData.objectLight);
});
function drawnLit(root) {
  const box = new THREE.Box3(), v = new THREE.Vector3(); root.updateMatrixWorld(true);
  eachLit(root, o => { const p = o.geometry.attributes.position, index = o.geometry.index;
    for (let i = 0; i < (index?.count ?? p.count); i++) box.expandByPoint(v.fromBufferAttribute(p, index ? index.getX(i) : i).applyMatrix4(o.matrixWorld)); });
  return box;
}
await check('a tilted two-part lamp without a light point signs the top of its turned parts', async () => {
  const failures = [];
  for (const name of ['no light point, LODs', 'one glowing part, LODs', 'no light point, no LODs'])
    for (const [turn, extra] of [['rolled', {}], ['pitched, yawed and stretched', { pitch: 25, rotation: 70, roll: -35, scale_axes: [3, 2, 1] }]]) {
      const plan = tilted(assets[name], extra), twin = buildTwin(structuredClone(plan), kit, 'high', { viewing: false }); await twin.ready;
      const editor = lampOf(twin.root, plan), want = resolveObjectLightPosition(null, drawnLit(twin.root)); disposeObject(twin.root);
      nearV(editor.at, [want.x / FT, -want.z / FT, want.y / FT], 1e-4, `${name}, ${turn}: signed light against the drawn vertices`);
      const runner = buildTwin(structuredClone(plan), kit, 'max', { viewing: true }); await runner.ready;
      failures.push(...differs(lampOf(runner.root, plan), editor, `${name}, ${turn}`)); disposeObject(runner.root);
    }
  assert.deepEqual(failures, []);
});
await check('a live lamp without a light point stands where its bake is signed', async () => {
  const plan = tilted(assets['no light point, LODs']), twin = buildTwin(plan, kit, 'max', { viewing: true }); await twin.ready;
  const signed = lampOf(twin.root, plan).at, box = new THREE.Box3(); let object;
  eachLit(twin.root, (o, tag) => { object = tag; box.expandByObject(o); });
  const live = lampRules.litLampPosition(plan, object, null, box); disposeObject(twin.root);
  assert.deepEqual([live.x / FT, -live.z / FT, live.y / FT], signed);
  assert.ok(/litLampPosition\(view\.plan, object, lightPosition, box\)/.test(readFileSync(root + '/static/twin/live/modes.js', 'utf8')), 'live lamps use the shared rule');
});
await check('a relight reads no vertices', async () => {
  const { litExtentStats: stats } = await import(file('static/twin/lit_extents.js'));
  const plan = tilted(assets['no light point, LODs']), twin = buildTwin(plan, kit, 'high', { viewing: false }); await twin.ready;
  let object; eachLit(twin.root, (o, tag) => { object ||= tag; });
  const first = placedLamp(plan, object); let scans = stats.scans;
  try {
    assert.deepEqual(placedLamp(plan, object), first); assert.equal(stats.scans, scans, 'the same placement is remembered');
    const slid = structuredClone(plan); slid.buildings[0].items[0].position = [6, 5];
    near(placedLamp(slid, object).box.min.x - first.box.min.x, 2 * FT, 1e-9, 'a slide moves the remembered bounds');
    assert.equal(stats.scans, scans, 'a slide keeps the turn and the size');
    const rolled = structuredClone(plan); rolled.buildings[0].items[0].roll = 10; placedLamp(rolled, object); placedLamp(rolled, object);
    assert.equal(stats.scans, scans + 1, 'a new turn measures once');
    const again = buildTwin(structuredClone(plan), kit, 'max', { viewing: true }); await again.ready; scans = stats.scans;
    eachLit(again.root, (o, tag) => placedLamp(plan, tag)); disposeObject(again.root);
    assert.equal(stats.scans, scans, 'another build of the same lamp is remembered');
  } finally { disposeObject(twin.root); }
});

// Known limit: a Low viewer never loads the full model, so a lamp without a light point is measured on what
// Low draws instead. Its bake reads stale there and the lamp stays live. A Low editor loads full detail.
const lod2Lamp = 'import-' + '7'.repeat(32), heavyLamp = 'import-' + '8'.repeat(32), heavyAnchored = 'import-' + '9'.repeat(32);
rememberImport({ ...plainLod, id: lod2Lamp, files: { ...plainLod.files, 'lod2.glb': true }, lods: [...plainLod.lods, { name: 'lod2.glb', percent: 5, revision: 1 }] });
rememberImport({ ...records[ids.sconcePlain], id: heavyLamp, triangles: 400000, glow: ['Brass'] });
rememberImport({ ...records[ids.sconcePlain], id: heavyAnchored, triangles: 400000, glow: ['Brass'], anchors: records[ids.sconceLod].anchors });
await check('a Low viewer signs its substitute model, a Low editor the full one', async () => {
  for (const [name, asset, stale] of [['lod2', lod2Lamp, true], ['stand-in with one glowing part', heavyLamp, true], ['stand-in with a light point', heavyAnchored, false]]) {
    const plan = porchPlan(asset, hosts.floor), sign = async (tier, viewing) => {
      const twin = buildTwin(structuredClone(plan), kit, tier, { viewing }); await twin.ready;
      try { return lampOf(twin.root, plan); } finally { disposeObject(twin.root); }
    };
    const runner = await sign('max', true);
    assert.deepEqual(differs(runner, await sign('low', false), `${name}, Low editor`), []);
    const viewer = strip(runner, await sign('low', true));
    assert.deepEqual([viewer.fresh, viewer.reason], stale ? [false, 'inputs changed'] : [true, viewer.reason], `${name}: Low viewer`);
  }
});
console.log(`${passed}/${ran} passed`);
process.exit(passed === ran ? 0 : 1);
"""


PARTS = 4


def run_all():
    parts = [subprocess.Popen([sys.executable, __file__, f'--part={i + 1}'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding='utf-8', errors='replace') for i in range(PARTS)]
    output = [p.communicate()[0] for p in parts]
    print(''.join(output), end='')
    counts = [re.findall(r'^(\d+)/(\d+) passed$', text, re.M) for text in output]
    passed, ran = (sum(int(c[0][k]) for c in counts if c) for k in (0, 1))
    failed = any(p.returncode for p in parts) or not all(counts) or not ran
    print(f'{passed}/{ran} passed in all' + (', FAILED' if failed else ''))
    return 1 if failed else 0


if __name__ == '__main__':
    if len(sys.argv) == 1:
        sys.exit(run_all())
    part = re.fullmatch(r'--part=(\d+)', sys.argv[1])
    only = {'part': int(part[1]), 'parts': PARTS} if part else {'name': sys.argv[1]}
    H.DRIVER = f'const ONLY = {json.dumps(only)};\n' + DRIVER
    H.run(timeout=300)  # the parts share the machine with whatever else the gate runs
