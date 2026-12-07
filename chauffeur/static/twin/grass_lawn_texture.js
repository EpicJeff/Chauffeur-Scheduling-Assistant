import { DataTexture, RGBAFormat, HalfFloatType, LinearFilter, ClampToEdgeWrapping } from 'three';
import { grassCovers, prepared, contains, SKIRT, PAVER_ROOT_MARGIN } from './yard_grass.js';
import { groundAt } from './twin_ground.js';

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
    if (candidates.some(other => contains(other, px, py))) return;
    qx[k] = sx; qy[k] = sy; squared[k] = d;
  };
  for (const p of covers) {
    let [i0, j0, i1, j1] = bounds(p.x0, p.y0, p.x1, p.y1);
    for (let j = j0; j <= j1; j++) {
      const y = origin[1] + (j + .5) * texel;
      for (let i = i0; i <= i1; i++) if (contains(p, origin[0] + (i + .5) * texel, y)) mask[j * width + i] = 1;
    }
    const edges = p.rectangle ? [[p.x0,p.y0,p.x1,p.y0],[p.x1,p.y0,p.x1,p.y1],
      [p.x1,p.y1,p.x0,p.y1],[p.x0,p.y1,p.x0,p.y0]] :
      Array.from({ length: p.len }, (_, i) => [p.ax[i],p.ay[i],p.bx[i],p.by[i]]);
    const reach = band + (p.rectangle ? 0 : Math.max(0, p.margin));
    for (const [ax, ay, bx, by] of edges) {
      [i0, j0, i1, j1] = bounds(Math.min(ax,bx)-reach, Math.min(ay,by)-reach, Math.max(ax,bx)+reach, Math.max(ay,by)+reach);
      const dx = bx - ax, dy = by - ay, lengthSq = dx * dx + dy * dy || 1;
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
        // A diagonal segment's bounding box includes a large polygon interior.
        // Screen it before computing an exact polygon contour: only the actual
        // edge band needs that work.
        if (!p.rectangle) {
          const x = origin[0] + (i + .5) * texel - ax, y = origin[1] + (j + .5) * texel - ay;
          const t = Math.max(0, Math.min(1, (x * dx + y * dy) / lengthSq));
          if ((x - t * dx) ** 2 + (y - t * dy) ** 2 > reach * reach) continue;
        }
        seed(p, i, j, band);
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
  const relax = (k, other, x, y) => {
    const dx = x - qx[other], dy = y - qy[other], d = dx * dx + dy * dy;
    if (d < squared[k]) { squared[k] = d; qx[k] = qx[other]; qy[k] = qy[other]; }
  };
  for (let j = 0; j < height; j++) {
    for (let i = 0; i < width; i++) {
      const k = j * width + i;
      if (i) relax(k, k - 1, i, j);
      if (j) {
        relax(k, k - width, i, j);
        if (i) relax(k, k - width - 1, i, j);
        if (i + 1 < width) relax(k, k - width + 1, i, j);
      }
    }
    for (let i = width - 2; i >= 0; i--) relax(j * width + i, j * width + i + 1, i, j);
  }
  for (let j = height - 1; j >= 0; j--) {
    for (let i = width - 1; i >= 0; i--) {
      const k = j * width + i;
      if (i + 1 < width) relax(k, k + 1, i, j);
      if (j + 1 < height) {
        relax(k, k + width, i, j);
        if (i) relax(k, k + width - 1, i, j);
        if (i + 1 < width) relax(k, k + width + 1, i, j);
      }
    }
    for (let i = 1; i < width; i++) relax(j * width + i, j * width + i - 1, i, j);
  }
  for (let k = 0; k < n; k++) squared[k] = Math.sqrt(squared[k]) * texel * (mask[k] ? -1 : 1);
  return squared;
}

/** Plan feet, rows increasing north. Pure data; does not modify the plan. */
export function rasterLawn(plan, { cover = null, hiddenPads = [], reachSpread = 1 } = {}) {
  const start = performance.now(), timings = {}, polygon = plan?.site?.lot;
  if (!polygon || polygon.length < 3) throw new TypeError('rasterLawn requires a lot polygon');
  const lot = prepared(polygon, 0), span = Math.max(lot.x1 - lot.x0, lot.y1 - lot.y0) + 2 * SKIRT;
  // Solve texel >= (span + 2*texel)/MAX, including one extra texel on each side.
  const texel = Math.max(LAWN_TEXEL_FT, span / (LAWN_TEXTURE_MAX - 2));
  const origin = [lot.x0 - SKIRT - texel, lot.y0 - SKIRT - texel];
  const width = Math.min(LAWN_TEXTURE_MAX, Math.ceil((lot.x1 - lot.x0 + 2 * SKIRT) / texel + 2));
  const height = Math.min(LAWN_TEXTURE_MAX, Math.ceil((lot.y1 - lot.y0 + 2 * SKIRT) / texel + 2));
  const n = width * height, hidden = new Set(hiddenPads);
  const raw = grassCovers(plan).concat((plan.site.terraces || []).filter(p => hidden.has(p.id) && p.polygon?.length >= 3).map(p => ({ polygon: p.polygon, margin: 0 })));
  const covers = raw.map(p => {
    const c = prepared(p.polygon, p.margin + (p.paver ? PAVER_ROOT_MARGIN : p.reach ? .24 * (reachSpread - 1) : 0));
    c.winding = Math.sign(p.polygon.reduce((sum, a, i) => {
      const b = p.polygon[(i + 1) % p.polygon.length]; return sum + a[0] * b[1] - a[1] * b[0];
    }, 0));
    return c;
  });
  const r = rasterDistance(covers, width, height, origin, texel);
  timings.r = performance.now() - start;
  let tick = performance.now();
  const g = new Float32Array(n), b = new Float32Array(n), a = new Float32Array(n);
  const pads = (plan.site.terraces || []).map(p => ({ ...prepared(p.polygon, Math.max(1e-6, p.blend ?? 6)),
    pad: p, plain: !p.edges?.some(e => e?.edge === 'sharp') }));
  const groundBins = spatial(pads, origin, width, height, texel);
  // A tiny plan per occupied bin reuses groundAt verbatim, without scanning
  // all terraces (or recomputing their boxes) over the rest of the lot.
  const groundPlans = new Map();
  const visited = pads.length > 1 ? new Uint8Array(n) : null;
  for (const bounds of pads) {
    const i0 = Math.max(0, Math.ceil((bounds.x0 - origin[0]) / texel - .5));
    const i1 = Math.min(width - 1, Math.floor((bounds.x1 - origin[0]) / texel - .5));
    const j0 = Math.max(0, Math.ceil((bounds.y0 - origin[1]) / texel - .5));
    const j1 = Math.min(height - 1, Math.floor((bounds.y1 - origin[1]) / texel - .5));
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
      const k = j * width + i;
      if (visited?.[k]) continue;
      if (visited) visited[k] = 1;
      const x = origin[0] + (i + .5) * texel, y = origin[1] + (j + .5) * texel, list = groundBins(x, y);
      if (list.length === 1 && list[0].rectangle) {
        const p = list[0], blend = p.pad.blend ?? 6, margin = p.margin;
        const d = Math.hypot(Math.max(p.x0 + margin - x, 0, x - p.x1 + margin),
          Math.max(p.y0 + margin - y, 0, y - p.y1 + margin));
        if (!d) { g[k] = p.pad.height; continue; }
        if (p.plain) { g[k] = blend > 0 && d < blend ? p.pad.height * smooth(1 - d / blend) : 0; continue; }
      }
      let local = groundPlans.get(list);
      if (!local) { local = { site: { terraces: list.map(p => p.pad) } }; groundPlans.set(list, local); }
      g[k] = groundAt(local, x, y);
    }
  }
  timings.g = performance.now() - tick; tick = performance.now();
  b.fill(1);
  if (cover) {
    let i0 = 0, j0 = 0, i1 = width - 1, j1 = height - 1;
    if (cover.bounds) {
      const bounds = cover.bounds;
      // createSkyCover uses infinite bounds for an empty scene. Otherwise
      // open() is identically 1 beyond this world-metre box plus its .6 m rim.
      if (!Number.isFinite(bounds.x0)) i1 = -1;
      else {
        i0 = Math.max(0, Math.ceil(((bounds.x0 - .6) / FT - origin[0]) / texel - .5));
        i1 = Math.min(width - 1, Math.floor(((bounds.x1 + .6) / FT - origin[0]) / texel - .5));
        j0 = Math.max(0, Math.ceil((-(bounds.z1 + .6) / FT - origin[1]) / texel - .5));
        j1 = Math.min(height - 1, Math.floor((-(bounds.z0 - .6) / FT - origin[1]) / texel - .5));
      }
    }
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
      const k = j * width + i, x = origin[0] + (i + .5) * texel, y = origin[1] + (j + .5) * texel;
      // writeWeatherOpen samples the instance root, .04 ft below ground, after
      // yard's feet-to-metres transform. open includes both roof and slab cover.
      b[k] = cover.open(x * FT, (g[k] - .04) * FT, -y * FT);
    }
  }
  timings.b = performance.now() - tick; tick = performance.now();
  const scratch = new Float64Array(5);
  for (let j = 0; j < height; j++) for (let i = 0; i < width; i++) {
    const x = origin[0] + (i + .5) * texel, y = origin[1] + (j + .5) * texel, k = j * width + i;
    if (lot.rectangle ? x >= lot.x0 && x <= lot.x1 && y >= lot.y0 && y <= lot.y1 : contains(lot, x, y, false)) { a[k] = 1; continue; }
    contour(lot, x, y, scratch);
    const d = scratch[0];
    a[k] = d >= SKIRT ? 0 : .35 + .65 * smooth(1 - d / SKIRT);
  }
  timings.a = performance.now() - tick; tick = performance.now();
  const data = new Uint16Array(n * 4);
  for (let k = 0; k < n; k++) {
    data[k * 4] = toHalf(r[k]); data[k * 4 + 1] = toHalf(g[k]);
    data[k * 4 + 2] = toHalf(b[k]); data[k * 4 + 3] = toHalf(a[k]);
  }
  timings.pack = performance.now() - tick;
  return { width, height, origin, texel, data, ms: performance.now() - start, timings };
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
