import { movePieceHost } from './lot_frame.js';
import { mirrorPlacementSnapshot, followMirrorPlacements, mirrorLightOwner } from './bath_lights.js';
export { mirrorSwitchRepair } from './bath_lights.js';
import { plantSpeciesMap } from '../plant_species.js';
import { floorPiece, OPS as RUN_OPS, applyRunOperation, normalizeRuns, runFrame, islandFrame } from '../kitchen_runs.js';
import { PORCH_FIREPLACE, fireplaceRef, porchFireplaceFrame, defaultFireplaceAt, porchFireplaceOverlapError } from '../porch_fireplaces.js';
import { cascadePieceItems, pieceFrame, pieceIdentities } from '../piece_frames.js';
import { followPieceFixtures, updatePieceFixtureNormal } from '../piece_fixture_hosts.js';
import { cachedModelRecord } from '../twin_library.js';
import { modelFrame } from '../model_anchors.js';
import { OPS as ROOM_FIREPLACE_OPS, FIELDS as ROOM_FIREPLACE_FIELDS, roomFireplace, roomFireplaceFrame, roomFireplaceError, recordError as roomFireplaceRecordError, defaultRoomFireplaceAt, nextId as roomFireplaceId, normalizeRoomFireplaces } from '../room_fireplaces.js';
import { FIELDS as YARD_FIRE_FIELDS, recordError as yardFireRecordError, nextId as yardFireId, yardFireplaceOutline } from '../yard_fireplaces.js';
import { gambrelProblem } from '../house_pieces.js';
import { doorRef, porchDoorFrame, defaultDoorAt, porchDoorOverlapError } from '../porch_doors.js';
import { firstCentreOnEdge, centredPlacement } from '../porch_stairs.js';
import { porchFoundation } from '../twin_porch_foundation.js';
import { PORCH_SIDES, porchSides, skipEdge } from '../porch_sides.js';
import { hostPoint, sameHostSurface } from '../twin_hosts.js';
import { sitePieces } from '../objects.js';
import { allPorches } from '../gutter_presence.js';
import { postRef, commonPostSize } from '../porch_posts.js';
import { roomSide, stairRef, stairSide, sideHandleEdges, openSpans, porchStairFrame, porchStairOverlapError } from '../porch_stairs.js';
import { normalizeLook, YARD_LOOK_FIELDS } from '../yard_look.js';
import { migrateLawnLook } from '../grass_field.js';
import { isSupported } from '../roof_supports.js';
import { rectangleEdgeIndices } from '../twin_roof.js';
import { openingFloor } from '../twin_floors.js';
import { openingPatch } from './window_package_patch.js';
import { padSlopeError } from '../pad_surface.js';
import { gradeMarkError, gradeMarkBounds } from '../grade_marks.js';
import { buildingFootprint, inPolygon, segmentIntersection } from '../twin_ground.js';
import { stairOpening, polygonsOverlap } from '../twin_ceilings.js';
import { stairFlights, stairPathProblem, stairFootprint, moveStairPath, stairPolygonOverlap } from '../stair_path.js';
import { fitStairWidth, stairWidthLevels } from '../twin_stairs.js';

const pointBox = points => points?.length ? {
  x0: Math.min(...points.map(p => p[0])), x1: Math.max(...points.map(p => p[0])),
  y0: Math.min(...points.map(p => p[1])), y1: Math.max(...points.map(p => p[1])),
} : null;
const boxesOverlap = (a, b) => a && b && a.x0 <= b.x1 && a.x1 >= b.x0 && a.y0 <= b.y1 && a.y1 >= b.y0;
const lotPoint = (b, p) => {
  const a = (b.rotation || 0) * Math.PI / 180, pos = b.position || [0, 0];
  return [pos[0] + p[0] * Math.cos(a) - p[1] * Math.sin(a), pos[1] + p[0] * Math.sin(a) + p[1] * Math.cos(a)];
};
function markNeedsServer(plan, changed) {
  const reaches = changed.filter(Boolean).map(mark => ({ box: gradeMarkBounds(mark), mark }));
  const touches = (points, closed = false) => reaches.some(({ box }) => {
    if (!boxesOverlap(box, pointBox(points))) return false;
    if (points.some(p => p[0] >= box.x0 && p[0] <= box.x1 && p[1] >= box.y0 && p[1] <= box.y1)) return true;
    const corners = [[box.x0, box.y0], [box.x1, box.y0], [box.x1, box.y1], [box.x0, box.y1]];
    if (closed && inPolygon(points, ...corners[0])) return true;
    return points.some((p, i) => (closed || i + 1 < points.length) && corners.some((c, j) =>
      segmentIntersection(p, points[(i + 1) % points.length], c, corners[(j + 1) % 4])));
  });
  for (const b of plan.buildings || []) if (b.foundation?.mode !== 'auto') {
    const box = pointBox(buildingFootprint(b).map(p => lotPoint(b, p)));
    if (reaches.some(r => boxesOverlap(r.box, box)))
      throw new LocalMissing('The server must check the ground against fixed buildings.');
  }
  const fixtures = [...Object.values(plan.light_fixtures || {}).flat(), ...(plan.effect_fixtures || [])];
  const hostTouches = host => {
    if (!host) return false;
    const list = { wall: 'walls', roof: 'roofs', room: 'rooms', porch: 'porches', stair: 'stairs',
      opening: 'openings', item: 'items', light: 'lights', anchor: 'anchors', solar_zone: 'solar_zones', floor: 'levels' }[host.kind];
    const b = (plan.buildings || []).find(b => host.building === b.id || host.kind === 'building' && host.id === b.id
      || list && b[list]?.some(p => p.id === host.id || host.kind === 'floor' && 'floor:' + p.id === host.id));
    if (b) return touches(buildingFootprint(b).map(p => lotPoint(b, p)), true);
    const names = { terrace: 'terraces', retaining_wall: 'terraces', hardscape: 'hardscape', fence: 'fence', furniture: 'furniture', planting: 'planting' };
    const rows = plan.site?.[names[host.kind]], pieces = Array.isArray(rows) ? rows : rows ? [rows] : [];
    const pool = plan.site?.pool;
    const piece = host.kind === 'pool' ? pool : ['spa', 'ledge', 'steps'].includes(host.kind)
      ? pool?.features?.find(p => p.id === host.id) : host.kind === 'fixture'
        ? fixtures.find(p => p.id === host.id) : pieces.find(p => p.id === host.id);
    return !!piece && touches(piece.polygon || piece.polyline || piece.points || piece.path || (piece.at ? [piece.at] : []), !!piece.polygon);
  };
  for (const f of fixtures) {
    const floor = f.ref === 'floor' && plan.buildings?.find(b => b.id === f.building && b.foundation?.mode === 'auto');
    if (f.ref === 'ground' && touches(f.path || (f.at ? [f.at] : []))
        || floor && touches(buildingFootprint(floor).map(p => lotPoint(floor, p)), true)
        || [f.anchor, f.snap, ...(f.anchors || [])].some(a => hostTouches(a?.host)))
      throw new LocalMissing('The server must follow fixtures on the changed ground.');
  }
}

export const roofPlate = (building, roof) => roof.plate ?? (building.roof?.sections || [])
  .find(s => (s.roof || s.id) === roof.id && !s.dormer_of)?.plate;

function syncRoofChoices(b) {
  const choices = (b.roof?.sections || []).filter(s => s.src?.person && s.block && !s.dormer_of && Math.max(...s.rect.map((v, i) => Math.abs(v - s.block[i]))) <= 1)
    .map(s => ({ ...Object.fromEntries(['kind', 'ridge', 'ends', 'pitch', 'plate', 'overhang', 'low_side', 'support', 'host', 'thickness_ft', 'fascia', 'gable_beam', 'gable_ends', 'gambrel', 'roof_frame', 'materials', 'underside', 'wall_attachments', 'edges'].filter(k => k in s).map(k => [k, structuredClone(s[k])])), rect: structuredClone(s.block), src: { person: true } }));
  if (choices.length) b.roof.choices = choices;
  else if (b.roof) delete b.roof.choices;
}

const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const delta = (a, b) => a.map((v, i) => v - b[i]);
const shifted = (p, by) => p.map((v, i) => v + by[i]);
const EPS = 1e-9, MIN_CLEAR = .5;
const SHORT = 'A wall must be at least 1 ft long.';
const NARROW = 'That would leave the door narrower than its wall.';
const CROSS = 'That would cross another wall.';
const cross = (a, b) => a[0] * b[1] - a[1] * b[0];

// Stair edits keep the server's rise/run limits. A rigid move/turn also
// checks its footprint against real walls before the gizmo draws it there.
export function stairProblem(building, stair, previous = null) {
  if (stair.width_auto && stair.path?.length >= 3) return 'Auto width works on straight stairs only.';
  if (!Number.isFinite(stair.width) || stair.width < 2 || stair.width > 8) return 'Choose a stair width from 2 to 8 ft.';
  const level = building.levels.find(l => l.id === stair.level), start = level?.elevation || 0;
  const rise = stair.rise_to - start;
  if (rise <= 0) return 'The stair must reach above its starting level.';
  stair = { ...stair, risers: Math.ceil(rise / (7.5 / 12)) };
  if (stair.path != null) {
    const problem = stairPathProblem(stair, start);
    if (problem) return problem;
  }
  if (!(stair.path?.length >= 3)) {
    if (stair.path?.length === 2) stair = { ...stair, from: stair.path[0], to: stair.path[1] };
    const run = Math.hypot(...delta(stair.to, stair.from));
    if (rise > run + EPS) return 'Make the stair longer (maximum pitch is 45 degrees).';
    if (rise < run * Math.tan(20 * Math.PI / 180) - EPS) return 'Make the stair shorter (minimum pitch is 20 degrees).';
  }
  if (!['solid', 'closed', 'open'].includes(Object.hasOwn(stair, 'style') ? stair.style : 'solid')) return 'Choose solid, closed or open stairs.';
  if (!['full', 'headroom'].includes(Object.hasOwn(stair, 'opening') ? stair.opening : 'full')) return 'Choose a full or head-clearance opening.';
  if (stair.path?.length >= 3 && stair.ceiling === 'sloped') return 'Sloped stair ceilings work on straight stairs only.';
  if (Object.hasOwn(stair, 'railing') && stair.railing !== null) {
    const r = stair.railing;
    if (!r || typeof r !== 'object' || Array.isArray(r)
      || Object.keys(r).some(k => !['look', 'left', 'right', 'guard'].includes(k))
      || Object.hasOwn(r, 'look') && !['posts', 'wood_spindles', 'metal_spindles', 'knee_wall'].includes(r.look)
      || ['left', 'right'].some(k => Object.hasOwn(r, k) && !['auto', 'wall', 'open', 'none'].includes(r[k]))
      || Object.hasOwn(r, 'guard') && typeof r.guard !== 'boolean') return 'Choose a railing look and sides.';
  }
  const flights = [...(building.stairs || []).filter(s => s.id !== stair.id), stair];
  for (const [rule, message] of [['solid', 'Use closed or open for a stair above another flight.'], ['foot', 'The foot of this stair is over the opening below.']]) {
    for (const flight of flights) for (const other of flights) {
      if (!stairPairBlocked(building, flight, other, rule)) continue;
      const oldFlight = previous?.stairs?.find(s => s.id === flight.id), oldOther = previous?.stairs?.find(s => s.id === other.id);
      if (oldFlight && oldOther && stairGeometryKey(building, flight) === stairGeometryKey(previous, oldFlight)
        && stairGeometryKey(building, other) === stairGeometryKey(previous, oldOther)
        && stairPairBlocked(previous, oldFlight, oldOther, rule)) continue;
      return message;
    }
  }
  for (const wall of building.walls || []) {
    if (wall.level !== stair.level || ['ghost', 'proposal'].includes(wall.state) || wall.kind === 'separator') continue;
    if (!stairWallBlocked(building, stair, wall)) continue;
    const oldStair = previous?.stairs?.find(s => s.id === stair.id), oldWall = previous?.walls?.find(w => w.id === wall.id);
    if (oldStair && oldWall && stairWallBlocked(previous, oldStair, oldWall)) continue;
    return 'The stairs would run into a wall.';
  }
  return null;
}

function stairGeometryKey(building, stair) {
  return JSON.stringify([stair.level, stair.from, stair.to, stair.width, stair.rise_to, stair.risers, stair.path,
    stair.style ?? 'solid', stair.opening ?? 'full', stair.state ?? 'settled', building.levels.find(l => l.id === stair.level)?.elevation]);
}

function stairPairBlocked(building, stair, other, rule) {
  if (stair.id === other.id || [stair, other].some(s => ['ghost', 'proposal'].includes(s.state))) return false;
  const start = building.levels.find(l => l.id === stair.level)?.elevation, below = building.levels.find(l => l.id === other.level)?.elevation;
  if (!(below < start && start <= other.rise_to)) return false;
  const holes = [stairOpening(other, 0, { start: below, elevation: start })];
  const overlaps = (poly,hole) => other.path?.length >= 3 ? polygonsOverlap(poly,hole) : stairPolygonOverlap(poly,hole) > 1e-6;
  if (rule === 'solid') return (stair.style || 'solid') === 'solid'
    && stairFootprint(stair, start).some(poly => holes.some(hole => overlaps(poly, hole)));
  const flight = stairFlights(stair, start)?.flights[0];
  if (!flight) return false;
  const to = flight.from.map((v, i) => v + (flight.to[i] - v) / flight.risers);
  return holes.some(hole => overlaps(stairOpening({ ...stair, path: null, from: flight.from, to }), hole));
}

function stairWallBlocked(building, stair, wall, base = null) {
  const level = building.levels.find(l => l.id === stair.level), start = level?.elevation || 0;
  if (stair.path?.length >= 3) {
    const resolved = stairFlights(stair, start);
    if (!resolved) return false;
    if (resolved.flights.some(f => stairWallBlocked(building,
      { ...stair, path: null, from: f.from, to: f.to, risers: f.risers, rise_to: f.top }, wall, f.base))) return true;
    // A level landing has the same wall/opening test as a zero-pitch sub-flight.
    return resolved.landings.some(l => {
      const p = l.polygon, from = p[0].map((v,i)=>(v+p[3][i])/2), to = p[1].map((v,i)=>(v+p[2][i])/2);
      return stairWallBlocked(building, { ...stair, path: null, from, to, rise_to: l.top }, wall, l.top);
    });
  }
  const rise = stair.rise_to - (base ?? start);
  const d = delta(stair.to, stair.from), run = Math.hypot(...d), axis = d.map(v => v / run), normal = [-axis[1], axis[0]];
  const a = delta(wall.from, stair.from), z = delta(wall.to, stair.from);
  const lo = [Math.min(dot(a, axis), dot(z, axis)), Math.min(dot(a, normal), dot(z, normal))];
  const hi = [Math.max(dot(a, axis), dot(z, axis)), Math.max(dot(a, normal), dot(z, normal))];
  const half = (wall.thickness || 0) / 2;
  if (hi[0] + half <= EPS || lo[0] - half >= run - EPS || hi[1] + half <= -stair.width / 2 + 1e-5 || lo[1] - half >= stair.width / 2 - 1e-5) return false;
  // A nearly parallel wall can extend far beyond the flight. Its off-run
  // endpoint must not make a flush Auto fit look blocked. Check its lateral
  // clearance on the same overlapping run interval used by the fitter.
  const wallAlong = dot(delta(z, a), axis), across = dot(delta(z, a), normal);
  const overlapLo = Math.max(0, lo[0]), overlapHi = Math.min(run, hi[0]);
  if (overlapHi-overlapLo > 1e-6 && Math.abs(wallAlong)/Math.hypot(wallAlong,across) >= Math.cos(Math.PI/18)-1e-10) {
    const lateral = [overlapLo,overlapHi].map(t=>dot(a,normal)+across*(t-dot(a,axis))/wallAlong);
    if (Math.max(...lateral)+half <= -stair.width/2+1e-5 || Math.min(...lateral)-half >= stair.width/2-1e-5) return false;
  }
  // Clip the wall segment to the stair rectangle in its own frame.
  let t0 = 0, t1 = 1;
  for (const [dir, min, max] of [[axis, -half, run + half], [normal, -stair.width / 2 - half, stair.width / 2 + half]]) {
    const x = dot(a, dir), v = dot(delta(z, a), dir);
    if (Math.abs(v) < EPS) { if (x <= min + EPS || x >= max - EPS) t1 = -1; }
    else { const ends = [(min - x) / v, (max - x) / v].sort((x, y) => x - y); t0 = Math.max(t0, ends[0]); t1 = Math.min(t1, ends[1]); }
  }
  if (t1 < t0 + EPS) return false;
  const point = shifted(wall.from, delta(wall.to, wall.from).map(v => v * (t0 + t1) / 2));
  const height = (base ?? start) - start + Math.max(0, Math.min(run, dot(delta(point, stair.from), axis))) / run * rise;
  if (height >= (wall.height || level?.ceiling || 8) - EPS) return false;
  const wallRun = Math.hypot(...delta(wall.to, wall.from)), along = Math.hypot(...delta(point, wall.from));
  if ((building.openings || []).some(o => {
    if (o.wall !== wall.id || ['ghost', 'proposal'].includes(o.state)) return false;
    const offset = openingFloor(building, wall, o.at).offset;
    return along - stair.width / 2 >= o.at - o.width / 2 && along + stair.width / 2 <= o.at + o.width / 2
      && height >= offset + o.sill && height + 6 <= offset + o.head && along <= wallRun;
  })) return false;
  return true;
}

// Same open-segment intersection and collinear overlap as twin_model_ops.
function crosses(a, b, c, d) {
  const v = delta(b, a), w = delta(d, c), between = delta(c, a), denominator = cross(v, w);
  if (Math.abs(denominator) > EPS) {
    const t = cross(between, w) / denominator, u = cross(between, v) / denominator;
    if (t > EPS && t < 1 - EPS && u > EPS && u < 1 - EPS) return true;
  }
  const length = Math.hypot(...v);
  if (length <= EPS) return false;
  const axis = v.map(n => n / length);
  if ([c, d].some(p => Math.abs(cross(axis, delta(p, a))) > EPS)) return false;
  const ends = [dot(delta(c, a), axis), dot(delta(d, a), axis)].sort((x, y) => x - y);
  return Math.min(length, ends[1]) - Math.max(0, ends[0]) > EPS;
}

function wallLines(building) {
  const positions = new Map((building.joints || []).map(j => [j.id, j.at]));
  const lines = new Map();
  for (const wall of building.walls || []) {
    if (wall.state === 'ghost' || wall.joints?.length !== 2) continue;
    const [a, b] = wall.joints.map(id => positions.get(id));
    if (a && b && Math.hypot(...delta(b, a)) > EPS) lines.set(wall.id, { ...wall, a, b });
  }
  return lines;
}

export function moveProblem(before, after, buildingId) {
  // movePreview's null sentinel means an attached wall lost its direction.
  if (after === null) return SHORT;
  const previous = before?.buildings.find(b => b.id === buildingId);
  const building = after?.buildings.find(b => b.id === buildingId);
  if (!previous || !building) return null;
  const oldLines = wallLines(previous), lines = wallLines(building), changed = [];
  for (const [id, wall] of lines) {
    const old = oldLines.get(id);
    if (old && wall.level === old.level && (wall.thickness || 0) === (old.thickness || 0)
      && wall.joints.every((j, i) => j === old.joints[i])
      && wall.a.every((v, i) => v === old.a[i]) && wall.b.every((v, i) => v === old.b[i])) continue;
    changed.push(wall);
    const length = Math.hypot(...delta(wall.b, wall.a));
    if (length < 1 - EPS) return SHORT;
    if (old && length < Math.hypot(...delta(old.b, old.a)) - EPS) {
      const widths = ['openings', 'anchors', 'items'].flatMap(name => (building[name] || [])
        .filter(p => (name === 'openings' ? p : p.host)?.wall === id).map(p => p.width || 0));
      if (widths.length && length < Math.max(...widths) + 2 * MIN_CLEAR - EPS) return NARROW;
    }
  }
  // The server snapshot omits collapsed walls and checks them separately.
  if (building.walls.some(w => w.state !== 'ghost' && oldLines.has(w.id) && !lines.has(w.id))) return SHORT;
  const levels = new Map();
  for (const wall of lines.values()) {
    if (!levels.has(wall.level)) levels.set(wall.level, []);
    levels.get(wall.level).push(wall);
  }
  // Only changed walls against their level, never every pair in the house.
  const checked = new Set();
  for (const wall of changed) {
    for (const other of levels.get(wall.level)) {
      if (other.id === wall.id || checked.has(other.id)) continue;
      if (!crosses(wall.a, wall.b, other.a, other.b)) continue;
      const old = oldLines.get(wall.id), prior = oldLines.get(other.id);
      if (!old || !prior || !crosses(old.a, old.b, prior.a, prior.b)) return CROSS;
    }
    checked.add(wall.id);
  }
  return porchOverlapProblem(after, buildingId, before);
}

// Geometry and hosts that can change when these joints move. Crossings used
// by room cycles are included even when they are not persisted wall ends.
export function piecesOnMovedJoints(building, joints) {
  const moved = new Set(joints);
  const walls = building.walls.filter(w => w.joints?.some(id => moved.has(id))).map(w => w.id);
  const rooms = building.rooms.filter(r => r.joints?.some(id => moved.has(id))).map(r => r.id);
  const wallIds = new Set(walls), roomIds = new Set(rooms);
  const result = { walls, rooms };
  for (const list of ['openings', 'anchors', 'items', 'fireplaces', 'runs']) result[list] = (building[list] || []).filter(piece =>
    wallIds.has(piece.wall) || wallIds.has(piece.host?.wall)
      || roomIds.has(piece.host?.floor) || roomIds.has(piece.host?.ceiling)).map(piece => piece.id);
  const fireplaces = new Set(result.fireplaces);
  const hostPieces = new Set([...result.runs,...result.rooms]);
  result.items = [...new Set([...result.items, ...(building.items || [])
    .filter(piece => fireplaces.has(piece.host?.fireplace) || hostPieces.has(piece.host?.piece?.id)
      || roomIds.has(piece.host?.piece?.porch)).map(piece => piece.id)])];
  return result;
}

export class LocalMissing extends Error {
  constructor(message) { super(message); this.name = 'LocalMissing'; }
}

export function moveGesture(plan, selection) {
  const building = plan?.buildings?.find(b => b.id === selection.building);
  if (!building) throw new LocalMissing(`Missing building: ${selection.building}`);
  const list = { wall: 'walls', joint: 'joints', room: 'rooms', side: 'rooms' }[selection.kind];
  const piece = building?.[list]?.find(p => p.id === (selection.kind === 'side' ? selection.room ?? selection.id : selection.id));
  if (!piece || piece.state === 'ghost') throw new LocalMissing(`Missing ${selection.kind}: ${selection.id}`);
  const moved = new Set(piece.joints || [piece.id]);
  let normal = null, origin = null;
  if (selection.kind === 'side') {
    const side = roomSide(piece, selection.edge);
    if (!side || piece.state === 'proposal') throw new LocalMissing(`Missing side: ${selection.edge}`);
    normal = side.out; origin = side.middle;
    moved.clear();
    const cycle = new Set(piece.joints || []);
    for (const joint of building.joints || []) {
      if (!cycle.has(joint.id)) continue;
      const v = delta(joint.at, side.a), along = dot(v, side.axis);
      if (Math.abs(dot(v, normal)) <= 1e-5 && along >= -1e-6 && along <= side.length + 1e-6)
        moved.add(joint.id);
    }
    if (!moved.size) throw new LocalMissing(`Missing side joints: ${selection.edge}`);
  }
  if (selection.kind === 'wall') {
    const d = delta(piece.to, piece.from), length = Math.hypot(...d);
    if (length) {
      normal = [-d[1] / length, d[0] / length];
      // A room cycle may use derived T/crossing joints within this wall (R25).
      for (const joint of building.joints || []) {
        const v = delta(joint.at, piece.from), along = dot(v, d) / (length * length);
        if (joint.level === piece.level && along >= -1e-6 && along <= 1 + 1e-6
          && Math.abs(dot(v, normal)) < 1e-5) moved.add(joint.id);
      }
    }
  }
  const touched = piecesOnMovedJoints(building, moved);
  const oldWalls = new Map(building.walls.map(w => [w.id, w]));
  return { building, piece, moved, touched, oldWalls, normal, origin };
}

export function movePreview(plan, gesture, by, follow = true) {
  const g = gesture, b = g.building;
  const preview = structuredClone(plan), building = preview.buildings.find(row => row.id === b.id);
  const positions = new Map();
  for (const joint of building.joints) {
    if (g.moved.has(joint.id)) joint.at = shifted(joint.at, by);
    positions.set(joint.id, joint.at);
  }
  const wallIds = new Set(g.touched.walls), roomIds = new Set(g.touched.rooms);
  for (const wall of building.walls) {
    if (!wallIds.has(wall.id)) continue;
    const old = g.oldWalls.get(wall.id);
    wall.from = [...positions.get(wall.joints[0])]; wall.to = [...positions.get(wall.joints[1])];
    // Transport each end's face offsets with the connected joint.
    if (wall.footprint) wall.footprint = wall.footprint.map((p, i) =>
      shifted(p, delta(i === 0 || i === 3 ? wall.from : wall.to, i === 0 || i === 3 ? old.from : old.to)));
  }
  // A collapsed wall has no direction and would deform the scene into NaN.
  if (building.walls.some(w => wallIds.has(w.id) && Math.hypot(...delta(w.to, w.from)) < 1e-6)) return null;
  for (const room of building.rooms) if (roomIds.has(room.id) && room.joints?.every(id => positions.has(id)))
    room.polygon = room.joints.map(id => [...positions.get(id)]);
  for (const l of building.levels) {
    const original = b.levels.find(row => row.id === l.id);
    if (l.footprint?.every(id => positions.has(id))) l.outline = l.footprint.map(id => [...positions.get(id)]);
    else if (l.outline && !b.roofs?.some(r => Number.isFinite(r.plate))) l.outline = original.outline.map(p => {
      const joint = b.joints.find(j => j.level === l.id && g.moved.has(j.id) && Math.hypot(...delta(p, j.at)) < .01);
      return joint ? [...positions.get(joint.id)] : [...p];
    });
  }
  for (const list of ['openings', 'anchors', 'items']) for (const piece of building[list] || []) {
    if (!piece.host || !g.touched[list].includes(piece.id)) continue;
    try { piece.position = hostPoint(building, piece.host, piece.offset || 0); }
    catch { /* Missing hosts retain their existing ghost representation. */ }
  }
  if (follow) followLocalPosts(plan, preview);
  return preview;
}

function weldMove(plan, buildingId, moved) {
  const b = plan.buildings.find(b => b.id === buildingId), replacements = new Map();
  for (const joint of b.joints.filter(j => moved.has(j.id))) {
    const neighbours = new Set(b.walls.filter(w => w.joints.includes(joint.id)).flatMap(w => w.joints));
    const target = b.joints.filter(j => j.level === joint.level && !moved.has(j.id) && !neighbours.has(j.id)
      && Math.hypot(...delta(j.at, joint.at)) < 1).sort((a, c) => Math.hypot(...delta(a.at, joint.at)) - Math.hypot(...delta(c.at, joint.at)))[0];
    if (target) replacements.set(joint.id, target.id);
  }
  if (!replacements.size) return;
  for (const piece of [...b.walls, ...b.rooms]) piece.joints = piece.joints?.map(id => replacements.get(id) || id);
  b.joints = b.joints.filter(j => !replacements.has(j.id));
  const positions = new Map(b.joints.map(j => [j.id, j.at]));
  for (const wall of b.walls) {
    const [from, to] = wall.joints.map(id => positions.get(id));
    if (wall.footprint) wall.footprint = wall.footprint.map((p, i) => shifted(p,
      delta(i === 0 || i === 3 ? from : to, i === 0 || i === 3 ? wall.from : wall.to)));
    wall.from = [...from]; wall.to = [...to];
  }
  for (const room of b.rooms) if (room.joints?.every(id => positions.has(id))) room.polygon = room.joints.map(id => [...positions.get(id)]);
  for (const level of b.levels) if (level.footprint) {
    level.footprint = level.footprint.map(id => replacements.get(id) || id);
    if (level.footprint.every(id => positions.has(id))) level.outline = level.footprint.map(id => [...positions.get(id)]);
  }
  for (const piece of [...(b.items || []), ...(b.anchors || [])]) if (piece.host) {
    try { piece.position = hostPoint(b, piece.host, piece.offset || 0); } catch { /* Server judges missing hosts. */ }
  }
}

function splitWall(plan, operation) {
  const preview = structuredClone(plan), b = preview.buildings.find(b => b.id === operation.building);
  const wall = b?.walls.find(w => w.id === operation.wall && w.state !== 'ghost');
  if (!wall) throw new LocalMissing(`Missing wall: ${operation.wall}`);
  const [a, z] = wall.joints.map(id => b.joints.find(j => j.id === id).at), length = Math.hypot(...delta(z, a)), at = operation.at;
  if (!Number.isFinite(at) || at < 1 - EPS || length - at < 1 - EPS) return null;
  // The graph keeps a wall whole at a T inside an opening's span (R55).
  if (b.openings?.some(o => o.wall === wall.id && Math.abs(o.at - at) < o.width / 2 - EPS)) return null;
  const point = a.map((v, i) => v + (z[i] - v) * at / length);
  for (const room of b.rooms.filter(r => r.kind === 'porch' && r.level === wall.level)) {
    const porch = allPorches(b).find(p => p.id === room.id);
    for (const stair of porch?.stairs || []) {
      const side = stairSide(b, room, stair);
      if (side && [a, z].every(p => Math.abs(dot(delta(p, side.a), side.out)) <= 1e-6)
        && Math.abs(dot(delta(point, side.a), side.axis) - side.along) < (stair.width_ft ?? 4) / 2 - 1e-6) return null;
    }
  }
  let joint = b.joints.find(j => j.level === wall.level && Math.hypot(...delta(j.at, point)) < EPS);
  if (!joint) { joint = { id: `local:split:${wall.id}:${at}`, level: wall.level, at: point }; b.joints.push(joint); }
  let suffix = 2; while (b.walls.some(w => w.id === `${wall.id}~${suffix}`)) ++suffix;
  const second = structuredClone(wall), end = wall.joints[1]; second.id = `${wall.id}~${suffix}`;
  wall.joints[1] = joint.id; wall.to = [...point]; second.joints = [joint.id, end]; second.from = [...point]; second.to = [...z];
  if (wall.footprint) {
    const [p, q, r, s] = wall.footprint, half = (wall.thickness ?? .5) / 2;
    const normal = [-(z[1] - a[1]) / length, (z[0] - a[0]) / length];
    const left = shifted(point, normal.map(v => v * half)), right = shifted(point, normal.map(v => -v * half));
    wall.footprint = [p, left, right, s]; second.footprint = [left, q, r, right];
  }
  b.walls.splice(b.walls.indexOf(wall) + 1, 0, second);
  for (const room of b.rooms) if (room.joints) {
    const ids = room.joints; room.joints = ids.flatMap((id, i) =>
      [wall.joints[0], end].includes(id) && [wall.joints[0], end].includes(ids[(i + 1) % ids.length]) ? [id, joint.id] : [id]);
    room.polygon = room.joints.map(id => [...b.joints.find(j => j.id === id).at]);
  }
  for (const name of ['openings', 'items', 'anchors', 'devices', 'fireplaces', 'runs']) for (const piece of b[name] || []) {
    if (name === 'runs' && floorPiece(piece)) continue;
    const host = name === 'openings' ? piece : piece.host;
    const position = ['fireplaces','runs'].includes(name) ? piece : host;
    // Runs may extend beyond either old endpoint. Choose the part at that
    // endpoint while retaining the original distance in the part's direction.
    const pointAt = name === 'runs' ? Math.max(0, Math.min(length, position.at)) : position?.at;
    if (host?.wall === wall.id && pointAt > at + 1e-9) { host.wall = second.id; position.at -= at; }
  }
  if (Object.hasOwn(operation, 'to')) {
    if (!Array.isArray(operation.to) || operation.to.length !== 2 || !operation.to.every(Number.isFinite)) return null;
    const moved = applyLocal(preview, { op: 'move_joint', building: b.id, joint: joint.id, to: operation.to });
    if (!moved || moveProblem(preview, moved.plan, b.id)) return null;
    moved.touched.walls = [...new Set([wall.id, second.id, ...moved.touched.walls])];
    return moved;
  }
  return { plan: preview, building: b.id, level: wall.level, touched: { walls: [wall.id, second.id], rooms: b.rooms.map(r => r.id),
    openings: (b.openings || []).map(p => p.id), items: (b.items || []).map(p => p.id), anchors: (b.anchors || []).map(p => p.id) } };
}

function refreshYardItemPoints(plan) {
  for(const list of ['furniture','devices'])for(const item of plan.site?.[list] || [])
    if(item.host?.piece?.site===true&&pieceFrame(plan,item.host.piece))item.at=hostPoint(plan,item.host).slice(0,2);
}

export function applyLocal(plan, operation) {
  if (operation.op !== 'batch') {
    const result = applyOne(plan, operation);
    if (result && FOLLOW_OPS.includes(operation.op)) {
      if (followLocalStructure(plan, result.plan) === null) return null;
      followLocalPosts(plan, result.plan);
      if (porchOverlapProblem(result.plan, operation.building, plan)) return null;
    }
    if (result) {cascadePieceItems(plan,result.plan);refreshYardItemPoints(result.plan);followPieceFixtures(result.plan,plan,cachedModelRecord);}
    if (result) for (const b of result.plan.buildings || []) { if (b.fireplaces?.length) normalizeRoomFireplaces(b); if(b.runs?.length)normalizeRuns(b); }
    return result;
  }
  // A batch owns one private copy, so 200 plants never clone the whole house
  // 200 times. An unsupported/refused member discards the entire preview.
  let result = { plan: structuredClone(plan), building: null, level: null, touched: null };
  const members = structuredClone(operation.ops);
  for (const member of members) if (['add_porch_post', 'update_porch_post', 'delete_porch_post'].includes(member.op)) {
    const b = result.plan.buildings.find(b => b.id === member.building), porch = b && allPorches(b).find(p => p.id === member.porch);
    if (porch && !mintColumns(b,porch)) return null;
  }
  for (const member of members) if (DOOR_OPS.includes(member.op)) {
    const b = result.plan.buildings.find(b => b.id === member.building), porch = b && allPorches(b).find(p => p.id === member.porch);
    if (porch && !mintDoors(porch)) return null;
  }
  for (const member of members) if (FIREPLACE_OPS.includes(member.op)) {
    const b = result.plan.buildings.find(b => b.id === member.building), porch = b && allPorches(b).find(p => p.id === member.porch);
    if (porch && !mintFireplaces(porch)) return null;
  }
  for (const member of members) if (STAIR_OPS.includes(member.op)) {
    const b = result.plan.buildings.find(b => b.id === member.building), porch = b && allPorches(b).find(p => p.id === member.porch);
    if (porch && !mintStairs(porch)) return null;
  }
  const bedNotes = [];
  let identities=members.some(m=>m.op.startsWith('delete'))?pieceIdentities(result.plan):null;
  for (const member of members) {
    const before = FOLLOW_OPS.includes(member.op) ? structuredClone(result.plan) : null;
    const topology=['update_pad','update_pool_feature'].includes(member.op)&&'polygon' in member || member.op==='update_site_shape'&&['fence','hardscape','pool'].includes(member.list);
    const priorSite=topology?{site:structuredClone(result.plan.site)}:null;
    const next = applyOne(result.plan, member, true);
    if (!next) return null;
    if(priorSite)cascadePieceItems(priorSite,next.plan);
    if(identities && member.op.startsWith('delete'))cascadePieceItems(identities,next.plan);
    if(identities)identities=pieceIdentities(next.plan);
    if (before) cascadePieceItems(before,next.plan);
    if (before) {
      if (followLocalStructure(before, next.plan) === null) return null;
      followLocalPosts(before, next.plan);
      if (porchOverlapProblem(next.plan, member.building, before)) return null;
    }
    if (next.bed_note) bedNotes.push(next.bed_note);
    result = { ...next, building: null, level: null, touched: null };
  }
  for (const b of result.plan.buildings || []) { if (b.fireplaces?.length) normalizeRoomFireplaces(b); if(b.runs?.length)normalizeRuns(b); }
  cascadePieceItems(plan,result.plan,{reindexSite:false});
  refreshYardItemPoints(result.plan);
  followPieceFixtures(result.plan,plan,cachedModelRecord);
  if (bedNotes.length) result.bed_note = bedNotes.join(' ');
  return result;
}

function postIds(building, derived = true) {
  const ids = new Set();
  const collect = value => { if (Array.isArray(value)) value.forEach(collect); else if (value && typeof value === 'object') {
    if (typeof value.id === 'string') ids.add(value.id); Object.values(value).forEach(collect);
  } }; collect(building);
  if (derived) for (const p of allPorches(building)) for (const [i,c] of (p.columns || []).entries()) ids.add(postRef(p,i));
  return ids;
}
function mintColumns(building, porch) {
  const used=postIds(building,false),pending=[];
  for(const [i,c] of (porch.columns||[]).entries())if(!c.id){
    const ref=`post:${porch.id}:${i}`;if(used.has(ref))return false;
    used.add(ref);pending.push([c,ref]);
  }
  for(const [c,ref] of pending)c.id=ref;
  return true;
}
const FOLLOW_OPS = ['move_joint', 'move_joints', 'move_wall', 'move_room'];

// Schema-3 wall moves keep authored level outlines, simplify room cycles,
// carry wall-relative centres, and follow attached roof edges. Mirror the
// server's twin_model / twin_model_hosts / twin_model_roofs contracts here;
// unsupported roof partitions still reconcile through the answer patch.
function followLocalStructure(before, after) {
  for (const b of after.buildings || []) {
    const old = before.buildings.find(p => p.id === b.id);
    if (!old || !b.roofs?.some(r => Number.isFinite(r.plate))) continue;
    const same = (a,c) => JSON.stringify(a) === JSON.stringify(c);
    const walls = new Map(b.walls.map(w => [w.id,w]));
    const priorWalls = new Map(old.walls.map(w => [w.id,w]));
    for (const room of b.rooms || []) {
      const prior = old.rooms.find(r => r.id === room.id);
      if (!prior || same(prior.polygon,room.polygon)) continue;
      const polygon=room.polygon;
      const corners=polygon.filter((p,i)=>Math.abs(cross(delta(p,polygon[(i+polygon.length-1)%polygon.length]),delta(polygon[(i+1)%polygon.length],p)))>EPS);
      const close=(a,c)=>a.length===c.length && a.every(p=>c.some(q=>Math.hypot(...delta(p,q))<=.01)) && c.every(p=>a.some(q=>Math.hypot(...delta(p,q))<=.01));
      room.polygon=close(prior.polygon,corners)?structuredClone(prior.polygon):corners;
    }
    for (const list of ['openings','anchors','items','devices']) for (const piece of b[list] || []) {
      const host=list==='openings'?piece:piece.host;
      const wall=walls.get(host?.wall),prior=priorWalls.get(host?.wall);
      if (!wall || !prior || same([wall.from,wall.to],[prior.from,prior.to])) continue;
      const da=delta(wall.from,prior.from),db=delta(wall.to,prior.to),length=Math.hypot(...delta(wall.to,wall.from)),oldLength=Math.hypot(...delta(prior.to,prior.from));
      let at=host.at;
      if (Math.hypot(...delta(da,db))>EPS && Math.hypot(...da)>EPS)
        at=Math.hypot(...db)<=EPS?at+length-oldLength:at*length/oldLength;
      let clearance=MIN_CLEAR;
      if (list==='openings') {
        const priorOpening=old.openings?.find(p=>p.id===piece.id && p.state!=='ghost');
        if (priorOpening) {
          const inset=Math.min(priorOpening.at-(piece.width||0)/2,oldLength-priorOpening.at-(piece.width||0)/2);
          if (inset>=-EPS) clearance=Math.max(0,Math.min(MIN_CLEAR,inset));
        }
      }
      const lo=clearance+(piece.width||0)/2,hi=length-lo;
      if (lo>hi+EPS) return null;
      if (Number.isFinite(at)) host.at=Math.max(lo,Math.min(hi,at));
    }
    for (const roof of b.roofs) {
      const prior=old.roofs?.find(r=>r.id===roof.id);
      if (!prior || !roof.area || !roof.edges) continue;
      if (isSupported(roof)) {
        const i=roof.host?.edge,edge=roof.edges[i],wall=walls.get(roof.host?.wall),oldWall=priorWalls.get(roof.host?.wall);
        if (!edge || !wall || !oldWall || wall.level!==roof.level) continue;
        const a=prior.area[i],z=prior.area[(i+1)%prior.area.length],axis=Math.abs(a[0]-z[0])<1e-8?0:1;
        // Rotating hosts require the full server roof-frame contract. Leave
        // that correction to settle, rather than inventing a different frame.
        if (Math.abs(wall.from[axis]-wall.to[axis])>1e-8 || Math.abs(cross(delta(wall.to,wall.from),delta(oldWall.to,oldWall.from)))>EPS) continue;
        const by=[0,0];by[axis]=wall.from[axis]+(edge.wall_offset||0)-a[axis];
        by[1-axis]=wall.from[1-axis]+(edge.wall_along_offset??a[1-axis]-wall.from[1-axis])-a[1-axis];
        roof.area=roof.area.map(p=>shifted(p,by));
        for (const p of Object.values(roof.support.at||{})) {p[0]+=by[0];p[1]+=by[1];}
        if (roof.roof_frame) roof.roof_frame.origin=shifted(roof.roof_frame.origin,by);
      } else for (const [i,edge] of roof.edges.entries()) {
        const wall=walls.get(edge.wall),a=prior.area[i],z=prior.area[(i+1)%prior.area.length];
        if (!wall || !Number.isFinite(edge.wall_offset)) continue;
        const axis=Math.abs(a[0]-z[0])<1e-8?0:1;
        if (Math.abs(wall.from[axis]-wall.to[axis])>1e-8) continue;
        roof.area[i][axis]=roof.area[(i+1)%roof.area.length][axis]=wall.from[axis]+edge.wall_offset;
      }
      if (same(prior.area,roof.area)) continue;
      if (['anchors','items','devices'].some(list=>(b[list]||[]).some(p=>p.host?.roof===roof.id))) return null;
      roof.src={...roof.src,person:true};
      // Rectangular authored areas retain their partition and plane mapping.
      if (roof.area.length!==4 || roof.area.some((p,i)=>Math.abs(p[0]-roof.area[(i+1)%4][0])>EPS&&Math.abs(p[1]-roof.area[(i+1)%4][1])>EPS)) continue;
      const rect=[Math.min(...roof.area.map(p=>p[0])),Math.min(...roof.area.map(p=>p[1])),Math.max(...roof.area.map(p=>p[0])),Math.max(...roof.area.map(p=>p[1]))];
      const sections=(b.roof?.sections||[]).filter(s=>(s.roof||s.id)===roof.id);
      if (sections.length===1) { sections[0].rect=rect; sections[0].src={...sections[0].src,person:true}; }
    }
    const choices=(b.roof?.sections||[]).filter(s=>s.src?.person&&s.block&&!s.dormer_of&&Math.max(...s.rect.map((v,i)=>Math.abs(v-s.block[i])))<=1)
      .map(s=>({...Object.fromEntries(['kind','ridge','ends','pitch','plate','overhang','low_side','support','host','thickness_ft','fascia','gable_beam','gable_ends','roof_frame','materials','underside','wall_attachments','edges'].filter(k=>k in s).map(k=>[k,structuredClone(s[k])])),rect:structuredClone(s.block),src:{person:true}}));
    if (choices.length) b.roof.choices=choices;
    else if (b.roof) delete b.roof.choices;
    for (const room of b.rooms || []) if (room.kind==='porch') {
      const porch=b.porches?.find(p=>p.id===room.id);
      if (porch) porch.polygon=structuredClone(room.polygon);
    }
  }
}
function porchOverlapProblem(plan, buildingId, before) {
  const b = plan.buildings.find(b => b.id === buildingId);
  const old = before?.buildings.find(b => b.id === buildingId);
  for (const room of b?.rooms.filter(r => r.kind === 'porch') || []) {
    const prior = old?.rooms.find(r => r.id === room.id), a = prior?.polygon, c = room.polygon;
    if (a?.length === c.length && [[a, c], [c, a]].every(([p, q]) => p.every(v => q.some(w => Math.hypot(...delta(v, w)) <= .01)))) continue;
    const porch = allPorches(b).find(p => p.id === room.id);
    const error = porch && (porchStairOverlapError(b, room, porch, plan) || porchDoorOverlapError(b, room, porch) || porchFireplaceOverlapError(b, room, porch));
    if (error) return error;
  }
  return null;
}
const FIREPLACE_OPS = ['add_porch_fireplace','update_porch_fireplace','delete_porch_fireplace'];
const FIREPLACE_FIELDS = ['at','placement','width_ft','depth_ft','surround_ft','band_in','firebox','mantel','hearth','model','fire','materials'];
function validFireplace(record) {
  if(!Array.isArray(record.at)||record.at.length!==2||!record.at.every(Number.isFinite)
    ||typeof record.id!=='string'||!record.id.startsWith('pfire:')||[...record.id].length>120) return false;
  if('placement' in record && !PORCH_FIREPLACE.placements.includes(record.placement))return false;
  if(record.placement==='inset')delete record.placement;
  const numbers=(value,ranges)=>{
    if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).some(k=>!ranges[k]))return false;
    for(const [k,r] of Object.entries(ranges))if(k in value){
      if(!Number.isFinite(value[k])||value[k]<r.min||value[k]>r.max)return false;
      if(value[k]===r.fallback)delete value[k];
    }
    return true;
  };
  const top=Object.fromEntries(['width_ft','depth_ft','surround_ft'].map(k=>[k,PORCH_FIREPLACE[k]]));
  const fields=Object.fromEntries(Object.keys(top).filter(k=>k in record).map(k=>[k,record[k]]));
  if(!numbers(fields,top))return false;
  for(const k of Object.keys(top)){delete record[k];if(k in fields)record[k]=fields[k];}
  if('band_in' in record){
    if(!Number.isFinite(record.band_in))return false;
    record.band_in=Math.max(0,Math.min(12,record.band_in));if(!record.band_in)delete record.band_in;
  }
  let mantelStyle='shelf';
  if(record.mantel&&typeof record.mantel==='object'&&'style' in record.mantel){
    mantelStyle=record.mantel.style;if(!PORCH_FIREPLACE.mantelStyles.includes(mantelStyle))return false;
    delete record.mantel.style;
  }
  for(const k of ['firebox','mantel','hearth'])if(k in record){
    if(record[k]===null&&k!=='firebox'){delete record[k];continue;}
    if(!numbers(record[k],PORCH_FIREPLACE[k]))return false;
    if(k==='firebox'&&!Object.keys(record[k]).length)delete record[k];
  }
  if(mantelStyle==='full')record.mantel.style='full';
  if(record.model===null)delete record.model;
  if('model' in record&&(typeof record.model!=='string'||!record.model||record.model.length>200))return false;
  if('fire' in record){
    const f=record.fire;
    if(!f||typeof f!=='object'||Array.isArray(f)||Object.keys(f).some(k=>!['on','switch'].includes(k)))return false;
    if(f.switch!=null&&(typeof f.switch!=='string'||!/^([a-z_]+)\.[a-z0-9_]{1,200}$/.test(f.switch)||!PORCH_FIREPLACE.fireDomains.includes(f.switch.split('.')[0])))return false;
    if('on' in f&&typeof f.on!=='boolean')return false;
    if(f.switch==null)delete f.switch;
    if(f.on===false)delete f.on;
    if(!Object.keys(f).length)delete record.fire;
  }
  return stairMaterials(record,PORCH_FIREPLACE.slots);
}
const DOOR_OPS = ['add_porch_door','update_porch_door','delete_porch_door'];
const DOOR_FIELDS = ['at','width_ft','height_in','hinge','swing','model','materials'];
function mintFireplaces(porch) {
  const refs = (porch.fireplaces || []).map((s,i) => fireplaceRef(porch,i));
  if (new Set(refs).size !== refs.length) return false;
  for (const [i,s] of (porch.fireplaces || []).entries()) s.id ||= refs[i];
  return true;
}
function mintFireplaceId(building, porch) {
  const refs = new Set(allPorches(building).flatMap(p => (p.fireplaces || []).map((s,i) => fireplaceRef(p,i))));
  let n = (porch.fireplaces || []).length;
  while (refs.has(`pfire:${porch.id}:${n}`)) ++n;
  return `pfire:${porch.id}:${n}`;
}
function mintDoors(porch) {
  const refs = (porch.doors || []).map((s,i) => doorRef(porch,i));
  if (new Set(refs).size !== refs.length) return false;
  for (const [i,s] of (porch.doors || []).entries()) s.id ||= refs[i];
  return true;
}
function mintDoorId(building, porch) {
  const refs = new Set(allPorches(building).flatMap(p => (p.doors || []).map((s,i) => doorRef(p,i))));
  let n = (porch.doors || []).length;
  while (refs.has(`pdoor:${porch.id}:${n}`)) ++n;
  return `pdoor:${porch.id}:${n}`;
}
function validDoor(record) {
  if (!Array.isArray(record.at) || record.at.length!==2 || !record.at.every(Number.isFinite)
    || typeof record.id!=='string' || !record.id.startsWith('pdoor:') || [...record.id].length>120) return false;
  for(const [key,low,high,fallback] of [['width_ft',2,6,3],['height_in',72,96,80]]) {
    if(key in record && (!Number.isFinite(record[key]) || record[key]<low || record[key]>high)) return false;
    if(record[key]===fallback) delete record[key];
  }
  for(const [key,choices] of [['hinge',['left','right']],['swing',['out','in']]]) {
    if(key in record && !choices.includes(record[key])) return false;
    if(record[key]===choices[0]) delete record[key];
  }
  if(record.model===null) delete record.model;
  if('model' in record && (typeof record.model!=='string' || !record.model || record.model.length>200)) return false;
  return stairMaterials(record,['frame','screen']);
}
const STAIR_OPS = ['add_porch_stair', 'update_porch_stair', 'delete_porch_stair'];
const STAIR_FIELDS = ['at', 'width_ft', 'riser_in', 'tread_in', 'treads', 'rail', 'materials'];
const SIDES_FIELDS = ['type', 'rail_in', 'lower', 'skip', 'materials'];
function validSides(value) {
  // Mirror twin_porch_sides.record_error; never clamp submitted values.
  if (!PORCH_SIDES.types.includes(value.type) || !Number.isFinite(value.rail_in)
    || value.rail_in < 24 || value.rail_in > 42
    || !(value.type === 'railing' ? PORCH_SIDES.railLowers : PORCH_SIDES.lowers).includes(value.lower)
    || !Array.isArray(value.skip) || value.skip.length > 64
    || !value.skip.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))
    || !stairMaterials(value, PORCH_SIDES.slots)) return false;
  if (value.rail_in === 36) delete value.rail_in;
  if (value.lower === 'pickets') delete value.lower;
  if (!value.skip.length) delete value.skip;
  return true;
}
function mintStairs(porch) {
  const refs = (porch.stairs || []).map((s,i) => stairRef(porch,i));
  if (new Set(refs).size !== refs.length) return false;
  for (const [i,s] of (porch.stairs || []).entries()) s.id ||= refs[i];
  return true;
}
function mintStairId(building, porch) {
  const refs = new Set(allPorches(building).flatMap(p => (p.stairs || []).map((s,i) => stairRef(p,i))));
  let n = (porch.stairs || []).length;
  while (refs.has(`pstair:${porch.id}:${n}`)) ++n;
  return `pstair:${porch.id}:${n}`;
}
function stairMaterials(value, allowed) {
  // Python source of truth: services.twin_library.normalize_material_slot.
  if (!Object.hasOwn(value, 'materials')) return true;
  const slots = value.materials;
  if (!slots || typeof slots !== 'object' || Array.isArray(slots) || Object.keys(slots).some(k => !allowed.includes(k))) return false;
  const clean = {};
  for (const [key, ref] of Object.entries(slots)) {
    if (ref === null || ref && typeof ref === 'object' && !Array.isArray(ref) && !Object.keys(ref).length) continue;
    if (!ref || typeof ref !== 'object' || Array.isArray(ref)
      || Object.keys(ref).some(k => !['id','color','uv'].includes(k))
      || 'id' in ref && (typeof ref.id !== 'string' || !ref.id)
      || 'color' in ref && (typeof ref.color !== 'string' || !ref.color.trim())) return false;
    clean[key] = structuredClone(ref);
    if ('uv' in ref) {
      const uv = ref.uv;
      if (!uv || Object.keys(uv).sort().join(',') !== 'rot,u,v'
        || !Number.isFinite(uv.u) || uv.u < 0 || uv.u > 1
        || !Number.isFinite(uv.v) || uv.v < 0 || uv.v > 1 || ![0,90,180,270].includes(uv.rot)) return false;
      clean[key].uv = {u: uv.u % 1, v: uv.v % 1, rot: uv.rot};
    }
  }
  if (Object.keys(clean).length) value.materials = clean; else delete value.materials;
  return true;
}
function defaultStairAt(building, room, records, width) {
  const frames = records.map(s => porchStairFrame(building,room,s)).filter(Boolean);
  let best = null;
  for (const edge of sideHandleEdges(building,room)) {
    const side = roomSide(room,edge), intervals = frames.filter(f => f.edge === edge)
      .map(f => [f.start,f.start+f.length]).sort((a,b) => a[0]-b[0] || a[1]-b[1]);
    for (const [lo,hi] of openSpans(building,room,edge)) {
      let cursor = lo;
      for (const [start,end] of [...intervals,[hi,hi]]) {
        const stop = Math.min(start,hi), gap = stop-cursor;
        if (gap >= 2 - EPS && (!best || gap > best.gap)) best = {gap,side,along:(cursor+stop)/2};
        cursor = Math.max(cursor,end);
      }
    }
  }
  if (!best) return null;
  const spans = openSpans(building,room,best.side.edge), middle = best.side.length/2, middleWidth = Math.min(width,best.side.length);
  const partial = spans.length !== 1 || spans[0][0] !== 0 || spans[0][1] !== best.side.length;
  if (partial && spans.some(([lo,hi]) => middle-middleWidth/2 >= lo && middle+middleWidth/2 <= hi)
      && !frames.some(f => f.edge === best.side.edge && middle+middleWidth/2 > f.start+1e-9
        && middle-middleWidth/2 < f.start+f.length-1e-9)) best.along = middle;
  return {at:shifted(best.side.a,best.side.axis.map(v => v*best.along)),width_ft:Math.max(2,Math.min(width,best.gap))};
}
function validStair(record) {
  if (!Array.isArray(record.at) || record.at.length !== 2 || !record.at.every(v => Number.isFinite(v) && Math.abs(v) <= 1e5)) return false;
  if (typeof record.id !== 'string' || !record.id.startsWith('pstair:') || [...record.id].length > 120) return false;
  for (const [field,fallback,low,high] of [['width_ft',4,2,40],['riser_in',7,4,8],['tread_in',11,9,24]]) {
    if (!Object.hasOwn(record,field)) record[field] = fallback;
    if (!Number.isFinite(record[field]) || record[field] < low || record[field] > high) return false;
  }
  if (!Object.hasOwn(record,'treads')) record.treads = true;
  if (typeof record.treads !== 'boolean' || !stairMaterials(record,['riser','tread'])) return false;
  if (record.rail === null) delete record.rail;
  if (Object.hasOwn(record,'rail')) {
    const rail = record.rail;
    if (!rail || !['pickets','cable','panel'].includes(rail.style)) return false;
    if (!Object.hasOwn(rail,'height_in')) rail.height_in = 36;
    if (!Number.isFinite(rail.height_in) || rail.height_in < 24 || rail.height_in > 48 || !stairMaterials(rail,['rail'])) return false;
  }
  return true;
}
function mintPostId(detail) {
  const ids = new Set((detail.columns || []).map(c => c.id));
  let n = (detail.columns || []).length;
  while (ids.has(`post:${detail.id}:${n}`)) ++n;
  return `post:${detail.id}:${n}`;
}
function projectPost(p,a,b) {
  const d=delta(b,a),length2=dot(d,d),t=length2?Math.max(0,Math.min(1,dot(delta(p,a),d)/length2)):0;
  const q=shifted(a,d.map(v=>v*t));return {distance:Math.hypot(...delta(p,q)),t,q};
}
function followLocalPosts(before, after) {
  for(const b of after.buildings||[]) {
    const old=before.buildings?.find(v=>v.id===b.id);if(!old)continue;
    for(const room of b.rooms||[]) {
      const prior=old.rooms?.find(r=>r.id===room.id&&r.kind==='porch');
      if(!prior||room.kind!=='porch')continue;
      const c=room.polygon;
      const oldPositions=new Map(old.joints.map(j=>[j.id,j.at]));
      const cycle=(prior.joints||[]).map(id=>oldPositions.get(id));
      const a=cycle.length>=3&&cycle.every(Boolean)?cycle:prior.polygon;
      if([[a,c],[c,a]].every(([points,q])=>points.every(p=>Math.min(...q.map((v,i)=>projectPost(p,v,q[(i+1)%q.length]).distance))<=.01)))continue;
      const detail=allPorches(b).find(p=>p.id===room.id);
      if(!detail)continue;
      const cycles=c.map((_,i)=>[...c.slice(i),...c.slice(0,i)]);
      const fallback=a.length===c.length?[...cycles,...cycles.map(p=>[...p].reverse())].map(p=>({p,score:p.reduce((s,q,i)=>s+dot(delta(q,a[i]),delta(q,a[i])),0)})).sort((x,y)=>x.score-y.score)[0].p:
        a.map(p=>c.map((q,i)=>projectPost(p,q,c[(i+1)%c.length])).sort((x,y)=>x.distance-y.distance)[0].q);
      const positions=new Map(b.joints.map(j=>[j.id,j.at]));
      const targets=a.map((p,i)=>{const joint=old.joints.find(j=>prior.joints?.includes(j.id)&&Math.hypot(...delta(p,j.at))<=.01);return joint&&positions.get(joint.id)||fallback[i];});
      const vectors=targets.map((p,i)=>delta(p,a[i])),translation=vectors.every(v=>Math.hypot(...delta(v,vectors[0]))<=1e-8);
      let moved=false;
      for(const column of [...(detail.columns||[]), ...(detail.stairs||[]), ...(detail.doors||[]), ...(detail.fireplaces||[])]) {
        const point=column.at;let by;
        if(translation)by=vectors[0];
        else {
          const corner=a.map((p,i)=>({i,d:Math.hypot(...delta(point,p))})).sort((x,y)=>x.d-y.d||x.i-y.i)[0];
          if(corner.d<=1+(column.size||0)/2)by=vectors[corner.i];
          else {
            const {distance,t,edge}=a.map((p,i)=>({...projectPost(point,p,a[(i+1)%a.length]),edge:i})).sort((x,y)=>x.distance-y.distance||x.edge-y.edge)[0];
            if(distance>4)continue;
            const end=(edge+1)%a.length,d=delta(a[end],a[edge]),length=Math.hypot(...d),normal=length?[-d[1]/length,d[0]/length]:[0,0];
            const displacement=[0,1].map(i=>(1-t)*vectors[edge][i]+t*vectors[end][i]);
            by=normal.map(v=>v*dot(displacement,normal));
          }
        }
        if(Math.hypot(...by)>.01){column.at=shifted(point,by);moved=true;}
      }
      if(!moved)continue;
      detail.read_geometry ||= {polygon:structuredClone(detail.polygon||a)};
      detail.polygon=structuredClone(c);(detail.src||={}).person=true;
      const stored=b.porches_detail?.find(p=>p.id===detail.id);
      if(stored)for(const key of ['columns','stairs','doors','fireplaces','polygon','read_geometry','src'])if(key in detail)stored[key]=structuredClone(detail[key]);
    }
  }
}

function autoStairGeometry(b) {
  const levels=new Set((b?.stairs||[]).filter(s=>s.width_auto&&(s.state??'settled')==='settled')
    .flatMap(s=>[...stairWidthLevels(b,s)]));
  return Object.fromEntries([...levels].map(level=>[level,JSON.stringify(['walls','joints','levels'].map(key=>
    (b[key]||[]).filter(p=>(key==='levels'?p.id:p.level)===level)))]));
}

function applyOne(plan, operation, mutable = false) {
  const before=mirrorPlacementSnapshot(plan,operation.building??null);
  const owner=plan.buildings?.find(b=>b.id===operation.building);
  const geometry=owner&&!['add_stair','update_stair','roof_support_noop'].includes(operation.op)?autoStairGeometry(owner):{};
  const result=applyOneUnfollowed(plan,operation,mutable);
  if(result&&Object.keys(geometry).length){
    const b=result.plan.buildings.find(b=>b.id===operation.building),after=autoStairGeometry(b);
    const changed=new Set([...new Set([...Object.keys(geometry),...Object.keys(after)])].filter(level=>geometry[level]!==after[level]));
    for(const stair of b?.stairs||[]){
      if(!stair.width_auto||(stair.state??'settled')!=='settled'||![...stairWidthLevels(b,stair)].some(l=>changed.has(l)))continue;
      const fit=fitStairWidth(b,stair);
      if(!fit)continue;
      const saved={...stair},previous={...b,stairs:b.stairs.map(s=>s===stair?saved:s)};
      Object.assign(stair,fit);
      if(stairProblem(b,stair,previous))Object.assign(stair,saved);
      else {
        // Cross-storey stairs need a full settle at release for both floor holes.
        result.level=null;
        if(result.touched)result.touched.stairs=[...new Set([...(result.touched.stairs||[]),stair.id])];
      }
    }
  }
  if(result&&!followMirrorPlacements(before,result.plan,operation.building??null))return null;
  return result;
}

function applyOneUnfollowed(plan, operation, mutable = false) {
  const copy = () => mutable ? plan : structuredClone(plan);
  if(operation.op==='set'&&['ceiling','flat_ceiling','thickness'].includes(operation.field)){
    const owner=plan.buildings.find(b=>b.id===operation.building);
    if(!owner?.runs?.some(r=>r.kind==='bath'&&r.elements?.some(e=>e.upper?.type==='mirror'&&e.upper.lights)))return null;
    const preview=copy(),b=preview.buildings.find(b=>b.id===operation.building);
    const collection={ceiling:'levels',flat_ceiling:'rooms',thickness:'walls'}[operation.field];
    const p=b?.[collection]?.find(p=>p.id===operation.id);
    if(!p||['ghost','proposal'].includes(p.state))return null;
    if(operation.field==='flat_ceiling'){
      if(typeof operation.value!=='boolean')return null;
      if(operation.value)delete p.flat_ceiling;else p.flat_ceiling=false;
    }else{
      if(!Number.isFinite(operation.value)||operation.value<=0)return null;
      p[operation.field]=operation.value;
    }
    p.src={...p.src,person:true};
    return {plan:preview,building:b.id,level:p.level||p.id,touched:null};
  }
  if(operation.op==='delete_chimney' || operation.op==='delete' && plan.buildings?.find(b=>b.id===operation.building)
      ?.chimneys?.some(p=>p.id===operation.id)) {
    const preview=copy(),b=preview.buildings.find(b=>b.id===operation.building),id=operation.chimney??operation.id;
    if(!b?.chimneys?.some(p=>p.id===id))throw new LocalMissing('That chimney is missing.');
    b.chimneys=b.chimneys.filter(p=>p.id!==id);
    return {plan:preview,building:b.id,level:null,touched:null};
  }
  if(operation.op==='delete') {
    const b=plan.buildings?.find(b=>b.id===operation.building);
    for(const po of b?allPorches(b):[])for(const [collection,field] of [['columns','post'],['stairs','stair'],['doors','door'],['fireplaces','fireplace']])
      if(po[collection]?.some(p=>p.id===operation.id))return applyOne(plan,{op:'delete_porch_'+field,building:b.id,porch:po.id,[field]:operation.id},mutable);
    if(b?.runs?.some(p=>p.id===operation.id))return applyOne(plan,{op:'delete_run',building:b.id,run:operation.id},mutable);
    if(b?.stairs?.some(p=>p.id===operation.id)) {
      const preview=copy(),building=preview.buildings.find(p=>p.id===b.id);
      building.stairs=building.stairs.filter(p=>p.id!==operation.id);
      return {plan:preview,building:b.id,level:null,touched:null};
    }
  }
  // Other generic deletes retain the server's structural validation path.
  if (operation.op === 'delete' && plan.buildings?.find(b => b.id === operation.building)
      ?.fireplaces?.some(fp => fp.id === operation.id)) {
    return applyOne(plan, {op:'delete_fireplace', building:operation.building, fireplace:operation.id}, mutable);
  }
  if (operation.op === 'update_chimney') {
    const preview=copy(),b=preview.buildings.find(b=>b.id===operation.building),p=b?.chimneys?.find(p=>p.id===(operation.chimney??operation.id));
    if(!p)return null;
    // Position/material edits need the server's outline and Library validation.
    // Refuse incomplete local approximations; the normal queue supplies them.
    if('material' in operation)return null;
    for(const k of ['at','size_ft','top_ft','cap'])if(k in operation)p[k]=structuredClone(operation[k]);
    if(p.size_ft?.some(v=>!Number.isFinite(v)||v<1.5||v>8)||!Number.isFinite(p.top_ft??3)||(p.top_ft??3)<1||(p.top_ft??3)>10||typeof(p.cap??true)!=='boolean')return null;
    if(!p.at?.every(Number.isFinite))return null;
    const poly=buildingFootprint({...b,position:[0,0],rotation:0});
    if(!inPolygon(poly,...p.at)&&Math.min(...poly.map((a,i)=>projectPost(p.at,a,poly[(i+1)%poly.length]).distance))>3)return null;
    p.src={person:true};return {plan:preview,building:b.id,level:null,touched:null};
  }
  if (operation.op === 'set_foundation') {
    const preview = copy(), b = preview.buildings.find(b => b.id === operation.building);
    if (!b) throw new LocalMissing('That building is missing.');
    const f = operation.foundation;
    // Only the gizmo's offset edit is previewed; other foundation edits use the server.
    if (b.foundation?.mode !== 'auto' || f?.mode !== 'auto' || !Number.isFinite(f.offset_ft) || Math.abs(f.offset_ft) > 50
      || JSON.stringify({ ...f, offset_ft: 0 }) !== JSON.stringify({ ...b.foundation, offset_ft: 0 })) return null;
    if (f.offset_ft === (b.foundation.offset_ft || 0)) return null;
    b.foundation = structuredClone(f); b.foundation_src = { person: true };
    return { plan: preview, building: b.id, level: null, touched: null };
  }
  if (['move_building', 'rotate_building', 'move_roof', 'update_stair'].includes(operation.op)) {
    const preview = copy(), b = preview.buildings.find(b => b.id === operation.building);
    if (!b) throw new LocalMissing('That building is missing.');
    if (operation.op === 'move_building') { b.position = [...operation.to]; b.position_from = 'person'; }
    if (operation.op === 'rotate_building') {
      if (operation.about) {
        const a = (operation.rotation - (b.rotation || 0)) * Math.PI / 180, [x, y] = delta(b.position || [0, 0], operation.about);
        b.position = [operation.about[0] + x * Math.cos(a) - y * Math.sin(a), operation.about[1] + x * Math.sin(a) + y * Math.cos(a)];
      }
      b.rotation = (operation.rotation % 360 + 360) % 360; b.position_from = 'person';
    }
    if (operation.op === 'update_stair') {
      const stair = b.stairs?.find(s => s.id === operation.id);
      if (!stair) throw new LocalMissing('That stair is missing.');
      // This preview owns rigid gizmo edits; other stair fields keep their server path.
      if (Object.keys(operation).some(k => !['op', 'building', 'id', 'from', 'to', 'width', 'width_auto'].includes(k))) return null;
      let auto=!!stair.width_auto;
      if ('width' in operation) auto=operation.width==='auto'||operation.width_auto===true;
      if ('width_auto' in operation) auto=operation.width_auto===true;
      if ('width' in operation && operation.width!=='auto') stair.width=operation.width;
      if(auto)stair.width_auto=true;else delete stair.width_auto;
      if (stair.path?.length >= 3) {
        const path = moveStairPath(stair, operation.from || stair.from, operation.to || stair.to);
        if (!path) return null;
        stair.path = path;
      }
      for (const field of ['from', 'to']) if (operation[field]) stair[field] = [...operation[field]];
      if (stair.path?.length >= 3) { stair.from = [...stair.path[0]]; stair.to = [...stair.path.at(-1)]; }
      const rise = stair.rise_to - (b.levels.find(l => l.id === stair.level)?.elevation || 0);
      stair.risers = Math.ceil(rise / (7.5 / 12));
      if(stair.width_auto)Object.assign(stair,fitStairWidth(b,stair)||{});
      if(stairProblem(b,stair,plan.buildings.find(p=>p.id===b.id)))return null;
      return { plan: preview, building: b.id, level: stair.level, touched: { stairs: [stair.id] } };
    }
    if (operation.op === 'move_roof') {
      const roof = b.roofs?.find(r => r.id === operation.id);
      if (!roof) throw new LocalMissing('That roof is missing.');
      roof.area = roof.area.map(p => shifted(p, operation.by));
      for (const p of Object.values(roof.support?.at || {})) p.splice(0, 2, ...shifted(p, operation.by));
      if (roof.roof_frame) roof.roof_frame.origin = shifted(roof.roof_frame.origin, operation.by);
      roof.edges.forEach((edge, i) => {
        const a = roof.area[i], z = roof.area[(i + 1) % roof.area.length], axis = Math.abs(a[0] - z[0]) <= 1e-6 ? 0 : 1;
        if ('wall_offset' in edge) edge.wall_offset += operation.by[axis];
        if ('wall_along_offset' in edge) edge.wall_along_offset += operation.by[1 - axis];
      });
      for (const s of b.roof?.sections || []) if ((s.roof || s.id) === roof.id) {
        s.rect = s.rect.map((v, i) => v + operation.by[i % 2]);
        if (Array.isArray(s.dormer_of) && s.dormer_of.length === 4) s.dormer_of = s.dormer_of.map((v, i) => v + operation.by[i % 2]);
        if (s.roof_frame) s.roof_frame.origin = shifted(s.roof_frame.origin, operation.by);
        for (const p of Object.values(s.support?.at || {})) p.splice(0, 2, ...shifted(p, operation.by));
        s.edges?.forEach((edge, i) => {
          const axis = i % 2 === 1 ? 0 : 1;
          if ('wall_offset' in edge) edge.wall_offset += operation.by[axis];
          if ('wall_along_offset' in edge) edge.wall_along_offset += operation.by[1 - axis];
        });
      }
      for (const list of ['items', 'anchors', 'devices']) for (const p of b[list] || []) if (p.host?.roof === roof.id && 'position' in p) {
        try { p.position = hostPoint(b, p.host, p.offset || 0); } catch { /* Server judges missing hosts. */ }
      }
      const sections = new Set((b.roof?.sections || []).filter(s => (s.roof || s.id) === roof.id).map(s => s.id));
      for (const p of b.openings || []) if (p.gable && (sections.has(p.section) || p.gable.roof === roof.id)) {
        // Flatten refreshes the coordinate along the gable edge; the other
        // legacy coordinate is metadata, not the connected host's position.
        const section = b.roof?.sections?.find(s => s.id === p.section);
        const axis = section?.ridge === 'y' ? 0 : 1, key = axis ? 'y' : 'x';
        if (Number.isFinite(p[key])) p[key] += operation.by[axis];
        if (p.position) p.position = [...shifted(p.position.slice(0, 2), operation.by), p.position[2]];
      }
      return { plan: preview, building: b.id, level: roof.level, touched: { roofs: [roof.id] } };
    }
    return { plan: preview, building: b.id, level: null, touched: null };
  }
  if (operation.op === 'set' && ['base', 'floor_offset_ft'].includes(operation.field)) {
    const preview = copy(), b = preview.buildings.find(b => b.id === operation.building);
    const p = operation.field === 'base' ? b?.id === operation.id ? b : null : b?.rooms?.find(r => r.id === operation.id);
    if (!p) throw new LocalMissing('That piece is missing.');
    if (['ghost', 'proposal'].includes(p.state) || operation.value === (p[operation.field] || 0)) return null;
    if (!Number.isFinite(operation.value) || Math.abs(operation.value) > (operation.field === 'base' ? 50 : 10)) return null;
    p[operation.field] = operation.value;
    if (operation.field === 'floor_offset_ft') for (const list of ['items', 'anchors', 'devices']) for (const piece of b[list] || []) {
      if (piece.host?.floor === p.id && 'position' in piece) piece.position = hostPoint(b, piece.host, piece.offset || 0);
    }
    if (operation.field === 'floor_offset_ft') for (const opening of b.openings || []) {
      const wall = b.walls.find(w => w.id === opening.wall);
      if (!wall) continue;
      const floor = openingFloor(b, wall, opening.at);
      if (floor.offset) opening.floor_reference_ft = floor.offset; else delete opening.floor_reference_ft;
      if (floor.step_down_ft) opening.step_down_ft = floor.step_down_ft; else delete opening.step_down_ft;
    }
    return { plan: preview, building: b.id, level: p.level || null, touched: p === b ? null : { rooms: [p.id] } };
  }
  if (operation.op === 'set' && operation.field === 'plate') {
    const building = plan.buildings.find(b => b.id === operation.building), roof = building?.roofs?.find(r => r.id === operation.id);
    // Plate translates every plane, including compound roofs, without
    // round-tripping their authored edge settings through one rectangle.
    if (roof) {
      if (['ghost', 'proposal'].includes(roof.state)) return null;
      if (!Number.isFinite(operation.value) || operation.value <= 0 || operation.value > 1e5) return null;
      const preview = copy(), b = preview.buildings.find(b => b.id === operation.building);
      const next = b.roofs.find(r => r.id === roof.id);
      const sections = (b.roof?.sections || []).filter(s => (s.roof || s.id) === roof.id);
      const by = operation.value - roofPlate(b, next);
      if (!Number.isFinite(by) || by === 0) return null;
      next.plate = operation.value; (next.src ||= {}).person = true;
      for (const s of sections) {
        s.plate += by;
        if (!s.dormer_of) s.src = { ...s.src, person: true };
      }
      syncRoofChoices(b);
      for (const list of ['items', 'anchors', 'devices']) for (const p of b[list] || []) if (p.host?.roof === roof.id && 'position' in p) {
        try { p.position = hostPoint(b, p.host, p.offset || 0); } catch { /* Server judges missing hosts. */ }
      }
      const orderedLevels = [...(b.levels || [])].sort((a, c) => c.elevation - a.elevation);
      const level = sections.find(s => !s.dormer_of)?.level || roof.level || orderedLevels.find(l => l.elevation + .5 < next.plate)?.id || b.levels?.[0]?.id || null;
      return { plan: preview, building: b.id, level, touched: { roofs: sections.length ? sections.map(s => s.id) : [roof.id] } };
    }
  }
  if (operation.op === 'update_porch_sides') {
    if (!SIDES_FIELDS.some(k => k in operation)) return null;
    const preview = copy(), building = preview.buildings.find(b => b.id === operation.building);
    const porch = building && allPorches(building).find(p => p.id === operation.porch);
    const room = building?.rooms?.find(r => r.id === operation.porch && r.kind === 'porch');
    if (!building || !porch && !room) throw new LocalMissing('That porch is missing.');
    if ([porch, room].some(p => ['ghost','proposal'].includes(p?.state))) return null;
    const detail = porch || {id:room.id, polygon:structuredClone(room.polygon), level:room.level,
      floor:building.levels.find(l => l.id === room.level).elevation, columns:[]};
    const outline = room || {...detail, kind:'porch'};
    const value = structuredClone(porchSides(detail));
    for (const key of SIDES_FIELDS) if (key in operation) value[key] = structuredClone(operation[key]);
    if (operation.type === 'railing' && !('lower' in operation) && !PORCH_SIDES.railLowers.includes(value.lower)) value.lower = 'pickets';
    if (!validSides(value)) return null;
    if (value.skip) {
      const seen = new Set();
      value.skip = value.skip.filter(p => {
        const edge = skipEdge(building, outline, p);
        if (edge === null || seen.has(edge)) return false;
        seen.add(edge); return true;
      });
      if (!value.skip.length) delete value.skip;
    }
    const write = target => {
      delete target.screened;
      if (value.type === 'open' && Object.keys(value).length === 1) delete target.sides;
      else target.sides = structuredClone(value);
      (target.src ||= {}).person = true;
    };
    write(detail);
    if (!porch) (building.porches ||= []).push(detail);
    if (building.porches_detail) {
      let stored = building.porches_detail.find(p => p.id === detail.id);
      if (!stored) {
        stored = {id:detail.id, level:detail.level, polygon:structuredClone(detail.polygon), floor:detail.floor, columns:[]};
        building.porches_detail.push(stored);
      }
      write(stored);
    }
    return {plan:preview, building:building.id, level:outline.level, touched:null};
  }
  if (RUN_OPS.includes(operation.op)) {
    const preview=copy(),building=preview.buildings.find(b=>b.id===operation.building);
    if(!building)throw new LocalMissing('That building is missing.');
    if(operation.op!=='add_run'&&!building.runs?.some(r=>r.id===operation.run))throw new LocalMissing('That kitchen or built-in is missing.');
    const prior=building.runs?.find(r=>r.id===operation.run);
    const frameOf=r=>r?(floorPiece(r)?islandFrame(building,r):runFrame(building,r)):null;
    const oldLevel=frameOf(prior)?.level?.id??null;
    if(applyRunOperation(building,operation))return null;
    const current=operation.op==='add_run'?building.runs.at(-1):building.runs.find(r=>r.id===operation.run);
    return {plan:preview,building:building.id,level:current?frameOf(current)?.level?.id??null:oldLevel,touched:null};
  }
  if (ROOM_FIREPLACE_OPS.includes(operation.op)) {
    const preview=copy(),building=preview.buildings.find(b=>b.id===operation.building);
    if(!building)throw new LocalMissing('That building is missing.');
    const records=building.fireplaces||[],adding=operation.op==='add_fireplace';
    const index=records.findIndex(f=>f.id===operation.fireplace);
    if(!adding&&index<0)throw new LocalMissing('That fireplace is missing.');
    const previous=adding?{}:records[index];
    let frame=adding?null:roomFireplaceFrame(building,previous);
    if(operation.op==='delete_fireplace'){
      records.splice(index,1);
      building.items=(building.items||[]).filter(p=>p.host?.fireplace!==operation.fireplace);
    }
    else {
      if(!adding&&!ROOM_FIREPLACE_FIELDS.some(k=>k in operation))return null;
      const record=Object.fromEntries(Object.entries(previous).filter(([k])=>[...ROOM_FIREPLACE_FIELDS,'id'].includes(k)));
      for(const k of ROOM_FIREPLACE_FIELDS)if(k in operation)record[k]=structuredClone(operation[k]);
      if(adding){
        record.id=operation.id??roomFireplaceId(building);
        record.host=structuredClone(operation.host??{wall:operation.wall,side:operation.side??'left'});
        if(records.some(f=>f.id===record.id))return null;
      }
      const defaulting=adding&&record.at==null;
      if(defaulting)record.at=0;
      if(roomFireplaceRecordError(record))return null;
      if(defaulting){
        const parsed=roomFireplace(record);
        record.at=defaultRoomFireplaceAt(building,record.host.wall,record.host.side,parsed.width_ft,parsed.placement);
        if(record.at===null)return null;
      }
      if(roomFireplaceError(building,record))return null;
      frame=roomFireplaceFrame(building,record);
      // Library model capabilities are checked by the server, as on porches.
      for(const [k,v] of Object.entries(previous))if(![...ROOM_FIREPLACE_FIELDS,'id','state','why','ghost_by','normalize_why'].includes(k))record[k]=v;
      (record.src||={}).person=true;
      if(adding)records.push(record);else records[index]=record;
    }
    building.fireplaces=records;
    return {plan:preview,building:building.id,level:frame?.level?.id??null,touched:null};
  }
  if (FIREPLACE_OPS.includes(operation.op)) {
    const preview = copy(), building = preview.buildings.find(b => b.id === operation.building);
    const porch = building && allPorches(building).find(p => p.id === operation.porch);
    const room = building?.rooms?.find(r => r.id === operation.porch && r.kind === 'porch');
    if (mutable && building && !porch && !room && operation.op === 'delete_porch_fireplace')
      return {plan:preview,building:building.id,level:null,touched:null};
    if (!building || !porch && !room) throw new LocalMissing('That porch is missing.');
    if ([porch,room].some(p => ['ghost','proposal'].includes(p?.state))) return null;
    const detail = porch || {id:room.id, polygon:structuredClone(room.polygon), level:room.level,
      floor:building.levels.find(l => l.id === room.level).elevation, columns:[]};
    // Python source of truth: services.twin_plan._polygon.
    if (!room && (!Array.isArray(detail.polygon) || detail.polygon.length < 3
      || !detail.polygon.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))))
      throw new LocalMissing('That porch is missing.');
    const outline = room || {...detail, kind:'porch'};
    const records = detail.fireplaces || [], adding = operation.op === 'add_porch_fireplace';
    const index = records.findIndex((s,i) => fireplaceRef(detail,i) === operation.fireplace);
    if (!adding && index < 0) throw new LocalMissing('That fireplace is missing.');
    if (operation.op === 'update_porch_fireplace' && !FIREPLACE_FIELDS.some(k => k in operation)) return null;
    if (!mintFireplaces(detail)) return null;
    if (operation.op === 'delete_porch_fireplace') records.splice(index,1);
    else {
      const record = adding ? {id:operation.id ?? mintFireplaceId(building,detail)} : structuredClone(records[index]);
      for (const key of FIREPLACE_FIELDS) if (key in operation) record[key] = structuredClone(operation[key]);
      if (adding && allPorches(building).some(p => (p.fireplaces || []).some((s,i) => fireplaceRef(p,i) === record.id))) return null;
      const defaulting = adding && record.at == null;
      if (defaulting) record.at = [0,0];
      if (!validFireplace(record)) return null;
      if (defaulting) {
        const placement = defaultFireplaceAt(building,outline,detail,record.width_ft ?? 6,operation.edge);
        if (!placement) return null;
        Object.assign(record,placement); if(!validFireplace(record)) return null;
      }
      const side = stairSide(building,outline,record);
      if (!side) return null;
      record.at = shifted(side.a,side.axis.map(v => v*side.along));
      if (adding) records.push(record); else records[index] = record;
      if(porchFireplaceOverlapError(building,outline,{...detail,fireplaces:records}))return null;
    }
    detail.fireplaces = records; (detail.src ||= {}).person = true;
    if (!porch) (building.porches ||= []).push(detail);
    if (building.porches_detail) {
      let stored = building.porches_detail.find(p => p.id === detail.id);
      if (!stored) {
        stored = {id:detail.id,level:detail.level,polygon:structuredClone(detail.polygon),floor:detail.floor,columns:[]};
        building.porches_detail.push(stored);
      }
      stored.fireplaces = structuredClone(records); (stored.src ||= {}).person = true;
    }
    return {plan:preview,building:building.id,level:outline.level,touched:null};
  }
  if (DOOR_OPS.includes(operation.op)) {
    const preview = copy(), building = preview.buildings.find(b => b.id === operation.building);
    const porch = building && allPorches(building).find(p => p.id === operation.porch);
    const room = building?.rooms?.find(r => r.id === operation.porch && r.kind === 'porch');
    if (mutable && building && !porch && !room && operation.op === 'delete_porch_door')
      return {plan:preview,building:building.id,level:null,touched:null};
    if (!building || !porch && !room) throw new LocalMissing('That porch is missing.');
    if ([porch,room].some(p => ['ghost','proposal'].includes(p?.state))) return null;
    const detail = porch || {id:room.id, polygon:structuredClone(room.polygon), level:room.level,
      floor:building.levels.find(l => l.id === room.level).elevation, columns:[]};
    // Python source of truth: services.twin_plan._polygon.
    if (!room && (!Array.isArray(detail.polygon) || detail.polygon.length < 3
      || !detail.polygon.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))))
      throw new LocalMissing('That porch is missing.');
    const outline = room || {...detail, kind:'porch'};
    const records = detail.doors || [], adding = operation.op === 'add_porch_door';
    const index = records.findIndex((s,i) => doorRef(detail,i) === operation.door);
    if (!adding && index < 0) throw new LocalMissing('That door is missing.');
    if (operation.op === 'update_porch_door' && !DOOR_FIELDS.some(k => k in operation)) return null;
    if (!mintDoors(detail)) return null;
    if (operation.op === 'delete_porch_door') records.splice(index,1);
    else {
      const record = adding ? {id:operation.id ?? mintDoorId(building,detail)} : structuredClone(records[index]);
      for (const key of DOOR_FIELDS) if (key in operation) record[key] = structuredClone(operation[key]);
      if (adding && allPorches(building).some(p => (p.doors || []).some((s,i) => doorRef(p,i) === record.id))) return null;
      const defaulting = adding && record.at == null;
      if (defaulting) record.at = [0,0];
      if (!validDoor(record)) return null;
      if (defaulting) {
        const placement = defaultDoorAt(building,outline,detail,record.width_ft ?? 3,operation.edge);
        if (!placement) return null;
        Object.assign(record,placement); if(!validDoor(record)) return null;
      }
      const side = stairSide(building,outline,record);
      if (!side) return null;
      record.at = shifted(side.a,side.axis.map(v => v*side.along));
      const frame = porchDoorFrame(building,outline,record);
      if (records.some((s,i) => {
        const other = porchDoorFrame(building,outline,s);
        return i !== index && other && other.edge === frame.edge
          && Math.min(frame.start+frame.length,other.start+other.length) > Math.max(frame.start,other.start)+1e-9;
      })) return null;
      if (adding) records.push(record); else records[index] = record;
    }
    if(operation.op!=='delete_porch_door'&&porchFireplaceOverlapError(building,outline,{...detail,doors:records}))return null;
    detail.doors = records; (detail.src ||= {}).person = true;
    if (!porch) (building.porches ||= []).push(detail);
    if (building.porches_detail) {
      let stored = building.porches_detail.find(p => p.id === detail.id);
      if (!stored) {
        stored = {id:detail.id,level:detail.level,polygon:structuredClone(detail.polygon),floor:detail.floor,columns:[]};
        building.porches_detail.push(stored);
      }
      stored.doors = structuredClone(records); (stored.src ||= {}).person = true;
    }
    return {plan:preview,building:building.id,level:outline.level,touched:null};
  }
  if (STAIR_OPS.includes(operation.op)) {
    const preview = copy(), building = preview.buildings.find(b => b.id === operation.building);
    const porch = building && allPorches(building).find(p => p.id === operation.porch);
    const room = building?.rooms?.find(r => r.id === operation.porch && r.kind === 'porch');
    if (mutable && building && !porch && !room && operation.op === 'delete_porch_stair')
      return {plan:preview,building:building.id,level:null,touched:null};
    if (!building || !porch && !room) throw new LocalMissing('That porch is missing.');
    if ([porch,room].some(p => ['ghost','proposal'].includes(p?.state))) return null;
    const detail = porch || {id:room.id, polygon:structuredClone(room.polygon), level:room.level,
      floor:building.levels.find(l => l.id === room.level).elevation, columns:[]};
    // Python source of truth: services.twin_plan._polygon.
    if (!room && (!Array.isArray(detail.polygon) || detail.polygon.length < 3
      || !detail.polygon.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))))
      throw new LocalMissing('That porch is missing.');
    const outline = room || {...detail, kind:'porch'};
    const records = detail.stairs || [], adding = operation.op === 'add_porch_stair';
    const index = records.findIndex((s,i) => stairRef(detail,i) === operation.stair);
    if (!adding && index < 0) throw new LocalMissing('That stair is missing.');
    if (operation.op === 'update_porch_stair' && !STAIR_FIELDS.some(k => k in operation)) return null;
    if (!mintStairs(detail)) return null;
    if (operation.op === 'delete_porch_stair') records.splice(index,1);
    else {
      const record = adding ? {id:operation.id ?? mintStairId(building,detail)} : structuredClone(records[index]);
      for (const key of STAIR_FIELDS) if (key in operation) record[key] = structuredClone(operation[key]);
      if (adding && allPorches(building).some(p => (p.stairs || []).some((s,i) => stairRef(p,i) === record.id))) return null;
      const defaulting = adding && record.at == null;
      if (defaulting) record.at = [0,0];
      if (!validStair(record)) return null;
      if (defaulting) {
        const placement = defaultStairAt(building,outline,records,record.width_ft);
        if (!placement) return null;
        Object.assign(record,placement);
        const chosen=stairSide(building,outline,record);
        if(chosen) {
          const centre=firstCentreOnEdge(building,outline,detail,chosen.edge,'doors');
          const intervals=records.map(s=>porchStairFrame(building,outline,s)).filter(f=>f?.edge===chosen.edge)
            .map(f=>[f.start,f.start+f.length]);
          const centred=centredPlacement(building,outline,chosen.edge,centre,record.width_ft,intervals);
          if(centred) Object.assign(record,centred);
        }
      }
      const side = stairSide(building,outline,record);
      if (!side) return null;
      record.at = shifted(side.a,side.axis.map(v => v*side.along));
      const frame = porchStairFrame(building,outline,record);
      if (records.some((s,i) => {
        const other = porchStairFrame(building,outline,s);
        return i !== index && other && other.edge === frame.edge
          && Math.min(frame.start+frame.length,other.start+other.length) > Math.max(frame.start,other.start)+1e-9;
      })) return null;
      if (adding) records.push(record); else records[index] = record;
    }
    if(operation.op!=='delete_porch_stair'&&porchFireplaceOverlapError(building,outline,{...detail,stairs:records}))return null;
    detail.stairs = records; (detail.src ||= {}).person = true;
    if (!porch) (building.porches ||= []).push(detail);
    if (building.porches_detail) {
      let stored = building.porches_detail.find(p => p.id === detail.id);
      if (!stored) {
        stored = {id:detail.id,level:detail.level,polygon:structuredClone(detail.polygon),floor:detail.floor,columns:[]};
        building.porches_detail.push(stored);
      }
      stored.stairs = structuredClone(records); (stored.src ||= {}).person = true;
    }
    return {plan:preview,building:building.id,level:outline.level,touched:null};
  }
  if (operation.op === 'set_yard_look') {
    if (Object.hasOwn(operation, 'replace') && typeof operation.replace !== 'boolean') return null;
    const { part, values } = operation, specs = ['lawn', 'water'].includes(part) && YARD_LOOK_FIELDS[part];
    if (!specs || !values || typeof values !== 'object' || Array.isArray(values)) return null;
    const preview = copy(), site = preview.site ||= {}, look = { ...site.look };
    const current = operation.replace ? {} : part === 'lawn' ? normalizeLook(part, look[part]) : { ...look[part] };
    let migrated = values;
    if (part === 'lawn') {
      if (['density', 'scale', 'blades_per_sqft', 'width_mm', 'blades_near_ft', 'blades_far_ft'].some(key =>
        Object.hasOwn(values, key) && values[key] !== null && !Number.isFinite(values[key]))) return null;
      if (['blades_near_ft', 'blades_far_ft'].some(key => Object.hasOwn(values, key)) &&
        (!['blades_near_ft', 'blades_far_ft'].every(key => Object.hasOwn(values, key)) ||
          (values.blades_near_ft === null) !== (values.blades_far_ft === null))) return null;
      const type = Object.hasOwn(values, 'type') ? values.type : current.type;
      migrated = migrateLawnLook({...values, type});
      if (!Object.hasOwn(values, 'type')) delete migrated.type;
      for (const [old, key] of [['density', 'blades_per_sqft'], ['scale', 'width_mm']])
        if (values[old] === null && !Object.hasOwn(migrated, key)) migrated[key] = null;
    }
    const clean = normalizeLook(part, migrated);
    // The server supplies plain refusal words. Do not preview an invalid member.
    if (Object.entries(migrated).some(([key, value]) => !Object.hasOwn(specs, key) || value !== null && !Object.hasOwn(clean, key))) return null;
    for (const [key, value] of Object.entries(migrated)) if (value === null) delete current[key];
    Object.assign(current, clean);
    // Match the server when a slider is saved on a legacy preset lawn.
    if (typeof current.type === 'string' && Object.hasOwn(specs.type?.aliases || {}, current.type))
      current.type = specs.type.aliases[current.type];
    if (Object.keys(current).length) look[part] = current; else delete look[part];
    if (Object.keys(look).length) site.look = look; else delete site.look;
    return { plan: preview, building: null, level: null, touched: null };
  }
  if (['add_porch_post', 'update_porch_post', 'delete_porch_post'].includes(operation.op)) {
    const preview = copy(), building = preview.buildings.find(b => b.id === operation.building);
    const porch = building && allPorches(building).find(p => p.id === operation.porch);
    const room = building?.rooms?.find(r => r.id === operation.porch && r.kind === 'porch');
    if (!building || !porch && !room) throw new LocalMissing('That porch is missing.');
    if ([porch, room].some(p => ['ghost', 'proposal'].includes(p?.state))) return null;
    const detail = porch || { id: room.id, polygon: structuredClone(room.polygon), level: room.level,
      floor: building.levels.find(l => l.id === room.level).elevation, columns: [] };
    const columns = detail.columns || [], adding = operation.op === 'add_porch_post';
    const index = columns.findIndex((c, i) => postRef(detail, i) === operation.post);
    if (!adding && index < 0) throw new LocalMissing('That post is missing.');
    if (operation.op === 'update_porch_post' && !('at' in operation || 'size' in operation)) return null;
    if ('at' in operation && (!Array.isArray(operation.at) || operation.at.length !== 2 || !operation.at.every(v => Number.isFinite(v) && Math.abs(v) <= 1e5))) return null;
    if ('size' in operation && (!Number.isFinite(operation.size) || operation.size < .05 || operation.size > 3)) return null;
    const ids = postIds(building);
    if (adding && (columns.length >= 40 || 'id' in operation &&
      (typeof operation.id !== 'string' || !operation.id.startsWith('post:') || [...operation.id].length > 120 || ids.has(operation.id)))) return null;
    if ('id' in operation) ids.add(operation.id);
    const mint = () => mintPostId(detail);
    let at, size;
    if (adding) {
      size = 'size' in operation ? operation.size : commonPostSize(detail);
      if (!Number.isFinite(size) || size < .05 || size > 3) return null;
      at = 'at' in operation ? [...operation.at] : defaultPostAt(building, detail, size);
      if (!at) return null;
    }
    if (!mintColumns(building,detail)) return null;
    detail.columns = columns;
    if (adding) { const id = 'id' in operation ? operation.id : mint(); if (!('id' in operation) && ids.has(id)) return null; columns.push({ id, at, size }); }
    else if (operation.op === 'delete_porch_post') columns.splice(index, 1);
    else for (const key of ['at', 'size']) if (key in operation) columns[index][key] = structuredClone(operation[key]);
    detail.columns = columns; (detail.src ||= {}).person = true;
    if (!porch) (building.porches ||= []).push(detail);
    // The flat bridge also retains connected details. Keep that source copy
    // in sync without copying renderer-derived foundation fields into it.
    if (building.porches_detail) {
      let stored = building.porches_detail.find(p => p.id === detail.id);
      if (!stored) {
        stored = { id: detail.id, level: detail.level || room?.level, polygon: structuredClone(detail.polygon), floor: detail.floor, columns: [] };
        building.porches_detail.push(stored);
      }
      stored.columns = structuredClone(columns); (stored.src ||= {}).person = true;
    }
    return { plan: preview, building: building.id, level: detail.level || room?.level, touched: null };
  }
  if (operation.op === 'set_room_kind' && operation.kind === 'porch') {
    const preview=copy(),b=preview.buildings.find(b=>b.id===operation.building),room=b?.rooms.find(r=>r.id===operation.room);
    if(!room)throw new LocalMissing('That room is missing.');
    room.kind='porch';room.foundation ||= porchFoundation();
    if(!allPorches(b).some(p=>p.id===room.id)) {
      const detail={id:room.id,name:room.name,level:room.level,polygon:structuredClone(room.polygon),floor:b.levels.find(l=>l.id===room.level).elevation,
        state:room.state||'settled',screened:false,columns:room.polygon.map(p=>({at:[...p],size:.5,shape:'square'}))};
      (b.porches||=[]).push(detail);(b.porches_detail||=[]).push(structuredClone(detail));
    }
    return {plan:preview,building:b.id,level:room.level,touched:null};
  }
  if (operation.op === 'move_joints') {
    const preview = copy(), b = preview.buildings.find(b => b.id === operation.building);
    if (!b) throw new LocalMissing(`Missing building: ${operation.building}`);
    const moved = new Set();
    for (const { joint, to } of operation.joints) {
      const p = b.joints.find(p => p.id === joint);
      if (!p) throw new LocalMissing(`Missing joint: ${joint}`);
      p.at = [...to];
      moved.add(joint);
    }
    const touched = piecesOnMovedJoints(b, moved);
    const wallIds = new Set(touched.walls), roomIds = new Set(touched.rooms);
    // Rebuild the flat geometry once, carrying each shared joint only once.
    const positions = new Map(b.joints.map(j => [j.id, j.at]));
    for (const wall of b.walls) {
      if (!wallIds.has(wall.id)) continue;
      const [from, to] = wall.joints.map(id => positions.get(id));
      if (Math.hypot(...delta(to, from)) < 1e-6) return null;
      if (wall.footprint) wall.footprint = wall.footprint.map((p, i) => shifted(p,
        delta(i === 0 || i === 3 ? from : to, i === 0 || i === 3 ? wall.from : wall.to)));
      wall.from = [...from]; wall.to = [...to];
    }
    for (const room of b.rooms) if (roomIds.has(room.id) && room.joints?.every(id => positions.has(id)))
      room.polygon = room.joints.map(id => [...positions.get(id)]);
    for (const level of b.levels) if (level.footprint?.every(id => positions.has(id)))
      level.outline = level.footprint.map(id => [...positions.get(id)]);
    for (const list of ['openings', 'anchors', 'items']) for (const p of b[list] || []) {
      if (!p.host || !touched[list].includes(p.id) || !('position' in p)) continue;
      try { p.position = hostPoint(b, p.host, p.offset || 0); } catch { /* The server judges it. */ }
    }
    weldMove(preview, b.id, moved);
    const jointLevels = [...new Set([...moved].map(id => b.joints.find(j => j.id === id)?.level).filter(Boolean))];
    return { plan: preview, building: b.id, level: jointLevels.length === 1 ? jointLevels[0] : null, touched };
  }
  if (operation.op === 'set') {
    const ROOF_FIELDS = ['kind', 'pitch', 'plate', 'overhang', 'ridge', 'low_side', 'ends', 'gambrel'];
    const field = operation.field, targetId = operation.id ?? operation.piece;
    if (!ROOF_FIELDS.includes(field)) return null;
    const preview = copy(), b = preview.buildings.find(b => b.id === operation.building);
    if (!b) return null;
    const directRoof = b.roofs?.find(r => r.id === targetId);
    const directSection = b.roof?.sections?.find(s => s.id === targetId && !s.dormer_of);
    if (!directRoof && !directSection) return null;
    const roofId = directRoof?.id ?? directSection.roof ?? directSection.id;
    const roof = b.roofs?.find(r => r.id === roofId);
    if (roof?.area && roof.area.length !== 4) return null;
    const sections = (b.roof?.sections || []).filter(s => !s.dormer_of && (s.roof || s.id) === roofId);
    const section = directSection || (sections.length === 1 ? sections[0] : null);
    if (!section) return null;
    const syncRoof = roof && (directRoof || section.id === roofId) ? roof : null;
    if ([section, syncRoof].some(p => ['ghost', 'proposal'].includes(p?.state)) || !section.rect?.length) return null;
    // Grouped porch overhangs re-derive every intact leg and its corner edge offsets on the server.
    const roofGroup = section.roof_group || roof?.roof_group;
    const groupedRoofs = roofGroup ? new Set([
      ...(b.roofs || []).filter(r => r.roof_group === roofGroup && r.state !== 'proposal').map(r => r.id),
      ...(b.roof?.sections || []).filter(s => !s.dormer_of && s.roof_group === roofGroup && s.state !== 'proposal').map(s => s.roof || s.id),
    ]) : null;
    if (field === 'overhang' && groupedRoofs?.size > 1) return null;
    // Dormer geometry depends on the parent's crest when form/direction changes;
    // keep those rare cases on the server path while symmetric pitch/plate/overhang apply locally.
    const hasDormer = (b.dormers || []).some(d => d.roof === roofId)
      || (b.roof?.sections || []).some(s => s.dormer_of && (s.roof || s.id) === roofId);
    if (hasDormer && (['kind', 'ridge', 'low_side', 'ends'].includes(field) || field === 'pitch' && section.pitches)) return null;
    const value = operation.value;
    if (field === 'plate' && (!Number.isFinite(value) || value <= 0)) return null;
    if (field === 'overhang' && (!Number.isFinite(value) || value < 0 || value > 4)) return null;
    if (field === 'pitch') {
      const min = section.kind === 'flat' ? 0 : 1, max = section.kind === 'flat' ? 0 : 24;
      if (!Number.isFinite(value) || value < min || value > max) return null;
    }
    if (field === 'kind' && !['hip', 'gable', 'shed', 'flat'].includes(value)) return null;
    if (field === 'ridge' && !['x', 'y'].includes(value)) return null;
    if (field === 'low_side' && !['x0', 'x1', 'y0', 'y1'].includes(value)) return null;
    if (field === 'ends') {
      const allowed = [`${section.ridge}0`, `${section.ridge}1`];
      if (!['gable', 'hip'].includes(section.kind) || !value || typeof value !== 'object' || Array.isArray(value)
          || Object.entries(value).some(([end, style]) => !allowed.includes(end) || !['gable', 'hip', 'clip'].includes(style))) return null;
      for (const o of b.openings || []) if (o.section === section.id && o.gable) {
        const end = `${section.ridge}${o.gable === 'front' ? 0 : 1}`;
        if ((value[end] ?? section.kind) === 'hip') return null;
      }
    }
    if (JSON.stringify(section[field] ?? null) === JSON.stringify(value)) return null;
    const sides = ['y0', 'x1', 'y1', 'x0'];
    const sectionEdgeSetting = (s, side) => {
      const ridge = s.ridge || 'x', ends = [`${ridge}0`, `${ridge}1`];
      if (s.kind === 'shed') return side === s.low_side ? 'sloped' : 'gable';
      if (['gable', 'hip'].includes(s.kind) && ends.includes(side)) {
        const setting = s.ends?.[side] ?? s.kind;
        return setting === 'hip' ? 'sloped' : setting;
      }
      return 'sloped';
    };
    const gableEdgesOf = s => sides.filter(side => ['gable', 'clip', 'clipped'].includes(sectionEdgeSetting(s, side))).join(',');
    const unitKey = section.roof_group || section.roof || section.id;
    const unitSections = new Set((b.roof?.sections || [])
      .filter(s => (s.roof_group || s.roof || s.id) === unitKey).map(s => s.id));
    const oldGableEdges = gableEdgesOf(section);
    const oldPlate = section.plate, oldRoof = field === 'kind' ? structuredClone(section) : null;
    const closedEnds = Object.fromEntries(Object.entries(section.ends || {}).filter(([k]) => /^\d+$/.test(k)));
    section[field] = structuredClone(value);
    if(field==='gambrel' && value===null)delete section.gambrel;
    if (field === 'ridge' && section.ends) {
      section.ends = Object.fromEntries(Object.entries(section.ends).filter(([k]) => !/^\d+$/.test(k))
        .map(([end, style]) => [`${value}${end.slice(-1)}`, style]));
    }
    if (field === 'pitch') { section.pitch_source = 'person'; delete section.pitches; }
    if (field === 'kind') {
      if (['shed', 'flat'].includes(value) || value === 'hip' && section.ends
          && Object.entries(section.ends).filter(([k]) => !/^\d+$/.test(k)).every(([, s]) => s === 'gable'))
        delete section.ends;
      if (['hip', 'gable'].includes(value)) section.ridge ||= 'y';
      else if (value === 'shed') section.low_side ||= 'x0';
      section.pitch = value === 'flat' ? 0 : Math.max(1, section.pitch);
      for (const o of b.openings || []) if (o.section === section.id && o.gable) {
        const end = `${oldRoof.ridge}${o.gable === 'front' ? 0 : 1}`;
        if (['gable', 'clip'].includes(oldRoof.ends?.[end] ?? oldRoof.kind)
            && (['shed', 'flat'].includes(value) || (section.ends?.[end] ?? value) === 'hip')) return null;
      }
    }
    if (['kind', 'ridge', 'low_side', 'ends'].includes(field)
        && gableEdgesOf(section) !== oldGableEdges
        && (b.openings || []).some(p => unitSections.has(p.section) && p.gable)) return null;
    if (Object.keys(closedEnds).length) section.ends = { ...(section.ends || {}), ...closedEnds };
    if(gambrelProblem(section))return null;
    section.src = { ...section.src, person: true };
    if (syncRoof) {
      for (const key of ['kind', 'pitch', 'ridge', 'pitch_source', 'plate', 'overhang', 'gable_ends', 'gambrel']) {
        if (key in section) syncRoof[key] = structuredClone(section[key]);
        else delete syncRoof[key];
      }
      if (syncRoof.area?.length === 4 && Array.isArray(syncRoof.edges)) {
        const edgeIdx = rectangleEdgeIndices(syncRoof.area, section.rect);
        for (const side of sides) {
          const i = edgeIdx[side];
          if (i == null || !syncRoof.edges[i]) continue;
          const setting = sectionEdgeSetting(section, side);
          if (syncRoof.edges[i].gutter && setting !== 'sloped') return null;
          syncRoof.edges[i].setting = setting;
          syncRoof.edges[i].pitch = section.kind === 'flat' ? 0 : (section.pitches?.[side] ?? section.pitch);
        }
      }
      syncRoof.src = { ...syncRoof.src, person: true };
    }
    if (Array.isArray(section.edges) && section.edges.length === 4) {
      for (const [i, side] of sides.entries()) {
        if (!section.edges[i]) continue;
        const setting = sectionEdgeSetting(section, side);
        if (section.edges[i].gutter && setting !== 'sloped') return null;
        section.edges[i].setting = setting;
        section.edges[i].pitch = section.kind === 'flat' ? 0 : (section.pitches?.[side] ?? section.pitch);
      }
    }
    if (field === 'plate' && section.plate !== oldPlate) {
      for (const d of b.roof?.sections || []) if (d.dormer_of && (d.roof || d.id) === roofId) d.plate += section.plate - oldPlate;
      for (const list of ['items', 'anchors', 'devices']) for (const p of b[list] || []) if (p.host?.roof === roofId && 'position' in p) {
        try { p.position = hostPoint(b, p.host, p.offset || 0); } catch { /* Server judges missing hosts. */ }
      }
    }
    if (field === 'overhang') {
      for (const d of b.roof?.sections || []) if (d.dormer_of && (d.roof || d.id) === roofId) {
        const record = b.dormers?.find(row => row.id === d.id);
        if (!record || !('overhang' in record)) d.overhang = section.overhang;
      }
    }
    syncRoofChoices(b);
    const orderedLevels = [...(b.levels || [])].sort((a, c) => c.elevation - a.elevation);
    const levelId = section.level || roof?.level || orderedLevels.find(l => l.elevation + .5 < section.plate)?.id || b.levels?.[0]?.id || null;
    return { plan: preview, building: b.id, level: levelId, touched: { roofs: [section.id] } };
  }
  if (['add_grade_mark', 'update_grade_mark', 'delete_grade_mark'].includes(operation.op)) {
    const beforeMark = plan.site?.grade_marks?.find(m => m.id === operation.id);
    const preview = copy(), marks = structuredClone(preview.site.grade_marks || []);
    preview.site.grade_marks = marks; // Also replace the array in mutable batch previews.
    let mark;
    if (operation.op === 'add_grade_mark') {
      if (marks.length >= 60) throw new LocalMissing('A lot can have at most 60 elevation points and lines.');
      if (typeof operation.id !== 'string' || !operation.id.length || operation.id.length > 100)
        throw new LocalMissing('The server must assign the elevation mark id.');
      if (Object.values(preview.site).some(rows => Array.isArray(rows) && rows.some(p => p?.id === operation.id) || rows?.id === operation.id))
        throw new LocalMissing('That piece id already exists.');
      mark = { id: operation.id, kind: operation.kind }; marks.push(mark);
    } else {
      mark = marks.find(m => m.id === operation.id);
      if (!mark) throw new LocalMissing('That elevation point or line is missing.');
      if (operation.op === 'update_grade_mark' && 'kind' in operation && operation.kind !== mark.kind)
        throw new LocalMissing('Keep the elevation mark kind, or delete it and add a new point or line.');
    }
    if (operation.op === 'delete_grade_mark') marks.splice(marks.indexOf(mark), 1);
    else {
      for (const k of ['points', 'heights', 'blends']) if (k in operation) mark[k] = structuredClone(operation[k]);
      const error = gradeMarkError(mark); if (error) throw new LocalMissing(error);
      if (operation.require_inside && preview.site.lot) throw new LocalMissing('The server must check that the elevation points and lines stay inside the lot.');
      mark.src = { person: true };
    }
    markNeedsServer(preview, [beforeMark, operation.op === 'delete_grade_mark' ? null : mark]);
    return { plan: preview, building: null, level: null, touched: null };
  }
  if (operation.op === 'update_pad' || operation.op === 'update_pool_feature') {
    const preview = copy(), pieces = operation.op === 'update_pad' ? preview.site.terraces : preview.site.pool?.features;
    const p = pieces?.find(p => p.id === operation.id);
    if (!p) throw new LocalMissing(`Missing piece: ${operation.id}`);
    for (const [k, v] of Object.entries(operation)) if (!['op', 'id'].includes(k)) p[k] = structuredClone(v);
    if (operation.op === 'update_pad') {
      if ('blend' in operation && !('blends' in operation)) delete p.blends;
      const error = padSlopeError(p);
      if (error) throw new LocalMissing(error);
    }
    return { plan: preview, building: null, level: null, touched: null };
  }
  if (operation.op === 'resize_opening' || operation.op === 'move_hosted' && !operation.host
      && plan.buildings.find(b => b.id === operation.building)?.openings?.some(p => p.id === operation.id)) {
    const preview = copy(), b = preview.buildings.find(b => b.id === operation.building), p = b?.openings?.find(p => p.id === operation.id);
    if (!p) throw new LocalMissing(`Missing opening: ${operation.id}`);
    Object.assign(p,openingPatch(p,Object.fromEntries(['at','width','sill','head'].filter(k=>k in operation).map(k=>[k,operation[k]]))));
    if (p.section && p.gable && 'at' in operation) {
      const section = b.roof?.sections?.find(s => s.id === p.section);
      const roof = section && b.roofs?.find(r => r.id === (section.roof || section.id));
      if (section?.rect?.length === 4) {
        const axis = section.ridge === 'y' ? 1 : 0, other = 1 - axis;
        const end = section.rect[axis + (p.gable === 'front' ? 0 : 2)];
        const area = roof?.area;
        let a = null, z = null;
        if (area?.length >= 3) {
          for (let i = 0; i < area.length; i++) {
            const p0 = area[i], p1 = area[(i + 1) % area.length];
            if (Math.abs(p0[axis] - end) < 1e-4 && Math.abs(p1[axis] - end) < 1e-4
                && Math.max(p0[other], p1[other]) > section.rect[other] - 1e-4
                && Math.min(p0[other], p1[other]) < section.rect[other + 2] + 1e-4) { a = p0; z = p1; break; }
          }
        }
        if (!a) {
          a = axis === 0 ? [end, p.gable === 'front' ? section.rect[3] : section.rect[1]] : [p.gable === 'front' ? section.rect[0] : section.rect[2], end];
          z = axis === 0 ? [end, p.gable === 'front' ? section.rect[1] : section.rect[3]] : [p.gable === 'front' ? section.rect[2] : section.rect[0], end];
        }
        const length = Math.hypot(z[0] - a[0], z[1] - a[1]);
        if (length > EPS) p[axis === 0 ? 'y' : 'x'] = a[other] + (z[other] - a[other]) * p.at / length;
      }
    }
    const section = p.section ? b.roof?.sections?.find(s => s.id === p.section) : null;
    const level = b.walls.find(w => w.id === p.wall)?.level || section?.level || b.levels?.[0]?.id || null;
    return { plan: preview, building: b.id, level, touched: { openings: [p.id] } };
  }
  if (operation.op === 'split_wall') return splitWall(plan, operation);
  if (operation.op === 'place_device') {
    // Gizmo drags update an existing placement. New placements still wait for
    // the server, which owns device identity and binding validation.
    const preview = copy(), building = preview.buildings.find(b => b.id === operation.building);
    const piece = (building?.devices || (!operation.building && preview.site?.devices))?.find(p => p.device === operation.device);
    if (!piece || !operation.host || operation.anchor) return null;
    piece.host = structuredClone(operation.host);
    delete piece.position;
    for (const key of ['offset', 'rotation', 'facing_deg', 'orientation']) if (operation[key] !== undefined) piece[key] = operation[key];
    const opening = building?.openings?.find(p => p.id === piece.host.opening);
    return { plan: preview, building: building?.id || null,
      level: building?.walls.find(w => w.id === (piece.host.wall || opening?.wall || opening?.host?.wall))?.level
        || building?.rooms.find(r => r.id === (piece.host.floor || piece.host.ceiling))?.level
        || building?.roofs?.find(r => r.id === piece.host.roof)?.level || building?.levels?.[0]?.id || null,
      touched: building ? { devices: [piece.id] } : { site: ['devices'] } };
  }
  if (operation.op === 'set_object' || operation.op === 'move_hosted') {
    // Opening slides use {at}, not a replacement object host.
    const preview = copy(), building = preview.buildings.find(b => b.id === operation.building);
    const list = building && ['items', 'anchors', 'openings', ...(operation.op==='move_hosted'?['devices']:[])].find(name => building[name]?.some(p => p.id === operation.id));
    const site = !operation.building && sitePieces(preview.site?.[operation.list]);
    const piece = list ? building[list].find(p => p.id === operation.id) : site && (operation.id ? site.find(p => p.id === operation.id) : site[operation.index]);
    if (!piece) throw new LocalMissing(`Missing object: ${operation.id || operation.list}`);
    if (operation.op === 'move_hosted' && ('host' in operation ? !operation.host : !piece.host)) return null;
    const properties = operation.op === 'move_hosted' ? {
      host: { ...(operation.host || piece.host), ...Object.fromEntries(['at', 'z'].filter(k => k in operation).map(k => [k, operation[k]])) },
      ...('offset' in operation ? { offset: operation.offset } : {}) } : operation.properties;
    if (properties?.host?.fireplace && list !== 'items') throw new LocalMissing('Only items can hang on a fireplace.');
    if (properties?.host?.piece) {
      if (!['items','devices'].includes(list) && !(operation.list==='furniture'&&!building)) throw new LocalMissing('Only items and devices can hang on a piece.');
      const h=properties.host,vector=v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite);
      if (!!h.piece.site===!!building)throw new LocalMissing('Building and site items need surfaces in their own space.');
      if (!pieceFrame(building || preview,h.piece)) throw new LocalMissing('The host piece is missing.');
      if (!vector(h.at)||!vector(h.normal)||Math.abs(Math.hypot(...h.normal)-1)>1e-3) return null;
    }
    if (!properties || Object.keys(properties).some(k => !['pitch', 'roll', 'rotation', 'scale', 'scale_axes', 'elevation', 'mirror_x', 'mirror_y', 'host',
      ...(operation.op === 'move_hosted' ? ['offset'] : [])].includes(k))) return null;
    if (piece.device && Object.keys(properties).some(k => !['host', 'rotation', 'elevation'].includes(k)
      && !(operation.op === 'move_hosted' && k === 'offset')
      && !(piece.host && ['pitch', 'roll'].includes(k) && properties[k] === 0))) throw new LocalMissing(`Missing object: ${operation.id || operation.list}`);
    if (piece.host && ['pitch', 'roll'].some(k => k in properties && properties[k] !== 0)) throw new LocalMissing('Pitch and roll belong to free objects.');
    if (properties.host && (piece.pitch || piece.roll) && !sameHostSurface(piece.host, properties.host)) throw new LocalMissing('Clear pitch and roll before choosing a host surface.');
    Object.assign(piece, structuredClone(properties));
    for (const key of ['mirror_x', 'mirror_y']) if (properties[key] === false) delete piece[key];
    if (piece.host && building && 'position' in piece) {
      try { piece.position = hostPoint(building, piece.host, piece.offset || 0); } catch { /* Server judges missing hosts. */ }
    }
    const opening = building?.openings?.find(p => p.id === piece.host?.opening);
    const fp = building?.fireplaces?.find(f => f.id === piece.host?.fireplace);
    return { plan: preview, building: building?.id || null, level: (piece.host?.piece && pieceFrame(building,piece.host.piece)?.level) || building?.walls.find(w => w.id === (piece.wall || piece.host?.wall || fp?.host?.wall || opening?.wall || opening?.host?.wall))?.level
      || building?.rooms.find(r => r.id === (piece.host?.floor || piece.host?.ceiling))?.level
      || building?.roofs?.find(r => r.id === piece.host?.roof)?.level || (!piece.host && piece.level) || building?.levels[0]?.id || null,
      touched: list ? { [list]: [piece.id] } : { site: [operation.list] } };
  }
  const validBedSeed = v => Number.isInteger(v) && v >= 0 && v <= 2147483647;
  const validBedHole = v => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite) && v[2] >= 0.1 && v[2] <= 20;
  const validBedPin = v => !!v && typeof v === 'object' && !Array.isArray(v)
    && typeof v.row === 'string' && v.row.length > 0
    && Array.isArray(v.at) && v.at.length === 2 && v.at.every(Number.isFinite)
    && Array.isArray(v.size) && v.size.length === 3 && v.size.every(n => Number.isFinite(n) && n >= 0.2 && n <= 60)
    && Number.isFinite(v.rotation) && validBedSeed(v.seed)
    && (!Object.hasOwn(v, 'from') || validBedHole(v.from));
  const cleanBedPin = p => ({
    row: p.row, at: [p.at[0], p.at[1]], size: [p.size[0], p.size[1], p.size[2]],
    rotation: p.rotation, seed: p.seed,
    ...(Object.hasOwn(p, 'from') ? {from: [p.from[0], p.from[1], p.from[2]]} : {}),
  });
  if (['set_bed_plants', 'shuffle_bed_plants', 'make_bed_plants_editable', 'make_bed_plant_editable'].includes(operation.op)) {
    if (operation.list && operation.list !== 'beds') return null;
    if (operation.op === 'shuffle_bed_plants' && operation.seed === undefined) return null; // Server chooses and persists the random seed.
    const preview = copy(), bed = (preview.site?.beds || []).find(p => p.id === operation.id);
    if (!bed) throw new LocalMissing(`Missing bed: ${operation.id}`);
    if (operation.op === 'set_bed_plants' || operation.op === 'shuffle_bed_plants') {
      if (operation.plants?.mix === null) delete bed.plants;
      else {
        const change = operation.op === 'shuffle_bed_plants' ? {seed:operation.seed} : operation.plants;
        if (!change || typeof change !== 'object' || Array.isArray(change)) return null;
        if (Object.keys(change).some(k => !['mix', 'seed', 'holes', 'pins', 'fill'].includes(k))) return null;
        if (!(change.mix || bed.plants?.mix)) return null;
        if (Object.hasOwn(change, 'seed') && !validBedSeed(change.seed)) return null;
        if (Object.hasOwn(change,'fill') && change.fill !== null && (!Number.isFinite(change.fill) || change.fill < .1 || change.fill > 1)) return null;
        if (Object.hasOwn(change, 'holes') && (!Array.isArray(change.holes) || !change.holes.every(validBedHole))) return null;
        if (Object.hasOwn(change, 'pins') && (!Array.isArray(change.pins) || !change.pins.every(validBedPin))) return null;
        const changedMix = Object.hasOwn(change,'mix') && change.mix !== bed.plants?.mix;
        const next = {...bed.plants, seed:bed.plants?.seed ?? 1, ...structuredClone(change)};
        if (Object.hasOwn(change, 'pins')) next.pins = change.pins.map(cleanBedPin);
        if (change.fill === null || changedMix && !Object.hasOwn(change,'fill')) delete next.fill;
        bed.plants = next;
      }
    } else if (operation.op === 'make_bed_plant_editable') {
      if (!bed.plants?.mix || !operation.entry?.id) return null;
      const hasHole = operation.hole != null, hasPin = operation.pin_index != null;
      if (hasHole === hasPin) return null;
      if (hasPin) {
        const pins = Array.isArray(bed.plants.pins) ? [...bed.plants.pins] : [];
        if (!Number.isInteger(operation.pin_index) || operation.pin_index < 0 || operation.pin_index >= pins.length) return null;
        const [removed] = pins.splice(operation.pin_index, 1);
        bed.plants = {
          ...bed.plants,
          pins,
          ...(Array.isArray(removed?.from) && removed.from.length === 3
            ? {holes: [...(bed.plants.holes || []), [...removed.from]]}
            : {}),
        };
      } else {
        const h = operation.hole;
        if (!validBedHole(h)) return null;
        bed.plants = {...bed.plants, holes: [...(bed.plants.holes || []), [...h]]};
      }
      const entry = operation.entry;
      preview.site.planting ||= [];
      preview.site.planting.push({...structuredClone(entry), ...(entry.asset?.startsWith('import-') ? {} : entry.asset?.startsWith('plant-') ? {species:entry.asset, preset:plantSpeciesMap()[entry.asset]?.base, kind:plantSpeciesMap()[entry.asset]?.kind} : {preset:entry.asset})});
    } else {
      // Creation identity and reference validation belong to the server. The
      // op's explicit ids let its local/undo preview preserve those identities.
      if (!bed.plants?.mix || !Array.isArray(operation.entries)) return null;
      if (operation.entries.some(p => !p.id)) return null;
      preview.site.planting ||= [];
      for (const entry of operation.entries) preview.site.planting.push({...structuredClone(entry), ...(entry.asset?.startsWith('import-') ? {} : entry.asset?.startsWith('plant-') ? {species:entry.asset, preset:plantSpeciesMap()[entry.asset]?.base, kind:plantSpeciesMap()[entry.asset]?.kind} : {preset:entry.asset})});
      delete bed.plants;
    }
    return {plan:preview, building:null, level:null, touched:{site:['set_bed_plants', 'shuffle_bed_plants'].includes(operation.op) ? ['beds'] : ['beds', 'planting']}};
  }
  if (operation.list === 'fireplaces' && ['add_site_shape','update_site_shape','delete_site_item','move_site_item'].includes(operation.op)) {
    const preview=copy();preview.site||={};const records=preview.site.fireplaces||=[];
    const adding=operation.op==='add_site_shape';
    const index=adding?records.length:operation.id?records.findIndex(p=>p.id===operation.id):Number.isInteger(operation.index)?operation.index:-1;
    if(!adding&&!records[index])throw new LocalMissing('That fireplace is missing.');
    if(operation.op==='delete_site_item')records.splice(index,1);
    else {
      const previous=records[index]||{},value=Object.fromEntries(Object.entries(previous).filter(([k])=>[...YARD_FIRE_FIELDS,'id'].includes(k)));
      if(adding)value.id=operation.id??yardFireId(preview.site);
      for(const k of YARD_FIRE_FIELDS)if(k in operation)value[k]=structuredClone(operation[k]);
      if(operation.materials)value.materials={...previous.materials,...operation.materials};
      if(operation.op==='move_site_item')value.at=operation.by?value.at.map((v,i)=>v+operation.by[i]):structuredClone(operation.at);
      const error=yardFireRecordError(value);if(error)throw new Error(error);
      // Same rotated footprint as the server; the clipboard has already checked edges against concave lots.
      if(adding&&operation.require_inside&&preview.site.lot?.length&&yardFireplaceOutline(value).some(p=>!inPolygon(preview.site.lot,...p)))throw new Error('The yard shape must stay inside the lot.');
      if(adding&&records.some(r=>r.id===value.id))throw new Error(`That piece id already exists: ${value.id}. Undo the cut or choose a new copy.`);
      const record={...Object.fromEntries(Object.entries(previous).filter(([k])=>![...YARD_FIRE_FIELDS,'id'].includes(k))),...value,src:{...previous.src,person:true}};
      records[index]=record;
    }
    return {plan:preview,building:null,level:null,touched:{site:['fireplaces']}};
  }
  if (operation.op === 'update_site_shape') {
    if (Object.keys(operation).some(k => !['op', 'list', 'index', 'id', 'polygon', 'points', 'polyline', 'at', 'radius', 'width', 'widths', 'width_blend', 'rotation', 'features', 'plants'].includes(k))) return null;
    const preview = copy();
    const pieces = sitePieces(preview.site?.[operation.list]);
    const index = operation.id ? pieces.findIndex(p => p.id === operation.id) : operation.index ?? 0, piece = pieces[index];
    if (!piece) throw new LocalMissing(`Missing site shape: ${operation.id || operation.list}`);
    if ('plants' in operation) {
      if (operation.list !== 'beds') return null;
      const cur = piece.plants, next = operation.plants;
      if (next == null) {
        if (cur != null) return null;
      } else {
        if (!cur || typeof next !== 'object' || Array.isArray(next)) return null;
        if ((next.mix ?? null) !== (cur.mix ?? null)
          || (next.seed ?? 1) !== (cur.seed ?? 1)
          || (next.fill ?? null) !== (cur.fill ?? null)) return null;
        if (Object.hasOwn(next, 'holes') && (!Array.isArray(next.holes) || !next.holes.every(validBedHole))) return null;
        if (Object.hasOwn(next, 'pins') && (!Array.isArray(next.pins) || !next.pins.every(validBedPin))) return null;
      }
    }
    for (const [key, value] of Object.entries(operation)) if (!['op', 'list', 'index', 'id'].includes(key)) piece[key] = structuredClone(value);
    if (operation.list === 'beds' && piece.plants && Array.isArray(piece.plants.pins)) {
      piece.plants.pins = piece.plants.pins.map(cleanBedPin);
    }
    if (piece.widths === null) delete piece.widths;
    let bed_note;
    if (operation.list === 'beds' && 'polygon' in operation && piece.plants && Array.isArray(piece.polygon)) {
      let dropped = 0;
      if (Array.isArray(piece.plants.holes)) {
        const kept = piece.plants.holes.filter(h => inPolygon(piece.polygon, h[0], h[1]));
        dropped += piece.plants.holes.length - kept.length;
        piece.plants.holes = kept;
      }
      if (Array.isArray(piece.plants.pins)) {
        const kept = piece.plants.pins.filter(pin => inPolygon(piece.polygon, pin.at[0], pin.at[1]));
        dropped += piece.plants.pins.length - kept.length;
        piece.plants.pins = kept;
      }
      if (dropped) bed_note = `Dropped ${dropped} removed or moved plants that were outside the new outline.`;
    }
    return { plan: preview, building: null, level: null, touched: { site: [operation.list] }, ...(bed_note ? { bed_note } : {}) };
  }
  if (['update_light_fixture', 'update_effect_fixture'].includes(operation.op)) {
    if(operation.op==='update_light_fixture'&&Object.keys(operation.change).length===1&&'model' in operation.change&&mirrorLightOwner(plan,operation.entity_id,operation.id))return null;
    if (Object.keys(operation.change).some(k => !['at', 'aim', 'rotation_deg', 'scale', 'scale_axes', 'pendant_drop_ft', 'model', 'mount_normal', 'size_ft', 'path', 'snap', 'anchor', 'anchors', 'facing'].includes(k))) return null;
    const preview = copy(), piece = (operation.op === 'update_effect_fixture' ? preview.effect_fixtures : preview.light_fixtures?.[operation.entity_id])?.find(f => f.id === operation.id);
    if (!piece) throw new LocalMissing(`Missing light fixture: ${operation.id}`);
    const hasModel='model' in operation.change,selectedModel=hasModel&&typeof operation.change.model==='string'?operation.change.model.replace(/^polyhaven:/,''):null;
    if(hasModel&&(operation.op!=='update_light_fixture'||piece.shape!=='model'||!selectedModel||!/^[A-Za-z0-9_-]+$/.test(selectedModel)))return null;
    if(hasModel&&piece.model!==selectedModel){
      for(const k of ['scale_axes','pendant_drop_ft'])if(!(k in operation.change))delete piece[k];
      if('model_frame' in piece)piece.model_frame=modelFrame(cachedModelRecord(selectedModel));
    }
    Object.assign(piece, structuredClone(operation.change));
    if(hasModel)piece.model=selectedModel;
    if ('at' in operation.change && !('anchor' in operation.change)) delete piece.anchor;
    for (const k of ['snap', 'anchor', 'anchors', 'scale_axes', 'pendant_drop_ft']) if (piece[k] === null) delete piece[k];
    if (!piece.anchor) delete piece.glow_part;
    updatePieceFixtureNormal(preview,piece,operation.change);
    return { plan: preview, building: null, level: null, touched: { light_fixtures: [operation.id] } };
  }
  const kind = operation.op === 'move_wall' ? 'wall' : operation.op === 'move_joint' ? 'joint'
    : operation.op === 'move_room' ? 'room' : null;
  if (kind) {
    const gesture = moveGesture(plan, { kind, building: operation.building, id: operation[kind] });
    if (kind === 'wall' && !gesture.normal) return null;
    const by = kind === 'joint' ? delta(operation.to, gesture.piece.at)
      : kind === 'wall' && typeof operation.by === 'number' ? gesture.normal.map(v => v * operation.by) : operation.by;
    const preview = movePreview(plan, gesture, by, false);
    if (preview) weldMove(preview, gesture.building.id, gesture.moved);
    return preview && { plan: preview, building: gesture.building.id, level: gesture.piece.level, touched: gesture.touched };
  }
  if(operation.op==='delete_site_item' || operation.op==='delete'&&!operation.building || operation.op==='delete_pool_feature'){
    if(operation.op==='delete_site_item'&&!['terraces','hardscape','fence','pool','fire_pit','fireplaces','furniture'].includes(operation.list))return null;
    const preview=copy(),id=operation.id ?? operation.piece;
    if(['delete','delete_pool_feature'].includes(operation.op)&&preview.site?.pool?.features?.some(p=>p.id===id)){
      preview.site.pool.features=preview.site.pool.features.filter(p=>p.id!==id);
      return {plan:preview,building:null,level:null,touched:{site:['pool']}};
    }
    const names=operation.list?[operation.list]:['terraces','hardscape','fence','pool','fire_pit','fireplaces','furniture'];
    for(const name of names){const value=preview.site?.[name],rows=sitePieces(value),i=id?rows.findIndex(p=>p.id===id):operation.index;
      if(!Number.isInteger(i)||i<0||i>=rows.length)continue;
      if(Array.isArray(value))value.splice(i,1);else preview.site[name]=null;
      return {plan:preview,building:null,level:null,touched:{site:[name]}};
    }
    return null;
  }
  if (operation.op !== 'move_site_item') return null;
  const name = operation.list, value = plan.site?.[name];
  const singleton = ['pool', 'fire_pit', 'fence'].includes(name) && !Array.isArray(value);
  const pieces = singleton ? value ? [value] : [] : value || [];
  const index = operation.id ? pieces.findIndex(p => p.id === operation.id) : operation.index ?? (singleton ? 0 : null);
  if (!Number.isInteger(index) || index < 0 || index >= pieces.length) throw new LocalMissing(`Missing site item: ${name}`);
  if (!operation.host && !('by' in operation) && !('at' in pieces[index])) return null;
  const preview = copy(), piece = singleton ? preview.site[name] : preview.site[name][index];
  if('host' in operation&&operation.host===null){
    if(name!=='furniture')return null;
    const point=piece.host?.piece?hostPoint(preview,piece.host).slice(0,2):piece.at;
    const at=operation.at || (operation.by?point.map((v,i)=>v+operation.by[i]):null);
    if(!Array.isArray(at)||at.length!==2||!at.every(Number.isFinite))return null;
    piece.at=[...at];delete piece.host;delete piece.offset;piece.elevation=0;
    return {plan:preview,building:null,level:null,touched:{site:[name]}};
  }
  if(operation.host || piece.host?.piece){
    const h=operation.host || movePieceHost(preview,piece,operation.by || (operation.at?[operation.at[0]-hostPoint(preview,piece.host)[0],operation.at[1]-hostPoint(preview,piece.host)[1],0]:[0,0,0]));
    if(name!=='furniture'||h.piece?.site!==true||!pieceFrame(preview,h.piece))throw new LocalMissing('A site item needs a yard surface.');
    piece.host=structuredClone(h);
    if('offset' in operation){if(!Number.isFinite(operation.offset)||operation.offset<0||operation.offset>100)return null;piece.offset=operation.offset;}
    return {plan:preview,building:null,level:null,touched:{site:[name]}};
  }
  if ('by' in operation) {
    // As the server does: plan x and y only.
    const by = p => [p[0] + operation.by[0], p[1] + operation.by[1]];
    for (const key of ['at', 'polygon', 'points', 'polyline']) {
      if (!(key in piece)) continue;
      piece[key] = key === 'at' ? by(piece[key]) : piece[key].map(by);
    }
    if (name === 'pool') for (const feature of piece.features || [])
      feature.polygon = feature.polygon.map(by);
    if (name === 'beds' && piece.plants) {
      if (Array.isArray(piece.plants.holes)) piece.plants.holes = piece.plants.holes.map(([x, y, r]) => [x + operation.by[0], y + operation.by[1], r]);
      if (Array.isArray(piece.plants.pins)) piece.plants.pins = piece.plants.pins.map(pin => ({
        ...pin,
        at: by(pin.at),
        ...(Array.isArray(pin.from) && pin.from.length === 3 ? { from: [pin.from[0] + operation.by[0], pin.from[1] + operation.by[1], pin.from[2]] } : {}),
      }));
    }
  } else piece.at = [operation.at[0], operation.at[1]];
  return { plan: preview, building: null, level: null, touched: { site: [name] } };
}

function defaultPostAt(building, porch, size) {
  const room = building.rooms?.find(r=>r.id===porch.id);
  const polygon = (room || porch).polygon, joints = new Map((building.joints || []).map(j => [j.id, j.at]));
  const walls = (building.walls || []).filter(w => w.kind !== 'separator' && w.state !== 'ghost' && w.level === (room?.level || porch.level || building.levels[0].id))
    .map(w => [joints.get(w.joints?.[0]) || w.from, joints.get(w.joints?.[1]) || w.to]).filter(w => w.every(Boolean));
  const project = (p, a, b) => { const d = delta(b, a), length2 = dot(d, d), t = length2 ? Math.max(0, Math.min(1, dot(delta(p, a), d) / length2)) : 0;
    return [Math.hypot(...delta(p, shifted(a, d.map(v => v * t)))), t]; };
  const winding = polygon.reduce((s, a, i) => s + cross(a, polygon[(i + 1) % polygon.length]), 0) > 0 ? 1 : -1;
  let best = null;
  for (const [i, a] of polygon.entries()) {
    const b = polygon[(i + 1) % polygon.length], d = delta(b, a), length = Math.hypot(...d);
    if (!length) continue;
    let spans = [[0, 1]];
    for (const [c,e] of walls) {
      if ([c,e].some(p => Math.abs(cross(delta(p,a),d))/length >= .05)) continue;
      const [lo,hi]=[c,e].map(p=>Math.max(0,Math.min(1,dot(delta(p,a),d)/(length*length)))).sort((a,b)=>a-b);
      spans=spans.flatMap(([start,end])=>[[start,Math.min(end,lo)],[Math.max(start,hi),end]].filter(([s,e])=>e-s>1e-9));
    }
    const gaps=[];
    for (const [start,end] of spans) {
      const cuts=[start,end];
      for (const c of porch.columns || []) { const [distance,t]=project(c.at,a,b);if(distance<=c.size/2+.1&&t>start&&t<end)cuts.push(t); }
      cuts.sort((a,b)=>a-b);for(let j=1;j<cuts.length;j++)gaps.push([cuts[j-1],cuts[j]]);
    }
    for (const [lo,hi] of gaps) {
      const gap = (hi-lo) * length, t = (hi+lo) / 2;
      if (!best || gap > best.gap) best = { gap, at: [a[0] + t * d[0] - winding * d[1] / length * size / 2,
        a[1] + t * d[1] + winding * d[0] / length * size / 2] };
    }
  }
  return best?.at || null;
}
