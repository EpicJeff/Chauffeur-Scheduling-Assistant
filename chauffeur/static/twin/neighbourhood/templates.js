import {outlineRects, roll} from './kit.js';
// Template plans (design revision 6). A style is its kit (palette, materials,
// opening styles) plus 3 to 5 ordinary chauffeur.twin.plan/2 plans traced
// from real houses. The neighbourhood only picks, stretches, mirrors and
// recolours them; buildTwin takes the plan with no special case.
// Frame: feet, street face y0 (the street is -Y), footprint centred on 0,0.

export const TEMPLATE_VERSION = 1;
export const TEMPLATE_CLASSES = ['rectangle', 'L', 'T', 'U'];
export const SOURCE_KINDS = ['osm', 'commons', 'government', 'plan_book', 'habs', 'owner'];
export const STRETCH_LIMIT = .25;   // each axis within ±25% of the authored size
export const AREA_TOLERANCE = .15;  // stretched footprint within ±15% of the map's
const EPS = 1e-6;

const signedArea = p => p.reduce((a, v, i) => a + v[0]*p[(i+1)%p.length][1] - v[1]*p[(i+1)%p.length][0], 0)/2;
const area = p => Math.abs(signedArea(p));
const bounds = p => [Math.min(...p.map(v=>v[0])), Math.min(...p.map(v=>v[1])), Math.max(...p.map(v=>v[0])), Math.max(...p.map(v=>v[1]))];
const num = v => typeof v === 'number' && Number.isFinite(v);
const point = v => Array.isArray(v) && v.length === 2 && v.every(num);

// The template's footprint: the outline of its ground level.
export function templateFootprint(t) {
  const b = t?.plan?.buildings?.[0], level = b?.levels?.find(l => Math.abs(l.elevation||0) < EPS) || b?.levels?.[0];
  return level?.outline || null;
}

// Rectangle, L, T or U from a front-aligned outline, by its inside (concave)
// corners after dropping points within 1 ft of a straight run: none, one, or
// two. A U's two sit at the ends of the notch floor, so they share an edge; a
// T's do not. null when the outline is not rectilinear or has more corners.
export function outlineClass(outline) {
  if (!outlineRects(outline)) return null;
  const p = outline.map(v => [...v]);
  if (p.length > 1 && p[0].every((n, k) => Math.abs(n - p.at(-1)[k]) < EPS)) p.pop();
  for (let changed = true; changed && p.length > 4;) {
    changed = false;
    for (let i = 0; i < p.length; i++) {
      const a = p[(i+p.length-1)%p.length], v = p[i], b = p[(i+1)%p.length], len = Math.hypot(b[0]-a[0], b[1]-a[1]);
      if (len && Math.abs((b[0]-a[0])*(v[1]-a[1]) - (b[1]-a[1])*(v[0]-a[0]))/len <= 1) { p.splice(i, 1); changed = true; break; }
    }
  }
  const sign = Math.sign(signedArea(p)), inner = p.flatMap((v, i) => {
    const a = p[(i+p.length-1)%p.length], b = p[(i+1)%p.length];
    return sign*((v[0]-a[0])*(b[1]-v[1]) - (v[1]-a[1])*(b[0]-v[0])) < 0 ? [i] : [];
  });
  if (inner.length === 0) return 'rectangle';
  if (inner.length === 1) return 'L';
  if (inner.length !== 2) return null;
  return Math.abs(inner[0] - inner[1]) === 1 || Math.abs(inner[0] - inner[1]) === p.length - 1 ? 'U' : 'T';
}

export function templateProblems(t) {
  const errors = [], bad = m => errors.push(m);
  if (!t || typeof t !== 'object') return ['template'];
  if (t.version !== TEMPLATE_VERSION) bad('version');
  if (typeof t.id !== 'string' || !/^[a-z0-9_-]{1,48}$/.test(t.id)) bad('id');
  if (!TEMPLATE_CLASSES.includes(t.class)) bad('class');
  const s = t.source;
  if (!s || !SOURCE_KINDS.includes(s.kind) || typeof s.licence !== 'string' || !s.licence
    || (s.kind !== 'owner' && (typeof s.url !== 'string' || !/^https:\/\//.test(s.url)))
    || !Number.isInteger(s.era) || s.era < 1880 || s.era > 2035) bad('source');
  const plan = t.plan;
  if (plan?.schema !== 'chauffeur.twin.plan/2' || plan.units !== 'ft' || plan.buildings?.length !== 1) bad('plan');
  const foot = templateFootprint(t);
  if (!Array.isArray(foot) || foot.length < 4 || !foot.every(point)) { bad('footprint'); return errors; }
  const [x0, y0, x1, y1] = bounds(foot);
  if (Math.abs(x0 + x1) > .5 || Math.abs(y0 + y1) > .5) bad('footprint centre');
  if (!num(t.frontage_ft) || Math.abs(t.frontage_ft - (x1 - x0)) > .5) bad('frontage_ft');
  if (!num(t.depth_ft) || Math.abs(t.depth_ft - (y1 - y0)) > .5) bad('depth_ft');
  if (outlineClass(foot) !== t.class) bad('class does not match footprint');
  for (const axis of ['x', 'y']) {
    const lines = t.stretch?.[axis], [lo, hi] = axis === 'x' ? [x0, x1] : [y0, y1];
    if (!Array.isArray(lines) || lines.length < 1 || lines.length > 4 || !lines.every(num)
      || lines.some(v => v <= lo + 1 || v >= hi - 1) || new Set(lines).size !== lines.length) bad('stretch.' + axis);
  }
  const ids = new Set(Object.values(plan.buildings[0]).filter(Array.isArray).flat().map(r => r?.id).filter(Boolean));
  if (!Array.isArray(t.optional) || t.optional.some(o => typeof o?.id !== 'string' || !num(o.chance) || o.chance < 0 || o.chance > 1
    || !Array.isArray(o.records) || !o.records.length || o.records.some(id => !ids.has(id)))) bad('optional');
  return errors;
}

// One coordinate after stretching one axis: the total change is shared
// equally by the lines, and a value moves by the share of every line it lies
// beyond. Lines sit in blank wall (no opening, dormer, chimney, porch or roof
// edge crosses them; stretchPlan's test checks this), so sizes never change.
export function stretchValue(v, lines, total) {
  const share = total / lines.length;
  return v + lines.reduce((n, line) => n + (v > line + EPS ? share : 0), 0) - total / 2;
}
export function stretchPoints(points, stretch, [dx, dy]) {
  return points.map(([x, y]) => [stretchValue(x, stretch.x, dx), stretchValue(y, stretch.y, dy)]);
}

// Choose a template for a front-aligned map outline: same class first (any
// class when none fits), stretch within ±25% per axis, stretched footprint
// area within ±15% of the map's. Deterministic per key; null when none fits.
export function pickTemplate(templates, outline, key) {
  const [x0, y0, x1, y1] = bounds(outline), want = [x1 - x0, y1 - y0], target = area(outline), cls = outlineClass(outline) || 'rectangle';
  const fits = templates.flatMap(t => {
    const delta = [want[0] - t.frontage_ft, want[1] - t.depth_ft];
    if (delta.some((d, i) => Math.abs(d) > STRETCH_LIMIT * [t.frontage_ft, t.depth_ft][i] + EPS)) return [];
    const stretched = area(stretchPoints(templateFootprint(t), t.stretch, delta));
    return Math.abs(stretched - target) <= AREA_TOLERANCE * target + EPS ? [{template: t, delta, stretched}] : [];
  });
  const same = fits.filter(f => f.template.class === cls), pool = same.length ? same : fits;
  if (!pool.length) return null;
  pool.sort((a, b) => a.template.id.localeCompare(b.template.id));
  const f = pool[Math.floor(roll(`${key}|template`) * pool.length)];
  return {id: f.template.id, delta: f.delta, classMatch: f.template.class === cls, areaError: f.stretched / target - 1};
}

// stretchPlan(plan, stretch, [dx, dy]) -> a new plan with every coordinate of
// the one building stretched (task 36). Walls, footprints, level outlines,
// opening `at` re-measured from the moved wall start, roof section rects and
// dormer_of, porches and their columns and stairs, chimneys, fixtures, lights.
// Unknown coordinate fields throw, so a new editor record is never left behind.
export function stretchPlan() { throw new Error('stretchPlan: task 36'); }
