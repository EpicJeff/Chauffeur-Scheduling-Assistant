import { base } from './twin_library.js';
import { shareServerStream } from './server_stream.js';

export function watchTwinPlan(view, {
  api = (path, init) => fetch(base() + path, init),
  getPlan = () => view.plan,
  revision = null,
  apply = null,
} = {}) {
  const halt = new AbortController();
  let known = revision, busy = null, rerun = false, timer = null;
  const probe = new URLSearchParams(location.search).get('probe') === '1';
  const stopStream = probe ? () => {} : shareServerStream();
  function stop() { halt.abort(); clearInterval(timer); stopStream(); }
  async function read(path) {
    const response = await api(path, { signal: halt.signal });
    if (response.status === 401 || response.status === 403) { stop(); return null; }
    if (!response.ok) throw new Error(`House refresh failed: HTTP ${response.status}`);
    return response.json();
  }
  async function refresh() {
    const next = await read('api/house/twin/revision');
    if (!next || halt.signal.aborted || document.hidden || rerun) return;
    const roundChanged = !known || next.round !== known.round;
    const kitChanged = !known || next.kit_id !== known.kit_id;
    if (!roundChanged && !kitChanged && next.site === known.site && next.stage === known.stage) return;
    const snapshot = await read('api/house/twin');
    if (!snapshot || halt.signal.aborted || document.hidden || rerun) return;
    const kit = kitChanged ? await read('api/house/twin/kit/' + encodeURIComponent(snapshot.kit_id)) : null;
    if (halt.signal.aborted || document.hidden || rerun) return;
    // Bake freshness is sampled during rebuild, so publish the saved metadata first.
    const previous = { round: view.round, lighting: view.lighting };
    view.round = snapshot.round; view.lighting = snapshot.lighting ?? null;
    try {
      if (apply) await apply(snapshot, { kit, roundChanged, kitChanged });
      else {
        if (kit) view.setKit(kit);
        view.setSite?.(snapshot.site);
        const rebuild = roundChanged || kitChanged || !getPlan() || !view.setSite || !view.setStage;
        await view.setStage?.(snapshot.stage, { rebuild: !rebuild });
        if (rebuild) await view.rebuild(snapshot.plan || { buildings: [], site: {} }, { yardLater: true });
      }
    } catch (error) {
      Object.assign(view, previous);
      throw error;
    }
    known = { ...next, round: snapshot.round, kit_id: snapshot.kit_id };
    // A write between the revision and body reads needs one more cheap check.
    if (snapshot.round !== next.round || snapshot.kit_id !== next.kit_id) rerun = true;
  }
  function check() {
    if (probe || halt.signal.aborted || document.hidden) return Promise.resolve();
    if (busy) { rerun = true; return busy; }
    busy = (async () => {
      do {
        rerun = false;
        try { await refresh(); }
        catch (error) {
          if (!halt.signal.aborted && !(error instanceof TypeError)) console.error('House plan refresh failed:', error);
        }
      } while (rerun && !halt.signal.aborted && !document.hidden);
    })().finally(() => { busy = null; });
    return busy;
  }
  if (!probe) {
    document.addEventListener('chf-twin-update', check, { signal: halt.signal });
    window.addEventListener('focus', check, { signal: halt.signal });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) check(); }, { signal: halt.signal });
    timer = setInterval(check, 60000);
    check();
  }
  return { check, stop };
}
