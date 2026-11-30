"""Yard pad stair top height: Auto meets touching hardscape, manual overrides, and bake keys track it."""
import json
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
PREFIX = '\n'.join(line for line in PRELUDE.splitlines() if "if (spec === './twin_yard.js')" not in line)
PREFIX = PREFIX.replace("if (spec === 'three')", """if (spec === '@dgreenheck/ez-tree') return {url:data(`import {Group} from '${three}'; export class Tree extends Group {}`),shortCircuit:true};
  if (spec === 'three')""")

DRIVER = PREFIX + r"""
const THREE = await import(three);
const { buildPadEdge, stairTopLift } = await import(file('static/twin/pad_edge_geometry.js'));
const { buildYard, yardPartKeys } = await import(file('static/twin/twin_yard.js'));
const { paverGeometry } = await import(file('static/twin/paver_geometry.js'));
const { yardPaverLayout } = await import(file('static/twin/paver_path.js'));
const { PAVER_DEFAULTS } = await import(file('static/twin/paver_layout.js'));

const square = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
const near = (a, b, tol = 2e-5) => assert.ok(Math.abs(a - b) < tol, `${a} != ${b}`);
const bounds = g => { g.computeBoundingBox(); return g.boundingBox; };
const parts = (plan, pad, edge = 0) => {
  const rows = [];
  buildPadEdge(plan, pad, edge, (geometry, part, role, slot) => rows.push({ geometry, part, role, slot }));
  return rows;
};
const makePad = (height = 3, stair = { riser_in: 7, tread_in: 11, treads: true }, poly = square(0, 0, 10, 8)) => ({
  id: 'pad',
  polygon: poly,
  height,
  blend: 0,
  edges: poly.map((_, i) => i ? { edge: 'sharp' } : { edge: 'sharp', stair: { ...stair } }),
});
const makePlan = (pad, hardscape = []) => ({
  units: 'ft',
  materials: {},
  buildings: [],
  site: { terraces: [pad], hardscape },
});

// 1. Auto, no hardscape: lift is 0 / null, geometry identical to flush manual 0 and baseline positions.
{
  const padAuto = makePad(3);
  const planAuto = makePlan(padAuto);
  assert.deepEqual(stairTopLift(planAuto, padAuto, 0), { inches: 0, source: null });
  const autoRows = parts(planAuto, padAuto);
  const autoTreads = autoRows.filter(r => r.part === 'tread');
  assert.equal(autoTreads.length, 6);
  near(bounds(autoTreads[0].geometry).max.y, 3);

  const padZero = makePad(3, { riser_in: 7, tread_in: 11, treads: true, above_in: 0 });
  const zeroRows = parts(makePlan(padZero), padZero);
  assert.equal(autoRows.length, zeroRows.length);
  for (let i = 0; i < autoRows.length; i++) {
    assert.equal(autoRows[i].part, zeroRows[i].part);
    assert.deepEqual(autoRows[i].geometry.attributes.position.array, zeroRows[i].geometry.attributes.position.array,
      'Auto with no hardscape is byte-identical to flush geometry');
  }
}

// 2. Auto with a concrete slab touching the top edge (flush and within 0.25 ft):
//    top tread equals pad.height + 0.3, and step count follows the larger drop.
for (const y0 of [0, 0.2]) {
  const pad = makePad(3.4);
  const flushRows = parts(makePlan(pad), pad);
  assert.equal(flushRows.filter(r => r.part === 'tread').length, 6, '3.4 ft at 7 in is 6 steps flush');

  const slab = { id: 'patio', polygon: square(1, y0, 9, 6), material: 'concrete' };
  const plan = makePlan(pad, [slab]);
  assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 3.6, source: 'patio' });
  const rows = parts(plan, pad);
  const treads = rows.filter(r => r.part === 'tread');
  assert.equal(treads.length, 7, '3.7 ft at 7 in adds a step');
  near(bounds(treads[0].geometry).max.y, 3.4 + 0.3);
}

// 3. Auto with a non-paver path touching the top edge: source is 'path', top is pad.height + 0.3.
{
  const pad = makePad(3);
  const path = { id: 'walk', kind: 'path', points: [[5, 0.1], [5, 7]], width: 4, material: 'patio_concrete' };
  const plan = makePlan(pad, [path]);
  assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 3.6, source: 'path' });
  const treads = parts(plan, pad).filter(r => r.part === 'tread');
  near(bounds(treads[0].geometry).max.y, 3.3);
}

// 4. Auto with pavers (with and without curb): top equals real paverGeometry stone top, curbs don't count.
for (const edging of ['none', 'curb']) {
  const pad = makePad(3);
  const pavers = {
    id: 'paver-walk',
    kind: 'path',
    points: [[5, 0], [5, 7]],
    width: 4,
    material: 'paving',
    edging,
    pavers: { ...PAVER_DEFAULTS },
  };
  const plan = makePlan(pad, [pavers]);
  const geo = paverGeometry(plan, pavers, yardPaverLayout(pavers));
  const stoneTop = bounds(geo).max.y;
  const lift = stairTopLift(plan, pad, 0);
  assert.equal(lift.source, 'pavers');
  near(lift.inches, (stoneTop - pad.height) * 12);
  const treads = parts(plan, pad).filter(r => r.part === 'tread');
  near(bounds(treads[0].geometry).max.y, stoneTop);
}

// 5. Highest matching surface wins when both pavers and a concrete slab touch the edge.
{
  const pad = makePad(3);
  const pavers = { id: 'pavers', kind: 'path', points: [[2, 0], [2, 6]], width: 3, material: 'paving', pavers: { ...PAVER_DEFAULTS } };
  const slab = { id: 'patio', polygon: square(5, 0, 9, 6), material: 'concrete' };
  const plan = makePlan(pad, [pavers, slab]);
  assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 3.6, source: 'patio' });
}

// 6. Manual above_in: 0 with a touching slab -> flush (manual wins).
{
  const pad = makePad(3, { riser_in: 7, tread_in: 11, treads: true, above_in: 0 });
  const slab = { id: 'patio', polygon: square(0, 0, 10, 8), material: 'concrete' };
  const plan = makePlan(pad, [slab]);
  assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 0, source: 'manual' });
  const treads = parts(plan, pad).filter(r => r.part === 'tread');
  assert.equal(treads.length, 6);
  near(bounds(treads[0].geometry).max.y, 3);
}

// 7. Manual above_in: 12, no hardscape -> top is +1 ft, step count increases.
{
  const pad = makePad(3, { riser_in: 7, tread_in: 11, treads: true, above_in: 12 });
  const plan = makePlan(pad);
  assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 12, source: 'manual' });
  const treads = parts(plan, pad).filter(r => r.part === 'tread');
  assert.equal(treads.length, 7, '4 ft at 7 in gives 7 steps');
  near(bounds(treads[0].geometry).max.y, 4);
}

// 8. Non-touching slab on the pad (> 0.25 ft away), walkway below the stair on low ground,
//    and elevated slab (> 0.05 ft off pad) stay flush.
{
  const pad = makePad(3);
  for (const [label, h] of [
    ['distant slab on pad', { id: 'far', polygon: square(1, 0.5, 9, 6), material: 'concrete' }],
    ['walkway below stair', { id: 'low', polygon: square(0, -6, 10, 0), material: 'concrete' }],
    ['raised slab off pad', { id: 'high', polygon: square(0, 0, 10, 8), elevation: 0.5, material: 'concrete' }],
  ]) {
    const plan = makePlan(pad, [h]);
    assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 0, source: null }, label);
    near(bounds(parts(plan, pad).find(r => r.part === 'tread').geometry).max.y, 3);
  }
}

// 9. Slab within 0.05 ft elevation tolerance counts and uses its actual top.
{
  const pad = makePad(3);
  const plan = makePlan(pad, [{ id: 'patio', polygon: square(0, 0, 10, 8), elevation: 0.04, material: 'concrete' }]);
  const lift = stairTopLift(plan, pad, 0);
  assert.equal(lift.source, 'patio');
  near(lift.inches, 4.08);
  near(bounds(parts(plan, pad).find(r => r.part === 'tread').geometry).max.y, 3.34);
}

// 10. Railing's top end follows the lifted top (both Auto and manual).
{
  const pad = makePad(3, { riser_in: 7, tread_in: 11, treads: true, rail: { style: 'pickets', height_in: 36 } });
  const autoPlan = makePlan(pad, [{ id: 'patio', polygon: square(0, 0, 10, 8), material: 'concrete' }]);
  const autoRails = parts(autoPlan, pad).filter(r => r.part === 'rail');
  const autoBox = new THREE.Box3();
  for (const r of autoRails) autoBox.union(bounds(r.geometry));
  near(autoBox.max.y, 3.3 + 3);

  pad.edges[0].stair.above_in = 12;
  const manRails = parts(makePlan(pad), pad).filter(r => r.part === 'rail');
  const manBox = new THREE.Box3();
  for (const r of manRails) manBox.union(bounds(r.geometry));
  near(manBox.max.y, 4 + 3);
}

// 11. Bake key: touching slab polygon/elevation and above_in invalidate retaining_walls;
//     unrelated slab does not. Incremental buildYard rebuilds the stair when the patio moves.
{
  const pad = makePad(3);
  const touching = { id: 'patio', polygon: square(0, 0, 10, 8), material: 'concrete' };
  const unrelated = { id: 'far', polygon: square(30, 30, 40, 40), material: 'concrete' };
  const plan1 = makePlan(pad, [touching, unrelated]);
  const k1 = yardPartKeys(plan1, input.kit, 'low').retaining_walls;

  const movedAway = structuredClone(plan1);
  movedAway.site.hardscape[0].polygon = square(0, 2, 10, 8);
  assert.notEqual(yardPartKeys(movedAway, input.kit, 'low').retaining_walls, k1,
    'moving touching slab off the stair edge changes retaining_walls key');

  const raisedElev = structuredClone(plan1);
  raisedElev.site.hardscape[0].elevation = 0.04;
  assert.notEqual(yardPartKeys(raisedElev, input.kit, 'low').retaining_walls, k1,
    'changing touching slab elevation changes retaining_walls key');

  const farEdited = structuredClone(plan1);
  farEdited.site.hardscape[1].polygon = square(35, 35, 45, 45);
  farEdited.site.hardscape[1].elevation = 0.5;
  assert.equal(yardPartKeys(farEdited, input.kit, 'low').retaining_walls, k1,
    'editing an unrelated slab leaves retaining_walls key unchanged');

  const manualZero = structuredClone(plan1);
  manualZero.site.terraces[0].edges[0].stair.above_in = 0;
  const kZero = yardPartKeys(manualZero, input.kit, 'low').retaining_walls;
  assert.notEqual(kZero, k1, 'setting above_in changes retaining_walls key');
  const manualTwelve = structuredClone(manualZero);
  manualTwelve.site.terraces[0].edges[0].stair.above_in = 12;
  assert.notEqual(yardPartKeys(manualTwelve, input.kit, 'low').retaining_walls, kZero,
    'changing above_in changes retaining_walls key');

  const y1 = await buildYard(plan1, input.kit, 'low');
  const y2 = await buildYard(movedAway, input.kit, 'low', { previous: y1.group });
  const maxStairY = g => {
    let hi = -Infinity;
    g.traverse(o => {
      if (o.isMesh && o.userData.yardPart === 'retaining_walls') hi = Math.max(hi, bounds(o.geometry).max.y);
    });
    return hi;
  };
  near(maxStairY(y1.group), 3.3);
  near(maxStairY(y2.group), 3.0);
}

console.log('Passed: stairTopLift, Auto patio/path/pavers/flush, manual override, railing lift and retaining_walls bake key');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    args = {
        'root': ROOT.as_posix(),
        'kit': kit,
        'manifest': json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8')),
    }
    code, output = run_node(DRIVER, args)
    print(output)
    sys.exit(code or 0)
