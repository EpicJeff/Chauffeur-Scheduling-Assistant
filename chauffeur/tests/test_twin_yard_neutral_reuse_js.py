"""Neutral bake-yard part reuse, disposal lifecycle, bake invariance, weather-open single-pass sampling, and byte-identical grass placements."""
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from test_twin_yard_reuse_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
BASELINE = 'dc5a50d4b2501050e5532feae273d7581248d18f'
OWNER = Path(r'C:\Users\ffejn\Downloads\Current house.chauffeur-house-11-20-2016.json')


def baseline_sources(revision=BASELINE):
    archive = subprocess.check_output(['git', 'archive', revision, 'chauffeur/static/twin'], cwd=ROOT.parent)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        return {m.name.removeprefix('chauffeur/'): tar.extractfile(m).read().decode('utf-8')
                for m in tar.getmembers() if m.isfile() and m.name.endswith('.js')}


DRIVER = PREFIX + r"""
const THREE = await import('three');
const {createHash} = await import('node:crypto');
const {isDeepStrictEqual} = await import('node:util');
const privateInput = JSON.parse(readFileSync(0, 'utf8'));

const baselineUrls = (sources, prefix) => {
  const urls = new Map(), paths = Object.keys(sources);
  for (const [path, original] of Object.entries(sources)) {
    let src = original.replaceAll('import.meta.url', JSON.stringify(file(path)));
    src = src.replace(/((?:from|import)\s*['"])(\.[^'"]+)(['"])/g, (_, a, s, b) => {
      const url = new URL(s, file(path)).href, ref = paths.find(p => file(p) === url);
      return a + (ref ? prefix + ref : url) + b;
    });
    urls.set(path, data(src));
  }
  return urls;
};
const headUrls = baselineUrls(input.headSources, 'head-twin:');
registerHooks({
  resolve(spec, ctx, next) {
    if (spec.startsWith('head-twin:')) return {url: headUrls.get(spec.slice(10)), shortCircuit: true};
    return next(spec, ctx);
  },
});

const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const {buildYard, YARD_PARTS} = await import(file('static/twin/twin_yard.js'));
const {buildGrass, buildGrassAsync} = await import(file('static/twin/yard_grass.js'));
const {rasterLawn} = await import(file('static/twin/grass_lawn_texture.js'));
const {GRASS_SPECIES} = await import(file('static/twin/yard_grass_species.js'));
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const {createSkyCover, writeWeatherOpen} = await import(file('static/twin/sky/sky_cover.js'));
const {bakeSource, releaseBakeSource} = await import(file('static/twin/bake/source.js'));
const {withoutSurfaceMaterials} = await import(file('static/twin/bake/geometry_key.js'));
const {buildAtlas} = await import(file('static/twin/bake/atlas.js'));
const {disposeObject} = await import(file('static/twin/twin_library.js'));

const headGen = await import(headUrls.get('static/twin/twin_generator.js'));
const headYard = await import(headUrls.get('static/twin/twin_yard.js'));
const {speciesWidthMm} = await import(file('static/twin/grass_field.js'));
const headSrc = await import(headUrls.get('static/twin/bake/source.js'));
const headAtlas = await import(headUrls.get('static/twin/bake/atlas.js'));

globalThis.__THREE_MESH = THREE.Mesh;
globalThis.__THREE_BOX = THREE.BoxGeometry;
globalThis.__THREE_STD = THREE.MeshStandardMaterial;

const square = (x, y, w = 8, h = w) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
const makePlan = () => ({
  generatorVersion: 'test',
  materials: { lawn: { color: '#4f7a32' }, fence: { color: '#7a5a3a' } },
  buildings: [{
    id: 'house', position: [6, 6], rotation: 0, base: 0,
    levels: [{ id: 'L1', elevation: 0, ceiling: 8, outline: square(0, 0, 14, 12) }],
    rooms: [{ id: 'r1', level: 'L1', polygon: square(0, 0, 14, 12) }],
    walls: square(0, 0, 14, 12).map((from, i, a) => ({
      id: 'w' + i, level: 'L1', from, to: a[(i + 1) % 4], height: 8, thickness: .5, exterior: true, state: 'settled'
    })),
    openings: [], items: [], anchors: [],
    roof: { sections: [{ id: 'roof', kind: 'gable', rect: [0, 0, 14, 12], plate: 8, pitch: 4, ridge: 'x', overhang: 2 }] },
  }],
  site: {
    lot: square(-8, -8, 48, 42),
    terraces: [{
      id: 'pad1', polygon: square(24, 4, 10, 8), height: 2, blend: 3,
      edges: [
        { edge: 'sharp', wall: { material: 'stone', thickness_in: 8, above_in: 6, cap: { thickness_in: 2, overhang_in: 1 } } },
        { edge: 'sharp', stair: { riser_in: 7, tread_in: 11, treads: true } },
        { edge: 'slope' }, { edge: 'slope' },
      ],
    }],
    hardscape: [{ id: 'patio', polygon: square(4, 18, 16, 8), material: 'paving', materials: { surface: { color: '#999999' } } }],
    pool: { id: 'pool', polygon: square(22, 18, 12, 8), depth: 4, coping: 1, material: 'paving' },
    fire_pit: [{ id: 'pit', shape: 'round', at: [10, 22], radius: 2, fuel: 'gas', body: 'stone', top: 'granite' }],
    beds: [{ id: 'bed', polygon: square(-4, 18, 6, 6), material: 'mulch' }],
    edges: [{ id: 'edge', polygon: square(-4, 26, 8, 4), material: 'lawn' }],
    fence: [{ id: 'fence', polyline: [[-6, -6], [36, -6]], height: 5, materials: { boards: { color: '#654321' } } }],
    planting: [{ id: 'tree', preset: 'oak', at: [30, 0], height: 10, seed: 1 }],
    furniture: [],
  },
});

const kit = () => ({ materials: {}, manifest: {} });
const bufHash = a => createHash('sha256').update(new Uint8Array(a.buffer, a.byteOffset, a.byteLength)).digest('hex');
const attrHash = a => a ? bufHash(a.array) : null;
const matSummary = m => ({
  name: m.name,
  type: m.type,
  materialKey: m.userData?.materialKey ?? null,
  alphaMode: m.userData?.alphaMode ?? null,
  viewingOpaque: !!m.userData?.viewingOpaque,
  hasWaterSurface: !!m.userData?.waterSurface,
  hasUnderwater: !!m.userData?.underwater,
  hasOnBeforeCompile: String(m.onBeforeCompile) !== String(THREE.Material.prototype.onBeforeCompile),
  programKey: m.customProgramCacheKey?.() ?? null,
  transparent: m.transparent,
  alphaTest: m.alphaTest,
  depthWrite: m.depthWrite,
});
const sourceSnapshot = root => {
  const rows = [];
  root.updateMatrixWorld(true);
  root.traverse(o => {
    if (!o.isMesh || !o.geometry?.attributes.position) return;
    rows.push([
      o.name,
      o.userData.yardPart || null,
      [].concat(o.material).map(matSummary),
      o.matrixWorld.elements.map(v => +v.toFixed(6)),
      attrHash(o.geometry.attributes.position),
      attrHash(o.geometry.attributes.uv),
      attrHash(o.geometry.attributes.weatherOpen),
      attrHash(o.geometry.index),
      o.userData.snapRanges || o.geometry.userData.snapRanges || null,
    ]);
  });
  return rows;
};
const assertSourceMatches = (actual, expected, message) => {
  if (isDeepStrictEqual(actual, expected)) return;
  let index = 0;
  while (index < Math.min(actual.length, expected.length) && isDeepStrictEqual(actual[index], expected[index])) index++;
  const fields = ['name', 'yardPart', 'materials', 'matrixWorld', 'positionHash', 'uvHash', 'weatherOpenHash', 'indexHash', 'snapRanges'];
  const rowKeys = row => row ? {
    name: row[0], yardPart: row[1], materialKeys: row[2].map(m => m.materialKey),
    positionHash: row[4], uvHash: row[5], weatherOpenHash: row[6], indexHash: row[7],
  } : null;
  const changed = fields.filter((_, i) => !isDeepStrictEqual(actual[index]?.[i], expected[index]?.[i]));
  throw new Error(`${message}: rows ${actual.length} vs ${expected.length}; first diff index ${index}; fields ${changed.join(', ')}; actual ${JSON.stringify(rowKeys(actual[index]))}; expected ${JSON.stringify(rowKeys(expected[index]))}`);
};

const NEUTRAL_PARTS = YARD_PARTS.filter(n => !['plants', 'grass', 'furniture'].includes(n));

await test('grass_only_width_change_reuses_neutral_parts_keeps_bake_and_releases_old_neutral_once', async () => {
  const p1 = makePlan(), k = kit(), layout = { room: { density: 1, page: 512, gutter: 2 } };
  const house = buildTwin(p1, k, 'high', { viewing: true }); await house.ready;
  const skyCover = house.skyCover;
  const y1 = await buildYard(p1, k, 'high', { viewing: true, skyCover });
  assert.ok(!Object.keys(y1.group.userData).includes('bakeNeutral'), 'bakeNeutral must be non-enumerable');
  const n1 = y1.group.userData.bakeNeutral;
  assert.ok(n1 && n1.isGroup, 'first yard exposes non-enumerable bakeNeutral group');
  const n1Children = [...n1.children];
  assert.ok(n1Children.length > 0, 'neutral group has meshes');
  const n1PartsPresent = [...new Set(n1Children.map(o => o.userData.yardPart))];
  for (const part of NEUTRAL_PARTS) assert.ok(n1PartsPresent.includes(part), 'neutral has ' + part);

  house.groups.site.add(y1.group);
  house.root.updateMatrixWorld(true);
  const bake1 = bakeSource(house.root);
  const snap1 = sourceSnapshot(bake1);
  const atlas1 = buildAtlas(bake1, p1, layout);
  releaseBakeSource(house.root);

  const geoDisposes = new Map(), matDisposes = new Map();
  n1.traverse(o => {
    if (o.geometry && !geoDisposes.has(o.geometry)) {
      geoDisposes.set(o.geometry, 0);
      o.geometry.addEventListener('dispose', () => geoDisposes.set(o.geometry, geoDisposes.get(o.geometry) + 1));
    }
    for (const m of o.material ? [].concat(o.material) : []) {
      if (!matDisposes.has(m)) {
        matDisposes.set(m, 0);
        m.addEventListener('dispose', () => matDisposes.set(m, matDisposes.get(m) + 1));
      }
    }
  });
  const reusedWeatherBefore = new Map();
  const trackWeather = g => g.traverse(o => {
    if (o.isMesh && o.userData.yardPart !== 'grass' && o.geometry?.attributes.weatherOpen) {
      reusedWeatherBefore.set(o, {
        weather: Array.from(o.geometry.attributes.weatherOpen.array),
        snap: structuredClone(o.userData.snapRanges || o.geometry.userData.snapRanges || null),
      });
    }
  });
  trackWeather(y1.group);
  trackWeather(n1);

  const origStaticOpen = skyCover.staticOpen;
  let staticCalls = 0;
  skyCover.staticOpen = (...args) => { staticCalls++; return origStaticOpen(...args); };

  const p2 = structuredClone(p1);
  p2.site.look = { lawn: { width_mm: 12 } };
  const y2 = await buildYard(p2, k, 'high', { viewing: true, previous: y1.group, skyCover });
  const n2 = y2.group.userData.bakeNeutral;
  assert.ok(n2 && n2 !== n1, 'new yard has its own neutral group');
  assert.deepEqual(y2.group.userData.yardRebuiltParts, ['grass'], 'only grass rebuilds on width 12 mm');
  assert.deepEqual([...n2.userData.yardReusedParts].sort(), [...NEUTRAL_PARTS].sort(), 'every neutral part is reused');
  assert.ok(n1Children.every(o => o.parent === n1), 'previous neutral keeps its children before adoptParts');

  const callsBeforeAdopt = staticCalls;
  y2.group.userData.adoptParts();
  assert.equal(staticCalls, callsBeforeAdopt, 'adoptParts must not resample reused main or neutral parts');
  assert.deepEqual([...n2.children], n1Children, 'adopted neutral group holds exact reused meshes in order');
  assert.equal(n1.children.length, 0, 'all reused neutral children moved out of old neutral group');

  // Reused parts keep their weatherOpen samples and snapRanges intact.
  for (const [mesh, before] of reusedWeatherBefore) {
    assert.deepEqual(Array.from(mesh.geometry.attributes.weatherOpen.array), before.weather, 'weatherOpen preserved');
    assert.deepEqual(mesh.userData.snapRanges || mesh.geometry.userData.snapRanges || null, before.snap, 'snapRanges preserved');
  }

  // Release old yard: old neutral group is released without disposing any reused neutral geometry or material.
  const keep = new Set(y2.group.userData.materials.values());
  y1.group.userData.releasePlants(keep);
  disposeObject(y1.group, { keepMaterials: keep });
  assert.equal(n1.userData.disposed, true, 'old neutral group is marked disposed');
  for (const [, count] of geoDisposes) assert.equal(count, 0, 'reused neutral geometry not disposed on old yard release');
  for (const [, count] of matDisposes) assert.equal(count, 0, 'reused neutral material not disposed on old yard release');
  // Calling releasePlants again is idempotent.
  y1.group.userData.releasePlants(keep);
  for (const [, count] of geoDisposes) assert.equal(count, 0);

  // Bake source geometry, materials and atlas key are identical after width 12 mm,
  // and releaseBakeSource never disposes neutral's retained materials.
  house.groups.site.remove(y1.group);
  house.groups.site.add(y2.group);
  house.root.updateMatrixWorld(true);
  const bake2 = bakeSource(house.root);
  const snap2 = sourceSnapshot(bake2);
  assert.deepEqual(snap2, snap1, 'bake source geometry and materials are byte-identical after lawn width change');
  const atlas2 = buildAtlas(bake2, p2, layout);
  assert.equal(atlas2.key, atlas1.key, 'lawn width change must not change bake key');
  releaseBakeSource(house.root);
  for (const [, count] of matDisposes) assert.equal(count, 0, 'releaseBakeSource must not dispose retained neutral materials');

  // syncBakeCover still targets the new neutral group.
  const pRoof = structuredClone(p2);
  pRoof.buildings[0].roof.sections = [];
  const nextCover = createSkyCover(pRoof);
  skyCover.staticOpen = origStaticOpen;
  writeWeatherOpen(y2.group, nextCover);
  const freshNeutral = await buildYard(withoutSurfaceMaterials(pRoof), k, 'high', { viewing: true, skyCover: nextCover, bakeSource: true });
  const n2Weather = [], freshWeather = [];
  n2.traverse(o => { if (o.isMesh && o.geometry?.attributes.weatherOpen) n2Weather.push(Array.from(o.geometry.attributes.weatherOpen.array)); });
  freshNeutral.group.traverse(o => { if (o.isMesh && o.geometry?.attributes.weatherOpen) freshWeather.push(Array.from(o.geometry.attributes.weatherOpen.array)); });
  assert.deepEqual(n2Weather, freshWeather, 'syncBakeCover updates the new neutral group');
  freshNeutral.group.userData.releasePlants();
  disposeObject(freshNeutral.group);

  // Final release of y2 frees all neutral geometries and materials once.
  y2.group.userData.releasePlants();
  disposeObject(y2.group);
  assert.equal(n2.userData.disposed, true, 'final neutral group disposed');
  for (const [, count] of geoDisposes) assert.equal(count, 1, 'each neutral geometry disposed exactly once');
  for (const [, count] of matDisposes) assert.equal(count, 1, 'each neutral material disposed exactly once');
});

await test('bake_source_matches_baseline_head_exactly_fresh_and_after_grass_reuse', async () => {
  const layout = { room: { density: 1, page: 512, gutter: 2 } };
  const { plan, kit: houseKit } = input.household;

  const hTwin = headGen.buildTwin(structuredClone(plan), structuredClone(houseKit), 'high', { viewing: true });
  await hTwin.ready;
  const hYard = await headYard.buildYard(structuredClone(plan), structuredClone(houseKit), 'high', { viewing: true, skyCover: hTwin.skyCover });
  hTwin.groups.site.add(hYard.group);
  hTwin.root.updateMatrixWorld(true);
  const hBake = headSrc.bakeSource(hTwin.root);
  const hSnap = sourceSnapshot(hBake);
  const hAtlas = headAtlas.buildAtlas(hBake, plan, layout);
  headSrc.releaseBakeSource(hTwin.root);

  const cTwin = buildTwin(structuredClone(plan), structuredClone(houseKit), 'high', { viewing: true });
  await cTwin.ready;
  const cYard1 = await buildYard(structuredClone(plan), structuredClone(houseKit), 'high', { viewing: true, skyCover: cTwin.skyCover });
  cTwin.groups.site.add(cYard1.group);
  cTwin.root.updateMatrixWorld(true);
  const cBake1 = bakeSource(cTwin.root);
  const cSnap1 = sourceSnapshot(cBake1);
  const cAtlas1 = buildAtlas(cBake1, plan, layout);
  releaseBakeSource(cTwin.root);

  // Keep full equality, but avoid formatting a huge diff that can hide the failure behind a timeout.
  assertSourceMatches(cSnap1, hSnap, 'fresh bake source matches baseline meshes, geometry hashes, and material keys');
  assert.equal(cAtlas1.key, hAtlas.key, 'fresh bake atlas key matches HEAD');

  const plan2 = structuredClone(plan);
  plan2.site = { ...(plan2.site || {}), look: { ...(plan2.site?.look || {}), lawn: { ...(plan2.site?.look?.lawn || {}), width_mm: 12 } } };
  const cYard2 = await buildYard(plan2, structuredClone(houseKit), 'high', { viewing: true, previous: cYard1.group, skyCover: cTwin.skyCover });
  cYard2.group.userData.adoptParts();
  cTwin.groups.site.remove(cYard1.group);
  cTwin.groups.site.add(cYard2.group);
  cTwin.root.updateMatrixWorld(true);
  const cBake2 = bakeSource(cTwin.root);
  const cSnap2 = sourceSnapshot(cBake2);
  const cAtlas2 = buildAtlas(cBake2, plan2, layout);
  releaseBakeSource(cTwin.root);

  assertSourceMatches(cSnap2, hSnap, 'reused-neutral bake source after grass width 12 mm matches baseline exactly');
  assert.equal(cAtlas2.key, hAtlas.key, 'reused-neutral atlas key matches HEAD');

  const keep = new Set(cYard2.group.userData.materials.values());
  cYard1.group.userData.releasePlants(keep);
  disposeObject(cYard1.group, { keepMaterials: keep });
  cYard2.group.userData.releasePlants();
  disposeObject(cYard2.group);
  hYard.group.userData.releasePlants();
  disposeObject(hYard.group);
});

await test('grass_weather_open_samples_each_instance_once_and_matches_single_pass', async () => {
  const p1 = makePlan(), k = kit();
  const skyCover = createSkyCover(p1);
  const y1 = await buildYard(p1, k, 'high', { viewing: true, skyCover });

  const origStatic = skyCover.staticOpen, origSlab = skyCover.slabOpen;
  let staticCalls = 0, slabCalls = 0;
  skyCover.staticOpen = (...args) => { staticCalls++; return origStatic(...args); };
  skyCover.slabOpen = (...args) => { slabCalls++; return origSlab(...args); };

  const p2 = structuredClone(p1);
  p2.site.look = { lawn: { width_mm: 12 } };
  const y2 = await buildYard(p2, k, 'high', { viewing: true, previous: y1.group, skyCover });
  const callsAfterBuild = staticCalls;
  const field = y2.group.userData.grass;
  const jointCount = field.jointMesh ? field.jointMesh.instanceMatrix.count : 0;
  const edgeMesh = y2.group.children.find(o => o.isInstancedMesh && o.userData.yardPart === 'grass' && o.userData.yardGrass && !o.userData.grassField && !o.userData.weatherInstanceColor);
  const expectedGrassInstances = jointCount + (edgeMesh ? edgeMesh.count : 0);
  assert.equal(callsAfterBuild, expectedGrassInstances, 'writeWeatherOpen skips GPU field meshes and samples only joint/edge meshes once');

  y2.group.userData.adoptParts();
  assert.equal(staticCalls, callsAfterBuild, 'adoptParts does not resample grass');
  assert.ok(slabCalls <= expectedGrassInstances, 'slabOpen is never called more than once per sampled grass instance');

  // Verify field lawn texture matches a fresh rasterLawn pass with the same skyCover.
  skyCover.staticOpen = origStatic;
  skyCover.slabOpen = origSlab;
  const freshRaster = rasterLawn(p2, { cover: skyCover, reachSpread: 1 });
  assert.deepEqual(field.raster.data, freshRaster.data, 'field lawn texture exposure matches fresh rasterLawn');

  const keep = new Set(y2.group.userData.materials.values());
  y1.group.userData.releasePlants(keep);
  disposeObject(y1.group, { keepMaterials: keep });
  y2.group.userData.releasePlants();
  disposeObject(y2.group);
});

await test('rebuilt_neutral_part_disposes_replaced_only_and_cancelled_build_leaves_previous_intact', async () => {
  const p1 = makePlan(), k = kit();
  const skyCover = createSkyCover(p1);
  const y1 = await buildYard(p1, k, 'high', { skyCover });
  const n1 = y1.group.userData.bakeNeutral;
  const oldFenceMeshes = n1.children.filter(o => o.userData.yardPart === 'fences');
  const oldTerrainMeshes = n1.children.filter(o => o.userData.yardPart === 'terrain');
  assert.ok(oldFenceMeshes.length > 0 && oldTerrainMeshes.length > 0);

  let oldFenceDisposed = 0, oldTerrainDisposed = 0;
  for (const m of oldFenceMeshes) m.traverse(o => o.geometry?.addEventListener('dispose', () => oldFenceDisposed++));
  for (const m of oldTerrainMeshes) m.traverse(o => o.geometry?.addEventListener('dispose', () => oldTerrainDisposed++));

  const p2 = structuredClone(p1);
  p2.site.fence[0].polyline[1][0] += 4;

  // Cancelled build: never adopts, releases cleanly without harming n1.
  const cancelled = await buildYard(p2, k, 'high', { previous: y1.group, skyCover });
  const nCancel = cancelled.group.userData.bakeNeutral;
  let cancelFenceDisposed = 0;
  for (const m of nCancel.children.filter(o => o.userData.yardPart === 'fences'))
    m.traverse(o => o.geometry?.addEventListener('dispose', () => cancelFenceDisposed++));
  const keep1 = new Set(y1.group.userData.materials.values());
  cancelled.group.userData.releasePlants(keep1);
  disposeObject(cancelled.group, { keepMaterials: keep1 });
  assert.ok(cancelFenceDisposed > 0, 'cancelled neutral fence geometry is disposed');
  assert.equal(oldFenceDisposed, 0, 'previous neutral fence untouched by cancel');
  assert.equal(oldTerrainDisposed, 0, 'previous neutral terrain untouched by cancel');
  assert.ok(oldTerrainMeshes.every(o => o.parent === n1), 'previous neutral still owns terrain');

  // Accepted build: adopts terrain, replaces fence, releases old neutral fence only.
  const y2 = await buildYard(p2, k, 'high', { previous: y1.group, skyCover });
  const n2 = y2.group.userData.bakeNeutral;
  y2.group.userData.adoptParts();
  const keep2 = new Set(y2.group.userData.materials.values());
  y1.group.userData.releasePlants(keep2);
  disposeObject(y1.group, { keepMaterials: keep2 });
  assert.equal(oldFenceDisposed, oldFenceMeshes.length, 'replaced neutral fence geometry disposed once');
  assert.equal(oldTerrainDisposed, 0, 'reused neutral terrain geometry preserved');
  assert.ok(oldTerrainMeshes.every(o => o.parent === n2), 'reused neutral terrain adopted');

  y2.group.userData.releasePlants();
  disposeObject(y2.group);
  assert.ok(oldTerrainDisposed > 0, 'reused neutral terrain disposed on final release');
});

for (const adoptFirst of ['B', 'A']) await test(`overlapping_cancelled_rebuild_preserves_adopted_neutral_materials_and_textures_${adoptFirst}`, async () => {
  const runCase = async adoptFirst => {
    const p0 = makePlan();
    p0.site.fire_pit = [];
    const k = { materials: { fence: { pattern: 'lattice' } }, manifest: {} };
    const house = buildTwin(p0, k, 'high', { viewing: true }); await house.ready;
    const skyCover = house.skyCover;
    const P = await buildYard(p0, k, 'high', { viewing: true, skyCover });

    const winnerPlan = structuredClone(p0);
    winnerPlan.site.look = { lawn: { width_mm: 12 } };
    const loserPlan = structuredClone(p0);
    loserPlan.site.fence[0].polyline[1][0] += 4;
    loserPlan.site.fire_pit = [{ id: 'pit-loser', shape: 'round', at: [10, 22], radius: 2, fuel: 'gas', body: 'stone', top: 'granite' }];

    // Prepare A and B from P without adopting either.
    const A = await buildYard(adoptFirst === 'A' ? winnerPlan : loserPlan, k, 'high', { viewing: true, previous: P.group, skyCover });
    const B = await buildYard(adoptFirst === 'B' ? winnerPlan : loserPlan, k, 'high', { viewing: true, previous: P.group, skyCover });
    const winner = adoptFirst === 'B' ? B : A;
    const loser = adoptFirst === 'B' ? A : B;
    const pNeutral = P.group.userData.bakeNeutral;
    const wNeutral = winner.group.userData.bakeNeutral;
    const lNeutral = loser.group.userData.bakeNeutral;

    // Shared mesh materials need retention even when absent from the material maps.
    const meshOnly = new THREE.MeshStandardMaterial({ map: new THREE.Texture() });
    for (const neutral of [pNeutral, wNeutral, lNeutral]) {
      assert.ok(![...neutral.userData.materials.values()].includes(meshOnly));
      neutral.add(new THREE.Mesh(new THREE.BoxGeometry(), meshOnly));
    }

    const collectMats = group => {
      const set = new Set(group.userData.materials?.values() || []);
      group.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) set.add(m); });
      return set;
    };
    const pMatSet = collectMats(pNeutral);
    const loserOnlyMats = new Map(), loserOnlyGeos = new Map();
    for (const m of collectMats(lNeutral)) {
      if (!pMatSet.has(m)) {
        loserOnlyMats.set(m, 0);
        m.addEventListener('dispose', () => loserOnlyMats.set(m, loserOnlyMats.get(m) + 1));
      }
    }
    lNeutral.traverse(o => {
      if (o.geometry && !loserOnlyGeos.has(o.geometry)) {
        loserOnlyGeos.set(o.geometry, 0);
        o.geometry.addEventListener('dispose', () => loserOnlyGeos.set(o.geometry, loserOnlyGeos.get(o.geometry) + 1));
      }
    });
    assert.ok(loserOnlyMats.size > 0, `${adoptFirst}: loser has unique neutral materials`);
    assert.ok(loserOnlyGeos.size > 0, `${adoptFirst}: loser has unique neutral geometries`);

    // Adopt winner and attach it, then track winner's live neutral materials & textures.
    winner.group.userData.adoptParts();
    house.groups.site.add(winner.group);
    house.root.updateMatrixWorld(true);
    const wMatSet = collectMats(wNeutral);
    const wMatDisposes = new Map(), wTexDisposes = new Map();
    for (const m of wMatSet) {
      wMatDisposes.set(m, 0);
      m.addEventListener('dispose', () => wMatDisposes.set(m, wMatDisposes.get(m) + 1));
      for (const v of Object.values(m)) {
        if (v?.isTexture && !wTexDisposes.has(v)) {
          wTexDisposes.set(v, 0);
          v.addEventListener('dispose', () => wTexDisposes.set(v, wTexDisposes.get(v) + 1));
        }
      }
    }
    assert.ok(wMatDisposes.size > 0, `${adoptFirst}: tracked neutral materials`);
    assert.ok(wTexDisposes.size > 0, `${adoptFirst}: tracked neutral textures (lattice alphaMap)`);

    // Release P: winner neutral materials and textures must survive untouched.
    const keepW = new Set(winner.group.userData.materials.values());
    P.group.userData.releasePlants(keepW);
    disposeObject(P.group, { keepMaterials: keepW });
    assert.equal(pNeutral.userData.disposed, true, `${adoptFirst}: P neutral is disposed`);
    for (const [, count] of wMatDisposes) assert.equal(count, 0, `${adoptFirst}: winner neutral materials alive after P release`);
    for (const [, count] of wTexDisposes) assert.equal(count, 0, `${adoptFirst}: winner neutral textures alive after P release`);

    // Release loser unadopted (simulating twin_view revision mismatch after P disposal).
    loser.group.userData.releasePlants(keepW);
    disposeObject(loser.group, { keepMaterials: keepW });
    for (const [, count] of wMatDisposes) assert.equal(count, 0, `${adoptFirst}: winner neutral materials get ZERO disposes when loser is released`);
    for (const [, count] of wTexDisposes) assert.equal(count, 0, `${adoptFirst}: winner neutral textures get ZERO disposes when loser is released`);
    for (const [, count] of loserOnlyMats) assert.equal(count, 1, `${adoptFirst}: loser-only neutral materials disposed once`);
    for (const [, count] of loserOnlyGeos) assert.equal(count, 1, `${adoptFirst}: loser-only neutral geometries disposed once`);

    // Geometry-only bake clones still retain winner neutral materials cleanly.
    const bake = bakeSource(house.root);
    assert.ok(bake.children.length > 0);
    releaseBakeSource(house.root);
    for (const [, count] of wMatDisposes) assert.equal(count, 0, `${adoptFirst}: winner neutral materials alive after releaseBakeSource`);
    for (const [, count] of wTexDisposes) assert.equal(count, 0, `${adoptFirst}: winner neutral textures alive after releaseBakeSource`);

    // Winner's own final release disposes its neutral materials and textures once.
    winner.group.userData.releasePlants();
    disposeObject(winner.group);
    assert.equal(wNeutral.userData.disposed, true, `${adoptFirst}: winner neutral disposed on final release`);
    for (const [, count] of wMatDisposes) assert.equal(count, 1, `${adoptFirst}: winner neutral materials disposed once on final release`);
    for (const [, count] of wTexDisposes) assert.equal(count, 1, `${adoptFirst}: winner neutral textures disposed once on final release`);
  };

  await runCase(adoptFirst);
});

await test('overlapping_cancelled_rebuild_walks_multihop_handoff_chain', async () => {
  const p0 = makePlan();
  p0.site.fire_pit = [];
  const k = { materials: { fence: { pattern: 'lattice' } }, manifest: {} };
  const skyCover = createSkyCover(p0);
  const P = await buildYard(p0, k, 'high', { viewing: true, skyCover });
  const pA = structuredClone(p0); pA.site.fence[0].polyline[1][0] += 4;
  const pB = structuredClone(p0); pB.site.look = { lawn: { width_mm: 12 } };
  const pC = structuredClone(p0); pC.site.look = { lawn: { type: 'bermuda' } };

  const A = await buildYard(pA, k, 'high', { viewing: true, previous: P.group, skyCover });
  const B = await buildYard(pB, k, 'high', { viewing: true, previous: P.group, skyCover });
  B.group.userData.adoptParts();
  const keepB = new Set(B.group.userData.materials.values());
  P.group.userData.releasePlants(keepB); disposeObject(P.group, { keepMaterials: keepB });

  const C = await buildYard(pC, k, 'high', { viewing: true, previous: B.group, skyCover });
  C.group.userData.adoptParts();
  const cNeutral = C.group.userData.bakeNeutral;
  const matDisposes = new Map(), texDisposes = new Map();
  const cMats = new Set(cNeutral.userData.materials.values());
  cNeutral.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) cMats.add(m); });
  for (const m of cMats) {
    matDisposes.set(m, 0);
    m.addEventListener('dispose', () => matDisposes.set(m, matDisposes.get(m) + 1));
    for (const v of Object.values(m)) if (v?.isTexture && !texDisposes.has(v)) {
      texDisposes.set(v, 0);
      v.addEventListener('dispose', () => texDisposes.set(v, texDisposes.get(v) + 1));
    }
  }
  assert.ok(matDisposes.size > 0 && texDisposes.size > 0);
  const keepC = new Set(C.group.userData.materials.values());
  B.group.userData.releasePlants(keepC); disposeObject(B.group, { keepMaterials: keepC });
  for (const [, count] of matDisposes) assert.equal(count, 0, 'C neutral materials survive B release');
  for (const [, count] of texDisposes) assert.equal(count, 0, 'C neutral textures survive B release');

  // Now both P and B are disposed; C is the live successor two hops away.
  A.group.userData.releasePlants(keepC); disposeObject(A.group, { keepMaterials: keepC });
  for (const [, count] of matDisposes) assert.equal(count, 0, 'C neutral materials survive late cancel of A');
  for (const [, count] of texDisposes) assert.equal(count, 0, 'C neutral textures survive late cancel of A');

  C.group.userData.releasePlants(); disposeObject(C.group);
  for (const [, count] of matDisposes) assert.equal(count, 1, 'C neutral materials disposed once on final release');
  for (const [, count] of texDisposes) assert.equal(count, 1, 'C neutral textures disposed once on final release');
});

await test('mounted_editor_settle_width_change_reuses_neutral_and_releases_previous', async () => {
  location.search = '?test=1';
  const p1 = makePlan(), k = kit();
  const shell = new Element(); shell.className = 'editor-shell';
  const host = new Element(); shell.append(host);
  const view = await mountTwin(host, { plan: p1, kit: k, tier: 'high', bake: false });
  try {
    const yard1 = view.scene.getObjectByName('yard');
    const n1 = yard1.userData.bakeNeutral;
    const n1Children = [...n1.children];
    assert.ok(n1Children.length > 0);
    const p2 = structuredClone(p1);
    p2.site.look = { lawn: { width_mm: 12 } };
    await view.settle(p2);
    while (view.yardSettling) await new Promise(r => setTimeout(r, 1));
    assert.equal(view.yardError, null);
    const yard2 = view.scene.getObjectByName('yard');
    assert.notEqual(yard2, yard1);
    const n2 = yard2.userData.bakeNeutral;
    assert.ok(n2 && n2 !== n1);
    assert.deepEqual([...n2.children], n1Children, 'deferYard adopted every neutral child');
    assert.equal(n1.userData.disposed, true, 'deferYard released old neutral group');
  } finally {
    view.dispose();
  }
});

await test('buildGrassAsync_matches_buildGrass_bit_for_bit_across_yields', async () => {
  const p = makePlan(), k = kit();
  const lawn = new THREE.MeshStandardMaterial({ color: '#58783b' });
  const syncField = buildGrass(p, k, 'medium', lawn);
  const asyncField = await buildGrassAsync(p, k, 'medium', lawn, 0, { budgetMs: 0 });
  assert.equal(asyncField.instances, syncField.instances);
  assert.equal(asyncField.jointInstances, syncField.jointInstances);
  assert.equal(asyncField.draws, syncField.draws);
  assert.equal(asyncField.limited, syncField.limited);
  assert.equal(asyncField.salt, syncField.salt);
  assert.deepEqual(asyncField.layout, syncField.layout);
  assert.deepEqual(asyncField.raster.data, syncField.raster.data);
  assert.equal(asyncField.levels.length, syncField.levels.length);
  for (let i = 0; i < syncField.levels.length; i++) {
    assert.equal(asyncField.levels[i].count, syncField.levels[i].count);
    assert.deepEqual(asyncField.levels[i].geometry.attributes.grassBlock.array, syncField.levels[i].geometry.attributes.grassBlock.array);
    assert.ok(asyncField.levels[i].boundingBox.equals(syncField.levels[i].boundingBox));
    assert.ok(asyncField.levels[i].boundingSphere.equals(syncField.levels[i].boundingSphere));
  }
  disposeObject(syncField.mesh);
  disposeObject(asyncField.mesh);
  lawn.dispose();
});

await test('grass_async_placements_are_byte_identical_to_sync_across_species_and_widths', async () => {
  const digestField = f => ({
    instances: f.instances,
    jointInstances: f.jointInstances,
    draws: f.draws,
    regions: f.regions,
    animated: f.animated,
    limited: f.limited,
    salt: f.salt,
    layout: f.layout,
    raster: bufHash(f.raster.data),
    bladesPerClump: f.bladesPerClump,
    trianglesPerClump: f.trianglesPerClump,
    levels: f.levels.map(t => ({
      count: t.count,
      blocks: bufHash(t.geometry.attributes.grassBlock.array),
      box: [t.boundingBox.min.toArray(), t.boundingBox.max.toArray()],
      sphere: [t.boundingSphere.center.toArray(), t.boundingSphere.radius],
    })),
    joint: f.jointMesh ? {
      count: f.jointMesh.count,
      mat: bufHash(f.jointMesh.instanceMatrix.array),
      col: bufHash(f.jointMesh.instanceColor.array),
    } : null,
  });
  const lawn = new THREE.MeshStandardMaterial({ color: '#58783b' });
  const speciesList = Object.keys(GRASS_SPECIES);
  try {
    for (const { label, plan, kit: lotKit } of privateInput.grassFixtures) {
      // One direct fresh-raster equality assertion + full field equality per fixture;
      // rasterLawn does not depend on species or width_mm, so reuse the validated raster across the matrix.
      let sharedRaster = null;
      const freshSync = buildGrass(plan, lotKit, 'high', lawn);
      let freshAsync;
      try {
        freshAsync = await buildGrassAsync(plan, lotKit, 'high', lawn, 0, { budgetMs: 8 });
        assert.deepEqual(freshAsync.raster.data, freshSync.raster.data, `${label} fresh buildGrassAsync raster must equal buildGrass`);
        assert.deepEqual(digestField(freshAsync), digestField(freshSync), `${label} fresh buildGrassAsync field must match buildGrass`);
        sharedRaster = freshSync.raster;
      } finally {
        if (freshSync.mesh) disposeObject(freshSync.mesh);
        if (freshAsync?.mesh) disposeObject(freshAsync.mesh);
      }
      for (const type of speciesList) {
        for (const width_mm of [speciesWidthMm(type), Math.max(.5, speciesWidthMm(type) / 2)]) {
          const p = structuredClone(plan);
          p.site = { ...(p.site || {}), look: { ...(p.site?.look || {}), lawn: { ...(p.site?.look?.lawn || {}), type, width_mm } } };
          const fSync = buildGrass(p, lotKit, 'high', lawn, 0, { raster: sharedRaster });
          let fAsync;
          try {
            fAsync = await buildGrassAsync(p, lotKit, 'high', lawn, 0, { budgetMs: 8, raster: sharedRaster });
            assert.deepEqual(digestField(fAsync), digestField(fSync), `${label} ${type} width_mm=${width_mm} buildGrassAsync must match buildGrass`);
          } finally {
            if (fSync.mesh) disposeObject(fSync.mesh);
            if (fAsync?.mesh) disposeObject(fAsync.mesh);
          }
        }
      }
    }
  } finally {
    lawn.dispose();
  }
});

finish();
"""


def main():
    sys.path.insert(0, str(ROOT))
    from services.twin_model_bridge import assemble, flatten
    from tools import demo_seed

    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    household_raw = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    household = {'plan': flatten(assemble(household_raw)[0]), 'kit': kit}
    grass_fixtures = [{'label': 'demo', 'plan': demo_seed.demo_plan(), 'kit': kit}]
    if OWNER.exists():
        owner_model = json.loads(OWNER.read_text(encoding='utf-8'))['model']
        grass_fixtures.append({'label': 'owner', 'plan': flatten(owner_model), 'kit': kit})

    paths = []
    try:
        job = {'root': ROOT.as_posix(), 'headSources': baseline_sources(), 'household': household}
        for suffix, content in (('.mjs', DRIVER), ('.json', json.dumps(job))):
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix=suffix, prefix='yard_neutral_', delete=False) as f:
                paths.append(Path(f.name))
                f.write(content)
        result = subprocess.run([shutil.which('node') or 'node', str(paths[0]), str(paths[1])],
                                input=json.dumps({'grassFixtures': grass_fixtures}),
                                text=True, encoding='utf-8', timeout=240)
        return result.returncode
    finally:
        for p in paths:
            p.unlink(missing_ok=True)


if __name__ == '__main__':
    sys.exit(main())
