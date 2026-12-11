// Source descriptions only. Sound keeps its own instances of the visual drivers;
// no AudioContext, scene objects or GPU resources are created here.
import { createEffectDriver, EFFECT_TYPES } from '../effects/driver.js';
import { waterDrives, createWaterDrive } from '../effects/water_drive.js';
import { allEffectFixtures } from '../effects/fireplace_fixtures.js';
import { resolveFixture, emission, firePitEmitters } from '../live/emitters.js';
import { firePitOptions } from '../fire_pits.js';
import { groundAt, poolDatum, buildingFootprint, edgeDistance } from '../twin_ground.js';
import { isIndoor } from './walls.js';
import { machineSources } from './machines.js';
import { musicSources } from './music_sources.js';

const caches = new WeakMap();
// pool_features.js:150 (spaCopingLayout copingTop) and :230 (waterHeight).
const SPA_COPING_HEIGHT = .45, SPA_WATER_DROP = 2 / 12, POOL_WATER_DROP = .25;
// live/emitters.js:188 (firePitEmitters) and fire_pits.js:271 add this
// light-only height above the finished top; sound stays at the burner.
const FIRE_PIT_LIGHT_HEIGHT = 4;
const clamp = n => Math.max(0, Math.min(1, Number(n) || 0));
const pieces = rows => Array.isArray(rows) ? rows : rows ? [rows] : [];
const present = r => !['ghost', 'proposal'].includes(r.state);
function centroid(poly) {
  let area = 0, x = 0, y = 0;
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i], q = poly[(i + 1) % poly.length], a = p[0] * q[1] - q[0] * p[1];
    area += a; x += (p[0] + q[0]) * a; y += (p[1] + q[1]) * a;
  }
  return Math.abs(area) > 1e-8 ? [x / (3 * area), y / (3 * area)]
    : [0, 1].map(k => poly.reduce((s, p) => s + p[k], 0) / poly.length);
}
function linePoints(path) {
  if (!path?.length) return [];
  const spans = path.slice(1).map((p, i) => Math.hypot(...p.map((v, k) => v - path[i][k])));
  const length = spans.reduce((s, n) => s + n, 0);
  if (length < .001) return [path[0]];
  const n = Math.min(4, Math.max(2, Math.ceil(length / 10) + 1));
  return Array.from({length: n}, (_, i) => {
    let distance = length * i / (n - 1), j = 0;
    while (j < spans.length - 1 && distance > spans[j]) distance -= spans[j++];
    const t = spans[j] ? distance / spans[j] : 0;
    return path[j].map((v, k) => v + (path[j + 1][k] - v) * t);
  });
}
function describe(plan, drivers, low) {
  const revision = plan.revision ?? plan.rev ?? null;
  let cache = caches.get(drivers);
  if (cache?.plan === plan && cache.revision === revision && cache.low === low && cache.driverCount === drivers.size) return cache;
  const rows = [], used = new Set();
  const driver = (id, raw, water = false) => {
    used.add(id);
    let entry = drivers.get(id);
    if (!entry || entry.water !== water || entry.low !== low || entry.type !== raw.type) {
      entry = {raw: {...raw}, water, low, type: raw.type};
      entry.drive = water ? createWaterDrive(entry.raw, {low}) : createEffectDriver(entry.raw, {low});
      drivers.set(id, entry);
    } else {
      for (const k of Object.keys(entry.raw)) delete entry.raw[k];
      Object.assign(entry.raw, raw);
    }
    return entry;
  };
  for (const fixture of allEffectFixtures(plan).filter(present)) {
    if (!EFFECT_TYPES[fixture.type]) continue;
    const f = resolveFixture(fixture, plan), d = driver(`effect:${f.id}`, fixture);
    const ats = f.path ? linePoints(f.path) : f.at ? [f.at] : [];
    ats.forEach((at, i) => rows.push({id: `effect:${f.id}:${i}`, type: f.type, at, indoor: isIndoor(plan, at),
      ...(f.building && f.level ? {level: {building: f.building, level: f.level}} : {}), d}));
  }
  const pool = plan.site?.pool;
  const houseEdges = (plan.buildings || []).filter(present).flatMap(b => {
    const a = (b.rotation || 0) * Math.PI / 180, pos = b.position || [0, 0];
    const poly = buildingFootprint(b).map(([x, y]) => [pos[0] + x * Math.cos(a) - y * Math.sin(a), pos[1] + x * Math.sin(a) + y * Math.cos(a)]);
    return poly.map((p, i) => [p, poly[(i + 1) % poly.length]]);
  });
  for (const {bodyId, drive} of waterDrives(plan)) {
    const body = bodyId === (pool.id || 'pool:0') ? pool : pool.features?.find(f => f.id === bodyId);
    if (!body?.polygon?.length || !present(body) || !present(pool)) continue;
    const d = driver(`water:${bodyId}`, drive, true), centre = centroid(body.polygon);
    const nearest = [...body.polygon].sort((p, q) => {
      const distance = p => houseEdges.length ? Math.min(...houseEdges.map(([a, b]) => edgeDistance(p, a, b))) : Math.hypot(...p);
      return distance(p) - distance(q);
    })[0];
    const datum = poolDatum(plan, pool), raised = body !== pool && (body.mode ?? 'raised') === 'raised';
    const h = raised ? datum + SPA_COPING_HEIGHT + (body.raise_in ?? 12) / 12 - SPA_WATER_DROP : datum - POOL_WATER_DROP;
    rows.push({id: `pool:${bodyId}:pump`, type: 'pump', at: [...nearest, groundAt(plan, ...nearest)], indoor: false, size_ft: 1, d});
    rows.push({id: `pool:${bodyId}:surface`, type: 'pool_surface', at: [...centre, h], indoor: false,
      size_ft: Math.sqrt(Math.abs(body.polygon.reduce((sum, p, i) => {const q = body.polygon[(i + 1) % body.polygon.length]; return sum + p[0] * q[1] - q[0] * p[1];}, 0)) / 2), d});
  }
  for (const [i, pit] of pieces(plan.site?.fire_pit).entries()) {
    if (!present(pit)) continue;
    const options = firePitOptions(pit), at = firePitEmitters(pit, plan)[0]?.at;
    if (!at) continue;
    // The shared emitter is four feet over the burner for light; sound is on it.
    const position = [at[0], at[1], at[2] - FIRE_PIT_LIGHT_HEIGHT];
    rows.push({id: `pit:${pit.id || i}`, type: options.fuel === 'gas' ? 'gas_fire' : 'fire', at: position,
      indoor: isIndoor(plan, position), size_ft: options.height, pit});
  }
  for (const id of drivers.keys()) if (!used.has(id)) drivers.delete(id);
  for (const row of rows) {
    const {d, pit, ...source} = row;
    row.source = source;
  }
  cache = {plan, revision, low, rows, driverCount: drivers.size, poses: new Map(), out: [],
    rain: {id: 'weather:rain', type: 'rain', at: null, indoor: false, t: 0, size_ft: 1},
    wind: {id: 'weather:wind', type: 'wind', at: null, indoor: false, t: 0, size_ft: 1, gust: .5}};
  caches.set(drivers, cache);
  return cache;
}

export function soundSources(plan = {}, states = {}, stale = false, weather = {}, {seconds = 0, low = false, drivers = new Map(), layout, machines, musicId = null} = {}) {
  const {rows, poses, out, rain: rainSource, wind: windSource} = describe(plan, drivers, low);
  poses.clear(); out.length = 0;
  for (const row of rows) {
    let t, size_ft = row.size_ft;
    if (row.d) {
      let pose = poses.get(row.d);
      if (pose === undefined) {
        pose = row.d.water ? row.d.drive.update(states, stale, seconds, row.d.raw) : row.d.drive.update(states, stale, seconds);
        poses.set(row.d, pose);
      }
      t = row.d.water ? pose : pose.t * pose.opacity;
      if (!row.d.water) size_ft = pose.size;
    } else {
      const entity = row.pit.entity;
      t = emission(stale ? null : states[entity], entity?.split('.')[0]).brightness;
    }
    if (t <= .001) continue;
    row.source.t = t; row.source.size_ft = size_ft;
    out.push(row.source);
  }
  const rain = ['rain', 'mix', 'hail'].includes(weather?.precip) ? clamp(weather.rate) : 0;
  if (rain > .001) { rainSource.t = rain; out.push(rainSource); }
  const wind = clamp(weather?.windMps / 15);
  // Grass gusts live in its vertex shader; there is no CPU gust value to reuse.
  if (wind > .001) { windSource.t = wind; out.push(windSource); }
  machineSources(plan, layout, states, stale, out);
  musicSources(plan, layout, states, stale, out, musicId);
  if (machines) for (const row of machines) if (row.t > .001) out.push(row);
  return out;
}
