import * as THREE from 'three';
import { clipHalf, cutPolygons } from './pool_features.js';
import { stairFlights, stairOutline } from './stair_path.js';
import { inPolygon, edgeDistance, segmentIntersection } from './twin_ground.js';

export { flatCeilingOn, vaultedCeilingSlot } from './ceiling_slots.js';

const DEGEN_AREA = 1e-9;
const HEIGHT_EPS = 1e-5;
const BOUNDS_EPS = 1e-4; // Bounds culling tolerance only; never expand a roof footprint.
export const FLOOR_SLAB_FT = 0.8;
export const HEADROOM_FT = 80 / 12;

function signedArea(poly) {
  let sum = 0;
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length];
    sum += a[0] * b[1] - a[1] * b[0];
  }
  return sum * 0.5;
}

const polyArea = poly => Math.abs(signedArea(poly));
const containsPoint = (poly, p) => inPolygon(poly, ...p)
  || poly.some((a, i) => edgeDistance(p, a, poly[(i + 1) % poly.length]) < 1e-7);

// Keep contained holes by identity: existing triangulation and bake bytes stay
// unchanged. Crossing holes may be concave, as may their receiving room.
export function trimHole(hole, polygon) {
  if (!(hole?.length >= 3 && polygon?.length >= 3)) return [];
  const bounds = poly => [0, 1].map(axis => Math.min(...poly.map(p => p[axis])))
    .concat([0, 1].map(axis => Math.max(...poly.map(p => p[axis]))));
  const h = bounds(hole), r = bounds(polygon);
  if ([0, 1].some(axis => h[axis + 2] < r[axis] - 1e-7 || h[axis] > r[axis + 2] + 1e-7)) return [];
  const cornersInside = [0, 1].every(axis => h[axis] >= r[axis] - 1e-7 && h[axis + 2] <= r[axis + 2] + 1e-7)
    && hole.every(p => containsPoint(polygon, p));
  if (cornersInside && isConvex(polygon)) return [hole];
  const parts = [], masks = triangulate2D(polygon);
  for (const tri of triangulate2D(hole)) for (const mask of masks) {
    let part = tri;
    for (let i = 0; i < 3 && part.length; i++)
      part = clipHalf(part, mask[i], mask[(i + 1) % 3], Math.sign(signedArea(mask)));
    if (part.length && polyArea(part) > DEGEN_AREA) parts.push(part);
  }
  // In a concave room, contained corners can still bridge an outside notch.
  if (cornersInside && Math.abs(parts.reduce((sum, p) => sum + polyArea(p), 0) - polyArea(hole)) < 1e-7)
    return [hole];
  return parts;
}

// height(u) = start + step + pitch * (u + nosing), in plan feet.
export function stairNosingLine(stair, start, run) {
  const rise = stair.rise_to - start;
  return { rise, pitch: rise / run, stepRun: run / stair.risers, step: rise / stair.risers,
    nosing: stair.style === 'closed' ? 1 / 12 : 0 };
}

// Plan x/y/z feet, like flatCeilingPatches. The opening has clockwise winding.
export function stairOpening(stair, inset = 0, cut = null) {
  if (stair.path?.length >= 3) {
    // A full outline needs only the plan shape, including for upper stairs
    // whose starting elevation is unavailable at this call site.
    const resolved = stairFlights(stair, cut?.start ?? Math.min(0, stair.rise_to - 1), false);
    if (!resolved) return [];
    const ordered = [...resolved.flights.map(f => ({order:f.leg*2,f})),
      ...resolved.landings.map(l => ({order:l.legs[0]*2+1,l}))].sort((a,b) => a.order-b.order);
    const pieces = []; let needed = !cut || stair.opening !== 'headroom';
    for (const {f,l} of ordered) {
      if (f) {
        if (!needed && cut && f.top + HEADROOM_FT + FLOOR_SLAB_FT <= cut.elevation) continue;
        const piece = stairOpening({ ...stair, path: null, from: f.from, to: f.to, risers: f.risers, rise_to: f.top },
          0, !needed && cut ? { ...cut, start: f.base } : null);
        if (piece.length) { needed = true; pieces.push(piece); }
      } else if (needed || l.top + HEADROOM_FT + FLOOR_SLAB_FT > cut.elevation) {
        needed = true; pieces.push(l.polygon);
      }
    }
    return stairOutline(stair, pieces, inset);
  }
  const dx = stair.to[0] - stair.from[0], dy = stair.to[1] - stair.from[1], run = Math.hypot(dx, dy);
  let u0 = 0;
  if (stair.opening === 'headroom' && cut) {
    const { rise, pitch, step, nosing } = stairNosingLine(stair, cut.start, run);
    if (run > 0 && rise > 0 && stair.risers > 0)
      u0 = Math.max(0, Math.min(run, (cut.elevation - FLOOR_SLAB_FT - HEADROOM_FT - cut.start - step) / pitch - nosing));
  }
  if (!(run - u0 > 2 * inset && stair.width > 2 * inset)) return [];
  const nx = -dy / run * (stair.width / 2 - inset), ny = dx / run * (stair.width / 2 - inset);
  const from = [stair.from[0] + dx / run * (u0 + inset), stair.from[1] + dy / run * (u0 + inset)];
  const to = [stair.to[0] - dx / run * inset, stair.to[1] - dy / run * inset];
  return [[from[0] + nx, from[1] + ny], [to[0] + nx, to[1] + ny],
    [to[0] - nx, to[1] - ny], [from[0] - nx, from[1] - ny]];
}

// Close an edge between two height functions, facing into the opening. Split
// height crossings first: a crossing quad would otherwise fold over itself.
function stairClosingFace(output, a, b, heightA, heightB, clockwise = true) {
  const da = heightA(a) - heightB(a), db = heightA(b) - heightB(b);
  if (da * db < 0 && Math.abs(da) > 1e-8 && Math.abs(db) > 1e-8) {
    const t = da / (da - db), mid = a.map((v, i) => v + t * (b[i] - v));
    stairClosingFace(output, a, mid, heightA, heightB, clockwise);
    stairClosingFace(output, mid, b, heightA, heightB, clockwise);
    return;
  }
  const lower = p => [p[0], p[1], Math.min(heightA(p), heightB(p))];
  const upper = p => [p[0], p[1], Math.max(heightA(p), heightB(p))];
  const points = [lower(a), lower(b), upper(b), upper(a)];
  for (const ids of [[0, 1, 2], [0, 2, 3]]) {
    const triangle = ids.map(i => points[i]);
    emitTriangle(output, ...(clockwise ? triangle : triangle.reverse()));
  }
}

// Split an authored edge at polygon crossings, never at triangulation seams.
// Boundary-coincident intervals belong to neither the interior nor exterior.
export function clipBoundarySegment(a, b, polygons, keepInside = true) {
  const d = b.map((v, k) => v - a[k]), size2 = d[0] ** 2 + d[1] ** 2;
  if (!size2) return [];
  const ts = [0, 1], at = t => a.map((v, k) => v + d[k] * t), result = [];
  for (const poly of polygons) for (let j = 0; j < poly.length; j++) {
    const p = poly[j], q = poly[(j + 1) % poly.length], hit = segmentIntersection(a, b, p, q);
    for (const v of [hit, edgeDistance(p, a, b) < 1e-7 ? p : null]) if (v)
      ts.push(Math.max(0, Math.min(1, ((v[0] - a[0]) * d[0] + (v[1] - a[1]) * d[1]) / size2)));
  }
  ts.sort((x, y) => x - y);
  for (let j = 1; j < ts.length; j++) {
    if (ts[j] - ts[j - 1] < 1e-9) continue;
    const mid = at((ts[j] + ts[j - 1]) / 2);
    const onBoundary = poly => poly.some((p, k) => edgeDistance(mid, p, poly[(k + 1) % poly.length]) < 1e-7);
    const keep = keepInside
      ? polygons.some(poly => inPolygon(poly, ...mid) && !onBoundary(poly))
      : !polygons.some(poly => inPolygon(poly, ...mid) || onBoundary(poly));
    if (keep) result.push([at(ts[j - 1]), at(ts[j])]);
  }
  return result;
}

export function stairHoleEdges(polygon, slabBottom, floorTop, outlines = null, { ceilings = [], walls = [] } = {}) {
  const positions = [];
  if (!(polygon?.length >= 3 && floorTop > slabBottom)) return positions;
  // Only lower flat ceilings change the old slab-edge stream. In particular,
  // no-band rooms keep their exact vertices, triangle order and bake bytes.
  const low = ceilings.filter(r => r.z < slabBottom - 1e-7);
  const partition = (a, b, regions) => {
    const d = b.map((v, i) => v - a[i]), size2 = d[0] ** 2 + d[1] ** 2, ts = [0, 1];
    for (const { polygon: poly } of regions) for (let i = 0; i < poly.length; i++) {
      const p = poly[i], q = poly[(i + 1) % poly.length], hit = segmentIntersection(a, b, p, q);
      for (const v of [hit, edgeDistance(p, a, b) < 1e-7 ? p : null]) if (v)
        ts.push(Math.max(0, Math.min(1, ((v[0]-a[0])*d[0]+(v[1]-a[1])*d[1])/size2)));
    }
    // A roof-fitted wall can cross either ceiling line within one panel.
    // Split that crossing before clamping the band to its exposed height.
    for (const r of regions) if (r.height && (containsPoint(r.polygon,a) || containsPoint(r.polygon,b)
      || r.polygon.some((p,i) => segmentIntersection(a,b,p,r.polygon[(i+1)%r.polygon.length])
        || edgeDistance(p,a,b)<1e-7))) for (const z of [slabBottom, ...low.map(c => c.z)]) {
      const da=r.height(a)-z, db=r.height(b)-z;
      if (da*db<0) ts.push(da/(da-db));
    }
    ts.sort((x, y) => x-y);
    const at = t => a.map((v, i) => v + d[i]*t), result = [];
    for (let i = 1; i < ts.length; i++) if (ts[i]-ts[i-1] > 1e-8)
      result.push([at(ts[i-1]), at(ts[i]), at((ts[i-1]+ts[i])/2)]);
    return result;
  };
  const ceilingAt = p => Math.min(slabBottom, ...low.filter(r => containsPoint(r.polygon, p)).map(r => r.z));
  const contained = !outlines || outlines.some(poly => trimHole(polygon, poly)[0] === polygon);
  for (let i = 0; i < polygon.length; i++) {
    const a = polygon[i], b = polygon[(i + 1) % polygon.length];
    const segments = contained ? [[a, b]] : clipBoundarySegment(a, b, outlines);
    for (const [p, q] of segments) {
      const parts = low.length ? partition(p, q, low) : [[p, q, p]];
      // Adjacent rooms at the same height need no extra seam.
      const merged = [];
      for (const [x, y, mid] of parts) {
        const z = ceilingAt(mid), last = merged.at(-1);
        if (last && last.z === z) last.b = y; else merged.push({a:x,b:y,z});
      }
      for (const {a, b, z} of merged)
        stairClosingFace(positions, a, b, () => z, () => floorTop, signedArea(polygon) < 0);
    }
  }
  // A trimmed opening also has real edges on the receiving outline. Its slab
  // already owns the upper face there; close only the exposed band beneath it.
  if (!contained && low.length) for (const outline of outlines || []) for (let i = 0; i < outline.length; i++) {
    for (const [p, q] of clipBoundarySegment(outline[i], outline[(i+1)%outline.length], [polygon])) {
      const merged = [];
      for (const [a, b, mid] of partition(p, q, [...low, ...walls])) {
        const z = ceilingAt(mid);
        if (z >= slabBottom - 1e-7) continue;
        const owners = walls.filter(w => containsPoint(w.polygon, mid));
        const bottom = p => Math.min(slabBottom, Math.max(z, ...owners.map(w => w.height(p))));
        const za=bottom(a), zb=bottom(b), flat=Math.abs(za-zb)<1e-7, last=merged.at(-1);
        if (flat && last?.flat && Math.abs(last.z-za)<1e-7 && Math.hypot(...a.map((v,i)=>v-last.b[i]))<1e-7)
          last.b=b;
        else merged.push({a,b,bottom:flat?()=>za:bottom,flat,z:za});
      }
      for (const {a,b,bottom} of merged)
        stairClosingFace(positions, a, b, bottom, () => slabBottom, signedArea(outline) < 0);
    }
  }
  return positions;
}

// Straight soffit and the two long sides plus foot. Endpoint ceiling lines
// are authoritative; equal storey ceiling heights give constant headroom.
export function stairwellSoffit(stair, lowerCeiling, upperCeiling, floorTop, { preparedCaps = [], floorZ = -Infinity, closureInset = 0, polygon = stairOpening(stair) } = {}) {
  const soffit = [], sides = [], foot = [];
  if (stair.path?.length >= 3) return { soffit, sides, foot };
  if (!polygon.length || ![lowerCeiling, upperCeiling, floorTop].every(Number.isFinite)) return { soffit, sides, foot };
  // Keep the soffit across the full opening, but seat shaft faces just inside
  // the slab's hole walls, like the cut-edge finish, to avoid coplanar faces.
  const footPoint = polygon[0].map((v, i) => (v + polygon[3][i]) / 2);
  // Preserve the authored endpoints exactly for legacy/full openings.
  const from = Math.hypot(footPoint[0] - stair.from[0], footPoint[1] - stair.from[1]) < 1e-10 ? stair.from : footPoint;
  const to = stair.to;
  const trimmed = { ...stair, from, to };
  const closingPolygon = closureInset ? stairOpening(trimmed, closureInset) : polygon;
  const dx = to[0] - from[0], dy = to[1] - from[1], run2 = dx * dx + dy * dy;
  const height = p => lowerCeiling + (upperCeiling - lowerCeiling)
    * ((p[0] - from[0]) * dx + (p[1] - from[1]) * dy) / run2;
  const close = (output, a, b, top, base) => {
    const da = top(a) - base(a), db = top(b) - base(b);
    // A raised head floor can cross the soffit near the foot. The cut edge
    // already closes that slab band; only close the interval above the base.
    if (da <= 0 && db <= 0) return;
    if (da * db < 0) {
      const t = da / (da - db), mid = a.map((v, i) => v + t * (b[i] - v));
      if (da < 0) a = mid; else b = mid;
    }
    stairClosingFace(output, a, b, top, base);
  };
  emitPoly(soffit, polygon, height);
  // Use the room ceiling partitioner for the sloping plane as well. It
  // splits roof exchanges and closes retained-roof steps before emitting.
  // Ignore roofs below the destination floor, as the Flat path does, while
  // allowing the soffit's foot itself to start below that floor.
  const caps = preparedCaps.flatMap(cap => {
    const tri = Number.isFinite(floorZ) ? clipLinear(cap.tri, p => cap.height(p) + .02 - floorZ, true) : cap.tri;
    return tri.length ? [{ ...cap, tri }] : [];
  });
  if (caps.length) {
    const group = {}, options = { fallbackGroup: group, preparedCaps: caps, keepEdgeStrips: true };
    const capped = flatCeilingPatches({ polygon }, [{ group, positions: soffit, offset: 0 }],
      Math.max(lowerCeiling, upperCeiling), options).get(group) || [];
    // Both ends of a closing face must stay below the roof, even if the
    // roof dips below the floor. Intersect each closing edge with both capped
    // surfaces so inset faces split at the actual roof/soffit exchanges too.
    const bottom = flatCeilingPatches({ polygon }, [], floorTop, options).get(group) || [];
    for (const edge of closingPolygon.length ? [0, 2, 3] : []) {
      const a = closingPolygon[edge], b = closingPolygon[(edge + 1) % 4], ex = b[0] - a[0], ey = b[1] - a[1];
      const intervals = positions => {
        const result = [];
        for (let i = 0; i < positions.length; i += 9) {
          const tri = [0, 3, 6].map(j => positions.slice(i + j, i + j + 3));
          if (polyArea(tri) < DEGEN_AREA) continue;
          const sign = Math.sign(signedArea(tri));
          let lo = 0, hi = 1;
          for (let j = 0; j < 3; j++) {
            const p = tri[j], q = tri[(j + 1) % 3];
            const start = sign * ((q[0] - p[0]) * (a[1] - p[1]) - (q[1] - p[1]) * (a[0] - p[0]));
            const delta = sign * ((q[0] - p[0]) * ey - (q[1] - p[1]) * ex);
            if (Math.abs(delta) < 1e-10) { if (start < -1e-9) hi = -1; }
            else if (delta > 0) lo = Math.max(lo, -start / delta);
            else hi = Math.min(hi, -start / delta);
          }
          if (hi - lo < 1e-8) continue;
          const [p, q, r] = tri, cross = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
          const dx = ((q[2] - p[2]) * (r[1] - p[1]) - (r[2] - p[2]) * (q[1] - p[1])) / cross;
          const dy = ((q[0] - p[0]) * (r[2] - p[2]) - (r[0] - p[0]) * (q[2] - p[2])) / cross;
          result.push({ lo, hi, height: v => p[2] + dx * (v[0] - p[0]) + dy * (v[1] - p[1]) });
        }
        return result;
      };
      for (const top of intervals(capped)) for (const base of intervals(bottom)) {
        const lo = Math.max(0, top.lo, base.lo), hi = Math.min(1, top.hi, base.hi);
        if (hi - lo < 1e-8) continue;
        close(edge === 3 ? foot : sides, [a[0] + ex * lo, a[1] + ey * lo],
          [a[0] + ex * hi, a[1] + ey * hi], top.height, base.height);
      }
    }
    return { soffit: capped, sides, foot };
  }
  if (closingPolygon.length) {
    for (const i of [0, 2]) close(sides, closingPolygon[i], closingPolygon[(i + 1) % 4], height, () => floorTop);
    close(foot, closingPolygon[3], closingPolygon[0], height, () => floorTop);
  }
  return { soffit, sides, foot };
}

function isConvex(poly) {
  if (poly.length < 3) return false;
  let sign = 0;
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length], c = poly[(i + 2) % poly.length];
    const cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    if (Math.abs(cross) <= 1e-9) continue;
    const s = Math.sign(cross);
    if (sign && s !== sign) return false;
    sign = s;
  }
  return sign !== 0;
}

function triangulate2D(poly) {
  if (!(poly?.length >= 3)) return [];
  return THREE.ShapeUtils.triangulateShape(poly.map(p => new THREE.Vector2(p[0], p[1])), [])
    .map(ids => ids.map(i => poly[i]));
}

export function polygonsOverlap(polyA, polyB) {
  if (!(polyA?.length >= 3) || !(polyB?.length >= 3)) return false;
  let ax0 = Infinity, ay0 = Infinity, ax1 = -Infinity, ay1 = -Infinity;
  for (const p of polyA) {
    if (p[0] < ax0) ax0 = p[0]; if (p[0] > ax1) ax1 = p[0];
    if (p[1] < ay0) ay0 = p[1]; if (p[1] > ay1) ay1 = p[1];
  }
  let bx0 = Infinity, by0 = Infinity, bx1 = -Infinity, by1 = -Infinity;
  for (const p of polyB) {
    if (p[0] < bx0) bx0 = p[0]; if (p[0] > bx1) bx1 = p[0];
    if (p[1] < by0) by0 = p[1]; if (p[1] > by1) by1 = p[1];
  }
  if (ax1 <= bx0 + 1e-6 || bx1 <= ax0 + 1e-6 || ay1 <= by0 + 1e-6 || by1 <= ay0 + 1e-6) return false;
  const trisA = triangulate2D(polyA), trisB = triangulate2D(polyB);
  for (const ta of trisA) {
    for (const tb of trisB) {
      const sign = Math.sign(signedArea(tb));
      if (!sign) continue;
      let poly = ta;
      for (let j = 0; j < 3 && poly.length; j++) poly = clipHalf(poly, tb[j], tb[(j + 1) % 3], sign);
      if (poly.length >= 3 && polyArea(poly) > 1e-6) return true;
    }
  }
  return false;
}

function simplifyConvex(poly) {
  if (poly.length < 3) return [];
  let pts = [];
  for (const p of poly) {
    const prev = pts.at(-1);
    if (!prev || Math.hypot(p[0] - prev[0], p[1] - prev[1]) > 1e-8) pts.push(p);
  }
  while (pts.length > 1 && Math.hypot(pts[0][0] - pts.at(-1)[0], pts[0][1] - pts.at(-1)[1]) <= 1e-8) pts.pop();
  if (pts.length < 3) return [];
  let changed = true;
  while (changed && pts.length >= 3) {
    changed = false;
    for (let i = 0; i < pts.length; i++) {
      const a = pts[(i + pts.length - 1) % pts.length], b = pts[i], c = pts[(i + 1) % pts.length];
      const len = Math.hypot(c[0] - a[0], c[1] - a[1]);
      const cross = Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
      if (len < 1e-8 || cross / len < 1e-8) {
        // Recheck neighbours after each removal. Two nearly coincident
        // corners can each look collinear against the other's old edge;
        // removing both at once can erase a whole positive-area patch.
        pts.splice(i, 1);
        changed = true;
        break;
      }
    }
  }
  return pts.length >= 3 && polyArea(pts) > DEGEN_AREA ? pts : [];
}

function clipLinear(poly, evalFn, keepPositive) {
  const sign = keepPositive ? 1 : -1;
  const out = [];
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i], q = poly[(i + 1) % poly.length];
    const sp = sign * evalFn(p), sq = sign * evalFn(q);
    if (sp >= -1e-9) out.push(p);
    if ((sp > 1e-9 && sq < -1e-9) || (sp < -1e-9 && sq > 1e-9)) {
      const t = sp / (sp - sq);
      out.push([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])]);
    }
  }
  const clean = out.filter((p, i) => {
    const prev = out[(i + out.length - 1) % out.length];
    return Math.hypot(p[0] - prev[0], p[1] - prev[1]) > 1e-8;
  });
  return clean.length >= 3 && polyArea(clean) > DEGEN_AREA ? clean : [];
}

function emitTriangle(output, a, b, c) {
  // Test the coordinates the geometry buffer will actually hold: Float32
  // rounding can collapse a tiny triangle even when its double area is nonzero.
  const ux = Math.fround(b[0]) - Math.fround(a[0]), uy = Math.fround(b[1]) - Math.fround(a[1]), uz = Math.fround(b[2]) - Math.fround(a[2]);
  const vx = Math.fround(c[0]) - Math.fround(a[0]), vy = Math.fround(c[1]) - Math.fround(a[1]), vz = Math.fround(c[2]) - Math.fround(a[2]);
  if (Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) < 2e-6) return;
  output.push(...a, ...b, ...c);
}

function emitPoly(output, poly, heightFn) {
  const clean = simplifyConvex(poly);
  if (clean.length < 3) return;
  const ccw = THREE.ShapeUtils.isClockWise(clean.map(p => new THREE.Vector2(...p))) ? [...clean].reverse() : clean;
  const n = ccw.length;
  let apex = 0;
  if (n > 3) {
    let bestMin = -1;
    for (let i = 0; i < n; i++) {
      let minA = Infinity;
      const a = ccw[i];
      for (let j = 1; j + 1 < n; j++) {
        const b = ccw[(i + j + 1) % n], c = ccw[(i + j) % n];
        const area = Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) * 0.5;
        if (area < minA) minA = area;
      }
      if (minA > bestMin) { bestMin = minA; apex = i; }
    }
  }
  const a = ccw[apex];
  for (let j = 1; j + 1 < n; j++) {
    const b = ccw[(apex + j + 1) % n], c = ccw[(apex + j) % n];
    const area = Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) * 0.5;
    if (area <= DEGEN_AREA) continue;
    // A triangle thinner than plan Float32 precision collapses into a
    // spurious vertical face when the geometry buffer is built.
    if (2 * area < 1e-5 * Math.max(Math.hypot(b[0] - a[0], b[1] - a[1]),
      Math.hypot(c[0] - a[0], c[1] - a[1]), Math.hypot(c[0] - b[0], c[1] - b[1]))) continue;
    emitTriangle(output, ...[a, b, c].map(p => [p[0], p[1], heightFn(p)]));
  }
}

function emitClipped(output, poly, height, flatZ, emit = emitPoly) {
  let minD = Infinity, maxD = -Infinity;
  for (const p of poly) {
    const d = height(p) - flatZ;
    if (d < minD) minD = d;
    if (d > maxD) maxD = d;
  }
  if (minD >= -HEIGHT_EPS) { emit(output, poly, () => flatZ); return; }
  if (maxD <= HEIGHT_EPS) { emit(output, poly, height); return; }
  const below = clipLinear(poly, p => height(p) - flatZ, false);
  const above = clipLinear(poly, p => height(p) - flatZ, true);
  if (!below.length) { emit(output, poly, () => flatZ); return; }
  emit(output, below, height);
  if (above.length) emit(output, above, () => flatZ);
}

function initialPieces(outline, cuts = []) {
  const parts = !cuts.length && outline.length <= 4 && isConvex(outline)
    ? [outline] : cutPolygons(outline, cuts);
  return parts.filter(p => polyArea(p) > DEGEN_AREA);
}

// Lowest support underside height (minus support.offset, default 0.02 ft) over
// a polygon, used to seat porch flat ceilings at the lowest overhead underside.
export function lowestSupportHeight(polygon, supports, cuts = [], floorZ = -Infinity) {
  if (!(polygon?.length >= 3) || !supports?.length) return Infinity;
  const pieces = initialPieces(polygon, cuts);
  if (!pieces.length) return Infinity;
  let minZ = Infinity;
  for (const { positions, offset = 0.02 } of supports) {
    for (let i = 0; i < positions.length; i += 9) {
      const tri = [0, 3, 6].map(j => positions.slice(i + j, i + j + 3));
      const [a, b, c] = tri;
      const cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
      if (Math.abs(cross) < 1e-8) continue;
      const sign = Math.sign(cross);
      const height = p => {
        const u = ((p[0] - a[0]) * (c[1] - a[1]) - (p[1] - a[1]) * (c[0] - a[0])) / cross;
        const v = ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / cross;
        return a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2]) - offset;
      };
      for (const part of pieces) {
        let poly = part;
        for (let j = 0; j < 3 && poly.length; j++) poly = clipHalf(poly, tri[j], tri[(j + 1) % 3], sign);
        if (poly.length < 3 || polyArea(poly) <= DEGEN_AREA) {
          // A porch can meet a roof along one edge with no positive-area
          // overlap. Its flat line must meet that underside too.
          const within = (outline, p) => {
            const sign = Math.sign(signedArea(outline));
            return outline.every((a, j) => {
              const b = outline[(j + 1) % outline.length];
              return sign * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) >= -1e-8;
            });
          };
          const contact = [...part.filter(p => within(tri, p)), ...tri.filter(p => within(part, p))];
          for (const p of contact) if (height(p) + offset > floorZ + 1e-7) minZ = Math.min(minZ, height(p));
          continue;
        }
        if (Number.isFinite(floorZ)) poly = clipLinear(poly, p => height(p) + offset - floorZ - 1e-7, true);
        for (const p of poly) {
          const z = height(p);
          if (z < minZ) minZ = z;
        }
      }
    }
  }
  return minZ;
}

// Prepare shared roof planes once per generator build, then filter per room.
export function prepareCeilingCaps(positions) {
  const caps = [];
  for (let i = 0; i < positions.length; i += 9) {
    const tri = [0, 3, 6].map(j => positions.slice(i + j, i + j + 3));
    const [a, b, c] = tri;
    const cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    if (Math.abs(cross) < 1e-8) continue;
    const dx = ((b[2] - a[2]) * (c[1] - a[1]) - (c[2] - a[2]) * (b[1] - a[1])) / cross;
    const dy = ((b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])) / cross;
    caps.push({ tri, sign: Math.sign(cross), minHeight: Math.min(a[2], b[2], c[2]) - .02,
      height: p => a[2] + dx * (p[0] - a[0]) + dy * (p[1] - a[1]) - .02,
      bounds: [Math.min(a[0], b[0], c[0]), Math.min(a[1], b[1], c[1]), Math.max(a[0], b[0], c[0]), Math.max(a[1], b[1], c[1])] });
  }
  return caps;
}

// Vertical plan-foot triangles projected onto their own (run,height) plane.
// Shared by closing-face ownership and roof shell subtraction, without offsets.
export function verticalFaces(positions) {
  const faces = [];
  for (let i = 0; i < positions.length; i += 9) {
    const tri = [0, 3, 6].map(k => positions.slice(i + k, i + k + 3));
    const [a, b, c] = tri, u = b.map((v, k) => v - a[k]), v = c.map((v, k) => v - a[k]);
    const nx = u[1]*v[2]-u[2]*v[1], ny = u[2]*v[0]-u[0]*v[2], nz = u[0]*v[1]-u[1]*v[0];
    const length = Math.hypot(nx, ny);
    if (length < 1e-8 || Math.abs(nz) > length * 1e-8) continue;
    const dx = ny / length, dy = -nx / length, offset = dx*a[1]-dy*a[0];
    const poly = tri.map(p => [dx*p[0]+dy*p[1], p[2]]);
    faces.push({ tri, dx, dy, offset, poly });
  }
  return faces;
}

// A room's complete ceiling step takes priority over coincident roof stitching.
// Keep any shell area outside that step (notably its exterior ends) exactly.
export function withoutCeilingFaces(positions, faces) {
  if (!faces.length) return positions;
  const result = [];
  for (const face of verticalFaces(positions)) {
    const { dx, dy, offset, poly } = face;
    const cutters = [];
    for (const other of faces) {
      if (Math.abs(dx*other.dy-dy*other.dx) > 1e-8
        || Math.abs(dx*other.tri[0][1]-dy*other.tri[0][0]-offset) > 1e-6) continue;
      const cut = other.tri.map(p => [dx*p[0]+dy*p[1], p[2]]);
      let overlap = poly;
      for (let i = 0; i < cut.length && overlap.length; i++)
        overlap = clipHalf(overlap, cut[i], cut[(i + 1) % cut.length], Math.sign(signedArea(cut)));
      if (polyArea(overlap) > DEGEN_AREA) cutters.push(cut);
    }
    if (!cutters.length) { result.push(...face.tri.flat()); continue; }
    for (const part of cutPolygons(poly, cutters)) for (const tri of triangulate2D(part)) {
      if (Math.sign(signedArea(tri)) !== Math.sign(signedArea(poly))) tri.reverse();
      for (const [t, z] of tri) result.push(dx*t-dy*offset, dy*t+dx*offset, z);
    }
  }
  return result;
}

// Flat ceiling over room.polygon minus cuts, limited by support undersides.
// Support order owns domains; roof caps also limit slab-owned parts. Parts
// below floorZ are clipped; requireSupport drops uncovered parts on roofed
// building levels. Unroofed levels and porches retain the flat fallback.
export function flatCeilingPatches(room, supports, flatZ, { cuts = [], fallbackGroup = null, requireSupport = false, roofCaps = [], preparedCaps = null, floorZ = -Infinity, keepEdgeStrips = false } = {}) {
  const patches = new Map();
  if (!(room?.polygon?.length >= 3) || !Number.isFinite(flatZ)) return patches;
  let remaining = initialPieces(room.polygon, cuts);
  if (!remaining.length) return patches;

  const outputFor = group => {
    if (!group) return null;
    if (!patches.has(group)) patches.set(group, []);
    return patches.get(group);
  };

  // Support order owns visibility (a slab above still owns its ceiling), but
  // must not let that ceiling pass through a lower, retained roof. Partition
  // at the actual roof triangles and their height exchanges before emitting.
  const roomBounds = [0, 1].map(axis => Math.min(...room.polygon.map(p => p[axis])))
    .concat([0, 1].map(axis => Math.max(...room.polygon.map(p => p[axis]))));
  const caps = [], edges = [], surfaces = [];
  const boundarySegments = [room.polygon, ...cuts].flatMap(poly => poly.map((a, i) => {
    const b = poly[(i + 1) % poly.length], dx = b[0] - a[0], dy = b[1] - a[1];
    return { a, dx, dy, inverseLength2: 1 / (dx * dx + dy * dy || 1) };
  }));
  const boundaryDistances = new WeakMap();
  const boundaryDistance = p => {
    if (boundaryDistances.has(p)) return boundaryDistances.get(p);
    let distance2 = Infinity;
    for (const { a, dx, dy, inverseLength2 } of boundarySegments) {
      const px = p[0] - a[0], py = p[1] - a[1];
      const t = Math.max(0, Math.min(1, (px * dx + py * dy) * inverseLength2));
      distance2 = Math.min(distance2, (px - t * dx) ** 2 + (py - t * dy) ** 2);
    }
    const distance = Math.sqrt(distance2);
    boundaryDistances.set(p, distance);
    return distance;
  };
  const nearBoundary = (a, b) => [a, b, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]]
    .every(p => boundaryDistance(p) < .05 + 1e-7);
  const recordSurface = (output, clipped, height) => {
    if (!clipped.length) return;
    // Discard hairline surface strips at walls and holes before they can
    // contribute a floor-to-ceiling step in the wall plane.
    // Edge midpoints too: a strip crossing a narrow room touches walls only
    // at its ends and must stay.
    // Shaft edges are exposed: their strips also supply the closing faces.
    if (!keepEdgeStrips && clipped.some(p => height(p) < flatZ - .02) && clipped.every((p, i) => {
      const q = clipped[(i + 1) % clipped.length];
      return boundaryDistance(p) < .05 && boundaryDistance([(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]) < .05;
    }) && clipped.some((a, i) => {
      const b = clipped[(i + 1) % clipped.length], dx = b[0] - a[0], dy = b[1] - a[1], len = Math.hypot(dx, dy);
      return len > 1e-8 && Math.max(...clipped.map(p => Math.abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / len)) < .05;
    })) return;
    emitPoly(output, clipped, height);
    const bounds = [Infinity, Infinity, -Infinity, -Infinity];
    for (const p of clipped) for (let axis = 0; axis < 2; axis++) {
      bounds[axis] = Math.min(bounds[axis], p[axis]);
      bounds[axis + 2] = Math.max(bounds[axis + 2], p[axis]);
    }
    surfaces.push({ poly: clipped, height, output, sign: Math.sign(signedArea(clipped)), bounds });
    // Keep polygon boundaries (not triangulation diagonals). Opposite sides
    // of a shared interval can meet at different heights, including T joins.
    const winding = Math.sign(signedArea(clipped));
    for (let i = 0; i < clipped.length; i++) {
      const a = clipped[i], b = clipped[(i + 1) % clipped.length];
      const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
      // A long boundary edge can cross an interior opening in a concave room.
      // Filter the paired overlap below, where that opening is its own interval.
      if (length < 1e-6) continue;
      const forward = (b[0] - a[0]) / length > 1e-5
        || (Math.abs(b[0] - a[0]) / length <= 1e-5 && b[1] > a[1]) ? 1 : -1;
      const dx = forward * (b[0] - a[0]) / length, dy = forward * (b[1] - a[1]) / length;
      const offset = dx * a[1] - dy * a[0];
      const ta = dx * a[0] + dy * a[1], tb = dx * b[0] + dy * b[1];
      edges.push({ output, height, dx, dy, offset, a, side: winding * forward, lo: Math.min(ta, tb), hi: Math.max(ta, tb) });
    }
  };
  let contactSupports = null;
  const emitSurface = (output, poly, height) => {
    const clipped = Number.isFinite(floorZ) ? clipLinear(poly, p => height(p) - floorZ, true) : poly;
    recordSurface(output, clipped, height);
    if (!Number.isFinite(floorZ) || !poly.some(p => height(p) < floorZ - HEIGHT_EPS)) return;
    // Eligibility uses the physical roof underside; the ceiling sits .02 ft
    // below it. Where that clearance reaches a floor, return it to the floor
    // instead of deleting the strip between the two contact lines. Only an
    // overhead support can carry this return: an exposed cape eave keeps its
    // floor-clipped silhouette. Bound the inset in plan as well as height so
    // low pitches still pair with the upper ceiling's physical contact line.
    let contact = clipLinear(poly, p => height(p) - floorZ, false);
    const slope = Math.hypot(height([1, 0]) - height([0, 0]), height([0, 1]) - height([0, 0]));
    const contactInset = Math.min(HEIGHT_EPS / 4, slope * 2e-6);
    contact = clipLinear(contact, p => height(p) + .02 - floorZ - contactInset, true);
    if (!contact.length) return;
    if (!contactSupports) {
      contactSupports = [];
      for (const { positions } of supports) for (let i = 0; i < positions.length; i += 9) {
        // Cull raw triangles before allocating planes or clipping eligibility.
        if (Math.max(positions[i], positions[i + 3], positions[i + 6]) < roomBounds[0] - BOUNDS_EPS
          || Math.min(positions[i], positions[i + 3], positions[i + 6]) > roomBounds[2] + BOUNDS_EPS
          || Math.max(positions[i + 1], positions[i + 4], positions[i + 7]) < roomBounds[1] - BOUNDS_EPS
          || Math.min(positions[i + 1], positions[i + 4], positions[i + 7]) > roomBounds[3] + BOUNDS_EPS) continue;
        for (const support of prepareCeilingCaps(positions.slice(i, i + 9))) {
          const eligible = clipLinear(support.tri, p => support.height(p) - floorZ - HEIGHT_EPS, true);
          if (!eligible.length) continue;
          const bounds = [0, 1].map(axis => Math.min(...eligible.map(p => p[axis])))
            .concat([0, 1].map(axis => Math.max(...eligible.map(p => p[axis]))));
          contactSupports.push({ ...support, tri: eligible, bounds });
        }
      }
    }
    const contactBounds = [0, 1].map(axis => Math.min(...contact.map(p => p[axis])))
      .concat([0, 1].map(axis => Math.max(...contact.map(p => p[axis]))));
    let remaining = [contact];
    for (const support of contactSupports) {
      if ([0, 1].some(axis => support.bounds[axis] > contactBounds[axis + 2] + BOUNDS_EPS
        || support.bounds[axis + 2] < contactBounds[axis] - BOUNDS_EPS)) continue;
      const eligible = support.tri;
      const next = [];
      for (const part of remaining) {
        let inside = part;
        const outside = [];
        for (let j = 0; j < eligible.length && inside.length; j++) {
          const a = eligible[j], b = eligible[(j + 1) % eligible.length];
          const out = clipHalf(inside, a, b, -support.sign);
          if (out.length && polyArea(out) > DEGEN_AREA) outside.push(out);
          inside = clipHalf(inside, a, b, support.sign);
        }
        if (!inside.length || polyArea(inside) <= DEGEN_AREA) next.push(part);
        else {
          next.push(...outside);
          recordSurface(output, inside, () => floorZ);
        }
      }
      remaining = next;
      if (!remaining.length) break;
    }
  };
  for (const cap of preparedCaps || prepareCeilingCaps(roofCaps)) {
    const { tri, height, bounds, minHeight } = cap;
    // Filter once per room, before partitioning each support patch.
    if (flatZ <= minHeight + HEIGHT_EPS || [0, 1].some(axis => bounds[axis] > roomBounds[axis + 2] + BOUNDS_EPS
      || bounds[axis + 2] < roomBounds[axis] - BOUNDS_EPS)) continue;
    const eligible = Number.isFinite(floorZ) ? clipLinear(tri, p => height(p) + .02 - floorZ, true) : tri;
    if (!eligible.length) continue;
    caps.push({ ...cap, tri: eligible });
  }
  const emit = (output, poly, height) => {
    let parts = [{ poly, height }];
    for (const cap of caps) {
      const next = [];
      for (const part of parts) {
        if (part.poly.every(p => part.height(p) <= cap.height(p) + HEIGHT_EPS)
            || [0, 1].some(axis => part.poly.every(p => p[axis] < cap.bounds[axis] - BOUNDS_EPS)
              || part.poly.every(p => p[axis] > cap.bounds[axis + 2] + BOUNDS_EPS))) {
          next.push(part); continue;
        }
        let inside = part.poly;
        const outside = [];
        for (let j = 0; j < cap.tri.length && inside.length; j++) {
          const a = cap.tri[j], b = cap.tri[(j + 1) % cap.tri.length];
          const out = clipHalf(inside, a, b, -cap.sign);
          if (out.length && polyArea(out) > DEGEN_AREA) outside.push(out);
          inside = clipHalf(inside, a, b, cap.sign);
        }
        if (!inside.length || polyArea(inside) <= DEGEN_AREA) { next.push(part); continue; }
        next.push(...outside.map(poly => ({ poly, height: part.height })));
        const difference = p => part.height(p) - cap.height(p);
        if (inside.every(p => difference(p) <= HEIGHT_EPS)) next.push({ poly: inside, height: part.height });
        else if (inside.every(p => difference(p) >= -HEIGHT_EPS)) next.push({ poly: inside, height: cap.height });
        else {
          const lower = clipLinear(inside, difference, false), upper = clipLinear(inside, difference, true);
          if (lower.length) next.push({ poly: lower, height: part.height });
          if (upper.length) next.push({ poly: upper, height: cap.height });
        }
      }
      parts = next;
    }
    for (const part of parts) emitClipped(output, part.poly, part.height, flatZ, emitSurface);
  };

  for (const { group, positions, offset = 0.02 } of supports) {
    if (!remaining.length) break;
    const output = outputFor(group);
    for (let i = 0; i < positions.length && remaining.length; i += 9) {
      if (Math.max(positions[i], positions[i + 3], positions[i + 6]) < roomBounds[0] - BOUNDS_EPS
        || Math.min(positions[i], positions[i + 3], positions[i + 6]) > roomBounds[2] + BOUNDS_EPS
        || Math.max(positions[i + 1], positions[i + 4], positions[i + 7]) < roomBounds[1] - BOUNDS_EPS
        || Math.min(positions[i + 1], positions[i + 4], positions[i + 7]) > roomBounds[3] + BOUNDS_EPS) continue;
      const tri = [0, 3, 6].map(j => positions.slice(i + j, i + j + 3));
      const [a, b, c] = tri;
      const cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
      if (Math.abs(cross) < 1e-8) continue;
      const sign = Math.sign(cross);
      const height = p => {
        const u = ((p[0] - a[0]) * (c[1] - a[1]) - (p[1] - a[1]) * (c[0] - a[0])) / cross;
        const v = ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / cross;
        return a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2]) - offset;
      };
      const eligible = Number.isFinite(floorZ) ? clipLinear(tri, p => height(p) + offset - floorZ, true) : tri;
      if (!eligible.length) continue;
      const nextRemaining = [];
      for (const part of remaining) {
        let inside = part;
        const outsides = [];
        for (let j = 0; j < eligible.length && inside.length; j++) {
          const p0 = eligible[j], p1 = eligible[(j + 1) % eligible.length];
          const out = clipHalf(inside, p0, p1, -sign);
          if (out.length && polyArea(out) > DEGEN_AREA) outsides.push(out);
          inside = clipHalf(inside, p0, p1, sign);
        }
        if (!inside.length || polyArea(inside) <= DEGEN_AREA) {
          nextRemaining.push(part);
          continue;
        }
        nextRemaining.push(...outsides);
        if (output) emit(output, inside, height);
      }
      remaining = nextRemaining;
    }
  }

  const fallback = fallbackGroup || supports.at(-1)?.group || null;
  if (remaining.length && fallback && !requireSupport) {
    const output = outputFor(fallback);
    for (const part of remaining) emit(output, part, () => flatZ);
  }
  // Close only real discontinuities. The faces use the upper patch's existing
  // output/domain, so batching, finish, draws and samplers are unchanged.
  const closed = [];
  for (let i = 0; i < edges.length; i++) for (let j = i + 1; j < edges.length; j++) {
    const a = edges[i], b = edges[j];
    if (a.side === b.side || Math.abs(a.dx * b.dy - a.dy * b.dx) > 1e-5
      || Math.abs(a.dx * b.a[1] - a.dy * b.a[0] - a.offset) > 1e-5) continue;
    const lo = Math.max(a.lo, b.lo), hi = Math.min(a.hi, b.hi);
    if (hi - lo < 1e-6) continue;
    const point = t => [a.dx * t - a.dy * a.offset, a.dy * t + a.dx * a.offset];
    const p = point(lo), q = point(hi), dp = a.height(p) - b.height(p), dq = a.height(q) - b.height(q);
    if (Math.max(Math.abs(dp), Math.abs(dq)) <= .02) continue;
    if (!keepEdgeStrips && nearBoundary(p, q)) continue;
    const cuts = dp * dq < 0 ? [lo, lo + (hi - lo) * dp / (dp - dq), hi] : [lo, hi];
    for (let k = 0; k + 1 < cuts.length; k++) {
      const p = point(cuts[k]), q = point(cuts[k + 1]);
      const center = point((cuts[k] + cuts[k + 1]) / 2);
      // At coincident/T edges several incident polygons may be present.
      // Use the visible (lowest) surface on each side, rather than pairing
      // a hidden polygon into a second or oppositely facing closing face.
      const neighbour = side => {
        const sample = [center[0] - side * a.dy * 1e-5, center[1] + side * a.dx * 1e-5];
        let lowest = null, height = Infinity;
        for (const s of surfaces) {
          if (sample[0] < s.bounds[0] - 1e-8 || sample[1] < s.bounds[1] - 1e-8
            || sample[0] > s.bounds[2] + 1e-8 || sample[1] > s.bounds[3] + 1e-8) continue;
          if (!s.poly.every((p, i) => {
            const q = s.poly[(i + 1) % s.poly.length];
            return s.sign * ((q[0] - p[0]) * (sample[1] - p[1]) - (q[1] - p[1]) * (sample[0] - p[0])) >= -1e-10;
          })) continue;
          const z = s.height(center);
          if (z < height) { lowest = s; height = z; }
        }
        // A hairline incident polygon or a clipping gap can miss the offset
        // sample. Its paired edge still supplies the correct surface limit.
        return lowest || (a.side === side ? a : b);
      };
      const left = neighbour(1), right = neighbour(-1);
      if (Math.abs(left.height(center) - right.height(center)) < .00001) continue;
      const low = { ...(left.height(center) < right.height(center) ? left : right), side: left.height(center) < right.height(center) ? 1 : -1 };
      const high = low.side === 1 ? right : left;
      const face = [[cuts[k], low.height(p)], [cuts[k + 1], low.height(q)],
        [cuts[k + 1], high.height(q)], [cuts[k], high.height(p)]];
      // Subtract already closed areas in (distance along edge, height), so
      // overlapping T joins close each interval exactly once.
      let line = closed.find(c => Math.abs(c.dx * a.dy - c.dy * a.dx) < 1e-5
        && Math.abs(c.dx * a.a[1] - c.dy * a.a[0] - c.offset) < 1e-4);
      if (!line) { line = { dx: a.dx, dy: a.dy, offset: a.offset, faces: [] }; closed.push(line); }
      const canonical = face.map(([t, z]) => { const p = point(t); return [line.dx * p[0] + line.dy * p[1], z]; });
      const bounds = [Math.min(...canonical.map(p => p[0])), Math.min(...canonical.map(p => p[1])),
        Math.max(...canonical.map(p => p[0])), Math.max(...canonical.map(p => p[1]))];
      const overlaps = line.faces.filter(f => bounds[0] < f.bounds[2] && bounds[2] > f.bounds[0]
        && bounds[1] < f.bounds[3] && bounds[3] > f.bounds[1]);
      const parts = overlaps.length ? cutPolygons(canonical, overlaps.map(f => f.poly)) : [canonical];
      for (const part of parts) for (const tri of triangulate2D(part)) {
        const twiceArea = Math.abs(signedArea(tri)) * 2;
        if (twiceArea < 1e-5 * Math.max(...tri.map((p, i) => Math.hypot(p[0] - tri[(i + 1) % 3][0], p[1] - tri[(i + 1) % 3][1])))) continue;
        // CCW in (run,z) faces the right side of the canonical plan edge.
        if (Math.sign(signedArea(tri)) !== low.side) tri.reverse();
        emitTriangle(high.output, ...tri.map(([t, z]) => [line.dx * t - line.dy * line.offset, line.dy * t + line.dx * line.offset, z]));
      }
      line.faces.push({ poly: canonical, bounds });
    }
  }
  for (const [group, output] of [...patches]) if (!output.length) patches.delete(group);
  return patches;
}

// Clip the room to the actual downward faces of its supporting slabs/roof.
// Nearer slabs claim their footprint first; stair holes and partial storeys
// leave the remainder for the roof. Each patch stays in its support's domain.
export function ceilingPatches(room, supports) {
  const covered = [], patches = new Map();
  for (const { group, positions } of supports) {
    const output = patches.get(group) || [];
    for (let i = 0; i < positions.length; i += 9) {
      const tri = [0, 3, 6].map(j => positions.slice(i + j, i + j + 3));
      const [a, b, c] = tri;
      const cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
      if (Math.abs(cross) < 1e-8) continue;
      const height = p => {
        const u = ((p[0] - a[0]) * (c[1] - a[1]) - (p[1] - a[1]) * (c[0] - a[0])) / cross;
        const v = ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / cross;
        return a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2]) - .02;
      };
      for (let poly of cutPolygons(room.polygon, covered)) {
        for (let j = 0; j < 3 && poly.length; j++) poly = clipHalf(poly, tri[j], tri[(j + 1) % 3], Math.sign(cross));
        if (!poly.length) continue;
        covered.push(poly);
        if (THREE.ShapeUtils.isClockWise(poly.map(p => new THREE.Vector2(...p)))) poly.reverse();
        for (let j = 1; j + 1 < poly.length; j++)
          for (const p of [poly[0], poly[j + 1], poly[j]]) output.push(p[0], p[1], height(p));
      }
    }
    if (output.length) patches.set(group, output);
  }
  return patches;
}
