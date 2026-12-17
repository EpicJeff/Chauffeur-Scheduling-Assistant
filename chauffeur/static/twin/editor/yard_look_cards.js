import { YARD_LOOK_FIELDS, resolvedLook } from '../yard_look.js';
import { applyLocal } from './local_ops.js';
import { toSlider, fromSlider, speciesWidthMm, lawnWidthMm, lawnRadii } from '../grass_field.js';

// Three significant figures, without trailing zeroes; promote rounded 1000 k to M.
export function grassCountLabel(value) {
  const n = Number(Number(value || 0).toPrecision(3));
  const unit = n >= 1e6 ? 1e6 : n >= 1e3 ? 1e3 : 1;
  return `${Number((n / unit).toPrecision(3))}${unit === 1e6 ? ' M' : unit === 1e3 ? ' k' : ''}`;
}

const titleCase = text => text[0].toUpperCase() + text.slice(1);
const lowFields = new Set(['tint', 'tint_amount']);
let nextControl = 0;
const displayValue = (part, key, spec, value, look) => key === 'width_mm'
  ? value === null ? `Type default (${speciesWidthMm(look.type).toFixed(1)} mm)` : `${value.toFixed(1)} mm`
  : key === 'blades_per_sqft' ? String(Math.round(value))
  : value === null ? 'Not set'
  : spec.kind === 'bool' ? value ? 'On' : 'Off'
  : spec.kind === 'choice' ? spec.labels?.[value] || titleCase(value)
  : key === 'flow_dir' ? `${value}°`
  : spec.kind === 'number' && (part === 'water' && spec.max === 1 || key === 'tint_amount')
    ? `${Math.round(value * 100)}%` : String(value);

// Same labelled controls, actions and lifetime ownership as the material slots.
export function yardLookCard(host, part, { getPlan, getSlotColor, canEdit, op, report,
  ownSlot, previewYardLook = () => {}, getTier = () => null, grassDensityBudget = () => null, grassStats = () => null, plantStats = null, onSpeciesPick }) {
  const section = document.createElement('section'), heading = document.createElement('h5');
  section.dataset.yardLook = part; section.className = 'editor-yard-look';
  heading.textContent = `${titleCase(part)} look`; section.append(heading); host.append(section);
  const events = new AbortController(), controls = new Map(), drafts = new Map(), buttons = [];
  let disposed = false, busy = false, previewed = false;
  const editable = () => !disposed && !busy && canEdit();
  const low = () => part === 'lawn' && getTier() === 'low';
  const enabled = key => editable() && (!low() || lowFields.has(key));
  const listen = (node, event, fn) => node.addEventListener(event, fn, { signal: events.signal });
  const button = (text, host, action, key) => {
    const node = document.createElement('button'); node.type = 'button'; node.textContent = text;
    host.append(node); buttons.push({node, key}); listen(node, 'click', action); return node;
  };
  const operation = (values, replace = false) => ({ op: 'set_yard_look', part, ...(replace ? {replace: true} : {}), values });
  const valuesFor = (key, next) => {
    const values = {[key]: next};
    if (part === 'lawn' && key === 'tint_amount' && resolvedLook(part, getPlan()?.site?.look?.[part]).tint === null)
      values.tint = controls.get('tint').input.value;
    return values;
  };
  const restorePreview = () => { if (previewed) { previewed = false; previewYardLook(getPlan()); } };
  const save = async (values, replace = false, speciesPick = false) => {
    if (!editable()) { restorePreview(); return; }
    for (const [key, value] of Object.entries(values)) drafts.set(key, value);
    busy = true; refresh();
    try {
      await op(operation(values, replace)); previewed = false;
      if (speciesPick && !disposed) await onSpeciesPick?.(values.type);
    }
    catch (error) { restorePreview(); report?.(error); }
    finally { drafts.clear(); busy = false; if (!disposed) refresh(true); }
  };
  const lowNote = document.createElement('p'); lowNote.className = 'editor-yard-look-note';
  lowNote.textContent = 'Blades draw on Medium and above. Tint still applies.';
  if (part === 'lawn') section.append(lowNote);
  const statsNote = document.createElement('p'); statsNote.className = 'editor-yard-look-note';
  if (part === 'plants') { statsNote.dataset.plantStats = ''; section.append(statsNote); }
  else statsNote.dataset.grassStats = '';
  const budgetNote = document.createElement('small'); budgetNote.className = 'editor-yard-look-note';
  const updateStats = () => {
    const stats = part === 'plants' ? plantStats?.() : part === 'lawn' && !low() ? grassStats() : null;
    const budget = part === 'lawn' && !low() ? (stats || grassDensityBudget()) : null;
    statsNote.hidden = !stats;
    statsNote.textContent = part === 'plants' && stats ? `Plants ${grassCountLabel(stats.placed)} placed \u00b7 ${grassCountLabel(stats.drawnNow)} drawn now \u00b7 ${grassCountLabel(stats.triangles)} triangles \u00b7 ${grassCountLabel(stats.draws)} draws` : stats ? `Blades ${grassCountLabel(stats.placed)} placed \u00b7 ${grassCountLabel(stats.drawnNow)} drawn now \u00b7 ${grassCountLabel(stats.triangles)} triangles` : '';
    budgetNote.hidden = !budget?.limited;
    budgetNote.textContent = budget?.limited ? `Limited by the ${titleCase(budget.tier || getTier() || 'current')} quality budget` : '';
  };
  const currentLook = () => ({...resolvedLook(part, getPlan()?.site?.look?.[part]), ...Object.fromEntries(drafts)});
  const distanceKeys = ['blades_near_ft', 'blades_far_ft'];
  const effectiveRadii = look => lawnRadii(look, getTier()) || lawnRadii(look, 'high');
  const preview = values => {
    const result = applyLocal(getPlan(), operation(values));
    if (result) { previewed = true; previewYardLook(result.plan); if (part === 'lawn') updateStats(); }
  };
  const distanceRow = () => {
    const row = document.createElement('div'), caption = document.createElement('span'), value = document.createElement('output');
    row.className = `editor-yard-look-row${canEdit() ? ' editor-grass-distance' : ''}`; row.dataset.grassDistance = '';
    const header = document.createElement('div'); header.className = 'editor-grass-distance-header';
    caption.textContent = 'Grass distance'; caption.className = 'editor-grass-distance-caption'; header.append(caption, value); row.append(header); section.append(row);
    const entry = {distance: true, row, value, handles: []}; controls.set(distanceKeys[0], entry);
    if (!canEdit()) return;
    const track = document.createElement('div'); track.className = 'editor-grass-distance-track'; row.append(track); entry.track = track;
    for (const [i, key] of distanceKeys.entries()) {
      const spec = YARD_LOOK_FIELDS.lawn[key], input = document.createElement('input'), number = document.createElement('input'), label = document.createElement('label');
      const text = i ? 'Blade distance' : 'Full density';
      input.type = 'range'; input.min = '0'; input.max = '1'; input.step = 'any'; input.name = `lawn_${key}`;
      input.setAttribute('aria-label', `Grass distance: ${text} (ft)`);
      input.className = `editor-grass-distance-${i ? 'far' : 'near'}-handle`;
      number.type = 'number'; number.min = spec.min; number.max = spec.max; number.step = spec.step; number.name = `lawn_${key}_number`;
      number.id = `yard-look-control-${++nextControl}`; number.setAttribute('aria-label', `${text} (ft) value`);
      number.className = `editor-grass-distance-${i ? 'far' : 'near'}-number`;
      label.textContent = text; label.setAttribute('for', number.id);
      label.className = `editor-grass-distance-${i ? 'far' : 'near'}-label`;
      row.append(input, label, number); entry.handles.push({key, input, number});
      const read = source => {
        if (!source.value.trim()) return null;
        const raw = source === input ? fromSlider(Number(input.value), 2, 1000) : Number(number.value);
        if (!Number.isFinite(raw) || source === number && (raw < spec.min || raw > spec.max)) return null;
        const next = Math.round(raw * 10) / 10;
        const radii = effectiveRadii(currentLook());
        if (i === 0) {
          radii.near = Math.max(2, Math.min(200, next));
          radii.far = Math.min(1000, Math.max(radii.far, Math.ceil(radii.near * 15 - 1e-9) / 10));
        } else {
          radii.far = Math.max(10, Math.min(1000, next));
          radii.near = Math.max(2, Math.min(radii.near, Math.floor(radii.far / 1.5 * 10 + 1e-9) / 10));
        }
        return {blades_near_ft: radii.near, blades_far_ft: radii.far};
      };
      const cancel = (force = true) => { for (const name of distanceKeys) drafts.delete(name); restorePreview(); refresh(force); };
      for (const source of [input, number]) {
        listen(source, 'input', () => {
          if (!enabled(key)) return;
          const values = read(source);
          if (!values) { cancel(false); return; }
          for (const [name, next] of Object.entries(values)) drafts.set(name, next);
          refresh(); preview(values);
        });
        listen(source, 'change', () => {
          if (!enabled(key)) { cancel(); return; }
          const values = read(source);
          if (!values) { cancel(); return; }
          return save(values);
        });
        listen(source, 'keydown', event => { if (event.key === 'Escape') cancel(); });
        listen(source, 'pointercancel', () => cancel());
      }
    }
    entry.auto = button('Auto', row, () => enabled(distanceKeys[0]) && save({blades_near_ft: null, blades_far_ft: null}), distanceKeys[0]);
  };
  for (const [key, spec] of Object.entries(YARD_LOOK_FIELDS[part] || {})) {
    if (part === 'lawn' && distanceKeys.includes(key)) {
      if (key === distanceKeys[0]) distanceRow();
      continue;
    }
    const row = document.createElement('div'), caption = document.createElement(spec.kind === 'choice' ? 'span' : 'label'), value = document.createElement('output');
    row.className = 'editor-yard-look-row'; caption.textContent = spec.label; row.append(caption, value); section.append(row);
    const entry = {spec, row, value}; controls.set(key, entry);
    if (key === 'blades_per_sqft') section.append(statsNote);
    // Slots render plain text in read-only mode; these cards do the same.
    if (!canEdit()) {
      if (key === 'blades_per_sqft') row.append(budgetNote);
      continue;
    }
    if (spec.kind === 'choice') {
      row.setAttribute('role', 'group'); row.setAttribute('aria-label', `${titleCase(part)} ${spec.label}`);
      const choices = document.createElement('div'); choices.className = 'editor-material-actions'; row.append(choices);
      entry.choices = spec.choices.map(type => ({type, node: button(spec.labels?.[type] || titleCase(type), choices,
        () => enabled(key) && save({type}, false, part === 'lawn' && key === 'type'), key)}));
      continue;
    }
    const input = document.createElement('input'); input.name = `${part}_${key}`;
    input.id = `yard-look-control-${++nextControl}`; caption.setAttribute('for', input.id);
    input.setAttribute('aria-label', `${titleCase(part)} ${spec.label}`);
    input.type = {number:'range', int:'number', color:'color', bool:'checkbox'}[spec.kind];
    if ('min' in spec) { input.min = spec.min; input.max = spec.max; input.step = spec.step || 1; }
    entry.input = input; row.append(input);
    if (spec.scale === 'log') {
      input.min = 0; input.max = 1; input.step = 'any';
      const number = document.createElement('input'); number.type = 'number';
      number.name = `${part}_${key}_number`; number.min = spec.min; number.max = spec.max; number.step = 'any';
      number.setAttribute('aria-label', `${titleCase(part)} ${spec.label} value`);
      entry.number = number; row.append(number);
      if (key === 'width_mm') entry.defaultButton = button('Use type default', row, () => enabled(key) && save({width_mm: null}), key);
    }
    if (key === 'blades_per_sqft') row.append(budgetNote);
    const read = source => {
      if (source === input && spec.scale === 'log') {
        const raw = fromSlider(Number(input.value), spec.min, spec.max);
        const places = (String(spec.step).split('.')[1] || '').length;
        const rounded = Number((Math.round(raw / spec.step) * spec.step).toFixed(places));
        return Math.max(spec.min, Math.min(spec.max, rounded));
      }
      if (spec.kind === 'bool') return source.checked;
      if (spec.kind === 'color') return source.value;
      if (spec.scale !== 'log') return spec.kind === 'int' && !source.value.trim() ? null : Number(source.value);
      if (!source.value.trim()) return null;
      const next = Number(source.value);
      return Number.isFinite(next) && next >= spec.min && next <= spec.max ? next : null;
    };
    const sync = (next, source) => {
      value.textContent = displayValue(part, key, spec, next, resolvedLook(part, getPlan()?.site?.look?.[part]));
      if (entry.number) {
        if (source !== entry.number) entry.number.value = String(next);
        input.value = String(toSlider(next, spec.min, spec.max));
        input.setAttribute('aria-valuetext', value.textContent);
      }
    };
    for (const source of [input, entry.number].filter(Boolean)) {
      listen(source, 'input', () => {
        if (!enabled(key)) return;
        const next = read(source);
        if (next === null) { drafts.delete(key); restorePreview(); if (entry.number) refresh(); return; }
        drafts.set(key, next); sync(next, source);
        if (key === 'seed') return;
        preview(valuesFor(key, next));
      });
      listen(source, 'change', () => {
        if (!enabled(key)) { restorePreview(); return; }
        // An empty seed is not an instruction to reset its value to zero.
        const next = read(source);
        if (next === null) { drafts.delete(key); restorePreview(); refresh(true); return; }
        return save(valuesFor(key, next));
      });
      const cancel = () => { drafts.clear(); restorePreview(); refresh(true); };
      listen(source, 'keydown', event => { if (event.key === 'Escape') cancel(); });
      listen(source, 'pointercancel', cancel);
    }
    if (key === 'seed') button('New seed', row, () => {
      if (!enabled(key)) return;
      const current = resolvedLook(part, getPlan()?.site?.look?.[part]).seed;
      return save({seed: (current + 1 + Math.floor(Math.random() * spec.max)) % (spec.max + 1)});
    }, key);
  }
  if (canEdit() && part !== 'plants') button('Reset', section, () => save({}, true), 'reset');
  function refresh(force = false) {
    // A disabled native control will not emit change after a drag. Cancel the
    // draft here when a timeline/auth transition removes edit permission.
    if (!canEdit()) { drafts.clear(); restorePreview(); }
    const look = part === 'plants' ? {} : currentLook();
    lowNote.hidden = !low();
    updateStats();
    for (const [key, entry] of controls) {
      if (entry.distance) {
        const {near, far} = effectiveRadii(look), auto = distanceKeys.every(name => look[name] === null);
        entry.value.textContent = `${auto ? 'Auto: ' : ''}${Number(near.toFixed(1))} / ${Number(far.toFixed(1))} ft`;
        if (entry.track) entry.track.style.cssText = `--grass-near: ${toSlider(near, 2, 1000) * 100}%; --grass-far: ${toSlider(far, 2, 1000) * 100}%;`;
        for (const [i, handle] of entry.handles.entries()) {
          const actual = i ? far : near;
          handle.input.disabled = handle.number.disabled = !enabled(handle.key);
          handle.input.value = String(toSlider(actual, 2, 1000));
          handle.input.setAttribute('aria-valuetext', `${Number(actual.toFixed(1))} ft`);
          if (force === true || !canEdit() || document.activeElement !== handle.number) handle.number.value = String(Number(actual.toFixed(1)));
        }
        continue;
      }
      const {spec, input, number, value, choices} = entry;
      value.textContent = displayValue(part, key, spec, look[key], look);
      if (input) {
        input.disabled = !enabled(key);
        if (number) {
          const actual = key === 'width_mm' ? lawnWidthMm(look) : look[key];
          input.value = String(toSlider(actual, spec.min, spec.max));
          input.setAttribute('aria-valuetext', value.textContent);
          number.disabled = !enabled(key);
          if (force === true || !canEdit() || document.activeElement !== number) number.value = String(actual);
        }
        else if (spec.kind === 'bool') input.checked = look[key];
        else if (!(spec.kind === 'int' && document.activeElement === input && input.value.trim() === ''))
          input.value = spec.kind === 'color' ? look[key] || getSlotColor() : String(look[key]);
      }
      for (const choice of choices || []) choice.node.setAttribute('aria-pressed', String(choice.type === look[key]));
    }
    for (const {node, key} of buttons) node.disabled = key === 'reset' ? !editable() : !enabled(key);
    const widthDefault = controls.get('width_mm')?.defaultButton;
    if (widthDefault) widthDefault.disabled ||= look.width_mm === null;
    const distanceAuto = controls.get(distanceKeys[0])?.auto;
    if (distanceAuto) distanceAuto.disabled ||= distanceKeys.every(name => look[name] === null);
  }
  // The material slots learn catalogue colours asynchronously. An unset look
  // follows that same colour as soon as the slots receive the catalogue.
  listen(document, 'chf-material-catalogue', refresh);
  const timer = (part === 'lawn' || part === 'plants' && plantStats) ? setInterval(updateStats, 500) : null;
  ownSlot?.({ refresh, dispose() { restorePreview(); disposed = true; events.abort(); if (timer !== null) clearInterval(timer); } });
  refresh();
  return section;
}
