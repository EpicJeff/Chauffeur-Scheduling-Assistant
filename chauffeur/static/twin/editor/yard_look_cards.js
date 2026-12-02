import { YARD_LOOK_FIELDS, resolvedLook } from '../yard_look.js';
import { applyLocal } from './local_ops.js';

// Three significant figures, without trailing zeroes; promote rounded 1000 k to M.
export function grassCountLabel(value) {
  const n = Number(Number(value || 0).toPrecision(3));
  const unit = n >= 1e6 ? 1e6 : n >= 1e3 ? 1e3 : 1;
  return `${Number((n / unit).toPrecision(3))}${unit === 1e6 ? ' M' : unit === 1e3 ? ' k' : ''}`;
}

const titleCase = text => text[0].toUpperCase() + text.slice(1);
const lowFields = new Set(['tint', 'tint_amount']);
let nextControl = 0;
const displayValue = (part, key, spec, value) => value === null ? 'Not set'
  : spec.kind === 'bool' ? value ? 'On' : 'Off'
  : spec.kind === 'choice' ? spec.labels?.[value] || titleCase(value)
  : key === 'flow_dir' ? `${value}°`
  : spec.kind === 'number' && (part === 'water' && spec.max === 1 || ['density', 'tint_amount'].includes(key))
    ? `${Math.round(value * 100)}%` : String(value);

// Same labelled controls, actions and lifetime ownership as the material slots.
export function yardLookCard(host, part, { getPlan, getSlotColor, canEdit, op, report,
  ownSlot, previewYardLook = () => {}, getTier = () => null, grassDensityBudget = () => null, grassStats = () => null }) {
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
  const save = async (values, replace = false) => {
    if (!editable()) { restorePreview(); return; }
    for (const [key, value] of Object.entries(values)) drafts.set(key, value);
    busy = true; refresh();
    try { await op(operation(values, replace)); previewed = false; }
    catch (error) { restorePreview(); report?.(error); }
    finally { drafts.clear(); busy = false; if (!disposed) refresh(); }
  };
  const lowNote = document.createElement('p'); lowNote.className = 'editor-yard-look-note';
  lowNote.textContent = 'Blades draw on Medium and above. Tint still applies.';
  if (part === 'lawn') section.append(lowNote);
  const statsNote = document.createElement('p'); statsNote.className = 'editor-yard-look-note';
  statsNote.dataset.grassStats = '';
  const budgetNote = document.createElement('small'); budgetNote.className = 'editor-yard-look-note';
  const updateStats = () => {
    const stats = part === 'lawn' && !low() ? grassStats() : null;
    const budget = part === 'lawn' && !low() ? (stats || grassDensityBudget()) : null;
    statsNote.hidden = !stats;
    statsNote.textContent = stats ? `Blades ${grassCountLabel(stats.placed)} placed \u00b7 ${grassCountLabel(stats.drawnNow)} drawn now \u00b7 ${grassCountLabel(stats.triangles)} triangles` : '';
    budgetNote.hidden = !budget?.limited;
    budgetNote.textContent = budget?.limited ? `Limited by the ${titleCase(budget.tier || getTier() || 'current')} quality budget` : '';
  };
  for (const [key, spec] of Object.entries(YARD_LOOK_FIELDS[part])) {
    const row = document.createElement('div'), caption = document.createElement(spec.kind === 'choice' ? 'span' : 'label'), value = document.createElement('output');
    row.className = 'editor-yard-look-row'; caption.textContent = spec.label; row.append(caption, value); section.append(row);
    const entry = {spec, row, value}; controls.set(key, entry);
    if (key === 'density') section.append(statsNote);
    // Slots render plain text in read-only mode; these cards do the same.
    if (!canEdit()) {
      if (key === 'density') row.append(budgetNote);
      continue;
    }
    if (spec.kind === 'choice') {
      row.setAttribute('role', 'group'); row.setAttribute('aria-label', `${titleCase(part)} ${spec.label}`);
      const choices = document.createElement('div'); choices.className = 'editor-material-actions'; row.append(choices);
      entry.choices = spec.choices.map(type => ({type, node: button(spec.labels?.[type] || titleCase(type), choices,
        () => enabled(key) && save({type}), key)}));
      continue;
    }
    const input = document.createElement('input'); input.name = `${part}_${key}`;
    input.id = `yard-look-control-${++nextControl}`; caption.setAttribute('for', input.id);
    input.setAttribute('aria-label', `${titleCase(part)} ${spec.label}`);
    input.type = {number:'range', int:'number', color:'color', bool:'checkbox'}[spec.kind];
    if ('min' in spec) { input.min = spec.min; input.max = spec.max; input.step = spec.step || 1; }
    entry.input = input; row.append(input);
    if (key === 'density') row.append(budgetNote);
    const read = () => spec.kind === 'bool' ? input.checked : spec.kind === 'color' ? input.value : Number(input.value);
    listen(input, 'input', () => {
      if (!enabled(key)) return;
      if (spec.kind === 'int' && input.value.trim() === '') { drafts.delete(key); return; }
      const next = read(); drafts.set(key, next); value.textContent = displayValue(part, key, spec, next);
      if (key === 'seed' || key === 'density') return;
      const result = applyLocal(getPlan(), operation(valuesFor(key, next)));
      if (result) { previewed = true; previewYardLook(result.plan); }
    });
    listen(input, 'change', () => {
      if (!enabled(key)) { restorePreview(); return; }
      // An empty seed is not an instruction to reset its value to zero.
      if (spec.kind === 'int' && input.value.trim() === '') { drafts.delete(key); refresh(); return; }
      return save(valuesFor(key, read()));
    });
    const cancel = () => { drafts.clear(); restorePreview(); refresh(); };
    listen(input, 'keydown', event => { if (event.key === 'Escape') cancel(); });
    listen(input, 'pointercancel', cancel);
    if (key === 'seed') button('New seed', row, () => {
      if (!enabled(key)) return;
      const current = resolvedLook(part, getPlan()?.site?.look?.[part]).seed;
      return save({seed: (current + 1 + Math.floor(Math.random() * spec.max)) % (spec.max + 1)});
    }, key);
  }
  if (canEdit()) button('Reset', section, () => save({}, true), 'reset');
  function refresh() {
    // A disabled native control will not emit change after a drag. Cancel the
    // draft here when a timeline/auth transition removes edit permission.
    if (!canEdit()) { drafts.clear(); restorePreview(); }
    const look = {...resolvedLook(part, getPlan()?.site?.look?.[part]), ...Object.fromEntries(drafts)};
    lowNote.hidden = !low();
    updateStats();
    for (const [key, entry] of controls) {
      const {spec, input, value, choices} = entry;
      value.textContent = displayValue(part, key, spec, look[key]);
      if (input) {
        input.disabled = !enabled(key);
        if (spec.kind === 'bool') input.checked = look[key];
        else if (!(spec.kind === 'int' && document.activeElement === input && input.value.trim() === ''))
          input.value = spec.kind === 'color' ? look[key] || getSlotColor() : String(look[key]);
      }
      for (const choice of choices || []) choice.node.setAttribute('aria-pressed', String(choice.type === look[key]));
    }
    for (const {node, key} of buttons) node.disabled = key === 'reset' ? !editable() : !enabled(key);
  }
  // The material slots learn catalogue colours asynchronously. An unset look
  // follows that same colour as soon as the slots receive the catalogue.
  listen(document, 'chf-material-catalogue', refresh);
  const timer = part === 'lawn' ? setInterval(updateStats, 500) : null;
  ownSlot?.({ refresh, dispose() { restorePreview(); disposed = true; events.abort(); if (timer !== null) clearInterval(timer); } });
  refresh();
  return section;
}
