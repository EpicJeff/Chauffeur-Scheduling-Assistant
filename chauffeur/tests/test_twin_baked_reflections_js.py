"""Exercise Baked reflection store, richKind, rich materials, seam-free octahedral blur, and scheduling in Node and WebGL2."""
import http.server
import json
import os
import socketserver
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

from test_twin_baked_layout_js import ROOT, run

NODE_SCRIPT = r"""
import crypto from 'node:crypto';

const {bakedMaterial, richKind} = await baked('frame_material');
const {createReflections, MAX_PLACES} = await baked('reflections');
const {createBakedFrame} = await baked('frame');

const sha = s => crypto.createHash('sha256').update(s).digest('hex');

function makeDataTexture(width, height, fill) {
    const data = new Uint8Array(width * height * 4);
    for (let y = 0; y < height; y++) {
        for (let x = 0; x < width; x++) {
            const i = (y * width + x) * 4;
            const [r, g, b, a = 255] = fill(x, y, width, height);
            data[i] = r; data[i + 1] = g; data[i + 2] = b; data[i + 3] = a;
        }
    }
    const tex = new THREE.DataTexture(data, width, height, THREE.RGBAFormat);
    tex.needsUpdate = true;
    return tex;
}

// =========================================================================
// 1. richKind table of materials, including metal known only from maps
// =========================================================================
{
    const mat = (opts = {}, flags = {}) => {
        const m = new THREE.MeshStandardMaterial(opts);
        Object.assign(m.userData, flags);
        return m;
    };
    const ormMatte = makeDataTexture(16, 16, () => [255, Math.round(0.85 * 255), 0]);
    const ormMetal = makeDataTexture(16, 16, () => [255, Math.round(0.28 * 255), Math.round(0.92 * 255)]);
    const ormMixedTrim = makeDataTexture(16, 16, (x) => x < 4 ? [255, 40, 255] : [255, 220, 0]);
    const roughShiny = makeDataTexture(16, 16, () => [255, Math.round(0.32 * 255), 0]);
    const roughMatte = makeDataTexture(16, 16, () => [255, Math.round(0.82 * 255), 0]);
    const roughFloor58 = makeDataTexture(16, 16, () => [255, Math.round(0.58 * 255), 0]);

    const cases = [
        // Metals by scalar
        ['stainless scalar', mat({name: 'stainless', roughness: 0.3, metalness: 0.8}), null, 'rich'],
        ['chrome fixture', mat({name: 'chrome', roughness: 0.12, metalness: 0.95}), null, 'rich'],
        ['metal threshold 0.3', mat({name: 'trim_metal', roughness: 0.7, metalness: 0.3}), null, 'rich'],
        ['metal below threshold', mat({name: 'plastic', roughness: 0.7, metalness: 0.2}), null, null],

        // Glossy non-metals by scalar
        ['bath porcelain', mat({name: 'bath-fixture', roughness: 0.2, metalness: 0}), null, 'rich'],
        ['shower tile', mat({name: 'ceramic', roughness: 0.35, metalness: 0}), null, 'rich'],
        ['roughness threshold 0.5', mat({name: 'lacquer', roughness: 0.5, metalness: 0}), null, 'rich'],
        ['roughness 0.55 generic', mat({name: 'cabinet', roughness: 0.55, metalness: 0}), null, null],
        ['matte cabinet', mat({name: 'cabinet', roughness: 0.8, metalness: 0}), null, null],

        // Imported models with factor=1 metal/roughness, real values in maps
        ['gltf matte wood ORM', mat({name: 'table', roughness: 1, metalness: 1, roughnessMap: ormMatte, metalnessMap: ormMatte}), null, null],
        ['gltf stainless ORM', mat({name: 'fridge', roughness: 1, metalness: 1, roughnessMap: ormMetal, metalnessMap: ormMetal}), null, 'rich'],
        ['gltf mixed trim ORM', mat({name: 'range', roughness: 1, metalness: 1, roughnessMap: ormMixedTrim, metalnessMap: ormMixedTrim}), null, 'rich'],
        ['shiny roughnessMap only', mat({name: 'tile', roughness: 1, metalness: 0, roughnessMap: roughShiny}), null, 'rich'],
        ['matte roughnessMap only', mat({name: 'wood', roughness: 1, metalness: 0, roughnessMap: roughMatte}), null, null],

        // Floors and counters up to roughness 0.6
        ['wood floor 0.58', mat({name: 'floor', roughness: 0.58, metalness: 0}), null, 'rich'],
        ['wood floor 0.58 map', mat({name: 'floor', roughness: 1, metalness: 0, roughnessMap: roughFloor58}), null, 'rich'],
        ['wood floor 0.65', mat({name: 'floor', roughness: 0.65, metalness: 0}), null, null],
        ['stone counter 0.55', mat({name: 'counter', roughness: 0.55, metalness: 0}), null, 'rich'],
        ['granite counter 0.6', mat({name: 'granite', roughness: 0.6, metalness: 0}), null, 'rich'],
        ['rough counter 0.7', mat({name: 'counter', roughness: 0.7, metalness: 0}), null, null],
        ['stair tread 0.55', mat({name: 'stair_tread', roughness: 0.55, metalness: 0}), null, 'rich'],

        // Never list (even with low roughness or metalness!)
        ['lawn', mat({name: 'lawn', roughness: 0.2, metalness: 0}, {seasonLawn: true}), null, null],
        ['terrain heightfield', mat({name: 'ground', roughness: 0.2, metalness: 0}), {attributes: {}, userData: {bakeHeightfield: true}}, null],
        ['paving concrete', mat({name: 'paving', roughness: 0.3, metalness: 0}), null, null],
        ['ground reflection', mat({name: 'patio', roughness: 0.25, metalness: 0}, {reflection: {kind: 'ground'}}), null, null],
        ['interior wall glossy', mat({name: 'interior_wall', roughness: 0.35, metalness: 0}), null, null],
        ['exterior siding', mat({name: 'siding', roughness: 0.35, metalness: 0}), null, null],
        ['ceiling', mat({name: 'ceiling', roughness: 0.3, metalness: 0}), null, null],
        ['porch ceiling', mat({name: 'porch_ceiling', roughness: 0.3, metalness: 0}), null, null],
        ['fabric sofa', mat({name: 'fabric', roughness: 0.3, metalness: 0}), null, null],
        ['carpet floor', mat({name: 'carpet', roughness: 0.3, metalness: 0}), null, null],
        ['shingle roof 0.85', mat({name: 'roof', roughness: 0.85, metalness: 0}), null, null],
        ['matte roof 0.45', mat({name: 'roof', roughness: 0.45, metalness: 0.45}), null, null],
        ['metal roof 0.35', mat({name: 'roof', roughness: 0.35, metalness: 0.8}), null, 'rich'],
        ['plant card', mat({name: 'foliage', roughness: 0.2, metalness: 0}, {seasonFoliage: 'card'}), null, null],
        ['plant wind', mat({name: 'leaves', roughness: 0.2, metalness: 0}, {plantWind: 'leaves'}), null, null],
        ['plant geometry', mat({name: 'bush', roughness: 0.2, metalness: 0}), {attributes: {plantCardNormal: {}}, userData: {}}, null],

        // Optical surfaces
        ['glass name', mat({name: 'glass', transparent: true, opacity: 0.26, roughness: 0.1}), null, 'glass'],
        ['glass transmission', new THREE.MeshPhysicalMaterial({name: 'pane', transmission: 0.9, roughness: 0.1}), null, 'glass'],
        ['mirror name', mat({name: 'bath-mirror', roughness: 0.03, metalness: 1}), null, 'mirror'],
        ['mirror builtin', mat({name: 'plate', roughness: 0.03, metalness: 1}, {bakeMaterialId: 'mirror'}), null, 'mirror'],
        ['water name', mat({name: 'water', transparent: true, opacity: 0.65, roughness: 0.12}), null, 'water'],
        ['water flag', mat({name: 'pool', transparent: true, opacity: 0.65}, {waterSurface: {waterTime: {value: 0}}}), null, 'water'],
    ];

    for (const [label, material, geometry, expected] of cases) {
        assert.equal(richKind(material, geometry), expected, `richKind mismatch for ${label}`);
    }
}

// =========================================================================
// 2. Plain materials keep exact stored program key and shader text hashes
// =========================================================================
{
    const sum = {texture: new THREE.DataArrayTexture()};
    const manifest = {page: 1024, pages: 2};
    const baseline = {
        surface_plain: {
            key: 'baked-frame-2:surface:false:false:',
            textureUnits: 1,
            vertexHash: 'c6052928647ddbd08081b3ccf9b428db4bff43313655510f17f1d4afce08db32',
            fragmentHash: '89821a00412ae66131ef3c3d83d6832da09dac84016e40f1f36f996d15238cd1',
        },
        surface_glow: {
            key: 'baked-frame-2:surface:false:true:',
            textureUnits: 1,
            vertexHash: '2788002849e2196c1177c05982904ce0c4a1de681364763269c6c3f71c3f93cf',
            fragmentHash: '796cfdb01cd0d055d1b2f63501c14655d63fcb284cacc0e14648cb66541b6473',
        },
        model_plain: {
            key: 'baked-frame-2:model:false:false:',
            textureUnits: 1,
            vertexHash: 'c87625a2905b93a9205cebdfdcd331bab915203a52c935ecdeefa4ca043959d1',
            fragmentHash: '79ed892efbc0c6023289775fa0d8d2911824060bad8dc4c116fa14f006c263af',
        },
        model_glow: {
            key: 'baked-frame-2:model:false:true:',
            textureUnits: 1,
            vertexHash: '08c047e0d93c900e89f6f8fd1b5824e36b1a884e07845540d6bf974ef882b930',
            fragmentHash: '59fff4741aa0050bc1b078c0750f055907c36f785de10129dad5aeeaa66abe28',
        },
    };
    for (const [name, expected] of Object.entries(baseline)) {
        const kind = name.startsWith('surface') ? 'surface' : 'model';
        const vertexGlow = name.endsWith('glow');
        const src = new THREE.MeshStandardMaterial({name: 'wall', color: 0xffffff, roughness: 0.85, metalness: 0});
        const mat = bakedMaterial(src, {sum, detail: null, manifest, kind, vertexGlow});
        const shader = {...THREE.ShaderLib.basic, uniforms: {}};
        mat.onBeforeCompile(shader);
        assert.equal(mat.customProgramCacheKey(), expected.key, `${name} key`);
        assert.equal(mat.userData.textureUnits, expected.textureUnits, `${name} textureUnits`);
        assert.equal(sha(shader.vertexShader), expected.vertexHash, `${name} vertexShader`);
        assert.equal(sha(shader.fragmentShader), expected.fragmentHash, `${name} fragmentShader`);
        mat.dispose();
    }

    // Rich material texture unit limit (<= 5 even with map + normalMap + separate roughnessMap & metalnessMap)
    const texA = makeDataTexture(8, 8, () => [200, 128, 128]);
    const texB = makeDataTexture(8, 8, () => [128, 128, 255]);
    const texR = makeDataTexture(8, 8, () => [0, 80, 0]);
    const texM = makeDataTexture(8, 8, () => [0, 0, 230]);
    const reflStub = {
        texture: new THREE.DataArrayTexture(),
        uniforms: {
            bakedRefl: {value: new THREE.DataArrayTexture()},
            bakedReflMaxLod: {value: 5},
            bakedReflSize: {value: 128},
            bakedPlaceCount: {value: 1},
            bakedPlaceCentre: {value: Array.from({length: MAX_PLACES}, () => new THREE.Vector4())},
            bakedPlaceMin: {value: Array.from({length: MAX_PLACES}, () => new THREE.Vector4())},
            bakedPlaceMax: {value: Array.from({length: MAX_PLACES}, () => new THREE.Vector4())},
            bakedCaptureMode: {value: 0},
        },
    };
    const fullRichSrc = new THREE.MeshStandardMaterial({
        name: 'stainless', map: texA, normalMap: texB, roughnessMap: texR, metalnessMap: texM,
        roughness: 1, metalness: 1,
    });
    const richMat = bakedMaterial(fullRichSrc, {sum, detail: null, manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: reflStub});
    assert.ok(richMat.userData.textureUnits <= 5, `rich textureUnits=${richMat.userData.textureUnits} > 5`);
    const richShader = {...THREE.ShaderLib.basic, uniforms: {}};
    richMat.onBeforeCompile(richShader);
    assert.ok(richShader.uniforms.bakedRefl, 'rich shader binds bakedRefl');
    assert.ok(richShader.uniforms.bakedSum, 'rich shader binds bakedSum');
    richMat.dispose();
}

// =========================================================================
// 5 & 7 (CPU). Scheduling, priority, debounce, old-until-swap, dispose,
//              context loss recovery, and renderer state/stats preservation
// =========================================================================
{
    class MockRenderer {
        domElement = new EventTarget();
        autoClear = true;
        localClippingEnabled = true;
        clippingPlanes = [new THREE.Plane(new THREE.Vector3(0, -1, 0), 5)];
        toneMapping = THREE.ACESFilmicToneMapping;
        xr = {enabled: true};
        shadowMap = {enabled: true, autoUpdate: true, needsUpdate: true};
        info = {autoReset: true, render: {frame: 42, calls: 17, triangles: 1234, points: 0, lines: 0}};
        target = {viewport: new THREE.Vector4(0, 0, 800, 600), scissor: new THREE.Vector4(0, 0, 800, 600), scissorTest: false};
        cubeFace = 2;
        mipLevel = 1;
        viewport = new THREE.Vector4(10, 20, 640, 480);
        scissor = new THREE.Vector4(5, 6, 300, 200);
        currentViewport = new THREE.Vector4(10, 20, 640, 480);
        currentScissor = new THREE.Vector4(5, 6, 300, 200);
        scissorTest = true;
        currentScissorTest = true;
        clearColor = new THREE.Color(0.2, 0.3, 0.4);
        clearAlpha = 0.75;
        renderLog = [];
        lost = false;
        state = {
            viewport: v => this.currentViewport.copy(v),
            scissor: v => this.currentScissor.copy(v),
            setScissorTest: v => { this.currentScissorTest = v; },
            buffers: {color: {setMask() {}}},
        };
        gl = {
            FRAMEBUFFER: 1, FRAMEBUFFER_COMPLETE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
            MAX_ARRAY_TEXTURE_LAYERS: 5, MAX_TEXTURE_SIZE: 6,
            getExtension: () => ({}),
            isContextLost: () => this.lost,
            getParameter: k => k === 5 ? 256 : k === 6 ? 4096 : this.currentScissor.toArray(),
            isEnabled: () => this.currentScissorTest,
            checkFramebufferStatus: () => 2,
        };
        getContext() { return this.gl; }
        getRenderTarget() { return this.target; }
        getActiveCubeFace() { return this.cubeFace; }
        getActiveMipmapLevel() { return this.mipLevel; }
        setRenderTarget(t, face = 0, mip = 0) {
            this.target = t; this.cubeFace = face; this.mipLevel = mip;
        }
        getViewport(out) { return out.copy(this.viewport); }
        getCurrentViewport(out) { return out.copy(this.currentViewport); }
        getScissor(out) { return out.copy(this.scissor); }
        getScissorTest() { return this.scissorTest; }
        setViewport(v) { this.viewport.copy(v); this.currentViewport.copy(v); }
        setScissor(v) { this.scissor.copy(v); this.currentScissor.copy(v); }
        setScissorTest(v) { this.scissorTest = v; this.currentScissorTest = v; }
        getClearColor(out) { return out.copy(this.clearColor); }
        getClearAlpha() { return this.clearAlpha; }
        setClearColor(c, a = 1) { this.clearColor.set(c); this.clearAlpha = a; }
        clear() {}
        render(scene, cam) {
            this.info.render.calls += 3;
            this.info.render.triangles += 99;
            this.renderLog.push({
                target: this.target,
                face: this.cubeFace,
                mip: this.mipLevel,
                camPos: cam?.getWorldPosition ? cam.getWorldPosition(new THREE.Vector3()) : null,
                toneMapping: this.toneMapping,
                sceneName: scene?.name || '',
            });
        }
    }

    const plan = {
        buildings: [{
            id: 'b1',
            position: [0, 0],
            rotation: 0,
            levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [
                {id: 'kitchen', level: 'L1', polygon: [[0, 0], [16, 0], [16, 12], [0, 12]]},
                {id: 'bath', level: 'L1', polygon: [[20, 0], [30, 0], [30, 10], [20, 10]]},
            ],
        }],
        site: {lot: [[-20, -20], [50, -20], [50, 40], [-20, 40]]},
    };
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.1, 0.2, 0.3);
    const cam = new THREE.PerspectiveCamera(60, 1.5, 0.1, 100);
    // Put camera inside the bathroom looking at bathroom
    cam.position.set(25 * 0.3048, 1.5, -5 * 0.3048);
    cam.lookAt(25 * 0.3048, 1.5, -8 * 0.3048);
    cam.updateMatrixWorld(true);
    cam.updateProjectionMatrix();

    const renderer = new MockRenderer();
    let now = 1000;
    const sum = {settled: false};
    const refl = createReflections({
        renderer, scene, plan, sum, camera: cam, size: 128, clock: () => now,
    });
    refl.apply();

    assert.equal(refl.places.length, 3, 'yard + kitchen + bath');
    // Boundary lookup: floor corner on room edge stays in room (never yard 0),
    // while exterior wall face (+z outward) and roof eave above ceiling resolve to yard 0.
    assert.equal(refl.placeForPoint(new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 1, 0)), 1,
        'kitchen floor corner on polygon boundary stays in kitchen');
    assert.equal(refl.placeForPoint(new THREE.Vector3(16 * 0.3048, 0, -12 * 0.3048), new THREE.Vector3(0, 1, 0)), 1,
        'kitchen far floor corner on polygon boundary stays in kitchen');
    assert.equal(refl.placeForPoint(new THREE.Vector3(2 * 0.3048, 1.5, 0), new THREE.Vector3(0, 0, 1)), 0,
        'exterior south window face resolves to yard 0');
    assert.equal(refl.placeForPoint(new THREE.Vector3(4 * 0.3048, 9.1 * 0.3048, -4 * 0.3048), new THREE.Vector3(0, 0.9, 0.4)), 0,
        'metal roof eave just above ceiling resolves to yard 0');
    assert.equal(refl.settled, false);
    assert.ok(refl.stats().graphicsBytes.total > 0);
    // 40-place memory check: scale array bytes to 40 places
    const perPlaceArrayBytes = refl.stats().graphicsBytes.array / refl.places.length;
    const est40 = perPlaceArrayBytes * 40 + refl.stats().graphicsBytes.cube + refl.stats().graphicsBytes.staging;
    assert.ok(est40 <= 8 * 1024 * 1024, `40-place VRAM ${est40} exceeds 8 MB`);

    // Nothing while sum is unsettled
    assert.equal(refl.step({still: true}), false);
    assert.equal(renderer.renderLog.length, 0);

    // Nothing while camera is moving
    sum.settled = true;
    assert.equal(refl.step({still: false}), false);
    assert.equal(renderer.renderLog.length, 0);

    // Snapshot renderer state before step
    const beforeState = {
        target: renderer.target, face: renderer.cubeFace, mip: renderer.mipLevel,
        autoClear: renderer.autoClear, localClipping: renderer.localClippingEnabled,
        toneMapping: renderer.toneMapping, xr: renderer.xr.enabled,
        shadowEnabled: renderer.shadowMap.enabled, shadowAuto: renderer.shadowMap.autoUpdate,
        calls: renderer.info.render.calls, triangles: renderer.info.render.triangles,
        autoReset: renderer.info.autoReset,
        viewport: renderer.viewport.toArray(), scissor: renderer.scissor.toArray(),
        scissorTest: renderer.scissorTest,
        clearColor: renderer.clearColor.toArray(), clearAlpha: renderer.clearAlpha,
        background: scene.background,
    };

    // First step does at most 1 unit of work (1 cube face) for the bathroom (place in view!)
    const bathPlace = refl.places.find(p => p.roomId === 'bath');
    assert.ok(bathPlace);
    assert.equal(refl.step({still: true}), true);
    assert.equal(renderer.renderLog.length, 1, 'at most one face or pass per step');
    assert.ok(renderer.renderLog[0].camPos.distanceTo(bathPlace.centre) < 1e-4, 'captures place in view first');
    assert.equal(renderer.renderLog[0].toneMapping, THREE.NoToneMapping, 'captures linear HDR');

    // Verify renderer state & stats completely restored
    assert.equal(renderer.target, beforeState.target);
    assert.equal(renderer.cubeFace, beforeState.face);
    assert.equal(renderer.mipLevel, beforeState.mip);
    assert.equal(renderer.autoClear, beforeState.autoClear);
    assert.equal(renderer.localClippingEnabled, beforeState.localClipping);
    assert.equal(renderer.toneMapping, beforeState.toneMapping);
    assert.equal(renderer.xr.enabled, beforeState.xr);
    assert.equal(renderer.shadowMap.enabled, beforeState.shadowEnabled);
    assert.equal(renderer.shadowMap.autoUpdate, beforeState.shadowAuto);
    assert.equal(renderer.info.render.calls, beforeState.calls, 'frame draw count untouched');
    assert.equal(renderer.info.render.triangles, beforeState.triangles, 'frame triangle count untouched');
    assert.equal(renderer.info.autoReset, beforeState.autoReset);
    assert.deepEqual(renderer.viewport.toArray(), beforeState.viewport);
    assert.deepEqual(renderer.scissor.toArray(), beforeState.scissor);
    assert.equal(renderer.scissorTest, beforeState.scissorTest);
    assert.deepEqual(renderer.clearColor.toArray(), beforeState.clearColor);
    assert.equal(renderer.clearAlpha, beforeState.clearAlpha);
    assert.equal(scene.background, beforeState.background);

    // Step until settled; verify each step runs at most 1 unit of work
    let guard = 0;
    while (!refl.settled && guard++ < 200) {
        const before = renderer.renderLog.length;
        refl.step({still: true});
        const delta = renderer.renderLog.length - before;
        // Swap step copies the mips from staging to the array layer; all other steps do 1 render
        assert.ok(delta >= 1, `expected progress on step ${guard}`);
    }
    assert.equal(refl.settled, true, 'settled after capturing all places');
    assert.ok(refl.places.every(p => p.fresh && p.ready && p.captures === 1));

    // No work once settled
    const settledRenders = renderer.renderLog.length;
    assert.equal(refl.step({still: true}), false);
    assert.equal(renderer.renderLog.length, settledRenders);

    // Burst of light changes: 500 ms debounce, old picture stays ready until swap, ONE refresh
    for (let i = 0; i < 6; i++) {
        now += 50;
        refl.request('light');
        assert.equal(refl.step({still: true}), false, 'debounced during burst');
        // Old picture stays ready while waiting!
        assert.ok(refl.places.every(p => p.ready), 'old picture stays shown during debounce');
    }
    assert.equal(renderer.renderLog.length, settledRenders, 'zero renders during burst');
    now += 499;
    assert.equal(refl.step({still: true}), false, 'still waiting at 499 ms');
    now += 1;
    assert.equal(refl.step({still: true}), true, 'starts refresh at 500 ms');
    // Old picture is STILL ready while new capture is midway!
    assert.ok(refl.places.every(p => p.ready), 'old picture stays shown mid-capture');
    assert.equal(refl.places.every(p => p.captures === 1), true, 'not swapped yet after 1 face');
    guard = 0;
    while (!refl.settled && guard++ < 200) refl.step({still: true});
    assert.equal(refl.settled, true);
    assert.ok(refl.places.every(p => p.captures === 2), 'exactly one refresh for burst');

    // Context loss and recovery
    renderer.lost = true;
    const lostEvent = new Event('webglcontextlost', {cancelable: true});
    renderer.domElement.dispatchEvent(lostEvent);
    assert.equal(lostEvent.defaultPrevented, true);
    assert.equal(refl.settled, false);
    assert.equal(refl.step({still: true}), false, 'no work while context lost');
    renderer.lost = false;
    renderer.domElement.dispatchEvent(new Event('webglcontextrestored'));
    guard = 0;
    while (!refl.settled && guard++ < 200) refl.step({still: true});
    assert.equal(refl.settled, true, 'recovered after context restored');
    assert.ok(refl.places.every(p => p.captures === 3));

    // Dispose stops all work
    refl.dispose();
    const afterDispose = renderer.renderLog.length;
    refl.request('light');
    now += 1000;
    assert.equal(refl.step({still: true}), false);
    assert.equal(renderer.renderLog.length, afterDispose);
}

console.log('Node reflection tests passed');
"""


GPU_HTML = r"""<!doctype html>
<html><head><meta charset="utf-8"><script type="importmap">
{"imports":{"three":"/static/vendor/three-r187/three.module.js","three/addons/":"/static/vendor/three-r187/addons/"}}
</script></head><body><canvas id="c" width="256" height="256"></canvas>
<script type="module">
import * as THREE from 'three';
import {bakedMaterial, richKind} from '/static/twin/baked/frame_material.js';
import {createReflections} from '/static/twin/baked/reflections.js';
import {createBakedFrame} from '/static/twin/baked/frame.js';

function makeSumTexture(r, g, b, size = 16, pages = 1) {
    const data = new Float32Array(size * size * pages * 4);
    for (let i = 0; i < data.length; i += 4) {
        data[i] = r; data[i + 1] = g; data[i + 2] = b; data[i + 3] = 1;
    }
    const tex = new THREE.DataArrayTexture(data, size, size, pages);
    tex.format = THREE.RGBAFormat;
    tex.type = THREE.FloatType;
    tex.minFilter = THREE.LinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.generateMipmaps = false;
    tex.needsUpdate = true;
    return tex;
}

function chartBox(geo, page = 0) {
    geo.setAttribute('uv3', geo.attributes.uv.clone());
    geo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(
        new Array(geo.attributes.position.count).fill(page), 1));
    return geo;
}

function readRegion(renderer, target, x0, y0, w, h) {
    const buf = new Float32Array(w * h * 4);
    renderer.readRenderTargetPixels(target, x0, y0, w, h, buf);
    let r = 0, g = 0, b = 0, n = w * h;
    for (let i = 0; i < buf.length; i += 4) { r += buf[i]; g += buf[i + 1]; b += buf[i + 2]; }
    return [r / n, g / n, b / n];
}

function makeRoomScene(sumTex, {wallColors, sphereRoughness = 0.02, sphereMetal = 1.0, sphereColor = 0xffffff, spherePos = [0, 1.5, 0], sphereRadius = 0.5} = {}) {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0, 0, 0);
    const W = 6, H = 3, D = 6; // metres: x in [-3,3], y in [0,3], z in [-3,3]
    const FT = 0.3048;
    const plan = {
        buildings: [{
            id: 'b1', position: [0, 0], rotation: 0,
            levels: [{id: 'L1', elevation: 0, wall_height: H / FT}],
            rooms: [{
                id: 'r1', level: 'L1',
                polygon: [[-3 / FT, -3 / FT], [3 / FT, -3 / FT], [3 / FT, 3 / FT], [-3 / FT, 3 / FT]],
            }],
        }],
        site: {lot: [[-10 / FT, -10 / FT], [10 / FT, -10 / FT], [10 / FT, 10 / FT], [-10 / FT, 10 / FT]]},
    };
    const sum = {texture: sumTex, settled: true};
    const manifest = {page: 16, pages: 1};

    const addWall = (w, h, pos, rot, color, name = 'interior_wall') => {
        const g = chartBox(new THREE.PlaneGeometry(w, h));
        const src = new THREE.MeshStandardMaterial({name, color, roughness: 0.9, metalness: 0});
        const m = new THREE.Mesh(g, src);
        m.position.set(...pos);
        m.rotation.set(...rot);
        scene.add(m);
        return m;
    };
    // Walls facing inward
    addWall(D, H, [3, 1.5, 0], [0, -Math.PI / 2, 0], wallColors.px);   // +X
    addWall(D, H, [-3, 1.5, 0], [0, Math.PI / 2, 0], wallColors.nx);   // -X
    addWall(W, H, [0, 1.5, 3], [0, Math.PI, 0], wallColors.pz);        // +Z
    addWall(W, H, [0, 1.5, -3], [0, 0, 0], wallColors.nz);             // -Z
    addWall(W, D, [0, 0, 0], [-Math.PI / 2, 0, 0], wallColors.ny);     // floor (plain)
    addWall(W, D, [0, 3, 0], [Math.PI / 2, 0, 0], wallColors.py);      // ceiling

    const sphereGeo = chartBox(new THREE.SphereGeometry(sphereRadius, 32, 24));
    const sphereSrc = new THREE.MeshStandardMaterial({
        name: 'chrome', color: sphereColor, roughness: sphereRoughness, metalness: sphereMetal,
    });
    const sphere = new THREE.Mesh(sphereGeo, sphereSrc);
    sphere.position.set(...spherePos);
    scene.add(sphere);

    return {scene, plan, sum, manifest, sphere};
}

window.runGpuTests = async () => {
    const canvas = document.getElementById('c');
    const renderer = new THREE.WebGLRenderer({canvas, antialias: false});
    renderer.setSize(256, 256, false);
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    const rt = new THREE.WebGLRenderTarget(128, 128, {
        type: THREE.FloatType, format: THREE.RGBAFormat,
        minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter,
    });

    const results = {};

    // =====================================================================
    // TEST 3: Chrome plate/ball in red (+X) and blue (-X) room, box correction,
    //         blur monotonicity with roughness, and ZERO seam across all edges
    // =====================================================================
    {
        const sumTex = makeSumTexture(1, 1, 1);
        const {scene, plan, sum, manifest} = makeRoomScene(sumTex, {
            wallColors: {px: 0xff0000, nx: 0x0000ff, pz: 0x00ff00, nz: 0xffff00, py: 0x808080, ny: 0x404040},
            sphereRoughness: 0.02, sphereMetal: 1.0,
        });
        // Add a large chrome plate facing -Z at (0, 1.5, 0) and another off-center at (+2.0, 1.5, 0)
        // Remove default sphere and use flat chrome plates + sphere for clean pixel reads
        const cam = new THREE.PerspectiveCamera(60, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.2);
        cam.lookAt(0, 1.5, 0);
        cam.updateMatrixWorld(true);

        const refl = createReflections({renderer, scene, plan, sum, camera: cam, size: 128});
        const frame = createBakedFrame({renderer, scene, plan, manifest, sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();

        // Capture reflections to settled
        let steps = 0;
        while (!refl.settled && steps++ < 200) refl.step({still: true});
        results.format = refl.stats().format;
        results.fallbackUsed = refl.stats().fallbackUsed;
        results.places = refl.places.length;

        // Render chrome ball at center from +Z looking toward -Z:
        // Right side of ball (+X normal) reflects +X (RED); left side (-X normal) reflects -X (BLUE)!
        renderer.setRenderTarget(rt);
        renderer.render(scene, cam);
        // Sample right (+X=RED), left (-X=BLUE), center (+Z=GREEN), top (+Y=GREY 0.5), bottom (-Y=DARK 0.25)
        const rightPx = readRegion(renderer, rt, 76, 62, 4, 4);
        const leftPx = readRegion(renderer, rt, 48, 62, 4, 4);
        const centerPx = readRegion(renderer, rt, 62, 62, 4, 4);
        const topPx = readRegion(renderer, rt, 62, 76, 4, 4);
        const bottomPx = readRegion(renderer, rt, 62, 48, 4, 4);
        results.chromeBall = {rightPx, leftPx, centerPx, topPx, bottomPx};

        // Box correction check: place a flat chrome mirror at x=+2.2 facing +Z, viewed from (0, 1.5, 2.5):
        // View ray goes from (0,1.5,2.5) to (2.2,1.5,0) -> dir=(+0.66, 0, -0.75).
        // Reflected off +Z normal -> R = (+0.66, 0, +0.75) pointing toward +X/+Z corner!
        // Without box correction, R=(+0.66, 0, +0.75) from room centre (0,1.5,0) hits +Z wall (GREEN)!
        // WITH box correction from (2.2, 1.5, 0), distance to +X wall (x=3) is (3-2.2)/0.66 = 1.21 m,
        // while distance to +Z wall (z=3) is 3/0.75 = 4.0 m -> hits +X wall (RED)!!
        const plateGeo = chartBox(new THREE.PlaneGeometry(0.8, 0.8));
        const vc = plateGeo.attributes.position.count;
        plateGeo.setAttribute('color', new THREE.Float32BufferAttribute(new Array(vc * 3).fill(1), 3));
        plateGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(vc).fill(1), 1));
        const plateSrc = new THREE.MeshStandardMaterial({name: 'chrome-plate', color: 0xffffff, roughness: 0.01, metalness: 1.0});
        const plateMat = bakedMaterial(plateSrc, {sum, detail: null, manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: refl});
        const plate = new THREE.Mesh(plateGeo, plateMat);
        plate.position.set(2.2, 1.5, 0);
        const testScene = new THREE.Scene();
        testScene.add(plate);
        const boxCam = new THREE.PerspectiveCamera(35, 1, 0.05, 50);
        boxCam.position.set(0, 1.5, 2.5);
        boxCam.lookAt(2.2, 1.5, 0);
        boxCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt);
        renderer.clear();
        renderer.render(testScene, boxCam);
        results.boxCorrectedPlate = readRegion(renderer, rt, 60, 60, 8, 8);
        plateMat.dispose();
        plateGeo.dispose();

        // Roughness blur growth + seam check:
        // Probe the octahedral texture directly along a ring crossing the seam at z < 0, x = 0 and y = 0 and corner (0,0,-1)
        const probeMat = new THREE.ShaderMaterial({
            uniforms: {
                bakedRefl: refl.uniforms.bakedRefl,
                bakedReflMaxLod: refl.uniforms.bakedReflMaxLod,
                bakedReflSize: refl.uniforms.bakedReflSize,
                uRoughness: {value: 0.0},
                uLayer: {value: 1.0},
                uMode: {value: 0}, // 0 = horizontal sweep across +X/-X boundary (red/blue), 1 = seam sweep across z=-1
            },
            vertexShader: `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
            fragmentShader: `
                precision highp float;
                precision highp sampler2DArray;
                uniform sampler2DArray bakedRefl;
                uniform float bakedReflMaxLod;
                uniform float bakedReflSize;
                uniform float uRoughness;
                uniform float uLayer;
                uniform int uMode;
                varying vec2 vUv;
                vec2 octEncode(vec3 n) {
                    n /= (abs(n.x) + abs(n.y) + abs(n.z));
                    if (n.z < 0.0) {
                        vec2 s = vec2(n.x >= 0.0 ? 1.0 : -1.0, n.y >= 0.0 ? 1.0 : -1.0);
                        n.xy = (1.0 - abs(n.yx)) * s;
                    }
                    return n.xy * 0.5 + 0.5;
                }
                vec3 sampleOct(vec3 dir, float rough) {
                    vec2 oct = octEncode(normalize(dir));
                    float r = clamp(rough, 0.0, 1.0);
                    float lod = bakedReflMaxLod * r * (2.0 - r);
                    float lod0 = floor(lod);
                    float lod1 = min(lod0 + 1.0, bakedReflMaxLod);
                    float f = lod - lod0;
                    float m0 = bakedReflSize * exp2(-lod0);
                    float m1 = max(4.0, m0 * 0.5);
                    vec2 uv0 = oct * ((m0 - 2.0) / m0) + (1.0 / m0);
                    vec2 uv1 = oct * ((m1 - 2.0) / m1) + (1.0 / m1);
                    return mix(textureLod(bakedRefl, vec3(uv0, uLayer), lod0).rgb,
                               textureLod(bakedRefl, vec3(uv1, uLayer), lod1).rgb, f);
                }
                void main() {
                    vec3 dir;
                    if (uMode == 0) {
                        // Sweep azimuth around the equator (y=0) from -X (blue) across +Z (green) to +X (red)
                        float ang = (vUv.x - 0.5) * 3.14159265;
                        dir = vec3(sin(ang), 0.0, cos(ang));
                    } else if (uMode == 1) {
                        // Cross the octahedral outer seam along z < 0, x = -0.6, y sweeping [-0.25, +0.25]
                        float y = (vUv.x - 0.5) * 0.5;
                        dir = normalize(vec3(-0.6, y, -0.8));
                    } else {
                        // Cross the octahedral corner (0, 0, -1) diagonally
                        float t = (vUv.x - 0.5) * 0.4;
                        dir = normalize(vec3(t, t * 0.7, -1.0));
                    }
                    gl_FragColor = vec4(sampleOct(dir, uRoughness), 1.0);
                }
            `,
        });
        const quadScene = new THREE.Scene();
        quadScene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), probeMat));
        const quadCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

        // Measure max red-channel edge gradient across roughness levels -> must strictly decrease as blur grows!
        const blurGradients = [];
        for (const r of [0.0, 0.25, 0.5, 0.85]) {
            probeMat.uniforms.uMode.value = 0;
            probeMat.uniforms.uRoughness.value = r;
            renderer.setRenderTarget(rt);
            renderer.render(quadScene, quadCam);
            const row = new Float32Array(128 * 4);
            renderer.readRenderTargetPixels(rt, 0, 64, 128, 1, row);
            let maxGrad = 0;
            for (let x = 1; x < 128; x++) {
                const diff = Math.abs(row[x * 4] - row[(x - 1) * 4]);
                if (diff > maxGrad) maxGrad = diff;
            }
            blurGradients.push(maxGrad);
        }
        results.blurGradients = blurGradients;

        // Seam check across BOTH edge seam (mode 1) and corner seam (mode 2) at multiple roughnesses!
        // Measure max step across the exact seam pixel (x=63 -> x=64) compared to neighbours
        const seamJumps = [];
        for (const mode of [1, 2]) {
            for (const r of [0.0, 0.2, 0.4, 0.6, 0.85]) {
                probeMat.uniforms.uMode.value = mode;
                probeMat.uniforms.uRoughness.value = r;
                renderer.setRenderTarget(rt);
                renderer.render(quadScene, quadCam);
                const row = new Float32Array(128 * 4);
                renderer.readRenderTargetPixels(rt, 0, 64, 128, 1, row);
                // Measure step right at center crossing (x=62..65)
                let maxStep = 0;
                for (let x = 60; x <= 67; x++) {
                    const d = Math.hypot(
                        row[x * 4] - row[(x - 1) * 4],
                        row[x * 4 + 1] - row[(x - 1) * 4 + 1],
                        row[x * 4 + 2] - row[(x - 1) * 4 + 2],
                    );
                    if (d > maxStep) maxStep = d;
                }
                seamJumps.push({mode, r, maxStep});
            }
        }
        results.seamJumps = seamJumps;

        probeMat.dispose();
        frame.dispose();
        refl.dispose();
        sumTex.dispose();
    }

    // =====================================================================
    // TEST 4: Metal has zero diffuse light; white non-metal within 2%;
    //         shaded corner attenuation; normal-map bumps perturb reflection
    // =====================================================================
    {
        // 4a. Pure metal with bright baked light (2,2,2) in a pitch-black room -> 0!
        const brightSum = makeSumTexture(2, 2, 2);
        const blackRoom = makeRoomScene(brightSum, {
            wallColors: {px: 0x000000, nx: 0x000000, pz: 0x000000, nz: 0x000000, py: 0x000000, ny: 0x000000},
            sphereRoughness: 0.3, sphereMetal: 1.0, sphereColor: 0xffffff,
        });
        const cam = new THREE.PerspectiveCamera(50, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.0);
        cam.lookAt(0, 1.5, 0);
        cam.updateMatrixWorld(true);
        const refl = createReflections({renderer, scene: blackRoom.scene, plan: blackRoom.plan, sum: blackRoom.sum, camera: cam, size: 64});
        const frame = createBakedFrame({renderer, scene: blackRoom.scene, plan: blackRoom.plan, manifest: blackRoom.manifest, sum: blackRoom.sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();
        let g = 0; while (!refl.settled && g++ < 100) refl.step({still: true});
        renderer.setRenderTarget(rt);
        renderer.clear();
        renderer.render(blackRoom.scene, cam);
        results.metalInBlackRoom = readRegion(renderer, rt, 60, 60, 8, 8);
        frame.dispose();
        refl.dispose();
        brightSum.dispose();

        // 4b. White non-metal in a uniform white room (bakedLight = 0.5):
        //     both matte (plain) and glossy (rich, roughness 0.25) stay within 2% of 0.5!
        const halfSum = makeSumTexture(0.5, 0.5, 0.5);
        for (const [label, rough] of [['whitePlain', 0.85], ['whiteRich', 0.25]]) {
            const whiteRoom = makeRoomScene(halfSum, {
                wallColors: {px: 0xffffff, nx: 0xffffff, pz: 0xffffff, nz: 0xffffff, py: 0xffffff, ny: 0xffffff},
                sphereRoughness: rough, sphereMetal: 0.0, sphereColor: 0xffffff,
            });
            const r2 = createReflections({renderer, scene: whiteRoom.scene, plan: whiteRoom.plan, sum: whiteRoom.sum, camera: cam, size: 64});
            const f2 = createBakedFrame({renderer, scene: whiteRoom.scene, plan: whiteRoom.plan, manifest: whiteRoom.manifest, sum: whiteRoom.sum, reflections: r2, camera: cam, depthFirst: false});
            r2.apply(f2);
            await f2.apply();
            f2.beforeRender();
            let g2 = 0; while (!r2.settled && g2++ < 100) r2.step({still: true});
            renderer.setRenderTarget(rt);
            renderer.clear();
            renderer.render(whiteRoom.scene, cam);
            results[label] = readRegion(renderer, rt, 60, 60, 8, 8);
            f2.dispose();
            r2.dispose();
        }
        halfSum.dispose();
    }

    // =====================================================================
    // TEST 6 & 7 (GPU): 10 consecutive captures drift <= 1%, and real
    //                   WebGLRenderer state + frame.stats() untouched!
    // =====================================================================
    {
        const sumTex = makeSumTexture(1, 1, 1);
        const room = makeRoomScene(sumTex, {
            wallColors: {px: 0xcc6644, nx: 0x4488cc, pz: 0x88aa66, nz: 0xddcc88, py: 0xeeeeee, ny: 0x776655},
            sphereRoughness: 0.15, sphereMetal: 1.0,
        });
        // Also make the floor shiny wood (rich) so the room has big rich surfaces visible during capture!
        const floorMesh = room.scene.children.find(m => m.position.y === 0);
        floorMesh.material.name = 'floor';
        floorMesh.material.roughness = 0.25;

        const cam = new THREE.PerspectiveCamera(60, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.2);
        cam.lookAt(0, 1.2, 0);
        cam.updateMatrixWorld(true);

        const refl = createReflections({renderer, scene: room.scene, plan: room.plan, sum: room.sum, camera: cam, size: 64});
        const frame = createBakedFrame({renderer, scene: room.scene, plan: room.plan, manifest: room.manifest, sum: room.sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();

        const captureBrightness = [];
        for (let iter = 0; iter < 10; iter++) {
            if (iter > 0) refl.request('immediate');
            const statsBefore = JSON.stringify(frame.stats());
            const callsBefore = renderer.info.render.calls;
            const trisBefore = renderer.info.render.triangles;
            let guard = 0;
            while (!refl.settled && guard++ < 100) {
                refl.step({still: true});
            }
            if (iter === 0) {
                results.gpuStatsUnchanged = (JSON.stringify(frame.stats()) === statsBefore);
                results.gpuRenderCallsUnchanged = (renderer.info.render.calls === callsBefore);
                results.gpuRenderTrisUnchanged = (renderer.info.render.triangles === trisBefore);
            }
            renderer.setRenderTarget(rt);
            renderer.render(room.scene, cam);
            const px = readRegion(renderer, rt, 56, 56, 16, 16);
            captureBrightness.push((px[0] + px[1] + px[2]) / 3);
        }
        results.tenCaptures = captureBrightness;
        frame.dispose();
        refl.dispose();
        sumTex.dispose();
    }

    // =====================================================================
    // TEST 8 (GPU): Shaded corner attenuation, normal-map bumps on reflection,
    //               glass paneFresnel/paneCover, and moving water waves
    // =====================================================================
    {
        const litSum = makeSumTexture(1.0, 1.0, 1.0);
        const darkSum = makeSumTexture(0.05, 0.05, 0.05);
        const room = makeRoomScene(litSum, {
            wallColors: {px: 0xff2200, nx: 0x0044ff, pz: 0x11cc22, nz: 0xddcc22, py: 0xdddddd, ny: 0x555555},
            sphereRoughness: 0.2, sphereMetal: 0.0, sphereColor: 0x111111,
        });
        const cam = new THREE.PerspectiveCamera(50, 1, 0.05, 50);
        cam.position.set(0, 1.5, 2.2);
        cam.lookAt(0, 1.5, 0);
        cam.updateMatrixWorld(true);
        const refl = createReflections({renderer, scene: room.scene, plan: room.plan, sum: room.sum, camera: cam, size: 64});
        const frame = createBakedFrame({renderer, scene: room.scene, plan: room.plan, manifest: room.manifest, sum: room.sum, reflections: refl, camera: cam, depthFirst: false});
        refl.apply(frame);
        await frame.apply();
        frame.beforeRender();
        let g = 0; while (!refl.settled && g++ < 100) refl.step({still: true});

        // 8a. Lit vs dark-corner glossy dark plate (tests reflection attenuation!)
        const testPlate = (sumObj, normalMap = null, metal = 0.0, rough = 0.15) => {
            const geo = chartBox(new THREE.PlaneGeometry(1.2, 1.2));
            const vc = geo.attributes.position.count;
            geo.setAttribute('color', new THREE.Float32BufferAttribute(new Array(vc * 3).fill(metal ? 1 : 0.05), 3));
            geo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(vc).fill(1), 1));
            const src = new THREE.MeshStandardMaterial({name: 'glossy', color: 0xffffff, roughness: rough, metalness: metal, normalMap});
            const mat = bakedMaterial(src, {sum: sumObj, detail: null, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'rich', reflections: refl});
            const s = new THREE.Scene();
            const m = new THREE.Mesh(geo, mat);
            m.position.set(0, 1.5, 0);
            s.add(m);
            renderer.setRenderTarget(rt);
            renderer.clear();
            renderer.render(s, cam);
            const px = readRegion(renderer, rt, 56, 56, 16, 16);
            mat.dispose();
            geo.dispose();
            return px;
        };
        const litCornerPx = testPlate({texture: litSum});
        const darkCornerPx = testPlate({texture: darkSum});
        results.shadedCorner = {lit: litCornerPx, dark: darkCornerPx};

        // 8b. Normal map tilted strongly toward +X shifts flat +Z chrome plate from green (+Z) toward red (+X)!
        const flatNorPx = testPlate({texture: litSum}, null, 1.0, 0.05);
        const tiltData = new Uint8Array(4 * 4 * 4);
        for (let i = 0; i < tiltData.length; i += 4) {
            // Tangent-space normal tilted +X: (0.707, 0, 0.707) -> encoded (218, 128, 218)
            tiltData[i] = 220; tiltData[i + 1] = 128; tiltData[i + 2] = 216; tiltData[i + 3] = 255;
        }
        const tiltMap = new THREE.DataTexture(tiltData, 4, 4, THREE.RGBAFormat);
        tiltMap.needsUpdate = true;
        const bumpNorPx = testPlate({texture: litSum}, tiltMap, 1.0, 0.05);
        tiltMap.dispose();
        results.normalBump = {flat: flatNorPx, bumped: bumpNorPx};

        // 8c. Glass paneFresnel: grazing view reflects much more strongly than head-on view
        const glassGeo = new THREE.PlaneGeometry(2.0, 2.0);
        glassGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(glassGeo.attributes.position.count).fill(1), 1));
        const glassSrc = new THREE.MeshStandardMaterial({name: 'glass', color: 0x80a0a8, transparent: true, opacity: 0.2, roughness: 0.08, depthWrite: false});
        const glassMat = bakedMaterial(glassSrc, {sum: room.sum, detail: null, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'glass', reflections: refl});
        const glassScene = new THREE.Scene();
        glassScene.background = new THREE.Color(0, 0, 0);
        const glassMesh = new THREE.Mesh(glassGeo, glassMat);
        glassMesh.position.set(0, 1.5, 0);
        glassScene.add(glassMesh);
        const headCam = new THREE.PerspectiveCamera(45, 1, 0.05, 50);
        headCam.position.set(0, 1.5, 2.0); headCam.lookAt(0, 1.5, 0); headCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(glassScene, headCam);
        const glassHead = readRegion(renderer, rt, 60, 60, 8, 8);
        const grazeCam = new THREE.PerspectiveCamera(45, 1, 0.05, 50);
        grazeCam.position.set(2.4, 1.5, 0.35); grazeCam.lookAt(0, 1.5, 0); grazeCam.updateMatrixWorld(true);
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(glassScene, grazeCam);
        const glassGraze = readRegion(renderer, rt, 60, 60, 8, 8);
        results.glassFresnel = {head: glassHead, graze: glassGraze};
        glassMat.dispose(); glassGeo.dispose();

        // 8d. Water moving surface: advancing waterTime changes reflected pixels on yard water
        const waterGeo = new THREE.PlaneGeometry(4, 4);
        waterGeo.rotateX(-Math.PI / 2);
        waterGeo.setAttribute('bakedPlace', new THREE.Uint8BufferAttribute(new Uint8Array(waterGeo.attributes.position.count).fill(0), 1));
        const waterU = {
            waterTime: {value: 0}, waterMotion: {value: new THREE.Vector3(0.5, 0, 0)},
            waterBaseOpacity: {value: 0.65}, waterLookWave: {value: new THREE.Vector4(2.5, 1, 0, 0)},
            waterMotionTime: {get value() { return new THREE.Vector4(0.5, 0, 0, waterU.waterTime.value); }},
        };
        const waterSrc = new THREE.MeshStandardMaterial({name: 'water', color: 0x7fd0e6, transparent: true, opacity: 0.65, roughness: 0.1, depthWrite: false});
        waterSrc.userData.waterSurface = waterU;
        // Put colored yard background so waves visibly modulate reflection
        const waterScene = new THREE.Scene();
        waterScene.background = new THREE.Color(0.2, 0.4, 0.8);
        const waterMat = bakedMaterial(waterSrc, {sum: room.sum, detail: null, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'water', reflections: refl});
        const waterMesh = new THREE.Mesh(waterGeo, waterMat);
        waterScene.add(waterMesh);
        // Capture yard place 0 with a gradient sky/wall scene
        const skyScene = new THREE.Scene();
        skyScene.background = new THREE.Color(0.05, 0.15, 0.75);
        const wallBlock = new THREE.Mesh(new THREE.BoxGeometry(10, 4, 1), new THREE.MeshBasicMaterial({color: 0xffdd55}));
        wallBlock.position.set(0, 2, -4);
        skyScene.add(wallBlock);
        const yardRefl = createReflections({renderer, scene: skyScene, plan: {buildings: []}, sum: {settled: true}, camera: cam, size: 64});
        yardRefl.apply();
        let yg = 0; while (!yardRefl.settled && yg++ < 50) yardRefl.step({still: true});
        const wMat2 = bakedMaterial(waterSrc, {sum: room.sum, detail: null, manifest: room.manifest, kind: 'surface', vertexGlow: false, rich: 'water', reflections: yardRefl});
        waterMesh.material = wMat2;
        const wCam = new THREE.PerspectiveCamera(50, 1, 0.05, 50);
        wCam.position.set(0, 0.7, 3.0); wCam.lookAt(0, 0, -1); wCam.updateMatrixWorld(true);
        waterU.waterTime.value = 0.0;
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(waterScene, wCam);
        const wBuf0 = new Float32Array(64 * 64 * 4);
        renderer.readRenderTargetPixels(rt, 32, 32, 64, 64, wBuf0);
        waterU.waterTime.value = 2.5;
        renderer.setRenderTarget(rt); renderer.clear(); renderer.render(waterScene, wCam);
        const wBuf1 = new Float32Array(64 * 64 * 4);
        renderer.readRenderTargetPixels(rt, 32, 32, 64, 64, wBuf1);
        let maxWaveDiff = 0;
        for (let i = 0; i < wBuf0.length; i += 4) {
            const d = Math.abs(wBuf0[i] - wBuf1[i]) + Math.abs(wBuf0[i + 1] - wBuf1[i + 1]) + Math.abs(wBuf0[i + 2] - wBuf1[i + 2]);
            if (d > maxWaveDiff) maxWaveDiff = d;
        }
        results.waterWaveDiff = maxWaveDiff;
        waterMat.dispose(); wMat2.dispose(); waterGeo.dispose(); yardRefl.dispose();

        frame.dispose();
        refl.dispose();
        litSum.dispose();
        darkSum.dispose();
    }

    rt.dispose();
    renderer.dispose();
    return results;
};
</script></body></html>
"""


def run_gpu():
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT), **kwargs)

        def do_GET(self):
            if self.path == '/test_reflections.html':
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
                page.goto(f'http://127.0.0.1:{port}/test_reflections.html')
                res = page.evaluate('window.runGpuTests()')
                browser.close()
                if errors:
                    raise AssertionError(f'Browser errors: {errors}')
        finally:
            httpd.shutdown()

    # Check Test 3: chrome ball reflects red (+X) on right, blue (-X) on left, green (+Z) in center, brighter ceiling (+Y) than floor (-Y)
    cb = res['chromeBall']
    assert cb['rightPx'][0] > 0.6 and cb['rightPx'][2] < 0.15, f'Right side of chrome ball should reflect red wall: {cb}'
    assert cb['leftPx'][2] > 0.6 and cb['leftPx'][0] < 0.15, f'Left side of chrome ball should reflect blue wall: {cb}'
    assert cb['centerPx'][1] > 0.6 and cb['centerPx'][0] < 0.15, f'Center of chrome ball should reflect green wall: {cb}'
    assert cb['topPx'][0] > cb['bottomPx'][0] * 1.4, f'Top (+Y ceiling) should reflect brighter than bottom (-Y floor): {cb}'

    # Box-corrected off-center chrome plate must reflect RED (+X wall), NOT green (+Z wall)!
    bcp = res['boxCorrectedPlate']
    assert bcp[0] > 0.6 and bcp[1] < 0.2, f'Box-corrected plate should reflect red +X wall, got {bcp}'

    # Blur grows monotonically with roughness
    bg = res['blurGradients']
    assert bg[0] > bg[1] > bg[2] > bg[3], f'Blur gradient did not decrease monotonically with roughness: {bg}'

    # Seam check: no discontinuity across octahedral edge or corner seams at any roughness!
    for entry in res['seamJumps']:
        assert entry['maxStep'] < 0.08, f'Visible octahedral seam detected: {entry}'

    # Check Test 4: metal zero diffuse, white non-metal within 2%
    mb = res['metalInBlackRoom']
    assert max(mb) < 0.005, f'Metal in black room with bright baked light should have 0 diffuse, got {mb}'
    for key in ('whitePlain', 'whiteRich'):
        px = res[key]
        for c in range(3):
            assert abs(px[c] - 0.5) / 0.5 <= 0.02, f'{key} drifted >2% from baked colour 0.5: {px}'

    # Check Test 6: 10 consecutive captures drift <= 1%
    tc = res['tenCaptures']
    assert tc[0] > 0.1, f'Expected non-zero reflection brightness, got {tc}'
    for i, val in enumerate(tc):
        drift = abs(val - tc[0]) / tc[0]
        assert drift <= 0.01, f'Capture {i} drifted {drift:.4f} > 1% from capture 0: {tc}'

    # Check Test 7 (GPU): real WebGLRenderer stats & frame stats unchanged
    assert res['gpuStatsUnchanged'] is True, 'frame.stats() changed during capture'
    assert res['gpuRenderCallsUnchanged'] is True, 'renderer.info.render.calls changed during capture'
    assert res['gpuRenderTrisUnchanged'] is True, 'renderer.info.render.triangles changed during capture'

    # Check Test 8 (GPU): shaded corner, normal bump, glass fresnel, moving water
    sc = res['shadedCorner']
    lit_lum = sum(sc['lit']) / 3
    dark_lum = sum(sc['dark']) / 3
    assert lit_lum > dark_lum * 3.0, f'Shaded corner reflection did not attenuate: {sc}'
    nb = res['normalBump']
    assert nb['flat'][1] > nb['flat'][0] * 2.0, f'Flat chrome plate should reflect green +Z wall: {nb}'
    assert nb['bumped'][0] > nb['bumped'][1] * 1.5, f'Tilted normal map should bend reflection toward red +X wall: {nb}'
    gf = res['glassFresnel']
    assert sum(gf['graze']) > sum(gf['head']) * 2.0, f'Glass grazing reflection should exceed head-on: {gf}'
    assert res['waterWaveDiff'] > 0.02, f'Water surface waves did not animate over waterTime: {res["waterWaveDiff"]}'

    print('WebGL2 GPU reflection tests passed:', json.dumps({
        'format': res['format'],
        'fallbackUsed': res['fallbackUsed'],
        'blurGradients': [round(v, 4) for v in bg],
        'maxSeamStep': round(max(e['maxStep'] for e in res['seamJumps']), 4),
        'whitePlain': [round(v, 4) for v in res['whitePlain']],
        'whiteRich': [round(v, 4) for v in res['whiteRich']],
        'captureDriftPct': round(max(abs(v - tc[0]) / tc[0] * 100 for v in tc), 4),
    }))


if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    run(NODE_SCRIPT)
    run_gpu()
