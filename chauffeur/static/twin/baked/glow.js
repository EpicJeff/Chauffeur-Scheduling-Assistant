import * as THREE from 'three';
import {programReady} from '../program_links.js';

const BLOOM_THRESHOLD = 1.6, EMITTER_GAIN = 3, GLOW_CEILING = 2.2;
const STRIDE = 16, INITIAL_CAPACITY = 16, MAX_LAMP_SCREEN_FRAC = 0.024;
const OCT_AREA_K = 8 * Math.tan(Math.PI / 8), C_OCT = Math.tan(Math.PI / 8);
const KIND_CODE = {point: 0, line: 1, area: 2, screen: 3};
const OCT_CORNERS = new Float32Array([0, 0, 1, 1, 1, 1, -1, 1, -1, 1, -1, -1, -1, -1, 1, -1, 1, -1]);
const OCT_PADS = new Float32Array([0, 0, 1, C_OCT, C_OCT, 1, -C_OCT, 1, -1, C_OCT, -1, -C_OCT, -C_OCT, -1, C_OCT, -1, 1, -C_OCT]);
const OCT_INDICES = new Uint16Array([0, 1, 2, 0, 2, 3, 0, 3, 4, 0, 4, 5, 0, 5, 6, 0, 6, 7, 0, 7, 8, 0, 8, 1]);

const VERTEX_SHADER = `precision highp float;
in vec2 aCorner; in vec2 aPad;
in vec4 iPosRad; in vec4 iAxisU; in vec4 iAxisV; in vec4 iColor;
uniform mat4 viewMatrix; uniform mat4 projectionMatrix; uniform vec3 cameraPosition;
uniform vec4 uViewport; uniform float uMaxFrac;
flat out vec2 vCenterPx; flat out vec2 vBasisX; flat out vec4 vShape; flat out vec4 vColor;
vec2 toPx(vec4 c) { return uViewport.xy + (c.xy / max(c.w, 0.02) * 0.5 + 0.5) * uViewport.zw; }
vec2 projEnd(vec3 vc, vec3 vd, float s, bool ortho) {
    vec3 p = vc + vd * s;
    if (!ortho && p.z > -0.15) {
        float dn = vd.z * s;
        p = vc + vd * (s * (abs(dn) > 1e-5 ? clamp((-0.15 - vc.z) / dn, 0.0, 1.0) : 0.0));
    }
    return toPx(projectionMatrix * vec4(p, 1.0));
}
void main() {
    vec3 P = iPosRad.xyz, uVec = iAxisU.xyz, vVec = iAxisV.xyz;
    float radius = iPosRad.w, kind = iAxisU.w;
    bool ortho = projectionMatrix[3][3] > 0.5;
    vec3 toCam = ortho ? normalize(vec3(viewMatrix[0][2], viewMatrix[1][2], viewMatrix[2][2])) : normalize(cameraPosition - P);
    float facing = 1.0;
    if (kind > 1.5) {
        vec3 n = cross(uVec, vVec); float nl = length(n);
        if (nl > 1e-6) facing = smoothstep(-0.12, 0.28, dot(n / nl, toCam));
    } else if (kind > 0.5) {
        float nl = length(vVec);
        if (nl > 1e-6) facing = smoothstep(-0.30, 0.25, dot(vVec / nl, toCam));
    } else {
        float nl = length(vVec);
        if (nl > 0.5) facing = smoothstep(-0.32, -0.05, dot(vVec / nl, toCam));
    }
    if (facing <= 0.002) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    vec3 viewC = (viewMatrix * vec4(P, 1.0)).xyz;
    vec4 clipC = projectionMatrix * vec4(viewC, 1.0);
    if (!ortho && clipC.w <= 0.05) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    vec2 centerPx = toPx(clipC), eX = vec2(1.0, 0.0);
    float pxPerM = abs(projectionMatrix[1][1]) * 0.5 * uViewport.w / max(clipC.w, 0.05);
    float rSrcPx = max(radius * pxPerM, 0.75), halfW = 0.0, halfH = 0.0;
    vec3 anchorW = P;
    if (kind > 0.5 && kind < 1.5) {
        vec3 vu = mat3(viewMatrix) * uVec;
        vec2 pP = projEnd(viewC, vu, 1.0, ortho), pM = projEnd(viewC, vu, -1.0, ortho);
        vec2 ax = 0.5 * (pP - pM); float al = length(ax);
        if (al > 0.5) eX = ax / al;
        halfW = al; centerPx = 0.5 * (pP + pM); anchorW = P + aCorner.x * uVec;
    } else if (kind >= 1.5) {
        vec3 vu = mat3(viewMatrix) * uVec, vv = mat3(viewMatrix) * vVec;
        vec2 uPx = 0.5 * (projEnd(viewC, vu, 1.0, ortho) - projEnd(viewC, vu, -1.0, ortho));
        vec2 vPx = 0.5 * (projEnd(viewC, vv, 1.0, ortho) - projEnd(viewC, vv, -1.0, ortho));
        float ul = length(uPx), vl = length(vPx);
        if (ul >= vl && ul > 0.5) { eX = uPx / ul; halfW = ul + abs(dot(vPx, eX)); halfH = abs(dot(vPx, vec2(-eX.y, eX.x))); }
        else if (vl > 0.5) { eX = vPx / vl; halfW = vl + abs(dot(uPx, eX)); halfH = abs(dot(uPx, vec2(-eX.y, eX.x))); }
        anchorW = P + aCorner.x * uVec + aCorner.y * vVec;
    }
    float maxArea = uMaxFrac * uViewport.z * uViewport.w, boxArea = 4.0 * halfW * halfH;
    if (boxArea > maxArea * 0.65) { float sc = sqrt((maxArea * 0.65) / boxArea); halfW *= sc; halfH *= sc; }
    float rEff = kind < 0.5 ? rSrcPx : mix(rSrcPx, min(sqrt(max(halfW, rSrcPx) * max(halfH, rSrcPx)), 28.0), 0.65);
    float desiredPad = clamp(10.0 + 11.5 * sqrt(max(rEff * iColor.w * facing, 0.05)), 22.0, 120.0);
    float bq = 4.0 * (halfW + halfH), cq = 4.0 * halfW * halfH - maxArea;
    float maxPad = (-bq + sqrt(max(0.0, bq * bq - 4.0 * ${OCT_AREA_K.toFixed(6)} * cq))) / (2.0 * ${OCT_AREA_K.toFixed(6)});
    float haloPadPx = min(desiredPad, max(maxPad, 2.0));
    vec2 eY = vec2(-eX.y, eX.x);
    vec2 vertPx = centerPx + (aCorner.x * halfW + aPad.x * haloPadPx) * eX + (aCorner.y * halfH + aPad.y * haloPadPx) * eY;
    float distToCam = ortho ? 10.0 : length(cameraPosition - anchorW);
    float pull = min(clamp(radius * 1.25 + (kind > 0.5 && kind < 1.5 ? 0.09 : 0.05), 0.08, 0.20), distToCam * 0.35);
    float isRim = step(0.1, dot(aPad, aPad));
    vec3 pulled = anchorW + toCam * pull;
    if (isRim > 0.5) {
        float padW = haloPadPx / max(pxPerM, 1.0);
        vec3 cR = vec3(viewMatrix[0][0], viewMatrix[1][0], viewMatrix[2][0]);
        vec3 cU = vec3(viewMatrix[0][1], viewMatrix[1][1], viewMatrix[2][1]);
        vec3 dS = (aPad.x * cR + aPad.y * cU) * padW;
        if (kind < 0.5) {
            float nl = length(vVec);
            if (nl > 0.5 && dot(vVec / nl, toCam) > 0.12) {
                vec3 n = vVec / nl;
                float dt = clamp(-dot(dS, n) / max(dot(toCam, n), 0.25), -0.35, 0.35);
                pulled = anchorW + dS + toCam * (pull + dt);
            } else {
                pulled = anchorW + dS - toCam * min(max(0.0, padW - radius * 1.2) * 0.22, 0.08);
            }
        } else if (kind < 1.5) {
            float ul = length(uVec);
            if (ul > 1e-4) pulled += (uVec / ul) * (aPad.x * min(padW, 0.35));
        }
    }
    vec4 clipD = projectionMatrix * (viewMatrix * vec4(pulled, 1.0));
    float wClip = max(clipD.w, 0.02);
    vec2 ndc = ((vertPx - uViewport.xy) / uViewport.zw) * 2.0 - 1.0;
    vCenterPx = centerPx; vBasisX = eX; vShape = vec4(halfW, halfH, rSrcPx, haloPadPx); vColor = vec4(iColor.rgb * facing, kind);
    gl_Position = vec4(ndc * wClip, clipD.z, wClip);
}`;

const FRAGMENT_SHADER = `precision highp float;
uniform float uExposure;
flat in vec2 vCenterPx; flat in vec2 vBasisX; flat in vec4 vShape; flat in vec4 vColor;
out vec4 outColor;
float erfFast(float x) { return sign(x) * sqrt(max(0.0, 1.0 - exp(-1.27323954 * x * x))); }
float box1d(float x, float hs, float s) { float i = 0.70710678 / s; return 0.5 * (erfFast((x + hs) * i) - erfFast((x - hs) * i)); }
vec3 aces(vec3 c) {
    const mat3 mIn = mat3(0.59719, 0.07600, 0.02840, 0.35458, 0.90834, 0.13383, 0.04823, 0.01566, 0.83777);
    const mat3 mOut = mat3(1.60475, -0.10208, -0.00327, -0.53108, 1.10813, -0.07276, -0.07367, -0.00605, 1.07602);
    vec3 v = mIn * (c / 0.6);
    v = (v * (v + 0.0245786) - 0.000090537) / (v * (0.983729 * v + 0.4329510) + 0.238081);
    return clamp(mOut * v, 0.0, 1.0);
}
vec3 linToSrgb(vec3 c) { return mix(c * 12.92, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), c)); }
float pointKernel(float r2, float s2) {
    float v0 = 16.0 + s2, v1 = 193.8 + s2, v2 = 1587.6 + s2, v3 = 10803.6 + s2, v4 = 65872.0 + s2;
    return 0.480 * (s2 / v0) * exp(-0.5 * r2 / v0)
         + 0.465 * (s2 / v1) * exp(-0.5 * r2 / v1)
         + 0.450 * (s2 / v2) * exp(-0.5 * r2 / v2)
         + 0.435 * (s2 / v3) * exp(-0.5 * r2 / v3)
         + 0.420 * (s2 / v4) * exp(-0.5 * r2 / v4);
}
float boxKernel(float lx, float ly, float ax, float ay) {
    return 0.480 * box1d(lx, ax, 4.0) * box1d(ly, ay, 4.0)
         + 0.465 * box1d(lx, ax, 13.9) * box1d(ly, ay, 13.9)
         + 0.450 * box1d(lx, ax, 39.8) * box1d(ly, ay, 39.8)
         + 0.435 * box1d(lx, ax, 103.9) * box1d(ly, ay, 103.9)
         + 0.420 * box1d(lx, ax, 256.7) * box1d(ly, ay, 256.7);
}
void main() {
    vec2 d = gl_FragCoord.xy - vCenterPx, eX = vBasisX, eY = vec2(-eX.y, eX.x);
    float lx = dot(d, eX), ly = dot(d, eY), hw = vShape.x, hh = vShape.y, rSrc = vShape.z, pad = vShape.w;
    float distOut = length(vec2(max(abs(lx) - hw, 0.0), max(abs(ly) - hh, 0.0)));
    if (distOut >= pad) discard;
    float u = distOut / max(pad, 1.0);
    float k = 0.0, kEdge = 0.0;
    if (vColor.a < 0.5) {
        float s2 = 0.5 * rSrc * rSrc;
        k = pointKernel(lx * lx + ly * ly, s2);
        kEdge = pointKernel(pad * pad, s2);
    } else {
        float ax = max(hw, rSrc * 0.886), ay = max(hh, rSrc * 0.886);
        k = boxKernel(lx, ly, ax, ay);
        kEdge = boxKernel(0.0, hh + pad, ax, ay);
    }
    vec3 bloomLin = vColor.rgb * max(0.0, k - kEdge * smoothstep(0.25, 1.0, u));
    const float L_REF = 0.045;
    vec3 baseSrgb = linToSrgb(aces(vec3(L_REF) * uExposure));
    vec3 litSrgb = linToSrgb(aces((vec3(L_REF) + bloomLin) * uExposure));
    outColor = vec4(clamp(max(litSrgb - baseSrgb, vec3(0.0)) / max(vec3(1.0) - baseSrgb, vec3(0.15)), 0.0, 1.0), 1.0);
}`;

const vec3Of = (v, dx = 0, dy = 0, dz = 0) => !v ? [dx, dy, dz]
    : Array.isArray(v) || ArrayBuffer.isView(v) ? [Number(v[0]) || 0, Number(v[1]) || 0, Number(v[2]) || 0]
    : [Number(v.x) || 0, Number(v.y) || 0, Number(v.z) || 0];

const _rgbColor = new THREE.Color(), _vpScratch = new THREE.Vector4();
const _v3A = new THREE.Vector3(), _v3B = new THREE.Vector3(), _v3C = new THREE.Vector3();
const _linScratch = [0, 0, 0], _exScratch = [0, 0, 0, 0];

function toLinearRgb(rgb, out) {
    if (!rgb) { _rgbColor.set('#fff1c9'); out[0] = _rgbColor.r; out[1] = _rgbColor.g; out[2] = _rgbColor.b; return; }
    if (rgb.isColor) { out[0] = Math.max(0, rgb.r); out[1] = Math.max(0, rgb.g); out[2] = Math.max(0, rgb.b); return; }
    const r = Number(rgb[0]) || 0, g = Number(rgb[1]) || 0, b = Number(rgb[2]) || 0;
    if (Math.max(r, g, b) > 1) {
        _rgbColor.setRGB(r / 255, g / 255, b / 255, THREE.SRGBColorSpace);
        out[0] = _rgbColor.r; out[1] = _rgbColor.g; out[2] = _rgbColor.b;
    } else {
        out[0] = Math.max(0, r); out[1] = Math.max(0, g); out[2] = Math.max(0, b);
    }
}

function excessOf(lamp, exposure, out) {
    if (lamp.level <= 0) { out[3] = 0; return false; }
    const threshold = BLOOM_THRESHOLD / exposure, ceiling = threshold * GLOW_CEILING;
    const scale = lamp.level * (lamp.kind === 3 ? 1 : EMITTER_GAIN);
    const cr = Math.min(lamp.r * scale, ceiling), cg = Math.min(lamp.g * scale, ceiling), cb = Math.min(lamp.b * scale, ceiling);
    const lum = 0.2126 * cr + 0.7152 * cg + 0.0722 * cb;
    if (lum <= threshold) { out[3] = 0; return false; }
    const frac = Math.max(0, 1 - threshold / Math.max(lum, 1e-4));
    const t = Math.max(0, Math.min(1, (lum - threshold) / 0.01));
    const w = frac * t * t * (3 - 2 * t);
    out[0] = cr * w; out[1] = cg * w; out[2] = cb * w; out[3] = lum * w;
    return true;
}

export function createBakedGlow({renderer, scene, camera, linkTimeoutMs = 5000,
    maxScreenFraction = MAX_LAMP_SCREEN_FRAC, _allocate = len => new Float32Array(len)} = {}) {
    let refRenderer = renderer || null, refScene = scene || null, refCamera = camera || null;
    const lamps = new Map(), activeList = [];
    const readExposure = (r = refRenderer) => {
        const e = r?.toneMappingExposure;
        return Number.isFinite(e) && e > 1e-3 ? e : 1;
    };
    const uniforms = {
        uViewport: {value: new THREE.Vector4(0, 0, 1920, 962)},
        uExposure: {value: readExposure()},
        uMaxFrac: {value: maxScreenFraction},
    };
    const material = new THREE.RawShaderMaterial({
        name: 'baked-lamp-glow', glslVersion: THREE.GLSL3,
        vertexShader: VERTEX_SHADER, fragmentShader: FRAGMENT_SHADER, uniforms,
        transparent: true, depthTest: true, depthWrite: false, side: THREE.DoubleSide, forceSinglePass: true,
        blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
        blendSrc: THREE.OneMinusDstColorFactor, blendDst: THREE.OneFactor, toneMapped: false, fog: false,
    });
    material.userData = {bakedGlow: true, textureUnits: 0};
    material.customProgramCacheKey = () => 'baked-lamp-glow-1';

    let capacity = INITIAL_CAPACITY, data = _allocate(capacity * STRIDE);
    let instBuffer = null, geometry = null;
    function buildGeometry(bufData) {
        const g = new THREE.InstancedBufferGeometry();
        g.setAttribute('aCorner', new THREE.BufferAttribute(OCT_CORNERS, 2));
        g.setAttribute('aPad', new THREE.BufferAttribute(OCT_PADS, 2));
        g.setIndex(new THREE.BufferAttribute(OCT_INDICES, 1));
        const ib = new THREE.InstancedInterleavedBuffer(bufData, STRIDE, 1).setUsage(THREE.DynamicDrawUsage);
        g.setAttribute('iPosRad', new THREE.InterleavedBufferAttribute(ib, 4, 0));
        g.setAttribute('iAxisU', new THREE.InterleavedBufferAttribute(ib, 4, 4));
        g.setAttribute('iAxisV', new THREE.InterleavedBufferAttribute(ib, 4, 8));
        g.setAttribute('iColor', new THREE.InterleavedBufferAttribute(ib, 4, 12));
        g.instanceCount = 0;
        g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), Infinity);
        return {geometry: g, instBuffer: ib};
    }
    ({geometry, instBuffer} = buildGeometry(data));

    const mesh = new THREE.Mesh(geometry, material);
    mesh.name = 'Baked lamp glow'; mesh.frustumCulled = false; mesh.visible = false; mesh.renderOrder = 10;
    mesh.userData = {reflectionExclude: true, noOcclusion: true, bakedGlow: true};
    mesh.raycast = () => {};
    refScene?.add(mesh);

    let disposed = false, lost = false, activeCount = 0, packedExposure = readExposure();
    let warmState = 'idle', linked = false, linkFailed = false, compileMs = 0;
    let linkTimer = null, pendingProgram = null, warmToken = 0;
    const clearLinkTimer = () => { if (linkTimer !== null) { clearTimeout(linkTimer); linkTimer = null; } };
    const updateVisibility = () => { mesh.visible = !disposed && !lost && linked && activeCount > 0; };

    function markUpload() {
        geometry.instanceCount = activeCount;
        if (activeCount > 0) {
            instBuffer.clearUpdateRanges();
            instBuffer.addUpdateRange(0, activeCount * STRIDE);
            instBuffer.needsUpdate = true;
        }
        updateVisibility();
    }

    function writeSlot(slot, lamp, ex) {
        const off = slot * STRIDE;
        data[off] = lamp.px; data[off + 1] = lamp.py; data[off + 2] = lamp.pz; data[off + 3] = lamp.radius;
        data[off + 4] = lamp.ux; data[off + 5] = lamp.uy; data[off + 6] = lamp.uz; data[off + 7] = lamp.kind >= 2 ? 2 : lamp.kind;
        data[off + 8] = lamp.vx; data[off + 9] = lamp.vy; data[off + 10] = lamp.vz; data[off + 11] = lamp.kind;
        data[off + 12] = ex[0]; data[off + 13] = ex[1]; data[off + 14] = ex[2]; data[off + 15] = ex[3];
    }

    function ensureCapacity(needed) {
        if (needed <= capacity) return true;
        let nextCap = capacity;
        while (nextCap < needed) nextCap *= 2;
        try {
            const nextData = _allocate(nextCap * STRIDE);
            if (activeCount > 0) nextData.set(data.subarray(0, activeCount * STRIDE));
            const built = buildGeometry(nextData);
            const oldGeo = geometry;
            geometry = built.geometry; instBuffer = built.instBuffer;
            data = nextData; capacity = nextCap;
            geometry.instanceCount = activeCount;
            mesh.geometry = geometry;
            oldGeo.dispose();
            return true;
        } catch { return false; }
    }

    function checkPendingProgram() {
        if (!pendingProgram || disposed || lost || !programReady(pendingProgram)) return;
        const prog = pendingProgram; pendingProgram = null; clearLinkTimer();
        if (!Object.hasOwn(prog, 'program') || prog.program !== undefined) prog.getUniforms?.();
        linked = true; linkFailed = false; warmState = 'linked'; updateVisibility();
    }

    function warm(r = refRenderer, s = refScene, c = refCamera) {
        if (disposed || lost || warmState === 'warming' || warmState === 'linked') return;
        const ren = r || refRenderer, sc = s || refScene, cam = c || refCamera || new THREE.PerspectiveCamera();
        if (!ren) { linked = true; warmState = 'linked'; updateVisibility(); return; }
        warmState = 'warming'; linkFailed = false;
        const token = ++warmToken, t0 = performance.now(), prevVis = mesh.visible, prevCount = geometry.instanceCount;
        const finish = ok => {
            if (disposed || token !== warmToken) return;
            clearLinkTimer(); pendingProgram = null;
            linked = ok; linkFailed = !ok; warmState = ok ? 'linked' : 'failed';
            if (ok) compileMs = Math.max(0, performance.now() - t0);
            updateVisibility();
        };
        try {
            mesh.visible = true; geometry.instanceCount = Math.max(1, prevCount);
            if (ren.createProgramWarmup) {
                const iter = ren.createProgramWarmup([mesh], cam, sc || new THREE.Scene(), {
                    materials: new Map([[mesh, material]]), destination: ren.getRenderTarget?.() ?? null, shadows: false, prepare() {},
                });
                let prog = null; for (const p of iter) if (p) { prog = p; break; }
                mesh.visible = prevVis; geometry.instanceCount = prevCount;
                if (!prog || programReady(prog)) {
                    if (prog && (!Object.hasOwn(prog, 'program') || prog.program !== undefined)) prog.getUniforms?.();
                    return finish(true);
                }
                pendingProgram = prog;
                const deadline = t0 + linkTimeoutMs;
                const poll = () => {
                    linkTimer = null;
                    if (disposed || lost || token !== warmToken) return;
                    if (programReady(pendingProgram)) {
                        const p = pendingProgram; pendingProgram = null;
                        if (!Object.hasOwn(p, 'program') || p.program !== undefined) p.getUniforms?.();
                        finish(true);
                    } else if (performance.now() >= deadline) finish(false);
                    else linkTimer = setTimeout(poll, 10);
                };
                linkTimer = setTimeout(poll, 10);
            } else if (ren.compileAsync) {
                const ws = new THREE.Scene(); ws.add(new THREE.Mesh(geometry, material));
                mesh.visible = prevVis; geometry.instanceCount = prevCount;
                linkTimer = setTimeout(() => finish(false), linkTimeoutMs);
                Promise.resolve(ren.compileAsync(ws, cam, sc)).then(() => finish(true), () => finish(false));
            } else if (ren.compile) {
                const ws = new THREE.Scene(); ws.add(new THREE.Mesh(geometry, material));
                ren.compile(ws, cam, sc);
                mesh.visible = prevVis; geometry.instanceCount = prevCount;
                finish(true);
            } else { mesh.visible = prevVis; geometry.instanceCount = prevCount; finish(true); }
        } catch { mesh.visible = prevVis; geometry.instanceCount = prevCount; finish(false); }
    }

    function repackAll(exposure, forceUpload = false) {
        packedExposure = exposure;
        uniforms.uExposure.value = exposure;
        let count = 0;
        activeList.length = 0;
        for (const lamp of lamps.values()) {
            if (!excessOf(lamp, exposure, _exScratch)) { lamp.slot = -1; continue; }
            if (count >= capacity && !ensureCapacity(count + 1)) { lamp.slot = -1; continue; }
            lamp.slot = count;
            activeList.push(lamp);
            writeSlot(count++, lamp, _exScratch);
        }
        activeCount = count;
        if (count > 0 && warmState === 'idle') warm(refRenderer, refScene, refCamera);
        if (forceUpload || count > 0 || geometry.instanceCount !== count) markUpload();
    }

    function readViewport(r = refRenderer) {
        if (r?.getCurrentViewport) {
            r.getCurrentViewport(_vpScratch);
            if (_vpScratch.z > 0 && _vpScratch.w > 0) {
                if (!uniforms.uViewport.value.equals(_vpScratch)) uniforms.uViewport.value.copy(_vpScratch);
                return;
            }
        }
        if (r?.getDrawingBufferSize) {
            r.getDrawingBufferSize(_v3A);
            if (_v3A.x > 0 && _v3A.y > 0) uniforms.uViewport.value.set(0, 0, _v3A.x, _v3A.y);
        }
    }

    function syncExposure(r = refRenderer) {
        if (disposed) return;
        checkPendingProgram();
        const exposure = readExposure(r);
        if (exposure !== packedExposure) repackAll(exposure);
    }

    mesh.onBeforeRender = (r, s, c) => { if (c) refCamera = c; readViewport(r); syncExposure(r); };

    function estimateCoverage() {
        const vp = uniforms.uViewport.value, total = vp.z * vp.w;
        if (!activeCount || !refCamera || total <= 0) return {pixels: 0, fraction: 0};
        refCamera.updateMatrixWorld?.(false);
        const m11 = Math.abs(refCamera.projectionMatrix?.elements?.[5] || 1);
        const isOrtho = (refCamera.projectionMatrix?.elements?.[15] || 0) > 0.5;
        const maxArea = maxScreenFraction * total;
        let pixels = 0;
        for (let i = 0; i < activeCount; i++) {
            const off = i * STRIDE, radius = data[off + 3], kind = data[off + 7], exLum = data[off + 15];
            _v3B.set(data[off], data[off + 1], data[off + 2]).applyMatrix4(refCamera.matrixWorldInverse);
            if (!isOrtho && -_v3B.z <= 0.05) continue;
            const pxPerM = m11 * 0.5 * vp.w / Math.max(isOrtho ? 1 : -_v3B.z, 0.05);
            const rSrcPx = Math.max(radius * pxPerM, 0.75);
            let halfW = kind >= 1 ? Math.hypot(data[off + 4], data[off + 5], data[off + 6]) * pxPerM : 0;
            let halfH = kind >= 2 ? Math.hypot(data[off + 8], data[off + 9], data[off + 10]) * pxPerM : 0;
            const boxArea = 4 * halfW * halfH;
            if (boxArea > maxArea * 0.65) { const sc = Math.sqrt((maxArea * 0.65) / boxArea); halfW *= sc; halfH *= sc; }
            const rEff = kind < 0.5 ? rSrcPx : rSrcPx + 0.65 * (Math.min(Math.sqrt(Math.max(halfW, rSrcPx) * Math.max(halfH, rSrcPx)), 28) - rSrcPx);
            const desiredPad = Math.max(22, Math.min(120, 10 + 11.5 * Math.sqrt(Math.max(rEff * exLum, 0.05))));
            const bq = 4 * (halfW + halfH), cq = 4 * halfW * halfH - maxArea;
            const maxPad = (-bq + Math.sqrt(Math.max(0, bq * bq - 4 * OCT_AREA_K * cq))) / (2 * OCT_AREA_K);
            const pad = Math.min(desiredPad, Math.max(maxPad, 2));
            pixels += Math.min(maxArea, 4 * halfW * halfH + 4 * (halfW + halfH) * pad + OCT_AREA_K * pad * pad);
        }
        return {pixels: Math.round(pixels), fraction: pixels / total};
    }

    function setLamps(list = []) {
        if (disposed) return;
        lamps.clear(); activeList.length = 0; activeCount = 0;
        for (const item of list || []) {
            if (!item || item.id == null) continue;
            const kind = KIND_CODE[item.kind] ?? 0;
            const [px, py, pz] = vec3Of(item.position), [nx, ny, nz] = vec3Of(item.normal);
            const radius = Number.isFinite(item.radius) && item.radius > 0 ? item.radius : (kind === 1 ? 0.025 : 0.1);
            let ux = 0, uy = 0, uz = 0, vx = nx, vy = ny, vz = nz;
            if (kind === 1) [ux, uy, uz] = vec3Of(item.axis || item.u);
            else if (kind >= 2) {
                [ux, uy, uz] = vec3Of(item.u, radius, 0, 0);
                [vx, vy, vz] = vec3Of(item.v, 0, radius, 0);
                if (nx || ny || nz) {
                    _v3C.crossVectors(_v3A.set(ux, uy, uz), _v3B.set(vx, vy, vz));
                    if (_v3C.x * nx + _v3C.y * ny + _v3C.z * nz < 0) { vx = -vx; vy = -vy; vz = -vz; }
                }
            }
            lamps.set(String(item.id), {px, py, pz, ux, uy, uz, vx, vy, vz, radius, kind, r: 1, g: 0.88, b: 0.585, level: 0, slot: -1});
        }
        if (lamps.size > capacity) ensureCapacity(lamps.size);
        markUpload();
    }

    function update(id, rgb, level) {
        if (disposed) return;
        const lamp = lamps.get(String(id));
        if (!lamp) return;
        const lv = Number.isFinite(level) && level > 0 ? level : 0;
        toLinearRgb(rgb, _linScratch);
        const exposure = readExposure();
        if (exposure !== packedExposure) {
            lamp.level = lv;
            if (lv > 0) { lamp.r = _linScratch[0]; lamp.g = _linScratch[1]; lamp.b = _linScratch[2]; }
            repackAll(exposure, true);
            return;
        }
        if (lamp.level === lv && (lv === 0 || (lamp.r === _linScratch[0] && lamp.g === _linScratch[1] && lamp.b === _linScratch[2]))) return;
        lamp.level = lv;
        if (lv > 0) { lamp.r = _linScratch[0]; lamp.g = _linScratch[1]; lamp.b = _linScratch[2]; }
        if (excessOf(lamp, exposure, _exScratch)) {
            if (lamp.slot === -1) {
                if (activeCount >= capacity && !ensureCapacity(activeCount + 1)) return;
                lamp.slot = activeCount++;
                activeList.push(lamp);
                writeSlot(lamp.slot, lamp, _exScratch);
            } else {
                const off = lamp.slot * STRIDE + 12;
                data[off] = _exScratch[0]; data[off + 1] = _exScratch[1]; data[off + 2] = _exScratch[2]; data[off + 3] = _exScratch[3];
            }
            if (warmState === 'idle') warm(refRenderer, refScene, refCamera);
            markUpload();
        } else if (lamp.slot !== -1) {
            const slot = lamp.slot, last = activeList.pop();
            activeCount--;
            if (last && last !== lamp) {
                data.copyWithin(slot * STRIDE, activeCount * STRIDE, (activeCount + 1) * STRIDE);
                last.slot = slot;
                activeList[slot] = last;
            }
            lamp.slot = -1;
            markUpload();
        }
    }

    function onContextLost(e) {
        e?.preventDefault?.();
        lost = true; warmToken++; clearLinkTimer(); pendingProgram = null;
        linked = false; linkFailed = false; warmState = 'idle'; updateVisibility();
    }
    function onContextRestored() {
        lost = false;
        warm(refRenderer, refScene, refCamera);
        repackAll(readExposure(), true);
    }
    refRenderer?.domElement?.addEventListener?.('webglcontextlost', onContextLost);
    refRenderer?.domElement?.addEventListener?.('webglcontextrestored', onContextRestored);

    return {
        mesh, setLamps, update, warm,
        beforeRender() { syncExposure(); },
        stats() {
            syncExposure(); readViewport();
            const draws = mesh.visible ? 1 : 0;
            const cov = draws ? estimateCoverage() : {pixels: 0, fraction: 0};
            return {
                lamps: lamps.size, instances: activeCount, draws, triangles: draws ? activeCount * 8 : 0,
                programs: linkFailed ? 0 : 1, textureUnits: 0, capacity, bufferBytes: data.byteLength,
                linked, linkFailed, compileMs: Math.round(compileMs * 100) / 100,
                maxScreenFraction, coveredPixels: cov.pixels, coveredFraction: cov.fraction,
            };
        },
        dispose() {
            if (disposed) return;
            disposed = true; warmToken++; clearLinkTimer(); pendingProgram = null;
            refRenderer?.domElement?.removeEventListener?.('webglcontextlost', onContextLost);
            refRenderer?.domElement?.removeEventListener?.('webglcontextrestored', onContextRestored);
            mesh.removeFromParent(); mesh.onBeforeRender = () => {};
            geometry.dispose(); material.dispose();
            lamps.clear(); activeList.length = 0;
            refRenderer = refScene = refCamera = null;
        },
    };
}
