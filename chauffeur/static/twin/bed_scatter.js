// Deterministic plan-feet scatter. Geometry and random streams have no renderer dependencies.
import table from './plant_mix_fields.js';

const mixDefaults = Object.fromEntries(table.mix_fields.map(f => [f.path, f.default]));
const rowDefaults = Object.fromEntries(table.row_fields.map(f => [f.path, f.default]));
const LIMIT = 4000;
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

/** Pins retain their authored pose, even when later edits put them in an obstacle.
 * Generated plants respect their footprints; fill thins only generated plants.
 */
export function scatterBed(bed, mix, {blockers = [], circles = []} = {}) {
  const settings = {...mixDefaults, ...mix};
  const rows = (mix?.rows || []).map(row => ({...rowDefaults, ...row}));
  const byId = new Map(rows.map(row => [row.id, row]));
  const seed = bed.plants?.seed ?? 1;
  const prefix = `${bed.id}|${seed}`;
  const rng = random(hash(prefix));
  const streams = new Map(rows.map(row => [row.id, random(hash(`${prefix}|${row.id}`))]));
  const counts = new Map(rows.map(row => [row.id, 0]));
  const occupied = circles.map(circle => ({at: circle.at, r: circle.r}));
  const plants = [];
  const footprint = (size, row) => Math.max(size[0], size[1]) / 2 * (row?.spacing ?? rowDefaults.spacing);
  for (const [index, pin] of (bed.plants?.pins || []).entries()) {
    plants.push({key: `pin:${index}`, row: pin.row, at: [...pin.at], size: [...pin.size],
      rotation: pin.rotation, seed: pin.seed, pinned: true});
    occupied.push({at: pin.at, r: footprint(pin.size, byId.get(pin.row))});
  }
  const finish = truncated => ({plants: plants.filter(p => p.pinned || hash(`${p.key}|${seed}`) / 4294967296 < settings.fill)
    .sort((a, b) => a.key < b.key ? -1 : a.key > b.key ? 1 : 0), truncated});
  const polygon = bed.polygon || [];
  if (polygon.length < 3 || !rows.some(row => row.weight > 0)) return finish(false);
  const xs = polygon.map(p => p[0]), ys = polygon.map(p => p[1]);
  const xmin = Math.min(...xs), ymin = Math.min(...ys);
  const width = Math.max(...xs) - xmin, depth = Math.max(...ys) - ymin;
  if (!(width > 0 && depth > 0)) return finish(false);
  const inBed = p => inside(p, polygon) && edgeDistance(p, polygon) >= settings.inset_ft;
  const holes = bed.plants?.holes || [];
  const clear = (p, r) => !holes.some(h => distance(p, h) < h[2]) &&
    !blockers.some(poly => inside(p, poly) || edgeDistance(p, poly) < r) &&
    !occupied.some(other => distance(p, other.at) + 1e-10 < r + other.r);

  let attempts = 0;
  // A Bridson proposal field is independent of the plants that survive collision
  // checks. In particular, a larger row B must not steer row A's seed points.
  // Its disk is the smallest footprint allowed by the table, so it does not
  // impose an extra density cap on small plants. Actual disks use sampled sizes.
  const fields = Object.fromEntries(table.row_fields.map(f => [f.path, f]));
  const proposalRadius = Math.max(fields.width_ft.min, fields.depth_ft.min) / 2 * fields.spacing.min;
  const cellSize = proposalRadius / Math.SQRT2;
  const cells = new Map(), active = [];
  const cell = p => [Math.floor(p[0] / cellSize), Math.floor(p[1] / cellSize)];
  function separated(p) {
    const [x, y] = cell(p);
    for (let dx = -2; dx <= 2; dx++) for (let dy = -2; dy <= 2; dy++) {
      const other = cells.get(`${x + dx},${y + dy}`);
      if (other && distance(p, other) < proposalRadius) return false;
    }
    return true;
  }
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
      // The seed proposal already consumed the first member's attempt.
      if (index > 0) {
        if (attempts >= LIMIT) return;
        attempts++;
      }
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
      // Consume the whole member's stream even on rejection. Every member
      // refers to the original seed proposal, whether or not it was accepted.
      anchor ||= {at: point, r};
      if (!inBed(point) || !allowed(row, edgeDistance(point, polygon)) || !clear(point, r)) continue;
      const n = counts.get(row.id);
      counts.set(row.id, n + 1);
      plants.push({key: `${row.id}:${n}`, row: row.id, at: [...point], size,
        rotation: row.random_facing ? rotation : 0, seed: plantSeed});
      occupied.push({at: point, r});
    }
  }
  function add(point) {
    cells.set(cell(point).join(','), point);
    active.push(point);
    clump(point);
  }

  function restart(tries) {
    for (let k = 0; k < tries && attempts < LIMIT; k++) {
      attempts++;
      const point = [xmin + rng() * width, ymin + rng() * depth];
      if (inBed(point) && separated(point)) {
        add(point);
        return true;
      }
    }
    return false;
  }
  // Locate the first disk even in concave or heavily inset outlines. Periodic
  // global probes spread the bounded proposal budget across the whole bed;
  // restarts also reach regions disconnected by the inset.
  if (!restart(LIMIT)) return finish(attempts >= LIMIT);
  let visits = 0;
  while (attempts < LIMIT) {
    if (!active.length && !restart(30)) return finish(attempts >= LIMIT);
    const index = Math.floor(rng() * active.length), origin = active[index];
    const globalProbe = ++visits % 4 === 0;
    let added = false;
    for (let k = 0; k < 30 && attempts < LIMIT; k++) {
      attempts++;
      const angle = rng() * TAU;
      const ring = proposalRadius * Math.sqrt(1 + 3 * rng());
      const point = globalProbe && k === 0 ? [xmin + rng() * width, ymin + rng() * depth]
        : [origin[0] + Math.cos(angle) * ring, origin[1] + Math.sin(angle) * ring];
      if (inBed(point) && separated(point)) {
        add(point);
        added = true;
        break;
      }
    }
    if (!added) active.splice(index, 1);
  }
  return finish(attempts >= LIMIT);
}
