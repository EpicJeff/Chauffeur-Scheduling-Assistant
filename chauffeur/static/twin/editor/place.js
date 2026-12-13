import { active, report } from './api.js';

// Scene placement shares the ordinary building-piece operation and undo path.
// A wall hit (or a roof hit within a foot of it) snaps onto the outside outline.
export function chimneyPlacement(surface) {
  if(!surface || !['roof','wall'].includes(surface.kind) || surface.kind==='wall'&&!surface.piece.exterior)
    throw new Error('Click a roof or an outside wall.');
  const b=surface.building,p=surface.point.slice(0,2);
  const near=(b.walls || []).filter(w=>w.exterior && w.state!=='ghost').map(w=>{
    const d=w.to.map((v,i)=>v-w.from[i]),length2=d.reduce((s,v)=>s+v*v,0);
    const t=Math.max(0,Math.min(1,d.reduce((s,v,i)=>s+v*(p[i]-w.from[i]),0)/(length2||1)));
    const point=w.from.map((v,i)=>v+t*d[i]);
    return {point,distance:Math.hypot(...point.map((v,i)=>v-p[i]))};
  }).sort((a,b)=>a.distance-b.distance)[0];
  const at=(near && (surface.kind==='wall'||near.distance<=1)?near.point:p).map(v=>Math.round(v*2)/2);
  return {op:'add_chimney',building:b.id,at,size_ft:[3,3],top_ft:3,cap:true};
}

const el = id => document.getElementById(id);
const copy = value => structuredClone(value);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const pageKey = row => `${row.source}:${row.page}`;
const roleWords = { floor: 'Floor', roof: 'Roof', elevation: 'Outside view', plot: 'Plot plan',
  survey: 'Survey', landscape: 'Landscape plan', other: 'Other', skip: 'Skip' };
// Use textContent for names, filenames, reader hints and server sentences.
function node(tag, text, attrs = {}) {
  const result = document.createElement(tag);
  if (text !== undefined) result.textContent = text;
  for (const [key, value] of Object.entries(attrs)) result.setAttribute(key, value);
  return result;
}
function select(options, value, attrs = {}) {
  const result = node('select', undefined, attrs);
  for (const [id, label] of options) result.append(node('option', label, { value: id }));
  result.value = value;
  return result;
}
function labelled(text, control) {
  const label = node('label', text); label.append(control); return label;
}
const cleanRow = row => Object.fromEntries(['source', 'page', 'role', 'level', 'box', 'building'].map(k => [k, row[k] ?? null]));

// Both the scene and Your place use the same suggestion controls and payload.
export function plotSuggestionCard({ read, suggestion, buildings, kinds, draft, answer }) {
  const card = node('section', undefined, { class: 'editor-page', 'data-place-suggestion': suggestion.id });
  card.append(node('h3', suggestion.name || 'Building footprint'),
    node('p', "Your plot drawing shows a building here that isn't in your house yet. Accept adds it as a building footprint (or matches it to one you have); Dismiss hides it."),
    node('p', `${(suggestion.size_ft || []).map(n => Number(n).toFixed(1)).join(' by ')} feet · ${suggestion.where || ''}`));
  const name = node('input', undefined, { type: 'text', maxlength: '100', 'data-suggestion-name': '' }); name.value = draft.name;
  name.addEventListener('input', () => { draft.name = name.value; });
  const kind = select(kinds, draft.kind, { 'data-suggestion-kind': '' }); kind.addEventListener('change', () => { draft.kind = kind.value; });
  const match = select([['', 'New building'], ...buildings.map(b => [b.id, b.name])], draft.building, { 'data-suggestion-match': '' });
  match.addEventListener('change', () => { draft.building = match.value; });
  const send = action => answer(`place/plot/suggestions/${encodeURIComponent(suggestion.id)}`, {
    action, read: read.id, ...(draft.building ? { building: draft.building } : { name: draft.name.trim(), kind: draft.kind }) });
  const accept = node('button', 'Accept', { type: 'button', 'data-suggestion-accept': '' }); accept.addEventListener('click', () => send('accept'));
  const dismiss = node('button', 'Dismiss', { type: 'button', 'data-suggestion-dismiss': '' }); dismiss.addEventListener('click', () => send('dismiss'));
  card.append(labelled('Match to', match), labelled('Name', name), labelled('Kind', kind), accept, dismiss);
  return card;
}

export function createPlace({ request, getSheets, reload, follow, canEdit, panel, lotTools, onClose, getLink, getPlan, dialogs, steps }) {
  const host = el('place-view');
  let sheets = getSheets(), snapshot = {}, rows = [], saved = [], busy = false, working = null, signature = '', returnFocus = null;
  let footprints = new Map();
  const suggestionDrafts = new Map();
  let currentStep = 'Your files';
  const linkCards = new Map();
  // Each step panel says what it is for; the footer keeps a step's own guidance until an action reports.
  const about = {
    'Your files': 'The lot and every building, with their drawings and photos.',
    'Your lot': 'Where the lot is and where each building stands on it.',
    Build: 'Build one part at a time, or your whole place at once.',
    'Link to Home Assistant': 'Each building and room, with its Home Assistant area and devices.',
  };
  let reported = false;
  function stepNote() {
    if (reported) return;
    el('place-status').textContent = currentStep === 'Your lot'
      ? 'Read the plot plan to find the buildings, then place each one where it stands.'
      : currentStep === 'Build' ? dirty() ? 'Confirm your pages in Your files first. Building waits until they are saved.'
        : 'Each build asks before it spends; the amount shown is about what it costs.'
      : currentStep === 'Link to Home Assistant' ? 'Choose the Home Assistant area for each room.'
      : 'Add PDF drawings and JPEG or PNG photos to the part they show. Check each page, then confirm.';
  }
  const place = () => sheets.place || { buildings: [], lot: {}, photo_tags: {} };
  const parts = () => [{ id: 'lot', name: 'Lot' }, ...place().buildings];
  const kinds = () => (sheets.kinds || []).map(k => [k.id, k.label]);
  const buildActive = () => active(snapshot.buildState || (snapshot.build ? { state: 'running' } : null));
  const stopped = (duringBuild = false) => busy || !canEdit() || (!duringBuild && buildActive());
  const grouped = list => {
    const pages = new Map();
    for (const row of list) { const key = pageKey(row); if (!pages.has(key)) pages.set(key, []); pages.get(key).push(cleanRow(row)); }
    return [...pages].sort(([a], [b]) => a.localeCompare(b));
  };
  const dirty = () => !same(grouped(rows), grouped(saved));
  const plot = () => saved.find(row => row.building === 'lot' && row.role === 'plot');
  const plotConfirmed = () => !!plot() && rows.some(row => same(cleanRow(row), plot()));
  const hasDrawings = id => rows.some(row => row.building === id);
  const ready = id => id === 'lot' ? !!plot() : saved.some(row => row.building === id && row.role === 'floor')
    || (!hasDrawings(id) && !!place().buildings.find(b => b.id === id)?.footprint);
  const sheetURL = (source, page) => {
    const url = (window.chfBase ?? '../') + `api/house/editor/sheets/${encodeURIComponent(source)}/${page}.png`;
    return window.chfAuthUrl ? window.chfAuthUrl(url) : url;
  };
  function status(text) { reported = true; el('place-status').textContent = text; }
  function controls() {
    const blocked = stopped();
    host.querySelectorAll('input, select, button').forEach(control => {
      if (control.id !== 'place-close' && control.dataset.step === undefined) control.disabled = control.matches('[data-place-upload], [data-place-tag]') ? stopped(true) : blocked;
    });
    useMap.disabled = blocked || !Number.isFinite(mapBearing());
    host.querySelectorAll('[data-place-build]').forEach(button => {
      button.disabled = blocked || dirty() || !ready(button.dataset.placeBuild);
    });
    host.querySelectorAll('[data-place-suggest]').forEach(button => {
      const source = sheets.sources.find(s => s.id === button.dataset.placeSuggest);
      const assigned = Array.from({ length: source?.pages || 0 }, (_, i) => i + 1)
        .every(page => saved.some(row => row.source === source.id && row.page === page));
      button.disabled = blocked || assigned;
      button.title = !canEdit() ? 'Return to editing before suggesting page roles.'
        : busy ? 'Wait for the current change to finish.'
          : buildActive() ? 'Wait until the build finishes before suggesting page roles.'
            : assigned ? 'Page roles are already saved for this document. You can change each role by hand.'
              : button.getAttribute('aria-label');
    });
    el('place-build').disabled = blocked || dirty() || !parts().some(part => ready(part.id));
    el('place-confirm-pages').disabled = blocked || !rows.length;
    el('place-read-plot').disabled = blocked || !plotConfirmed();
    el('place-suggest-photos').disabled = blocked || !(sheets.sources || []).some(s => s.kind === 'photo');
    el('place-confirm-placement').disabled = blocked || !place().lot?.read;
    host.setAttribute('aria-busy', String(busy));
    stepNote();
  }
  async function work(action, duringBuild = false) {
    if (stopped(duringBuild)) return;
    busy = true; controls();
    working = (async () => {
      try { await action(); }
      catch (error) { report(error); }
      finally { busy = false; working = null; controls(); }
    })();
    return working;
  }
  async function mutate(path, method, body) {
    const result = await request(path, method, body);
    await reload();
    if (result.summary) { status(result.summary); panel.message(result.summary); }
    return result;
  }
  const patch = (id, body) => mutate(`place/buildings/${encodeURIComponent(id)}`, 'PATCH', body);
  let facing = 180, facingPointer = null;
  const dial = el('place-facing-dial'), degrees = el('place-facing-degrees');
  const mapBearing = () => snapshot.site ? snapshot.site.map_bearing_deg : place().lot?.map_bearing_deg;
  const savedFacing = () => snapshot.site?.front_bearing_deg ?? (place().lot?.front_bearing_override
    ? place().lot.front_bearing_deg : mapBearing() ?? place().lot?.front_bearing_deg) ?? 180;
  const mapNote = node('p', undefined, { class: 'place-muted', id: 'place-facing-map-note' });
  const useMap = node('button', 'Use map direction', { type: 'button', id: 'place-facing-map' });
  useMap.addEventListener('click', () => work(async () => {
    await mutate('place/lot/bearing/map', 'POST', {});
    status('Using map direction.');
  }));
  el('place-facing-form').append(mapNote, useMap);
  function showFacing(value) {
    facing = (Math.round(value) % 360 + 360) % 360;
    degrees.value = String(facing);
    dial.setAttribute('aria-valuenow', String(facing));
    dial.setAttribute('aria-valuetext', `${facing} degrees`);
    el('place-facing-house').style.transform = `rotate(${facing}deg)`;
  }
  const saveFacing = () => work(async () => {
    await mutate('place/lot/placement', 'PUT', { front_bearing_deg: facing });
    status('House facing saved.');
  });
  function pointFacing(event) {
    const rect = dial.getBoundingClientRect();
    showFacing(Math.atan2(event.clientX - rect.left - rect.width / 2,
      rect.top + rect.height / 2 - event.clientY) * 180 / Math.PI);
  }
  dial.addEventListener('pointerdown', event => {
    if (stopped() || event.button !== 0) return;
    event.preventDefault(); facingPointer = event.pointerId;
    dial.setPointerCapture?.(event.pointerId); pointFacing(event);
  });
  dial.addEventListener('pointermove', event => {
    if (facingPointer === event.pointerId && !stopped()) pointFacing(event);
  });
  dial.addEventListener('pointerup', event => {
    if (facingPointer !== event.pointerId) return;
    facingPointer = null; dial.releasePointerCapture?.(event.pointerId); saveFacing();
  });
  dial.addEventListener('pointercancel', () => { facingPointer = null; showFacing(savedFacing()); });
  dial.addEventListener('keydown', event => {
    const delta = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
    if (delta === undefined || stopped()) return;
    event.preventDefault(); showFacing(facing + delta * (event.shiftKey ? 10 : 1));
  });
  dial.addEventListener('keyup', event => {
    if (event.key.startsWith('Arrow') && !stopped()) saveFacing();
  });
  degrees.addEventListener('input', () => {
    const value = Number(degrees.value);
    if (degrees.value !== '' && Number.isInteger(value) && value >= 0 && value <= 359) showFacing(value);
  });
  el('place-facing-form').addEventListener('submit', event => {
    event.preventDefault();
    const value = Number(degrees.value);
    if (degrees.value !== '' && Number.isInteger(value) && value >= 0 && value <= 359) { showFacing(value); saveFacing(); }
  });
  async function paid(title, key, action, part = null) {
    const estimates = sheets.estimates || {};
    const estimate = key === 'build' ? part === 'place'
      ? Object.values(estimates.build || {}).reduce((sum, row) => sum + (row.total || 0), 0) + (sheets.lot_build_estimate || 0)
      : part === 'lot' ? sheets.lot_build_estimate : estimates.build?.[part]?.total : estimates[key];
    const cost = Number.isFinite(estimate) ? `about $${estimate.toFixed(2)}` : null;
    const name = place().buildings.find(b => b.id === part)?.name || 'building';
    const description = part === 'place' ? 'This reads the drawings and photos for your place'
      : part === 'lot' ? 'This reads the lot drawings' : `This reads the ${name} drawings and photos`;
    if (await window.promptConfirm(title, cost ? key === 'build' ? `${description}, ${cost} at most. Continue?` : `This will cost ${cost}. Continue?`
      : 'This reads your documents and adds to the running cost. Continue?', 'Continue', 'Cancel')) await action();
  }
  function close(notify = true) {
    if (dialogs) {
      if (dialogs.current() !== 'place-view') return;
      const callback = notifyClose; notifyClose = notify !== false;
      dialogs.closeDialog('place-view'); notifyClose = callback; return;
    }
    host.hidden = true;
    if (notify !== false) onClose?.();
    if (returnFocus?.isConnected && !returnFocus.closest('[hidden]')) returnFocus.focus();
    else el('editor-menu').querySelector('summary').focus();
  }
  function open(name = 'Your files') {
    returnFocus = document.activeElement;
    currentStep = name;
    if (dialogs) dialogs.openDialog('place-view', { title: 'Your place', onClose: () => { if (notifyClose) onClose?.(); } });
    else host.hidden = false;
    steps?.activate(name);
    host.setAttribute('data-step-panel', name); host.setAttribute('aria-label', name);
    el('place-title').textContent = name;
    el('place-about').textContent = about[name] || '';
    reported = false;
    el('editor-menu').open = false;
    showStep();
    if (name === 'Link to Home Assistant') linkSections().catch(report);
    el('place-close').focus();
  }
  function showStep() {
    host.querySelectorAll('[data-place-step]').forEach(section => { section.hidden = section.dataset.placeStep !== currentStep; });
    el('place-placement').hidden = currentStep !== 'Your lot' || !place().lot?.read && !place().lot?.placement;
    stepNote();
  }
  async function linkSections(refresh = true) {
    const link = getLink?.(), target = el('place-ha-links');
    if (!link || host.hidden || currentStep !== 'Link to Home Assistant') return;
    if (refresh) await link.refresh();
    if (host.hidden || currentStep !== 'Link to Home Assistant') return;
    const shown = new Set();
    for (const b of getPlan?.()?.buildings || []) {
      const records = [{ kind: 'building', piece: b, building: b },
        ...(b.rooms || []).filter(r => r.state !== 'ghost').map(piece => ({ kind: 'room', piece, building: b }))];
      for (const record of records) {
        const id = `${b.id}:${record.kind}:${record.piece.id}`; shown.add(id);
        let row = linkCards.get(id);
        if (!row) {
          const card = node('section', undefined, { class: 'place-card' }), title = node('h3'), body = node('div');
          card.append(title, body); row = { card, title, body }; linkCards.set(id, row); target.append(card);
        }
        row.title.textContent = record.piece.name || (record.kind === 'room' ? 'Room' : 'Building');
        link.draw(row.body, record);
      }
    }
    for (const [id, row] of linkCards) if (!shown.has(id)) { row.card.remove(); linkCards.delete(id); }
    el('place-ha-note').hidden = shown.size > 0 && !!link.state()?.available;
    el('place-ha-note').textContent = !link.state()?.available
      ? 'Home Assistant is not connected, so areas and devices are hidden.' : 'Build rooms to link them to Home Assistant.';
  }
  function pageRows(source, page) { return rows.filter(row => row.source === source && row.page === page); }
  async function move(row, part) {
    const onPage = pageRows(row.source, row.page), stored = saved.filter(r => pageKey(r) === pageKey(row));
    // A move explicitly accepts this page's draft regions, without confirming
    // the other pages. A fresh Other page uses the server's R8 creation rule.
    let region = onPage.indexOf(row);
    if (!stored.length && onPage.length === 1 && row.role === 'other' && !row.box) region = null;
    else if (!same(onPage.map(cleanRow), stored.map(cleanRow))) {
      await request('sheets/roles', 'PUT', { rows: [...saved.filter(r => pageKey(r) !== pageKey(row)), ...onPage].map(cleanRow) });
    }
    await mutate('place/pages/move', 'POST', { source: row.source, page: row.page, part,
      ...(region === null ? {} : { region }) });
  }
  function pagePreview(source, page, box) {
    const image = node('img', undefined, { src: sheetURL(source.id, page),
      alt: `${box ? 'Part of page' : 'Page'} ${page} of ${source.filename}`, loading: 'lazy' });
    if (!box) return image;
    const [x0, y0, x1, y1] = box, width = x1 - x0, height = y1 - y0;
    const crop = node('div', undefined, { class: 'place-region-preview' });
    Object.assign(image.style, { width: `${100 / width}%`, height: `${100 / height}%`,
      left: `${-100 * x0 / width}%`, top: `${-100 * y0 / height}%` });
    image.addEventListener('load', () => {
      const ratio = width * image.naturalWidth / (height * image.naturalHeight);
      crop.style.aspectRatio = String(ratio);
      crop.style.width = `min(100%, ${140 * ratio}px)`;
    });
    crop.append(image); return crop;
  }
  function pageCard(source, page, part) {
    const card = node('fieldset', undefined, { class: 'editor-page', 'data-place-page': `${source.id}:${page}` });
    card.append(node('legend', `${source.filename} · page ${page}`));
    for (const row of pageRows(source.id, page).filter(row => row.building === part)) {
      const region = node('div', undefined, { class: 'place-region' });
      region.append(pagePreview(source, page, row.box));
      if (row.box) region.append(node('p', 'One part of this page', { class: 'place-region-caption' }));
      const roles = sheets.roles?.[part === 'lot' ? 'lot' : 'building'] || [];
      const role = select(roles.map(id => [id, roleWords[id]]), row.role, { 'data-place-role': '' });
      role.addEventListener('change', () => { row.role = role.value; if (part === 'lot') row.level = null; controls(); });
      region.append(labelled('This page shows', role));
      if (part !== 'lot') {
        const level = node('input', undefined, { type: 'text', maxlength: '80', 'data-place-level': '', placeholder: 'For example, Main floor' });
        level.value = row.level || '';
        level.addEventListener('input', () => { row.level = level.value.trim() || null; controls(); });
        region.append(labelled('Level name', level));
      }
      const mover = select([['', 'Choose a part'], ...parts().filter(p => p.id !== part).map(p => [p.id, p.name])], '', { 'data-place-move': '' });
      mover.addEventListener('change', () => { if (mover.value) work(() => move(row, mover.value)); });
      region.append(labelled('Move to', mover));
      if (row.elsewhere && parts().some(p => p.id === row.elsewhere && p.id !== part)) {
        const hint = node('div', undefined, { 'data-place-hint': '' });
        hint.append(node('p', row.hint || `Page ${page} looks like the ${parts().find(p => p.id === row.elsewhere).name}.`));
        const button = node('button', 'Move it', { type: 'button' });
        button.addEventListener('click', () => work(() => move(row, row.elsewhere)));
        hint.append(button); region.append(hint);
      }
      card.append(region);
    }
    return card;
  }
  function photoCard(source) {
    const card = node('fieldset', undefined, { class: 'editor-page place-photo', 'data-place-photo': source.id });
    card.append(node('legend', source.filename), node('p', 'This photo shows'));
    const tags = place().photo_tags[source.id]?.length ? place().photo_tags[source.id] : ['lot'];
    const buttons = node('div', undefined, { class: 'editor-actions' });
    for (const part of parts()) {
      const button = node('button', part.name, { type: 'button', 'data-place-tag': part.id, 'aria-pressed': String(tags.includes(part.id)) });
      button.addEventListener('click', () => work(() => mutate(`place/photos/${encodeURIComponent(source.id)}`, 'PUT', {
        parts: tags.includes(part.id) ? tags.filter(id => id !== part.id) : [...tags, part.id] }), true)); buttons.append(button);
    }
    card.append(buttons); return card;
  }
  function shellCard(building) {
    const shell = node('fieldset', undefined, { class: 'place-shell', 'data-place-shell': building.id });
    shell.append(node('legend', 'Shape without drawings'));
    for (const [name, label, low, high, step] of [['storeys', 'Storeys', 1, 4, 1], ['wall_height', 'Wall height in feet', 6, 20, .5], ['pitch', 'Roof pitch, in 12', 0, 24, .5]]) {
      const input = node('input', undefined, { type: 'number', name, min: low, max: high, step }); input.value = building.shell[name];
      input.addEventListener('change', () => work(() => patch(building.id, { shell: { [name]: Number(input.value) } })));
      shell.append(labelled(label, input));
    }
    for (const [name, label, values] of [['roof', 'Roof', ['gable', 'hip', 'shed', 'flat']], ['door_side', 'Door side', ['front', 'back', 'left', 'right']]]) {
      const input = select(values.map(v => [v, v[0].toUpperCase() + v.slice(1)]), building.shell[name], { name });
      input.addEventListener('change', () => work(() => patch(building.id, { shell: { [name]: input.value } })));
      shell.append(labelled(label, input));
    }
    const size = node('form', undefined, { class: 'place-size', 'data-place-size': '' });
    const fp = footprints.get(building.id), extent = axis => fp?.length ? Math.max(...fp.map(p => p[axis])) - Math.min(...fp.map(p => p[axis])) : '';
    for (const [name, label, axis] of [['width', 'Width in feet', 0], ['depth', 'Depth in feet', 1]]) {
      const input = node('input', undefined, { type: 'number', name, min: '.1', step: 'any', required: '' });
      input.value = extent(axis); size.append(labelled(label, input));
    }
    size.append(node('button', 'Set size', { type: 'submit' }));
    size.addEventListener('submit', event => {
      event.preventDefault();
      work(() => {
        const width = Number(size.elements.width.value), depth = Number(size.elements.depth.value);
        const [x, y] = footprints.get(building.id)?.[0] || [0, 0];
        return patch(building.id, { footprint: [[x, y], [x + width, y], [x + width, y + depth], [x, y + depth]], footprint_from: 'typed' });
      });
    });
    shell.append(size);
    if (place().lot?.read || place().lot?.placement) {
      const draw = node('button', 'Draw on the lot', { type: 'button', 'data-place-draw': '' });
      draw.addEventListener('click', () => {
        close(); lotTools()?.drawFootprint(building.id);
      }); shell.append(draw);
    }
    return shell;
  }
  function partCard(part) {
    const lot = part.id === 'lot';
    const card = node('section', undefined, { class: 'place-card', ...(lot ? { id: 'place-lot' } : { 'data-place-building': part.id }) });
    const head = node('header'); head.append(node('h3', part.name));
    if (!lot) head.append(node('span', sheets.kinds.find(k => k.id === part.kind)?.label || 'Other'));
    card.append(head);
    if (!lot) {
      const locate = node('button', 'Place on the lot', { type: 'button' });
      locate.addEventListener('click', () => { close(); lotTools()?.focusBuilding(part.id); }); card.append(locate);
      const details = node('details'); details.append(node('summary', 'Name and kind'));
      const name = node('input', undefined, { type: 'text', maxlength: '100' }); name.value = part.name;
      name.addEventListener('change', () => work(() => patch(part.id, { name: name.value.trim() })));
      const kind = select(kinds(), part.kind);
      kind.addEventListener('change', () => work(() => patch(part.id, { kind: kind.value })));
      details.append(labelled('Name', name), labelled('Kind', kind));
      const remove = node('button', 'Remove building', { type: 'button' });
      remove.addEventListener('click', () => work(async () => {
        if (await window.promptConfirm(`Remove ${part.name}?`, 'Only a building without pages or built pieces can be removed.', 'Remove', 'Keep it'))
          await mutate(`place/buildings/${encodeURIComponent(part.id)}`, 'DELETE');
      })); details.append(remove); card.append(details);
    }
    const upload = node('input', undefined, { type: 'file', multiple: '', accept: 'application/pdf,image/jpeg,image/png', 'data-place-upload': part.id });
    upload.addEventListener('change', async event => {
      const files = Array.from(event.target.files);
      // Chosen files are never dropped: they wait for a change still saving.
      while (busy && working) await working;
      work(async () => {
        const errors = []; let added = 0;
        for (const file of files) {
          if (!['application/pdf', 'image/jpeg', 'image/png'].includes(file.type)) { errors.push(`${file.name} could not be added: Choose a PDF, JPEG or PNG file.`); continue; }
          status(`Uploading ${file.name}…`);
          const data = new FormData(); data.append('part', part.id); data.append('kind', file.type === 'application/pdf' ? 'drawing' : 'photo'); data.append('file', file);
          try { await request('sources', 'POST', data, 'twin'); added++; }
          catch (error) { errors.push(`${file.name} could not be added: ${error.message}`); if (error.signedOut) break; }
        }
        await reload(); status(added ? 'Files added. Check each drawing page, then confirm.' : 'No files were added. Check the errors and try again.');
        if (errors.length) report(new Error(errors.join('\n')));
      }, true).finally(() => { upload.value = ''; });
    });
    card.append(labelled('Add drawings or photos', upload));
    let documents = 0;
    for (const source of sheets.sources.filter(s => s.kind === 'drawing')) {
      const pages = [...new Set(rows.filter(r => r.source === source.id && r.building === part.id).map(r => r.page))];
      if (!pages.length) continue;
      documents += pages.length;
      for (const page of pages) card.append(pageCard(source, page, part.id));
      const suggest = node('button', 'Suggest page roles', { type: 'button', 'data-place-suggest': source.id,
        'aria-label': `Suggest page roles for ${source.filename}` });
      suggest.addEventListener('click', () => work(() => paid('Suggest page roles?', 'roles', async () => {
        const result = await request('sheets/suggest', 'POST', { source: source.id });
        const assigned = new Set(saved.filter(r => r.source === source.id).map(r => r.page));
        const suggestions = result.rows.filter(r => !assigned.has(r.page));
        const suggested = new Set(suggestions.map(r => r.page));
        // Preserve the page order even when a reader lists the pages differently.
        const byPage = new Map();
        for (let page = 1; page <= source.pages; page++) byPage.set(page, suggestions.filter(r => r.page === page)
          .map(r => ({ ...r, source: source.id, building: r.building ?? source.part })));
        rows = rows.filter(r => r.source !== source.id || !suggested.has(r.page));
        rows.push(...[...byPage.values()].flat());
        status('These are suggestions. Check the roles and level names, then confirm.'); render();
      }))); card.append(suggest);
    }
    const photos = sheets.sources.filter(s => s.kind === 'photo' && (place().photo_tags[s.id]?.length ? place().photo_tags[s.id] : ['lot']).includes(part.id));
    for (const photo of photos) card.append(photoCard(photo));
    if (!documents && !photos.length) card.append(node('p', 'No drawings or photos yet.', { class: 'place-muted' }));
    if (!lot && !hasDrawings(part.id)) card.append(shellCard(part));
    return card;
  }
  function buildCard(part) {
    const card = node('section', undefined, { class: 'place-card' });
    const estimate = part.id === 'lot' ? sheets.lot_build_estimate : sheets.estimates?.build?.[part.id]?.total;
    card.append(node('h3', part.name), node('p', `about $${Number(estimate || 0).toFixed(2)}`));
    const build = node('button', part.id === 'lot' ? 'Build the lot' : 'Build this building',
      { type: 'button', 'data-place-build': part.id, class: 'place-primary' });
    build.addEventListener('click', () => work(() => buildPart(part.id))); card.append(build);
    return card;
  }
  async function buildPart(part) {
    await paid(part === 'place' ? 'Build your place?' : part === 'lot' ? 'Build the lot?' : 'Build this building?', 'build', async () => {
      const result = await request('build', 'POST', { part });
      close(); await follow(result.id);
    }, part);
  }
  function plotSuggestions() {
    const host = el('place-suggestions'); host.replaceChildren();
    const read = place().lot?.read;
    for (const suggestion of read?.suggestions || []) {
      if (suggestion.state !== 'open') continue;
      const draftKey = `${read.id}:${suggestion.id}`;
      if (!suggestionDrafts.has(draftKey)) suggestionDrafts.set(draftKey, { name: suggestion.name || '', kind: 'other', building: '' });
      const draft = suggestionDrafts.get(draftKey);
      host.append(plotSuggestionCard({ read, suggestion, buildings: place().buildings, kinds: kinds(), draft,
        answer: (path, body) => work(() => mutate(path, 'POST', body)) }));
    }
  }
  function photoSuggestions() {
    const host = el('place-photo-suggestions'); host.replaceChildren();
    for (const photo of place().photo_read?.photos || []) {
      const tags = place().photo_tags[photo.source] || ['lot'];
      for (const id of photo.parts.filter(id => !tags.includes(id))) {
        const part = parts().find(p => p.id === id); if (!part) continue;
        const row = node('div', undefined, { 'data-photo-suggestion': '', class: 'editor-page' });
        row.append(node('p', `${sheets.sources.find(s => s.id === photo.source)?.filename || 'Photo'} · Also shows ${part.name}`));
        const add = node('button', 'Add', { type: 'button' });
        add.addEventListener('click', () => work(() => mutate(`place/photos/${encodeURIComponent(photo.source)}`, 'PUT', { parts: [...tags, id] })));
        row.append(add); host.append(row);
      }
    }
    for (const suggestion of place().photo_read?.shells || []) {
      const building = place().buildings.find(b => b.id === suggestion.building);
      if (!building || hasDrawings(building.id) || building.shell_from === 'photos') continue;
      const shell = Object.fromEntries(['storeys', 'roof', 'pitch'].map(key => [key, suggestion[key]]));
      const row = node('div', undefined, { 'data-shell-suggestion': building.id, class: 'editor-page' });
      row.append(node('p', `${building.name} · From photos: ${shell.storeys} ${shell.storeys === 1 ? 'storey' : 'storeys'}, ${shell.roof}, ${shell.pitch} in 12`));
      const use = node('button', 'Use these', { type: 'button' });
      use.addEventListener('click', () => work(() => patch(building.id, { shell, shell_from: 'photos' }))); row.append(use); host.append(row);
    }
  }
  function render() {
    if (facingPointer === null && document.activeElement !== degrees && document.activeElement !== dial)
      showFacing(savedFacing());
    const mapped = mapBearing(), source = snapshot.site?.map_bearing_source ?? place().lot?.map_bearing_source;
    mapNote.textContent = Number.isFinite(mapped)
      ? `Map direction: ${Math.round(mapped)}° (${source === 'footprint' ? 'building footprint' : 'nearest street'}).`
      : 'Map direction is unavailable. Set the facing by hand.';
    const addKind = el('place-add-kind'), chosenKind = addKind.value;
    addKind.replaceChildren(...kinds().map(([value, label]) => node('option', label, { value })));
    if (kinds().some(([id]) => id === chosenKind)) addKind.value = chosenKind;
    el('place-cards').replaceChildren(...parts().map(partCard));
    el('place-build-cards').replaceChildren(...parts().map(buildCard));
    for (const [id, title, key] of [['place-read-plot', 'Read the plot plan', 'plot'], ['place-suggest-photos', 'Suggest from photos', 'photos']])
      el(id).textContent = `${title} · about $${Number(sheets.estimates?.[key] || 0).toFixed(2)}`;
    plotSuggestions();
    photoSuggestions();
    showStep(); controls();
  }
  function sync(nextSheets, nextSnapshot) {
    const nextSignature = JSON.stringify([nextSheets, nextSnapshot.site, nextSnapshot.build, nextSnapshot.buildState?.state, canEdit()]);
    snapshot = nextSnapshot;
    if (signature === nextSignature) { controls(); return; }
    signature = nextSignature;
    const previousSaved = saved;
    sheets = nextSheets; saved = (sheets.page_roles || []).map(cleanRow);
    const nextRows = [];
    for (const source of sheets.sources || []) {
      if (source.kind !== 'drawing') continue;
      for (let page = 1; page <= source.pages; page++) {
        const key = `${source.id}:${page}`, old = previousSaved.filter(r => pageKey(r) === key), now = saved.filter(r => pageKey(r) === key);
        const draft = rows.filter(r => pageKey(r) === key);
        nextRows.push(...copy(same(old, now) && draft.length ? draft : now.length ? now
          : [{ source: source.id, page, building: source.part, role: 'other', level: null, box: null }]));
      }
    }
    rows = nextRows;
    footprints = new Map(place().buildings.filter(b => b.footprint).map(b => [b.id, copy(b.footprint)]));
    render();
  }
  el('place-close').addEventListener('click', () => close());
  let notifyClose = true;
  host.addEventListener('keydown', event => {
    if (dialogs) return;
    if (event.key === 'Escape') { event.preventDefault(); close(); }
  });
  el('place-add-form').addEventListener('submit', event => {
    event.preventDefault(); work(async () => {
      await mutate('place/buildings', 'POST', { name: el('place-add-name').value.trim(), kind: el('place-add-kind').value });
      el('place-add-name').value = '';
    });
  });
  el('place-confirm-pages').addEventListener('click', () => work(async () => {
    await request('sheets/roles', 'PUT', { rows: rows.map(cleanRow) }); await reload(); status('Pages confirmed. You can build now.');
  }));
  el('place-read-plot').addEventListener('click', () => work(() => paid('Read the plot plan?', 'plot', async () => {
    await request('place/plot/read', 'POST', {}); await reload(); status('Check each footprint before accepting it.');
  })));
  el('place-suggest-photos').addEventListener('click', () => work(() => paid('Suggest from photos?', 'photos', async () => {
    await request('place/photos/suggest', 'POST', {}); await reload(); status('Check the photo suggestions before adding them.');
  })));
  el('place-build').addEventListener('click', () => work(() => buildPart('place')));
  el('place-confirm-placement').addEventListener('click', () => work(async () => {
    await mutate('place/lot/placement', 'PUT', { street_edge: place().lot?.read?.street_edge, footprints: [] });
    status('Placement confirmed.');
  }));
  el('place-in-scene').addEventListener('click', () => { close(); lotTools()?.showLot(); });
  return { open, close, isOpen: () => !host.hidden, sync, refreshLink: () => linkSections(false) };
}
