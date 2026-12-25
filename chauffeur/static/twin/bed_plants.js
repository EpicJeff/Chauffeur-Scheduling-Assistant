import { scatterBed } from './bed_scatter.js';
import { buildingFootprint, inPolygon } from './twin_ground.js';
import { allPorches } from './gutter_presence.js';
import { pathSurfacePolygons } from './path_shapes.js';
import { plantSpeciesMap } from './plant_species.js';
import { plantSeason } from './plant_season.js';

// The same building-local footprint and porch outlines used to place furniture.
export function bedPlantObstacles(plan) {
  const site = plan.site || {}, blockers = [], circles = [];
  for (const b of plan.buildings || []) {
    const angle = (b.rotation || 0) * Math.PI / 180, pos = b.position || [0, 0];
    const world = poly => poly.map(([x, y]) => [pos[0] + x * Math.cos(angle) - y * Math.sin(angle), pos[1] + x * Math.sin(angle) + y * Math.cos(angle)]);
    blockers.push(world(buildingFootprint(b)));
    for (const porch of allPorches(b)) if (porch.polygon) blockers.push(world(porch.polygon));
    for (const room of b.rooms || []) if (room.kind === 'porch' && room.state !== 'ghost' && room.polygon) blockers.push(world(room.polygon));
  }
  for (const h of site.hardscape || []) {
    if (h.kind === 'path') blockers.push(...pathSurfacePolygons(h));
    else if (h.polygon) blockers.push(h.polygon);
  }
  for (const porch of site.porches || []) if (porch.polygon) blockers.push(porch.polygon);
  if (site.pool?.polygon) blockers.push(site.pool.polygon);
  for (const p of site.planting || []) if (p.at) circles.push({at: p.at, r: Math.max(.5, .18 * (p.height || 0) * (p.scale ?? 1))});
  for (const p of site.devices || []) {
    const host = p.host, polygon = site.yard_rooms?.find(r => r.id === host?.yard_room)?.polygon;
    if (!polygon?.length || ![host.u, host.v].every(v => Number.isFinite(v) && v >= 0 && v <= 1)) continue;
    const at = [0, 1].map((axis) => {
      const values = polygon.map(p => p[axis]), low = Math.min(...values);
      return low + (Math.max(...values) - low) * host[axis ? 'v' : 'u'];
    });
    circles.push({at, r: 1});
  }
  for (const owner of [site, ...(plan.buildings || [])]) for (const p of [...(owner.fixtures || []), ...(owner.devices || []), ...(owner.anchors || []), ...(owner.items || [])]) {
    const at = p.host?.ground ? p.host.at : owner === site && !p.host ? p.at : null;
    if (Array.isArray(at) && at.length >= 2) {
      const angle = (owner.rotation || 0) * Math.PI / 180, pos = owner.position || [0, 0];
      circles.push({at: owner === site ? at.slice(0, 2) : [pos[0] + at[0] * Math.cos(angle) - at[1] * Math.sin(angle), pos[1] + at[0] * Math.sin(angle) + at[1] * Math.cos(angle)], r: 1});
    }
  }
  for (const p of Object.values(plan.light_fixtures || {}).flat()) if (p.ref === 'ground' && Array.isArray(p.at)) circles.push({at: p.at.slice(0, 2), r: 1});
  return {blockers: blockers.filter(p => p.length >= 3), circles};
}

let memoKey = null, memoRecords = [];
export function bedPlantLook(ref, species = plantSpeciesMap()) {
  if (!ref) return null;
  const record = species[ref.species], preset = record?.base || ref.preset;
  return ref.asset ? {asset: ref.asset, key: ref.asset} : preset ? {
    preset, options: record?.options, season: record?.season,
    seasonKind: plantSeason(preset, record?.kind, record?.season), key: record ? `${record.id}@${record.revision}` : preset,
    speciesLook: record ? `${record.id}@${record.revision}` : null,
  } : null;
}
export function bedPlantRecords(plan, mixMap) {
  const obstacles = bedPlantObstacles(plan), species = plantSpeciesMap();
  const beds = (plan.site?.beds || []).filter(b => b.plants?.mix && mixMap?.[b.plants.mix]);
  const key = JSON.stringify([beds, beds.map(b => mixMap[b.plants.mix]), obstacles, species]);
  if (key === memoKey) return memoRecords;
  const records = beds.map(bed => {
    const mix = mixMap[bed.plants.mix], result = scatterBed(bed, mix, obstacles);
    const rows = new Map(mix.rows.map(r => [r.id, r]));
    const droppedPins = (bed.plants?.pins || []).filter(pin => !rows.has(pin.row)).length;
    // A hole under a hand plant (from Make editable) stays: it keeps the original from regrowing if that plant moves away.
    const coveredHoles = (bed.plants?.holes || []).filter(
      h => obstacles.circles.some(c => Math.hypot(h[0] - c.at[0], h[1] - c.at[1]) < c.r)
    );
    const restorableHoles = (bed.plants?.holes?.length || 0) - coveredHoles.length;
    const plants = result.plants.flatMap(p => {
      const ref = rows.get(p.row)?.plant;
      if (!ref) return [];
      const look = bedPlantLook(ref, species);
      return look ? [{...p, look}] : [];
    });
    return {bed, mix, plants, truncated: result.truncated, droppedPins, restorableHoles, coveredHoles};
  });
  memoKey = key; memoRecords = records; return records;
}

export const bedPlantRefId = (bedId, key) => `bed_plant:${encodeURIComponent(bedId)}:${encodeURIComponent(key)}`;

export function parseBedPlantRefId(pieceId) {
  if (typeof pieceId !== 'string' || !pieceId.startsWith('bed_plant:')) return null;
  const rest = pieceId.slice('bed_plant:'.length);
  const sep = rest.indexOf(':');
  if (sep < 0) return null;
  try {
    return {bedId: decodeURIComponent(rest.slice(0, sep)), key: decodeURIComponent(rest.slice(sep + 1))};
  } catch {
    return null;
  }
}

export const bedPlantFootprintRadius = (plant, row = null) =>
  Math.max(0.1, Math.min(20, Math.max(plant.size[0], plant.size[1]) / 2 * (row?.spacing ?? 1)));

export function pickBedPlantAt(record, point, {hitKey = null} = {}) {
  if (!record?.plants?.length) return null;
  if (hitKey) {
    const exact = record.plants.find(p => p.key === hitKey);
    if (exact) return exact;
  }
  if (!Array.isArray(point) || point.length < 2) return null;
  let best = null, bestDist = Infinity;
  for (const plant of record.plants) {
    const r = Math.max(plant.size[0], plant.size[1]) / 2;
    const d = Math.hypot(point[0] - plant.at[0], point[1] - plant.at[1]);
    if (d <= r + 1e-6 && (d < bestDist - 1e-9 || (Math.abs(d - bestDist) <= 1e-9 && (!best || plant.key < best.key)))) {
      best = plant; bestDist = d;
    }
  }
  return best;
}

export function findBedPlant(plan, ref, mixMap) {
  if (!plan || !ref) return null;
  const parsed = ref.bedId && (ref.key ?? ref.bedPlantKey)
    ? {bedId: ref.bedId, key: ref.key ?? ref.bedPlantKey}
    : parseBedPlantRefId(ref.pieceId ?? ref.id);
  if (!parsed) return null;
  const record = bedPlantRecords(plan, mixMap).find(r => r.bed.id === parsed.bedId);
  if (!record) return null;
  const plant = record.plants.find(p => p.key === parsed.key);
  if (!plant) return null;
  const rowIndex = (record.mix.rows || []).findIndex(r => r.id === plant.row);
  const row = rowIndex >= 0 ? record.mix.rows[rowIndex] : null;
  return {
    kind: 'bed_plant',
    bedId: record.bed.id,
    key: plant.key,
    bed: record.bed,
    mix: record.mix,
    record,
    row,
    rowIndex,
    plant,
    building: null,
    piece: {
      id: bedPlantRefId(record.bed.id, plant.key),
      bedId: record.bed.id,
      key: plant.key,
      at: plant.at,
      size: plant.size,
      rotation: plant.rotation,
      seed: plant.seed,
      row: plant.row,
      pinned: !!plant.pinned,
    },
  };
}

export function removeBedPlantOp(bed, plant, row = null) {
  if (!bed?.plants?.mix || !plant) throw new Error('Choose a mix for this bed first.');
  if (plant.pinned && plant.key.startsWith('pin:')) {
    const idx = Number(plant.key.slice(4));
    const currentPins = bed.plants.pins || [];
    const removed = currentPins[idx];
    const pins = currentPins.filter((_, i) => i !== idx);
    const plants = {pins};
    if (Array.isArray(removed?.from) && removed.from.length === 3) {
      plants.holes = [...(bed.plants.holes || []), [...removed.from]];
    }
    return {op: 'set_bed_plants', list: 'beds', id: bed.id, plants};
  }
  const hole = [plant.at[0], plant.at[1], bedPlantFootprintRadius(plant, row)];
  return {op: 'set_bed_plants', list: 'beds', id: bed.id, plants: {holes: [...(bed.plants.holes || []), hole]}};
}

export function moveBedPlantOp(bed, plant, to, row = null) {
  if (!bed?.plants?.mix || !plant) throw new Error('Choose a mix for this bed first.');
  if (!Array.isArray(to) || to.length < 2 || !to.slice(0, 2).every(Number.isFinite) || !inPolygon(bed.polygon, to[0], to[1])) {
    throw new Error('Keep the plant inside its bed.');
  }
  const target = [to[0], to[1]];
  if (plant.pinned && plant.key.startsWith('pin:')) {
    const idx = Number(plant.key.slice(4));
    const pins = (bed.plants.pins || []).map((pin, i) => i === idx ? {...pin, at: target} : pin);
    return {op: 'set_bed_plants', list: 'beds', id: bed.id, plants: {pins}, nextKey: plant.key};
  }
  const from = [plant.at[0], plant.at[1], bedPlantFootprintRadius(plant, row)];
  const pin = {row: plant.row, at: target, size: [...plant.size], rotation: plant.rotation, seed: plant.seed, from};
  const pins = [...(bed.plants.pins || []), pin];
  return {op: 'set_bed_plants', list: 'beds', id: bed.id, plants: {pins}, nextKey: `pin:${pins.length - 1}`};
}
