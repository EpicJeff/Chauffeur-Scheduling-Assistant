import * as THREE from 'three';
import {WebGLArrayRenderTarget} from '../../vendor/three-r187/three.core.js';
import {placedCopies} from '../bake/model_occluders.js';
import {bakeAuthoredMaterial} from '../bake/source.js';
import {SOURCE_LAYER} from '../fixture_models.js';
import {sampleRadiance, sampleSkyIrradiance} from '../sky/atmosphere.js';
import {environmentBindings} from '../sky/stage_haze.js';
import {TILE} from './format.js';
import {applyPoints, hasChartAttributes, chartPage, movingReason, pieceId, pointOwner} from './model_points.js';
import {viewingWallKind} from './receiver_planes.js';
import {transientBakeNode, isViewingWallTop} from './scene_membership.js';
import {BATCH_TILES} from './sum_gpu.js';
import {STAGE_WIDTH as SIDE} from './tile_worker.js';

export const DEFAULT_SHARE = 0.65;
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

    const fillTop = [0, 1, 2].map(i => hemiTop[i] + envTop[i]);
    const fillBottom = [0, 1, 2].map(i => hemiBottom[i] + envBottom[i]);
    const fillSide = [0, 1, 2].map(i => 0.5 * (hemiTop[i] + hemiBottom[i]) + envSide[i]);
    const fillHorizon = [0, 1, 2].map(i => fillSide[i] - 0.5 * (fillTop[i] + fillBottom[i]));

    const skyRgb = fillTop.map(c => c * SCALE_FACTORS.sky * (1 - s));
    const result = {
        isDaylightLook: true,
        share: s,
        sunDirection: dir,
        sky: skyRgb,
        bounce: {direction: dir, rgb: bounceRgb},
        sun: {direction: dir, rgb: directSunRgb},
        fill: {
            top: fillTop,
            bottom: fillBottom,
            side: fillSide,
            horizon: fillHorizon,
            share: s,
            scaledTop: fillTop.map(c => c * s),
            scaledBottom: fillBottom.map(c => c * s),
            scaledHorizon: fillHorizon.map(c => c * s),
        },
        apply(sum, daylight) {
            sum?.setSky(skyRgb);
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
#ifdef USE_INSTANCING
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
        #ifdef USE_INSTANCING
            vSeasonLeaf.y = plantSeason.x;
            #ifdef PLANT_CARD_INSTANCING
                vSeasonLeaf.x = mix(plantSeason.y, plantSeason.z, seasonLeaf.x);
            #endif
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
#ifdef USE_CARD_ATLAS
uniform float seasonCardAtlas;
#endif
uniform float alphaTest;
out vec4 outColor;
void main() {
    #if defined(USE_MAP) || defined(USE_ALPHAMAP) || defined(USE_SEASON_LEAF)
        float alpha = 1.0;
        bool cardBare = false;
        #ifdef USE_CARD_ATLAS
            #ifdef USE_SEASON_LEAF
                cardBare = seasonCardAtlas > 1.0 && vSeasonLeaf.x >= seasonFoliage.x;
            #endif
        #endif
        #ifdef USE_SEASON_LEAF
            #ifdef USE_CARD_ATLAS
                if (seasonCardAtlas < 2.0 && vSeasonLeaf.x >= seasonFoliage.x) discard;
            #else
                if (vSeasonLeaf.x >= seasonFoliage.x) discard;
            #endif
        #endif
        #ifdef USE_MAP
            vec2 sampleUv = vUv;
            #ifdef USE_CARD_ATLAS
                if (seasonCardAtlas > 0.0) {
                    sampleUv.x = clamp(sampleUv.x * 0.5, 0.002, 0.498) + (cardBare ? 0.5 : 0.0);
                }
            #endif
            alpha *= texture(map, sampleUv).a;
        #endif
        #ifdef USE_ALPHAMAP
            alpha *= texture(alphaMap, vUv).g;
        #endif
        float threshold = cardBare ? 0.2 : alphaTest;
        if (alpha < threshold) discard;
    #endif
    outColor = vec4(0.0);
}
`;

const RASTER_VERTEX = `
precision highp float;
in vec3 position;
in vec3 normal;
in vec2 uv;
out vec3 vWorldPos;
out vec3 vWorldNormal;
void main() {
    vWorldPos = position;
    vWorldNormal = normal;
    gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0);
    #ifdef POINT_MODE
        gl_PointSize = 1.0;
    #endif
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
out vec4 outRG;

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

void main() {
    if (passMode == 1 || passMode == 2) {
        bool inHouse = all(greaterThanEqual(vWorldPos, houseMin))
            && all(lessThanEqual(vWorldPos, houseMax));
        if (passMode == 1 && !inHouse) discard;
        if (passMode == 2 && inHouse) discard;
    }
    vec3 n = normalize(vWorldNormal);
    // Byte 0 is reserved for uncovered texels; bytes 1..255 map normal.y in [-1, 1]
    // with byte 128 landing exactly at 0.5 (vertical wall, normal.y = 0).
    float t = clamp(n.y * 0.5 + 0.5, 0.0, 1.0);
    float gEncoded = (1.0 + t * 254.0) / 255.0;
    if (passMode == 3) {
        outRG = vec4(0.0, gEncoded, 0.0, 1.0);
        return;
    }
    float ndotl = dot(n, sunDir);
    if (ndotl <= 0.001) {
        outRG = vec4(0.0, gEncoded, 0.0, 1.0);
        return;
    }
    float sinTheta = sqrt(max(0.0, 1.0 - ndotl * ndotl));
    float slope = min(sinTheta / max(ndotl, 0.05), 3.0);
    vec3 biasedPos = vWorldPos + n * (texelWorld * (0.75 + 1.25 * sinTheta));
    vec4 clip = shadowMatrix * vec4(biasedPos, 1.0);
    vec3 proj = clip.xyz / clip.w * 0.5 + 0.5;
    if (proj.x < 0.0 || proj.x > 1.0 || proj.y < 0.0 || proj.y > 1.0 || proj.z > 1.0) {
        outRG = vec4(ndotl, gEncoded, 0.0, 1.0);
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
    outRG = vec4(clamp(ndotl * lit, 0.0, 1.0), gEncoded, 0.0, 1.0);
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
out vec4 outRG;

vec2 sampleAt(ivec2 p) {
    ivec2 c = clamp(p, ivec2(0), ivec2(pageSize - 1));
    #ifdef FROM_ARRAY
        return texelFetch(inputTexture, ivec3(c, inputLayer), 0).rg;
    #else
        return texelFetch(inputTexture, c, 0).rg;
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
    vec2 center = sampleAt(p);
    if (center.g > 0.0) {
        outRG = vec4(center, 0.0, 1.0);
        return;
    }
    vec2 acc = vec2(0.0);
    float count = 0.0;
    for (int i = 0; i < 4; i++) {
        vec2 s = sampleAt(p + RING1[i]);
        if (s.g > 0.0) { acc += s; count += 1.0; }
    }
    if (count > 0.0) { outRG = vec4(acc / count, 0.0, 1.0); return; }
    for (int i = 0; i < 4; i++) {
        vec2 s = sampleAt(p + RING2[i]);
        if (s.g > 0.0) { acc += s; count += 1.0; }
    }
    if (count > 0.0) { outRG = vec4(acc / count, 0.0, 1.0); return; }
    for (int i = 0; i < 4; i++) {
        vec2 s = sampleAt(p + RING3[i]);
        if (s.g > 0.0) { acc += s; count += 1.0; }
    }
    if (count > 0.0) { outRG = vec4(acc / count, 0.0, 1.0); return; }
    for (int i = 0; i < 8; i++) {
        vec2 s = sampleAt(p + RING4[i]);
        if (s.g > 0.0) { acc += s; count += 1.0; }
    }
    if (count > 0.0) { outRG = vec4(acc / count, 0.0, 1.0); return; }
    outRG = vec4(0.0);
}
`;

const BLIT_FRAGMENT = `
precision highp float;
precision highp int;
uniform highp sampler2D inputTexture;
out vec4 outRG;
void main() {
    vec2 s = texelFetch(inputTexture, ivec2(gl_FragCoord.xy), 0).rg;
    outRG = vec4(s, 0.0, 1.0);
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
uniform vec3 fillBottom;
uniform vec3 fillTop;
uniform vec3 fillHorizon;
flat in ivec2 source;
flat in ivec2 origin;
out vec4 color;
void main() {
    ivec2 at = ivec2(gl_FragCoord.xy) - origin;
    vec2 cached = texelFetch(cacheTexture, ivec3(source + at, inputLayer), 0).rg;
    vec3 light = sunRgb * cached.r;
    if (cached.g > 0.0) {
        float t = clamp((cached.g * 255.0 - 1.0) / 254.0, 0.0, 1.0);
        light += mix(fillBottom, fillTop, t) + fillHorizon * (4.0 * t * (1.0 - t));
    }
    color = vec4(light, 0.0);
}
`;

function preserveRenderer(renderer) {
    const viewport = new THREE.Vector4(), scissor = new THREE.Vector4();
    const activeViewport = new THREE.Vector4(), activeScissor = new THREE.Vector4();
    const targetViewport = new THREE.Vector4(), targetScissor = new THREE.Vector4();
    const color = new THREE.Color();
    return work => {
        const gl = renderer.getContext();
        const target = renderer.getRenderTarget();
        const layer = renderer.getActiveCubeFace(), level = renderer.getActiveMipmapLevel();
        const autoClear = renderer.autoClear, autoReset = renderer.info.autoReset;
        const localClipping = renderer.localClippingEnabled;
        const shadowEnabled = renderer.shadowMap ? renderer.shadowMap.enabled : false;
        const scissorTest = renderer.getScissorTest();
        const activeScissorTest = gl.isEnabled(gl.SCISSOR_TEST);
        const savedInfo = renderer.info?.render ? {...renderer.info.render} : null;
        renderer.getViewport(viewport);
        renderer.getCurrentViewport(activeViewport);
        renderer.getScissor(scissor);
        activeScissor.fromArray(gl.getParameter(gl.SCISSOR_BOX));
        renderer.getClearColor(color);
        const alpha = renderer.getClearAlpha();
        try {
            renderer.autoClear = false;
            renderer.info.autoReset = false;
            renderer.localClippingEnabled = false;
            if (renderer.shadowMap) renderer.shadowMap.enabled = false;
            return work();
        } finally {
            renderer.autoClear = autoClear;
            renderer.info.autoReset = autoReset;
            renderer.localClippingEnabled = localClipping;
            if (renderer.shadowMap) renderer.shadowMap.enabled = shadowEnabled;
            if (savedInfo && renderer.info?.render) Object.assign(renderer.info.render, savedInfo);
            renderer.setClearColor(color, alpha);
            if (target) {
                renderer.setViewport(viewport);
                renderer.setScissor(scissor);
                renderer.setScissorTest(scissorTest);
                const targetScissorTest = target.scissorTest;
                targetViewport.copy(target.viewport);
                targetScissor.copy(target.scissor);
                target.viewport.copy(activeViewport);
                target.scissor.copy(activeScissor);
                target.scissorTest = activeScissorTest;
                try { renderer.setRenderTarget(target, layer, level); }
                finally {
                    target.viewport.copy(targetViewport);
                    target.scissor.copy(targetScissor);
                    target.scissorTest = targetScissorTest;
                }
            } else {
                renderer.setRenderTarget(null, layer, level);
                renderer.setViewport(viewport);
                renderer.setScissor(scissor);
                renderer.setScissorTest(scissorTest);
                renderer.state.viewport(activeViewport);
                renderer.state.scissor(activeScissor);
                renderer.state.setScissorTest(activeScissorTest);
            }
        }
    };
}

function makeCacheArray(page, depth) {
    return new WebGLArrayRenderTarget(page, page, Math.max(1, depth), {
        format: THREE.RGFormat,
        type: THREE.UnsignedByteType,
        internalFormat: 'RG8',
        minFilter: THREE.NearestFilter,
        magFilter: THREE.NearestFilter,
        depthBuffer: false,
        generateMipmaps: false,
    });
}

function makePageScratch(page) {
    return new THREE.WebGLRenderTarget(page, page, {
        format: THREE.RGFormat,
        type: THREE.UnsignedByteType,
        internalFormat: 'RG8',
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

function buildShadowCasters(scene, plan) {
    const {castsById, robots} = planShadowRules(plan);
    const shadowScene = new THREE.Scene();
    const houseBox = new THREE.Box3();
    const casterBox = new THREE.Box3();
    const ownedMaterials = [];
    const alphaMaterials = new Map();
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

    function getAlphaMaterial(source, geometry, instanced) {
        const d = source.userData || {};
        const hasSeasonLeaf = Boolean(d.seasonFoliage && geometry.attributes.seasonLeaf);
        const cardAtlas = d.seasonCardAtlas ?? 0;
        const plantCardInstancing = Boolean(instanced && geometry.attributes.plantSeason && source.defines?.PLANT_CARD_INSTANCING);
        const key = `${source.map?.id ?? 0}:${source.alphaMap?.id ?? 0}:${source.alphaTest}:${source.side}:${hasSeasonLeaf}:${cardAtlas}:${instanced}:${plantCardInstancing}`;
        if (alphaMaterials.has(key)) return alphaMaterials.get(key);
        const defines = {};
        const uniforms = {alphaTest: {value: source.alphaTest > 0 ? source.alphaTest : 0.5}};
        if (instanced) defines.USE_INSTANCING = 1;
        if (source.map) { defines.USE_MAP = 1; defines.USE_UV = 1; uniforms.map = {value: source.map}; }
        if (source.alphaMap) { defines.USE_ALPHAMAP = 1; defines.USE_UV = 1; uniforms.alphaMap = {value: source.alphaMap}; }
        if (hasSeasonLeaf) {
            defines.USE_SEASON_LEAF = 1;
            let liveFoliage = null;
            for (const [, binding] of environmentBindings(source).bindings) {
                if (binding.uniforms?.seasonFoliage) { liveFoliage = binding.uniforms.seasonFoliage; break; }
            }
            uniforms.seasonFoliage = liveFoliage || {value: new THREE.Vector3(1, 0, 0)};
            if (plantCardInstancing) defines.PLANT_CARD_INSTANCING = 1;
        }
        if (cardAtlas > 0) {
            defines.USE_CARD_ATLAS = 1;
            uniforms.seasonCardAtlas = {value: cardAtlas};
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
        alphaMaterials.set(key, material);
        ownedMaterials.push(material);
        return material;
    }

    const tmpBox = new THREE.Box3(), tmpMat = new THREE.Matrix4(), instMat = new THREE.Matrix4();
    let casterCount = 0;

    function addWorldBox(node, geometry, inBuilding) {
        if (!geometry.boundingBox) geometry.computeBoundingBox();
        if (!geometry.boundingBox || geometry.boundingBox.isEmpty()) return;
        if (node.isInstancedMesh) {
            for (let i = 0; i < node.count; i++) {
                node.getMatrixAt(i, instMat);
                tmpMat.multiplyMatrices(node.matrixWorld, instMat);
                tmpBox.copy(geometry.boundingBox).applyMatrix4(tmpMat);
                casterBox.union(tmpBox);
                if (inBuilding) houseBox.union(tmpBox);
            }
        } else {
            tmpBox.copy(geometry.boundingBox).applyMatrix4(node.matrixWorld);
            casterBox.union(tmpBox);
            if (inBuilding) houseBox.union(tmpBox);
        }
    }

    function visit(node, owner = null) {
        if (isNonCasterSubtree(node)) return;
        const own = pointOwner(node);
        owner = own || owner;
        if (owner && robots.has(owner)) return;
        if (movingReason(node)) return;
        if (node.isLOD) {
            // Choose one static level: mid/full for models, full meshes for plants.
            const mid = node.levels[1]?.object;
            const isModelMid = mid && mid.userData?.modelMaterialKey?.[1] && mid.userData.modelMaterialKey[1] !== 'lod2.glb';
            const level = isModelMid ? mid : node.levels[0]?.object;
            if (level) visit(level, owner);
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
                const info = casterMaterialInfo(sourceMat);
                if (info) {
                    const instanced = Boolean(node.isInstancedMesh);
                    const depthMat = info.alphaTested
                        ? getAlphaMaterial(info.mat, geometry, instanced)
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
                    casterCount++;
                    addWorldBox(node, geometry, isBuildingNode(node));
                }
            }
        }
        for (const child of node.children) visit(child, owner);
    }

    scene.updateWorldMatrix(true, true);
    visit(scene);
    return {
        shadowScene,
        houseBox,
        casterBox,
        casterCount,
        dispose() {
            for (const m of ownedMaterials) m.dispose();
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

function buildSurfacePages(scene, manifest) {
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
            || d.ghost || d.pendingImport || d.mobileRobot || d.twinMower
            || node.material?.userData?.bakedFrame) return;
        const geometry = node.geometry;
        if (node.isMesh && hasChartAttributes(geometry)
            && !node.layers.isEnabled(PICK_LAYER) && !node.layers.isEnabled(SOURCE_LAYER)) {
            const mat = bakeAuthoredMaterial(scene, node) || node.material;
            if (mat && !Array.isArray(mat) && !isViewingWallTop(mat)) {
                const posAttr = geometry.attributes.position;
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
                    const uvArea = (u1 - u0) * (v2 - v0) - (u2 - u0) * (v1 - v0);

                    p0.fromBufferAttribute(posAttr, i0);
                    p1.fromBufferAttribute(posAttr, i1);
                    p2.fromBufferAttribute(posAttr, i2);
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
                    markTileRange(
                        coveredTiles, pageIndex,
                        Math.min(u0, u1, u2), Math.min(v0, v1, v2),
                        Math.max(u0, u1, u2), Math.max(v0, v1, v2),
                        page,
                    );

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
    let bufferBytes = 0;
    for (let p = 0; p < pages; p++) {
        const list = buckets[p];
        if (!list.length) { geometries.push(null); continue; }
        // Painter's order: lower priority drawn first; within a tier, larger UV area
        // drawn last so broad host charts overwrite small clamped proxy slivers.
        list.sort((a, b) => a.tier - b.tier || a.absArea - b.absArea);
        const verts = list.length * 3;
        const positions = new Float32Array(verts * 3);
        const normals = new Float32Array(verts * 3);
        const uvs = new Float32Array(verts * 2);
        for (let t = 0; t < list.length; t++) {
            const d = list[t].data;
            for (let k = 0; k < 3; k++) {
                const v = t * 3 + k, s = k * 8;
                positions[v * 3] = d[s]; positions[v * 3 + 1] = d[s + 1]; positions[v * 3 + 2] = d[s + 2];
                normals[v * 3] = d[s + 3]; normals[v * 3 + 1] = d[s + 4]; normals[v * 3 + 2] = d[s + 5];
                uvs[v * 2] = d[s + 6]; uvs[v * 2 + 1] = d[s + 7];
            }
        }
        const geo = new THREE.BufferGeometry();
        geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
        geo.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
        geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
        bufferBytes += positions.byteLength + normals.byteLength + uvs.byteLength;
        geometries.push(geo);
    }
    return {geometries, pageBoxes, receiverBox, coveredTiles, bufferBytes};
}

async function buildVertexPages(scene, plan, points, manifest, receiverBox, coveredTiles) {
    const {page, pages, vertexPages = 0} = manifest;
    const pageBoxes = Array.from({length: vertexPages}, () => new THREE.Box3());
    if (!vertexPages || !points || !manifest.models?.length) {
        return {geometries: new Array(vertexPages).fill(null), pageBoxes, bufferBytes: 0, totalPoints: 0};
    }
    const bound = await applyPoints(scene, plan || {}, points, manifest.models, {
        attributes: () => ['position', 'normal'],
    });
    const pageArea = page * page;
    const across = page / TILE;
    const tilesPerPage = across * across;
    const pointMap = new Map();
    const p0 = new THREE.Vector3(), p1 = new THREE.Vector3(), p2 = new THREE.Vector3();
    const n0 = new THREE.Vector3(), n1 = new THREE.Vector3(), n2 = new THREE.Vector3();
    const e1 = new THREE.Vector3(), e2 = new THREE.Vector3(), faceN = new THREE.Vector3();
    const normalMatrix = new THREE.Matrix3();

    for (const copy of bound.lit) {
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
                    pointMap.set(id, {area, px: wp.x, py: wp.y, pz: wp.z, nx: wn.x, ny: wn.y, nz: wn.z});
                }
            }
        }
    }

    const buckets = Array.from({length: vertexPages}, () => []);
    const ptVec = new THREE.Vector3();
    for (const [id, entry] of pointMap) {
        const vp = Math.floor(id / pageArea);
        if (vp < 0 || vp >= vertexPages) continue;
        const within = id % pageArea;
        const x = within % page, y = Math.floor(within / page);
        buckets[vp].push({x, y, ...entry});
        ptVec.set(entry.px, entry.py, entry.pz);
        pageBoxes[vp].expandByPoint(ptVec);
        receiverBox.expandByPoint(ptVec);
        const tile = (pages + vp) * tilesPerPage + Math.floor(y / TILE) * across + Math.floor(x / TILE);
        coveredTiles.add(tile);
    }

    const geometries = [];
    let bufferBytes = 0;
    for (let vp = 0; vp < vertexPages; vp++) {
        const list = buckets[vp];
        if (!list.length) { geometries.push(null); continue; }
        const positions = new Float32Array(list.length * 3);
        const normals = new Float32Array(list.length * 3);
        const uvs = new Float32Array(list.length * 2);
        for (let i = 0; i < list.length; i++) {
            const p = list[i];
            positions[i * 3] = p.px; positions[i * 3 + 1] = p.py; positions[i * 3 + 2] = p.pz;
            normals[i * 3] = p.nx; normals[i * 3 + 1] = p.ny; normals[i * 3 + 2] = p.nz;
            uvs[i * 2] = (p.x + 0.5) / page; uvs[i * 2 + 1] = (p.y + 0.5) / page;
        }
        const geo = new THREE.BufferGeometry();
        geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
        geo.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
        geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
        bufferBytes += positions.byteLength + normals.byteLength + uvs.byteLength;
        geometries.push(geo);
    }
    return {geometries, pageBoxes, bufferBytes, totalPoints: pointMap.size};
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
            fillBottom: {value: new THREE.Vector3()},
            fillTop: {value: new THREE.Vector3()},
            fillHorizon: {value: new THREE.Vector3()},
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
            passMode: {value: 0},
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

export function createDaylight({
    renderer,
    scene,
    plan = {},
    manifest,
    points = null,
    share = DEFAULT_SHARE,
    shadowSize = DEFAULT_SHADOW_SIZE,
    pagesPerStep = 1,
    sunThreshold = DEFAULT_SUN_THRESHOLD,
    onChange = null,
} = {}) {
    if (!renderer || !scene || !manifest) {
        throw new Error('createDaylight requires renderer, scene, and manifest.');
    }
    const {page, pages, vertexPages = 0} = manifest;
    const totalPages = pages + vertexPages;
    const moveCosine = Math.cos(Math.max(0, sunThreshold));
    const preserve = preserveRenderer(renderer);
    const orthoCam = new THREE.Camera();
    const shadowCam = new THREE.OrthographicCamera(-10, 10, 10, -10, 1, 100);

    const directPass = makeDirectPass(null);
    const surfaceRasterMat = makeRasterMaterial(false);
    const pointRasterMat = makeRasterMaterial(true);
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
    let cacheActive = null, cachePending = null, shadowTarget = null, pageScratch = null;
    let activeSunDir = null;
    let setupState = null; // null | {ready, promise, error, casters, surface, vertex, houseBox, yardBox, twoPass, pageKinds, coveredTiles}
    let job = null;        // null | {sunDir, normalOnly, phase, pageIndex, startedAt, totalMs, largestStepMs, pageMs, shadowDraws, shadowTriangles, shadowPasses}
    let dirtySun = true;
    let disposed = false, lost = false;

    const metrics = {
        redraws: 0,
        directCalls: 0,
        directDraws: 0,
        shadowDraws: 0,
        shadowTriangles: 0,
        shadowPasses: 0,
        lastRedrawMs: 0,
        largestStepMs: 0,
        pageMs: [],
    };

    function syncDirectUniforms() {
        const u = directPass.material.uniforms;
        u.sunRgb.value.set(current.sun.rgb[0], current.sun.rgb[1], current.sun.rgb[2]);
        u.fillBottom.value.set(current.fill.scaledBottom[0], current.fill.scaledBottom[1], current.fill.scaledBottom[2]);
        u.fillTop.value.set(current.fill.scaledTop[0], current.fill.scaledTop[1], current.fill.scaledTop[2]);
        u.fillHorizon.value.set(current.fill.scaledHorizon[0], current.fill.scaledHorizon[1], current.fill.scaledHorizon[2]);
        u.cacheTexture.value = cacheActive?.texture ?? null;
    }
    syncDirectUniforms();

    function releaseTransient() {
        if (shadowTarget) {
            shadowTarget.depthTexture?.dispose();
            shadowTarget.dispose();
            shadowTarget = null;
        }
        if (pageScratch) {
            pageScratch.dispose();
            pageScratch = null;
        }
        if (cachePending) {
            cachePending.dispose();
            cachePending = null;
        }
    }

    function beginSetup() {
        const state = {ready: false, error: null, promise: null};
        setupState = state;
        state.promise = (async () => {
            const casters = buildShadowCasters(scene, plan);
            const surface = buildSurfacePages(scene, manifest);
            const vertex = await buildVertexPages(scene, plan, points, manifest, surface.receiverBox, surface.coveredTiles);
            if (disposed || setupState !== state) {
                casters.dispose();
                for (const g of [...surface.geometries, ...vertex.geometries]) g?.dispose();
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
            const allGeos = [...surface.geometries, ...vertex.geometries];
            const pageKinds = allBoxes.map((box, idx) => {
                if (!allGeos[idx] || box.isEmpty()) return 0;
                if (!twoPass) return 1;
                const intersectsHouse = box.intersectsBox(houseBox);
                const fullyInside = houseBox.containsBox(box);
                if (fullyInside) return 1;
                return intersectsHouse ? 3 : 2;
            });

            // Wrap each page's static geometry in a tiny reusable Scene for single-draw rasterization.
            const pageScenes = allGeos.map((geo, idx) => {
                if (!geo) return null;
                const s = new THREE.Scene();
                const obj = idx < pages ? new THREE.Mesh(geo, surfaceRasterMat) : new THREE.Points(geo, pointRasterMat);
                obj.frustumCulled = false;
                s.add(obj);
                return s;
            });

            Object.assign(state, {
                ready: true,
                casters,
                surface,
                vertex,
                pageScenes,
                pageKinds,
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
        return a[0] * b[0] + a[1] * b[1] + a[2] * b[2] < moveCosine;
    }

    function startJob() {
        const normalOnly = !current.sun.direction || current.sun.direction[1] <= 0 || rgbZero(current.sun.rgb);
        const sunDir = normalOnly ? null : [...current.sun.direction];
        dirtySun = false;
        cachePending ??= makeCacheArray(page, totalPages);
        if (!normalOnly) shadowTarget ??= makeShadowTarget(shadowSize);
        if (pages > 0) pageScratch ??= makePageScratch(page);
        job = {
            sunDir,
            normalOnly,
            phase: normalOnly ? 'normal' : 'house-shadow',
            pageIndex: 0,
            totalMs: 0,
            largestStepMs: 0,
            pageMs: new Array(totalPages).fill(0),
            shadowDraws: 0,
            shadowTriangles: 0,
            shadowPasses: 0,
        };
    }

    function renderShadowPass(targetBox, lightTexelWorld) {
        const {casters} = setupState;
        const fit = fitShadowCamera(shadowCam, targetBox, casters.casterBox, job.sunDir, shadowSize);
        renderer.setRenderTarget(shadowTarget);
        renderer.state.buffers.color.setMask(true);
        renderer.state.buffers.depth.setMask(true);
        renderer.setClearColor(0, 1);
        renderer.clear(true, true, false);
        const beforeCalls = renderer.info?.render?.calls ?? 0;
        const beforeTris = renderer.info?.render?.triangles ?? 0;
        renderer.render(casters.shadowScene, shadowCam);
        job.shadowDraws += (renderer.info?.render?.calls ?? beforeCalls) - beforeCalls;
        job.shadowTriangles += (renderer.info?.render?.triangles ?? beforeTris) - beforeTris;
        job.shadowPasses++;

        const softRadiusUv = Math.max(
            1.0 / shadowSize,
            Math.min(6.0 / shadowSize, (0.5 * lightTexelWorld) / Math.max(fit.extent, 0.1)),
        );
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

    function clearLayer(target, layer) {
        renderer.setRenderTarget(target, layer, 0);
        renderer.state.buffers.color.setMask(true);
        renderer.setClearColor(0, 0);
        renderer.clear(true, false, false);
    }

    function rasterPage(idx, passMode, dilateNow) {
        const pageScene = setupState.pageScenes[idx];
        const isSurface = idx < pages;
        const mat = isSurface ? surfaceRasterMat : pointRasterMat;
        mat.uniforms.passMode.value = passMode;
        if (!pageScene) {
            clearLayer(cachePending, idx);
            return;
        }
        if (isSurface && dilateNow) {
            renderer.setRenderTarget(pageScratch);
            renderer.state.buffers.color.setMask(true);
            renderer.setClearColor(0, 0);
            renderer.clear(true, false, false);
            renderer.render(pageScene, orthoCam);
            dilate2D.material.uniforms.inputTexture.value = pageScratch.texture;
            renderer.setRenderTarget(cachePending, idx, 0);
            renderer.render(dilate2D.scene, orthoCam);
        } else {
            renderer.setRenderTarget(cachePending, idx, 0);
            if (passMode !== 2 || setupState.pageKinds[idx] === 2) {
                renderer.state.buffers.color.setMask(true);
                renderer.setClearColor(0, 0);
                renderer.clear(true, false, false);
            }
            renderer.render(pageScene, orthoCam);
        }
    }

    function dilateMixedPage(idx) {
        dilateArray.material.uniforms.inputTexture.value = cachePending.texture;
        dilateArray.material.uniforms.inputLayer.value = idx;
        renderer.setRenderTarget(pageScratch);
        renderer.render(dilateArray.scene, orthoCam);
        blitPass.material.uniforms.inputTexture.value = pageScratch.texture;
        renderer.setRenderTarget(cachePending, idx, 0);
        renderer.render(blitPass.scene, orthoCam);
    }

    function finishJob() {
        const oldActive = cacheActive;
        cacheActive = cachePending;
        cachePending = null;
        if (oldActive) oldActive.dispose();
        if (!job.normalOnly) activeSunDir = job.sunDir;
        releaseTransient();
        syncDirectUniforms();

        metrics.redraws += job.normalOnly ? 0 : 1;
        metrics.shadowDraws = job.shadowDraws;
        metrics.shadowTriangles = job.shadowTriangles;
        metrics.shadowPasses = job.shadowPasses;
        metrics.lastRedrawMs = job.totalMs;
        metrics.largestStepMs = job.largestStepMs;
        metrics.pageMs = job.pageMs;
        const swappedSun = !job.normalOnly;
        job = null;
        onChange?.({type: 'swapped', swapped: true, sun: swappedSun, tiles: setupState.coveredTiles});
    }

    function step({still = true} = {}) {
        if (disposed) return false;
        if (setupState?.error) throw setupState.error;
        if (lost) return true;
        if (!still) return Boolean(!setupState?.ready || dirtySun || job);
        if (!setupState) {
            beginSetup();
            return true;
        }
        if (!setupState.ready) return true;
        if (!job) {
            if (!dirtySun) return false;
            startJob();
        }

        const stepStart = performance.now();
        preserve(() => {
            if (job.phase === 'normal') {
                let done = 0;
                while (job.pageIndex < totalPages && done < pagesPerStep) {
                    const p = job.pageIndex++;
                    const t0 = performance.now();
                    rasterPage(p, 3, p < pages);
                    job.pageMs[p] += performance.now() - t0;
                    done++;
                }
                if (job.pageIndex >= totalPages) job.phase = 'finish';
            } else if (job.phase === 'house-shadow') {
                const targetBox = setupState.twoPass ? setupState.houseBox : setupState.yardBox;
                renderShadowPass(targetBox, HOUSE_LIGHT_TEXEL_M);
                job.phase = 'house-pages';
                job.pageIndex = 0;
            } else if (job.phase === 'house-pages') {
                let done = 0;
                while (job.pageIndex < totalPages && done < pagesPerStep) {
                    const p = job.pageIndex++;
                    const kind = setupState.pageKinds[p];
                    const t0 = performance.now();
                    if (!setupState.twoPass) {
                        rasterPage(p, 0, p < pages);
                    } else if (kind === 1) {
                        rasterPage(p, 1, p < pages);
                    } else if (kind === 3) {
                        // Mixed page: raw write now; yard pass adds outside pixels before dilation.
                        rasterPage(p, 1, false);
                    } else if (kind === 0) {
                        clearLayer(cachePending, p);
                    }
                    job.pageMs[p] += performance.now() - t0;
                    if (kind !== 2) done++;
                }
                if (job.pageIndex >= totalPages) {
                    job.phase = setupState.twoPass ? 'yard-shadow' : 'finish';
                    job.pageIndex = 0;
                }
            } else if (job.phase === 'yard-shadow') {
                renderShadowPass(setupState.yardBox, YARD_LIGHT_TEXEL_M);
                job.phase = 'yard-pages';
                job.pageIndex = 0;
            } else if (job.phase === 'yard-pages') {
                let done = 0;
                while (job.pageIndex < totalPages && done < pagesPerStep) {
                    const p = job.pageIndex++;
                    const kind = setupState.pageKinds[p];
                    if (kind === 2 || kind === 3) {
                        const t0 = performance.now();
                        rasterPage(p, 2, kind === 2 && p < pages);
                        if (kind === 3 && p < pages) dilateMixedPage(p);
                        job.pageMs[p] += performance.now() - t0;
                        done++;
                    }
                }
                if (job.pageIndex >= totalPages) job.phase = 'finish';
            }
        });
        const stepMs = performance.now() - stepStart;
        job.totalMs += stepMs;
        if (stepMs > job.largestStepMs) job.largestStepMs = stepMs;

        if (job.phase === 'finish') {
            finishJob();
            return dirtySun;
        }
        return true;
    }

    function update(input) {
        if (disposed) return {sunMoved: false, colorChanged: false};
        const next = input?.isDaylightLook
            ? input
            : daylightLook({
                look: input?.look ?? input,
                sunDirection: input?.sunDirection ?? input?.direction ?? current.sunDirection,
                cloudTransmittance: input?.cloudTransmittance,
                share: input?.share ?? current.share,
                skyIrradiance: input?.skyIrradiance,
                overcast: input?.overcast ?? 0,
                fog: input?.fog ?? 0,
                moonDirection: input?.moonDirection,
                moonFraction: input?.moonFraction ?? 0,
            });
        const colorChanged = rgbChanged(current.sun.rgb, next.sun.rgb)
            || rgbChanged(current.fill.scaledTop, next.fill.scaledTop)
            || rgbChanged(current.fill.scaledBottom, next.fill.scaledBottom)
            || rgbChanged(current.fill.scaledHorizon, next.fill.scaledHorizon);

        const wantsSun = Boolean(next.sun.direction && next.sun.direction[1] > 0 && !rgbZero(next.sun.rgb));
        const referenceDir = job && !job.normalOnly ? job.sunDir : activeSunDir;
        const sunMoved = wantsSun && (!referenceDir || sunMovedBeyondThreshold(next.sun.direction, referenceDir));

        current = next;
        syncDirectUniforms();

        if (sunMoved) {
            dirtySun = true;
            if (job) {
                // Restart in-flight redraw for the new sun direction; keep cacheActive intact.
                job = null;
            }
        } else if (!cacheActive && !job) {
            dirtySun = true;
        }
        if (colorChanged && cacheActive) {
            onChange?.({type: 'color', colorChanged: true, tiles: setupState?.coveredTiles});
        }
        return {sunMoved, colorChanged};
    }

    function direct({renderer: sumRenderer, slots}) {
        metrics.directCalls++;
        if (disposed || !cacheActive || !slots?.length) return;
        const hasSun = !rgbZero(current.sun.rgb);
        const hasFill = !rgbZero(current.fill.scaledTop)
            || !rgbZero(current.fill.scaledBottom)
            || !rgbZero(current.fill.scaledHorizon);
        if (!hasSun && !hasFill) return;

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

    function contextLost(event) {
        event.preventDefault();
        lost = true;
        job = null;
        activeSunDir = null;
        dirtySun = true;
        if (cacheActive) { cacheActive.dispose(); cacheActive = null; }
        releaseTransient();
    }

    function contextRestored() {
        lost = false;
        dirtySun = true;
        onChange?.({type: 'restored'});
    }

    renderer.domElement?.addEventListener?.('webglcontextlost', contextLost);
    renderer.domElement?.addEventListener?.('webglcontextrestored', contextRestored);

    return {
        direct,
        update,
        step,
        get ready() { return Boolean(cacheActive && !disposed && !lost); },
        get settled() { return Boolean(cacheActive && !disposed && !lost && !dirtySun && !job); },
        get tiles() { return setupState?.coveredTiles ?? new Uint32Array(0); },
        get current() { return current; },
        stats() {
            const cacheBytes = page * page * totalPages * 2;
            const shadowBytes = shadowSize * shadowSize * 5; // 4B Depth24/32 + 1B R8 dummy color
            const scratchBytes = pages > 0 ? page * page * 2 : 0;
            const receiverBuffers = setupState?.receiverBytes ?? 0;
            const instanceBuffers = directPass.byteLength;
            const cacheActiveBytes = cacheActive ? cacheBytes : 0;
            const cachePendingBytes = cachePending ? cacheBytes : 0;
            const shadowMapBytes = shadowTarget ? shadowBytes : 0;
            const pageScratchBytes = pageScratch ? scratchBytes : 0;
            return {
                ...metrics,
                pageMs: [...metrics.pageMs],
                pages: {surface: pages, vertex: vertexPages},
                coveredTiles: setupState?.coveredTiles?.length ?? 0,
                points: setupState?.vertex?.totalPoints ?? 0,
                casters: setupState?.casters?.casterCount ?? 0,
                twoPass: Boolean(setupState?.twoPass),
                frameTextureUnits: 0,
                ordinaryFrameDraws: 0,
                graphicsBytes: {
                    cacheActive: cacheActiveBytes,
                    cachePending: cachePendingBytes,
                    shadowMap: shadowMapBytes,
                    pageScratch: pageScratchBytes,
                    receiverBuffers,
                    instanceBuffers,
                    totalSteady: cacheBytes + receiverBuffers + instanceBuffers,
                    totalPeak: cacheBytes * 2 + shadowBytes + scratchBytes + receiverBuffers + instanceBuffers,
                },
            };
        },
        dispose() {
            if (disposed) return;
            disposed = true;
            job = null;
            renderer.domElement?.removeEventListener?.('webglcontextlost', contextLost);
            renderer.domElement?.removeEventListener?.('webglcontextrestored', contextRestored);
            if (cacheActive) { cacheActive.dispose(); cacheActive = null; }
            releaseTransient();
            if (setupState?.ready) {
                setupState.casters.dispose();
                for (const g of [...setupState.surface.geometries, ...setupState.vertex.geometries]) g?.dispose();
            }
            setupState = null;
            directPass.dispose();
            surfaceRasterMat.dispose();
            pointRasterMat.dispose();
            dilate2D.dispose();
            dilateArray.dispose();
            blitPass.dispose();
        },
    };
}
