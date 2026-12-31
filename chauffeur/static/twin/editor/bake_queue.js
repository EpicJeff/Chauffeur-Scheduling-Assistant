import { base } from '../twin_library.js';

const messages = {
  'skipped-draft-changed': 'The draft changed while the PC baked. Publish again.',
  'skipped-not-ready': 'The PC bake was not ready to publish.',
  'manifest-incomplete': 'The PC bake did not finish every light.',
  replaced: 'Replaced by a newer bake.',
};
const warned = new Set();
function mismatchMessage(job, own) {
  const other = job.mismatch?.parts;
  if (!job.error?.startsWith('key-mismatch: ') || own?.key !== job.key
    || !own?.parts?.length || !other?.length) return;
  const local = new Map(own.parts.map(p => [p.id, p]));
  const remote = new Map(other.map(p => [p.id, p]));
  const specificity = id => id.includes('/batch:') ? 3 : id.includes('/level:') ? 2 : id.startsWith('building:') || id === 'site' ? 1 : 0;
  const differences = [];
  for (const part of other) {
    if (!local.has(part.id)) differences.push({...part, side: 'runner'});
    else if (local.get(part.id).key !== part.key) differences.push({...part, label: local.get(part.id).label});
  }
  for (const part of own.parts) if (!remote.has(part.id)) differences.push({...part, side: 'editor'});
  if (!differences.length) return;
  if (!warned.has(job.id)) {
    warned.add(job.id);
    if (warned.size > 100) warned.delete(warned.values().next().value);
    console.warn('Bake key mismatch (editor, runner)', own.parts, other);
  }
  differences.sort((a, b) => specificity(b.id) - specificity(a.id));
  // Ancestors repeat the same cause. Count independent, most-specific parts.
  const causes = differences.filter(p => !(specificity(p.id) === 0 && differences.some(q => specificity(q.id) > 0))
    && !differences.some(q => q.id.startsWith(p.id + '/')));
  const first = causes[0], more = causes.length - 1;
  const message = first.side === 'runner' ? `Bake runner sees a part this editor does not: ${first.label}`
    : first.side === 'editor' ? `Bake runner does not see a part this editor has: ${first.label}`
    : `Bake runner built ${first.label} differently`;
  return message + (more ? ` and ${more} more` : '');
}
export function jobMessage(job, own) {
  const mismatch = mismatchMessage(job, own);
  if (mismatch) return mismatch;
  const text = job.error || job.publish_result;
  return (Object.hasOwn(messages, text) ? messages[text] : text)
    || (job.state === 'cancelled' ? 'Cancelled on the PC' : 'PC bake failed');
}

export function cancelStatus(job) {
  return job.committing ? 'Finishing the save on the PC' : 'Cancelling on the PC';
}

function resultText({state, kind, baked, error, message, force, cancel_requested, manifest_saved, partial_manifest_saved, interrupted_save}) {
  if (kind === 'cooked') {
    if (state === 'cancelled') return 'Cooked house cancelled.';
    if (state === 'failed') return 'Cooked house failed: ' + error;
    return 'Cooked house ready.';
  }
  if (kind === 'baked') {
    if (state === 'cancelled') return 'Finished light bake cancelled.';
    if (state === 'failed') return 'Finished light bake failed: ' + error;
    const text = cancel_requested ? 'Saving had already started, so the finished light bake was completed.'
      : 'Finished light bake complete.';
    return message ? text + ' ' + message : text;
  }
  const kept = baked === 1 ? '1 finished lamp is' : `${baked} finished lamps are`;
  const resume = !force && !manifest_saved && !partial_manifest_saved && baked > 0
    ? `. ${kept} kept for the next bake, but not on the house yet.` : '';
  if (state === 'cancelled') {
    if (interrupted_save || manifest_saved) return 'Bake cancelled.';
    if (partial_manifest_saved) return 'Bake cancelled. Lamps finished before the cancel may already be on the house.';
    return force ? 'Bake cancelled. The house keeps its earlier lighting.' : 'Bake cancelled' + resume;
  }
  if (state === 'failed') return 'Bake failed: ' + (resume ? String(error).replace(/\.$/, '') : error) + resume;
  const result = cancel_requested ? 'Saving had already started, so this bake was finished.'
    : baked == null ? 'Lighting bake finished'
    : baked === 0 ? 'Lighting was already up to date'
    : baked === 1 ? 'Baked 1 lamp' : `Baked ${baked} lamps`;
  return message && baked !== 0 ? result.replace(/\.$/, '') + '. ' + message : result;
}

export function beginBake(queue, round) {
  const press = queue?.begin?.(round);
  return (outcome, resultRound = round) => queue?.report?.(
    {state: outcome.state, text: resultText(outcome), round: resultRound}, press);
}

export function finishedLightAvailability(runner, known) {
  if (!known) return 'Checking the bake PC.';
  if (runner?.checking_baker) return 'Checking the bake PC.';
  if (!runner?.connected) return 'Start the bake runner on the bake PC, or run install.ps1 to set it up.';
  if (runner.baker === 'ready') return '';
  if (runner.baker === 'no-blender') return 'Blender 5.3 or newer is needed on the bake PC. Install it, then run install.ps1 again.';
  if (runner.baker === 'old-launcher') return 'Run install.ps1 again on the bake PC.';
  return 'Finished light availability is unknown. If this persists, run install.ps1 again on the bake PC.';
}

// One queue per editor, shared by lighting controls and Publish.
export function createBakeQueue({keyParts} = {}) {
  let value = {runner: {connected: false}, active: null, queued_publish: null, lighting_job: null, recent: []};
  const unknownRound = Symbol();
  let lastResult = null, currentRound = unknownRound, currentPress;
  let timer = null, disposed = false, reading = null, revision = 0;
  let known = false, failures = 0, readyTimer = null, settleReady;
  const firstRead = new Promise(resolve => { settleReady = resolve; });
  const observed = new Set(), finished = new Set(), completions = new Set();
  const fallbackCancellations = new Set();
  const listeners = new Set(), halt = new AbortController();
  const notify = () => { for (const fn of listeners) fn(value); };
  const matchesRound = round => currentRound === unknownRound || round === currentRound;
  function report(result, press = currentPress) {
    if (disposed || press !== currentPress || !matchesRound(result.round)) return;
    lastResult = result;
    notify();
  }
  const emit = () => {
    if (disposed) return;
    const active = ['queued', 'running'].includes(value.active?.state) ? value.active : null;
    for (const job of [active, value.queued_publish, value.cook_job, value.lighting_job]) {
      if (!job || observed.has(job.id)) continue;
      if (job.kind === 'cooked' || matchesRound(job.round)) lastResult = null;
      observed.add(job.id);
    }
    // History is a baseline. Only work witnessed by this editor can finish here.
    const jobs = (value.recent || []).filter(job => observed.has(job.id) && !finished.has(job.id)
      && ['done', 'failed', 'cancelled'].includes(job.state));
    const completed = jobs.filter(job => !job.for_cook && job.error !== 'replaced'
      && !(job.state === 'cancelled' && fallbackCancellations.has(job.id)));
    for (const job of jobs) { finished.add(job.id); observed.delete(job.id); }
    // The queue history is newest first. A poll may see several finishes together.
    const job = completed.find(job => (job.kind === 'cooked' || matchesRound(job.round))
      && (!active || active.for_cook || active.round !== job.round || job.created > active.created));
    if (job) {
      const error = job.state === 'failed' ? jobMessage(job, keyParts?.()) : undefined;
      lastResult = {state: job.state, ...(job.kind === 'cooked' && {kind:job.kind}), text: resultText({...job, error}), round: job.round};
    }
    notify();
    for (const job of jobs) for (const fn of completions) fn(job);
  };
  function markKnown() {
    known = true; clearTimeout(readyTimer); readyTimer = null; settleReady();
  }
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
      try {
        const result = await request();
        if (!disposed) {
          failures = 0; markKnown();
          // A stale GET still answers presence, but must not erase a new job.
          value = mine === revision ? result : {...value, runner: result.runner}; emit();
        }
      }
      catch {
        if (!disposed && ++failures >= 2) {
          markKnown(); value = {...value, runner: {...value.runner, connected: false}}; emit();
        }
      }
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
      const isCook = job.kind === 'cooked';
      const isLighting = !isCook && !job.for_cook;
      const queuedPublish = (job.kind == null || job.kind === 'lightmap') && job.state === 'queued' ? (job.publish ? job : null)
        : value.queued_publish?.id === job.id ? null : value.queued_publish;
      const cookJob = isCook ? (active ? job : null)
        : value.cook_job?.id === job.id ? null : value.cook_job;
      const keepLightingRunning = value.lighting_job?.state === 'running' && value.lighting_job.id !== job.id && job.state === 'queued';
      const lightingJob = isLighting ? (active && !keepLightingRunning ? job : value.lighting_job?.id === job.id ? null : value.lighting_job)
        : value.lighting_job?.id === job.id ? null : value.lighting_job;
      const keepRunning = value.active?.state === 'running' && value.active.id !== job.id && job.state === 'queued';
      const clearCookLight = isCook && !active && value.active?.for_cook === job.id && value.active.state === 'queued';
      value = {...value,
        active: active && !keepRunning && !(isCook && value.active && value.active.id !== job.id) ? job
          : (value.active?.id === job.id || clearCookLight) ? null : value.active,
        queued_publish: queuedPublish,
        cook_job: cookJob,
        lighting_job: lightingJob,
        recent: active ? value.recent : [job, ...value.recent.filter(j => j.id !== job.id)]};
      emit(); schedule();
    }
    return job;
  }
  const visible = () => { clearTimeout(timer); timer = null; if (!document.hidden) poll(); };
  document.addEventListener('visibilitychange', visible);
  poll();
  return {
    result: () => lastResult,
    report,
    begin(round) {
      currentPress = Symbol();
      currentRound = round;
      if (lastResult) { lastResult = null; notify(); }
      return currentPress;
    },
    setRound(round) {
      if (round === currentRound) return;
      currentRound = round;
      if (lastResult && lastResult.round !== round) lastResult = null;
      notify();
    },
    known: () => known,
    ready() {
      if (!known && readyTimer === null) readyTimer = setTimeout(() => {
        if (!disposed && !known) { markKnown(); value = {...value}; emit(); }
      }, 3000);
      return firstRead;
    },
    disposed: () => disposed,
    connected: () => value.runner?.connected === true,
    finishedLightReason: () => finishedLightAvailability(value.runner, known),
    active: () => value.active,
    lightingJob: () => value.lighting_job ?? (value.active?.kind === 'cooked' || value.active?.for_cook ? null : value.active),
    cooked: () => value.cooked,
    cookJob: () => value.cook_job,
    cookLight: () => value.active?.for_cook ? value.active : null,
    publishJob: () => value.active?.publish && !value.active.cancel_requested ? value.active
      : value.queued_publish ?? (value.active?.publish ? value.active : null),
    enqueue: (round, key, publish, force = false, kind = 'lightmap') =>
      mutate('', {round, key, publish, force, ...(kind !== 'lightmap' && {kind})}),
    async cancel(id, {fallback = false} = {}) {
      const job = [value.active, value.queued_publish, value.cook_job, value.lighting_job].find(job => job?.id === id);
      const round = job?.round, press = currentPress;
      if (fallback) fallbackCancellations.add(id); // Before mutate emits completion.
      try { return await mutate(`/jobs/${encodeURIComponent(id)}/cancel`, {}); }
      catch (error) {
        if (fallback) fallbackCancellations.delete(id);
        else report({state: 'failed', ...(job?.kind === 'cooked' && {kind: 'cooked'}),
          text: resultText({state: 'failed', kind: job?.kind, error: error.message}),
          round: currentRound === unknownRound ? round : currentRound}, press);
        throw error;
      }
    },
    cancelledForFallback: id => fallbackCancellations.has(id),
    subscribe(fn) { listeners.add(fn); fn(value); return () => listeners.delete(fn); },
    onFinished(fn) { completions.add(fn); return () => completions.delete(fn); },
    dispose() { disposed = true; clearTimeout(timer); clearTimeout(readyTimer); settleReady(); halt.abort(); listeners.clear(); completions.clear(); document.removeEventListener('visibilitychange', visible); },
  };
}

export function finishedLightUpgradeNote(reason, stored, matches) {
  const upgrade = stored && matches && !Object.hasOwn(stored, 'fillRule')
    ? 'This light was made by an older version. Bake again for an even lawn in rain and snow.' : '';
  return [reason, upgrade].filter(Boolean).join(' ');
}

export async function startFinishedLightBake(queue, runtime, getRound) {
  const round = getRound(), report = beginBake(queue, round);
  try {
    await queue.ready();
    if (queue.disposed()) return;
    if (getRound() !== round || runtime.active?.() === false || runtime.state?.().editing)
      throw new Error('Edit made: press Bake again when the edits are saved.');
    const reason = queue.finishedLightReason();
    if (reason) throw new Error(reason);
    // The queue deduplicates requests for this immutable round. Blender works
    // out its own lighting key from the Low scene it receives.
    return await queue.enqueue(round, '0'.repeat(32), false, false, 'baked');
  } catch (error) {
    report({state: 'failed', kind: 'baked', error: error.message}, getRound());
    throw error;
  }
}

export async function startEditorBake(queue, runtime, getRound, force = false, publishInTab) {
  const round = getRound(), report = beginBake(queue, round);
  const edited = () => getRound() !== round || runtime.active?.() === false;
  const editError = () => new Error('Edit made: press Bake again when the edits are saved.');
  try {
    await queue.ready?.();
    if (queue.disposed?.()) return;
    if (edited()) throw editError();
    if (!queue.connected()) {
      const active = queue.lightingJob?.() ?? queue.active?.();
      const candidate = active?.kind === 'baked' ? queue.publishJob?.() : active;
      const job = candidate?.kind == null || candidate.kind === 'lightmap' ? candidate : null;
      if (job?.state === 'queued') {
        await queue.cancel(job.id, {fallback: true});
        if (queue.disposed?.()) return;
        if (edited() || runtime.state?.().blocked) throw editError();
      }
      const start = () => force ? runtime.now(report) : runtime.start(report);
      return await (job?.state === 'queued' && job.publish && job.round === round
        ? publishInTab(start) : start());
    }
    const key = await runtime.key();
    // Atlas preparation can overlap a save or a controller replacement.
    if (edited() || runtime.state?.().blocked) throw editError();
    return await queue.enqueue(round, key, false, force);
  } catch (error) {
    report({state: 'failed', error: error.message}, edited() ? getRound() : round);
    throw error;
  }
}
