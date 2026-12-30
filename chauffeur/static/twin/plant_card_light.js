export const PLANT_CARD_EXIT_GLSL = `
float plantCardExitDistance(vec2 p, float radiusSquared, float y, float halfHeight, vec2 d, float dy) {
  // Choose the supporting plane with the shorter worst-case exit. The choice
  // is constant over the card, so the plane distance interpolates exactly.
  float radius = sqrt(radiusSquared);
  float across = sqrt(dot(d, d));
  float vertical = abs(dy);
  float exitDistance = 0.0;
  if (vertical > 0.0 && (across == 0.0 || halfHeight * across < radius * vertical)) {
    exitDistance = (halfHeight - sign(dy) * y) / vertical;
  } else if (across > 0.0) {
    exitDistance = (radius - dot(p, d) / across) / across;
  }
  return exitDistance + 0.05; // Five centimetres in world space.
}

float plantCardRadiusSquared(vec2 up, vec2 edge) {
  // Maximum squared radius of the two corners up + edge and up - edge.
  return dot(up, up) + dot(edge, edge) + 2.0 * abs(dot(up, edge));
}
`;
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

export function patchPlantCardLight(shader) {
    const P = BAKED_PLANT_PARAMS;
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
}

// Snow on a plant card: returns the leaf colour BEFORE lighting. Everything is
// an argument, so any card shader can call it: amount 0 to 1, WORLD normal of the
// leaf cluster, its openness and a 0 to 1 noise value.
export const PLANT_CARD_SNOW_GLSL = `
vec3 plantCardSnow(vec3 leaf, float amount, vec3 worldNormal, float openness, float noise) {
  float facing = smoothstep(0.52, 0.82, worldNormal.y * 0.45 + noise * 0.55);
  float cover = 0.85 * clamp(amount, 0.0, 1.0) * facing * smoothstep(0.25, 0.8, openness);
  return mix(leaf, vec3(0.85, 0.87, 0.9), cover);
}
`;

export const WOOD_STAND_SHADE = Object.freeze({depthFt:60, strength:.75, low:.25, high:.85});

export const PLANT_CARD_SNOW_AVERAGE_GLSL = ['.17','.30','.39','.465','.535','.61','.70','.83'].map(n => `      woodSnowFar += plantCardSnow(woodSnowLeaf, woodSnowAmount, bpNormal, bpOpen, ${n});`).join('\n');

// Set by eye and by white share against High's modelled trees, in bands from crown top to bottom.
const CLUSTER_SNOW = {base: '0.35', relief: '3.0', minOpen: '0.6', faceUp: '0.1, 0.35'};

// Snow on the upper side of each leaf cluster, for a card with a surface picture. Goes after
// patchPlantCardLight's normal and before its light sum, beside PLANT_CARD_SNOW_GLSL. Reads the
// float snowAmount (0 to 1) and changes diffuseColor.
export const PLANT_CLUSTER_SNOW_GLSL = `
    // A trunk or an underside does not face up and carries no snow.
    snowAmount *= smoothstep(${CLUSTER_SNOW.faceUp}, bpNxy.y);
    if (snowAmount > 0.0) {
      // The same picture, blurred to the crown's own shape. What is left over is the upper side of
      // each leaf cluster, so the snow follows the branches and lies as thick low down as at the top.
      float bpCrownLod = max(5.0, plantCardLod + 2.0);
      vec2 bpCrownUv = vMapUv;
      if (seasonCardAtlas > 0.0) {
        // Mip 8 is the last that keeps the leafy and the bare half apart; the inset grows without steps.
        bpCrownLod = min(bpCrownLod, 8.0);
        float bpCrownInset = min(0.25, exp2(bpCrownLod + 1.0) / 1024.0);
        bpCrownUv.x = clamp(vMapUv.x * 0.5, bpCrownInset, 0.5 - bpCrownInset) + (seasonCardBare ? 0.5 : 0.0);
      }
      vec4 bpCrownSurf = textureLod(plantSurfaceMap, bpCrownUv, bpCrownLod);
      // Thin twigs leave almost no coverage to divide by: go to a level normal there.
      vec2 bpCrownXy = mix(vec2(0.5), clamp(bpCrownSurf.rg / max(bpCrownSurf.a, 0.0001), 0.0, 1.0), smoothstep(0.01, 0.08, bpCrownSurf.a)) * 2.0 - 1.0;
      vec3 bpCrownNormal = normalize(bpCamRight * (bpUSign * bpCrownXy.x * ${BAKED_PLANT_PARAMS.sideBoost.toFixed(4)}) + bpViewUp * (bpCrownXy.y * ${BAKED_PLANT_PARAMS.sideBoost.toFixed(4)}) + bpViewF * sqrt(max(0.0, 1.0 - dot(bpCrownXy, bpCrownXy))));
      float bpSnowUp = ${CLUSTER_SNOW.base} + ${CLUSTER_SNOW.relief} * (bpNormal.y - bpCrownNormal.y);
      diffuseColor.rgb = plantCardSnow(diffuseColor.rgb, snowAmount, vec3(0.0, bpSnowUp, 0.0), max(bpOpen, ${CLUSTER_SNOW.minOpen}), 0.5);
    }
`;

// Only the woods have tiled pictures and neighbouring crowns shading their base.
function patchWoodCardSurface(shader, anchor) {
    const surfaceStart = anchor(shader.fragmentShader, '    vec4 bpSurf;');
    const surfaceEnd = anchor(shader.fragmentShader, '    vec3 bpData', surfaceStart);
    shader.fragmentShader = shader.fragmentShader.slice(0, surfaceStart) + `    vec2 woodSurfaceSize = vec2(textureSize(plantSurfaceMap,0));
    float woodSurfaceLod = min(plantCardLod, 4.0) + log2(woodSurfaceSize.x / float(textureSize(map,0).x));
    woodSurfaceLod = max(0.0, woodSurfaceLod);
    vec2 woodSurfaceInset = vec2(exp2(ceil(woodSurfaceLod)) * 0.5) / woodSurfaceSize;
    vec2 woodSurfaceUv = vWoodTile.xy + clamp(vMapUv * woodTileSize.xy, woodSurfaceInset, woodTileSize.xy - woodSurfaceInset);
    if (seasonCardBare) woodSurfaceUv.x += woodTileSize.z;
    vec4 bpSurf = textureLod(plantSurfaceMap, woodSurfaceUv, woodSurfaceLod);
` + shader.fragmentShader.slice(surfaceEnd);
    const shadeStart = anchor(shader.fragmentShader, '  float bpExtSun = vPlantUvY');
    const shadeEnd = anchor(shader.fragmentShader, '\n\n  float bpNdotL', shadeStart);
    const S = WOOD_STAND_SHADE;
    shader.fragmentShader = shader.fragmentShader.slice(0, shadeStart) + `
  float bpExtSun = (1.0 - vWoodTile.w * ${S.strength.toFixed(4)} * (1.0 - smoothstep(${S.low.toFixed(4)}, ${S.high.toFixed(4)}, vPlantUvY)));` + shader.fragmentShader.slice(shadeEnd);
}

// Called after the seasonal surface patch. The standard light loop still owns
// lamp shading, cloud attenuation and sun shadow lookup; only the sun is consumed.
function patchLiveCardLight(shader, woods) {
    const anchor = (text, needle, start=0) => {
      const at=text.indexOf(needle,start);
      if(at<0)throw new Error((woods ? 'Woods missing anchor: ' : 'Yard card missing anchor: ')+needle);
      return at;
    };
    class CheckedText extends String {
      replace(needle,value){if(needle instanceof RegExp){if(!new RegExp(needle.source,needle.flags).test(this))throw new Error((woods ? 'Woods missing anchor: ' : 'Yard card missing anchor: ')+needle);}else anchor(String(this),needle);return new CheckedText(super.replace(needle,value));}
      replaceAll(needle,value){anchor(String(this),needle);return new CheckedText(super.replaceAll(needle,value));}
    }
    const replace = (text, needle, value) => {anchor(text,needle);return new CheckedText(text).replace(needle,value);};
    const standardOutput = 'vec3 outgoingLight = totalDiffuse + totalSpecular + totalEmissiveRadiance;';
    shader.fragmentShader = replace(shader.fragmentShader, standardOutput, 'vec3 outgoingLight = reflectedLight.indirectDiffuse;');
    // The shared vertex shader declares these unconditionally, including Low.
    shader.vertexShader = replace(shader.vertexShader, 'attribute mat3 plantCardCrown;', '')
        .replace(PLANT_CARD_EXIT_GLSL, '');
    patchPlantCardLight(shader);
    shader.vertexShader = replace(shader.vertexShader, 'attribute vec3 plantSunShade;', '')
        .replace('varying vec3 vPlantSunShade;', '').replace('  vPlantSunShade = plantSunShade;', '');
    shader.fragmentShader = replace(shader.fragmentShader, 'varying vec3 vPlantSunShade;', '')
        .replace('const float PLANT_CARD_LEAF_SUN = 0.55;\nconst float PLANT_CARD_BARE_SUN = 0.8;', '')
        .replace('  directLight.color *= seasonCardBare ? PLANT_CARD_BARE_SUN : PLANT_CARD_LEAF_SUN;', '')
        .replace(/uniform vec3 bakedPlant(?:SunDir|SunRgb|FillTop|FillSide|FillBottom);\n/g, '')
        .replaceAll('bakedPlantSunDir', 'woodSunDirection')
        .replaceAll('bakedPlantSunRgb', 'woodSunRgb')
        // Keep standard direct lamp shading, but omit both unused indirect paths
        // (including their environment lookups at the flat card normal).
        .replace('#include <lights_physical_fragment>', `#include <lights_physical_fragment>
#undef RE_IndirectDiffuse
#undef RE_IndirectSpecular`)
        .replace('void main() {', `
float woodSnowAmount = 0.0;
${woods ? 'float woodSnowNoise = 0.5;\nfloat woodSnowFade = 0.0;' : ''}
${PLANT_CARD_SNOW_GLSL}
// r187 expects a view-space normal. IBL already includes PI and intensity;
// divide the combined irradiance once, just as the diffuse BRDF does.
vec3 woodFill(vec3 n) {
  vec3 woodIrradiance = ambientLightColor;
  #if ( NUM_HEMI_LIGHTS > 0 )
    #pragma unroll_loop_start
    for ( int i = 0; i < NUM_HEMI_LIGHTS; i ++ ) {
      woodIrradiance += getHemisphereLightIrradiance( hemisphereLights[ i ], n );
    }
    #pragma unroll_loop_end
  #endif
  #if defined( USE_ENVMAP ) && defined( ENVMAP_TYPE_PMREM )
    woodIrradiance += getIBLIrradiance( n );
  #endif
  return woodIrradiance / PI;
}
void main() {`)
        .replace('IncidentLight directLight;', `vec3 woodSunDirection = vec3(0.0, 1.0, 0.0);
vec3 woodSunRgb = vec3(0.0);
float woodSunBrightness = 0.0;
IncidentLight directLight;`);
    const begin = anchor(shader.fragmentShader, 'getDirectionalLightInfo( directionalLight, directLight );');
    const call = 'RE_Direct( directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );';
    const at = anchor(shader.fragmentShader, call, begin);
    shader.fragmentShader = shader.fragmentShader.slice(0, at) + `
    // Cloud attenuation and the standard shadow lookup have already run.
    {
    float woodBrightness = max(max(directLight.color.r, directLight.color.g), directLight.color.b);
    float woodDirectionLengthSq = dot(directLight.direction, directLight.direction);
    if (woodBrightness > woodSunBrightness && woodDirectionLengthSq > 0.000001) {
      vec3 woodDirection = transformDirectionByInverseViewMatrix( directLight.direction, viewMatrix );
      if (woodDirection.y > 0.0) {
        woodSunBrightness = woodBrightness;
        woodSunRgb = directLight.color / PI;
        woodSunDirection = woodDirection;
      }
    }
    directLight.color = vec3(0.0);
    }
    ` + shader.fragmentShader.slice(at);
    if (woods) patchWoodCardSurface(shader, anchor);
    else {
      const shadeStart = anchor(shader.fragmentShader, '  float bpExtSun = vPlantUvY');
      const shadeEnd = anchor(shader.fragmentShader, '\n\n  float bpNdotL', shadeStart);
      shader.fragmentShader = shader.fragmentShader.slice(0, shadeStart) + '  float bpExtSun = 1.0;' + shader.fragmentShader.slice(shadeEnd);
    }
    const fillStart = anchor(shader.fragmentShader, '  vec3 bpRawFill =');
    const fillEnd = anchor(shader.fragmentShader, '  float bpFillOpen =', fillStart);
    shader.fragmentShader = shader.fragmentShader.slice(0, fillStart) +
        '  vec3 bpRawFill = woodFill(normalize(mat3(viewMatrix) * bpNormal));\n' + shader.fragmentShader.slice(fillEnd);
    const sheenStart = anchor(shader.fragmentShader, '  vec3 bpRefl =');
    const sheenEnd = anchor(shader.fragmentShader, '  vec3 bpSheenSky =', sheenStart);
    shader.fragmentShader = shader.fragmentShader.slice(0, sheenStart) +
        '  vec3 bpSkyRefl = bpRawFill;\n' + shader.fragmentShader.slice(sheenEnd);
    shader.fragmentShader = replace(shader.fragmentShader, 'vec3 bpHalf = normalize(bpSunDir + bpToCam);',
        'vec3 bpHalf = bpSunDir + bpToCam;\n  bpHalf *= inversesqrt(max(dot(bpHalf, bpHalf), 0.000001));');
    shader.fragmentShader = replace(shader.fragmentShader, '  vec3 outgoingLight = diffuseColor.rgb *',
        woods ? `  if (woodSnowAmount > 0.0) {
    vec3 woodSnowLeaf = diffuseColor.rgb;
    diffuseColor.rgb = plantCardSnow(woodSnowLeaf, woodSnowAmount, bpNormal, bpOpen, woodSnowNoise);
    // Flecks smaller than a pixel would shimmer: fade to their average cover, taken
    // over eight quantiles of the noise because the snow threshold is steep.
    if (woodSnowFade > 0.0) {
      vec3 woodSnowFar = vec3(0.0);
${PLANT_CARD_SNOW_AVERAGE_GLSL}
      diffuseColor.rgb = mix(diffuseColor.rgb, woodSnowFar * .125, woodSnowFade);
    }
  }
  vec3 outgoingLight = diffuseColor.rgb *` : `  if (woodSnowAmount > 0.0) {
    float snowAmount = woodSnowAmount;
${PLANT_CLUSTER_SNOW_GLSL}
  }
  vec3 outgoingLight = diffuseColor.rgb *`);
    shader.fragmentShader = replace(shader.fragmentShader, ' + bpSheen;',
        ' + bpSheen + reflectedLight.directDiffuse + reflectedLight.directSpecular + totalEmissiveRadiance;');
    shader.vertexShader=String(shader.vertexShader);shader.fragmentShader=String(shader.fragmentShader);
}

// Both variants use the same live sun, fill, lamps and sheen. Only the woods use noise snow.
export function patchWoodCardLight(shader) { patchLiveCardLight(shader, true); }
export function patchLivePlantCardLight(shader) { patchLiveCardLight(shader, false); }
