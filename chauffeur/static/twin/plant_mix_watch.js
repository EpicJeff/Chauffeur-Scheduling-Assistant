import { base } from './twin_library.js';
import { setPlantMixes, plantMixMap } from './plant_mixes.js';
import { shareServerStream } from './server_stream.js';

export function watchPlantMixes(view, { api = (path, init) => fetch(base() + path, init), stream = true } = {}) {
  const halt = new AbortController();
  view.plantMixes = {}; setPlantMixes({});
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
      deadline = setTimeout(() => limit.abort(new DOMException('Plant mixes read timed out', 'TimeoutError')), timeout);
      signal = limit.signal;
    }
    try {
      // Race the whole read, including the body, even for transports that do
      // not settle their promise on abort. Every read has a finite deadline.
      return await Promise.race([
        (async () => {
          const response = await api('api/house/twin/plant-mixes', { signal });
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
  async function clear() {
    const had = Object.keys(plantMixMap()).length;
    view.plantMixes = {}; setPlantMixes({}); revision = null;
    if (had && !initial) { await view.refreshPlants(); document.dispatchEvent(new CustomEvent('chf-plant-mixes-changed')); }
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
  const ready = check();
  return { check, stop, ready };
}
