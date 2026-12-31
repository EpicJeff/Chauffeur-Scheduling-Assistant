const KEY = 'chf.editor.lighting';
const defaultChoices = ['day', 'night', 'now', 'live'];

// Device-only viewport preference; it never changes the household's settings.
export function mountLighting(view, host, { storage, signal, preview, choices = defaultChoices } = {}) {
  let choice = 'day';
  try {
    storage ??= globalThis.localStorage;
    const saved = storage?.getItem(KEY); if (choices.includes(saved)) choice = saved;
  } catch { /* Private storage. */ }
  function select(value) {
    if (!choices.includes(value)) return;
    choice = value;
    view.setLiveWeather?.(value === 'live');
    view.setTime(value === 'live' ? 'now' : value);
    try { storage?.setItem(KEY, choice); } catch { /* Still usable without storage. */ }
    host.querySelectorAll('[data-editor-lighting]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.editorLighting === choice));
    });
  }
  host.addEventListener('click', event => {
    if (event.target.closest('[data-editor-preview-all]')) { preview?.all(!preview.isAll()); return; }
    const button = event.target.closest('[data-editor-lighting]');
    if (button) select(button.dataset.editorLighting);
  }, { signal });
  const syncPreview = () => host.querySelector('[data-editor-preview-all]')?.setAttribute('aria-pressed', String(preview?.isAll() || false));
  const unsubscribe = preview?.onChange(syncPreview);
  signal?.addEventListener('abort', () => unsubscribe?.(), { once: true });
  syncPreview();
  select(choice);
  return { select, choice: () => choice };
}
