import {programReady} from './program_links.js';

export const PROGRAM_BATCH_SIZE = 4;
export const ProgramPriority = Object.freeze({picture: 0, bake: 1, model: 2, alternate: 3});
const STEPS_PER_TASK = 32;
const CPU_SLICE_MS = 4;
const FRAME_INTERVAL_MS = 16;

// Iterators submit at most one program per step. Finish the entire batch
// before querying uniforms, since even a linked program can wait on the driver.
export function createProgramQueue({schedule = (fn, ms) => setTimeout(fn, ms),
  now = () => performance.now(), rendererBusy = () => false} = {}) {
  const jobs = [], batch = new Map(), initialized = new WeakSet();
  let scheduled = false, stopped = false;

  function scheduleWork(ms = 0) {
    if (scheduled || stopped) return;
    scheduled = true;
    schedule(step, ms);
  }
  function finish(job, error, ready = false) {
    const index = jobs.indexOf(job);
    if (index === -1) return;
    jobs.splice(index, 1);
    job.signal?.removeEventListener('abort', job.cancel);
    job.iterator.return?.();
    if (error) job.reject(error);
    else job.resolve(ready);
  }
  function step() {
    scheduled = false;
    if (stopped) return;
    if ([...batch.keys()].some(program => !programReady(program)) ||
      (jobs.length || batch.size) && rendererBusy()) {
      scheduleWork(10);
      return;
    }
    const linkedBatch = batch.size > 0;
    for (const [program, job] of batch) {
      try {
        if (!Object.hasOwn(program, 'program') || program.program !== undefined) program.getUniforms?.();
        initialized.add(program);
      } catch (error) { finish(job, error); }
    }
    batch.clear();
    if (linkedBatch && jobs.length) {
      // Give the animation loop a chance to draw and capture with an idle
      // driver before feeding it again.
      scheduleWork(FRAME_INTERVAL_MS);
      return;
    }
    const deadline = now() + CPU_SLICE_MS;
    const priorityOf = job => typeof job.priority === 'function' ? job.priority() : job.priority;
    jobs.sort((a, b) => priorityOf(a) - priorityOf(b));
    let gated = false;
    for (let steps = 0; jobs.length && steps < STEPS_PER_TASK; steps++) {
      const job = jobs.find(job => !job.eligible || job.eligible());
      if (!job) { gated = true; break; }
      try {
        const {done, value: program} = job.iterator.next();
        if (done) {
          if (batch.size) break;
          finish(job, null, true);
          break;
        }
        else if (program && !initialized.has(program)) batch.set(program, job);
      } catch (error) { finish(job, error); }
      if (batch.size >= PROGRAM_BATCH_SIZE || now() >= deadline) break;
    }
    if (jobs.length || batch.size) scheduleWork(batch.size || gated ? 10 : 0);
  }
  return {
    submit(iterator, {priority = ProgramPriority.picture, signal, eligible} = {}) {
      if (stopped || signal?.aborted) return Promise.resolve(false);
      return new Promise((resolve, reject) => {
        const job = {iterator, priority, signal, eligible, resolve, reject, cancel: () => finish(job)};
        jobs.push(job);
        signal?.addEventListener('abort', job.cancel, {once: true});
        scheduleWork();
      });
    },
    linking: () => batch.size > 0,
    stop() { stopped = true; for (const job of [...jobs]) finish(job); batch.clear(); },
  };
}
