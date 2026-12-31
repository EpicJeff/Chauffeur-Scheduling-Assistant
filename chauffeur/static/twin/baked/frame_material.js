import * as THREE from 'three';
import {environmentBindings, ownEnvironmentBindings} from '../sky/stage_haze.js';
import {patchBakedWeather} from '../sky/weather_surface.js';
import {WAVE_GLSL, FIELD_GLSL, WATER_MIRROR_POWER, waterLookUniforms} from '../effects/water_surface.js';
import {tableCapacityFor} from './place_table.js';

const weather = /^weather-surface-(solid|lawn|roof)-1$/;
const plainBindings = new Set(['stage-haze-1', 'season-lawn-1']);
const cookInputs = new WeakMap();
export const bakedMaterialInputs = material => cookInputs.get(material) ?? null;

export function frameBindings(source) {
    const {bindings} = environmentBindings(source);
    return [...bindings].filter(([name]) => plainBindings.has(name) || weather.test(name));
}

// =========================================================================
// Map sampling & surface classification: richKind(material, geometry)
// =========================================================================

const texturePixelsCache = new WeakMap();
const textureWholeStatsCache = new WeakMap();
const geoMapStatsCache = new WeakMap();
let sampleCanvas = null;
let sampleCtx = null;

function wrapCoord(v, mode) {
    if (mode === THREE.RepeatWrapping) {
        const f = v - Math.floor(v);
        return f < 0 ? f + 1 : f;
    }
    if (mode === THREE.MirroredRepeatWrapping) {
        const p = Math.floor(v);
        const f = v - p;
        return (p & 1) ? 1 - f : f;
    }
    return Math.max(0, Math.min(1, v));
}

function getTexturePixels(texture, maxDim = 256) {
    if (!texture) return null;
    const cached = texturePixelsCache.get(texture);
    if (cached && cached.version === texture.version) return cached.src;
    const img = texture.image;
    if (!img) return null;
    let src = null;
    if (img.data && img.width > 0 && img.height > 0) {
        const pixels = img.data;
        const width = img.width, height = img.height;
        const stride = Math.max(1, Math.round(pixels.length / (width * height)));
        const scale = pixels instanceof Float32Array ? 1 : pixels instanceof Uint16Array ? 1 / 65535 : 1 / 255;
        src = {pixels, width, height, stride, scale, isCanvas: false};
    } else if ((img.width > 0 || img.naturalWidth > 0) && typeof document !== 'undefined') {
        try {
            const natW = img.naturalWidth || img.width;
            const natH = img.naturalHeight || img.height;
            const w = Math.max(1, Math.min(maxDim, natW));
            const h = Math.max(1, Math.min(maxDim, natH));
            if (!sampleCanvas) {
                sampleCanvas = typeof OffscreenCanvas !== 'undefined'
                    ? new OffscreenCanvas(w, h)
                    : document.createElement('canvas');
                sampleCtx = sampleCanvas.getContext('2d', {willReadFrequently: true});
            }
            if (sampleCtx) {
                if (sampleCanvas.width !== w) sampleCanvas.width = w;
                if (sampleCanvas.height !== h) sampleCanvas.height = h;
                sampleCtx.clearRect(0, 0, w, h);
                sampleCtx.drawImage(img, 0, 0, w, h);
                src = {pixels: sampleCtx.getImageData(0, 0, w, h).data, width: w, height: h, stride: 4, scale: 1 / 255, isCanvas: true};
            }
        } catch {
            return null;
        }
    }
    if (src) texturePixelsCache.set(texture, {version: texture.version, src});
    return src;
}

function statsFromSums(sum, sumSq, n) {
    const chan = c => {
        const mean = sum[c] / n;
        const variance = Math.max(0, sumSq[c] / n - mean * mean);
        return {mean, std: Math.sqrt(variance)};
    };
    return {r: chan(0), g: chan(1), b: chan(2)};
}

function sampleTextureStats(texture, geometry = null) {
    if (!texture) return null;
    const uvName = texture.channel ? `uv${texture.channel}` : 'uv';
    const uvAttr = geometry?.attributes?.[uvName];
    const posAttr = geometry?.attributes?.position;
    const totalCount = geometry ? (geometry.index?.count ?? posAttr?.count ?? 0) : 0;
    const rangeStart = geometry?.drawRange?.start ?? 0;
    const rangeCount = geometry ? Math.min(totalCount - rangeStart, geometry.drawRange?.count ?? totalCount) : 0;

    // Area-weighted UV sampling over the geometry's used triangles (handles shared atlases).
    if (uvAttr && posAttr && rangeCount >= 3) {
        let byTex = geoMapStatsCache.get(geometry);
        const entry = byTex?.get(texture);
        if (entry && entry.texVer === texture.version && entry.uvVer === uvAttr.version
            && entry.start === rangeStart && entry.count === rangeCount) {
            return entry.stats;
        }
        const src = getTexturePixels(texture, 256);
        if (!src) return null;
        if (texture.matrixAutoUpdate) texture.updateMatrix();
        const m = texture.matrix.elements;
        const idxAttr = geometry.index;
        const triCount = Math.floor(rangeCount / 3);
        const cumArea = new Float64Array(triCount);
        let totalArea = 0;
        for (let t = 0; t < triCount; t++) {
            const c0 = rangeStart + t * 3;
            const i0 = idxAttr ? idxAttr.getX(c0) : c0;
            const i1 = idxAttr ? idxAttr.getX(c0 + 1) : c0 + 1;
            const i2 = idxAttr ? idxAttr.getX(c0 + 2) : c0 + 2;
            const ax = posAttr.getX(i1) - posAttr.getX(i0);
            const ay = posAttr.getY(i1) - posAttr.getY(i0);
            const az = posAttr.getZ(i1) - posAttr.getZ(i0);
            const bx = posAttr.getX(i2) - posAttr.getX(i0);
            const by = posAttr.getY(i2) - posAttr.getY(i0);
            const bz = posAttr.getZ(i2) - posAttr.getZ(i0);
            const cx = ay * bz - az * by, cy = az * bx - ax * bz, cz = ax * by - ay * bx;
            totalArea += 0.5 * Math.hypot(cx, cy, cz);
            cumArea[t] = totalArea;
        }
        const sampleCount = Math.min(256, Math.max(16, triCount));
        const sum = [0, 0, 0], sumSq = [0, 0, 0];
        const {pixels, width, height, stride, scale, isCanvas} = src;
        const flip = isCanvas ? (texture.flipY !== false) : Boolean(texture.flipY);
        let triCursor = 0;
        for (let k = 0; k < sampleCount; k++) {
            let t;
            if (totalArea > 1e-12) {
                const target = (k + 0.5) * totalArea / sampleCount;
                while (triCursor + 1 < triCount && cumArea[triCursor] < target) triCursor++;
                t = triCursor;
            } else {
                t = Math.min(triCount - 1, Math.floor((k + 0.5) * triCount / sampleCount));
            }
            const c0 = rangeStart + t * 3;
            const i0 = idxAttr ? idxAttr.getX(c0) : c0;
            const i1 = idxAttr ? idxAttr.getX(c0 + 1) : c0 + 1;
            const i2 = idxAttr ? idxAttr.getX(c0 + 2) : c0 + 2;
            let r1 = ((k + 0.5) * 0.6180339887498949) % 1;
            let r2 = ((k + 0.5) * 0.3819660112501051) % 1;
            if (r1 + r2 > 1) { r1 = 1 - r1; r2 = 1 - r2; }
            const b0 = 1 - r1 - r2;
            const u0 = b0 * uvAttr.getX(i0) + r1 * uvAttr.getX(i1) + r2 * uvAttr.getX(i2);
            const v0 = b0 * uvAttr.getY(i0) + r1 * uvAttr.getY(i1) + r2 * uvAttr.getY(i2);
            const tu = wrapCoord(m[0] * u0 + m[3] * v0 + m[6], texture.wrapS);
            const tv = wrapCoord(m[1] * u0 + m[4] * v0 + m[7], texture.wrapT);
            const px = Math.min(width - 1, Math.max(0, Math.floor(tu * width)));
            const py = Math.min(height - 1, Math.max(0, Math.floor((flip ? 1 - tv : tv) * height)));
            const base = (py * width + px) * stride;
            for (let c = 0; c < 3; c++) {
                const v = Math.max(0, Math.min(1, pixels[base + Math.min(c, stride - 1)] * scale));
                sum[c] += v;
                sumSq[c] += v * v;
            }
        }
        const stats = statsFromSums(sum, sumSq, sampleCount);
        if (!byTex) { byTex = new WeakMap(); geoMapStatsCache.set(geometry, byTex); }
        byTex.set(texture, {texVer: texture.version, uvVer: uvAttr.version, start: rangeStart, count: rangeCount, stats});
        return stats;
    }

    const cached = textureWholeStatsCache.get(texture);
    if (cached && cached.version === texture.version) return cached.stats;
    const src = getTexturePixels(texture, 64);
    if (!src) return null;
    const {pixels, width, height, stride, scale} = src;
    const gridX = Math.min(16, width);
    const gridY = Math.min(16, height);
    const n = gridX * gridY;
    const sum = [0, 0, 0], sumSq = [0, 0, 0];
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
    const stats = statsFromSums(sum, sumSq, n);
    textureWholeStatsCache.set(texture, {version: texture.version, stats});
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
    const roughStats = sampleTextureStats(material.roughnessMap, geometry);
    const metalStats = sampleTextureStats(material.metalnessMap, geometry);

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

const standalonePackedOrmCache = new WeakMap();

function uvMatrixOf(tex) {
    if (!tex) return new THREE.Matrix3();
    if (tex.matrixAutoUpdate) tex.updateMatrix();
    return tex.matrix.clone();
}

function canPackRoughMetal(roughTex, metalTex) {
    if (!roughTex || !metalTex) return false;
    if ((roughTex.channel || 0) !== (metalTex.channel || 0)) return false;
    if (roughTex.wrapS !== metalTex.wrapS || roughTex.wrapT !== metalTex.wrapT) return false;
    if (Boolean(roughTex.flipY) !== Boolean(metalTex.flipY)) return false;
    if (roughTex.matrixAutoUpdate) roughTex.updateMatrix();
    if (metalTex.matrixAutoUpdate) metalTex.updateMatrix();
    return roughTex.matrix.equals(metalTex.matrix);
}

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

function acquirePackedOrm(roughTex, metalTex, ownerCache) {
    const cache = ownerCache || standalonePackedOrmCache;
    let byMetal = cache.get(roughTex);
    const existing = byMetal?.get(metalTex);
    if (existing && !existing.disposed && existing.refs > 0
        && existing.roughVer === roughTex.version && existing.metalVer === metalTex.version) {
        existing.refs++;
        return existing;
    }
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
    packed.channel = roughTex.channel || 0;
    packed.wrapS = roughTex.wrapS;
    packed.wrapT = roughTex.wrapT;
    packed.flipY = roughTex.flipY;
    packed.matrixAutoUpdate = roughTex.matrixAutoUpdate;
    if (roughTex.matrixAutoUpdate) {
        packed.repeat.copy(roughTex.repeat);
        packed.offset.copy(roughTex.offset);
        packed.rotation = roughTex.rotation;
        packed.center.copy(roughTex.center);
        packed.updateMatrix();
    } else {
        packed.matrix.copy(roughTex.matrix);
    }
    packed.minFilter = THREE.LinearMipmapLinearFilter;
    packed.magFilter = THREE.LinearFilter;
    packed.generateMipmaps = true;
    packed.needsUpdate = true;

    if (!byMetal) {
        byMetal = ownerCache ? new Map() : new WeakMap();
        cache.set(roughTex, byMetal);
    }
    const entry = {
        texture: packed,
        roughVer: roughTex.version,
        metalVer: metalTex.version,
        refs: 1,
        disposed: false,
        release() {
            this.refs--;
            if (this.refs <= 0 && !this.disposed) {
                this.disposed = true;
                this.texture.dispose();
                if (byMetal.get(metalTex) === this) byMetal.delete(metalTex);
            }
        },
    };
    byMetal.set(metalTex, entry);
    return entry;
}

function richReflGlsl(tableCap) {
    return `
uniform highp sampler2DArray bakedRefl;
uniform float bakedReflMaxLod;
uniform float bakedReflSize;
uniform int bakedPlaceCount;
layout(std140) uniform BakedPlaces {
    vec4 bakedPlaceCentre[${tableCap}];
    vec4 bakedPlaceMin[${tableCap}];
    vec4 bakedPlaceMax[${tableCap}];
    vec4 bakedPlaceAvg[${tableCap}];
};
uniform float bakedCaptureMode;
uniform vec3 bakedSunDir;
uniform vec3 bakedSunRgb;
uniform vec3 bakedSkyFillLum;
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
        for (int i = 1; i < ${tableCap}; i++) {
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
    if (idx > 0 && bakedPlaceCentre[idx].w < -0.5 && bakedPlaceAvg[idx].w >= 0.0) idx = 0;
    return idx;
}

vec3 richBoxProject(vec3 dir, vec3 worldPos, int idx) {
    vec3 pMin = bakedPlaceMin[idx].xyz;
    vec3 pMax = bakedPlaceMax[idx].xyz;
    vec3 pC = bakedPlaceCentre[idx].xyz;
    vec3 safeDir = mix(vec3(-0.00001), vec3(0.00001), step(vec3(0.0), dir));
    safeDir = mix(safeDir, dir, step(vec3(0.00001), abs(dir)));
    vec3 t0 = (pMin - worldPos) / safeDir;
    vec3 t1 = (pMax - worldPos) / safeDir;
    vec3 nearFace = min(t0, t1);
    vec3 farFace = max(t0, t1);
    float tEnter = max(max(nearFace.x, nearFace.y), nearFace.z);
    float tExit = min(min(farFace.x, farFace.y), farFace.z);
    if (tExit <= max(tEnter, 0.0)) return normalize(dir);
    vec3 proj = worldPos + dir * tExit - pC;
    float len2 = dot(proj, proj);
    return len2 > 1e-10 ? proj * inversesqrt(len2) : normalize(dir);
}

// Optical surfaces have no light-chart sampler. Reuse the frame's current
// hemisphere luminance, with the same small ambient floor as glass already uses.
vec3 richFlatAmbient(vec3 dir, int idx) {
    if (idx > 0) return bakedPlaceAvg[idx].rgb;
    float fill = dir.y >= 0.0
        ? mix(bakedSkyFillLum.y, bakedSkyFillLum.x, clamp(dir.y, 0.0, 1.0))
        : mix(bakedSkyFillLum.y, bakedSkyFillLum.z, clamp(-dir.y, 0.0, 1.0));
    return vec3(max(fill, 0.02));
}

vec3 richSampleOct(vec3 dir, float roughness, int idx) {
    float layer = bakedPlaceCentre[idx].w;
    if (layer < -0.5) return bakedPlaceAvg[idx].w < 0.0 ? richFlatAmbient(dir, idx) : vec3(0.0);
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
    vec3 c0 = textureLod(bakedRefl, vec3(uv0, layer), lod0).rgb;
    vec3 c1 = textureLod(bakedRefl, vec3(uv1, layer), lod1).rgb;
    return mix(c0, c1, frac);
}

vec3 richPlaceAvg(int idx) {
    if (bakedPlaceCentre[idx].w < -0.5) return bakedPlaceAvg[idx].w < 0.0 ? richFlatAmbient(vec3(0.0, 1.0, 0.0), idx) : vec3(0.0);
    return bakedPlaceAvg[idx].rgb;
}

vec2 richEnvBRDF(float roughness, float ndotv) {
    const vec4 c0 = vec4(-1.0, -0.0275, -0.572, 0.022);
    const vec4 c1 = vec4( 1.0,  0.0425,  1.04, -0.04);
    vec4 r = roughness * c0 + c1;
    float a004 = min(r.x * r.x, exp2(-9.28 * ndotv)) * r.x + r.y;
    return vec2(-1.04, 1.04) * a004 + r.zw;
}
`;
}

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

function uvAttrOf(tex) {
    const c = tex?.channel || 0;
    return c > 0 ? `uv${c}` : 'uv';
}

function buildRichMaterial(source, {sum, manifest, kind, vertexGlow, rich, reflections, packedCache = null, tableCapacity = null, placeGroup = null}) {
    const isGlass = rich === 'glass';
    const isWater = rich === 'water';
    const isMirror = rich === 'mirror';
    const needsLight = !isGlass && !isWater;
    const surface = kind === 'surface';
    const bindings = frameBindings(source);
    const tableCap = tableCapacity
        || reflections?.tableCapacity
        || tableCapacityFor(reflections?.uniforms?.bakedPlaceCentre?.value?.length || 1);

    // Resolve roughness/metalness/normal maps while staying strictly <= 5 texture units total.
    const baseMap = !isWater ? source.map : null;
    const baseAlpha = (!isWater && !isGlass) ? source.alphaMap : null;
    let normalMap = (!isWater && source.normalMap) ? source.normalMap : null;
    let roughMap = (!isWater && !isGlass && !isMirror && source.roughnessMap) ? source.roughnessMap : null;
    let metalMap = (!isWater && !isGlass && !isMirror && source.metalnessMap) ? source.metalnessMap : null;
    let ormMap = null;
    let packedEntry = null;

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

    if (countUnits() > 5 && roughMap && metalMap && canPackRoughMetal(roughMap, metalMap)) {
        const entry = acquirePackedOrm(roughMap, metalMap, packedCache);
        if (entry) {
            packedEntry = entry;
            ormMap = entry.texture;
            roughMap = null;
            metalMap = null;
        }
    }
    if (countUnits() > 5 && normalMap) normalMap = null;
    if (countUnits() > 5 && metalMap) metalMap = null;
    const textureUnits = countUnits();
    if (textureUnits > 5) {
        packedEntry?.release();
        throw new Error(`Rich baked material exceeds 5 texture units (${textureUnits})`);
    }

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
    const activePlaceGroup = placeGroup || reflections?.placeGroup || null;
    if (activePlaceGroup) material.uniformsGroups = [activePlaceGroup];
    material.userData = {
        bakedFrame: kind,
        bakedRich: rich,
        textureUnits,
        viewingOpaque: source.userData.viewingOpaque,
    };

    if (packedEntry) {
        let released = false;
        material.addEventListener('dispose', () => {
            if (released) return;
            released = true;
            packedEntry.release();
        });
    }

    const normCh = normalMap ? (normalMap.channel || 0) : '-';
    const ormCh = (ormMap || roughMap) ? ((ormMap || roughMap).channel || 0) : '-';
    const metCh = metalMap ? (metalMap.channel || 0) : '-';
    const rmMode = ormMap ? 'orm' : (roughMap && metalMap ? 'rm' : roughMap ? 'r' : metalMap ? 'm' : 'f');
    const key = `baked-rich-2:${kind}:${rich}:${vertexGlow}:${!!normalMap}:${rmMode}:uv${normCh},${ormCh},${metCh}:cap${tableCap}:${hasWaterRipples}:${hasWaterField}:${bindings.map(([name]) => name).join(',')}`;
    material.customProgramCacheKey = () => key;

    const bakedSum = {value: sum?.texture ?? null};
    const bakedSize = {value: new THREE.Vector2(manifest?.page || 1024, manifest?.pages || 0)};
    const uRoughness = {value: Number.isFinite(source.roughness) ? source.roughness : 0.5};
    const uMetalness = {value: Number.isFinite(source.metalness) ? source.metalness : 0};
    const uNormalScale = {value: source.normalScale ? source.normalScale.clone() : new THREE.Vector2(1, 1)};
    const authoredOpacity = Number.isFinite(source.userData?.paneBaseOpacity)
        ? source.userData.paneBaseOpacity
        : Number.isFinite(source.userData?.baseOpacity)
            ? source.userData.baseOpacity
            : source.opacity;
    const uPaneBaseOpacity = {value: Math.max(0.0001, authoredOpacity)};
    const uNormalUvMat = {value: uvMatrixOf(normalMap)};
    const uOrmUvMat = {value: uvMatrixOf(ormMap || roughMap)};
    const uMetalUvMat = {value: uvMatrixOf(metalMap)};

    const extraUvChannels = new Set();
    for (const tex of [normalMap, ormMap, roughMap, metalMap]) {
        const c = tex?.channel || 0;
        if (c > 0 && !(needsLight && surface && c === 3)) extraUvChannels.add(c);
    }
    const extraUvAttrDecls = [...extraUvChannels].sort((a, b) => a - b)
        .map(c => `#ifndef USE_UV${c}\nattribute vec2 uv${c};\n#endif\n`).join('');

    const reflGlsl = richReflGlsl(tableCap);

    material.onBeforeCompile = shader => {
        for (const [name, {uniforms, patch}] of bindings) {
            Object.assign(shader.uniforms, uniforms);
            if (weather.test(name)) patchBakedWeather(shader, patch);
            else patch?.(shader);
        }
        if (reflections?.uniforms) {
            for (const [uKey, uVal] of Object.entries(reflections.uniforms)) {
                if (uKey === 'bakedPlaceCentre' || uKey === 'bakedPlaceMin'
                    || uKey === 'bakedPlaceMax' || uKey === 'bakedPlaceAvg') continue;
                shader.uniforms[uKey] = uVal;
            }
        }
        if (!shader.uniforms.bakedSkyFillLum) shader.uniforms.bakedSkyFillLum = {value: new THREE.Vector3(0, 0, 0)};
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
            shader.uniforms.waterBaseOpacity = {value: Math.max(0.0001, authoredOpacity)};
        }

        const glowVarying = needsLight && vertexGlow ? 'varying vec3 vBakedGlow;\n' : '';
        const glowExpr = needsLight && vertexGlow ? ' + vBakedGlow' : '';
        const uvDeclsVert = extraUvAttrDecls + [
            normalMap ? 'uniform mat3 uRichNormalUvMat;\nvarying vec2 vRichNormalUv;\n' : '',
            (ormMap || roughMap) ? 'uniform mat3 uRichOrmUvMat;\nvarying vec2 vRichOrmUv;\n' : '',
            metalMap ? 'uniform mat3 uRichMetalUvMat;\nvarying vec2 vRichMetalUv;\n' : '',
        ].join('');
        const uvAssignVert = [
            normalMap ? `vRichNormalUv = (uRichNormalUvMat * vec3(${uvAttrOf(normalMap)}, 1.0)).xy;\n` : '',
            (ormMap || roughMap) ? `vRichOrmUv = (uRichOrmUvMat * vec3(${uvAttrOf(ormMap || roughMap)}, 1.0)).xy;\n` : '',
            metalMap ? `vRichMetalUv = (uRichMetalUvMat * vec3(${uvAttrOf(metalMap)}, 1.0)).xy;\n` : '',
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
                        vec3 richViewNormal = normalMatrix * objectNormal;
                    #else
                        vec3 richViewNormal = normalMatrix * normal;
                    #endif
                    vRichWorldNormal = transformNormalByInverseViewMatrix(richViewNormal, viewMatrix);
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
            shader.fragmentShader = reflGlsl + rmFragDecl + waterHead + shader.fragmentShader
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
                    float waterCover = clamp(max(waterFresnel, waterFoam) * waterFade, 0.0, 1.0);
                    vec3 waterOut = outgoingLight * waterFade;
                    gl_FragColor = vec4(waterCover > 0.0001 ? waterOut / waterCover : vec3(0.0), waterCover);
                `);
        } else if (isGlass) {
            shader.fragmentShader = reflGlsl + rmFragDecl + 'uniform float uPaneBaseOpacity;\n' + shader.fragmentShader
                .replace('vec3 outgoingLight = reflectedLight.indirectDiffuse;', `
                    vec3 richN = normalize(vRichWorldNormal) * (gl_FrontFacing ? 1.0 : -1.0);
                    ${normalMap ? 'richN = richPerturbNormal(richN, vRichWorldPos, vRichNormalUv);' : ''}
                    vec3 richV = normalize(cameraPosition - vRichWorldPos);
                    int placeIdx = richResolvePlace(vRichWorldPos, richN);
                    vec3 richR = reflect(-richV, richN);
                    vec3 boxDir = richBoxProject(richR, vRichWorldPos, placeIdx);
                    float paneFresnel = 0.1 + 0.9 * pow(1.0 - abs(dot(richN, richV)), 5.0);
                    vec3 paneRefl = richSampleOct(boxDir, clamp(uRichRoughness, 0.02, 0.25), placeIdx) * paneFresnel;
                    // richPlaceAvg is the room's true spherical average reflected radiance (albedo * irradiance).
                    // Use neutral room luminance for indoor glass ambient so brown floors do not warm-tint
                    // pale blue glass cabinets while paneRefl still reflects the true room colors.
                    vec3 placeAvg = richPlaceAvg(placeIdx);
                    float placeLum = dot(placeAvg, vec3(0.2126, 0.7152, 0.0722));
                    vec3 paneIrr = placeIdx > 0
                        ? vec3(placeLum) * 0.80
                        : mix(vec3(placeLum), placeAvg, 0.35) * 0.9;
                    vec3 paneAmbient = max(paneIrr, vec3(0.02));
                    vec3 outgoingLight = diffuseColor.rgb * paneAmbient;
                `)
                .replace('#include <opaque_fragment>', `
                    float paneFade = uPaneBaseOpacity > 0.00001 ? clamp(opacity / uPaneBaseOpacity, 0.0, 1.0) : 1.0;
                    float paneCover = clamp(diffuseColor.a + (paneFade - diffuseColor.a) * paneFresnel, 0.0, 1.0);
                    vec3 paneLight = outgoingLight * diffuseColor.a + paneRefl * paneFade;
                    gl_FragColor = vec4(paneCover > 0.0001 ? paneLight / paneCover : vec3(0.0), paneCover);
                `);
        } else {
            const rmRead = ormMap
                ? `vec3 ormSample = texture2D(uRichOrmMap, vRichOrmUv).rgb;
                   float richRough = clamp(uRichRoughness * ormSample.g, 0.02, 1.0);
                   float richMetal = clamp(uRichMetalness * ormSample.b, 0.0, 1.0);`
                : `float richRough = clamp(uRichRoughness${roughMap ? ' * texture2D(uRichRoughMap, vRichOrmUv).g' : ''}, 0.02, 1.0);
                   float richMetal = clamp(uRichMetalness${metalMap ? ' * texture2D(uRichMetalMap, vRichMetalUv).b' : ''}, 0.0, 1.0);`;
            const lightEval = surface ? surfaceRead(false) : 'vec3 bakedLight = vBakedLight;';
            shader.fragmentShader = glowVarying + lightFragDecl + reflGlsl + rmFragDecl + shader.fragmentShader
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
                        // A pure metal has no diffuse term. Its missing-picture fallback must
                        // therefore use the live surface irradiance in the specular term too.
                        bool flatPlace = bakedPlaceCentre[placeIdx].w < -0.5 && bakedPlaceAvg[placeIdx].w < 0.0;
                        vec3 envRefl = flatPlace ? max(bakedLight, vec3(0.0)) : richSampleOct(boxDir, ${isMirror ? 'min(richRough, 0.04)' : 'richRough'}, placeIdx);
                        vec2 ab = richEnvBRDF(richRough, ndotv);
                        vec3 f0 = mix(vec3(0.04), diffuseColor.rgb, richMetal);
                        vec3 specBrdf = f0 * ab.x + ab.y;
                        float dielectricSpec = clamp(0.04 * ab.x + ab.y, 0.0, 1.0);
                        float specOcc = 1.0;
                        float hereLum = dot(bakedLight, vec3(0.2126, 0.7152, 0.0722));
                        ${isMirror ? '' : `
                        vec3 placeAvg = flatPlace ? max(bakedLight, vec3(0.0)) : richPlaceAvg(placeIdx);
                        float placeLum = dot(placeAvg, vec3(0.2126, 0.7152, 0.0722));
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
                                float fillLum = richN.y >= 0.0
                                    ? mix(bakedSkyFillLum.y, bakedSkyFillLum.x, richN.y)
                                    : mix(bakedSkyFillLum.y, bakedSkyFillLum.z, -richN.y);
                                float expectedFill = fillLum > 0.0001 ? fillLum : sunLum * 0.25;
                                float sunVis = smoothstep(0.15, 0.55, (hereLum - expectedFill) / max(sunLum, 0.05));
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
    cookInputs.set(material, {source, kind, rich, vertexGlow, detail: false, tableCapacity: tableCap, ormMap});
    return material;
}

export function bakedMaterial(source, {sum, detail = null, manifest, kind, vertexGlow, rich = null, reflections = null, packedCache = null, tableCapacity = null, placeGroup = null}) {
    if (kind !== 'surface' && kind !== 'model') throw new Error(`Unknown baked material kind ${kind}`);
    if (rich) return buildRichMaterial(source, {sum, manifest, kind, vertexGlow, rich, reflections, packedCache, tableCapacity, placeGroup});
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
    cookInputs.set(material, {source, kind, rich, vertexGlow, detail: hasDetail, tableCapacity, ormMap: null});
    return material;
}
