import { plantMixMap } from '../plant_mixes.js';
import { bedPlantRecords } from '../bed_plants.js';
import { editableBedPlants } from './bed_plant_entries.js';
import { base } from '../twin_library.js';

export const libraryMixHref = id => base() + 'house/library?mix=' + encodeURIComponent(id);
export function drawBedPlants(host, {getPlan, getRecord, getKit, canEdit, queue, op, report, onSaved, ownSlot,
  analyse = editableBedPlants}) {
  const bed = getRecord()?.piece;
  if (!bed) return;
  let alive = true;
  ownSlot?.({dispose() { alive = false; }});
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
    await op({op:'set_bed_plants', list:'beds', id:now.id, plants});
  }).catch(report).finally(onSaved);
  picker.addEventListener('change', () => save({mix:picker.value || null}));
  if (bed.plants?.mix) {
    const link = document.createElement('a'); link.textContent = 'Edit mix'; link.href = libraryMixHref(bed.plants.mix); section.append(link);
  }
  if (current) {
    const effective = document.createElement('output');
    effective.textContent = `${Math.round((bed.plants?.fill ?? current.fill ?? 1) * 100)}% (${bed.plants?.fill != null ? 'this bed' : 'mix'})`;
    section.append(effective);
    if (bed.plants?.fill != null) {
      const reset = document.createElement('button');reset.type = 'button';reset.textContent = 'Use mix fill';reset.disabled = !canEdit();
      reset.addEventListener('click', () => save({fill:null}));section.append(reset);
    }
    const fill = label('Fill (%)', document.createElement('input'));
    fill.type = 'number'; fill.min = '10'; fill.max = '100'; fill.step = '5';
    fill.value = String(Math.round((bed.plants?.fill ?? current.fill ?? 1) * 100)); fill.disabled = !canEdit();
    fill.addEventListener('change', () => {
      const value = Number(fill.value);
      if (!fill.value.trim() || !Number.isFinite(value) || value < 10 || value > 100) { report(new Error('Choose fill from 10 to 100 percent.')); return; }
      save({fill:value / 100});
    });
  }
  const seed = label('Seed', document.createElement('input')); seed.type = 'number'; seed.step = '1'; seed.min = '0'; seed.max = '2147483647'; seed.value = String(bed.plants?.seed ?? 1); seed.disabled = !canEdit() || !bed.plants?.mix;
  seed.addEventListener('change', () => {
    const value = Number(seed.value);
    if (!seed.value.trim() || !Number.isInteger(value) || value < 0 || value > 2147483647) { report(new Error('Use a whole number from 0 to 2147483647.')); return; }
    save({seed:value});
  });
  const button = (text, run) => { const node = document.createElement('button'); node.type = 'button'; node.textContent = text; node.disabled = !canEdit() || !current; node.addEventListener('click', run); section.append(node); return node; };
  button('Shuffle', () => queue(async () => {
    const now = getRecord()?.piece;
    if (canEdit() && now?.plants?.mix) await op({op:'shuffle_bed_plants', list:'beds', id:now.id, seed:((now.plants.seed ?? 1) + 1 + Math.floor(Math.random() * 2147483647)) % 2147483648});
  }).catch(report).finally(onSaved));
  const cost = document.createElement('output'); cost.dataset.bedPlantCost = ''; cost.setAttribute('aria-live', 'polite'); section.append(cost);
  const warning = document.createElement('p'); warning.className = 'editor-warning'; warning.hidden = true;
  warning.textContent = 'This bed passes 150,000 triangles on High. It may take longer to draw.'; section.append(warning);
  const record = bedPlantRecords(getPlan(), mixes).find(r => r.bed.id === bed.id);
  const count = record?.plants.length || 0;
  cost.textContent = `${count.toLocaleString()} plants · ${current ? 'Measuring High triangles…' : '0 triangles on High'}`;
  if (record?.truncated) {
    const note = document.createElement('p'); note.className = 'editor-warning'; note.dataset.bedPlantTruncated = '';
    note.textContent = 'The bed reached the scatter limit of 4,000 candidates.'; section.append(note);
  }
  if (current) analyse(getPlan(), bed, mixes, getKit()).then(result => {
    if (!alive) return;
    cost.textContent = `${result.count.toLocaleString()} plants · ${Math.round(result.triangles).toLocaleString()} triangles on High`;
    warning.hidden = result.triangles <= 150000;
  }).catch(error => { if (!alive) return; cost.textContent = `${count.toLocaleString()} plants · High triangles unavailable`; report(error); });
  button('Make editable plants', async () => {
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
        await op({op:'make_bed_plants_editable', list:'beds', id:now.id, entries:result.entries.map(entry => ({...entry, id:'planting-' + Array.from(crypto.getRandomValues(new Uint8Array(12)), n => n.toString(16).padStart(2, '0')).join('')}))});
      });
      onSaved();
    } catch (error) { report(error); }
  });

}
