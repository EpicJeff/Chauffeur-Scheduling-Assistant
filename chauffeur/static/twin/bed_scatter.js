// Deterministic plan-feet scatter. Geometry and random streams have no renderer dependencies.
import table from './plant_mix_fields.js';

const mixDefaults = Object.fromEntries(table.mix_fields.map(f => [f.path, f.default]));
const rowDefaults = Object.fromEntries(table.row_fields.map(f => [f.path, f.default]));
const PLANT_LIMIT = 2000;
const CELL_LIMIT = 400000;
const GRID_STEP = 0.25;
const TAU = 2 * Math.PI;

function hash(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  h ^= h >>> 16;
  h = Math.imul(h, 0x7feb352d);
  h ^= h >>> 15;
  h = Math.imul(h, 0x846ca68b);
  return (h ^ (h >>> 16)) >>> 0;
}

function random(seed) {
  return () => {
    let t = seed += 0x6d2b79f5;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
function edgeDistance(p, polygon) {
  let closest = Infinity;
  for (let i = 0; i < polygon.length; i++) {
    const a = polygon[i], b = polygon[(i + 1) % polygon.length];
    const dx = b[0] - a[0], dy = b[1] - a[1];
    const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1)));
    closest = Math.min(closest, Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy));
  }
  return closest;
}

function inside(p, polygon) {
  let hit = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const a = polygon[i], b = polygon[j];
    if ((a[1] > p[1]) !== (b[1] > p[1]) &&
        p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) hit = !hit;
  }
  return hit || edgeDistance(p, polygon) === 0;
}

function allowed(row, outlineDistance) {
  return row.place === 'anywhere' || (row.place === 'edge'
    ? outlineDistance <= row.edge_band_ft : outlineDistance > row.edge_band_ft);
}

/** Generation depends only on outline, inset, mix, seed, fill and static polygon
 * blockers. Holes, pins and circles (hand plantings, devices, ground fixtures)
 * are applied as a post-filter after sampling and before fill thinning, so one
 * hand edit never reshuffles or renumbers other generated plants. Pins retain
 * their authored pose and are appended after generation, unaffected by fill.
 */
export function scatterBed(bed, mix, {blockers = [], circles = []} = {}) {
  const settings = {...mixDefaults, ...mix, ...(bed.plants?.fill !== undefined ? {fill:bed.plants.fill} : {})};
  const rows = (mix?.rows || []).map(row => ({...rowDefaults, ...row}));
  const byId = new Map(rows.map(row => [row.id, row]));
  const seed = bed.plants?.seed ?? 1;
  const prefix = `${bed.id}|${seed}`;
  const rng = random(hash(prefix));
  const streams = new Map(rows.map(row => [row.id, random(hash(`${prefix}|${row.id}`))]));
  const counts = new Map(rows.map(row => [row.id, 0]));
  const occupied = new Map();
  const generated = [];
  const pins = [];
  const footprint = (size, row) => Math.max(size[0], size[1]) / 2 * (row?.spacing ?? rowDefaults.spacing);
  const physicalRadius = size => Math.max(size[0], size[1]) / 2;
  // A diameter-sized spatial hash keeps every possible generated overlap in the
  // nine neighbouring buckets. Pins and circles are post-filtered, not hashed.
  const cellSize = Math.max(0.5, ...rows.map(row => Math.max(row.width_ft[1], row.depth_ft[1]) * row.spacing));
  function occupy(at, r) {
    const key = `${Math.floor(at[0] / cellSize)},${Math.floor(at[1] / cellSize)}`;
    if (!occupied.has(key)) occupied.set(key, []);
    occupied.get(key).push({at, r});
  }
  function collides(p, r) {
    const x = Math.floor(p[0] / cellSize), y = Math.floor(p[1] / cellSize);
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
      for (const other of occupied.get(`${x + dx},${y + dy}`) || []) {
        if (distance(p, other.at) + 1e-10 < r + other.r) return true;
      }
    }
    return false;
  }
  const pinFroms = [];
  for (const [index, pin] of (bed.plants?.pins || []).entries()) {
    if (rows.length && !byId.has(pin.row)) continue;
    if (Array.isArray(pin.from) && pin.from.length === 3) pinFroms.push(pin.from);
    pins.push({key: `pin:${index}`, row: pin.row, at: [...pin.at], size: [...pin.size],
      rotation: pin.rotation, seed: pin.seed, pinned: true});
  }
  const holes = [...(bed.plants?.holes || []), ...pinFroms];
  const finish = truncated => {
    const kept = generated
      .filter(p => !holes.some(h => distance(p.at, h) < h[2])
        && !pins.some(pin => distance(p.at, pin.at) + 1e-10 < physicalRadius(p.size) + physicalRadius(pin.size))
        && !circles.some(c => distance(p.at, c.at) < c.r))
      .filter(p => hash(`${p.key}|${seed}`) / 4294967296 < settings.fill);
    return {plants: [...kept, ...pins].sort((a, b) => a.key < b.key ? -1 : a.key > b.key ? 1 : 0), truncated};
  };
  const polygon = bed.polygon || [];
  if (polygon.length < 3 || !rows.some(row => row.weight > 0)) return finish(false);
  const xs = polygon.map(p => p[0]), ys = polygon.map(p => p[1]);
  const xmin = Math.min(...xs), ymin = Math.min(...ys);
  const width = Math.max(...xs) - xmin, depth = Math.max(...ys) - ymin;
  if (!(width > 0 && depth > 0)) return finish(false);
  if (width < 2 * settings.inset_ft || depth < 2 * settings.inset_ft) return finish(false);
  const inBed = p => inside(p, polygon) && edgeDistance(p, polygon) >= settings.inset_ft;
  const clear = (p, r) =>
    !blockers.some(poly => inside(p, poly) || edgeDistance(p, poly) < r) &&
    !collides(p, r);
  function clump(at) {
    const band = edgeDistance(at, polygon);
    const choices = rows.filter(row => row.weight > 0 && allowed(row, band));
    if (!choices.length) return;
    let pick = rng() * choices.reduce((sum, row) => sum + row.weight, 0);
    const row = choices.find(row => (pick -= row.weight) < 0) || choices[choices.length - 1];
    const draw = streams.get(row.id);
    const count = row.clump[0] + Math.floor(draw() * (row.clump[1] - row.clump[0] + 1));
    let anchor = null;
    for (let index = 0; index < count; index++) {
      if (generated.length >= PLANT_LIMIT) return;
      const t = draw();
      const lerp = (range, value) => range[0] + value * (range[1] - range[0]);
      const size = [lerp(row.width_ft, t), lerp(row.depth_ft, row.keep_proportions ? t : draw()),
        lerp(row.height_ft, row.keep_proportions ? t : draw())];
      const r = footprint(size, row);
      let point = at;
      if (anchor) {
        const angle = draw() * TAU;
        const ring = (anchor.r + r) * (1 + 2 * row.clump_spread * draw());
        point = [anchor.at[0] + Math.cos(angle) * ring, anchor.at[1] + Math.sin(angle) * ring];
      }
      const rotation = draw() * 360;
      const plantSeed = Math.floor(draw() * 2147483648);
      // Rejected seeds cannot spawn orphaned rings. Other members still refer
      // to the original, accepted seed and use only this row's random stream.
      if (!inBed(point) || !allowed(row, edgeDistance(point, polygon)) || !clear(point, r)) {
        if (index === 0) return;
        continue;
      }
      anchor ||= {at: point, r};
      const n = counts.get(row.id);
      counts.set(row.id, n + 1);
      generated.push({key: `${row.id}:${n}`, row: row.id, at: [...point], size,
        rotation: row.random_facing ? rotation : 0, seed: plantSeed});
      occupy(point, r);
    }
  }
  // Fixed jittered cells and their order depend only on bed geometry/id/seed.
  // Stratify the bounded sample across the entire grid, including far edges.
  // Geometry/id/seed alone determine the cells and their order, never the mix.
  const nx = Math.ceil(width / GRID_STEP), ny = Math.ceil(depth / GRID_STEP);
  const total = nx * ny;
  const columns = total <= CELL_LIMIT ? nx : Math.min(nx, CELL_LIMIT, Math.max(1, Math.floor(Math.sqrt(CELL_LIMIT * nx / ny))));
  const rowsToVisit = total <= CELL_LIMIT ? ny : Math.min(ny, Math.floor(CELL_LIMIT / columns));
  const length = columns * rowsToVisit;
  const cells = Array.from({length}, (_, i) => {
    const ix = Math.floor((i % columns + 0.5) * nx / columns);
    const iy = Math.floor((Math.floor(i / columns) + 0.5) * ny / rowsToVisit);
    return {ix, iy, order: hash(`${prefix}|${ix}|${iy}|order`)};
  });
  cells.sort((a, b) => a.order - b.order || a.iy - b.iy || a.ix - b.ix);
  for (const {ix, iy} of cells) {
    if (generated.length >= PLANT_LIMIT) return finish(true);
    const jitter = random(hash(`${prefix}|${ix}|${iy}`));
    const point = [xmin + (ix + jitter()) * GRID_STEP, ymin + (iy + jitter()) * GRID_STEP];
    // Always consume the bed's row choice for an interior candidate, even if
    // its chosen seed collides. Row B's occupancy must not steer row A's draws.
    if (inBed(point)) clump(point);
  }
  return finish(generated.length >= PLANT_LIMIT || total > CELL_LIMIT);
}
