import { drawBedPlants, rememberBedPlantNote } from './bed_card.js';
import { drawMowZoneArea } from './mow_zone_area.js';
import { objectReferenceChoices, sitePoints, siteRecords } from '../objects.js';
import { editVertex } from './polygon_handles.js';
import { shapeKey, shapeCentre, shapeSize, transformShape, shapeOperation, closedShape } from './site_shapes.js';
import { roundPit, firePitOptions } from '../fire_pits.js';
import { linkEntityPicker } from './object_shelf.js';
import { pathOutline, pathHasWidths, pathWidthsAfterEdit } from '../path_shapes.js';
import { PAVER_DEFAULTS, paverSettings } from '../paver_layout.js';
import { materialSlot } from './material_slot.js';
import { surfaceDescription } from './material_catalog.js';
import { resolveSurfaceMaterial } from '../surface_material.js';
import { porchFoundationRole } from '../twin_porch_foundation.js';
import { drawWaterDrive } from './water_drive.js';
import { drawYardFireplaceShelf } from './yard_fireplace_shelf.js';

const title = word => word[0].toUpperCase() + word.slice(1);
const ROLE_WORDS = { patio_concrete: 'Concrete', paving: 'Pavers', base: 'Stone', fence: 'Wood', mulch: 'Mulch', granite: 'Granite', lawn: 'Grass' };
// The parts of each yard feature that take a Library material, with the look each part has
// by default (user, 2026-11-13: every feature gets a material slot).
export function siteMaterialSlots(kind, piece) {
  if(kind==='fireplaces')return [['surround','Surround','Stone'],['upper','Upper','Stone'],['outside','Outside','Stone'],['mantel','Mantel','Wood'],['hearth','Hearth','Stone']];
  const role = piece.material === 'concrete' ? 'patio_concrete' : piece.material;
  if (kind === 'fire_pit') {
    const top = piece.top ?? (piece.fuel === 'gas' ? 'granite' : 'none');
    return [['body', 'Body', title(piece.body || 'stone')], ...(top === 'none' ? [] : [['top', 'Top', title(top)]])];
  }
  if (kind === 'hardscape') return [['surface', 'Surface', ROLE_WORDS[role || 'paving'] || title(role)],
    ...(piece.kind === 'path' && piece.edging === 'curb' ? [['edging', 'Curb', 'Concrete']] : []),
    ...(piece.kind === 'path' && ['gravel', 'sand'].includes(paverSettings(piece)?.joint)
      ? [['joint', 'Joint', paverSettings(piece).joint === 'gravel' ? 'Stone' : 'Sand']] : [])];
  if (kind === 'beds') return [['fill', 'Fill', ROLE_WORDS[role || 'mulch'] || title(role)]];
  if (kind === 'pool') return [['coping', 'Coping', ROLE_WORDS[role || 'paving'] || title(role)], ['interior', 'Interior', 'Pool tile'], ['waterline', 'Waterline tile', 'Blue tile'], ['water', 'Water', 'House water']];
  if (['ledge', 'steps'].includes(kind)) return [['interior', 'Interior', 'Pool interior'], ['coping', 'Coping', 'Pool liner']];
  // A flush spa's outer wall is under the pool water, so only a raised spa has cladding.
  if (kind === 'spa') return [['coping', 'Coping', 'Pool coping'], ['interior', 'Interior', 'Pool interior'], ['waterline', 'Waterline tile', 'Pool waterline tile'],
    ...((piece.mode ?? 'raised') === 'raised' ? [['wall', 'Cladding', 'Stone']] : []), ['water', 'Water', 'Pool water']];
  if (kind === 'edges') return [['strip', 'Strip', ROLE_WORDS[role || 'lawn'] || title(role)]];
  if (kind === 'fence') return [['boards', piece.type === 'panel' ? 'Panel' : ['picket', 'metal'].includes(piece.type) ? 'Pickets' : 'Boards', 'Wood'],
    ['posts', 'Posts', 'Wood'], ['rails', piece.type === 'panel' ? 'Top rail' : 'Rails', 'Wood']];
  return [];
}

export function siteMaterialDescription(plan, kind, piece, part, ref, kit = {}) {
  const pool = plan.site?.pool || {}, feature = ['ledge','steps','spa'].includes(kind);
  const material = piece.material === 'concrete' ? 'patio_concrete' : piece.material;
  let role = kit.materials?.[material] ? material : ({hardscape:'paving',beds:'mulch',edges:'lawn',fence:'fence'}[kind] || 'paving');
  const descriptor = {ref};
  if (kind === 'pool' || feature) {
    role = part === 'water' ? 'water' : part === 'wall' ? 'base' : 'pool_' + part;
    if (feature && part !== 'wall') descriptor.parents = [pool.materials?.[part]];
    if (part === 'coping') descriptor.fallback = resolveSurfaceMaterial(plan, {role:kit.materials?.[pool.material] ? pool.material : 'paving', kit});
  } else if (kind === 'hardscape' && part !== 'surface') role = part === 'edging' ? 'patio_concrete' : paverSettings(piece)?.joint === 'sand' ? 'paver_sand' : 'base';
  else if (kind === 'fire_pit') role = part === 'body' ? porchFoundationRole(firePitOptions(piece).body)
    : (piece.top === 'concrete' ? 'patio_concrete' : 'granite');
  else if(kind==='fireplaces')role=part==='mantel'?(kit.materials?.retaining_timber?'retaining_timber':kit.materials?.door?'door':kit.materials?.fence?'fence':'trim'):(kit.materials?.base?'base':kit.materials?.porch_brick?'porch_brick':'siding');
  const result = surfaceDescription(plan, {...descriptor, role}, kit);
  if (feature && part === 'coping' && kind !== 'spa') {
    const chosen = ref?.id || ref?.color || pool.materials?.coping?.id || pool.materials?.coping?.color
      || result.ref.color || result.source.kind !== 'kit';
    if (!chosen) {
      const liner = siteMaterialDescription(plan, kind, piece, 'interior', piece.materials?.interior, kit);
      return {...liner, inherited:true, text:`Pool liner: ${liner.current.name}`, ref:{...liner.ref, ...(result.ref.uv ? {uv:result.ref.uv} : {})}};
    }
  }
  if (!ref?.id && descriptor.parents?.some(parent => parent?.id)) result.text = `From the pool: ${result.current.name}`;
  return result;
}

// Old rooms kept only the copied outline. New ones retain the source id even
// after either outline is edited. Never guess another feature after deletion.
export function yardRoomFeatures(plan, room) {
  const features = siteRecords(plan).filter(r => ['pool', 'hardscape', 'beds', 'fire_pit'].includes(r.kind));
  if (room.feature) return features.filter(r => r.kind === room.feature.list && r.piece.id === room.feature.id
    && (!room.feature.feature || r.piece.features?.some(f => f.kind === 'spa' && f.id === room.feature.feature)));
  const same = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-6;
  return features.filter(({kind, piece}) => {
    const polygon = kind === 'fire_pit' && roundPit(piece)
      ? Array.from({length: 32}, (_, i) => [piece.at[0] + ((piece.radius ?? 2) + 1.5) * Math.cos(i * Math.PI / 16),
        piece.at[1] + ((piece.radius ?? 2) + 1.5) * Math.sin(i * Math.PI / 16)])
      : piece.kind === 'path' ? pathOutline(piece) : piece.polygon;
    if (!polygon || polygon.length !== room.polygon.length) return false;
    return polygon.some((p, start) => same(p, room.polygon[0]) && [1, -1].some(direction =>
      room.polygon.every((q, i) => same(q, polygon[(start + direction * i + polygon.length) % polygon.length]))));
  });
}

// Uses the object shelf's labels, number inputs and Advanced disclosure.
export function drawSiteShapeShelf(host, record, { library, ownSlot, canEdit, queue, op, report, getPlan = () => ({}), getRecord = () => record, onSaved = () => {}, haAvailable = false, onMakeRoom = () => {}, getKit = () => ({}), onDrawFeature = () => {} }) {
  if(record.kind==='fireplaces')return drawYardFireplaceShelf(host,record,{library,ownSlot,canEdit,queue,op,report,getPlan,getKit,onSaved});
  const section = document.createElement('section'); section.setAttribute('aria-label', 'Yard shape properties'); host.append(section);
  const advanced = document.createElement('details'), summary = document.createElement('summary'); summary.textContent = 'Advanced'; advanced.dataset.keepPlace = 'advanced'; advanced.append(summary);
  const save = change => queue(async () => {
    if (!canEdit()) return;
    const current = getRecord(); if (!current) return;
    const result = await op(shapeOperation(current, typeof change === 'function' ? change(current.piece) : change));
    if (current.kind === 'beds') rememberBedPlantNote(current.piece.id, result?.bed_note || '');
  }).catch(report).finally(onSaved);
  function field(text, value, change, parent = section, numeric = true, allowEmpty = false) {
    const label = document.createElement('label'); label.textContent = text;
    const input = document.createElement('input'); input.type = numeric ? 'number' : 'text'; input.step = 'any'; input.value = value; input.disabled = !canEdit(); input.setAttribute('aria-label', text);
    input.addEventListener('change', () => {
      if (!canEdit()) return;
      const empty = !String(input.value).trim();
      if (!allowEmpty && empty || numeric && !empty && !Number.isFinite(Number(input.value))) { report(new Error('Use a finite number.')); onSaved(); return; }
      save(p => change(p, numeric ? (empty ? null : Number(input.value)) : input.value));
    });
    label.append(input); parent.append(label); return input;
  }
  function choice(text, value, values, change, {allowNone = false} = {}) {
    const label = document.createElement('label'); label.textContent = text;
    const input = document.createElement('select'); input.setAttribute('aria-label', text); input.disabled = !canEdit();
    for (const [id, title] of values) { const option = document.createElement('option'); option.value = id; option.textContent = title; option.disabled = id === '' && !allowNone; input.append(option); }
    input.value = value; input.addEventListener('change', () => { if (canEdit()) save(change(input.value)); });
    label.append(input); section.append(label);
  }
  const { piece, kind } = record, centre = shapeCentre(piece), size = shapeSize(piece);
  if (['pool', 'spa'].includes(kind)) drawWaterDrive(section, {getRecord, canEdit, queue, op, report, onSaved, shapeOperation});
  if (kind === 'beds') drawBedPlants(section, {getPlan, getRecord, getKit, canEdit, queue, op, report, onSaved, ownSlot});
  const poolFeature = ['ledge', 'steps', 'spa'].includes(kind);
  const path = piece.kind === 'path';
  if (!poolFeature && !['yard_rooms', 'mow_zones'].includes(kind))
    field('Height above surface (ft)', piece.elevation || 0, (_, elevation) => ({ elevation }));
  if (['yard_rooms', 'mow_zones'].includes(kind)) {
    const name = field('Name', piece.name, (_, name) => ({ name: name.trim() }), section, false);
    name.maxLength = 40; name.minLength = 1;
    if (kind === 'yard_rooms' && !haAvailable) field('Home Assistant area', piece.ha_area || '', (_, ha_area) => ({ ha_area: ha_area.trim() || null }), section, false, true);
  }
  if (kind === 'mow_zones') {
    choice('Mower', piece.mower || '', objectReferenceChoices(getPlan(), 'mower'), mower => ({mower: mower || null, area: null}), {allowNone: true});
    const area = drawMowZoneArea(section, {getRecord, canEdit, queue, report, onSaved,
      save: change => {const current = getRecord(); return current && op(shapeOperation(current, change));}});
    ownSlot?.(area);
  }
  if (['pool', 'hardscape', 'beds', 'fire_pit', 'spa'].includes(kind) && (piece.polygon || path || kind === 'fire_pit')) {
    const button = document.createElement('button'); button.type = 'button'; button.textContent = 'Make this a room'; button.disabled = !canEdit();
    button.addEventListener('click', () => queue(async () => {
      if (!canEdit()) return;
      const current = getRecord(); if (!current) return;
      await op(kind === 'spa' ? { op: 'make_yard_room', list: 'pool', feature: current.piece.id }
        : current.piece.kind === 'path'
        ? { op: 'add_site_shape', list: 'yard_rooms', name: (current.piece.name || 'Path').slice(0, 40), polygon: pathOutline(current.piece) }
        : { op: 'make_yard_room', list: current.kind, id: current.piece.id });
      onMakeRoom();
    }).catch(report));
    section.append(button);
  }
  if (kind === 'fire_pit') {
    const gas = piece.fuel === 'gas';
    const legacy = !firePitOptions(piece).detailed;
    choice('Fuel', legacy ? '' : piece.fuel || 'wood', [...(legacy ? [['', 'Wood (original ring)']] : []), ['wood', 'Wood'], ['gas', 'Gas']], fuel => ({fuel}));
    choice('Body', piece.body || 'stone', [['stone', 'Stone'], ['brick', 'Brick'], ['concrete', 'Concrete']], body => ({body}));
    choice('Top', piece.top ?? (gas ? 'granite' : 'none'), [['none', 'None'], ['granite', 'Granite'], ['concrete', 'Concrete']], top => ({top}));
    const height = field('Height (in)', piece.height_in ?? (gas ? 18 : 16.8), (_, height_in) => ({height_in})); height.min = '6'; height.max = '30';
    if (gas) choice('Fire glass colour', piece.glass || 'amber', [['amber', 'Amber'], ['blue', 'Blue'], ['clear', 'Clear']], glass => ({glass}));
    const entity = field('Linked switch', piece.entity || '', (_, entity) => ({entity: entity.trim() || null}), section, false, true);
    linkEntityPicker(entity);
  }
  if (['beds', 'hardscape', 'edges', 'pool'].includes(kind)) choice('Material', piece.material === 'concrete' ? 'patio_concrete' : piece.material || (kind === 'beds' ? 'mulch' : kind === 'edges' ? 'lawn' : 'paving'),
    [['mulch', 'Mulch'], ['patio_concrete', 'Concrete'], ['paving', 'Pavers'], ['lawn', 'Grass'], ['base', 'Stone'], ['fence', 'Wood']], material => ({ material }));
  // One op per change: { materials: { part: slot or null } } (null is the default look).
  for (const [part, label, defaultLabel] of siteMaterialSlots(kind, piece)) section.append(materialSlot({ library, ownSlot,
    materialSurface: () => ({ kind, pieceId: piece.id, slot: part }),
    label, value: piece.materials?.[part] || null, defaultLabel, kit: getKit(), readOnly: () => !canEdit(), report,
    resolve: ref => siteMaterialDescription(getPlan(), kind, getRecord()?.piece || piece, part, ref, getKit()),
    onChange: slot => queue(async () => {
      const current = getRecord(); if (!current) return;
      await op(shapeOperation(current, { materials: { [part]: slot } }));
    }).finally(onSaved) }));
  if (path) {
    const pavers = paverSettings(piece);
    choice('Surface', pavers ? 'pavers' : 'solid', [['solid', 'Solid'], ['pavers', 'Pavers']], surface => ({pavers:surface === 'pavers' ? {...PAVER_DEFAULTS} : null}));
    if (pavers) {
      const change = (p, values) => ({pavers:{...PAVER_DEFAULTS, ...p.pavers, ...values}});
      choice('Layout', pavers.layout, [['stepping', 'Stepping stones'], ['grid', 'Grid'], ['running_bond', 'Running bond'], ['diagonal', 'Diagonal'], ['herringbone', 'Herringbone']], layout => p => change(p,{layout}));
      for (const [key, text, min, max] of [['length_in', 'Paver length (in)', 2, 60], ['width_in', 'Paver width (in)', 2, 60],
        ['gap_in', 'Gap (in)', 0, 48], ['rotation', 'Rotation (degrees)', -90, 90]]) {
        const input = field(text, pavers[key], (p, value) => change(p,{[key]:value})); input.min = String(min); input.max = String(max);
      }
      choice('Edges', pavers.edge, [['whole', 'Whole pavers only'], ['cut', 'Cut at the edge']], edge => p => change(p,{edge}));
      choice('Joints', pavers.joint, [['grass', 'Grass'], ['gravel', 'Gravel'], ['sand', 'Sand'], ['none', 'None']], joint => p => change(p,{joint}));
      choice('Lay', pavers.lay, [['ground', 'Follow the ground'], ['level', 'Level']], lay => p => change(p,{lay}));
    }
    const width = field('Width (ft)', piece.width ?? 3, (_, width) => ({ width })); width.min = '1'; width.max = '30';
    const widthHint = document.createElement('p'); widthHint.textContent = 'Points without their own width'; section.append(widthHint);
    choice('Width change', piece.width_blend || 'smooth', [['smooth', 'Smooth'], ['straight', 'Straight']], width_blend => ({ width_blend }));
    const pts = sitePoints(piece);
    let widthsHost = section;
    if (pts.length > 12) {
      const details = document.createElement('details'), sum = document.createElement('summary');
      sum.textContent = 'Point widths'; details.dataset.keepPlace = 'point-widths'; details.append(sum); section.append(details); widthsHost = details;
    }
    pts.forEach((_, index) => {
      const current = piece.widths?.[index];
      const input = field(`Point ${index + 1} (ft)`, current == null ? '' : current, (p, value) => {
        if (value != null && (value < 1 || value > 30)) throw new Error('Choose a number from 1 to 30.');
        const widths = Array.isArray(p.widths) ? [...p.widths] : sitePoints(p).map(() => null);
        widths[index] = value;
        return { widths: widths.some(w => w != null) ? widths : null };
      }, widthsHost, true, true);
      input.min = '1'; input.max = '30'; input.placeholder = String(piece.width ?? 3);
    });
    if (pathHasWidths(piece)) {
      const reset = document.createElement('button'); reset.type = 'button'; reset.textContent = 'Reset widths';
      reset.disabled = !canEdit();
      reset.addEventListener('click', () => save(() => ({ widths: null })));
      section.append(reset);
    }
    choice('Corner style', piece.corner || 'mitred', [['mitred', 'Mitred'], ['rounded', 'Rounded']], corner => ({ corner }));
    field('Corner radius (ft)', piece.radius ?? piece.width ?? 3, (_, radius) => ({ radius }));
    choice('Smooth curve', piece.smooth ? 'yes' : 'no', [['no', 'No'], ['yes', 'Yes']], smooth => ({ smooth: smooth === 'yes' }));
    choice('Edging', piece.edging || 'none', [['none', 'None'], ['curb', 'Curb (0.25 ft high, 0.5 ft wide)']], edging => ({ edging }));
  }
  for (const [i, axis] of ['X', 'Y'].entries()) field(`Centre ${axis} (ft)`, centre[i], (p, v) => transformShape(p, { centre: shapeCentre(p).map((n, j) => j === i ? v : n) }));
  if (kind === 'fire_pit' && roundPit(piece)) {
    field('Radius (ft)', piece.radius ?? 2, (_, radius) => ({ radius }));
    field('Angle (degrees)', piece.rotation || 0, (p, rotation) => transformShape(p, { rotation }));
  }
  else {
    if (kind !== 'fence') {
      if (!poolFeature) field('Angle (degrees)', piece.rotation || 0, (p, rotation) => transformShape(p, { rotation }));
      field('Size (%)', 100, (p, percent) => {
        if (!(percent > 0)) throw new Error('Use a positive size.');
        return transformShape(p, { scale: [percent / 100, percent / 100] });
      });
    }
    for (const [i, title] of (path ? ['Centre line X span (ft)', 'Centre line Y span (ft)'] : ['Width (ft)', 'Depth (ft)']).entries()) field(title, size[i], (p, v) => {
      const current = shapeSize(p)[i];
      if (!(v > 0 && current > 0)) throw new Error('Use a positive size on an axis with a nonzero span.');
      return transformShape(p, { scale: [0, 1].map(j => j === i ? v / current : 1) });
    });
    for (const [i, axis] of ['X', 'Y'].entries()) field(`${axis} scale (%)`, 100, (p, v) => {
      if (!(v > 0)) throw new Error('Use a positive scale.');
      return transformShape(p, { scale: [0, 1].map(j => j === i ? v / 100 : 1) });
    }, advanced);
    const note = document.createElement('p'); note.textContent = poolFeature ? 'Edit corner coordinates under Advanced to reshape the outline.'
      : 'Drag corners to reshape. Drag or tap + to add a corner. Alt-click a corner to remove it. Turn snaps to 15 degrees; hold Shift for free turn.'; section.append(note);
    sitePoints(piece).forEach((point, index) => {
      for (const [axis, text] of ['X', 'Y'].entries()) field(`Point ${index + 1} ${text} (ft)`, point[axis], (p, v) => ({ [shapeKey(p)]: editVertex(sitePoints(p), { index }, sitePoints(p)[index].map((n, i) => i === axis ? v : n)) }), advanced);
      const button = document.createElement('button'); button.type = 'button'; button.textContent = `Remove corner ${index + 1}`;
      button.disabled = !canEdit() || sitePoints(piece).length <= (closedShape(record) ? 3 : 2);
      button.addEventListener('click', () => save(p => {
        const nextPoints = editVertex(sitePoints(p), { index }, point, { remove: true, closed: closedShape(record) });
        const widths = p.kind === 'path' && nextPoints.length !== sitePoints(p).length
          ? pathWidthsAfterEdit(p, nextPoints, { index, remove: true }) : undefined;
        return { [shapeKey(p)]: nextPoints, ...(widths !== undefined ? { widths } : {}) };
      })); advanced.append(button);
    });
  }
  if (kind === 'pool') {
    field('Pool depth (ft)', piece.depth ?? 5, (_, depth) => ({ depth }));
    field('Coping (ft)', piece.coping ?? 1, (_, coping) => ({ coping }));
    for (const [feature, text] of [['ledge', 'tanning ledge'], ['steps', 'steps'], ['spa', 'spa']]) {
      const button = document.createElement('button'); button.type = 'button'; button.textContent = `Add ${text}`;
      button.disabled = !canEdit() || (piece.features?.length || 0) >= 12;
      button.addEventListener('click', () => { if (canEdit()) onDrawFeature(feature); }); section.append(button);
    }
    for (const f of piece.features || []) {
      const row = document.createElement('details'), heading = document.createElement('summary');
      heading.textContent = { ledge: 'Tanning ledge', steps: 'Steps', spa: 'Spa' }[f.kind]; row.open = true; row.dataset.poolFeature = f.id;
      row.append(heading); section.append(row);
      drawSiteShapeShelf(row, { kind: f.kind, piece: f }, { library, ownSlot, canEdit, queue, op, report, getKit, onSaved, onMakeRoom,
        getRecord: () => { const p = getRecord()?.piece.features?.find(p => p.id === f.id); return p ? { kind: p.kind, piece: p } : null; } });
      const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Delete'; remove.disabled = !canEdit();
      remove.addEventListener('click', async () => {
        if (!canEdit() || !await window.promptConfirm(`Delete ${heading.textContent.toLowerCase()}?`, 'Undo restores it.', 'Delete', 'Cancel')) return;
        queue(() => canEdit() && op({ op: 'delete_pool_feature', id: f.id })).catch(report).finally(onSaved);
      }); row.append(remove);
    }
  }
  if (kind === 'ledge' || kind === 'spa') {
    const input = field('Water depth (in)', piece.depth_in ?? (kind === 'ledge' ? 10 : 36), (_, depth_in) => ({ depth_in }));
    input.min = kind === 'ledge' ? '6' : '24'; input.max = kind === 'ledge' ? '18' : '48';
  }
  if (kind === 'steps') {
    const input = field('Treads', piece.treads ?? 3, (_, treads) => ({ treads })); input.min = '1'; input.max = '6'; input.step = '1';
    choice('Entry edge', piece.entry_edge ?? 0, piece.polygon.map((_, i) => [String(i), `Edge ${i + 1}`]), entry_edge => ({ entry_edge: Number(entry_edge) }));
  }
  if (kind === 'spa') {
    const seat = field('Bench seat depth (in)', piece.bench_in ?? 18, (_, bench_in) => ({ bench_in })); seat.min = '12'; seat.max = '30';
    const width = field('Bench width (in)', piece.bench_width_in ?? 18, (_, bench_width_in) => ({ bench_width_in })); width.min = '0'; width.max = '36';
    const note = document.createElement('p'); note.textContent = '0 width means no bench.'; section.append(note);
    choice('Mode', piece.mode ?? 'raised', [['raised', 'Raised'], ['flush', 'Flush']], mode => ({ mode }));
    if ((piece.mode ?? 'raised') === 'raised') {
      const input = field('Raise above deck (in)', piece.raise_in ?? 12, (_, raise_in) => ({ raise_in })); input.min = '6'; input.max = '24';
    }
    choice('Spillover', (piece.spillover ?? true) ? 'yes' : 'no', [['yes', 'Yes'], ['no', 'No']], spillover => ({ spillover: spillover === 'yes' }));
  }
  if (kind === 'fence') {
    choice('Fence type', piece.type || 'plank', [['plank', 'Wood plank'], ['picket', 'Picket'], ['metal', 'Metal picket'], ['panel', 'Panel']], type => ({ type }));
    const height = field('Height (ft)', piece.height ?? 6, (_, height) => ({ height })); height.min = '2'; height.max = '10';
    if ('style' in piece) field('Style', piece.style, (_, style) => ({ style }), section, false);
  }
  section.append(advanced);
}
