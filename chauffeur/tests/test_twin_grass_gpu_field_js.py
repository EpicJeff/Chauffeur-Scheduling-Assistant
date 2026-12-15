"""GPU camera-centred grass field tests (static/twin/yard_grass.js + grass_field.js + grass_lawn_texture.js)."""
import sys
from pathlib import Path

from test_twin_untouched_house_js import COMMON
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = COMMON + r"""
const Y = await import(file('static/twin/twin_yard.js'));
const B = await import(file('static/twin/yard_grass.js'));
const {mowCutUniforms, createSiteCut} = await import(file('static/twin/live/mow_cut.js'));
const F = await import(file('static/twin/grass_field.js'));
const LT = await import(file('static/twin/grass_lawn_texture.js'));
const L = await import(file('static/twin/yard_look.js'));
const S = await import(file('static/twin/yard_grass_species.js'));
const {createSkyCover} = await import(file('static/twin/sky/sky_cover.js'));
const {installWeatherSurface} = await import(file('static/twin/sky/weather_surface.js'));
const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
const {disposeObject, kitMaterial} = await import(file('static/twin/twin_library.js'));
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

await test('cut_blades_share_live_uniforms_in_both_paths_without_program_changes', () => {
  assert.equal(B.CUT_HEIGHT, .35); assert.equal(B.CUT_LEAN, .55);
  assert.deepEqual(B.CUT_TINT, [.86, 1.10, .80]); assert.equal(B.CUT_SHEEN, .55);
  const source=lawnMat(), cut=createSiteCut(square(0,0,20));
  const materials=[true,false].map(field=>B.grassMaterial(source,{field}));
  try {
    const before=materials.map(m=>({shader:compile(m),key:m.customProgramCacheKey(),version:m.version}));
    cut.paint({x:1,y:5},{x:19,y:5},2); cut.setFade(1);
    for (const [i,m] of materials.entries()) {
      const sh=compile(m), vs=sh.vertexShader, fs=sh.fragmentShader;
      for (const name of ['mowCut','mowCutXform','mowCutFade']) {
        assert.equal(sh.uniforms[name],mowCutUniforms[name],`${i}: shared ${name} wrapper`);
      }
      assert.match(vs,/uniform sampler2D mowCut;/); assert.match(vs,/uniform vec4 mowCutXform;/);
      assert.match(vs,/uniform float mowCutFade;/);
      assert.match(vs,/if\s*\(mowCutFade <= 0\.0\) return vec4\(0\.0\);/);
      assert.match(vs,/vec2\(grassRoot.x, -grassRoot.z\)/);
      assert.ok(vs.indexOf('greaterThan(uv')<vs.indexOf('texture(mowCut'), 'bounds checked before reads');
      assert.match(vs,/vec2 nearest = texelFetch\(mowCut, texel, 0\)\.rg;/);
      assert.match(vs,/float headingCut = step\(0\.5, nearest\.r\);/);
      assert.match(vs,/vec4\(dirModel \* headingCut, cut \* mowCutFade, sheen \* headingCut\)/);
      assert.ok(vs.includes('float sheen = -dot(normalize(dirWorld), toCamera) / max(length(cameraPosition - grassWorld), 1e-6);'));
      assert.match(vs,/vec2 toCamera = cameraPosition\.xz - grassWorld\.xz;/); assert.match(vs,/texture\(mowCut, uv\)\.r/);
      assert.match(vs,/vGrassCut = grassCut.zw;/);
      assert.match(vs,/transformed.y \*= mix\(1\.0, 0\.35, grassCut.z\);/);
      assert.match(vs,/grassShape.x \* grassShape.x \* grassBladeHeight \* grassWindHeight/);
      assert.match(vs,/objectNormal = normalize\(mix\(/);
      assert.match(fs,/varying vec2 vGrassCut;/);
      assert.doesNotMatch(fs,/texture(?:2D)?\(mowCut/);
      assert.equal((vs.match(/uniform sampler2D mowCut;/g)||[]).length,1);
      assert.equal(fs.includes('uniform sampler2D mowCut;'),false);
      assert.ok(fs.indexOf('vGrassCut.y')<fs.indexOf('diffuseColor.rgb *= mix('),'cut tint precedes far blend');
      assert.match(fs,/mix\(vec3\(1\.0\), vec3\(0\.8600,1\.1000,0\.8000\) \* \(1\.0 \+ 0\.55 \* vGrassCut.y\), vGrassCut.x\)/);
      assert.equal(vs,before[i].shader.vertexShader); assert.equal(fs,before[i].shader.fragmentShader);
      assert.equal(m.customProgramCacheKey(),before[i].key); assert.equal(m.version,before[i].version);
    }
    cut.dispose();
    for (const [i,m] of materials.entries()) assert.equal(compile(m).vertexShader,before[i].shader.vertexShader);
  } finally {cut.dispose();materials.forEach(m=>m.dispose());source.dispose();}
});

await test('radii_live_updates_levels_uniforms_bounds_and_stats_without_raster_or_program_changes', () => {
  const plan=make(), src=lawnMat(), field=B.buildGrass(plan,kit(),'high',src);
  try {
    const raster=field.raster, tex=field.levels[0].material.userData.grassUniforms.grassLawn.value;
    const textureVersion=tex.version, bytes=Buffer.from(raster.data.buffer).toString('hex');
    const first=field.levels[0], key=first.material.customProgramCacheKey(), version=first.material.version;
    const shader=compile(first.material), vertex=shader.vertexShader, fragment=shader.fragmentShader;
    for (const [near,far] of [[2,1000],[30,60],[10,300],[12,140]]) {
      plan.site.look={lawn:{blades_near_ft:near,blades_far_ft:far}}; L.applyYardLook(field.mesh,plan);
      assert.equal(field.layout.near,near);assert.equal(field.layout.far,far);
      assert.equal(field.levels.length,field.layout.levels.length);assert.equal(field.draws,field.levels.length);
      assert.equal(field.levels[0],first);assert.equal(first.material.version,version);
      assert.equal(field.raster,raster);assert.equal(tex.version,textureVersion);
      assert.equal(Buffer.from(raster.data.buffer).toString('hex'),bytes);
      for (const [i,m] of field.levels.entries()) {
        const u=m.material.userData.grassUniforms;
        assert.equal(u.grassNear.value,near);assert.equal(u.grassFar.value,far);
        assert.equal(u.grassRing.value.x,field.layout.levels[i].inner);assert.equal(u.grassRing.value.y,field.layout.levels[i].outer);
        assert.equal(u.grassLawn.value,tex);assert.equal(m.material.customProgramCacheKey(),key);
        const s=compile(m.material);assert.equal(s.vertexShader,vertex);assert.equal(s.fragmentShader,fragment);
        assert.ok(field.blockPad(i)>0);assert.ok(m.boundingSphere.radius>0);
      }
      assert.ok(field.placedClumps()>0);
    }
  } finally {disposeObject(field.mesh);src.dispose();}
});

await test('distance_only_settle_retains_yard_field_and_raster_and_low_ignores_distances', async () => {
  const p=make(), k=kit(), next=structuredClone(p);
  next.site.look={lawn:{blades_near_ft:2,blades_far_ft:1000}};
  for (const tier of ['low','medium','high','max']) assert.deepEqual(Y.yardPartKeys(next,k,tier),Y.yardPartKeys(p,k,tier));
  // A look-only settle retains the view's roof/sky-cover snapshot. A fresh
  // createSkyCover without roof snapshots intentionally has new identity keys.
  const skyCover=createSkyCover(p);
  const y1=await Y.buildYard(p,k,'high',{skyCover}), f=y1.group.userData.grass, raster=f.raster;
  const y2=await Y.buildYard(next,k,'high',{previous:y1.group,skyCover});
  try {
    y2.group.userData.adoptParts();L.applyYardLook(y2.group,next);
    assert.equal(y2.group.userData.grass,f);assert.equal(f.raster,raster);
    assert.equal(f.layout.near,2);assert.equal(f.layout.far,1000);assert.equal(f.levels.length,8);
    const source=lawnMat(), low=B.buildGrass(next,k,'low',source);source.dispose();
    assert.equal(low.mesh,null);assert.equal(low.raster,null);assert.equal(low.levels.length,0);
  } finally {
    disposeObject(y1.group,{keepMaterials:new Set(y2.group.userData.materials.values())});disposeObject(y2.group);
  }
});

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

await test('sloped_yard_full_disk_blocks_and_placed_clumps_are_not_truncated', () => {
  const plan = {units: 'ft', buildings: [], site: {
    lot: square(0, 0, 120),
    terraces: [{id: 'slope', polygon: square(0, 0, 120), height: 0,
      rise_ft: [0, 15, 15, 0], blend: 0}],
    look: {lawn: {type: 'st_augustine'}},
  }};
  const src = lawnMat(), field = B.buildGrass(plan, kit(), 'high', src);
  try {
    assert.equal(field.bladesPerClump, 9, 'default width adds canopy coverage blades');
    assert.equal(F.lawnDensity({}), 600);
    assert.equal(field.groundRange.min, 0);
    assert.ok(field.groundRange.max > 14.9 && field.groundRange.max <= 15);
    field.mesh.scale.setScalar(FT);
    field.mesh.updateMatrixWorld(true);
    const camera = new THREE.OrthographicCamera(-80 * FT, 80 * FT, 80 * FT, -80 * FT, .1, 500);
    camera.position.set(60 * FT, 24 * FT, -60 * FT);
    camera.up.set(0, 0, -1);
    camera.lookAt(60 * FT, 0, -60 * FT);
    camera.updateMatrixWorld(true);
    camera.updateProjectionMatrix();
    // The initial buffers reserve the smallest species clump (3 blades).
    // Also exercise the density slider, whose capacity uses the live 9-blade layout.
    for (const density of [600, 1800]) {
      if (density !== 600) {
        plan.site.look.lawn.blades_per_sqft = density;
        L.applyYardLook(field.mesh, plan);
      }
      field.update(1, null, 180, camera);

      const camLocal = camera.position.clone().applyMatrix4(field.mesh.matrixWorld.clone().invert());
      const lo = field.groundRange.min - .04, hi = field.groundRange.max - .04;
      const camPlan = {x: camLocal.x, y: -camLocal.z,
        lift: Math.max(0, camLocal.y - hi, lo - camLocal.y),
        liftMax: Math.max(Math.abs(camLocal.y - lo), Math.abs(camLocal.y - hi))};
      assert.ok(camPlan.lift < field.layout.levels[1].inner);
      assert.ok(camPlan.liftMax >= field.layout.levels[1].inner, 'level 1 has no inner skip hole');
      const frustum = new THREE.Frustum().setFromProjectionMatrix(
        new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
      const box = new THREE.Box3(), cellsPerBlock = F.BLOCK_CELLS ** 2;
      let placed = 0;
      const expectedBlocks = field.levels.map((mesh, lv) => {
        const pad = field.blockPad(lv);
        const inView = (x0, y0, x1, y1) => {
          box.min.set(x0 - pad, lo, -y1 - pad);
          box.max.set(x1 + pad, hi + field.clumpHeight, -y0 + pad);
          box.applyMatrix4(field.mesh.matrixWorld);
          return frustum.intersectsBox(box);
        };
        placed += F.levelBlocks(field.layout, lv, camPlan, () => true).length / 2 * cellsPerBlock;
        return F.levelBlocks(field.layout, lv, camPlan, inView).length / 2;
      });
      assert.equal(field.placedClumps(), placed, `density ${density}: placedClumps includes every unculled block`);
      assert.deepEqual(field.levels.map(mesh => mesh.count / cellsPerBlock), expectedBlocks,
        `density ${density}: every level uploads every visible block`);
    }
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
    const camPlan = {x: camLocal.x, y: -camLocal.z, lift: Math.max(0, camLocal.y - field.groundRange.max + 0.04, field.groundRange.min - 0.04 - camLocal.y), liftMax: Math.max(Math.abs(camLocal.y - field.groundRange.min + 0.04), Math.abs(camLocal.y - field.groundRange.max + 0.04))};
    const frustum = new THREE.Frustum().setFromProjectionMatrix(
      new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
    );
    const box = new THREE.Box3();
    let totalBlocks = 0;
    for (let lv = 0; lv < field.levels.length; lv++) {
      const mesh = field.levels[lv];
      const pad = field.blockPad(lv);
      assert.ok(pad > 0, `level ${lv} has positive horizontal culling pad`);
      const inView = (x0, y0, x1, y1) => {
        box.min.set(x0 - pad, field.groundRange.min - 0.04, -y1 - pad);
        box.max.set(x1 + pad, field.groundRange.max - 0.04 + field.clumpHeight, -y0 + pad);
        box.applyMatrix4(field.mesh.matrixWorld);
        return frustum.intersectsBox(box);
      };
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

    // Verify zero buffer reallocation and zero per-frame block-list array allocations over 100 updates + placedClumps.
    const initialAttrs = field.levels.map(m => m.geometry.attributes.grassBlock);
    const initialArrays = initialAttrs.map(a => a.array);
    for (let i = 0; i < 10; i++) field.update(2 + i * 0.1, null, 180, camera);
    let arrayAllocs = 0;
    const origPush = Array.prototype.push;
    const origFrom = Array.from;
    const origSlice = Array.prototype.slice;
    const origConcat = Array.prototype.concat;
    Array.prototype.push = function(...args) { arrayAllocs++; return origPush.apply(this, args); };
    Array.from = function(...args) { arrayAllocs++; return origFrom.apply(this, args); };
    Array.prototype.slice = function(...args) { arrayAllocs++; return origSlice.apply(this, args); };
    Array.prototype.concat = function(...args) { arrayAllocs++; return origConcat.apply(this, args); };
    let heapBefore, heapAfter, placed = 0;
    try {
      heapBefore = process.memoryUsage().heapUsed;
      for (let i = 0; i < 100; i++) {
        camera.position.set((55 + Math.sin(i * 0.1) * 8) * FT, 12 * FT, (-50 + Math.cos(i * 0.1) * 8) * FT);
        camera.lookAt(55 * FT, 0, -70 * FT);
        camera.updateMatrixWorld(true);
        field.update(3 + i * 0.016, null, 180, camera);
        placed = field.placedClumps();
      }
      heapAfter = process.memoryUsage().heapUsed;
    } finally {
      Array.prototype.push = origPush;
      Array.from = origFrom;
      Array.prototype.slice = origSlice;
      Array.prototype.concat = origConcat;
    }
    assert.ok(placed > 0, 'placedClumps returns positive count');
    assert.equal(arrayAllocs, 0, `per-frame update/placedClumps must allocate zero block-list arrays (got ${arrayAllocs})`);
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

await test('block_culling_covers_deformed_blades_for_ortho_top_camera_with_and_without_wind', () => {
  const plan = {units: 'ft', buildings: [], materials: {}, site: {lot: square(0, 0, 100, 100)}};
  const src = lawnMat();
  const field = B.buildGrass(plan, kit(), 'high', src);
  try {
    field.mesh.scale.setScalar(FT);
    field.mesh.updateMatrixWorld(true);
    const {layout, raster, salt} = field;
    const baseGeo = field.levels[0].geometry.userData.grassBaseGeometry;
    const posAttr = baseGeo.attributes.position;
    const shapeAttr = baseGeo.attributes.grassShape;
    const rootAttr = baseGeo.attributes.grassBladeRoot;
    const look = field.levels[0].material.userData.grassUniforms.grassLook.value;
    const fract = x => x - Math.floor(x);
    const vWorld = new THREE.Vector3();

    // Orthographic top camera 60 ft up, default look; place frustum edge right beside a Level-2 block edge.
    const l2 = layout.levels[2];
    const blockEdgeX = layout.origin[0] + Math.ceil((50 - layout.origin[0]) / l2.block) * l2.block;
    const halfW = 16, halfH = 12;
    const cam = new THREE.OrthographicCamera(-halfW * FT, halfW * FT, halfH * FT, -halfH * FT, 0.1, 500);
    cam.up.set(0, 0, -1);

    const cases = [
      {label: 'no_wind', weather: {neutral: true}, time: 0},
      {label: 'max_wind', weather: {windMps: 15, windToDeg: 90}, time: 1.5},
      {label: 'cut_max_wind', weather: {windMps: 15, windToDeg: 90}, time: 1.5, cut:1},
    ];
    for (const {label, weather, time, cut=0} of cases) {
      // Shift camera so the right frustum edge sits 0.4 ft left of blockEdgeX:
      // block [blockEdgeX, blockEdgeX + l2.block] has roots outside the frustum whose widened/swayed blades enter it.
      const cx = blockEdgeX - halfW - 0.4;
      const cy = 50;
      cam.position.set(cx * FT, 60 * FT, -cy * FT);
      cam.lookAt(cx * FT, 0, -cy * FT);
      cam.updateMatrixWorld(true);
      cam.updateProjectionMatrix();

      field.update(time, weather, 180, cam);
      const wind = field.levels[0].material.userData.grassUniforms.grassWind.value;
      const frustum = new THREE.Frustum().setFromProjectionMatrix(
        new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse)
      );
      const inv = field.mesh.matrixWorld.clone().invert();
      const camLocal = cam.position.clone().applyMatrix4(inv);
      const camPlan = {x: camLocal.x, y: -camLocal.z, lift: Math.max(0, camLocal.y - field.groundRange.max + 0.04, field.groundRange.min - 0.04 - camLocal.y), liftMax: Math.max(Math.abs(camLocal.y - field.groundRange.min + 0.04), Math.abs(camLocal.y - field.groundRange.max + 0.04))};

      let missed = 0;
      let checkedBlocks = 0;
      for (let L = 0; L < layout.levels.length; L++) {
        const ring = layout.levels[L];
        const tile = field.levels[L];
        const emitted = new Set();
        const emittedCount = tile.count / (F.BLOCK_CELLS * F.BLOCK_CELLS);
        const arr = tile.geometry.attributes.grassBlock.array;
        for (let i = 0; i < emittedCount; i++) emitted.add(`${arr[i * 3]},${arr[i * 3 + 1]}`);

        const allRingBlocks = F.levelBlocks(layout, L, camPlan);
        for (let b = 0; b < allRingBlocks.length; b += 2) {
          const bx = allRingBlocks[b], by = allRingBlocks[b + 1];
          if (emitted.has(`${bx},${by}`)) continue;
          checkedBlocks++;
          // Check every live clump in this culled block via CPU mirror of the vertex shader.
          for (let local = 0; local < F.BLOCK_CELLS * F.BLOCK_CELLS; local++) {
            const ix = bx + (local % F.BLOCK_CELLS) * ring.stride;
            const iy = by + Math.floor(local / F.BLOCK_CELLS) * ring.stride;
            const seed = F.cellSeed(ix, iy, salt);
            const [rx, ry] = F.cellRoot(layout, ix, iy, salt);
            const [sdf, g, _exp, a] = LT.sampleLawn(raster, rx, ry);
            if (!(sdf > 0 && a > 0)) continue;
            const rootY = g - 0.04, rootZ = -ry;
            const d = Math.hypot(rx - camLocal.x, rootY - camLocal.y, rootZ - camLocal.z);
            if (!F.ringOwns(ring, d)) continue;
            const keep = F.keepAt(d, layout.near);
            const scale = F.clumpScale(seed, d, layout.near, layout.far);
            if (scale <= 0) continue;
            const turn = F.cellTurn(ix, iy, salt);
            const cosT = Math.cos(turn), sinT = Math.sin(turn);
            const clumpH = F.cellHeight(ix, iy, salt) * a;
            const widen = Math.min(F.FIELD_MAX_WIDEN, 1 / Math.sqrt(Math.max(keep, 1e-8)));
            const gust = Math.sin(rx * .11 + rootZ * .07 + time * .8) + .4 * Math.sin(rootZ * .23 - rx * .09 - time * .57);
            const windH = look.x <= 2 ? look.x : 2 + (look.x - 2) * .5;
            const extraFuzz = Math.max(0, look.z - 1);
            const windX = wind.x * .28 * gust * windH * scale;
            const windZ = wind.y * .28 * gust * windH * scale;
            const fuzzH = extraFuzz * (.6 + .4 * Math.min(look.x, 2.5));
            const posArr = posAttr.array, shapeArr = shapeAttr.array, rootArr = rootAttr.array;

            for (let j = 0; j < posAttr.count; j++) {
              const p3 = j * 3, s4 = j * 4, r2 = j * 2;
              let tx = posArr[p3], ty = posArr[p3 + 1], tz = posArr[p3 + 2];
              const t = shapeArr[s4], bFrac = shapeArr[s4 + 1], bladeA = shapeArr[s4 + 2], baseLeanAttr = shapeArr[s4 + 3];
              const brox = rootArr[r2], broz = rootArr[r2 + 1];
              const baseLean = baseLeanAttr * t * t;
              const sa = Math.sin(bladeA), ca = Math.cos(bladeA);
              tx += (tx - brox - sa * baseLean) * (look.y - 1) + sa * baseLean * (look.z - 1);
              tz += (tz - broz - ca * baseLean) * (look.y - 1) + ca * baseLean * (look.z - 1);
              if (extraFuzz > 0) {
                const fuzzAngle = fract(seed * 17.3 + bFrac * 5.7) * 6.2831853;
                const fuzzMag = (.06 + .14 * fract(seed * 31.7 + bFrac * 11.3)) * t * t;
                tx += Math.cos(fuzzAngle) * fuzzMag * fuzzH;
                tz += Math.sin(fuzzAngle) * fuzzMag * fuzzH;
                ty *= look.x * (1 + (fract(seed * 13.1 + bFrac * 7.3) - .5) * .24 * extraFuzz);
              } else {
                ty *= look.x;
              }
              tx *= widen * scale; ty *= scale * clumpH; tz *= widen * scale;
              const cutLean = B.CUT_LEAN * t * t * (posArr[p3+1]/Math.max(t,1e-4)) * windH * clumpH * scale * cut;
              const wx = (cosT * tx + sinT * tz + windX * t * t - cutLean + rx) * FT;
              const wy = (ty * (1+(B.CUT_HEIGHT-1)*cut) + rootY) * FT;
              const wz = (-sinT * tx + cosT * tz + windZ * t * t + rootZ) * FT;
              vWorld.set(wx, wy, wz);
              if (frustum.containsPoint(vWorld)) {
                missed++;
                break;
              }
            }
          }
        }
      }
      assert.ok(checkedBlocks > 0, `${label}: expected culled blocks outside ortho frustum`);
      assert.equal(missed, 0, `${label}: ${missed} culled clumps had deformed vertices inside the view frustum`);
    }
  } finally {
    disposeObject(field.mesh);
    src.dispose();
  }
});

await test('yard_edits_reraster_in_place_preserving_level_meshes_and_rebuilding_moved_paver_joints', async () => {
  const k = kit();
  const plan = {
    units: 'ft',
    buildings: [],
    materials: {},
    site: {
      lot: square(0, 0, 90, 80),
      terraces: [{id: 'pad1', polygon: square(55, 10, 14), height: 2, blend: 5}],
      hardscape: [
        {id: 'pavers', kind: 'path', points: [[10, 62], [45, 62]], width: 4, pavers: {...PAVER_DEFAULTS}},
      ],
      beds: [{id: 'bed1', polygon: square(15, 15, 12, 10)}],
      edges: [{id: 'edge1', points: [[5, 5], [20, 5]]}],
      planting: [],
      furniture: [],
    },
  };
  const y1 = await Y.buildYard(plan, k, 'high');
  const f1 = y1.group.userData.grass;
  const levelsBefore = f1.levels.slice();
  const geosBefore = f1.levels.map(m => m.geometry);
  const blocksBefore = f1.levels.map(m => m.geometry.attributes.grassBlock);
  const texBefore = f1.levels[0].material.userData.grassUniforms.grassLawn.value;
  const edgeBefore = y1.group.children.find(o => o.isInstancedMesh && o.userData.yardPart === 'grass' && o.material.name === 'edge grass');
  assert.ok(f1.jointMesh, 'initial yard has paver joint mesh');
  assert.ok(edgeBefore, 'initial yard has edge grass mesh');
  assert.ok(LT.sampleLawn(f1.raster, 21, 20)[0] < 0, 'initial bed position cleared');
  assert.ok(LT.sampleLawn(f1.raster, 40, 35)[0] > 0, 'target bed position initially open');

  // 1. Move a bed: field levels, geometries, grassBlock attributes, texture object and edge mesh are preserved.
  const bedMoved = structuredClone(plan);
  bedMoved.site.beds[0].polygon = square(34, 30, 12, 10);
  const y2 = await Y.buildYard(bedMoved, k, 'high', {previous: y1.group});
  // Before adoptParts, y1 still owns its field and old raster (safe if cancelled).
  assert.equal(f1.mesh.parent, y1.group, 'field stays in previous yard until adoptParts');
  assert.ok(LT.sampleLawn(f1.raster, 21, 20)[0] < 0, 'previous raster untouched before adoptParts');

  y2.group.userData.adoptParts();
  const f2 = y2.group.userData.grass;
  assert.equal(f2, f1, 'field host reused on bed move');
  assert.equal(f2.mesh.parent, y2.group, 'field mesh adopted into new yard');
  assert.equal(f2.levels.length, levelsBefore.length);
  for (let i = 0; i < levelsBefore.length; i++) {
    assert.equal(f2.levels[i], levelsBefore[i], `level ${i} mesh is the same object`);
    assert.equal(f2.levels[i].geometry, geosBefore[i], `level ${i} geometry is the same object`);
    assert.equal(f2.levels[i].geometry.attributes.grassBlock, blocksBefore[i], `level ${i} grassBlock is the same object`);
  }
  assert.equal(f2.levels[0].material.userData.grassUniforms.grassLawn.value, texBefore, 'DataTexture updated in place');
  assert.ok(LT.sampleLawn(f2.raster, 21, 20)[0] > 0, 'old bed position regrows grass');
  assert.ok(LT.sampleLawn(f2.raster, 40, 35)[0] < 0, 'new bed position clears grass');
  const edgeAfterBed = y2.group.children.find(o => o.isInstancedMesh && o.userData.yardPart === 'grass' && o.material.name === 'edge grass');
  assert.equal(edgeAfterBed, edgeBefore, 'unchanged edge grass mesh reused');
  const keep2 = new Set(y2.group.userData.materials.values());
  y1.group.userData.releasePlants(keep2);
  disposeObject(y1.group, {keepMaterials: keep2});

  // 2. Move the paver path: field levels are STILL preserved, while jointMesh is rebuilt at the new path.
  const baseBladeGeo = f1.levels[0].geometry.userData.grassBaseGeometry;
  let levelMeshDisposes = 0, levelGeoDisposes = 0, baseBladeGeoDisposes = 0, texDisposes = 0;
  for (let i = 0; i < levelsBefore.length; i++) {
    levelsBefore[i].addEventListener('dispose', () => { levelMeshDisposes++; });
    geosBefore[i].addEventListener('dispose', () => { levelGeoDisposes++; });
  }
  baseBladeGeo.addEventListener('dispose', () => { baseBladeGeoDisposes++; });
  texBefore.addEventListener('dispose', () => { texDisposes++; });

  const jointBeforeMove = f2.jointMesh;
  let jointMoveDisposes = 0, jointMoveMatDisposes = 0;
  jointBeforeMove.addEventListener('dispose', () => { jointMoveDisposes++; });
  jointBeforeMove.material.addEventListener('dispose', () => { jointMoveMatDisposes++; });
  const paverMoved = structuredClone(bedMoved);
  paverMoved.site.hardscape[0].points = [[10, 48], [45, 48]];
  const y3 = await Y.buildYard(paverMoved, k, 'high', {previous: y2.group});
  y3.group.userData.adoptParts();
  const f3 = y3.group.userData.grass;
  assert.equal(f3, f1, 'field host still reused on paver move');
  for (let i = 0; i < levelsBefore.length; i++) {
    assert.equal(f3.levels[i], levelsBefore[i], `level ${i} mesh preserved on paver move`);
    assert.equal(f3.levels[i].geometry, geosBefore[i], `level ${i} geometry preserved on paver move`);
    assert.equal(f3.levels[i].geometry.attributes.grassBlock, blocksBefore[i], `level ${i} grassBlock preserved on paver move`);
  }
  assert.ok(f3.jointMesh && f3.jointMesh !== jointBeforeMove, 'jointMesh rebuilt when paver path moves');
  assert.equal(f3.jointMesh.parent, f3.mesh, 'rebuilt jointMesh attached to field group');
  assert.equal(jointBeforeMove.parent, null, 'old jointMesh detached from field group');
  assert.equal(jointMoveDisposes, 1, 'old jointMesh emits exactly one dispose event when replaced');
  assert.equal(jointBeforeMove.userData.disposed, true, 'old jointMesh marked disposed when replaced');
  // Verify new joint positions sit along y = 48 (three z = -48).
  const jmArr = f3.jointMesh.instanceMatrix.array;
  for (let i = 0; i < f3.jointMesh.count; i++) {
    const jy = -jmArr[i * 16 + 14];
    assert.ok(jy > 45 && jy < 51, `rebuilt joint clump at y=${jy} should follow moved path at y=48`);
  }
  const keep3 = new Set(y3.group.userData.materials.values());
  y2.group.userData.releasePlants(keep3);
  disposeObject(y2.group, {keepMaterials: keep3});
  assert.equal(jointMoveDisposes, 1, 'old jointMesh dispose count stays 1 after previous yard release');
  assert.equal(jointMoveMatDisposes, 1, 'old jointMesh material disposed on previous yard release');
  assert.equal(levelMeshDisposes, 0, 'live level meshes not disposed on paver move');
  assert.equal(levelGeoDisposes, 0, 'live level geometries not disposed on paver move');
  assert.equal(baseBladeGeoDisposes, 0, 'shared blade geometry not disposed on paver move');
  assert.equal(texDisposes, 0, 'live lawn texture not disposed on paver move');

  // 2b. Remove the last grass-joint path altogether: old jointMesh is disposed and live level resources survive.
  const jointBeforeRemove = f3.jointMesh;
  let jointRemoveDisposes = 0, jointRemoveMatDisposes = 0;
  jointBeforeRemove.addEventListener('dispose', () => { jointRemoveDisposes++; });
  jointBeforeRemove.material.addEventListener('dispose', () => { jointRemoveMatDisposes++; });
  const paverRemoved = structuredClone(paverMoved);
  paverRemoved.site.hardscape = [];
  const y3b = await Y.buildYard(paverRemoved, k, 'high', {previous: y3.group});
  y3b.group.userData.adoptParts();
  const f3b = y3b.group.userData.grass;
  assert.equal(f3b, f1, 'field host still reused when last grass-joint path is removed');
  assert.equal(f3b.jointMesh, null, 'jointMesh cleared when last grass-joint path is removed');
  assert.equal(f3b.jointInstances, 0, 'jointInstances cleared when last grass-joint path is removed');
  assert.equal(f3b.tiles.length, levelsBefore.length, 'tiles list drops removed jointMesh');
  assert.equal(jointBeforeRemove.parent, null, 'removed jointMesh detached from field group');
  assert.equal(jointRemoveDisposes, 1, 'removed jointMesh emits exactly one dispose event');
  assert.equal(jointBeforeRemove.userData.disposed, true, 'removed jointMesh marked disposed');
  const keep3b = new Set(y3b.group.userData.materials.values());
  y3.group.userData.releasePlants(keep3b);
  disposeObject(y3.group, {keepMaterials: keep3b});
  assert.equal(jointRemoveDisposes, 1, 'removed jointMesh dispose count stays 1 after previous yard release');
  assert.equal(jointRemoveMatDisposes, 1, 'removed jointMesh material disposed on previous yard release');
  assert.equal(levelMeshDisposes, 0, 'live level meshes not disposed when joints removed');
  assert.equal(levelGeoDisposes, 0, 'live level geometries not disposed when joints removed');
  assert.equal(baseBladeGeoDisposes, 0, 'shared blade geometry not disposed when joints removed');
  assert.equal(texDisposes, 0, 'live lawn texture not disposed when joints removed');

  // 3. Grow the lot box beyond the field layout: cleanly rebuilds the field.
  const lotGrown = structuredClone(paverRemoved);
  lotGrown.site.lot = square(0, 0, 140, 120);
  const y4 = await Y.buildYard(lotGrown, k, 'high', {previous: y3b.group});
  y4.group.userData.adoptParts();
  assert.notEqual(y4.group.userData.grass.levels[0], levelsBefore[0], 'growing lot box rebuilds field');
  const keep4 = new Set(y4.group.userData.materials.values());
  y3b.group.userData.releasePlants(keep4);
  disposeObject(y3b.group, {keepMaterials: keep4});
  y4.group.userData.releasePlants();
  disposeObject(y4.group);
});

await test('staged_raster_reconciles_hidden_pads_changed_before_adoption', async () => {
  const k = kit();
  const plan = {
    units: 'ft',
    buildings: [],
    materials: {},
    site: {
      lot: square(0, 0, 70, 60),
      terraces: [{id: 'pad', polygon: square(42, 12, 14, 14), height: 2, blend: 5}],
      beds: [{id: 'bed', polygon: square(10, 10, 12, 10)}],
      hardscape: [],
      edges: [],
      planting: [],
      furniture: [],
    },
  };
  const y1 = await Y.buildYard(plan, k, 'high');
  const f1 = y1.group.userData.grass;
  const levelsBefore = f1.levels.slice();
  const tex = f1.levels[0].material.userData.grassUniforms.grassLawn.value;
  // Pad centre is (49, 19); initial bed centre (16, 15); moved bed centre (16, 40).
  assert.ok(LT.sampleLawn(f1.raster, 49, 19)[0] > 0, 'pad centre starts open');
  assert.ok(LT.sampleLawn(f1.raster, 16, 15)[0] < 0, 'initial bed cleared');
  assert.ok(LT.sampleLawn(f1.raster, 16, 40)[0] > 0, 'target bed open');

  // (a) Stage a bed move, hide terrace pad before adoption, then adopt.
  const movedA = structuredClone(plan);
  movedA.site.beds[0].polygon = square(10, 35, 12, 10);
  const y2 = await Y.buildYard(movedA, k, 'high', {previous: y1.group});
  f1.setHiddenPads(['pad']);
  assert.ok(LT.sampleLawn(f1.raster, 49, 19)[0] < 0, 'live field hides pad while staged');
  assert.ok(LT.sampleLawn(f1.raster, 16, 15)[0] < 0, 'live field keeps old bed until adoption');

  y2.group.userData.adoptParts();
  const f2 = y2.group.userData.grass;
  assert.equal(f2, f1, 'field host reused on hide-during-staging adoption');
  for (let i = 0; i < levelsBefore.length; i++) assert.equal(f2.levels[i], levelsBefore[i], `level ${i} mesh identity preserved`);
  assert.equal(f2.levels[0].material.userData.grassUniforms.grassLawn.value, tex, 'lawn texture identity preserved');
  assert.deepEqual(f2.hiddenPads, ['pad'], 'hiddenPads remains [pad]');
  assert.ok(LT.sampleLawn(f2.raster, 49, 19)[0] < 0, 'adopted raster keeps pad centre hidden (R < 0)');
  assert.ok(LT.sampleLawn(f2.raster, 16, 15)[0] > 0, 'adopted raster regrows old bed');
  assert.ok(LT.sampleLawn(f2.raster, 16, 40)[0] < 0, 'adopted raster clears new bed');
  const vAfterA = tex.version;
  f2.setHiddenPads(['pad']);
  assert.equal(tex.version, vAfterA, 'unchanged setHiddenPads after (a) does not bump texture version');
  assert.ok(LT.sampleLawn(f2.raster, 49, 19)[0] < 0, 'pad centre stays R < 0 after unchanged setHiddenPads');
  const keep2 = new Set(y2.group.userData.materials.values());
  y1.group.userData.releasePlants(keep2);
  disposeObject(y1.group, {keepMaterials: keep2});

  // (b) Pad is already hidden; stage a bed move, show pad before adoption, then adopt.
  const movedB = structuredClone(movedA);
  movedB.site.beds[0].polygon = square(10, 10, 12, 10);
  const y3 = await Y.buildYard(movedB, k, 'high', {previous: y2.group});
  f2.setHiddenPads([]);
  assert.ok(LT.sampleLawn(f2.raster, 49, 19)[0] > 0, 'live field shows pad while staged');
  assert.ok(LT.sampleLawn(f2.raster, 16, 40)[0] < 0, 'live field keeps previous bed until adoption');

  y3.group.userData.adoptParts();
  const f3 = y3.group.userData.grass;
  assert.equal(f3, f1, 'field host reused on show-during-staging adoption');
  for (let i = 0; i < levelsBefore.length; i++) assert.equal(f3.levels[i], levelsBefore[i], `level ${i} mesh identity preserved`);
  assert.equal(f3.levels[0].material.userData.grassUniforms.grassLawn.value, tex, 'lawn texture identity preserved');
  assert.deepEqual(f3.hiddenPads, [], 'hiddenPads remains []');
  assert.ok(LT.sampleLawn(f3.raster, 49, 19)[0] > 0, 'adopted raster restores pad centre open (R > 0)');
  assert.ok(LT.sampleLawn(f3.raster, 16, 15)[0] < 0, 'adopted raster clears moved-back bed');
  assert.ok(LT.sampleLawn(f3.raster, 16, 40)[0] > 0, 'adopted raster regrows vacated bed');
  const vAfterB = tex.version;
  f3.setHiddenPads([]);
  assert.equal(tex.version, vAfterB, 'unchanged setHiddenPads after (b) does not bump texture version');
  assert.ok(LT.sampleLawn(f3.raster, 49, 19)[0] > 0, 'pad centre stays R > 0 after unchanged setHiddenPads');
  const keep3 = new Set(y3.group.userData.materials.values());
  y2.group.userData.releasePlants(keep3);
  disposeObject(y2.group, {keepMaterials: keep3});

  // Cancellation safety: abandoning a staged build after toggling visibility leaves live field intact.
  const cancelledPlan = structuredClone(movedB);
  cancelledPlan.site.beds[0].polygon = square(10, 35, 12, 10);
  const yCancelled = await Y.buildYard(cancelledPlan, k, 'high', {previous: y3.group});
  f3.setHiddenPads(['pad']);
  const keepLive = new Set(y3.group.userData.materials.values());
  yCancelled.group.userData.releasePlants(keepLive);
  disposeObject(yCancelled.group, {keepMaterials: keepLive});
  assert.equal(f3.mesh.parent, y3.group, 'live field still parented to y3 after cancelled staging');
  assert.ok(LT.sampleLawn(f3.raster, 49, 19)[0] < 0, 'live field keeps hidden pad after cancelled staging');
  assert.ok(LT.sampleLawn(f3.raster, 16, 15)[0] < 0, 'live field keeps y3 bed after cancelled staging');
  assert.ok(LT.sampleLawn(f3.raster, 16, 40)[0] > 0, 'cancelled bed never applied to live field');

  y3.group.userData.releasePlants();
  disposeObject(y3.group);
});

await test('ground_lawn_colour_matches_blade_mean_across_default_species_and_tints', async () => {
  const {installSeasons} = await import(file('static/twin/sky/seasons.js'));
  const {createUnlit} = await import(file('static/twin/unlit.js'));
  const C = B.LAWN_SHADE_CONSTANTS;
  assert.ok(C && typeof B.groundLawnFactor === 'function' && typeof B.bladeMeanFactor === 'function' && typeof B.lawnPatchWave === 'function',
    'yard_grass exports shared ground/blade colour constants and helpers');

  const cases = [
    {label: 'default_bluegrass', look: {}},
    {label: 'tall_fescue_amber', look: {type: 'tall_fescue', tint: '#b89030', tint_amount: 0.45, variation: 1.4}},
    {label: 'centipede_cool', look: {type: 'centipede', tint: '#2a5c38', tint_amount: 0.6, variation: 0.7}},
    {label: 'zero_variation', look: {type: 'perennial_ryegrass', tint: '#88aa44', tint_amount: 0.3, variation: 0}},
  ];
  const baseHex = '#58783b';
  const k = kit();
  k.materials.lawn = {color: baseHex};
  const basePlan = make();
  const yHigh = await Y.buildYard(basePlan, k, 'high');
  const scene = new THREE.Scene();
  scene.add(yHigh.group);
  const seasons = installSeasons(scene);
  const weather = installWeatherSurface(scene);
  seasons.prepare();
  weather.prepare();
  try {
    const field = yHigh.group.userData.grass;
    const bladeMat = field.levels[0].material;
    const groundMats = [];
    const seen = new Set();
    yHigh.group.traverse(o => {
      if (o.isMesh && o.material?.userData?.lawnGroundUniforms && !seen.has(o.material)) {
        seen.add(o.material);
        groundMats.push(o.material);
      }
    });
    assert.ok(groundMats.length >= 2, `expected terrain and outer ground lawn materials, got ${groundMats.length}`);

    // Verify compiled ground shader adds zero samplers and keeps seasons + weather hooks intact.
    for (const gm of groundMats) {
      const sh = compile(gm, 'standard');
      assert.ok(sh.vertexShader.includes('vLawnPlan'), 'ground vertex shader passes plan coordinates');
      assert.ok(sh.fragmentShader.includes('uniform vec4 lawnGround;'), 'ground fragment shader uses lawnGround uniform');
      assert.ok(sh.fragmentShader.includes('seasonLawn('), 'season dormancy hook still runs on ground lawn');
      assert.ok(sh.fragmentShader.includes('WEATHER_SURFACE_LAWN'), 'weather wetness/snow hook still runs on ground lawn');
      const addedSamplers = (sh.fragmentShader.match(/uniform\s+sampler\w+\s+lawn\w+/gi) || []);
      assert.equal(addedSamplers.length, 0, 'ground lawn hook adds zero texture samplers');
    }

    // Verify Unlit mode inherits ground lawn colour matching.
    const unlit = createUnlit();
    unlit.apply(yHigh.group);
    try {
      let unlitGround = null;
      yHigh.group.traverse(o => {
        if (!unlitGround && o.isMesh && o.material?.isMeshMatcapMaterial && o.material.userData?.unlitSource?.userData?.lawnGroundUniforms) {
          unlitGround = o.material;
        }
      });
      assert.ok(unlitGround, 'unlit mode wraps ground lawn material');
      const uSh = compile(unlitGround, 'matcap');
      assert.ok(uSh.fragmentShader.includes('uniform vec4 lawnGround;'), 'unlit ground shader applies lawnGround colour');
      assert.equal(uSh.uniforms.lawnGround, unlitGround.userData.unlitSource.userData.lawnGroundUniforms.lawnGround);
    } finally {
      unlit.restore();
      unlit.dispose();
    }

    const bladeShader = compile(bladeMat, 'standard');
    assert.ok(bladeShader.fragmentShader.includes('lawnGroundCol'), 'blade fragment shader blends toward lawnGroundCol');

    // Parse vec3(a,b,c) literals independently from each compiled shader so ground and blade
    // colour math are evaluated from their own GLSL sources without calling shared helpers.
    const parseVec3 = (src, re, label) => {
      const m = src.match(re);
      assert.ok(m, `missing GLSL pattern for ${label}`);
      return [Number(m[1]), Number(m[2]), Number(m[3])];
    };
    const mix3 = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
    const max3 = (a, lo) => [Math.max(a[0], lo), Math.max(a[1], lo), Math.max(a[2], lo)];
    const mul3 = (a, b) => [a[0] * b[0], a[1] * b[1], a[2] * b[2]];
    const smoothstep = (e0, e1, v) => {
      const t = Math.max(0, Math.min(1, (v - e0) / (e1 - e0)));
      return t * t * (3 - 2 * t);
    };
    const fract = v => v - Math.floor(v);

    const buildGroundEval = sh => {
      const waveM = sh.fragmentShader.match(/float lawnWave = \.5 \+ \.5 \* sin\(vLawnPlan\.x \* ([0-9.]+) \+ sin\(vLawnPlan\.y \* ([0-9.]+)\) \* ([0-9.]+)\);/);
      assert.ok(waveM, 'ground shader wave expression');
      const [wx, wy, wa] = [Number(waveM[1]), Number(waveM[2]), Number(waveM[3])];
      const patchM = sh.fragmentShader.match(/vec3 lawnPatch = mix\(vec3\(([^,]+),([^,]+),([^)]+)\), vec3\(([^,]+),([^,]+),([^)]+)\), lawnWave\);/);
      assert.ok(patchM, 'ground shader lawnPatch');
      const patchLo = [Number(patchM[1]), Number(patchM[2]), Number(patchM[3])];
      const patchHi = [Number(patchM[4]), Number(patchM[5]), Number(patchM[6])];
      const patchMean = parseVec3(sh.fragmentShader, /vec3 lawnPatchMean = vec3\(([^,]+),([^,]+),([^)]+)\);/, 'ground patchMean');
      const bladeMean = parseVec3(sh.fragmentShader, /vec3 lawnBlade = mix\(vec3\(1\.0\), vec3\(([^,]+),([^,]+),([^)]+)\), lawnVarFade\);/, 'ground bladeMean');
      const tipGround = parseVec3(sh.fragmentShader, /vec3 lawnTip = mix\(vec3\(1\.0\), vec3\(([^,]+),([^,]+),([^)]+)\), lawnVarFade\);/, 'ground tipGround');
      assert.ok(sh.fragmentShader.includes('diffuseColor.rgb *= lawnGround.rgb * lawnPatch * lawnBlade * lawnTip;'), 'ground shader final product');
      return (x, z, baseRgb, lg) => {
        const wave = 0.5 + 0.5 * Math.sin(x * wx + Math.sin(z * wy) * wa);
        const rawPatch = mix3(patchLo, patchHi, wave);
        const v = Math.max(0, lg.w);
        const fade = Math.min(v, 1);
        const lawnPatch = mix3([1, 1, 1], max3(patchMean.map((m, i) => m + (rawPatch[i] - m) * v), 0.25), fade);
        const lawnBlade = mix3([1, 1, 1], bladeMean, fade);
        const lawnTip = mix3([1, 1, 1], tipGround, fade);
        const factor = mul3(mul3(lawnPatch, lawnBlade), lawnTip);
        return { factor, rgb: mul3(mul3(baseRgb, [lg.x, lg.y, lg.z]), factor) };
      };
    };

    const buildBladeEval = sh => {
      const waveM = sh.vertexShader.match(/vGrass = vec4\(grassShape\.xy, grassSeed, \.5\+\.5\*sin\(grassRoot\.x\*([0-9.]+)\+sin\(grassRoot\.z\*([0-9.]+)\)\*([0-9.]+)\)\);/);
      assert.ok(waveM, 'blade vertex shader wave expression');
      const [wx, wy, wa] = [Number(waveM[1]), Number(waveM[2]), Number(waveM[3])];
      const patchM = sh.fragmentShader.match(/vec3 lawnPatch = mix\(vec3\(([^,]+),([^,]+),([^)]+)\), vec3\(([^,]+),([^,]+),([^)]+)\), vGrass\.w\);/);
      assert.ok(patchM, 'blade shader lawnPatch');
      const patchLo = [Number(patchM[1]), Number(patchM[2]), Number(patchM[3])];
      const patchHi = [Number(patchM[4]), Number(patchM[5]), Number(patchM[6])];
      const bladeM = sh.fragmentShader.match(/vec3 lawnBlade = mix\(vec3\(([^,]+),([^,]+),([^)]+)\), vec3\(([^,]+),([^,]+),([^)]+)\), fract\(vGrass\.z\*7\.0\+vGrass\.y\*3\.3\)\);/);
      assert.ok(bladeM, 'blade shader lawnBlade');
      const bladeLo = [Number(bladeM[1]), Number(bladeM[2]), Number(bladeM[3])];
      const bladeHi = [Number(bladeM[4]), Number(bladeM[5]), Number(bladeM[6])];
      const tipM = sh.fragmentShader.match(/vec3 lawnTip = mix\(vec3\(([^,]+),([^,]+),([^)]+)\), vec3\(([^,]+),([^,]+),([^)]+)\), smoothstep\(0\.0, 1\.0, vGrass\.x\)\);/);
      assert.ok(tipM, 'blade shader lawnTip');
      const tipLo = [Number(tipM[1]), Number(tipM[2]), Number(tipM[3])];
      const tipHi = [Number(tipM[4]), Number(tipM[5]), Number(tipM[6])];
      const meansM = sh.fragmentShader.match(/vec3 lawnPatchMean = vec3\(([^,]+),([^,]+),([^)]+)\), lawnBladeMean = vec3\(([^,]+),([^,]+),([^)]+)\), lawnTipMean = vec3\(([^,]+),([^,]+),([^)]+)\);/);
      assert.ok(meansM, 'blade shader means');
      const patchMean = [Number(meansM[1]), Number(meansM[2]), Number(meansM[3])];
      const bladeMean = [Number(meansM[4]), Number(meansM[5]), Number(meansM[6])];
      const tipMean = [Number(meansM[7]), Number(meansM[8]), Number(meansM[9])];
      const tipGround = parseVec3(sh.fragmentShader, /vec3 lawnTipGround = mix\(vec3\(1\.0\), vec3\(([^,]+),([^,]+),([^)]+)\), lawnVarFade\);/, 'blade tipGround');
      assert.ok(sh.fragmentShader.includes('vec3 lawnGroundCol = lawnPatch * lawnBladeGround * lawnTipGround;'), 'blade shader lawnGroundCol');
      assert.ok(sh.fragmentShader.includes('diffuseColor.rgb *= mix(lawn * lawnPatch * lawnBlade * lawnTip, lawnUncut * lawnGroundCol, vGrassUv.z);'), 'blade shader far blend retains uncut ground colour');
      return (x, z, tintRgb, speciesRgb, variation, farBlend, vGrassX = 0.5, vGrassY = 0.3, vGrassZ = 0.4) => {
        const wave = 0.5 + 0.5 * Math.sin(x * wx + Math.sin(z * wy) * wa);
        const rawPatch = mix3(patchLo, patchHi, wave);
        const rawBlade = mix3(bladeLo, bladeHi, fract(vGrassZ * 7.0 + vGrassY * 3.3));
        const rawTip = mix3(tipLo, tipHi, smoothstep(0, 1, vGrassX));
        const v = Math.max(0, variation);
        const fade = Math.min(v, 1);
        const lawnPatch = mix3([1, 1, 1], max3(patchMean.map((m, i) => m + (rawPatch[i] - m) * v), 0.25), fade);
        const lawnBladeGround = mix3([1, 1, 1], bladeMean, fade);
        const lawnTipGround = mix3([1, 1, 1], tipGround, fade);
        const lawnBlade = mix3([1, 1, 1], max3(bladeMean.map((m, i) => m + (rawBlade[i] - m) * v), 0.25), fade);
        const lawnTip = mix3([1, 1, 1], max3(tipMean.map((m, i) => m + (rawTip[i] - m) * v), 0.08), fade);
        const nearCol = mul3(mul3(lawnPatch, lawnBlade), lawnTip);
        const groundCol = mul3(mul3(lawnPatch, lawnBladeGround), lawnTipGround);
        const factor = mix3(nearCol, groundCol, farBlend);
        return { factor, rgb: mul3(mul3(tintRgb, speciesRgb), factor) };
      };
    };

    const evalBlade = buildBladeEval(bladeShader);
    const groundEvals = groundMats.map(gm => ({ gm, evalGround: buildGroundEval(compile(gm, 'standard')) }));

    for (const {label, look} of cases) {
      const p = structuredClone(basePlan);
      p.site.look = Object.keys(look).length ? {lawn: look} : {};
      L.applyYardLook(yHigh.group, p);
      const resolved = L.resolvedLook('lawn', look);
      const species = S.grassSpecies(resolved.type);
      const wantTint = new THREE.Color(baseHex);
      if (resolved.tint && resolved.tint_amount > 0) wantTint.lerp(new THREE.Color(resolved.tint), resolved.tint_amount);

      // Blade and ground uniforms carry the exact same species colour, tint and variation.
      assert.deepEqual(bladeMat.userData.grassUniforms.grassSpecies.value.toArray(), species.colour, `${label}: blade species`);
      assert.ok(Math.abs(bladeMat.userData.grassUniforms.grassTint.value.r - wantTint.r) < 1e-5, `${label}: blade tint r`);
      assert.ok(Math.abs(bladeMat.userData.grassUniforms.grassTint.value.g - wantTint.g) < 1e-5, `${label}: blade tint g`);
      assert.ok(Math.abs(bladeMat.userData.grassUniforms.grassTint.value.b - wantTint.b) < 1e-5, `${label}: blade tint b`);

      const bTint = bladeMat.userData.grassUniforms.grassTint.value;
      const bSp = bladeMat.userData.grassUniforms.grassSpecies.value;
      const bVar = bladeMat.userData.grassUniforms.grassLook.value.w;
      assert.equal(bVar, resolved.variation, `${label}: blade variation`);

      for (const {gm, evalGround} of groundEvals) {
        const lg = gm.userData.lawnGroundUniforms.lawnGround.value;
        assert.deepEqual([lg.x, lg.y, lg.z], species.colour, `${label}: ground species`);
        assert.equal(lg.w, resolved.variation, `${label}: ground variation`);
        assert.ok(Math.abs(gm.color.r - wantTint.r) < 1e-5 && Math.abs(gm.color.g - wantTint.g) < 1e-5 && Math.abs(gm.color.b - wantTint.b) < 1e-5,
          `${label}: ground tint matches blade tint`);

        // Independently evaluate ground GLSL and blade GLSL (at far endpoint vGrassUv.z = 1)
        // across multiple world positions and blade coordinates.
        for (const [x, z] of [[0, 0], [25, -18], [72, -40], [-15, 22]]) {
          const gOut = evalGround(x, z, [gm.color.r, gm.color.g, gm.color.b], lg);
          for (const [vx, vy, vz] of [[0.0, 0.1, 0.2], [0.5, 0.5, 0.5], [1.0, 0.85, 0.9]]) {
            const bFar = evalBlade(x, z, [bTint.r, bTint.g, bTint.b], [bSp.x, bSp.y, bSp.z], bVar, 1.0, vx, vy, vz);
            for (let ch = 0; ch < 3; ch++) {
              assert.ok(Math.abs(gOut.rgb[ch] - bFar.rgb[ch]) < 1e-6,
                `${label} at (${x},${z}) blade(${vx},${vy},${vz}) ch=${ch}: ground=${gOut.rgb[ch]} vs bladeFar=${bFar.rgb[ch]}`);
            }
          }
          // Near blades retain root-to-tip shading variation when variation > 0.
          if (resolved.variation > 0) {
            const bRoot = evalBlade(x, z, [bTint.r, bTint.g, bTint.b], [bSp.x, bSp.y, bSp.z], bVar, 0.0, 0.0, 0.3, 0.4);
            const bTip = evalBlade(x, z, [bTint.r, bTint.g, bTint.b], [bSp.x, bSp.y, bSp.z], bVar, 0.0, 1.0, 0.3, 0.4);
            assert.ok(bTip.rgb[1] > bRoot.rgb[1], `${label} at (${x},${z}): near blade tip brighter than root`);
          }
          // At variation=0, both shaders produce unity factor [1, 1, 1].
          if (resolved.variation === 0) {
            const bFarZero = evalBlade(x, z, [bTint.r, bTint.g, bTint.b], [bSp.x, bSp.y, bSp.z], bVar, 1.0);
            assert.deepEqual(gOut.factor, [1, 1, 1], `${label}: ground zero variation factor is unity`);
            assert.deepEqual(bFarZero.factor, [1, 1, 1], `${label}: blade far zero variation factor is unity`);
          }
        }
      }
    }
  } finally {
    weather.dispose();
    seasons.dispose();
    yHigh.group.userData.releasePlants();
    disposeObject(yHigh.group);
  }

  // Low tier stays tint-only (no ground lawn shader hook).
  const yLow = await Y.buildYard(basePlan, k, 'low');
  try {
    let lowHooked = 0;
    yLow.group.traverse(o => { if (o.isMesh && o.material?.userData?.lawnGroundUniforms) lowHooked++; });
    assert.equal(lowHooked, 0, 'low tier keeps tint-only lawn without ground shader hook');
  } finally {
    yLow.group.userData.releasePlants();
    disposeObject(yLow.group);
  }
});

await test('blade_far_roughness_follows_ground_material_and_roughness_map_without_extra_samplers', async () => {
  const k = kit();
  k.materials.lawn = {color: '#58783b', roughness: 0.2};
  const plan = make();
  plan.site.hardscape.push({id: 'paver-walk', kind: 'path', points: [[15, 86], [55, 86]], width: 5, pavers: {...PAVER_DEFAULTS}});
  const y = await Y.buildYard(plan, k, 'high');
  try {
    const field = y.group.userData.grass;
    const source = y.group.userData.grassSourceMaterial;
    assert.ok(field.levels.length > 0 && field.jointMesh, 'high yard has GPU levels and paver joints');
    assert.equal(source.roughness, 0.2, 'lawn source material uses custom roughness 0.2');
    const baseFragSamplers = (THREE.ShaderLib.standard.fragmentShader.match(/uniform\s+sampler\w+\s+\w+/g) || []).length;

    // Every GPU field level and the paver-joint mesh converge to 0.2 via grassGroundRoughness.
    for (const [i, tile] of field.tiles.entries()) {
      const m = tile.material;
      const u = m.userData.grassUniforms;
      assert.equal(u.grassGroundRoughness.value, 0.2, `tile ${i}: initial far roughness target is 0.2`);
      const sh = compile(m, 'standard');
      assert.equal(sh.uniforms.grassGroundRoughness, u.grassGroundRoughness, `tile ${i}: compiled uniform linked`);
      assert.ok(sh.fragmentShader.includes('uniform float grassGroundRoughness;'), `tile ${i}: declares grassGroundRoughness`);
      assert.ok(sh.fragmentShader.includes('roughnessFactor = mix(mix(.96, .53, vGrass.x), grassGroundRoughness, vGrassUv.z);'),
        `tile ${i}: blends roughnessFactor to grassGroundRoughness`);
      assert.ok(!sh.fragmentShader.includes('mix(mix(.96, .53, vGrass.x), .85, vGrassUv.z)'),
        `tile ${i}: no hardcoded 0.85 roughness target`);
      const fragSamplers = sh.fragmentShader.match(/uniform\s+sampler\w+\s+\w+/g) || [];
      assert.equal(fragSamplers.length, baseFragSamplers + 1, `tile ${i}: only grassMap sampler added to fragment shader`);
      const grassSamplers = (sh.vertexShader + '\n' + sh.fragmentShader).match(/uniform\s+sampler\w+\s+grass\w+/g) || [];
      assert.deepEqual(grassSamplers.sort(), tile.userData.grassField
        ? ['uniform sampler2D grassLawn', 'uniform sampler2D grassMap']
        : ['uniform sampler2D grassMap'],
        `tile ${i}: blade sampler count unchanged`);
    }

    // Live parameter updates sync grassGroundRoughness via uniform update only (no recompile / key change).
    const bladeMat = field.levels[0].material;
    const keyBefore = bladeMat.customProgramCacheKey();
    const versionBefore = bladeMat.version;
    const fragBefore = compile(bladeMat, 'standard').fragmentShader;

    source.roughness = 0.65;
    source.dispatchEvent({type: 'materialparamschange'});
    for (const tile of field.tiles) {
      assert.equal(tile.material.userData.grassUniforms.grassGroundRoughness.value, 0.65, 'live scalar sync');
    }
    assert.equal(bladeMat.customProgramCacheKey(), keyBefore, 'program key unchanged on roughness update');
    assert.equal(bladeMat.version, versionBefore, 'material version unchanged (no recompile)');
    assert.equal(compile(bladeMat, 'standard').fragmentShader, fragBefore, 'shader source unchanged');

    // Unloaded roughnessMap falls back to scalar roughness until image data is available.
    const pendingMap = new THREE.Texture();
    source.roughnessMap = pendingMap;
    source.dispatchEvent({type: 'materialparamschange'});
    assert.equal(bladeMat.userData.grassUniforms.grassGroundRoughness.value, 0.65, 'falls back to scalar while image missing');

    // Loaded roughnessMap multiplies by its mean green channel (computed once on CPU and cached per image).
    const pixels = new Uint8Array([255, 102, 0, 255, 0, 153, 255, 255]); // green mean = (102+153)/(2*255) = 0.5
    const roughMap = new THREE.DataTexture(pixels, 2, 1);
    source.roughness = 0.8;
    source.roughnessMap = roughMap;
    source.dispatchEvent({type: 'materialparamschange'});
    for (const tile of field.tiles) {
      assert.ok(Math.abs(tile.material.userData.grassUniforms.grassGroundRoughness.value - 0.4) < 1e-6,
        'effective roughness multiplies scalar by roughnessMap mean green channel');
    }
    // Mutating underlying bytes without replacing image object proves the mean was cached once per image.
    pixels[1] = 255;
    assert.ok(Math.abs(B.roughnessMapMeanGreen(roughMap) - 0.5) < 1e-6, 'roughnessMap mean green cached per image');

    // Clearing roughnessMap returns cleanly to scalar roughness without recompile.
    source.roughnessMap = null;
    source.roughness = 0.2;
    source.dispatchEvent({type: 'materialparamschange'});
    assert.equal(bladeMat.userData.grassUniforms.grassGroundRoughness.value, 0.2, 'returns to scalar roughness');
    assert.equal(bladeMat.customProgramCacheKey(), keyBefore, 'program key still unchanged');
    assert.equal(bladeMat.version, versionBefore, 'material version still unchanged');
    pendingMap.dispose();
    roughMap.dispose();
  } finally {
    y.group.userData.releasePlants();
    disposeObject(y.group);
  }
});

await test('blade_scale_and_colour_weight_reach_ground_state_by_far_continuously', () => {
  assert.equal(typeof B.bladeFarBlend, 'function', 'yard_grass exports bladeFarBlend');
  const src = lawnMat();
  const field = B.buildGrass(make(), kit(), 'high', src);
  try {
    const vs = compile(field.levels[0].material, 'standard').vertexShader;
    assert.ok(vs.includes('grassFarBlend'), 'blade vertex shader computes grassFarBlend');

    for (const [tier, {near, far}] of Object.entries(F.FIELD_TIERS)) {
      const step = 0.02;
      // 1. Colour/normal ground blend weight: 0 near camera, reaches 1 by far, smooth and monotone.
      assert.equal(B.bladeFarBlend(0, near, far), 0, `${tier}: blend is 0 at d=0`);
      assert.equal(B.bladeFarBlend(near, near, far), 0, `${tier}: blend is 0 at d=near`);
      assert.equal(B.bladeFarBlend(far, near, far), 1, `${tier}: blend reaches 1 by far`);
      assert.equal(B.bladeFarBlend(far + 10, near, far), 1, `${tier}: blend stays 1 past far`);
      let prevBlend = 0;
      for (let d = step; d <= far + 10; d += step) {
        const b = B.bladeFarBlend(d, near, far);
        assert.ok(b >= prevBlend - 1e-12, `${tier}: blend non-decreasing at d=${d}`);
        assert.ok(b - prevBlend < 0.005, `${tier}: blend step too large at d=${d}: ${b - prevBlend}`);
        prevBlend = b;
      }

      // 2. Per-clump scale: continuous in distance (no pops), reaches 0 by far for every seed.
      for (const seed of [0.001, 0.01, 0.05, 0.15, 0.35, 0.6, 0.9]) {
        assert.equal(F.clumpScale(seed, far, near, far), 0, `${tier} seed=${seed}: scale is 0 at far`);
        assert.equal(F.clumpScale(seed, far + 10, near, far), 0, `${tier} seed=${seed}: scale stays 0 past far`);
        let prevScale = F.clumpScale(seed, 0, near, far);
        for (let d = step; d <= far + 10; d += step) {
          const s = F.clumpScale(seed, d, near, far);
          assert.ok(s <= prevScale + 1e-12, `${tier} seed=${seed}: scale non-increasing at d=${d}`);
          assert.ok(prevScale - s < 0.03, `${tier} seed=${seed}: scale step too large at d=${d}: ${prevScale - s}`);
          prevScale = s;
        }
      }
    }
  } finally {
    disposeObject(field.mesh);
    src.dispose();
  }
});

await test('late_kit_roughness_map_and_clear_sync_blade_roughness_without_recompile', async () => {
  const origLoad = THREE.TextureLoader.prototype.load;
  const origSetTimeout = globalThis.setTimeout;
  const origClearTimeout = globalThis.clearTimeout;
  const requests = [];
  const timers = new Map();
  let nextTimer = 100000;
  THREE.TextureLoader.prototype.load = function(url, onLoad, onProgress, onError) {
    const tex = new THREE.Texture();
    requests.push({url, tex, onLoad, onError});
    return tex;
  };
  globalThis.setTimeout = (fn, ms, ...args) => {
    if (ms >= 1000) {
      const id = ++nextTimer;
      timers.set(id, () => fn(...args));
      return id;
    }
    return origSetTimeout(fn, ms, ...args);
  };
  globalThis.clearTimeout = id => {
    if (!timers.delete(id)) origClearTimeout(id);
  };

  const flush = async () => {
    for (let i = 0; i < 12; i++) await Promise.resolve();
  };

  let source = null, field = null, roughTex = null, disposedSrc = null;
  try {
    const assetId = 'late_lawn_test';
    const k = kit();
    k.materials.lawn = {asset: assetId, color: '#58783b', roughness: 0.8};
    k.manifest[assetId] = {
      kind: 'material',
      source_id: 'leafy_grass',
      files: {
        'lawn_diff_1k.jpg': '',
        'lawn_nor_gl_1k.jpg': '',
        'lawn_rough_1k.jpg': '',
      },
    };
    source = kitMaterial('lawn', k, 'high');
    assert.equal(requests.length, 3, 'kitMaterial requests diff, normal and rough textures');
    const roughReq = requests.find(r => r.url.endsWith('/lawn_rough_1k.jpg'));
    const normReq = requests.find(r => r.url.endsWith('/lawn_nor_gl_1k.jpg'));
    const diffReq = requests.find(r => r.url.endsWith('/lawn_diff_1k.jpg'));
    assert.ok(roughReq && normReq && diffReq, 'captured all three kit texture requests');

    let paramsEvents = 0, attachedEvents = 0;
    source.addEventListener('materialparamschange', () => { paramsEvents++; });
    source.addEventListener('texturesattached', () => { attachedEvents++; });

    const plan = make();
    plan.site.hardscape.push({id: 'paver-late', kind: 'path', points: [[15, 86], [55, 86]], width: 5, pavers: {...PAVER_DEFAULTS}});
    field = B.buildGrass(plan, k, 'high', source);
    assert.ok(field.levels.length > 0 && field.jointMesh, 'built field levels and paver joint mesh');
    assert.equal(field.tiles.length, field.levels.length + 1, 'tiles includes every field level and joint mesh');

    const samplerList = m => {
      const sh = compile(m, 'standard');
      return {
        vs: (sh.vertexShader.match(/uniform\s+sampler\w+\s+\w+/g) || []).sort(),
        fs: (sh.fragmentShader.match(/uniform\s+sampler\w+\s+\w+/g) || []).sort(),
      };
    };
    const before = field.tiles.map(tile => ({
      key: tile.material.customProgramCacheKey(),
      version: tile.material.version,
      samplers: samplerList(tile.material),
    }));

    // Expire readiness before any texture arrives, after grassMaterial is attached.
    let readyResolved = false;
    source.userData.ready.then(() => { readyResolved = true; });
    await flush();
    assert.equal(readyResolved, false, 'readiness still pending before asset deadline');
    assert.equal(timers.size, 1, 'kitMaterial registered its asset deadline timer');
    for (const [id, fn] of [...timers]) { timers.delete(id); fn(); }
    await source.userData.ready;
    await flush();
    assert.equal(readyResolved, true, 'readiness resolved on deadline');
    assert.equal(source.roughnessMap, null, 'roughnessMap still null after readiness deadline');
    assert.notEqual(source.userData.assetFailed, true, 'deadline alone does not mark assetFailed');
    for (const [i, tile] of field.tiles.entries()) {
      assert.equal(tile.material.userData.grassUniforms.grassGroundRoughness.value, 0.8,
        `tile ${i}: holds scalar roughness before late map delivery`);
    }

    // Deliver the roughness DataTexture (green = 128) after readiness has already resolved.
    const roughPixels = new Uint8Array([0, 128, 0, 255, 0, 128, 0, 255]);
    roughTex = new THREE.DataTexture(roughPixels, 2, 1);
    roughReq.onLoad(roughTex);
    await flush();

    assert.ok(source.roughnessMap, 'late roughnessMap attached to kitMaterial');
    const expectedLate = B.effectiveGroundRoughness(source);
    assert.ok(Math.abs(expectedLate - 0.8 * (128 / 255)) < 1e-6,
      `effectiveGroundRoughness reflects green 128 map (got ${expectedLate})`);
    assert.equal(paramsEvents, 0, 'kitMaterial must not dispatch materialparamschange');
    assert.equal(attachedEvents, 1, 'kitMaterial dispatched texturesattached on late roughness attach');

    for (const [i, tile] of field.tiles.entries()) {
      const m = tile.material;
      assert.equal(m.userData.grassUniforms.grassGroundRoughness.value, expectedLate,
        `tile ${i}: grassGroundRoughness matches effectiveGroundRoughness(source) after late delivery`);
      assert.equal(m.customProgramCacheKey(), before[i].key, `tile ${i}: program key unchanged on late attach`);
      assert.equal(m.version, before[i].version, `tile ${i}: material version unchanged on late attach`);
      assert.deepEqual(samplerList(m), before[i].samplers, `tile ${i}: sampler counts unchanged on late attach`);
    }

    // Trigger clear() via sibling texture failure and verify blades return to scalar roughness.
    normReq.onError(new Error('network error'));
    await flush();

    assert.equal(source.roughnessMap, null, 'clear() strips roughnessMap');
    assert.equal(source.userData.assetFailed, true, 'sibling failure marks assetFailed');
    assert.equal(B.effectiveGroundRoughness(source), 0.8, 'effectiveGroundRoughness returns to scalar after clear()');
    assert.equal(paramsEvents, 0, 'clear() must not dispatch materialparamschange');
    assert.equal(attachedEvents, 2, 'clear() dispatched texturesattached');

    for (const [i, tile] of field.tiles.entries()) {
      const m = tile.material;
      assert.equal(m.userData.grassUniforms.grassGroundRoughness.value, 0.8,
        `tile ${i}: grassGroundRoughness returns to scalar after clear()`);
      assert.equal(m.customProgramCacheKey(), before[i].key, `tile ${i}: program key unchanged after clear()`);
      assert.equal(m.version, before[i].version, `tile ${i}: material version unchanged after clear()`);
      assert.deepEqual(samplerList(m), before[i].samplers, `tile ${i}: sampler counts unchanged after clear()`);
    }

    // Disposing blade materials removes their texturesattached listener from source.
    const disposedUniforms = field.levels[0].material.userData.grassUniforms;
    disposeObject(field.mesh);
    field = null;
    source.roughness = 0.35;
    source.dispatchEvent({type: 'texturesattached'});
    assert.equal(disposedUniforms.grassGroundRoughness.value, 0.8,
      'disposed grassMaterial no longer reacts to texturesattached');

    // Disposing kitMaterial skips dispatching texturesattached (both on dispose clear() and late arrival).
    const disposeId = 'late_lawn_dispose_test';
    const k2 = kit();
    k2.materials.lawn = {asset: disposeId, color: '#58783b', roughness: 0.7};
    k2.manifest[disposeId] = {kind: 'material', source_id: 'leafy_grass', files: {'lawn_rough_1k.jpg': ''}};
    const beforeReqs = requests.length;
    disposedSrc = kitMaterial('lawn', k2, 'high');
    let disposedEvents = 0;
    disposedSrc.addEventListener('texturesattached', () => { disposedEvents++; });
    disposedSrc.dispose();
    await disposedSrc.userData.ready;
    requests[beforeReqs].onLoad(roughTex);
    await flush();
    assert.equal(disposedEvents, 0, 'disposed kitMaterial skips texturesattached');
    assert.equal(timers.size, 0, 'disposed kitMaterial clears its deadline timer');
    disposedSrc = null;

    diffReq.onError(new Error('cleanup'));
    await flush();
  } finally {
    THREE.TextureLoader.prototype.load = origLoad;
    globalThis.setTimeout = origSetTimeout;
    globalThis.clearTimeout = origClearTimeout;
    if (field) disposeObject(field.mesh);
    if (source) source.dispose();
    if (disposedSrc) disposedSrc.dispose();
    if (roughTex) roughTex.dispose();
  }
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code or 0)
