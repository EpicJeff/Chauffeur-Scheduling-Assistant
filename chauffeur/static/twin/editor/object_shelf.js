import { drawCopyOnLow } from './copy_on_low.js';
import { schema, propertyFields, objectOperation, hasHostedTilt, objectReferenceChoices, objectPinHint } from '../objects.js';
import { libUrl, modelRecord } from '../twin_library.js';
import { request } from './api.js';
import { createSlotRow, idleLibrary } from './slot_row.js';
import { describeMaterial } from './material_catalog.js';
import { prepareModelParts } from './model_records.js';
import { resolvePart } from '../model_parts.js';
import { garageLink, garageTarget } from '../garage_door.js';
import { cleanerEntries } from '../live/cleaner_models.js';
import { mowerEntries } from '../live/mower_models.js';

const labels = { rotation: 'Yaw (degrees)', pitch: 'Pitch (degrees)', roll: 'Roll (degrees)', scale: 'Scale (factor)', scale_axes: 'X, Y, Z scale', mirror_x: 'Mirror left-right', mirror_y: 'Mirror front-back', casts_shadow: 'Casts shadow', visible_in: 'Visible in', tint: 'Material tint', elevation: 'Height above surface (ft)', emissive: 'Emissive', emissive_color: 'Glow colour', light_entity: 'Linked HA light (optional)', object_kind: 'Object kind' };
export const isObject = record => record && (['item', 'planting', 'furniture'].includes(record.kind) || record.kind === 'anchor' && !record.piece.device);

let entityList = 0;
// Text entry always works, including when HA is disconnected or the linked
// entity is temporarily missing. Suggestions use the existing entity endpoint.
export function linkEntityPicker(input, domains = ['light', 'switch', 'input_boolean', 'fan']) {
  const list = document.createElement('datalist'); list.id = 'twin-entity-' + ++entityList;
  input.setAttribute('list', list.id); input.placeholder = 'switch.fire_pit'; input.parentElement.append(list);
  return Promise.allSettled(domains.map(async domain => {
    const response = await fetch((window.chfBase ?? '../') + 'api/ha/entities?domain=' + domain);
    if (!response.ok) return [];
    const rows = await response.json(); return Array.isArray(rows) ? rows : [];
  })).then(results => {
    const rows = results.flatMap(r => r.status === 'fulfilled' ? r.value : [])
      .filter(row => domains.includes(row.entity_id?.split('.')[0]));
    if (domains.includes('cover') && domains.includes('binary_sensor')) {
      const rank = row => row.entity_id?.startsWith('cover.') && (row.device_class || row.attributes?.device_class) === 'garage' ? 0
        : row.entity_id?.startsWith('binary_sensor.') && ['garage_door', 'door', 'opening'].includes(row.device_class || row.attributes?.device_class) ? 1 : 2;
      rows.sort((a, b) => rank(a) - rank(b));
    }
    for (const row of rows) {
      const option = document.createElement('option'); option.value = row.entity_id;
      option.label = row.attributes?.friendly_name || row.name || row.entity_id; list.append(option);
    }
    return rows;
  });
}

export function drawClearTilt(host, record, { canEdit, queue, op, report, getRecord = () => record }) {
  if (!canEdit() || !hasHostedTilt(record)) return;
  const clear = document.createElement('button'); clear.type = 'button'; clear.textContent = 'Clear tilt';
  clear.disabled = !canEdit();
  clear.addEventListener('click', () => {
    if (!canEdit()) return;
    queue(() => {
      const current = getRecord();
      if (canEdit() && hasHostedTilt(current)) return op(objectOperation(current, { pitch: 0, roll: 0 }));
    }).catch(report);
  });
  host.append(clear);
}

export function drawObjectShelf(host, record, { canEdit, queue, op, report, getRecord = () => record, getPlan = () => ({}), getKit = () => ({}), devices = [], library = idleLibrary, ownSlot = () => {} }) {
  const { piece, kind } = record;
  const section = document.createElement('section'); section.setAttribute('aria-label', 'Object properties'); host.append(section);
  const advanced = document.createElement('details'), summary = document.createElement('summary'); summary.textContent = 'Advanced'; advanced.append(summary);
  advanced.dataset.keepPlace = 'advanced';
  const save = properties => queue(() => canEdit() && op(objectOperation(record, properties))).catch(report);
  const robot = ['robot_vacuum','robot_mop','cleaner_dock'].includes(piece.object_kind);
  const placement = robot ? document.createElement('div') : section;
  drawClearTilt(placement, record, { canEdit, queue, op, report, getRecord });
  if(piece.host?.piece?.site===true){
    for(const [index,title] of ['Along piece (ft)','Across piece (ft)','Height on piece (ft)','Distance from surface (ft)'].entries()){
      const label=document.createElement('label');label.textContent=title;
      const input=document.createElement('input');input.type='number';input.step='any';input.disabled=!canEdit();input.setAttribute('aria-label',title);
      input.value=index===3?piece.offset || 0:piece.host.at[index];
      input.addEventListener('change',()=>{
        if(!canEdit()||!input.value.trim())return;const value=Number(input.value);if(!Number.isFinite(value))return;
        queue(()=>{const current=getRecord()?.piece;if(!current)return;
          const change=index===3?{offset:value}:{host:{...current.host,at:current.host.at.map((v,i)=>i===index?value:v)}};
          return op({op:'move_site_item',list:'furniture',id:piece.id,...change});
        }).catch(report);
      });label.append(input);placement.append(label);
    }
  }
  const s = schema();
  if (!s) return;
  if (kind !== 'opening') {
    drawMowerModelSlot(placement, record, {canEdit, queue, op, report, getRecord, getKit, library, ownSlot});
    const coordinates = piece.host ? Object.keys(piece.host).filter(key => typeof piece.host[key] === 'number') : piece.at ? ['x', 'y'] : [];
    for (const [index, coordinate] of coordinates.entries()) {
      const label = document.createElement('label'); label.textContent = piece.host ? ({u: 'Across room (%)', v: 'Along room (%)', at: 'Along surface (ft)', z: 'Height on surface (ft)', edge: 'Roof edge'}[coordinate] || coordinate) : `Position ${coordinate} (ft)`;
      const input = document.createElement('input'); input.type = 'number'; input.step = 'any'; input.setAttribute('aria-label', label.textContent);
      input.value = piece.host ? piece.host[coordinate] * (['u', 'v'].includes(coordinate) ? 100 : 1) : piece.at[index]; input.disabled = !canEdit();
      input.addEventListener('change', () => {
        if (!canEdit() || !input.value.trim()) return;
        const value = Number(input.value) / (piece.host && ['u', 'v'].includes(coordinate) ? 100 : 1);
        queue(() => {
          const current = getRecord()?.piece; if (!current) return;
          return op(current.host ? { op: 'move_hosted', building: record.building.id, id: piece.id, host: { ...current.host, [coordinate]: value } }
            : { op: 'move_site_item', list: kind, index: record.index, at: current.at.map((v, i) => i === index ? value : v) });
        }).catch(report);
      });
      label.append(input); placement.append(label);
    }
  }
  const fields = kind === 'opening' ? s.opening : { object_kind: { type: 'choice', choices: Object.keys(s.kinds), default: kind === 'planting' ? 'plant' : 'furniture' }, ...propertyFields(piece, kind) };
  for (const [field, spec] of Object.entries(fields)) {
    if(spec.shelf===false)continue;
    if (kind === 'opening' && field === 'glass') continue;
    if (['object', 'ha_entity'].includes(spec.type) || spec.free && piece.host || spec.type !== 'object_ref' && spec.kind && spec.kind !== piece.kind || field === 'model' || kind === 'item' && ['scale', 'rotation'].includes(field)) continue;
    const label = document.createElement('label'); label.textContent = spec.label || labels[field] || field[0].toUpperCase() + field.slice(1);
    if (spec.readonly) {
      const text = document.createElement('output'); text.setAttribute('aria-label', label.textContent);
      text.textContent = field === 'map_rotation_deg' ? (piece[field] == null ? 'Not fixed' : 'Fixed') : piece[field] ? 'Pinned' : 'Not pinned'; label.append(text); section.append(label);
      const pinHint = objectPinHint(getPlan(), piece, field);
      if (pinHint) {
        const hint = document.createElement('p'); hint.textContent = pinHint; section.append(hint);
      }
      continue;
    }
    const input = document.createElement(['choice', 'object_ref'].includes(spec.type) ? 'select' : 'input');
    input.setAttribute('aria-label', label.textContent);
    if (spec.type === 'object_ref') for (const [value, name] of objectReferenceChoices(getPlan(), spec.kind)) {
      const option = document.createElement('option'); option.value = value; option.textContent = name; input.append(option);
    }
    if (spec.choices) for (const value of spec.choices) { const option = document.createElement('option'); option.value = value; option.textContent = spec.labels?.[value] || value; input.append(option); }
    const value = kind === 'opening' && field === 'door_style' && !piece.door_style && piece.glass === 'half'
      ? 'half_lite' : piece[field] ?? spec.default;
    if (spec.type === 'boolean') { input.type = 'checkbox'; input.checked = !!value; }
    else {
      if (!spec.choices && spec.type !== 'object_ref') input.type = ['number', 'angle'].includes(spec.type) ? 'number' : 'text';
      input.value = Array.isArray(value) ? value.join(', ') : value ?? '';
      if (input.type === 'number') { input.step = spec.integer ? '1' : 'any'; input.min = spec.min ?? -360; input.max = spec.max ?? 360; }
    }
    input.disabled = !canEdit();
    input.addEventListener('change', () => {
      if (!canEdit()) return;
      let next = spec.type === 'boolean' ? input.checked : ['number', 'angle'].includes(spec.type) ? Number(input.value) : input.value;
      if (['number', 'angle'].includes(spec.type) && !input.value.trim()) { report(new Error('Use a finite number.')); return; }
      if (spec.type === 'axes') next = input.value.split(',').map(Number);
      if (spec.type === 'visibility') next = input.value.split(',').map(s => s.trim()).filter(Boolean);
      if (['color', 'light', 'lawn_mower', 'vacuum', 'object_ref'].includes(spec.type) && !next) next = null;
      save({ [field]: next });
    });
    label.append(input); (spec.advanced ? advanced : section).append(label);
    if (field === 'light_entity') linkEntityPicker(input, ['light', 'switch']);
    if (spec.type === 'vacuum') { linkEntityPicker(input, ['vacuum']); input.placeholder = 'vacuum.robot'; }
    if (spec.type === 'lawn_mower') { linkEntityPicker(input, ['lawn_mower']); input.placeholder = 'lawn_mower.robot'; }
  }
  if (kind !== 'opening') {
    if (robot) section.append(placement);
    drawModelParts(section, record, { canEdit, queue, op, report, getRecord, getKit, library, ownSlot });
    drawCopyOnLow(section, record, {canEdit, report, ownSlot, getPlan, getKit,
      getPiece:() => getRecord()?.piece, save});
    section.append(advanced); return;
  }
  if (piece.kind === 'garage') drawGarageLink(section, record, { canEdit, queue, op, report, devices, getRecord, ownSlot });
  drawOpeningModelSlot(section, record, { canEdit, queue, op, report, getRecord, getKit, library, ownSlot });
  drawCopyOnLow(section, record, {canEdit, report, ownSlot, getPlan, getKit,
    getPiece:() => getRecord()?.piece, save});
}

// Use the same Model slot row and library hand path as opening/fixture models.
export function drawMowerModelSlot(host, record, {canEdit, queue, op, report, getRecord=()=>record,
  getKit=()=>({}), library=idleLibrary, ownSlot=()=>{}, assign}) {
  const expected = record.piece.object_kind;
  if (!['mower','mower_dock','robot_vacuum','robot_mop','cleaner_dock'].includes(expected) || !['item','furniture'].includes(record.kind)) return;
  const fallback = [...mowerEntries,...cleanerEntries].find(entry=>entry.object_kind===expected);
  const current = () => {
    const id=getRecord()?.piece.asset;
    return [...mowerEntries,...cleanerEntries].find(entry=>entry.id===id) || {id, kind:'furniture', name:getKit().manifest?.[id]?.name || id || fallback.name};
  };
  const save = id => assign ? assign(id) : queue(() => {
    if (canEdit()) return op(objectOperation(getRecord(), {asset:id}));
  });
  const row=createSlotRow({label:'Model', subject:`${expected.replace('_',' ')} model`, library,
    current, readOnly:()=>!canEdit(), accepts:entry=>entry.kind===expected || entry.kind==='furniture'
      && (!entry.object_kind || entry.object_kind===expected),
    apply:entry=>save(entry.id), clear:{enabled:()=>getRecord()?.piece.asset!==fallback.id,run:()=>save(fallback.id)}});
  host.append(row.element); ownSlot(row); return row;
}

function drawGarageLink(host, record, { canEdit, queue, op, report, devices, getRecord = () => record, ownSlot = () => {} }) {
  const { piece, building } = record;
  const section = document.createElement('section'); section.setAttribute('aria-label', 'Home Assistant');
  const heading = document.createElement('h3'); heading.textContent = 'Home Assistant'; section.append(heading);
  const label = document.createElement('label'); label.textContent = 'Open/closed from';
  const input = document.createElement('input'); input.type = 'text'; input.setAttribute('aria-label', label.textContent);
  input.value = piece.entity || ''; input.disabled = !canEdit(); label.append(input); section.append(label);
  const clear = document.createElement('button'); clear.type = 'button'; clear.textContent = 'Clear';
  clear.setAttribute('aria-label', 'Clear open/closed entity'); clear.disabled = !canEdit(); section.append(clear);
  const status = document.createElement('p'); status.setAttribute('aria-live', 'polite'); section.append(status); host.append(section);
  // The card receives the HA catalogue, while the authored host lives on the building.
  const placed = (building.devices || []).map(p => ({ ...devices.find(d => d.device_id === p.device),
    device_id: p.device, building: building.id, host: p.host }));
  let rows = null, saved = piece.entity || '', pending = saved;
  const show = () => {
    clear.hidden = !saved;
    const currentPiece = getRecord()?.piece || piece;
    const link = garageLink({ devices: placed }, { buildings: [{ id: building.id, openings: [{ ...currentPiece, entity: saved }] }] }, building.id, piece.id);
    let text;
    if (rows && !rows.length) text = 'Home Assistant is not connected.';
    else if (!link.entity) text = 'Not linked. Pick a sensor, or drag a garage door device onto it.';
    else {
      const row = rows?.find(r => r.entity_id === link.entity), state = row?.state;
      const available = link.entity.startsWith('cover.') ? ['open', 'opening', 'closing', 'closed'].includes(state) : ['on', 'off'].includes(state);
      const name = row?.attributes?.friendly_name || row?.name || link.entity;
      const suffix = rows === null ? '' : ` · ${!available ? 'Unavailable' : garageTarget(link.entity, row).open ? 'Open' : 'Closed'}`;
      text = `Follows ${name} (${link.source === 'picked' ? 'picked here' : 'placed on this door'})${suffix}`;
    }
    if (currentPiece.model) text += ' · A Library model does not open; clear the model to animate.';
    status.textContent = text;
  };
  const save = next => {
    if (next === pending) { input.value = next; return; }
    pending = next;
    queue(async () => {
      if (canEdit() && next !== saved) {
        await op(objectOperation(record, { entity: next || null }));
        saved = next;
      }
      pending = saved;
      input.value = saved; show();
    }).catch(error => { pending = saved; input.value = saved; show(); report(error); });
  };
  input.addEventListener('change', () => { if (canEdit()) { const next = input.value.trim(); save(next); } });
  clear.addEventListener('click', () => { if (canEdit()) save(''); });
  ownSlot({ refresh: show, dispose() {} });
  show();
  linkEntityPicker(input, ['cover', 'binary_sensor']).then(next => { rows = next; show(); });
  input.placeholder = 'binary_sensor.garage_door';
}

// Single and set Properties share the same Library acceptance/reveal path.
// The set card supplies one assignment that batches all of its per-piece ops.
export function drawOpeningModelSlot(host, record, { canEdit, queue, op, report,
  library = idleLibrary, ownSlot = () => {}, records = [record], assign, showParts = true, generatedLabel = 'Generated', modelLabel = 'Model', subject = null, expectedKind = null, acceptModel = null, rejectedModelReason = null, getRecord = () => record, getKit = () => ({}) }) {
  const expected = expectedKind || (record.piece.kind === 'window' ? 'window' : 'door');
  let entries = [], currentId = record.piece.model || null, disposed = false;
  let mixed = records.some(row => (row.piece.model || null) !== currentId);
  const current = () => {
    if (mixed) return { name: 'Mixed' };
    if (!currentId) return { name: generatedLabel };
    const entry = entries.find(entry => entry.id === currentId) || window.twinManifest?.[currentId];
    return { id: currentId, kind: expected, name: entry?.name || currentId,
      thumb: entry?.thumb || entry?.thumbnail_url || (entry?.thumbnail ? libUrl(currentId, entry.thumbnail) : null) };
  };
  const assignModel = async id => {
    if (!canEdit()) return;
    if (assign) await assign(id);
    else await queue(() => canEdit() && op(objectOperation(record, { model: id })));
    currentId = id; mixed = false;
  };
  const mergedEntry=entry=>({...getKit().manifest?.[entry.id],...entry,...entries.find(row=>row.id===entry.id)});
  const row = createSlotRow({ label: modelLabel, subject: `${subject || expected} model`, describeUse: true, library,
    readOnly: () => !canEdit(), current,
    accepts: entry => acceptModel ? acceptModel(mergedEntry(entry)) : entry.kind === expected || entry.kind === 'furniture' && (entry.object_kind === expected || entry.category === expected),
    rejectedReason: rejectedModelReason ? entry=>rejectedModelReason(mergedEntry(entry)) : null,
    apply: entry => {
      const previous = entries.find(row => row.id === entry.id) || window.twinManifest?.[entry.id];
      entries = [...entries.filter(row => row.id !== entry.id), { ...previous, ...entry }];
      return assignModel(entry.id);
    }, clear: () => assignModel(null) });
  host.append(row.element);
  ownSlot({ ...row, dispose() { disposed = true; row.dispose(); } });
  (acceptModel ? request('models','GET',undefined,'').then(data=>data.models||[]) : request('imports', 'GET', undefined, 'twin')).then(imports => {
    if (disposed) return;
    entries = [...imports.filter(entry => !entry.archived && !entries.some(row => row.id === entry.id)), ...entries]; row.refresh();
  }).catch(report);
  if (showParts && records.length === 1) drawModelParts(host, record, { canEdit, queue, op, report, getRecord, getKit, library, ownSlot });
  return row;
}

// The same rows own hosted objects, yard copies and opening models. Keep the
// part map out of the schema's generic fields; each save reads the latest copy.
function drawModelParts(host, record, { canEdit, queue, op, report, getRecord = () => record, getKit, library, ownSlot }) {
  const asset = (record.kind === 'opening' ? record.piece.model : record.piece.asset)?.replace(/^polyhaven:/, '');
  if (!asset || (record.kind === 'planting' && !asset.startsWith('import-'))) return;
  let disposed = false, reported = false, model = null, materials = record.piece.model_materials || {}, signature = null;
  const rows = [], section = document.createElement('section');
  const readModel = () => canEdit() ? prepareModelParts(asset, getKit()) : modelRecord(asset);
  const readFailed = error => { if (!disposed && !reported) { reported = true; report(error); } };
  const catalogueChanged = () => { if (!disposed) rows.forEach(row => row.refresh()); };
  document.addEventListener('chf-material-catalogue', catalogueChanged);
  section.setAttribute('aria-label', 'Parts');
  section.hidden = true;
  host.append(section);
  ownSlot({ refresh() {
    materials = getRecord()?.piece.model_materials || {};
    readModel().then(showParts).catch(readFailed);
  }, dispose() { disposed = true; document.removeEventListener('chf-material-catalogue', catalogueChanged); rows.forEach(row => row.dispose()); } });
  function showParts(nextModel) {
    if (disposed) return;
    model = nextModel;
    const nextSignature = JSON.stringify((model.parts || []).map(part => [part.key,part.name,part.has_uv]));
    if (nextSignature === signature) { rows.forEach(row => row.refresh()); return; }
    signature = nextSignature;
    rows.forEach(row => row.dispose()); rows.length = 0; section.replaceChildren();
    section.hidden = !model.parts?.length;
    if (section.hidden) return;
    const heading = document.createElement('h3'); heading.textContent = 'Parts'; section.append(heading);
    const save = (key, value) => queue(async () => {
      if (!canEdit()) return;
      const current = getRecord(); if (!current) return;
      if ((current.kind === 'opening' ? current.piece.model : current.piece.asset)?.replace(/^polyhaven:/, '') !== asset)
        throw new Error('That copy now uses a different model.');
      const next = { ...(current.piece.model_materials || materials) };
      const entry = typeof value === 'function' ? value(next[key]) : value;
      if (entry) next[key] = entry; else delete next[key];
      await op(objectOperation(current, { model_materials:next }));
      materials = next;
    });
    for (const part of model.parts) {
      const ref = () => materials[part.key] || model.materials?.[part.key];
      const original = () => ref()?.material === 'original';
      const ownMaterial = () => !!materials[part.key]?.material && materials[part.key].material !== 'original';
      const label = part.key !== part.name ? part.key : part.name;
      const current = () => !ref() || original() ? { name:label } : { ...describeMaterial({id:ref().material}, getKit()), kind:'material' };
      const row = createSlotRow({ label, subject:`${label} part material`, library,
        readOnly:() => !canEdit(), accepts:entry => entry.kind === 'material', current,
        inherited:() => !materials[part.key],
        detail:() => {
          const provenance = original() ? 'original (this copy)' : materials[part.key] ? current().name
            : model.materials?.[part.key] ? `${current().name}, from the model` : 'original';
          return ownMaterial() || original() ? provenance : `${provenance}; texture is set on the model in the Library`;
        },
        texture:{ value:() => resolvePart(part, model.materials, materials), editable:ownMaterial, hasUv:() => !!part.has_uv,
          setField:(field, value) => save(part.key, entry => {
            if (!entry?.material || entry.material === 'original') throw new Error('Choose a material for this copy before changing its texture.');
            const next = { ...entry, texture:entry.texture || 'real', [field]:value };
            if (next.texture === 'model') next.tiles ??= 1;
            else delete next.tiles;
            return next;
          }) },
        apply:entry => save(part.key, {material:entry.id}),
        clear:{ enabled:() => !!materials[part.key], run:() => save(part.key, null) },
        reset:{label:'Use original',enabled:() => !!ref()?.material && !original(),run:() => save(part.key, {material:'original'})} });
      row.element.dataset.modelPart = part.key;
      section.append(row.element); rows.push(row);
    }
  }
  readModel().then(showParts).catch(readFailed);
}
