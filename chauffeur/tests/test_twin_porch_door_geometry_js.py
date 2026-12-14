"""Porch door geometry: frame, transom, screen door leaf, gate leaf, double leaves,
hinge side, model leaf, picking, draw budget, and structure patch scope.

docs/design/porch-options.md (Piece 2), docs/design/porch-options-plan.md (Task 6).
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
const { PORCH_SIDES } = await import(file('static/twin/porch_sides.js'));
const { PORCH_DOOR } = await import(file('static/twin/porch_doors.js'));
const { structurePatch } = await import(file('static/twin/structure_patch.js'));

// Build a minimal real glTF JSON with an asymmetric slab + knob so the real
// GLTFLoader + loadModel + fitOpening pipeline runs end-to-end under Node.
function makeAsymmetricDoorGltf() {
  const slabGeo = new THREE.BoxGeometry(1.0, 2.0, 0.05).translate(0, 1.0, 0).toNonIndexed();
  const knobGeo = new THREE.BoxGeometry(0.1, 0.2, 0.04).translate(0.35, 1.0, 0.045).toNonIndexed();
  const sPos = new Float32Array(slabGeo.attributes.position.array);
  const kPos = new Float32Array(knobGeo.attributes.position.array);
  const minMax = arr => {
    const mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < arr.length; i += 3) for (let c = 0; c < 3; c++) {
      mn[c] = Math.min(mn[c], arr[i + c]); mx[c] = Math.max(mx[c], arr[i + c]);
    }
    return [mn, mx];
  };
  const [sMin, sMax] = minMax(sPos), [kMin, kMax] = minMax(kPos);
  const buf = Buffer.concat([Buffer.from(sPos.buffer), Buffer.from(kPos.buffer)]);
  const uri = 'data:application/octet-stream;base64,' + buf.toString('base64');
  slabGeo.dispose(); knobGeo.dispose();
  return {
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0, 1] }],
    nodes: [{ name: 'slab', mesh: 0 }, { name: 'knob', mesh: 1 }],
    materials: [
      { name: 'model-door-slab', pbrMetallicRoughness: { baseColorFactor: [0.6, 0.5, 0.4, 1], metallicFactor: 0, roughnessFactor: 0.8 } },
      { name: 'model-door-knob', pbrMetallicRoughness: { baseColorFactor: [0.1, 0.1, 0.1, 1], metallicFactor: 0.8, roughnessFactor: 0.3 } },
    ],
    meshes: [
      { name: 'slab', primitives: [{ attributes: { POSITION: 0 }, material: 0 }] },
      { name: 'knob', primitives: [{ attributes: { POSITION: 1 }, material: 1 }] },
    ],
    buffers: [{ uri, byteLength: buf.byteLength }],
    bufferViews: [
      { buffer: 0, byteOffset: 0, byteLength: sPos.byteLength },
      { buffer: 0, byteOffset: sPos.byteLength, byteLength: kPos.byteLength },
    ],
    accessors: [
      { bufferView: 0, componentType: 5126, count: sPos.length / 3, type: 'VEC3', min: sMin, max: sMax },
      { bufferView: 1, componentType: 5126, count: kPos.length / 3, type: 'VEC3', min: kMin, max: kMax },
    ],
  };
}
globalThis.ProgressEvent ||= class ProgressEvent extends Event {
  constructor(type, init = {}) { super(type, init); Object.assign(this, init); }
};
const doorGltfText = JSON.stringify(makeAsymmetricDoorGltf());
const deferredDoorFetches = new Map();
const origFetch = globalThis.fetch;
globalThis.fetch = async (url, init) => {
  const s = typeof url === 'string' ? url : url?.url || String(url);
  for (const [name, gate] of deferredDoorFetches) {
    if (s.includes(name)) {
      gate.started?.();
      await gate.promise;
      return new Response(doorGltfText, { status: 200, headers: { 'content-type': 'model/gltf+json' } });
    }
  }
  if (s.includes('door-model-1.gltf')) {
    return new Response(doorGltfText, { status: 200, headers: { 'content-type': 'model/gltf+json' } });
  }
  if (s.includes('/api/house/models/')) {
    return new Response('{}', { status: 404 });
  }
  return origFetch(url, init);
};

const square = (x, y, X, Y) => [[x, y], [X, y], [X, Y], [x, Y]];
const near = (a, b, tol = 1e-4, msg = '') =>
  assert.ok(Math.abs(a - b) <= tol, `${msg ? msg + ': ' : ''}${a} != ${b} (tol ${tol})`);

const kit = config.kit;
const F = PORCH_SIDES.frameFaceFt;
const D = PORCH_SIDES.frameDepthFt;
const J = PORCH_DOOR.jambFt;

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
  stairs = [],
  doors = [],
  porchBeam = undefined,
  flatCeiling = true,
  roofKind = 'gable',
  roofPitch = 4,
  roofPlate = 12,
  roofLowSide = 'y0',
} = {}) {
  const [x0, y0, x1, y1] = porchRect;
  const polygon = square(x0, y0, x1, y1);
  const room = {
    id: 'p1', kind: 'porch', level: 'L1', polygon, floor_offset_ft: 0, flat_ceiling: flatCeiling,
    ...(porchBeam !== undefined ? { porch_beam: porchBeam } : {}),
  };
  const po = {
    id: 'p1', level: 'L1', polygon, floor, columns, flat_ceiling: flatCeiling,
    foundation: { type: 'solid' },
    ...(stairs.length ? { stairs } : {}),
    ...(doors.length ? { doors } : {}),
    ...(sides !== undefined ? { sides } : {}),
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

// Full-span wall holes are not polygon holes: doors touch floor and both ends.
for (const exterior of [false, true]) for (const kind of ['door', 'window', 'passage']) {
  const plan = makePlan({floor:0}), b = plan.buildings[0];
  b.walls = [{id:'short', level:'L1', from:[0,0], to:[2,0], height:9, thickness:.33, exterior}];
  b.rooms = []; b.porches = []; b.roof = {sections:[]};
  b.openings = [{id:'full', wall:'short', kind, width:2, at:1, sill:kind === 'window' ? 2 : 0, head:7}];
  const out = await build(plan, {editableLevel:'b:L1'});
  out.root.traverse(o => {
    const pos = o.geometry?.attributes.position;
    if (pos) for (const n of pos.array) assert.ok(Number.isFinite(n), 'all mesh positions finite');
  });
  const wallParts = out.pieces.get('b:short') || [];
  assert.ok(wallParts.length, 'header above opening exists');
  for (const object of wallParts) {
    const box = new THREE.Box3().setFromBufferAttribute(object.geometry.attributes.position);
    assert.ok(box.max.x - box.min.x > 1e-5, 'no zero-width wall slivers');
    assert.ok(box.min.y >= (kind === 'window' ? 0 : 7) - 1e-4, 'door/passage removes wall below header');
    for (const range of object.userData.snapRanges || []) {
      const p = object.geometry.attributes.position;
      let lo = Infinity, hi = -Infinity;
      for (let i = range.start; i < range.start + range.count; i++) {lo = Math.min(lo, p.getX(i)); hi = Math.max(hi, p.getX(i));}
      assert.ok(hi - lo > 1e-5, 'each batched wall piece has positive width');
    }
  }
  const casing = (out.pickObjects.get('b:full')?.userData.partObjects || []).filter(p => p.object.userData.part === 'casing');
  if (exterior && kind !== 'passage') assert.ok(casing.length, 'exterior casing exists');
  for (const {object} of casing) {
    const box = new THREE.Box3().setFromBufferAttribute(object.geometry.attributes.position);
    assert.ok(box.min.x >= -1e-5 && box.max.x <= 2 + 1e-5, 'casing clipped to wall ends');
  }
}
console.log('PASS full 2 ft wall openings: finite geometry, no wall slivers, clipped casing');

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

function doorPartObjects(out, doorId = 'pdoor:p1:0') {
  return (out.pickObjects.get(`b:${doorId}`)?.userData.partObjects || []).map(p => p.object);
}

function stairPartObjects(out, stairId = 'pstair:p1:0') {
  return (out.pickObjects.get(`b:${stairId}`)?.userData.partObjects || []).map(p => p.object);
}

function vertsOf(geometry) {
  const p = geometry.attributes.position, out = [];
  for (let i = 0; i < p.count; i++) out.push([p.getX(i), -p.getZ(i), p.getY(i)]);
  return out;
}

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
// 1. Screened porch with a 3 ft door: side has a gap the door fills; jambs,
//    head and transom present; leaf top at height_ft; head under top rail;
//    zero gap above door; every door mesh picks as kind porch_door.
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });

  // Door hole is x in [6.5, 9.5] on south edge y = -8.
  // Side runs must NOT enter (6.5, 9.5).
  for (const obj of sidePartObjects(out)) {
    const inside = vertsOf(obj.geometry).filter(([x, y]) => y < -7.5 && x > 6.5 + 1e-4 && x < 9.5 - 1e-4);
    assert.equal(inside.length, 0, `porch_sides (${obj.userData.bakePart}) must leave gap [6.5, 9.5] for door`);
  }

  // Pick proxy and partObjects for the door.
  const proxy = out.pickObjects.get('b:pdoor:p1:0');
  assert.ok(proxy, 'door pick proxy b:pdoor:p1:0 exists');
  assert.equal(proxy.userData.kind, 'porch_door');
  assert.equal(proxy.userData.pieceId, 'pdoor:p1:0');
  assert.equal(proxy.userData.parentPieceId, 'p1');
  assert.equal(proxy.userData.part, 'door');

  const dParts = doorPartObjects(out, 'pdoor:p1:0');
  assert.ok(dParts.length >= 2, `screened door emits frame + screen parts, got ${dParts.length}`);
  for (const o of dParts) {
    assert.equal(o.userData.kind, 'porch_door', 'every door part has kind porch_door');
    assert.equal(o.userData.pieceId, 'pdoor:p1:0', 'every door part has pieceId = doorRef');
    assert.equal(o.userData.parentPieceId, 'p1', 'every door part has parentPieceId = porch id');
    assert.equal(o.userData.part, 'door', 'every door part has part = door');
  }

  // Verify snapRanges in merged render meshes preserve porch_door ownership.
  const doorRanges = renderMeshes(out).flatMap(o => (o.userData.snapRanges || []).filter(r => r.pieceId === 'pdoor:p1:0'));
  assert.ok(doorRanges.length >= 2, 'merged render meshes preserve porch_door snapRanges');
  for (const r of doorRanges) {
    assert.equal(r.kind, 'porch_door');
    assert.equal(r.parentPieceId, 'p1');
  }

  const floor = 3, doorTop = floor + 80 / 12, headTop = doorTop + J;
  const frontBeam = snapParts(out, 'porch-beam').find(row => Math.max(...row.verts.map(v => v[1])) < -7);
  assert.ok(frontBeam, 'front porch beam exists');
  const beamBottom = Math.min(...frontBeam.verts.map(v => v[2]));
  const topRailBot = beamBottom - F;
  assert.ok(headTop <= topRailBot + 1e-4, `door head top (${headTop}) stays under top rail (${topRailBot})`);

  const frameObj = dParts.find(o => o.userData.bakePart === 'porch-door-frame');
  const screenObj = dParts.find(o => o.userData.bakePart === 'porch-door-screen');
  assert.ok(frameObj && screenObj, 'door has frame and screen meshes');
  assert.equal(frameObj.material.name, 'trim', 'default door frame uses porch column/trim material');
  assert.equal(screenObj.material.name, 'screen', 'default door screen uses screen look');

  const boxes = boxesOf(frameObj.geometry);
  // Two jambs outside [6.5, 9.5] spanning floor -> beamBottom.
  const leftJamb = boxes.find(bx => nearOk(bx.minX, 6.5 - J) && nearOk(bx.maxX, 6.5) && nearOk(bx.minZ, floor) && nearOk(bx.maxZ, beamBottom));
  const rightJamb = boxes.find(bx => nearOk(bx.minX, 9.5) && nearOk(bx.maxX, 9.5 + J) && nearOk(bx.minZ, floor) && nearOk(bx.maxZ, beamBottom));
  assert.ok(leftJamb, 'left jamb outside hole [6.5 - J, 6.5] spans floor to beamBottom');
  assert.ok(rightJamb, 'right jamb outside hole [9.5, 9.5 + J] spans floor to beamBottom');
  near(leftJamb.maxY - leftJamb.minY, D, 1e-4, 'jamb depth matches sides frame depth');

  // Head across [6.5, 9.5] at [doorTop, doorTop + J].
  const head = boxes.find(bx => nearOk(bx.minX, 6.5) && nearOk(bx.maxX, 9.5) && nearOk(bx.minZ, doorTop) && nearOk(bx.maxZ, headTop));
  assert.ok(head, 'head sits across door opening at floor + height_ft');

  // Top rail above transom at [topRailBot, beamBottom].
  const topRail = boxes.find(bx => nearOk(bx.minX, 6.5) && nearOk(bx.maxX, 9.5) && nearOk(bx.minZ, topRailBot) && nearOk(bx.maxZ, beamBottom));
  assert.ok(topRail, 'transom top rail meets beamBottom');

  // Leaf stiles inside [6.5, 9.5] reaching exactly floor -> doorTop.
  const leftStile = boxes.find(bx => nearOk(bx.minX, 6.5) && nearOk(bx.maxX, 6.5 + F) && nearOk(bx.minZ, floor) && nearOk(bx.maxZ, doorTop));
  const rightStile = boxes.find(bx => nearOk(bx.minX, 9.5 - F) && nearOk(bx.maxX, 9.5) && nearOk(bx.minZ, floor) && nearOk(bx.maxZ, doorTop));
  assert.ok(leftStile && rightStile, 'screen door leaf has two 3.5 in stiles from floor to floor + height_ft');

  // Mid bar at rail_in (36 in = 3 ft -> [floor + 3 - F, floor + 3]).
  const midBar = boxes.find(bx => bx.minX > 6.5 && bx.maxX < 9.5 && nearOk(bx.maxZ, floor + 3) && nearOk(bx.minZ, floor + 3 - F));
  assert.ok(midBar, 'screen door leaf has mid bar at rail_in');

  // Screen panes include transom (between headTop and topRailBot) plus upper & lower leaf panes.
  const screenVerts = vertsOf(screenObj.geometry);
  const transomVerts = screenVerts.filter(v => v[2] >= headTop - 1e-4);
  assert.ok(transomVerts.length >= 6, 'transom screen pane present above head');
  near(Math.min(...transomVerts.map(v => v[2])), headTop, 1e-4, 'transom screen starts at head top');
  near(Math.max(...transomVerts.map(v => v[2])), topRailBot, 1e-4, 'transom screen meets top rail bottom');

  const leafScreenVerts = screenVerts.filter(v => v[2] <= doorTop + 1e-4);
  near(Math.min(...leafScreenVerts.map(v => v[2])), floor + F, 1e-4, 'lower leaf screen starts at bottom rail top');
  near(Math.max(...leafScreenVerts.map(v => v[2])), doorTop - F, 1e-4, 'upper leaf screen meets top rail bottom');

  console.log('PASS screened porch 3 ft door: gap, jambs, head, transom, leaf at height_ft, picking');
}

function nearOk(a, b, tol = 1e-4) {
  return Math.abs(a - b) <= tol;
}

// ---------------------------------------------------------------------------
// 2. Height clamping under a low beam/roof: head stays under top rail
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    roofPlate: 10.5, // beam bottom ~ 9.67 -> topRailBot ~ 9.38 -> max leaf ~ 6.08 ft (< 8 ft requested)
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 96 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const frontBeam = snapParts(out, 'porch-beam').find(row => Math.max(...row.verts.map(v => v[1])) < -7);
  const beamBottom = Math.min(...frontBeam.verts.map(v => v[2]));
  const topRailBot = beamBottom - F;
  const frameObj = doorPartObjects(out).find(o => o.userData.bakePart === 'porch-door-frame');
  const boxes = boxesOf(frameObj.geometry);
  const head = boxes.find(bx => nearOk(bx.minX, 6.5) && nearOk(bx.maxX, 9.5) && nearOk(bx.maxZ - bx.minZ, J) && bx.maxZ <= topRailBot + 1e-4);
  assert.ok(head, 'clamped head exists and stays under top rail');
  assert.ok(head.minZ < 3 + 96 / 12 - 0.1, `door height was clamped below 96 in (head bottom ${head.minZ})`);
  near(head.maxZ, topRailBot, 1e-4, 'clamped head top meets top rail bottom');
  console.log('PASS height clamping: head stays strictly under top rail');
}

// ---------------------------------------------------------------------------
// 3. Screened porch with no beam (sloped roof): transom follows roof underside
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
    flatCeiling: false,
    roofKind: 'shed',
    roofPitch: 6,
    roofPlate: 11,
    roofLowSide: 'y0',
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    doors: [{ at: [0, -4], width_ft: 3, height_in: 80 }], // west uphill side
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  out.root.updateMatrixWorld(true);
  const dParts = doorPartObjects(out);
  const dFrame = dParts.find(o => o.userData.bakePart === 'porch-door-frame');
  const dScreen = dParts.find(o => o.userData.bakePart === 'porch-door-screen');
  assert.ok(dFrame && dScreen, 'no-beam sloped door emits frame and screen');
  const FT = 0.3048;
  const ray = new THREE.Raycaster();
  const dir = new THREE.Vector3(1, 0, 0);
  const undersideAt = y => 11 + (y + 8) * (6 / 12) - 0.25;
  for (let y = -5.4; y <= -2.6 + 1e-6; y += 0.3) {
    const under = undersideAt(y);
    for (const z of [3.5, 6.5, 9.8, under - 0.5 / 12]) {
      ray.set(new THREE.Vector3(-2 * FT, z * FT, -y * FT), dir);
      const hits = ray.intersectObjects([dFrame, dScreen], false).filter(h => Math.abs(h.point.x / FT) < 0.25);
      assert.ok(hits.length > 0, `no-beam door/transom hole at y=${y.toFixed(2)}, z=${z.toFixed(3)} (under=${under.toFixed(3)})`);
    }
  }
  console.log('PASS no-beam sloped screened porch: door transom follows roof underside with zero gap');
}

// ---------------------------------------------------------------------------
// 4. Railing porch: gate leaf at rail_in, short gate posts, no transom
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    sides: { type: 'railing', rail_in: 38, lower: 'pickets' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  const dParts = doorPartObjects(out);
  const frameObj = dParts.find(o => o.userData.bakePart === 'porch-door-frame');
  const lowerObj = dParts.find(o => o.userData.bakePart === 'porch-door-lower');
  const screenObj = dParts.find(o => o.userData.bakePart === 'porch-door-screen');
  assert.ok(frameObj && lowerObj, 'railing gate emits frame (posts + leaf frame) and lower (pickets)');
  assert.equal(screenObj, undefined, 'railing gate emits no screen/transom mesh');

  const gateTop = 3 + 38 / 12;
  const allVerts = [...vertsOf(frameObj.geometry), ...vertsOf(lowerObj.geometry)];
  near(Math.min(...allVerts.map(v => v[2])), 3, 1e-4, 'railing gate starts at porch floor');
  near(Math.max(...allVerts.map(v => v[2])), gateTop, 1e-4, 'railing gate stops at rail_in (no jambs or transom above)');

  const boxes = boxesOf(frameObj.geometry);
  const leftPost = boxes.find(bx => nearOk(bx.minX, 6.5 - J) && nearOk(bx.maxX, 6.5) && nearOk(bx.minZ, 3) && nearOk(bx.maxZ, gateTop));
  const rightPost = boxes.find(bx => nearOk(bx.minX, 9.5) && nearOk(bx.maxX, 9.5 + J) && nearOk(bx.minZ, 3) && nearOk(bx.maxZ, gateTop));
  assert.ok(leftPost && rightPost, 'short gate posts stand outside hole up to rail_in');
  console.log('PASS railing porch: gate leaf at rail_in, short gate posts, no transom');
}

// ---------------------------------------------------------------------------
// 5. Open porch: frame and screen door leaf only, no transom
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  assert.equal(sidePartObjects(out).length, 0, 'open porch still emits no porch_sides');
  const dParts = doorPartObjects(out);
  const frameObj = dParts.find(o => o.userData.bakePart === 'porch-door-frame');
  const screenObj = dParts.find(o => o.userData.bakePart === 'porch-door-screen');
  assert.ok(frameObj && screenObj, 'open porch door emits frame and screen leaf');

  const doorTop = 3 + 80 / 12, headTop = doorTop + J;
  near(Math.max(...vertsOf(frameObj.geometry).map(v => v[2])), headTop, 1e-4, 'open porch door frame stops at head top (no transom)');
  near(Math.max(...vertsOf(screenObj.geometry).map(v => v[2])), doorTop - F, 1e-4, 'open porch door screen stops inside leaf (no transom screen)');
  console.log('PASS open porch: frame and screen door leaf only, no transom');
}

// ---------------------------------------------------------------------------
// 6. 5 ft door draws two leaves; hinge right moves the hinge stile
// ---------------------------------------------------------------------------
{
  // Double door (width 5 ft > 4 ft): hole is [5.5, 10.5], middle at x = 8.
  const dblPlan = makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    doors: [{ at: [8, -8], width_ft: 5, height_in: 80 }],
  });
  const dblOut = await build(dblPlan, { editableLevel: 'b:L1' });
  const dblFrame = doorPartObjects(dblOut).find(o => o.userData.bakePart === 'porch-door-frame');
  const doorTop = 3 + 80 / 12;
  const leafStiles = boxesOf(dblFrame.geometry).filter(bx =>
    bx.minX >= 5.5 - 1e-4 && bx.maxX <= 10.5 + 1e-4
    && nearOk(bx.minZ, 3) && nearOk(bx.maxZ, doorTop)
    && nearOk(bx.maxX - bx.minX, F)
  );
  assert.equal(leafStiles.length, 4, `5 ft double door draws two leaves (4 stiles), got ${leafStiles.length}`);
  const midStiles = leafStiles.filter(bx => bx.minX > 7 && bx.maxX < 9);
  assert.equal(midStiles.length, 2, 'two meeting stiles meet near the middle (x = 8)');

  // Hinge left vs hinge right on a 3 ft single door [6.5, 9.5]:
  // Hinge hardware sits on the hinge stile (near 6.5 for left, near 9.5 for right),
  // and pull/latch sits on the opposite latch stile.
  const leftOut = await build(makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80, hinge: 'left' }],
  }), { editableLevel: 'b:L1' });
  const rightOut = await build(makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80, hinge: 'right' }],
  }), { editableLevel: 'b:L1' });

  const hingeBoxesOf = out => boxesOf(doorPartObjects(out).find(o => o.userData.bakePart === 'porch-door-frame').geometry)
    .filter(bx => bx.minX >= 6.5 - 1e-4 && bx.maxX <= 9.5 + 1e-4 && bx.minY < -8 - D / 2 - 1e-4
      && (bx.maxZ - bx.minZ) > 0.2 && (bx.maxZ - bx.minZ) < 0.4);
  const pullBoxesOf = out => boxesOf(doorPartObjects(out).find(o => o.userData.bakePart === 'porch-door-frame').geometry)
    .filter(bx => bx.minX >= 6.5 - 1e-4 && bx.maxX <= 9.5 + 1e-4 && bx.minY < -8 - D / 2 - 1e-4
      && (bx.maxZ - bx.minZ) > 0.5 && (bx.maxZ - bx.minZ) < 0.7);
  const leftHinges = hingeBoxesOf(leftOut);
  const rightHinges = hingeBoxesOf(rightOut);
  assert.ok(leftHinges.length >= 2, `left-hinged door has hinge knuckles on hinge stile, got ${leftHinges.length}`);
  assert.ok(rightHinges.length >= 2, `right-hinged door has hinge knuckles on hinge stile, got ${rightHinges.length}`);
  assert.ok(leftHinges.every(bx => bx.maxX < 7.0), 'hinge left puts hinge stile at frame.a (x ~ 6.5)');
  assert.ok(rightHinges.every(bx => bx.minX > 9.0), 'hinge right moves hinge stile to far end (x ~ 9.5)');
  const leftPulls = pullBoxesOf(leftOut), rightPulls = pullBoxesOf(rightOut);
  assert.equal(leftPulls.length, 1, 'left-hinged door has pull on latch stile');
  assert.equal(rightPulls.length, 1, 'right-hinged door has pull on latch stile');
  assert.ok(leftPulls[0].minX > 9.0 && rightPulls[0].maxX < 7.0, 'pull moves to opposite latch stile when hinge flips');
  console.log('PASS 5 ft double door draws two leaves; hinge right moves hinge stile from frame.a to far end');
}

// ---------------------------------------------------------------------------
// 7. Door overlapping stairs: both stairs and door draw, no side run in hole
// ---------------------------------------------------------------------------
{
  const plan = makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    stairs: [{ at: [8, -8], width_ft: 4 }],
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80 }],
  });
  const out = await build(plan, { editableLevel: 'b:L1' });
  assert.ok(stairPartObjects(out, 'pstair:p1:0').length > 0, 'stairs draw when overlapped by door');
  assert.ok(doorPartObjects(out, 'pdoor:p1:0').length >= 2, 'door draws when overlapping stairs');
  // Only the door cuts the side: nothing in its hole [6.5, 9.5], and the side
  // runs on over the stairs' 6 in edges up to the jambs (no gap beside them).
  let beside = 0;
  for (const obj of sidePartObjects(out)) {
    const verts = vertsOf(obj.geometry).filter(([, y]) => y < -7.5);
    assert.equal(verts.filter(([x]) => x > 6.5 + 1e-4 && x < 9.5 - 1e-4).length, 0, 'no side run in the door hole [6.5, 9.5]');
    beside += verts.filter(([x]) => (x > 6 + 1e-4 && x < 6.5 - 1e-4) || (x > 9.5 + 1e-4 && x < 10 - 1e-4)).length;
  }
  assert.ok(beside > 0, 'the side reaches the door jambs over the stair edges');
  console.log('PASS door overlapping stairs: both stairs and door draw, side runs to the jambs');
}

// ---------------------------------------------------------------------------
// 8. Model leaf: replaces built-in leaf, frame stays, hinge mirrors x, swing mirrors z
// ---------------------------------------------------------------------------
{
  const savedBase = window.chfBase;
  window.chfBase = 'http://localhost/';
  kit.manifest = { 'door-model-1': { kind: 'model', files: { 'door-model-1.gltf': {} } } };
  const makeModelDoor = (hinge, swing) => makePlan({
    floor: 3,
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80, hinge, swing, model: 'door-model-1' }],
  });
  const outLI = await build(makeModelDoor('left', 'in'), { editableLevel: 'b:L1' });
  const outRI = await build(makeModelDoor('right', 'in'), { editableLevel: 'b:L1' });
  const outLO = await build(makeModelDoor('left', 'out'), { editableLevel: 'b:L1' });

  const knobCenter = out => {
    const knob = doorPartObjects(out).find(o => o.material.name === 'model-door-knob');
    assert.ok(knob, 'model door knob mesh exists in door partObjects');
    const vs = vertsOf(knob.geometry);
    return [
      (Math.min(...vs.map(v => v[0])) + Math.max(...vs.map(v => v[0]))) / 2,
      (Math.min(...vs.map(v => v[1])) + Math.max(...vs.map(v => v[1]))) / 2,
      (Math.min(...vs.map(v => v[2])) + Math.max(...vs.map(v => v[2]))) / 2,
    ];
  };
  const slabBounds = out => {
    const slab = doorPartObjects(out).find(o => o.material.name === 'model-door-slab');
    assert.ok(slab, 'model door slab mesh exists');
    const vs = vertsOf(slab.geometry);
    return {
      minX: Math.min(...vs.map(v => v[0])), maxX: Math.max(...vs.map(v => v[0])),
      minZ: Math.min(...vs.map(v => v[2])), maxZ: Math.max(...vs.map(v => v[2])),
    };
  };
  // Frame still present with jambs + head + transom screen; built-in leaf stiles are gone.
  const frameLI = doorPartObjects(outLI).find(o => o.userData.bakePart === 'porch-door-frame');
  assert.ok(frameLI, 'model door keeps its frame');
  const doorTop = 3 + 80 / 12;
  const builtinStiles = boxesOf(frameLI.geometry).filter(bx =>
    bx.minX >= 6.5 - 1e-4 && bx.maxX <= 9.5 + 1e-4 && nearOk(bx.minZ, 3) && nearOk(bx.maxZ, doorTop)
  );
  assert.equal(builtinStiles.length, 0, 'model door replaces built-in leaf');

  const sb = slabBounds(outLI);
  near(sb.minX, 6.5, 1e-3, 'model leaf fits hole left x=6.5');
  near(sb.maxX, 9.5, 1e-3, 'model leaf fits hole right x=9.5');
  near(sb.minZ, 3, 1e-3, 'model leaf sits on floor');
  near(sb.maxZ, doorTop, 1e-3, 'model leaf fits door height_ft');

  const cLI = knobCenter(outLI), cRI = knobCenter(outRI), cLO = knobCenter(outLO);
  assert.ok(cLI[0] > 8.1 && cRI[0] < 7.9, `hinge right mirrors X (${cLI[0].toFixed(3)} -> ${cRI[0].toFixed(3)})`);
  assert.ok((cLI[1] - (-8)) * (cLO[1] - (-8)) < 0, `swing out mirrors Z/plan-Y (${cLI[1].toFixed(3)} -> ${cLO[1].toFixed(3)})`);
  kit.manifest = {};
  window.chfBase = savedBase;
  console.log('PASS model leaf: fits hole, keeps frame, hinge right mirrors X, swing out mirrors Z');
}

// ---------------------------------------------------------------------------
// 9. Draw budget: default door adds +0 draws to screened porch (and railing porch)
// ---------------------------------------------------------------------------
{
  const screenedNoDoor = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
  }), { editableLevel: 'b:L1' });
  const screenedWithDoor = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80 }],
  }), { editableLevel: 'b:L1' });
  const screenedScreenNoDoor = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
  }), { editableLevel: 'b:L1' });
  const screenedScreenWithDoor = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80 }],
  }), { editableLevel: 'b:L1' });
  const railingNoDoor = await build(makePlan({
    sides: { type: 'railing', rail_in: 36, lower: 'pickets' },
  }), { editableLevel: 'b:L1' });
  const railingWithDoor = await build(makePlan({
    sides: { type: 'railing', rail_in: 36, lower: 'pickets' },
    doors: [{ at: [8, -8], width_ft: 3 }],
  }), { editableLevel: 'b:L1' });

  const d0 = renderMeshes(screenedNoDoor).length, d1 = renderMeshes(screenedWithDoor).length;
  const s0 = renderMeshes(screenedScreenNoDoor).length, s1 = renderMeshes(screenedScreenWithDoor).length;
  const r0 = renderMeshes(railingNoDoor).length, r1 = renderMeshes(railingWithDoor).length;
  assert.equal(d1, d0, `default door adds +0 draws to screened/pickets porch (${d1} vs ${d0})`);
  assert.equal(s1, s0, `default door adds +0 draws to screened/screen porch (${s1} vs ${s0})`);
  assert.equal(r1, r0, `default gate adds +0 draws to railing porch (${r1} vs ${r0})`);

  const t0 = triangleCount(screenedNoDoor), t1 = triangleCount(screenedWithDoor);
  const tr0 = triangleCount(railingNoDoor), tr1 = triangleCount(railingWithDoor);
  console.log(`PASS draw budget: screened/pickets ${d0}->${d1} (+${d1 - d0} draws, ${t0}->${t1} tris), screened/screen ${s0}->${s1} (+${s1 - s0} draws), railing ${r0}->${r1} (+${r1 - r0} draws, ${tr0}->${tr1} tris)`);
}

// ---------------------------------------------------------------------------
// 10. Patch scope (structure_patch.js), screenKey, buildingKey, and lost door
// ---------------------------------------------------------------------------
{
  const p0 = makePlan({ sides: { type: 'screened', rail_in: 36, lower: 'pickets' } });
  const p1 = makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80 }],
  });
  const scope = structurePatch(p0.buildings[0], p1.buildings[0]);
  assert.ok(scope, 'structurePatch recognizes porch doors edit');
  assert.equal(scope.fallback, null, 'doors edit patches in place without fallback');
  assert.ok(scope.porches.has('p1'), 'porch p1 is in patch scope');
  assert.ok(scope.owners.has('pdoor:p1:0'), 'door owner pdoor:p1:0 is in patch scope owners');

  const out = await build(p1, { editableLevel: 'b:L1' });
  const model = out.buildings.get('b').model.postGeometry.get('p1');
  const po = p1.buildings[0].porches[0];
  const k0 = model.screenKey(po);
  const movedDoor = structuredClone(po);
  movedDoor.doors[0].at = [5, -8];
  assert.notEqual(model.screenKey(movedDoor), k0, 'screenKey changes when a door moves');
  const flippedHinge = structuredClone(po);
  flippedHinge.doors[0].hinge = 'right';
  assert.notEqual(model.screenKey(flippedHinge), k0, 'screenKey changes when a door property changes');

  const kMat0 = buildingKey(p1, p1.buildings[0], kit, 'low');
  const p2 = makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'pickets' },
    doors: [{ at: [8, -8], width_ft: 3, height_in: 80, materials: { frame: { id: 'black_metal' } } }],
  });
  const kMat1 = buildingKey(p2, p2.buildings[0], kit, 'low');
  assert.notEqual(kMat0, kMat1, 'door material slot change invalidates buildingKey');

  // Lost door emits nothing.
  const lostOut = await build(makePlan({
    sides: { type: 'screened', rail_in: 36, lower: 'screen' },
    doors: [{ at: [50, 50], width_ft: 3 }],
  }), { editableLevel: 'b:L1' });
  assert.equal(lostOut.pickObjects.has('b:pdoor:p1:0'), false, 'lost door creates no pick proxy');
  console.log('PASS structure_patch scope, screenKey, buildingKey, and lost door');
}

// ---------------------------------------------------------------------------
// 11. Late model door load: delivers after readiness deadline once, and
//     installs nothing if the scene was disposed before arrival.
// ---------------------------------------------------------------------------
{
  const savedBase = window.chfBase;
  const nativeSetTimeout = globalThis.setTimeout;
  const wait = ms => new Promise(r => nativeSetTimeout(r, ms));
  const deferAsset = filename => {
    let release, markStarted;
    const promise = new Promise(r => { release = r; });
    const startedPromise = new Promise(r => { markStarted = r; });
    deferredDoorFetches.set(filename, { promise, started: markStarted });
    return { release, startedPromise };
  };
  const pendingPlaceholders = out => renderMeshes(out).filter(o => o.userData.pendingImport);
  const meshTris = m => (m.geometry.index?.count ?? m.geometry.attributes.position?.count ?? 0) / 3;

  window.chfBase = 'http://localhost/';
  globalThis.setTimeout = (fn, ms, ...args) => nativeSetTimeout(fn, ms === 15000 ? 15 : ms, ...args);
  try {
    // 11a. Slow response past readiness deadline: placeholder shows first, then
    //      late arrival removes the placeholder and installs the model leaf once.
    const lateGate = deferAsset('door-model-late.gltf');
    kit.manifest = { 'door-model-late': { kind: 'model', files: { 'door-model-late.gltf': {} } } };
    const latePlan = makePlan({
      floor: 3,
      sides: { type: 'screened', rail_in: 36, lower: 'screen' },
      doors: [{ at: [8, -8], width_ft: 3, height_in: 80, hinge: 'left', swing: 'in', model: 'door-model-late' }],
    });
    const out = await build(latePlan, { editableLevel: 'b:L1' });
    await lateGate.startedPromise;

    // Before the slow response finishes: placeholder is live, no model leaf yet.
    assert.equal(pendingPlaceholders(out).length, 1, 'timed-out model door keeps its placeholder before late arrival');
    assert.equal(doorPartObjects(out).filter(o => o.material.name === 'model-door-slab').length, 0, 'no slab before late arrival');

    // Release the held fetch and let GLTFLoader + onLate settle.
    lateGate.release();
    for (let i = 0; i < 40; i++) {
      if (doorPartObjects(out).some(o => o.material.name === 'model-door-slab')) break;
      await wait(15);
    }
    // Wait a little longer to ensure nothing triggers a second install.
    await wait(50);

    assert.equal(pendingPlaceholders(out).length, 0, 'late arrival removes the placeholder from the scene');
    const doorPieces = out.pieces.get('b:pdoor:p1:0') || [];
    assert.equal(doorPieces.filter(o => o.userData.pendingImport).length, 0, 'late arrival removes placeholder from pieces registry');

    const slabs = doorPartObjects(out).filter(o => o.material.name === 'model-door-slab');
    const knobs = doorPartObjects(out).filter(o => o.material.name === 'model-door-knob');
    assert.equal(slabs.length, 1, `late model door installs slab exactly once, got ${slabs.length}`);
    assert.equal(knobs.length, 1, `late model door installs knob exactly once, got ${knobs.length}`);

    const renderedSlabs = renderMeshes(out).filter(o => o.material.name === 'model-door-slab');
    const renderedKnobs = renderMeshes(out).filter(o => o.material.name === 'model-door-knob');
    assert.equal(renderedSlabs.length, 1, 'late slab is present in rendered scene once');
    assert.equal(renderedKnobs.length, 1, 'late knob is present in rendered scene once');
    assert.equal(meshTris(renderedSlabs[0]), 12, 'late slab geometry is not duplicated (12 tris)');
    assert.equal(meshTris(renderedKnobs[0]), 12, 'late knob geometry is not duplicated (12 tris)');

    const sv = vertsOf(slabs[0].geometry);
    near(Math.min(...sv.map(v => v[0])), 6.5, 1e-3, 'late model leaf fits hole left x=6.5');
    near(Math.max(...sv.map(v => v[0])), 9.5, 1e-3, 'late model leaf fits hole right x=9.5');
    near(Math.min(...sv.map(v => v[2])), 3, 1e-3, 'late model leaf sits on floor');
    near(Math.max(...sv.map(v => v[2])), 3 + 80 / 12, 1e-3, 'late model leaf fits door height_ft');

    // 11b. Late success after dispose installs nothing.
    const dispGate = deferAsset('door-model-late-disposed.gltf');
    kit.manifest = { 'door-model-late-disposed': { kind: 'model', files: { 'door-model-late-disposed.gltf': {} } } };
    const dispPlan = makePlan({
      floor: 3,
      sides: { type: 'screened', rail_in: 36, lower: 'screen' },
      doors: [{ at: [8, -8], width_ft: 3, height_in: 80, hinge: 'left', swing: 'in', model: 'door-model-late-disposed' }],
    });
    const disposedOut = await build(dispPlan, { editableLevel: 'b:L1' });
    await dispGate.startedPromise;
    assert.equal(pendingPlaceholders(disposedOut).length, 1, 'disposed-test scene starts with placeholder');

    disposeObject(disposedOut.root);
    assert.equal(disposedOut.root.userData.disposed, true, 'root is marked disposed');
    const partsBefore = doorPartObjects(disposedOut).length;
    const meshesBefore = renderMeshes(disposedOut).length;

    dispGate.release();
    await wait(120);

    assert.equal(doorPartObjects(disposedOut).length, partsBefore, 'late arrival after dispose adds no door partObjects');
    assert.equal(renderMeshes(disposedOut).length, meshesBefore, 'late arrival after dispose adds no meshes to scene');
    assert.equal(renderMeshes(disposedOut).filter(o => o.material.name === 'model-door-slab').length, 0, 'late arrival after dispose installs no slab');
    assert.equal(renderMeshes(disposedOut).filter(o => o.material.name === 'model-door-knob').length, 0, 'late arrival after dispose installs no knob');

    // Subsequent build using the now-cached asset still succeeds cleanly.
    const cachedOut = await build(dispPlan, { editableLevel: 'b:L1' });
    assert.equal(doorPartObjects(cachedOut).filter(o => o.material.name === 'model-door-slab').length, 1, 'disposing late clone did not corrupt cached model');

    console.log('PASS late model door load: removes placeholder, installs once, ignores arrival after dispose');
  } finally {
    globalThis.setTimeout = nativeSetTimeout;
    deferredDoorFetches.clear();
    kit.manifest = {};
    window.chfBase = savedBase;
  }
}
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'kit': kit}, timeout=90))
