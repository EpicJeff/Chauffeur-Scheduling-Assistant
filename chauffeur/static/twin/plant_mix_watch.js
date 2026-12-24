import { base } from './twin_library.js';
import { setPlantMixes, plantMixMap } from './plant_mixes.js';
import { shareServerStream } from './server_stream.js';
import { readPlantCatalogue, readRequiredPlants } from './plant_catalogue_read.js';

export function watchPlantMixes(view, { api = (path, init) => fetch(base() + path, init), stream = true, required } = {}) {
  const halt = new AbortController();
  view.plantMixes = {}; setPlantMixes({});
  let initial = true, revision = null, busy = null, rerun = false, timer = null, warned = false;
  const stopStream = stream ? shareServerStream() : () => {};
  function stop() {
    halt.abort(required?.reason); clearInterval(timer); stopStream();
  }
  const read = timeout => readPlantCatalogue(api, 'api/house/twin/plant-mixes', halt.signal, timeout, 'Plant mixes');
  async function clear() {
    const had = Object.keys(plantMixMap()).length;
    view.plantMixes = {}; setPlantMixes({}); revision = null;
    if (had && !initial) { await view.refreshPlants(); document.dispatchEvent(new CustomEvent('chf-plant-mixes-changed')); }
  }
  function check() {
    if (halt.signal.aborted) return initial && required ? Promise.reject(halt.signal.reason) : Promise.resolve();
    if (busy) { rerun = true; return busy; }
    busy = (async () => {
      let response, catalogue;
      try {
        ({ response, catalogue } = initial && required
          ? await readRequiredPlants(read, halt.signal, catalogue => catalogue?.mixes && typeof catalogue.mixes === 'object' && !Array.isArray(catalogue.mixes))
          : await read(initial ? 3000 : 15000));
      } catch (error) {
        if (initial && required) throw error;
        if (initial && !warned && !halt.signal.aborted && error?.name === 'TimeoutError') {
          warned = true; console.warn('Plant mixes initial read timed out; bed plants are hidden until a retry succeeds.');
        }
        // Fetch's TypeError is the browser's offline/network-failure response.
        if (!halt.signal.aborted && error?.name !== 'TimeoutError' && !(error instanceof TypeError)) console.error('Plant mixes read failed:', error);
        if (!halt.signal.aborted) await clear();
        return;
      }
      if (halt.signal.aborted) return;
      if (response.status === 401 || response.status === 403) { await clear(); stop(); return; }
      if (!response.ok) { console.error('Plant mixes read failed: HTTP', response.status); await clear(); return; }
      if (!catalogue?.mixes || typeof catalogue.mixes !== 'object' || Array.isArray(catalogue.mixes)) { await clear(); return; }
      if (catalogue.revision === revision) return;
      setPlantMixes(catalogue.mixes || {});
      view.plantMixes = plantMixMap();
      if (!initial) {
        await view.refreshPlants();
        if (halt.signal.aborted) return;
      }
      revision = catalogue.revision;
      document.dispatchEvent(new CustomEvent('chf-plant-mixes-changed'));
    })().catch(async error => {
      if (initial && required) { stop(); throw error; }
      if (!halt.signal.aborted) console.error('Plant mixes refresh failed:', error);
      if (!halt.signal.aborted) await clear().catch(() => {});
    }).finally(() => {
      initial = false;
      busy = null;
      // A queued read must never extend the initial build's deadline.
      if (rerun && !halt.signal.aborted) { rerun = false; check(); }
    });
    return busy;
  }
  window.addEventListener('focus', check, { signal: halt.signal });
  document.addEventListener('chf-server-update', check, { signal: halt.signal });
  // Picker reads remain parent-only; they signal a fresh viewer-safe read.
  document.addEventListener('chf-plant-mixes', check, { signal: halt.signal });
  timer = setInterval(check, 60000);
  if (required?.aborted) stop();
  else required?.addEventListener('abort', stop, { signal: halt.signal, once: true });
  const ready = check();
  return { check, stop, ready };
}
