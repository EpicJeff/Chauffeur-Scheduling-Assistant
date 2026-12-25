import { withDraft } from './draft_mode.js';
import { base } from './twin_library.js';
import { shareServerStream } from './server_stream.js';

export function watchTwinPlan(view, {
  api = (path, init) => fetch(base() + path, init),
  getPlan = () => view.plan,
  revision = null,
  apply = null,
  timeout = 15000,
  neighbourhoodOnly = false,
} = {}) {
  const halt = new AbortController();
  let known = revision, busy = null, rerun = false, timer = null;
  const probe = new URLSearchParams(location.search).get('probe') === '1';
  const stopStream = probe ? () => {} : shareServerStream();
  function stop() { halt.abort(); clearInterval(timer); stopStream(); }
  async function read(path) {
    let signal, deadline = null, onHalt = null;
    if (typeof AbortSignal.any === 'function' && typeof AbortSignal.timeout === 'function') {
      signal = AbortSignal.any([halt.signal, AbortSignal.timeout(timeout)]);
    } else {
      const request = new AbortController();
      signal = request.signal;
      onHalt = () => request.abort(halt.signal.reason);
      if (halt.signal.aborted) onHalt();
      else halt.signal.addEventListener('abort', onHalt, { once: true });
      deadline = setTimeout(() => request.abort(new DOMException('House refresh timed out', 'TimeoutError')), timeout);
    }
    const networkError = error => Object.assign(new Error('House refresh network failure', { cause: error }), { network: true });
    try {
      let response;
      try { response = await api(path, { signal }); }
      catch (error) {
        if (halt.signal.aborted || error?.name === 'AbortError' && !signal.aborted) throw error;
        throw networkError(error);
      }
      if (response.status === 401 || response.status === 403) { stop(); return null; }
      if (!response.ok) throw new Error(`House refresh failed: HTTP ${response.status}`);
      return await response.json();
    } catch (error) {
      if (signal.aborted && !halt.signal.aborted && !error?.network) throw networkError(error);
      throw error;
    } finally {
      clearTimeout(deadline);
      if (onHalt) halt.signal.removeEventListener('abort', onHalt);
    }
  }
  async function refresh() {
    const next = await read(withDraft('api/house/twin/revision'));
    if (!next || halt.signal.aborted || document.hidden || rerun) return;
    // Unseeded watchers assume the mounted map is current. Seed its revision
    // before a full house refresh to avoid a second fetch of that snapshot.
    const neighbourhoodChanged = !!known && next.neighbourhood !== known.neighbourhood;
    if(neighbourhoodOnly) {
      if(known && neighbourhoodChanged)view.reloadNeighbourhood?.();
      known=next;return;
    }
    const roundChanged = !known || next.round !== known.round;
    const bakeChanged = !known || next.bake !== known.bake;
    const kitChanged = !known || next.kit_id !== known.kit_id;
    const looksChanged = !!known && next.looks !== known.looks;
    if (!roundChanged && !bakeChanged && !kitChanged && next.site === known.site && next.stage === known.stage) {
      if(neighbourhoodChanged)view.reloadNeighbourhood?.();
      if (looksChanged || view.lookReadIncomplete) await view.refreshLooks?.({refresh:looksChanged,retry:!looksChanged});
      known=next;return;
    }
    const snapshot = await read(withDraft('api/house/twin'));
    if (!snapshot || halt.signal.aborted || document.hidden || rerun) return;
    const kit = kitChanged ? await read('api/house/twin/kit/' + encodeURIComponent(snapshot.kit_id)) : null;
    if (halt.signal.aborted || document.hidden || rerun) return;
    // Bake freshness is sampled during rebuild, so publish the saved metadata first.
    const previous = { round: view.round, lighting: view.lighting };
    view.round = snapshot.round; view.lighting = snapshot.lighting ?? null;
    try {
      if (apply) await apply(snapshot, { kit, roundChanged, kitChanged, bakeChanged });
      else {
        if (kit) view.setKit(kit);
        view.setSite?.(snapshot.site);
        const rebuild = roundChanged || kitChanged || !getPlan() || !view.setSite || !view.setStage;
        await view.setStage?.(snapshot.stage, { rebuild: !rebuild });
        if (rebuild) await view.rebuild(snapshot.plan || { buildings: [], site: {} }, { yardLater: true });
        else if (bakeChanged) await view.bake?.refresh?.();
      }
      if (looksChanged || view.lookReadIncomplete) await view.refreshLooks?.({refresh:looksChanged,retry:!looksChanged});
    } catch (error) {
      Object.assign(view, previous);
      if (!error?.network && error?.name !== 'AbortError' && !halt.signal.aborted) known = next;
      throw error;
    }
    known = { ...next, round: snapshot.round, kit_id: snapshot.kit_id };
    if(neighbourhoodChanged)view.reloadNeighbourhood?.();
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
          if (!halt.signal.aborted && !error?.network && error?.name !== 'AbortError') console.error('House plan refresh failed:', error);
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
