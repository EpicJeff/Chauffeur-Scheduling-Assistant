import { fingerprint } from './bake/geometry_key.js';
import { bedPlantRecords, bedPlantRefId } from './bed_plants.js';
import { BUILTIN_LOOKS, keepLookMaterialApart } from './builtin_looks.js';
import { buildingMaterialRefs, hasModelMaterial, materialKitWithRefs, modelMaterialSlot, yardMaterialRefs } from './material_slot.js';
import { allPorches } from './gutter_presence.js';
import { hostedGlowParts, hostedGlowPartsByHost } from './hosted_glow_parts.js';
import { needsFullLevel, resolvePart } from './model_parts.js';
import { plantMixMap } from './plant_mixes.js';
import { plantSpeciesMap } from './plant_species.js';
import { bedModelScale, fireboxAxes, fireboxHeight, fireboxScale, fixedModelSize, fixtureScale,
  METRES_PER_FOOT, objectScale, openingScale, yardFireboxDimensions } from './model_sizing.js';
import { porchDoor, porchDoorFrame } from './porch_doors.js';
import { PORCH_FIREPLACE, porchFireplace, porchFireplaceFrame } from './porch_fireplaces.js';
import { PORCH_SIDES, porchSides, skipEdge } from './porch_sides.js';
import { roomFireplace, roomFireplaceBodyFrame } from './room_fireplaces.js';
import { visitRunModelSlots } from './run_model_fit.js';
import { createPieceOwnerKey } from './piece_owner.js';

export const LOOK_VERSION = 1, AUTO_DENSITY = 32, AUTO_MAX_SIDE = 1024;

export function copyLookKit(plan, kit, copy) {
  if (copy.host.kind === 'fixture') return kit;
  const building = plan.buildings?.find(row => row.id === copy.host.building);
  const refs = building ? buildingMaterialRefs(plan,building,kit) : yardMaterialRefs(plan);
  return materialKitWithRefs(kit,refs,kit.manifest || {});
}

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
    const ownerKey = createPieceOwnerKey(b);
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
    visitRunModelSlots(b, ({run, index, asset, partFinish}) => {
      const id = `${run.id}:element:${index}`;
      add(`${b.id}:${id}`, {kind:'run_model', id, building:b.id, partFinish}, run, asset);
    });
    for (const [index, porch] of allPorches(b).entries()) {
      if (unplaced(porch) || unplaced(b.rooms?.find(room => room.id === porch.id))) continue;
      const porchId = porch.id || (porch === b.porch ? 'porch' : `porch:${index}`);
      for (const [collection, kind] of [['doors', 'porch_door'], ['fireplaces', 'porch_fireplace']]) {
        for (const [i, piece] of (porch[collection] || []).entries()) {
          const id = piece.id || `${kind === 'porch_door' ? 'pdoor' : 'pfire'}:${porch.id}:${i}`;
          add(ownerKey({kind, pieceId:id, parentPieceId:porchId}), {kind, id, building:b.id, porch:porchId}, piece, piece.model);
        }
      }
    }
  }

  for (const fixture of Object.values(plan.light_fixtures || {}).flat()) {
    if (fixture.shape !== 'model') continue;
    const frame = fixture.model_frame;
    const frameGlow = [...(frame?.glow || []), ...(frame?.anchors || [])
      .filter(anchor => anchor.kind === 'light' && anchor.shape === 'area').map(anchor => anchor.glow_part)].filter(Boolean);
    add(`fixture:${fixture.id}`, {kind:'fixture', id:fixture.id, partFinish:!!frame?.cord && fixture.pendant_drop_ft != null}, fixture, fixture.model, frameGlow);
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
  const mixes = kit.plantMixes || plantMixMap();
  const bedRecords = site.beds?.some(bed => !unplaced(bed) && mixes[bed.plants?.mix]?.rows?.some(row => row.plant?.asset))
    ? bedPlantRecords(plan, mixes, kit.plantSpecies) : [];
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

export function copyScale({piece, host}, record, plan = {}) {
  const maximum = axes => Math.max(...axes.map(Math.abs));
  const feetFit = axes => maximum(axes) * METRES_PER_FOOT;
  const kind = host?.kind;
  if (kind === 'run_model') return 1;
  if (kind === 'fixture') return maximum(fixtureScale(piece));
  if (!kind || ['item','furniture','planting'].includes(kind)) return maximum(objectScale(piece));
  const size = fixedModelSize(record);
  if (!size) return 1;
  if (kind === 'bed_plant') return feetFit(bedModelScale(piece.size, size));
  const building = plan.buildings?.find(b => b.id === host.building);
  const porch = building && allPorches(building).find((p,i) =>
    (p.id || (p === building.porch ? 'porch' : `porch:${i}`)) === host.porch);
  const room = porch && (building.rooms?.find(r => r.id === porch.id)
    || {...porch, kind:'porch', level:porch.level || building.levels?.[0]?.id});
  if (kind === 'opening' && size[0] > 0 && size[1] > 0) {
    return piece.width > 0 && piece.head > piece.sill
      ? feetFit(openingScale(piece.width, piece.head - piece.sill, size)) : 1;
  }
  if (kind === 'porch_door' && size[0] > 0 && size[1] > 0) {
    const frame = room && porchDoorFrame(building, room, piece), parsed = porchDoor(piece);
    const sides = porchSides(porch);
    const isSkipped = frame && sides.skip.some(point => skipEdge(building,room,point) === frame.edge);
    const type = isSkipped ? 'open' : sides.type;
    const ceiling = building?.levels?.find(level => level.id === room?.level)?.ceiling;
    const headroom = Number.isFinite(ceiling)
      ? ceiling - PORCH_SIDES.frameFaceFt * (type === 'screened' ? 2 : 1) : Infinity;
    const height = type === 'railing' ? sides.rail_in / 12 : Math.min(parsed.height_in / 12,headroom);
    return feetFit(openingScale(frame?.length ?? parsed.width_ft,height,size));
  }
  let frame, parsed;
  if (kind === 'room_fireplace') {
    frame = building && roomFireplaceBodyFrame(building,piece);
    parsed = roomFireplace(piece);
  } else if (kind === 'porch_fireplace') {
    frame = room && porchFireplaceFrame(building,room,piece);
    parsed = porchFireplace(piece);
  } else if (kind === 'yard_fireplace') {
    parsed = porchFireplace(piece);
    const {height,firebox} = yardFireboxDimensions(piece,parsed,PORCH_FIREPLACE);
    parsed.surround_ft = height;
    const angle = (piece.rotation || 0) * Math.PI / 180;
    frame = {axis:[Math.cos(angle),Math.sin(angle)],inward:[-Math.sin(angle),Math.cos(angle)],firebox};
  }
  if (!frame?.firebox || !size[0] || !size[1]) return 1;
  const {width_ft, depth_ft} = frame.firebox;
  const axes = fireboxAxes(frame, record);
  if (!size[axes[0]] || !size[axes[1]]) return 1;
  return feetFit(fireboxScale(width_ft, fireboxHeight(parsed,frame.firebox), depth_ft, size, axes));
}

const scaleStep = scale => scale > 0 && Number.isFinite(scale) ? 2 ** (Math.ceil(2 * Math.log2(scale) - 1e-10) / 2) : 1;
const normalFile = /_nor_gl_/;
const normalParams = new Set(['normal_scale', 'normal_convention']);

function kitPicture(record, normals) {
  const {household, kind, source, revision, params, maps, files, recipe_revision, color, colour} = record;
  return {
    household, kind, source, revision: household ? undefined : revision, recipe_revision, color, colour,
    params: params && Object.fromEntries(Object.entries(params).filter(([key]) =>
      key !== 'ao_intensity' && (normals || !normalParams.has(key)))),
    maps: maps && Object.fromEntries(Object.entries(maps).filter(([key]) =>
      !['ao','height'].includes(key) && (normals || key !== 'normal'))),
    files: files && Object.fromEntries(Object.entries(files).filter(([key]) =>
      /_diff_|_rough_|_metal_|_arm_/.test(key) || normals && normalFile.test(key))),
  };
}

export function copyLook(copy, record, materials, plan = {}, kit = {}) {
  const {asset, piece} = copy;
  const skip = reason => ({look:null, reason});
  if (copy.host?.partFinish) return skip('part_finish');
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
  const known = materials
    ? {...kit.manifest, ...(materials instanceof Map ? Object.fromEntries(materials) : materials)}
    : kit.manifest || {};
  const refs = kit.materials || {};
  const wantNormals = piece.normal_maps ?? record.normal_maps ?? null;
  let hasBump = false, normals = false;
  const parts = Object.fromEntries(record.parts.map(part => {
    const resolved = resolvePart(part, record.materials, copy.host?.kind === 'fixture' ? undefined : piece.model_materials);
    const material = hasModelMaterial(resolved.material, refs, known) ? resolved.material : null;
    const slot = material ? modelMaterialSlot(material, refs, known) : null;
    const entry = slot?.ref && known[slot.ref.id || slot.ref.asset];
    const kept = part.opaque === false || part.skinned || part.morph || glowing.has(part.key)
      || slot && keepLookMaterialApart({...slot, entry});
    if (kept) apart.push(part.key);
    // Old stamps do not say whether their immutable source file has a map.
    // Keep the request for those files so the maker can check the actual mesh.
    const bump = !!(!kept && (material
      ? entry?.maps?.normal || Object.keys(entry?.files || {}).some(file => normalFile.test(file))
      : part.has_normal_map ?? Number.isInteger(part.triangles)));
    hasBump ||= bump;
    const hasNormal = (wantNormals ?? !material) && bump;
    normals ||= hasNormal;
    const picture = slot?.builtIn ? BUILTIN_LOOKS[material] : slot ? kitPicture(entry || {}, hasNormal) : null;
    return [part.key, {material, picture, normal:hasNormal, ...(slot?.ref && {role:slot.role, ref:slot.ref}),
      texture:material ? resolved.texture : 'real', tiles:material ? resolved.tiles : 1}];
  }));
  if (record.parts.length - apart.length < 2) return skip('no_draw_saving');

  const density = piece.texture_density ?? record.texture_density ?? 'auto';
  const scale = scaleStep(copyScale(copy,record,plan));
  return {look:{asset, ...source, fix:record.fix || null, parts, apart:apart.sort(), density, scale, normals}, reason:null, hasBump};
}

const canonical = value => Array.isArray(value) ? value.map(canonical)
  : value && typeof value === 'object' ? Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]))
    : value;

export function lookKey(look) {
  const hash = fingerprint();
  hash.add(JSON.stringify([LOOK_VERSION, 'lossless-atlas', canonical(look)]));
  return hash.key();
}

const plannedLooks = new WeakMap();
const entries = catalogue => catalogue instanceof Map ? [...catalogue] : catalogue;

export function planLooks(plan, {records, materials, kit} = {}) {
  // Material watchers mutate the manifest in place. Stamp the inputs as well
  // as using plan identity so in-place edits and record replacements miss.
  const stamp = JSON.stringify([plan,entries(records),entries(materials),kit?.revision,
    kit?.materials,kit?.manifest,kit?.furniture,kit?.plantMixes || plantMixMap(),kit?.plantSpecies || plantSpeciesMap()]);
  const cached = plannedLooks.get(plan);
  if (cached?.stamp === stamp) return cached.result;
  const groups = new Map(), looks = new Map(), byCopy = new Map(), skipped = new Map(), sources = new Map();
  const known = {...kit?.manifest, ...(materials instanceof Map ? Object.fromEntries(materials) : materials)};
  const baseKit = {...kit, manifest:known};
  const yardKit = materialKitWithRefs(baseKit,yardMaterialRefs(plan),known);
  const buildingKits = new Map((plan.buildings || []).map(building => [building.id,
    materialKitWithRefs(baseKit,buildingMaterialRefs(plan,building,baseKit),known)]));
  for (const copy of modelCopies(plan, kit)) {
    const effectiveKit = copy.host.kind === 'fixture' ? baseKit : buildingKits.get(copy.host.building) || yardKit;
    const {look, reason} = copyLook(copy, lookup(records, copy.asset), undefined, plan, effectiveKit);
    if (!look) { skipped.set(copy.id, reason); continue; }
    const identity = lookKey({...look, density:'auto', scale:1});
    if (!groups.has(identity)) groups.set(identity, {look, ids:[], copy, kit:effectiveKit});
    const group = groups.get(identity);
    group.ids.push(copy.id);
    const requested = row => (row.density === 'auto' ? AUTO_DENSITY : row.density) * row.scale;
    if (requested(look) > requested(group.look)
        || requested(look) === requested(group.look) && (group.look.density === 'auto' && look.density !== 'auto'
          || (look.density === 'auto') === (group.look.density === 'auto') && look.scale > group.look.scale)) {
      Object.assign(group,{look,copy,kit:effectiveKit});
    }
  }
  for (const {look, ids, copy, kit} of groups.values()) {
    const key = lookKey(look);
    looks.set(key, look);
    sources.set(key, {copy,kit});
    for (const id of ids) byCopy.set(id, key);
  }
  const result = {looks, byCopy, skipped, sources};
  plannedLooks.set(plan,{stamp,result});
  return result;
}
