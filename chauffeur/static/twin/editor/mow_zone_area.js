import { withDraft } from '../draft_mode.js';
// Both Properties card paths use this picker. Responses belong to the mower
// selected when the request began; disposal or a later choice invalidates them.
export function drawMowZoneArea(host, {getRecord, canEdit, queue, save, report, onSaved = () => {}}) {
  const section = document.createElement('section'); host.append(section);
  let generation = 0, stopped = false, signature = null;
  async function refresh() {
    const piece = getRecord()?.piece;
    const key = JSON.stringify([piece?.id, piece?.mower, piece?.area, canEdit()]);
    if (signature === key || stopped) return;
    signature = key;
    const current = ++generation, mower = piece?.mower;
    section.replaceChildren();
    const note = document.createElement('p'); section.append(note);
    if (!mower) { note.textContent = 'Choose a mower to link a map area.'; return; }
    note.textContent = 'Loading mower areas...';
    try {
      const response = await fetch((window.chfBase ?? '../') + withDraft('api/house/twin/mowers/' + encodeURIComponent(mower) + '/areas'));
      const result = await response.json();
      if (stopped || current !== generation || getRecord()?.piece.mower !== mower) return;
      if (!response.ok) throw new Error(result.detail || 'Could not load mower areas.');
      if (!result.supported) { note.textContent = result.reason || "This mower's integration can't start by area."; return; }
      note.textContent = '';
      const label = document.createElement('label'); label.textContent = 'Area';
      const input = document.createElement('select'); input.setAttribute('aria-label', 'Area'); input.disabled = !canEdit();
      const areas = [['', 'None'], ...(result.areas || []).map(a => [a.key, a.name])];
      // Keep an unavailable saved key visible and allow clearing it.
      if (piece.area && !areas.some(([key]) => key === piece.area)) areas.push([piece.area, 'Saved area (unavailable)']);
      for (const [value, text] of areas) { const option = document.createElement('option'); option.value = value; option.textContent = text; input.append(option); }
      input.value = piece.area || '';
      input.addEventListener('change', () => {
        const area = input.value || null;
        Promise.resolve(queue(async () => {
          if (stopped || !canEdit() || getRecord()?.piece.mower !== mower) return;
          await save({area});
        })).catch(report).finally(onSaved);
      });
      label.append(input); section.append(label);
    } catch (error) {
      if (!stopped && current === generation) note.textContent = error.message || 'Could not load mower areas.';
    }
  }
  refresh();
  return {refresh, dispose() {stopped = true; generation++;}};
}
