import { base } from '../twin_library.js';

// One queue per editor, shared by lighting controls and Publish.
export function createBakeQueue() {
  let value = {runner: {connected: false}, active: null, recent: []};
  let timer = null, disposed = false, reading = null, revision = 0;
  const listeners = new Set(), halt = new AbortController();
  const emit = () => { if (!disposed) for (const fn of listeners) fn(value); };
  async function request(path = '', body) {
    const response = await fetch(base() + 'api/house/bake-queue' + path, {
      signal: halt.signal, ...(body === undefined ? {} : {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
      }),
    });
    if (!response.ok) {
      let detail; try { detail = (await response.json()).detail; } catch { /* Plain HTTP failure. */ }
      throw new Error(detail || `Could not reach the PC bake queue (${response.status}).`);
    }
    return response.json();
  }
  function schedule() {
    clearTimeout(timer); timer = null;
    if (!disposed && !document.hidden) timer = setTimeout(poll, value.active ? 2000 : 5000);
  }
  function poll() {
    if (disposed || document.hidden) return;
    if (reading) return reading;
    const mine = revision;
    reading = (async () => {
      try { const result = await request(); if (!disposed && mine === revision) { value = result; emit(); } }
      catch { if (!disposed && mine === revision) { value = {...value, runner: {...value.runner, connected: false}}; emit(); } }
      finally { reading = null; schedule(); }
    })();
    return reading;
  }
  async function mutate(path, body) {
    ++revision;
    const job = await request(path, body);
    if (!disposed) {
      ++revision; // Discard a GET begun while this write was in flight, too.
      const active = ['queued', 'running'].includes(job.state);
      value = {...value, active: active ? job : value.active?.id === job.id ? null : value.active,
        recent: active ? value.recent : [job, ...value.recent.filter(j => j.id !== job.id)]};
      emit(); schedule();
    }
    return job;
  }
  const visible = () => { clearTimeout(timer); timer = null; if (!document.hidden) poll(); };
  document.addEventListener('visibilitychange', visible);
  poll();
  return {
    connected: () => value.runner?.connected === true,
    active: () => value.active,
    enqueue: (round, key, publish) => mutate('', {round, key, publish}),
    cancel: id => mutate(`/jobs/${encodeURIComponent(id)}/cancel`, {}),
    subscribe(fn) { listeners.add(fn); fn(value); return () => listeners.delete(fn); },
    dispose() { disposed = true; clearTimeout(timer); halt.abort(); listeners.clear(); document.removeEventListener('visibilitychange', visible); },
  };
}

export async function startEditorBake(queue, runtime, getRound, force = false, publish = false) {
  if (!queue.connected()) return force ? runtime.now() : runtime.start();
  const round = getRound(), key = await runtime.key();
  // Atlas preparation can overlap a save or a controller replacement.
  if (getRound() !== round || runtime.active?.() === false || runtime.state?.().blocked)
    throw new Error('Edit made: press Bake again when the edits are saved.');
  return queue.enqueue(round, key, publish);
}
