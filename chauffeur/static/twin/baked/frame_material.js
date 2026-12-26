import * as THREE from 'three';
import {environmentBindings, ownEnvironmentBindings} from '../sky/stage_haze.js';
import {patchBakedWeather} from '../sky/weather_surface.js';
import {WAVE_GLSL, FIELD_GLSL, WATER_MIRROR_POWER, waterLookUniforms} from '../effects/water_surface.js';
import {MAX_PLACES} from './reflections.js';

const weather = /^weather-surface-(solid|lawn|roof)-1$/;
const plainBindings = new Set(['stage-haze-1', 'season-lawn-1']);

export function frameBindings(source) {
    const {bindings} = environmentBindings(source);
    return [...bindings].filter(([name]) => plainBindings.has(name) || weather.test(name));
}

// =========================================================================
// Map sampling & surface classification: richKind(material, geometry)
// =========================================================================

const textureStatsCache = new WeakMap();
let sampleCanvas = null;
let sampleCtx = null;

function sampleTextureStats(texture) {
    if (!texture) return null;
    const cached = textureStatsCache.get(texture);
    if (cached && cached.version === texture.version) return cached.stats;
    const img = texture.image;
    if (!img) return null;

    let pixels = null;
    let width = 0, height = 0, stride = 4, scale = 1 / 255;

    if (img.data && img.width > 0 && img.height > 0) {
        pixels = img.data;
        width = img.width;
        height = img.height;
        stride = Math.max(1, Math.round(pixels.length / (width * height)));
        if (pixels instanceof Float32Array) scale = 1;
        else if (pixels instanceof Uint16Array) scale = 1 / 65535;
        else scale = 1 / 255;
    } else if ((img.width > 0 || img.naturalWidth > 0) && typeof document !== 'undefined') {
        try {
            if (!sampleCanvas) {
                sampleCanvas = typeof OffscreenCanvas !== 'undefined'
                    ? new OffscreenCanvas(16, 16)
                    : document.createElement('canvas');
                sampleCanvas.width = 16;
                sampleCanvas.height = 16;
                sampleCtx = sampleCanvas.getContext('2d', {willReadFrequently: true});
            }
            if (sampleCtx) {
                sampleCtx.clearRect(0, 0, 16, 16);
                sampleCtx.drawImage(img, 0, 0, 16, 16);
                pixels = sampleCtx.getImageData(0, 0, 16, 16).data;
                width = 16;
                height = 16;
                stride = 4;
                scale = 1 / 255;
            }
        } catch {
            return null;
        }
    }

    if (!pixels || width <= 0 || height <= 0) return null;

    const gridX = Math.min(16, width);
    const gridY = Math.min(16, height);
    const n = gridX * gridY;
    const sum = [0, 0, 0];
    const sumSq = [0, 0, 0];
    for (let gy = 0; gy < gridY; gy++) {
        const y = Math.min(height - 1, Math.floor((gy + 0.5) * height / gridY));
        for (let gx = 0; gx < gridX; gx++) {
            const x = Math.min(width - 1, Math.floor((gx + 0.5) * width / gridX));
            const base = (y * width + x) * stride;
            for (let c = 0; c < 3; c++) {
                const v = Math.max(0, Math.min(1, pixels[base + Math.min(c, stride - 1)] * scale));
                sum[c] += v;
                sumSq[c] += v * v;
            }
        }
    }
    const chan = c => {
        const mean = sum[c] / n;
        const variance = Math.max(0, sumSq[c] / n - mean * mean);
        return {mean, std: Math.sqrt(variance)};
    };
    const stats = {r: chan(0), g: chan(1), b: chan(2)};
    textureStatsCache.set(texture, {version: texture.version, stats});
    return stats;
}

const PLANT_RE = /\b(plant|foliage|leaf|leaves|bark|tree|shrub|hedge|bush)\b/i;
const GROUND_RE = /\b(lawn|grass|terrain|ground|paving|paver|concrete|asphalt|driveway|walkway|patio|sidewalk|gravel|mulch|dirt|soil)\b/i;
const WALL_CEIL_RE = /\b(interior_wall|exterior_wall|wall|siding|drywall|plaster|stucco|brick|stair_knee_wall|ceiling|porch_ceiling|soffit|underside|viewing_wall_top)\b/i;
const FABRIC_RE = /\b(fabric|cloth|carpet|rug|curtain|drape|linen|velvet|cotton|wool|upholstery|sofa|pillow|bedding|towel)\b/i;
const ROOF_RE = /\b(roof|roofing|shingle)\b/i;
const FLOOR_COUNTER_RE = /\b(floor|wood_floor|hardwood|tile_floor|stair_tread|counter|countertop|granite|marble|quartz|vanity_top)\b/i;
const FENCE_RE = /\b(black_metal|fence)\b/i;

// Configurable policy for the dark fence (tested both ways on the invented house).
export let DARK_FENCE_RICH = false;
export function setDarkFenceRich(enabled) { DARK_FENCE_RICH = Boolean(enabled); }

export function richKind(material, geometry = null) {
    if (!material || Array.isArray(material)) return null;
    const flags = material.userData || {};
    const label = [material.name, flags.materialRole, flags.materialId, flags.bakeMaterialId]
        .filter(Boolean).join(' ');

    // 1. Optical surfaces handled by the Baked reflection store.
    if (material.name === 'water' || flags.waterSurface || flags.litWater) return 'water';
    if (material.name === 'glass' || material.transmission > 0) return 'glass';

    const roughFactor = Number.isFinite(material.roughness) ? material.roughness : 1;
    const metalFactor = Number.isFinite(material.metalness) ? material.metalness : 0;
    const roughStats = sampleTextureStats(material.roughnessMap);
    const metalStats = sampleTextureStats(material.metalnessMap);

    const roughMean = roughStats ? roughFactor * roughStats.g.mean : roughFactor;
    const roughLow = roughStats ? roughFactor * Math.max(0, roughStats.g.mean - roughStats.g.std) : roughFactor;
    const metalMean = metalStats ? metalFactor * metalStats.b.mean : metalFactor;
    const metalHigh = metalStats ? metalFactor * Math.min(1, metalStats.b.mean + metalStats.b.std) : metalFactor;

    if (material.name === 'mirror' || material.name === 'bath-mirror'
        || flags.bakeMaterialId === 'mirror' || flags.reflection?.kind === 'mirror'
        || (metalMean >= 0.95 && roughMean <= 0.06)) {
        return 'mirror';
    }

    // 2. Hard exclusions: never draw these rich.
    if (flags.seasonFoliage || flags.seasonCardAtlas !== undefined || flags.plantWind || flags.bakedPlant
        || geometry?.attributes?.plantCardNormal || PLANT_RE.test(label)) return null;
    if (flags.seasonLawn || flags.grassUniforms || flags.grassField
        || geometry?.userData?.bakeHeightfield || flags.reflection?.kind === 'ground'
        || GROUND_RE.test(label)) return null;
    if (FABRIC_RE.test(label)) return null;
    if (WALL_CEIL_RE.test(label)) return null;
    if (ROOF_RE.test(label)) {
        return roughMean <= 0.4 ? 'rich' : null;
    }
    if (!DARK_FENCE_RICH && FENCE_RE.test(label) && metalHigh < 0.3) return null;

    // 3. Floors and counters up to roughness 0.6.
    if (FLOOR_COUNTER_RE.test(label)) {
        return (roughLow <= 0.6 || metalHigh >= 0.3) ? 'rich' : null;
    }

    // 4. General rule: metal >= 0.3 or roughness <= 0.5 as drawn.
    if (metalHigh >= 0.3 || roughLow <= 0.5) return 'rich';
    return null;
}

// =========================================================================
// Plain Baked Material (DO NOT CHANGE shader text, key, or texture units)
// =========================================================================

const surfaceVertex = `
#ifndef USE_UV3
attribute vec2 uv3;
#endif
attribute float lmLightPage;
varying vec2 vBakedUv;
flat varying float vBakedPage;
`;

const modelVertex = `
attribute int bakedPoint;
uniform highp sampler2DArray bakedSum;
uniform ivec2 bakedSize;
varying vec3 vBakedLight;
`;

// See pointTexel. Keep all addressing in integers, including on large pages.
const modelRead = `
    int pageSize = bakedSize.x;
    int pageArea = pageSize * pageSize;
    int withinPage = bakedPoint % pageArea;
    ivec3 texel = ivec3(withinPage % pageSize, withinPage / pageSize, bakedSize.y + bakedPoint / pageArea);
    vBakedLight = texelFetch(bakedSum, texel, 0).rgb;
`;

function surfaceRead(detail) {
    return `
    vec2 dx = dFdx(vBakedUv), dy = dFdy(vBakedUv);
    vec3 chart = vec3(vBakedUv, vBakedPage);
    vec3 bakedLight = textureGrad(bakedSum, chart,
        bakedGradient(dx, dy, float(textureSize(bakedSum, 0).x)),
        bakedGradient(dy, dx, float(textureSize(bakedSum, 0).x))).rgb;
    ${detail ? `bakedLight *= textureGrad(bakedDetail, chart,
        bakedGradient(dx, dy, float(textureSize(bakedDetail, 0).x)),
        bakedGradient(dy, dx, float(textureSize(bakedDetail, 0).x))).r;` : ''}
`;
}

const surfaceFragment = `
uniform highp sampler2DArray bakedSum;
varying vec2 vBakedUv;
flat varying float vBakedPage;
vec2 bakedGradient(vec2 d, vec2 other, float size) {
    return d * min(1.0, 2.0 / max(max(length(d), length(other)) * size, 0.00001));
}
`;

// =========================================================================
// Rich Baked Material helpers (octahedral lookup, Karis BRDF, normal bumps)
// =========================================================================

const packedOrmCache = new WeakMap();

function extractPixels(texture, size = 64) {
    const img = texture?.image;
    if (!img) return null;
    if (img.data && img.width > 0 && img.height > 0) {
        const w = img.width, h = img.height;
        const stride = Math.max(1, Math.round(img.data.length / (w * h)));
        const scale = img.data instanceof Float32Array ? 255 : img.data instanceof Uint16Array ? 255 / 65535 : 1;
        return {data: img.data, width: w, height: h, stride, scale};
    }
    if ((img.width > 0 || img.naturalWidth > 0) && typeof document !== 'undefined') {
        try {
            const c = typeof OffscreenCanvas !== 'undefined'
                ? new OffscreenCanvas(size, size) : document.createElement('canvas');
            c.width = size; c.height = size;
            const ctx = c.getContext('2d');
            ctx.drawImage(img, 0, 0, size, size);
            return {data: ctx.getImageData(0, 0, size, size).data, width: size, height: size, stride: 4, scale: 1};
        } catch { return null; }
    }
    return null;
}

function packRoughMetalTexture(roughTex, metalTex) {
    let byMetal = packedOrmCache.get(roughTex);
    if (byMetal?.has(metalTex)) return byMetal.get(metalTex);
    const rSrc = extractPixels(roughTex);
    const mSrc = extractPixels(metalTex);
    if (!rSrc || !mSrc) return null;
    const w = Math.min(256, Math.max(rSrc.width, mSrc.width));
    const h = Math.min(256, Math.max(rSrc.height, mSrc.height));
    const out = new Uint8Array(w * h * 4);
    for (let y = 0; y < h; y++) {
        const ry = Math.min(rSrc.height - 1, Math.floor((y + 0.5) * rSrc.height / h));
        const my = Math.min(mSrc.height - 1, Math.floor((y + 0.5) * mSrc.height / h));
        for (let x = 0; x < w; x++) {
            const rx = Math.min(rSrc.width - 1, Math.floor((x + 0.5) * rSrc.width / w));
            const mx = Math.min(mSrc.width - 1, Math.floor((x + 0.5) * mSrc.width / w));
            const ri = (ry * rSrc.width + rx) * rSrc.stride;
            const mi = (my * mSrc.width + mx) * mSrc.stride;
            const gVal = rSrc.data[ri + Math.min(1, rSrc.stride - 1)] * rSrc.scale;
            const bVal = mSrc.data[mi + Math.min(2, mSrc.stride - 1)] * mSrc.scale;
            const oi = (y * w + x) * 4;
            out[oi] = 255;
            out[oi + 1] = Math.max(0, Math.min(255, Math.round(gVal)));
            out[oi + 2] = Math.max(0, Math.min(255, Math.round(bVal)));
            out[oi + 3] = 255;
        }
    }
    const packed = new THREE.DataTexture(out, w, h, THREE.RGBAFormat);
    packed.wrapS = roughTex.wrapS;
    packed.wrapT = roughTex.wrapT;
    packed.repeat.copy(roughTex.repeat);
    packed.offset.copy(roughTex.offset);
    packed.rotation = roughTex.rotation;
    packed.center.copy(roughTex.center);
    packed.minFilter = THREE.LinearMipmapLinearFilter;
    packed.magFilter = THREE.LinearFilter;
    packed.generateMipmaps = true;
    packed.needsUpdate = true;
    if (!byMetal) { byMetal = new WeakMap(); packedOrmCache.set(roughTex, byMetal); }
    byMetal.set(metalTex, packed);
    return packed;
}

const RICH_REFL_GLSL = `
uniform highp sampler2DArray bakedRefl;
uniform float bakedReflMaxLod;
uniform float bakedReflSize;
uniform int bakedPlaceCount;
uniform vec4 bakedPlaceCentre[${MAX_PLACES}];
uniform vec4 bakedPlaceMin[${MAX_PLACES}];
uniform vec4 bakedPlaceMax[${MAX_PLACES}];
uniform float bakedCaptureMode;
uniform vec3 bakedSunDir;
uniform vec3 bakedSunRgb;
varying vec3 vRichWorldPos;
varying vec3 vRichWorldNormal;
flat varying float vBakedPlace;

vec2 richOctEncode(vec3 n) {
    n /= max(abs(n.x) + abs(n.y) + abs(n.z), 1e-6);
    if (n.z < 0.0) {
        vec2 s = vec2(n.x >= 0.0 ? 1.0 : -1.0, n.y >= 0.0 ? 1.0 : -1.0);
        n.xy = (1.0 - abs(n.yx)) * s;
    }
    return n.xy * 0.5 + 0.5;
}

int richResolvePlace(vec3 worldPos, vec3 worldN) {
    int idx = vBakedPlace >= 0.0 ? int(vBakedPlace + 0.5) : -1;
    if (idx < 0 || idx >= bakedPlaceCount) {
        idx = 0;
        vec3 probe = worldPos + worldN * 0.05;
        float bestVol = 1e30;
        for (int i = 1; i < ${MAX_PLACES}; i++) {
            if (i >= bakedPlaceCount) break;
            vec3 bMin = bakedPlaceMin[i].xyz;
            vec3 bMax = bakedPlaceMax[i].xyz;
            if (all(greaterThanEqual(probe, bMin - vec3(0.1))) && all(lessThanEqual(probe, bMax + vec3(0.1)))) {
                vec3 sz = bMax - bMin;
                float vol = sz.x * sz.y * sz.z;
                if (vol < bestVol) { bestVol = vol; idx = i; }
            }
        }
    }
    if (idx > 0 && bakedPlaceCentre[idx].w < 0.5) idx = 0;
    return idx;
}

vec3 richBoxProject(vec3 dir, vec3 worldPos, int idx) {
    vec3 pMin = bakedPlaceMin[idx].xyz;
    vec3 pMax = bakedPlaceMax[idx].xyz;
    vec3 pC = bakedPlaceCentre[idx].xyz;
    vec3 safeDir = mix(vec3(-0.00001), vec3(0.00001), step(vec3(0.0), dir));
    safeDir = mix(safeDir, dir, step(vec3(0.00001), abs(dir)));
    vec3 farFace = max((pMin - worldPos) / safeDir, (pMax - worldPos) / safeDir);
    float dist = min(min(farFace.x, farFace.y), farFace.z);
    return normalize(worldPos + dir * max(0.0, dist) - pC);
}

vec3 richSampleOct(vec3 dir, float roughness, int layer) {
    if (bakedPlaceCentre[layer].w < 0.5) return vec3(0.0);
    vec2 oct = richOctEncode(dir);
    float r = clamp(roughness, 0.0, 1.0);
    float lod = bakedReflMaxLod * r * (2.0 - r);
    float lod0 = floor(lod);
    float lod1 = min(lod0 + 1.0, bakedReflMaxLod);
    float frac = lod - lod0;
    float m0 = bakedReflSize * exp2(-lod0);
    float m1 = max(4.0, m0 * 0.5);
    vec2 uv0 = oct * ((m0 - 2.0) / m0) + (1.0 / m0);
    vec2 uv1 = oct * ((m1 - 2.0) / m1) + (1.0 / m1);
    vec3 c0 = textureLod(bakedRefl, vec3(uv0, float(layer)), lod0).rgb;
    vec3 c1 = textureLod(bakedRefl, vec3(uv1, float(layer)), lod1).rgb;
    return mix(c0, c1, frac);
}

vec3 richPlaceAvg(int layer) {
    if (bakedPlaceCentre[layer].w < 0.5) return vec3(0.0);
    return textureLod(bakedRefl, vec3(0.5, 0.5, float(layer)), bakedReflMaxLod).rgb;
}

vec2 richEnvBRDF(float roughness, float ndotv) {
    const vec4 c0 = vec4(-1.0, -0.0275, -0.572, 0.022);
    const vec4 c1 = vec4( 1.0,  0.0425,  1.04, -0.04);
    vec4 r = roughness * c0 + c1;
    float a004 = min(r.x * r.x, exp2(-9.28 * ndotv)) * r.x + r.y;
    return vec2(-1.04, 1.04) * a004 + r.zw;
}
`;

const PERTURB_NORMAL_GLSL = `
uniform sampler2D uRichNormalMap;
uniform vec2 uRichNormalScale;
varying vec2 vRichNormalUv;
vec3 richPerturbNormal(vec3 N, vec3 pos, vec2 uv) {
    vec3 dp1 = dFdx(pos);
    vec3 dp2 = dFdy(pos);
    vec2 duv1 = dFdx(uv);
    vec2 duv2 = dFdy(uv);
    vec3 dp2perp = cross(dp2, N);
    vec3 dp1perp = cross(N, dp1);
    vec3 T = dp2perp * duv1.x + dp1perp * duv2.x;
    vec3 B = dp2perp * duv1.y + dp1perp * duv2.y;
    float invMax = inversesqrt(max(dot(T, T), dot(B, B)) + 1e-10);
    mat3 tbn = mat3(T * invMax, B * invMax, N);
    vec3 mapN = texture2D(uRichNormalMap, uv).xyz * 2.0 - 1.0;
    mapN.xy *= uRichNormalScale;
    return normalize(tbn * mapN);
}
`;

const WATER_RIPPLE_GLSL = `
uniform vec4 rippleLines[8]; uniform vec4 waterRippleStrength[2];
uniform vec2 waterRippleClock;
#define rippleTime waterRippleClock.x
#define waterBaseOpacity waterRippleClock.y
float waterRippleAt(int i) { int block = i / 4; return waterRippleStrength[block][i - block * 4]; }
`;

const WATER_RIPPLE_SLOPE = `
float sourceFoam = 0.0;
for (int i = 0; i < 8; i++) {
    vec2 a = rippleLines[i].xy, run = rippleLines[i].zw - a;
    vec2 delta = waterPoint - a - run * clamp(dot(waterPoint - a, run) / max(dot(run, run), 0.0001), 0.0, 1.0);
    float d = length(delta), phase = d * 9.0 - rippleTime * 4.5;
    if (waterAnalytic > 0.5) {
        float fade = exp(-d * 0.65) * smoothstep(0.0, 0.16, d);
        float wave = (sin(phase) + 0.28 * sin(phase * 1.73 + 0.8)) * (1.0 - smoothstep(0.5, 3.14, fwidth(phase)));
        rippleSlope += delta / max(d, 0.01) * wave * fade * waterRippleAt(i) * 0.24;
    }
    sourceFoam += exp(-d * d * 10.0) * (0.65 + 0.35 * sin(phase * 1.7)) * waterRippleAt(i);
}
waterFoam = min(0.65, sourceFoam * 0.5);
diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.92, 0.97, 0.98), waterFoam);
`;

function uvMatrixOf(tex) {
    if (!tex) return new THREE.Matrix3();
    tex.updateMatrix();
    return tex.matrix.clone();
}

function buildRichMaterial(source, {sum, manifest, kind, vertexGlow, rich, reflections}) {
    const isGlass = rich === 'glass';
    const isWater = rich === 'water';
    const isMirror = rich === 'mirror';
    const needsLight = !isGlass && !isWater;
    const surface = kind === 'surface';
    const bindings = frameBindings(source);

    // Resolve roughness/metalness/normal maps while staying strictly <= 5 texture units total.
    const baseMap = !isWater ? source.map : null;
    const baseAlpha = (!isWater && !isGlass) ? source.alphaMap : null;
    let normalMap = (!isWater && source.normalMap) ? source.normalMap : null;
    let roughMap = (!isWater && !isGlass && !isMirror && source.roughnessMap) ? source.roughnessMap : null;
    let metalMap = (!isWater && !isGlass && !isMirror && source.metalnessMap) ? source.metalnessMap : null;
    let ormMap = null;

    if (roughMap && metalMap && roughMap === metalMap) {
        ormMap = roughMap;
        roughMap = null;
        metalMap = null;
    }

    const waterUniforms = isWater ? source.userData?.waterSurface : null;
    const hasWaterField = Boolean(isWater && waterUniforms?.waterField);
    const hasWaterRipples = Boolean(isWater && waterUniforms?.rippleLines);

    const countUnits = () => Number(needsLight) + 1 /* bakedRefl */
        + Number(!!baseMap) + Number(!!baseAlpha) + Number(!!normalMap)
        + Number(!!ormMap) + Number(!!roughMap) + Number(!!metalMap) + Number(hasWaterField);

    if (countUnits() > 5 && roughMap && metalMap) {
        const packed = packRoughMetalTexture(roughMap, metalMap);
        if (packed) {
            ormMap = packed;
            roughMap = null;
            metalMap = null;
        } else {
            // Headless fallback without pixel access: prefer roughnessMap over separate metalnessMap.
            metalMap = null;
        }
    }
    if (countUnits() > 5 && normalMap) normalMap = null;
    const textureUnits = countUnits();
    if (textureUnits > 5) throw new Error(`Rich baked material exceeds 5 texture units (${textureUnits})`);

    const material = new THREE.MeshBasicMaterial({
        color: 0xffffff,
        map: baseMap,
        alphaMap: baseAlpha,
        alphaTest: source.alphaTest,
        alphaHash: source.alphaHash,
        vertexColors: !isWater && !isGlass,
        side: source.side,
        fog: source.fog,
        transparent: isGlass || isWater ? true : source.transparent,
        opacity: source.opacity,
        depthWrite: isGlass || isWater ? false : source.depthWrite,
        depthTest: source.depthTest,
        depthFunc: THREE.LessEqualDepth,
        clippingPlanes: source.clippingPlanes,
        clipIntersection: source.clipIntersection,
        toneMapped: source.toneMapped,
        premultipliedAlpha: isGlass || isWater ? true : source.premultipliedAlpha,
        alphaToCoverage: source.alphaToCoverage,
        dithering: source.dithering,
        polygonOffset: source.polygonOffset,
        polygonOffsetFactor: source.polygonOffsetFactor,
        polygonOffsetUnits: source.polygonOffsetUnits,
        forceSinglePass: source.forceSinglePass,
    });
    if (isGlass || isWater) material.color.copy(source.color);
    material.flatShading = source.flatShading === true;
    material.name = `Baked rich ${rich} ${source.name || kind}`;
    material.defaultAttributeValues = {
        ...source.defaultAttributeValues,
        weatherOpen: [1],
        bakedPlace: [-1],
    };
    material.userData = {
        bakedFrame: kind,
        bakedRich: rich,
        textureUnits,
        viewingOpaque: source.userData.viewingOpaque,
    };

    const rmMode = ormMap ? 'orm' : (roughMap && metalMap ? 'rm' : roughMap ? 'r' : metalMap ? 'm' : 'f');
    const key = `baked-rich-1:${kind}:${rich}:${vertexGlow}:${!!normalMap}:${rmMode}:${hasWaterRipples}:${hasWaterField}:${bindings.map(([name]) => name).join(',')}`;
    material.customProgramCacheKey = () => key;

    const bakedSum = {value: sum?.texture ?? null};
    const bakedSize = {value: new THREE.Vector2(manifest?.page || 1024, manifest?.pages || 0)};
    const uRoughness = {value: Number.isFinite(source.roughness) ? source.roughness : 0.5};
    const uMetalness = {value: Number.isFinite(source.metalness) ? source.metalness : 0};
    const uNormalScale = {value: source.normalScale ? source.normalScale.clone() : new THREE.Vector2(1, 1)};
    const uPaneBaseOpacity = {get value() { return Math.max(0.0001, source.opacity); }};
    const uNormalUvMat = {value: uvMatrixOf(normalMap)};
    const uOrmUvMat = {value: uvMatrixOf(ormMap || roughMap || metalMap)};
    const uMetalUvMat = {value: uvMatrixOf(metalMap)};

    material.onBeforeCompile = shader => {
        for (const [name, {uniforms, patch}] of bindings) {
            Object.assign(shader.uniforms, uniforms);
            if (weather.test(name)) patchBakedWeather(shader, patch);
            else patch?.(shader);
        }
        if (reflections?.uniforms) Object.assign(shader.uniforms, reflections.uniforms);
        if (needsLight) {
            shader.uniforms.bakedSum = bakedSum;
            if (!surface) shader.uniforms.bakedSize = bakedSize;
        }
        shader.uniforms.uRichRoughness = uRoughness;
        shader.uniforms.uRichMetalness = uMetalness;
        if (isGlass) shader.uniforms.uPaneBaseOpacity = uPaneBaseOpacity;
        if (normalMap) {
            shader.uniforms.uRichNormalMap = {value: normalMap};
            shader.uniforms.uRichNormalScale = uNormalScale;
            shader.uniforms.uRichNormalUvMat = uNormalUvMat;
        }
        if (ormMap) {
            shader.uniforms.uRichOrmMap = {value: ormMap};
            shader.uniforms.uRichOrmUvMat = uOrmUvMat;
        }
        if (roughMap) {
            shader.uniforms.uRichRoughMap = {value: roughMap};
            shader.uniforms.uRichOrmUvMat = uOrmUvMat;
        }
        if (metalMap) {
            shader.uniforms.uRichMetalMap = {value: metalMap};
            shader.uniforms.uRichMetalUvMat = uMetalUvMat;
        }
        if (isWater && waterUniforms) {
            Object.assign(shader.uniforms, waterLookUniforms(waterUniforms));
        } else if (isWater) {
            shader.uniforms.waterMotionTime = {value: new THREE.Vector4(0, 0, 0, 0)};
            shader.uniforms.waterLookWave = {value: new THREE.Vector4(1, 1, 0, 0)};
            shader.uniforms.waterBaseOpacity = {value: Math.max(0.0001, source.opacity)};
        }

        const glowVarying = needsLight && vertexGlow ? 'varying vec3 vBakedGlow;\n' : '';
        const glowExpr = needsLight && vertexGlow ? ' + vBakedGlow' : '';
        const uvDeclsVert = [
            normalMap ? 'uniform mat3 uRichNormalUvMat;\nvarying vec2 vRichNormalUv;\n' : '',
            (ormMap || roughMap) ? 'uniform mat3 uRichOrmUvMat;\nvarying vec2 vRichOrmUv;\n' : '',
            metalMap ? 'uniform mat3 uRichMetalUvMat;\nvarying vec2 vRichMetalUv;\n' : '',
        ].join('');
        const uvAssignVert = [
            normalMap ? 'vRichNormalUv = (uRichNormalUvMat * vec3(uv, 1.0)).xy;\n' : '',
            (ormMap || roughMap) ? 'vRichOrmUv = (uRichOrmUvMat * vec3(uv, 1.0)).xy;\n' : '',
            metalMap ? 'vRichMetalUv = (uRichMetalUvMat * vec3(uv, 1.0)).xy;\n' : '',
        ].join('');

        const lightVertDecl = !needsLight ? '' : (surface ? surfaceVertex : modelVertex);
        const lightVertAssign = !needsLight ? '' : (surface ? 'vBakedUv = uv3; vBakedPage = lmLightPage;' : modelRead);

        shader.vertexShader = glowVarying
            + (needsLight && vertexGlow ? 'attribute vec3 bakedGlow;\n' : '')
            + 'attribute float bakedPlace;\nvarying vec3 vRichWorldPos;\nvarying vec3 vRichWorldNormal;\nflat varying float vBakedPlace;\n'
            + uvDeclsVert
            + lightVertDecl
            + shader.vertexShader
                .replace('#include <begin_vertex>', `#include <begin_vertex>
                    ${needsLight && vertexGlow ? 'vBakedGlow = bakedGlow;' : ''}
                    vBakedPlace = bakedPlace;
                    ${uvAssignVert}
                    ${lightVertAssign}`)
                .replace('#include <project_vertex>', `
                    vRichWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;
                    #ifdef USE_SKINNING
                        vRichWorldNormal = normalize(mat3(modelMatrix) * skinnedNormal.xyz);
                    #else
                        vRichWorldNormal = normalize(mat3(modelMatrix) * normal);
                    #endif
                    #include <project_vertex>`);

        const rmFragDecl = [
            'uniform float uRichRoughness;\nuniform float uRichMetalness;\n',
            normalMap ? PERTURB_NORMAL_GLSL : '',
            ormMap ? 'uniform sampler2D uRichOrmMap;\nvarying vec2 vRichOrmUv;\n' : '',
            roughMap ? 'uniform sampler2D uRichRoughMap;\nvarying vec2 vRichOrmUv;\n' : '',
            metalMap ? 'uniform sampler2D uRichMetalMap;\nvarying vec2 vRichMetalUv;\n' : '',
        ].join('');

        const lightFragDecl = !needsLight ? '' : (surface ? surfaceFragment : 'varying vec3 vBakedLight;\n');

        if (isWater) {
            const waterHead = '#define WATER_PACKED_MOTION_TIME\nuniform vec4 waterMotionTime;\n#define waterMotion waterMotionTime.xyz\n#define waterTime waterMotionTime.w\n'
                + WAVE_GLSL
                + (hasWaterRipples ? WATER_RIPPLE_GLSL : 'uniform float waterBaseOpacity;\n')
                + (hasWaterField ? FIELD_GLSL : '');
            shader.fragmentShader = RICH_REFL_GLSL + rmFragDecl + waterHead + shader.fragmentShader
                .replace('vec3 outgoingLight = reflectedLight.indirectDiffuse;', `
                    vec2 waterPoint = vec2(vRichWorldPos.x, -vRichWorldPos.z) / 0.3048;
                    vec2 rippleSlope = waterSlope(waterPoint, waterMotion);
                    float waterFoam = 0.0;
                    float waterAnalytic = ${hasWaterField ? '1.0 - waterFieldActive' : '1.0'};
                    ${hasWaterRipples ? WATER_RIPPLE_SLOPE : ''}
                    ${hasWaterField ? 'rippleSlope += waterFieldShape(waterPoint).xy;' : ''}
                    vec3 richN = normalize(vec3(rippleSlope.x, 1.0, -rippleSlope.y));
                    vec3 richV = normalize(cameraPosition - vRichWorldPos);
                    vec3 waterSteady = normalize(mix(vec3(0.0, 1.0, 0.0), richN, 0.3));
                    float waterFresnel = 0.02 + 0.98 * pow(max(0.0, 1.0 - abs(dot(waterSteady, richV))), ${WATER_MIRROR_POWER.toFixed(1)});
                    vec3 waterR = reflect(-richV, richN);
                    waterR = normalize(vec3(waterR.x, max(abs(waterR.y), 0.12), waterR.z));
                    vec3 waterDir = richBoxProject(waterR, vRichWorldPos, 0);
                    float waterRough = clamp(uRichRoughness, 0.08, 0.12);
                    vec3 waterMirror = richSampleOct(waterDir, waterRough, 0) * waterFresnel;
                    vec3 foamLight = diffuseColor.rgb * max(richPlaceAvg(0), vec3(0.15)) * waterFoam;
                    vec3 outgoingLight = waterMirror + foamLight;
                `)
                .replace('#include <opaque_fragment>', `
                    float waterFade = clamp(diffuseColor.a / max(waterBaseOpacity, 0.0001), 0.0, 1.0);
                    float waterCover = clamp(max(waterFresnel, waterFoam) * waterFade, 0.0001, 1.0);
                    vec3 waterOut = outgoingLight * waterFade;
                    gl_FragColor = vec4(waterOut / waterCover, waterCover);
                `);
        } else if (isGlass) {
            shader.fragmentShader = RICH_REFL_GLSL + rmFragDecl + 'uniform float uPaneBaseOpacity;\n' + shader.fragmentShader
                .replace('vec3 outgoingLight = reflectedLight.indirectDiffuse;', `
                    vec3 richN = normalize(vRichWorldNormal) * (gl_FrontFacing ? 1.0 : -1.0);
                    ${normalMap ? 'richN = richPerturbNormal(richN, vRichWorldPos, vRichNormalUv);' : ''}
                    vec3 richV = normalize(cameraPosition - vRichWorldPos);
                    int placeIdx = richResolvePlace(vRichWorldPos, richN);
                    vec3 richR = reflect(-richV, richN);
                    vec3 boxDir = richBoxProject(richR, vRichWorldPos, placeIdx);
                    float paneFresnel = 0.1 + 0.9 * pow(1.0 - abs(dot(richN, richV)), 5.0);
                    vec3 paneRefl = richSampleOct(boxDir, clamp(uRichRoughness, 0.02, 0.25), placeIdx) * paneFresnel;
                    vec3 paneAmbient = max(richPlaceAvg(placeIdx), vec3(0.02));
                    vec3 outgoingLight = diffuseColor.rgb * paneAmbient;
                `)
                .replace('#include <opaque_fragment>', `
                    float paneFade = uPaneBaseOpacity > 0.00001 ? clamp(opacity / uPaneBaseOpacity, 0.0, 1.0) : 1.0;
                    float paneCover = clamp(diffuseColor.a + (paneFade - diffuseColor.a) * paneFresnel, 0.0001, 1.0);
                    vec3 paneLight = outgoingLight * diffuseColor.a + paneRefl * paneFade;
                    gl_FragColor = vec4(paneLight / paneCover, paneCover);
                `);
        } else {
            const rmRead = ormMap
                ? `vec3 ormSample = texture2D(uRichOrmMap, vRichOrmUv).rgb;
                   float richRough = clamp(uRichRoughness * ormSample.g, 0.02, 1.0);
                   float richMetal = clamp(uRichMetalness * ormSample.b, 0.0, 1.0);`
                : `float richRough = clamp(uRichRoughness${roughMap ? ' * texture2D(uRichRoughMap, vRichOrmUv).g' : ''}, 0.02, 1.0);
                   float richMetal = clamp(uRichMetalness${metalMap ? ' * texture2D(uRichMetalMap, vRichMetalUv).b' : ''}, 0.0, 1.0);`;
            const lightEval = surface ? surfaceRead(false) : 'vec3 bakedLight = vBakedLight;';
            shader.fragmentShader = glowVarying + lightFragDecl + RICH_REFL_GLSL + rmFragDecl + shader.fragmentShader
                .replace('vec3 outgoingLight = reflectedLight.indirectDiffuse;', `
                    ${lightEval}
                    vec3 outgoingLight;
                    if (bakedCaptureMode > 0.5) {
                        outgoingLight = diffuseColor.rgb * bakedLight${glowExpr};
                    } else {
                        ${rmRead}
                        vec3 geomN = normalize(vRichWorldNormal) * (gl_FrontFacing ? 1.0 : -1.0);
                        vec3 richN = ${normalMap ? 'richPerturbNormal(geomN, vRichWorldPos, vRichNormalUv)' : 'geomN'};
                        vec3 richV = normalize(cameraPosition - vRichWorldPos);
                        float ndotv = max(dot(richN, richV), 0.001);
                        vec3 richR = reflect(-richV, richN);
                        ${isMirror ? '' : 'float r2 = richRough * richRough; richR = normalize(mix(richR, richN, r2 * r2));'}
                        int placeIdx = richResolvePlace(vRichWorldPos, geomN);
                        vec3 boxDir = richBoxProject(richR, vRichWorldPos, placeIdx);
                        vec3 envRefl = richSampleOct(boxDir, ${isMirror ? 'min(richRough, 0.04)' : 'richRough'}, placeIdx);
                        vec2 ab = richEnvBRDF(richRough, ndotv);
                        vec3 f0 = mix(vec3(0.04), diffuseColor.rgb, richMetal);
                        vec3 specBrdf = f0 * ab.x + ab.y;
                        float dielectricSpec = clamp(0.04 * ab.x + ab.y, 0.0, 1.0);
                        float specOcc = 1.0;
                        ${isMirror ? '' : `
                        vec3 placeAvg = richPlaceAvg(placeIdx);
                        float placeLum = dot(placeAvg, vec3(0.2126, 0.7152, 0.0722));
                        float hereLum = dot(bakedLight, vec3(0.2126, 0.7152, 0.0722));
                        specOcc = placeIdx == 0
                            ? clamp(hereLum / max(placeLum * 0.55, 0.001), 0.25, 1.0)
                            : clamp(hereLum / max(placeLum, 0.001), 0.05, 1.0);
                        `}
                        vec3 diffuseTerm = diffuseColor.rgb * (1.0 - richMetal) * (1.0 - dielectricSpec) * bakedLight;
                        vec3 specTerm = envRefl * specBrdf * specOcc;
                        ${isMirror ? '' : `
                        if (placeIdx == 0 && (bakedSunRgb.x + bakedSunRgb.y + bakedSunRgb.z) > 0.001) {
                            float ndotl = max(dot(richN, bakedSunDir), 0.0);
                            if (ndotl > 0.001) {
                                vec3 halfV = normalize(bakedSunDir + richV);
                                float ndoth = max(dot(richN, halfV), 0.0);
                                float a2 = richRough * richRough; a2 *= a2;
                                float denom = ndoth * ndoth * (a2 - 1.0) + 1.0;
                                float Dpi = a2 / (denom * denom + 1e-5);
                                float k = richRough * richRough * 0.5;
                                float visG = 0.25 / max(ndotv * ndotl * (1.0 - k) + k, 0.05);
                                vec3 sunF = f0 + (1.0 - f0) * pow(1.0 - max(dot(halfV, richV), 0.0), 5.0);
                                float sunLum = dot(bakedSunRgb, vec3(0.2126, 0.7152, 0.0722)) * ndotl;
                                float sunVis = smoothstep(0.05, 0.35, (hereLum - placeLum * 0.22) / max(sunLum, 0.05));
                                specTerm += bakedSunRgb * sunF * (Dpi * visG * ndotl * sunVis);
                            }
                        }
                        `}
                        outgoingLight = diffuseTerm + specTerm${glowExpr};
                    }
                `);
        }
    };
    ownEnvironmentBindings(material, bindings);
    return material;
}

export function bakedMaterial(source, {sum, detail = null, manifest, kind, vertexGlow, rich = null, reflections = null}) {
    if (kind !== 'surface' && kind !== 'model') throw new Error(`Unknown baked material kind ${kind}`);
    if (rich) return buildRichMaterial(source, {sum, manifest, kind, vertexGlow, rich, reflections});
    const surface = kind === 'surface';
    const hasDetail = surface && !!detail;
    const bindings = frameBindings(source);
    const textureUnits = 1 + Number(hasDetail) + Number(!!source.map) + Number(!!source.alphaMap);
    if (textureUnits > 3) throw new Error('Baked colour exceeds three texture units');
    const material = new THREE.MeshBasicMaterial({
        color: 0xffffff, map: source.map, alphaMap: source.alphaMap,
        alphaTest: source.alphaTest, alphaHash: source.alphaHash,
        vertexColors: true, side: source.side, fog: source.fog,
        transparent: source.transparent, opacity: source.opacity, depthWrite: source.depthWrite,
        depthTest: source.depthTest, depthFunc: THREE.LessEqualDepth,
        clippingPlanes: source.clippingPlanes, clipIntersection: source.clipIntersection,
        toneMapped: source.toneMapped, premultipliedAlpha: source.premultipliedAlpha,
        alphaToCoverage: source.alphaToCoverage, dithering: source.dithering,
        polygonOffset: source.polygonOffset, polygonOffsetFactor: source.polygonOffsetFactor,
        polygonOffsetUnits: source.polygonOffsetUnits, forceSinglePass: source.forceSinglePass,
    });
    material.flatShading = source.flatShading === true;
    material.name = `Baked ${source.name || kind}`;
    material.defaultAttributeValues = {...source.defaultAttributeValues, weatherOpen: [1]};
    material.userData = {bakedFrame: kind, bakedRich: null, textureUnits, viewingOpaque: source.userData.viewingOpaque};
    const key = `baked-frame-2:${kind}:${hasDetail}:${vertexGlow}:${bindings.map(([name]) => name).join(',')}`;
    material.customProgramCacheKey = () => key;
    const bakedSum = {value: sum.texture};
    const bakedDetail = {value: detail};
    const bakedSize = {value: new THREE.Vector2(manifest.page, manifest.pages)};
    material.onBeforeCompile = shader => {
        for (const [name, {uniforms, patch}] of bindings) {
            Object.assign(shader.uniforms, uniforms);
            if (weather.test(name)) patchBakedWeather(shader, patch);
            else patch?.(shader);
        }
        shader.uniforms.bakedSum = bakedSum;
        if (hasDetail) shader.uniforms.bakedDetail = bakedDetail;
        if (!surface) shader.uniforms.bakedSize = bakedSize;
        const glowVarying = vertexGlow ? 'varying vec3 vBakedGlow;\n' : '';
        const glow = vertexGlow ? ' + vBakedGlow' : '';
        shader.vertexShader = glowVarying + (vertexGlow ? 'attribute vec3 bakedGlow;\n' : '') +
            (surface ? surfaceVertex : modelVertex) + shader.vertexShader
            .replace('#include <begin_vertex>', `#include <begin_vertex>
                ${vertexGlow ? 'vBakedGlow = bakedGlow;' : ''}
                ${surface ? 'vBakedUv = uv3; vBakedPage = lmLightPage;' : modelRead}`);
        shader.fragmentShader = glowVarying +
            (surface ? surfaceFragment : 'varying vec3 vBakedLight;\n') +
            (hasDetail ? 'uniform highp sampler2DArray bakedDetail;\n' : '') + shader.fragmentShader
                .replace('vec3 outgoingLight = reflectedLight.indirectDiffuse;', surface
                    ? `${surfaceRead(hasDetail)}\nvec3 outgoingLight = diffuseColor.rgb * bakedLight${glow};`
                    : `vec3 outgoingLight = diffuseColor.rgb * vBakedLight${glow};`);
    };
    ownEnvironmentBindings(material, bindings);
    return material;
}
