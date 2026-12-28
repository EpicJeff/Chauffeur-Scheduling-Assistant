/**
 * Argyle Character: "Drop" — the glass orb, alive.
 *
 * Self-contained ES module on vendored three.js r187 (Drop alone, no SDF mesher).
 * Contract:
 *   export function build(THREE, { dark, look, mesh }) ->
 *     { root, anchors, setDark, setLook, setState, setLevel, pose, update, warm, dispose }
 */

export const MESH_FILE = 'argyle_character.mesh.bin';

export const VALID_STATES = [
  'idle',
  'listening',
  'thinking',
  'speaking',
  'done',
  'couldnt',
  'asking',
];

export const DEFAULT_LOOK = Object.freeze({
  tint: '#8866c6',
  milk: '#ebd4ff',
  finish: 0.24,
  iris: '#8454f0',
  eyeShape: 'round',
  tip: true,
});

// Shared framing so stills, live home canvas, and the 96 px proof match pixel-for-pixel.
// Visible span at z=0 is ~1.54 units (y in [-0.23, 1.31], x in [-0.77, 0.77]):
// feet, ground contact, tip, done-hop, and asking raised arm are never cut off,
// while the round orb body (~0.79 units) fills ~52% of the canvas width (~96 px in a 184 px canvas).
export const HOME_CAMERA = Object.freeze({
  az: 11,
  el: 6,
  dist: 2.88,
  targetY: 0.54,
  fov: 30,
});

// Tighter face-forward framing for <= 44 px slots (tab bar orb & More tile) without cutting tip/arms/feet.
export const SMALL_CAMERA = Object.freeze({
  az: 8,
  el: 5,
  dist: 2.18,
  targetY: 0.50,
  fov: 30,
});

const TRANSITION_SECONDS = 0.25;

// ---------------------------------------------------------------------------
// Minimal math & disposal helpers (self-contained)
// ---------------------------------------------------------------------------

function clamp(x, lo, hi) {
  return x < lo ? lo : x > hi ? hi : x;
}

function mix(a, b, t) {
  return a + (b - a) * t;
}

function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
}

function disposeCharacter(root) {
  const geos = new Set();
  const mats = new Set();
  const texs = new Set();
  root.traverse((obj) => {
    if (obj.geometry) geos.add(obj.geometry);
    if (obj.material) {
      const list = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of list) {
        mats.add(m);
        if (m.uniforms) {
          for (const u of Object.values(m.uniforms)) {
            if (u && u.value && typeof u.value.dispose === 'function') texs.add(u.value);
          }
        }
      }
    }
  });
  for (const t of texs) t.dispose();
  for (const m of mats) m.dispose();
  for (const g of geos) g.dispose();
}

// ---------------------------------------------------------------------------
// Fast Quantized Binary Mesh Decoder (never runs SDF mesher in the browser)
// Supports both synchronous decodeMesh() and frame-sliced decode inside warm().
// ---------------------------------------------------------------------------

function toUint8Array(input) {
  if (input instanceof Uint8Array) return input;
  if (input instanceof ArrayBuffer) return new Uint8Array(input);
  if (ArrayBuffer.isView(input)) return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
  throw new Error('Drop build() requires baked mesh data (ArrayBuffer, Uint8Array, or decoded mesh)');
}

function parseMetaFromFloat32(meta) {
  return {
    orbCenter: [meta[0], meta[1], meta[2]],
    orbRadii: [meta[3], meta[4], meta[5]],
    shoulderL: [meta[6], meta[7], meta[8]],
    shoulderR: [meta[9], meta[10], meta[11]],
    tipBase: [meta[12], meta[13], meta[14]],
    mouthCenter: [meta[15], meta[16], meta[17]],
    anchorHat: [meta[18], meta[19], meta[20]],
    anchorGlasses: [meta[21], meta[22], meta[23]],
    anchorScarf: [meta[24], meta[25], meta[26]],
  };
}

function parseMeshHeader(input) {
  if (input && input._decodedDropV2) return { decoded: input, meta: input.meta, u8: null, partHeaders: null };
  const u8 = toUint8Array(input);
  const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  if (
    u8.byteLength < 12 ||
    u8[0] !== 0x44 || u8[1] !== 0x52 || u8[2] !== 0x50 || u8[3] !== 0x32
  ) {
    throw new Error('Invalid Drop baked mesh magic header (expected DRP2)');
  }
  if (dv.getUint16(4, true) !== 1) throw new Error('Unsupported Drop baked mesh version');
  const partCount = dv.getUint16(6, true);
  const metaCount = dv.getUint16(8, true);

  let off = 12;
  const metaArr = new Float32Array(metaCount);
  for (let i = 0; i < metaCount; i++) {
    metaArr[i] = dv.getFloat32(off, true);
    off += 4;
  }

  const partHeaders = [];
  for (let p = 0; p < partCount; p++) {
    const hasUv = (u8[off] & 1) !== 0;
    const matId = u8[off + 1];
    const vCount = dv.getUint32(off + 4, true);
    const iCount = dv.getUint32(off + 8, true);
    const idxByteLen = dv.getUint32(off + 12, true);
    const pMinX = dv.getFloat32(off + 16, true);
    const pMinY = dv.getFloat32(off + 20, true);
    const pMinZ = dv.getFloat32(off + 24, true);
    const pScX = dv.getFloat32(off + 28, true);
    const pScY = dv.getFloat32(off + 32, true);
    const pScZ = dv.getFloat32(off + 36, true);
    off += 40;
    const posOff = off; off += vCount * 6;
    const normOff = off; off += vCount * 4;
    const extraOff = off; off += vCount * 3;
    const uvOff = off; if (hasUv) off += vCount * 4;
    const idxOff = off; off += idxByteLen;
    partHeaders.push({
      hasUv, matId, vCount, iCount, idxByteLen,
      pMinX, pMinY, pMinZ, pScX, pScY, pScZ,
      posOff, normOff, extraOff, uvOff, idxOff,
    });
  }

  return { decoded: null, meta: parseMetaFromFloat32(metaArr), u8, partHeaders };
}

function decodePartVertexRange(u8, h, out, startV, endV) {
  const inv65535 = 1 / 65535;
  const inv32767 = 1 / 32767;
  const inv255 = 1 / 255;
  const inv127 = 1 / 127;
  const uvScale = 1.5 / 32767;

  const scX = h.pScX * inv65535;
  const scY = h.pScY * inv65535;
  const scZ = h.pScZ * inv65535;
  const { pMinX, pMinY, pMinZ, matId, hasUv } = h;
  const { pos, norm, extra, uv } = out;

  let po = h.posOff + startV * 6;
  let no = h.normOff + startV * 4;
  let eo = h.extraOff + startV * 3;
  let uo = h.uvOff + startV * 4;

  for (let i = startV, i2 = startV * 2, i3 = startV * 3, i4 = startV * 4; i < endV; i++, i2 += 2, i3 += 3, i4 += 4) {
    pos[i3] = pMinX + (u8[po] | (u8[po + 1] << 8)) * scX;
    pos[i3 + 1] = pMinY + (u8[po + 2] | (u8[po + 3] << 8)) * scY;
    pos[i3 + 2] = pMinZ + (u8[po + 4] | (u8[po + 5] << 8)) * scZ;
    po += 6;

    let ox = u8[no] | (u8[no + 1] << 8);
    let oy = u8[no + 2] | (u8[no + 3] << 8);
    if (ox >= 32768) ox -= 65536;
    if (oy >= 32768) oy -= 65536;
    let x = ox * inv32767;
    let y = oy * inv32767;
    let z = 1.0 - Math.abs(x) - Math.abs(y);
    if (z < 0) {
      const nx = (1.0 - Math.abs(y)) * (x >= 0 ? 1 : -1);
      const ny = (1.0 - Math.abs(x)) * (y >= 0 ? 1 : -1);
      x = nx;
      y = ny;
    }
    const invL = 1.0 / (Math.sqrt(x * x + y * y + z * z) || 1);
    norm[i3] = x * invL;
    norm[i3 + 1] = y * invL;
    norm[i3 + 2] = z * invL;
    no += 4;

    const rawParam = u8[eo + 2];
    extra[i4] = matId;
    extra[i4 + 1] = u8[eo] * inv255;
    extra[i4 + 2] = u8[eo + 1] * inv255;
    extra[i4 + 3] = matId === 0 ? (rawParam - 128) * inv127 : (matId === 1 ? (rawParam < 128 ? -1 : 1) : rawParam * inv255);
    eo += 3;

    if (hasUv) {
      let su = u8[uo] | (u8[uo + 1] << 8);
      let sv = u8[uo + 2] | (u8[uo + 3] << 8);
      if (su >= 32768) su -= 65536;
      if (sv >= 32768) sv -= 65536;
      uv[i2] = su * uvScale;
      uv[i2 + 1] = sv * uvScale;
      uo += 4;
    }
  }
}

function decodeIndicesDeltaVarint(u8, offset, byteLen, iCount, vCount) {
  const idx = vCount > 65535 ? new Uint32Array(iCount) : new Uint16Array(iCount);
  let p = offset;
  const end = offset + byteLen;
  let prev = 0;
  for (let i = 0; i < iCount && p < end; i++) {
    let shift = 0;
    let zz = 0;
    while (p < end) {
      const b = u8[p++];
      zz |= (b & 0x7f) << shift;
      if ((b & 0x80) === 0) break;
      shift += 7;
    }
    prev += (zz & 1) ? -((zz + 1) >>> 1) : (zz >>> 1);
    idx[i] = prev;
  }
  return idx;
}

function allocPartBuffers(h) {
  return {
    matId: h.matId,
    pos: new Float32Array(h.vCount * 3),
    norm: new Float32Array(h.vCount * 3),
    extra: new Float32Array(h.vCount * 4),
    uv: new Float32Array(h.vCount * 2),
    indices: null,
    bounds: [h.pMinX, h.pMinY, h.pMinZ, h.pMinX + h.pScX, h.pMinY + h.pScY, h.pMinZ + h.pScZ],
  };
}

export function decodeMesh(input) {
  if (input && input._decodedDropV2) return input;
  const parsed = parseMeshHeader(input);
  const { u8, partHeaders, meta } = parsed;
  const parts = [];
  for (let p = 0; p < partHeaders.length; p++) {
    const h = partHeaders[p];
    const out = allocPartBuffers(h);
    decodePartVertexRange(u8, h, out, 0, h.vCount);
    out.indices = decodeIndicesDeltaVarint(u8, h.idxOff, h.idxByteLen, h.iCount, h.vCount);
    parts.push(out);
  }
  return { _decodedDropV2: true, parts, meta };
}

export async function loadMesh(url = new URL(MESH_FILE, import.meta.url).href) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Failed to fetch Drop mesh (${res.status}): ${url}`);
  return res.arrayBuffer();
}

/** Run `fn` synchronously inside the next animation frame callback (honest frame slicing). */
function runInFrame(fn) {
  return new Promise((resolve, reject) => {
    const exec = () => {
      try {
        resolve(fn());
      } catch (err) {
        reject(err);
      }
    };
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(exec);
    else setTimeout(exec, 0);
  });
}

// ---------------------------------------------------------------------------
// Ultra-Fast Procedural Textures (2 texture units; <4 ms even at 4x throttle)
// ---------------------------------------------------------------------------

function buildPlaceholderTexture(THREE) {
  const tex = new THREE.DataTexture(new Uint8Array([0, 0, 255, 0]), 1, 1, THREE.RGBAFormat);
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

/** Soft, dreamy domain-warped blown-glass curl wisps (32x32 bilinear, <1 ms @ 1x). */
function buildSwirlNoiseTexture(THREE) {
  const size = 32;
  const data = new Uint8Array(size * size * 4);
  const inv = (Math.PI * 2) / size;
  const s1 = new Float32Array(size);
  const c1 = new Float32Array(size);
  for (let i = 0; i < size; i++) {
    s1[i] = Math.sin(i * inv);
    c1[i] = Math.cos(i * inv);
  }
  for (let y = 0; y < size; y++) {
    const v = y * inv;
    const sv = s1[y], cv = c1[y];
    for (let x = 0; x < size; x++) {
      const u = x * inv;
      const su = s1[x], cu = c1[x];
      const wx = 0.72 * Math.sin(v + 0.55 * cu) + 0.34 * (cu * cv + su * sv);
      const wy = 0.72 * Math.cos(u + 0.55 * sv) + 0.34 * (su * cv + cu * sv);
      const u2 = u + wx * 0.92;
      const v2 = v + wy * 0.92;
      const curlA = 0.5 + 0.5 * Math.sin(u2 + Math.cos(v2 * 2.0 + 0.6) * 1.4);
      const curlB = 0.5 + 0.5 * Math.cos(v2 - Math.sin(u2 * 2.0 - 0.8) * 1.3);
      const v1 = smoothstep(0.22, 0.90, curlA * (0.58 + 0.42 * (su * cv - cu * sv + wy * 0.35)));
      const v2w = smoothstep(0.24, 0.90, curlB * (0.58 + 0.42 * (cu * cv - su * sv - wx * 0.35)));
      const idx = (y * size + x) * 4;
      data[idx] = clamp((v1 * 255 + 0.5) | 0, 0, 255);
      data[idx + 1] = clamp((v2w * 255 + 0.5) | 0, 0, 255);
      data[idx + 2] = 255;
      data[idx + 3] = 255;
    }
  }
  const tex = new THREE.DataTexture(data, size, size, THREE.RGBAFormat);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

/** Crisp glossy eye iris + deep pupil + twin catchlights lookup texture (48x48, <2 ms @ 1x). */
function buildEyeLookupTexture(THREE) {
  const size = 48;
  const data = new Uint8Array(size * size * 4);
  const inv = 2.0 / (size - 1);
  for (let y = 0; y < size; y++) {
    const py = y * inv - 1.0;
    const py2 = py * py;
    const c1y = (py - 0.30) / 0.23;
    const c2y = (py + 0.26) / 0.11;
    const c1y2 = c1y * c1y;
    const c2y2 = c2y * c2y;
    const cresY = smoothstep(-0.02, -0.74, py);
    for (let x = 0; x < size; x++) {
      const px = x * inv - 1.0;
      const r = Math.sqrt(px * px + py2);
      const irisRing = smoothstep(0.95, 0.60, r) * smoothstep(0.36, 0.56, r);
      const lowerCres = cresY * smoothstep(0.90, 0.38, r);
      const notPupil = smoothstep(0.41, 0.49, r);
      const notRim = 1.0 - smoothstep(0.82, 0.98, r) * 0.78;
      const c1x = (px + 0.28) / 0.22;
      const c2x = (px - 0.27) / 0.11;
      const d1 = c1x * c1x + c1y2;
      const d2 = c2x * c2x + c2y2;
      const c1 = d1 < 0.81 ? 1.0 - smoothstep(0.44, 0.88, Math.sqrt(d1)) : 0.0;
      const c2 = d2 < 0.77 ? 1.0 - smoothstep(0.42, 0.86, Math.sqrt(d2)) : 0.0;
      const catchVal = clamp(c1 + c2 * 0.78, 0, 1);
      const idx = (y * size + x) * 4;
      data[idx] = clamp((irisRing * 255 + 0.5) | 0, 0, 255);
      data[idx + 1] = clamp((lowerCres * 255 + 0.5) | 0, 0, 255);
      data[idx + 2] = clamp((notPupil * notRim * 255 + 0.5) | 0, 0, 255);
      data[idx + 3] = clamp((catchVal * 255 + 0.5) | 0, 0, 255);
    }
  }
  const tex = new THREE.DataTexture(data, size, size, THREE.RGBAFormat);
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

// ---------------------------------------------------------------------------
// Ultra-Lean Fast-Compiling Shaders (packed palette array -> <380 ms cold)
// ---------------------------------------------------------------------------

const DROP_VERT = /* glsl */ `
precision highp float;
attribute vec3 position;
attribute vec3 normal;
attribute vec2 uv;
attribute vec4 aExtra;
uniform mat4 modelMatrix;
uniform mat4 viewMatrix;
uniform mat4 projectionMatrix;
uniform vec3 uGeo[4];
uniform vec4 uArmPose;
uniform vec3 uTipPose;
varying vec3 vWorldPos;
varying vec3 vLocalPos;
varying vec3 vNormalW;
varying vec3 vOrbNormalW;
varying vec2 vUv;
varying vec4 vExtra;
vec3 rZ(vec3 v, float a) { float c = cos(a), s = sin(a); return vec3(v.x * c - v.y * s, v.x * s + v.y * c, v.z); }
vec3 rX(vec3 v, float a) { float c = cos(a), s = sin(a); return vec3(v.x, v.y * c - v.z * s, v.y * s + v.z * c); }
vec3 rY(vec3 v, float a) { float c = cos(a), s = sin(a); return vec3(v.x * c + v.z * s, v.y, -v.x * s + v.z * c); }
void main() {
  vec3 pos = position, nrm = normal;
  float id = aExtra.x;
  if (id < 0.5) {
    float p = aExtra.w, w = abs(p);
    if (w > 0.002) {
      float isR = step(0.0, p);
      vec3 piv = mix(uGeo[1], uGeo[2], isR);
      float raise = mix(uArmPose.x, uArmPose.y, isR);
      float fwd = mix(uArmPose.z, uArmPose.w, isR);
      float az = mix(-raise, raise, isR) * w, ay = mix(fwd, -fwd, isR) * w;
      float lift = max(raise, 0.0) * w;
      pos = piv + rY(rZ(pos - piv, az), ay) + vec3(mix(-1.0, 1.0, isR) * lift * 0.038, lift * 0.062, 0.0);
      nrm = normalize(rY(rZ(nrm, az), ay));
    }
  } else if (id > 1.5) {
    float b = smoothstep(0.28, 1.0, aExtra.w);
    b *= b;
    float az = uTipPose.z * b * 0.36 - uTipPose.x * b * 0.52;
    float ax = uTipPose.y * b * 0.32 + uTipPose.x * b * 0.28;
    pos = uGeo[3] + rX(rZ(pos - uGeo[3], az), ax);
    nrm = normalize(rX(rZ(nrm, az), ax));
  }
  vLocalPos = pos; vUv = uv; vExtra = aExtra;
  vec4 wp = modelMatrix * vec4(pos, 1.0);
  vWorldPos = wp.xyz;
  mat3 m3 = mat3(modelMatrix[0].xyz, modelMatrix[1].xyz, modelMatrix[2].xyz);
  vNormalW = normalize(m3 * nrm);
  vOrbNormalW = normalize(m3 * normalize(pos - uGeo[0]));
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`;

// uPal indices: 0:BaseCol 1:RefrBg 2:Absorb 3:MilkNear 4:MilkDeep 5:Creamy
//               6:CausCol 7:EdgeCol 8:AoDark 9:LashCol 10:IrisMid 11:IrisBright
//               12:EnvLo 13:EnvHi 14:SpecCol 15:RimCtrl(isCustom, rimStr, pearlTint)
const DROP_FRAG = /* glsl */ `
precision highp float;
uniform vec3 cameraPosition;
uniform sampler2D uNoiseTex;
uniform sampler2D uEyeTex;
uniform vec4 uLookA;
uniform vec4 uSwirlCS;
uniform vec3 uPal[16];
uniform vec3 uOrbCenter;
uniform vec3 uInvOrbRad;
uniform vec4 uMouthMeta;
uniform vec4 uEyePose;
uniform vec4 uFacePose;
varying vec3 vWorldPos;
varying vec3 vLocalPos;
varying vec3 vNormalW;
varying vec3 vOrbNormalW;
varying vec2 vUv;
varying vec4 vExtra;
void main() {
  float dk = uLookA.x, mk = uLookA.y, es = uLookA.z, gb = uLookA.w;
  float custom = uPal[15].x;
  float id = vExtra.x, isB = step(id, 0.5), isE = step(0.5, id) * step(id, 1.5);
  vec3 Nr = normalize(vNormalW), N = normalize(mix(Nr, normalize(vOrbNormalW), isE));
  vec3 V = normalize(cameraPosition - vWorldPos);
  float ao = mix(vExtra.y, 1.0, isE), th = mix(vExtra.z, 0.84, isE);
  float ndv = clamp(dot(N, V), 0.0, 1.0), ed = 1.0 - ndv, e2 = ed * ed;
  vec3 R = reflect(-V, N), Rf = normalize(-0.685 * V + (0.685 * ndv - 0.72) * N);
  vec3 ab = uPal[2] * (0.40 + 0.92 * th) * (0.74 + 1.55 * ed * e2 + 0.36 * ed);
  vec3 gc = mix(uPal[0], uPal[1] / (1.0 + ab * (1.0 + 0.52 * ab)), mix(0.62, 0.44, mk));
  vec3 p0 = vLocalPos - uOrbCenter;
  vec3 s1 = p0 + Rf * (clamp(-2.0 * dot(p0, Rf), 0.06, 0.78) * 0.32);
  vec2 z1 = vec2(s1.x * uSwirlCS.x - s1.z * uSwirlCS.y, s1.x * uSwirlCS.y + s1.z * uSwirlCS.x);
  vec2 z2 = vec2(s1.x * uSwirlCS.z + s1.z * uSwirlCS.w, -s1.x * uSwirlCS.w + s1.z * uSwirlCS.z);
  float swM = clamp((0.92 - length(s1 * uInvOrbRad)) * 2.4, 0.0, 1.0) * clamp((th - 0.16) * 2.6, 0.0, 1.0) * (1.0 - e2 * 0.88);
  gc = mix(gc, uPal[4], texture2D(uNoiseTex, z2 * 0.62 + vec2(0.31 - s1.y * 0.32, -s1.y * 0.46)).g * swM * mix(0.38, 0.34, dk) * (0.72 + 0.55 * mk) * mix(1.0, 0.92, custom));
  gc = mix(gc, uPal[3], texture2D(uNoiseTex, z1 * 0.74 + vec2(s1.y * 0.36, s1.y * 0.54)).r * swM * mix(0.42, 0.36, dk) * (0.68 + 0.68 * mk) * mix(1.0, 0.88, custom));
  float fW = clamp((mk - 0.22) * 1.28, 0.0, 1.0);
  gc = mix(gc, uPal[5] * (0.70 + 0.30 * ndv) * (0.88 + 0.12 * ao), fW * 0.78);
  gc = mix(gc, uPal[7], clamp((ed - 0.44) * 2.15, 0.0, 1.0) * (1.0 - clamp((ed - 0.90) * 10.0, 0.0, 1.0) * dk) * mix(0.62, 0.45, dk) * (1.0 - fW * 0.55) * (1.0 - custom));
  gc *= mix(1.0, 0.96 + 0.04 * clamp((0.40 - N.y) * 1.25, 0.0, 1.0), dk * (1.0 - fW * 0.6));
  vec3 qF = normalize(p0 * uInvOrbRad);
  if (custom > 0.5) {
    // Blown-glass inner vertical gradient in the tint's own hue: deeper crown, paler glowing belly
    float topGrad = smoothstep(-0.04, 0.84, qF.y) * (1.0 - fW * 0.42);
    float botGrad = smoothstep(0.14, -0.78, qF.y) * (1.0 - fW * 0.36);
    float edgeDeep = smoothstep(0.38, 0.82, ed) * (1.0 - fW * 0.50);
    gc *= mix(1.0, mix(0.64, 0.66, dk), topGrad * 0.78);
    gc *= mix(1.0, mix(0.84, 0.88, dk), edgeDeep * (1.0 - dk * 0.45));
    vec3 bellyGlow = mix(uPal[6], uPal[3], 0.32) * mix(1.06, 0.92, dk);
    gc = mix(gc, max(gc, bellyGlow), botGrad * mix(0.56, 0.48, dk));
  }
  float lA = clamp((-0.13 - N.y) * 1.85, 0.0, 1.0) * clamp((ed - 0.22) * 2.1, 0.0, 1.0) * (1.0 - clamp((ed - 0.86) * 8.0, 0.0, 1.0));
  gc += uPal[6] * (lA * (0.66 + 0.34 * clamp((0.46 - vLocalPos.y) * 2.4, 0.0, 1.0)) * mix(0.96, 1.02, dk) * (1.0 - fW * 0.32) * mix(1.0, 0.88, custom) + gb * 0.18 * clamp((0.84 - ed) * 1.35, 0.0, 1.0));
  gc *= mix(uPal[8], vec3(1.0), ao);
  float skyH = clamp(R.y * 0.5 + 0.5, 0.0, 1.0);
  vec3 env = mix(uPal[12], uPal[13], skyH);
  vec3 gCol = mix(gc, env, (0.035 + 0.965 * e2 * e2) * mix(0.24, 0.25, dk) * (1.0 - fW * 0.45) * mix(1.0, 0.82, custom));
  // Subtle inner-lit glow behind the face on dark pages, tinted by the active look.
  float fZone = smoothstep(0.38, 0.80, qF.z) * (1.0 - smoothstep(0.14, 0.78, length((qF.xy - vec2(0.0, -0.02)) * vec2(1.00, 1.16))));
  vec3 faceMilk = uPal[3] * 0.70;
  gCol = mix(gCol, max(gCol, faceMilk), fZone * dk * mix(0.24, 0.20, custom));
  if (uMouthMeta.w > 0.001) {
    float prl = uMouthMeta.w;
    float pPhase = ed * 1.15 + N.x * 0.28 + N.y * 0.32;
    vec3 irid = 0.64 + 0.36 * cos(6.28318 * (pPhase + vec3(0.04, 0.36, 0.70)));
    float curveBand = smoothstep(0.06, 0.60, ed) * (1.0 - smoothstep(0.84, 0.97, ed) * 0.45);
    vec3 nacreBase = mix(uPal[5] * 0.86, vec3(0.90, 0.88, 0.92), 0.34);
    vec3 nacre = nacreBase * mix(vec3(1.0), irid * 1.32, 0.76) + uPal[3] * 0.14;
    vec3 pCol = mix(gCol, nacre, curveBand * mix(0.62, 0.68, dk));
    float pSpec = pow(max(dot(R, vec3(-0.540, 0.720, 0.436)), 0.0), 7.5) * 0.54
                + pow(max(dot(R, vec3(0.640, 0.685, 0.346)), 0.0), 10.0) * 0.38;
    pCol += mix(uPal[14], irid * 1.24, 0.66) * pSpec * mix(0.68, 0.84, dk);
    gCol = mix(gCol, pCol, prl);
  }
  float iWs = 1.0 / mix(0.028, 0.34, mk);
  float k1 = max(dot(R, vec3(-0.540, 0.720, 0.436)), 0.05);
  vec2 u1 = vec2(dot(R, vec3(0.628, 0.0, 0.778)), dot(R, vec3(0.560, 0.694, -0.452))) / k1;
  float w1 = clamp(0.5 - max(abs(u1.x) - 0.42, abs(u1.y) - 0.175) * iWs, 0.0, 1.0) * clamp((k1 - 0.22) * 5.0, 0.0, 1.0);
  float k2 = max(dot(R, vec3(0.640, 0.685, 0.346)), 0.05);
  vec2 u2 = vec2(dot(R, vec3(0.476, 0.0, -0.880)), dot(R, vec3(-0.603, 0.728, -0.326))) / k2;
  float w2 = clamp(0.5 - max(abs(u2.x) - 0.105, abs(u2.y) - 0.28) * iWs, 0.0, 1.0) * clamp((k2 - 0.22) * 5.0, 0.0, 1.0);
  gCol += uPal[14] * clamp(w1 * 0.92 + w2 * 0.76, 0.0, 1.0) * mix(0.64, 0.66, dk) * (1.0 - fW * 0.62);
  gCol += mix(uPal[6] * 0.14, uPal[6] * 0.28, dk) * clamp((ed - 0.80) * 6.8, 0.0, 1.0) * (1.0 - custom);
  if (custom > 0.5) {
    float rLight = smoothstep(0.73, 0.92, ed);
    float rDark = smoothstep(0.81, 0.93, ed);
    float rimBand = mix(rLight * rLight, pow(rDark, 1.5), dk);
    gCol = mix(gCol, uPal[7], rimBand * uPal[15].y);
  }
  vec3 col = gCol;
  if (isB > 0.5) {
    if (qF.z > 0.42) {
      float ax = qF.x * inversesqrt(qF.x * qF.x + qF.z * qF.z + 1e-6), op = uFacePose.z, sm = uFacePose.w;
      float hw = mix(0.205, 0.258, max(sm, 0.0)) * mix(1.0, 1.14, op) * uMouthMeta.y;
      float xn = clamp(ax / hw, -1.0, 1.0);
      float dy = qF.y - uMouthMeta.x - (xn * xn - 0.38) * 0.094 * sm - sin(xn * 5.4) * 0.015 * uMouthMeta.z * (1.0 - 0.45 * xn * xn) + op * 0.056;
      float ry = (0.036 - 0.009 * xn * xn * (1.0 - op)) + op * 0.145;
      float d = length(vec2(ax / hw, (dy > 0.0 ? dy * (1.0 + op * 1.40) : dy) / ry)) - 1.0;
      float tM = clamp((0.18 - dy / ry) * 1.15, 0.0, 1.0) * clamp((0.88 - abs(xn)) * 1.5, 0.0, 1.0) * clamp((op - 0.14) * 2.6, 0.0, 1.0);
      vec3 mDark = mix(uPal[9] * 1.12, vec3(0.032, 0.012, 0.085), clamp(op * 2.4 + dk * 0.72, 0.0, 1.0));
      vec3 mC = mix(mDark, mix(vec3(0.76, 0.34, 0.66), vec3(0.96, 0.52, 0.90), dk), tM * 0.84);
      col = mix(col, mC, 1.0 - clamp((d + 0.08) * 6.0, 0.0, 1.0));
    }
  }
  if (isE > 0.5) {
    vec2 uv = vUv; float sd = vExtra.w, xOut = sd * uv.x, ux2 = uv.x * uv.x;
    float bl = uEyePose.x, hm = uEyePose.y, ew = uEyePose.z, sy = uEyePose.w;
    vec2 uvs = uv * (1.0 - ew * 0.07), au = vec2(uvs.x * 0.94, (uvs.y + 0.09 * uvs.x * uvs.x - 0.03) * 1.24);
    float rEye = mix(length(uvs), length(au), es) / 0.88, eyeM = 1.0 - clamp((rEye - 0.94) * 12.5, 0.0, 1.0);
    float sC = -0.18 - 0.16 * ux2, hA = -0.44 * ux2, lBh = mix(-1.18, 0.30, hm) + hA;
    float lT = min(min(mix(1.18, sC - 0.05, bl) - 0.16 * (1.0 - bl) * ux2, mix(1.30, 0.50 - 0.48 * xOut - 0.08 * ux2, sy)), mix(1.30, 0.34 + hA, clamp((hm - 0.62) * 2.63, 0.0, 1.0)));
    float lB = max(mix(-1.24, sC + 0.05, bl * bl) + 0.06 * (1.0 - bl) * ux2, lBh), dT = uv.y - lT;
    float cov = max(max(clamp((dT + 0.04) * 11.8, 0.0, 1.0), clamp((lB - uv.y + 0.04) * 11.8, 0.0, 1.0)), clamp((bl - 0.86) * 10.0, 0.0, 1.0));
    vec2 ep = mix(uvs, au, es * 0.40) + vec2(sd * 0.03 - uFacePose.x * 0.28, -uFacePose.y * 0.26);
    vec4 eS = texture2D(uEyeTex, ep * (0.50 - ew * 0.045 - sy * 0.105) + 0.5);
    float cL = texture2D(uEyeTex, uvs * 0.5 + 0.5).a, uAct = clamp((bl + sy * 0.8 - 0.04) * 6.0, 0.0, 1.0);
    vec3 eC = mix(mix(vec3(0.010, 0.006, 0.028), uPal[10], eS.r * mix(0.76, 0.96, max(ew, dk * 0.82))), uPal[11], eS.g * (1.0 + ew * 0.28 + dk * 0.44));
    eC *= mix(0.10, 1.0, eS.b) * (1.0 - clamp((rEye - 0.76) * 4.7, 0.0, 1.0) * 0.72) * (1.0 - clamp((dT + 0.22) * 3.8, 0.0, 1.0) * uAct * 0.42);
    float ef = 1.0 - max(dot(Nr, V), 0.0); ef *= ef; ef *= ef;
    eC += env * (0.04 + 0.96 * ef) * mix(0.18, 0.26, dk) + vec3(2.15, 2.08, 2.24) * cL * (1.0 + ew * 0.18 + sy * 0.14);
    // Tapered crescent strokes for happy, closed, upper-blink, and sympathy lids (no square corners close up).
    float tpH = sqrt(clamp(1.0 - ux2 * 1.42, 0.0, 1.0));
    float tpC = sqrt(clamp(1.0 - ux2 * 1.46, 0.0, 1.0));
    float hW = mix(0.055, 0.125, hm) * (0.06 + 0.94 * tpH);
    float cW = 0.056 * (0.06 + 0.94 * tpC);
    float tW = 0.046 * (0.14 + 0.86 * tpC);
    float bW = 0.048 * (0.12 + 0.88 * tpC);
    float brY = 0.82 - 0.42 * xOut - 0.08 * ux2;
    float lshH = (1.0 - smoothstep(hW * 0.38, hW, abs(uv.y - lBh))) * clamp((hm - 0.10) * 3.6, 0.0, 1.0) * smoothstep(0.0, 0.24, tpH) * clamp((1.06 - rEye) * 5.5, 0.0, 1.0);
    float lshC = (1.0 - smoothstep(cW * 0.38, cW, abs(uv.y - sC))) * clamp((bl - 0.78) * 6.2, 0.0, 1.0) * smoothstep(0.0, 0.22, tpC);
    float lshT = (1.0 - smoothstep(tW * 0.38, tW, abs(dT))) * uAct * (1.0 - clamp((bl - 0.84) * 8.3, 0.0, 1.0)) * eyeM * smoothstep(0.0, 0.18, tpC);
    float lshB = (1.0 - smoothstep(bW * 0.38, bW, abs(uv.y - brY))) * clamp((sy - 0.18) * 1.9, 0.0, 1.0) * smoothstep(0.0, 0.22, tpC);
    float lsh = max(max(lshT, lshC), max(lshH, lshB * 0.92));
    col = mix(mix(gCol, eC, eyeM * (1.0 - cov)), mix(uPal[9], vec3(0.032, 0.012, 0.090), dk * 0.72), clamp(lsh, 0.0, 1.0) * 0.95);
  }
  col = max(col * 1.04, 0.0);
  gl_FragColor = vec4((col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14), 1.0);
}
`;

// ---------------------------------------------------------------------------
// Expressive Seven-State Pose Curves (Pure, Readable at True 96 px)
// ---------------------------------------------------------------------------

const ZERO_RIG = Object.freeze({
  hopY: 0,
  squash: 0,
  tiltZ: 0,
  tiltX: 0,
  turnY: 0,
  armL: 0,
  armR: 0,
  armFwdL: 0,
  armFwdR: 0,
  tipCurl: 0,
  tipSwayX: 0,
  tipSwayZ: 0,
  blink: 0,
  eyeSmile: 0,
  eyeWide: 0,
  eyeSympathy: 0,
  gazeX: 0,
  gazeY: 0,
  mouthOpen: 0,
  mouthSmile: 0.58,
  mouthWidth: 1.0,
  mouthWobble: 0,
  glowBoost: 0,
  swirlSpeed: 0.30,
});

const RIG_KEYS = Object.keys(ZERO_RIG);

function unevenBlink(t) {
  if (t <= 0.25) return 0;
  const period = 19.5;
  const cyc = ((t % period) + period) % period;
  const times = [2.7, 6.9, 11.4, 14.1, 18.2];
  for (let i = 0; i < times.length; i++) {
    const dt = cyc - times[i];
    if (dt >= 0 && dt < 0.20) return Math.sin((dt / 0.20) * Math.PI);
  }
  return 0;
}

function idleGlance(t) {
  if (t <= 0.5) return 0;
  const period = 16.0;
  const cyc = ((t % period) + period) % period;
  if (cyc > 4.0 && cyc < 5.8) return 0.24 * Math.sin(((cyc - 4.0) / 1.8) * Math.PI);
  if (cyc > 11.6 && cyc < 13.2) return -0.22 * Math.sin(((cyc - 11.6) / 1.6) * Math.PI);
  return 0;
}

function evalIdle(t) {
  const p = { ...ZERO_RIG };
  const breath = Math.sin(t * 1.72);
  const sway = Math.sin(t * 0.74);
  const glance = idleGlance(t);
  p.squash = breath * 0.017;
  p.tiltZ = sway * 0.020;
  p.tiltX = Math.sin(t * 0.86) * 0.014;
  p.turnY = glance * 0.24;
  p.armL = 0.04 + Math.sin(t * 1.72 - 0.65) * 0.042;
  p.armR = -0.02 + Math.sin(t * 1.72 - 0.90) * 0.038;
  p.tipCurl = 0.04 + Math.sin(t * 1.72 - 0.85) * 0.06;
  p.tipSwayZ = Math.sin(t * 0.74 - 0.75) * 0.10;
  p.tipSwayX = Math.sin(t * 1.72 - 0.90) * 0.06;
  p.blink = unevenBlink(t);
  p.gazeX = glance;
  p.gazeY = Math.abs(glance) * 0.12;
  p.mouthSmile = 0.62;
  p.mouthWidth = 1.02;
  p.swirlSpeed = 0.30;
  return p;
}

function evalTargetRig(name, t, level) {
  const time = Number.isFinite(t) ? Math.max(0, t) : 0;
  const lv = clamp(Number.isFinite(level) ? level : 0, 0, 1);

  if (name === 'listening') {
    const p = { ...ZERO_RIG };
    p.squash = 0.036 + lv * 0.056 + Math.sin(time * 2.1) * 0.008;
    p.tiltX = 0.068 + lv * 0.048;
    p.tiltZ = 0.165 + lv * 0.042 + Math.sin(time * 1.3) * 0.016;
    p.turnY = -0.08;
    p.armL = 0.48 + lv * 0.42;
    p.armR = 0.48 + lv * 0.42;
    p.armFwdL = 0.24 + lv * 0.20;
    p.armFwdR = 0.24 + lv * 0.20;
    p.tipCurl = 0.16 + lv * 0.26;
    p.tipSwayX = -0.16 - lv * 0.18;
    p.tipSwayZ = -0.20 - lv * 0.08;
    p.eyeWide = 0.84 + lv * 0.16;
    p.blink = unevenBlink(time * 0.60);
    p.gazeY = 0.06 + lv * 0.04;
    p.mouthSmile = 0.14 + lv * 0.12;
    p.mouthOpen = 0.24 + lv * 0.16;
    p.mouthWidth = 0.50 + lv * 0.10;
    p.glowBoost = 0.30 + lv * 0.90;
    p.swirlSpeed = 0.48 + lv * 0.82;
    return p;
  }

  if (name === 'thinking') {
    const p = { ...ZERO_RIG };
    const drift = Math.sin(time * 1.35);
    p.squash = Math.sin(time * 1.8) * 0.018;
    p.tiltX = -0.165 + Math.sin(time * 1.1) * 0.022;
    p.tiltZ = -0.170 + drift * 0.028;
    p.turnY = 0.20 + drift * 0.05;
    p.armL = -0.20;
    p.armR = 1.08 + Math.sin(time * 2.1 - 0.4) * 0.07;
    p.armFwdR = 0.45;
    p.tipCurl = 0.96 + Math.sin(time * 2.6) * 0.20;
    p.tipSwayZ = -0.30 + Math.sin(time * 2.6 - 0.7) * 0.14;
    p.tipSwayX = 0.14;
    p.gazeX = 0.66 + drift * 0.08;
    p.gazeY = 0.66 + Math.cos(time * 1.4) * 0.05;
    p.mouthSmile = -0.08;
    p.mouthOpen = 0.04;
    p.mouthWidth = 0.46;
    p.glowBoost = 0.46 + 0.12 * Math.sin(time * 3.0);
    p.swirlSpeed = 1.90;
    return p;
  }

  if (name === 'speaking') {
    const p = { ...ZERO_RIG };
    const beat = Math.sin(time * 5.2);
    const sway = Math.sin(time * 2.3);
    const openCurve = Math.pow(smoothstep(0.04, 0.82, lv), 0.60);
    p.squash = openCurve * 0.058 + beat * 0.016;
    p.tiltZ = sway * 0.068;
    p.tiltX = 0.030 - openCurve * 0.050;
    p.turnY = Math.sin(time * 1.9 + 0.4) * 0.055;
    p.armL = 0.36 + openCurve * 0.46 + Math.sin(time * 5.2 - 0.55) * 0.16;
    p.armR = 0.30 + openCurve * 0.40 - Math.sin(time * 5.2 - 0.75) * 0.16;
    p.armFwdL = 0.24 + openCurve * 0.18;
    p.armFwdR = 0.24 + openCurve * 0.18;
    p.tipCurl = 0.12 + openCurve * 0.20;
    p.tipSwayZ = -sway * 0.20;
    p.tipSwayX = -openCurve * 0.24 + Math.sin(time * 5.2 - 0.9) * 0.10;
    p.blink = unevenBlink(time);
    p.gazeY = 0.04;
    p.mouthOpen = openCurve;
    p.mouthSmile = 0.50 + openCurve * 0.18;
    p.mouthWidth = 0.95 + 0.18 * Math.sin(time * 7.4 + 0.5) * openCurve;
    p.glowBoost = 0.24 + openCurve * 0.54;
    p.swirlSpeed = 0.62 + openCurve * 0.45;
    return p;
  }

  if (name === 'done') {
    const idle = evalIdle(time);
    if (time >= 1.50) return idle;
    const p = { ...idle };
    if (time < 0.14) {
      const u = time / 0.14;
      const e = u * u * (3 - 2 * u);
      p.squash = mix(idle.squash, -0.105, e);
      p.tiltX = mix(idle.tiltX, 0.070, e);
      p.armL = mix(idle.armL, -0.18, e);
      p.armR = mix(idle.armR, -0.18, e);
      p.tipSwayX = mix(idle.tipSwayX, 0.22, e);
      p.eyeSmile = 0.42 * e;
      p.mouthSmile = mix(idle.mouthSmile, 0.95, e);
      p.mouthWidth = mix(idle.mouthWidth, 1.15, e);
    } else if (time < 0.68) {
      const u = (time - 0.14) / 0.54;
      const arc = Math.sin(u * Math.PI);
      const liftIn = smoothstep(0.0, 0.22, u);
      p.hopY = 0.066 * arc;
      p.squash = mix(-0.105, 0.0, liftIn) + 0.064 * arc;
      p.tiltZ = mix(idle.tiltZ, 0.050, arc);
      p.tiltX = mix(0.070, 0.0, liftIn) - 0.048 * arc;
      p.armL = mix(-0.18, 1.38, smoothstep(0.0, 0.26, u)) * (1 - smoothstep(0.72, 1.0, u)) + 0.46 * smoothstep(0.72, 1.0, u);
      p.armR = p.armL;
      p.tipCurl = 0.24 * arc;
      p.tipSwayX = mix(0.22, 0.0, liftIn) + Math.sin(u * Math.PI * 2.0) * 0.14;
      p.tipSwayZ = -0.16 * arc;
      p.eyeSmile = mix(0.42, 1.0, smoothstep(0.0, 0.20, u));
      p.mouthSmile = mix(0.95, 1.0, smoothstep(0.0, 0.18, u));
      p.mouthOpen = 0.58 * arc;
      p.mouthWidth = 1.15 + 0.14 * arc;
      p.glowBoost = 0.72 * arc;
      p.swirlSpeed = mix(0.45, 1.35, arc);
    } else if (time < 0.96) {
      const u = (time - 0.68) / 0.28;
      const land = Math.sin(u * Math.PI);
      p.hopY = 0;
      p.squash = mix(0.0, idle.squash, u) - 0.088 * land;
      p.tiltZ = idle.tiltZ;
      p.armL = mix(0.46, idle.armL, u);
      p.armR = mix(0.46, idle.armR, u);
      p.tipSwayX = mix(0.0, idle.tipSwayX, u) + 0.22 * land;
      p.eyeSmile = mix(1.0, 0.52, u);
      p.mouthSmile = mix(1.0, 0.84, u);
      p.mouthWidth = mix(1.15, 1.08, u);
      p.mouthOpen = 0.0;
      p.glowBoost = 0.22 * land;
      p.swirlSpeed = mix(0.45, idle.swirlSpeed, u);
    } else {
      const u = smoothstep(0.96, 1.50, time);
      p.eyeSmile = mix(0.52, 0.0, u);
      p.mouthSmile = mix(0.84, idle.mouthSmile, u);
      p.mouthWidth = mix(1.08, idle.mouthWidth, u);
    }
    return p;
  }

  if (name === 'couldnt') {
    const p = { ...ZERO_RIG };
    const sinkIn = smoothstep(0.0, 0.26, time);
    const lookUp = smoothstep(0.68, 1.18, time);
    p.squash = -0.105 * sinkIn + Math.sin(time * 1.45) * 0.008;
    p.tiltX = mix(0.20, 0.085, lookUp) * sinkIn;
    p.tiltZ = -0.075 * sinkIn;
    p.turnY = mix(-0.07, 0.0, lookUp) * sinkIn;
    p.armL = -0.34 * sinkIn;
    p.armR = -0.34 * sinkIn;
    p.armFwdL = -0.10;
    p.armFwdR = -0.10;
    p.tipCurl = -0.26 * sinkIn;
    p.tipSwayX = 0.30 * sinkIn;
    p.tipSwayZ = 0.16 * sinkIn;
    p.eyeSympathy = 0.94 * sinkIn;
    p.blink = unevenBlink(time) * 0.85;
    p.gazeX = mix(-0.18, 0.0, lookUp) * sinkIn;
    p.gazeY = mix(-0.56, 0.42, lookUp) * sinkIn;
    p.mouthSmile = -0.58 * sinkIn;
    p.mouthOpen = 0.05 * sinkIn;
    p.mouthWidth = 0.68;
    p.mouthWobble = 1.0 * sinkIn;
    p.swirlSpeed = 0.14;
    return p;
  }

  if (name === 'asking') {
    const p = { ...ZERO_RIG };
    const bob = Math.sin(time * 2.1);
    p.squash = 0.026 + bob * 0.012;
    p.tiltZ = -0.205 + Math.sin(time * 1.4) * 0.020;
    p.tiltX = 0.020;
    p.turnY = 0.04;
    p.armL = 1.72 + Math.sin(time * 2.1 - 0.5) * 0.08;
    p.armR = -0.26 + Math.sin(time * 1.5) * 0.03;
    p.armFwdL = -0.18;
    p.tipCurl = 0.30 + Math.sin(time * 2.1 - 0.7) * 0.08;
    p.tipSwayZ = -0.24 + Math.sin(time * 1.4 - 0.7) * 0.08;
    p.tipSwayX = -0.06;
    p.eyeWide = 0.72;
    p.blink = unevenBlink(time);
    p.gazeX = 0.04;
    p.gazeY = 0.18;
    p.mouthSmile = 0.56;
    p.mouthOpen = 0.24;
    p.mouthWidth = 0.82;
    p.glowBoost = 0.34 + 0.08 * bob;
    p.swirlSpeed = 0.58;
    return p;
  }

  return evalIdle(time);
}

// ---------------------------------------------------------------------------
// Build Function (Binding Piece 4 Contract for Drop)
// ---------------------------------------------------------------------------

function makePartGeometry(THREE, part) {
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(part.pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(part.norm, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(part.uv, 2));
  geo.setAttribute('aExtra', new THREE.BufferAttribute(part.extra, 4));
  geo.setIndex(new THREE.BufferAttribute(part.indices, 1));
  if (part.bounds) {
    const b = part.bounds;
    geo.boundingBox = new THREE.Box3(
      new THREE.Vector3(b[0], b[1], b[2]),
      new THREE.Vector3(b[3], b[4], b[5]),
    );
    geo.boundingSphere = new THREE.Sphere();
    geo.boundingBox.getBoundingSphere(geo.boundingSphere);
  } else {
    geo.computeBoundingBox();
    geo.computeBoundingSphere();
  }
  return geo;
}

function buildDropGroundContact(THREE, { radius = 0.45, y = 0.0005, dark = false } = {}) {
  const geo = new THREE.PlaneGeometry(radius * 2, radius * 2, 1, 1);
  geo.rotateX(-Math.PI / 2);
  geo.translate(0, y, 0);
  const mat = new THREE.RawShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: {
      uDark: { value: dark ? 1.0 : 0.0 },
      uPulse: { value: 0.0 },
      uShadowCol: { value: new THREE.Vector3(dark ? 0.05 : 0.28, dark ? 0.03 : 0.20, dark ? 0.12 : 0.48) },
      uCausticCol: { value: new THREE.Vector3(dark ? 0.64 : 0.76, dark ? 0.46 : 0.62, dark ? 0.98 : 1.0) },
    },
    vertexShader: `precision highp float;attribute vec3 position;attribute vec2 uv;uniform mat4 modelViewMatrix;uniform mat4 projectionMatrix;varying vec2 vUv;void main(){vUv=uv*2.0-1.0;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}`,
    fragmentShader: `precision highp float;uniform float uDark;uniform float uPulse;uniform vec3 uShadowCol;uniform vec3 uCausticCol;varying vec2 vUv;void main(){vec2 q=vec2(vUv.x*0.96,vUv.y*1.06);float r=length(q);float ef=1.0-smoothstep(0.62,0.96,r);float soft=exp(-r*r*4.4)*ef,core=exp(-r*r*11.0)*ef;vec2 d=q-vec2(0.08,-0.06);float cs=exp(-dot(d,d)*18.0)*ef;float sA=(soft*0.26+core*0.14)*mix(1.0,0.65,uDark),cA=cs*mix(0.26,0.34,uDark)*(1.0+0.12*uPulse);float a=clamp(sA+cA,0.0,0.55);if(a<0.002)discard;vec3 col=mix(uShadowCol,uCausticCol,clamp(cA/max(a,1e-4)*1.25,0.0,1.0));gl_FragColor=vec4(col,a);}`,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.name = 'ground_contact';
  mesh.renderOrder = -1;
  return { mesh, geo, mat };
}

function makePlaceholderGeo(THREE) {
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 0, 1, 0, 0, 1]), 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(6), 2));
  geo.setAttribute('aExtra', new THREE.BufferAttribute(new Float32Array(12), 4));
  geo.setIndex(new THREE.BufferAttribute(new Uint16Array([0, 1, 2]), 1));
  geo.boundingBox = new THREE.Box3(new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 1, 0));
  geo.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0.5, 0), 0.6);
  return geo;
}

function parseColor(THREE, value, fallbackHex) {
  const c = new THREE.Color();
  try {
    if (value && value.isColor) c.copy(value);
    else if (Array.isArray(value) && value.length >= 3) c.setRGB(Number(value[0]) || 0, Number(value[1]) || 0, Number(value[2]) || 0);
    else if (typeof value === 'string' || typeof value === 'number') c.set(value);
    else c.set(fallbackHex);
  } catch {
    c.set(fallbackHex);
  }
  return c;
}

function linToSrgb(c) {
  const x = clamp(c, 0, 1);
  return x <= 0.0031308 ? x * 12.92 : 1.055 * Math.pow(x, 1 / 2.4) - 0.055;
}

function srgbToLin(c) {
  const x = clamp(c, 0, 1);
  return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
}

function relLum(r, g, b) {
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function colorsClose(a, b) {
  return Math.abs(a.r - b.r) < 1e-4 && Math.abs(a.g - b.g) < 1e-4 && Math.abs(a.b - b.b) < 1e-4;
}

function invAces(y) {
  const yc = clamp(y, 0.002, 0.955);
  const a = 2.51 - 2.43 * yc;
  const b = 0.03 - 0.59 * yc;
  const c = -0.14 * yc;
  return (-b + Math.sqrt(Math.max(b * b - 4 * a * c, 0))) / (2 * a);
}

function srgbVecToPreAces(sr, sg, sb, gain = 0.96) {
  return [invAces(sr) * gain, invAces(sg) * gain, invAces(sb) * gain];
}

function computeOuterRimPreAces(sr, sg, sb, isDark) {
  // Thin, natural blown-glass outer edge carrying ~3.5:1 contrast:
  // warmer amber-tinted thin edge for yellow on light pages, soft thin silver-tinted edge on dark pages.
  const lr = srgbToLin(sr), lg = srgbToLin(sg), lb = srgbToLin(sb);
  const lum = relLum(lr, lg, lb);
  const maxS = Math.max(sr, sg, sb), minS = Math.min(sr, sg, sb);
  const sat = maxS > 1e-4 ? (maxS - minS) / maxS : 0;

  let rr, rg, rb;
  if (!isDark) {
    // Light page (sky lum ~0.89): target edge lum ~0.205 -> ~3.68:1 contrast (clean, never heavy/dirty)
    const targetLum = 0.205;
    if (lum <= targetLum) {
      const sc = lum < 0.015 ? 1.0 : 0.84;
      rr = linToSrgb(lr * sc); rg = linToSrgb(lg * sc); rb = linToSrgb(lb * sc);
    } else {
      // For bright yellows (sr & sg high, sb low), warm the rim slightly toward honey-amber
      // so darkening does not turn yellow into dirty olive.
      let wr = lr, wg = lg, wb = lb;
      const yellowAmt = sat > 0.35 && sr > 0.55 && sg > 0.45 && sb < 0.45
        ? clamp((Math.min(sr, sg) - sb) * 1.4, 0, 1) * clamp(1.0 - Math.abs(sr - sg) * 2.2, 0, 1)
        : 0;
      if (yellowAmt > 0.01) {
        wg *= mix(1.0, 0.66, yellowAmt);
        wb *= mix(1.0, 0.55, yellowAmt);
      }
      const wLum = Math.max(relLum(wr, wg, wb), 1e-4);
      const sc = targetLum / wLum;
      rr = linToSrgb(Math.min(wr * sc, 0.95));
      rg = linToSrgb(Math.min(wg * sc, 0.95));
      rb = linToSrgb(Math.min(wb * sc, 0.95));
    }
  } else {
    // Dark page (sky lum ~0.025): target edge lum ~0.225..0.28 -> ~3.6..4.3:1 contrast (never neon 8:1)
    const targetLum = clamp(lum * 0.42 + 0.225, 0.225, 0.30);
    if (lum < 0.025) {
      // Near black -> thin delicate smoked-glass edge of light (~3.7:1, never glaring white)
      const v = linToSrgb(0.235);
      rr = v * 0.96; rg = v * 0.98; rb = Math.min(v * 1.04, 0.92);
    } else if (sat < 0.12) {
      const sc = targetLum / lum;
      rr = linToSrgb(Math.min(lr * sc, 0.82));
      rg = linToSrgb(Math.min(lg * sc, 0.82));
      rb = linToSrgb(Math.min(lb * sc, 0.82));
    } else {
      const sc = targetLum / lum;
      let tr = lr * sc, tg = lg * sc, tb = lb * sc;
      const pk = Math.max(tr, tg, tb);
      if (pk > 0.88) {
        let lo = 0, hi = 1;
        const mx = Math.max(lr, lg, lb, 1e-4);
        for (let it = 0; it < 12; it++) {
          const m = (lo + hi) * 0.5;
          const cr = mix((lr / mx) * 0.88, 0.88, m);
          const cg = mix((lg / mx) * 0.88, 0.88, m);
          const cb = mix((lb / mx) * 0.88, 0.88, m);
          if (relLum(cr, cg, cb) < targetLum) lo = m; else hi = m;
        }
        tr = mix((lr / mx) * 0.88, 0.88, hi);
        tg = mix((lg / mx) * 0.88, 0.88, hi);
        tb = mix((lb / mx) * 0.88, 0.88, hi);
      }
      rr = linToSrgb(tr); rg = linToSrgb(tg); rb = linToSrgb(tb);
    }
  }
  return srgbVecToPreAces(rr, rg, rb, 0.96);
}

function pullIrisForReadability(rawIris, isDark) {
  let r = clamp(rawIris.r, 0, 1);
  let g = clamp(rawIris.g, 0, 1);
  let b = clamp(rawIris.b, 0, 1);
  const lum = relLum(r, g, b);
  // Ensure dark irises (Brown #7b4a2f, Grey #5d6b7c, or very dark picker colours)
  // still show a clear, jewel-like iris ring and lower crescent inside the glossy eye.
  const minLum = isDark ? 0.14 : 0.17;
  if (lum < minLum) {
    if (lum < 0.015) {
      r = minLum * 0.92; g = minLum * 0.96; b = minLum * 1.10;
    } else {
      const sc = minLum / lum;
      r = clamp(r * sc, 0, 0.95);
      g = clamp(g * sc, 0, 0.95);
      b = clamp(b * sc, 0, 0.95);
    }
  }
  return [r, g, b];
}

function parseFinishSpec(val) {
  if (val === 'clear') return { finish: DEFAULT_LOOK.finish, pearl: 0.0, name: 'clear' };
  if (val === 'milky') return { finish: 0.92, pearl: 0.0, name: 'milky' };
  if (val === 'pearl') return { finish: 0.46, pearl: 1.0, name: 'pearl' };
  if (typeof val === 'number' || (typeof val === 'string' && val.trim() !== '' && Number.isFinite(Number(val)))) {
    const n = Number(val);
    if (Number.isFinite(n)) return { finish: clamp(n, 0, 1), pearl: 0.0, name: null };
  }
  return null;
}

export function build(THREE, { dark = false, look = {}, mesh } = {}) {
  const parsed = parseMeshHeader(mesh);
  const { meta } = parsed;

  const root = new THREE.Group();
  root.name = 'argyle_drop';

  const bodyRig = new THREE.Group();
  bodyRig.name = 'drop_body_rig';

  const placeholderTex = buildPlaceholderTexture(THREE);
  let noiseTex = placeholderTex;
  let eyeTex = placeholderTex;
  let texturesBuilt = false;
  let meshesBuilt = false;
  let disposed = false;

  const curLook = { ...DEFAULT_LOOK };
  let isDarkMode = Boolean(dark);
  let pearlAmount = 0.0;
  let hasExplicitMilk = false;
  let currentParts = null;

  const defaultTintCol = parseColor(THREE, DEFAULT_LOOK.tint, DEFAULT_LOOK.tint);
  const defaultMilkCol = parseColor(THREE, DEFAULT_LOOK.milk, DEFAULT_LOOK.milk);
  const defaultIrisCol = parseColor(THREE, DEFAULT_LOOK.iris, DEFAULT_LOOK.iris);

  const cTint = parseColor(THREE, curLook.tint, DEFAULT_LOOK.tint);
  const cMilk = parseColor(THREE, curLook.milk, DEFAULT_LOOK.milk);
  const cIris = parseColor(THREE, curLook.iris, DEFAULT_LOOK.iris);

  const mouthLat = (meta.mouthCenter[1] - meta.orbCenter[1]) / Math.max(meta.orbRadii[1], 1e-4);
  const pal = Array.from({ length: 16 }, () => new THREE.Vector3());

  const charMat = new THREE.RawShaderMaterial({
    uniforms: {
      uNoiseTex: { value: noiseTex },
      uEyeTex: { value: eyeTex },
      uLookA: { value: new THREE.Vector4(isDarkMode ? 1.0 : 0.0, curLook.finish, 0.0, 0.0) },
      uSwirlCS: { value: new THREE.Vector4(1.0, 0.0, 1.0, 0.0) },
      uPal: { value: pal },
      uGeo: {
        value: [
          new THREE.Vector3(...meta.orbCenter),
          new THREE.Vector3(...meta.shoulderL),
          new THREE.Vector3(...meta.shoulderR),
          new THREE.Vector3(...meta.tipBase),
        ],
      },
      uOrbCenter: { value: new THREE.Vector3(...meta.orbCenter) },
      uInvOrbRad: { value: new THREE.Vector3(1 / meta.orbRadii[0], 1 / meta.orbRadii[1], 1 / meta.orbRadii[2]) },
      uMouthMeta: { value: new THREE.Vector4(mouthLat, 1.0, 0.0, 0.0) },
      uArmPose: { value: new THREE.Vector4(0, 0, 0, 0) },
      uTipPose: { value: new THREE.Vector3(0, 0, 0) },
      uEyePose: { value: new THREE.Vector4(0, 0, 0, 0) },
      uFacePose: { value: new THREE.Vector4(0, 0, 0, 0.58) },
    },
    vertexShader: DROP_VERT,
    fragmentShader: DROP_FRAG,
  });

  const ground = buildDropGroundContact(THREE, { radius: 0.45, y: 0.0005, dark });

  function syncPaletteUniforms() {
    const dk = isDarkMode ? 1.0 : 0.0;
    const isDefTint = colorsClose(cTint, defaultTintCol);
    const isDefIris = colorsClose(cIris, defaultIrisCol);
    const isDefFinish = Math.abs(curLook.finish - DEFAULT_LOOK.finish) < 1e-4 && pearlAmount < 1e-4;
    const isExactDefault = isDefTint && isDefFinish && (!hasExplicitMilk || colorsClose(cMilk, defaultMilkCol));

    let ir, ig, ib;
    if (isDefIris) {
      ir = cIris.r; ig = cIris.g; ib = cIris.b;
    } else {
      [ir, ig, ib] = pullIrisForReadability(cIris, isDarkMode);
    }

    if (isExactDefault) {
      // Exact bit-for-bit original equations for Default Lavender (light & dark, pixel-identical)
      const tr = cTint.r, tg = cTint.g, tb = cTint.b;
      const mr = defaultMilkCol.r, mg = defaultMilkCol.g, mb = defaultMilkCol.b;
      pal[0].set(
        mix(mix(tr, mr, 0.22) * 1.16, mix(tr, mr, 0.21) * 0.98, dk),
        mix(mix(tg, mg, 0.22) * 1.16, mix(tg, mg, 0.21) * 0.98, dk),
        mix(mix(tb, mb, 0.22) * 1.16, mix(tb, mb, 0.21) * 0.98, dk),
      );
      pal[1].set(
        mix(mix(mr, tr * 1.18, 0.26) * 1.04, mix(mr, tr * 1.24, 0.33) * 0.91, dk),
        mix(mix(mg, tg * 1.18, 0.26) * 1.04, mix(mg, tg * 1.24, 0.33) * 0.91, dk),
        mix(mix(mb, tb * 1.18, 0.26) * 1.04, mix(mb, tb * 1.24, 0.33) * 0.91, dk),
      );
      const aMul = mix(0.96, 1.00, dk);
      pal[2].set(Math.max(1 - tr, 0.04) * aMul, Math.max(1 - tg, 0.04) * aMul, Math.max(1 - tb, 0.04) * aMul);
      pal[3].set(
        mix(mix(mr, tr * 1.32, 0.16) * 1.08, mix(mr, tr * 1.35, 0.23) * 0.96, dk),
        mix(mix(mg, tg * 1.32, 0.16) * 1.08, mix(mg, tg * 1.35, 0.23) * 0.96, dk),
        mix(mix(mb, tb * 1.32, 0.16) * 1.08, mix(mb, tb * 1.35, 0.23) * 0.96, dk),
      );
      pal[4].set(
        mix(mix(mr, tr, 0.48), mix(mr, tr, 0.53) * 0.90, dk),
        mix(mix(mg, tg, 0.48), mix(mg, tg, 0.53) * 0.90, dk),
        mix(mix(mb, tb, 0.48), mix(mb, tb, 0.53) * 0.90, dk),
      );
      pal[5].set(
        mix(mix(mr, tr * 1.42, 0.30) * 1.05, mix(mr, tr * 1.32, 0.36) * 0.85, dk),
        mix(mix(mg, tg * 1.42, 0.30) * 1.05, mix(mg, tg * 1.32, 0.36) * 0.85, dk),
        mix(mix(mb, tb * 1.42, 0.30) * 1.05, mix(mb, tb * 1.32, 0.36) * 0.85, dk),
      );
      pal[6].set(
        mix(mix(mr, tr * 1.45, 0.24) * 1.12, mix(mr, tr * 1.48, 0.31) * 1.00, dk),
        mix(mix(mg, tg * 1.45, 0.24) * 1.12, mix(mg, tg * 1.48, 0.31) * 1.00, dk),
        mix(mix(mb, tb * 1.45, 0.24) * 1.12, mix(mb, tb * 1.48, 0.31) * 1.00, dk),
      );
      pal[7].set(
        mix(tr * 0.46, mix(tr, mr, 0.16) * 0.54, dk),
        mix(tg * 0.46, mix(tg, mg, 0.16) * 0.54, dk),
        mix(tb * 0.46, mix(tb, mb, 0.16) * 0.54, dk),
      );
      pal[8].set(
        mix(tr * 0.86 + mr * 0.16, tr * 0.80 + mr * 0.19, dk),
        mix(tg * 0.86 + mg * 0.16, tg * 0.80 + mg * 0.19, dk),
        mix(tb * 0.86 + mb * 0.16, tb * 0.80 + mb * 0.19, dk),
      );
      const lMul = mix(0.18, 0.10, dk);
      pal[9].set(tr * lMul, tg * lMul, tb * lMul);
      pal[12].set(mix(0.86, pal[0].x * 0.60, dk), mix(0.80, pal[0].y * 0.60, dk), mix(0.97, pal[0].z * 0.60, dk));
      pal[13].set(mix(0.99, pal[3].x * 0.80, dk), mix(0.97, pal[3].y * 0.80, dk), mix(1.00, pal[3].z * 0.80, dk));
      pal[14].set(mix(1.00, 0.98, dk), mix(0.96, 0.95, dk), mix(1.06, 1.04, dk));
      pal[15].set(0.0, 0.0, 0.0);
    } else {
      // True-to-swatch body colour (calibrated through inverse ACES) + tint-derived studio env
      // (zero lavender cast!) + contrast carried in a deeper/brighter same-hue outer rim.
      const sr0 = linToSrgb(cTint.r), sg0 = linToSrgb(cTint.g), sb0 = linToSrgb(cTint.b);
      const maxS = Math.max(sr0, sg0, sb0), minS = Math.min(sr0, sg0, sb0);
      const satS = maxS > 1e-4 ? (maxS - minS) / maxS : 0;

      // Cap extreme near-white slightly so glass inner gradient & specular highlights read on both themes
      const maxCap = isDarkMode ? 0.895 : 0.920;
      const capS = maxS > maxCap ? maxCap / maxS : 1.0;
      const sr = sr0 * capS, sg = sg0 * capS, sb = sb0 * capS;

      const [cr, cg, cb] = srgbVecToPreAces(sr, sg, sb, 0.95);

      // Derive hue-faithful luminous milk swirl & lower-belly glow in sRGB (mixing toward neutral white preserves hue)
      let msr, msg, msb;
      if (hasExplicitMilk) {
        msr = linToSrgb(cMilk.r); msg = linToSrgb(cMilk.g); msb = linToSrgb(cMilk.b);
      } else {
        const lift = satS < 0.14 ? (maxS < 0.25 ? 0.26 : 0.44) : 0.50;
        msr = clamp(mix(sr, 0.98, lift), 0.10, 0.97);
        msg = clamp(mix(sg, 0.98, lift), 0.10, 0.97);
        msb = clamp(mix(sb, 0.98, lift), 0.10, 0.97);
      }
      const [mr, mg, mb] = srgbVecToPreAces(msr, msg, msb, 0.96);

      // Luminous lower-body caustic glow (paler, glowing same-hue glass like Lavender's belly)
      const glowLift = satS < 0.14 ? (maxS < 0.25 ? 0.30 : 0.56) : 0.56;
      const gsr = clamp(mix(sr, 0.98, glowLift), 0.14, 0.96);
      const gsg = clamp(mix(sg, 0.98, glowLift), 0.14, 0.96);
      const gsb = clamp(mix(sb, 0.98, glowLift), 0.14, 0.96);
      const [gr, gg, gb] = srgbVecToPreAces(gsr, gsg, gsb, 0.98);

      // Hue-preserving Beer-Lambert absorption (gives real optical glass depth!)
      const sMax = Math.max(sr, sg, sb, 0.02);
      const abR = satS < 0.12 ? 0.28 : (1.0 - sr / sMax) * 0.85 + 0.20;
      const abG = satS < 0.12 ? 0.28 : (1.0 - sg / sMax) * 0.85 + 0.20;
      const abB = satS < 0.12 ? 0.28 : (1.0 - sb / sMax) * 0.85 + 0.20;

      // Base body & refracted interior balanced so mid-body renders right on the picked swatch
      // while thicker/upper areas deepen optically and thinner/lower areas glow softly.
      pal[0].set(cr * 1.02, cg * 1.02, cb * 1.02);
      pal[1].set(
        mix(cr, mr, 0.24) * (1.0 + abR * 0.72) * 1.02,
        mix(cg, mg, 0.24) * (1.0 + abG * 0.72) * 1.02,
        mix(cb, mb, 0.24) * (1.0 + abB * 0.72) * 1.02,
      );
      pal[2].set(abR, abG, abB);
      pal[3].set(mr * 1.06, mg * 1.06, mb * 1.06);
      pal[4].set(mix(cr, mr, 0.42), mix(cg, mg, 0.42), mix(cb, mb, 0.42));
      // Creamy base for Milky & Pearl finishes: keeps picked hue vivid rather than chalky
      const creamyMix = pearlAmount > 0.5 ? 0.16 : 0.24;
      pal[5].set(
        mix(cr, mr, creamyMix) * 1.12,
        mix(cg, mg, creamyMix) * 1.12,
        mix(cb, mb, creamyMix) * 1.12,
      );
      pal[6].set(gr * 1.04, gg * 1.04, gb * 1.04);

      // Outer edge contrast rim (thin deeper same-hue on light, thin bright glass edge on dark)
      const [er, eg, eb] = computeOuterRimPreAces(sr0, sg0, sb0, isDarkMode);
      pal[7].set(er, eg, eb);

      // Soft neutral-tinted AO & mouth/lash (no purple cast)
      pal[8].set(
        clamp(0.76 + (sr - 0.5) * 0.14, 0.62, 0.88),
        clamp(0.76 + (sg - 0.5) * 0.14, 0.62, 0.88),
        clamp(0.76 + (sb - 0.5) * 0.14, 0.62, 0.88),
      );
      const lMul = mix(0.16, 0.10, dk);
      pal[9].set(cTint.r * lMul, cTint.g * lMul, cTint.b * lMul);

      // Tint-derived studio environment sky & pure neutral specular highlights (ZERO purple!)
      if (!isDarkMode) {
        const envT = satS < 0.14 ? 0.0 : 0.22;
        const elR = invAces(mix(0.88, msr, envT)), elG = invAces(mix(0.88, msg, envT)), elB = invAces(mix(0.89, msb, envT));
        pal[12].set(elR, elG, elB);
        pal[13].set(1.05, 1.05, 1.05);
        pal[14].set(1.00, 1.00, 1.00);
      } else {
        pal[12].set(cr * 0.52, cg * 0.52, cb * 0.52);
        pal[13].set(mr * 0.78, mg * 0.78, mb * 0.78);
        pal[14].set(0.98, 0.98, 0.99);
      }
      pal[15].set(1.0, isDarkMode ? 0.96 : 0.98, pearlAmount);
    }

    const iMid = mix(0.54, 0.84, dk);
    pal[10].set(ir * iMid, ig * iMid, ib * iMid);
    const iBr = mix(0.84, 1.22, dk);
    pal[11].set(
      mix(ir * 1.48, 1, 0.24) * iBr,
      mix(ig * 1.48, 1, 0.24) * iBr,
      mix(ib * 1.48, 1, 0.24) * iBr,
    );

    // Ground shadow & caustic pool follow the active tint (exact default constants on default lavender)
    if (isDefTint) {
      ground.mat.uniforms.uShadowCol.value.set(
        mix(0.28, 0.05, dk),
        mix(0.20, 0.03, dk),
        mix(0.48, 0.12, dk),
      );
      ground.mat.uniforms.uCausticCol.value.set(
        mix(0.76, 0.64, dk),
        mix(0.62, 0.46, dk),
        mix(1.00, 0.98, dk),
      );
    } else {
      const sr = linToSrgb(cTint.r), sg = linToSrgb(cTint.g), sb = linToSrgb(cTint.b);
      const smr = clamp(mix(sr, 0.96, 0.35), 0.1, 0.98);
      const smg = clamp(mix(sg, 0.96, 0.35), 0.1, 0.98);
      const smb = clamp(mix(sb, 0.96, 0.35), 0.1, 0.98);
      ground.mat.uniforms.uShadowCol.value.set(
        mix(clamp(sr * 0.56, 0.06, 0.48), clamp(sr * 0.14, 0.02, 0.16), dk),
        mix(clamp(sg * 0.54, 0.06, 0.46), clamp(sg * 0.12, 0.02, 0.15), dk),
        mix(clamp(sb * 0.56, 0.06, 0.48), clamp(sb * 0.14, 0.02, 0.16), dk),
      );
      ground.mat.uniforms.uCausticCol.value.set(
        mix(clamp(mix(sr, smr, 0.45) * 1.08, 0.22, 1.0), clamp(mix(sr, smr, 0.32) * 1.02, 0.18, 0.98), dk),
        mix(clamp(mix(sg, smg, 0.45) * 1.08, 0.22, 1.0), clamp(mix(sg, smg, 0.32) * 1.02, 0.18, 0.98), dk),
        mix(clamp(mix(sb, smb, 0.45) * 1.08, 0.22, 1.0), clamp(mix(sb, smb, 0.32) * 1.02, 0.18, 0.98), dk),
      );
    }
  }
  syncPaletteUniforms();

  const sharedPlaceholderGeo = makePlaceholderGeo(THREE);
  const bodyMesh = new THREE.Mesh(sharedPlaceholderGeo, charMat);
  bodyMesh.name = 'drop_body';
  const eyesMesh = new THREE.Mesh(sharedPlaceholderGeo, charMat);
  eyesMesh.name = 'drop_eyes';
  const tipMesh = new THREE.Mesh(sharedPlaceholderGeo, charMat);
  tipMesh.name = 'drop_tip';

  function attachPartGeo(targetMesh, part) {
    const oldGeo = targetMesh.geometry;
    targetMesh.geometry = makePartGeometry(THREE, part);
    if (oldGeo && oldGeo !== sharedPlaceholderGeo) oldGeo.dispose();
  }

  if (parsed.decoded) {
    const bp = parsed.decoded.parts.find((p) => p.matId === 0);
    const ep = parsed.decoded.parts.find((p) => p.matId === 1);
    const tp = parsed.decoded.parts.find((p) => p.matId === 2);
    if (!bp || !ep || !tp) throw new Error('Drop baked mesh is missing required parts (body, eyes, tip)');
    attachPartGeo(bodyMesh, bp);
    attachPartGeo(eyesMesh, ep);
    attachPartGeo(tipMesh, tp);
    sharedPlaceholderGeo.dispose();
    meshesBuilt = true;
  }

  const anchorHat = new THREE.Object3D();
  anchorHat.name = 'anchor_hat';
  anchorHat.position.set(...meta.anchorHat);

  const anchorGlasses = new THREE.Object3D();
  anchorGlasses.name = 'anchor_glasses';
  anchorGlasses.position.set(...meta.anchorGlasses);

  const anchorScarf = new THREE.Object3D();
  anchorScarf.name = 'anchor_scarf';
  anchorScarf.position.set(...meta.anchorScarf);

  const anchors = { hat: anchorHat, glasses: anchorGlasses, scarf: anchorScarf };
  bodyRig.add(bodyMesh, eyesMesh, tipMesh, anchorHat, anchorGlasses, anchorScarf);

  root.add(ground.mesh, bodyRig);

  let currentState = 'idle';
  let stateTime = 0;
  let targetLevel = 0;
  let smoothedLevel = 0;
  let swirlPhase = 0;
  let curRig = evalTargetRig('idle', 0, 0);
  let fromRig = { ...curRig };
  let blendElapsed = TRANSITION_SECONDS;

  function applyRig(rig, phase) {
    const sy = 1.0 + rig.squash;
    const sxz = 1.0 / Math.sqrt(Math.max(sy, 0.5));
    bodyRig.position.set(0, rig.hopY, 0);
    bodyRig.scale.set(sxz, sy, sxz);
    bodyRig.rotation.set(rig.tiltX, rig.turnY, rig.tiltZ, 'YXZ');

    const hopShrink = 1.0 - clamp(rig.hopY * 1.4, 0, 0.35);
    ground.mesh.scale.set(hopShrink, 1.0, hopShrink);

    const u = charMat.uniforms;
    u.uLookA.value.w = rig.glowBoost;
    u.uSwirlCS.value.set(Math.cos(phase), Math.sin(phase), Math.cos(phase * 0.72), Math.sin(phase * 0.72));
    u.uArmPose.value.set(rig.armL, rig.armR, rig.armFwdL, rig.armFwdR);
    u.uTipPose.value.set(rig.tipCurl, rig.tipSwayX, rig.tipSwayZ);
    u.uEyePose.value.set(clamp(rig.blink, 0, 1), clamp(rig.eyeSmile, 0, 1), clamp(rig.eyeWide, 0, 1), clamp(rig.eyeSympathy, 0, 1));
    u.uFacePose.value.set(rig.gazeX, rig.gazeY, clamp(rig.mouthOpen, 0, 1), clamp(rig.mouthSmile, -1, 1));
    u.uMouthMeta.value.y = rig.mouthWidth;
    u.uMouthMeta.value.z = clamp(rig.mouthWobble, 0, 1);
    ground.mat.uniforms.uPulse.value = rig.glowBoost;
    if (currentParts && typeof currentParts.setArmPose === 'function') {
      currentParts.setArmPose(rig.armL, rig.armR, rig.armFwdL, rig.armFwdR);
    }
  }

  function syncTipVisibility() {
    tipMesh.visible = Boolean(curLook.tip) && !(currentParts && currentParts.hidesTip);
  }

  function setDark(isDark) {
    isDarkMode = Boolean(isDark);
    const v = isDarkMode ? 1.0 : 0.0;
    charMat.uniforms.uLookA.value.x = v;
    ground.mat.uniforms.uDark.value = v;
    syncPaletteUniforms();
    if (currentParts && typeof currentParts.setDark === 'function') {
      currentParts.setDark(isDarkMode);
    }
  }

  function setParts(parts, { disposePrevious = true } = {}) {
    if (parts === currentParts) {
      syncTipVisibility();
      return;
    }
    if (currentParts) {
      if (currentParts.mesh) bodyRig.remove(currentParts.mesh);
      if (disposePrevious && typeof currentParts.dispose === 'function') currentParts.dispose();
      currentParts = null;
    }
    if (parts && typeof parts === 'object' && parts.mesh) {
      currentParts = parts;
      bodyRig.add(parts.mesh);
      if (typeof parts.setDark === 'function') parts.setDark(isDarkMode);
      if (typeof parts.setArmPose === 'function') {
        parts.setArmPose(curRig.armL, curRig.armR, curRig.armFwdL, curRig.armFwdR);
      }
    }
    syncTipVisibility();
  }

  function setLook(patch = {}) {
    if (!patch || typeof patch !== 'object') return;
    let colorDirty = false;
    if (patch.tint !== undefined) {
      curLook.tint = patch.tint;
      cTint.copy(parseColor(THREE, patch.tint, DEFAULT_LOOK.tint));
      if (patch.milk === undefined) hasExplicitMilk = false;
      colorDirty = true;
    }
    if (patch.milk !== undefined) {
      if (patch.milk === null) {
        hasExplicitMilk = false;
      } else {
        const parsedM = parseColor(THREE, patch.milk, DEFAULT_LOOK.milk);
        // Spreading `{ ...DEFAULT_LOOK, tint: newTint }` carries DEFAULT_LOOK.milk ('#ebd4ff');
        // do not let default lavender milk override tint-derived milk for non-default tints!
        if (!colorsClose(cTint, defaultTintCol) && colorsClose(parsedM, defaultMilkCol)) {
          hasExplicitMilk = false;
        } else {
          curLook.milk = patch.milk;
          cMilk.copy(parsedM);
          hasExplicitMilk = true;
        }
      }
      colorDirty = true;
    }
    if (patch.iris !== undefined) {
      curLook.iris = patch.iris;
      cIris.copy(parseColor(THREE, patch.iris, DEFAULT_LOOK.iris));
      colorDirty = true;
    }
    if (patch.finish !== undefined) {
      const fs = parseFinishSpec(patch.finish);
      if (fs) {
        curLook.finish = fs.finish;
        pearlAmount = fs.pearl;
        charMat.uniforms.uLookA.value.y = curLook.finish;
        charMat.uniforms.uMouthMeta.value.w = pearlAmount;
        colorDirty = true;
      }
    }
    if (colorDirty) syncPaletteUniforms();
    const eyeVal = patch.eyes !== undefined ? patch.eyes : patch.eyeShape;
    if (eyeVal !== undefined) {
      curLook.eyeShape = eyeVal === 'almond' ? 'almond' : 'round';
      charMat.uniforms.uLookA.value.z = curLook.eyeShape === 'almond' ? 1.0 : 0.0;
    }
    if (patch.tip !== undefined) {
      curLook.tip = Boolean(patch.tip);
      syncTipVisibility();
    }
  }

  function setState(name = 'idle') {
    const next = VALID_STATES.includes(name) ? name : 'idle';
    if (next === currentState) return;
    fromRig = { ...curRig };
    currentState = next;
    stateTime = 0;
    blendElapsed = 0;
  }

  function setLevel(level = 0) {
    targetLevel = clamp(Number.isFinite(level) ? level : 0, 0, 1);
  }

  function pose(name = 'idle', t = 0, level = 0) {
    const valid = VALID_STATES.includes(name) ? name : 'idle';
    const time = Number.isFinite(t) ? t : 0;
    const lv = clamp(Number.isFinite(level) ? level : 0, 0, 1);
    currentState = valid;
    stateTime = time;
    targetLevel = lv;
    smoothedLevel = lv;
    blendElapsed = TRANSITION_SECONDS;
    const rig = evalTargetRig(valid, time, lv);
    curRig = { ...rig };
    fromRig = { ...rig };
    swirlPhase = time * rig.swirlSpeed;
    applyRig(curRig, swirlPhase);
  }

  function update(dt = 0) {
    const step = Number.isFinite(dt) ? clamp(dt, 0, 0.1) : 0;
    stateTime += step;
    const lvlRate = targetLevel > smoothedLevel ? 28.0 : 14.0;
    smoothedLevel = mix(smoothedLevel, targetLevel, 1.0 - Math.exp(-lvlRate * step));

    const target = evalTargetRig(currentState, stateTime, smoothedLevel);
    if (blendElapsed < TRANSITION_SECONDS) {
      blendElapsed = Math.min(blendElapsed + step, TRANSITION_SECONDS);
      const u = blendElapsed / TRANSITION_SECONDS;
      const ease = u * u * (3.0 - 2.0 * u);
      const blended = {};
      for (let i = 0; i < RIG_KEYS.length; i++) {
        const k = RIG_KEYS[i];
        blended[k] = mix(fromRig[k], target[k], ease);
      }
      curRig = blended;
    } else {
      curRig = target;
    }
    swirlPhase += step * curRig.swirlSpeed;
    applyRig(curRig, swirlPhase);
  }

  /**
   * Overlap background shader compilation (`compileAsync`) with frame-sliced
   * mesh decoding and tiny procedural textures so cold compile stays under
   * 500 ms and no main-thread slice exceeds 50 ms even at 4x CPU throttling.
   */
  async function warm(renderer, camera) {
    if (disposed) return;

    let pGround = null;
    let pBody = null;
    const canAsyncCompile = Boolean(renderer && camera && typeof renderer.compileAsync === 'function');
    if (canAsyncCompile) {
      const gWrap = await runInFrame(() => (disposed ? null : { p: renderer.compileAsync(ground.mesh, camera) }));
      if (disposed) return;
      pGround = gWrap && gWrap.p;
      const bWrap = await runInFrame(() => (disposed ? null : { p: renderer.compileAsync(bodyRig, camera) }));
      if (disposed) return;
      pBody = bWrap && bWrap.p;
    }

    if (!meshesBuilt && parsed.u8 && parsed.partHeaders) {
      const { u8, partHeaders } = parsed;
      const bh = partHeaders.find((h) => h.matId === 0);
      const eh = partHeaders.find((h) => h.matId === 1);
      const th = partHeaders.find((h) => h.matId === 2);
      if (!bh || !eh || !th) throw new Error('Drop baked mesh is missing required parts (body, eyes, tip)');

      const bOut = allocPartBuffers(bh);
      const midV = bh.vCount >>> 1;
      await runInFrame(() => {
        if (disposed) return;
        decodePartVertexRange(u8, bh, bOut, 0, midV);
      });
      if (disposed) return;

      await runInFrame(() => {
        if (disposed) return;
        decodePartVertexRange(u8, bh, bOut, midV, bh.vCount);
        bOut.indices = decodeIndicesDeltaVarint(u8, bh.idxOff, bh.idxByteLen, bh.iCount, bh.vCount);
        attachPartGeo(bodyMesh, bOut);
      });
      if (disposed) return;

      await runInFrame(() => {
        if (disposed) return;
        const tOut = allocPartBuffers(th);
        decodePartVertexRange(u8, th, tOut, 0, th.vCount);
        tOut.indices = decodeIndicesDeltaVarint(u8, th.idxOff, th.idxByteLen, th.iCount, th.vCount);
        attachPartGeo(tipMesh, tOut);

        const eOut = allocPartBuffers(eh);
        decodePartVertexRange(u8, eh, eOut, 0, eh.vCount);
        eOut.indices = decodeIndicesDeltaVarint(u8, eh.idxOff, eh.idxByteLen, eh.iCount, eh.vCount);
        attachPartGeo(eyesMesh, eOut);
        sharedPlaceholderGeo.dispose();
        meshesBuilt = true;
      });
      if (disposed) return;
    }

    if (!texturesBuilt) {
      await runInFrame(() => {
        if (disposed) return;
        noiseTex = buildSwirlNoiseTexture(THREE);
        charMat.uniforms.uNoiseTex.value = noiseTex;
        if (renderer && typeof renderer.initTexture === 'function') renderer.initTexture(noiseTex);
      });
      if (disposed) return;

      await runInFrame(() => {
        if (disposed) return;
        eyeTex = buildEyeLookupTexture(THREE);
        charMat.uniforms.uEyeTex.value = eyeTex;
        placeholderTex.dispose();
        if (renderer && typeof renderer.initTexture === 'function') renderer.initTexture(eyeTex);
        texturesBuilt = true;
      });
      if (disposed) return;
    }

    if (canAsyncCompile) {
      await Promise.all([pGround, pBody]);
    } else if (renderer && camera && typeof renderer.compile === 'function') {
      await runInFrame(() => { if (!disposed) renderer.compile(ground.mesh, camera); });
      if (disposed) return;
      await runInFrame(() => { if (!disposed) renderer.compile(bodyRig, camera); });
    }
  }

  function snapshotState() {
    return {
      currentState,
      stateTime,
      targetLevel,
      smoothedLevel,
      swirlPhase,
      curRig: { ...curRig },
      fromRig: { ...fromRig },
      blendElapsed,
      isDarkMode,
      groundVisible: ground.mesh.visible,
    };
  }

  function restoreState(snap) {
    if (!snap || disposed) return;
    currentState = snap.currentState;
    stateTime = snap.stateTime;
    targetLevel = snap.targetLevel;
    smoothedLevel = snap.smoothedLevel;
    swirlPhase = snap.swirlPhase;
    curRig = { ...snap.curRig };
    fromRig = { ...snap.fromRig };
    blendElapsed = snap.blendElapsed;
    ground.mesh.visible = snap.groundVisible;
    if (snap.isDarkMode !== isDarkMode) setDark(snap.isDarkMode);
    applyRig(curRig, swirlPhase);
  }

  function dispose() {
    disposed = true;
    setParts(null);
    disposeCharacter(root);
    if (!meshesBuilt) sharedPlaceholderGeo.dispose();
    if (!texturesBuilt) placeholderTex.dispose();
  }

  setLook(look);
  pose('idle', 0, 0);

  return { root, anchors, meta, setDark, setLook, setParts, getParts: () => currentParts, setState, setLevel, pose, update, warm, snapshotState, restoreState, dispose };
}
