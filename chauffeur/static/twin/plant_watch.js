import { base } from './twin_library.js';
import { setPlantSpecies } from './plant_species.js';
import { shareServerStream } from './server_stream.js';

export function watchPlantSpecies(view, { api = (path, init) => fetch(base() + path, init) } = {}) {
  const halt = new AbortController();
  view.plantSpecies = {}; setPlantSpecies({});
  let initial = true, revision = null, busy = null, rerun = false, timer = null;
  const stopStream = shareServerStream();
  function stop() {
    halt.abort(); clearInterval(timer); stopStream();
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
  timer = setInterval(check, 60000);
  const ready = check();
  return { check, stop, ready };
}
