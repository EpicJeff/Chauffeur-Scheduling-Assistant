// Porch doors: screen doors in screened sides, gates in railings, a frame and
// leaf on open sides. Contract shared by the generator, the editor and
// services/twin_porch_doors.py (docs/design/porch-options.md, piece 2).
// Pure plan geometry in building-local feet; no THREE, no DOM.
import { allPorches } from './gutter_presence.js';
import { stairSide, porchStairFrame, stairHandleChange, sideHandleEdges, roomSide, openSpans } from './porch_stairs.js';

export const PORCH_DOOR = Object.freeze({
  width_ft: { min: 2, max: 6, fallback: 3 },
  height_in: { min: 72, max: 96, fallback: 80 },
  hinges: ['left', 'right'],
  swings: ['out', 'in'],
  slots: ['frame', 'screen'],
  // Wider than this draws as a pair of leaves.
  doubleOverFt: 4,
  // Jambs and head: the sides' 3.5 in face, 1.5 in deep.
  jambFt: 3.5 / 12,
  // A door further than this from every open side is lost.
  attachFt: 1,
});

const EPS = 1e-6;

export function doorRef(porch, index) {
  return porch.doors[index].id || `pdoor:${porch.id}:${index}`;
}

/** Every porch door of a building, in porch and stored order. */
export function porchDoors(building) {
  return allPorches(building).flatMap(porch => (porch.doors || []).map((piece, index) => ({
    kind: 'porch_door', id: doorRef(porch, index), porchId: porch.id, buildingId: building.id, index, piece, porch,
  })));
}

export function findPorchDoor(building, ref) {
  return porchDoors(building).find(door => door.id === ref) || null;
}

/** The door record with defaults; out-of-range numbers clamp. */
export function porchDoor(door) {
  const clamp = (v, r) => Number.isFinite(v) ? Math.min(r.max, Math.max(r.min, v)) : r.fallback;
  return { ...door,
    width_ft: clamp(door?.width_ft, PORCH_DOOR.width_ft), height_in: clamp(door?.height_in, PORCH_DOOR.height_in),
    hinge: PORCH_DOOR.hinges.includes(door?.hinge) ? door.hinge : 'left',
    swing: PORCH_DOOR.swings.includes(door?.swing) ? door.swing : 'out',
    materials: { frame: null, screen: null, ...(door?.materials || {}) } };
}

/**
 * The door hole on its side: `a` is its start, `axis` runs along the side
 * (hinge 'left' is at `a` seen from outside), `out` points away from the
 * porch, `length` is the clamped width. Null when the door is lost.
 */
export function porchDoorFrame(building, room, door) {
  const side = stairSide(building, room, door);
  if (!side) return null;
  const d = porchDoor(door);
  const width = Math.min(side.span[1] - side.span[0], d.width_ft);
  const start = Math.max(side.span[0], Math.min(side.span[1] - width, side.along - width / 2));
  return { edge: side.edge, a: [side.a[0] + side.axis[0] * start, side.a[1] + side.axis[1] * start],
    axis: side.axis, out: side.out, length: width, start, span: side.span,
    height_ft: d.height_in / 12, double: width > PORCH_DOOR.doubleOverFt + EPS, hinge: d.hinge, swing: d.swing };
}

/** Intervals [start, end] the porch's doors take on each side, by edge. */
export function doorGaps(building, room, porch) {
  const gaps = new Map();
  for (const door of porch?.doors || []) {
    const frame = porchDoorFrame(building, room, door);
    if (!frame) continue;
    if (!gaps.has(frame.edge)) gaps.set(frame.edge, []);
    gaps.get(frame.edge).push([frame.start, frame.start + frame.length]);
  }
  return gaps;
}

/** Two doors on one side overlap; touching ends do not. */
export function porchDoorOverlapError(building, room, porch) {
  const frames = (porch?.doors || []).map(d => porchDoorFrame(building, room, d)).filter(Boolean);
  return frames.some((f, i) => frames.slice(0, i).some(o => o.edge === f.edge
    && Math.min(f.start + f.length, o.start + o.length) > Math.max(f.start, o.start) + 1e-9))
    ? 'Those doors overlap another door on this porch.' : null;
}

/**
 * Lining up: the centre of the first item of `others` (stairs or doors) on
 * `edge`, as a plan point, or null when that side has none. Adding a door
 * centres it on the side's first stairs; adding stairs centres them on the
 * side's first door. Moving one never drags the other.
 */
export function firstCentreOnEdge(building, room, porch, edge, others) {
  const frameOf = others === 'stairs' ? porchStairFrame : porchDoorFrame;
  for (const item of porch?.[others] || []) {
    const f = frameOf(building, room, item);
    if (f && f.edge === edge) return f.a.map((v, i) => v + f.axis[i] * f.length / 2);
  }
  return null;
}


/** Server default_at: longest free door gap, then the first stairs on that side. */
export function defaultDoorAt(building, room, porch, width = 3, edge = null) {
  const sides = edge == null ? sideHandleEdges(building, room) : [edge];
  if (sides.some(e => !Number.isInteger(e) || !sideHandleEdges(building, room).includes(e))) return null;
  const gaps = doorGaps(building, room, porch); let best = null;
  for (const e of sides) {
    const side = roomSide(room, e);
    for (const [lo,hi] of openSpans(building, room, e)) {
      let cursor = lo;
      for (const [start,end] of [...(gaps.get(e) || []).sort((a,b)=>a[0]-b[0]||a[1]-b[1]),[hi,hi]]) {
        const gap = Math.min(start,hi)-cursor;
        if (gap >= 2-EPS && (!best || gap > best.gap)) best={gap,side,along:(cursor+Math.min(start,hi))/2};
        cursor=Math.max(cursor,end);
      }
    }
  }
  if (!best) return null;
  const spans=openSpans(building,room,best.side.edge), middle=best.side.length/2, fitted=Math.min(width,best.side.length);
  if((spans.length!==1 || spans[0][0]!==0 || spans[0][1]!==best.side.length)
    && spans.some(([lo,hi])=>middle-fitted/2>=lo && middle+fitted/2<=hi)
    && !(gaps.get(best.side.edge)||[]).some(([lo,hi])=>middle+fitted/2>lo+1e-9 && middle-fitted/2<hi-1e-9))best.along=middle;
  let at=best.side.a.map((v,i)=>v+best.side.axis[i]*best.along), gap=best.gap;
  const centre=firstCentreOnEdge(building,room,porch,best.side.edge,'stairs');
  if (centre) {at=centre;const side=stairSide(building,room,{at});gap=side.span[1]-side.span[0];}
  return {at,width_ft:Math.max(2,Math.min(width,gap))};
}

export function doorHandleChange(side, door, kind, delta, free=false, end=1, exact=null) {
  const change=stairHandleChange(side,{...door,width_ft:porchDoor(door).width_ft},kind.replace('porch_door_','porch_stair_'),delta,free,end,exact);
  if ('width_ft' in change) change.width_ft=Math.min(6,change.width_ft);
  return change;
}
