"""Exercise Baked plant lighting, surface capture, frame integration, and WebGL2 shading."""
import http.server
import json
import socketserver
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

from test_twin_baked_layout_js import ROOT, run
from test_twin_seasons_js import CENSUS_PREFIX
from twin_editor_dom import run_node

NODE_SCRIPT = r"""
const {
    createBakedPlants,
    evaluateBakedPlantLight,
    BAKED_PLANT_PARAMS,
    isBakedPlantCard,
} = await baked('plants');
const {createBakedFrame} = await baked('frame');
const {daylightLook} = await baked('daylight');
const {plantCardPlane} = await import(file('static/twin/plant_card_geometry.js'));
const {handCardGeometry} = await import(file('static/twin/hand_plant_scene.js'));
const {installSeasons} = await import(file('static/twin/sky/seasons.js'));
const {installStageHaze} = await import(file('static/twin/sky/stage_haze.js'));

const approx = (a, b, tol = 1e-5, msg = '') => {
    assert.ok(Math.abs(a - b) <= tol, `${msg}: got ${a}, expected ${b} (tol ${tol})`);
};

// 1. Exact worked-out self-shadow, fill, backlighting, external shade, and bare-branch numbers
{
    const P = BAKED_PLANT_PARAMS;
    const sunDir = [0, 0.6, 0.8]; // unit vector: 0.36 + 0.64 = 1.0
    const sunRgb = [2.0, 1.8, 1.5];
    const fillTop = [0.4, 0.5, 0.7];
    const fillSide = [0.3, 0.35, 0.4];
    const fillBottom = [0.2, 0.18, 0.14];
    const radius = 2.0, halfHeight = 3.0;
    const radiusSq = radius * radius;
    // Along sunDir = (0, 0.6, 0.8): across = 0.8, vertical = 0.6.
    // halfHeight * across = 2.4 > radius * vertical = 1.2 -> horizontal supporting plane wins.
    // Crown diameter along sun = 2 * radius / across = 5.0 m.
    const crownSpan = 2 * radius / 0.8;

    // Case A: Sunlit outer rim at (0, 0, +2.0), outward normal = sunDir, openness = 1.0
    const rim = evaluateBakedPlantLight({
        normal: sunDir, openness: 1.0,
        cardPos: [0, 0, 2.0], radiusSq, halfHeight,
        sunDir, sunRgb, fillTop, fillSide, fillBottom,
        viewRay: [0, 0, -1], extSun: 1.0, bare: false,
    });
    // Exit distance (minus 0.05 margin) = (2.0 - 2.0) / 0.8 = 0 -> pathNorm = 0, cluster = 0 -> selfShadow = 1.0
    approx(rim.selfShadow, 1.0, 1e-5, 'outer sunlit rim selfShadow');
    // N.y = 0.6 -> fill = mix(fillSide, fillTop, 0.6) * fillScale
    for (let c = 0; c < 3; c++) {
        const expectedFill = (fillSide[c] + (fillTop[c] - fillSide[c]) * 0.6) * P.fillScale;
        const expectedDirect = sunRgb[c] * P.sunScale;
        approx(rim.fill[c], expectedFill, 1e-5, `rim fill[${c}]`);
        approx(rim.direct[c], expectedDirect, 1e-5, `rim direct[${c}]`);
        approx(rim.backlit[c], 0, 1e-5, `front-lit rim backlit[${c}]`);
        approx(rim.total[c], expectedFill + expectedDirect, 1e-5, `rim total[${c}]`);
    }

    // Case B: Deep inside center (0, 0, 0), upward normal (0, 1, 0), openness = 0.2
    const inner = evaluateBakedPlantLight({
        normal: [0, 1, 0], openness: 0.2,
        cardPos: [0, 0, 0], radiusSq, halfHeight,
        sunDir, sunRgb, fillTop, fillSide, fillBottom,
        viewRay: [0, 0, -1], extSun: 1.0, bare: false,
    });
    const pathCenter = (radius / 0.8) / crownSpan; // 0.5
    const cavityInner = Math.max(0, (P.clusterKnee - 0.2) / P.clusterKnee);
    const expectedInnerSS = Math.exp(-(pathCenter * P.crownDepth + cavityInner * P.clusterDepth) * P.extinction);
    approx(inner.selfShadow, expectedInnerSS, 1e-5, 'inner selfShadow');
    const expectedFillOpen = (P.fillFloor + (1 - P.fillFloor) * 0.2) * P.fillScale;
    for (let c = 0; c < 3; c++) {
        approx(inner.fill[c], fillTop[c] * expectedFillOpen, 1e-5, `inner fill[${c}]`);
        approx(inner.direct[c], sunRgb[c] * P.sunScale * 0.6 * expectedInnerSS, 1e-5, `inner direct[${c}]`);
    }
    assert.ok(inner.total[1] < rim.total[1] * 0.45, 'deep interior is substantially darker than sunlit rim');

    // Case C: Underside facing down (0, -1, 0), openness = 0.5, sun from above -> uses fillBottom
    const under = evaluateBakedPlantLight({
        normal: [0, -1, 0], openness: 0.5,
        cardPos: [0, -1.5, 0], radiusSq, halfHeight,
        sunDir, sunRgb, fillTop, fillSide, fillBottom,
        viewRay: [0, 0, -1], extSun: 1.0, bare: false,
    });
    const underFillOpen = (P.fillFloor + (1 - P.fillFloor) * 0.5) * P.fillScale;
    for (let c = 0; c < 3; c++) {
        approx(under.direct[c], 0, 1e-5, `underside direct[${c}]`);
        approx(under.fill[c], fillBottom[c] * underFillOpen, 1e-5, `underside fill[${c}]`);
    }

    // Case D: Backlit thin outer leaf (viewRay aligned with sunDir, normal facing viewer -sunDir)
    const back = evaluateBakedPlantLight({
        normal: [0, -0.6, -0.8], openness: 0.9,
        cardPos: [0, 0, 1.0], radiusSq, halfHeight,
        sunDir, sunRgb, fillTop, fillSide, fillBottom,
        viewRay: sunDir, extSun: 1.0, bare: false,
    });
    const backBlocked = evaluateBakedPlantLight({
        normal: [0, -0.6, -0.8], openness: 0.9,
        cardPos: [0, 0, 1.0], radiusSq, halfHeight,
        sunDir, sunRgb, fillTop, fillSide, fillBottom,
        viewRay: sunDir, extSun: 0.0, bare: false,
    });
    const backBare = evaluateBakedPlantLight({
        normal: [0, -0.6, -0.8], openness: 0.9,
        cardPos: [0, 0, 1.0], radiusSq, halfHeight,
        sunDir, sunRgb, fillTop, fillSide, fillBottom,
        viewRay: sunDir, extSun: 1.0, bare: true,
    });
    assert.ok(back.backlit[1] > 0.02 && back.backlit[1] < sunRgb[1] * 0.3,
        `backlighting must be present and subtle, got ${back.backlit[1]}`);
    approx(backBlocked.backlit[1], 0, 1e-6, 'external shade blocks backlighting');
    approx(backBare.backlit[1], 0, 1e-6, 'bare winter branches do not transmit leaf backlight');

    // Case E: External shade scales direct sun without changing fill
    const shaded = evaluateBakedPlantLight({
        normal: sunDir, openness: 1.0,
        cardPos: [0, 0, 2.0], radiusSq, halfHeight,
        sunDir, sunRgb, fillTop, fillSide, fillBottom,
        viewRay: [0, 0, -1], extSun: 0.25, bare: false,
    });
    for (let c = 0; c < 3; c++) {
        approx(shaded.direct[c], rim.direct[c] * 0.25, 1e-5, `extSun direct[${c}]`);
        approx(shaded.fill[c], rim.fill[c], 1e-5, `extSun leaves fill unchanged[${c}]`);
    }

    // Case F: Bare branches receive less self-shadow attenuation than dense leaves
    const bareCenter = evaluateBakedPlantLight({
        normal: [0, 1, 0], openness: 0.8,
        cardPos: [0, 0, 0], radiusSq, halfHeight,
        sunDir, sunRgb, fillTop, fillSide, fillBottom,
        viewRay: [0, 0, -1], extSun: 1.0, bare: true,
    });
    assert.ok(bareCenter.selfShadow > inner.selfShadow, 'bare branches self-shadow less than leafy crown');
}

// 2. setLight updates uniforms only (no recompile); apply/restore leaves scene intact;
//    frame integration preserves draw count and shared draws
{
    const scene = new THREE.Scene();
    const seasons = installSeasons(scene);
    const haze = installStageHaze(scene);

    const makeTex = (r, g, b, a) => {
        const t = new THREE.DataTexture(new Uint8Array([r, g, b, a]), 1, 1, THREE.RGBAFormat);
        t.needsUpdate = true;
        return t;
    };
    const colorMap = makeTex(80, 140, 55, 255);
    const surfaceMap = makeTex(128, 220, 210, 255);

    const instMat = new THREE.MeshStandardMaterial({
        name: 'plant card: Oak Medium', map: colorMap, alphaTest: 0.45, side: THREE.DoubleSide, roughness: 1,
    });
    instMat.defines = {PLANT_CARD_INSTANCING: 1};
    instMat.userData.seasonCardAtlas = 2;
    instMat.userData.seasonFoliage = 'card';
    instMat.userData.plantSurfaceMap = surfaceMap;
    instMat.userData.plantCrownCenterFrac = 0.62;

    const instGeo = handCardGeometry(0.75);
    const instMesh = new THREE.InstancedMesh(instGeo, instMat, 3);
    instGeo.setAttribute('plantSeason', new THREE.InstancedBufferAttribute(
        new Float32Array([0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.1, 0.2]), 3,
    ));
    const dummy = new THREE.Object3D();
    for (let i = 0; i < 3; i++) {
        dummy.position.set(i * 4, 0, 0);
        dummy.scale.setScalar(6);
        dummy.updateMatrix();
        instMesh.setMatrixAt(i, dummy.matrix);
    }
    scene.add(instMesh);

    const bedMat = new THREE.MeshStandardMaterial({
        name: 'plant card: Bush 1', map: colorMap, alphaTest: 0.45, side: THREE.DoubleSide, roughness: 1,
    });
    bedMat.userData.seasonCardAtlas = 0;
    bedMat.userData.seasonFoliage = 'card';
    bedMat.userData.plantSurfaceMap = surfaceMap;
    const bedGeo = plantCardPlane(1.5, 1.5, 0);
    bedGeo.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute([0.2, 0.5, 0.2, 0.5, 0.2, 0.5, 0.2, 0.5], 2));
    const bedMesh = new THREE.Mesh(bedGeo, bedMat);
    bedMesh.position.set(0, 0, 5);
    scene.add(bedMesh);

    // Non-card mesh must stay untouched
    const rock = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({color: 0x888888}));
    scene.add(rock);

    seasons.prepare(scene);
    haze.prepare(scene);

    assert.equal(isBakedPlantCard(instMesh), true);
    assert.equal(isBakedPlantCard(bedMesh), true);
    assert.equal(isBakedPlantCard(rock), false);

    // Snapshot every material, geometry, attribute list, layer, and flag before apply()
    const snapshot = () => [instMesh, bedMesh, rock].map(m => ({
        material: m.material,
        geometry: m.geometry,
        attrs: Object.keys(m.geometry.attributes).sort(),
        mask: m.layers.mask,
        visible: m.visible,
        castShadow: m.castShadow,
        receiveShadow: m.receiveShadow,
        renderOrder: m.renderOrder,
        userDataKeys: Object.keys(m.userData).sort(),
    }));
    const before = snapshot();

    const plants = createBakedPlants({renderer: {}, scene});
    plants.apply();

    assert.notEqual(instMesh.material, instMat, 'instanced plant card gets baked plant material');
    assert.notEqual(bedMesh.material, bedMat, 'bed plant card gets baked plant material');
    assert.equal(rock.material, before[2].material, 'non-plant mesh stays untouched');
    assert.equal(instMesh.material.userData.bakedPlant, true);
    assert.ok(instGeo.attributes.plantSunShade, 'instanced geometry receives per-instance shade attribute');
    assert.equal(instGeo.attributes.plantSunShade.count, 3);
    assert.equal(bedGeo.attributes.plantSunShade.count, bedGeo.attributes.position.count);

    const stats = plants.stats();
    assert.equal(stats.meshes, 2);
    assert.equal(stats.materials, 2);
    assert.equal(stats.crowns, 4, '3 instanced trees + 1 bed shrub = 4 crowns');
    assert.ok(stats.textureUnits <= 2, `textureUnits must be <= 2, got ${stats.textureUnits}`);

    // Verify shader compile produces valid GLSL reusing cardSurfacePatch and setLight causes zero recompiles
    const shader = {...THREE.ShaderLib.basic, uniforms: {}};
    instMesh.material.onBeforeCompile(shader);
    assert.ok(shader.fragmentShader.includes('plantMipAlpha('), 'reuses cardSurfacePatch mip alpha');
    assert.ok(shader.fragmentShader.includes('seasonCardBare'), 'reuses cardFoliagePatch bare half');
    assert.ok(shader.fragmentShader.includes('plantCardExitDistance('), 'reuses plantCardExitDistance');
    assert.ok(shader.fragmentShader.includes('plantSurfaceMap'), 'samples captured surface map');

    const keyBefore = instMesh.material.customProgramCacheKey();
    const versionBefore = instMesh.material.version;
    const lookA = daylightLook({
        look: {sun: 7, sunClear: 7, sunColor: [1, 0.94, 0.83], ambient: 0.5, environment: 0.4,
            skyFill: [0.6, 0.75, 1], groundFill: [0.4, 0.35, 0.28]},
        sunDirection: [0.5, 0.8, 0.3],
        skyIrradiance: {top: [0.3, 0.4, 0.6], side: [0.25, 0.28, 0.32], bottom: [0.15, 0.14, 0.12]},
    });
    const lookB = daylightLook({
        look: {sun: 2, sunClear: 2, sunColor: [1, 0.6, 0.3], ambient: 0.3, environment: 0.2,
            skyFill: [0.4, 0.45, 0.6], groundFill: [0.2, 0.18, 0.15]},
        sunDirection: [-0.8, 0.2, 0.5],
        skyIrradiance: {top: [0.15, 0.18, 0.25], side: [0.12, 0.12, 0.14], bottom: [0.08, 0.07, 0.06]},
    });
    plants.setLight(lookA);
    const dirA = shader.uniforms.bakedPlantSunDir.value.clone();
    plants.setLight(lookB);
    const dirB = shader.uniforms.bakedPlantSunDir.value.clone();
    assert.notEqual(dirA.x, dirB.x, 'setLight updates sun direction uniform in place');
    assert.equal(instMesh.material.customProgramCacheKey(), keyBefore, 'setLight must not change program key');
    assert.equal(instMesh.material.version, versionBefore, 'setLight must not trigger material recompile');

    // Verify setCrownSun writes external shade into attributes
    const crowns = plants.crowns();
    assert.equal(crowns.length, 4);
    const sunVis = new Uint8Array(4 * 4);
    sunVis.set([51, 102, 255, 255], 0); // plant 0: 0.2, 0.4, 1.0
    sunVis.set([255, 255, 255, 255], 4);
    sunVis.set([0, 0, 128, 255], 8);
    sunVis.set([128, 128, 128, 255], 12);
    plants.setCrownSun(sunVis);
    approx(instGeo.attributes.plantSunShade.getX(0), 51 / 255, 1e-4, 'crown 0 low');
    approx(instGeo.attributes.plantSunShade.getY(0), 102 / 255, 1e-4, 'crown 0 mid');
    approx(instGeo.attributes.plantSunShade.getZ(0), 1.0, 1e-4, 'crown 0 top');
    approx(bedGeo.attributes.plantSunShade.getX(0), 128 / 255, 1e-4, 'bed crown low');

    // Restore must put every material, geometry, attribute, layer, and flag back
    plants.restore();
    assert.deepEqual(snapshot(), before, 'restore leaves every material, geometry, attribute and flag as it was');
    plants.dispose();

    // Verify createBakedFrame hooks createBakedPlants in, preserves draw count, and restores cleanly
    const manifest = {page: 64, pages: 1, vertexPages: 0, models: [], layers: []};
    const sum = {texture: new THREE.DataArrayTexture()};
    let attachedPlants = null;
    const fakeDaylight = {setPlants(p) { attachedPlants = p; }};
    const frame = createBakedFrame({
        renderer: {}, scene, plan: {}, manifest, points: new Map(), sum, daylight: fakeDaylight,
    });
    await frame.apply();
    assert.equal(instMesh.material.userData.bakedPlant, true, 'frame.apply upgrades plant cards');
    assert.equal(bedMesh.material.userData.bakedPlant, true, 'frame.apply upgrades bed cards');
    assert.ok(attachedPlants, 'frame.apply wires plants to daylight');
    const fStats = frame.stats();
    assert.equal(fStats.color.draws, fStats.before.draws, 'draw count must not rise');
    assert.equal(fStats.low['seasonal plant cards or foliage'] || 0, 0, 'baked plant cards are not left to Low');
    frame.setLight(lookA);
    frame.restore();
    assert.equal(attachedPlants, null, 'frame.restore detaches plants from daylight');
    assert.deepEqual(snapshot(), before, 'frame.restore puts every plant card back');
    frame.dispose();

    colorMap.dispose();
    surfaceMap.dispose();
    instGeo.dispose();
    bedGeo.dispose();
    instMat.dispose();
    bedMat.dispose();
}
console.log('Node baked plant lighting, uniform and frame checks passed');
"""

TIER_CAPTURE_SCRIPT = CENSUS_PREFIX.replace(
    "const THREE=await import('three');",
    "const THREE=await import('three');\n"
    "globalThis.fetch = async () => new Response('{}', {status:404});\n"
    "THREE.TextureLoader.prototype.load = function(url, done) {\n"
    "  const texture = new THREE.Texture({width:16, height:16});\n"
    "  queueMicrotask(() => done?.(texture));\n"
    "  return texture;\n"
    "};\n",
    1,
) + r"""
const {buildYard} = await import(file('static/twin/twin_yard.js'));
const {disposeObject} = await import(file('static/twin/twin_library.js'));

const plan = {
    buildings: [],
    site: {
        lot: [[-30, -30], [30, -30], [30, 30], [-30, 30]],
        planting: [
            {id: 'oak-1', preset: 'Oak Medium', at: [0, 0], height: 22, seed: 1},
            {id: 'pine-1', preset: 'Pine Medium', at: [14, 0], height: 24, seed: 2},
        ],
    },
};
const kit = {materials: {}};
const release = root => disposeObject(root, {skipMaterials: root.userData.releasePlants()});
const cardMaterials = root => {
    const out = new Set();
    root.traverse(o => {
        if (o.isMesh && o.material?.name?.startsWith('plant card:')) out.add(o.material);
    });
    return [...out];
};

// Low, Medium, High, Max must NOT capture or load the second surface texture
for (const tier of ['low', 'medium', 'high', 'max']) {
    const renderer = new Renderer();
    const {group} = await buildYard(plan, kit, tier, {viewing: true, renderer, canPrebake: () => false});
    await Promise.all(group.children.map(o => o.userData.ensureBedPlantCards?.()));
    const mats = cardMaterials(group);
    if (tier === 'low') assert.ok(mats.length >= 2, 'low builds plant cards');
    for (const m of mats) {
        assert.equal(m.userData.plantSurfaceMap, undefined, `${tier} must not capture plantSurfaceMap`);
        assert.equal(m.userData.plantTopShadowMap, undefined, `${tier} must not capture plantTopShadowMap`);
    }
    release(group);
}

// Baked tier (bakedPlantCards: true) DOES capture plantSurfaceMap and plantTopShadowMap
{
    const renderer = new Renderer();
    const {group} = await buildYard(plan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    const mats = cardMaterials(group);
    assert.ok(mats.length >= 2, 'baked captures plant cards');
    for (const m of mats) {
        assert.ok(m.userData.plantSurfaceMap?.isTexture, 'baked captures plantSurfaceMap');
        assert.ok(m.userData.plantTopShadowMap?.isTexture, 'baked captures plantTopShadowMap');
        assert.ok(Number.isFinite(m.userData.plantCrownCenterFrac), 'baked records crown center height');
    }
    let surfaceDisposed = 0, topDisposed = 0;
    for (const m of mats) {
        m.userData.plantSurfaceMap.addEventListener('dispose', () => surfaceDisposed++);
        m.userData.plantTopShadowMap.addEventListener('dispose', () => topDisposed++);
    }
    release(group);
    assert.equal(surfaceDisposed, mats.length, 'releasePlants disposes plantSurfaceMap');
    assert.equal(topDisposed, mats.length, 'releasePlants disposes plantTopShadowMap');
}
console.log('Node tier capture isolation checks passed');
process.exit(0);
"""

BROWSER_HTML = r"""<!DOCTYPE html>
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
</head><body><canvas id="c" width="512" height="384"></canvas>
<script type="module">
import * as THREE from 'three';
import {buildYard} from '/twin/twin_yard.js';
import {createBakedPlants} from '/twin/baked/plants.js';
import {createDaylight, daylightLook} from '/twin/baked/daylight.js';
import {installSeasons, seasonState} from '/twin/sky/seasons.js';
import {lookAt} from '/twin/sky/look.js';

const FT = 0.3048;

function sampleRegion(renderer, scene, camera, target, rect) {
    renderer.setRenderTarget(target);
    renderer.setClearColor(0x000000, 0);
    renderer.clear(true, true, true);
    renderer.render(scene, camera);
    const w = target.width, h = target.height;
    const buf = new Uint8Array(w * h * 4);
    renderer.readRenderTargetPixels(target, 0, 0, w, h, buf);
    renderer.setRenderTarget(null);
    let r = 0, g = 0, b = 0, luma = 0, count = 0;
    const lumas = [];
    for (let y = rect.y0; y < rect.y1; y++) {
        for (let x = rect.x0; x < rect.x1; x++) {
            const i = (y * w + x) * 4;
            if (buf[i + 3] < 200) continue;
            const cr = buf[i] / 255, cg = buf[i + 1] / 255, cb = buf[i + 2] / 255;
            const yVal = 0.2126 * cr + 0.7152 * cg + 0.0722 * cb;
            r += cr; g += cg; b += cb; luma += yVal; count++;
            lumas.push(yVal);
        }
    }
    lumas.sort((a, b) => a - b);
    return {
        count,
        r: count ? r / count : 0,
        g: count ? g / count : 0,
        b: count ? b / count : 0,
        luma: count ? luma / count : 0,
        p10: count ? lumas[Math.floor(count * 0.1)] : 0,
        p90: count ? lumas[Math.floor(count * 0.9)] : 0,
    };
}

async function drainDaylight(dl) {
    for (let i = 0; i < 120; i++) {
        const more = dl.step({still: true});
        await new Promise(r => setTimeout(r, 0));
        if (!more && dl.settled) return;
    }
    throw new Error('Daylight did not settle');
}

window.runBrowserPlantTests = async function() {
    const canvas = document.getElementById('c');
    const renderer = new THREE.WebGLRenderer({canvas, antialias: false, alpha: true});
    renderer.setSize(512, 384, false);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.0;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    const gl = renderer.getContext();

    // 1. Single deciduous Oak Medium centered at origin for sunlit-vs-shaded side,
    //    inner-vs-rim, season transitions, and sampler count verification.
    const singlePlan = {
        buildings: [],
        site: {
            lot: [[-40, -40], [40, -40], [40, 40], [-40, 40]],
            planting: [{id: 'oak-solo', preset: 'Oak Medium', at: [0, 0], height: 22, seed: 3}],
        },
    };
    const kit = {materials: {}};
    const singleScene = new THREE.Scene();
    const {group: soloYard} = await buildYard(singlePlan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    // Hide ground so only the tree pixels have alpha > 0
    for (const child of soloYard.children) {
        if (child.userData.yardPart !== 'plants') child.visible = false;
    }
    soloYard.scale.setScalar(FT);
    singleScene.add(soloYard);
    const seasons = installSeasons(singleScene);
    seasons.prepare(singleScene);

    const plants = createBakedPlants({renderer, scene: singleScene});
    plants.apply();

    // Side sun from +X (right side of image), 30 deg elevation
    const el = 30 * Math.PI / 180;
    const sunDir = [Math.cos(el), Math.sin(el), 0.15];
    const len = Math.hypot(...sunDir);
    sunDir[0] /= len; sunDir[1] /= len; sunDir[2] /= len;
    const skyLook = lookAt(30, {altitude: -1, fraction: 0}, {
        shadows: true, overcast: 0, sunTransmittance: 1,
        zenith: [0.35, 0.55, 0.95], ground: [0.42, 0.38, 0.30],
    });
    const dlLook = daylightLook({
        look: skyLook, sunDirection: sunDir, share: 1,
        skyIrradiance: {top: [0.32, 0.42, 0.62], side: [0.24, 0.27, 0.32], bottom: [0.14, 0.13, 0.10]},
    });
    plants.setLight(dlLook);
    seasons.update(seasonState(new Date(), 40, {}, {preview: 'summer'}));

    const cam = new THREE.PerspectiveCamera(35, 512 / 384, 0.1, 100);
    cam.position.set(0, 4.2, 13.0);
    cam.lookAt(0, 3.8, 0);
    cam.updateMatrixWorld(true);

    const rt = new THREE.WebGLRenderTarget(512, 384, {format: THREE.RGBAFormat, type: THREE.UnsignedByteType});
    const rightSide = sampleRegion(renderer, singleScene, cam, rt, {x0: 270, x1: 380, y0: 150, y1: 310});
    const leftSide = sampleRegion(renderer, singleScene, cam, rt, {x0: 130, x1: 242, y0: 150, y1: 310});
    const outerRim = sampleRegion(renderer, singleScene, cam, rt, {x0: 285, x1: 365, y0: 215, y1: 315});
    const innerCore = sampleRegion(renderer, singleScene, cam, rt, {x0: 230, x1: 282, y0: 145, y1: 210});
    const summerWhole = sampleRegion(renderer, singleScene, cam, rt, {x0: 120, x1: 392, y0: 80, y1: 340});

    // Check active GLSL sampler count on the compiled baked plant program(s)
    let maxSamplers = 0, bakedProgramsFound = 0;
    const programs = renderer.info.programs || [];
    for (const prog of programs) {
        if (!prog?.program || !String(prog.cacheKey || '').includes('baked-plant')) continue;
        bakedProgramsFound++;
        const nUniforms = gl.getProgramParameter(prog.program, gl.ACTIVE_UNIFORMS);
        let samplers = 0;
        for (let u = 0; u < nUniforms; u++) {
            const info = gl.getActiveUniform(prog.program, u);
            if (info && (info.type === gl.SAMPLER_2D || info.type === gl.SAMPLER_2D_ARRAY || info.type === gl.SAMPLER_CUBE)) {
                samplers++;
            }
        }
        if (samplers > maxSamplers) maxSamplers = samplers;
    }

    // Autumn and winter checks (must change pixels with zero new programs)
    const programsBeforeSeason = (renderer.info.programs || []).length;
    seasons.update(seasonState(new Date(), 40, {}, {preview: 'autumn'}));
    const autumnWhole = sampleRegion(renderer, singleScene, cam, rt, {x0: 120, x1: 392, y0: 80, y1: 340});
    seasons.update(seasonState(new Date(), 40, {}, {preview: 'winter'}));
    const winterWhole = sampleRegion(renderer, singleScene, cam, rt, {x0: 120, x1: 392, y0: 80, y1: 340});
    const programsAfterSeason = (renderer.info.programs || []).length;

    const soloStats = plants.stats();
    plants.dispose();
    soloYard.userData.releasePlants?.();

    // 2. Two trees in a row along the sun direction: tree behind gets less sun from daylight redraw
    const pairPlan = {
        buildings: [],
        site: {
            lot: [[-50, -50], [50, -50], [50, 50], [-50, 50]],
            planting: [
                {id: 'front-tree', preset: 'Oak Large', at: [12, 0], height: 28, seed: 4},
                {id: 'back-tree', preset: 'Oak Medium', at: [-4, 0], height: 22, seed: 5},
            ],
        },
    };
    const pairScene = new THREE.Scene();
    const {group: pairYard} = await buildYard(pairPlan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    for (const child of pairYard.children) {
        if (child.userData.yardPart !== 'plants') child.visible = false;
    }
    pairYard.scale.setScalar(FT);
    pairScene.add(pairYard);
    // Add a small dummy ground receiver chart so daylight has a receiver box covering both trees
    const groundGeo = new THREE.PlaneGeometry(30, 30);
    groundGeo.rotateX(-Math.PI / 2);
    groundGeo.setAttribute('uv3', new THREE.Float32BufferAttribute([0.1,0.1, 0.9,0.1, 0.1,0.9, 0.9,0.9], 2));
    groundGeo.setAttribute('lmLightPage', new THREE.Float32BufferAttribute([0,0,0,0], 1));
    const groundMesh = new THREE.Mesh(groundGeo, new THREE.MeshStandardMaterial({color: 0x557744}));
    groundMesh.visible = false;
    pairScene.add(groundMesh);

    const pairSeasons = installSeasons(pairScene);
    pairSeasons.prepare(pairScene);
    const pairPlants = createBakedPlants({renderer, scene: pairScene});
    pairPlants.apply();

    // Sun from +X at 22 deg: front-tree at +12 ft casts shadow directly onto back-tree at -4 ft
    const lowEl = 22 * Math.PI / 180;
    const pairSunDir = [Math.cos(lowEl), Math.sin(lowEl), 0];
    const pairLook = daylightLook({
        look: lookAt(22, {altitude: -1, fraction: 0}, {
            shadows: true, overcast: 0, sunTransmittance: 1,
            zenith: [0.35, 0.55, 0.95], ground: [0.42, 0.38, 0.30],
        }),
        sunDirection: pairSunDir,
        share: 1,
        skyIrradiance: {top: [0.3, 0.4, 0.6], side: [0.22, 0.25, 0.3], bottom: [0.12, 0.11, 0.09]},
    });
    pairPlants.setLight(pairLook);

    const dl = createDaylight({
        renderer, scene: pairScene, plan: pairPlan,
        manifest: {page: 64, pages: 1, vertexPages: 0, models: [], layers: []},
        shadowSize: 1024,
        plants: pairPlants,
    });
    dl.update(pairLook);
    await drainDaylight(dl);

    const pairCrowns = pairPlants.crowns();
    // Inspect written plantSunShade attribute for front (+X) vs back (-X) tree
    const shadeByX = pairCrowns.map(c => ({x: c.center[0], sun: c.lastSun ? [...c.lastSun] : [1, 1, 1]}))
        .sort((a, b) => a.x - b.x);

    // Also render both trees and compare mean brightness of back-tree vs front-tree
    const pairCam = new THREE.PerspectiveCamera(35, 512 / 384, 0.1, 120);
    pairCam.position.set(1.2, 5.5, 18.0);
    pairCam.lookAt(1.2, 3.8, 0);
    pairCam.updateMatrixWorld(true);
    const backPixels = sampleRegion(renderer, pairScene, pairCam, rt, {x0: 100, x1: 230, y0: 110, y1: 290});
    const frontPixels = sampleRegion(renderer, pairScene, pairCam, rt, {x0: 270, x1: 420, y0: 110, y1: 310});

    const glError = gl.getError();
    dl.dispose();
    pairPlants.dispose();
    pairYard.userData.releasePlants?.();
    rt.dispose();
    renderer.dispose();

    return {
        rightSide, leftSide, outerRim, innerCore,
        summerWhole, autumnWhole, winterWhole,
        maxSamplers, bakedProgramsFound, soloStats,
        programsBeforeSeason, programsAfterSeason,
        shadeByX, backPixels, frontPixels,
        glError,
    };
};
</script></body></html>
"""


def run_browser():
    static_dir = ROOT / 'static'

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(static_dir), **kwargs)

        def do_GET(self):
            if self.path == '/test_baked_plants.html':
                data = BROWSER_HTML.encode('utf-8')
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
                page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
                page.goto(f'http://127.0.0.1:{port}/test_baked_plants.html')
                res = page.evaluate('window.runBrowserPlantTests()')
                browser.close()
                if errors:
                    raise AssertionError(f'Browser errors: {errors}')
        finally:
            httpd.shutdown()

    assert res['glError'] == 0, f"WebGL error: {res['glError']}"
    assert res['soloStats']['textureUnits'] <= 2, f"Stats textureUnits > 2: {res['soloStats']}"
    assert res['bakedProgramsFound'] >= 1, f"Did not find compiled baked-plant program: {res}"
    assert res['maxSamplers'] <= 2, f"Compiled shader uses > 2 samplers: {res['maxSamplers']}"

    # Sunlit right side brighter than shaded left side
    assert res['rightSide']['count'] > 200 and res['leftSide']['count'] > 200, res
    assert res['rightSide']['luma'] > res['leftSide']['luma'] * 1.15, (
        f"Sunlit side must be clearly brighter than far side: {res['rightSide']} vs {res['leftSide']}"
    )

    # Inside core darker than sunlit outer rim
    assert res['outerRim']['count'] > 100 and res['innerCore']['count'] > 100, res
    assert res['outerRim']['luma'] > res['innerCore']['luma'] * 1.15, (
        f"Outer sunlit rim must be brighter than inner core: {res['outerRim']} vs {res['innerCore']}"
    )

    # Season transitions: autumn shifts warmer (higher R/G ratio), winter drops leaves (much fewer pixels)
    summer_rg = res['summerWhole']['r'] / max(res['summerWhole']['g'], 1e-4)
    autumn_rg = res['autumnWhole']['r'] / max(res['autumnWhole']['g'], 1e-4)
    assert autumn_rg > summer_rg + 0.15, f"Autumn did not shift warmer: summer R/G={summer_rg}, autumn R/G={autumn_rg}"
    assert res['winterWhole']['count'] > 50, f"Winter bare branches disappeared: {res['winterWhole']}"
    assert res['winterWhole']['count'] < res['summerWhole']['count'] * 0.75, (
        f"Winter did not drop leaves: winter={res['winterWhole']['count']} vs summer={res['summerWhole']['count']}"
    )
    assert res['programsAfterSeason'] == res['programsBeforeSeason'], (
        f"Season change recompiled shader programs: {res['programsBeforeSeason']} -> {res['programsAfterSeason']}"
    )

    # Tree behind another tree gets less sun
    back_shade, front_shade = res['shadeByX'][0], res['shadeByX'][-1]
    back_mean = sum(back_shade['sun']) / 3.0
    front_mean = sum(front_shade['sun']) / 3.0
    assert back_mean < front_mean - 0.15, (
        f"Tree behind another did not get less sun: back={back_shade} vs front={front_shade}"
    )
    assert res['backPixels']['count'] > 200 and res['frontPixels']['count'] > 200, res
    assert res['backPixels']['luma'] < res['frontPixels']['luma'] * 0.92, (
        f"Shaded tree was not visibly darker than sunlit tree: back={res['backPixels']} vs front={res['frontPixels']}"
    )

    print('Browser WebGL2 baked plant checks passed:', json.dumps({
        'rightLuma': round(res['rightSide']['luma'], 3),
        'leftLuma': round(res['leftSide']['luma'], 3),
        'rimLuma': round(res['outerRim']['luma'], 3),
        'innerLuma': round(res['innerCore']['luma'], 3),
        'summerCount': res['summerWhole']['count'],
        'winterCount': res['winterWhole']['count'],
        'maxSamplers': res['maxSamplers'],
        'shadeByX': res['shadeByX'],
        'backLuma': round(res['backPixels']['luma'], 3),
        'frontLuma': round(res['frontPixels']['luma'], 3),
    }))


if __name__ == '__main__':
    run(NODE_SCRIPT)
    code, out = run_node(TIER_CAPTURE_SCRIPT, {'root': str(ROOT)}, timeout=120)
    print(out, end='')
    assert code == 0
    run_browser()
