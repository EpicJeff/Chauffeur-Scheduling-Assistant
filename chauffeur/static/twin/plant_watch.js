import { base } from './twin_library.js';
import { setPlantSpecies } from './plant_species.js';
import { shareServerStream } from './server_stream.js';

export function watchPlantSpecies(view, { api = (path, init) => fetch(base() + path, init), stream = true } = {}) {
  const halt = new AbortController();
  view.plantSpecies = {}; setPlantSpecies({});
  let initial = true, revision = null, busy = null, rerun = false, timer = null, warned = false;
  const stopStream = stream ? shareServerStream() : () => {};
  function stop() {
    halt.abort(); clearInterval(timer); stopStream();
  }
  async function read(first) {
    let signal = halt.signal, deadline = null, relay = null, abort = null;
    const timeout = first ? 3000 : 15000;
    if (AbortSignal.any && AbortSignal.timeout) {
      signal = AbortSignal.any([halt.signal, AbortSignal.timeout(timeout)]);
    } else {
      const limit = new AbortController();
      relay = () => limit.abort(halt.signal.reason);
      halt.signal.addEventListener('abort', relay, { once: true });
      deadline = setTimeout(() => limit.abort(new DOMException('Plant species read timed out', 'TimeoutError')), timeout);
      signal = limit.signal;
    }
    try {
      // Race the whole read, including the body, even for transports that do
      // not settle their promise on abort. Every read has a finite deadline.
      return await Promise.race([
        (async () => {
          const response = await api('api/house/twin/plants', { signal });
          return { response, catalogue: response.ok ? await response.json() : null };
        })(),
        new Promise((_, reject) => {
          abort = () => reject(signal.reason);
          if (signal.aborted) abort();
          else signal.addEventListener('abort', abort, { once: true });
        }),
      ]);
    } finally {
      clearTimeout(deadline);
      if (relay) halt.signal.removeEventListener('abort', relay);
      if (abort) signal.removeEventListener('abort', abort);
    }
  }
  function check() {
    if (halt.signal.aborted) return Promise.resolve();
    if (busy) { rerun = true; return busy; }
    busy = (async () => {
      let response, catalogue;
      try {
        ({ response, catalogue } = await read(initial));
      } catch (error) {
        if (initial && !warned && !halt.signal.aborted && error?.name === 'TimeoutError') {
          warned = true; console.warn('Plant species initial read timed out; using kit presets until a retry succeeds.');
        }
        // Fetch's TypeError is the browser's offline/network-failure response.
        if (!halt.signal.aborted && error?.name !== 'TimeoutError' && !(error instanceof TypeError)) console.error('Plant species read failed:', error);
        return;
      }
      if (halt.signal.aborted) return;
      if (response.status === 401 || response.status === 403) { stop(); return; }
      if (!response.ok) { console.error('Plant species read failed: HTTP', response.status); return; }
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
  document.addEventListener('chf-plant-species', check, { signal: halt.signal });
  timer = setInterval(check, 60000);
  const ready = check();
  return { check, stop, ready };
}
