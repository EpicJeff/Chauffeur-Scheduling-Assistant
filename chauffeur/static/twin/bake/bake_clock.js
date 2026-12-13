import { versioned } from './lightmap_material.js';

let worker, readyTimer, attempted = false, nextId = 0;
const pending = new Map();
function fail(reason) {
  if (worker === null) return;
  console.warn('Bake timers fell back to the page clock:', reason);
  clearTimeout(readyTimer);
  worker?.terminate();
  worker = null;
  for (const task of pending.values()) {
    task.timer = task.repeat ? setInterval(task.fn, task.ms) : setTimeout(task.fn, task.ms);
  }
  pending.clear();
}
function timerWorker() {
  if (!attempted) {
    attempted = true;
    try {
      worker = new Worker(versioned('./bake_clock_worker.js', import.meta.url), { type: 'module' });
      worker.onerror = () => fail('error');
      worker.onmessageerror = () => fail('messageerror');
      worker.onmessage = ({ data }) => {
        clearTimeout(readyTimer);
        const id = data?.id;
        const task = pending.get(id);
        if (!task) return;
        if (!task.repeat) pending.delete(id);
        task.fn();
      };
      readyTimer = setTimeout(() => fail('no ready'), 2000);
    } catch { fail('error'); }
  }
  return worker;
}

export function sleep(ms) {
  const w = timerWorker();
  if (!w) return new Promise(resolve => setTimeout(resolve, ms));
  return new Promise(resolve => {
    const id = ++nextId;
    pending.set(id, { fn: resolve, ms });
    try { w.postMessage({ kind: 'sleep', id, ms }); } catch { fail('post failed'); }
  });
}

export function every(ms, fn) {
  const w = timerWorker();
  if (!w) { const timer = setInterval(fn, ms); return () => clearInterval(timer); }
  const id = ++nextId;
  const task = { fn, repeat: true, ms, timer: null };
  pending.set(id, task);
  try { w.postMessage({ kind: 'every', id, ms }); } catch { fail('post failed'); }
  return () => {
    pending.delete(id);
    if (worker === w) w.postMessage({ kind: 'stop', id });
    else clearInterval(task.timer);
  };
}

export function yieldTask() {
  return new Promise(resolve => {
    const channel = new MessageChannel();
    channel.port1.onmessage = () => { channel.port1.close(); channel.port2.close(); resolve(); };
    channel.port2.postMessage(null);
  });
}
