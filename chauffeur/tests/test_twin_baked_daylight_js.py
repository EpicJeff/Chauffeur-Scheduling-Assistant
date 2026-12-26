"""Exercise Baked daylight (direct sun shadow cache, room fill H, model points, and look mapping) in Node and WebGL2."""
import http.server
import json
import socketserver
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

from test_twin_baked_layout_js import ROOT, run

NODE_SCRIPT = r"""
const {createDaylight, daylightLook, DEFAULT_SHARE, SCALE_FACTORS} = await baked('daylight');
const {createLightSum} = await baked('sum');
const {lookAt} = await import(file('static/twin/sky/look.js'));

// 1. Scale factors and daylightLook contract
assert.equal(SCALE_FACTORS.sky, 1);
assert.equal(SCALE_FACTORS.sunDirect, 1 / Math.PI);
assert.equal(SCALE_FACTORS.sunBounce, 1);
assert.equal(SCALE_FACTORS.hemisphere, 1 / Math.PI);
assert.equal(SCALE_FACTORS.environment, 1);

const dayLook = lookAt(60, {altitude: -1, fraction: 0}, {
    shadows: true, overcast: 0, sunTransmittance: 1,
    zenith: [0.1, 0.2, 0.3], ground: [0.5, 0.5, 0.35],
});
const dir = [0, Math.sin(Math.PI / 3), Math.cos(Math.PI / 3)];
const dlClear = daylightLook({look: dayLook, sunDirection: dir, cloudTransmittance: 1, share: 0.5});
const dlCloud = daylightLook({look: dayLook, sunDirection: dir, cloudTransmittance: 0.4, share: 0.5});
for (let c = 0; c < 3; c++) {
    assert.ok(Math.abs(dlCloud.sun.rgb[c] - dlClear.sun.rgb[c] * 0.4) < 1e-6);
    assert.ok(Math.abs(dlCloud.bounce.rgb[c] - dlClear.bounce.rgb[c] * 0.4) < 1e-6);
    assert.ok(Math.abs(dlClear.bounce.rgb[c] / dlClear.sun.rgb[c] - Math.PI) < 1e-6);
}
const dlShare0 = daylightLook({look: dayLook, sunDirection: dir, share: 0});
const dlShare1 = daylightLook({look: dayLook, sunDirection: dir, share: 1});
for (let c = 0; c < 3; c++) {
    assert.ok(Math.abs(dlShare0.sky[c] - dlShare0.fill.top[c]) < 1e-6);
    assert.equal(dlShare0.fill.scaledTop[c], 0);
    assert.equal(dlShare1.sky[c], 0);
    assert.ok(Math.abs(dlShare1.fill.scaledTop[c] - dlShare1.fill.top[c]) < 1e-6);
}
const dlNight = daylightLook({
    look: {sun: 0, sunClear: 0, sunColor: [1, 1, 1], ambient: 0, environment: 0, skyFill: [0, 0, 0], groundFill: [0, 0, 0]},
    sunDirection: [0, -0.5, 0.866],
    share: 0.5,
});
assert.deepEqual(dlNight.sky, [0, 0, 0]);
assert.deepEqual(dlNight.sun.rgb, [0, 0, 0]);
assert.deepEqual(dlNight.bounce.rgb, [0, 0, 0]);
assert.deepEqual(dlNight.fill.scaledTop, [0, 0, 0]);

// 2. CPU renderer test for scheduler, orbit pause, atomic swap, caster filtering, lamp-change zero-redraw
class CpuRenderer {
    domElement = new EventTarget();
    autoClear = true;
    localClippingEnabled = true;
    shadowMap = {enabled: true};
    info = {autoReset: true, render: {calls: 0, triangles: 0}};
    target = null;
    layer = 0;
    level = 0;
    viewport = new THREE.Vector4(0, 0, 100, 100);
    scissor = new THREE.Vector4(0, 0, 100, 100);
    currentViewport = new THREE.Vector4(0, 0, 100, 100);
    currentScissor = new THREE.Vector4(0, 0, 100, 100);
    scissorTest = false;
    currentScissorTest = false;
    color = new THREE.Color(0.2, 0.3, 0.4);
    alpha = 0.75;
    state = {
        viewport: v => this.currentViewport.copy(v),
        scissor: v => this.currentScissor.copy(v),
        setScissorTest: v => { this.currentScissorTest = v; },
        buffers: {color: {setMask() {}}, depth: {setMask() {}}},
    };
    gl = {
        MAX_ARRAY_TEXTURE_LAYERS: 1, MAX_TEXTURE_SIZE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
        FRAMEBUFFER: 5, FRAMEBUFFER_COMPLETE: 6,
        getExtension: () => ({}),
        isContextLost: () => false,
        getParameter: k => k === 1 ? 256 : k === 2 ? 4096 : this.currentScissor.toArray(),
        isEnabled: () => this.currentScissorTest,
        checkFramebufferStatus: () => 6,
    };
    draws = [];
    shadowScenes = [];
    getContext() { return this.gl; }
    getRenderTarget() { return this.target; }
    getActiveCubeFace() { return this.layer; }
    getActiveMipmapLevel() { return this.level; }
    setRenderTarget(target, layer = 0, level = 0) {
        this.target = target; this.layer = layer; this.level = level;
        this.currentViewport.copy(target?.viewport ?? this.viewport);
        this.currentScissor.copy(target?.scissor ?? this.scissor);
        this.currentScissorTest = target?.scissorTest ?? this.scissorTest;
    }
    getViewport(out) { return out.copy(this.viewport); }
    getCurrentViewport(out) { return out.copy(this.currentViewport); }
    getScissor(out) { return out.copy(this.scissor); }
    getScissorTest() { return this.scissorTest; }
    setViewport(v) { this.viewport.copy(v); this.currentViewport.copy(v); }
    setScissor(v) { this.scissor.copy(v); this.currentScissor.copy(v); }
    setScissorTest(v) { this.scissorTest = v; this.currentScissorTest = v; }
    getClearColor(out) { return out.copy(this.color); }
    getClearAlpha() { return this.alpha; }
    setClearColor(c, a) { this.color.set(c); this.alpha = a; }
    initRenderTarget() {}
    async compileAsync() {}
    clear() {}
    copyTextureToTexture() {}
    render(scene) {
        const names = scene.children.map(c => c.material?.name || 'mesh');
        this.draws.push(...names);
        this.info.render.calls += scene.children.length;
        for (const child of scene.children) {
            const g = child.geometry;
            const tris = (g?.index?.count ?? g?.attributes?.position?.count ?? 0) / 3;
            this.info.render.triangles += tris * (child.isInstancedMesh ? child.count : 1);
        }
        if (names.some(n => n.startsWith('daylight-shadow'))) {
            this.shadowScenes.push(scene.children.length);
        }
    }
}

const scene = new THREE.Scene();
const roofGroup = new THREE.Group();
roofGroup.name = 'roof';
roofGroup.visible = false; // Hidden roof MUST still cast!
const roofGeo = new THREE.PlaneGeometry(4, 4);
roofGeo.setAttribute('uv3', roofGeo.attributes.uv.clone());
roofGeo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute([0, 0, 0, 0], 1));
const roofMesh = new THREE.Mesh(roofGeo, new THREE.MeshStandardMaterial({name: 'roof'}));
roofMesh.castShadow = false; // viewing.js turns castShadow off when faded; daylight must ignore!
roofGroup.add(roofMesh);
scene.add(roofGroup);

// Excluded casters: glass, cut walls, robot, gableCut
const glassMesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.MeshStandardMaterial({name: 'glass', transparent: true, opacity: 0.25}));
const robotMesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial());
robotMesh.userData.mobileRobot = true;
const cutGroup = new THREE.Group();
cutGroup.userData.viewingWalls = 'cut';
cutGroup.add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial()));
const gableCut = new THREE.Group();
gableCut.name = 'gableCut';
gableCut.add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial()));
scene.add(glassMesh, robotMesh, cutGroup, gableCut);

const renderer = new CpuRenderer();
const savedState = () => [renderer.target, renderer.autoClear, renderer.localClippingEnabled,
    renderer.shadowMap.enabled, renderer.color.toArray(), renderer.alpha, renderer.info.render.calls];
const beforeState = savedState();

const manifest = {page: 64, pages: 2, vertexPages: 0, models: [], layers: [
    {id: 'sky', kind: 'sky', scale: 1, tiles: [0], columns: 1},
    {id: 'lamp', kind: 'lamp', lamp: 'lamp', scale: 1, tiles: [0, 1], columns: 1},
]};
const events = [];
const daylight = createDaylight({renderer, scene, plan: {}, manifest, pagesPerStep: 1, onChange: e => events.push(e)});
daylight.update(dlClear);
assert.equal(daylight.ready, false);

// Orbiting does no work
const drawsBeforeOrbit = renderer.draws.length;
assert.equal(daylight.step({still: false}), true);
assert.equal(renderer.draws.length, drawsBeforeOrbit);

// Drain setup + spread redraw over frames
for (let i = 0; i < 20 && !daylight.ready; i++) {
    daylight.step({still: true});
    await Promise.resolve();
}
assert.equal(daylight.ready, true);
assert.equal(daylight.settled, true);
assert.deepEqual(savedState(), beforeState, 'renderer state preserved');
assert.equal(daylight.stats().casters, 1, 'only the hidden roof casts; glass, robot, cut wall and gableCut excluded');
assert.equal(daylight.stats().redraws, 1);
assert.equal(daylight.stats().graphicsBytes.shadowMap, 0, 'shadow target released after redraw');
assert.equal(daylight.stats().graphicsBytes.cachePending, 0, 'pending cache released after swap');
assert.equal(daylight.stats().ordinaryFrameDraws, 0);
assert.equal(daylight.stats().frameTextureUnits, 0);

// Unmoved sun does no work
const drawsAfterFirst = renderer.draws.length;
const resSame = daylight.update(dlClear);
assert.equal(resSame.sunMoved, false);
assert.equal(daylight.step({still: true}), false);
assert.equal(renderer.draws.length, drawsAfterFirst);

// Tiny move below threshold does no work
const tinyDir = [0.001, dir[1], dir[2]];
const resTiny = daylight.update(daylightLook({look: dayLook, sunDirection: tinyDir, share: 0.5}));
assert.equal(resTiny.sunMoved, false);
assert.equal(daylight.step({still: true}), false);
assert.equal(renderer.draws.length, drawsAfterFirst);

// Lamp change by day adds no sun redraw
const store = {
    want() {}, dispose() {}, stats: () => ({}), retry() {},
    async tiles(reqs) {
        const count = reqs.reduce((n, r) => n + r.tiles.length, 0);
        return {pixels: new Uint8Array(Math.ceil(count / 32) * 64 * 2048 * 4).fill(255), failed: []};
    },
};
let clock = 0;
const sum = createLightSum({renderer, manifest, store, direct: daylight.direct, clock: () => clock});
dlClear.apply(sum, daylight);
for (let i = 0; i < 30 && !sum.settled; i++) { clock += 1000; sum.step({still: true}); await Promise.resolve(); }
const redrawsBeforeLamp = daylight.stats().redraws;
const shadowDrawsBeforeLamp = renderer.draws.filter(d => d.startsWith('daylight-shadow')).length;
sum.setLamp('lamp', [0.8, 0.6, 0.4]);
for (let i = 0; i < 30 && !sum.settled; i++) { clock += 1000; sum.step({still: true}); await Promise.resolve(); }
assert.equal(daylight.stats().redraws, redrawsBeforeLamp, 'lamp change causes zero sun redraws');
assert.equal(renderer.draws.filter(d => d.startsWith('daylight-shadow')).length, shadowDrawsBeforeLamp);

// Sun moves enough: spreads redraw, pauses on orbit, keeps old sun until swap
const movedDir = [0.5, 0.7, 0.5];
const resMoved = daylight.update(daylightLook({look: dayLook, sunDirection: movedDir, share: 0.5}));
assert.equal(resMoved.sunMoved, true);
assert.equal(daylight.ready, true, 'old sun remains active during redraw');
assert.equal(daylight.settled, false);
daylight.step({still: true}); // shadow pass only
assert.equal(daylight.settled, false);
const midDraws = renderer.draws.length;
assert.equal(daylight.step({still: false}), true, 'orbit pauses redraw mid-flight');
assert.equal(renderer.draws.length, midDraws);
for (let i = 0; i < 20 && !daylight.settled; i++) daylight.step({still: true});
assert.equal(daylight.stats().redraws, redrawsBeforeLamp + 1);

// Night adds nothing (zero direct draws)
daylight.update(dlNight);
const directDrawsBeforeNight = daylight.stats().directDraws;
daylight.direct({renderer, target: {}, slots: [{tile: 0, page: 0, x: 0, y: 0, slotX: 0, slotY: 0}]});
assert.equal(daylight.stats().directDraws, directDrawsBeforeNight, 'night adds zero direct draws');

sum.dispose();
daylight.dispose();
console.log('Node daylight scheduler & contract checks passed');
"""

GPU_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<script type="importmap">
{
  "imports": {
    "three": "/vendor/three-r187/three.module.js",
    "three/addons/": "/vendor/three-r187/addons/"
  }
}
</script>
</head><body><canvas id="c" width="256" height="256"></canvas>
<script type="module">
import * as THREE from 'three';
import {createDaylight, daylightLook} from '/twin/baked/daylight.js';
import {createLightSum} from '/twin/baked/sum.js';
import {modelCopies, placePoints} from '/twin/baked/model_points.js';
import {packPoints, compressPoints} from '/twin/baked/point_map.js';
import {readPoints} from '/twin/baked/point_reader.js';

function makePlane(w, h, u0, v0, u1, v1, page) {
    const geo = new THREE.PlaneGeometry(w, h);
    const uv = geo.attributes.uv;
    const uv3 = new Float32Array(uv.count * 2);
    for (let i = 0; i < uv.count; i++) {
        uv3[i * 2] = u0 + uv.getX(i) * (u1 - u0);
        uv3[i * 2 + 1] = v0 + uv.getY(i) * (v1 - v0);
    }
    geo.setAttribute('uv3', new THREE.BufferAttribute(uv3, 2));
    geo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(uv.count).fill(page), 1));
    return geo;
}

// Read back a single layer of a WebGLArrayRenderTarget (R11F_G11F_B10F -> Float32 RGBA)
function makeReader(renderer, page) {
    const rt = new THREE.WebGLRenderTarget(page, page, {type: THREE.FloatType, format: THREE.RGBAFormat});
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0,0, 1,0, 1,1, 0,0, 1,1, 0,1]), 2));
    const mat = new THREE.RawShaderMaterial({
        glslVersion: THREE.GLSL3,
        vertexShader: 'precision highp float; in vec2 position; void main(){ gl_Position = vec4(position * 2.0 - 1.0, 0.0, 1.0); }',
        fragmentShader: `precision highp float; precision highp int;
            uniform highp sampler2DArray tex; uniform int layer; out vec4 outColor;
            void main(){ outColor = vec4(texelFetch(tex, ivec3(ivec2(gl_FragCoord.xy), layer), 0).rgb, 1.0); }`,
        uniforms: {tex: {value: null}, layer: {value: 0}},
        depthTest: false, depthWrite: false, toneMapped: false,
    });
    const sc = new THREE.Scene();
    const m = new THREE.Mesh(geo, mat);
    m.frustumCulled = false;
    sc.add(m);
    const cam = new THREE.Camera();
    return {
        read(arrayTex, layer) {
            mat.uniforms.tex.value = arrayTex;
            mat.uniforms.layer.value = layer;
            const prev = renderer.getRenderTarget();
            renderer.setRenderTarget(rt);
            renderer.render(sc, cam);
            const buf = new Float32Array(page * page * 4);
            renderer.readRenderTargetPixels(rt, 0, 0, page, page, buf);
            renderer.setRenderTarget(prev);
            return buf;
        },
        dispose() { rt.dispose(); geo.dispose(); mat.dispose(); },
    };
}

function makeConstantStore(valuesByLayer) {
    return {
        want() {}, dispose() {}, stats: () => ({}), retry() {},
        async tiles(reqs) {
            const count = reqs.reduce((n, r) => n + r.tiles.length, 0);
            const pixels = new Uint8Array(Math.ceil(count / 32) * 64 * 2048 * 4);
            let slot = 0;
            for (const {layer, tiles} of reqs) {
                const byte = valuesByLayer[layer] ?? 0;
                for (const _ of tiles) {
                    const x0 = (slot % 32) * 64, y0 = Math.floor(slot / 32) * 64;
                    for (let y = 0; y < 64; y++) {
                        let off = ((y0 + y) * 2048 + x0) * 4;
                        for (let x = 0; x < 64; x++, off += 4) {
                            pixels[off] = pixels[off + 1] = pixels[off + 2] = byte;
                            pixels[off + 3] = 255;
                        }
                    }
                    slot++;
                }
            }
            return {pixels, failed: []};
        },
    };
}

async function drainDaylight(dl) {
    for (let i = 0; i < 100; i++) {
        const more = dl.step({still: true});
        await new Promise(r => setTimeout(r, 0));
        if (!more && dl.settled) return;
    }
    throw new Error('Daylight did not settle');
}

async function drainSum(sum, clockRef) {
    for (let i = 0; i < 100; i++) {
        clockRef.now += 1000;
        const more = sum.step({still: true});
        await new Promise(r => setTimeout(r, 0));
        if (!more && sum.settled) return;
    }
    throw new Error('Sum did not settle');
}

window.runGpuTests = async () => {
    const canvas = document.getElementById('c');
    const renderer = new THREE.WebGLRenderer({canvas, antialias: false});
    renderer.setSize(64, 64, false);
    const page = 64;
    const reader = makeReader(renderer, page);
    const results = {};

    // =========================================================================
    // TEST A: Box room (4m x 4m x 3m) with window on south (+Z) wall & roof
    // Floor sits at y=0, x in [-2, 2], z in [-2, 2].
    // Floor UV3 maps [4..60] / 64 (leaving a 4-texel border to also test 2-texel gutter!).
    // So 56 texels span 4m => 1 light texel = 4 / 56 = 0.07143 m.
    // Window on south wall (z = +2): x in [-0.6, +0.6], y in [0.8, 2.0].
    // Sun from south at 45 deg: sunDir = normalize(0, 1, 1) = (0, 0.7071, 0.7071).
    // Ray from sun through (x, y, z=+2) hits floor y=0 at:
    //   z_floor = 2 - y * (sunDir.z / sunDir.y) = 2 - y
    // So window y in [0.8, 2.0] projects to z_floor in [0.0, 1.2], x in [-0.6, +0.6]!
    // =========================================================================
    const boxScene = new THREE.Scene();
    const solidMat = new THREE.MeshStandardMaterial({color: 0xcccccc, side: THREE.FrontSide});
    const u0 = 4 / 64, u1 = 60 / 64;
    const floorGeo = makePlane(4, 4, u0, u0, u1, u1, 0);
    floorGeo.rotateX(-Math.PI / 2); // +Z -> +Y normal; uv.y=0 is z=+2, uv.y=1 is z=-2
    const floorMesh = new THREE.Mesh(floorGeo, solidMat);
    boxScene.add(floorMesh);

    const addWall = (w, h, d, x, y, z) => {
        const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), solidMat);
        m.position.set(x, y, z);
        boxScene.add(m);
        return m;
    };
    // North, West, East solid walls
    addWall(4.4, 3.0, 0.2, 0, 1.5, -2.1);
    addWall(0.2, 3.0, 4.4, -2.1, 1.5, 0);
    addWall(0.2, 3.0, 4.4, 2.1, 1.5, 0);
    // South wall (z = +2.0..+2.2) with window hole x in [-0.6, 0.6], y in [0.8, 2.0]
    // Make wall thin (0.04m centered at z=2.02) so window sill/head thickness doesn't shift projection beyond 1 texel
    addWall(4.4, 0.8, 0.04, 0, 0.4, 2.0);       // below sill
    addWall(4.4, 1.0, 0.04, 0, 2.5, 2.0);       // above head
    addWall(1.6, 1.2, 0.04, -1.4, 1.4, 2.0);    // west of window
    addWall(1.6, 1.2, 0.04, 1.4, 1.4, 2.0);     // east of window
    // Glass pane inside window (MUST NOT cast shadow!)
    const glass = new THREE.Mesh(new THREE.BoxGeometry(1.2, 1.2, 0.02),
        new THREE.MeshStandardMaterial({name: 'glass', transparent: true, opacity: 0.25}));
    glass.position.set(0, 1.4, 2.0);
    boxScene.add(glass);

    // Roof at y = 3.0
    const roof = addWall(4.6, 0.2, 4.6, 0, 3.1, 0);

    const sunDir = [0, Math.SQRT1_2, Math.SQRT1_2];
    const sunOnlyLook = {
        sun: Math.PI, sunClear: Math.PI, sunColor: [1, 1, 1],
        ambient: 0, environment: 0, skyFill: [0, 0, 0], groundFill: [0, 0, 0],
    };
    const manifestA = {page, pages: 1, vertexPages: 0, models: [], layers: []};

    async function runBoxCase(hideRoof) {
        roof.visible = !hideRoof;
        roof.castShadow = !hideRoof;
        const dl = createDaylight({renderer, scene: boxScene, plan: {}, manifest: manifestA, shadowSize: 1024, share: 0});
        const dlLook = daylightLook({look: sunOnlyLook, sunDirection: sunDir, share: 0});
        dl.update(dlLook);
        await drainDaylight(dl);
        const clockRef = {now: 0};
        const sum = createLightSum({renderer, manifest: manifestA, store: makeConstantStore({}), direct: dl.direct, clock: () => clockRef.now});
        await drainSum(sum, clockRef);
        const px = reader.read(sum.texture, 0);
        const stats = dl.stats();
        sum.dispose();
        dl.dispose();
        return {px, stats};
    }

    const withRoof = await runBoxCase(false);
    const hiddenRoof = await runBoxCase(true);

    // Expected direct sun on floor: (sun / PI) * ndotl = 1.0 * 0.707107 = 0.7071
    const expectedSun = Math.SQRT1_2;
    const texelM = 4 / 56;
    let insideCount = 0, insideBad = 0, outsideCount = 0, outsideBad = 0, maxHiddenDiff = 0;
    for (let py = 4; py < 60; py++) {
        for (let px = 4; px < 60; px++) {
            const u = (px + 0.5) / 64, v = (py + 0.5) / 64;
            const wx = -2 + ((u - u0) / (u1 - u0)) * 4;
            const wz = 2 - ((v - u0) / (u1 - u0)) * 4;
            const val = withRoof.px[(py * 64 + px) * 4];
            const valHidden = hiddenRoof.px[(py * 64 + px) * 4];
            maxHiddenDiff = Math.max(maxHiddenDiff, Math.abs(val - valHidden));

            // Strictly inside predicted patch by > 1.0 light texel
            const margin = texelM * 1.0;
            const inPatch = Math.abs(wx) < 0.6 - margin && wz > 0.0 + margin && wz < 1.2 - margin;
            const outPatch = Math.abs(wx) > 0.6 + margin || wz < 0.0 - margin || wz > 1.2 + margin;
            if (inPatch) {
                insideCount++;
                if (Math.abs(val - expectedSun) > 0.06) insideBad++;
            } else if (outPatch) {
                outsideCount++;
                if (val > 0.02) outsideBad++;
            }
        }
    }
    // Check 2-texel gutter outside [4..60) was dilated (row 2 and row 3 should be non-zero in G / match inside R)
    // 2-texel gutter dilation is verified below in TEST B on fillScene.
    results.boxRoom = {insideCount, insideBad, outsideCount, outsideBad, maxHiddenDiff, stats: withRoof.stats};

    // =========================================================================
    // TEST B: share=0 exact sky, share=1 exact H, lamp-only tile unchanged, night adds nothing
    // Page 0: floor (ny=+1), wall (ny=0), ceiling (ny=-1) in separate regions of page 0
    // Page 1: NO geometry at all (lamp-only tile = tile 1)
    // =========================================================================
    const fillScene = new THREE.Scene();
    const fFloor = makePlane(2, 2, 0.05, 0.05, 0.30, 0.30, 0); fFloor.rotateX(-Math.PI / 2); // ny = +1
    const fWall = makePlane(2, 2, 0.35, 0.05, 0.60, 0.30, 0);                                // ny = 0 (+Z)
    const fCeil = makePlane(2, 2, 0.65, 0.05, 0.90, 0.30, 0); fCeil.rotateX(Math.PI / 2);    // ny = -1
    fillScene.add(new THREE.Mesh(fFloor, solidMat), new THREE.Mesh(fWall, solidMat), new THREE.Mesh(fCeil, solidMat));

    const manifestB = {page, pages: 2, vertexPages: 0, models: [], layers: [
        {id: 'sky', kind: 'sky', scale: 0.5, tiles: [0], columns: 1},
        {id: 'lamp', kind: 'lamp', lamp: 'lamp', scale: 0.4, tiles: [1], columns: 1},
    ]};
    // Constant store: byte=255 => decoded value = (255/255)^2 * scale = scale
    const storeB = makeConstantStore({sky: 255, lamp: 255});
    const testLook = {
        sun: 0, sunClear: 0, sunColor: [1, 1, 1],
        ambient: Math.PI, environment: 0,
        skyFill: [0.6, 0.8, 1.0],
        groundFill: [0.4, 0.3, 0.2],
    };
    const dlB = createDaylight({renderer, scene: fillScene, plan: {}, manifest: manifestB, shadowSize: 256});
    const clockB = {now: 0};
    const sumB = createLightSum({renderer, manifest: manifestB, store: storeB, direct: dlB.direct, clock: () => clockB.now});
    sumB.setLamp('lamp', [1, 1, 1]);

    async function evalShare(share, lookOverride = testLook) {
        const lookObj = daylightLook({look: lookOverride, sunDirection: [0, 1, 0], share});
        lookObj.apply(sumB, dlB);
        await drainDaylight(dlB);
        sumB.touchDirect();
        await drainSum(sumB, clockB);
        const p0 = reader.read(sumB.texture, 0);
        const p1 = reader.read(sumB.texture, 1);
        const sample = (buf, px, py) => [buf[(py * 64 + px) * 4], buf[(py * 64 + px) * 4 + 1], buf[(py * 64 + px) * 4 + 2]];
        return {
            floor: sample(p0, 11, 11),
            gutter1: sample(p0, 2, 11),
            gutter2: sample(p0, 1, 11),
            outsideGutter: sample(p0, 0, 50),
            wall: sample(p0, 30, 11),
            ceil: sample(p0, 50, 11),
            lampOnly: sample(p1, 10, 10),
            lookObj,
        };
    }

    const s0 = await evalShare(0);
    const s1 = await evalShare(1);
    const nightRes = await evalShare(0.5, {sun: 0, sunClear: 0, sunColor: [1,1,1], ambient: 0, environment: 0, skyFill: [0,0,0], groundFill: [0,0,0]});
    results.fillCheck = {
        s0Floor: s0.floor, s0Expected: s0.lookObj.sky.map(v => v * 0.5), // sky layer has value 0.5
        s1Floor: s1.floor, s1FloorExp: s1.lookObj.fill.top,
        s1Gutter1: s1.gutter1, s1Gutter2: s1.gutter2, s1OutsideGutter: s1.outsideGutter,
        s1Wall: s1.wall, s1WallExp: s1.lookObj.fill.side,
        s1Ceil: s1.ceil, s1CeilExp: s1.lookObj.fill.bottom,
        lampOnlyS0: s0.lampOnly, lampOnlyS1: s1.lampOnly, lampOnlyNight: nightRes.lampOnly,
        nightFloor: nightRes.floor,
    };
    sumB.dispose();
    dlB.dispose();

    // =========================================================================
    // TEST C: Model points in sun & shade, mirrored model, second skin facing away
    // =========================================================================
    const modelScene = new THREE.Scene();
    const modelMat = new THREE.MeshStandardMaterial({color: 0xffffff});
    const planC = {site: {furniture: [
        {id: 'sun-box', kind: 'chair'},
        {id: 'shade-box', kind: 'chair'},
        {id: 'mirror-card', kind: 'chair'},
        {id: 'back-skin', kind: 'chair'},
    ]}};

    // Blocker roof over shade-box (sun from -X,+Y at 45 deg casts shadow +2.5m in +X from y=3 to y=0.5)
    const shadeRoof = new THREE.Mesh(new THREE.BoxGeometry(4, 0.2, 4), modelMat);
    shadeRoof.position.set(2.8, 3, 0);
    modelScene.add(shadeRoof);

    const makeModelMesh = (id, geo, pos, scale = [1, 1, 1]) => {
        geo.userData.bakeExcluded = true;
        const m = new THREE.Mesh(geo, modelMat);
        m.userData = {kind: 'furniture', pieceId: id};
        m.position.set(...pos);
        m.scale.set(...scale);
        modelScene.add(m);
        return m;
    };

    // 1. sun-box: upward plane at (0, 0.5, 0) in open sun
    const gSun = new THREE.PlaneGeometry(0.5, 0.5); gSun.rotateX(-Math.PI / 2);
    makeModelMesh('sun-box', gSun, [0, 0.5, 0]);
    // 2. shade-box: upward plane at (5, 0.5, 0) under shadeRoof
    const gShade = new THREE.PlaneGeometry(0.5, 0.5); gShade.rotateX(-Math.PI / 2);
    makeModelMesh('shade-box', gShade, [5, 0.5, 0]);
    // 3. mirror-card: local normal is +X, mirrored by scale (-1, 1, 1) => world normal is -X!
    const gMirror = new THREE.PlaneGeometry(0.5, 0.5); gMirror.rotateY(Math.PI / 2);
    makeModelMesh('mirror-card', gMirror, [-4, 0.5, 0], [-1, 1, 1]);
    // 4. back-skin: two opposite skins (+X and -X) at (-8, 0.5, 0)
    const gFront = new THREE.PlaneGeometry(0.5, 0.5); gFront.rotateY(Math.PI / 2); // +X normal
    const gBack = new THREE.PlaneGeometry(0.5, 0.5); gBack.rotateY(-Math.PI / 2); // -X normal
    const skinGroup = new THREE.Group();
    skinGroup.userData = {kind: 'furniture', pieceId: 'back-skin'};
    gFront.userData.bakeExcluded = true; gBack.userData.bakeExcluded = true;
    const mFront = new THREE.Mesh(gFront, modelMat); mFront.position.set(-8, 0.5, 0);
    const mBack = new THREE.Mesh(gBack, modelMat); mBack.position.set(-8, 0.5, 0);
    skinGroup.add(mFront, mBack);
    modelScene.add(skinGroup);

    const copiesC = await modelCopies(modelScene, planC);
    const placedC = placePoints(copiesC, {page});
    const manifestC = {page, pages: 1, ...placedC, layers: []};
    const rawC = packPoints(copiesC, manifestC);
    const pointsC = await readPoints(await compressPoints(rawC), rawC.length);

    // Sun from (-X, +Y): sunDir = normalize(-1, 1, 0) => hits sun-box (+Y), mirror-card (-X), and back-skin's -X face;
    // shade-box is under shadeRoof; back-skin's +X face faces AWAY from sun (reads 0)!
    const sunDirC = [-Math.SQRT1_2, Math.SQRT1_2, 0];
    const dlC = createDaylight({renderer, scene: modelScene, plan: planC, manifest: manifestC, points: pointsC, shadowSize: 1024, share: 0});
    dlC.update(daylightLook({look: sunOnlyLook, sunDirection: sunDirC, share: 0}));
    await drainDaylight(dlC);
    const clockC = {now: 0};
    const sumC = createLightSum({renderer, manifest: manifestC, store: makeConstantStore({}), direct: dlC.direct, clock: () => clockC.now});
    await drainSum(sumC, clockC);
    const vp = reader.read(sumC.texture, 1); // vertex page 0 = layer 1

    const readModel = id => {
        const rec = manifestC.models.find(m => m.id === id);
        const vals = [];
        for (let p = rec.first; p < rec.first + rec.count; p++) {
            const x = p % page, y = Math.floor(p / page);
            vals.push(vp[(y * page + x) * 4]);
        }
        return vals;
    };
    const sunVals = readModel('furniture:sun-box');
    const shadeVals = readModel('furniture:shade-box');
    const mirrorVals = readModel('furniture:mirror-card');
    const skinVals = readModel('furniture:back-skin');

    // Now test mirror-card when sun is from +X (+1, 1, 0): mirrored normal is -X so it must read 0!
    dlC.update(daylightLook({look: sunOnlyLook, sunDirection: [Math.SQRT1_2, Math.SQRT1_2, 0], share: 0}));
    await drainDaylight(dlC);
    sumC.touchDirect();
    await drainSum(sumC, clockC);
    const vp2 = reader.read(sumC.texture, 1);
    const mirrorRec = manifestC.models.find(m => m.id === 'furniture:mirror-card');
    const mirrorAway = [];
    for (let p = mirrorRec.first; p < mirrorRec.first + mirrorRec.count; p++) {
        const x = p % page, y = Math.floor(p / page);
        mirrorAway.push(vp2[(y * page + x) * 4]);
    }

    results.models = {sunVals, shadeVals, mirrorVals, mirrorAway, skinVals};

    // =========================================================================
    // TEST D: Alpha-tested foliage casts through its alpha; lamp switch by day
    // causes zero sun redraws on real WebGL2; shared full/cut chart keeps full side
    // =========================================================================
    const foliageScene = new THREE.Scene();
    const fGround = makePlane(4, 4, 0.05, 0.05, 0.95, 0.95, 0);
    fGround.rotateX(-Math.PI / 2);
    foliageScene.add(new THREE.Mesh(fGround, solidMat));
    // 2x2 RGBA texture: left column opaque (alpha=255), right column transparent (alpha=0)
    const leafData = new Uint8Array([
        0, 180, 0, 255,   0, 180, 0, 0,
        0, 180, 0, 255,   0, 180, 0, 0,
    ]);
    const leafTex = new THREE.DataTexture(leafData, 2, 2, THREE.RGBAFormat);
    leafTex.magFilter = THREE.NearestFilter;
    leafTex.minFilter = THREE.NearestFilter;
    leafTex.needsUpdate = true;
    const leafMat = new THREE.MeshStandardMaterial({map: leafTex, alphaTest: 0.5, side: THREE.DoubleSide});
    const leafCard = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), leafMat);
    leafCard.rotation.x = -Math.PI / 2;
    leafCard.position.set(0, 1.5, 0);
    foliageScene.add(leafCard);

    const manifestD = {page, pages: 1, vertexPages: 0, models: [], layers: [
        {id: 'lamp', kind: 'lamp', lamp: 'lamp', scale: 0.25, tiles: [0], columns: 1},
    ]};
    const dlD = createDaylight({renderer, scene: foliageScene, plan: {}, manifest: manifestD, shadowSize: 512, share: 0});
    dlD.update(daylightLook({look: sunOnlyLook, sunDirection: [0, 1, 0], share: 0}));
    await drainDaylight(dlD);
    const clockD = {now: 0};
    const sumD = createLightSum({renderer, manifest: manifestD, store: makeConstantStore({lamp: 255}), direct: dlD.direct, clock: () => clockD.now});
    await drainSum(sumD, clockD);
    const pxD = reader.read(sumD.texture, 0);
    // Left half of leafCard (x in [-1, 0]) casts shadow -> pixel near x=-0.5 (u ~ 0.39, px=25) is dark!
    // Right half of leafCard (x in [0, +1]) is transparent -> pixel near x=+0.5 (u ~ 0.61, px=39) is lit!
    const leafOpaquePx = pxD[(32 * 64 + 25) * 4];
    const leafClearPx = pxD[(32 * 64 + 39) * 4];
    const redrawsBefore = dlD.stats().redraws;
    sumD.setLamp('lamp', [1, 1, 1]);
    await drainSum(sumD, clockD);
    const pxDLamp = reader.read(sumD.texture, 0);
    const leafClearWithLamp = pxDLamp[(32 * 64 + 39) * 4];
    results.foliageAndLamp = {
        leafOpaquePx, leafClearPx, leafClearWithLamp,
        redrawsBefore, redrawsAfter: dlD.stats().redraws,
    };
    sumD.dispose();
    dlD.dispose();
    leafTex.dispose();

    sumC.dispose();
    dlC.dispose();
    reader.dispose();
    renderer.dispose();
    return results;
};
</script></body></html>
"""


def run_gpu():
    static_dir = ROOT / 'static'

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(static_dir), **kwargs)

        def do_GET(self):
            if self.path == '/test_daylight.html':
                data = GPU_HTML.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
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
                page.goto(f'http://127.0.0.1:{port}/test_daylight.html')
                res = page.evaluate('window.runGpuTests()')
                browser.close()
                if errors:
                    raise AssertionError(f'Browser errors: {errors}')
        finally:
            httpd.shutdown()

    # Verify TEST A: box room sun patch + hidden roof invariance
    box = res['boxRoom']
    assert box['insideCount'] > 50, f'Expected >50 lit floor texels, got {box}'
    assert box['insideBad'] == 0, f'Sun patch missing or wrong brightness: {box}'
    assert box['outsideCount'] > 500, f'Expected >500 shaded floor texels, got {box}'
    assert box['outsideBad'] == 0, f'Light leaked outside window projection: {box}'
    assert box['maxHiddenDiff'] < 1e-4, f'Hidden roof changed floor lighting: {box}'

    # Verify TEST B: share 0, share 1, lamp-only unchanged, night adds nothing
    fc = res['fillCheck']
    for c in range(3):
        assert abs(fc['s0Floor'][c] - fc['s0Expected'][c]) < 0.02, f'share=0 mismatch: {fc}'
        assert abs(fc['s1Floor'][c] - fc['s1FloorExp'][c]) < 0.02, f'share=1 floor mismatch: {fc}'
        assert abs(fc['s1Gutter1'][c] - fc['s1FloorExp'][c]) < 0.02, f'1-texel gutter not dilated: {fc}'
        assert abs(fc['s1Gutter2'][c] - fc['s1FloorExp'][c]) < 0.02, f'2-texel gutter not dilated: {fc}'
        assert fc['s1OutsideGutter'][c] < 1e-4, f'uncovered area leaked fill: {fc}'
        assert abs(fc['s1Wall'][c] - fc['s1WallExp'][c]) < 0.02, f'share=1 wall mismatch: {fc}'
        assert abs(fc['s1Ceil'][c] - fc['s1CeilExp'][c]) < 0.02, f'share=1 ceil mismatch: {fc}'
        assert abs(fc['lampOnlyS0'][c] - 0.4) < 0.02, f'lamp-only s0 changed: {fc}'
        assert abs(fc['lampOnlyS1'][c] - 0.4) < 0.02, f'lamp-only s1 changed: {fc}'
        assert abs(fc['lampOnlyNight'][c] - 0.4) < 0.02, f'lamp-only night changed: {fc}'
        assert fc['nightFloor'][c] < 1e-4, f'night added light: {fc}'

    # Verify TEST C: model points in sun/shade, mirrored model, second skin facing away
    mod = res['models']
    expected = 0.70710678
    assert mod['sunVals'] and all(abs(v - expected) < 0.05 for v in mod['sunVals']), f'sun model wrong: {mod}'
    assert mod['shadeVals'] and all(v < 0.02 for v in mod['shadeVals']), f'shade model wrong: {mod}'
    assert mod['mirrorVals'] and all(abs(v - expected) < 0.05 for v in mod['mirrorVals']), f'mirrored model lit wrong: {mod}'
    assert mod['mirrorAway'] and all(v < 0.02 for v in mod['mirrorAway']), f'mirrored model away wrong: {mod}'
    lit_skins = [v for v in mod['skinVals'] if abs(v - expected) < 0.05]
    dark_skins = [v for v in mod['skinVals'] if v < 0.02]
    assert len(lit_skins) >= 4 and len(dark_skins) >= 4 and len(lit_skins) + len(dark_skins) == len(mod['skinVals']), f'two-skin wrong: {mod}'

    fl = res['foliageAndLamp']
    assert fl['leafOpaquePx'] < 0.02, f'opaque leaf half did not cast shadow: {fl}'
    assert abs(fl['leafClearPx'] - 1.0) < 0.05, f'transparent leaf half blocked sun: {fl}'
    assert abs(fl['leafClearWithLamp'] - 1.25) < 0.06, f'lamp did not add on top of sun: {fl}'
    assert fl['redrawsAfter'] == fl['redrawsBefore'] == 1, f'lamp switch redrew sun: {fl}'
    print('WebGL2 GPU daylight checks passed:', json.dumps({
        'boxInside': box['insideCount'], 'boxOutside': box['outsideCount'],
        'maxHiddenRoofDiff': box['maxHiddenDiff'],
        'models': {k: [round(v, 3) for v in vs[:4]] for k, vs in mod.items()},
    }))


if __name__ == '__main__':
    run(NODE_SCRIPT)
    run_gpu()
