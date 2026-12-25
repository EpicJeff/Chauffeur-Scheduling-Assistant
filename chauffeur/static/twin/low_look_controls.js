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
  const {input: density} = control('Texture resolution', 'texture_density');
  const {wrap: customRow, input: custom} = control('texels per foot', 'custom_density', 'input', {type:'number', step:'any'});
  const bools = copy ? ['select', {}] : ['input', {type:'checkbox'}];
  const {input: keep} = control(copy ? 'Original materials' : 'Keep original materials', 'keep_materials', ...bools);
  if (!copy) host.append(node('p', 'Low draws every part separately. Costs more draws.', 'place-muted'));
  const {input: bump} = control('Bump detail', 'normal_maps', ...bools);
  if (!copy) host.append(node('p', 'Keeps creases and grain that react to light. Adds one more texture.', 'place-muted'));
  const note = node('p', '', 'place-muted');
  host.append(note);

  let state, customOpen = false, pending = 0;
  function paint() {
    const {piece = {}, model = {}, hasBump, editable = true} = state;
    const keepOriginal = (piece.keep_materials ?? model.keep_materials) === true;
    const wantsBump = (piece.normal_maps ?? model.normal_maps) === true;
    const value = piece.texture_density == null ? '' : String(piece.texture_density);
    options(density, [['', copy ? `As the model (${model.texture_density ?? 'Auto'})` : 'Auto'],
      ...PRESETS.map(value => [value, value]), ['custom', 'Custom']]);
    const odd = value !== '' && !PRESETS.includes(value);
    density.value = odd || customOpen ? 'custom' : value;
    customRow.hidden = density.value !== 'custom';
    if (!customOpen && document.activeElement !== custom) custom.value = odd ? value : '';
    if (copy) {
      options(keep, [['', `As the model (${model.keep_materials ? 'yes' : 'no'})`], ['true', 'Keep'], ['false', 'Merge']]);
      options(bump, [['', `As the model (${model.normal_maps ? 'on' : 'off'})`], ['true', 'On'], ['false', 'Off']]);
      keep.value = piece.keep_materials == null ? '' : String(piece.keep_materials);
      bump.value = piece.normal_maps == null ? '' : String(piece.normal_maps);
      bump.children[1].disabled = !hasBump;
    } else {
      keep.checked = keepOriginal;
      bump.checked = wantsBump;
    }
    keep.disabled = !editable || !!pending;
    density.disabled = custom.disabled = keep.disabled || keepOriginal;
    bump.disabled = keep.disabled || keepOriginal || (!hasBump && !wantsBump);
    note.textContent = keepOriginal ? KEEP_ORIGINAL : hasBump ? '' : NO_BUMP;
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
  for (const [field, input] of [['keep_materials', keep], ['normal_maps', bump]]) {
    listen(input, () => write(field, copy ? input.value ? input.value === 'true' : null : input.checked));
  }
  return next => { state = next; paint(); };
}
