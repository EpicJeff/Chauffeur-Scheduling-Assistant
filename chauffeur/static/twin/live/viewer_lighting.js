import {ProgramPriority} from '../program_queue.js';

const clock = {setTimer: (fn, ms) => setTimeout(fn, ms), clearTimer: id => clearTimeout(id)};
const LINK_LIMIT = 120000;
const BAKE_LIMIT = 90000;

function waitForPages(pages, signal) {
  if (signal.aborted) return Promise.resolve(false);
  if (!pages) return Promise.resolve(true);
  return new Promise((resolve, reject) => {
    const abort = () => resolve(false);
    signal.addEventListener('abort', abort, {once:true});
    pages.then(resolve, reject).finally(() => signal.removeEventListener('abort', abort));
  });
}

export function bakeLoadingStatus(host) {
  let strip = null;
  return pending => {
    if (!host) return;
    if (!pending) { strip?.remove(); strip = null; return; }
    if (strip) return;
    strip = host.ownerDocument.createElement('span');
    strip.id = 'twin-bake-status'; strip.setAttribute('role', 'status');
    strip.dataset.loading = '';
    strip.textContent = 'Loading baked lighting';
    host.append(strip);
  };
}

export function createBakeExpectation(expected, {status, lampsWhileLoading = false, setTimer = clock.setTimer, clearTimer = clock.clearTimer}) {
  let pending = expected, timer = null, pool = null, complete = false;
  let ownership = new AbortController(), stopped = false;
  function setPool(next) {
    ownership.abort(); ownership = new AbortController(); pool = next;
  }
  if (pending) status(true);
  function settle() {
    if (!pending) return false;
    pending = false;
    clearTimer(timer); timer = null;
    status(false);
    return true;
  }
  function waitAgain() {
    if (!pending) return;
    complete = false; clearTimer(timer); timer = setTimer(fallback, BAKE_LIMIT);
  }
  function fallback() { if (settle()) pool?.invalidate(); }
  return {
    pending: () => pending,
    // Low prepares its few real-time lamps quickly, so they light the rooms
    // until the bake replaces them. Other tiers wait for the bake.
    holdsLamps: () => pending && !lampsWhileLoading,
    fallback,
    // A stored bake is loading: each sign of progress gives it a full wait.
    found: waitAgain,
    // Every page is here. Only its shaders are left, and falling back would put
    // the real-time ones in front of them.
    arrived() { if (pending) { clearTimer(timer); timer = null; complete = true; } },
    timeChanged() { if (!pool) setPool(null); },
    mount(next) {
      setPool(next);
      if (pending && !complete && timer === null) timer = setTimer(fallback, BAKE_LIMIT);
      return () => { if (pool === next) setPool(null); };
    },
    async install(submit, commit, {signal, pagesReady} = {}) {
      try { while (!stopped && !signal?.aborted) {
        const owner = pool;
        const active = signal ? AbortSignal.any([signal, ownership.signal]) : ownership.signal;
        const adopt = () => { if (!active.aborted) { commit(); settle(); } };
        if (owner) {
          if (await owner.install(submit, adopt, active, pagesReady)) return;
        } else {
          await submit('hidden', {signal:active});
          const ready = await waitForPages(pagesReady, active);
          if (active.aborted) continue;
          if (ready) adopt();
          return;
        }
      } } finally { if (complete) waitAgain(); }
    },
    stop() { stopped = true; settle(); setPool(null); },
  };
}

// Only the transition changes what draws. Program submission temporarily uses
// another light set, then restores the displayed set before yielding to a frame.
export function createPoolWarmup({bake, compile, covered, caster, current, show,
  withSet = (_set, fn) => fn(),
  warn = error => console.warn('House lamp shaders did not finish warming:', error),
  alternate = () => ['point', 'spot'], afterFrames, queued = false,
  setTimer = clock.setTimer, clearTimer = clock.clearTimer}) {
  let wanted = false, stopped = false, installing = false, warned = false;
  let round = new AbortController(), patch = null;
  let requested = 'hidden', stopFrames = null, waitingFrames = false, framesReady = false;
  const jobs = new Map();
  const desired = () => wanted ? caster() : 'hidden';
  const bakeSet = () => wanted && current() !== 'hidden' ? current() : desired();
  function wait(submit, signal) {
    if (signal?.aborted) return Promise.resolve(false);
    return new Promise(resolve => {
      let settled = false;
      const work = new AbortController();
      const finish = result => { settled = true; clearTimer(timer); signal?.removeEventListener('abort', cancel); resolve(result); };
      const cancel = () => { finish(false); work.abort(); };
      const fail = error => {
        if (!settled && !signal?.aborted && !warned) { warned = true; warn(error); }
        finish(!queued && !signal?.aborted);
        work.abort();
      };
      const timer = queued ? null
        : setTimer(() => fail(new Error('Lamp shader warm-up timed out after 120 seconds.')), LINK_LIMIT);
      signal?.addEventListener('abort', cancel, {once:true});
      try { Promise.resolve(submit(work.signal)).then(ready => {
        if (!settled) finish(ready !== false && !signal?.aborted);
      }, fail); }
      catch (error) { fail(error); }
    });
  }
  function warm(set, priority = ProgramPriority.picture) {
    if (jobs.has(set)) return jobs.get(set);
    const job = {ready:false, cancel:new AbortController()};
    const signal = job.cancel.signal;
    jobs.set(set, job);
    const pending = bake.holdsLamps();
    job.done = wait(active => compile(set, {signal:active,
      priority:() => requested === set ? ProgramPriority.picture : priority,
      include:object => !pending || !covered(object)}), signal)
      .then(ready => { if (ready && !signal.aborted) { job.ready = true; sync(); } return ready; });
    return job;
  }
  function sync() {
    if (stopped) return;
    if (patch && patch.set !== bakeSet()) patch.abort.abort();
    const next = desired();
    if (next !== requested) {
      requested = next;
      resetWarmups(next);
    }
    if (installing && bake.holdsLamps() && next !== 'hidden') return;
    if (next !== current()) {
      if (next === 'hidden' && bake.holdsLamps()) { show(next); return; }
      if (!warm(next).ready || bake.holdsLamps() && next !== 'hidden') return;
      show(next);
      resetFrames();
    }
    if (!wanted && queued) warm('hidden');
    if (wanted && !bake.pending() && warm(next).ready) {
      if (afterFrames && !framesReady) {
        if (!waitingFrames) {
          waitingFrames = true;
          const signal = round.signal;
          stopFrames = afterFrames(2, () => {
            if (signal.aborted) return;
            waitingFrames = false; framesReady = true; sync();
          });
        }
        return;
      }
      for (const set of alternate()) if (set !== next) warm(set, ProgramPriority.alternate);
      warm('hidden', ProgramPriority.alternate);
    }
  }
  function resetFrames() {
    stopFrames?.(); stopFrames = null; waitingFrames = framesReady = false;
  }
  function resetWarmups(keep) {
    resetFrames();
    round.abort(); round = new AbortController();
    for (const [set, job] of jobs) if (set !== keep) {
      job.cancel?.abort();
      jobs.delete(set);
    }
  }
  function invalidate() {
    resetWarmups();
    patch?.abort.abort();
    const work = !installing && wanted ? warm(desired()).done : null;
    sync();
    return work;
  }
  async function install(submit, commit, signal, pagesReady) {
    installing = true;
    try {
      while (!stopped && !signal?.aborted) {
        const set = bakeSet(), abort = new AbortController();
        patch = {set, abort};
        const active = abort.signal;
        const cancel = () => abort.abort();
        signal?.addEventListener('abort', cancel, {once:true});
        // Only the new bake materials need submissions here. While the bake is
        // expected, the uncovered materials link in the separate first warm-up.
        const uncovered = set !== 'hidden' && (bake.pending() || set !== current()) ? warm(set).done : true;
        const linked = await wait(work => Promise.all([
          withSet(set, () => submit(set, {signal:work})), uncovered,
        ]).then(ready => ready.every(value => value !== false)), active);
        const pages = await waitForPages(pagesReady, active);
        signal?.removeEventListener('abort', cancel);
        if (active.aborted) continue;
        if (!linked) throw new Error('Baked lamp shaders could not be prepared');
        if (!pages) return true;
        resetWarmups();
        jobs.set(set, {ready:true, done:Promise.resolve(true)});
        commit();
        if (current() !== set) show(set);
        return true;
      }
      return false;
    } finally { installing = false; patch = null; sync(); }
  }
  const detach = bake.mount({invalidate, install});
  return {
    intent(on) { wanted = !!on; sync(); }, sync, invalidate,
    stop() { stopped = true; resetWarmups(); patch?.abort.abort(); detach(); },
  };
}
