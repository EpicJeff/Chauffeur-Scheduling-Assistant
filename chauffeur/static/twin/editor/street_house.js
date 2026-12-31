import { saveStreetHouse } from './street_save.js';

// Stands in for the Argyle panel: every method createPanel offers, with its
// messages in the status bar, because the drawing tools explain themselves there.
export function quietPanel(say) {
  const nothing = () => {};
  return { message: text => { if (text) say(text); }, say: nothing, replies: nothing, checks: nothing,
    clearSelection: nothing, focusSelection: nothing, readOnly: nothing, dispose: nothing, events: nothing, reset: nothing };
}

// Only this module knows the workspace address and its household escape route.
export async function openStreetHouse() {
  const id = document.body.dataset.streetHouse;
  if (!id) return null;
  const workspace = new URL(window.chfBase ?? '../', location.href);
  const household = new URL('../../../', workspace);
  const street = { id, name: document.body.dataset.streetHouseName,
    back: new URL('house', household).href,
    url: new URL(`api/house/street-houses/${encodeURIComponent(id)}`, household).href, visibilityHouse: `street:${id}`,
    visibilityKey: `chauffeur.editor.street.${id}.visibility.house` };
  street.open = async (from = 'work') => {
    const response = await window.fetch(street.url + '/open',
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ from }) });
    const data = JSON.parse(await response.text());
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not open the street house.');
    Object.assign(street, { opened: data.opened, round: data.round });
    return data;
  };
  street.panel = quietPanel;
  await street.open();
  return street;
}

export function mountStreetActions({ street, signal, blocked, busy, state, reload, clear, save = saveStreetHouse }) {
  const el = id => document.getElementById(id);
  let working = false;
  for (const id of ['street-save', 'street-back', 'street-reset']) el(id).disabled = false;
  const unavailable = () => working || blocked();
  async function run(work) {
    if (unavailable()) return;
    working = true; busy(true);
    for (const id of ['street-save', 'street-back', 'street-reset']) el(id).disabled = true;
    try { await work(); }
    catch (error) { el('street-status').textContent = ''; window.showGlobalAlert(error.message); }
    finally {
      working = false; busy(false);
      for (const id of ['street-save', 'street-back', 'street-reset']) el(id).disabled = false;
    }
  }
  const actions = {
    save: () => run(async () => {
      el('street-status').textContent = 'Saving to the street…';
      await save({ street, ...state() });
      el('street-status').textContent = 'Saved to the street';
    }),
    reset: () => run(async () => {
      const confirmed = await window.promptConfirm('Start again from the original?',
        'This replaces your working edits with the original plan. It cannot be undone.', 'Start again', 'Keep editing');
      if (!confirmed) return;
      await street.open('original');
      clear(); await reload();
      el('street-status').textContent = 'Opened the original';
    }),
  };
  el('street-save').addEventListener('click', actions.save, { signal });
  el('street-reset').addEventListener('click', actions.reset, { signal });
  el('street-back').addEventListener('click', () => { if (!working) location.href = street.back; }, { signal });
  return actions;
}
