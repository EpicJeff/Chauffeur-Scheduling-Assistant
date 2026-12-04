import * as THREE from 'three';
import { clipHalf, cutPolygons } from './pool_features.js';

export { flatCeilingOn, vaultedCeilingSlot } from './ceiling_slots.js';

const SLIVER_AREA = 1e-3;
const DEGEN_AREA = 1e-9;
const HEIGHT_EPS = 1e-5;
const ROOF_EDGE_EPS = 1e-4; // Feet: close Float32 seams without bending a whole ceiling triangle.

function signedArea(poly) {
  let sum = 0;
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length];
    sum += a[0] * b[1] - a[1] * b[0];
  }
  return sum * 0.5;
}

const polyArea = poly => Math.abs(signedArea(poly));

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
    const next = [];
    for (let i = 0; i < pts.length; i++) {
      const a = pts[(i + pts.length - 1) % pts.length], b = pts[i], c = pts[(i + 1) % pts.length];
      const len = Math.hypot(c[0] - a[0], c[1] - a[1]);
      const cross = Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
      if (len < 1e-8 || cross / len < 1e-8) { changed = true; continue; }
      next.push(b);
    }
    pts = next;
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
    for (const p of [a, b, c]) output.push(p[0], p[1], heightFn(p));
  }
}

function emitClipped(output, poly, height, flatZ) {
  let minD = Infinity, maxD = -Infinity;
  for (const p of poly) {
    const d = height(p) - flatZ;
    if (d < minD) minD = d;
    if (d > maxD) maxD = d;
  }
  if (minD >= -HEIGHT_EPS) { emitPoly(output, poly, () => flatZ); return; }
  if (maxD <= HEIGHT_EPS) { emitPoly(output, poly, p => Math.min(flatZ, height(p))); return; }
  const below = clipLinear(poly, p => height(p) - flatZ, false);
  const above = clipLinear(poly, p => height(p) - flatZ, true);
  if (!below.length) { emitPoly(output, poly, () => flatZ); return; }
  if (!above.length || polyArea(above) < SLIVER_AREA) { emitPoly(output, poly, p => Math.min(flatZ, height(p))); return; }
  emitPoly(output, below, p => Math.min(flatZ, height(p)));
  emitPoly(output, above, () => flatZ);
}

function initialPieces(outline, cuts = []) {
  const parts = !cuts.length && outline.length <= 4 && isConvex(outline)
    ? [outline] : cutPolygons(outline, cuts);
  return parts.filter(p => polyArea(p) > DEGEN_AREA);
}

// Lowest support underside height (minus support.offset, default 0.02 ft) over
// a polygon, used to seat porch flat ceilings at the lowest overhead underside.
export function lowestSupportHeight(polygon, supports, cuts = []) {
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
          for (const p of contact) minZ = Math.min(minZ, height(p));
          continue;
        }
        for (const p of poly) {
          const z = height(p);
          if (z < minZ) minZ = z;
        }
      }
    }
  }
  return minZ;
}

// Flat ceiling at flatZ over room.polygon minus cuts (stair holes / exclusions).
// Wherever a support underside (already -0.02) dips below flatZ, the ceiling
// follows that support instead; everywhere else it is flat at flatZ. Each part
// stays in the domain group of the support above it (or fallbackGroup).
// requireSupport drops uncovered parts; roofCaps also limits slab-owned parts.
export function flatCeilingPatches(room, supports, flatZ, { cuts = [], fallbackGroup = null, requireSupport = false, roofCaps = [] } = {}) {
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
  const caps = [];
  for (let i = 0; i < roofCaps.length; i += 9) {
    const tri = [0, 3, 6].map(j => roofCaps.slice(i + j, i + j + 3));
    const [a, b, c] = tri;
    const cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    if (Math.abs(cross) < 1e-8) continue;
    const dx = ((b[2] - a[2]) * (c[1] - a[1]) - (c[2] - a[2]) * (b[1] - a[1])) / cross;
    const dy = ((b[0] - a[0]) * (c[2] - a[2]) - (c[0] - a[0]) * (b[2] - a[2])) / cross;
    caps.push({ tri, sign: Math.sign(cross), minHeight: Math.min(a[2], b[2], c[2]) - .02,
      height: p => a[2] + dx * (p[0] - a[0]) + dy * (p[1] - a[1]) - .02,
      bounds: [Math.min(a[0], b[0], c[0]), Math.min(a[1], b[1], c[1]), Math.max(a[0], b[0], c[0]), Math.max(a[1], b[1], c[1])] });
  }
  const emit = (output, poly, height) => {
    let parts = [{ poly, height }];
    for (const cap of caps) {
      if (flatZ <= cap.minHeight + HEIGHT_EPS) continue;
      const next = [];
      for (const part of parts) {
        if (part.poly.every(p => part.height(p) <= cap.height(p) + HEIGHT_EPS)
            || [0, 1].some(axis => part.poly.every(p => p[axis] < cap.bounds[axis] - ROOF_EDGE_EPS)
              || part.poly.every(p => p[axis] > cap.bounds[axis + 2] + ROOF_EDGE_EPS))) {
          next.push(part); continue;
        }
        let inside = part.poly;
        const outside = [];
        for (let j = 0; j < 3 && inside.length; j++) {
          const p = cap.tri[j], q = cap.tri[(j + 1) % 3];
          const dx = q[0] - p[0], dy = q[1] - p[1], length = Math.hypot(dx, dy);
          const shift = [cap.sign * dy / length * ROOF_EDGE_EPS, -cap.sign * dx / length * ROOF_EDGE_EPS];
          const a = p.map((v, k) => v + (shift[k] || 0)), b = q.map((v, k) => v + (shift[k] || 0));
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
    const start = output.length;
    for (const part of parts) emitClipped(output, part.poly, part.height, flatZ);
    // Adjacent roof footprints can have different underside heights at their
    // shared edge. Close that edge at the lower limit too; Float32 roof cuts
    // and room coordinates can otherwise leave a vertex on the wrong side.
    for (let i = start; i < output.length; i += 3) {
      const p = output.slice(i, i + 2).map(Math.fround);
      for (const cap of caps) {
        if ([0, 1].some(axis => p[axis] < cap.bounds[axis] - 1e-6 || p[axis] > cap.bounds[axis + 2] + 1e-6)) continue;
        if (cap.tri.every((a, j) => {
          const b = cap.tri[(j + 1) % 3];
          return cap.sign * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) >= -1e-6;
        })) output[i + 2] = Math.min(output[i + 2], cap.height(p));
      }
    }
  };

  for (const { group, positions, offset = 0.02 } of supports) {
    if (!remaining.length) break;
    const output = outputFor(group);
    for (let i = 0; i < positions.length && remaining.length; i += 9) {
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
      const nextRemaining = [];
      for (const part of remaining) {
        let inside = part;
        const outsides = [];
        for (let j = 0; j < 3 && inside.length; j++) {
          const p0 = tri[j], p1 = tri[(j + 1) % 3];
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
