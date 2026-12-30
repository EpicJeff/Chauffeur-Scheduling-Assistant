"""Exercise Baked plant lighting, surface capture, frame integration, and WebGL2 shading."""
import http.server
import json
import socketserver
import threading
from pathlib import Path

from test_twin_baked_layout_js import ROOT, run
from test_twin_seasons_js import CENSUS_PREFIX
from twin_editor_dom import run_node


SNOW_SCRIPT = r"""
const {createBakedPlants}=await baked('plants');
const {plantCardPlane}=await import(file('static/twin/plant_card_geometry.js'));
const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
const {PLANT_CARD_SNOW_GLSL,PLANT_CARD_SNOW_AVERAGE_GLSL}=await import(file('static/twin/plant_card_light.js'));
for(const surface of [false,true])for(const instanced of [false,true])for(const atlas of [0,1,2]){
 const scene=new THREE.Scene(),geo=plantCardPlane(1,1,0),source=new THREE.MeshStandardMaterial({map:new THREE.Texture()});
 Object.assign(source.userData,{seasonFoliage:'card',seasonCardAtlas:atlas});
 if(surface)source.userData.plantSurfaceMap=new THREE.Texture();
 if(instanced)source.defines={PLANT_CARD_INSTANCING:1};
 const mesh=instanced?new THREE.InstancedMesh(geo,source,1):new THREE.Mesh(geo,source);scene.add(mesh);
 const weather=installWeatherSurface(scene);weather.prepare(scene);
 const plants=createBakedPlants({scene});plants.apply();
 const mat=mesh.material,shader={...THREE.ShaderLib.basic,uniforms:{}};mat.onBeforeCompile(shader);
 assert.equal(shader.uniforms.weatherSurface.value,weather.uniforms.weatherSurface.value,'Baked cards hold the LIVE weather uniform');
 assert.ok(mat.customProgramCacheKey().startsWith('baked-plant-2:'),'new snow program version');
 assert.ok(shader.fragmentShader.includes(PLANT_CARD_SNOW_GLSL),'shared leaf snow function');
 assert.ok(shader.fragmentShader.includes(PLANT_CARD_SNOW_AVERAGE_GLSL.replaceAll('woodSnowAmount','snowAmount').replaceAll('woodSnow','bpSnow')),'shared eight-quantile mean, not noise .5');
 assert.ok(shader.fragmentShader.indexOf('if (weatherSurface.y > 0.0)')<shader.fragmentShader.indexOf('float snowAmount ='),'no snow work while dry');
 assert.ok(shader.fragmentShader.indexOf('if (bpSnowFade > 0.0)')<shader.fragmentShader.indexOf('vec3 bpSnowFar ='),'eight extra samples only while filtering');
 assert.ok(shader.fragmentShader.indexOf('diffuseColor.rgb = plantCardSnow(')<shader.fragmentShader.indexOf('vec3 outgoingLight = diffuseColor.rgb *'),'snow before light');
 assert.ok(shader.fragmentShader.includes('weatherSnow(1.0, weatherSurface.y, weatherEdge(vBakedPlantWorldPos.xz)) * vBakedPlantSky'));
 assert.ok(shader.fragmentShader.includes('weatherNoise(bpSnowCoords)'));
 assert.ok(!shader.fragmentShader.includes('bpSnowTune'),'no tuning control left');
 const key=mat.customProgramCacheKey(),version=mat.version;
 for(const cm of [0,4,8,0]){weather.update({snow_cm:cm});assert.equal(shader.uniforms.weatherSurface.value.y,cm/8);}
 assert.equal(mat.customProgramCacheKey(),key);assert.equal(mat.version,version);
 assert.ok((shader.fragmentShader.match(/uniform sampler2D/g)||[]).length<=1,'only the optional surface sampler is declared by the patch');
 assert.equal(plants.stats().textureUnits,1+Number(surface));
 plants.dispose();weather.dispose();geo.dispose();source.map.dispose();source.userData.plantSurfaceMap?.dispose();source.dispose();
}
console.log('PASS all twelve Baked snow variants: live uniform, shared snow, placement, cache key, sampler budget');
"""

LATE_WEATHER_SCRIPT = r"""
const {createBakedPlants}=await baked('plants');
const {plantCardPlane}=await import(file('static/twin/plant_card_geometry.js'));
const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
const {startEnvironmentFrame}=await import(file('static/twin/sky/stage_haze.js'));
for(const reinstall of [false,true]){
 const scene=new THREE.Scene(),geo=plantCardPlane(1,1),source=new THREE.MeshStandardMaterial({map:new THREE.Texture()});
 source.userData.seasonFoliage='card';
 const mesh=new THREE.Mesh(geo,source);scene.add(mesh);
 let weather=installWeatherSurface(scene);if(reinstall)weather.prepare(scene);
 const plants=createBakedPlants({scene});plants.apply();
 const mat=mesh.material,shader={...THREE.ShaderLib.basic,uniforms:{}};mat.onBeforeCompile(shader);
 const key=mat.customProgramCacheKey(),version=mat.version;
 if(reinstall){weather.dispose();weather=installWeatherSurface(scene);}
 startEnvironmentFrame(scene);scene.onBeforeRender({});
 // A second prepare is skipped in this counted frame; the retained holder remains live.
 scene.onBeforeRender({});
 assert.equal(mat.userData.bakedPlantUniforms.weatherSurface,shader.uniforms.weatherSurface);
 for(const cm of [8,4,0]){weather.update({snow_cm:cm});assert.equal(shader.uniforms.weatherSurface.value.y,cm/8,reinstall?'reinstalled weather is live':'late weather is live');}
 assert.equal(mat.customProgramCacheKey(),key);assert.equal(mat.version,version);
 plants.dispose();weather.dispose();geo.dispose();source.map.dispose();source.dispose();
}
console.log('PASS late and reinstalled weather without recompilation');
"""

SHADER_PIN = r"""
const {createHash}=await import('node:crypto');
const {createBakedPlants}=await baked('plants');
const {plantCardPlane}=await import(file('static/twin/plant_card_geometry.js'));
const hashes=[];
for(const surface of [false,true])for(const instanced of [false,true])for(const atlas of [0,1,2]){
 const scene=new THREE.Scene(),geo=plantCardPlane(1,1),mat=new THREE.MeshStandardMaterial({map:new THREE.Texture()});
 Object.assign(mat.userData,{seasonFoliage:'card',seasonCardAtlas:atlas});
 if(surface)mat.userData.plantSurfaceMap=new THREE.Texture();
 if(instanced)mat.defines={PLANT_CARD_INSTANCING:1};
 const mesh=instanced?new THREE.InstancedMesh(geo,mat,1):new THREE.Mesh(geo,mat);scene.add(mesh);
 const plants=createBakedPlants({renderer:{},scene});plants.apply();
 const shader={...THREE.ShaderLib.basic,uniforms:{}};mesh.material.onBeforeCompile(shader);
 hashes.push(createHash('sha256').update(shader.vertexShader+'\\0'+shader.fragmentShader+'\\0'+mesh.material.customProgramCacheKey()).digest('hex'));
 plants.dispose();geo.dispose();mat.map.dispose();mat.userData.plantSurfaceMap?.dispose();mat.dispose();
}
assert.deepEqual(hashes,["555d1759ca27e891a0e7ddc54683b4a74ce75ef3841ad6f11aeb65b5b4284f0e", "ef6db04ab0be9654d1145d01a5451172809e4a6edcc626a5b00f6085d1323812", "6c66a77760b43c6c22e217e2c7398d1a39b1e11ff4322f250814552f3f6b534f", "d24b51b0f5ff271e4ed9b678df24549c3cfdad0f81ea3e8d79b4c721653a54f6", "c69f1fe3cd81beb9c770637c0db3528ed227accf51fb2bc62d665a9ed54c9a26", "a64ed15dde1cf03453d0ad793a4e3c8b1425578c119e92193ca7558bbe846e95", "875b198cb7904d548b2cdbc477663db5e8a2dc34d59b177fce6345ed807ede04", "d11bdc430d1d42204f9aea1d8a5dde478532c23f6871014f343e2d97e11076a8", "d7ac7c0ec1a8427d41a2d605d125ed2e6710cc9d1afbadf20a3a5a75752f01ac", "c261fb48be54f2274942898a0273e29e0cd49bf8033f7704f55d6d13a9cbfef3", "4959b135c84c9faa5f8acc36a36c419921c91755e9f2997862947062c05b08ff", "48c32323e2895347d2d64d6fa2592baffeb58ccb27833330603dd57e7d934280"]);
"""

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
const {woodMesh, woodAtlasLayout} = await import(file('static/twin/neighbourhood/plants.js'));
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
        approx(rim.albedoLight[c], expectedFill + expectedDirect, 1e-5, `rim albedoLight[${c}]`);
    }
    assert.equal(rim.total, undefined, 'D8: total must be renamed to albedoLight');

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
    assert.ok(inner.albedoLight[1] < rim.albedoLight[1] * 0.85, 'deep interior is darker than sunlit rim');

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

    // Case G: 4% dielectric sky+sun sheen is unmultiplied by albedo, cool-tinted, and zero at night
    assert.equal(P.sheenF0, 0.04, 'sheen uses 4% dielectric reflection');
    assert.ok(rim.sheen[2] > rim.sheen[0] * 0.9 && rim.sheen[2] > 0.01, `rim sheen present: ${rim.sheen}`);
    const nightLit = evaluateBakedPlantLight({
        normal: [0, 1, 0], openness: 1.0,
        cardPos: [0, 0, 0], radiusSq, halfHeight,
        sunDir: [0, -1, 0], sunRgb: [0, 0, 0],
        fillTop: [0, 0, 0], fillSide: [0, 0, 0], fillBottom: [0, 0, 0],
        viewRay: [0, 0, -1], extSun: 0, bare: false,
    });
    for (let c = 0; c < 3; c++) approx(nightLit.sheen[c], 0, 1e-6, `night sheen[${c}]`);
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
    const woods = woodMesh({count: 1, centre: [0, 0], radius: 100, offsets: new Float32Array(3), heights: new Float32Array([40]),
        rotations: new Float32Array(1), seeds: new Float32Array(1), looks: new Uint8Array(1), tints: new Float32Array([1]), edges: new Float32Array(1)},
    {texture: colorMap, aspects: [.5], layout: woodAtlasLayout()});
    assert.equal(woods.count, 1);
    assert.ok(woods.geometry.attributes.plantCardCrown && woods.geometry.attributes.woodTile);
    assert.equal(isBakedPlantCard(woods), false, 'woods keep the shader that reads their atlas tile');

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

    // D2: Second apply() must pick up added/changed/removed plant cards and bump revision
    {
        const rev1 = plants.revision;
        const lateGeo = plantCardPlane(1.8, 2.0, 0);
        lateGeo.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute([0.2, 0.5, 0.2, 0.5, 0.2, 0.5, 0.2, 0.5], 2));
        const lateMat = new THREE.MeshStandardMaterial({
            name: 'plant card: Late Bush', map: colorMap, alphaTest: 0.45, side: THREE.DoubleSide, roughness: 1,
        });
        lateMat.userData.seasonCardAtlas = 0;
        lateMat.userData.seasonFoliage = 'card';
        lateMat.userData.plantSurfaceMap = surfaceMap;
        const lateMesh = new THREE.Mesh(lateGeo, lateMat);
        lateMesh.position.set(5, 0, 5);
        scene.add(lateMesh);
        scene.remove(bedMesh);
        seasons.prepare(scene);

        plants.apply();
        assert.ok(plants.revision > rev1, 'second apply() bumps crown revision when cards change');
        assert.equal(lateMesh.material.userData.bakedPlant, true, 'second apply() upgrades late plant card');
        assert.equal(bedMesh.material, bedMat, 'second apply() restores removed plant card');
        assert.equal(plants.crowns().length, 4, 'second apply() updates crown list (3 inst + 1 late)');

        // Calling apply() again with no changes keeps revision unchanged
        const rev2 = plants.revision;
        plants.apply();
        assert.equal(plants.revision, rev2, 'no-op second apply() keeps revision stable');

        // Put scene back for the rest of the test
        scene.remove(lateMesh);
        scene.add(bedMesh);
        plants.apply();
        lateGeo.dispose();
        lateMat.dispose();
    }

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

    // Finding 3: per-mesh shade ownership (shared geometry thin wrappers, instance count growth, geometry/material swap, clean restore/dispose)
    {
        const s3 = new THREE.Scene();
        const gA = plantCardPlane(1.5, 1.5, 0);
        const gB = plantCardPlane(2.0, 2.0, 0);
        const mSwap = new THREE.Mesh(gA, bedMat);
        mSwap.position.set(1, 0, 1);
        s3.add(mSwap);

        const sharedGeo = handCardGeometry(0.75);
        const im1 = new THREE.InstancedMesh(sharedGeo, instMat, 1);
        const im2 = new THREE.InstancedMesh(sharedGeo, instMat, 3);
        im2.count = 1;
        im1.setMatrixAt(0, new THREE.Matrix4().makeTranslation(0, 0, 0));
        im2.setMatrixAt(0, new THREE.Matrix4().makeTranslation(5, 0, 0));
        s3.add(im1, im2);

        const p3 = createBakedPlants({renderer: {}, scene: s3});
        p3.apply();

        // Shared geometry must get per-mesh thin wrappers sharing every other attribute & index (no copied vertex data)
        assert.notEqual(im1.geometry, sharedGeo, 'shared mesh 1 uses thin wrapper');
        assert.notEqual(im2.geometry, sharedGeo, 'shared mesh 2 uses thin wrapper');
        assert.notEqual(im1.geometry, im2.geometry, 'shared meshes have distinct thin wrappers');
        assert.equal(im1.geometry.attributes.position, sharedGeo.attributes.position, 'no copied position data on mesh 1');
        assert.equal(im2.geometry.attributes.position, sharedGeo.attributes.position, 'no copied position data on mesh 2');
        assert.equal(im1.geometry.index, sharedGeo.index, 'shared index on mesh 1');
        assert.equal(im2.geometry.index, sharedGeo.index, 'shared index on mesh 2');
        assert.equal(sharedGeo.attributes.plantSunShade, undefined, 'shared source geometry carries no baked attribute');
        const localOpen=new THREE.InstancedBufferAttribute(new Float32Array([0]),1);
        im1.geometry.setAttribute('weatherOpen',localOpen);
        p3.apply();
        assert.equal(im1.geometry.attributes.weatherOpen,localOpen,'wrapper weatherOpen survives refresh');
        const sourceOpen=new THREE.InstancedBufferAttribute(new Float32Array([1,1,1]),1);
        sharedGeo.setAttribute('weatherOpen',sourceOpen);p3.apply();
        assert.equal(im1.geometry.attributes.weatherOpen,localOpen,'local openness wins');
        assert.equal(im2.geometry.attributes.weatherOpen,sourceOpen,'source openness reaches unowned wrapper');
        const newerOpen=sourceOpen.clone();sharedGeo.setAttribute('weatherOpen',newerOpen);p3.apply();
        assert.equal(im2.geometry.attributes.weatherOpen,newerOpen,'new source openness reaches wrapper');
        const localDisposed=()=>assert.equal(im1.geometry.attributes.weatherOpen,localOpen,'dispose exposes local weather buffer');
        const sharedDisposed=()=>assert.equal(im2.geometry.attributes.weatherOpen,undefined,'dispose hides shared weather buffer');
        im1.geometry.addEventListener('dispose',localDisposed);im2.geometry.addEventListener('dispose',sharedDisposed);
        im1.geometry.dispose();im2.geometry.dispose();
        im1.geometry.removeEventListener('dispose',localDisposed);im2.geometry.removeEventListener('dispose',sharedDisposed);



        // Independent shade values per mesh sharing a geometry (0.2 vs 0.8 must not overwrite)
        const cList1 = p3.crowns();
        assert.equal(cList1.length, 3); // mSwap (1) + im1 (1) + im2 (1)
        const vals1 = new Float32Array(cList1.length * 3);
        cList1.forEach((c, i) => {
            const v = c.mesh === im1 ? 0.2 : c.mesh === im2 ? 0.8 : 0.5;
            vals1[i * 3] = vals1[i * 3 + 1] = vals1[i * 3 + 2] = v;
        });
        p3.setCrownSun(vals1);
        approx(im1.geometry.attributes.plantSunShade.getX(0), 0.2, 1e-4, 'im1 keeps 0.2 shade');
        approx(im2.geometry.attributes.plantSunShade.getX(0), 0.8, 1e-4, 'im2 keeps 0.8 shade');

        // Grow im2 from 1 to 3 instances -> must resize shade attribute without touching im1
        im2.count = 3;
        im2.setMatrixAt(1, new THREE.Matrix4().makeTranslation(8, 0, 0));
        im2.setMatrixAt(2, new THREE.Matrix4().makeTranslation(11, 0, 0));
        // Replace geometry on mSwap (gA -> gB) -> must retire gA's baked attribute immediately
        mSwap.geometry = gB;
        p3.apply();

        assert.equal(gA.attributes.plantSunShade, undefined, 'replaced geometry gA retires plantSunShade immediately');
        assert.equal(im1.geometry.attributes.plantSunShade.count, 1, 'im1 keeps count 1');
        assert.equal(im2.geometry.attributes.plantSunShade.count, 3, 'im2 resizes shade attribute to count 3');
        assert.equal(p3.crowns().length, 5, '1 swap + 1 im1 + 3 im2 = 5 crowns');
        // Extra graphics memory must be shade values only: (gB verts + 1 + 3) * 3 * 4 bytes
        const expectedShadeBytes = (gB.attributes.position.count + 1 + 3) * 3 * 4;
        assert.equal(p3.stats().shadeAttributeBytes, expectedShadeBytes, 'extra graphics memory is shade values only');

        // Write distinct shade values to all 3 instances of im2 and verify independence
        const vals2 = new Float32Array(p3.crowns().length * 3);
        p3.crowns().forEach((c, i) => {
            const v = c.mesh === im1 ? 0.15 : c.mesh === im2 ? (0.3 + 0.2 * c.instanceIndex) : 0.6;
            vals2[i * 3] = vals2[i * 3 + 1] = vals2[i * 3 + 2] = v;
        });
        p3.setCrownSun(vals2);
        approx(im1.geometry.attributes.plantSunShade.getX(0), 0.15, 1e-4, 'im1 shade after im2 resize');
        approx(im2.geometry.attributes.plantSunShade.getX(0), 0.3, 1e-4, 'im2 inst 0');
        approx(im2.geometry.attributes.plantSunShade.getX(1), 0.5, 1e-4, 'im2 inst 1');
        approx(im2.geometry.attributes.plantSunShade.getX(2), 0.7, 1e-4, 'im2 inst 2');

        // Restore must put original geometries & materials back and leave zero baked attributes
        p3.restore();
        assert.equal(mSwap.geometry, gB, 'restore keeps current geometry gB');
        assert.equal(mSwap.material, bedMat, 'restore restores mSwap material');
        assert.equal(im1.geometry, sharedGeo, 'restore puts sharedGeo back on im1');
        assert.equal(im2.geometry, sharedGeo, 'restore puts sharedGeo back on im2');
        assert.equal(im1.material, instMat, 'restore restores im1 material');
        assert.equal(im2.material, instMat, 'restore restores im2 material');
        assert.equal(gA.attributes.plantSunShade, undefined, 'gA clean after restore');
        assert.equal(gB.attributes.plantSunShade, undefined, 'gB clean after restore');
        assert.equal(sharedGeo.attributes.plantSunShade, undefined, 'sharedGeo clean after restore');

        // Verify dispose() also restores cleanly and handles material swap to non-plant material
        p3.apply();
        const plainMat = new THREE.MeshStandardMaterial({color: 0x333333});
        mSwap.material = plainMat;
        p3.apply();
        assert.equal(mSwap.material, plainMat, 'non-plant material replacement is not clobbered');
        assert.equal(gB.attributes.plantSunShade, undefined, 'material swap to non-plant retires gB shade attribute');
        p3.dispose();
        assert.equal(im1.geometry, sharedGeo, 'dispose restores im1 geometry');
        assert.equal(im2.geometry, sharedGeo, 'dispose restores im2 geometry');
        assert.equal(im1.material, instMat, 'dispose restores im1 material');
        assert.equal(im2.material, instMat, 'dispose restores im2 material');
        assert.equal(sharedGeo.attributes.plantSunShade, undefined, 'sharedGeo clean after dispose');

        gA.dispose();
        gB.dispose();
        sharedGeo.dispose();
        plainMat.dispose();
    }

    // Round 3 Finding 4: thin geometry wrappers refresh metadata on source changes without copying vertex data,
    //                    and direct disposal via ordinary scene teardown preserves shared buffers for siblings.
    {
        const s4 = new THREE.Scene();
        const srcGeo = plantCardPlane(2.0, 2.0, 0); // 4 verts, 2 tris (6 indices)
        srcGeo.computeBoundingBox();
        srcGeo.computeBoundingSphere();
        srcGeo.clearGroups();
        srcGeo.addGroup(0, 6, 0);
        const m1 = new THREE.Mesh(srcGeo, bedMat);
        const m2 = new THREE.Mesh(srcGeo, bedMat);
        m1.position.set(0, 0, 0);
        m2.position.set(10, 0, 0);
        s4.add(m1, m2);

        const p4 = createBakedPlants({renderer: {}, scene: s4});
        p4.apply();
        const w1 = m1.geometry, w2 = m2.geometry;
        assert.notEqual(w1, srcGeo);
        assert.notEqual(w2, srcGeo);
        assert.notEqual(w1, w2);

        // 4a: Replace index, drawRange, groups, morphAttributes, morphTargetsRelative, boundingBox, boundingSphere
        const newIndex = new THREE.Uint16BufferAttribute([0, 1, 2], 1); // keep only triangle 0 (drop triangle 1!)
        srcGeo.setIndex(newIndex);
        srcGeo.setDrawRange(0, 3);
        srcGeo.clearGroups();
        srcGeo.addGroup(0, 3, 0);
        const morphPos = new THREE.Float32BufferAttribute(new Float32Array(srcGeo.attributes.position.array.length), 3);
        srcGeo.morphAttributes = {position: [morphPos]};
        srcGeo.morphTargetsRelative = true;
        srcGeo.boundingBox = new THREE.Box3(new THREE.Vector3(-1, 0, -0.5), new THREE.Vector3(1, 2, 0.5));
        srcGeo.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 1, 0), 1.5);
        p4.apply();

        assert.equal(m1.geometry, w1, 'R3.4a: wrapper reused in place when shade size unchanged');
        assert.equal(w1.index, newIndex, 'R3.4a: wrapper 1 refreshed index without copying');
        assert.equal(w2.index, newIndex, 'R3.4a: wrapper 2 refreshed index without copying');
        assert.equal(w1.drawRange.start, 0);
        assert.equal(w1.drawRange.count, 3, 'R3.4a: wrapper 1 refreshed drawRange');
        assert.equal(w2.drawRange.count, 3, 'R3.4a: wrapper 2 refreshed drawRange');
        assert.equal(w1.groups, srcGeo.groups, 'R3.4a: wrapper 1 refreshed groups');
        assert.equal(w2.groups, srcGeo.groups, 'R3.4a: wrapper 2 refreshed groups');
        assert.equal(w1.morphAttributes, srcGeo.morphAttributes, 'R3.4a: wrapper 1 refreshed morphAttributes');
        assert.equal(w1.morphTargetsRelative, true, 'R3.4a: wrapper 1 refreshed morphTargetsRelative');
        assert.ok(w1.boundingBox.equals(srcGeo.boundingBox), 'R3.4a: wrapper 1 refreshed boundingBox');
        assert.ok(w1.boundingSphere.equals(srcGeo.boundingSphere), 'R3.4a: wrapper 1 refreshed boundingSphere');

        // Raycaster must respect refreshed index/drawRange (triangle 1 dropped -> ray at upper-right misses!)
        const raycaster = new THREE.Raycaster();
        m1.updateMatrixWorld(true);
        // Triangle 0 uses vertices (0, 1, 2); vertex 3 is the dropped corner (+x, +y). Cast near corner 3:
        const v0 = new THREE.Vector3().fromBufferAttribute(srcGeo.attributes.position, 0);
        const v1 = new THREE.Vector3().fromBufferAttribute(srcGeo.attributes.position, 1);
        const v2 = new THREE.Vector3().fromBufferAttribute(srcGeo.attributes.position, 2);
        const v3 = new THREE.Vector3().fromBufferAttribute(srcGeo.attributes.position, 3);
        const tri0Center = v0.clone().add(v1).add(v2).multiplyScalar(1 / 3);
        const tri1Only = v3.clone().lerp(v1.clone().add(v2).multiplyScalar(0.5), 0.15);
        raycaster.set(new THREE.Vector3(tri0Center.x, tri0Center.y, 5), new THREE.Vector3(0, 0, -1));
        assert.equal(raycaster.intersectObject(m1, false).length, 1, 'R3.4a: ray hits retained triangle 0');
        raycaster.set(new THREE.Vector3(tri1Only.x, tri1Only.y, 5), new THREE.Vector3(0, 0, -1));
        assert.equal(raycaster.intersectObject(m1, false).length, 0, 'R3.4a: ray does not hit dropped triangle 1');

        // Replace position attribute (same vertex count, shifted crown) -> must refresh & count as change!
        const shiftedPos = srcGeo.attributes.position.clone();
        for (let i = 0; i < shiftedPos.count; i++) shiftedPos.setY(i, shiftedPos.getY(i) + 3.0);
        srcGeo.setAttribute('position', shiftedPos);
        const revBeforeShift = p4.revision;
        const shiftChanged = p4.apply();
        assert.equal(shiftChanged, true, 'R3.4a: replacing position attribute shifting crowns counts as change');
        assert.equal(p4.revision, revBeforeShift + 1, 'R3.4a: revision bumped when crown shifts');
        assert.equal(w1.attributes.position, shiftedPos, 'R3.4a: wrapper 1 points directly to new position attribute');
        assert.equal(w2.attributes.position, shiftedPos, 'R3.4a: wrapper 2 points directly to new position attribute');
        assert.ok(p4.crowns()[0].center[1] > 3.5, 'R3.4a: extracted crown reflects new position');

        // Replace attributes with a different vertex count (shade size depends on it!) -> must resize & count as change!
        const biggerGeo = plantCardPlane(2.0, 2.0, 0);
        const doublePos = new Float32Array(biggerGeo.attributes.position.array.length * 2);
        doublePos.set(biggerGeo.attributes.position.array, 0);
        doublePos.set(biggerGeo.attributes.position.array, biggerGeo.attributes.position.array.length);
        const doubleUv = new Float32Array(biggerGeo.attributes.uv.array.length * 2);
        doubleUv.set(biggerGeo.attributes.uv.array, 0);
        doubleUv.set(biggerGeo.attributes.uv.array, biggerGeo.attributes.uv.array.length);
        const doubleCrown = new Float32Array(biggerGeo.attributes.plantCardCrown.array.length * 2);
        doubleCrown.set(biggerGeo.attributes.plantCardCrown.array, 0);
        doubleCrown.set(biggerGeo.attributes.plantCardCrown.array, biggerGeo.attributes.plantCardCrown.array.length);
        const newPosAttr = new THREE.BufferAttribute(doublePos, 3);
        srcGeo.setAttribute('position', newPosAttr);
        srcGeo.setAttribute('uv', new THREE.BufferAttribute(doubleUv, 2));
        srcGeo.setAttribute('plantCardCrown', new THREE.BufferAttribute(doubleCrown, 9));
        srcGeo.setIndex(null);
        srcGeo.setDrawRange(0, Infinity);
        const revBeforeResize = p4.revision;
        const resizeChanged = p4.apply();
        assert.equal(resizeChanged, true, 'R3.4a: vertex count change counts as change');
        assert.equal(p4.revision, revBeforeResize + 1);
        assert.equal(m1.geometry.attributes.position, newPosAttr, 'R3.4a: resized wrapper still shares source position');
        assert.equal(m1.geometry.attributes.plantSunShade.count, 8, 'R3.4a: wrapper 1 shade attribute resized to 8');
        assert.equal(m2.geometry.attributes.plantSunShade.count, 8, 'R3.4a: wrapper 2 shade attribute resized to 8');
        biggerGeo.dispose();
        p4.dispose();

        // 4b: Direct disposal of one wrapper with the vendored Three.js WebGLRenderer disposal handler
        //     while its sibling stays in the scene must NOT delete shared GPU buffers!
        const makeVendoredFakeGl = () => {
            let nextId = 1;
            const deletedBuffers = new Set();
            const bufferByArray = new Map();
            const boundDuringDraw = [];
            const bound = {};
            const gl = new Proxy({
                ARRAY_BUFFER: 0x8892, ELEMENT_ARRAY_BUFFER: 0x8893,
                STATIC_DRAW: 0x88E4, DYNAMIC_DRAW: 0x88E8,
                FLOAT: 0x1406, UNSIGNED_SHORT: 0x1403, UNSIGNED_INT: 0x1405,
                TEXTURE_2D: 0x0DE1, TEXTURE0: 0x84C0, RGBA: 0x1908, UNSIGNED_BYTE: 0x1401,
                CLAMP_TO_EDGE: 0x812F, LINEAR: 0x2601, NEAREST: 0x2600,
                COLOR_BUFFER_BIT: 0x4000, DEPTH_BUFFER_BIT: 0x0100, STENCIL_BUFFER_BIT: 0x0400,
                VERSION: 0x1F02, MAX_TEXTURE_IMAGE_UNITS: 0x8872, MAX_VERTEX_TEXTURE_IMAGE_UNITS: 0x8B4C,
                MAX_TEXTURE_SIZE: 0x0D33, MAX_CUBE_MAP_TEXTURE_SIZE: 0x851C, MAX_VERTEX_ATTRIBS: 0x8869,
                MAX_VERTEX_UNIFORM_VECTORS: 0x8DFB, MAX_VARYING_VECTORS: 0x8DFC, MAX_FRAGMENT_UNIFORM_VECTORS: 0x8DFD,
                MAX_SAMPLES: 0x8D57, MAX_COMBINED_TEXTURE_IMAGE_UNITS: 0x8B4D,
                SCISSOR_TEST: 0x0C11, DEPTH_TEST: 0x0B71, BLEND: 0x0BE2, CULL_FACE: 0x0B44,
                FRONT: 0x0404, BACK: 0x0405, CCW: 0x0901, CW: 0x0900,
                LESS: 0x0201, LEQUAL: 0x0203, ALWAYS: 0x0207,
                FUNC_ADD: 0x8006, SRC_ALPHA: 0x0302, ONE_MINUS_SRC_ALPHA: 0x0303, ONE: 1, ZERO: 0,
                COMPILE_STATUS: 0x8B81, LINK_STATUS: 0x8B82, ACTIVE_UNIFORMS: 0x8B86, ACTIVE_ATTRIBUTES: 0x8B89,
                VERTEX_SHADER: 0x8B31, FRAGMENT_SHADER: 0x8B30, TRIANGLES: 0x0004,
                FRAMEBUFFER: 0x8D40, FRAMEBUFFER_COMPLETE: 0x8CD5,
                canvas: {width: 64, height: 64, style: {}, addEventListener() {}, removeEventListener() {}},
                getContextAttributes: () => ({alpha: true, depth: true, stencil: true, antialias: false, premultipliedAlpha: true}),
                getExtension: () => null,
                getParameter: p => {
                    if (p === 0x1F02) return 'WebGL 2.0 (Fake)';
                    if (p === 0x8872 || p === 0x8B4C || p === 0x8B4D || p === 0x8869) return 16;
                    if (p === 0x0D33 || p === 0x851C) return 4096;
                    if (p === 0x8DFB || p === 0x8DFD) return 256;
                    if (p === 0x8DFC) return 32;
                    if (p === 0x8D57) return 4;
                    return 0;
                },
                getShaderPrecisionFormat: () => ({rangeMin: 127, rangeMax: 127, precision: 23}),
                createBuffer: () => ({id: nextId++}),
                bindBuffer: (target, buf) => { bound[target] = buf; if (buf) boundDuringDraw.push(buf); },
                bufferData: (target, data) => { if (bound[target] && data) bufferByArray.set(data, bound[target]); },
                deleteBuffer: buf => { if (buf) deletedBuffers.add(buf); },
                createVertexArray: () => ({vao: nextId++}),
                deleteVertexArray: () => {},
                bindVertexArray: () => {},
                createFramebuffer: () => ({fbo: nextId++}),
                deleteFramebuffer: () => {},
                createTexture: () => ({tex: nextId++}),
                deleteTexture: () => {},
                createProgram: () => ({prog: nextId++}),
                createShader: () => ({sh: nextId++}),
                getShaderParameter: () => true,
                getProgramParameter: (_p, k) => k === 0x8B82 ? true : 0,
                getShaderInfoLog: () => '',
                getProgramInfoLog: () => '',
                checkFramebufferStatus: () => 0x8CD5,
                isContextLost: () => false,
            }, {
                get(target, prop) { return prop in target ? target[prop] : () => {}; },
            });
            return {gl, deletedBuffers, bufferByArray, boundDuringDraw};
        };

        const {gl: fakeGl, deletedBuffers, bufferByArray, boundDuringDraw} = makeVendoredFakeGl();
        const glRenderer = new THREE.WebGLRenderer({canvas: fakeGl.canvas, context: fakeGl});
        const sDispose = new THREE.Scene();
        const cam = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
        cam.position.set(0, 2, 10);
        const sharedCardGeo = plantCardPlane(2.0, 2.0, 0);
        const sibling1 = new THREE.Mesh(sharedCardGeo, bedMat);
        const sibling2 = new THREE.Mesh(sharedCardGeo, bedMat);
        sibling1.position.set(-2, 0, 0);
        sibling2.position.set(2, 0, 0);
        sDispose.add(sibling1, sibling2);

        const pDispose = createBakedPlants({renderer: glRenderer, scene: sDispose});
        pDispose.apply();
        glRenderer.render(sDispose, cam);

        const posBuf = bufferByArray.get(sharedCardGeo.attributes.position.array);
        const uvBuf = bufferByArray.get(sharedCardGeo.attributes.uv.array);
        const crownBuf = bufferByArray.get(sharedCardGeo.attributes.plantCardCrown.array);
        const idxBuf = bufferByArray.get(sharedCardGeo.index.array);
        const shadeBuf1 = bufferByArray.get(sibling1.geometry.attributes.plantSunShade.array);
        const shadeBuf2 = bufferByArray.get(sibling2.geometry.attributes.plantSunShade.array);
        assert.ok(posBuf && uvBuf && crownBuf && idxBuf && shadeBuf1 && shadeBuf2,
            'R3.4b: vendored WebGLRenderer uploaded all shared and per-wrapper buffers');

        // Ordinary scene teardown removes sibling1 and disposes its wrapper geometry directly!
        sDispose.remove(sibling1);
        sibling1.geometry.dispose();

        assert.equal(deletedBuffers.has(shadeBuf1), true, 'R3.4b: departing wrapper frees its own plantSunShade buffer');
        assert.equal(deletedBuffers.has(posBuf), false, 'R3.4b: shared position buffer MUST stay alive for sibling');
        assert.equal(deletedBuffers.has(uvBuf), false, 'R3.4b: shared uv buffer MUST stay alive for sibling');
        assert.equal(deletedBuffers.has(crownBuf), false, 'R3.4b: shared plantCardCrown buffer MUST stay alive for sibling');
        assert.equal(deletedBuffers.has(idxBuf), false, 'R3.4b: shared index buffer MUST stay alive for sibling');
        assert.equal(deletedBuffers.has(shadeBuf2), false, 'R3.4b: staying sibling shade buffer MUST stay alive');

        // Staying sibling renders cleanly without touching any deleted buffer
        boundDuringDraw.length = 0;
        glRenderer.render(sDispose, cam);
        for (const b of boundDuringDraw) {
            assert.equal(deletedBuffers.has(b), false, 'R3.4b: staying sibling must not bind any deleted buffer');
        }
        pDispose.dispose();
        sharedCardGeo.dispose();

        // Round 4 Finding 4: Disposing a live wrapper while its mesh stays in the scene must restore
        //                    shared references in finally so one apply() + draw keeps crown, baked
        //                    material and shade intact, re-uploads shade, and never frees sibling buffers.
        {
            const sLive = new THREE.Scene();
            const liveGeo = plantCardPlane(2.0, 2.0, 0);
            const live1 = new THREE.Mesh(liveGeo, bedMat);
            const live2 = new THREE.Mesh(liveGeo, bedMat);
            live1.position.set(-3, 0, 0);
            live2.position.set(3, 0, 0);
            sLive.add(live1, live2);

            const pLive = createBakedPlants({renderer: glRenderer, scene: sLive});
            pLive.apply();
            const cLive = pLive.crowns();
            assert.equal(cLive.length, 2, 'R4.4: both live meshes extracted as crowns');
            const shadeVals = new Float32Array(cLive.length * 3);
            cLive.forEach((c, i) => {
                if (c.mesh === live1) shadeVals.set([0.25, 0.5, 0.75], i * 3);
                else shadeVals.set([0.8, 0.85, 0.9], i * 3);
            });
            pLive.setCrownSun(shadeVals);
            glRenderer.render(sLive, cam);

            const lPosBuf = bufferByArray.get(liveGeo.attributes.position.array);
            const lUvBuf = bufferByArray.get(liveGeo.attributes.uv.array);
            const lCrownBuf = bufferByArray.get(liveGeo.attributes.plantCardCrown.array);
            const lIdxBuf = bufferByArray.get(liveGeo.index.array);
            const lShade1 = bufferByArray.get(live1.geometry.attributes.plantSunShade.array);
            const lShade2 = bufferByArray.get(live2.geometry.attributes.plantSunShade.array);
            assert.ok(lPosBuf && lUvBuf && lCrownBuf && lIdxBuf && lShade1 && lShade2);

            // Dispose live1's wrapper WITHOUT removing live1 from the scene!
            live1.geometry.dispose();

            assert.equal(deletedBuffers.has(lShade1), true, 'R4.4: disposed wrapper freed its old shade buffer');
            assert.equal(deletedBuffers.has(lPosBuf), false, 'R4.4: shared position buffer never freed');
            assert.equal(deletedBuffers.has(lUvBuf), false, 'R4.4: shared uv buffer never freed');
            assert.equal(deletedBuffers.has(lCrownBuf), false, 'R4.4: shared plantCardCrown buffer never freed');
            assert.equal(deletedBuffers.has(lIdxBuf), false, 'R4.4: shared index buffer never freed');
            assert.equal(deletedBuffers.has(lShade2), false, 'R4.4: sibling shade buffer never freed');

            // Apply ONCE and draw: crown, baked material and shade must all still be there
            pLive.apply();
            assert.equal(live1.material.userData.bakedPlant, true, 'R4.4: live1 kept its baked material after one apply()');
            assert.equal(pLive.crowns().length, 2, 'R4.4: live1 kept its crown after one apply()');
            assert.equal(live1.geometry.attributes.position, liveGeo.attributes.position, 'R4.4: shared position restored');
            assert.equal(live1.geometry.attributes.plantCardCrown, liveGeo.attributes.plantCardCrown, 'R4.4: shared crown attr restored');
            assert.equal(live1.geometry.index, liveGeo.index, 'R4.4: shared index restored');
            approx(live1.geometry.attributes.plantSunShade.getX(0), 0.25, 1e-4, 'R4.4: live1 shade low preserved');
            approx(live1.geometry.attributes.plantSunShade.getY(0), 0.5, 1e-4, 'R4.4: live1 shade mid preserved');
            approx(live1.geometry.attributes.plantSunShade.getZ(0), 0.75, 1e-4, 'R4.4: live1 shade hi preserved');

            boundDuringDraw.length = 0;
            glRenderer.render(sLive, cam);
            const lShade1New = bufferByArray.get(live1.geometry.attributes.plantSunShade.array);
            assert.ok(lShade1New && lShade1New !== lShade1, 'R4.4: three.js re-uploaded live1 shade buffer on next draw');
            for (const b of boundDuringDraw) {
                assert.equal(deletedBuffers.has(b), false, 'R4.4: draw after live dispose binds zero deleted buffers');
            }
            pLive.dispose();
            liveGeo.dispose();
        }

        glRenderer.dispose();
        srcGeo.dispose();
    }

    // Round 3 Should 1: plants.apply() is all-or-nothing when installing the second plant throws
    {
        const sFail = new THREE.Scene();
        const g1 = plantCardPlane(1.5, 1.5, 0);
        const g2 = plantCardPlane(1.5, 1.5, 0);
        const m1 = new THREE.Mesh(g1, bedMat);
        const m2 = new THREE.Mesh(g2, bedMat);
        m1.position.set(0, 0, 0);
        m2.position.set(4, 0, 0);
        sFail.add(m1, m2);

        const origSetAttr = g2.setAttribute.bind(g2);
        let failSecond = true;
        g2.setAttribute = (name, attr) => {
            if (failSecond && name === 'plantSunShade') throw new Error('boom second plant shade install');
            return origSetAttr(name, attr);
        };

        const pFail = createBakedPlants({renderer: {}, scene: sFail});
        assert.throws(() => pFail.apply(), /boom second plant shade install/);
        assert.equal(m1.material, bedMat, 'R3.S1: first plant material restored on second plant throw');
        assert.equal(m2.material, bedMat, 'R3.S1: second plant material unchanged on throw');
        assert.equal(g1.attributes.plantSunShade, undefined, 'R3.S1: first plant shade attribute removed on throw');
        assert.equal(g2.attributes.plantSunShade, undefined, 'R3.S1: second plant shade attribute absent on throw');
        assert.equal(pFail.stats().applied, false, 'R3.S1: plants controller stays unapplied after failed apply');
        assert.equal(pFail.stats().meshes, 0, 'R3.S1: no partial plant records kept');

        // Recover once fault is cleared, then test a failed second apply() adding a new plant
        failSecond = false;
        pFail.apply();
        assert.equal(m1.material.userData.bakedPlant, true);
        assert.equal(m2.material.userData.bakedPlant, true);
        const m1Baked = m1.material;
        const g3 = plantCardPlane(1.5, 1.5, 0);
        const g4 = plantCardPlane(1.5, 1.5, 0);
        const m3 = new THREE.Mesh(g3, bedMat);
        const m4 = new THREE.Mesh(g4, bedMat);
        m3.position.set(8, 0, 0);
        m4.position.set(12, 0, 0);
        g4.setAttribute = (name, attr) => {
            if (name === 'plantSunShade') throw new Error('boom incremental plant install');
            return THREE.BufferGeometry.prototype.setAttribute.call(g4, name, attr);
        };
        sFail.add(m3, m4);
        assert.throws(() => pFail.apply(), /boom incremental plant install/);
        assert.equal(m1.material, m1Baked, 'R3.S1: existing baked plant stays baked on failed incremental apply');
        assert.equal(m3.material, bedMat, 'R3.S1: first new plant rolled back to source material');
        assert.equal(g3.attributes.plantSunShade, undefined, 'R3.S1: first new plant shade attribute rolled back');
        assert.equal(m4.material, bedMat, 'R3.S1: failing new plant left on source material');

        pFail.dispose();
        assert.equal(m1.material, bedMat);
        assert.equal(m2.material, bedMat);
        assert.equal(m3.material, bedMat);
        assert.equal(m4.material, bedMat);
        g1.dispose(); g2.dispose(); g3.dispose(); g4.dispose();
    }

    // Round 4 Should 2: Throwing dispose listener on retired shared-geometry wrapper must not leave new plants untracked
    {
        const sRet = new THREE.Scene();
        const sharedGeo = plantCardPlane(1.5, 1.5, 0);
        const thirdGeo = plantCardPlane(1.8, 1.8, 0);
        const p1 = new THREE.Mesh(sharedGeo, bedMat);
        const p2 = new THREE.Mesh(sharedGeo, bedMat);
        p1.position.set(0, 0, 0);
        p2.position.set(4, 0, 0);
        sRet.add(p1, p2);

        const plantsRet = createBakedPlants({renderer: {}, scene: sRet});
        plantsRet.apply();
        const w1 = p1.geometry;
        assert.notEqual(w1, sharedGeo, 'R4.S2: shared geometry installed thin wrapper on p1');
        let threwOnce = false;
        w1.addEventListener('dispose', () => {
            if (!threwOnce) {
                threwOnce = true;
                throw new Error('boom retired wrapper dispose');
            }
        });

        // Remove p1 and add p3 (with its own geometry and material so retirement also exercises material cleanup)
        const p3Mat = new THREE.MeshStandardMaterial({
            name: 'plant card: Third Bush', map: colorMap, alphaTest: 0.45, side: THREE.DoubleSide, roughness: 1,
        });
        p3Mat.userData.seasonCardAtlas = 0;
        p3Mat.userData.seasonFoliage = 'card';
        p3Mat.userData.plantSurfaceMap = surfaceMap;
        const p3 = new THREE.Mesh(thirdGeo, p3Mat);
        p3.position.set(8, 0, 0);
        sRet.remove(p1);
        sRet.add(p3);

        const loggedErrors = [];
        const origConsoleError = console.error;
        console.error = (...args) => loggedErrors.push(args);
        try {
            assert.doesNotThrow(() => plantsRet.apply(), 'R4.S2: apply() must succeed when retired wrapper dispose throws');
        } finally {
            console.error = origConsoleError;
        }
        assert.equal(threwOnce, true, 'R4.S2: throwing dispose listener actually ran');
        assert.equal(loggedErrors.length, 1, `R4.S2: first retirement error logged once, got ${loggedErrors.length}`);
        assert.equal(p1.material, bedMat, 'R4.S2: removed p1 restored to source material');
        assert.equal(p1.geometry, sharedGeo, 'R4.S2: removed p1 restored to source geometry');
        assert.equal(p2.material.userData.bakedPlant, true, 'R4.S2: p2 kept baked material');
        assert.equal(p3.material.userData.bakedPlant, true, 'R4.S2: p3 got baked material');
        assert.equal(plantsRet.stats().meshes, 2, 'R4.S2: controller owns p2 and p3');

        plantsRet.restore();
        assert.equal(p1.material, bedMat, 'R4.S2: p1 on source material after restore');
        assert.equal(p1.geometry, sharedGeo, 'R4.S2: p1 on source geometry after restore');
        assert.equal(p2.material, bedMat, 'R4.S2: p2 returned to source material after restore');
        assert.equal(p2.geometry, sharedGeo, 'R4.S2: p2 returned to source geometry after restore');
        assert.equal(p3.material, p3Mat, 'R4.S2: p3 returned to its own material after restore');
        assert.equal(p3.geometry, thirdGeo, 'R4.S2: p3 returned to its own geometry after restore');
        assert.equal(sharedGeo.attributes.plantSunShade, undefined, 'R4.S2: sharedGeo clean after restore');
        assert.equal(thirdGeo.attributes.plantSunShade, undefined, 'R4.S2: thirdGeo clean after restore');

        plantsRet.dispose();
        sharedGeo.dispose();
        thirdGeo.dispose();
        p3Mat.dispose();
    }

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
const {buildYard, yardPartKeys, plantCasterPoolSize} = await import(file('static/twin/twin_yard.js'));
const {disposeObject} = await import(file('static/twin/twin_library.js'));
const {setPlantSpecies} = await import(file('static/twin/plant_species.js'));
const {setPlantMixes} = await import(file('static/twin/plant_mixes.js'));
const {createDaylight} = await import(file('static/twin/baked/daylight.js'));

setPlantSpecies({
    'sp-oak-tint': {
        id: 'sp-oak-tint', name: 'Tinted Oak', base: 'Oak Medium', revision: 1,
        options: {leaves: {tint: 0x336622}},
    },
});
setPlantMixes({
    'mix-hedge': {
        id: 'mix-hedge', name: 'Hedge Mix', revision: 1,
        rows: [{plant: {preset: 'Bush 1'}, weight: 1, height_ft: [3.5, 4.5], width_ft: [3.0, 4.0], spacing_ft: 5}],
    },
});

const plan = {
    buildings: [],
    site: {
        lot: [[-40, -40], [40, -40], [40, 40], [-40, 40]],
        planting: [
            {id: 'oak-1', preset: 'Oak Medium', at: [0, 0], height: 22, seed: 5},
            {
                id: 'oak-xform', preset: 'Oak Medium', at: [12, -8], height: 18, seed: 9,
                scale: 1.25, scale_axes: [1.15, 0.9, 1.05],
                pitch: 11, rotation: 37, roll: -6, mirror_x: true, elevation: 1.5,
            },
            {id: 'oak-tinted', preset: 'Oak Medium', species: 'sp-oak-tint', at: [-14, 0], height: 22, seed: 5},
            {id: 'pine-1', preset: 'Pine Medium', at: [14, 10], height: 24, seed: 2},
        ],
        beds: [
            {
                id: 'bed-1', polygon: [[-20, 12], [-8, 12], [-8, 22], [-20, 22]], material: 'mulch',
                plants: {mix: 'mix-hedge', seed: 1, density: 1},
            },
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

// 1. Low, Medium, High, Max must NOT capture or load plantSurfaceMap, plantTopShadowMap, or plantCaster
for (const tier of ['low', 'medium', 'high', 'max']) {
    const renderer = new Renderer();
    const {group} = await buildYard(plan, kit, tier, {viewing: true, renderer, canPrebake: () => false});
    await Promise.all(group.children.map(o => o.userData.ensureBedPlantCards?.()));
    const mats = cardMaterials(group);
    if (tier === 'low') assert.ok(mats.length >= 3, 'low builds plant cards');
    for (const m of mats) {
        assert.equal(m.userData.plantSurfaceMap, undefined, `${tier} must not capture plantSurfaceMap`);
        assert.equal(m.userData.plantTopShadowMap, undefined, `${tier} must not capture plantTopShadowMap`);
        assert.equal(m.userData.plantCaster, undefined, `${tier} must not keep plantCaster`);
    }
    group.traverse(o => {
        assert.equal(o.userData.plantCasterPlacements, undefined, `${tier} must not attach plantCasterPlacements`);
    });
    assert.equal(plantCasterPoolSize(), 0, `${tier} leaves caster pool empty`);
    release(group);
}

// 2. Baked tier captures plantSurfaceMap + real plantCaster (and NO plantTopShadowMap),
//    shares one geometry across equal looks AND across re-tinted made species,
//    matches High's exact matrices for scaled/tilted/mirrored/seeded hand & bed plants,
//    and frees all caster buffers when released.
{
    const renderer = new Renderer();
    const {group: bakedYard} = await buildYard(plan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    const {group: highYard} = await buildYard(plan, kit, 'high', {
        viewing: true, renderer, canPrebake: () => false,
    });
    bakedYard.updateMatrixWorld(true);
    highYard.updateMatrixWorld(true);

    const mats = cardMaterials(bakedYard);
    assert.ok(mats.length >= 4, 'baked captures plant cards for presets, made species, and bed mix');
    for (const m of mats) {
        assert.ok(m.userData.plantSurfaceMap?.isTexture, 'baked captures plantSurfaceMap');
        assert.equal(m.userData.plantTopShadowMap, undefined, 'plantTopShadowMap must be removed');
        assert.ok(m.userData.plantCaster?.parts?.length >= 1, 'baked keeps real plantCaster geometry');
        for (const part of m.userData.plantCaster.parts) {
            assert.ok(part.geometry.attributes.position, 'caster keeps position');
            if (part.isLeaf) {
                assert.ok(part.geometry.attributes.uv, 'leaf caster keeps uv');
                assert.ok(part.alphaTest > 0, 'leaf caster keeps alphaTest');
                assert.ok(part.map, 'leaf caster keeps leaf map');
                if (part.seasonFoliage) {
                    assert.ok(part.geometry.attributes.seasonLeaf, 'deciduous leaf caster keeps seasonLeaf');
                }
            }
        }
    }

    // Verify vertex buffer sharing: oak-1 and oak-xform share one caster; sp-oak-tint shares BufferGeometries via pool!
    const oakBase = mats.find(m => m.userData.plantSpeciesLook === 'Oak Medium')?.userData.plantCaster;
    const oakTint = mats.find(m => m.userData.plantSpeciesLook === 'sp-oak-tint@1')?.userData.plantCaster;
    assert.ok(oakBase && oakTint, 'found base oak and tinted species casters');
    assert.equal(oakBase.parts.length, oakTint.parts.length);
    for (let i = 0; i < oakBase.parts.length; i++) {
        assert.equal(oakBase.parts[i].geometry, oakTint.parts[i].geometry,
            'looks with identical tree geometry share the same BufferGeometry');
    }

    // D3 & Finding 8: Honest check of EVERY hand and bed placement matched by index/id:
    //   1) caster is the exact shape shown on that placement's card material
    //   2) position, mirror sign, and all three transformed basis axes (direction AND scaled length) match High
    const extractAxes = mat => [0, 1, 2].map(col => {
        const v = new THREE.Vector3().setFromMatrixColumn(mat, col);
        const len = v.length();
        return {dir: v.clone().divideScalar(len || 1), len};
    });
    const assertAxesMatch = (bakedAxes, bakedRefScale, highAxes, highRefScale, label) => {
        for (let a = 0; a < 3; a++) {
            const dot = bakedAxes[a].dir.dot(highAxes[a].dir);
            assert.ok(dot > 0.9999, `${label} axis ${a} direction mismatch (dot=${dot})`);
            const bLen = bakedAxes[a].len * bakedRefScale[a];
            const hLen = highAxes[a].len * highRefScale[a];
            assert.ok(Math.abs(bLen - hLen) <= Math.max(1e-4, Math.abs(hLen) * 1e-4),
                `${label} axis ${a} length mismatch (${bLen} vs ${hLen})`);
        }
    };
    const collectBakedPlacements = root => {
        const hand = new Map(), bed = new Map();
        root.traverse(o => {
            const pls = o.userData?.plantCasterPlacements;
            if (!pls) return;
            const bedId = o.userData?.bedPlantsFor || o.parent?.userData?.bedPlantsFor || null;
            const instMeta = o.userData?.plantInstances || [];
            const cardMats = [];
            o.traverse(c => { if (c.isMesh && c.material?.name?.startsWith('plant card:')) cardMats.push(c.material); });
            for (let idx = 0; idx < pls.length; idx++) {
                const pl = pls[idx];
                if (!pl?.caster) continue;
                const matUsed = pl.material || cardMats[0];
                assert.equal(matUsed?.userData?.plantCaster, pl.caster,
                    'caster must be the exact shape shown on its card material');
                const worldMat = new THREE.Matrix4().multiplyMatrices(o.matrixWorld, pl.matrix);
                const mirrored = worldMat.determinant() < 0;
                const worldBox = new THREE.Box3();
                for (const part of pl.caster.parts) {
                    const pm = new THREE.Matrix4().multiplyMatrices(worldMat, part.matrix);
                    const b = part.geometry.boundingBox.clone().applyMatrix4(pm);
                    worldBox.union(b);
                }
                const base = new THREE.Vector3(
                    (worldBox.min.x + worldBox.max.x) * 0.5,
                    worldBox.min.y,
                    (worldBox.min.z + worldBox.max.z) * 0.5,
                );
                const height = worldBox.max.y - worldBox.min.y;
                const hLocal = pl.caster.bounds.max.y - pl.caster.bounds.min.y;
                const sz = pl.caster.size;
                const axes = extractAxes(worldMat);
                if (bedId) {
                    const list = bed.get(bedId) || [];
                    list.push({bedId, index: idx, base, height, mirrored, axes, refScale: [sz.x, sz.y, sz.z], worldMat});
                    bed.set(bedId, list);
                } else {
                    const meta = instMeta[idx];
                    assert.ok(meta && meta.yardPlantIndex !== undefined, 'hand placement carries stable yardPlantIndex');
                    hand.set(meta.yardPlantIndex, {
                        index: meta.yardPlantIndex, id: meta.pieceId, base, height, mirrored, axes,
                        refScale: [hLocal, hLocal, hLocal], worldMat,
                    });
                }
            }
        });
        return {hand, bed};
    };
    const collectHighPlacements = root => {
        const hand = new Map(), bed = new Map();
        root.traverse(o => {
            if (!o.isMesh || o.material?.name?.startsWith('plant card:')) return;
            let p = o, inPlants = false, bedId = null;
            while (p) {
                if (p.userData?.yardPart === 'plants') inPlants = true;
                if (p.userData?.bedPlantsFor) bedId = p.userData.bedPlantsFor;
                p = p.parent;
            }
            if (!inPlants) return;
            if (bedId) {
                const key = o.userData.bedPlantKey;
                if (!key) return;
                let list = bed.get(bedId);
                if (!list) { list = []; bed.set(bedId, list); }
                let rec = list.find(r => r.key === key);
                if (!rec) {
                    rec = {bedId, key, worldBox: new THREE.Box3(), localBox: new THREE.Box3(), axes: extractAxes(o.matrixWorld), mirrored: o.matrixWorld.determinant() < 0};
                    list.push(rec);
                }
                const lb = o.geometry.boundingBox ? o.geometry.boundingBox.clone() : new THREE.Box3().setFromBufferAttribute(o.geometry.attributes.position);
                rec.localBox.union(lb);
                rec.worldBox.union(lb.clone().applyMatrix4(o.matrixWorld));
            } else if (o.isInstancedMesh && o.userData.plantInstances) {
                const inst = new THREE.Matrix4();
                for (let i = 0; i < o.count; i++) {
                    const meta = o.userData.plantInstances[i];
                    const idx = meta.yardPlantIndex;
                    o.getMatrixAt(i, inst);
                    const wm = new THREE.Matrix4().multiplyMatrices(o.matrixWorld, inst);
                    let rec = hand.get(idx);
                    if (!rec) {
                        rec = {index: idx, id: meta.pieceId, worldBox: new THREE.Box3(), localBox: new THREE.Box3(), axes: extractAxes(wm), mirrored: wm.determinant() < 0};
                        hand.set(idx, rec);
                    }
                    const lb = o.geometry.boundingBox ? o.geometry.boundingBox.clone() : new THREE.Box3().setFromBufferAttribute(o.geometry.attributes.position);
                    rec.localBox.union(lb);
                    rec.worldBox.union(lb.clone().applyMatrix4(wm));
                }
            }
        });
        for (const rec of hand.values()) {
            const hLocal = rec.localBox.max.y - rec.localBox.min.y;
            rec.refScale = [hLocal, hLocal, hLocal];
            rec.base = new THREE.Vector3(
                (rec.worldBox.min.x + rec.worldBox.max.x) * 0.5,
                rec.worldBox.min.y,
                (rec.worldBox.min.z + rec.worldBox.max.z) * 0.5,
            );
            rec.height = rec.worldBox.max.y - rec.worldBox.min.y;
        }
        for (const list of bed.values()) {
            for (const rec of list) {
                const sz = rec.localBox.getSize(new THREE.Vector3());
                rec.refScale = [sz.x, sz.y, sz.z];
                rec.base = new THREE.Vector3(
                    (rec.worldBox.min.x + rec.worldBox.max.x) * 0.5,
                    rec.worldBox.min.y,
                    (rec.worldBox.min.z + rec.worldBox.max.z) * 0.5,
                );
                rec.height = rec.worldBox.max.y - rec.worldBox.min.y;
            }
        }
        return {hand, bed};
    };

    const {group: highBedYard} = await buildYard(plan, kit, 'high', {
        viewing: false, renderer, canPrebake: () => false,
    });
    highBedYard.updateMatrixWorld(true);

    const bakedPls = collectBakedPlacements(bakedYard);
    const highHandPls = collectHighPlacements(highYard).hand;
    const highBedPls = collectHighPlacements(highBedYard).bed;
    assert.equal(bakedPls.hand.size, 4, 'all 4 hand placements present');
    assert.equal(bakedPls.hand.size, highHandPls.size, 'hand placement count equals High');

    for (const [idx, bp] of bakedPls.hand) {
        const match = highHandPls.get(idx);
        assert.ok(match, `found High counterpart for hand placement index ${idx}`);
        assert.equal(bp.id, match.id, `hand placement id matches High (${bp.id} vs ${match.id})`);
        assert.ok(Math.hypot(bp.base.x - match.base.x, bp.base.z - match.base.z) < 2.5, `hand base XZ matches High`);
        assert.ok(Math.abs(bp.base.y - match.base.y) < 0.15, `base Y matches High (${bp.base.y} vs ${match.base.y})`);
        assert.ok(Math.abs(bp.height - match.height) / Math.max(match.height, 0.1) < 0.08,
            `height matches High (${bp.height} vs ${match.height})`);
        assertAxesMatch(bp.axes, bp.refScale, match.axes, match.refScale, `hand[${idx}:${bp.id}]`);
        assert.equal(bp.mirrored, match.mirrored, 'mirror sign matches High');
    }
    assert.ok(bakedPls.bed.size > 0 && bakedPls.bed.size === highBedPls.size, 'bed count matches High');
    for (const [bedId, bList] of bakedPls.bed) {
        const hList = highBedPls.get(bedId);
        assert.ok(hList && bList.length === hList.length, `bed ${bedId} placement count matches High`);
        for (let i = 0; i < bList.length; i++) {
            const bp = bList[i], match = hList[i];
            assert.ok(Math.hypot(bp.base.x - match.base.x, bp.base.z - match.base.z) < 1.0, `bed[${bedId}#${i}] base XZ matches High`);
            assert.ok(Math.abs(bp.base.y - match.base.y) < 0.1, `bed[${bedId}#${i}] base Y matches High`);
            assert.ok(Math.abs(bp.height - match.height) / Math.max(match.height, 0.1) < 0.05,
                `bed[${bedId}#${i}] height matches High (${bp.height} vs ${match.height})`);
            assertAxesMatch(bp.axes, bp.refScale, match.axes, match.refScale, `bed[${bedId}#${i}]`);
            assert.equal(bp.mirrored, match.mirrored, 'bed mirror matches High');
        }
    }
    // Verify a wrong yaw and an uneven horizontal scale both fail assertAxesMatch
    {
        const bp0 = bakedPls.hand.get(0);
        const hp0 = highHandPls.get(0);
        const wrongYaw = extractAxes(bp0.worldMat.clone().multiply(new THREE.Matrix4().makeRotationY(0.1)));
        assert.throws(() => assertAxesMatch(wrongYaw, bp0.refScale, hp0.axes, hp0.refScale, 'wrong-yaw'),
            /direction mismatch/, 'wrong yaw must fail placement axis check');
        const unevenScale = extractAxes(bp0.worldMat.clone().multiply(new THREE.Matrix4().makeScale(1.15, 1.0, 0.85)));
        assert.throws(() => assertAxesMatch(unevenScale, bp0.refScale, hp0.axes, hp0.refScale, 'uneven-scale'),
            /length mismatch/, 'uneven horizontal scale must fail placement axis check');
    }

    // Verify buildShadowCasters via createDaylight uses ONLY real caster geometry and ZERO plant cards
    const fakeScene = new THREE.Scene();
    fakeScene.add(bakedYard);
    const geoFloor = new THREE.PlaneGeometry(40, 40);
    geoFloor.rotateX(-Math.PI / 2);
    geoFloor.setAttribute('uv3', new THREE.Float32BufferAttribute([0.1,0.1, 0.9,0.1, 0.1,0.9, 0.9,0.9], 2));
    geoFloor.setAttribute('lmLightPage', new THREE.Float32BufferAttribute([0,0,0,0], 1));
    fakeScene.add(new THREE.Mesh(geoFloor, new THREE.MeshStandardMaterial()));
    const cpuR = new Renderer();
    cpuR.domElement = new EventTarget();
    cpuR.getContext = () => ({
        SCISSOR_BOX: 3, SCISSOR_TEST: 4, FRAMEBUFFER: 5, FRAMEBUFFER_COMPLETE: 6,
        isContextLost: () => false,
        getParameter: () => [0, 0, 100, 100],
        isEnabled: () => false,
        checkFramebufferStatus: () => 6,
    });
    cpuR.state = {viewport() {}, scissor() {}, setScissorTest() {}, buffers: {color: {setMask() {}}, depth: {setMask() {}}}};
    cpuR.getRenderTarget = () => null;
    cpuR.getClearColor = out => out.set(0);
    cpuR.getClearAlpha = () => 1;
    cpuR.getViewport = out => out;
    cpuR.getCurrentViewport = out => out;
    cpuR.getScissor = out => out;
    cpuR.getScissorTest = () => false;
    cpuR.setRenderTarget = () => {};
    cpuR.setClearColor = () => {};
    cpuR.clear = () => {};
    cpuR.info = {autoReset: true, render: {frame: 0, calls: 0, triangles: 0}};
    cpuR.render = sc => {
        for (const ch of sc.children) {
            if (ch.material?.name?.startsWith('daylight-shadow')) {
                assert.equal(ch.geometry.attributes.plantCardCrown, undefined, 'no plant picture may cast in Baked');
            }
        }
    };
    const dl = createDaylight({
        renderer: cpuR, scene: fakeScene, plan,
        manifest: {page: 64, pages: 1, vertexPages: 0, models: [], layers: []},
    });
    dl.update({sun: {direction: [0, 1, 0], rgb: [1, 1, 1]}});
    for (let i = 0; i < 40 && !dl.settled; i++) { dl.step({still: true}); await Promise.resolve(); }
    assert.ok(dl.stats().plantCasters.triangles > 50000, 'real plant caster triangles drawn');
    assert.ok(dl.stats().plantCasters.uniqueGeometries > 0, 'unique caster geometries tracked');
    dl.dispose();

    // Verify all caster geometries and surface maps are freed on release
    let surfaceDisposed = 0;
    const seenGeos = new Set();
    let geoDisposed = 0;
    for (const m of mats) {
        m.userData.plantSurfaceMap.addEventListener('dispose', () => surfaceDisposed++);
        for (const part of m.userData.plantCaster.parts) {
            if (!seenGeos.has(part.geometry)) {
                seenGeos.add(part.geometry);
                part.geometry.addEventListener('dispose', () => geoDisposed++);
            }
        }
    }
    release(bakedYard);
    release(highYard);
    release(highBedYard);
    assert.equal(surfaceDisposed, mats.length, 'releasePlants disposes plantSurfaceMap');
    assert.equal(geoDisposed, seenGeos.size, 'releasePlants disposes every shared plantCaster BufferGeometry');
    assert.equal(plantCasterPoolSize(), 0, 'caster geometry pool is empty after release');
}

// 3. D4: Capture switch enters yardPartKeys and placement reuse keys; test Low -> Baked and Baked -> Low
{
    const kLow = yardPartKeys(plan, kit, 'low', {viewing: true, bakedPlantCards: false});
    const kBaked = yardPartKeys(plan, kit, 'low', {viewing: true, bakedPlantCards: true});
    assert.notEqual(kLow.plants, kBaked.plants, 'D4: yardPartKeys.plants must include bakedPlantCards');

    const renderer = new Renderer();
    const {group: lowY} = await buildYard(plan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: false,
    });
    lowY.userData.adoptParts();
    // Low -> Baked reusing previous: must rebuild plants and capture surfaces + casters!
    const {group: bakedFromLow} = await buildYard(plan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true, previous: lowY,
    });
    bakedFromLow.userData.adoptParts();
    assert.ok(!bakedFromLow.userData.yardReusedParts.includes('plants'), 'Low -> Baked must not reuse plants part');
    const bMats = cardMaterials(bakedFromLow);
    assert.ok(bMats.length >= 4 && bMats.every(m => m.userData.plantSurfaceMap && m.userData.plantCaster),
        'Low -> Baked captures surface maps and casters for all hand and bed plants');
    let bakedHasPlacements = 0;
    bakedFromLow.traverse(o => { if (o.userData.plantCasterPlacements?.length) bakedHasPlacements++; });
    assert.ok(bakedHasPlacements >= 2, 'Low -> Baked attaches caster placements');
    disposeObject(lowY, {keepMaterials: bakedFromLow.userData.materials.values(), skipMaterials: lowY.userData.releasePlants(bakedFromLow.userData.materials.values())});

    // Baked -> Low reusing previous: must rebuild plants and NOT keep surface maps or casters!
    const {group: lowFromBaked} = await buildYard(plan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: false, previous: bakedFromLow,
    });
    lowFromBaked.userData.adoptParts();
    assert.ok(!lowFromBaked.userData.yardReusedParts.includes('plants'), 'Baked -> Low must not reuse plants part');
    for (const m of cardMaterials(lowFromBaked)) {
        assert.equal(m.userData.plantSurfaceMap, undefined, 'Baked -> Low must not keep plantSurfaceMap');
        assert.equal(m.userData.plantCaster, undefined, 'Baked -> Low must not keep plantCaster');
    }
    lowFromBaked.traverse(o => {
        assert.equal(o.userData.plantCasterPlacements, undefined, 'Baked -> Low must not keep plantCasterPlacements');
    });
    disposeObject(bakedFromLow, {keepMaterials: lowFromBaked.userData.materials.values(), skipMaterials: bakedFromLow.userData.releasePlants(lowFromBaked.userData.materials.values())});
    assert.equal(plantCasterPoolSize(), 0, 'Baked -> Low frees all Baked caster geometries when old yard releases');
    release(lowFromBaked);
}

// 4. D5: A rejected yard build frees the casters and pictures it made, and keeps those it borrowed
{
    const renderer = new Renderer();
    const prevPlan = {
        buildings: [],
        site: {
            lot: [[-40, -40], [40, -40], [40, 40], [-40, 40]],
            planting: [{id: 'oak-1', preset: 'Oak Medium', at: [0, 0], height: 22, seed: 5}],
        },
    };
    const nextPlan = {
        buildings: [],
        site: {
            lot: [[-40, -40], [40, -40], [40, 40], [-40, 40]],
            planting: [
                {id: 'oak-1', preset: 'Oak Medium', at: [0, 0], height: 22, seed: 5},
                {id: 'pine-new', preset: 'Pine Medium', at: [16, 0], height: 24, seed: 2},
            ],
        },
    };
    const {group: prevYard} = await buildYard(prevPlan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    prevYard.userData.adoptParts();
    const oakCardMat = cardMaterials(prevYard)[0];
    const oakCaster = oakCardMat.userData.plantCaster;
    let oakTexDisposed = 0, oakSurfDisposed = 0;
    oakCardMat.map.addEventListener('dispose', () => oakTexDisposed++);
    oakCardMat.userData.plantSurfaceMap.addEventListener('dispose', () => oakSurfDisposed++);
    const poolBefore = plantCasterPoolSize();

    // Force buildYard to reject AFTER plants (including Pine Medium) were built by injecting a rejecting material ready promise
    const failMats = new Map(prevYard.userData.materials);
    const badMat = new THREE.MeshStandardMaterial({name: 'fail-ready'});
    badMat.userData.ready = Promise.reject(new Error('simulated build rejection'));
    failMats.set('injected:fail', badMat);

    let rejected = false;
    try {
        await buildYard(nextPlan, kit, 'low', {
            viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
            previous: prevYard, materials: failMats,
        });
    } catch (err) {
        rejected = /simulated build rejection/.test(String(err));
    }
    assert.equal(rejected, true, 'D5: test triggered a rejected buildYard');
    assert.equal(plantCasterPoolSize(), poolBefore, 'D5: rejected buildYard must free newly made Pine casters');
    assert.equal(oakCaster.disposed, false, 'D5: rejected buildYard must keep borrowed Oak caster');
    assert.equal(oakTexDisposed, 0, 'D5: rejected buildYard must keep borrowed Oak picture');
    assert.equal(oakSurfDisposed, 0, 'D5: rejected buildYard must keep borrowed Oak surface map');

    // Finding 4a: caller's materials map must have no leaked Pine entries; retry with same map makes fresh Pine caster
    for (const [k, m] of failMats) {
        if (k === 'injected:fail') continue;
        assert.ok(!k.includes('Pine Medium'), `F4a: leaked rejected Pine entry in caller materials map: ${k}`);
        assert.ok(!m.userData?.plantCaster?.disposed, `F4a: caller materials map holds disposed caster for ${k}`);
    }
    failMats.delete('injected:fail');
    const {group: retryYard} = await buildYard(nextPlan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
        previous: prevYard, materials: failMats,
    });
    retryYard.userData.adoptParts();
    let pineCaster = null;
    retryYard.traverse(o => {
        for (const pl of o.userData?.plantCasterPlacements || []) {
            if (pl?.caster?.lookKey === 'Pine Medium') pineCaster = pl.caster;
        }
    });
    assert.ok(pineCaster, 'F4a: retry yard has Pine caster');
    assert.equal(pineCaster.disposed, false, 'F4a: retry yard made a fresh non-disposed Pine caster');
    assert.ok(plantCasterPoolSize() > poolBefore, 'F4a: pool holds fresh Pine caster');

    // Finding 4b: mid-part rejection releases detached scratch geometry & newly cached card/surface/caster ONCE
    {
        const geoDisposals = new Map(), matDisposals = new Map(), texDisposals = new Map();
        const origGeoDispose = THREE.BufferGeometry.prototype.dispose;
        const origMatDispose = THREE.Material.prototype.dispose;
        const origTexDispose = THREE.Texture.prototype.dispose;
        THREE.BufferGeometry.prototype.dispose = function() {
            geoDisposals.set(this, (geoDisposals.get(this) || 0) + 1);
            return origGeoDispose.call(this);
        };
        THREE.Material.prototype.dispose = function() {
            matDisposals.set(this, (matDisposals.get(this) || 0) + 1);
            return origMatDispose.call(this);
        };
        THREE.Texture.prototype.dispose = function() {
            texDisposals.set(this, (texDisposals.get(this) || 0) + 1);
            return origTexDispose.call(this);
        };
        try {
            const scratchMats = new Map();
            let drawCalls = 0;
            const poolStart = plantCasterPoolSize();
            let midRejected = false;
            try {
                await buildYard(nextPlan, kit, 'low', {
                    viewing: false, renderer, canPrebake: () => false, bakedPlantCards: true,
                    materials: scratchMats,
                    drawPlantCards: () => {
                        drawCalls++;
                        if (drawCalls > 2) throw new Error('simulated mid-plants scratch failure');
                        return true;
                    },
                });
            } catch (err) {
                midRejected = /simulated mid-plants scratch failure/.test(String(err));
            }
            assert.equal(midRejected, true, 'F4b: mid-plants failure rejected');
            assert.equal(scratchMats.size, 0, 'F4b: caller map rolled back to empty');
            assert.equal(plantCasterPoolSize(), poolStart, 'F4b: mid-plants casters freed');
            assert.ok(geoDisposals.size > 0, 'F4b: detached scratch geometries were disposed');
            for (const [, n] of geoDisposals) assert.equal(n, 1, 'F4b: each geometry disposed exactly once');
            for (const [, n] of matDisposals) assert.equal(n, 1, 'F4b: each material disposed exactly once');
            for (const [, n] of texDisposals) assert.equal(n, 1, 'F4b: each texture disposed exactly once');
        } finally {
            THREE.BufferGeometry.prototype.dispose = origGeoDispose;
            THREE.Material.prototype.dispose = origMatDispose;
            THREE.Texture.prototype.dispose = origTexDispose;
        }
    }

    // Finding 4c: failure AFTER neutral yard is created disposes neutral yard once and preserves prevNeutral
    {
        const prevNeutral = retryYard.userData.bakeNeutral;
        assert.ok(prevNeutral, 'F4c: retryYard has bakeNeutral');
        const prevNeutralGeos = new Set(), prevNeutralMats = new Set();
        prevNeutral.traverse(o => {
            if (o.geometry) prevNeutralGeos.add(o.geometry);
            if (o.material) for (const m of [].concat(o.material)) prevNeutralMats.add(m);
        });
        const geoDisposals = new Map(), matDisposals = new Map();
        const origGeoDispose = THREE.BufferGeometry.prototype.dispose;
        const origMatDispose = THREE.Material.prototype.dispose;
        THREE.BufferGeometry.prototype.dispose = function() {
            geoDisposals.set(this, (geoDisposals.get(this) || 0) + 1);
            return origGeoDispose.call(this);
        };
        THREE.Material.prototype.dispose = function() {
            matDisposals.set(this, (matDisposals.get(this) || 0) + 1);
            return origMatDispose.call(this);
        };
        try {
            // Change lot slightly so neutral yard builds fresh terrain (not purely reused), then throw right after neutral finishes
            const postNeutralPlan = {
                buildings: [],
                site: {
                    lot: [[-45, -45], [45, -45], [45, 45], [-45, 45]],
                    planting: nextPlan.site.planting,
                },
            };
            let nbReads = 0;
            const stage = {
                centre: [0, 0], radius: 80,
                get neighbourhood() {
                    nbReads++;
                    // Reads 1..2: outer yardPartKeys + terrain; Reads 3..4: neutral yardPartKeys + terrain; Read 5: right after neutral = await buildYard(...)!
                    if (nbReads >= 5) throw new Error('simulated post-neutral failure');
                    return false;
                },
            };
            const poolStart = plantCasterPoolSize();
            const postMats = new Map(retryYard.userData.materials);
            let postRejected = false;
            try {
                await buildYard(postNeutralPlan, kit, 'low', {
                    viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
                    previous: retryYard, materials: postMats, stage,
                });
            } catch (err) {
                postRejected = /simulated post-neutral failure/.test(String(err));
            }
            assert.equal(postRejected, true, 'F4c: post-neutral failure rejected');
            assert.equal(plantCasterPoolSize(), poolStart, 'F4c: caster pool unchanged');
            assert.ok(geoDisposals.size > 0, 'F4c: neutral yard geometries were disposed');
            for (const g of prevNeutralGeos) assert.equal(geoDisposals.get(g) || 0, 0, 'F4c: borrowed prevNeutral geometry untouched');
            for (const m of prevNeutralMats) assert.equal(matDisposals.get(m) || 0, 0, 'F4c: borrowed prevNeutral material untouched');
            for (const [, n] of geoDisposals) assert.equal(n, 1, 'F4c: each owned/neutral geometry disposed once');
            for (const [, n] of matDisposals) assert.equal(n, 1, 'F4c: each owned/neutral material disposed once');
        } finally {
            THREE.BufferGeometry.prototype.dispose = origGeoDispose;
            THREE.Material.prototype.dispose = origMatDispose;
        }
    }

    // Round 3 Finding 5: cleanupRejected() must track build-owned materials and writes only,
    //                    leaving concurrent caller insertions untouched and restoring replaced entries only if still ours.
    {
        let rejectReady, markReadyAwaited, readyReads = 0;
        const readyAwaited = new Promise(r => { markReadyAwaited = r; });
        const deferredReady = new Promise((_res, rej) => { rejectReady = rej; });
        const gateMat = new THREE.MeshStandardMaterial({name: 'deferred-gate'});
        Object.defineProperty(gateMat.userData, 'ready', {
            get() {
                readyReads++;
                // Read 1 happens inside pool before water-ripples is written; gate on Read 2 (final readiness wait)
                if (readyReads < 2) return Promise.resolve();
                markReadyAwaited();
                return deferredReady;
            },
            enumerable: true, configurable: true,
        });

        const callerMats = new Map(prevYard.userData.materials);
        callerMats.set('injected:gate', gateMat);

        // Pre-populate a key that this build will replace (water-ripples:pool:0) so we can verify restoration
        const poolPlan = {
            buildings: [],
            site: {
                lot: [[-40, -40], [40, -40], [40, 40], [-40, 40]],
                pool: {
                    id: 'pool:0',
                    polygon: [[-10, -10], [10, -10], [10, 10], [-10, 10]],
                    depth: 5,
                    drive: {entity: 'switch.pool_pump'},
                },
                planting: nextPlan.site.planting,
            },
        };
        const oldReplacedMat = new THREE.MeshStandardMaterial({name: 'caller-old-water'});
        let oldReplacedDisposed = 0;
        oldReplacedMat.addEventListener('dispose', () => oldReplacedDisposed++);
        callerMats.set('water-ripples:pool:0', oldReplacedMat);

        // Also pre-populate a second key that we will overwrite from the caller side mid-build
        const callerMat = new THREE.MeshStandardMaterial({name: 'caller-concurrent'});
        const callerTex = new THREE.DataTexture(new Uint8Array([10, 20, 30, 255]), 1, 1, THREE.RGBAFormat);
        callerMat.map = callerTex;
        let callerMatDisposed = 0, callerTexDisposed = 0;
        callerMat.addEventListener('dispose', () => callerMatDisposed++);
        callerTex.addEventListener('dispose', () => callerTexDisposed++);

        const callerOverrideMat = new THREE.MeshStandardMaterial({name: 'caller-override-pine'});
        let callerOverrideDisposed = 0;
        callerOverrideMat.addEventListener('dispose', () => callerOverrideDisposed++);

        const poolStart = plantCasterPoolSize();
        const buildPromise = buildYard(poolPlan, kit, 'low', {
            viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
            previous: prevYard, materials: callerMats,
        });

        // Wait until the build has written its materials and reached the ready gate
        await readyAwaited;
        const builtWaterMat = callerMats.get('water-ripples:pool:0');
        assert.notEqual(builtWaterMat, oldReplacedMat, 'R3.5 setup: build replaced water-ripples:pool:0');
        let builtWaterDisposed = 0;
        builtWaterMat.addEventListener('dispose', () => builtWaterDisposed++);

        // Find the Pine plant_card key that this build inserted, and overwrite it from the caller side
        const pineKey = [...callerMats.keys()].find(k => k.startsWith('plant_card:') && k.includes('Pine Medium'));
        assert.ok(pineKey, 'R3.5 setup: build inserted Pine Medium card key');
        const builtPineMat = callerMats.get(pineKey);
        let builtPineDisposed = 0;
        builtPineMat.addEventListener('dispose', () => builtPineDisposed++);
        callerMats.set(pineKey, callerOverrideMat);

        // Concurrently insert a brand-new caller-owned material while the build is waiting!
        callerMats.set('caller:concurrent', callerMat);

        // Reject the build
        rejectReady(new Error('simulated concurrent rejection'));
        let gotReject = false;
        try { await buildPromise; } catch (e) { gotReject = /simulated concurrent rejection/.test(String(e)); }
        assert.equal(gotReject, true, 'R3.5: build rejected as expected');

        // 1. Concurrent caller insertion stays untouched and undisposed
        assert.equal(callerMats.get('caller:concurrent'), callerMat, 'R3.5: concurrent caller entry must remain in map');
        assert.equal(callerMatDisposed, 0, 'R3.5: concurrent caller material must not be disposed');
        assert.equal(callerTexDisposed, 0, 'R3.5: concurrent caller texture must not be disposed');

        // 2. Entry replaced by this build (still holding ours) is put back, and ours is disposed
        assert.equal(callerMats.get('water-ripples:pool:0'), oldReplacedMat, 'R3.5: replaced entry put back when map still held ours');
        assert.equal(oldReplacedDisposed, 0, 'R3.5: original replaced material must not be disposed');
        assert.equal(builtWaterDisposed, 1, 'R3.5: build replacement material disposed once');

        // 3. Entry written by this build then overwritten by caller keeps caller's override, while ours is disposed
        assert.equal(callerMats.get(pineKey), callerOverrideMat, 'R3.5: caller override kept when map no longer holds ours');
        assert.equal(callerOverrideDisposed, 0, 'R3.5: caller override material must not be disposed');
        assert.equal(builtPineDisposed, 1, 'R3.5: build overwritten material still disposed once');
        assert.equal(plantCasterPoolSize(), poolStart, 'R3.5: build casters still freed');

        // 4. Successful build preserves caller's materials map identity
        const okMats = new Map();
        const {group: okYard} = await buildYard(prevPlan, kit, 'low', {
            viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true, materials: okMats,
        });
        assert.equal(okYard.userData.materials, okMats, 'R3.5: successful build keeps caller materials map identity');
        release(okYard);

        // Round 4 Finding 2a: Late card inserted into previous.userData.materials AFTER build start
        //                     must NOT be disposed on rejection while previous still holds it.
        {
            const lateKey = 'plant_card:late-probe-card';
            const lateTex = new THREE.DataTexture(new Uint8Array([40, 120, 40, 255]), 1, 1, THREE.RGBAFormat);
            const lateSurf = new THREE.DataTexture(new Uint8Array([128, 128, 200, 255]), 1, 1, THREE.RGBAFormat);
            let lateMatDisposed = 0, lateTexDisposed = 0, lateSurfDisposed = 0, lateCasterDisposed = 0;
            const lateMat = new THREE.MeshStandardMaterial({name: 'plant card: Late Probe', map: lateTex});
            lateMat.userData.plantSurfaceMap = lateSurf;
            lateMat.userData.plantCaster = {dispose() { lateCasterDisposed++; }};
            lateMat.addEventListener('dispose', () => lateMatDisposed++);
            lateTex.addEventListener('dispose', () => lateTexDisposed++);
            lateSurf.addEventListener('dispose', () => lateSurfDisposed++);

            const probeMats = new Map(prevYard.userData.materials);
            const rejectMat = new THREE.MeshStandardMaterial({name: 'r4-2a-fail'});
            rejectMat.userData.ready = Promise.reject(new Error('r4-2a rejection'));
            probeMats.set('injected:r4-2a', rejectMat);

            const latePlan = {
                buildings: [],
                site: {
                    lot: [[-42, -42], [42, -42], [42, 42], [-42, 42]],
                    planting: nextPlan.site.planting,
                },
            };
            const pLate = buildYard(latePlan, kit, 'low', {
                viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
                previous: prevYard, materials: probeMats,
            });
            // Insert into previous.userData.materials AFTER borrowedMaterials snapshot (terrain yielded),
            // BEFORE the plants builder runs and copies previous.userData.materials into mats.
            prevYard.userData.materials.set(lateKey, lateMat);

            let caughtLate = false;
            try { await pLate; } catch (e) { caughtLate = /r4-2a rejection/.test(String(e)); }
            assert.equal(caughtLate, true, 'R4.2a: build rejected as expected');
            assert.equal(probeMats.has(lateKey), false, 'R4.2a: build write undone from caller map');
            assert.equal(prevYard.userData.materials.get(lateKey), lateMat, 'R4.2a: previous yard still references late card');
            assert.equal(lateMatDisposed, 0, 'R4.2a: late card in previous yard must NOT be disposed');
            assert.equal(lateTexDisposed, 0, 'R4.2a: late card texture in previous yard must NOT be disposed');
            assert.equal(lateSurfDisposed, 0, 'R4.2a: late card surface map in previous yard must NOT be disposed');
            assert.equal(lateCasterDisposed, 0, 'R4.2a: late card caster in previous yard must NOT be disposed');

            prevYard.userData.materials.delete(lateKey);
            lateMat.dispose();
            lateTex.dispose();
            lateSurf.dispose();
            rejectMat.dispose();
        }

        // Round 4 Finding 2b: Build-made card retained by caller under an untouched alias key
        //                     must NOT be disposed (nor its texture, surface map, or caster) on rejection.
        {
            let rejectAlias, markAliasReady, aliasReads = 0;
            const aliasReadyAwaited = new Promise(r => { markAliasReady = r; });
            const aliasDeferred = new Promise((_res, rej) => { rejectAlias = rej; });
            const aliasGate = new THREE.MeshStandardMaterial({name: 'r4-2b-gate'});
            Object.defineProperty(aliasGate.userData, 'ready', {
                get() {
                    aliasReads++;
                    markAliasReady();
                    return aliasDeferred;
                },
                enumerable: true, configurable: true,
            });

            const aliasMats = new Map(prevYard.userData.materials);
            aliasMats.set('injected:r4-2b', aliasGate);

            const pAlias = buildYard(nextPlan, kit, 'low', {
                viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
                previous: prevYard, materials: aliasMats,
            });
            await aliasReadyAwaited;

            const pineCardKey = [...aliasMats.keys()].find(k => k.startsWith('plant_card:') && k.includes('Pine Medium'));
            assert.ok(pineCardKey, 'R4.2b setup: build wrote Pine Medium plant_card key');
            const aliasedPine = aliasMats.get(pineCardKey);
            let aliasedDisposed = 0, aliasedTexDisposed = 0, aliasedSurfDisposed = 0;
            aliasedPine.addEventListener('dispose', () => aliasedDisposed++);
            aliasedPine.map?.addEventListener('dispose', () => aliasedTexDisposed++);
            aliasedPine.userData.plantSurfaceMap?.addEventListener('dispose', () => aliasedSurfDisposed++);
            const aliasedCaster = aliasedPine.userData.plantCaster;
            assert.ok(aliasedCaster, 'R4.2b setup: Pine card carries plantCaster');

            // Caller retains the build-made card under another untouched key
            aliasMats.set('caller:alias-pine', aliasedPine);

            rejectAlias(new Error('r4-2b rejection'));
            let caughtAlias = false;
            try { await pAlias; } catch (e) { caughtAlias = /r4-2b rejection/.test(String(e)); }
            assert.equal(caughtAlias, true, 'R4.2b: build rejected as expected');
            assert.equal(aliasMats.has(pineCardKey), false, 'R4.2b: build write undone from caller map');
            assert.equal(aliasMats.get('caller:alias-pine'), aliasedPine, 'R4.2b: caller alias stays in map');
            assert.equal(aliasedDisposed, 0, 'R4.2b: aliased build-made card must NOT be disposed');
            assert.equal(aliasedTexDisposed, 0, 'R4.2b: aliased build-made card texture must NOT be disposed');
            assert.equal(aliasedSurfDisposed, 0, 'R4.2b: aliased build-made card surface map must NOT be disposed');
            assert.equal(aliasedCaster.disposed, false, 'R4.2b: aliased build-made card caster must NOT be disposed');

            // Clean up the caller-retained alias so caster pool drains cleanly
            aliasMats.delete('caller:alias-pine');
            aliasedPine.dispose();
            aliasedPine.map?.dispose();
            aliasedPine.userData.plantSurfaceMap?.dispose();
            aliasedCaster.dispose();
            aliasGate.dispose();
        }

        oldReplacedMat.dispose();
        callerMat.dispose();
        callerTex.dispose();
        callerOverrideMat.dispose();
        gateMat.dispose();
    }

    disposeObject(prevYard, {keepMaterials: retryYard.userData.materials.values(), skipMaterials: prevYard.userData.releasePlants(retryYard.userData.materials.values())});
    release(retryYard);
    assert.equal(plantCasterPoolSize(), 0, 'D5: releasing yards empties caster pool');
}
console.log('Node tier isolation, caster sharing, High matrix parity, and disposal checks passed');
process.exit(0);
"""

SNOW_CENSUS = CENSUS_PREFIX + r"""
const {createBakedPlants}=await import(file('static/twin/baked/plants.js'));
const {plantCardPlane}=await import(file('static/twin/plant_card_geometry.js'));
const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
await test('real r187 Baked snow source assembly: twelve variants, two samplers, existing world position',()=>{
 for(const surface of [false,true])for(const instanced of [false,true])for(const atlas of [0,1,2]){
  const scene=new THREE.Scene(),geo=plantCardPlane(2,2,0),mat=new THREE.MeshStandardMaterial({map:new THREE.Texture()});
  Object.assign(mat.userData,{seasonFoliage:'card',seasonCardAtlas:atlas});
  if(surface)mat.userData.plantSurfaceMap=new THREE.Texture();
  if(instanced)mat.defines={PLANT_CARD_INSTANCING:1};
  const mesh=instanced?new THREE.InstancedMesh(geo,mat,1):new THREE.Mesh(geo,mat);scene.add(mesh);
  installStageHaze(scene,{}).prepare();
  const weather=installWeatherSurface(scene);weather.prepare(scene);
  const plants=createBakedPlants({scene});plants.apply();
  const renderer=new Renderer();renderer.toneMapping=THREE.NoToneMapping;
  const source=programSource(renderer,programs(renderer),scene,mesh,makeLights());
  const fragment=preprocess(source[2]),vertex=preprocess(source[1]);
  assert.equal(uniformBudget(source[2]).samplers.length,1+Number(surface));
  let slots=0;for(const m of vertex.matchAll(/^\s*(?:attribute|in)\s+(?:highp\s+|mediump\s+)?(\w+)\s+([^;]+);/gm))slots+=m[2].split(',').length*({mat4:4,mat3:3}[m[1]]||1);
  assert.ok(slots<=16,'vertex attribute slots '+slots);
  const lanes=[0,0,0,0,0];
  const seen=new Set();
  // A declaration may follow a uniform on the same line. The harness sets one
  // clipping plane; the live woods have none, so its varying does not count.
  for(const m of fragment.matchAll(/(?:^|;)\s*(?:varying|in)\s+(?:(?:highp|mediump|lowp)\s+)?(float|vec[234])\s+([^;(){}]+)(?=;)/gm))for(const part of m[2].split(',')){
   const [,name,count]=part.trim().match(/^(\w+)(?:\s*\[\s*(\d+)\s*\])?$/);if(name==='vClipPosition')continue;
   assert.ok(!seen.has(name));seen.add(name);lanes[m[1]==='float'?1:Number(m[1].slice(3))]+=Number(count||1);
  }
  const rows=lanes[4]+lanes[3]+Math.ceil(lanes[2]/2)+Math.ceil(Math.max(0,lanes[1]-lanes[3]-(lanes[2]%2)*2)/4);
 assert.ok(rows<=15,'packed varying rows '+rows);

  assert.equal((fragment.match(/uniform vec4 weatherSurface;/g)||[]).length,1);
  assert.equal((fragment.match(/vec3 plantCardSnow\(/g)||[]).length,1);
  assert.match(vertex,/vBakedPlantWorldPos = \(modelMatrix \* bpLocal\).xyz/);
  assert.equal((fragment.match(/bpSnowFar \+= plantCardSnow/g)||[]).length,surface?0:8);
  assert.doesNotMatch(fragment,/weatherWetScale|weatherDarkenWet|weatherRipple/,'Baked leaves keep their old rain behaviour');
  plants.dispose();weather.dispose();geo.dispose();mat.map.dispose();mat.userData.plantSurfaceMap?.dispose();mat.dispose();
 }
});finish();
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
import {createBakedPlants, evaluateBakedPlantLight, BAKED_PLANT_PARAMS} from '/twin/baked/plants.js';
import {createDaylight, daylightLook} from '/twin/baked/daylight.js';
import {installSeasons, seasonState} from '/twin/sky/seasons.js';
import {lookAt} from '/twin/sky/look.js';
import {installWeatherSurface} from '/twin/sky/weather_surface.js';
import {cardSurfacePatch} from '/twin/sky/seasons.js';
import {patchPlantCardLight} from '/twin/plant_card_light.js';
import {plantCardPlane} from '/twin/plant_card_geometry.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

const FT = 0.3048;

// Real Baked material, not a stand-in shader. Two atlases include an evergreen
// and the bare winter half; also draw a merged card, which uses world positions.
window.runBrowserSnowTests = function() {
    const renderer = new THREE.WebGLRenderer({antialias:false});
    renderer.toneMapping = THREE.NoToneMapping;
    const gl = renderer.getContext(), errors = [], results = [];
    renderer.debug.onShaderError = (gl,p,v,f) => errors.push([gl.getProgramInfoLog(p),gl.getShaderInfoLog(v),gl.getShaderInfoLog(f)].join('|'));
    const target = new THREE.WebGLRenderTarget(96,96,{type:THREE.FloatType});
    const camera = new THREE.OrthographicCamera(-1,1,1,-1,.1,10);
    camera.position.set(0,0,5);camera.lookAt(0,0,0);camera.updateMatrixWorld(true);
    // Leaf clusters as rows that lean up and down in turn, with mips: the blurred picture is the crown.
    const rows = (up,down,open) => {const d=new Uint8Array(64*64*4);for(let i=0;i<64*64;i++)d.set([128,(i>>6)&8?up:down,open,255],i*4);return d;};
    const relief = (...a) => {const t=new THREE.DataTexture(rows(...a),64,64);t.generateMipmaps=true;t.minFilter=THREE.LinearMipmapLinearFilter;t.magFilter=THREE.LinearFilter;t.needsUpdate=true;return t;};
    const texture = bytes => {const t=new THREE.DataTexture(new Uint8Array(bytes),1,1);t.needsUpdate=true;return t;};
    for(const surface of [false,true])for(const instanced of [false,true])for(const atlas of [0,1,2]) {
        const scene = new THREE.Scene(), weather = installWeatherSurface(scene);
        const map=texture([40,90,25,255]), surf=relief(230,60,255);
        const source=new THREE.MeshStandardMaterial({map,alphaTest:.4,side:THREE.DoubleSide});
        Object.assign(source.userData,{seasonFoliage:'card',seasonCardAtlas:atlas});
        if(surface)source.userData.plantSurfaceMap=surf;
        if(instanced)source.defines={PLANT_CARD_INSTANCING:1};
        const geo=plantCardPlane(2,2,0).translate(0,-1,0);
        geo.setAttribute('seasonLeaf',new THREE.Float32BufferAttribute([.2,.5,.2,.5,.2,.5,.2,.5],2));
        if(instanced)geo.setAttribute('plantSeason',new THREE.InstancedBufferAttribute(new Float32Array([.2,.5,0]),3));
        const mesh=instanced?new THREE.InstancedMesh(geo,source,2):new THREE.Mesh(geo,source);
        if(instanced){mesh.count=1;mesh.setMatrixAt(0,new THREE.Matrix4());}scene.add(mesh);
        weather.prepare(scene);
        const plants=createBakedPlants({scene});plants.apply();
        plants.setLight({sun:{direction:[0,1,0],rgb:[.3,.3,.3]},fill:{top:[.4,.4,.4],side:[.4,.4,.4],bottom:[.4,.4,.4]}});
        const material=mesh.material, shader={...THREE.ShaderLib.basic,uniforms:{}};material.onBeforeCompile(shader);
        // atlas 2 explicitly uses winter's bare half, atlas 1 evergreen stays leafy.
        shader.uniforms.seasonFoliage.value.set(atlas===2?0:1,0,atlas===2?1:0);
        const key=material.customProgramCacheKey(),version=material.version;
        const draw=(cm,wetness=0)=>{
            weather.update({snow_cm:cm,wetness,precip:wetness?'rain':'none',rate:wetness});renderer.setRenderTarget(target);renderer.setClearColor(0,0);renderer.clear();renderer.render(scene,camera);
            const data=new Float32Array(96*96*4);renderer.readRenderTargetPixels(target,0,0,96,96,data);return data;
        };
        // The pre-snow path assembled exactly as before this change.
        const reference=new THREE.MeshBasicMaterial({map,alphaTest:.4,side:THREE.DoubleSide});reference.defines={...material.defines};
        reference.onBeforeCompile=s=>{Object.assign(s.uniforms,shader.uniforms);cardSurfacePatch(s);patchPlantCardLight(s);};
        mesh.material=reference;const before=draw(0);mesh.material=material;
        // Edges on this card lie near .3, so a quarter cover (2 cm) is the partly covered step.
        const zero=draw(0),programs=renderer.info.programs.length,half=draw(2),full=draw(8),again=draw(0),rain=draw(0,1);
        const mean=data=>{let total=0,count=0;for(let i=0;i<data.length;i+=4)if(data[i+3]>.9){total+=data[i]+data[i+1]+data[i+2];count++;}if(!count)throw Error('snow card has no pixels');return total/count;};
        const same=(a,b)=>a.every((v,i)=>v===b[i]);
        let maxSamplers=0;
        for(const entry of renderer.info.programs){const p=entry.program;if(!p)continue;let n=0;for(let i=0;i<gl.getProgramParameter(p,gl.ACTIVE_UNIFORMS);i++){
            const u=gl.getActiveUniform(p,i);if(u.type===gl.SAMPLER_2D||u.type===gl.SAMPLER_CUBE)n+=u.size;
        }maxSamplers=Math.max(maxSamplers,n);}
        const row={surface,instanced,atlas,zeroSame:same(before,zero)&&same(zero,again)&&same(zero,rain),zero:mean(zero),half:mean(half),full:mean(full),
            noRecompile:programs===renderer.info.programs.length&&material.version===version&&material.customProgramCacheKey()===key,
            live:shader.uniforms.weatherSurface.value===weather.uniforms.weatherSurface.value,maxSamplers};
        // A card under a roof (weatherOpen 0) keeps its leaf colour in deep snow; without the attribute it is open.
        if(instanced){
            // Actual roof attributes: two instances, sheltered left and snowy right.
            mesh.count=2;
            geo.setAttribute('plantSeason',new THREE.InstancedBufferAttribute(new Float32Array([.2,.5,0,.2,.5,0]),3));
            mesh.setMatrixAt(0,new THREE.Matrix4().makeTranslation(-1.1,0,0));
            mesh.setMatrixAt(1,new THREE.Matrix4().makeTranslation(1.1,0,0));mesh.instanceMatrix.needsUpdate=true;
            geo.setAttribute('weatherOpen',new THREE.InstancedBufferAttribute(new Float32Array([0,1]),1));
            plants.apply();
            const bare=draw(0),snow=draw(8);let openGain=0,closedSame=true,closedCount=0,openCount=0;
            for(let y=0;y<96;y++)for(let x=0;x<96;x++){
                const i=(y*96+x)*4;if(bare[i+3]<.9)continue;
                if(x<48){closedCount++;for(let c=0;c<4;c++)if(bare[i+c]!==snow[i+c])closedSame=false;}
                else {openCount++;openGain+=snow[i]+snow[i+1]+snow[i+2]-bare[i]-bare[i+1]-bare[i+2];}
            }
            row.roofSame=closedSame&&closedCount>0&&openCount>0&&openGain>0;
            mesh.count=1;mesh.setMatrixAt(0,new THREE.Matrix4());mesh.instanceMatrix.needsUpdate=true;
        }else{
            geo.setAttribute('weatherOpen',new THREE.Float32BufferAttribute([0,0,0,0],1));row.roofSame=same(zero,draw(8));
        }
        geo.deleteAttribute('weatherOpen');row.openAgain=same(full,draw(8));
        if(surface){
            const gain=(...a)=>{surf.image.data.set(rows(...a));surf.needsUpdate=true;const bare=draw(0),snow=draw(8);return same(bare,snow)?0:mean(snow)-mean(bare);};
            row.underside=gain(60,0,255);row.trunk=gain(128,20,255);
            // Low in the crown every cluster leans further down; its upper sides still carry snow, also deep inside.
            row.high=gain(230,60,255);row.low=gain(175,20,255);row.deep=gain(230,60,0);
            // One even slope has no upper sides of its own: nothing without the blurred crown taken off.
            row.even=gain(230,230,255);
            const swap=paint=>{const n=512,d=new Uint8Array(n*n*4);for(let y=0;y<n;y++)for(let x=0;x<n;x++)d.set(paint(x,y),(y*n+x)*4);
                const t=new THREE.DataTexture(d,n,n);t.generateMipmaps=true;t.minFilter=THREE.LinearMipmapLinearFilter;t.magFilter=THREE.LinearFilter;t.needsUpdate=true;return t;};
            const holder=shader.uniforms.plantSurfaceMap,shown=(t)=>{holder.value=t;const bare=draw(0),snow=draw(8);holder.value=surf;t.dispose();return mean(snow)-mean(bare);};
            // Sparse twigs: no coverage left in the blurred picture reads as level, like a level crown around them.
            // Four texels in 32 by 32, under the pixel centres of this 96 pixel card.
            const twig=(x,y)=>[7,8].includes(x%32)&&[7,8].includes(y%32);
            if(atlas===0&&!instanced){
                row.sparse=shown(swap((x,y)=>twig(x,y)?[128,150,255,255]:[0,0,0,0]));
                row.sparseLevel=shown(swap((x,y)=>twig(x,y)?[128,150,255,255]:[128,128,255,255]));
            }
            if(atlas===1&&!instanced){
                // A few pixels wide: the leafy half is one even slope, the bare half leans down and must not bleed in.
                const wide=swap(()=>[40,90,25,255]);const old=material.map;material.map=wide;mesh.scale.setScalar(.05);mesh.updateMatrixWorld(true);
                row.farHalf=shown(swap(x=>x<256?[128,230,255,255]:[128,20,255,255]));
                material.map=old;wide.dispose();mesh.scale.setScalar(1);mesh.updateMatrixWorld(true);
            }
        }
        if(!surface&&!instanced&&atlas===0){
            const shifted=geo.clone().translate(2,0,0),merged=mergeGeometries([geo,shifted]);
            const original=mesh.geometry;mesh.geometry=merged;row.mergedZero=mean(draw(0));row.mergedSnow=mean(draw(8));
            mesh.geometry=original;merged.dispose();shifted.dispose();
        }
        results.push(row);plants.dispose();weather.dispose();geo.dispose();map.dispose();surf.dispose();source.dispose();reference.dispose();
    }
    renderer.setRenderTarget(null);target.dispose();const glError=gl.getError();renderer.dispose();return {results,errors,glError};
};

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

    // 3. Bug A: Free-standing tree (upright + tilted/mirrored) at 69, 26, and 8 degrees:
    //    low, middle, and top crown shade MUST ALL read >= 0.9 (exact self-exclusion with real casters).
    const freePlan = {
        buildings: [],
        site: {
            lot: [[-80, -80], [80, -80], [80, 80], [-80, 80]],
            planting: [
                {id: 'free-oak', preset: 'Oak Medium', at: [0, 0], height: 22, seed: 3},
                {id: 'free-tilted', preset: 'Oak Medium', at: [35, 35], height: 22, seed: 3, pitch: 12, roll: -8, rotation: 40, mirror_x: true},
            ],
        },
    };
    const freeScene = new THREE.Scene();
    const {group: freeYard} = await buildYard(freePlan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    for (const c of [...freeYard.children]) if (c.userData.yardPart !== 'plants') freeYard.remove(c);
    freeYard.scale.setScalar(FT);
    freeScene.add(freeYard);
    const freeGround = new THREE.Mesh(groundGeo.clone(), new THREE.MeshStandardMaterial());
    freeGround.visible = false;
    freeScene.add(freeGround);
    const freeSeasons = installSeasons(freeScene);
    freeSeasons.prepare(freeScene);
    const freePlants = createBakedPlants({renderer, scene: freeScene});
    freePlants.apply();
    const freeDl = createDaylight({
        renderer, scene: freeScene, plan: freePlan,
        manifest: {page: 64, pages: 1, vertexPages: 0, models: [], layers: []},
        shadowSize: 1024, plants: freePlants,
    });
    const freeTreeSun = {};
    for (const deg of [69, 26, 8]) {
        const r = deg * Math.PI / 180, az = 35 * Math.PI / 180;
        const d = [Math.cos(r) * Math.cos(az), Math.sin(r), Math.cos(r) * Math.sin(az)];
        freeDl.update(daylightLook({
            look: lookAt(deg, {altitude: -1, fraction: 0}, {shadows: true, overcast: 0, sunTransmittance: 1}),
            sunDirection: d, share: 1,
        }));
        await drainDaylight(freeDl);
        freeTreeSun[deg] = freePlants.crowns().map(c => [...c.lastSun]);
    }
    freeDl.dispose();
    freePlants.dispose();
    freeYard.userData.releasePlants?.();

    // 4. Bug D: Edge-on card fade in Baked material only - full 360 deg turn in 5 deg steps (no hole, no pop)
    const orbitPlan = {
        buildings: [],
        site: {
            lot: [[-40, -40], [40, -40], [40, 40], [-40, 40]],
            planting: [{id: 'orb-oak', preset: 'Oak Medium', at: [0, 0], height: 22, seed: 3}],
        },
    };
    const orbScene = new THREE.Scene();
    const {group: orbYard} = await buildYard(orbitPlan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    for (const c of [...orbYard.children]) if (c.userData.yardPart !== 'plants') orbYard.remove(c);
    orbYard.scale.setScalar(FT);
    orbScene.add(orbYard);
    const orbSeasons = installSeasons(orbScene);
    orbSeasons.prepare(orbScene);
    const orbPlants = createBakedPlants({renderer, scene: orbScene});
    orbPlants.apply();
    orbPlants.setLight(dlLook);
    const orbRt = new THREE.WebGLRenderTarget(192, 192, {format: THREE.RGBAFormat, type: THREE.UnsignedByteType});
    const orbCam = new THREE.PerspectiveCamera(35, 1, 0.2, 100);
    const orbitCounts = [];
    for (let deg = 0; deg < 360; deg += 5) {
        const rad = deg * Math.PI / 180;
        orbCam.position.set(Math.cos(rad) * 14, 4.7, Math.sin(rad) * 14);
        orbCam.lookAt(0, 3.5, 0);
        orbCam.updateMatrixWorld(true);
        renderer.setRenderTarget(orbRt);
        renderer.setClearColor(0x000000, 0);
        renderer.clear(true, true, true);
        renderer.render(orbScene, orbCam);
        const buf = new Uint8Array(192 * 192 * 4);
        renderer.readRenderTargetPixels(orbRt, 0, 0, 192, 192, buf);
        let n = 0;
        for (let i = 3; i < buf.length; i += 4) if (buf[i] > 200) n++;
        orbitCounts.push(n);
    }
    renderer.setRenderTarget(null);
    orbRt.dispose();
    orbPlants.dispose();
    orbYard.userData.releasePlants?.();

    // 5. Bug E: Attaching plants AFTER daylight's sun redraw samples crowns on their own without redrawing sun pages
    const lateScene = new THREE.Scene();
    const {group: lateYard} = await buildYard(pairPlan, kit, 'low', {
        viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
    });
    for (const c of [...lateYard.children]) if (c.userData.yardPart !== 'plants') lateYard.remove(c);
    lateYard.scale.setScalar(FT);
    lateScene.add(lateYard);
    const lateGround = new THREE.Mesh(groundGeo.clone(), new THREE.MeshStandardMaterial());
    lateGround.visible = false;
    lateScene.add(lateGround);
    const lateSeasons = installSeasons(lateScene);
    lateSeasons.prepare(lateScene);
    // Start and FINISH daylight sun redraw BEFORE plants.apply() / setPlants()!
    const lateDl = createDaylight({
        renderer, scene: lateScene, plan: pairPlan,
        manifest: {page: 64, pages: 1, vertexPages: 0, models: [], layers: []},
        shadowSize: 1024,
    });
    lateDl.update(pairLook);
    await drainDaylight(lateDl);
    const redrawsBeforeAttach = lateDl.stats().redraws;
    const latePlants = createBakedPlants({renderer, scene: lateScene});
    latePlants.apply();
    latePlants.setLight(pairLook);
    lateDl.setPlants(latePlants);
    const busyDuringCrownOnly = lateDl.busy;
    await drainDaylight(lateDl);
    const redrawsAfterAttach = lateDl.stats().redraws;
    const lateShadeByX = latePlants.crowns().map(c => ({x: c.center[0], sun: [...c.lastSun]})).sort((a, b) => a.x - b.x);
    lateDl.dispose();
    latePlants.dispose();
    lateYard.userData.releasePlants?.();

    // 6. C: Bush half under an eave must reflect its sunlit outer half (not 0 from centre-line-only sampling)
    let eaveBushSun = null;
    {
        const eaveScene = new THREE.Scene();
        const eGround = new THREE.Mesh(groundGeo.clone(), new THREE.MeshStandardMaterial());
        eGround.visible = false;
        eaveScene.add(eGround);
        // Overhanging roof eave covering x in [-10, 0.25] m at y = 4.0 m:
        // Bush at x = 0 (radius ~ 0.9 m) has its center (x=0) directly under the eave at 69 deg sun from -X?
        // Put sun straight overhead (0, 1, 0): eave covers x <= 0.15 m, so center x=0 is shadowed (0.0),
        // while the +X outer half of the bush (x in [0.15, 0.9]) is in FULL SUN!
        const eave = new THREE.Mesh(new THREE.BoxGeometry(10, 0.3, 10), new THREE.MeshStandardMaterial());
        eave.name = 'roof';
        eave.position.set(-4.85, 4.0, 0);
        eaveScene.add(eave);
        const eavePlan = {
            buildings: [],
            site: {
                lot: [[-40, -40], [40, -40], [40, 40], [-40, 40]],
                planting: [{id: 'eave-bush', preset: 'Bush 1', at: [0, 0], height: 6, seed: 1}],
            },
        };
        const {group: eYard} = await buildYard(eavePlan, kit, 'low', {
            viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
        });
        for (const c of [...eYard.children]) if (c.userData.yardPart !== 'plants') eYard.remove(c);
        eYard.scale.setScalar(FT);
        eaveScene.add(eYard);
        const eSeasons = installSeasons(eaveScene);
        eSeasons.prepare(eaveScene);
        const ePlants = createBakedPlants({renderer, scene: eaveScene});
        ePlants.apply();
        const eDl = createDaylight({
            renderer, scene: eaveScene, plan: eavePlan,
            manifest: {page: 64, pages: 1, vertexPages: 0, models: [], layers: []},
            shadowSize: 1024, plants: ePlants,
        });
        eDl.update(daylightLook({
            look: lookAt(85, {altitude: -1, fraction: 0}, {shadows: true, overcast: 0, sunTransmittance: 1}),
            sunDirection: [0, 1, 0], share: 1,
        }));
        await drainDaylight(eDl);
        eaveBushSun = [...ePlants.crowns()[0].lastSun];
        eDl.dispose(); ePlants.dispose(); eYard.userData.releasePlants?.();
    }

    // 7. D7: Overlapping crowns approximation:
    //    Stage 1 catches house wall beside/inside crown OBB; Stage 2 catches separated neighbor outside OBB;
    //    Stage 2 skips overlapping plant foliage inside crown A's OBB along the sun ray.
    let overlapResult = null;
    {
        const ovScene = new THREE.Scene();
        const ovGround = new THREE.Mesh(groundGeo.clone(), new THREE.MeshStandardMaterial());
        ovGround.visible = false;
        ovScene.add(ovGround);
        // Sun from +X at 22 deg:
        // Crown A at x = 0 (Oak Large, 26 ft -> radius ~3.5 m).
        // Overlapping Crown B at x = +4 ft (+1.2 m, deep inside A's OBB!).
        const ovPlan = {
            buildings: [],
            site: {
                lot: [[-50, -50], [50, -50], [50, 50], [-50, 50]],
                planting: [
                    {id: 'ov-a', preset: 'Oak Large', at: [0, 0], height: 26, seed: 4},
                    {id: 'ov-b', preset: 'Bush 1', at: [4, 0], height: 6, seed: 1},
                ],
            },
        };
        const {group: ovYard} = await buildYard(ovPlan, kit, 'low', {
            viewing: true, renderer, canPrebake: () => false, bakedPlantCards: true,
        });
        for (const c of [...ovYard.children]) if (c.userData.yardPart !== 'plants') ovYard.remove(c);
        ovYard.scale.setScalar(FT);
        ovScene.add(ovYard);
        const ovSeasons = installSeasons(ovScene);
        ovSeasons.prepare(ovScene);
        const ovPlants = createBakedPlants({renderer, scene: ovScene});
        ovPlants.apply();
        const ovDl = createDaylight({
            renderer, scene: ovScene, plan: ovPlan,
            manifest: {page: 64, pages: 1, vertexPages: 0, models: [], layers: []},
            shadowSize: 1024, plants: ovPlants,
        });
        ovDl.update(pairLook);
        await drainDaylight(ovDl);
        const oakCrown = ovPlants.crowns().find(c => c.halfHeight > 2.0);
        overlapResult = {oakSunWithInnerBush: [...oakCrown.lastSun]};
        ovDl.dispose(); ovPlants.dispose(); ovYard.userData.releasePlants?.();
    }

    // 8. D8: Composed colour (albedo * albedoLight + sheen) in GPU shader matches evaluateBakedPlantLight
    let d8Parity = null;
    {
        const sScene = new THREE.Scene();
        const albedo = [0.24, 0.48, 0.16];
        const colTex = new THREE.DataTexture(
            new Uint8Array([Math.round(albedo[0] * 255), Math.round(albedo[1] * 255), Math.round(albedo[2] * 255), 255]),
            1, 1, THREE.RGBAFormat,
        );
        colTex.colorSpace = THREE.LinearSRGBColorSpace;
        colTex.needsUpdate = true;
        // Surface map: nx = 0.25, ny = 0.50 -> r = (0.25*0.5+0.5)*255 = 159, g = (0.5*0.5+0.5)*255 = 191, open = 0.75 -> b = 191
        const rB = 159, gB = 191, bB = 191;
        const surfTex = new THREE.DataTexture(new Uint8Array([rB, gB, bB, 255]), 1, 1, THREE.RGBAFormat);
        surfTex.colorSpace = THREE.LinearSRGBColorSpace;
        surfTex.needsUpdate = true;
        const mat = new THREE.MeshStandardMaterial({
            name: 'plant card: Parity', map: colTex, alphaTest: 0.45, side: THREE.DoubleSide, roughness: 1,
        });
        mat.userData.seasonCardAtlas = 0;
        mat.userData.seasonFoliage = 'card';
        mat.userData.plantSurfaceMap = surfTex;
        const geo = new THREE.PlaneGeometry(2, 2);
        // plantCardCrown: edge=(1,0,0), cross=(0,0,1), up=(0,1,0) so radius=1, halfHeight=1, center=(0,0,0)
        const crownArr = new Float32Array(4 * 9);
        for (let i = 0; i < 4; i++) crownArr.set([1, 0, 0, 0, 0, 1, 0, 1, 0], i * 9);
        geo.setAttribute('plantCardCrown', new THREE.BufferAttribute(crownArr, 9));
        geo.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute([0.2, 0.5, 0.2, 0.5, 0.2, 0.5, 0.2, 0.5], 2));
        const mesh = new THREE.Mesh(geo, mat);
        sScene.add(mesh);
        const sSeasons = installSeasons(sScene);
        sSeasons.prepare(sScene);
        sSeasons.update(seasonState(new Date(), 40, {}, {preview: 'summer'}));
        const sPlants = createBakedPlants({renderer, scene: sScene});
        sPlants.apply();
        const sunDirP = [0.4, 0.6, 0.69282032];
        const sunRgbP = [2.1, 1.8, 1.3];
        const fillTopP = [0.12, 0.15, 0.21], fillSideP = [0.22, 0.24, 0.23], fillBotP = [0.28, 0.27, 0.21];
        sPlants.setLight({
            sun: {direction: sunDirP, rgb: sunRgbP},
            fill: {top: fillTopP, side: fillSideP, bottom: fillBotP},
        });
        sPlants.setCrownSun(new Float32Array([0.8, 0.8, 0.8]));
        const oCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 10);
        oCam.position.set(0, 0, 5);
        oCam.lookAt(0, 0, 0);
        oCam.updateMatrixWorld(true);
        const fRt = new THREE.WebGLRenderTarget(16, 16, {format: THREE.RGBAFormat, type: THREE.FloatType});
        const savedTM = renderer.toneMapping;
        renderer.toneMapping = THREE.NoToneMapping;
        renderer.setRenderTarget(fRt);
        renderer.setClearColor(0, 0);
        renderer.clear();
        renderer.render(sScene, oCam);
        const fBuf = new Float32Array(16 * 16 * 4);
        renderer.readRenderTargetPixels(fRt, 0, 0, 16, 16, fBuf);
        renderer.setRenderTarget(null);
        renderer.toneMapping = savedTM;
        // Center pixel (8, 8): uv = (8.5/16, 8.5/16) -> cardPos = (2*u-1, 2*v-1, 0) = (1/16, 1/16, 0)
        const idx = (8 * 16 + 8) * 4;
        const gpuRgb = [fBuf[idx], fBuf[idx + 1], fBuf[idx + 2]];
        const nxRaw = (rB / 255) * 2 - 1, nyRaw = (gB / 255) * 2 - 1;
        const nzRaw = Math.sqrt(Math.max(0, 1 - nxRaw * nxRaw - nyRaw * nyRaw));
        const sb = BAKED_PLANT_PARAMS.sideBoost;
        const nLen = Math.hypot(nxRaw * sb, nyRaw * sb, nzRaw) || 1;
        const nx = (nxRaw * sb) / nLen, ny = (nyRaw * sb) / nLen, nz = nzRaw / nLen;
        const open = bB / 255;
        const jsRes = evaluateBakedPlantLight({
            normal: [nx, ny, nz],
            openness: open,
            cardPos: [1 / 16, 1 / 16, 0],
            radiusSq: 1,
            halfHeight: 1,
            sunDir: sunDirP,
            sunRgb: sunRgbP,
            fillTop: fillTopP,
            fillSide: fillSideP,
            fillBottom: fillBotP,
            viewRay: [0, 0, -1],
            extSun: 0.8,
            bare: false,
        });
        const jsRgb = [0, 1, 2].map(c => (Math.round(albedo[c] * 255) / 255) * jsRes.albedoLight[c] + jsRes.sheen[c]);
        d8Parity = {gpuRgb, jsRgb, sheen: jsRes.sheen};
        fRt.dispose(); sPlants.dispose(); colTex.dispose(); surfTex.dispose(); geo.dispose(); mat.dispose();
    }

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
        freeTreeSun, orbitCounts,
        lateOrder: {redrawsBeforeAttach, redrawsAfterAttach, busyDuringCrownOnly, lateShadeByX},
        eaveBushSun, overlapResult, d8Parity,
        glError,
    };
};
</script></body></html>
"""


def run_browser():
    from playwright.sync_api import sync_playwright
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
                snow = page.evaluate('window.runBrowserSnowTests()')
                res = page.evaluate('window.runBrowserPlantTests()')
                browser.close()
                if errors:
                    raise AssertionError(f'Browser errors: {errors}')
        finally:
            httpd.shutdown()

    assert snow['glError'] == 0 and not snow['errors'], snow
    assert len(snow['results']) == 12, snow
    for row in snow['results']:
        assert row['roofSame'] and row['openAgain'], row
        assert row['zeroSame'] and row['live'] and row['noRecompile'], row
        assert row['zero'] < row['half'] < row['full'], row
        assert row['maxSamplers'] <= 2, row
        if row['surface']:
            assert row['underside'] == 0 and row['trunk'] == 0, row
            assert row['low'] > row['high'] * .5 > 0 and 0 < row['deep'] <= row['high'], row
            assert row['even'] == 0 and abs(row.get('farHalf', 0)) < 1e-6, row
            if 'sparse' in row: assert 0 < row['sparse'] and abs(row['sparse'] - row['sparseLevel']) < .1 * row['sparseLevel'], row
        if 'mergedSnow' in row:
            assert row['mergedSnow'] > row['mergedZero'], row
    print('PASS real WebGL2 snow: twelve variants, dry parity, live depth, cluster facing/openness, merged cards, two samplers')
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

    # Bug A: Free-standing trees at 69, 26, and 8 degrees MUST read >= 0.9 at low, middle, and top
    for deg_str, trees in res['freeTreeSun'].items():
        assert len(trees) == 2, f"Expected 2 free trees at {deg_str} deg: {trees}"
        for idx, tiers in enumerate(trees):
            assert all(v >= 0.9 for v in tiers), (
                f"Free-standing tree {idx} at {deg_str} deg self-shadowed: {tiers}"
            )

    # Bug D: 360-deg orbit in 5-deg steps has no hole and no pop
    oc = res['orbitCounts']
    assert len(oc) == 72, f"Expected 72 orbit angles, got {len(oc)}"
    min_px, max_px = min(oc), max(oc)
    assert min_px >= max_px * 0.72 and min_px > 1000, f"Orbit showed a hole: min={min_px}, max={max_px}"
    max_jump = max(abs(oc[(i + 1) % 72] - oc[i]) / max(oc[i], oc[(i + 1) % 72], 1) for i in range(72))
    assert max_jump <= 0.10, f"Orbit popped between 5-deg steps: max_jump={max_jump:.3f}"

    # Bug E: Attaching plants AFTER daylight's sun redraw samples crowns without redrawing sun pages
    lo = res['lateOrder']
    assert lo['redrawsBeforeAttach'] == 1 and lo['redrawsAfterAttach'] == 1, (
        f"Crown-only sample after sun redraw must not redraw sun pages: {lo}"
    )
    assert lo['busyDuringCrownOnly'] is False, f"Crown-only sample must not block direct sum: {lo}"
    late_back, late_front = lo['lateShadeByX'][0], lo['lateShadeByX'][-1]
    assert sum(late_back['sun']) / 3.0 < sum(late_front['sun']) / 3.0 - 0.15, (
        f"Late-attached plants did not get external shade: {lo}"
    )
    assert all(v >= 0.9 for v in late_front['sun']), f"Late-attached front tree self-shadowed: {lo}"

    # C: Bush half under an eave must read its sunlit outer half (not 0.0 from center-line-only sampling)
    eb = res['eaveBushSun']
    assert eb and sum(eb) / 3.0 >= 0.25 and sum(eb) / 3.0 <= 0.85, (
        f"Bush half under eave must reflect sunlit outer half (got {eb})"
    )

    # D7: Overlapping crowns approximation documented behavior
    ov = res['overlapResult']['oakSunWithInnerBush']
    assert all(v >= 0.9 for v in ov), f"Overlapping inner bush inside oak OBB is skipped as documented: {ov}"

    # D8: GPU composed colour (albedo * albedoLight + sheen) matches evaluateBakedPlantLight
    d8 = res['d8Parity']
    assert any(s > 0.005 for s in d8['sheen']), f"D8 test must exercise non-zero sheen: {d8}"
    for c in range(3):
        assert abs(d8['gpuRgb'][c] - d8['jsRgb'][c]) < 0.005, (
            f"D8 GPU/JS parity mismatch on channel {c}: gpu={d8['gpuRgb']} vs js={d8['jsRgb']}"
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
        'freeTreeSun': res['freeTreeSun'],
        'orbit': {'min': min_px, 'max': max_px, 'maxJump': round(max_jump, 3)},
        'lateOrder': lo,
        'backLuma': round(res['backPixels']['luma'], 3),
        'frontLuma': round(res['frontPixels']['luma'], 3),
    }))


if __name__ == '__main__':
    run(LATE_WEATHER_SCRIPT)
    run(SNOW_SCRIPT)
    run(SHADER_PIN)
    run(NODE_SCRIPT)
    code, out = run_node(TIER_CAPTURE_SCRIPT, {'root': str(ROOT)}, timeout=120)
    print(out, end='')
    assert code == 0
    code, out = run_node(SNOW_CENSUS, {'root': str(ROOT)}, timeout=120)
    print(out, end='')
    assert code == 0
    run_browser()
