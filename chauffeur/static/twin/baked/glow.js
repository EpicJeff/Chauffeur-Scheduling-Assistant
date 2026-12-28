import * as THREE from 'three';

const BLOOM_THRESHOLD = 1.6, EMITTER_GAIN = 3, GLOW_CEILING = 2.2;
const STRIDE = 16, INITIAL_CAPACITY = 16, MAX_LAMP_SCREEN_FRAC = 0.032, DEFAULT_BG = 0.045;
const OCT_AREA_K = 8 * Math.tan(Math.PI / 8), C_OCT = Math.tan(Math.PI / 8);
const KIND_CODE = {point: 0, line: 1, area: 2, screen: 3, patch: 4};
const W5 = [0.480, 0.465, 0.450, 0.435, 0.420], S5 = [4.0, 13.92, 39.84, 103.94, 256.66];
const GL_X = [0.06943184, 0.33000948, 0.66999052, 0.93056816], GL_W = [0.17392742, 0.32607258, 0.32607258, 0.17392742];
const OCT_CORNERS = new Float32Array([0, 0, 1, 1, 1, 1, -1, 1, -1, 1, -1, -1, -1, -1, 1, -1, 1, -1]);
const OCT_PADS = new Float32Array([0, 0, 1, C_OCT, C_OCT, 1, -C_OCT, 1, -1, C_OCT, -1, -C_OCT, -C_OCT, -1, C_OCT, -1, 1, -C_OCT]);
const OCT_INDICES = new Uint16Array([0, 1, 2, 0, 2, 3, 0, 3, 4, 0, 4, 5, 0, 5, 6, 0, 6, 7, 0, 7, 8, 0, 8, 1]);

const KERNEL_COMMON = `const float W5[5] = float[5](0.480, 0.465, 0.450, 0.435, 0.420), S5[5] = float[5](4.0, 13.92, 39.84, 103.94, 256.66);
float erfFast(float x) { return sign(x) * sqrt(max(0.0, 1.0 - exp(-1.27323954 * x * x))); }
float box1d(float x, float hs, float s) { float i = 0.70710678 / s; return 0.5 * (erfFast((x + hs) * i) - erfFast((x - hs) * i)); }`;

const VERTEX_SHADER = `precision highp float;
in vec2 aCorner; in vec2 aPad; in vec4 iPosRad; in vec4 iAxisU; in vec4 iAxisV; in vec4 iColor;
uniform mat4 viewMatrix; uniform mat4 projectionMatrix; uniform vec3 cameraPosition;
uniform vec4 uViewport; uniform float uMaxFrac; uniform float uExposure;
flat out vec2 vCenterPx; flat out vec2 vBasisX; flat out vec4 vShape; flat out vec4 vColor; flat out vec4 vRef; flat out vec2 vExt;
${KERNEL_COMMON}
vec2 toPx(vec4 c) { return uViewport.xy + (c.xy / max(c.w, 0.02) * 0.5 + 0.5) * uViewport.zw; }
float srgbAces(float x) {
    float v = x / 0.6, a = clamp((v * (v + 0.0245786) - 0.000090537) / (v * (0.983729 * v + 0.4329510) + 0.238081), 0.0, 1.0);
    return a < 0.0031308 ? a * 12.92 : 1.055 * pow(a, 1.0 / 2.4) - 0.055;
}
vec2 projEnd(vec3 vc, vec3 vd, float s, bool ortho) {
    vec3 p = vc + vd * s;
    if (!ortho && p.z > -0.15) { float dn = vd.z * s; p = vc + vd * (s * (abs(dn) > 1e-5 ? clamp((-0.15 - vc.z) / dn, 0.0, 1.0) : 0.0)); }
    return toPx(projectionMatrix * vec4(p, 1.0));
}
vec4 placeOnPlane(vec2 ndc, vec3 pV, vec3 nV, bool ortho) {
    if (ortho) {
        vec2 xy = vec2((ndc.x - projectionMatrix[3][0]) / projectionMatrix[0][0], (ndc.y - projectionMatrix[3][1]) / projectionMatrix[1][1]);
        return projectionMatrix * vec4(xy, pV.z - dot(xy - pV.xy, nV.xy) / max(nV.z, 1e-5), 1.0);
    }
    vec3 ray = vec3((ndc.x + projectionMatrix[2][0]) / projectionMatrix[0][0], (ndc.y + projectionMatrix[2][1]) / projectionMatrix[1][1], -1.0);
    return projectionMatrix * vec4(ray * max(-dot(pV, nV), 1e-4), -dot(ray, nV));
}
vec4 clampWall(vec4 best, vec2 ndc, vec3 pV, vec3 wW, bool ortho) {
    float d = length(wW); if (d <= 1e-4) return best;
    vec3 nV = normalize(mat3(viewMatrix) * wW);
    float eps = min(clamp(0.008 + max(-pV.z, 0.0) * 0.0005, 0.008, 0.02), d * 0.15);
    vec3 qV = pV + nV * (d - eps);
    // Orthographic: a ray that starts on the lamp's side meets the plane before it starts, so the farther depth is the
    // present one. A wall within 0.06 degrees of edge-on (every wall in a plan view) hides nothing and is left out.
    if (ortho ? nV.z <= 1e-3 : -dot(qV, nV) <= 0.0) return best;
    vec4 cW = placeOnPlane(ndc, qV, nV, ortho);
    return cW.z / cW.w > best.z / best.w ? cW : best;
}
float computePad(float a, float b, float maxCh, float bg, float maxPadPx) {
    float slope = max((srgbAces((bg + 0.02) * uExposure) - srgbAces(bg * uExposure)) * 50.0, 0.08);
    float kCut = (0.00588 / slope) / max(maxCh, 1e-4) * 0.85, pad = 2.0, maj = max(a, b);
    for (int m = 0; m < 5; m++) {
        float s = S5[m], s2 = s * s, amp = W5[m] * sqrt((1.0 - exp(-0.5 * a * a / s2)) * (1.0 - exp(-0.5 * b * b / s2)));
        if (amp <= kCut) continue;
        float ea = amp * (0.5 + 0.5 / (1.0 + maj / s));
        pad = max(pad, maj < s ? max(0.0, sqrt(2.0 * (s2 + 0.25 * maj * maj) * log(amp / kCut)) - maj)
            : (ea > kCut ? sqrt(2.0 * s2 * log(ea / kCut)) : 0.0));
    }
    return min(pad, maxPadPx);
}
void main() {
    vec3 P = iPosRad.xyz, uVec = iAxisU.xyz, vVec = iAxisV.xyz, planeN = vec3(0.0);
    float radius = iPosRad.w, kind = iAxisU.w, bg = iAxisV.w, facing = 1.0;
    bool ortho = projectionMatrix[3][3] > 0.5;
    vec3 toCam = ortho ? normalize(vec3(viewMatrix[0][2], viewMatrix[1][2], viewMatrix[2][2])) : normalize(cameraPosition - P);
    vec3 viewC = (viewMatrix * vec4(P, 1.0)).xyz; vec4 clipC = projectionMatrix * vec4(viewC, 1.0);
    if (!ortho && clipC.w <= 0.05) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    if (kind > 2.5) {
        float nl = length(vVec); if (nl <= 1e-6) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
        planeN = vVec / nl;
        float cn = dot(planeN, toCam), dPerp = ortho ? 10.0 : -dot(viewC, normalize(mat3(viewMatrix) * planeN));
        if (cn <= 0.025 || dPerp <= 0.001) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
        facing = smoothstep(0.025, 0.10, cn);
    } else if (kind > 1.5) {
        vec3 n = cross(uVec, vVec); float nl = length(n); if (nl > 1e-6) { planeN = n / nl; facing = smoothstep(-0.12, 0.28, dot(planeN, toCam)); }
    } else if (kind > 0.5) {
        float nl = length(vVec); if (nl > 1e-6) facing = smoothstep(-0.30, 0.25, dot(vVec / nl, toCam));
    } else if (kind > -0.5) {
        float nl = length(vVec); if (nl > 0.5) { planeN = vVec / nl; facing = smoothstep(-0.32, -0.05, dot(planeN, toCam)); }
    }
    if (facing <= 0.002) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    vec2 centerPx = toPx(clipC), eX = vec2(1.0, 0.0);
    float pxPerM = abs(projectionMatrix[1][1]) * 0.5 * uViewport.w / max(clipC.w, 0.05);
    float rSrcPx = max(radius * pxPerM, 0.75), halfW = 0.0, halfH = 0.0, aK = rSrcPx, bK = rSrcPx, aD = rSrcPx;
    vec3 anchorW = P;
    if (kind > 2.5) {
        vec3 t1 = cross(planeN, toCam); float t1l = length(t1);
        t1 = t1l > 1e-4 ? t1 / t1l : normalize(cross(planeN, abs(planeN.y) < 0.9 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0)));
        vec3 v1 = mat3(viewMatrix) * (t1 * radius), v2 = mat3(viewMatrix) * (cross(t1, planeN) * radius);
        vec2 p1 = 0.5 * (projEnd(viewC, v1, 1.0, ortho) - projEnd(viewC, v1, -1.0, ortho));
        vec2 p2 = 0.5 * (projEnd(viewC, v2, 1.0, ortho) - projEnd(viewC, v2, -1.0, ortho));
        float l1 = length(p1); if (l1 > 0.25) eX = p1 / l1;
        aD = max(l1, 0.75); aK = aD * uVec.x; bK = max(abs(dot(p2, vec2(-eX.y, eX.x))), 0.35) * uVec.x;
    } else if (kind > 0.5 && kind < 1.5) {
        vec3 vu = mat3(viewMatrix) * uVec; vec2 pP = projEnd(viewC, vu, 1.0, ortho), pM = projEnd(viewC, vu, -1.0, ortho);
        vec2 ax = 0.5 * (pP - pM); float al = length(ax); if (al > 0.5) eX = ax / al;
        halfW = al; centerPx = 0.5 * (pP + pM); anchorW = P + aCorner.x * uVec; aK = max(halfW, rSrcPx * 0.886); bK = rSrcPx * 0.886;
    } else if (kind >= 1.5) {
        vec3 vu = mat3(viewMatrix) * uVec, vv = mat3(viewMatrix) * vVec;
        vec2 uPx = 0.5 * (projEnd(viewC, vu, 1.0, ortho) - projEnd(viewC, vu, -1.0, ortho));
        vec2 vPx = 0.5 * (projEnd(viewC, vv, 1.0, ortho) - projEnd(viewC, vv, -1.0, ortho));
        float ul = length(uPx), vl = length(vPx);
        if (ul >= vl && ul > 0.5) { eX = uPx / ul; halfW = ul + abs(dot(vPx, eX)); halfH = abs(dot(vPx, vec2(-eX.y, eX.x))); }
        else if (vl > 0.5) { eX = vPx / vl; halfW = vl + abs(dot(uPx, eX)); halfH = abs(dot(uPx, vec2(-eX.y, eX.x))); }
        anchorW = P + aCorner.x * uVec + aCorner.y * vVec; aK = max(halfW, rSrcPx * 0.886); bK = max(halfH, rSrcPx * 0.886);
    }
    vec3 col = iColor.rgb * facing;
    float bgRim = bg + (kind > 2.5 ? uVec.z / pow(1.0 + 4.0 * uVec.y, 1.5) : 0.0);
    float pad = computePad(aK, bK, max(col.r, max(col.g, col.b)), bgRim, kind > 2.5 ? 240.0 : 180.0);
    float maxArea = (kind > 2.5 ? min(0.45, uMaxFrac * 12.0) : uMaxFrac) * uViewport.z * uViewport.w;
    bool isEllip = kind < 0.5 || kind > 2.5;
    float rx = aK + pad, ry = bK + pad, haloPad = pad, rectKEdge = 0.0;
    if (isEllip) {
        if (${OCT_AREA_K.toFixed(6)} * rx * ry > maxArea) { float sc = sqrt(maxArea / (${OCT_AREA_K.toFixed(6)} * rx * ry)); rx *= sc; ry *= sc; }
    } else {
        float boxArea = 4.0 * halfW * halfH;
        if (boxArea > maxArea * 0.85) { float sc = sqrt((maxArea * 0.85) / boxArea); halfW *= sc; halfH *= sc; }
        float bq = 4.0 * (halfW + halfH), cq = 4.0 * halfW * halfH - maxArea;
        haloPad = min(pad, max((-bq + sqrt(max(0.0, bq * bq - 4.0 * ${OCT_AREA_K.toFixed(6)} * cq))) / (2.0 * ${OCT_AREA_K.toFixed(6)}), 0.0));
        rx = halfW + haloPad; ry = halfH + haloPad;
        float ax = max(halfW, rSrcPx * 0.886), ay = max(halfH, rSrcPx * 0.886);
        for (int m = 0; m < 5; m++) rectKEdge += W5[m] * box1d(0.0, ax, S5[m]) * box1d(halfH + haloPad, ay, S5[m]);
    }
    vec2 eY = vec2(-eX.y, eX.x);
    vec2 vertPx = isEllip ? centerPx + (aPad.x * rx) * eX + (aPad.y * ry) * eY
        : centerPx + (aCorner.x * halfW + aPad.x * haloPad) * eX + (aCorner.y * halfH + aPad.y * haloPad) * eY;
    vec2 ndc = ((vertPx - uViewport.xy) / uViewport.zw) * 2.0 - 1.0;
    float distToCam = ortho ? 10.0 : length(cameraPosition - anchorW), hasPlane = step(0.5, length(planeN));
    if (kind > 2.5) {
        vec3 nV = normalize(mat3(viewMatrix) * planeN);
        float eps = min(clamp(0.012 + distToCam * 0.0006, 0.012, 0.03), (ortho ? 10.0 : -dot(viewC, nV)) * 0.45);
        gl_Position = placeOnPlane(ndc, (viewMatrix * vec4(P + planeN * eps, 1.0)).xyz, nV, ortho);
    } else if (kind < 0.5 && hasPlane < 0.5) {
        vec4 clipZ = projectionMatrix * vec4(0.0, 0.0, viewC.z + min(radius * 1.2 + 0.05, distToCam * 0.45), 1.0);
        float wC = max(clipZ.w, 0.02); gl_Position = vec4(ndc * wC, clipZ.z, wC);
        if (kind < -0.5) {
            gl_Position = clampWall(gl_Position, ndc, viewC, uVec, ortho);
            gl_Position = clampWall(gl_Position, ndc, viewC, vVec, ortho);
        }
    } else if (hasPlane > 0.5 && (kind < 0.5 || kind > 1.5)) {
        vec3 nEff = normalize(mix(toCam, planeN, smoothstep(0.0, 0.35, dot(planeN, toCam))));
        vec3 nV = normalize(mat3(viewMatrix) * nEff);
        float clear = min(kind < 0.5 ? radius * 1.2 + 0.04 : max(radius, 0.04) + 0.03, (ortho ? 10.0 : -dot(viewC, nV)) * 0.45);
        gl_Position = placeOnPlane(ndc, (viewMatrix * vec4(P + nEff * clear, 1.0)).xyz, nV, ortho);
    } else {
        vec4 clipD = projectionMatrix * (viewMatrix * vec4(anchorW + toCam * min(radius * 1.2 + 0.05, distToCam * 0.45), 1.0));
        float wC = max(clipD.w, 0.02); gl_Position = vec4(ndc * wC, clipD.z, wC);
    }
    vCenterPx = centerPx; vBasisX = eX;
    vShape = isEllip ? vec4(aK, bK, aD, max(aD * (bK / max(aK, 1e-4)), 0.35)) : vec4(halfW, halfH, rSrcPx, haloPad);
    vColor = vec4(col, kind); vRef = kind > 2.5 ? vec4(bg, uVec.z, uVec.y, 1.0) : vec4(bg, 0.0, 0.0, 0.0);
    vExt = isEllip ? vec2(rx, ry) : vec2(rectKEdge, 0.0);
}`;

const FRAGMENT_SHADER = `precision highp float;
uniform float uExposure;
flat in vec2 vCenterPx; flat in vec2 vBasisX; flat in vec4 vShape; flat in vec4 vColor; flat in vec4 vRef; flat in vec2 vExt;
out vec4 outColor;
${KERNEL_COMMON}
vec3 aces(vec3 c) {
    const mat3 mIn = mat3(0.59719, 0.07600, 0.02840, 0.35458, 0.90834, 0.13383, 0.04823, 0.01566, 0.83777);
    const mat3 mOut = mat3(1.60475, -0.10208, -0.00327, -0.53108, 1.10813, -0.07276, -0.07367, -0.00605, 1.07602);
    vec3 v = mIn * (c / 0.6);
    return clamp(mOut * ((v * (v + 0.0245786) - 0.000090537) / (v * (0.983729 * v + 0.4329510) + 0.238081)), 0.0, 1.0);
}
vec3 linToSrgb(vec3 c) { return mix(c * 12.92, 1.055 * pow(max(c, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055, step(vec3(0.0031308), c)); }
float ellipKernel(float r, float rDir, float a, float b) {
    float acc = 0.0;
    for (int m = 0; m < 5; m++) {
        float s = S5[m], s2 = s * s, p0 = sqrt((1.0 - exp(-0.5 * a * a / s2)) * (1.0 - exp(-0.5 * b * b / s2)));
        acc += W5[m] * box1d(r, rDir, s) * (p0 / max(box1d(0.0, rDir, s), 1e-6));
    }
    return acc;
}
float boxKernel(float lx, float ly, float ax, float ay) {
    float acc = 0.0; for (int m = 0; m < 5; m++) acc += W5[m] * box1d(lx, ax, S5[m]) * box1d(ly, ay, S5[m]); return acc;
}
void main() {
    vec2 d = gl_FragCoord.xy - vCenterPx, eX = vBasisX, eY = vec2(-eX.y, eX.x);
    float lx = dot(d, eX), ly = dot(d, eY), kind = vColor.a, k = 0.0, kEdge = 0.0, u = 0.0;
    if (kind < 0.5 || kind > 2.5) {
        u = length(vec2(lx / max(vExt.x, 1.0), ly / max(vExt.y, 1.0))); if (u >= 1.0) discard;
        float a = vShape.x, b = vShape.y, r = length(vec2(lx, ly));
        vec2 dir = r > 1e-4 ? vec2(lx, ly) / r : vec2(1.0, 0.0);
        float rDir = (a * b) / max(length(vec2(b * dir.x, a * dir.y)), 1e-4);
        k = ellipKernel(r, rDir, a, b);
        if (u > 0.55) {
            float rEdge = (vExt.x * vExt.y) / max(length(vec2(vExt.y * dir.x, vExt.x * dir.y)), 1e-4);
            kEdge = ellipKernel(rEdge, rDir, a, b);
        }
    } else {
        float hw = vShape.x, hh = vShape.y, rSrc = vShape.z, pad = vShape.w;
        float distOut = length(vec2(max(abs(lx) - hw, 0.0), max(abs(ly) - hh, 0.0))); if (distOut >= pad) discard;
        u = distOut / max(pad, 1e-4); float ax = max(hw, rSrc * 0.886), ay = max(hh, rSrc * 0.886);
        k = boxKernel(lx, ly, ax, ay); kEdge = vExt.x;
    }
    vec3 bloomLin = vColor.rgb * max(0.0, k - kEdge * smoothstep(0.55, 1.0, u));
    float lRef = vRef.x;
    if (vRef.w > 0.5) { vec2 nq = vec2(lx / vShape.z, ly / vShape.w); lRef += vRef.y / pow(1.0 + vRef.z * dot(nq, nq), 1.5); }
    vec3 baseSrgb = linToSrgb(aces(vec3(lRef) * uExposure)), litSrgb = linToSrgb(aces((vec3(lRef) + bloomLin) * uExposure));
    outColor = vec4(clamp(max(litSrgb - baseSrgb, vec3(0.0)) / max(vec3(1.0) - baseSrgb, vec3(0.02)), 0.0, 1.0), 1.0);
}`;

const vec3Of = (v, dx = 0, dy = 0, dz = 0) => !v ? [dx, dy, dz] : typeof v === 'number' ? [v, v, v]
    : Array.isArray(v) || ArrayBuffer.isView(v) ? [Number(v[0]) || 0, Number(v[1]) || 0, Number(v[2]) || 0]
    : [Number(v.x ?? v.r) || 0, Number(v.y ?? v.g) || 0, Number(v.z ?? v.b) || 0];

const _rgbColor = new THREE.Color(), _vpScratch = new THREE.Vector4();
const _v3A = new THREE.Vector3(), _v3B = new THREE.Vector3(), _v3C = new THREE.Vector3();
const _linScratch = [0, 0, 0], _exScratch = new Float64Array(8);

export function glowItems(manifest) {
    return (manifest?.layers ?? []).flatMap(layer => layer.kind === 'lamp'
        ? (layer.glow?.patches ?? []).map((patch, index) => ({
            ...patch, id: `patch:${layer.id}:${index}`, lamp: layer.lamp, kind: 'patch',
        }))
        : []);
}

export function wallsFor(manifest, lamp, position) {
    let nearest = .05;
    let walls = [];
    for (const layer of manifest?.layers ?? []) {
        if (layer.kind !== 'lamp' || layer.lamp !== lamp) continue;
        for (const bulb of layer.glow?.bulbs ?? []) {
            const distance = Math.hypot(bulb.position[0] - position[0], bulb.position[1] - position[1],
                bulb.position[2] - position[2]);
            if (distance <= nearest) {
                nearest = distance;
                walls = bulb.walls;
            }
        }
    }
    return walls;
}

function toLinearRgb(rgb, out) {
    if (!rgb) { _rgbColor.set('#fff1c9'); out[0] = _rgbColor.r; out[1] = _rgbColor.g; out[2] = _rgbColor.b; return; }
    if (rgb.isColor) { out[0] = Math.max(0, rgb.r); out[1] = Math.max(0, rgb.g); out[2] = Math.max(0, rgb.b); return; }
    const r = Number(rgb[0]) || 0, g = Number(rgb[1]) || 0, b = Number(rgb[2]) || 0;
    if (Math.max(r, g, b) > 1) { _rgbColor.setRGB(r / 255, g / 255, b / 255, THREE.SRGBColorSpace); out[0] = _rgbColor.r; out[1] = _rgbColor.g; out[2] = _rgbColor.b; }
    else { out[0] = Math.max(0, r); out[1] = Math.max(0, g); out[2] = Math.max(0, b); }
}

const bgLumOf = (bg, fb) => bg == null ? fb : typeof bg === 'number' ? (Number.isFinite(bg) && bg >= 0 ? bg : fb)
    : Math.max(0, (([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b)(vec3Of(bg)));

function excessOf(row, exposure, out) {
    if (row.level <= 0) { out[3] = 0; return false; }
    const threshold = BLOOM_THRESHOLD / exposure, ceiling = threshold * GLOW_CEILING;
    if (row.kind === 4) {
        if (row.h <= 0) { out[3] = 0; return false; }
        const e0r = row.r * row.level * row.er, e0g = row.g * row.level * row.eg, e0b = row.b * row.level * row.eb;
        const L0 = 0.2126 * e0r + 0.7152 * e0g + 0.0722 * e0b;
        const cLum0 = 0.2126 * Math.min(e0r, ceiling) + 0.7152 * Math.min(e0g, ceiling) + 0.0722 * Math.min(e0b, ceiling);
        if (L0 <= threshold || cLum0 <= threshold) { out[3] = 0; return false; }
        const U = Math.pow(L0 / threshold, 2 / 3) - 1;
        if (U <= 1e-6) { out[3] = 0; return false; }
        let sr = 0, sg = 0, sb = 0, sl = 0, su = 0;
        for (let i = 0; i < 4; i++) {
            const u = GL_X[i] * U, att = Math.pow(1 + u, -1.5);
            const cr = Math.min(e0r * att, ceiling), cg = Math.min(e0g * att, ceiling), cb = Math.min(e0b * att, ceiling);
            const lum = 0.2126 * cr + 0.7152 * cg + 0.0722 * cb;
            if (lum <= threshold) continue;
            const t = Math.min(1, (lum - threshold) / 0.01), w = GL_W[i] * (1 - threshold / lum) * t * t * (3 - 2 * t);
            sr += cr * w; sg += cg * w; sb += cb * w; sl += lum * w; su += u * lum * w;
        }
        if (sl <= 1e-6) { out[3] = 0; return false; }
        const rRatio = Math.max(0.35, Math.min(1, Math.sqrt(2 * su / (sl * U)))), invR2 = 1 / (rRatio * rRatio);
        out[0] = sr * invR2; out[1] = sg * invR2; out[2] = sb * invR2; out[3] = sl * invR2;
        out[4] = row.h * Math.sqrt(U); out[5] = rRatio; out[6] = U; out[7] = L0;
        return true;
    }
    const scale = row.level * (row.kind === 3 ? 1 : EMITTER_GAIN);
    const cr = Math.min(row.r * scale, ceiling), cg = Math.min(row.g * scale, ceiling), cb = Math.min(row.b * scale, ceiling);
    const lum = 0.2126 * cr + 0.7152 * cg + 0.0722 * cb;
    if (lum <= threshold) { out[3] = 0; return false; }
    const t = Math.min(1, (lum - threshold) / 0.01), w = Math.max(0, 1 - threshold / Math.max(lum, 1e-4)) * t * t * (3 - 2 * t);
    out[0] = cr * w; out[1] = cg * w; out[2] = cb * w; out[3] = lum * w;
    return true;
}

function approxPad(a, b, maxCh, bg, exp, capPx) {
    const kCut = (0.00588 / Math.max(4.6 / (1 + 7.5 * bg * exp), 0.08)) / Math.max(maxCh, 1e-4) * 0.85, maj = Math.max(a, b);
    let pad = 2;
    for (let m = 0; m < 5; m++) {
        const s = S5[m], s2 = s * s, amp = W5[m] * Math.sqrt((1 - Math.exp(-0.5 * a * a / s2)) * (1 - Math.exp(-0.5 * b * b / s2)));
        if (amp <= kCut) continue;
        const ea = amp * (0.5 + 0.5 / (1 + maj / s));
        pad = Math.max(pad, maj < s ? Math.max(0, Math.sqrt(2 * (s2 + 0.25 * maj * maj) * Math.log(amp / kCut)) - maj)
            : (ea > kCut ? Math.sqrt(2 * s2 * Math.log(ea / kCut)) : 0));
    }
    return Math.min(pad, capPx);
}

export function createBakedGlow({renderer, scene, camera,
    maxScreenFraction = MAX_LAMP_SCREEN_FRAC, _allocate = len => new Float32Array(len)} = {}) {
    let refRenderer = renderer || null, refScene = scene || null, refCamera = camera || null;
    const rowsById = new Map(), rowsByLamp = new Map(), activeList = [];
    const readExposure = (r = refRenderer) => { const e = r?.toneMappingExposure; return Number.isFinite(e) && e > 1e-3 ? e : 1; };
    const uniforms = {uViewport: {value: new THREE.Vector4(0, 0, 1920, 962)}, uExposure: {value: readExposure()}, uMaxFrac: {value: maxScreenFraction}};
    const material = new THREE.RawShaderMaterial({
        name: 'baked-lamp-glow', glslVersion: THREE.GLSL3, vertexShader: VERTEX_SHADER, fragmentShader: FRAGMENT_SHADER, uniforms,
        transparent: true, depthTest: true, depthWrite: false, side: THREE.DoubleSide, forceSinglePass: true,
        blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneMinusDstColorFactor, blendDst: THREE.OneFactor,
        toneMapped: false, fog: false,
    });
    material.userData = {bakedGlow: true, textureUnits: 0};
    material.customProgramCacheKey = () => 'baked-lamp-glow-2';

    let capacity = INITIAL_CAPACITY, data = _allocate(capacity * STRIDE), instBuffer = null, geometry = null;
    function buildGeometry(bufData) {
        const g = new THREE.InstancedBufferGeometry();
        g.setAttribute('aCorner', new THREE.BufferAttribute(OCT_CORNERS, 2));
        g.setAttribute('aPad', new THREE.BufferAttribute(OCT_PADS, 2));
        g.setIndex(new THREE.BufferAttribute(OCT_INDICES, 1));
        const ib = new THREE.InstancedInterleavedBuffer(bufData, STRIDE, 1).setUsage(THREE.DynamicDrawUsage);
        for (const [k, off] of [['iPosRad', 0], ['iAxisU', 4], ['iAxisV', 8], ['iColor', 12]]) g.setAttribute(k, new THREE.InterleavedBufferAttribute(ib, 4, off));
        g.instanceCount = 0; g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), Infinity);
        return {geometry: g, instBuffer: ib};
    }
    ({geometry, instBuffer} = buildGeometry(data));
    const mesh = new THREE.Mesh(geometry, material);
    mesh.name = 'Baked lamp glow'; mesh.frustumCulled = false; mesh.visible = false; mesh.renderOrder = 10;
    mesh.userData = {reflectionExclude: true, noOcclusion: true, bakedGlow: true}; mesh.raycast = () => {};
    refScene?.add(mesh);

    let disposed = false, lost = false, suspended = false, activeCount = 0, packedExposure = readExposure();
    let warmState = 'idle', readyMs = 0, warmStart = 0, pendingProgram = null, warmToken = 0;
    let needsRewarm = false, requeueAllowed = true;
    const hasParallelCompile = (r = refRenderer) => Boolean(r?.extensions?.has?.('KHR_parallel_shader_compile')
        ?? (!r?.getContext?.()?.isContextLost?.() && r?.getContext?.()?.getExtension?.('KHR_parallel_shader_compile')));
    const updateVisibility = () => { mesh.visible = !disposed && !lost && !suspended && warmState === 'ready' && activeCount > 0; };
    function setSuspended(flag) { const next = Boolean(flag); if (suspended !== next) { suspended = next; updateVisibility(); } }
    function markUpload() {
        geometry.instanceCount = activeCount;
        if (activeCount > 0) { instBuffer.clearUpdateRanges(); instBuffer.addUpdateRange(0, activeCount * STRIDE); instBuffer.needsUpdate = true; }
        updateVisibility();
    }

    function writeSlot(slot, row, ex) {
        const off = slot * STRIDE, isPatch = row.kind === 4;
        data[off] = row.px; data[off + 1] = row.py; data[off + 2] = row.pz; data[off + 3] = isPatch ? ex[4] : row.radius;
        data[off + 4] = isPatch ? ex[5] : row.ux; data[off + 5] = isPatch ? ex[6] : row.uy;
        data[off + 6] = isPatch ? ex[7] : row.uz; data[off + 7] = isPatch ? 3 : (row.kind >= 2 ? 2 : (row.hasWalls ? -1 : row.kind));
        data[off + 8] = row.vx; data[off + 9] = row.vy; data[off + 10] = row.vz; data[off + 11] = row.bg;
        data[off + 12] = ex[0]; data[off + 13] = ex[1]; data[off + 14] = ex[2]; data[off + 15] = ex[3];
    }

    function ensureCapacity(needed, copyCount = activeCount) {
        if (needed <= capacity) return true;
        let nextCap = capacity; while (nextCap < needed) nextCap *= 2;
        try {
            const nextData = _allocate(nextCap * STRIDE);
            if (copyCount > 0) nextData.set(data.subarray(0, copyCount * STRIDE));
            const built = buildGeometry(nextData), oldGeo = geometry;
            geometry = built.geometry; instBuffer = built.instBuffer; data = nextData; capacity = nextCap;
            geometry.instanceCount = copyCount; mesh.geometry = geometry; oldGeo.dispose();
            return true;
        } catch { return false; }
    }

    function finishWarm(ok) {
        pendingProgram = null; needsRewarm = false; warmState = ok ? 'ready' : 'failed';
        if (ok) readyMs = Math.max(0, performance.now() - warmStart);
        updateVisibility();
    }
    // A destroyed program is asked for again at most once per beforeRender(); reading stats() alone does not retry.
    // Without KHR_parallel_shader_compile, Three reports ready immediately and link/uniform queries can block.
    function checkPending(r = refRenderer) {
        if (disposed || lost) return;
        const destroyed = pendingProgram && Object.hasOwn(pendingProgram, 'program') && pendingProgram.program === undefined;
        if (destroyed || (needsRewarm && !pendingProgram)) {
            pendingProgram = null;
            if (!requeueAllowed) { needsRewarm = true; warmState = 'waiting'; updateVisibility(); return; }
            requeueAllowed = false; needsRewarm = false; warmState = 'idle'; warm(r, refScene, refCamera);
            return;
        }
        if (!pendingProgram) return;
        const prog = pendingProgram;
        try {
            if (prog.isReady?.() === false) return;
            const gl = (r || refRenderer)?.getContext?.();
            if (gl && prog.program && !gl.isContextLost?.() && gl.getProgramParameter?.(prog.program, gl.LINK_STATUS) === false) return finishWarm(false);
            prog.getUniforms?.();
            finishWarm(prog.diagnostics?.runnable !== false);
        } catch { finishWarm(false); }
    }

    function warm(r = refRenderer, s = refScene, c = refCamera) {
        if (disposed || lost || warmState !== 'idle') return;
        const ren = r || refRenderer, sc = s || refScene, cam = c || refCamera || new THREE.PerspectiveCamera();
        warmState = 'waiting'; warmStart = performance.now();
        const token = ++warmToken, prevVis = mesh.visible, prevCount = geometry.instanceCount;
        if (!ren) { finishWarm(true); return; }
        try {
            mesh.visible = true; geometry.instanceCount = Math.max(1, prevCount);
            if (ren.createProgramWarmup) {
                const iter = ren.createProgramWarmup([mesh], cam, sc || new THREE.Scene(), {
                    materials: new Map([[mesh, material]]), destination: ren.getRenderTarget?.() ?? null, shadows: false, prepare() {},
                });
                let prog = null; for (const p of iter) if (p) { prog = p; break; }
                mesh.visible = prevVis; geometry.instanceCount = prevCount;
                if (!prog) { finishWarm(true); return; }
                pendingProgram = prog; checkPending(ren);
            } else if (ren.compileAsync) {
                const ws = new THREE.Scene(); ws.add(new THREE.Mesh(geometry, material));
                mesh.visible = prevVis; geometry.instanceCount = prevCount;
                Promise.resolve(ren.compileAsync(ws, cam, sc)).then(
                    () => { if (!disposed && !lost && token === warmToken) finishWarm(true); },
                    () => { if (!disposed && !lost && token === warmToken) finishWarm(false); });
            } else { mesh.visible = prevVis; geometry.instanceCount = prevCount; finishWarm(true); }
        } catch { mesh.visible = prevVis; geometry.instanceCount = prevCount; finishWarm(false); }
    }

    function repackAll(exposure, forceUpload = false) {
        packedExposure = exposure; uniforms.uExposure.value = exposure;
        let count = 0; activeList.length = 0;
        for (const row of rowsById.values()) {
            if (!excessOf(row, exposure, _exScratch)) { row.slot = -1; row.missed = false; continue; }
            if (count >= capacity && !ensureCapacity(count + 1, count)) { row.slot = -1; row.missed = true; continue; }
            row.slot = count; row.missed = false; activeList.push(row); writeSlot(count++, row, _exScratch);
        }
        activeCount = count;
        if (count > 0 && warmState === 'idle') warm(refRenderer, refScene, refCamera);
        if (forceUpload || count > 0 || geometry.instanceCount !== count) markUpload();
    }

    function readViewport(r = refRenderer) {
        if (r?.getCurrentViewport) { r.getCurrentViewport(_vpScratch); if (_vpScratch.z > 0 && _vpScratch.w > 0) { if (!uniforms.uViewport.value.equals(_vpScratch)) uniforms.uViewport.value.copy(_vpScratch); return; } }
        if (r?.getDrawingBufferSize) { r.getDrawingBufferSize(_v3A); if (_v3A.x > 0 && _v3A.y > 0) uniforms.uViewport.value.set(0, 0, _v3A.x, _v3A.y); }
    }

    function syncExposure(r = refRenderer) { if (!disposed) { checkPending(r); const e = readExposure(r); if (e !== packedExposure) repackAll(e); } }
    mesh.onBeforeRender = (r, s, c) => { if (c) refCamera = c; readViewport(r); };

    function estimateCoverage() {
        const vp = uniforms.uViewport.value, total = vp.z * vp.w;
        if (!activeCount || !refCamera || total <= 0) return {pixels: 0, fraction: 0};
        refCamera.updateMatrixWorld?.(false);
        const m11 = Math.abs(refCamera.projectionMatrix?.elements?.[5] || 1), isOrtho = (refCamera.projectionMatrix?.elements?.[15] || 0) > 0.5;
        const exp = uniforms.uExposure.value, camPos = refCamera.getWorldPosition(_v3C);
        let pixels = 0;
        for (let i = 0; i < activeCount; i++) {
            const o = i * STRIDE, radius = data[o + 3], kind = data[o + 7], bg = data[o + 11];
            _v3B.set(data[o], data[o + 1], data[o + 2]).applyMatrix4(refCamera.matrixWorldInverse);
            if (!isOrtho && -_v3B.z <= 0.05) continue;
            const pxPerM = m11 * 0.5 * vp.w / Math.max(isOrtho ? 1 : -_v3B.z, 0.05), maxCh = Math.max(data[o + 12], data[o + 13], data[o + 14]);
            const maxArea = (kind > 2.5 ? Math.min(0.45, maxScreenFraction * 12) : maxScreenFraction) * total;
            if (kind < 0.5 || kind > 2.5) {
                let a = Math.max(radius * pxPerM, 0.75), b = a;
                if (kind > 2.5) {
                    const back = refCamera.matrixWorld.elements; // orthographic rays all share the camera's direction
                    const dx = isOrtho ? back[8] : camPos.x - data[o], dy = isOrtho ? back[9] : camPos.y - data[o + 1], dz = isOrtho ? back[10] : camPos.z - data[o + 2];
                    const cn = (data[o + 8] * dx + data[o + 9] * dy + data[o + 10] * dz) / (Math.hypot(dx, dy, dz) || 1);
                    if (cn <= 0.025) continue;
                    a *= data[o + 4]; b = Math.max(a * cn, 0.35 * data[o + 4]);
                }
                const bgRim = bg + (kind > 2.5 ? data[o + 6] / Math.pow(1 + 4 * data[o + 5], 1.5) : 0);
                const pad = approxPad(a, b, maxCh, bgRim, exp, kind > 2.5 ? 240 : 180);
                pixels += Math.min(maxArea, OCT_AREA_K * (a + pad) * (b + pad));
            } else {
                const rSrc = Math.max(radius * pxPerM, 0.75), hw = Math.hypot(data[o + 4], data[o + 5], data[o + 6]) * pxPerM;
                const hh = kind >= 2 ? Math.hypot(data[o + 8], data[o + 9], data[o + 10]) * pxPerM : 0;
                const pad = approxPad(Math.max(hw, rSrc * 0.886), Math.max(hh, rSrc * 0.886), maxCh, bg, exp, 180);
                pixels += Math.min(maxArea, 4 * hw * hh + 4 * (hw + hh) * pad + OCT_AREA_K * pad * pad);
            }
        }
        return {pixels: Math.round(pixels), fraction: pixels / total};
    }

    function setLamps(list = []) {
        if (disposed) return;
        rowsById.clear(); rowsByLamp.clear(); activeList.length = 0; activeCount = 0;
        for (const item of list || []) {
            if (!item || item.id == null) continue;
            const id = String(item.id), lampKey = String(item.lamp ?? item.id), kind = KIND_CODE[item.kind] ?? 0;
            const [px, py, pz] = vec3Of(item.position), [nx0, ny0, nz0] = vec3Of(item.normal), nl = Math.hypot(nx0, ny0, nz0);
            const nx = nl > 1e-6 ? nx0 / nl : 0, ny = nl > 1e-6 ? ny0 / nl : 0, nz = nl > 1e-6 ? nz0 / nl : 0;
            const radius = Number.isFinite(item.radius) && item.radius > 0 ? item.radius : (kind === 1 ? 0.025 : 0.1);
            let ux = 0, uy = 0, uz = 0, vx = nx, vy = ny, vz = nz, h = 0, er = 0, eg = 0, eb = 0, hasWalls = false;
            if (kind === 0 && nl <= 1e-6 && Array.isArray(item.walls)) {
                const ws = [];
                for (const w of item.walls) { const v = vec3Of(w); if (Math.hypot(v[0], v[1], v[2]) > 1e-4) { ws.push(v); if (ws.length === 2) break; } }
                if (ws.length) { hasWalls = true; [ux, uy, uz] = ws[0]; if (ws[1]) [vx, vy, vz] = ws[1]; }
            } else if (kind === 1) [ux, uy, uz] = vec3Of(item.axis || item.u);
            else if (kind === 2 || kind === 3) {
                [ux, uy, uz] = vec3Of(item.u, radius, 0, 0); [vx, vy, vz] = vec3Of(item.v, 0, radius, 0);
                if (nl > 1e-6 && _v3C.crossVectors(_v3A.set(ux, uy, uz), _v3B.set(vx, vy, vz)).dot(_v3A.set(nx, ny, nz)) < 0) { vx = -vx; vy = -vy; vz = -vz; }
            } else if (kind === 4) {
                h = Number.isFinite(item.h) && item.h > 0 ? item.h : 0;
                [er, eg, eb] = vec3Of(item.e); er = Math.max(0, er); eg = Math.max(0, eg); eb = Math.max(0, eb);
            }
            const bg = bgLumOf(item.bg, kind === 4 ? 0.03 : DEFAULT_BG);
            rowsById.set(id, {id, lampKey, px, py, pz, ux, uy, uz, vx, vy, vz, radius, kind, hasWalls, h, er, eg, eb, bg, r: 1, g: 0.88, b: 0.585, level: 0, slot: -1, missed: false});
        }
        for (const row of rowsById.values()) { let g = rowsByLamp.get(row.lampKey); if (!g) { g = []; rowsByLamp.set(row.lampKey, g); } g.push(row); }
        if (rowsById.size > capacity) ensureCapacity(rowsById.size, 0);
        markUpload();
    }

    function applyRow(row, lv, bgVal, exposure) {
        const nextBg = bgVal === undefined ? row.bg : bgLumOf(bgVal, row.bg);
        if (!row.missed && row.level === lv && row.bg === nextBg && (lv === 0 || (row.r === _linScratch[0] && row.g === _linScratch[1] && row.b === _linScratch[2]))) return false;
        row.level = lv; row.bg = nextBg; if (lv > 0) { row.r = _linScratch[0]; row.g = _linScratch[1]; row.b = _linScratch[2]; }
        if (excessOf(row, exposure, _exScratch)) {
            if (row.slot === -1) { if (activeCount >= capacity && !ensureCapacity(activeCount + 1)) { row.missed = true; return false; } row.slot = activeCount++; activeList.push(row); }
            row.missed = false; writeSlot(row.slot, row, _exScratch); return true;
        }
        row.missed = false;
        if (row.slot !== -1) {
            const slot = row.slot, last = activeList.pop(); activeCount--;
            if (last && last !== row) { data.copyWithin(slot * STRIDE, activeCount * STRIDE, (activeCount + 1) * STRIDE); last.slot = slot; activeList[slot] = last; }
            row.slot = -1; return true;
        }
        return false;
    }

    function update(id, rgb, level, bg) {
        if (disposed) return;
        const key = String(id), group = rowsByLamp.get(key), single = group ? null : rowsById.get(key);
        if (!group && !single) return;
        const lv = Number.isFinite(level) && level > 0 ? level : 0;
        toLinearRgb(rgb, _linScratch);
        const exposure = readExposure();
        if (exposure !== packedExposure) {
            for (const row of group || [single]) {
                row.level = lv; if (bg !== undefined) row.bg = bgLumOf(bg, row.bg);
                if (lv > 0) { row.r = _linScratch[0]; row.g = _linScratch[1]; row.b = _linScratch[2]; }
            }
            repackAll(exposure, true); return;
        }
        let dirty = false;
        if (group) { for (let i = 0; i < group.length; i++) if (applyRow(group[i], lv, bg, exposure)) dirty = true; }
        else if (applyRow(single, lv, bg, exposure)) dirty = true;
        if (dirty) { if (activeCount > 0 && warmState === 'idle') warm(refRenderer, refScene, refCamera); markUpload(); }
    }

    function onContextLost(e) { e?.preventDefault?.(); lost = true; warmToken++; pendingProgram = null; needsRewarm = false; warmState = 'idle'; readyMs = 0; updateVisibility(); }
    function onContextRestored() { lost = false; requeueAllowed = true; warm(refRenderer, refScene, refCamera); repackAll(readExposure(), true); }
    refRenderer?.domElement?.addEventListener?.('webglcontextlost', onContextLost);
    refRenderer?.domElement?.addEventListener?.('webglcontextrestored', onContextRestored);

    return {
        mesh, setLamps, update, warm, setSuspended, beforeRender(r = refRenderer) { requeueAllowed = true; syncExposure(r); },
        stats() {
            syncExposure(); readViewport();
            const draws = mesh.visible ? 1 : 0, cov = draws ? estimateCoverage() : {pixels: 0, fraction: 0};
            return {
                lamps: rowsById.size, instances: activeCount, draws, triangles: draws ? activeCount * 8 : 0,
                programs: warmState === 'failed' ? 0 : 1, textureUnits: 0, capacity, bufferBytes: data.byteLength,
                linked: warmState === 'ready', waiting: warmState === 'waiting', failed: warmState === 'failed',
                parallelCompile: hasParallelCompile(), readyMs: Math.round(readyMs * 100) / 100,
                maxScreenFraction, coveredPixels: cov.pixels, coveredFraction: cov.fraction,
            };
        },
        dispose() {
            if (disposed) return;
            disposed = true; warmToken++; pendingProgram = null; needsRewarm = false;
            refRenderer?.domElement?.removeEventListener?.('webglcontextlost', onContextLost);
            refRenderer?.domElement?.removeEventListener?.('webglcontextrestored', onContextRestored);
            mesh.removeFromParent(); mesh.onBeforeRender = () => {}; geometry.dispose(); material.dispose();
            rowsById.clear(); rowsByLamp.clear(); activeList.length = 0; refRenderer = refScene = refCamera = null;
        },
    };
}
