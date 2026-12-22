"""The editor's lighting strip and the bake runner sign the same inputs for an object lamp.

The runner mounts a viewer (LOD models, live transforms). The editor draws full detail merged
into batches, and an edited editor carries deformed buffers. A lamp whose signed position came
from the drawn scene differed between the two and read "inputs changed" after every bake.
Signed inputs must be identical, not merely near.

Run from chauffeur/:  python tests/test_twin_bake_object_lamp_agreement_js.py
"""
import os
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
    // The plan's answer is where the lamp is drawn, to half a 1/64 ft seat step. Bounds stand in for a light point only roughly:
    // the drawn box is squared to the lot, the planned one to the lamp.
    const point = plan.buildings[0].items[0]?.asset === ids.sconceLod;
    nearV(lamp.at, drawn.at, point ? 1 / 127 : .15, 'planned light against the drawn one');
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

let passed = 0, ran = 0;
async function check(name, fn) {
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
  globalThis.Renderer.prototype.getSize ||= function(v) { return v.set(1440, 900); };
  globalThis.Renderer.prototype.outputColorSpace ||= THREE.SRGBColorSpace;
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
console.log(`${passed}/${ran} passed`);
process.exit(passed === ran ? 0 : 1);
"""


if __name__ == '__main__':
    H.DRIVER = DRIVER
    H.run()
