"""Porch fireplace geometry and fire: inset/bump-out body, surround/upper split,
firebox recess, mantel, hearth, model firebox, fire effect synthesis, picking,
draw budget, and structure patch scope.

docs/design/porch-options.md (Piece 3), docs/design/porch-options-plan.md (Task 10).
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
const { disposeObject } = await import(file('static/twin/twin_library.js'));
const { PORCH_FIREPLACE } = await import(file('static/twin/porch_fireplaces.js'));
const { structurePatch } = await import(file('static/twin/structure_patch.js'));
const { buildEffects, effectsKey } = await import(file('static/twin/effects/index.js'));
const { fireEffectEmitters } = await import(file('static/twin/live/emitters.js'));

// Build a minimal real glTF JSON firebox insert (1.0 m x 0.8 m x 0.4 m) centred in X/Z, bottom at Y=0.
function makeFireboxGltf() {
  const bodyGeo = new THREE.BoxGeometry(1.0, 0.8, 0.4).translate(0, 0.4, 0).toNonIndexed();
  const pos = new Float32Array(bodyGeo.attributes.position.array);
  const mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < pos.length; i += 3) for (let c = 0; c < 3; c++) {
    mn[c] = Math.min(mn[c], pos[i + c]); mx[c] = Math.max(mx[c], pos[i + c]);
  }
  const buf = Buffer.from(pos.buffer);
  const uri = 'data:application/octet-stream;base64,' + buf.toString('base64');
  bodyGeo.dispose();
  return {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ name: 'insert', mesh: 0 }],
    materials: [
      { name: 'model-firebox-body', pbrMetallicRoughness: { baseColorFactor: [0.15, 0.14, 0.14, 1], metallicFactor: 0.4, roughnessFactor: 0.6 } },
    ],
    meshes: [
      { name: 'insert', primitives: [{ attributes: { POSITION: 0 }, material: 0 }] },
    ],
    buffers: [{ uri, byteLength: buf.byteLength }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: pos.byteLength }],
    accessors: [{ bufferView: 0, componentType: 5126, count: pos.length / 3, type: 'VEC3', min: mn, max: mx }],
  };
}
globalThis.ProgressEvent ||= class ProgressEvent extends Event {
  constructor(type, init = {}) { super(type, init); Object.assign(this, init); }
};
const fireboxGltfText = JSON.stringify(makeFireboxGltf());
const deferredFetches = new Map();
const origFetch = globalThis.fetch;
globalThis.fetch = async (url, init) => {
  const s = typeof url === 'string' ? url : url?.url || String(url);
  for (const [name, gate] of deferredFetches) {
    if (s.includes(name)) {
      gate.started?.();
      await gate.promise;
      return new Response(fireboxGltfText, { status: 200, headers: { 'content-type': 'model/gltf+json' } });
    }
  }
  if (s.includes('firebox-model')) {
    return new Response(fireboxGltfText, { status: 200, headers: { 'content-type': 'model/gltf+json' } });
  }
  if (s.includes('/api/house/models/')) {
    return new Response('{}', { status: 404 });
  }
  return origFetch(url, init);
};

const square = (x, y, X, Y) => [[x, y], [X, y], [X, Y], [x, Y]];
const near = (a, b, tol = 1e-4, msg = '') =>
  assert.ok(Math.abs(a - b) <= tol, `${msg ? msg + ': ' : ''}${a} != ${b} (tol ${tol})`);
const nearOk = (a, b, tol = 1e-4) => Math.abs(a - b) <= tol;

const kit = config.kit;

function makePlan({
  floor = 3,
  porchRect = [0, -8, 16, 0],
  columns = [
    { at: [0.25, -7.75], size: 0.5 },
    { at: [15.75, -7.75], size: 0.5 },
    { at: [0.25, -0.25], size: 0.5 },
    { at: [15.75, -0.25], size: 0.5 },
  ],
  sides = undefined,
  fireplaces = [],
  foundation = { type: 'solid' },
  porchBeam = undefined,
  flatCeiling = true,
  roofKind = 'gable',
  roofPitch = 4,
  roofPlate = 12,
  roofLowSide = 'y0',
  roofOverhang = 1,
  buildingPos = [0, 0],
  buildingRot = 0,
  buildingBase = 0,
} = {}) {
  const [x0, y0, x1, y1] = porchRect;
  const polygon = square(x0, y0, x1, y1);
  const room = {
    id: 'p1', kind: 'porch', level: 'L1', polygon, floor_offset_ft: 0, flat_ceiling: flatCeiling,
    ...(porchBeam !== undefined ? { porch_beam: porchBeam } : {}),
  };
  const po = {
    id: 'p1', level: 'L1', polygon, floor, columns, flat_ceiling: flatCeiling,
    foundation,
    ...(fireplaces.length ? { fireplaces } : {}),
    ...(sides !== undefined ? { sides } : {}),
    ...(porchBeam !== undefined ? { porch_beam: porchBeam } : {}),
  };
  const b = {
    id: 'b', position: buildingPos, rotation: buildingRot, base: buildingBase, materials: {},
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
          low_side: roofLowSide, overhang: roofOverhang,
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
    if (o.isMesh && !o.layers.isEnabled(31) && !o.userData.effectFixture) list.push(o);
  });
  return list;
}

function triangleCount(out) {
  let n = 0;
  for (const o of renderMeshes(out)) {
    n += (o.geometry.index?.count ?? o.geometry.attributes.position?.count ?? 0) / 3;
  }
  return n;
}

function sidePartObjects(out, id = 'p1') {
  return (out.pickObjects.get(`b:${id}`)?.userData.partObjects || [])
    .map(p => p.object)
    .filter(o => o.userData.part === 'porch_sides');
}

function fireplacePartObjects(out, fpId = 'pfire:p1:0') {
  return (out.pickObjects.get(`b:${fpId}`)?.userData.partObjects || []).map(p => p.object);
}

function vertsOf(geometry) {
  const p = geometry.attributes.position, out = [];
  for (let i = 0; i < p.count; i++) out.push([p.getX(i), -p.getZ(i), p.getY(i)]);
  return out;
}

function boundsOf(verts) {
  return {
    minX: Math.min(...verts.map(v => v[0])), maxX: Math.max(...verts.map(v => v[0])),
    minY: Math.min(...verts.map(v => v[1])), maxY: Math.max(...verts.map(v => v[1])),
    minZ: Math.min(...verts.map(v => v[2])), maxZ: Math.max(...verts.map(v => v[2])),
  };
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

// ---------------------------------------------------------------------------
// 1. Inset fireplace on a screened porch: footprint inside the porch, top at
//    beam/ceiling bottom, side run gap filled by body, surround/upper split,
//    firebox recess, and picking as kind porch_fireplace.
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });

  // Fireplace occupies x in [5, 11], y in [-8, -6] (inside porch).
  // Side runs must NOT enter (5, 11) on south edge y = -8.
  for (const obj of sidePartObjects(out)) {
    const inside = vertsOf(obj.geometry).filter(([x, y]) => y < -7.5 && x > 5 + 1e-4 && x < 11 - 1e-4);
    assert.equal(inside.length, 0, `porch_sides (${obj.userData.bakePart}) must leave gap [5, 11] for fireplace`);
  }

  // Pick proxy & partObjects ownership.
  const proxy = out.pickObjects.get('b:pfire:p1:0');
  assert.ok(proxy, 'fireplace pick proxy b:pfire:p1:0 exists');
  assert.equal(proxy.userData.kind, 'porch_fireplace');
  assert.equal(proxy.userData.pieceId, 'pfire:p1:0');
  assert.equal(proxy.userData.parentPieceId, 'p1');
  assert.equal(proxy.userData.part, 'fireplace');

  const fpParts = fireplacePartObjects(out, 'pfire:p1:0');
  assert.ok(fpParts.length >= 3, `expected surround + upper + firebox parts, got ${fpParts.length}`);
  for (const o of fpParts) {
    assert.equal(o.userData.kind, 'porch_fireplace', 'every fireplace part has kind porch_fireplace');
    assert.equal(o.userData.pieceId, 'pfire:p1:0', 'every fireplace part has pieceId = fireplaceRef');
    assert.equal(o.userData.parentPieceId, 'p1', 'every fireplace part has parentPieceId = porch id');
    assert.equal(o.userData.part, 'fireplace', 'every fireplace part has part = fireplace');
  }

  // Merged render meshes preserve porch_fireplace snapRanges.
  const fpRanges = renderMeshes(out).flatMap(o => (o.userData.snapRanges || []).filter(r => r.pieceId === 'pfire:p1:0'));
  assert.ok(fpRanges.length >= 3, 'merged render meshes preserve porch_fireplace snapRanges');
  for (const r of fpRanges) {
    assert.equal(r.kind, 'porch_fireplace');
    assert.equal(r.parentPieceId, 'p1');
  }

  const surroundObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-surround');
  const upperObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  const fireboxObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-firebox');
  assert.ok(surroundObj && upperObj && fireboxObj, 'fireplace has surround, upper, and firebox meshes');
  assert.equal(fireboxObj.material.name, 'firebox', 'firebox back/floor uses plain firebox material');
  assert.equal(fireboxObj.material.map, null, 'firebox material has no texture');

  const sb = boundsOf(vertsOf(surroundObj.geometry));
  const ub = boundsOf(vertsOf(upperObj.geometry));
  const fb = boundsOf(vertsOf(fireboxObj.geometry));

  // Footprint is inside the porch: x in [5, 11], y in [-8, -6].
  near(sb.minX, 5, 1e-4, 'surround minX');
  near(sb.maxX, 11, 1e-4, 'surround maxX');
  near(sb.minY, -8, 1e-4, 'surround minY on porch edge');
  near(sb.maxY, -6, 1e-4, 'surround maxY 2 ft inside porch');
  near(sb.minZ, 3, 1e-4, 'inset surround starts at porch floor');
  near(sb.maxZ, 3 + 4.5, 1e-4, 'surround/upper split at floor + surround_ft (7.5)');

  const frontBeam = snapParts(out, 'porch-beam').find(row => Math.max(...row.verts.map(v => v[1])) < -7);
  assert.ok(frontBeam, 'front porch beam exists');
  const ceilingZ = Math.max(...frontBeam.verts.map(v => v[2]));

  // Upper continues from surroundTop to ceiling/beam top (flatCeilingZ).
  near(ub.minX, 5, 1e-4, 'upper minX');
  near(ub.maxX, 11, 1e-4, 'upper maxX');
  near(ub.minY, -8, 1e-4, 'upper minY');
  near(ub.maxY, -6, 1e-4, 'upper maxY');
  near(ub.minZ, 7.5, 1e-4, 'upper starts at surroundTop');
  near(ub.maxZ, ceilingZ, 1e-4, 'upper meets porch ceiling bottom');

  // Firebox recess: 3 ft wide (x in [6.5, 9.5]), 2.5 ft tall (z in [3, 5.5]), 16 in deep from face y=-6 -> y=-6 - 16/12 = -7.3333.
  near(fb.minX, 6.5, 1e-3, 'firebox minX');
  near(fb.maxX, 9.5, 1e-3, 'firebox maxX');
  near(fb.minY, -6 - 16 / 12, 1e-3, 'firebox back sits firebox.depth_ft behind face');
  near(fb.maxY, -6, 1e-3, 'firebox floor reaches front face');
  near(fb.maxZ, 3 + 2.5, 1e-3, 'firebox height matches frame.firebox.height_ft');

  // Verify no mantel or hearth when absent.
  assert.equal(fpParts.find(o => o.userData.bakePart === 'porch-fireplace-mantel'), undefined, 'no mantel when unset');
  assert.equal(fpParts.find(o => o.userData.bakePart === 'porch-fireplace-hearth'), undefined, 'no hearth when unset');
  console.log('PASS inset fireplace: footprint, ceiling top, side gap, surround/upper split, firebox recess, picking');
}

// ---------------------------------------------------------------------------
// 2. Surround height capped at wall height (no upper when surround_ft >= wall height)
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    roofPlate: 11, // flatCeilingZ = 10.75 -> wall height 7.75 ft
    fireplaces: [{ at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 12 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const fpParts = fireplacePartObjects(out, 'pfire:p1:0');
  const surroundObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-surround');
  const upperObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  assert.ok(surroundObj, 'surround exists');
  assert.equal(upperObj, undefined, 'no upper mesh when surround_ft caps at wall height');
  const frontBeam = snapParts(out, 'porch-beam').find(row => Math.max(...row.verts.map(v => v[1])) < -7);
  const ceilingZ = Math.max(...frontBeam.verts.map(v => v[2]));
  const sb = boundsOf(vertsOf(surroundObj.geometry));
  near(sb.maxZ, ceilingZ, 1e-4, 'surround height capped at ceiling/wall top');
  console.log('PASS surround capped at wall height');
}

// ---------------------------------------------------------------------------
// 3. Bump-out fireplace: body outside porch edge, down to grade, flat cap where uncovered
// ---------------------------------------------------------------------------
{
  // Shed porch roof sloping down to south eave y=-8 (plate 11, pitch 4, overhang 1 -> roof reaches y=-9, underside 10.4167).
  // Bump-out depth 3 ft -> y in [-11, -8], so y in [-11, -9] is uncovered by the roof!
  const plan = makePlan({
    floor: 3,
    roofKind: 'shed',
    roofPitch: 4,
    roofPlate: 11,
    roofLowSide: 'y0',
    roofOverhang: 1,
    fireplaces: [{ at: [8, -8], placement: 'bump_out', width_ft: 6, depth_ft: 3, surround_ft: 4.5 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const fpParts = fireplacePartObjects(out, 'pfire:p1:0');
  const surroundObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-surround');
  const upperObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-upper');
  assert.ok(surroundObj && upperObj, 'bump-out has surround and upper');
  const sb = boundsOf(vertsOf(surroundObj.geometry));
  const ub = boundsOf(vertsOf(upperObj.geometry));

  // Footprint is outside porch edge: y in [-11, -8].
  near(sb.minY, -11, 1e-4, 'bump-out extends 3 ft outside porch edge');
  near(sb.maxY, -8, 1e-4, 'bump-out inner face sits on porch edge y=-8');
  near(sb.minZ, 0, 1e-4, 'bump-out surround continues down to grade (z=0)');
  near(sb.maxZ, 3 + 4.5, 1e-4, 'bump-out surround ends at floor + surround_ft');

  // Uncovered portion y in [-11, -9] ends at porch eave height (roof underside at y=-9 = 11 - 4/12 - 0.25 = 10.4167) with a flat cap.
  const eaveUnderside = 11 - 4 / 12 - 0.25;
  const uncoveredUpperVerts = vertsOf(upperObj.geometry).filter(([, y]) => y <= -9 - 1e-3);
  assert.ok(uncoveredUpperVerts.length > 0, 'bump-out has upper geometry in uncovered zone');
  const uncoveredMaxZ = Math.max(...uncoveredUpperVerts.map(v => v[2]));
  near(uncoveredMaxZ, eaveUnderside, 1e-3, 'uncovered bump-out ends at porch eave height');
  // Must have upward-facing flat cap triangles in upper material at uncoveredMaxZ.
  const uPos = upperObj.geometry.attributes.position, uNorm = upperObj.geometry.attributes.normal;
  let flatCapTris = 0;
  for (let i = 0; i < uPos.count; i += 3) {
    const ny = uNorm.getY(i);
    const y0 = -uPos.getZ(i), y1 = -uPos.getZ(i + 1), y2 = -uPos.getZ(i + 2);
    const z0 = uPos.getY(i), z1 = uPos.getY(i + 1), z2 = uPos.getY(i + 2);
    if (ny > 0.99 && Math.min(y0, y1, y2) < -9.5 && nearOk(z0, eaveUnderside, 1e-3) && nearOk(z1, eaveUnderside, 1e-3) && nearOk(z2, eaveUnderside, 1e-3)) {
      flatCapTris++;
    }
  }
  assert.ok(flatCapTris >= 2, `uncovered bump-out has flat cap in upper material, got ${flatCapTris} tris`);
  // Never pokes above the roof (no chimney).
  assert.ok(ub.maxZ <= 11 - 0.25 + 1e-3, `bump-out stays under roof underside (${ub.maxZ})`);
  console.log('PASS bump-out fireplace: outside edge, down to grade, flat cap at eave height where uncovered');
}

// ---------------------------------------------------------------------------
// 4. Mantel and hearth: present only when set, exact height, overhang, depth, raise_in
// ---------------------------------------------------------------------------
{
  // 4a. Mantel + flush hearth (raise_in: 0 -> minimum 1.5 in proud of floor).
  const plan = makePlan({
    floor: 3,
    fireplaces: [{
      at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5,
      firebox: { width_in: 36, height_in: 30 },
      mantel: { height_in: 54, depth_in: 8, thick_in: 8 },
      hearth: { depth_in: 18, raise_in: 0 },
    }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const fpParts = fireplacePartObjects(out, 'pfire:p1:0');
  const mantelObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-mantel');
  const hearthObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-hearth');
  const surroundObj = fpParts.find(o => o.userData.bakePart === 'porch-fireplace-surround');
  assert.ok(mantelObj && hearthObj, 'mantel and hearth meshes exist when set');
  // Hearth defaults to surround material.
  assert.equal(hearthObj.material, surroundObj.material, 'hearth defaults to surround material');

  const mb = boundsOf(vertsOf(mantelObj.geometry));
  const mo = PORCH_FIREPLACE.mantelOverhangFt;
  near(mb.minX, 5 - mo, 1e-4, 'mantel minX includes overhang');
  near(mb.maxX, 11 + mo, 1e-4, 'mantel maxX includes overhang');
  near(mb.minY, -6, 1e-4, 'mantel back meets front face y=-6');
  near(mb.maxY, -6 + 8 / 12, 1e-4, 'mantel projects depth_in forward into porch');
  near(mb.maxZ, 3 + 54 / 12, 1e-4, 'mantel top at floor + height_in');
  near(mb.minZ, 3 + (54 - 8) / 12, 1e-4, 'mantel bottom at top - thick_in');

  const hb = boundsOf(vertsOf(hearthObj.geometry));
  const ho = PORCH_FIREPLACE.hearthOverhangFt;
  near(hb.minX, 6.5 - ho, 1e-4, 'hearth minX = firebox left - hearthOverhangFt');
  near(hb.maxX, 9.5 + ho, 1e-4, 'hearth maxX = firebox right + hearthOverhangFt');
  near(hb.minY, -6, 1e-4, 'hearth back meets front face y=-6');
  near(hb.maxY, -6 + 18 / 12, 1e-4, 'hearth projects depth_in into porch');
  near(hb.minZ, 3, 1e-4, 'hearth sits on porch floor');
  near(hb.maxZ, 3 + 1.5 / 12, 1e-4, 'flush hearth (raise_in=0) is 1.5 in proud of floor');

  // 4b. Raised hearth (raise_in: 12) raises hearth top and firebox base to floor + 1 ft.
  const raisedOut = await build(makePlan({
    floor: 3,
    fireplaces: [{
      at: [8, -8], placement: 'inset', width_ft: 6, depth_ft: 2, surround_ft: 4.5,
      hearth: { depth_in: 20, raise_in: 12 },
    }],
  }), { editableLevel: 'b:L1' });
  const rParts = fireplacePartObjects(raisedOut, 'pfire:p1:0');
  const rhb = boundsOf(vertsOf(rParts.find(o => o.userData.bakePart === 'porch-fireplace-hearth').geometry));
  const rfb = boundsOf(vertsOf(rParts.find(o => o.userData.bakePart === 'porch-fireplace-firebox').geometry));
  near(rhb.maxZ, 4, 1e-4, 'raised hearth top at floor + 12 in');
  near(rfb.minZ, 4, 0.02, 'firebox starts at raised hearth height');
  console.log('PASS mantel and hearth geometry (overhang, depth, flush 1.5 in min, raised hearth)');
}

// ---------------------------------------------------------------------------
// 5. Fire synthesis: built-in switch, no-switch on/off, building transform,
//    effectsKey invalidation, fireEffectEmitters
// ---------------------------------------------------------------------------
{
  // 5a. No switch + on: false -> no fixture.
  const offPlan = makePlan({
    floor: 3,
    fireplaces: [{ at: [8, -8], fire: { on: false } }],
  });
  assert.equal(buildEffects(offPlan), null, 'no switch + on:false synthesizes no fire effect');

  // 5b. No switch + on: true -> fire fixture with no entity, active in viewer.
  const onPlan = makePlan({
    floor: 3, buildingPos: [10, 20], buildingRot: 90, buildingBase: 2,
    fireplaces: [{ at: [8, -8], fire: { on: true } }],
  });
  const onFx = buildEffects(onPlan, { tier: 'low', editor: false });
  assert.ok(onFx && onFx.fixtures.length === 1, 'no switch + on:true synthesizes one fire fixture');
  const onRow = onFx.fixtures[0];
  assert.equal(onRow.fixture.id, 'pfire:p1:0#fire');
  assert.equal(onRow.fixture.type, 'fire');
  assert.equal(onRow.fixture.entity, undefined, 'no switch -> fixture has no entity');
  assert.ok(Array.isArray(onRow.path) && onRow.path.length === 2, 'built-in fire is a path row');
  // Verify building transform (pos [10,20], rot 90 deg, base 2) + porch floor 3 + logLine 4/12 applied:
  // Local centre of fire row: face=[8,-6], inward=[0,1], back=8/12 -> local [8, -6 - 8/12] = [8, -6.6667].
  // Rotated +90 deg: [-y, x] = [6.6667, 8] + [10, 20] = [16.6667, 28]. Z = base(2) + floor(3) + 4/12 = 5.3333.
  near(onRow.position[0], 10 + 6 + 8 / 12, 1e-3, 'rotated fire lot X');
  near(onRow.position[1], 20 + 8, 1e-3, 'rotated fire lot Y');
  near(onRow.position[2], 2 + 3 + 4 / 12, 1e-3, 'fire lot Z includes base + floor + logLine');
  onFx.update({}, true, 1);
  assert.equal(onRow.active, true, 'always-on fireplace burns even when HA is stale');

  // 5c. Linked switch: entity = fire.switch; viewer follows switch (stale/off -> off, on -> on); editor previews lit.
  const swPlan = makePlan({
    floor: 3,
    fireplaces: [{ at: [8, -8], fire: { switch: 'switch.porch_fire', on: false } }],
  });
  const swFx = buildEffects(swPlan, { tier: 'low', editor: false });
  assert.ok(swFx && swFx.fixtures.length === 1, 'linked switch synthesizes fire fixture');
  assert.equal(swFx.fixtures[0].fixture.entity, 'switch.porch_fire');
  swFx.update({}, false, 1);
  assert.equal(swFx.fixtures[0].active, false, 'missing switch state -> off');
  swFx.update({ 'switch.porch_fire': { state: 'on' } }, true, 2);
  assert.equal(swFx.fixtures[0].active, false, 'stale HA -> off');
  swFx.update({ 'switch.porch_fire': { state: 'on' } }, false, 3);
  assert.equal(swFx.fixtures[0].active, true, 'switch on -> lit');
  assert.equal(swFx.fixtures[0].group.visible, true, 'lit fire group visible');

  // Editor previews switched fire lit (existing editor rule).
  const edFx = buildEffects(swPlan, { tier: 'low', editor: true });
  edFx.update({}, true, 1);
  assert.equal(edFx.fixtures[0].active, true, 'editor previews linked-switch fire lit');

  // fireEffectEmitters emits warm light for fireplace fire.
  const emitters = fireEffectEmitters(swPlan, { 'switch.porch_fire': { state: 'on' } }, false, swFx.fixtures);
  assert.ok(emitters.length >= 1, 'fireEffectEmitters includes fireplace fire light');
  assert.equal(emitters[0].on, true, 'lit fireplace fire emits warm light');

  // effectsKey changes when fireplace fire changes.
  assert.notEqual(effectsKey(offPlan), effectsKey(onPlan), 'effectsKey changes when fire.on toggles');
  assert.notEqual(effectsKey(offPlan), effectsKey(swPlan), 'effectsKey changes when fire.switch is set');
  const swPlan2 = makePlan({
    floor: 3,
    fireplaces: [{ at: [8, -8], fire: { switch: 'switch.other_fire', on: false } }],
  });
  assert.notEqual(effectsKey(swPlan), effectsKey(swPlan2), 'effectsKey changes when fire.switch entity changes');

  // buildTwin also wires fireplace fire into out.effects.
  const twinOut = await build(onPlan, { editableLevel: 'b:L1' });
  assert.ok(twinOut.effects && twinOut.effects.fixtures.length === 1, 'buildTwin includes fireplace fire in out.effects');
  console.log('PASS fire synthesis: built-in switch, on/off, lot transform, emitters, effectsKey, buildTwin');
}

// ---------------------------------------------------------------------------
// 6. Model firebox: replaces built-in recess back/floor, keeps opening/recess sides,
//    mount anchor on opening back centre, fire anchors -> fire rows, no fire anchors -> no fire
// ---------------------------------------------------------------------------
{
  const savedBase = window.chfBase;
  window.chfBase = 'http://localhost/';
  try {
    // 6a. Model with NO fire anchors -> no fire, even with fire.on: true.
    kit.manifest = {
      'firebox-model-no-fire': {
        kind: 'model',
        files: { 'firebox-model-no-fire.gltf': {} },
        size: [1.0, 0.8, 0.4],
        anchors: [],
      },
      'firebox-model-with-fire': {
        kind: 'model',
        files: { 'firebox-model-with-fire.gltf': {} },
        size: [1.0, 0.8, 0.4],
        anchors: [
          { id: 'logs', kind: 'effect', effect: 'fire', at: [-0.25, 0.15, 0], to: [0.25, 0.15, 0], dir: [0, 1, 0] },
        ],
      },
    };
    const noFirePlan = makePlan({
      floor: 3,
      fireplaces: [{ at: [8, -8], model: 'firebox-model-no-fire', fire: { on: true } }],
    });
    const noFireOut = await build(noFirePlan, { editableLevel: 'b:L1' });
    const nfParts = fireplacePartObjects(noFireOut, 'pfire:p1:0');
    assert.equal(nfParts.find(o => o.userData.bakePart === 'porch-fireplace-firebox'), undefined, 'model firebox omits built-in recess back/floor');
    assert.ok(nfParts.find(o => o.userData.bakePart === 'porch-fireplace-surround'), 'model firebox keeps surround opening and recess sides');
    const modelMesh = nfParts.find(o => o.material.name === 'model-firebox-body');
    assert.ok(modelMesh, 'model firebox mesh installed in fireplace partObjects');
    const mb = boundsOf(vertsOf(modelMesh.geometry));
    // Fits opening [6.5, 9.5] x [3, 5.5], back mounted on opening back y = -6 - 16/12 = -7.3333.
    near(mb.minX, 6.5, 1e-3, 'model firebox minX fits opening');
    near(mb.maxX, 9.5, 1e-3, 'model firebox maxX fits opening');
    near(mb.minZ, 3, 1e-3, 'model firebox bottom fits floor');
    near(mb.maxZ, 5.5, 1e-3, 'model firebox top fits opening height');
    near(mb.minY, -6 - 16 / 12, 1e-3, 'model firebox back sits on opening back centre');
    assert.ok(mb.maxY <= -6 + 1e-3, 'model firebox stays inside recess depth');
    assert.equal(noFireOut.effects, null, 'model with no fire anchors produces no fire');

    // 6b. Model WITH a fire anchor -> fire row synthesized at anchor's world transform.
    const withFirePlan = makePlan({
      floor: 3,
      fireplaces: [{ at: [8, -8], model: 'firebox-model-with-fire', fire: { on: true } }],
    });
    const withFireOut = await build(withFirePlan, { editableLevel: 'b:L1' });
    assert.ok(withFireOut.effects && withFireOut.effects.fixtures.length === 1, 'model with fire anchor produces 1 fire fixture');
    const row = withFireOut.effects.fixtures[0];
    assert.equal(row.fixture.id, 'pfire:p1:0#logs');
    // Anchor at y=0.15 of 0.8 m model -> scaled by 2.5/0.8 = 0.46875 ft above floor 3 -> z = 3.46875.
    near(row.position[2], 3 + 0.15 * (2.5 / 0.8), 1e-3, 'model fire anchor Z matches fitted model height');
    near(row.position[0], 8, 1e-3, 'model fire anchor centred at x=8');
    assert.ok(row.position[1] < -6 && row.position[1] > -6 - 16 / 12, `model fire anchor Y inside firebox recess (${row.position[1]})`);

    // 6c. Late model load: installs once after deadline, installs nothing after dispose.
    const nativeSetTimeout = globalThis.setTimeout;
    const wait = ms => new Promise(r => nativeSetTimeout(r, ms));
    const deferAsset = filename => {
      let release, markStarted;
      const promise = new Promise(r => { release = r; });
      const startedPromise = new Promise(r => { markStarted = r; });
      deferredFetches.set(filename, { promise, started: markStarted });
      return { release, startedPromise };
    };
    globalThis.setTimeout = (fn, ms, ...args) => nativeSetTimeout(fn, ms === 15000 ? 15 : ms, ...args);
    try {
      const dispGate = deferAsset('firebox-model-disposed.gltf');
      kit.manifest['firebox-model-disposed'] = { kind: 'model', files: { 'firebox-model-disposed.gltf': {} }, size: [1, 0.8, 0.4], anchors: [] };
      const dispOut = await build(makePlan({ floor: 3, fireplaces: [{ at: [8, -8], model: 'firebox-model-disposed' }] }), { editableLevel: 'b:L1' });
      await dispGate.startedPromise;
      disposeObject(dispOut.root);
      const partsBefore = fireplacePartObjects(dispOut).length;
      dispGate.release();
      await wait(80);
      assert.equal(fireplacePartObjects(dispOut).length, partsBefore, 'late fireplace model after dispose installs nothing');
    } finally {
      globalThis.setTimeout = nativeSetTimeout;
      deferredFetches.clear();
    }
    console.log('PASS model firebox: fits opening, mount on back centre, fire anchors & no-anchor silence, dispose safety');
  } finally {
    kit.manifest = {};
    window.chfBase = savedBase;
  }
}

// ---------------------------------------------------------------------------
// 7. Draw budget: default fireplace +2 draws, ~150 triangles (report exact numbers)
// ---------------------------------------------------------------------------
{
  const baseOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
  }), { editableLevel: 'b:L1' });
  const fpOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8] }],
  }), { editableLevel: 'b:L1' });
  const fpFullOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8], mantel: { height_in: 54 }, hearth: { depth_in: 18 } }],
  }), { editableLevel: 'b:L1' });

  const d0 = renderMeshes(baseOut).length, d1 = renderMeshes(fpOut).length, d2 = renderMeshes(fpFullOut).length;
  const t0 = triangleCount(baseOut), t1 = triangleCount(fpOut), t2 = triangleCount(fpFullOut);
  const fpOwnTris = fireplacePartObjects(fpOut).reduce((s, o) => s + (o.geometry.index?.count ?? o.geometry.attributes.position.count) / 3, 0);
  const fpFullTris = fireplacePartObjects(fpFullOut).reduce((s, o) => s + (o.geometry.index?.count ?? o.geometry.attributes.position.count) / 3, 0);
  assert.ok(d1 - d0 <= 2, `default fireplace draw budget <= +2, got +${d1 - d0} (${d0}->${d1})`);
  assert.ok(fpOwnTris <= 180, `default fireplace triangles ~150, got ${fpOwnTris}`);
  console.log(`PASS draw budget: base=${d0} draws, default fp=${d1} (+${d1 - d0} draws, ${fpOwnTris} fp tris, net ${t1 - t0} tris), mantel+hearth=${d2} (+${d2 - d0} draws, ${fpFullTris} fp tris)`);
}

// ---------------------------------------------------------------------------
// 8. Patch scope (structure_patch.js), screenKey, buildingKey, lost fireplace
// ---------------------------------------------------------------------------
{
  const p0 = makePlan({ sides: { type: 'screened', rail_in: 36, lower: 'pickets' } });
  const p1 = makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8], width_ft: 6, depth_ft: 2 }],
  });
  const scope = structurePatch(p0.buildings[0], p1.buildings[0]);
  assert.ok(scope, 'structurePatch recognizes porch fireplaces edit');
  assert.equal(scope.fallback, null, 'fireplaces edit patches in place without fallback');
  assert.ok(scope.porches.has('p1'), 'porch p1 is in patch scope');
  assert.ok(scope.owners.has('pfire:p1:0'), 'fireplace owner pfire:p1:0 is in patch scope owners');

  const out = await build(p1, { editableLevel: 'b:L1' });
  const model = out.buildings.get('b').model.postGeometry.get('p1');
  const po = p1.buildings[0].porches[0];
  const k0 = model.screenKey(po);
  const moved = structuredClone(po);
  moved.fireplaces[0].at = [6, -8];
  assert.notEqual(model.screenKey(moved), k0, 'screenKey changes when a fireplace moves');
  const flipped = structuredClone(po);
  flipped.fireplaces[0].placement = 'bump_out';
  assert.notEqual(model.screenKey(flipped), k0, 'screenKey changes when fireplace placement changes');

  const kMat0 = buildingKey(p1, p1.buildings[0], kit, 'low');
  const p2 = makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    fireplaces: [{ at: [8, -8], width_ft: 6, depth_ft: 2, materials: { surround: { id: 'porch_brick' } } }],
  });
  const kMat1 = buildingKey(p2, p2.buildings[0], kit, 'low');
  assert.notEqual(kMat0, kMat1, 'fireplace material slot change invalidates buildingKey');

  // Lost fireplace emits nothing.
  const lostOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    fireplaces: [{ at: [50, 50], width_ft: 6 }],
  }), { editableLevel: 'b:L1' });
  assert.equal(lostOut.pickObjects.has('b:pfire:p1:0'), false, 'lost fireplace creates no pick proxy');
  console.log('PASS structure_patch scope, screenKey, buildingKey, and lost fireplace');
}
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'kit': kit}, timeout=90))
