"""Test water look uniforms, shader terms, flow integration, wind gusts, colour and budgets."""
import json
from pathlib import Path
import subprocess
import sys

from test_twin_untouched_house_js import COMMON
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = COMMON + r"""
const Y = await import(file('static/twin/twin_yard.js'));
const S = await import(file('static/twin/effects/water_surface.js'));
const U = await import(file('static/twin/effects/underwater.js'));
const SIM = await import(file('static/twin/effects/water_sim.js'));
const L = await import(file('static/twin/yard_look.js'));
const {createUnlit} = await import(file('static/twin/unlit.js'));
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const {installStageHaze} = await import(file('static/twin/sky/stage_haze.js'));
const {installCloudShadow} = await import(file('static/twin/sky/cloud_shadow.js'));
const {createCloudUniforms} = await import(file('static/twin/sky/clouds.js'));
const {installWeatherSurface} = await import(file('static/twin/sky/weather_surface.js'));
const {reflectionMaterial} = await import(file('static/twin/reflection_probes.js'));
const {patchLightmaps, lightmapUniforms} = await import(file('static/twin/bake/lightmap_material.js'));

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);
const effect = {id: 'fountain', type: 'fountain', shape: 'point', ref: 'absolute', at: [16, 10, 0], strength: 1};
const makePlan = ({sourced = true, waterLook = undefined} = {}) => ({
  units: 'ft',
  buildings: [],
  materials: {},
  site: {
    lot: square(-8, -8, 64),
    pool: {
      id: 'pool', polygon: square(0, 0, 32, 24), depth: 5, coping: 1, elevation: .12,
      materials: {interior: {id: 'paving'}},
      features: [
        {id: 'ledge', kind: 'ledge', polygon: square(1, 1, 8, 5), depth_in: 12},
        {id: 'flush', kind: 'spa', polygon: square(24, 16, 8), mode: 'flush', depth_in: 36},
        {id: 'raised', kind: 'spa', polygon: square(24, 1, 8), mode: 'raised', raise_in: 18, depth_in: 36, spillover: false},
      ],
    },
    ...(waterLook === undefined ? {} : {look: {water: waterLook}}),
  },
  effect_fixtures: sourced ? [effect] : [],
});

const compile = (material, kind = 'standard') => {
  const shader = {
    uniforms: {},
    vertexShader: THREE.ShaderLib[kind].vertexShader,
    fragmentShader: THREE.ShaderLib[kind].fragmentShader,
  };
  material.onBeforeCompile(shader, {});
  return shader;
};

let baselineYard;
async function headYard() {
  if (baselineYard) return baselineYard;
  const urls = new Map();
  for (const [path, original] of Object.entries(input.baseline)) {
    const source = original.replace(/((?:from|import)\s*['"])(\.[^'"]+)(['"])/g, (_, a, s, b) => {
      const target = new URL(s, file(path)).href;
      const child = Object.keys(input.baseline).find(p => file(p) === target);
      return a + (child ? 'water-look-baseline:' + child : target) + b;
    });
    urls.set(path, 'data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
  }
  registerHooks({
    resolve(spec, ctx, next) {
      return spec.startsWith('water-look-baseline:')
        ? {url: urls.get(spec.slice(20)), shortCircuit: true}
        : next(spec, ctx);
    },
  });
  baselineYard = await import(urls.get('static/twin/twin_yard.js'));
  return baselineYard;
}

await test('defaults_equal_todays_look_and_cache_keys_only_bump_version', async () => {
  const old = await headYard();
  for (const tier of ['low', 'medium', 'high', 'max']) {
    const p = makePlan({sourced: true});
    const before = await old.buildYard(p, kit(), tier);
    const after = await Y.buildYard(p, kit(), tier);
    const waterBefore = before.group.userData.water;
    const waterAfter = after.group.userData.water;
    assert.equal(waterAfter.surfaces.length, waterBefore.surfaces.length);
    assert.equal(waterAfter.submerged.length, waterBefore.submerged.length);
    waterBefore.update([], 3);
    waterAfter.update([], 3);
    for (let i = 0; i < waterAfter.surfaces.length; i++) {
      const a = waterAfter.surfaces[i], b = waterBefore.surfaces[i];
      assert.deepEqual(a.uniforms.waterLookA.value.toArray(), [1, 0, 1, 1]);
      assert.deepEqual(a.uniforms.waterLookB.value.toArray(), [1, 1, 0, 0]);
      assert.deepEqual(a.uniforms.waterLookWave.value.toArray(), [1, 1, 0, 0]);
      assert.equal(
        a.material.customProgramCacheKey(),
        b.material.customProgramCacheKey().replace('|water-surface-5', '|water-surface-6'),
        `surface cache key only bumps version on ${tier}`,
      );
      assert.equal(
        a.material.userData.waterUnlit.key(),
        b.material.userData.waterUnlit.key().replace('|water-surface-5', '|water-surface-6'),
      );
    }
    for (let i = 0; i < waterAfter.submerged.length; i++) {
      const a = waterAfter.submerged[i], b = waterBefore.submerged[i];
      assert.deepEqual(a.uniforms.waterLookA.value.toArray(), [1, 0, 1, 1]);
      assert.deepEqual(a.uniforms.waterLookB.value.toArray(), [1, 1, 0, 0]);
      assert.deepEqual(a.uniforms.waterLookWave.value.toArray(), [1, 1, 0, 0]);
      assert.deepEqual(a.uniforms.waterTint.value.toArray(), b.uniforms.waterTint.value.toArray());
      assert.equal(
        a.material.customProgramCacheKey(),
        b.material.customProgramCacheKey().replace('|underwater-5:', '|underwater-6:'),
        `underwater cache key only bumps version on ${tier}`,
      );
      assert.equal(
        a.material.userData.waterUnlit.key(),
        b.material.userData.waterUnlit.key().replace('|underwater-5:', '|underwater-6:'),
      );
    }
    // Pool part key is unchanged by water look (uniforms only, never rebuilds).
    const pLook = makePlan({sourced: true, waterLook: {color: '#228877', clarity: .2, turbidity: .8, waves: .9, flow_speed: 1, gusts: true}});
    assert.equal(Y.yardPartKeys(pLook, kit(), tier).pool, Y.yardPartKeys(p, kit(), tier).pool);
  }
});

await test('applyYardLook_sets_A_and_B_on_surface_underwater_clones_and_unlit', () => {
  const src = new THREE.MeshStandardMaterial({color: '#7fd0e6', opacity: .65, transparent: true});
  const body = {id: 'pool', height: 0, sources: [{a: [1, 1], b: [1, 1]}]};
  const surf = S.surfaceMaterial(src, body, {tier: 'high'});
  const uw = U.underwaterMaterial(src, body, {tier: 'high'});
  const surfClone = surf.material.clone();
  const uwClone = uw.material.clone();
  const group = new THREE.Group();
  for (const m of [surf.material, surfClone, uw.material, uwClone]) {
    group.add(new THREE.Mesh(new THREE.PlaneGeometry(1, 1), m));
  }
  const p = {site: {look: {water: {clarity: .8, turbidity: .4, caustics_size: .25, caustics: .75, waves: .6, wave_size: .3, flow_dir: 90, flow_speed: .5}}}};
  const expected = L.waterLookVectors(p.site.look.water);
  L.applyYardLook(group, p);
  for (const m of [surf.material, surfClone]) {
    m.userData.waterSurface.waterLookA.value.toArray().forEach((v, i) => near(v, expected.a[i]));
    m.userData.waterSurface.waterLookB.value.toArray().forEach((v, i) => near(v, expected.b[i]));
    near(m.userData.waterSurface.waterLookWave.value.x, expected.b[0]);
    near(m.userData.waterSurface.waterLookWave.value.y, expected.b[1]);
  }
  for (const m of [uw.material, uwClone]) {
    m.userData.underwater.waterLookA.value.toArray().forEach((v, i) => near(v, expected.a[i]));
    m.userData.underwater.waterLookB.value.toArray().forEach((v, i) => near(v, expected.b[i]));
    near(m.userData.underwater.waterLookWave.value.x, expected.b[0]);
    near(m.userData.underwater.waterLookWave.value.y, expected.b[1]);
  }
  // While Unlit replacements are installed, applyYardLook still reaches the shared uniforms.
  const unlit = createUnlit();
  try {
    unlit.apply(group);
    const p2 = {site: {look: {water: {clarity: 0, turbidity: 1, caustics: 0, waves: 0, wave_size: 1}}}};
    const exp2 = L.waterLookVectors(p2.site.look.water);
    L.applyYardLook(group, p2);
    surf.uniforms.waterLookA.value.toArray().forEach((v, i) => near(v, exp2.a[i]));
    surf.uniforms.waterLookB.value.toArray().forEach((v, i) => near(v, exp2.b[i]));
    uw.uniforms.waterLookA.value.toArray().forEach((v, i) => near(v, exp2.a[i]));
    uw.uniforms.waterLookB.value.toArray().forEach((v, i) => near(v, exp2.b[i]));
  } finally {
    unlit.dispose();
  }
});

await test('shader_sources_contain_A_and_B_terms_only_where_read_across_tiers', () => {
  const src = new THREE.MeshStandardMaterial({color: '#7fd0e6', opacity: .65, transparent: true});
  const body = {id: 'pool', height: 0, sources: [{a: [1, 1], b: [1, 1]}]};
  for (const tier of ['low', 'medium', 'high', 'max']) {
    const sim = tier === 'high' || tier === 'max' ? SIM.createWaterSimulation({polygon: square(0, 0, 20), height: 0}) : null;
    try {
      const surf = S.surfaceMaterial(src, body, {tier, simulation: sim});
      const uw = U.underwaterMaterial(src, body, {tier, simulation: sim});
      const ss = compile(surf.material);
      const us = compile(uw.material);
      // Neither vertex shader declares waterLook uniforms.
      assert.equal(/waterLook/.test(ss.vertexShader), false, 'surface vertex has no waterLook');
      assert.equal(/waterLook/.test(us.vertexShader), false, 'underwater vertex has no waterLook');
      // Surface fragment reads waterLookWave (B: wave gain, wave size + dispersion, flow offset) and does NOT declare waterLookA.
      assert.equal(/uniform\s+vec4\s+waterLookA\b/.test(ss.fragmentShader), false, 'surface fragment omits unused waterLookA');
      assert.ok(/uniform\s+vec4\s+waterLookWave\b/.test(ss.fragmentShader), 'surface fragment declares waterLookWave');
      assert.ok(ss.fragmentShader.includes('inversesqrt('), 'wave size preserves dispersion relation');
      assert.ok(ss.fragmentShader.includes('waterLookWave.zw'), 'wave field reads integrated flow offset');
      assert.ok(ss.fragmentShader.includes('waterLookWave.x'), 'wave field scales by wave gain');
      assert.ok(ss.fragmentShader.includes('waterLookWave.y'), 'wave field scales by wave size');
      // Underwater fragment reads both waterLookA and waterLookWave.
      assert.ok(/uniform\s+vec4\s+waterLookA\b/.test(us.fragmentShader), 'underwater fragment declares waterLookA');
      assert.ok(/uniform\s+vec4\s+waterLookWave\b/.test(us.fragmentShader), 'underwater fragment declares waterLookWave');
      assert.ok(us.fragmentShader.includes('waterLookA.x'), 'underwater reads clarity');
      assert.ok(us.fragmentShader.includes('waterLookA.y'), 'underwater reads turbidity');
      assert.ok(us.fragmentShader.includes('waterLookA.z'), 'underwater reads caustics size');
      assert.ok(us.fragmentShader.includes('waterLookA.w'), 'underwater reads caustics gain');
      assert.ok(us.fragmentShader.includes('waterLookWave.zw'), 'underwater caustics/waves read flow offset');
      // Unlit matcap variants also compile cleanly.
      const sUnlit = {uniforms: {}, vertexShader: THREE.ShaderLib.matcap.vertexShader, fragmentShader: THREE.ShaderLib.matcap.fragmentShader};
      surf.material.userData.waterUnlit.hook(sUnlit, {});
      assert.ok(sUnlit.fragmentShader.includes('waterLookWave'));
      const uUnlit = {uniforms: {}, vertexShader: THREE.ShaderLib.matcap.vertexShader, fragmentShader: THREE.ShaderLib.matcap.fragmentShader};
      uw.material.userData.waterUnlit.hook(uUnlit, {});
      assert.ok(uUnlit.fragmentShader.includes('waterLookA'));
    } finally {
      sim?.dispose();
    }
  }
});

await test('flow_offset_integrates_smoothly_without_phase_jump_on_change', async () => {
  const p = makePlan({sourced: true, waterLook: {flow_dir: 0, flow_speed: 1}});
  const yard = await Y.buildYard(p, kit(), 'high');
  const water = yard.group.userData.water;
  L.applyYardLook(yard.group, p);
  S.applyWaterLook(yard.group, p);

  water.update([], 0);
  near(water.surfaces[0].uniforms.waterLookWave.value.z, 0);
  near(water.surfaces[0].uniforms.waterLookWave.value.w, 0);

  // Move along +X at WATER_FLOW_MAX (1.5 ft/s) for 2 seconds -> offset (3.0, 0).
  water.update([], 1);
  water.update([], 2);
  for (const row of [...water.surfaces, ...water.submerged]) {
    near(row.uniforms.waterLookWave.value.z, 3.0);
    near(row.uniforms.waterLookWave.value.w, 0.0);
  }

  // Change flow direction to 90 deg (+Z) mid-run at t=2: offset MUST NOT jump!
  const p90 = makePlan({sourced: true, waterLook: {flow_dir: 90, flow_speed: 1}});
  L.applyYardLook(yard.group, p90);
  S.applyWaterLook(yard.group, p90);
  water.update([], 2);
  for (const row of [...water.surfaces, ...water.submerged]) {
    near(row.uniforms.waterLookWave.value.z, 3.0, 1e-5);
    near(row.uniforms.waterLookWave.value.w, 0.0, 1e-5);
  }

  // Advance 2 more seconds: continues from (3.0, 0) -> (3.0, 3.0).
  water.update([], 4);
  for (const row of [...water.surfaces, ...water.submerged]) {
    near(row.uniforms.waterLookWave.value.z, 3.0, 1e-5);
    near(row.uniforms.waterLookWave.value.w, 3.0, 1e-5);
  }

  // Turn flow off mid-run: offset holds at (3.0, 3.0) rather than snapping back to (0, 0).
  const pStop = makePlan({sourced: true, waterLook: {flow_dir: 90, flow_speed: 0}});
  L.applyYardLook(yard.group, pStop);
  S.applyWaterLook(yard.group, pStop);
  water.update([], 6);
  for (const row of [...water.surfaces, ...water.submerged]) {
    near(row.uniforms.waterLookWave.value.z, 3.0, 1e-5);
    near(row.uniforms.waterLookWave.value.w, 3.0, 1e-5);
  }

  // Non-finite or backward timestamps never corrupt flow offset.
  water.update([], 1);
  water.update([], NaN);
  for (const row of [...water.surfaces, ...water.submerged]) {
    near(row.uniforms.waterLookWave.value.z, 3.0, 1e-5);
    near(row.uniforms.waterLookWave.value.w, 3.0, 1e-5);
  }

  // Low tier holds a still pose (flow offset stays 0, 0 across frames).
  const lowYard = await Y.buildYard(p, kit(), 'low');
  L.applyYardLook(lowYard.group, p);
  S.applyWaterLook(lowYard.group, p);
  lowYard.group.userData.water.update([], 0);
  lowYard.group.userData.water.update([], 5);
  for (const row of [...lowYard.group.userData.water.surfaces, ...lowYard.group.userData.water.submerged]) {
    near(row.uniforms.waterLookWave.value.z, 0);
    near(row.uniforms.waterLookWave.value.w, 0);
  }
});

await test('gust_gain_applies_over_look_wave_gain_eases_and_never_overwrites_look', async () => {
  const p = makePlan({sourced: true, waterLook: {waves: .25, gusts: true}});
  const yard = await Y.buildYard(p, kit(), 'medium');
  const water = yard.group.userData.water;
  L.applyYardLook(yard.group, p);
  S.applyWaterLook(yard.group, p);
  const baseWave = water.surfaces[0].uniforms.waterLookB.value.x;
  near(baseWave, .5); // waves 0.25 -> B.x = 0.5

  // At t=0 with calm wind: gust = 1.0, effective wave gain = 0.5.
  water.update([], 0, {weather: {windMps: 0}});
  near(water.surfaces[0].uniforms.waterLookWave.value.x, .5);
  near(water.surfaces[0].uniforms.waterLookB.value.x, .5);

  // Wind jumps to 12 m/s -> target waterGustGain = 1 + 12/6 = 3.0 -> target effective wave = 1.5.
  // One 1/60s step must ease smoothly (no snap).
  water.update([], 1 / 60, {weather: {windMps: 12}});
  const afterFrame = water.surfaces[0].uniforms.waterLookWave.value.x;
  assert.ok(afterFrame > .5 && afterFrame < .55, `gust must ease smoothly, got ${afterFrame}`);
  near(water.surfaces[0].uniforms.waterLookB.value.x, .5, 1e-9); // base B.x never mutated!

  // After ~1.5 s (one time constant): ~63.2% of the way from 1.0 to 3.0 -> gust ~ 2.264 -> wave ~ 1.132.
  water.update([], 1.5, {weather: {windMps: 12}});
  const expectedGust = 3 + (1 - 3) * Math.exp(-1.5 / S.WATER_GUST_EASE_SECONDS);
  near(water.surfaces[0].uniforms.waterLookWave.value.x, .5 * expectedGust, 1e-4);
  near(water.submerged[0].uniforms.waterLookWave.value.x, .5 * expectedGust, 1e-4);

  // Changing the look's waves slider mid-gust scales immediately over the eased gust without resetting it.
  const pHigh = makePlan({sourced: true, waterLook: {waves: .75, gusts: true}});
  L.applyYardLook(yard.group, pHigh);
  S.applyWaterLook(yard.group, pHigh);
  near(water.surfaces[0].uniforms.waterLookB.value.x, 1.5);
  near(water.surfaces[0].uniforms.waterLookWave.value.x, 1.5 * expectedGust, 1e-4);

  // Turning gusts off eases back toward 1.0 (not snapping).
  const pOff = makePlan({sourced: true, waterLook: {waves: .75, gusts: false}});
  L.applyYardLook(yard.group, pOff);
  S.applyWaterLook(yard.group, pOff);
  water.update([], 1.5 + 1 / 60, {weather: {windMps: 12}});
  assert.ok(water.surfaces[0].uniforms.waterLookWave.value.x > 1.5 * 2.0, 'turning gusts off eases back down');
  water.update([], 20, {weather: {windMps: 12}});
  near(water.surfaces[0].uniforms.waterLookWave.value.x, 1.5, 1e-3);
  near(water.surfaces[0].uniforms.waterLookB.value.x, 1.5);

  // Low tier snaps gusts cleanly without animating between frames.
  const lowYard = await Y.buildYard(p, kit(), 'low');
  L.applyYardLook(lowYard.group, p);
  S.applyWaterLook(lowYard.group, p);
  lowYard.group.userData.water.update([], 0, {weather: {windMps: 6}});
  near(lowYard.group.userData.water.surfaces[0].uniforms.waterLookWave.value.x, .5 * 2);
  lowYard.group.userData.water.update([], 5, {weather: {windMps: 6}});
  near(lowYard.group.userData.water.surfaces[0].uniforms.waterLookWave.value.x, .5 * 2);
});

await test('colour_sets_waterTint_live_without_mutating_source_and_unset_restores_today', async () => {
  const k = kit();
  const basePlan = makePlan({sourced: true});
  const yard = await Y.buildYard(basePlan, k, 'high');
  const water = yard.group.userData.water;
  const origSurfaceHex = water.surfaces.map(r => r.material.color.getHexString());
  const origTintHex = water.submerged.map(r => r.uniforms.waterTint.value.getHexString());
  const sourceMats = [...yard.group.userData.materials.values()].filter(m => m.name === 'water');
  const origSourceHex = sourceMats.map(m => m.color.getHexString());

  // Apply custom colour via live preview path (no rebuild).
  const colored = makePlan({sourced: true, waterLook: {color: '#1f8a70'}});
  L.applyYardLook(yard.group, colored);
  S.applyWaterLook(yard.group, colored);
  for (const row of water.submerged) {
    assert.equal(row.uniforms.waterTint.value.getHexString(), '1f8a70');
  }
  // Subsequent frame updates preserve the override (do not clobber with row.tint).
  water.update([], 1);
  for (const row of water.submerged) {
    assert.equal(row.uniforms.waterTint.value.getHexString(), '1f8a70');
  }
  // Source material and surface material colors are NEVER mutated.
  assert.deepEqual(water.surfaces.map(r => r.material.color.getHexString()), origSurfaceHex);
  assert.deepEqual(sourceMats.map(m => m.color.getHexString()), origSourceHex);

  // Unsetting colour restores today's colour exactly.
  L.applyYardLook(yard.group, basePlan);
  S.applyWaterLook(yard.group, basePlan);
  assert.deepEqual(water.submerged.map(r => r.uniforms.waterTint.value.getHexString()), origTintHex);
  water.update([], 2);
  assert.deepEqual(water.submerged.map(r => r.uniforms.waterTint.value.getHexString()), origTintHex);
});

await test('mounted_view_previewYardLook_updates_water_uniforms_and_tint_with_no_rebuild', async () => {
  location.search = '?test=1&tier=high';
  const p = makePlan({sourced: true});
  const view = await mountTwin(new Element(), {plan: p, kit: kit(), tier: 'high', bake: false});
  try {
    const yard = view.scene.getObjectByName('yard');
    const water = yard.userData.water;
    const keysBefore = [...water.surfaces, ...water.submerged].map(r => r.material.customProgramCacheKey());
    const versionsBefore = [...water.surfaces, ...water.submerged].map(r => r.material.version);
    const preview = makePlan({sourced: true, waterLook: {color: '#2b6cb0', clarity: .9, turbidity: .3, caustics_size: .8, caustics: .2, waves: .8, wave_size: .4, flow_dir: 45, flow_speed: .6, gusts: true}});
    view.previewYardLook(preview);
    assert.equal(view.scene.getObjectByName('yard'), yard, 'preview does not rebuild yard');
    assert.equal(water.submerged[0].uniforms.waterTint.value.getHexString(), '2b6cb0');
    const exp = L.waterLookVectors(preview.site.look.water);
    water.submerged[0].uniforms.waterLookA.value.toArray().forEach((v, i) => near(v, exp.a[i]));
    water.surfaces[0].uniforms.waterLookB.value.toArray().forEach((v, i) => near(v, exp.b[i]));
    assert.deepEqual([...water.surfaces, ...water.submerged].map(r => r.material.customProgramCacheKey()), keysBefore);
    assert.deepEqual([...water.surfaces, ...water.submerged].map(r => r.material.version), versionsBefore);
  } finally {
    view.dispose();
  }
});

await test('r187_heavy_stress_uniform_budget_stays_within_224_vectors_and_0_new_samplers', async () => {
  registerHooks({
    load(url, ctx, next) {
      if (url.endsWith('three.module.js?water-look-budget')) {
        return {format: 'module', shortCircuit: true, source: readFileSync(new URL(url), 'utf8') + '\nexport {WebGLPrograms,WebGLProgram};'};
      }
      return next(url, ctx);
    },
  });
  const backend = await import(file('static/vendor/three-r187/three.module.js') + '?water-look-budget');
  const assemble = (m, r) => {
    const lib = THREE.ShaderLib[m.isMeshPhysicalMaterial ? 'physical' : 'standard'];
    const s = {uniforms: THREE.UniformsUtils.clone(lib.uniforms), vertexShader: lib.vertexShader, fragmentShader: lib.fragmentShader};
    m.onBeforeCompile(s, r);
    return s;
  };
  const makeLights = () => {
    const lights = Object.fromEntries(['sun','directional','point','spot','spotLightMap','rectArea','hemi','sunShadowMap','directionalShadowMap','pointShadowMap','spotShadowMap'].map(k => [k, []]));
    lights.numSpotLightShadowsWithMaps = 0; lights.numLightProbes = 0; return lights;
  };
  const programs = r => {
    r.state = {buffers: {depth: {getReversed: () => false}}};
    return backend.WebGLPrograms(r, {get: t => t}, {has: () => false}, {precision: 'highp', getMaxPrecision: () => 'highp'}, {}, {numPlanes: 1, numIntersection: 0});
  };
  const programSource = (r, cache, scene, object, lights) => {
    Object.assign(backend.ShaderChunk, THREE.ShaderChunk);
    const shader = assemble(object.material, r), p = cache.getParameters(object.material, lights, [{}], scene, object, []);
    Object.assign(p, shader);
    const sources = {}, stop = new Error('captured');
    const gl = {VERTEX_SHADER: 1, FRAGMENT_SHADER: 2, createProgram: () => ({}), createShader: type => ({type}),
      shaderSource: (s, text) => sources[s.type] = text, compileShader() {}, attachShader() {}, bindAttribLocation() {}, linkProgram() { throw stop; }};
    const prior = r.getContext; r.getContext = () => gl;
    try { backend.WebGLProgram(r, 'budget', p, {}); } catch (e) { if (e !== stop) throw e; } finally { r.getContext = prior; }
    return sources;
  };
  const preprocess = source => {
    const macros = new Map(), stack = []; let active = true; const out = [];
    const evaluate = expr => {
      expr = expr.replace(/defined\s*(?:\(\s*(\w+)\s*\)|(\w+))/g, (_, a, b) => macros.has(a || b) ? '1' : '0');
      for (let round = 0; round < 8; round++) expr = expr.replace(/\b[A-Za-z_]\w*\b/g, n => macros.has(n) ? macros.get(n) || '1' : '0');
      return !!Function('return (' + expr + ')')();
    };
    for (const line of source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '').split('\n')) {
      const d = line.match(/^\s*#\s*(\w+)\s*(.*)/); if (!d) { if (active) out.push(line); continue; }
      const [, command, arg] = d;
      if (['if','ifdef','ifndef'].includes(command)) {
        const cond = command === 'if' ? active && evaluate(arg) : command === 'ifdef' ? macros.has(arg) : !macros.has(arg);
        stack.push({parent: active, taken: !!cond}); active = active && cond;
      } else if (command === 'elif') { const s = stack.at(-1), cond = s.parent && !s.taken && evaluate(arg); active = cond; s.taken ||= cond;
      } else if (command === 'else') { const s = stack.at(-1); active = s.parent && !s.taken; s.taken = true;
      } else if (command === 'endif') { active = stack.pop().parent;
      } else if (command === 'define' && active) { const m = arg.match(/^(\w+)(.*)/); if (!m[2].startsWith('(')) macros.set(m[1], m[2].trim());
      } else if (command === 'undef' && active) macros.delete(arg);
    }
    return out.join('\n').replace(/\b[A-Za-z_]\w*\b/g, n => macros.get(n) || n);
  };
  const uniformBudget = source => {
    const text = preprocess(source), types = new Map(), samplers = [];
    const fields = body => { let c = 0; for (const m of body.matchAll(/\b(\w+)\s+([^;{}]+);/g)) c += decl(m[1], m[2]); return c; };
    const decl = (type, names) => {
      const w = types.get(type) || (type.startsWith('mat') ? Number(type[3]) : 1);
      return names.split(',').reduce((s, n) => { const a = n.match(/\[\s*(\d+)\s*\]/); return s + w * (a ? Number(a[1]) : 1); }, 0);
    };
    for (const m of text.matchAll(/struct\s+(\w+)\s*\{([^}]+)\};/g)) types.set(m[1], fields(m[2]));
    let vectors = 0;
    for (const m of text.matchAll(/uniform\s+(?:(?:lowp|mediump|highp)\s+)?(\w+)\s+([^;]+);/g)) {
      vectors += decl(m[1], m[2]);
      if (m[1].includes('sampler')) samplers.push(...m[2].split(',').map(n => n.trim()));
    }
    return {vectors, samplers: samplers.length};
  };

  const renderer = new Renderer(), scene = new THREE.Scene();
  const haze = installStageHaze(scene, {}), shadow = installCloudShadow(scene, {uniforms: createCloudUniforms()}), weather = installWeatherSurface(scene);
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
  scene.environment = new THREE.Texture();
  const lights = makeLights();
  lights.directional = [{},{}]; lights.directionalShadowMap = [{}];
  lights.point = Array.from({length: 4}, () => ({})); lights.pointShadowMap = [{},{}];
  lights.spot = [{},{}]; lights.spotShadowMap = [{}]; lights.rectArea = [{}]; lights.hemi = [{}];

  const srcPhys = new THREE.MeshPhysicalMaterial({map: new THREE.Texture(), normalMap: new THREE.Texture(), roughnessMap: new THREE.Texture(), transparent: true, opacity: .4});
  const srcStd = new THREE.MeshStandardMaterial({map: new THREE.Texture(), normalMap: new THREE.Texture(), roughnessMap: new THREE.Texture()});
  const body = {polygon: [[0,0],[20,0],[20,20],[0,20]], height: 0, sources: [{}]};
  const sim = SIM.createWaterSimulation(body);
  const surfHeavy = S.surfaceMaterial(srcPhys, body, {tier: 'high', simulation: sim}).material;
  reflectionMaterial(surfHeavy, 'water', 'pool');
  const uwBaked = U.underwaterMaterial(srcStd, body, {tier: 'high', simulation: sim}).material;
  patchLightmaps([uwBaked], {banks: [new THREE.DataArrayTexture(new Uint8Array(64), 4, 4, 1)]}, lightmapUniforms(1, 8, {fixtures: true}));
  const uwRegions = U.underwaterMaterial(srcStd, body, {tier: 'medium', regions: [
    {polygon: square(0, 0, 8), motion: {value: new THREE.Vector3()}},
    {polygon: square(0, 0, 20), motion: {value: new THREE.Vector3()}},
  ]}).material;

  const cache = programs(renderer);
  for (const [label, mat, maxSamplers] of [
    ['surface_heavy', surfHeavy, 16],
    ['underwater_baked_sim', uwBaked, 14],
    ['underwater_med_regions', uwRegions, 10],
  ]) {
    const o = new THREE.Mesh(new THREE.BoxGeometry(), mat); o.receiveShadow = true; scene.add(o);
    haze.prepare(); shadow.prepare(); weather.prepare();
    const b = uniformBudget(programSource(renderer, cache, scene, o, lights)[2]);
    assert.ok(b.vectors <= 224, `${label} fragment vectors ${b.vectors} > 224`);
    assert.ok(b.samplers <= maxSamplers, `${label} samplers ${b.samplers} > ${maxSamplers}`);
  }
  sim.dispose(); weather.dispose(); shadow.dispose(); haze.dispose();
});

await test('glsl_formulas_preserve_todays_identity_dispersion_and_extremes', () => {
  const src = new THREE.MeshStandardMaterial({color: '#7fd0e6', opacity: .65, transparent: true});
  const body = {id: 'pool', height: 0, sources: [{a: [1, 1], b: [1, 1]}]};
  const uwShader = compile(U.underwaterMaterial(src, body, {tier: 'high'}).material);
  const f = uwShader.fragmentShader;

  // Verify default waterLookA = (1, 0, 1, 1) reduces to today's exact underwater absorption & haze.
  const evalUnderwater = (waterDepth, cosRefracted, outgoingLight, waterTint, waterLookA) => {
    const path = waterDepth * (1 + 1 / Math.max(.35, cosRefracted));
    const clarityScale = waterLookA[0] <= 1 ? Math.max(.04, waterLookA[0]) : Math.pow(waterLookA[0], 1.6);
    const opticalPath = path / clarityScale;
    const atten = [Math.exp(-1.1 * opticalPath), Math.exp(-.28 * opticalPath), Math.exp(-.14 * opticalPath)];
    const lit = Math.min(1, (outgoingLight[0] * .3 + outgoingLight[1] * .6 + outgoingLight[2] * .1) * 1.5);
    const haze = 1 - Math.exp(-.11 * opticalPath);
    const bodyCol = [0, 1, 2].map(i => outgoingLight[i] * atten[i] + waterTint[i] * [.3, .72, .9][i] * haze * lit);
    const murk = 1 - Math.exp(-Math.min(1, Math.max(0, waterLookA[1])) * 1.35 * waterDepth);
    return [0, 1, 2].map(i => bodyCol[i] * (1 - murk) + waterTint[i] * lit * .85 * murk);
  };
  const evalToday = (waterDepth, cosRefracted, outgoingLight, waterTint) => {
    const path = waterDepth * (1 + 1 / Math.max(.35, cosRefracted));
    const atten = [Math.exp(-1.1 * path), Math.exp(-.28 * path), Math.exp(-.14 * path)];
    const lit = Math.min(1, (outgoingLight[0] * .3 + outgoingLight[1] * .6 + outgoingLight[2] * .1) * 1.5);
    const haze = 1 - Math.exp(-.11 * path);
    return [0, 1, 2].map(i => outgoingLight[i] * atten[i] + waterTint[i] * [.3, .72, .9][i] * haze * lit);
  };
  assert.ok(f.includes('float clarityScale = waterLookA.x <= 1.0 ? max(.04, waterLookA.x) : pow(waterLookA.x, 1.6);'));
  assert.ok(f.includes('float murk = 1.0 - exp(-clamp(waterLookA.y, 0.0, 1.0) * 1.35 * waterDepth);'));
  const floor = [.9, .85, .75], tint = [.21, .63, .79];
  const def = evalUnderwater(1.5, .85, floor, tint, [1, 0, 1, 1]);
  const today = evalToday(1.5, .85, floor, tint);
  def.forEach((v, i) => near(v, today[i], 1e-12));
  // Higher clarity lets more warm red floor light through than default; clarity 0 absorbs almost all floor light.
  const clear = evalUnderwater(1.5, .85, floor, tint, [2, 0, 1, 1]);
  const opaque = evalUnderwater(1.5, .85, floor, tint, [0, 0, 1, 1]);
  assert.ok(clear[0] > def[0] * 3, 'clarity 1 shows far more floor red than default');
  assert.ok(opaque[0] < def[0] * 3 && opaque[2] > opaque[0] * 2, 'clarity 0 becomes opaque water colour');
  // Turbidity 1 pulls deep floor closer to waterTint than shallow floor.
  const murkyShallow = evalUnderwater(.3, .85, floor, tint, [1, 1, 1, 1]);
  const murkyDeep = evalUnderwater(1.5, .85, floor, tint, [1, 1, 1, 1]);
  const distToTint = c => Math.hypot(c[0] - tint[0] * .85, c[1] - tint[1] * .85, c[2] - tint[2] * .85);
  assert.ok(distToTint(murkyDeep) < distToTint(murkyShallow), 'turbidity fades floor with depth toward water colour');

  // Verify wave dispersion scaling in WAVE_GLSL: phase(s*p, sqrt(s)*t; waveSize=s) == phase(p, t; waveSize=1).
  assert.ok(S.WAVE_GLSL.includes('vec2 sp = (p - waterLookWave.zw) / waveSize;'));
  assert.ok(S.WAVE_GLSL.includes('float time = (waterTime + motion.y) * inversesqrt(waveSize);'));
  const phase = (p, t, s, k, speed) => ((p[0] / s) * k[0] + (p[1] / s) * k[1]) + (t / Math.sqrt(s)) * speed;
  for (const s of [.4, 1, 2]) {
    near(phase([4 * s, 3 * s], 2 * Math.sqrt(s), s, [.658, .239], -1.05), phase([4, 3], 2, 1, [.658, .239], -1.05), 1e-12);
  }
});

finish();
"""


# Last commit before the water look; the no-look output must match it.
BASELINE_COMMIT = '82a897a6945a6524bde12148fa9a5ad1cc7806f0'


def run():
    baseline = {
        path: subprocess.check_output(['git', 'show', f'{BASELINE_COMMIT}:chauffeur/' + path], cwd=ROOT, encoding='utf-8')
        for path in [
            'static/twin/twin_yard.js',
            'static/twin/pool_features.js',
            'static/twin/effects/water_surface.js',
            'static/twin/effects/underwater.js',
            'static/twin/effects/water_ripples.js',
        ]
    }
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'editable': True, 'baseline': baseline})
    print(output)
    return code or 0


if __name__ == '__main__':
    sys.exit(run())
