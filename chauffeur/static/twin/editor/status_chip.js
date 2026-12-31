import { HALVED_LOOK } from '../prepare_look.js';
import { beginBake, cancelStatus, jobMessage } from './bake_queue.js';
import { loadingBakeStatus } from '../bake/progress.js';

export function createStatusChip(host, { getSnapshot, getRuntime, post, refresh, reset, confirmReset, queue } = {}) {
  const state = document.createElement('span'), spend = document.createElement('span'), estimate = document.createElement('span');
  // B15 superseded by the owner, 2026-11-21: this chip hosts the manual bake
  // control. The runtime owns lighting state; build polling must not overwrite it.
  const relight = document.createElement('span');
  const stop = document.getElementById('editor-stop');
  state.setAttribute('role', 'status');
  host.replaceChildren(state, spend, estimate, relight);
  if (stop) host.append(stop);
  const publishGroup = document.createElement('span');
  publishGroup.className = 'editor-publish';
  const live = document.createElement('span'), note = document.createElement('span');
  const cookNote = document.createElement('span'); cookNote.setAttribute('role', 'status');
  live.setAttribute('role', 'status'); note.setAttribute('role', 'status');
  const publish = document.createElement('button'), preview = document.createElement('a');
  const back = document.createElement('button'), cancel = document.createElement('button');
  publish.type = back.type = cancel.type = 'button';
  publish.textContent = 'Publish'; back.textContent = 'Back to published'; cancel.textContent = 'Cancel';
  cancel.setAttribute('title', 'Cancel publish and stop the bake');
  preview.textContent = 'Preview';
  preview.setAttribute('href', (globalThis.window?.chfBase ?? '../') + 'house/twin?draft=1');
  preview.setAttribute('target', '_blank'); preview.setAttribute('rel', 'noopener');
  publishGroup.append(live, publish, preview, back, cancel, cookNote, note); host.append(publishGroup);
  const looks = document.createElement('div'), counts = document.createElement('span');
  const announcement = document.createElement('span'), details = document.createElement('details');
  const fit = document.createElement('span');
  const summary = document.createElement('summary'), reasons = document.createElement('ul');
  looks.className = 'editor-low-models'; looks.hidden = true;
  counts.setAttribute('role','status'); counts.setAttribute('aria-live','off');
  announcement.className = 'editor-low-announcement'; announcement.setAttribute('role','status');
  details.append(summary,reasons); looks.append(counts,details,fit); host.append(looks,announcement);
  let looking = false, lookMessage = '';
  function updateLooks({running,done,total,failed,halved = []}) {
    const count = failed.length;
    const message = count ? `${count} ${count === 1 ? 'model keeps its' : 'models keep their'} normal look on Low` : '';
    looks.hidden = !running && !count && !halved.length;
    counts.hidden = !running; details.hidden = running || !count;
    const warnings = failed.filter(entry => entry.oversized).map(({name,reason}) => `${name}. ${reason}`);
    const notices = [...halved.map(name => `${name}. ${HALVED_LOOK}`),...warnings];
    fit.hidden = !notices.length;
    fit.textContent = notices.join(' ');
    if (running) {
      counts.textContent = `Preparing models for Low: ${done} of ${total}`;
      if (!looking) announcement.textContent = 'Preparing models for Low';
      details.removeAttribute('open');
    } else {
      if (looking || message !== lookMessage) announcement.textContent = message || 'Finished preparing models for Low';
      summary.textContent = message;
      summary.title = failed.map(({name,reason}) => `${name}: ${reason}`).join('\n');
      reasons.replaceChildren(...failed.map(({name,reason}) => {
        const item = document.createElement('li'); item.textContent = `${name}: ${reason}`; return item;
      }));
    }
    looking = running; lookMessage = message;
  }
  let pending = null, posting = false, timer = null, noticeTimer = null, disposed = false;
  const remote = () => { const job = queue?.publishJob?.() ?? queue?.active(); return job?.publish ? job : null; };
  const runtimeState = () => getRuntime?.()?.state?.() || {};
  const fresh = bake => bake.complete === true && !!bake.key && !bake.baking && !bake.paused
    && !bake.error && !bake.blocked && !(bake.stale?.length) && !(bake.staleGrids?.length);
  function tell(message) {
    clearTimeout(noticeTimer); note.textContent = message || '';
    if (message) noticeTimer = setTimeout(() => { note.textContent = ''; note.hidden = true; }, 5000);
  }
  function drop(message) { pending = null; clearInterval(timer); timer = null; if (message) tell(message); }
  function drawPublish() {
    const snapshot = getSnapshot?.();
    publishGroup.hidden = !snapshot?.published;
    const differs = snapshot?.published?.matches === false;
    const bake = runtimeState();
    const job = pending ? null : remote();
    live.textContent = job ? job.cancel_requested ? cancelStatus(job)
      : job.state === 'queued' ? queue.connected() ? 'Queued on the PC' : 'PC runner offline'
      : !job.progress?.total ? loadingBakeStatus(job.progress?.phase) || 'Starting on the PC'
      : `Publishing on the PC: ${job.progress.phase === 'Saving' ? 'saving' : 'baking'} ${job.progress.done || 0} of ${job.progress.total || 0}`
      : pending ? `Publishing: baking ${bake.done || 0} of ${bake.total || 0}` : differs ? 'Draft not live' : 'Live';
    publish.hidden = preview.hidden = back.hidden = !differs || !!pending || !!job;
    const cooked = queue?.cooked?.(), cookJob = queue?.cookJob?.();
    const outdated = cooked && !cooked.current;
    if (!differs && outdated && !cookJob && !pending && !job) publish.hidden = false;
    cookNote.textContent = cookJob ? cookJob.cancel_requested ? cancelStatus(cookJob)
      : loadingBakeStatus((queue.cookLight?.() || cookJob).progress?.phase, (queue.cookLight?.() || cookJob).progress) || 'Queued on the PC'
      : outdated ? cooked.cooked ? 'Cooked house is older' : 'No cooked house yet' : '';
    if (outdated && !queue.connected()) cookNote.textContent = cooked.cooked
      ? 'Cooked house is older. Start the bake PC to update it.'
      : 'No cooked house yet. Start the bake PC to make one.';
    if (cookJob?.waiting_for && queue.connected() && !queue.cookLight?.()) cookNote.textContent = queue.finishedLightReason?.() || cookNote.textContent;
    const cookResult = queue?.result?.();
    if (!cookJob && cookResult?.kind === 'cooked') cookNote.textContent = cookResult.text;
    cookNote.hidden = !cookNote.textContent;
    cancel.hidden = !pending && !job && !cookJob;
    cancel.disabled = !pending && !!(job || cookJob)?.cancel_requested;
    publish.disabled = back.disabled = posting;
    note.hidden = !note.textContent;
  }
  async function send(round, key) {
    drop(); posting = true; drawPublish();
    try { await post('publish', {round, key}); await refresh(); tell(''); }
    catch (error) { tell(error.message); }
    finally { posting = false; if (!disposed) drawPublish(); }
  }
  function checkPending() {
    if (!pending || disposed) return;
    const snapshot = getSnapshot(), bake = runtimeState();
    if (bake.baking) pending.sawBaking = true;
    if (snapshot.current_round !== pending.round) { drop('Edit made: publish cancelled'); drawPublish(); return; }
    if (bake.blocked || bake.error && !bake.baking) {
      drop(bake.blocked === 'Saving edits; bake when they land' ? 'Edit made: publish cancelled' : bake.error || bake.blocked);
      drawPublish(); return;
    }
    if (fresh(bake)) { const round = pending.round; send(round, bake.key); return; }
    if (pending.sawBaking && !bake.baking && !bake.retryAt) drop('Lighting bake stopped: publish cancelled');
    drawPublish();
  }
  publish.addEventListener('click', async () => {
    if (posting || pending || remote() || disposed) return;
    const snapshot = getSnapshot(), bake = runtimeState(), round = snapshot.current_round;
    tell('');
    if (snapshot.published?.matches && queue?.cooked?.() && !queue.cooked().current) {
      await send(snapshot.published.round, snapshot.published.key); return;
    }
    if (fresh(bake)) { await send(round, bake.key); return; }
    const report = beginBake(queue, round);
    function bakeFailed(message) {
      report({state: 'failed', error: message}, getSnapshot().current_round);
      tell(queue?.report ? 'Publish did not start' : message); drawPublish();
    }
    if (bake.blocked) { bakeFailed(bake.blocked); return; }
    const runtime = getRuntime?.();
    if (queue?.ready) {
      posting = true; drawPublish();
      try {
        await queue.ready();
        if (disposed) return;
        if (getSnapshot().current_round !== round || runtime?.active?.() === false)
          throw new Error('Edit made: publish cancelled');
        if (runtimeState().blocked) throw new Error(runtimeState().blocked);
      } catch (error) { bakeFailed(error.message); return; }
      finally { posting = false; if (!disposed) drawPublish(); }
    }
    if (queue?.connected()) {
      if (!runtime?.key) { bakeFailed('Lighting bake is not available on this view.'); return; }
      posting = true; drawPublish();
      try {
        const key = await runtime.key();
        if (disposed) return;
        if (getSnapshot().current_round !== round || runtime.active?.() === false)
          throw new Error('Edit made: publish cancelled');
        if (runtimeState().blocked) throw new Error(runtimeState().blocked);
        await queue.enqueue(round, key, true);
      } catch (error) { bakeFailed(error.message); }
      finally { posting = false; if (!disposed) drawPublish(); }
      return;
    }
    if (!runtime?.start) { bakeFailed('Lighting bake is not available on this view.'); return; }
    await publishInTab(() => runtime.start(report));
  });
  // Shared by Publish and Bake taking over an offline queued publish job.
  async function publishInTab(start) {
    drop(); tell('');
    const round = getSnapshot().current_round, bake = runtimeState();
    const intent = pending = {round, sawBaking: !!bake.baking};
    timer = setInterval(checkPending, 250); drawPublish();
    try {
      const started = start();
      if (runtimeState().baking) intent.sawBaking = true;
      await started;
    }
    catch (error) { if (pending === intent) { drop(error.message); drawPublish(); } return; }
    if (pending !== intent || disposed) return;
    checkPending();
    if (pending === intent && !runtimeState().baking && !runtimeState().retryAt) {
      drop(runtimeState().error || runtimeState().blocked || 'Lighting bake did not complete. Try Bake lighting.'); drawPublish();
    }
  }
  cancel.addEventListener('click', async () => {
    const job = pending ? null : remote() || queue?.cookJob?.();
    if (job) {
      try { await queue.cancel(job.id); } catch (error) { tell(queue.report ? 'Could not cancel publish' : error.message); }
    } else { drop('Publish cancelled'); getRuntime?.()?.cancel?.(); }
    if (!disposed) drawPublish();
  });
  back.addEventListener('click', async () => {
    if (posting || disposed) return;
    posting = true; drawPublish();
    try {
      if (await confirmReset()) { await post('draft/reset', {}); await reset(); tell(''); }
    } catch (error) { tell(error.message); }
    finally { posting = false; if (!disposed) drawPublish(); }
  });
  function update(value) {
    state.textContent = value.state === 'running' ? 'Working'
      : ['paused', 'checkpoint', 'stopped'].includes(value.state) ? 'Waiting on you' : '';
    state.hidden = !state.textContent;
    spend.textContent = `$${Number(value.cost || 0).toFixed(2)} so far`;
    const generationVisible = value.directing || ['running', 'paused', 'stopped', 'checkpoint'].includes(value.state);
    spend.hidden = !generationVisible;
    estimate.hidden = !generationVisible || value.estimate == null;
    estimate.textContent = value.estimate == null ? '' : `about $${Number(value.estimate).toFixed(2)}`;
    // Stop ends any build still in flight: running, or waiting at a pause or checkpoint.
    if (stop) stop.hidden = !['running', 'paused', 'checkpoint'].includes(value.state);
    checkPending(); drawPublish();
  }
  update({ state: null, cost: 0, estimate: null });
  const stopQueue = queue?.subscribe(() => { if (!disposed) drawPublish(); });
  const stopFinished = queue?.onFinished(job => {
    if (disposed) return;
    if (job.publish && job.error !== 'replaced' && !(job.state === 'cancelled' && queue.cancelledForFallback?.(job.id))) {
      if (job.state === 'done' && job.publish_result === 'published') {
        Promise.resolve().then(() => refresh()).then(() => {
          if (!disposed) drawPublish();
        }).catch(error => { if (!disposed) { tell(error.message); drawPublish(); } });
      } else if (job.state === 'done' && job.publish_result) tell(jobMessage({publish_result: job.publish_result}));
      else if (job.state === 'failed') tell('Publish failed');
      else if (job.state === 'cancelled') tell('Publish cancelled');
    }
    drawPublish();
  });
  return { update, updateLooks, publishInTab, bakeHost: relight, dispose() { disposed = true; stopQueue?.(); stopFinished?.(); drop(); clearTimeout(noticeTimer); } };
}
