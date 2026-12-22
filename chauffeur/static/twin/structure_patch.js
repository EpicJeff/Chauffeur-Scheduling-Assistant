import { porchRoofEdges, porchRoofFrame, rakeSides, alignedEndWall, endPorches } from './porch_beams.js';
import { isSupported, roofPoint, supportPoints } from './roof_supports.js';
import { buildingFootprint } from './twin_ground.js';
import { allPorches } from './gutter_presence.js';
import { postRef } from './porch_posts.js';
import { stairRef } from './porch_stairs.js';
import { doorRef } from './porch_doors.js';
import { fireplaceRef } from './porch_fireplaces.js';
import { roofInStorey, joinedSections, dormerParentsMap } from './twin_roof.js';
import { porchGutterSections } from './twin_generator.js';
import { stairOpening } from './twin_ceilings.js';
import { stairFlights } from './stair_path.js';

export function unionStructureScopes(...scopes) {
  const present = scopes.filter(Boolean);
  if (!present.length) return null;
  return Object.fromEntries([
    ...['walls', 'rooms', 'floors', 'children', 'owners', 'roofs', 'porches'].map(name => [name, new Set(present.flatMap(s => [...s[name] || []]))]),
    ['foundation', present.some(s => s.foundation)],
    ['preview', present.some(s => s.preview)],
    ['allowFollow', present.some(s => s.allowFollow)],
    ['childrenOnly', present.every(s => s.childrenOnly)],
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
// Clip in the opening's own frame, so a rotated stair cannot pick up a
// distant upper wall through an oversized world-axis bounding rectangle.
function nearOpening(opening, points, pad) {
  if (!points?.length || points.some(p => !p)) return false;
  const a = opening[0], b = opening[1], size = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const x = (b[0] - a[0]) / size, y = (b[1] - a[1]) / size;
  const local = p => [(p[0] - a[0]) * x + (p[1] - a[1]) * y, -(p[0] - a[0]) * y + (p[1] - a[1]) * x];
  const box = bounds(opening.map(local)).map(([lo, hi]) => [lo - pad, hi + pad]);
  const poly = points.map(local);
  for (let i = 0; i < poly.length - (poly.length === 2 ? 1 : 0); i++) {
    const p = poly[i], q = poly[(i + 1) % poly.length];
    let lo = 0, hi = 1;
    for (let axis = 0; axis < 2; axis++) {
      const delta = q[axis] - p[axis], [min, max] = box[axis];
      if (Math.abs(delta) < 1e-10) { if (p[axis] < min || p[axis] > max) hi = -1; }
      else { const t0 = (min - p[axis]) / delta, t1 = (max - p[axis]) / delta;
        lo = Math.max(lo, Math.min(t0, t1)); hi = Math.min(hi, Math.max(t0, t1)); }
    }
    if (lo <= hi + 1e-9) return true;
  }
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const p = poly[i], q = poly[j];
    if ((p[1] > 0) !== (q[1] > 0) && 0 < (q[0] - p[0]) * -p[1] / (q[1] - p[1]) + p[0]) inside = !inside;
  }
  return points.length > 2 && inside;
}
// Auto railings read near-parallel walls on any storey. Clip the wall segment
// to the flight's expanded plan rectangle, in flight coordinates (rotation
// must not turn a distant wall into a dependency through world-axis bounds).
function railingReadsWall(b, stair, wall) {
  if (!stair.from || !stair.to || !wall.from || !wall.to || ['ghost', 'proposal'].includes(wall.state) || wall.kind === 'separator') return false;
  if (stair.path?.length >= 3) {
    const resolved=stairFlights(stair,b.levels.find(l=>l.id===stair.level)?.elevation||0);
    if(!resolved)return false;
    if(resolved.flights.some(f=>railingReadsWall(b,{...stair,path:null,from:f.from,to:f.to,risers:f.risers},wall)))return true;
    return resolved.landings.some(l=>l.polygon.some((a,i)=>railingReadsWall(b,{...stair,path:null,
      from:a,to:l.polygon[(i+1)%l.polygon.length],width:0,risers:1},wall)));
  }
  const level = b.levels.find(l => l.id === wall.level);
  if (!level || ['ghost', 'proposal'].includes(level.state)) return false;
  const dx = stair.to[0] - stair.from[0], dy = stair.to[1] - stair.from[1], length = Math.hypot(dx, dy);
  const wx = wall.to[0] - wall.from[0], wy = wall.to[1] - wall.from[1], size = Math.hypot(wx, wy);
  if (!(length > 0 && size > 0 && stair.risers > 0)
      || Math.abs((wx * dx + wy * dy) / (size * length)) < Math.cos(Math.PI / 18) - 1e-10) return false;
  const local = p => [((p[0] - stair.from[0]) * dx + (p[1] - stair.from[1]) * dy) / length,
    (-(p[0] - stair.from[0]) * dy + (p[1] - stair.from[1]) * dx) / length];
  const a = local(wall.from), z = local(wall.to), pad = (wall.thickness || 0) / 2 + 4 / 12;
  const box = [[-pad, length + pad], [-stair.width / 2 - pad, stair.width / 2 + pad]];
  let lo = 0, hi = 1;
  for (let axis = 0; axis < 2; axis++) {
    const delta = z[axis] - a[axis], [min, max] = box[axis];
    if (Math.abs(delta) < 1e-10) { if (a[axis] < min - 1e-9 || a[axis] > max + 1e-9) return false; }
    else {
      const first = (min - a[axis]) / delta, last = (max - a[axis]) / delta;
      lo = Math.max(lo, Math.min(first, last)); hi = Math.min(hi, Math.max(first, last));
      if (lo > hi + 1e-9) return false;
    }
  }
  return true;
}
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

const porchId = (b, p) => p.id || (p === b.porch ? 'porch' : `porch:${endPorches(b).indexOf(p)}`);
const roofUnit = s => s.roof_group || s.roof || s.id;
const maxOverhang = s => Math.max(s.overhang || 0, ...(s.edges || []).map(e => e.overhang_ft || 0));
const EXPLICIT_ROOF_FIELDS = new Set(['kind', 'pitch', 'pitch_source', 'pitches', 'plate', 'overhang', 'ridge', 'low_side', 'ends', 'gable_ends']);
const ROOF_FORM_FIELDS = new Set(['kind', 'pitch', 'pitch_source', 'pitches', 'plate', 'overhang', 'ridge', 'low_side', 'ends']);
const ITEM_DEFORMABLE = new Set(['host', 'position', 'offset']);
const OBJECT_PATCH_FIELDS = new Set(['scale', 'rotation', 'scale_axes', 'mirror_x', 'mirror_y', 'host', 'position', 'offset']);
const stripFields = (record, fields) => record && Object.fromEntries(Object.entries(record).filter(([k]) => !fields.has(k)));
// Authored roofs and the legs of a wraparound porch are indivisible units.
// Use both snapshots so a changed association cannot strand an old section.
function expandRoofUnits(sections, roofs) {
  let changed;
  do {
    changed = false;
    const units = new Set(sections.filter(s => roofs.has(s.id)).map(roofUnit));
    for (const s of sections) if (!roofs.has(s.id) && units.has(roofUnit(s))) {
      roofs.add(s.id); changed = true;
    }
  } while (changed);
  return roofs;
}

// Close roof sections over roof units, dormers, extensions, joins, tucks and
// touched lower roofs in BOTH snapshots. One helper serves wall and roof edits.
function closeRoofSections(before, after, roofs) {
  const sections = [before, after].flatMap(b => b.roof?.sections || []);
  const boxes = new Map(sections.map(s => [s, sectionBounds(s)]));
  let expanded;
  do {
    expanded = false;
    const beforeSize = roofs.size;
    expandRoofUnits(sections, roofs);
    if (roofs.size !== beforeSize) expanded = true;
    for (const b of [before, after]) {
      const bSections = b.roof?.sections || [];
      const roofIds = new Set(bSections.filter(s => roofs.has(s.id)).map(s => s.roof || s.id));
      for (const d of b.dormers || []) if (roofIds.has(d.roof) && bSections.some(s => s.id === d.id) && !roofs.has(d.id)) {
        roofs.add(d.id); expanded = true;
      }
      for (const ext of b.roof?.extensions || []) if (roofs.has(ext.section) && bSections.some(s => s.id === ext.id) && !roofs.has(ext.id)) {
        roofs.add(ext.id); expanded = true;
      }
      for (const s of bSections) if (s.dormer_of && !roofs.has(s.id)) {
        const dBox = bounds([[s.dormer_of[0], s.dormer_of[1]], [s.dormer_of[2], s.dormer_of[3]]]);
        if (bSections.some(other => roofs.has(other.id) && overlaps(dBox, boxes.get(other), .01))) {
          roofs.add(s.id); expanded = true;
        }
      }
    }
    for (const s of sections) if (!roofs.has(s.id) && sections.some(other => roofs.has(other.id)
        && overlaps(boxes.get(s), boxes.get(other), 6 + maxOverhang(s) + maxOverhang(other)))) {
      roofs.add(s.id); expanded = true;
    }
  } while (expanded);
  return roofs;
}

// Exterior walls aligned with a gable end may own part of that gable fill.
function gableEndWalls(b, section, gable) {
  if (!section || !validSection(section)) return [];
  const axis = section.ridge === 'y' ? 1 : 0, other = 1 - axis;
  const end = section.rect[axis + (gable === 'front' ? 0 : 2)];
  return (b.walls || []).filter(w => w.kind !== 'separator'
    && Math.abs(w.from[axis] - end) <= (w.thickness || .5) + .6
    && Math.abs(w.to[axis] - end) <= (w.thickness || .5) + .6
    && Math.max(w.from[other], w.to[other]) > section.rect[other] - .6
    && Math.min(w.from[other], w.to[other]) < section.rect[other + 2] + .6).map(w => w.id);
}

// A wraparound leg's pitch/eaves are authored on its record and mirrored into
// section edges. These edits keep the footprint/association fixed; emit the
// whole group and its porch readers through the existing cold patch builders.
function porchRoofShape(building, record) {
  if (!record?.roof_group || record.kind && record.kind !== 'shed'
      || !endPorches(building).some(p => porchId(building, p) === record.roof_group)) return record;
  const sections = (building.roof?.sections || []).filter(s => s.id === record.id || s.roof === record.id);
  if (!sections.length || sections.some(s => s.kind !== 'shed' || s.roof_group !== record.roof_group)) return record;
  const shape = {...Object.fromEntries(Object.entries(record).filter(([k]) =>
    !['pitch', 'pitch_source', 'overhang', 'derived_overhangs'].includes(k))), kind: 'shed',
    edges: record.edges?.map(({pitch, overhang_ft, ...edge}) => edge)};
  // to_sections omits flat-section edges when only these mirrored fields
  // remain. Compare that same shape when an overhang reaches zero; authored
  // record edges still participate in structureRoofsCovered below.
  const known = ['setting', 'wall', 'wall_offset', 'gutter', 'downspouts', 'gutter_ack'];
  if (record.rect && (!shape.edges || shape.edges.every(edge => Object.keys(edge).every(k => known.includes(k))))) delete shape.edges;
  return shape;
}

function changedPorches(before, after, roomChanges) {
  // Minting the deterministic legacy ids changes no rendered owner or shape.
  const rows = b => endPorches(b).map(p => ({...p, id: porchId(b, p),
    ...(p.columns ? {columns: p.columns.map((c, i) => ({...c, id: postRef(p, i)}))} : {}),
    ...(p.stairs ? {stairs: p.stairs.map((s, i) => ({...s, id: stairRef(p, i)}))} : {}),
    ...(p.doors ? {doors: p.doors.map((d, i) => ({...d, id: doorRef(p, i)}))} : {}),
    ...(p.fireplaces ? {fireplaces: p.fireplaces.map((f, i) => ({...f, id: fireplaceRef(p, i)}))} : {})}));
  const ids = changedIds(rows(before), rows(after));
  for (const id of roomChanges)
    if ([before, after].some(b => b.rooms?.some(r => r.id === id && r.kind === 'porch'))) ids.add(id);
  return ids;
}

// Include both footprint/support reads and the generator's exact edge matches
// (its one-foot tolerance and rotated frames). Cache once per snapshot.
function porchRoofRelations(b) {
  const relations = new Map();
  for (const p of endPorches(b)) {
    const level = b.levels.find(l => l.id === (b.rooms?.find(r => r.id === p.id)?.level || p.level)) || b.levels[0];
    relations.set(porchId(b, p), new Set((b.roof?.sections || []).filter(s =>
      (s.level ? s.level === level?.id : level && roofInStorey(s, level))
      && overlaps(sectionReadBounds(b, s), bounds(p.polygon), s.overhang || 0)).map(s => s.id)));
  }
  for (const row of porchRoofEdges(b, b.roof?.sections || []))
    relations.get(porchId(b, row.porch)).add(row.section.id);
  return relations;
}

function porchRoofs(before, after, porches, rooms, relations) {
  const roofs = new Set(), sections = [before, after].flatMap(b => b.roof?.sections || []);
  for (const b of [before, after]) for (const p of endPorches(b)) if (porches.has(porchId(b, p))) {
    const room = b.rooms?.find(r => r.id === p.id && r.kind === 'porch');
    if (room) rooms.add(room.id);
    for (const id of relations.get(b).get(porchId(b, p))) roofs.add(id);
  }
  return expandRoofUnits(sections, roofs);
}

function closePorchRoofs(before, after, porches, rooms, roofs, relations) {
  let size;
  do {
    size = porches.size + roofs.size;
    for (const b of [before, after]) for (const [id, sections] of relations.get(b))
      if ([...sections].some(id => roofs.has(id))) porches.add(id);
    for (const id of porchRoofs(before, after, porches, rooms, relations)) roofs.add(id);
  } while (size !== porches.size + roofs.size);
}

// Spatial read dependencies, evaluated in BOTH plans. Solid joins, high-edge
// growth (up to six feet), tucks and shared authored roofs form a closure.
// These are conservative read bounds, not a second geometry implementation.
function affectedRoofs(before, after, walls, rooms, porches, roofs = new Set()) {
  const sections = [before, after].flatMap(b => b.roof?.sections || []);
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
          porches.add(porchId(b, porch));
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
    const dormers = dormerParentsMap(b.roof?.sections || []);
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
          || (isSupported(s) || dormers?.has(s)) && roomReads.some(r => overlaps(r, box, pad))
          || floorReads.some(l => l.elevation >= s.plate && overlaps(l.box, box, pad))) roofs.add(s.id);
    }
  }
  return closeRoofSections(before, after, roofs);
}

// During input, record only the ranges which can actually be stretched. Roof,
// porch and drainage read closure belongs to release, never a pointer frame.
export function structurePreview(before, after) {
  const walls = changedIds(before.walls || [], after.walls || []);
  const rooms = changedIds(before.rooms || [], after.rooms || []);
  const porches = changedPorches(before, after, rooms);
  const roofs = new Set([...changedIds(before.roof?.sections || [], after.roof?.sections || [])].filter(id => {
    const a = before.roof?.sections?.find(s => s.id === id), b = after.roof?.sections?.find(s => s.id === id);
    return a && b && [...EXPLICIT_ROOF_FIELDS].some(k => !same(a[k], b[k]));
  }));
  if (!walls.size && !rooms.size && !porches.size && !roofs.size) return null;
  return {walls, rooms, porches, roofs, owners: new Set([...walls, ...rooms, ...porches, ...roofs]), preview: true};
}

// A lamp hung on a piece is seated on that piece's drawn face, and its light is signed with that seat. A
// deform carries the old seat along, so such a lamp may only move through generation.
export const pieceLamp = item => item?.object_kind === 'lamp' && !!item.host?.piece;
const itemById = (b, id) => b.items?.find(p => p.id === id);

// Compute from the complete plan diff, never the editor's optional touched hint.
// Room boundaries also change the adjacent walls' mitres, caps and floor steps.
// `unseated` names piece-hung lamps a preview has already deformed: they need a seat even in an equal plan.
export function structurePatch(before, after, stretched = null, unseated = null) {
  const walls = new Set([...changedIds(before.walls || [], after.walls || []), ...stretched?.walls || []]);
  const changedRuns = changedIds(before.runs || [], after.runs || []);
  const changedFireplaces = changedIds(before.fireplaces || [], after.fireplaces || []);
  // A flush insert's virtual opening belongs to its host wall. Read both
  // plans so moving/deleting one also closes the former wall opening.
  for (const b of [before, after]) for (const fp of b.fireplaces || [])
    if (changedFireplaces.has(fp.id) && fp.host?.wall) walls.add(fp.host.wall);
  const roomChanges = changedIds(before.rooms || [], after.rooms || []);
  const rooms = new Set([...roomChanges, ...stretched?.rooms || []]);
  // A room-owned beam switch changes the porch assembly, not room topology.
  // Avoid pulling shared house walls and their unrelated rooms into that edit.
  const roomShape = r => r && Object.fromEntries(Object.entries(r).filter(([k]) => k !== 'porch_beam'));
  for (const id of rooms) {
    const a = before.rooms?.find(r => r.id === id), b = after.rooms?.find(r => r.id === id);
    if (a?.kind === 'porch' && b?.kind === 'porch' && !same(a, b) && same(roomShape(a), roomShape(b))) rooms.delete(id);
  }
  const porches = new Set([...changedPorches(before, after, roomChanges), ...stretched?.porches || []]);
  const sectionChanges = changedIds(before.roof?.sections || [], after.roof?.sections || []);
  const roofRecordChanges = changedIds(before.roofs || [], after.roofs || []);
  const roofs = new Set([...stretched?.roofs || []]);
  let explicitRoofEdit = !!stretched?.roofs?.size;
  for (const id of sectionChanges) {
    const a = before.roof?.sections?.find(s => s.id === id), b = after.roof?.sections?.find(s => s.id === id);
    if (!a || !b) continue;
    if ([...ROOF_FORM_FIELDS].some(k => !same(a[k], b[k]))) { roofs.add(id); explicitRoofEdit = true; }
    else if (!same(a.gable_ends, b.gable_ends) || same(porchRoofShape(before, a), porchRoofShape(after, b))) roofs.add(id);
  }
  const roofEdgeCore = edges => edges?.map(({setting, pitch, ...rest}) => rest);
  for (const id of roofRecordChanges) {
    const a = before.roofs?.find(r => r.id === id), b = after.roofs?.find(r => r.id === id);
    if (!a || !b) continue;
    const formChanged = [...ROOF_FORM_FIELDS].some(k => !same(a[k], b[k]))
      || !same(a.edges, b.edges) && same(roofEdgeCore(a.edges), roofEdgeCore(b.edges));
    const gableOnly = !formChanged && !same(a.gable_ends, b.gable_ends);
    if (formChanged || gableOnly) {
      for (const src of [before, after])
        for (const s of src.roof?.sections || []) if ((s.roof || s.id) === id) roofs.add(s.id);
      if (formChanged) explicitRoofEdit = true;
    }
  }
  const hasRoofGeometryChanges = () => [...roofs].some(id => {
    const a = before.roof?.sections?.find(s => s.id === id), b = after.roof?.sections?.find(s => s.id === id);
    if (!a || !b) return false;
    const shape = s => Object.fromEntries(Object.entries(s).filter(([k]) => k !== 'gable_ends'));
    return !same(shape(a), shape(b));
  });
  const changedOpenings = changedIds(before.openings || [], after.openings || []);
  const gableOpeningWalls = new Set();
  for (const id of changedOpenings) for (const b of [before, after]) {
    const o = b.openings?.find(p => p.id === id);
    if (!o || !(o.section || o.gable)) continue;
    if (o.section && b.roof?.sections?.some(s => s.id === o.section)) {
      roofs.add(o.section);
      const section = b.roof.sections.find(s => s.id === o.section);
      // Its window hole also belongs to the room's inward dormer wall.
      // Close over the parent and rooms instead of replacing only the gable.
      if(dormerParentsMap(b.roof.sections)?.has(section))explicitRoofEdit=true;
      for (const wid of gableEndWalls(b, section, o.gable)) gableOpeningWalls.add(wid);
    }
  }
  if (!walls.size && !rooms.size && !porches.size && !roofs.size && !changedRuns.size) {
    // Hosted child records can be generated alone using the live host meshes.
    // Non-deformable hosted object transforms (scale, rotation, scale_axes,
    // mirror) patch only their own item/anchor owners without rebuilding.
    const children = new Set(unseated || []);
    const seating = !!children.size || [...changedIds(before.items || [], after.items || [])]
      .some(id => pieceLamp(itemById(before, id)) || pieceLamp(itemById(after, id)));
    let eligible = true;
    for (const list of ['items', 'anchors']) {
      for (const id of changedIds(before[list] || [], after[list] || [])) {
        const a = before[list]?.find(p => p.id === id), b = after[list]?.find(p => p.id === id);
        if (list==='items' && (a?.host?.piece || b?.host?.piece) && !a?.device && !b?.device) {children.add(id);continue;}
        // A plain move keeps its fast deform, unless a piece-hung lamp moves in the same edit: one
        // settle takes one path per building, so the whole set is then generated.
        if (!a || !b || a.device || b.device || a.state === 'ghost' || b.state === 'ghost'
            || !seating && same(stripFields(a, ITEM_DEFORMABLE), stripFields(b, ITEM_DEFORMABLE))
            || !same(stripFields(a, OBJECT_PATCH_FIELDS), stripFields(b, OBJECT_PATCH_FIELDS))) {
          eligible = false; break;
        }
        children.add(id);
      }
      if (!eligible) break;
    }
    if (eligible && children.size && !changedOpenings.size
        && !changedIds(before.fixtures || [], after.fixtures || []).size
        && !sectionChanges.size && !roofRecordChanges.size) {
      const pieceOnly=[...children].every(id=>[before,after].some(b=>b.items?.some(i=>i.id===id&&i.host?.piece)));
      const fallback = !pieceOnly && [before, after].some(b => b.lights?.length || b.fixtures?.some(f => !f.host))
        ? 'implicit fixture hosts' : null;
      return {walls: new Set(), rooms: new Set(), floors: new Set(), children, owners: new Set(children),
        roofs: new Set(), porches: new Set(), foundation: false, fallback, allowFollow: false, childrenOnly: true};
    }
    // No child patch covers this set, and a deform would keep the old seat: rebuild.
    return seating ? unionStructureScopes({fallback: 'hung lamp seat'}) : null;
  }
  const topologyChanged = walls.size || rooms.size;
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
  const relations = new Map([before, after].map(b => [b, porchRoofRelations(b)]));
  for (const id of porchRoofs(before, after, porches, rooms, relations)) roofs.add(id);
  expandRoofUnits([before, after].flatMap(b => b.roof?.sections || []), roofs);
  if (topologyChanged || hasRoofGeometryChanges()) affectedRoofs(before, after, walls, rooms, porches, roofs);
  if (explicitRoofEdit || hasRoofGeometryChanges()) {
    let size;
    do {
      size = roofs.size + porches.size;
      closeRoofSections(before, after, roofs);
      closePorchRoofs(before, after, porches, rooms, roofs, relations);
    } while (size !== roofs.size + porches.size);
  } else {
    closePorchRoofs(before, after, porches, rooms, roofs, relations);
  }
  // Closure includes roof envelopes followed by topology edits.
  const roofGeometryChanged = hasRoofGeometryChanges();
  // Roof changes can recut every wall top and ceiling below their old/new
  // coverage. Complete wall profiles are also inputs to roof step faces and
  // supported-roof brackets. Never infer them from already stretched buffers.
  for (const b of [before, after]) for (const s of b.roof?.sections || []) if ((topologyChanged || explicitRoofEdit || roofGeometryChanged) && roofs.has(s.id)) {
    const box = sectionReadBounds(b, s), pad = maxOverhang(s) + .6;
    for (const w of b.walls || []) if (overlaps(bounds([w.from, w.to]), box, pad + (w.thickness || .5))) walls.add(w.id);
    for (const r of b.rooms || []) if (overlaps(bounds(r.polygon), box, pad)) rooms.add(r.id);
  }
  const highest = Math.max(...after.levels.filter(l => levels.has(l.id)).map(l => l.elevation));
  for (const r of after.rooms || []) if (after.levels.find(l => l.id === r.level)?.elevation < highest) rooms.add(r.id);
  for (const wid of gableOpeningWalls) walls.add(wid);
  const children = new Set();
  const owners = new Set([...walls, ...rooms, ...roofs, ...porches]);
  // A cut/head storey reads the complete slab and room ceiling coverage.
  // The stair body, rails, soffit and cut-edge finishes share one cold owner.
  // Read both snapshots so a room leaving the opening cannot strand a finish.
  const topologyLevels = new Set(levels);
  for (const b of [before, after]) for (const [index, stair] of (b.stairs || []).entries()) {
    if (stair.state === 'ghost' || stair.state === 'proposal') continue;
    const lower = b.levels.find(l => l.id === stair.level);
    if (!lower) continue;
    const upper = b.levels.find(l => l.id === stair.to_level)
      || b.levels.find(l => Math.abs(l.elevation - stair.rise_to) < 1e-5);
    const affected = new Set(b.levels.filter(l => l.elevation > lower.elevation && l.elevation <= stair.rise_to).map(l => l.id));
    affected.add(upper?.id ?? lower.id);
    const higherSlabs = new Set(stair.ceiling !== 'sloped' || !upper
      ? b.levels.filter(l => l.elevation > Math.max(upper?.elevation ?? lower.elevation, stair.rise_to)).map(l => l.id) : []);
    const touchesStorey = [...topologyLevels].some(id => affected.has(id) || higherSlabs.has(id))
      || (b.rooms || []).some(r => topologyRooms.has(r.id) && (affected.has(r.level) || higherSlabs.has(r.level)));
    const touchesRoof = (explicitRoofEdit || roofGeometryChanged) && stair.from && stair.to
      && (b.roof?.sections || []).some(s => roofs.has(s.id)
        && overlaps(bounds(stair.path?.length >= 3 ? stair.path : [stair.from, stair.to]), sectionReadBounds(b, s), (stair.width || 3) / 2 + 1 + maxOverhang(s)));
    const touchesRailing = stair.railing && [stair.railing.left ?? 'auto', stair.railing.right ?? 'auto'].includes('auto')
      && (b.walls || []).some(w => walls.has(w.id) && railingReadsWall(b, stair, w));
    const guardUpper = stair.railing?.guard === true && stair.from && stair.to
      && b.levels.find(l => l.elevation === stair.rise_to && !['ghost', 'proposal'].includes(l.state));
    const opening = guardUpper && stairOpening(stair, 0, {start: lower.elevation, elevation: guardUpper.elevation});
    const touchesGuard = opening?.length && (
      (b.walls || []).some(w => {
        if (!walls.has(w.id) || ['ghost', 'proposal'].includes(w.state) || w.kind === 'separator') return false;
        const level = b.levels.find(l => l.id === w.level), height = guardUpper.elevation + 3;
        return level && !['ghost', 'proposal'].includes(level.state) && level.elevation <= height
          && height <= level.elevation + (w.height || level.ceiling || 8)
          && nearOpening(opening, [w.from, w.to], (w.thickness || 0) / 2 + 4 / 12);
      })
      || (b.rooms || []).some(r => rooms.has(r.id) && r.level === guardUpper.id && nearOpening(opening, r.polygon, .5)));
    if (!touchesStorey && !touchesRoof && !touchesRailing && !touchesGuard) continue;
    owners.add(stair.id || `stair:${index}`);
    affected.add(lower.id);
    for (const id of affected) if (id != null) { levels.add(id); owners.add(`floor:${id}`); }
    for (const r of b.rooms || []) if (affected.has(r.level)) { rooms.add(r.id); owners.add(r.id); }
  }
  // Register edge-matched porches before collecting their child owners below.
  for (const b of [before, after]) for (const row of porchRoofEdges(b, b.roof?.sections || []))
    if (roofs.has(row.section.id)) {
      const id = porchId(b, row.porch); porches.add(id); owners.add(id);
      if (b.rooms?.includes(row.owner)) { rooms.add(row.owner.id); owners.add(row.owner.id); }
      if (row.wall) { walls.add(row.wall.id); owners.add(row.wall.id); }
    }
  // Porch sides (screens and railings) subtract exterior wall spans and read
  // porch beams/roof heights; posts sample roof/support heights. Slabs,
  // footings and flights read the matched room's floor and outline (including
  // legacy polygon matching). Read both plans so leaving a former match also
  // replaces the porch's now independently drawn slab.
  for (const b of [before, after]) for (const po of endPorches(b)) {
    const id = porchId(b, po);
    // A post reads every roof face over its square, including when its centre
    // is outside the eave. Read old AND new squares on roof edits as well.
    const box = bounds([...(po.polygon || []), ...(po.columns || []).flatMap(c => {
      const h=(c.size || 0)/2;
      return [[c.at[0]-h,c.at[1]-h],[c.at[0]+h,c.at[1]+h]];
    })]);
    const matched = (b.rooms || []).some(r => rooms.has(r.id) && r.kind === 'porch'
      && (r.id === po.id || overlaps(bounds(r.polygon), box, .6)));
    if (porches.has(id) || matched || (b.walls || []).some(w => walls.has(w.id) && overlaps(bounds([w.from, w.to]), box, (w.thickness || .5) + .6))
        || (b.roof?.sections || []).some(s => roofs.has(s.id) && overlaps(sectionReadBounds(b, s), box, (s.overhang || 0) + .6))) {
      porches.add(id); owners.add(id);
      for (const [i] of (po.columns || []).entries()) owners.add(postRef(po, i));
      for (const [i] of (po.stairs || []).entries()) owners.add(stairRef(po, i));
      for (const [i] of (po.doors || []).entries()) owners.add(doorRef(po, i));
      for (const [i] of (po.fireplaces || []).entries()) owners.add(fireplaceRef(po, i));
      // The porch may share its owner with a room, or acquire/lose a legacy
      // polygon match. Emit those rooms too, not just the porch assembly.
      for (const r of b.rooms || []) if (r.kind === 'porch' && (r.id === po.id || overlaps(bounds(r.polygon), box, .6))) {
        rooms.add(r.id); owners.add(r.id);
      }
    }
  }
  for (const b of [before, after]) {
    for (const run of b.runs || []) {
      const wall=b.walls?.find(w=>w.id===run.host?.wall);
      const room=b.rooms?.find(r=>r.id===run.host?.floor);
      const levelId=wall?.level??room?.level;
      if(changedRuns.size||roofs.size||(b.walls||[]).some(w=>walls.has(w.id)&&w.level===levelId)
        ||(b.rooms||[]).some(r=>rooms.has(r.id)&&r.level===levelId))owners.add(run.id);
    }
    for (const fp of b.fireplaces || []) {
      const wall = b.walls?.find(w => w.id === fp.host?.wall);
      if (changedFireplaces.has(fp.id) || roofs.size || (b.walls || []).some(w => walls.has(w.id) && w.level === wall?.level)
          || (b.rooms || []).some(r => rooms.has(r.id) && r.level === wall?.level)) owners.add(fp.id);
    }
    for (const p of b.openings || []) if (walls.has(p.wall)) owners.add(p.id);
    for (const p of b.openings || []) if (roofs.has(p.section)) owners.add(p.id);
    const roofIds = new Set((b.roof?.sections || []).filter(s => roofs.has(s.id)).map(s => s.roof || s.id));
    for (const p of b.solar_zones || []) if (roofIds.has(p.roof)) owners.add(p.id);
    for (const p of [...b.items || [], ...b.anchors || [], ...b.fixtures || []])
      if (walls.has(p.host?.wall) || rooms.has(p.host?.floor ?? p.host?.ceiling) || roofIds.has(p.host?.roof)
          || p.host?.fireplace && owners.has(p.host.fireplace)
          || p.host?.piece && (owners.has(p.host.piece.id) || porches.has(p.host.piece.porch))) {
        children.add(p.id); owners.add(p.id);
      }
  }
  const lowest = [...after.levels].sort((a, b) => a.elevation - b.elevation)[0];
  const foundation = topologyLevels.has(lowest?.id) || !same(buildingFootprint(before), buildingFootprint(after));
  if (foundation) owners.add('foundation');
  for (const id of levels) owners.add(`floor:${id}`);
  let fallback = null;
  if (!same(before.levels.map(({outline, footprint, ...l}) => l), after.levels.map(({outline, footprint, ...l}) => l))
      || !same(before.stairs, after.stairs)) fallback = 'level or stair changes';
  if (!structureRoofsCovered(before, after, {roofs, allowFollow: !!topologyChanged})) fallback = 'roof changes';
  if (!structurePorchesCovered(before, after, {porches, allowFollow: !!topologyChanged})) fallback = 'porch configuration changes';
  if ([before, after].some(b => (b.roof?.sections || []).some(s => !validSection(s))
      || new Set((b.roof?.sections || []).map(s => s.id)).size !== (b.roof?.sections || []).length)) fallback = 'ambiguous roof ownership';
  for (const list of ['items', 'anchors', 'fixtures'])
    if ([...changedIds(before[list] || [], after[list] || [])].some(id => !children.has(id))) fallback = 'unscoped hosted changes';
  if ([before, after].some(b => [...b.walls || [], ...b.rooms || [], ...b.openings || [], ...b.items || [], ...b.anchors || [],
      ...b.roof?.sections || [], ...endPorches(b).flatMap(p => [p, ...p.columns || [], ...p.stairs || [], ...p.doors || [], ...p.fireplaces || []]),
      ...(b.roofs || []).filter(r => b.roof?.sections?.some(s => roofs.has(s.id) && (s.roof || s.id) === r.id))]
      .some(p => (owners.has(p.id) || b.roof?.sections?.some(s => roofs.has(s.id) && s.roof === p.id)) && p.state === 'ghost'))) fallback = 'ghost geometry';
  // Legacy fixtures/lights infer their host from space rather than a model
  // host. Keep their established complete-generation behaviour.
  if ([before, after].some(b => b.lights?.length || b.fixtures?.some(f => !f.host))) fallback = 'implicit fixture hosts';
  if ([...unseated || []].some(id => !children.has(id))) fallback ||= 'hung lamp seat';
  return {walls, rooms, floors: levels, children, owners, roofs, porches, foundation, fallback, allowFollow: !!topologyChanged};
}

// Ground reads are limited to foundation, porch footings/flights, supported
// roof legs and parking anchors. Everything else moves rigidly
// with the existing building domains when its automatic base changes.
export function groundStructureScope(before, after) {
  const porches = new Set(), roofs = new Set(), walls = new Set();
  const children = new Set(), owners = new Set(['foundation']);
  for (const b of [before, after]) {
    for (const fp of b.fireplaces || []) if (fp.placement === 'flush' && !['ghost','proposal'].includes(fp.state)) owners.add(fp.id);
    for (const p of endPorches(b)) porches.add(porchId(b, p));
    for (const s of b.roof?.sections || []) if (isSupported(s)) roofs.add(s.id);
    for (const a of b.anchors || []) if (a.kind === 'parking') { children.add(a.id); owners.add(a.id); }
  }
  let fallback = null;
  if ([before, after].some(b => b.lights?.length || b.fixtures?.some(f => !f.host))) fallback = 'implicit fixture hosts';
  if (!same(before.levels.map(({outline, footprint, ...l}) => l), after.levels.map(({outline, footprint, ...l}) => l))
      || !same(before.stairs, after.stairs)) fallback = 'level or stair changes';
  const ground = {walls, rooms: new Set(), floors: new Set(), children, owners,
    roofs, porches, foundation: true, fallback, childrenOnly: false};
  return unionStructureScopes(ground, structurePatch(before, after, ground));
}

// Wall/room answers carry attached roof edges (and supported-roof frames).
// Their old/new envelopes already close the cold read scope above. Accept
// those coordinates only for existing scoped owners. Grouped porch shed pitch
// and eaves also patch; other settings, additions/removals and unscoped changes
// still require a rebuild.
export function structureRoofsCovered(before, after, scope) {
  const follow = scope.allowFollow === false ? [] : ['area', 'rect', 'roof_frame'];
  const porchAllowed = ['gable_ends', ...follow];
  const regularAllowed = [...EXPLICIT_ROOF_FIELDS, ...follow];
  const isPorchGroup = (building, record) => !!record?.roof_group
    && endPorches(building).some(p => porchId(building, p) === record.roof_group);
  const shape = (building, record) => {
    if (!record) return record;
    const grouped = isPorchGroup(building, record);
    const base = grouped ? porchRoofShape(building, record) : record;
    const allowed = grouped ? porchAllowed : regularAllowed;
    return Object.fromEntries(Object.entries(base)
      .filter(([k]) => !allowed.includes(k))
      .map(([k, v]) => [k, k === 'edges' && Array.isArray(v)
        ? v.map(edge => Object.fromEntries(Object.entries(edge).filter(([ek]) =>
            (grouped || ek !== 'setting' && ek !== 'pitch')
            && (scope.allowFollow === false || ek !== 'wall_offset' && ek !== 'wall_along_offset'))))
        : scope.allowFollow !== false && k === 'support' && v
          ? Object.fromEntries(Object.entries(v).filter(([name]) => name !== 'at')) : v]));
  };
  const envelope = roof => roof && Object.fromEntries(Object.entries(roof).filter(([k]) => !['sections', 'choices'].includes(k)));
  if (!same(envelope(before.roof), envelope(after.roof))) return false;
  for (const name of ['sections', 'roofs']) {
    const list = b => name === 'sections' ? b.roof?.sections || [] : b.roofs || [];
    const old = new Map(list(before).map(r => [r.id, r])), fresh = new Map(list(after).map(r => [r.id, r]));
    for (const id of changedIds(list(before), list(after))) {
      if (!old.has(id) || !fresh.has(id) || !same(shape(before, old.get(id)), shape(after, fresh.get(id)))) return false;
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
  const shape = p => p && Object.fromEntries(Object.entries(p).filter(([k]) =>
    !['columns', 'stairs', 'doors', 'fireplaces', 'screened', 'sides', 'porch_beam', ...(scope.allowFollow !== false ? ['polygon', 'read_geometry'] : [])].includes(k)));
  for (const name of ['porch', 'porches', 'porches_detail']) {
    const list = b => name === 'porch' ? b[name] ? [b[name]] : [] : b[name] || [];
    const old = list(before), fresh = list(after);
    const rows = (building, pieces) => new Map(pieces.map(p => [porchId(building, p), p]));
    const previous = rows(before, old), next = rows(after, fresh);
    for (const id of new Set([...previous.keys(), ...next.keys()])) {
      const a = previous.get(id), b = next.get(id);
      if (same(a, b)) continue;
      if (!scope.porches?.has(id)) return false;
      // Converting an existing room creates its porch detail as part of the
      // same owner. Unrelated assembly additions/removals remain unsupported.
      if (!a && b && before.rooms?.some(r => r.id === id && r.kind !== 'porch')
          && after.rooms?.some(r => r.id === id && r.kind === 'porch')) continue;
      if (!a || !b || !same(shape(a), shape(b))) return false;
    }
  }
  return true;
}

// Drainage can read a distant mount or share an outlet across runs. If its
// cold placement changes outside the named roof owners, retain the building
// fallback rather than silently leaving an unscoped gutter/spout behind.
export function structureGuttersCovered(previous, next, before, after, scope, {buildingOnly = false} = {}) {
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
  const porchCovered = (b, segment) => {
    if (!scope.porches?.has(segment.porch)) return false;
    const porch = allPorches(b).find(p => p.id === segment.porch);
    if (!porch) return false;
    // Without an authored gutter material the generator assigns the run to
    // the nearest candidate section. Require all candidates, conservatively,
    // so no choice (including a tall/upper roof) can strand an old spout.
    return porch.materials?.gutter || porchGutterSections(porch, joinedSections(b.roof?.sections || [])).every(s => scope.roofs.has(s.id));
  };
  for (const id of new Set([...old.keys(), ...fresh.keys()])) {
    if (buildingOnly && old.get(id)?.building !== after.id && fresh.get(id)?.building !== after.id) continue;
    if (same(old.get(id)?.row, fresh.get(id)?.row)) continue;
    for (const [value, building] of [[old.get(id), before], [fresh.get(id), after]].filter(([value]) => value)) {
      if (value.building !== after.id || value.segments.some(s => !s || (s.roof != null
          ? !roofIds.has(s.roof) : !porchCovered(building, s)))) return false;
    }
  }
  return true;
}

// Contributions were captured before merging, in the same coordinate frame as
// the cold build. Retained owners keep their exact CPU surface arrays.
export function installPatchCover(surface, fresh, owners) {
  if (!fresh?.positions && !fresh?.coverParts) return;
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
  surface.eaveAttachments = [...surface.eaveAttachmentParts.entries()]
    .sort(([ka, a], [kb, b]) => a.section - b.section || (ka < kb ? -1 : ka > kb ? 1 : 0))
    .map(([, v]) => v);
  // Envelope arrays are complete read context even in a scoped generation.
  for (const name of ['sections', 'positions', 'section', 'side', 'edge']) surface[name] = fresh[name];
}
