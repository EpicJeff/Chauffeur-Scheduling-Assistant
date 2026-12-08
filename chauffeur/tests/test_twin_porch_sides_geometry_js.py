"""Porch sides geometry: framed screens, railings, mullions, beams, gaps and batching.

docs/design/porch-options.md (Piece 1), docs/design/porch-options-plan.md (Task 2).
Runs twin_generator.js under Node via twin_live_node_rig.run().
"""
import json
import os
from pathlib import Path
import sys

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_live_node_rig import run

DRIVER = r"""
const { buildTwin, buildingKey } = await import(file('static/twin/twin_generator.js'));
const { PORCH_SIDES } = await import(file('static/twin/porch_sides.js'));
const { BEAM_DEPTH } = await import(file('static/twin/porch_beams.js'));
const { structurePatch } = await import(file('static/twin/structure_patch.js'));

const square = (x, y, X, Y) => [[x, y], [X, y], [X, Y], [x, Y]];
const near = (a, b, tol = 1e-4, msg = '') =>
  assert.ok(Math.abs(a - b) <= tol, `${msg ? msg + ': ' : ''}${a} != ${b} (tol ${tol})`);
const hash = value => createHash('sha256').update(value).digest('hex');

const kit = config.kit;

function makePlan({
  floor = 3,
  porchRect = [0, -8, 16, 0],
  columns = [
    { at: [0.25, -7.75], size: 0.5 },
    { at: [8, -7.75], size: 0.5 },
    { at: [15.75, -7.75], size: 0.5 },
    { at: [0.25, -0.25], size: 0.5 },
    { at: [15.75, -0.25], size: 0.5 },
  ],
  sides = undefined,
  screened = undefined,
  stairs = [],
  porchBeam = undefined,
  roofKind = 'gable',
  roofPitch = 4,
  roofPlate = 12,
  roofLowSide = 'y0',
} = {}) {
  const [x0, y0, x1, y1] = porchRect;
  const polygon = square(x0, y0, x1, y1);
  const room = {
    id: 'p1', kind: 'porch', level: 'L1', polygon, floor_offset_ft: 0, flat_ceiling: true,
    ...(porchBeam !== undefined ? { porch_beam: porchBeam } : {}),
  };
  const po = {
    id: 'p1', level: 'L1', polygon, floor, columns,
    foundation: { type: 'solid' },
    ...(stairs.length ? { stairs } : {}),
    ...(sides !== undefined ? { sides } : {}),
    ...(screened !== undefined ? { screened } : {}),
    ...(porchBeam !== undefined ? { porch_beam: porchBeam } : {}),
  };
  const b = {
    id: 'b', position: [0, 0], rotation: 0, base: 0, materials: {},
    levels: [{ id: 'L1', elevation: floor, ceiling: 9, outline: square(0, 0, Math.max(20, x1), 12) }],
    walls: [
      { id: 'w0', level: 'L1', from: [0, 0], to: [Math.max(20, x1), 0], height: 9, thickness: 0.5, exterior: true, kind: 'solid' },
    ],
    rooms: [room],
    openings: [],
    roof: {
      sections: [
        {
          id: 'porch-roof', roof: 'porch-roof', level: 'L1', kind: roofKind,
          rect: [x0, y0, x1, y1], plate: roofPlate, pitch: roofPitch, ridge: 'y',
          low_side: roofLowSide, overhang: 1,
        },
      ],
    },
    porches: [po],
    stairs: [], anchors: [], items: [], fixtures: [],
  };
  return { units: 'ft', materials: {}, buildings: [b], site: { terraces: [] } };
}

async function build(plan, opts = {}) {
  const out = buildTwin(plan, kit, 'low', opts);
  await out.ready;
  return out;
}

function renderMeshes(out) {
  const list = [];
  out.root.traverse(o => {
    if (o.isMesh && !o.layers.isEnabled(31)) list.push(o);
  });
  return list;
}

function porchPartObjects(out, id = 'p1') {
  return (out.pickObjects.get(`b:${id}`)?.userData.partObjects || []).map(p => p.object);
}

function sidePartObjects(out, id = 'p1') {
  return porchPartObjects(out, id).filter(o => o.userData.part === 'porch_sides');
}

// Extract vertices in building-local plan feet [x, y, z] from a BufferGeometry.
function vertsOf(geometry) {
  const p = geometry.attributes.position, out = [];
  for (let i = 0; i < p.count; i++) out.push([p.getX(i), -p.getZ(i), p.getY(i)]);
  return out;
}

// Split a non-indexed box-merged geometry into individual boxes (36 verts = 12 tris each)
// and return each box's [minX, maxX, minY, maxY, minZ, maxZ].
function boxesOf(geometry) {
  const verts = vertsOf(geometry);
  assert.equal(verts.length % 36, 0, `expected box multiples of 36 verts, got ${verts.length}`);
  const boxes = [];
  for (let i = 0; i < verts.length; i += 36) {
    const slice = verts.slice(i, i + 36);
    boxes.push({
      minX: Math.min(...slice.map(v => v[0])), maxX: Math.max(...slice.map(v => v[0])),
      minY: Math.min(...slice.map(v => v[1])), maxY: Math.max(...slice.map(v => v[1])),
      minZ: Math.min(...slice.map(v => v[2])), maxZ: Math.max(...slice.map(v => v[2])),
    });
  }
  return boxes;
}

function porchPositionsDigest(out) {
  const rows = [];
  for (const o of renderMeshes(out)) {
    const p = o.geometry.attributes.position;
    for (const r of o.userData.snapRanges || []) {
      if (r.pieceId === 'p1' || r.parentPieceId === 'p1') {
        rows.push([
          r.pieceId, r.kind, r.part || '', r.bakePart || '', o.material.name,
          Array.from(p.array.slice(r.start * 3, (r.start + r.count) * 3)),
        ]);
      }
    }
  }
  return hash(JSON.stringify(rows));
}

function snapParts(out, partName) {
  const rows = [];
  for (const o of renderMeshes(out)) {
    const p = o.geometry.attributes.position;
    for (const r of o.userData.snapRanges || []) {
      if ((r.part || r.bakePart) === partName) {
        const verts = [];
        for (let i = r.start; i < r.start + r.count; i++) verts.push([p.getX(i), -p.getZ(i), p.getY(i)]);
        rows.push({ r, verts, material: o.material.name });
      }
    }
  }
  return rows;
}

const F = PORCH_SIDES.frameFaceFt;
const D = PORCH_SIDES.frameDepthFt;

// ---------------------------------------------------------------------------
// 1. Open porch: no porch_sides meshes, byte-identical digest to baseline
// ---------------------------------------------------------------------------
{
  const openPlan = makePlan();
  const openOut = await build(openPlan, { editableLevel: 'b:L1' });
  assert.equal(sidePartObjects(openOut).length, 0, 'open porch has no porch_sides meshes');
  const digest = porchPositionsDigest(openOut);
  if (config.openBaseline) {
    assert.equal(digest, config.openBaseline, `open porch positions digest changed: ${digest}`);
  } else {
    console.log('OPEN_BASELINE_DIGEST ' + digest);
  }
  console.log('PASS open porch: no porch_sides meshes, positions digest intact');
}

// ---------------------------------------------------------------------------
// 2. Screened + pickets: plate, mid rail, top rail at beam bottom, mullions,
//    screen pane, lower pickets, no house side, stair gap + end stiles
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    stairs: [{ at: [12, -8], width_ft: 4 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const parts = sidePartObjects(out);
  assert.equal(parts.length, 3, 'screened/pickets emits 3 merged meshes: frame, lower, screen');
  const frameObj = parts.find(o => o.userData.bakePart === 'porch-sides-frame');
  const lowerObj = parts.find(o => o.userData.bakePart === 'porch-sides-lower');
  const screenObj = parts.find(o => o.userData.bakePart === 'porch-sides-screen');
  assert.ok(frameObj && lowerObj && screenObj, 'frame, lower and screen meshes exist');
  for (const o of parts) {
    assert.equal(o.userData.part, 'porch_sides');
    assert.equal(o.userData.pieceId, 'p1');
  }
  assert.equal(frameObj.material.name, 'trim', 'default frame uses column/trim material');
  assert.equal(lowerObj.material.name, 'black_metal', 'default lower uses stair rail black_metal');
  assert.equal(screenObj.material.name, 'screen', 'default screen uses screen look');
  assert.equal(screenObj.material.transparent, true, 'screen is transparent');
  assert.equal(screenObj.castShadow, false, 'screen stays shadowless');

  const floor = 3, midTop = floor + 36 / 12, midBot = midTop - F;
  const beamRows = snapParts(out, 'porch-beam');
  assert.ok(beamRows.length >= 3, 'porch has porch-beam meshes');
  const frontBeam = beamRows.find(row => Math.max(...row.verts.map(v => v[1])) < -7);
  assert.ok(frontBeam, 'front porch beam exists');
  const beamBottom = Math.min(...frontBeam.verts.map(v => v[2]));
  const topBot = beamBottom - F, plateTop = floor + F;

  const frameBoxes = boxesOf(frameObj.geometry);
  // No frame member on the house wall side (y ≈ 0).
  const onHouseSide = frameBoxes.filter(bx => bx.minY > -0.3 && bx.maxY > -0.05 && (bx.maxX - bx.minX) > 1);
  assert.equal(onHouseSide.length, 0, 'no frame geometry on house wall side');

  // No frame, lower, or screen geometry inside the 4 ft stair gap x in (10, 14) on y = -8.
  for (const [label, obj] of [['frame', frameObj], ['lower', lowerObj], ['screen', screenObj]]) {
    const insideGap = vertsOf(obj.geometry).filter(([x, y]) => y < -7.5 && x > 10 + 1e-4 && x < 14 - 1e-4);
    assert.equal(insideGap.length, 0, `${label} must not enter stair gap [10, 14]`);
  }

  // Front bay 1: x in [0.5, 7.75] (width 7.25 ft > 6 -> 1 mullion).
  const frontBay1 = frameBoxes.filter(bx => bx.minY < -7.8 && bx.maxX <= 7.8 && bx.minX >= 0.45);
  const plates = frontBay1.filter(bx => Math.abs(bx.minZ - floor) < 1e-4 && Math.abs(bx.maxZ - plateTop) < 1e-4);
  const midRails = frontBay1.filter(bx => Math.abs(bx.maxZ - midTop) < 1e-4 && Math.abs(bx.minZ - midBot) < 1e-4);
  const topRails = frontBay1.filter(bx => Math.abs(bx.maxZ - beamBottom) < 1e-4 && Math.abs(bx.minZ - topBot) < 1e-4);
  const mullions = frontBay1.filter(bx => Math.abs(bx.minZ - plateTop) < 1e-4 && Math.abs(bx.maxZ - topBot) < 1e-4);
  assert.equal(plates.length, 1, 'front bay 1 has 1 bottom plate');
  assert.equal(topRails.length, 1, 'front bay 1 has 1 top rail meeting beam bottom');
  assert.equal(mullions.length, 1, 'front bay 1 (7.25 ft) has 1 mullion');
  assert.equal(midRails.length, 2, 'front bay 1 mid rail splits cleanly around mullion');
  near(topRails[0].maxZ, beamBottom, 1e-4, 'top rail top meets beam bottom');
  near(midRails[0].maxZ, midTop, 1e-4, 'mid rail top at rail_in/12');
  near(mullions[0].maxX - mullions[0].minX, F, 1e-4, 'mullion width 3.5 in');
  near(mullions[0].maxY - mullions[0].minY, D, 1e-4, 'mullion depth 1.5 in');

  // End stiles flush with the stair gap edges x=10 (right end of [8.25, 10]) and x=14 (left end of [14, 15.5]).
  const leftGapStile = frameBoxes.find(bx => bx.minY < -7.8 && Math.abs(bx.maxX - 10) < 1e-4 && Math.abs(bx.minZ - floor) < 1e-4 && Math.abs(bx.maxZ - beamBottom) < 1e-4);
  const rightGapStile = frameBoxes.find(bx => bx.minY < -7.8 && Math.abs(bx.minX - 14) < 1e-4 && Math.abs(bx.minZ - floor) < 1e-4 && Math.abs(bx.maxZ - beamBottom) < 1e-4);
  assert.ok(leftGapStile, 'stile flush with left edge of stair gap (x=10)');
  assert.ok(rightGapStile, 'stile flush with right edge of stair gap (x=14)');
  near(leftGapStile.maxX - leftGapStile.minX, F, 1e-4, 'stile width 3.5 in');

  // Screen pane sits strictly between mid rail top and top rail bottom.
  const screenZs = vertsOf(screenObj.geometry).map(v => v[2]);
  near(Math.min(...screenZs), midTop, 1e-4, 'screen pane bottom meets mid rail top');
  near(Math.max(...screenZs), topBot, 1e-4, 'screen pane top meets top rail bottom');

  // Lower pickets sit on plate top (buildRailing bottom rail has 3 in sweep clearance when sub-bays <= 4 ft)
  // and reach mid rail underside.
  const lowerZs = vertsOf(lowerObj.geometry).map(v => v[2]);
  const sweep = Math.min(3 / 12, (midBot - plateTop) * 0.15);
  assert.ok(Math.min(...lowerZs) >= plateTop - 1e-4 && Math.min(...lowerZs) <= plateTop + sweep + 1e-4,
    `lower pickets stand on plate top (got minZ=${Math.min(...lowerZs)}, plateTop=${plateTop})`);
  near(Math.max(...lowerZs), midBot, 1e-4, 'lower pickets meet mid rail underside');

  console.log('PASS screened/pickets: plate, mid rail, top rail at beam bottom, stair gap, stiles, screen & pickets');
}

// ---------------------------------------------------------------------------
// 3. Exact mullion counts for 5.5 ft (0), 8 ft (1) and 13 ft (2) clear bays
// ---------------------------------------------------------------------------
{
  for (const [clearFt, wantMullions] of [[5.5, 0], [8.0, 1], [13.0, 2]]) {
    const span = clearFt + 0.5; // two 0.5 ft posts centered at x=0 and x=span -> clear bay = clearFt
    const plan = makePlan({
      porchRect: [0, -6, span, 0],
      columns: [
        { at: [0, -6], size: 0.5 },
        { at: [span, -6], size: 0.5 },
        { at: [0, 0], size: 0.5 },
        { at: [span, 0], size: 0.5 },
      ],
      sides: { type: 'screened', lower: 'screen', skip: [[0, -3], [span, -3]] },
    });
    const out = await build(plan, { editableLevel: 'b:L1' });
    const frameObj = sidePartObjects(out).find(o => o.userData.bakePart === 'porch-sides-frame');
    const frontBeam = snapParts(out, 'porch-beam').find(row => Math.max(...row.verts.map(v => v[1])) < -5);
    assert.ok(frontBeam, 'front beam exists for mullion test');
    const floor = 3, plateTop = floor + F, topBot = Math.min(...frontBeam.verts.map(v => v[2])) - F;
    const mullions = boxesOf(frameObj.geometry).filter(bx =>
      Math.abs(bx.minZ - plateTop) < 1e-4 && Math.abs(bx.maxZ - topBot) < 1e-4);
    assert.equal(mullions.length, wantMullions, `${clearFt} ft bay should have ${wantMullions} mullions, got ${mullions.length}`);
  }
  console.log('PASS mullion counts: 5.5 ft -> 0, 8 ft -> 1, 13 ft -> 2');
}

// ---------------------------------------------------------------------------
// 4. Screened without porch beam uses lower of bay-end topAt (sloped shed roof)
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    porchRect: [0, -8, 10, 0],
    columns: [
      { at: [0.25, -7.75], size: 0.5 },
      { at: [9.75, -7.75], size: 0.5 },
      { at: [0.25, -0.25], size: 0.5 },
      { at: [9.75, -0.25], size: 0.5 },
    ],
    porchBeam: false,
    roofKind: 'shed',
    roofPitch: 6,
    roofPlate: 11,
    roofLowSide: 'y0',
    sides: { type: 'screened', lower: 'screen', skip: [[0, -4], [10, -4]] },
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const frameObj = sidePartObjects(out).find(o => o.userData.bakePart === 'porch-sides-frame');
  const maxZ = Math.max(...vertsOf(frameObj.geometry).map(v => v[2]));
  // On shed roof low_side y0, plate=11 at y=-8, roof height at y=-8 is ~11 - ROOF_THICKNESS + 0.05 (~10.55)
  assert.ok(maxZ > 10 && maxZ < 11.2, `no-beam top rail follows sloped topAt, got ${maxZ}`);
  console.log('PASS no-beam sloped roof top rail follows bay-end topAt');
}

// ---------------------------------------------------------------------------
// 5. Screened knee wall, screened lower screen, railing (no plate, cap at rail_in)
// ---------------------------------------------------------------------------
{
  // Knee wall
  const kneePlan = makePlan({ sides: { type: 'screened', rail_in: 36, lower: 'knee_wall' } });
  const kneeOut = await build(kneePlan, { editableLevel: 'b:L1' });
  const kneeParts = sidePartObjects(kneeOut);
  const kneeObj = kneeParts.find(o => o.userData.bakePart === 'porch-sides-knee');
  assert.ok(kneeObj, 'knee_wall emits porch-sides-knee mesh');
  assert.equal(kneeParts.find(o => o.userData.bakePart === 'porch-sides-lower'), undefined, 'knee_wall emits no picket lower mesh');
  assert.equal(kneeObj.material.name, 'siding', 'default knee wall uses building siding');
  const kneeVerts = vertsOf(kneeObj.geometry);
  near(Math.min(...kneeVerts.map(v => v[2])), 3 + F, 1e-4, 'knee wall sits on plate top');
  near(Math.max(...kneeVerts.map(v => v[2])), 6 - F, 1e-4, 'knee wall reaches mid rail underside');
  const frontKneeYs = kneeVerts.filter(([x, y]) => x > 1 && x < 15 && y < -7).map(v => v[1]);
  near(Math.max(...frontKneeYs) - Math.min(...frontKneeYs), PORCH_SIDES.kneeDepthFt, 1e-4, 'knee wall depth is 3.5 in');

  // Lower screen
  const lowScreenPlan = makePlan({ sides: { type: 'screened', rail_in: 36, lower: 'screen' } });
  const lowScreenOut = await build(lowScreenPlan, { editableLevel: 'b:L1' });
  const lowScreenParts = sidePartObjects(lowScreenOut);
  assert.equal(lowScreenParts.length, 2, 'screened/screen emits only frame + screen');
  const scrObj = lowScreenParts.find(o => o.userData.bakePart === 'porch-sides-screen');
  const scrZs = vertsOf(scrObj.geometry).map(v => v[2]);
  const lowScreenBeamBottom = Math.min(...snapParts(lowScreenOut, 'porch-beam').flatMap(row => row.verts.map(v => v[2])));
  near(Math.min(...scrZs), 3 + F, 1e-4, 'lower screen reaches down to plate top');
  near(Math.max(...scrZs), lowScreenBeamBottom - F, 1e-4, 'upper screen reaches up to top rail bottom');

  // Screened cable and panel lowers
  for (const style of ['cable', 'panel']) {
    const styleOut = await build(makePlan({ sides: { type: 'screened', rail_in: 36, lower: style } }), { editableLevel: 'b:L1' });
    const low = sidePartObjects(styleOut).find(o => o.userData.bakePart === 'porch-sides-lower');
    assert.ok(low, `screened/${style} emits lower mesh`);
    assert.equal(low.material.name, 'black_metal');
    const zs = vertsOf(low.geometry).map(v => v[2]);
    assert.ok(Math.min(...zs) >= 3 + F - 1e-4 && Math.max(...zs) <= 6 - F + 1e-4, `${style} stays between plate top and mid rail bottom`);
  }

  // Railing (no plate, cap at rail_in=40, pickets stand on floor)
  const railPlan = makePlan({ sides: { type: 'railing', rail_in: 40, lower: 'pickets' } });
  const railOut = await build(railPlan, { editableLevel: 'b:L1' });
  const railParts = sidePartObjects(railOut);
  assert.equal(railParts.length, 2, 'railing emits frame (cap) + lower only, no screen');
  assert.equal(railParts.find(o => o.userData.bakePart === 'porch-sides-screen'), undefined);
  const capObj = railParts.find(o => o.userData.bakePart === 'porch-sides-frame');
  const picketsObj = railParts.find(o => o.userData.bakePart === 'porch-sides-lower');
  const capTop = 3 + 40 / 12, capBot = capTop - F;
  const capBoxes = boxesOf(capObj.geometry);
  // Every cap box has maxZ === capTop and minZ === capBot (all corners have posts so no stiles needed, no plate).
  for (const bx of capBoxes) {
    near(bx.maxZ, capTop, 1e-4, 'railing cap top at rail_in/12');
    near(bx.minZ, capBot, 1e-4, 'railing has no bottom plate');
  }
  const picketZs = vertsOf(picketsObj.geometry).map(v => v[2]);
  near(Math.min(...picketZs), 3, 1e-4, 'railing pickets stand directly on porch floor');
  near(Math.max(...picketZs), capBot, 1e-4, 'railing pickets meet cap underside');

  console.log('PASS knee wall, lower screen, and railing (cap at rail_in, no plate)');
}

// ---------------------------------------------------------------------------
// 6. Skip point leaves that side empty
// ---------------------------------------------------------------------------
{
  const plan = makePlan({ sides: { type: 'screened', lower: 'pickets', skip: [[16, -4]] } });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const eastVerts = sidePartObjects(out).flatMap(o => vertsOf(o.geometry))
    .filter(([x, y]) => x > 15.8 && y > -7.5 && y < -0.5);
  assert.equal(eastVerts.length, 0, 'skipped east side has no porch_sides geometry');
  const westVerts = sidePartObjects(out).flatMap(o => vertsOf(o.geometry))
    .filter(([x, y]) => x < 0.2 && y > -7.5 && y < -0.5);
  assert.ok(westVerts.length > 0, 'unskipped west side still has porch_sides geometry');
  console.log('PASS skip point leaves that side empty');
}

// ---------------------------------------------------------------------------
// 7. Draw count budget (frame batches with posts = +0, screen +1, pickets +1, knee +1)
// ---------------------------------------------------------------------------
{
  const baseDraws = renderMeshes(await build(makePlan(), { editableLevel: 'b:L1' })).length;
  const screenOnlyDraws = renderMeshes(await build(makePlan({ sides: { type: 'screened', lower: 'screen' } }), { editableLevel: 'b:L1' })).length;
  const screenedPicketsDraws = renderMeshes(await build(makePlan({ sides: { type: 'screened', lower: 'pickets' } }), { editableLevel: 'b:L1' })).length;
  const screenedKneeDraws = renderMeshes(await build(makePlan({ sides: { type: 'screened', lower: 'knee_wall' } }), { editableLevel: 'b:L1' })).length;
  const railingDraws = renderMeshes(await build(makePlan({ sides: { type: 'railing', lower: 'pickets' } }), { editableLevel: 'b:L1' })).length;
  const customFrameDraws = renderMeshes(await build(makePlan({
    sides: { type: 'screened', lower: 'screen', materials: { frame: { id: 'black_metal' } } },
  }), { editableLevel: 'b:L1' })).length;

  assert.equal(screenOnlyDraws, baseDraws + 1, `screened/screen: frame +0, screen +1 (got ${screenOnlyDraws} vs ${baseDraws})`);
  assert.equal(screenedPicketsDraws, baseDraws + 2, `screened/pickets: frame +0, screen +1, pickets +1 (got ${screenedPicketsDraws} vs ${baseDraws})`);
  assert.equal(screenedKneeDraws, baseDraws + 2, `screened/knee_wall: frame +0, screen +1, knee +1 (got ${screenedKneeDraws} vs ${baseDraws})`);
  assert.equal(railingDraws, baseDraws + 1, `railing/pickets: cap +0, pickets +1 (got ${railingDraws} vs ${baseDraws})`);
  assert.equal(customFrameDraws, baseDraws + 2, `custom frame splits from post batch (+1)`);
  console.log(`PASS draw budget: base=${baseDraws}, screened/screen=${screenOnlyDraws} (+1), screened/pickets=${screenedPicketsDraws} (+2), screened/knee=${screenedKneeDraws} (+2), railing=${railingDraws} (+1)`);
}

// ---------------------------------------------------------------------------
// 8. Legacy screened: true draws the screened/screen form
// ---------------------------------------------------------------------------
{
  const legacyOut = await build(makePlan({ screened: true }), { editableLevel: 'b:L1' });
  const explicitOut = await build(makePlan({ sides: { type: 'screened', lower: 'screen' } }), { editableLevel: 'b:L1' });
  assert.equal(porchPositionsDigest(legacyOut), porchPositionsDigest(explicitOut),
    'legacy screened: true produces identical geometry to sides:{type:screened, lower:screen}');
  console.log('PASS legacy screened: true matches screened/screen');
}

// ---------------------------------------------------------------------------
// 9. Patch scope (structure_patch.js), screenKey, and buildingKey invalidation
// ---------------------------------------------------------------------------
{
  const p0 = makePlan();
  const p1 = makePlan({ sides: { type: 'screened', lower: 'pickets' } });
  const scope = structurePatch(p0.buildings[0], p1.buildings[0]);
  assert.ok(scope, 'structurePatch recognizes porch sides edit');
  assert.equal(scope.fallback, null, 'sides edit patches in place without fallback');
  assert.ok(scope.porches.has('p1'), 'porch p1 is in patch scope');

  const out = await build(p1, { editableLevel: 'b:L1' });
  const model = out.buildings.get('b').model.postGeometry.get('p1');
  const po = p1.buildings[0].porches[0];
  const k0 = model.screenKey(po);
  const movedEdgePost = structuredClone(po);
  movedEdgePost.columns[1].at = [6, -7.75];
  assert.notEqual(model.screenKey(movedEdgePost), k0, 'screenKey changes when a post on a run moves');
  const addedInterior = structuredClone(po);
  addedInterior.columns.push({ at: [8, -4], size: 0.5 });
  assert.equal(model.screenKey(addedInterior), k0, 'screenKey ignores interior post off runs');
  const changedSides = structuredClone(po);
  changedSides.sides = { type: 'railing', rail_in: 36, lower: 'pickets' };
  assert.notEqual(model.screenKey(changedSides), k0, 'screenKey changes when sides record changes');

  const kMat0 = buildingKey(p1, p1.buildings[0], kit, 'low');
  const p2 = makePlan({ sides: { type: 'screened', lower: 'pickets', materials: { lower: { id: 'trim' } } } });
  const kMat1 = buildingKey(p2, p2.buildings[0], kit, 'low');
  assert.notEqual(kMat0, kMat1, 'sides material slot change invalidates buildingKey');
  console.log('PASS structure_patch scope, screenKey, and buildingKey invalidation');
}
"""

OPEN_BASELINE = 'ca0a12d5939fca4c77ffd29b1688cf978a88e9fda28c5c48b6fa4edff14ca997'

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'kit': kit, 'openBaseline': OPEN_BASELINE}, timeout=90))
