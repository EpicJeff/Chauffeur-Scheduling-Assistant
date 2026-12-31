import { plantMixMap } from '../plant_mixes.js';
import { porchSides } from '../porch_sides.js';
import { isSceneSearchTarget } from './scene_search_target.js';
import { roomInQuestion } from './room_context.js';
import { slotDragTarget, sendSlotDrag } from './slot_row.js';
import { snapValue } from './snap.js';
import { createTypedValue } from './typed_value.js';
import { applyLocal } from './local_ops.js';
import { DRAG_THRESHOLD_PX } from './picking.js';
import * as THREE from 'three';
import { svgIcon } from '../live/glance_icons.js';
import { icon as equipmentIcon } from './icons.js';
// Rail glyphs drawn at the glance icons' size and stroke, so the Items row matches.
const railIcon=name=>{const svg=equipmentIcon(name);svg.setAttribute('width','24');svg.setAttribute('height','24');svg.setAttribute('stroke','#d1d9e6');return svg;};
import { contains, FT, allPorches, PICK_LAYER } from '../twin_generator.js';
import { findPiece } from './piece_operations.js';
import { ITEM_PARTS, kindRow } from '../surface_kinds.js';
import { supportMaterialSurface } from '../support_material.js';
import { undersideMaterialSurface } from '../underside_material.js';
import { isSupported } from '../roof_supports.js';
import { groundAt, buildingGround, inPolygon, edgeDistance } from '../twin_ground.js';
import { kitMaterial, loadModel, disposeObject } from '../twin_library.js';
import { createThumbnailRenderer } from '../model_thumbnails.js';
import { plantSpeciesMap } from '../plant_species.js';
import { rememberImport, forgetImport, libUrl, materialUrl, modelRecord } from '../twin_library.js';
import { mountImports } from './imports.js';
import { mountOnlineModels, addOnline, onlineImportOptions, sourceLine } from '../online_models.js';
import { objectShown, objectOperation, siteRecords, siteRecord, sitePoints, siteShapeKinds } from '../objects.js';
import { pathSurfacePolygons } from '../path_shapes.js';
import { request, report } from './api.js';
import { lotPoint } from './point_snap.js';
import { prepareModelParts } from './model_records.js';
import { fixtureModelHit } from '../fixture_models.js';
import { cleanerEntries, cleanerKind } from '../live/cleaner_models.js';
import { mowerEntries, mowerKind } from '../live/mower_models.js';
import { roomFireplace, roomFireplaceFrame } from '../room_fireplaces.js';
import { hostPoint, sameHostSurface } from '../twin_hosts.js';
import { pieceFrame, pieceVector, pieceRecord, PIECE_KINDS, sitePieceRefs } from '../piece_frames.js';
import { pieceRenderMeshes, pieceRayHit, pieceRenderMeshIndex, pieceHostKey, sitePieceRayHit } from '../piece_host_reseat.js';
import { hostedLampTransform } from '../model_anchors.js';

export function sitePieceSurfaceAt(plan,picked,ray,scene,{cache=null}={}){
  const id=picked.id || picked.pieceId;
  const kinds={pad:'pad',terraces:'pad',hardscape:'pad',retaining_wall:'retaining_wall',fence:'fence',pool:'pool',spa:'spa',fire_pit:'fire_pit',fireplaces:'yard_fireplace'};
  if(!kinds[picked.kind] || picked.part==='water')return null;
  cache ||= {};
  if(cache.plan!==plan || cache.scene!==scene){
    scene.updateMatrixWorld(true);
    Object.assign(cache,{plan,scene,index:pieceRenderMeshIndex(scene,{plan}),targets:new Map()});
  }
  const key=JSON.stringify([kinds[picked.kind],id]);
  if(!cache.targets.has(key)){
    const refs=sitePieceRefs(plan).filter(r=>r.id===id&&r.kind===kinds[picked.kind]&&pieceFrame(plan,r));
    cache.targets.set(key,{refs,meshes:[...new Set(refs.flatMap(ref=>cache.index.get(pieceHostKey(null,ref)) || []))]});
  }
  const {refs,meshes}=cache.targets.get(key),pickedHit=sitePieceRayHit(ray,meshes,refs,plan);
  if(pickedHit?.hit?.face){
    const {ref,hit}=pickedHit,f=pieceFrame(plan,ref);
    const point=[hit.point.x/FT,-hit.point.z/FT,hit.point.y/FT];
    const n=hit.face.normal.clone().applyMatrix3(new THREE.Matrix3().getNormalMatrix(hit.object.matrixWorld)).normalize(),normal=[n.x,-n.z,n.y];
    return {plan,building:null,kind:'piece',piece:pieceRecord(plan,ref),ref,point,normal,label:ref.kind.replaceAll('_',' '),
      local:{at:pieceVector({yaw_deg:-f.yaw_deg},point.map((v,i)=>v-f.origin[i])),normal:pieceVector({yaw_deg:-f.yaw_deg},normal)}};
  }
  return null;
}

export function pieceSurfaceAt(building, picked, ray, scene, {worldToLocal, worldNormalToLocal = n=>[n.x,-n.z,n.y], cache = null} = {}) {
  if (!building) return null;
  let ref={kind:picked.kind,id:picked.id || picked.pieceId};
  if (ref.kind.startsWith('porch_')) ref.porch=picked.parentPieceId || picked.porchId;
  if (['porch_side','porch_floor_edge'].includes(ref.kind) || ref.kind==='porch_post' && !pieceFrame(building,ref))
    ref={kind:'porch',id:ref.porch || picked.parentPieceId || picked.porchId || ref.id};
  const frame=pieceFrame(building,ref),piece=pieceRecord(building,ref);
  if (!frame || !piece) return null;
  const key=JSON.stringify([building.id,ref.kind,ref.id,ref.porch]);
  if(!cache || cache.key!==key || cache.building!==building || cache.scene!==scene) {
    scene.updateMatrixWorld(true);
    const meshes=pieceRenderMeshes(scene,building.id,ref);
    if(cache)Object.assign(cache,{key,building,scene,meshes});
    else cache={meshes};
  }
  const hit=pieceRayHit(ray,cache.meshes,building.id,ref);
  if (!hit?.face) return null;
  const point=worldToLocal(hit.point);
  const n=hit.face.normal.clone().applyMatrix3(new THREE.Matrix3().getNormalMatrix(hit.object.matrixWorld)).normalize();
  const normal=worldNormalToLocal(n),inverse={...frame,yaw_deg:-frame.yaw_deg};
  const labels={run:piece.kind==='built_in'?'Built-in':'Kitchen run',porch:'Porch',porch_fireplace:'Porch fireplace',porch_post:'Porch post',porch_stair:'Porch stair',porch_door:'Porch door',stair:'Stair',chimney:'Chimney'};
  return {building,kind:'piece',piece,ref,level:frame.level,point,normal,
    local:{at:pieceVector(inverse,point.map((v,i)=>v-frame.origin[i])),normal:pieceVector(inverse,normal)},label:piece.name || labels[ref.kind]};
}

// Every body hit (including a mantel or side) projects to the front plane.
export function fireplaceSurface(building, piece, point) {
  const wall = building.walls?.find(w => w.id === piece.host.wall && w.state !== 'ghost');
  if (!wall || piece.state === 'ghost' || !point) return null;
  const d = wall.to.map((v, i) => v - wall.from[i]), length = Math.hypot(...d);
  if (!length) return null;
  const at = point.slice(0, 2).reduce((n, v, i) => n + (v - wall.from[i]) * d[i] / length, 0) - piece.at;
  const level = building.levels?.find(l => l.id === wall.level);
  const elevation = level?.elevation || 0;
  const z = Math.max(0, Math.min(wall.height ?? level?.ceiling ?? 9, point[2] - elevation));
  const room = roomFireplaceFrame(building, piece)?.room;
  return {building, kind:'fireplace', piece, level:wall.level, room,
    point:hostPoint(building, {fireplace:piece.id, at, z}),
    label:`${room?.name || room?.id || 'Room'} fireplace`};
}

// Yard furniture can return to free ground placement after a surface drop.
export function itemDragOperation(surface, building, item) {
  if(!building&&surface?.ref?.site===true || item.host?.piece?.site===true){
    if(!building&&['ground','lawn'].includes(surface?.kind))
      return {op:'move_site_item',list:'furniture',id:item.id,host:null,at:surface.point.slice(0,2)};
    if(surface?.ref?.site!==true)throw new Error('A site item needs a yard surface.');
    if((item.pitch || item.roll)&&!sameHostSurface(item.host,{piece:surface.ref}))throw new Error('Clear pitch and roll before choosing a host surface.');
    return {op:'move_site_item',list:'furniture',id:item.id,host:{piece:{...surface.ref},at:[...surface.local.at],normal:[...surface.local.normal]}};
  }
  if (['room','ground'].includes(surface?.kind) && !item.host?.piece) return null;
  if (!item.host || !['wall','fireplace','piece','room','ground'].includes(surface?.kind)
      || surface.building?.id !== building.id) return null;
  if(item.elevation && ['wall','fireplace','piece'].includes(surface.kind))
    surface={...surface,point:surface.point.map((v,i)=>v-(i===2?item.elevation:0))};
  if(surface.kind==='piece') {
    const f=pieceFrame(building,surface.ref);
    surface={...surface,local:{...surface.local,at:pieceVector({...f,yaw_deg:-f.yaw_deg},surface.point.map((v,i)=>v-f.origin[i]))}};
  }
  const {host} = itemOperation(surface, {id:item.asset, kind:'furniture'});
  if ((item.pitch || item.roll) && !sameHostSurface(item.host,host))
    throw new Error('Clear pitch and roll before choosing a host surface.');
  return {op:'move_hosted',building:building.id,id:item.id,host};
}
import { markEditorOverlay } from '../view_modes.js';

import { materialName, describeMaterial, readLibraryCatalog, surfaceDescription } from './material_catalog.js';
import { resolveSurfaceMaterial } from '../surface_material.js';
import { planes } from '../twin_roof.js';
export { materialName } from './material_catalog.js';
export const libraryMaterialHref = id => (window.chfBase ?? '../') + 'house/library?material=' + encodeURIComponent(id);
export const libraryModelHref = id => (window.chfBase ?? '../') + 'house/library?model=' + encodeURIComponent(id);
export const libraryPlantHref = id => (window.chfBase ?? '../') + 'house/library?plant=' + encodeURIComponent(id);

export function porchSidesLine(porch) {
  const {type, lower, rail_in} = porchSides(porch);
  const count=porch?.doors?.length || 0, doors=count?`, ${count} door${count===1?'':'s'}`:'';
  const fires=porch?.fireplaces?.length || 0, fireplaces=fires?`, ${fires} fireplace${fires===1?'':'s'}`:'';
  return (type === 'open' ? 'Open' : `${type === 'screened' ? 'Screened' : 'Railing'}, ${lower.replace('_', ' ')} ${type === 'screened' ? 'below' : 'at'} ${rail_in} in`)+doors+fireplaces;
}

export function contextPoint(plan, building, point) {
  const at = lotPoint(point);
  if (!building) return at;
  const angle = -(building.rotation || 0) * Math.PI / 180;
  const x = at[0] - (building.position?.[0] || 0), y = at[1] - (building.position?.[1] || 0);
  return [x * Math.cos(angle) - y * Math.sin(angle), x * Math.sin(angle) + y * Math.cos(angle),
    at[2] - (building.base || 0) - buildingGround(plan, building)];
}

export function wallFace(building, wall, side) {
  const [a, b] = [wall.from, wall.to], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const sign = side === 'left' ? 1 : -1, offset = (wall.thickness || 0) / 2 + .05;
  const point = [(a[0] + b[0]) / 2 - sign * (b[1] - a[1]) / length * offset,
    (a[1] + b[1]) / 2 + sign * (b[0] - a[0]) / length * offset];
  const room = building.rooms?.find(r => r.level === wall.level && r.state !== 'ghost' && contains(r.polygon, point));
  return { room, role: wall.exterior && !room ? 'siding' : 'interior_wall' };
}

// Context material commands need the drawn triangle, rather than the larger
// selection proxy. mergeStatic retains its owner/receiving part in snapRanges.
// Keep this separate from surfaceAt: material drops retain their scope menu.
export function contextSurfaceForHit(plan, hit) {
  const object = hit?.object;
  if (!object) return null;
  const ranges = object.userData.snapRanges || object.geometry?.userData?.snapRanges;
  const offset = (hit.faceIndex ?? 0) * 3;
  let data = ranges?.find(range => offset >= range.start && offset < range.start + range.count);
  if (!data && hit.instanceId !== undefined) data = object.userData.instances?.[hit.instanceId]
    || object.userData.instancePiece?.(hit.instanceId);
  if (!data) for (let node = object; node && !data; node = node.parent)
    if (node.userData.kind && node.userData.pieceId) data = node.userData;
  if (!data || data.ghost || data.terrain || !data.pieceId) return null;
  const aliases = { bed: 'beds', edge: 'edges', retaining_wall: 'terraces', pad: 'terraces', yard_room: 'yard_rooms', mow_zone: 'mow_zones' };
  let kind = aliases[data.kind] || data.kind;
  const bid = data.buildingId || data.building;
  const building = plan.buildings?.find(b => b.id === bid);
  const id = data.pieceId;
  const record = findPiece(plan, id, bid);
  const piece = kind === 'terraces' ? plan.site?.terraces?.find(p => p.id === id) : record?.piece;
  if (!piece) return null;
  const material = Array.isArray(object.material) ? object.material[hit.face?.materialIndex || 0] : object.material;
  const renderedMaterialId = material?.userData?.materialId || material?.userData?.bakeMaterialId;
  const point = hit.point?.toArray ? hit.point.toArray() : hit.point;
  const localPoint = point && contextPoint(plan, building, point);
  let slot = data.bakePart || data.part || '';
  if (kind === 'terraces') {
    const match = slot.match(/^edge:(\d+):(face|cap|riser|tread|rail)$/);
    if (match) {
      const edge = piece.edges?.[Number(match[1])], receiver = edge?.wall ? 'wall' : edge?.stair ? 'stair' : null;
      slot = receiver ? `edge:${match[1]}:${receiver}:${match[2] === 'rail' ? 'rail:rail' : match[2]}` : '';
    }
  } else if (kind === 'hardscape') slot = slot === 'pavers' ? 'surface' : slot.startsWith('curb:') ? 'edging' : slot;
  else if (kind === 'wall' && localPoint) {
    const dx = piece.to[0] - piece.from[0], dy = piece.to[1] - piece.from[1];
    if (!['left', 'right'].includes(slot)) {
      if (hit.face?.normal) {
        const normal = hit.face.normal.clone().transformDirection(object.matrixWorld);
        const angle = -(building.rotation || 0) * Math.PI / 180;
        const nx = normal.x * Math.cos(angle) + normal.z * Math.sin(angle);
        const ny = normal.x * Math.sin(angle) - normal.z * Math.cos(angle);
        slot = dx * ny - dy * nx >= 0 ? 'left' : 'right';
      } else slot = dx * (localPoint[1] - piece.from[1]) - dy * (localPoint[0] - piece.from[0]) >= 0 ? 'left' : 'right';
    }
  } else if (kind === 'room') slot = slot.includes('ceiling') ? 'ceiling' : 'floor';
  else if (kind === 'roof') {
    if (building?.dormers?.some(p => p.id === id)) { kind = 'dormer'; slot = 'roof'; }
    else {
      const section = building?.roof?.sections?.find(p => p.id === id) || piece;
      if (slot.startsWith('support:')) slot = 'support';
      else if (section.rect && localPoint) {
        const [x, y] = localPoint;
        const plane = planes(section).reduce((best, candidate) => !best
          || candidate[0] * x + candidate[1] * y + candidate[2] < best[0] * x + best[1] * y + best[2] ? candidate : best, null);
        slot = plane?.edge != null ? `plane:${plane.edge}` : 'roof';
      } else slot = 'roof';
    }
  } else if (kind === 'porch') slot = ({ foundation: 'foundation:solid', 'foundation-posts': 'foundation:posts', 'foundation-beams': 'foundation:beams', 'foundation-skirt': 'foundation:skirt' })[slot] || slot;
  // Some authored models retain only material identity, not named subparts.
  // That identity still names the exact drawn look; the inventory/resolver
  // remains responsible for selecting owning pieces and matched editable slots.
  return { kind, piece, building, slot: slot || undefined, point: localPoint, renderedMaterialId };
}

// Each line names its material and where it comes from. `clear` is set when the
// surface itself holds it (Clear returns it to the inherited one); `reset` is the
// building's or the floor's own role, cleared from the card (I4); `surface` is
// the surface assigned by the row (the 3D drop keeps its scope chooser).
export function materialLines(record, plan, kit) {
  const { piece, building } = record;
  const kind = record.kind === 'roof' && building?.dormers?.some(d => d.id === piece.id) ? 'dormer' : record.kind;
  if (!building) return [];
  const level = building.levels?.find(l => l.id === piece.level) || (['roof','dormer'].includes(kind)
    ? [...(building.levels || [])].filter(l => l.elevation + .5 < piece.plate).sort((a,b) => b.elevation-a.elevation)[0] : null);
  const line = (label, role, override, target, roomMaterial, surface, extra = {}) => {
    const descriptor = () => ({ role, ref: override, building, level, ...extra,
      ...(extra.itemColour && !override?.id ? {building:null,level:null} : {}) });
    const description = () => {
      const itemColour = extra.itemColour && !override?.id;
      const result = surfaceDescription(itemColour ? {} : plan, descriptor(), kit);
      if (itemColour) result.current.id = null; // A raw item colour has no Library tile to reveal.
      return result;
    };
    const reset = override || roomMaterial ? null
      : level?.materials?.[role] ? { target: { level: level.id, role }, label: 'Clear for this floor' }
        : building.materials?.[role] ? { target: { building: building.id, role }, label: 'Clear for the building' } : null;
    const result = { label, get current() { return description().current; }, get text() { return description().text; },
      get inherited() { return description().inherited; }, get ref() { return override; }, get resolved() { return description().ref; },
      target, get clear() { return !!override; }, reset: target.part ? null : reset };
    // Not enumerable: the card compares lines as text, never whole buildings.
    Object.defineProperty(result, 'surface', { value: { building, piece, kind, role, level: level?.id || piece.level, ...surface } });
    Object.defineProperty(result, 'setRef', { value: ref => { override = ref; } });
    return result;
  };
  const itemLine = (part, item = piece, targetKind = kind) => {
    const row = kindRow(part), fallback = row.fallback;
    const itemLevel = building.levels?.find(l => l.id === (item.level || building.walls?.find(w => w.id === item.wall)?.level));
    const colour = part === 'cabinet' ? item.body : part === 'counter' ? item.top : null;
    const parent = fallback.role ? resolveSurfaceMaterial(plan, {role:fallback.role, building,
      level:part === 'garage_door' ? itemLevel : null, kit}) : null;
    const labels = { window_frame: 'Frame', pane: 'Pane', door: 'Door', door_hardware: 'Hardware', screen: 'Screen', stair_tread: 'Treads', stair_riser: 'Risers', stair_rail: 'Rail', stair_baluster: 'Balusters', stair_newel: 'Newels', stair_knee_wall: 'Knee wall', counter: 'Counter' };
    const target = { [targetKind]: item.id, part };
    return line(labels[part] || row.label, part, item.materials?.[part], target, null,
      { kind: targetKind, piece: item, target, label: `${item.name || item.kind || targetKind} ${labels[part] || row.label}` },
      { level:itemLevel, itemColour:!!colour, fallback:colour ? {ref:{id:`Item colour ${colour}`,color:colour},source:{kind:'kit',id:`Item colour ${colour}`}} : parent,
        defaultRef:{id:fallback.builtin || fallback.look || 'ceramic'} });
  };
  if (kind === 'opening') {
    const parts = piece.kind === 'door' ? ['door', 'door_hardware', 'casing', 'window_frame', ...(['full_lite', 'half_lite', 'fifteen_lite'].includes(piece.door_style || (piece.glass === 'half' ? 'half_lite' : 'six_panel')) ? ['pane'] : [])]
      : piece.kind === 'garage' ? ['garage_door', ...(piece.style === 'full_view' || piece.lites === 'top' ? ['pane'] : []), 'window_frame', 'casing'] : piece.kind === 'passage' ? [] : ['window_frame', 'casing', 'pane', ...(piece.shutters ? ['shutter'] : []), ...(piece.shutters?.dogs && piece.shutters.style !== 'bahama' ? ['shutter_hardware'] : [])];
    return parts.filter(part => ITEM_PARTS.opening.includes(part)).map(part => itemLine(part));
  }
  if (kind === 'stair' && piece.railing) {
    const railing = piece.railing, look = railing.look || 'wood_spindles';
    const hasBalustrade = [railing.left ?? 'auto', railing.right ?? 'auto'].some(side => side === 'auto' || side === 'open') || railing.guard === true;
    return ['stair_tread', ...(piece.style === 'closed' ? ['stair_riser'] : []),
      ...((railing.left ?? 'auto') !== 'none' || (railing.right ?? 'auto') !== 'none' || railing.guard || piece.style === 'open' ? ['stair_rail'] : []),
      ...(hasBalustrade ? look === 'knee_wall' ? ['stair_knee_wall'] : ['stair_baluster', ...(look !== 'posts' ? ['stair_newel'] : [])] : [])]
      .filter(part => ITEM_PARTS.stair.includes(part)).map(part => itemLine(part));
  }
  if (kind === 'stair') return ['stair_tread', 'stair_riser', 'stair_rail'].filter(part => ITEM_PARTS.stair.includes(part)
    && (part !== 'stair_riser' || piece.style === 'closed')
    && (part !== 'stair_rail' || (piece.rail || 'none') !== 'none' || piece.style === 'open')).map(part => itemLine(part));
  if (['item', 'fixture'].includes(kind) && piece.rect) return (['counter', 'vanity'].includes(piece.kind) ? ['cabinet', 'counter']
    : piece.kind === 'shower' ? ['shower_tile', 'shower_glass'] : []).filter(part => ITEM_PARTS.fixture.includes(part)).map(part => itemLine(part, piece, 'item'));
  const porch = kind === 'room' && piece.kind === 'porch'
    ? [...allPorches(building), ...(building.porches_detail || [])].find(p => p.id === piece.id) || piece
    : kind === 'porch' ? piece
      : kind === 'porch_post' ? record.porch || [...allPorches(building), ...(building.porches_detail || [])].find(p => p.id === record.porchId) || null : null;
  if (kind === 'porch_post') return porch ? [itemLine('column', porch, 'porch')] : [];
  const porchLines = porch ? ITEM_PARTS.porch.filter(part => part !== 'screen' || porchSides(porch).type === 'screened').map(part => itemLine(part, porch, 'porch')) : [];
  if (kind === 'porch') return porchLines;
  if (kind === 'wall') return ['left', 'right'].map(side => {
    const face = wallFace(building, piece, side);
    // Which face a line speaks for: the room it faces, or the outside.
    const label = face.room ? face.room.name || 'Room' : face.role === 'siding' ? 'Outside' : 'Inside';
    // Room scope on an outside face refers to the room behind that wall.
    const room = face.room || wallFace(building, piece, side === 'left' ? 'right' : 'left').room;
    return line(label, face.role, piece.faces?.[side], { wall: piece.id, side }, face.room?.wall_material,
      { side, room, label: `${label.toLowerCase()} face` }, { room:face.room, roomRole:'wall' });
  }).filter(Boolean);
  if (kind === 'room') return [line('Floor', 'floor', piece.floor_material, { room: piece.id, surface: 'floor' }, null, { room: piece, surface: 'floor', label: 'floor' }),
    line('Ceiling', piece.kind === 'porch' ? 'porch_ceiling' : 'ceiling', piece.ceiling_material, { room: piece.id, surface: 'ceiling' }, null, { room: piece, surface: 'ceiling', label: 'ceiling' }),
    line('Walls', 'interior_wall', piece.wall_material, { room: piece.id, surface: 'walls' }, null, { room: piece, surface: 'walls', label: 'walls' }), ...porchLines].filter(Boolean);
  if (kind === 'roof') {
    const id = piece.roof || piece.id, authored = building.roofs?.find(r => r.id === id);
    const sections = (building.roof?.sections || []).filter(s => !s.dormer_of && (s.roof || s.id) === id);
    const roof = authored || piece, planeRows = [], seen = new Set();
    for (const section of sections.length ? sections : piece.rect ? [piece] : []) for (const plane of planes(section)) {
      if (plane.edge === null || seen.has(plane.edge)) continue;
      seen.add(plane.edge);
      const normals = {x0:[-1,0],x1:[1,0],y0:[0,-1],y1:[0,1]}, normal = normals[plane.side];
      const angle = (building.rotation || 0) * Math.PI / 180;
      const x = normal && normal[0]*Math.cos(angle)-normal[1]*Math.sin(angle), y = normal && normal[0]*Math.sin(angle)+normal[1]*Math.cos(angle);
      const side = Math.abs(x) > .999 ? x > 0 ? 'Right' : 'Left' : Math.abs(y) > .999 ? y > 0 ? 'Back' : 'Front' : null;
      const label = side ? `${side} slope` : `Slope ${planeRows.length + 1}`;
      const target = {roof:id,plane:plane.edge};
      planeRows.push(line(label, 'roof', roof.plane_materials?.[plane.edge], target, null,
        {target, label:label.toLowerCase()}, {parents:[roof.material, section.materials?.roof], parentLabel:'From the roof'}));
    }
    // Concave roofs may have multiple authored edges on the same side.
    const counts = new Map(); for (const row of planeRows) counts.set(row.label, (counts.get(row.label) || 0) + 1);
    for (const row of planeRows) if (counts.get(row.label) > 1) row.label += ` ${row.target.plane + 1}`;
    const support = isSupported(roof) ? (() => {
      const target = {roof:id,part:'support'}, description = supportMaterialSurface(plan, building, roof, kit);
      return [line('Supports', 'support', roof.materials?.support, target, null,
        {target, label:'supports'}, {role:description.role, level:description.level, fallback:description.fallback})];
    })() : [];
    const underside = roof.underside?.kind === 'flat' ? (() => {
      const target = {roof:id,part:'underside'}, description = undersideMaterialSurface(plan, building, roof, kit);
      return [line('Ceiling underneath', 'underside', roof.materials?.underside, target, null,
        {target, label:'ceiling underneath'}, {level:description.level, fallback:description.fallback})];
    })() : [];
    return [line('Roof', 'roof', roof.material, { roof:id }, null, { label:'roof' }), ...planeRows, ...support, ...underside];
  }
  if (kind === 'dormer') return [line('Roof', 'roof', piece.material, { dormer: piece.id }, null, { label: 'roof' })].filter(Boolean);
  return [];
}

// The scope chooser's choices, surface first and the whole building last
// (spec 5.7: the surface, the room, the floor, the building).
export function scopeChoices(surface) {
  if (surface.kind === 'model-part') return [['This copy', 'copy'], ['The model (all copies)', 'model']];
  const floor = surface.level ? [['This floor', 'level']] : [];
  if (surface.kind === 'wall') return [['This wall face', 'face'], ['This room', 'room'], ...floor, ['The whole building', 'building']];
  if (surface.kind === 'room') return [['This room', 'face'], ...floor, ['The whole building', 'building']];
  return [['This roof', 'face'], ...floor, ['The whole building', 'building']];
}

export function surfaceOperation(surface, scope, material) {
  const { building, piece, kind, side, room, role } = surface;
  if (kind === 'fireplace') throw new Error('Choose a fireplace finish in its card.');
  if (kind === 'model-part' && scope === 'copy') return objectOperation(surface.record,
    { model_materials: { ...piece.model_materials, [surface.partKey]: { material: material.id } } });
  if (role === 'water' && ['pool', 'spa'].includes(kind)) return kind === 'pool'
    ? { op: 'update_site_shape', list: 'pool', ...(piece.id ? { id: piece.id } : { index: 0 }), materials: { water: { id: material.id } } }
    : { op: 'update_pool_feature', id: piece.id, materials: { water: { id: material.id } } };
  if (surface.target?.part || scope === 'face' && surface.target?.plane !== undefined) return { op: 'set_material', building: building.id, target: surface.target, material: { id: material.id } };
  let target;
  if (scope === 'building') target = { building: building.id, role };
  else if (scope === 'level') {
    if (!surface.level) throw new Error('This surface is on no floor. Choose the surface or the whole building.');
    target = { level: surface.level, role };
  } else if (scope === 'room') {
    if (!room) throw new Error('This face has no room. Choose the face or the whole building.');
    target = { room: room.id, surface: kind === 'wall' ? 'walls' : surface.surface || 'floor' };
  } else target = kind === 'wall' ? { wall: piece.id, side }
    : kind === 'room' ? { room: piece.id, surface: surface.surface || 'floor' }
      : kind === 'dormer' ? { dormer: piece.id } : { roof: piece.roof || piece.id };
  return { op: 'set_material', building: building.id, target, material: { id: material.id } };
}

export function mixDropOperation(plan, hits, nearer, mix) {
  const hit = [...hits, nearer].filter(Boolean).sort((a, b) => a.distance - b.distance)[0];
  if (!hit || !['bed', 'beds'].includes(hit.kind)) return null;
  const bed = siteRecord(plan, hit.id || hit.pieceId);
  return bed ? itemOperation(bed, mix) : null;
}

export function itemOperation(surface, item, ground) {
  if (surface?.kind === 'ground') return {op:'add_item',building:surface.building.id,asset:item.id,host:{ground:true,at:surface.point.slice(0,2)},
    ...(['lamp','decor','other'].includes(item.kind)?{object_kind:item.kind}:{})};
  if (surface?.kind === 'fireplace' && !(item.kind === 'furniture'
      || item.id?.startsWith('import-') && ['furniture','decor','other','lamp'].includes(item.kind)
      || item.kind === 'lamp')) throw new Error('This model cannot hang on a fireplace.');
  if (item.kind === 'mix') {
    if (surface?.kind !== 'beds') throw new Error('Drop a mix onto a bed.');
    return {op:'set_bed_plants', list:'beds', id:surface.piece.id, plants:{mix:item.id, seed:surface.piece.plants?.seed ?? 1}};
  }
  if (cleanerKind(item.id)) {
    if (!surface || surface.kind !== 'room' || surface.surface && surface.surface !== 'floor') throw new Error('Drop this model onto a floor.');
    return {...itemOperation(surface, {...item, id:'placement-proxy', kind:'furniture'}), asset:item.id, object_kind:cleanerKind(item.id)};
  }
  if (mowerKind(item.id)) {
    if (surface && (surface.kind !== 'room' || surface.surface === 'ceiling')) throw new Error('Drop this model onto a floor or the ground.');
    return {...itemOperation(surface, {...item, id:'placement-proxy', kind:'furniture'}, ground),
      asset:item.id, object_kind:mowerKind(item.id)};
  }
  if (item.id?.startsWith('import-')) {
    if (['door', 'window'].includes(item.kind)) {
      if (surface?.kind !== 'wall') throw new Error('Drop doors and windows onto a wall.');
      const wall = surface.piece, d = wall.to.map((v, i) => v - wall.from[i]), length = Math.hypot(...d);
      if (length < .5) throw new Error('Choose a wall at least 0.5 ft long.');
      const width = Math.min(item.kind === 'door' ? 3 : 4, length);
      const at = surface.point.slice(0, 2).reduce((n, v, i) => n + (v - wall.from[i]) * d[i] / length, 0);
      return { op: 'add_opening', building: surface.building.id, wall: wall.id, kind: item.kind, model: item.id,
        at: Math.max(width / 2, Math.min(length - width / 2, at)), width, sill: item.kind === 'door' ? 0 : 3, head: 7 };
    }
    if (item.kind === 'plant' || !surface) {
      if(surface?.kind==='piece')throw new Error('Drop this model onto the ground.');
      if (!ground) throw new Error('Drop this model onto the ground.');
      return { op: 'add_site_item', list: item.kind === 'plant' ? 'planting' : 'furniture', asset: item.id, object_kind: item.kind, at: ground };
    }
    if (item.kind === 'lamp') {
      if (!['wall','room','fireplace','piece'].includes(surface.kind)) throw new Error('Drop this lamp onto a floor, wall, fireplace, built-in, porch part or the ground.');
    } else if (!(surface.kind === 'room' && surface.surface !== 'ceiling')
        && !(['furniture','decor','other'].includes(item.kind) && ['wall','fireplace','piece'].includes(surface.kind)))
      throw new Error('Drop this model onto a floor, wall, fireplace, built-in, porch part or the ground.');
    return { ...itemOperation(surface, { ...item, id: 'placement-proxy', kind: 'furniture' }, ground), asset: item.id, object_kind: item.kind };
  }
  if(surface?.kind==='piece' && !['furniture','lamp'].includes(item.kind))
    throw new Error(item.kind==='plant'?'Drop this model onto the ground.':'This model cannot hang on a house piece.');
  if (!['furniture','lamp'].includes(item.kind) || !surface) return { op: 'add_site_item',
    list: ['furniture','lamp'].includes(item.kind) ? 'furniture' : 'planting', asset: item.id, at: ground,
    ...(item.kind === 'lamp' ? {object_kind:'lamp'} : {}) };
  const { building, piece, kind, point, side } = surface;
  let host;
  if (kind === 'piece') {
    host={piece:{...surface.ref},at:[...surface.local.at],normal:[...surface.local.normal]};
    if(surface.ref.site===true)return {op:'add_site_item',list:'furniture',asset:item.id,host,...(item.kind==='lamp'?{object_kind:'lamp'}:{})};
  } else if (kind === 'fireplace') {
    const wall = building.walls.find(w => w.id === piece.host.wall);
    const d = wall.to.map((v, i) => v - wall.from[i]), length = Math.hypot(...d);
    const at = point.slice(0,2).reduce((n,v,i) => n + (v-wall.from[i])*d[i]/length, 0) - piece.at;
    const half = roomFireplace(piece).width_ft / 2;
    const level = building.levels.find(l => l.id === wall.level);
    host = {fireplace:piece.id, at:Math.max(-half,Math.min(half,at)),
      z:Math.max(0,Math.min(wall.height ?? level?.ceiling ?? 9,point[2] - (level?.elevation || 0)))};
  } else if (kind === 'wall') {
    const d = piece.to.map((v, i) => v - piece.from[i]), length = Math.hypot(...d);
    const elevation = building.levels.find(l => l.id === piece.level)?.elevation || 0;
    host = { wall: piece.id, side, at: point.slice(0, 2).reduce((n, v, i) => n + (v - piece.from[i]) * d[i] / length, 0), z: point[2] - elevation };
  } else if (kind === 'room') {
    const low = [0, 1].map(i => Math.min(...piece.polygon.map(p => p[i])));
    const high = [0, 1].map(i => Math.max(...piece.polygon.map(p => p[i])));
    host = { [surface.surface || 'floor']: piece.id, u: (point[0] - low[0]) / (high[0] - low[0]), v: (point[1] - low[1]) / (high[1] - low[1]) };
  } else {
    const area = building.roofs?.find(r => r.id === (piece.roof || piece.id))?.area || piece.area
      || [[piece.rect[0], piece.rect[1]], [piece.rect[2], piece.rect[1]], [piece.rect[2], piece.rect[3]], [piece.rect[0], piece.rect[3]]];
    const edges = area.map((a, i) => {
      const b = area[(i + 1) % area.length], d = b.map((v, k) => v - a[k]), length = Math.hypot(...d);
      const at = Math.max(0, Math.min(length, d.reduce((n, v, k) => n + v * (point[k] - a[k]) / length, 0)));
      return { edge: i, at, distance: Math.hypot(...a.map((v, k) => v + d[k] * at / length - point[k])) };
    }).sort((a, b) => a.distance - b.distance);
    host = { roof: piece.roof || piece.id, edge: edges[0].edge, at: edges[0].at, z: point[2] - (piece.plate || 0) };
  }
  return { op: 'add_item', building: building.id, asset: item.id, host,
    ...(item.kind === 'lamp' ? {object_kind:'lamp'} : {}) };
}

// One detached canvas serves all thumbnails; only images remain in the panel.
export function createThumbnails(kit) {
  const renderer = createThumbnailRenderer({ width: 112, height: 96, fallbackBox: true });
  const cache = new Map();
  function picture(entry, material) {
    const record = entry.species ? plantSpeciesMap()[entry.id] : null;
    const key = JSON.stringify([material, entry.id, entry.color, entry.revision, record?.revision, !!record]);
    if (entry.species && record) for (const oldKey of cache.keys()) {
      const old = JSON.parse(oldKey);
      if (old[1] === entry.id && (!old[5] || old[4] < record.revision)) cache.delete(oldKey);
    }
    if (!cache.has(key)) cache.set(key, (async () => {
      if (material) {
        const ref = kit.materials?.[entry.id] || Object.values(kit.materials || {}).find(r => r.asset === entry.id);
        const finish = kitMaterial('preview', { ...kit, materials: { preview: { ...ref, asset: entry.id, color: entry.color } } }, 'low');
        await finish.userData.ready;
        return renderer.render(new THREE.Mesh(new THREE.SphereGeometry(1, 24, 16), finish));
      }
      if (entry.kind === 'furniture') return renderer.render(await loadModel(entry.id, kit) || new THREE.Group());
      const { Tree } = await import('@dgreenheck/ez-tree');
      const tree = entry.species ? (await import('../twin_yard.js')).presetTree(entry.base, 1, record?.options) : new Tree();
      if (!entry.species) { tree.loadPreset(entry.id); tree.options.seed = 1; tree.generate(); }
      // EZ-Tree owns shared texture maps. Release only this preview's geometry.
      tree.traverse(o => {
        if (!o.isMesh) return;
        const convert = m => new THREE.MeshStandardMaterial({ color: entry.species ? m.color : m.map ? '#ffffff' : m.color,
          map: m.map?.clone(), alphaMap: m.alphaMap?.clone(), alphaTest: Math.max(.5, m.alphaTest || 0), side: m.side, roughness: .9,
          ...(entry.species ? {flatShading:m.flatShading} : {}) });
        o.material = Array.isArray(o.material) ? o.material.map(convert) : convert(o.material);
      });
      return renderer.render(tree);
    })());
    return cache.get(key);
  }
  return { picture, dispose() { renderer.dispose(); } };
}

export function createLibrary({ houseOnly = false, view, kit, getPlan, tools, op, canEdit, signal, onInteract, dock, dialogs, createMenu, history, refreshModels }) {
  const el = id => document.getElementById(id), canvas = view.renderer3.domElement, host = el('library-panel');
  const raycaster = new THREE.Raycaster(), thumbnails = { current: null };
  let catalog = null, loading = null, tab = 'materials', drag = null, siteDrag = null, chooser = null;
  const importNodes = new Map();
  let browsePending = false, selection = null, dragRow = null, suppressClick = false, actionEntry = null;
  let browsing = null, catalogRevision = 0;
  const selectionListeners = new Set();
  const tiles = new Map();
  const dropGhosts = new Map();
  function removeDropGhost(spot) {
    const ghost = dropGhosts.get(spot);
    if (!ghost) return;
    dropGhosts.delete(spot); ghost.removeFromParent();
    ghost.geometry.dispose(); ghost.material.dispose();
  }
  function showDropGhost(spot, event) {
    const wall = ['wall','fireplace'].includes(spot.kind) || spot.kind==='piece' && Math.abs(spot.normal?.[2] ?? 1)<.5, height = (wall ? 7 : 2) * FT;
    const box = new THREE.BoxGeometry((wall ? 3 : 2) * FT, height, (wall ? .5 : 2) * FT);
    const ghost = new THREE.LineSegments(new THREE.EdgesGeometry(box), new THREE.LineBasicMaterial({ color: '#6ee7b7' }));
    box.dispose();
    const picked = view.pick(event.clientX, event.clientY, { modelParts: false });
    const point = !['fireplace','piece'].includes(spot.kind) && spot.building !== undefined && picked?.point;
    if (point) ghost.position.fromArray(point);
    else if (spot.point && spot.building !== undefined) {
      // surfaceAt can intersect the wall/floor plane even when the pick proxy
      // has no drawn hit point. Freeze that intersection in world coordinates.
      const building = getPlan().buildings.find(b => b.id === spot.building);
      const position = building.position || [0, 0];
      ghost.position.set(spot.point[0] * FT, spot.point[2] * FT, -spot.point[1] * FT)
        .applyAxisAngle(new THREE.Vector3(0, 1, 0), (building.rotation || 0) * Math.PI / 180)
        .add(new THREE.Vector3(position[0] * FT, ((building.base || 0) + buildingGround(getPlan(), building)) * FT, -position[1] * FT));
    }
    else if (spot.ground) ghost.position.set(spot.ground[0] * FT, groundAt(getPlan(), ...spot.ground) * FT, -spot.ground[1] * FT);
    if (wall && spot.kind !== 'piece') {
      const building = getPlan().buildings.find(b => b.id === spot.building);
      const fp = spot.kind === 'fireplace' && building.fireplaces?.find(f => f.id === spot.piece);
      const piece = building.walls.find(w => w.id === (fp ? fp.host.wall : spot.piece));
      ghost.rotation.y = (building.rotation || 0) * Math.PI / 180 + Math.atan2(piece.to[1] - piece.from[1], piece.to[0] - piece.from[0]);
      const elevation = building.levels.find(l => l.id === piece.level)?.elevation || 0;
      if (!fp) ghost.position.y = ((building.base || 0) + buildingGround(getPlan(), building) + elevation) * FT;
    }
    if (spot.kind === 'piece') {
      ghost.geometry.translate(0,height/2,0);
      const b=getPlan().buildings.find(b=>b.id===spot.building),pose=hostedLampTransform(spot.ref.site?getPlan():b,{host:{piece:spot.ref,...spot.local}},spot.point,
        {size:[(wall?3:2)*FT,height,(wall ? .5 : 2)*FT]});
      ghost.position.copy(pose.position).applyAxisAngle(new THREE.Vector3(0,1,0),(b?.rotation || 0)*Math.PI/180)
        .add(new THREE.Vector3((b?.position?.[0] || 0)*FT,((b?.base || 0)+(b?buildingGround(getPlan(),b):0))*FT,-(b?.position?.[1] || 0)*FT));
      ghost.quaternion.setFromAxisAngle(new THREE.Vector3(0,1,0),(b?.rotation || 0)*Math.PI/180).multiply(pose.quaternion);
    } else if (spot.kind !== 'fireplace') ghost.position.y += height / 2;
    ghost.name = 'editor-online-drop';
    view.scene.add(markEditorOverlay(ghost)); dropGhosts.set(spot, ghost);
  }
  const hint = 'Drag a thumbnail onto the house or yard.';
  const pieceSurfaceCache={},siteSurfaceCache={};
  const listen = (node, type, action, options = {}) => node.addEventListener(type, action, { ...options, signal });
  for(const type of ['twinrebuilt','twinlevelrebuilt','twinviewchange'])
    if(canvas.parentElement)listen(canvas.parentElement,type,()=>{pieceSurfaceCache.key=null;siteSurfaceCache.plan=null;});
  listen(document,'pointerdown',()=>{siteSurfaceCache.plan=null;},{capture:true});
  const rowMenu = createMenu?.({ signal, items: target => target.actions.map(node => ({ label: node.textContent,
    disabled: node.disabled, run: () => node.click() })) });
  const asset = (entry, material = entry.kind === 'material') => ({ ...entry,
    kind: material ? 'material' : entry.kind || 'furniture',
    thumb: entry.thumbnail_url || (entry.thumbnail ? libUrl(entry.id, entry.thumbnail) : entry.thumb) || null });
  function assetActions(entry, material) {
    const actions = [];
    if (!mowerKind(entry.id) && !cleanerKind(entry.id) && (material || entry.kind === 'furniture' || entry.id.startsWith('import-') || window.twinManifest?.[entry.id]?.kind === 'model')) {
      const edit = document.createElement('a'); edit.textContent = 'Edit in Library'; edit.href = material ? libraryMaterialHref(entry.id) : libraryModelHref(entry.id);
      edit.target = '_blank'; edit.rel = 'noopener'; edit.className = 'library-edit-link';
      edit.setAttribute('aria-label', 'Edit in Library'); actions.push(edit);
    }
    if (entry.id.startsWith('import-')) for (const action of ['Rename', 'Delete']) {
      const control = document.createElement('button'); control.type = 'button'; control.textContent = `${action} ${entry.name}`;
      control.dataset.libraryAction = action;
      control.disabled = !canEdit();
      control.addEventListener('click', async () => {
        if (!canEdit() || signal.aborted) return;
        try {
          if (action === 'Rename') {
            const name = await window.promptInput('Model name', 'Name this model.', { value: entry.name });
            if (name?.trim()) await changedImport(await request('imports/' + entry.id, 'PATCH', { name: name.trim() }));
          } else if (await window.promptConfirm(`Delete ${entry.name}?`, 'Placed models must be removed from the scene first. Earlier timeline placements retain their files.', 'Delete', 'Cancel')) {
            importsQueue?.cancel(entry.id);
            await request('imports/' + entry.id, 'DELETE');
            forgetImport(entry.id);
            await changedImport(entry, { removed: true });
          }
        } catch (error) { report(error); }
      });
      actions.push(control);
    }
    return actions;
  }
  function drawSelection() {
    for (const { button, entry, material } of tiles.values())
      button.setAttribute('aria-pressed', String(!!selection && selection.id === entry.id && selection.kind === asset(entry, material).kind));
    const bar = el('library-actions');
    if (!bar) return;
    bar.hidden = !selection;
    if (!selection) { bar.replaceChildren(); actionEntry = null; return; }
    if (actionEntry?.id === selection.id && (actionEntry.kind === 'material') === (selection.kind === 'material')) {
      Object.assign(actionEntry, selection);
      for (const node of bar.querySelectorAll('button')) if (node.dataset.libraryAction) {
        node.textContent = `${node.dataset.libraryAction} ${selection.name}`; node.disabled = !canEdit();
      }
      return;
    }
    actionEntry = { ...selection };
    bar.replaceChildren(); bar.append(...assetActions(actionEntry, selection.kind === 'material'));
    if (selection.source && typeof selection.source === 'object') bar.append(sourceLine(selection.source));
    const clear = document.createElement('button'); clear.type = 'button'; clear.textContent = 'Clear selection';
    clear.addEventListener('click', () => select(null)); bar.append(clear);
  }
  function select(entry) {
    selection = entry ? asset(entry) : null;
    drawSelection();
    for (const fn of selectionListeners) fn(selection);
  }
  function syncSelection() {
    if (selection && catalog) {
      const entry = [...catalog.materials.map(e => asset(e, true)), ...catalog.items.map(e => asset(e, false)),
        ...(catalog.imports || []).filter(e => !e.archived).map(e => asset(e, false))]
        .find(e => e.id === selection.id);
      select(entry || null);
    } else drawSelection();
  }
  async function reveal(kind, id) {
    tab = kind === 'material' ? 'materials' : 'items';
    if (el('library-search')) el('library-search').value = '';
    host.hidden = false; el('rail-library').setAttribute('aria-pressed', 'true'); dock?.show('library');
    await browse();
    if (signal.aborted) return;
    const button = tiles.get(id)?.button;
    if (button) {
      button.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      button.classList.remove('library-revealed');
      // Restart the reveal ring even when the same swatch is pressed twice.
      void button.offsetWidth; button.classList.add('library-revealed');
    }
  }
  function updateDragRow(event, entry) {
    const next = slotDragTarget(document.elementFromPoint(event.clientX, event.clientY));
    if (next !== dragRow) sendSlotDrag(dragRow, 'leave', entry);
    dragRow = next; sendSlotDrag(dragRow, 'over', entry);
    return dragRow;
  }
  if (dialogs) listen(el('library-import-settings').querySelector('summary'), 'click', event => {
    event.preventDefault();
    dialogs.openDialog('library-import-settings-content', { title: 'Import settings' });
  });
  function ray(event) {
    const r = canvas.getBoundingClientRect(); view.camera.updateMatrixWorld(true);
    raycaster.setFromCamera(new THREE.Vector2((event.clientX - r.left) / r.width * 2 - 1, 1 - (event.clientY - r.top) / r.height * 2), view.camera);
    return raycaster.ray;
  }
  function local(building, p) {
    const a = -(building.rotation || 0) * Math.PI / 180, pos = building.position || [0, 0];
    const x = p.x / FT - pos[0], y = -p.z / FT - pos[1];
    return new THREE.Vector3(Math.cos(a) * x - Math.sin(a) * y, Math.sin(a) * x + Math.cos(a) * y,
      p.y / FT - (building.base || 0) - buildingGround(getPlan(), building));
  }
  function ground(event) {
    const r = ray(event), point = r.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), new THREE.Vector3());
    if (!point) return null;
    for (let i = 0; i < 3; i++) r.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 1, 0), -groundAt(getPlan(), point.x / FT, -point.z / FT) * FT), point);
    return [point.x / FT, -point.z / FT];
  }
  function surfaceAt(event, options) {
    const picked = view.pick(event.clientX, event.clientY, { ...options, water: true });
    const modelPart = options?.modelParts !== false && modelPartAt(event, picked, options);
    if (modelPart) return modelPart;
    if (!picked) return null;
    const building = getPlan().buildings.find(b => b.id === (picked.building || picked.buildingId));
    let kind = picked.kind, id = picked.id || picked.pieceId;
    if(options?.pieceSurfaces&&!building){const yard=sitePieceSurfaceAt(getPlan(),picked,ray(event),view.scene,{cache:siteSurfaceCache});if(yard)return yard;}
    if (options?.pieceSurfaces && (PIECE_KINDS.includes(kind) || ['porch_side','porch_floor_edge'].includes(kind))) {
      const record=findPiece(getPlan(),id,building?.id);
      const result=pieceSurfaceAt(building,{...picked,parentPieceId:picked.parentPieceId || record?.porchId},ray(event),view.scene,{
        cache:pieceSurfaceCache,
        worldToLocal:p=>local(building,p).toArray(),
        worldNormalToLocal:n=>local(building,n.clone().add(raycaster.ray.origin)).sub(local(building,raycaster.ray.origin)).normalize().toArray()});
      if (result) return result;
      return null;
    }
    if (picked.part === 'water' && ['pool', 'spa'].includes(kind)) {
      const pool = getPlan().site?.pool;
      const piece = kind === 'pool' ? pool : pool?.features?.find(f => f.kind === 'spa' && f.id === id);
      return piece && { kind, piece, role: 'water', target: { [kind]: piece.id, part: 'water' }, label: `${piece.name || (kind === 'spa' ? 'Spa' : 'Pool')} water` };
    }
    if (kind === 'porch_post') {
      const porchId = picked.parentPieceId || picked.porchId || findPiece(getPlan(), id, building?.id)?.porchId;
      const porch = porchId && [...allPorches(building || {}), ...(building?.porches_detail || [])].find(p => p.id === porchId);
      const name = building?.rooms?.find(r => r.id === porch?.id)?.name || porch?.name || 'porch';
      if (porch) return { building, kind: 'porch', piece: porch, role: 'column', target: { porch: porch.id, part: 'column' },
        level: porch.level, point: picked.point && local(building, new THREE.Vector3(...picked.point)).toArray(),
        label: `${name} column` };
    }
    const targetKind = kind === 'fixture' ? 'item' : kind;
    if (picked.part && ITEM_PARTS[targetKind === 'item' ? 'fixture' : targetKind]?.includes(picked.part)) {
      const pieces = kind === 'porch' ? [...allPorches(building || {}), ...(building?.porches_detail || [])]
        : kind === 'opening' ? building?.openings : kind === 'stair' ? building?.stairs : [...(building?.items || []), ...(building?.fixtures || [])];
      const piece = pieces?.find(p => p.id === id);
      if (piece) return { building, kind: targetKind, piece, role: picked.part, target: { [targetKind]: id, part: picked.part },
        level: piece.level, point: picked.point && local(building, new THREE.Vector3(...picked.point)).toArray(),
        label: `${piece.name || piece.kind || targetKind} ${picked.part.replaceAll('_', ' ')}` };
    }
    if (['opening', 'anchor', 'item', 'fixture', 'light'].includes(kind)) {
      const attached = ['openings', 'anchors', 'items', 'fixtures', 'lights'].flatMap(name => building?.[name] || []).find(p => p.id === id);
      const host = attached?.host;
      if (host?.fireplace) { kind = 'room_fireplace'; id = host.fireplace; }
      else if (host?.wall || attached?.wall) { kind = 'wall'; id = host?.wall || attached.wall; }
      else if (host?.floor || host?.ceiling) { kind = 'room'; id = host.floor || host.ceiling; }
      else if (host?.roof) { kind = 'roof'; id = host.roof; }
    }
    if (kind === 'room_fireplace') {
      const fp = building?.fireplaces?.find(f => f.id === id);
      return fp && picked.point ? fireplaceSurface(building, fp, local(building, new THREE.Vector3(...picked.point)).toArray()) : null;
    }
    const piece = building?.[kind === 'wall' ? 'walls' : kind === 'room' ? 'rooms' : 'unused']?.find(p => p.id === id)
      || (['roof', 'dormer'].includes(kind) && building?.roof?.sections.find(p => p.id === id || p.roof === id));
    // Dormer meshes are roof picks; their .roof names the parent, not the target.
    if (piece && building?.dormers?.some(d => d.id === piece.id)) kind = 'dormer';
    if (!piece && !(kind === 'floor' && building)) return null;
    if (!['wall', 'room', 'floor', 'roof', 'dormer'].includes(kind)) return null;
    const worldRay = ray(event), origin = local(building, worldRay.origin), direction = local(building, worldRay.origin.clone().add(worldRay.direction)).sub(origin).normalize();
    const r = new THREE.Ray(origin, direction);
    const levelId = piece ? piece.level : (picked.level || (typeof id === 'string' && id.startsWith('floor:') ? id.slice(6) : null));
    const pieceLevel = building.levels.find(l => l.id === levelId);
    const elevation = pieceLevel?.elevation || 0;
    let targetPiece = piece, point, side, room = kind === 'room' ? piece : null, role = kind === 'room' ? 'floor' : 'roof', surface = 'floor';
    const roomBeneath = (at, maxElev) => {
      const below = (building.rooms || []).filter(rm => {
        if (rm.state === 'ghost' || !(rm.polygon?.length >= 3)) return false;
        const lv = building.levels.find(l => l.id === rm.level);
        return lv && lv.elevation < maxElev - 1e-4 && contains(rm.polygon, [at.x, at.y]);
      }).map(rm => ({ rm, elev: building.levels.find(l => l.id === rm.level).elevation }));
      below.sort((a, b) => b.elev - a.elev);
      return below[0]?.rm || null;
    };
    if (kind === 'wall') {
      const d = piece.to.map((v, i) => v - piece.from[i]), length = Math.hypot(...d), normal = new THREE.Vector3(-d[1] / length, d[0] / length, 0);
      side = normal.dot(origin.clone().sub(new THREE.Vector3(...piece.from, 0))) >= 0 ? 'left' : 'right';
      point = r.intersectPlane(new THREE.Plane().setFromNormalAndCoplanarPoint(normal, new THREE.Vector3(...piece.from, 0)), new THREE.Vector3());
      const face = wallFace(building, piece, side); role = face.role; room = face.room;
      // Room scope on an outside face refers to the room behind that wall.
      room ||= wallFace(building, piece, side === 'left' ? 'right' : 'left').room;
    } else if (kind === 'floor') {
      // A floor slab hit from below is the ceiling of the room beneath it.
      if (direction.z <= 0 || !pieceLevel || origin.z >= elevation - .05) return null;
      const hitLocal = picked.point ? local(building, new THREE.Vector3(...picked.point))
        : r.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 0, 1), -(elevation - .8)), new THREE.Vector3());
      const below = hitLocal && hitLocal.z <= elevation + .05 && roomBeneath(hitLocal, elevation);
      if (!below) return null;
      kind = 'room'; targetPiece = below; room = below;
      surface = 'ceiling'; role = below.kind === 'porch' ? 'porch_ceiling' : 'ceiling';
      point = hitLocal;
    } else if (kind === 'room') {
      const floorZ = elevation + (piece.floor_offset_ft || 0);
      const hitLocal = picked.point && local(building, new THREE.Vector3(...picked.point));
      if (picked.part !== 'ceiling' && direction.z > 0 && origin.z < floorZ - .05 && (!hitLocal || hitLocal.z <= floorZ + .05)) {
        // Seen from below, an upper room's floor slab is the ceiling of the room beneath it.
        const slabPoint = hitLocal || r.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 0, 1), -(floorZ - .8)), new THREE.Vector3());
        const below = slabPoint && roomBeneath(slabPoint, elevation);
        if (!below) return null;
        targetPiece = below; room = below;
        surface = 'ceiling'; role = below.kind === 'porch' ? 'porch_ceiling' : 'ceiling';
        point = slabPoint;
      } else {
        surface = picked.part === 'ceiling' || direction.z > 0 ? 'ceiling' : 'floor';
        role = surface === 'floor' ? 'floor' : piece.kind === 'porch' ? 'porch_ceiling' : 'ceiling';
        if (picked.part === 'ceiling' && hitLocal) point = hitLocal;
        else {
          if (surface === 'ceiling' && view.allowCeilingPlaneFallback?.(building.id, piece.id) === false) return null;
          point = r.intersectPlane(new THREE.Plane(new THREE.Vector3(0, 0, 1), -elevation - (surface === 'ceiling' ? pieceLevel.ceiling : (piece.floor_offset_ft || 0))), new THREE.Vector3());
          if (surface === 'ceiling' && (!point || (piece.polygon?.length >= 3 && !contains(piece.polygon, [point.x, point.y])))) return null;
        }
      }
    } else {
      point = picked.point && local(building, new THREE.Vector3(...picked.point));
      if(!point){const hit=raycaster.intersectObjects(view.scene.children,true).find(h=>h.object.userData.kind==='roof' && h.object.userData.buildingId===building.id);point=hit && local(building,hit.point);}
    }
    return point && { building, kind, piece: targetPiece, point: point.toArray(), side, room, role, surface, level: targetPiece.level };
  }
  function modelPartAt(event, picked, options) {
    // Selection proxies describe a whole copy. Only the drawn triangle's range
    // can identify its part, including a copy in a merged yard/house batch.
    const meshes = [];
    function visit(node) {
      const data = node.userData || {};
      if (node.visible === false || node.layers?.isEnabled(PICK_LAYER) || node.isHelper
        || data.preview || data.helper || data.marker || data.ghost || data.emitter || data.fireFlame || data.effectFixture || data.fixtureGlow
        || /^(editor-|sky|sun|stars|marker|preview|helper)/i.test(node.name || '')) return;
      if (node.isMesh && node.geometry && [].concat(node.material || []).some(m => m.visible !== false && m.opacity !== 0)) meshes.push(node);
      for (const child of node.children || []) visit(child);
    }
    view.scene.updateMatrixWorld(true); ray(event); visit(view.scene);
    const modelRecord = data => {
      if (data?.kind === 'light_fixture') {
        const id = data.fixtureId || data.id || data.pieceId;
        const piece = Object.values(getPlan().light_fixtures || {}).flat().find(f => f.id === id && f.shape === 'model');
        return piece && {kind:'fixture',piece,building:null};
      }
      const id = data?.pieceId || data?.id, building = data?.buildingId || data?.building;
      return building ? findPiece(getPlan(), id, building) : siteRecord(getPlan(), id);
    };
    const assetOf = record => record && (['opening','fixture'].includes(record.kind) ? record.piece.model || record.piece.asset : record.piece.asset);
    const pickedRecord = modelRecord(picked), pickedModel = assetOf(pickedRecord);
    const proxyDistance = picked?.point && raycaster.ray.origin.distanceTo(new THREE.Vector3(...picked.point));
    for (const hit of raycaster.intersectObjects(meshes, false)) {
      const ranges = hit.object.userData.snapRanges || hit.object.geometry.userData.snapRanges;
      const offset = (hit.faceIndex ?? 0) * 3;
      let data = ranges?.find(r => offset >= r.start && offset < r.start + r.count) || hit.object.userData;
      // Unbatched fixture meshes keep their identity on the model root;
      // batches use fixture:<id> for baking and fixtureId for editing.
      const fixture = fixtureModelHit(hit);
      if (fixture) data = {...data,...fixture,partKey:data.partKey || hit.object.material?.userData?.partKey};
      if (options?.skip?.includes(data.kind) || view.isPiecePickable?.({kind:data.kind,id:data.pieceId,building:data.buildingId}) === false) continue;
      const record = modelRecord(data), piece = record?.piece, asset = assetOf(record)?.replace(/^polyhaven:/, '');
      // Untagged decor/glass and overlays do not describe a receiving surface.
      // A drawn structure still occludes, even when a model proxy was picked.
      if (!data.partKey) {
        if (record && !asset || ['foundation','building','floor','roof','gutter','terrain'].includes(data.kind) || data.terrain) return null;
        continue;
      }
      if (!asset) continue;
      const same = pickedRecord?.piece.id === piece.id && (pickedRecord?.building?.id || null) === (record.building?.id || null);
      if (pickedModel && !same) continue;
      if (!pickedModel && proxyDistance != null && hit.distance > proxyDistance + .02) return null;
      const normal = (hit.face?.normal?.clone() || new THREE.Vector3(0,1,0))
        .applyMatrix3(new THREE.Matrix3().getNormalMatrix(hit.object.matrixWorld)).normalize();
      if (normal.dot(raycaster.ray.direction) > 0) normal.negate();
      return { kind:'model-part', pieceKind:record.kind, pieceId:piece.id, buildingId:record.building?.id || null,
        asset, partKey:data.partKey, piece, building:record.building, record,
        point: record.building ? local(record.building, hit.point).toArray() : [hit.point.x/FT,-hit.point.z/FT,hit.point.y/FT],
        worldPoint: hit.point.toArray(), normal: [normal.x,-normal.z,normal.y] };
    }
    return null;
  }
  let contextMaterialWarning = false;
  function contextSurfaceAt(event, target = null) {
    try { return readContextSurface(event, target); }
    catch (error) {
      if (!contextMaterialWarning) { console.warn('Could not look up the context material.', error); contextMaterialWarning = true; }
      // Distinguish a failed lookup from an ordinary miss: the menu must not
      // guess a piece-level material after a failed surface lookup.
      return false;
    }
  }
  function readContextSurface(event, target = null) {
    const matchesTarget = surface => {
      if (!target) return true;
      const id = target.id || target.pieceId, bid = target.building || target.buildingId;
      if (target.kind === 'building') return surface.building?.id === (bid || id);
      if (target.kind === 'porch_post' && surface.kind === 'porch') {
        const porchId = target.parentPieceId || target.porchId || findPiece(getPlan(), id, bid)?.porchId;
        return surface.piece.id === porchId && (surface.building?.id || null) === (bid || null);
      }
      return (surface.piece.id === id || surface.piece.roof === id)
        && (surface.building?.id || null) === (bid || null);
    };
    const meshes = [];
    function visit(node) {
      const data = node.userData || {};
      if (node.visible === false || node.layers?.isEnabled(PICK_LAYER) || node.isHelper
        || data.preview || data.helper || data.marker || data.ghost || data.emitter || data.fireFlame || data.effectFixture
        || /^(editor-|sky|sun|stars|marker|preview|helper)/i.test(node.name || '')) return;
      if (node.isMesh && node.geometry && [].concat(node.material || []).some(material => material.visible !== false && material.opacity !== 0)) meshes.push(node);
      for (const child of node.children || []) visit(child);
    }
    view.scene.updateMatrixWorld(true); ray(event);
    visit(view.scene);
    for (const hit of raycaster.intersectObjects(meshes, false)) {
      const surface = contextSurfaceForHit(getPlan(), hit);
      if (surface && matchesTarget(surface)) return surface;
    }
    const fallback = surfaceAt(event, { modelParts:false });
    return fallback && matchesTarget(fallback) ? fallback : null;
  }
  // In the floor cutaway the ceiling has no rendered slab to raycast. An
  // explicit ceiling placement still uses its real plane and room boundary.
  function ceilingAt(event, fromBelow = false) {
    const { building, room } = roomInQuestion(getPlan(), tools.selection()) || {};
    if (!room) return null;
    if (fromBelow && view.allowCeilingPlaneFallback?.(building.id, room.id) === false) return null;
    const level = building.levels.find(l => l.id === room.level);
    if (!level) return null;
    const worldRay = ray(event), origin = local(building, worldRay.origin);
    const direction = local(building, worldRay.origin.clone().add(worldRay.direction)).sub(origin).normalize();
    if (fromBelow && direction.z <= 0) return null;
    const point = new THREE.Ray(origin, direction).intersectPlane(
      new THREE.Plane(new THREE.Vector3(0, 0, 1), -(level.elevation || 0) - level.ceiling), new THREE.Vector3());
    if (!point || !contains(room.polygon, [point.x, point.y])) return null;
    return { building, kind: 'room', piece: room, point: point.toArray(), room, role: room.kind === 'porch' ? 'porch_ceiling' : 'ceiling', surface: 'ceiling', level: room.level };
  }
  function dismiss() { chooser?.remove(); chooser = null; }
  async function applyModelPart(surface, scope, material) {
    if (scope === 'copy') {
      await prepareModelParts(surface.asset, kit);
      const record = surface.buildingId ? findPiece(getPlan(), surface.pieceId, surface.buildingId) : siteRecord(getPlan(), surface.pieceId);
      if (!record) throw new Error('That copy is no longer in the house.');
      if ((record.kind === 'opening' ? record.piece.model : record.piece.asset)?.replace(/^polyhaven:/, '') !== surface.asset)
        throw new Error('That copy now uses a different model.');
      return op(surfaceOperation({ ...surface, record, piece:record.piece }, scope, material));
    }
    return history.perform(async () => {
      if (!canEdit()) return;
      const current = await prepareModelParts(surface.asset, kit);
      const before = { materials:structuredClone(current.materials || {}) };
      const after = { materials:{ ...before.materials, [surface.partKey]:{ material:material.id } } };
      let result;
      try {
        result = await request('models/' + encodeURIComponent(surface.asset), 'PATCH', { ...after, revision:current.revision }, '');
      } catch (error) {
        if (error.status === 409) {
          await modelRecord(surface.asset, { refresh:true });
          await refreshModels?.();
        }
        throw error;
      }
      rememberImport(result);
      history.record({ kind:'model-record', asset:surface.asset, revision:result.revision, previousRevision:current.revision, before, after });
      await refreshModels?.();
    }, { step:() => null }); // Polling may adopt an outside round while this model-only work awaits.
  }
  function choose(surface, material, event) {
    if (surface.target?.part) {
      if (!canEdit()) return;
      dismiss();
      op(surfaceOperation(surface, 'face', material)).then(() => {
        el('library-status').textContent = `Changed the ${surface.label || surface.role} material.`;
      }).catch(report);
      return;
    }
    dismiss(); chooser = document.createElement('div'); chooser.id = 'material-chooser'; chooser.setAttribute('role', 'group'); chooser.setAttribute('aria-label', 'Apply material');
    chooser.style.left = `${Math.max(96, Math.min(event.clientX, window.innerWidth - 240))}px`;
    chooser.style.top = `${Math.max(74, Math.min(event.clientY, window.innerHeight - 240))}px`;
    for (const [label, scope] of [...scopeChoices(surface), ['Cancel', null]]) {
      const button = document.createElement('button'); button.type = 'button'; button.textContent = label;
      listen(button, 'click', () => {
        if (!scope) { dismiss(); return; }
        if (!canEdit()) return;
        try {
          dismiss();
          if (surface.kind === 'model-part') applyModelPart(surface, scope, material).catch(report);
          else op(surfaceOperation(surface, scope, material)).catch(report);
        } catch (error) { report(error); }
      }); chooser.append(button);
    }
    el('editor-scene').parentElement.append(chooser); chooser.querySelector('button').focus();
  }
  // Compatibility for old callers: browsing is never an assignment mode.
  async function pick(surface) {
    const line = surface?.building && materialLines(surface, getPlan(), kit).find(row =>
      JSON.stringify(row.target) === JSON.stringify(surface.target) ||
      (surface.target ? false : row.surface?.side === surface.side && row.surface?.surface === surface.surface));
    const ref = line?.current || describeMaterial(surface?.piece?.materials?.[surface.role]
      || surface?.building?.levels?.find(level => level.id === surface?.level)?.materials?.[surface?.role]
      || surface?.building?.materials?.[surface?.role] || getPlan().materials?.[surface?.role] || kit.materials?.[surface?.role], kit);
    await reveal('material', ref?.id);
  }
  function browse() {
    // Opening the dock and revealing a slot can request the same cold browse.
    // Share its completion so reveal always scrolls/flashes the final nodes.
    browsing ||= (async () => {
      let revision;
      do {
        revision = catalogRevision;
        await renderCatalog();
        if (revision !== catalogRevision) { catalog = null; loading = null; }
      } while (revision !== catalogRevision && !signal.aborted);
    })().finally(() => { browsing = null; });
    return browsing;
  }
  async function renderCatalog() {
    const onlineHost = el('library-online');
    if (onlineHost) onlineHost.hidden = tab !== 'online';
    el('library-entries').hidden = tab === 'online';
    const searchControl = el('library-search');
    if (searchControl) (searchControl.closest('label') || searchControl).hidden = tab === 'online';
    host.querySelectorAll('[data-library-tab]').forEach(button => button.setAttribute('aria-selected', String(button.dataset.libraryTab === tab)));
    if (tab === 'online') { await onlinePanel?.show(); return; }
    if (drag) { browsePending = true; return; }
    if (!catalog) {
      loading ||= readLibraryCatalog().catch(error => { loading = null; throw error; });
      catalog = await loading;
      catalog = {...catalog, items:[...(catalog.items || []).filter(entry => !mowerKind(entry.id) && !cleanerKind(entry.id)), ...[...mowerEntries,...cleanerEntries].map(entry=>({...entry}))]};
      const known = kit.manifest || (kit.manifest = window.twinManifest || {});
      for (const row of catalog.materials) {
        if (row.builtin || row.source === 'builtin' || !row.id.startsWith('material-')) continue;
        if (known[row.id]?.revision !== row.revision) {
          const entry = await request('materials/' + encodeURIComponent(row.id), 'GET', undefined, '');
          known[row.id] = { kind: 'material', household: true, revision: entry.revision, params: entry.params,
            maps: Object.fromEntries(Object.entries(entry.maps || {}).map(([slot, path]) => [slot, `materials/${entry.id}/${path}`])) };
        }
        if (known[row.id].maps.base_color) row.thumbnail_url = materialUrl(known[row.id].maps.base_color);
      }
    }
    if (signal.aborted) return;
    if (drag) { browsePending = true; return; }
    browsePending = false;
    thumbnails.current ||= createThumbnails(kit);
    const grid = el('library-entries'); grid.replaceChildren();
    importNodes.clear(); tiles.clear();
    if(tab==='items' && !houseOnly)for(const [tool,name,icon] of [['add-meter','Meter','gauge'],['add-electric-panel','Electric panel','utility-pole'],['add-charger','Charger','plug-zap'],['add-parking','Parking spot','car'],['add-mower','Robot mower','add-mower'],['add-mower-dock','Mower dock','add-mower-dock'],['add-robot-vacuum','Robot vacuum','add-robot-vacuum'],['add-robot-mop','Robot mop','add-robot-mop'],['add-cleaner-dock','Cleaner dock','add-cleaner-dock']]){
      const button=document.createElement('button');button.type='button';button.setAttribute('aria-label',name);button.append(icon===tool ? railIcon(icon) : svgIcon(icon),document.createTextNode(name));
      button.dataset.equipment=tool;
      button.addEventListener('click',()=>{if(canEdit()){if(!dock)host.hidden=true;el('rail-'+tool)?.click();}});grid.append(button);
    }
    const imports = tab === 'items' ? (catalog.imports || []).filter(e => !e.archived) : [];
    imports.forEach(rememberImport);
    if (el('library-import-limit')) el('library-import-limit').value = catalog.import_limit_mb || 50;
    const search = el('library-search')?.value?.toLowerCase() || '';
    for (const entry of [...catalog[tab], ...imports].filter(e => e.name.toLowerCase().includes(search))) {
      const material = tab === 'materials';
      const button = document.createElement('button'); button.type = 'button'; button.dataset[tab === 'materials' ? 'material' : 'item'] = entry.id;
      button.setAttribute('aria-label', entry.name); button.style.touchAction = 'none';
      const image = document.createElement('img'); image.alt = ''; image.draggable = false; image.width = 112; image.height = 96;
      const name = document.createElement('span'); name.textContent = entry.name; button.append(image, name);
      if (entry.source && typeof entry.source === 'object') {
        button.title = `From ${entry.source.site === 'sketchfab' ? 'Sketchfab' : 'Poly Haven'}, by ${entry.source.author || 'Unknown author'}${entry.source.licence?.label ? `, ${entry.source.licence.label}` : ''}`;
      }
      grid.append(button);
      tiles.set(entry.id, { button, entry, material });
      if (entry.thumbnail_url) image.src = entry.thumbnail_url;
      else if (entry.thumbnail) image.src = libUrl(entry.id, entry.thumbnail);
      else thumbnails.current.picture(entry, material).then(url => {
        if (!url || signal.aborted) return;
        image.src = url; entry.thumb = url;
        if (selection?.id === entry.id && [...(catalog?.materials || []), ...(catalog?.items || []), ...(catalog?.imports || [])].includes(entry))
          select(asset(entry, material));
      }).catch(report);
      if (entry.id.startsWith('import-')) {
        importNodes.set(entry.id, { nodes: [button], update(next) {
          // Handlers and an active drag keep this same entry object and node.
          Object.assign(entry, next); name.textContent = entry.name; button.setAttribute('aria-label', entry.name);
          if (entry.thumbnail) image.src = libUrl(entry.id, entry.thumbnail);
        } });
      }
      listen(button, 'pointerdown', event => {
        if (event.button !== 0 || !canEdit()) return;
        suppressClick = false;
        onInteract?.(); dismiss(); event.preventDefault(); button.focus(); button.setPointerCapture(event.pointerId);
        drag = { entry, material: tab === 'materials', x: event.clientX, y: event.clientY, pointer: event.pointerId };
      });
      if (rowMenu) listen(button, 'contextmenu', event => {
        event.preventDefault(); rowMenu.open(event, { actions: assetActions(entry, tab === 'materials') });
      });
      listen(button, 'click', event => {
        if (suppressClick && event.detail) { suppressClick = false; return; }
        const next = asset(entry, tab === 'materials');
        select(selection?.id === next.id && selection.kind === next.kind ? null : next);
      });
    }
    if (tab === 'items') {
      const heading = document.createElement('h3'); heading.textContent = 'Mixes'; grid.append(heading);
      for (const mix of Object.values(plantMixMap()).filter(m => !m.archived && m.name.toLowerCase().includes(search)).sort((a,b) => a.name.localeCompare(b.name))) {
        const entry = {...mix, kind:'mix'}, tile = document.createElement('button'); tile.type = 'button';
        tile.append(svgIcon('sprout'), document.createTextNode(mix.name)); tile.dataset.mix = mix.id; tile.style.touchAction = 'none'; tile.disabled = !canEdit();
        tile.setAttribute('aria-label', mix.name);
        listen(tile, 'pointerdown', event => {
          if (event.button !== 0 || !canEdit()) return;
          suppressClick = false; onInteract?.(); dismiss(); event.preventDefault(); tile.focus(); tile.setPointerCapture(event.pointerId);
          drag = {entry, material:false, x:event.clientX, y:event.clientY, pointer:event.pointerId};
        });
        grid.append(tile);
      }
      const hidden = [];
      for (const kind of ['planting', 'furniture']) for (const [index, piece] of (getPlan().site?.[kind] || []).entries())
        if (!objectShown(piece, true)) hidden.push({ piece, id: piece.id || `${kind}:${index}` });
      for (const building of getPlan().buildings) for (const piece of [...(building.items || []), ...(building.anchors || []).filter(a => !a.device)])
        if (!objectShown(piece, true)) hidden.push({ piece, id: piece.id, building: building.id });
      for (const row of hidden) {
        const button = document.createElement('button'); button.type = 'button'; button.textContent = `Select hidden: ${row.piece.name || row.id}`;
        listen(button, 'click', () => tools.select({ pieceId: row.id, buildingId: row.building })); grid.append(button);
        if (rowMenu) listen(button, 'contextmenu', event => { event.preventDefault(); rowMenu.open(event, { actions: [button] }); });
      }
    }
    syncSelection();
    host.querySelectorAll('[data-library-tab]').forEach(button => button.setAttribute('aria-selected', String(button.dataset.libraryTab === tab)));
    el('library-status').textContent = hint;
  }
  async function changedImport(entry, { added = false, removed = false, online = false, place } = {}) {
    if (signal.aborted) return;
    if (catalog) {
      const entries = catalog.imports ||= [], index = entries.findIndex(e => e.id === entry.id);
      if (removed) { if (index !== -1) entries.splice(index, 1); }
      else { if (index === -1) entries.push(entry); else entries[index] = entry; }
    }
    const row = importNodes.get(entry.id);
    if (removed) {
      if (drag) browsePending = true;
      else { row?.nodes.forEach(node => node.remove()); importNodes.delete(entry.id); tiles.delete(entry.id); }
    } else row?.update(entry);
    syncSelection();
    if (added && !place) { tab = 'items'; host.hidden = false; dock?.show('library'); el('rail-library').setAttribute('aria-pressed', 'true'); }
    if (added && online && !place) { if (el('library-search')) el('library-search').value = ''; await browse(); select(asset(entry, false)); }
    else if (added && !row) await browse();
  }
  const importsQueue = mountImports({ houseOnly, canvas, kit, canEdit, signal, changed: changedImport });
  const onlinePanel = el('library-online') && !houseOnly ? mountOnlineModels(el('library-online'), { signal,
    onDragStart(event, row, start) {
      if (!canEdit()) return;
      onInteract?.(); dismiss(); event.preventDefault();
      event.currentTarget.setPointerCapture(event.pointerId);
      drag = { online: row, start, x: event.clientX, y: event.clientY, pointer: event.pointerId };
    },
    async onAdd(row, context) {
      const spot = context.place;
      try {
        let entry, fixError;
        try {
          entry = await importsQueue.add(download => addOnline(row, { ...context, ...download }),
            { ...onlineImportOptions(row, context), place: spot });
        } catch (error) {
          if (!error.acceptedEntry) throw error;
          entry = error.acceptedEntry; fixError = error;
        }
        if (signal.aborted) throw new DOMException('Import cancelled.', 'AbortError');
        if (spot && entry) {
          let surface = spot.kind ? { kind: spot.kind } : null;
          if (['wall', 'room', 'roof', 'dormer', 'fireplace','piece'].includes(spot.kind)) {
            const building = getPlan().buildings.find(b => b.id === spot.building);
            const piece = (spot.kind==='piece' && pieceRecord(spot.ref?.site?getPlan():building,spot.ref)) || building?.[spot.kind === 'wall' ? 'walls' : spot.kind === 'room' ? 'rooms' : spot.kind === 'fireplace' ? 'fireplaces' : 'unused']?.find(p => p.id === spot.piece)
              || (['roof', 'dormer'].includes(spot.kind) && building?.roof?.sections?.find(p => p.id === spot.piece));
            if ((!building && !spot.ref?.site) || !piece) throw new Error('The spot you dropped on has changed. Drag the model from Items.');
            surface = { ...spot, building, piece };
          }
          await op(itemOperation(surface, entry, spot.ground));
        }
        if (fixError) throw fixError;
      } finally { if (spot) removeDropGhost(spot); }
    },
  }) : null;
  const invalidateCatalog = () => {
    catalogRevision++; catalog = null; loading = null;
    if (selection || (dock ? dock.current() === 'library' : !host.hidden)) browse().catch(report);
  };
  listen(window, 'focus', invalidateCatalog);
  listen(document, 'chf-materials-changed', invalidateCatalog);
  listen(document, 'chf-plant-species-changed', invalidateCatalog);
  listen(document, 'chf-plant-mixes-changed', invalidateCatalog);
  if (dock) {
    host.hidden = false;
    const off = dock.onShow(tab => {
      if (tab === 'library') browse().catch(error => { el('library-status').textContent = 'Could not load the library. Open it again to retry.'; report(error); });
    });
    signal.addEventListener('abort', off, { once: true });
  }
  if (new URLSearchParams(location.search).get('library') === '1') {
    tab = 'items'; host.hidden = false; el('rail-library').setAttribute('aria-pressed', 'true');
    dock?.show('library');
    browse().catch(report);
  }
  if (onlinePanel && location.hash === '#online-model-token') {
    tab = 'online'; host.hidden = false; dock?.show('library');
    el('rail-library').setAttribute('aria-pressed', 'true');
    browse().then(() => el('library-online')?.querySelector('[name="sketchfab_api_token"]')?.focus()).catch(report);
  }
  if (el('library-search')) listen(el('library-search'), 'input', () => browse().catch(report));
  listen(el('rail-library'), 'click', () => {
    if (dock) { dock.show('library'); host.scrollIntoView({ block: 'nearest' }); return; }
    host.hidden = !host.hidden; el('rail-library').setAttribute('aria-pressed', String(!host.hidden));
    if (!host.hidden) browse().catch(error => { el('library-status').textContent = 'Could not load the library. Open it again to retry.'; report(error); });
  });
  for (const button of host.querySelectorAll('[data-library-tab]')) listen(button, 'click', () => {
    tab = button.dataset.libraryTab; browse().catch(report);
  });
  listen(document, 'pointermove', event => {
    if (!drag || drag.pointer !== event.pointerId || Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 3) return;
    if (!drag.online && drag.entry.kind !== 'mix') updateDragRow(event, asset(drag.entry, drag.material));
  });
  listen(document, 'pointerup', event => {
    if (!drag || drag.pointer !== event.pointerId) return;
    const moved = drag; drag = null;
    suppressClick = Math.hypot(event.clientX - moved.x, event.clientY - moved.y) >= 3;
    try {
      if (!canEdit() || Math.hypot(event.clientX - moved.x, event.clientY - moved.y) < 3) return;
      const row = !moved.online && moved.entry.kind !== 'mix' && updateDragRow(event, asset(moved.entry, moved.material));
      if (row) { sendSlotDrag(row, 'drop', asset(moved.entry, moved.material)); return; }
      if (!canvas.contains(document.elementFromPoint(event.clientX, event.clientY))) return;
      if (moved.entry?.kind === 'mix') {
        // Accept the bed's fill and generated plants, but not a roof in front.
        const hits = siteHits(event.clientX, event.clientY);
        // Only drops raycast visible yard geometry; pointer movement stays cheap.
        ray(event); view.scene.updateMatrixWorld(true);
        const meshes = [];
        view.scene.traverseVisible(o => {
          if (!o.isMesh || o.layers.isEnabled(PICK_LAYER)) return;
          const ranges = o.userData.snapRanges || o.geometry?.userData?.snapRanges;
          if (o.userData.kind === 'bed' && o.userData.pieceId || ranges?.some(r => r.kind === 'bed' && r.pieceId)) meshes.push(o);
        });
        for (const hit of raycaster.intersectObjects(meshes, false)) {
          const ranges = hit.object.userData.snapRanges || hit.object.geometry?.userData?.snapRanges;
          const offset = (hit.faceIndex ?? 0) * 3;
          const data = ranges?.find(r => offset >= r.start && offset < r.start + r.count) || hit.object.userData;
          if (data.kind === 'bed' && data.pieceId) hits.push({...data, distance:hit.distance});
        }
        const operation = mixDropOperation(getPlan(), hits, view.pickAll(event.clientX, event.clientY, {water:true})[0], moved.entry);
        if (!operation) { el('library-status').textContent = 'Drop a mix onto a bed.'; return; }
        op(operation).catch(report); return;
      }
      const surface = surfaceAt(event, { modelParts:!!moved.material, pieceSurfaces:!moved.material });
      if (moved.material) {
        if (surface?.kind === 'fireplace') { el('library-status').textContent = 'Choose a fireplace finish in its card.'; return; }
        if (surface) choose(surface, moved.entry, event); return;
      }
      const at = ground(event); if (!surface && (!at || !contains(getPlan().site?.lot || [], at))) return;
      if (moved.online) {
        const spot = { building: surface?.building?.id, kind: surface?.kind, piece: surface?.piece?.id,
          surface: surface?.surface, side: surface?.side, point: surface?.point, ref:surface?.ref,local:surface?.local,normal:surface?.normal,ground: at };
        showDropGhost(spot, event);
        Promise.resolve(moved.start(spot)).finally(() => removeDropGhost(spot)).catch(report);
        return;
      }
      try { op(itemOperation(surface, moved.entry, at)).catch(report); } catch (error) { report(error); }
    } finally { if (!moved.online) sendSlotDrag(dragRow, 'leave', asset(moved.entry, moved.material)); dragRow = null; if (browsePending) browse().catch(report); }
  }, { capture: true });
  listen(document, 'pointercancel', event => {
    if (!drag || drag.pointer !== event.pointerId) return;
    if (!drag.online) sendSlotDrag(dragRow, 'leave', asset(drag.entry, drag.material)); dragRow = null;
    drag = null; suppressClick = false; if (browsePending) browse().catch(report);
  });
  listen(document, 'keydown', event => {
    if (isSceneSearchTarget(event.target) || event.key !== 'Escape') return;
    if (chooser) dismiss();
    else if (selection && host.contains(document.activeElement) && (!dock || dock.current() === 'library')) select(null);
    else return;
    event.stopImmediatePropagation();
  }, { capture: true });

  function siteBox(piece, kind) {
    if (siteShapeKinds.includes(kind)) {
      const ps = sitePoints(piece), box = new THREE.Box3();
      for (const [x, y] of ps) {
        const z = groundAt(getPlan(), x, y) + (piece.elevation || 0), radius = piece.at ? (piece.radius || 2) : .3;
        box.expandByPoint(new THREE.Vector3((x - radius) * FT, z * FT, -(y + radius) * FT));
        box.expandByPoint(new THREE.Vector3((x + radius) * FT, (z + (piece.height || 1)) * FT, -(y - radius) * FT));
      }
      return box;
    }
    const height = (kind === 'planting' ? piece.height || 4 : 3) * (piece.scale ?? 1), radius = (kind === 'planting' ? Math.max(1, height * .18) : 2 * (piece.scale ?? 1));
    const y = groundAt(getPlan(), ...piece.at) + (piece.elevation || 0), [x, z] = piece.at;
    return new THREE.Box3(new THREE.Vector3((x - radius) * FT, y * FT, -(z + radius) * FT),
      new THREE.Vector3((x + radius) * FT, (y + height) * FT, -(z - radius) * FT));
  }
  function siteHits(x, y) {
    const r = ray({ clientX: x, clientY: y }), hits = [];
    for (const kind of ['planting', 'furniture']) for (const [index, piece] of (getPlan()?.site?.[kind] || []).entries()) {
      if (!piece.at || !objectShown(piece, true)) continue;
      const point = r.intersectBox(siteBox(piece, kind), new THREE.Vector3());
      if (!point) continue;
      const distance = point.distanceTo(r.origin);
      hits.push({ kind, id: piece.id || `${kind}:${index}`, building: null, distance, point: point.toArray() });
    }
    // Keep every footprint under the ray so repeated clicks can reach a bed
    // beneath a tree. The shared picker compares all sources by ray distance.
    const p = ground({ clientX: x, clientY: y });
    if (p) {
      const point = new THREE.Vector3(p[0] * FT, groundAt(getPlan(), ...p) * FT, -p[1] * FT);
      const distance = point.distanceTo(r.origin);
      for (const { kind, piece } of siteRecords(getPlan()).filter(r => siteShapeKinds.includes(r.kind)).reverse()) {
        if (!objectShown(piece, true)) continue;
        const ps = sitePoints(piece);
        const hit = ['yard_rooms', 'mow_zones'].includes(kind) ? ps.some((a, i) => edgeDistance(p, a, ps[(i + 1) % ps.length]) < .6)
          : piece.kind === 'path' ? pathSurfacePolygons(piece).some(poly => inPolygon(poly, ...p)) : piece.polygon ? inPolygon(ps, ...p) : piece.at ? Math.hypot(p[0] - piece.at[0], p[1] - piece.at[1]) < (piece.radius || 2)
          : ps.some((a, i) => i + 1 < ps.length && edgeDistance(p, a, ps[i + 1]) < .6);
        if (hit) hits.push({ kind, id: piece.id, building: null, distance, point: point.toArray() });
      }
    }
    return hits.sort((a, b) => a.distance - b.distance);
  }
  function pickSite(x, y) {
    const hit = siteHits(x, y)[0];
    // Legacy placement/Move callers still respect a nearer house surface;
    // the shared selection picker consumes the complete source instead.
    return hit && !(view.pickAll(x, y)[0]?.distance < hit.distance) ? hit : null;
  }
  function refresh() {
    if (!siteDrag) view.previewSelectionBox?.(null);
  }
  const typed = createTypedValue(canvas.parentElement);
  function pointerDown(event) {
    if (!canEdit() || event.button !== 0 || tools.handleAt?.(event)) return false;
    // Only Move can drag the already selected yard body. Other presses stay
    // with the scene arbiter so a click selects and a drag navigates.
    if (el('rail-move').getAttribute('aria-pressed') !== 'true') return false;
    const picked = pickSite(event.clientX, event.clientY); if (!picked) return false;
    if (view.isPiecePickable?.(picked) === false) return false;
    const selected = tools.selection();
    if (selected.building || selected.kind !== picked.kind || selected.id !== picked.id) return false;
    onInteract?.();
    const { index, piece } = siteRecord(getPlan(), picked.id);
    const start = ground(event); if (!start) return false;
    siteDrag = { ...picked, index, start, piece, pointerId: event.pointerId, event, x: event.clientX, y: event.clientY, enabled: view.controls.enabled };
    siteSurfaceCache.plan=null;
    view.controls.enabled = false; canvas.setPointerCapture(event.pointerId); return true;
  }
  function finishBody(cancel = false, exact) {
    const g = siteDrag; if (!g) return false;
    if (!cancel && Number.isFinite(exact)) pointerMove(g.event, exact);
    siteDrag = null; typed.hide(); view.controls.enabled = g.enabled;
    if (canvas.hasPointerCapture(g.pointerId)) canvas.releasePointerCapture(g.pointerId);
    view.previewSelectionBox?.(null);
    if (!cancel && canEdit() && g.operation && g.by.some(v => Math.abs(v) > 1e-8))
      return Promise.resolve(op(g.operation, { drag: true, local: applyLocal(getPlan(), g.operation)?.plan, selection: { kind: g.kind, id: g.id },
        label: g.kind === 'planting' ? 'Moving the plant' : 'Moving the item' }));
    return true;
  }
  function pointerUp(event, cancel) {
    if (!siteDrag) return false;
    if (!cancel) pointerMove(event);
    Promise.resolve(finishBody(cancel)).catch(report); return true;
  }
  function pointerMove(event, exact) {
    if (!siteDrag) return false;
    siteDrag.event = event;
    if (!Number.isFinite(exact) && !siteDrag.operation && Math.hypot(event.clientX - siteDrag.x, event.clientY - siteDrag.y) < DRAG_THRESHOLD_PX) return true;
    const at = ground(event);
    if (at) {
      const g = siteDrag, plan = getPlan(), piece = {...g.piece};
      let by = at.map((v, i) => v - g.start[i]);
      if (Number.isFinite(exact)) { const length = Math.hypot(...by); by = by.map((v, i) => exact * (length ? v / length : i === 0 ? 1 : 0)); }
      else by = by.map(v => snapValue('move', v, !!event.shiftKey));
      g.by = by; g.operation = { op: 'move_site_item', list: g.kind, index: g.index,
        ...(piece.host?.piece ? {by} : piece.at ? { at: piece.at.map((v, i) => v + by[i]) } : { by }) };
      if(g.kind==='furniture'&&!Number.isFinite(exact)){
        const surface=surfaceAt(event,{modelParts:false,pieceSurfaces:true,skip:['item','furniture','device']});
        if(surface?.ref?.site)g.operation=itemDragOperation(surface,null,piece);
        else if(piece.host?.piece?.site===true&&(!surface||['ground','lawn'].includes(surface.kind))){
          const source=pieceFrame(plan,piece.host.piece)?hostPoint(plan,piece.host):[...(piece.at || g.start),0];
          g.operation=itemDragOperation({kind:'ground',point:source.map((v,i)=>v+(by[i] || 0))},null,piece);
        }
      }
      typed.show('length', Math.hypot(...by), [event.clientX, event.clientY]);
      for (const key of ['at', 'polygon', 'points', 'polyline']) if (piece[key])
        piece[key] = key === 'at' ? piece[key].map((v, i) => v + by[i]) : piece[key].map(p => p.map((v, i) => v + by[i]));
      if('host' in g.operation){
        if(g.operation.host){
          piece.host=g.operation.host;
          if(pieceFrame(plan,piece.host.piece))piece.at=hostPoint(plan,piece.host).slice(0,2);
        }else {piece.at=g.operation.at;delete piece.host;piece.elevation=0;}
      }
      view.previewSelectionBox?.(g.id, { box: siteBox(piece, g.kind), delta: [by[0] * FT, 0, -by[1] * FT] });
    }
    return true;
  }
  view.controls.addEventListener('change', refresh);
  listen(canvas.parentElement, 'twinrebuilt', refresh);
  signal.addEventListener('abort', () => {
    for (const spot of dropGhosts.keys()) removeDropGhost(spot);
    drag = null;
    typed.hide(); dismiss(); sendSlotDrag(dragRow, 'leave', null); dragRow = null; selectionListeners.clear(); thumbnails.current?.dispose(); if (siteDrag) view.controls.enabled = siteDrag.enabled;
    view.controls.removeEventListener('change', refresh); view.previewSelectionBox?.(null);
  }, { once: true });
  return { key: typed.key, typedValue: typed.value, commit: exact => finishBody(false, exact),
    dragging: () => !!(drag || siteDrag),
    preview(plan) {
      const selected = tools.selection(), record = !selected.building && siteRecord(plan, selected.id);
      if (!record) return;
      const before = siteRecord(getPlan(), selected.id);
      const delta = before?.piece?.at && record.piece.at
        ? [(record.piece.at[0] - before.piece.at[0]) * FT, ((record.piece.elevation || 0) - (before.piece.elevation || 0)) * FT, -(record.piece.at[1] - before.piece.at[1]) * FT]
        : null;
      view.previewSelectionBox?.(selected.id, { box: siteBox(record.piece, record.kind), delta });
    },
    siteHits, pickSite, surfaceAt, contextSurfaceAt, ceilingAt, ground, pointerDown, pointerMove, pointerUp, refresh, pick,
    selected: () => selection, select, reveal,
    onSelect(fn) { selectionListeners.add(fn); return () => selectionListeners.delete(fn); } };
}
