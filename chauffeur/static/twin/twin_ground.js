import { isSupported } from './roof_supports.js';
import { padSurfaceAt, padEdgeAt } from './pad_surface.js';
import { applyGradeMarks } from './grade_marks.js';
import { allPorches } from './gutter_presence.js';

const NO_PADS = [];
const smoothGround = t => { t = Math.max(0, Math.min(1, t)); return t * t * (3 - 2 * t); };

// Lot coordinates and returned heights are feet relative to datum zero.
export function edgeDistance(p, a, b) {
  return edgeDistanceXY(p[0], p[1], a, b);
}
function edgeDistanceXY(x, y, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], d = dx * dx + dy * dy;
  const t = d ? Math.max(0, Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / d)) : 0;
  return Math.hypot(x - a[0] - t * dx, y - a[1] - t * dy);
}
export function inPolygon(poly, x, y) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const a = poly[j], b = poly[i];
    // On-edge test without an array or hypot per edge (this runs for every
    // vertex of the house and yard at startup): a squared-distance screen far
    // looser than 1e-9, then the exact original test decides.
    const dx = b[0] - a[0], dy = b[1] - a[1], d = dx * dx + dy * dy;
    const t = d ? Math.max(0, Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / d)) : 0;
    const qx = x - a[0] - t * dx, qy = y - a[1] - t * dy;
    if (qx * qx + qy * qy < 1e-16 && Math.hypot(qx, qy) < 1e-9) return true;
    if ((a[1] > y) !== (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
  }
  return inside;
}
export function segmentIntersection(a, b, c, d) {
  const v = b.map((x, i) => x - a[i]), w = d.map((x, i) => x - c[i]), q = c.map((x, i) => x - a[i]);
  const cross = (u, v) => u[0] * v[1] - u[1] * v[0], den = cross(v, w);
  if (Math.abs(den) < 1e-10) return null;
  const t = cross(q, w) / den, u = cross(q, v) / den;
  return t >= 0 && t <= 1 && u >= 0 && u <= 1 ? a.map((x, i) => x + t * v[i]) : null;
}
export function groundAt(plan, x, y) {
  const pads = plan?.site?.terraces || NO_PADS;
  let height = 0;
  for (const pad of pads) {
    // A point further than the blend from the pad's bounding box is neither
    // on the pad nor in its slope: skip the per-edge work, which is most of
    // the cost of building a yard.
    let blend = pad.blends ? 0 : pad.blend ?? 6;
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (let i = 0; i < pad.polygon.length; i++) {
      const p = pad.polygon[i];
      if (pad.blends) blend = Math.max(blend, pad.blends[i] ?? pad.blend ?? 6);
      if (p[0] < x0) x0 = p[0]; if (p[0] > x1) x1 = p[0];
      if (p[1] < y0) y0 = p[1]; if (p[1] > y1) y1 = p[1];
    }
    const reach = Math.max(blend, 1e-6);
    if (x < x0 - reach || x > x1 + reach || y < y0 - reach || y > y1 + reach) continue;
    if (inPolygon(pad.polygon, x, y)) { height = padSurfaceAt(pad, x, y); continue; }
    if (!blend) continue;
    // Live yard objects sample this while gliding. Keep the same grade math
    // without temporary points, distance arrays or callbacks each frame.
    const arrays = pad.rise_ft || pad.blends;
    let d = Infinity, area = 0, total = 0, weighted = 0, band = 0, boundary = Infinity, boundaryHeight = 0;
    for (let i = 0; i < pad.polygon.length; i++) {
      const a = pad.polygon[i], b = pad.polygon[(i + 1) % pad.polygon.length];
      if (pad.edges?.[i]?.edge !== 'sharp') {
        const dx = b[0] - a[0], dy = b[1] - a[1], length2 = dx * dx + dy * dy;
        const t = length2 ? Math.max(0, Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / length2)) : 0;
        const distance = Math.hypot(x - a[0] - t * dx, y - a[1] - t * dy);
        if (distance < d) d = distance;
        if (arrays && distance < blend) {
          const edge = padEdgeAt(pad, i, t);
          if (distance < edge.blend) {
            const w = smoothGround(1 - distance / edge.blend);
            band = Math.max(band, w);
            if (distance < 1e-9) {
              if (distance < boundary) { boundary = distance; boundaryHeight = edge.height; }
            } else {
              const u = (w / distance) ** 2;
              total += u; weighted += u * edge.height;
            }
          }
        }
      }
      area = area + a[0] * b[1] - a[1] * b[0];
    }
    if (d >= blend) continue;
    // Legacy flat pads allocate nothing in the per-vertex/per-frame loop.
    let target = pad.height, weight;
    if (arrays) {
      if (!band) continue;
      target = boundary < Infinity ? boundaryHeight : weighted / total;
      weight = band;
    } else weight = smoothGround(1 - d / blend);
    const winding = Math.sign(area);
    for (let i = 0; i < pad.polygon.length; i++) {
      if (pad.edges?.[i]?.edge !== 'sharp') continue;
      const a = pad.polygon[i];
      const b = pad.polygon[(i + 1) % pad.polygon.length], dx = b[0] - a[0], dy = b[1] - a[1];
      const inward = winding * (dx * (y - a[1]) - dy * (x - a[0])) / Math.hypot(dx, dy);
      // Taper continuously toward the outward side of a sharp edge. Scale by
      // slope distance (not a fixed width), so the weight still reaches 1 at
      // every sloped boundary. The distance gap limits the taper's reach on
      // concave pads: a distant sharp line must not cut another slope's band.
      const clearance = Math.max(0, inward) + Math.max(0, edgeDistanceXY(x, y, a, b) - d);
      weight *= smoothGround(clearance / d);
    }
    height += weight * (target - height);
  }
  if (plan?.site?.grade_marks?.length) height = applyGradeMarks(plan.site.grade_marks, x, y, height);
  return height;
}
// Include both sides of layer boundaries: a narrow, sharp depression between
// the one-foot terrain samples must still set the flight's drop and footing.
export function groundSamples(plan, a, b) {
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]), cuts = [0, 1];
  if (!length) return [a];
  for (let d = 1; d < length; d++) cuts.push(d / length);
  for (const layer of plan?.site?.terraces || []) layer.polygon.forEach((p, i) => {
    const hit = segmentIntersection(a, b, p, layer.polygon[(i + 1) % layer.polygon.length]);
    if (hit) {
      const t = Math.hypot(hit[0] - a[0], hit[1] - a[1]) / length;
      cuts.push(Math.max(0, t - 1e-7), Math.min(1, t + 1e-7));
    }
  });
  return cuts.map(t => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
}

// The lowest ground just outside a flight's top edge (lot feet), as stairFlight builds it.
export function flightLow(plan, frame, top0) {
  const { a, length, axis, out } = frame;
  const at = u => [a[0] + axis[0] * u + out[0] * 1e-5, a[1] + axis[1] * u + out[1] * 1e-5];
  let low = top0;
  for (const p of groundSamples(plan, at(0), at(length))) low = Math.min(low, groundAt(plan, p[0], p[1]));
  return low;
}
// A pool's datum. The coping is built from 0.3 to 0.45 ft over it, and a paving slab is 0.3 ft
// thick, so a pool with a coping is seated 0.12 ft into the ground: its coping top then stands
// 0.03 ft over the paving beside it, level to the eye and never in the same plane.
export const POOL_SEAT = .12;
export const poolDatum = (plan, pool) => groundAt(plan, ...pool.polygon[0]) + (pool.elevation || 0)
  - ((pool.coping ?? 1) > 0 ? POOL_SEAT : 0);
export function buildingFootprint(b) {
  const first = [...(b.levels || [])].sort((a, c) => a.elevation - c.elevation)[0];
  if (first?.outline?.length >= 3) return first.outline;
  const points = (b.rooms || []).filter(r => r.level === first?.id).flatMap(r => r.polygon || [])
    .concat((b.walls || []).flatMap(w => w.from ? [w.from, w.to] : []));
  if (!points.length) for (const s of b.roof?.sections || []) if (isSupported(s)) {
    const [x,y,X,Y] = s.rect;
    points.push([x,y],[X,y],[X,Y],[x,Y]);
  }
  if (!points.length) return [];
  const lo = [0, 1].map(i => Math.min(...points.map(p => p[i]))), hi = [0, 1].map(i => Math.max(...points.map(p => p[i])));
  return [[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]];
}
const footprintCache = new WeakMap();
export function footprintGround(plan, b) {
  const poly = buildingFootprint(b), a = (b.rotation || 0) * Math.PI / 180, pos = b.position || [0, 0];
  const key = JSON.stringify([poly, pos, a, plan?.site?.terraces, ...(plan?.site?.grade_marks?.length ? [plan.site.grade_marks] : [])]);
  const cached = footprintCache.get(b); if (cached?.key === key) return cached.value;
  const world = p => [pos[0] + p[0] * Math.cos(a) - p[1] * Math.sin(a), pos[1] + p[0] * Math.sin(a) + p[1] * Math.cos(a)];
  const heights = [], sample = p => heights.push(groundAt(plan, ...world(p)));
  if (!poly.length) return { low: groundAt(plan, ...pos), high: groundAt(plan, ...pos) };
  poly.forEach((p, i) => { const q = poly[(i + 1) % poly.length], n = Math.ceil(Math.hypot(q[0] - p[0], q[1] - p[1]));
    for (let j = 0; j <= n; j++) sample(p.map((v, k) => v + (q[k] - v) * j / Math.max(1, n))); });
  const xs = poly.map(p => p[0]), ys = poly.map(p => p[1]);
  for (let x = Math.min(...xs); x <= Math.max(...xs); x += 1) for (let y = Math.min(...ys); y <= Math.max(...ys); y += 1)
    if (inPolygon(poly, x, y)) sample([x, y]);
  const local = p => { const x = p[0] - pos[0], y = p[1] - pos[1]; return [x * Math.cos(a) + y * Math.sin(a), -x * Math.sin(a) + y * Math.cos(a)]; };
  for (const pad of plan?.site?.terraces || []) for (const p of pad.polygon) if (inPolygon(poly, ...local(p))) heights.push(groundAt(plan, ...p));
  const outline = poly.map(world);
  // Include authored peaks between grid samples, including a narrow line
  // crossing the footprint with both endpoints outside it.
  const nearest = (p, a, b) => {
    const dx = b[0] - a[0], dy = b[1] - a[1], length2 = dx * dx + dy * dy;
    const t = length2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2)) : 0;
    return [a[0] + t * dx, a[1] + t * dy];
  };
  for (const mark of plan?.site?.grade_marks || []) {
    const reach = Math.max(...mark.blends);
    for (const p of mark.points) {
      if (inPolygon(poly, ...local(p))) heights.push(groundAt(plan, ...p));
      for (let j = 0; j < outline.length; j++) {
        const q = nearest(p, outline[j], outline[(j + 1) % outline.length]);
        if (Math.hypot(p[0] - q[0], p[1] - q[1]) <= reach) heights.push(groundAt(plan, ...q));
      }
    }
    for (let i = 1; i < mark.points.length; i++) for (let j = 0; j < outline.length; j++) {
      const c = outline[j], q = nearest(c, mark.points[i - 1], mark.points[i]);
      if (Math.hypot(c[0] - q[0], c[1] - q[1]) <= reach) {
        heights.push(groundAt(plan, ...c));
        if (inPolygon(poly, ...local(q))) heights.push(groundAt(plan, ...q));
      }
      const p = segmentIntersection(mark.points[i - 1], mark.points[i], outline[j], outline[(j + 1) % outline.length]);
      if (p) heights.push(groundAt(plan, ...p));
    }
  }
  for (const pad of plan?.site?.terraces || []) for (let i = 0; i < pad.polygon.length; i++) for (let j = 0; j < outline.length; j++) {
    const p = segmentIntersection(pad.polygon[i], pad.polygon[(i + 1) % pad.polygon.length], outline[j], outline[(j + 1) % outline.length]);
    if (p) heights.push(groundAt(plan, ...p));
  }
  const value = { low: heights.reduce((v, h) => Math.min(v, h), Infinity), high: heights.reduce((v, h) => Math.max(v, h), -Infinity) };
  footprintCache.set(b, { key, value }); return value;
}
export function buildingBase(plan, b) {
  return b?.foundation?.mode === 'auto' ? footprintGround(plan, b).high + (b.foundation.offset_ft || 0) : b?.base || 0;
}
// Plain crossing test; unlike inPolygon, a point on an edge gets no special answer.
export const insideRing = (p, poly) => { let v = false; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) if ((poly[i][1] > p[1]) !== (poly[j][1] > p[1]) && p[0] < (poly[j][0] - poly[i][0]) * (p[1] - poly[i][1]) / (poly[j][1] - poly[i][1]) + poly[i][0]) v = !v; return v; };
// What a yard piece at `at` stands on: the lot's ground, or the deck of a porch over it.
export function furnitureGround(plan, at) {
  let elevation = groundAt(plan, ...at);
  for (const b of plan.buildings || []) for (const porch of allPorches(b)) if (porch.polygon) {
    const pos = b.position || [0, 0], angle = -(b.rotation || 0) * Math.PI / 180;
    const x = at[0] - pos[0], y = at[1] - pos[1];
    const point = [Math.cos(angle) * x - Math.sin(angle) * y, Math.sin(angle) * x + Math.cos(angle) * y];
    if (insideRing(point, porch.polygon)) {
      const room = (b.rooms || []).find(r => r.kind === 'porch' && r.state !== 'ghost'
        && r.level === (porch.level || b.levels[0]?.id) && insideRing(point, r.polygon));
      elevation = buildingBase(plan, b) + porch.floor + (room?.floor_offset_ft || 0);
    }
  }
  return elevation;
}
// Existing marker/host consumers add the saved base themselves.
export const buildingGround = (plan, b) => buildingBase(plan, b) - (b?.base || 0);
export function foundationShape(plan, b) {
  const base = buildingBase(plan, b), ground = footprintGround(plan, b);
  return { polygon: buildingFootprint(b), top: base, bottom: Math.min(ground.low, base - (b.foundation?.thickness_ft ?? 1)), base };
}
