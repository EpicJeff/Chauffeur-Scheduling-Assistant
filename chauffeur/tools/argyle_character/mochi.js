/**
 * Argyle Character Direction 2: "Mochi" — soft and touchable.
 *
 * Wide, low, squashed body whose plush belly settles onto the ground, frosted
 * waxy subsurface finish with warm glow at thin parts and zero hard highlights,
 * two small rounded folded ears, wide-set jewel-like coloured-iris eyes, and
 * tiny chubby paws resting cozily on the belly.
 *
 * Contract:
 *   export function build(THREE, { dark }) -> { root, setDark, pose, update, dispose }
 */
import {
  buildEyeDomeGeo,
  buildEyelidCapGeo,
  buildGroundContact,
  buildMouthGeo,
  buildSdfMesh,
  clamp,
  computePoseParams,
  disposeCharacter,
  findSdfFrontZ,
  GLSL_STUDIO_COMMON,
  mergeGeometries,
  normalizeGeometriesToGround,
  sdBezierTube,
  sdEllipsoid,
  sdFloorFlatten,
  sdRoundCone,
  sdSphere,
  smax,
  smin,
  smoothstep,
} from './common.js';

const IDLE_TILT = 0.042;

function mochiBodySdf(x, y, z) {
  const ct = Math.cos(IDLE_TILT), st = Math.sin(IDLE_TILT);
  const cy = y - 0.28;
  const tx = x * ct - cy * st;
  const ty = x * st + cy * ct + 0.28;

  // Wide, low, irresistibly plump mochi cushion settling softly onto y = 0
  const belly = sdEllipsoid(tx, ty, z, 0.0, 0.25, 0.01, 0.468, 0.275, 0.395);
  const crown = sdEllipsoid(tx, ty, z, 0.0, 0.43, -0.01, 0.375, 0.285, 0.340);
  let body = smin(belly, crown, 0.17);

  // Subtle soft cheek cushion
  const cheekL = sdEllipsoid(tx, ty, z, -0.22, 0.34, 0.235, 0.105, 0.084, 0.072);
  const cheekR = sdEllipsoid(tx, ty, z, 0.22, 0.34, 0.235, 0.105, 0.084, 0.072);
  body = smin(body, cheekL, 0.095);
  body = smin(body, cheekR, 0.095);

  // Two small cozy rounded folded ears hugging smoothly to the crown (clean smooth blend!)
  const earL = sdBezierTube(
    tx, ty, z,
    [-0.192, 0.625, -0.015],
    [-0.276, 0.752, 0.022],
    [-0.318, 0.680, 0.098],
    0.092, 0.078, 0.064,
    8,
  );
  const earR = sdBezierTube(
    tx, ty, z,
    [0.192, 0.618, -0.015],
    [0.280, 0.732, 0.024],
    [0.328, 0.644, 0.104],
    0.092, 0.078, 0.064,
    8,
  );
  body = smin(body, earL, 0.080);
  body = smin(body, earR, 0.080);

  // Very subtle eye dimples
  const sockL = sdSphere(tx, ty, z, -0.172, 0.435, 0.365, 0.072);
  const sockR = sdSphere(tx, ty, z, 0.172, 0.435, 0.365, 0.072);
  body = smax(body, -sockL, 0.064);
  body = smax(body, -sockR, 0.064);

  // Two dainty chubby paws tucked cozily together on the plump front belly
  const pawL = sdRoundCone(x, y, z, -0.255, 0.215, 0.275, -0.118, 0.172, 0.405, 0.066, 0.056);
  const pawR = sdRoundCone(x, y, z, 0.255, 0.232, 0.275, 0.118, 0.188, 0.405, 0.066, 0.056);
  body = smin(body, pawL, 0.036);
  body = smin(body, pawR, 0.036);

  return sdFloorFlatten(body, y, 0.0, 0.048);
}

function classifyMochi(x, y, z) {
  const blL = Math.hypot((x + 0.245) / 0.105, (y - 0.345) / 0.068, (z - 0.31) / 0.12);
  const blR = Math.hypot((x - 0.245) / 0.105, (y - 0.345) / 0.068, (z - 0.31) / 0.12);
  const blush = Math.max(1 - smoothstep(0.28, 1.0, blL), 1 - smoothstep(0.28, 1.0, blR));

  const bellyD = Math.hypot(x / 0.26, (y - 0.21) / 0.17, (z - 0.35) / 0.18);
  const tummy = 1 - smoothstep(0.20, 1.02, bellyD);

  const earTipL = Math.hypot(x + 0.30, y - 0.69, z - 0.08);
  const earTipR = Math.hypot(x - 0.31, y - 0.66, z - 0.08);
  const pawTipL = Math.hypot(x + 0.12, y - 0.17, z - 0.40);
  const pawTipR = Math.hypot(x - 0.12, y - 0.19, z - 0.40);
  const thinWarm = Math.max(
    1 - smoothstep(0.05, 0.20, earTipL),
    1 - smoothstep(0.05, 0.20, earTipR),
    (1 - smoothstep(0.05, 0.16, pawTipL)) * 0.85,
    (1 - smoothstep(0.05, 0.16, pawTipR)) * 0.85,
  );

  return [0, 0, blush, tummy, thinWarm, 0];
}

const MOCHI_VERT = /* glsl */ `
attribute vec4 aExtra; // [matId, ao, thickness, side]
attribute vec4 aAux;   // body: [blush, tummy, thinWarm, 0]; eyes/lids/mouth: pivot xyz + lip/open

uniform float uTime;
uniform float uBobY;
uniform float uTiltZ;
uniform float uTiltX;
uniform float uSquash;
uniform float uBlink;
uniform float uMouthOpen;

varying vec3 vWorldPos;
varying vec3 vLocalPos;
varying vec3 vNormalW;
varying vec2 vUv;
varying vec4 vExtra;
varying vec4 vAux;

void main() {
  vec3 pos = position;
  vec3 nrm = normal;
  float matId = aExtra.x;

  if (matId > 1.5 && matId < 2.5 && uBlink > 0.001) {
    vec3 piv = aAux.xyz;
    vec3 rel = pos - piv;
    float ang = uBlink * 1.48;
    float c = cos(ang), s = sin(ang);
    rel = vec3(rel.x, rel.y * c - rel.z * s, rel.y * s + rel.z * c);
    pos = piv + rel;
    nrm = vec3(nrm.x, nrm.y * c - nrm.z * s, nrm.y * s + nrm.z * c);
  }

  if (matId > 2.5 && uMouthOpen > 0.001) {
    pos.y += aAux.w * uMouthOpen * 0.032;
  }

  float sy = 1.0 + uSquash;
  float sxz = 1.0 - uSquash * 0.55;
  pos.x *= sxz;
  pos.z *= sxz;
  pos.y *= sy;

  vec3 pivot = vec3(0.0, 0.08, 0.0);
  vec3 q = pos - pivot;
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

const MOCHI_FRAG = /* glsl */ `
precision highp float;

uniform float uDark;
uniform float uTime;
uniform float uGazeX;
uniform float uGazeY;
uniform float uGlowBoost;
uniform float uMouthOpen;
uniform float uSmile;

varying vec3 vWorldPos;
varying vec3 vLocalPos;
varying vec3 vNormalW;
varying vec2 vUv;
varying vec4 vExtra;
varying vec4 vAux;

${GLSL_STUDIO_COMMON}

vec3 shadeMochiSkin(vec3 N, vec3 V, float ao, float thickness, float blush, float tummy, float thinWarm) {
  float ndv = clamp(dot(N, V), 0.0, 1.0);
  float edge = 1.0 - ndv;

  // Fine velvety mochi / frosted silicone micro-grain
  float grain = (vnoise3(vLocalPos * 76.0) - 0.5) * 0.025;

  // Lavender family (#8B6BC7 mid) with milky-cream tummy and warm rosy cheek blush
  vec3 baseL = vec3(0.54, 0.41, 0.78);
  vec3 baseD = vec3(0.49, 0.36, 0.75);
  vec3 albedo = mix(baseL, baseD, uDark);

  vec3 tummyCol = mix(vec3(0.88, 0.82, 0.98), vec3(0.76, 0.68, 0.94), uDark);
  vec3 blushCol = mix(vec3(0.98, 0.58, 0.74), vec3(0.90, 0.48, 0.68), uDark);
  albedo = mix(albedo, tummyCol, tummy * 0.48);
  albedo = mix(albedo, blushCol, blush * mix(0.56, 0.48, uDark));
  albedo += grain * vec3(0.85, 0.82, 0.92);

  vec3 Lkey = normalize(vec3(-0.48, 0.70, 0.56));
  vec3 Lback = normalize(vec3(0.42, 0.54, -0.74));
  vec3 Lfill = normalize(vec3(0.68, 0.25, 0.55));

  float wrapKey = clamp((dot(N, Lkey) + 0.62) / 1.62, 0.0, 1.0);
  wrapKey = pow(wrapKey, 1.15);
  float wrapFill = clamp((dot(N, Lfill) + 0.75) / 1.75, 0.0, 1.0);
  float hemi = N.y * 0.5 + 0.5;

  vec3 keyLight = mix(vec3(1.04, 0.98, 0.95), vec3(0.94, 0.88, 1.00), uDark);
  vec3 fillLight = mix(vec3(0.76, 0.72, 0.94), vec3(0.44, 0.38, 0.68), uDark);
  vec3 skyAmb = mix(vec3(0.84, 0.79, 0.95), vec3(0.30, 0.25, 0.48), uDark);
  vec3 gndAmb = mix(vec3(0.60, 0.50, 0.76), vec3(0.16, 0.12, 0.28), uDark);

  vec3 diffuse = albedo * (
    keyLight * wrapKey * mix(0.88, 0.80, uDark) +
    fillLight * wrapFill * mix(0.28, 0.26, uDark) +
    mix(gndAmb, skyAmb, hemi) * mix(0.36, 0.38, uDark)
  );

  // Rich warm plum-violet AO defining the belly paws & ear folds cleanly
  vec3 aoTint = mix(vec3(0.45, 0.30, 0.66), vec3(0.26, 0.16, 0.48), uDark);
  diffuse *= mix(aoTint, vec3(1.0), ao);

  // Waxy Subsurface Scattering: warm rose-peach light passing through thin ears, paws, & edges!
  float thin = exp(-thickness * 2.35);
  float backScatter = pow(clamp(dot(V, -Lback + N * 0.35), 0.0, 1.0), 2.0) * 0.72 + 0.28;
  float wrapSSS = clamp(0.46 + 0.54 * dot(N, Lkey), 0.0, 1.0);
  float sssFactor = thin * (0.48 * backScatter + 0.52 * wrapSSS) * (0.48 + 0.52 * edge) + thinWarm * 0.46;
  vec3 sssColL = vec3(1.04, 0.74, 0.82);
  vec3 sssColD = vec3(0.96, 0.56, 0.78);
  vec3 sss = mix(sssColL, sssColD, uDark) * sssFactor * mix(0.62, 0.58, uDark);

  float termBand = smoothstep(-0.35, 0.14, dot(N, Lkey)) * (1.0 - smoothstep(0.14, 0.62, dot(N, Lkey)));
  sss += mix(vec3(0.94, 0.60, 0.84), vec3(0.76, 0.42, 0.78), uDark) * termBand * 0.20;

  // Fine soft frosted velvet rim — NO hard highlight!
  float softRim = pow(edge, 2.65) * (0.58 + 0.42 * smoothstep(-0.2, 0.7, N.y));
  vec3 rimCol = mix(vec3(1.00, 0.94, 1.00), vec3(0.86, 0.74, 0.98), uDark);
  vec3 velvet = rimCol * softRim * mix(0.38, 0.46, uDark);

  vec3 H = normalize(Lkey + V);
  float broadSheen = pow(max(dot(N, H), 0.0), 8.5) * 0.08;
  vec3 sheenCol = mix(vec3(1.00, 0.95, 1.00), vec3(0.88, 0.82, 1.00), uDark);

  vec3 col = diffuse + sss + velvet + sheenCol * broadSheen;
  col += vec3(0.88, 0.76, 1.00) * uGlowBoost * 0.14 * (0.4 + 0.6 * thin);
  return col;
}

vec3 shadeMochiEye(vec3 N, vec3 V, vec2 euv, float side) {
  vec2 p = euv;
  p.x += side * 0.065 - uGazeX * 0.16;
  p.y -= uGazeY * 0.14;
  float r = length(p);
  float ang = atan(p.y, p.x);

  // Lush jewel-like coloured iris filling the full bead eye (zero pale white lower rim!):
  // Deep royal indigo top -> vivid cornflower-periwinkle mid -> luminous wisteria-lilac lower glow!
  float softShimmer = 0.5 + 0.5 * sin(ang * 12.0 + sin(ang * 5.0));
  vec3 irisTop = vec3(0.09, 0.07, 0.28);
  vec3 irisMid = vec3(0.24, 0.30, 0.78);
  vec3 irisBot = vec3(0.62, 0.48, 1.02);
  vec3 irisSpark = vec3(0.82, 0.60, 1.04);

  float gradY = clamp((-p.y + 0.42) / 1.18, 0.0, 1.0);
  vec3 col = mix(irisTop, irisMid, smoothstep(0.06, 0.52, gradY));
  col = mix(col, irisBot, smoothstep(0.48, 0.88, gradY));
  col = mix(col, irisSpark, smoothstep(0.72, 0.96, gradY) * (1.0 - smoothstep(0.70, 0.92, r)) * 0.55);
  col *= 0.93 + 0.12 * softShimmer;

  // Crisp deep-indigo limbal outer ring all around the coloured iris
  float limbal = smoothstep(0.66, 0.90, r);
  col = mix(col, vec3(0.06, 0.04, 0.18), limbal * 0.90);

  // Big adorable deep velvety pupil in the center
  float pupil = 1.0 - smoothstep(0.42, 0.52, r);
  col = mix(col, vec3(0.020, 0.012, 0.055), pupil * 0.96);

  // Soft warm eyelid-cast shadow right under the curved upper lid rim
  float lidSh = smoothstep(0.46, 0.88, euv.y);
  col *= mix(1.0, 0.48, lidSh);

  // Soft glossy vinyl-bead dome sheen
  vec3 Rrefl = reflect(-V, N);
  float fres = 0.04 + 0.96 * pow(1.0 - max(dot(N, V), 0.0), 4.0);
  col += sampleStudioEnv(Rrefl, uDark, 0.12) * fres * 0.18;

  // Matched large upper-left + crisp small lower-right catchlights on SAME side in BOTH eyes
  vec2 c1 = (euv - vec2(-0.27, 0.30)) / vec2(0.22, 0.24);
  float catchMain = 1.0 - smoothstep(0.48, 0.92, length(c1));
  vec2 c2 = (euv - vec2(0.26, -0.26)) / vec2(0.105, 0.105);
  float catchSub = 1.0 - smoothstep(0.44, 0.90, length(c2));

  col += vec3(2.00, 1.96, 1.98) * catchMain;
  col += vec3(1.52, 1.44, 1.62) * catchSub;

  col *= mix(1.0, 0.62, smoothstep(0.84, 1.0, length(euv)));
  return col;
}

vec3 shadeMochiLid(vec3 N, vec3 V, float ao, float lipT) {
  // Match surrounding eye-socket velvet AO so the upper lid blends seamlessly into the face
  vec3 skin = shadeMochiSkin(N, V, 0.74, 0.56, 0.0, 0.0, 0.06) * 0.90;
  vec3 lash = mix(vec3(0.20, 0.11, 0.38), vec3(0.14, 0.07, 0.30), uDark);
  return mix(skin, lash, smoothstep(0.16, 0.84, lipT) * 0.88);
}

vec3 shadeMochiMouth(vec2 muv, float ao) {
  float d = abs(muv.y);
  vec3 deep = mix(vec3(0.26, 0.11, 0.32), vec3(0.20, 0.08, 0.26), uDark);
  vec3 rose = mix(vec3(0.62, 0.28, 0.46), vec3(0.56, 0.24, 0.42), uDark);
  return mix(rose, deep, smoothstep(0.0, 0.85, d)) * mix(0.88, 1.0, ao);
}

void main() {
  vec3 N = normalize(vNormalW);
  vec3 V = normalize(cameraPosition - vWorldPos);
  float matId = vExtra.x;
  float ao = vExtra.y;
  float thickness = vExtra.z;

  vec3 col;
  if (matId < 0.5) {
    col = shadeMochiSkin(N, V, ao, thickness, vAux.x, vAux.y, vAux.z);
  } else if (matId < 1.5) {
    col = shadeMochiEye(N, V, vUv, vExtra.w);
  } else if (matId < 2.5) {
    col = shadeMochiLid(N, V, ao, vAux.w);
  } else {
    col = shadeMochiMouth(vUv, ao);
  }

  col = softTonemap(col * mix(1.06, 1.04, uDark));
  gl_FragColor = vec4(col, 1.0);
}
`;

export function build(THREE, { dark = false } = {}) {
  const root = new THREE.Group();
  root.name = 'argyle_mochi';

  const bodyGeo = buildSdfMesh(THREE, {
    sdf: mochiBodySdf,
    bounds: [-0.54, -0.02, -0.44, 0.54, 0.86, 0.50],
    res: [39, 36, 36],
    smoothPasses: 4,
    matId: 0,
    classify: classifyMochi,
    aoScale: 1.08,
  });

  const ct = Math.cos(IDLE_TILT), st = Math.sin(IDLE_TILT);
  const rotXY = (x, y) => {
    const cy = y - 0.28;
    return [x * ct + cy * st, -x * st + cy * ct + 0.28];
  };

  const [exL, eyL] = rotXY(-0.172, 0.438);
  const [exR, eyR] = rotXY(0.172, 0.438);
  const [mx, my] = rotXY(0.0, 0.348);

  const ezL = findSdfFrontZ(mochiBodySdf, exL, eyL) - 0.022;
  const ezR = findSdfFrontZ(mochiBodySdf, exR, eyR) - 0.022;
  const mz = findSdfFrontZ(mochiBodySdf, mx, my);

  const eyePosL = [exL, eyL, ezL];
  const eyePosR = [exR, eyR, ezR];
  const mouthPos = [mx, my, mz];

  const eyeL = buildEyeDomeGeo(THREE, {
    rx: 0.076, ry: 0.082, rz: 0.060,
    segU: 30, segV: 18,
    matId: 1, side: -1,
    center: eyePosL,
    rotY: -0.32, rotX: -0.04, rotZ: IDLE_TILT,
  });
  const eyeR = buildEyeDomeGeo(THREE, {
    rx: 0.076, ry: 0.082, rz: 0.060,
    segU: 30, segV: 18,
    matId: 1, side: 1,
    center: eyePosR,
    rotY: 0.32, rotX: -0.04, rotZ: IDLE_TILT,
  });
  const mouthGeo = buildMouthGeo(THREE, {
    sdf: mochiBodySdf,
    width: 0.066, thickness: 0.0048, smileCurve: 0.020,
    segU: 24, segV: 8,
    matId: 3,
    center: mouthPos,
    rotZ: IDLE_TILT,
  });

  // Snug curved upper eyelid rim (zero floating shelf!)
  const lidL = buildEyelidCapGeo(THREE, {
    rx: 0.0778, ry: 0.0838, rz: 0.0618,
    thickness: 0.0068, rimLat: 0.96, archDrop: 0.36,
    segU: 30, segV: 10,
    matId: 2, side: -1,
    center: eyePosL,
    rotY: -0.32, rotX: -0.04, rotZ: IDLE_TILT,
  });
  const lidR = buildEyelidCapGeo(THREE, {
    rx: 0.0778, ry: 0.0838, rz: 0.0618,
    thickness: 0.0068, rimLat: 0.96, archDrop: 0.36,
    segU: 30, segV: 10,
    matId: 2, side: 1,
    center: eyePosR,
    rotY: 0.32, rotX: -0.04, rotZ: IDLE_TILT,
  });

  const faceGeo = mergeGeometries(THREE, [eyeL, eyeR, mouthGeo]);
  const lidsGeo = mergeGeometries(THREE, [lidL, lidR]);

  normalizeGeometriesToGround([bodyGeo, faceGeo, lidsGeo], 0.90, 0.0);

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
      uGazeX: { value: 0.0 },
      uGazeY: { value: 0.0 },
      uGlowBoost: { value: 0.0 },
    },
    vertexShader: MOCHI_VERT,
    fragmentShader: MOCHI_FRAG,
  });

  const bodyMesh = new THREE.Mesh(bodyGeo, charMat);
  bodyMesh.name = 'mochi_body';
  const faceMesh = new THREE.Mesh(faceGeo, charMat);
  faceMesh.name = 'mochi_face';
  const lidsMesh = new THREE.Mesh(lidsGeo, charMat);
  lidsMesh.name = 'mochi_eyelids';

  const ground = buildGroundContact(THREE, {
    radius: 0.58,
    y: 0.0005,
    mode: 'shadow',
    dark,
  });

  root.add(ground.mesh, bodyMesh, faceMesh, lidsMesh);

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
    u.uBobY.value = p.bobY * 0.45;
    u.uTiltZ.value = p.tiltZ;
    u.uTiltX.value = p.tiltX;
    u.uSquash.value = p.squash * 1.4;
    u.uBlink.value = p.blink;
    u.uMouthOpen.value = p.mouthOpen;
    u.uSmile.value = p.smile;
    u.uGazeX.value = p.gazeX;
    u.uGazeY.value = p.gazeY;
    u.uGlowBoost.value = p.glowBoost;
    ground.mat.uniforms.uPulse.value = p.glowBoost;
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
