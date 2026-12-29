import * as THREE from 'three';
import {WebGLArrayRenderTarget} from '../../vendor/three-r187/three.core.js';
import {flatCeilingOn, roomCeilingZ} from '../ceiling_slots.js';
import {programReady} from '../program_links.js';
import {buildingBase, buildingFootprint, groundAt, inPolygon} from '../twin_ground.js';
import {preserveRenderer} from './sum_gpu.js';

const FT = 0.3048;
export const DEFAULT_REFLECTION_SIZE = 128;
export const LIGHT_DEBOUNCE_MS = 500;
export const MAX_LIGHT_WAIT_MS = 5000;
export const WARMUP_LINK_DEADLINE_MS = 20000;
const TABLE_STEP = 32;
const DEFAULT_MAX_UNIFORM_BLOCK_SIZE = 16384;
const BYTES_PER_PLACE_SLOT = 64;
const MAX_AVG_RETRIES = 3;
const GROW_LAYERS_PER_STEP = 8;
const ZERO_AVG = new Float32Array(4);

export function tableCapacityFor(count, maxSlots = Infinity) {
    const limit = Number.isFinite(maxSlots) && maxSlots >= 1 ? Math.floor(maxSlots) : Infinity;
    const wanted = Math.max(1, Math.min(count, limit));
    const stepped = Math.max(TABLE_STEP, Math.ceil(wanted / TABLE_STEP) * TABLE_STEP);
    return Math.min(stepped, limit);
}

const FULLSCREEN_VERTEX = `
precision highp float;
in vec2 position;
void main() {
    gl_Position = vec4(position * 2.0 - 1.0, 0.0, 1.0);
}
`;

const OCT_COMMON_GLSL = `
vec2 octEncode(vec3 n) {
    n /= max(abs(n.x) + abs(n.y) + abs(n.z), 1e-6);
    if (n.z < 0.0) {
        vec2 s = vec2(n.x >= 0.0 ? 1.0 : -1.0, n.y >= 0.0 ? 1.0 : -1.0);
        n.xy = (1.0 - abs(n.yx)) * s;
    }
    return n.xy * 0.5 + 0.5;
}

vec3 octDecodeFolded(vec2 f) {
    if (f.x < -1.0) { f.x = -2.0 - f.x; f.y = -f.y; }
    else if (f.x > 1.0) { f.x = 2.0 - f.x; f.y = -f.y; }
    if (f.y < -1.0) { f.y = -2.0 - f.y; f.x = -f.x; }
    else if (f.y > 1.0) { f.y = 2.0 - f.y; f.x = -f.x; }
    vec3 n = vec3(f.x, f.y, 1.0 - abs(f.x) - abs(f.y));
    float t = max(-n.z, 0.0);
    n.x += n.x >= 0.0 ? -t : t;
    n.y += n.y >= 0.0 ? -t : t;
    return normalize(n);
}

vec2 octUv(vec3 dir, float dim) {
    vec2 oct = octEncode(dir);
    return oct * ((dim - 2.0) / dim) + (1.0 / dim);
}
`;

// Fold a 6-face cube capture into a 1-texel seam-bordered octahedral texture.
const FOLD_FRAGMENT = `
precision highp float;
uniform samplerCube cubeMap;
uniform float dstSize;
out vec4 outColor;
${OCT_COMMON_GLSL}
void main() {
    vec2 f = ((gl_FragCoord.xy - 1.0) / max(dstSize - 2.0, 1.0)) * 2.0 - 1.0;
    vec3 dir = octDecodeFolded(f);
    vec3 color = max(texture(cubeMap, dir).rgb, vec3(0.0));
    outColor = vec4(color, 1.0);
}
`;

// 3D isotropic GGX prefilter blur reading from the previous bordered octahedral mip.
// Every tap projects a 3D unit vector through octUv(), crossing all seams cleanly.
const BLUR_FRAGMENT = `
precision highp float;
uniform sampler2D srcOct;
uniform float srcSize;
uniform float dstSize;
uniform float alpha2;
out vec4 outColor;
${OCT_COMMON_GLSL}

void sampleRing(vec3 N, vec3 T, vec3 B, float u, int count, float phase, inout vec3 acc, inout float wSum) {
    float cosTheta = sqrt(max(0.0, (1.0 - u) / (1.0 + (alpha2 - 1.0) * u)));
    float sinTheta = sqrt(max(0.0, 1.0 - cosTheta * cosTheta));
    float stepPhi = 6.28318530718 / float(count);
    for (int i = 0; i < 16; i++) {
        if (i >= count) break;
        float phi = (float(i) + phase) * stepPhi;
        vec3 H = T * (cos(phi) * sinTheta) + B * (sin(phi) * sinTheta) + N * cosTheta;
        vec3 L = normalize(2.0 * dot(N, H) * H - N);
        float ndotl = max(dot(N, L), 0.0);
        if (ndotl > 0.001) {
            vec3 c = texture(srcOct, octUv(L, srcSize)).rgb;
            acc += c * ndotl;
            wSum += ndotl;
        }
    }
}

void main() {
    vec2 f = ((gl_FragCoord.xy - 1.0) / max(dstSize - 2.0, 1.0)) * 2.0 - 1.0;
    vec3 N = octDecodeFolded(f);
    vec3 up = abs(N.y) < 0.999 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);
    vec3 T = normalize(cross(up, N));
    vec3 B = cross(N, T);

    vec3 acc = texture(srcOct, octUv(N, srcSize)).rgb;
    float wSum = 1.0;
    sampleRing(N, T, B, 0.25, 8, 0.0, acc, wSum);
    sampleRing(N, T, B, 0.58, 12, 0.5, acc, wSum);
    sampleRing(N, T, B, 0.85, 16, 0.25, acc, wSum);
    outColor = vec4(max(acc / max(wSum, 1e-5), vec3(0.0)), 1.0);
}
`;

// Copy one staging mip into a destination 2D texture array layer.
const COPY_FRAGMENT = `
precision highp float;
uniform sampler2D srcOct;
out vec4 outColor;
void main() {
    outColor = texelFetch(srcOct, ivec2(gl_FragCoord.xy), 0);
}
`;

// True uniform spherical average over 64 Fibonacci-sphere directions into a 1x1 target.
const AVG_FRAGMENT = `
precision highp float;
uniform sampler2D srcOct;
uniform float srcSize;
out vec4 outColor;
${OCT_COMMON_GLSL}
void main() {
    const int N = 64;
    const float GOLDEN_ANGLE = 2.399963229728653;
    vec3 acc = vec3(0.0);
    for (int i = 0; i < N; i++) {
        float y = 1.0 - (float(i) + 0.5) * (2.0 / float(N));
        float r = sqrt(max(0.0, 1.0 - y * y));
        float phi = float(i) * GOLDEN_ANGLE;
        vec3 dir = vec3(cos(phi) * r, y, sin(phi) * r);
        acc += max(texture(srcOct, octUv(dir, srcSize)).rgb, vec3(0.0));
    }
    outColor = vec4(acc / float(N), 1.0);
}
`;

const polyArea = poly => Math.abs(poly.reduce((sum, p, i) => {
    const q = poly[(i + 1) % poly.length];
    return sum + p[0] * q[1] - q[0] * p[1];
}, 0)) / 2;

const polyCentre = poly => [0, 1].map(k =>
    (Math.min(...poly.map(p => p[k])) + Math.max(...poly.map(p => p[k]))) / 2);

function pointInPoly2D(poly, x, z) {
    if (!poly || poly.length < 3) return false;
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
        const xi = poly[i][0], zi = poly[i][1];
        const xj = poly[j][0], zj = poly[j][1];
        if (((zi > z) !== (zj > z)) && (x < (xj - xi) * (z - zi) / (zj - zi) + xi)) inside = !inside;
    }
    return inside;
}

function distToPolyEdgesSq2D(poly, x, z) {
    if (!poly || poly.length < 3) return Infinity;
    let best = Infinity;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
        const ax = poly[j][0], az = poly[j][1];
        const bx = poly[i][0], bz = poly[i][1];
        const dx = bx - ax, dz = bz - az;
        const lenSq = dx * dx + dz * dz;
        const t = lenSq > 1e-12 ? Math.max(0, Math.min(1, ((x - ax) * dx + (z - az) * dz) / lenSq)) : 0;
        const cx = ax + t * dx - x, cz = az + t * dz - z;
        const dSq = cx * cx + cz * cz;
        if (dSq < best) best = dSq;
    }
    return best;
}

function placeForPointIn(list, point, normal = null, {exterior = false} = {}) {
    if (exterior || list.length <= 1) return 0;
    const px = point.x + (normal ? normal.x * 0.05 : 0);
    const py = point.y + (normal ? normal.y * 0.05 : 0);
    const pz = point.z + (normal ? normal.z * 0.05 : 0);
    const eps = 0.025;
    const epsSq = eps * eps;
    let best = 0;
    let bestStrict = false;
    let bestVol = Infinity;
    for (let i = 1; i < list.length; i++) {
        const p = list[i];
        if (py < p.box.min.y - eps || py > p.box.max.y + eps) continue;
        if (px < p.box.min.x - eps || px > p.box.max.x + eps || pz < p.box.min.z - eps || pz > p.box.max.z + eps) continue;
        let strict = true;
        if (p.polygon) {
            strict = pointInPoly2D(p.polygon, px, pz);
            if (!strict && distToPolyEdgesSq2D(p.polygon, px, pz) > epsSq) continue;
        }
        const s = p.box.getSize(new THREE.Vector3());
        const vol = s.x * s.y * s.z;
        if ((strict && !bestStrict) || (strict === bestStrict && vol < bestVol)) {
            bestStrict = strict;
            bestVol = vol;
            best = p.index;
        }
    }
    return best;
}

function buildPlaces(plan, scene) {
    const places = [];
    const footprints = [];
    const roomEntries = [];

    for (const b of plan?.buildings || []) {
        const poly = buildingFootprint(b);
        const angle = (b.rotation || 0) * Math.PI / 180;
        const cos = Math.cos(angle), sin = Math.sin(angle);
        const pos = b.position || [0, 0];
        const toWorldFt = pts => pts.map(([x, y]) => [pos[0] + x * cos - y * sin, pos[1] + x * sin + y * cos]);
        const base = buildingBase(plan, b);
        let bPolyXZ = null;

        if (poly.length) {
            const worldFp = toWorldFt(poly);
            bPolyXZ = worldFp.map(([x, y]) => [x * FT, -y * FT]);
            const allPts = [...worldFp];
            for (const l of b.levels || []) if (l.outline?.length >= 3) allPts.push(...toWorldFt(l.outline));
            for (const porch of b.porches || []) if (porch.polygon?.length >= 3) allPts.push(...toWorldFt(porch.polygon));
            const bx0 = Math.min(...allPts.map(p => p[0])), bx1 = Math.max(...allPts.map(p => p[0]));
            const by0 = Math.min(...allPts.map(p => p[1])), by1 = Math.max(...allPts.map(p => p[1]));
            footprints.push([[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]]);
        }

        for (const room of b.rooms || []) {
            if (['ghost', 'proposal'].includes(room.state) || !(room.polygon?.length >= 3)) continue;
            const level = b.levels?.find(l => l.id === room.level);
            if (!level) continue;
            const worldFt = toWorldFt(room.polygon);
            const floor = base + (level.elevation || 0) + (room.floor_offset_ft || 0);
            const ceiling = base + roomCeilingZ(flatCeilingOn(room) ? room : null, level);
            const polyXZ = worldFt.map(([x, y]) => [x * FT, -y * FT]);
            const box = new THREE.Box3();
            for (const [x, z] of polyXZ) {
                box.expandByPoint(new THREE.Vector3(x, floor * FT, z));
                box.expandByPoint(new THREE.Vector3(x, ceiling * FT, z));
            }
            const centre = box.getCenter(new THREE.Vector3());
            const eyeY = (floor + 5) * FT;
            centre.y = Math.min(box.max.y - 0.2, Math.max(box.min.y + 0.2, eyeY));
            const hasExteriorView = !bPolyXZ || polyXZ.some(([x, z]) => distToPolyEdgesSq2D(bPolyXZ, x, z) <= 0.64);
            roomEntries.push({
                id: `room:${b.id}:${room.id}`,
                kind: 'room',
                buildingId: b.id,
                roomId: room.id,
                centre,
                box,
                polygon: polyXZ,
                area: polyArea(worldFt),
                hasExteriorView,
            });
        }
    }

    // Index 0 is always the yard & sky fallback place.
    const yardBox = new THREE.Box3();
    const lot = plan?.site?.lot;
    if (lot?.length >= 3) {
        yardBox.min.set(Math.min(...lot.map(p => p[0])) * FT, 0, -Math.max(...lot.map(p => p[1])) * FT);
        yardBox.max.set(Math.max(...lot.map(p => p[0])) * FT, 30, -Math.min(...lot.map(p => p[1])) * FT);
    } else if (scene) {
        scene.updateWorldMatrix(true, false);
        scene.traverse(o => {
            if (!o.isMesh || o.layers.isEnabled(31) || !o.geometry) return;
            if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
            if (o.geometry.boundingBox) yardBox.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld));
        });
    }
    if (yardBox.isEmpty()) yardBox.set(new THREE.Vector3(-20, 0, -20), new THREE.Vector3(20, 30, 20));
    yardBox.min.y = Math.min(0, yardBox.min.y);
    yardBox.max.y = Math.max(30, yardBox.max.y + 10);

    let yardCentre;
    const insideBuilding = p => footprints.find(poly => inPolygon(poly, p[0], p[1])) || null;
    if (plan?.site?.pool?.polygon?.length >= 3) {
        const pc = polyCentre(plan.site.pool.polygon);
        const y = (groundAt(plan, pc[0], pc[1]) || 0) * FT + 1.5;
        yardCentre = new THREE.Vector3(pc[0] * FT, y, -pc[1] * FT);
    } else {
        const mid = yardBox.getCenter(new THREE.Vector3());
        let pt = [mid.x / FT, -mid.z / FT];
        if (insideBuilding(pt)) {
            const maxX = yardBox.max.x / FT, minX = yardBox.min.x / FT;
            const maxY = -yardBox.min.z / FT, minY = -yardBox.max.z / FT;
            const candidates = [
                [pt[0], maxY - 4], [pt[0], minY + 4],
                [maxX - 4, pt[1]], [minX + 4, pt[1]],
            ];
            for (const c of candidates) {
                if (!insideBuilding(c)) { pt = c; break; }
            }
        }
        const y = (plan ? groundAt(plan, pt[0], pt[1]) : 0) * FT + 1.5;
        yardCentre = new THREE.Vector3(pt[0] * FT, y, -pt[1] * FT);
    }

    places.push({
        id: 'yard',
        kind: 'yard',
        index: 0,
        slot: 0,
        layer: -1,
        buildingId: null,
        roomId: null,
        centre: yardCentre,
        box: yardBox,
        polygon: null,
        hasExteriorView: true,
        needed: false,
        richBoxes: null,
        fresh: false,
        ready: false,
        avg: new THREE.Vector3(),
        captures: 0,
    });

    for (const room of roomEntries) {
        places.push({
            ...room,
            index: places.length,
            slot: -1,
            layer: -1,
            needed: false,
            richBoxes: null,
            fresh: false,
            ready: false,
            avg: new THREE.Vector3(),
            captures: 0,
        });
    }
    return places;
}

function samePlaceTable(a, b) {
    if (!a || !b || a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) {
        if (a[i].id !== b[i].id || !a[i].centre.equals(b[i].centre) || !a[i].box.equals(b[i].box)) return false;
    }
    return true;
}

function makeTargetOptions(formatInfo) {
    return {
        format: formatInfo.format,
        type: formatInfo.type,
        internalFormat: formatInfo.internalFormat,
        colorSpace: THREE.LinearSRGBColorSpace,
        depthBuffer: false,
        stencilBuffer: false,
        generateMipmaps: false,
        minFilter: THREE.LinearFilter,
        magFilter: THREE.LinearFilter,
    };
}

const FORMAT_R11F = Object.freeze({
    name: 'R11F_G11F_B10F',
    format: THREE.RGBFormat,
    type: THREE.UnsignedInt101111Type,
    internalFormat: 'R11F_G11F_B10F',
    bytesPerTexel: 4,
});

const FORMAT_RGBA16F = Object.freeze({
    name: 'RGBA16F',
    format: THREE.RGBAFormat,
    type: THREE.HalfFloatType,
    internalFormat: 'RGBA16F',
    bytesPerTexel: 8,
});

function createArrayTarget(size, layers, maxLod, formatInfo) {
    const target = new WebGLArrayRenderTarget(size, size, Math.max(2, layers), {
        ...makeTargetOptions(formatInfo),
        minFilter: THREE.LinearMipmapNearestFilter,
        magFilter: THREE.LinearFilter,
        wrapS: THREE.ClampToEdgeWrapping,
        wrapT: THREE.ClampToEdgeWrapping,
    });
    const mipmaps = [];
    for (let level = 0; level <= maxLod; level++) {
        const dim = size >> level;
        mipmaps.push({width: dim, height: dim});
    }
    target.texture.mipmaps = mipmaps;
    return target;
}

function drainGlErrors(gl) {
    if (!gl?.getError || gl.isContextLost?.()) return;
    const noError = gl.NO_ERROR ?? 0;
    for (let i = 0; i < 16; i++) {
        if (gl.getError() === noError) return;
    }
}

function hasGlError(gl) {
    if (!gl?.getError || gl.isContextLost?.()) return false;
    return gl.getError() !== (gl.NO_ERROR ?? 0);
}

function hasValidFramebufferHandle(fb, level = 0) {
    if (!fb) return false;
    if (Array.isArray(fb)) {
        const entry = fb[level];
        if (Array.isArray(entry)) return Boolean(entry[0]);
        return Boolean(entry);
    }
    return true;
}

function checkFormatComplete(renderer, size, layers, maxLod, formatInfo) {
    const gl = renderer?.getContext?.();
    if (!gl) return {ok: true, target: createArrayTarget(size, layers, maxLod, formatInfo)};
    if (gl.isContextLost?.()) return {ok: false, target: null};
    if (!gl.getExtension?.('EXT_color_buffer_float')) return {ok: false, target: null};
    const target = createArrayTarget(size, layers, maxLod, formatInfo);
    const hasProps = typeof renderer.properties?.get === 'function';
    let ok = false;
    try {
        ok = preserveRenderer(renderer, {queryScissor: false})(() => {
            drainGlErrors(gl);
            renderer.setRenderTarget(target, 0, 0);
            if (gl.isContextLost?.()) return false;
            if (hasProps) {
                const tex = renderer.properties.get(target.texture)?.__webglTexture ?? null;
                const fb = renderer.properties.get(target)?.__webglFramebuffer ?? null;
                if (!tex || !hasValidFramebufferHandle(fb, 0)) return false;
            }
            if (gl.checkFramebufferStatus && gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) {
                return false;
            }
            if (maxLod >= 1) {
                renderer.setRenderTarget(target, 0, 1);
                if (gl.isContextLost?.()) return false;
                if (hasProps) {
                    const fb = renderer.properties.get(target)?.__webglFramebuffer ?? null;
                    if (!hasValidFramebufferHandle(fb, 1)) return false;
                }
                if (gl.checkFramebufferStatus && gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) {
                    return false;
                }
            }
            if (hasGlError(gl)) return false;
            return true;
        });
    } catch {
        ok = false;
    }
    if (!ok) {
        try { target.dispose(); } catch {}
        return {ok: false, target: null};
    }
    return {ok: true, target};
}

function makePlaceUniformsGroup(cap) {
    const centre = Array.from({length: cap}, () => new THREE.Vector4(0, 0, 0, -1));
    const min = Array.from({length: cap}, () => new THREE.Vector4());
    const max = Array.from({length: cap}, () => new THREE.Vector4());
    const avg = Array.from({length: cap}, () => new THREE.Vector4());
    const group = new THREE.UniformsGroup();
    group.setName('BakedPlaces');
    group.setUsage(THREE.DynamicDrawUsage);
    group.add(new THREE.Uniform(centre));
    group.add(new THREE.Uniform(min));
    group.add(new THREE.Uniform(max));
    group.add(new THREE.Uniform(avg));
    let refs = 1;
    let groupDisposed = false;
    const handle = {
        group, centre, min, max, avg, capacity: cap,
        retain() {
            if (groupDisposed) return null;
            refs++;
            return handle;
        },
        release() {
            if (groupDisposed) return;
            refs--;
            if (refs <= 0) {
                groupDisposed = true;
                group.dispose();
            }
        },
    };
    return handle;
}

function validAvgSample(buf) {
    if (!buf || buf.length < 4) return false;
    const r = buf[0], g = buf[1], b = buf[2], a = buf[3];
    if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b) || !Number.isFinite(a)) return false;
    if (r < 0 || g < 0 || b < 0) return false;
    return Math.abs(a - 1.0) < 0.05;
}

function mipBytes(size, maxLod, bytesPerTexel) {
    let texels = 0;
    for (let level = 0; level <= maxLod; level++) {
        const d = size >> level;
        texels += d * d;
    }
    return texels * bytesPerTexel;
}

function isExcludedFromCapture(o) {
    const d = o.userData || {};
    if (o.isSprite || o.isPoints || o.isLine || o.isHelper || o.layers?.isEnabled?.(31)) return true;
    if (d.mobileRobot || d.twinMower || d.person || d.avatar) return true;
    if (d.fireFlame || d.fireSmoke || d.effectFixture || d.effectFixtures) return true;
    if (d.reflectionExclude || d.preview || d.aimHandle || d.ghost || d.pendingImport || d.kind === 'sheet') return true;
    if (String(o.name ?? '').startsWith('editor-')) return true;
    if (o.material) {
        const mats = Array.isArray(o.material) ? o.material : [o.material];
        for (const m of mats) {
            if (!m) continue;
            const md = m.userData || {};
            if (md.bakedRich === 'glass' || md.bakedRich === 'mirror' || md.bakedRich === 'water') return true;
            if (md.waterSurface || md.litWater) return true;
            if (md.reflection && md.reflection.kind !== 'ground') return true;
            if (m.name === 'glass' || m.name === 'water' || m.name === 'mirror' || m.name === 'bath-mirror' || m.name === 'sheet' || m.name === 'ghost') return true;
            if (m.depthTest === false) return true;
        }
    }
    return false;
}

const lumaOf = rgb => {
    if (!rgb) return 0;
    const r = rgb.isColor ? rgb.r : (rgb[0] || 0);
    const g = rgb.isColor ? rgb.g : (rgb[1] || 0);
    const b = rgb.isColor ? rgb.b : (rgb[2] || 0);
    return Math.max(0, 0.2126 * r + 0.7152 * g + 0.0722 * b);
};

export function createReflections({
    renderer,
    scene,
    plan = null,
    frame = null,
    sum = null,
    camera = null,
    size = DEFAULT_REFLECTION_SIZE,
    placeLimit = Infinity,
    clock = () => performance.now(),
    sky = () => null,
    uncut = () => null,
} = {}) {
    if (!Number.isInteger(size) || size < 16 || (size & (size - 1)) !== 0) {
        throw new Error(`Reflection size must be a power of two >= 16, got ${size}`);
    }
    if (placeLimit !== Infinity && (!Number.isInteger(placeLimit) || placeLimit < 1)) {
        throw new Error('Reflection placeLimit must be a positive integer or Infinity');
    }
    const limited = Number.isFinite(placeLimit);
    const maxLod = Math.max(1, Math.round(Math.log2(size)) - 2);
    let places = buildPlaces(plan, scene);
    let tablePlaces = [places[0]];
    let overflowPlaces = 0;
    let boundFrame = frame;
    let disposed = false;
    let lost = false;
    let formatInfo = FORMAT_R11F;
    let fallbackUsed = false;

    let arrayTarget = null;
    let cubeTarget = null;
    let stageMips = [];
    let cubeCamera = null;
    let avgTarget = null;
    let avgPbo = null;
    let blitReadFbo = null;
    let blitDrawFbo = null;
    let scratchCubeTarget = null;
    let scratchArrayTarget = null;
    let freeLayers = [];
    let targetGen = 0;
    let contextGen = 0;
    let pendingGrowth = null; // {oldTarget, newTarget, toCopy, cursor}
    let growthDeferred = false;
    let activeJob = null; // {place, stage, index, startMs, dstLayer, targetGen, copying, avgSync, avgPollCount, avgVal, avgFailed, staleDuringPostCube, overdueCapture}

    // Query GL limits once at setup (never during capture steps).
    const glCaps = {maxFragmentUniformVectors: null, maxUniformBlockSize: null, maxArrayTextureLayers: null};
    {
        const gl = renderer?.getContext?.();
        if (gl && !gl.isContextLost?.() && gl.getParameter) {
            if (gl.MAX_FRAGMENT_UNIFORM_VECTORS !== undefined) {
                glCaps.maxFragmentUniformVectors = gl.getParameter(gl.MAX_FRAGMENT_UNIFORM_VECTORS);
            }
            if (gl.MAX_UNIFORM_BLOCK_SIZE !== undefined) {
                glCaps.maxUniformBlockSize = gl.getParameter(gl.MAX_UNIFORM_BLOCK_SIZE);
            }
            if (gl.MAX_ARRAY_TEXTURE_LAYERS !== undefined) {
                glCaps.maxArrayTextureLayers = gl.getParameter(gl.MAX_ARRAY_TEXTURE_LAYERS);
            }
        }
    }
    const effectiveMaxBlockBytes = (Number.isFinite(glCaps.maxUniformBlockSize) && glCaps.maxUniformBlockSize >= BYTES_PER_PLACE_SLOT)
        ? glCaps.maxUniformBlockSize
        : DEFAULT_MAX_UNIFORM_BLOCK_SIZE;
    const maxTableSlots = Math.max(1, Math.floor(effectiveMaxBlockBytes / BYTES_PER_PLACE_SLOT));
    const maxArrayLayers = (Number.isFinite(glCaps.maxArrayTextureLayers) && glCaps.maxArrayTextureLayers >= 2)
        ? Math.floor(glCaps.maxArrayTextureLayers)
        : Infinity;
    let tableCap = tableCapacityFor(1, maxTableSlots);

    const captureScene = new THREE.Scene();
    captureScene.name = 'baked-refl-capture';
    captureScene.matrixWorldAutoUpdate = false;
    const warmScene = new THREE.Scene();
    warmScene.name = 'baked-refl-warm';
    warmScene.matrixWorldAutoUpdate = false;

    // Shared fullscreen quad + passes (created once, disposed on dispose()).
    const quadGeo = new THREE.BufferGeometry();
    quadGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1]), 2));
    quadGeo.boundingSphere = new THREE.Sphere(new THREE.Vector3(0.5, 0.5, 0), 1);
    const orthoCam = new THREE.Camera();

    const foldMat = new THREE.RawShaderMaterial({
        name: 'baked-refl-fold',
        glslVersion: THREE.GLSL3,
        vertexShader: FULLSCREEN_VERTEX,
        fragmentShader: FOLD_FRAGMENT,
        uniforms: {cubeMap: {value: null}, dstSize: {value: size}},
        depthTest: false, depthWrite: false, toneMapped: false, blending: THREE.NoBlending,
    });
    const foldScene = new THREE.Scene();
    foldScene.name = 'baked-refl-fold';
    const foldMesh = new THREE.Mesh(quadGeo, foldMat);
    foldMesh.frustumCulled = false;
    foldScene.add(foldMesh);

    const blurMat = new THREE.RawShaderMaterial({
        name: 'baked-refl-blur',
        glslVersion: THREE.GLSL3,
        vertexShader: FULLSCREEN_VERTEX,
        fragmentShader: BLUR_FRAGMENT,
        uniforms: {srcOct: {value: null}, srcSize: {value: size}, dstSize: {value: size / 2}, alpha2: {value: 0.05}},
        depthTest: false, depthWrite: false, toneMapped: false, blending: THREE.NoBlending,
    });
    const blurScene = new THREE.Scene();
    blurScene.name = 'baked-refl-blur';
    const blurMesh = new THREE.Mesh(quadGeo, blurMat);
    blurMesh.frustumCulled = false;
    blurScene.add(blurMesh);

    const copyMat = new THREE.RawShaderMaterial({
        name: 'baked-refl-copy',
        glslVersion: THREE.GLSL3,
        vertexShader: FULLSCREEN_VERTEX,
        fragmentShader: COPY_FRAGMENT,
        uniforms: {srcOct: {value: null}},
        depthTest: false, depthWrite: false, toneMapped: false, blending: THREE.NoBlending,
    });
    const copyScene = new THREE.Scene();
    copyScene.name = 'baked-refl-copy';
    const copyMesh = new THREE.Mesh(quadGeo, copyMat);
    copyMesh.frustumCulled = false;
    copyScene.add(copyMesh);

    const avgMat = new THREE.RawShaderMaterial({
        name: 'baked-refl-avg',
        glslVersion: THREE.GLSL3,
        vertexShader: FULLSCREEN_VERTEX,
        fragmentShader: AVG_FRAGMENT,
        uniforms: {srcOct: {value: null}, srcSize: {value: size >> Math.max(0, maxLod - 1)}},
        depthTest: false, depthWrite: false, toneMapped: false, blending: THREE.NoBlending,
    });
    const avgScene = new THREE.Scene();
    avgScene.name = 'baked-refl-avg';
    const avgMesh = new THREE.Mesh(quadGeo, avgMat);
    avgMesh.frustumCulled = false;
    avgScene.add(avgMesh);

    // Shared std140 UBO for the place table (ref-counted so a bound frame keeps it alive until detach).
    let placeUbo = makePlaceUniformsGroup(tableCap);

    // Uniforms shared directly by all rich materials (place table arrays live in placeUbo).
    const uniforms = {
        bakedRefl: {value: null},
        bakedReflMaxLod: {value: maxLod},
        bakedReflSize: {value: size},
        bakedPlaceCount: {value: tablePlaces.length},
        bakedPlaceCentre: placeUbo.group.uniforms[0],
        bakedPlaceMin: placeUbo.group.uniforms[1],
        bakedPlaceMax: placeUbo.group.uniforms[2],
        bakedPlaceAvg: placeUbo.group.uniforms[3],
        bakedCaptureMode: {value: 0},
        bakedSunDir: {value: new THREE.Vector3(0, 1, 0)},
        bakedSunRgb: {value: new THREE.Vector3(0, 0, 0)},
        bakedSkyFillLum: {value: new THREE.Vector3(0, 0, 0)},
    };

    function bindPlaceUbo(nextUbo, nextCap) {
        const prevUbo = placeUbo;
        if (nextUbo !== prevUbo) nextUbo.retain();
        placeUbo = nextUbo;
        tableCap = nextCap;
        uniforms.bakedPlaceCentre = placeUbo.group.uniforms[0];
        uniforms.bakedPlaceMin = placeUbo.group.uniforms[1];
        uniforms.bakedPlaceMax = placeUbo.group.uniforms[2];
        uniforms.bakedPlaceAvg = placeUbo.group.uniforms[3];
        if (prevUbo && prevUbo !== nextUbo) prevUbo.release();
    }

    function syncPlaceUniforms() {
        const neededCap = tableCapacityFor(tablePlaces.length, maxTableSlots);
        if (neededCap > tableCap) {
            const freshUbo = makePlaceUniformsGroup(neededCap);
            bindPlaceUbo(freshUbo, neededCap);
            freshUbo.release();
        }
        const indoorMean = new THREE.Vector3();
        let indoorCount = 0;
        if (limited) for (const p of places) if (p.index > 0 && p.fresh && p.ready) {
            indoorMean.add(p.avg); indoorCount++;
        }
        if (indoorCount) indoorMean.divideScalar(indoorCount);
        uniforms.bakedPlaceCount.value = tablePlaces.length;
        for (let i = 0; i < tableCap; i++) {
            const p = tablePlaces[i];
            if (p) {
                uniforms.bakedPlaceCentre.value[i].set(p.centre.x, p.centre.y, p.centre.z, p.ready && p.layer >= 0 ? p.layer : -1);
                uniforms.bakedPlaceMin.value[i].set(p.box.min.x, p.box.min.y, p.box.min.z, 0);
                uniforms.bakedPlaceMax.value[i].set(p.box.max.x, p.box.max.y, p.box.max.z, 0);
                // Negative validity keeps a deliberately flat room from borrowing the yard's picture.
                const flatIndoor = limited && p.index > 0 && !(p.ready && p.layer >= 0);
                const avg = flatIndoor && indoorCount ? indoorMean : p.avg;
                uniforms.bakedPlaceAvg.value[i].set(
                    flatIndoor ? Math.max(avg.x, .02) : avg.x,
                    flatIndoor ? Math.max(avg.y, .02) : avg.y,
                    flatIndoor ? Math.max(avg.z, .02) : avg.z,
                    p.ready && p.layer >= 0 ? 1 : limited ? -1 : 0);
            } else {
                uniforms.bakedPlaceCentre.value[i].set(0, 0, 0, -1);
                uniforms.bakedPlaceMin.value[i].set(0, 0, 0, 0);
                uniforms.bakedPlaceMax.value[i].set(0, 0, 0, 0);
                uniforms.bakedPlaceAvg.value[i].set(0, 0, 0, 0);
            }
        }
    }

    function rebuildFreeLayers() {
        const depth = arrayTarget ? arrayTarget.depth : 0;
        const used = new Set();
        for (const p of places) if (p.ready && p.layer >= 0 && p.layer < depth) used.add(p.layer);
        if (activeJob && activeJob.dstLayer >= 0 && activeJob.dstLayer < depth && activeJob.targetGen === targetGen) {
            used.add(activeJob.dstLayer);
        }
        freeLayers = [];
        for (let l = depth - 1; l >= 0; l--) if (!used.has(l)) freeLayers.push(l);
    }

    function deleteAvgPbo() {
        const gl = renderer?.getContext?.();
        if (avgPbo && gl && !gl.isContextLost?.()) {
            try { gl.deleteBuffer(avgPbo); } catch {}
        }
        avgPbo = null;
    }

    function deleteBlitFbos() {
        const gl = renderer?.getContext?.();
        if (gl && !gl.isContextLost?.() && gl.deleteFramebuffer) {
            if (blitReadFbo) try { gl.deleteFramebuffer(blitReadFbo); } catch {}
            if (blitDrawFbo) try { gl.deleteFramebuffer(blitDrawFbo); } catch {}
        }
        blitReadFbo = null;
        blitDrawFbo = null;
    }

    function cancelPendingGrowth() {
        if (!pendingGrowth) return;
        const g = pendingGrowth;
        pendingGrowth = null;
        g.newTarget?.dispose?.();
    }

    function disposeTargets() {
        cancelPendingGrowth();
        deleteAvgPbo();
        deleteBlitFbos();
        targetGen++;
        arrayTarget?.dispose(); arrayTarget = null;
        cubeTarget?.dispose(); cubeTarget = null;
        avgTarget?.dispose(); avgTarget = null;
        scratchCubeTarget?.dispose(); scratchCubeTarget = null;
        scratchArrayTarget?.dispose(); scratchArrayTarget = null;
        for (const rt of stageMips) rt.dispose();
        stageMips = [];
        cubeCamera = null;
        freeLayers = [];
    }

    function allocateArrayTarget(requiredDepth) {
        if (requiredDepth > maxArrayLayers) {
            return {ok: false, target: null, format: formatInfo, fallback: fallbackUsed};
        }
        let checked = checkFormatComplete(renderer, size, requiredDepth, maxLod, FORMAT_R11F);
        if (checked.ok && checked.target) {
            return {ok: true, target: checked.target, format: FORMAT_R11F, fallback: false};
        }
        checked = checkFormatComplete(renderer, size, requiredDepth, maxLod, FORMAT_RGBA16F);
        if (checked.ok && checked.target) {
            return {ok: true, target: checked.target, format: FORMAT_RGBA16F, fallback: true};
        }
        return {ok: false, target: null, format: formatInfo, fallback: fallbackUsed};
    }

    function ensureAuxTargets() {
        if (!cubeTarget) {
            cubeTarget = new THREE.WebGLCubeRenderTarget(size, {
                ...makeTargetOptions(formatInfo),
                depthBuffer: true,
            });
            cubeCamera = new THREE.CubeCamera(0.05, 160, cubeTarget);
            cubeCamera.coordinateSystem = THREE.WebGLCoordinateSystem;
            cubeCamera.updateCoordinateSystem();
        }
        if (stageMips.length !== maxLod + 1) {
            for (const rt of stageMips) rt.dispose();
            stageMips = [];
            for (let level = 0; level <= maxLod; level++) {
                const dim = size >> level;
                stageMips.push(new THREE.WebGLRenderTarget(dim, dim, makeTargetOptions(formatInfo)));
            }
        }
        if (!avgTarget) {
            avgTarget = new THREE.WebGLRenderTarget(1, 1, {
                format: THREE.RGBAFormat,
                type: THREE.FloatType,
                colorSpace: THREE.LinearSRGBColorSpace,
                depthBuffer: false,
                stencilBuffer: false,
                generateMipmaps: false,
                minFilter: THREE.NearestFilter,
                magFilter: THREE.NearestFilter,
            });
        }
        if (!scratchCubeTarget) {
            scratchCubeTarget = new THREE.WebGLRenderTarget(8, 8, {
                ...makeTargetOptions(formatInfo),
                depthBuffer: true,
            });
        }
        if (!scratchArrayTarget) {
            scratchArrayTarget = createArrayTarget(4, 2, 0, formatInfo);
        }
    }

    function ensureTargets() {
        const neededCount = places.filter(p => p.needed).length;
        // Allocate nothing when no rich surfaces need a reflection layer.
        if (neededCount === 0) return;
        // Unlimited keeps its historical neededCount + 1 allocation. Limited
        // retains fresh earlier views plus this round, with one atomic-swap spare.
        const requiredDepth = limited
            ? Math.max(1, places.filter(p => p.needed && (p.ready || roundPlaces?.has(p.id))).length) + 1
            : neededCount + 1;
        const currentDepth = pendingGrowth ? pendingGrowth.newTarget.depth : (arrayTarget ? arrayTarget.depth : 0);
        const resize = limited ? currentDepth !== requiredDepth : currentDepth < requiredDepth;
        if (arrayTarget && !resize && cubeTarget && avgTarget && stageMips.length === maxLod + 1) {
            if (!freeLayers.length) rebuildFreeLayers();
            return;
        }
        if ((!arrayTarget || resize) && !growthDeferred) {
            const alloc = allocateArrayTarget(requiredDepth);
            if (!alloc.ok) {
                growthDeferred = true;
                metrics.growthErrors++;
                if (arrayTarget) rebuildFreeLayers();
                return;
            }
            const oldArray = arrayTarget;
            cancelPendingGrowth();
            formatInfo = alloc.format;
            fallbackUsed = alloc.fallback;
            const toCopy = oldArray
                ? places.filter(p => p.ready && p.layer >= 0 && p.layer < oldArray.depth && (limited || p.layer < alloc.target.depth))
                : [];
            if (oldArray && toCopy.length > 0) {
                // Keep oldArray live while copying kept layers across steps; swap atomically when complete.
                pendingGrowth = {oldTarget: oldArray, newTarget: alloc.target, toCopy, cursor: 0, compact: limited};
            } else {
                arrayTarget = alloc.target;
                targetGen++;
                updateJobForArraySwap();
                uniforms.bakedRefl.value = arrayTarget.texture;
                oldArray?.dispose();
                rebuildFreeLayers();
            }
        }
        if (arrayTarget || pendingGrowth) ensureAuxTargets();
    }

    function abortGrowthForLostContext(g) {
        pendingGrowth = null;
        const oldTarget = g.oldTarget;
        const newTarget = g.newTarget;
        arrayTarget = null;
        targetGen++;
        uniforms.bakedRefl.value = null;
        freeLayers = [];
        blitReadFbo = null;
        blitDrawFbo = null;
        try { newTarget?.dispose?.(); } catch {}
        try { oldTarget?.dispose?.(); } catch {}
        for (const p of places) {
            p.layer = -1;
            p.ready = false;
            p.fresh = false;
            p.avgRetries = 0;
            if (p.needed) dirtyPlaces.add(p.index);
        }
        syncPlaceUniforms();
    }

    function stepGrowthCopy() {
        if (!pendingGrowth) return false;
        const g = pendingGrowth;
        const gl = renderer?.getContext?.();
        if (!renderer || !gl || gl.isContextLost?.()) {
            abortGrowthForLostContext(g);
            return false;
        }
        const end = Math.min(g.toCopy.length, g.cursor + GROW_LAYERS_PER_STEP);
        const hasRendererProps = typeof renderer.properties?.get === 'function';
        let failed = false;
        let lostMid = false;
        withFullCaptureState(() => {
            try {
                drainGlErrors(gl);
                renderer.initRenderTarget?.(g.oldTarget);
                renderer.initRenderTarget?.(g.newTarget);
                if (!gl.blitFramebuffer) {
                    if (hasRendererProps) failed = true;
                    return;
                }
                const srcTex = hasRendererProps ? (renderer.properties.get(g.oldTarget.texture)?.__webglTexture ?? null) : {};
                const dstTex = hasRendererProps ? (renderer.properties.get(g.newTarget.texture)?.__webglTexture ?? null) : {};
                if (!srcTex || !dstTex || !gl.framebufferTextureLayer || !gl.createFramebuffer) {
                    failed = true;
                    return;
                }
                if (!blitReadFbo) blitReadFbo = gl.createFramebuffer();
                if (!blitDrawFbo) blitDrawFbo = gl.createFramebuffer();
                if (!blitReadFbo || !blitDrawFbo) {
                    deleteBlitFbos();
                    failed = true;
                    return;
                }
                renderer.state?.setScissorTest?.(false);
                const bindFbo = renderer.state?.bindFramebuffer
                    ? (target, fbo) => renderer.state.bindFramebuffer(target, fbo)
                    : (target, fbo) => gl.bindFramebuffer(target, fbo);
                bindFbo(gl.READ_FRAMEBUFFER, blitReadFbo);
                bindFbo(gl.DRAW_FRAMEBUFFER, blitDrawFbo);
                let checkedFbo = false;
                try {
                    for (let i = g.cursor; i < end; i++) {
                        if (disposed || lost || pendingGrowth !== g) break;
                        if (gl.isContextLost?.()) { lostMid = true; break; }
                        const p = g.toCopy[i];
                        for (let level = 0; level <= maxLod; level++) {
                            if (disposed || lost || pendingGrowth !== g) break;
                            if (gl.isContextLost?.()) { lostMid = true; break; }
                            const dim = size >> level;
                            gl.framebufferTextureLayer(gl.READ_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, srcTex, level, p.layer);
                            gl.framebufferTextureLayer(gl.DRAW_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, dstTex, level, g.compact ? i : p.layer);
                            if (!checkedFbo && gl.checkFramebufferStatus) {
                                checkedFbo = true;
                                if (gl.checkFramebufferStatus(gl.READ_FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE
                                    || gl.checkFramebufferStatus(gl.DRAW_FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) {
                                    failed = true;
                                    break;
                                }
                            }
                            gl.blitFramebuffer(0, 0, dim, dim, 0, 0, dim, dim, gl.COLOR_BUFFER_BIT, gl.NEAREST);
                            if (gl.isContextLost?.()) { lostMid = true; break; }
                        }
                        if (failed || lostMid) break;
                    }
                } finally {
                    if (!gl.isContextLost?.()) {
                        bindFbo(gl.READ_FRAMEBUFFER, null);
                        bindFbo(gl.DRAW_FRAMEBUFFER, null);
                    }
                }
                if (!failed && !lostMid && hasGlError(gl)) failed = true;
            } catch {
                failed = true;
            }
        });
        if (disposed || lost || pendingGrowth !== g) return false;
        if (lostMid || gl.isContextLost?.()) {
            abortGrowthForLostContext(g);
            return false;
        }
        if (failed) {
            pendingGrowth = null;
            growthDeferred = true;
            metrics.growthErrors++;
            try { g.newTarget?.dispose?.(); } catch {}
            rebuildFreeLayers();
            return false;
        }
        g.cursor = end;
        if (g.cursor >= g.toCopy.length) {
            pendingGrowth = null;
            arrayTarget = g.newTarget;
            targetGen++;
            updateJobForArraySwap();
            uniforms.bakedRefl.value = arrayTarget.texture;
            if (g.compact) {
                g.toCopy.forEach((p, i) => { p.layer = i; });
                syncPlaceUniforms();
            }
            g.oldTarget?.dispose();
            rebuildFreeLayers();
        }
        return true;
    }

    const preserve = renderer ? preserveRenderer(renderer, {queryScissor: false}) : fn => fn();

    function withFullCaptureState(work) {
        if (!renderer) return work();
        return preserve(() => {
            const savedTone = renderer.toneMapping;
            const savedXr = renderer.xr?.enabled;
            const savedClipping = renderer.clippingPlanes;
            const savedShadowAuto = renderer.shadowMap?.autoUpdate;
            const savedShadowNeeds = renderer.shadowMap?.needsUpdate;
            const savedBg = scene?.background;
            const savedBgIntensity = scene?.backgroundIntensity;
            try {
                renderer.toneMapping = THREE.NoToneMapping;
                if (renderer.xr) renderer.xr.enabled = false;
                if (renderer.shadowMap) {
                    renderer.shadowMap.autoUpdate = false;
                    renderer.shadowMap.needsUpdate = false;
                }
                return work();
            } finally {
                renderer.toneMapping = savedTone;
                if (renderer.xr) renderer.xr.enabled = savedXr;
                renderer.clippingPlanes = savedClipping;
                if (renderer.shadowMap) {
                    renderer.shadowMap.autoUpdate = savedShadowAuto;
                    renderer.shadowMap.needsUpdate = savedShadowNeeds;
                }
                if (scene) {
                    scene.background = savedBg;
                    scene.backgroundIntensity = savedBgIntensity;
                }
            }
        });
    }

    syncPlaceUniforms();

    // Scheduler & warmup state: one owner (targets + programs)
    const BG_TARGET = Object.freeze({role: 'background'});
    const utilitySpecs = [
        {id: foldMesh, role: 'utility', mesh: foldMesh, material: foldMat, fallbackKey: foldMat.name},
        {id: blurMesh, role: 'utility', mesh: blurMesh, material: blurMat, fallbackKey: blurMat.name},
        {id: copyMesh, role: 'utility', mesh: copyMesh, material: copyMat, fallbackKey: copyMat.name},
        {id: avgMesh, role: 'utility', mesh: avgMesh, material: avgMat, fallbackKey: avgMat.name},
    ];
    let dirtyPlaces = new Set();
    const settledRepairs = new Set(); // Places captured before the light sum settled.
    let roundPlaces = null;
    const capturedThisRound = new Set();
    let debounceUntil = 0;
    let firstRequestAt = null;
    let captureWarmed = false;
    const targets = new Map();       // targetId (utilityMesh | BG_TARGET | sceneMesh) -> TargetRecord
    const programs = new Map();      // exactKey -> {state: 'waiting'|'linked'|'ready'|'timed_out', program, submittedAt, contextGen, formatName}
    const linkingKeys = new Set();   // exactKeys currently in state 'waiting'
    const warmupQueue = [];          // TargetRecords in state 'queued'
    const warmupDrawQueue = [];      // TargetRecords in state 'draw_ready'
    const invalidatedKeysScratch = [];
    const neededKeysScratch = new Set();
    const singleMeshList = [null];
    const singleMaterialMap = new Map();
    const singleBgList = [null];
    let reconcileEpoch = 0;
    let programsNeedPrune = false;
    let utilityTimedOut = false;
    let pendingTableRefresh = false;

    const frustum = new THREE.Frustum();
    const faceFrustum = new THREE.Frustum();
    const projScreen = new THREE.Matrix4();
    const camPos = new THREE.Vector3();
    const avgReadBuf = new Float32Array(4);
    const faceMetricsOut = {indexUploadBytes: 0};
    const metrics = {
        steps: 0,
        captures: 0,
        swaps: 0,
        lastStepMs: 0,
        lastReconcileMs: 0,
        lastPlaceMs: 0,
        lastFaceDraws: 0,
        lastFaceTriangles: 0,
        lastFaceIndexUploadBytes: 0,
        indexUploadBytes: 0,
        extraCapturePrograms: 0,
        timedOutPrograms: 0,
        readbackFailures: 0,
        growthErrors: 0,
    };

    const isExhausted = p => Boolean(p.needed && !p.fresh && (p.avgRetries || 0) >= MAX_AVG_RETRIES);

    function clearJobSync(job) {
        if (!job?.avgSync) return;
        const gl = renderer?.getContext?.();
        if (gl && !gl.isContextLost?.()) {
            try { gl.deleteSync?.(job.avgSync); } catch {}
        }
        job.avgSync = null;
    }

    function releaseJobLayer(job) {
        if (!job || job.dstLayer < 0) return;
        const layer = job.dstLayer;
        job.dstLayer = -1;
        if (!disposed && !lost && arrayTarget && job.targetGen === targetGen
            && layer < arrayTarget.depth && layer !== job.place?.layer
            && !freeLayers.includes(layer)) {
            freeLayers.push(layer);
        }
    }

    function jobStillLive(job) {
        return !disposed && !lost && activeJob === job && job.targetGen === targetGen;
    }

    function updateJobForArraySwap() {
        if (!activeJob) return;
        // Cube, staging mips and average readback are independent of the array.
        // Only a reserved destination layer belongs to the replaced target.
        if (activeJob.dstLayer < 0) activeJob.targetGen = targetGen;
        else cancelActiveJob(true);
    }

    function cancelActiveJob(requeue = true) {
        if (!activeJob) return;
        const job = activeJob;
        activeJob = null;
        clearJobSync(job);
        // Defer layer release if the copy loop is still on the stack so it releases once when unwinding.
        if (!job.copying) releaseJobLayer(job);
        if (requeue && job.place && job.place.needed && places[job.place.index] === job.place) {
            dirtyPlaces.add(job.place.index);
        }
    }

    function failCaptureJob(job) {
        const place = job.place;
        if (activeJob === job) activeJob = null;
        clearJobSync(job);
        if (!job.copying) releaseJobLayer(job);
        metrics.readbackFailures++;
        if (place && place.needed && places[place.index] === place) {
            place.avgRetries = (place.avgRetries || 0) + 1;
            if (place.avgRetries < MAX_AVG_RETRIES) {
                dirtyPlaces.add(place.index);
            } else {
                if (limited) {
                    place.ready = false;
                    place.layer = -1;
                    place.avg.set(0, 0, 0);
                    settledRepairs.delete(place);
                    rebuildFreeLayers();
                    syncPlaceUniforms();
                }
                if (dirtyPlaces.size === 0) firstRequestAt = null;
            }
        }
    }

    function isProgramDestroyed(prog) {
        if (!prog) return false;
        if (Object.hasOwn(prog, 'usedTimes') && prog.usedTimes <= 0) return true;
        if (Object.hasOwn(prog, 'program') && prog.program === undefined) return true;
        return false;
    }

    function isWarmEntryValid(entry) {
        if (!entry || entry.state !== 'ready' || entry.contextGen !== contextGen || entry.formatName !== formatInfo.name) {
            return false;
        }
        if (isProgramDestroyed(entry.program)) return false;
        return programReady(entry.program);
    }

    function removeFromArray(arr, item) {
        const idx = arr.indexOf(item);
        if (idx >= 0) arr.splice(idx, 1);
    }

    function queueTarget(rec) {
        if (rec.status === 'draw_ready') removeFromArray(warmupDrawQueue, rec);
        if (rec.keys.length) {
            rec.keys.length = 0;
            programsNeedPrune = true;
        }
        rec.submittedMaterial = null;
        rec.submittedTexture = null;
        if (rec.status !== 'queued') {
            rec.status = 'queued';
            warmupQueue.push(rec);
        }
        captureWarmed = false;
    }

    function clearTargetRefs(rec) {
        rec.keys.length = 0;
        rec.mesh = null;
        rec.material = null;
        rec.texture = null;
        rec.submittedMaterial = null;
        rec.submittedTexture = null;
        rec.status = 'removed';
    }

    function dropTarget(rec) {
        if (rec.status === 'queued') removeFromArray(warmupQueue, rec);
        else if (rec.status === 'draw_ready') removeFromArray(warmupDrawQueue, rec);
        targets.delete(rec.id);
        if (rec.keys.length) programsNeedPrune = true;
        clearTargetRefs(rec);
    }

    function abortWarmupOnUtilityTimeout() {
        // Captures stay off until a new frame or context restore (resetWarmup), so hold no scene objects meanwhile.
        warmupQueue.length = 0;
        warmupDrawQueue.length = 0;
        linkingKeys.clear();
        for (const rec of targets.values()) clearTargetRefs(rec);
        targets.clear();
        captureWarmed = true;
        cancelActiveJob(false);
        return false;
    }

    function evaluateTargetStatus(rec) {
        if (rec.status === 'queued' || rec.status === 'removed') return;
        if (rec.keys.length === 0) {
            if (rec.status === 'draw_ready') removeFromArray(warmupDrawQueue, rec);
            rec.status = 'ready';
            return;
        }
        let hasWaiting = false;
        let hasLinked = false;
        let hasTimedOut = false;
        let hasMissing = false;
        for (let i = 0; i < rec.keys.length; i++) {
            const entry = programs.get(rec.keys[i]);
            if (!entry) { hasMissing = true; break; }
            if (entry.state === 'timed_out') hasTimedOut = true;
            else if (entry.state === 'waiting') hasWaiting = true;
            else if (entry.state === 'linked') hasLinked = true;
        }
        if (hasMissing) {
            queueTarget(rec);
            return;
        }
        if (hasTimedOut) {
            if (rec.status === 'draw_ready') removeFromArray(warmupDrawQueue, rec);
            rec.status = 'timed_out';
            if (rec.role === 'utility') utilityTimedOut = true;
            return;
        }
        if (hasWaiting) {
            if (rec.status === 'draw_ready') removeFromArray(warmupDrawQueue, rec);
            rec.status = 'linking';
            return;
        }
        if (hasLinked) {
            if (rec.status !== 'draw_ready') {
                rec.status = 'draw_ready';
                warmupDrawQueue.push(rec);
            }
            return;
        }
        if (rec.status === 'draw_ready') removeFromArray(warmupDrawQueue, rec);
        rec.status = 'ready';
    }

    function isMeshCaptureReady(mesh) {
        if (!renderer?.createProgramWarmup) return true;
        const rec = targets.get(mesh);
        if (!rec || rec.status !== 'ready' || rec.keys.length === 0
            || rec.material !== mesh.material || rec.submittedMaterial !== mesh.material) {
            return false;
        }
        for (let i = 0; i < rec.keys.length; i++) {
            if (programs.get(rec.keys[i])?.state !== 'ready') return false;
        }
        return true;
    }

    function isBackgroundReady(bgTex) {
        if (!bgTex?.isTexture || !renderer?.createProgramWarmup) return true;
        const rec = targets.get(BG_TARGET);
        if (!rec || rec.status !== 'ready' || rec.keys.length === 0
            || rec.texture !== bgTex || rec.submittedTexture !== bgTex) {
            return false;
        }
        for (let i = 0; i < rec.keys.length; i++) {
            if (programs.get(rec.keys[i])?.state !== 'ready') return false;
        }
        return true;
    }

    function resetWarmup({dropAll = false} = {}) {
        captureWarmed = false;
        warmupQueue.length = 0;
        warmupDrawQueue.length = 0;
        linkingKeys.clear();
        for (const rec of targets.values()) clearTargetRefs(rec);
        targets.clear();
        utilityTimedOut = false;
        programsNeedPrune = false;
        captureScene.background = null;
        captureScene.fog = null;
        warmScene.background = null;
        warmScene.fog = null;
        if (dropAll) {
            programs.clear();
        } else {
            // Keep still-valid ready programs across frame rebuilds; drop timed-out, waiting and linked entries so they try once more.
            for (const [k, entry] of programs) {
                if (!isWarmEntryValid(entry)) programs.delete(k);
            }
        }
    }

    function isPlaceInView(place, hasCamera) {
        if (!hasCamera) return true;
        if (place.richBoxes && place.richBoxes.length > 0) {
            if (place.kind === 'room' && place.box.containsPoint(camPos)) return true;
            for (const b of place.richBoxes) if (frustum.intersectsBox(b)) return true;
            return false;
        }
        if (place.kind === 'room' && place.box.containsPoint(camPos)) return true;
        return frustum.intersectsBox(place.box);
    }

    function visiblePlaces(indices) {
        let hasCamera = false;
        if (camera?.matrixWorldInverse && camera?.projectionMatrix) {
            camera.updateMatrixWorld?.();
            camera.getWorldPosition(camPos);
            projScreen.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
            frustum.setFromProjectionMatrix(projScreen);
            hasCamera = true;
        }

        const visible = [];
        for (const idx of indices) {
            const p = places[idx];
            if (!p || !p.needed) { dirtyPlaces.delete(idx); continue; }
            if (isPlaceInView(p, hasCamera)) visible.push(p);
        }
        if (!hasCamera) return visible;

        visible.sort((a, b) => {
            const aIn = a.kind === 'room' && a.box.containsPoint(camPos) ? 0 : 1;
            const bIn = b.kind === 'room' && b.box.containsPoint(camPos) ? 0 : 1;
            if (aIn !== bIn) return aIn - bIn;
            return a.centre.distanceToSquared(camPos) - b.centre.distanceToSquared(camPos);
        });
        return visible;
    }

    function startRound(force = false) {
        if (!limited) return;
        const selected = visiblePlaces(places.filter(p => p.needed).map(p => p.index)).slice(0, placeLimit);
        if (!force && roundPlaces && selected.length === roundPlaces.size && selected.every(p => roundPlaces.has(p.id))) return;
        const keep = activeJob && selected.some(p => p === activeJob.place) &&
            (activeJob.stage !== 'face' || activeJob.overdueCapture ||
                firstRequestAt !== null && clock() - firstRequestAt >= MAX_LIGHT_WAIT_MS);
        if (!keep) cancelActiveJob(false);
        cancelPendingGrowth();
        roundPlaces = new Set(selected.map(p => p.id));
        capturedThisRound.clear();
        // A view may keep earlier fresh captures, but never a stale picture outside its round.
        for (const p of places) {
            if (!p.fresh && !roundPlaces.has(p.id)) {
                p.ready = false;
                p.layer = -1;
                settledRepairs.delete(p);
            }
        }
        dirtyPlaces = new Set(selected.filter(p => !p.fresh && !isExhausted(p) && !settledRepairs.has(p)).map(p => p.index));
        if (keep) dirtyPlaces.delete(activeJob.place.index);
        rebuildFreeLayers();
        syncPlaceUniforms();
        if (!dirtyPlaces.size && !settledRepairs.size && !activeJob) firstRequestAt = null;
    }

    function pickNextPlace() {
        if (!dirtyPlaces.size) return null;
        return visiblePlaces([...dirtyPlaces]).find(p => !limited || roundPlaces?.has(p.id)) || null;
    }

    function scratchDrawTarget(rec) {
        if (!renderer) return;
        const smallestStage = stageMips[maxLod] || stageMips[0];
        const faceCam = cubeCamera.children[0];
        if (rec.role === 'utility') {
            if (rec.mesh === foldMesh) {
                foldMat.uniforms.cubeMap.value = cubeTarget.texture;
                foldMat.uniforms.dstSize.value = smallestStage.width;
                renderer.autoClear = false;
                renderer.setRenderTarget(smallestStage);
                renderer.render(foldScene, orthoCam);
            } else if (rec.mesh === blurMesh) {
                blurMat.uniforms.srcOct.value = stageMips[0].texture;
                blurMat.uniforms.srcSize.value = size;
                blurMat.uniforms.dstSize.value = smallestStage.width;
                blurMat.uniforms.alpha2.value = 0.05;
                renderer.autoClear = false;
                renderer.setRenderTarget(smallestStage);
                renderer.render(blurScene, orthoCam);
            } else if (rec.mesh === copyMesh) {
                copyMat.uniforms.srcOct.value = smallestStage.texture;
                scratchArrayTarget.viewport.set(0, 0, scratchArrayTarget.width, scratchArrayTarget.height);
                renderer.autoClear = false;
                renderer.setRenderTarget(scratchArrayTarget, 0, 0);
                renderer.render(copyScene, orthoCam);
            } else if (rec.mesh === avgMesh) {
                avgMat.uniforms.srcOct.value = smallestStage.texture;
                avgMat.uniforms.srcSize.value = smallestStage.width;
                renderer.autoClear = false;
                renderer.setRenderTarget(avgTarget);
                renderer.render(avgScene, orthoCam);
            }
            return;
        }
        if (rec.role === 'background') {
            if (!scratchCubeTarget || !rec.texture) return;
            try {
                warmScene.background = rec.texture;
                warmScene.fog = scene?.fog ?? null;
                warmScene.children.length = 0;
                renderer.autoClear = true;
                renderer.setRenderTarget(scratchCubeTarget, 0, 0);
                renderer.setClearColor(0x000000, 1);
                renderer.clear(true, true, false);
                renderer.render(warmScene, faceCam);
            } finally {
                warmScene.background = null;
                warmScene.fog = null;
                warmScene.children.length = 0;
            }
            return;
        }
        if (rec.role === 'mesh' && rec.mesh && scratchCubeTarget) {
            const mesh = rec.mesh;
            const geo = mesh.geometry;
            const savedStart = geo?.drawRange?.start ?? 0;
            const savedCount = geo?.drawRange?.count ?? Infinity;
            const savedInstCount = mesh.isInstancedMesh ? mesh.count : 0;
            try {
                if (mesh.isInstancedMesh) mesh.count = Math.min(1, savedInstCount);
                if (geo?.drawRange) geo.setDrawRange(0, Math.min(3, geo.index?.count ?? geo.attributes?.position?.count ?? 3));
                warmScene.background = null;
                warmScene.fog = scene?.fog ?? null;
                warmScene.children.length = 0;
                warmScene.children.push(mesh);
                renderer.autoClear = true;
                renderer.setRenderTarget(scratchCubeTarget, 0, 0);
                renderer.setClearColor(0x000000, 1);
                renderer.clear(true, true, false);
                renderer.render(warmScene, faceCam);
            } finally {
                warmScene.children.length = 0;
                warmScene.background = null;
                warmScene.fog = null;
                if (geo?.drawRange) geo.setDrawRange(savedStart, savedCount);
                if (mesh.isInstancedMesh) mesh.count = savedInstCount;
            }
        }
    }

    function upsertWarmupTarget(id, role, mesh, material, texture, epoch) {
        let rec = targets.get(id);
        if (!rec) {
            const fallbackKey = role === 'background'
                ? `bg:${texture.id}`
                : (material?.name || material?.customProgramCacheKey?.() || `mesh:${mesh.id}`);
            rec = {
                id, role, mesh, material, texture,
                keys: [], status: 'new',
                submittedMaterial: null, submittedTexture: null,
                seenEpoch: epoch, fallbackKey,
            };
            targets.set(id, rec);
            queueTarget(rec);
            return 0;
        }
        const counted = rec.seenEpoch !== epoch ? 1 : 0;
        rec.seenEpoch = epoch;
        const stale = role === 'background'
            ? rec.texture !== texture
            : (rec.material !== material || (rec.submittedMaterial !== null && mesh.material !== rec.submittedMaterial));
        if (stale) {
            rec.material = material;
            rec.texture = texture;
            rec.fallbackKey = role === 'background'
                ? `bg:${texture.id}`
                : (material?.name || material?.customProgramCacheKey?.() || `mesh:${mesh.id}`);
            queueTarget(rec);
        }
        return counted;
    }

    function reconcileWarmup() {
        const t0 = performance.now();
        if (!renderer?.createProgramWarmup || utilityTimedOut) {
            captureWarmed = true;
            metrics.lastReconcileMs = performance.now() - t0;
            return false;
        }
        ensureAuxTargets();
        reconcileEpoch++;
        const epoch = reconcileEpoch;
        const prevTargetCount = targets.size;
        let seenExisting = 0;

        // Scan live targets (utility passes, optional texture background, frame capture targets).
        // Zero allocation when nothing changed.
        for (let i = 0; i < utilitySpecs.length; i++) {
            const spec = utilitySpecs[i];
            seenExisting += upsertWarmupTarget(spec.id, 'utility', spec.mesh, spec.material, null, epoch);
        }

        const captureBg = sky?.() ?? scene?.background ?? null;
        if (captureBg?.isTexture) {
            seenExisting += upsertWarmupTarget(BG_TARGET, 'background', null, null, captureBg, epoch);
        }

        const frameTargets = boundFrame?.captureWarmupTargets?.();
        const meshes = frameTargets?.meshes;
        const matMap = frameTargets?.materials;
        if (meshes) {
            for (let i = 0; i < meshes.length; i++) {
                const mesh = meshes[i];
                const mat = matMap?.get(mesh) || mesh.material;
                seenExisting += upsertWarmupTarget(mesh, 'mesh', mesh, mat, null, epoch);
            }
        }

        // 1. Remove departed targets with their queued and pending work.
        if (seenExisting < prevTargetCount) {
            for (const rec of targets.values()) {
                if (rec.seenEpoch !== epoch) dropTarget(rec);
            }
        }

        // 2. Remove ready programs that are no longer valid (and any destroyed waiting/linked programs).
        //    Requeue every live target that needs a removed key.
        invalidatedKeysScratch.length = 0;
        for (const [key, entry] of programs) {
            if (entry.state === 'ready' && !isWarmEntryValid(entry)) {
                programs.delete(key);
                invalidatedKeysScratch.push(key);
            } else if ((entry.state === 'waiting' || entry.state === 'linked') && isProgramDestroyed(entry.program)) {
                programs.delete(key);
                linkingKeys.delete(key);
                invalidatedKeysScratch.push(key);
            }
        }
        if (invalidatedKeysScratch.length > 0) {
            for (const rec of targets.values()) {
                if (rec.status === 'queued' || rec.keys.length === 0) continue;
                let affected = false;
                for (let i = 0; i < rec.keys.length; i++) {
                    if (invalidatedKeysScratch.includes(rec.keys[i])) { affected = true; break; }
                }
                if (affected) queueTarget(rec);
            }
            invalidatedKeysScratch.length = 0;
            programsNeedPrune = true;
        }

        // 3. Remove program entries no live target needs, unless the program is still alive.
        //    A timed-out key stays as a marker: a new target with the same shader must not wait for it again.
        if (programsNeedPrune) {
            neededKeysScratch.clear();
            for (const rec of targets.values()) {
                for (let i = 0; i < rec.keys.length; i++) neededKeysScratch.add(rec.keys[i]);
            }
            for (const [key, entry] of programs) {
                if (neededKeysScratch.has(key)) continue;
                if (entry.state === 'timed_out') continue;
                if (entry.state === 'ready' && isWarmEntryValid(entry)) continue;
                programs.delete(key);
                linkingKeys.delete(key);
            }
            neededKeysScratch.clear();
            programsNeedPrune = false;
        }

        captureWarmed = warmupQueue.length === 0 && linkingKeys.size === 0 && warmupDrawQueue.length === 0;
        metrics.lastReconcileMs = performance.now() - t0;
        return !captureWarmed;
    }

    function targetStillCurrentForDraw(rec) {
        if (targets.get(rec.id) !== rec || rec.status !== 'draw_ready') return false;
        if (rec.role === 'background') {
            const curBg = sky?.() ?? scene?.background ?? null;
            if (!rec.texture || rec.texture !== rec.submittedTexture || curBg !== rec.submittedTexture) return false;
        } else {
            if (!rec.mesh || rec.material !== rec.submittedMaterial || rec.mesh.material !== rec.submittedMaterial) return false;
        }
        for (let i = 0; i < rec.keys.length; i++) {
            const entry = programs.get(rec.keys[i]);
            if (!entry || (entry.state !== 'linked' && entry.state !== 'ready') || isProgramDestroyed(entry.program)) {
                return false;
            }
        }
        return true;
    }

    function stepWarmup(reconciled) {
        if (captureWarmed) return false;
        if (utilityTimedOut) { captureWarmed = true; return false; }

        const now = clock();

        // 1. Poll active async links; move finished keys to 'linked' and time out stuck ones after 20 s.
        if (linkingKeys.size > 0) {
            let stateChanged = false;
            for (const key of [...linkingKeys]) {
                const entry = programs.get(key);
                if (!entry || entry.state !== 'waiting') {
                    linkingKeys.delete(key);
                    continue;
                }
                if (isProgramDestroyed(entry.program)) {
                    programs.delete(key);
                    linkingKeys.delete(key);
                    stateChanged = true;
                } else if (programReady(entry.program)) {
                    if (!Object.hasOwn(entry.program, 'program') || entry.program.program !== undefined) {
                        entry.program.getUniforms?.();
                    }
                    entry.state = 'linked';
                    linkingKeys.delete(key);
                    stateChanged = true;
                } else if (now - entry.submittedAt >= WARMUP_LINK_DEADLINE_MS) {
                    metrics.timedOutPrograms++;
                    entry.state = 'timed_out';
                    entry.program = null;
                    linkingKeys.delete(key);
                    stateChanged = true;
                }
            }
            if (stateChanged) {
                for (const rec of targets.values()) {
                    if (rec.status === 'linking') evaluateTargetStatus(rec);
                }
            }
            if (utilityTimedOut) return abortWarmupOnUtilityTimeout();
            if (linkingKeys.size > 0) {
                const gl = renderer?.getContext?.();
                gl?.flush?.();
            }
        }

        // 2. Scratch-draw one target whose programs have ALL linked (1 per step so first-draw PSO
        //    compilation stays within budget). Re-check ownership & material right before drawing.
        if (warmupDrawQueue.length > 0) {
            let drew = false;
            while (warmupDrawQueue.length > 0) {
                const rec = warmupDrawQueue.shift();
                if (!targetStillCurrentForDraw(rec)) {
                    if (targets.get(rec.id) === rec) queueTarget(rec);
                    continue;
                }
                let hasLinked = false;
                for (let i = 0; i < rec.keys.length; i++) {
                    if (programs.get(rec.keys[i])?.state === 'linked') { hasLinked = true; break; }
                }
                if (!hasLinked) {
                    rec.status = 'ready';
                    continue;
                }
                withFullCaptureState(() => {
                    if (!disposed && !lost) {
                        try { scratchDrawTarget(rec); } catch {}
                    }
                });
                if (disposed || lost) return false;
                for (let i = 0; i < rec.keys.length; i++) {
                    const entry = programs.get(rec.keys[i]);
                    if (entry && entry.state === 'linked') entry.state = 'ready';
                }
                rec.status = 'ready';
                for (const other of targets.values()) {
                    if (other.status === 'draw_ready' || other.status === 'linking') evaluateTargetStatus(other);
                }
                drew = true;
                break;
            }
            if (drew) {
                captureWarmed = warmupQueue.length === 0 && linkingKeys.size === 0 && warmupDrawQueue.length === 0;
                return true;
            }
        }

        // 3. Submit next batch of link jobs when nothing is waiting to link or draw.
        if (linkingKeys.size === 0 && warmupQueue.length > 0) {
            if (!reconciled) reconcileWarmup();
            if (utilityTimedOut) return abortWarmupOnUtilityTimeout();
            if (warmupQueue.length > 0) {
                const maxSubmit = 2;
                const faceCam = cubeCamera.children[0];
                const programKeys = new Set(programs.keys());
                foldMat.uniforms.cubeMap.value = cubeTarget.texture;
                blurMat.uniforms.srcOct.value = stageMips[0].texture;
                copyMat.uniforms.srcOct.value = stageMips[0].texture;
                avgMat.uniforms.srcOct.value = stageMips[Math.max(0, maxLod - 1)].texture;
                withFullCaptureState(() => {
                    while (warmupQueue.length > 0 && linkingKeys.size < maxSubmit) {
                        const rec = warmupQueue.shift();
                        if (targets.get(rec.id) !== rec || rec.status !== 'queued') continue;
                        rec.keys.length = 0;
                        rec.submittedMaterial = rec.material;
                        rec.submittedTexture = rec.texture;
                        rec.status = 'linking';

                        let currentKey = null;
                        let sawCallback = false;
                        let yieldedCount = 0;
                        const addRecKey = k => {
                            if (k && !rec.keys.includes(k)) rec.keys.push(k);
                        };

                        let warmMeshes, warmCam, warmTargetScene, warmDest;
                        const opts = {
                            materials: singleMaterialMap,
                            programKeys,
                            destination: null,
                            shadows: false,
                            prepare() {},
                            onProgramKey(_object, _material, key) {
                                sawCallback = true;
                                currentKey = key;
                                addRecKey(key);
                            },
                        };

                        if (rec.role === 'utility') {
                            singleMeshList[0] = rec.mesh;
                            singleMaterialMap.clear();
                            singleMaterialMap.set(rec.mesh, rec.material);
                            warmMeshes = singleMeshList;
                            warmCam = orthoCam;
                            warmTargetScene = rec.mesh === foldMesh ? foldScene
                                : rec.mesh === blurMesh ? blurScene
                                    : rec.mesh === copyMesh ? copyScene : avgScene;
                            warmDest = rec.mesh === foldMesh ? stageMips[0]
                                : rec.mesh === blurMesh ? stageMips[Math.min(1, maxLod)]
                                    : rec.mesh === copyMesh ? scratchArrayTarget : avgTarget;
                        } else if (rec.role === 'background') {
                            singleMaterialMap.clear();
                            singleBgList[0] = rec.texture;
                            warmMeshes = [];
                            warmCam = faceCam;
                            warmTargetScene = captureScene;
                            warmDest = scratchCubeTarget;
                            opts.background = singleBgList;
                        } else {
                            singleMeshList[0] = rec.mesh;
                            singleMaterialMap.clear();
                            singleMaterialMap.set(rec.mesh, rec.material);
                            warmMeshes = singleMeshList;
                            warmCam = faceCam;
                            warmTargetScene = captureScene;
                            warmDest = scratchCubeTarget;
                        }
                        opts.destination = warmDest;
                        captureScene.background = rec.role === 'background' ? rec.texture : null;
                        captureScene.fog = scene?.fog ?? null;
                        try {
                            const warm = renderer.createProgramWarmup(warmMeshes, warmCam, warmTargetScene, opts);
                            for (const prog of warm) {
                                if (prog) {
                                    const key = currentKey ?? (yieldedCount === 0 ? rec.fallbackKey : `${rec.fallbackKey}:${yieldedCount}`);
                                    yieldedCount++;
                                    if (!sawCallback && key) addRecKey(key);
                                    if (key) {
                                        programKeys.add(key);
                                        programs.set(key, {
                                            state: 'waiting',
                                            program: prog,
                                            submittedAt: now,
                                            contextGen,
                                            formatName: formatInfo.name,
                                        });
                                        linkingKeys.add(key);
                                    }
                                    metrics.extraCapturePrograms++;
                                    currentKey = null;
                                }
                            }
                        } finally {
                            singleMeshList[0] = null;
                            singleMaterialMap.clear();
                            singleBgList[0] = null;
                            captureScene.background = null;
                            captureScene.fog = null;
                        }
                        if (!sawCallback && yieldedCount === 0 && rec.fallbackKey && programKeys.has(rec.fallbackKey)) {
                            addRecKey(rec.fallbackKey);
                        }
                        evaluateTargetStatus(rec);
                        if (utilityTimedOut) break;
                    }
                });
                if (utilityTimedOut) return abortWarmupOnUtilityTimeout();
            }
        }

        if (warmupQueue.length === 0 && linkingKeys.size === 0 && warmupDrawQueue.length === 0) {
            captureWarmed = true;
            return false;
        }
        return true;
    }

    function renderCubeFace(place, faceIndex) {
        const hidden = [];
        let restoreCut = null;
        let restoreCapture = null;
        const far = Math.max(120, place.box.getSize(new THREE.Vector3()).length() * 2);
        cubeCamera.position.copy(place.centre);
        const faceCam = cubeCamera.children[faceIndex];
        if (faceCam.far !== far) {
            faceCam.far = far;
            faceCam.updateProjectionMatrix();
        }
        cubeCamera.updateMatrixWorld(true);
        faceCam.matrixWorldInverse.copy(faceCam.matrixWorld).invert();
        projScreen.multiplyMatrices(faceCam.projectionMatrix, faceCam.matrixWorldInverse);
        faceFrustum.setFromProjectionMatrix(projScreen);

        withFullCaptureState(() => {
            let firstError = null;
            const captureClean = fn => {
                if (!fn) return;
                try { fn(); } catch (err) { if (!firstError) firstError = err; }
            };
            try {
                uniforms.bakedCaptureMode.value = 1;
                boundFrame?.setCaptureMode?.(true);
                restoreCut = uncut?.({interior: place.kind === 'room'}) || null;

                const useFrameCapture = Boolean(boundFrame?.hasState?.() && boundFrame?.populateCaptureScene);
                const captureSky = sky?.();
                renderer.autoClear = true;
                renderer.setRenderTarget(cubeTarget, faceIndex, 0);
                renderer.setClearColor(0x000000, 1);
                renderer.clear(true, true, false);

                const callsBefore = renderer.info?.render?.calls ?? 0;
                const trisBefore = renderer.info?.render?.triangles ?? 0;
                faceMetricsOut.indexUploadBytes = 0;
                if (useFrameCapture) {
                    const rawBg = (captureSky !== null && captureSky !== undefined)
                        ? captureSky : (scene?.background ?? null);
                    captureScene.background = (rawBg?.isTexture && !isBackgroundReady(rawBg)) ? null : rawBg;
                    captureScene.fog = scene?.fog ?? null;
                    restoreCapture = boundFrame.populateCaptureScene(captureScene, {
                        place,
                        frustum: faceFrustum,
                        places,
                        metricsOut: faceMetricsOut,
                    });
                    if (renderer?.createProgramWarmup) {
                        captureScene.children = captureScene.children.filter(c => isMeshCaptureReady(c));
                    }
                    renderer.render(captureScene, faceCam);
                } else if (scene) {
                    scene.traverse(o => {
                        if (o.visible && isExcludedFromCapture(o)) {
                            hidden.push(o);
                            o.visible = false;
                        }
                    });
                    const rawBg = (captureSky !== null && captureSky !== undefined)
                        ? captureSky : (scene.background ?? null);
                    if (rawBg?.isTexture && !isBackgroundReady(rawBg)) scene.background = null;
                    else if (captureSky !== null && captureSky !== undefined) scene.background = captureSky;
                    renderer.render(scene, faceCam);
                }
                metrics.lastFaceIndexUploadBytes = faceMetricsOut.indexUploadBytes;
                metrics.indexUploadBytes += faceMetricsOut.indexUploadBytes;
                if (renderer.info?.render) {
                    metrics.lastFaceDraws = Math.max(0, renderer.info.render.calls - callsBefore);
                    metrics.lastFaceTriangles = Math.max(0, renderer.info.render.triangles - trisBefore);
                }
            } catch (err) {
                firstError = err;
            } finally {
                captureClean(restoreCapture);
                captureClean(() => { captureScene.background = null; captureScene.fog = null; });
                captureClean(restoreCut);
                captureClean(() => { for (const o of hidden) o.visible = true; });
                captureClean(() => { boundFrame?.setCaptureMode?.(false); });
                captureClean(() => { uniforms.bakedCaptureMode.value = 0; });
            }
            if (firstError) throw firstError;
        });
    }

    function renderFoldPass() {
        withFullCaptureState(() => {
            foldMat.uniforms.cubeMap.value = cubeTarget.texture;
            foldMat.uniforms.dstSize.value = size;
            renderer.autoClear = false;
            renderer.setRenderTarget(stageMips[0]);
            renderer.render(foldScene, orthoCam);
        });
    }

    function startAvgPass(job) {
        const srcLevel = Math.max(0, maxLod - 1);
        const srcDim = size >> srcLevel;
        withFullCaptureState(() => {
            avgMat.uniforms.srcOct.value = stageMips[srcLevel].texture;
            avgMat.uniforms.srcSize.value = srcDim;
            renderer.autoClear = false;
            renderer.setRenderTarget(avgTarget);
            renderer.setClearColor(0x000000, 0);
            renderer.clear(true, false, false);
            renderer.render(avgScene, orthoCam);
            if (!jobStillLive(job)) return;

            const gl = renderer?.getContext?.();
            if (gl && !gl.isContextLost?.() && gl.PIXEL_PACK_BUFFER && gl.fenceSync && gl.getBufferSubData && gl.createBuffer) {
                if (!avgPbo) {
                    const pbo = gl.createBuffer();
                    if (pbo) {
                        try {
                            gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo);
                            gl.bufferData(gl.PIXEL_PACK_BUFFER, ZERO_AVG, gl.STREAM_READ);
                            avgPbo = pbo;
                        } catch {
                            gl.deleteBuffer?.(pbo);
                        } finally {
                            if (!gl.isContextLost?.()) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
                        }
                    }
                }
                if (avgPbo && !gl.isContextLost?.()) {
                    let readOk = true;
                    try {
                        gl.bindBuffer(gl.PIXEL_PACK_BUFFER, avgPbo);
                        // Orphan with zeroed alpha=0 buffer so a silent GL error in readPixels cannot leave stale alpha=1.
                        gl.bufferData(gl.PIXEL_PACK_BUFFER, ZERO_AVG, gl.STREAM_READ);
                        gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.FLOAT, 0);
                    } catch {
                        readOk = false;
                    } finally {
                        if (!gl.isContextLost?.()) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
                    }
                    if (readOk && !gl.isContextLost?.()) {
                        const sync = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
                        if (sync) {
                            gl.flush?.();
                            job.avgSync = sync;
                            job.avgStartMs = clock();
                            job.avgPollCount = 0;
                            return;
                        }
                    }
                }
                job.avgFailed = true;
                return;
            }
            // Fallback for non-PBO renderers (e.g. Node mocks that supply readRenderTargetPixels)
            if (renderer?.readRenderTargetPixels && gl && !gl.isContextLost?.()) {
                avgReadBuf.fill(0);
                try {
                    renderer.readRenderTargetPixels(avgTarget, 0, 0, 1, 1, avgReadBuf);
                    if (validAvgSample(avgReadBuf)) {
                        job.avgVal = new THREE.Vector3(avgReadBuf[0], avgReadBuf[1], avgReadBuf[2]);
                        return;
                    }
                } catch {}
            }
            job.avgFailed = true;
        });
    }

    function pollAvgReadback(job) {
        if (!jobStillLive(job)) return {done: true, aborted: true};
        if (job.avgFailed) return {done: true, failed: true};
        if (job.avgVal) return {done: true, avg: job.avgVal};
        if (!job.avgSync) return {done: true, failed: true};
        const gl = renderer?.getContext?.();
        if (!gl || gl.isContextLost?.()) {
            clearJobSync(job);
            return {done: true, aborted: true};
        }
        const ALREADY_SIGNALED = gl.ALREADY_SIGNALED ?? 0x911A;
        const TIMEOUT_EXPIRED = gl.TIMEOUT_EXPIRED ?? 0x911B;
        const CONDITION_SATISFIED = gl.CONDITION_SATISFIED ?? 0x911C;
        const isSignaled = s => s === ALREADY_SIGNALED || s === CONDITION_SATISFIED;
        // WebGL2 MAX_CLIENT_WAIT_TIMEOUT_WEBGL is 0 on Chromium; always poll non-blocking with timeout 0.
        const status = gl.clientWaitSync(job.avgSync, 0, 0);
        if (!jobStillLive(job)) {
            clearJobSync(job);
            return {done: true, aborted: true};
        }
        if (status === TIMEOUT_EXPIRED) {
            job.avgPollCount = (job.avgPollCount || 0) + 1;
            const elapsed = clock() - (job.avgStartMs ?? clock());
            // One poll a frame: a slow device needs more than two seconds, a busy one more than a few polls.
            if (job.avgPollCount < 30 || elapsed < 2000) return {done: false};
        }
        clearJobSync(job);
        if (!isSignaled(status) || !avgPbo || gl.isContextLost?.()) {
            return {done: true, failed: true};
        }
        avgReadBuf.fill(0);
        try {
            gl.bindBuffer(gl.PIXEL_PACK_BUFFER, avgPbo);
            gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, avgReadBuf);
        } catch {
            return {done: true, failed: true};
        } finally {
            if (!gl.isContextLost?.()) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
        }
        if (!jobStillLive(job)) return {done: true, aborted: true};
        if (!validAvgSample(avgReadBuf)) {
            return {done: true, failed: true};
        }
        const avg = new THREE.Vector3(avgReadBuf[0], avgReadBuf[1], avgReadBuf[2]);
        job.avgVal = avg;
        return {done: true, avg};
    }

    function renderBlurPass(job, level) {
        const srcDim = size >> (level - 1);
        const dstDim = size >> level;
        const rPrev = 1 - Math.sqrt(Math.max(0, 1 - (level - 1) / maxLod));
        const rCurr = 1 - Math.sqrt(Math.max(0, 1 - level / maxLod));
        const aPrev = rPrev * rPrev;
        const aCurr = rCurr * rCurr;
        const incAlpha2 = Math.max(0.0025, aCurr * aCurr - aPrev * aPrev);
        withFullCaptureState(() => {
            blurMat.uniforms.srcOct.value = stageMips[level - 1].texture;
            blurMat.uniforms.srcSize.value = srcDim;
            blurMat.uniforms.dstSize.value = dstDim;
            blurMat.uniforms.alpha2.value = incAlpha2;
            renderer.autoClear = false;
            renderer.setRenderTarget(stageMips[level]);
            renderer.render(blurScene, orthoCam);
        });
        if (!jobStillLive(job)) return;
        if (level === maxLod) startAvgPass(job);
    }

    function publishPlace(job, avg) {
        if (!jobStillLive(job)) {
            clearJobSync(job);
            releaseJobLayer(job);
            return;
        }
        const place = job.place;
        const oldLayer = place.layer;
        place.layer = job.dstLayer;
        job.dstLayer = -1;
        place.avg.copy(avg);
        place.ready = true;
        place.fresh = !job.staleDuringPostCube && !job.needsSettledCapture;
        place.avgRetries = 0;
        if (job.needsSettledCapture && place.needed) {
            // Keep the usable picture, but wait for settlement before repairing it.
            // Do not requeue here: that would capture repeatedly under the same unfinished sum.
            settledRepairs.add(place);
            dirtyPlaces.delete(place.index);
        } else if (job.staleDuringPostCube && place.needed) dirtyPlaces.add(place.index);
        place.captures++;
        capturedThisRound.add(place.id);
        if (place.slot >= 0 && place.slot < tableCap) {
            uniforms.bakedPlaceCentre.value[place.slot].w = place.layer;
            uniforms.bakedPlaceAvg.value[place.slot].set(place.avg.x, place.avg.y, place.avg.z, 1);
        }
        if (oldLayer >= 0 && oldLayer !== place.layer && !freeLayers.includes(oldLayer)) {
            freeLayers.push(oldLayer);
        }
        if (limited) syncPlaceUniforms();
        metrics.captures++;
        metrics.swaps++;
        metrics.lastPlaceMs = Math.max(0, clock() - job.startMs);
        activeJob = null;
        firstRequestAt = dirtyPlaces.size > 0 ? (limited ? firstRequestAt ?? clock() : clock()) : null;
    }

    function renderSwapPass(job) {
        if (!jobStillLive(job)) return;
        if (!freeLayers.length) rebuildFreeLayers();
        const dstLayer = freeLayers.pop();
        if (dstLayer === undefined) {
            cancelActiveJob(true);
            return;
        }
        // Job owns its spare layer from reservation; defer release while copy is on the stack.
        job.dstLayer = dstLayer;
        job.targetGen = targetGen;
        job.copying = true;
        try {
            withFullCaptureState(() => {
                renderer.autoClear = false;
                for (let level = 0; level <= maxLod; level++) {
                    if (!jobStillLive(job)) break;
                    const dim = size >> level;
                    arrayTarget.viewport.set(0, 0, dim, dim);
                    copyMat.uniforms.srcOct.value = stageMips[level].texture;
                    renderer.setRenderTarget(arrayTarget, dstLayer, level);
                    renderer.render(copyScene, orthoCam);
                    if (!jobStillLive(job)) break;
                }
            });
        } catch (err) {
            job.copying = false;
            if (activeJob === job) cancelActiveJob(true);
            else { clearJobSync(job); releaseJobLayer(job); }
            throw err;
        } finally {
            job.copying = false;
        }
        if (!jobStillLive(job)) {
            clearJobSync(job);
            releaseJobLayer(job);
            return;
        }
        const rb = pollAvgReadback(job);
        if (rb.aborted || !jobStillLive(job)) {
            clearJobSync(job);
            releaseJobLayer(job);
            return;
        }
        if (rb.failed) {
            failCaptureJob(job);
            return;
        }
        if (rb.done) {
            publishPlace(job, rb.avg);
        } else {
            job.stage = 'readback';
        }
    }

    function placeForPoint(point, normal = null, opts = {}) {
        return placeForPointIn(places, point, normal, opts);
    }

    function computeSlotLayout(nextPlaces, usedIndices, richAreaByIndex, richBoxesByIndex) {
        const yard = nextPlaces[0];
        const yardDirect = usedIndices ? usedIndices.has(0) : true;
        const neededRooms = [];
        for (let i = 1; i < nextPlaces.length; i++) {
            const p = nextPlaces[i];
            if (!usedIndices || usedIndices.has(p.index)) neededRooms.push(p);
        }
        const maxLayerNeeded = Number.isFinite(maxArrayLayers) ? Math.max(0, maxArrayLayers - 1) : Infinity;
        const roomCapNoOverflow = Math.max(0, Math.min(maxTableSlots - 1, yardDirect ? maxLayerNeeded - 1 : maxLayerNeeded));
        const roomCapWithOverflow = Math.max(0, Math.min(maxTableSlots - 1, maxLayerNeeded - 1));
        const roomCap = neededRooms.length <= roomCapNoOverflow ? roomCapNoOverflow : roomCapWithOverflow;
        let keptSet = null;
        let overflowSet = null;
        if (neededRooms.length > roomCap) {
            const ranked = [...neededRooms].sort((a, b) => {
                const areaA = richAreaByIndex?.get(a.index) ?? a.area ?? 0;
                const areaB = richAreaByIndex?.get(b.index) ?? b.area ?? 0;
                if (areaB !== areaA) return areaB - areaA;
                const rA = a.area ?? 0, rB = b.area ?? 0;
                if (rB !== rA) return rB - rA;
                return a.index - b.index;
            });
            keptSet = new Set(ranked.slice(0, roomCap));
            overflowSet = new Set(ranked.slice(roomCap));
        } else {
            keptSet = new Set(neededRooms);
            overflowSet = new Set();
        }

        const nextTablePlaces = [yard];
        const slotMap = new Map([[0, 0]]);
        const neededRoomSet = new Set();
        const yardNeeded = yardDirect || overflowSet.size > 0;
        const yardBoxes = richBoxesByIndex?.get(0) ? [...richBoxesByIndex.get(0)] : [];
        for (let i = 1; i < nextPlaces.length; i++) {
            const p = nextPlaces[i];
            if (keptSet.has(p)) {
                const slot = nextTablePlaces.length;
                nextTablePlaces.push(p);
                slotMap.set(p.index, slot);
                neededRoomSet.add(p.index);
            } else if (overflowSet.has(p)) {
                slotMap.set(p.index, 0);
                const extraBoxes = richBoxesByIndex?.get(p.index);
                if (extraBoxes) for (const b of extraBoxes) yardBoxes.push(b);
            }
        }
        const neededCap = tableCapacityFor(nextTablePlaces.length, maxTableSlots);
        return {
            nextTablePlaces,
            slotMap,
            neededRoomSet,
            yardNeeded,
            yardBoxes: yardBoxes.length ? yardBoxes : null,
            overflowCount: overflowSet.size,
            neededCap,
        };
    }

    function draftTable() {
        const nextPlaces = buildPlaces(plan, scene);
        let finalized = null;
        let committed = false;
        let aborted = false;
        const draft = {
            places: nextPlaces,
            get tableCapacity() { return finalized ? finalized.neededCap : tableCap; },
            get placeGroup() { return finalized ? finalized.uboHandle.group : placeUbo.group; },
            get _finalized() { return finalized; },
            finalize(usedIndices = null, richAreaByIndex = null, richBoxesByIndex = null, {frameOwned = false} = {}) {
                if (finalized) return finalized;
                const layout = computeSlotLayout(nextPlaces, usedIndices, richAreaByIndex, richBoxesByIndex);
                const reuseStore = !disposed && layout.neededCap === tableCap && placeUbo;
                const uboHandle = reuseStore ? placeUbo.retain() : makePlaceUniformsGroup(layout.neededCap);
                finalized = {
                    ...layout,
                    uboHandle,
                    frameOwned: Boolean(frameOwned),
                    tableCapacity: layout.neededCap,
                    placeGroup: uboHandle.group,
                    placeUboHandle: uboHandle,
                    overflowPlaces: layout.overflowCount,
                };
                return finalized;
            },
            _markCommitted() { committed = true; },
            abort() {
                if (!committed && !aborted) {
                    aborted = true;
                    finalized?.uboHandle?.release();
                }
            },
            placeForPoint: (point, normal = null, opts = {}) => placeForPointIn(nextPlaces, point, normal, opts),
        };
        return draft;
    }

    function commitTable(draft, usedIndices = null, richBoxesByIndex = null, richAreaByIndex = null) {
        if (disposed) return false;
        const prevById = new Map(places.map(p => [p.id, p]));
        const nextPlaces = draft.places;
        const ownFinalize = !draft._finalized;
        const fin = draft._finalized || draft.finalize(usedIndices, richAreaByIndex, richBoxesByIndex, {frameOwned: false});

        // Prepare every potentially throwing resource BEFORE mutating live state.
        const nextStates = nextPlaces.map(p => {
            const needed = p.index === 0 ? fin.yardNeeded : fin.neededRoomSet.has(p.index);
            const slot = fin.slotMap.has(p.index) ? fin.slotMap.get(p.index) : -1;
            const richBoxes = p.index === 0 ? fin.yardBoxes : (richBoxesByIndex?.get(p.index) || null);
            const prev = prevById.get(p.id);
            const unchanged = Boolean(prev && prev.centre.equals(p.centre) && prev.box.equals(p.box));
            return {p, needed, slot, richBoxes, prev, retainAverage: Boolean(limited && unchanged && prev.captures), preserve: Boolean(unchanged && needed && prev.ready && prev.layer >= 0)};
        });
        const neededCount = nextStates.filter(s => s.needed).length;
        const requiredDepth = neededCount > 0 ? (limited ? Math.min(neededCount, placeLimit) : neededCount) + 1 : 0;
        const liveDepth = arrayTarget ? arrayTarget.depth : 0;

        let preparedAlloc = null;
        let allocFailed = false;
        try {
            if (requiredDepth > 0 && (!arrayTarget || liveDepth < requiredDepth)) {
                const alloc = allocateArrayTarget(requiredDepth);
                if (alloc.ok) preparedAlloc = alloc;
                else allocFailed = true;
            }
            if (requiredDepth > 0 && (arrayTarget || preparedAlloc)) ensureAuxTargets();
        } catch (err) {
            preparedAlloc?.target?.dispose?.();
            if (ownFinalize) draft.abort();
            throw err;
        }

        // Everything prepared cleanly: now publish atomically!
        cancelActiveJob(false);
        cancelPendingGrowth();
        growthDeferred = false;

        for (const s of nextStates) {
            const {p, needed, slot, richBoxes, prev, preserve: keep} = s;
            p.needed = needed;
            p.slot = slot;
            p.richBoxes = richBoxes;
            p.avgRetries = 0;
            if (keep) {
                p.layer = prev.layer;
                p.ready = true;
                p.fresh = prev.fresh;
                p.avg.copy(prev.avg);
                p.captures = prev.captures;
            } else {
                p.layer = -1;
                p.ready = false;
                p.fresh = false;
                if (s.retainAverage) p.avg.copy(prev.avg);
                else p.avg.set(0, 0, 0);
                p.captures = s.retainAverage ? prev.captures : 0;
            }
        }

        places = nextPlaces;
        tablePlaces = fin.nextTablePlaces;
        overflowPlaces = fin.overflowCount;
        pendingTableRefresh = false;
        draft._markCommitted?.();
        if (fin.uboHandle !== placeUbo) {
            bindPlaceUbo(fin.uboHandle, fin.neededCap);
        }
        if (!fin.frameOwned) {
            // Standalone commit (no frame holds a ref): release draft's ref so store alone owns it.
            fin.uboHandle.release();
        }

        if (allocFailed) {
            growthDeferred = true;
            metrics.growthErrors++;
            if (arrayTarget) rebuildFreeLayers();
        } else if (preparedAlloc) {
            const oldArray = arrayTarget;
            formatInfo = preparedAlloc.format;
            fallbackUsed = preparedAlloc.fallback;
            const toCopy = oldArray
                ? places.filter(p => p.ready && p.layer >= 0 && p.layer < oldArray.depth && p.layer < preparedAlloc.target.depth)
                : [];
            if (oldArray && toCopy.length > 0) {
                pendingGrowth = {oldTarget: oldArray, newTarget: preparedAlloc.target, toCopy, cursor: 0};
            } else {
                arrayTarget = preparedAlloc.target;
                targetGen++;
                uniforms.bakedRefl.value = arrayTarget.texture;
                oldArray?.dispose();
                rebuildFreeLayers();
            }
        } else {
            rebuildFreeLayers();
        }

        syncPlaceUniforms();
        dirtyPlaces = new Set();
        for (const p of places) if (p.needed && !p.fresh) dirtyPlaces.add(p.index);
        if (limited) {
            settledRepairs.clear();
            startRound(true);
        }
        if (dirtyPlaces.size === 0) firstRequestAt = null;
        resetWarmup({dropAll: false});
        return true;
    }

    function request(reason = 'light') {
        if (disposed) return;
        const now = clock();
        growthDeferred = false;
        capturedThisRound.clear();
        for (const p of places) {
            if (!p.needed) continue;
            p.fresh = false;
            p.avgRetries = 0;
            dirtyPlaces.add(p.index);
        }
        if (limited) {
            settledRepairs.clear();
            startRound(true);
        }
        if (reason === 'immediate' || reason === 'init') {
            cancelActiveJob(true);
            debounceUntil = now;
            firstRequestAt = null;
            return;
        }
        if (firstRequestAt === null && (dirtyPlaces.size > 0 || activeJob)) firstRequestAt = now;
        debounceUntil = now + LIGHT_DEBOUNCE_MS;
        // Drop a capture in progress ONLY if continuing it would mix two different lights before the 5 s deadline.
        if (activeJob) {
            if (activeJob.stage === 'face' && activeJob.index > 0) {
                const overdueNow = activeJob.overdueCapture
                    || (firstRequestAt !== null && (now - firstRequestAt) >= MAX_LIGHT_WAIT_MS);
                if (overdueNow) {
                    activeJob.overdueCapture = true;
                    activeJob.staleDuringPostCube = true;
                } else {
                    cancelActiveJob(true);
                }
            } else if (activeJob.stage !== 'face') {
                // All 6 faces were already rendered under one consistent light; let fold/blur/swap finish!
                activeJob.staleDuringPostCube = true;
            }
        }
    }

    function moreCaptureWork() {
        const next = pickNextPlace();
        // Out-of-view staleness is not a pending light burst. A later request
        // must receive its own debounce and deadline; continuous light still
        // retains its deadline while visible captures are still waiting.
        if (!activeJob && !next) firstRequestAt = null;
        return Boolean(next || settledRepairs.size);
    }

    // Capture steps run between frames, never with a renderer scissor override open (see preserveRenderer).
    function step({still = false} = {}) {
        if (disposed || lost || !still || utilityTimedOut) return false;
        if (growthDeferred) return false;
        const now = clock();
        if (limited && !roundPlaces) startRound();
        if (sum?.settled !== false && settledRepairs.size) {
            for (const place of settledRepairs) {
                if (place.needed && places[place.index] === place) {
                    place.fresh = false;
                    dirtyPlaces.add(place.index);
                }
            }
            settledRepairs.clear();
        }
        const overdue = firstRequestAt !== null && (now - firstRequestAt) >= MAX_LIGHT_WAIT_MS;
        // Once the 5 s deadline has passed, do not return early only because the light sum is unsettled.
        if (sum && sum.settled === false && !overdue && !activeJob?.overdueCapture) {
            // The light is changing: faces drawn so far must not share a cube with later ones.
            if (activeJob?.stage === 'face' && activeJob.index > 0) cancelActiveJob(true);
            return settledRepairs.size > 0;
        }

        ensureTargets();
        if (growthDeferred || (!arrayTarget && !pendingGrowth)) return false;

        // Drain incremental array growth copies before warming up or capturing new faces.
        if (pendingGrowth) {
            const t0 = performance.now();
            const ok = stepGrowthCopy();
            metrics.steps++;
            metrics.lastStepMs = performance.now() - t0;
            if (!ok || growthDeferred || !arrayTarget) return false;
            return Boolean(pendingGrowth || activeJob || moreCaptureWork());
        }

        if (!activeJob && now < debounceUntil && !overdue) return false;

        // Reconcile warmup targets & program validity before any warm-up batch or face draw.
        const reconciled = activeJob ? activeJob.stage === 'face' : Boolean(pickNextPlace());
        if (reconciled) {
            reconcileWarmup();
            if (utilityTimedOut) return false;
        }

        // Warm up capture programs (async links + budgeted first-draw into scratch targets) before any face draws.
        if (!captureWarmed) {
            if (!activeJob && !pickNextPlace()) return moreCaptureWork();
            const t0 = performance.now();
            if (stepWarmup(reconciled)) {
                metrics.steps++;
                metrics.lastStepMs = performance.now() - t0;
                return true;
            }
            if (utilityTimedOut) return false;
        }

        if (!activeJob) {
            const next = pickNextPlace();
            if (!next) return moreCaptureWork();
            dirtyPlaces.delete(next.index);
            activeJob = {
                place: next,
                stage: 'face',
                index: 0,
                startMs: now,
                dstLayer: -1,
                targetGen,
                copying: false,
                avgSync: null,
                avgPollCount: 0,
                avgVal: null,
                avgFailed: false,
                staleDuringPostCube: false,
                overdueCapture: overdue,
            };
        }

        const t0 = performance.now();
        const job = activeJob;
        // Only the faces see the light; the later stages work on what they drew.
        if (job.stage === 'face') job.needsSettledCapture ||= sum?.settled === false;
        if (job.stage === 'face') {
            renderCubeFace(job.place, job.index);
            if (jobStillLive(job)) {
                job.index++;
                if (job.index >= 6) {
                    job.stage = 'fold';
                    job.index = 0;
                }
            }
        } else if (job.stage === 'fold') {
            renderFoldPass();
            if (jobStillLive(job)) {
                job.stage = 'blur';
                job.index = 1;
            }
        } else if (job.stage === 'blur') {
            renderBlurPass(job, job.index);
            if (jobStillLive(job)) {
                job.index++;
                if (job.index > maxLod) {
                    job.stage = 'swap';
                    job.index = 0;
                }
            }
        } else if (job.stage === 'swap') {
            renderSwapPass(job);
        } else if (job.stage === 'readback') {
            const rb = pollAvgReadback(job);
            if (rb.aborted || !jobStillLive(job)) {
                clearJobSync(job);
                releaseJobLayer(job);
            } else if (rb.failed) {
                failCaptureJob(job);
            } else if (rb.done) {
                publishPlace(job, rb.avg);
            }
        }
        metrics.steps++;
        metrics.lastStepMs = performance.now() - t0;
        if (disposed || lost) return false;
        if (activeJob) return true;
        return moreCaptureWork();
    }

    function contextLost(event) {
        event.preventDefault();
        lost = true;
        settledRepairs.clear();
        contextGen++;
        targetGen++;
        cancelActiveJob(false);
        cancelPendingGrowth();
        growthDeferred = false;
        avgPbo = null;
        blitReadFbo = null;
        blitDrawFbo = null;
        resetWarmup({dropAll: true});
        for (const p of places) {
            p.layer = -1;
            p.fresh = false;
            p.ready = false;
            p.avgRetries = 0;
            if (p.needed) dirtyPlaces.add(p.index);
        }
        syncPlaceUniforms();
    }

    function contextRestored() {
        lost = false;
        contextGen++;
        growthDeferred = false;
        disposeTargets();
        if (limited) startRound(true);
        ensureTargets();
        debounceUntil = 0;
        firstRequestAt = null;
        resetWarmup({dropAll: true});
        syncPlaceUniforms();
    }

    renderer?.domElement?.addEventListener?.('webglcontextlost', contextLost);
    renderer?.domElement?.addEventListener?.('webglcontextrestored', contextRestored);

    const api = {
        get texture() { return arrayTarget?.texture ?? null; },
        get places() { return places; },
        get tableCapacity() { return tableCap; },
        get placeGroup() { return placeUbo.group; },
        isDisposed() { return disposed; },
        uniforms,
        placeForPoint,
        draftTable,
        commitTable,
        cancelCapture() { cancelActiveJob(true); },
        needsFrameRebuild(frameTable) {
            if (pendingTableRefresh) return true;
            if (!frameTable) return true;
            const next = buildPlaces(plan, scene);
            return !samePlaceTable(frameTable, next);
        },
        apply(target = boundFrame) {
            if (disposed) return false;
            if (target && typeof target.setReflections === 'function') {
                boundFrame = target;
                target.setReflections(api);
            }
            const draft = draftTable();
            const changed = !samePlaceTable(places, draft.places);
            if (boundFrame) {
                // Defer table & array allocation until the owning frame's apply() reports rich usage.
                draft.abort();
                if (changed || !boundFrame.hasState?.()) pendingTableRefresh = true;
                return changed;
            }
            try {
                commitTable(draft);
            } catch (err) {
                draft.abort();
                throw err;
            }
            return changed;
        },
        request,
        setSun(direction, rgb, skyFill = null) {
            if (skyFill) {
                uniforms.bakedSkyFillLum.value.set(
                    lumaOf(skyFill.top), lumaOf(skyFill.side), lumaOf(skyFill.bottom));
            }
            if (direction && rgb) {
                const d = Array.isArray(direction) || ArrayBuffer.isView(direction)
                    ? direction : [direction.x, direction.y, direction.z];
                const len = Math.hypot(d[0], d[1], d[2]);
                if (len > 1e-6) {
                    uniforms.bakedSunDir.value.set(d[0] / len, d[1] / len, d[2] / len);
                    uniforms.bakedSunRgb.value.set(
                        Math.max(0, rgb[0] || 0), Math.max(0, rgb[1] || 0), Math.max(0, rgb[2] || 0));
                    return;
                }
            }
            uniforms.bakedSunRgb.value.set(0, 0, 0);
        },
        setLight(look) {
            if (look?.fill) {
                const addSky = (c, i) => (c?.[i] || 0) + (look.sky?.[i] || 0);
                const top = [addSky(look.fill.top, 0), addSky(look.fill.top, 1), addSky(look.fill.top, 2)];
                const side = [addSky(look.fill.side, 0), addSky(look.fill.side, 1), addSky(look.fill.side, 2)];
                const bottom = [addSky(look.fill.bottom, 0), addSky(look.fill.bottom, 1), addSky(look.fill.bottom, 2)];
                uniforms.bakedSkyFillLum.value.set(lumaOf(top), lumaOf(side), lumaOf(bottom));
            } else {
                uniforms.bakedSkyFillLum.value.set(0, 0, 0);
            }
            api.setSun(look?.sun?.direction ?? null, look?.sun?.rgb ?? null);
        },
        step,
        viewChanged: startRound,
        get settled() {
            if (disposed || lost) return false;
            // Nothing more happens without a new request: no program for captures, or a failed array growth.
            if (utilityTimedOut || growthDeferred) return true;
            if (limited) return !pendingGrowth && !activeJob && !settledRepairs.size && !pickNextPlace();
            return settledRepairs.size === 0 && !pendingGrowth && !activeJob && dirtyPlaces.size === 0
                && places.every(p => !p.needed || p.fresh || isExhausted(p));
        },
        stats() {
            const perPlaceBytes = mipBytes(size, maxLod, formatInfo.bytesPerTexel);
            const allocatedLayers = arrayTarget ? arrayTarget.depth : 0;
            const neededPlaces = places.filter(p => p.needed).length;
            const exhaustedPlaces = places.filter(isExhausted).length;
            const arrayBytes = perPlaceBytes * allocatedLayers;
            const logicalArrayBytes = perPlaceBytes * (limited ? places.filter(p => p.needed && (p.ready || roundPlaces?.has(p.id))).length : neededPlaces);
            const cubeBytes = cubeTarget ? size * size * 6 * formatInfo.bytesPerTexel + size * size * 4 : 0;
            const stagingBytes = stageMips.length ? perPlaceBytes : 0;
            return {
                places: places.length,
                neededPlaces,
                placeLimit,
                capturedThisRound: capturedThisRound.size,
                flatPlaces: places.filter(p => p.needed && !p.ready).length,
                exhaustedPlaces,
                overflowPlaces,
                allocatedLayers,
                shrinkPolicy: limited ? 'release-stale' : 'never',
                tableCapacity: tableCap,
                size,
                maxLod,
                format: formatInfo.name,
                fallbackUsed,
                steps: metrics.steps,
                captures: metrics.captures,
                swaps: metrics.swaps,
                pending: dirtyPlaces.size + (activeJob ? 1 : 0),
                activeCapture: Boolean(activeJob),
                captureWarmed,
                utilityTimedOut,
                warmupTargets: targets.size,
                warmupPrograms: programs.size,
                warmupQueued: warmupQueue.length,
                warmupPending: linkingKeys.size,
                warmupDrawQueued: warmupDrawQueue.length,
                extraCapturePrograms: metrics.extraCapturePrograms,
                timedOutPrograms: metrics.timedOutPrograms,
                readbackFailures: metrics.readbackFailures,
                growthErrors: metrics.growthErrors,
                settled: api.settled,
                lastStepMs: metrics.lastStepMs,
                lastReconcileMs: metrics.lastReconcileMs,
                lastPlaceMs: metrics.lastPlaceMs,
                lastFaceDraws: metrics.lastFaceDraws,
                lastFaceTriangles: metrics.lastFaceTriangles,
                lastFaceIndexUploadBytes: metrics.lastFaceIndexUploadBytes,
                indexUploadBytes: metrics.indexUploadBytes,
                maxFragmentUniformVectors: glCaps.maxFragmentUniformVectors,
                maxUniformBlockSize: glCaps.maxUniformBlockSize,
                maxArrayTextureLayers: glCaps.maxArrayTextureLayers,
                graphicsBytes: {
                    array: arrayBytes,
                    logicalArray: logicalArrayBytes,
                    cube: cubeBytes,
                    staging: stagingBytes,
                    total: arrayBytes + cubeBytes + stagingBytes,
                },
            };
        },
        dispose() {
            if (disposed) return;
            disposed = true;
            cancelActiveJob(false);
            cancelPendingGrowth();
            growthDeferred = false;
            dirtyPlaces.clear();
            settledRepairs.clear();
            resetWarmup({dropAll: true});
            renderer?.domElement?.removeEventListener?.('webglcontextlost', contextLost);
            renderer?.domElement?.removeEventListener?.('webglcontextrestored', contextRestored);
            disposeTargets();
            uniforms.bakedRefl.value = null;
            uniforms.bakedPlaceCount.value = 0;
            for (let i = 0; i < tableCap; i++) {
                uniforms.bakedPlaceCentre.value[i].set(0, 0, 0, -1);
                uniforms.bakedPlaceAvg.value[i].set(0, 0, 0, 0);
            }
            placeUbo.release();
            foldMat.dispose();
            blurMat.dispose();
            copyMat.dispose();
            avgMat.dispose();
            quadGeo.dispose();
            boundFrame?.onReflectionsDisposed?.(api);
        },
    };
    return api;
}
