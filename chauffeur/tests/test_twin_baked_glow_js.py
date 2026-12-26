"""Exercise Baked lamp glow sprites in Node (CPU + GC) and Chromium WebGL2."""
import http.server
import json
import os
import socketserver
import subprocess
import tempfile
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

from test_twin_baked_layout_js import PREFIX, ROOT, run


NODE_SCRIPT = r"""
const {createBakedGlow} = await baked('glow');
const {createBakedFrame} = await baked('frame');
const {createReflections} = await baked('reflections');

function mockRenderer(extra = {}) {
    const domElement = new EventTarget();
    return {
        domElement,
        toneMappingExposure: 1.2,
        shadowMap: {enabled: false},
        getRenderTarget: () => null,
        getCurrentViewport: v => v.set(0, 0, 1920, 962),
        getDrawingBufferSize: v => v.set(1920, 962),
        ...extra,
    };
}

function makeWallScene() {
    const scene = new THREE.Scene();
    const geo = new THREE.PlaneGeometry(2, 2).toNonIndexed();
    geo.setAttribute('uv3', geo.attributes.uv.clone());
    geo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(6).fill(0), 1));
    const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({color: 0x888888, roughness: 0.9}));
    scene.add(mesh);
    return scene;
}

// =========================================================================
// 1. Instance count follows lamps on/off, threshold filtering, and TV screen
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    camera.position.set(0, 2, 10);
    camera.lookAt(0, 1, 0);
    camera.updateMatrixWorld(true);
    const renderer = mockRenderer();
    const glow = createBakedGlow({renderer, scene, camera});

    assert.equal(glow.stats().instances, 0);
    assert.equal(glow.stats().draws, 0);
    assert.equal(glow.stats().textureUnits, 0);

    glow.setLamps([
        {id: 'wall1', position: [-2, 2, 0], kind: 'point', radius: 0.1},
        {id: 'strip1', position: [0, 1.7, 0], kind: 'line', axis: [1, 0, 0], normal: [0, -1, 0], radius: 0.025},
        {id: 'panel1', position: [2, 2, 0], kind: 'area', u: [0.3, 0, 0], v: [0, 0.2, 0], normal: [0, 0, 1], radius: 0.05},
        {id: 'tv1', position: [4, 1.5, 0], kind: 'screen', u: [0.6, 0, 0], v: [0, 0.35, 0], normal: [0, 0, 1], radius: 0.05},
    ]);
    // All lamps start off -> nothing drawn
    assert.equal(glow.stats().lamps, 4);
    assert.equal(glow.stats().instances, 0);
    assert.equal(glow.stats().draws, 0);
    assert.equal(glow.mesh.visible, false);

    // Turn on wall1 -> 1 instance, 1 draw
    glow.update('wall1', [255, 241, 201], 1.0);
    assert.equal(glow.stats().instances, 1);
    assert.equal(glow.stats().draws, 1);
    assert.equal(glow.mesh.visible, true);

    // Turn on strip1 and panel1 -> 3 instances, still 1 draw
    glow.update('strip1', [255, 241, 201], 1.0);
    glow.update('panel1', [255, 241, 201], 1.0);
    assert.equal(glow.stats().instances, 3);
    assert.equal(glow.stats().draws, 1);

    // TV screen at level 1.0 is below threshold (gain=1 < 1.6/1.2) -> still 3 instances
    glow.update('tv1', [160, 200, 255], 1.0);
    assert.equal(glow.stats().instances, 3);

    // Dimmed to 30% -> 0.3 * 3 * 0.884 = 0.796 < 1.333 -> below threshold -> left out!
    glow.update('wall1', [255, 241, 201], 0.3);
    assert.equal(glow.stats().instances, 2);

    // Coloured lamp below luminance threshold (deep red [255, 0, 0]: 0.2126*3=0.64 < 1.333) -> left out!
    glow.update('wall1', [255, 0, 0], 1.0);
    assert.equal(glow.stats().instances, 2);

    // Bright cyan lamp ([60, 255, 220]: lum ~0.78*3=2.34 > 1.333) -> included!
    glow.update('wall1', [60, 255, 220], 1.0);
    assert.equal(glow.stats().instances, 3);

    // Cutaway / off via level 0 -> immediately removed
    glow.update('wall1', [60, 255, 220], 0);
    glow.update('strip1', [255, 241, 201], 0);
    glow.update('panel1', [255, 241, 201], 0);
    assert.equal(glow.stats().instances, 0);
    assert.equal(glow.stats().draws, 0);
    assert.equal(glow.mesh.visible, false);

    // Excluded from picking and reflection captures
    assert.equal(glow.mesh.userData.reflectionExclude, true);
    const ray = new THREE.Raycaster(new THREE.Vector3(0, 1.7, 5), new THREE.Vector3(0, 0, -1));
    assert.deepEqual(ray.intersectObject(glow.mesh, true), []);

    glow.dispose();
    assert.equal(scene.children.includes(glow.mesh), false);
}

// =========================================================================
// 2. Dynamic buffer growth (no fixed max) and graceful growth failure
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const renderer = mockRenderer();
    let failAlloc = false;
    const glow = createBakedGlow({
        renderer, scene, camera,
        _allocate(len) {
            if (failAlloc) throw new RangeError('Simulated OOM');
            return new Float32Array(len);
        },
    });
    const makeLamps = n => Array.from({length: n}, (_, i) => ({
        id: `L${i}`,
        position: [i * 0.5, 2, 0],
        kind: ['point', 'line', 'area'][i % 3],
        axis: [0.5, 0, 0],
        u: [0.2, 0, 0],
        v: [0, 0.2, 0],
        normal: [0, 0, 1],
        radius: 0.1,
    }));

    glow.setLamps(makeLamps(10));
    for (let i = 0; i < 10; i++) glow.update(`L${i}`, [255, 241, 201], 1);
    assert.equal(glow.stats().instances, 10);
    const smallCap = glow.stats().capacity;

    // Grow well past initial capacity (e.g. 150 lamps)
    glow.setLamps(makeLamps(150));
    for (let i = 0; i < 150; i++) glow.update(`L${i}`, [255, 241, 201], 1);
    assert.equal(glow.stats().instances, 150);
    assert.ok(glow.stats().capacity >= 150 && glow.stats().capacity > smallCap);
    const goodCap = glow.stats().capacity;
    const goodGeo = glow.mesh.geometry;

    // Simulate OOM when trying to grow even larger: must keep last good buffer and not crash
    failAlloc = true;
    glow.setLamps(makeLamps(goodCap + 200));
    for (let i = 0; i < goodCap + 200; i++) glow.update(`L${i}`, [255, 241, 201], 1);
    assert.equal(glow.stats().capacity, goodCap);
    assert.equal(glow.stats().instances, goodCap);
    assert.equal(glow.mesh.geometry, goodGeo);

    glow.dispose();
}

// =========================================================================
// 3. Idle updates do no buffer upload / work when lamps are still
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const renderer = mockRenderer();
    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([{id: 'a', position: [0, 2, 0], kind: 'point', radius: 0.1}]);
    glow.update('a', [255, 241, 201], 1);
    assert.equal(glow.stats().instances, 1);

    const buf = glow.mesh.geometry.attributes.iPosRad.data;
    const versionAfter = buf.version;
    // Identical update + beforeRender should not re-upload buffer
    glow.update('a', [255, 241, 201], 1);
    glow.beforeRender();
    assert.equal(buf.version, versionAfter, 'identical update must not trigger buffer upload');
    glow.dispose();
}

// =========================================================================
// 4. Frame integration: optional, program queue warmup, never-linking shader
// =========================================================================
{
    // 4a. Without glow option, createBakedFrame behaves identically
    const scene0 = makeWallScene();
    const renderer0 = mockRenderer({compileAsync: async () => {}});
    const frame0 = createBakedFrame({
        renderer: renderer0, scene: scene0, plan: {buildings: []},
        manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture()},
    });
    await frame0.apply();
    assert.equal('glow' in frame0.stats(), false);
    frame0.dispose();

    // 4b. With glow option: warmed through frame's createProgramWarmup BEFORE first lamp turns on
    const scene1 = makeWallScene();
    const camera1 = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    let glowProgramReady = false;
    let glowWarmups = 0;
    let glowUniformInits = 0;
    const renderer1 = mockRenderer({
        *createProgramWarmup(meshes) {
            const list = Array.isArray(meshes) ? meshes : [meshes];
            for (const m of list) {
                if (m.material?.userData?.bakedGlow) {
                    glowWarmups++;
                    yield {
                        isReady: () => glowProgramReady,
                        getUniforms: () => { glowUniformInits++; },
                    };
                } else {
                    yield {isReady: () => true, getUniforms() {}};
                }
            }
        },
    });
    const glow1 = createBakedGlow({renderer: renderer1, scene: scene1, camera: camera1, linkTimeoutMs: 500});
    glow1.setLamps([{id: 'p1', position: [0, 1, 0], kind: 'point', radius: 0.1}]);
    const frame1 = createBakedFrame({
        renderer: renderer1, scene: scene1, plan: {buildings: []},
        manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture()},
        camera: camera1, glow: glow1,
    });
    // frame.apply() must NOT block while glow shader is still linking!
    await frame1.apply();
    assert.equal(glowWarmups, 1, 'frame warmed glow program through createProgramWarmup');
    assert.equal(glow1.stats().linked, false);
    assert.equal(glow1.stats().draws, 0, 'unlinked shader leaves halo out');
    glow1.update('p1', [255, 241, 201], 1);
    assert.equal(glow1.mesh.visible, false, 'switching lamp on before link completes must not draw or stall');

    // Now finish linking
    glowProgramReady = true;
    await new Promise(r => setTimeout(r, 35));
    assert.equal(glow1.stats().linked, true);
    assert.equal(glow1.stats().linkFailed, false);
    assert.equal(glowUniformInits, 1);
    assert.equal(glow1.stats().draws, 1);
    assert.equal(glow1.mesh.visible, true);
    // Glow mesh must NOT be counted as a Low fallback in frame.stats()
    assert.deepEqual(frame1.stats().low, {});
    assert.equal(frame1.stats().glow.instances, 1);

    frame1.dispose();
    glow1.dispose();

    // 4c. Shader that NEVER links: frame.apply() does not wait, halo stays out, stats reports linkFailed
    const scene2 = makeWallScene();
    const camera2 = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const renderer2 = mockRenderer({
        *createProgramWarmup(meshes) {
            const list = Array.isArray(meshes) ? meshes : [meshes];
            for (const m of list) {
                if (m.material?.userData?.bakedGlow) {
                    yield {isReady: () => false, getUniforms() {}};
                } else {
                    yield {isReady: () => true, getUniforms() {}};
                }
            }
        },
    });
    const glow2 = createBakedGlow({renderer: renderer2, scene: scene2, camera: camera2, linkTimeoutMs: 60});
    glow2.setLamps([{id: 'p1', position: [0, 1, 0], kind: 'point', radius: 0.1}]);
    glow2.update('p1', [255, 241, 201], 1);
    const frame2 = createBakedFrame({
        renderer: renderer2, scene: scene2, plan: {buildings: []},
        manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture()},
        camera: camera2, glow: glow2,
    });
    const t0 = performance.now();
    await frame2.apply();
    assert.ok(performance.now() - t0 < 40, 'frame.apply() did not wait on unlinked glow shader');
    assert.equal(glow2.mesh.visible, false);
    await new Promise(r => setTimeout(r, 110));
    assert.equal(glow2.stats().linked, false);
    assert.equal(glow2.stats().linkFailed, true);
    assert.equal(glow2.stats().programs, 0);
    assert.equal(glow2.stats().draws, 0);
    assert.equal(glow2.mesh.visible, false);
    frame2.dispose();
    glow2.dispose();
}

// =========================================================================
// 5. Context loss & restore brings halos back with current lamps
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    let warmCount = 0;
    const renderer = mockRenderer({
        *createProgramWarmup() {
            warmCount++;
            yield {isReady: () => true, getUniforms() {}};
        },
    });
    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([
        {id: 'a', position: [0, 2, 0], kind: 'point', radius: 0.1},
        {id: 'b', position: [2, 2, 0], kind: 'point', radius: 0.1},
    ]);
    glow.update('a', [255, 241, 201], 1);
    glow.update('b', [255, 241, 201], 1);
    assert.equal(glow.stats().instances, 2);
    assert.equal(glow.mesh.visible, true);

    const lostEv = new Event('webglcontextlost');
    renderer.domElement.dispatchEvent(lostEv);
    assert.equal(glow.mesh.visible, false);
    assert.equal(glow.stats().draws, 0);

    // Lamp changes while lost are remembered
    glow.update('b', [255, 241, 201], 0);
    const beforeVer = glow.mesh.geometry.attributes.iPosRad.data.version;

    renderer.domElement.dispatchEvent(new Event('webglcontextrestored'));
    assert.equal(glow.stats().linked, true);
    assert.equal(glow.stats().instances, 1);
    assert.equal(glow.stats().draws, 1);
    assert.equal(glow.mesh.visible, true);
    assert.ok(glow.mesh.geometry.attributes.iPosRad.data.version > beforeVer, 'restored context re-uploads buffer');
    assert.ok(warmCount >= 2, 'restored context re-warms program');
    glow.dispose();
}

console.log('Node CPU glow tests passed');
"""


GC_SCRIPT = r"""
const {createBakedGlow} = await baked('glow');

if (typeof globalThis.gc !== 'function') {
    throw new Error('GC test requires --expose-gc');
}

// Verify repeated setLamps drops old input lamp objects and old grown buffers,
// and dispose drops references to scene, lamps, and buffers.
let sceneRef, lampRef, oldGeoRef, glow;
(() => {
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const renderer = {
        domElement: new EventTarget(),
        toneMappingExposure: 1.2,
        shadowMap: {enabled: false},
        getRenderTarget: () => null,
        getCurrentViewport: v => v.set(0, 0, 1920, 962),
    };
    glow = createBakedGlow({renderer, scene, camera});
    sceneRef = new WeakRef(scene);
    (() => {
        const firstBatch = Array.from({length: 12}, (_, i) => ({
            id: `old_${i}`, position: [i, 2, 0], kind: 'point', radius: 0.1, extraPayload: new Uint8Array(4096),
        }));
        lampRef = new WeakRef(firstBatch[0]);
        glow.setLamps(firstBatch);
        glow.update('old_0', [255, 241, 201], 1);
        oldGeoRef = new WeakRef(glow.mesh.geometry);
    })();
    // Replace with larger batch -> forces buffer grow & old geometry disposal
    for (let round = 0; round < 5; round++) {
        const nextBatch = Array.from({length: 40 + round * 30}, (_, i) => ({
            id: `new_${round}_${i}`, position: [i * 0.2, 2, 0], kind: 'point', radius: 0.1,
        }));
        glow.setLamps(nextBatch);
        glow.update(`new_${round}_0`, [255, 241, 201], 1);
    }
})();
for (let i = 0; i < 6; i++) { globalThis.gc(); await new Promise(r => setTimeout(r, 10)); }
assert.equal(lampRef.deref(), undefined, 'old lamp input object retained after repeated setLamps');
assert.equal(oldGeoRef.deref(), undefined, 'old geometry retained after buffer growth');

glow.dispose();
glow = null;
for (let i = 0; i < 8; i++) { globalThis.gc(); await new Promise(r => setTimeout(r, 10)); }
assert.equal(sceneRef.deref(), undefined, 'scene retained after glow.dispose()');
console.log('Node GC glow tests passed');
"""


GPU_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><script type="importmap">
{
  "imports": {
    "three": "/static/vendor/three-r187/three.module.js",
    "three/addons/": "/static/vendor/three-r187/addons/"
  }
}
</script></head><body><script type="module">
import * as THREE from 'three';
import {createBakedGlow} from '/static/twin/baked/glow.js';
import {createBakedFrame} from '/static/twin/baked/frame.js';
import {createReflections} from '/static/twin/baked/reflections.js';

const W = 640, H = 360;

function readCenterPatch(renderer, cx, cy, r = 6) {
  const gl = renderer.getContext();
  const buf = new Uint8Array(W * H * 4);
  gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, buf);
  let sum = 0, maxV = 0, n = 0;
  for (let y = Math.max(0, cy - r); y <= Math.min(H - 1, cy + r); y++) {
    for (let x = Math.max(0, cx - r); x <= Math.min(W - 1, cx + r); x++) {
      const i = (y * W + x) * 4;
      const lum = (0.2126 * buf[i] + 0.7152 * buf[i + 1] + 0.0722 * buf[i + 2]) / 255;
      sum += lum;
      if (lum > maxV) maxV = lum;
      n++;
    }
  }
  return {mean: sum / Math.max(n, 1), max: maxV, buf};
}

function readAll(renderer) {
  const gl = renderer.getContext();
  const buf = new Uint8Array(W * H * 4);
  gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, buf);
  return buf;
}

function diffStats(a, b) {
  let maxDiff = 0, sumDiff = 0, changedPx = 0;
  for (let i = 0; i < a.length; i += 4) {
    const d = Math.max(Math.abs(a[i] - b[i]), Math.abs(a[i + 1] - b[i + 1]), Math.abs(a[i + 2] - b[i + 2])) / 255;
    if (d > maxDiff) maxDiff = d;
    if (d > 2 / 255) changedPx++;
    sumDiff += d;
  }
  return {maxDiff, meanDiff: sumDiff / (W * H), changedPx, changedFrac: changedPx / (W * H)};
}

window.runGpuTests = async () => {
  const renderer = new THREE.WebGLRenderer({antialias: false, preserveDrawingBuffer: true});
  renderer.setSize(W, H, false);
  renderer.setPixelRatio(1);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.2;

  const gl = renderer.getContext();
  let linkCalls = 0;
  const origLink = gl.linkProgram.bind(gl);
  gl.linkProgram = (...args) => { linkCalls++; return origLink(...args); };

  const results = {};

  // =========================================================================
  // GPU 1: 30 mixed lamps -> 1 draw, 1 program, 0 compiles on light/exposure/camera/RT change
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.03, 0.04, 0.07);
    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camera.position.set(0, 2, 16);
    camera.lookAt(0, 2, 0);
    camera.updateMatrixWorld(true);

    const glow = createBakedGlow({renderer, scene, camera});
    const lamps = [];
    for (let i = 0; i < 30; i++) {
      const col = (i % 6) - 2.5, row = Math.floor(i / 6) - 2;
      const kind = i % 3 === 0 ? 'point' : i % 3 === 1 ? 'line' : 'area';
      lamps.push({
        id: `m${i}`,
        position: [col * 2.0, 2.0 + row * 1.1, 0],
        kind,
        axis: [0.4, 0, 0],
        u: [0.25, 0, 0],
        v: [0, 0.15, 0],
        normal: [0, 0, 1],
        radius: 0.08,
      });
    }
    glow.setLamps(lamps);
    // Warm up
    glow.warm(renderer, scene, camera);
    for (let t = 0; t < 100 && !glow.stats().linked; t++) await new Promise(r => setTimeout(r, 10));

    // All off -> 0 calls
    renderer.info.reset();
    renderer.render(scene, camera);
    const callsAllOff = renderer.info.render.calls;

    // Turn all 30 on -> exactly 1 draw, 1 program
    for (let i = 0; i < 30; i++) glow.update(`m${i}`, [255, 241, 201], 1.0);
    const linksBeforeFirstDraw = linkCalls;
    renderer.info.reset();
    renderer.render(scene, camera);
    const calls30 = renderer.info.render.calls;
    const tris30 = renderer.info.render.triangles;
    const linksAfterFirstDraw = linkCalls;

    // Change lights, colours, levels, exposure, camera, AND render to a second RenderTarget -> 0 new links!
    const linksBeforeChanges = linkCalls;
    for (let i = 0; i < 30; i++) glow.update(`m${i}`, [100, 255, 220], i % 2 === 0 ? 1.0 : 0.0);
    renderer.toneMappingExposure = 1.0;
    renderer.render(scene, camera);
    const ortho = new THREE.OrthographicCamera(-8, 8, 5, -5, 0.1, 100);
    ortho.position.set(0, 2, 16);
    ortho.lookAt(0, 2, 0);
    renderer.render(scene, ortho);
    const rt = new THREE.WebGLRenderTarget(128, 128, {type: THREE.HalfFloatType});
    renderer.setRenderTarget(rt);
    renderer.render(scene, camera);
    renderer.setRenderTarget(null);
    rt.dispose();
    renderer.toneMappingExposure = 1.2;
    const linksAfterChanges = linkCalls;

    results.mixed30 = {
      callsAllOff,
      calls30,
      tris30,
      linksBeforeFirstDraw,
      linksAfterFirstDraw,
      newLinksOnChanges: linksAfterChanges - linksBeforeChanges,
      linked: glow.stats().linked,
      programs: glow.stats().programs,
      textureUnits: glow.stats().textureUnits,
    };
    glow.dispose();
  }

  // =========================================================================
  // GPU 2: Lamp behind a wall adds nothing; lamp ON a wall is not cut in half
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.02, 0.03, 0.05);
    const wall = new THREE.Mesh(
      new THREE.PlaneGeometry(8, 5),
      new THREE.MeshBasicMaterial({color: 0x222226, side: THREE.DoubleSide})
    );
    wall.position.set(0, 0, 0);
    scene.add(wall);

    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    // View wall at a 35-degree angle to test that a wall-mounted lamp is NOT cut in half
    camera.position.set(2.5, 0, 4.2);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);

    const glow = createBakedGlow({renderer, scene, camera});
    glow.warm(renderer, scene, camera);
    for (let t = 0; t < 100 && !glow.stats().linked; t++) await new Promise(r => setTimeout(r, 10));

    // Baseline without glow
    renderer.render(scene, camera);
    const baseBuf = readAll(renderer);

    // 2a. Lamp behind the wall (z = -0.35) -> must add NOTHING!
    glow.setLamps([{id: 'behind', position: [0, 0, -0.35], kind: 'point', radius: 0.1}]);
    glow.update('behind', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const behindBuf = readAll(renderer);
    const behindDiff = diffStats(behindBuf, baseBuf);

    // 2b. Lamp ON the wall (z = +0.10 in front of wall, viewed at 35 deg) -> symmetric left/right halo, NOT cut in half!
    glow.setLamps([{id: 'onwall', position: [0, 0, 0.10], kind: 'point', normal: [0, 0, 1], radius: 0.1}]);
    glow.update('onwall', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const onWallBuf = readAll(renderer);
    const proj = new THREE.Vector3(0, 0, 0.10).project(camera);
    const cx = Math.round((proj.x * 0.5 + 0.5) * W);
    const cy = Math.round((proj.y * 0.5 + 0.5) * H);

    const sampleSide = dx => {
      let sum = 0, n = 0;
      for (let oy = -4; oy <= 4; oy++) {
        for (let ox = -2; ox <= 2; ox++) {
          const x = Math.min(W - 1, Math.max(0, cx + dx + ox));
          const y = Math.min(H - 1, Math.max(0, cy + oy));
          const i = (y * W + x) * 4;
          const d = (onWallBuf[i] - baseBuf[i] + onWallBuf[i + 1] - baseBuf[i + 1] + onWallBuf[i + 2] - baseBuf[i + 2]) / (3 * 255);
          sum += d; n++;
        }
      }
      return sum / n;
    };
    const leftAdded = sampleSide(-14);
    const rightAdded = sampleSide(+14);
    results.wallDepth = {
      behindMaxDiff: behindDiff.maxDiff,
      behindChangedPx: behindDiff.changedPx,
      leftAdded,
      rightAdded,
      ratio: Math.min(leftAdded, rightAdded) / Math.max(leftAdded, rightAdded, 1e-6),
    };
    glow.dispose();
  }

  // =========================================================================
  // GPU 3: Size limit close by (camera very near a lamp must NOT fill the screen)
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.02, 0.02, 0.03);
    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camera.position.set(0, 0, 0.45);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);

    const glow = createBakedGlow({renderer, scene, camera});
    glow.warm(renderer, scene, camera);
    for (let t = 0; t < 100 && !glow.stats().linked; t++) await new Promise(r => setTimeout(r, 10));

    renderer.render(scene, camera);
    const baseBuf = readAll(renderer);

    glow.setLamps([{id: 'near', position: [0, 0, 0], kind: 'point', radius: 0.12}]);
    glow.update('near', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const nearBuf = readAll(renderer);
    const nearDiff = diffStats(nearBuf, baseBuf);

    results.sizeLimit = {
      changedFrac: nearDiff.changedFrac,
      reportedFrac: glow.stats().coveredFraction,
      maxScreenFraction: glow.stats().maxScreenFraction,
    };
    glow.dispose();
  }

  // =========================================================================
  // GPU 4: Area lamp weaker from behind / edge-on than head-on
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.02, 0.02, 0.03);
    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    const glow = createBakedGlow({renderer, scene, camera});
    glow.warm(renderer, scene, camera);
    for (let t = 0; t < 100 && !glow.stats().linked; t++) await new Promise(r => setTimeout(r, 10));

    glow.setLamps([{
      id: 'panel', position: [0, 0, 0], kind: 'area',
      u: [0.35, 0, 0], v: [0, 0.25, 0], normal: [0, 0, 1], radius: 0.05,
    }]);
    glow.update('panel', [255, 241, 201], 1.0);

    const measureAt = (x, y, z) => {
      camera.position.set(x, y, z);
      camera.lookAt(0, 0, 0);
      camera.updateMatrixWorld(true);
      renderer.render(scene, camera);
      return readCenterPatch(renderer, W >> 1, H >> 1, 24).mean;
    };
    const frontMean = measureAt(0, 0, 5);
    const edgeMean = measureAt(5, 0, 0.05);
    const backMean = measureAt(0, 0, -5);
    results.areaFacing = {frontMean, edgeMean, backMean};
    glow.dispose();
  }

  // =========================================================================
  // GPU 5: Excluded from reflection captures & zero extra glow programs in capture
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.01, 0.01, 0.01);
    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camera.position.set(0, 1.5, 4);
    camera.lookAt(0, 1.5, 0);
    camera.updateMatrixWorld(true);

    // Put a super-bright lamp right next to the yard reflection probe centre (0, 1.5, 0)
    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([{id: 'probe_lamp', position: [0, 1.5, -1.0], kind: 'point', radius: 0.2}]);
    glow.update('probe_lamp', [255, 241, 201], 1.0);
    glow.warm(renderer, scene, camera);
    for (let t = 0; t < 100 && !glow.stats().linked; t++) await new Promise(r => setTimeout(r, 10));

    const plan = {buildings: [], site: {lot: [[-10, -10], [10, -10], [10, 10], [-10, 10]]}};
    const refl = createReflections({renderer, scene, plan, camera, size: 32});
    const linksBefore = linkCalls;
    for (let i = 0; i < 40; i++) refl.step({still: true});
    const avg = refl.uniforms.bakedPlaceAvg.value[0];
    // Background is (0.01, 0.01, 0.01) — if glow leaked into the capture, avg would spike way above 0.05
    results.captureExclusion = {
      avgR: avg.x, avgG: avg.y, avgB: avg.z,
      reflectionExcludeFlag: glow.mesh.userData.reflectionExclude,
      linksDuringCapture: linkCalls - linksBefore,
    };
    refl.dispose();
    glow.dispose();
  }

  // =========================================================================
  // GPU 6: Real WebGL2 context loss and restore (WEBGL_lose_context)
  // =========================================================================
  {
    const loseExt = gl.getExtension('WEBGL_lose_context');
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.02, 0.02, 0.03);
    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camera.position.set(0, 0, 5);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);

    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([{id: 'ctx', position: [0, 0, 0], kind: 'point', radius: 0.1}]);
    glow.update('ctx', [255, 241, 201], 1.0);
    glow.warm(renderer, scene, camera);
    for (let t = 0; t < 100 && !glow.stats().linked; t++) await new Promise(r => setTimeout(r, 10));
    renderer.render(scene, camera);
    const beforeLoss = readCenterPatch(renderer, W >> 1, H >> 1, 16).max;

    if (loseExt) {
      const restored = new Promise(resolve => renderer.domElement.addEventListener('webglcontextrestored', resolve, {once: true}));
      loseExt.loseContext();
      await new Promise(r => setTimeout(r, 30));
      loseExt.restoreContext();
      await restored;
      for (let t = 0; t < 100 && !glow.stats().linked; t++) await new Promise(r => setTimeout(r, 10));
      renderer.render(scene, camera);
    }
    const afterRestore = readCenterPatch(renderer, W >> 1, H >> 1, 16).max;
    results.contextLoss = {supported: Boolean(loseExt), beforeLoss, afterRestore, linked: glow.stats().linked};
    glow.dispose();
  }

  renderer.dispose();
  return results;
};
</script></body></html>
"""


def run_node_gc():
    with tempfile.NamedTemporaryFile('w', suffix='.mjs', delete=False, encoding='utf-8') as f:
        f.write(PREFIX + GC_SCRIPT)
        script_path = f.name
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as f:
        json.dump({'root': ROOT.as_posix()}, f)
        payload_path = f.name
    try:
        proc = subprocess.run(
            ['node', '--expose-gc', script_path, payload_path],
            capture_output=True, text=True, timeout=45,
        )
        print(proc.stdout, end='')
        if proc.stderr:
            print(proc.stderr, end='')
        assert proc.returncode == 0, f'GC test failed with code {proc.returncode}'
    finally:
        os.unlink(script_path)
        os.unlink(payload_path)


def run_gpu():
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT), **kwargs)

        def do_GET(self):
            if self.path == '/test_glow.html':
                body = GPU_HTML.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def log_message(self, *args):
            pass

    with socketserver.TCPServer(('127.0.0.1', 0), Handler) as httpd:
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(args=['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'])
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{port}/test_glow.html')
                res = page.evaluate('window.runGpuTests()')
                browser.close()
                if errors:
                    raise AssertionError(f'Browser errors: {errors}')
        finally:
            httpd.shutdown()

    m30 = res['mixed30']
    assert m30['callsAllOff'] == 0, f'Expected 0 draws when all off: {m30}'
    assert m30['calls30'] == 1, f'Expected 1 draw for 30 mixed lamps: {m30}'
    assert m30['tris30'] == 30 * 8, f'Expected 240 triangles for 30 octagonal halos: {m30}'
    assert m30['linked'] is True and m30['programs'] == 1 and m30['textureUnits'] <= 1, f'Program/texture mismatch: {m30}'
    assert m30['newLinksOnChanges'] == 0, f'Light/exposure/camera/RT change compiled a new program: {m30}'

    wd = res['wallDepth']
    assert wd['behindMaxDiff'] == 0 and wd['behindChangedPx'] == 0, f'Lamp behind wall bled through: {wd}'
    assert wd['leftAdded'] > 0.05 and wd['rightAdded'] > 0.05, f'Lamp on wall too dim or missing: {wd}'
    assert wd['ratio'] > 0.70, f'Lamp on wall appears cut in half (left={wd["leftAdded"]:.4f}, right={wd["rightAdded"]:.4f}): {wd}'

    sl = res['sizeLimit']
    assert sl['changedFrac'] <= 0.04, f'Close-up halo filled too much of screen ({sl["changedFrac"]:.4f}): {sl}'
    assert sl['reportedFrac'] <= sl['maxScreenFraction'] + 1e-4, f'Reported area exceeded cap: {sl}'

    af = res['areaFacing']
    assert af['frontMean'] > af['edgeMean'] * 1.4, f'Area halo should be weaker edge-on: {af}'
    assert af['frontMean'] > af['backMean'] * 4.0, f'Area halo should be much weaker from behind: {af}'

    ce = res['captureExclusion']
    assert ce['reflectionExcludeFlag'] is True
    assert max(ce['avgR'], ce['avgG'], ce['avgB']) < 0.05, f'Halo leaked into reflection capture: {ce}'

    cl = res['contextLoss']
    assert cl['beforeLoss'] > 0.25, f'Expected visible halo before context loss: {cl}'
    assert cl['linked'] is True and cl['afterRestore'] > 0.25, f'Halo did not recover after context restore: {cl}'

    print('WebGL2 GPU glow tests passed:', json.dumps({
        'mixed30Calls': m30['calls30'],
        'mixed30Tris': m30['tris30'],
        'newLinksOnChanges': m30['newLinksOnChanges'],
        'wallSymmetryRatio': round(wd['ratio'], 3),
        'closeUpFrac': round(sl['changedFrac'], 4),
        'contextRecovered': round(cl['afterRestore'], 3),
    }))


if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    run(NODE_SCRIPT)
    run_node_gc()
    run_gpu()
