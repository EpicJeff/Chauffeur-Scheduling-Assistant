import { VIEW_MODES } from '../view_modes.js';

const KEY = 'chf.editor.viewMode';
const LIGHTING_KEY = 'chf.editor.lighting';

// Device-only viewport preference; it never changes the household's settings.
export function mountViewMode(view, host, { storage, signal } = {}) {
  let choice = 'lit';
  try {
    storage ??= globalThis.localStorage;
    if (storage?.getItem(LIGHTING_KEY) === 'unlit') {
      choice = 'unlit';
      storage.setItem(KEY, 'unlit');
      storage.setItem(LIGHTING_KEY, 'day');
    } else {
      const saved = storage?.getItem(KEY);
      if (VIEW_MODES.includes(saved)) choice = saved;
    }
  } catch { /* Private storage. */ }
  function select(value) {
    if (!VIEW_MODES.includes(value)) return;
    choice = value;
    view.setViewMode(choice);
    try { storage?.setItem(KEY, choice); } catch { /* Still usable without storage. */ }
    host.querySelectorAll('[data-editor-mode]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.editorMode === choice));
    });
  }
  host.addEventListener('click', event => {
    const button = event.target.closest('[data-editor-mode]');
    if (button) select(button.dataset.editorMode);
  }, { signal });
  select(choice);
  return { select, choice: () => choice };
}
