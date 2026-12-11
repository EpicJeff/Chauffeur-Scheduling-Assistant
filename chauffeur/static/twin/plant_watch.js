import { base } from './twin_library.js';
import { setPlantSpecies } from './plant_species.js';

export function watchPlantSpecies(view, { api = (path, init) => fetch(base() + path, init) } = {}) {
  const halt = new AbortController();
  view.plantSpecies = {}; setPlantSpecies({});
  let initial = true, revision = null, busy = null, rerun = false, stream = null, channel = null, debounce = null, timer = null;
  function stop() {
    halt.abort(); clearInterval(timer); clearTimeout(debounce); stream?.close(); channel?.close();
  }
  function check() {
    if (halt.signal.aborted) return Promise.resolve();
    if (busy) { rerun = true; return busy; }
    busy = (async () => {
      let response;
      try {
        response = await api('api/house/twin/plants', { signal: halt.signal });
      } catch (error) {
        // Fetch's TypeError is the browser's offline/network-failure response.
        if (!halt.signal.aborted && !(error instanceof TypeError)) console.error('Plant species read failed:', error);
        return;
      }
      if (halt.signal.aborted) return;
      if (response.status === 401 || response.status === 403) { stop(); return; }
      if (!response.ok) { console.error('Plant species read failed: HTTP', response.status); return; }
      const catalogue = await response.json();
      if (catalogue.revision === revision) return;
      view.plantSpecies = catalogue.species || {};
      setPlantSpecies(view.plantSpecies);
      if (!initial) {
        await view.refreshPlants();
        if (halt.signal.aborted) return;
      }
      revision = catalogue.revision;
      document.dispatchEvent(new CustomEvent('chf-plant-species-changed'));
    })().catch(error => {
      if (!halt.signal.aborted) console.error('Plant species refresh failed:', error);
    }).finally(async () => {
      initial = false;
      busy = null;
      if (rerun && !halt.signal.aborted) { rerun = false; await check(); }
    });
    return busy;
  }
  window.addEventListener('focus', check, { signal: halt.signal });
  document.addEventListener('chf-server-update', check, { signal: halt.signal });
  // Picker reads remain parent-only; they signal a fresh viewer-safe read.
  document.addEventListener('chf-plant-species', check, { signal: halt.signal });
  // Nav already forwards this stream on panels. Other viewers share one debounced
  // subscription with exactly the same 1.5 s burst window as nav.
  if (new URLSearchParams(location.search).get('panel') !== 'true' && typeof EventSource === 'function') {
    const pushed = () => {
      if (halt.signal.aborted) return;
      clearTimeout(debounce); debounce = setTimeout(check, 1500);
    };
    const open = () => {
      if (halt.signal.aborted) return;
      try {
        const url = base() + 'api/stream';
        stream = new EventSource(window.chfAuthUrl ? window.chfAuthUrl(url) : url);
        stream.onmessage = event => {
          if (event.data !== 'update' || halt.signal.aborted) return;
          pushed();
          try { channel?.postMessage('update'); } catch { /* closed while stopping */ }
        };
      } catch (error) { console.error('Plant species update stream failed:', error); }
    };
    // A browser allows six connections per host and each twin tab already holds two
    // streams. One tab holds this one and tells the others; when it closes, the next
    // tab takes over.
    if (typeof BroadcastChannel === 'function' && globalThis.navigator?.locks?.request) {
      channel = new BroadcastChannel('chf-plant-stream');
      channel.onmessage = pushed;
      navigator.locks.request('chf-plant-stream', { signal: halt.signal }, () => {
        open();
        return new Promise(resolve => {
          if (halt.signal.aborted) resolve();
          else halt.signal.addEventListener('abort', resolve, { once: true });
        });
      }).catch(error => {
        if (!halt.signal.aborted) console.error('Plant species update stream failed:', error);
      });
    } else open();
  }
  timer = setInterval(check, 60000);
  const ready = check();
  return { check, stop, ready };
}
