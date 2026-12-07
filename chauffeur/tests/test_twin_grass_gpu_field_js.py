"""GPU camera-centred grass field tests (static/twin/yard_grass.js + grass_field.js + grass_lawn_texture.js)."""
import sys
from pathlib import Path

from test_twin_untouched_house_js import COMMON
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = COMMON + r"""
const Y = await import(file('static/twin/twin_yard.js'));
const B = await import(file('static/twin/yard_grass.js'));
const F = await import(file('static/twin/grass_field.js'));
const LT = await import(file('static/twin/grass_lawn_texture.js'));
const L = await import(file('static/twin/yard_look.js'));
const S = await import(file('static/twin/yard_grass_species.js'));
const {createSkyCover} = await import(file('static/twin/sky/sky_cover.js'));
const {installWeatherSurface} = await import(file('static/twin/sky/weather_surface.js'));
const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
const {disposeObject} = await import(file('static/twin/twin_library.js'));
const {PAVER_DEFAULTS} = await import(file('static/twin/paver_layout.js'));

const FT = 0.3048;
const lawnMat = () => new THREE.MeshStandardMaterial({color: '#58783b'});

const make = () => ({
  units: 'ft',
  buildings: [{
    id: 'b', position: [14, 14], rotation: 25, base: 0,
    levels: [{id: 'L', elevation: 0, ceiling: 8, outline: square(0, 0, 24)}],
    rooms: [], walls: [],
    porches: [{polygon: square(0, -8, 24, 8), floor: 0}],
  }],
  materials: {},
  site: {
    lot: square(0, 0, 110, 100),
    terraces: [{id: 'pad', polygon: square(65, 15, 14), height: 3, blend: 8}],
    hardscape: [
      {id: 'patio', polygon: square(10, 62, 22, 12)},
      {id: 'drive', kind: 'driveway', polygon: square(0, 40, 18, 12)},
      {id: 'deck', kind: 'deck', polygon: square(75, 38, 12)},
      {id: 'walk', kind: 'path', points: [[38, 66], [48, 78], [65, 74]], width: 4, corner: 'rounded', radius: 3, edging: 'curb'},
    ],
    beds: [{id: 'bed', polygon: square(85, 8, 14, 9)}],
    pool: {
      id: 'pool', polygon: square(66, 60, 24, 16), coping: 1, depth: 4,
      features: [{id: 'spa', kind: 'spa', polygon: square(90, 66, 8), depth_in: 36}],
    },
    fire_pit: {id: 'pit', shape: 'round', at: [45, 48], radius: 3},
    edges: [], planting: [], furniture: [],
  },
});

const compile = (m, kind = 'standard') => {
  const s = {
    uniforms: {},
    vertexShader: THREE.ShaderLib[kind].vertexShader,
    fragmentShader: THREE.ShaderLib[kind].fragmentShader,
  };
  m.onBeforeCompile(s, {});
  return s;
};

await test('build_creates_one_level_mesh_per_ring_with_divisor_256_and_one_lawn_sampler', () => {
  const plan = make(), src = lawnMat();
  const field = B.buildGrass(plan, kit(), 'high', src);
  try {
    const expectedLayout = F.fieldLayout({
      box: {x0: -B.SKIRT, y0: -B.SKIRT, x1: 110 + B.SKIRT, y1: 100 + B.SKIRT},
      density: F.lawnDensity({}),
      bladesPerClump: field.bladesPerClump,
      tier: 'high',
    });
    assert.equal(field.levels.length, expectedLayout.levels.length, 'one mesh per lattice level');
    assert.equal(field.draws, expectedLayout.levels.length);
    assert.equal(field.limited, false);
    assert.equal(field.animated, true);
    const lawnTex = field.levels[0].material.userData.grassUniforms.grassLawn.value;
    assert.ok(lawnTex && lawnTex.isDataTexture, 'material carries lawn DataTexture');
    assert.equal(lawnTex.type, THREE.HalfFloatType);
    const cacheKeys = new Set();
    for (let L = 0; L < field.levels.length; L++) {
      const m = field.levels[L];
      assert.ok(m.isInstancedMesh);
      assert.equal(m.frustumCulled, false, 'level mesh frustumCulled must be false');
      assert.ok(m.boundingSphere && Number.isFinite(m.boundingSphere.radius) && m.boundingSphere.radius > 0, 'sane boundingSphere');
      const attr = m.geometry.attributes.grassBlock;
      assert.ok(attr && attr.isInstancedBufferAttribute, 'grassBlock attribute present');
      assert.equal(attr.itemSize, 3);
      assert.equal(attr.meshPerAttribute, F.BLOCK_CELLS * F.BLOCK_CELLS, 'divisor 256');
      assert.equal(m.material.userData.grassUniforms.grassLawn.value, lawnTex, 'all levels share one lawn texture');
      const ring = m.material.userData.grassUniforms.grassRing.value;
      assert.equal(ring.x, expectedLayout.levels[L].inner);
      assert.equal(ring.y, expectedLayout.levels[L].outer);
      cacheKeys.add(m.material.customProgramCacheKey());
    }
    assert.equal(cacheKeys.size, 1, 'all levels share one shader program cache key');
  } finally {
    disposeObject(field.mesh);
    src.dispose();
  }
});

await test('update_fills_blocks_matching_levelBlocks_and_has_no_allocation_growth_over_100_updates', () => {
  const plan = make(), src = lawnMat();
  const field = B.buildGrass(plan, kit(), 'high', src);
  try {
    field.mesh.scale.setScalar(FT);
    field.mesh.updateMatrixWorld(true);
    const camera = new THREE.PerspectiveCamera(50, 16 / 9, 0.1, 500);
    camera.position.set(55 * FT, 12 * FT, -50 * FT);
    camera.lookAt(55 * FT, 0, -70 * FT);
    camera.updateMatrixWorld(true);
    camera.updateProjectionMatrix();

    field.update(1.0, null, 180, camera);

    const inv = field.mesh.matrixWorld.clone().invert();
    const camLocal = camera.position.clone().applyMatrix4(inv);
    const camPlan = {x: camLocal.x, y: -camLocal.z, lift: Math.max(0, camLocal.y - field.groundRange.max)};
    const frustum = new THREE.Frustum().setFromProjectionMatrix(
      new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
    );
    const box = new THREE.Box3();
    const inView = (x0, y0, x1, y1) => {
      box.min.set(x0, field.groundRange.min - 0.04, -y1);
      box.max.set(x1, field.groundRange.max - 0.04 + field.clumpHeight, -y0);
      box.applyMatrix4(field.mesh.matrixWorld);
      return frustum.intersectsBox(box);
    };

    let totalBlocks = 0;
    for (let lv = 0; lv < field.levels.length; lv++) {
      const mesh = field.levels[lv];
      const expected = F.levelBlocks(field.layout, lv, camPlan, inView);
      const expectedBlocks = expected.length / 2;
      totalBlocks += expectedBlocks;
      assert.equal(mesh.count, expectedBlocks * F.BLOCK_CELLS * F.BLOCK_CELLS, `level ${lv} count`);
      const arr = mesh.geometry.attributes.grassBlock.array;
      const stride = field.layout.levels[lv].stride;
      for (let i = 0; i < expectedBlocks; i++) {
        assert.equal(arr[i * 3], expected[i * 2], `level ${lv} block ${i} ix`);
        assert.equal(arr[i * 3 + 1], expected[i * 2 + 1], `level ${lv} block ${i} iy`);
        assert.equal(arr[i * 3 + 2], stride, `level ${lv} block ${i} stride`);
      }
    }
    assert.ok(totalBlocks > 0, 'camera at lot centre sees blocks');

    // Verify zero buffer reallocation and bounded heap over 100 updates.
    const initialAttrs = field.levels.map(m => m.geometry.attributes.grassBlock);
    const initialArrays = initialAttrs.map(a => a.array);
    for (let i = 0; i < 10; i++) field.update(2 + i * 0.1, null, 180, camera);
    const heapBefore = process.memoryUsage().heapUsed;
    for (let i = 0; i < 100; i++) {
      camera.position.set((55 + Math.sin(i * 0.1) * 8) * FT, 12 * FT, (-50 + Math.cos(i * 0.1) * 8) * FT);
      camera.lookAt(55 * FT, 0, -70 * FT);
      camera.updateMatrixWorld(true);
      field.update(3 + i * 0.016, null, 180, camera);
    }
    const heapAfter = process.memoryUsage().heapUsed;
    field.levels.forEach((m, i) => {
      assert.equal(m.geometry.attributes.grassBlock, initialAttrs[i], 'grassBlock attribute identity preserved');
      assert.equal(m.geometry.attributes.grassBlock.array, initialArrays[i], 'grassBlock Float32Array never reallocated');
    });
    assert.ok(heapAfter - heapBefore < 8 * 1024 * 1024, `heap grew unexpectedly over 100 updates: ${(heapAfter - heapBefore) / 1024} KiB`);
  } finally {
    disposeObject(field.mesh);
    src.dispose();
  }
});

await test('shader_contains_contract_samples_lawn_once_and_reports_sampler_count', () => {
  const plan = make(), src = lawnMat();
  const field = B.buildGrass(plan, kit(), 'high', src);
  const scene = new THREE.Scene();
  scene.add(field.mesh);
  const weather = installWeatherSurface(scene);
  weather.prepare();
  try {
    const shader = compile(field.levels[0].material, 'standard');
    assert.ok(shader.vertexShader.includes('uint grassMix(uint x)'), 'includes GRASS_FIELD_GLSL');
    assert.ok(shader.vertexShader.includes('grassCellSeed('));
    assert.ok(shader.vertexShader.includes('grassCellRoot('));
    assert.ok(shader.vertexShader.includes('grassClumpScale('));
    assert.ok(shader.vertexShader.includes('grassRingOwns('));
    const lawnSamples = shader.vertexShader.match(/texture2D\s*\(\s*grassLawn\b/g) || [];
    assert.equal(lawnSamples.length, 1, 'samples grassLawn exactly once in vertex shader');
    assert.ok(!shader.fragmentShader.includes('grassLawn'), 'fragment shader does not sample grassLawn');
    assert.ok(shader.vertexShader.includes('vWeatherOpen=grassExposure;'), 'weather exposure comes from lawn texture B');
    assert.ok(!shader.vertexShader.includes('vWeatherOpen=instanceColor.r;'), 'field shader does not use instanceColor for exposure');

    const vsSamplers = (shader.vertexShader.match(/uniform\s+sampler\w+\s+\w+/g) || []);
    const fsSamplers = (shader.fragmentShader.match(/uniform\s+sampler\w+\s+\w+/g) || []);
    console.log('GRASS_SHADER_SAMPLERS', JSON.stringify({vertex: vsSamplers, fragment: fsSamplers}));
    assert.ok(vsSamplers.some(s => s.includes('grassLawn')), 'grassLawn sampler declared in vertex shader');
    assert.ok(fsSamplers.some(s => s.includes('grassMap')), 'grassMap sampler declared in fragment shader');
  } finally {
    weather.dispose();
    disposeObject(field.mesh);
    src.dispose();
  }
});

await test('cpu_mirror_obeys_cover_exclusion_full_near_density_and_unique_level_ownership', () => {
  const plan = make(), src = lawnMat();
  const field = B.buildGrass(plan, kit(), 'high', src);
  try {
    const {layout, raster, salt} = field;
    const cam = {x: 55, y: 50, z: 5};
    const camPlan = {x: cam.x, y: cam.y, lift: Math.max(0, cam.z - field.groundRange.max)};
    const drawnByCell = new Map();
    let nearTotal = 0, nearDrawn = 0, totalDrawn = 0;

    for (let L = 0; L < layout.levels.length; L++) {
      const ring = layout.levels[L];
      const blocks = F.levelBlocks(layout, L, camPlan);
      for (let b = 0; b < blocks.length; b += 2) {
        const bx = blocks[b], by = blocks[b + 1];
        for (let local = 0; local < F.BLOCK_CELLS * F.BLOCK_CELLS; local++) {
          const ix = bx + (local % F.BLOCK_CELLS) * ring.stride;
          const iy = by + Math.floor(local / F.BLOCK_CELLS) * ring.stride;
          const seed = F.cellSeed(ix, iy, salt);
          const [rx, ry] = F.cellRoot(layout, ix, iy, salt);
          const [sdf, g, _exp, a] = LT.sampleLawn(raster, rx, ry);
          const d = Math.hypot(rx - cam.x, ry - cam.y, (g - 0.04) - cam.z);
          const owns = F.ringOwns(ring, d);
          const scale = F.clumpScale(seed, d, layout.near, layout.far) * (owns ? 1 : 0) * (sdf > 0 && a > 0 ? 1 : 0);
          if (d <= layout.near && sdf > 0 && a > 0 && L === 0) {
            nearTotal++;
            if (scale > 0) nearDrawn++;
          }
          if (scale > 0) {
            assert.ok(sdf > 0, `no drawn clump may have R <= 0 (got ${sdf} at ${rx},${ry})`);
            assert.ok(a > 0, `no drawn clump may have A <= 0`);
            const key = `${ix},${iy}`;
            assert.ok(!drawnByCell.has(key), `cell ${key} owned by multiple levels (${drawnByCell.get(key)} and ${L})`);
            drawnByCell.set(key, L);
            totalDrawn++;
          }
        }
      }
    }
    assert.ok(totalDrawn > 5000, `expected thousands of drawn clumps, got ${totalDrawn}`);
    assert.ok(nearTotal > 100, `expected clumps within near radius, got ${nearTotal}`);
    assert.equal(nearDrawn, nearTotal, 'every open clump within near radius draws at full density');
  } finally {
    disposeObject(field.mesh);
    src.dispose();
  }
});

await test('applyLawnLook_updates_density_width_cut_seed_without_rebuilding_meshes_or_geometry', () => {
  const plan = make(), k = kit(), src = lawnMat();
  const field = B.buildGrass(plan, k, 'high', src);
  try {
    const meshesBefore = field.levels.slice();
    const geosBefore = field.levels.map(m => m.geometry);
    const matsBefore = field.levels.map(m => m.material);
    const u = field.levels[0].material.userData.grassUniforms;
    const cell0Before = u.grassCell0.value;
    const saltBefore = u.grassSalt.value;

    // Density + width (keeping same coverageBlades=15 on bluegrass: 3mm -> 5mm) + cut + fuzz + seed:
    L.applyYardLook(field.mesh, {site: {look: {lawn: {blades_per_sqft: 1200, width_mm: 5, cut: 0.66, fuzz: 0.8, seed: 42}}}});

    field.levels.forEach((m, i) => {
      assert.equal(m, meshesBefore[i], 'level mesh not rebuilt');
      assert.equal(m.geometry, geosBefore[i], 'geometry not rebuilt when bladesPerClump unchanged');
      assert.equal(m.material, matsBefore[i], 'material not rebuilt');
    });
    assert.ok(u.grassCell0.value < cell0Before, `cell0 shrank for higher density: ${u.grassCell0.value} vs ${cell0Before}`);
    assert.notEqual(u.grassSalt.value, saltBefore, 'salt uniform updated for seed 42');
    assert.ok(Math.abs(u.grassLook.value.x - 2) < 1e-5, 'cut uniform updated');
    assert.ok(Math.abs(u.grassLook.value.y - F.widthGain(S.grassSpecies(), 5)) < 1e-5, 'width uniform updated');
    assert.ok(Math.abs(u.grassLook.value.z - 1.6) < 1e-5, 'fuzz uniform updated');

    // Grass part key ignores seed and density.
    const baseKey = Y.yardPartKeys(plan, k, 'high').grass;
    const seedPlan = structuredClone(plan); seedPlan.site.look = {lawn: {seed: 77}};
    const densPlan = structuredClone(plan); densPlan.site.look = {lawn: {blades_per_sqft: 2400}};
    assert.equal(Y.yardPartKeys(seedPlan, k, 'high').grass, baseKey, 'grass part key ignores seed');
    assert.equal(Y.yardPartKeys(densPlan, k, 'high').grass, baseKey, 'grass part key ignores density');
  } finally {
    disposeObject(field.mesh);
    src.dispose();
  }
});

await test('hidden_pad_setHiddenPads_rerassters_and_restores_via_visibility_and_direct_hook', () => {
  const plan = make(), src = lawnMat();
  const field = B.buildGrass(plan, kit(), 'high', src);
  try {
    const tex = field.levels[0].material.userData.grassUniforms.grassLawn.value;
    const v0 = tex.version;
    // Pad is at [65..79, 15..29], interior centre (72, 22).
    assert.ok(LT.sampleLawn(field.raster, 72, 22)[0] > 0, 'pad interior open initially');

    field.mesh.userData.setHiddenPads(['pad']);
    assert.ok(tex.version > v0, 'texture marked needsUpdate');
    assert.equal(field.levels[0].material.userData.grassUniforms.grassLawn.value, tex, 'same DataTexture object updated in place');
    assert.ok(LT.sampleLawn(field.raster, 72, 22)[0] < 0, 'hidden pad interior reads R < 0');
    assert.ok(LT.sampleLawn(field.raster, 50, 50)[0] > 0, 'open lawn outside pad stays R > 0');

    field.mesh.userData.setHiddenPads([]);
    assert.ok(LT.sampleLawn(field.raster, 72, 22)[0] > 0, 'clearing hiddenPads restores R > 0');

    // Also verify integration with createPieceVisibility (both by id and by kind 'pad').
    const vis = createPieceVisibility();
    vis.set(['pad'], []);
    vis.apply(field.mesh);
    assert.ok(LT.sampleLawn(field.raster, 72, 22)[0] < 0, 'createPieceVisibility hides pad in texture');
    vis.restore();
    assert.ok(LT.sampleLawn(field.raster, 72, 22)[0] > 0, 'createPieceVisibility restore recovers pad');

    vis.set([], ['pad']);
    vis.apply(field.mesh);
    assert.ok(LT.sampleLawn(field.raster, 72, 22)[0] < 0, 'hiding pad layer hides pad in texture');
    vis.restore();
    assert.ok(LT.sampleLawn(field.raster, 72, 22)[0] > 0, 'restoring pad layer recovers pad');
  } finally {
    disposeObject(field.mesh);
    src.dispose();
  }
});

await test('reraster_and_paver_joints_work_cleanly', () => {
  const plan = make(), src = lawnMat();
  plan.site.hardscape.push({id: 'pavers', kind: 'path', points: [[20, 88], [50, 88]], width: 4, pavers: {...PAVER_DEFAULTS}});
  const cover = createSkyCover(plan);
  const field = B.buildGrass(plan, kit(), 'high', src, 0, {cover});
  try {
    assert.ok(field.jointMesh && field.jointMesh.isInstancedMesh, 'paver joints live in one InstancedMesh');
    assert.equal(field.draws, field.levels.length + 1);
    assert.ok(field.jointInstances > 0);
    assert.equal(field.jointMesh.count, field.jointInstances);
    assert.equal(field.jointMesh.userData.weatherInstanceColor, true);

    // Reraster on a bed move updates texture in place without rebuilding meshes.
    const tex = field.levels[0].material.userData.grassUniforms.grassLawn.value;
    const moved = structuredClone(plan);
    moved.site.beds[0].polygon = square(40, 20, 14, 9);
    const r = field.reraster(moved, {cover});
    console.log('RERASTER_MS', JSON.stringify({ms: r.ms, width: r.width, height: r.height}));
    assert.equal(field.levels[0].material.userData.grassUniforms.grassLawn.value, tex);
    assert.ok(LT.sampleLawn(field.raster, 47, 24)[0] < 0, 'new bed interior clears grass');
    assert.ok(LT.sampleLawn(field.raster, 92, 12)[0] > 0, 'old bed interior regrows grass');
  } finally {
    disposeObject(field.mesh);
    src.dispose();
  }
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code or 0)
