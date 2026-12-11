// One flicker for every fire: the flame's brightness pulse and the light it
// casts read the same function, so they move together. Sums of sines keep it
// deterministic and identical in JS and GLSL; the weights sum to 1, so the
// result stays inside [FIRE_FLICKER_MIN, FIRE_FLICKER_MAX].
export const FIRE_FLICKER_MIN = .75;
export const FIRE_FLICKER_MAX = 1.1;
// [weight, Hz, phase multiplier, offset]: a slow swell, then 2 to 6 Hz.
const TERMS = [[.4, .37, 1, 0], [.25, 2.3, 1.7, 1.3], [.2, 3.7, 2.3, 4.1], [.15, 5.9, 2.9, 2.2]];
const MID = (FIRE_FLICKER_MIN + FIRE_FLICKER_MAX) / 2, HALF = (FIRE_FLICKER_MAX - FIRE_FLICKER_MIN) / 2;
const TAU = Math.PI * 2;

/** Brightness multiplier for a fire at time `t` seconds; `phase` decorrelates fires. */
export function fireFlicker(t, phase = 0) {
  let s = 0;
  for (const [w, hz, k, o] of TERMS) s += w * Math.sin(t * TAU * hz + phase * k + o);
  return MID + HALF * s;
}

const f = n => n.toFixed(6);
/** The same function as GLSL: `float fireFlicker(float t, float phase)`. */
export const FIRE_FLICKER_GLSL = `float fireFlicker(float t,float phase){float s=0.;
${TERMS.map(([w, hz, k, o]) => `s+=${f(w)}*sin(t*${f(TAU * hz)}+phase*${f(k)}+${f(o)});`).join('\n')}
return ${f(MID)}+${f(HALF)}*s;}`;

// A separate, slow ember pulse: each piece has a stable 0.3–1 Hz rate.
export function fireEmberPulse(t, phase) {
  return .775 + .225 * Math.sin(t * TAU * (.65 + .35 * Math.sin(phase)) + phase);
}
export const FIRE_EMBER_GLSL = `float fireEmberPulse(float t,float phase){
  return .775+.225*sin(t*${f(TAU)}*(.65+.35*sin(phase))+phase);}`;

/** A stable phase per fire id, so two fires never flicker in step. */
export function firePhase(id) {
  let h = 2166136261;
  for (const c of String(id ?? '')) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  // FNV leaves ids that differ in their last character in neighbouring high bits.
  h = Math.imul(h ^ h >>> 16, 2246822507); h = Math.imul(h ^ h >>> 13, 3266489909); h ^= h >>> 16;
  return ((h >>> 0) / 4294967296) * TAU;
}
