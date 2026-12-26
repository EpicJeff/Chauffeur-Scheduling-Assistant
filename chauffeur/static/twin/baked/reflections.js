import * as THREE from 'three';
import {WebGLArrayRenderTarget} from '../../vendor/three-r187/three.core.js';
import {flatCeilingOn, roomCeilingZ} from '../ceiling_slots.js';
import {buildingBase, buildingFootprint, groundAt, inPolygon} from '../twin_ground.js';
import {preserveRenderer} from './sum_gpu.js';

const FT = 0.3048;
export const MAX_PLACES = 48;
export const DEFAULT_REFLECTION_SIZE = 128;
export const LIGHT_DEBOUNCE_MS = 500;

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
    // WebGLCubeRenderTarget renders with WebGL CubeCamera orientation (Y up in FBO,
    // while GL_TEXTURE_CUBE_MAP samples with Y inverted on the side faces).
    vec3 sampleDir = vec3(dir.x, dir.y, dir.z);
    vec3 color = max(texture(cubeMap, sampleDir).rgb, vec3(0.0));
    outColor = vec4(color, 1.0);
}
`;

// 3D isotropic GGX prefilter blur reading from the previous bordered octahedral mip.
// Every tap projects a 3D unit vector through octUv(), so blurring crosses every
// octahedral seam and corner cleanly with zero discontinuities.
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

// Copy one staging mip into the destination 2D texture array layer.
const COPY_FRAGMENT = `
precision highp float;
uniform sampler2D srcOct;
out vec4 outColor;
void main() {
    outColor = texelFetch(srcOct, ivec2(gl_FragCoord.xy), 0);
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

        if (poly.length) {
            const allPts = [...toWorldFt(poly)];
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
            roomEntries.push({
                id: `room:${b.id}:${room.id}`,
                kind: 'room',
                buildingId: b.id,
                roomId: room.id,
                centre,
                box,
                polygon: polyXZ,
                area: polyArea(worldFt),
            });
        }
    }

    // Layer 0 is always the yard & sky fallback place.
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
            // Move clear of building footprints along the open lot margin.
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
        layer: 0,
        buildingId: null,
        roomId: null,
        centre: yardCentre,
        box: yardBox,
        polygon: null,
        fresh: false,
        ready: false,
        captures: 0,
    });

    // Keep largest rooms first if a huge plan ever exceeds MAX_PLACES - 1.
    const sortedRooms = roomEntries.length > MAX_PLACES - 1
        ? [...roomEntries].sort((a, b) => b.area - a.area).slice(0, MAX_PLACES - 1)
        : roomEntries;
    for (const room of sortedRooms) {
        places.push({
            ...room,
            layer: places.length,
            fresh: false,
            ready: false,
            captures: 0,
        });
    }
    return places;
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
    const target = new WebGLArrayRenderTarget(size, size, Math.max(1, layers), {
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
    let boundFrame = frame;
    let disposed = false;
    let lost = false;
    let formatInfo = FORMAT_R11F;
    let fallbackUsed = false;

    let arrayTarget = null;
    let cubeTarget = null;
    let stageMips = [];
    let cubeCamera = null;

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

    // Uniforms shared directly by all rich materials (zero per-frame copy, 0 extra samplers for boxes).
    const uniforms = {
        bakedRefl: {value: null},
        bakedReflMaxLod: {value: maxLod},
        bakedReflSize: {value: size},
        bakedPlaceCount: {value: places.length},
        bakedPlaceCentre: {value: Array.from({length: MAX_PLACES}, () => new THREE.Vector4())},
        bakedPlaceMin: {value: Array.from({length: MAX_PLACES}, () => new THREE.Vector4())},
        bakedPlaceMax: {value: Array.from({length: MAX_PLACES}, () => new THREE.Vector4())},
        bakedCaptureMode: {value: 0},
        bakedSunDir: {value: new THREE.Vector3(0, 1, 0)},
        bakedSunRgb: {value: new THREE.Vector3(0, 0, 0)},
    };

    function syncPlaceUniforms() {
        uniforms.bakedPlaceCount.value = Math.min(places.length, MAX_PLACES);
        for (let i = 0; i < MAX_PLACES; i++) {
            const p = places[i];
            if (p) {
                uniforms.bakedPlaceCentre.value[i].set(p.centre.x, p.centre.y, p.centre.z, p.ready ? 1 : 0);
                uniforms.bakedPlaceMin.value[i].set(p.box.min.x, p.box.min.y, p.box.min.z, 0);
                uniforms.bakedPlaceMax.value[i].set(p.box.max.x, p.box.max.y, p.box.max.z, 0);
            } else {
                uniforms.bakedPlaceCentre.value[i].set(0, 0, 0, 0);
                uniforms.bakedPlaceMin.value[i].set(0, 0, 0, 0);
                uniforms.bakedPlaceMax.value[i].set(0, 0, 0, 0);
            }
        }
    }

    function disposeTargets() {
        arrayTarget?.dispose(); arrayTarget = null;
        cubeTarget?.dispose(); cubeTarget = null;
        for (const rt of stageMips) rt.dispose();
        stageMips = [];
        cubeCamera = null;
    }

    function ensureTargets() {
        if (arrayTarget && arrayTarget.depth >= places.length) return;
        disposeTargets();
        const layers = Math.max(1, places.length);
        let checked = checkFormatComplete(renderer, size, layers, maxLod, FORMAT_R11F);
        if (checked.ok) {
            formatInfo = FORMAT_R11F;
            fallbackUsed = false;
            arrayTarget = checked.target;
        } else {
            formatInfo = FORMAT_RGBA16F;
            fallbackUsed = true;
            checked = checkFormatComplete(renderer, size, layers, maxLod, FORMAT_RGBA16F);
            arrayTarget = checked.target || createArrayTarget(size, layers, maxLod, FORMAT_RGBA16F);
        }
        uniforms.bakedRefl.value = arrayTarget.texture;

        cubeTarget = new THREE.WebGLCubeRenderTarget(size, {
            ...makeTargetOptions(formatInfo),
            depthBuffer: true,
        });
        // Match Three.js WebGLCubeRenderTarget face orientation explicitly.
        cubeCamera = new THREE.CubeCamera(0.05, 160, cubeTarget);
        cubeCamera.coordinateSystem = THREE.WebGLCoordinateSystem;
        cubeCamera.updateCoordinateSystem();

        stageMips = [];
        for (let level = 0; level <= maxLod; level++) {
            const dim = size >> level;
            stageMips.push(new THREE.WebGLRenderTarget(dim, dim, makeTargetOptions(formatInfo)));
        }
    }

    ensureTargets();
    syncPlaceUniforms();

    // Scheduler state
    let dirtyPlaces = new Set(places.map(p => p.layer));
    let debounceUntil = 0;
    let activeJob = null; // {place, stage: 'face'|'fold'|'blur'|'swap', index: 0, startMs: number}
    const frustum = new THREE.Frustum();
    const projScreen = new THREE.Matrix4();
    const camPos = new THREE.Vector3();
    const metrics = {
        steps: 0,
        captures: 0,
        swaps: 0,
        lastStepMs: 0,
        lastPlaceMs: 0,
    };

    function pickNextPlace() {
        if (!dirtyPlaces.size) return null;
        const candidates = [...dirtyPlaces].map(layer => places[layer]).filter(Boolean);
        if (!candidates.length) { dirtyPlaces.clear(); return null; }

        let hasCamera = false;
        if (camera?.matrixWorldInverse && camera?.projectionMatrix) {
            camera.updateMatrixWorld?.();
            camera.getWorldPosition(camPos);
            projScreen.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
            frustum.setFromProjectionMatrix(projScreen);
            hasCamera = true;
        }

        if (!hasCamera) return candidates[0];

        candidates.sort((a, b) => {
            const aIn = a.kind === 'room' && a.box.containsPoint(camPos) ? 0 : 1;
            const bIn = b.kind === 'room' && b.box.containsPoint(camPos) ? 0 : 1;
            if (aIn !== bIn) return aIn - bIn;
            const aVis = frustum.intersectsBox(a.box) ? 0 : 1;
            const bVis = frustum.intersectsBox(b.box) ? 0 : 1;
            if (aVis !== bVis) return aVis - bVis;
            return a.centre.distanceToSquared(camPos) - b.centre.distanceToSquared(camPos);
        });
        return candidates[0];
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

    function renderCubeFace(place, faceIndex) {
        const hidden = [];
        let restoreCut = null;
        const far = Math.max(120, place.box.getSize(new THREE.Vector3()).length() * 2);
        cubeCamera.position.copy(place.centre);
        const faceCam = cubeCamera.children[faceIndex];
        if (faceCam.far !== far) {
            faceCam.far = far;
            faceCam.updateProjectionMatrix();
        }
        cubeCamera.updateMatrixWorld(true);

        withFullCaptureState(() => {
            uniforms.bakedCaptureMode.value = 1;
            boundFrame?.setCaptureMode?.(true);
            try {
                if (scene) {
                    scene.traverse(o => {
                        if (o.visible && isExcludedFromCapture(o)) {
                            hidden.push(o);
                            o.visible = false;
                        }
                    });
                    const captureSky = sky?.();
                    if (captureSky !== null && captureSky !== undefined) scene.background = captureSky;
                }
                restoreCut = uncut?.({interior: place.kind === 'room'}) || null;
                renderer.autoClear = true;
                renderer.setRenderTarget(cubeTarget, faceIndex, 0);
                renderer.setClearColor(0x000000, 1);
                renderer.clear(true, true, false);
                if (scene) renderer.render(scene, faceCam);
            } finally {
                restoreCut?.();
                for (const o of hidden) o.visible = true;
                boundFrame?.setCaptureMode?.(false);
                uniforms.bakedCaptureMode.value = 0;
            }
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

    function renderBlurPass(level) {
        const srcDim = size >> (level - 1);
        const dstDim = size >> level;
        // Invert Three.js roughnessToMip(r) = maxLod * r * (2 - r) -> r = 1 - sqrt(1 - m / maxLod)
        const rPrev = 1 - Math.sqrt(Math.max(0, 1 - (level - 1) / maxLod));
        const rCurr = 1 - Math.sqrt(Math.max(0, 1 - level / maxLod));
        // Incremental GGX lobe roughness squared (variance adds in quadrature across steps).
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
    }

    function renderSwapPass(place) {
        withFullCaptureState(() => {
            renderer.autoClear = false;
            for (let level = 0; level <= maxLod; level++) {
                const dim = size >> level;
                arrayTarget.viewport.set(0, 0, dim, dim);
                copyMat.uniforms.srcOct.value = stageMips[level].texture;
                renderer.setRenderTarget(arrayTarget, place.layer, level);
                renderer.render(copyScene, orthoCam);
            }
        });
        place.fresh = true;
        place.ready = true;
        place.captures++;
        uniforms.bakedPlaceCentre.value[place.layer].w = 1;
        metrics.captures++;
        metrics.swaps++;
    }

    function placeForPoint(point, normal = null, {exterior = false} = {}) {
        if (exterior || places.length <= 1) return 0;
        const px = point.x + (normal ? normal.x * 0.05 : 0);
        const py = point.y + (normal ? normal.y * 0.05 : 0);
        const pz = point.z + (normal ? normal.z * 0.05 : 0);
        const eps = 0.025;
        const epsSq = eps * eps;
        let best = 0;
        let bestStrict = false;
        let bestVol = Infinity;
        for (let i = 1; i < places.length; i++) {
            const p = places[i];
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
                best = p.layer;
            }
        }
        return best;
    }

    function request(reason = 'light') {
        if (disposed) return;
        // Abort any partial staging work without disturbing the displayed array layers.
        activeJob = null;
        for (const p of places) {
            p.fresh = false;
            dirtyPlaces.add(p.layer);
        }
        if (reason === 'immediate' || reason === 'init') {
            debounceUntil = clock();
        } else {
            debounceUntil = clock() + LIGHT_DEBOUNCE_MS;
        }
    }

    function step({still = false} = {}) {
        if (disposed || lost || !still) return false;
        if (sum && sum.settled === false) return false;
        if (dirtyPlaces.size === 0 && !activeJob) return false;
        const now = clock();
        if (now < debounceUntil) return false;

        ensureTargets();
        if (!activeJob) {
            const next = pickNextPlace();
            if (!next) return false;
            dirtyPlaces.delete(next.layer);
            activeJob = {place: next, stage: 'face', index: 0, startMs: now};
        }

        const t0 = performance.now();
        const job = activeJob;
        if (job.stage === 'face') {
            renderCubeFace(job.place, job.index);
            job.index++;
            if (job.index >= 6) {
                job.stage = 'fold';
                job.index = 0;
            }
        } else if (job.stage === 'fold') {
            renderFoldPass();
            job.stage = 'blur';
            job.index = 1;
        } else if (job.stage === 'blur') {
            renderBlurPass(job.index);
            job.index++;
            if (job.index > maxLod) {
                job.stage = 'swap';
                job.index = 0;
            }
        } else if (job.stage === 'swap') {
            renderSwapPass(job.place);
            metrics.lastPlaceMs = Math.max(0, clock() - job.startMs);
            activeJob = null;
        }
        metrics.steps++;
        metrics.lastStepMs = performance.now() - t0;
        return Boolean(activeJob || dirtyPlaces.size > 0);
    }

    function contextLost(event) {
        event.preventDefault();
        lost = true;
        activeJob = null;
        for (const p of places) {
            p.fresh = false;
            p.ready = false;
            dirtyPlaces.add(p.layer);
        }
        syncPlaceUniforms();
    }

    function contextRestored() {
        lost = false;
        disposeTargets();
        ensureTargets();
        debounceUntil = 0;
        syncPlaceUniforms();
    }

    renderer?.domElement?.addEventListener?.('webglcontextlost', contextLost);
    renderer?.domElement?.addEventListener?.('webglcontextrestored', contextRestored);

    const api = {
        get texture() { return arrayTarget?.texture ?? null; },
        get places() { return places; },
        uniforms,
        placeForPoint,
        apply(target = boundFrame) {
            if (disposed) return false;
            if (target && typeof target.setReflections === 'function') {
                boundFrame = target;
                target.setReflections(api);
            }
            const nextPlaces = buildPlaces(plan, scene);
            const same = nextPlaces.length === places.length && nextPlaces.every((p, i) =>
                p.id === places[i].id && p.centre.equals(places[i].centre) && p.box.equals(places[i].box));
            if (!same) {
                places = nextPlaces;
                activeJob = null;
                dirtyPlaces = new Set(places.map(p => p.layer));
                debounceUntil = 0;
                ensureTargets();
            }
            syncPlaceUniforms();
            return !same;
        },
        request,
        setSun(direction, rgb) {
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
        step,
        get settled() {
            if (disposed || lost) return false;
            return !activeJob && dirtyPlaces.size === 0 && places.every(p => p.fresh);
        },
        stats() {
            const perPlaceBytes = mipBytes(size, maxLod, formatInfo.bytesPerTexel);
            const arrayBytes = perPlaceBytes * Math.max(1, places.length);
            const cubeBytes = size * size * 6 * formatInfo.bytesPerTexel + size * size * 4;
            const stagingBytes = perPlaceBytes;
            return {
                places: places.length,
                size,
                maxLod,
                format: formatInfo.name,
                fallbackUsed,
                steps: metrics.steps,
                captures: metrics.captures,
                swaps: metrics.swaps,
                pending: dirtyPlaces.size + (activeJob ? 1 : 0),
                settled: api.settled,
                lastStepMs: metrics.lastStepMs,
                lastPlaceMs: metrics.lastPlaceMs,
                graphicsBytes: {
                    array: arrayBytes,
                    cube: cubeBytes,
                    staging: stagingBytes,
                    total: arrayBytes + cubeBytes + stagingBytes,
                },
            };
        },
        dispose() {
            if (disposed) return;
            disposed = true;
            activeJob = null;
            dirtyPlaces.clear();
            renderer?.domElement?.removeEventListener?.('webglcontextlost', contextLost);
            renderer?.domElement?.removeEventListener?.('webglcontextrestored', contextRestored);
            disposeTargets();
            foldMat.dispose();
            blurMat.dispose();
            copyMat.dispose();
            quadGeo.dispose();
        },
    };
    return api;
}
