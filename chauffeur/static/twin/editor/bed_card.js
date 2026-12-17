import { plantMixMap } from '../plant_mixes.js';
import { plantSpeciesMap } from '../plant_species.js';
import { bedPlantRecords, findBedPlant, removeBedPlantOp, moveBedPlantOp, bedPlantFootprintRadius, bedPlantRefId } from '../bed_plants.js';
import { editableBedPlants, editableBedPlant } from './bed_plant_entries.js';
import { base, cachedModelRecord } from '../twin_library.js';
import { feetInches } from './selection_fields.js';

export const libraryMixHref = id => base() + 'house/library?mix=' + encodeURIComponent(id);

const bedPlantNotes = new Map();
export function rememberBedPlantNote(bedId, text) {
  if (!bedId) return;
  if (text) bedPlantNotes.set(bedId, text);
  else bedPlantNotes.delete(bedId);
}
export const bedPlantNote = bedId => (bedId && bedPlantNotes.get(bedId)) || '';

export function bedPlantLookName(ref, species = plantSpeciesMap()) {
  if (!ref) return 'Plant';
  if (ref.species) return species[ref.species]?.name || ref.species;
  if (ref.asset) return cachedModelRecord?.(ref.asset)?.name || ref.asset;
  return ref.preset || 'Plant';
}

const randomPlantingId = () => 'planting-' + Array.from(crypto.getRandomValues(new Uint8Array(12)), n => n.toString(16).padStart(2, '0')).join('');

export function drawBedPlants(host, {getPlan, getRecord, getKit, canEdit, queue, op, report, onSaved, ownSlot,
  analyse = editableBedPlants, note = null}) {
  const bed = getRecord()?.piece;
  if (!bed) return;
  let alive = true;
  ownSlot?.({refresh() {}, dispose() { alive = false; }});
  const section = document.createElement('section'); section.setAttribute('aria-label', 'Plants'); section.dataset.bedPlants = '';
  const heading = document.createElement('h3'); heading.textContent = 'Plants'; section.append(heading); host.append(section);
  const mixes = plantMixMap(), current = mixes[bed.plants?.mix];
  const label = (text, input) => { const node = document.createElement('label'); node.textContent = text; input.setAttribute('aria-label', text); node.append(input); section.append(node); return input; };
  const picker = label('Mix', document.createElement('select')); picker.disabled = !canEdit();
  const choices = [['', 'None'], ...Object.values(mixes).filter(m => !m.archived || m.id === current?.id)
    .sort((a, b) => a.name.localeCompare(b.name)).map(m => [m.id, m.name + (m.archived ? ' (archived)' : '')])];
  if (bed.plants?.mix && !current) choices.push([bed.plants.mix, 'Unavailable mix']);
  for (const [id, name] of choices) { const option = document.createElement('option'); option.value = id; option.textContent = name; picker.append(option); }
  picker.value = bed.plants?.mix || '';
  const save = plants => queue(async () => {
    if (!canEdit()) return;
    const now = getRecord()?.piece; if (!now) return;
    rememberBedPlantNote(now.id, '');
    await op({op:'set_bed_plants', list:'beds', id:now.id, plants});
  }).catch(report).finally(onSaved);
  picker.addEventListener('change', () => save({mix:picker.value || null}));
  if (bed.plants?.mix) {
    const linkRow = document.createElement('p');
    linkRow.className = 'editor-bed-plant-link';
    const link = document.createElement('a');
    link.textContent = 'Edit mix';
    link.href = libraryMixHref(bed.plants.mix);
    linkRow.append(link);
    section.append(linkRow);
  }
  if (current) {
    const pct = Math.round((bed.plants?.fill ?? current.fill ?? 1) * 100);
    const fillRow = document.createElement('div');
    fillRow.className = 'editor-material-line editor-bed-fill-row';
    const fillLabel = document.createElement('label');
    fillLabel.textContent = bed.plants?.fill != null ? `Fill (%) · ${pct}% · this bed` : `Fill (%) · ${pct}% from mix`;
    const fill = document.createElement('input');
    fill.setAttribute('aria-label', 'Fill (%)');
    fill.type = 'number'; fill.min = '10'; fill.max = '100'; fill.step = '5';
    fill.value = String(pct); fill.disabled = !canEdit();
    fill.addEventListener('change', () => {
      const value = Number(fill.value);
      if (!fill.value.trim() || !Number.isFinite(value) || value < 10 || value > 100) { report(new Error('Choose fill from 10 to 100 percent.')); return; }
      save({fill:value / 100});
    });
    fillLabel.append(fill);
    fillRow.append(fillLabel);
    if (bed.plants?.fill != null) {
      const reset = document.createElement('button'); reset.type = 'button'; reset.textContent = 'Use mix fill'; reset.disabled = !canEdit();
      reset.addEventListener('click', () => save({fill:null}));
      fillRow.append(reset);
    }
    section.append(fillRow);
  }
  const seed = label('Seed', document.createElement('input')); seed.type = 'number'; seed.step = '1'; seed.min = '0'; seed.max = '2147483647'; seed.value = String(bed.plants?.seed ?? 1); seed.disabled = !canEdit() || !bed.plants?.mix;
  seed.addEventListener('change', () => {
    const value = Number(seed.value);
    if (!seed.value.trim() || !Number.isInteger(value) || value < 0 || value > 2147483647) { report(new Error('Use a whole number from 0 to 2147483647.')); return; }
    save({seed:value});
  });
  const actions = document.createElement('div');
  actions.className = 'editor-material-actions editor-card-row';
  const shuffle = document.createElement('button');
  shuffle.type = 'button'; shuffle.textContent = 'Shuffle'; shuffle.disabled = !canEdit() || !current;
  shuffle.addEventListener('click', () => queue(async () => {
    const now = getRecord()?.piece;
    if (canEdit() && now?.plants?.mix) await op({op:'shuffle_bed_plants', list:'beds', id:now.id, seed:((now.plants.seed ?? 1) + 1 + Math.floor(Math.random() * 2147483647)) % 2147483648});
  }).catch(report).finally(onSaved));
  actions.append(shuffle);
  const record = bedPlantRecords(getPlan(), mixes).find(r => r.bed.id === bed.id);
  const holeCount = bed.plants?.holes?.length || 0;
  const restorable = record ? record.restorableHoles : holeCount;
  if (bed.plants?.mix && restorable > 0) {
    const restore = document.createElement('button');
    restore.type = 'button';
    restore.dataset.bedPlantRestore = '';
    restore.textContent = `Restore ${restorable} removed`;
    restore.disabled = !canEdit();
    restore.addEventListener('click', () => save({holes: (record?.coveredHoles || []).map(h => [...h])}));
    actions.append(restore);
  }
  section.append(actions);
  const cost = document.createElement('p'); cost.dataset.bedPlantCost = ''; cost.setAttribute('aria-live', 'polite'); section.append(cost);
  const warning = document.createElement('p'); warning.className = 'editor-warning'; warning.hidden = true;
  warning.textContent = 'This bed passes 150,000 triangles on High. It may take longer to draw.'; section.append(warning);
  const count = record?.plants.length || 0;
  cost.textContent = `${count.toLocaleString()} plants · ${current ? 'Measuring High triangles…' : '0 triangles on High'}`;
  const reshapeNote = note || bedPlantNote(bed.id);
  if (reshapeNote) {
    const noteEl = document.createElement('p'); noteEl.className = 'editor-warning'; noteEl.dataset.bedPlantNote = '';
    noteEl.textContent = reshapeNote; section.append(noteEl);
  }
  if (record?.droppedPins > 0) {
    const droppedEl = document.createElement('p'); droppedEl.className = 'editor-warning'; droppedEl.dataset.bedPlantDroppedPins = '';
    droppedEl.textContent = `Dropped ${record.droppedPins} moved plant${record.droppedPins === 1 ? '' : 's'} whose row is no longer in the mix.`;
    section.append(droppedEl);
  }
  if (record?.truncated) {
    const noteEl = document.createElement('p'); noteEl.className = 'editor-warning'; noteEl.dataset.bedPlantTruncated = '';
    noteEl.textContent = 'The bed reached the scatter limit of 4,000 candidates.'; section.append(noteEl);
  }
  if (current) analyse(getPlan(), bed, mixes, getKit()).then(result => {
    if (!alive) return;
    cost.textContent = `${result.count.toLocaleString()} plants · ${Math.round(result.triangles).toLocaleString()} triangles on High`;
    warning.hidden = result.triangles <= 150000;
  }).catch(error => { if (!alive) return; cost.textContent = `${count.toLocaleString()} plants · High triangles unavailable`; report(error); });
  const convertRow = document.createElement('div');
  convertRow.className = 'editor-material-actions editor-card-row';
  const convert = document.createElement('button');
  convert.type = 'button'; convert.textContent = 'Make editable plants'; convert.disabled = !canEdit() || !current;
  convert.addEventListener('click', async () => {
    if (!canEdit()) return;
    try {
      const measured = await analyse(getPlan(), bed, plantMixMap(), getKit());
      const number = n => Math.round(n || 0).toLocaleString();
      const comparison = `As a bed: ${number(measured.count)} plants \u00b7 ${number(measured.triangles)} triangles \u00b7 ${number(measured.bedDraws)} draws\nAs editable plants: ${number(measured.count)} plants \u00b7 ${number(measured.triangles)} triangles \u00b7 ${number(measured.draws)} draws`;
      if (!await window.promptConfirm('Make editable plants?', `${comparison}\n${number(measured.count)} plants will be created. The bed stops filling itself.`, 'Make editable plants', 'Cancel')) return;
      await queue(async () => {
        if (!canEdit()) return;
        const now = getRecord()?.piece; if (!now?.plants?.mix) return;
        const latest = bedPlantRecords(getPlan(), plantMixMap()).find(r => r.bed.id === now.id);
        if (JSON.stringify(latest?.plants) !== JSON.stringify(record?.plants)) throw new Error('The bed plants changed. Try Make editable plants again.');
        const result = await analyse(getPlan(), now, plantMixMap(), getKit());
        await op({op:'make_bed_plants_editable', list:'beds', id:now.id, entries:result.entries.map(entry => ({...entry, id:randomPlantingId()}))});
      });
      onSaved();
    } catch (error) { report(error); }
  });
  convertRow.append(convert);
  section.append(convertRow);
}

export function drawBedPlantCard(host, {getPlan, getRef, getKit = () => ({}), canEdit, queue, op, report,
  onSaved = () => {}, select = () => {}, setTool = () => {}, ownSlot, analyseOne = editableBedPlant}) {
  const found = findBedPlant(getPlan(), getRef(), plantMixMap());
  if (!found) return;
  let alive = true;
  ownSlot?.({refresh() {}, dispose() { alive = false; }});
  const section = document.createElement('section');
  section.setAttribute('aria-label', 'Bed plant');
  section.dataset.bedPlantCard = '';
  const lookName = bedPlantLookName(found.row?.plant);
  const bedName = found.bed.name || 'Planting bed';
  const summary = document.createElement('p');
  summary.dataset.bedPlantSummary = '';
  summary.textContent = `${lookName} in ${bedName}, from ${found.mix.name}`;
  section.append(summary);

  const [w, d, h] = found.plant.size;
  const details = document.createElement('p');
  details.dataset.bedPlantDetails = '';
  details.textContent = `Row ${found.rowIndex + 1}${found.plant.pinned ? ' (moved)' : ''} · ${feetInches(w)} × ${feetInches(d)} × ${feetInches(h)}`;
  section.append(details);

  const actions = document.createElement('div');
  actions.className = 'editor-material-actions editor-card-row';
  const addButton = (text, run, {alwaysEnabled = false} = {}) => {
    const node = document.createElement('button');
    node.type = 'button'; node.textContent = text;
    node.disabled = !alwaysEnabled && !canEdit();
    if (alwaysEnabled) node.dataset.selectBed = '';
    node.addEventListener('click', run);
    actions.append(node);
    return node;
  };
  addButton('Remove', () => queue(async () => {
    if (!canEdit()) return;
    const latest = findBedPlant(getPlan(), getRef(), plantMixMap());
    if (!latest) return;
    await op(removeBedPlantOp(latest.bed, latest.plant, latest.row));
    select({kind: 'beds', pieceId: latest.bed.id});
  }).catch(report).finally(() => { if (alive) onSaved(); }));

  addButton('Move', () => {
    if (!canEdit()) return;
    setTool('move');
  });

  addButton('Make editable', () => queue(async () => {
    if (!canEdit()) return;
    const latest = findBedPlant(getPlan(), getRef(), plantMixMap());
    if (!latest) return;
    const {entry, plant} = await analyseOne(getPlan(), latest.bed, latest.plant.key, plantMixMap(), getKit());
    const id = randomPlantingId();
    const removal = plant.pinned && plant.key.startsWith('pin:')
      ? {pin_index: Number(plant.key.slice(4))}
      : {hole: [plant.at[0], plant.at[1], bedPlantFootprintRadius(plant, latest.row)]};
    await op({op: 'make_bed_plant_editable', list: 'beds', id: latest.bed.id, entry: {...entry, id}, ...removal});
    select({kind: 'planting', pieceId: id});
  }).catch(report).finally(() => { if (alive) onSaved(); }));

  addButton('Select bed', () => select({kind: 'beds', pieceId: found.bed.id}), {alwaysEnabled: true});
  section.append(actions);
  host.append(section);
}

export function handleBedPlantKey(event, {getPlan, getRef, canEdit, queue, op, report, select = () => {}, onSaved = () => {}}) {
  const ref = getRef?.();
  if (!ref || ref.kind !== 'bed_plant') return false;
  if (event.key === 'Delete') {
    event.preventDefault();
    queue(async () => {
      if (!canEdit()) return;
      const latest = findBedPlant(getPlan(), ref, plantMixMap());
      if (!latest) return;
      await op(removeBedPlantOp(latest.bed, latest.plant, latest.row));
      select({kind: 'beds', pieceId: latest.bed.id});
    }).catch(report).finally(onSaved);
    return true;
  }
  if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) {
    event.preventDefault();
    const by = [{ArrowLeft: -1, ArrowRight: 1}[event.key] || 0, {ArrowDown: -1, ArrowUp: 1}[event.key] || 0];
    queue(async () => {
      if (!canEdit()) return;
      const latest = findBedPlant(getPlan(), ref, plantMixMap());
      if (!latest) return;
      const {nextKey, ...operation} = moveBedPlantOp(latest.bed, latest.plant, [latest.plant.at[0] + by[0], latest.plant.at[1] + by[1]], latest.row);
      await op(operation);
      if (nextKey !== latest.plant.key) {
        select({kind: 'bed_plant', bedId: latest.bed.id, key: nextKey, pieceId: bedPlantRefId(latest.bed.id, nextKey)});
      }
    }).catch(report).finally(onSaved);
    return true;
  }
  return false;
}
