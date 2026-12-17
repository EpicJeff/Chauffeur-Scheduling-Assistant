import { createPreview } from './preview.js';
import { node, button } from './properties.js';
import fields from '../plant_mix_fields.js';
import { setPlantSpecies } from '../plant_species.js';
import { rememberImport } from '../twin_library.js';
import { createThumbnails } from '../editor/library.js';

const copy = value => structuredClone(value);
const MAX_ROWS = 12;
const polygonFor = shape => shape === 'kidney'
  ? [[-6, 0], [-5, -1.5], [-2, -2], [0, -.7], [2, -2], [5, -1.5], [6, 0], [5, 2], [2, 3], [-2, 3], [-5, 2]]
  : [[-6, -2], [6, -2], [6, 2], [-6, 2]];
const areaOf = polygon => Math.abs(polygon.reduce((sum, p, i) => {
  const q = polygon[(i + 1) % polygon.length]; return sum + p[0] * q[1] - q[0] * p[1];
}, 0)) / 2;
const materialsOf = sample => new Set(sample?.group.userData.materials?.values() || []);

// Use the yard entry point: it owns the real scatter, variant cache, imported
// models, scene assembly and resource lifetimes. No parallel preview renderer.
export async function buildMixSample(mix, { shape = 'rectangle', seed = 1, kit = {}, previous = null } = {}) {
  const [{ buildYard }, { setPlantMixes }, { bedPlantRecords }, { disposeObject, loadModel }] = await Promise.all([
    import('../twin_yard.js'), import('../plant_mixes.js'), import('../bed_plants.js'), import('../twin_library.js'),
  ]);
  setPlantMixes([mix]);
  const bed = { id: 'library-sample', polygon: polygonFor(shape), plants: { mix: mix.id, seed } };
  const plan = { buildings: [], site: { beds: [bed] } }, start = performance.now();
  // A viewer can draw a model after its readiness budget. The Library must
  // measure the completed model, rather than reporting zero imported triangles.
  const assets = [...new Set(bedPlantRecords(plan, { [mix.id]: mix })[0]?.plants.map(p => p.look.asset).filter(Boolean))];
  for (const asset of assets) await new Promise((resolve, reject) => {
    let settled = false;
    const timer = setTimeout(() => { settled = true; reject(new Error('The plant model took too long to load. Try the preview again.')); }, 30000);
    const done = model => {
      // These are loader-owned copies; shared cache originals stay alive.
      if (model) disposeObject(model);
      if (settled) return;
      settled = true; clearTimeout(timer);
      if (model) resolve(); else reject(new Error('The plant model could not load. Choose another plant or try again.'));
    };
    loadModel(asset, kit, done, { tier: 'high', onFailure: () => done(null) })
      .then(model => { if (model) done(model); }).catch(failure => { if (!settled) { settled = true; clearTimeout(timer); reject(failure); } });
  });
  const { group } = await buildYard(plan, kit, 'high', {
    viewing: true, materials: previous ? new Map(previous.group.userData.materials) : null,
  });
  group.userData.adoptParts();
  let triangles = 0;
  for (const bedGroup of group.children.filter(o => o.userData.bedPlantsFor)) {
    const high = bedGroup.isLOD ? bedGroup.levels[0].object : bedGroup;
    high.traverse(o => { if (o.isMesh) triangles += (o.geometry.index?.count || o.geometry.attributes.position?.count || 0) / 3; });
  }
  group.scale.setScalar(.3048);
  let disposed = false;
  const record = bedPlantRecords(plan, { [mix.id]: mix })[0];
  return { group, triangles, plants: record?.plants.length || 0, truncated: Boolean(record?.truncated),
    area: areaOf(bed.polygon), buildMs: performance.now() - start,
    dispose(keep = new Set()) {
      if (disposed) return;
      disposed = true;
      const owned = materialsOf({ group });
      group.userData.releasePlants(keep);
      // releasePlants owns the material/maps (EZ-Tree maps are module-owned).
      disposeObject(group, { keepMaterials: new Set([...owned, ...keep]) });
    },
  };
}

export function mountPlantMixes(panel, { api, initialMixId = null, kit = window.twinKit || {},
  createPreview: previewFactory = createPreview, buildSample = buildMixSample } = {}) {
  const abort = new AbortController(), { signal } = abort;
  let stopped = false, active = true, busy = false, current = null, mixes = [], plants = [], models = [], presets = [];
  let selectTurn = 0, controlsAbort, gridAbort, saveTimer, previewTimer, version = 0;
  let catalogueTurn = 0, allPlants = [], allModels = [];
  let sample = null, building = false, requested = false, seed = 1, shape = 'rectangle', refit = true;
  const pictures = new Map(), pictureKey = row => JSON.stringify([row.id, row.fill, row.inset_ft, row.rows]);
  const plantThumbs = createThumbnails(kit);
  panel.replaceChildren();
  const status = node('output', 'Opening Mixes…', 'place-muted'); status.setAttribute('role', 'status');
  const error = node('output', null, 'library-anchor-warning'); error.dataset.mixError = ''; error.setAttribute('role', 'alert');
  const layout = node('div', null, 'library-layout'), left = node('section', null, 'library-browser'),
    centre = node('section', null, 'library-preview'), right = node('aside', null, 'library-properties');
  left.setAttribute('aria-label', 'Planting mix catalogue'); centre.setAttribute('aria-label', 'Live sample bed preview'); right.setAttribute('aria-label', 'Planting mix settings');
  layout.append(left, centre, right);
  panel.append(node('p', 'Save a mix to update every bed that uses it.', 'place-muted'), status, error, layout);
  const report = failure => { if (!stopped) error.textContent = failure.message || String(failure); };
  const run = task => async () => {
    if (stopped || busy) return;
    busy = true; syncActions(); error.textContent = '';
    try { await task(); } catch (failure) { report(failure); }
    finally { busy = false; if (!stopped) syncActions(); }
  };
  const label = (host, text, input) => { const wrapper = node('label', text); input.setAttribute('aria-label', text); if (input.type === 'checkbox') wrapper.prepend(input); else wrapper.append(input); host.append(wrapper); };
  const choice = values => { const select = node('select'); for (const value of values) { const option = node('option', value); option.value = value; select.append(option); } return select; };
  const validName = value => { const name = value.trim(); if (!name || name.length > 60) throw new Error('Give the mix a name from 1 to 60 characters.'); return name; };
  const newButton = button('New mix', 'new-mix', () => { if (!busy) { newForm.hidden = false; newName.value = ''; newName.focus(); } }, signal);
  const search = node('input'); search.type = 'search'; search.placeholder = 'Search mixes'; search.setAttribute('aria-label', 'Search mixes');
  const archivedLabel = node('label', 'Show archived'), archived = node('input'); archived.type = 'checkbox'; archived.dataset.showArchived = ''; archivedLabel.prepend(archived);
  const grid = node('div', null, 'library-grid'); grid.dataset.mixGrid = '';
  const newForm = node('section', null, 'library-part'); newForm.hidden = true;
  const newName = node('input'); newName.type = 'text'; newName.maxLength = 60; newName.dataset.newMixName = '';
  label(newForm, 'Mix name', newName);
  newForm.append(button('Create mix', 'create-mix', run(async () => {
    await flush(); const record = await api('editor/plant-mixes', 'POST', { name: validName(newName.value) });
    if (stopped) return;
    updateRow(record); publish(); await select(record.id);
  }), signal), button('Cancel', 'cancel-mix', () => { newForm.hidden = true; }, signal));
  left.append(newButton, search, archivedLabel, grid, newForm);
  archived.addEventListener('change', () => { drawGrid(); pump().catch(report); }, { signal }); search.addEventListener('input', drawGrid, { signal });

  const canvas = node('canvas'); canvas.setAttribute('aria-label', 'Orbit sample bed with 6 ft scale figure');
  const preview = previewFactory(canvas), previewActions = node('div', null, 'editor-actions');
  const shapeInput = choice(['rectangle', 'kidney']); shapeInput.dataset.mixShape = ''; shapeInput.value = shape;
  shapeInput.children[0].textContent = '12 × 4 ft rectangle'; shapeInput.children[1].textContent = 'Kidney-shaped bed';
  const seedInput = node('input'); seedInput.type = 'number'; seedInput.min = '0'; seedInput.max = '2147483647'; seedInput.step = '1'; seedInput.value = '1'; seedInput.dataset.mixSeed = '';
  label(previewActions, 'Sample bed', shapeInput); label(previewActions, 'Preview seed', seedInput);
  previewActions.append(button('Shuffle', 'shuffle-mix', () => { seed = Math.floor(Math.random() * 2147483648); seedInput.value = String(seed); schedulePreview(); }, signal));
  shapeInput.addEventListener('change', () => { shape = shapeInput.value; refit = true; schedulePreview(); }, { signal });
  seedInput.addEventListener('input', () => {
    const n = Number(seedInput.value); if (Number.isFinite(n)) { seed = Math.min(2147483647, Math.max(0, Math.round(n))); schedulePreview(); }
  }, { signal });
  const cost = node('output'); cost.dataset.mixCost = ''; cost.setAttribute('aria-live', 'polite');
  const warning = node('p', 'A 150 sq ft bed with this mix would pass 150,000 triangles on High. It may take longer to draw.', 'library-anchor-warning'); warning.dataset.mixWarning = ''; warning.hidden = true;
  const truncated = node('p', 'The sample reached the scatter limit of 4,000 candidates.', 'library-anchor-warning'); truncated.dataset.mixTruncated = ''; truncated.hidden = true;
  centre.append(canvas, cost, warning, truncated, node('p', '6 ft scale figure · Drag to orbit · Scroll or pinch to zoom', 'place-muted'), previewActions);

  const actions = node('div', null, 'editor-actions'), identity = node('div'), mixControls = node('div'), rowsHost = node('div');
  const saveButton = button('Save', 'save-mix', run(() => flush()), signal);
  const nameInput = node('input'); nameInput.type = 'text'; nameInput.maxLength = 60; nameInput.dataset.mixName = '';
  const renameButton = button('Rename', 'rename-mix', run(async () => { await mutate({ name: validName(nameInput.value) }); }), signal);
  const duplicateButton = button('Duplicate', 'duplicate-mix', run(async () => {
    await flush(); const record = await api(endpoint(current) + '/duplicate', 'POST');
    if (stopped) return;
    updateRow(record); publish(); await select(record.id);
  }), signal);
  const archiveButton = button('Archive', 'archive-mix', run(async () => {
    const value = !current.draft.archived; await mutate({ archived: value }); if (value) archived.checked = true; drawGrid();
  }), signal);
  actions.append(saveButton, duplicateButton, archiveButton); label(identity, 'Name', nameInput); identity.append(renameButton);
  const rowLimit = node('p', null, 'place-muted'); rowLimit.dataset.mixRowLimit = '';
  const addButton = button('Add row', 'add-mix-row', () => {
    if (!current || busy || current.draft.rows.length >= MAX_ROWS || !presets.length && !plants.length && !models.length) return;
    const bytes = new Uint8Array(4); crypto.getRandomValues(bytes);
    const id = 'r-' + Array.from(bytes, n => n.toString(16).padStart(2, '0')).join('');
    const plant = presets.length ? { preset: presets[0] } : plants.length ? { species: plants[0].id } : { asset: models[0].id };
    current.draft.rows.push({ id, plant, ...Object.fromEntries(fields.row_fields.map(f => [f.path, copy(f.default)])) });
    edit('rows'); drawControls();
  }, signal);
  right.append(actions, identity, mixControls, node('h2', 'Rows'), rowLimit, addButton, rowsHost);
  const endpoint = ctx => 'editor/plant-mixes/' + encodeURIComponent(ctx.draft.id);
  function publish() { if (!stopped) document.dispatchEvent(new CustomEvent('chf-plant-mixes')); }
  function updateRow(record) { const i = mixes.findIndex(r => r.id === record.id); if (i < 0) mixes.push(record); else mixes[i] = record; drawGrid(); }
  function syncActions() {
    for (const control of [saveButton, renameButton, duplicateButton, archiveButton, nameInput]) control.disabled = busy || !current;
    newButton.disabled = busy; archiveButton.textContent = current?.draft.archived ? 'Unarchive' : 'Archive';
    addButton.disabled = busy || !current || current.draft.rows.length >= MAX_ROWS || !presets.length && !plants.length && !models.length;
    rowLimit.textContent = `${current?.draft.rows.length || 0} of ${MAX_ROWS} rows`;
  }
  function edit(key) {
    current.pending[key] = copy(current.draft[key]); error.textContent = ''; status.textContent = 'Unsaved changes';
    clearTimeout(saveTimer); saveTimer = setTimeout(() => flush().catch(report), 300);
    schedulePreview(); syncActions();
  }
  async function flush() {
    clearTimeout(saveTimer);
    const ctx = current; if (!ctx) return;
    if (ctx.inflight) { await ctx.inflight; return flush(); }
    if (!Object.keys(ctx.pending).length) return;
    const patch = copy(ctx.pending); ctx.pending = {};
    ctx.inflight = (async () => {
      try {
        const record = await api(endpoint(ctx), 'PATCH', patch);
        ctx.draft = { ...record, ...ctx.pending };
        if (!stopped) {
          updateRow(record); publish(); error.textContent = '';
          if (ctx === current) status.textContent = Object.keys(ctx.pending).length ? 'Unsaved changes' : 'Saved';
        }
      } catch (failure) { ctx.pending = { ...patch, ...ctx.pending }; report(failure); throw failure; }
      finally { ctx.inflight = null; }
    })();
    await ctx.inflight;
    if (ctx === current && Object.keys(ctx.pending).length) return flush();
  }
  async function mutate(patch) {
    const ctx = current; await flush();
    const record = await api(endpoint(ctx), 'PATCH', patch);
    if (stopped) return;
    ctx.draft = { ...record, ...ctx.pending }; updateRow(record); publish();
    if (ctx === current) { nameInput.value = ctx.draft.name; syncActions(); status.textContent = Object.keys(ctx.pending).length ? 'Unsaved changes' : 'Saved'; }
  }
  function drawGrid() {
    if (stopped) return;
    gridAbort?.abort(); gridAbort = new AbortController(); grid.replaceChildren();
    for (const row of mixes.filter(r => (!r.archived || archived.checked) && r.name.toLowerCase().includes(search.value.toLowerCase()))) {
      const tile = button('', 'select-mix', () => select(row.id).catch(report), gridAbort.signal); tile.dataset.mix = row.id;
      tile.setAttribute('aria-pressed', String(current?.draft.id === row.id));
      const image = node('img'); image.alt = ''; image.width = 112; image.height = 96;
      const picture = pictures.get(pictureKey(row)); if (picture) image.src = picture;
      tile.append(image, node('span', row.name), node('small', row.archived ? 'Archived' : 'Planting mix')); grid.append(tile);
    }
    if (!grid.children.length) grid.append(node('p', 'No matching mixes.', 'place-muted'));
  }
  function drawField(host, field, target, key, signal, rowId = '') {
    const wrapper = node('div', null, 'library-param'); host.append(wrapper);
    wrapper.dataset.mixPair = String(!!field.pair);
    const inputs = [];
    for (let i = 0; i < (field.pair ? 2 : 1); i++) {
      const input = field.enum ? choice(field.enum) : node('input'); input.dataset.mixField = field.path;
      const value = (field.pair ? target[field.path]?.[i] : target[field.path]) ?? (field.pair ? field.default[i] : field.default);
      if (field.bool) { input.type = 'checkbox'; input.checked = !!value; }
      else { if (!field.enum) { input.type = 'number'; input.min = String(field.min); input.max = String(field.max); input.step = String(field.step); } input.value = String(value); }
      label(wrapper, field.label + (field.pair ? i ? ' maximum' : ' minimum' : ''), input); inputs.push(input);
      input.addEventListener(field.bool || field.enum ? 'change' : 'input', () => {
        if (stopped || busy || !current) return;
        const edited = rowId ? current.draft.rows.find(r => r.id === rowId) : current.draft;
        if (!edited) return;
        let next = field.bool ? input.checked : field.enum ? input.value : Number(input.value);
        if (!field.bool && !field.enum) { if (!Number.isFinite(next)) return; next = Math.min(field.max, Math.max(field.min, next)); if (field.int) next = Math.round(next); }
        if (field.pair) { const pair = edited[field.path] ||= copy(field.default); pair[i] = next; if (pair[0] > pair[1]) pair[1 - i] = next; inputs.forEach((el, j) => { el.value = String(pair[j]); }); }
        else edited[field.path] = next;
        if (!field.bool && !field.enum) input.value = String(next);
        edit(key);
      }, { signal });
    }
  }
  function drawControls() {
    controlsAbort?.abort(); controlsAbort = new AbortController(); const { signal } = controlsAbort;
    mixControls.replaceChildren(); rowsHost.replaceChildren();
    for (const f of fields.mix_fields) drawField(mixControls, f, current.draft, f.path, signal);
    current.draft.rows.forEach((row, index) => {
      const section = node('details', null, 'library-part'); section.open = true; section.dataset.mixRow = row.id;
      section.append(node('summary', `Row ${index + 1}`)); rowsHost.append(section);
      const picker = node('select'); picker.dataset.mixPlant = '';
      for (const [heading, entries] of [
        ['Kit presets', presets.map(preset => ({ name: preset, ref: { preset } }))],
        ['Library species', plants.map(p => ({ name: p.name, ref: { species: p.id } }))],
        ['Imported plant models', models.map(p => ({ name: p.name, ref: { asset: p.id } }))],
      ]) {
        const group = node('optgroup'); group.label = heading;
        for (const entry of entries) { const option = node('option', entry.name); option.value = JSON.stringify(entry.ref); group.append(option); }
        picker.append(group);
      }
      const selected = JSON.stringify(row.plant);
      if (!Array.from(picker.querySelectorAll('option')).some(o => o.value === selected)) {
        const known = row.plant.species ? allPlants.find(p => p.id === row.plant.species) : allModels.find(p => p.id === row.plant.asset);
        const missing = node('option', known?.archived ? `${known.name} (archived)` : 'Unavailable plant (choose a replacement)'); missing.value = selected; picker.append(missing);
      }
      picker.value = selected; label(section, 'Plant', picker);
      picker.addEventListener('change', () => {
        if (busy) return;
        current.draft.rows.find(r => r.id === row.id).plant = JSON.parse(picker.value);
        for (const tile of section.querySelectorAll('[data-mix-plant-ref]')) tile.setAttribute('aria-pressed', String(tile.dataset.mixPlantRef === picker.value));
        edit('rows');
      }, { signal });
      // The same tiles and thumbnail builder as the editor Library, revealed
      // on demand so twelve rows do not eagerly generate twelve catalogues.
      const browse = node('details', null, 'library-part'); browse.dataset.mixPlantBrowser = '';
      browse.append(node('summary', 'Browse plants')); section.append(browse);
      let populated = false;
      browse.addEventListener('toggle', () => {
        if (!browse.open || populated) return;
        populated = true;
        for (const [heading, entries] of [
          ['Kit presets', presets.map(id => ({ id, name: id, ref: { preset: id } }))],
          ['Library species', plants.map(p => ({ ...p, species: true, ref: { species: p.id } }))],
          ['Imported plant models', models.map(p => ({ ...p, kind: 'furniture', ref: { asset: p.id } }))],
        ]) {
          const group = node('section'); group.append(node('h3', heading));
          const tiles = node('div', null, 'library-grid'); group.append(tiles); browse.append(group);
          for (const entry of entries) {
            const ref = JSON.stringify(entry.ref), tile = button('', 'pick-mix-plant', () => {
              if (busy) return;
              current.draft.rows.find(r => r.id === row.id).plant = copy(entry.ref); picker.value = ref;
              for (const other of browse.querySelectorAll('[data-action="pick-mix-plant"]')) other.setAttribute('aria-pressed', String(other === tile));
              edit('rows');
            }, signal);
            tile.dataset.mixPlantRef = ref;
            tile.setAttribute('aria-pressed', String(ref === picker.value));
            const image = node('img'); image.alt = ''; image.width = 112; image.height = 96;
            tile.append(image, node('span', entry.name)); tiles.append(tile);
            plantThumbs.picture(entry, false).then(url => { if (!signal.aborted && url) image.src = url; }).catch(failure => { if (!signal.aborted) report(failure); });
          }
          if (!entries.length) tiles.append(node('p', 'No plants in this group.', 'place-muted'));
        }
      }, { signal });
      const rowActions = node('div', null, 'editor-actions');
      rowActions.append(button('Remove row', 'remove-mix-row', () => { if (busy) return; current.draft.rows.splice(index, 1); edit('rows'); drawControls(); }, signal));
      for (const [text, offset] of [['Move up', -1], ['Move down', 1]]) {
        const move = button(text, 'move-mix-row', () => {
          if (busy) return; const rows = current.draft.rows, next = index + offset;
          [rows[index], rows[next]] = [rows[next], rows[index]]; edit('rows'); drawControls();
        }, signal); move.disabled = index + offset < 0 || index + offset >= current.draft.rows.length; rowActions.append(move);
      }
      section.append(rowActions);
      for (const f of fields.row_fields) drawField(section, f, row, 'rows', signal, row.id);
    });
    syncActions();
  }
  function schedulePreview() {
    ++version; requested = true; clearTimeout(previewTimer);
    if (active && !stopped) previewTimer = setTimeout(() => pump().catch(report), 100);
  }
  async function pump() {
    if (building || stopped || !active || !current) return;
    building = true;
    try {
      while (!stopped && active) {
        const selected = requested;
        const row = selected ? current.draft : mixes.find(r => r.id !== current?.draft.id && !pictures.has(pictureKey(r)) && (!r.archived || archived.checked));
        if (!row) break;
        requested = false;
        const turn = version, key = pictureKey(row), snapshot = copy(row);
        let next;
        try { next = await buildSample(snapshot, { shape: selected ? shape : 'rectangle', seed: selected ? seed : 1, kit, previous: selected ? sample : null }); }
        catch (failure) {
          if (stopped || !active || turn !== version) continue;
          if (selected) throw failure;
          pictures.set(key, null); continue;
        }
        if (stopped || !active || turn !== version) { next.dispose(materialsOf(sample)); continue; }
        if (selected) {
          const old = sample; sample = next; preview.setModel(next.group, { refit }); refit = false;
          old?.dispose(materialsOf(next));
          const plants = next.plants / next.area * 100, triangles = next.triangles / next.area * 100;
          Object.assign(cost.dataset, { plants: String(plants), triangles: String(triangles), buildMs: String(next.buildMs), buildMsPer100: String(next.buildMs / next.area * 100) });
          cost.textContent = `${Math.round(plants).toLocaleString()} plants · ${Math.round(triangles).toLocaleString()} triangles · ${(next.buildMs / next.area * 100).toFixed(1)} ms per 100 sq ft on High`;
          warning.hidden = triangles * 1.5 <= 150000;
          truncated.hidden = !next.truncated;
        } else preview.setModel(next.group);
        // Capture on the existing preview context; thumbnails and edits share
        // this same serialized build queue and never allocate another renderer.
        try {
          if (!selected || shape === 'rectangle' && seed === 1) pictures.set(key, preview.captureThumbnail());
        } finally {
          if (!selected) { preview.setModel(sample?.group || null); next.dispose(materialsOf(sample)); }
        }
        drawGrid();
      }
    } finally {
      building = false;
      if (stopped || !active) { if (!stopped) preview.setModel(null, { preserveView: true }); sample?.dispose(); sample = null; }
    }
  }
  async function select(id) {
    const turn = ++selectTurn; await flush();
    if (stopped || turn !== selectTurn) return;
    const row = mixes.find(r => r.id === id); if (!row) throw new Error('That planting mix is missing.');
    current = { draft: copy(row), pending: {}, inflight: null }; newForm.hidden = true;
    nameInput.value = row.name; seed = 1; seedInput.value = '1'; refit = true;
    status.textContent = 'Saved'; error.textContent = ''; drawControls(); drawGrid();
    ++version; requested = true; await pump();
  }
  async function refreshCatalogues() {
    const turn = ++catalogueTurn;
    const [species, imports] = await Promise.all([api('editor/plants'), api('models')]);
    if (stopped || turn !== catalogueTurn) return false;
    allPlants = species.species; plants = allPlants.filter(p => !p.archived);
    setPlantSpecies(Object.fromEntries(allPlants.map(p => [p.id, p])));
    allModels = imports.models.filter(m => m.id.startsWith('import-') && m.kind === 'plant');
    allModels.forEach(rememberImport); models = allModels.filter(m => !m.archived);
    pictures.clear();
    if (current) drawControls();
    return true;
  }
  document.addEventListener('chf-plant-species', () => {
    refreshCatalogues().then(applied => { if (applied && !stopped) schedulePreview(); }).catch(report);
  }, { signal });
  const ready = (async () => {
    const [catalogue] = await Promise.all([api('editor/plant-mixes'), refreshCatalogues()]);
    if (stopped) return;
    mixes = catalogue.mixes;
    presets = [...new Set([...(kit.shrubs || []), ...(kit.backdrop_trees || []), ...(kit.specimen_trees || [])])];
    if (initialMixId && mixes.find(r => r.id === initialMixId)?.archived) archived.checked = true;
    const id = initialMixId || mixes.find(r => !r.archived)?.id;
    drawGrid(); if (id) await select(id); else status.textContent = 'Create a mix to begin.';
  })().catch(failure => { report(failure); if (!stopped) status.textContent = 'Mixes could not open. Reload to try again.'; });
  syncActions();
  return { ready, select, flush, setActive(on) {
    if (active === !!on) return;
    active = !!on; preview.setActive(active);
    if (active) {
      const refresh = refreshCatalogues(), turn = catalogueTurn;
      const restore = () => { if (active && !stopped && turn === catalogueTurn) { ++version; requested = true; return pump(); } };
      refresh.then(applied => applied && restore(), failure => {
        if (active && !stopped && turn === catalogueTurn) { report(failure); return restore(); }
      }).catch(report);
    }
    else { ++version; requested = true; clearTimeout(previewTimer); preview.setModel(null, { preserveView: true }); if (!building) { sample?.dispose(); sample = null; } }
  }, stop() {
    if (stopped) return;
    stopped = true; ++version; abort.abort(); controlsAbort?.abort(); gridAbort?.abort(); clearTimeout(saveTimer); clearTimeout(previewTimer);
    preview.setModel(null); if (!building) { sample?.dispose(); sample = null; } plantThumbs.dispose(); preview.dispose();
  } };
}
