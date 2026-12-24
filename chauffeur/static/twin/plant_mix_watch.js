import { base } from './twin_library.js';
import { setPlantMixes, plantMixMap } from './plant_mixes.js';
import { shareServerStream } from './server_stream.js';
import { plantCatalogueValidator, readPlantCatalogue, readRequiredPlants } from './plant_catalogue_read.js';

export function watchPlantMixes(view, { api = (path, init) => fetch(base() + path, init), stream = true, required } = {}) {
  const halt = new AbortController();
  view.plantMixes = {}; setPlantMixes({});
  let initial = true, revision = null, busy = null, rerun = false, timer = null, warned = false;
  let needsRefresh = false;
  const stopStream = stream && !required ? shareServerStream() : () => {};
  function stop() {
    if (halt.signal.aborted) return;
    halt.abort(required?.reason); clearInterval(timer); stopStream();
  }
  const read = timeout => readPlantCatalogue(api, 'api/house/twin/plant-mixes', halt.signal, timeout, 'Plant mixes');
  const valid = plantCatalogueValidator('mixes', 'Plant mixes');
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
          ? await readRequiredPlants(read, halt.signal, valid)
          : await read(initial ? 3000 : 15000));
      } catch (error) {
        if (initial && required) throw error;
        if (initial && !warned && !halt.signal.aborted && error?.name === 'TimeoutError') {
          warned = true; console.warn('Plant mixes initial read timed out; bed plants are hidden until a retry succeeds.');
        }
        // Fetch's TypeError is the browser's offline/network-failure response.
        if (!halt.signal.aborted && error?.name !== 'TimeoutError' && !(error instanceof TypeError)) console.error('Plant mixes read failed:', error);
        return;
      }
      if (halt.signal.aborted) return;
      if (response.status === 401 || response.status === 403) {
        try { await clear(); } finally { stop(); }
        return;
      }
      if (!response.ok) { console.error('Plant mixes read failed: HTTP', response.status); return; }
      if (!valid(catalogue, response.status) || !needsRefresh && catalogue.revision === revision) return;
      if (catalogue.revision !== revision) {
        setPlantMixes(catalogue.mixes);
        view.plantMixes = plantMixMap();
        revision = catalogue.revision;
        needsRefresh = !initial;
      }
      if (needsRefresh) {
        await view.refreshPlants();
        if (halt.signal.aborted) return;
        needsRefresh = false;
      }
      document.dispatchEvent(new CustomEvent('chf-plant-mixes-changed'));
      if (required) stop();
    })().catch(error => {
      if (initial && required) { stop(); throw error; }
      if (!halt.signal.aborted) console.error('Plant mixes refresh failed:', error);
    }).finally(() => {
      initial = false;
      busy = null;
      // A queued read must never extend the initial build's deadline.
      if (rerun && !halt.signal.aborted) { rerun = false; check(); }
    });
    return busy;
  }
  if (!required) {
    window.addEventListener('focus', check, { signal: halt.signal });
    document.addEventListener('chf-server-update', check, { signal: halt.signal });
    // Picker reads remain parent-only; they signal a fresh viewer-safe read.
    document.addEventListener('chf-plant-mixes', check, { signal: halt.signal });
    timer = setInterval(check, 60000);
  }
  if (required?.aborted) stop();
  else required?.addEventListener('abort', stop, { signal: halt.signal, once: true });
  const ready = check();
  return { check, stop, ready };
}
