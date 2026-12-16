import * as THREE from 'three';
import { boxGeometry } from './twin_generator.js';
import { edgeDistance, flightLow, groundAt, groundSamples, inPolygon, segmentIntersection } from './twin_ground.js';
import { retainingWallGeometry, marksReachEdge } from './twin_retaining_wall.js';
import { padCornerHeight } from './pad_surface.js';
import { buildRailing } from './fence_geometry.js';
import { pathCentreline, pathSurfacePolygons } from './path_shapes.js';
import { paverSettings } from './paver_layout.js';
import { yardPaverLayout } from './paver_path.js';
import { PAVER_TOP_FT } from './paver_geometry.js';

import { HARDSCAPE_SLAB_TOP_FT } from './yard_surface_constants.js';
export { HARDSCAPE_SLAB_TOP_FT } from './yard_surface_constants.js';
const STAIR_TOUCH_FT = 0.25;
const STAIR_PAD_TOL_FT = 0.05;
const STAIR_MAX_IN = 36;
const EPS = 1e-9;

function stairEdgeSamples(plan, { a, length, axis, out }) {
  // Match flightLow's 1e-5 ft side offset; nudge ends along the edge too,
  // so a corner cannot sample outside the pad's adjoining sharp edge.
  const at = u => [a[0] + axis[0] * u - out[0] * 1e-5, a[1] + axis[1] * u - out[1] * 1e-5];
  const inset = Math.min(1e-5, length / 4);
  return groundSamples(plan, at(inset), at(length - inset));
}

function stairEdgeHeights(plan, pad, i) {
  const corners = () => [padCornerHeight(pad, i), padCornerHeight(pad, (i + 1) % pad.polygon.length)];
  if (!plan || !marksReachEdge(plan, pad, i)) return corners();
  const frame = edgeFrame(pad.polygon, i);
  if (!frame) return corners();
  return stairEdgeSamples(plan, frame).map(p => groundAt(plan, ...p));
}

export const padStairFall = (pad, i, plan = null) => {
  const heights = stairEdgeHeights(plan, pad, i);
  return (Math.max(...heights) - Math.min(...heights)) * 12;
};

// Plan objects are replaced on edit, so caching bounds by hardscape object is safe.
const hardscapeBounds = new WeakMap();

export const _stairTopLiftStats = {
  boundHits: 0,
  boundMisses: 0,
  pieceSkips: 0,
  layoutCalls: 0,
  stoneScans: 0,
  stoneSkips: 0,
  reset() {
    this.boundHits = 0;
    this.boundMisses = 0;
    this.pieceSkips = 0;
    this.layoutCalls = 0;
    this.stoneScans = 0;
    this.stoneSkips = 0;
  },
};

function polygonsBounds(polys, pad = 0) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const poly of polys) {
    if (!poly) continue;
    for (const p of poly) {
      if (p[0] < x0) x0 = p[0];
      if (p[1] < y0) y0 = p[1];
      if (p[0] > x1) x1 = p[0];
      if (p[1] > y1) y1 = p[1];
    }
  }
  return x0 <= x1 ? [x0 - pad, y0 - pad, x1 + pad, y1 + pad] : null;
}

function boxesOverlap(a, b) {
  return a[0] <= b[2] + EPS && a[2] >= b[0] - EPS && a[1] <= b[3] + EPS && a[3] >= b[1] - EPS;
}

function mergeBoxes(a, b) {
  if (!a) return b;
  if (!b) return a;
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];
}

function hardscapeBound(h) {
  if (hardscapeBounds.has(h)) {
    _stairTopLiftStats.boundHits++;
    return hardscapeBounds.get(h);
  }
  _stairTopLiftStats.boundMisses++;
  const polys = h.kind === 'path' ? pathSurfacePolygons(h) : (h.polygon?.length >= 3 ? [h.polygon] : []);
  let box = polygonsBounds(polys, STAIR_TOUCH_FT);
  const pavers = h.kind === 'path' ? paverSettings(h) : null;
  if (pavers && box) {
    // Every stone vertex in paverLayout lies at q + ds*T + t*N for a centreline point q,
    // |ds| <= diag / 2 and |t| <= max(width / 2, diag / 2) + 1e-8 (across bends, stepping,
    // oversized whole stones and any rotation). Union with the surface bound so both
    // lay:'level' stones and lay:'ground' / cap-fallback surfaces stay contained.
    const diag = Math.hypot(pavers.length_in || 0, pavers.width_in || 0) / 12;
    const half = Math.max(0, ...(h.widths || [h.width ?? 3]).map(w => (w ?? h.width ?? 3) / 2), diag / 2);
    const stoneReach = Math.hypot(diag / 2, half) + 1e-6;
    box = mergeBoxes(box, polygonsBounds([pathCentreline(h)], stoneReach + STAIR_TOUCH_FT));
  }
  hardscapeBounds.set(h, box);
  return box;
}

function edgeFrame(polygon, index) {
  const a = polygon[index], b = polygon[(index + 1) % polygon.length];
  if (!a || !b) return null;
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (!length) return null;
  const axis = [(b[0] - a[0]) / length, (b[1] - a[1]) / length];
  const winding = Math.sign(polygon.reduce((s, p, i) => {
    const q = polygon[(i + 1) % polygon.length]; return s + p[0] * q[1] - p[1] * q[0];
  }, 0));
  return { a, b, length, axis, out: [axis[1] * winding, -axis[0] * winding] };
}

function closestOnSegment(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], d = dx * dx + dy * dy;
  const t = d ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / d)) : 0;
  return { point: [a[0] + t * dx, a[1] + t * dy], t };
}

// Return interior sample points of `poly` near segment `a -> b` when `poly`
// overlaps or lies within STAIR_TOUCH_FT of `a -> b`; otherwise null.
function touchingSamples(poly, a, b, out, edgeSamples = []) {
  if (!poly || poly.length < 3) return null;
  let touches = inPolygon(poly, a[0], a[1]) || inPolygon(poly, b[0], b[1]);
  const samples = [];
  const nudgeEdge = (c, d, t) => {
    const dx = d[0] - c[0], dy = d[1] - c[1], len = Math.hypot(dx, dy);
    if (len < EPS) return;
    const margin = Math.min(0.25, 1e-4 / len);
    const s = Math.max(margin, Math.min(1 - margin, t));
    const p = [c[0] + dx * s, c[1] + dy * s];
    const ux = -dy / len, uy = dx / len;
    for (const step of [1e-4, 1e-6]) {
      let found = false;
      for (const sign of [1, -1]) {
        const q = [p[0] + ux * step * sign, p[1] + uy * step * sign];
        if (inPolygon(poly, q[0], q[1])) { samples.push(q); found = true; }
      }
      if (found) break;
    }
  };
  for (let i = 0; i < poly.length; i++) {
    const c = poly[i], d = poly[(i + 1) % poly.length];
    const hit = segmentIntersection(a, b, c, d);
    if (hit) {
      touches = true;
      nudgeEdge(c, d, closestOnSegment(hit, c, d).t);
    }
    const { point: pa, t: ta } = closestOnSegment(a, c, d);
    const { point: pb, t: tb } = closestOnSegment(b, c, d);
    const da = Math.hypot(a[0] - pa[0], a[1] - pa[1]);
    const db = Math.hypot(b[0] - pb[0], b[1] - pb[1]);
    const dc = edgeDistance(c, a, b), dd = edgeDistance(d, a, b);
    if (da <= STAIR_TOUCH_FT + EPS) { touches = true; nudgeEdge(c, d, ta); }
    if (db <= STAIR_TOUCH_FT + EPS) { touches = true; nudgeEdge(c, d, tb); }
    if (da <= STAIR_TOUCH_FT + EPS && db <= STAIR_TOUCH_FT + EPS) nudgeEdge(c, d, (ta + tb) / 2);
    if (dc <= STAIR_TOUCH_FT + EPS) { touches = true; nudgeEdge(c, d, 0); }
    if (dd <= STAIR_TOUCH_FT + EPS) { touches = true; nudgeEdge(c, d, 1); }
    if (dc <= STAIR_TOUCH_FT + EPS && dd <= STAIR_TOUCH_FT + EPS) nudgeEdge(c, d, 0.5);
  }
  if (!touches) return null;
  for (const u of [0, 0.5, 1]) {
    const p = [a[0] + (b[0] - a[0]) * u - out[0] * 1e-4, a[1] + (b[1] - a[1]) * u - out[1] * 1e-4];
    if (inPolygon(poly, p[0], p[1])) samples.push(p);
  }
  for (const q of edgeSamples) {
    // The ground samples already sit 1e-5 ft inside; move to the same
    // 1e-4 ft inset used by the ordinary touching-hardscape samples.
    const p = [q[0] - out[0] * 9e-5, q[1] - out[1] * 9e-5];
    if (inPolygon(poly, p[0], p[1])) samples.push(p);
  }
  return samples;
}

export function stairTopLift(plan, pad, edgeIndex) {
  const edge = pad?.edges?.[edgeIndex];
  const stair = edge?.edge === 'sharp' ? edge.stair : null;
  if (!stair || !pad?.polygon?.length) return { inches: 0, source: null };
  if (typeof stair.above_in === 'number' && Number.isFinite(stair.above_in)) {
    return { inches: Math.max(0, Math.min(STAIR_MAX_IN, stair.above_in)), source: 'manual' };
  }
  const frame = edgeFrame(pad.polygon, edgeIndex);
  if (!frame) return { inches: 0, source: null };
  const { a, b, out } = frame;
  const hi = Math.max(...stairEdgeHeights(plan, pad, edgeIndex));
  const edgeSamples = marksReachEdge(plan, pad, edgeIndex) ? stairEdgeSamples(plan, frame) : [];
  const segBox = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
  const segPaddedBox = [
    segBox[0] - STAIR_TOUCH_FT, segBox[1] - STAIR_TOUCH_FT,
    segBox[2] + STAIR_TOUCH_FT, segBox[3] + STAIR_TOUCH_FT,
  ];
  let bestTop = -Infinity, bestSource = null;
  for (const h of plan?.site?.hardscape || []) {
    const isPath = h.kind === 'path';
    if (!isPath && !(h.polygon?.length >= 3)) continue;
    const pieceBox = hardscapeBound(h);
    if (!pieceBox || !boxesOverlap(pieceBox, segBox)) {
      _stairTopLiftStats.pieceSkips++;
      continue;
    }
    let layout = null;
    const pavers = isPath ? paverSettings(h) : null;
    if (pavers) {
      _stairTopLiftStats.layoutCalls++;
      layout = yardPaverLayout(h);
    }
    if (layout && !layout.pavers.length) continue;
    const hasPavers = !!layout;
    const thickness = hasPavers ? PAVER_TOP_FT : HARDSCAPE_SLAB_TOP_FT;
    const source = hasPavers ? 'pavers' : isPath ? 'path' : 'patio';
    const elevation = h.elevation || 0;
    let matchedTop = -Infinity;
    if (hasPavers) {
      const level = pavers.lay === 'level';
      for (const stone of layout.pavers) {
        const stoneBox = polygonsBounds([stone.polygon]);
        if (!stoneBox || !boxesOverlap(stoneBox, segPaddedBox)) {
          _stairTopLiftStats.stoneSkips++;
          continue;
        }
        _stairTopLiftStats.stoneScans++;
        const samples = touchingSamples(stone.polygon, a, b, out, edgeSamples);
        if (!samples) continue;
        if (level) {
          const base = groundAt(plan, stone.centre[0], stone.centre[1]) + elevation;
          if (Math.abs(base - hi) <= STAIR_PAD_TOL_FT + EPS) matchedTop = Math.max(matchedTop, base + thickness);
        } else {
          for (const q of samples) {
            const base = groundAt(plan, q[0], q[1]) + elevation;
            if (Math.abs(base - hi) <= STAIR_PAD_TOL_FT + EPS) matchedTop = Math.max(matchedTop, base + thickness);
          }
        }
      }
    } else {
      const polys = isPath ? pathSurfacePolygons(h) : [h.polygon];
      for (const poly of polys) {
        const samples = touchingSamples(poly, a, b, out, edgeSamples);
        if (!samples) continue;
        for (const q of samples) {
          const base = groundAt(plan, q[0], q[1]) + elevation;
          if (Math.abs(base - hi) <= STAIR_PAD_TOL_FT + EPS) matchedTop = Math.max(matchedTop, base + thickness);
        }
      }
    }
    if (matchedTop > bestTop) { bestTop = matchedTop; bestSource = source; }
  }
  if (!bestSource) return { inches: 0, source: null };
  const inches = Math.round(Math.max(0, Math.min(STAIR_MAX_IN, (bestTop - hi) * 12)) * 1e6) / 1e6;
  return { inches, source: bestSource };
}

// Emit only additions: the legacy wall's buffers and UVs are never altered.
export function buildPadEdge(plan, pad, index, emit, emitTop = null) {
  const edge = pad.edges?.[index];
  if (edge?.edge !== 'sharp') return;
  const frame = edgeFrame(pad.polygon, index);
  if (!frame) return;
  const { a, length, axis, out } = frame;
  const at = (u, v, h) => [a[0] + axis[0] * u + out[0] * v, a[1] + axis[1] * u + out[1] * v, h];
  const rail = (value, start, end, embed = 0, skipStart = false) => buildRailing(start, end, value,
    g => emit(g, 'rail', 'black_metal', value.materials?.rail), embed, skipStart);
  if (edge.wall) {
    const wall = edge.wall, runs = [], same = (a, b) => Math.hypot(...a.map((v, i) => v - b[i])) < 1e-5;
    if (wall.cap || wall.rail) {
      // Reuse the wall's one-sided layer samples, higher-side choice and cuts.
      const body = retainingWallGeometry(plan, pad, index), p = body.attributes.position;
      for (let start = 0; start < p.count; start += 36) {
        const ring = [24, 25, 26, 29].map(k => [p.getX(start + k), -p.getZ(start + k), p.getY(start + k)]);
        const cap = wall.cap, thickness = cap ? (cap.thickness_in ?? 2) / 12 : 0;
        const middle = k => [0, 1].map(j => (ring[k][j] + ring[3 - k][j]) / 2);
        if (wall.rail) {
          const a = [...middle(0), ring[0][2] + thickness], b = [...middle(1), ring[1][2] + thickness], last = runs.at(-1);
          const direction = (a, b) => { const d = b.map((v, i) => v - a[i]), length = Math.hypot(...d); return d.map(v => v / length); };
          // Keep straight runs together; follow any change of height/side in
          // layered terrain, without stamping posts at every terrain sample.
          if (last && same(last[1], a) && same(direction(...last), direction(a, b))) last[1] = b;
          else runs.push([a, b]);
        }
        if (!cap) continue;
        const overhang = (cap.overhang_in ?? 1) / 12;
        // Ring order may reverse where the lower side changes.
        const n = [ring[3][0] - ring[0][0], ring[3][1] - ring[0][1]], width = Math.hypot(...n);
        const expanded = ring.map((q, k) => [q[0] + n[0] / width * overhang * (k < 2 ? -1 : 1),
          q[1] + n[1] / width * overhang * (k < 2 ? -1 : 1), q[2]]);
        emit(capPrism(expanded, thickness), 'cap', 'patio_concrete', wall.materials?.cap);
        // Only flat tops: the SSR face test also rejects sloping/vertical faces.
        if (emitTop && expanded.every(q => Math.abs(q[2] - expanded[0][2]) < 1e-6))
          emitTop(expanded.map(q => q.slice(0, 2)), expanded[0][2] + thickness);
      }
      body.dispose();
    }
    runs.forEach(([a, b], i) => rail(wall.rail, a, b, 0, i > 0 && same(runs[i - 1][1], a)));
    return;
  }
  const stair = edge.stair;
  if (!stair) return;
  const lift = stairTopLift(plan, pad, index).inches;
  const heights = stairEdgeHeights(plan, pad, index), high = Math.max(...heights);
  // Seed both the level top body and flightLow at the high corner: outside
  // grade can lie above the low corner and still give a real treaded drop.
  stairFlight(plan, frame, high + lift / 12, stair, emit, emitTop, high, { topBody: true });
}

// Shared pad/porch flight, in lot feet with absolute ground heights. Keep the
// pad's initial low separate from its lifted top so its geometry stays exact.
export function stairFlight(plan, frame, top0, stair, emit, emitTop = null, low0 = top0, { topTread = true, topBody = false } = {}) {
  const { a, length, axis, out } = frame;
  const at = (u, v, h) => [a[0] + axis[0] * u + out[0] * v, a[1] + axis[1] * u + out[1] * v, h];
  const rail = (value, start, end, embed = 0) => buildRailing(start, end, value,
    g => emit(g, 'rail', 'black_metal', value.materials?.rail), embed);
  const samples = Math.max(1, Math.ceil(length));
  const low = flightLow(plan, frame, low0);
  const drop = top0 - low, count = Math.max(1, Math.ceil(drop / ((stair.riser_in ?? 7) / 12)));
  const riser = drop / count, tread = (stair.tread_in ?? 11) / 12, run = tread * (count - 1);
  // Sample the whole footprint, including the low ground at both open ends.
  // All blocks bury their closed bottoms below the lowest of these samples.
  let footing = low - .5;
  const runSamples = Math.max(1, Math.ceil(run));
  for (let v = 0; v <= runSamples; v++) for (const p of groundSamples(plan, at(0, run * v / runSamples, 0), at(length, run * v / runSamples, 0)))
    footing = Math.min(footing, groundAt(plan, p[0], p[1]) - .5);
  for (let u = 0; u <= samples; u++) for (const p of groundSamples(plan, at(length * u / samples, 0, 0), at(length * u / samples, run, 0)))
    footing = Math.min(footing, groundAt(plan, p[0], p[1]) - .5);
  const place = (width, height, depth, u, v, y) => {
    const p = at(u, v, y);
    return boxGeometry(width, height, depth).rotateY(Math.atan2(axis[1], axis[0])).translate(p[0], y, -p[1]);
  };
  const hasTreads = stair.treads !== false, slab = hasTreads ? 1.5 / 12 : 0, nose = 1 / 12;
  // Pads suppress their earth skirt at stairs. Close that face with the inset
  // step's riser body; porch slabs and foundations already supply their own.
  if (topBody) {
    const lifted = top0 > low0 + 1e-6;
    const top = (hasTreads || !lifted ? top0 : low0) + .25 / 12 - slab;
    emit(place(length, top - footing, tread, length / 2, -tread / 2, (top + footing) / 2),
      'riser', 'patio_concrete', stair.materials?.riser);
    if (emitTop && !hasTreads && !lifted) emitTop(
      [at(0, -tread, top), at(length, -tread, top), at(length, 0, top), at(0, 0, top)].map(q => q.slice(0, 2)), top);
  }
  // The pad/porch is the top step. Its finish stays wholly inside the edge.
  if (hasTreads && topTread) {
    const top = top0 + .25 / 12;
    emit(place(length, slab, tread, length / 2, -tread / 2, top - slab / 2),
      'tread', 'patio_concrete', stair.materials?.tread);
    if (emitTop) emitTop([at(0, -tread, top), at(length, -tread, top), at(length, 0, top), at(0, 0, top)]
      .map(q => q.slice(0, 2)), top);
  }
  for (let i = 1; i < count; i++) {
    const top = top0 - i * riser, bodyTop = top - slab;
    emit(place(length, bodyTop - footing, tread, length / 2, (i - .5) * tread, (bodyTop + footing) / 2),
      'riser', 'patio_concrete', stair.materials?.riser);
    if (hasTreads) emit(place(length + 2 * nose, slab, tread + nose, length / 2, (i - .5) * tread + nose / 2, top - slab / 2),
      'tread', 'patio_concrete', stair.materials?.tread);
    if (emitTop) {
      const u0 = hasTreads ? -nose : 0, u1 = length - u0;
      const v0 = (i - 1) * tread, v1 = i * tread + (hasTreads ? nose : 0);
      emitTop([at(u0, v0, top), at(u1, v0, top), at(u1, v1, top), at(u0, v1, top)].map(q => q.slice(0, 2)), top);
    }
  }
  // Posts stand a post's width inside the flight, so none hangs off an end or the bottom step.
  const inset = Math.min(1.5 / 12, length / 4, run / 4);
  if (stair.rail && count > 1 && run > 0) for (const u of [inset, length - inset]) rail(stair.rail,
    at(u, inset, top0 - riser), at(u, run - inset, low + riser), riser);
}

function capPrism(ring, thickness) {
  const positions = [], uvs = [];
  const quad = (points, horizontal = false) => {
    const [a, b] = points, dx = b[0] - a[0], dy = b[1] - a[1], d = Math.hypot(dx, dy);
    for (const i of [0, 1, 2, 0, 2, 3]) {
      const p = points[i]; positions.push(p[0], p[2], -p[1]);
      uvs.push(horizontal ? p[0] : (p[0] * dx + p[1] * dy) / d, horizontal ? -p[1] : p[2]);
    }
  };
  const top = ring.map(p => [p[0], p[1], p[2] + thickness]);
  for (let i = 0; i < 4; i++) { const j = (i + 1) % 4; quad([ring[i], ring[j], top[j], top[i]]); }
  quad(top, true); quad([...ring].reverse(), true);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2)); g.computeVertexNormals(); return g;
}
