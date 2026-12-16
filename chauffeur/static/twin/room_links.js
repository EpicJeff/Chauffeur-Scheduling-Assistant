// Plan-only navigation geometry. All public coordinates are in lot feet;
// path heights are floor elevations relative to the building base (yard: null).
import { stairFlights } from './stair_path.js';
export const LINK_TUNING = Object.freeze({
  insetFeet: 2, probeFeet: 1, snapFeet: 3, poleStepFeet: .25,
});
const EDGE_EPSILON = 1e-6;
const KIND_ORDER = ['door', 'separator', 'stair-up', 'stair-down', 'outside'];
const DOOR_KINDS = new Set(['door', 'slider', 'passage']);
const compareId = (a, b) => String(a) < String(b) ? -1 : String(a) > String(b) ? 1 : 0;
const offset = (p, direction, distance) => [p[0] + direction[0] * distance, p[1] + direction[1] * distance];
const negate = v => [-v[0], -v[1]];
const active = piece => piece.state !== 'ghost';
const validRoom = room => active(room) && room.polygon?.length >= 3;
const sortedRooms = rooms => (rooms || []).filter(validRoom).sort((a, b) => compareId(a.id, b.id));

// Keep identical to levels.js, without importing its three.js dependency.
const transform = (b, [x, y]) => {
  const a = (b.rotation || 0) * Math.PI / 180;
  return [Math.cos(a) * x - Math.sin(a) * y + (b.position?.[0] || 0),
    Math.sin(a) * x + Math.cos(a) * y + (b.position?.[1] || 0)];
};
function rotate(b, [x, y]) {
  const a = (b.rotation || 0) * Math.PI / 180;
  return [Math.cos(a) * x - Math.sin(a) * y, Math.sin(a) * x + Math.cos(a) * y];
}
function segmentDistance(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], lengthSq = dx * dx + dy * dy;
  const t = lengthSq ? Math.max(0, Math.min(1,
    ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / lengthSq)) : 0;
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}
function boundaryDistance(p, polygon) {
  let distance = Infinity;
  for (let i = 0; i < polygon.length; i++) {
    distance = Math.min(distance, segmentDistance(p, polygon[i], polygon[(i + 1) % polygon.length]));
  }
  return distance;
}
function contains(polygon, p) {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const a = polygon[i], b = polygon[j];
    if (segmentDistance(p, a, b) <= EDGE_EPSILON) return true;
    if ((a[1] > p[1]) !== (b[1] > p[1]) &&
        p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
  }
  return inside;
}

/** Area centroid, or a coarse-to-fine interior pole search (y/x ties). */
export function eyePoint(polygon) {
  if (!polygon?.length) return [0, 0];
  let twiceArea = 0, x = 0, y = 0;
  for (let i = 0; i < polygon.length; i++) {
    const p = polygon[i], q = polygon[(i + 1) % polygon.length];
    const cross = p[0] * q[1] - q[0] * p[1];
    twiceArea += cross; x += (p[0] + q[0]) * cross; y += (p[1] + q[1]) * cross;
  }
  const average = [0, 1].map(axis => polygon.reduce((sum, p) => sum + p[axis], 0) / polygon.length);
  const centroid = twiceArea ? [x / (3 * twiceArea), y / (3 * twiceArea)] : average;
  if (contains(polygon, centroid)) return centroid;
  const xs = polygon.map(p => p[0]), ys = polygon.map(p => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const step = LINK_TUNING.poleStepFeet;
  function search(left, bottom, right, top, spacing) {
    let best, bestDistance = -1;
    // Integer indices avoid drift; scanning y then x preserves the tie rule.
    for (let row = 0; row <= Math.floor((top - bottom) / spacing); row++) {
      for (let col = 0; col <= Math.floor((right - left) / spacing); col++) {
        const p = [left + col * spacing, bottom + row * spacing];
        if (!contains(polygon, p)) continue;
        const distance = boundaryDistance(p, polygon);
        if (distance > bestDistance) { best = p; bestDistance = distance; }
      }
    }
    return best;
  }
  const coarseStep = Math.max(step, Math.max(maxX - minX, maxY - minY) / 64);
  const coarse = search(minX, minY, maxX, maxY, coarseStep);
  const fine = coarse ? search(Math.max(minX, coarse[0] - coarseStep),
    Math.max(minY, coarse[1] - coarseStep), Math.min(maxX, coarse[0] + coarseStep),
    Math.min(maxY, coarse[1] + coarseStep), step) : search(minX, minY, maxX, maxY, step);
  return fine || coarse || average;
}

function context(building) {
  const eyes = new Map(), rooms = sortedRooms(building.rooms), voidRooms = new Set();
  for (const stair of building.stairs || []) {
    if (!active(stair) || !stair.from || !stair.to) continue;
    const start = building.levels?.find(l => l.id === stair.level)?.elevation ?? 0;
    const last = stair.path?.length >= 3 ? stairFlights(stair, start)?.flights.at(-1) : null;
    const from = last?.from || stair.from, to = last?.to || stair.to;
    const midpoint = [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2];
    const dx = to[0] - from[0], dy = to[1] - from[1], length = Math.hypot(dx, dy);
    // The room past the head is where the stair lands, even when no opening is carved from it.
    const landing = length ? rooms.find(r => r.level === stair.to_level &&
      contains(r.polygon, offset(stair.to, [dx / length, dy / length], LINK_TUNING.probeFeet))) : null;
    for (const room of rooms) {
      if (room !== landing && room.level === stair.to_level && contains(room.polygon, midpoint)) voidRooms.add(room);
    }
  }
  return {
    building, rooms, voidRooms,
    walls: new Map((building.walls || []).filter(active).map(w => [w.id, w])),
    elevations: new Map((building.levels || []).map(l => [l.id, l.elevation ?? 0])),
    eye(room) {
      if (!eyes.has(room)) eyes.set(room, eyePoint(room.polygon));
      return eyes.get(room);
    },
  };
}
function roomAt(ctx, p, level, snap = true) {
  const rooms = ctx.rooms.filter(r => r.level === level);
  const inside = rooms.find(r => contains(r.polygon, p));
  if (inside || !snap) return inside;
  let nearest, best = LINK_TUNING.snapFeet;
  for (const room of rooms) {
    const distance = boundaryDistance(p, room.polygon);
    if (distance <= best && (!nearest || distance < best)) { nearest = room; best = distance; }
  }
  return nearest;
}
const yardAt = (yards, p) => yards.find(r => contains(r.polygon, p));
const point = (ctx, p, level) => [...transform(ctx.building, p), ctx.elevations.get(level) ?? 0];
function link(ctx, target, kind, at, dir, path, yard = false) {
  return {
    to: {building: yard ? null : ctx.building.id, room: target.id}, kind,
    label: target.name || target.id, at: transform(ctx.building, at), dir: rotate(ctx.building, dir),
    level: yard ? null : target.level, path,
  };
}
function sortLinks(links) {
  return links.sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind) ||
    compareId(a.to.room, b.to.room) || a.at[0] - b.at[0] || a.at[1] - b.at[1]);
}
function wallGeometry(wall) {
  if (!wall.from || !wall.to) return null;
  const dx = wall.to[0] - wall.from[0], dy = wall.to[1] - wall.from[1], length = Math.hypot(dx, dy);
  return length ? {length, u: [dx / length, dy / length], n: [-dy / length, dx / length]} : null;
}
function sides(ctx, wall, center, normal, thickness) {
  const distance = thickness / 2 + LINK_TUNING.probeFeet;
  return [1, -1].map(sign => {
    const inward = normal.map(v => v * sign), probe = offset(center, inward, distance);
    // Door/separator probes test containment: snapping the outside probe back
    // into the inside room would erase every exterior doorway. Stairs snap.
    return {inward, probe, room: roomAt(ctx, probe, wall.level, false)};
  });
}
function* doors(ctx, yards) {
  for (const opening of ctx.building.openings || []) {
    if (!active(opening) || !DOOR_KINDS.has(opening.kind)) continue;
    const wall = ctx.walls.get(opening.wall);
    if (!wall) continue;
    const geometry = wallGeometry(wall);
    if (!geometry) continue;
    const center = offset(wall.from, geometry.u, opening.at);
    const probes = sides(ctx, wall, center, geometry.n, wall.thickness ?? 0);
    for (let i = 0; i < 2; i++) {
      const current = probes[i], other = probes[1 - i];
      if (!current.room || current.room === other.room) continue;
      const yard = other.room ? null : yardAt(yards, transform(ctx.building, other.probe));
      if (other.room || yard) yield {current, target: other.room, yard, center};
    }
  }
}

/** Connections from a building room, computed solely from plan geometry. */
export function roomLinks(plan, buildingId, roomId) {
  const building = (plan.buildings || []).find(b => b.id === buildingId);
  if (!building) return [];
  const ctx = context(building), room = ctx.rooms.find(r => r.id === roomId);
  if (!room) return [];
  const links = [], yards = sortedRooms(plan.site?.yard_rooms);
  const eye = point(ctx, ctx.eye(room), room.level);
  for (const {current, target, yard, center} of doors(ctx, yards)) {
    if (current.room !== room || ctx.voidRooms.has(target)) continue;
    links.push(link(ctx, target || yard, target ? 'door' : 'outside',
      offset(center, current.inward, LINK_TUNING.insetFeet), negate(current.inward),
      [eye, point(ctx, center, room.level), target ? point(ctx, ctx.eye(target), target.level) :
        [...ctx.eye(yard), null]], !target));
  }
  const separators = new Map();
  for (const wall of ctx.walls.values()) {
    if (wall.kind !== 'separator' || wall.level !== room.level) continue;
    const geometry = wallGeometry(wall);
    if (!geometry) continue;
    const center = offset(wall.from, geometry.u, geometry.length / 2);
    const probes = sides(ctx, wall, center, geometry.n, 0);
    const index = probes.findIndex(side => side.room === room);
    if (index < 0) continue;
    const current = probes[index], target = probes[1 - index].room;
    if (!target || target === room || ctx.voidRooms.has(target)) continue;
    const candidate = link(ctx, target, 'separator', offset(center, current.inward, LINK_TUNING.insetFeet),
      negate(current.inward), [eye, point(ctx, center, room.level), point(ctx, ctx.eye(target), target.level)]);
    const previous = separators.get(target.id);
    if (!previous || geometry.length > previous.length || (geometry.length === previous.length &&
        (candidate.at[0] < previous.link.at[0] ||
          (candidate.at[0] === previous.link.at[0] && candidate.at[1] < previous.link.at[1])))) {
      separators.set(target.id, {length: geometry.length, link: candidate});
    }
  }
  links.push(...[...separators.values()].map(s => s.link));
  for (const stair of building.stairs || []) {
    if (!active(stair) || (room.level !== stair.level && room.level !== stair.to_level)) continue;
    if (!stair.from || !stair.to) continue;
    const resolved = stair.path?.length >= 3 ? stairFlights(stair, ctx.elevations.get(stair.level) ?? 0) : null;
    const first = resolved?.flights[0], last = resolved?.flights.at(-1);
    const from = first?.from || stair.from, to = first?.to || stair.to;
    const dx = to[0] - from[0], dy = to[1] - from[1], length = Math.hypot(dx, dy);
    if (!length) continue; // A zero-length stair cannot supply a unit direction.
    const u = [dx / length, dy / length];
    const v = last ? last.to.map((x,i) => (x-last.from[i])/last.length) : u;
    // Land beyond the opening; retain endpoint containment/snap as a fallback.
    const low = roomAt(ctx, offset(stair.from, u, -LINK_TUNING.probeFeet), stair.level, false) ||
      roomAt(ctx, stair.from, stair.level);
    const high = roomAt(ctx, offset(stair.to, v, LINK_TUNING.probeFeet), stair.to_level, false) ||
      roomAt(ctx, stair.to, stair.to_level);
    if (!low || !high) continue;
    const landings = resolved ? stair.path.slice(1,-1).map((p,i) => [...transform(building,p),
      resolved.landings.find(l => l.legs[0] < i+1 && l.legs[1] >= i+1).top]) : [];
    const path = [point(ctx, ctx.eye(low), low.level), point(ctx, stair.from, low.level), ...landings,
      point(ctx, stair.to, high.level), point(ctx, ctx.eye(high), high.level)];
    if (room === low && !ctx.voidRooms.has(high)) links.push(link(ctx, high, 'stair-up', stair.from, u, path));
    if (room === high && !ctx.voidRooms.has(low)) links.push(link(ctx, low, 'stair-down', stair.to, negate(v), path.slice().reverse()));
  }
  return sortLinks(links);
}

/** Exterior door connections back into every building from one yard room. */
export function yardLinks(plan, yardRoomId) {
  const yards = sortedRooms(plan.site?.yard_rooms), yard = yards.find(r => r.id === yardRoomId);
  if (!yard) return [];
  const links = [], eye = [...eyePoint(yard.polygon), null];
  for (const building of plan.buildings || []) {
    const ctx = context(building);
    for (const door of doors(ctx, yards)) {
      if (door.yard !== yard) continue;
      const {current, center} = door, room = current.room;
      if (ctx.voidRooms.has(room)) continue;
      links.push(link(ctx, room, 'outside', offset(center, current.inward, -LINK_TUNING.insetFeet),
        current.inward, [eye, point(ctx, center, room.level), point(ctx, ctx.eye(room), room.level)]));
    }
  }
  return sortLinks(links);
}
