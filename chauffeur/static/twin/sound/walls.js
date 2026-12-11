// Lot feet [x, y, height]. No scene or audio objects: share the generator's
// building datum, then intersect in the building's unrotated plan frame.
import { buildingBase, foundationShape, inPolygon } from '../twin_ground.js';

const caches = new WeakMap();
const revision = plan => plan.revision ?? plan.rev ?? null;
const present = row => !['ghost', 'proposal'].includes(row.state);
function geometry(plan) {
  let cache = caches.get(plan);
  if (cache?.revision === revision(plan)) return cache;
  const buildings = (plan.buildings || []).filter(present).map(b => {
    const angle = (b.rotation || 0) * Math.PI / 180;
    const base = buildingBase(plan, b), pos = b.position || [0, 0];
    const local = p => {
      const x = p[0] - pos[0], y = p[1] - pos[1];
      return [x * Math.cos(angle) + y * Math.sin(angle), -x * Math.sin(angle) + y * Math.cos(angle), p[2] - base];
    };
    const levels = (b.levels || []).map(l => ({...l, rooms: (b.rooms || []).filter(r => r.level === l.id && present(r)
      && !['porch', 'deck', 'patio', 'balcony'].includes(r.kind) && r.polygon?.length >= 3)}));
    const lowest = levels.reduce((first, l) => !first || (l.elevation || 0) < (first.elevation || 0) ? l : first, null);
    return {local, levels, lowest, bottom: foundationShape(plan, b).bottom - base,
      walls: (b.walls || []).filter(w => present(w) && w.kind !== 'separator' && w.from && w.to), openings: b.openings || []};
  });
  cache = {revision: revision(plan), buildings, crossings: new Map(), indoor: new Map()};
  caches.set(plan, cache);
  return cache;
}
const key = point => point.map(v => Math.round(v)).join(',');
function remember(map, key, value) {
  if (map.size >= 4096) map.clear();
  map.set(key, value);
  return value;
}
const insideLevel = (l, p) => l.rooms.some(r => inPolygon(r.polygon, p[0], p[1]));

export function isIndoor(plan, point) {
  if (!plan || !point) return false;
  const cache = geometry(plan), k = key(point);
  if (cache.indoor.has(k)) return cache.indoor.get(k);
  const value = cache.buildings.some(b => {
    const p = b.local(point);
    return b.levels.some(l => l.rooms.some(r => {
      const floor = (l.elevation || 0) + (r.floor_offset_ft || 0);
      return p[2] >= floor && p[2] < floor + (l.ceiling ?? 8) && inPolygon(r.polygon, p[0], p[1]);
    }));
  });
  return remember(cache.indoor, k, value);
}

export function wallCrossings(plan, from, to) {
  if (!plan || !from || !to) return 0;
  const cache = geometry(plan), k = `${key(from)}:${key(to)}`;
  if (cache.crossings.has(k)) return cache.crossings.get(k);
  let count = 0;
  for (const b of cache.buildings) {
    const a = b.local(from), z = b.local(to), dx = z[0] - a[0], dy = z[1] - a[1], dh = z[2] - a[2];
    for (const w of b.walls) {
      const l = b.levels.find(l => l.id === w.level);
      if (!l) continue;
      const wx = w.to[0] - w.from[0], wy = w.to[1] - w.from[1], den = dx * wy - dy * wx;
      if (Math.abs(den) < 1e-10) continue;
      const qx = w.from[0] - a[0], qy = w.from[1] - a[1];
      const t = (qx * wy - qy * wx) / den, u = (qx * dy - qy * dx) / den;
      if (t <= 1e-7 || t >= 1 - 1e-7 || u < 0 || u > 1) continue;
      const h = a[2] + t * dh - (l.elevation || 0);
      if (h < 0) {
        if (l === b.lowest && a[2] + t * dh >= b.bottom) count++;
        continue;
      }
      if (h > (w.height ?? l.ceiling ?? 8)) continue;
      const at = u * Math.hypot(wx, wy);
      const opening = b.openings.some(o => o.wall === w.id && present(o) && (!o.level || o.level === l.id)
        && at >= o.at && at <= o.at + o.width && h >= (o.sill ?? 0) && h <= (o.head ?? 7));
      count += opening ? .5 : 1;
    }
    // A shared ceiling/floor is one boundary, not two. Only count it where
    // the ray meets an occupied storey footprint, never in the open yard.
    if (Math.abs(dh) > 1e-9) {
      const levels = [...b.levels].sort((l, r) => l.elevation - r.elevation);
      const seen = new Set();
      for (let i = 1; i < levels.length; i++) {
        const l = levels[i], h = l.elevation;
        if (seen.has(h)) continue;
        seen.add(h);
        const t = (h - a[2]) / dh;
        if (t > 0 && t < 1 && insideLevel(l, [a[0] + dx * t, a[1] + dy * t])) count++;
      }
    }
  }
  return remember(cache.crossings, k, count);
}
