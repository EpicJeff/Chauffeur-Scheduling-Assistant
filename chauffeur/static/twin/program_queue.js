import {programReady} from './program_links.js';

// The driver links a larger batch faster, but a frame that needs an answer
// meanwhile waits for all of it. Work somebody waits for takes the larger one.
export const PROGRAM_BATCH_SIZE = 12;
export const ALTERNATE_BATCH_SIZE = 4;
export const ProgramPriority = Object.freeze({picture: 0, bake: 1, model: 2, alternate: 3});
export const batchFor = priority => priority === ProgramPriority.alternate ? ALTERNATE_BATCH_SIZE : PROGRAM_BATCH_SIZE;
const CPU_SLICE_MS = 4;
const FRAME_INTERVAL_MS = 16;

// Iterators submit at most one program per step. Finish the entire batch
// before querying uniforms, since even a linked program can wait on the driver.
export function createProgramQueue({schedule = (fn, ms) => setTimeout(fn, ms),
  now = () => performance.now(), rendererBusy = () => false,
  batchSize = batchFor} = {}) {
  const jobs = [], batch = new Map(), initialized = new WeakSet();
  // A batch fills over as many tasks as it needs, then waits as a whole.
  let scheduled = false, stopped = false, full = false;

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
    if (!jobs.length) full = true;
    if (batch.size && full || !batch.size && jobs.length) {
      if ([...batch.keys()].some(program => !programReady(program)) || rendererBusy()) {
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
      batch.clear(); full = false;
      if (linkedBatch && jobs.length) {
        // Give the animation loop a chance to draw and capture with an idle
        // driver before feeding it again.
        scheduleWork(FRAME_INTERVAL_MS);
        return;
      }
    }
    const deadline = now() + CPU_SLICE_MS;
    const priorityOf = job => typeof job.priority === 'function' ? job.priority() : job.priority;
    jobs.sort((a, b) => priorityOf(a) - priorityOf(b));
    let gated = false;
    // Only the time slice bounds a task: a house is tens of thousands of cheap
    // steps, and each task costs a frame while the picture draws.
    while (jobs.length) {
      const job = jobs.find(job => !job.eligible || job.eligible());
      if (!job) { gated = full = true; break; }
      try {
        const {done, value: program} = job.iterator.next();
        if (done) {
          if (batch.size) { full = true; break; }
          finish(job, null, true);
          break;
        }
        else if (program && !initialized.has(program)) batch.set(program, job);
      } catch (error) { finish(job, error); }
      if (batch.size >= batchSize(priorityOf(job))) { full = true; break; }
      if (now() >= deadline) break;
    }
    if (jobs.length || batch.size) scheduleWork(full || gated ? 10 : 0);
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
