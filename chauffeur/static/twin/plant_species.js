// Household plant species: the shared range table and the keys every plant cache uses.
// services/twin_plants.py clean_options() gives the same answer as cleanOptions().
import table from './plant_options.js';

export const PLANT_FIELDS = table.fields;
export const PLANT_GROUPS = table.groups;
export const COST_WARN_RATIO = table.cost_warn_ratio;
const byPath = new Map(PLANT_FIELDS.map(field => [field.path, field]));

let catalogue = {};
export function setPlantSpecies(map) { catalogue = map || {}; }
export function plantSpeciesMap() { return catalogue; }

// Only planted, resolved species participate in bake identities and worker jobs.
export function plantSpeciesRevisions(plan, species = plantSpeciesMap()) {
  return Object.fromEntries((plan.site?.planting || []).filter(p => !p.asset?.startsWith('import-'))
    .map(p => plantSpecies(p, species)).filter(Boolean).map(record => [record.id, record.revision]));
}

function* leaves(value, prefix = '') {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    for (const [key, child] of Object.entries(value)) yield* leaves(child, `${prefix}${key}.`);
  } else yield [prefix.slice(0, -1), value];
}

// Validated nested options: numbers clamped into range, anything unknown throws.
export function cleanOptions(options) {
  if (!options || typeof options !== 'object' || Array.isArray(options)) throw new Error('Plant settings must be an object.');
  const result = {};
  for (let [path, value] of leaves(options)) {
    const field = byPath.get(path);
    if (!field) throw new Error(`Unknown plant setting: ${path}.`);
    if (field.enum) {
      if (!field.enum.includes(value)) throw new Error(`${field.label} must be one of ${field.enum.join(', ')}.`);
    } else if (field.color) {
      if (!Number.isInteger(value) || value < 0 || value > 0xFFFFFF) throw new Error(`${field.label} must be a colour from 0 to 16777215.`);
    } else if (field.bool) {
      if (typeof value !== 'boolean') throw new Error(`${field.label} must be true or false.`);
    } else {
      if (typeof value !== 'number' || !Number.isFinite(value)) throw new Error(`${field.label} must be a number.`);
      value = Math.min(field.max, Math.max(field.min, value));
      if (field.int) value = Math.round(value);
    }
    const parts = path.split('.'), last = parts.pop();
    let node = result;
    for (const key of parts) node = node[key] ||= {};
    node[last] = value;
  }
  return result;
}

// The species record a planting draws, or null when it has none or it is unknown
// (the planting then draws its base preset). `species` maps id -> record.
export function plantSpecies(piece, species) {
  return (piece?.species && species?.[piece.species]) || null;
}

// The one identity for a planting's look: species@revision, else the preset name.
// Plant, Low card, material and bake keys all use it so an edit rebuilds only its species.
export function plantLookKey(piece, species) {
  const record = plantSpecies(piece, species);
  return record ? `${record.id}@${record.revision}` : piece?.preset;
}
