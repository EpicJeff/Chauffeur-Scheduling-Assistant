import { porchRoofEdges, porchRoofFrame, rakeSides, alignedEndWall, endPorches } from './porch_beams.js';
import { isSupported, roofPoint, supportPoints } from './roof_supports.js';
import { buildingFootprint } from './twin_ground.js';
import { allPorches } from './gutter_presence.js';
import { postRef } from './porch_posts.js';
import { stairRef } from './porch_stairs.js';

export function unionStructureScopes(...scopes) {
  const present = scopes.filter(Boolean);
  if (!present.length) return null;
  return Object.fromEntries([
    ...['walls', 'rooms', 'floors', 'children', 'owners', 'roofs', 'porches'].map(name => [name, new Set(present.flatMap(s => [...s[name] || []]))]),
    ['foundation', present.some(s => s.foundation)],
    ['preview', present.some(s => s.preview)],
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

const bounds = points => points?.length ? [0, 1].map(axis => [
  Math.min(...points.map(p => p[axis])), Math.max(...points.map(p => p[axis])),
]) : null;
const overlaps = (a, b, pad = 0) => a && b && a.every(([lo, hi], axis) => lo <= b[axis][1] + pad && hi >= b[axis][0] - pad);
const validSection = s => !!s.id && s.rect?.length === 4 && s.rect.every(Number.isFinite) && Number.isFinite(s.plate);
const sectionBounds = s => !validSection(s) ? null : bounds((s.area || [[s.rect[0], s.rect[1]], [s.rect[2], s.rect[1]],
  [s.rect[2], s.rect[3]], [s.rect[0], s.rect[3]]]).map(p => roofPoint(s, p)));
const sectionReadBounds = (b, s) => {
  const box = sectionBounds(s);
  if (!box || !isSupported(s)) return box;
  const record = b.roofs?.find(r => r.id === (s.roof || s.id)) || s;
  // Authored post overrides may stand beyond the slab. The cold support
  // builder samples floors and walls there as well as at the roof footprint.
  const points = supportPoints(record);
  return points.length ? bounds([[box[0][0], box[1][0]], [box[0][1], box[1][1]], ...points.map(p => p.at)]) : box;
};

// Spatial read dependencies, evaluated in BOTH plans. Solid joins, high-edge
// growth (up to six feet), tucks and shared authored roofs form a closure.
// These are conservative read bounds, not a second geometry implementation.
function affectedRoofs(before, after, walls, rooms, porches) {
  const roofs = new Set(), sections = [before, after].flatMap(b => b.roof?.sections || []);
  const boxes = new Map(sections.map(s => [s, sectionBounds(s)]));
  // Compare the exact generator inputs for each section's porch additions.
  // This catches removed spans and short supplying walls in either plan,
  // without making an unrelated wall a closed-end dependency.
  const porchReads = b => {
    const rows = new Map();
    for (const row of porchRoofEdges(b, b.roof?.sections || [])) {
      if (!rows.has(row.section.id)) rows.set(row.section.id, []);
      rows.get(row.section.id).push(row);
    }
    return rows;
  };
  const oldPorches = porchReads(before), newPorches = porchReads(after);
  for (const id of new Set([...oldPorches.keys(), ...newPorches.keys()]))
    if (!same(oldPorches.get(id), newPorches.get(id))) {
      roofs.add(id);
      // Beams belong to the porch, even when the aligned wall or roof end
      // lies outside its spatial bounds. Keep owners from BOTH plans.
      for (const [b, rows] of [[before, oldPorches.get(id)], [after, newPorches.get(id)]])
        for (const {porch, owner} of rows || []) {
          const index = allPorches(b).indexOf(porch);
          porches.add(porch.id || (porch === b.porch ? 'porch' : `porch:${index}`));
          if (b.rooms?.includes(owner)) rooms.add(owner.id);
        }
    }
  const floorOutline = (b, l) => l?.outline?.length >= 3 ? l.outline
    : (b.walls || []).filter(w => w.level === l?.id && w.exterior).flatMap(w => [w.from, w.to]);
  for (const [b, other] of [[before, after], [after, before]]) {
    const wallReads = (b.walls || []).filter(w => walls.has(w.id)).map(w => {
      const l = b.levels.find(l => l.id === w.level);
      return {box: bounds([w.from, w.to]), thickness: w.thickness || .5,
        reach: l ? l.elevation + Math.max(w.height ?? l.ceiling, l.ceiling + 2) : -Infinity};
    });
    const roomReads = (b.rooms || []).filter(r => rooms.has(r.id)).map(r => bounds(r.polygon));
    const floorReads = b.levels.filter(l => !same(floorOutline(b, l), floorOutline(other, other.levels.find(p => p.id === l.id))))
      .map(l => ({elevation: l.elevation, box: bounds(floorOutline(b, l))}));
    for (const s of b.roof?.sections || []) {
      // Pents can exist over a walled gable without a porch. Use exactly the
      // generator's framed one-foot alignment and nearest supplying wall.
      if (Object.values(s.gable_ends || {}).includes('pent') && s.kind !== 'shed') {
        const framed = porchRoofFrame(b, s);
        // roofLevel in the generator uses the highest floor below the plate,
        // including tall gables outside the ordinary storey ceiling band.
        const ordered = [...b.levels].sort((a,b) => b.elevation - a.elevation);
        const level = b.levels.find(l => l.id === s.level) || ordered.find(l => l.elevation + .5 < s.plate) || ordered.at(-1);
        for (const side of rakeSides(s)) if (s.gable_ends?.[side] === 'pent') {
          const axis = side[0] === 'x' ? 0 : 1, other = 1 - axis;
          const wall = alignedEndWall(framed, level?.id, axis, s.rect[axis + (side[1] === '1' ? 2 : 0)], s.rect[other], s.rect[other + 2]);
          if (walls.has(wall?.id)) roofs.add(s.id);
        }
      }
      const box = sectionReadBounds(b, s), pad = (s.overhang || 0) + .6;
      if (wallReads.some(w => overlaps(w.box, box, pad + w.thickness) && (isSupported(s) || w.reach >= s.plate - .01))
          || isSupported(s) && roomReads.some(r => overlaps(r, box, pad))
          || floorReads.some(l => l.elevation >= s.plate && overlaps(l.box, box, pad))) roofs.add(s.id);
    }
  }
  let expanded;
  do {
    expanded = false;
    for (const s of sections) if (!roofs.has(s.id) && sections.some(other => roofs.has(other.id)
        && ((s.roof_group || s.roof || s.id) === (other.roof_group || other.roof || other.id)
          || overlaps(boxes.get(s), boxes.get(other), 6 + (s.overhang || 0) + (other.overhang || 0))))) {
      roofs.add(s.id); expanded = true;
    }
  } while (expanded);
  return roofs;
}

// During input, record only the ranges which can actually be stretched. Roof,
// porch and drainage read closure belongs to release, never a pointer frame.
export function structurePreview(before, after) {
  const walls = changedIds(before.walls || [], after.walls || []);
  const rooms = changedIds(before.rooms || [], after.rooms || []);
  if (!walls.size && !rooms.size) return null;
  return {walls, rooms, owners: new Set([...walls, ...rooms]), preview: true};
}

// Compute from the complete plan diff, never the editor's optional touched hint.
// Room boundaries also change the adjacent walls' mitres, caps and floor steps.
export function structurePatch(before, after, stretched = null) {
  const walls = new Set([...changedIds(before.walls || [], after.walls || []), ...stretched?.walls || []]);
  const rooms = new Set([...changedIds(before.rooms || [], after.rooms || []), ...stretched?.rooms || []]);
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
              Math.max(w.from[axis], w.to[axis]) >= lo - (w.thickness || .5) / 2
                && Math.min(w.from[axis], w.to[axis]) <= hi + (w.thickness || .5) / 2))) walls.add(w.id);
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
  const porches = new Set();
  const roofs = affectedRoofs(before, after, walls, rooms, porches);
  // Roof changes can recut every wall top and ceiling below their old/new
  // coverage. Complete wall profiles are also inputs to roof step faces and
  // supported-roof brackets. Never infer them from already stretched buffers.
  for (const b of [before, after]) for (const s of b.roof?.sections || []) if (roofs.has(s.id)) {
    const box = sectionReadBounds(b, s), pad = (s.overhang || 0) + .6;
    for (const w of b.walls || []) if (overlaps(bounds([w.from, w.to]), box, pad + (w.thickness || .5))) walls.add(w.id);
    for (const r of b.rooms || []) if (overlaps(bounds(r.polygon), box, pad)) rooms.add(r.id);
  }
  const highest = Math.max(...after.levels.filter(l => levels.has(l.id)).map(l => l.elevation));
  for (const r of after.rooms || []) if (after.levels.find(l => l.id === r.level)?.elevation < highest) rooms.add(r.id);
  const children = new Set();
  const owners = new Set([...walls, ...rooms, ...roofs, ...porches]);
  // Porch screens subtract exterior wall spans; posts sample roof/support
  // heights. Slabs, footings and flights read the matched room's floor and
  // outline (including legacy polygon matching). Read both plans so leaving
  // a former match also replaces the porch's now independently drawn slab.
  for (const b of [before, after]) for (const po of endPorches(b)) {
    const index = allPorches(b).indexOf(po);
    const id = po.id || (po === b.porch ? 'porch' : `porch:${index}`);
    const box = bounds([...(po.polygon || []), ...(po.columns || []).map(c => c.at)]);
    const matched = (b.rooms || []).some(r => rooms.has(r.id) && r.kind === 'porch'
      && (r.id === po.id || overlaps(bounds(r.polygon), box, .6)));
    if (porches.has(id) || matched || (b.walls || []).some(w => walls.has(w.id) && overlaps(bounds([w.from, w.to]), box, (w.thickness || .5) + .6))
        || (b.roof?.sections || []).some(s => roofs.has(s.id) && overlaps(sectionReadBounds(b, s), box, (s.overhang || 0) + .6))) {
      porches.add(id); owners.add(id);
      for (const [i] of (po.columns || []).entries()) owners.add(postRef(po, i));
      for (const [i] of (po.stairs || []).entries()) owners.add(stairRef(po, i));
      // The porch may share its owner with a room, or acquire/lose a legacy
      // polygon match. Emit those rooms too, not just the porch assembly.
      for (const r of b.rooms || []) if (r.kind === 'porch' && (r.id === po.id || overlaps(bounds(r.polygon), box, .6))) {
        rooms.add(r.id); owners.add(r.id);
      }
    }
  }
  for (const b of [before, after]) {
    for (const p of b.openings || []) if (walls.has(p.wall)) owners.add(p.id);
    for (const p of b.openings || []) if (roofs.has(p.section)) owners.add(p.id);
    const roofIds = new Set((b.roof?.sections || []).filter(s => roofs.has(s.id)).map(s => s.roof || s.id));
    for (const p of b.solar_zones || []) if (roofIds.has(p.roof)) owners.add(p.id);
    for (const p of [...b.items || [], ...b.anchors || [], ...b.fixtures || []])
      if (walls.has(p.host?.wall) || rooms.has(p.host?.floor ?? p.host?.ceiling) || roofIds.has(p.host?.roof)) {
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
  // and room coverage, which a structural patch does not regenerate. Roof
  // emission alone can pull unchanged upstairs rooms into the scope: those
  // do not change the stairwell's slabs or ceiling-coverage cuts.
  if (!fallback && [before, after].some(b => (b.stairs || []).some(stair => {
    if (stair.state === 'ghost' || stair.state === 'proposal') return false;
    const lower = b.levels.find(l => l.id === stair.level);
    if (!lower) return false;
    const upper = b.levels.find(l => l.id === stair.to_level)
      || b.levels.find(l => Math.abs(l.elevation - stair.rise_to) < 1e-5);
    const affected = new Set(b.levels.filter(l => l.elevation > lower.elevation && l.elevation <= stair.rise_to).map(l => l.id));
    affected.add(upper?.id ?? lower.id);
    return [...levels].some(id => affected.has(id))
      || (b.rooms || []).some(r => topologyRooms.has(r.id) && affected.has(r.level));
  }))) fallback = 'stairwell dependencies';
  if (!structureRoofsCovered(before, after, {roofs})) fallback = 'roof changes';
  if (!structurePorchesCovered(before, after, {porches})) fallback = 'porch configuration changes';
  if ([before, after].some(b => (b.roof?.sections || []).some(s => !validSection(s))
      || new Set((b.roof?.sections || []).map(s => s.id)).size !== (b.roof?.sections || []).length)) fallback = 'ambiguous roof ownership';
  for (const list of ['items', 'anchors', 'fixtures'])
    if ([...changedIds(before[list] || [], after[list] || [])].some(id => !children.has(id))) fallback = 'unscoped hosted changes';
  if ([before, after].some(b => [...b.walls || [], ...b.rooms || [], ...b.openings || [], ...b.items || [], ...b.anchors || [],
      ...b.roof?.sections || [], ...allPorches(b).flatMap(p => [p, ...p.columns || [], ...p.stairs || []]),
      ...(b.roofs || []).filter(r => b.roof?.sections?.some(s => roofs.has(s.id) && (s.roof || s.id) === r.id))]
      .some(p => (owners.has(p.id) || b.roof?.sections?.some(s => roofs.has(s.id) && s.roof === p.id)) && p.state === 'ghost'))) fallback = 'ghost geometry';
  // Legacy fixtures/lights infer their host from space rather than a model
  // host. Keep their established complete-generation behaviour.
  if ([before, after].some(b => b.lights?.length || b.fixtures?.some(f => !f.host))) fallback = 'implicit fixture hosts';
  return {walls, rooms, floors: levels, children, owners, roofs, porches, foundation, fallback};
}

// Wall/room answers carry attached roof edges (and supported-roof frames).
// Their old/new envelopes already close the cold read scope above. Accept
// those coordinates only for existing scoped owners; authored roof settings,
// additions/removals and changes outside that scope still require a rebuild.
export function structureRoofsCovered(before, after, scope) {
  const shape = record => record && Object.fromEntries(Object.entries(record)
    .filter(([k]) => !['area', 'rect', 'roof_frame'].includes(k))
    .map(([k, v]) => [k, k === 'edges' ? v.map(({wall_offset, wall_along_offset, ...edge}) => edge)
      : k === 'support' && v ? Object.fromEntries(Object.entries(v).filter(([name]) => name !== 'at')) : v]));
  const envelope = roof => roof && Object.fromEntries(Object.entries(roof).filter(([k]) => !['sections', 'choices'].includes(k)));
  if (!same(envelope(before.roof), envelope(after.roof))) return false;
  for (const name of ['sections', 'roofs']) {
    const list = b => name === 'sections' ? b.roof?.sections || [] : b.roofs || [];
    const old = new Map(list(before).map(r => [r.id, r])), fresh = new Map(list(after).map(r => [r.id, r]));
    for (const id of changedIds(list(before), list(after))) {
      if (!old.has(id) || !fresh.has(id) || !same(shape(old.get(id)), shape(fresh.get(id)))) return false;
      const sections = name === 'sections' ? [id] : [before, after].flatMap(b =>
        (b.roof?.sections || []).filter(s => (s.roof || s.id) === id).map(s => s.id));
      if (!sections.length || sections.some(id => !scope.roofs?.has(id))) return false;
    }
  }
  return true;
}

// A wall/room move can carry the porch polygon, posts and stair anchors.
// Their complete cold owners are in scope; authored assembly/shape changes
// still belong to the explicit porch editing paths.
export function structurePorchesCovered(before, after, scope) {
  const shape = p => p && Object.fromEntries(Object.entries(p).filter(([k]) => !['polygon', 'read_geometry'].includes(k))
    .map(([k, v]) => [k, ['columns', 'stairs'].includes(k) ? v.map(({at, ...piece}) => piece) : v]));
  for (const name of ['porch', 'porches', 'porches_detail']) {
    const list = b => name === 'porch' ? b[name] ? [b[name]] : [] : b[name] || [];
    const old = list(before), fresh = list(after);
    if (old.length !== fresh.length) return false;
    for (let i = 0; i < old.length; i++) if (!same(old[i], fresh[i])
        && (!scope.porches?.has(old[i].id || (name === 'porch' ? 'porch' : `porch:${i}`)) || !same(shape(old[i]), shape(fresh[i])))) return false;
  }
  return true;
}

// Drainage can read a distant mount or share an outlet across runs. If its
// cold placement changes outside the named roof owners, retain the building
// fallback rather than silently leaving an unscoped gutter/spout behind.
export function structureGuttersCovered(previous, next, before, after, scope) {
  const roofIds = new Set([before, after].flatMap(b => (b.roof?.sections || [])
    .filter(s => scope.roofs.has(s.id)).map(s => s.roof || s.id)));
  const rows = placement => {
    const runs = new Map((placement?.runs || []).map(r => [r.id, r]));
    return new Map([...(placement?.runs || []).map(run => [run.id, {row: run, building: run.building,
      segments: run.segments || []}]), ...(placement?.spouts || []).map(spout => [spout.id, {
        row: spout, building: runs.get(spout.run)?.building, segments: [spout.edge],
      }])]);
  };
  const old = rows(previous), fresh = rows(next);
  for (const id of new Set([...old.keys(), ...fresh.keys()])) {
    if (same(old.get(id)?.row, fresh.get(id)?.row)) continue;
    for (const value of [old.get(id), fresh.get(id)].filter(Boolean)) {
      if (value.building !== after.id || value.segments.some(s => !s || (s.roof != null
          ? !roofIds.has(s.roof) : !scope.porches?.has(s.porch)))) return false;
    }
  }
  return true;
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
  // Pent attachments are emitted only for scoped sections. Retain rain edges
  // belonging to other sections and remove an old attachment when it clears.
  surface.eaveAttachmentParts ||= new Map();
  for (const key of owners) {
    if (fresh.eaveAttachmentParts?.has(key)) surface.eaveAttachmentParts.set(key, fresh.eaveAttachmentParts.get(key));
    else surface.eaveAttachmentParts.delete(key);
  }
  surface.eaveAttachments = [...surface.eaveAttachmentParts.values()].sort((a,b) => a.section - b.section);
  // Envelope arrays are complete read context even in a scoped generation.
  for (const name of ['sections', 'positions', 'section', 'side', 'edge']) surface[name] = fresh[name];
}
