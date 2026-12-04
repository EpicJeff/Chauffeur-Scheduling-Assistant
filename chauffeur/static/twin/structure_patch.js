import { isSupported } from './roof_supports.js';
import { buildingFootprint } from './twin_ground.js';

export function unionStructureScopes(...scopes) {
  const present = scopes.filter(Boolean);
  if (!present.length) return null;
  return Object.fromEntries([
    ...['walls', 'rooms', 'floors', 'children', 'owners'].map(name => [name, new Set(present.flatMap(s => [...s[name]]))]),
    ['foundation', present.some(s => s.foundation)],
    ['fallback', present.find(s => s.fallback)?.fallback || null],
  ]);
}

const key = value => JSON.stringify(value, (_name, item) => item && typeof item === 'object' && !Array.isArray(item)
  ? Object.fromEntries(Object.keys(item).filter(k => k !== 'src').sort().map(k => [k, item[k]])) : item);
const same = (a, b) => key(a) === key(b);
const changedIds = (before, after) => {
  const old = new Map(before.map(p => [p.id, p]));
  const next = new Map(after.map(p => [p.id, p]));
  return new Set([...old.keys(), ...next.keys()].filter(id => !same(old.get(id), next.get(id))));
};

// Compute from the complete plan diff, never the editor's optional touched hint.
// Room boundaries also change the adjacent walls' mitres, caps and floor steps.
export function structurePatch(before, after) {
  const walls = changedIds(before.walls || [], after.walls || []);
  const changedWalls = new Set(walls);
  const rooms = changedIds(before.rooms || [], after.rooms || []);
  if (!walls.size && !rooms.size) return null;
  const levels = new Set();
  const changedJoints = changedIds(before.joints || [], after.joints || []);
  for (const id of changedIds(before.openings || [], after.openings || []))
    for (const b of [before, after]) {
      const opening = b.openings?.find(o => o.id === id);
      if (opening?.wall) walls.add(opening.wall);
    }
  for (const b of [before, after]) {
    for (const w of b.walls || []) if (w.joints?.some(id => changedJoints.has(id))) walls.add(w.id);
    for (const r of b.rooms || []) if (rooms.has(r.id)) {
      levels.add(r.level);
      // Interior wall tops depend on the rooms at both faces even when the
      // wall has its own joints. Conservatively include polygon bounds in
      // both plans so a changed ceiling or containment recuts those tops.
      const bounds = r.polygon?.length ? [0, 1].map(axis => [
        Math.min(...r.polygon.map(p => p[axis])), Math.max(...r.polygon.map(p => p[axis])),
      ]) : null;
      // Derived room.wall ids and joint loops cover both model representations.
      for (const w of b.walls || []) if (w.level === r.level &&
          (r.walls?.includes(w.id) || w.rooms?.includes(r.id) || w.joints?.some(id => r.joints?.includes(id))
            || !w.exterior && bounds && bounds.every(([lo, hi], axis) =>
              Math.max(w.from[axis], w.to[axis]) >= lo && Math.min(w.from[axis], w.to[axis]) <= hi))) walls.add(w.id);
      // Legacy plans have polygons but no topology. All walls of that level
      // can contribute to its floor/ceiling caps.
      if (!r.walls?.length && !r.joints?.length)
        for (const w of b.walls || []) if (w.level === r.level) walls.add(w.id);
    }
    for (const w of b.walls || []) if (walls.has(w.id)) {
      levels.add(w.level);
      for (const r of b.rooms || []) if (r.level === w.level &&
          (r.walls?.includes(w.id) || w.rooms?.includes(r.id) || r.joints?.some(id => w.joints?.includes(id)))) rooms.add(r.id);
    }
  }
  // A moved upper slab clips ceilings below it. Those rooms need exact ceiling
  // generation too, even if their own polygons did not change.
  const topologyRooms = new Set(rooms);
  const highest = Math.max(...after.levels.filter(l => levels.has(l.id)).map(l => l.elevation));
  for (const r of after.rooms || []) if (after.levels.find(l => l.id === r.level)?.elevation < highest) rooms.add(r.id);
  const children = new Set();
  const owners = new Set([...walls, ...rooms]);
  for (const b of [before, after]) {
    for (const p of b.openings || []) if (walls.has(p.wall)) owners.add(p.id);
    for (const p of [...b.items || [], ...b.anchors || [], ...b.fixtures || []])
      if (walls.has(p.host?.wall) || rooms.has(p.host?.floor ?? p.host?.ceiling)) {
        children.add(p.id); owners.add(p.id);
      }
  }
  const lowest = [...after.levels].sort((a, b) => a.elevation - b.elevation)[0];
  const foundation = levels.has(lowest?.id) || !same(buildingFootprint(before), buildingFootprint(after));
  if (foundation) owners.add('foundation');
  for (const id of levels) owners.add(`floor:${id}`);
  let fallback = null;
  if (!same(before.levels.map(({outline, footprint, ...l}) => l), after.levels.map(({outline, footprint, ...l}) => l))
      || !same(before.stairs, after.stairs)) fallback = 'level or stair changes';
  // Stair-owned ceilings and cut edges depend on the complete upper slabs
  // and room coverage, which a structural patch does not regenerate.
  if (!fallback && [before, after].some(b => (b.stairs || []).some(stair => {
    if (stair.state === 'ghost' || stair.state === 'proposal') return false;
    const lower = b.levels.find(l => l.id === stair.level);
    if (!lower) return false;
    const upper = b.levels.find(l => l.id === stair.to_level)
      || b.levels.find(l => Math.abs(l.elevation - stair.rise_to) < 1e-5);
    const affected = new Set(b.levels.filter(l => l.elevation > lower.elevation && l.elevation <= stair.rise_to).map(l => l.id));
    affected.add(upper?.id ?? lower.id);
    return [...levels].some(id => affected.has(id))
      || (b.rooms || []).some(r => rooms.has(r.id) && affected.has(r.level));
  }))) fallback = 'stairwell dependencies';
  if (!same(before.roof, after.roof) || !same(before.roofs, after.roofs)) fallback = 'roof changes';
  if (['porch', 'porches', 'porches_detail'].some(k => !same(before[k], after[k]))) fallback = 'porch dependencies';
  // Roof trim uses supporting walls, floor cutters and porch support geometry.
  // Until scoped roof patches exist, regenerate that building conservatively.
  const sections = [...before.roof?.sections || [], ...after.roof?.sections || []];
  // A low wall can supply thickness/siding to a closed porch end even when
  // its top never reaches the roof-wall cut threshold below.
  if (changedWalls.size && sections.some(s => Object.values(s.gable_ends || {}).some(v => v === 'closed' || v === 'pent')))
    fallback = 'gable end wall dependencies';
  if (sections.some(isSupported)) fallback = 'supported roof dependencies';
  for (const b of [before, after]) for (const w of b.walls || []) if (changedWalls.has(w.id)) {
    const l = b.levels.find(l => l.id === w.level);
    if (sections.some(s => l && l.elevation + Math.max(w.height ?? l.ceiling, l.ceiling + 2) >= s.plate - .01)) fallback = 'roof wall cuts';
  }
  for (const l of after.levels) if (!same(l.outline, before.levels.find(p => p.id === l.id)?.outline)
      && sections.some(s => l.elevation >= s.plate)) fallback = 'roof floor cuts';
  for (const list of ['items', 'anchors', 'fixtures'])
    if ([...changedIds(before[list] || [], after[list] || [])].some(id => !children.has(id))) fallback = 'unscoped hosted changes';
  if ([before, after].some(b => [...b.walls || [], ...b.rooms || [], ...b.openings || [], ...b.items || [], ...b.anchors || []]
      .some(p => owners.has(p.id) && p.state === 'ghost'))) fallback = 'ghost geometry';
  // Legacy fixtures/lights infer their host from space rather than a model
  // host. Keep their established complete-generation behaviour.
  if ([before, after].some(b => b.lights?.length || b.fixtures?.some(f => !f.host))) fallback = 'implicit fixture hosts';
  if ([before, after].some(b => b.rooms?.some(r => topologyRooms.has(r.id) && r.kind === 'porch'))) fallback = 'porch room dependencies';
  return {walls, rooms, floors: levels, children, owners, foundation, fallback};
}

// Contributions were captured before merging, in the same coordinate frame as
// the cold build. Retained owners keep their exact CPU surface arrays.
export function installPatchCover(surface, fresh, owners) {
  if (!surface?.coverParts || !fresh?.coverParts) throw new Error('Missing structural cover ownership');
  for (const key of owners) {
    if (fresh.coverParts.has(key)) surface.coverParts.set(key, fresh.coverParts.get(key));
    else surface.coverParts.delete(key);
  }
  surface.coverPositions = [...surface.coverParts.values()].flatMap(p => p.roof);
  surface.slabPositions = [...surface.coverParts.values()].flatMap(p => p.slab);
  surface.refreshPostCover = null;
}
