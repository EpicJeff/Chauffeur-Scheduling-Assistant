"""Exercise Baked daylight (direct sun shadow cache, baked fill hand-off, thin-surface coverage, compact buffers, and look mapping) in Node and WebGL2."""
import http.server
import json
import socketserver
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

from test_twin_baked_layout_js import ROOT, run

FIXTURES = r"""
function chart(geo, uv, layer = 0) {
    geo.setAttribute('uv3', new THREE.Float32BufferAttribute(uv, 2));
    geo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(
        Array(geo.attributes.position.count).fill(layer), 1));
    return geo;
}

async function mixedLot() {
    const scene = new THREE.Scene();
    const material = new THREE.MeshStandardMaterial();
    const lot = new THREE.PlaneGeometry(40, 4);
    lot.rotateX(-Math.PI / 2);
    chart(lot, [4, 44, 60, 44, 4, 20, 60, 20].map(v => v / 64));
    scene.add(new THREE.Mesh(lot, material));
    const house = new THREE.Mesh(new THREE.BoxGeometry(2, 1, 2), material);
    house.name = 'roof';
    house.position.y = .5;
    scene.add(house);
    const furniture = [];
    for (const [id, x] of [['patio', 2], ['yard', 12]]) {
        const geo = new THREE.PlaneGeometry(.3, .3);
        geo.rotateX(-Math.PI / 2);
        const model = new THREE.Mesh(geo, material);
        model.userData = {kind: 'furniture', pieceId: id, castsShadow: false};
        model.position.set(x, .2, 0);
        furniture.push({id, kind: 'chair'});
        scene.add(model);
    }
    const plan = {site: {furniture}};
    const copies = await modelCopies(scene, plan);
    const manifest = {page: 64, pages: 1, ...placePoints(copies, {page: 64}), layers: []};
    const raw = packPoints(copies, manifest);
    const points = await readPoints(await compressPoints(raw), raw.length);
    return {scene, plan, manifest, points};
}

function thinTriangles() {
    // First loses a centre after 16-bit packing and subpixel rounding.
    // Second contains no centre at all despite a 1.607 texel minimum altitude.
    const shapes = [
        [5.812014, 5.860627, 6.911519, 6.880965, 6.085642, 6.224697],
        [5.528535, 5.145942, 3.840671, 4.002310, 5.407321, 3.122472],
    ];
    const scene = new THREE.Scene();
    for (const [layer, uv] of shapes.entries()) {
        const geo = new THREE.BufferGeometry();
        geo.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0, 0, 0, 1, 1, 0, 0], 3));
        geo.setAttribute('normal', new THREE.Float32BufferAttribute([0, 1, 0, 0, 1, 0, 0, 1, 0], 3));
        scene.add(new THREE.Mesh(chart(geo, uv.map(v => v / 64), layer), new THREE.MeshStandardMaterial()));
    }
    return scene;
}
"""

NODE_SCRIPT = r"""
const {createDaylight, daylightLook, DEFAULT_SHARE, SCALE_FACTORS} = await baked('daylight');
const {createLightSum} = await baked('sum');
const {lookAt} = await import(file('static/twin/sky/look.js'));
const {modelCopies, placePoints} = await baked('model_points');
const {packPoints, compressPoints} = await baked('point_map');
const {readPoints} = await baked('point_reader');
""" + FIXTURES + r"""

// 1. Scale factors and daylightLook contract (including setFill hand-off)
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
const recordedSum = {sky: null, fill: null, sun: null};
const spySum = {
    setSky(rgb) { recordedSum.sky = rgb; },
    setFill(fill) { recordedSum.fill = fill; },
    setSun(d, rgb) { recordedSum.sun = {d, rgb}; },
};
dlClear.apply(spySum, null);
assert.deepEqual(recordedSum.sky, dlClear.sky);
assert.deepEqual(recordedSum.sun.d, dir);
assert.deepEqual(recordedSum.sun.rgb, dlClear.bounce.rgb);
const paletteInput = {
    look: {ambient: Math.PI, environment: 2, skyFill: [.2, .4, .6], groundFill: [.6, .4, .2]},
    skyIrradiance: {top: [.25, .5, .75], side: [.75, .25, .5], bottom: [.5, .75, .25]},
};
function checkColors(actual, expected) {
    assert.deepEqual(actual.map(v => Math.round(v * 100) / 100), expected);
}
daylightLook({...paletteInput, share: .5}).apply(spySum);
checkColors(Object.values(recordedSum.fill.hemi).flat(), [.1, .2, .3, .2, .2, .2, .3, .2, .1]);
checkColors(Object.values(recordedSum.fill.env).flat(), [.25, .5, .75, .75, .25, .5, .5, .75, .25]);
checkColors(recordedSum.sky, [.35, .7, 1.05]);
daylightLook(paletteInput).apply(spySum);
checkColors(recordedSum.sky, [0, 0, 0]);
checkColors(Object.values(recordedSum.fill.hemi).flat(), [.2, .4, .6, .4, .4, .4, .6, .4, .2]);
checkColors(Object.values(recordedSum.fill.env).flat(), [.5, 1, 1.5, 1.5, .5, 1, 1, 1.5, .5]);
daylightLook({...paletteInput, share: 0}).apply(spySum);
checkColors(recordedSum.sky, [.7, 1.4, 2.1]);
checkColors(Object.values(recordedSum.fill.hemi).flat(), Array(9).fill(0));
checkColors(Object.values(recordedSum.fill.env).flat(), Array(9).fill(0));

const dlNight = daylightLook({
    look: {sun: 0, sunClear: 0, sunColor: [1, 1, 1], ambient: 0, environment: 0, skyFill: [0, 0, 0], groundFill: [0, 0, 0]},
    sunDirection: [0, -0.5, 0.866],
    share: 0.5,
});
assert.deepEqual(dlNight.sky, [0, 0, 0]);
assert.deepEqual(dlNight.sun.rgb, [0, 0, 0]);
assert.deepEqual(dlNight.bounce.rgb, [0, 0, 0]);
dlNight.apply(spySum);
checkColors(Object.values(recordedSum.fill.hemi).flat(), Array(9).fill(0));
checkColors(Object.values(recordedSum.fill.env).flat(), Array(9).fill(0));

// 2. CPU renderer test for scheduler, orbit pause, in-place redraw, shader warmup, spread uploads,
//    fill-only color change isolation, night zero-work, context restore, and memory accounting.
class CpuRenderer {
    domElement = new EventTarget();
    autoClear = true;
    localClippingEnabled = true;
    shadowMap = {enabled: true};
    info = {autoReset: true, render: {frame: 0, calls: 0, triangles: 0}};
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
    compiled = new Set();
    shadowScenes = [];
    pageDirections = new Map();
    cachePasses = new Map();
    pointBuffers = [];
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
    async compileAsync(scene) {
        for (const c of scene.children) if (c.material?.name) this.compiled.add(c.material.name);
    }
    clear(color) {
        if (color && this.target?.isWebGLArrayRenderTarget) this.cachePasses.set(this.layer, []);
    }
    copyTextureToTexture() {}
    render(scene) {
        this.info.render.frame++;
        const names = scene.children.map(c => c.material?.name || 'mesh');
        this.draws.push(...names);
        this.info.render.calls += scene.children.length;
        for (const child of scene.children) {
            const material = child.material;
            if (material?.name?.startsWith('daylight-raster-')) {
                this.rasterDirection = material.uniforms.sunDir.value.toArray();
                if (this.target?.isWebGLArrayRenderTarget) {
                    const passes = this.cachePasses.get(this.layer) ?? [];
                    passes.push(material.uniforms.passMode.value);
                    this.cachePasses.set(this.layer, passes);
                }
                if (child.isPoints) this.pointBuffers.push(child.geometry);
            }
            if (child.material?.name === 'daylight-dilate-2d') {
                this.pageDirections.set(this.layer, this.rasterDirection);
            }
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

// Second page mesh so spread-upload and multi-page in-place redraw are exercised
const page1Geo = new THREE.PlaneGeometry(4, 4);
page1Geo.setAttribute('uv3', page1Geo.attributes.uv.clone());
page1Geo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute([1, 1, 1, 1], 1));
const page1Mesh = new THREE.Mesh(page1Geo, new THREE.MeshStandardMaterial({name: 'wall'}));
page1Mesh.position.set(0, 0, -3);
scene.add(page1Mesh);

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

// 2a. Starting at night does zero work and zero draws
const nightRenderer = new CpuRenderer();
const manifest = {page: 64, pages: 2, vertexPages: 0, models: [], layers: [
    {id: 'sky', kind: 'sky', scale: 1, tiles: [0], columns: 1},
    {id: 'lamp', kind: 'lamp', lamp: 'lamp', scale: 1, tiles: [0, 1], columns: 1},
]};
const nightDl = createDaylight({renderer: nightRenderer, scene, plan: {}, manifest, pagesPerStep: 1});
nightDl.update(dlNight);
assert.equal(nightDl.ready, true, 'night needs no cache to be ready');
assert.equal(nightDl.settled, true, 'night is settled immediately');
assert.equal(nightDl.step({still: true}), false, 'night step does no work');
assert.equal(nightRenderer.draws.length, 0, 'night produces zero draws');
nightDl.direct({renderer: nightRenderer, target: {}, slots: [{tile: 0, page: 0, x: 0, y: 0, slotX: 0, slotY: 0}]});
assert.equal(nightDl.stats().directDraws, 0, 'night direct adds zero draws');
nightDl.dispose();

// 2b. Daytime lifecycle with pagesPerStep=4 to verify initial buffer upload spreads 1 page/step
const renderer = new CpuRenderer();
const savedState = () => [renderer.target, renderer.autoClear, renderer.localClippingEnabled,
    renderer.shadowMap.enabled, renderer.color.toArray(), renderer.alpha, renderer.info.render.calls];
const beforeState = savedState();

const events = [];
const daylight = createDaylight({renderer, scene, plan: {}, manifest, pagesPerStep: 4, onChange: e => events.push(e)});
daylight.update(dlClear);
assert.equal(daylight.ready, false);

// Orbiting does no work
const drawsBeforeOrbit = renderer.draws.length;
assert.equal(daylight.step({still: false}), true);
assert.equal(renderer.draws.length, drawsBeforeOrbit);

// Drain setup (async) + first redraw, verifying ready stays false until all pages finish
let sawMidRedrawNotReady = false;
let pageStepCounts = [];
for (let i = 0; i < 30 && !daylight.ready; i++) {
    const beforeDraws = renderer.draws.length;
    const beforeFrame = renderer.info.render.frame;
    daylight.step({still: true});
    const newDraws = renderer.draws.slice(beforeDraws);
    if (newDraws.length) assert.ok(renderer.info.render.frame > beforeFrame, 'offscreen draws advance the Three frame');
    const rasterCount = newDraws.filter(n => n === 'daylight-raster-surface').length;
    if (rasterCount > 0) pageStepCounts.push(rasterCount);
    if (!daylight.ready && newDraws.length > 0) sawMidRedrawNotReady = true;
    await Promise.resolve();
}
assert.equal(sawMidRedrawNotReady, true, 'ready stayed false while first redraw was in progress');
assert.deepEqual(pageStepCounts, [1, 1], 'first upload spreads to 1 page per step even with pagesPerStep=4');
assert.ok(renderer.compiled.has('daylight-raster-surface'), 'setup warmed surface raster shader via compileAsync');
assert.ok(renderer.compiled.has('daylight-dilate-2d'), 'setup warmed dilate shader via compileAsync');
assert.ok(renderer.compiled.has('daylight-direct'), 'setup warmed direct shader via compileAsync');
assert.equal(daylight.ready, true);
assert.equal(daylight.settled, true);
assert.deepEqual(savedState(), beforeState, 'renderer state preserved');
assert.equal(daylight.stats().casters, 2, 'only the hidden roof and wall cast; glass, robot, cut wall and gableCut excluded');
assert.equal(daylight.stats().redraws, 1);
assert.deepEqual(events.at(-1), {type: 'swapped', swapped: true, sun: true, tiles: Uint32Array.of(0, 1)});
assert.equal(daylight.stats().graphicsBytes.cacheActive, 64 * 64 * 2, 'R8 cache is 1 byte per texel');
assert.equal(daylight.stats().graphicsBytes.shadowMap, 0, 'shadow target released after redraw');
// Receiver buffers: 4 indexed vertices per plane * 13 bytes + 6 Uint16 indices * 2 = 64 bytes per plane = 128 bytes total
// (old unindexed Float32 was 12 vertices * 32 bytes = 384 bytes)
assert.ok(daylight.stats().graphicsBytes.receiverBuffers < 200,
    `expected compact indexed receiver buffers < 200 B, got ${daylight.stats().graphicsBytes.receiverBuffers}`);

// Unmoved sun does no work
const drawsAfterFirst = renderer.draws.length;
const resSame = daylight.update(dlClear);
assert.equal(resSame.sunMoved, false);
assert.equal(resSame.colorChanged, false);
assert.equal(daylight.step({still: true}), false);
assert.equal(renderer.draws.length, drawsAfterFirst);

// Tiny move below threshold does no work
const tinyDir = [0.001, dir[1], dir[2]];
const resTiny = daylight.update(daylightLook({look: dayLook, sunDirection: tinyDir, share: 0.5}));
assert.equal(resTiny.sunMoved, false);
assert.equal(daylight.step({still: true}), false);
assert.equal(renderer.draws.length, drawsAfterFirst);

// Fill-only colour change must NOT trigger daylight colorChanged or ask for sun tiles
const eventsBeforeFill = events.length;
const fillChangedLook = {...dayLook, skyFill: [0.2, 0.9, 0.1], groundFill: [0.9, 0.1, 0.2], ambient: 2.5};
const resFillOnly = daylight.update(daylightLook({look: fillChangedLook, sunDirection: dir, cloudTransmittance: 1, share: 0.5}));
assert.equal(resFillOnly.sunMoved, false);
assert.equal(resFillOnly.colorChanged, false, 'fill-only change does not set daylight colorChanged');
assert.equal(events.length, eventsBeforeFill, 'fill-only change emits no daylight onChange');

// Sun colour change (clouds) DOES trigger daylight colorChanged without moving sun
const resSunColor = daylight.update(dlCloud);
assert.equal(resSunColor.sunMoved, false);
assert.equal(resSunColor.colorChanged, true, 'sun color change sets colorChanged');
assert.equal(events.length, eventsBeforeFill + 1);
assert.equal(events.at(-1).type, 'color');
daylight.update(dlClear);

// Lamp change by day adds no sun redraw; manifest without fill layer works with no error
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

// Sun moves enough: redraws in place, pauses on orbit, keeps ready true
const movedDir = [0.5, 0.7, 0.5];
const resMoved = daylight.update(daylightLook({look: dayLook, sunDirection: movedDir, share: 0.5}));
assert.equal(resMoved.sunMoved, true);
assert.equal(daylight.ready, true, 'old sun remains active during in-place redraw');
assert.equal(daylight.settled, false);
daylight.step({still: true}); // shadow pass only
assert.equal(daylight.settled, false);
const midDraws = renderer.draws.length;
assert.equal(daylight.step({still: false}), true, 'orbit pauses redraw mid-flight');
assert.equal(renderer.draws.length, midDraws);
// After first upload, pagesPerStep=4 processes both pages in 1 step
const beforePages = renderer.draws.length;
daylight.step({still: true});
const secondRasterCount = renderer.draws.slice(beforePages).filter(n => n === 'daylight-raster-surface').length;
assert.equal(secondRasterCount, 2, 'subsequent redraw batches up to pagesPerStep pages');
assert.equal(daylight.settled, true);
assert.equal(daylight.stats().redraws, redrawsBeforeLamp + 1);

// Context lost & restored: ready stays false until all pages of restored redraw complete
renderer.domElement.dispatchEvent(new Event('webglcontextlost'));
assert.equal(daylight.ready, false, 'context loss clears ready');
renderer.compiled.clear();
renderer.domElement.dispatchEvent(new Event('webglcontextrestored'));
assert.equal(daylight.ready, false, 'ready stays false after restore until full redraw finishes');
let sawRestoredMid = false;
const restoredUploads = [];
for (let i = 0; i < 30 && !daylight.ready; i++) {
    const before = renderer.draws.length;
    daylight.step({still: true});
    const uploads = renderer.draws.slice(before).filter(n => n === 'daylight-raster-surface').length;
    if (uploads) restoredUploads.push(uploads);
    if (!daylight.ready && renderer.draws.length > before) sawRestoredMid = true;
    await Promise.resolve();
}
assert.equal(sawRestoredMid, true, 'ready stayed false mid-way through post-restore redraw');
assert.deepEqual(restoredUploads, [1, 1], 'restored uploads are spread across steps again');
assert.ok(renderer.compiled.has('daylight-raster-surface') && renderer.compiled.has('daylight-direct'));
assert.equal(daylight.ready, true);
assert.equal(daylight.settled, true);

// Night adds nothing (zero direct draws, zero work)
daylight.update(dlNight);
const directDrawsBeforeNight = daylight.stats().directDraws;
daylight.direct({renderer, target: {}, slots: [{tile: 0, page: 0, x: 0, y: 0, slotX: 0, slotY: 0}]});
assert.equal(daylight.stats().directDraws, directDrawsBeforeNight, 'night adds zero direct draws');
assert.equal(daylight.step({still: true}), false, 'night step does zero work');

sum.dispose();
daylight.dispose();

// Four ordinary pages reproduce the mixed-direction regression even without a yard pass.
const motionScene = new THREE.Scene();
for (let layer = 0; layer < 4; layer++) {
    const mesh = page1Mesh.clone();
    mesh.geometry = mesh.geometry.clone();
    mesh.geometry.attributes.lmLightPage.array.fill(layer);
    motionScene.add(mesh);
}
const motionRenderer = new CpuRenderer();
const changes = [];
const moving = createDaylight({renderer: motionRenderer, scene: motionScene,
    manifest: {...manifest, pages: 4}, onChange: e => changes.push(e.type)});
const lookA = daylightLook({look: dayLook, sunDirection: dir});
const lookB = daylightLook({look: {...dayLook, sun: dayLook.sun * .8}, sunDirection: movedDir});
async function settleMotion() {
    for (let i = 0; !moving.settled && i < 25; i++) {
        moving.step();
        await Promise.resolve();
    }
    assert.ok(moving.settled);
}
moving.update(lookA);
await settleMotion();
moving.update(lookB);
moving.step(); // shadow
moving.step();
moving.step();
assert.deepEqual([...motionRenderer.pageDirections.values()],
    [lookB.sun.direction, lookB.sun.direction, lookA.sun.direction, lookA.sun.direction]);
moving.update(dlNight);
assert.equal(moving.busy, true);
moving.step();
moving.update(lookA);
await settleMotion();
assert.deepEqual([...motionRenderer.pageDirections.values()], Array(4).fill(lookA.sun.direction));
assert.ok(!changes.includes('color'), 'swapped covers colour changes during redraw');

const motionSum = createLightSum({renderer: motionRenderer, manifest: {...manifest, pages: 4}, store,
    direct: moving.direct, clock: () => clock});
moving.update(lookB);
for (let i = 0; !motionSum.settled && i < 25; i++) {
    motionSum.setLamp('lamp', [.4, .4, .4]);
    motionSum.step({still: true});
    await Promise.resolve();
}
assert.ok(motionSum.settled);
moving.step();
motionSum.touchDirect([0, 1]);
motionSum.setLamp('lamp', [0, 0, 0]);
const beforeBlocked = moving.stats().directCalls;
for (let i = 0; i < 16; i++) {
    clock += 1000;
    motionSum.step({still: true});
    await Promise.resolve();
}
assert.equal(moving.stats().directCalls, beforeBlocked, 'exact work waits for a complete sun page');
assert.ok(motionSum.stats().quickBatches > 0, 'lamp changes on forced tiles still get a quick pass');
let finished = 0;
for (let frame = 0; frame < 200; frame++) {
    if (frame % 2 === 0) {
        const angle = frame * Math.PI / 360;
        daylightLook({look: dayLook, share: frame % 4 ? .5 : .25,
            sunDirection: [Math.sin(angle), 1, Math.cos(angle)]}).apply(motionSum, moving);
    }
    const before = moving.stats().redraws;
    moving.step();
    if (moving.stats().redraws !== before) {
        finished++;
        assert.equal(moving.busy, false);
        assert.deepEqual([...motionRenderer.pageDirections.values()], Array(4).fill(moving.stats().activeSunDir));
        motionSum.touchDirect(moving.tiles);
    }
    motionSum.step({still: true});
    await Promise.resolve();
}
assert.ok(finished >= 30, 'continuously moving sun still finishes redraws');
assert.ok(motionSum.stats().exactBatches > 2, 'exact batches finish between redraws');
motionSum.dispose();
moving.dispose();

function queueFixture(page, pages, lamps = []) {
    const all = Array.from({length: pages * (page / 64) ** 2}, (_, tile) => tile);
    const exactAt = all.map(() => -1);
    let now = 0, sun = 0;
    const direct = ({slots}) => { for (const {tile} of slots) exactAt[tile] = sun; };
    direct.busy = false;
    const manifest = {page, pages, vertexPages: 0, models: [], layers: lamps.map((tiles, lamp) =>
        ({id: String(lamp), kind: 'lamp', lamp: String(lamp), scale: 1, tiles, columns: 1}))};
    const sum = createLightSum({renderer: new CpuRenderer(), manifest, store, direct, clock: () => now});
    async function step(ms = 16) {
        now += ms;
        sum.step({still: true});
        await Promise.resolve();
    }
    async function settle() {
        for (let i = 0; i < 100 && !sum.settled; i++) await step(1000);
        assert.ok(sum.settled, 'light sum settles');
    }
    return {all, exactAt, direct, sum, step, settle, setSun: value => { sun = value; }};
}

// Five exact batches compete for one idle frame between sun redraws.
{
    const t = queueFixture(1024, 20);
    await t.settle();
    for (let sun = 1; sun <= 12; sun++) {
        t.direct.busy = true;
        for (let frame = 0; frame < 4; frame++) await t.step();
        t.direct.busy = false;
        t.setSun(sun);
        t.sum.touchDirect(t.all);
        await t.step();
    }
    assert.equal(t.exactAt.filter(sun => sun === 0).length, 0, 'every tile gets new sunlight while it moves');
    await t.settle();
    assert.ok(t.exactAt.every(sun => sun === 12));
    t.sum.dispose();
}

for (const secondLamp of [false, true]) {
    for (const forced of [false, true]) {
        const t = queueFixture(64, 1, secondLamp ? [[0], [0]] : [[0]]);
        t.sum.setLamp('0', [1, 1, 1]);
        if (secondLamp) t.sum.setLamp('1', [1, 1, 1]);
        await t.settle();
        const before = t.sum.stats();
        t.direct.busy = true;
        if (forced) t.sum.touchDirect([0]);
        t.sum.setLamp('0', [.5, .5, .5]);
        await t.step(); // First quick batch is in flight.
        t.sum.setLamp('0', [.2, .2, .2]);
        for (let i = 0; i < 12; i++) await t.step();
        assert.equal(t.sum.stats().quickBatches - before.quickBatches, 2,
            `both edits reach the picture during redraw (forced=${forced}, second lamp=${secondLamp})`);
        assert.equal(t.sum.stats().exactBatches, before.exactBatches);
        t.direct.busy = false;
        t.setSun(1);
        await t.settle();
        assert.deepEqual(t.exactAt, [1], 'late edit still gets an exact pass');
        t.sum.dispose();
    }

    // One tile goes into the exact batch and one still waits in the queue.
    const t = queueFixture(1024, 5, secondLamp ? [[0, 1024], [0, 1024]] : [[0, 1024]]);
    t.sum.setLamp('0', [1, 1, 1]);
    if (secondLamp) t.sum.setLamp('1', [1, 1, 1]);
    await t.settle();
    const before = t.sum.stats();
    t.sum.touchDirect(t.all);
    t.sum.setLamp('0', [.2, .2, .2]);
    await t.step();
    t.direct.busy = true;
    for (let i = 0; i < 12; i++) await t.step();
    assert.equal(t.sum.stats().quickTiles - before.quickTiles, 2,
        'both queued lamp edits reach the picture as a redraw starts');
    assert.equal(t.sum.stats().exactBatches, before.exactBatches);
    t.direct.busy = false;
    t.setSun(1);
    await t.settle();
    assert.ok(t.exactAt.every(sun => sun === 1), 'all tiles get their exact pass after the redraw');
    t.sum.dispose();
}

// An unrelated quick edit must yield the shared accumulator without dropping exact tiles.
{
    const t = queueFixture(64, 3, [[2]]);
    t.sum.setLamp('0', [1, 1, 1]);
    await t.settle();
    const before = t.sum.stats();
    t.direct.busy = true;
    t.sum.touchDirect([0, 1]);
    await t.step(); // Stage exact work that cannot yet commit.
    t.sum.setLamp('0', [.2, .2, .2]);
    for (let i = 0; i < 12; i++) await t.step();
    assert.equal(t.sum.stats().restarts - before.restarts, 1);
    assert.equal(t.sum.stats().quickTiles - before.quickTiles, 1);
    assert.equal(t.sum.stats().exactBatches, before.exactBatches);
    t.direct.busy = false;
    t.setSun(1);
    await t.settle();
    assert.deepEqual(t.exactAt, [1, 1, 1], 'interrupted and edited tiles all reach the new sun');
    t.sum.dispose();
}

const mixedFixture = await mixedLot();
const mixedRenderer = new CpuRenderer();
const mixed = createDaylight({renderer: mixedRenderer, ...mixedFixture});
mixed.update(lookA);
for (let i = 0; !mixedRenderer.cachePasses.get(1)?.length && i < 50; i++) {
    mixed.step();
    await new Promise(resolve => setTimeout(resolve, 0));
}
assert.ok(mixed.stats().twoPass && mixed.busy);
assert.deepEqual(mixedRenderer.cachePasses.get(0), [1]);
assert.deepEqual(mixedRenderer.cachePasses.get(1), [1]);
mixed.update(dlNight);
for (let i = 0; mixed.busy && i < 20; i++) mixed.step();
assert.equal(mixed.stats().shadowPasses, 2);
assert.equal(mixed.stats().redraws, 1, 'mixed redraw finishes after sunset');
assert.deepEqual(mixedRenderer.cachePasses.get(0), [1, 2]);
assert.deepEqual(mixedRenderer.cachePasses.get(1), [1, 2]);
assert.ok(mixedRenderer.draws.indexOf('daylight-dilate-array') < mixedRenderer.draws.indexOf('daylight-blit'));
assert.ok(mixedRenderer.draws.includes('daylight-blit'));
const [dense] = mixedRenderer.pointBuffers;
assert.equal(dense.userData.pointStart, 0);
assert.equal(dense.attributes.octNormal.itemSize, 2);
assert.equal(dense.attributes.uv, undefined);
assert.equal(dense.attributes.position.array.byteLength + dense.attributes.octNormal.array.byteLength,
    mixedFixture.manifest.total * 8);
mixed.dispose();

// The point format can omit a number within an otherwise bindable model.
const sparsePart = mixedFixture.points.get('furniture:patio').parts[0];
sparsePart.points[sparsePart.points.indexOf(1)] = 0;
const sparseRenderer = new CpuRenderer();
const sparse = createDaylight({renderer: sparseRenderer, ...mixedFixture});
sparse.update(lookA);
for (let i = 0; !sparse.settled && i < 50; i++) {
    sparse.step();
    await new Promise(resolve => setTimeout(resolve, 0));
}
assert.ok(sparse.settled);
const [yardPoints, patioPoints] = sparseRenderer.pointBuffers;
assert.equal(yardPoints.attributes.uv, undefined);
assert.equal(yardPoints.userData.pointStart, mixedFixture.manifest.models[1].first);
assert.ok(patioPoints.attributes.uv);
assert.equal(patioPoints.attributes.position.count, mixedFixture.manifest.models[0].count - 1);
sparse.dispose();

const thinRenderer = new CpuRenderer();
const thin = createDaylight({renderer: thinRenderer, scene: thinTriangles(), manifest: {...manifest, layers: []}});
thin.update(lookA);
for (let i = 0; !thin.settled && i < 30; i++) { thin.step(); await Promise.resolve(); }
assert.ok(thin.settled);
assert.equal(thinRenderer.pointBuffers.length, 2);
for (const {attributes: {uv}} of thinRenderer.pointBuffers) {
    assert.ok(uv.count > 0, 'each triangle needs conservative coverage');
}
assert.ok(Array.from({length: thinRenderer.pointBuffers[0].attributes.uv.count}, (_, i) =>
    thinRenderer.pointBuffers[0].attributes.uv.getX(i) * 64).some(x => Math.abs(x - 6.5) < .001),
    'the rounded-out centre must receive a point');
thin.dispose();

// D1: Crown-list revision tying for two-stage sampling and async readback (all 5 scenarios)
{
    const makeCrown = x => ({
        center: [x, 2, 0], radius: 1.5, halfHeight: 2.0, crownCenterFrac: 0.58,
        obb: {
            invMatrix: new THREE.Matrix4().makeTranslation(-x, -2, 0),
            bMin: new THREE.Vector3(-1.5, -2, -1.5),
            bMax: new THREE.Vector3(1.5, 2, 1.5),
        },
        lastSun: [1, 1, 1],
    });
    const makePlantScene = (twoPass) => {
        const s = new THREE.Scene();
        const g = new THREE.PlaneGeometry(twoPass ? 40 : 4, twoPass ? 40 : 4);
        g.rotateX(-Math.PI / 2);
        chart(g, [0.1, 0.1, 0.9, 0.1, 0.1, 0.9, 0.9, 0.9]);
        s.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial()));
        const house = new THREE.Mesh(new THREE.BoxGeometry(twoPass ? 2 : 3, 3, twoPass ? 2 : 3), new THREE.MeshStandardMaterial());
        house.name = 'roof';
        house.position.set(0, 1.5, 0);
        s.add(house);
        // Attach a plant caster so two-stage (Stage 1 house, Stage 2 plants) runs across separate steps
        const cGeo = new THREE.BoxGeometry(1, 2, 1);
        cGeo.computeBoundingBox();
        const holder = new THREE.Group();
        holder.userData.plantCasterPlacements = [{
            caster: {parts: [{geometry: cGeo, matrix: new THREE.Matrix4(), isLeaf: false, alphaTest: 0, side: THREE.FrontSide}]},
            matrix: new THREE.Matrix4().makeTranslation(5, 1, 0),
            castsShadow: true,
        }];
        s.add(holder);
        return s;
    };
    const makeCrownCpuRenderer = ({asyncPbo = false} = {}) => {
        const r = new CpuRenderer();
        r.crownPassLog = [];
        r.pboReady = false;
        r.readPixelsPayload = null;
        r.pboSnapshot = null;
        r.readRenderTargetPixels = (_t, _x, _y, w, _h, buf) => {
            for (let i = 0; i < w * 4; i++) buf[i] = r.readPixelsPayload ? r.readPixelsPayload[i % r.readPixelsPayload.length] : 200;
        };
        if (asyncPbo) {
            r.gl.PIXEL_PACK_BUFFER = 0x88EB;
            r.gl.SYNC_GPU_COMMANDS_COMPLETE = 0x9117;
            r.gl.TIMEOUT_EXPIRED = 0x911B;
            r.gl.CONDITION_SATISFIED = 0x911C;
            r.gl.SYNC_FLUSH_COMMANDS_BIT = 1;
            r.gl.RGBA = 0x1908;
            r.gl.UNSIGNED_BYTE = 0x1401;
            r.gl.STREAM_READ = 0x88E1;
            r.gl.createBuffer = () => ({id: 1});
            r.gl.deleteBuffer = () => {};
            r.gl.bindBuffer = () => {};
            r.gl.bufferData = () => {};
            r.gl.readPixels = (_x, _y, w, h) => {
                const snap = new Uint8Array(w * h * 4);
                for (let i = 0; i < snap.length; i++) {
                    snap[i] = r.readPixelsPayload ? r.readPixelsPayload[i % r.readPixelsPayload.length] : 180;
                }
                r.pboSnapshot = snap;
            };
            r.gl.fenceSync = () => ({sync: true});
            r.gl.deleteSync = () => {};
            r.gl.flush = () => {};
            r.gl.clientWaitSync = () => r.pboReady ? r.gl.CONDITION_SATISFIED : r.gl.TIMEOUT_EXPIRED;
            r.gl.getBufferSubData = (_target, _off, out) => {
                const src = r.pboSnapshot;
                assert.ok(src, 'fake PBO readPixels must have snapshotted pixels before poll');
                for (let i = 0; i < out.length; i++) out[i] = src[i] ?? 0;
            };
        }
        const origRender = r.render.bind(r);
        r.render = sc => {
            origRender(sc);
            for (const ch of sc.children) {
                if (ch.material?.name === 'daylight-crown-sample') {
                    const arr = ch.geometry.attributes.crownCenter.array;
                    const pts = [];
                    for (let i = 0; i < ch.geometry.drawRange.count; i++) {
                        pts.push([arr[i * 3], arr[i * 3 + 1], arr[i * 3 + 2]]);
                    }
                    const stride = (pts.length >= 7 && pts.length % 7 === 0) ? 7 : 1;
                    const centers = [];
                    for (let i = 0; i < pts.length; i += stride) centers.push(pts[i]);
                    r.crownPassLog.push({
                        blending: ch.material.blending,
                        count: ch.geometry.drawRange.count,
                        hasObbStep: Array.from(ch.geometry.attributes.crownStepDist.array).some(v => v > 0),
                        points: pts,
                        centers,
                    });
                }
            }
        };
        return r;
    };
    const assertPairedStages = (log, expectedCenters, label) => {
        const stage2Indices = [];
        for (let i = 0; i < log.length; i++) {
            if (log[i].hasObbStep) {
                stage2Indices.push(i);
                assert.equal(log[i].blending, THREE.CustomBlending, `${label}: Stage 2 must MIN-blend with Stage 1`);
                assert.ok(i > 0 && !log[i - 1].hasObbStep, `${label}: Stage 2 at #${i} must immediately follow Stage 1`);
                assert.deepEqual(log[i].points, log[i - 1].points,
                    `${label}: Stage 2 positions must match Stage 1 (${JSON.stringify(log[i].centers)} vs ${JSON.stringify(log[i - 1].centers)})`);
            }
        }
        assert.ok(stage2Indices.length >= 1, `${label}: expected at least one Stage 2 draw`);
        const lastIdx = stage2Indices.at(-1);
        assert.deepEqual(log[lastIdx - 1].centers, expectedCenters, `${label}: final Stage 1 drew current crowns`);
        assert.deepEqual(log[lastIdx].centers, expectedCenters, `${label}: final Stage 2 drew current crowns`);
    };
    const makeMockPlants = (crownArr) => {
        let rev = 1;
        const writes = [];
        return {
            get revision() { return rev; },
            crowns: () => crownArr,
            replace(next) { crownArr = next; rev++; },
            setCrownSun(bytes) { writes.push({rev, len: bytes.length, bytes: Array.from(bytes)}); },
            writes,
        };
    };
    const m1 = {page: 64, pages: 1, vertexPages: 0, models: [], layers: []};

    // Case 1: Attach between Stage 1 (house draw) and Stage 2 (plant draw)
    {
        const r = makeCrownCpuRenderer();
        const dl = createDaylight({renderer: r, scene: makePlantScene(false), plan: {}, manifest: m1});
        dl.update(lookA);
        // Step until Stage 1 (house shadow) has executed, before Stage 2 (plant batch)
        for (let i = 0; i < 10 && r.shadowScenes.length === 0; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(r.shadowScenes.length, 1, 'D1.1: Stage 1 house shadow ran');
        assert.equal(dl.stats().twoPass, false, 'D1.1: single-pass scene');
        const mp = makeMockPlants([makeCrown(5)]);
        dl.setPlants(mp);
        for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
        assert.ok(dl.settled, 'D1.1: settled after full resample');
        assert.equal(mp.writes.length, 1, 'D1.1: crowns sampled after attach between stages');
        assertPairedStages(r.crownPassLog, [[5, 2, 0]], 'D1.1');
        dl.dispose();
    }

    // Case 2: Attach on the FIRST redraw after the shadow pass (during house-pages, when !cacheReady && !activeSunDir)
    {
        const r = makeCrownCpuRenderer();
        const dl = createDaylight({renderer: r, scene: makePlantScene(false), plan: {}, manifest: m1});
        dl.update(lookA);
        // Step through both house-shadow (base + plant batch) so we are now in house-pages, before finishJob!
        for (let i = 0; i < 15 && r.shadowScenes.length < 2; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(dl.ready, false, 'D1.2: still on first redraw before cacheReady');
        const mp = makeMockPlants([makeCrown(5)]);
        dl.setPlants(mp);
        for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
        assert.ok(dl.settled, 'D1.2: settled');
        assert.equal(mp.writes.length, 1, 'D1.2: crowns attached during first redraw pages must be sampled');
        assertPairedStages(r.crownPassLog, [[5, 2, 0]], 'D1.2');
        dl.dispose();
    }

    // Case 3: More crowns between Stage 1 and Stage 2
    {
        const r = makeCrownCpuRenderer();
        const mp = makeMockPlants([makeCrown(5)]);
        const dl = createDaylight({renderer: r, scene: makePlantScene(false), plan: {}, manifest: m1, plants: mp});
        dl.update(lookA);
        for (let i = 0; i < 10 && r.crownPassLog.length === 0; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(r.crownPassLog.length, 1, 'D1.3: Stage 1 ran with 1 crown');
        assert.deepEqual(r.crownPassLog[0].centers, [[5, 2, 0]]);
        mp.replace([makeCrown(5), makeCrown(8)]);
        for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
        assert.ok(dl.settled, 'D1.3: settled');
        assert.equal(mp.writes.length, 1, 'D1.3: stale 1-crown sample dropped, 2-crown resample written');
        assert.equal(mp.writes[0].len, 8, 'D1.3: written bytes match 2 crowns');
        assertPairedStages(r.crownPassLog, [[5, 2, 0], [8, 2, 0]], 'D1.3');
        dl.dispose();
    }

    // Case 4: Same number of crowns, but different crown objects between Stage 1 and Stage 2
    {
        const r = makeCrownCpuRenderer();
        const mp = makeMockPlants([makeCrown(5), makeCrown(8)]);
        const dl = createDaylight({renderer: r, scene: makePlantScene(false), plan: {}, manifest: m1, plants: mp});
        dl.update(lookA);
        for (let i = 0; i < 10 && r.crownPassLog.length === 0; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(r.crownPassLog.length, 1, 'D1.4: Stage 1 ran with original 2 crowns');
        assert.deepEqual(r.crownPassLog[0].centers, [[5, 2, 0], [8, 2, 0]]);
        mp.replace([makeCrown(12), makeCrown(15)]);
        for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
        assert.ok(dl.settled, 'D1.4: settled');
        assert.equal(mp.writes.length, 1, 'D1.4: stale same-length sample dropped, new crowns resampled');
        assert.equal(mp.writes[0].rev, 2, 'D1.4: write occurred for revision 2');
        assertPairedStages(r.crownPassLog, [[12, 2, 0], [15, 2, 0]], 'D1.4');
        dl.dispose();
    }

    // Case 5: Replacement before async PBO readback ends
    {
        const r = makeCrownCpuRenderer({asyncPbo: true});
        r.readPixelsPayload = new Uint8Array([11, 22, 33, 255]);
        const mp1 = makeMockPlants([makeCrown(5)]);
        const dl = createDaylight({renderer: r, scene: makePlantScene(false), plan: {}, manifest: m1, plants: mp1});
        dl.update(lookA);
        // Run until Stage 2 initiates PBO readback and enters crown-read phase (pboReady=false)
        for (let i = 0; i < 20 && r.crownPassLog.length < 2; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(r.crownPassLog.length, 2, 'D1.5: Stage 1 + Stage 2 ran');
        dl.step(); // raster page -> enters crown-read
        dl.step(); // polls PBO -> still pending
        // Replace plants BEFORE readback finishes!
        const mp2 = makeMockPlants([makeCrown(10)]);
        r.readPixelsPayload = new Uint8Array([99, 88, 77, 255]);
        dl.setPlants(mp2);
        r.pboReady = true;
        for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
        assert.ok(dl.settled, 'D1.5: settled');
        assert.equal(mp1.writes.length, 0, 'D1.5: old plants must not receive stale readback');
        assert.equal(mp2.writes.length, 1, 'D1.5: new plants receive fresh resample');
        assert.deepEqual(mp2.writes[0].bytes, [99, 88, 77, 255], 'D1.5: new plants got fresh bytes, not stale [11,22,33]');
        assertPairedStages(r.crownPassLog, [[10, 2, 0]], 'D1.5');
        dl.dispose();
    }
}

// D2: Late plant casters arriving in a burst reach sun pages, free old batches, and cause ONE redraw
{
    const r = new CpuRenderer();
    const s = new THREE.Scene();
    const g = new THREE.PlaneGeometry(20, 20);
    g.rotateX(-Math.PI / 2);
    chart(g, [0.1, 0.1, 0.9, 0.1, 0.1, 0.9, 0.9, 0.9]);
    s.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial()));
    const yard = new THREE.Group();
    yard.name = 'yard';
    s.add(yard);
    const m1 = {page: 64, pages: 1, vertexPages: 0, models: [], layers: []};
    const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1});
    dl.update(lookA);
    for (let i = 0; i < 30 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
    assert.equal(dl.stats().redraws, 1);
    assert.equal(dl.stats().plantCasters.draws, 0, 'D2: starts with 0 plant casters');

    // Burst of 3 late cards arriving before next step()
    for (let k = 0; k < 3; k++) {
        const cGeo = new THREE.BoxGeometry(1, 2, 1);
        cGeo.computeBoundingBox();
        const cell = new THREE.Group();
        cell.userData.plantCasterPlacements = [{
            caster: {parts: [{geometry: cGeo, matrix: new THREE.Matrix4(), isLeaf: false, alphaTest: 0, side: THREE.FrontSide}]},
            matrix: new THREE.Matrix4().makeTranslation(k * 3, 1, 0),
            castsShadow: true,
        }];
        yard.add(cell);
        yard.userData.plantCardsVersion = (yard.userData.plantCardsVersion || 0) + 1;
        dl.refreshPlants?.();
    }
    for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
    assert.equal(dl.stats().redraws, 2, 'D2: burst of 3 late cards causes ONE redraw, not 3');
    assert.equal(dl.stats().plantCasters.draws, 3, 'D2: all 3 late casters reached sun pages');

    // A plant that changes at the same spot (size, tilt or shape) also redraws; an unchanged one does not.
    const settle = async () => { for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); } };
    const placement = yard.children[0].userData.plantCasterPlacements[0];
    dl.refreshPlants(); await settle();
    assert.equal(dl.stats().redraws, 2, 'unchanged plants cause no redraw');
    placement.matrix.scale(new THREE.Vector3(1, 1.5, 1));
    dl.refreshPlants(); await settle();
    assert.equal(dl.stats().redraws, 3, 'a taller plant at the same spot redraws');
    placement.matrix.multiply(new THREE.Matrix4().makeRotationZ(0.2));
    dl.refreshPlants(); await settle();
    assert.equal(dl.stats().redraws, 4, 'a tilted plant at the same spot redraws');
    const swapped = new THREE.ConeGeometry(1, 2, 6);
    placement.caster = {parts: [{...placement.caster.parts[0], geometry: swapped}]};
    dl.refreshPlants(); await settle();
    assert.equal(dl.stats().redraws, 5, 'a different plant shape at the same spot redraws');
    dl.dispose();
}

// D6: Take season values once at the start of a sun redraw; check every distinct casting value
{
    const r = new CpuRenderer();
    const seasonReads = [];
    const origRender = r.render.bind(r);
    r.render = sc => {
        origRender(sc);
        for (const ch of sc.children) {
            if (ch.material?.name === 'daylight-shadow-alpha' && ch.material.uniforms?.seasonFoliage) {
                seasonReads.push(ch.material.uniforms.seasonFoliage.value.x);
            }
        }
    };
    const s = new THREE.Scene();
    const g = new THREE.PlaneGeometry(40, 40);
    g.rotateX(-Math.PI / 2);
    chart(g, [0.1, 0.1, 0.9, 0.1, 0.1, 0.9, 0.9, 0.9]);
    s.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial()));
    const house = new THREE.Mesh(new THREE.BoxGeometry(3, 3, 3), new THREE.MeshStandardMaterial());
    house.name = 'roof';
    house.position.set(0, 1.5, 0);
    s.add(house);

    // Two distinct foliage casters with separate seasonFoliage uniform objects and the SAME alphaTest
    const u1 = {value: new THREE.Vector3(1, 0, 0)};
    const u2 = {value: new THREE.Vector3(1, 0, 0)};
    for (const [idx, u] of [[0, u1], [1, u2]]) {
        const lg = new THREE.PlaneGeometry(2, 2);
        lg.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute([0.5, 0, 0.5, 0, 0.5, 0, 0.5, 0], 2));
        const lm = new THREE.MeshStandardMaterial({alphaTest: 0.5});
        lm.userData.seasonFoliage = true;
        lm.userData.bakedPlantUniforms = {seasonFoliage: u};
        const m = new THREE.Mesh(lg, lm);
        m.position.set(idx === 0 ? 1 : 12, 2, 0);
        s.add(m);
    }
    const m1 = {page: 64, pages: 1, vertexPages: 0, models: [], layers: []};
    const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1});
    dl.update(lookA);
    // Run until house-shadow pass renders once, then mutate u1 mid-redraw before yard-shadow!
    for (let i = 0; i < 15 && seasonReads.length < 2; i++) { dl.step(); await Promise.resolve(); }
    assert.ok(dl.stats().twoPass, 'D6: two-pass scene');
    assert.deepEqual(seasonReads.slice(0, 2), [1, 1], 'D6: house pass saw initial season 1');
    u1.value.set(0, 0, 0);
    // Finish the in-flight redraw (without letting the next redraw start)
    for (let i = 0; i < 30 && dl.stats().redraws < 1; i++) { dl.step(); await Promise.resolve(); }
    assert.deepEqual(seasonReads.slice(2, 4), [1, 1], 'D6: yard pass of same redraw MUST keep snapshotted season 1');
    // Now step to let daylight detect the changed season and perform redraw #2
    for (let i = 0; i < 30 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
    assert.equal(dl.stats().redraws, 2, 'D6: season change triggers redraw #2');
    // Now keep u1 unchanged (0) and change ONLY the second distinct season source u2 (1 -> 0)!
    u2.value.set(0, 0, 0);
    for (let i = 0; i < 30 && dl.stats().redraws < 3; i++) { dl.step(); await Promise.resolve(); }
    assert.equal(dl.stats().redraws, 3, 'D6: changing ONLY the second distinct season value with same alphaTest must trigger a new redraw');
    dl.dispose();
}

// Finding 5 (plant batching by live season uniform) & Finding 6 (shadowMipBias scoped to plant casters only)
{
    const r = new CpuRenderer();
    const baseAlphaMats = [], plantAlphaMats = [];
    const origRender = r.render.bind(r);
    r.render = sc => {
        origRender(sc);
        for (const ch of sc.children) {
            if (ch.material?.name === 'daylight-shadow-alpha') {
                if (ch.isInstancedMesh) plantAlphaMats.push(ch.material);
                else baseAlphaMats.push(ch.material);
            }
        }
    };
    const s = new THREE.Scene();
    const g = new THREE.PlaneGeometry(20, 20);
    g.rotateX(-Math.PI / 2);
    chart(g, [0.1, 0.1, 0.9, 0.1, 0.1, 0.9, 0.9, 0.9]);
    s.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial()));

    // Non-plant alpha-tested fence cutout
    const fenceTex = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1, THREE.RGBAFormat);
    fenceTex.needsUpdate = true;
    const fenceMat = new THREE.MeshStandardMaterial({map: fenceTex, alphaTest: 0.5, side: THREE.DoubleSide});
    const fence = new THREE.Mesh(new THREE.PlaneGeometry(3, 2), fenceMat);
    fence.position.set(0, 1, 3);
    s.add(fence);

    // 3 plant placements sharing identical leaf geometry & alphaTest: placements 0 & 2 share uA, placement 1 uses uB
    const leafGeo = new THREE.PlaneGeometry(2, 2);
    leafGeo.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute([0.5, 0, 0.5, 0, 0.5, 0, 0.5, 0], 2));
    leafGeo.computeBoundingBox();
    const leafTex = new THREE.DataTexture(new Uint8Array([80, 140, 60, 255]), 1, 1, THREE.RGBAFormat);
    leafTex.needsUpdate = true;
    const uA = {value: new THREE.Vector3(1, 0, 0)};
    const uB = {value: new THREE.Vector3(1, 0, 0)};
    const matA1 = new THREE.MeshStandardMaterial({name: 'cardA1'});
    matA1.userData.bakedPlantUniforms = {seasonFoliage: uA};
    const matA2 = new THREE.MeshStandardMaterial({name: 'cardA2'});
    matA2.userData.bakedPlantUniforms = {seasonFoliage: {value: uA.value}}; // shares same live Vector3!
    const matB = new THREE.MeshStandardMaterial({name: 'cardB'});
    matB.userData.bakedPlantUniforms = {seasonFoliage: uB};
    const caster = {parts: [{geometry: leafGeo, matrix: new THREE.Matrix4(), map: leafTex, alphaTest: 0.5, seasonFoliage: true, side: THREE.DoubleSide}]};
    const holder = new THREE.Group();
    holder.userData.plantCasterPlacements = [
        {caster, matrix: new THREE.Matrix4().makeTranslation(-4, 2, 0), material: matA1, castsShadow: true},
        {caster, matrix: new THREE.Matrix4().makeTranslation(0, 2, 0), material: matB, castsShadow: true},
        {caster, matrix: new THREE.Matrix4().makeTranslation(4, 2, 0), material: matA2, castsShadow: true},
    ];
    s.add(holder);

    const m1 = {page: 64, pages: 1, vertexPages: 0, models: [], layers: []};
    const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1, shadowSize: 2048});
    dl.update(lookA);
    for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
    assert.equal(dl.stats().redraws, 1);
    assert.equal(dl.stats().plantCasters.draws, 2, 'placements sharing a live season uniform share 1 draw, distinct uniform gets its own');
    assert.ok(baseAlphaMats.length >= 1, 'fence cutout rendered with alpha shadow material');
    assert.ok(plantAlphaMats.length >= 2, 'plant casters rendered with alpha shadow materials');
    for (const bm of baseAlphaMats) {
        assert.equal(bm.defines?.USE_SHADOW_MIP_BIAS, undefined, 'F6: base cutout must not define USE_SHADOW_MIP_BIAS');
        assert.equal(bm.uniforms?.shadowMipBias, undefined, 'F6: base cutout must not carry unused shadowMipBias uniform');
    }
    for (const pm of plantAlphaMats) {
        assert.equal(pm.defines?.USE_SHADOW_MIP_BIAS, 1, 'F6: plant caster must define USE_SHADOW_MIP_BIAS at 2048');
        assert.equal(pm.uniforms?.shadowMipBias?.value, -1, 'F6: plant caster shadowMipBias is -1 at 2048');
    }
    // Mutating ONLY uB must trigger a new redraw
    uB.value.set(0, 0, 0);
    for (let i = 0; i < 40 && !dl.settled; i++) { dl.step(); await Promise.resolve(); }
    assert.equal(dl.stats().redraws, 2, 'F5: changing only second plant season source triggers redraw');
    dl.dispose();
    fenceTex.dispose();
    leafTex.dispose();
}

// Findings 1 & 2: caster invalidation through warmup, cancelling crowns-only, frame.refreshPlants, empty crown agreement, and randomised sequences
{
    const {createBakedFrame} = await baked('frame');
    const {plantCardPlane} = await import(file('static/twin/plant_card_geometry.js'));
    const m1 = {page: 64, pages: 1, vertexPages: 0, models: [], layers: []};
    const makeCrown = x => ({
        center: [x, 2, 0], radius: 1.5, halfHeight: 2.0, crownCenterFrac: 0.58,
        obb: {
            invMatrix: new THREE.Matrix4().makeTranslation(-x, -2, 0),
            bMin: new THREE.Vector3(-1.5, -2, -1.5),
            bMax: new THREE.Vector3(1.5, 2, 1.5),
        },
        lastSun: [1, 1, 1],
    });
    const makeMockPlants = (crownArr) => {
        let rev = 1;
        const writes = [];
        return {
            get revision() { return rev; },
            crowns: () => crownArr,
            apply() { return false; },
            replace(next) { crownArr = next; rev++; },
            setCrownSun(bytes) { writes.push({rev, len: bytes.length, centers: crownArr.map(c => c.center), bytes: Array.from(bytes)}); },
            writes,
        };
    };
    const makeSchedScene = () => {
        const s = new THREE.Scene();
        const g = new THREE.PlaneGeometry(4, 4);
        g.rotateX(-Math.PI / 2);
        chart(g, [0.1, 0.1, 0.9, 0.1, 0.1, 0.9, 0.9, 0.9]);
        s.add(new THREE.Mesh(g, new THREE.MeshStandardMaterial()));
        const house = new THREE.Mesh(new THREE.BoxGeometry(2, 3, 2), new THREE.MeshStandardMaterial());
        house.name = 'roof';
        house.position.set(0, 1.5, 0);
        s.add(house);
        const yard = new THREE.Group();
        yard.name = 'yard';
        const cGeo = new THREE.BoxGeometry(1, 2, 1);
        cGeo.computeBoundingBox();
        const placement = {
            caster: {parts: [{geometry: cGeo, matrix: new THREE.Matrix4(), isLeaf: false, alphaTest: 0, side: THREE.FrontSide}]},
            matrix: new THREE.Matrix4().makeTranslation(5, 1, 0),
            castsShadow: true,
        };
        yard.userData.plantCasterPlacements = [placement];
        s.add(yard);
        return {s, yard, placement};
    };
    const makeSchedRenderer = () => {
        const r = new CpuRenderer();
        r.deferredCompile = null;
        r.crownPassLog = [];
        r.lastShadowCasterX = null;
        r.readRenderTargetPixels = (_t, _x, _y, w, _h, buf) => { for (let i = 0; i < w * 4; i++) buf[i] = 200; };
        const origCompile = r.compileAsync.bind(r);
        r.compileAsync = sc => r.deferredCompile ? r.deferredCompile : origCompile(sc);
        const origRender = r.render.bind(r);
        r.render = sc => {
            origRender(sc);
            for (const ch of sc.children) {
                if (ch.isInstancedMesh && ch.material?.name?.startsWith('daylight-shadow')) {
                    const m = new THREE.Matrix4();
                    ch.getMatrixAt(0, m);
                    r.lastShadowCasterX = m.elements[12];
                }
                if (ch.material?.name === 'daylight-crown-sample') {
                    r.crownPassLog.push({count: ch.geometry.drawRange.count});
                }
            }
        };
        return r;
    };

    // F1: caster move -> deferred shader warm-up -> update(same sun) during warm-up must still redraw
    {
        const r = makeSchedRenderer();
        const {s, placement} = makeSchedScene();
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1});
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.stats().redraws, 1);
        let releaseWarm;
        r.deferredCompile = new Promise(res => { releaseWarm = res; });
        placement.matrix.makeTranslation(9, 1, 0);
        dl.refreshPlants();
        assert.equal(dl.step(), true);
        dl.update(lookA); // same sun while warmup is pending
        assert.equal(dl.settled, false);
        r.deferredCompile = null;
        releaseWarm();
        await Promise.resolve();
        await Promise.resolve();
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(dl.stats().redraws, 2, 'F1: caster invalidation survives update(same sun) during warmup');
        assert.equal(r.lastShadowCasterX, 9, 'F1: second redraw used moved caster');
        dl.dispose();
    }

    // F2a: refreshPlants() midway through crowns-only with unchanged casters & plants.apply() still writes sample
    {
        const r = makeSchedRenderer();
        const {s} = makeSchedScene();
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1});
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        const mp = makeMockPlants([makeCrown(5)]);
        dl.setPlants(mp);
        assert.equal(dl.step(), true);
        assert.equal(r.crownPassLog.length, 1);
        dl.refreshPlants();
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, 1, 'F2a: cancelled crowns-only still produces crown sample');
        dl.dispose();
    }

    // F2b: frame.refreshPlants() applies new crown list before daylight detects change
    {
        const r = makeSchedRenderer();
        const {s} = makeSchedScene();
        const tex = new THREE.DataTexture(new Uint8Array([80, 140, 55, 255]), 1, 1, THREE.RGBAFormat);
        tex.needsUpdate = true;
        const mat = new THREE.MeshStandardMaterial({name: 'plant card: Bush', map: tex, alphaTest: 0.45, side: THREE.DoubleSide});
        mat.userData.seasonCardAtlas = 0;
        mat.userData.seasonFoliage = 'card';
        const g1 = plantCardPlane(1.5, 1.5, 0);
        g1.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute([0.2, 0.5, 0.2, 0.5, 0.2, 0.5, 0.2, 0.5], 2));
        const card1 = new THREE.Mesh(g1, mat);
        card1.position.set(1, 0, 1);
        s.add(card1);
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1});
        const frame = createBakedFrame({renderer: r, scene: s, plan: {}, manifest: m1, points: new Map(), sum: {texture: new THREE.DataArrayTexture()}, daylight: dl});
        await frame.apply();
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);

        const g2 = plantCardPlane(1.5, 1.5, 0);
        g2.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute([0.2, 0.5, 0.2, 0.5, 0.2, 0.5, 0.2, 0.5], 2));
        const card2 = new THREE.Mesh(g2, mat);
        card2.position.set(-2, 0, 2);
        s.add(card2);
        const passesBefore = r.crownPassLog.length;
        frame.refreshPlants();
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.ok(r.crownPassLog.length > passesBefore, 'F2b: frame.refreshPlants resamples new crown revision');
        frame.dispose();
        dl.dispose();
        tex.dispose();
    }

    // F2c: emptying crown list after queueing leaves settled=true and step()=false
    {
        const r = makeSchedRenderer();
        const {s} = makeSchedScene();
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1});
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        const mp = makeMockPlants([makeCrown(5)]);
        dl.setPlants(mp);
        assert.equal(dl.settled, false);
        mp.replace([]);
        assert.equal(dl.settled, true, 'F2c: empty crown list owes nothing');
        assert.equal(dl.step(), false, 'F2c: step() agrees with settled=true');
        dl.dispose();
    }

    const makeFakeTimers = () => {
        let now = 0;
        let nextId = 1;
        const active = new Map();
        const scheduled = [];
        const clock = () => now;
        const timer = {
            set(fn, ms) {
                const id = nextId++;
                active.set(id, {fn, at: now + ms, delay: ms});
                scheduled.push(ms);
                return id;
            },
            clear(id) {
                active.delete(id);
            },
        };
        const advance = ms => {
            const target = now + ms;
            while (true) {
                let soonestId = null, soonestAt = Infinity;
                for (const [id, rec] of active) {
                    if (rec.at <= target && rec.at < soonestAt) {
                        soonestAt = rec.at;
                        soonestId = id;
                    }
                }
                if (soonestId === null) break;
                const rec = active.get(soonestId);
                active.delete(soonestId);
                now = rec.at;
                rec.fn();
            }
            now = target;
        };
        return {clock, timer, advance, active, scheduled, now: () => now};
    };

    // Round 3 Findings 1, 2 & 3 + Round 4 Findings 1 & 3: crown readback fault handling, delayed retry,
    // GL error checks, context loss raw GL invalidation, and sunThreshold: 0
    const makeStrictPboRenderer = () => {
        const r = makeSchedRenderer();
        let nextObjId = 1;
        let contextLost = false;
        const liveBuffers = new Set();
        const liveSyncs = new Set();
        r.pboReady = true;
        r.nullFence = false;
        r.nullBuffer = false;
        r.waitFailed = false;
        r.syncReadThrows = false;
        r.loseOnSyncRead = false;
        r.allocError = 0;
        r.readPixelsError = 0;
        r.copyError = 0;
        r.copyThrows = false;
        r.getErrorAlwaysLost = false;
        r.glErrorQueue = [];
        r.getErrorCalls = 0;
        r.readPixelsPayload = new Uint8Array([180, 160, 140, 255]);
        r.pboSnapshot = null;
        r.createdBuffers = 0;
        r.deletedBuffers = 0;
        r.createdSyncs = 0;
        r.getBufferSubDataCalls = 0;
        r.syncReadCalls = 0;
        r.deadGlCalls = [];
        const checkObj = (op, obj) => {
            if (contextLost) r.deadGlCalls.push(`${op}:while-lost`);
            if (obj && !obj.alive) r.deadGlCalls.push(`${op}:dead-${obj.kind}#${obj.id}`);
        };
        r.loseContext = ({dispatch = true} = {}) => {
            contextLost = true;
            for (const b of liveBuffers) b.alive = false;
            for (const s of liveSyncs) s.alive = false;
            liveBuffers.clear();
            liveSyncs.clear();
            if (dispatch) r.domElement.dispatchEvent(new Event('webglcontextlost'));
        };
        r.restoreContext = ({dispatch = true} = {}) => {
            contextLost = false;
            r.pboSnapshot = null;
            r.glErrorQueue.length = 0;
            if (dispatch) r.domElement.dispatchEvent(new Event('webglcontextrestored'));
        };
        r.readRenderTargetPixels = (_t, _x, _y, w, _h, buf) => {
            r.syncReadCalls++;
            if (r.loseOnSyncRead) {
                r.loseContext({dispatch: false});
                buf.fill(0, 0, w * 4);
                return;
            }
            if (r.syncReadThrows) throw new Error('simulated readRenderTargetPixels failure');
            for (let i = 0; i < w * 4; i++) buf[i] = r.readPixelsPayload[i % r.readPixelsPayload.length];
        };
        r.gl.NO_ERROR = 0;
        r.gl.INVALID_OPERATION = 0x0502;
        r.gl.OUT_OF_MEMORY = 0x0505;
        r.gl.CONTEXT_LOST_WEBGL = 0x9242;
        r.gl.PIXEL_PACK_BUFFER = 0x88EB;
        r.gl.SYNC_GPU_COMMANDS_COMPLETE = 0x9117;
        r.gl.ALREADY_SIGNALED = 0x911A;
        r.gl.TIMEOUT_EXPIRED = 0x911B;
        r.gl.CONDITION_SATISFIED = 0x911C;
        r.gl.WAIT_FAILED = 0x911D;
        r.gl.SYNC_FLUSH_COMMANDS_BIT = 1;
        r.gl.RGBA = 0x1908;
        r.gl.UNSIGNED_BYTE = 0x1401;
        r.gl.STREAM_READ = 0x88E1;
        r.gl.isContextLost = () => contextLost;
        let boundPbo = null;
        r.boundPbo = () => boundPbo;
        r.gl.getError = () => {
            r.getErrorCalls++;
            if (r.getErrorAlwaysLost) return r.gl.CONTEXT_LOST_WEBGL;
            if (r.glErrorQueue.length) return r.glErrorQueue.shift();
            return r.gl.NO_ERROR;
        };
        r.gl.createBuffer = () => {
            if (contextLost) { r.deadGlCalls.push('createBuffer:while-lost'); return null; }
            if (r.nullBuffer) return null;
            const buf = {kind: 'buffer', id: nextObjId++, alive: true};
            liveBuffers.add(buf);
            r.createdBuffers++;
            return buf;
        };
        r.gl.deleteBuffer = buf => {
            checkObj('deleteBuffer', buf);
            if (buf) { buf.alive = false; liveBuffers.delete(buf); r.deletedBuffers++; }
        };
        r.gl.bindBuffer = (target, buf) => {
            if (target === r.gl.PIXEL_PACK_BUFFER) {
                checkObj('bindBuffer', buf);
                boundPbo = buf;
            }
        };
        r.gl.bufferData = (target) => {
            if (target === r.gl.PIXEL_PACK_BUFFER) {
                checkObj('bufferData', boundPbo);
                if (r.allocError) r.glErrorQueue.push(r.allocError);
            }
        };
        r.gl.readPixels = (_x, _y, w, h) => {
            checkObj('readPixels', boundPbo);
            if (r.readPixelsError) {
                r.glErrorQueue.push(r.readPixelsError);
                r.pboSnapshot = new Uint8Array(w * h * 4);
                return;
            }
            if (!boundPbo || !boundPbo.alive || contextLost) {
                r.pboSnapshot = new Uint8Array(w * h * 4);
                return;
            }
            const snap = new Uint8Array(w * h * 4);
            for (let i = 0; i < snap.length; i++) snap[i] = r.readPixelsPayload[i % r.readPixelsPayload.length];
            r.pboSnapshot = snap;
        };
        r.gl.fenceSync = () => {
            if (contextLost) { r.deadGlCalls.push('fenceSync:while-lost'); return null; }
            if (r.nullFence) return null;
            const s = {kind: 'sync', id: nextObjId++, alive: true};
            liveSyncs.add(s);
            r.createdSyncs++;
            return s;
        };
        r.gl.deleteSync = s => {
            checkObj('deleteSync', s);
            if (s) { s.alive = false; liveSyncs.delete(s); }
        };
        r.gl.flush = () => {
            if (contextLost) r.deadGlCalls.push('flush:while-lost');
        };
        r.gl.clientWaitSync = s => {
            checkObj('clientWaitSync', s);
            if (contextLost || !s?.alive || r.waitFailed) return r.gl.WAIT_FAILED;
            return r.pboReady ? r.gl.CONDITION_SATISFIED : r.gl.TIMEOUT_EXPIRED;
        };
        r.gl.getBufferSubData = (_target, _off, out) => {
            checkObj('getBufferSubData', boundPbo);
            r.getBufferSubDataCalls++;
            if (r.copyThrows) throw new Error('simulated getBufferSubData throw');
            if (r.copyError) {
                r.glErrorQueue.push(r.copyError);
                return; // leave destination unchanged (zeroed) without throwing
            }
            if (!boundPbo || !boundPbo.alive || contextLost || !r.pboSnapshot) {
                out.fill(0);
                return;
            }
            for (let i = 0; i < out.length; i++) out[i] = r.pboSnapshot[i] ?? 0;
        };
        return r;
    };

    // R3.1a: null fenceSync on a healthy context falls back synchronously to readRenderTargetPixels
    {
        const r = makeStrictPboRenderer();
        r.nullFence = true;
        r.readPixelsPayload = new Uint8Array([120, 140, 160, 255]);
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1, plants: mp});
        dl.update(lookA);
        let steps = 0;
        while (steps < 40) {
            const more = dl.step();
            assert.equal(more, !dl.settled, `R3.1a step #${steps}: step()=${more} vs settled=${dl.settled}`);
            steps++;
            await Promise.resolve();
            if (!more) break;
        }
        assert.ok(steps < 40, 'R3.1a: null fenceSync must settle via sync fallback');
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, 1, 'R3.1a: crown shade written once via sync fallback');
        assert.deepEqual(mp.writes[0].bytes, [120, 140, 160, 255]);
        assert.equal(r.syncReadCalls, 1, 'R3.1a: fell back to readRenderTargetPixels');
        assert.equal(dl.stats().crownReadbackFailures, 0);
        dl.dispose();
    }

    // R3.1b: null createBuffer on a healthy context falls back synchronously without binding null PBO
    {
        const r = makeStrictPboRenderer();
        r.nullBuffer = true;
        r.readPixelsPayload = new Uint8Array([110, 130, 150, 255]);
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1, plants: mp});
        dl.update(lookA);
        let steps = 0;
        while (steps < 40) {
            const more = dl.step();
            assert.equal(more, !dl.settled, `R3.1b step #${steps}: step() vs settled`);
            steps++;
            await Promise.resolve();
            if (!more) break;
        }
        assert.ok(steps < 40, 'R3.1b: null createBuffer must settle via sync fallback');
        assert.equal(mp.writes.length, 1);
        assert.deepEqual(mp.writes[0].bytes, [110, 130, 150, 255]);
        assert.equal(r.createdSyncs, 0, 'R3.1b: must not call fenceSync when createBuffer returned null');
        assert.equal(r.syncReadCalls, 1);
        assert.equal(dl.stats().crownReadbackFailures, 0);
        dl.dispose();
    }

    // R3.1c (updated for R4.1 pause rule): persistent readback failure pauses after 3 tries, keeps last shade,
    //        reports once in stats(), clears pause when crowns, sun, or context change, and step() agrees with settled throughout.
    {
        const ft = makeFakeTimers();
        const r = makeStrictPboRenderer();
        r.readPixelsPayload = new Uint8Array([210, 190, 170, 255]);
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1, plants: mp, clock: ft.clock, timer: ft.timer});
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, 1);
        assert.deepEqual(mp.writes[0].bytes, [210, 190, 170, 255]);

        // Now break both PBO and sync readback on a sun move
        r.nullFence = true;
        r.syncReadThrows = true;
        r.syncReadCalls = 0;
        dl.update(lookB);
        let steps = 0;
        while (steps < 60) {
            const more = dl.step();
            assert.equal(more, !dl.settled, `R3.1c fail step #${steps}: step()=${more} vs settled=${dl.settled}`);
            steps++;
            await Promise.resolve();
            if (!more) break;
        }
        assert.ok(steps < 60, 'R3.1c: persistent failure must pause and settle after 3 tries');
        assert.equal(dl.settled, true);
        assert.equal(r.syncReadCalls, 3, `R3.1c: must try exactly 3 times, got ${r.syncReadCalls}`);
        assert.equal(mp.writes.length, 1, 'R3.1c: keeps last shade on persistent failure');
        assert.equal(dl.stats().crownReadbackFailures, 1, 'R3.1c: reports failure once in stats()');
        assert.equal(dl.stats().crownReadbackFailed, true);
        assert.equal(ft.active.size, 1, 'R3.1c: 3 failures schedule a retry pause timer');
        assert.equal(ft.scheduled.at(-1), 2000, 'R3.1c: first pause is 2000 ms');
        // Further steps during the pause do zero work and do not re-count failure
        for (let i = 0; i < 20; i++) {
            assert.equal(dl.step(), false, 'R3.1c: step() stays false during pause');
            assert.equal(dl.settled, true);
        }
        assert.equal(r.syncReadCalls, 3, 'R3.1c: no further readbacks while paused');
        assert.equal(dl.stats().crownReadbackFailures, 1, 'R3.1c: stats() still reports failure once');

        // Recovery 1: crowns change -> clears pause timer, retries and succeeds when readback works again
        r.nullFence = false;
        r.syncReadThrows = false;
        r.readPixelsPayload = new Uint8Array([95, 105, 115, 255]);
        mp.replace([makeCrown(8)]);
        assert.equal(dl.settled, false, 'R3.1c: crown change clears pause');
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(ft.active.size, 0, 'R3.1c: success clears retry timer');
        assert.equal(mp.writes.length, 2);
        assert.deepEqual(mp.writes[1].bytes, [95, 105, 115, 255]);
        assert.equal(dl.stats().crownReadbackFailed, false);

        // Fail 3 times again, then verify Recovery 2 (sun change)
        r.nullFence = true;
        r.syncReadThrows = true;
        r.syncReadCalls = 0;
        dl.update(lookA);
        for (let i = 0; i < 60 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(r.syncReadCalls, 3);
        assert.equal(dl.stats().crownReadbackFailures, 2);
        assert.equal(ft.active.size, 1);
        r.nullFence = false;
        r.syncReadThrows = false;
        r.readPixelsPayload = new Uint8Array([60, 70, 80, 255]);
        dl.update(lookB);
        assert.equal(ft.active.size, 0, 'R3.1c: sun change clears retry timer');
        assert.equal(dl.settled, false, 'R3.1c: sun change retries');
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, 3);
        assert.deepEqual(mp.writes[2].bytes, [60, 70, 80, 255]);

        // Fail 3 times again, then verify Recovery 3 (context loss & restore)
        r.nullFence = true;
        r.syncReadThrows = true;
        r.syncReadCalls = 0;
        dl.update(lookA);
        for (let i = 0; i < 60 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(r.syncReadCalls, 3);
        assert.equal(ft.active.size, 1);
        r.loseContext();
        assert.equal(ft.active.size, 0, 'R3.1c: context loss clears retry timer');
        r.nullFence = false;
        r.syncReadThrows = false;
        r.readPixelsPayload = new Uint8Array([44, 55, 66, 255]);
        r.restoreContext();
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, 4);
        assert.deepEqual(mp.writes[3].bytes, [44, 55, 66, 255]);
        assert.deepEqual(r.deadGlCalls, []);
        dl.dispose();
    }

    // R3.1d: clientWaitSync returning WAIT_FAILED must NEVER publish bytes and must pause after 3 tries
    {
        const ft = makeFakeTimers();
        const r = makeStrictPboRenderer();
        r.readPixelsPayload = new Uint8Array([200, 200, 200, 255]);
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1, plants: mp, clock: ft.clock, timer: ft.timer});
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(mp.writes.length, 1);

        r.waitFailed = true;
        r.getBufferSubDataCalls = 0;
        r.createdSyncs = 0;
        dl.update(lookB);
        let steps = 0;
        while (steps < 60) {
            const more = dl.step();
            assert.equal(more, !dl.settled, `R3.1d step #${steps}: step() vs settled`);
            steps++;
            await Promise.resolve();
            if (!more) break;
        }
        assert.ok(steps < 60, 'R3.1d: WAIT_FAILED must settle into pause after 3 tries');
        assert.equal(dl.settled, true);
        assert.equal(r.getBufferSubDataCalls, 0, 'R3.1d: WAIT_FAILED must never read or publish PBO bytes');
        assert.equal(mp.writes.length, 1, 'R3.1d: WAIT_FAILED kept last shade');
        assert.equal(r.createdSyncs, 3, `R3.1d: expected 3 tries, got ${r.createdSyncs}`);
        assert.equal(dl.stats().crownReadbackFailures, 1);
        assert.equal(ft.active.size, 1);
        dl.dispose();
        assert.equal(ft.active.size, 0);
    }

    // R4.1a: Three slow (unsignaled) fences pause for 2 s, then recover with NOTHING changed in the scene
    {
        const ft = makeFakeTimers();
        const r = makeStrictPboRenderer();
        r.readPixelsPayload = new Uint8Array([200, 180, 160, 255]);
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const events = [];
        const dl = createDaylight({
            renderer: r, scene: s, plan: {}, manifest: m1, plants: mp,
            onChange: e => events.push(e), clock: ft.clock, timer: ft.timer,
        });
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.deepEqual(mp.writes[0].bytes, [200, 180, 160, 255]);

        // Hold fence unsignaled for the first 3 tries on a new sun
        r.pboReady = false;
        r.readPixelsPayload = new Uint8Array([64, 96, 128, 255]);
        r.createdSyncs = 0;
        dl.update(lookB);
        let steps = 0;
        while (steps < 200) {
            const more = dl.step();
            assert.equal(more, !dl.settled, `R4.1a step #${steps}: step() vs settled`);
            steps++;
            await Promise.resolve();
            if (!more) break;
        }
        assert.ok(steps < 200, 'R4.1a: 3 unsignaled fences pause and settle');
        assert.equal(dl.settled, true);
        assert.equal(r.createdSyncs, 3, `R4.1a: expected 3 initial tries, got ${r.createdSyncs}`);
        assert.equal(mp.writes.length, 1, 'R4.1a: old shade kept during pause');
        assert.equal(dl.stats().crownReadbackFailures, 1);
        assert.equal(dl.stats().crownReadbackFailed, true);
        assert.equal(ft.active.size, 1, 'R4.1a: one retry timer pending');
        assert.deepEqual(ft.scheduled, [2000], 'R4.1a: initial pause is 2 s');

        // Wait 1999 ms: still settled, no work, no retry wake-up yet
        ft.advance(1999);
        assert.equal(dl.settled, true);
        assert.equal(dl.step(), false);
        assert.ok(!events.some(e => e.type === 'retry'), 'R4.1a: no retry wake-up before 2 s');

        // GPU catches up with NOTHING changed in the scene (same crowns, same sun)
        r.pboReady = true;
        ft.advance(1);
        assert.deepEqual(events.at(-1), {type: 'retry'}, 'R4.1a: onChange woken with {type: retry}');
        assert.equal(dl.settled, false, 'R4.1a: settled turns false when wait ends');
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, 2, 'R4.1a: right shade arrived after pause with nothing changed in scene');
        assert.deepEqual(mp.writes[1].bytes, [64, 96, 128, 255]);
        assert.equal(dl.stats().crownReadbackFailed, false);
        assert.equal(dl.stats().crownReadbackFailures, 1);
        assert.equal(ft.active.size, 0);
        dl.dispose();
    }

    // R4.1b: Never recovers -> waits double (2s, 4s, 8s, 16s, 32s, 60s, 60s), settled in between, failure counted once
    {
        const ft = makeFakeTimers();
        const r = makeStrictPboRenderer();
        r.pboReady = false;
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const retryEvents = [];
        const dl = createDaylight({
            renderer: r, scene: s, plan: {}, manifest: m1, plants: mp,
            onChange: e => { if (e.type === 'retry') retryEvents.push(ft.now()); },
            clock: ft.clock, timer: ft.timer,
        });
        dl.update(lookA);
        for (let i = 0; i < 200 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(r.createdSyncs, 3);
        assert.equal(dl.stats().crownReadbackFailures, 1);
        assert.equal(dl.stats().crownReadbackFailed, true);

        const expectedDelays = [2000, 4000, 8000, 16000, 32000, 60000, 60000];
        for (let k = 0; k < expectedDelays.length - 1; k++) {
            const delay = expectedDelays[k];
            assert.equal(ft.active.size, 1, `R4.1b wait #${k}: exactly one timer active`);
            assert.equal(ft.scheduled[k], delay, `R4.1b wait #${k}: expected ${delay} ms, got ${ft.scheduled[k]}`);
            const syncsBefore = r.createdSyncs;
            ft.advance(delay - 1);
            assert.equal(dl.settled, true, `R4.1b wait #${k}: settled just before timer fires`);
            assert.equal(dl.step(), false, `R4.1b wait #${k}: step() does no work while waiting`);
            assert.equal(r.createdSyncs, syncsBefore, `R4.1b wait #${k}: no readback while waiting`);

            ft.advance(1);
            assert.equal(retryEvents.length, k + 1, `R4.1b wait #${k}: onChange retry fired`);
            assert.equal(dl.settled, false, `R4.1b wait #${k}: settled false when wait ends`);
            for (let i = 0; i < 80 && dl.step(); i++) await Promise.resolve();
            assert.equal(dl.settled, true, `R4.1b wait #${k}: settled again after failed retry`);
            assert.equal(r.createdSyncs, syncsBefore + 1, `R4.1b wait #${k}: allowed exactly 1 retry attempt`);
            assert.equal(dl.stats().crownReadbackFailures, 1, `R4.1b wait #${k}: new pause not counted as new failure`);
            assert.equal(dl.stats().crownReadbackFailed, true);
        }
        assert.deepEqual(ft.scheduled, expectedDelays, 'R4.1b: backoff doubles up to 60 s cap');
        dl.dispose();
        assert.equal(ft.active.size, 0);
    }

    // R4.1c: Dispose (and context loss) during a wait clears the timer and nothing fires afterward
    {
        const ft = makeFakeTimers();
        const r = makeStrictPboRenderer();
        r.waitFailed = true;
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const events = [];
        const dl = createDaylight({
            renderer: r, scene: s, plan: {}, manifest: m1, plants: mp,
            onChange: e => events.push(e), clock: ft.clock, timer: ft.timer,
        });
        dl.update(lookA);
        for (let i = 0; i < 80 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(ft.active.size, 1, 'R4.1c: retry timer armed');
        const capturedFn = [...ft.active.values()][0].fn;
        const eventsBeforeDispose = events.length;
        dl.dispose();
        assert.equal(ft.active.size, 0, 'R4.1c: dispose clears pending retry timer');
        ft.advance(10000);
        capturedFn(); // even a late/stale invocation must do nothing after dispose()
        assert.equal(events.length, eventsBeforeDispose, 'R4.1c: nothing fires after dispose()');
    }

    // R4.3: GL error checks on buffer allocation, readPixels, and getBufferSubData copy;
    //       never publish zero shade, unbind PIXEL_PACK_BUFFER in finally, drop failed buffer,
    //       zero getError() calls during readPixels, and bounded getError() on lost context.
    {
        const ft = makeFakeTimers();
        const r = makeStrictPboRenderer();
        r.readPixelsPayload = new Uint8Array([150, 140, 130, 255]);
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1, plants: mp, clock: ft.clock, timer: ft.timer});

        // R4.3a: stale GL error before first buffer allocation is cleared so healthy allocation succeeds
        r.glErrorQueue.push(r.gl.INVALID_OPERATION);
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, 1, 'R4.3a: stale pre-allocation GL error must not fail healthy allocation');
        assert.deepEqual(mp.writes[0].bytes, [150, 140, 130, 255]);
        assert.equal(r.boundPbo(), null, 'R4.3a: PIXEL_PACK_BUFFER unbound');

        // R4.3c: GL error on getBufferSubData (destination left zero, no throw) must NOT publish zero shade
        r.copyError = r.gl.INVALID_OPERATION;
        r.readPixelsPayload = new Uint8Array([90, 80, 70, 255]);
        dl.update(lookB);
        // Step through one failure (try 1) then clear copyError so try 2 succeeds
        const writesBeforeCopyErr = mp.writes.length;
        for (let i = 0; i < 20 && r.getBufferSubDataCalls < 2; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(mp.writes.length, writesBeforeCopyErr, 'R4.3c: copy GL error must NOT publish zero shade');
        assert.equal(r.boundPbo(), null, 'R4.3c: PIXEL_PACK_BUFFER unbound after copy GL error');
        assert.equal(dl.settled, false, 'R4.3c: copy GL error routes to retry');
        r.copyError = 0;
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, writesBeforeCopyErr + 1);
        assert.deepEqual(mp.writes.at(-1).bytes, [90, 80, 70, 255], 'R4.3c: retry publishes right shade');

        // R4.3c2: getBufferSubData throwing must still unbind PIXEL_PACK_BUFFER in finally
        r.copyThrows = true;
        const writesBeforeThrow = mp.writes.length;
        const subCallsBeforeThrow = r.getBufferSubDataCalls;
        dl.update(lookA);
        for (let i = 0; i < 20 && r.getBufferSubDataCalls <= subCallsBeforeThrow; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(r.boundPbo(), null, 'R4.3c2: PIXEL_PACK_BUFFER unbound in finally after throw');
        assert.equal(mp.writes.length, writesBeforeThrow);
        r.copyThrows = false;
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, writesBeforeThrow + 1);

        // R4.3d: GL error from readPixels (on already-allocated PBO) has zero getError() calls during readPixels,
        //        and is caught after getBufferSubData without publishing zero shade
        r.readPixelsError = r.gl.INVALID_OPERATION;
        r.readPixelsPayload = new Uint8Array([75, 85, 95, 255]);
        const writesBeforeRpErr = mp.writes.length;
        const syncsBeforeRp = r.createdSyncs;
        dl.update(lookB);
        // Step until readPixels + fenceSync have run (before crown-read poll)
        let getErrorsBeforeRpStep = 0;
        for (let i = 0; i < 20 && r.createdSyncs === syncsBeforeRp; i++) {
            getErrorsBeforeRpStep = r.getErrorCalls;
            dl.step();
            await Promise.resolve();
        }
        assert.equal(r.createdSyncs, syncsBeforeRp + 1, 'R4.3d: readPixels + fenceSync ran');
        assert.equal(r.getErrorCalls, getErrorsBeforeRpStep, 'R4.3d: zero getError() calls during readPixels frame (no stall)');
        assert.equal(r.boundPbo(), null, 'R4.3d: PIXEL_PACK_BUFFER unbound after readPixels');
        // Finish page raster + crown-read poll: must catch the readPixels error and NOT publish zero shade
        const subCallsBeforeRp = r.getBufferSubDataCalls;
        for (let i = 0; i < 20 && r.getBufferSubDataCalls === subCallsBeforeRp; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(mp.writes.length, writesBeforeRpErr, 'R4.3d: readPixels GL error caught after copy; zero shade NOT published');
        assert.equal(dl.settled, false, 'R4.3d: readPixels GL error triggers retry');
        r.readPixelsError = 0;
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, writesBeforeRpErr + 1);
        assert.deepEqual(mp.writes.at(-1).bytes, [75, 85, 95, 255], 'R4.3d: retry after readPixels error publishes right shade');

        // R4.3b: GL error on buffer allocation (fresh PBO after context restore) drops the buffer and retries
        r.loseContext();
        r.restoreContext();
        r.allocError = r.gl.OUT_OF_MEMORY;
        r.readPixelsPayload = new Uint8Array([111, 122, 133, 255]);
        const writesBeforeAllocErr = mp.writes.length;
        const createdBeforeAlloc = r.createdBuffers;
        const deletedBeforeAlloc = r.deletedBuffers;
        for (let i = 0; i < 30 && r.createdBuffers === createdBeforeAlloc; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(r.createdBuffers, createdBeforeAlloc + 1, 'R4.3b: attempted buffer allocation');
        assert.equal(r.deletedBuffers, deletedBeforeAlloc + 1, 'R4.3b: dropped buffer after failed allocation');
        assert.equal(r.boundPbo(), null, 'R4.3b: PIXEL_PACK_BUFFER unbound after failed allocation');
        assert.equal(mp.writes.length, writesBeforeAllocErr, 'R4.3b: failed allocation did not publish zero shade');
        assert.equal(dl.settled, false, 'R4.3b: failed allocation counts as failed try and retries');
        r.allocError = 0;
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(r.createdBuffers, createdBeforeAlloc + 2, 'R4.3b: retry allocated a fresh buffer');
        assert.equal(mp.writes.length, writesBeforeAllocErr + 1);
        assert.deepEqual(mp.writes.at(-1).bytes, [111, 122, 133, 255]);

        // R4.3e: getError() never returning 0 on a lost context must not hang
        r.loseContext({dispatch: false});
        r.getErrorAlwaysLost = true;
        const callsBeforeLost = r.getErrorCalls;
        dl.update(lookA);
        dl.step();
        assert.ok(r.getErrorCalls - callsBeforeLost <= 32, 'R4.3e: getError() loop is bounded on lost context');
        r.getErrorAlwaysLost = false;
        r.domElement.dispatchEvent(new Event('webglcontextlost'));
        dl.dispose();
    }

    // R3.2: Context loss invalidates PBO and sync without calling GL on dead objects,
    //       recreates PBO after restore, and drops bytes if context is lost mid-readback.
    {
        const r = makeStrictPboRenderer();
        r.readPixelsPayload = new Uint8Array([180, 170, 160, 255]);
        const {s} = makeSchedScene();
        const mp = makeMockPlants([makeCrown(5)]);
        const dl = createDaylight({renderer: r, scene: s, plan: {}, manifest: m1, plants: mp});
        dl.update(lookA);
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(r.createdBuffers, 1);
        assert.deepEqual(mp.writes[0].bytes, [180, 170, 160, 255]);

        // Lose context while PBO is idle (same crown count after restore!)
        r.loseContext();
        assert.deepEqual(r.deadGlCalls, [], 'R3.2a: context loss must not call GL on dead objects');
        r.readPixelsPayload = new Uint8Array([90, 110, 130, 255]);
        r.restoreContext();
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(r.createdBuffers, 2, 'R3.2a: restore must allocate a replacement PBO');
        assert.deepEqual(r.deadGlCalls, [], 'R3.2a: zero GL calls on dead buffers/syncs after restore');
        assert.equal(mp.writes.length, 2);
        assert.deepEqual(mp.writes[1].bytes, [90, 110, 130, 255], 'R3.2a: published fresh bytes, not zero-filled');

        // Context loss mid-flight while a fence is pending in crown-read
        r.pboReady = false;
        dl.update(lookB);
        for (let i = 0; i < 20 && r.createdSyncs < 3; i++) { dl.step(); await Promise.resolve(); }
        dl.step(); // raster page -> crown-read
        dl.step(); // first poll -> TIMEOUT_EXPIRED
        const writesBeforeLoss = mp.writes.length;
        // Lose context before DOM event fires, then step: must drop bytes & not call GL on dead objects
        r.loseContext({dispatch: false});
        dl.step();
        assert.deepEqual(r.deadGlCalls, [], 'R3.2b: poll on lost context must not call GL on dead sync/PBO');
        assert.equal(mp.writes.length, writesBeforeLoss, 'R3.2b: lost-context readback must not publish bytes');
        assert.equal(dl.settled, false, 'R3.2b: lost-context readback must not be recorded as written');
        // Now fire DOM event, restore, and settle cleanly
        r.domElement.dispatchEvent(new Event('webglcontextlost'));
        assert.deepEqual(r.deadGlCalls, [], 'R3.2b: DOM webglcontextlost makes zero dead GL calls');
        r.pboReady = true;
        r.readPixelsPayload = new Uint8Array([77, 88, 99, 255]);
        r.restoreContext();
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(r.createdBuffers, 3, 'R3.2b: allocated fresh PBO after mid-flight loss');
        assert.deepEqual(r.deadGlCalls, []);
        assert.equal(mp.writes.length, writesBeforeLoss + 1);
        assert.deepEqual(mp.writes.at(-1).bytes, [77, 88, 99, 255]);

        // Context loss during synchronous fallback must also drop bytes and not record as written
        r.nullFence = true;
        r.loseOnSyncRead = true;
        const writesBeforeSyncLoss = mp.writes.length;
        dl.update(lookA);
        for (let i = 0; i < 15 && r.syncReadCalls === 0; i++) { dl.step(); await Promise.resolve(); }
        assert.equal(r.syncReadCalls, 1);
        assert.equal(mp.writes.length, writesBeforeSyncLoss, 'R3.2c: sync fallback on lost context drops bytes');
        assert.equal(dl.settled, false, 'R3.2c: sync fallback on lost context not recorded as written');
        r.domElement.dispatchEvent(new Event('webglcontextlost'));
        r.nullFence = false;
        r.loseOnSyncRead = false;
        r.readPixelsPayload = new Uint8Array([55, 66, 77, 255]);
        r.restoreContext();
        for (let i = 0; i < 40 && dl.step(); i++) await Promise.resolve();
        assert.equal(dl.settled, true);
        assert.equal(mp.writes.length, writesBeforeSyncLoss + 1);
        assert.deepEqual(mp.writes.at(-1).bytes, [55, 66, 77, 255]);
        assert.deepEqual(r.deadGlCalls, []);
        dl.dispose();
    }

    // R3.3: sunThreshold: 0 settles on a stable direction whose self-dot rounds below 1,
    //       and default threshold stays accurate just below and just above 0.5 deg.
    {
        let dRound = null;
        for (let k = 1; k < 200; k++) {
            const l = Math.hypot(1, k, 3);
            const v = [1 / l, k / l, 3 / l];
            if (v[0] * v[0] + v[1] * v[1] + v[2] * v[2] < 1) { dRound = v; break; }
        }
        assert.ok(dRound && dRound[0] * dRound[0] + dRound[1] * dRound[1] + dRound[2] * dRound[2] < 1,
            'R3.3 setup: test vector self-dot rounds below 1');
        const r0 = makeSchedRenderer();
        const {s: s0} = makeSchedScene();
        const dl0 = createDaylight({renderer: r0, scene: s0, plan: {}, manifest: m1, sunThreshold: 0});
        const l0 = daylightLook({look: dayLook, sunDirection: dRound});
        dl0.update(l0);
        for (let i = 0; i < 60; i++) {
            dl0.step();
            await Promise.resolve();
        }
        assert.equal(dl0.settled, true, 'R3.3a: sunThreshold: 0 must settle on stable direction');
        assert.equal(dl0.stats().redraws, 1, `R3.3a: expected 1 redraw in 60 steps, got ${dl0.stats().redraws}`);
        assert.equal(dl0.update(daylightLook({look: dayLook, sunDirection: dRound})).sunMoved, false,
            'R3.3a: equal direction counts as not moved');
        assert.equal(dl0.update(daylightLook({look: dayLook, sunDirection: [3 * dRound[0], 3 * dRound[1], 3 * dRound[2]]})).sunMoved, false,
            'R3.3a: same direction with 1-ULP rounding diff counts as not moved');
        // Distinct small move (~1e-5 rad) MUST count as moved at sunThreshold: 0
        const tinyRad = 1e-5;
        const movedSmall = [
            dRound[0] * Math.cos(tinyRad) - dRound[2] * Math.sin(tinyRad),
            dRound[1],
            dRound[0] * Math.sin(tinyRad) + dRound[2] * Math.cos(tinyRad),
        ];
        assert.equal(dl0.update(daylightLook({look: dayLook, sunDirection: movedSmall})).sunMoved, true,
            'R3.3a: distinct small angle moves at sunThreshold: 0');
        for (let i = 0; i < 40 && dl0.step(); i++) await Promise.resolve();
        assert.equal(dl0.settled, true);
        assert.equal(dl0.stats().redraws, 2);
        dl0.dispose();

        // Default threshold (0.5 deg): test just below (0.49 deg) and just above (0.51 deg)
        const rDef = makeSchedRenderer();
        const {s: sDef} = makeSchedScene();
        const dlDef = createDaylight({renderer: rDef, scene: sDef, plan: {}, manifest: m1});
        const baseRad = Math.PI / 4;
        const rotY = deg => {
            const rad = baseRad + deg * Math.PI / 180;
            return [0, Math.sin(rad), Math.cos(rad)];
        };
        dlDef.update(daylightLook({look: dayLook, sunDirection: rotY(0)}));
        for (let i = 0; i < 40 && dlDef.step(); i++) await Promise.resolve();
        assert.equal(dlDef.settled, true);
        assert.equal(dlDef.stats().redraws, 1);

        const below = dlDef.update(daylightLook({look: dayLook, sunDirection: rotY(0.49)}));
        assert.equal(below.sunMoved, false, 'R3.3b: 0.49 deg is below default 0.5 deg threshold');
        assert.equal(dlDef.settled, true);
        assert.equal(dlDef.step(), false);
        assert.equal(dlDef.stats().redraws, 1);

        const above = dlDef.update(daylightLook({look: dayLook, sunDirection: rotY(0.51)}));
        assert.equal(above.sunMoved, true, 'R3.3b: 0.51 deg is above default 0.5 deg threshold');
        assert.equal(dlDef.settled, false);
        for (let i = 0; i < 40 && dlDef.step(); i++) await Promise.resolve();
        assert.equal(dlDef.settled, true);
        assert.equal(dlDef.stats().redraws, 2);
        dlDef.dispose();
    }

    // Randomised scheduler invariant check across 250 fixed seeds (extended with null fences, failed waits,
    // GL errors, retry pause, late recovery, and context loss/restore)
    {
        const t0 = performance.now();
        const looks = [lookA, lookB, dlNight];
        for (let seed = 1; seed <= 250; seed++) {
            let state = seed >>> 0;
            const rand = () => {
                state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
                return state / 4294967296;
            };
            const pick = n => Math.floor(rand() * n);

            const ft = makeFakeTimers();
            const r = makeStrictPboRenderer();
            r.pboReady = false;
            const {s, yard, placement} = makeSchedScene();
            let casterX = 5;
            let activePlants = makeMockPlants([makeCrown(5)]);
            let activeLook = lookA;
            let pendingWarmResolve = null;
            let lastCrownWrite = null;
            let redrawAtLastWrite = -1;
            let isLost = false;
            let retryWakeups = 0;
            const wrapMock = arr => {
                const mp = makeMockPlants(arr);
                const origSet = mp.setCrownSun.bind(mp);
                mp.setCrownSun = bytes => {
                    origSet(bytes);
                    lastCrownWrite = {plants: mp, rev: mp.revision, centers: mp.crowns().map(c => c.center)};
                    redrawAtLastWrite = dl.stats().redraws;
                };
                return mp;
            };
            activePlants = wrapMock([makeCrown(5)]);
            const dl = createDaylight({
                renderer: r, scene: s, plan: {}, manifest: m1, plants: activePlants,
                clock: ft.clock, timer: ft.timer,
                onChange: e => { if (e.type === 'retry') retryWakeups++; },
            });
            dl.update(activeLook);

            const ops = 12 + pick(14);
            for (let op = 0; op < ops; op++) {
                const action = pick(16);
                if (action === 0) {
                    // update: same sun, new sun, or sun down
                    const mode = pick(3);
                    activeLook = mode === 0 ? activeLook : looks[pick(looks.length)];
                    dl.update(activeLook);
                } else if (action === 1 || action === 2) {
                    const still = rand() > 0.2;
                    const more = dl.step({still});
                    assert.equal(more, !dl.settled, `seed ${seed} op ${op}: step(${still})=${more} disagreed with settled=${dl.settled}`);
                    await Promise.resolve();
                } else if (action === 3) {
                    dl.refreshPlants();
                } else if (action === 4) {
                    // setPlants: new, same, or null
                    const which = pick(3);
                    if (which === 0) activePlants = wrapMock([makeCrown(2 + pick(15))]);
                    else if (which === 2) activePlants = null;
                    dl.setPlants(activePlants);
                } else if (action === 5 && activePlants) {
                    // crown list grown, shrunk, replaced, or emptied
                    const cur = activePlants.crowns();
                    const mode = pick(4);
                    if (mode === 0) activePlants.replace([...cur, makeCrown(3 + pick(20))]);
                    else if (mode === 1) activePlants.replace(cur.slice(0, Math.max(0, cur.length - 1)));
                    else if (mode === 2) activePlants.replace(cur.map(() => makeCrown(1 + pick(20))));
                    else activePlants.replace([]);
                } else if (action === 6) {
                    // move caster (with optional late warm-up)
                    casterX = 2 + pick(20);
                    placement.matrix.makeTranslation(casterX, 1, 0);
                    if (rand() < 0.4 && !pendingWarmResolve) {
                        r.deferredCompile = new Promise(res => { pendingWarmResolve = res; });
                    }
                    if (rand() < 0.5) dl.refreshPlants();
                    else yard.userData.plantCardsVersion = (yard.userData.plantCardsVersion || 0) + 1;
                } else if (action === 7 && pendingWarmResolve) {
                    // late warm-up finishes
                    const res = pendingWarmResolve;
                    pendingWarmResolve = null;
                    r.deferredCompile = null;
                    res();
                    await Promise.resolve();
                    await Promise.resolve();
                } else if (action === 8) {
                    // Toggle null fence / null buffer / sync fallback fault / GL copy error
                    r.nullFence = rand() < 0.35;
                    r.nullBuffer = rand() < 0.2;
                    r.syncReadThrows = rand() < 0.25;
                    r.copyError = rand() < 0.25 ? r.gl.INVALID_OPERATION : 0;
                } else if (action === 9) {
                    // Toggle PBO readiness or WAIT_FAILED
                    r.waitFailed = rand() < 0.35;
                    r.pboReady = rand() < 0.6;
                } else if (action === 10) {
                    // Context loss or restore
                    if (!isLost) {
                        isLost = true;
                        r.loseContext();
                    } else {
                        isLost = false;
                        r.restoreContext();
                    }
                } else if (action === 11) {
                    // Advance fake clock to exercise retry pause timers mid-sequence
                    ft.advance(rand() < 0.5 ? 1000 : 2500);
                } else {
                    const more = dl.step({still: true});
                    assert.equal(more, !dl.settled, `seed ${seed} op ${op}: step disagreed with settled`);
                    await Promise.resolve();
                }
            }
            if (isLost) {
                isLost = false;
                r.restoreContext();
            }
            if (pendingWarmResolve) {
                const res = pendingWarmResolve;
                pendingWarmResolve = null;
                r.deferredCompile = null;
                res();
                await Promise.resolve();
                await Promise.resolve();
            }
            // Exercise retry pause and late recovery on every 5th seed
            const pauseSeed = (seed % 5 === 0);
            const lateRecover = (seed % 10 === 0);
            if (pauseSeed) {
                r.nullFence = false;
                r.nullBuffer = false;
                r.syncReadThrows = false;
                r.copyError = 0;
                r.waitFailed = true;
                r.pboReady = true;
            } else {
                r.nullFence = false;
                r.nullBuffer = false;
                r.syncReadThrows = false;
                r.copyError = 0;
                r.waitFailed = false;
                r.pboReady = true;
            }
            const drain = async (label) => {
                let steps = 0;
                while (steps < 120) {
                    const more = dl.step({still: true});
                    assert.equal(more, !dl.settled, `seed ${seed} ${label} #${steps}: step()=${more} disagreed with settled=${dl.settled}`);
                    steps++;
                    await Promise.resolve();
                    if (!more) break;
                }
                assert.ok(steps < 120, `seed ${seed} ${label}: failed to settle within 120 steps`);
                assert.equal(dl.settled, true, `seed ${seed} ${label}: settled at end`);
            };
            await drain('drain1');
            const sunUp = Boolean(activeLook.sun?.direction && activeLook.sun.direction[1] > 0 && activeLook.sun.rgb.some(v => v > 0));
            const curCrowns = activePlants?.crowns?.() || [];
            if (pauseSeed && sunUp && curCrowns.length && dl.stats().crownReadbackFailed) {
                assert.equal(ft.active.size, 1, `seed ${seed}: paused seed has one retry timer`);
                const wakesBefore = retryWakeups;
                if (lateRecover) {
                    // Late recovery with nothing changed in the scene
                    r.waitFailed = false;
                    ft.advance(60000);
                    assert.equal(retryWakeups, wakesBefore + 1, `seed ${seed}: late recovery woke via retry`);
                    assert.equal(dl.settled, false, `seed ${seed}: late recovery unsettled on timer`);
                    await drain('recover');
                    assert.equal(dl.stats().crownReadbackFailed, false, `seed ${seed}: late recovery cleared failed flag`);
                } else {
                    // Still failing: one wake-up, one retry attempt, returns to paused with longer wait
                    ft.advance(60000);
                    assert.equal(retryWakeups, wakesBefore + 1, `seed ${seed}: persistent pause woke via retry`);
                    assert.equal(dl.settled, false);
                    await drain('re-pause');
                    assert.equal(dl.stats().crownReadbackFailed, true);
                    assert.equal(ft.active.size, 1);
                }
            }
            assert.deepEqual(r.deadGlCalls, [], `seed ${seed}: zero GL calls on dead objects`);
            assert.equal(r.boundPbo(), null, `seed ${seed}: PIXEL_PACK_BUFFER left unbound`);
            if (sunUp) {
                assert.equal(r.lastShadowCasterX, casterX, `seed ${seed}: last sun redraw used current caster (${r.lastShadowCasterX} vs ${casterX})`);
                if (curCrowns.length && (!pauseSeed || lateRecover)) {
                    assert.ok(lastCrownWrite, `seed ${seed}: non-empty crowns must have been written`);
                    assert.equal(lastCrownWrite.plants, activePlants, `seed ${seed}: last write belongs to current plants`);
                    assert.equal(lastCrownWrite.rev, activePlants.revision, `seed ${seed}: last write matches current crown revision`);
                    assert.deepEqual(lastCrownWrite.centers, curCrowns.map(c => c.center), `seed ${seed}: last write matches current crown centers`);
                    assert.ok(redrawAtLastWrite >= dl.stats().redraws - 1, `seed ${seed}: crown sample was not stale`);
                }
            }
            dl.dispose();
            assert.equal(ft.active.size, 0, `seed ${seed}: dispose cleared all timers`);
        }
        const elapsed = performance.now() - t0;
        assert.ok(elapsed < 5000, `randomised scheduler test took ${elapsed.toFixed(0)} ms (> 5000 ms)`);
    }
}

console.log('Node daylight scheduler & contract checks passed');
"""

GPU_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<script type="importmap">
{
  "imports": {
    "three": "/vendor/three-r187/three.module.js",
    "three/addons/": "/vendor/three-r187/addons/",
    "@dgreenheck/ez-tree": "/vendor/ez-tree/ez-tree.es.js"
  }
}
</script>
</head><body><canvas id="c" width="256" height="256"></canvas>
<script type="module">
import * as THREE from 'three';
import {createDaylight, daylightLook} from '/twin/baked/daylight.js';
import {createLightSum} from '/twin/baked/sum.js';
import {handCardGeometry} from '/twin/hand_plant_scene.js';
import {buildYard} from '/twin/twin_yard.js';
import {installSeasons, seasonState} from '/twin/sky/seasons.js';
import {modelCopies, placePoints} from '/twin/baked/model_points.js';
import {packPoints, compressPoints} from '/twin/baked/point_map.js';
import {readPoints} from '/twin/baked/point_reader.js';
""" + FIXTURES + r"""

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
                const spec = valuesByLayer[layer] ?? 0;
                for (const tile of tiles) {
                    const x0 = (slot % 32) * 64, y0 = Math.floor(slot / 32) * 64;
                    for (let y = 0; y < 64; y++) {
                        let off = ((y0 + y) * 2048 + x0) * 4;
                        for (let x = 0; x < 64; x++, off += 4) {
                            const rgb = typeof spec === 'function' ? spec(tile, x, y) : [spec, spec, spec];
                            pixels[off] = rgb[0];
                            pixels[off + 1] = rgb[1];
                            pixels[off + 2] = rgb[2];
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
    // Shader compiling takes real time on a busy machine, so turns alone do not mean stuck.
    const deadline = performance.now() + 20000;
    for (let i = 0; i < 100 || performance.now() < deadline; i++) {
        const more = dl.step({still: true});
        await new Promise(r => setTimeout(r, 0));
        if (!more && dl.settled) return;
    }
    throw new Error('Daylight did not settle');
}

async function drainSum(sum, clockRef) {
    // Shader compiling takes real time on a busy machine, so turns alone do not mean stuck.
    const deadline = performance.now() + 20000;
    for (let i = 0; i < 100 || performance.now() < deadline; i++) {
        clockRef.now += 1000;
        const more = sum.step({still: true});
        await new Promise(r => setTimeout(r, 0));
        if (!more && sum.settled) return;
    }
    throw new Error('Sum did not settle');
}

async function multiTileLampEdits(renderer) {
    const page = 128, pages = 3;
    const reader = makeReader(renderer, page);
    const tiles = Array.from({length: pages * 4}, (_, tile) => tile);
    const levels = {a: tile => 60 + (tile * 37) % 190, b: tile => 40 + (tile * 53) % 200};
    const manifest = {page, pages, vertexPages: 0, models: [], layers: Object.keys(levels).map(id =>
        ({id, kind: 'lamp', lamp: id, scale: 1, tiles, columns: 1}))};
    const store = makeConstantStore(Object.fromEntries(Object.entries(levels)
        .map(([id, level]) => [id, tile => Array(3).fill(level(tile))])));
    const scene = new THREE.Scene();
    const geometry = new THREE.BoxGeometry();
    const material = new THREE.MeshBasicMaterial();
    scene.add(new THREE.Mesh(geometry, material));
    const camera = new THREE.PerspectiveCamera();
    camera.position.z = 3;
    for (const ordinaryRenders of [0, 1, 2]) {
        let now = 0;
        const sum = createLightSum({renderer, manifest, store, clock: () => now});
        async function step() {
            sum.step({still: true});
            for (let i = 0; i < ordinaryRenders; i++) renderer.render(scene, camera);
            await new Promise(resolve => setTimeout(resolve, 0));
        }
        function checkTiles(stage, gain) {
            for (let p = 0; p < pages; p++) {
                const rgba = reader.read(sum.texture, p);
                for (let t = 0; t < 4; t++) {
                    const tile = p * 4 + t;
                    const x = (t % 2) * 64 + 32, y = (t >> 1) * 64 + 32;
                    const expected = gain * (levels.a(tile) / 255) ** 2 + (levels.b(tile) / 255) ** 2;
                    const actual = rgba[(y * page + x) * 4];
                    if (!(Math.abs(actual - expected) <= .04 * expected + .01)) {
                        throw new Error(`${ordinaryRenders} ordinary renders, ${stage}, tile ${tile}: ${actual} vs ${expected}`);
                    }
                }
            }
        }
        sum.setLamp('a', [1, 1, 1]);
        sum.setLamp('b', [1, 1, 1]);
        for (let i = 0; i < 60 && !sum.settled; i++) { now += 1000; await step(); }
        if (!sum.settled) throw new Error('initial lamp build did not settle');
        checkTiles('initial', 1);
        sum.setLamp('a', [.3, .3, .3]);
        for (let i = 0; i < 60 && !sum.stats().quickBatches; i++) await step();
        if (sum.stats().quickTiles !== tiles.length) throw new Error('quick pass missed tiles');
        checkTiles('quick', .3);
        now += 2000;
        for (let i = 0; i < 60 && !sum.settled; i++) await step();
        if (!sum.settled || sum.stats().exactTiles !== 2 * tiles.length) throw new Error('exact pass missed tiles');
        checkTiles('exact', .3);
        sum.dispose();
    }
    geometry.dispose();
    material.dispose();
    reader.dispose();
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
    // =========================================================================
    const boxScene = new THREE.Scene();
    const solidMat = new THREE.MeshStandardMaterial({color: 0xcccccc, side: THREE.FrontSide});
    const u0 = 4 / 64, u1 = 60 / 64;
    const floorGeo = makePlane(4, 4, u0, u0, u1, u1, 0);
    floorGeo.rotateX(-Math.PI / 2);
    const floorMesh = new THREE.Mesh(floorGeo, solidMat);
    boxScene.add(floorMesh);

    const addWall = (w, h, d, x, y, z) => {
        const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), solidMat);
        m.position.set(x, y, z);
        boxScene.add(m);
        return m;
    };
    addWall(4.4, 3.0, 0.2, 0, 1.5, -2.1);
    addWall(0.2, 3.0, 4.4, -2.1, 1.5, 0);
    addWall(0.2, 3.0, 4.4, 2.1, 1.5, 0);
    addWall(4.4, 0.8, 0.04, 0, 0.4, 2.0);
    addWall(4.4, 1.0, 0.04, 0, 2.5, 2.0);
    addWall(1.6, 1.2, 0.04, -1.4, 1.4, 2.0);
    addWall(1.6, 1.2, 0.04, 1.4, 1.4, 2.0);
    const glass = new THREE.Mesh(new THREE.BoxGeometry(1.2, 1.2, 0.02),
        new THREE.MeshStandardMaterial({name: 'glass', transparent: true, opacity: 0.25}));
    glass.position.set(0, 1.4, 2.0);
    boxScene.add(glass);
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
    results.boxRoom = {insideCount, insideBad, outsideCount, outsideBad, maxHiddenDiff, stats: withRoof.stats};

    // =========================================================================
    // TEST B: Baked fill palettes, share=0 & share=1,
    //         older manifest without fill layer (no fill, no error), night zero-work/zero-draw.
    // Invented fill layer encodes weights (1,0,0) in x<20, (0,1,0) in 20<=x<40, (0,0,1) in x>=40.
    // =========================================================================
    const fillScene = new THREE.Scene();
    const fFloor = makePlane(2, 2, 0.05, 0.05, 0.30, 0.30, 0); fFloor.rotateX(-Math.PI / 2);
    fillScene.add(new THREE.Mesh(fFloor, solidMat));

    const manifestB = {page, pages: 2, vertexPages: 0, models: [], layers: [
        {id: 'sky', kind: 'sky', scale: 0.5, tiles: [0], columns: 1},
        {id: 'fill', kind: 'fill', scale: 1.0, tiles: [0], columns: 1},
        {id: 'lamp', kind: 'lamp', lamp: 'lamp', scale: 0.4, tiles: [1], columns: 1},
    ]};
    const storeB = makeConstantStore({
        sky: 255,
        lamp: 255,
        fill: (_tile, x) => x < 20 ? [255, 0, 0] : x < 40 ? [0, 255, 0] : [0, 0, 255],
    });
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
        await drainSum(sumB, clockB);
        const p0 = reader.read(sumB.texture, 0);
        const p1 = reader.read(sumB.texture, 1);
        const sample = (buf, px, py) => [buf[(py * 64 + px) * 4], buf[(py * 64 + px) * 4 + 1], buf[(py * 64 + px) * 4 + 2]];
        return {
            up: sample(p0, 10, 10),
            side: sample(p0, 30, 10),
            down: sample(p0, 50, 10),
            lampOnly: sample(p1, 10, 10),
        };
    }

    const s0 = await evalShare(0);
    const s1 = await evalShare(1);
    const nightRes = await evalShare(0.5, {sun: 0, sunClear: 0, sunColor: [1,1,1], ambient: 0, environment: 0, skyFill: [0,0,0], groundFill: [0,0,0]});
    const dlBStats = dlB.stats();

    // Older manifest without a fill layer: no fill, no error
    const manifestNoFill = {page, pages: 1, vertexPages: 0, models: [], layers: [
        {id: 'sky', kind: 'sky', scale: 0.5, tiles: [0], columns: 1},
    ]};
    const clockNF = {now: 0};
    const sumNF = createLightSum({renderer, manifest: manifestNoFill, store: makeConstantStore({sky: 255}), direct: dlB.direct, clock: () => clockNF.now});
    daylightLook({look: testLook, sunDirection: [0, 1, 0], share: 1}).apply(sumNF, dlB);
    await drainSum(sumNF, clockNF);
    const pNF = reader.read(sumNF.texture, 0);
    const noFillPx = [pNF[(10 * 64 + 10) * 4], pNF[(10 * 64 + 10) * 4 + 1], pNF[(10 * 64 + 10) * 4 + 2]];
    sumNF.dispose();

    results.fillCheck = {
        s0Up: s0.up,
        s1Up: s1.up,
        s1Side: s1.side,
        s1Down: s1.down,
        lampOnlyS0: s0.lampOnly, lampOnlyS1: s1.lampOnly, lampOnlyNight: nightRes.lampOnly,
        nightUp: nightRes.up,
        noFillPx,
        noSunRedraws: dlBStats.redraws,
        noSunDirectDraws: dlBStats.directDraws,
    };
    sumB.dispose();
    dlB.dispose();

    // Exercise both matrices and independent tile coverage on the WebGL sum.
    const splitManifest = {page, pages: 3, vertexPages: 0, models: [], layers: [
        {id: 'fill', kind: 'fill', scale: 1, tiles: [0, 1], columns: 2},
        {id: 'fill-env', kind: 'fill-env', scale: 1, tiles: [0, 2], columns: 2},
    ]};
    const splitClock = {now: 0};
    const splitStore = makeConstantStore({fill: () => [255, 0, 0], 'fill-env': () => [0, 0, 255]});
    const splitSum = createLightSum({renderer, manifest: splitManifest, store: splitStore, clock: () => splitClock.now});
    const hemi = {up: [.5, 0, 0], side: [1, 1, 1], down: [1, 1, 1]};
    const env = {up: [1, 1, 1], side: [1, 1, 1], down: [0, .25, 0]};
    async function splitPixels(palettes) {
        splitSum.setFill(palettes);
        await drainSum(splitSum, splitClock);
        return [0, 1, 2].map(tile => Array.from(reader.read(splitSum.texture, tile).slice(0, 3)));
    }
    results.splitFill = [
        await splitPixels({hemi, env}),
        await splitPixels({hemi, env: {...env, down: [0, 0, .75]}}),
        await splitPixels(null),
    ];
    splitSum.dispose();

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
        {id: 'away-card', kind: 'chair'},
    ]}};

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

    const gSun = new THREE.PlaneGeometry(0.5, 0.5); gSun.rotateX(-Math.PI / 2);
    makeModelMesh('sun-box', gSun, [0, 0.5, 0]);
    const gShade = new THREE.PlaneGeometry(0.5, 0.5); gShade.rotateX(-Math.PI / 2);
    makeModelMesh('shade-box', gShade, [5, 0.5, 0]);
    const gMirror = new THREE.PlaneGeometry(0.5, 0.5); gMirror.rotateY(Math.PI / 2);
    makeModelMesh('mirror-card', gMirror, [-4, 0.5, 0], [-1, 1, 1]);
    const gAway = new THREE.PlaneGeometry(.5, .5);
    gAway.rotateY(3 * Math.PI / 4);
    makeModelMesh('away-card', gAway, [9, .5, 0]);
    const gFront = new THREE.PlaneGeometry(0.5, 0.5); gFront.rotateY(Math.PI / 2);
    const gBack = new THREE.PlaneGeometry(0.5, 0.5); gBack.rotateY(-Math.PI / 2);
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

    const sunDirC = [-Math.SQRT1_2, Math.SQRT1_2, 0];
    const dlC = createDaylight({renderer, scene: modelScene, plan: planC, manifest: manifestC, points: pointsC, shadowSize: 1024, share: 0});
    dlC.update(daylightLook({look: sunOnlyLook, sunDirection: sunDirC, share: 0}));
    await drainDaylight(dlC);
    const clockC = {now: 0};
    const sumC = createLightSum({renderer, manifest: manifestC, store: makeConstantStore({}), direct: dlC.direct, clock: () => clockC.now});
    await drainSum(sumC, clockC);
    const vp = reader.read(sumC.texture, 1);

    const readModel = (id, pixels = vp) => {
        const rec = manifestC.models.find(m => m.id === id);
        const vals = [];
        for (let p = rec.first; p < rec.first + rec.count; p++) {
            const x = p % page, y = Math.floor(p / page);
            vals.push(pixels[(y * page + x) * 4]);
        }
        return vals;
    };
    const sunVals = readModel('furniture:sun-box');
    const shadeVals = readModel('furniture:shade-box');
    const mirrorVals = readModel('furniture:mirror-card');
    const skinVals = readModel('furniture:back-skin');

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
    dlC.update(daylightLook({look: sunOnlyLook, sunDirection: [.6, .2, -Math.sqrt(.6)], share: 0}));
    await drainDaylight(dlC);
    sumC.touchDirect();
    await drainSum(sumC, clockC);
    const awayVals = readModel('furniture:away-card', reader.read(sumC.texture, 1));
    results.models = {sunVals, shadeVals, mirrorVals, mirrorAway, skinVals, awayVals};
    sumC.dispose();
    dlC.dispose();

    // =========================================================================
    // TEST D: Alpha-tested foliage casts through its alpha; lamp switch by day
    // causes zero sun redraws on real WebGL2
    // =========================================================================
    const foliageScene = new THREE.Scene();
    const fGround = makePlane(4, 4, 0.05, 0.05, 0.95, 0.95, 0);
    fGround.rotateX(-Math.PI / 2);
    foliageScene.add(new THREE.Mesh(fGround, solidMat));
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

    // =========================================================================
    // TEST E: Thin triangles & conservative points + chart boundary isolation + R8 dilation
    // All shapes on one 64x64 page, open to straight-overhead sun (0, 1, 0) so lit = 1.0:
    //  1) Strip 0.05 texel wide, 30 long along u: u in [4, 34], v in [2.0, 2.05] (misses v=2.5!)
    //  2) Strip 0.05 texel wide, 30 long along v: u in [58.0, 58.05], v in [4, 34] (misses u=58.5!)
    //  3) Strip 0.05 texel wide, 30 long diagonal: from (6, 10) to (27.21, 31.21)
    //  4) Sub-texel triangle < 1 texel both ways: (44.05, 8.05)-(44.35, 8.05)-(44.05, 8.35) (misses 44.5, 8.5!)
    //  5) Big lit chart [10..25] x [44..59] (facing +Y, lit = 1.0) with a dark backfacing strip (-Y, lit = 0.0)
    //     2 texels away at u in [27.0, 27.05], v in [44..59] (pixel column 27, 2-texel gap 25..26).
    //     Must not change ANY texel of the big lit chart (10..24) or its 1-texel gutter (25)!
    // =========================================================================
    function makeChartQuad(uv0, uv1, uv2, uv3, wx0, wy, wz0, wx1, wz1, normalY = 1) {
        const pos = new Float32Array([
            wx0, wy, wz0,  wx1, wy, wz0,  wx1, wy, wz1,
            wx0, wy, wz0,  wx1, wy, wz1,  wx0, wy, wz1,
        ]);
        const nor = new Float32Array([
            0, normalY, 0,  0, normalY, 0,  0, normalY, 0,
            0, normalY, 0,  0, normalY, 0,  0, normalY, 0,
        ]);
        const uvs = new Float32Array([
            uv0[0]/page, uv0[1]/page,  uv1[0]/page, uv1[1]/page,  uv2[0]/page, uv2[1]/page,
            uv0[0]/page, uv0[1]/page,  uv2[0]/page, uv2[1]/page,  uv3[0]/page, uv3[1]/page,
        ]);
        const geo = new THREE.BufferGeometry();
        geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        geo.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
        geo.setAttribute('uv3', new THREE.BufferAttribute(uvs, 2));
        geo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute([0, 0, 0, 0, 0, 0], 1));
        return geo;
    }

    const thinScene = new THREE.Scene();
    const unlitMat = new THREE.MeshStandardMaterial({color: 0xffffff});
    // Place shapes at separate world X/Z so none shadows another
    // 1) U-strip: 30 texels along u, 0.05 along v
    thinScene.add(new THREE.Mesh(makeChartQuad([4, 2.0], [34, 2.0], [34, 2.05], [4, 2.05], 0, 0, 0, 3, 0.1), unlitMat));
    // 2) V-strip: 0.05 along u, 30 along v
    thinScene.add(new THREE.Mesh(makeChartQuad([58.0, 4], [58.05, 4], [58.05, 34], [58.0, 34], 5, 0, 0, 5.1, 3), unlitMat));
    // 3) Diagonal strip: 30 texels long at 45 deg, 0.05 texels wide
    const dLen = 30 * Math.SQRT1_2;
    const dOff = 0.05 * Math.SQRT1_2;
    const dx0 = 6, dy0 = 10, dx1 = dx0 + dLen, dy1 = dy0 + dLen;
    thinScene.add(new THREE.Mesh(makeChartQuad(
        [dx0, dy0], [dx1, dy1], [dx1 - dOff, dy1 + dOff], [dx0 - dOff, dy0 + dOff],
        10, 0, 0, 13, 3
    ), unlitMat));
    // 4) Sub-texel triangle (< 1 texel in both u and v, misses centre 44.5, 8.5)
    {
        const geo = new THREE.BufferGeometry();
        geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array([16,0,0, 16.2,0,0, 16,0,0.2]), 3));
        geo.setAttribute('normal', new THREE.BufferAttribute(new Float32Array([0,1,0, 0,1,0, 0,1,0]), 3));
        geo.setAttribute('uv3', new THREE.BufferAttribute(new Float32Array([44.05/page, 8.05/page, 44.35/page, 8.05/page, 44.05/page, 8.35/page]), 2));
        geo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute([0, 0, 0], 1));
        thinScene.add(new THREE.Mesh(geo, unlitMat));
    }
    // 5) Big lit chart [10..25] x [44..59] (+Y normal, lit = 1.0) + dark strip (-Y normal, lit = 0.0) 2 texels away at u=[27.0, 27.05]
    thinScene.add(new THREE.Mesh(makeChartQuad([10, 44], [25, 44], [25, 59], [10, 59], 20, 0, 0, 23, 3, 1), unlitMat));
    thinScene.add(new THREE.Mesh(makeChartQuad([27.0, 44], [27.05, 44], [27.05, 59], [27.0, 59], 25, 0, 0, 25.1, 3, -1), unlitMat));
    // Also place a thin dark strip directly ON TOP of a covered texel of the big chart (u=[15.0, 15.05], v=[48, 52])
    // to verify real covered triangles drawn AFTER points still win on covered texels!
    thinScene.add(new THREE.Mesh(makeChartQuad([15.0, 48], [15.05, 48], [15.05, 52], [15.0, 52], 26, 0, 0, 26.1, 1, -1), unlitMat));

    const manifestE = {page, pages: 1, vertexPages: 0, models: [], layers: []};
    const dlE = createDaylight({renderer, scene: thinScene, plan: {}, manifest: manifestE, shadowSize: 512, share: 0});
    dlE.update(daylightLook({look: sunOnlyLook, sunDirection: [0, 1, 0], share: 0}));
    await drainDaylight(dlE);
    const clockE = {now: 0};
    const sumE = createLightSum({renderer, manifest: manifestE, store: makeConstantStore({}), direct: dlE.direct, clock: () => clockE.now});
    await drainSum(sumE, clockE);
    const pxE = reader.read(sumE.texture, 0);
    const rAt = (x, y) => pxE[(y * page + x) * 4];

    let uMin = Infinity, vMin = Infinity, diagMin = Infinity;
    for (let x = 4; x < 34; x++) uMin = Math.min(uMin, rAt(x, 2));
    for (let y = 4; y < 34; y++) vMin = Math.min(vMin, rAt(58, y));
    // Every step along the diagonal (6+k, 10+k) for k=0..20 must be lit
    for (let k = 0; k <= 20; k++) diagMin = Math.min(diagMin, rAt(6 + k, 10 + k));
    const diagOffCorner1 = rAt(6, 30);
    const diagOffCorner2 = rAt(26, 10);
    const subTexelVal = rAt(44, 8);

    // Big lit chart [10..24] x [44..58] and its 1-texel right gutter (x=25) and 2-texel left gutter (x=8, x=9)
    let bigMin = Infinity, gutterRight1Min = Infinity, darkStripMax = -Infinity;
    for (let y = 44; y < 59; y++) {
        for (let x = 10; x < 25; x++) bigMin = Math.min(bigMin, rAt(x, y));
        gutterRight1Min = Math.min(gutterRight1Min, rAt(25, y));
        darkStripMax = Math.max(darkStripMax, rAt(27, y));
    }
    const gutterLeft1 = rAt(9, 51);
    const gutterLeft2 = rAt(8, 51);
    const outsideGutter = rAt(5, 51);

    results.thinSurfaces = {
        uMin, vMin, diagMin, diagOffCorner1, diagOffCorner2, subTexelVal,
        bigMin, gutterRight1Min, darkStripMax,
        gutterLeft1, gutterLeft2, outsideGutter,
        conservativePoints: dlE.stats().conservativePoints,
        shadowDepthOnly: dlE.stats().shadowDepthOnly,
    };
    sumE.dispose();
    dlE.dispose();

    // =========================================================================
    // TEST F: Oversized 300 m lot automatically falls back to Float32 positions
    //         while 180 m lot uses Int16 positions (< 2 mm error)
    // =========================================================================
    const makeLotScene = span => {
        const s = new THREE.Scene();
        const g = makePlane(span, span, 0.1, 0.1, 0.9, 0.9, 0);
        g.rotateX(-Math.PI / 2);
        s.add(new THREE.Mesh(g, unlitMat));
        return s;
    };
    const dl180 = createDaylight({renderer, scene: makeLotScene(180), plan: {}, manifest: manifestE, shadowSize: 256, share: 0});
    dl180.update(daylightLook({look: sunOnlyLook, sunDirection: [0, 1, 0], share: 0}));
    await drainDaylight(dl180);
    const dl300 = createDaylight({renderer, scene: makeLotScene(300), plan: {}, manifest: manifestE, shadowSize: 256, share: 0});
    dl300.update(daylightLook({look: sunOnlyLook, sunDirection: [0, 1, 0], share: 0}));
    await drainDaylight(dl300);
    results.lotPacking = {
        bytes180: dl180.stats().graphicsBytes.receiverBuffers,
        bytes300: dl300.stats().graphicsBytes.receiverBuffers,
    };
    dl180.dispose();
    dl300.dispose();

    const mixedFixture = await mixedLot();
    const mixedClock = {now: 0};
    let mixedSum;
    const mixed = createDaylight({renderer, ...mixedFixture, shadowSize: 512, onChange(event) {
        if (event.tiles) mixedSum.touchDirect(event.tiles);
    }});
    mixedSum = createLightSum({renderer, manifest: mixedFixture.manifest, store: makeConstantStore({}),
        direct: mixed.direct, clock: () => mixedClock.now});
    const noon = daylightLook({look: sunOnlyLook, sunDirection: [0, 1, 0]});
    noon.apply(mixedSum, mixed);
    await drainDaylight(mixed);
    await drainSum(mixedSum, mixedClock);
    const readMixed = () => {
        const surface = reader.read(mixedSum.texture, 0);
        const vertex = reader.read(mixedSum.texture, 1);
        return {
            yard: surface[(32 * page + 52) * 4],
            gutter: [35, 36].map(x => surface[(44 * page + x) * 4]),
            models: mixedFixture.manifest.models.map(({first}) => vertex[first * 4]),
        };
    };
    const beforeSunset = readMixed();
    daylightLook({look: sunOnlyLook, sunDirection: [.5, 1, .5]}).apply(mixedSum, mixed);
    mixed.step();
    mixed.step(); // House pass is written and the mixed surface page is still raw.
    daylightLook({look: {sun: 0}}).apply(mixedSum, mixed);
    await drainDaylight(mixed);
    await drainSum(mixedSum, mixedClock);
    const afterSunset = readMixed();
    const passesAtNight = mixed.stats().shadowPasses;
    const redrawsAtNight = mixed.stats().redraws;
    noon.apply(mixedSum, mixed);
    await drainDaylight(mixed);
    await drainSum(mixedSum, mixedClock);
    results.mixed = {beforeSunset, afterSunset, sunrise: readMixed(), passesAtNight, redrawsAtNight,
        twoPass: mixed.stats().twoPass};
    mixedSum.dispose();
    mixed.dispose();

    const thinManifest = {page, pages: 2, vertexPages: 0, models: [], layers: []};
    const thin = createDaylight({renderer, scene: thinTriangles(), manifest: thinManifest, shadowSize: 256});
    noon.apply(null, thin);
    await drainDaylight(thin);
    const thinClock = {now: 0};
    const thinSum = createLightSum({renderer, manifest: thinManifest, store: makeConstantStore({}),
        direct: thin.direct, clock: () => thinClock.now});
    await drainSum(thinSum, thinClock);
    results.thinSamples = [0, 1].map(layer => {
        const pixels = reader.read(thinSum.texture, layer);
        return Math.max(...Array.from({length: 8}, (_, y) =>
            Math.max(...Array.from({length: 8}, (_, x) => pixels[(y * page + x) * 4]))));
    });
    thinSum.dispose();
    thin.dispose();

    // =========================================================================
    // TEST G: Real geometry plant casters in Baked tier:
    //  1) Plant pictures NEVER cast shadows in Baked.
    //  2) Real generated tree geometry casts full shadows at 69 deg and 26 deg.
    //  3) Leaf drop thins the shadow in autumn/spring and casts bare branches in winter.
    //  4) Spreading plant caster draws over multiple steps produces identical shadow.
    // =========================================================================
    const FT = 0.3048;
    const texelArea = (24 / (0.9 * page)) ** 2;
    async function measureShadowArea(sceneObj, planObj, deg, {plantTrisPerStep} = {}) {
        const rad = deg * Math.PI / 180;
        const az = 35 * Math.PI / 180;
        const dir = [Math.cos(rad) * Math.cos(az), Math.sin(rad), Math.cos(rad) * Math.sin(az)];
        const dlP = createDaylight({
            renderer, scene: sceneObj, plan: planObj,
            manifest: {page, pages: 1, vertexPages: 0, models: [], layers: []},
            shadowSize: 1024, share: 0,
            ...(plantTrisPerStep ? {plantTrisPerStep} : {}),
        });
        dlP.update(daylightLook({look: sunOnlyLook, sunDirection: dir, share: 0}));
        await drainDaylight(dlP);
        const clockP = {now: 0};
        const sumP = createLightSum({
            renderer, manifest: {page, pages: 1, vertexPages: 0, models: [], layers: []},
            store: makeConstantStore({}), direct: dlP.direct, clock: () => clockP.now,
        });
        await drainSum(sumP, clockP);
        const pxP = reader.read(sumP.texture, 0);
        const litVal = Math.sin(rad);
        let shadedTexels = 0;
        for (let y = 4; y < page - 4; y++) {
            for (let x = 4; x < page - 4; x++) {
                if (pxP[(y * page + x) * 4] < litVal * 0.5) shadedTexels++;
            }
        }
        const stats = dlP.stats();
        sumP.dispose();
        dlP.dispose();
        return {area: shadedTexels * texelArea, stats};
    }

    // G1: Plant picture WITHOUT real caster MUST cast zero shadow
    const picOnlyScene = new THREE.Scene();
    const pg0 = makePlane(24, 24, 0.05, 0.05, 0.95, 0.95, 0);
    pg0.rotateX(-Math.PI / 2);
    picOnlyScene.add(new THREE.Mesh(pg0, solidMat));
    const opaqueTex = new THREE.DataTexture(new Uint8Array([80, 140, 60, 255]), 1, 1, THREE.RGBAFormat);
    opaqueTex.needsUpdate = true;
    const cardMat = new THREE.MeshStandardMaterial({
        name: 'plant card: TestCrown', map: opaqueTex, alphaTest: 0.45, side: THREE.DoubleSide,
    });
    cardMat.userData.seasonCardAtlas = 0;
    const cardGeo = handCardGeometry(1.0);
    const cardMesh = new THREE.Mesh(cardGeo, cardMat);
    cardMesh.scale.setScalar(6);
    picOnlyScene.add(cardMesh);
    const picOnlyRes = await measureShadowArea(picOnlyScene, {}, 69);
    opaqueTex.dispose();
    cardGeo.dispose();
    cardMat.dispose();

    // G2 + G3 + G4: Real generated Oak Medium via buildYard(..., {bakedPlantCards: true})
    const treePlan = {
        buildings: [],
        site: {
            lot: [[-40, -40], [40, -40], [40, 40], [-40, 40]],
            planting: [{id: 'oak-g', preset: 'Oak Medium', at: [0, 0], height: 22, seed: 5}],
        },
    };
    const treeScene = new THREE.Scene();
    const pg1 = makePlane(24, 24, 0.05, 0.05, 0.95, 0.95, 0);
    pg1.rotateX(-Math.PI / 2);
    treeScene.add(new THREE.Mesh(pg1, solidMat));
    const {group: treeYard} = await buildYard(treePlan, {materials: {}}, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    for (const c of [...treeYard.children]) if (c.userData.yardPart !== 'plants') treeYard.remove(c);
    treeYard.scale.setScalar(FT);
    treeScene.add(treeYard);
    const treeSeasons = installSeasons(treeScene);
    treeSeasons.prepare(treeScene);

    treeSeasons.update(seasonState(new Date(), 40, {}, {preview: 'summer'}));
    const high69Summer = await measureShadowArea(treeScene, treePlan, 69);
    const low26Summer = await measureShadowArea(treeScene, treePlan, 26);
    // Multi-step spread with tiny triangle budget (5000 tris/step -> multiple batches) must produce same shadow
    const low26Spread = await measureShadowArea(treeScene, treePlan, 26, {plantTrisPerStep: 5000});
    // Leaf drop: half presence thins shadow; winter bare branches keep non-zero branch shadow
    treeSeasons.update(seasonState(new Date(), 40, {}, {preview: 'spring'})); // presence = 0.5
    const low26Spring = await measureShadowArea(treeScene, treePlan, 26);
    treeSeasons.update(seasonState(new Date(), 40, {}, {preview: 'winter'})); // presence = 0.0
    const low26Winter = await measureShadowArea(treeScene, treePlan, 26);
    treeYard.userData.releasePlants?.();

    results.realPlantCasters = {
        picOnlyArea: picOnlyRes.area,
        high69Summer: high69Summer.area,
        low26Summer: low26Summer.area,
        low26Spread: low26Spread.area,
        spreadBatches: low26Spread.stats.plantCasters.batches,
        low26Spring: low26Spring.area,
        low26Winter: low26Winter.area,
        plantStats: low26Summer.stats.plantCasters,
    };

    reader.dispose();
    await multiTileLampEdits(renderer);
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

    # Verify TEST A: box room sun patch + hidden roof invariance + depth-only shadow target
    box = res['boxRoom']
    assert box['insideCount'] > 50, f'Expected >50 lit floor texels, got {box}'
    assert box['insideBad'] == 0, f'Sun patch missing or wrong brightness: {box}'
    assert box['outsideCount'] > 500, f'Expected >500 shaded floor texels, got {box}'
    assert box['outsideBad'] == 0, f'Light leaked outside window projection: {box}'
    assert box['maxHiddenDiff'] < 1e-4, f'Hidden roof changed floor lighting: {box}'
    assert box['stats']['shadowDepthOnly'] is True, f'Expected depth-only shadow map on WebGL2: {box}'

    # Verify TEST B: baked fill layer via setFill, older manifest without fill, night zero work/draws
    fc = res['fillCheck']
    for c in range(3):
        assert abs(fc['s0Up'][c] - [.3, .4, .5][c]) < 0.02, f'share=0 mismatch: {fc}'
        assert abs(fc['s1Up'][c] - [.6, .8, 1][c]) < 0.02, f'share=1 up mismatch: {fc}'
        assert abs(fc['s1Side'][c] - [.5, .55, .6][c]) < 0.02, f'share=1 side mismatch: {fc}'
        assert abs(fc['s1Down'][c] - [.4, .3, .2][c]) < 0.02, f'share=1 down mismatch: {fc}'
        assert abs(fc['lampOnlyS0'][c] - 0.4) < 0.02, f'lamp-only s0 changed: {fc}'
        assert abs(fc['lampOnlyS1'][c] - 0.4) < 0.02, f'lamp-only s1 changed: {fc}'
        assert abs(fc['lampOnlyNight'][c] - 0.4) < 0.02, f'lamp-only night changed: {fc}'
        assert fc['nightUp'][c] < 1e-4, f'night added light: {fc}'
        assert fc['noFillPx'][c] < 1e-4, f'manifest without fill layer added fill: {fc}'
    assert fc['noSunRedraws'] == 0, f'no-sun fill run should do zero sun redraws: {fc}'
    assert fc['noSunDirectDraws'] == 0, f'no-sun fill run should do zero direct draws: {fc}'
    mixed = res['mixed']
    assert mixed['twoPass'] and mixed['passesAtNight'] == 2 and mixed['redrawsAtNight'] == 2, mixed
    for period, expected in (('beforeSunset', 1), ('afterSunset', 0), ('sunrise', 1)):
        sample = mixed[period]
        assert all(abs(v - expected) < .05 for v in [sample['yard'], *sample['gutter'], *sample['models']]), mixed
    assert all(v > .95 for v in res['thinSamples']), res['thinSamples']
    expected_split = [
        [[.5, .25, 0], [.5, 0, 0], [0, .25, 0]],
        [[.5, 0, .75], [.5, 0, 0], [0, 0, .75]],
        [[0, 0, 0]] * 3,
    ]
    for actual, expected in zip(res['splitFill'], expected_split, strict=True):
        for pixel, target in zip(actual, expected, strict=True):
            assert all(abs(got - want) < .02 for got, want in zip(pixel, target, strict=True)), (actual, expected)

    # Verify TEST C: model points in sun/shade, mirrored model, second skin facing away
    mod = res['models']
    expected = 0.70710678
    assert mod['sunVals'] and all(abs(v - expected) < 0.05 for v in mod['sunVals']), f'sun model wrong: {mod}'
    assert mod['shadeVals'] and all(v < 0.02 for v in mod['shadeVals']), f'shade model wrong: {mod}'
    assert mod['mirrorVals'] and all(abs(v - expected) < 0.05 for v in mod['mirrorVals']), f'mirrored model lit wrong: {mod}'
    assert mod['mirrorAway'] and all(v < 0.02 for v in mod['mirrorAway']), f'mirrored model away wrong: {mod}'
    low_sun = (0.6 + 0.6**0.5) * 0.5**0.5
    assert mod['awayVals'] and all(abs(v - low_sun) < 0.05 for v in mod['awayVals']), f'negative-Z model wrong: {mod}'
    lit_skins = [v for v in mod['skinVals'] if abs(v - expected) < 0.05]
    dark_skins = [v for v in mod['skinVals'] if v < 0.02]
    assert len(lit_skins) >= 4 and len(dark_skins) >= 4 and len(lit_skins) + len(dark_skins) == len(mod['skinVals']), f'two-skin wrong: {mod}'

    # Verify TEST D: alpha-tested foliage + lamp switch zero sun redraws
    fl = res['foliageAndLamp']
    assert fl['leafOpaquePx'] < 0.02, f'opaque leaf half did not cast shadow: {fl}'
    assert abs(fl['leafClearPx'] - 1.0) < 0.05, f'transparent leaf half blocked sun: {fl}'
    assert abs(fl['leafClearWithLamp'] - 1.25) < 0.06, f'lamp did not add on top of sun: {fl}'
    assert fl['redrawsAfter'] == fl['redrawsBefore'] == 1, f'lamp switch redrew sun: {fl}'

    # Verify TEST E: thin strips (u, v, diagonal), sub-texel triangle, chart boundary isolation, R8 dilation
    th = res['thinSurfaces']
    assert th['uMin'] > 0.95, f'0.05x30 U-strip had gaps or missed texels: {th}'
    assert th['vMin'] > 0.95, f'0.05x30 V-strip had gaps or missed texels: {th}'
    assert th['diagMin'] > 0.95, f'0.05x30 diagonal strip had gaps or missed texels: {th}'
    assert th['diagOffCorner1'] < 1e-4 and th['diagOffCorner2'] < 1e-4, f'diagonal strip leaked to AABB corners: {th}'
    assert th['subTexelVal'] > 0.95, f'sub-texel triangle missed its texel: {th}'
    assert th['bigMin'] > 0.95, f'big lit chart was damaged by nearby/overlapping dark strip: {th}'
    assert th['gutterRight1Min'] > 0.95, f'big lit chart 1-texel gutter changed by strip 2 texels away: {th}'
    assert th['darkStripMax'] < 0.02, f'dark strip leaked light from big chart: {th}'
    assert th['gutterLeft1'] > 0.95, f'1-texel R8 gutter not dilated: {th}'
    assert th['gutterLeft2'] > 0.95, f'2-texel R8 gutter not dilated: {th}'
    assert th['outsideGutter'] < 1e-4, f'uncovered area leaked sun: {th}'
    assert th['shadowDepthOnly'] is True, f'expected depth-only shadow map: {th}'

    # Verify TEST F: 60 m lot uses Int16 positions (64 B for 4 verts + 6 indices), 100 m falls back to Float32 (88 B)
    lp = res['lotPacking']
    assert lp['bytes180'] == 64, f'expected 64 B for 180 m Int16 plane, got {lp}'
    assert lp['bytes300'] == 88, f'expected 88 B for 300 m Float32 plane, got {lp}'

    # Verify TEST G: Real geometry plant casters (no picture casts, leaf drop, multi-step spreading)
    rpc = res['realPlantCasters']
    assert rpc['picOnlyArea'] == 0.0, f'Plant picture must NEVER cast in Baked: {rpc}'
    assert rpc['plantStats']['triangles'] > 10000 and rpc['plantStats']['uniqueGeometries'] >= 2, rpc
    assert rpc['high69Summer'] >= 10.0, f'High sun (69 deg) real tree shadow too small: {rpc}'
    assert rpc['low26Summer'] >= 25.0, f'Low sun (26 deg) real tree shadow too small: {rpc}'
    assert rpc['spreadBatches'] >= 2, f'Expected multi-step plant caster batches: {rpc}'
    assert abs(rpc['low26Spread'] - rpc['low26Summer']) < 0.5, f'Multi-step spreading altered shadow: {rpc}'
    assert rpc['low26Spring'] < rpc['low26Summer'] * 0.92, f'Leaf drop (spring 0.5) did not thin shadow: {rpc}'
    assert 1.5 < rpc['low26Winter'] < rpc['low26Spring'], f'Bare winter tree must cast branch shadow only: {rpc}'

    print('WebGL2 GPU daylight checks passed:', json.dumps({
        'boxInside': box['insideCount'], 'boxOutside': box['outsideCount'],
        'maxHiddenRoofDiff': box['maxHiddenDiff'],
        'models': {k: [round(v, 3) for v in vs[:4]] for k, vs in mod.items()},
        'thin': {k: round(v, 3) if isinstance(v, float) else v for k, v in th.items()},
        'lotPacking': lp,
    }))


if __name__ == '__main__':
    run(NODE_SCRIPT)
    run_gpu()
