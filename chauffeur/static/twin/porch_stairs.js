// Room sides and porch stairs. Contract shared by the generator, the editor
// handles and the porch stair card (docs/design/room-sides-and-porch-stairs.md).
// Pure plan geometry in building-local feet; no THREE, no DOM.
import { allPorches } from './gutter_presence.js';
import { buildingBase, flightLow } from './twin_ground.js';

export const PORCH_STAIR = {
  width_ft: { min: 2, fallback: 4 },
  riser_in: { min: 4, max: 8, fallback: 7 },
  tread_in: { min: 9, max: 24, fallback: 11 },
  // A stair further than this from every open side is lost.
  attachFt: 1,
};

const EPS = 1e-6;
const sub = (a, b) => [a[0] - b[0], a[1] - b[1]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];

export function stairRef(porch, index) {
  return porch.stairs[index].id || `pstair:${porch.id}:${index}`;
}

/** Every porch stair of a building, in porch and stored order. */
export function porchStairs(building) {
  return allPorches(building).flatMap(porch => (porch.stairs || []).map((piece, index) => ({
    kind: 'porch_stair', id: stairRef(porch, index), porchId: porch.id, buildingId: building.id, index, piece, porch,
  })));
}

export function findPorchStair(building, ref) {
  return porchStairs(building).find(stair => stair.id === ref) || null;
}

function signedArea(polygon) {
  let area = 0;
  polygon.forEach((p, i) => { const q = polygon[(i + 1) % polygon.length]; area += p[0] * q[1] - q[0] * p[1]; });
  return area / 2;
}

/** Side i runs polygon[i] -> polygon[i+1]; `out` is its outward unit normal. */
export function roomSide(room, edge) {
  const polygon = room?.polygon || [], n = polygon.length;
  if (n < 3 || !Number.isInteger(edge) || edge < 0 || edge >= n) return null;
  const a = polygon[edge], b = polygon[(edge + 1) % n], d = sub(b, a), length = Math.hypot(...d);
  if (length < EPS) return null;
  const axis = [d[0] / length + 0, d[1] / length + 0], ccw = signedArea(polygon) > 0;
  const out = (ccw ? [axis[1], -axis[0]] : [-axis[1], axis[0]]).map(v => v + 0);
  return { edge, a: [...a], b: [...b], axis, out, length, middle: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] };
}

/** Collinear wall coverage along a side, in feet from side.a. */
function wallSpan(side, wall) {
  const from = sub(wall.from, side.a), to = sub(wall.to, side.a);
  if (Math.abs(dot(from, side.out)) > 1e-3 || Math.abs(dot(to, side.out)) > 1e-3) return null;
  const lo = Math.max(0, Math.min(dot(from, side.axis), dot(to, side.axis)));
  const hi = Math.min(side.length, Math.max(dot(from, side.axis), dot(to, side.axis)));
  return hi > lo ? [lo, hi] : null;
}

/** Uncovered intervals large enough for stairs; real walls cover only their own span. */
export function openSpans(building, room, edge) {
  const side = roomSide(room, edge);
  if (!side) return [];
  if (room.kind !== 'porch') return [[0, side.length]];
  const covered = (building.walls || []).filter(wall => wall.level === room.level && wall.kind !== 'separator'
    && wall.state !== 'ghost' && wall.state !== 'proposal' && Array.isArray(wall.from) && Array.isArray(wall.to)
  ).map(wall => wallSpan(side, wall)).filter(Boolean).sort((a,b) => a[0]-b[0] || a[1]-b[1]);
  const spans = []; let cursor = 0;
  for (const [start,end] of [...covered, [side.length,side.length]]) {
    if (start-cursor >= PORCH_STAIR.width_ft.min - EPS) spans.push([cursor,start]);
    cursor = Math.max(cursor,end);
  }
  return spans;
}

/** A house side has no uncovered interval large enough for stairs. */
export function isHouseSide(building, room, edge) {
  return !!roomSide(room, edge) && room.kind === 'porch' && !openSpans(building, room, edge).length;
}

/** Side indices that get a drag handle: every side of a room, the open sides of a porch. */
export function sideHandleEdges(building, room) {
  if (!room || room.state === 'ghost' || room.state === 'proposal' || (room.polygon || []).length < 3) return [];
  const edges = room.polygon.map((_, i) => i).filter(i => roomSide(room, i));
  return room.kind === 'porch' ? edges.filter(i => !isHouseSide(building, room, i)) : edges;
}

/** The open porch side a stair hangs on: nearest to `at`, or null when lost. */
export function stairSide(building, room, stair) {
  let best = null;
  for (const edge of sideHandleEdges(building, room)) {
    const side = roomSide(room, edge);
    for (const span of openSpans(building, room, edge)) {
      const along = Math.max(span[0], Math.min(span[1], dot(sub(stair.at, side.a), side.axis)));
      const foot = [side.a[0] + side.axis[0] * along, side.a[1] + side.axis[1] * along];
      const distance = Math.hypot(...sub(stair.at, foot));
      if (distance <= PORCH_STAIR.attachFt + EPS && (!best || distance < best.distance)) best = { ...side, along, distance, span };
    }
  }
  return best;
}

/**
 * The stair's top-edge frame: `a` is its start on the side, `axis` runs along
 * the side, `out` points away from the porch, `length` is the clamped width.
 * The same shape as pad_edge_geometry's edge frame, so stairFlight takes both.
 */
export function porchStairFrame(building, room, stair) {
  const side = stairSide(building, room, stair);
  if (!side) return null;
  const width = Math.min(side.span[1]-side.span[0], Math.max(PORCH_STAIR.width_ft.min, stair.width_ft ?? PORCH_STAIR.width_ft.fallback));
  const start = Math.max(side.span[0], Math.min(side.span[1] - width, side.along - width / 2));
  return { edge: side.edge, a: [side.a[0] + side.axis[0] * start, side.a[1] + side.axis[1] * start],
    axis: side.axis, out: side.out, length: width, start, span: side.span };
}

// Mirror twin_porch_stairs: the rendered base and lot ground; one riser has no run.
// An explicit ground sample overrides the terrain lookup; no plan means flat grade.
// Keep the riser count and (count - 1) outer treads in step with stairFlight.
export function porchStairFootprint(building, room, stair, porch = room, groundHeight = null, plan = null) {
  const frame = porchStairFrame(building, room, stair);
  if (!frame) return null;
  const level = building.levels?.find(l => l.id === room.level);
  const floor = (porch.floor ?? level?.elevation ?? 0) + (room.floor_offset_ft || 0);
  const top0 = buildingBase(plan, building) + floor;
  if (groundHeight == null) {
    const angle = (building.rotation || 0) * Math.PI / 180, pos = building.position || [0, 0];
    const c = Math.cos(angle), s = Math.sin(angle);
    const rotate = p => [c * p[0] - s * p[1], s * p[0] + c * p[1]];
    const a = rotate(frame.a), worldFrame = { ...frame,
      a: [a[0] + pos[0], a[1] + pos[1]], axis: rotate(frame.axis), out: rotate(frame.out) };
    groundHeight = flightLow(plan, worldFrame, top0);
  }
  const drop = Math.max(0, top0 - groundHeight);
  const count = Math.max(1, Math.ceil(drop / ((stair.riser_in ?? 7) / 12)));
  const run = (count - 1) * (stair.tread_in ?? 11) / 12;
  const point = (u, v) => frame.a.map((n, i) => n + frame.axis[i] * u + frame.out[i] * v);
  return [point(0, 0), point(frame.length, 0), point(frame.length, run), point(0, run)];
}

function footprintsOverlap(a, b) {
  for (const polygon of [a, b]) for (const [i, p] of polygon.entries()) {
    const q = polygon[(i + 1) % polygon.length], length = Math.hypot(...sub(q, p));
    if (length <= EPS) return false; // A zero-area flight has no interior to overlap.
    const axis = [-(q[1] - p[1]) / length, (q[0] - p[0]) / length];
    const first = a.map(p => dot(p, axis)), second = b.map(p => dot(p, axis));
    if (Math.min(Math.max(...first), Math.max(...second)) - Math.max(Math.min(...first), Math.min(...second)) <= EPS) return false;
  }
  return true;
}

export function porchStairOverlapError(building, room, porch, plan = null) {
  const footprints = (porch.stairs || []).map(s => porchStairFootprint(building, room, s, porch, null, plan)).filter(Boolean);
  return footprints.some((f, i) => footprints.slice(0, i).some(other => footprintsOverlap(f, other)))
    ? 'Those stairs would run into each other.' : null;
}

const along = (side, at) => (at[0] - side.a[0]) * side.axis[0] + (at[1] - side.a[1]) * side.axis[1];
const point = (side, distance) => side.a.map((v, i) => v + side.axis[i] * distance);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/** First opposite piece's frame centre; door widths mirror porchDoor(). */
export function firstCentreOnEdge(building, room, porch, edge, others) {
  for (let item of porch?.[others] || []) {
    if (others === 'doors') item = {...item, width_ft: Number.isFinite(item.width_ft) ? clamp(item.width_ft, 2, 6) : 3};
    const frame = porchStairFrame(building, room, item);
    if (frame && frame.edge === edge) return frame.a.map((v,i) => v + frame.axis[i] * frame.length / 2);
  }
  return null;
}

/** Fit symmetrically in the free gap at centre, or retain the caller's fallback. */
export function centredPlacement(building, room, edge, centre, width, intervals) {
  if (!centre) return null;
  const side = roomSide(room, edge), distance = along(side, centre);
  for (let [lo,hi] of openSpans(building, room, edge)) {
    if (distance < lo || distance > hi) continue;
    for (const [start,end] of intervals) {
      if (start <= distance && distance <= end) return null;
      if (end < distance) lo = Math.max(lo, end);
      if (start > distance) hi = Math.min(hi, start);
    }
    const gap = 2 * Math.min(distance - lo, hi - distance);
    if (gap >= 2 - EPS) {
      const fitted = Math.max(2, Math.min(width, gap));
      if (!intervals.some(([start,end]) => distance + fitted/2 > start + 1e-9 && distance - fitted/2 < end - 1e-9))
        return {at:centre, width_ft:fitted};
    }
  }
  return null;
}

// Prefer this side's middle, otherwise use the server default_at gap sweep,
// restricted to this side (ties retain outline order).
export function defaultSideStair(building, porch, room, edge) {
  const side = roomSide(room, edge);
  if (!side || !sideHandleEdges(building, room).includes(edge)) throw new Error('Choose an open porch side.');
  const centre = firstCentreOnEdge(building,room,porch,edge,'doors');
  const intervals = (porch.stairs || []).map(s => porchStairFrame(building, room, s))
    .filter(f => f?.edge === edge).map(f => [f.start, f.start + f.length]).sort((a,b) => a[0]-b[0]);
  const width = Math.max(2, Math.min(PORCH_STAIR.width_ft.fallback, side.length));
  const centred = centredPlacement(building,room,edge,centre,width,intervals);
  if (centred) return centred;
  if (side.length < 2 - EPS) throw new Error('Choose a porch side at least 2 ft long.');
  const middle = side.length / 2;
  const spans = openSpans(building, room, edge);
  if (spans.some(([a,b]) => middle-width/2 >= a && middle+width/2 <= b)
      && !intervals.some(([a,b]) => middle + width/2 > a + 1e-9 && middle - width/2 < b - 1e-9))
    return { at: point(side, middle), width_ft: width };
  let best = null;
  for (const [lo,hi] of spans) {
    let cursor = lo;
    for (const [start,end] of [...intervals, [hi,hi]]) {
      const stop = Math.min(start,hi), gap = stop - cursor;
      if (gap >= 2 - EPS && (!best || gap > best.gap)) best = { gap, at: (cursor + stop)/2 };
      cursor = Math.max(cursor,end);
    }
  }
  if (!best) throw new Error('Those stairs overlap other stairs on this porch.');
  return { at: point(side,best.at), width_ft: Math.max(2, Math.min(width,best.gap)) };
}

// End drags resize symmetrically about at. Snap along the side, then clamp.
export function stairHandleChange(side, stair, kind, delta, free = false, end = 1, exact) {
  const snap = v => free ? v : Math.round(v * 12) / 12;
  const centre = along(side, stair.at), width = stair.width_ft ?? 4;
  const [spanLo, spanHi] = side.span || [0, side.length];
  if (kind === 'porch_stair_middle') {
    const by = Number.isFinite(exact) ? exact : snap(delta);
    const lo = spanLo + width / 2, hi = spanHi - width / 2;
    return { at: point(side, lo > hi ? (spanLo + spanHi) / 2 : clamp(centre + by, lo, hi)) };
  }
  const max = Math.max(2, 2 * Math.min(centre - spanLo, spanHi - centre));
  return { width_ft: clamp(Number.isFinite(exact) ? exact : snap(width + 2*end*delta), 2, max) };
}
