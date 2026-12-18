"""Flat room & porch ceiling geometry, clipping, stair holes, finishes and domain grouping."""
import json
import os
from pathlib import Path
import sys

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from test_twin_untouched_house_js import COMMON  # noqa: E402
from twin_editor_dom import run_node  # noqa: E402

DRIVER = COMMON + r"""
const { flatCeilingOn, ceilingPatches, flatCeilingPatches, lowestSupportHeight, verticalFaces, withoutCeilingFaces } = await import(file('static/twin/twin_ceilings.js'));
const { roofLowersCeiling } = await import(file('static/twin/ceiling_slots.js'));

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

await test('household_courtyard_keeps_floor_level_cover_with_default_ceilings', async () => {
  const out = await build(input.household);
  const { createSkyCover } = await import(file('static/twin/sky/sky_cover.js'));
  const b = input.household.buildings.find(b => b.id === 'main-house');
  const angle = b.rotation * Math.PI / 180;
  const world = (x, y) => [(b.position[0] + x * Math.cos(angle) - y * Math.sin(angle)) * .3048,
    -(b.position[1] + x * Math.sin(angle) + y * Math.cos(angle)) * .3048];
  const cover = createSkyCover(input.household, out.roofSurfaces);
  const points = [[31.7, 62.5], [31.7, 64], [42.3, 62.5], [42.3, 64]].map(([x, y]) => world(x, y));
  points.push([15.43, -28.754]); // Review's reported courtyard probe.
  for (const [wx, wz] of points) {
    const top = cover.coverTop(wx, wz), open = cover.open(wx, .5, wz);
    console.log(`  courtyard (${wx}, ${wz}): coverTop=${top}, open(.5)=${open}`);
    assert.ok(open > 0, 'courtyard notch remains open to weather');
    assert.ok(top <= .01, `courtyard proxy stays at floor level: ${top}`);
  }
  const [x, z] = world(38, 50);
  assert.equal(cover.open(x, .5, z), 0, 'inside the room stays covered');
  const proxy = out.pickObjects.get(`${b.id}:room:6ce76d8d66c442c1a48afbab91c7bd5e`);
  proxy.geometry.computeBoundingBox();
  assert.ok(proxy.geometry.boundingBox.max.y >= 10, 'full ceiling height retained for picking');
});

// Same generator with only ceiling batching disabled: geometry and capture
// comparisons exercise the real pipeline without a second implementation.
registerHooks({ resolve(spec, ctx, next) {
  if (spec === 'unbatched-generator') return { url: file('static/twin/twin_generator.js') + '?unbatched', shortCircuit: true };
  if (spec === 'ghost-observed-generator') return { url: file('static/twin/twin_generator.js') + '?ghost-observed', shortCircuit: true };
  return next(spec, ctx);
}, load(url, ctx, next) {
  if (url.endsWith('?ghost-observed')) {
    const result = next(url.slice(0, -15), ctx);
    const anchor = '    for (const [key, { data }] of records) if (data.ghost)';
    assert.ok(result.source.includes(anchor), 'observe ceilings before ghost presentation batching');
    return { ...result, source: result.source.replace(anchor, '    globalThis.__ghostCeilingCapture?.(root);\n' + anchor) };
  }
  if (!url.endsWith('?unbatched')) return next(url, ctx);
  const result = next(url.slice(0, -10), ctx);
  return { ...result, source: result.source.replace('if (!o.isMesh ||', "if (!o.isMesh || o.userData.part === 'ceiling' ||") };
} });
const unbatched = await import('unbatched-generator');
const ghostObserved = await import('ghost-observed-generator');

await test('ceiling_bucket_never_absorbs_other_parts_with_the_same_material', () => {
  const group = new THREE.Group(), material = new THREE.MeshStandardMaterial();
  for (const [pieceId, part] of [['r1', 'ceiling'], ['r2', 'ceiling'], ['wall', 'body']]) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), material);
    Object.assign(mesh.userData, { pieceId, part, buildingId: 'a', kind: 'room' });
    group.add(mesh);
  }
  G.mergeStatic(group, { perPiece: true });
  assert.equal(group.children.length, 2);
  const ceiling = group.children.find(o => o.userData.part === 'ceiling');
  assert.deepEqual(ceiling.userData.snapRanges.map(r => r.pieceId), ['r1', 'r2']);
  assert.equal(ceiling.material, material, 'existing material instance retained');
});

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

await test('porch_post_refresh_keeps_ceiling_out_of_concave_room_cover', async () => {
  const poly = [[0, 0], [20, 0], [20, 8], [10, 8], [10, 16], [0, 16]];
  const porch = { id: 'p1', level: 'L1', polygon: poly, floor: 0,
    columns: [{ at: [1, 1], size: .5 }] };
  const p = simplePlan({ levels: [{ id: 'L1', elevation: 0, ceiling: 9, outline: poly }],
    rooms: [{ id: 'p1', kind: 'porch', level: 'L1', polygon: poly, state: 'settled' }], porches: [porch],
    roofSections: [[0, 0, 20, 8], [0, 8, 10, 16]].map((rect, i) => ({
      id: `roof${i}`, kind: 'gable', rect, plate: 10, pitch: 6, ridge: 'x', overhang: 0, level: 'L1',
    })) });
  const out = await build(p), model = out.buildings.get('a').model;
  const { createSkyCover } = await import(file('static/twin/sky/sky_cover.js'));
  const proxy = out.pickObjects.get('a:p1'), fullBox = out.pieceBounds.get('a:p1').box.clone();
  const check = label => {
    const cover = createSkyCover(p, out.roofSurfaces), x = 16 * .3048, z = -13 * .3048;
    const top = cover.coverTop(x, z), open = cover.open(x, .5, z);
    console.log(`  porch ${label}: coverTop=${top}, open(.5)=${open}`);
    assert.ok(open > 0, `${label}: notch stays open`);
    assert.ok(top <= .01, `${label}: notch cover stays at floor level: ${top}`);
    assert.equal(cover.open(5 * .3048, .5, -5 * .3048), 0, `${label}: drawn ceiling still covers room`);
    assert.ok(out.pieceBounds.get('a:p1').box.equals(fullBox), 'picking and framing keep full bounds');
    assert.equal(Object.keys(proxy.userData).includes('coverPositions'), false, 'cover buffer is non-enumerable');
  };
  const initial = createSkyCover(p, out.roofSurfaces);
  assert.ok(initial.coverTop(16 * .3048, -13 * .3048) > .01, 'near post retains legacy expanded porch cover');
  // A near post historically expands the whole cover box to its top.
  // Move it beyond the 4 ft vicinity so that only the floor box should remain.
  porch.columns[0].at = [40, 40];
  const generate = model.postGeometry.get('p1');
  for (const [id, geometry] of generate.columns(porch)) {
    geometry.computeBoundingBox();
    out.pieceBounds.get(`a:${id}`).box.copy(geometry.boundingBox);
    geometry.dispose();
  }
  generate.refreshCover(porch);
  assert.equal(out.roofSurfaces.get('a').refreshPostCover(), true);
  check('after remote post move');
  porch.columns = [];
  generate.refreshCover(porch);
  assert.equal(out.roofSurfaces.get('a').refreshPostCover(), true);
  check('after last post removed');
});

for (const singleton of [true, false]) await test(`ceiling_bake_receivers_${singleton ? 'singletons' : 'batch'}_match_editor_viewer_and_tiers`, async () => {
  const { materialParts } = await import(file('static/twin/bake/bindings.js'));
  const { covered, packAtlas, applyAtlas } = await import(file('static/twin/bake/atlas_transport.js'));
  const { registerBakeSource, BAKE_SOURCE_TIER } = await import(file('static/twin/bake/source.js'));
  const { withoutSurfaceMaterials } = await import(file('static/twin/bake/geometry_key.js'));
  const p = simplePlan({
    rooms: [0, 1].map(i => ({ id: `r${i}`, level: 'L1', polygon: square(i * 10, 0, 10, 16),
      state: 'settled', ...(singleton ? { ceiling_material: { id: i ? 'paint' : 'choice' } } : {}) })),
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 12, pitch: 4, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  const k = kit(); k.manifest.paint = { ...k.manifest.choice, params: { tint: '#eeeeee' } };
  let expectedKey;
  for (const tier of ['low', 'medium', 'high', 'max']) for (const editableLevel of [null, 'a:L1']) {
    const out = G.buildTwin(p, k, tier, { viewing: !editableLevel, editableLevel }); await out.ready;
    // twin_view's editor provider uses viewer topology for its canonical source.
    if (editableLevel) registerBakeSource(out.root, () => G.buildTwin(withoutSurfaceMaterials(p),
      { ...k, manifest: {} }, BAKE_SOURCE_TIER, { viewing: true, bakeSource: true }).root);
    out.root.updateMatrixWorld(true);
    const cs = ceilingMeshes(out);
    assert.equal(cs.length, singleton ? 2 : 1, 'exercise the intended batching path');
    for (const c of cs) assert.equal(A.atlasMesh(c), true, 'every ceiling is a receiver');
    const receivers = A.prepareReceivers(out.root, p);
    for (const c of cs) assert.ok(receivers.includes(c), 'ceiling prepared');
    const atlas = A.buildAtlas(out.root, p, layout);
    expectedKey ??= atlas.key;
    assert.equal(atlas.key, expectedKey, `${tier} editable=${editableLevel} canonical atlas key`);
    const assertBound = atlas => {
      for (const c of cs) {
        assert.ok(atlas.room.charts.some(chart => materialParts(chart).some(part => part.mesh === c && part.faces.length)), 'ceiling has chart faces');
        const { uv3, lmLightPage } = c.geometry.attributes;
        assert.ok(uv3 && lmLightPage, 'ceiling has lightmap addressing');
        for (let i = 0; i < lmLightPage.count; i++) {
          assert.ok(lmLightPage.getX(i) >= 0, 'every ceiling vertex has a page');
          assert.ok(Number.isFinite(uv3.getX(i)) && Number.isFinite(uv3.getY(i)));
        }
      }
    };
    assertBound(atlas);
    const restored = applyAtlas(packAtlas(atlas, covered(out.root)), out.root, layout);
    assert.equal(restored.key, expectedKey, 'transport preserves the atlas key');
    assertBound(restored);
  }
});

await test('vaulted_and_porch_singleton_ceilings_receive_baked_light', async () => {
  const p = simplePlan({
    rooms: [{ id: 'vault', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled', flat_ceiling: false, ceiling_material: { id: 'choice' } }],
    porches: [{ id: 'porch', level: 'L1', polygon: square(0, -8, 16, 8), floor: 0, columns: [] }],
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 9, pitch: 6, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  const out = await build(p), cs = ceilingMeshes(out);
  assert.equal(cs.length, 2, 'one vaulted ceiling and one porch ceiling');
  for (const c of cs) assert.equal(A.atlasMesh(c), true);
  A.buildAtlas(out.root, p, layout);
  for (const c of cs) assert.ok(Array.from(c.geometry.attributes.lmLightPage.array).every(page => page >= 0),
    `${c.userData.pieceId} missing pages: ${Array.from(c.geometry.attributes.lmLightPage.array).filter(page => page < 0).length}`);
});

await test('vaulted_bake_source_keeps_surface_presence_at_every_finish_scope', async () => {
  const { withoutSurfaceMaterials } = await import(file('static/twin/bake/geometry_key.js'));
  const { registerBakeSource, BAKE_SOURCE_TIER } = await import(file('static/twin/bake/source.js'));
  for (const scope of ['room', 'level', 'building', 'house']) {
    const p = simplePlan({
      rooms: [{ id: 'vault', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled', flat_ceiling: false }],
      roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 9, pitch: 6, ridge: 'x', overhang: 1, level: 'L1' }],
    });
    const b = p.buildings[0], room = b.rooms[0], ref = { id: 'choice' };
    assert.equal(ceilingMeshes(await build(p)).length, 0, 'unset vaulted room still has no finish surface');
    if (scope === 'room') room.ceiling_material = ref;
    else (scope === 'level' ? b.levels[0] : scope === 'building' ? b : p).materials = { ceiling: ref };
    const neutral = withoutSurfaceMaterials(p);
    if (scope === 'room' || scope === 'level') {
      const k = kit();
      const source = G.buildTwin(neutral, { ...k, manifest: {} }, BAKE_SOURCE_TIER,
        { viewing: true, bakeSource: true }); await source.ready;
      assert.equal(ceilingMeshes(source).length, 1, `${scope} neutral source draws the vaulted ceiling`);
      for (const tier of ['low', 'high']) {
        let viewerKey;
        for (const editableLevel of [null, 'a:L1']) {
          const out = G.buildTwin(p, k, tier, { viewing: !editableLevel, editableLevel }); await out.ready;
          if (editableLevel) registerBakeSource(out.root, () => source.root);
          out.root.updateMatrixWorld(true);
          const cs = ceilingMeshes(out);
          assert.equal(cs.length, 1, `${scope} ${tier} editable=${editableLevel} draws the vaulted ceiling`);
          A.prepareReceivers(out.root, p);
          const atlas = A.buildAtlas(out.root, p, layout);
          viewerKey ??= atlas.key;
          assert.equal(atlas.key, viewerKey, `${scope} ${tier} editor and viewer atlas keys match`);
          for (const c of cs) {
            const pages = c.geometry.attributes.lmLightPage;
            assert.ok(pages, 'vaulted ceiling has lightmap addressing');
            assert.equal(pages.count, c.geometry.attributes.position.count);
            assert.ok(Array.from(pages.array).every(page => page >= 0),
              `${scope} ${tier} editable=${editableLevel} every vaulted ceiling vertex is paged`);
          }
        }
      }
    }
    assert.deepEqual(neutral.buildings[0].rooms[0].ceiling_material, {}, scope + ' retains presence only');
    assert.deepEqual(withoutSurfaceMaterials(neutral), neutral, 'normalization is idempotent');
    const out = await build(p), cs = ceilingMeshes(out);
    assert.equal(cs.length, 1);
    const atlas = A.buildAtlas(out.root, p, layout);
    assert.ok(Array.from(cs[0].geometry.attributes.lmLightPage.array).every(page => page >= 0), scope + ' vaulted surface is charted');
    ref.id = 'another-finish';
    assert.deepEqual(withoutSurfaceMaterials(p), neutral, 'changing the finish keeps neutral geometry');
    assert.equal(A.buildAtlas((await build(p)).root, p, layout).key, atlas.key, 'finish choice keeps atlas key');
  }
});

for (const state of ['ghost', 'proposal']) await test(`${state}_ceilings_stay_out_of_the_bake`, async () => {
  const p = simplePlan({
    rooms: [0, 1].map(i => ({ id: `r${i}`, level: 'L1', polygon: square(i * 10, 0, 10, 16), state })),
    porches: [{ id: 'porch', level: 'L1', polygon: square(0, -8, 16, 8), floor: 0, columns: [], state }],
  });
  let ghostCeilings;
  // Ghost presentation batches floors and ceilings together, retaining the
  // first part's tag. Observe the real ceilings before that presentation step.
  globalThis.__ghostCeilingCapture = root => {
    ghostCeilings = ceilingMeshes({ root }).filter(o => o.userData.ghost);
  };
  let out;
  try { out = await build(p, kit(), state === 'ghost' ? ghostObserved : G); }
  finally { delete globalThis.__ghostCeilingCapture; }
  const cs = state === 'ghost' ? ghostCeilings : ceilingMeshes(out);
  assert.ok(cs.length, `${state} ceiling is drawn`);
  // Check the final ghost presentation batches too: they include those ceiling
  // vertices even though they no longer retain individual part tags.
  const receivers = state === 'ghost' ? [...cs, ...rendered(out).filter(o => o.userData.ghost)] : cs;
  for (const c of receivers) {
    assert.ok(!c.userData.merged, 'nonsettled ceilings stay outside static merging');
    assert.equal(A.atlasMesh(c), false, 'nonsettled ceiling is not a receiver');
  }
});

await test('ceiling_batches_preserve_room_geometry_ownership_capture_and_visibility', async () => {
  const { createPieceVisibility } = await import(file('static/twin/twin_visibility.js'));
  const p = simplePlan({
    levels: [
      { id: 'L1', elevation: 0, ceiling: 9, outline: square(0, 0, 30, 16) },
      { id: 'L2', elevation: 9, ceiling: 8, outline: square(0, 0, 30, 16) },
    ],
    rooms: ['L1', 'L2'].flatMap(level => [0, 1, 2].map(i => ({
      id: `${level}r${i}`, level, polygon: square(i * 10, 0, 10, 16), state: 'settled',
      ...(level === 'L2' && i === 2 ? { ceiling_material: { id: 'choice' } } : {}),
    }))),
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 30, 16], plate: 16, pitch: 6, ridge: 'x', overhang: 1, level: 'L2' }],
  });
  for (const editableLevel of [null, 'a:L2']) {
    const before = unbatched.buildTwin(p, kit(), 'low', { editableLevel }); await before.ready;
    const out = G.buildTwin(p, kit(), 'low', { editableLevel }); await out.ready;
    out.root.updateMatrixWorld(true);
    const cs = ceilingMeshes(out), originals = ceilingMeshes(before);
    assert.equal(originals.length, 6, 'unbatched control has six room ceilings');
    assert.equal(cs.length, 3, 'one ceiling batch per parent/material, including in editable level');
    for (const c of cs) {
      assert.equal(cs.filter(o => o.parent.name === c.parent.name && o.material === c.material).length, 1);
      assert.equal(c.userData.buildingId, 'a');
      assert.ok(c.userData.snapRanges.length);
      assert.deepEqual(c.geometry.userData.snapRanges, c.userData.snapRanges);
      for (const r of c.userData.snapRanges) {
        assert.equal(r.part, 'ceiling'); assert.equal(r.buildingId, 'a');
        assert.ok(r.surfaceRef?.id, 'resolved surface ref retained per room');
        const original = originals.find(o => o.userData.pieceId === r.pieceId);
        assert.equal(c.parent.name, original.parent.name, 'support domain retained');
        const pos = c.geometry.attributes.position.array.slice(r.start * 3, (r.start + r.count) * 3);
        const originalPositions = original.geometry.attributes.position.array;
        assert.equal(pos.length, originalPositions.length);
        assert.ok(pos.every((v, i) => v === originalPositions[i]), 'room triangles unchanged (signed zero is equivalent)');
        assert.ok(out.pieces.get(`a:${r.pieceId}`).includes(c), 'piece registry points at live batch');
        assert.ok(out.pieces.get(`a:${r.pieceId}`).every(o => o.parent), 'no detached render objects');
      }
    }
    assert.equal(cs.flatMap(meshTris2D).length, originals.flatMap(meshTris2D).length);
    near(cs.flatMap(meshTris2D).reduce((s,t) => s+t.area,0), 960, 1e-4, 'covered area unchanged');
    assert.equal(new Set(rendered(out).map(o => o.material)).size, new Set(rendered(before).map(o => o.material)).size);
    assert.deepEqual(out.roofSurfaces.get('a').slabPositions, before.roofSurfaces.get('a').slabPositions);
    assert.deepEqual(out.roofSurfaces.get('a').coverPositions, before.roofSurfaces.get('a').coverPositions);
    const saved = cs.map(c => c.geometry.attributes.position.array.slice());
    const visibility = createPieceVisibility(); visibility.set(['L2r0'], []); visibility.apply(out.root);
    cs.forEach((c, i) => {
      const p = c.geometry.attributes.position.array;
      for (const r of c.userData.snapRanges) {
        const values = p.slice(r.start * 3, (r.start + r.count) * 3);
        const original = saved[i].slice(r.start * 3, (r.start + r.count) * 3);
        if (r.pieceId === 'L2r0') {
          assert.notDeepEqual(values, original, 'hidden room range collapses');
          for (let j = 3; j < values.length; j++) assert.equal(values[j], values[j % 3]);
        } else assert.deepEqual(values, original, 'neighbour room is unchanged');
      }
    });
    visibility.restore(); cs.forEach((c, i) => assert.deepEqual(c.geometry.attributes.position.array, saved[i]));
  }
  // Real view picking still refines each room's original tagged part, even
  // though its render registry now refers to a shared batch.
  const { mountTwin } = await import(file('static/twin/twin_view.js'));
  const shell = new Element(); shell.className = 'editor-shell';
  const host = new Element(); shell.append(host); document.body.append(shell);
  const view = await mountTwin(host, { plan: p, kit: kit(), tier: 'low', bake: false });
  try {
    view.controls.minPolarAngle = 0; view.controls.maxPolarAngle = Math.PI;
    for (const room of p.buildings[0].rooms) {
      const x = room.polygon[0][0] + 4, y = 7, z = room.level === 'L1' ? 7 : 16;
      view.setCameraState({ position: [x * G.FT, z * G.FT, -y * G.FT], target: [(x+.1)*G.FT, (z+1)*G.FT, -y*G.FT] });
      const rect = view.renderer3.domElement.getBoundingClientRect();
      const hit = view.pick(rect.left + rect.width/2, rect.top + rect.height/2);
      assert.equal(hit?.id, room.id, `pick resolves ${room.id}`);
      assert.equal(hit?.part, 'ceiling', 'pick hits drawn ceiling');
      view.setHiddenPieces([room.id], []);
      assert.notEqual(view.pick(rect.left + rect.width/2, rect.top + rect.height/2)?.id, room.id, 'hidden ceiling cannot be picked');
      view.setHiddenPieces([], []);
    }
  } finally { view.dispose(); shell.remove(); }
});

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
  assert.equal(lowestSupportHeight(square(0,0,10),[{group,positions:[0,0,5,10,0,5,10,10,5]}],[],10),Infinity,
    'roof wholly below floor does not lower porch flat line');
  near(lowestSupportHeight(square(0,0,10),[{group,offset:0,positions:[0,0,5,10,0,15,10,10,15]}],[],10),10,1e-5,
    'partly eligible slope is clipped pointwise at floor');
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
  // Stair cut-edge faces now share the existing room ceiling batch. Inspect
  // ownership ranges so the same room assertions exclude the stair's faces.
  const roomTris = id => ceilingMeshes(out).flatMap(o => {
    const triangles = meshTris2D(o);
    const ranges = o.userData.snapRanges?.filter(r => r.pieceId === id) || [];
    return ranges.length ? ranges.flatMap(r => triangles.slice(r.start / 3, (r.start + r.count) / 3))
      : o.userData.pieceId === id ? triangles : [];
  });
  const r1Tris = roomTris('r1'), r2Tris = roomTris('r2');
  assert.ok(r1Tris.length >= 1 && r2Tris.length >= 1);
  const r1Area = r1Tris.reduce((s, t) => s + t.area, 0);
  const expectedR1Area = 20 * 16 - 10 * 3; // 320 - 30 = 290
  assert.ok(Math.abs(r1Area - expectedR1Area) <= expectedR1Area * 0.005, `r1 area ${r1Area} vs ${expectedR1Area}`);
  // Center of stair hole (9, 6) must NOT lie inside any r1 ceiling triangle
  assert.ok(!r1Tris.some(t => pointInTri2D([9, 6], t.pts)), 'stair hole must be cut out of L1 ceiling');
  assert.ok(maxOverlapArea(r1Tris) < 1e-6, 'no overlapping triangles around stair hole');

  // L2 ceiling (z=17) must NOT have the L1->L2 stair cut out of it!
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

await test('translated_wrap_porch_keeps_flat_ceiling_over_dense_deck_grid', async () => {
  // Hand-made stepped house with an L-shaped deck and two mitred shed legs.
  // The upper slab and cross gable subdivide the porch's support patches.
  // Translation used to leave two almost coincident corners in one patch;
  // polygon cleanup deleted both corners and the entire 4.3 sq ft patch.
  for (const [dx, dy] of [[0, 0], [2.999846, -1.429246], [5.999692, 2.858492]]) {
    const move = poly => poly.map(([x, y]) => [x + dx, y + dy]);
    const rect = r => [r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy];
    const deck = move([[13.7, -22.2], [45.1, -22.2], [45.1, -9.9],
      [38.2, -9.9], [38.2, -14.2], [13.7, -14.2]]);
    const upper = move([[-1.3, -16.2], [13.7, -16.2], [13.7, -14.2],
      [38.2, -14.2], [38.2, 18.2], [-1.3, 18.2]]);
    const sheds = [
      { id: 'front', kind: 'shed', rect: rect([13.7, -22.2, 45.1, -14.2]), low_side: 'y0', pitch: 3.5 },
      { id: 'wrap', kind: 'shed', rect: rect([38.2, -22.2, 45.1, -9.9]), low_side: 'x1', pitch: 3.5 * 8 / 6.9 },
    ].map(s => ({ ...s, level: 'L1', plate: 7.75, overhang: .5, porch: true,
      roof_group: 'wrap', edges: [{}, { overhang_ft: .4312499999999995 }, {}, {}] }));
    const p = simplePlan({
      levels: [{ id: 'L1', elevation: 0, ceiling: 9, outline: move(square(0, -14.2, 38.2, 32.4)) },
        { id: 'L2', elevation: 10, ceiling: 8, outline: upper }],
      rooms: [{ id: 'upper', level: 'L2', polygon: upper, state: 'settled' },
        { id: 'p1', kind: 'porch', level: 'L1', polygon: deck, state: 'settled' }],
      porches: [{ id: 'p1', level: 'L1', polygon: deck, floor: 0, columns: [] }],
      roofSections: [
        { id: 'body', kind: 'gable', rect: rect([-1.3, -14.2, 38.2, 18.2]), ridge: 'x', pitch: 8 },
        { id: 'cross', kind: 'gable', rect: rect([-1.3, -16.2, 13.7, 2]), ridge: 'y', pitch: 10 },
      ].map(s => ({ ...s, level: 'L2', plate: 18, overhang: 1 })).concat(sheds),
    });
    const ceilings = ceilingMeshes(await build(p)).filter(o => o.userData.pieceId === 'p1');
    let samples = 0;
    for (let x = 13.7 + .19; x < 45.1; x += .61) for (let y = -22.2 + .17; y < -9.9; y += .59) {
      if (y >= -14.2 && x <= 38.2) continue;
      const hit = new THREE.Raycaster(new THREE.Vector3((x + dx) * .3048, 6 * .3048, -(y + dy) * .3048),
        new THREE.Vector3(0, 1, 0), 0, 4 * .3048).intersectObjects(ceilings, false)[0];
      assert.ok(hit, 'continuous flat porch ceiling at ' + [x + dx, y + dy]);
      assert.ok(hit.face.normal.clone().transformDirection(hit.object.matrixWorld).y < -.99,
        'porch ceiling faces downward');
      near(hit.point.y / .3048, 7.4660927, 1e-4, 'one flat ceiling plane');
      samples++;
    }
    assert.equal(samples, 812, 'dense grid covers both deck legs');
    near(ceilings.flatMap(meshTris2D).reduce((sum, t) => sum + t.area, 0), 280.87, .001,
      'complete deck area survives translation');
  }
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
  near(bb.min.y, 8.5 - 0.25 * Math.hypot(1, 3 / 12) - 0.02, 1e-4, 'porch flat ceiling at slope-normal underside');
  near(bb.max.y, 8.5 - 0.25 * Math.hypot(1, 3 / 12) - 0.02, 1e-4, 'porch ceiling is completely flat');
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
  near(uCs[0].geometry.boundingBox.min.y, 8.5 - .25 * Math.hypot(1, .25) - .02, 1e-4);
  near(uCs[0].geometry.boundingBox.max.y, 8.5 - .25 * Math.hypot(1, .25) - .02, 1e-4);
  assert.equal(uCs[0].material.name, 'porch_ceiling');

  const { authoredGeometry, withoutSurfaceMaterials } = await import(file('static/twin/bake/geometry_key.js'));
  const onGeometry = authoredGeometry(pUnlinked);
  const onKey = A.buildAtlas(outUnlinked.root, pUnlinked, layout).key;
  pUnlinked.buildings[0].porches[0].flat_ceiling = false;
  const outUnlinkedOff = await build(pUnlinked);
  assert.equal(ceilingMeshes(outUnlinkedOff).filter(o => o.userData.pieceId === 'p-only').length, 0,
    'detail-only porch switched off draws no flat ceiling');
  assert.equal(withoutSurfaceMaterials(pUnlinked).buildings[0].porches[0].flat_ceiling, false);
  assert.notEqual(authoredGeometry(pUnlinked), onGeometry, 'porch switch is authored geometry');
  assert.notEqual(A.buildAtlas(outUnlinkedOff.root, pUnlinked, layout).key, onKey, 'porch switch invalidates atlas');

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

  // 6) Porch under a supported roof with prepared.hasFlat -> porch ceiling owns its footprint at cover height (no z-fighting)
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
  const supPorchCs = ceilingMeshes(outSupFlat).filter(o => o.userData.pieceId === 'p1');
  assert.equal(supPorchCs.length, 1, 'porch ceiling owns its footprint under a supported flat cover');
  assert.equal(supPorchCs[0].material.name, 'porch_ceiling', 'porch uses porch_ceiling role under supported flat cover');
  supPorchCs[0].geometry.computeBoundingBox();
  near(supPorchCs[0].geometry.boundingBox.min.y, 8.2, 1e-4, 'porch ceiling sits at cover height 8.2');
  near(supPorchCs[0].geometry.boundingBox.max.y, 8.2, 1e-4);
  const downwardTris = mesh => {
    const p = mesh.geometry.attributes.position, n = mesh.geometry.attributes.normal, idx = mesh.geometry.index;
    const count = idx ? idx.count : p.count, tris = [];
    for (let i = 0; i < count; i += 3) {
      const i0 = idx ? idx.getX(i) : i;
      if (n && n.getY(i0) > -0.99) continue;
      const pts = [0, 1, 2].map(k => {
        const j = idx ? idx.getX(i + k) : i + k;
        return [p.getX(j), -p.getZ(j), p.getY(j)];
      });
      const area2 = (pts[1][0] - pts[0][0]) * (pts[2][1] - pts[0][1]) - (pts[1][1] - pts[0][1]) * (pts[2][0] - pts[0][0]);
      tris.push({ pts, area: Math.abs(area2) * 0.5 });
    }
    return tris;
  };
  const awningDownTris = rendered(outSupFlat)
    .filter(o => o.userData.part !== 'ceiling')
    .flatMap(downwardTris)
    .filter(t => t.pts.every(pt => pt[1] <= 1e-4 && Math.abs(pt[2] - 8.2) < 0.05));
  assert.equal(awningDownTris.length, 0, 'awning underside has no downward faces over full-overlap porch');
  const porchSupTris = supPorchCs.flatMap(downwardTris);
  near(porchSupTris.reduce((s, t) => s + t.area, 0), 12 * 8, 1e-4, 'full porch area covered once');
  assert.ok(maxOverlapArea(porchSupTris) < 1e-6, 'no duplicate/overlapping downward surfaces');
});

await test('lower_storey_supported_flat_awning_does_not_affect_upper_storey_porch', async () => {
  // Two-storey case: L1 supported flat awning at plate 8.5 (ceilingZ 8.2); L2 porch at elevation 12, ceiling 9 (level line 21)
  const porchPoly = [[4, -8], [16, -8], [16, 0], [4, 0]];
  const supAwning = {
    id: 'aw1', roof: 'aw1', level: 'L1', kind: 'shed', low_side: 'y0', pitch: 3, plate: 8.5, overhang: 0,
    thickness_ft: 0.3, fascia: true, rect: [4, -8, 16, 0], area: porchPoly,
    edges: porchPoly.map((_, i) => ({ setting: i === 0 ? 'sloped' : 'gable', pitch: 3, overhang_ft: 0 })),
    host: { wall: 'L1w0', edge: 2 },
    support: { kind: 'brace', style: 'arched', count: 2, inset_ft: 0.8 },
    underside: { kind: 'flat', drop_ft: 0 },
  };
  const main = { id: 'rf', roof: 'rf', kind: 'gable', ridge: 'x', pitch: 6, plate: 21, overhang: 0, level: 'L2', rect: [0, 0, 20, 16] };
  const p = simplePlan({
    levels: [
      { id: 'L1', elevation: 0, ceiling: 12, outline: square(0, 0, 20, 16) },
      { id: 'L2', elevation: 12, ceiling: 9, outline: square(0, 0, 20, 16) },
    ],
    rooms: [
      { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
      { id: 'r2', level: 'L2', polygon: square(0, 0, 20, 16), state: 'settled' },
      { id: 'p2', kind: 'porch', level: 'L2', polygon: porchPoly, state: 'settled' },
    ],
    porches: [{ id: 'p2', level: 'L2', polygon: porchPoly, floor: 12, columns: [] }],
    roofSections: [main, supAwning],
    roofs: [supAwning],
  });
  const out = await build(p);
  const p2Cs = ceilingMeshes(out).filter(o => o.userData.pieceId === 'p2');
  assert.ok(p2Cs.length >= 1, 'L2 porch keeps its ceiling');
  const p2Tris = p2Cs.flatMap(meshTris2D);
  near(p2Tris.reduce((s, t) => s + t.area, 0), 12 * 8, 1e-4, 'full L2 porch area covered');
  assert.ok(maxOverlapArea(p2Tris) < 1e-6, 'no overlap on L2 porch ceiling');
  for (const t of p2Tris) for (const pt of t.pts) {
    const roofLimit = 21 - .25 * Math.hypot(1, .5) - .02;
    near(pt[2], roofLimit, 1e-4, 'porch stays flat at its touching upper roof, unaffected by the L1 awning');
  }
  // L1 awning underside stays intact at 8.2 ft (check rendered downward flat triangles around z=8.2)
  const awDown = rendered(out)
    .filter(o => o.userData.part !== 'ceiling')
    .flatMap(m => {
      const pos = m.geometry.attributes.position, norm = m.geometry.attributes.normal, idx = m.geometry.index;
      const count = idx ? idx.count : pos.count, tris = [];
      for (let i = 0; i < count; i += 3) {
        const i0 = idx ? idx.getX(i) : i;
        if (!norm || norm.getY(i0) > -0.999) continue;
        const pts = [0, 1, 2].map(k => { const j = idx ? idx.getX(i + k) : i + k; return [pos.getX(j), -pos.getZ(j), pos.getY(j)]; });
        if (!pts.every(pt => pt[1] <= 1e-4 && Math.abs(pt[2] - 8.2) < 1e-3)) continue;
        const a2 = (pts[1][0] - pts[0][0]) * (pts[2][1] - pts[0][1]) - (pts[1][1] - pts[0][1]) * (pts[2][0] - pts[0][0]);
        tris.push({ pts, area: Math.abs(a2) * 0.5 });
      }
      return tris;
    });
  near(awDown.reduce((s, t) => s + t.area, 0), 12 * 8, 1e-4, 'L1 awning keeps full underside');
  const lowerGable = {id:'low',roof:'low',kind:'gable',ridge:'x',pitch:4,plate:8,overhang:0,level:'L1',rect:[4,-8,16,0]};
  p.buildings[0].roof.sections=[main,lowerGable];p.buildings[0].roofs=[];
  const gableTris=ceilingMeshes(await build(p)).filter(o=>o.userData.pieceId==='p2').flatMap(meshTris2D);
  near(gableTris.reduce((s,t)=>s+t.area,0),96,1e-4,'L2 porch over lower walled gable keeps full ceiling');
  for(const t of gableTris)for(const pt of t.pts)near(pt[2],21-.25*Math.hypot(1,.5)-.02,1e-4);
});

await test('porch_ceiling_material_under_supported_flat_cover_full_and_partial_overlap', async () => {
  const main = { id: 'rf', roof: 'rf', kind: 'gable', ridge: 'x', pitch: 6, plate: 10, overhang: 1, level: 'L1', rect: [0, 0, 20, 16] };
  const downwardTagged = (out, minZ = 5) => {
    const rows = [];
    for (const m of rendered(out)) {
      const pos = m.geometry.attributes.position, norm = m.geometry.attributes.normal, idx = m.geometry.index;
      const count = idx ? idx.count : pos.count;
      for (let i = 0; i < count; i += 3) {
        const i0 = idx ? idx.getX(i) : i;
        if (!norm || norm.getY(i0) > -0.999) continue;
        const pts = [0, 1, 2].map(k => { const j = idx ? idx.getX(i + k) : i + k; return [pos.getX(j), -pos.getZ(j), pos.getY(j)]; });
        if (!pts.every(pt => pt[2] >= minZ)) continue;
        const a2 = (pts[1][0] - pts[0][0]) * (pts[2][1] - pts[0][1]) - (pts[1][1] - pts[0][1]) * (pts[2][0] - pts[0][0]);
        rows.push({ pts, area: Math.abs(a2) * 0.5, mesh: m });
      }
    }
    return rows;
  };

  for (const [label, porchRect, expectedPorchArea] of [
    ['full_overlap', [4, -8, 16, 0], 12 * 8],
    ['partial_overlap', [4, -8, 20, 0], 16 * 8],
  ]) {
    const [px0, py0, px1, py1] = porchRect;
    const porchPoly = [[px0, py0], [px1, py0], [px1, py1], [px0, py1]];
    const coverPoly = [[4, -8], [16, -8], [16, 0], [4, 0]];
    // Give awning 1 ft front overhang (y = -9..-8) to verify overhang stays in underside while porch keeps override
    const supAwning = {
      id: 'aw1', roof: 'aw1', level: 'L1', kind: 'shed', low_side: 'y0', pitch: 3, plate: 8.5, overhang: 0,
      thickness_ft: 0.3, fascia: true, rect: [4, -8, 16, 0], area: coverPoly,
      edges: coverPoly.map((_, i) => ({ setting: i === 0 ? 'sloped' : 'gable', pitch: 3, overhang_ft: i === 0 ? 1 : 0 })),
      host: { wall: 'L1w0', edge: 2 },
      support: { kind: 'brace', style: 'arched', count: 2, inset_ft: 0.8 },
      underside: { kind: 'flat', drop_ft: 0 },
    };
    const p = simplePlan({
      levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
      rooms: [
        { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
        { id: 'p1', kind: 'porch', level: 'L1', polygon: porchPoly, state: 'settled', ceiling_material: { id: 'choice' } },
      ],
      porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
      roofSections: [main, supAwning],
      roofs: [supAwning],
    });
    const out = await build(p);
    const porchCs = ceilingMeshes(out).filter(o => o.userData.pieceId === 'p1');
    assert.ok(porchCs.length >= 1, `${label}: porch ceiling drawn`);
    for (const c of porchCs) assert.equal(c.material.userData.materialId, 'choice', `${label}: porch ceiling wears override`);

    // Check every rendered horizontal downward triangle (ceiling + merged underside) at ceiling plane in porch + overhang (y <= 0)
    const expectedZ = 8.5 - 3 / 12 - 0.3; // 7.95
    const exteriorDown = downwardTagged(out, 5).filter(t => t.pts.every(pt => pt[1] <= 1e-4 && Math.abs(pt[2] - expectedZ) < 0.05));
    const porchDown = exteriorDown.filter(t => t.mesh.userData.part === 'ceiling' && t.mesh.userData.pieceId === 'p1');
    const awningDown = exteriorDown.filter(t => t.mesh.userData.part !== 'ceiling');
    near(porchDown.reduce((s, t) => s + t.area, 0), expectedPorchArea, 1e-4, `${label}: porch covered once`);
    for (const t of porchDown) for (const pt of t.pts) near(pt[2], expectedZ, 1e-4, `${label}: porch vertex flush at cover height`);
    for (const t of awningDown) for (const pt of t.pts) near(pt[2], expectedZ, 1e-4, `${label}: awning overhang vertex at cover height`);
    near(awningDown.reduce((s, t) => s + t.area, 0), 12 * 1, 1e-4, `${label}: awning keeps 1 ft overhang outside porch`);
    // Zero overlap between porch ceiling and awning underside
    assert.ok(maxOverlapArea(exteriorDown) < 1e-6, `${label}: zero z-fighting between porch ceiling and awning underside`);
    // Every downward triangle overlapping porch interior wears 'choice'
    for (const t of exteriorDown) {
      const cx = (t.pts[0][0] + t.pts[1][0] + t.pts[2][0]) / 3;
      const cy = (t.pts[0][1] + t.pts[1][1] + t.pts[2][1]) / 3;
      if (cx > px0 + 1e-4 && cx < px1 - 1e-4 && cy > py0 + 1e-4 && cy < py1 - 1e-4) {
        assert.equal(t.mesh.material.userData.materialId, 'choice', `${label}: interior triangle wears override`);
      }
    }
  }
});

await test('partial_supported_flat_cover_keeps_porch_ceiling_one_flat_plane_without_step', async () => {
  // Review case: porch x=4..20, y=-8..0; cover x=4..16 at 8.2 ft; level line 10
  const porchPoly = [[4, -8], [20, -8], [20, 0], [4, 0]];
  const coverPoly = [[4, -8], [16, -8], [16, 0], [4, 0]];
  const main = { id: 'rf', roof: 'rf', kind: 'gable', ridge: 'x', pitch: 6, plate: 10, overhang: 1, level: 'L1', rect: [0, 0, 20, 16] };
  const supAwning = {
    id: 'aw1', roof: 'aw1', level: 'L1', kind: 'shed', low_side: 'y0', pitch: 3, plate: 8.5, overhang: 0,
    thickness_ft: 0.3, fascia: true, rect: [4, -8, 16, 0], area: coverPoly,
    edges: coverPoly.map((_, i) => ({ setting: i === 0 ? 'sloped' : 'gable', pitch: 3, overhang_ft: 0 })),
    host: { wall: 'L1w0', edge: 2 },
    support: { kind: 'brace', style: 'arched', count: 2, inset_ft: 0.8 },
    underside: { kind: 'flat', drop_ft: 0 },
  };
  const p = simplePlan({
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
    rooms: [
      { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
      { id: 'p1', kind: 'porch', level: 'L1', polygon: porchPoly, state: 'settled' },
    ],
    porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
    roofSections: [main, supAwning],
    roofs: [supAwning],
  });
  const out = await build(p);
  const pCs = ceilingMeshes(out).filter(o => o.userData.pieceId === 'p1');
  assert.ok(pCs.length >= 1, 'porch ceiling drawn');
  const tris = pCs.flatMap(meshTris2D);
  for (const t of tris) for (const pt of t.pts) near(pt[2], 8.2, 1e-4, 'every porch ceiling vertex at 8.2 ft');
  near(tris.reduce((s, t) => s + t.area, 0), 16 * 8, 1e-4, 'full porch area 128 ft2 covered once');
  assert.ok(maxOverlapArea(tris) < 1e-6, 'no overlapping porch ceiling triangles');
});

await test('tiny_remainder_strip_preserves_full_room_area_within_1e_6', () => {
  // Review case: 10x10 room with coplanar support starting at x=0.00005
  const room = { id: 'r1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]] };
  const supportPos = [
    0.00005, 0, 9.02, 10, 0, 9.02, 10, 10, 9.02,
    0.00005, 0, 9.02, 10, 10, 9.02, 0.00005, 10, 9.02,
  ];
  for (const [label, sameGroup] of [['same_group', true], ['split_group', false]]) {
    const g1 = { name: 'g1' }, g2 = sameGroup ? g1 : { name: 'g2' };
    const patches = flatCeilingPatches(room, [{ group: g1, positions: supportPos }], 9.0, { fallbackGroup: g2 });
    const tris = [...patches.values()].flatMap(posTris2D);
    const totalArea = tris.reduce((s, t) => s + t.area, 0);
    near(totalArea, 100, 1e-6, `${label}: emitted area equals 100 ft2 within 1e-6`);
    assert.ok(maxOverlapArea(tris) < 1e-9, `${label}: zero overlap`);
  }
});

await test('buildingKey_changes_when_default_kit_ceiling_colour_changes', () => {
  const p = simplePlan({
    roofSections: [{ id: 'rf', kind: 'gable', rect: [0, 0, 20, 16], plate: 12, pitch: 4, ridge: 'x', overhang: 1, level: 'L1' }],
  });
  const b = p.buildings[0];
  const k = kit();
  k.materials.ceiling = { asset: 'ceiling', color: '#f4f4f2' };
  k.manifest.ceiling = { revision: 1 };
  const before = G.buildingKey(p, b, k, 'low');
  k.materials.ceiling.color = '#ddeeff';
  const afterColor = G.buildingKey(p, b, k, 'low');
  assert.notEqual(afterColor, before, 'changing kit ceiling colour changes buildingKey');
  k.manifest.ceiling.revision = 2;
  const afterRev = G.buildingKey(p, b, k, 'low');
  assert.notEqual(afterRev, afterColor, 'changing kit ceiling manifest revision changes buildingKey');
  k.materials.ceiling.color = '#f4f4f2';
  k.manifest.ceiling.revision = 1;
  assert.equal(G.buildingKey(p, b, k, 'low'), before, 'restoring kit ceiling restores buildingKey');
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
    const r1Cs = ceilingMeshes(out).flatMap(o => (o.userData.snapRanges || []).filter(r => r.pieceId === 'r1').map(r => {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(o.geometry.attributes.position.array.slice(r.start * 3, (r.start + r.count) * 3), 3));
      return { parent: o.parent, geometry };
    }));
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
    for (const t of meshTris2D(underL2)) for (const p of t.pts) {
      if (p[0] < 20 - .001) near(p[2], expectedUnderL2Z, 1e-4, 'slab ceiling stays flat outside contact tolerance');
    }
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

await test('proposal_and_ghost_porches_under_supported_flat_cover_cut_ceiling_no_zfight', async () => {
  const main = { id: 'rf', roof: 'rf', kind: 'gable', ridge: 'x', pitch: 6, plate: 10, overhang: 1, level: 'L1', rect: [0, 0, 20, 16] };
  const coverPoly = [[4, -8], [16, -8], [16, 0], [4, 0]];
  const supAwning = {
    id: 'aw1', roof: 'aw1', level: 'L1', kind: 'shed', low_side: 'y0', pitch: 3, plate: 8.5, overhang: 0,
    thickness_ft: 0.3, fascia: true, rect: [4, -8, 16, 0], area: coverPoly,
    edges: coverPoly.map((_, i) => ({ setting: i === 0 ? 'sloped' : 'gable', pitch: 3, overhang_ft: 0 })),
    host: { wall: 'L1w0', edge: 2 },
    support: { kind: 'brace', style: 'arched', count: 2, inset_ft: 0.8 },
    underside: { kind: 'flat', drop_ft: 0 },
  };
  const downwardFacesAbove = (out, minZ = 5) => {
    const rows = [];
    for (const m of rendered(out)) {
      const pos = m.geometry.attributes.position, norm = m.geometry.attributes.normal, idx = m.geometry.index;
      const rawCount = idx ? idx.count : pos.count;
      const start = m.geometry.drawRange?.start || 0;
      const count = Number.isFinite(m.geometry.drawRange?.count)
        ? Math.min(rawCount - start, m.geometry.drawRange.count)
        : rawCount - start;
      for (let i = start; i < start + count; i += 3) {
        const i0 = idx ? idx.getX(i) : i;
        if (!norm || norm.getY(i0) > -0.999) continue;
        const pts = [0, 1, 2].map(k => {
          const j = idx ? idx.getX(i + k) : i + k;
          return [pos.getX(j), -pos.getZ(j), pos.getY(j)];
        });
        if (!pts.every(pt => pt[2] >= minZ)) continue;
        const a2 = (pts[1][0] - pts[0][0]) * (pts[2][1] - pts[0][1]) - (pts[1][1] - pts[0][1]) * (pts[2][0] - pts[0][0]);
        const range = Array.isArray(m.userData.snapRanges)
          ? m.userData.snapRanges.find(r => i0 >= r.start && i0 < r.start + r.count)
          : null;
        const meta = range || m.userData;
        rows.push({
          pts, area: Math.abs(a2) * 0.5, mesh: m,
          pieceId: meta.pieceId, kind: meta.kind, part: meta.part || meta.bakePart, ghost: !!meta.ghost,
        });
      }
    }
    return rows;
  };

  const cases = [
    {
      name: 'room_proposal',
      buildPlan: porchPoly => simplePlan({
        levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
        rooms: [
          { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
          { id: 'p1', kind: 'porch', level: 'L1', polygon: porchPoly, state: 'proposal' },
        ],
        porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
        roofSections: [main, supAwning],
        roofs: [supAwning],
      }),
      isGhost: false,
    },
    {
      name: 'detail_proposal',
      buildPlan: porchPoly => simplePlan({
        levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
        rooms: [{ id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' }],
        porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, state: 'proposal', columns: [] }],
        roofSections: [main, supAwning],
        roofs: [supAwning],
      }),
      isGhost: false,
    },
    {
      name: 'room_ghost',
      buildPlan: porchPoly => simplePlan({
        levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: square(0, 0, 20, 16) }],
        rooms: [
          { id: 'r1', level: 'L1', polygon: square(0, 0, 20, 16), state: 'settled' },
          { id: 'p1', kind: 'porch', level: 'L1', polygon: porchPoly, state: 'ghost' },
        ],
        porches: [{ id: 'p1', level: 'L1', polygon: porchPoly, floor: 0.5, columns: [] }],
        roofSections: [main, supAwning],
        roofs: [supAwning],
      }),
      isGhost: true,
    },
  ];

  for (const tc of cases) {
    // 1) Full-overlap fixture: porch == cover [4, -8]..[16, 0]
    const outFull = await build(tc.buildPlan(coverPoly));
    const fullDown = downwardFacesAbove(outFull, 5);
    const fullHits = fullDown.filter(t => pointInTri2D([9.31, -5.77], t.pts));
    assert.equal(fullHits.length, 1, `${tc.name} full: exactly one downward face at (9.31, -5.77)`);
    assert.equal(fullHits[0].pieceId, 'aw1', `${tc.name} full: face belongs to cover aw1`);
    assert.equal(fullHits[0].kind, 'roof', `${tc.name} full: face kind is roof`);
    assert.equal(fullHits[0].part, 'underside', `${tc.name} full: face is cover underside`);
    assert.equal(fullHits[0].ghost, false, `${tc.name} full: face is not ghost`);
    for (const pt of fullHits[0].pts) near(pt[2], 8.2, 1e-4, `${tc.name} full: underside at 8.2 ft`);
    assert.equal(fullDown.filter(t => t.pieceId === 'p1').length, 0, `${tc.name} full: no porch ceiling drawn under cover`);
    const fullCoverDown = fullDown.filter(t => t.pieceId === 'aw1' && t.part === 'underside');
    near(fullCoverDown.reduce((s, t) => s + t.area, 0), 12 * 8, 1e-4, `${tc.name} full: cover keeps full 96 ft2 underside`);

    // 2) Partial-overlap variant: porch extends to x=20 beyond cover x=16
    const partialPoly = [[4, -8], [20, -8], [20, 0], [4, 0]];
    const outPart = await build(tc.buildPlan(partialPoly));
    const partDown = downwardFacesAbove(outPart, 5);
    const partCoverHits = partDown.filter(t => pointInTri2D([9.31, -5.77], t.pts));
    assert.equal(partCoverHits.length, 1, `${tc.name} partial: exactly one downward face at (9.31, -5.77)`);
    assert.equal(partCoverHits[0].pieceId, 'aw1', `${tc.name} partial: face under cover is aw1`);
    assert.equal(partCoverHits[0].part, 'underside', `${tc.name} partial: face under cover is underside`);
    const outsideHits = partDown.filter(t => pointInTri2D([18.17, -4.31], t.pts));
    assert.equal(outsideHits.length, 1, `${tc.name} partial: area outside cover gets one porch ceiling face`);
    assert.equal(outsideHits[0].pieceId, 'p1', `${tc.name} partial: outside ceiling belongs to porch p1`);
    if (tc.isGhost) assert.equal(outsideHits[0].ghost, true, `${tc.name} partial: ghost ceiling stays ghost`);
    else assert.equal(outsideHits[0].part, 'ceiling', `${tc.name} partial: proposal outside face is ceiling`);
    const partPorchDown = partDown.filter(t => t.pieceId === 'p1');
    const partAwDown = partDown.filter(t => t.pieceId === 'aw1' && t.part === 'underside');
    near(partPorchDown.reduce((s, t) => s + t.area, 0), 4 * 8, 1e-4, `${tc.name} partial: porch area outside cover is 32 ft2`);
    near(partAwDown.reduce((s, t) => s + t.area, 0), 12 * 8, 1e-4, `${tc.name} partial: cover keeps full 96 ft2 underside`);
    assert.ok(maxOverlapArea([...partAwDown, ...partPorchDown]) < 1e-6, `${tc.name} partial: zero overlap between cover underside and porch ceiling`);
  }
});


const drawnRoofs = new Map(), ceilingInputs = new Map();
registerHooks({resolve(spec,ctx,next){
 if(spec==='ceiling-probe-generator')return {url:file('static/twin/twin_generator.js')+'?ceiling-probe',shortCircuit:true};
 return next(spec,ctx);
},load(url,ctx,next){
 if(!url.endsWith('?ceiling-probe'))return next(url,ctx);
 const result=next(url.slice(0,-14),ctx);
 let source=result.source.replace('if (!o.isMesh ||', "if (!o.isMesh || o.userData.part === 'ceiling' ||");
 const anchor="    allEnvelope = combinedRoof('visibleRoof'); allRoofLayers = combinedRoof('roofLayers');";
 assert.ok(source.includes(anchor));
 source=source.replace(anchor,anchor+'\n    globalThis.__ceilingRoofProbe(b, allRoofLayers, allSections);');
 source=source.replace('      use(piece, pieceKind, fallbackId);', '      globalThis.__ceilingInputProbe?.(b, piece, level, supports, flatZ, floorZ, cuts);\n      use(piece, pieceKind, fallbackId);');
 return {...result,source};
}});
const probeGenerator=await import('ceiling-probe-generator');
globalThis.__ceilingRoofProbe=(b,roof,sections)=>drawnRoofs.set(b.id,posTris2D(Array.from(roof.positions)).map((t,i)=>({
 ...t, section:sections[roof.section[i]],
 thickness:sections[roof.section[i]].support?.kind&&sections[roof.section[i]].support.kind!=='walls'
   ? sections[roof.section[i]].thickness_ft??.25 : .25,
})));
globalThis.__ceilingInputProbe=(b,piece,level,supports,flatZ,floorZ,cuts)=>ceilingInputs.set(b.id+':'+piece.id,{supports,flatZ,floorZ,cuts});
function plane(t,thickness=.25) {
 const [a,b,c]=t, cross=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
 const dx=((b[2]-a[2])*(c[1]-a[1])-(c[2]-a[2])*(b[1]-a[1]))/cross;
 const dy=((b[0]-a[0])*(c[2]-a[2])-(c[0]-a[0])*(b[2]-a[2]))/cross;
 return {height:p=>a[2]+dx*(p[0]-a[0])+dy*(p[1]-a[1]),depth:thickness*Math.hypot(1,dx,dy)};
}
function outlineDistance(p,polygon) {
 return Math.min(...polygon.map((a,i)=>{const b=polygon[(i+1)%polygon.length],dx=b[0]-a[0],dy=b[1]-a[1];
  const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)));
  return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy);}));
}
function coversSample(p,tri,tolerance=1e-7) {
 const [a,b,c]=tri,sign=Math.sign((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]));
 return tri.every((a,i)=>{const b=tri[(i+1)%3],dx=b[0]-a[0],dy=b[1]-a[1];
  return sign*(dx*(p[1]-a[1])-dy*(p[0]-a[0]))>=-tolerance*Math.hypot(dx,dy);});
}
const surfaceSamples=t=>[...t.pts,...t.pts.map((p,i)=>p.map((v,j)=>(v+t.pts[(i+1)%3][j])/2)),
 [0,1,2].map(j=>t.pts.reduce((s,p)=>s+p[j],0)/3)];
function isBulkhead(t) {
 const [a,b,c]=t.pts,u=b.map((v,i)=>v-a[i]),v=c.map((x,i)=>x-a[i]);
 const cross=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];
 return Math.abs(cross[2])<=Math.hypot(...cross)*1e-5;
}
function triangleArea3D(t) {
 const [a,b,c]=t.pts;
 return new THREE.Vector3(...b).sub(new THREE.Vector3(...a))
  .cross(new THREE.Vector3(...c).sub(new THREE.Vector3(...a))).length()/2;
}
// Inspect surfaces, including edges with no emitted face. Search across small
// clipping gaps and compare planes at the edge, so slopes are not false steps.
function openStepCount(tris,boundaries) {
 const surfaces=tris.filter(t=>!isBulkhead(t)&&t.area>1e-8);
 const faces=tris.filter(t=>isBulkhead(t)&&triangleArea3D(t)>=1e-6);
 const height=(p,center)=>{
  const hits=surfaces.filter(t=>coversSample(p,t.pts,1e-8));
  return hits.length?Math.min(...hits.map(t=>plane(t.pts,0).height(center))):NaN;
 };
 let open=0;
 for(const surface of surfaces)for(let i=0;i<3;i++) {
  const a=surface.pts[i],b=surface.pts[(i+1)%3],len=Math.hypot(b[0]-a[0],b[1]-a[1]);
  if(len<1e-5)continue;
  const dx=(b[0]-a[0])/len,dy=(b[1]-a[1])/len;
  // Partition at nearby geometry vertices, covering every constant incident
  // interval rather than checking just the middle of a long edge.
  const stops=[0,len];
  for(const t of tris)for(const p of t.pts) {
   const run=dx*(p[0]-a[0])+dy*(p[1]-a[1]);
   if(run>1e-5&&run<len-1e-5&&Math.abs(dx*(p[1]-a[1])-dy*(p[0]-a[0]))<=.05)stops.push(run);
  }
  stops.sort((a,b)=>a-b);
  for(let j=0;j+1<stops.length;j++) {
   if(stops[j+1]-stops[j]<1e-5)continue;
   const run=(stops[j]+stops[j+1])/2,center=[a[0]+dx*run,a[1]+dy*run];
   if(Math.min(...boundaries.map(poly=>outlineDistance(center,poly)))<.05+1e-5)continue;
   const across=side=>{
    for(const d of [1e-5,1e-4,.001,.005,.01,.025,.05]) {
     const z=height([center[0]-side*dy*d,center[1]+side*dx*d],center);
     if(Number.isFinite(z))return z;
    }
    return NaN;
   };
   const left=across(1),right=across(-1);
   // Mesh positions are Float32; an authored 0.02 ft seam may round up.
   if(!Number.isFinite(left)||!Number.isFinite(right)||Math.abs(left-right)<=.02+1e-5)continue;
   const intervals=[];
   for(const face of faces) {
    // Intersect the actual face with the across-edge sample ray. Near a T
    // vertex its closing face can turn a corner rather than follow this edge.
    const pts=face.pts.map(p=>[dx*(p[0]-a[0])+dy*(p[1]-a[1]),p[2],dx*(p[1]-a[1])-dy*(p[0]-a[0])]),zs=[];
    for(let k=0;k<3;k++) {
     const p=pts[k],q=pts[(k+1)%3];
     // The generator snaps closing lines within 1e-4 ft; allow that same
     // endpoint displacement without extrapolating a skinny face's slope.
     if(run<Math.min(p[0],q[0])-1e-4||run>Math.max(p[0],q[0])+1e-4)continue;
     if(Math.abs(q[0]-p[0])<1e-8) {
      if(Math.abs(p[2])<=.05+1e-5)zs.push(p[1]);
      if(Math.abs(q[2])<=.05+1e-5)zs.push(q[1]);
     } else {
      const t=Math.max(0,Math.min(1,(run-p[0])/(q[0]-p[0])));
      if(Math.abs(p[2]+t*(q[2]-p[2]))<=.05+1e-5)zs.push(p[1]+t*(q[1]-p[1]));
     }
    }
    if(zs.length)intervals.push([Math.min(...zs),Math.max(...zs)]);
   }
   intervals.sort((a,b)=>a[0]-b[0]);
   let covered=Math.min(left,right);
   for(const [lo,hi] of intervals)if(lo<=covered+1e-4)covered=Math.max(covered,hi);
   if(covered<Math.max(left,right)-1e-4)open++;
  }
 }
 return open;
}
function bulkheadStats(tris, boundaries) {
 const result={facingHigh:0,facingLow:0,facingUnknown:0,outlineBulkheads:0,overlappingPairs:0,
  openSteps:openStepCount(tris,boundaries),zeroArea:tris.filter(t=>triangleArea3D(t)<1e-6).length,
  bulkheadArea:tris.filter(isBulkhead).reduce((s,t)=>s+triangleArea3D(t),0)};
 const surfaces=tris.filter(t=>t.area>1e-8), faces=[];
 for(const t of tris.filter(isBulkhead)) {
  const [a,b,c]=t.pts,u=new THREE.Vector3(...b).sub(new THREE.Vector3(...a)),v=new THREE.Vector3(...c).sub(new THREE.Vector3(...a));
  const n=u.cross(v),len=Math.hypot(n.x,n.y);if(len<1e-7)continue;
   const forward=n.y/len>1e-5||(Math.abs(n.y/len)<=1e-5&&-n.x>0)?1:-1;
   const dx=forward*n.y/len,dy=-forward*n.x/len,offset=dx*a[1]-dy*a[0];
  const pts=t.pts.map(p=>[dx*p[0]+dy*p[1],p[2]]);
  const ends=[Math.min(...pts.map(p=>p[0])),Math.max(...pts.map(p=>p[0]))].map(run=>[dx*run-dy*offset,dy*run+dx*offset]);
  const mid=ends[0].map((x,i)=>(x+ends[1][i])/2);
  if([...ends,mid].every(p=>Math.min(...boundaries.map(poly=>outlineDistance(p,poly)))<.05+1e-5))result.outlineBulkheads++;
  const center=[0,1].map(i=>t.pts.reduce((s,p)=>s+p[i],0)/3);
  const height=side=>{
   for(const distance of [.0001,.001,.01]) {
    const q=[center[0]+side*n.x/len*distance,center[1]+side*n.y/len*distance];
    const hits=surfaces.filter(s=>coversSample(q,s.pts,1e-7));
    if(hits.length)return Math.min(...hits.map(s=>plane(s.pts,0).height(center)));
   }
   return NaN;
  };
  const front=height(1),back=height(-1);
  if(!Number.isFinite(front)||!Number.isFinite(back)||Math.abs(front-back)<1e-5)result.facingUnknown++;
  else if(front>back)result.facingHigh++;else result.facingLow++;
  for(const other of faces) {
    if(Math.abs(dx*other.dy-dy*other.dx)>1e-5 || Math.abs(dx*other.a[1]-dy*other.a[0]-offset)>1e-4)continue;
   const projected=other.tri.pts.map(p=>[dx*p[0]+dy*p[1],p[2]]);
   if(clipTriToTri2D(pts,projected)>1e-6)result.overlappingPairs++;
  }
  faces.push({tri:t,dx,dy,a});
 }
 return result;
}
function assertBulkheads(rows) {
  for(const key of ['facingLow','facingUnknown','outlineBulkheads','overlappingPairs','openSteps','zeroArea'])
  assert.equal(rows.reduce((s,r)=>s+r[key],0),0,key+': '+JSON.stringify(rows.filter(r=>r[key])));
}
async function ceilingProbe(plan, module=probeGenerator) {
 drawnRoofs.clear(); ceilingInputs.clear(); const out=await build(plan,kit(),module), rows=[];
 for(const b of plan.buildings){
  const roofs=(drawnRoofs.get(b.id)||[]).filter(t=>t.area>=5e-9).map(t=>({...t,...plane(t.pts,t.thickness)}));
  // This probe captures room/porch inputs. Stair soffits and cut faces have
  // their own independent geometry/coverage proof in the stairwell tests.
  for(const mesh of ceilingMeshes(out).filter(m=>m.userData.buildingId===b.id&&m.userData.kind!=='stair')){
   const id=mesh.userData.pieceId,room=b.rooms.find(r=>r.id===id)||b.porches.find(p=>p.id===id);
   const level=b.levels.find(l=>l.id===room?.level)||b.levels[0];
   const original=ceilingInputs.get(b.id+':'+id);
   // Dormers deliberately lift the ceiling above a flat room's ceiling line.
   // Keep the original min(flatZ, supports) expectation everywhere else.
   const roofModule=await import(file('static/twin/twin_roof.js'));
   const sections=roofModule.tuckedSections(roofModule.mitredSections(roofModule.joinedSections(b.roof.sections)),b.levels,b.roof.sections);
   const cells=poly=>poly.slice(1,-1).map((p,i)=>[poly[0],p,poly[i+2]]);
   const dormerCuts=[...(roofModule.dormerParentsMap(sections)||[])].flatMap(([s,parents])=>{
    if(s.level&&s.level!==level.id)return [];
    return roofModule.dormerOpeningPolygons(s,parents).flatMap(cells);
   });
   const openingCells=original.cuts.flatMap(cells);
   const ceilingLine=p=>dormerCuts.some(poly=>coversSample(p,poly,1e-5))
    && openingCells.some(poly=>coversSample(p,poly,1e-5))?Infinity:original.flatZ;
   const floor=original.floorZ??level.elevation+(room?.floor_offset_ft||0);
   const roofSet=roofs.filter(t=>Math.max(...t.pts.map(p=>p[2]))>floor);
   const tris=meshTris2D(mesh);let above=0,verticalAbove=0,slabAbove=0,missingSupport=0,maxAbove=0;
   let twoSided=0,outlineExceptions=0,noRoofOver=0,belowFloor=0,tilted=0,bulkheads=0;
   const supportTris=original.supports.flatMap(s=>posTris2D(Array.from(s.positions)));
   const slabs=original.supports.filter(s=>s.level).flatMap(s=>posTris2D(Array.from(s.positions)).map(t=>({...t,...plane(t.pts,0)})));
   for(const tri of tris){
    if(isBulkhead(tri)){bulkheads++;continue;}
    const samples=surfaceSamples(tri);
    const center=samples.at(-1);
    const matches=h=>tri.pts.every(p=>Math.abs(p[2]-h(p))<=.01);
    if(Math.max(...tri.pts.map(p=>p[2]))-Math.min(...tri.pts.map(p=>p[2]))>.01
      && !matches(()=>original.flatZ)&& ![
       ...roofSet.filter(r=>coversSample(center,r.pts,1e-5)&&r.height(center)-r.depth>floor).map(r=>p=>r.height(p)-r.depth-.02),
       ...supportTris.filter(t=>t.area>=5e-9&&coversSample(center,t.pts,1e-5)).map(t=>{const h=plane(t.pts,0).height;return p=>h(p)-.02;})
      ].some(matches)) tilted++;
    for(const p of samples){
     // At a vertical step both surface limits share the same plan edge. Pick
     // the triangle's side within 0.00001 ft (Float32 coordinate precision),
     // then evaluate its plane at the actual vertex/midpoint/centroid.
     const d=Math.hypot(center[0]-p[0],center[1]-p[1]),t=d?Math.min(1,1e-5/d):0;
     const lookup=[p[0]+t*(center[0]-p[0]),p[1]+t*(center[1]-p[1])];
     const valid=roofSet.filter(r=>r.height(p)-r.depth>floor+1e-7);
      const lowering=valid.filter(r=>room.kind==='porch'||roofLowersCeiling(r.section,room,level));
     const covering=valid.filter(r=>coversSample(lookup,r.pts));
     const hits=covering.map(r=>r.height(p)-r.depth),slabHits=slabs.filter(s=>coversSample(lookup,s.pts)).map(s=>s.height(p)-.02);
     // Float32 can put a shared-edge vertex on either incident face. Within
     // 0.00001 ft of that edge use the triangle's incident roof (identified
     // by its center), evaluating every plane at the original sample.
     const lookups=[lookup,p,...[[1,0],[-1,0],[0,1],[0,-1]].map(d=>[p[0]+d[0]*1e-5,p[1]+d[1]*1e-5])]
      .filter(q=>coversSample(q,tri.pts));
     const expectations=lookups.map(q=>Math.min(ceilingLine(q),
      ...lowering.filter(r=>coversSample(q,r.pts)).map(r=>r.height(p)-r.depth-.02),
      ...slabs.filter(s=>coversSample(q,s.pts)).map(s=>s.height(p)-.02)));
     if(lowering.some(r=>outlineDistance(p,r.pts)<=1e-5)) {
      expectations.push(Math.min(ceilingLine(center),...lowering.filter(r=>coversSample(center,r.pts)).map(r=>r.height(p)-r.depth-.02),
       ...slabs.filter(s=>coversSample(center,s.pts)).map(s=>s.height(p)-.02)));
      expectations.push(Math.min(ceilingLine(p),...lowering.filter(r=>coversSample(p,r.pts,1e-5)).map(r=>r.height(p)-r.depth-.02),
       ...slabs.filter(s=>coversSample(p,s.pts,1e-5)).map(s=>s.height(p)-.02)));
     }
     const expected=expectations.reduce((a,z)=>Math.abs(z-p[2])<Math.abs(a-p[2])?z:a,Infinity);
     if(Math.abs(p[2]-expected)>.0201){
      if(outlineDistance(p,room.polygon)<=.75+1e-6)outlineExceptions++;else twoSided++;
     }
     if(!valid.some(r=>coversSample(p,r.pts,1e-5)&&r.height(p)>=p[2]-.01)
       &&!slabs.some(s=>coversSample(p,s.pts,1e-5)&&s.height(p)-.02>=p[2]-.01)){
      noRoofOver++;
     }
     if(p[2]<floor-.0001)belowFloor++;
     if(hits.length&&p[2]>Math.min(...hits)+.01){above++;maxAbove=Math.max(maxAbove,p[2]-Math.min(...hits));
      if(covering.some(r=>p[2]>r.height(p)-.25+.01))verticalAbove++;
      if(mesh.parent.name!==b.id+':roof')slabAbove++;
      if(!supportTris.some(t=>pointInTri2D(p,t.pts)))missingSupport++;
     }
    }
   }
   const allRoomTris=ceilingMeshes(out).filter(m=>m.userData.buildingId===b.id&&m.userData.pieceId===id).flatMap(meshTris2D);
   // Count vertical proof once per room, across visibility-domain meshes.
   const firstMesh=ceilingMeshes(out).find(m=>m.userData.buildingId===b.id&&m.userData.pieceId===id)===mesh;
    const verticalStats=firstMesh?bulkheadStats(allRoomTris,[room.polygon,...original.cuts]):Object.fromEntries(['facingHigh','facingLow','facingUnknown','outlineBulkheads','overlappingPairs','openSteps','zeroArea','bulkheadArea'].map(k=>[k,0]));
   rows.push({...verticalStats,building:b.id,id,level:level.id,kind:room?.kind||'room',flat:room?.flat_ceiling!==false,
    area:tris.reduce((s,t)=>s+t.area,0),triangles:tris.length,above,twoSided,outlineExceptions,noRoofOver,belowFloor,tilted,bulkheads,verticalAbove,slabAbove,missingSupport,maxAbove,domain:mesh.parent.name,
    minZ:Math.min(...tris.flatMap(t=>t.pts.map(p=>p[2]))),maxZ:Math.max(...tris.flatMap(t=>t.pts.map(p=>p[2])))});
  }
 }
 return rows;
}


function assertUnderSlopeNormalRoofs(rows) {
  assert.ok(rows.length, 'real generator drew ceiling meshes');
  for(const key of ['twoSided','noRoofOver','belowFloor','tilted'])
   assert.equal(rows.reduce((s,r)=>s+r[key],0),0,key+': '+JSON.stringify(rows.filter(r=>r[key])));
}
const gable=(extra={})=>({id:'cape',roof:'cape',kind:'gable',rect:[0,0,20,16],plate:7,pitch:6,ridge:'x',overhang:0,level:'L1',...extra});
await test('corner_and_edge_contacts_do_not_tilt_flat_or_slab_ceiling',()=>{
 const group={};
 for(const contact of [square(10,10,10),square(10+5e-8,10+5e-8,10),square(10,0,10)]) {
  const caps=[];
  for(const ids of [[0,1,2],[0,2,3]]) for(const i of ids) caps.push(...contact[i],3);
  for(const slab of [false,true]) {
   const support=slab?[{group,offset:0,positions:[0,0,10,10,0,10,10,10,10,0,0,10,10,10,10,0,10,10]}]:[];
   const output=flatCeilingPatches({polygon:square(0,0,10)},support,9,{fallbackGroup:group,roofCaps:caps}).get(group);
   for(const t of posTris2D(output)) if(t.area>1e-8&&t.pts.some(p=>p[0]<10-.001&&p[1]<10-.001)) for(const p of t.pts) {
    near(p[2],9,1e-5,'contact cannot bend interior triangle');
   }
  }
 }
});
await test('room_under_braced_shed_keeps_full_ceiling',async()=>{
 const roof={id:'brace',roof:'brace',kind:'shed',rect:[0,0,20,16],area:square(0,0,20,16),
  plate:10,pitch:3,low_side:'y0',overhang:0,level:'L1',thickness_ft:.3,
  edges:square(0,0,20,16).map((_,i)=>({setting:i===0?'sloped':'gable',pitch:3,overhang_ft:0})),
  support:{kind:'brace',count:2},underside:{kind:'sloped'}};
 // Outside the walled footprint, as in the supported porch fixtures: the
 // braced roof is drawn and a room added under it must keep its ceiling.
 const rows=await ceilingProbe(simplePlan({levels:[{id:'L1',elevation:0,ceiling:12,outline:square(30,30,20,16)}],roofSections:[roof],roofs:[roof]}));
 near(rows.reduce((s,r)=>s+r.area,0),320,.001,'supported roof covers entire room');
 assertUnderSlopeNormalRoofs(rows);
});
await test('roof_below_upper_floor_does_not_cap_upper_ceiling',()=>{
 const group={},rect=(x0,x1,z0,z1)=>[x0,0,z0,x1,0,z1,x1,10,z1,x0,0,z0,x1,10,z1,x0,10,z0];
 const low=rect(0,10,5,15),high=rect(0,10,25,25);
 const result=flatCeilingPatches({polygon:square(0,0,10)},[{group,positions:[...low,...high]}],20,
  {floorZ:10,fallbackGroup:group,requireSupport:true,roofCaps:[...low,...high]}).get(group);
 for(const t of posTris2D(result)) for(const p of t.pts) {
  assert.ok(p[2]>=10-1e-6,'no ceiling below its floor');
  if(p[0]<4.9) near(p[2],20,1e-5,'lower roof does not pull down upper room');
 }
});
await test('two_roof_layers_close_vertical_step_in_same_patch',()=>{
 const group={},rect=(x0,x1,z)=>[x0,0,z,x1,0,z,x1,10,z,x0,0,z,x1,10,z,x0,10,z];
 for(const transform of [(x,y)=>[x,y],(x,y)=>[10-x,y],(x,y)=>[y,x],(x,y)=>[y,10-x],(x,y)=>[(x-y)/Math.SQRT2,(x+y)/Math.SQRT2]]) {
 const roofs=[...rect(0,5,7),...rect(5,10,9)];
 const polygon=square(0,0,10).map(p=>transform(...p));
 const positions=posTris2D(roofs).flatMap(t=>t.pts.flatMap(p=>[...transform(p[0],p[1]),p[2]]));
 const result=flatCeilingPatches({polygon},[{group,positions}],10,
  {floorZ:0,fallbackGroup:group,requireSupport:true,roofCaps:positions});
 assert.equal(result.size,1,'bulkhead uses existing domain and material');
 const vertical=posTris2D(result.get(group)).filter(t=>t.area<1e-9);
 const faceArea=vertical.reduce((s,t)=>{const [a,b,c]=t.pts;return s+Math.hypot(...new THREE.Vector3(...b).sub(new THREE.Vector3(...a)).cross(new THREE.Vector3(...c).sub(new THREE.Vector3(...a))).toArray())/2;},0);
 near(faceArea,20,.01,'entire 2 ft by 10 ft step is closed '+JSON.stringify(polygon));
 const stats=bulkheadStats(posTris2D(result.get(group)),[polygon]);
 assert.equal(stats.facingHigh,2);assertBulkheads([stats]);
 }
});
await test('thin_lowered_triangle_touching_wall_at_one_vertex_stays_closed',()=>{
 const group={},polygon=square(0,0,20);
 const low=[0,10,9.8,10,9.998,9.8,10,10.002,9.8];
 const high=[0,0,10,20,0,10,20,20,10,0,0,10,20,20,10,0,20,10];
 const result=flatCeilingPatches({polygon},[{group,positions:low,offset:0},{group,positions:high,offset:0}],10,
  {fallbackGroup:group,floorZ:0}).get(group);
 const tris=posTris2D(result),stats=bulkheadStats(tris,[polygon]);
 near(tris.filter(t=>!isBulkhead(t)&&t.pts.every(p=>p[2]<9.9)).reduce((s,t)=>s+t.area,0),.02,1e-6);
 near(stats.bulkheadArea,4.0008,.001,'both 10 ft edges and the end are closed');
 assertBulkheads([stats]);
 // Prove the independent surface check catches an absent closing face.
 assert.ok(openStepCount(tris.filter(t=>!isBulkhead(t)),[polygon])>0);
});
await test('thin_lowered_strip_from_wall_to_wall_stays_closed',()=>{
 const group={},polygon=square(0,0,20),quad=(x0,x1,z)=>[x0,0,z,x1,0,z,x1,20,z,x0,0,z,x1,20,z,x0,20,z];
 const result=flatCeilingPatches({polygon},[{group,positions:quad(9.985,10.015,9.8),offset:0},
  {group,positions:quad(0,9.985,9.85),offset:0},{group,positions:quad(0,20,10),offset:0}],10,
  {fallbackGroup:group,floorZ:0}).get(group);
 const tris=posTris2D(result),stats=bulkheadStats(tris,[polygon]);
 near(tris.filter(t=>!isBulkhead(t)&&t.pts.every(p=>p[2]<9.81)).reduce((s,t)=>s+t.area,0),.6,1e-4,'strip kept, no crack');
 assert.ok(stats.bulkheadArea>3,'both strip edges are closed');
 assertBulkheads([stats]);
 assert.equal(openStepCount(tris,[polygon]),0);
 assert.ok(openStepCount(tris.filter(t=>!isBulkhead(t)),[polygon])>0);
});
await test('open_step_proof_crosses_hairline_gaps_and_requires_full_height',()=>{
 const polygon=square(0,0,10);
 const surfaces=posTris2D([0,0,8,5,0,8,5,10,8,0,0,8,5,10,8,0,10,8,
  5.04,0,10,10,0,10,10,10,10,5.04,0,10,10,10,10,5.04,10,10]);
 const faces=posTris2D([5,0,8,5,10,8,5,10,10,5,0,8,5,10,10,5,0,10]);
 assert.ok(openStepCount(surfaces,[polygon])>0,'find step across a 0.04 ft gap');
 assert.ok(openStepCount([...surfaces,faces[0]],[polygon])>0,'one triangle leaves part of the height open');
 assert.equal(openStepCount([...surfaces,...faces],[polygon]),0,'whole face covers the gap');
});
await test('overlap_proof_detects_nearby_planes_in_either_direction',()=>{
 const face=[[5,0,8],[5,10,8],[5,10,10]];
 for(const reverse of [false,true]) {
  const other=face.map(p=>[p[0]+.00005,p[1],p[2]]);
  if(reverse)other.reverse();
  assert.equal(bulkheadStats(posTris2D([...face.flat(),...other.flat()]),[square(0,0,20)]).overlappingPairs,1);
 }
});
await test('emission_skips_tiny_and_float32_collapsed_triangles',()=>{
 const group={};
 for(const polygon of [square(0,0,.0005),square(1e6,1e6,.02,1)]) {
  assert.equal(flatCeilingPatches({polygon},[],10,{fallbackGroup:group}).size,0);
 }
});
await test('roof_just_above_floor_at_wall_drops_sliver_and_outline_bulkhead',()=>{
 const group={};
 for(const withCut of [false,true]) {
  const polygon=square(0,0,10),cuts=withCut?[square(0,0,4,10)]:[],z=withCut?14.025:10.025;
  const roof=[0,0,z,10,0,z-10,10,10,z-10,0,0,z,10,10,z-10,0,10,z];
  const result=flatCeilingPatches({polygon},[{group,positions:roof},{group,positions:[0,0,30,10,0,30,10,10,30,0,0,30,10,10,30,0,10,30]}],20,
   {floorZ:10,fallbackGroup:group,roofCaps:roof,cuts}).get(group);
  const tris=posTris2D(result);assertBulkheads([bulkheadStats(tris,[polygon,...cuts])]);
  assert.ok(tris.filter(t=>t.area>1e-8).every(t=>t.pts.every(p=>p[2]>19.9)),'floor-height wall sliver removed');
 }
});
await test('bulkhead_uvs_keep_edge_distance_and_height_in_feet',async()=>{
 const p=simplePlan({rooms:[{id:'r1',level:'L1',polygon:square(0,0,20,16),state:'settled'}],
  roofSections:[gable({rect:[0,0,10,16],plate:7,pitch:0}),gable({id:'high',roof:'high',rect:[10,0,20,16],plate:8,pitch:0})]});
 const out=await build(p,kit(),probeGenerator);let count=0;
 for(const mesh of ceilingMeshes(out)){
  const uv=mesh.geometry.attributes.uv,idx=mesh.geometry.index;
  const tris=meshTris2D(mesh);
  for(let i=0;i<tris.length;i++)if(isBulkhead(tris[i])){
   const pts=tris[i].pts,u=new THREE.Vector3(...pts[1]).sub(new THREE.Vector3(...pts[0])),v=new THREE.Vector3(...pts[2]).sub(new THREE.Vector3(...pts[0]));
   const worldArea=u.cross(v).length()/2;if(worldArea<1e-7)continue;
   const q=[0,1,2].map(k=>{const j=idx?idx.getX(i*3+k):i*3+k;return [uv.getX(j),uv.getY(j)];});
   const uvArea=Math.abs((q[1][0]-q[0][0])*(q[2][1]-q[0][1])-(q[1][1]-q[0][1])*(q[2][0]-q[0][0]))/2;
   near(uvArea,worldArea,1e-4,'vertical UV area uses feet');count++;
  }
 }
 assert.ok(count>=2,'real generator emitted textured bulkheads');
});
await test('cape_roof_plated_at_upper_floor_clips_slopes_and_coverage',async()=>{
 const p=simplePlan({levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,20,16)},
   {id:'L2',elevation:10,ceiling:8,outline:square(-2,-2,24,20)}],
   rooms:[{id:'upper',level:'L2',polygon:square(-2,-2,24,20),state:'settled'}],
   roofSections:[gable({plate:10.003,pitch:12,level:'L2'})]});
 const rows=await ceilingProbe(p); assertUnderSlopeNormalRoofs(rows);
 const eaveInset=.25*Math.SQRT2+.02-.003;
 near(rows.reduce((s,r)=>s+r.area,0),20*(16-2*eaveInset),.002,'ceiling footprint clipped where underside crosses floor');
 near(Math.min(...rows.map(r=>r.minZ)),10,.0001,'cape eave clipped at floor');
 near(Math.max(...rows.map(r=>r.maxZ)),18.003-.25*Math.SQRT2-.02,.0001,'cape ridge follows underside');
 assert.ok(rows.some(r=>r.triangles>2),'roof-following strips exist');
});
await test('steep_gable_ceiling_uses_normal_roof_thickness',async()=>{
 assertUnderSlopeNormalRoofs(await ceilingProbe(simplePlan({roofSections:[gable({pitch:12})]})));
});
await test('building_without_roofs_keeps_full_flat_ceilings_on_every_level',async()=>{
 const p=simplePlan({
  levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,40,16)},
   {id:'L2',elevation:9,ceiling:8,outline:square(0,0,20,16)}],
  rooms:[{id:'lower',level:'L1',polygon:square(0,0,40,16),state:'settled'},
   {id:'upper',level:'L2',polygon:square(0,0,20,16),state:'settled'}],
 });
 const cs=ceilingMeshes(await build(p,kit(),probeGenerator));
 for(const [id,area] of [['lower',640],['upper',320]])
  near(cs.filter(m=>m.userData.pieceId===id).flatMap(meshTris2D).reduce((s,t)=>s+t.area,0),area,.001,'entire '+id+' room covered');
 for(const mesh of cs){
  const expected=mesh.userData.pieceId==='upper'?17:mesh.parent.name==='a:L2'?8.18:9;
  // A vertical bulkhead closes the step between the slab and flat fallback.
  for(const t of meshTris2D(mesh).filter(t=>!isBulkhead(t))) for(const v of t.pts)
   near(v[2],expected,.0001,'flat ceiling or slab underside');
 }
});
await test('upper_roof_makes_lower_unroofed_wing_strict',async()=>{
 const rows=await ceilingProbe(simplePlan({
  levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,40,16)},
   {id:'L2',elevation:10,ceiling:8,outline:square(0,0,20,16)}],
  rooms:[{id:'lowerHalfNoRoof',level:'L1',polygon:square(0,0,40,16),state:'settled'},
   {id:'upper',level:'L2',polygon:square(0,0,20,16),state:'settled'}],
  roofSections:[gable({plate:18,level:'L2'})],
 }));
 assertUnderSlopeNormalRoofs(rows);
 for(const id of ['lowerHalfNoRoof','upper'])
  near(rows.filter(r=>r.id===id).reduce((s,r)=>s+r.area,0),320,.001,id+' covered only under roof or slab');
});
await test('partial_roof_makes_all_rooms_on_both_levels_strict',async()=>{
 const rows=await ceilingProbe(simplePlan({
  levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,40,16)},
   {id:'L2',elevation:10,ceiling:8,outline:square(0,0,40,16)}],
  rooms:[{id:'lower',level:'L1',polygon:square(0,0,40,16),state:'settled'},
   {id:'upperCovered',level:'L2',polygon:square(0,0,10,16),state:'settled'},
   {id:'upperUncovered',level:'L2',polygon:square(20,0,20,16),state:'settled'}],
  roofSections:[gable({rect:[0,0,10,16],plate:18,level:'L2'})],
 }));
 assertUnderSlopeNormalRoofs(rows);
 assert.ok(!rows.some(r=>r.id==='upperUncovered'),'roof elsewhere on the level disables room fallback');
 near(rows.filter(r=>r.id==='upperCovered').reduce((s,r)=>s+r.area,0),160,.001);
 near(rows.filter(r=>r.id==='lower').reduce((s,r)=>s+r.area,0),480,.001,'slab above still covers unroofed upper room');
});
await test('roof_below_level_floor_leaves_that_level_flat',async()=>{
 const rows=await ceilingProbe(simplePlan({
  levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,20,16)},
   {id:'L2',elevation:20,ceiling:8,outline:square(30,0,20,16)}],
  rooms:[{id:'lower',level:'L1',polygon:square(0,0,20,16),state:'settled'},
   {id:'upper',level:'L2',polygon:square(30,0,20,16),state:'settled'}],
  roofSections:[gable({plate:7,level:'L1'})],
 }));
 const upper=rows.filter(r=>r.id==='upper');
 near(upper.reduce((s,r)=>s+r.area,0),320,.001,'lower roof does not disable upper fallback');
 for(const r of upper){near(r.minZ,28,.0001);near(r.maxZ,28,.0001);}
});
await test('supported_roof_caps_locally_and_keeps_unroofed_levels_flat_elsewhere',async()=>{
 const roof={id:'brace',roof:'brace',kind:'shed',rect:[0,0,20,16],area:square(0,0,20,16),
  plate:10,pitch:3,low_side:'y0',overhang:0,level:'L1',thickness_ft:.3,
  edges:square(0,0,20,16).map((_,i)=>({setting:i===0?'sloped':'gable',pitch:3,overhang_ft:0})),
  support:{kind:'brace',count:2},underside:{kind:'sloped'}};
 const rows=await ceilingProbe(simplePlan({
  levels:[{id:'L1',elevation:0,ceiling:12,outline:square(50,50,20,16)},
   {id:'L2',elevation:20,ceiling:8,outline:square(50,50,20,16)}],
  rooms:[{id:'lower',level:'L1',polygon:square(0,0,40,16),state:'settled'},
   {id:'upper',level:'L2',polygon:square(50,0,40,16),state:'settled'}],
  roofSections:[roof],roofs:[roof],
 }));
 const lower=rows.filter(r=>r.id==='lower'),upper=rows.filter(r=>r.id==='upper');
 assert.equal(lower.reduce((s,r)=>s+r.twoSided+r.belowFloor+r.tilted,0),0);
 near(lower.reduce((s,r)=>s+r.area,0),640,.001,'supported roof preserves fallback outside coverage');
 near(upper.reduce((s,r)=>s+r.area,0),640,.001,'supported roof below floor does not disable fallback');
 for(const r of upper){near(r.minZ,28,.0001);near(r.maxZ,28,.0001);}
});
await test('roof_in_another_building_does_not_disable_flat_fallback',async()=>{
 const p=simplePlan({roofSections:[gable()]});
 const unroofed=simplePlan().buildings[0];unroofed.id='b';p.buildings.push(unroofed);
 const rows=await ceilingProbe(p),unroofedRows=rows.filter(r=>r.building==='b');
 assertUnderSlopeNormalRoofs(rows.filter(r=>r.building==='a'));
 near(unroofedRows.reduce((s,r)=>s+r.area,0),320,.001,'other building stays fully covered');
 for(const r of unroofedRows){near(r.minZ,9,.0001);near(r.maxZ,9,.0001);}
});
await test('one_supported_porch_awning_leaves_distant_unroofed_rooms_flat',async()=>{
 const poly=square(30,0,12,8),roof={id:'awning',roof:'awning',level:'L1',kind:'shed',pitch:3,plate:10,overhang:0,
  rect:[30,0,42,8],area:poly,low_side:'y0',thickness_ft:.3,
  edges:poly.map((_,i)=>({setting:i===0?'sloped':'gable',pitch:3,overhang_ft:0})),support:{kind:'posts',count:2},underside:{kind:'sloped'}};
 const p=simplePlan({rooms:[{id:'room',level:'L1',polygon:square(0,0,20,16),state:'settled'},
  {id:'porch',kind:'porch',level:'L1',polygon:poly,state:'settled'}],
  porches:[{id:'porch',level:'L1',polygon:poly,floor:0,columns:[]}],roofSections:[roof],roofs:[roof]});
 const tris=ceilingMeshes(await build(p)).filter(m=>m.userData.pieceId==='room').flatMap(meshTris2D);
 near(tris.reduce((s,t)=>s+t.area,0),320,.001);
 for(const t of tris)for(const pt of t.pts)near(pt[2],9,1e-4);
});
await test('tucked_roof_ceiling_follows_only_surviving_slabs',async()=>{
 const p=simplePlan({levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,38,22)}],
   rooms:[{id:'r1',level:'L1',polygon:square(0,0,38,22),state:'settled'}],
   roofSections:[gable({rect:[0,0,31,22],ridge:'y',plate:7,pitch:11}),
    gable({id:'shed',roof:'shed',kind:'shed',low_side:'x1',rect:[29.5,0,38,22],plate:7,pitch:3})]});
 const rows=await ceilingProbe(p);assertUnderSlopeNormalRoofs(rows);
 near(rows.reduce((s,r)=>s+r.area,0),38*22,.001,'tuck leaves continuous coverage');
});
await test('retained_lower_roof_caps_ceiling_below_upper_envelope',async()=>{
 const p=simplePlan({roofSections:[gable({plate:7}),gable({id:'upper',roof:'upper',plate:25,level:'L2'})]});
 assertUnderSlopeNormalRoofs(await ceilingProbe(p));
});
await test('slab_domain_cannot_hide_a_lower_drawn_roof',async()=>{
 const p=simplePlan({levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,20,16)},
   {id:'L2',elevation:10,ceiling:8,outline:square(0,0,20,16)}],
   rooms:[{id:'lower',level:'L1',polygon:square(0,0,20,16),state:'settled'},
    {id:'upper',level:'L2',polygon:square(0,0,20,16),state:'settled'}],
   roofSections:[gable({plate:7,pitch:12,level:'L2'})]});
 // Ceiling below a slab remains in the slab's visibility domain.
 const rows=await ceilingProbe(p);assertUnderSlopeNormalRoofs(rows);
 assert.ok(rows.some(r=>r.id==='lower'&&r.domain==='a:L2'));
});
await test('household_slab_corner_contact_has_no_tilted_triangles',async()=>{
 const all=await ceilingProbe(input.household);
 console.log(JSON.stringify(Object.fromEntries(['triangles','bulkheads','facingHigh','facingLow','facingUnknown','outlineBulkheads','overlappingPairs','openSteps','zeroArea','bulkheadArea'].map(k=>[k,all.reduce((s,r)=>s+r[k],0)]))));
 const stepId='room:942bc5d1218848bcac98523057e20e11',stepRows=all.filter(r=>r.id===stepId);
 console.log(JSON.stringify({id:stepId,...Object.fromEntries(['bulkheads','bulkheadArea','facingHigh','openSteps'].map(k=>[k,stepRows.reduce((s,r)=>s+r[k],0)]))}));
 assertBulkheads(all);
 const rows=all.filter(r=>r.id==='room:70e732ca372344819e70454c92e85918');
 assert.ok(rows.length,'household regression room exists');
 for(const r of rows){
  assert.equal(r.tilted,0);assert.equal(r.twoSided,0);assert.equal(r.belowFloor,0);near(r.maxZ,20,1e-4);
 }
});
await test('concave_room_closes_slab_step_into_lower_wing_under_upper_eave',async()=>{
 // A nearly collinear wall above the opening puts both ends and the midpoint
 // of the slab's long edge near the outline, while y=4..6 is inside the room.
 const polygon=[[0,0],[10,0],[10,4],[14,4],[14,20],[10,20],[10,16],[9.995,6],[4,6],[4,4],[0,4]];
 const p=simplePlan({
  levels:[{id:'L1',elevation:0,ceiling:10,outline:polygon},
   {id:'L2',elevation:10.82,ceiling:8,outline:square(0,0,10,16)}],
  rooms:[{id:'concave',level:'L1',polygon,state:'settled'}],
  roofSections:[gable({rect:[0,0,10,16],plate:18.82,level:'L2',overhang:1}),
   gable({id:'wing',roof:'wing',kind:'shed',low_side:'y0',pitch:3,rect:[10,4,14,20],plate:9.8,overhang:1})],
 });
 const rows=await ceilingProbe(p);
 assertUnderSlopeNormalRoofs(rows);assertBulkheads(rows);
 assert.ok(rows.some(r=>r.domain==='a:L2'),'slab owns part of the concave room');
 assert.ok(rows.some(r=>r.domain==='a:roof'),'lower wing owns the other part');
 assert.ok(rows.reduce((s,r)=>s+r.bulkheads,0)>0,'the interior opening has a closing face');
});
await test('ceiling_steps_remove_only_the_coincident_shell_area',()=>{
 const band=[0,0,5, 0,10,5, 0,10,6, 0,0,5, 0,10,6, 0,0,6];
 const step=[0,2,5.5, 0,8,5.5, 0,8,8, 0,2,5.5, 0,8,8, 0,2,8];
 const remaining=posTris2D(withoutCeilingFaces(band,verticalFaces(step)));
 near(remaining.reduce((s,t)=>s+triangleArea3D(t),0),7,1e-6,'uncovered shell area stays');
 for(const t of remaining) {
  assert.ok(t.pts.every(p=>Math.abs(p[0])<1e-8),'no offset from the shell plane');
  const [a,b,c]=t.pts;
  assert.ok(new THREE.Vector3(...b).sub(new THREE.Vector3(...a)).cross(new THREE.Vector3(...c).sub(new THREE.Vector3(...a))).x>0,'outward winding stays');
 }
 assert.deepEqual(withoutCeilingFaces(band,verticalFaces(step.map((v,i)=>i%3===0?v+.001:v))),band,'nearby distinct planes stay');
});
for(const pitch of [10,2,1]) await test('invented_floor_contact_returns_close_retained_cross_roofs_pitch_'+pitch,async()=>{
 // Three-storey cape, a retained lower wing under its eave, and a cross
 // gable. The attic room extends beyond the smaller slab/bearing outline.
 // The wing's physical underside and its ceiling-clearance plane cross the
 // attic floor at different lines; the return must connect them.
 const outline=square(6,9,28,16);
 const p=simplePlan({
  levels:[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,40,32)},
   {id:'L2',elevation:9.5,ceiling:8,outline:square(0,0,40,32)},
   {id:'L3',elevation:18.5,ceiling:8,outline:square(10,10,20,12)}],
  rooms:[{id:'attic',level:'L3',polygon:outline,state:'settled'}],
  roofSections:[gable({id:'upper',roof:'upper',rect:[8,8,32,24],plate:19.5,pitch:7,level:'L3',overhang:1}),
   gable({id:'lower',roof:'lower',rect:[0,0,40,32],plate:pitch===10?10.5:18.5+.25*Math.hypot(1,pitch/12)-10*pitch/12,pitch,level:'L2',overhang:1}),
   gable({id:'cross',roof:'cross',rect:[20,0,30,16],plate:19.5,pitch:9,ridge:'y',level:'L3',overhang:1})],
 });
 const rows=await ceilingProbe(p);
 assertUnderSlopeNormalRoofs(rows);assertBulkheads(rows);
 assert.ok(rows.reduce((s,r)=>s+r.bulkheads,0)>0,'floor contacts have real closing faces');
  const contactOut=await build(p,kit(),probeGenerator);
  const tris=ceilingMeshes(contactOut).flatMap(meshTris2D);
  const roofFaces=rendered(contactOut).filter(m=>m.material.name==='roof').flatMap(meshTris2D).filter(isBulkhead);
  assert.ok(roofFaces.length,'real roof shell bands are present');
  if(pitch===10) {
   const roofs=new Set(p.buildings[0].roof.sections.map(s=>s.id));
   const patchOut=probeGenerator.buildTwin(p,kit(),'low',{patch:{roofs,owners:roofs,
    rooms:new Set(),walls:new Set(),floors:new Set(),porches:new Set()}});
   await patchOut.ready;
   const roofSignature=out=>rendered(out).filter(m=>m.material.name==='roof').flatMap(meshTris2D)
    .map(t=>JSON.stringify(t.pts)).sort();
   assert.deepEqual(roofSignature(patchOut),roofSignature(contactOut),'roof-only patch subtracts the same ceiling steps as a cold build');
  }
  for(const ceiling of tris.filter(isBulkhead)) {
   const [a,b,c]=ceiling.pts, normal=new THREE.Vector3(...b).sub(new THREE.Vector3(...a))
    .cross(new THREE.Vector3(...c).sub(new THREE.Vector3(...a))).normalize();
   const dx=normal.y,dy=-normal.x,offset=dx*a[1]-dy*a[0];
   const projected=ceiling.pts.map(p=>[dx*p[0]+dy*p[1],p[2]]);
   for(const roof of roofFaces) {
    if(!roof.pts.every(p=>Math.abs(dx*p[1]-dy*p[0]-offset)<1e-5))continue;
    assert.ok(clipTriToTri2D(projected,roof.pts.map(p=>[dx*p[0]+dy*p[1],p[2]]))<1e-6,
     'ceiling closing face and roof shell must not overlap on the same plane');
   }
  }
 for (const sample of [[7.5,10.0025],[32.5,10.0025],[7.5,21.9975],[32.5,21.9975]]) {
  const hits=tris.filter(t=>t.area>1e-8&&coversSample(sample,t.pts));
  assert.ok(hits.length,'the clearance gap has a real ceiling surface');
  near(Math.min(...hits.map(t=>plane(t.pts,0).height(sample))),18.5,1e-4,'return meets the attic floor');
 }
 console.log('INVENTED_CONTACT '+JSON.stringify({pitch,openSteps:rows.reduce((s,r)=>s+r.openSteps,0)}));
 const returns=tris.filter(t=>t.area>1e-8&&t.pts.every(p=>Math.abs(p[2]-18.5)<1e-4));
 assert.ok(returns.length,'floor contact returns are emitted');
 for(const a of returns)for(const b of tris)if(a!==b)
  assert.ok(clipTriToTri2D(a.pts,b.pts)<1e-6,'contact returns do not double-cover the ceiling');
 // The review still's speckled sloped seam must not hide a geometric crack
 // or two coplanar faces competing for depth. Inspect actual Float32 meshes.
 const surfaces=tris.filter(t=>!isBulkhead(t)&&t.area>1e-8);
 let maxOverlapWidth=0;
 for(let i=0;i<surfaces.length;i++)for(let j=i+1;j<surfaces.length;j++){
  const height=plane(surfaces[j].pts,0).height;
  if(surfaces[i].pts.every(p=>Math.abs(p[2]-height(p))<1e-5)){
   const length=Math.max(...[surfaces[i],surfaces[j]].flatMap(t=>t.pts.map((p,k)=>Math.hypot(p[0]-t.pts[(k+1)%3][0],p[1]-t.pts[(k+1)%3][1]))));
   // Float32 T vertices can straddle a long edge by one storage unit.
   const width=clipTriToTri2D(surfaces[i].pts,surfaces[j].pts)/length;
   maxOverlapWidth=Math.max(maxOverlapWidth,width);
   assert.ok(width<1e-5,'no coplanar overlap beyond Float32 edge precision');
  }
 }
 let seamEdges=0,maxGap=0;
 for(const face of tris.filter(isBulkhead))for(let i=0;i<3;i++){
  const a=face.pts[i],b=face.pts[(i+1)%3];
  if(Math.hypot(a[0]-b[0],a[1]-b[1])<1e-4||Math.abs(a[2]-b[2])<1e-4)continue;
  const adjacent=surfaces.filter(t=>{const h=plane(t.pts,0).height;return [a,b].every(p=>Math.abs(p[2]-h(p))<1e-5);});
  if(!adjacent.length)continue; // A triangulation diagonal inside a closing face.
  seamEdges++;
  for(const f of [.25,.5,.75]){
   const p=new THREE.Vector3(...a.map((v,k)=>v+(b[k]-v)*f));
   const gap=Math.min(...adjacent.map(t=>new THREE.Triangle(...t.pts.map(p=>new THREE.Vector3(...p)))
    .closestPointToPoint(p,new THREE.Vector3()).distanceTo(p)));
   maxGap=Math.max(maxGap,gap);
  }
 }
 assert.ok(seamEdges>0,'measured sloped ceiling / closing-face seams');
 assert.ok(maxGap<1e-5,'Float32 sloped seams meet within 1e-5 ft: '+maxGap);
 console.log('ATTIC_SEAM '+JSON.stringify({pitch,seamEdges,maxGap,maxOverlapWidth}));
});
await test('floor_contact_cost_ignores_distant_support_triangles',()=>{
 const group={},room={polygon:square(0,0,20,20)};
 const quad=(x,y,X,Y,z,Z=z)=>[x,y,z,X,y,z,X,Y,Z,x,y,z,X,Y,Z,x,Y,Z];
 // Twenty contacting triangles; the overhead plane carries their floor returns.
 const roof=[];for(let x=0;x<20;x+=2)roof.push(...quad(x,0,x+2,20,9.99,10.03));
 const overhead=quad(0,0,20,20,15);
 const run=n=>{
  const distant=[];for(let i=0;i<n;i++)distant.push(100+i*2,100,15,101+i*2,100,15,100+i*2,101,15);
  // Distant supports precede the local cover: the old contact path visited
  // and re-clipped every one before it could find the carrying support.
  const supports=[{group,positions:roof},{group,positions:[...distant,...overhead]}];
  return ()=>flatCeilingPatches(room,supports,20,{floorZ:10,roofCaps:roof,requireSupport:true});
 };
 const small=run(20),large=run(600);
 assert.deepEqual(large(),small(),'distant geometry changes neither contacts nor closing faces');
 assert.ok([...small().values()].some(p=>posTris2D(p).some(t=>t.area>1e-8&&t.pts.every(p=>Math.abs(p[2]-10)<1e-7))),
  'benchmark exercises floor returns');
 for(let i=0;i<8;i++){small();large();}
 const measure=fn=>{const start=performance.now();for(let i=0;i<10;i++)fn();return (performance.now()-start)/10;};
 const a=[],b=[];for(let i=0;i<7;i++){if(i%2){b.push(measure(large));a.push(measure(small));}else{a.push(measure(small));b.push(measure(large));}}
 const median=v=>v.sort((a,b)=>a-b)[Math.floor(v.length/2)];
 const baseline=median(a),distant=median(b),ratio=distant/baseline;
 console.log('CONTACT_COST '+JSON.stringify({smallMs:baseline,largeMs:distant,ratio}));
 assert.ok(ratio<1.2,'600 distant triangles cost under 1.2x twenty: '+ratio);
});
await test('owner_export_ceilings_match_slope_normal_undersides',async()=>{
 if(!input.owner){console.log('SKIP owner export absent; set TWIN_OWNER_EXPORT');return;}
 const rows=await ceilingProbe(input.owner);
 const counts=Object.fromEntries(['triangles','twoSided','outlineExceptions','noRoofOver','belowFloor','tilted','bulkheads','facingHigh','facingLow','facingUnknown','outlineBulkheads','overlappingPairs','openSteps','zeroArea','bulkheadArea'].map(k=>[k,rows.reduce((s,r)=>s+r[k],0)]));
 counts.diagnosticAbove=rows.reduce((s,r)=>s+r.above,0);
 console.log(JSON.stringify({...counts,ids:rows.filter(r=>r.twoSided||r.noRoofOver||r.belowFloor||r.tilted).map(r=>r.id)}));
 for(const id of ['room:1180b750bcf44feca0b126aebf7f7077','room:ba5c5bc074764af3bdca788b8bece7e1']) {
  const roomRows=rows.filter(r=>r.id===id);
  assert.ok(roomRows.length,'owner regression room exists');
  console.log(JSON.stringify({id,...Object.fromEntries(['triangles','bulkheads','bulkheadArea','facingHigh','openSteps'].map(k=>[k,roomRows.reduce((s,r)=>s+r[k],0)]))}));
 }
 assertUnderSlopeNormalRoofs(rows);
 assertBulkheads(rows);
});

finish();
"""

def owner_plan(path):
    from services.twin_model_bridge import flatten

    raw = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    model = raw.get('model', raw)
    # Keep structural input only. Never forward personal labels, assets or state.
    blocked = {'name', 'label', 'description', 'src', 'notes', 'flags', 'materials',
               'ceiling_material', 'floor_material', 'wall_material', 'material',
               'items', 'anchors', 'lights', 'fixtures', 'entities', 'devices',
               'proposals', 'annotations', 'evidence', 'summary', 'state_history'}
    def clean(v):
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items() if k not in blocked}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v
    fields = {'id', 'base', 'position', 'rotation', 'levels', 'walls', 'joints', 'rooms',
              'roofs', 'dormers', 'porches', 'porches_detail', 'stairs', 'extensions',
              'roof', 'foundation'}
    model = {'schema': model.get('schema'), 'buildings': [
        clean({k: v for k, v in b.items() if k in fields}) for b in model['buildings']], 'site': {}}
    return flatten(model)


if __name__ == '__main__':
    household = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    sys.path.insert(0, str(ROOT))
    owner_path = Path(os.environ.get('TWIN_OWNER_EXPORT', 'E:/repositories/Product-Hub/state/builds/20261203-120846-chauffeur-ad6eae/attachments/209de91bdd3c.txt'))
    owner = owner_plan(owner_path) if owner_path.is_file() else None
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'household': household, 'owner': owner}, timeout=180)
    print(output)
    sys.exit(code if code is not None else 1)
