import { PAVER_DEFAULTS } from './paver_defaults.js';

// Lot feet throughout. Derived geometry is never written back over the centre line.
const add = (a, b) => a.map((v, i) => v + b[i]);
const sub = (a, b) => a.map((v, i) => v - b[i]);
const mul = (a, s) => a.map(v => v * s);
const length = a => Math.hypot(...a);
const unit = a => mul(a, 1 / (length(a) || 1));
const cross = (a, b) => a[0] * b[1] - a[1] * b[0];
const normal = a => [-a[1], a[0]];
export const pathPresets = {
  sidewalk: { width: 4, material: 'patio_concrete', corner: 'mitred', smooth: false, edging: 'none' },
  paver: { width: 3, material: 'paving', corner: 'rounded', smooth: false, edging: 'none', pavers: { ...PAVER_DEFAULTS } },
  driveway: { width: 10, material: 'patio_concrete', corner: 'mitred', smooth: false, edging: 'none' },
};

function centrelineData(path) {
  const ps = (path.points || []).filter((p, i, all) => !i || length(sub(p, all[i - 1])) > 1e-8);
  if (ps.length < 2) return { points: ps, knots: ps.map((_, i) => i) };
  if (path.smooth) {
    const dense = [ps[0]], knots = new Set();
    for (let i = 0; i < ps.length - 1; i++) {
      const a = ps[Math.max(0, i - 1)], b = ps[i], c = ps[i + 1], d = ps[Math.min(ps.length - 1, i + 2)];
      const n = Math.max(8, Math.ceil((length(sub(b, a)) + length(sub(c, b)) + length(sub(d, c))) * 4));
      for (let j = 1; j <= n; j++) {
        const t = j / n;
        dense.push(j === n ? c : b.map((v, k) => .5 * (2 * v + (-a[k] + c[k]) * t + (2 * a[k] - 5 * v + 4 * c[k] - d[k]) * t * t + (-a[k] + 3 * v - 3 * c[k] + d[k]) * t * t * t)));
      }
      knots.add(dense.length - 1);
    }
    // Walk the dense curve at one-foot distances, preserving the final point.
    const out = [dense[0]], sampleKnots = [0]; let remaining = 1, previous = dense[0];
    for (let i = 1; i < dense.length; i++) {
      const target = dense[i];
      let gap = length(sub(target, previous));
      while (gap >= remaining) { previous = add(previous, mul(unit(sub(target, previous)), remaining)); out.push(previous); gap = length(sub(target, previous)); remaining = 1; }
      remaining -= gap; previous = target;
      if (knots.has(i)) { if (length(sub(out.at(-1), target)) > 1e-8) out.push(target); sampleKnots.push(out.length - 1); remaining = 1; }
    }
    if (length(sub(out.at(-1), ps.at(-1))) > 1e-8) out.push(ps.at(-1));
    return { points: out, knots: sampleKnots };
  }
  if (path.corner !== 'rounded' || ps.length < 3) return { points: ps, knots: ps.map((_, i) => i) };
  const out = [ps[0]], sampleKnots = [0];
  for (let i = 1; i < ps.length - 1; i++) {
    const p = ps[i], incoming = unit(sub(p, ps[i - 1])), outgoing = unit(sub(ps[i + 1], p));
    const turn = Math.atan2(cross(incoming, outgoing), incoming[0] * outgoing[0] + incoming[1] * outgoing[1]);
    if (Math.abs(turn) < 1e-5 || Math.abs(turn) > Math.PI - .01) { out.push(p); sampleKnots.push(out.length - 1); continue; }
    const tangent = Math.tan(Math.abs(turn) / 2), radius = path.radius ?? path.width ?? 3;
    const cut = Math.min(radius * tangent, length(sub(p, ps[i - 1])) * .49, length(sub(ps[i + 1], p)) * .49);
    const r = cut / tangent, start = sub(p, mul(incoming, cut)), centre = add(start, mul(normal(incoming), Math.sign(turn) * r));
    const angle = Math.atan2(start[1] - centre[1], start[0] - centre[0]), n = Math.max(2, Math.ceil(Math.abs(turn) * r / .5));
    sampleKnots.push(out.length + Math.floor(n / 2));
    for (let j = 0; j <= n; j++) out.push(add(centre, [Math.cos(angle + turn * j / n) * r, Math.sin(angle + turn * j / n) * r]));
  }
  out.push(ps.at(-1)); sampleKnots.push(out.length - 1); return { points: out, knots: sampleKnots };
}

export function pathCentreline(path) { return centrelineData(path).points; }

function stationedLine(path) {
  const { points, knots } = centrelineData(path), distances = [0];
  for (let i = 1; i < points.length; i++) distances.push(distances[i - 1] + length(sub(points[i], points[i - 1])));
  let index = -1;
  const stations = (path.points || []).map((p, i, all) => {
    if (!i || length(sub(p, all[i - 1])) > 1e-8) index++;
    return distances[knots[index]] ?? 0;
  });
  return { points, distances, stations };
}

export function pathHasWidths(path) {
  return Array.isArray(path.widths) && path.widths.some(w => w != null && w !== (path.width ?? 3));
}

function widthFunction(path, stations) {
  const base = path.width ?? 3;
  return s => {
    if (!stations.length || !Array.isArray(path.widths)) return base;
    const width = i => path.widths[i] ?? base;
    if (s <= stations[0]) return width(0);
    if (s >= stations.at(-1)) return width(stations.length - 1);
    let low = 0, high = stations.length - 2;
    while (low < high) { const mid = (low + high) >> 1; if (stations[mid + 1] < s) low = mid + 1; else high = mid; }
    const span = stations[low + 1] - stations[low];
    let t = span > 0 ? (s - stations[low]) / span : 0;
    if (path.width_blend !== 'straight') t = t * t * (3 - 2 * t);
    return width(low) + (width(low + 1) - width(low)) * t;
  };
}

export function pathWidthAt(path) {
  const { stations } = stationedLine(path);
  return { stations, widthAt: widthFunction(path, stations) };
}

export function pathSamples(path) {
  const { points, distances, stations } = stationedLine(path), widthAt = widthFunction(path, stations);
  const samples = [];
  points.forEach((at, i) => {
    if (i && path.width_blend !== 'straight' && widthAt(distances[i - 1]) !== widthAt(distances[i])) {
      const start = points[i - 1], s = distances[i - 1], span = distances[i] - s;
      // Half-foot spacing includes quarter stations on an ordinary flare;
      // cap width-only additions without changing any centreline coordinates.
      const count = Math.min(65, Math.ceil(span / .5));
      for (let j = 1; j < count; j++) {
        const t = j / count, station = s + span * t;
        samples.push({ at: add(start, mul(sub(at, start), t)), s: station, half: widthAt(station) / 2 });
      }
    }
    samples.push({ at, s: distances[i], half: widthAt(distances[i]) / 2 });
  });
  return samples;
}

export function pathWidthsAfterEdit(path, nextPoints, { index, insert, remove } = {}) {
  if (!Array.isArray(path.widths)) return undefined;
  const widths = [...path.widths];
  if (remove) widths.splice(index, 1);
  else if (insert) {
    const samples = pathSamples(path), p = nextPoints[index];
    let closest = Infinity, station = 0;
    for (let i = 1; i < samples.length; i++) {
      const a = samples[i - 1], b = samples[i], d = sub(b.at, a.at), size = length(d) ** 2;
      const t = size ? Math.max(0, Math.min(1, sub(p, a.at).reduce((n, v, k) => n + v * d[k], 0) / size)) : 0;
      const distance = length(sub(p, add(a.at, mul(d, t))));
      if (distance < closest) { closest = distance; station = a.s + t * (b.s - a.s); }
    }
    widths.splice(index, 0, pathWidthAt(path).widthAt(station));
  }
  return widths;
}

export function pathBoundaries(path, extra = 0) {
  const samples = pathSamples(path), ps = samples.map(p => p.at);
  if (ps.length < 2) return { left: [], right: [] };
  const side = sign => ps.flatMap((p, i) => {
    const half = samples[i].half + extra;
    const a = unit(sub(p, ps[Math.max(0, i - 1)])), b = unit(sub(ps[Math.min(ps.length - 1, i + 1)], p));
    if (!i || i === ps.length - 1) return [add(p, mul(normal(!i ? b : a), half * sign))];
    const na = mul(normal(a), half * sign), nb = mul(normal(b), half * sign), den = cross(a, b);
    if (Math.abs(den) < 1e-8) return a[0] * b[0] + a[1] * b[1] > 0 ? [add(p, nb)] : [add(p, na), add(p, nb)];
    const m = add(na, mul(a, cross(sub(nb, na), b) / den));
    // Bevel a sharp reversal instead of allowing an unbounded mitre spike.
    return length(m) <= half * 2 ? [add(p, m)] : [add(p, na), add(p, nb)];
  });
  return { left: side(1), right: side(-1) };
}
export function pathOutline(path) { const { left, right } = pathBoundaries(path); return [...left, ...right.reverse()]; }

export function simpleOutline(poly) {
  const on = (p, a, b) => Math.abs(cross(sub(b, a), sub(p, a))) < 1e-8
    && p.every((v, i) => v >= Math.min(a[i], b[i]) - 1e-8 && v <= Math.max(a[i], b[i]) + 1e-8);
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length];
    if (length(sub(b, a)) < 1e-8) return false;
    for (let j = i + 2; j < poly.length; j++) {
      if (i === 0 && j === poly.length - 1) continue;
      const c = poly[j], d = poly[(j + 1) % poly.length];
      const side = (p, q, r) => cross(sub(q, p), sub(r, p));
      if (side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0
        || on(c, a, b) || on(d, a, b) || on(a, c, d) || on(b, c, d)) return false;
    }
  }
  return true;
}

// Ordinary paths are one continuous receiver without interior walls or
// coplanar faces at bends. At crossings/hairpins use swept pieces so the
// user's overlap stays filled rather than cancelling under even/odd fill.
export function pathSurfacePolygons(path) {
  const outline = pathOutline(path);
  if (outline.length >= 4 && simpleOutline(outline)) return [outline];
  const samples = pathSamples(path), ps = samples.map(p => p.at), parts = [];
  const normals = ps.slice(1).map((p, i) => normal(unit(sub(p, ps[i]))));
  const offsets = normals.map((n, i) => mul(n, samples[i].half));
  normals.forEach((n, i) => {
    const start = offsets[i], end = samples[i].half === samples[i + 1].half ? start : mul(n, samples[i + 1].half);
    parts.push([add(ps[i], start), sub(ps[i], start), sub(ps[i + 1], end), add(ps[i + 1], end)]);
    if (i) {
      const half = samples[i].half, p = ps[i];
      const a = samples[i - 1].half === half ? offsets[i - 1] : mul(normals[i - 1], half), b = offsets[i];
      const turn = cross(sub(ps[i], ps[i - 1]), sub(ps[i + 1], ps[i]));
      const sign = turn >= 0 ? -1 : 1, na = mul(a, sign), nb = mul(b, sign);
      const dot = (a[0] * b[0] + a[1] * b[1]) / (half * half), factor = 1 / Math.max(1e-8, 1 + dot), m = mul(add(na, nb), factor);
      if (Math.abs(turn) > 1e-9) parts.push(length(m) <= half * 2 ? [p, add(p, na), add(p, m), add(p, nb)] : [p, add(p, na), add(p, nb)]);
    }
  });
  return parts;
}
