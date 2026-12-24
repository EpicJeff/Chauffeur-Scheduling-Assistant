const clock = {setTimer: (fn, ms) => setTimeout(fn, ms), clearTimer: id => clearTimeout(id)};
const LINK_LIMIT = 120000;
const BAKE_LIMIT = 90000;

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

export function createBakeExpectation(expected, {status, setTimer = clock.setTimer, clearTimer = clock.clearTimer}) {
  let pending = expected, timer = null, pool = null;
  if (pending) status(true);
  function settle() {
    if (!pending) return false;
    pending = false;
    clearTimer(timer); timer = null;
    status(false);
    return true;
  }
  function fallback() { if (settle()) pool?.invalidate(); }
  return {
    pending: () => pending,
    fallback,
    // A stored bake is loading: give it a full wait of its own.
    found() { if (pending) { clearTimer(timer); timer = setTimer(fallback, BAKE_LIMIT); } },
    mount(next) {
      pool = next;
      if (pending && timer === null) timer = setTimer(fallback, BAKE_LIMIT);
      return () => { if (pool === next) pool = null; };
    },
    async install(submit, commit, {signal} = {}) {
      while (!signal?.aborted) {
        const owner = pool;
        const adopt = () => { if (!signal?.aborted) { commit(); settle(); } };
        if (owner) {
          if (await owner.install(submit, adopt, signal)) return;
        } else {
          await submit('hidden', {signal});
          if (!pool) { adopt(); return; }
        }
      }
    },
    stop() { settle(); pool = null; },
  };
}

// Only the transition changes what draws. Program submission temporarily uses
// another light set, then restores the displayed set before yielding to a frame.
export function createPoolWarmup({bake, compile, covered, caster, current, show,
  withSet = (_set, fn) => fn(),
  warn = error => console.warn('House lamp shaders did not finish warming:', error),
  alternate = () => ['point', 'spot'], setTimer = clock.setTimer, clearTimer = clock.clearTimer}) {
  let wanted = false, stopped = false, installing = false, warned = false;
  let round = new AbortController(), patch = null;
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
        finish(!signal?.aborted);
        work.abort();
      };
      const timer = setTimer(() => fail(new Error('Lamp shader warm-up timed out after 120 seconds.')), LINK_LIMIT);
      signal?.addEventListener('abort', cancel, {once:true});
      try { Promise.resolve(submit(work.signal)).then(() => { if (!settled) finish(!signal?.aborted); }, fail); }
      catch (error) { fail(error); }
    });
  }
  function warm(set) {
    if (jobs.has(set)) return jobs.get(set);
    const job = {ready:false}, signal = round.signal;
    jobs.set(set, job);
    const pending = bake.pending();
    job.done = wait(active => compile(set, {signal:active, include:object => !pending || !covered(object)}), signal)
      .then(ready => { if (ready && !signal.aborted) { job.ready = true; sync(); } return ready; });
    return job;
  }
  function sync() {
    if (stopped) return;
    if (patch && patch.set !== bakeSet()) patch.abort.abort();
    if (installing && bake.pending()) return;
    const next = desired();
    if (next !== current()) {
      if (next === 'hidden' && bake.pending()) { show(next); return; }
      if (!warm(next).ready || bake.pending() && next !== 'hidden') return;
      show(next);
    }
    if (wanted && !bake.pending() && warm(next).ready) {
      for (const set of alternate()) if (set !== next) warm(set);
      warm('hidden');
    }
  }
  function invalidate() {
    round.abort(); round = new AbortController(); jobs.clear();
    patch?.abort.abort();
    const work = !installing && wanted ? warm(desired()).done : null;
    sync();
    return work;
  }
  async function install(submit, commit, signal) {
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
        ]), active);
        signal?.removeEventListener('abort', cancel);
        if (!linked || active.aborted) continue;
        round.abort(); round = new AbortController(); jobs.clear();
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
    stop() { stopped = true; round.abort(); jobs.clear(); patch?.abort.abort(); detach(); },
  };
}
