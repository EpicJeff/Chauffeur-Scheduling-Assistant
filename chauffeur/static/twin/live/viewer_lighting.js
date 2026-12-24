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

export function createBakeExpectation(expected, {status, lampsWhileLoading = false, restoreHidden,
  setTimer = clock.setTimer, clearTimer = clock.clearTimer}) {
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
  function fallback() { if (settle()) pool?.sync(); }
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
    materialsChanged() { if (pool) pool.materialsChanged(); else setPool(null); },
    replaceScene: () => pool?.replaceScene(),
    restoreOriginals() { if (pool) pool.restoreOriginals(); else restoreHidden?.(); },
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
          const linked = await submit('hidden', {signal:active});
          if (active.aborted) continue;
          if (linked === false) throw new Error('Baked lamp shaders could not be prepared');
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
  programLook = () => null, initialHiddenReady = () => false, hold = () => {},
  setTimer = clock.setTimer, clearTimer = clock.clearTimer}) {
  let wanted = false, stopped = false, installing = false, warned = false, baked = false, committing = false;
  let round = new AbortController(), patch = null;
  let requested = 'hidden', stopFrames = null, waitingFrames = false, framesReady = false;
  let replacement = null;
  const jobs = new Map(), originals = new Map();
  const desired = () => wanted ? caster() : 'hidden';
  const bakeSet = () => wanted && current() !== 'hidden' ? current() : desired();
  function wait(submit, signal, warnOnFailure = false) {
    if (signal?.aborted) return Promise.resolve(false);
    return new Promise(resolve => {
      let settled = false;
      const work = new AbortController();
      const finish = result => { settled = true; clearTimer(timer); signal?.removeEventListener('abort', cancel); resolve(result); };
      const cancel = () => { finish(false); work.abort(); };
      const fail = error => {
        if (settled) return;
        if (warnOnFailure && !warned) { warned = true; warn(error); }
        // Only a source warm-up can show its lamps after a real error.
        finish(null);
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
    const full = set === 'hidden' || !bake.holdsLamps();
    const previous = jobs.get(set);
    if (previous && (previous.full || !full)) return previous;
    previous?.cancel?.abort();
    const job = {full, ready:false, cancel:new AbortController()};
    const originalLook = full && !baked ? programLook() : null;
    const signal = job.cancel.signal;
    jobs.set(set, job);
    job.done = wait(active => compile(set, {signal:active,
      priority:() => requested === set ? ProgramPriority.picture : priority,
      include:object => full || !covered(object)}), signal, true)
      .then(result => {
        if (result === false || signal.aborted) return false;
        job.ready = true;
        if (result && full && !baked) originals.set(set, originalLook);
        sync();
        return true;
      });
    return job;
  }
  function sync() {
    if (stopped || replacement || committing) return;
    if (patch && patch.set !== bakeSet()) patch.abort.abort();
    const next = desired();
    if (next !== requested) {
      requested = next;
      resetWarmups(true, next, current());
    }
    if (installing && bake.holdsLamps() && next !== 'hidden') return;
    if (next !== current()) {
      if (next === 'hidden' && bake.holdsLamps()) { show(next); return; }
      if (!warm(next).ready || bake.holdsLamps() && next !== 'hidden') return;
      show(next);
      if (patch && patch.set !== bakeSet()) patch.abort.abort();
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
  function resetWarmups(keepReady = false, ...keep) {
    resetFrames();
    round.abort(); round = new AbortController();
    for (const [set, job] of jobs) if (!keep.includes(set) && !(keepReady && job.ready)) {
      job.cancel?.abort();
      jobs.delete(set);
    }
  }
  function forgetPrograms() {
    originals.clear();
    resetWarmups();
    patch?.abort.abort();
  }
  function invalidate() {
    forgetPrograms();
    const work = !replacement && !installing && wanted ? warm(desired()).done : null;
    sync();
    return work;
  }
  const readyOriginals = set => originals.has(set) && originals.get(set) === programLook()
    || set === 'hidden' && initialHiddenReady();
  function holdCurrent() {
    // The retained frame covers any cold variant of the restored originals.
    // Submit after unpatch() has swapped the actual materials in this task.
    if (queued && !readyOriginals(current())) hold(Promise.resolve().then(() => {
      if (!stopped && !replacement) return warm(current()).done;
    }));
  }
  function restoreOriginals() {
    if (!baked) return;
    resetWarmups();
    baked = false;
    if (!readyOriginals(current())) show('hidden');
    if (replacement) {
      if (!readyOriginals(current())) replacement.holdPicture();
      return;
    }
    holdCurrent();
    queueMicrotask(sync);
  }
  function replaceScene() {
    resetWarmups();
    patch?.abort.abort();
    let release, held = false;
    const done = new Promise(resolve => { release = resolve; });
    const previous = replacement, next = replacement = {
      release,
      holdPicture() {
        if (!queued || held) return;
        held = true;
        hold(done);
      },
    };
    previous?.release();
    return {
      holdPicture: next.holdPicture,
      resume(changed) {
        if (replacement !== next) return;
        replacement = null;
        if (changed) originals.clear();
        holdCurrent();
        release();
        sync();
      },
    };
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
        try {
          let source = set !== 'hidden' && (bake.pending() || set !== current()) ? warm(set) : null;
          const linked = await wait(work => withSet(set, () => submit(set, {signal:work})), active);
          if (active.aborted) continue;
          if (!linked) throw new Error('Baked lamp shaders could not be prepared');
          const pages = await waitForPages(pagesReady, active);
          while (source && !await waitForPages(source.done, active) && !active.aborted) {
            const replacement = jobs.get(set);
            if (!replacement || replacement === source) throw new Error('Baked lamp shaders could not be prepared');
            source = replacement;
          }
          if (active.aborted) continue;
          if (!pages) return true;
          resetWarmups();
          baked = true;
          jobs.set(set, {full:true, ready:true, done:Promise.resolve(true)});
          committing = true;
          try {
            commit();
            if (current() !== set) show(set);
          } finally { committing = false; }
          return true;
        } finally { signal?.removeEventListener('abort', cancel); }
      }
      return false;
    } finally { installing = false; patch = null; sync(); }
  }
  const detach = bake.mount({sync, install, replaceScene, restoreOriginals,
    materialsChanged() { forgetPrograms(); queueMicrotask(sync); },
  });
  return {
    intent(on) { wanted = !!on; sync(); }, sync, invalidate,
    stop() { stopped = true; resetWarmups(); replacement?.release(); patch?.abort.abort(); detach(); },
  };
}
