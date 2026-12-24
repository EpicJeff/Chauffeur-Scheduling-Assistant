import * as THREE from 'three';
import { siteLook, resolvedLook, waterGustGain } from '../yard_look.js';

export const CHOP_WAVE_STRENGTH_GAIN = 2.2;
export const CHOP_WAVE_SPEED_GAIN = .65;
export const CHOP_SHIMMER_GAIN = .35;
export const WATER_GUST_EASE_SECONDS = 1.5;
// How fast the mirror share falls from grazing to straight down. Schlick's 5
// leaves a sunlit pool at a standing eye height mirroring about 4 percent,
// which the lit floor drowns; 3 keeps 2 percent straight down and grazing
// whole, and mirrors about three times as much in between.
export const WATER_MIRROR_POWER = 3;

const waterWaveStates = new WeakMap();
const waterBaseTints = new WeakMap();
const scratchWaterTint = new THREE.Color();

export function attachWaterLookUniforms(uniforms) {
  const waveState = { gust: 1, flowX: 0, flowZ: 0, drive: null };
  const waveLook = new THREE.Vector4(1, 1, 0, 0);
  uniforms.waterLookA = { value: new THREE.Vector4(1, 0, 1, 1) };
  uniforms.waterLookB = { value: new THREE.Vector4(1, 1, 0, 0) };
  // Uploaded to the GPU as one vec4: (effective wave gain with gust, wave size
  // gain, integrated flow offset x, integrated flow offset z). waterLookB keeps
  // the raw authored/preview look so gusts and flow never overwrite it.
  uniforms.waterLookWave = {
    get value() {
      const b = uniforms.waterLookB.value;
      return waveLook.set((waveState.drive?.waves ?? b.x) * waveState.gust, b.y, waveState.flowX, waveState.flowZ);
    },
  };
  waterWaveStates.set(uniforms, waveState);
  return waveState;
}

export function setWaterDriveGains(uniforms, gains, driven = gains != null) {
  const state = waterWaveStates.get(uniforms);
  if (state) { state.drive = gains; state.driven ||= driven; }
}

// Raw A/B remain the writable look stores. Only the GPU upload derives A.w;
// the shader uses exactly the same vectors and programs as undriven water.
export function waterLookUniforms(uniforms) {
  const state = waterWaveStates.get(uniforms);
  if (!state?.driven) return uniforms;
  if (!state.gpuLookA) {
    const a = new THREE.Vector4();
    state.gpuLookA = {
      get value() {
        const raw = uniforms.waterLookA.value;
        return a.copy(raw).setW(state.drive?.caustics ?? raw.w);
      },
    };
  }
  return {...uniforms, waterLookA: state.gpuLookA};
}

export function updateWaterLook(rows, look, weather, seconds, tier, state = null) {
  const resolved = resolvedLook('water', look);
  const windMs = weather
    ? (Number.isFinite(weather.windMps) ? weather.windMps
      : Number.isFinite(weather.wind_speed) ? weather.wind_speed : 0)
    : 0;
  const targetGust = waterGustGain(resolved, windMs);
  const clockState = state || { clock: null, gust: 1 };
  const now = Number.isFinite(seconds) ? Math.max(clockState.clock ?? seconds, seconds) : (clockState.clock ?? 0);
  const dt = clockState.clock == null ? 0 : now - clockState.clock;
  clockState.clock = now;
  if (tier === 'low') {
    clockState.gust = targetGust;
  } else {
    const decay = Math.exp(-dt / WATER_GUST_EASE_SECONDS);
    clockState.gust = targetGust + (clockState.gust - targetGust) * decay;
  }
  const seen = new Set();
  for (const row of rows) {
    const uniforms = row?.uniforms || row;
    if (!uniforms || seen.has(uniforms)) continue;
    seen.add(uniforms);
    const ws = waterWaveStates.get(uniforms);
    if (!ws) continue;
    ws.gust = clockState.gust;
    if (tier === 'low') {
      ws.flowX = 0;
      ws.flowZ = 0;
    } else if (dt > 0) {
      const b = uniforms.waterLookB?.value;
      if (b) {
        ws.flowX += b.z * dt;
        ws.flowZ += b.w * dt;
      }
    }
  }
  return clockState;
}

export function applyWaterLook(root, plan) {
  const look = siteLook(plan).water;
  if (root?.userData?.water?.setLook) {
    root.userData.water.setLook(look);
    return look;
  }
  const seen = new Set();
  root?.traverse?.(object => {
    for (const raw of [object.material].flat()) {
      const material = raw?.userData?.unlitSource || raw;
      if (!material || seen.has(material)) continue;
      seen.add(material);
      const uw = material.userData?.underwater;
      if (!uw?.waterTint?.value?.isColor) continue;
      let base = waterBaseTints.get(uw);
      if (!base) {
        base = uw.waterTint.value.clone();
        waterBaseTints.set(uw, base);
      }
      if (look.color) {
        scratchWaterTint.set(look.color);
        uw.waterTint.value.copy(scratchWaterTint);
      } else {
        uw.waterTint.value.copy(base);
      }
    }
  });
  return look;
}

// World positions are metres in the mounted scene; plan geometry and sources are feet.
export const WATER_VERTEX = `varying vec3 vWaterWorld;
`;
export const WATER_POSITION = `vWaterWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;`;
export const WAVE_GLSL = `
#ifndef WATER_PACKED_MOTION_TIME
uniform float waterTime;
#endif
uniform vec4 waterLookWave;
// Nine wave trains in plan feet: a swell, a chop and a fine ripple, each sent
// three ways about 120 degrees apart, so crests cross and collide instead of
// marching one way. A negative speed carries a train along its own k. Each one
// is warped so no straight crest line shows, and fades out before it would alias.
// Running features stir the short waves hardest.
vec2 waterTrain(vec2 p, vec2 k, float speed, float slope, float time) {
  float phase = dot(p, k) + time * speed;
  return normalize(k) * cos(phase) * slope * (1.0 - smoothstep(.6, 2.6, fwidth(phase)));
}
vec2 waterSlope(vec2 p, vec3 motion) {
  float waveSize = max(.2, waterLookWave.y);
  // Deep-water dispersion: scaling wavelength by s scales phase speed by sqrt(s),
  // so angular frequency scales by 1/sqrt(s) when p is divided by s.
  vec2 sp = (p - waterLookWave.zw) / waveSize;
  float time = (waterTime + motion.y) * inversesqrt(waveSize);
  vec2 warp = vec2(sin(sp.y * .31 + time * .21), cos(sp.x * .27 - time * .17)) * 1.4;
  vec2 a = sp + warp, b = sp - warp * .7, c = sp + warp.yx * .5;
  vec2 swell = waterTrain(a, vec2(.658, .239), -1.05, .008, time)
    + waterTrain(b, vec2(-.628, .527), -1.13, .008, time)
    + waterTrain(c, vec2(-.106, -.601), -.98, .008, time);
  vec2 chop = waterTrain(b, vec2(.492, 1.835), -1.72, .009, time)
    + waterTrain(c, vec2(-2.125, -.569), -1.85, .009, time)
    + waterTrain(a, vec2(1.202, -1.202), -1.63, .009, time);
  vec2 fine = waterTrain(sp + warp * .5, vec2(3.253, 3.253), -2.68, .006, time)
    + waterTrain(sp - warp * .4, vec2(-5.119, 1.372), -2.88, .006, time)
    + waterTrain(sp + warp.yx * .3, vec2(1.061, -3.96), -2.53, .006, time);
  float stir = motion.x * ${CHOP_WAVE_STRENGTH_GAIN.toFixed(2)};
  return (swell * (1.0 + stir * .6) + chop * (1.0 + stir) + fine * (1.0 + stir * 1.5)) * max(0.0, waterLookWave.x);
}
`;
export const FIELD_GLSL = `
uniform sampler2D waterField;
uniform vec4 waterFieldBounds;
uniform vec2 waterFieldTexel;
uniform float waterFieldActive;
vec2 waterFieldUv(vec2 p) { return (p - waterFieldBounds.xy) / waterFieldBounds.zw; }
float waterFieldHeight(vec2 uv, float centre) {
  vec4 state = texture2D(waterField, uv);
  return state.a < .5 || any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0))) ? centre : state.r;
}
vec3 waterFieldShape(vec2 p) {
  if (waterFieldActive < .5) return vec3(0.0);
  vec2 uv = waterFieldUv(p), t = waterFieldTexel;
  if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) return vec3(0.0);
  // The simulation writes alpha 0 into dry cells. A dry neighbour is a wall and
  // carries this cell's height, as it does inside the simulation; reading its
  // zero instead tilts the last wet cell and draws a bright line along the wall.
  vec4 centre = texture2D(waterField, uv);
  if (centre.a < .5) return vec3(0.0);
  float h = centre.r;
  float l = waterFieldHeight(uv - vec2(t.x, 0.0), h);
  float r = waterFieldHeight(uv + vec2(t.x, 0.0), h);
  float b = waterFieldHeight(uv - vec2(0.0, t.y), h);
  float f = waterFieldHeight(uv + vec2(0.0, t.y), h);
  vec2 cell = t * waterFieldBounds.zw;
  return vec3(vec2(r-l, f-b) / (2.0 * cell),
    (l+r-2.0*h)/(cell.x*cell.x) + (b+f-2.0*h)/(cell.y*cell.y));
}
`;

// Fail loudly when three or an earlier hook removes an anchor. A silent replace
// would leave a material that appears to work while omitting half the water model.
export function waterReplace(shader, stage, anchor, replacement) {
  if (!shader[stage].includes(anchor)) throw new Error('Water shader missing anchor: ' + anchor);
  shader[stage] = shader[stage].replace(anchor, replacement);
}

export function keepWaterHook(material, name, uniforms) {
  // The override normal/depth material cannot reproduce water vertex motion.
  material.userData.noOcclusion = true;
  Object.defineProperty(material.userData, name, {value: uniforms, configurable: true});
  const clone = material.clone;
  material.clone = function() {
    const target = clone.call(this);
    target.onBeforeCompile = this.onBeforeCompile;
    target.customProgramCacheKey = this.customProgramCacheKey;
    target.clone = this.clone;
    Object.defineProperty(target.userData, name, {value: uniforms, configurable: true});
    if (this.userData.waterUnlit) Object.defineProperty(target.userData, 'waterUnlit', {value:this.userData.waterUnlit});
    if (this.userData.ripples) Object.defineProperty(target.userData, 'ripples', {value: this.userData.ripples, configurable: true});
    return target;
  };
}

const RIPPLE_GLSL = `
uniform vec4 rippleLines[8]; uniform vec4 waterRippleStrength[2];
uniform vec2 waterRippleClock;
#define rippleTime waterRippleClock.x
#define waterBaseOpacity waterRippleClock.y
float waterRippleAt(int i) { int block=i/4; return waterRippleStrength[block][i-block*4]; }
`;
const RIPPLE_SLOPE = `
float sourceFoam = 0.0;
for (int i = 0; i < 8; i++) {
  vec2 a = rippleLines[i].xy, run = rippleLines[i].zw - a;
  vec2 delta = waterPoint - a - run * clamp(dot(waterPoint-a, run) / max(dot(run,run), .0001), 0.0, 1.0);
  float d = length(delta), phase = d * 9.0 - rippleTime * 4.5;
  if (waterAnalytic > .5) {
    float fade = exp(-d * .65) * smoothstep(0.0, .16, d);
    float wave = (sin(phase) + .28 * sin(phase * 1.73 + .8)) * (1.0 - smoothstep(.5, 3.14, fwidth(phase)));
    rippleSlope += delta / max(d, .01) * wave * fade * waterRippleAt(i) * .24;
  }
  sourceFoam += exp(-d*d*10.0) * (.65 + .35*sin(phase*1.7)) * waterRippleAt(i);
}
waterFoam = min(.65, sourceFoam * .5);
diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.92,.97,.98), waterFoam);
`;

export function createRippleLineArray() {
  const lines = new Float32Array(8 * 4);
  // Match Three's default vec4, including the fourth lane of inactive lines.
  for (let i = 3; i < lines.length; i += 4) lines[i] = 1;
  return lines;
}

export function surfaceMaterial(source, body = null, {tier = 'medium', simulation = null} = {}) {
  const material = source.clone(), before = source.onBeforeCompile, key = source.customProgramCacheKey();
  const sourced = !!body?.sources?.length;
  const uniforms = {waterTime: {value: 0}, waterMotion:{value:new THREE.Vector3()}, waterBaseOpacity:{value:Math.max(.0001, source.opacity)}};
  attachWaterLookUniforms(uniforms);
  // Pack waterMotion (vec3) + waterTime (float) into one vec4 on the GPU so
  // adding waterLookWave keeps the heaviest pool program at 224/224 vectors.
  const motionTime = new THREE.Vector4();
  uniforms.waterMotionTime = {
    get value() {
      const m = uniforms.waterMotion.value;
      return motionTime.set(m.x, m.y, m.z, uniforms.waterTime.value);
    },
  };
  if (sourced) Object.assign(uniforms, {
    rippleTime: {value: 0}, rippleLines: {value: createRippleLineArray()},
    rippleStrength: {value: Array(8).fill(0)},
  });
  if (sourced) {
    // Scalar arrays occupy one vector per element on the guaranteed WebGL
    // budget. Keep the driver's public uniforms, but upload eight strengths
    // in two vectors and the two independent clock/opacity scalars in one.
    // Haze + clouds + a fully stirred, probe/mirror-lit pool then fits 224.
    const strengths=new Float32Array(8),clock=new THREE.Vector2();
    uniforms.waterRippleStrength={get value(){strengths.set(uniforms.rippleStrength.value);return strengths;}};
    uniforms.waterRippleClock={get value(){return clock.set(uniforms.rippleTime.value,uniforms.waterBaseOpacity.value);}};
  }
  if (simulation) Object.assign(uniforms, simulation.uniforms);
  // Keep the slot's roughness parameter intact (and editable); the optical
  // water interface uses its own narrow standard specular lobe in the shader.
  material.transparent = true; material.depthWrite = false; material.premultipliedAlpha = true;
  const compile = (shader, renderer, unlit = false) => {
    if (!unlit) before.call(material, shader, renderer);
    Object.assign(shader.uniforms, waterLookUniforms(uniforms));
    shader.vertexShader = WATER_VERTEX + shader.vertexShader;
    waterReplace(shader, 'vertexShader', '#include <project_vertex>', WATER_POSITION + '\n#include <project_vertex>');
    shader.fragmentShader = '#define WEATHER_SURFACE_POOL\n#define WATER_PACKED_MOTION_TIME\nuniform vec4 waterMotionTime;\n#define waterMotion waterMotionTime.xyz\n#define waterTime waterMotionTime.w\n' + WATER_VERTEX + WAVE_GLSL + (sourced ? '' : 'uniform float waterBaseOpacity;\n') + (sourced ? RIPPLE_GLSL : '') + (simulation ? FIELD_GLSL : '') + shader.fragmentShader;
    waterReplace(shader, 'fragmentShader', '#include <color_fragment>', `#include <color_fragment>
vec2 waterPoint = vec2(vWaterWorld.x, -vWaterWorld.z) / .3048;
vec2 rippleSlope = waterSlope(waterPoint, waterMotion);
float waterFoam = 0.0;
float waterAnalytic = ${simulation ? '1.0 - waterFieldActive' : '1.0'};
${sourced ? RIPPLE_SLOPE : ''}
${simulation ? 'rippleSlope += waterFieldShape(waterPoint).xy;' : ''}`);
    waterReplace(shader, 'fragmentShader', '#include <normal_fragment_maps>', `#include <normal_fragment_maps>
normal = normalize(normal + mat3(viewMatrix) * vec3(rippleSlope.x, 0.0, -rippleSlope.y));
vec3 waterView = normalize(cameraPosition - vWaterWorld);
vec3 waterNormal = inverseTransformDirection(normal, viewMatrix);
// How much the surface mirrors is set by the view angle to the water as a
// whole, with only a part of each wave's tilt. The full tilt swings that share
// from a tenth to a half between neighbouring waves, and the mirror image then
// shows in patches with bare floor between them. The waves still bend the
// image itself by their full tilt.
vec3 waterSteady = normalize(mix(vec3(0.0, 1.0, 0.0), waterNormal, .3));
float waterFresnel = .02 + .98 * pow(max(0.0, 1.0 - abs(dot(waterSteady, waterView))), ${WATER_MIRROR_POWER.toFixed(1)});
${unlit ? `// Retain map alpha and the native opacity uniform used by viewing/ghost clones.
diffuseColor.a *= mix(.30, .92, waterFresnel) / waterBaseOpacity;` : ''}`);
    // A water surface is a mirror laid over the body below, not a tinted film.
    // The share of light it mirrors covers the body by exactly that share, and
    // the mirrored light arrives whole instead of scaled down by the cover.
    // Only foam shows the surface's own colour. The body is the floor's job.
    if (!unlit) waterReplace(shader, 'fragmentShader', '#include <opaque_fragment>',
      `// Viewing/ghost fades still fade the whole surface, mirror included.
float waterFade = clamp(diffuseColor.a / waterBaseOpacity, 0.0, 1.0);
float waterCover = clamp(max(waterFresnel, waterFoam) * waterFade, .0001, 1.0);
// The standard material weighs the mirrored scene by the tilted wave. Take the
// scene again unweighed and give it the same steady share that covers the body.
// three r187 names its prefiltered maps ENVMAP_TYPE_PMREM (older releases
// said CUBE_UV). Testing only the old name left this branch out from v2.499.917
// on, so the mirror took three's own per-wave weighting after all.
#if defined( USE_ENVMAP ) && ( defined( ENVMAP_TYPE_PMREM ) || defined( ENVMAP_TYPE_CUBE_UV ) )
vec3 waterMirror = getIBLRadiance(geometryViewDir, geometryNormal, material.roughness) * waterFresnel;
#else
vec3 waterMirror = reflectedLight.indirectSpecular;
#endif
vec3 waterLight = (waterMirror + reflectedLight.directSpecular + totalDiffuse * waterFoam) * waterFade;
gl_FragColor = vec4(waterLight / waterCover, waterCover);`);
    if (!unlit) waterReplace(shader, 'fragmentShader', '#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>\nroughnessFactor = clamp(roughnessFactor, .08, .12) / (1.0 + waterMotionTime.x * ${CHOP_SHIMMER_GAIN.toFixed(2)});`);
  };
  material.onBeforeCompile = (shader, renderer) => compile(shader, renderer);
  material.customProgramCacheKey = () => key + '|water-surface-6' + (sourced ? '|water-ripples-3' : '') + (simulation ? '|water-field-1' : '');
  Object.defineProperty(material.userData, 'waterUnlit', {value:{
    hook:(shader, renderer) => compile(shader, renderer, true), key:() => material.customProgramCacheKey() + '|matcap',
  }});
  keepWaterHook(material, 'waterSurface', uniforms);
  if (sourced) Object.defineProperty(material.userData, 'ripples', {value:uniforms, configurable:true});
  return {material, body, uniforms, simulation, tier};
}
