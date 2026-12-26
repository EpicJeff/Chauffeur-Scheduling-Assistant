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
const TABLE_STEP = 32;

export function tableCapacityFor(count) {
    return Math.max(TABLE_STEP, Math.ceil(Math.max(1, count) / TABLE_STEP) * TABLE_STEP);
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

// Copy one mip from an older 2D texture array layer when growing the array target.
const COPY_ARRAY_FRAGMENT = `
precision highp float;
uniform highp sampler2DArray srcArray;
uniform int srcLayer;
uniform int srcLevel;
out vec4 outColor;
void main() {
    outColor = texelFetch(srcArray, ivec3(ivec2(gl_FragCoord.xy), srcLayer), srcLevel);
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
        layer: -1,
        buildingId: null,
        roomId: null,
        centre: yardCentre,
        box: yardBox,
        polygon: null,
        hasExteriorView: true,
        needed: true,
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
            layer: -1,
            needed: true,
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

function checkFormatComplete(renderer, size, layers, maxLod, formatInfo) {
    const gl = renderer?.getContext?.();
    if (!gl || gl.isContextLost?.()) return {ok: true, target: createArrayTarget(size, layers, maxLod, formatInfo)};
    if (!gl.getExtension?.('EXT_color_buffer_float')) return {ok: false, target: null};
    const target = createArrayTarget(size, layers, maxLod, formatInfo);
    const ok = preserveRenderer(renderer)(() => {
        renderer.setRenderTarget(target, 0, 0);
        if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) return false;
        if (maxLod >= 1) {
            renderer.setRenderTarget(target, 0, 1);
            if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) return false;
        }
        return true;
    });
    if (!ok) {
        target.dispose();
        return {ok: false, target: null};
    }
    return {ok: true, target};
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
    clock = () => performance.now(),
    sky = () => null,
    uncut = () => null,
} = {}) {
    if (!Number.isInteger(size) || size < 16 || (size & (size - 1)) !== 0) {
        throw new Error(`Reflection size must be a power of two >= 16, got ${size}`);
    }
    const maxLod = Math.max(1, Math.round(Math.log2(size)) - 2);
    let places = buildPlaces(plan, scene);
    let tableCap = tableCapacityFor(places.length);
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
    let freeLayers = [];

    const captureScene = new THREE.Scene();
    captureScene.name = 'baked-refl-capture';
    captureScene.matrixWorldAutoUpdate = false;

    // Shared fullscreen quad + passes (created once, disposed on dispose()).
    const quadGeo = new THREE.BufferGeometry();
    quadGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1]), 2));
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

    const copyArrayMat = new THREE.RawShaderMaterial({
        name: 'baked-refl-copy-array',
        glslVersion: THREE.GLSL3,
        vertexShader: FULLSCREEN_VERTEX,
        fragmentShader: COPY_ARRAY_FRAGMENT,
        uniforms: {srcArray: {value: null}, srcLayer: {value: 0}, srcLevel: {value: 0}},
        depthTest: false, depthWrite: false, toneMapped: false, blending: THREE.NoBlending,
    });
    const copyArrayScene = new THREE.Scene();
    copyArrayScene.name = 'baked-refl-copy-array';
    const copyArrayMesh = new THREE.Mesh(quadGeo, copyArrayMat);
    copyArrayMesh.frustumCulled = false;
    copyArrayScene.add(copyArrayMesh);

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

    // Uniforms shared directly by all rich materials (sized in steps of TABLE_STEP, 0 extra samplers).
    const uniforms = {
        bakedRefl: {value: null},
        bakedReflMaxLod: {value: maxLod},
        bakedReflSize: {value: size},
        bakedPlaceCount: {value: places.length},
        bakedPlaceCentre: {value: Array.from({length: tableCap}, () => new THREE.Vector4(0, 0, 0, -1))},
        bakedPlaceMin: {value: Array.from({length: tableCap}, () => new THREE.Vector4())},
        bakedPlaceMax: {value: Array.from({length: tableCap}, () => new THREE.Vector4())},
        bakedPlaceAvg: {value: Array.from({length: tableCap}, () => new THREE.Vector4())},
        bakedCaptureMode: {value: 0},
        bakedSunDir: {value: new THREE.Vector3(0, 1, 0)},
        bakedSunRgb: {value: new THREE.Vector3(0, 0, 0)},
        bakedSkyFillLum: {value: new THREE.Vector3(0, 0, 0)},
    };

    function ensureUniformCapacity(cap) {
        if (cap <= tableCap) return;
        tableCap = cap;
        while (uniforms.bakedPlaceCentre.value.length < tableCap) {
            uniforms.bakedPlaceCentre.value.push(new THREE.Vector4(0, 0, 0, -1));
            uniforms.bakedPlaceMin.value.push(new THREE.Vector4());
            uniforms.bakedPlaceMax.value.push(new THREE.Vector4());
            uniforms.bakedPlaceAvg.value.push(new THREE.Vector4());
        }
    }

    function syncPlaceUniforms() {
        ensureUniformCapacity(tableCapacityFor(places.length));
        uniforms.bakedPlaceCount.value = places.length;
        for (let i = 0; i < tableCap; i++) {
            const p = places[i];
            if (p) {
                uniforms.bakedPlaceCentre.value[i].set(p.centre.x, p.centre.y, p.centre.z, p.ready && p.layer >= 0 ? p.layer : -1);
                uniforms.bakedPlaceMin.value[i].set(p.box.min.x, p.box.min.y, p.box.min.z, 0);
                uniforms.bakedPlaceMax.value[i].set(p.box.max.x, p.box.max.y, p.box.max.z, 0);
                uniforms.bakedPlaceAvg.value[i].set(p.avg.x, p.avg.y, p.avg.z, p.ready && p.layer >= 0 ? 1 : 0);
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

    function disposeTargets() {
        deleteAvgPbo();
        arrayTarget?.dispose(); arrayTarget = null;
        cubeTarget?.dispose(); cubeTarget = null;
        avgTarget?.dispose(); avgTarget = null;
        for (const rt of stageMips) rt.dispose();
        stageMips = [];
        cubeCamera = null;
        freeLayers = [];
    }

    function copyPreservedLayers(oldTarget, newTarget) {
        const gl = renderer?.getContext?.();
        if (!oldTarget || !renderer || !gl || gl.isContextLost?.()) return;
        const toCopy = places.filter(p => p.ready && p.layer >= 0 && p.layer < oldTarget.depth && p.layer < newTarget.depth);
        if (!toCopy.length) return;
        withFullCaptureState(() => {
            renderer.autoClear = false;
            copyArrayMat.uniforms.srcArray.value = oldTarget.texture;
            for (const p of toCopy) {
                copyArrayMat.uniforms.srcLayer.value = p.layer;
                for (let level = 0; level <= maxLod; level++) {
                    const dim = size >> level;
                    newTarget.viewport.set(0, 0, dim, dim);
                    copyArrayMat.uniforms.srcLevel.value = level;
                    renderer.setRenderTarget(newTarget, p.layer, level);
                    renderer.render(copyArrayScene, orthoCam);
                }
            }
            copyArrayMat.uniforms.srcArray.value = null;
        });
    }

    function ensureTargets({allowShrink = false} = {}) {
        const neededCount = places.filter(p => p.needed).length;
        // Always allocate at least neededCount + 1 layers so there is >= 1 spare layer for atomic swaps.
        const requiredDepth = Math.max(2, neededCount + 1);
        const canReuse = arrayTarget
            && arrayTarget.depth >= requiredDepth
            && (!allowShrink || arrayTarget.depth === requiredDepth);
        if (canReuse && cubeTarget && avgTarget && stageMips.length === maxLod + 1) {
            if (!freeLayers.length) rebuildFreeLayers();
            return;
        }
        const oldArray = arrayTarget;
        arrayTarget = null;

        let checked = checkFormatComplete(renderer, size, requiredDepth, maxLod, FORMAT_R11F);
        if (checked.ok) {
            formatInfo = FORMAT_R11F;
            fallbackUsed = false;
            arrayTarget = checked.target;
        } else {
            formatInfo = FORMAT_RGBA16F;
            fallbackUsed = true;
            checked = checkFormatComplete(renderer, size, requiredDepth, maxLod, FORMAT_RGBA16F);
            arrayTarget = checked.target || createArrayTarget(size, requiredDepth, maxLod, FORMAT_RGBA16F);
        }
        if (oldArray) {
            try {
                copyPreservedLayers(oldArray, arrayTarget);
            } catch {
                for (const p of places) { p.layer = -1; p.ready = false; p.fresh = false; }
            }
            oldArray.dispose();
        }
        uniforms.bakedRefl.value = arrayTarget.texture;
        rebuildFreeLayers();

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
    }

    const preserve = renderer ? preserveRenderer(renderer) : fn => fn();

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

    ensureTargets();
    syncPlaceUniforms();

    // Scheduler & warmup state
    let dirtyPlaces = new Set(places.filter(p => p.needed).map(p => p.index));
    let debounceUntil = 0;
    let firstRequestAt = null;
    let droppedOverdue = false;
    let activeJob = null; // {place, stage: 'face'|'fold'|'blur'|'swap'|'readback', index, startMs, dstLayer, avgSync, avgPollCount, avgVal, staleDuringPostCube}
    let captureWarmed = false;
    let warmupQueue = null; // array of warmup jobs: {meshes, materials, scene, camera, target}
    let warmupPending = []; // active linking programs
    let warmupSyncPolls = 0;
    let warmupLastPollMs = 0;
    let warmupKeys = new Set();
    let pendingTableRefresh = false;

    const frustum = new THREE.Frustum();
    const faceFrustum = new THREE.Frustum();
    const projScreen = new THREE.Matrix4();
    const camPos = new THREE.Vector3();
    const avgReadBuf = new Float32Array(4);
    const metrics = {
        steps: 0,
        captures: 0,
        swaps: 0,
        lastStepMs: 0,
        lastPlaceMs: 0,
        lastFaceDraws: 0,
        lastFaceTriangles: 0,
        extraCapturePrograms: 0,
    };

    function clearJobSync(job) {
        if (!job?.avgSync) return;
        const gl = renderer?.getContext?.();
        if (gl && !gl.isContextLost?.()) {
            try { gl.deleteSync?.(job.avgSync); } catch {}
        }
        job.avgSync = null;
    }

    function cancelActiveJob(requeue = true) {
        if (!activeJob) return;
        const job = activeJob;
        activeJob = null;
        clearJobSync(job);
        if (job.dstLayer >= 0 && job.dstLayer !== job.place.layer && !freeLayers.includes(job.dstLayer)) {
            freeLayers.push(job.dstLayer);
        }
        if (requeue && job.place && job.place.needed && places[job.place.index] === job.place) {
            dirtyPlaces.add(job.place.index);
        }
    }

    function resetWarmup() {
        captureWarmed = false;
        warmupQueue = null;
        warmupPending = [];
        warmupSyncPolls = 0;
        warmupLastPollMs = 0;
        warmupKeys = new Set();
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

    function pickNextPlace() {
        if (!dirtyPlaces.size) return null;
        let hasCamera = false;
        if (camera?.matrixWorldInverse && camera?.projectionMatrix) {
            camera.updateMatrixWorld?.();
            camera.getWorldPosition(camPos);
            projScreen.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
            frustum.setFromProjectionMatrix(projScreen);
            hasCamera = true;
        }

        const visible = [];
        for (const idx of [...dirtyPlaces]) {
            const p = places[idx];
            if (!p || !p.needed) { dirtyPlaces.delete(idx); continue; }
            if (isPlaceInView(p, hasCamera)) visible.push(p);
        }
        if (!visible.length) return null;
        if (!hasCamera) return visible[0];

        visible.sort((a, b) => {
            const aIn = a.kind === 'room' && a.box.containsPoint(camPos) ? 0 : 1;
            const bIn = b.kind === 'room' && b.box.containsPoint(camPos) ? 0 : 1;
            if (aIn !== bIn) return aIn - bIn;
            return a.centre.distanceToSquared(camPos) - b.centre.distanceToSquared(camPos);
        });
        return visible[0];
    }

    function initWarmupQueue() {
        warmupQueue = [];
        warmupPending = [];
        warmupKeys = new Set();
        if (!renderer?.createProgramWarmup) {
            captureWarmed = true;
            return;
        }
        // 1. Utility fullscreen passes (fold, blur, copy, avg) — prevents the ~135 ms first-blur spike!
        foldMat.uniforms.cubeMap.value = cubeTarget.texture;
        blurMat.uniforms.srcOct.value = stageMips[0].texture;
        copyMat.uniforms.srcOct.value = stageMips[0].texture;
        avgMat.uniforms.srcOct.value = stageMips[Math.max(0, maxLod - 1)].texture;
        warmupQueue.push(
            {meshes: [foldMesh], materials: new Map([[foldMesh, foldMat]]), warmScene: foldScene, warmCam: orthoCam, target: stageMips[0]},
            {meshes: [blurMesh], materials: new Map([[blurMesh, blurMat]]), warmScene: blurScene, warmCam: orthoCam, target: stageMips[Math.min(1, maxLod)]},
            {meshes: [copyMesh], materials: new Map([[copyMesh, copyMat]]), warmScene: copyScene, warmCam: orthoCam, target: arrayTarget},
            {meshes: [avgMesh], materials: new Map([[avgMesh, avgMat]]), warmScene: avgScene, warmCam: orthoCam, target: avgTarget},
        );
        // 2. Scene capture meshes (plain Baked batches, rich-as-plain capture batches, and Baked plant cards)
        const targets = boundFrame?.captureWarmupTargets?.();
        if (targets?.meshes?.length) {
            const faceCam = cubeCamera.children[0];
            captureScene.background = sky?.() ?? scene?.background ?? null;
            captureScene.fog = scene?.fog ?? null;
            for (const mesh of targets.meshes) {
                const mat = targets.materials.get(mesh) || mesh.material;
                warmupQueue.push({
                    meshes: [mesh],
                    materials: new Map([[mesh, mat]]),
                    warmScene: captureScene,
                    warmCam: faceCam,
                    target: cubeTarget,
                });
            }
        }
    }

    function stepWarmup() {
        if (captureWarmed) return false;
        if (!warmupQueue) initWarmupQueue();
        if (captureWarmed) return false;

        // Wait for any submitted capture programs to finish linking before submitting more or drawing.
        if (warmupPending.length) {
            if (!warmupPending.every(programReady)) {
                const nowMs = performance.now();
                // Real animation loops yield between steps (dt >= 0.5 ms), so wait asynchronously
                // without ever blocking. Only tight synchronous test loops (0 ms between polls) flush.
                if (nowMs - warmupLastPollMs >= 0.5) warmupSyncPolls = 0;
                else warmupSyncPolls++;
                warmupLastPollMs = nowMs;
                const gl = renderer?.getContext?.();
                if (warmupSyncPolls < 6 || !gl?.getProgramParameter) return true;
                gl.flush?.();
            }
            warmupSyncPolls = 0;
            for (const prog of warmupPending) {
                if (!Object.hasOwn(prog, 'program') || prog.program !== undefined) prog.getUniforms?.();
            }
            warmupPending.length = 0;
            if (!warmupQueue.length) captureWarmed = true;
            return true;
        }

        if (!warmupQueue.length) {
            captureWarmed = true;
            return false;
        }

        // Submit 1 program per step so even a heavy blur/scene shader never blocks > 50 ms on a cold cache.
        const maxSubmit = 1;
        withFullCaptureState(() => {
            while (warmupQueue.length && warmupPending.length < maxSubmit) {
                const item = warmupQueue.shift();
                const warm = renderer.createProgramWarmup(item.meshes, item.warmCam, item.warmScene, {
                    materials: item.materials,
                    programKeys: warmupKeys,
                    destination: item.target,
                    shadows: false,
                    prepare() {},
                });
                for (const prog of warm) {
                    if (prog) {
                        warmupPending.push(prog);
                        metrics.extraCapturePrograms++;
                    }
                }
            }
        });
        warmupSyncPolls = 0;
        warmupLastPollMs = performance.now();
        if (!warmupPending.length && !warmupQueue.length) captureWarmed = true;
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
                if (useFrameCapture) {
                    captureScene.background = (captureSky !== null && captureSky !== undefined)
                        ? captureSky : (scene?.background ?? null);
                    captureScene.fog = scene?.fog ?? null;
                    restoreCapture = boundFrame.populateCaptureScene(captureScene, {
                        place,
                        frustum: faceFrustum,
                        places,
                    });
                    renderer.render(captureScene, faceCam);
                } else if (scene) {
                    scene.traverse(o => {
                        if (o.visible && isExcludedFromCapture(o)) {
                            hidden.push(o);
                            o.visible = false;
                        }
                    });
                    if (captureSky !== null && captureSky !== undefined) scene.background = captureSky;
                    renderer.render(scene, faceCam);
                }
                if (renderer.info?.render) {
                    metrics.lastFaceDraws = Math.max(0, renderer.info.render.calls - callsBefore);
                    metrics.lastFaceTriangles = Math.max(0, renderer.info.render.triangles - trisBefore);
                }
            } catch (err) {
                firstError = err;
            } finally {
                captureClean(restoreCapture);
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
            renderer.render(avgScene, orthoCam);

            const gl = renderer?.getContext?.();
            if (gl && !gl.isContextLost?.() && gl.PIXEL_PACK_BUFFER && gl.fenceSync && gl.getBufferSubData && gl.createBuffer) {
                if (!avgPbo) {
                    const pbo = gl.createBuffer();
                    if (pbo) {
                        try {
                            gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pbo);
                            gl.bufferData(gl.PIXEL_PACK_BUFFER, 16, gl.STREAM_READ);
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
                            job.avgPollCount = 0;
                            return;
                        }
                    }
                }
            }
            // Fallback for non-PBO renderers (e.g. Node MockRenderer)
            if (renderer?.readRenderTargetPixels && gl && !gl.isContextLost?.()) {
                try {
                    renderer.readRenderTargetPixels(avgTarget, 0, 0, 1, 1, avgReadBuf);
                    job.avgVal = new THREE.Vector3(
                        Math.max(0, avgReadBuf[0] || 0),
                        Math.max(0, avgReadBuf[1] || 0),
                        Math.max(0, avgReadBuf[2] || 0),
                    );
                    return;
                } catch {}
            }
            job.avgVal = new THREE.Vector3(0.5, 0.5, 0.5);
        });
    }

    function pollAvgReadback(job) {
        if (job.avgVal) return {done: true, avg: job.avgVal};
        if (!job.avgSync) return {done: true, avg: new THREE.Vector3(0.5, 0.5, 0.5)};
        const gl = renderer?.getContext?.();
        if (!gl || gl.isContextLost?.()) {
            clearJobSync(job);
            return {done: true, lost: true};
        }
        const ALREADY_SIGNALED = gl.ALREADY_SIGNALED ?? 0x911A;
        const TIMEOUT_EXPIRED = gl.TIMEOUT_EXPIRED ?? 0x911B;
        const CONDITION_SATISFIED = gl.CONDITION_SATISFIED ?? 0x911C;
        const isSignaled = s => s === ALREADY_SIGNALED || s === CONDITION_SATISFIED;
        let status = gl.clientWaitSync(job.avgSync, 0, 0);
        if (status === TIMEOUT_EXPIRED) {
            job.avgPollCount = (job.avgPollCount || 0) + 1;
            if (job.avgPollCount < 15) return {done: false};
            status = gl.clientWaitSync(job.avgSync, gl.SYNC_FLUSH_COMMANDS_BIT, 5_000_000);
        }
        clearJobSync(job);
        if (!isSignaled(status) || !avgPbo || gl.isContextLost?.()) {
            return {done: true, avg: job.place.ready ? job.place.avg.clone() : new THREE.Vector3(0.25, 0.25, 0.25)};
        }
        try {
            gl.bindBuffer(gl.PIXEL_PACK_BUFFER, avgPbo);
            gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, avgReadBuf);
        } catch {
            return {done: true, avg: job.place.ready ? job.place.avg.clone() : new THREE.Vector3(0.25, 0.25, 0.25)};
        } finally {
            if (!gl.isContextLost?.()) gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
        }
        const avg = new THREE.Vector3(
            Number.isFinite(avgReadBuf[0]) ? Math.max(0, avgReadBuf[0]) : 0,
            Number.isFinite(avgReadBuf[1]) ? Math.max(0, avgReadBuf[1]) : 0,
            Number.isFinite(avgReadBuf[2]) ? Math.max(0, avgReadBuf[2]) : 0,
        );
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
        if (level === maxLod) startAvgPass(job);
    }

    function publishPlace(job, avg) {
        const place = job.place;
        const oldLayer = place.layer;
        place.layer = job.dstLayer;
        job.dstLayer = -1;
        place.avg.copy(avg);
        place.ready = true;
        place.fresh = !job.staleDuringPostCube;
        if (job.staleDuringPostCube && place.needed) dirtyPlaces.add(place.index);
        place.captures++;
        uniforms.bakedPlaceCentre.value[place.index].w = place.layer;
        uniforms.bakedPlaceAvg.value[place.index].set(place.avg.x, place.avg.y, place.avg.z, 1);
        if (oldLayer >= 0 && oldLayer !== place.layer && !freeLayers.includes(oldLayer)) {
            freeLayers.push(oldLayer);
        }
        metrics.captures++;
        metrics.swaps++;
        metrics.lastPlaceMs = Math.max(0, clock() - job.startMs);
        activeJob = null;
        droppedOverdue = false;
        firstRequestAt = dirtyPlaces.size > 0 ? clock() : null;
    }

    function renderSwapPass(job) {
        if (!freeLayers.length) rebuildFreeLayers();
        const dstLayer = freeLayers.pop();
        if (dstLayer === undefined) {
            cancelActiveJob(true);
            return;
        }
        try {
            withFullCaptureState(() => {
                renderer.autoClear = false;
                for (let level = 0; level <= maxLod; level++) {
                    const dim = size >> level;
                    arrayTarget.viewport.set(0, 0, dim, dim);
                    copyMat.uniforms.srcOct.value = stageMips[level].texture;
                    renderer.setRenderTarget(arrayTarget, dstLayer, level);
                    renderer.render(copyScene, orthoCam);
                }
            });
        } catch (err) {
            freeLayers.push(dstLayer);
            cancelActiveJob(true);
            throw err;
        }
        job.dstLayer = dstLayer;
        const rb = pollAvgReadback(job);
        if (rb.lost) {
            cancelActiveJob(true);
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

    function draftTable() {
        const nextPlaces = buildPlaces(plan, scene);
        const cap = tableCapacityFor(nextPlaces.length);
        return {
            places: nextPlaces,
            tableCapacity: cap,
            placeForPoint: (point, normal = null, opts = {}) => placeForPointIn(nextPlaces, point, normal, opts),
        };
    }

    function commitTable(draft, usedIndices = null, richBoxesByIndex = null) {
        if (disposed) return false;
        // Always drop any capture in progress at a frame/table swap so faces never mix across frames.
        cancelActiveJob(false);

        const prevById = new Map(places.map(p => [p.id, p]));
        const nextPlaces = draft.places;
        const changed = !samePlaceTable(places, nextPlaces);

        for (const p of nextPlaces) {
            p.needed = usedIndices ? usedIndices.has(p.index) : true;
            p.richBoxes = richBoxesByIndex?.get(p.index) || null;
            const prev = prevById.get(p.id);
            const unchanged = Boolean(prev && prev.centre.equals(p.centre) && prev.box.equals(p.box));
            if (unchanged && p.needed && prev.ready && prev.layer >= 0) {
                p.layer = prev.layer;
                p.ready = true;
                p.fresh = prev.fresh;
                p.avg.copy(prev.avg);
                p.captures = prev.captures;
            } else {
                p.layer = -1;
                p.ready = false;
                p.fresh = false;
                p.avg.set(0, 0, 0);
                p.captures = 0;
            }
        }

        const anyPreserved = nextPlaces.some(p => p.ready && p.layer >= 0);
        places = nextPlaces;
        pendingTableRefresh = false;
        ensureUniformCapacity(draft.tableCapacity);
        ensureTargets({allowShrink: Boolean(usedIndices) && !anyPreserved});
        rebuildFreeLayers();
        syncPlaceUniforms();

        dirtyPlaces = new Set();
        for (const p of places) if (p.needed && !p.fresh) dirtyPlaces.add(p.index);
        if (dirtyPlaces.size === 0) {
            firstRequestAt = null;
            droppedOverdue = false;
        }
        resetWarmup();
        return changed;
    }

    function request(reason = 'light') {
        if (disposed) return;
        const now = clock();
        for (const p of places) {
            if (!p.needed) continue;
            p.fresh = false;
            dirtyPlaces.add(p.index);
        }
        if (reason === 'immediate' || reason === 'init') {
            cancelActiveJob(true);
            debounceUntil = now;
            firstRequestAt = null;
            droppedOverdue = false;
            return;
        }
        if (firstRequestAt === null && dirtyPlaces.size > 0) firstRequestAt = now;
        debounceUntil = now + LIGHT_DEBOUNCE_MS;
        // Drop a capture in progress ONLY if continuing it would mix two different lights (mid-cube faces).
        if (activeJob) {
            if (activeJob.stage === 'face' && activeJob.index > 0) {
                if (firstRequestAt !== null && (now - firstRequestAt) >= MAX_LIGHT_WAIT_MS) {
                    droppedOverdue = true;
                }
                cancelActiveJob(true);
            } else if (activeJob.stage !== 'face') {
                // All 6 faces were already rendered under one consistent light; let fold/blur/swap finish!
                activeJob.staleDuringPostCube = true;
            }
        }
    }

    function step({still = false} = {}) {
        if (disposed || lost || !still) return false;
        if (sum && sum.settled === false) return false;
        const now = clock();
        const overdue = firstRequestAt !== null && (now - firstRequestAt) >= MAX_LIGHT_WAIT_MS;
        if (!activeJob && now < debounceUntil && !overdue) return false;

        ensureTargets();

        // Warm up capture programs in small background steps before starting any face!
        if (!captureWarmed) {
            if (!activeJob && !pickNextPlace()) return false;
            const t0 = performance.now();
            if (stepWarmup()) {
                metrics.steps++;
                metrics.lastStepMs = performance.now() - t0;
                return true;
            }
        }

        if (!activeJob) {
            const next = pickNextPlace();
            if (!next) return false;
            dirtyPlaces.delete(next.index);
            activeJob = {
                place: next,
                stage: 'face',
                index: 0,
                startMs: now,
                dstLayer: -1,
                avgSync: null,
                avgPollCount: 0,
                avgVal: null,
                staleDuringPostCube: false,
            };
        }

        const t0 = performance.now();
        const job = activeJob;
        if (job.stage === 'face') {
            if (overdue && droppedOverdue) {
                // Continuous high-frequency light changes exceeded 5 s: capture all 6 faces
                // atomically under the current light so one in-view place finishes without mixing lights.
                for (let f = job.index; f < 6; f++) renderCubeFace(job.place, f);
                job.index = 0;
                job.stage = 'fold';
            } else {
                renderCubeFace(job.place, job.index);
                job.index++;
                if (job.index >= 6) {
                    job.stage = 'fold';
                    job.index = 0;
                }
            }
        } else if (job.stage === 'fold') {
            renderFoldPass();
            job.stage = 'blur';
            job.index = 1;
        } else if (job.stage === 'blur') {
            renderBlurPass(job, job.index);
            job.index++;
            if (job.index > maxLod) {
                job.stage = 'swap';
                job.index = 0;
            }
        } else if (job.stage === 'swap') {
            renderSwapPass(job);
        } else if (job.stage === 'readback') {
            const rb = pollAvgReadback(job);
            if (rb.lost) {
                cancelActiveJob(true);
            } else if (rb.done) {
                publishPlace(job, rb.avg);
            }
        }
        metrics.steps++;
        metrics.lastStepMs = performance.now() - t0;
        if (activeJob) return true;
        return Boolean(pickNextPlace());
    }

    function contextLost(event) {
        event.preventDefault();
        lost = true;
        cancelActiveJob(false);
        avgPbo = null;
        resetWarmup();
        for (const p of places) {
            p.layer = -1;
            p.fresh = false;
            p.ready = false;
            if (p.needed) dirtyPlaces.add(p.index);
        }
        syncPlaceUniforms();
    }

    function contextRestored() {
        lost = false;
        disposeTargets();
        ensureTargets();
        debounceUntil = 0;
        firstRequestAt = null;
        droppedOverdue = false;
        resetWarmup();
        syncPlaceUniforms();
    }

    renderer?.domElement?.addEventListener?.('webglcontextlost', contextLost);
    renderer?.domElement?.addEventListener?.('webglcontextrestored', contextRestored);

    const api = {
        get texture() { return arrayTarget?.texture ?? null; },
        get places() { return places; },
        get tableCapacity() { return tableCap; },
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
            if (boundFrame?.hasState?.()) {
                // Defer table publication until the owning frame's apply() swaps batches + table together.
                if (changed) pendingTableRefresh = true;
                return changed;
            }
            if (changed) {
                commitTable(draft);
            } else {
                syncPlaceUniforms();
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
        get settled() {
            if (disposed || lost) return false;
            return !activeJob && dirtyPlaces.size === 0 && places.every(p => !p.needed || p.fresh);
        },
        stats() {
            const perPlaceBytes = mipBytes(size, maxLod, formatInfo.bytesPerTexel);
            const allocatedLayers = arrayTarget ? arrayTarget.depth : 0;
            const neededPlaces = places.filter(p => p.needed).length;
            const arrayBytes = perPlaceBytes * allocatedLayers;
            const logicalArrayBytes = perPlaceBytes * neededPlaces;
            const cubeBytes = size * size * 6 * formatInfo.bytesPerTexel + size * size * 4;
            const stagingBytes = perPlaceBytes;
            return {
                places: places.length,
                neededPlaces,
                allocatedLayers,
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
                extraCapturePrograms: metrics.extraCapturePrograms,
                settled: api.settled,
                lastStepMs: metrics.lastStepMs,
                lastPlaceMs: metrics.lastPlaceMs,
                lastFaceDraws: metrics.lastFaceDraws,
                lastFaceTriangles: metrics.lastFaceTriangles,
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
            dirtyPlaces.clear();
            renderer?.domElement?.removeEventListener?.('webglcontextlost', contextLost);
            renderer?.domElement?.removeEventListener?.('webglcontextrestored', contextRestored);
            disposeTargets();
            uniforms.bakedRefl.value = null;
            uniforms.bakedPlaceCount.value = 0;
            for (let i = 0; i < tableCap; i++) {
                uniforms.bakedPlaceCentre.value[i].set(0, 0, 0, -1);
                uniforms.bakedPlaceAvg.value[i].set(0, 0, 0, 0);
            }
            foldMat.dispose();
            blurMat.dispose();
            copyMat.dispose();
            copyArrayMat.dispose();
            avgMat.dispose();
            quadGeo.dispose();
            boundFrame?.onReflectionsDisposed?.(api);
        },
    };
    return api;
}
