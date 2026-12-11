import * as THREE from 'three';
import { PLANT_FIELDS, PLANT_GROUPS, COST_WARN_RATIO, cleanOptions } from '../plant_species.js';
import { createThumbnailRenderer } from '../model_thumbnails.js';
import { plantSeason } from '../sky/seasons.js';
import { createPreview } from './preview.js';
import { node, button } from './properties.js';

const copy = value => structuredClone(value);
const at = (value, path) => path.split('.').reduce((v, key) => v?.[key], value);
function put(value, path, next) {
  const keys = path.split('.'), last = keys.pop();
  for (const key of keys) value = value[key] ||= {};
  value[last] = next;
}
// EZ-Tree owns its module-level maps. Only generated geometry and materials
// belong to this panel; disposing a shared map would break the next preview.
function release(tree) {
  const geometries = new Set(), materials = new Set();
  tree?.traverse(o => { if (o.geometry) geometries.add(o.geometry); if (o.material) [].concat(o.material).forEach(m => materials.add(m)); });
  geometries.forEach(g => g.dispose()); materials.forEach(m => m.dispose());
}
function costOf(tree) {
  let triangles = 0;
  tree.traverse(o => { if (o.isMesh) triangles += (o.geometry.index?.count || o.geometry.attributes.position?.count || 0) / 3; });
  return { triangles: Math.round(triangles), leafCards: (tree.leavesMesh?.geometry.attributes.position?.count || 0) / 4 };
}

export function mountPlants(panel, { api, initialPlantId = null, kit = window.twinKit || {},
  createPreview: previewFactory = createPreview, presetTree: generateOverride = null } = {}) {
  const abort = new AbortController(), { signal } = abort;
  let stopped = false, active = true, frame = null, tree = null, current = null, turn = 0;
  let species = [], presets = [], generate, presetOptions, oakTriangles = 1, heaviest = 1, seed = 1, height = 25;
  let busy = false, refitPreview = true, controlsAbort = null, gridAbort = null, chain = Promise.resolve();
  const thumbs = createThumbnailRenderer(), pictures = new Map(), costs = new Map();
  const costKey = (base, options) => JSON.stringify([base, cleanOptions(options || {})]);
  panel.replaceChildren();
  const status = node('output', 'Opening Plants…', 'place-muted'); status.setAttribute('role', 'status');
  const error = node('output', null, 'library-anchor-warning'); error.dataset.plantError = ''; error.setAttribute('role', 'alert');
  const layout = node('div', null, 'library-layout'), left = node('section', null, 'library-browser'),
    centre = node('section', null, 'library-preview'), right = node('aside', null, 'library-properties');
  left.setAttribute('aria-label', 'Plant catalogue'); centre.setAttribute('aria-label', 'Live plant preview'); right.setAttribute('aria-label', 'Plant species settings');
  layout.append(left, centre, right); panel.append(node('p', 'Save a species to update every place it is planted.', 'place-muted'), status, error, layout);
  const report = failure => { if (!stopped) error.textContent = failure.message || String(failure); };
  const run = task => async () => {
    if (stopped || busy) return;
    busy = true; syncActions(); error.textContent = '';
    try { await task(); } catch (failure) { report(failure); }
    finally { busy = false; if (!stopped) syncActions(); }
  };
  const newButton = button('New species from…', 'new-plant', () => {
    if (!current || busy) return;
    newForm.hidden = false; newName.value = ''; newKind.value = current.draft.kind; newSeason.value = current.draft.season;
    newSource.textContent = 'From ' + current.draft.name; newName.focus();
  }, signal);
  const archivedLabel = node('label', 'Show archived'), archived = node('input'); archived.type = 'checkbox'; archived.dataset.showArchived = '';
  archivedLabel.prepend(archived);
  const search = node('input'); search.type = 'search'; search.placeholder = 'Search plants'; search.setAttribute('aria-label', 'Search plants');
  const grid = node('div', null, 'library-grid'); grid.dataset.plantGrid = '';
  left.append(newButton, search, archivedLabel, grid);
  archived.addEventListener('change', drawGrid, { signal }); search.addEventListener('input', drawGrid, { signal });
  const newForm = node('section', null, 'library-part'); newForm.hidden = true;
  const newSource = node('p'), newName = node('input'); newName.type = 'text'; newName.maxLength = 60; newName.dataset.newPlantName = '';
  const label = (host, text, control) => { const wrapper = node('label', text); wrapper.append(control); control.setAttribute('aria-label', text); host.append(wrapper); };
  const choice = (values, labels = {}) => { const select = node('select'); for (const value of values) { const option = node('option', labels[value] || value); option.value = value; select.append(option); } select.value = values[0]; return select; };
  const newKind = choice(['tree', 'shrub']), newSeason = choice(['deciduous', 'evergreen']);
  label(newForm, 'Species name', newName); label(newForm, 'Kind', newKind); label(newForm, 'Season', newSeason); newForm.prepend(newSource);
  const validName = value => { const name = value.trim(); if (!name || name.length > 60) throw new Error('Give the plant a name from 1 to 60 characters.'); return name; };
  newForm.append(button('Create species', 'create-plant', run(async () => {
    const source = current.draft, name = validName(newName.value);
    const record = await api('editor/plants', 'POST', { name, kind: newKind.value, season: newSeason.value,
      base: source.base, options: cleanOptions(source.options) });
    if (stopped) return;
    species.push(record); newForm.hidden = true; publish(); await select(record.id);
  }), signal), button('Cancel', 'cancel-plant', () => { newForm.hidden = true; }, signal));
  left.append(newForm);
  const canvas = node('canvas'); canvas.setAttribute('aria-label', 'Orbit plant preview with 6 ft scale figure');
  const preview = previewFactory(canvas), previewActions = node('div', null, 'editor-actions');
  const heightInput = node('input'); heightInput.type = 'number'; heightInput.min = '.1'; heightInput.max = '200'; heightInput.step = '.1'; heightInput.value = String(height);
  const seedInput = node('input'); seedInput.type = 'number'; seedInput.min = '0'; seedInput.max = '2147483647'; seedInput.step = '1'; seedInput.value = '1';
  label(previewActions, 'Preview height (ft)', heightInput); label(previewActions, 'Preview seed', seedInput);
  previewActions.append(button('Shuffle seed', 'shuffle-plant', () => { seed = Math.floor(Math.random() * 2147483647); seedInput.value = String(seed); schedule(); }, signal));
  heightInput.addEventListener('input', () => { const n = Number(heightInput.value); if (Number.isFinite(n) && n > 0) { height = Math.min(200, Math.max(.1, n)); refitPreview = true; schedule(); } }, { signal });
  seedInput.addEventListener('input', () => { const n = Number(seedInput.value); if (Number.isFinite(n)) { seed = Math.min(2147483647, Math.max(0, Math.round(n))); schedule(); } }, { signal });
  const heightLabel = node('p', null, 'place-muted'); heightLabel.dataset.plantHeightLabel = '';
  const cost = node('output'); cost.dataset.plantCost = ''; cost.setAttribute('aria-live', 'polite');
  const warning = node('p', 'This species is heavier than the kit plants. It may take longer to draw.', 'library-anchor-warning'); warning.dataset.plantWarning = ''; warning.hidden = true;
  centre.append(cost, warning, canvas, heightLabel, node('p', '6 ft scale figure · Drag to orbit · Scroll or pinch to zoom', 'place-muted'), previewActions);
  const actions = node('div', null, 'editor-actions'), identity = node('div'), controls = node('div'); right.append(actions, identity, controls);
  const saveButton = button('Save', 'save-plant', run(() => flush()), signal);
  const nameInput = node('input'); nameInput.type = 'text'; nameInput.maxLength = 60; nameInput.dataset.plantName = '';
  const renameButton = button('Rename', 'rename-plant', run(() => mutate({ name: validName(nameInput.value) })), signal);
  const duplicateButton = button('Duplicate', 'duplicate-plant', run(async () => {
    const ctx = current; await flush();
    const record = await api(endpoint(ctx) + '/duplicate', 'POST');
    if (stopped) return;
    species.push(record); publish(); await select(record.id);
  }), signal);
  const archiveButton = button('Archive', 'archive-plant', run(async () => {
    const value = !current.draft.archived; await mutate({ archived: value });
    if (value) archived.checked = true;
    drawGrid();
  }), signal);
  actions.append(saveButton, duplicateButton, archiveButton);
  label(identity, 'Name', nameInput); identity.append(renameButton);
  const kindInput = choice(['tree', 'shrub']), seasonInput = choice(['deciduous', 'evergreen']);
  label(identity, 'Kind', kindInput); label(identity, 'Season', seasonInput);
  for (const [control, key] of [[kindInput, 'kind'], [seasonInput, 'season']]) control.addEventListener('change', () => {
    if (!current || current.preset || busy) return;
    if (key === 'kind' && height === (current.draft.kind === 'shrub' ? 4 : 25)) {
      height = control.value === 'shrub' ? 4 : 25; heightInput.value = String(height); refitPreview = true; schedule();
    }
    current.draft[key] = control.value; current.pending[key] = control.value; status.textContent = 'Unsaved changes';
  }, { signal });
  const endpoint = ctx => 'editor/plants/' + encodeURIComponent(ctx.draft.id);
  function publish() { if (!stopped) document.dispatchEvent(new CustomEvent('chf-plant-species')); }
  function updateRow(record) {
    const i = species.findIndex(row => row.id === record.id);
    if (i < 0) species.push(record); else species[i] = record;
    drawGrid();
  }
  async function flush() {
    const ctx = current;
    if (!ctx || ctx.preset) return;
    const pending = ctx.pending;
    if (!Object.keys(pending).length) return ctx.inflight || chain;
    const patch = { ...pending, ...(pending.options ? { options: cleanOptions(pending.options) } : {}) };
    ctx.pending = {};
    const operation = chain.then(() => api(endpoint(ctx), 'PATCH', patch)).then(record => {
      if (stopped) return;
      // Edits made during a save stay in the draft and in the next patch.
      ctx.draft = { ...record, ...ctx.pending }; updateRow(record); publish();
      if (ctx === current) status.textContent = Object.keys(ctx.pending).length ? 'Unsaved changes' : 'Saved';
    }).catch(failure => { ctx.pending = { ...patch, ...ctx.pending }; report(failure); throw failure; });
    ctx.inflight = operation;
    operation.then(() => { if (ctx.inflight === operation) ctx.inflight = null; }, () => { if (ctx.inflight === operation) ctx.inflight = null; });
    chain = operation.catch(() => {});
    return operation;
  }
  async function mutate(patch) {
    const ctx = current; await flush();
    const record = await api(endpoint(ctx), 'PATCH', patch);
    if (stopped) return;
    ctx.draft = { ...record, ...ctx.pending }; updateRow(record); publish();
    if (ctx === current) { nameInput.value = ctx.draft.name; syncActions(); status.textContent = Object.keys(ctx.pending).length ? 'Unsaved changes' : 'Saved'; }
  }
  function syncActions() {
    const readonly = !current || current.preset;
    for (const control of [saveButton, renameButton, duplicateButton, archiveButton, nameInput, kindInput, seasonInput]) control.disabled = busy || readonly;
    newButton.disabled = busy || !current;
    archiveButton.textContent = current?.draft.archived ? 'Unarchive' : 'Archive';
  }
  function drawGrid() {
    if (stopped) return;
    gridAbort?.abort(); gridAbort = new AbortController();
    grid.replaceChildren();
    for (const row of [...presets, ...species].filter(row => (!row.archived || archived.checked) && row.name.toLowerCase().includes(search.value.toLowerCase()))) {
      const tile = button('', 'select-plant', () => select(row.id).catch(report), gridAbort.signal); tile.dataset.plant = row.id;
      tile.setAttribute('aria-pressed', String(current?.draft.id === row.id));
      const image = node('img'); image.alt = ''; image.width = 112; image.height = 96;
      const key = JSON.stringify([row.id, row.revision || 0]);
      if (pictures.get(key)) image.src = pictures.get(key);
      tile.append(image, node('span', row.name), node('small', row.archived ? 'Archived' : row.preset ? 'Kit preset' : 'Household species')); grid.append(tile);
      if (!pictures.has(key) && generate) {
        const plant = generate(row.base, 1, row.preset ? undefined : row.options);
        costs.set(costKey(row.base, row.options), costOf(plant));
        // Use the same texture/tint treatment as the yard and selected preview.
        previewMaterials(plant, !row.preset);
        pictures.set(key, thumbs.render(plant, { release }));
        if (pictures.get(key)) image.src = pictures.get(key);
      }
    }
    if (!grid.children.length) grid.append(node('p', 'No matching plants.', 'place-muted'));
  }
  function previewMaterials(plant, custom) {
    plant.traverse(o => {
      if (!o.isMesh) return;
      const originals = [].concat(o.material);
      const materials = originals.map(m => new THREE.MeshStandardMaterial({ color: custom ? m.color : m.map ? '#ffffff' : m.color,
        map: m.map, normalMap: m.normalMap, alphaMap: m.alphaMap, alphaTest: m.alphaTest > 0 ? Math.max(.5, m.alphaTest) : 0,
        side: m.side, roughness: .9, flatShading: custom ? m.flatShading : false }));
      o.material = Array.isArray(o.material) ? materials : materials[0]; originals.forEach(m => m.dispose());
    });
  }
  function redraw() {
    frame = null;
    if (stopped || !current || !generate) return;
    const draft = current.draft, next = generate(draft.base, seed, current.preset ? undefined : cleanOptions(draft.options));
    try {
      const key = costKey(draft.base, draft.options);
      if (seed === 1) costs.set(key, costOf(next));
      else if (!costs.has(key)) {
        const reference = generate(draft.base, 1, current.preset ? undefined : cleanOptions(draft.options));
        try { costs.set(key, costOf(reference)); } finally { release(reference); }
      }
      const measured = costs.get(key), bounds = new THREE.Box3().setFromObject(next), size = bounds.getSize(new THREE.Vector3());
      next.scale.setScalar(height * .3048 / Math.max(.01, size.y)); next.position.y = -bounds.min.y * next.scale.y;
      previewMaterials(next, !current.preset);
      preview.setModel(next, { refit: refitPreview }); refitPreview = false; release(tree); tree = next;
      heightLabel.textContent = `${height.toFixed(1)} ft · ${(height * .3048).toFixed(2)} m`;
      const ratio = measured.triangles / oakTriangles;
      Object.assign(cost.dataset, { triangles: String(measured.triangles), leafCards: String(measured.leafCards), oakRatio: String(ratio), heaviest: String(heaviest) });
      cost.textContent = `${measured.triangles.toLocaleString()} triangles · ${measured.leafCards.toLocaleString()} leaf cards · ${ratio.toFixed(2)}× Oak Medium (seed 1)`;
      warning.hidden = measured.triangles <= COST_WARN_RATIO * heaviest;
    } catch (failure) { if (tree !== next) release(next); throw failure; }
  }
  function schedule() {
    if (frame === null && active && !stopped) frame = requestAnimationFrame(() => { try { redraw(); } catch (failure) { report(failure); } });
  }
  function drawControls() {
    controlsAbort?.abort(); controlsAbort = new AbortController(); controls.replaceChildren();
    const ctx = current, base = presetOptions[ctx.draft.base];
    for (const group of PLANT_GROUPS) {
      const section = node('details', null, 'library-part'); section.open = group === 'Shape'; section.dataset.plantGroup = group;
      section.append(node('summary', group)); controls.append(section);
      const levels = new Map();
      for (const field of PLANT_FIELDS.filter(f => f.group === group).sort((a, b) => (a.level ?? -1) - (b.level ?? -1))) {
        let host = section;
        if (field.level !== undefined) {
          if (!levels.has(field.level)) { const row = node('section', null, 'library-part'); row.dataset.plantLevel = String(field.level); row.append(node('h4', `Level ${field.level}`)); levels.set(field.level, row); section.append(row); }
          host = levels.get(field.level);
        }
        const colorDefault = field.path === 'bark.tint' && ctx.draft.options.bark?.textured === false ? base.bark.tint : 0xffffff;
        const value = at(ctx.draft.options, field.path) ?? (field.color && !ctx.preset ? colorDefault : at(base, field.path));
        const input = field.enum ? choice(field.enum, field.enum_labels) : node('input');
        input.dataset.plantField = field.path; input.disabled = !!ctx.preset;
        if (field.bool) { input.type = 'checkbox'; input.checked = !!value; }
        else if (field.color) { input.type = 'color'; input.value = '#' + Number(value ?? 0xffffff).toString(16).padStart(6, '0'); }
        else { if (!field.enum) { input.type = 'range'; input.min = String(field.min); input.max = String(field.max); input.step = String(field.step); } input.value = String(value ?? field.min ?? field.enum?.[0]); }
        const row = node('div', null, 'library-param'), output = !field.enum && !field.bool && !field.color ? node('output', String(value ?? '')) : null;
        label(row, field.label, input); if (output) row.append(output); host.append(row);
        input.addEventListener(field.bool || field.enum || field.color ? 'change' : 'input', () => {
          if (ctx !== current || ctx.preset || stopped) return;
          try {
            let next = field.bool ? input.checked : field.color ? parseInt(input.value.slice(1), 16) : field.enum ? input.value : Number(input.value);
            const patch = {}; put(patch, field.path, next); next = at(cleanOptions(patch), field.path);
            put(ctx.draft.options, field.path, next);
            if (field.path === 'bark.textured' && !next && ctx.draft.options.bark.tint === undefined) {
              ctx.draft.options.bark.tint = base.bark.tint;
              const tintInput = controls.querySelector('[data-plant-field="bark.tint"]'); if (tintInput) tintInput.value = '#' + base.bark.tint.toString(16).padStart(6, '0');
            }
            ctx.pending.options = copy(ctx.draft.options); if (output) output.textContent = String(next);
            if (!field.bool) input.value = field.color ? '#' + next.toString(16).padStart(6, '0') : String(next);
            error.textContent = ''; status.textContent = 'Unsaved changes'; schedule();
          } catch (failure) { report(failure); }
        }, { signal: controlsAbort.signal });
      }
    }
  }
  async function select(id) {
    const selected = ++turn; await flush();
    if (stopped || selected !== turn) return;
    const row = species.find(r => r.id === id) || presets.find(r => r.id === id);
    if (!row) throw new Error('That plant species is missing.');
    current = { draft: copy(row), preset: !!row.preset, pending: {} }; newForm.hidden = true;
    refitPreview = true;
    seed = 1; seedInput.value = '1'; height = row.kind === 'shrub' ? 4 : 25; heightInput.value = String(height);
    nameInput.value = row.name; kindInput.value = row.kind; seasonInput.value = row.season;
    drawControls(); syncActions(); drawGrid();
    if (frame !== null) cancelAnimationFrame(frame); redraw();
    status.textContent = row.preset ? 'Kit preset. Create a species to edit it.' : 'Saved';
  }
  const ready = (async () => {
    // Loading the generator only on this tab keeps Materials/Models startup unchanged.
    const [yard, ez, catalogue] = await Promise.all([import('../twin_yard.js'), import('@dgreenheck/ez-tree'), api('editor/plants')]);
    if (stopped) return;
    generate = generateOverride || yard.presetTree; presetOptions = ez.TreePreset; species = catalogue.species;
    presets = [...new Set([...(kit.shrubs || []), ...(kit.backdrop_trees || []), ...(kit.specimen_trees || [])])].map(base => ({
      id: base, name: base, base, preset: true, kind: kit.shrubs?.includes(base) ? 'shrub' : 'tree',
      season: plantSeason(base), options: {},
    }));
    for (const base of new Set(['Oak Medium', ...presets.map(row => row.base)])) {
      const plant = generate(base, 1); const cost = costOf(plant); costs.set(costKey(base, {}), cost);
      // The budget measurement also supplies the kit tile's thumbnail.
      if (presets.some(row => row.base === base)) {
        previewMaterials(plant, false); pictures.set(JSON.stringify([base, 0]), thumbs.render(plant, { release }));
      } else release(plant);
      if (base === 'Oak Medium') oakTriangles = Math.max(1, cost.triangles);
      heaviest = Math.max(heaviest, cost.triangles);
    }
    if (initialPlantId && species.find(row => row.id === initialPlantId)?.archived) archived.checked = true;
    await select(initialPlantId || species.find(row => !row.archived)?.id || presets[0]?.id);
  })().catch(failure => { report(failure); status.textContent = 'Plants could not open. Reload to try again.'; });
  syncActions();
  return { ready, select, flush, setActive(on) {
    active = !!on; preview.setActive(active);
    if (!active && frame !== null) { cancelAnimationFrame(frame); frame = null; }
    else if (active) schedule();
  }, stop() {
    if (stopped) return;
    stopped = true; abort.abort(); controlsAbort?.abort(); gridAbort?.abort(); cancelAnimationFrame(frame);
    preview.setModel(null); release(tree); tree = null; thumbs.dispose(); preview.dispose();
  } };
}
