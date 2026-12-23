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
// A group move carries a piece-hung lamp together with pieces that deform on their own.
const { groupTransform, transformOperations } = await import(file('static/twin/editor/group_transform.js'));
const { applyLocal } = await import(file('static/twin/editor/local_ops.js'));
const lampItem = (id, host, extra = {}) => ({ id, asset: ids.sconceLod, object_kind: 'lamp', emissive: true, rotation: 0, scale: 1,
  scale_axes: [1.25, 1.25, 1.25], state: 'settled', ...(host ? { host } : {}), ...extra });
const groupPlan = (extra = () => {}) => {
  const plan = cabinetPlan(ids.sconceLod), b = plan.buildings[0];
  b.items.push(lampItem('sconce', { wall: 'w-south', side: 'left', at: 6, z: 5.5 }));
  extra(b, plan);
  // Any local edit fills in a run's defaults: start from a plan that already has them.
  return applyLocal(plan, { op: 'batch', ops: [] }).plan;
};
// Building feet to the left, through the operations the editor sends.
const moveLeft = (plan, refs, feet = .67) => {
  const group = groupTransform(plan, refs.map(([kind, pieceId, buildingId = 'b1']) => ({ kind, pieceId, buildingId })), 'move');
  assert.equal(group.records.length, refs.length, 'every member moves');
  const a = plan.buildings[0].rotation * Math.PI / 180, by = [-feet * Math.cos(a), -feet * Math.sin(a)];
  const result = applyLocal(plan, { op: 'batch', ops: transformOperations(group, { by }) });
  assert.ok(result, 'the editor applies the move'); return result.plan;
};
const byDevice = rows => Object.fromEntries(rows.map(l => [l.device, l]));
const readLamps = (root, plan) => ({ signed: byDevice(bakeLights({ markers: [] }, root, plan).filter(l => l.absolute)),
  drawn: byDevice(objectLightsOf(root, { markers: [] }).lights) });
async function coldLamps(plan) {
  const twin = buildTwin(structuredClone(plan), kit, 'max', { viewing: true }); await twin.ready;
  try { return readLamps(twin.root, plan); } finally { disposeObject(twin.root); }
}
async function withEditor(plan, tier, fn) {
  location.search = '?test=1&tier=' + tier;
  const host = new Element(), shell = new Element(); shell.className = 'editor-shell'; shell.append(host);
  const view = await mountTwin(host, { plan: structuredClone(plan), kit, tier, bake: false });
  try { view.materialWatcher?.stop?.(); return await fn(view); } finally { view.dispose(); }
}
const agrees = (runner, shown, label) => {
  assert.deepEqual(Object.keys(shown.signed).sort(), Object.keys(runner.signed).sort(), `${label}: the same lamps`);
  const failures = [];
  for (const id of Object.keys(runner.signed)) {
    failures.push(...differs(runner.signed[id], shown.signed[id], `${label}, ${id} signed`));
    const off = Math.hypot(...runner.drawn[id].at.map((v, i) => v - shown.drawn[id].at[i]));
    if (off > 1e-4) failures.push(`${label}, ${id} drawn ${off} ft away`);
  }
  return failures;
};
const LAMP = ['item', 'lamp'], SCONCE = ['item', 'sconce'];
await check('a group move of a cabinet lamp and a wall lamp signs and draws the cold seat, and so do undo and redo', async () => {
  const first = groupPlan(), next = moveLeft(first, [LAMP, SCONCE]), failures = [];
  near(next.buildings[0].items[0].host.at[0], -1.42, 1e-6, 'the cabinet lamp moved'); near(next.buildings[0].items[1].host.at, 5.33, 1e-6, 'the wall lamp moved');
  const cold = [await coldLamps(next), await coldLamps(first)];
  assert.notDeepEqual(cold[0].signed['object:b1:lamp'].at, cold[1].signed['object:b1:lamp'].at);
  for (const tier of ['high', 'low']) await withEditor(first, tier, async view => {
    for (const [i, [step, plan]] of [['move', next], ['undo', first], ['redo', next]].entries()) {
      assert.equal((await view.settle(structuredClone(plan))).path, 'patch', `${step} patches both lamps`);
      failures.push(...agrees(cold[i % 2], readLamps(view.scene, plan), `${step}, ${tier}`));
    }
  });
  assert.deepEqual(failures, []);
});
await check('a cabinet lamp moved with any other piece signs and draws the cold seat', async () => {
  const failures = [], cases = {
    'a free-standing item': ['patch', b => b.items.push(lampItem('free', null, { position: [4, 5], level: 'L1' })),
      p => { p.buildings[0].items.find(i => i.id === 'free').position = [3.33, 5]; }],
    'an anchor': ['patch', b => b.anchors.push({ id: 'switch', kind: 'switch', host: { wall: 'w-south', side: 'left', at: 3, z: 4 } }),
      p => { p.buildings[0].anchors[0].host.at = 2.33; }],
    'a device anchor': ['rebuild', b => b.anchors.push({ id: 'switch', kind: 'switch', device: 'dev1', host: { wall: 'w-south', side: 'left', at: 3, z: 4 } }),
      p => { p.buildings[0].anchors[0].host.at = 2.33; }],
    'an opening': ['rebuild', b => b.openings.push({ id: 'win', kind: 'window', wall: 'w-east', at: 5, width: 3, sill: 3, head: 7, state: 'settled' }),
      p => { p.buildings[0].openings[0].at = 4.33; }],
  };
  for (const [name, [path, add, move]] of Object.entries(cases)) {
    const first = groupPlan(add), next = structuredClone(first), runner = [];
    next.buildings[0].items[0].host.at[0] = -1.42; move(next); runner.push(await coldLamps(next));
    for (const tier of ['high', 'low']) await withEditor(first, tier, async view => {
      assert.equal((await view.settle(structuredClone(next))).path, path, name);
      failures.push(...agrees(runner[0], readLamps(view.scene, next), `${name}, ${tier}`));
    });
  }
  assert.deepEqual(failures, []);
});
await check('a move across two buildings patches the hung lamp and deforms the rest', async () => {
  const first = groupPlan((b, plan) => {
    const other = structuredClone(makePlan([lampItem('far', { wall: 'w-south', side: 'left', at: 6, z: 5 })], { position: [60, 20], rotation: 35, base: 1 }).buildings[0]);
    other.id = 'b2'; plan.buildings.push(other);
  });
  const next = moveLeft(first, [LAMP, SCONCE, ['item', 'far', 'b2']]), runner = await coldLamps(next), failures = [];
  assert.equal(Object.keys(runner.signed).length, 3);
  for (const tier of ['high', 'low']) await withEditor(first, tier, async view => {
    assert.equal((await view.settle(structuredClone(next))).path, 'patch');
    failures.push(...agrees(runner, readLamps(view.scene, next), tier));
  });
  assert.deepEqual(failures, []);
});
await check('pieces that hang on no other piece keep the fast deform path', async () => {
  const first = groupPlan(b => b.items.push(lampItem('floor', { floor: 'r1', u: .3, v: .7 }))), next = structuredClone(first);
  next.buildings[0].items[1].host.at = 5.33; next.buildings[0].items[2].host.u = .25;
  const runner = await coldLamps(next);
  await withEditor(first, 'high', async view => {
    assert.equal((await view.settle(structuredClone(next))).path, 'deform');
    assert.deepEqual(agrees(runner, readLamps(view.scene, next), 'deformed'), []);
  });
});
await check('a hung lamp dragged by hand takes the cold seat on release, alone or before another edit', async () => {
  const first = groupPlan(), dragged = structuredClone(first), both = moveLeft(first, [LAMP, SCONCE]), failures = [];
  dragged.buildings[0].items[0].host.at[0] = -1.42;
  for (const tier of ['high', 'low']) for (const [name, released] of [['released', dragged], ['released with a wall lamp', both], ['taken back', first]])
    await withEditor(first, tier, async view => {
      view.rebuildLevel('b1', 'L1', structuredClone(dragged), { items: ['lamp'] });
      assert.equal(view.hasPendingPreview({ release: true }), true, 'the release still has to seat the lamp');
      await view.settle(structuredClone(released));
      assert.equal(view.hasPendingPreview(), false, 'the release paid');
      failures.push(...agrees(await coldLamps(released), readLamps(view.scene, released), `${name}, ${tier}`));
    });
  await withEditor(first, 'high', async view => {
    view.rebuildLevel('b1', 'L1', structuredClone(dragged), { items: ['lamp'] });
    view.rebuildLevel('b1', 'L1', structuredClone(first), { items: ['lamp'] });
    assert.equal(view.hasPendingPreview(), false, 'a cancelled drag owes nothing');
    failures.push(...agrees(await coldLamps(first), readLamps(view.scene, first), 'cancelled'));
  });
  assert.deepEqual(failures, []);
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
const { lampRecordAt } = await import(file('static/twin/lamp_records.js'));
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
  const signed = lampOf(twin.root, plan).at, box = new THREE.Box3(); let object, record;
  eachLit(twin.root, (o, tag) => { object = tag; ({ record } = lampRecordAt(o, tag.id)); box.expandByObject(o); });
  const live = lampRules.litLampPosition(plan, object.id, record, null, box); disposeObject(twin.root);
  assert.deepEqual([live.x / FT, -live.z / FT, live.y / FT], signed);
  assert.ok(/litLampPosition\(view\.plan, object\.id, record, lightPosition, box\)/.test(readFileSync(root + '/static/twin/live/modes.js', 'utf8')), 'live lamps use the shared rule');
});
const { litExtentStats, litPoints, litExtents } = await import(file('static/twin/lit_extents.js'));
await check('a relight reads no vertices', async () => {
  const stats = litExtentStats;
  const plan = tilted(assets['no light point, LODs']), twin = buildTwin(plan, kit, 'high', { viewing: false }); await twin.ready;
  let record; eachLit(twin.root, (o, tag) => { record ||= lampRecordAt(o, tag.id).record; });
  const placed = shown => placedLamp(shown, 'b1:lamp', record), first = placed(plan); let scans = stats.scans;
  try {
    assert.deepEqual(placed(plan), first); assert.equal(stats.scans, scans, 'the same placement is remembered');
    const slid = structuredClone(plan); slid.buildings[0].items[0].position = [6, 5];
    near(placed(slid).box.min.x - first.box.min.x, 2 * FT, 1e-9, 'a slide moves the remembered bounds');
    assert.equal(stats.scans, scans, 'a slide keeps the turn and the size');
    const rolled = structuredClone(plan); rolled.buildings[0].items[0].roll = 10; placed(rolled); placed(rolled);
    assert.equal(stats.scans, scans + 1, 'a new turn measures once');
    const again = buildTwin(structuredClone(plan), kit, 'max', { viewing: true }); await again.ready; scans = stats.scans;
    eachLit(again.root, (o, tag) => placedLamp(plan, tag.id, lampRecordAt(o, tag.id).record)); disposeObject(again.root);
    assert.equal(stats.scans, scans, 'another build of the same lamp is remembered');
  } finally { disposeObject(twin.root); }
});

// The points behind those answers: one measure per lamp, none kept for a lamp that is gone.
const liveModels = () => litExtentStats.models;
await check('a hundred lamps at different turns are measured once each', async () => {
  const stats = litExtentStats;
  for (const count of [33, 100]) {
    const plan = tilted(assets['no light point, LODs']), [lamp] = plan.buildings[0].items;
    plan.buildings[0].items = Array.from({ length: count }, (_, i) => ({ ...lamp, id: 'lamp' + i, roll: i * 3 + count / 1000 }));
    const twin = buildTwin(structuredClone(plan), kit, 'high', { viewing: false }); await twin.ready;
    try {
      const read = () => bakeLights({ markers: [] }, twin.root, plan).filter(l => l.absolute);
      const start = stats.scans, first = read(), after = stats.scans;
      assert.equal(first.length, count); assert.ok(after - start <= count, `${after - start} measures for ${count} lamps`);
      for (let i = 0; i < 3; i++) assert.deepEqual(read(), first);
      assert.equal(stats.scans, after, `${count} unchanged lamps read no vertex`);
    } finally { disposeObject(twin.root); }
  }
});
await check('lit points live as long as a record for them', async () => {
  const { LampRecords } = await import(file('static/twin/lamp_records.js'));
  const base = liveModels(), pose = turn => ({ position: new THREE.Vector3(), scale: [1, 1, 1],
    quaternion: new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), turn) });
  const lamp = top => ({ seat: 0, lit: litPoints([{ matrix: new THREE.Matrix4(),
    geometry: new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0, 1, 0, 0, 0, top, 0], 3)) }]) });
  const top = (records, id, turn) => litExtents(records.get(id).lit, pose(turn)).max.y;
  const live = new LampRecords(), built = new LampRecords();
  live.set('one', lamp(2)); live.set('two', lamp(2)); assert.equal(liveModels(), base + 1, 'two lamps alike share their points');
  live.delete('one'); near(top(live, 'two', .1), 2 * Math.cos(.1), 1e-6, 'the other lamp still resolves');
  built.set('two', live.get('two')); live.dispose(); assert.equal(liveModels(), base + 1, 'a record in another registry keeps the points');
  near(top(built, 'two', .2), 2 * Math.cos(.2), 1e-6, 'and measures a new turn');
  // The same lamp gets another model, or another set of glowing parts, after a rebuild.
  built.set('two', lamp(4)); assert.equal(liveModels(), base + 1, 'the replaced points are released'); near(top(built, 'two', 0), 4, 1e-6, 'and the new ones answer');
  built.set('two', built.get('two')); assert.equal(liveModels(), base + 1, 'writing the same record again holds it once');
  built.dispose(); assert.equal(liveModels(), base, 'the last record releases the points');
  built.set('two', lamp(5)); assert.equal(liveModels(), base, 'a scene that is gone keeps no late lamp');
});
await check('a replaced lamp model and a closed editor release their lit points', async () => {
  const tall = 'import-' + '0'.repeat(31) + '1'; rememberImport({ ...plainLod, id: tall, glow: ['Shade'] });
  const base = liveModels(), first = porchPlan(assets['no light point, LODs'], hosts.wall), next = porchPlan(tall, hosts.wall);
  await withEditor(first, 'high', async view => {
    lampOf(view.scene, first); assert.equal(liveModels(), base + 1);
    for (const plan of [next, first, next]) { await view.settle(structuredClone(plan)); lampOf(view.scene, plan);
      assert.equal(liveModels(), base + 1, 'only the shown model keeps its points'); }
  });
  assert.equal(liveModels(), base, 'a closed editor keeps none');
});

// One placement record per lamp: selecting it, interrupting its patch or failing a rebuild may not change where
// it is signed or drawn.
const PLAIN = assets['no light point, LODs'], TALL = 'import-' + '0'.repeat(30) + '20';
rememberImport({ ...plainLod, id: TALL, glow: ['Shade'] });
const select = async (view, picked, extra = {}) => {
  view.setSelection({ selected: picked.length ? 'b1:' + picked.at(-1) : null, room: null,
    members: picked.map(pieceId => ({ kind: 'item', building: 'b1', pieceId })), ...extra });
  await view.selectionReady;
};
const tagsOf = o => (o.material ? [].concat(o.material) : [])
  .map(m => m.userData?.objectLight || m.userData?.unlitSource?.userData?.objectLight).filter(Boolean);
// Signed like the runner, and drawn there: at its light point, or with its lit vertices reaching the signed height.
const sameLamps = (cold, root, plan, label) => {
  const shown = readLamps(root, plan), failures = [];
  for (const [id, want] of Object.entries(cold.signed)) {
    if (!shown.signed[id]) { failures.push(`${label}, ${id}: not found in the scene`); continue; }
    failures.push(...differs(want, shown.signed[id], `${label}, ${id} signed`));
    let at = shown.drawn[id].at;
    const item = plan.buildings.flatMap(b => (b.items || []).map(i => [`object:${b.id}:${i.id}`, i])).find(([key]) => key === id)[1];
    if (item.asset !== ids.sconceLod) {
      const box = new THREE.Box3(), v = new THREE.Vector3();
      root.traverse(o => {
        if (!o.isMesh || !tagsOf(o).some(tag => 'object:' + tag.id === id)) return;
        const p = o.geometry.attributes.position, index = o.geometry.index;
        for (let i = 0; i < (index?.count ?? p.count); i++) box.expandByPoint(v.fromBufferAttribute(p, index ? index.getX(i) : i).applyMatrix4(o.matrixWorld));
      });
      const top = resolveObjectLightPosition(null, box, null); at = [top.x / FT, -top.z / FT, top.y / FT];
    }
    const off = Math.hypot(...want.at.map((v, i) => v - at[i]));
    if (off > 1e-4) failures.push(`${label}, ${id} drawn ${off} ft away`);
  }
  return failures;
};
const lampGroups = () => ({ 'light point': groupPlan(), 'no light point': groupPlan(b => { for (const i of b.items) i.asset = PLAIN; }) });
await check('selected lamps take the cold seat through a group move, undo and redo, and when the selection is dropped and made again', async () => {
  const failures = [], both = ['lamp', 'sconce'];
  for (const [kind, first] of Object.entries(lampGroups())) {
    const next = moveLeft(first, [LAMP, SCONCE]), cold = [await coldLamps(next), await coldLamps(first)];
    for (const tier of ['high', 'low']) await withEditor(first, tier, async view => {
      const read = (step, plan, i) => failures.push(...sameLamps(cold[i], view.scene, plan, `${kind}, ${step}, ${tier}`));
      await select(view, both);
      for (const [i, [step, plan]] of [['move', next], ['undo', first], ['redo', next]].entries()) {
        await view.settle(structuredClone(plan)); read(step, plan, i % 2);
      }
      await select(view, []); read('deselected', next, 0);
      await select(view, both); read('selected again', next, 0);
    });
  }
  assert.deepEqual(failures, []);
});
await check('a selected lamp keeps the cold seat ghosted, in Unlit and on a hidden or faint floor', async () => {
  const room = { id: 'p1', building: 'b1', level: 'L1', allowed: ['p1'], walls: [] }, both = ['lamp', 'sconce'];
  const views = {
    ghosted: [v => select(v, both, { room }), v => select(v, both)],
    Unlit: [v => v.setViewMode('unlit'), v => v.setViewMode('lit')],
    'hidden floor': [v => v.showLevels([]), v => v.showLevels(null)],
    'faint floor': [v => v.showLevels([], { faint: ['b1:L1'] }), v => v.showLevels(null)],
  };
  const failures = [];
  for (const [kind, first] of Object.entries(lampGroups())) {
    const next = moveLeft(first, [LAMP, SCONCE]), cold = [await coldLamps(next), await coldLamps(first)];
    for (const [name, [on, off]] of Object.entries(views)) await withEditor(first, 'high', async view => {
      const read = (step, plan, i) => failures.push(...sameLamps(cold[i], view.scene, plan, `${kind}, ${name}, ${step}`));
      await select(view, both); await on(view); read('opened', first, 1);
      await view.settle(structuredClone(next)); read('moved', next, 0);
      await off(view); await view.selectionReady; read('left', next, 0);
    });
  }
  assert.deepEqual(failures, []);
});
await check('a patch stopped after its models arrive changes no lamp, for undo and for a cancelled drag', async () => {
  const failures = [];
  for (const [kind, first] of Object.entries(lampGroups())) {
    const next = structuredClone(first); next.buildings[0].items[0].host.at[0] = -1.42;
    const cold = await coldLamps(first);
    for (const tier of ['high', 'low']) await withEditor(first, tier, async view => {
      const settle = async at => {
        let calls = 0; view.isGestureActive = () => ++calls >= at;
        const { path } = await view.settle(structuredClone(next)); view.isGestureActive = () => false; return { path, calls };
      };
      const read = step => failures.push(...sameLamps(cold, view.scene, first, `${kind}, ${step}, ${tier}`));
      // The last checks before installation come after the lamp's model is placed: look back from the end of a whole run.
      let { calls: at } = await settle(Infinity), stopped = 0;
      await view.settle(structuredClone(first)); read('undo');
      for (at += 3; at > 0 && stopped < 3; at--) {
        const { path } = await settle(at);
        await view.settle(structuredClone(first)); read(`undo after ${path} at ${at}`);
        if (path !== 'superseded') continue;
        stopped++;
        view.rebuildLevel('b1', 'L1', structuredClone(next), { items: ['lamp'] });
        if ((await settle(at)).path === 'superseded') assert.equal(view.hasPendingPreview({ release: true }), true, 'the stopped release still owes the seat');
        view.rebuildLevel('b1', 'L1', structuredClone(first), { items: ['lamp'] });
        await view.settle(structuredClone(first));
        assert.equal(view.hasPendingPreview(), false, 'a cancelled drag owes nothing');
        read(`cancel after a stop at ${at}`);
      }
      assert.equal(stopped, 3, 'three stops before installation');
    });
  }
  assert.deepEqual(failures, []);
});
await check('when a patch and its rebuild both fail, the same plan still settles to the cold seat, also after a newer drag', async () => {
  const failures = [], quiet = console.error;
  const at = (plan, u) => { const next = structuredClone(plan); next.buildings[0].items[0].host.at[0] = u; return next; };
  const drag = (view, plan) => view.rebuildLevel('b1', 'L1', structuredClone(plan), { items: ['lamp'] });
  console.error = () => {};
  try {
    for (const [kind, first] of Object.entries(lampGroups())) {
      const plans = { first, next: at(first, -1.42), later: at(first, -1.1) }, cold = {};
      for (const name of Object.keys(plans)) cold[name] = await coldLamps(plans[name]);
      const fail = async (view, during = () => {}) => {
        const { rebuild } = view; let armed = true;
        view.isGestureActive = () => { if (armed) { armed = false; throw new Error('patch failed'); } return false; };
        view.rebuild = async () => { during(); throw new Error('rebuild failed'); };
        try { await assert.rejects(view.settle(structuredClone(plans.next)), /rebuild failed/); }
        finally { view.rebuild = rebuild; view.isGestureActive = () => false; }
      };
      for (const tier of ['high', 'low']) {
        const settle = async (view, name) => {
          const { path } = await view.settle(structuredClone(plans[name]));
          failures.push(...sameLamps(cold[name], view.scene, plans[name], `${kind}, ${name}, ${tier}`)); return path;
        };
        await withEditor(first, tier, async view => {
          drag(view, plans.next); await fail(view);
          assert.deepEqual([view.hasPendingPreview(), view.hasPendingPreview({ release: true })], [false, false], 'nothing retries by itself');
          assert.equal(await settle(view, 'next'), 'patch', 'the next settle seats the lamp');
          assert.equal(await settle(view, 'next'), 'deform', 'and pays once');
        });
        await withEditor(first, tier, async view => { await fail(view); await settle(view, 'first'); await settle(view, 'next'); });
        await withEditor(first, tier, async view => {
          drag(view, plans.next); await fail(view, () => drag(view, plans.later));
          assert.equal(view.hasPendingPreview({ release: true }), true, 'the newer drag still owes its seat');
          await settle(view, 'later'); assert.equal(view.hasPendingPreview(), false);
        });
        await withEditor(first, tier, async view => {
          drag(view, plans.next); await fail(view, () => drag(view, first));
          assert.equal(view.hasPendingPreview(), false, 'the newer drag went back'); await settle(view, 'first');
        });
      }
    }
  } finally { console.error = quiet; }
  assert.deepEqual(failures, []);
});
await check('a saved plan whose last digits move a hung lamp is settled, not just accepted', async () => {
  const first = groupPlan(), saved = structuredClone(first), other = structuredClone(first), failures = [];
  saved.buildings[0].items[0].host.at[1] += 1e-9; other.buildings[0].items[1].host.at += 1e-9;
  const cold = await coldLamps(saved);
  await withEditor(first, 'high', async view => {
    assert.equal(view.acceptPlan(structuredClone(other)), true, 'a wall lamp has no seat to lose');
    assert.equal(view.acceptPlan(structuredClone(saved)), false); assert.equal(view.hasPendingPreview(), false, 'a refused plan is not shown');
    assert.equal((await view.settle(structuredClone(saved))).path, 'patch'); failures.push(...sameLamps(cold, view.scene, saved, 'settled'));
    assert.equal(view.acceptPlan(structuredClone(saved)), true);
  });
  assert.deepEqual(failures, []);
  assert.match(readFileSync(root + '/static/twin/editor/editor.js', 'utf8'), /view\.acceptPlan\(plan\) !== false/, 'the editor settles a refused answer');
});
await check('a model swapped under a selection leaves no old lit points', async () => {
  const base = liveModels(), first = porchPlan(PLAIN, hosts.wall), next = porchPlan(TALL, hosts.wall);
  await withEditor(first, 'high', async view => {
    await select(view, ['lamp']); lampOf(view.scene, first);
    for (const [step, plan] of [['swap', next], ['undo', first], ['redo', next]]) {
      await view.settle(structuredClone(plan)); lampOf(view.scene, plan);
      assert.equal(liveModels(), base + 1, `${step}, selected`);
    }
    await select(view, []); lampOf(view.scene, next); assert.equal(liveModels(), base + 1, 'deselected');
  });
  assert.equal(liveModels(), base, 'a closed editor keeps none');
});
// The harness replaces the yard with a stub. A second copy of the view draws the real one.
registerHooks({ resolve(spec, ctx, next) {
  return spec === './twin_yard.js' && ctx.parentURL?.endsWith('?real-yard') ? { url: file('static/twin/twin_yard.js'), shortCircuit: true } : next(spec, ctx);
}, load(url, ctx, next) {
  return url.endsWith('?real-yard') ? { ...next(url, { ...ctx, format: 'module' }), format: 'module' } : next(url, ctx);
} });
await check('a fence lamp turned, swapped and removed in the open editor signs the cold seat and leaves no lit points', async () => {
  const { mountTwin: mountReal } = await import(file('static/twin/twin_view.js') + '?real-yard');
  const first = sitePlan(PLAIN, fenceFace([2, .02, 3]), fence), swapped = sitePlan(TALL, fenceFace([2, .02, 3]), fence);
  const turned = structuredClone(first), gone = structuredClone(first), want = new Map(), failures = [];
  turned.site.furniture[0].rotation = 30; gone.site.furniture = [];
  for (const plan of [first, turned, swapped]) want.set(plan, (await yardLamp(plan, 'max', true)).lamp);
  for (const tier of ['high', 'low']) {
    const base = liveModels(); location.search = '?test=1&tier=' + tier;
    const host = new Element(), shell = new Element(); shell.className = 'editor-shell'; shell.append(host);
    const view = await mountReal(host, { plan: structuredClone(first), kit, tier, bake: false });
    try {
      view.materialWatcher?.stop?.();
      const settled = async plan => {
        if (plan) await view.settle(structuredClone(plan));
        for (let i = 0; i < 4000 && view.yardSettling; i++) await new Promise(r => setTimeout(r, 5));
        assert.equal(view.yardError, null); assert.equal(view.yardSettling, false);
      };
      await settled();
      for (const [step, plan] of [['turned', turned], ['swapped', swapped], ['undo', turned], ['swapped again', swapped], ['first', first]]) {
        await settled(plan); failures.push(...differs(want.get(plan), lampOf(view.scene, plan), `${step}, ${tier}`));
        assert.equal(liveModels(), base + 1, `${step}, ${tier}: only the shown model keeps its points`);
      }
      await settled(gone); assert.equal(liveModels(), base, `removed, ${tier}`);
    } finally { view.dispose(); }
  }
  assert.deepEqual(failures, []);
});
// A model that answers after its readiness deadline (15 s, shortened here) draws itself into whatever scene is there.
const { PICK_LAYER: PICKS } = await import(file('static/twin/twin_generator.js'));
const { modelWaiters } = await import(file('static/twin/twin_library.js'));
const lateModel = { ...plainLod, glow: ['Shade'] }, rest = (ms, after = setTimeout) => new Promise(r => after(r, ms));
let holds = 0;
async function holding(fn, record = lateModel) {
  const asset = 'import-' + 'd0'.repeat(14) + String(holds++).padStart(4, '0'), { fetch, setTimeout: timer } = globalThis;
  rememberImport({ ...record, id: asset });
  // Requests wait until `arrive` lets those for one file (all by default) through, or fails them.
  const waiting = new Set(); let open = false, broken = false;
  const release = (file, fail) => { for (const row of [...waiting]) if (row.url.includes(file)) { waiting.delete(row); row.go(fail); } };
  globalThis.fetch = async input => {
    const url = String(input.url || input);
    if (url.includes(asset) && (open ? broken : await new Promise(go => waiting.add({ url, go })))) throw new Error('gone');
    return fetch(input);
  };
  globalThis.setTimeout = (call, ms, ...args) => timer(call, ms === 15000 ? 5 : ms, ...args);
  const arrive = async ({ file = '', fail = false } = {}) => {
    if (!file) { open = true; broken = fail; }
    release(file, fail); for (let i = 0; i < 8; i++) await rest(10, timer);
  };
  try { return await fn(asset, arrive); }
  finally { open = true; release('', broken); Object.assign(globalThis, { fetch, setTimeout: timer }); }
}
// What is drawn of each item: its vertices, and its pick boxes.
const drawnItems = (root, plan) => {
  const rows = Object.fromEntries(plan.buildings.flatMap(b => (b.items || []).map(i => [i.id, { vertices: 0, picks: 0 }])));
  root.traverse(o => {
    if (!o.isMesh) return;
    if (o.layers.isEnabled(PICKS)) { if (rows[o.userData.pieceId]) rows[o.userData.pieceId].picks++; return; }
    for (const r of o.userData.snapRanges || [{ pieceId: o.userData.pieceId, count: o.geometry.index?.count ?? o.geometry.attributes.position.count }])
      if (o.userData.kind === 'item' || r.kind === 'item') { rows[r.pieceId] ||= { vertices: 0, picks: 0 }; rows[r.pieceId].vertices += r.count; }
  });
  return rows;
};
const latePlan = asset => groupPlan(b => {
  for (const item of b.items) item.asset = asset;
  b.items.push({ id: 'chair', asset, object_kind: 'furniture', scale: 1, state: 'settled', host: { floor: 'r1', u: .5, v: .5 } },
    { id: 'vase', asset, object_kind: 'furniture', scale: 1, state: 'settled', host: { ...structuredClone(b.items[0].host), at: [-1.1, 1.9791666666666667, 1.2] } });
});
const lateEdits = {
  'nothing edited': [],
  'the lamp and a vase moved': [b => { b.items[0].host.at[0] = -1.42; b.items.find(i => i.id === 'vase').host.at[0] = -.9; }],
  'the lamp moved twice': [b => { b.items[0].host.at[0] = -1.42; }, b => { b.items[0].host.at[0] = -1.1; }],
  'the lamp replaced by a loaded model': [b => { b.items[0].asset = ids.sconceLod; b.items[0].host.at[0] = -1.42; }],
  'the lamp and the vase deleted': [b => { b.items = b.items.filter(i => !['lamp', 'vase'].includes(i.id)); }],
  'the lamp deleted, then put back': [b => { b.items.shift(); }, (b, first) => { b.items.unshift(structuredClone(first.buildings[0].items[0])); }],
  'the wall under the wall lamp made thicker': [b => { b.walls[0].thickness = .7; }],
};
for (const [edit, steps] of Object.entries(lateEdits)) await check(`a model that comes late, ${edit}: the scene is the cold one`, async () => {
  const failures = [];
  for (const tier of ['high', 'low']) for (const selected of [false, true]) await holding(async (asset, arrive) => {
    const base = liveModels(), first = latePlan(asset); let plan = first;
    await withEditor(first, tier, async view => {
      if (selected) await select(view, ['sconce', 'chair']);
      for (const step of steps) {
        plan = structuredClone(plan); step(plan.buildings[0], first);
        const { path } = await view.settle(structuredClone(plan)); assert.equal(path, 'patch', edit);
      }
      await arrive(); if (selected) await select(view, []);
      const label = `${edit}, ${tier}${selected ? ', selected' : ''}`, held = liveModels();
      const cold = buildTwin(structuredClone(plan), kit, tier, { viewing: false }); await cold.ready;
      let want; try { want = drawnItems(cold.root, plan); } finally { disposeObject(cold.root); }
      assert.deepEqual(drawnItems(view.scene, plan), want, `${label}: meshes and pick boxes`);
      failures.push(...sameLamps(await coldLamps(plan), view.scene, plan, label));
      assert.deepEqual(Object.keys(readLamps(view.scene, plan).signed).sort(), plan.buildings[0].items.filter(i => i.object_kind === 'lamp').map(i => 'object:b1:' + i.id).sort(), `${label}: no other lamp`);
      assert.equal(view.hasPendingPreview(), false, `${label}: nothing owed`);
      assert.equal(held, base + 1, `${label}: one lit model held`);
      // The late piece is an ordinary piece of the open scene from then on.
      const next = structuredClone(plan); next.buildings[0].items.find(i => i.id === 'sconce').host.at = 5;
      await view.settle(structuredClone(next)); failures.push(...sameLamps(await coldLamps(next), view.scene, next, `${label}, moved afterwards`));
    });
    assert.equal(liveModels(), base, 'a closed editor keeps none');
  });
  assert.deepEqual(failures, []);
});
// A move the scene only deforms has nothing to deform while the model loads: the model must arrive where the item is then.
const itemPoints = (root, id) => {
  const points = [], v = new THREE.Vector3(); root.updateMatrixWorld(true);
  root.traverse(o => {
    if (!o.isMesh || o.layers.isEnabled(PICKS)) return;
    const position = o.geometry.attributes.position, index = o.geometry.index;
    for (const r of o.userData.snapRanges || [{ ...o.userData, start: 0, count: index?.count ?? position.count }]) if (r.pieceId === id && r.kind === 'item')
      for (let i = r.start; i < r.start + r.count; i++) points.push(v.fromBufferAttribute(position, index && !o.userData.snapRanges ? index.getX(i) : i).applyMatrix4(o.matrixWorld).toArray());
  });
  return points.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
};
const itemOf = (plan, id) => plan.buildings[0].items.find(i => i.id === id);
const placings = {
  sconce: (item, n) => { item.host.at = [6, 5, 3][n]; }, chair: (item, n) => { item.host.u = [.5, .4, .2][n]; },
  vase: (item, n) => { item.host.at[0] = [-1.1, -1, -.8][n]; }, loose: (item, n) => { item.position = [[4, 5], [5, 5], [7, 3]][n]; },
  pendant: (item, n) => { item.host.u = [.3, .4, .8][n]; }, lamp: (item, n) => { item.host.at[0] = [-.75, -1.1, -1.42][n]; },
};
const placed = (plan, ids, n) => { const next = structuredClone(plan); for (const id of ids) placings[id](itemOf(next, id), n); return next; };
const movingPlan = (asset, drafts) => {
  const plan = latePlan(asset), b = plan.buildings[0];
  b.items.push({ id: 'loose', asset, object_kind: 'furniture', scale: 1, state: 'settled', level: 'L1', position: [4, 5] },
    { id: 'pendant', asset, object_kind: 'lamp', emissive: true, rotation: 0, scale: 1, state: 'settled', host: { ceiling: 'r1', u: .3, v: .7 } });
  // A legacy fixture under the same id is drawn until its model comes.
  if (drafts) b.fixtures = b.items.map(i => ({ id: i.id, kind: 'box', rect: [3.5, 4.5, 4.5, 5.5], height: 1, level: 'L1', state: 'settled' }));
  return plan;
};
const everyItem = Object.keys(placings), softItems = everyItem.filter(id => id !== 'lamp');
const waits = {
  'patched, then deformed': async (view, first, settle) => { await settle(placed(placed(first, softItems, 1), ['lamp'], 1), 'patch'); return settle(placed(view.plan, softItems, 2), 'deform'); },
  'deformed': (view, first, settle) => settle(placed(first, softItems, 2), 'deform'),
  'dragged and released': async (view, first, settle) => {
    const last = placed(first, everyItem, 2); Object.assign(itemOf(last, 'chair'), { rotation: 40, scale: 1.5 }); // a drag may also turn and size
    for (const plan of [placed(first, everyItem, 1), last]) view.rebuildLevel('b1', 'L1', structuredClone(plan), { items: everyItem });
    assert.equal(view.hasPendingPreview({ release: true }), true, 'the hung lamp still owes its seat'); return settle(last, 'patch');
  },
  'deformed, then undone': async (view, first, settle) => { await settle(placed(first, softItems, 2), 'deform'); return settle(structuredClone(first), 'deform'); },
  'dragged and cancelled': (view, first) => { for (const n of [2, 0]) view.rebuildLevel('b1', 'L1', placed(first, everyItem, n), { items: everyItem }); return first; },
  'dragged, the model comes, released': async (view, first, settle, arrive) => {
    view.rebuildLevel('b1', 'L1', placed(first, everyItem, 1), { items: everyItem }); await arrive();
    view.rebuildLevel('b1', 'L1', placed(first, everyItem, 2), { items: everyItem }); return settle(placed(first, everyItem, 2), 'patch');
  },
  'dragged, the model comes, cancelled': async (view, first, settle, arrive) => {
    view.rebuildLevel('b1', 'L1', placed(first, everyItem, 2), { items: everyItem }); await arrive();
    view.rebuildLevel('b1', 'L1', structuredClone(first), { items: everyItem }); return first;
  },
};
for (const [name, act] of Object.entries(waits)) await check(`a model that comes late to items ${name} meanwhile stands where they are now`, async () => {
  const failures = [];
  for (const tier of ['high', 'low']) for (const drafts of [false, true]) await holding(async (asset, arrive) => {
    const first = movingPlan(asset, drafts), label = `${name}, ${tier}${drafts ? ', drawn as fixtures' : ''}`;
    await withEditor(first, tier, async view => {
      const settle = async (plan, path) => { const r = await view.settle(structuredClone(plan)); if (!drafts || path === 'deform') assert.equal(r.path, path, label); return plan; };
      const plan = structuredClone(await act(view, first, settle, arrive)); await arrive();
      const cold = buildTwin(structuredClone(plan), kit, tier, { viewing: false }); await cold.ready;
      try {
        for (const id of everyItem) {
          const want = itemPoints(cold.root, id), have = itemPoints(view.scene, id);
          if (!want.length || have.length !== want.length) { failures.push(`${label}, ${id}: ${have.length} points drawn, not ${want.length}`); continue; }
          const off = Math.max(...want.map((p, i) => Math.hypot(...p.map((v, k) => v - have[i][k])))) / FT;
          if (off > 1e-3) failures.push(`${label}, ${id}: ${off} ft away`);
        }
      } finally { disposeObject(cold.root); }
      // The light of a lamp without a light point stands under its ceiling, so only what it signs is compared here.
      failures.push(...sameLamps(await coldLamps(plan), view.scene, plan, label).filter(line => !line.includes('pendant drawn')));
      assert.equal(view.hasPendingPreview(), false, `${label}: nothing owed`);
    });
  });
  assert.deepEqual(failures, []);
});
await check('a lamp still owes its seat after a cancelled drag stamps the plan that moved its cabinet, drawn or not', async () => {
  const failures = [], nudged = plan => { const next = structuredClone(plan); next.buildings[0].runs[0].elements[0].forward_in = .0004; return next; };
  const drawn = groupPlan(), after = nudged(drawn);
  await withEditor(drawn, 'high', async view => {
    const dragged = structuredClone(drawn); itemOf(dragged, 'sconce').host.at = 5;
    view.rebuildLevel('b1', 'L1', dragged, { items: ['sconce'] });
    view.rebuildLevel('b1', 'L1', structuredClone(after), { items: ['sconce'] });
    assert.equal(view.lampsSeated(after), false, 'the plan on show does not hide it');
    assert.equal(view.hasPendingPreview({ release: true }), true, 'a settle is owed');
    assert.equal((await view.settle(structuredClone(after))).path, 'patch', 'the lamp is generated again');
    failures.push(...sameLamps(await coldLamps(after), view.scene, after, 'drawn'));
    assert.equal(view.hasPendingPreview(), false, 'paid'); assert.equal(view.acceptPlan(structuredClone(after)), true);
  });
  for (const early of [true, false]) await holding(async (asset, arrive) => {
    const first = groupPlan(b => { b.items[0].asset = asset; }), saved = nudged(first), label = early ? 'came before the settle' : 'came after the settle';
    await withEditor(first, 'high', async view => {
      view.rebuildLevel('b1', 'L1', structuredClone(saved), { items: ['sconce'] });
      assert.equal(view.lampsSeated(saved), false, label);
      if (early) await arrive();
      assert.equal((await view.settle(structuredClone(saved))).path, 'patch', label);
      await arrive(); await rest(80);
      failures.push(...sameLamps(await coldLamps(saved), view.scene, saved, label)); assert.equal(view.hasPendingPreview(), false, label);
    });
  });
  assert.deepEqual(failures, []);
});
const drawnOff = async (view, plan, tier, items, label) => {
  const cold = buildTwin(structuredClone(plan), kit, tier, { viewing: false }), failures = []; await cold.ready;
  try {
    for (const id of items) {
      const want = itemPoints(cold.root, id), have = itemPoints(view.scene, id);
      if (have.length !== want.length) { failures.push(`${label}, ${id}: ${have.length} points drawn, not ${want.length}`); continue; }
      const off = Math.max(0, ...want.map((p, i) => Math.hypot(...p.map((v, k) => v - have[i][k])))) / FT;
      if (off > 1e-3) failures.push(`${label}, ${id}: ${off} ft away`);
    }
  } finally { disposeObject(cold.root); }
  return failures;
};
const raisedPlan = asset => {
  const plan = movingPlan(asset, true), b = plan.buildings[0];
  b.items.push({ id: 'post', asset, object_kind: 'lamp', emissive: true, rotation: 0, scale: 1, state: 'settled', level: 'L1', position: [4, 5] });
  b.fixtures.push({ id: 'post', kind: 'box', rect: [3.5, 4.5, 4.5, 5.5], height: 1, level: 'L1', state: 'settled' });
  return plan;
};
const raised = (plan, id) => { const next = structuredClone(plan), item = itemOf(next, id); if (id === 'sconce') item.host.z += 2; else item.elevation = 2; return next; };
for (const end of ['cancelled', 'released', 'deleted']) await check(`a model that comes under a height drag waits for its end: ${end}`, async () => {
  const failures = [];
  for (const id of ['post', 'sconce']) for (const gesture of [true, false]) await holding(async (asset, arrive) => {
    const first = raisedPlan(asset), up = raised(first, id), label = `${id}, ${end}${gesture ? ', pointer down' : ''}`;
    await withEditor(first, 'high', async view => {
      let down = gesture; view.isGestureActive = () => down;
      const before = itemPoints(view.scene, id).length; assert.ok(before, `${label}: a fallback is drawn`);
      view.rebuildLevel('b1', 'L1', structuredClone(up), { items: [id] }); await arrive();
      assert.equal(itemPoints(view.scene, id).length, before, `${label}: nothing arrives under the drag`);
      let plan = up;
      if (end !== 'released') { plan = first; view.rebuildLevel('b1', 'L1', structuredClone(first), { items: [id] }); }
      if (gesture) { await rest(80); assert.equal(itemPoints(view.scene, id).length, before, `${label}: nothing arrives while the pointer is down`); }
      if (end === 'deleted') {
        plan = structuredClone(first); const b = plan.buildings[0];
        for (const list of ['items', 'fixtures']) b[list] = b[list].filter(i => i.id !== id);
      }
      down = false;
      if (end !== 'cancelled') await view.settle(structuredClone(plan));
      await rest(150);
      failures.push(...await drawnOff(view, plan, 'high', [...everyItem, 'post'], label));
      failures.push(...sameLamps(await coldLamps(plan), view.scene, plan, label).filter(line => !line.includes('pendant drawn')));
    });
  });
  assert.deepEqual(failures, []);
});
await check('a model that comes after a patch and its rebuild both failed waits without a timer for the next plan', async () => {
  const failures = [], quiet = console.error; console.error = () => {};
  const ends = {
    settled: async (view, first, next) => { assert.equal((await view.settle(structuredClone(next))).path, 'patch'); return next; },
    rebuilt: async (view, first, next) => { await view.rebuild(structuredClone(next)); return next; },
    accepted: (view, first) => { assert.equal(view.acceptPlan(structuredClone(first)), true); return first; },
    'dragged back': (view, first) => { view.rebuildLevel('b1', 'L1', structuredClone(first), { items: ['lamp'] }); return first; },
  };
  try {
    for (const [name, end] of Object.entries(ends)) await holding(async (asset, arrive) => {
      const first = groupPlan(b => { b.items.push({ id: 'chair', asset, object_kind: 'furniture', scale: 1, state: 'settled', host: { floor: 'r1', u: .5, v: .5 } }); });
      const next = structuredClone(first); itemOf(next, 'lamp').host.at[0] = -1.42;
      const timer = globalThis.setTimeout; let polls = 0;
      globalThis.setTimeout = (call, ...rest) => { if (call.name === 'installHeldModels') polls++; return timer(call, ...rest); };
      await withEditor(first, 'high', async view => {
        const { rebuild } = view, before = itemPoints(view.scene, 'chair').length; let armed = true;
        view.rebuildLevel('b1', 'L1', structuredClone(next), { items: ['lamp'] });
        view.isGestureActive = () => { if (armed) { armed = false; throw new Error('patch failed'); } return false; };
        view.rebuild = async () => { throw new Error('rebuild failed'); };
        await assert.rejects(view.settle(structuredClone(next)), /rebuild failed/); view.rebuild = rebuild;
        await arrive(); await rest(80); const from = polls; await rest(200);
        assert.equal(polls, from, `${name}: no timer is left running`);
        assert.equal(itemPoints(view.scene, 'chair').length, before, `${name}: the model waits`);
        const plan = await end(view, first, next); await rest(120);
        failures.push(...await drawnOff(view, plan, 'high', ['chair'], name));
        const after = polls; await rest(120); assert.equal(polls, after, `${name}: nothing is left waiting`);
      });
    });
  } finally { console.error = quiet; }
  assert.deepEqual(failures, []);
});
await check('a model held under a drag is let go when the editor closes', async () => {
  await holding(async (asset, arrive) => {
    const base = liveModels(), first = raisedPlan(asset), { dispose } = THREE.BufferGeometry.prototype; let freed = 0;
    try {
      await withEditor(first, 'high', async view => {
        view.isGestureActive = () => true; const before = itemPoints(view.scene, 'post').length;
        await arrive(); assert.equal(itemPoints(view.scene, 'post').length, before);
        THREE.BufferGeometry.prototype.dispose = function() { if (this.userData.bakeExcluded) freed++; return dispose.call(this); };
      });
    } finally { THREE.BufferGeometry.prototype.dispose = dispose; }
    assert.ok(freed > 0, 'the held copies are disposed'); assert.equal(liveModels(), base);
    await rest(120); assert.equal(liveModels(), base, 'and nothing is drawn later');
  });
});
await check('an item keeps no claim on a model that can never come, and keeps it past the deadline of one that can', async () => {
  const { buildStructurePatch } = await import(file('static/twin/twin_generator.js')), { structurePatch } = await import(file('static/twin/structure_patch.js'));
  const { installOpeningPatch } = await import(file('static/twin/opening_patch.js'));
  const claims = model => [...model.pendingItems.keys()].sort();
  const ordinary = buildTwin(groupPlan(), kit, 'high', { viewing: false }); await ordinary.ready;
  assert.deepEqual(claims(ordinary.buildings.get('b1').model), [], 'an ordinary cold build waits for nothing'); disposeObject(ordinary.root);
  const adopt = async (twin, first, next) => {
    const [before, after] = [first, next].map(p => p.buildings[0]), scope = structurePatch(before, after), { model, domains } = twin.buildings.get('b1');
    const patch = buildStructurePatch(next, after, scope, kit, 'high', { viewing: false, reuseMaterials: model.materials }); await patch.ready;
    installOpeningPatch(model, patch, new Set([...(patch.structureOwners || scope.owners)].map(id => 'b1:' + id)), { domains }); patch.discard();
    return model;
  };
  const moved = plan => { const next = structuredClone(plan); next.buildings[0].items[0].host.at[0] = -1.42; return next; };
  const only = asset => { const plan = groupPlan(b => { b.items[0].asset = asset; }); return plan; };
  // Nothing to load at all, and a load that fails: before and after a patch took the entry over.
  const empty = 'import-' + 'e0'.repeat(16); rememberImport({ id: empty, size: [1, 1, 1], files: {} });
  for (const hold of [false, true]) await holding(async (asset, arrive) => {
    const first = only(hold ? asset : empty), next = moved(first), twin = buildTwin(structuredClone(first), kit, 'high', { viewing: false }); await twin.ready;
    try {
      assert.deepEqual(claims(twin.buildings.get('b1').model), hold ? ['b1:lamp'] : [], 'a cold build');
      const model = await adopt(twin, first, next); assert.deepEqual(claims(model), hold ? ['b1:lamp'] : [], 'an adopted patch');
      if (!hold) return;
      await arrive({ fail: true }); assert.deepEqual(claims(model), [], 'the overdue load failed');
    } finally { disposeObject(twin.root); }
  });
  // A lighter level that fails says nothing about the model itself, and a deadline is not a failure.
  for (const viewing of [false, true]) await holding(async (asset, arrive) => {
    const first = only(asset), twin = buildTwin(structuredClone(first), kit, 'high', { viewing }); await twin.ready;
    try {
      const model = viewing ? twin.buildings.get('b1').model : await adopt(twin, first, moved(first)); assert.deepEqual(claims(model), ['b1:lamp'], 'overdue');
      if (viewing) { await arrive({ file: 'lod1.glb', fail: true }); assert.deepEqual(claims(model), ['b1:lamp'], 'a lighter level failed'); }
      await arrive(); assert.deepEqual(claims(model), [], 'drawn'); assert.ok(model.pieces.get('b1:lamp').length);
    } finally { disposeObject(twin.root); }
  });
  // No place to stand: nothing is loaded, so nothing is claimed.
  const lost = only(ids.sconceLod); lost.buildings[0].items[0].host = { wall: 'gone', at: 1, z: 1 };
  const twin = buildTwin(lost, kit, 'high', { viewing: false }); await twin.ready;
  assert.deepEqual(claims(twin.buildings.get('b1').model), []); disposeObject(twin.root);
});
await check('a model that comes late, after its editor closed or was rebuilt, draws nothing there', async () => {
  for (const rebuilt of [false, true]) await holding(async (asset, arrive) => {
    const base = liveModels(), first = latePlan(asset), next = structuredClone(first); next.buildings[0].items[0].host.at[0] = -1.42;
    await withEditor(first, 'high', async view => {
      await view.settle(structuredClone(next));
      if (!rebuilt) return;
      await view.rebuild(structuredClone(next), { force: true }); await arrive();
      assert.deepEqual(sameLamps(await coldLamps(next), view.scene, next, 'rebuilt'), []);
    });
    await arrive(); assert.equal(liveModels(), base);
  });
});

// The yard keeps a part whose inputs read alike, records included.
const offCentre = 'import-' + 'c3'.repeat(16);
rememberImport({ ...records[ids.sconceLod], id: offCentre, anchors: [{ id: 'bulb', kind: 'light', at: [.06, .3, .08], dir: [0, 1, 0] }] });
const allLamps = (root, plan) => bakeLights({ markers: [] }, root, plan).filter(l => l.absolute);
const yardOf = async (plan, tier, extra = {}) => {
  const { group } = await buildYard(plan, kit, tier, { viewing: false, stage, ...extra }); group.scale.setScalar(FT); group.updateMatrixWorld(true); return group;
};
await check('a mirrored yard lamp is rebuilt with its record, as furniture and as planting', async () => {
  const { yardKey, yardPartKeys } = await import(file('static/twin/twin_yard.js')), options = { viewing: false, stage }, failures = [];
  for (const list of ['furniture', 'planting']) for (const mirror of ['mirror_x', 'mirror_y']) for (const hung of [false, true]) {
    if (hung && list === 'planting') continue;
    const first = sitePlan(offCentre, hung ? fenceFace([2, .02, 3]) : undefined, fence), label = `${list}, ${mirror}, ${hung ? 'hung' : 'free'}`;
    if (list === 'planting') { first.site.planting = first.site.furniture; first.site.furniture = []; }
    const next = structuredClone(first); next.site[list][0][mirror] = true;
    if (yardKey(next, kit, 'high', options) === yardKey(first, kit, 'high', options)) failures.push(`${label}: the whole yard is reused`);
    const runner = await yardLamp(next, 'max', true), old = await yardOf(structuredClone(first), 'high');
    assert.notDeepEqual(runner.lamp.at, (await yardLamp(first, 'max', true)).lamp.at, `${label}: the light really moves`);
    const warm = await yardOf(structuredClone(next), 'high', { previous: old }); warm.userData.adoptParts(); warm.updateMatrixWorld(true);
    disposeObject(old, { keepMaterials: new Set(warm.userData.materials.values()) });
    failures.push(...differs(runner.lamp, lampOf(warm, next), `${label}, signed`));
    const drawn = objectLightsOf(warm, { markers: [] }).lights[0].at, off = Math.hypot(...drawn.map((v, i) => v - runner.drawn.at[i]));
    if (off > 1e-4) failures.push(`${label}, drawn ${off} ft away`);
    disposeObject(warm);
  }
  // Every field applyObject and the placement read from a yard piece.
  const plan = sitePlan(offCentre, undefined, fence), before = yardPartKeys(plan, kit, 'high', options).furniture;
  for (const [field, value] of Object.entries({ id: 'x', asset: ids.sconceLod, at: [3, 0], elevation: 1, visible_in: ['editor'], scale: 2, scale_axes: [1, 2, 1], pitch: 5, rotation: 5, roll: 5,
    mirror_x: true, mirror_y: true, tint: '#ff0000', casts_shadow: false, object_kind: 'furniture', emissive: false, emissive_color: '#ff0000', light_entity: 'light.x', model_materials: { Brass: { id: 'x' } } })) {
    const next = structuredClone(plan); next.site.furniture[0][field] = value;
    if (yardPartKeys(next, kit, 'high', options).furniture === before) failures.push(`${field} is not in the furniture key`);
  }
  assert.deepEqual(failures, []);
});
await check('a mirror edit in the open editor signs and draws the cold yard lamp', async () => {
  const { mountTwin: mountReal } = await import(file('static/twin/twin_view.js') + '?real-yard'), failures = [];
  const first = sitePlan(offCentre, undefined, fence), next = structuredClone(first); next.site.furniture[0].mirror_y = true;
  const host = new Element(), shell = new Element(); shell.className = 'editor-shell'; shell.append(host); location.search = '?test=1&tier=high';
  const view = await mountReal(host, { plan: structuredClone(first), kit, tier: 'high', bake: false });
  try {
    view.materialWatcher?.stop?.();
    for (const plan of [next, first, next]) {
      await view.settle(structuredClone(plan)); for (let i = 0; i < 4000 && view.yardSettling; i++) await rest(5);
      const want = await yardLamp(plan, 'max', true); failures.push(...differs(want.lamp, lampOf(view.scene, plan), 'signed'));
      const off = Math.hypot(...objectLightsOf(view.scene, { markers: [] }).lights[0].at.map((v, i) => v - want.drawn.at[i]));
      if (off > 1e-4) failures.push(`drawn ${off} ft away`);
    }
  } finally { view.dispose(); }
  assert.deepEqual(failures, []);
});
await check('a yard edit while a yard lamp still loads keeps the lamp, and reuses the furniture once nothing is loading', async () => {
  const { mountTwin: mountReal } = await import(file('static/twin/twin_view.js') + '?real-yard');
  for (const fail of [false, true]) await holding(async (asset, arrive) => {
    const base = liveModels(), first = sitePlan(asset, undefined, fence), host = new Element(), shell = new Element();
    shell.className = 'editor-shell'; shell.append(host); location.search = '?test=1&tier=high';
    const view = await mountReal(host, { plan: structuredClone(first), kit, tier: 'high', bake: false });
    const yard = () => { let found; view.scene.traverse(o => { if (o.userData.yardPartKeys) found ||= o; }); return found; };
    const fenced = async (plan, x) => {
      const next = structuredClone(plan); next.site.fence.push({ id: 'fence:' + x, type: 'panel', height: 6, polyline: [[x, -20], [x, -10]] });
      await view.settle(structuredClone(next)); for (let i = 0; i < 4000 && view.yardSettling; i++) await rest(5); assert.equal(view.yardError, null); return next;
    };
    try {
      view.materialWatcher?.stop?.(); for (let i = 0; i < 4000 && view.yardSettling; i++) await rest(5);
      const waiters = modelWaiters(asset); assert.ok(waiters > 0, 'the yard waits');
      let plan = await fenced(await fenced(first, 10), 14); assert.ok(!yard().userData.yardReusedParts.includes('furniture'), 'still loading');
      assert.equal(modelWaiters(asset), waiters, 'only the shown yard waits, not the ones it replaced');
      await arrive({ fail });
      if (!fail) {
        assert.deepEqual(differs((await yardLamp(plan, 'max', true)).lamp, lampOf(view.scene, plan), 'late'), []);
        assert.equal(liveModels(), base + 1, 'one lamp drawn');
      }
      plan = await fenced(plan, 18); assert.ok(yard().userData.yardReusedParts.includes('furniture'), fail ? 'failed for good' : 'loaded');
      if (!fail) assert.deepEqual(differs((await yardLamp(plan, 'max', true)).lamp, lampOf(view.scene, plan), 'reused'), []);
    } finally { view.dispose(); }
    assert.equal(liveModels(), base, 'a closed editor keeps none');
  });
});
await check('a closed yard, and one whose build failed, no longer wait for a model', async () => {
  await holding(async (asset, arrive) => {
    const plan = sitePlan(asset, undefined, fence), shown = await yardOf(structuredClone(plan), 'high'); assert.ok(modelWaiters(asset) > 0);
    disposeObject(shown); assert.equal(modelWaiters(asset), 0, 'closed');
    const material = new THREE.MeshStandardMaterial();
    Object.defineProperty(material.userData, 'ready', { get: () => Promise.reject(new Error('injected')) });
    await assert.rejects(buildYard(structuredClone(plan), kit, 'high', { stage, viewing: false, materials: new Map([['test', material]]) }), /injected/);
    assert.equal(modelWaiters(asset), 0, 'failed');
    await arrive();
  });
});
await check('a yard build that fails keeps no lit points, also from a model that comes later, and leaves the shown yard alone', async () => {
  for (const where of ['the last material wait', 'the neutral copy']) await holding(async (asset, arrive) => {
    const base = liveModels(), plan = sitePlan(PLAIN, undefined, fence); let armed = true, limit = base;
    plan.site.furniture.push({ ...structuredClone(plan.site.furniture[0]), id: 'late', asset, at: [6, 0] });
    const trip = () => { if (armed && liveModels() > limit) throw new Error('injected'); };
    const failing = { stage, viewing: false }, material = new THREE.MeshStandardMaterial(); let brittle = kit;
    if (where === 'the last material wait') {
      Object.defineProperty(material.userData, 'ready', { get() { try { trip(); } catch (error) { return Promise.reject(error); } } });
      failing.materials = new Map([['test', material]]);
    } else brittle = Object.defineProperty({ ...kit }, 'probe', { enumerable: true, get: trip }); // read when the neutral copy's kit is made
    await assert.rejects(buildYard(structuredClone(plan), brittle, 'high', failing), /injected/);
    assert.equal(liveModels(), base, `${where}: released`);
    await arrive(); assert.equal(liveModels(), base, `${where}: a late model adds none`);
    // A failed build over a shown yard, whose furniture it borrowed.
    armed = false; const shown = await yardOf(structuredClone(plan), 'high'), before = allLamps(shown, plan), held = liveModels();
    armed = true; limit = 0;
    const next = structuredClone(plan); next.site.fence[0].height = 5;
    await assert.rejects(buildYard(next, brittle, 'high', { ...failing, previous: shown }), /injected/);
    assert.equal(liveModels(), held, `${where}: the shown yard keeps its points`); assert.deepEqual(allLamps(shown, plan), before);
    armed = false; disposeObject(shown); assert.equal(liveModels(), base, `${where}: a closed yard keeps none`);
  }, { ...lateModel, glow: ['Brass'] });
});
await check('closed yards are collected while a model they waited for never answers', async () => {
  const v8 = await import('node:v8'), vm = await import('node:vm'); v8.setFlagsFromString('--expose-gc');
  const gc = vm.runInNewContext('gc');
  await holding(async asset => {
    const yards = [], first = sitePlan(asset, undefined, fence);
    // Its own function, so that no local of this one keeps a yard.
    await (async () => {
      let shown = null;
      for (let i = 0; i < 3; i++) {
        const next = structuredClone(first);
        if (i) next.site.fence.push({ id: 'fence:' + i, type: 'panel', height: 6, polyline: [[i * 3, -20], [i * 3, -10]] });
        const { group } = await buildYard(next, kit, 'high', { viewing: false, stage, previous: shown }); group.userData.adoptParts();
        if (shown) disposeObject(shown, { keepMaterials: new Set(group.userData.materials.values()) });
        yards.push(new WeakRef(group)); shown = group;
      }
      disposeObject(shown);
    })();
    for (let i = 0; i < 20 && yards.some(yard => yard.deref()); i++) { await rest(20); gc(); }
    assert.equal(yards.filter(yard => yard.deref()).length, 0);
  });
});
const crowd = (hung, chairs = 200) => groupPlan(b => {
  const [lamp] = b.items;
  b.items = [...Array.from({ length: hung }, (_, i) => ({ ...structuredClone(lamp), id: 'hung' + i, host: { ...lamp.host, at: [-1.2 + .9 * i / hung, ...lamp.host.at.slice(1)] } })),
    ...Array.from({ length: chairs }, (_, i) => ({ id: 'chair' + i, asset: ids.sconceLod, object_kind: 'furniture', state: 'settled', host: { floor: 'r1', u: .1 + .8 * i / chairs, v: .5 } }))];
});
await check('a preview does lamp work for piece-hung lamps only', async () => {
  const texts = {}, work = {}, { stringify } = JSON;
  const stats = await import(file('static/twin/lamp_records.js')).then(m => m.lampRecordStats, () => null);
  for (const hung of [0, 10]) await withEditor(crowd(hung), 'high', async view => {
    const plan = structuredClone(view.plan), chair = plan.buildings[0].items.find(i => i.id === 'chair7');
    const drag = touched => {
      let count = 0; const before = { ...stats };
      JSON.stringify = (...args) => { count++; return stringify(...args); };
      try { view.rebuildLevel('b1', 'L1', structuredClone(plan), { items: [touched] }); } finally { JSON.stringify = stringify; }
      return [count, stats && [stats.written - before.written, stats.compared - before.compared]];
    };
    for (const v of [.4, .45, .55]) { chair.host.v = v; [texts[hung], work[hung]] = drag('chair7'); }
    if (!stats) return;
    const before = stats.compared; assert.equal(view.hasPendingPreview({ release: true }), false, 'every lamp has its seat');
    assert.equal(stats.compared - before, hung, 'a release compares each piece-hung lamp once');
    if (hung) { plan.buildings[0].items[3].host.at[0] += .05; assert.deepEqual(drag('hung3')[1], [1, 0], 'one dragged lamp, one record'); }
  });
  assert.equal(texts[10], texts[0], 'no lamp record is written out as text');
  assert.deepEqual(work, { 0: [0, 0], 10: [0, 0] }, 'a dragged chair touches no lamp record');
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
// Known limit, the same cause: a record without a size and without a mount anchor is hung by the loaded model's
// height. A stamped level (revision 1) brings the original for its alignment, so Low knows that height. A level
// from before stamping (no revision) comes alone, and Low hangs the lamp by the level's own height.
const legacyLevel = 'import-' + 'a1'.repeat(16), stampedLevel = 'import-' + 'b2'.repeat(16);
for (const [id, revision] of [[legacyLevel, {}], [stampedLevel, { revision: 1 }]])
  rememberImport({ ...bareNoSize, id, files: { 'sconce.gltf': true, 'lod2.glb': true }, lods: [{ name: 'lod2.glb', percent: 5, ...revision }] });
await check('a sizeless lamp with an unstamped lod2 differs on a Low viewer only, a stamped one nowhere', async () => {
  for (const [name, asset, stale] of [['unstamped', legacyLevel, true], ['stamped', stampedLevel, false]]) {
    const plan = sitePlan(asset, fenceFace([2, .02, 3]), fence), runner = await yardLamp(plan, 'max', true);
    for (const tier of ['high', 'medium', 'low'])
      assert.deepEqual(differs(runner.lamp, (await yardLamp(plan, tier, false)).lamp, `${name}, ${tier} editor`), []);
    for (const tier of ['high', 'medium'])
      assert.deepEqual(differs(runner.lamp, (await yardLamp(plan, tier, true)).lamp, `${name}, ${tier} viewer`), []);
    const low = await yardLamp(plan, 'low', true), viewer = strip(runner.lamp, low.lamp);
    nearV(low.lamp.at, low.drawn.at, 1e-4, `${name}: Low still signs where it draws`);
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
