import { fingerprint } from './bake/geometry_key.js';
import { bedPlantRecords, bedPlantRefId } from './bed_plants.js';
import { BUILTIN_LOOKS } from './builtin_looks.js';
import { allPorches } from './gutter_presence.js';
import { hostedGlowParts, hostedGlowPartsByHost } from './hosted_glow_parts.js';
import { needsFullLevel, resolvePart } from './model_parts.js';
import { plantMixMap } from './plant_mixes.js';

export const LOOK_VERSION = 1, AUTO_DENSITY = 32, AUTO_MAX_SIDE = 1024;

const unplaced = piece => ['ghost', 'proposal'].includes(piece?.state);
const excludedKinds = new Set(['mower', 'mower_dock', 'robot_vacuum', 'robot_mop', 'cleaner_dock']);
const excludedAssets = new Set([...excludedKinds].map(kind => 'builtin-' + kind.replaceAll('_', '-')));
const lookup = (catalogue, id) => catalogue instanceof Map ? catalogue.get(id) : catalogue?.[id];

export function modelCopies(plan, kit = {}) {
  const copies = [], glowIndex = hostedGlowPartsByHost(plan);
  const add = (id, host, piece, source, frameGlow = []) => {
    if (typeof source !== 'string' || !source || unplaced(piece)
        || piece.visible_in && !piece.visible_in.includes('viewer') || excludedKinds.has(piece.object_kind)) return;
    const asset = source.replace(/^polyhaven:/, '');
    if (excludedAssets.has(asset)) return;
    const glowParts = [...frameGlow, ...(piece.own_glow || hostedGlowParts(plan, host, glowIndex))]
      .map(glow => typeof glow === 'string' ? glow : glow.part).filter(Boolean);
    copies.push({id, host, asset, piece, glowParts: [...new Set(glowParts)].sort()});
  };

  for (const b of plan.buildings || []) {
    const buildingCopy = (kind, piece, asset) =>
      add(`${b.id}:${piece.id}`, {kind, id:piece.id, building:b.id}, piece, asset);
    for (const item of b.items || []) buildingCopy('item', item, item.asset);
    for (const opening of b.openings || []) {
      if (opening.kind === 'passage' || unplaced(b.walls?.find(wall => wall.id === opening.wall))) continue;
      buildingCopy('opening', opening, opening.model);
    }
    for (const fireplace of b.fireplaces || []) {
      buildingCopy('room_fireplace', fireplace, fireplace.model);
    }
    for (const [index, porch] of allPorches(b).entries()) {
      if (unplaced(porch) || unplaced(b.rooms?.find(room => room.id === porch.id))) continue;
      const porchId = porch.id || (porch === b.porch ? 'porch' : `porch:${index}`);
      for (const [collection, kind] of [['doors', 'porch_door'], ['fireplaces', 'porch_fireplace']]) {
        for (const [i, piece] of (porch[collection] || []).entries()) {
          const id = piece.id || `${kind === 'porch_door' ? 'pdoor' : 'pfire'}:${porch.id}:${i}`;
          add(`${b.id}:${id}`, {kind, id, building:b.id, porch:porchId}, piece, piece.model);
        }
      }
    }
  }

  for (const fixture of Object.values(plan.light_fixtures || {}).flat()) {
    if (fixture.shape !== 'model') continue;
    const frame = fixture.model_frame;
    const frameGlow = [...(frame?.glow || []), ...(frame?.anchors || [])
      .filter(anchor => anchor.kind === 'light' && anchor.shape === 'area').map(anchor => anchor.glow_part)].filter(Boolean);
    add(`fixture:${fixture.id}`, {kind:'fixture', id:fixture.id}, fixture, fixture.model, frameGlow);
  }

  const site = plan.site || {};
  for (const furniture of site.furniture || []) {
    if (furniture.at) add(`site:${furniture.id}`, {kind:'furniture', id:furniture.id},
      furniture, furniture.asset || kit.furniture?.[furniture.kind]);
  }
  for (const plant of site.planting || []) {
    if (plant.at && plant.asset?.startsWith('import-')) {
      add(`site:${plant.id}`, {kind:'planting', id:plant.id}, plant, plant.asset);
    }
  }
  for (const fireplace of site.fireplaces || []) {
    add(`site:${fireplace.id}`, {kind:'yard_fireplace', id:fireplace.id}, fireplace, fireplace.model);
  }
  const bedRecords = site.beds?.some(bed => bed.plants?.mix)
    ? bedPlantRecords(plan, kit.plantMixes || plantMixMap()) : [];
  for (const {bed, plants} of bedRecords) {
    if (unplaced(bed)) continue;
    for (const plant of plants) {
      const id = bedPlantRefId(bed.id, plant.key);
      add(id, {kind:'bed_plant', id, bed:bed.id}, plant, plant.look.asset);
    }
  }
  return copies;
}

function lowFile(asset, record) {
  const imported = asset.startsWith('import-');
  const full = needsFullLevel(record) && record.lods?.find(lod => lod.name === 'lod0.glb');
  const far = imported && record.lods?.find(lod => lod.name === 'lod2.glb');
  if (!far && imported && (full?.triangles ?? record.triangles) > 300000 && record.size) return null;
  const level = far || full;
  const file = level?.name || record.model
    || Object.keys(record.files || {}).find(name => /\.(gltf|glb|dae|kmz)$/i.test(name));
  return {file, level: level ? Number(file[3]) : 0, revision: level?.revision || 0};
}

export function copyLook(copy, record, materials = {}) {
  const {asset, piece} = copy;
  const skip = reason => ({look:null, reason});
  if ((piece.keep_materials ?? record?.keep_materials) === true) return skip('keep_materials');
  if (!record) return skip('missing_record');
  const source = lowFile(asset, record);
  if (!source) return skip('stand_in');
  if (!source.file) return skip('missing_file');
  if (!record.parts_version || !record.parts?.length) return skip('no_parts_stamp');

  const glowing = new Set([...(record.glow || []), ...(copy.glowParts || []), ...(piece.own_glow || [])]
    .map(glow => typeof glow === 'string' ? glow : glow.part));
  // Object lamps with no stamped glow list light the entire model, even
  // when a separate hosted area light targets just one part.
  if (piece.object_kind === 'lamp' && !record.parts.some(part => record.glow?.includes(part.key))) {
    return skip('lamp_without_glow_parts');
  }

  const apart = [];
  const parts = Object.fromEntries(record.parts.map(part => {
    const resolved = resolvePart(part, record.materials, copy.host?.kind === 'fixture' ? undefined : piece.model_materials);
    const builtIn = Object.hasOwn(BUILTIN_LOOKS, resolved.material);
    const materialRecord = lookup(materials, resolved.material);
    // Match applyPartMaterials: missing or archived overrides use the source.
    const material = builtIn || materialRecord && !materialRecord.archived ? resolved.material : null;
    const {revision, params, maps, recipe_revision, color, colour} = material && !builtIn ? materialRecord : {};
    const picture = builtIn ? BUILTIN_LOOKS[material]
      : material ? {revision, params, maps, recipe_revision, color, colour} : null;
    if (part.opaque === false || part.skinned || part.morph || builtIn
        || ['blend', 'cutout'].includes(params?.alpha_mode) || glowing.has(part.key)) apart.push(part.key);
    return [part.key, {material, picture, texture:material ? resolved.texture : 'real', tiles:material ? resolved.tiles : 1}];
  }));
  if (record.parts.length - apart.length < 2) return skip('no_draw_saving');

  const density = piece.texture_density ?? record.texture_density ?? 'auto';
  return {look:{asset, ...source, fix:record.fix || null, parts, apart:apart.sort(), density}, reason:null};
}

const canonical = value => Array.isArray(value) ? value.map(canonical)
  : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]))
    : value;

export function lookKey(look) {
  const hash = fingerprint();
  hash.add(JSON.stringify([LOOK_VERSION, canonical(look)]));
  return hash.key();
}

export function planLooks(plan, {records, materials, kit} = {}) {
  const groups = new Map(), looks = new Map(), byCopy = new Map(), skipped = new Map();
  for (const copy of modelCopies(plan, kit)) {
    const {look, reason} = copyLook(copy, lookup(records, copy.asset), materials);
    if (!look) { skipped.set(copy.id, reason); continue; }
    const identity = lookKey({...look, density:'auto'});
    if (!groups.has(identity)) groups.set(identity, {look, ids:[]});
    const group = groups.get(identity);
    group.ids.push(copy.id);
    const density = value => value === 'auto' ? AUTO_DENSITY : value;
    if (density(look.density) > density(group.look.density)
        || density(look.density) === density(group.look.density) && group.look.density === 'auto') group.look = look;
  }
  for (const {look, ids} of groups.values()) {
    const key = lookKey(look);
    looks.set(key, look);
    for (const id of ids) byCopy.set(id, key);
  }
  return {looks, byCopy, skipped};
}
