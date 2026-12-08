import { migrateLawnLook, lawnWidthMm, widthGain } from './grass_field.js';
import { grassSpecies } from './yard_grass_species.js';

// The house's lawn and water look (plan.site.look). The same table as
// yard_look_fields.json, which services/twin_yard_look.py reads; a test keeps
// them equal. A missing width follows the selected species' natural width.
export const YARD_LOOK_FIELDS = {
  lawn: {
    type: {kind: 'choice', choices: ['kentucky_bluegrass', 'perennial_ryegrass', 'fine_fescue', 'tall_fescue', 'bermuda', 'zoysia', 'st_augustine', 'centipede'],
      labels: {kentucky_bluegrass: 'Kentucky bluegrass', perennial_ryegrass: 'Perennial ryegrass', fine_fescue: 'Fine fescue',
        tall_fescue: 'Tall fescue', bermuda: 'Bermuda', zoysia: 'Zoysia', st_augustine: 'St. Augustine', centipede: 'Centipede'},
      aliases: {lawn: 'kentucky_bluegrass', fine: 'fine_fescue', thick: 'st_augustine', meadow: 'perennial_ryegrass', tall: 'tall_fescue'},
      default: 'kentucky_bluegrass', label: 'Type'},
    seed: {kind: 'int', min: 0, max: 99999, default: 0, label: 'Random seed'},
    cut: {kind: 'number', min: .1, max: 1, default: .33, step: .01, label: 'Cut'},
    width_mm: {kind: 'number', min: .5, max: 12, default: null, step: .1, scale: 'log', label: 'Blade width (mm)'},
    fuzz: {kind: 'number', min: 0, max: 1, default: .5, step: .01, label: 'Fuzziness'},
    blades_per_sqft: {kind: 'number', min: 25, max: 5000, default: 600, step: 1, scale: 'log', label: 'Density (blades per sq ft)'},
    blades_near_ft: {kind: 'number', min: 2, max: 200, default: null, step: .1, scale: 'log', label: 'Full density (ft)'},
    blades_far_ft: {kind: 'number', min: 10, max: 1000, default: null, step: .1, scale: 'log', label: 'Blade distance (ft)'},
    tint: {kind: 'color', default: null, label: 'Tint'},
    tint_amount: {kind: 'number', min: 0, max: 1, default: 0, step: .01, label: 'Amount'},
    variation: {kind: 'number', min: 0, max: 2, default: 1, step: .05, label: 'Colour variation'},
  },
  water: {
    color: {kind: 'color', default: null, label: 'Colour'},
    clarity: {kind: 'number', min: 0, max: 1, default: .5, step: .01, label: 'Translucency'},
    turbidity: {kind: 'number', min: 0, max: 1, default: 0, step: .01, label: 'Turbidity'},
    caustics_size: {kind: 'number', min: 0, max: 1, default: .5, step: .01, label: 'Caustics size'},
    caustics: {kind: 'number', min: 0, max: 1, default: .5, step: .01, label: 'Caustics intensity'},
    waves: {kind: 'number', min: 0, max: 1, default: .5, step: .01, label: 'Wave intensity'},
    wave_size: {kind: 'number', min: 0, max: 1, default: .5, step: .01, label: 'Wave size'},
    flow_dir: {kind: 'number', min: 0, max: 360, default: 90, step: 1, label: 'Flow direction'},
    flow_speed: {kind: 'number', min: 0, max: 1, default: 0, step: .01, label: 'Flow speed'},
    gusts: {kind: 'bool', default: false, label: 'Wind gusts'},
  },
};

const HEX = /^#[0-9a-f]{6}$/;

function field(spec, value) {
  if (value === undefined || value === null) return undefined;
  if (spec.kind === 'choice') {
    if (typeof value !== 'string') return undefined;
    const choice = Object.hasOwn(spec.aliases || {}, value) ? spec.aliases[value] : value;
    return spec.choices.includes(choice) ? choice : undefined;
  }
  if (spec.kind === 'bool') return typeof value === 'boolean' ? value : undefined;
  if (spec.kind === 'color') {
    const text = typeof value === 'string' ? value.trim().toLowerCase() : '';
    return HEX.test(text) ? text : undefined;
  }
  const number = typeof value === 'number' ? value : NaN;
  if (!Number.isFinite(number)) return undefined;
  const clamped = Math.min(spec.max, Math.max(spec.min, number));
  return spec.kind === 'int' ? Math.round(clamped) : clamped;
}

// Only the stored fields, valid and clamped; unknown or malformed fields drop.
export function normalizeLook(part, values) {
  const specs = YARD_LOOK_FIELDS[part], out = {};
  if (!specs || !values || typeof values !== 'object' || Array.isArray(values)) return out;
  if (part === 'lawn') values = migrateLawnLook(values);
  for (const [name, spec] of Object.entries(specs)) {
    const value = field(spec, values[name]);
    if (value !== undefined) out[name] = part === 'lawn' && ['blades_near_ft', 'blades_far_ft'].includes(name)
      ? Math.round(value * 10) / 10 : value;
  }
  if (part === 'lawn' && out.blades_near_ft !== undefined && out.blades_far_ft !== undefined)
    out.blades_far_ft = Math.max(out.blades_far_ft, Math.ceil(out.blades_near_ft * 15 - 1e-9) / 10);
  return out;
}

// Every field filled: stored values over defaults.
export function resolvedLook(part, values) {
  const specs = YARD_LOOK_FIELDS[part], out = {};
  for (const [name, spec] of Object.entries(specs)) out[name] = spec.default;
  return Object.assign(out, normalizeLook(part, values));
}

export function siteLook(plan) {
  const look = plan?.site?.look || {};
  return {lawn: resolvedLook('lawn', look.lawn), water: resolvedLook('water', look.water)};
}

// grassLook (vertex vec4): blade height gain, blade width, lean gain, colour
// variation gain. Width gain converts the species geometry to millimetres.
export function lawnLookVector(lawn) {
  const look = resolvedLook('lawn', lawn), base = YARD_LOOK_FIELDS.lawn;
  return [look.cut / base.cut.default, widthGain(grassSpecies(look.type), lawnWidthMm(look)), look.fuzz / base.fuzz.default, look.variation];
}

// waterLookA: clarity gain, turbidity, caustics size gain, caustics gain.
// waterLookB: wave gain, wave size gain, flow velocity x, flow velocity z
// (plan feet per second, at most WATER_FLOW_MAX). Today's look is
// (1, 0, 1, 1) and (1, 1, 0, 0). Wind gusts scale the wave gain each frame
// through waterGustGain, never here.
export const WATER_FLOW_MAX = 1.5;
export function waterLookVectors(water) {
  const look = resolvedLook('water', water), gain = v => v / .5;
  const angle = look.flow_dir * Math.PI / 180, speed = look.flow_speed * WATER_FLOW_MAX;
  return {
    a: [gain(look.clarity), look.turbidity, gain(look.caustics_size), gain(look.caustics)],
    b: [gain(look.waves), gain(look.wave_size), Math.cos(angle) * speed, Math.sin(angle) * speed],
  };
}

// Wave gain multiplier from the weather wind (m/s); 1 when gusts are off.
export function waterGustGain(water, windSpeed) {
  const look = resolvedLook('water', water);
  if (!look.gusts) return 1;
  const wind = Math.max(0, Number(windSpeed) || 0);
  return 1 + Math.min(2, wind / 6);
}

const setVector = (uniform, values) => {
  if (!uniform?.value) return;
  if (typeof uniform.value.set === 'function') uniform.value.set(...values);
};

let lawnApplier = null;
export function registerLawnLook(fn) { lawnApplier = fn; }

// Writes the packed look into every look uniform under root, with no rebuild
// and no recompile. Materials without the uniforms are left alone, so this is
// safe on any tier. Builders and the editor's live preview both call it.
export function applyYardLook(root, plan) {
  const look = siteLook(plan), lawn = lawnLookVector(look.lawn), water = waterLookVectors(look.water);
  const seen = new Set();
  root?.traverse?.(object => {
    for (const raw of [object.material].flat()) {
      const material = raw?.userData?.unlitSource || raw;
      if (!material || seen.has(material)) continue;
      seen.add(material);
      const data = material.userData || {};
      setVector(data.grassUniforms?.grassLook, lawn);
      for (const uniforms of [data.waterSurface, data.underwater]) {
        setVector(uniforms?.waterLookA, water.a);
        setVector(uniforms?.waterLookB, water.b);
      }
    }
  });
  lawnApplier?.(root, look.lawn);
  return look;
}
