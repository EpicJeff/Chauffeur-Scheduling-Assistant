"""Flat room & porch ceiling geometry, clipping, stair holes, finishes and domain grouping."""
import os
from pathlib import Path
import sys

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from test_twin_untouched_house_js import COMMON  # noqa: E402
from twin_editor_dom import run_node  # noqa: E402

DRIVER = COMMON + r"""
const { flatCeilingOn, ceilingPatches, flatCeilingPatches, lowestSupportHeight } = await import(file('static/twin/twin_ceilings.js'));

const near = (a, b, tol = 1e-4, msg = '') => assert.ok(Math.abs(a - b) <= tol, `${msg ? msg + ': ' : ''}${a} != ${b}`);

function meshTris2D(mesh) {
  const p = mesh.geometry.attributes.position, idx = mesh.geometry.index;
  const n = idx ? idx.count : p.count, tris = [];
  for (let i = 0; i < n; i += 3) {
    const pts = [0, 1, 2].map(k => {
      const j = idx ? idx.getX(i + k) : i + k;
      return [p.getX(j), -p.getZ(j), p.getY(j)];
    });
    const area2 = (pts[1][0] - pts[0][0]) * (pts[2][1] - pts[0][1]) - (pts[1][1] - pts[0][1]) * (pts[2][0] - pts[0][0]);
    tris.push({ pts, area: Math.abs(area2) * 0.5 });
  }
  return tris;
}

function posTris2D(positions) {
  const tris = [];
  for (let i = 0; i < positions.length; i += 9) {
    const pts = [0, 3, 6].map(k => [positions[i + k], positions[i + k + 1], positions[i + k + 2]]);
    const area2 = (pts[1][0] - pts[0][0]) * (pts[2][1] - pts[0][1]) - (pts[1][1] - pts[0][1]) * (pts[2][0] - pts[0][0]);
    tris.push({ pts, area: Math.abs(area2) * 0.5 });
  }
  return tris;
}

function clipTriToTri2D(subject, clip) {
  let poly = subject.map(p => [p[0], p[1]]);
  const area2 = (clip[1][0] - clip[0][0]) * (clip[2][1] - clip[0][1]) - (clip[1][1] - clip[0][1]) * (clip[2][0] - clip[0][0]);
  const sign = Math.sign(area2);
  if (!sign) return 0;
  for (let e = 0; e < 3 && poly.length; e++) {
    const a = clip[e], b = clip[(e + 1) % 3], out = [];
    const side = p => sign * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]));
    for (let i = 0; i < poly.length; i++) {
      const p = poly[i], q = poly[(i + 1) % poly.length], sp = side(p), sq = side(q);
      if (sp >= -1e-9) out.push(p);
      if (sp * sq < -1e-18) {
        const t = sp / (sp - sq);
        out.push([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])]);
      }
    }
    poly = out;
  }
  if (poly.length < 3) return 0;
  let s = 0;
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length];
    s += a[0] * b[1] - a[1] * b[0];
  }
  return Math.abs(s) * 0.5;
}

function maxOverlapArea(tris) {
  let worst = 0;
  for (let i = 0; i < tris.length; i++) for (let j = i + 1; j < tris.length; j++) {
    const ov = clipTriToTri2D(tris[i].pts, tris[j].pts);
    if (ov > worst) worst = ov;
  }
  return worst;
}

function pointInTri2D(pt, tri) {
  const [a, b, c] = tri;
  const s1 = (b[0] - a[0]) * (pt[1] - a[1]) - (b[1] - a[1]) * (pt[0] - a[0]);
  const s2 = (c[0] - b[0]) * (pt[1] - b[1]) - (c[1] - b[1]) * (pt[0] - b[0]);
  const s3 = (a[0] - c[0]) * (pt[1] - c[1]) - (a[1] - c[1]) * (pt[0] - c[0]);
  return (s1 >= -1e-6 && s2 >= -1e-6 && s3 >= -1e-6) || (s1 <= 1e-6 && s2 <= 1e-6 && s3 <= 1e-6);
}

const ceilingMeshes = out => rendered(out).filter(o => o.userData.part === 'ceiling');

function simplePlan({ rooms, levels, roofSections = [], porches = [], stairs = [], roofs = [], buildingMaterials = {} } = {}) {
  const useLevels = levels || [{ id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, 20, 16) }];
  const useRooms = rooms || [{ id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' }];
  const walls = useLevels.flatMap(l => {
    const poly = l.outline || square(0, 0, 20, 16);
    return poly.map((from, i) => ({
      id: `${l.id}w${i}`, level: l.id, from, to: poly[(i + 1) % poly.length],
      height: l.ceiling, thickness: 0.5, exterior: true, state: 'settled',
    }));
  });
  return {
    materials: {},
    buildings: [{
      id: 'a', position: [0, 0], rotation: 0, base: 0, materials: buildingMaterials,
      levels: useLevels, rooms: useRooms, walls, openings: [],
      roof: { sections: roofSections, flags: [], extensions: [] },
      roofs, dormers: [], porches, stairs, fixtures: [], items: [], anchors: [], lights: [],
    }],
    site: { lot: square(-20, -20, 80, 80), hardscape: [], planting: [], furniture: [], terraces: [] },
  };
}

await test('pure_flatCeilingPatches_gable_clip_and_lowestSupportHeight', () => {
  // Gable roof over 20x16 room: plate=7, ridge along x at y=8, pitch=6 (slope 0.5), thickness already removed:
  // south slope: y=0..8, z=6.75..10.75 (with -0.02 -> 6.73..10.73); north slope: y=8..16, z=10.75..6.75.
  const south = [0, 0, 6.75, 20, 0, 6.75, 20, 8, 10.75, 0, 0, 6.75, 20, 8, 10.75, 0, 8, 10.75];
  const north = [0, 8, 10.75, 20, 8, 10.75, 20, 16, 6.75, 0, 8, 10.75, 20, 16, 6.75, 0, 16, 6.75];
  const group = { name: 'roof' };
  const supports = [{ group, positions: [...south, ...north] }];
  const room = { id: 'r1', polygon: square(0, 0, 20, 16) };
  assert.equal(flatCeilingOn(room), true);
  assert.equal(flatCeilingOn({ ...room, flat_ceiling: false }), false);

  const patches = flatCeilingPatches(room, supports, 9.0, { fallbackGroup: group });
  const pos = patches.get(group);
  assert.ok(pos && pos.length > 0);
  const tris = posTris2D(pos);
  const totalArea = tris.reduce((s, t) => s + t.area, 0);
  assert.ok(Math.abs(totalArea - 320) <= 320 * 0.005, `total area ${totalArea} vs 320`);
  assert.ok(maxOverlapArea(tris) < 1e-6, 'no overlapping triangles');
  assert.ok(tris.every(t => t.area >= 1e-3), `no slivers under 1e-3 ft2 (min=${Math.min(...tris.map(t => t.area))})`);

  // Flat middle at y in [4.54, 11.46], sloped strips outside
  const flatTris = tris.filter(t => t.pts.every(p => Math.abs(p[2] - 9.0) < 1e-4));
  const slopedTris = tris.filter(t => t.pts.some(p => p[2] < 8.99));
  assert.ok(flatTris.length > 0 && slopedTris.length > 0, 'both flat middle and sloped side strips present');
  assert.ok(tris.every(t => t.pts.every(p => p[2] <= 9.0 + 1e-4)), 'no vertex above flatZ');

  // lowestSupportHeight clips to porch polygon, ignoring overhang at y < -8
  const shedPositions = [6, -9, 8.0, 22, -9, 8.0, 22, 0, 10.25, 6, -9, 8.0, 22, 0, 10.25, 6, 0, 10.25];
  const minH = lowestSupportHeight([[6, -8], [22, -8], [22, 0], [6, 0]], [{ group, positions: shedPositions }]);
  near(minH, 8.25 - 0.02, 1e-4, 'lowestSupportHeight ignores overhang outside porch polygon');
});

await test('default_flat_ceiling_at_level_line_with_no_material', async () => {
  const p = simplePlan({
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 12, pitch: 4, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  const out = await build(p);
  const cs = ceilingMeshes(out);
  assert.equal(cs.length, 1);
  const c = cs[0];
  c.geometry.computeBoundingBox();
  const bb = c.geometry.boundingBox;
  near(bb.min.x, 0, 1e-4); near(bb.max.x, 20, 1e-4);
  near(bb.min.z, -16, 1e-4); near(bb.max.z, 0, 1e-4);
  near(bb.min.y, 9, 1e-4); near(bb.max.y, 9, 1e-4);
  assert.equal(c.userData.pieceId, 'r1');
  assert.equal(c.userData.kind, 'room');
  assert.equal(c.userData.part, 'ceiling');
  assert.equal(c.material.name, 'ceiling');
  const ny = Array.from(c.geometry.attributes.normal.array).filter((_, i) => i % 3 === 1);
  assert.ok(ny.every(y => y < -0.99), 'down-facing normals');
  assert.ok(out.groups.roof.children.includes(c.parent), 'top-floor flat ceiling lives in roof group');
});

await test('ceiling_material_carries_over', async () => {
  const p = simplePlan({
    rooms: [
      { id: 'r1', level: 'L1', polygon: square(0, 0, 10, 16), state: 'settled', ceiling_material: { id: 'choice' } },
      { id: 'r2', level: 'L1', polygon: square(10, 0, 10, 16), state: 'settled' },
    ],
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 12, pitch: 4, ridge: 'x', overhang: 1, level: 'L1' }],
    buildingMaterials: { ceiling: { id: 'blend' } },
  });
  const out = await build(p);
  const cs = ceilingMeshes(out);
  assert.equal(cs.length, 2);
  const c1 = cs.find(o => o.userData.pieceId === 'r1');
  const c2 = cs.find(o => o.userData.pieceId === 'r2');
  assert.equal(c1.material.userData.materialId, 'choice');
  assert.equal(c2.material.userData.materialId, 'blend');
  c1.geometry.computeBoundingBox();
  near(c1.geometry.boundingBox.min.y, 9, 1e-4);
  near(c1.geometry.boundingBox.max.y, 9, 1e-4);
});

await test('flat_ceiling_false_matches_legacy_ceilingPatches_exactly', async () => {
  // 1) No ceiling slot set -> 0 ceiling meshes
  const pNone = simplePlan({
    rooms: [{ id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled', flat_ceiling: false }],
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 9, pitch: 6, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  assert.equal(ceilingMeshes(await build(pNone)).length, 0);

  // 2) With ceiling_material set -> exact vaulted geometry matching legacy ceilingPatches directly
  const pVault = simplePlan({
    rooms: [{ id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled', flat_ceiling: false, ceiling_material: { id: 'choice' } }],
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 9, pitch: 6, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  const out = await build(pVault);
  const cs = ceilingMeshes(out);
  assert.equal(cs.length, 1);
  const { roofEnvelope } = await import(file('static/twin/twin_roof.js'));
  const roofPos = Array.from(roofEnvelope(pVault.buildings[0].roof.sections).walled.positions,
    (v, i) => i % 3 === 2 ? v - G.ROOF_THICKNESS : v);
  const refGroup = {};
  const expectedPatch = ceilingPatches(pVault.buildings[0].rooms[0], [{ group: refGroup, positions: roofPos }]).get(refGroup);
  const pos = cs[0].geometry.attributes.position;
  assert.equal(pos.count * 3, expectedPatch.length, 'vertex count identical to legacy ceilingPatches');
  let maxY = -Infinity;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), y = -pos.getZ(i), z = pos.getY(i);
    near(x, expectedPatch[i * 3], 1e-5, `exact legacy x[${i}]`);
    near(y, expectedPatch[i * 3 + 1], 1e-5, `exact legacy y[${i}]`);
    near(z, expectedPatch[i * 3 + 2], 1e-5, `exact legacy z[${i}]`);
    if (z > maxY) maxY = z;
  }
  near(maxY, 12.73, 1e-4, 'vaulted ridge reaches 12.73');
});

await test('top_floor_gable_room_flat_middle_plus_roof_strips_no_overlap_no_gap', async () => {
  // Gable roof with knee walls: level ceiling = 9, plate = 7, pitch = 6 -> flat middle + sloped side strips
  const p = simplePlan({
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 7, pitch: 6, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  const out = await build(p);
  const cs = ceilingMeshes(out);
  assert.equal(cs.length, 1);
  const tris = meshTris2D(cs[0]);
  const totalArea = tris.reduce((s, t) => s + t.area, 0);
  const roomArea = 20 * 16;
  assert.ok(Math.abs(totalArea - roomArea) <= roomArea * 0.005, `total area ${totalArea} within 0.5% of ${roomArea}`);
  assert.ok(maxOverlapArea(tris) < 1e-6, 'no overlapping triangles');
  assert.ok(tris.every(t => t.area >= 1e-3), 'no slivers under 1e-3 ft2');
  const flatTris = tris.filter(t => t.pts.every(pt => Math.abs(pt[2] - 9) < 1e-4));
  const slopedTris = tris.filter(t => t.pts.some(pt => pt[2] < 8.99));
  assert.ok(flatTris.length > 0, 'has flat middle');
  assert.ok(slopedTris.length > 0, 'has roof-following side strips');
  const ny = Array.from(cs[0].geometry.attributes.normal.array).filter((_, i) => i % 3 === 1);
  assert.ok(ny.every(y => y < 0), 'all normals face downward');
});

await test('stair_hole_cut_from_flat_ceiling', async () => {
  // Two-storey house with a stair rising from L1 (0) to L2 (9) inside r1
  const p = simplePlan({
    levels: [
      { id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, 20, 16) },
      { id: 'L2', elevation: 9, ceiling: 8, outline: square(0, 0, 20, 16) },
    ],
    rooms: [
      { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
      { id: 'r2', level: 'L2', polygon: square(0, 0, 20, 16), state: 'settled' },
    ],
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 17, pitch: 6, ridge: 'x', overhang: 1, level: 'L2' }],
    stairs: [{ id: 'st1', level: 'L1', from: [4, 6], to: [14, 6], width: 3, risers: 14, rise_to: 9, style: 'open', rail: 'both', state: 'settled' }],
  });
  const out = await build(p);
  const r1Ceilings = ceilingMeshes(out).filter(o => o.userData.pieceId === 'r1');
  const r2Ceilings = ceilingMeshes(out).filter(o => o.userData.pieceId === 'r2');
  assert.ok(r1Ceilings.length >= 1 && r2Ceilings.length >= 1);

  const r1Tris = r1Ceilings.flatMap(meshTris2D);
  const r1Area = r1Tris.reduce((s, t) => s + t.area, 0);
  const expectedR1Area = 20 * 16 - 10 * 3; // 320 - 30 = 290
  assert.ok(Math.abs(r1Area - expectedR1Area) <= expectedR1Area * 0.005, `r1 area ${r1Area} vs ${expectedR1Area}`);
  // Center of stair hole (9, 6) must NOT lie inside any r1 ceiling triangle
  assert.ok(!r1Tris.some(t => pointInTri2D([9, 6], t.pts)), 'stair hole must be cut out of L1 ceiling');
  assert.ok(maxOverlapArea(r1Tris) < 1e-6, 'no overlapping triangles around stair hole');

  // L2 ceiling (z=17) must NOT have the L1->L2 stair cut out of it!
  const r2Tris = r2Ceilings.flatMap(meshTris2D);
  const r2Area = r2Tris.reduce((s, t) => s + t.area, 0);
  assert.ok(Math.abs(r2Area - 320) <= 320 * 0.005, `r2 full ceiling area ${r2Area} vs 320`);
  assert.ok(r2Tris.some(t => pointInTri2D([9, 6], t.pts)), 'L2 ceiling stays continuous above L1->L2 stair');
});

await test('sunken_room_keeps_level_ceiling_line', async () => {
  const p = simplePlan({
    rooms: [{ id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), floor_offset_ft: -2, state: 'settled' }],
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 12, pitch: 4, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  const out = await build(p);
  const cs = ceilingMeshes(out);
  assert.equal(cs.length, 1);
  cs[0].geometry.computeBoundingBox();
  near(cs[0].geometry.boundingBox.min.y, 9, 1e-4, 'sunken room ceiling stays at level.elevation + level.ceiling');
  near(cs[0].geometry.boundingBox.max.y, 9, 1e-4);
});

await test('porch_under_shed_roof_flat_at_plate_and_false_gives_underside_only', async () => {
  const porchPoly = [[4, -8], [16, -8], [16, 0], [4, 0]];
  const shed = { id: 'pr', roof: 'pr', kind: 'shed', low_side: 'y0', pitch: 3, plate: 8.5, overhang: 1, level: 'L1', rect: [4, -8, 16, 0] };
  const main = { id: 'rf', roof: 'rf', kind: 'gable', ridge: 'x', pitch: 6, plate: 10, overhang: 1, level: 'L1', rect: [0, 0, 20, 16] };

  // 1) Porch room with flat_ceiling default (on)
  const pOn = simplePlan({
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
    rooms: [
      { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
      { id: 'p1', kind: 'porch', level: 'L1', polygon: porchPoly, state: 'settled' },
    ],
    porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
    roofSections: [main, shed],
  });
  const outOn = await build(pOn);
  const pCs = ceilingMeshes(outOn).filter(o => o.userData.pieceId === 'p1');
  assert.equal(pCs.length, 1, 'porch gets one flat ceiling mesh');
  const pc = pCs[0];
  pc.geometry.computeBoundingBox();
  const bb = pc.geometry.boundingBox;
  near(bb.min.y, 8.5 - 0.25 - 0.02, 1e-4, 'porch flat ceiling at plate underside');
  near(bb.max.y, 8.5 - 0.25 - 0.02, 1e-4, 'porch ceiling is completely flat');
  near(bb.min.x, 4, 1e-4); near(bb.max.x, 16, 1e-4);
  near(bb.min.z, 0, 1e-4); near(bb.max.z, 8, 1e-4);
  assert.equal(pc.material.name, 'porch_ceiling', 'default porch ceiling uses porch_ceiling role');
  const pTris = meshTris2D(pc);
  near(pTris.reduce((s, t) => s + t.area, 0), 12 * 8, 0.5, 'porch ceiling area equals porch footprint');

  // 2) Porch ceiling_material overrides porch_ceiling role
  pOn.buildings[0].rooms[1].ceiling_material = { id: 'choice' };
  const outMat = await build(pOn);
  const pcMat = ceilingMeshes(outMat).find(o => o.userData.pieceId === 'p1');
  assert.equal(pcMat.material.userData.materialId, 'choice', 'porch ceiling_material wins');

  // 3) Porch with flat_ceiling: false -> no porch room ceiling mesh (only roof underside)
  const pOff = simplePlan({
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
    rooms: [
      { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
      { id: 'p1', kind: 'porch', level: 'L1', polygon: porchPoly, state: 'settled', flat_ceiling: false },
    ],
    porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
    roofSections: [main, shed],
  });
  const outOff = await build(pOff);
  assert.equal(ceilingMeshes(outOff).filter(o => o.userData.pieceId === 'p1').length, 0, 'flat_ceiling: false draws no porch ceiling');

  // 4) Unlinked porch (in b.porches without a room record, like demo house) also gets flat ceiling
  const pUnlinked = simplePlan({
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
    rooms: [{ id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' }],
    porches: [{ id: 'p-only', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
    roofSections: [main, shed],
  });
  const outUnlinked = await build(pUnlinked);
  const uCs = ceilingMeshes(outUnlinked).filter(o => o.userData.pieceId === 'p-only');
  assert.equal(uCs.length, 1, 'detail-only porch gets flat ceiling');
  uCs[0].geometry.computeBoundingBox();
  near(uCs[0].geometry.boundingBox.min.y, 8.23, 1e-4);
  near(uCs[0].geometry.boundingBox.max.y, 8.23, 1e-4);
  assert.equal(uCs[0].material.name, 'porch_ceiling');

  // 5) Porch with no roof over it -> level ceiling line
  const pNoRoof = simplePlan({
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
    rooms: [{ id: 'p1', kind: 'porch', level: 'L1', polygon: porchPoly, state: 'settled' }],
    porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
    roofSections: [],
  });
  const outNoRoof = await build(pNoRoof);
  const nrCs = ceilingMeshes(outNoRoof).filter(o => o.userData.pieceId === 'p1');
  assert.equal(nrCs.length, 1);
  nrCs[0].geometry.computeBoundingBox();
  near(nrCs[0].geometry.boundingBox.min.y, 10, 1e-4, 'unroofed porch uses level ceiling line');

  // 6) Porch under a supported roof with prepared.hasFlat -> draws only ONE flat ceiling (no z-fighting)
  const supAwning = {
    id: 'aw1', roof: 'aw1', level: 'L1', kind: 'shed', low_side: 'y0', pitch: 3, plate: 8.5, overhang: 0,
    thickness_ft: 0.3, fascia: true, rect: [4, -8, 16, 0], area: porchPoly,
    edges: porchPoly.map((_, i) => ({ setting: i === 0 ? 'sloped' : 'gable', pitch: 3, overhang_ft: 0 })),
    host: { wall: 'L1w0', edge: 2 },
    support: { kind: 'brace', style: 'arched', count: 2, inset_ft: 0.8 },
    underside: { kind: 'flat', drop_ft: 0 },
  };
  const pSupFlat = simplePlan({
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
    rooms: [
      { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
      { id: 'p1', kind: 'porch', level: 'L1', polygon: porchPoly, state: 'settled' },
    ],
    porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
    roofSections: [main, supAwning],
    roofs: [supAwning],
  });
  const outSupFlat = await build(pSupFlat);
  // Roof's own undersideGeometry flat ceiling draws; room flat ceiling is suppressed over that area
  assert.equal(ceilingMeshes(outSupFlat).filter(o => o.userData.pieceId === 'p1').length, 0,
    'supported roof with hasFlat owns the single flat ceiling (no duplicate/z-fighting)');
});

await test('domain_grouping_under_upper_floor_vs_roof', async () => {
  // Partial upper storey: L1 room spans x=0..40, L2 spans x=0..20 (elevation 9 -> slab bottom 8.2, and test high L2 at elevation 11 -> slab bottom 10.2 > flatZ 9)
  for (const l2Elev of [9, 11]) {
    const p = simplePlan({
      levels: [
        { id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, 40, 16) },
        { id: 'L2', elevation: l2Elev, ceiling: 8, outline: square(0, 0, 20, 16) },
      ],
      rooms: [
        { id: 'r1', level: 'L1', polygon: square(0, 0, 40, 16), state: 'settled' },
        { id: 'r2', level: 'L2', polygon: square(0, 0, 20, 16), state: 'settled' },
      ],
      roofSections: [
        { id: 'rf_hi', kind: 'gable', rect: [0, 0, 20, 16], plate: l2Elev + 8, pitch: 6, ridge: 'x', overhang: 1, level: 'L2' },
        { id: 'rf_lo', kind: 'gable', rect: [20, 0, 40, 16], plate: 9, pitch: 6, ridge: 'x', overhang: 1, level: 'L1' },
      ],
    });
    const out = await build(p);
    const r1Cs = ceilingMeshes(out).filter(o => o.userData.pieceId === 'r1');
    assert.equal(r1Cs.length, 2, `l2Elev=${l2Elev}: r1 splits across L2 slab group and roof group`);
    const underL2 = r1Cs.find(o => out.groups.levels['a:L2'].children.includes(o.parent));
    const underRoof = r1Cs.find(o => out.groups.roof.children.includes(o.parent));
    assert.ok(underL2 && underRoof, `l2Elev=${l2Elev}: both L2 and roof domain groups present`);
    underL2.geometry.computeBoundingBox();
    underRoof.geometry.computeBoundingBox();
    near(underL2.geometry.boundingBox.min.x, 0, 1e-4);
    near(underL2.geometry.boundingBox.max.x, 20, 1e-4);
    near(underRoof.geometry.boundingBox.min.x, 20, 1e-4);
    near(underRoof.geometry.boundingBox.max.x, 40, 1e-4);
    const expectedUnderL2Z = l2Elev === 9 ? 9 - 0.8 - 0.02 : 9.0;
    near(underL2.geometry.boundingBox.min.y, expectedUnderL2Z, 1e-4, `l2Elev=${l2Elev} under-L2 height`);
    near(underL2.geometry.boundingBox.max.y, expectedUnderL2Z, 1e-4);
  }
});

await test('concave_l_shaped_room_exact_area_no_overlap', async () => {
  const lPoly = [[0, 0], [20, 0], [20, 8], [10, 8], [10, 16], [0, 16]];
  const p = simplePlan({
    levels: [{ id: 'L1', elevation: 0, ceiling: 9, outline: lPoly }],
    rooms: [{ id: 'r1', level: 'L1', polygon: lPoly, state: 'settled' }],
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 7.5, pitch: 6, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  const out = await build(p);
  const cs = ceilingMeshes(out);
  assert.equal(cs.length, 1);
  const tris = meshTris2D(cs[0]);
  const expectedArea = 20 * 8 + 10 * 8; // 240 ft2
  const actualArea = tris.reduce((s, t) => s + t.area, 0);
  assert.ok(Math.abs(actualArea - expectedArea) <= expectedArea * 0.005, `L-room area ${actualArea} vs ${expectedArea}`);
  assert.ok(maxOverlapArea(tris) < 1e-6, 'L-room no overlapping triangles');
  assert.ok(tris.every(t => t.area >= 1e-3), 'L-room no slivers under 1e-3 ft2');
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code if code is not None else 1)
