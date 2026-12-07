import { editorInputBlocked } from './camera_controls.js';

const KEY = 'chf.editor.gameView';

// Device preference only. Selection and the active editor tool are retained.
export function mountGameView(view, host, { storage, signal } = {}) {
  const shell = host.closest('.editor-shell') || host;
  let choice = false;
  try {
    storage ??= globalThis.localStorage;
    choice = storage?.getItem(KEY) === 'true';
  } catch { /* Private storage. */ }
  function select(on) {
    choice = view.setGameView(!!on);
    shell.classList.toggle('editor-game-view', choice);
    host.querySelectorAll('[data-editor-game-view]').forEach(button => {
      button.setAttribute('aria-pressed', String(choice));
    });
    try { storage?.setItem(KEY, String(choice)); } catch { /* Still usable without storage. */ }
    view.render?.();
    return choice;
  }
  host.addEventListener('click', event => {
    if (event.target.closest('[data-editor-game-view]')) select(!view.gameView());
  }, { signal });
  window.addEventListener('keydown', event => {
    if (event.code !== 'KeyG' || event.defaultPrevented || event.repeat
      || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey
      || view.controls?.enabled === false || editorInputBlocked(event.target) || editorInputBlocked()) return;
    event.preventDefault(); event.stopImmediatePropagation(); select(!view.gameView());
  }, { signal });
  select(choice);
  return { select, choice: () => choice };
}
