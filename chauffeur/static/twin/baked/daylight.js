import * as THREE from 'three';
import {WebGLArrayRenderTarget} from '../../vendor/three-r187/three.core.js';
import {placedCopies} from '../bake/model_occluders.js';
import {bakeAuthoredMaterial} from '../bake/source.js';
import {SOURCE_LAYER} from '../fixture_models.js';
import {sampleRadiance, sampleSkyIrradiance} from '../sky/atmosphere.js';
import {environmentBindings} from '../sky/stage_haze.js';
import {TILE} from './format.js';
import {applyPoints, hasChartAttributes, chartPage, movingReason, pointOwner} from './model_points.js';
import {viewingWallKind} from './receiver_planes.js';
import {transientBakeNode, isViewingWallTop} from './scene_membership.js';
import {BATCH_TILES, preserveRenderer} from './sum_gpu.js';
import {STAGE_WIDTH as SIDE} from './tile_worker.js';

// 1 is High's own fill. Lower values blend in the baked sky.
export const DEFAULT_SHARE = 1;
export const DEFAULT_SHADOW_SIZE = 2048;
export const DEFAULT_SUN_THRESHOLD = 0.5 * Math.PI / 180;
export const SCALE_FACTORS = Object.freeze({
    sky: 1,
    sunDirect: 1 / Math.PI,
    sunBounce: 1,
    hemisphere: 1 / Math.PI,
    environment: 1,
});

const PICK_LAYER = 31;
const HOUSE_LIGHT_TEXEL_M = 0.25 * 0.3048; // 4 texels/ft = 0.0762 m
const YARD_LIGHT_TEXEL_M = 0.5 * 0.3048;   // 2 texels/ft blend across patios/lawn
const QUAD_NODES = [0.0694318442, 0.3300094782, 0.6699905218, 0.9305681558];
const QUAD_WEIGHTS = [0.1739274226, 0.3260725774, 0.3260725774, 0.1739274226];
const ZERO = [0, 0, 0];
// Int16 positions move a point by at most half a step on each axis: diagonal / 65534 / 2.
// 2 mm is below the 7.3–8.5 mm bias for a 12–14 m house shadow area with the sun overhead
// and allows a 262 m diagonal.
const INT16_POS_MAX_DIAGONAL = 0.002 * 2 * 65534;
const THIN_ALTITUDE_TEXELS = 2.2;
const COVERAGE_INSET = 1 / 32;
const EDGE_EPS = 1e-4;

const clamp01 = v => Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0;
const srgbToLinear = c => {
    const v = clamp01(c);
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
};

function unitVector(direction) {
    if (!direction) return null;
    const raw = Array.isArray(direction) || ArrayBuffer.isView(direction)
        ? direction : [direction.x, direction.y, direction.z];
    const len = Math.hypot(raw[0], raw[1], raw[2]);
    if (!Number.isFinite(len) || len <= 1e-8) return null;
    return [raw[0] / len, raw[1] / len, raw[2] / len];
}

function finiteRgb(rgb, fallback = ZERO) {
    if (!rgb) return [...fallback];
    if (rgb.isColor) return [Math.max(0, rgb.r), Math.max(0, rgb.g), Math.max(0, rgb.b)];
    return [0, 1, 2].map(i => Number.isFinite(rgb[i]) ? Math.max(0, rgb[i]) : fallback[i]);
}

function rgbZero(rgb) {
    return !rgb || (rgb[0] <= 0 && rgb[1] <= 0 && rgb[2] <= 0);
}

function rgbChanged(a, b) {
    for (let i = 0; i < 3; i++) {
        const x = a?.[i] ?? 0, y = b?.[i] ?? 0;
        if (x !== y && (x === 0 || y === 0 || Math.abs(x - y) > Math.max(Math.abs(x), Math.abs(y)) * 0.005)) {
            return true;
        }
    }
    return false;
}

function sunActiveFor(lookState) {
    return Boolean(lookState?.sun?.direction && lookState.sun.direction[1] > 0 && !rgbZero(lookState.sun.rgb));
}

// Cosine-weighted horizontal irradiance in the anti-sun hemisphere: avoids the
// narrow solar Mie forward-scatter spike so shaded vertical walls match High's PMREM.
function antiSunSideIrradiance(state) {
    const sun = state.sunDir || [0, 1, 0];
    const az = Math.atan2(sun[2], sun[0]) + Math.PI;
    const nx = Math.cos(az), nz = Math.sin(az);
    const side = [0, 0, 0];
    for (let ring = 0; ring < 4; ring++) {
        const c = QUAD_NODES[ring], s = Math.sqrt(1 - c * c), w = QUAD_WEIGHTS[ring] * 2 * c / 8;
        for (let a = 0; a < 8; a++) {
            const phi = a * Math.PI / 4;
            const d = [nx * c - nz * s * Math.cos(phi), s * Math.sin(phi), nz * c + nx * s * Math.cos(phi)];
            const rad = sampleRadiance(d, state);
            side[0] += rad[0] * w;
            side[1] += rad[1] * w;
            side[2] += rad[2] * w;
        }
    }
    return side;
}

export function daylightLook({
    look,
    sunDirection = null,
    cloudTransmittance,
    share = DEFAULT_SHARE,
    skyIrradiance = null,
    overcast = 0,
    fog = 0,
    moonDirection = null,
    moonFraction = 0,
} = {}) {
    const s = clamp01(share);
    const dir = unitVector(sunDirection);
    const hasLook = look && typeof look === 'object';
    const rawSun = hasLook
        ? (cloudTransmittance !== undefined && Number.isFinite(look.sunClear)
            ? look.sunClear * clamp01(cloudTransmittance)
            : Number.isFinite(look.sun)
                ? look.sun * (cloudTransmittance !== undefined && !Number.isFinite(look.sunClear) ? clamp01(cloudTransmittance) : 1)
                : 0)
        : 0;
    const sunActive = Boolean(dir && dir[1] > 0 && rawSun > 0);
    const sunColorLinear = hasLook && look.sunColor
        ? [0, 1, 2].map(i => srgbToLinear(look.sunColor[i]))
        : [1, 1, 1];
    const bounceRgb = sunActive
        ? sunColorLinear.map(c => c * rawSun * SCALE_FACTORS.sunBounce)
        : [0, 0, 0];
    const directSunRgb = sunActive
        ? sunColorLinear.map(c => c * rawSun * SCALE_FACTORS.sunDirect)
        : [0, 0, 0];

    const ambient = hasLook && Number.isFinite(look.ambient) ? Math.max(0, look.ambient) : 0;
    const environment = hasLook && Number.isFinite(look.environment) ? Math.max(0, look.environment) : 0;
    const skyFill = finiteRgb(hasLook ? (look.skyFill ?? look.skyColor) : null, [1, 1, 1]);
    const groundFill = finiteRgb(hasLook ? (look.groundFill ?? look.groundColor) : null, skyFill);

    const hemiTop = skyFill.map(c => c * ambient * SCALE_FACTORS.hemisphere);
    const hemiBottom = groundFill.map(c => c * ambient * SCALE_FACTORS.hemisphere);

    let envTop = ZERO, envBottom = ZERO, envSide = ZERO;
    if (environment > 0) {
        let irr = skyIrradiance;
        if (!irr) {
            const state = {
                sunDir: dir || [0, -1, 0],
                moonDir: unitVector(moonDirection) || [0, -1, 0],
                moonFraction: clamp01(moonFraction),
                overcast: clamp01(overcast),
                fog: clamp01(fog),
            };
            const base = sampleSkyIrradiance(state);
            irr = {top: base.top, bottom: base.bottom, side: antiSunSideIrradiance(state)};
        }
        const top = finiteRgb(irr.top);
        const bottom = finiteRgb(irr.bottom, top);
        const side = irr.side ? finiteRgb(irr.side) : [0, 1, 2].map(i => 0.5 * (top[i] + bottom[i]));
        const factor = environment * SCALE_FACTORS.environment;
        envTop = top.map(c => c * factor);
        envBottom = bottom.map(c => c * factor);
        envSide = side.map(c => c * factor);
    }

    const hemiSide = [0, 1, 2].map(i => 0.5 * (hemiTop[i] + hemiBottom[i]));
    const fillTop = [0, 1, 2].map(i => hemiTop[i] + envTop[i]);
    const fillBottom = [0, 1, 2].map(i => hemiBottom[i] + envBottom[i]);
    const fillSide = [0, 1, 2].map(i => hemiSide[i] + envSide[i]);
    const scale = rgb => rgb.map(c => c * s);
    const palettes = {
        hemi: {up: scale(hemiTop), side: scale(hemiSide), down: scale(hemiBottom)},
        env: {up: scale(envTop), side: scale(envSide), down: scale(envBottom)},
    };

    const skyRgb = fillTop.map(c => c * SCALE_FACTORS.sky * (1 - s));
    const result = {
        share: s,
        sunDirection: dir,
        sky: skyRgb,
        bounce: {direction: dir, rgb: bounceRgb},
        sun: {direction: dir, rgb: directSunRgb},
        fill: {
            top: fillTop,
            bottom: fillBottom,
            side: fillSide,
            share: s,
        },
        apply(sum, daylight) {
            sum?.setSky(skyRgb);
            sum?.setFill?.(palettes);
            sum?.setSun(dir, bounceRgb);
            return daylight?.update(result);
        },
    };
    return result;
}

const SHADOW_VERTEX = `
precision highp float;
in vec3 position;
#ifdef USE_UV
in vec2 uv;
out vec2 vUv;
#endif
#ifdef USE_SEASON_LEAF
in vec2 seasonLeaf;
out vec2 vSeasonLeaf;
#ifdef PLANT_CARD_INSTANCING
in vec3 plantSeason;
#endif
#endif
#ifdef USE_INSTANCING
in mat4 instanceMatrix;
#endif
uniform mat4 modelViewMatrix;
uniform mat4 projectionMatrix;
void main() {
    #ifdef USE_UV
        vUv = uv;
    #endif
    #ifdef USE_SEASON_LEAF
        vSeasonLeaf = seasonLeaf;
        #ifdef PLANT_CARD_INSTANCING
            vSeasonLeaf.y = plantSeason.x;
            vSeasonLeaf.x = mix(plantSeason.y, plantSeason.z, seasonLeaf.x);
        #endif
    #endif
    vec4 pos = vec4(position, 1.0);
    #ifdef USE_INSTANCING
        pos = instanceMatrix * pos;
    #endif
    gl_Position = projectionMatrix * modelViewMatrix * pos;
}
`;

const SHADOW_FRAGMENT = `
precision highp float;
#ifdef USE_UV
in vec2 vUv;
#endif
#ifdef USE_MAP
uniform sampler2D map;
#endif
#ifdef USE_ALPHAMAP
uniform sampler2D alphaMap;
#endif
#ifdef USE_SEASON_LEAF
in vec2 vSeasonLeaf;
uniform vec3 seasonFoliage;
#endif
uniform float alphaTest;
#ifdef USE_SHADOW_MIP_BIAS
uniform float shadowMipBias;
#endif
out vec4 outColor;
void main() {
    #if defined(USE_MAP) || defined(USE_ALPHAMAP) || defined(USE_SEASON_LEAF)
        float alpha = 1.0;
        #ifdef USE_SEASON_LEAF
            if (vSeasonLeaf.x >= seasonFoliage.x) discard;
        #endif
        #ifdef USE_MAP
            #ifdef USE_SHADOW_MIP_BIAS
                alpha *= texture(map, vUv, shadowMipBias).a;
            #else
                alpha *= texture(map, vUv).a;
            #endif
        #endif
        #ifdef USE_ALPHAMAP
            #ifdef USE_SHADOW_MIP_BIAS
                alpha *= texture(alphaMap, vUv, shadowMipBias).g;
            #else
                alpha *= texture(alphaMap, vUv).g;
            #endif
        #endif
        if (alpha < alphaTest) discard;
    #endif
    outColor = vec4(0.0);
}
`;

const CROWN_SAMPLE_VERTEX = `
precision highp float;
in vec3 crownCenter;
in vec3 crownShape;
in vec3 crownStepDist;
uniform float crownCount;
out vec3 vCenter;
out vec3 vShape;
out vec3 vStepDist;
void main() {
    vCenter = crownCenter;
    vShape = crownShape;
    vStepDist = crownStepDist;
    float u = (float(gl_VertexID) + 0.5) / max(crownCount, 1.0);
    gl_Position = vec4(u * 2.0 - 1.0, 0.0, 0.0, 1.0);
    gl_PointSize = 1.0;
}
`;

const CROWN_SAMPLE_FRAGMENT = `
precision highp float;
uniform sampler2D shadowMap;
uniform mat4 shadowMatrix;
uniform vec3 sunDir;
uniform float depthRange;
uniform float texelWorld;
uniform float softRadiusUv;
in vec3 vCenter;
in vec3 vShape;
in vec3 vStepDist;
out vec4 outColor;

const vec2 DISC9[9] = vec2[9](
    vec2( 0.000,  0.000),
    vec2( 0.924,  0.383), vec2( 0.383,  0.924),
    vec2(-0.383,  0.924), vec2(-0.924,  0.383),
    vec2(-0.924, -0.383), vec2(-0.383, -0.924),
    vec2( 0.383, -0.924), vec2( 0.924, -0.383)
);

float testTier(float yTier, float stepDist) {
    vec3 probe = vec3(vCenter.x, yTier, vCenter.z) + sunDir * stepDist;
    vec4 clip = shadowMatrix * vec4(probe, 1.0);
    vec3 proj = clip.xyz / clip.w * 0.5 + 0.5;
    if (proj.x < 0.0 || proj.x > 1.0 || proj.y < 0.0 || proj.y > 1.0 || proj.z > 1.0) return 1.0;
    float bias = max(3.0e-4, (texelWorld * 1.2) / max(depthRange, 0.1));
    float cmpZ = proj.z - bias;
    float r = max(softRadiusUv * 1.5, 0.0015);
    float vis = 0.0;
    for (int i = 0; i < 9; i++) {
        vec2 suv = clamp(proj.xy + DISC9[i] * r, vec2(0.0), vec2(1.0));
        vis += cmpZ <= textureLod(shadowMap, suv, 0.0).r ? 1.0 : 0.0;
    }
    return vis / 9.0;
}

void main() {
    float lo = testTier(vCenter.y - 0.50 * vShape.y, vStepDist.x);
    float mid = testTier(vCenter.y + 0.10 * vShape.y, vStepDist.y);
    float hi = testTier(vCenter.y + 0.70 * vShape.y, vStepDist.z);
    outColor = vec4(lo, mid, hi, 1.0);
}
`;

const RASTER_VERTEX = `
precision highp float;
precision highp int;
in vec3 position;
#ifdef POINT_MODE
in vec2 octNormal;
uniform int pointStart;
uniform int pageSize;
#else
in vec3 normal;
#endif
in vec2 uv;
uniform vec3 posCenter;
uniform vec3 posHalfExtent;
out vec3 vWorldPos;
out vec3 vWorldNormal;
void main() {
    vWorldPos = position * posHalfExtent + posCenter;
    vec2 rasterUv = uv;
    #ifdef POINT_MODE
        vec3 n = vec3(octNormal, 1.0 - abs(octNormal.x) - abs(octNormal.y));
        n.xy += mix(vec2(max(-n.z, 0.0)), vec2(min(n.z, 0.0)), greaterThanEqual(n.xy, vec2(0.0)));
        vWorldNormal = n;
        if (pointStart >= 0) {
            int texel = pointStart + gl_VertexID;
            rasterUv = (vec2(texel % pageSize, texel / pageSize) + 0.5) / float(pageSize);
        }
        gl_PointSize = 1.0;
    #else
        vWorldNormal = normal;
    #endif
    gl_Position = vec4(rasterUv * 2.0 - 1.0, 0.0, 1.0);
}
`;

const RASTER_FRAGMENT = `
precision highp float;
uniform sampler2D shadowMap;
uniform mat4 shadowMatrix;
uniform vec3 sunDir;
uniform vec3 shadowRight;
uniform vec3 shadowUp;
uniform vec3 houseMin;
uniform vec3 houseMax;
uniform int passMode;
uniform float depthRange;
uniform float shadowExtent;
uniform float texelWorld;
uniform float softRadiusUv;
in vec3 vWorldPos;
in vec3 vWorldNormal;
out vec4 outR;

const vec2 POISSON[16] = vec2[16](
    vec2(-0.94201624, -0.39906216), vec2( 0.94558609, -0.76890725),
    vec2(-0.09418410, -0.92938870), vec2( 0.34495938,  0.29387760),
    vec2(-0.91588581,  0.45771432), vec2(-0.81544232, -0.87912464),
    vec2(-0.38277543,  0.27676845), vec2( 0.97484398,  0.75648379),
    vec2( 0.44323325, -0.97511554), vec2( 0.53742981, -0.47373420),
    vec2(-0.26496911, -0.41893023), vec2( 0.79197514,  0.19090188),
    vec2(-0.24188840,  0.99706507), vec2(-0.81409955,  0.91437590),
    vec2( 0.19984126,  0.78641367), vec2( 0.14383161, -0.14100790)
);

// Byte 0 = uncovered; bytes 1..255 = lit amount in [0, 1].
float encodeCovered(float lit) {
    return (1.0 + clamp(lit, 0.0, 1.0) * 254.0) / 255.0;
}

void main() {
    if (passMode == 1 || passMode == 2) {
        bool inHouse = all(greaterThanEqual(vWorldPos, houseMin))
            && all(lessThanEqual(vWorldPos, houseMax));
        if (passMode == 1 && !inHouse) discard;
        if (passMode == 2 && inHouse) discard;
    }
    vec3 n = normalize(vWorldNormal);
    float ndotl = dot(n, sunDir);
    if (ndotl <= 0.001) {
        outR = vec4(encodeCovered(0.0), 0.0, 0.0, 1.0);
        return;
    }
    float sinTheta = sqrt(max(0.0, 1.0 - ndotl * ndotl));
    float slope = min(sinTheta / max(ndotl, 0.05), 3.0);
    vec3 biasedPos = vWorldPos + n * (texelWorld * (0.75 + 1.25 * sinTheta));
    vec4 clip = shadowMatrix * vec4(biasedPos, 1.0);
    vec3 proj = clip.xyz / clip.w * 0.5 + 0.5;
    if (proj.x < 0.0 || proj.x > 1.0 || proj.y < 0.0 || proj.y > 1.0 || proj.z > 1.0) {
        outR = vec4(encodeCovered(ndotl), 0.0, 0.0, 1.0);
        return;
    }
    float invDepth = 1.0 / max(depthRange, 0.1);
    float depthBias = max(2.0e-4, (texelWorld * (0.5 + 0.8 * slope)) * invDepth);
    float compareZ = proj.z - depthBias;
    // Receiver-plane depth gradient keeps every PCF tap on the surface plane,
    // preventing self-shadowing across wide soft-edge disks at oblique sun angles.
    float invNdotL = 1.0 / max(ndotl, 0.15);
    vec2 planeGrad = vec2(dot(n, shadowRight), dot(n, shadowUp)) * (shadowExtent * invDepth * invNdotL);
    float maxTapShift = max(8.0 * texelWorld, softRadiusUv * shadowExtent * 7.0) * invDepth;
    float lit = 0.0;
    for (int i = 0; i < 16; i++) {
        vec2 offset = POISSON[i] * softRadiusUv;
        vec2 suv = clamp(proj.xy + offset, vec2(0.0), vec2(1.0));
        float mapDepth = textureLod(shadowMap, suv, 0.0).r;
        float tapZ = compareZ + clamp(dot(offset, planeGrad), -maxTapShift, maxTapShift);
        lit += tapZ <= mapDepth ? 1.0 : 0.0;
    }
    lit *= 0.0625;
    outR = vec4(encodeCovered(ndotl * lit), 0.0, 0.0, 1.0);
}
`;

const FULLSCREEN_VERTEX = `
precision highp float;
in vec2 position;
void main() {
    gl_Position = vec4(position * 2.0 - 1.0, 0.0, 1.0);
}
`;

const DILATE_FRAGMENT = `
precision highp float;
precision highp int;
#ifdef FROM_ARRAY
uniform highp sampler2DArray inputTexture;
uniform int inputLayer;
#else
uniform highp sampler2D inputTexture;
#endif
uniform int pageSize;
out vec4 outR;

float sampleAt(ivec2 p) {
    ivec2 c = clamp(p, ivec2(0), ivec2(pageSize - 1));
    #ifdef FROM_ARRAY
        return texelFetch(inputTexture, ivec3(c, inputLayer), 0).r;
    #else
        return texelFetch(inputTexture, c, 0).r;
    #endif
}

const ivec2 RING1[4] = ivec2[4](ivec2(-1, 0), ivec2(1, 0), ivec2(0, -1), ivec2(0, 1));
const ivec2 RING2[4] = ivec2[4](ivec2(-1, -1), ivec2(1, -1), ivec2(-1, 1), ivec2(1, 1));
const ivec2 RING3[4] = ivec2[4](ivec2(-2, 0), ivec2(2, 0), ivec2(0, -2), ivec2(0, 2));
const ivec2 RING4[8] = ivec2[8](
    ivec2(-2, -1), ivec2(2, -1), ivec2(-2, 1), ivec2(2, 1),
    ivec2(-1, -2), ivec2(1, -2), ivec2(-1, 2), ivec2(1, 2)
);

void main() {
    ivec2 p = ivec2(gl_FragCoord.xy);
    float center = sampleAt(p);
    if (center > 0.0) {
        outR = vec4(center, 0.0, 0.0, 1.0);
        return;
    }
    float acc = 0.0;
    float count = 0.0;
    for (int i = 0; i < 4; i++) {
        float s = sampleAt(p + RING1[i]);
        if (s > 0.0) { acc += s; count += 1.0; }
    }
    if (count > 0.0) { outR = vec4(acc / count, 0.0, 0.0, 1.0); return; }
    for (int i = 0; i < 4; i++) {
        float s = sampleAt(p + RING2[i]);
        if (s > 0.0) { acc += s; count += 1.0; }
    }
    if (count > 0.0) { outR = vec4(acc / count, 0.0, 0.0, 1.0); return; }
    for (int i = 0; i < 4; i++) {
        float s = sampleAt(p + RING3[i]);
        if (s > 0.0) { acc += s; count += 1.0; }
    }
    if (count > 0.0) { outR = vec4(acc / count, 0.0, 0.0, 1.0); return; }
    for (int i = 0; i < 8; i++) {
        float s = sampleAt(p + RING4[i]);
        if (s > 0.0) { acc += s; count += 1.0; }
    }
    if (count > 0.0) { outR = vec4(acc / count, 0.0, 0.0, 1.0); return; }
    outR = vec4(0.0);
}
`;

const BLIT_FRAGMENT = `
precision highp float;
precision highp int;
uniform highp sampler2D inputTexture;
out vec4 outR;
void main() {
    float s = texelFetch(inputTexture, ivec2(gl_FragCoord.xy), 0).r;
    outR = vec4(s, 0.0, 0.0, 1.0);
}
`;

const DIRECT_VERTEX = `
precision highp float;
precision highp int;
in vec2 position;
in vec2 sourceSlot;
in vec2 destination;
uniform float targetSize;
uniform float tileSize;
flat out ivec2 source;
flat out ivec2 origin;
void main() {
    source = ivec2(sourceSlot);
    origin = ivec2(destination);
    vec2 uv = (destination + position * tileSize) / targetSize;
    gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0);
}
`;

const DIRECT_FRAGMENT = `
precision highp float;
precision highp int;
uniform highp sampler2DArray cacheTexture;
uniform int inputLayer;
uniform vec3 sunRgb;
flat in ivec2 source;
flat in ivec2 origin;
out vec4 color;
void main() {
    ivec2 at = ivec2(gl_FragCoord.xy) - origin;
    float cached = texelFetch(cacheTexture, ivec3(source + at, inputLayer), 0).r;
    if (cached <= 0.0) {
        color = vec4(0.0);
        return;
    }
    float lit = clamp((cached * 255.0 - 1.0) / 254.0, 0.0, 1.0);
    color = vec4(sunRgb * lit, 0.0);
}
`;

function makeCacheArray(page, depth) {
    return new WebGLArrayRenderTarget(page, page, Math.max(1, depth), {
        format: THREE.RedFormat,
        type: THREE.UnsignedByteType,
        internalFormat: 'R8',
        minFilter: THREE.NearestFilter,
        magFilter: THREE.NearestFilter,
        depthBuffer: false,
        generateMipmaps: false,
    });
}

function makePageScratch(page) {
    return new THREE.WebGLRenderTarget(page, page, {
        format: THREE.RedFormat,
        type: THREE.UnsignedByteType,
        internalFormat: 'R8',
        minFilter: THREE.NearestFilter,
        magFilter: THREE.NearestFilter,
        depthBuffer: false,
        generateMipmaps: false,
    });
}

function makeShadowTarget(size) {
    const depthTexture = new THREE.DepthTexture(size, size, THREE.UnsignedIntType);
    depthTexture.format = THREE.DepthFormat;
    depthTexture.minFilter = THREE.NearestFilter;
    depthTexture.magFilter = THREE.NearestFilter;
    return new THREE.WebGLRenderTarget(size, size, {
        format: THREE.RedFormat,
        type: THREE.UnsignedByteType,
        internalFormat: 'R8',
        minFilter: THREE.NearestFilter,
        magFilter: THREE.NearestFilter,
        depthBuffer: true,
        stencilBuffer: false,
        depthTexture,
    });
}

// Detach the unused R8 color attachment from the shadow FBO and shrink its
// backing storage to 1x1 when WebGL2 accepts a depth-only framebuffer.
function stripShadowColorAttachment(renderer) {
    const gl = renderer.getContext?.();
    if (!gl || gl.isContextLost?.() || !gl.getFramebufferAttachmentParameter || !gl.drawBuffers
        || !gl.framebufferTexture2D || !gl.bindTexture || !gl.texImage2D) {
        return false;
    }
    const colorTex = gl.getFramebufferAttachmentParameter(
        gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.FRAMEBUFFER_ATTACHMENT_OBJECT_NAME,
    );
    if (!colorTex) return false;
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, null, 0);
    gl.drawBuffers([gl.NONE]);
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) {
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, colorTex, 0);
        gl.drawBuffers([gl.COLOR_ATTACHMENT0]);
        return false;
    }
    const prevTex = gl.getParameter(gl.TEXTURE_BINDING_2D);
    gl.bindTexture(gl.TEXTURE_2D, colorTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, 1, 1, 0, gl.RED, gl.UNSIGNED_BYTE, null);
    gl.bindTexture(gl.TEXTURE_2D, prevTex);
    return true;
}

function planShadowRules(plan) {
    const castsById = new Map();
    const robots = new Set();
    if (!plan) return {castsById, robots};
    for (const copy of placedCopies(plan)) castsById.set(copy.id, copy.castsShadow);
    const mobile = piece => ['mower', 'robot_vacuum', 'robot_mop'].includes(piece?.object_kind);
    for (const b of plan.buildings || []) {
        for (const o of b.openings || []) castsById.set(`opening:${b.id}:${o.id}`, o.casts_shadow !== false);
        for (const item of b.items || []) if (mobile(item)) robots.add(`item:${b.id}:${item.id}`);
    }
    for (const fixture of Object.values(plan.light_fixtures || {}).flat()) {
        castsById.set(`fixture:${fixture.id}`, fixture.casts_shadow !== false);
    }
    for (const piece of plan.site?.furniture || []) if (mobile(piece)) robots.add(`furniture:${piece.id}`);
    return {castsById, robots};
}

function isNonCasterSubtree(node) {
    const d = node.userData || {};
    return Boolean(
        transientBakeNode(node)
        || d.viewingWalls === 'cut'
        || node.name === 'gableCut'
        || d.ghost || d.pendingImport || d.bakeOnlyReceiver
        || d.mobileRobot || d.twinMower || d.person || d.avatar
        || d.fireFlame || d.fireSmoke || d.effectFixture || d.distantGround
        || node.name === 'twin-celestial' || node.name === 'twin-atmosphere'
        || node.name === 'level-targets' || node.name === 'Baked depth pass'
        || node.material?.userData?.bakedFrame
    );
}

function isBuildingNode(node) {
    for (let p = node; p; p = p.parent) {
        if (p.userData?.buildingId != null || p.userData?.levelKey != null
            || p.name === 'roof' || p.name === 'gableFull') return true;
    }
    return false;
}

function casterMaterialInfo(mat) {
    if (!mat || Array.isArray(mat)) return null;
    const d = mat.userData || {};
    if (isViewingWallTop(mat)) return null;
    if (mat.name === 'glass' || mat.transmission > 0) return null;
    if (mat.name === 'water' || d.waterSurface || d.litWater) return null;
    if (mat.name === 'fixture' || d.fixtureModelGlow || d.objectLight) return null;
    if (d.grassUniforms || d.grassField) return null;
    if (d.castsShadow === false) return null;
    const isFoliage = Boolean(d.seasonFoliage || d.seasonCardAtlas !== undefined);
    const hasAlphaTest = Boolean((mat.alphaTest > 0) || mat.alphaMap || isFoliage);
    if (mat.transparent && !d.viewingOpaque && !hasAlphaTest) return null;
    return {mat, alphaTested: hasAlphaTest, isFoliage};
}

export const PLANT_TRIS_PER_STEP = 180000;

function readSeasonUniform(mat) {
    if (!mat) return null;
    if (mat.userData?.bakedPlantUniforms?.seasonFoliage) return mat.userData.bakedPlantUniforms.seasonFoliage;
    for (const [, binding] of environmentBindings(mat).bindings) {
        if (binding.uniforms?.seasonFoliage) return binding.uniforms.seasonFoliage;
    }
    return null;
}

function isPlantPictureMesh(node, sourceMat) {
    if (node.geometry?.attributes?.plantCardCrown) return true;
    const d = sourceMat?.userData || {};
    return d.seasonCardAtlas !== undefined || d.seasonFoliage === 'card' || Boolean(d.bakedPlant);
}

function buildShadowCasters(scene, plan, plantTrisPerStep = PLANT_TRIS_PER_STEP, shadowSize = DEFAULT_SHADOW_SIZE) {
    const {castsById, robots} = planShadowRules(plan);
    const shadowScene = new THREE.Scene();
    const houseBox = new THREE.Box3();
    const baseCasterBox = new THREE.Box3();
    const casterBox = new THREE.Box3();
    const ownedMaterials = [];
    let ownedPlantInstanced = [];
    const alphaMaterials = new Map();
    const baseSeasonSources = []; // {uniform, materials: Set<Material>}
    let plantSeasonSources = [];
    // Bias alpha-tested shadow map mip selection to match High's 4096 shadow map so
    // small leaves and pine needles do not thin out below alphaTest at 2048.
    const shadowMipBias = Math.min(0, -Math.log2(4096 / Math.max(1, shadowSize)));
    const opaqueMaterial = new THREE.RawShaderMaterial({
        name: 'daylight-shadow-opaque',
        glslVersion: THREE.GLSL3,
        vertexShader: SHADOW_VERTEX,
        fragmentShader: SHADOW_FRAGMENT,
        side: THREE.DoubleSide,
        colorWrite: false,
        depthTest: true,
        depthWrite: true,
        polygonOffset: true,
        polygonOffsetFactor: 1.5,
        polygonOffsetUnits: 2.0,
    });
    const opaqueInstanced = new THREE.RawShaderMaterial({
        name: 'daylight-shadow-opaque-instanced',
        glslVersion: THREE.GLSL3,
        defines: {USE_INSTANCING: 1},
        vertexShader: SHADOW_VERTEX,
        fragmentShader: SHADOW_FRAGMENT,
        side: THREE.DoubleSide,
        colorWrite: false,
        depthTest: true,
        depthWrite: true,
        polygonOffset: true,
        polygonOffsetFactor: 1.5,
        polygonOffsetUnits: 2.0,
    });
    ownedMaterials.push(opaqueMaterial, opaqueInstanced);

    const seasonUniformIds = new WeakMap();
    let nextSeasonUniformId = 1;
    function seasonUniformId(...holders) {
        for (const h of holders) {
            const live = readSeasonUniform(h);
            if (!live) continue;
            const token = (live.value && typeof live.value === 'object') ? live.value : live;
            let id = seasonUniformIds.get(token);
            if (!id) {
                id = nextSeasonUniformId++;
                seasonUniformIds.set(token, id);
            }
            return id;
        }
        return 0;
    }
    function firstSeasonHolder(...holders) {
        for (const h of holders) {
            if (readSeasonUniform(h)) return h;
        }
        return holders.find(Boolean) || null;
    }

    function getAlphaMaterial(source, geometry, instanced, seasonHolder = null, targetSeasonList = baseSeasonSources, isPlantCaster = false) {
        const d = source.userData || {};
        const hasSeasonLeaf = Boolean((d.seasonFoliage || source.seasonFoliage) && geometry.attributes.seasonLeaf);
        const seasonId = hasSeasonLeaf ? seasonUniformId(seasonHolder, source) : 0;
        const useMipBias = Boolean(isPlantCaster && shadowMipBias !== 0);
        const key = `${source.map?.id ?? 0}:${source.alphaMap?.id ?? 0}:${source.alphaTest}:${source.side}:${hasSeasonLeaf}:${seasonId}:${instanced}:${useMipBias ? 1 : 0}:${targetSeasonList === baseSeasonSources ? 0 : 1}`;
        if (alphaMaterials.has(key)) {
            const existing = alphaMaterials.get(key);
            if (hasSeasonLeaf && seasonHolder && existing._seasonSet) existing._seasonSet.add(seasonHolder);
            return existing;
        }
        const defines = {};
        const uniforms = {
            alphaTest: {value: source.alphaTest > 0 ? source.alphaTest : 0.5},
        };
        if (useMipBias) {
            defines.USE_SHADOW_MIP_BIAS = 1;
            uniforms.shadowMipBias = {value: shadowMipBias};
        }
        if (instanced) defines.USE_INSTANCING = 1;
        if (source.map) { defines.USE_MAP = 1; defines.USE_UV = 1; uniforms.map = {value: source.map}; }
        if (source.alphaMap) { defines.USE_ALPHAMAP = 1; defines.USE_UV = 1; uniforms.alphaMap = {value: source.alphaMap}; }
        let seasonSet = null;
        if (hasSeasonLeaf) {
            defines.USE_SEASON_LEAF = 1;
            const liveFoliage = readSeasonUniform(seasonHolder) || readSeasonUniform(source);
            uniforms.seasonFoliage = {value: liveFoliage?.value ? liveFoliage.value.clone() : new THREE.Vector3(1, 0, 0)};
            seasonSet = new Set();
            if (seasonHolder) seasonSet.add(seasonHolder);
            if (source && source.isMaterial) seasonSet.add(source);
            targetSeasonList.push({uniform: uniforms.seasonFoliage, materials: seasonSet});
        }
        const material = new THREE.RawShaderMaterial({
            name: 'daylight-shadow-alpha',
            glslVersion: THREE.GLSL3,
            defines,
            uniforms,
            vertexShader: SHADOW_VERTEX,
            fragmentShader: SHADOW_FRAGMENT,
            side: THREE.DoubleSide,
            colorWrite: false,
            depthTest: true,
            depthWrite: true,
            polygonOffset: true,
            polygonOffsetFactor: 1.5,
            polygonOffsetUnits: 2.0,
        });
        material._seasonSet = seasonSet;
        alphaMaterials.set(key, material);
        ownedMaterials.push(material);
        return material;
    }

    const tmpBox = new THREE.Box3(), tmpMat = new THREE.Matrix4(), instMat = new THREE.Matrix4();
    let baseCasterCount = 0;

    function addWorldBox(node, geometry, inBuilding) {
        if (!geometry.boundingBox) geometry.computeBoundingBox();
        if (!geometry.boundingBox || geometry.boundingBox.isEmpty()) return;
        if (node.isInstancedMesh) {
            for (let i = 0; i < node.count; i++) {
                node.getMatrixAt(i, instMat);
                tmpMat.multiplyMatrices(node.matrixWorld, instMat);
                tmpBox.copy(geometry.boundingBox).applyMatrix4(tmpMat);
                baseCasterBox.union(tmpBox);
                if (inBuilding) houseBox.union(tmpBox);
            }
        } else {
            tmpBox.copy(geometry.boundingBox).applyMatrix4(node.matrixWorld);
            baseCasterBox.union(tmpBox);
            if (inBuilding) houseBox.union(tmpBox);
        }
    }

    function visitBase(node, owner = null) {
        if (isNonCasterSubtree(node)) return;
        const own = pointOwner(node);
        owner = own || owner;
        if (owner && robots.has(owner)) return;
        if (movingReason(node)) return;
        if (node.isLOD) {
            const mid = node.levels[1]?.object;
            const isModelMid = mid && mid.userData?.modelMaterialKey?.[1] && mid.userData.modelMaterialKey[1] !== 'lod2.glb';
            const level = isModelMid ? mid : node.levels[0]?.object;
            if (level) visitBase(level, owner);
            return;
        }
        const geometry = node.geometry;
        if (node.isMesh && geometry?.attributes.position
            && !node.isSprite && !node.layers.isEnabled(PICK_LAYER) && !node.layers.isEnabled(SOURCE_LAYER)
            && !node.userData.solarConduit && !node.userData.solarConduitHalo
            && !node.userData.kind?.includes?.('water')
            && node.userData.castsShadow !== false) {
            if (!owner || castsById.get(owner) !== false) {
                const sourceMat = bakeAuthoredMaterial(scene, node) || node.material;
                // Plant pictures NEVER cast shadows in the Baked tier.
                if (!isPlantPictureMesh(node, sourceMat)) {
                    const info = casterMaterialInfo(sourceMat);
                    if (info) {
                        const instanced = Boolean(node.isInstancedMesh);
                        const depthMat = info.alphaTested
                            ? getAlphaMaterial(info.mat, geometry, instanced, node.material, baseSeasonSources, false)
                            : (instanced ? opaqueInstanced : opaqueMaterial);
                        let proxy;
                        if (instanced) {
                            proxy = new THREE.InstancedMesh(geometry, depthMat, node.count);
                            proxy.instanceMatrix = node.instanceMatrix;
                        } else {
                            // Plain Mesh also puts SkinnedMesh garage doors in their closed bind pose.
                            proxy = new THREE.Mesh(geometry, depthMat);
                        }
                        proxy.matrixAutoUpdate = false;
                        proxy.matrix.copy(node.matrixWorld);
                        proxy.matrixWorld.copy(node.matrixWorld);
                        proxy.frustumCulled = false;
                        shadowScene.add(proxy);
                        baseCasterCount++;
                        addWorldBox(node, geometry, isBuildingNode(node));
                    }
                }
            }
        }
        for (const child of node.children) visitBase(child, owner);
    }

    let plantShadowBatches = [];
    let plantStats = {
        draws: 0, triangles: 0, uniqueGeometries: 0, uniqueVertices: 0,
        uniqueTriangles: 0, bytes: 0, batches: 0,
    };
    let lastPlantSignature = '';

    function buildPlantShadowBatches() {
        scene.updateWorldMatrix(true, true);
        const plantBuckets = new Map();
        const plantBox = new THREE.Box3();
        const sigParts = [];

        function visitPlants(node, owner = null) {
            if (isNonCasterSubtree(node)) return;
            const own = pointOwner(node);
            owner = own || owner;
            if (owner && robots.has(owner)) return;
            if (movingReason(node)) return;
            if (node.isLOD) {
                const mid = node.levels[1]?.object;
                const isModelMid = mid && mid.userData?.modelMaterialKey?.[1] && mid.userData.modelMaterialKey[1] !== 'lod2.glb';
                const level = isModelMid ? mid : node.levels[0]?.object;
                if (level) visitPlants(level, owner);
                return;
            }
            const placements = node.userData?.plantCasterPlacements;
            if (placements?.length) {
                for (const pl of placements) {
                    if (!pl || !pl.caster || pl.castsShadow === false) continue;
                    if (owner && castsById.get(owner) === false) continue;
                    const worldBase = new THREE.Matrix4().multiplyMatrices(node.matrixWorld, pl.matrix);
                    const cardMat = bakeAuthoredMaterial(scene, node) || node.material || pl.material || null;
                    const seasonHolder = firstSeasonHolder(node.material, cardMat, pl.material);
                    const placementSeasonId = seasonUniformId(node.material, cardMat, pl.material);
                    // The whole placement counts: a new shape, size, tilt or season material at the same spot is a change.
                    sigParts.push([...pl.caster.parts.map(p => p.geometry?.uuid), cardMat?.uuid, pl.material?.uuid, placementSeasonId,
                        ...worldBase.elements.map(v => Math.round(v * 1e4))].join());
                    for (const part of pl.caster.parts) {
                        const geo = part.geometry;
                        if (!geo?.attributes?.position) continue;
                        const partSeasonId = (part.seasonFoliage && geo.attributes.seasonLeaf) ? placementSeasonId : 0;
                        const pKey = `${geo.uuid}:${part.map?.id ?? 0}:${part.alphaMap?.id ?? 0}:${part.alphaTest}:${part.seasonFoliage}:${partSeasonId}:${part.side}`;
                        let bucket = plantBuckets.get(pKey);
                        if (!bucket) {
                            bucket = {part, matrices: [], cardMaterials: new Set(), seasonHolder};
                            plantBuckets.set(pKey, bucket);
                        }
                        if (!bucket.seasonHolder && seasonHolder) bucket.seasonHolder = seasonHolder;
                        const fullMat = new THREE.Matrix4().multiplyMatrices(worldBase, part.matrix);
                        bucket.matrices.push(fullMat);
                        if (node.material) bucket.cardMaterials.add(node.material);
                        if (cardMat) bucket.cardMaterials.add(cardMat);
                        if (pl.material) bucket.cardMaterials.add(pl.material);
                        if (!geo.boundingBox) geo.computeBoundingBox();
                        if (geo.boundingBox && !geo.boundingBox.isEmpty()) {
                            tmpBox.copy(geo.boundingBox).applyMatrix4(fullMat);
                            plantBox.union(tmpBox);
                        }
                    }
                }
            }
            for (const child of node.children) visitPlants(child, owner);
        }
        visitPlants(scene);

        const nextSignature = `${plantBuckets.size}|${sigParts.join(';')}`;
        if (nextSignature === lastPlantSignature && ownedPlantInstanced.length === plantStats.draws) {
            return false;
        }
        lastPlantSignature = nextSignature;

        // Free old plant caster batches before installing the new ones
        for (const inst of ownedPlantInstanced) inst.dispose();
        ownedPlantInstanced = [];
        plantShadowBatches = [];
        plantSeasonSources = [];
        for (const [k, m] of [...alphaMaterials]) {
            if (k.endsWith(':1')) {
                alphaMaterials.delete(k);
                const idx = ownedMaterials.indexOf(m);
                if (idx >= 0) ownedMaterials.splice(idx, 1);
                m.dispose();
            }
        }

        casterBox.copy(baseCasterBox);
        if (!plantBox.isEmpty()) casterBox.union(plantBox);

        let currentBatch = null, currentBatchTris = 0;
        const uniquePlantGeos = new Set();
        let plantCasterDraws = 0, plantCasterTriangles = 0, plantCasterUniqueVertices = 0;
        let plantCasterUniqueTriangles = 0, plantCasterBytes = 0;
        const budget = Math.max(1000, plantTrisPerStep);

        for (const {part, matrices, cardMaterials, seasonHolder} of plantBuckets.values()) {
            const geo = part.geometry;
            const trisPerInst = (geo.index ? geo.index.count : geo.attributes.position.count) / 3;
            if (!trisPerInst || !matrices.length) continue;
            if (!uniquePlantGeos.has(geo)) {
                uniquePlantGeos.add(geo);
                plantCasterUniqueVertices += geo.attributes.position.count;
                plantCasterUniqueTriangles += trisPerInst;
                for (const attr of Object.values(geo.attributes)) plantCasterBytes += attr.array.byteLength;
                if (geo.index) plantCasterBytes += geo.index.array.byteLength;
            }
            const alphaTested = Boolean(part.alphaTest > 0 || part.alphaMap || part.seasonFoliage);
            const firstCardMat = seasonHolder || cardMaterials.values().next().value || null;
            const depthMat = alphaTested ? getAlphaMaterial(part, geo, true, firstCardMat, plantSeasonSources, true) : opaqueInstanced;
            if (alphaTested && depthMat._seasonSet) {
                for (const cm of cardMaterials) depthMat._seasonSet.add(cm);
            }
            const maxPerDraw = Math.max(1, Math.floor(budget / trisPerInst));
            for (let start = 0; start < matrices.length; start += maxPerDraw) {
                const count = Math.min(maxPerDraw, matrices.length - start);
                const drawTris = count * trisPerInst;
                if (!currentBatch || (currentBatchTris > 0 && currentBatchTris + drawTris > budget)) {
                    currentBatch = new THREE.Scene();
                    plantShadowBatches.push(currentBatch);
                    currentBatchTris = 0;
                }
                const inst = new THREE.InstancedMesh(geo, depthMat, count);
                for (let i = 0; i < count; i++) inst.setMatrixAt(i, matrices[start + i]);
                inst.instanceMatrix.needsUpdate = true;
                inst.matrixAutoUpdate = false;
                inst.frustumCulled = false;
                currentBatch.add(inst);
                ownedPlantInstanced.push(inst);
                currentBatchTris += drawTris;
                plantCasterDraws++;
                plantCasterTriangles += drawTris;
            }
        }
        plantStats = {
            draws: plantCasterDraws,
            triangles: Math.round(plantCasterTriangles),
            uniqueGeometries: uniquePlantGeos.size,
            uniqueVertices: plantCasterUniqueVertices,
            uniqueTriangles: Math.round(plantCasterUniqueTriangles),
            bytes: plantCasterBytes,
            batches: plantShadowBatches.length,
        };
        return true;
    }

    scene.updateWorldMatrix(true, true);
    visitBase(scene);
    casterBox.copy(baseCasterBox);
    buildPlantShadowBatches();

    const allSeasonSources = () => [...baseSeasonSources, ...plantSeasonSources];

    function readSeasonSnapshot() {
        const sources = allSeasonSources();
        const values = [];
        for (const entry of sources) {
            let found = null;
            for (const m of entry.materials) {
                const live = readSeasonUniform(m);
                if (live?.value) {
                    found = [live.value.x, live.value.y, live.value.z];
                    break;
                }
            }
            values.push(found ?? [entry.uniform.value.x, entry.uniform.value.y, entry.uniform.value.z]);
        }
        return values;
    }

    function applySeasonSnapshot(snapshot) {
        if (!snapshot) return;
        const sources = allSeasonSources();
        for (let i = 0; i < sources.length && i < snapshot.length; i++) {
            const v = snapshot[i];
            if (v) sources[i].uniform.value.set(v[0], v[1], v[2]);
        }
    }

    applySeasonSnapshot(readSeasonSnapshot());

    return {
        shadowScene,
        get plantShadowBatches() { return plantShadowBatches; },
        houseBox,
        casterBox,
        get casterCount() { return baseCasterCount + plantStats.draws; },
        get plantStats() { return plantStats; },
        refreshPlantCasters: buildPlantShadowBatches,
        readSeasonSnapshot,
        applySeasonSnapshot,
        dispose() {
            for (const inst of ownedPlantInstanced) inst.dispose();
            ownedPlantInstanced = [];
            for (const m of ownedMaterials) m.dispose();
            ownedMaterials.length = 0;
        },
    };
}

function markTileRange(tileSet, pageIndex, uMin, vMin, uMax, vMax, pageSize) {
    const across = pageSize / TILE;
    const perPage = across * across;
    const tx0 = Math.max(0, Math.floor((uMin * pageSize - 2) / TILE));
    const ty0 = Math.max(0, Math.floor((vMin * pageSize - 2) / TILE));
    const tx1 = Math.min(across - 1, Math.floor((uMax * pageSize + 2) / TILE));
    const ty1 = Math.min(across - 1, Math.floor((vMax * pageSize + 2) / TILE));
    for (let ty = ty0; ty <= ty1; ty++) {
        for (let tx = tx0; tx <= tx1; tx++) {
            tileSet.add(pageIndex * perPage + ty * across + tx);
        }
    }
}

// Barycentric coordinates (w0, w1, w2) of the closest point on 2D triangle (A, B, C)
// to point (px, py). Handles degenerate / collinear triangles without NaN.
function closestPointOnTriangle2D(px, py, ax, ay, bx, by, cx, cy, out) {
    const abx = bx - ax, aby = by - ay;
    const acx = cx - ax, acy = cy - ay;
    const apx = px - ax, apy = py - ay;
    const d1 = abx * apx + aby * apy;
    const d2 = acx * apx + acy * apy;
    if (d1 <= 0 && d2 <= 0) { out[0] = 1; out[1] = 0; out[2] = 0; return; }

    const bpx = px - bx, bpy = py - by;
    const d3 = abx * bpx + aby * bpy;
    const d4 = acx * bpx + acy * bpy;
    if (d3 >= 0 && d4 <= d3) { out[0] = 0; out[1] = 1; out[2] = 0; return; }

    const vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0 && (d1 - d3) > 1e-18) {
        const v = d1 / (d1 - d3);
        out[0] = 1 - v; out[1] = v; out[2] = 0;
        return;
    }

    const cpx = px - cx, cpy = py - cy;
    const d5 = abx * cpx + aby * cpy;
    const d6 = acx * cpx + acy * cpy;
    if (d6 >= 0 && d5 <= d6) { out[0] = 0; out[1] = 0; out[2] = 1; return; }

    const vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0 && (d2 - d6) > 1e-18) {
        const w = d2 / (d2 - d6);
        out[0] = 1 - w; out[1] = 0; out[2] = w;
        return;
    }

    const va = d3 * d6 - d5 * d4;
    const d43 = d4 - d3, d56 = d5 - d6;
    if (va <= 0 && d43 >= 0 && d56 >= 0 && (d43 + d56) > 1e-18) {
        const w = d43 / (d43 + d56);
        out[0] = 0; out[1] = 1 - w; out[2] = w;
        return;
    }

    const sum = va + vb + vc;
    if (sum > 1e-18) {
        const denom = 1 / sum;
        const v = vb * denom;
        const w = vc * denom;
        out[0] = 1 - v - w; out[1] = v; out[2] = w;
        return;
    }

    // Collinear/degenerate fallback: closest point among the 3 segments.
    const edges = [
        [ax, ay, bx, by, 0, 1],
        [bx, by, cx, cy, 1, 2],
        [cx, cy, ax, ay, 2, 0],
    ];
    let bestD = Infinity, b0 = 1, b1 = 0, b2 = 0;
    for (const [x0, y0, x1, y1, i0, i1] of edges) {
        const ex = x1 - x0, ey = y1 - y0;
        const len2 = ex * ex + ey * ey;
        const t = len2 > 1e-18 ? Math.max(0, Math.min(1, ((px - x0) * ex + (py - y0) * ey) / len2)) : 0;
        const dx = px - (x0 + t * ex), dy = py - (y0 + t * ey);
        const dist = dx * dx + dy * dy;
        if (dist < bestD) {
            bestD = dist;
            b0 = b1 = b2 = 0;
            if (i0 === 0) b0 = 1 - t; else if (i0 === 1) b1 = 1 - t; else b2 = 1 - t;
            if (i1 === 0) b0 += t; else if (i1 === 1) b1 += t; else b2 += t;
        }
    }
    out[0] = b0; out[1] = b1; out[2] = b2;
}

function segmentIntersectsBox2D(x0, y0, x1, y1, bx0, by0, bx1, by1) {
    let t0 = 0, t1 = 1;
    const dx = x1 - x0, dy = y1 - y0;
    const clip = (p, q) => {
        if (Math.abs(p) < 1e-12) return q >= -1e-9;
        const r = q / p;
        if (p < 0) {
            if (r > t1) return false;
            if (r > t0) t0 = r;
        } else {
            if (r < t0) return false;
            if (r < t1) t1 = r;
        }
        return true;
    };
    return clip(-dx, x0 - bx0) && clip(dx, bx1 - x0)
        && clip(-dy, y0 - by0) && clip(dy, by1 - y0)
        && t0 <= t1 + 1e-9;
}

const _bary = [0, 0, 0];

// Count a centre only if it survives UV packing and stays far enough
// inside each edge to survive the GPU rasterizer's subpixel rounding.
function markTriangleCovered(covered, page, d) {
    const texel = uv => quantizeUint16(uv) * page / 65535;
    const ax = texel(d[6]), ay = texel(d[7]);
    const bx = texel(d[14]), by = texel(d[15]);
    const cx = texel(d[22]), cy = texel(d[23]);
    const area2 = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay);
    if (Math.abs(area2) <= 1e-9) return;
    const winding = Math.sign(area2);
    const edges = [[ax, ay, bx - ax, by - ay], [bx, by, cx - bx, cy - by], [cx, cy, ax - cx, ay - cy]]
        .map(([x, y, dx, dy]) => ({x, y, dx: dx * winding, dy: dy * winding,
            inset: COVERAGE_INSET * Math.hypot(dx, dy)}));
    const iy0 = Math.max(0, Math.ceil(Math.min(ay, by, cy) - 0.5));
    const iy1 = Math.min(page - 1, Math.floor(Math.max(ay, by, cy) - 0.5));

    for (let iy = iy0; iy <= iy1; iy++) {
        let left = 0.5, right = page - 0.5;
        for (const {x, y, dx, dy, inset} of edges) {
            const offset = dx * (iy + 0.5 - y) - inset;
            if (dy > 0) right = Math.min(right, x + offset / dy);
            else if (dy < 0) left = Math.max(left, x + offset / dy);
            else if (offset < 0) { right = -1; break; }
        }
        const end = Math.floor(right - 0.5);
        for (let ix = Math.ceil(left - 0.5); ix <= end; ix++) {
            const bit = iy * page + ix;
            covered[bit >>> 5] |= 1 << (bit & 31);
        }
    }
}

// Emit one conservative point per uncovered texel touched by a thin/small triangle's UV shape,
// staying strictly inside the triangle's own integer chart bounds.
function emitThinTrianglePoints(pointMap, covered, page, tier, absArea, d) {
    const ax = d[6] * page, ay = d[7] * page;
    const bx = d[14] * page, by = d[15] * page;
    const cx = d[22] * page, cy = d[23] * page;

    const minX = Math.min(ax, bx, cx), maxX = Math.max(ax, bx, cx);
    const minY = Math.min(ay, by, cy), maxY = Math.max(ay, by, cy);
    const spanX = maxX - minX, spanY = maxY - minY;
    const e0 = Math.hypot(bx - ax, by - ay);
    const e1 = Math.hypot(cx - bx, cy - by);
    const e2 = Math.hypot(ax - cx, ay - cy);
    const maxEdge = Math.max(e0, e1, e2);
    const signedArea2 = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay);
    const area2 = Math.abs(signedArea2);
    const minAlt = maxEdge > 1e-9 ? area2 / maxEdge : 0;

    if (minAlt >= THIN_ALTITUDE_TEXELS && spanX >= THIN_ALTITUDE_TEXELS && spanY >= THIN_ALTITUDE_TEXELS) {
        return;
    }

    const wideX = spanX > 2 * EDGE_EPS;
    const wideY = spanY > 2 * EDGE_EPS;
    let ix0 = wideX ? Math.floor(minX + EDGE_EPS) : Math.floor(0.5 * (minX + maxX));
    let ix1 = wideX ? Math.floor(maxX - EDGE_EPS) : ix0;
    let iy0 = wideY ? Math.floor(minY + EDGE_EPS) : Math.floor(0.5 * (minY + maxY));
    let iy1 = wideY ? Math.floor(maxY - EDGE_EPS) : iy0;
    ix0 = Math.max(0, Math.min(page - 1, ix0));
    ix1 = Math.max(0, Math.min(page - 1, ix1));
    iy0 = Math.max(0, Math.min(page - 1, iy0));
    iy1 = Math.max(0, Math.min(page - 1, iy1));

    const epsX = wideX ? EDGE_EPS : 0;
    const epsY = wideY ? EDGE_EPS : 0;

    // Orient CCW for 2D SAT half-plane tests when non-degenerate.
    const nonDegenerate = area2 > 1e-10;
    let sx0 = ax, sy0 = ay, sx1 = bx, sy1 = by, sx2 = cx, sy2 = cy;
    if (nonDegenerate && signedArea2 < 0) {
        sx1 = cx; sy1 = cy; sx2 = bx; sy2 = by;
    }
    const ex0 = sx1 - sx0, ey0 = sy1 - sy0;
    const ex1 = sx2 - sx1, ey1 = sy2 - sy1;
    const ex2 = sx0 - sx2, ey2 = sy0 - sy2;

    // For degenerate/collinear triangles, pick the longest edge as the segment.
    let segX0 = ax, segY0 = ay, segX1 = bx, segY1 = by;
    if (!nonDegenerate) {
        if (e1 >= e0 && e1 >= e2) { segX0 = bx; segY0 = by; segX1 = cx; segY1 = cy; }
        else if (e2 >= e0 && e2 >= e1) { segX0 = cx; segY0 = cy; segX1 = ax; segY1 = ay; }
    }

    const triPts = [[ax, ay], [bx, by], [cx, cy]];
    const triEdges = [[ax, ay, bx, by], [bx, by, cx, cy], [cx, cy, ax, ay]];

    for (let iy = iy0; iy <= iy1; iy++) {
        const by0 = iy + epsY;
        const by1 = iy + 1 - epsY;

        // Clip triangle to row band [by0, by1] to get tight x-span in O(1).
        let rowMinX = Infinity, rowMaxX = -Infinity;
        for (let k = 0; k < 3; k++) {
            const vx = triPts[k][0], vy = triPts[k][1];
            if (vy >= by0 - 1e-7 && vy <= by1 + 1e-7) {
                if (vx < rowMinX) rowMinX = vx;
                if (vx > rowMaxX) rowMaxX = vx;
            }
        }
        for (let k = 0; k < 3; k++) {
            const px = triEdges[k][0], py = triEdges[k][1];
            const qx = triEdges[k][2], qy = triEdges[k][3];
            if ((py < by0 && qy < by0) || (py > by1 && qy > by1)) continue;
            const dy = qy - py;
            if (Math.abs(dy) > 1e-12) {
                const t0 = (by0 - py) / dy;
                if (t0 >= 0 && t0 <= 1) {
                    const x = px + t0 * (qx - px);
                    if (x < rowMinX) rowMinX = x;
                    if (x > rowMaxX) rowMaxX = x;
                }
                const t1 = (by1 - py) / dy;
                if (t1 >= 0 && t1 <= 1) {
                    const x = px + t1 * (qx - px);
                    if (x < rowMinX) rowMinX = x;
                    if (x > rowMaxX) rowMaxX = x;
                }
            }
        }
        if (rowMinX > rowMaxX) continue;

        let rx0 = rowMaxX - rowMinX > 2 * EDGE_EPS ? Math.floor(rowMinX + EDGE_EPS) : Math.floor(0.5 * (rowMinX + rowMaxX));
        let rx1 = rowMaxX - rowMinX > 2 * EDGE_EPS ? Math.floor(rowMaxX - EDGE_EPS) : rx0;
        if (rx0 < ix0) rx0 = ix0;
        if (rx1 > ix1) rx1 = ix1;

        for (let ix = rx0; ix <= rx1; ix++) {
            const key = iy * page + ix;
            if ((covered[key >>> 5] & (1 << (key & 31))) !== 0) continue;
            const bx0 = ix + epsX;
            const bx1 = ix + 1 - epsX;
            let hit;
            if (nonDegenerate) {
                const m0x = -ey0 >= 0 ? bx1 : bx0, m0y = ex0 >= 0 ? by1 : by0;
                const m1x = -ey1 >= 0 ? bx1 : bx0, m1y = ex1 >= 0 ? by1 : by0;
                const m2x = -ey2 >= 0 ? bx1 : bx0, m2y = ex2 >= 0 ? by1 : by0;
                hit = (ex0 * (m0y - sy0) - ey0 * (m0x - sx0) >= -1e-7)
                    && (ex1 * (m1y - sy1) - ey1 * (m1x - sx1) >= -1e-7)
                    && (ex2 * (m2y - sy2) - ey2 * (m2x - sx2) >= -1e-7);
            } else {
                hit = segmentIntersectsBox2D(segX0, segY0, segX1, segY1, bx0, by0, bx1, by1);
            }
            if (!hit) continue;

            const tx = ix + 0.5, ty = iy + 0.5;
            closestPointOnTriangle2D(tx, ty, ax, ay, bx, by, cx, cy, _bary);
            const w0 = _bary[0], w1 = _bary[1], w2 = _bary[2];
            const qx = w0 * ax + w1 * bx + w2 * cx;
            const qy = w0 * ay + w1 * by + w2 * cy;
            const distSq = (qx - tx) * (qx - tx) + (qy - ty) * (qy - ty);

            const prev = pointMap.get(key);
            if (prev) {
                if (tier < prev.tier) continue;
                if (tier === prev.tier) {
                    if (distSq > prev.distSq + 1e-9) continue;
                    if (Math.abs(distSq - prev.distSq) <= 1e-9 && absArea <= prev.absArea) continue;
                }
            }

            let nx = w0 * d[3] + w1 * d[11] + w2 * d[19];
            let ny = w0 * d[4] + w1 * d[12] + w2 * d[20];
            let nz = w0 * d[5] + w1 * d[13] + w2 * d[21];
            const nLen = Math.hypot(nx, ny, nz);
            if (nLen > 1e-8) { nx /= nLen; ny /= nLen; nz /= nLen; }
            else { nx = d[3]; ny = d[4]; nz = d[5]; }

            pointMap.set(key, {
                ix, iy, tier, distSq, absArea,
                px: w0 * d[0] + w1 * d[8] + w2 * d[16],
                py: w0 * d[1] + w1 * d[9] + w2 * d[17],
                pz: w0 * d[2] + w1 * d[10] + w2 * d[18],
                nx, ny, nz,
            });
        }
    }
}

function pagePositionTransform(pageBox) {
    if (!pageBox || pageBox.isEmpty()) {
        return {
            useInt16Pos: false,
            posCenter: new THREE.Vector3(0, 0, 0),
            posHalfExtent: new THREE.Vector3(1, 1, 1),
        };
    }
    const size = pageBox.getSize(new THREE.Vector3());
    if (size.length() <= INT16_POS_MAX_DIAGONAL) {
        const posCenter = pageBox.getCenter(new THREE.Vector3());
        const posHalfExtent = new THREE.Vector3(
            Math.max(size.x * 0.5, 1e-6),
            Math.max(size.y * 0.5, 1e-6),
            Math.max(size.z * 0.5, 1e-6),
        );
        return {useInt16Pos: true, posCenter, posHalfExtent};
    }
    return {
        useInt16Pos: false,
        posCenter: new THREE.Vector3(0, 0, 0),
        posHalfExtent: new THREE.Vector3(1, 1, 1),
    };
}

function quantizeInt16(value, center, halfExtent) {
    const n = (value - center) / halfExtent;
    const c = n < -1 ? -1 : n > 1 ? 1 : n;
    return Math.round(c * 32767);
}

function quantizeInt8(value) {
    const c = value < -1 ? -1 : value > 1 ? 1 : value;
    return Math.round(c * 127);
}

function quantizeUint16(value) {
    const c = value < 0 ? 0 : value > 1 ? 1 : value;
    return Math.round(c * 65535);
}

// Pack sorted page triangles with shared-vertex indexing and compact attributes:
// Int16 normalized positions (or Float32 for very large pages), Int8 normalized normals, Uint16 normalized UVs.
function packSurfaceTriangles(list, transform) {
    const triCount = list.length;
    const rawVerts = triCount * 3;
    const {useInt16Pos, posCenter, posHalfExtent} = transform;
    const cx = posCenter.x, cy = posCenter.y, cz = posCenter.z;
    const hx = posHalfExtent.x, hy = posHalfExtent.y, hz = posHalfExtent.z;

    const posBuf = useInt16Pos ? new Int16Array(rawVerts * 3) : new Float32Array(rawVerts * 3);
    const norBuf = new Int8Array(rawVerts * 3);
    const uvBuf = new Uint16Array(rawVerts * 2);
    const indices = new Uint32Array(rawVerts);

    const capacity = 2 ** Math.ceil(Math.log2(Math.max(16, rawVerts * 2)));
    const mask = capacity - 1;
    const table = new Uint32Array(capacity); // stores vertexIndex + 1 (0 = empty)
    const f32View = new Float32Array(3);
    const u32View = new Uint32Array(f32View.buffer);
    let uniqueCount = 0;

    for (let t = 0; t < triCount; t++) {
        const d = list[t].data;
        for (let k = 0; k < 3; k++) {
            const s = k * 8;
            const qnx = quantizeInt8(d[s + 3]);
            const qny = quantizeInt8(d[s + 4]);
            const qnz = quantizeInt8(d[s + 5]);
            const qu = quantizeUint16(d[s + 6]);
            const qv = quantizeUint16(d[s + 7]);

            let px, py, pz, hx0, hy0, hz0;
            if (useInt16Pos) {
                px = quantizeInt16(d[s], cx, hx);
                py = quantizeInt16(d[s + 1], cy, hy);
                pz = quantizeInt16(d[s + 2], cz, hz);
                hx0 = px; hy0 = py; hz0 = pz;
            } else {
                px = Math.fround(d[s]);
                py = Math.fround(d[s + 1]);
                pz = Math.fround(d[s + 2]);
                f32View[0] = px; f32View[1] = py; f32View[2] = pz;
                hx0 = u32View[0]; hy0 = u32View[1]; hz0 = u32View[2];
            }

            let h = Math.imul(hx0, 73856093) ^ Math.imul(hy0, 19349663) ^ Math.imul(hz0, 83492791)
                ^ Math.imul(qu, 2654435761) ^ Math.imul(qv, 2246822519)
                ^ ((qnx & 0xff) | ((qny & 0xff) << 8) | ((qnz & 0xff) << 16));
            let slot = (h ^ (h >>> 16)) & mask;
            let found = -1;
            while (table[slot] !== 0) {
                const vi = table[slot] - 1;
                const v3 = vi * 3, v2 = vi * 2;
                if (posBuf[v3] === px && posBuf[v3 + 1] === py && posBuf[v3 + 2] === pz
                    && norBuf[v3] === qnx && norBuf[v3 + 1] === qny && norBuf[v3 + 2] === qnz
                    && uvBuf[v2] === qu && uvBuf[v2 + 1] === qv) {
                    found = vi;
                    break;
                }
                slot = (slot + 1) & mask;
            }
            if (found < 0) {
                found = uniqueCount++;
                const v3 = found * 3, v2 = found * 2;
                posBuf[v3] = px; posBuf[v3 + 1] = py; posBuf[v3 + 2] = pz;
                norBuf[v3] = qnx; norBuf[v3 + 1] = qny; norBuf[v3 + 2] = qnz;
                uvBuf[v2] = qu; uvBuf[v2 + 1] = qv;
                table[slot] = found + 1;
            }
            indices[t * 3 + k] = found;
        }
    }

    const finalPos = posBuf.slice(0, uniqueCount * 3);
    const finalNor = norBuf.slice(0, uniqueCount * 3);
    const finalUv = uvBuf.slice(0, uniqueCount * 2);
    const finalIndex = uniqueCount <= 65535 ? new Uint16Array(indices) : indices;

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(finalPos, 3, useInt16Pos));
    geo.setAttribute('normal', new THREE.BufferAttribute(finalNor, 3, true));
    geo.setAttribute('uv', new THREE.BufferAttribute(finalUv, 2, true));
    geo.setIndex(new THREE.BufferAttribute(finalIndex, 1));
    const bytes = finalPos.byteLength + finalNor.byteLength + finalUv.byteLength + finalIndex.byteLength;
    return {geo, bytes, vertices: uniqueCount, triangles: triCount};
}

function packPointBuffer(entries, page, transform, start = -1) {
    const count = entries.length;
    if (!count) return {geo: null, bytes: 0};
    const {useInt16Pos, posCenter, posHalfExtent} = transform;
    const cx = posCenter.x, cy = posCenter.y, cz = posCenter.z;
    const hx = posHalfExtent.x, hy = posHalfExtent.y, hz = posHalfExtent.z;

    const posBuf = useInt16Pos ? new Int16Array(count * 3) : new Float32Array(count * 3);
    const norBuf = new Int8Array(count * 2);
    const uvBuf = start < 0 ? new Uint16Array(count * 2) : null;
    for (let i = 0; i < count; i++) {
        const p = entries[i];
        const v3 = i * 3, v2 = i * 2;
        if (useInt16Pos) {
            posBuf[v3] = quantizeInt16(p.px, cx, hx);
            posBuf[v3 + 1] = quantizeInt16(p.py, cy, hy);
            posBuf[v3 + 2] = quantizeInt16(p.pz, cz, hz);
        } else {
            posBuf[v3] = p.px; posBuf[v3 + 1] = p.py; posBuf[v3 + 2] = p.pz;
        }
        const scale = Math.abs(p.nx) + Math.abs(p.ny) + Math.abs(p.nz);
        const x = p.nx / scale, y = p.ny / scale;
        norBuf[v2] = quantizeInt8(p.nz < 0 ? (1 - Math.abs(y)) * (x < 0 ? -1 : 1) : x);
        norBuf[v2 + 1] = quantizeInt8(p.nz < 0 ? (1 - Math.abs(x)) * (y < 0 ? -1 : 1) : y);
        if (uvBuf) {
            uvBuf[v2] = quantizeUint16((p.ix + 0.5) / page);
            uvBuf[v2 + 1] = quantizeUint16((p.iy + 0.5) / page);
        }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(posBuf, 3, useInt16Pos));
    geo.setAttribute('octNormal', new THREE.BufferAttribute(norBuf, 2, true));
    if (uvBuf) geo.setAttribute('uv', new THREE.BufferAttribute(uvBuf, 2, true));
    geo.userData.pointStart = start;
    const bytes = posBuf.byteLength + norBuf.byteLength + (uvBuf?.byteLength ?? 0);
    return {geo, bytes};
}

function buildSurfacePages(scene, manifest, receivers, positionReader) {
    const {page, pages} = manifest;
    const buckets = Array.from({length: pages}, () => []);
    const pageBoxes = Array.from({length: pages}, () => new THREE.Box3());
    const receiverBox = new THREE.Box3();
    const coveredTiles = new Set();

    const p0 = new THREE.Vector3(), p1 = new THREE.Vector3(), p2 = new THREE.Vector3();
    const n0 = new THREE.Vector3(), n1 = new THREE.Vector3(), n2 = new THREE.Vector3();
    const e1 = new THREE.Vector3(), e2 = new THREE.Vector3(), faceN = new THREE.Vector3();
    const normalMatrix = new THREE.Matrix3();

    function visit(node) {
        const d = node.userData || {};
        if (transientBakeNode(node) || node.name === 'gableCut' || node.name === 'Baked depth pass'
            || d.ghost || d.pendingImport || d.mobileRobot || d.twinMower || d.noBake
            || node.material?.userData?.bakedFrame) return;
        const geometry = receivers ? receivers.get(node) : node.geometry;
        if (node.isMesh && hasChartAttributes(geometry)
            && !node.layers.isEnabled(PICK_LAYER) && !node.layers.isEnabled(SOURCE_LAYER)) {
            const mat = bakeAuthoredMaterial(scene, node) || node.material;
            if (mat && !Array.isArray(mat) && !isViewingWallTop(mat)) {
                const posAttr = geometry.attributes.position;
                const read = positionReader?.(node, posAttr) ?? ((vertex, target) => target.fromBufferAttribute(posAttr, vertex));
                const norAttr = geometry.attributes.normal;
                const uv3Attr = geometry.attributes.uv3;
                const index = geometry.index;
                const total = index ? index.count : posAttr.count;
                const first = geometry.drawRange.start;
                const last = Math.min(total, first + geometry.drawRange.count);
                const isCut = viewingWallKind(node) === 'cut';
                const flipSide = mat.side === THREE.BackSide ? -1 : 1;
                normalMatrix.getNormalMatrix(node.matrixWorld);

                for (let offset = first; offset + 2 < last; offset += 3) {
                    const pageIndex = chartPage(geometry, offset);
                    if (pageIndex < 0 || pageIndex >= pages) continue;
                    const i0 = index ? index.getX(offset) : offset;
                    const i1 = index ? index.getX(offset + 1) : offset + 1;
                    const i2 = index ? index.getX(offset + 2) : offset + 2;

                    const u0 = uv3Attr.getX(i0), v0 = uv3Attr.getY(i0);
                    const u1 = uv3Attr.getX(i1), v1 = uv3Attr.getY(i1);
                    const u2 = uv3Attr.getX(i2), v2 = uv3Attr.getY(i2);
                    if (!Number.isFinite(u0) || !Number.isFinite(v0) || !Number.isFinite(u1)
                        || !Number.isFinite(v1) || !Number.isFinite(u2) || !Number.isFinite(v2)) continue;
                    const uMin = Math.min(u0, u1, u2), uMax = Math.max(u0, u1, u2);
                    const vMin = Math.min(v0, v1, v2), vMax = Math.max(v0, v1, v2);
                    if (uMax < 0 || uMin > 1 || vMax < 0 || vMin > 1) continue;
                    const uvArea = (u1 - u0) * (v2 - v0) - (u2 - u0) * (v1 - v0);

                    read(i0, p0);
                    read(i1, p1);
                    read(i2, p2);
                    if (norAttr) {
                        n0.fromBufferAttribute(norAttr, i0).applyMatrix3(normalMatrix).normalize();
                        n1.fromBufferAttribute(norAttr, i1).applyMatrix3(normalMatrix).normalize();
                        n2.fromBufferAttribute(norAttr, i2).applyMatrix3(normalMatrix).normalize();
                    } else {
                        e1.subVectors(p1, p0);
                        e2.subVectors(p2, p0);
                        faceN.crossVectors(e1, e2).applyMatrix3(normalMatrix).normalize();
                        n0.copy(faceN); n1.copy(faceN); n2.copy(faceN);
                    }
                    if (flipSide < 0) { n0.negate(); n1.negate(); n2.negate(); }
                    p0.applyMatrix4(node.matrixWorld);
                    p1.applyMatrix4(node.matrixWorld);
                    p2.applyMatrix4(node.matrixWorld);

                    pageBoxes[pageIndex].expandByPoint(p0).expandByPoint(p1).expandByPoint(p2);
                    receiverBox.expandByPoint(p0).expandByPoint(p1).expandByPoint(p2);
                    markTileRange(coveredTiles, pageIndex, uMin, vMin, uMax, vMax, page);

                    // Priority: 0 = UV-backfacing twin (drawn first), 1 = cut wall, 2 = full/host (drawn last).
                    const tier = uvArea < -1e-12 ? 0 : isCut ? 1 : 2;
                    buckets[pageIndex].push({
                        tier,
                        absArea: Math.abs(uvArea),
                        data: [
                            p0.x, p0.y, p0.z, n0.x, n0.y, n0.z, u0, v0,
                            p1.x, p1.y, p1.z, n1.x, n1.y, n1.z, u1, v1,
                            p2.x, p2.y, p2.z, n2.x, n2.y, n2.z, u2, v2,
                        ],
                    });
                }
            }
        }
        for (const child of node.children) visit(child);
    }

    scene.updateWorldMatrix(true, true);
    visit(scene);

    const geometries = [];
    const pointGeometries = [];
    const transforms = [];
    let bufferBytes = 0;
    let totalTriangles = 0;
    let totalConservativePoints = 0;

    for (let p = 0; p < pages; p++) {
        const list = buckets[p];
        const transform = pagePositionTransform(pageBoxes[p]);
        transforms.push(transform);
        if (!list.length) {
            geometries.push(null);
            pointGeometries.push(null);
            continue;
        }
        // Painter's order: lower priority drawn first; within a tier, larger UV area
        // drawn last so broad host charts overwrite small clamped proxy slivers.
        list.sort((a, b) => a.tier - b.tier || a.absArea - b.absArea);

        const covered = new Uint32Array((page * page + 31) >>> 5);
        for (let t = 0; t < list.length; t++) {
            markTriangleCovered(covered, page, list[t].data);
        }

        const pointMap = new Map();
        for (let t = 0; t < list.length; t++) {
            const item = list[t];
            emitThinTrianglePoints(pointMap, covered, page, item.tier, item.absArea, item.data);
        }

        const packedTris = packSurfaceTriangles(list, transform);
        geometries.push(packedTris.geo);
        bufferBytes += packedTris.bytes;
        totalTriangles += packedTris.triangles;

        if (pointMap.size > 0) {
            const packedPts = packPointBuffer([...pointMap.values()], page, transform);
            pointGeometries.push(packedPts.geo);
            bufferBytes += packedPts.bytes;
            totalConservativePoints += pointMap.size;
        } else {
            pointGeometries.push(null);
        }
    }
    return {
        geometries,
        pointGeometries,
        transforms,
        pageBoxes,
        receiverBox,
        coveredTiles,
        bufferBytes,
        totalTriangles,
        totalConservativePoints,
    };
}

async function buildVertexPages(scene, plan, points, manifest, receiverBox, coveredTiles, receivers) {
    const {page, pages, vertexPages = 0} = manifest;
    const pageBoxes = Array.from({length: vertexPages}, () => new THREE.Box3());
    if (!vertexPages || !points || !manifest.models?.length) {
        return {
            geometries: Array.from({length: vertexPages}, () => []),
            transforms: Array.from({length: vertexPages}, () => pagePositionTransform(null)),
            pageBoxes,
            bufferBytes: 0,
            totalPoints: 0,
        };
    }
    const bound = await applyPoints(scene, plan || {}, points, manifest.models, {
        attributes: () => ['position', 'normal'], receivers, pointRule: manifest.pointRule,
    });
    const pageArea = page * page;
    const across = page / TILE;
    const tilesPerPage = across * across;
    const pointMap = new Map();
    const modelCounts = new Map(manifest.models.map(({id, count}) => [id, count]));
    const sparseModels = new Set();
    const p0 = new THREE.Vector3(), p1 = new THREE.Vector3(), p2 = new THREE.Vector3();
    const n0 = new THREE.Vector3(), n1 = new THREE.Vector3(), n2 = new THREE.Vector3();
    const e1 = new THREE.Vector3(), e2 = new THREE.Vector3(), faceN = new THREE.Vector3();
    const normalMatrix = new THREE.Matrix3();

    for (const copy of bound.lit) {
        const before = pointMap.size;
        for (const part of copy.parts) {
            const geo = part.geometry;
            const posAttr = geo.attributes.position;
            const norAttr = geo.attributes.normal;
            const ptAttr = geo.attributes.bakedPoint;
            if (!posAttr || !ptAttr) continue;
            const index = geo.index;
            const total = index ? index.count : posAttr.count;
            const first = geo.drawRange.start;
            const last = Math.min(total, first + geo.drawRange.count);
            const flipSide = part.material?.side === THREE.BackSide ? -1 : 1;
            const mirrored = part.matrix.determinant() < 0;
            // Native whole geometries keep the source winding in litGeometry even when mirrored.
            const nativeUnflipped = mirrored && geo.attributes.position === part.node.geometry.attributes.position;
            normalMatrix.getNormalMatrix(part.matrix);

            for (let offset = first; offset + 2 < last; offset += 3) {
                const i0 = index ? index.getX(offset) : offset;
                const i1 = index ? index.getX(offset + 1) : offset + 1;
                const i2 = index ? index.getX(offset + 2) : offset + 2;
                p0.fromBufferAttribute(posAttr, i0).applyMatrix4(part.matrix);
                p1.fromBufferAttribute(posAttr, i1).applyMatrix4(part.matrix);
                p2.fromBufferAttribute(posAttr, i2).applyMatrix4(part.matrix);
                e1.subVectors(p1, p0);
                e2.subVectors(p2, p0);
                faceN.crossVectors(e1, e2);
                const area = faceN.length();
                if (area > 1e-12) {
                    faceN.divideScalar(area);
                    if (nativeUnflipped) faceN.negate();
                } else {
                    faceN.set(0, 1, 0);
                }
                const verts = [
                    [i0, p0, n0],
                    [i1, p1, n1],
                    [i2, p2, n2],
                ];
                for (const [vi, wp, wn] of verts) {
                    const id = ptAttr.getX(vi);
                    if (id < 0) continue;
                    const existing = pointMap.get(id);
                    if (existing && existing.area >= area) continue;
                    if (norAttr) {
                        wn.fromBufferAttribute(norAttr, vi).applyMatrix3(normalMatrix);
                        const len = wn.length();
                        if (len > 1e-8) wn.divideScalar(len);
                        else wn.copy(faceN);
                    } else {
                        wn.copy(faceN);
                    }
                    if (flipSide < 0) wn.negate();
                    pointMap.set(id, {model: copy.id, area,
                        px: wp.x, py: wp.y, pz: wp.z, nx: wn.x, ny: wn.y, nz: wn.z});
                }
            }
        }
        if (pointMap.size - before !== modelCounts.get(copy.id)) sparseModels.add(copy.id);
    }

    const buckets = Array.from({length: vertexPages}, () => []);
    const ptVec = new THREE.Vector3();
    for (const [id, entry] of pointMap) {
        const vp = Math.floor(id / pageArea);
        if (vp < 0 || vp >= vertexPages) continue;
        const within = id % pageArea;
        const ix = within % page, iy = Math.floor(within / page);
        buckets[vp].push({within, ix, iy, ...entry});
        ptVec.set(entry.px, entry.py, entry.pz);
        pageBoxes[vp].expandByPoint(ptVec);
        receiverBox.expandByPoint(ptVec);
        const tile = (pages + vp) * tilesPerPage + Math.floor(iy / TILE) * across + Math.floor(ix / TILE);
        coveredTiles.add(tile);
    }

    const geometries = [];
    const transforms = [];
    let bufferBytes = 0;
    for (let vp = 0; vp < vertexPages; vp++) {
        const list = buckets[vp];
        const transform = pagePositionTransform(pageBoxes[vp]);
        transforms.push(transform);
        const pageGeometries = [];
        const sparse = [];
        let run = [];
        const pack = (entries, start) => {
            if (!entries.length) return;
            const {geo, bytes} = packPointBuffer(entries, page, transform, start);
            bufferBytes += bytes;
            pageGeometries.push(geo);
        };
        for (const point of list.sort((a, b) => a.within - b.within)) {
            // Missing draw-range points can leave holes within a model.
            // Only those models need explicit coordinates.
            if (sparseModels.has(point.model)) {
                sparse.push(point);
                continue;
            }
            if (run.length && point.within !== run.at(-1).within + 1) {
                pack(run, run[0].within);
                run = [];
            }
            run.push(point);
        }
        pack(run, run[0]?.within);
        pack(sparse, -1);
        geometries.push(pageGeometries);
    }
    return {geometries, transforms, pageBoxes, bufferBytes, totalPoints: pointMap.size};
}

function fitShadowCamera(camera, targetBox, casterBox, sunDir, shadowSize, margin = 0.5) {
    const dir = new THREE.Vector3(...sunDir).normalize();
    const upRef = Math.abs(dir.y) > 0.99 ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0, 1, 0);
    const right = new THREE.Vector3().crossVectors(upRef, dir).normalize();
    const up = new THREE.Vector3().crossVectors(dir, right).normalize();
    const center = targetBox.getCenter(new THREE.Vector3());

    // View space: camera sits along +dir looking at center (-dir is camera -Z).
    const projBox = (box, outMin, outMax) => {
        const corners = [
            [box.min.x, box.min.y, box.min.z], [box.max.x, box.min.y, box.min.z],
            [box.min.x, box.max.y, box.min.z], [box.max.x, box.max.y, box.min.z],
            [box.min.x, box.min.y, box.max.z], [box.max.x, box.min.y, box.max.z],
            [box.min.x, box.max.y, box.max.z], [box.max.x, box.max.y, box.max.z],
        ];
        const v = new THREE.Vector3();
        for (const [x, y, z] of corners) {
            v.set(x - center.x, y - center.y, z - center.z);
            const lx = v.dot(right), ly = v.dot(up), lz = v.dot(dir);
            if (lx < outMin[0]) outMin[0] = lx;
            if (ly < outMin[1]) outMin[1] = ly;
            if (lz < outMin[2]) outMin[2] = lz;
            if (lx > outMax[0]) outMax[0] = lx;
            if (ly > outMax[1]) outMax[1] = ly;
            if (lz > outMax[2]) outMax[2] = lz;
        }
    };

    const tMin = [Infinity, Infinity, Infinity], tMax = [-Infinity, -Infinity, -Infinity];
    projBox(targetBox, tMin, tMax);
    const cMin = [...tMin], cMax = [...tMax];
    if (!casterBox.isEmpty()) projBox(casterBox, cMin, cMax);

    const extent = Math.max(0.5, tMax[0] - tMin[0], tMax[1] - tMin[1]) + 2 * margin;
    const texelWorld = extent / shadowSize;
    const cx = Math.round(((tMin[0] + tMax[0]) * 0.5) / texelWorld) * texelWorld;
    const cy = Math.round(((tMin[1] + tMax[1]) * 0.5) / texelWorld) * texelWorld;
    const half = extent * 0.5;
    const nearDist = 1.0;
    const camOffset = cMax[2] + nearDist + margin;
    const depthRange = Math.max(1.0, (cMax[2] - cMin[2]) + 2 * margin);

    camera.position.copy(center).addScaledVector(right, cx).addScaledVector(up, cy).addScaledVector(dir, camOffset);
    camera.up.copy(up);
    camera.lookAt(center.clone().addScaledVector(right, cx).addScaledVector(up, cy));
    camera.left = -half;
    camera.right = half;
    camera.top = half;
    camera.bottom = -half;
    camera.near = nearDist;
    camera.far = nearDist + depthRange;
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld(true);

    const shadowMatrix = new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    return {shadowMatrix, right, up, extent, texelWorld, depthRange};
}

function makeDirectPass(cacheTexture) {
    const corner = new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1]), 2);
    const data = new THREE.InstancedInterleavedBuffer(new Float32Array(4 * BATCH_TILES), 4).setUsage(THREE.DynamicDrawUsage);
    const geometry = new THREE.InstancedBufferGeometry();
    geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(0.5, 0.5, 0), 1);
    geometry.setAttribute('position', corner);
    geometry.setAttribute('sourceSlot', new THREE.InterleavedBufferAttribute(data, 2, 0));
    geometry.setAttribute('destination', new THREE.InterleavedBufferAttribute(data, 2, 2));
    const range = {start: 0, count: 0};

    const material = new THREE.RawShaderMaterial({
        name: 'daylight-direct',
        glslVersion: THREE.GLSL3,
        vertexShader: DIRECT_VERTEX,
        fragmentShader: DIRECT_FRAGMENT,
        uniforms: {
            cacheTexture: {value: cacheTexture},
            inputLayer: {value: 0},
            targetSize: {value: SIDE},
            tileSize: {value: TILE},
            sunRgb: {value: new THREE.Vector3()},
        },
        depthTest: false,
        depthWrite: false,
        toneMapped: false,
        blending: THREE.CustomBlending,
        blendSrc: THREE.OneFactor,
        blendDst: THREE.OneFactor,
    });
    const scene = new THREE.Scene();
    const mesh = new THREE.Mesh(geometry, material);
    mesh.frustumCulled = false;
    scene.add(mesh);
    return {
        scene, material, geometry, data,
        byteLength: data.array.byteLength + corner.array.byteLength,
        update(count) {
            geometry.instanceCount = count;
            range.count = count * 4;
            data.updateRanges[0] = range;
            data.needsUpdate = true;
        },
        dispose() {
            geometry.dispose();
            material.dispose();
        },
    };
}

function makeFullscreenPass(name, fragmentShader, uniforms, defines = {}) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1]), 2));
    geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(0.5, 0.5, 0), 1);
    const material = new THREE.RawShaderMaterial({
        name,
        glslVersion: THREE.GLSL3,
        defines,
        uniforms,
        vertexShader: FULLSCREEN_VERTEX,
        fragmentShader,
        depthTest: false,
        depthWrite: false,
        toneMapped: false,
        blending: THREE.NoBlending,
    });
    const scene = new THREE.Scene();
    const mesh = new THREE.Mesh(geometry, material);
    mesh.frustumCulled = false;
    scene.add(mesh);
    return {
        scene, material,
        dispose() { geometry.dispose(); material.dispose(); },
    };
}

function makeRasterMaterial(pointMode) {
    return new THREE.RawShaderMaterial({
        name: pointMode ? 'daylight-raster-points' : 'daylight-raster-surface',
        glslVersion: THREE.GLSL3,
        defines: pointMode ? {POINT_MODE: 1} : {},
        uniforms: {
            shadowMap: {value: null},
            shadowMatrix: {value: new THREE.Matrix4()},
            sunDir: {value: new THREE.Vector3(0, 1, 0)},
            shadowRight: {value: new THREE.Vector3(1, 0, 0)},
            shadowUp: {value: new THREE.Vector3(0, 1, 0)},
            houseMin: {value: new THREE.Vector3(-Infinity, -Infinity, -Infinity)},
            houseMax: {value: new THREE.Vector3(Infinity, Infinity, Infinity)},
            posCenter: {value: new THREE.Vector3(0, 0, 0)},
            posHalfExtent: {value: new THREE.Vector3(1, 1, 1)},
            passMode: {value: 0},
            pointStart: {value: -1},
            pageSize: {value: 1},
            depthRange: {value: 100},
            shadowExtent: {value: 10},
            texelWorld: {value: 0.02},
            softRadiusUv: {value: 0.002},
        },
        vertexShader: RASTER_VERTEX,
        fragmentShader: RASTER_FRAGMENT,
        side: THREE.DoubleSide,
        depthTest: false,
        depthWrite: false,
        toneMapped: false,
        blending: THREE.NoBlending,
    });
}

function makeDummyRasterGeometry() {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Int16Array(9), 3, true));
    geo.setAttribute('normal', new THREE.BufferAttribute(new Int8Array([0, 127, 0, 0, 127, 0, 0, 127, 0]), 3, true));
    geo.setAttribute('octNormal', new THREE.BufferAttribute(new Int8Array([0, 127, 0, 127, 0, 127]), 2, true));
    geo.setAttribute('uv', new THREE.BufferAttribute(new Uint16Array(6), 2, true));
    return geo;
}

// Exact ray-OBB exit distance along +sunDir from world point (px, py, pz).
// Expanding the plant's local bounds by the world PCF disc radius + texel margin
// guarantees no vertex of the plant's own caster geometry can occlude any PCF tap.
// Accepted approximation for overlapping crowns: stepping out to the exit of a
// crown's own OBB avoids per-plant shadow maps at the cost of skipping foliage of
// another plant that penetrates inside this crown's OBB along the sun ray; occluders
// outside the OBB (Stage 2) and all house/wall/eave occluders (Stage 1) are still caught.
function rayExitObb(px, py, pz, dx, dy, dz, obb, pad) {
    if (!obb?.invMatrix || !obb.bMin || !obb.bMax) return 0;
    const e = obb.invMatrix.elements;
    const ox = e[0] * px + e[4] * py + e[8] * pz + e[12];
    const oy = e[1] * px + e[5] * py + e[9] * pz + e[13];
    const oz = e[2] * px + e[6] * py + e[10] * pz + e[14];
    const ldx = e[0] * dx + e[4] * dy + e[8] * dz;
    const ldy = e[1] * dx + e[5] * dy + e[9] * dz;
    const ldz = e[2] * dx + e[6] * dy + e[10] * dz;
    const rx = Math.hypot(e[0], e[4], e[8]) * pad;
    const ry = Math.hypot(e[1], e[5], e[9]) * pad;
    const rz = Math.hypot(e[2], e[6], e[10]) * pad;
    let tMin = -Infinity, tMax = Infinity;
    const slab = (o, d, lo, hi) => {
        if (Math.abs(d) < 1e-8) return o >= lo && o <= hi;
        let t0 = (lo - o) / d, t1 = (hi - o) / d;
        if (t0 > t1) { const tmp = t0; t0 = t1; t1 = tmp; }
        if (t0 > tMin) tMin = t0;
        if (t1 < tMax) tMax = t1;
        return tMin <= tMax;
    };
    if (!slab(ox, ldx, obb.bMin.x - rx, obb.bMax.x + rx)
        || !slab(oy, ldy, obb.bMin.y - ry, obb.bMax.y + ry)
        || !slab(oz, ldz, obb.bMin.z - rz, obb.bMax.z + rz)) {
        return 0;
    }
    return tMax > 0 ? tMax + 0.05 : 0;
}

// 7-point isotropic horizontal disc (center + 6-ring at 0.68 * radius) across each crown's
// width so bushes half under an eave reflect their sunlit outer half at zero per-frame cost.
const CROWN_HORIZ_OFFSETS = [
    [0, 0],
    [0.68, 0],
    [0.34, 0.5889],
    [-0.34, 0.5889],
    [-0.68, 0],
    [-0.34, -0.5889],
    [0.34, -0.5889],
];
const SAMPLES_PER_CROWN = CROWN_HORIZ_OFFSETS.length;

function averageCrownSamples(rawBytes, crownCount) {
    const out = new Uint8Array(crownCount * 4);
    for (let i = 0; i < crownCount; i++) {
        let r = 0, g = 0, b = 0;
        const base = i * SAMPLES_PER_CROWN * 4;
        for (let s = 0; s < SAMPLES_PER_CROWN; s++) {
            const o = base + s * 4;
            r += rawBytes[o];
            g += rawBytes[o + 1];
            b += rawBytes[o + 2];
        }
        out[i * 4] = Math.round(r / SAMPLES_PER_CROWN);
        out[i * 4 + 1] = Math.round(g / SAMPLES_PER_CROWN);
        out[i * 4 + 2] = Math.round(b / SAMPLES_PER_CROWN);
        out[i * 4 + 3] = 255;
    }
    return out;
}

function makeCrownSamplePass() {
    const geometry = new THREE.BufferGeometry();
    const material = new THREE.RawShaderMaterial({
        name: 'daylight-crown-sample',
        glslVersion: THREE.GLSL3,
        vertexShader: CROWN_SAMPLE_VERTEX,
        fragmentShader: CROWN_SAMPLE_FRAGMENT,
        uniforms: {
            shadowMap: {value: null},
            shadowMatrix: {value: new THREE.Matrix4()},
            sunDir: {value: new THREE.Vector3(0, 1, 0)},
            depthRange: {value: 100},
            texelWorld: {value: 0.02},
            softRadiusUv: {value: 0.002},
            crownCount: {value: 1},
        },
        depthTest: false,
        depthWrite: false,
        toneMapped: false,
        blending: THREE.NoBlending,
    });
    const points = new THREE.Points(geometry, material);
    points.frustumCulled = false;
    const scene = new THREE.Scene();
    scene.add(points);
    let target = null, capacityPx = 0, readBuf = null, pbo = null, sync = null, pendingCrowns = 0, pollCount = 0;
    let cachedCrowns = null, stepDistAttr = null;

    function forgetContext() {
        pbo = null;
        sync = null;
        pendingCrowns = 0;
        pollCount = 0;
    }

    function clearGlErrors(gl) {
        if (!gl || typeof gl.getError !== 'function' || gl.isContextLost?.()) return;
        const noError = gl.NO_ERROR ?? 0;
        for (let i = 0; i < 16; i++) {
            if (gl.isContextLost?.() || gl.getError() === noError) break;
        }
    }

    function takeGlError(gl) {
        if (!gl || typeof gl.getError !== 'function') return 0;
        if (gl.isContextLost?.()) return gl.CONTEXT_LOST_WEBGL ?? 0x9242;
        const noError = gl.NO_ERROR ?? 0;
        let first = noError;
        for (let i = 0; i < 16; i++) {
            if (gl.isContextLost?.()) return first !== noError ? first : (gl.CONTEXT_LOST_WEBGL ?? 0x9242);
            const err = gl.getError();
            if (err === noError) break;
            if (first === noError) first = err;
        }
        return first;
    }

    function clearPending(gl) {
        if (gl?.isContextLost?.()) {
            forgetContext();
            return;
        }
        if (sync && gl?.deleteSync) gl.deleteSync(sync);
        sync = null;
        pendingCrowns = 0;
        pollCount = 0;
    }

    function ensureCapacity(pxCount, gl) {
        if (pxCount <= capacityPx && target) return;
        clearPending(gl);
        if (target) target.dispose();
        if (pbo) {
            if (gl && !gl.isContextLost?.() && gl.deleteBuffer) gl.deleteBuffer(pbo);
            pbo = null;
        }
        capacityPx = Math.max(16 * SAMPLES_PER_CROWN, pxCount);
        target = new THREE.WebGLRenderTarget(capacityPx, 1, {
            format: THREE.RGBAFormat,
            type: THREE.UnsignedByteType,
            minFilter: THREE.NearestFilter,
            magFilter: THREE.NearestFilter,
            depthBuffer: false,
            generateMipmaps: false,
        });
        readBuf = new Uint8Array(capacityPx * 4);
    }

    function syncGeometry(crowns, n) {
        if (cachedCrowns && cachedCrowns.length === n && stepDistAttr
            && cachedCrowns.every((c, i) => c === crowns[i])) return;
        cachedCrowns = crowns.slice(0, n);
        const total = n * SAMPLES_PER_CROWN;
        const centers = new Float32Array(total * 3);
        const shapes = new Float32Array(total * 3);
        const steps = new Float32Array(total * 3);
        for (let i = 0; i < n; i++) {
            const c = crowns[i];
            for (let s = 0; s < SAMPLES_PER_CROWN; s++) {
                const idx = (i * SAMPLES_PER_CROWN + s) * 3;
                const [ox, oz] = CROWN_HORIZ_OFFSETS[s];
                centers[idx] = c.center[0] + ox * c.radius;
                centers[idx + 1] = c.center[1];
                centers[idx + 2] = c.center[2] + oz * c.radius;
                shapes[idx] = c.radius;
                shapes[idx + 1] = c.halfHeight;
                shapes[idx + 2] = c.crownCenterFrac ?? 0.58;
            }
        }
        geometry.setAttribute('crownCenter', new THREE.BufferAttribute(centers, 3));
        geometry.setAttribute('crownShape', new THREE.BufferAttribute(shapes, 3));
        stepDistAttr = new THREE.BufferAttribute(steps, 3);
        geometry.setAttribute('crownStepDist', stepDistAttr);
        geometry.setDrawRange(0, total);
    }

    function writeStepDists(crowns, n, useObbExit, fit, sunDir, softRadiusUv) {
        const total = n * SAMPLES_PER_CROWN;
        const arr = stepDistAttr.array;
        if (!useObbExit) {
            arr.fill(0, 0, total * 3);
        } else {
            const rWorld = Math.max(softRadiusUv * 1.5, 0.0015) * fit.extent;
            const pad = rWorld + 2.5 * fit.texelWorld;
            const dx = sunDir[0], dy = sunDir[1], dz = sunDir[2];
            for (let i = 0; i < n; i++) {
                const c = crowns[i];
                const cx = c.center[0], cy = c.center[1], cz = c.center[2], hh = c.halfHeight;
                for (let s = 0; s < SAMPLES_PER_CROWN; s++) {
                    const [ox, oz] = CROWN_HORIZ_OFFSETS[s];
                    const px = cx + ox * c.radius;
                    const pz = cz + oz * c.radius;
                    const idx = (i * SAMPLES_PER_CROWN + s) * 3;
                    arr[idx] = rayExitObb(px, cy - 0.50 * hh, pz, dx, dy, dz, c.obb, pad);
                    arr[idx + 1] = rayExitObb(px, cy + 0.10 * hh, pz, dx, dy, dz, c.obb, pad);
                    arr[idx + 2] = rayExitObb(px, cy + 0.70 * hh, pz, dx, dy, dz, c.obb, pad);
                }
            }
        }
        stepDistAttr.needsUpdate = true;
    }

    function renderPass(renderer, orthoCam, crowns, shadowTexture, fit, sunDir, softRadiusUv, {useObbExit, combineMin, readback}) {
        const n = crowns?.length || 0;
        const gl = renderer.getContext?.();
        if (gl?.isContextLost?.()) {
            forgetContext();
            return {pending: false, bytes: null, lost: true};
        }
        if (readback) clearPending(gl);
        if (!n || !renderer.readRenderTargetPixels) return {pending: false, bytes: null};
        const pxCount = n * SAMPLES_PER_CROWN;
        ensureCapacity(pxCount, gl);
        syncGeometry(crowns, n);
        writeStepDists(crowns, n, useObbExit, fit, sunDir, softRadiusUv);

        const u = material.uniforms;
        u.shadowMap.value = shadowTexture;
        u.shadowMatrix.value.copy(fit.shadowMatrix);
        u.sunDir.value.set(sunDir[0], sunDir[1], sunDir[2]);
        u.depthRange.value = fit.depthRange;
        u.texelWorld.value = fit.texelWorld;
        u.softRadiusUv.value = softRadiusUv;
        u.crownCount.value = capacityPx;

        if (combineMin) {
            material.blending = THREE.CustomBlending;
            material.blendEquation = THREE.MinEquation;
            material.blendSrc = THREE.OneFactor;
            material.blendDst = THREE.OneFactor;
            renderer.autoClear = false;
        } else {
            material.blending = THREE.NoBlending;
            renderer.autoClear = false;
        }

        renderer.setRenderTarget(target);
        renderer.state.buffers.color.setMask(true);
        renderer.render(scene, orthoCam);
        if (!readback) return {pending: false, bytes: null};
        if (gl?.isContextLost?.()) {
            forgetContext();
            return {pending: false, bytes: null, lost: true};
        }

        // Use non-blocking WebGL2 PBO + fenceSync so the shadow pass never stalls the pipeline.
        if (gl && gl.PIXEL_PACK_BUFFER && gl.fenceSync && gl.getBufferSubData && gl.createBuffer) {
            if (!pbo) {
                clearGlErrors(gl);
                const nextPbo = gl.createBuffer();
                if (nextPbo) {
                    let allocFailed = false;
                    try {
                        gl.bindBuffer(gl.PIXEL_PACK_BUFFER, nextPbo);
                        gl.bufferData(gl.PIXEL_PACK_BUFFER, capacityPx * 4, gl.STREAM_READ);
                    } catch {
                        allocFailed = true;
                    } finally {
                        if (!gl.isContextLost?.()) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
                    }
                    if (gl.isContextLost?.()) {
                        forgetContext();
                        return {pending: false, bytes: null, lost: true};
                    }
                    if (allocFailed || takeGlError(gl) !== (gl.NO_ERROR ?? 0)) {
                        gl.deleteBuffer?.(nextPbo);
                        return {pending: false, bytes: null, failed: true};
                    }
                    pbo = nextPbo;
                }
            }
            if (pbo && !gl.isContextLost?.()) {
                let readFailed = false;
                try {
                    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo);
                    gl.readPixels(0, 0, pxCount, 1, gl.RGBA, gl.UNSIGNED_BYTE, 0);
                } catch {
                    readFailed = true;
                } finally {
                    if (!gl.isContextLost?.()) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
                }
                if (gl.isContextLost?.()) {
                    forgetContext();
                    return {pending: false, bytes: null, lost: true};
                }
                if (readFailed) {
                    return {pending: false, bytes: null, failed: true};
                }
                const nextSync = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
                if (nextSync && !gl.isContextLost?.()) {
                    sync = nextSync;
                    pendingCrowns = n;
                    pollCount = 0;
                    return {pending: true, bytes: null};
                }
            }
            if (gl.isContextLost?.()) {
                forgetContext();
                return {pending: false, bytes: null, lost: true};
            }
        }

        try {
            renderer.readRenderTargetPixels(target, 0, 0, pxCount, 1, readBuf);
        } catch {
            if (gl?.isContextLost?.()) {
                forgetContext();
                return {pending: false, bytes: null, lost: true};
            }
            return {pending: false, bytes: null, failed: true};
        }
        if (gl?.isContextLost?.()) {
            forgetContext();
            return {pending: false, bytes: null, lost: true};
        }
        return {pending: false, bytes: averageCrownSamples(readBuf, n)};
    }

    return {
        scene,
        warmGeometry() {
            if (!geometry.attributes.crownCenter) {
                geometry.setAttribute('crownCenter', new THREE.BufferAttribute(new Float32Array(3), 3));
                geometry.setAttribute('crownShape', new THREE.BufferAttribute(new Float32Array([1, 1, 0.58]), 3));
                stepDistAttr = new THREE.BufferAttribute(new Float32Array(3), 3);
                geometry.setAttribute('crownStepDist', stepDistAttr);
                geometry.setDrawRange(0, 1);
                cachedCrowns = null;
            }
        },
        startHouse(renderer, orthoCam, crowns, shadowTexture, fit, sunDir, softRadiusUv, readback = false) {
            return renderPass(renderer, orthoCam, crowns, shadowTexture, fit, sunDir, softRadiusUv, {
                useObbExit: false, combineMin: false, readback,
            });
        },
        startPlants(renderer, orthoCam, crowns, shadowTexture, fit, sunDir, softRadiusUv, combineMin = false) {
            return renderPass(renderer, orthoCam, crowns, shadowTexture, fit, sunDir, softRadiusUv, {
                useObbExit: true, combineMin, readback: true,
            });
        },
        flush(renderer) {
            const gl = renderer.getContext?.();
            if (sync && gl && !gl.isContextLost?.()) gl.flush?.();
        },
        poll(renderer) {
            if (!sync || !pendingCrowns) return {done: true, bytes: null};
            const gl = renderer.getContext?.();
            if (!gl || gl.isContextLost?.()) {
                forgetContext();
                return {done: true, bytes: null, lost: true};
            }
            const ALREADY_SIGNALED = gl.ALREADY_SIGNALED ?? 0x911A;
            const TIMEOUT_EXPIRED = gl.TIMEOUT_EXPIRED ?? 0x911B;
            const CONDITION_SATISFIED = gl.CONDITION_SATISFIED ?? 0x911C;
            const isSignaled = s => s === ALREADY_SIGNALED || s === CONDITION_SATISFIED;
            let status = gl.clientWaitSync(sync, 0, 0);
            if (status === TIMEOUT_EXPIRED) {
                pollCount++;
                if (pollCount < 30) return {done: false, bytes: null};
                status = gl.clientWaitSync(sync, gl.SYNC_FLUSH_COMMANDS_BIT, 5_000_000);
            }
            const n = pendingCrowns;
            const activeSync = sync;
            sync = null;
            pendingCrowns = 0;
            pollCount = 0;
            if (gl.isContextLost?.()) {
                forgetContext();
                return {done: true, bytes: null, lost: true};
            }
            gl.deleteSync?.(activeSync);
            if (!isSignaled(status) || !pbo) {
                return {done: true, bytes: null, failed: true};
            }
            const raw = new Uint8Array(n * SAMPLES_PER_CROWN * 4);
            let copyFailed = false;
            try {
                gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo);
                gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, raw);
            } catch {
                copyFailed = true;
            } finally {
                if (!gl.isContextLost?.()) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
            }
            if (gl.isContextLost?.()) {
                forgetContext();
                return {done: true, bytes: null, lost: true};
            }
            if (copyFailed || takeGlError(gl) !== (gl.NO_ERROR ?? 0)) {
                return {done: true, bytes: null, failed: true};
            }
            return {done: true, bytes: averageCrownSamples(raw, n)};
        },
        cancel(renderer) {
            clearPending(renderer?.getContext?.());
        },
        onContextLost() {
            forgetContext();
        },
        dispose(renderer) {
            const gl = renderer?.getContext?.();
            if (gl?.isContextLost?.()) {
                forgetContext();
            } else {
                clearPending(gl);
                if (pbo && gl?.deleteBuffer) { gl.deleteBuffer(pbo); pbo = null; }
            }
            if (target) { target.dispose(); target = null; }
            geometry.dispose();
            material.dispose();
        },
    };
}

export function createDaylight({
    renderer,
    scene,
    plan = {},
    manifest,
    points = null,
    receivers = null,
    positionReader = null,
    plants = null,
    share = DEFAULT_SHARE,
    shadowSize = DEFAULT_SHADOW_SIZE,
    pagesPerStep = 1,
    plantTrisPerStep = PLANT_TRIS_PER_STEP,
    sunThreshold = DEFAULT_SUN_THRESHOLD,
    onChange = null,
    clock = () => performance.now(),
    timer = {set: (fn, ms) => setTimeout(fn, ms), clear: id => clearTimeout(id)},
} = {}) {
    if (!renderer || !scene || !manifest) {
        throw new Error('createDaylight requires renderer, scene, and manifest.');
    }
    const {page, pages, vertexPages = 0} = manifest;
    const totalPages = pages + vertexPages;
    const MAX_CROWN_READBACK_TRIES = 3;
    const CROWN_RETRY_BASE_MS = 2000;
    const CROWN_RETRY_MAX_MS = 60000;
    const moveChord = 2 * Math.sin(
        Math.max(0, Math.min(Math.PI, Number.isFinite(sunThreshold) ? sunThreshold : DEFAULT_SUN_THRESHOLD)) * 0.5,
    );
    const preserve = preserveRenderer(renderer);
    const orthoCam = new THREE.Camera();
    const shadowCam = new THREE.OrthographicCamera(-10, 10, 10, -10, 1, 100);
    const crownSamplePass = makeCrownSamplePass();
    let plantsRef = plants;

    const directPass = makeDirectPass(null);
    const surfaceRasterMat = makeRasterMaterial(false);
    const pointRasterMat = makeRasterMaterial(true);
    pointRasterMat.uniforms.pageSize.value = page;
    function rasterPoints(geo) {
        const points = new THREE.Points(geo, pointRasterMat);
        points.frustumCulled = false;
        points.onBeforeRender = () => {
            pointRasterMat.uniforms.pointStart.value = geo.userData.pointStart;
            pointRasterMat.uniformsNeedUpdate = true;
        };
        return points;
    }
    const dilate2D = makeFullscreenPass('daylight-dilate-2d', DILATE_FRAGMENT, {
        inputTexture: {value: null},
        pageSize: {value: page},
    });
    const dilateArray = makeFullscreenPass('daylight-dilate-array', DILATE_FRAGMENT, {
        inputTexture: {value: null},
        inputLayer: {value: 0},
        pageSize: {value: page},
    }, {FROM_ARRAY: 1});
    const blitPass = makeFullscreenPass('daylight-blit', BLIT_FRAGMENT, {
        inputTexture: {value: null},
    });

    let current = daylightLook({look: null, share});
    let cacheActive = null, cacheReady = false, shadowTarget = null, shadowInitialized = false;
    let shadowDepthOnly = true, pageScratch = null;
    let activeSunDir = null;
    let activeSeasonSnapshot = null;
    let notifiedSunRgb = ZERO;
    let setupState = null;
    let warmupPromise = null;
    let needsWarmup = false;
    let job = null;
    let casterGeneration = 0;
    let renderedCasterGeneration = -1;
    let sunEpoch = 0;
    let lastWrittenCrown = null;
    let crownFailure = null;
    let crownRetryTimer = null;
    let dirtyPlantCasters = false;
    let lastYardCardsVersion = 0;
    let yardNodes = [];
    let disposed = false, lost = false;

    function clearCrownRetryTimer() {
        if (crownRetryTimer !== null) {
            const id = crownRetryTimer;
            crownRetryTimer = null;
            timer.clear(id);
        }
    }

    function clearCrownFailure() {
        clearCrownRetryTimer();
        crownFailure = null;
    }

    function yardCardsDirty() {
        return Boolean(setupState?.ready && readYardCardsVersion() !== lastYardCardsVersion);
    }

    function sunRedrawOwed() {
        if (!sunActiveFor(current)) return false;
        if (!cacheReady) return true;
        if (casterGeneration !== renderedCasterGeneration) return true;
        if (!activeSunDir || sunMovedBeyondThreshold(current.sun.direction, activeSunDir)) return true;
        if (setupState?.ready && seasonSnapshotChanged(setupState.casters.readSeasonSnapshot(), activeSeasonSnapshot)) {
            return true;
        }
        return false;
    }

    function crownReadbackFailed(now) {
        return Boolean(
            crownFailure
            && crownFailure.count >= MAX_CROWN_READBACK_TRIES
            && crownFailure.sunEpoch === sunEpoch
            && sameCrownSnapshot(crownFailure, now),
        );
    }

    function crownReadbackPaused(now) {
        return Boolean(
            crownReadbackFailed(now)
            && crownFailure.retryAt !== null
            && clock() < crownFailure.retryAt,
        );
    }

    function scheduleCrownRetry(delayMs) {
        clearCrownRetryTimer();
        if (disposed || lost || !crownFailure) return;
        crownFailure.retryAt = clock() + delayMs;
        let fired = false;
        const id = timer.set(() => {
            fired = true;
            crownRetryTimer = null;
            if (disposed || lost || !crownFailure) return;
            const now = captureCrownSnapshot();
            if (!sunActiveFor(current) || crownFailure.sunEpoch !== sunEpoch || !sameCrownSnapshot(crownFailure, now)) {
                clearCrownFailure();
                return;
            }
            crownFailure.retryAt = null;
            if (!isSettled()) onChange?.({type: 'retry'});
        }, delayMs);
        if (!fired) crownRetryTimer = id;
    }

    function crownSampleOwed() {
        if (!sunActiveFor(current)) return false;
        if (!renderer.readRenderTargetPixels) return false;
        const now = captureCrownSnapshot();
        if (!now.crowns.length) return false;
        if (lastWrittenCrown && lastWrittenCrown.sunEpoch === sunEpoch && sameCrownSnapshot(lastWrittenCrown, now)) {
            return false;
        }
        if (crownReadbackPaused(now)) return false;
        return true;
    }

    function isSettled() {
        if (disposed || lost) return false;
        if (!sunActiveFor(current)) return !job;
        if (job) return false;
        if (!setupState?.ready || needsWarmup || warmupPromise) return false;
        if (dirtyPlantCasters || yardCardsDirty()) return false;
        if (sunRedrawOwed()) return false;
        if (crownSampleOwed()) return false;
        return true;
    }

    function captureCrownSnapshot() {
        const crowns = plantsRef?.crowns?.();
        return {
            plants: plantsRef || null,
            revision: plantsRef?.revision ?? null,
            crowns: crowns?.length ? crowns.slice() : [],
        };
    }

    function sameCrownSnapshot(a, b) {
        if (!a || !b) return false;
        if (a.plants !== b.plants || a.revision !== b.revision) return false;
        if (a.crowns.length !== b.crowns.length) return false;
        for (let i = 0; i < a.crowns.length; i++) {
            if (a.crowns[i] !== b.crowns[i]) return false;
        }
        return true;
    }

    function seasonSnapshotChanged(a, b) {
        if (!a || !b) return false;
        if (a.length !== b.length) return true;
        for (let i = 0; i < a.length; i++) {
            const ax = a[i]?.[0], bx = b[i]?.[0];
            if (ax === undefined || bx === undefined) continue;
            if ((ax <= 0) !== (bx <= 0) || (ax >= 1) !== (bx >= 1) || Math.abs(ax - bx) > 0.02) {
                return true;
            }
        }
        return false;
    }

    function readYardCardsVersion() {
        let v = 0;
        for (const y of yardNodes) v += y.userData?.plantCardsVersion || 0;
        return v;
    }

    function collectYardNodes() {
        const list = [];
        scene.traverse(n => {
            if (n.name === 'yard' || n.userData?.plantCardsVersion !== undefined) list.push(n);
        });
        yardNodes = list;
        lastYardCardsVersion = readYardCardsVersion();
    }

    const metrics = {
        redraws: 0,
        directCalls: 0,
        directDraws: 0,
        shadowDraws: 0,
        shadowTriangles: 0,
        shadowPasses: 0,
        crownReadbackFailures: 0,
        lastRedrawMs: 0,
        largestStepMs: 0,
        pageMs: [],
    };

    function syncDirectUniforms() {
        const u = directPass.material.uniforms;
        u.sunRgb.value.set(current.sun.rgb[0], current.sun.rgb[1], current.sun.rgb[2]);
        u.cacheTexture.value = cacheActive?.texture ?? null;
    }
    syncDirectUniforms();

    function releaseTransient() {
        if (shadowTarget) {
            shadowTarget.depthTexture?.dispose();
            shadowTarget.dispose();
            shadowTarget = null;
            shadowInitialized = false;
        }
        if (pageScratch) {
            pageScratch.dispose();
            pageScratch = null;
        }
    }

    async function warmShaders(casters) {
        if (disposed || lost || !renderer.compileAsync) return;
        const dummyGeo = makeDummyRasterGeometry();
        const dummySurfaceScene = new THREE.Scene();
        dummySurfaceScene.add(new THREE.Mesh(dummyGeo, surfaceRasterMat));
        const dummyPointScene = new THREE.Scene();
        dummyPointScene.add(new THREE.Points(dummyGeo, pointRasterMat));
        let promises;
        try {
            promises = preserve(() => {
                const gl = renderer.getContext?.();
                if (gl?.isContextLost?.()) return [];
                const list = [];
                if (casters?.shadowScene?.children?.length) {
                    list.push(renderer.compileAsync(casters.shadowScene, shadowCam));
                }
                for (const batch of casters?.plantShadowBatches || []) {
                    if (batch.children.length) list.push(renderer.compileAsync(batch, shadowCam));
                }
                list.push(renderer.compileAsync(dummySurfaceScene, orthoCam));
                list.push(renderer.compileAsync(dummyPointScene, orthoCam));
                list.push(renderer.compileAsync(dilate2D.scene, orthoCam));
                list.push(renderer.compileAsync(dilateArray.scene, orthoCam));
                list.push(renderer.compileAsync(blitPass.scene, orthoCam));
                list.push(renderer.compileAsync(directPass.scene, orthoCam));
                if (plantsRef?.crowns?.()?.length) {
                    crownSamplePass.warmGeometry();
                    list.push(renderer.compileAsync(crownSamplePass.scene, orthoCam));
                }
                return list;
            });
            await Promise.all(promises);
        } finally {
            dummyGeo.dispose();
        }
    }

    function beginSetup() {
        const state = {ready: false, error: null, promise: null};
        setupState = state;
        state.promise = (async () => {
            await Promise.resolve();
            if (disposed || setupState !== state) return;
            const casters = buildShadowCasters(scene, plan, plantTrisPerStep, shadowSize);
            collectYardNodes();
            const surface = buildSurfacePages(scene, manifest, receivers, positionReader);
            const vertex = await buildVertexPages(scene, plan, points, manifest, surface.receiverBox, surface.coveredTiles, receivers);
            if (disposed || setupState !== state) {
                casters.dispose();
                for (const g of [...surface.geometries, ...surface.pointGeometries, ...vertex.geometries.flat()]) g?.dispose();
                return;
            }
            const houseBox = casters.houseBox.clone();
            if (!houseBox.isEmpty()) {
                houseBox.min.x -= 1.5; houseBox.max.x += 1.5;
                houseBox.min.z -= 1.5; houseBox.max.z += 1.5;
                houseBox.min.y -= 0.5; houseBox.max.y += 0.5;
            }
            const yardBox = surface.receiverBox.clone();
            if (yardBox.isEmpty() && !casters.casterBox.isEmpty()) yardBox.copy(casters.casterBox);
            const hSize = houseBox.isEmpty() ? new THREE.Vector3() : houseBox.getSize(new THREE.Vector3());
            const ySize = yardBox.isEmpty() ? new THREE.Vector3() : yardBox.getSize(new THREE.Vector3());
            const hSpan = Math.max(hSize.x, hSize.z);
            const ySpan = Math.max(ySize.x, ySize.z);
            const twoPass = !houseBox.isEmpty() && hSpan > 0 && ySpan > hSpan * 1.15;

            // Classify each page: 0 = empty, 1 = house only, 2 = yard only, 3 = mixed (straddles houseBox).
            const allBoxes = [...surface.pageBoxes, ...vertex.pageBoxes];
            const allGeos = [...surface.geometries.map(geo => geo ? [geo] : []), ...vertex.geometries];
            const pageTransforms = [...surface.transforms, ...vertex.transforms];
            const pageKinds = allBoxes.map((box, idx) => {
                if (!allGeos[idx].length || box.isEmpty()) return 0;
                if (!twoPass) return 1;
                const intersectsHouse = box.intersectsBox(houseBox);
                const fullyInside = houseBox.containsBox(box);
                if (fullyInside) return 1;
                return intersectsHouse ? 3 : 2;
            });

            // Wrap each page's static geometry in a reusable Scene.
            // Conservative thin-triangle points draw BEFORE triangles (renderOrder 0 vs 1)
            // so a real covered texel always wins.
            const pageScenes = allGeos.map((geometries, idx) => {
                if (!geometries.length) return null;
                const s = new THREE.Scene();
                if (idx < pages) {
                    const ptGeo = surface.pointGeometries[idx];
                    if (ptGeo) {
                        s.add(rasterPoints(ptGeo));
                    }
                    const mesh = new THREE.Mesh(geometries[0], surfaceRasterMat);
                    mesh.frustumCulled = false;
                    mesh.renderOrder = 1;
                    s.add(mesh);
                } else {
                    for (const geo of geometries) s.add(rasterPoints(geo));
                }
                return s;
            });

            await warmShaders(casters);
            if (disposed || setupState !== state) {
                casters.dispose();
                for (const g of [...surface.geometries, ...surface.pointGeometries, ...vertex.geometries.flat()]) g?.dispose();
                return;
            }

            Object.assign(state, {
                ready: true,
                casters,
                surface,
                vertex,
                pageScenes,
                pageTransforms,
                pageKinds,
                uploadedPages: new Uint8Array(totalPages),
                houseBox,
                yardBox,
                twoPass,
                coveredTiles: Uint32Array.from(surface.coveredTiles).sort(),
                receiverBytes: surface.bufferBytes + vertex.bufferBytes,
            });
            onChange?.({type: 'setup'});
        })().catch(error => {
            if (setupState === state) state.error = error;
        });
    }

    function sunMovedBeyondThreshold(a, b) {
        if (!a || !b) return true;
        if (a === b || (a[0] === b[0] && a[1] === b[1] && a[2] === b[2])) return false;
        const la = Math.hypot(a[0], a[1], a[2]);
        const lb = Math.hypot(b[0], b[1], b[2]);
        if (la <= 1e-8 || lb <= 1e-8) return true;
        const dx = a[0] / la - b[0] / lb;
        const dy = a[1] / la - b[1] / lb;
        const dz = a[2] / la - b[2] / lb;
        return Math.hypot(dx, dy, dz) > moveChord + 1e-12;
    }

    function startJob(mode = 'full') {
        if (mode === 'full') {
            clearCrownFailure();
        } else {
            clearCrownRetryTimer();
            if (crownFailure && (crownFailure.sunEpoch !== sunEpoch || !sameCrownSnapshot(crownFailure, captureCrownSnapshot()))) {
                crownFailure = null;
            }
        }
        const sunDir = mode === 'crowns-only' && activeSunDir
            ? [...activeSunDir]
            : [...current.sun.direction];
        if (mode === 'full') {
            cacheActive ??= makeCacheArray(page, totalPages);
            if (pages > 0) pageScratch ??= makePageScratch(page);
        }
        shadowTarget ??= makeShadowTarget(shadowSize);
        // Take the season values once at the start of a sun redraw and use them to its end.
        const seasonSnapshot = setupState.casters.readSeasonSnapshot();
        setupState.casters.applySeasonSnapshot(seasonSnapshot);
        job = {
            mode,
            sunDir,
            casterGeneration,
            seasonSnapshot,
            phase: mode === 'crowns-only' ? 'crowns-only-shadow' : 'house-shadow',
            pageIndex: 0,
            plantBatchIndex: -1, // -1 = base shadow pass not yet drawn; >= 0 = plant batch index
            shadowFit: null,
            crownSnapshot: null,
            crownHouseDone: false,
            crownPending: false,
            crownSunBytes: null,
            crownFailed: false,
            totalMs: 0,
            largestStepMs: 0,
            pageMs: new Array(totalPages).fill(0),
            shadowDraws: 0,
            shadowTriangles: 0,
            shadowPasses: 0,
        };
    }

    function beginShadowPass(targetBox, lightTexelWorld, sampleCrowns) {
        const {casters} = setupState;
        // Re-apply the snapshotted season from startJob (never re-read live uniforms mid-redraw).
        casters.applySeasonSnapshot(job.seasonSnapshot);
        const fit = fitShadowCamera(shadowCam, targetBox, casters.casterBox, job.sunDir, shadowSize);
        renderer.setRenderTarget(shadowTarget);
        if (!shadowInitialized) {
            shadowInitialized = true;
            shadowDepthOnly = stripShadowColorAttachment(renderer);
        }
        renderer.state.buffers.depth.setMask(true);
        if (shadowDepthOnly) {
            renderer.clear(false, true, false);
        } else {
            renderer.state.buffers.color.setMask(true);
            renderer.setClearColor(0, 1);
            renderer.clear(true, true, false);
        }
        const beforeCalls = renderer.info?.render?.calls ?? 0;
        const beforeTris = renderer.info?.render?.triangles ?? 0;
        renderer.autoClear = false;
        renderer.render(casters.shadowScene, shadowCam);
        job.shadowDraws += (renderer.info?.render?.calls ?? beforeCalls) - beforeCalls;
        job.shadowTriangles += (renderer.info?.render?.triangles ?? beforeTris) - beforeTris;
        job.shadowPasses++;

        const softRadiusUv = Math.max(
            1.0 / shadowSize,
            Math.min(6.0 / shadowSize, (0.5 * lightTexelWorld) / Math.max(fit.extent, 0.1)),
        );
        if (job.mode === 'full') {
            for (const mat of [surfaceRasterMat, pointRasterMat]) {
                const u = mat.uniforms;
                u.shadowMap.value = shadowTarget.depthTexture;
                u.shadowMatrix.value.copy(fit.shadowMatrix);
                u.sunDir.value.set(job.sunDir[0], job.sunDir[1], job.sunDir[2]);
                u.shadowRight.value.copy(fit.right);
                u.shadowUp.value.copy(fit.up);
                u.houseMin.value.copy(setupState.houseBox.min);
                u.houseMax.value.copy(setupState.houseBox.max);
                u.depthRange.value = fit.depthRange;
                u.shadowExtent.value = fit.extent;
                u.texelWorld.value = fit.texelWorld;
                u.softRadiusUv.value = softRadiusUv;
            }
        }
        job.shadowFit = {fit, softRadiusUv};
        job.plantBatchIndex = 0;
        job.crownHouseDone = false;
        job.crownSnapshot = null;

        const hasPlants = casters.plantShadowBatches.length > 0;
        if (sampleCrowns) {
            const snap = captureCrownSnapshot();
            job.crownSnapshot = snap;
            if (snap.crowns.length) {
                // Stage 1: sample exact occlusion from house/walls/fences before any plants draw.
                const res = crownSamplePass.startHouse(
                    renderer, orthoCam, snap.crowns, shadowTarget.depthTexture,
                    fit, job.sunDir, softRadiusUv, !hasPlants,
                );
                job.crownHouseDone = !res.lost;
                if (!hasPlants) {
                    job.crownPending = res.pending;
                    if (res.bytes) job.crownSunBytes = res.bytes;
                    else if (res.failed) job.crownFailed = true;
                }
            }
        }
        return !hasPlants; // true if shadow pass is already complete
    }

    function stepPlantShadowBatch(sampleCrowns) {
        const {casters} = setupState;
        const batch = casters.plantShadowBatches[job.plantBatchIndex++];
        if (batch) {
            renderer.setRenderTarget(shadowTarget);
            renderer.state.buffers.depth.setMask(true);
            renderer.autoClear = false;
            const beforeCalls = renderer.info?.render?.calls ?? 0;
            const beforeTris = renderer.info?.render?.triangles ?? 0;
            renderer.render(batch, shadowCam);
            job.shadowDraws += (renderer.info?.render?.calls ?? beforeCalls) - beforeCalls;
            job.shadowTriangles += (renderer.info?.render?.triangles ?? beforeTris) - beforeTris;
        }
        if (job.plantBatchIndex < casters.plantShadowBatches.length) return false;
        if (sampleCrowns && job.shadowFit) {
            const now = captureCrownSnapshot();
            if (job.crownHouseDone && sameCrownSnapshot(job.crownSnapshot, now) && now.crowns.length) {
                // Stage 2: sample exact plant-on-plant shade using each crown's OBB ray-exit,
                // combined with Stage 1 house occlusion via WebGL2 MIN blending.
                const res = crownSamplePass.startPlants(
                    renderer, orthoCam, job.crownSnapshot.crowns, shadowTarget.depthTexture,
                    job.shadowFit.fit, job.sunDir, job.shadowFit.softRadiusUv, true,
                );
                job.crownPending = res.pending;
                if (res.bytes) job.crownSunBytes = res.bytes;
                else if (res.failed) job.crownFailed = true;
            } else {
                // Crown list arrived or changed after Stage 1: drop Stage 1; crownSampleOwed() keeps it pending.
                crownSamplePass.cancel(renderer);
                job.crownPending = false;
                job.crownSunBytes = null;
                job.crownFailed = false;
            }
        }
        job.plantBatchIndex = -1;
        return true;
    }

    function clearLayer(target, layer) {
        renderer.setRenderTarget(target, layer, 0);
        renderer.state.buffers.color.setMask(true);
        renderer.setClearColor(0, 0);
        renderer.clear(true, false, false);
    }

    function rasterPage(idx, passMode, dilateNow) {
        const pageScene = setupState.pageScenes[idx];
        const isSurface = idx < pages;
        const xform = setupState.pageTransforms[idx];
        for (const mat of [surfaceRasterMat, pointRasterMat]) {
            mat.uniforms.passMode.value = passMode;
            mat.uniforms.posCenter.value.copy(xform.posCenter);
            mat.uniforms.posHalfExtent.value.copy(xform.posHalfExtent);
        }
        if (!pageScene) {
            clearLayer(cacheActive, idx);
            return;
        }
        if (isSurface && dilateNow) {
            renderer.setRenderTarget(pageScratch);
            renderer.state.buffers.color.setMask(true);
            renderer.setClearColor(0, 0);
            renderer.clear(true, false, false);
            renderer.render(pageScene, orthoCam);
            dilate2D.material.uniforms.inputTexture.value = pageScratch.texture;
            renderer.setRenderTarget(cacheActive, idx, 0);
            renderer.render(dilate2D.scene, orthoCam);
        } else {
            renderer.setRenderTarget(cacheActive, idx, 0);
            if (passMode !== 2 || setupState.pageKinds[idx] === 2) {
                renderer.state.buffers.color.setMask(true);
                renderer.setClearColor(0, 0);
                renderer.clear(true, false, false);
            }
            renderer.render(pageScene, orthoCam);
        }
    }

    function dilateMixedPage(idx) {
        dilateArray.material.uniforms.inputTexture.value = cacheActive.texture;
        dilateArray.material.uniforms.inputLayer.value = idx;
        renderer.setRenderTarget(pageScratch);
        renderer.render(dilateArray.scene, orthoCam);
        blitPass.material.uniforms.inputTexture.value = pageScratch.texture;
        renderer.setRenderTarget(cacheActive, idx, 0);
        renderer.render(blitPass.scene, orthoCam);
    }

    function finishJob() {
        const isFull = job.mode === 'full';
        if (isFull) {
            cacheReady = true;
            activeSunDir = job.sunDir;
            renderedCasterGeneration = job.casterGeneration;
            activeSeasonSnapshot = job.seasonSnapshot;
            sunEpoch += 1;
            notifiedSunRgb = current.sun.rgb;
            syncDirectUniforms();
        }
        const gl = renderer.getContext?.();
        const contextHealthy = !lost && !gl?.isContextLost?.();
        if (job.crownSunBytes && contextHealthy) {
            const now = captureCrownSnapshot();
            if (job.crownSnapshot && sameCrownSnapshot(job.crownSnapshot, now)) {
                plantsRef?.setCrownSun?.(job.crownSunBytes);
                lastWrittenCrown = {...now, sunEpoch};
                clearCrownFailure();
            }
        } else if (job.crownFailed && contextHealthy) {
            const now = captureCrownSnapshot();
            if (job.crownSnapshot && sameCrownSnapshot(job.crownSnapshot, now)) {
                if (crownFailure && crownFailure.sunEpoch === sunEpoch && sameCrownSnapshot(crownFailure, now)) {
                    crownFailure.count += 1;
                    crownFailure.retryAt = null;
                } else {
                    clearCrownRetryTimer();
                    crownFailure = {...now, sunEpoch, count: 1, retryDelayMs: 0, retryAt: null};
                }
                if (crownFailure.count >= MAX_CROWN_READBACK_TRIES) {
                    if (crownFailure.count === MAX_CROWN_READBACK_TRIES) {
                        metrics.crownReadbackFailures += 1;
                    }
                    crownFailure.retryDelayMs = crownFailure.retryDelayMs
                        ? Math.min(CROWN_RETRY_MAX_MS, crownFailure.retryDelayMs * 2)
                        : CROWN_RETRY_BASE_MS;
                    scheduleCrownRetry(crownFailure.retryDelayMs);
                }
            }
        }
        releaseTransient();
        if (!isFull) {
            job = null;
            return;
        }

        metrics.redraws += 1;
        metrics.shadowDraws = job.shadowDraws;
        metrics.shadowTriangles = job.shadowTriangles;
        metrics.shadowPasses = job.shadowPasses;
        metrics.lastRedrawMs = job.totalMs;
        metrics.largestStepMs = job.largestStepMs;
        metrics.pageMs = job.pageMs;
        job = null;
        onChange?.({type: 'swapped', swapped: true, sun: true, tiles: setupState.coveredTiles});
    }

    let progress = 0;
    function step({still = true} = {}) {
        if (disposed) return false;
        if (setupState?.error) throw setupState.error;
        if (lost) return true;
        const wantsSun = sunActiveFor(current);
        if (!wantsSun && !job) return false;
        if (!still) return !isSettled();
        if (!setupState) {
            beginSetup();
            return true;
        }
        if (!setupState.ready) return true;
        if (needsWarmup) {
            needsWarmup = false;
            warmupPromise = warmShaders(setupState.casters).finally(() => { warmupPromise = null; });
            return true;
        }
        if (warmupPromise) return true;
        if (!job && (dirtyPlantCasters || yardCardsDirty())) {
            dirtyPlantCasters = false;
            lastYardCardsVersion = readYardCardsVersion();
            plantsRef?.apply?.();
            const castersChanged = setupState.casters.refreshPlantCasters();
            if (castersChanged) {
                clearCrownFailure();
                casterGeneration += 1;
                if (setupState.casters.plantShadowBatches.length && renderer.compileAsync) {
                    warmupPromise = warmShaders(setupState.casters).finally(() => { warmupPromise = null; });
                    return true;
                }
            } else if (crownFailure && !sameCrownSnapshot(crownFailure, captureCrownSnapshot())) {
                clearCrownFailure();
            }
        }
        if (!job) {
            if (sunRedrawOwed()) startJob('full');
            else if (crownSampleOwed()) startJob('crowns-only');
            else return false;
        }

        if (job.phase === 'crown-read') {
            const now = captureCrownSnapshot();
            if (!job.crownSnapshot || !sameCrownSnapshot(job.crownSnapshot, now)) {
                crownSamplePass.cancel(renderer);
                job.crownPending = false;
                job.crownSunBytes = null;
                job.phase = 'finish';
                finishJob();
                progress++;
                return !isSettled();
            }
            const pollStart = performance.now();
            const res = crownSamplePass.poll(renderer);
            const pollMs = performance.now() - pollStart;
            if (!res.done) return true;
            progress++;
            job.totalMs += pollMs;
            if (pollMs > job.largestStepMs) job.largestStepMs = pollMs;
            job.crownPending = false;
            if (res.bytes) job.crownSunBytes = res.bytes;
            else if (res.failed) job.crownFailed = true;
            job.phase = 'finish';
            finishJob();
            return !isSettled();
        }

        progress++;
        const stepStart = performance.now();
        preserve(() => {
            if (job.phase === 'crowns-only-shadow') {
                let done;
                if (job.plantBatchIndex < 0) {
                    const targetBox = setupState.yardBox;
                    const texelM = setupState.twoPass ? YARD_LIGHT_TEXEL_M : HOUSE_LIGHT_TEXEL_M;
                    done = beginShadowPass(targetBox, texelM, true);
                } else {
                    done = stepPlantShadowBatch(true);
                }
                if (done) {
                    if (job.crownPending) {
                        crownSamplePass.flush(renderer);
                        job.phase = 'crown-read';
                    } else {
                        job.phase = 'finish';
                    }
                }
            } else if (job.phase === 'house-shadow') {
                const sampleHere = !setupState.twoPass;
                let done;
                if (job.plantBatchIndex < 0) {
                    const targetBox = setupState.twoPass ? setupState.houseBox : setupState.yardBox;
                    done = beginShadowPass(targetBox, HOUSE_LIGHT_TEXEL_M, sampleHere);
                } else {
                    done = stepPlantShadowBatch(sampleHere);
                }
                if (done) {
                    job.phase = 'house-pages';
                    job.pageIndex = 0;
                }
            } else if (job.phase === 'house-pages') {
                let done = 0;
                while (job.pageIndex < totalPages && done < pagesPerStep) {
                    const p = job.pageIndex++;
                    const kind = setupState.pageKinds[p];
                    const firstUpload = kind !== 2 && kind !== 0 && !setupState.uploadedPages[p];
                    const t0 = performance.now();
                    if (!setupState.twoPass) {
                        rasterPage(p, 0, p < pages);
                    } else if (kind === 1) {
                        rasterPage(p, 1, p < pages);
                    } else if (kind === 3) {
                        // Mixed page: raw write now; yard pass adds outside pixels before dilation.
                        rasterPage(p, 1, false);
                    } else if (kind === 0) {
                        clearLayer(cacheActive, p);
                    }
                    job.pageMs[p] += performance.now() - t0;
                    if (kind !== 2) {
                        done++;
                        if (firstUpload) {
                            setupState.uploadedPages[p] = 1;
                            // Spread initial buffer uploads to one page per step.
                            break;
                        }
                    }
                }
                if (job.pageIndex >= totalPages) {
                    if (setupState.twoPass) {
                        job.phase = 'yard-shadow';
                        job.plantBatchIndex = -1;
                    } else if (job.crownPending) {
                        crownSamplePass.flush(renderer);
                        job.phase = 'crown-read';
                    } else {
                        job.phase = 'finish';
                    }
                    job.pageIndex = 0;
                }
            } else if (job.phase === 'yard-shadow') {
                let done;
                if (job.plantBatchIndex < 0) {
                    done = beginShadowPass(setupState.yardBox, YARD_LIGHT_TEXEL_M, true);
                } else {
                    done = stepPlantShadowBatch(true);
                }
                if (done) {
                    job.phase = 'yard-pages';
                    job.pageIndex = 0;
                }
            } else if (job.phase === 'yard-pages') {
                let done = 0;
                while (job.pageIndex < totalPages && done < pagesPerStep) {
                    const p = job.pageIndex++;
                    const kind = setupState.pageKinds[p];
                    if (kind === 2 || kind === 3) {
                        const firstUpload = !setupState.uploadedPages[p];
                        const t0 = performance.now();
                        rasterPage(p, 2, kind === 2 && p < pages);
                        if (kind === 3 && p < pages) dilateMixedPage(p);
                        job.pageMs[p] += performance.now() - t0;
                        done++;
                        if (firstUpload) {
                            setupState.uploadedPages[p] = 1;
                            break;
                        }
                    }
                }
                if (job.pageIndex >= totalPages) {
                    if (job.crownPending) {
                        crownSamplePass.flush(renderer);
                        job.phase = 'crown-read';
                    } else {
                        job.phase = 'finish';
                    }
                }
            }
        });
        const stepMs = performance.now() - stepStart;
        job.totalMs += stepMs;
        if (stepMs > job.largestStepMs) job.largestStepMs = stepMs;

        if (job.phase === 'finish') {
            finishJob();
            return !isSettled();
        }
        return true;
    }

    function update(next) {
        if (disposed) return {sunMoved: false, colorChanged: false};
        const colorChanged = rgbChanged(current.sun.rgb, next.sun.rgb);
        const wantsSun = sunActiveFor(next);
        const referenceDir = (job && job.mode === 'full') ? job.sunDir : activeSunDir;
        const sunMoved = wantsSun && (!referenceDir || sunMovedBeyondThreshold(next.sun.direction, referenceDir));

        current = next;
        syncDirectUniforms();
        if (!wantsSun || sunMoved) clearCrownFailure();

        const pendingRedraw = wantsSun && (sunRedrawOwed() || dirtyPlantCasters || yardCardsDirty());
        if (cacheReady && !(job && job.mode === 'full') && !pendingRedraw && rgbChanged(notifiedSunRgb, next.sun.rgb)) {
            notifiedSunRgb = next.sun.rgb;
            onChange?.({type: 'color', colorChanged: true, tiles: setupState?.coveredTiles});
        }
        return {sunMoved, colorChanged};
    }

    function direct({renderer: sumRenderer, slots}) {
        metrics.directCalls++;
        if (disposed || (job && job.mode !== 'crowns-only') || !cacheReady || !cacheActive || !slots?.length) return;
        if (rgbZero(current.sun.rgb)) return;

        const data = directPass.data.array;
        const uniforms = directPass.material.uniforms;
        uniforms.cacheTexture.value = cacheActive.texture;
        for (let start = 0; start < slots.length;) {
            const layer = slots[start].page;
            let end = start;
            while (end < slots.length && slots[end].page === layer) {
                const {x, y, slotX, slotY} = slots[end];
                const at = (end++ - start) * 4;
                data[at] = x;
                data[at + 1] = y;
                data[at + 2] = slotX;
                data[at + 3] = slotY;
            }
            directPass.update(end - start);
            uniforms.inputLayer.value = layer;
            sumRenderer.render(directPass.scene, orthoCam);
            metrics.directDraws++;
            start = end;
        }
    }

    Object.defineProperty(direct, 'busy', {get: () => Boolean(job && job.mode !== 'crowns-only')});

    function contextLost(event) {
        event.preventDefault();
        lost = true;
        job = null;
        activeSunDir = null;
        activeSeasonSnapshot = null;
        cacheReady = false;
        renderedCasterGeneration = -1;
        lastWrittenCrown = null;
        clearCrownFailure();
        needsWarmup = true;
        if (setupState?.uploadedPages) setupState.uploadedPages.fill(0);
        if (cacheActive) { cacheActive.dispose(); cacheActive = null; }
        crownSamplePass.onContextLost();
        releaseTransient();
    }

    function contextRestored() {
        lost = false;
        clearCrownFailure();
        onChange?.({type: 'restored'});
    }

    renderer.domElement?.addEventListener?.('webglcontextlost', contextLost);
    renderer.domElement?.addEventListener?.('webglcontextrestored', contextRestored);

    return {
        direct,
        update,
        step,
        setPlants(next) {
            plantsRef = next || null;
            const now = captureCrownSnapshot();
            if (crownFailure && !sameCrownSnapshot(crownFailure, now)) {
                clearCrownFailure();
            }
            if (job && job.crownSnapshot && !sameCrownSnapshot(job.crownSnapshot, now)) {
                crownSamplePass.cancel(renderer);
                job.crownPending = false;
                job.crownSunBytes = null;
                job.crownFailed = false;
                if (job.mode === 'crowns-only') {
                    releaseTransient();
                    job = null;
                }
            }
            if (!now.crowns.length && job?.mode === 'crowns-only') {
                crownSamplePass.cancel(renderer);
                releaseTransient();
                job = null;
            }
        },
        refreshPlants() {
            if (disposed) return;
            dirtyPlantCasters = true;
            if (job?.mode === 'crowns-only') {
                crownSamplePass.cancel(renderer);
                releaseTransient();
                job = null;
            }
        },
        get busy() { return direct.busy; },
        get progress() { return progress; },
        get ready() {
            if (disposed || lost) return false;
            return sunActiveFor(current) ? cacheReady : true;
        },
        get settled() {
            return isSettled();
        },
        get tiles() { return setupState?.coveredTiles ?? new Uint32Array(0); },
        get current() { return current; },
        stats() {
            const cacheBytes = page * page * totalPages;
            const shadowBytes = shadowSize * shadowSize * (shadowDepthOnly ? 4 : 5);
            const scratchBytes = pages > 0 ? page * page : 0;
            const receiverBuffers = setupState?.receiverBytes ?? 0;
            const instanceBuffers = directPass.byteLength;
            const cacheActiveBytes = cacheActive ? cacheBytes : 0;
            const shadowMapBytes = shadowTarget ? shadowBytes : 0;
            const pageScratchBytes = pageScratch ? scratchBytes : 0;
            const plantCasters = setupState?.casters?.plantStats ?? {
                draws: 0, triangles: 0, uniqueGeometries: 0, uniqueVertices: 0,
                uniqueTriangles: 0, bytes: 0, batches: 0,
            };
            return {
                ...metrics,
                crownReadbackFailed: crownReadbackFailed(captureCrownSnapshot()),
                activeSunDir: activeSunDir?.slice() ?? null,
                pageMs: [...metrics.pageMs],
                pages: {surface: pages, vertex: vertexPages},
                coveredTiles: setupState?.coveredTiles?.length ?? 0,
                points: setupState?.vertex?.totalPoints ?? 0,
                conservativePoints: setupState?.surface?.totalConservativePoints ?? 0,
                receiverTriangles: setupState?.surface?.totalTriangles ?? 0,
                casters: setupState?.casters?.casterCount ?? 0,
                plantCasters,
                twoPass: Boolean(setupState?.twoPass),
                shadowDepthOnly,
                graphicsBytes: {
                    cacheActive: cacheActiveBytes,
                    shadowMap: shadowMapBytes,
                    pageScratch: pageScratchBytes,
                    receiverBuffers,
                    instanceBuffers,
                    plantCasterBuffers: plantCasters.bytes,
                    totalSteady: cacheBytes + receiverBuffers + instanceBuffers + plantCasters.bytes,
                    totalPeak: cacheBytes + shadowBytes + scratchBytes + receiverBuffers + instanceBuffers + plantCasters.bytes,
                },
            };
        },
        dispose() {
            if (disposed) return;
            disposed = true;
            clearCrownFailure();
            job = null;
            cacheReady = false;
            renderer.domElement?.removeEventListener?.('webglcontextlost', contextLost);
            renderer.domElement?.removeEventListener?.('webglcontextrestored', contextRestored);
            if (cacheActive) { cacheActive.dispose(); cacheActive = null; }
            releaseTransient();
            if (setupState?.ready) {
                setupState.casters.dispose();
                for (const g of [
                    ...setupState.surface.geometries,
                    ...setupState.surface.pointGeometries,
                    ...setupState.vertex.geometries.flat(),
                ]) g?.dispose();
            }
            setupState = null;
            directPass.dispose();
            surfaceRasterMat.dispose();
            pointRasterMat.dispose();
            dilate2D.dispose();
            dilateArray.dispose();
            blitPass.dispose();
            crownSamplePass.dispose(renderer);
        },
    };
}
