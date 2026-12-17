import { scatterBed } from './bed_scatter.js';
import { buildingFootprint } from './twin_ground.js';
import { allPorches } from './gutter_presence.js';
import { pathSurfacePolygons } from './path_shapes.js';
import { plantSpeciesMap } from './plant_species.js';
import { plantSeason } from './sky/seasons.js';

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
    const plants = result.plants.flatMap(p => {
      const ref = rows.get(p.row)?.plant;
      if (!ref) return [];
      const look = bedPlantLook(ref, species);
      return look ? [{...p, look}] : [];
    });
    return {bed, mix, plants, truncated: result.truncated};
  });
  memoKey = key; memoRecords = records; return records;
}
