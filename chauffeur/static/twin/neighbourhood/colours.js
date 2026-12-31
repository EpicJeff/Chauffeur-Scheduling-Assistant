import {ROOF_MATERIALS, WALL_MATERIALS} from './kit.js';
import {KIT_MATERIALS, UNTINTED_MATERIALS} from './types.js';

// Hand-picked colours for one street house (design revision 10). Pure: this
// module says which part of a house each drawn finish belongs to and what a
// pick does to it. The renderers (batch, low, plain) and the card share it.
export const PARTS = Object.freeze(['wall', 'wall2', 'trim', 'trim2', 'door', 'garage', 'roof']);
export const MATERIAL_PARTS = Object.freeze(['wall', 'roof']);
const unique = (keys, seen = new Set()) => Object.freeze(keys.filter(key => {
  const id = KIT_MATERIALS[key]; if (!id || seen.has(id)) return false; seen.add(id); return true;
}));
// Kit material keys, one per look (stucco and plaster draw the same).
export const MATERIAL_CHOICES = Object.freeze({wall: unique(WALL_MATERIALS), roof: unique(ROOF_MATERIALS)});
export const tintable = id => !UNTINTED_MATERIALS.includes(id);

const WALL_IDS = new Set(WALL_MATERIALS.map(key => KIT_MATERIALS[key]));
const ROOF_IDS = new Set(ROOF_MATERIALS.map(key => KIT_MATERIALS[key]));
const PAINT = 'painted_trim', MASONRY = /brick|stone/;
// A finish covering less than this is a leftover edge, not a part to choose.
const SMALL_FT2 = 10;

const plain = value => !!value && typeof value === 'object' && !Array.isArray(value);
// Reads a stored or fetched record. Anything unknown is left out, so one bad
// value never costs the street its houses. Returns null when nothing is picked.
export function cleanPicks(value) {
  const colours = {}, materials = {};
  if (plain(value?.colours)) for (const part of PARTS) {
    const hex = value.colours[part];
    if (typeof hex === 'string' && /^#[0-9a-f]{6}$/i.test(hex)) colours[part] = hex.toLowerCase();
  }
  if (plain(value?.materials)) for (const part of MATERIAL_PARTS)
    if (MATERIAL_CHOICES[part].includes(value.materials[part])) materials[part] = value.materials[part];
  return Object.keys(colours).length || Object.keys(materials).length ? {colours, materials} : null;
}

export function meshAreaFt2({position, index}) {
  let total = 0;
  for (let i = 0; i < index.length; i += 3) {
    const [a, b, c] = [index[i]*3, index[i+1]*3, index[i+2]*3];
    const u = [0, 1, 2].map(k => position[b+k] - position[a+k]), v = [0, 1, 2].map(k => position[c+k] - position[a+k]);
    total += Math.hypot(u[1]*v[2] - u[2]*v[1], u[2]*v[0] - u[0]*v[2], u[0]*v[1] - u[1]*v[0])/2;
  }
  return total/(.3048*.3048);
}

const accentOf = slot => slot.accent ? slot.accent.toLowerCase() : null;
const finishKey = slot => JSON.stringify([slot.id, accentOf(slot)]);

// rows: [{slot, area}] from the plan's light file, in its authored size, so
// every quality level splits a house into the same parts.
// Returns {parts, main, partOf(slot)}: `parts` are the ones the card offers,
// `main.wall`/`main.roof` the finish a material pick replaces ({id, accent}).
export function houseParts(rows) {
  const measure = list => {
    const groups = new Map();
    for (const {slot, area} of list) {
      const key = finishKey(slot), row = groups.get(key) || {key, id: slot.id, accent: accentOf(slot), area: 0, slots: new Set(), painted: !!slot.painted};
      row.area += area; row.slots.add(slot.slot); groups.set(key, row);
    }
    return [...groups.values()].sort((a, b) => b.area - a.area || a.key.localeCompare(b.key));
  };
  const solid = rows.filter(({slot}) => slot.slot !== 'glass' && !slot.naturalFloor);
  const walls = measure(solid.filter(({slot}) => slot.slot === 'cladding' && WALL_IDS.has(slot.id)));
  const wall = walls[0] || null;
  const wall2 = walls.slice(1).find(g => (tintable(g.id) || g.painted) && g.area >= SMALL_FT2) || null;
  const smallWalls = new Set(walls.slice(1).filter(g => g.area < SMALL_FT2 && g.id === wall.id).map(g => g.key));
  const roofs = measure(solid.filter(({slot}) => slot.slot === 'roof' && ROOF_IDS.has(slot.id))), roof = roofs[0] || null;
  // Paint is trim wherever it is, apart from foundations (concrete) and
  // colours only a porch has (steps and slabs).
  const paint = measure(solid.filter(({slot}) => slot.id === PAINT && ['trim', 'cladding', 'porch', 'roof'].includes(slot.slot)));
  const trim = paint[0] || null;
  const details = paint.slice(1).filter(g => g.area >= SMALL_FT2 && !(g.accent && [...g.slots].every(s => s === 'porch')));
  const smallTrim = new Set(paint.slice(1).filter(g => g.area < SMALL_FT2).map(g => g.key));
  const detailKeys = new Set(details.map(g => g.key));
  // A second door in the trim's fixed colour goes with the trim.
  const doors = measure(solid.filter(({slot}) => slot.slot === 'door' && slot.id === PAINT));
  const ownDoors = doors.filter(g => !(g.accent && g.accent === trim?.accent));
  const doorKeys = new Set((ownDoors.length ? ownDoors : doors).map(g => g.key));

  function partOf(slot) {
    if (slot.slot === 'glass' || slot.naturalFloor || slot.id === 'door_hardware') return null;
    // A full bake of a picked material names its part itself.
    if (PARTS.includes(slot.part)) return slot.part;
    const key = finishKey(slot), fixed = !!accentOf(slot);
    if (slot.slot === 'door') return doorKeys.has(key) ? 'door' : fixed ? 'trim' : 'door';
    if (slot.slot === 'garage') return 'garage';
    if (slot.id === PAINT) {
      if (slot.slot === 'foundation') return null;
      if (key === trim?.key || smallTrim.has(key)) return 'trim';
      return detailKeys.has(key) ? 'trim2' : fixed ? null : 'trim';
    }
    if (slot.slot === 'roof') return !ROOF_IDS.has(slot.id) || fixed && key !== roof?.key ? null : 'roof';
    if (WALL_IDS.has(slot.id)) {
      if (slot.slot === 'foundation' && MASONRY.test(slot.id)) return null;
      if (key === wall?.key || smallWalls.has(key)) return 'wall';
      return key === wall2?.key ? 'wall2' : fixed ? null : 'wall';
    }
    // Porch ceilings share the walls' automatic colour. Concrete and planks do not take a pick.
    return slot.id === 'beadboard' && !fixed ? 'wall' : null;
  }
  const parts = [wall && 'wall', wall2 && 'wall2', trim && 'trim', details.length && 'trim2', doors.length && 'door',
    solid.some(({slot}) => slot.slot === 'garage') && 'garage', roof && 'roof'].filter(Boolean);
  const main = g => g && {id: g.id, accent: g.accent, ...(g.painted ? {painted: true} : {})};
  return {parts, main: {wall: main(wall), roof: main(roof)}, partOf};
}

// What a pick does to one drawn finish: {id, colour}. `colour` null means the
// automatic colour. A material moves only the part's main finish; its colour
// also reaches the surfaces that share that part's automatic colour.
export function pickedFinish(slot, house, picks) {
  const automatic = {id: slot.id, colour: null}, part = picks ? house.partOf(slot) : null;
  if (!part) return automatic;
  const colours = picks.colours || {}, materials = picks.materials || {};
  const main = house.main[part], key = materials[part];
  const mainId = key ? KIT_MATERIALS[key] : main?.id;
  const isMain = !!main && (slot.part === part || slot.id === main.id && accentOf(slot) === main.accent);
  const id = key && isMain ? mainId : slot.id;
  // Brick keeps its own colour, and so does everything that would follow it,
  // unless the plan's owner painted that brick.
  const mainTints = !mainId || tintable(mainId) || main?.painted && mainId === main.id;
  if (MATERIAL_PARTS.includes(part) && !mainTints || !tintable(id) && !(slot.painted && id === slot.id)) return {id, colour: null};
  // An unpicked garage door without a fixed colour is painted like the trim.
  const colour = colours[part] ?? (part === 'garage' && !accentOf(slot) ? colours.trim : null) ?? null;
  return {id, colour};
}
