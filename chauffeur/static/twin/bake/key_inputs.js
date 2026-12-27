import { allPorches } from '../gutter_presence.js';
import { porchSides } from '../porch_sides.js';
import { authoredMaterialIds, fingerprint } from './geometry_key.js';
import { hasMultipleLineRuns } from '../live/fixture_geometry.js';
import { porchFireplace, porchFireplaceFrame } from '../porch_fireplaces.js';
import { fireplaceRoles } from '../fireplace_body.js';
import { porchFireplaceObstacles, hasCutFireplaceEnds } from '../porch_fireplace_obstacles.js';
import { dormerParentsMap, joinedSections, mitredSections, tuckedSections } from '../twin_roof.js';
import { matchingPorchRoom, porchRestsOnRoof, PORCH_SLAB_FT, POST_SLAB_FT } from '../twin_porch_foundation.js';
import { flatCeilingOn } from '../ceiling_slots.js';
import { bakeStage } from '../stage_settings.js';
import { flatCeilingRoofChanges } from '../ceiling_roof_changes.js';
import { floorPiece, runError, takesPanels, KITCHEN_DETAIL_UPPERS, UPPERS } from '../kitchen_runs.js';
import { cachedModelRecord } from '../twin_library.js';
import { resolvePart, occluderInputs } from '../model_parts.js';
import { materialParts } from './bindings.js';

// A non-stacked oven tower whose run upper top sits under 4 in above its oven
// fronts now draws a rail there instead of a sliver door.
const ovenRail=(r,e)=>e.type==='oven_tower'&&e.upper?.type!=='stacked'&&(r.kind??'kitchen')==='kitchen'&&(gap=>gap>0&&gap<4)(
  (r.uppers?.bottom_in??UPPERS.bottom_in[2])+(r.uppers?.height_in??UPPERS.height_in[2])-(e.variant==='double_oven'?84:72));

// Shared with the exact atlas/cache keys. Advance the generator stamp whenever
// generated receiving geometry changes (including changes outside atlas.js).
import { ATLAS_VERSION, ATLAS_WORKER_VERSION, chimneyFeetStamp } from './atlas_versions.js';
export { ATLAS_VERSION, ATLAS_WORKER_VERSION };
// Continuous exterior wall/slab contacts, below-plate gable clipping, door leaves
// leaving the atlas and real window panes change receiving/occluding geometry; rebake once.
export const BAKE_GENERATOR_VERSION = 'windows-wall-cap-1';

function hasRoofDeck(building) {
  const authored = building.roof?.sections || [];
  if (!authored.some(s => s.kind === 'flat' && s.state !== 'ghost' && s.state !== 'proposal')) return false;
  const porches = allPorches(building).filter(p => p.state !== 'ghost' && p.polygon?.length >= 3);
  if (!porches.length) return false;
  const levels = building.levels || [];
  const first = levels.reduce((first, level) => !first || level.elevation < first.elevation ? level : first, null);
  if (!first) return false;
  // Check the clipped surfaces the generator uses, including joined roofs.
  const sections = tuckedSections(mitredSections(joinedSections(authored)), levels, authored);
  return porches.some(porch => {
    const room = matchingPorchRoom(building, porch, first.id);
    const thickness = porch.foundation?.type === 'solid' ? PORCH_SLAB_FT : POST_SLAB_FT;
    return porchRestsOnRoof(porch, porch.floor + (room?.floor_offset_ft || 0) - thickness, sections);
  });
}

// The freshness fast path can reuse a persisted bake before hashing geometry.
// Keep the current stamp for open porches; only screened/railed houses
// invalidate their persisted bake once for the new framed sides, and only
// houses with an enclosed porch foundation for the flush skirt. Post/beam
// materials and feet UVs invalidate houses with non-solid foundations once;
// a porch with no stored foundation builds posts. Only ghosts skip the bake;
// a proposal porch's posts are baked receivers.
const generatorStamp = (plan, modelMirror = false) => {
  const porches = (plan?.buildings || []).flatMap(b => [...allPorches(b), ...(b.porches_detail || [])]);
  const dormerBuildings=(plan?.buildings || []).filter(b=>b.dormers?.some(d=>!['ghost','proposal'].includes(d.state))
    || dormerParentsMap((b.roof?.sections || []).filter(s=>!['ghost','proposal'].includes(s.state))));
  const openDormers=!!dormerBuildings.length;
  // The flat-plane cap changes baked receivers only in these buildings.
  const flatDormers=dormerBuildings.some(b=>b.rooms?.some(r=>
    !['ghost','proposal'].includes(r.state) && r.kind!=='porch' && flatCeilingOn(r)));
  // Only lines that change direction need a rebake for run-aligned rectangles.
  const lineCorners = Object.values(plan?.light_fixtures || {}).some(rows => rows.some(f => f.shape === 'line' && f.path?.length >= 3 && hasMultipleLineRuns(f)));
  const fireplaces = porches.filter(p => p?.state !== 'ghost' && p?.state !== 'proposal').flatMap(p => p?.fireplaces || []);
  const roomFireplaces = (plan?.buildings || []).flatMap(b => (b.fireplaces || []).filter(fp => !['ghost','proposal'].includes(fp.state)));
  const cutEnds = (plan?.buildings || []).some(b => [...allPorches(b), ...(b.porches_detail || [])].some(p => {
    if (['ghost','proposal'].includes(p?.state)) return false;
    const found = p?.id != null ? b.rooms?.find(r => r.id === p.id) : null;
    const room = found || { ...p, kind: 'porch', level: p?.level || b.levels?.[0]?.id };
    if (['ghost','proposal'].includes(room.state) || !room.polygon?.length) return false;
    return (p.fireplaces || []).some(fp => {
      if (['ghost','proposal'].includes(fp.state)) return false;
      const frame = porchFireplaceFrame(b, room, fp), parsed = porchFireplace(fp);
      return frame && hasCutFireplaceEnds(frame, parsed, porchFireplaceObstacles(b, room, p, frame, parsed));
    });
  }));
  const shutters = (plan?.buildings || []).some(b => b.openings?.some(o => o.state !== 'ghost' && o.kind === 'window' && o.shutters));
  return BAKE_GENERATOR_VERSION + (openDormers ? '+dormer-open-1' : '')
    // Glow changes receivers; the inset bar source and safe cord fitting also need a fresh bake.
    + (Object.values(plan?.light_fixtures||{}).some(rows=>rows.some(f=>['house_sconce','house_vanity_bar','house_pendant'].includes(f.model?.replace(/^polyhaven:/,''))))
      || [...(plan?.buildings||[]).flatMap(b=>b.items||[]),...(plan?.site?.furniture||[])].some(i=>(i.asset||i.model)?.replace(/^polyhaven:/,'')==='house_sconce') ? '+vanity-lamps-2' : '')
    + ((plan?.buildings||[]).some(flatCeilingRoofChanges) ? '+flat-ceiling-bearing-1' : '')
    + (flatDormers ? '+dormer-flat-1' : '')
    + (porches.some(p => porchSides(p).type !== 'open') ? '+porch-sides-1' : '')
    + (porches.some(p => p?.foundation?.type === 'enclosed') ? '+porch-skirt-2' : '')
    + (porches.some(p => p && p.state !== 'ghost' && p.foundation?.type !== 'solid') ? '+porch-posts-1' : '')
    + ((plan?.buildings || []).some(hasRoofDeck) ? '+roof-deck-supports-1' : '')
    + (porches.some(p => p?.state !== 'ghost' && p?.state !== 'proposal' && (p?.doors || []).length > 0) ? '+porch-doors-1' : '')
    + (fireplaces.length ? (fireplaces.some(fp => !porchFireplace(fp).model) ? '+porch-fireplaces-4' : '+porch-fireplaces-3') : '')
    + (roomFireplaces.length ? '+room-fireplaces-1' : '')
    + ((plan?.buildings||[]).some(b=>b.items?.some(i=>i.state!=='ghost'&&i.host?.fireplace)) ? '+fireplace-items-1' : '')
    + ((plan?.buildings||[]).some(b=>b.items?.some(i=>i.state!=='ghost'&&i.host?.piece)) ? '+piece-host-1' : '')
    + ([...(plan?.site?.furniture||[]),...Object.values(plan?.light_fixtures||{}).flat()].some(i=>!['ghost','proposal'].includes(i.state)&&(i.host?.piece?.site===true || [i.anchor,...i.anchors || []].some(a=>a?.host?.kind==='piece'&&a.host.site===true))) ? '+yard-piece-host-1' : '')
    + ((plan?.buildings||[]).some(b=>b.items?.some(i=>!['ghost','proposal'].includes(i.state)&&i.asset?.startsWith('import-')&&i.host?.wall)) ? '+import-wall-mount-1' : '')
    + (plan?.site?.fireplaces?.some(fp=>!['ghost','proposal'].includes(fp.state)) ? '+yard-fireplaces-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!floorPiece(r)&&!['ghost','proposal'].includes(r.state)&&runError(b,r)===null)) ? '+runs-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='built_in'&&!['ghost','proposal'].includes(r.state)&&runError(b,r)===null)) ? '+built-ins-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='bath'&&!['ghost','proposal'].includes(r.state)&&runError(b,r)===null)) ? '+bath-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>['kitchen','island'].includes(r.kind??'kitchen')&&!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>['cooktop','rangetop'].includes(e.type)&&e.model)&&runError(b,r)===null)) ? '+cooktop-rest-2' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>['kitchen','island'].includes(r.kind??'kitchen')&&!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.type==='rangetop'&&e.variant==='doors')&&runError(b,r)===null)) ? '+rangetop-doors-1' : '')
    + (modelMirror ? '+model-mirror-part-1' : '')
    + (Object.values(plan?.light_fixtures||{}).some(rows=>rows.some(f=>f.shape==='model'&&(f.scale_axes||f.pendant_drop_ft!=null))) ? '+vanity-fixtures-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='bath'&&!['ghost','proposal'].includes(r.state)&&runError(b,r)===null&&(r.materials?.pan||(r.elements||[]).some(e=>e.tile_top||e.frame||e.trim||e.front||e.type==='shower'||e.type==='tub'&&e.shower==='glass')))) ? '+shower-frame-3' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='bath'&&!['ghost','proposal'].includes(r.state)&&runError(b,r)===null&&r.elements?.some(e=>e.type==='shower'&&(e.bench||e.fixtures)))) ? '+shower-fixtures-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='bath_floor'&&!['ghost','proposal'].includes(r.state)&&runError(b,r)===null&&r.elements?.some(e=>e.filler==='back'))) ? '+tub-back-filler-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&runError(b,r)===null&&(r.kind==='bath_floor'||r.kind==='bath'&&(r.elements||[]).some(e=>['toilet','tub','shower'].includes(e.type))))) ? '+bath-wet-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&(r.kind==='island'||!!r.extension)&&runError(b,r)===null)) ? '+islands-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>(r.kind??'kitchen')==='kitchen'&&!['ghost','proposal'].includes(r.state)&&(r.backsplash==='full'||r.elements?.some(e=>e.upper?.hutch===true||e.upper?.type==='hutch'||KITCHEN_DETAIL_UPPERS.includes(e.upper?.type)))&&runError(b,r)===null)) ? '+kitchen-details-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.type==='sink'||e.model||e.faucet_model||e.upper?.model||e.upper?.type==='microwave'||e.backsplash==='full')&&runError(b,r)===null)) ? '+kitchen-fixtures-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>['kitchen','island'].includes(r.kind??'kitchen')&&!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>['rangetop','beverage_fridge','wine_column','appliance_bay'].includes(e.type)||e.forward_in>0||e.type==='filler'&&e.variant==='fluted'||e.alcove===true||e.type==='sink'&&e.style==='apron')&&runError(b,r)===null)) ? '+kitchen-appliances-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>takesPanels(e)&&(e.panels??'both')!=='none')&&runError(b,r)===null)) ? '+appliance-panels-1+panels-outside-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='built_in'&&!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.type==='laundry'&&e.variant==='single')&&runError(b,r)===null)) ? '+laundry-single-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='island'&&!['ghost','proposal'].includes(r.state)
      // Even default back rows and the moved legacy back-seating legs are receivers too.
      &&(r.faces==='both'||['left','right'].some(k=>['full_panel','cabinet','shelves'].includes(r.ends?.[k])||(r.seating?.side??'back')==='back'&&r.ends?.[k]==='legs')||r.ends?.depth_in!=null)
      &&runError(b,r)===null)) ? '+island-back-ends-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='island'&&r.form==='table'&&!['ghost','proposal'].includes(r.state)&&runError(b,r)===null)) ? '+island-table-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.upper?.glass||['oven_tower','pantry','wine_column','fridge'].includes(e.type)&&e.upper?.type==='stacked'||ovenRail(r,e))&&runError(b,r)===null)) ? '+stacked-tall-glass-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.model||e.upper?.model||e.faucet_model)&&runError(b,r)===null)) ? '+run-model-mount-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>['oven_tower','wine_column'].includes(e.type)&&e.model||e.upper?.type==='microwave'&&e.upper.model)&&runError(b,r)===null)) ? '+opening-fit-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>['fridge','dishwasher','beverage_fridge'].includes(e.type)&&e.model)&&runError(b,r)===null)) ? '+opening-fit-2' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.faces==='end')&&runError(b,r)===null)) ? '+run-end-turn-2' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>(r.kind??'kitchen')==='kitchen'&&!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.type==='filler'&&(e.upper?.type??'filler')==='filler')&&runError(b,r)===null)) ? '+run-filler-upper-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='island'&&!['ghost','proposal'].includes(r.state)&&['left','right'].some(k=>['cabinet','shelves'].includes(r.ends?.[k]))&&runError(b,r)===null)) ? '+island-end-behind-4' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>r.kind==='island'&&r.form!=='table'&&!['ghost','proposal'].includes(r.state)&&(r.faces==='both'||['left','right'].some(k=>['cabinet','shelves'].includes(r.ends?.[k])))&&runError(b,r)===null)) ? '+island-doors-21-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.upper?.hutch===true||e.upper?.type==='hutch')&&runError(b,r)===null)) ? '+hutch-upper-1' : '')
    + ((plan?.buildings||[]).some(b=>(b.runs||[]).some(r=>!['ghost','proposal'].includes(r.state)&&r.elements?.some(e=>e.type==='fridge'&&(e.variant??'bare')==='bare'&&((e.panels??'both')!=='none'||e.alcove&&(e.forward_in??0)>0))&&runError(b,r)===null)) ? '+fridge-panels-flush-1' : '')
    + ([...fireplaces,...roomFireplaces].some(fp => porchFireplace(fp).model) ? '+fireplace-model-fit-1' : '')
    + (fireplaces.length ? '+fireplace-battens-1' : '')
    + (cutEnds ? '+mantel-ends-1' : '')
    + ([...fireplaces,...roomFireplaces].some(fp => !['ghost','proposal'].includes(fp.state) && (porchFireplace(fp).band_in > 0 || fp.mantel?.style === 'full')) ? '+fireplace-full-1' : '')
    + (lineCorners ? '+line-corners-1' : '')
    + (shutters ? '+shutters-1' : '')
    + (plan?.site?.grade_marks?.length ? '+marks-over-pads-1' : '')
    + ((plan?.buildings || []).some(b => b.stairs?.some(s => !['ghost', 'proposal'].includes(s.state))) ? '+stair-wall-fit-2' : '')
    + chimneyFeetStamp(plan);
};

const hash = value => { const h = fingerprint(); h.add(JSON.stringify(value)); return h.key(); };
const materialFields = e => [e.revision ?? null, e.params?.tint ?? null, e.params?.alpha_mode || 'opaque',
  e.params?.opacity ?? null, e.params?.alpha_cutoff ?? null];

function mirrorModels(view) {
  const plan = view.bakePlan || view.plan;
  // Only marked bath uppers change the old model receiver/occluder inputs.
  // Resolve the same record and copy overrides as the drawing path; frame-only
  // models and other rooms retain their existing persisted bake keys.
  return (plan?.buildings || []).flatMap(b => (b.runs || []).flatMap(r => {
    if (r.kind !== 'bath' || ['ghost','proposal'].includes(r.state) || runError(b,r) !== null) return [];
    return (r.elements || []).flatMap((e,i) => {
      const u=e.upper,record=u?.model && ['mirror','medicine'].includes(u.type)
        && cachedModelRecord(u.model,{manifest:view.materialManifest || view.kit?.manifest || {}});
      if (!record?.parts?.some(p => resolvePart(p,record.materials,r.model_materials).material === 'mirror')) return [];
      return [{id:[b.id,r.id,i],record,copy:r.model_materials}];
    });
  }));
}

function mirrorInputs(view, models) {
  return models.flatMap(({id,record,copy}) => {
    const inputs=occluderInputs(record,copy,view.materialManifest);
    return inputs ? [['model-mirror-part',...id,inputs]] : [];
  });
}

export function keyInputs(view) {
  const plan = view.bakePlan || view.plan, mirrors = mirrorModels(view);
  // reach.js uses colour, material id and revision; alpha classification also
  // controls which surfaces exist. Never inspect drawn/faded editor materials.
  const materials = Object.entries(view.materialManifest || {}).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0)
    .map(([id, e]) => [id, ...materialFields(e)]);
  materials.push(...mirrorInputs(view, mirrors));
  // Site (lat/lon/bearing) only drives sun and sky; it never feeds the atlas key.
  const stage = view.bakeStage || (view.stage && bakeStage(plan, view.stage));
  return { atlas: ATLAS_VERSION, worker: ATLAS_WORKER_VERSION, generator: generatorStamp(plan,mirrors.length > 0),
    planGenerator: plan?.generatorVersion ?? null, materials: hash(materials),
    stage: hash([stage?.centre ?? null, stage?.radius ?? null]) };
}
export const sameKeyInputs = (a, b) => !!a && !!b && JSON.stringify(a) === JSON.stringify(b);

function materialStamp(catalogue, id) {
  return Object.hasOwn(catalogue, id) ? hash(materialFields(catalogue[id])) : 'missing';
}

// Only the full-detail bake can enumerate the receivers, including proxies
// and materials for details that a viewer tier may leave out.
export function receiverMaterialInputs(view, layout) {
  const catalogue = view.materialManifest || {}, ids = new Set();
  for (const chart of layout.charts) for (const {mesh} of materialParts(chart)) {
    const {materialId, bakeMaterialId} = mesh.material.userData;
    const id = materialId || bakeMaterialId;
    if (id) ids.add(id);
  }
  for (const id of authoredMaterialIds(view.bakePlan || view.plan))
    if (!Object.hasOwn(catalogue, id)) ids.add(id);
  return {materials: Object.fromEntries([...ids].sort().map(id => [id, materialStamp(catalogue, id)])),
    mirrors: hash(mirrorInputs(view, mirrorModels(view)))};
}

// The exact baker can see the full-detail bindings, neutral shadow casters,
// and any settled model casters. A finish can be relevant before it receives a
// chart (for example an alpha finish that can become opaque in another kit).
export function receiverKitRoles(view, atlas, copies, records) {
  const kit = view.kitMaterials || {}, plan = atlas.room.plan;
  const ids = authoredMaterialIds(plan);
  const meshes = new Set();
  for (const chart of atlas.room.charts) {
    meshes.add(chart.mesh);
    for (const {mesh} of chart.proxies || []) meshes.add(mesh);
    for (const {mesh} of materialParts(chart)) meshes.add(mesh);
  }
  for (const root of new Set([atlas.sourceRoot || view.scene, view.bake?.receiverModelRoot?.()]))
    root?.traverse(mesh => { if (mesh.isMesh) meshes.add(mesh); });
  for (const mesh of meshes) for (const material of [].concat(mesh.material || [])) {
    if (!material) continue;
    const {materialRole, materialId, bakeMaterialId, materialRef} = material.userData;
    for (const id of [material.name, materialRole, materialId, bakeMaterialId, materialRef?.id, materialRef?.asset])
      if (id) ids.add(id);
  }
  // Some yard surfaces take the kit role directly from a string selector.
  const site = plan?.site;
  for (const item of [site?.pool, ...(site?.hardscape || []), ...(site?.beds || []), ...(site?.edges || [])])
    if (typeof item?.material === 'string') ids.add(item.material);
  // A missing fireplace role ahead of the current finish can take over on a
  // kit edit. Yard selectors above already record their preferred role.
  const built = piece => !['ghost', 'proposal'].includes(piece.state);
  if (site?.fireplaces?.some(built)) fireplaceRoles({materials:kit}, role => ids.add(role));
  for (const building of plan?.buildings || []) {
    const porches = [...allPorches(building), ...(building.porches_detail || [])];
    if (building.fireplaces?.some(built) || porches.some(porch => built(porch) && porch.fireplaces?.some(built))) {
      fireplaceRoles({materials:{...kit, ...plan.materials, ...building.materials}}, role => ids.add(role));
    }
  }
  for (const copy of copies) {
    const model = records[copy.asset];
    for (const part of model?.parts || []) {
      const {material} = resolvePart(part, model.materials, copy.model_materials);
      if (material) ids.add(material);
    }
  }
  // A selected asset can resolve through more than one alias. Keep them all
  // when the material seen by the baker cannot distinguish their provenance.
  const roles = new Set(ids);
  for (const [role, ref] of Object.entries(kit))
    if (ids.has(ref?.id) || ids.has(ref?.asset)) roles.add(role);
  return [...roles].filter(id => id.length > 0 && id.length <= 256).sort();
}

export function viewerKeyInputsMatch(manifest, view) {
  if (!manifest?.keyInputs) return false;
  const current = keyInputs(view);
  if (sameKeyInputs(manifest.keyInputs, current)) return true;
  const proof = manifest.receiverMaterials;
  if (!proof?.materials || typeof proof.materials !== 'object' || Array.isArray(proof.materials) ||
      !sameKeyInputs({...manifest.keyInputs, materials: current.materials}, current)) return false;
  const catalogue = view.materialManifest || {};
  return proof.mirrors === hash(mirrorInputs(view, mirrorModels(view))) &&
    Object.entries(proof.materials).every(([id, stamp]) => materialStamp(catalogue, id) === stamp);
}
