"""Test lawn look uniforms, CPU tint, seed/density tile rebuilds, reuse keys and budget hook."""
import sys
from pathlib import Path

from test_twin_untouched_house_js import COMMON
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = COMMON + r"""
const Y = await import(file('static/twin/twin_yard.js'));
const B = await import(file('static/twin/yard_grass.js'));
const L = await import(file('static/twin/yard_look.js'));
const F = await import(file('static/twin/grass_field.js'));
const T = await import(file('static/twin/twin_tiers.js'));
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const {createUnlit} = await import(file('static/twin/unlit.js'));
const {disposeObject} = await import(file('static/twin/twin_library.js'));

const lawn = () => new THREE.MeshStandardMaterial({color: '#58783b'});
const make = (look = undefined) => ({
  units: 'ft',
  buildings: [{id: 'b', position: [14, 14], rotation: 0, base: 0,
    levels: [{id: 'L', elevation: 0, ceiling: 8, outline: square(0, 0, 20)}], rooms: [], walls: []}],
  materials: {},
  site: {
    lot: square(0, 0, 80, 70),
    hardscape: [{id: 'patio', polygon: square(44, 18, 18, 12)}],
    beds: [{id: 'bed', polygon: square(62, 48, 12, 8)}],
    edges: [], planting: [], furniture: [],
    ...(look === undefined ? {} : {look}),
  },
});
const flatten = f => {
  const rows = [];
  for (const tile of f.tiles) {
    for (let i = 0; i < tile.instanceMatrix.count; i++) {
      rows.push(Array.from(tile.instanceMatrix.array.subarray(i * 16, i * 16 + 16)));
    }
  }
  return rows;
};
const compile = (m, kind = 'standard') => {
  const s = {uniforms: {}, vertexShader: THREE.ShaderLib[kind].vertexShader,
    fragmentShader: THREE.ShaderLib[kind].fragmentShader};
  m.onBeforeCompile(s, {});
  return s;
};
const release = f => { if (f?.mesh) disposeObject(f.mesh); };
const S = await import(file('static/twin/yard_grass_species.js'));
await test('tile_seed_matches_its_float32_storage_for_every_root', () => {
  for (let i = 0; i < 20000; i++) {
    const seed = B.grassSeed(Math.fround(i * .0143), Math.fround(-i * .137));
    assert.equal(seed, Math.fround(seed));
  }
});
const snapshot = JSON.parse((await import('node:fs')).readFileSync(new URL(file('tests/fixtures/grass_bluegrass_geometry.json')), 'utf8'));
await test('species_geometry_preserves_original_buffers_and_matches_cost', () => {
  const original = B.bladeGeometry(S.grassSpecies(), 5);
  for (const key of ['position','normal']) assert.deepEqual(Array.from(original.attributes[key].array), snapshot[key]);
  assert.deepEqual(Array.from(original.index.array), snapshot.index);
  for (const sp of Object.values(S.GRASS_SPECIES)) for (const scale of [1,.5]) {
    const blades = S.coverageBlades(sp, scale), g = B.bladeGeometry(sp, blades);
    assert.equal(g.index.count/3, S.clumpTriangles(sp, blades));
    assert.equal(g.attributes.grassShape.itemSize, 4);
    assert.equal(B.bladeGeometry(sp, blades), g);
  }
});
await test('custom_species_geometry_never_reads_writes_or_evicts_the_bluegrass_cache', () => {
  const bluegrass=B.bladeGeometry(S.grassSpecies(),5),canonical=B.bladeGeometry(S.GRASS_SPECIES.zoysia,5);
  const custom=B.bladeGeometry({...S.GRASS_SPECIES.zoysia},5);
  assert.notEqual(custom,bluegrass);assert.notEqual(custom,canonical);
  assert.deepEqual(Array.from(custom.attributes.position.array),Array.from(canonical.attributes.position.array));
  assert.notDeepEqual(Array.from(custom.attributes.position.array),Array.from(bluegrass.attributes.position.array));
  assert.equal(custom.userData.grassGeometry.type,'custom');
  assert.equal(B.bladeGeometry(S.grassSpecies(),5),bluegrass);
  custom.dispose();assert.equal(B.bladeGeometry(S.grassSpecies(),5),bluegrass);
  bluegrass.dispose();
  const uncached=B.bladeGeometry({...S.GRASS_SPECIES.zoysia},5),fresh=B.bladeGeometry(S.grassSpecies(),5);
  assert.notEqual(uncached,fresh);assert.deepEqual(Array.from(fresh.attributes.position.array),snapshot.position);
  uncached.dispose();assert.equal(B.bladeGeometry(S.grassSpecies(),5),fresh);
});
await test('clump_stats_fall_back_when_tile_geometry_metadata_is_missing', () => {
  const f=B.buildGrass(make(),kit(),'medium',lawn()),tile=f.tiles[0],geometry=tile.geometry;
  try {
    for(const missing of [undefined,{}, {userData:{}}, {userData:{grassGeometry:{}}}]) {
      tile.geometry=missing;assert.equal(f.bladesPerClump,15);assert.equal(f.trianglesPerClump,45);
    }
  } finally {tile.geometry=geometry;release(f);}
});
await test('species_preview_swaps_geometry_without_instances_or_programs_and_releases_last_user', () => {
  const a=B.buildGrass(make(),kit(),'medium',lawn()), b=B.buildGrass(make(),kit(),'medium',lawn());
  const old=a.tiles[0].geometry, matrices=a.tiles.map(t=>t.instanceMatrix), colors=a.tiles.map(t=>t.instanceColor);
  const key=a.tiles[0].material.customProgramCacheKey();let disposed=0;old.addEventListener('dispose',()=>disposed++);
  L.applyYardLook(a.mesh,{site:{look:{lawn:{type:'zoysia',width_mm:1.5}}}});
  assert.equal(disposed,0);
  a.tiles.forEach((t,i)=>{assert.notEqual(t.geometry,old);assert.equal(t.instanceMatrix,matrices[i]);assert.equal(t.instanceColor,colors[i]);});
  assert.equal(a.bladesPerClump,24);assert.equal(a.trianglesPerClump,72);
  assert.deepEqual(a.tiles[0].material.userData.grassUniforms.grassSpecies.value.toArray(),S.grassSpecies('zoysia').colour);
  assert.equal(a.tiles[0].material.customProgramCacheKey(),key);
  const shader=compile(a.tiles[0].material);assert.match(shader.vertexShader,/attribute vec4 grassShape/);
  assert.ok(!shader.vertexShader.includes('5.0'));assert.match(shader.fragmentShader,/lawn \*= grassSpecies/);
  L.applyYardLook(b.mesh,{site:{look:{lawn:{type:'fine_fescue'}}}});assert.equal(disposed,1);
  release(a);release(b);
});
await test('triangle_budget_reduces_clumps_and_keys_track_only_nondefault_cost', () => {
  const p={buildings:[],site:{lot:square(0,0,500)}},q={...p,site:{...p.site,look:{lawn:{type:'zoysia',width_mm:1.5}}}};
  const a=B.buildGrass(p,kit(),'medium',lawn()),b=B.buildGrass(q,kit(),'medium',lawn());
  assert.ok(b.limited&&b.instances<a.instances);assert.ok(b.instances*b.trianglesPerClump<=T.TIERS.medium.lawnBlades*15);
  assert.notEqual(Y.yardPartKeys(p,kit(),'medium').grass,Y.yardPartKeys(q,kit(),'medium').grass);
  assert.equal(Y.yardPartKeys(p,kit(),'medium').grass,Y.yardPartKeys({...p,site:{...p.site,look:{lawn:{type:'centipede'}}}},kit(),'medium').grass);
  release(a);release(b);
});
await test('mounted_stats_count_kept_and_current_draws_and_hide_on_low', async () => {
  location.search='?test=1';const v=await mountTwin(new Element(),{plan:make(),kit:kit(),tier:'medium',bake:false});
  try{const f=v.scene.getObjectByName('yard').userData.grass;for(const t of f.tiles)t.count=Math.min(3,t.instanceMatrix.count);
    const drawn=f.tiles.reduce((n,t)=>n+t.count,0);
    assert.deepEqual(v.grassStats(),{placed:f.instances*15,drawnNow:drawn*15,triangles:drawn*45,limited:f.limited,tier:'medium'});
    v.previewYardLook({...make(),site:{...make().site,look:{lawn:{type:'zoysia'}}}});assert.equal(v.grassStats().placed,f.instances*24);
  }finally{v.dispose();}
  const low=await mountTwin(new Element(),{plan:make(),kit:kit(),tier:'low',bake:false});
  try{assert.equal(low.grassStats(),null);}finally{low.dispose();}
});

await test('stats_exclude_fringe_and_follow_geometry_in_unlit',async()=>{
 location.search='?test=1';const p=make();p.site.edges=[{points:[[1,1],[10,1]]}];
 const v=await mountTwin(new Element(),{plan:p,kit:kit(),tier:'high',bake:false});
 try{const f=v.scene.getObjectByName('yard').userData.grass,kept=f.tiles.reduce((n,t)=>n+t.instanceMatrix.count,0);
   assert.ok(f.instances>kept,'legacy info includes fringe');assert.equal(v.grassStats().placed,kept*15);
   v.setUnlit(true);v.previewYardLook({...p,site:{...p.site,look:{lawn:{type:'fine_fescue',width_mm:.5}}}});
   assert.equal(v.grassStats().placed,kept*36);assert.equal(f.trianglesPerClump,36);
 }finally{v.dispose();}
});

await test('no_look_and_default_look_match_today_matrices_and_part_key_exactly', () => {
  const plain = make();
  const explicitDefault = make({lawn: {type: 'lawn', seed: 0, cut: .33, width_mm: null, fuzz: .5, blades_per_sqft: 600, tint: null, tint_amount: 0, variation: 1}});
  const uniformOnly = make({lawn: {cut: .9, width_mm: 4.8, fuzz: 1, variation: 1.8, tint: '#aa6622', tint_amount: .6}});
  const k = kit();
  const keyPlain = Y.yardPartKeys(plain, k, 'high');
  assert.equal(JSON.parse(keyPlain.grass).length, 6, 'no-look key retains its original six inputs');
  const keyDefault = Y.yardPartKeys(explicitDefault, k, 'high');
  const keyUniform = Y.yardPartKeys(uniformOnly, k, 'high');
  assert.equal(keyDefault.grass, keyPlain.grass, 'explicit default keeps today grass key');
  assert.equal(keyUniform.grass, keyPlain.grass, 'uniform-only look keeps today grass key');
  assert.deepEqual(keyUniform, keyPlain, 'uniform-only look keeps all yard part keys');

  const fPlain = B.buildGrass(plain, k, 'medium', lawn());
  const fDefault = B.buildGrass(explicitDefault, k, 'medium', lawn());
  assert.equal(fDefault.instances, fPlain.instances);
  assert.equal(fDefault.tiles.length, fPlain.tiles.length);
  for (let t = 0; t < fPlain.tiles.length; t++) {
    assert.deepEqual(fDefault.tiles[t].instanceMatrix.array, fPlain.tiles[t].instanceMatrix.array);
    assert.deepEqual(fDefault.tiles[t].instanceColor.array, fPlain.tiles[t].instanceColor.array);
  }
  release(fPlain); release(fDefault);
});

await test('seed_changes_scatter_positions_at_same_count_and_seed_0_is_exact', () => {
  const k = kit();
  const p0 = make({lawn: {seed: 0}}), p42 = make({lawn: {seed: 42}});
  const f0 = B.buildGrass(p0, k, 'medium', lawn());
  const f42 = B.buildGrass(p42, k, 'medium', lawn());
  assert.ok(Math.abs(f42.instances - f0.instances) <= Math.max(20, f0.instances * .01),
    `seed changed count unexpectedly: ${f0.instances} vs ${f42.instances}`);
  const pos0 = new Set(flatten(f0).map(r => `${r[12].toFixed(4)}:${r[14].toFixed(4)}`));
  let same = 0;
  for (const r of flatten(f42)) if (pos0.has(`${r[12].toFixed(4)}:${r[14].toFixed(4)}`)) same++;
  assert.ok(same < f42.instances * .05, `seed 42 should move clump scatter (same=${same}/${f42.instances})`);
  // On a large lot, seed keeps the same clump count (modulo <= a handful of skirt corner cells).
  const capped = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 500, 500)}};
  const c0 = B.buildGrass(capped, k, 'medium', lawn());
  const c7 = B.buildGrass({...capped, site: {...capped.site, look: {lawn: {seed: 7}}}}, k, 'medium', lawn());
  assert.ok(Math.abs(c7.instances - c0.instances) <= 10, `large lot seed changed count: ${c0.instances} vs ${c7.instances}`);
  release(f0); release(f42); release(c0); release(c7);
});

await test('density_halves_count_stays_within_budget_and_lod_agrees_with_gpu_seed', () => {
  const k = kit();
  const full = B.buildGrass(make(), k, 'high', lawn());
  const half = B.buildGrass(make({lawn: {blades_per_sqft: 300}}), k, 'high', lawn());
  const quarter = B.buildGrass(make({lawn: {blades_per_sqft: 150}}), k, 'high', lawn());
  assert.ok(half.instances <= T.TIERS.high.lawnBlades);
  assert.ok(Math.abs(half.instances / full.instances - .5) < .02,
    `density 0.5 gave ${half.instances}/${full.instances}`);
  assert.ok(Math.abs(quarter.instances / full.instances - .25) < .02,
    `density 0.25 gave ${quarter.instances}/${full.instances}`);
  assert.equal(half.draws, half.tiles.length);
  assert.ok(half.tiles.every(t => t.count > 0 && t.instanceMatrix.count > 0));
  // Thinning is nested/stable: every quarter clump position exists in half, and every half in full.
  const keyOf = r => `${r[12].toFixed(4)}:${r[14].toFixed(4)}`;
  const fullSet = new Set(flatten(full).map(keyOf));
  const halfSet = new Set(flatten(half).map(keyOf));
  for (const r of flatten(half)) assert.ok(fullSet.has(keyOf(r)), 'density 0.5 must be subset of 1.0');
  for (const r of flatten(quarter)) assert.ok(halfSet.has(keyOf(r)), 'density 0.25 must be subset of 0.5');
  // CPU grassSeeds and GPU instanceColor.g agree across distance LOD updates.
  const FT = .3048;
  half.mesh.scale.setScalar(FT); half.mesh.updateMatrixWorld(true);
  full.mesh.scale.setScalar(FT); full.mesh.updateMatrixWorld(true);
  const camera = new THREE.PerspectiveCamera();
  camera.position.set(12, 45, -12);
  full.update(5, null, 180, camera);
  half.update(5, null, 180, camera);
  const fullFar = full.tiles.reduce((n, t) => n + t.count, 0);
  const halfFar = half.tiles.reduce((n, t) => n + t.count, 0);
  assert.ok(halfFar < fullFar * .6, `overview/far count should also thin (half=${halfFar}, full=${fullFar})`);
  for (const tile of half.tiles) {
    const a = tile.instanceMatrix.array, root = new THREE.Vector3();
    for (let i = 0; i < tile.instanceMatrix.count; i++) {
      const cpuSeed = tile.userData.grassSeeds[i];
      const gpuSeed = tile.instanceColor.getY(i);
      assert.ok(Math.abs(cpuSeed - gpuSeed) < 1e-6, 'CPU seed must match GPU instanceColor.g');
      if (i > 0) assert.ok(cpuSeed >= tile.userData.grassSeeds[i - 1], 'seeds stay sorted');
      root.fromArray(a, i * 16 + 12).applyMatrix4(tile.matrixWorld);
      const keep = B.grassKeep(root.distanceTo(camera.position));
      if (gpuSeed < keep + B.GRASS_FADE_MARGIN) assert.ok(i < tile.count, 'every visible GPU clump is submitted');
    }
  }
  release(full); release(half); release(quarter);
});

await test('seed_and_density_change_only_grass_part_key_and_reuse_other_parts', async () => {
  const k = kit(), basePlan = make();
  const baseKeys = Y.yardPartKeys(basePlan, k, 'medium');
  const seedKeys = Y.yardPartKeys(make({lawn: {seed: 9}}), k, 'medium');
  const densKeys = Y.yardPartKeys(make({lawn: {blades_per_sqft: 360}}), k, 'medium');
  for (const part of Y.YARD_PARTS) {
    if (part === 'grass') {
      assert.notEqual(seedKeys.grass, baseKeys.grass);
      assert.notEqual(densKeys.grass, baseKeys.grass);
    } else {
      assert.equal(seedKeys[part], baseKeys[part], `seed must not invalidate ${part}`);
      assert.equal(densKeys[part], baseKeys[part], `density must not invalidate ${part}`);
    }
  }
  const y0 = await Y.buildYard(basePlan, k, 'medium');
  const y1 = await Y.buildYard(make({lawn: {seed: 9}}), k, 'medium', {previous: y0.group});
  assert.deepEqual(y1.group.userData.yardRebuiltParts, ['grass']);
  const y2 = await Y.buildYard(make({lawn: {seed: 9, cut: .9, tint: '#886622', tint_amount: .5}}), k, 'medium', {previous: y1.group});
  assert.deepEqual(y2.group.userData.yardRebuiltParts, []);
  disposeObject(y0.group); disposeObject(y1.group); disposeObject(y2.group);
});

await test('grassLook_uniform_vertex_only_cache_key_5_and_shader_gains', () => {
  const src = lawn(), m = B.grassMaterial(src);
  assert.equal(m.customProgramCacheKey(), 'yard-grass-tiles-5');
  assert.equal(m.userData.unlitHook.key(), 'yard-grass-tiles-5|matcap');
  assert.deepEqual(m.userData.grassUniforms.grassLook.value.toArray(), [1, 1, 1, 1]);

  const std = compile(m, 'standard');
  assert.equal(std.uniforms.grassLook, m.userData.grassUniforms.grassLook);
  assert.ok(std.vertexShader.includes('uniform vec4 grassLook;'), 'grassLook declared in vertex shader');
  assert.ok(!std.fragmentShader.includes('grassLook'), 'grassLook must NOT be declared in fragment shader');
  for (const comp of ['grassLook.x', 'grassLook.y', 'grassLook.z', 'grassLook.w']) {
    assert.ok(std.vertexShader.includes(comp), `vertex shader must use ${comp}`);
  }
  // Verify the wind-height formula directly from the compiled vertex shader: linear to 2x, gentler past 2x.
  const windExpr = std.vertexShader.match(/float grassWindHeight = ([^;]+);/);
  assert.ok(windExpr, 'vertex shader defines grassWindHeight');
  const windFn = new Function('grassLook', 'return ' + windExpr[1]);
  assert.equal(windFn({x: 1}), 1);
  assert.equal(windFn({x: 2}), 2);
  assert.ok(windFn({x: 3}) > 2 && windFn({x: 3}) < 3, `tall wind must not grow quadratically: ${windFn({x: 3})}`);
  assert.ok(windFn({x: .33}) < .5);
  // Verify variation scaling in fragment shader uses vGrassUv.w (no fragment uniform).
  assert.ok(std.fragmentShader.includes('vGrassUv.w'), 'fragment shader reads variation gain from vGrassUv.w');
  // Unlit/matcap variant also carries grassLook and bumped key.
  const root = new THREE.Group(), mesh = new THREE.Mesh(new THREE.BufferGeometry(), m);
  root.add(mesh);
  const unlit = createUnlit();
  unlit.apply(root);
  const matcap = compile(mesh.material, 'matcap');
  assert.equal(matcap.uniforms.grassLook, m.userData.grassUniforms.grassLook);
  assert.ok(!matcap.fragmentShader.includes('grassLook'));
  unlit.restore(); unlit.dispose();

  // applyYardLook updates grassLook without recompiling or rebuilding.
  L.applyYardLook(root, {site: {look: {lawn: {cut: .66, width_mm: 4.5, fuzz: 1, variation: 1.8}}}});
  const v = m.userData.grassUniforms.grassLook.value.toArray();
  assert.ok(Math.abs(v[0] - 2) < 1e-6 && Math.abs(v[1] - F.widthGain(S.grassSpecies(), 4.5)) < 1e-6 && Math.abs(v[2] - 2) < 1e-6 && Math.abs(v[3] - 1.8) < 1e-6, String(v));
  L.applyYardLook(root, {site: {}});
  assert.deepEqual(m.userData.grassUniforms.grassLook.value.toArray(), L.lawnLookVector({}));
  m.dispose(); src.dispose();
});

await test('tint_applies_on_cpu_without_mutating_source_and_works_on_low_tier_terrain', async () => {
  const src = new THREE.MeshStandardMaterial({color: '#356b26'});
  const origHex = src.color.getHexString();
  const m = B.grassMaterial(src);
  const mesh = new THREE.Mesh(new THREE.BufferGeometry(), m);
  const root = new THREE.Group(); root.add(mesh);

  // Untinted: shares source.color reference (keeps existing contract).
  assert.equal(m.userData.grassUniforms.grassTint.value, src.color);

  // Tinted: grassTint changes, source.color is NEVER mutated.
  L.applyYardLook(root, {site: {look: {lawn: {tint: '#cc8822', tint_amount: .6}}}});
  assert.equal(src.color.getHexString(), origHex, 'source lawn material must never be mutated');
  assert.notEqual(m.userData.grassUniforms.grassTint.value, src.color);
  const expected = new THREE.Color('#356b26').lerp(new THREE.Color('#cc8822'), .6);
  assert.ok(Math.abs(m.userData.grassUniforms.grassTint.value.r - expected.r) < 1e-5);
  assert.ok(Math.abs(m.userData.grassUniforms.grassTint.value.g - expected.g) < 1e-5);
  assert.ok(Math.abs(m.userData.grassUniforms.grassTint.value.b - expected.b) < 1e-5);

  // Repeated preview calls never compound the lerp.
  L.applyYardLook(root, {site: {look: {lawn: {tint: '#cc8822', tint_amount: .6}}}});
  assert.ok(Math.abs(m.userData.grassUniforms.grassTint.value.r - expected.r) < 1e-5);

  // Source base color update while tinted recomputes cleanly without mutating source.
  src.color.set('#224411'); src.dispatchEvent({type: 'materialparamschange'});
  const expectedUpdated = new THREE.Color('#224411').lerp(new THREE.Color('#cc8822'), .6);
  assert.equal(src.color.getHexString(), '224411');
  assert.ok(Math.abs(m.userData.grassUniforms.grassTint.value.r - expectedUpdated.r) < 1e-5);

  // Reset restores exact source.color reference.
  L.applyYardLook(root, {site: {}});
  assert.equal(m.userData.grassUniforms.grassTint.value, src.color);
  m.dispose(); src.dispose();

  // Low tier flat terrain lawn (seasonLawn) tints and resets cleanly with no double-tint.
  const yLow = await Y.buildYard(make(), kit(), 'low');
  const terrainMats = [];
  yLow.group.traverse(o => { if (o.isMesh && o.material?.userData?.seasonLawn) terrainMats.push(o.material); });
  assert.ok(terrainMats.length > 0, 'low tier must have seasonLawn terrain materials');
  const baseColors = terrainMats.map(tm => tm.color.clone());
  L.applyYardLook(yLow.group, {site: {look: {lawn: {tint: '#cc8822', tint_amount: .6}}}});
  terrainMats.forEach((tm, idx) => {
    const want = baseColors[idx].clone().lerp(new THREE.Color('#cc8822'), .6);
    assert.ok(Math.abs(tm.color.r - want.r) < 1e-5 && Math.abs(tm.color.g - want.g) < 1e-5 && Math.abs(tm.color.b - want.b) < 1e-5);
  });
  // Calling twice must not compound.
  L.applyYardLook(yLow.group, {site: {look: {lawn: {tint: '#cc8822', tint_amount: .6}}}});
  terrainMats.forEach((tm, idx) => {
    const want = baseColors[idx].clone().lerp(new THREE.Color('#cc8822'), .6);
    assert.ok(Math.abs(tm.color.r - want.r) < 1e-5);
  });
  L.applyYardLook(yLow.group, {site: {}});
  terrainMats.forEach((tm, idx) => {
    assert.ok(tm.color.equals(baseColors[idx]), 'low tier terrain restores base color on reset');
  });
  disposeObject(yLow.group);
});

await test('budget_hook_reports_limited_and_view_grassDensityBudget_matches', async () => {
  const k = kit();
  const small = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 30, 30)}};
  const huge = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 400, 400)}};
  const fSmall = B.buildGrass(small, k, 'high', lawn());
  const fHuge = B.buildGrass(huge, k, 'medium', lawn());
  const fLow = B.buildGrass(huge, k, 'low', lawn());
  assert.equal(fSmall.limited, false, 'small high-tier lawn is not budget-limited');
  assert.equal(fHuge.limited, true, 'huge medium-tier lawn is budget-limited');
  assert.equal(fLow.limited, false, 'low tier has no blades so not density-budget-limited');
  release(fSmall); release(fHuge); release(fLow);

  location.search = '?test=1';
  const vSmall = await mountTwin(new Element(), {plan: small, kit: kit(), tier: 'high', bake: false});
  try { assert.equal(vSmall.grassDensityBudget(), null); } finally { vSmall.dispose(); }
  const vHuge = await mountTwin(new Element(), {plan: huge, kit: kit(), tier: 'medium', bake: false});
  try { assert.deepEqual(vHuge.grassDensityBudget(), {limited: true, tier: 'medium'}); } finally { vHuge.dispose(); }
  const vLow = await mountTwin(new Element(), {plan: huge, kit: kit(), tier: 'low', bake: false});
  try { assert.equal(vLow.grassDensityBudget(), null); } finally { vLow.dispose(); }
});

function rewriteAddXZ(code) {
  return code.split('\n').map(line => {
    const m = line.match(/^\s*transformed\.xz\s*\+=\s*vec2\(/);
    if (!m) return line;
    let i = m[0].length, depth = 1, comma = -1;
    for (; i < line.length && depth > 0; i++) {
      if (line[i] === '(') depth++;
      else if (line[i] === ')') depth--;
      else if (line[i] === ',' && depth === 1 && comma < 0) comma = i;
    }
    const a = line.slice(m[0].length, comma), b = line.slice(comma + 1, i - 1);
    const tail = line.slice(i).trim().replace(/;$/, '');
    return `{ const _a = (${a}), _b = (${b}); transformed.x += _a ${tail}; transformed.z += _b ${tail}; }`;
  }).join('\n');
}

function buildShaderDeformer(vertexShader) {
  const start = vertexShader.indexOf('float grassBladeA');
  const end = vertexShader.indexOf('vGrass =');
  assert.ok(start > 0 && end > start, 'vertex shader must contain grass deformation block');
  const block = rewriteAddXZ(vertexShader.slice(start, end)
    .replace(/^\s*\/\/.*$/gm, '')
    .replace(/\bfloat\s+/g, 'let ')
    .replace(/\bvec2\s+wind\s*=\s*grassWind\s*\*\s*([^;]+);/g,
      'let wind = [grassWind.x * ($1), grassWind.y * ($1)];')
    .replace(/transformed\.xz\s*\+=\s*vec2\(dot\(instanceMatrix\[0\]\.xz,\s*wind\),\s*dot\(instanceMatrix\[2\]\.xz,\s*wind\)\)\s*\/\s*max\(dot\(instanceMatrix\[0\]\.xz,\s*instanceMatrix\[0\]\.xz\),1e-6\);/g,
      '{ const _d = Math.max(m0x*m0x + m0z*m0z, 1e-6); transformed.x += (m0x*wind[0] + m0z*wind[1]) / _d; transformed.z += (m2x*wind[0] + m2z*wind[1]) / _d; }')
    .replace(/transformed\.xz\s*\*=\s*([^;]+);/g,
      '{ const _k = ($1); transformed.x *= _k; transformed.z *= _k; }')
    .replace(/transformed\s*\*=\s*([^;]+);/g,
      '{ const _k = ($1); transformed.x *= _k; transformed.y *= _k; transformed.z *= _k; }'));
  return new Function(
    'transformed', 'grassShape', 'grassSeed', 'grassJoint', 'grassKeep', 'grassScale',
    'grassLook', 'grassRoot', 'grassTime', 'grassWind', 'm0x', 'm0z', 'm2x', 'm2z', 'grassBladeRoot',
    `const floor = Math.floor, sin = Math.sin, cos = Math.cos, max = Math.max, min = Math.min;
     const mod = (a, b) => a - b * Math.floor(a / b);
     const fract = x => x - Math.floor(x);
     const mix = (a, b, t) => a + (b - a) * t;
     const inversesqrt = x => 1 / Math.sqrt(x);
     ${block}`
  );
}

await test('thin_width_keeps_each_blade_root_and_doubles_coverage',()=>{
 const f=B.buildGrass(make(),kit(),'medium',lawn()),g=f.tiles[0].geometry,deform=buildShaderDeformer(compile(f.tiles[0].material).vertexShader);
 const pos=g.attributes.position,shape=g.attributes.grassShape,roots=g.attributes.grassBladeRoot;
 for(let i=0;i<pos.count;i++)if(shape.getX(i)===0){
   for(const scale of [1,.5]){const sum=new THREE.Vector3();for(const j of [i,i+1]){
     const v=new THREE.Vector3().fromBufferAttribute(pos,j);
     deform(v,{x:shape.getX(j),y:shape.getY(j),z:shape.getZ(j),w:shape.getW(j)},.4,0,1,1,{x:1,y:scale,z:1,w:1},
       {x:0,y:0,z:0},0,{x:0,y:0},1,0,0,1,{x:roots.getX(j),y:roots.getY(j)});sum.add(v);
   }assert.ok(Math.abs(sum.x/2-roots.getX(i))<1e-7);assert.ok(Math.abs(sum.z/2-roots.getY(i))<1e-7);}i++;
 }
 L.applyYardLook(f.mesh,{site:{look:{lawn:{width_mm:1.5}}}});assert.equal(f.bladesPerClump,15);release(f);
});

await test('width_scales_only_the_ribbon_and_scale_one_keeps_legacy_vertices',()=>{
 const material=B.grassMaterial(lawn()),deform=buildShaderDeformer(compile(material).vertexShader);
 for(const sp of Object.values(S.GRASS_SPECIES)){
   const g=B.bladeGeometry(sp),p=g.attributes.position,sh=g.attributes.grassShape,roots=g.attributes.grassBladeRoot;
   for(let i=0;i<p.count;i++)for(const joint of [0,1])for(const scale of [.5,1,2]){
     const original=new THREE.Vector3().fromBufferAttribute(p,i),v=original.clone();
     const shape={x:sh.getX(i),y:sh.getY(i),z:sh.getZ(i),w:sh.getW(i)};
     const root={x:roots.getX(i),y:roots.getY(i)},lean=shape.w*shape.x*shape.x;
     deform(v,shape,.4,joint,1,1,{x:1,y:scale,z:1,w:1},
       {x:0,y:0,z:0},0,{x:0,y:0},1,0,0,1,root);
     const width=joint?Math.min(scale,1):scale;
     const centre={x:root.x+Math.sin(shape.z)*lean,z:root.y+Math.cos(shape.z)*lean};
     assert.ok(Math.abs(v.x-(centre.x+(original.x-centre.x)*width))<1e-7);
     assert.ok(Math.abs(v.z-(centre.z+(original.z-centre.z)*width))<1e-7);
     assert.equal(v.y,original.y);
     if(scale===1)assert.equal(v.distanceTo(original),0,'Scale 1 keeps every legacy vertex exactly');
   }
 }
 material.dispose();
});

await test('unlit_mode_applies_grassLook_and_tint_and_keeps_them_after_unlit_off', async () => {
  location.search = '?test=1';
  const p = make();
  const v = await mountTwin(new Element(), {plan: p, kit: kit(), tier: 'medium', bake: false});
  try {
    const yard = v.scene.getObjectByName('yard');
    const tile = yard.userData.grass.tiles[0];
    const bladeMat = tile.material;
    const origGrassTint = bladeMat.userData.grassUniforms.grassTint.value.clone();
    const terrainMeshes = [];
    yard.traverse(o => {
      if (o.isMesh && o.material?.userData?.seasonLawn && !o.material?.userData?.grassUniforms) {
        terrainMeshes.push({mesh: o, orig: o.material, base: o.material.color.clone()});
      }
    });
    assert.ok(terrainMeshes.length > 0, 'medium yard has supporting flat seasonLawn terrain');

    v.setUnlit(true);
    v.render();
    assert.ok(tile.material.isMeshMatcapMaterial, 'unlit matcap is active on grass tile');
    assert.ok(terrainMeshes.every(({mesh}) => mesh.material.isMeshMatcapMaterial), 'unlit matcap is active on terrain');

    v.previewYardLook({...p, site: {...p.site, look: {lawn: {cut: 1, tint: '#cc8822', tint_amount: .6}}}});
    assert.ok(tile.material.isMeshMatcapMaterial, 'unlit stays active after preview');
    const wantCut = 1 / L.YARD_LOOK_FIELDS.lawn.cut.default;
    assert.ok(Math.abs(bladeMat.userData.grassUniforms.grassLook.value.x - wantCut) < 1e-5,
      `grassLook.x while Unlit on: got ${bladeMat.userData.grassUniforms.grassLook.value.x}, want ${wantCut}`);
    const wantBladeTint = origGrassTint.clone().lerp(new THREE.Color('#cc8822'), .6);
    const gotBladeTint = bladeMat.userData.grassUniforms.grassTint.value;
    assert.ok(Math.abs(gotBladeTint.r - wantBladeTint.r) < 1e-5
      && Math.abs(gotBladeTint.g - wantBladeTint.g) < 1e-5
      && Math.abs(gotBladeTint.b - wantBladeTint.b) < 1e-5,
      `blade tint while Unlit on: got #${gotBladeTint.getHexString()}, want #${wantBladeTint.getHexString()}`);
    for (const {mesh, orig, base} of terrainMeshes) {
      const wantTerrain = base.clone().lerp(new THREE.Color('#cc8822'), .6);
      assert.ok(Math.abs(orig.color.r - wantTerrain.r) < 1e-5 && Math.abs(mesh.material.color.r - wantTerrain.r) < 1e-5,
        `terrain tint while Unlit on: orig=#${orig.color.getHexString()} matcap=#${mesh.material.color.getHexString()} want=#${wantTerrain.getHexString()}`);
    }

    v.setUnlit(false);
    v.render();
    assert.equal(tile.material, bladeMat, 'original blade material restored when Unlit turns off');
    assert.ok(Math.abs(bladeMat.userData.grassUniforms.grassLook.value.x - wantCut) < 1e-5,
      'grassLook.x persists after Unlit off');
    assert.ok(Math.abs(bladeMat.userData.grassUniforms.grassTint.value.r - wantBladeTint.r) < 1e-5,
      'blade tint persists after Unlit off');
    for (const {orig, base} of terrainMeshes) {
      const wantTerrain = base.clone().lerp(new THREE.Color('#cc8822'), .6);
      assert.ok(Math.abs(orig.color.r - wantTerrain.r) < 1e-5, 'terrain tint persists after Unlit off');
    }
  } finally {
    v.dispose();
  }
});

await test('distance_lod_uses_todays_footprint_box_not_the_wide_culling_bounds', () => {
  const big = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 500, 500)}};
  const f = B.buildGrass(big, kit(), 'medium', lawn());
  const camera = {getWorldPosition: v => v.set(250, 6, -40)};
  const p = {x: 250, y: 6, z: -40};
  const checkLod = (expectWider) => {
    f.update(1, null, 0, camera);
    for (const tile of f.tiles) {
      const lod = tile.userData.lodBox, box = tile.boundingBox;
      assert.ok(lod && box.containsBox(lod), 'LOD box sits inside the culling box');
      if (expectWider) {
        assert.equal(+(box.min.x - lod.min.x).toFixed(6) < 0, true, 'culling box is wider than the LOD box under max look');
      } else {
        assert.ok(box.equals(lod), 'at no look, culling box matches today footprint box exactly');
      }
      const world = lod.clone().applyMatrix4(tile.matrixWorld);
      const dx = Math.max(world.min.x - p.x, 0, p.x - world.max.x), dy = Math.max(world.min.y - p.y, 0, p.y - world.max.y);
      const dz = Math.max(world.min.z - p.z, 0, p.z - world.max.z);
      assert.equal(tile.count, B.grassCountForDistance(tile.userData.grassSeeds, Math.hypot(dx, dy, dz)));
    }
  };
  checkLod(false);
  L.applyYardLook(f.mesh, {site: {look: {lawn: {cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}});
  checkLod(true);
  release(f);
});

await test('tile_bounds_and_spheres_cover_max_look_far_widen_and_wind_without_rebuild', () => {
  const big = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 500, 500)}};
  const f = B.buildGrass(big, kit(), 'medium', lawn());
  const std = compile(f.tiles[0].material, 'standard');
  const deform = buildShaderDeformer(std.vertexShader);

  // At no look, every tile's boundingBox and boundingSphere match today's exact bounds (2.2 pad, +0.7 top).
  const todayBox = new THREE.Box3(), todaySphere = new THREE.Sphere();
  for (const tile of f.tiles) {
    const arr = tile.instanceMatrix.array;
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity;
    for (let i = 0; i < tile.instanceMatrix.count; i++) {
      const off = i * 16;
      const x = arr[off + 12], y = arr[off + 13], z = arr[off + 14];
      if (x < x0) x0 = x; if (x > x1) x1 = x;
      if (y < y0) y0 = y; if (y > y1) y1 = y;
      if (z < z0) z0 = z; if (z > z1) z1 = z;
    }
    todayBox.min.set(x0 - 2.2, y0 - .1, z0 - 2.2);
    todayBox.max.set(x1 + 2.2, y1 + .7, z1 + 2.2);
    todayBox.getBoundingSphere(todaySphere);
    assert.ok(tile.boundingBox.equals(todayBox), 'no-look boundingBox equals today (2.2 pad, +0.7 top) exactly');
    assert.ok(tile.boundingSphere.equals(todaySphere), 'no-look boundingSphere equals today sphere exactly');
  }

  const initialBoxes = f.tiles.map(t => t.boundingBox.clone());
  const initialSpheres = f.tiles.map(t => t.boundingSphere.clone());
  const initialBoxRefs = f.tiles.map(t => t.boundingBox);
  const initialSphereRefs = f.tiles.map(t => t.boundingSphere);
  const initialMats = f.tiles.map(t => t.material);
  const initialMatrices = f.tiles.map(t => t.instanceMatrix);
  const initialColors = f.tiles.map(t => t.instanceColor);
  const initialProgramKey = f.tiles[0].material.customProgramCacheKey();

  // Applying max look updates bounds in place without rebuilding geometry, matrices, or programs.
  L.applyYardLook(f.mesh, {site: {look: {lawn: {cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}});
  f.tiles.forEach((t, i) => {
    assert.equal(t.geometry.userData.grassGeometry.blades, S.coverageBlades(S.grassSpecies(), F.widthGain(S.grassSpecies(), 12)));
    assert.equal(t.material, initialMats[i], 'material must not rebuild on look change');
    assert.equal(t.material.customProgramCacheKey(), initialProgramKey, 'program key must not change on look change');
    assert.equal(t.instanceMatrix, initialMatrices[i], 'instanceMatrix must not rebuild on look change');
    assert.equal(t.instanceColor, initialColors[i], 'instanceColor must not rebuild on look change');
    assert.equal(t.boundingBox, initialBoxRefs[i], 'boundingBox updates in place');
    assert.equal(t.boundingSphere, initialSphereRefs[i], 'boundingSphere updates in place');
    assert.ok(t.boundingBox.containsBox(initialBoxes[i]) && !t.boundingBox.equals(initialBoxes[i]),
      'max look expands boundingBox past today bounds');
  });
  L.applyYardLook(f.mesh, {site: {}});
  f.tiles.forEach((t, i) => {
    assert.equal(t.geometry, B.bladeGeometry(S.grassSpecies(), 15), 'reset restores default-width geometry');
    assert.ok(t.boundingBox.equals(initialBoxes[i]), 'default species reset restores exact today boundingBox');
    assert.ok(t.boundingSphere.equals(initialSpheres[i]), 'default species reset restores exact today boundingSphere');
  });

  const windCases = [{x: 0, y: 0}, {x: 1, y: 0}, {x: -1, y: 0}, {x: 0, y: 1}, {x: 0, y: -1}];
  const m = new THREE.Matrix4(), v = new THREE.Vector3(), shape = {x: 0, y: 0, z: 0, w: 0}, root = {x: 0, y: 0, z: 0}, bladeRoot = {x: 0, y: 0};
  for (const type of Object.keys(S.GRASS_SPECIES)) {
    L.applyYardLook(f.mesh, {site: {look: {lawn: {type, cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}});
    f.tiles.forEach((tile,i)=>{
      assert.equal(tile.instanceMatrix,initialMatrices[i],`${type}: matrices retained on species swap`);
      assert.equal(tile.boundingBox,initialBoxRefs[i],`${type}: box updated in place`);
      assert.equal(tile.boundingSphere,initialSphereRefs[i],`${type}: sphere updated in place`);
    });
    const grassLook = f.tiles[0].material.userData.grassUniforms.grassLook.value;
    const posAttr = f.tiles[0].geometry.attributes.position;
    const shapeAttr = f.tiles[0].geometry.attributes.grassShape;
    const bladeRootAttr = f.tiles[0].geometry.attributes.grassBladeRoot;
    let outsideBox = 0, outsideSphere = 0, maxBoxOver = 0, maxSphereOver = 0;
    for (const tile of f.tiles) {
      const arr = tile.instanceMatrix.array, box = tile.boundingBox, sph = tile.boundingSphere;
      for (let i = 0; i < tile.instanceMatrix.count; i++) {
        const off = i * 16;
        const seed = tile.instanceColor.getY(i);
        const joint = 1 - tile.instanceColor.getZ(i);
        root.x = arr[off + 12]; root.y = arr[off + 13]; root.z = arr[off + 14];
        const m0x = arr[off], m0z = arr[off + 2], m2x = arr[off + 8], m2z = arr[off + 10];
        m.fromArray(arr, off);
        for (const wind of windCases) {
          for (let j = 0; j < posAttr.count; j++) {
            v.fromBufferAttribute(posAttr, j);
            shape.x = shapeAttr.getX(j); shape.y = shapeAttr.getY(j); shape.z = shapeAttr.getZ(j); shape.w = shapeAttr.getW(j);
            bladeRoot.x = bladeRootAttr.getX(j); bladeRoot.y = bladeRootAttr.getY(j);
            deform(v, shape, seed, joint, B.GRASS_FAR_KEEP, 1.0, grassLook, root, 0, wind, m0x, m0z, m2x, m2z, bladeRoot);
            v.applyMatrix4(m);
            if (!box.containsPoint(v)) {
              outsideBox++;
              const dx = Math.max(box.min.x - v.x, 0, v.x - box.max.x);
              const dy = Math.max(box.min.y - v.y, 0, v.y - box.max.y);
              const dz = Math.max(box.min.z - v.z, 0, v.z - box.max.z);
              maxBoxOver = Math.max(maxBoxOver, Math.hypot(dx, dy, dz));
            }
            if (!sph.containsPoint(v)) {
              outsideSphere++;
              maxSphereOver = Math.max(maxSphereOver, v.distanceTo(sph.center) - sph.radius);
            }
          }
        }
      }
    }
    assert.equal(outsideBox, 0, `${type}: ${outsideBox} vertices outside tile boundingBox (max overshoot ${maxBoxOver.toFixed(3)} ft)`);
    assert.equal(outsideSphere, 0, `${type}: ${outsideSphere} vertices outside tile boundingSphere (max overshoot ${maxSphereOver.toFixed(3)} ft)`);
  }
  L.applyYardLook(f.mesh, {site: {look: {lawn: {cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}});

  // Moving back to no look restores today's exact bounds without rebuilding.
  L.applyYardLook(f.mesh, {site: {}});
  f.tiles.forEach((t, i) => {
    assert.equal(t.geometry, B.bladeGeometry(S.grassSpecies(), 15), 'reset restores default-width geometry');
    assert.equal(t.instanceMatrix, initialMatrices[i], 'instanceMatrix stays unchanged on reset');
    assert.ok(t.boundingBox.equals(initialBoxes[i]), 'moving back to no look restores exact today boundingBox');
    assert.ok(t.boundingSphere.equals(initialSpheres[i]), 'moving back to no look restores exact today boundingSphere');
  });

  // A direct build budgets for the new clump cost, so its grid can differ from
  // the preview grid. Its bounds must equal a reset/re-preview on that same grid.
  const fBuiltMax = B.buildGrass({...big, site: {...big.site, look: {lawn: {cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}}, kit(), 'medium', lawn());
  const maxBoxes = fBuiltMax.tiles.map(t => t.boundingBox.clone());
  L.applyYardLook(fBuiltMax.mesh, {site: {}});
  L.applyYardLook(fBuiltMax.mesh, {site: {look: {lawn: {cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}});
  fBuiltMax.tiles.forEach((t, i) => {
    assert.ok(t.boundingBox.equals(maxBoxes[i]), 'buildGrass fits bounds to the plan look at build time');
  });
  release(fBuiltMax);
  release(f);
});

await test('flat_lawn_tint_survives_materialparamschange_resets_to_new_base_and_disposes_listeners', async () => {
  location.search = '?test=1';
  const p = make();
  const v = await mountTwin(new Element(), {plan: p, kit: kit(), tier: 'low', bake: false});
  const terrainMats = [];
  try {
    const yard = v.scene.getObjectByName('yard');
    const seen = new Set();
    yard.traverse(o => {
      if (o.isMesh && o.material?.userData?.seasonLawn && !seen.has(o.material)) {
        seen.add(o.material);
        terrainMats.push(o.material);
      }
    });
    assert.ok(terrainMats.length > 0, 'low tier must have flat seasonLawn material');
    v.previewYardLook({...p, site: {...p.site, look: {lawn: {tint: '#cc8822', tint_amount: .6}}}});
    for (const tm of terrainMats) {
      tm.color.set('#224411');
      tm.dispatchEvent({type: 'materialparamschange'});
      assert.equal(tm.color.getHexString(), 'a3731c',
        `flat lawn should recompute tint on materialparamschange: got #${tm.color.getHexString()}`);
      // A second materialparamschange (e.g. another texture map arriving) must not compound.
      tm.dispatchEvent({type: 'materialparamschange'});
      assert.equal(tm.color.getHexString(), 'a3731c', 'repeated materialparamschange must not compound tint');
    }
    // Resetting look restores the NEW base color (#224411), not the old pre-refresh base.
    v.previewYardLook(p);
    for (const tm of terrainMats) {
      assert.equal(tm.color.getHexString(), '224411',
        `reset should restore new base #224411, got #${tm.color.getHexString()}`);
    }
    // Re-apply tint before dispose to verify dispose cleans up listeners.
    v.previewYardLook({...p, site: {...p.site, look: {lawn: {tint: '#cc8822', tint_amount: .6}}}});
    for (const tm of terrainMats) assert.equal(tm.color.getHexString(), 'a3731c');
  } finally {
    v.dispose();
  }
  for (const tm of terrainMats) {
    tm.color.set('#113355');
    tm.dispatchEvent({type: 'materialparamschange'});
    assert.equal(tm.color.getHexString(), '113355', 'disposed flat lawn must not keep materialparamschange listener');
  }
});

await test('flat_lawn_tint_survives_real_refreshMaterials_colour_only_then_map_attach_and_reset', async () => {
  const origLoad = THREE.TextureLoader.prototype.load;
  THREE.TextureLoader.prototype.load = function(url, done) {
    const t = new THREE.Texture({width: 32, height: 32, url});
    t.name = url;
    queueMicrotask(() => done(t));
    return t;
  };
  try {
    for (const editor of [false, true]) {
      for (const tier of ['low', 'medium']) {
        const mode = editor ? 'editor' : 'viewer';
        location.search = '?test=1';
        const host = new Element();
        if (editor) {
          const shell = new Element();
          shell.className = 'editor-shell';
          shell.append(host);
        }
        const id = `material-lawn-colour-only-${mode}-${tier}`;
        const k = kit();
        k.materials.lawn = {id};
        k.manifest = {
          ...(k.manifest || {}),
          [id]: {
            kind: 'material',
            household: true,
            revision: 1,
            maps: {},
            params: {grass: true, tint: '#58783b'},
          },
        };
        const savedPlan = make({lawn: {tint: '#cc8822', tint_amount: .6}});
        const v = await mountTwin(host, {plan: savedPlan, kit: k, tier, bake: false});
        try {
          const yard = v.scene.getObjectByName('yard');
          const flatMats = [];
          const seen = new Set();
          yard.traverse(o => {
            if (o.isMesh && o.material?.userData?.seasonLawn && !o.material?.userData?.grassUniforms && !seen.has(o.material)) {
              seen.add(o.material);
              flatMats.push(o.material);
            }
          });
          assert.ok(flatMats.length >= 2, `${mode}/${tier}: expected outer and terrain flat lawn materials, got ${flatMats.length}`);
          const bladeMat = tier === 'medium' ? yard.userData.grass?.tiles?.[0]?.material : null;
          if (tier === 'medium') assert.ok(bladeMat, `${mode}/${tier}: medium tier has blade material`);

          const wantInitial = new THREE.Color('#58783b').lerp(new THREE.Color('#cc8822'), .6).getHexString();
          for (const tm of flatMats) {
            assert.equal(tm.color.getHexString(), wantInitial,
              `${mode}/${tier}: initial saved tint should apply on mount`);
          }

          // Real colour-only catalogue update: NO manual materialparamschange dispatch.
          k.manifest[id] = {
            ...k.manifest[id],
            revision: 2,
            maps: {},
            params: {...k.manifest[id].params, tint: '#224411'},
          };
          await v.refreshMaterials([id]);
          for (const tm of flatMats) {
            assert.equal(tm.color.getHexString(), 'a3731c',
              `${mode}/${tier}: colour-only refreshMaterials must keep tint (#a3731c), got #${tm.color.getHexString()}`);
          }
          if (bladeMat) {
            assert.equal(bladeMat.userData.grassUniforms.grassTint.value.getHexString(), 'a3731c',
              `${mode}/${tier}: blade tint must follow colour-only refreshMaterials`);
          }

          // Subsequent map attach (both direct event and real base_color map load) must not compound tint.
          k.manifest[id] = {
            ...k.manifest[id],
            revision: 3,
            maps: {base_color: `materials/${id}/maps/base.jpg`},
            params: {...k.manifest[id].params, tint: '#224411'},
          };
          await v.refreshMaterials([id]);
          for (const tm of flatMats) {
            assert.ok(tm.map, `${mode}/${tier}: base_color map attached`);
            assert.equal(tm.color.getHexString(), 'a3731c',
              `${mode}/${tier}: map attach must not compound tint (#a3731c), got #${tm.color.getHexString()}`);
          }
          if (bladeMat) {
            assert.equal(bladeMat.userData.grassUniforms.grassHasMap.value, 1);
            assert.equal(bladeMat.userData.grassUniforms.grassTint.value.getHexString(), 'a3731c',
              `${mode}/${tier}: blade tint must not compound on map attach`);
          }

          // Resetting lawn look restores the updated base (#224411), not the old base.
          v.previewYardLook(make());
          for (const tm of flatMats) {
            assert.equal(tm.color.getHexString(), '224411',
              `${mode}/${tier}: reset must restore new base (#224411), got #${tm.color.getHexString()}`);
          }
          if (bladeMat) {
            assert.equal(bladeMat.userData.grassUniforms.grassTint.value.getHexString(), '224411',
              `${mode}/${tier}: blade reset must restore new base (#224411)`);
          }
        } finally {
          v.dispose();
        }
      }
    }
  } finally {
    THREE.TextureLoader.prototype.load = origLoad;
  }
});


await test('log_card_round_trip_typed_values_default_width_and_undo_boundary', async () => {
  const {yardLookCard} = await import(file('static/twin/editor/yard_look_cards.js'));
  const {applyLocal} = await import(file('static/twin/editor/local_ops.js'));
  let plan = {buildings: [], site: {}}, owner;
  const host = new Element(), sent = [], previews = [];
  const section = yardLookCard(host, 'lawn', {getPlan: () => plan, getSlotColor: () => '#58783b',
    canEdit: () => true, getTier: () => 'high', ownSlot: o => owner = o,
    previewYardLook: p => previews.push(p), op: async o => {sent.push(o); plan = applyLocal(plan, o).plan;}});
  try {
    const control = key => section.querySelector(`[name="lawn_${key}"]`);
    const width = control('width_mm'), density = control('blades_per_sqft');
    const typed = key => section.querySelector(`[name="lawn_${key}_number"]`);
    const label = key => textOf(control(key).parentElement.querySelector('output'));
    assert.equal(width.type, 'range'); assert.equal(width.min, 0); assert.equal(width.max, 1);
    assert.equal(label('width_mm'), 'Type default (3.0 mm)'); assert.equal(label('blades_per_sqft'), '600');
    assert.equal(width.getAttribute('aria-valuetext'), 'Type default (3.0 mm)');
    assert.equal(density.getAttribute('aria-valuetext'), '600');
    for (const [key, value] of [['width_mm', .5], ['width_mm', 12], ['width_mm', 2.3], ['blades_per_sqft', 25], ['blades_per_sqft', 5000], ['blades_per_sqft', 731]]) {
      const spec = L.YARD_LOOK_FIELDS.lawn[key], slider = control(key);
      slider.value = String(F.toSlider(value, spec.min, spec.max));
      await fire(slider, 'input');
      assert.equal(sent.length, 0, 'input events preview without creating undo steps');
      if (key === 'width_mm') assert.equal(previews.at(-1).site.look.lawn[key], value);
      assert.equal(typed(key).value, String(value));
    }
    await fire(density, 'change'); assert.equal(sent.length, 1); assert.equal(plan.site.look.lawn.blades_per_sqft, 731);
    width.value = String(F.toSlider(2.3, .5, 12)); await fire(width, 'input');
    await fire(width, 'change'); assert.equal(sent.length, 2); assert.equal(plan.site.look.lawn.width_mm, 2.3);
    assert.equal(typed('width_mm').value, '2.3');
    const number = typed('width_mm'); assert.equal(number.step, 'any'); number.focus();
    number.value = '2.345'; await fire(number, 'input'); await fire(number, 'change');
    assert.equal(plan.site.look.lawn.width_mm, 2.345); assert.equal(label('width_mm'), '2.3 mm');
    assert.ok(Math.abs(Number(width.value) - F.toSlider(2.345, .5, 12)) < 1e-12);
    for (const bad of ['', '0.1', '13', 'NaN']) {number.value = bad; await fire(number, 'input'); await fire(number, 'change');}
    assert.equal(sent.length, 3, 'invalid typed values never save');
    const type = text => section.querySelectorAll('button').find(n => textOf(n) === text);
    await click(type('Fine fescue')); assert.equal(plan.site.look.lawn.width_mm, 2.345);
    await click(type('Use type default')); assert.ok(!('width_mm' in plan.site.look.lawn));
    assert.equal(label('width_mm'), 'Type default (1.0 mm)');
    await click(type('St. Augustine')); assert.equal(label('width_mm'), 'Type default (9.0 mm)');
    typed('width_mm').value = '6.789'; await fire(typed('width_mm'), 'input');
    await fire(typed('width_mm'), 'keydown', {key: 'Escape'});
    assert.equal(label('width_mm'), 'Type default (9.0 mm)');
    assert.ok(!('width_mm' in previews.at(-1).site.look.lawn));
  } finally {owner.dispose();}
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code or 0)
