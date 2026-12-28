// Streaming geometry identity, shared by atlas and local reach keys.
// Authored receiving geometry invalidates the atlas. Device and placed-model
// placement belong to each light's key, never the atlas.
import { vaultedCeilingSlot } from '../ceiling_slots.js';
import { plantSpeciesRevisions } from '../plant_species.js';
import { plantMixRevisions } from '../plant_mixes.js';

const renderMetadata = new Set(['tier', 'lod', 'lods', 'src', 'name', 'label', 'notes', 'plane_edges', 'gutter_ack']);
export const isRenderMetadata = key => renderMetadata.has(key);
const finishes = new Set(['texture_density', 'keep_materials', 'normal_maps', 'materials', 'model_materials', 'material', 'plane_materials', 'floor_material', 'ceiling_material', 'wall_material', 'tint']);
const isWall = value => value.from !== undefined && value.to !== undefined && value.level !== undefined;

// A missing authored finish may draw with the kit's fallback material. Its
// original id still matters if that finish is later added to the catalogue.
export function authoredMaterialIds(plan) {
  const ids = new Set();
  function visit(value, inFinish = false) {
    if (!value || typeof value !== 'object') return;
    if (inFinish && typeof value.id === 'string' && value.id) ids.add(value.id);
    for (const [key, child] of Object.entries(value))
      visit(child, inFinish || finishes.has(key) && key !== 'tint' || key === 'faces' && isWall(value));
  }
  visit(plan);
  return ids;
}

// Keep geometry records intact; only authored finish slots leave the bake domain.
// In particular an opening's model/asset and a pad's edge kind remain geometry.
// A vaulted room's ceiling_material: {} is a presence marker, retained below.
function stripSurfaceMaterials(value) {
  if (Array.isArray(value)) return value.map(stripSurfaceMaterials);
  if (!value || typeof value !== 'object') return value;
  const wall = isWall(value);
  // Only pool and spa features own drive (a live sensor link, not geometry); any future geometric drive key must be renamed or handled here.
  return Object.fromEntries(Object.entries(value).filter(([k]) => k !== 'drive' && !finishes.has(k) && !(wall && k === 'faces'))
    .map(([k, v]) => [k, stripSurfaceMaterials(v)]));
}
export function withoutSurfaceMaterials(value) {
  const neutral = stripSurfaceMaterials(value);
  // A vaulted room draws its ceiling finish only when a slot exists. Preserve
  // that geometry switch in the neutral bake source, never the chosen finish.
  for (const [i, building] of (value?.buildings || []).entries()) {
    const levels = new Map((building.levels || []).map(level => [level.id, level]));
    for (const [j, room] of (building.rooms || []).entries()) {
      const slot = vaultedCeilingSlot(value, building, levels.get(room.level), room);
      if (room.flat_ceiling === false && slot) neutral.buildings[i].rooms[j].ceiling_material = {};
    }
  }
  return neutral;
}
export function plantRevisions(plan) {
  const species = plantSpeciesRevisions(plan);
  return { ...(Object.keys(species).length ? {plant_species: species} : {}), ...plantMixRevisions(plan) };
}

export function samePlantRevisions(saved, current) {
  return !!saved && Object.keys(saved).length === Object.keys(current).length && Object.entries(current).every(([group, revisions]) =>
    saved[group] && Object.keys(saved[group]).length === Object.keys(revisions).length &&
    Object.entries(revisions).every(([id, revision]) => saved[group][id] === revision));
}

export function usesPlantCatalogue(plan) {
  return (plan.site?.planting || []).some(p => p.species && !p.asset?.startsWith('import-')) ||
    (plan.site?.beds || []).some(b => typeof b.plants?.mix === 'string');
}

export function authoredGeometry(plan) {
  plan = withoutSurfaceMaterials(plan);
  const canonical = (value, context = '') => {
    if (Array.isArray(value)) return value.map(v => canonical(v, context));
    if (!value || typeof value !== 'object') return value;
    // flatten() mirrors person-owned active roof sections into legacy choices.
    // Assigning a finish can grow that UI list without changing any surface.
    // Window grilles are model-grid-lit adornments. Their geometry never
    // enters this atlas; changing the grid must not invalidate its receivers.
    const windowGrille = k => context === 'openings' && value.kind === 'window' && ['grille', 'grille_rows', 'grille_cols'].includes(k);
    return Object.fromEntries(Object.keys(value).sort().filter(k => !windowGrille(k) && !(context === 'columns' && k === 'id') && !isRenderMetadata(k) &&
      !(k === 'choices' && Array.isArray(value.sections)))
      .map(k => [k, canonical(value[k], k)]));
  };
  const fields = ['id', 'position', 'rotation', 'base', 'foundation', 'materials', 'levels',
    'walls', 'openings', 'rooms', 'roof', 'porch', 'porches', 'stairs', 'solar_zones'];
  const siteFields = ['lot', 'terraces', 'pool', 'fire_pit', 'hardscape', 'beds', 'fence', 'planting', 'edges', ...(plan.site?.grade_marks?.length ? ['grade_marks'] : []), ...(plan.site?.fireplaces?.length ? ['fireplaces'] : [])];
  const planting = plan.site?.planting?.filter(p => !p.asset?.startsWith('import-'));
  return JSON.stringify(canonical({ generatorVersion: plan.generatorVersion, materials: plan.materials,
    ...plantRevisions(plan),
    site: plan.site && Object.fromEntries(siteFields.filter(k => k in plan.site && (k !== 'planting' || planting?.length))
      .map(k => [k, k === 'planting' ? planting : plan.site[k]])),
    buildings: plan.buildings?.map(b => Object.fromEntries(fields.filter(k => k in b).map(k => [k, b[k]]))) }));
}

const encoder=new TextEncoder();
export function fingerprint() {
  let a=0x811c9dc5,b=0x9e3779b9,c=0x85ebca6b,d=0xc2b2ae35;
  return {
    add(value) {
      // Chart keys and numeric JSON are ASCII. Avoid a short-lived encoded
      // buffer for every chart contribution; keep UTF-8 for arbitrary text.
      if (typeof value==='string' && /^[\x00-\x7f]*$/.test(value)) {
        for (let i=0;i<value.length;i++) {
          const x=value.charCodeAt(i);
          a=Math.imul(a^x,0x01000193); b=Math.imul(b^x,0x01000195);
          c=Math.imul(c^x,0x01000197); d=Math.imul(d^x,0x01000199);
        }
        return;
      }
      const bytes=typeof value==='string' ? encoder.encode(value)
        : value instanceof Uint8Array ? value : new Uint8Array(value.buffer,value.byteOffset,value.byteLength);
      const length=bytes.length;
      for (let i=0;i<length;i++) {
        const x=bytes[i];
        a=Math.imul(a^x,0x01000193); b=Math.imul(b^x,0x01000195);
        c=Math.imul(c^x,0x01000197); d=Math.imul(d^x,0x01000199);
      }
    },
    key:()=>[a,b,c,d].map(x=>(x>>>0).toString(16).padStart(8,'0')).join(''),
  };
}
