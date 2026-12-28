"""Exercise Baked lamp glow sprites (bulbs + wall patches) in Node (CPU + GC) and Chromium WebGL2."""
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
const {createBakedGlow, glowItems, wallsFor} = await baked('glow');
{
    const patch = {position: [1, 2, 3], normal: [0, 1, 0], h: .2, e: [2, 3, 4]};
    const walls = [[0, 0, .2]];
    const layer = {id: 'lamp-000', kind: 'lamp', lamp: 'light.a', glow: {
        patches: [patch, patch],
        bulbs: [{position: [.04, 0, 0], walls: []}, {position: [.01, 0, 0], walls}],
    }};
    const manifest = {layers: [layer]};
    const rows = glowItems(manifest);
    assert.equal(rows.length, 2);
    assert.notEqual(rows[0].id, rows[1].id);
    const {id, ...fields} = rows[0];
    assert.deepEqual(fields, {...patch, lamp: 'light.a', kind: 'patch'});
    assert.deepEqual(wallsFor(manifest, 'light.a', [0, 0, 0]), walls);
    assert.deepEqual(wallsFor(manifest, 'light.a', [1, 0, 0]), []);
    assert.deepEqual(wallsFor(manifest, 'light.b', [0, 0, 0]), []);
    delete layer.glow;
    assert.deepEqual(glowItems(manifest), []);
    assert.deepEqual(wallsFor(manifest, 'light.a', [0, 0, 0]), []);
}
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
    assert.equal(glow.stats().lamps, 4);
    assert.equal(glow.stats().instances, 0);
    assert.equal(glow.stats().draws, 0);
    assert.equal(glow.mesh.visible, false);

    glow.update('wall1', [255, 241, 201], 1.0);
    assert.equal(glow.stats().instances, 1);
    assert.equal(glow.stats().draws, 1);
    assert.equal(glow.mesh.visible, true);

    glow.update('strip1', [255, 241, 201], 1.0);
    glow.update('panel1', [255, 241, 201], 1.0);
    assert.equal(glow.stats().instances, 3);
    assert.equal(glow.stats().draws, 1);

    // TV screen at level 1.0 is below threshold (gain=1 < 1.6/1.2) -> still 3 instances
    glow.update('tv1', [160, 200, 255], 1.0);
    assert.equal(glow.stats().instances, 3);

    // Dimmed to 30% -> 0.3 * 3 * 0.884 = 0.796 < 1.333 -> left out
    glow.update('wall1', [255, 241, 201], 0.3);
    assert.equal(glow.stats().instances, 2);

    // Deep red below luminance threshold -> left out
    glow.update('wall1', [255, 0, 0], 1.0);
    assert.equal(glow.stats().instances, 2);

    // Bright cyan -> included
    glow.update('wall1', [60, 255, 220], 1.0);
    assert.equal(glow.stats().instances, 3);

    glow.update('wall1', [60, 255, 220], 0);
    glow.update('strip1', [255, 241, 201], 0);
    glow.update('panel1', [255, 241, 201], 0);
    assert.equal(glow.stats().instances, 0);
    assert.equal(glow.stats().draws, 0);
    assert.equal(glow.mesh.visible, false);

    assert.equal(glow.mesh.userData.reflectionExclude, true);
    const ray = new THREE.Raycaster(new THREE.Vector3(0, 1.7, 5), new THREE.Vector3(0, 0, -1));
    assert.deepEqual(ray.intersectObject(glow.mesh, true), []);

    glow.dispose();
    assert.equal(scene.children.includes(glow.mesh), false);
}

// =========================================================================
// 1b. Patches: size & colour vs formula at 3 levels, orange wall cap,
//     one lamp with 3 patches on/off, and dimming to nothing
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const renderer = mockRenderer({toneMappingExposure: 1.2});
    const glow = createBakedGlow({renderer, scene, camera});

    // Orange wall patch: e = [12, 4.5, 1.0], h = 0.2 m, white lamp [1, 1, 1]
    // Threshold = 1.6 / 1.2 = 1.333333, ceiling = 2.2 * threshold = 2.933333
    const h = 0.2, e = [12.0, 4.5, 1.0];
    const threshold = 1.6 / 1.2, ceiling = threshold * 2.2;
    glow.setLamps([
        {id: 'p_orange', lamp: 'sconce1', kind: 'patch', position: [0, 2, 0], normal: [0, 0, 1], h, e},
    ]);

    const prevRadii = [];
    for (const level of [1.0, 0.5, 0.25]) {
        glow.update('sconce1', [1, 1, 1], level);
        assert.equal(glow.stats().instances, 1, `patch active at level=${level}`);
        const buf = glow.mesh.geometry.attributes.iPosRad.data.array;
        const dStored = buf[3];
        const rRatio = buf[4];
        const colR = buf[12], colG = buf[13], colB = buf[14];
        const L0 = (0.2126 * e[0] + 0.7152 * e[1] + 0.0722 * e[2]) * level;
        const expectedD = h * Math.sqrt(Math.pow(L0 / threshold, 2 / 3) - 1);
        assert.ok(Math.abs(dStored - expectedD) < 1e-4, `level=${level}: d=${dStored} vs expected ${expectedD}`);
        prevRadii.push(dStored);

        // At level=1.0, both R (12) and G (4.5) are capped at 2.2*threshold -> yellow-white shift (G/R > 4.5/12 = 0.375)!
        if (level === 1.0) {
            assert.ok(colG / colR > 0.72, `capped orange patch should shift toward yellow-white, got G/R=${colG / colR}`);
            assert.ok(colB < colG * 0.5, `blue stays lower than green on orange wall: B=${colB}, G=${colG}`);
        }
        // Check no emitter gain: raw peak radiance at level=0.25 is [3.0, 1.125, 0.25], L0 = 1.4606 > 1.3333,
        // and excess color scaled by rRatio^2 must be strictly <= ceiling * (1 - threshold / ceiling).
        const avgR = colR * rRatio * rRatio;
        const maxPossibleEx = ceiling * (1 - threshold / ceiling);
        assert.ok(avgR <= maxPossibleEx + 1e-3, `avg excess R (${avgR}) exceeded capped maximum (${maxPossibleEx})`);
    }
    assert.ok(prevRadii[0] > prevRadii[1] && prevRadii[1] > prevRadii[2], `dimming shrinks patch radius: ${prevRadii}`);

    // Dim below threshold (L0 = 0.20 * 5.84 = 1.168 < 1.333) -> removed!
    glow.update('sconce1', [1, 1, 1], 0.20);
    assert.equal(glow.stats().instances, 0, 'patch dimmed below threshold must be removed');
    assert.equal(glow.stats().draws, 0);

    // One lamp with bulb + three patches switched on and off together in one update() call
    glow.setLamps([
        {id: 'L1', position: [0, 2, 0.3], kind: 'point', radius: 0.08},
        {id: 'L1_wall', lamp: 'L1', kind: 'patch', position: [0, 2, 0], normal: [0, 0, 1], h: 0.3, e: [8, 7, 6]},
        {id: 'L1_ceil', lamp: 'L1', kind: 'patch', position: [0, 2.5, 0.3], normal: [0, -1, 0], h: 0.5, e: [4, 4, 4]},
        {id: 'L1_floor', lamp: 'L1', kind: 'patch', position: [0, 0, 0.3], normal: [0, 1, 0], h: 2.0, e: [2.5, 2.5, 2.5]},
        {id: 'L2', position: [5, 2, 0.3], kind: 'point', radius: 0.08},
    ]);
    const ib = glow.mesh.geometry.attributes.iPosRad.data;
    const vBefore = ib.version;
    glow.update('L1', [255, 241, 201], 1.0);
    assert.equal(glow.stats().instances, 4, 'bulb + 3 patches all active');
    assert.equal(glow.stats().draws, 1, 'still 1 draw');
    assert.equal(ib.version, vBefore + 1, 'one update() does one buffer upload for bulb + 3 patches');

    // Dim to 0.65: floor patch (2.5 * 0.65 * 0.884 = 1.436 > 1.333) still active, dim to 0.55 -> floor drops out!
    glow.update('L1', [255, 241, 201], 0.55);
    assert.equal(glow.stats().instances, 3, 'weakest patch drops out first while stronger patches remain');

    // Dim to 0.25: bulb (0.25*3*0.884=0.66 < 1.33) and ceil (4*0.25*0.884=0.88 < 1.33) drop out, wall (8*0.25*0.884=1.77) remains!
    glow.update('L1', [255, 241, 201], 0.25);
    assert.equal(glow.stats().instances, 1, 'only brightest wall patch remains at 25%');

    // Dim to 0 -> all off in one call
    const vBeforeOff = ib.version;
    glow.update('L1', [255, 241, 201], 0);
    assert.equal(glow.stats().instances, 0);
    assert.equal(glow.stats().draws, 0);
    assert.equal(ib.version, vBeforeOff, 'zero instances skips buffer upload');

    glow.dispose();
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

    glow.setLamps(makeLamps(150));
    for (let i = 0; i < 150; i++) glow.update(`L${i}`, [255, 241, 201], 1);
    assert.equal(glow.stats().instances, 150);
    assert.ok(glow.stats().capacity >= 150 && glow.stats().capacity > smallCap);
    const goodCap = glow.stats().capacity;
    const goodGeo = glow.mesh.geometry;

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
    glow.update('a', [255, 241, 201], 1);
    glow.beforeRender();
    assert.equal(buf.version, versionAfter, 'identical update must not trigger buffer upload');
    glow.dispose();
}

// =========================================================================
// 4. Frame integration & Item 4: slow link never times out; waiting vs failed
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

    // 4b. Slow link: stays 'waiting' (never fails on timeout), checks in beforeRender(), shows whenever ready
    const scene1 = makeWallScene();
    const camera1 = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    let glowProgramReady = false;
    let glowWarmups = 0;
    let glowUniformInits = 0;
    let readyChecks = 0;
    const renderer1 = mockRenderer({
        *createProgramWarmup(meshes) {
            const list = Array.isArray(meshes) ? meshes : [meshes];
            for (const m of list) {
                if (m.material?.userData?.bakedGlow) {
                    glowWarmups++;
                    yield {
                        isReady: () => { readyChecks++; return glowProgramReady; },
                        getUniforms: () => { glowUniformInits++; },
                    };
                } else {
                    yield {isReady: () => true, getUniforms() {}};
                }
            }
        },
    });
    const glow1 = createBakedGlow({renderer: renderer1, scene: scene1, camera: camera1});
    glow1.setLamps([{id: 'p1', position: [0, 1, 0], kind: 'point', radius: 0.1}]);
    const frame1 = createBakedFrame({
        renderer: renderer1, scene: scene1, plan: {buildings: []},
        manifest: {page: 64, pages: 1}, sum: {texture: new THREE.DataArrayTexture()},
        camera: camera1, glow: glow1,
    });
    await frame1.apply();
    assert.equal(glowWarmups, 1, 'frame warmed glow program through createProgramWarmup');
    assert.equal(glow1.stats().linked, false);
    assert.equal(glow1.stats().waiting, true, 'slow program reports waiting=true');
    assert.equal(glow1.stats().failed, false, 'slow program reports failed=false');
    assert.equal(glow1.stats().draws, 0, 'unlinked shader leaves halo out');

    glow1.update('p1', [255, 241, 201], 1);
    assert.equal(glow1.mesh.visible, false, 'switching lamp on while waiting draws nothing');

    // Simulate many frames passing while still waiting (no timeout!)
    for (let f = 0; f < 20; f++) frame1.beforeRender();
    assert.equal(glow1.stats().waiting, true, 'still waiting after many frames');
    assert.equal(glow1.stats().failed, false, 'never fails just from waiting');
    assert.equal(glow1.mesh.visible, false);

    // Program finally becomes ready -> very next beforeRender() shows it and records readyMs
    await new Promise(r => setTimeout(r, 25));
    glowProgramReady = true;
    const checksBefore = readyChecks;
    frame1.beforeRender();
    assert.equal(readyChecks, checksBefore + 1, 'beforeRender does exactly one cheap readiness check');
    assert.equal(glow1.stats().linked, true);
    assert.equal(glow1.stats().waiting, false);
    assert.equal(glow1.stats().failed, false);
    assert.ok(glow1.stats().readyMs >= 20, `readyMs records time until ready: ${glow1.stats().readyMs}`);
    assert.equal(glowUniformInits, 1);
    assert.equal(glow1.stats().draws, 1);
    assert.equal(glow1.mesh.visible, true);
    assert.deepEqual(frame1.stats().low, {});
    assert.equal(frame1.stats().glow.instances, 1);

    // Once ready, beforeRender no longer calls isReady()
    const checksAfter = readyChecks;
    frame1.beforeRender();
    assert.equal(readyChecks, checksAfter, 'no readiness checks once linked');

    frame1.dispose();
    glow1.dispose();

    // 4c. Real link error (LINK_STATUS === false) reports failed=true, waiting=false, programs=0
    const scene2 = makeWallScene();
    const camera2 = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const fakeProg = {};
    const renderer2 = mockRenderer({
        getContext: () => ({
            LINK_STATUS: 0x8B82,
            isContextLost: () => false,
            getProgramParameter: (p, param) => (p === fakeProg && param === 0x8B82 ? false : true),
        }),
        *createProgramWarmup(meshes) {
            for (const m of [].concat(meshes)) {
                if (m.material?.userData?.bakedGlow) yield {program: fakeProg, isReady: () => true, getUniforms() {}};
                else yield {isReady: () => true, getUniforms() {}};
            }
        },
    });
    const glow2 = createBakedGlow({renderer: renderer2, scene: scene2, camera: camera2});
    glow2.setLamps([{id: 'p1', position: [0, 1, 0], kind: 'point', radius: 0.1}]);
    glow2.update('p1', [255, 241, 201], 1);
    assert.equal(glow2.stats().linked, false);
    assert.equal(glow2.stats().waiting, false);
    assert.equal(glow2.stats().failed, true, 'real LINK_STATUS=false reports failed=true');
    assert.equal(glow2.stats().programs, 0);
    assert.equal(glow2.stats().draws, 0);
    assert.equal(glow2.mesh.visible, false);
    glow2.dispose();

    // 4d. Throw during warm/isReady reports failed=true, waiting=false
    const renderer3 = mockRenderer({
        *createProgramWarmup() { throw new Error('driver crash'); },
    });
    const glow3 = createBakedGlow({renderer: renderer3, scene: new THREE.Scene(), camera: camera2});
    glow3.setLamps([{id: 'p1', position: [0, 1, 0], kind: 'point', radius: 0.1}]);
    glow3.update('p1', [255, 241, 201], 1);
    assert.equal(glow3.stats().failed, true);
    assert.equal(glow3.stats().waiting, false);
    assert.equal(glow3.stats().programs, 0);
    glow3.dispose();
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

    renderer.domElement.dispatchEvent(new Event('webglcontextlost'));
    assert.equal(glow.mesh.visible, false);
    assert.equal(glow.stats().draws, 0);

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

// =========================================================================
// 6. Round 3 Item 1 (CPU): exposure synced in beforeRender (incl. 0 instances),
//    NEVER in mesh.onBeforeRender
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const renderer = mockRenderer({toneMappingExposure: 0.4});
    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([{id: 'wake', position: [1, 2, 3], kind: 'point', radius: 0.1}]);
    glow.update('wake', [255, 241, 201], 1.0);
    assert.equal(glow.stats().instances, 0, 'below threshold at low exposure');
    assert.equal(glow.mesh.visible, false);

    // Raise exposure, call mesh.onBeforeRender directly: must NOT repack, upload or replace geometry!
    const geoBefore = glow.mesh.geometry;
    const verBefore = geoBefore.attributes.iPosRad.data.version;
    renderer.toneMappingExposure = 1.2;
    glow.mesh.onBeforeRender(renderer, scene, camera);
    assert.equal(glow.mesh.geometry, geoBefore, 'onBeforeRender must not replace geometry');
    assert.equal(geoBefore.attributes.iPosRad.data.version, verBefore, 'onBeforeRender must not upload');
    assert.equal(glow.mesh.visible, false, 'onBeforeRender must not repack or wake invisible glow');

    // beforeRender() syncs exposure even from zero instances and wakes glow
    glow.beforeRender();
    assert.equal(glow.mesh.geometry.instanceCount, 1, 'beforeRender wakes glow from zero instances');
    assert.equal(glow.mesh.visible, true);
    assert.equal(glow.stats().instances, 1);
    glow.dispose();
}

// Orthographic coverage: every ray has the camera's direction, so a patch far off centre counts when it faces that
// direction and not when it only faces the camera's position.
{
    const scene = new THREE.Scene();
    const camera = new THREE.OrthographicCamera(-20, 20, 10, -10, 0.1, 100);
    camera.position.set(0, 0, 5); camera.updateMatrixWorld(true);
    const glow = createBakedGlow({renderer: mockRenderer({toneMappingExposure: 1.2}), scene, camera});
    const covered = normal => {
        glow.setLamps([{id: 'p', kind: 'patch', position: [15, 0, 0], normal, h: 0.25, e: [28, 22, 14]}]);
        glow.update('p', [255, 241, 201], 1);
        return glow.stats().coveredPixels;
    };
    assert.ok(covered([0.95, 0, 0.312]) > 0, 'faces the view direction, away from the camera position');
    assert.equal(covered([-1, 0, -0.05]), 0, 'faces the camera position, away from the view direction');
    glow.dispose();
}

// =========================================================================
// 7. Round 3 Item 2: buffer growth preserves written prefix, failed grow retries
//    on identical update(), interleaved swap-remove with lamp/row id collision
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const renderer = mockRenderer({toneMappingExposure: 0.4});
    let failAlloc = false;
    const glow = createBakedGlow({
        renderer, scene, camera,
        _allocate(len) {
            if (failAlloc) throw new RangeError('Simulated OOM');
            return new Float32Array(len);
        },
    });

    // 7a. 17 lamps, failed initial reservation (capacity stays 16), exposure lights all 17
    const lamps17 = Array.from({length: 17}, (_, i) => ({
        id: `G${i}`, position: [i + 1, 2, -i - 0.5], kind: 'point', radius: 0.1,
    }));
    failAlloc = true;
    glow.setLamps(lamps17);
    assert.equal(glow.stats().capacity, 16, 'failed reservation kept capacity 16');
    for (let i = 0; i < 17; i++) {
        glow.update(`G${i}`, [200 + (i % 5) * 10, 230, 180 + (i % 3) * 20], 1.0);
    }
    assert.equal(glow.stats().instances, 0, 'all 17 below threshold at exposure=0.4');

    failAlloc = false;
    renderer.toneMappingExposure = 1.2;
    glow.beforeRender();
    assert.equal(glow.stats().instances, 17, 'all 17 active after growth in repack');
    assert.ok(glow.stats().capacity >= 32, 'capacity grew to hold 17');
    const arr = glow.mesh.geometry.attributes.iPosRad.data.array;
    for (let i = 0; i < 17; i++) {
        const off = i * 16;
        assert.ok(Math.abs(arr[off] - (i + 1)) < 1e-5, `slot ${i} x=${arr[off]} expected ${i + 1}`);
        assert.ok(Math.abs(arr[off + 1] - 2) < 1e-5, `slot ${i} y=${arr[off + 1]} expected 2`);
        assert.ok(Math.abs(arr[off + 2] - (-i - 0.5)) < 1e-5, `slot ${i} z=${arr[off + 2]} expected ${-i - 0.5}`);
        assert.ok(arr[off + 12] > 0.1 && arr[off + 13] > 0.1 && arr[off + 14] > 0.1, `slot ${i} color non-zero`);
    }
    glow.dispose();

    // 7b. Failed growth on lamp 17, then identical update() after recovery lights lamp 17
    failAlloc = false;
    const renderer2 = mockRenderer({toneMappingExposure: 1.2});
    const glow2 = createBakedGlow({
        renderer: renderer2, scene, camera,
        _allocate(len) {
            if (failAlloc) throw new RangeError('Simulated OOM');
            return new Float32Array(len);
        },
    });
    failAlloc = true;
    glow2.setLamps(lamps17);
    assert.equal(glow2.stats().capacity, 16);
    for (let i = 0; i < 16; i++) glow2.update(`G${i}`, [255, 241, 201], 1.0);
    assert.equal(glow2.stats().instances, 16);
    glow2.update('G16', [255, 241, 201], 1.0);
    assert.equal(glow2.stats().instances, 16, 'lamp 17 could not grow while OOM');

    failAlloc = false;
    glow2.update('G16', [255, 241, 201], 1.0);
    assert.equal(glow2.stats().instances, 17, 'identical update() retries and lights lamp 17');
    const arr2 = glow2.mesh.geometry.attributes.iPosRad.data.array;
    assert.ok(Math.abs(arr2[16 * 16] - 17) < 1e-5, 'lamp 17 position written in slot 16');
    assert.ok(arr2[16 * 16 + 12] > 0.1, 'lamp 17 color written in slot 16');
    glow2.dispose();

    // 7c. Interleaved off/on swap-remove with a lamp id equal to another lamp's row id
    const renderer3 = mockRenderer({toneMappingExposure: 1.2});
    const glow3 = createBakedGlow({renderer: renderer3, scene, camera});
    glow3.setLamps([
        {id: 'shared', lamp: 'L_first', position: [1, 1, 1], kind: 'point', radius: 0.1},
        {id: 'row_two', lamp: 'shared', position: [2, 2, 2], kind: 'point', radius: 0.1},
        {id: 'row_three', lamp: 'L_third', position: [3, 3, 3], kind: 'point', radius: 0.1},
        {id: 'row_four', lamp: 'L_fourth', position: [4, 4, 4], kind: 'point', radius: 0.1},
    ]);
    glow3.update('L_first', [255, 220, 180], 1.0);
    glow3.update('shared', [180, 255, 200], 1.0);
    glow3.update('L_third', [180, 210, 255], 1.0);
    glow3.update('L_fourth', [255, 255, 220], 1.0);
    assert.equal(glow3.stats().instances, 4);

    // Turn off L_first (slot 0 -> swap-removed with slot 3 = L_fourth) and L_third
    glow3.update('L_first', [255, 220, 180], 0);
    glow3.update('L_third', [180, 210, 255], 0);
    assert.equal(glow3.stats().instances, 2);
    // Turn L_first back on with green-tinted white, then turn 'shared' (lamp group, NOT L_first's row) off
    glow3.update('L_first', [160, 255, 220], 1.0);
    glow3.update('shared', [180, 255, 200], 0);
    assert.equal(glow3.stats().instances, 2);

    const readPacked = g => {
        const a = g.mesh.geometry.attributes.iPosRad.data.array, n = g.stats().instances, out = [];
        for (let i = 0; i < n; i++) {
            const o = i * 16;
            out.push({pos: [a[o], a[o + 1], a[o + 2]], col: [a[o + 12], a[o + 13], a[o + 14]]});
        }
        return out.sort((p, q) => p.pos[0] - q.pos[0]);
    };
    const rem = readPacked(glow3);
    assert.deepEqual(rem.map(r => r.pos), [[1, 1, 1], [4, 4, 4]], 'only L_first and L_fourth remain packed');
    assert.ok(rem[0].col[1] > rem[0].col[0], 'L_first has updated green-cyan color');
    assert.ok(rem[1].col[0] > 0.5 && rem[1].col[1] > 0.5, 'L_fourth kept its warm-white color after swap-remove');
    glow3.dispose();
}

// =========================================================================
// 8. Round 3 Item 4: destroyed pending program requeues at most once/frame,
//    context loss while waiting gates replacement independently, parallelCompile stat
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);

    // 8a. Destroyed pending program is NOT ready; requeues at most once per frame
    const progs = [];
    let warmReqs = 0;
    let yieldDestroyed = false;
    const rendererA = mockRenderer({
        extensions: {has: name => name === 'KHR_parallel_shader_compile'},
        *createProgramWarmup() {
            warmReqs++;
            const p = {
                program: yieldDestroyed ? undefined : {id: warmReqs},
                ready: false,
                isReady() { return this.ready; },
                getUniforms() {},
            };
            progs.push(p);
            yield p;
        },
    });
    const glowA = createBakedGlow({renderer: rendererA, scene, camera});
    assert.equal(glowA.stats().parallelCompile, true, 'reports parallelCompile=true when extension present');
    glowA.setLamps([{id: 'p1', position: [0, 2, 0], kind: 'point', radius: 0.1}]);
    glowA.update('p1', [255, 241, 201], 1.0);
    assert.equal(warmReqs, 1);
    assert.equal(glowA.stats().waiting, true);
    assert.equal(glowA.stats().linked, false);

    // Destroy prog 1 while pending, and make the next returned program ALSO destroyed:
    // beforeRender must requeue AT MOST ONCE in this frame and never publish ready!
    progs[0].program = undefined;
    yieldDestroyed = true;
    glowA.beforeRender();
    assert.equal(warmReqs, 2, 'at most one new request per frame even if replacement is also destroyed');
    assert.equal(glowA.stats().linked, false, 'destroyed pending program must NOT be published as ready');
    assert.equal(glowA.mesh.visible, false);
    // Repeated stats() in the same frame must not loop or request again
    glowA.stats();
    glowA.stats();
    assert.equal(warmReqs, 2, 'no extra requests within same frame');

    // Next frame yields a live pending program, then becomes ready
    yieldDestroyed = false;
    glowA.beforeRender();
    assert.equal(warmReqs, 3, 'next frame requests replacement once');
    assert.equal(glowA.stats().waiting, true);
    assert.equal(glowA.stats().linked, false);
    progs[2].ready = true;
    glowA.beforeRender();
    assert.equal(glowA.stats().linked, true);
    assert.equal(glowA.mesh.visible, true);
    glowA.dispose();

    // 8b. Context lost while still waiting, then restored: new program waited on its own
    const progsB = [];
    const rendererB = mockRenderer({
        extensions: {has: () => false},
        *createProgramWarmup() {
            const p = {program: {}, ready: false, isReady() { return this.ready; }, getUniforms() {}};
            progsB.push(p);
            yield p;
        },
    });
    const glowB = createBakedGlow({renderer: rendererB, scene, camera});
    assert.equal(glowB.stats().parallelCompile, false, 'reports parallelCompile=false without extension');
    glowB.setLamps([{id: 'p1', position: [0, 2, 0], kind: 'point', radius: 0.1}]);
    glowB.update('p1', [255, 241, 201], 1.0);
    assert.equal(progsB.length, 1);
    assert.equal(glowB.stats().waiting, true);

    rendererB.domElement.dispatchEvent(new Event('webglcontextlost'));
    rendererB.domElement.dispatchEvent(new Event('webglcontextrestored'));
    assert.equal(progsB.length, 2, 'restore created a new pending program');
    assert.equal(glowB.stats().waiting, true, 'still waiting for replacement program');
    assert.equal(glowB.stats().linked, false);

    // Old program flipping ready must NOT unlock the new context's glow
    progsB[0].ready = true;
    glowB.beforeRender();
    assert.equal(glowB.stats().linked, false, 'old program cannot satisfy new context wait');
    assert.equal(glowB.mesh.visible, false);

    // New program flipping ready unlocks it
    progsB[1].ready = true;
    glowB.beforeRender();
    assert.equal(glowB.stats().linked, true);
    assert.equal(glowB.mesh.visible, true);
    glowB.dispose();
}

// =========================================================================
// 9. Round 3 Item 5 (unit): setSuspended hides glow while keeping rows current
// =========================================================================
{
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1920 / 962, 0.1, 100);
    const renderer = mockRenderer();
    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([
        {id: 'a', position: [1, 2, 3], kind: 'point', radius: 0.1},
        {id: 'b', position: [4, 5, 6], kind: 'point', radius: 0.1},
    ]);
    glow.update('a', [255, 241, 201], 1.0);
    assert.equal(glow.mesh.visible, true);
    glow.setSuspended(true);
    assert.equal(glow.mesh.visible, false);
    assert.equal(glow.stats().draws, 0);
    glow.update('a', [255, 241, 201], 0);
    glow.update('b', [180, 255, 220], 1.0);
    assert.equal(glow.mesh.visible, false, 'update while suspended keeps mesh hidden');
    assert.equal(glow.stats().instances, 1, 'rows stay current while suspended');
    glow.setSuspended(false);
    assert.equal(glow.mesh.visible, true);
    assert.equal(glow.stats().draws, 1);
    assert.equal(glow.mesh.geometry.attributes.iPosRad.data.array[0], 4, 'resumed with lamp b');
    glow.dispose();
}

console.log('Node CPU glow tests passed');
"""


GC_SCRIPT = r"""
const {createBakedGlow} = await baked('glow');

if (typeof globalThis.gc !== 'function') {
    throw new Error('GC test requires --expose-gc');
}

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

async function waitLinked(glow) {
  for (let t = 0; t < 200; t++) {
    glow.beforeRender();
    if (glow.stats().linked) return;
    await new Promise(r => setTimeout(r, 10));
  }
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
  // GPU 1: 40 mixed lamps + 60 patches = 100 instances -> 1 draw, 1 program, 0 compiles on changes
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.03, 0.04, 0.07);
    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camera.position.set(0, 2, 18);
    camera.lookAt(0, 2, 0);
    camera.updateMatrixWorld(true);

    const glow = createBakedGlow({renderer, scene, camera});
    const items = [];
    for (let i = 0; i < 40; i++) {
      const col = (i % 8) - 3.5, row = Math.floor(i / 8) - 2;
      const kind = i % 3 === 0 ? 'point' : i % 3 === 1 ? 'line' : 'area';
      items.push({
        id: `m${i}`, position: [col * 1.8, 2.0 + row * 1.1, 0.2], kind,
        axis: [0.35, 0, 0], u: [0.22, 0, 0], v: [0, 0.14, 0], normal: [0, 0, 1], radius: 0.08,
      });
    }
    for (let i = 0; i < 60; i++) {
      const lampIdx = i % 40;
      const col = (i % 10) - 4.5, row = Math.floor(i / 10) - 2.5;
      items.push({
        id: `p${i}`, lamp: `m${lampIdx}`, kind: 'patch',
        position: [col * 1.4, 2.0 + row * 0.9, 0], normal: [0, 0, 1], h: 0.2, e: [10, 8, 5],
      });
    }
    glow.setLamps(items);
    glow.warm(renderer, scene, camera);
    await waitLinked(glow);

    renderer.info.reset();
    renderer.render(scene, camera);
    const callsAllOff = renderer.info.render.calls;

    for (let i = 0; i < 40; i++) glow.update(`m${i}`, [255, 241, 201], 1.0);
    const instances100 = glow.stats().instances;
    renderer.info.reset();
    renderer.render(scene, camera);
    const calls100 = renderer.info.render.calls;
    const tris100 = renderer.info.render.triangles;

    const linksBeforeChanges = linkCalls;
    for (let i = 0; i < 40; i++) glow.update(`m${i}`, [100, 255, 220], i % 2 === 0 ? 1.0 : 0.0);
    renderer.toneMappingExposure = 1.0;
    renderer.render(scene, camera);
    const ortho = new THREE.OrthographicCamera(-8, 8, 5, -5, 0.1, 100);
    ortho.position.set(0, 2, 18);
    ortho.lookAt(0, 2, 0);
    renderer.render(scene, ortho);
    const rt = new THREE.WebGLRenderTarget(128, 128, {type: THREE.HalfFloatType});
    renderer.setRenderTarget(rt);
    renderer.render(scene, camera);
    renderer.setRenderTarget(null);
    rt.dispose();
    renderer.toneMappingExposure = 1.2;
    const linksAfterChanges = linkCalls;

    results.mixed100 = {
      callsAllOff,
      calls100,
      tris100,
      instances: instances100,
      newLinksOnChanges: linksAfterChanges - linksBeforeChanges,
      linked: glow.stats().linked,
      programs: glow.stats().programs,
      textureUnits: glow.stats().textureUnits,
    };
    glow.dispose();
  }

  // =========================================================================
  // GPU 2: Wall depth (behind wall, on wall, patch flat grazing angle, patch occlusion)
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.02, 0.03, 0.05);
    const wall = new THREE.Mesh(
      new THREE.PlaneGeometry(12, 6),
      new THREE.MeshBasicMaterial({color: 0x222226, side: THREE.DoubleSide})
    );
    scene.add(wall);

    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camera.position.set(2.5, 0, 4.2);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);

    const glow = createBakedGlow({renderer, scene, camera});
    glow.warm(renderer, scene, camera);
    await waitLinked(glow);

    renderer.render(scene, camera);
    const baseBuf = readAll(renderer);

    // 2a. Lamp behind the wall -> adds NOTHING (head-on 0.35 m, angled 0.95 m without walls, AND near-partition 0.20 m with walls)
    camera.position.set(0, 0, 4.5);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);
    renderer.render(scene, camera);
    const headBaseBuf = readAll(renderer);
    glow.setLamps([{id: 'behind_head', position: [0, 0, -0.35], kind: 'point', radius: 0.1}]);
    glow.update('behind_head', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const behindHeadDiff = diffStats(readAll(renderer), headBaseBuf);

    camera.position.set(2.5, 0, 4.2);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);
    glow.setLamps([{id: 'behind_ang', position: [0, 0, -0.95], kind: 'point', radius: 0.1}]);
    glow.update('behind_ang', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const behindDiff = diffStats(readAll(renderer), baseBuf);

    glow.setLamps([{id: 'behind_near', position: [0, 0, -0.20], kind: 'point', radius: 0.1, walls: [[0, 0, 0.20]]}]);
    glow.update('behind_near', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const behindNearDiff = diffStats(readAll(renderer), baseBuf);

    behindDiff.maxDiff = Math.max(behindDiff.maxDiff, behindHeadDiff.maxDiff, behindNearDiff.maxDiff);
    behindDiff.changedPx += behindHeadDiff.changedPx + behindNearDiff.changedPx;

    // 2b. Lamp ON the wall at 35 deg -> symmetric, not cut in half
    glow.setLamps([{id: 'onwall', position: [0, 0, 0.10], kind: 'point', normal: [0, 0, 1], radius: 0.1}]);
    glow.update('onwall', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const onWallBuf = readAll(renderer);
    const proj = new THREE.Vector3(0, 0, 0.10).project(camera);
    const cx = Math.round((proj.x * 0.5 + 0.5) * W), cy = Math.round((proj.y * 0.5 + 0.5) * H);
    const sampleSide = (buf, base, dx) => {
      let sum = 0, n = 0;
      for (let oy = -4; oy <= 4; oy++) for (let ox = -2; ox <= 2; ox++) {
        const x = Math.min(W - 1, Math.max(0, cx + dx + ox)), y = Math.min(H - 1, Math.max(0, cy + oy));
        const i = (y * W + x) * 4;
        sum += (buf[i] - base[i] + buf[i + 1] - base[i + 1] + buf[i + 2] - base[i + 2]) / (3 * 255); n++;
      }
      return sum / n;
    };
    const leftAdded = sampleSide(onWallBuf, baseBuf, -14), rightAdded = sampleSide(onWallBuf, baseBuf, +14);

    // 2c. Patch facing away adds NOTHING
    glow.setLamps([{id: 'patch_back', kind: 'patch', position: [0, 0, 0], normal: [0, 0, -1], h: 0.2, e: [20, 16, 10]}]);
    glow.update('patch_back', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const patchBackDiff = diffStats(readAll(renderer), baseBuf);

    // 2d. Patch on wall seen at a flat 76-degree angle must NOT be cut by the wall!
    camera.position.set(4.8, 0, 1.2);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);
    glow.setLamps([]);
    renderer.render(scene, camera);
    const flatBase = readAll(renderer);
    glow.setLamps([{id: 'patch_flat', kind: 'patch', position: [0, 0, 0], normal: [0, 0, 1], h: 0.2, e: [24, 18, 10]}]);
    glow.update('patch_flat', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const flatBuf = readAll(renderer);
    const pFlat = new THREE.Vector3(0, 0, 0).project(camera);
    const fcx = Math.round((pFlat.x * 0.5 + 0.5) * W), fcy = Math.round((pFlat.y * 0.5 + 0.5) * H);
    const sampleAt = (buf, base, sx, sy) => {
      let sum = 0, n = 0;
      for (let oy = -3; oy <= 3; oy++) for (let ox = -1; ox <= 1; ox++) {
        const x = Math.min(W - 1, Math.max(0, sx + ox)), y = Math.min(H - 1, Math.max(0, sy + oy));
        const i = (y * W + x) * 4;
        sum += (buf[i] - base[i] + buf[i + 1] - base[i + 1] + buf[i + 2] - base[i + 2]) / (3 * 255); n++;
      }
      return sum / n;
    };
    const flatNear = sampleAt(flatBuf, flatBase, fcx + 12, fcy);
    const flatFar = sampleAt(flatBuf, flatBase, fcx - 12, fcy);

    // 2e. Patch hidden by a pillar standing in front of the wall
    camera.position.set(0, 0, 4.5);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);
    const pillar = new THREE.Mesh(new THREE.BoxGeometry(0.4, 3.0, 0.4), new THREE.MeshBasicMaterial({color: 0x151518}));
    pillar.position.set(0, 0, 0.8);
    scene.add(pillar);
    glow.setLamps([]);
    renderer.render(scene, camera);
    const occBase = readAll(renderer);
    glow.setLamps([{id: 'patch_occ', kind: 'patch', position: [0, 0, 0], normal: [0, 0, 1], h: 0.2, e: [24, 18, 10]}]);
    glow.update('patch_occ', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const occBuf = readAll(renderer);
    const onPillar = sampleAt(occBuf, occBase, W >> 1, H >> 1);
    const besidePillar = sampleAt(occBuf, occBase, (W >> 1) + 42, H >> 1);

    results.wallDepth = {
      behindMaxDiff: behindDiff.maxDiff,
      behindChangedPx: behindDiff.changedPx,
      leftAdded, rightAdded,
      ratio: Math.min(leftAdded, rightAdded) / Math.max(leftAdded, rightAdded, 1e-6),
      patchBackMaxDiff: patchBackDiff.maxDiff,
      flatNear, flatFar,
      flatRatio: Math.min(flatNear, flatFar) / Math.max(flatNear, flatFar, 1e-6),
      onPillar, besidePillar,
    };
    glow.dispose();
  }

  // =========================================================================
  // GPU 2b (Item 2): Bulb with a post, 12 angles -> NO step over bulb or down post!
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.02, 0.025, 0.04);
    const bulbR = 0.12, bulbY = 1.5;
    // Matte gray bulb and post so added light is clearly measurable everywhere on them
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(bulbR, 24, 16), new THREE.MeshBasicMaterial({color: 0x404044}));
    bulb.position.set(0, bulbY, 0);
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.028, bulbY, 16), new THREE.MeshBasicMaterial({color: 0x35353a}));
    post.position.set(0, bulbY * 0.5, 0);
    scene.add(bulb, post);

    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([{id: 'floor', position: [0, bulbY, 0], kind: 'point', radius: bulbR}]);
    glow.warm(renderer, scene, camera);
    await waitLinked(glow);

    let maxBulbStep = 0, maxPostStep = 0, minBulbAdded = 1, worstAngle = -1;
    for (let a = 0; a < 12; a++) {
      const az = (a / 12) * Math.PI * 2;
      // Vary elevation across angles: level, looking down (+0.7m), looking up (-0.5m)
      const elev = [0, 0.6, -0.45, 0.25][a % 4];
      const dist = 3.2;
      camera.position.set(Math.cos(az) * dist, bulbY + elev, Math.sin(az) * dist);
      camera.lookAt(0, bulbY - 0.1, 0);
      camera.updateMatrixWorld(true);

      glow.update('floor', [255, 241, 201], 0);
      renderer.render(scene, camera);
      const base = readAll(renderer);

      glow.update('floor', [255, 241, 201], 1);
      renderer.render(scene, camera);
      const lit = readAll(renderer);

      const pBulb = new THREE.Vector3(0, bulbY, 0).project(camera);
      const bx = Math.round((pBulb.x * 0.5 + 0.5) * W), by = Math.round((pBulb.y * 0.5 + 0.5) * H);
      const pxPerM = (H * 0.5) / Math.tan(Math.PI / 8) / dist;
      const rPx = Math.round(bulbR * pxPerM);

      const addedAt = (x, y) => {
        const cx = Math.min(W - 1, Math.max(0, x)), cy = Math.min(H - 1, Math.max(0, y));
        const i = (cy * W + cx) * 4;
        return (lit[i] - base[i] + lit[i + 1] - base[i + 1] + lit[i + 2] - base[i + 2]) / (3 * 255);
      };

      // Scan horizontally across the entire bulb diameter (left rim -> center -> right rim)
      // A depth cut ("yellow bite") produces a sudden adjacent-pixel step down to 0!
      let prev = addedAt(bx - rPx - 2, by);
      for (let dx = -rPx - 1; dx <= rPx + 2; dx++) {
        const cur = addedAt(bx + dx, by);
        const step = Math.abs(cur - prev);
        if (step > maxBulbStep) { maxBulbStep = step; worstAngle = a; }
        if (Math.abs(dx) <= rPx - 2 && cur < minBulbAdded) minBulbAdded = cur;
        prev = cur;
      }

      // Scan vertically down the post from bulb center down 50 px (gl.readPixels y=0 is bottom!)
      let prevP = addedAt(bx, by);
      for (let dy = 1; dy <= 55; dy++) {
        const cur = addedAt(bx, by - dy);
        // Should decay smoothly (no sudden drop/step across the post!)
        const step = Math.abs(cur - prevP);
        if (step > maxPostStep) { maxPostStep = step; worstAngle = a; }
        prevP = cur;
      }
    }
    results.bulbPost12 = {maxBulbStep, maxPostStep, minBulbAdded, worstAngle};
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
    await waitLinked(glow);

    renderer.render(scene, camera);
    const baseBuf = readAll(renderer);

    glow.setLamps([{id: 'near', position: [0, 0, 0], kind: 'point', radius: 0.12}]);
    glow.update('near', [255, 241, 201], 1.0);
    renderer.render(scene, camera);
    const nearDiff = diffStats(readAll(renderer), baseBuf);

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
    await waitLinked(glow);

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
    results.areaFacing = {frontMean: measureAt(0, 0, 5), edgeMean: measureAt(5, 0, 0.05), backMean: measureAt(0, 0, -5)};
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

    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([{id: 'probe_lamp', position: [0, 1.5, -1.0], kind: 'point', radius: 0.2}]);
    glow.update('probe_lamp', [255, 241, 201], 1.0);
    glow.warm(renderer, scene, camera);
    await waitLinked(glow);

    const plan = {buildings: [], site: {lot: [[-10, -10], [10, -10], [10, 10], [-10, 10]]}};
    const refl = createReflections({renderer, scene, plan, camera, size: 32});
    const linksBefore = linkCalls;
    for (let i = 0; i < 40; i++) refl.step({still: true});
    const avg = refl.uniforms.bakedPlaceAvg.value[0];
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
    await waitLinked(glow);
    renderer.render(scene, camera);
    const beforeLoss = readCenterPatch(renderer, W >> 1, H >> 1, 16).max;

    if (loseExt) {
      const restored = new Promise(resolve => renderer.domElement.addEventListener('webglcontextrestored', resolve, {once: true}));
      loseExt.loseContext();
      await new Promise(r => setTimeout(r, 30));
      loseExt.restoreContext();
      await restored;
      await waitLinked(glow);
      renderer.render(scene, camera);
    }
    const afterRestore = readCenterPatch(renderer, W >> 1, H >> 1, 16).max;
    results.contextLoss = {supported: Boolean(loseExt), beforeLoss, afterRestore, linked: glow.stats().linked};
    glow.dispose();
  }

  // =========================================================================
  // GPU 7 (Item 1): Exposure-only change across threshold both ways on first
  // frame, plus exposure-triggered buffer growth after failed reservation
  // =========================================================================
  {
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.02, 0.025, 0.04);
    const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camera.position.set(0, 0, 6);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);

    renderer.toneMappingExposure = 1.2;
    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps([{id: 'exp1', position: [0, 0, 0], kind: 'point', radius: 0.12}]);
    glow.warm(renderer, scene, camera);
    await waitLinked(glow);

    renderer.render(scene, camera);
    const expBaseBuf = readAll(renderer);

    glow.update('exp1', [255, 241, 201], 1.0);
    glow.beforeRender();
    renderer.render(scene, camera);
    const litFirst = readCenterPatch(renderer, W >> 1, H >> 1, 16).max;

    // Only exposure drops below threshold -> first frame has no added glow
    renderer.toneMappingExposure = 0.4;
    glow.beforeRender();
    renderer.render(scene, camera);
    const darkDiff = diffStats(readAll(renderer), expBaseBuf);

    // Only exposure rises back above threshold (from 0 instances) -> first frame has full glow
    renderer.toneMappingExposure = 1.2;
    glow.beforeRender();
    renderer.render(scene, camera);
    const wokeFirst = readCenterPatch(renderer, W >> 1, H >> 1, 16).max;
    glow.dispose();

    // Same with buffer that must grow because earlier reservation failed (17 lamps)
    while (gl.getError() !== 0) {}
    let failAlloc = false;
    renderer.toneMappingExposure = 0.4;
    const glowG = createBakedGlow({
      renderer, scene, camera,
      _allocate(len) {
        if (failAlloc) throw new RangeError('Simulated OOM');
        return new Float32Array(len);
      },
    });
    const lamps17 = Array.from({length: 17}, (_, i) => ({
      id: `eg${i}`, position: [-2.4 + i * 0.3, 0, 0], kind: 'point', radius: 0.07,
    }));
    failAlloc = true;
    glowG.setLamps(lamps17);
    for (let i = 0; i < 17; i++) glowG.update(`eg${i}`, [255, 241, 201], 1.0);
    glowG.warm(renderer, scene, camera);
    await waitLinked(glowG);
    glowG.beforeRender();
    renderer.render(scene, camera);
    const growBase = readAll(renderer);

    failAlloc = false;
    renderer.toneMappingExposure = 1.2;
    glowG.beforeRender();
    renderer.render(scene, camera);
    const glErr = gl.getError();
    const pFirst = new THREE.Vector3(-2.4, 0, 0).project(camera);
    const pLast = new THREE.Vector3(-2.4 + 16 * 0.3, 0, 0).project(camera);
    const pxAt = (p) => readCenterPatch(renderer, Math.round((p.x * 0.5 + 0.5) * W), Math.round((p.y * 0.5 + 0.5) * H), 8).max;
    const firstLampLit = pxAt(pFirst);
    const lastLampLit = pxAt(pLast);
    const growDiff = diffStats(readAll(renderer), growBase);
    glowG.dispose();

    results.exposureSync = {litFirst, darkMaxDiff: darkDiff.maxDiff, darkChangedPx: darkDiff.changedPx, wokeFirst, firstLampLit, lastLampLit, growChangedPx: growDiff.changedPx, glErr};
  }

  // =========================================================================
  // GPU 8 (Item 3): Free point lamp 20 cm & 12 cm behind partition at 0, 30,
  // 60, 75 deg (perspective & ortho), doorway >= 90% light, corner with 2 walls
  // =========================================================================
  {
    const anglesDeg = [0, 30, 60, 75];
    const distsBehind = [0.20, 0.12];
    let worstWallLeak255 = 0, worstWallCase = '';
    let minDoorwayRatio = 10, worstDoorCase = '';

    for (const isOrtho of [false, true]) {
      const cam = isOrtho
        ? new THREE.OrthographicCamera(-2.4, 2.4, 2.4 * H / W, -2.4 * H / W, 0.1, 100)
        : new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
      for (const dWall of distsBehind) {
        for (const deg of anglesDeg) {
          const rad = deg * Math.PI / 180;
          const cDist = 3.5;
          cam.position.set(Math.sin(rad) * cDist, 0, Math.cos(rad) * cDist);
          cam.lookAt(0, 0, -dWall);
          cam.updateMatrixWorld(true);

          // 8a. Solid partition at z = 0
          const scSolid = new THREE.Scene();
          scSolid.background = new THREE.Color(0.02, 0.025, 0.04);
          const wall = new THREE.Mesh(new THREE.PlaneGeometry(24, 12), new THREE.MeshBasicMaterial({color: 0x26282e, side: THREE.DoubleSide}));
          scSolid.add(wall);
          renderer.render(scSolid, cam);
          const base = readAll(renderer);

          const glow = createBakedGlow({renderer, scene: scSolid, camera: cam});
          glow.setLamps([{id: 'p', position: [0, 0, -dWall], kind: 'point', radius: 0.10, walls: [[0, 0, dWall]]}]);
          glow.update('p', [255, 241, 201], 1.0);
          glow.warm(renderer, scSolid, cam);
          await waitLinked(glow);
          glow.beforeRender();
          renderer.render(scSolid, cam);
          const lit = readAll(renderer);
          let maxAdd255 = 0;
          for (let i = 0; i < lit.length; i += 4) {
            const a = Math.max(lit[i] - base[i], lit[i + 1] - base[i + 1], lit[i + 2] - base[i + 2]);
            if (a > maxAdd255) maxAdd255 = a;
          }
          if (maxAdd255 > worstWallLeak255) {
            worstWallLeak255 = maxAdd255;
            worstWallCase = `${isOrtho ? 'ortho' : 'persp'} d=${dWall} ang=${deg}`;
          }
          glow.dispose();

          // 8b. Same geometry through a doorway centered on the view ray's wall crossing
          const rayXAtWall = cam.position.x * (dWall / (cam.position.z + dWall));
          const scDoor = new THREE.Scene();
          scDoor.background = new THREE.Color(0.02, 0.025, 0.04);
          const doorHalf = 0.75;
          const mWall = new THREE.MeshBasicMaterial({color: 0x26282e, side: THREE.DoubleSide});
          const wL = new THREE.Mesh(new THREE.PlaneGeometry(12, 12), mWall);
          wL.position.set(rayXAtWall - doorHalf - 6, 0, 0);
          const wR = new THREE.Mesh(new THREE.PlaneGeometry(12, 12), mWall);
          wR.position.set(rayXAtWall + doorHalf + 6, 0, 0);
          // 0.3 m behind the lamp: the wall bound, interpolated over the sprite, must not push the halo behind it.
          const back = new THREE.Mesh(new THREE.PlaneGeometry(60, 12), mWall);
          back.position.set(0, 0, -dWall - 0.3);
          scDoor.add(wL, wR, back);
          renderer.render(scDoor, cam);
          const doorBase = readAll(renderer);

          const sumAdded = (buf) => {
            let s = 0;
            for (let i = 0; i < buf.length; i += 4) {
              s += Math.max(0, buf[i] - doorBase[i]) + Math.max(0, buf[i + 1] - doorBase[i + 1]) + Math.max(0, buf[i + 2] - doorBase[i + 2]);
            }
            return s;
          };

          const glowNoW = createBakedGlow({renderer, scene: scDoor, camera: cam});
          glowNoW.setLamps([{id: 'p', position: [0, 0, -dWall], kind: 'point', radius: 0.10}]);
          glowNoW.update('p', [255, 241, 201], 1.0);
          glowNoW.warm(renderer, scDoor, cam);
          await waitLinked(glowNoW);
          glowNoW.beforeRender();
          renderer.render(scDoor, cam);
          const sumNoW = sumAdded(readAll(renderer));
          glowNoW.dispose();

          const glowWithW = createBakedGlow({renderer, scene: scDoor, camera: cam});
          glowWithW.setLamps([{id: 'p', position: [0, 0, -dWall], kind: 'point', radius: 0.10, walls: [[0, 0, dWall]]}]);
          glowWithW.update('p', [255, 241, 201], 1.0);
          glowWithW.warm(renderer, scDoor, cam);
          await waitLinked(glowWithW);
          glowWithW.beforeRender();
          renderer.render(scDoor, cam);
          const sumWithW = sumAdded(readAll(renderer));
          glowWithW.dispose();

          const ratio = sumWithW / Math.max(sumNoW, 1);
          if (ratio < minDoorwayRatio) {
            minDoorwayRatio = ratio;
            worstDoorCase = `${isOrtho ? 'ortho' : 'persp'} d=${dWall} ang=${deg} (${sumWithW}/${sumNoW})`;
          }
        }
      }
    }

    // 8c. Lamp in a corner with two walls (z = 0 and x = 0, lamp at (-0.18, 0, -0.18))
    const scCorner = new THREE.Scene();
    scCorner.background = new THREE.Color(0.02, 0.025, 0.04);
    const cMat = new THREE.MeshBasicMaterial({color: 0x26282e, side: THREE.DoubleSide});
    const wZ = new THREE.Mesh(new THREE.PlaneGeometry(10, 8), cMat);
    wZ.position.set(-5, 0, 0);
    const wX = new THREE.Mesh(new THREE.PlaneGeometry(10, 8), cMat);
    wX.rotation.y = Math.PI / 2;
    wX.position.set(0, 0, -5);
    scCorner.add(wZ, wX);
    const camC = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camC.position.set(2.8, 0.2, 2.2);
    camC.lookAt(-0.18, 0, -0.18);
    camC.updateMatrixWorld(true);
    renderer.render(scCorner, camC);
    const cornerBase = readAll(renderer);
    const glowC = createBakedGlow({renderer, scene: scCorner, camera: camC});
    glowC.setLamps([{
      id: 'corner', position: [-0.18, 0, -0.18], kind: 'point', radius: 0.10,
      walls: [[0, 0, 0.18], [0.18, 0, 0]],
    }]);
    glowC.update('corner', [255, 241, 201], 1.0);
    glowC.warm(renderer, scCorner, camC);
    await waitLinked(glowC);
    glowC.beforeRender();
    renderer.render(scCorner, camC);
    const cornerLit = readAll(renderer);
    let cornerLeak255 = 0;
    for (let i = 0; i < cornerLit.length; i += 4) {
      const a = Math.max(cornerLit[i] - cornerBase[i], cornerLit[i + 1] - cornerBase[i + 1], cornerLit[i + 2] - cornerBase[i + 2]);
      if (a > cornerLeak255) cornerLeak255 = a;
    }
    glowC.dispose();

    // 8d. Camera on the lamp's side of walls: pixel-identical to no-walls (depth unchanged)
    const scSame = new THREE.Scene();
    scSame.background = new THREE.Color(0.02, 0.025, 0.04);
    const bulbSame = new THREE.Mesh(new THREE.SphereGeometry(0.10, 20, 14), new THREE.MeshBasicMaterial({color: 0x404044}));
    bulbSame.position.set(0, 0, -0.20);
    scSame.add(bulbSame);
    const camSame = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
    camSame.position.set(0, 0, -3.5);
    camSame.lookAt(0, 0, -0.20);
    camSame.updateMatrixWorld(true);
    const glowSameA = createBakedGlow({renderer, scene: scSame, camera: camSame});
    glowSameA.setLamps([{id: 's', position: [0, 0, -0.20], kind: 'point', radius: 0.10}]);
    glowSameA.update('s', [255, 241, 201], 1.0);
    glowSameA.warm(renderer, scSame, camSame);
    await waitLinked(glowSameA);
    glowSameA.beforeRender();
    renderer.render(scSame, camSame);
    const sameNoW = readAll(renderer);
    glowSameA.dispose();
    const glowSameB = createBakedGlow({renderer, scene: scSame, camera: camSame});
    glowSameB.setLamps([{id: 's', position: [0, 0, -0.20], kind: 'point', radius: 0.10, walls: [[0, 0, 0.20]]}]);
    glowSameB.update('s', [255, 241, 201], 1.0);
    glowSameB.warm(renderer, scSame, camSame);
    await waitLinked(glowSameB);
    glowSameB.beforeRender();
    renderer.render(scSame, camSame);
    const sameSideDiff = diffStats(readAll(renderer), sameNoW).maxDiff;
    glowSameB.dispose();

    // 8e. Orthographic view almost along the wall: rays start on both sides of it. The wall's face stays clean.
    const nearWall = new THREE.Scene();
    nearWall.background = new THREE.Color(0.02, 0.025, 0.04);
    nearWall.add(new THREE.Mesh(new THREE.PlaneGeometry(12, 12), new THREE.MeshBasicMaterial({color: 0x26282e, side: THREE.DoubleSide})));
    const camAlong = new THREE.OrthographicCamera(-0.5, 0.5, 0.5 * H / W, -0.5 * H / W, 0.1, 100);
    camAlong.position.set(2 * Math.sqrt(1 - 0.015 ** 2), 0, -0.04 + 2 * 0.015);
    camAlong.lookAt(0, 0, -0.04);
    camAlong.updateMatrixWorld(true);
    const litWith = async (sc, cam, position, walls) => {
      const glow = createBakedGlow({renderer, scene: sc, camera: cam});
      glow.setLamps([{id: 'a', position, kind: 'point', radius: 0.10, walls}]);
      glow.update('a', [255, 241, 201], 1.0);
      glow.warm(renderer, sc, cam);
      await waitLinked(glow);
      glow.beforeRender();
      renderer.render(sc, cam);
      const px = readAll(renderer);
      glow.dispose();
      return px;
    };
    renderer.render(nearWall, camAlong);
    const alongBase = readAll(renderer), alongLit = await litWith(nearWall, camAlong, [0, 0, -0.04], [[0, 0, 0.04]]);
    let alongLeak255 = 0, alongLampSide255 = 0;
    const startP = new THREE.Vector3();
    for (let x = 0; x < W; x++) {
      const startZ = startP.set((x + 0.5) / W * 2 - 1, 0, -1).unproject(camAlong).z;
      for (let y = 0; y < H; y++) {
        const i = (y * W + x) * 4, a = Math.max(alongLit[i] - alongBase[i], alongLit[i + 1] - alongBase[i + 1], alongLit[i + 2] - alongBase[i + 2]);
        if (startZ > 0.002) alongLeak255 = Math.max(alongLeak255, a);
        else if (startZ < -0.002) alongLampSide255 = Math.max(alongLampSide255, a);
      }
    }

    // 8f. Plan and elevation views: a wall exactly edge-on hides nothing, so its halo is not cut (walls at any plan angle).
    let edgeOnDiff = 0;
    const plan = new THREE.Scene();
    plan.background = new THREE.Color(0.02, 0.025, 0.04);
    const camPlan = new THREE.OrthographicCamera(-1.5, 1.5, 1.5 * H / W, -1.5 * H / W, 0.1, 100);
    for (const [pos, up] of [[[0, 6, 0], [0, 0, -1]], [[0, 0, 6], [0, 1, 0]]]) {
      camPlan.position.set(...pos); camPlan.up.set(...up); camPlan.lookAt(0, 0, 0); camPlan.updateMatrixWorld(true);
      const bare = await litWith(plan, camPlan, [0, 0, 0]);
      for (const deg of pos[1] ? [0, 30, 137, 250] : [0, 180]) {
        const c = Math.cos(deg * Math.PI / 180), s = Math.sin(deg * Math.PI / 180);
        edgeOnDiff = Math.max(edgeOnDiff, diffStats(await litWith(plan, camPlan, [0, 0, 0], [[0.2 * c, 0, 0.2 * s]]), bare).maxDiff);
      }
    }

    results.partitionWalls = {worstWallLeak255, worstWallCase, minDoorwayRatio, worstDoorCase, cornerLeak255, sameSideDiff,
      alongLeak255, alongLampSide255, edgeOnDiff};
  }

  // =========================================================================
  // GPU 9 (Item 6): Patches at grazing angles 80, 85, 87, 89 deg (ortho & persp)
  // No light on something 10 cm in front of the wall, smooth fade (no hard cut)
  // =========================================================================
  {
    const angles = [80, 85, 87, 89];
    let worstForeLeak255 = 0, worstForeCase = '';
    const curve = {persp: [], ortho: []};
    for (const isOrtho of [false, true]) {
      const cam = isOrtho
        ? new THREE.OrthographicCamera(-2.0, 2.0, 2.0 * H / W, -2.0 * H / W, -50, 100)
        : new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
      for (const deg of angles) {
        const rad = deg * Math.PI / 180;
        const dist = 8.0;
        cam.position.set(Math.sin(rad) * dist, 0, Math.cos(rad) * dist);
        cam.lookAt(0, 0, 0);
        cam.updateMatrixWorld(true);

        // 9a. Foreground blocker 10 cm in front of wall (2.5 m wide at z = 0.10, stays in front of camera)
        const scOcc = new THREE.Scene();
        scOcc.background = new THREE.Color(0.02, 0.025, 0.04);
        const wall = new THREE.Mesh(new THREE.PlaneGeometry(16, 8), new THREE.MeshBasicMaterial({color: 0x22242a, side: THREE.DoubleSide}));
        const fore = new THREE.Mesh(new THREE.PlaneGeometry(3.5, 4.0), new THREE.MeshBasicMaterial({color: 0x16181e, side: THREE.DoubleSide}));
        fore.position.set(0, 0, 0.10);
        scOcc.add(wall, fore);
        renderer.render(scOcc, cam);
        const occBase = readAll(renderer);

        const glowOcc = createBakedGlow({renderer, scene: scOcc, camera: cam});
        glowOcc.setLamps([{id: 'gp', kind: 'patch', position: [0, 0, 0], normal: [0, 0, 1], h: 0.25, e: [28, 22, 14]}]);
        glowOcc.update('gp', [255, 241, 201], 1.0);
        glowOcc.warm(renderer, scOcc, cam);
        await waitLinked(glowOcc);
        glowOcc.beforeRender();
        renderer.render(scOcc, cam);
        const occLit = readAll(renderer);
        // Check pixels covered by the foreground slab (center band around x = W/2, y = H/2)
        const pL = new THREE.Vector3(-1.5, 0, 0.10).project(cam), pR = new THREE.Vector3(1.5, 0, 0.10).project(cam);
        const x0 = Math.max(0, Math.ceil((Math.min(pL.x, pR.x) * 0.5 + 0.5) * W) + 2);
        const x1 = Math.min(W - 1, Math.floor((Math.max(pL.x, pR.x) * 0.5 + 0.5) * W) - 2);
        const y0 = Math.max(0, (H >> 1) - 60), y1 = Math.min(H - 1, (H >> 1) + 60);
        let leak255 = 0;
        for (let y = y0; y <= y1; y++) {
          for (let x = x0; x <= x1; x++) {
            const i = (y * W + x) * 4;
            const a = Math.max(occLit[i] - occBase[i], occLit[i + 1] - occBase[i + 1], occLit[i + 2] - occBase[i + 2]);
            if (a > leak255) leak255 = a;
          }
        }
        if (leak255 > worstForeLeak255) {
          worstForeLeak255 = leak255;
          worstForeCase = `${isOrtho ? 'ortho' : 'persp'} ang=${deg}`;
        }
        glowOcc.dispose();

        // 9b. Unoccluded wall patch brightness curve across 80, 85, 87, 89 deg
        const scOpen = new THREE.Scene();
        scOpen.background = new THREE.Color(0.02, 0.025, 0.04);
        scOpen.add(new THREE.Mesh(new THREE.PlaneGeometry(16, 8), new THREE.MeshBasicMaterial({color: 0x22242a, side: THREE.DoubleSide})));
        renderer.render(scOpen, cam);
        const openBase = readAll(renderer);
        const glowOpen = createBakedGlow({renderer, scene: scOpen, camera: cam});
        glowOpen.setLamps([{id: 'gp', kind: 'patch', position: [0, 0, 0], normal: [0, 0, 1], h: 0.25, e: [28, 22, 14]}]);
        glowOpen.update('gp', [255, 241, 201], 1.0);
        glowOpen.warm(renderer, scOpen, cam);
        await waitLinked(glowOpen);
        glowOpen.beforeRender();
        renderer.render(scOpen, cam);
        const openLit = readAll(renderer);
        let maxAdded = 0;
        for (let i = 0; i < openLit.length; i += 4) {
          const a = Math.max(openLit[i] - openBase[i], openLit[i + 1] - openBase[i + 1], openLit[i + 2] - openBase[i + 2]) / 255;
          if (a > maxAdded) maxAdded = a;
        }
        curve[isOrtho ? 'ortho' : 'persp'].push(maxAdded);
        glowOpen.dispose();
      }
    }
    results.grazingPatches = {worstForeLeak255, worstForeCase, curve};
  }

  // =========================================================================
  // GPU 10 (Item 7): Tiny target 2 px min pad must not exceed area cap
  // =========================================================================
  {
    const TW = 24, TH = 24;
    const rt = new THREE.WebGLRenderTarget(TW, TH);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0.02, 0.02, 0.03);
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
    camera.position.set(0, 0, 3);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld(true);

    const glow = createBakedGlow({renderer, scene, camera, maxScreenFraction: 0.015});
    glow.setLamps([
      {id: 'tiny_rect', position: [0, 0, 0], kind: 'area', u: [0.05, 0, 0], v: [0, 0.05, 0], normal: [0, 0, 1], radius: 0.02},
    ]);
    glow.warm(renderer, scene, camera);
    await waitLinked(glow);
    renderer.setRenderTarget(rt);
    renderer.render(scene, camera);
    const base = new Uint8Array(TW * TH * 4);
    renderer.readRenderTargetPixels(rt, 0, 0, TW, TH, base);

    glow.update('tiny_rect', [255, 241, 201], 1.0);
    glow.beforeRender();
    renderer.render(scene, camera);
    const lit = new Uint8Array(TW * TH * 4);
    renderer.readRenderTargetPixels(rt, 0, 0, TW, TH, lit);
    renderer.setRenderTarget(null);
    rt.dispose();
    glow.dispose();

    let litPx = 0;
    for (let i = 0; i < lit.length; i += 4) {
      if (Math.max(lit[i] - base[i], lit[i + 1] - base[i + 1], lit[i + 2] - base[i + 2]) > 2) litPx++;
    }
    // Area cap is 0.015 * 576 = 8.64 px^2; with 2px forced pad it would light ~25+ pixels!
    results.tinyTarget = {litPx, maxAllowedPx: 14};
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

    m100 = res['mixed100']
    assert m100['callsAllOff'] == 0, f'Expected 0 draws when all off: {m100}'
    assert m100['instances'] == 100, f'Expected 100 active instances (40 lamps + 60 patches): {m100}'
    assert m100['calls100'] == 1, f'Expected 1 draw for 100 lamps+patches: {m100}'
    assert m100['tris100'] == 100 * 8, f'Expected 800 triangles for 100 octagonal halos: {m100}'
    assert m100['linked'] is True and m100['programs'] == 1 and m100['textureUnits'] <= 1, f'Program/texture mismatch: {m100}'
    assert m100['newLinksOnChanges'] == 0, f'Light/exposure/camera/RT change compiled a new program: {m100}'

    wd = res['wallDepth']
    assert wd['behindMaxDiff'] == 0 and wd['behindChangedPx'] == 0, f'Lamp behind wall bled through: {wd}'
    assert wd['leftAdded'] > 0.05 and wd['rightAdded'] > 0.05, f'Lamp on wall too dim or missing: {wd}'
    assert wd['ratio'] > 0.70, f'Lamp on wall appears cut in half: {wd}'
    assert wd['patchBackMaxDiff'] == 0, f'Patch facing away added light: {wd}'
    assert wd['flatNear'] > 0.04 and wd['flatFar'] > 0.04 and wd['flatRatio'] > 0.65, f'Flat-angle wall cut the patch: {wd}'
    assert wd['onPillar'] < 0.005 and wd['besidePillar'] > 0.08, f'Pillar in front did not hide patch cleanly: {wd}'

    bp = res['bulbPost12']
    assert bp['minBulbAdded'] > 0.15, f'Halo missing over bulb (possible bite): {bp}'
    assert bp['maxBulbStep'] < 0.08, f'Hard step over bulb across 12 angles: {bp}'
    assert bp['maxPostStep'] < 0.08, f'Hard step down post across 12 angles: {bp}'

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

    es = res['exposureSync']
    assert es['litFirst'] > 0.25, f'Expected lit glow before exposure drop: {es}'
    assert es['darkMaxDiff'] == 0 and es['darkChangedPx'] == 0, f'Exposure drop did not hide glow on first frame: {es}'
    assert es['wokeFirst'] > 0.25, f'Exposure rise did not wake glow on first frame: {es}'
    assert es['glErr'] == 0, f'GL error on exposure-triggered growth: {es}'
    assert es['firstLampLit'] > 0.20 and es['lastLampLit'] > 0.20, f'17-lamp exposure growth missing lamps on first frame: {es}'

    pw = res['partitionWalls']
    assert pw['worstWallLeak255'] <= 1, f'Lamp leaked through partition ({pw["worstWallCase"]}): {pw}'
    assert pw['minDoorwayRatio'] >= 0.90, f'Doorway lamp lost too much light ({pw["worstDoorCase"]}): {pw}'
    assert pw['cornerLeak255'] <= 1, f'Corner lamp leaked through two walls: {pw}'
    assert pw['sameSideDiff'] == 0, f'Lamp-side view differed with walls: {pw}'
    assert pw['alongLeak255'] <= 1, f'Halo drawn on the face of a wall seen almost along it: {pw}'
    assert pw['alongLampSide255'] > 20, f'Lamp in plain view lost its halo beside that wall: {pw}'
    assert pw['edgeOnDiff'] <= 1, f'Plan or elevation view cut the halo at an edge-on wall: {pw}'

    gp = res['grazingPatches']
    assert gp['worstForeLeak255'] <= 1, f'Grazing patch leaked onto 10 cm foreground ({gp["worstForeCase"]}): {gp}'
    for mode in ('persp', 'ortho'):
        c = gp['curve'][mode]
        assert c[0] > 0.08, f'{mode} 80 deg patch should still be visible: {c}'
        assert c[3] < 0.02, f'{mode} 89 deg patch should be faded out: {c}'
        assert c[0] >= c[1] - 0.02 and c[1] >= c[2] - 0.02 and c[2] >= c[3] - 0.01, f'{mode} grazing fade not smooth/monotonic: {c}'
        assert c[2] < c[0] * 0.75, f'{mode} 87 deg should already be fading smoothly (no hard cut): {c}'

    tt = res['tinyTarget']
    assert tt['litPx'] <= tt['maxAllowedPx'], f'Tiny target 2 px min pad exceeded area cap: {tt}'

    print('WebGL2 GPU glow tests passed:', json.dumps({
        'mixed100Calls': m100['calls100'],
        'mixed100Tris': m100['tris100'],
        'newLinksOnChanges': m100['newLinksOnChanges'],
        'wallSymmetryRatio': round(wd['ratio'], 3),
        'patchFlatRatio': round(wd['flatRatio'], 3),
        'patchOcclusion': [round(wd['onPillar'], 4), round(wd['besidePillar'], 3)],
        'bulbPost12Steps': [round(bp['maxBulbStep'], 4), round(bp['maxPostStep'], 4)],
        'closeUpFrac': round(sl['changedFrac'], 4),
        'contextRecovered': round(cl['afterRestore'], 3),
        'partitionLeak255': pw['worstWallLeak255'],
        'doorwayMinRatio': round(pw['minDoorwayRatio'], 3),
        'cornerLeak255': pw['cornerLeak255'],
        'alongWall255': [pw['alongLeak255'], pw['alongLampSide255']],
        'edgeOnDiff': pw['edgeOnDiff'],
        'grazingForeLeak255': gp['worstForeLeak255'],
        'tinyTargetPx': tt['litPx'],
    }))


if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    run(NODE_SCRIPT)
    run_node_gc()
    run_gpu()
