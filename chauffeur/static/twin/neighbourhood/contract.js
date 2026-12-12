// The placed neighbourhood: what GET api/house/twin/neighbourhood returns and
// every neighbourhood builder reads. Plan feet (x east of the plan origin along
// the street, y toward the lot; three's z = -y). Heights are feet above datum 0,
// the map's ground at the home footprint. services/twin_neighbourhood.py writes it.
export const NEIGHBOURHOOD_VERSION = 2;
export const STATUSES = ['ready', 'fetching', 'none', 'unavailable'];
export const ROAD_CLASSES = ['street', 'street_limited', 'tertiary', 'secondary', 'primary'];
export const ROOF_KINDS = ['gable', 'hip', 'flat'];
export const OPENING_KINDS = ['window', 'door', 'garage'];
export const STYLE_SOURCES = ['vision', 'plan'];
// Version 2 houses are drawn in the twin's style. Each house has a local frame
// (plan = origin + rotate(angle_deg) * local) whose axes follow its outline, so
// roof sections are twin roof sections (twin_roof.js planes) in local feet.
// Openings sit on outline edges: edge i runs outline[i] -> outline[i+1], at_ft
// is the distance from outline[i] to the opening's centre, sill_ft is measured
// from the storey floor. Colours are sRGB '#rrggbb'. Shrubs [x, y, radius] and
// trees [x, y, height] are plan feet.
export const COVER_KINDS = ['grass', 'park', 'scrub', 'crop', 'wood', 'water'];
export const MISSING = ['elevation', 'land_cover', 'footprints'];
export const GROUND_NODATA = -32768;
// Outside the yard's sampled rectangle the ground eases from the yard's own
// edge height to the map's height over this distance.
export const BLEND_FT = 30;

const finite = v => typeof v === 'number' && Number.isFinite(v);
const point = p => Array.isArray(p) && p.length === 2 && p.every(finite);
const ring = (r, min) => Array.isArray(r) && r.length >= min && r.every(point);
const hex = v => typeof v === 'string' && /^#[0-9a-f]{6}$/i.test(v);
const id = v => typeof v === 'string' && v.length > 0;
const rect = r => Array.isArray(r) && r.length === 4 && r.every(finite) && r[2] > r[0] && r[3] > r[1];
const triples = list => Array.isArray(list) && list.every(t => Array.isArray(t) && t.length === 3 && t.every(finite) && t[2] > 0);

function sectionProblem(s) {
  if (!s || !ROOF_KINDS.includes(s.kind) || !rect(s.rect) || !(s.plate > 0) || !finite(s.overhang) || s.overhang < 0) return true;
  if (s.kind !== 'flat' && (!['x', 'y'].includes(s.ridge) || !(s.pitch > 0) || s.pitch > 24)) return true;
  if (s.ends !== undefined && (!s.ends || typeof s.ends !== 'object' || !Object.entries(s.ends).every(
    ([k, v]) => ['x0', 'x1', 'y0', 'y1'].includes(k) && ['gable', 'hip'].includes(v)))) return true;
  return false;
}

// One house: the names of its broken parts (empty when valid).
export function houseProblems(h) {
  const n = Array.isArray(h?.outline) ? h.outline.length : 0, edge = e => Number.isInteger(e) && e >= 0 && e < n;
  const bad = [];
  if (!id(h?.id) || !ring(h.outline, 3) || typeof h.estimated !== 'boolean' || !['map', 'estimate'].includes(h.height_source)) bad.push('shape');
  if (!h?.local || !point(h.local.origin) || !finite(h.local.angle_deg)) bad.push('local');
  if (!(h?.storeys >= 1 && h.storeys <= 4) || !(h.plate_ft > 0) || !(h.height_ft > 0)) bad.push('storeys');
  if (!Array.isArray(h?.sections) || !h.sections.length || h.sections.some(sectionProblem)) bad.push('sections');
  if (!edge(h?.front)) bad.push('front');
  if (!Array.isArray(h?.openings) || h.openings.some(o => !OPENING_KINDS.includes(o?.kind) || !edge(o.edge)
      || !finite(o.at_ft) || !(o.width_ft > 0) || !(o.height_ft > 0) || !finite(o.sill_ft) || o.sill_ft < 0
      || !Number.isInteger(o.storey) || o.storey < 0)) bad.push('openings');
  if (h?.stoop !== null && (!h?.stoop || !edge(h.stoop.edge) || !finite(h.stoop.at_ft)
      || !(h.stoop.width_ft > 0) || !(h.stoop.depth_ft > 0) || !(h.stoop.height_ft >= 0))) bad.push('stoop');
  const f = h?.finish;
  if (!f || !id(f.cladding) || !hex(f.wall) || !id(f.roof_material) || !hex(f.roof) || !hex(f.trim)) bad.push('finish');
  if (!triples(h?.shrubs) || !triples(h?.trees)) bad.push('planting');
  return bad;
}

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
  const st = data.style;
  if (!st || typeof st.name !== 'string' || !STYLE_SOURCES.includes(st.source) || !id(st.stamp)) bad('style');
  for (const [i, h] of (Array.isArray(data.houses) ? data.houses : (bad('houses'), [])).entries())
    if (houseProblems(h).length) bad('house ' + i);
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

// Local house feet -> plan feet.
export function housePoint(house, [x, y]) {
  const a = house.local.angle_deg * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), [ox, oy] = house.local.origin;
  return [ox + x * c - y * s, oy + x * s + y * c];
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
