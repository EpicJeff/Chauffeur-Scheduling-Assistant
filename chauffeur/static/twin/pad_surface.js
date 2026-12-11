// Sloped pad surface, mirrored by services/twin_pad_surface.py.
// A corner's height is pad.height + pad.rise_ft[i]; its blend is pad.blends[i]
// or pad.blend. Inside the outline, mean-value coordinates (Hormann-Floater)
// interpolate the corners: exact at each corner, linear along each edge,
// smooth inside, valid for concave outlines and either winding.
// Lot feet throughout; a pad without rise_ft/blends is exactly today's flat pad.

const EPS = 1e-9;

// Validate and normalize optional corner arrays, mirrored by slope_error.
export function padSlopeError(pad) {
  const n = pad.polygon.length;
  if ('rise_ft' in pad) {
    const rise = pad.rise_ft;
    if (!Array.isArray(rise) || rise.length !== n || !rise.every(Number.isFinite))
      return 'Give a height for every pad corner.';
    if (rise.some(v => v < -50 || v > 50 || pad.height + v < -50 || pad.height + v > 50))
      return 'Choose pad corner heights and rises from -50 to 50 feet.';
    if (!rise.some(v => v)) delete pad.rise_ft;
  }
  if ('blends' in pad) {
    const blends = pad.blends;
    if (!Array.isArray(blends) || blends.length !== n || !blends.every(Number.isFinite))
      return 'Give a blend for every pad corner.';
    if (blends.some(v => v < 0 || v > 50)) return 'Choose pad corner blends from 0 to 50 feet.';
  }
  return null;
}

export const padSloped = pad => Array.isArray(pad?.rise_ft) && pad.rise_ft.some(r => r);
export const padCornerHeight = (pad, i) => pad.height + (pad.rise_ft?.[i] || 0);
export const padCornerBlend = (pad, i) => pad.blends?.[i] ?? pad.blend ?? 6;

// Height and blend at parameter t (0..1) along edge i (corner i to corner i+1).
export function padEdgeAt(pad, i, t) {
  const j = (i + 1) % pad.polygon.length;
  const h0 = padCornerHeight(pad, i), h1 = padCornerHeight(pad, j);
  const b0 = padCornerBlend(pad, i), b1 = padCornerBlend(pad, j);
  return { height: h0 + (h1 - h0) * t, blend: b0 + (b1 - b0) * t };
}

// The widest blend of any corner: the reach of the pad's slope band.
export function padMaxBlend(pad) {
  if (!Array.isArray(pad.blends)) return pad.blend ?? 6;
  let most = 0;
  for (let i = 0; i < pad.polygon.length; i++) most = Math.max(most, padCornerBlend(pad, i));
  return most;
}

// Lowest and highest corner heights, [low, high].
export function padHeightRange(pad) {
  if (!padSloped(pad)) return [pad.height, pad.height];
  let low = Infinity, high = -Infinity;
  for (let i = 0; i < pad.polygon.length; i++) {
    const h = padCornerHeight(pad, i); if (h < low) low = h; if (h > high) high = h;
  }
  return [low, high];
}

// Pad top at a point inside or on the outline. Outside the outline the value
// is the smooth extension of the same weights; callers use it inside only.
export function padSurfaceAt(pad, x, y) {
  if (!padSloped(pad)) return pad.height;
  const poly = pad.polygon, n = poly.length;
  const sx = new Array(n), sy = new Array(n), r = new Array(n);
  for (let i = 0; i < n; i++) {
    sx[i] = poly[i][0] - x; sy[i] = poly[i][1] - y; r[i] = Math.hypot(sx[i], sy[i]);
    if (r[i] < EPS) return padCornerHeight(pad, i);
  }
  const t = new Array(n);
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n, area = sx[i] * sy[j] - sy[i] * sx[j], dot = sx[i] * sx[j] + sy[i] * sy[j];
    if (Math.abs(area) < EPS * r[i] * r[j]) {
      if (dot < 0) return padEdgeAt(pad, i, r[i] / (r[i] + r[j])).height;
      t[i] = 0; continue;
    }
    t[i] = (r[i] * r[j] - dot) / area;
  }
  let sum = 0, weighted = 0;
  for (let i = 0; i < n; i++) {
    const w = (t[(i + n - 1) % n] + t[i]) / r[i];
    sum += w; weighted += w * padCornerHeight(pad, i);
  }
  return weighted / sum;
}
