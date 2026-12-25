import { node } from './library_page/properties.js';

const PRESETS = ['16', '32', '64', '128'];
export const NO_BUMP = 'No part of this model has bump detail.';
export const KEEP_ORIGINAL = 'Low draws the original materials, so texture resolution and bump detail do not apply.';
export const LOOK_REASONS = {
  keep_materials: KEEP_ORIGINAL,
  no_draw_saving: 'Merging this model would not save a draw.',
  lamp_without_glow_parts: 'This lamp lights up as a whole, so its parts stay separate.',
  stand_in: 'Low uses a stand-in because the model has no lighter Far version.',
  missing_file: 'There is no model file for Low to draw.',
  no_parts_stamp: 'The model’s parts have not been recorded yet.',
  part_finish: 'This copy uses a separate finish on one of its parts.',
  missing_record: 'The model record could not be found.',
};

export const drawCount = value => `${value.toLocaleString()} ${value === 1 ? 'draw' : 'draws'}`;
export const textureSize = ({width, height}) => `${width} × ${height}`;

export function lowLookControls({host, copy = false, save, report, signal}) {
  const options = (select, values) => select.replaceChildren(...values.map(([value, text]) =>
    Object.assign(node('option', text), {value})));
  function control(label, key, tag = 'select', attributes = {}) {
    const wrap = node('label', label), input = Object.assign(node(tag), attributes);
    input.dataset.lookField = key;
    input.setAttribute('aria-label', label);
    wrap.append(input);
    host.append(wrap);
    return {wrap, input};
  }
  const {wrap:densityRow, input:density} = control('Texture resolution', 'texture_density');
  const {wrap: customRow, input: custom} = control('texels per foot', 'custom_density', 'input', {type:'number', step:'any'});
  const bools = copy ? ['select', {}] : ['input', {type:'checkbox'}];
  const {wrap: keepRow, input: keep} = control(copy ? 'Original materials' : 'Keep original materials', 'keep_materials', ...bools);
  if (!copy) {
    keepRow.classList.add('merged-checkbox');
    host.append(node('p', 'Low draws every part separately. Costs more draws.', 'place-muted'));
  }
  const {wrap:bumpRow, input:bump} = control('Bump detail', 'normal_maps');
  if (!copy) {
    densityRow.classList.add('merged-select');
    bumpRow.classList.add('merged-select');
    host.append(node('p', 'Auto keeps bump detail that came with the model file and leaves it off for Library materials.', 'place-muted'));
  }
  const note = node('p', '', 'place-muted');
  host.append(note);

  let state, customOpen = false, pending = 0;
  function paint() {
    const {piece = {}, model = {}, hasBump, autoBump, reason, editable = true} = state;
    const keepOriginal = (piece.keep_materials ?? model.keep_materials) === true;
    const savedBump = piece.normal_maps != null;
    const bumpAvailable = hasBump && !keepOriginal;
    const value = piece.texture_density == null ? '' : String(piece.texture_density);
    options(density, [['', copy ? `As the model (${model.texture_density ?? 'Auto'})` : 'Auto'],
      ...PRESETS.map(value => [value, value]), ['custom', 'Custom']]);
    const odd = value !== '' && !PRESETS.includes(value);
    const savedDensity = odd ? 'custom' : value;
    density.value = customOpen && !keepOriginal ? 'custom' : savedDensity;
    for (const option of density.children) option.disabled = keepOriginal && !!option.value && option.value !== savedDensity;
    customRow.hidden = density.value !== 'custom';
    if (!customOpen && document.activeElement !== custom) custom.value = odd ? value : '';
    if (copy) {
      options(keep, [['', `As the model (${model.keep_materials ? 'yes' : 'no'})`], ['true', 'Keep'], ['false', 'Merge']]);
      keep.value = piece.keep_materials == null ? '' : String(piece.keep_materials);
    } else {
      keep.checked = keepOriginal;
    }
    const inherited = model.normal_maps == null ? `Auto: ${autoBump ? 'on' : 'off'}` : model.normal_maps ? 'on' : 'off';
    options(bump, [['', copy ? `As the model (${inherited})` : 'Auto'], ['true', 'On'], ['false', 'Off']]);
    bump.value = savedBump ? String(piece.normal_maps) : '';
    bump.children[1].disabled = !bumpAvailable && piece.normal_maps !== true;
    bump.children[2].disabled = keepOriginal && piece.normal_maps !== false;
    keep.disabled = !editable || !!pending;
    density.disabled = keep.disabled || (keepOriginal && !savedDensity);
    custom.disabled = keep.disabled || keepOriginal;
    bump.disabled = keep.disabled || (!bumpAvailable && !savedBump);
    const statusReason = LOOK_REASONS[reason];
    const bumpNote = keepOriginal ? KEEP_ORIGINAL : hasBump === false && !statusReason ? NO_BUMP : '';
    note.textContent = bumpNote === statusReason ? '' : bumpNote;
    note.hidden = !note.textContent;
  }
  async function write(field, value) {
    customOpen = false;
    pending++;
    paint();
    try { await save(field, value); }
    catch (error) { report(error); }
    finally { pending--; if (!signal?.aborted) paint(); }
  }
  const listen = (input, fn) => input.addEventListener('change', fn, {signal});
  listen(density, () => {
    if (density.value !== 'custom') return write('texture_density', density.value ? Number(density.value) : null);
    customOpen = true;
    customRow.hidden = false;
    custom.focus();
  });
  listen(custom, () => {
    const value = Number(custom.value);
    if (Number.isFinite(value) && value > 0) return write('texture_density', value);
    report(new Error('Texture resolution must be a positive number of texels per foot.'));
  });
  const choice = input => input.value === '' ? null : input.value === 'true';
  listen(keep, () => write('keep_materials', copy ? choice(keep) : keep.checked));
  listen(bump, () => write('normal_maps', choice(bump)));
  return next => { state = next; paint(); };
}
