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
  const old=a.tiles[0].geometry, oldBase=old.userData.grassBaseGeometry, blocks=a.levels.map(t=>t.geometry.attributes.grassBlock);
  const key=a.tiles[0].material.customProgramCacheKey();let disposed=0;oldBase.addEventListener('dispose',()=>disposed++);
  L.applyYardLook(a.mesh,{site:{look:{lawn:{type:'zoysia',width_mm:1.5}}}});
  assert.equal(disposed,0);
  a.levels.forEach((t,i)=>{assert.notEqual(t.geometry,old);assert.equal(t.geometry.attributes.grassBlock,blocks[i]);});
  assert.equal(a.bladesPerClump,24);assert.equal(a.trianglesPerClump,72);
  assert.deepEqual(a.tiles[0].material.userData.grassUniforms.grassSpecies.value.toArray(),S.grassSpecies('zoysia').colour);
  assert.equal(a.tiles[0].material.customProgramCacheKey(),key);
  const shader=compile(a.tiles[0].material);assert.match(shader.vertexShader,/attribute vec4 grassShape/);
  assert.ok(!shader.vertexShader.includes('5.0'));assert.match(shader.fragmentShader,/lawn \*= grassSpecies/);
  L.applyYardLook(b.mesh,{site:{look:{lawn:{type:'fine_fescue'}}}});assert.equal(disposed,1);
  release(a);release(b);
});
await test('clump_size_adapts_cell0_without_tier_cap_and_keys_track_only_nondefault_cost', () => {
  const p={buildings:[],site:{lot:square(0,0,500)}},q={...p,site:{...p.site,look:{lawn:{type:'zoysia',width_mm:1.5}}}};
  const a=B.buildGrass(p,kit(),'medium',lawn()),b=B.buildGrass(q,kit(),'medium',lawn());
  assert.equal(b.limited,false);assert.ok(b.layout.cell0>a.layout.cell0,'larger clump keeps same blades/sqft with wider cell0');
  assert.notEqual(Y.yardPartKeys(p,kit(),'medium').grass,Y.yardPartKeys(q,kit(),'medium').grass);
  assert.equal(Y.yardPartKeys(p,kit(),'medium').grass,Y.yardPartKeys({...p,site:{...p.site,look:{lawn:{type:'centipede'}}}},kit(),'medium').grass);
  release(a);release(b);
});
await test('mounted_stats_count_placed_and_drawn_and_hide_on_low', async () => {
  location.search='?test=1';const v=await mountTwin(new Element(),{plan:make(),kit:kit(),tier:'medium',bake:false});
  try{const f=v.scene.getObjectByName('yard').userData.grass;for(const t of f.tiles)t.count=Math.min(3*256,t.count);
    const drawn=f.tiles.reduce((n,t)=>n+t.count,0);
    assert.deepEqual(v.grassStats(),{placed:f.placedClumps()*15,drawnNow:drawn*15,triangles:drawn*45,limited:false,tier:'medium'});
    v.previewYardLook({...make(),site:{...make().site,look:{lawn:{type:'zoysia'}}}});
    assert.equal(v.grassStats().placed,f.placedClumps()*24);
  }finally{v.dispose();}
  const low=await mountTwin(new Element(),{plan:make(),kit:kit(),tier:'low',bake:false});
  try{assert.equal(low.grassStats(),null);}finally{low.dispose();}
});

await test('stats_exclude_fringe_and_follow_geometry_in_unlit',async()=>{
 location.search='?test=1';const p=make();p.site.edges=[{points:[[1,1],[10,1]]}];
 const v=await mountTwin(new Element(),{plan:p,kit:kit(),tier:'high',bake:false});
 try{const f=v.scene.getObjectByName('yard').userData.grass,drawn=f.tiles.reduce((n,t)=>n+t.count,0);
   assert.ok(f.instances>drawn,'legacy info includes fringe');assert.equal(v.grassStats().placed,f.placedClumps()*15);
   v.setUnlit(true);v.previewYardLook({...p,site:{...p.site,look:{lawn:{type:'fine_fescue',width_mm:.5}}}});
   assert.equal(v.grassStats().placed,f.placedClumps()*36);assert.equal(f.trianglesPerClump,36);
 }finally{v.dispose();}
});

await test('no_look_and_default_look_match_today_raster_and_part_key_exactly', () => {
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
  assert.equal(fDefault.salt, fPlain.salt);
  assert.deepEqual(fDefault.layout, fPlain.layout);
  assert.deepEqual(fDefault.raster.data, fPlain.raster.data);
  assert.equal(fDefault.levels.length, fPlain.levels.length);
  for (let t = 0; t < fPlain.levels.length; t++) {
    assert.deepEqual(fDefault.levels[t].geometry.attributes.grassBlock.array, fPlain.levels[t].geometry.attributes.grassBlock.array);
  }
  release(fPlain); release(fDefault);
});

await test('seed_changes_salt_and_scatter_positions_at_same_layout', () => {
  const k = kit();
  const p0 = make({lawn: {seed: 0}}), p42 = make({lawn: {seed: 42}});
  const f0 = B.buildGrass(p0, k, 'medium', lawn());
  const f42 = B.buildGrass(p42, k, 'medium', lawn());
  assert.notEqual(f42.salt, f0.salt, 'seed 42 changes uint32 salt');
  assert.deepEqual(f42.layout, f0.layout, 'seed keeps identical lattice layout');
  let moved = 0;
  for (let ix = 0; ix < 20; ix++) for (let iy = 0; iy < 20; iy++) {
    const [x0, y0] = F.cellRoot(f0.layout, ix, iy, f0.salt);
    const [x42, y42] = F.cellRoot(f42.layout, ix, iy, f42.salt);
    if (Math.hypot(x42 - x0, y42 - y0) > 1e-4) moved++;
  }
  assert.ok(moved > 390, `seed 42 should move scatter roots (moved=${moved}/400)`);
  release(f0); release(f42);
});

await test('density_scales_cell0_and_camera_blocks_without_capping_near', () => {
  const k = kit();
  const full = B.buildGrass(make(), k, 'high', lawn());
  const half = B.buildGrass(make({lawn: {blades_per_sqft: 300}}), k, 'high', lawn());
  const quarter = B.buildGrass(make({lawn: {blades_per_sqft: 150}}), k, 'high', lawn());
  assert.ok(Math.abs(half.layout.cell0 / full.layout.cell0 - Math.SQRT2) < 1e-9);
  assert.ok(Math.abs(quarter.layout.cell0 / full.layout.cell0 - 2) < 1e-9);
  assert.equal(half.draws, half.levels.length);
  assert.equal(half.limited, false);
  const FT = .3048;
  half.mesh.scale.setScalar(FT); half.mesh.updateMatrixWorld(true);
  full.mesh.scale.setScalar(FT); full.mesh.updateMatrixWorld(true);
  const camera = new THREE.PerspectiveCamera(50, 16 / 9, .1, 500);
  camera.position.set(40 * FT, 15 * FT, -35 * FT);
  camera.lookAt(40 * FT, 0, -35 * FT);
  camera.updateMatrixWorld(true);
  full.update(5, null, 180, camera);
  half.update(5, null, 180, camera);
  const fullDrawn = full.levels.reduce((n, t) => n + t.count, 0);
  const halfDrawn = half.levels.reduce((n, t) => n + t.count, 0);
  assert.ok(halfDrawn < fullDrawn * .7, `half density draws fewer blocks (half=${halfDrawn}, full=${fullDrawn})`);
  release(full); release(half); release(quarter);
});

await test('seed_and_density_are_uniforms_and_reuse_all_yard_parts', async () => {
  const k = kit(), basePlan = make();
  const baseKeys = Y.yardPartKeys(basePlan, k, 'medium');
  const seedKeys = Y.yardPartKeys(make({lawn: {seed: 9}}), k, 'medium');
  const densKeys = Y.yardPartKeys(make({lawn: {blades_per_sqft: 360}}), k, 'medium');
  for (const part of Y.YARD_PARTS) {
    assert.equal(seedKeys[part], baseKeys[part], `seed must not invalidate ${part}`);
    assert.equal(densKeys[part], baseKeys[part], `density must not invalidate ${part}`);
  }
  const y0 = await Y.buildYard(basePlan, k, 'medium');
  const y1 = await Y.buildYard(make({lawn: {seed: 9, blades_per_sqft: 360}}), k, 'medium', {previous: y0.group});
  assert.deepEqual(y1.group.userData.yardRebuiltParts, []);
  const y2 = await Y.buildYard(make({lawn: {seed: 9, cut: .9, tint: '#886622', tint_amount: .5}}), k, 'medium', {previous: y1.group});
  assert.deepEqual(y2.group.userData.yardRebuiltParts, []);
  disposeObject(y0.group); disposeObject(y1.group); disposeObject(y2.group);
});

await test('grassLook_uniform_vertex_only_field_cache_key_and_shader_gains', () => {
  const src = lawn(), m = B.grassMaterial(src);
  assert.equal(m.customProgramCacheKey(), 'yard-grass-field-1');
  assert.equal(m.userData.unlitHook.key(), 'yard-grass-field-1|matcap');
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

await test('budget_hook_never_caps_near_density_on_gpu_field', async () => {
  const k = kit();
  const small = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 30, 30)}};
  const huge = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 400, 400)}};
  const fSmall = B.buildGrass(small, k, 'high', lawn());
  const fHuge = B.buildGrass(huge, k, 'medium', lawn());
  const fLow = B.buildGrass(huge, k, 'low', lawn());
  assert.equal(fSmall.limited, false, 'small high-tier lawn is not budget-limited');
  assert.equal(fHuge.limited, false, 'GPU field never caps near density on large lots');
  assert.equal(fLow.limited, false, 'low tier has no blades so not density-budget-limited');
  release(fSmall); release(fHuge); release(fLow);

  location.search = '?test=1';
  const vSmall = await mountTwin(new Element(), {plan: small, kit: kit(), tier: 'high', bake: false});
  try { assert.equal(vSmall.grassDensityBudget(), null); } finally { vSmall.dispose(); }
  const vHuge = await mountTwin(new Element(), {plan: huge, kit: kit(), tier: 'medium', bake: false});
  try { assert.equal(vHuge.grassDensityBudget(), null); } finally { vHuge.dispose(); }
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
  const end = vertexShader.indexOf('transformed *= grassScale;');
  assert.ok(start > 0 && end > start, 'vertex shader must contain grass deformation block');
  const block = rewriteAddXZ(vertexShader.slice(start, end)
    .replace(/^\s*\/\/.*$/gm, '')
    .replace(/\bfloat\s+/g, 'let ')
    .replace(/transformed\.xz\s*\*=\s*([^;]+);/g,
      '{ const _k = ($1); transformed.x *= _k; transformed.z *= _k; }'));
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

await test('level_bounds_and_spheres_expand_on_max_look_and_restore_without_rebuild', () => {
  const big = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 500, 500)}};
  const f = B.buildGrass(big, kit(), 'medium', lawn());
  const initialBoxes = f.levels.map(t => t.boundingBox.clone());
  const initialSpheres = f.levels.map(t => t.boundingSphere.clone());
  const initialBoxRefs = f.levels.map(t => t.boundingBox);
  const initialSphereRefs = f.levels.map(t => t.boundingSphere);
  const initialMats = f.levels.map(t => t.material);
  const initialBlocks = f.levels.map(t => t.geometry.attributes.grassBlock);
  const initialProgramKey = f.levels[0].material.customProgramCacheKey();
  const initialClumpHeight = f.clumpHeight;

  // Applying max look updates bounds and clumpHeight in place without rebuilding materials or block buffers.
  L.applyYardLook(f.mesh, {site: {look: {lawn: {cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}});
  assert.ok(f.clumpHeight > initialClumpHeight, 'clumpHeight expands for taller look');
  f.levels.forEach((t, i) => {
    assert.equal(t.geometry.userData.grassGeometry.blades, S.coverageBlades(S.grassSpecies(), F.widthGain(S.grassSpecies(), 12)));
    assert.equal(t.material, initialMats[i], 'material must not rebuild on look change');
    assert.equal(t.material.customProgramCacheKey(), initialProgramKey, 'program key must not change on look change');
    assert.equal(t.geometry.attributes.grassBlock, initialBlocks[i], 'grassBlock must not rebuild on look change');
    assert.equal(t.boundingBox, initialBoxRefs[i], 'boundingBox updates in place');
    assert.equal(t.boundingSphere, initialSphereRefs[i], 'boundingSphere updates in place');
    assert.ok(t.boundingBox.containsBox(initialBoxes[i]) && !t.boundingBox.equals(initialBoxes[i]),
      'max look expands boundingBox past default bounds');
  });

  // Resetting look restores default geometry and bounds without rebuilding.
  L.applyYardLook(f.mesh, {site: {}});
  f.levels.forEach((t, i) => {
    assert.equal(t.geometry.userData.grassBaseGeometry, B.bladeGeometry(S.grassSpecies(), 15), 'reset restores default-width geometry');
    assert.equal(t.geometry.attributes.grassBlock, initialBlocks[i], 'grassBlock stays unchanged on reset');
    assert.ok(t.boundingBox.equals(initialBoxes[i]), 'default species reset restores exact default boundingBox');
    assert.ok(t.boundingSphere.equals(initialSpheres[i]), 'default species reset restores exact default boundingSphere');
  });

  // Species swap keeps block buffers and updates boxes in place.
  for (const type of Object.keys(S.GRASS_SPECIES)) {
    L.applyYardLook(f.mesh, {site: {look: {lawn: {type, cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}});
    f.levels.forEach((tile, i) => {
      assert.equal(tile.geometry.attributes.grassBlock, initialBlocks[i], `${type}: grassBlock retained on species swap`);
      assert.equal(tile.boundingBox, initialBoxRefs[i], `${type}: box updated in place`);
      assert.equal(tile.boundingSphere, initialSphereRefs[i], `${type}: sphere updated in place`);
    });
  }

  // A direct build with max look produces the same bounds as a reset/re-preview.
  const fBuiltMax = B.buildGrass({...big, site: {...big.site, look: {lawn: {cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}}, kit(), 'medium', lawn());
  const maxBoxes = fBuiltMax.levels.map(t => t.boundingBox.clone());
  L.applyYardLook(fBuiltMax.mesh, {site: {}});
  L.applyYardLook(fBuiltMax.mesh, {site: {look: {lawn: {cut: 1, width_mm: 12, fuzz: 1, variation: 2}}}});
  fBuiltMax.levels.forEach((t, i) => {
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
