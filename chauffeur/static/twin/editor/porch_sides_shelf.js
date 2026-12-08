import { allPorches } from '../gutter_presence.js';
import { PORCH_SIDES, porchSides, skipEdge, skipPoint } from '../porch_sides.js';
import { sideHandleEdges } from '../porch_stairs.js';
import { materialSlot } from './material_slot.js';
import { surfaceDescription } from './material_catalog.js';
import { porchSidesLine } from './library.js';

// Same queued saves, inline refusal and material rows as porch_stair_shelf.
export function drawPorchSidesShelf(host, record, {getPlan, getKit, canEdit, queue, op, report, ownSlot, library, onSaved}) {
  const sideCard = record.kind === 'porch_side';
  if (!sideCard && record.kind !== 'porch' && !(record.kind === 'room' && record.piece.kind === 'porch')) return;
  const buildingId = record.building.id, porchId = sideCard ? record.porchId : record.piece.id;
  const current = () => {
    const building = getPlan().buildings.find(b => b.id === buildingId);
    const porch = building && [...allPorches(building), ...(building.porches_detail || [])].find(p => p.id === porchId);
    const room = building?.rooms?.find(r => r.id === porchId) || (porch && {...porch, kind:'porch'});
    return {building, porch:porch || {}, room};
  };
  const {building, porch, room} = current(), value = porchSides(porch);
  if (sideCard && (value.type === 'open' || !sideHandleEdges(building, room).includes(record.edge))) return;
  const section = document.createElement('section'); section.setAttribute('aria-label', 'Sides'); host.append(section);
  const title = document.createElement('h4'); title.textContent = 'Sides'; section.append(title);
  const error = document.createElement('small'); error.setAttribute('role', 'status'); section.append(error);
  const fail = err => { error.textContent = err.message; report(Object.assign(err, {shown:true})); };
  const change = patch => Promise.resolve(queue(async () => {
    if (!canEdit()) return false;
    error.textContent = '';
    const before = porchSides(current().porch);
    if (Object.keys(patch).every(key => JSON.stringify(before[key]) === JSON.stringify(patch[key]))) return true;
    await op({op:'update_porch_sides', building:buildingId, porch:porchId, ...patch});
    onSaved?.(); return true;
  })).catch(err => { fail(err); return false; });
  if (sideCard) {
    const label = document.createElement('label'); label.textContent = value.type === 'screened' ? 'Screen this side' : 'Rail this side';
    const input = document.createElement('input'); input.type = 'checkbox';
    input.setAttribute('aria-label', label.textContent); input.disabled = !canEdit();
    input.checked = !value.skip.some(p => skipEdge(building, room, p) === record.edge);
    input.addEventListener('change', () => {
      const fresh = current();
      const skip = porchSides(fresh.porch).skip.filter(p => skipEdge(fresh.building, fresh.room, p) !== record.edge);
      if (!input.checked) skip.push(skipPoint(fresh.room, record.edge));
      change({skip});
    });
    label.append(input); section.append(label); return;
  }
  const summary = document.createElement('p'); summary.textContent = porchSidesLine(porch); section.append(summary);
  const choices = document.createElement('div'); choices.setAttribute('role', 'group'); choices.setAttribute('aria-label', 'Porch sides'); section.append(choices);
  for (const type of PORCH_SIDES.types) {
    const button = document.createElement('button'); button.type = 'button'; button.textContent = type[0].toUpperCase() + type.slice(1);
    button.setAttribute('aria-label', button.textContent); button.setAttribute('aria-pressed', String(value.type === type)); button.disabled = !canEdit();
    button.addEventListener('click', () => {
      const lower = porchSides(current().porch).lower;
      change({type, ...(type === 'railing' && !PORCH_SIDES.railLowers.includes(lower) ? {lower:'pickets'} : {})});
    }); choices.append(button);
  }
  if (value.type === 'open') return;
  const field = (text, input) => { const label = document.createElement('label'); label.textContent = text;
    input.setAttribute('aria-label', text); input.disabled = !canEdit(); label.append(input); section.append(label); };
  const height = document.createElement('input'); height.type = 'number'; height.min = '24'; height.max = '42'; height.step = 'any'; height.value = String(value.rail_in);
  field(value.type === 'screened' ? 'Mid rail (in)' : 'Rail height (in)', height);
  const saveHeight = () => {
    if (!height.value.trim() || !Number.isFinite(Number(height.value)) || Number(height.value) < 24 || Number(height.value) > 42) {
      height.setAttribute('aria-invalid', 'true'); fail(new Error('Choose a rail height from 24 to 42 in.')); return;
    }
    height.setAttribute('aria-invalid', 'false'); change({rail_in:Number(height.value)});
  };
  height.addEventListener('change', saveHeight);
  height.addEventListener('keydown', event => { if (event.key === 'Enter') {event.preventDefault(); saveHeight();} });
  const lower = document.createElement('select');
  const names = {pickets:'Pickets', cable:'Cable', panel:'Panel', knee_wall:'Knee wall', screen:'Screen'};
  for (const key of value.type === 'railing' ? PORCH_SIDES.railLowers : PORCH_SIDES.lowers) {
    const option = document.createElement('option'); option.value = key; option.textContent = names[key]; lower.append(option);
  }
  lower.value = value.lower; field('Lower', lower); lower.addEventListener('change', () => change({lower:lower.value}));
  for (const key of ['frame', 'lower', ...(value.type === 'screened' ? ['screen'] : []), ...(value.lower === 'knee_wall' ? ['knee'] : [])]) {
    const label = {frame:'Frame', lower:'Lower', screen:'Screen', knee:'Knee wall'}[key];
    const role = {frame:'trim', lower:'black_metal', screen:'screen', knee:'siding'}[key];
    const patch = ref => ({materials:{...porchSides(current().porch).materials, [key]:ref}});
    section.append(materialSlot({library, ownSlot, label, value:value.materials[key], defaultLabel:label, kit:getKit(),
      readOnly:() => !canEdit(), report:fail,
      resolve:ref => {const fresh=current(); return surfaceDescription(getPlan(), {ref, role, building:fresh.building,
        parents:!ref && ['frame','screen'].includes(key) ? [fresh.porch.materials?.[key === 'frame' ? 'column' : 'screen']] : [], parentLabel:'From the porch'}, getKit());},
      materialOperation:ref => ({op:'update_porch_sides', building:buildingId, porch:porchId, ...patch(ref)}),
      onChange:async ref => { if (await change(patch(ref)) === false) throw Object.assign(new Error(error.textContent), {shown:true}); }
    }));
  }
}
