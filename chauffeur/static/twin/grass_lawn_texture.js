import { DataTexture, RGBAFormat, HalfFloatType, LinearFilter, ClampToEdgeWrapping } from 'three';
import { grassCovers, prepared, contains, SKIRT, PAVER_ROOT_MARGIN } from './yard_grass.js';
import { groundAt } from './twin_ground.js';
import { padMaxBlend, padCornerHeight, padCornerBlend, padSurfaceAt } from './pad_surface.js';
import { gradeMarkBounds, applyGradeMarks } from './grade_marks.js';

export const LAWN_TEXEL_FT = .25;
export const LAWN_TEXTURE_MAX = 2048;
export const LAWN_SDF_RANGE_FT = 8;
const FT = .3048, BAND_TEXELS = 3, BIN_FT = 8;
const smooth = t => t * t * (3 - 2 * t);

// Same truncating float32 -> half conversion as THREE.DataUtils.toHalfFloat.
// Keep the data path scalar: no vectors, textures or renderer in rasterLawn.
const float = new Float32Array(1), bits = new Uint32Array(float.buffer);
const halfBase = new Uint16Array(512), halfShift = new Uint8Array(512);
for (let i = 0; i < 256; i++) {
  const e = i - 127;
  let base, shift;
  if (e < -27) { base = 0; shift = 24; }
  else if (e < -14) { base = 0x0400 >> (-e - 14); shift = -e - 1; }
  else if (e <= 15) { base = (e + 15) << 10; shift = 13; }
  else { base = 0x7c00; shift = e === 128 ? 13 : 24; }
  halfBase[i] = base; halfBase[i | 256] = base | 0x8000;
  halfShift[i] = halfShift[i | 256] = shift;
}
function toHalf(value) {
  float[0] = Math.max(-65504, Math.min(65504, value));
  const b = bits[0], e = (b >>> 23) & 511;
  return halfBase[e] + ((b & 0x7fffff) >> halfShift[e]);
}
const HALF_ONE = toHalf(1), HALF_RANGE = toHalf(LAWN_SDF_RANGE_FT), HALF_NEG_RANGE = toHalf(-LAWN_SDF_RANGE_FT);
const exactGround = new WeakMap();
const inputs = new WeakMap();
function fromHalf(h) {
  const sign = h & 0x8000 ? -1 : 1, e = (h >>> 10) & 31, m = h & 1023;
  return e === 0 ? sign * m * 2 ** -24 : e === 31 ? (m ? NaN : sign * Infinity) : sign * (1 + m / 1024) * 2 ** (e - 15);
}

// Distance and nearest point on the *current* cover contour. In particular,
// prepared rectangles expand to square corners, whereas other polygons have
// the circular edge margin used by contains(). out = [d, qx, qy, nx, ny].
function contour(p, x, y, out) {
  if (p.rectangle) {
    let qx = Math.max(p.x0, Math.min(p.x1, x)), qy = Math.max(p.y0, Math.min(p.y1, y));
    let nx = x - qx, ny = y - qy, d = Math.hypot(nx, ny);
    if (d) { nx /= d; ny /= d; }
    else {
      d = x - p.x0; qx = p.x0; nx = -1; ny = 0;
      if (p.x1 - x < d) { d = p.x1 - x; qx = p.x1; nx = 1; }
      if (y - p.y0 < d) { d = y - p.y0; qx = x; qy = p.y0; nx = 0; ny = -1; }
      if (p.y1 - y < d) { d = p.y1 - y; qx = x; qy = p.y1; nx = 0; ny = 1; }
      d = -d;
    }
    out[0] = d; out[1] = qx; out[2] = qy; out[3] = nx; out[4] = ny;
    return;
  }
  let inside = false, best = Infinity, qx = 0, qy = 0, edge = 0;
  for (let i = 0; i < p.len; i++) {
    const ax = p.ax[i], ay = p.ay[i], dx = p.dx[i], dy = p.dy[i];
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / p.lenSq[i]));
    const a = ax + t * dx, b = ay + t * dy, d = (x - a) ** 2 + (y - b) ** 2;
    if (d < best) { best = d; qx = a; qy = b; edge = i; }
    if ((ay > y) !== (p.by[i] > y) && x < dx * (y - ay) / dy + ax) inside = !inside;
  }
  const d = Math.sqrt(best), scale = (inside ? -1 : 1) / (d || 1);
  let nx = (x - qx) * scale, ny = (y - qy) * scale;
  if (!d) {
    const length = Math.hypot(p.dx[edge], p.dy[edge]) || 1;
    nx = p.winding * p.dy[edge] / length; ny = -p.winding * p.dx[edge] / length;
  }
  out[0] = (inside ? -d : d) - p.margin;
  out[1] = qx + nx * p.margin; out[2] = qy + ny * p.margin; out[3] = nx; out[4] = ny;
}

// Spatial bins for union-boundary rejection and ground layers. Preserve pad
// order: groundAt applies overlapping terraces in their saved order.
function spatial(items, origin, width, height, texel) {
  const nx = Math.max(1, Math.ceil(width * texel / BIN_FT)), ny = Math.max(1, Math.ceil(height * texel / BIN_FT));
  const bins = Array.from({ length: nx * ny }, () => []), empty = [];
  for (const p of items) {
    const x0 = Math.max(0, Math.floor((p.x0 - origin[0]) / BIN_FT)), x1 = Math.min(nx - 1, Math.floor((p.x1 - origin[0]) / BIN_FT));
    const y0 = Math.max(0, Math.floor((p.y0 - origin[1]) / BIN_FT)), y1 = Math.min(ny - 1, Math.floor((p.y1 - origin[1]) / BIN_FT));
    for (let j = y0; j <= y1; j++) for (let i = x0; i <= x1; i++) bins[j * nx + i].push(p);
  }
  return (x, y) => {
    const i = Math.floor((x - origin[0]) / BIN_FT), j = Math.floor((y - origin[1]) / BIN_FT);
    return i < 0 || j < 0 || i >= nx || j >= ny ? empty : bins[j * nx + i];
  };
}

// Exact array-pad rectangle sampler. Keep MVC in the interior (a bilinear
// surface would differ), and the same Shepard bands and sharp-edge taper as
// groundAt outside. Prepare edge constants once per raster, rather than
// allocating/rechecking the polygon at every texel.
function arrayRectangleGround(p) {
  const pad = p.pad, poly = pad.polygon, blend = padMaxBlend(pad);
  const edges = poly.map((a, i) => {
    const b = poly[(i + 1) % 4], dx = b[0] - a[0], dy = b[1] - a[1];
    const h = padCornerHeight(pad, i), width = padCornerBlend(pad, i);
    const reach = Math.max(width, padCornerBlend(pad, (i + 1) % 4));
    return { x: a[0], y: a[1], dx, dy, length2: dx * dx + dy * dy, length: Math.hypot(dx, dy),
      x0: Math.min(a[0],b[0])-reach, x1: Math.max(a[0],b[0])+reach,
      y0: Math.min(a[1],b[1])-reach, y1: Math.max(a[1],b[1])+reach,
      h, dh: padCornerHeight(pad, (i + 1) % 4) - h, width, dw: padCornerBlend(pad, (i + 1) % 4) - width,
      sharp: pad.edges?.[i]?.edge === 'sharp' };
  });
  const winding = Math.sign(poly.reduce((sum, a, i) => {
    const b = poly[(i + 1) % 4]; return sum + a[0] * b[1] - a[1] * b[0];
  }, 0));
  const distances = new Float64Array(4);
  const x0 = Math.min(...poly.map(q=>q[0])), x1 = Math.max(...poly.map(q=>q[0]));
  const y0 = Math.min(...poly.map(q=>q[1])), y1 = Math.max(...poly.map(q=>q[1]));
  const w = x1 - x0, h = y1 - y0;
  const heights = [[x0,y0],[x1,y0],[x1,y1],[x0,y1]].map(q => padCornerHeight(pad, poly.findIndex(a => a[0] === q[0] && a[1] === q[1])));
  const [h0,h1,h2,h3] = heights;
  const surface = (x,y) => {
    const u = x-x0, v = y-y0, a = w-u, b = h-v;
    if (Math.min(u,v,a,b) < 1e-9) return padSurfaceAt(pad,x,y);
    // The same MVC half-angle/weight formula as padSurfaceAt, expressed in
    // rectangle coordinates. Four square roots, no per-texel arrays.
    const r0=Math.sqrt(u*u+v*v), r1=Math.sqrt(a*a+v*v), r2=Math.sqrt(a*a+b*b), r3=Math.sqrt(u*u+b*b);
    // Match the shared sampler's near-collinear tolerance, including very
    // long, thin pads and its corner/edge precedence in either winding.
    if (v*w < 1e-9*r0*r1 || a*h < 1e-9*r1*r2 || b*w < 1e-9*r2*r3 || u*h < 1e-9*r3*r0)
      return padSurfaceAt(pad,x,y);
    const t0=(r0*r1+u*a-v*v)/(v*w), t1=(r1*r2-a*a+v*b)/(a*h);
    const t2=(r2*r3+u*a-b*b)/(b*w), t3=(r3*r0-u*u+v*b)/(u*h);
    const w0=(t3+t0)/r0, w1=(t0+t1)/r1, w2=(t1+t2)/r2, w3=(t2+t3)/r3;
    return (w0*h0+w1*h1+w2*h2+w3*h3)/(w0+w1+w2+w3);
  };
  return (x, y, height = 0) => {
    if (x >= x0 && x <= x1 && y >= y0 && y <= y1) return surface(x,y);
    if (x >= x0-1e-9 && x <= x1+1e-9 && y >= y0-1e-9 && y <= y1+1e-9
      && Math.hypot(Math.max(x0-x,0,x-x1),Math.max(y0-y,0,y-y1)) < 1e-9) return padSurfaceAt(pad,x,y);
    let d = Infinity, band = 0, total = 0, weighted = 0;
    for (let i = 0; i < 4; i++) {
      const e = edges[i];
      if (p.plain && (x < e.x0 || x > e.x1 || y < e.y0 || y > e.y1)) continue;
      const qx = x - e.x, qy = y - e.y;
      const t = Math.max(0, Math.min(1, (qx * e.dx + qy * e.dy) / e.length2));
      const ex = qx - t * e.dx, ey = qy - t * e.dy, d2 = ex * ex + ey * ey;
      const width = e.width + e.dw * t;
      if (p.plain && (width <= 0 || d2 >= width * width)) continue;
      const di = Math.sqrt(d2);
      distances[i] = di;
      if (e.sharp) continue;
      if (di < d) d = di;
      if (di >= blend) continue;
      if (di >= width) continue;
      const h = e.h + e.dh * t, w = smooth(1 - di / width);
      band = Math.max(band, w);
      // groundAt includes points within 1e-9 of an edge in the pad itself.
      if (di < 1e-9) return padSurfaceAt(pad, x, y);
      const u = (w / di) ** 2;
      total += u; weighted += u * h;
    }
    if (!band) return height;
    let weight = band;
    for (let i = 0; i < 4; i++) {
      const e = edges[i]; if (!e.sharp) continue;
      const inward = winding * (e.dx * (y - e.y) - e.dy * (x - e.x)) / e.length;
      const clearance = Math.max(0, inward) + Math.max(0, distances[i] - d);
      weight *= smooth(Math.max(0, Math.min(1, clearance / d)));
    }
    return height + weight * (weighted / total - height);
  };
}

export const __test = { arrayRectangleGround: pad => arrayRectangleGround({
  ...prepared(pad.polygon, Math.max(1e-6, padMaxBlend(pad))),
  pad, plain: !pad.edges?.some(e => e?.edge === 'sharp')
}) };

// Row crossings fill the polygon interior; capsules around its segments fill
// precisely contains()'s circular margin. Rectangles keep square corners.
function fillMask(mask, p, width, height, origin, texel) {
  const span = (j, lo, hi, strict = false) => {
    const a = (lo - origin[0]) / texel - .5, b = (hi - origin[0]) / texel - .5;
    const i0 = Math.max(0, strict ? Math.floor(a) + 1 : Math.ceil(a));
    const i1 = Math.min(width, Math.ceil(b));
    if (i1 > i0) mask.fill(1, j * width + i0, j * width + i1);
  };
  const rows = (lo, hi, fn) => {
    const j0 = Math.max(0, Math.ceil((lo - origin[1]) / texel - .5));
    const j1 = Math.min(height - 1, Math.floor((hi - origin[1]) / texel - .5));
    for (let j = j0; j <= j1; j++) fn(j, origin[1] + (j + .5) * texel);
  };
  if (p.rectangle) {
    const i0 = Math.max(0, Math.ceil((p.x0 - origin[0]) / texel - .5));
    const i1 = Math.min(width, Math.floor((p.x1 - origin[0]) / texel - .5) + 1);
    if (i1 > i0) rows(p.y0, p.y1, j => mask.fill(1, j * width + i0, j * width + i1));
    return;
  }
  const crossings = [];
  const polygonRow = (poly, j, y) => {
    crossings.length = 0;
    for (let i = 0, k = poly.length - 1; i < poly.length; k = i++) {
      const a = poly[k], b = poly[i];
      if ((a[1] > y) !== (b[1] > y)) crossings.push(a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]));
    }
    crossings.sort((a, b) => a - b);
    for (let i = 0; i + 1 < crossings.length; i += 2) span(j, crossings[i], crossings[i + 1]);
  };
  rows(p.y0, p.y1, (j, y) => polygonRow(p.polygon, j, y));
  if (p.margin <= 0) return;
  for (let e = 0; e < p.len; e++) {
    const ax = p.ax[e], ay = p.ay[e], bx = p.bx[e], by = p.by[e], m = p.margin;
    const len = Math.hypot(bx - ax, by - ay), nx = len ? -(by - ay) * m / len : 0, ny = len ? (bx - ax) * m / len : 0;
    const strip = [[ax + nx, ay + ny], [bx + nx, by + ny], [bx - nx, by - ny], [ax - nx, ay - ny]];
    rows(Math.min(ay, by) - m, Math.max(ay, by) + m, (j, y) => {
      // Capsules are convex, so their row intersection is one open span
      // (contains uses a strict distance < margin at its outer boundary).
      let lo = Infinity, hi = -Infinity;
      for (const [x, cy] of [[ax, ay], [bx, by]]) if (Math.abs(y - cy) < m) {
        const d = Math.sqrt(m * m - (y - cy) ** 2); lo = Math.min(lo, x - d); hi = Math.max(hi, x + d);
      }
      for (let i = 0, k = 3; i < 4; k = i++) {
        const a = strip[k], b = strip[i];
        if ((a[1] > y) !== (b[1] > y)) {
          const x = a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]); lo = Math.min(lo, x); hi = Math.max(hi, x);
        }
      }
      if (lo < hi) span(j, lo, hi, true);
    });
  }
}

function rasterDistance(covers, width, height, origin, texel) {
  const n = width * height, mask = new Uint8Array(n);
  if (!covers.length) return new Float32Array(n).fill(LAWN_SDF_RANGE_FT);
  // 8SSEDT: carry sub-texel contour positions instead of rounded mask centres.
  // Exact seeds in a 3-texel band retain thin pavers and square/round margins;
  // the two vector sweeps extend distances over the rest of the field.
  const qx = new Float32Array(n), qy = new Float32Array(n), squared = new Float32Array(n);
  const range = LAWN_SDF_RANGE_FT / texel, band = BAND_TEXELS * texel, scratch = new Float64Array(5);
  squared.fill(range * range); qx.fill(1e9); qy.fill(1e9);
  const nearby = spatial(covers, origin, width, height, texel);
  const bounds = (x0, y0, x1, y1) => [
    Math.max(0, Math.ceil((x0 - origin[0]) / texel - .5)), Math.max(0, Math.ceil((y0 - origin[1]) / texel - .5)),
    Math.min(width - 1, Math.floor((x1 - origin[0]) / texel - .5)), Math.min(height - 1, Math.floor((y1 - origin[1]) / texel - .5)),
  ];
  const seed = (p, i, j, limit) => {
    const x = origin[0] + (i + .5) * texel, y = origin[1] + (j + .5) * texel, k = j * width + i;
    contour(p, x, y, scratch);
    if (Math.abs(scratch[0]) > limit) return;
    const sx = (scratch[1] - origin[0]) / texel - .5, sy = (scratch[2] - origin[1]) / texel - .5;
    const d = (i - sx) ** 2 + (j - sy) ** 2;
    if (d >= squared[k]) return;
    // Reject edges hidden by any cover, including this polygon's own margin
    // across a concave corner or a narrow recess.
    const px = scratch[1] + scratch[3] * 1e-6, py = scratch[2] + scratch[4] * 1e-6;
    const candidates = px < origin[0] || py < origin[1] || px >= origin[0] + width * texel || py >= origin[1] + height * texel
      ? covers : nearby(px, py);
    for (let m = 0, clen = candidates.length; m < clen; m++) if (contains(candidates[m], px, py)) return;
    qx[k] = sx; qy[k] = sy; squared[k] = d;
  };
  const rectEdges = [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]];
  for (const p of covers) {
    fillMask(mask, p, width, height, origin, texel);
    let i0, j0, i1, j1;
    const edgeCount = p.rectangle ? 4 : p.len;
    if (p.rectangle) {
      rectEdges[0][0] = p.x0; rectEdges[0][1] = p.y0; rectEdges[0][2] = p.x1; rectEdges[0][3] = p.y0;
      rectEdges[1][0] = p.x1; rectEdges[1][1] = p.y0; rectEdges[1][2] = p.x1; rectEdges[1][3] = p.y1;
      rectEdges[2][0] = p.x1; rectEdges[2][1] = p.y1; rectEdges[2][2] = p.x0; rectEdges[2][3] = p.y1;
      rectEdges[3][0] = p.x0; rectEdges[3][1] = p.y1; rectEdges[3][2] = p.x0; rectEdges[3][3] = p.y0;
    }
    const reach = band + (p.rectangle ? 0 : Math.max(0, p.margin)), reachSq = reach * reach;
    for (let e = 0; e < edgeCount; e++) {
      const ax = p.rectangle ? rectEdges[e][0] : p.ax[e], ay = p.rectangle ? rectEdges[e][1] : p.ay[e];
      const bx = p.rectangle ? rectEdges[e][2] : p.bx[e], by = p.rectangle ? rectEdges[e][3] : p.by[e];
      [i0, j0, i1, j1] = bounds(Math.min(ax,bx)-reach, Math.min(ay,by)-reach, Math.max(ax,bx)+reach, Math.max(ay,by)+reach);
      const dx = bx - ax, dy = by - ay, lengthSq = dx * dx + dy * dy || 1;
      for (let j = j0; j <= j1; j++) {
        const yOff = origin[1] + (j + .5) * texel - ay;
        for (let i = i0; i <= i1; i++) {
          // A diagonal segment's bounding box includes a large polygon interior.
          // Screen it before computing an exact polygon contour: only the actual
          // edge band needs that work.
          if (!p.rectangle) {
            const xOff = origin[0] + (i + .5) * texel - ax;
            const t = Math.max(0, Math.min(1, (xOff * dx + yOff * dy) / lengthSq));
            const ex = xOff - t * dx, ey = yOff - t * dy;
            if (ex * ex + ey * ey > reachSq) continue;
          }
          seed(p, i, j, band);
        }
      }
    }
    // Contours can lie just outside the texture (a driveway continuing past
    // the lot, for example). Seed the perimeter analytically too, so their
    // distances propagate inward without allocating an 8 ft halo texture.
    [i0, j0, i1, j1] = bounds(p.x0 - LAWN_SDF_RANGE_FT, p.y0 - LAWN_SDF_RANGE_FT,
      p.x1 + LAWN_SDF_RANGE_FT, p.y1 + LAWN_SDF_RANGE_FT);
    if (i0 <= i1 && j0 <= j1) {
      if (j0 === 0) for (let i = i0; i <= i1; i++) seed(p, i, 0, LAWN_SDF_RANGE_FT);
      if (j1 === height - 1) for (let i = i0; i <= i1; i++) seed(p, i, height - 1, LAWN_SDF_RANGE_FT);
      if (i0 === 0) for (let j = j0; j <= j1; j++) seed(p, 0, j, LAWN_SDF_RANGE_FT);
      if (i1 === width - 1) for (let j = j0; j <= j1; j++) seed(p, width - 1, j, LAWN_SDF_RANGE_FT);
    }
  }
  // Inlined 8SSEDT sweeps (exact same neighbor relaxation order as before).
  for (let j = 0; j < height; j++) {
    const row = j * width;
    for (let i = 0; i < width; i++) {
      const k = row + i;
      let best = squared[k], bx = qx[k], by = qy[k], changed = false;
      if (i) {
        const o = k - 1, dx = i - qx[o], dy = j - qy[o], d = dx * dx + dy * dy;
        if (d < best) { best = d; bx = qx[o]; by = qy[o]; changed = true; }
      }
      if (j) {
        let o = k - width, dx = i - qx[o], dy = j - qy[o], d = dx * dx + dy * dy;
        if (d < best) { best = d; bx = qx[o]; by = qy[o]; changed = true; }
        if (i) {
          o = k - width - 1; dx = i - qx[o]; dy = j - qy[o]; d = dx * dx + dy * dy;
          if (d < best) { best = d; bx = qx[o]; by = qy[o]; changed = true; }
        }
        if (i + 1 < width) {
          o = k - width + 1; dx = i - qx[o]; dy = j - qy[o]; d = dx * dx + dy * dy;
          if (d < best) { best = d; bx = qx[o]; by = qy[o]; changed = true; }
        }
      }
      if (changed) { squared[k] = best; qx[k] = bx; qy[k] = by; }
    }
    for (let i = width - 2; i >= 0; i--) {
      const k = row + i, o = k + 1, dx = i - qx[o], dy = j - qy[o], d = dx * dx + dy * dy;
      if (d < squared[k]) { squared[k] = d; qx[k] = qx[o]; qy[k] = qy[o]; }
    }
  }
  for (let j = height - 1; j >= 0; j--) {
    const row = j * width;
    for (let i = width - 1; i >= 0; i--) {
      const k = row + i;
      let best = squared[k], bx = qx[k], by = qy[k], changed = false;
      if (i + 1 < width) {
        const o = k + 1, dx = i - qx[o], dy = j - qy[o], d = dx * dx + dy * dy;
        if (d < best) { best = d; bx = qx[o]; by = qy[o]; changed = true; }
      }
      if (j + 1 < height) {
        let o = k + width, dx = i - qx[o], dy = j - qy[o], d = dx * dx + dy * dy;
        if (d < best) { best = d; bx = qx[o]; by = qy[o]; changed = true; }
        if (i) {
          o = k + width - 1; dx = i - qx[o]; dy = j - qy[o]; d = dx * dx + dy * dy;
          if (d < best) { best = d; bx = qx[o]; by = qy[o]; changed = true; }
        }
        if (i + 1 < width) {
          o = k + width + 1; dx = i - qx[o]; dy = j - qy[o]; d = dx * dx + dy * dy;
          if (d < best) { best = d; bx = qx[o]; by = qy[o]; changed = true; }
        }
      }
      if (changed) { squared[k] = best; qx[k] = bx; qy[k] = by; }
    }
    for (let i = 1; i < width; i++) {
      const k = row + i, o = k - 1, dx = i - qx[o], dy = j - qy[o], d = dx * dx + dy * dy;
      if (d < squared[k]) { squared[k] = d; qx[k] = qx[o]; qy[k] = qy[o]; }
    }
  }
  for (let k = 0; k < n; k++) squared[k] = Math.sqrt(squared[k]) * texel * (mask[k] ? -1 : 1);
  return squared;
}

function rasterInputs(plan, cover, hiddenPads, reachSpread) {
  const hidden = new Set(hiddenPads);
  const raw = grassCovers(plan).concat((plan.site.terraces || [])
    .filter(p => hidden.has(p.id) && p.polygon?.length >= 3).map(p => ({ polygon: p.polygon, margin: 0 })));
  const covers = raw.map(p => {
    const key = JSON.stringify([p.polygon, p.margin, !!p.paver, !!p.reach, p.reach ? reachSpread : 1]);
    const c = prepared(p.polygon, p.margin + (p.paver ? PAVER_ROOT_MARGIN : p.reach ? .24 * (reachSpread - 1) : 0));
    c.winding = Math.sign(p.polygon.reduce((sum, a, i) => {
      const b = p.polygon[(i + 1) % p.polygon.length]; return sum + a[0] * b[1] - a[1] * b[0];
    }, 0));
    return { key, bounds: c, cover: c };
  });
  const pads = (plan.site.terraces || []).map(p => ({ key: JSON.stringify(p), bounds: prepared(p.polygon, Math.max(1e-6, padMaxBlend(p))) }));
  if (plan.site.grade_marks?.length) pads.unshift(...plan.site.grade_marks.map(m => ({ key: JSON.stringify(['mark', m]), bounds: gradeMarkBounds(m) })));
  const ground = JSON.stringify(pads.map(p => p.key));
  return { covers, pads, lot: JSON.stringify(plan.site.lot), ground, bGround: ground,
    coverKey: cover?.key ?? cover, rKey: JSON.stringify(covers.map(p => p.key)) };
}

// Compare occurrences, not array indices: inserting a paver must not dirty
// every subsequent cover. Bounds are numeric snapshots, safe for in-place edits.
function changedBounds(before, after, ordered = false) {
  if (ordered) {
    const left = new Set(before.map(p => p.key)), right = new Set(after.map(p => p.key));
    if (JSON.stringify(before.filter(p => right.has(p.key)).map(p => p.key)) !==
        JSON.stringify(after.filter(p => left.has(p.key)).map(p => p.key))) return [...before, ...after].map(p => p.bounds);
  }
  const remaining = new Map(), changed = [];
  for (const p of before) { const list = remaining.get(p.key) || []; list.push(p); remaining.set(p.key, list); }
  for (const p of after) { const list = remaining.get(p.key); if (list?.length) list.pop(); else changed.push(p.bounds); }
  for (const list of remaining.values()) for (const p of list) changed.push(p.bounds);
  return changed;
}
function dirtyRect(boxes, grow, width, height, origin, texel) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const b of boxes) { x0 = Math.min(x0, b.x0); y0 = Math.min(y0, b.y0); x1 = Math.max(x1, b.x1); y1 = Math.max(y1, b.y1); }
  const rect = { x0: Math.max(0, Math.ceil((x0 - grow - origin[0]) / texel - .5)),
    y0: Math.max(0, Math.ceil((y0 - grow - origin[1]) / texel - .5)),
    x1: Math.min(width, Math.floor((x1 + grow - origin[0]) / texel - .5) + 1),
    y1: Math.min(height, Math.floor((y1 + grow - origin[1]) / texel - .5) + 1) };
  if (rect.x1 <= rect.x0 || rect.y1 <= rect.y0) return { x0: 0, y0: 0, x1: 0, y1: 0 };
  return (rect.x1 - rect.x0) * (rect.y1 - rect.y0) > width * height * .4 ? null : rect;
}

/** Plan feet, rows increasing north. Pure data; does not modify the plan.
 * Optional `previous` + `channels` (subset of ['r','g','b','a']) recomputes
 * only the named channels bit-for-bit identically to a full raster.
 * With `previous` alone, immutable input keys automatically gate channels and
 * recompute changed cover/ground rectangles (exclusive texel bounds returned
 * in `regions`). R includes an 8 ft range + seed-band halo and all union seeds;
 * rectangles over 40%, lot edits and incompatible rasters take the full path.
 * Unkeyed custom covers use object identity; replace them when inputs change. */
export function rasterLawn(plan, { cover = null, hiddenPads = [], reachSpread = 1, previous = null, channels = null } = {}) {
  const start = performance.now(), timings = { r: 0, g: 0, b: 0, a: 0, pack: 0 }, polygon = plan?.site?.lot;
  if (!polygon || polygon.length < 3) throw new TypeError('rasterLawn requires a lot polygon');
  const lot = prepared(polygon, 0), span = Math.max(lot.x1 - lot.x0, lot.y1 - lot.y0) + 2 * SKIRT;
  // Solve texel >= (span + 2*texel)/MAX, including one extra texel on each side.
  const texel = Math.max(LAWN_TEXEL_FT, span / (LAWN_TEXTURE_MAX - 2));
  const origin = [lot.x0 - SKIRT - texel, lot.y0 - SKIRT - texel];
  const width = Math.min(LAWN_TEXTURE_MAX, Math.ceil((lot.x1 - lot.x0 + 2 * SKIRT) / texel + 2));
  const height = Math.min(LAWN_TEXTURE_MAX, Math.ceil((lot.y1 - lot.y0 + 2 * SKIRT) / texel + 2));
  const n = width * height;
  const state = rasterInputs(plan, cover, hiddenPads, reachSpread), before = inputs.get(previous);
  const explicit = channels !== null;
  const auto = channels === null && before;
  const sameLot = before?.lot === state.lot;
  if (auto) channels = sameLot ? [
    ...(before.rKey !== state.rKey ? ['r'] : []),
    ...(before.ground !== state.ground ? ['g'] : []),
    ...(before.coverKey !== state.coverKey || before.bGround !== state.ground ? ['b'] : []),
  ] : ['r', 'g', 'b', 'a'];
  const canReuse = Boolean(
    Array.isArray(channels) && previous && previous.data instanceof Uint16Array
    && previous.width === width && previous.height === height
    && previous.texel === texel
    && previous.origin?.[0] === origin[0] && previous.origin?.[1] === origin[1]
    && previous.data.length === n * 4
  );
  const wantR = !canReuse || channels.includes('r');
  const wantG = !canReuse || channels.includes('g');
  const wantB = !canReuse || channels.includes('b');
  const wantA = !canReuse || channels.includes('a');
  const regions = { r: null, g: null, b: null };
  if (auto && canReuse && sameLot) {
    if (wantR) regions.r = dirtyRect(changedBounds(before.covers, state.covers),
      LAWN_SDF_RANGE_FT + (BAND_TEXELS + 1) * texel, width, height, origin, texel);
    if (wantG) {
      let boxes = changedBounds(before.pads, state.pads, true);
      if (!boxes.length) boxes = [...before.pads, ...state.pads].map(p => p.bounds); // order changed
      regions.g = dirtyRect(boxes, texel, width, height, origin, texel);
    }
    if (wantB && before.coverKey === state.coverKey && before.bGround === before.ground) regions.b = regions.g;
  }
  // Unchanged union boundaries outside the write rectangle can still be its
  // nearest seeds. Sweep a second range-sized halo, then discard that halo.
  let rWork = regions.r;
  if (rWork && rWork.x1 > rWork.x0) {
    const halo = Math.ceil(LAWN_SDF_RANGE_FT / texel) + BAND_TEXELS + 1;
    rWork = { x0: Math.max(0, rWork.x0 - halo), y0: Math.max(0, rWork.y0 - halo),
      x1: Math.min(width, rWork.x1 + halo), y1: Math.min(height, rWork.y1 + halo) };
    if ((rWork.x1 - rWork.x0) * (rWork.y1 - rWork.y0) > n * .4) rWork = regions.r = null;
  }

  let r = null;
  if (wantR) {
    const tickR = performance.now();
    const covers = state.covers.map(p => p.cover), rect = rWork;
    r = rect ? rasterDistance(covers, rect.x1 - rect.x0, rect.y1 - rect.y0,
      [origin[0] + rect.x0 * texel, origin[1] + rect.y0 * texel], texel) : rasterDistance(covers, width, height, origin, texel);
    timings.r = performance.now() - tickR;
  }

  const terraces = plan.site.terraces || [];
  const marks = plan.site.grade_marks || [];
  let g = null;
  if (wantG) {
    const tickG = performance.now();
    const rect = regions.g;
    g = rect ? new Float32Array(exactGround.get(previous) || n) : new Float32Array(n);
    if (rect) for (let j = rect.y0; j < rect.y1; j++) g.fill(0, j * width + rect.x0, j * width + rect.x1);
    if (terraces.length || marks.length) {
      const pads = terraces.map(p => ({ ...prepared(p.polygon, Math.max(1e-6, padMaxBlend(p))),
        pad: p, plain: !p.edges?.some(e => e?.edge === 'sharp') }));
      for (const p of pads) if (p.rectangle && (p.pad.rise_ft || p.pad.blends)) p.arrayGround = arrayRectangleGround(p);
      if (marks.length) {
        // Marks and prepared rectangles can be applied in clipped reach boxes,
        // one ordered layer at a time. Keep doubles until the final G write.
        // Preserve the original no-marks raster paths and rounding verbatim.
        for (const p of pads) if (!p.arrayGround && p.rectangle && p.plain) {
          const margin = p.margin, blend = p.pad.blend ?? 6;
          const x0 = p.x0 + margin, x1 = p.x1 - margin, y0 = p.y0 + margin, y1 = p.y1 - margin;
          p.arrayGround = (x, y, h = 0) => {
            const d = Math.hypot(Math.max(x0 - x, 0, x - x1), Math.max(y0 - y, 0, y - y1));
            if (!d) return p.pad.height;
            return blend > 0 && d < blend ? h + smooth(1 - d / blend) * (p.pad.height - h) : h;
          };
        }
        pads.unshift(...marks.map(mark => {
          const layer = [mark];
          return { ...gradeMarkBounds(mark), mark, arrayGround: (x, y, h = 0) => applyGradeMarks(layer, x, y, h) };
        }));
      }
      if (pads.every(p => p.arrayGround)) {
        // Apply ordered layers directly in each pad's clipped reach box. Keep
        // doubles until packing so overlapping pads match groundAt before the
        // final Float32/half rounding; no bins or per-texel plan objects.
        const boxes = pads.map(p => ({ p,
          i0: Math.max(rect?.x0 ?? 0, Math.ceil((p.x0 - origin[0]) / texel - .5)),
          i1: Math.min(rect?.x1 ?? width, Math.floor((p.x1 - origin[0]) / texel - .5) + 1),
          j0: Math.max(rect?.y0 ?? 0, Math.ceil((p.y0 - origin[1]) / texel - .5)),
          j1: Math.min(rect?.y1 ?? height, Math.floor((p.y1 - origin[1]) / texel - .5) + 1)
        })).filter(b => b.i0 < b.i1 && b.j0 < b.j1);
        const x0 = Math.min(...boxes.map(b => b.i0)), x1 = Math.max(...boxes.map(b => b.i1));
        const y0 = Math.min(...boxes.map(b => b.j0)), y1 = Math.max(...boxes.map(b => b.j1));
        const stride = boxes.length ? x1 - x0 : 0;
        const heights = new Float64Array(stride ? stride * (y1 - y0) : 0);
        for (const { p, i0, i1, j0, j1 } of boxes) {
          for (let j = j0; j < j1; j++) {
            const y = origin[1] + (j + .5) * texel, row = (j - y0) * stride - x0;
            for (let i = i0; i < i1; i++) {
              const k = row + i;
              heights[k] = p.arrayGround(origin[0] + (i + .5) * texel, y, heights[k]);
            }
          }
        }
        for (let j = y0; j < y1; j++)
          g.set(heights.subarray((j - y0) * stride, (j - y0 + 1) * stride), j * width + x0);
      } else {
        const groundBins = spatial(pads, origin, width, height, texel);
        // A tiny plan per occupied bin reuses groundAt verbatim, without scanning
        // all terraces (or recomputing their boxes) over the rest of the lot.
        const groundPlans = new Map();
        const visited = pads.length > 1 ? new Uint8Array(n) : null;
        for (const bounds of pads) {
          const i0 = Math.max(rect?.x0 ?? 0, Math.ceil((bounds.x0 - origin[0]) / texel - .5));
          const i1 = Math.min((rect?.x1 ?? width) - 1, Math.floor((bounds.x1 - origin[0]) / texel - .5));
          const j0 = Math.max(rect?.y0 ?? 0, Math.ceil((bounds.y0 - origin[1]) / texel - .5));
          const j1 = Math.min((rect?.y1 ?? height) - 1, Math.floor((bounds.y1 - origin[1]) / texel - .5));
          for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
            const k = j * width + i;
            if (visited?.[k]) continue;
            if (visited) visited[k] = 1;
            const x = origin[0] + (i + .5) * texel, y = origin[1] + (j + .5) * texel, list = groundBins(x, y);
            if (list.length === 1 && list[0].arrayGround) { g[k] = list[0].arrayGround(x, y); continue; }
            if (list.length === 1 && list[0].pad && list[0].rectangle && !list[0].pad.rise_ft && !list[0].pad.blends) {
              const p = list[0], blend = p.pad.blend ?? 6, margin = p.margin;
              const d = Math.hypot(Math.max(p.x0 + margin - x, 0, x - p.x1 + margin),
                Math.max(p.y0 + margin - y, 0, y - p.y1 + margin));
              if (!d) { g[k] = p.pad.height; continue; }
              if (p.plain) { g[k] = blend > 0 && d < blend ? p.pad.height * smooth(1 - d / blend) : 0; continue; }
            }
            let local = groundPlans.get(list);
            if (!local) { local = { site: { terraces: list.filter(p => p.pad).map(p => p.pad), grade_marks: list.filter(p => p.mark).map(p => p.mark) } }; groundPlans.set(list, local); }
            g[k] = groundAt(local, x, y);
          }
        }
      }
    }
    timings.g = performance.now() - tickG;
  }

  // Direct-pack fast path for partial channel updates: avoids allocating full Float32Arrays
  // for unchanged channels and avoids redundant toHalf() calls on 0 / 1 / +/-LAWN_SDF_RANGE_FT.
  const bOnly = canReuse && wantB && !wantR && !wantG && !wantA;
  let data = bOnly ? new Uint16Array(previous.data) : null;

  let b = null;
  if (wantB) {
    const tickB = performance.now();
    if (bOnly) {
      for (let o = 2, len = data.length; o < len; o += 4) data[o] = HALF_ONE;
    } else {
      b = new Float32Array(n);
      b.fill(1);
    }
    if (cover) {
      let i0 = 0, j0 = 0, i1 = width - 1, j1 = height - 1;
      if (cover.bounds) {
        const bounds = cover.bounds;
        // createSkyCover uses infinite bounds for an empty scene. Otherwise
        // open() is identically 1 beyond this world-metre box plus its .6 m rim.
        if (!Number.isFinite(bounds.x0)) { i1 = -1; j1 = -1; }
        else {
          i0 = Math.max(0, Math.ceil(((bounds.x0 - .6) / FT - origin[0]) / texel - .5));
          i1 = Math.min(width - 1, Math.floor(((bounds.x1 + .6) / FT - origin[0]) / texel - .5));
          j0 = Math.max(0, Math.ceil((-(bounds.z1 + .6) / FT - origin[1]) / texel - .5));
          j1 = Math.min(height - 1, Math.floor((-(bounds.z0 - .6) / FT - origin[1]) / texel - .5));
        }
      }
      const hasGround = wantG ? terraces.length > 0 || marks.length > 0 : !before || before.pads.length > 0;
      const groundArr = g || (hasGround ? exactGround.get(previous) : null);
      const prevData = !groundArr && hasGround && previous ? previous.data : null;
      const flatY = -.04 * FT;
      if (regions.b) {
        i0 = Math.max(i0, regions.b.x0); i1 = Math.min(i1, regions.b.x1 - 1);
        j0 = Math.max(j0, regions.b.y0); j1 = Math.min(j1, regions.b.y1 - 1);
      }
      const closed = typeof cover.interiorSpans === 'function' ? new Uint8Array(width) : null;
      for (let j = j0; j <= j1; j++) {
        const y = origin[1] + (j + .5) * texel, wz = -y * FT, row = j * width;
        if (closed) closed.fill(0, i0, i1 + 1);
        if (closed) cover.interiorSpans(wz, (lo, hi, below) => {
          const start = Math.max(i0, Math.ceil((lo / FT - origin[0]) / texel - .5));
          const end = Math.min(i1, Math.floor((hi / FT - origin[0]) / texel - .5));
          for (let i = start; i <= end; i++) {
            const k = row + i;
            const wy = groundArr ? (groundArr[k] - .04) * FT : prevData ? (fromHalf(prevData[k * 4 + 1]) - .04) * FT : flatY;
            if (wy < below) { closed[i] = 1; if (bOnly) data[k * 4 + 2] = 0; else b[k] = 0; }
          }
        });
        for (let i = i0; i <= i1; i++) {
          const k = row + i, wx = (origin[0] + (i + .5) * texel) * FT;
          if (closed?.[i]) continue;
          // writeWeatherOpen samples the instance root, .04 ft below ground, after
          // yard's feet-to-metres transform. open includes both roof and slab cover.
          const wy = groundArr ? (groundArr[k] - .04) * FT : prevData ? (fromHalf(prevData[k * 4 + 1]) - .04) * FT : flatY;
          const v = cover.open(wx, wy, wz);
          if (bOnly) data[k * 4 + 2] = v === 0 ? 0 : v === 1 ? HALF_ONE : toHalf(v);
          else b[k] = v;
        }
      }
    }
    timings.b = performance.now() - tickB;
  }

  let a = null;
  if (wantA) {
    const tickA = performance.now();
    a = new Float32Array(n);
    const scratch = new Float64Array(5);
    if (lot.rectangle) {
      a.fill(1);
      const ai0 = Math.max(0, Math.ceil((lot.x0 - origin[0]) / texel - .5));
      const ai1 = Math.min(width - 1, Math.floor((lot.x1 - origin[0]) / texel - .5));
      const aj0 = Math.max(0, Math.ceil((lot.y0 - origin[1]) / texel - .5));
      const aj1 = Math.min(height - 1, Math.floor((lot.y1 - origin[1]) / texel - .5));
      const skirtRow = (j, startI, endI) => {
        const y = origin[1] + (j + .5) * texel, row = j * width;
        for (let i = startI; i <= endI; i++) {
          const x = origin[0] + (i + .5) * texel;
          if (x >= lot.x0 && x <= lot.x1 && y >= lot.y0 && y <= lot.y1) continue;
          const dx = Math.max(lot.x0 - x, 0, x - lot.x1), dy = Math.max(lot.y0 - y, 0, y - lot.y1);
          const d = Math.hypot(dx, dy);
          a[row + i] = d >= SKIRT ? 0 : .35 + .65 * smooth(1 - d / SKIRT);
        }
      };
      for (let j = 0; j < aj0 && j < height; j++) skirtRow(j, 0, width - 1);
      for (let j = Math.max(0, aj0); j <= aj1 && j < height; j++) {
        if (ai0 > 0) skirtRow(j, 0, Math.min(width - 1, ai0 - 1));
        if (ai1 + 1 < width) skirtRow(j, Math.max(0, ai1 + 1), width - 1);
      }
      for (let j = Math.max(0, aj1 + 1); j < height; j++) skirtRow(j, 0, width - 1);
    } else {
      const interior = new Uint8Array(n);
      fillMask(interior, lot, width, height, origin, texel);
      for (let j = 0; j < height; j++) for (let i = 0; i < width; i++) {
        const x = origin[0] + (i + .5) * texel, y = origin[1] + (j + .5) * texel, k = j * width + i;
        if (interior[k]) { a[k] = 1; continue; }
        contour(lot, x, y, scratch);
        const d = scratch[0];
        a[k] = d >= SKIRT ? 0 : .35 + .65 * smooth(1 - d / SKIRT);
      }
    }
    timings.a = performance.now() - tickA;
  }

  const tickPack = performance.now();
  if (bOnly) {
    // Already packed directly into data during B pass.
  } else if (canReuse) {
    data = new Uint16Array(previous.data);
    const each = (rect, fn) => {
      if (!rect) { for (let k = 0; k < n; k++) fn(k, k); return; }
      let local = 0;
      for (let j = rect.y0; j < rect.y1; j++) for (let i = rect.x0; i < rect.x1; i++) fn(j * width + i, local++);
    };
    if (wantR) each(regions.r, k => {
      const local = rWork ? (Math.floor(k / width) - rWork.y0) * (rWork.x1 - rWork.x0) + k % width - rWork.x0 : k;
      const rv = r[local]; data[k * 4] = rv === LAWN_SDF_RANGE_FT ? HALF_RANGE : rv === -LAWN_SDF_RANGE_FT ? HALF_NEG_RANGE : toHalf(rv);
    });
    if (wantG) each(regions.g, k => { const gv = g[k]; data[k * 4 + 1] = gv === 0 && 1 / gv > 0 ? 0 : toHalf(gv); });
    if (wantB) each(regions.b, k => { const bv = b[k]; data[k * 4 + 2] = bv === 0 ? 0 : bv === 1 ? HALF_ONE : toHalf(bv); });
    if (wantA) for (let k = 0; k < n; k++) { const av = a[k]; data[k * 4 + 3] = av === 0 ? 0 : av === 1 ? HALF_ONE : toHalf(av); }
  } else {
    data = new Uint16Array(n * 4);
    for (let k = 0; k < n; k++) {
      const o = k * 4, rv = r[k], gv = g[k], bv = b[k], av = a[k];
      data[o] = rv === LAWN_SDF_RANGE_FT ? HALF_RANGE : rv === -LAWN_SDF_RANGE_FT ? HALF_NEG_RANGE : toHalf(rv);
      data[o + 1] = gv === 0 && 1 / gv > 0 ? 0 : toHalf(gv);
      data[o + 2] = bv === 0 ? 0 : bv === 1 ? HALF_ONE : toHalf(bv);
      data[o + 3] = av === 0 ? 0 : av === 1 ? HALF_ONE : toHalf(av);
    }
  }
  timings.pack = performance.now() - tickPack;
  const result = { width, height, origin, texel, data, ms: performance.now() - start, timings,
    channels: ['r', 'g', 'b', 'a'].filter((c, i) => [wantR, wantG, wantB, wantA][i]), regions };
  // Explicit updates certify only the inputs actually consumed by each channel.
  // B samples G's retained exact heights when G was skipped, so it has its own
  // ground marker. A later auto call must still repair a skipped B after G ran.
  if (!explicit) inputs.set(result, state);
  else if (before) inputs.set(result, {
    covers: wantR ? state.covers : before.covers,
    rKey: wantR ? state.rKey : before.rKey,
    pads: wantG ? state.pads : before.pads,
    ground: wantG ? state.ground : before.ground,
    bGround: wantB ? (wantG ? state.ground : before.ground) : before.bGround,
    coverKey: wantB ? state.coverKey : before.coverKey,
    lot: wantA ? state.lot : before.lot,
  });
  if (wantG && (terraces.length || marks.length)) exactGround.set(result, g);
  else if (!wantG && canReuse && exactGround.has(previous)) exactGround.set(result, exactGround.get(previous));
  return result;
}

export function lawnTexture(raster) {
  const texture = new DataTexture(raster.data, raster.width, raster.height, RGBAFormat, HalfFloatType);
  texture.minFilter = texture.magFilter = LinearFilter;
  texture.wrapS = texture.wrapT = ClampToEdgeWrapping;
  texture.generateMipmaps = false; texture.flipY = false; texture.needsUpdate = true;
  return texture;
}

export function lawnTextureTransform(raster) {
  return [...raster.origin, 1 / (raster.width * raster.texel), 1 / (raster.height * raster.texel)];
}

/** Bilinear half-float decoding with the GPU's clamp-to-edge texel centres. */
export function sampleLawn(raster, x, y) {
  const { width, height, origin, texel, data } = raster;
  const u = Math.max(0, Math.min(width - 1, (x - origin[0]) / texel - .5));
  const v = Math.max(0, Math.min(height - 1, (y - origin[1]) / texel - .5));
  const i = Math.floor(u), j = Math.floor(v), tx = u - i, ty = v - j;
  const x1 = Math.min(width - 1, i + 1), y1 = Math.min(height - 1, j + 1);
  return [0, 1, 2, 3].map(c => {
    const a = fromHalf(data[(j * width + i) * 4 + c]), b = fromHalf(data[(j * width + x1) * 4 + c]);
    const d = fromHalf(data[(y1 * width + i) * 4 + c]), e = fromHalf(data[(y1 * width + x1) * 4 + c]);
    return (a + (b - a) * tx) * (1 - ty) + (d + (e - d) * tx) * ty;
  });
}
