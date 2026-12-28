import * as THREE from 'three';
import {SOURCE_LAYER} from '../fixture_models.js';
import {PLANT_CARD_EXIT_GLSL, cardSurfacePatch} from '../sky/seasons.js';
import {environmentBindings, ownEnvironmentBindings} from '../sky/stage_haze.js';

const PICK_LAYER = 31;
const ZERO = [0, 0, 0];

// Shared lighting parameters for both the GLSL shader and the pure JS reference.
export const BAKED_PLANT_PARAMS = Object.freeze({
    viewTilt: 0.40,
    sideBoost: 1.25,
    shellBulge: 0.38,
    crownDepth: 0.60,
    clusterDepth: 2.10,
    clusterKnee: 0.88,
    extinction: 1.12,
    bareExtinction: 0.14,
    fillFloor: 0.46,
    bareFillFloor: 0.80,
    fillScale: 0.87,
    backLightStrength: 0.055,
    backLightTint: Object.freeze([1.06, 1.02, 0.84]),
    sunScale: 1.09,
    bareSunScale: 1.05,
    // Cheap 4% dielectric reflection (F0 = 0.04) from sky and sun matching High's roughness=0.9 PBR leaves.
    sheenF0: 0.04,
    sheenGrazing: 0.035,
    sheenEnvScale: 0.70,
    sheenSkyTint: Object.freeze([1.0, 1.0, 1.0]),
    sheenSunScale: 0.48,
    sheenSpecFloor: 0.40,
});

function plantCardExitDistanceJs(px, pz, radiusSq, y, halfHeight, dx, dz, dy) {
    const radius = Math.sqrt(Math.max(0, radiusSq));
    const across = Math.hypot(dx, dz);
    const vertical = Math.abs(dy);
    let exitDistance = 0;
    if (vertical > 0 && (across === 0 || halfHeight * across < radius * vertical)) {
        exitDistance = (halfHeight - Math.sign(dy) * y) / vertical;
    } else if (across > 0) {
        exitDistance = (radius - (px * dx + pz * dz) / across) / across;
    }
    return exitDistance + 0.05;
}

export function evaluateBakedPlantLight({
    normal,
    openness,
    cardPos,
    radiusSq,
    halfHeight,
    sunDir,
    sunRgb,
    fillTop,
    fillSide,
    fillBottom,
    viewRay = [0, 0, -1],
    extSun = 1,
    bare = false,
}) {
    const P = BAKED_PLANT_PARAMS;
    const nLen = Math.hypot(normal[0], normal[1], normal[2]) || 1;
    const nx = normal[0] / nLen, ny = normal[1] / nLen, nz = normal[2] / nLen;
    const sLen = Math.hypot(sunDir[0], sunDir[1], sunDir[2]) || 1;
    const sx = sunDir[0] / sLen, sy = sunDir[1] / sLen, sz = sunDir[2] / sLen;
    const vLen = Math.hypot(viewRay[0], viewRay[1], viewRay[2]) || 1;
    const vx = viewRay[0] / vLen, vy = viewRay[1] / vLen, vz = viewRay[2] / vLen;

    const open = Math.max(0, Math.min(1, openness));
    const ext = Math.max(0, Math.min(1, extSun));
    const radius = Math.sqrt(Math.max(0, radiusSq));
    // Reconstruct the front-hemisphere 3D shell offset along view-tilted forward axis viewF
    // so front-lit leaves sit on the outer crown rather than the flat card mid-plane.
    const toCamX = -vx, toCamY = -vy, toCamZ = -vz;
    const hLen = Math.hypot(toCamX, toCamZ);
    const fx = hLen > 1e-4 ? toCamX / hLen : 0;
    const fz = hLen > 1e-4 ? toCamZ / hLen : 1;
    const vfx0 = fx + (toCamX - fx) * P.viewTilt;
    const vfy0 = toCamY * P.viewTilt;
    const vfz0 = fz + (toCamZ - fz) * P.viewTilt;
    const vfLen = Math.hypot(vfx0, vfy0, vfz0) || 1;
    const vfx = vfx0 / vfLen, vfy = vfy0 / vfLen, vfz = vfz0 / vfLen;
    const nzProj = Math.max(0, nx * vfx + ny * vfy + nz * vfz);
    const sampleX = cardPos[0] + vfx * radius * nzProj * P.shellBulge;
    const sampleY = cardPos[1] + vfy * radius * nzProj * P.shellBulge;
    const sampleZ = cardPos[2] + vfz * radius * nzProj * P.shellBulge;
    const exitDist = plantCardExitDistanceJs(
        sampleX, sampleZ, radiusSq, sampleY, halfHeight, sx, sz, sy,
    );
    const across = Math.hypot(sx, sz);
    const vertical = Math.abs(sy);
    const crownSpan = vertical > 0 && (across === 0 || halfHeight * across < radius * vertical)
        ? (2 * halfHeight) / vertical
        : across > 0 ? (2 * radius) / across : 1;
    const pathNorm = Math.max(0, Math.min(1.5, Math.max(0, exitDist - 0.05) / Math.max(crownSpan, 0.05)));

    const clusterCavity = Math.max(0, (P.clusterKnee - open) / P.clusterKnee);
    const effDepth = pathNorm * P.crownDepth + clusterCavity * P.clusterDepth;
    const selfShadow = Math.exp(-effDepth * (bare ? P.bareExtinction : P.extinction));

    const ndotl = Math.max(0, nx * sx + ny * sy + nz * sz);
    const backFacing = Math.max(0, -(nx * sx + ny * sy + nz * sz));
    const viewAlign = Math.pow(Math.max(0, vx * sx + vy * sy + vz * sz), 3);
    const transmit = bare ? 0 : (0.35 * backFacing + 0.65 * viewAlign) * open * Math.exp(-pathNorm * 1.1) * ext;

    const floor = bare ? P.bareFillFloor : P.fillFloor;
    const fillOpen = (floor + (1 - floor) * open) * P.fillScale;
    const sunGain = bare ? P.bareSunScale : P.sunScale;

    // 4% dielectric sky + sun sheen (unmultiplied by albedo, matching High's MeshStandardMaterial F0=0.04).
    const ndotv = Math.max(0, nx * toCamX + ny * toCamY + nz * toCamZ);
    const fresnel = P.sheenF0 + P.sheenGrazing * Math.pow(1 - ndotv, 4);
    const vDotN = vx * nx + vy * ny + vz * nz;
    const rx0 = vx - 2 * vDotN * nx, ry0 = vy - 2 * vDotN * ny, rz0 = vz - 2 * vDotN * nz;
    const rmx = 0.5 * (rx0 + nx), rmy = 0.5 * (ry0 + ny), rmz = 0.5 * (rz0 + nz);
    const rmLen = Math.hypot(rmx, rmy, rmz) || 1;
    const reflY = rmy / rmLen;
    const hx = sx + toCamX, hy = sy + toCamY, hz = sz + toCamZ;
    const halfLen = Math.hypot(hx, hy, hz) || 1;
    const ndoth = Math.max(0, (nx * hx + ny * hy + nz * hz) / halfLen);
    const specLobe = P.sheenSpecFloor + (1 - P.sheenSpecFloor) * ndoth * ndoth;
    const sheenOpen = 0.55 + 0.45 * open;

    // albedoLight is the irradiance multiplied by the leaf colour (albedo * albedoLight + sheen).
    const direct = [0, 0, 0], fill = [0, 0, 0], backlit = [0, 0, 0], sheen = [0, 0, 0], albedoLight = [0, 0, 0];
    for (let c = 0; c < 3; c++) {
        const rawFill = ny >= 0
            ? fillSide[c] + (fillTop[c] - fillSide[c]) * ny
            : fillSide[c] + (fillBottom[c] - fillSide[c]) * (-ny);
        const skyRefl = reflY >= 0
            ? fillSide[c] + (fillTop[c] - fillSide[c]) * reflY
            : fillSide[c] + (fillBottom[c] - fillSide[c]) * (-reflY);
        direct[c] = sunRgb[c] * sunGain * ndotl * selfShadow * ext;
        fill[c] = rawFill * fillOpen;
        backlit[c] = sunRgb[c] * transmit * P.backLightStrength * P.backLightTint[c];
        sheen[c] = skyRefl * P.sheenSkyTint[c] * fresnel * P.sheenEnvScale * sheenOpen
            + sunRgb[c] * fresnel * P.sheenSunScale * specLobe * ndotl * selfShadow * ext;
        albedoLight[c] = direct[c] + fill[c] + backlit[c];
    }
    return {albedoLight, direct, fill, backlit, sheen, selfShadow};
}

export function isBakedPlantCard(mesh) {
    if (!mesh || !mesh.isMesh || mesh.isSprite) return false;
    if (mesh.layers.isEnabled(PICK_LAYER) || mesh.layers.isEnabled(SOURCE_LAYER)) return false;
    const geometry = mesh.geometry;
    if (!geometry?.attributes?.position || !geometry.attributes.plantCardCrown) return false;
    const material = mesh.material;
    if (!material || Array.isArray(material) || !material.map) return false;
    if (material.userData?.bakedPlant) return true;
    const flags = material.userData || {};
    // Woods trees pick their picture from a shared atlas; only their own shader knows the tile.
    if (flags.woodAtlas) return false;
    return Boolean(
        flags.seasonCardAtlas !== undefined
        || flags.seasonFoliage === 'card'
        || flags.plantSurfaceMap
        || geometry.attributes.plantCardNormal,
    );
}

function textureBytes(tex) {
    const img = tex?.image;
    const w = img?.width || tex?.source?.data?.width || 0;
    const h = img?.height || tex?.source?.data?.height || 0;
    if (!w || !h) return 0;
    return Math.round(w * h * 4 * (tex.generateMipmaps ? 4 / 3 : 1));
}

function bakedPlantMaterial(source, lightUniforms) {
    const surfaceMap = source.userData?.plantSurfaceMap || null;
    const textureUnits = 1 + Number(Boolean(surfaceMap));
    if (textureUnits > 2) throw new Error('Baked plant material exceeds two texture units.');

    const env = environmentBindings(source);
    const keepBindings = [...env.bindings].filter(([name]) => name === 'stage-haze-1');
    const cardBinding = env.bindings.get('plant-card-surface-1') || null;
    const cardAtlas = source.userData?.seasonCardAtlas ?? 0;
    const seasonFoliage = source.userData?.seasonFoliage;
    const cardUniforms = cardBinding
        ? cardBinding.uniforms
        : {
            seasonFoliage: {value: new THREE.Vector3(1, 0, 0)},
            seasonCardAtlas: {value: cardAtlas},
            seasonCardSurface: {
                value: new THREE.Vector2(
                    Number(seasonFoliage === 'card'),
                    Number(Boolean(source.map?.isRenderTargetTexture)),
                ),
            },
        };

    const material = new THREE.MeshBasicMaterial({
        color: source.color ? source.color.clone() : new THREE.Color(0xffffff),
        map: source.map,
        alphaTest: source.alphaTest,
        alphaHash: source.alphaHash,
        side: source.side,
        fog: source.fog,
        transparent: source.transparent,
        opacity: source.opacity,
        depthWrite: source.depthWrite,
        depthTest: source.depthTest,
        clippingPlanes: source.clippingPlanes,
        clipIntersection: source.clipIntersection,
        toneMapped: source.toneMapped,
        premultipliedAlpha: source.premultipliedAlpha,
        alphaToCoverage: source.alphaToCoverage,
        dithering: source.dithering,
        polygonOffset: source.polygonOffset,
        polygonOffsetFactor: source.polygonOffsetFactor,
        polygonOffsetUnits: source.polygonOffsetUnits,
        forceSinglePass: source.forceSinglePass,
    });
    material.visible = source.visible;
    material.name = `Baked ${source.name || 'plant card'}`;
    material.defines = {...source.defines};
    if (surfaceMap) material.defines.USE_PLANT_SURFACE_MAP = 1;
    material.defaultAttributeValues = {...source.defaultAttributeValues, plantSunShade: [1, 1, 1]};
    material.userData = {
        bakedPlant: true,
        bakedPlantUniforms: cardUniforms,
        textureUnits,
        viewingOpaque: source.userData?.viewingOpaque,
        seasonCardAtlas: cardAtlas,
        seasonFoliage,
        plantCrownCenterFrac: source.userData?.plantCrownCenterFrac,
    };
    if (surfaceMap) Object.defineProperty(material.userData, 'plantSurfaceMap', {value: surfaceMap, configurable: true});
    if (source.userData?.plantCaster) {
        Object.defineProperty(material.userData, 'plantCaster', {value: source.userData.plantCaster, configurable: true});
    }

    const P = BAKED_PLANT_PARAMS;
    const surfaceUniform = {value: surfaceMap};
    const key = `baked-plant-1:${Boolean(surfaceMap)}:${Boolean(material.defines.PLANT_CARD_INSTANCING)}:${cardAtlas}:${keepBindings.map(([n]) => n).join(',')}`;
    material.customProgramCacheKey = () => key;

    material.onBeforeCompile = shader => {
        for (const [, {uniforms, patch}] of keepBindings) {
            Object.assign(shader.uniforms, uniforms);
            patch?.(shader);
        }
        Object.assign(shader.uniforms, cardUniforms, lightUniforms);
        if (surfaceMap) shader.uniforms.plantSurfaceMap = surfaceUniform;
        cardSurfacePatch(shader);

        shader.vertexShader = `
attribute mat3 plantCardCrown;
attribute vec3 plantSunShade;
varying vec3 vCardEdge;
varying vec3 vCardUp;
varying vec3 vCardPos;
varying vec2 vCardBounds;
varying vec3 vBakedPlantWorldPos;
varying vec3 vPlantSunShade;
varying float vPlantUvY;
${PLANT_CARD_EXIT_GLSL}
` + shader.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>
  vPlantCardNormal = vec3(0.0, 1.0, 0.0);
  mat3 bpFrame = plantCardCrown;
  #ifdef USE_INSTANCING
    bpFrame = mat3(instanceMatrix) * bpFrame;
  #endif
  bpFrame = mat3(modelMatrix) * bpFrame;
  vCardEdge = bpFrame[0];
  vec3 bpCross = bpFrame[1];
  vCardUp = bpFrame[2];
  vCardPos = vCardEdge * (2.0 * uv.x - 1.0) + vCardUp * (2.0 * uv.y - 1.0);
  float bpRadiusSq = max(plantCardRadiusSquared(vCardUp.xz, vCardEdge.xz),
                         plantCardRadiusSquared(vCardUp.xz, bpCross.xz));
  float bpHalfHeight = abs(vCardUp.y) + max(abs(vCardEdge.y), abs(bpCross.y));
  vCardBounds = vec2(bpRadiusSq, bpHalfHeight);
  vec4 bpLocal = vec4(transformed, 1.0);
  #ifdef USE_INSTANCING
    bpLocal = instanceMatrix * bpLocal;
  #endif
  vBakedPlantWorldPos = (modelMatrix * bpLocal).xyz;
  vPlantSunShade = plantSunShade;
  vPlantUvY = uv.y;`);

        const fLit = v => Number(v).toFixed(4);
        shader.fragmentShader = `
#ifdef USE_PLANT_SURFACE_MAP
uniform sampler2D plantSurfaceMap;
#endif
uniform vec3 bakedPlantSunDir;
uniform vec3 bakedPlantSunRgb;
uniform vec3 bakedPlantFillTop;
uniform vec3 bakedPlantFillSide;
uniform vec3 bakedPlantFillBottom;
varying vec3 vCardEdge;
varying vec3 vCardUp;
varying vec3 vCardPos;
varying vec2 vCardBounds;
varying vec3 vBakedPlantWorldPos;
varying vec3 vPlantSunShade;
varying float vPlantUvY;
${PLANT_CARD_EXIT_GLSL}
` + shader.fragmentShader
            .replace(
                'if (seasonCardBare) {',
                `vec3 bpB = normalize(vCardUp);
  vec3 bpToCam = isOrthographic
    ? vec3(viewMatrix[0].z, viewMatrix[1].z, viewMatrix[2].z)
    : normalize(cameraPosition - vBakedPlantWorldPos);
  vec3 bpViewVec = -bpToCam;
  vec3 bpHorizToCam = bpToCam - bpB * dot(bpToCam, bpB);
  float bpHLen = length(bpHorizToCam);
  vec3 bpPlaneN = normalize(cross(normalize(vCardEdge), bpB));
  vec3 bpF = bpHLen > 1e-4 ? bpHorizToCam / bpHLen : (dot(bpPlaneN, bpToCam) >= 0.0 ? bpPlaneN : -bpPlaneN);
  // Fade out a nearly edge-on crossed card through the existing alpha test (no blending)
  // so the perpendicular card carries the crown with no vertical streak, hole, or orbit pop.
  float bpFaceCos = bpHLen > 1e-4 ? abs(dot(bpPlaneN, bpF)) : 1.0;
  float bpEdgeFade = mix(1.0, smoothstep(0.14, 0.46, bpFaceCos), smoothstep(0.15, 0.35, bpHLen));
  if (seasonCardBare) {`,
            )
            .replace(
                'if (diffuseColor.a < 0.20) discard;',
                'if (diffuseColor.a * bpEdgeFade < 0.20) discard;',
            )
            .replace(
                'if (leafCoverage <= alphaTest) discard;',
                'if (leafCoverage * bpEdgeFade <= alphaTest) discard;',
            )
            .replace(
            'vec3 outgoingLight = reflectedLight.indirectDiffuse;',
            `
  #ifdef USE_PLANT_SURFACE_MAP
    vec4 bpSurf;
    if (seasonCardAtlas > 0.0) {
      float bpInset = exp2(ceil(plantCardLod)) / 1024.0;
      float bpU = clamp(vMapUv.x * 0.5, bpInset, 0.5 - bpInset) + (seasonCardBare ? 0.5 : 0.0);
      bpSurf = textureLod(plantSurfaceMap, vec2(bpU, vMapUv.y), plantCardLod);
    } else {
      bpSurf = textureLod(plantSurfaceMap, vMapUv, plantCardLod);
    }
    vec3 bpData = bpSurf.a > 0.0001 ? clamp(bpSurf.rgb / bpSurf.a, 0.0, 1.0) : vec3(0.5, 0.5, 0.72);
    vec2 bpNxy = clamp(bpData.xy * 2.0 - 1.0, -1.0, 1.0);
    float bpNz = sqrt(max(0.0, 1.0 - dot(bpNxy, bpNxy)));
    float bpOpen = bpData.z;
  #else
    vec2 bpNxy = clamp((vMapUv * 2.0 - 1.0) * 0.7, -0.85, 0.85);
    float bpNz = sqrt(max(0.0, 1.0 - dot(bpNxy, bpNxy)));
    float bpOpen = clamp(0.45 + 0.55 * length(vMapUv * 2.0 - 1.0), 0.2, 1.0);
  #endif

  vec3 bpCamRight = normalize(cross(bpB, bpF));
  vec3 bpViewF = normalize(mix(bpF, bpToCam, ${fLit(P.viewTilt)}));
  vec3 bpViewUp = normalize(cross(bpViewF, bpCamRight));
  float bpUSign = dot(vCardEdge, bpCamRight) >= 0.0 ? 1.0 : -1.0;
  vec3 bpNormal = normalize(bpCamRight * (bpUSign * bpNxy.x * ${fLit(P.sideBoost)}) + bpViewUp * (bpNxy.y * ${fLit(P.sideBoost)}) + bpViewF * bpNz);

  vec3 bpSunDir = bakedPlantSunDir;
  float bpRadius = sqrt(max(0.0, vCardBounds.x));
  float bpNzProj = max(dot(bpNormal, bpViewF), 0.0);
  vec3 bpSamplePos = vCardPos + bpViewF * (bpRadius * bpNzProj * ${fLit(P.shellBulge)});
  float bpExit = plantCardExitDistance(bpSamplePos.xz, vCardBounds.x, bpSamplePos.y, vCardBounds.y, bpSunDir.xz, bpSunDir.y);
  float bpAcross = length(bpSunDir.xz);
  float bpVertical = abs(bpSunDir.y);
  float bpSpan = (bpVertical > 0.0 && (bpAcross == 0.0 || vCardBounds.y * bpAcross < bpRadius * bpVertical))
    ? (2.0 * vCardBounds.y) / bpVertical
    : (bpAcross > 0.0 ? (2.0 * bpRadius) / bpAcross : 1.0);
  float bpPathNorm = clamp(max(0.0, bpExit - 0.05) / max(bpSpan, 0.05), 0.0, 1.5);

  float bpCavity = max(0.0, (${fLit(P.clusterKnee)} - bpOpen) / ${fLit(P.clusterKnee)});
  float bpEffDepth = bpPathNorm * ${fLit(P.crownDepth)} + bpCavity * ${fLit(P.clusterDepth)};
  float bpSelfShadow = exp(-bpEffDepth * (seasonCardBare ? ${fLit(P.bareExtinction)} : ${fLit(P.extinction)}));

  float bpExtSun = vPlantUvY < 0.55
    ? mix(vPlantSunShade.x, vPlantSunShade.y, clamp((vPlantUvY - 0.25) / 0.30, 0.0, 1.0))
    : mix(vPlantSunShade.y, vPlantSunShade.z, clamp((vPlantUvY - 0.55) / 0.30, 0.0, 1.0));
  bpExtSun = clamp(bpExtSun, 0.0, 1.0);

  float bpNdotL = max(dot(bpNormal, bpSunDir), 0.0);
  float bpSunGain = seasonCardBare ? ${fLit(P.bareSunScale)} : ${fLit(P.sunScale)};
  vec3 bpDirect = bakedPlantSunRgb * (bpSunGain * bpNdotL * bpSelfShadow * bpExtSun);

  vec3 bpRawFill = bpNormal.y >= 0.0
    ? mix(bakedPlantFillSide, bakedPlantFillTop, bpNormal.y)
    : mix(bakedPlantFillSide, bakedPlantFillBottom, -bpNormal.y);
  float bpFillOpen = mix(seasonCardBare ? ${fLit(P.bareFillFloor)} : ${fLit(P.fillFloor)}, 1.0, bpOpen) * ${fLit(P.fillScale)};
  vec3 bpFill = bpRawFill * bpFillOpen;

  float bpBack = max(dot(-bpNormal, bpSunDir), 0.0);
  float bpViewAlign = pow(max(dot(bpViewVec, bpSunDir), 0.0), 3.0);
  float bpTransmit = seasonCardBare ? 0.0 : (0.35 * bpBack + 0.65 * bpViewAlign) * bpOpen * exp(-bpPathNorm * 1.1) * bpExtSun;
  vec3 bpBacklit = bakedPlantSunRgb * (bpTransmit * ${fLit(P.backLightStrength)}) * vec3(${fLit(P.backLightTint[0])}, ${fLit(P.backLightTint[1])}, ${fLit(P.backLightTint[2])});

  float bpNdotV = max(dot(bpNormal, bpToCam), 0.0);
  float bpFresnel = ${fLit(P.sheenF0)} + ${fLit(P.sheenGrazing)} * pow(1.0 - bpNdotV, 4.0);
  vec3 bpRefl = normalize(mix(reflect(bpViewVec, bpNormal), bpNormal, 0.5));
  vec3 bpSkyRefl = bpRefl.y >= 0.0
    ? mix(bakedPlantFillSide, bakedPlantFillTop, bpRefl.y)
    : mix(bakedPlantFillSide, bakedPlantFillBottom, -bpRefl.y);
  vec3 bpSheenSky = bpSkyRefl * vec3(${fLit(P.sheenSkyTint[0])}, ${fLit(P.sheenSkyTint[1])}, ${fLit(P.sheenSkyTint[2])}) * (bpFresnel * ${fLit(P.sheenEnvScale)} * mix(0.55, 1.0, bpOpen));
  vec3 bpHalf = normalize(bpSunDir + bpToCam);
  float bpNdotH = max(dot(bpNormal, bpHalf), 0.0);
  float bpSpec = mix(${fLit(P.sheenSpecFloor)}, 1.0, bpNdotH * bpNdotH);
  vec3 bpSheenSun = bakedPlantSunRgb * (bpFresnel * ${fLit(P.sheenSunScale)} * bpSpec * bpNdotL * bpSelfShadow * bpExtSun);
  vec3 bpSheen = bpSheenSky + bpSheenSun;

  vec3 outgoingLight = diffuseColor.rgb * (bpDirect + bpFill + bpBacklit) + bpSheen;
`,
        );
    };

    const owned = [...keepBindings];
    if (cardBinding) owned.push(['plant-card-surface-1', cardBinding]);
    ownEnvironmentBindings(material, owned);
    return material;
}

function extractCrownsFromMesh(mesh, shadeAttr) {
    const geometry = mesh.geometry;
    const posAttr = geometry.attributes.position;
    const uvAttr = geometry.attributes.uv;
    const crownAttr = geometry.attributes.plantCardCrown;
    if (!posAttr || !uvAttr || !crownAttr) return [];

    const crownCenterFrac = mesh.material?.userData?.plantCrownCenterFrac ?? 0.58;
    const edge = new THREE.Vector3(), cross = new THREE.Vector3(), up = new THREE.Vector3();
    const pos = new THREE.Vector3(), center = new THREE.Vector3();
    const linear = new THREE.Matrix3();
    const instMat = new THREE.Matrix4(), worldMat = new THREE.Matrix4();

    const crownFromVertex = (v, matrix) => {
        linear.setFromMatrix4(matrix);
        edge.fromArray(crownAttr.array, v * 9).applyMatrix3(linear);
        cross.fromArray(crownAttr.array, v * 9 + 3).applyMatrix3(linear);
        up.fromArray(crownAttr.array, v * 9 + 6).applyMatrix3(linear);
        pos.fromBufferAttribute(posAttr, v).applyMatrix4(matrix);
        const u = uvAttr.getX(v), w = uvAttr.getY(v);
        center.copy(pos).addScaledVector(edge, -(2 * u - 1)).addScaledVector(up, -(2 * w - 1));
        const rEdge = Math.hypot(edge.x, edge.z), rCross = Math.hypot(cross.x, cross.z);
        const radius = Math.max(0.05, rEdge, rCross);
        const halfHeight = Math.max(0.05, Math.abs(up.y) + Math.max(Math.abs(edge.y), Math.abs(cross.y)));
        return {
            center: [center.x, center.y, center.z],
            radius,
            halfHeight,
            crownCenterFrac,
        };
    };

    const makeObb = (pl, containerMat, fallbackInfo) => {
        if (pl?.caster?.bounds && pl.matrix) {
            const worldCaster = new THREE.Matrix4().multiplyMatrices(containerMat, pl.matrix);
            if (Math.abs(worldCaster.determinant()) > 1e-12) {
                return {
                    invMatrix: worldCaster.clone().invert(),
                    bMin: pl.caster.bounds.min.clone(),
                    bMax: pl.caster.bounds.max.clone(),
                };
            }
        }
        const [cx, cy, cz] = fallbackInfo.center;
        const r = fallbackInfo.radius, h = fallbackInfo.halfHeight;
        return {
            invMatrix: new THREE.Matrix4().makeTranslation(-cx, -cy, -cz),
            bMin: new THREE.Vector3(-r, -h, -r),
            bMax: new THREE.Vector3(r, h, r),
        };
    };

    const crowns = [];
    if (mesh.isInstancedMesh) {
        const placements = mesh.userData.plantCasterPlacements || null;
        for (let i = 0; i < mesh.count; i++) {
            mesh.getMatrixAt(i, instMat);
            worldMat.multiplyMatrices(mesh.matrixWorld, instMat);
            const info = crownFromVertex(0, worldMat);
            const pl = placements?.[i] || null;
            crowns.push({
                ...info,
                obb: makeObb(pl, mesh.matrixWorld, info),
                mesh,
                shadeAttr,
                instanceIndex: i,
                vertices: null,
                lastSun: [1, 1, 1],
            });
        }
        return crowns;
    }

    // Merged or standalone card mesh: group vertices sharing a crown center (1 or 2 crossed quads per plant).
    const container = mesh.userData.plantCasterPlacements ? mesh : (mesh.parent?.userData?.plantCasterPlacements ? mesh.parent : null);
    const placements = container?.userData?.plantCasterPlacements || null;
    const containerWorld = container ? container.matrixWorld : mesh.matrixWorld;
    const placementWorldPos = placements ? placements.map(pl => {
        const p = pl.at ? new THREE.Vector3(...pl.at) : new THREE.Vector3().setFromMatrixPosition(pl.matrix);
        return p.applyMatrix4(containerWorld);
    }) : null;
    const meshCaster = mesh.material?.userData?.plantCaster || null;

    const byKey = new Map();
    for (let v = 0; v < posAttr.count; v++) {
        const info = crownFromVertex(v, mesh.matrixWorld);
        const key = `${Math.round(info.center[0] * 100)},${Math.round(info.center[1] * 100)},${Math.round(info.center[2] * 100)}`;
        let entry = byKey.get(key);
        if (!entry) {
            let bestPl = null;
            if (placements) {
                let bestD = Infinity;
                for (let j = 0; j < placements.length; j++) {
                    const pl = placements[j];
                    if (meshCaster && pl.caster && pl.caster !== meshCaster) continue;
                    const wp = placementWorldPos[j];
                    const dx = wp.x - info.center[0], dz = wp.z - info.center[2];
                    const d2 = dx * dx + dz * dz;
                    if (d2 < bestD) { bestD = d2; bestPl = pl; }
                }
                if (bestD > Math.max(0.25, info.radius * info.radius)) bestPl = null;
            }
            entry = {
                ...info,
                obb: makeObb(bestPl, containerWorld, info),
                mesh,
                shadeAttr,
                instanceIndex: -1,
                vertices: [],
                lastSun: [1, 1, 1],
            };
            byKey.set(key, entry);
            crowns.push(entry);
        }
        entry.vertices.push(v);
    }
    return crowns;
}

export function createBakedPlants({renderer = null, scene, presented = true} = {}) {
    if (!scene) throw new Error('createBakedPlants requires scene.');

    const lightUniforms = {
        bakedPlantSunDir: {value: new THREE.Vector3(0, 1, 0)},
        bakedPlantSunRgb: {value: new THREE.Vector3(0, 0, 0)},
        bakedPlantFillTop: {value: new THREE.Vector3(0.3, 0.35, 0.45)},
        bakedPlantFillSide: {value: new THREE.Vector3(0.25, 0.28, 0.32)},
        bakedPlantFillBottom: {value: new THREE.Vector3(0.15, 0.14, 0.12)},
    };

    let applied = false, disposed = false, revision = 0;
    let records = [];      // {mesh, source, baked, sourceGeometry, activeGeometry, isWrapper, hadShadeAttr, prevShadeAttr, shadeAttr, isInstanced}
    let materialMap = new Map(); // source -> baked
    let crownList = [];
    let lastLook = null;

    function sameShallowAttributes(wrapperAttrs, sourceAttrs, shadeAttr) {
        if (wrapperAttrs.plantSunShade !== shadeAttr) return false;
        let sourceCount = 0;
        for (const key in sourceAttrs) {
            if (key === 'plantSunShade') continue;
            sourceCount++;
            if (wrapperAttrs[key] !== sourceAttrs[key]) return false;
        }
        let wrapperCount = 0;
        for (const key in wrapperAttrs) {
            if (key === 'plantSunShade') continue;
            wrapperCount++;
        }
        return wrapperCount === sourceCount;
    }

    function syncThinGeometry(wrapper, source, shadeAttr) {
        wrapper.index = source.index;
        if (!sameShallowAttributes(wrapper.attributes, source.attributes, shadeAttr)) {
            wrapper.attributes = {...source.attributes, plantSunShade: shadeAttr};
        }
        wrapper.morphAttributes = source.morphAttributes;
        wrapper.morphTargetsRelative = source.morphTargetsRelative;
        wrapper.groups = source.groups;
        wrapper.drawRange.start = source.drawRange.start;
        wrapper.drawRange.count = source.drawRange.count;
        if (source.boundingBox) {
            if (wrapper.boundingBox) wrapper.boundingBox.copy(source.boundingBox);
            else wrapper.boundingBox = source.boundingBox.clone();
        } else {
            wrapper.boundingBox = null;
        }
        if (source.boundingSphere) {
            if (wrapper.boundingSphere) wrapper.boundingSphere.copy(source.boundingSphere);
            else wrapper.boundingSphere = source.boundingSphere.clone();
        } else {
            wrapper.boundingSphere = null;
        }
        wrapper.userData = source.userData;
    }

    function makeThinGeometry(source, shadeAttr) {
        const geo = new THREE.BufferGeometry();
        syncThinGeometry(geo, source, shadeAttr);
        // Ordinary scene teardown may call wrapper.dispose() directly while siblings still draw
        // with the shared source buffers; strip shared references only while Three's dispose event
        // fires, then restore them so a still-live mesh can re-upload and draw cleanly.
        geo.dispose = function() {
            const index = this.index;
            const attributes = this.attributes;
            const morphAttributes = this.morphAttributes;
            this.index = null;
            this.attributes = shadeAttr ? {plantSunShade: shadeAttr} : {};
            this.morphAttributes = {};
            try {
                THREE.BufferGeometry.prototype.dispose.call(this);
            } finally {
                this.index = index;
                this.attributes = attributes;
                this.morphAttributes = morphAttributes;
            }
        };
        return geo;
    }

    function disposeThinGeometry(wrapper) {
        wrapper.dispose();
    }

    function retireGeometryBinding(rec) {
        if (rec.mesh.geometry === rec.activeGeometry) {
            rec.mesh.geometry = rec.sourceGeometry;
        }
        if (rec.isWrapper) {
            disposeThinGeometry(rec.activeGeometry);
        } else {
            if (rec.hadShadeAttr && rec.prevShadeAttr) {
                rec.sourceGeometry.setAttribute('plantSunShade', rec.prevShadeAttr);
            } else {
                rec.sourceGeometry.deleteAttribute('plantSunShade');
            }
        }
    }

    function createShadeAttr(node, sourceGeometry) {
        if (node.isInstancedMesh) {
            const data = new Float32Array(node.count * 3);
            data.fill(1);
            return new THREE.InstancedBufferAttribute(data, 3);
        }
        const data = new Float32Array(sourceGeometry.attributes.position.count * 3);
        data.fill(1);
        return new THREE.BufferAttribute(data, 3);
    }

    function setLight(look) {
        lastLook = look || null;
        if (!look) {
            lightUniforms.bakedPlantSunDir.value.set(0, 1, 0);
            lightUniforms.bakedPlantSunRgb.value.set(0, 0, 0);
            lightUniforms.bakedPlantFillTop.value.set(0, 0, 0);
            lightUniforms.bakedPlantFillSide.value.set(0, 0, 0);
            lightUniforms.bakedPlantFillBottom.value.set(0, 0, 0);
            return;
        }
        const dir = look.sun?.direction || look.sunDirection;
        if (dir && dir.length >= 3) {
            const len = Math.hypot(dir[0], dir[1], dir[2]);
            if (len > 1e-6) lightUniforms.bakedPlantSunDir.value.set(dir[0] / len, dir[1] / len, dir[2] / len);
            else lightUniforms.bakedPlantSunDir.value.set(0, 1, 0);
        } else {
            lightUniforms.bakedPlantSunDir.value.set(0, 1, 0);
        }
        const sunRgb = look.sun?.rgb || ZERO;
        lightUniforms.bakedPlantSunRgb.value.set(sunRgb[0] || 0, sunRgb[1] || 0, sunRgb[2] || 0);
        const fill = look.fill || {};
        const top = fill.top || ZERO, side = fill.side || top, bottom = fill.bottom || side;
        lightUniforms.bakedPlantFillTop.value.set(top[0] || 0, top[1] || 0, top[2] || 0);
        lightUniforms.bakedPlantFillSide.value.set(side[0] || 0, side[1] || 0, side[2] || 0);
        lightUniforms.bakedPlantFillBottom.value.set(bottom[0] || 0, bottom[1] || 0, bottom[2] || 0);
    }

    function beforeRender() {
        if (!applied) return;
        for (const [source, baked] of materialMap) {
            baked.opacity = source.opacity;
            baked.depthWrite = source.depthWrite;
            baked.visible = source.visible;
            baked.transparent = source.transparent;
            baked.clippingPlanes = source.clippingPlanes;
            if (source.color) baked.color.copy(source.color);
        }
    }

    function apply() {
        if (disposed) throw new Error('Baked plants controller is disposed.');
        scene.updateWorldMatrix(true, true);
        const existingByMesh = new Map(records.map(r => [r.mesh, r]));
        const liveEntries = [];
        const liveMeshes = new Set();
        const geoCounts = new Map();

        scene.traverse(node => {
            if (!isBakedPlantCard(node)) return;
            const prevRec = existingByMesh.get(node) || null;
            const sourceMaterial = (prevRec && node.material === prevRec.baked) ? prevRec.source : node.material;
            if (sourceMaterial.userData?.bakedPlant) return;
            const sourceGeometry = (prevRec && node.geometry === prevRec.activeGeometry) ? prevRec.sourceGeometry : node.geometry;
            if (!sourceGeometry?.attributes?.position || !sourceGeometry.attributes.plantCardCrown) return;
            liveMeshes.add(node);
            liveEntries.push({node, prevRec, sourceMaterial, sourceGeometry});
            geoCounts.set(sourceGeometry, (geoCounts.get(sourceGeometry) || 0) + 1);
        });

        const keptRecords = new Set();
        for (const entry of liveEntries) {
            const {node, prevRec, sourceGeometry} = entry;
            if (!prevRec) continue;
            const expectedCount = node.isInstancedMesh ? node.count : sourceGeometry.attributes.position.count;
            const sharedConflict = !prevRec.isWrapper && (geoCounts.get(sourceGeometry) || 0) > 1;
            if (node.material === (presented ? prevRec.baked : prevRec.source)
                && node.geometry === prevRec.activeGeometry
                && prevRec.isInstanced === Boolean(node.isInstancedMesh)
                && prevRec.shadeAttr.count === expectedCount
                && !sharedConflict) {
                keptRecords.add(prevRec);
            }
        }

        const undos = [];
        const createdMaterials = [];
        const createdWrappers = [];
        const wrappersToDispose = [];
        let changed = !applied;
        const nextRecords = [];
        const nextMaterialMap = new Map();
        const nextCrowns = [];

        try {
            // Retire every removed or replaced binding before installing new ones so shared geometries start clean.
            for (const rec of records) {
                if (keptRecords.has(rec)) continue;
                changed = true;
                if (!liveMeshes.has(rec.mesh) && rec.mesh.material === rec.baked) {
                    const prevMat = rec.mesh.material;
                    rec.mesh.material = rec.source;
                    undos.push(() => { rec.mesh.material = prevMat; });
                }
                if (rec.mesh.geometry === rec.activeGeometry) {
                    const prevGeo = rec.mesh.geometry;
                    rec.mesh.geometry = rec.sourceGeometry;
                    undos.push(() => { rec.mesh.geometry = prevGeo; });
                }
                if (rec.isWrapper) {
                    wrappersToDispose.push(rec.activeGeometry);
                } else {
                    const curShade = rec.sourceGeometry.attributes.plantSunShade || null;
                    if (rec.hadShadeAttr && rec.prevShadeAttr) {
                        rec.sourceGeometry.setAttribute('plantSunShade', rec.prevShadeAttr);
                    } else {
                        rec.sourceGeometry.deleteAttribute('plantSunShade');
                    }
                    undos.push(() => {
                        if (curShade) rec.sourceGeometry.setAttribute('plantSunShade', curShade);
                        else rec.sourceGeometry.deleteAttribute('plantSunShade');
                    });
                }
            }

            for (const {node, prevRec, sourceMaterial, sourceGeometry} of liveEntries) {
                if (prevRec && keptRecords.has(prevRec)) {
                    if (prevRec.isWrapper) {
                        const w = prevRec.activeGeometry;
                        const snap = {
                            index: w.index,
                            attributes: w.attributes,
                            morphAttributes: w.morphAttributes,
                            morphTargetsRelative: w.morphTargetsRelative,
                            groups: w.groups,
                            drawStart: w.drawRange.start,
                            drawCount: w.drawRange.count,
                            boundingBox: w.boundingBox ? w.boundingBox.clone() : null,
                            boundingSphere: w.boundingSphere ? w.boundingSphere.clone() : null,
                            userData: w.userData,
                        };
                        syncThinGeometry(w, sourceGeometry, prevRec.shadeAttr);
                        undos.push(() => {
                            w.index = snap.index;
                            w.attributes = snap.attributes;
                            w.morphAttributes = snap.morphAttributes;
                            w.morphTargetsRelative = snap.morphTargetsRelative;
                            w.groups = snap.groups;
                            w.drawRange.start = snap.drawStart;
                            w.drawRange.count = snap.drawCount;
                            w.boundingBox = snap.boundingBox;
                            w.boundingSphere = snap.boundingSphere;
                            w.userData = snap.userData;
                        });
                    }
                    nextMaterialMap.set(prevRec.source, prevRec.baked);
                    const extracted = extractCrownsFromMesh(node, prevRec.shadeAttr);
                    for (const c of extracted) nextCrowns.push(c);
                    nextRecords.push(prevRec);
                    continue;
                }
                changed = true;
                let baked = nextMaterialMap.get(sourceMaterial) || materialMap.get(sourceMaterial);
                if (!baked) {
                    baked = bakedPlantMaterial(sourceMaterial, lightUniforms);
                    createdMaterials.push(baked);
                }
                nextMaterialMap.set(sourceMaterial, baked);

                const shadeAttr = createShadeAttr(node, sourceGeometry);
                const useWrapper = (geoCounts.get(sourceGeometry) || 0) > 1;
                let activeGeometry, hadShadeAttr = false, prevShadeAttr = null;
                if (useWrapper) {
                    activeGeometry = makeThinGeometry(sourceGeometry, shadeAttr);
                    createdWrappers.push(activeGeometry);
                    const prevGeo = node.geometry;
                    node.geometry = activeGeometry;
                    undos.push(() => { node.geometry = prevGeo; });
                } else {
                    hadShadeAttr = Boolean(sourceGeometry.attributes.plantSunShade);
                    prevShadeAttr = sourceGeometry.attributes.plantSunShade || null;
                    sourceGeometry.setAttribute('plantSunShade', shadeAttr);
                    undos.push(() => {
                        if (hadShadeAttr && prevShadeAttr) sourceGeometry.setAttribute('plantSunShade', prevShadeAttr);
                        else sourceGeometry.deleteAttribute('plantSunShade');
                    });
                    activeGeometry = sourceGeometry;
                }
                const prevMat = node.material;
                node.material = presented ? baked : sourceMaterial;
                undos.push(() => { node.material = prevMat; });

                const extracted = extractCrownsFromMesh(node, shadeAttr);
                for (const c of extracted) nextCrowns.push(c);
                nextRecords.push({
                    mesh: node,
                    source: sourceMaterial,
                    baked,
                    sourceGeometry,
                    activeGeometry,
                    isWrapper: useWrapper,
                    hadShadeAttr,
                    prevShadeAttr,
                    shadeAttr,
                    isInstanced: Boolean(node.isInstancedMesh),
                });
            }
        } catch (err) {
            for (let i = undos.length - 1; i >= 0; i--) {
                try { undos[i](); } catch {}
            }
            for (const w of createdWrappers) {
                try { disposeThinGeometry(w); } catch {}
            }
            for (const m of createdMaterials) {
                try { m.dispose(); } catch {}
            }
            throw err;
        }

        const prevMaterialMap = materialMap;

        // Preserve crown objects & lastSun when nothing changed; otherwise bump revision
        if (!changed && nextCrowns.length === crownList.length) {
            for (let i = 0; i < nextCrowns.length; i++) {
                const a = crownList[i], b = nextCrowns[i];
                if (a.mesh !== b.mesh || a.instanceIndex !== b.instanceIndex
                    || Math.abs(a.center[0] - b.center[0]) > 1e-4
                    || Math.abs(a.center[1] - b.center[1]) > 1e-4
                    || Math.abs(a.center[2] - b.center[2]) > 1e-4
                    || Math.abs(a.radius - b.radius) > 1e-4
                    || Math.abs(a.halfHeight - b.halfHeight) > 1e-4
                    || (a.vertices?.length ?? 0) !== (b.vertices?.length ?? 0)
                    || (a.vertices && a.vertices.some((v, k) => v !== b.vertices[k]))) {
                    changed = true;
                    break;
                }
            }
        } else if (nextCrowns.length !== crownList.length) {
            changed = true;
        }

        // All installs succeeded: publish ownership first, then retire old resources best-effort.
        records = nextRecords;
        materialMap = nextMaterialMap;
        if (changed) {
            crownList = nextCrowns;
            revision++;
        }
        applied = true;
        if (lastLook) setLight(lastLook);
        beforeRender();

        let firstRetireError = null;
        for (const w of wrappersToDispose) {
            try { disposeThinGeometry(w); } catch (err) { if (!firstRetireError) firstRetireError = err; }
        }
        const keptBaked = new Set(nextMaterialMap.values());
        for (const baked of prevMaterialMap.values()) {
            if (!keptBaked.has(baked)) {
                try { baked.dispose(); } catch (err) { if (!firstRetireError) firstRetireError = err; }
            }
        }
        if (firstRetireError) {
            console.error('Baked plants retirement error:', firstRetireError);
        }
        return changed;
    }

    function setCrownSun(values) {
        if (!applied || !crownList.length || !values) return;
        const isRgbaBytes = values instanceof Uint8Array || values instanceof Uint8ClampedArray;
        const stride = isRgbaBytes ? 4 : 3;
        const scale = isRgbaBytes ? 1 / 255 : 1;
        const dirtyAttrs = new Set();
        const count = Math.min(crownList.length, Math.floor(values.length / stride));
        for (let i = 0; i < count; i++) {
            const c = crownList[i];
            const base = i * stride;
            const lo = values[base] * scale;
            const mid = values[base + 1] * scale;
            const hi = values[base + 2] * scale;
            c.lastSun[0] = lo;
            c.lastSun[1] = mid;
            c.lastSun[2] = hi;
            const attr = c.shadeAttr;
            if (c.instanceIndex >= 0) {
                attr.setXYZ(c.instanceIndex, lo, mid, hi);
            } else if (c.vertices) {
                for (let k = 0; k < c.vertices.length; k++) {
                    attr.setXYZ(c.vertices[k], lo, mid, hi);
                }
            }
            dirtyAttrs.add(attr);
        }
        for (const attr of dirtyAttrs) attr.needsUpdate = true;
    }

    function restore() {
        if (!applied) return;
        const oldRecords = records;
        const oldMaterialMap = materialMap;
        records = [];
        materialMap = new Map();
        crownList = [];
        applied = false;
        revision++;
        let firstRetireError = null;
        for (const rec of oldRecords) {
            if (rec.mesh.material === rec.baked) rec.mesh.material = rec.source;
            try { retireGeometryBinding(rec); } catch (err) { if (!firstRetireError) firstRetireError = err; }
        }
        for (const baked of oldMaterialMap.values()) {
            try { baked.dispose(); } catch (err) { if (!firstRetireError) firstRetireError = err; }
        }
        if (firstRetireError) {
            console.error('Baked plants restore retirement error:', firstRetireError);
        }
    }

    function stats() {
        let textureUnits = 0, draws = 0, triangles = 0, shadeAttributeBytes = 0;
        const surfaceTexes = new Set();
        for (const rec of records) {
            const m = rec.mesh, g = rec.activeGeometry;
            const count = g.index ? g.index.count : g.attributes.position.count;
            draws += 1;
            triangles += (count / 3) * (m.isInstancedMesh ? m.count : 1);
            shadeAttributeBytes += rec.shadeAttr?.array?.byteLength || 0;
        }
        for (const baked of materialMap.values()) {
            textureUnits = Math.max(textureUnits, baked.userData?.textureUnits || 0);
            if (baked.userData?.plantSurfaceMap) surfaceTexes.add(baked.userData.plantSurfaceMap);
        }
        let surfaceTextureBytes = 0;
        for (const t of surfaceTexes) surfaceTextureBytes += textureBytes(t);
        return {
            applied,
            meshes: records.length,
            materials: materialMap.size,
            crowns: crownList.length,
            textureUnits,
            draws,
            triangles,
            surfaceTextureBytes,
            shadeAttributeBytes,
        };
    }

    function setPresented(value) {
        presented = value;
        for (const {mesh, source, baked} of records) {
            if (presented && mesh.material === source) mesh.material = baked;
            if (!presented && mesh.material === baked) mesh.material = source;
        }
    }

    return {
        apply,
        restore,
        setPresented,
        setLight,
        beforeRender,
        crowns: () => crownList,
        get revision() { return revision; },
        setCrownSun,
        stats,
        dispose() {
            restore();
            disposed = true;
        },
    };
}
