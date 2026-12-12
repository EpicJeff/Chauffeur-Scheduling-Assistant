// The placed neighbourhood: what GET api/house/twin/neighbourhood returns and
// every neighbourhood builder reads. Plan feet (x east of the plan origin along
// the street, y toward the lot; three's z = -y). Heights are feet above datum 0,
// the map's ground at the home footprint. services/twin_neighbourhood.py writes it.
export const NEIGHBOURHOOD_VERSION = 1;
export const STATUSES = ['ready', 'fetching', 'none', 'unavailable'];
export const ROAD_CLASSES = ['street', 'street_limited', 'tertiary', 'secondary', 'primary'];
export const ROOFS = ['gable', 'hip', 'flat'];
export const COVER_KINDS = ['grass', 'park', 'scrub', 'crop', 'wood', 'water'];
export const MISSING = ['elevation', 'land_cover', 'footprints'];
export const GROUND_NODATA = -32768;
// Outside the yard's sampled rectangle the ground eases from the yard's own
// edge height to the map's height over this distance.
export const BLEND_FT = 30;

const finite = v => typeof v === 'number' && Number.isFinite(v);
const point = p => Array.isArray(p) && p.length === 2 && p.every(finite);
const ring = (r, min) => Array.isArray(r) && r.length >= min && r.every(point);

// Older kept maps have no refresh envelope. Reading the default never mutates them.
export function refreshState(data) {
  return data?.refresh ?? {running:false,error:null,at:null};
}

// Returns a list of problems; empty means the payload honours the contract.
export function validateNeighbourhood(data) {
  const errors = [], bad = message => errors.push(message);
  if (!data || typeof data !== 'object') return ['not an object'];
  if (data.refresh !== undefined) {
    const r=data.refresh;
    if (!r || typeof r.running !== 'boolean' || !(r.error===null || typeof r.error==='string')
        || !(r.at===null || typeof r.at==='string')) bad('refresh');
  }
  if (!STATUSES.includes(data.status)) bad('status');
  if (data.status !== 'ready') {
    if (data.reason != null && typeof data.reason !== 'string') bad('reason');
    return errors;
  }
  if (data.version !== NEIGHBOURHOOD_VERSION) bad('version');
  if (typeof data.stamp !== 'string' || !data.stamp) bad('stamp');
  if (typeof data.fetched_at !== 'string') bad('fetched_at');
  if (!Array.isArray(data.missing) || data.missing.some(m => !MISSING.includes(m))) bad('missing');
  if (!finite(data.radius_ft) || data.radius_ft <= 0) bad('radius_ft');
  const f = data.frame || {};
  if (!finite(f.bearing_deg) || !['map', 'dial', 'default'].includes(f.bearing_source)
      || !['footprint', 'geocode'].includes(f.anchor) || !point(f.shift_ft)) bad('frame');
  const g = data.ground;
  if (g !== null) {
    if (!g || !point(g.origin) || !(g.step_ft > 0) || !Number.isInteger(g.cols) || !Number.isInteger(g.rows)
        || g.cols < 2 || g.rows < 2 || typeof g.heights_b64 !== 'string') bad('ground');
    else if (decodeHeights(g.heights_b64).length !== g.cols * g.rows) bad('ground size');
  } else if (!data.missing.includes('elevation')) bad('ground missing but not reported');
  for (const [i, r] of (Array.isArray(data.roads) ? data.roads : (bad('roads'), [])).entries())
    if (!ROAD_CLASSES.includes(r?.cls) || !(r.width_ft > 0) || !ring(r.points, 2) || typeof r.id !== 'string') bad('road ' + i);
  for (const [i, h] of (Array.isArray(data.houses) ? data.houses : (bad('houses'), [])).entries())
    if (typeof h?.id !== 'string' || !ring(h.outline, 3) || !(h.height_ft > 0) || !['map', 'estimate'].includes(h.height_source)
        || !ROOFS.includes(h.roof) || !(h.ridge_deg === null || finite(h.ridge_deg)) || typeof h.estimated !== 'boolean'
        || !finite(h.tone) || h.tone < 0 || h.tone > 1) bad('house ' + i);
  for (const [i, c] of (Array.isArray(data.cover) ? data.cover : (bad('cover'), [])).entries())
    if (!COVER_KINDS.includes(c?.kind) || !Array.isArray(c.rings) || !c.rings.length || !c.rings.every(r => ring(r, 3))) bad('cover ' + i);
  return errors;
}

// Little-endian Int16, tenths of a foot, row-major from origin (+x across a row, +y down rows).
export function decodeHeights(b64) {
  const bytes = typeof atob === 'function' ? Uint8Array.from(atob(b64), c => c.charCodeAt(0))
    : Uint8Array.from(Buffer.from(b64, 'base64'));
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), out = new Float32Array(bytes.length >> 1);
  for (let i = 0; i < out.length; i++) {
    const v = view.getInt16(i * 2, true);
    out[i] = v === GROUND_NODATA ? NaN : v / 10;
  }
  return out;
}

// Bilinear map height in feet at plan (x, y); NaN off the grid or on no-data.
export function groundSampler(ground) {
  if (!ground) return () => NaN;
  const heights = decodeHeights(ground.heights_b64), { cols, rows, step_ft: step } = ground, [x0, y0] = ground.origin;
  return (x, y) => {
    const u = (x - x0) / step, v = (y - y0) / step;
    if (!(u >= 0 && v >= 0 && u <= cols - 1 && v <= rows - 1)) return NaN;
    const i = Math.min(Math.floor(u), cols - 2), j = Math.min(Math.floor(v), rows - 2), fu = u - i, fv = v - j;
    // A zero-weight corner never contributes, so no-data only poisons its own cells.
    const at = (a, b, w) => w ? heights[(j + b) * cols + i + a] * w : 0;
    return at(0, 0, (1 - fu) * (1 - fv)) + at(1, 0, fu * (1 - fv)) + at(0, 1, (1 - fu) * fv) + at(1, 1, fu * fv);
  };
}

// The one off-lot height rule. rect = [x0, y0, x1, y1], the yard's sampled
// rectangle in plan feet; edgeHeight(x, y) is the yard's ground (groundAt) at a
// point on that rectangle's edge. Inside the rectangle the yard owns the ground.
export function blendedHeight(mapHeight, rect, edgeHeight, x, y) {
  const cx = Math.max(rect[0], Math.min(rect[2], x)), cy = Math.max(rect[1], Math.min(rect[3], y));
  const d = Math.hypot(x - cx, y - cy), edge = edgeHeight(cx, cy);
  const map = mapHeight(x, y);
  if (!Number.isFinite(map)) return edge;
  const t = Math.max(0, Math.min(1, d / BLEND_FT)), s = t * t * (3 - 2 * t);
  return edge + (map - edge) * s;
}
