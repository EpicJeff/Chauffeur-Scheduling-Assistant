// Revisions shared by scene parts, bake identities and worker transport.
import { plantSpeciesMap } from './plant_species.js';

let catalogue = {};
export function setPlantMixes(records) {
  const entries = Array.isArray(records) ? records.map(r => [r?.id, r]) : Object.entries(records && typeof records === 'object' ? records : {});
  catalogue = Object.fromEntries(entries.filter(([id, r]) => typeof id === 'string' && r && typeof r === 'object' && !Array.isArray(r))
    .map(([id, r]) => [id, {...r, rows: (Array.isArray(r.rows) ? r.rows : []).filter(row => row && typeof row === 'object' && !Array.isArray(row))}]));
}
export function plantMixMap() { return catalogue; }
export function plantMixRevisions(plan) {
  const ids = [...new Set((plan.site?.beds || []).map(b => b.plants?.mix).filter(id => typeof id === 'string'))].sort();
  if (!ids.length) return {};
  const species = plantSpeciesMap(), used = new Set();
  const plant_mixes = Object.fromEntries(ids.map(id => {
    const mix = catalogue[id];
    for (const row of Array.isArray(mix?.rows) ? mix.rows : []) if (typeof row?.plant?.species === 'string') used.add(row.plant.species);
    return [id, mix?.revision ?? null];
  }));
  return { plant_mixes, mix_species: Object.fromEntries([...used].sort().map(id => [id, species[id]?.revision ?? null])) };
}
