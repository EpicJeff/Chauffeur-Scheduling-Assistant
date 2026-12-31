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
    back: new URL('house/twin', household).href,
    url: new URL(`api/house/street-houses/${encodeURIComponent(id)}`, household).href, visibilityHouse: `street:${id}`,
    visibilityKey: `chauffeur.editor.street.${id}.visibility.house` };
  const json = async (url, init={}) => {
    const response=await window.fetch(url,{cache:'no-store',...init});
    let data;
    try {data=JSON.parse(await response.text());}
    catch {throw Object.assign(new Error('The house could not answer. Check the connection and try again.'),{status:response.status});}
    if (!response.ok) throw Object.assign(new Error(typeof data.detail==='string'?data.detail:'The house could not answer. Try again.'),{status:response.status});
    return data;
  };
  street.open = async (from = 'work') => {
    const response = await window.fetch(street.url + '/open',
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ from }) });
    const data = JSON.parse(await response.text());
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not open the street house.');
    Object.assign(street, { opened: data.opened, template: data.template, round: data.round, generation: data.generation, from: data.from, saved: data.saved });
    return data;
  };
  street.hasCopy = async signal => {
    const rows=await json(new URL('api/house/street-houses',household).href,{signal});
    if (!Array.isArray(rows)) throw new Error('Could not read the street copies. Check the connection and save again.');
    const row=rows.find(row=>row.id===id);
    if (!row) throw new Error('This street plan could not be found. Keep your edits and try saving again.');
    return !!row.edited;
  };
  street.loadOriginal = signal => json(new URL(`../neighbourhood/templates/${encodeURIComponent(id)}.json`,import.meta.url).href,{signal});
  street.loadKit = async signal => {
    const kit=await json(new URL('api/house/twin/kit/modern_farmhouse',workspace).href,{signal});
    const manifest=await json(new URL('api/house/twin/materials/manifest',workspace).href,{signal});
    if (!manifest.entries || typeof manifest.entries!=='object' || Array.isArray(manifest.entries))
      throw new Error('Could not read the materials. Check the connection and save again.');
    return {...kit,manifest:manifest.entries};
  };
  street.readVersion = async signal => {
    const data = await json(new URL('api/house/editor/state', workspace).href, { signal });
    return { round: data.current_round, generation: data.generation };
  };
  street.readRound = async signal => (await street.readVersion(signal)).round;
  street.saveCopy = (body,signal) => json(street.url,{method:'PUT',signal,
    headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  street.panel = quietPanel;
  await street.open();
  return street;
}

export function mountStreetActions({ street, signal, blocked, busy, state, reload, clear, save = saveStreetHouse }) {
  const el = id => document.getElementById(id);
  let working = false;
  street.signal=signal;
  street.progress=text=>{if (!signal.aborted) el('street-status').textContent=text;};
  street.currentRound=()=>state().round;
  street.currentGeneration=()=>state().generation??street.generation;
  window.addEventListener('beforeunload',event=>{
    if (!working) return;
    event.preventDefault();event.returnValue='';
  },{signal});
  for (const id of ['street-save', 'street-back', 'street-reset']) el(id).disabled = false;
  const unavailable = () => working || blocked();
  async function run(work) {
    if (unavailable()) return;
    working = true; busy(true);
    for (const id of ['street-save', 'street-back', 'street-reset']) el(id).disabled = true;
    try { await work(); }
    catch (error) { if (!signal.aborted) { el('street-status').textContent = error.message; window.showGlobalAlert(error.message); } }
    finally {
      working = false;
      if (!signal.aborted) {
        busy(false);
        for (const id of ['street-save', 'street-back', 'street-reset']) el(id).disabled = false;
      }
    }
  }
  const actions = {
    save: () => run(async () => {
      el('street-status').textContent = 'Saving to the street…';
      const result=await save({ street, ...state() });
      if (!signal.aborted) el('street-status').textContent = result?.message || 'Saved to the street';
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
