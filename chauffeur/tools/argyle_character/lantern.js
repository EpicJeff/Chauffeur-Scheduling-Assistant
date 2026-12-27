/**
 * Argyle Character Direction 3: "Lantern" — a little floating light.
 *
 * A round translucent lavender-amethyst glass body hovering above a soft
 * warm-lavender contact glow, a distinct warm amber-gold core inside lighting
 * the glass from within, two graceful rounded fin-arms and a curled tail wisp
 * instead of legs, one bobbing warm-gold antenna light, and crisp luminous
 * eyes + smile drawn purely by light on a sleek smoked-amethyst face area.
 *
 * Contract:
 *   export function build(THREE, { dark }) -> { root, setDark, pose, update, dispose }
 */
import {
  buildGroundContact,
  buildSdfMesh,
  clamp,
  computePoseParams,
  disposeCharacter,
  GLSL_STUDIO_COMMON,
  mix,
  normalizeGeometriesToGround,
  sdBezierTube,
  sdEllipsoid,
  smax,
  smin,
} from './common.js';

const IDLE_TILT = -0.05;

function lanternBodySdf(x, y, z) {
  const ct = Math.cos(IDLE_TILT), st = Math.sin(IDLE_TILT);
  const cy = y - 0.50;
  const tx = x * ct - cy * st;
  const ty = x * st + cy * ct + 0.50;

  // Hovering plump lantern-orb glass body
  let body = sdEllipsoid(tx, ty, z, 0.0, 0.50, 0.0, 0.305, 0.285, 0.295);

  // Subtle curved recess for the smoked-glass face area
  const visorCut = sdEllipsoid(tx, ty, z, 0.0, 0.515, 0.278, 0.194, 0.138, 0.048);
  body = smax(body, -visorCut, 0.028);

  // Smooth rounded teardrop tail wisp underneath (no legs!)
  const tail = sdBezierTube(
    tx, ty, z,
    [0.0, 0.26, -0.015],
    [0.024, 0.165, -0.045],
    [0.106, 0.148, -0.012],
    0.098, 0.052, 0.038,
    10,
  );
  body = smin(body, tail, 0.090);

  // Two balanced, buoyant rounded angel-fins
  const finL = sdBezierTube(
    tx, ty, z,
    [-0.255, 0.505, 0.015],
    [-0.375, 0.548, 0.005],
    [-0.430, 0.488, -0.035],
    0.072, 0.050, 0.036,
    8,
  );
  const finR = sdBezierTube(
    tx, ty, z,
    [0.255, 0.468, 0.010],
    [0.370, 0.432, -0.015],
    [0.422, 0.378, -0.055],
    0.070, 0.048, 0.034,
    8,
  );
  body = smin(body, finL, 0.078);
  body = smin(body, finR, 0.078);

  // Slender curved antenna stem arcing up and forward-right
  const stem = sdBezierTube(
    tx, ty, z,
    [0.0, 0.74, -0.015],
    [0.020, 0.905, 0.022],
    [0.095, 0.945, 0.092],
    0.036, 0.019, 0.016,
    8,
  );
  body = smin(body, stem, 0.048);

  return body;
}

function buildFaceVisorGeo(THREE, {
  tilt = IDLE_TILT,
  segU = 64,
  segV = 22,
}) {
  const cols = segU + 1;
  const rows = segV + 1;
  const vCount = cols * rows;
  const pos = new Float32Array(vCount * 3);
  const norm = new Float32Array(vCount * 3);
  const uv = new Float32Array(vCount * 2);
  const extra = new Float32Array(vCount * 4);
  const aux = new Float32Array(vCount * 4);

  const ct = Math.cos(tilt), st = Math.sin(tilt);
  const rx = 0.212, ry = 0.148;

  let vi = 0;
  for (let j = 0; j <= segV; j++) {
    const v = j / segV;
    const rFrac = v;
    for (let i = 0; i <= segU; i++) {
      const u = i / segU;
      const phi = u * Math.PI * 2;
      const cp = Math.cos(phi), sp = Math.sin(phi);
      const sx = Math.sign(cp) * Math.pow(Math.abs(cp), 0.85);
      const sy = Math.sign(sp) * Math.pow(Math.abs(sp), 0.87);

      const ux = sx * rFrac;
      const uy = sy * rFrac;
      const lx = ux * rx;
      const ly = uy * ry;

      const nxS = lx / 0.302;
      const nyS = (ly + 0.015) / 0.282;
      const inside = Math.max(1.0 - nxS * nxS - nyS * nyS, 0.06);
      const tuck = Math.pow(rFrac, 4.0) * 0.014;
      const lz = Math.sqrt(inside) * 0.296 - tuck;

      let gx = lx / (0.302 * 0.302);
      let gy = (ly + 0.015) / (0.282 * 0.282);
      let gz = lz / (0.296 * 0.296);
      const gl = Math.hypot(gx, gy, gz) || 1;
      gx /= gl; gy /= gl; gz /= gl;

      const yRel = ly + 0.015;
      const wx = lx * ct + yRel * st;
      const wy = -lx * st + yRel * ct + 0.50;
      const wz = lz;

      pos[vi * 3] = wx;
      pos[vi * 3 + 1] = wy;
      pos[vi * 3 + 2] = wz;
      norm[vi * 3] = gx * ct + gy * st;
      norm[vi * 3 + 1] = -gx * st + gy * ct;
      norm[vi * 3 + 2] = gz;

      uv[vi * 2] = ux;
      uv[vi * 2 + 1] = uy;

      extra[vi * 4] = 1.0;
      extra[vi * 4 + 1] = mix(1.0, 0.72, Math.pow(rFrac, 3.0));
      extra[vi * 4 + 2] = rFrac;
      extra[vi * 4 + 3] = 0.0;

      aux[vi * 4] = rFrac;
      aux[vi * 4 + 1] = 0.0;
      aux[vi * 4 + 2] = 0.0;
      aux[vi * 4 + 3] = 0.0;
      vi++;
    }
  }

  const indices = [];
  for (let j = 0; j < segV; j++) {
    for (let i = 0; i < segU; i++) {
      const a = j * cols + i;
      const b = a + 1;
      const c = (j + 1) * cols + i;
      const d = c + 1;
      indices.push(a, c, b, b, c, d);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setAttribute('aExtra', new THREE.BufferAttribute(extra, 4));
  geo.setAttribute('aAux', new THREE.BufferAttribute(aux, 4));
  geo.setIndex(indices);
  return geo;
}

function buildAntennaBulbGeo(THREE, { tilt = IDLE_TILT, segU = 28, segV = 18 }) {
  const cols = segU + 1;
  const rows = segV + 1;
  const vCount = cols * rows;
  const pos = new Float32Array(vCount * 3);
  const norm = new Float32Array(vCount * 3);
  const uv = new Float32Array(vCount * 2);
  const extra = new Float32Array(vCount * 4);
  const aux = new Float32Array(vCount * 4);

  const ct = Math.cos(tilt), st = Math.sin(tilt);
  const bx = 0.105, by = 0.922, bz = 0.114;
  const rx = 0.056, ry = 0.064, rz = 0.056;

  let vi = 0;
  for (let j = 0; j <= segV; j++) {
    const v = j / segV;
    const theta = v * Math.PI;
    const stT = Math.sin(theta), ctT = Math.cos(theta);
    const pinch = mix(0.76, 1.06, v);
    for (let i = 0; i <= segU; i++) {
      const u = i / segU;
      const phi = u * Math.PI * 2;
      const lx = stT * Math.cos(phi) * rx * pinch;
      const ly = ctT * ry;
      const lz = stT * Math.sin(phi) * rz * pinch;

      const gx = stT * Math.cos(phi);
      const gy = ctT;
      const gz = stT * Math.sin(phi);

      const px = bx + lx;
      const py = by + ly;
      const pz = bz + lz;

      const cy = py - 0.50;
      pos[vi * 3] = px * ct + cy * st;
      pos[vi * 3 + 1] = -px * st + cy * ct + 0.50;
      pos[vi * 3 + 2] = pz;

      norm[vi * 3] = gx * ct + gy * st;
      norm[vi * 3 + 1] = -gx * st + gy * ct;
      norm[vi * 3 + 2] = gz;

      uv[vi * 2] = u;
      uv[vi * 2 + 1] = v;

      extra[vi * 4] = 3.0;
      extra[vi * 4 + 1] = 1.0;
      extra[vi * 4 + 2] = 0.22;
      extra[vi * 4 + 3] = 0.0;

      aux[vi * 4] = 0; aux[vi * 4 + 1] = 0; aux[vi * 4 + 2] = 0; aux[vi * 4 + 3] = 1.0;
      vi++;
    }
  }

  const indices = [];
  for (let j = 0; j < segV; j++) {
    for (let i = 0; i < segU; i++) {
      const a = j * cols + i;
      const b = a + 1;
      const c = (j + 1) * cols + i;
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setAttribute('aExtra', new THREE.BufferAttribute(extra, 4));
  geo.setAttribute('aAux', new THREE.BufferAttribute(aux, 4));
  geo.setIndex(indices);
  return geo;
}

const LANTERN_VERT = /* glsl */ `
attribute vec4 aExtra; // [matId, ao, thickness, extra]
attribute vec4 aAux;

uniform float uTime;
uniform float uBobY;
uniform float uTiltZ;
uniform float uTiltX;
uniform float uSquash;

varying vec3 vWorldPos;
varying vec3 vLocalPos;
varying vec3 vNormalW;
varying vec2 vUv;
varying vec4 vExtra;
varying vec4 vAux;

void main() {
  vec3 pos = position;
  vec3 nrm = normal;

  float antennaW = smoothstep(0.76, 0.94, pos.y);
  if (antennaW > 0.001) {
    float sway = sin(uTime * 2.6 + 0.6) * 0.016 * antennaW;
    pos.x += sway;
    pos.y += cos(uTime * 2.6) * 0.008 * antennaW;
  }

  vec3 pivot = vec3(0.0, 0.50, 0.0);
  vec3 q = pos - pivot;
  q.y *= (1.0 + uSquash * 0.7);
  q.x *= (1.0 - uSquash * 0.35);
  q.z *= (1.0 - uSquash * 0.35);

  float cz = cos(uTiltZ), sz = sin(uTiltZ);
  q = vec3(q.x * cz - q.y * sz, q.x * sz + q.y * cz, q.z);
  float cx = cos(uTiltX), sx = sin(uTiltX);
  q = vec3(q.x, q.y * cx - q.z * sx, q.y * sx + q.z * cx);
  pos = q + pivot;
  pos.y += uBobY;

  nrm = vec3(nrm.x * cz - nrm.y * sz, nrm.x * sz + nrm.y * cz, nrm.z);
  nrm = vec3(nrm.x, nrm.y * cx - nrm.z * sx, nrm.y * sx + nrm.z * cx);

  vLocalPos = position;
  vUv = uv;
  vExtra = aExtra;
  vAux = aAux;

  vec4 wp = modelMatrix * vec4(pos, 1.0);
  vWorldPos = wp.xyz;
  mat3 m3 = mat3(modelMatrix[0].xyz, modelMatrix[1].xyz, modelMatrix[2].xyz);
  vNormalW = normalize(m3 * nrm);
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`;

const LANTERN_FRAG = /* glsl */ `
precision highp float;

uniform float uDark;
uniform float uTime;
uniform float uBlink;
uniform float uMouthOpen;
uniform float uSmile;
uniform float uEyeMood;
uniform float uGazeX;
uniform float uGazeY;
uniform float uGlowBoost;

varying vec3 vWorldPos;
varying vec3 vLocalPos;
varying vec3 vNormalW;
varying vec2 vUv;
varying vec4 vExtra;
varying vec4 vAux;

${GLSL_STUDIO_COMMON}

float sdSeg2(vec2 p, vec2 a, vec2 b) {
  vec2 pa = p - a, ba = b - a;
  float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-5), 0.0, 1.0);
  return length(pa - ba * h);
}

float sminG(float a, float b, float k) {
  float h = max(k - abs(a - b), 0.0) / k;
  return min(a, b) - h * h * k * 0.25;
}

float smaxG(float a, float b, float k) {
  return -sminG(-a, -b, k);
}

// Jewel-lavender translucent lantern glass warmed from within by a cozy golden candle core!
vec3 shadeLanternGlass(vec3 N, vec3 V, float ao, float thickness) {
  float ndv = clamp(dot(N, V), 0.0, 1.0);
  float edge = 1.0 - ndv;

  vec3 Rrefl = reflect(-V, N);
  vec3 Rrefr = refract(-V, N, 1.0 / 1.46);
  if (dot(Rrefr, Rrefr) < 1e-4) Rrefr = -V;

  // Warm lantern heart suspended slightly below the visor so it lights the lower crystal bowl!
  vec3 coreCenter = vec3(0.0, 0.42, -0.01);
  vec3 oc = vLocalPos - coreCenter;
  float proj = max(-dot(oc, Rrefr), 0.0);
  vec3 closest = oc + Rrefr * proj;
  float dCore = length(closest);

  float corePulse = 1.0 + 0.06 * sin(uTime * 2.2) + 0.30 * uGlowBoost;
  float innerHeart = exp(-dCore * dCore * 46.0) * corePulse;
  float innerAura = exp(-dCore * dCore * 13.0) * corePulse;

  vec3 envRefr = sampleStudioEnv(Rrefr, uDark, 0.16);
  vec3 envRefl = sampleStudioEnv(Rrefl, uDark, 0.055);

  float optDepth = (0.60 + 0.95 * thickness) * (0.76 + 1.55 * pow(edge, 1.55));
  vec3 absorbL = vec3(0.62, 1.18, 0.18);
  vec3 absorbD = vec3(0.78, 1.46, 0.22);
  vec3 beer = exp(-mix(absorbL, absorbD, uDark) * optDepth);

  vec3 shellL = vec3(0.45, 0.30, 0.78);
  vec3 shellD = vec3(0.32, 0.19, 0.68);
  vec3 shellCol = mix(shellL, shellD, uDark);

  vec3 glass = envRefr * beer * mix(vec3(0.84, 0.72, 1.04), vec3(0.72, 0.58, 1.10), uDark);
  glass = mix(glass, shellCol * (0.72 + 0.36 * ao), mix(0.58, 0.62, uDark));

  vec3 edgeAmethyst = mix(vec3(0.20, 0.10, 0.44), vec3(0.11, 0.05, 0.32), uDark);
  glass = mix(glass, edgeAmethyst, smoothstep(0.42, 0.86, edge) * mix(0.62, 0.56, uDark));

  // Cozy golden-apricot lantern heart glowing warmly inside the cool lavender glass
  float coreMask = (1.0 - smoothstep(0.58, 0.92, edge)) * smoothstep(0.74, 0.22, vLocalPos.y);
  vec3 warmGlow = mix(vec3(1.18, 0.66, 0.36), vec3(1.28, 0.64, 0.30), uDark);
  vec3 warmHeart = mix(vec3(1.62, 1.10, 0.48), vec3(1.78, 1.12, 0.40), uDark);

  glass += warmGlow * innerAura * mix(0.36, 0.50, uDark) * coreMask;
  glass += warmHeart * innerHeart * mix(0.62, 0.84, uDark) * coreMask;

  // Warm candle-lit underside on the lower bowl & curled tail wisp
  float thin = exp(-thickness * 2.1);
  float lowerWarm = smoothstep(0.38, 0.14, vLocalPos.y) * (0.35 + 0.65 * thin);
  glass += mix(vec3(1.08, 0.70, 0.42), vec3(1.16, 0.64, 0.32), uDark) * lowerWarm * mix(0.26, 0.38, uDark);

  glass *= mix(vec3(0.56, 0.44, 0.80), vec3(1.0), ao);

  float fres = 0.055 + 0.945 * pow(edge, 4.0);
  vec3 col = mix(glass, envRefl, fres * mix(0.54, 0.72, uDark));

  float win1 = studioSoftbox(Rrefl, vec3(-0.48, 0.56, 0.66), vec2(0.36, 0.18), 0.036);
  float win2 = studioSoftbox(Rrefl, vec3(0.74, 0.32, 0.52), vec2(0.09, 0.32), 0.036);
  col += vec3(1.04, 1.00, 1.08) * (win1 * 0.86 + win2 * 0.50) * mix(0.50, 0.62, uDark) * (0.45 + 0.68 * fres);

  col += mix(vec3(0.92, 0.84, 1.00), vec3(0.84, 0.72, 1.00), uDark) * smoothstep(0.78, 0.96, edge) * mix(0.30, 0.50, uDark);
  return col;
}

// Expressive holographic light-drawn eyes & smile on the smoked-amethyst face visor
vec3 shadeLanternVisor(vec3 N, vec3 V, vec2 fuv, float rFrac) {
  float ndv = clamp(dot(N, V), 0.0, 1.0);
  float edge = 1.0 - ndv;

  vec3 faceDarkL = vec3(0.072, 0.042, 0.165);
  vec3 faceDarkD = vec3(0.040, 0.024, 0.102);
  vec3 col = mix(faceDarkL, faceDarkD, uDark);

  float behindGlow = exp(-dot(fuv - vec2(0.0, -0.18), fuv - vec2(0.0, -0.18)) * 2.6);
  col += mix(vec3(0.22, 0.10, 0.28), vec3(0.24, 0.10, 0.26), uDark) * behindGlow * 0.48;

  // Sleek illuminated amethyst crystal bevel blending visor rim into glass shell
  float rimBlend = smoothstep(0.86, 1.0, rFrac);
  float bevelGlow = smoothstep(0.84, 0.94, rFrac) * (1.0 - smoothstep(0.95, 1.0, rFrac));
  vec3 rimGlass = mix(vec3(0.32, 0.20, 0.58), vec3(0.24, 0.14, 0.50), uDark);
  col = mix(col, rimGlass, rimBlend * 0.82);
  col += mix(vec3(0.72, 0.56, 0.98), vec3(0.68, 0.52, 0.98), uDark) * bevelGlow * 0.24;

  float eyeCoreMask = 0.0;
  float eyeGradVal = 0.0;
  float eyeEdgeDepth = 0.0;
  float eyeHaloMask = 0.0;
  float eyeSparkle = 0.0;

  for (int i = 0; i < 2; i++) {
    float side = i == 0 ? -1.0 : 1.0;
    vec2 center = vec2(side * 0.365, 0.075);
    vec2 q = fuv - center;
    q.x += side * 0.028 - uGazeX * 0.12;
    q.y -= uGazeY * 0.10;

    float rot = -side * 0.06;
    float cr = cos(rot), sr = sin(rot);
    q = vec2(q.x * cr - q.y * sr, q.x * sr + q.y * cr);

    float dEye;
    if (uEyeMood > 3.5 && uEyeMood < 4.5) {
      vec2 a = vec2(-0.17, -0.04), b = vec2(0.0, 0.10), c = vec2(0.17, -0.04);
      dEye = min(sdSeg2(q, a, b), sdSeg2(q, b, c)) - 0.042;
    } else if (uBlink > 0.75) {
      dEye = sdSeg2(q, vec2(-0.16, 0.0), vec2(0.16, 0.0)) - 0.028;
    } else {
      float openY = mix(1.0, 0.18, uBlink);
      vec2 eq = vec2(q.x / 0.192, q.y / (0.285 * openY));
      float dMain = (length(eq) - 1.0) * 0.20;
      float cheekCut = -(eq.y + 0.58 + 0.22 * eq.x * eq.x) * 0.18;
      dEye = smaxG(dMain, cheekCut, 0.048);
    }

    float core = 1.0 - smoothstep(-0.011, 0.011, dEye);
    float halo = exp(-max(dEye, 0.0) * 14.0);
    // Soft inner-edge jewel depth (brightest inside, softly tinted lilac-gold near edge)
    float innerDepth = smoothstep(-0.005, -0.075, dEye);

    float gY = clamp((q.y + 0.14) / 0.36, 0.0, 1.0);
    if (core > eyeCoreMask) {
      eyeCoreMask = core;
      eyeGradVal = gY;
      eyeEdgeDepth = innerDepth;
    }
    eyeHaloMask = max(eyeHaloMask, halo);

    // Distinct crisp upper-left + tiny lower-right luminous sparkle inside BOTH light eyes!
    if (uBlink < 0.5 && !(uEyeMood > 3.5 && uEyeMood < 4.5)) {
      float sp1 = 1.0 - smoothstep(0.024, 0.062, length(q - vec2(-0.062, 0.102)));
      float sp2 = 1.0 - smoothstep(0.012, 0.034, length(q - vec2(0.056, -0.032)));
      eyeSparkle = max(eyeSparkle, (sp1 * 1.0 + sp2 * 0.65) * core);
    }
  }

  // Tiny warm light-drawn smile arc below the eyes
  vec2 mq = fuv - vec2(0.0, -0.355);
  float dMouth;
  if (uMouthOpen > 0.06) {
    vec2 oq = vec2(mq.x / (0.12 + 0.04 * uMouthOpen), mq.y / (0.045 + 0.11 * uMouthOpen));
    dMouth = (length(oq) - 1.0) * 0.09;
  } else {
    float arcY = 0.058 * (mq.x * mq.x / 0.026 - 0.55);
    float mx = clamp(mq.x, -0.13, 0.13);
    dMouth = length(vec2(mq.x - mx, mq.y - arcY)) - 0.022;
  }
  float mouthCore = 1.0 - smoothstep(-0.008, 0.012, dMouth);
  float mouthHalo = exp(-max(dMouth, 0.0) * 19.0);

  // Jewel-depth luminous eyes: warm champagne-lavender body so pure-white catchlights SPARKLE inside!
  vec3 eyeEdge = vec3(1.10, 0.86, 1.48);
  vec3 eyeMid = mix(vec3(1.24, 1.02, 1.56), vec3(1.62, 1.46, 1.38), eyeGradVal);
  vec3 lightCol = mix(eyeEdge, eyeMid, 0.35 + 0.65 * eyeEdgeDepth);
  vec3 lightHalo = mix(vec3(0.86, 0.60, 1.00), vec3(0.94, 0.64, 0.98), uDark);
  vec3 warmSmile = vec3(1.92, 1.52, 1.12);

  float boost = 1.0 + 0.25 * uGlowBoost;
  col += lightHalo * eyeHaloMask * mix(0.42, 0.48, uDark) * boost;
  col = mix(col, lightCol * boost, clamp(eyeCoreMask, 0.0, 1.0));
  col += vec3(1.80, 1.78, 1.85) * eyeSparkle;

  col += lightHalo * mouthHalo * 0.26 * boost;
  col = mix(col, warmSmile, mouthCore * 0.96);

  // Sleek subtle curved lens reflection positioned high on the visor brow (doesn't clutter the eyes!)
  vec3 Rrefl = reflect(-V, N);
  float fres = 0.04 + 0.96 * pow(edge, 3.8);
  float win = studioSoftbox(Rrefl, vec3(-0.42, 0.72, 0.56), vec2(0.36, 0.14), 0.06);
  col += sampleStudioEnv(Rrefl, uDark, 0.12) * fres * 0.22;
  col += vec3(1.00, 0.98, 1.00) * win * mix(0.14, 0.11, uDark) * (1.0 - clamp(eyeCoreMask, 0.0, 1.0) * 0.82);

  return col;
}

// Warm golden-amber candle pearl encased in translucent lavender glass at the antenna tip
vec3 shadeAntennaBulb(vec3 N, vec3 V) {
  float ndv = clamp(dot(N, V), 0.0, 1.0);
  float edge = 1.0 - ndv;
  vec3 heart = mix(vec3(2.35, 1.68, 0.62), vec3(2.45, 1.62, 0.48), uDark);
  vec3 mid = mix(vec3(1.62, 0.82, 0.34), vec3(1.70, 0.76, 0.28), uDark);
  vec3 rim = mix(vec3(0.54, 0.32, 0.88), vec3(0.48, 0.28, 0.90), uDark);

  vec3 col = mix(heart, mid, smoothstep(0.18, 0.68, edge));
  col = mix(col, rim, smoothstep(0.64, 0.94, edge));
  col *= (1.0 + 0.22 * uGlowBoost);

  vec3 Rrefl = reflect(-V, N);
  float win = studioSoftbox(Rrefl, vec3(-0.5, 0.6, 0.62), vec2(0.26, 0.18), 0.045);
  col += vec3(1.4) * win * 0.38;
  return col;
}

void main() {
  vec3 N = normalize(vNormalW);
  vec3 V = normalize(cameraPosition - vWorldPos);
  float matId = vExtra.x;
  float ao = vExtra.y;
  float thickness = vExtra.z;

  vec3 col;
  if (matId < 0.5) {
    col = shadeLanternGlass(N, V, ao, thickness);
  } else if (matId < 1.5) {
    col = shadeLanternVisor(N, V, vUv, vAux.x);
  } else {
    col = shadeAntennaBulb(N, V);
  }

  col = softTonemap(col * mix(1.04, 1.02, uDark));
  gl_FragColor = vec4(col, 1.0);
}
`;

export function build(THREE, { dark = false } = {}) {
  const root = new THREE.Group();
  root.name = 'argyle_lantern';

  const bodyGeo = buildSdfMesh(THREE, {
    sdf: lanternBodySdf,
    bounds: [-0.56, 0.06, -0.38, 0.56, 1.06, 0.38],
    res: [42, 44, 36],
    smoothPasses: 4,
    matId: 0,
    aoScale: 0.9,
  });

  const visorGeo = buildFaceVisorGeo(THREE, { tilt: IDLE_TILT });
  const bulbGeo = buildAntennaBulbGeo(THREE, { tilt: IDLE_TILT });

  normalizeGeometriesToGround([bodyGeo, visorGeo, bulbGeo], 0.865, 0.135);

  const charMat = new THREE.ShaderMaterial({
    uniforms: {
      uDark: { value: dark ? 1.0 : 0.0 },
      uTime: { value: 0.0 },
      uBobY: { value: 0.0 },
      uTiltZ: { value: 0.0 },
      uTiltX: { value: 0.0 },
      uSquash: { value: 0.0 },
      uBlink: { value: 0.0 },
      uMouthOpen: { value: 0.0 },
      uSmile: { value: 0.0 },
      uEyeMood: { value: 0.0 },
      uGazeX: { value: 0.0 },
      uGazeY: { value: 0.0 },
      uGlowBoost: { value: 0.0 },
    },
    vertexShader: LANTERN_VERT,
    fragmentShader: LANTERN_FRAG,
  });

  const bodyMesh = new THREE.Mesh(bodyGeo, charMat);
  bodyMesh.name = 'lantern_body';
  const visorMesh = new THREE.Mesh(visorGeo, charMat);
  visorMesh.name = 'lantern_visor';
  const bulbMesh = new THREE.Mesh(bulbGeo, charMat);
  bulbMesh.name = 'lantern_antenna_bulb';

  const ground = buildGroundContact(THREE, {
    radius: 0.44,
    y: 0.0005,
    mode: 'glow',
    dark,
  });

  root.add(ground.mesh, bodyMesh, visorMesh, bulbMesh);

  let state = { name: 'idle', t: 0, level: 0 };

  function setDark(isDark) {
    const v = isDark ? 1.0 : 0.0;
    charMat.uniforms.uDark.value = v;
    ground.mat.uniforms.uDark.value = v;
  }

  function pose(name = 'idle', t = 0, level = 0) {
    const lv = clamp(Number.isFinite(level) ? level : 0, 0, 1);
    const time = Number.isFinite(t) ? t : 0;
    state = { name, t: time, level: lv };
    const p = computePoseParams(name, time, lv);
    const u = charMat.uniforms;
    u.uTime.value = time;
    u.uBobY.value = p.bobY * 1.65;
    u.uTiltZ.value = p.tiltZ;
    u.uTiltX.value = p.tiltX;
    u.uSquash.value = p.squash;
    u.uBlink.value = p.blink;
    u.uMouthOpen.value = p.mouthOpen;
    u.uSmile.value = p.smile;
    u.uEyeMood.value = p.eyeMood;
    u.uGazeX.value = p.gazeX;
    u.uGazeY.value = p.gazeY;
    u.uGlowBoost.value = p.glowBoost;
    ground.mat.uniforms.uPulse.value = p.glowBoost + Math.sin(time * 2.2) * 0.35;
  }

  function update(dt = 0) {
    const step = Number.isFinite(dt) ? Math.max(0, dt) : 0;
    pose(state.name, state.t + step, state.level);
  }

  function dispose() {
    disposeCharacter(root);
  }

  pose('idle', 0, 0);
  return { root, setDark, pose, update, dispose };
}
