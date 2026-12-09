// Porch sides: open, railing or screened. Contract shared by the generator, the
// porch card and services/twin_porch_sides.py (docs/design/porch-options.md).
// Pure plan geometry in building-local feet; no THREE, no DOM.
import { roomSide, openSpans, sideHandleEdges, porchStairFrame } from './porch_stairs.js';
import { doorGaps } from './porch_doors.js';
import { fireplaceGaps } from './porch_fireplaces.js';

export const PORCH_SIDES = Object.freeze({
  types: ['open', 'railing', 'screened'],
  lowers: ['pickets', 'cable', 'panel', 'knee_wall', 'screen'],
  railLowers: ['pickets', 'cable', 'panel'],
  slots: ['frame', 'screen', 'lower', 'knee'],
  rail_in: { min: 24, max: 42, fallback: 36 },
  // Frame members: 3.5 in face, 1.5 in deep; plate on the floor, mid and top rails.
  frameFaceFt: 3.5 / 12,
  frameDepthFt: 1.5 / 12,
  kneeDepthFt: 3.5 / 12,
  // A post-to-post span wider than this gets evenly spaced mullions.
  mullionMaxFt: 6,
  // A skip point further than this from every open side is lost.
  attachFt: 1,
  // Runs shorter than this are not built (slivers between stairs and corners).
  minRunFt: 0.25,
});

const EPS = 1e-6;
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1]];

/**
 * The porch's sides record with defaults. Absent = open. A legacy
 * `screened: true` (floor-plan reader) reads as screened with screen below.
 */
export function porchSides(porch) {
  const raw = porch?.sides;
  if (raw && typeof raw === 'object' && PORCH_SIDES.types.includes(raw.type)) {
    const lowers = raw.type === 'railing' ? PORCH_SIDES.railLowers : PORCH_SIDES.lowers;
    const rail = Number.isFinite(raw.rail_in) ? Math.min(PORCH_SIDES.rail_in.max, Math.max(PORCH_SIDES.rail_in.min, raw.rail_in))
      : PORCH_SIDES.rail_in.fallback;
    return { type: raw.type, rail_in: rail, lower: lowers.includes(raw.lower) ? raw.lower : 'pickets',
      skip: Array.isArray(raw.skip) ? raw.skip.filter(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite)) : [],
      materials: { frame: null, screen: null, lower: null, knee: null, ...(raw.materials || {}) } };
  }
  const legacy = porch?.screened === true;
  return { type: legacy ? 'screened' : 'open', rail_in: PORCH_SIDES.rail_in.fallback, lower: legacy ? 'screen' : 'pickets',
    skip: [], materials: { frame: null, screen: null, lower: null, knee: null } };
}

/** The open side a skip point marks: nearest within attachFt, or null when lost. */
export function skipEdge(building, room, point) {
  let best = null;
  for (const edge of sideHandleEdges(building, room)) {
    const side = roomSide(room, edge);
    const along = Math.max(0, Math.min(side.length, dot(sub(point, side.a), side.axis)));
    const foot = [side.a[0] + side.axis[0] * along, side.a[1] + side.axis[1] * along];
    const distance = Math.hypot(...sub(point, foot));
    if (distance <= PORCH_SIDES.attachFt + EPS && (!best || distance < best.distance)) best = { edge, distance };
  }
  return best ? best.edge : null;
}

/** The point the side card writes to skip a side: its middle. */
export function skipPoint(room, edge) {
  return roomSide(room, edge)?.middle || null;
}

/**
 * Intervals [start, end] (feet from side.a) cut out of each side, by edge:
 * stairs, doors and fireplaces. Stairs under a door
 * cut nothing: the side runs up to the door's jambs, over the stairs' edges.
 */
export function sideGaps(building, room, porch) {
  const doors = doorGaps(building, room, porch), gaps = new Map();
  for (const stair of porch?.stairs || []) {
    const frame = porchStairFrame(building, room, stair);
    if (!frame) continue;
    const span = [frame.start, frame.start + frame.length];
    if ((doors.get(frame.edge) || []).some(([lo, hi]) => Math.min(hi, span[1]) > Math.max(lo, span[0]) + 1e-9)) continue;
    if (!gaps.has(frame.edge)) gaps.set(frame.edge, []);
    gaps.get(frame.edge).push(span);
  }
  for (const [edge, list] of doors) gaps.set(edge, [...(gaps.get(edge) || []), ...list]);
  for (const [edge, list] of fireplaceGaps(building, room, porch)) gaps.set(edge, [...(gaps.get(edge) || []), ...list]);
  return gaps;
}

/**
 * Where side parts are built: one run per uncovered stretch of every open,
 * unskipped side, minus gaps. `side` is roomSide's frame; `from`/`to` are feet
 * from side.a, from < to. Empty for an open porch.
 */
export function sideRuns(building, room, porch) {
  const sides = porchSides(porch);
  if (sides.type === 'open' || !room || room.state === 'ghost' || room.state === 'proposal') return [];
  const skipped = new Set(sides.skip.map(p => skipEdge(building, room, p)).filter(e => e !== null));
  const gaps = sideGaps(building, room, porch), runs = [];
  for (const edge of sideHandleEdges(building, room)) {
    if (skipped.has(edge)) continue;
    const side = roomSide(room, edge), cut = (gaps.get(edge) || []).slice().sort((a, b) => a[0] - b[0]);
    for (const [lo, hi] of openSpans(building, room, edge)) {
      let cursor = lo;
      for (const [start, end] of [...cut, [hi, hi]]) {
        const stop = Math.min(start, hi);
        if (stop - cursor >= PORCH_SIDES.minRunFt - EPS) runs.push({ edge, side, from: cursor, to: stop });
        cursor = Math.max(cursor, Math.min(end, hi));
      }
    }
  }
  return runs;
}
