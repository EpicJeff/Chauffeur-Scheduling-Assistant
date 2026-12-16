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
const { buildPadEdge, stairTopLift, padStairFall, _stairTopLiftStats } = await import(file('static/twin/pad_edge_geometry.js'));
const { buildYard, yardPartKeys } = await import(file('static/twin/twin_yard.js'));
const { paverGeometry } = await import(file('static/twin/paver_geometry.js'));
const { yardPaverLayout } = await import(file('static/twin/paver_path.js'));
const { PAVER_DEFAULTS } = await import(file('static/twin/paver_layout.js'));
const { groundAt } = await import(file('static/twin/twin_ground.js'));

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

// Regression: an interior mark peak must find the touching patio slab.
{
 const pad=makePad(3,undefined,square(0,0,10,10));
 const plan=makePlan(pad,[{id:'patio',kind:'patio',polygon:pad.polygon}]);
 plan.site.grade_marks=[{kind:'point',points:[[3,0]],heights:[5],blends:[1.5]}];
 assert.deepEqual(stairTopLift(plan,pad,0),{inches:3.6,source:'patio'});
 const treads=parts(plan,pad).filter(r=>r.part==='tread');
 near(bounds(treads[0].geometry).max.y,groundAt(plan,3,1e-5)+.3,.05);
}
// Regression: a reached degenerate edge has no frame, but still has corner heights.
{
 const pad=makePad(3,undefined,[[0,0],[0,0],[10,10],[0,10]]),plan=makePlan(pad);
 plan.site.grade_marks=[{kind:'point',points:[[0,0]],heights:[5],blends:[2]}];
 assert.equal(padStairFall(pad,0,plan),0);
}
// A lower marked patio carries its stair top and changes the flight count.
{
 const pad=makePad(3),patio={id:'patio',kind:'patio',polygon:pad.polygon,material:'patio_concrete'};
 const plain=makePlan(pad,[patio]),plan={...plain,site:{...plain.site,grade_marks:[
  {kind:'line',points:[[-2,1],[12,1]],heights:[1,1],blends:[2,2]}]}};
 const treads=parts(plan,pad).filter(r=>r.part==='tread');
 const top=groundAt(plan,5,1e-5)+.3,low=groundAt(plan,5,-1e-5);
 near(bounds(treads[0].geometry).max.y,top+.25/12,.001);
 assert.ok(Math.abs(bounds(treads[0].geometry).max.y-top)<.05,'top meets shaped patio slab');
 assert.equal(treads.length,Math.max(1,Math.ceil((top-low)/(7/12))),'count follows actual inside/outside fall');
 assert.ok(treads.length<parts(plain,pad).filter(r=>r.part==='tread').length);
 near(padStairFall(pad,0,plan),0);
 const far={...plain,site:{...plain.site,grade_marks:[{kind:'point',points:[[100,100]],heights:[-4],blends:[2]}]}};
 const frozen=parts(plain,pad),unchanged=parts(far,pad);
 assert.equal(frozen.length,unchanged.length);
 frozen.forEach((r,i)=>assert.deepEqual(r.geometry.attributes.position.array,unchanged[i].geometry.attributes.position.array,'far mark leaves stair bytes unchanged'));
}
// Real yard terrain and stair solids must close the pad face, including when
// the earth skirt is suppressed and the stair has no outer blocks or treads.
for (const height of [3, .5]) for (const treads of [true, false]) for (const lifted of [false, true]) {
  const pad = makePad(height, {treads});
  const patio = {id:'patio', polygon:square(0,0,10,8), material:'concrete'};
  const plan = makePlan(pad, lifted ? [patio] : []);
  const top0 = height + stairTopLift(plan,pad,0).inches/12;
  near(top0, height + (lifted ? .3 : 0));
  const riser = top0 / Math.max(1,Math.ceil(top0/(7/12)));
  const yard = await buildYard(plan,input.kit,'low');
  yard.group.updateMatrixWorld(true);
  const triangles=[], levels=new Set([0,height-.04]);
  yard.group.traverse(o=>{
    if(!o.isMesh || !['terrain','retaining_walls'].includes(o.userData.yardPart)) return;
    const p=o.geometry.attributes.position, ids=o.geometry.index?.array || Array.from({length:p.count},(_,i)=>i);
    const points=Array.from({length:p.count},(_,i)=>new THREE.Vector3().fromBufferAttribute(p,i).applyMatrix4(o.matrixWorld));
    for(const v of points) {
      if(v.y>=0 && v.y<=height-.04) levels.add(v.y);
      if(o.userData.yardPart==='retaining_walls' && v.z>1e-6)
        assert.ok(v.y<=top0-riser+1e-6,'outside stair solids stay below the first riser');
    }
    for(let i=0;i<ids.length;i+=3) triangles.push(Array.from(ids.slice(i,i+3),id=>points[id]));
  });
  assert.ok(triangles.length,'real yard emits terrain and retaining solids');
  const sorted=[...levels].sort((a,b)=>a-b);
  const heights=[...sorted,...sorted.slice(1).map((y,i)=>(y+sorted[i])/2)];
  for(const u of [0,.125,2.3,5,7.7,9.875,10]) for(const y of heights) {
    const hit=new THREE.Vector3();
    // Independently transformed Float32 boxes can differ at a shared seam by
    // a few ulps. Allow 1e-6 ft there, far below any physical riser gap.
    assert.ok([0,-1e-6,1e-6].some(dy=>{
      const ray=new THREE.Ray(new THREE.Vector3(u,y+dy,20),new THREE.Vector3(0,0,-1));
      return triangles.some(t=>ray.intersectTriangle(...t,false,hit) && Math.abs(hit.z)<2e-5);
    }),
      `pad face closed at u=${u}, y=${y}, height=${height}, treads=${treads}, lifted=${lifted}`);
  }
}
console.log('PASS real yard pad-face closure and outside-height bounds: treaded/plain, one-riser and Auto patio lift');

// 1. Auto, no hardscape: lift is 0 / null, geometry identical to flush manual 0
//    with the approved inset-top geometry pinned below.
{
  const padAuto = makePad(3);
  const planAuto = makePlan(padAuto);
  assert.deepEqual(stairTopLift(planAuto, padAuto, 0), { inches: 0, source: null });
  const autoRows = parts(planAuto, padAuto);
  const autoTreads = autoRows.filter(r => r.part === 'tread');
  assert.equal(autoTreads.length, 6);
  near(bounds(autoTreads[0].geometry).max.y, .25/12 + 3);

  const padZero = makePad(3, { riser_in: 7, tread_in: 11, treads: true, above_in: 0 });
  const zeroRows = parts(makePlan(padZero), padZero);
  assert.equal(autoRows.length, zeroRows.length);
  for (let i = 0; i < autoRows.length; i++) {
    assert.equal(autoRows[i].part, zeroRows[i].part);
    assert.deepEqual(autoRows[i].geometry.attributes.position.array, zeroRows[i].geometry.attributes.position.array,
      'Auto with no hardscape is byte-identical to flush geometry');
  }

  // Inset body/top plus five outside blocks; nothing extends the surface outline.
  const basePlain = [
    { part: 'riser', count: 24, min: [0, -0.5, -0.916667], max: [10, 2.895833, 0] },
    { part: 'tread', count: 24, min: [0, 2.895833, -0.916667], max: [10, 3.020833, 0] },
    { part: 'riser', count: 24, min: [0, -0.5, 0], max: [10, 2.375, 0.916667] },
    { part: 'tread', count: 24, min: [-0.083333, 2.375, 0], max: [10.083334, 2.5, 1] },
    { part: 'riser', count: 24, min: [0, -0.5, 0.916667], max: [10, 1.875, 1.833333] },
    { part: 'tread', count: 24, min: [-0.083333, 1.875, 0.916667], max: [10.083334, 2, 1.916667] },
    { part: 'riser', count: 24, min: [0, -0.5, 1.833333], max: [10, 1.375, 2.75] },
    { part: 'tread', count: 24, min: [-0.083333, 1.375, 1.833333], max: [10.083334, 1.5, 2.833333] },
    { part: 'riser', count: 24, min: [0, -0.5, 2.75], max: [10, 0.875, 3.666667] },
    { part: 'tread', count: 24, min: [-0.083333, 0.875, 2.75], max: [10.083334, 1, 3.75] },
    { part: 'riser', count: 24, min: [0, -0.5, 3.666667], max: [10, 0.375, 4.583333] },
    { part: 'tread', count: 24, min: [-0.083333, 0.375, 3.666667], max: [10.083334, 0.5, 4.666667] },
  ];
  assert.equal(autoRows.length, basePlain.length, 'inset body/slab and five outer block/tread pairs');
  for (let i = 0; i < basePlain.length; i++) {
    const b = bounds(autoRows[i].geometry);
    assert.equal(autoRows[i].part, basePlain[i].part);
    assert.equal(autoRows[i].geometry.attributes.position.count, basePlain[i].count);
    for (const [got, want] of [
      [b.min.x, basePlain[i].min[0]], [b.min.y, basePlain[i].min[1]], [b.min.z, basePlain[i].min[2]],
      [b.max.x, basePlain[i].max[0]], [b.max.y, basePlain[i].max[1]], [b.max.z, basePlain[i].max[2]],
    ]) near(got, want);
  }

  // Railed Auto stair starts one riser down and ends on the shortened flight.
  const padRail = makePad(3, { riser_in: 7, tread_in: 11, treads: true, rail: { style: 'pickets', height_in: 36 } });
  const railRows = parts(makePlan(padRail), padRail);
  assert.equal(railRows.filter(r => r.part === 'tread').length, 6);
  assert.equal(railRows.filter(r => r.part === 'riser').length, 6);
  near(bounds(railRows.find(r => r.part === 'tread').geometry).max.y, .25/12 + 3);
  const railBox = new THREE.Box3();
  for (const r of railRows.filter(r => r.part === 'rail')) railBox.union(bounds(r.geometry));
  near(railBox.min.x, 0.041667);
  near(railBox.min.y, 0);
  near(railBox.min.z, 0.041667);
  near(railBox.max.x, 9.958333);
  near(railBox.max.y, 5.5);
  near(railBox.max.z, 4.541667);
}

// 2. Auto with a concrete slab touching the top edge (flush and within 0.25 ft):
//    top tread is 1/4 in above pad.height + 0.3, and step count follows the larger drop.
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
  near(bounds(treads[0].geometry).max.y, .25/12 + 3.4 + 0.3);
}

// 3. Auto with a non-paver path touching the top edge: source is 'path', top is pad.height + 0.3.
{
  const pad = makePad(3);
  const path = { id: 'walk', kind: 'path', points: [[5, 0.1], [5, 7]], width: 4, material: 'patio_concrete' };
  const plan = makePlan(pad, [path]);
  assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 3.6, source: 'path' });
  const treads = parts(plan, pad).filter(r => r.part === 'tread');
  near(bounds(treads[0].geometry).max.y, .25/12 + 3.3);
}

// 4. Auto with pavers (with and without curb): top is 1/4 in above real paverGeometry stone top, curbs don't count.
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
  near(bounds(treads[0].geometry).max.y, .25/12 + stoneTop);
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
  near(bounds(treads[0].geometry).max.y, .25/12 + 3);
}

// 7. Manual above_in: 12, no hardscape -> top is +1 ft, step count increases.
{
  const pad = makePad(3, { riser_in: 7, tread_in: 11, treads: true, above_in: 12 });
  const plan = makePlan(pad);
  assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 12, source: 'manual' });
  const treads = parts(plan, pad).filter(r => r.part === 'tread');
  assert.equal(treads.length, 7, '4 ft at 7 in gives 7 steps');
  near(bounds(treads[0].geometry).max.y, .25/12 + 4);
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
    near(bounds(parts(plan, pad).find(r => r.part === 'tread').geometry).max.y, .25/12 + 3);
  }
}

// 9. Slab within 0.05 ft elevation tolerance counts and uses its actual top.
{
  const pad = makePad(3);
  const plan = makePlan(pad, [{ id: 'patio', polygon: square(0, 0, 10, 8), elevation: 0.04, material: 'concrete' }]);
  const lift = stairTopLift(plan, pad, 0);
  assert.equal(lift.source, 'patio');
  near(lift.inches, 4.08);
  near(bounds(parts(plan, pad).find(r => r.part === 'tread').geometry).max.y, .25/12 + 3.34);
}

// 10. Railing's top end follows the lifted top (both Auto and manual).
{
  const pad = makePad(3, { riser_in: 7, tread_in: 11, treads: true, rail: { style: 'pickets', height_in: 36 } });
  const autoPlan = makePlan(pad, [{ id: 'patio', polygon: square(0, 0, 10, 8), material: 'concrete' }]);
  const autoRails = parts(autoPlan, pad).filter(r => r.part === 'rail');
  const autoBox = new THREE.Box3();
  for (const r of autoRails) autoBox.union(bounds(r.geometry));
  near(autoBox.max.y, 3.3 - 3.3/6 + 3);

  pad.edges[0].stair.above_in = 12;
  const manRails = parts(makePlan(pad), pad).filter(r => r.part === 'rail');
  const manBox = new THREE.Box3();
  for (const r of manRails) manBox.union(bounds(r.geometry));
  near(manBox.max.y, 4 - 4/7 + 3);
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
  near(maxStairY(y1.group), 3.3 + .25/12);
  near(maxStairY(y2.group), 3.0 + .25/12);
}

// 12. Regression: slab running past both ends of the stair edge, 0.2 ft inside the pad.
//     Previously failed because closestOnSegment returned a flat tuple that was mis-destructured.
{
  const pad = makePad(3);
  const slab = { id: 'wide-patio', polygon: [[-1, 0.2], [11, 0.2], [11, 6], [-1, 6]], elevation: 0, material: 'concrete' };
  const plan = makePlan(pad, [slab]);
  assert.deepEqual(stairTopLift(plan, pad, 0), { inches: 3.6, source: 'patio' });
  const treads = parts(plan, pad).filter(r => r.part === 'tread');
  near(bounds(treads[0].geometry).max.y, .25/12 + 3.3);
}

// 13. Early AABB bailout: far-away level-paver path skips yardPaverLayout and the stone loop,
//     bounds cache hits on repeat calls, and a long touching path skips distant stones.
{
  const pad = makePad(3);
  const farPavers = {
    id: 'far-level-pavers',
    kind: 'path',
    points: [[40, 40], [60, 40]],
    width: 4,
    material: 'paving',
    pavers: { ...PAVER_DEFAULTS, lay: 'level' },
  };
  const farPlan = makePlan(pad, [farPavers]);

  _stairTopLiftStats.reset();
  assert.deepEqual(stairTopLift(farPlan, pad, 0), { inches: 0, source: null });
  assert.equal(_stairTopLiftStats.boundMisses, 1, 'first call computes piece bound');
  assert.equal(_stairTopLiftStats.boundHits, 0);
  assert.equal(_stairTopLiftStats.pieceSkips, 1, 'far level-paver path bails out on piece AABB');
  assert.equal(_stairTopLiftStats.layoutCalls, 0, 'far level-paver path never calls yardPaverLayout');
  assert.equal(_stairTopLiftStats.stoneScans, 0, 'far level-paver path never enters the stone loop');
  assert.equal(_stairTopLiftStats.stoneSkips, 0);

  _stairTopLiftStats.reset();
  assert.deepEqual(stairTopLift(farPlan, pad, 0), { inches: 0, source: null });
  assert.equal(_stairTopLiftStats.boundMisses, 0, 'second call reuses cached WeakMap bound');
  assert.equal(_stairTopLiftStats.boundHits, 1);
  assert.equal(_stairTopLiftStats.pieceSkips, 1);
  assert.equal(_stairTopLiftStats.layoutCalls, 0);
  assert.equal(_stairTopLiftStats.stoneScans, 0);

  const longPavers = {
    id: 'long-level-pavers',
    kind: 'path',
    points: [[5, 0], [5, 30]],
    width: 5,
    material: 'paving',
    pavers: { ...PAVER_DEFAULTS, lay: 'level' },
  };
  const longPlan = makePlan(pad, [longPavers]);
  const totalStones = yardPaverLayout(longPavers).pavers.length;
  assert.ok(totalStones > 10, 'long path has many stones');

  _stairTopLiftStats.reset();
  const longLift = stairTopLift(longPlan, pad, 0);
  assert.equal(longLift.source, 'pavers');
  assert.equal(_stairTopLiftStats.layoutCalls, 1);
  assert.ok(_stairTopLiftStats.stoneScans > 0, 'touching stones are scanned');
  assert.ok(_stairTopLiftStats.stoneSkips > 0, 'distant stones in a touching path are skipped by stone AABB');
  assert.ok(_stairTopLiftStats.stoneScans < totalStones, 'only near-edge stones reach touchingSamples');
}

// 14. Level pavers touching the stair on gently sloped ground under the pad edge:
//     lift equals the paverGeometry top at the touching stone's centre.
{
  const pad = makePad(3);
  const slope = {
    id: 'gentle-slope',
    polygon: square(0, 6, 10, 14),
    height: 3.08,
    blend: 8,
    edges: square(0, 6, 10, 14).map(() => ({ edge: 'slope' })),
  };
  const levelPavers = {
    id: 'level-paver-walk',
    kind: 'path',
    points: [[5, 0], [5, 7]],
    width: 4,
    material: 'paving',
    pavers: { ...PAVER_DEFAULTS, lay: 'level', length_in: 24, width_in: 12 },
  };
  const plan = {
    units: 'ft',
    materials: {},
    buildings: [],
    site: { terraces: [pad, slope], hardscape: [levelPavers] },
  };
  const layout = yardPaverLayout(levelPavers);
  const touchingStones = layout.pavers.filter(s => s.polygon.some(p => p[1] <= 0.25 + 1e-6));
  assert.ok(touchingStones.length > 0, 'level-paver path has stones touching edge 0');

  // Verify the ground actually slopes up from edge 0 (y=0) to the touching stone's centre.
  const c = touchingStones[0].centre;
  assert.ok(groundAt(plan, c[0], c[1]) > groundAt(plan, c[0], 0) + 0.005,
    'ground slopes gently under the touching stone');

  const touchingGeo = paverGeometry(plan, levelPavers, { ...layout, pavers: touchingStones });
  const stoneTop = bounds(touchingGeo).max.y;
  const lift = stairTopLift(plan, pad, 0);
  assert.equal(lift.source, 'pavers');
  near(lift.inches, (stoneTop - pad.height) * 12);

  // Confirm lay:'level' differs from lay:'ground' on the same sloped edge.
  const groundPavers = { ...levelPavers, id: 'ground-paver-walk', pavers: { ...levelPavers.pavers, lay: 'ground' } };
  const groundLift = stairTopLift({ ...plan, site: { ...plan.site, hardscape: [groundPavers] } }, pad, 0);
  assert.equal(groundLift.source, 'pavers');
  assert.ok(lift.inches > groundLift.inches + 0.05,
    `level paver lift (${lift.inches}) uses higher stone centre than ground-following edge sample (${groundLift.inches})`);

  const treads = parts(plan, pad).filter(r => r.part === 'tread');
  near(bounds(treads[0].geometry).max.y, .25/12 + stoneTop);
}

// 15. Regression: hardscapeBound must contain every paver stone, including:
//     (a) whole stones wider than the authored path width,
//     (b) stepping layouts whose width comes from the rotated stone,
//     (c) sharp mitred bends where stones extend past the pulled-back inner mitre by > 1 diagonal.
{
  const pad = makePad(3);
  const wideWholePath = {
    id: 'wide-whole-pavers',
    kind: 'path',
    points: [[0, 2], [10, 2]],
    width: 1,
    elevation: 0,
    pavers: {
      layout: 'grid',
      length_in: 24,
      width_in: 48,
      gap_in: 3,
      rotation: 0,
      edge: 'whole',
      joint: 'grass',
      lay: 'level',
    },
  };
  const wholePlan = makePlan(pad, [wideWholePath]);
  assert.deepEqual(stairTopLift(wholePlan, pad, 0), { inches: 1, source: 'pavers' });

  const steppingPath = {
    id: 'wide-stepping-pavers',
    kind: 'path',
    points: [[0, 2.2], [10, 2.2]],
    width: 0.5,
    elevation: 0,
    pavers: {
      layout: 'stepping',
      length_in: 24,
      width_in: 48,
      gap_in: 6,
      rotation: 30,
      edge: 'cut',
      joint: 'grass',
      lay: 'level',
    },
  };
  const steppingPlan = makePlan(pad, [steppingPath]);
  assert.deepEqual(stairTopLift(steppingPlan, pad, 0), { inches: 1, source: 'pavers' });

  // Mitred bend: pathSurfacePolygons pulls the inner mitre back to maxX ~15.17 while
  // paverLayout places stones out to x ~18.66 (> 3.4 ft past surfBox with diag = 1.41 ft).
  const bendPoly = [[18.66, -20], [18.66, 0], [0, 0], [0, -20]];
  const bendPad = makePad(3, { riser_in: 7, tread_in: 11, treads: true }, bendPoly);
  const bendPath = {
    id: 'mitred-bend-pavers',
    kind: 'path',
    points: [[0, 0], [10, -17.320508], [10.1732, -17.2205]],
    width: 20,
    corner: 'mitred',
    smooth: false,
    elevation: 0,
    pavers: {
      layout: 'grid',
      length_in: 12,
      width_in: 12,
      gap_in: 0,
      rotation: 0,
      edge: 'cut',
      joint: 'grass',
      lay: 'level',
    },
  };
  const bendPlan = makePlan(bendPad, [bendPath]);
  assert.deepEqual(stairTopLift(bendPlan, bendPad, 0), { inches: 1, source: 'pavers' });
}

// 16. Ground-laid pavers must test actual stone polygons from layout.pavers, not the authored path strip:
//     (a) wide whole stones on a narrow path that reach edge 0,
//     (b) stepping stones whose stone footprint reaches edge 0,
//     (c) stepping stones where the authored strip touches the stair edge only in a gap between stones.
{
  const pad = makePad(3);
  const wideWholeGround = {
    id: 'wide-whole-ground-pavers',
    kind: 'path',
    points: [[0, 2], [10, 2]],
    width: 1,
    elevation: 0,
    pavers: {
      layout: 'grid',
      length_in: 24,
      width_in: 48,
      gap_in: 3,
      rotation: 0,
      edge: 'whole',
      joint: 'grass',
      lay: 'ground',
    },
  };
  assert.deepEqual(stairTopLift(makePlan(pad, [wideWholeGround]), pad, 0), { inches: 1, source: 'pavers' });

  const steppingGroundReach = {
    id: 'stepping-ground-reach',
    kind: 'path',
    points: [[0, 2.2], [10, 2.2]],
    width: 0.5,
    elevation: 0,
    pavers: {
      layout: 'stepping',
      length_in: 24,
      width_in: 48,
      gap_in: 6,
      rotation: 30,
      edge: 'cut',
      joint: 'grass',
      lay: 'ground',
    },
  };
  assert.deepEqual(stairTopLift(makePlan(pad, [steppingGroundReach]), pad, 0), { inches: 1, source: 'pavers' });

  // Stepping stones along the pad front where stair edge 1 ([3,0]->[5,0]) sits strictly
  // in the 4 ft gap between stone 0 (x in [0,2]) and stone 1 (x in [6,8]). The authored
  // path strip (x in [0,10], y in [0,1]) touches edge 1 directly, but no stone does.
  const gapPoly = [[0, 0], [3, 0], [5, 0], [10, 0], [10, 8], [0, 8]];
  const gapPad = {
    id: 'gap-pad',
    polygon: gapPoly,
    height: 3,
    blend: 0,
    edges: gapPoly.map((_, i) => i === 1 ? { edge: 'sharp', stair: { riser_in: 7, tread_in: 11, treads: true } } : { edge: 'sharp' }),
  };
  const steppingGroundGap = {
    id: 'stepping-ground-gap',
    kind: 'path',
    points: [[0, 0.5], [10, 0.5]],
    width: 1,
    elevation: 0,
    pavers: {
      layout: 'stepping',
      length_in: 24,
      width_in: 12,
      gap_in: 48,
      rotation: 0,
      edge: 'whole',
      joint: 'grass',
      lay: 'ground',
    },
  };
  const gapLayout = yardPaverLayout(steppingGroundGap);
  assert.ok(gapLayout.pavers.length >= 2, 'stepping gap path lays multiple stones');
  assert.deepEqual(stairTopLift(makePlan(gapPad, [steppingGroundGap]), gapPad, 1), { inches: 0, source: null });
}

console.log('Passed: stairTopLift, Auto patio/path/pavers/flush, manual override, railing lift, regression, AABB bailout, level pavers on slope and retaining_walls bake key');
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
