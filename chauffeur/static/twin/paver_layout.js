import { pathCentreline, pathWidthAt, pathSamples, pathHasWidths } from './path_shapes.js';
import { PAVER_DEFAULTS } from './paver_defaults.js';
export { PAVER_DEFAULTS } from './paver_defaults.js';

// Pure lot-foot geometry; nothing derived here is written over the authored path.
export const MAX_PAVERS = 5000;
const EPS = 1e-8;
const add = (a, b) => a.map((v, i) => v + b[i]);
const sub = (a, b) => a.map((v, i) => v - b[i]);
const mul = (a, n) => a.map(v => v * n);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1];
const cross = (a, b) => a[0] * b[1] - a[1] * b[0];
const turn = (p, a) => [p[0] * Math.cos(a) - p[1] * Math.sin(a), p[0] * Math.sin(a) + p[1] * Math.cos(a)];
const area = p => Math.abs(p.reduce((sum, a, i) => sum + cross(a, p[(i + 1) % p.length]), 0)) / 2;
const rectangle = (x, y) => [[-x / 2, -y / 2], [x / 2, -y / 2], [x / 2, y / 2], [-x / 2, y / 2]];

export function paverSettings(path) { return path.pavers == null ? null : { ...PAVER_DEFAULTS, ...path.pavers }; }
export function paverEstimate(path) {
  const p = paverSettings(path);
  if (!p) return 0;
  const ps = pathCentreline(path), length = ps.slice(1).reduce((sum, v, i) => sum + Math.hypot(...sub(v, ps[i])), 0);
  let mean = path.width ?? 3;
  if (pathHasWidths(path) && length) {
    const { stations, widthAt } = pathWidthAt(path);
    // Smoothstep and a straight blend both integrate to the endpoint mean.
    mean = stations.slice(1).reduce((sum, s, i) => sum + (s - stations[i]) * (widthAt(s) + widthAt(stations[i])) / 2, 0) / length;
  }
  return Math.ceil(length * (p.layout === 'stepping' ? p.width_in / 12 : mean)
    / (((p.length_in + p.gap_in) / 12) * ((p.width_in + p.gap_in) / 12)));
}

function clip(poly, boundary) {
  for (let i = 0; i < boundary.length && poly.length; i++) {
    const a = boundary[i], edge = sub(boundary[(i + 1) % boundary.length], a), input = poly;
    poly = [];
    input.forEach((q, j) => {
      const p = input[(j + input.length - 1) % input.length], u = cross(edge, sub(p, a)), v = cross(edge, sub(q, a));
      if ((u >= -EPS) !== (v >= -EPS)) poly.push(add(p, mul(sub(q, p), u / (u - v))));
      if (v >= -EPS) poly.push(q);
    });
  }
  return poly.filter((p, i) => Math.hypot(...sub(p, poly[(i + poly.length - 1) % poly.length])) > EPS);
}

function joinConvex(a, b) {
  const same = (p, q) => Math.hypot(...sub(p, q)) < EPS;
  for (let i = 0; i < a.length; i++) for (let j = 0; j < b.length; j++) {
    if (!same(a[i], b[(j + 1) % b.length]) || !same(a[(i + 1) % a.length], b[j])) continue;
    const joined = [...a.map((_, k) => a[(i + 1 + k) % a.length]),
      ...b.slice(2).map((_, k) => b[(j + 2 + k) % b.length])];
    const clean = joined.filter((p, k) => Math.abs(cross(sub(p, joined[(k + joined.length - 1) % joined.length]), sub(joined[(k + 1) % joined.length], p))) > EPS);
    if (clean.length >= 3 && clean.every((p, k) => cross(sub(clean[(k + 1) % clean.length], p), sub(clean[(k + 2) % clean.length], clean[(k + 1) % clean.length])) >= -EPS)) return clean;
  }
  return null;
}

// A symmetric strip is convex while its half-width slopes do not increase.
// Split only at concave edge samples, then reunite clipped pieces wherever
// their union is convex. Interior stones take the uncut fast path below.
function clipStrip(stone, samples, halfAt, length) {
  const low = Math.max(0, Math.min(...stone.map(p => p[0]))), high = Math.min(length, Math.max(...stone.map(p => p[0])));
  if (high - low < EPS) return [];
  const window = [{ s: low, half: halfAt(low) }, ...samples.filter(p => p.s > low + EPS && p.s < high - EPS), { s: high, half: halfAt(high) }];
  const pieces = [];
  const append = run => {
    const boundary = [...run.map(p => [p.s, -p.half]), ...run.slice().reverse().map(p => [p.s, p.half])];
    const part = clip(stone, boundary);
    if (part.length < 3 || area(part) < EPS) return;
    const joined = pieces.length && joinConvex(pieces.at(-1), part);
    if (joined) pieces[pieces.length - 1] = joined; else pieces.push(part);
  };
  let start = 0;
  for (let i = 1; i < window.length - 1; i++) {
    const a = window[i - 1], b = window[i], c = window[i + 1];
    if ((c.half - b.half) / (c.s - b.s) > (b.half - a.half) / (b.s - a.s) + EPS) {
      append(window.slice(start, i + 1)); start = i;
    }
  }
  append(window.slice(start));
  return pieces;
}

function centreline(path) {
  const ps = pathCentreline(path), distances = [0];
  ps.slice(1).forEach((p, i) => distances.push(distances[i] + Math.hypot(...sub(p, ps[i]))));
  const length = distances.at(-1);
  return { length, frame(s) {
    let low = 0, high = ps.length - 2;
    while (low < high) { const mid = (low + high) >> 1; if (distances[mid + 1] < s) low = mid + 1; else high = mid; }
    const d = sub(ps[low + 1], ps[low]), tangent = mul(d, 1 / Math.hypot(...d));
    return { at: add(ps[low], mul(tangent, s - distances[low])), angle: Math.atan2(tangent[1], tangent[0]) };
  } };
}

function spatial(size) {
  const cells = new Map();
  const keys = poly => {
    const xs = poly.map(p => p[0]), ys = poly.map(p => p[1]), result = [];
    for (let x = Math.floor(Math.min(...xs) / size); x <= Math.floor(Math.max(...xs) / size); x++)
      for (let y = Math.floor(Math.min(...ys) / size); y <= Math.floor(Math.max(...ys) / size); y++) result.push(`${x},${y}`);
    return result;
  };
  return { near: poly => [...new Set(keys(poly).flatMap(k => cells.get(k) || []))],
    put(p) { for (const k of keys(p.polygon)) { if (!cells.has(k)) cells.set(k, []); cells.get(k).push(p); } } };
}

// Enumerate a lattice inside the strip, solving the second coordinate per row.
// A rotated, long narrow path must not scan its whole bounding square.
function lattice(origin, u, v, length, half, reach, visit) {
  const bounds = [[-reach, length + reach], [-half - reach, half + reach]], det = cross(u, v);
  const corners = [[bounds[0][0], bounds[1][0]], [bounds[0][1], bounds[1][0]], [bounds[0][1], bounds[1][1]], [bounds[0][0], bounds[1][1]]];
  const is = corners.map(p => cross(sub(p, origin), v) / det);
  for (let i = Math.ceil(Math.min(...is)); i <= Math.floor(Math.max(...is)); i++) {
    const base = add(origin, mul(u, i)); let low = -Infinity, high = Infinity;
    for (let k = 0; k < 2; k++) {
      if (Math.abs(v[k]) < EPS) { if (base[k] < bounds[k][0] || base[k] > bounds[k][1]) high = -Infinity; }
      else { const a = (bounds[k][0] - base[k]) / v[k], b = (bounds[k][1] - base[k]) / v[k]; low = Math.max(low, Math.min(a, b)); high = Math.min(high, Math.max(a, b)); }
    }
    for (let j = Math.ceil(low); j <= Math.floor(high); j++) visit(add(base, mul(v, j)));
  }
}

// Remove every interval inside a stone, including stones on a different bend.
function clearSegments(a, b, nearby) {
  const d = sub(b, a); let spans = [[0, 1]];
  for (const p of nearby) {
    let low = 0, high = 1;
    for (let i = 0; i < p.polygon.length; i++) {
      const start = p.polygon[i], edge = sub(p.polygon[(i + 1) % p.polygon.length], start);
      const c = cross(edge, sub(a, start)) + 1e-6 * Math.hypot(...edge), slope = cross(edge, d);
      if (Math.abs(slope) < EPS) { if (c < 0) high = -1; }
      else if (slope > 0) low = Math.max(low, -c / slope); else high = Math.min(high, -c / slope);
    }
    if (low <= high) spans = spans.flatMap(([x, y]) => high < x || low > y ? [[x, y]] : [[x, Math.min(y, low)], [Math.max(x, high), y]].filter(([s, t]) => t - s > 1e-6));
  }
  return spans.map(([s, t]) => [add(a, mul(d, s)), add(a, mul(d, t))]);
}

function jointLines(pavers, grid, gap) {
  if (!gap) return [];
  const joints = [];
  for (const p of pavers) {
    const expanded = p.polygon.flatMap(v => [add(v, [-gap * 2, -gap * 2]), add(v, [gap * 2, gap * 2])]);
    for (const q of grid.near(expanded)) {
      if (q.index <= p.index) continue;
      p.polygon.forEach((a, i) => {
        const b = p.polygon[(i + 1) % p.polygon.length], edge = sub(b, a), unit = mul(edge, 1 / Math.hypot(...edge)), outward = [unit[1], -unit[0]];
        q.polygon.forEach((c, j) => {
          const d = q.polygon[(j + 1) % q.polygon.length], other = sub(d, c), otherUnit = mul(other, 1 / Math.hypot(...other));
          if (dot(unit, otherUnit) > -.8) return;
          // The averaged edge direction also bisects a fanned joint on a bend.
          const delta = sub(unit, otherUnit), along = mul(delta, 1 / Math.hypot(...delta));
          const low = Math.max(0, Math.min(dot(sub(c, a), along), dot(sub(d, a), along)));
          const high = Math.min(dot(edge, along), Math.max(dot(sub(c, a), along), dot(sub(d, a), along)));
          if (high - low < EPS) return;
          const on = (p, q, t) => add(p, mul(sub(q, p), (t - dot(sub(p, a), along)) / dot(sub(q, p), along)));
          const middle = t => mul(add(on(a, b, t), on(c, d, t)), .5);
          const distance = dot(sub(on(c, d, (low + high) / 2), on(a, b, (low + high) / 2)), outward);
          if (distance < EPS || distance > gap * 2 + EPS) return;
          const start = middle(low), end = middle(high);
          joints.push(...clearSegments(start, end, grid.near([start, end])));
        });
      });
    }
  }
  return joints;
}

export function paverLayout(path) {
  const settings = paverSettings(path), empty = { pavers: [], joints: [], jointWidth: 0 };
  if (!settings) return empty;
  if (paverEstimate(path) > MAX_PAVERS) throw new Error('Use larger pavers or a shorter path.');
  const line = centreline(path);
  if (!line.length) return empty;
  const l = settings.length_in / 12, w = settings.width_in / 12, gap = settings.gap_in / 12, pavers = [];
  const herring = settings.layout === 'herringbone' && Math.abs(l - w) > EPS;
  const angle = settings.rotation * Math.PI / 180 + (settings.layout === 'diagonal' || herring ? Math.PI / 4 : 0);
  const varying = pathHasWidths(path);
  const maxWidth = Math.max(...(path.widths || [path.width ?? 3]).map(w => w ?? path.width ?? 3));
  const stepping = settings.layout === 'stepping', single = stepping || ['grid', 'running_bond'].includes(settings.layout) && maxWidth < w;
  // The explicit one-across exception keeps an oversized whole stone visible.
  const across = Math.abs(l * Math.sin(angle)) + Math.abs(w * Math.cos(angle));
  const half = stepping ? across / 2 : single && settings.edge === 'whole' ? Math.max(maxWidth, across) / 2 : maxWidth / 2;
  const boundary = [[0, -half], [line.length, -half], [line.length, half], [0, half]], grid = spatial(Math.hypot(l, w) + gap);
  const samples = varying && !stepping && !(single && settings.edge === 'whole') ? pathSamples(path) : [];
  const halfAt = s => {
    if (samples.length < 2) return half;
    let low = 0, high = samples.length - 2;
    while (low < high) { const mid = (low + high) >> 1; if (samples[mid + 1].s < s) low = mid + 1; else high = mid; }
    const a = samples[low], b = samples[low + 1];
    const t = Math.max(0, Math.min(1, (s - a.s) / (b.s - a.s)));
    return a.half + (b.half - a.half) * t;
  };
  const fits = stone => {
    if (stone.some(([s, t]) => s < -EPS || s > line.length + EPS || Math.abs(t) > halfAt(s) + EPS)) return false;
    const low = Math.min(...stone.map(p => p[0])), high = Math.max(...stone.map(p => p[0]));
    // Corners can fit on wider flanks while the waist lies below the entire
    // stone. Check its full cross-section at every interior strip sample.
    for (const p of samples) {
      if (p.s <= low || p.s >= high) continue;
      const ts = [];
      stone.forEach((a, i) => {
        const b = stone[(i + 1) % stone.length], ds = b[0] - a[0];
        if (Math.abs(ds) < EPS) {
          if (Math.abs(p.s - a[0]) < EPS) ts.push(a[1], b[1]);
        } else {
          const t = (p.s - a[0]) / ds;
          if (t >= 0 && t <= 1) ts.push(a[1] + t * (b[1] - a[1]));
        }
      });
      if (Math.min(...ts) < -p.half - EPS || Math.max(...ts) > p.half + EPS) return false;
    }
    return true;
  };
  let index = 0;
  const place = (centre, a = angle, length = l, width = w) => {
    const id = index++;
    const local = rectangle(length, width).map(p => add(centre, turn(p, a)));
    let pieces = [local];
    if (settings.edge === 'cut') {
      pieces = samples.length > 1 ? fits(local) ? [local] : clipStrip(local, samples, halfAt, line.length) : [clip(local, boundary)];
    } else if (!fits(local)) return;
    // The minimum belongs to the original stone, not each convex fragment
    // needed to render a concave edge. Keep all its nondegenerate in-path area.
    if (pieces.reduce((sum, piece) => sum + area(piece), 0) < length * width / 10 - EPS) return;
    const frame = line.frame(centre[0]);
    for (const piece of pieces) {
      if (area(piece) < EPS) continue;
      const polygon = piece.map(p => add(frame.at, turn(sub(p, [centre[0], 0]), frame.angle)));
      const size = area(polygon);
      if (grid.near(polygon).some(p => area(clip(polygon, p.polygon)) > .1 * Math.min(size, area(p.polygon)) + EPS)) continue;
      // `size` is the whole stone along `angle` and across it, before any cut.
      const p = { polygon, centre: add(frame.at, turn([0, centre[1]], frame.angle)), angle: frame.angle + a, size: [length, width], index: id };
      pavers.push(p); grid.put(p);
      if (pavers.length > MAX_PAVERS) throw new Error('Use larger pavers or a shorter path.');
    }
  };
  if (single) {
    for (let s = l / 2; s <= line.length + l / 2; s += l + gap) place([s, 0]);
  } else if (herring) {
    // Two inset rectangles tile an L on the (A,A), (B,-B) lattice.
    // Inflating both dimensions by the joint gives the same grout at every edge.
    const long = Math.max(l, w), short = Math.min(l, w), A = long + gap, B = short + gap;
    const u = turn([A, A], angle), v = turn([B, -B], angle);
    for (const [centre, a] of [[[A / 2, B / 2], angle], [[A + B / 2, A / 2], angle + Math.PI / 2]])
      lattice(turn(centre, angle), u, v, line.length, half, Math.hypot(l, w), p => place(p, a, long, short));
  } else {
    const count = Math.max(1, Math.floor((maxWidth + gap + EPS) / (w + gap)));
    const origin = [l / 2, -(count - 1) * (w + gap) / 2];
    const u = turn([l + gap, settings.layout === 'running_bond' ? (w + gap) / 2 : 0], angle), v = turn([0, w + gap], angle);
    lattice(origin, u, v, line.length, half, Math.hypot(l, w), p => place(p));
  }
  return { pavers, joints: jointLines(pavers, grid, gap), jointWidth: gap };
}
