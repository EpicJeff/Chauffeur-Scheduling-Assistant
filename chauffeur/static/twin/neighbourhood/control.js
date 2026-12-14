import { registerModeControl } from '../live/modes.js';

// Viewer and editor share one device switch, including its pending state.
export function mountNeighbourhoodControl(view, {editor = false} = {}) {
  let control = null, button;
  function paint() {
    if (!button) return;
    button.disabled = view.neighbourhoodBusy;
    button.setAttribute('aria-busy', String(view.neighbourhoodBusy));
    button.setAttribute('aria-pressed', String(view.neighbourhoodEnabled));
    if (editor) button.textContent = view.neighbourhoodBusy
      ? view.neighbourhoodEnabled ? 'Turning on…' : 'Turning off…'
      : view.neighbourhoodEnabled ? 'On' : 'Off';
    control?.update();
  }
  async function toggle() {
    if (view.neighbourhoodBusy) return;
    try { await view.setNeighbourhoodEnabled(!view.neighbourhoodEnabled); }
    catch (error) { globalThis.window?.showGlobalAlert?.(error.message || 'Could not change the neighbourhood.', 'error'); }
  }
  if (editor) {
    button = document.querySelector('[data-editor-neighbourhood]');
    if (!button) return null;
    button.addEventListener('click', toggle);
  } else {
    control = registerModeControl(view, {id: 'neighbourhood', label: 'Neighbourhood', icon: 'house',
      pressed: () => view.neighbourhoodEnabled, toggle,
      key: () => ({note: 'Shows the streets and houses around yours.'})});
    if (!control) return null;
    button = control.button;
  }
  const unsubscribe = view.subscribeNeighbourhood(paint);
  paint();
  return {stop() { unsubscribe(); if (control) control.stop(); else button.removeEventListener('click', toggle); }};
}
