import { versioned } from './lightmap_material.js';

let worker, attempted = false, nextId = 0;
const pending = new Map();
function timerWorker() {
  if (!attempted) {
    attempted = true;
    try {
      worker = new Worker(versioned('./bake_clock_worker.js', import.meta.url), { type: 'module' });
      worker.onmessage = ({ data: { id } }) => {
        const task = pending.get(id);
        if (!task) return;
        if (!task.repeat) pending.delete(id);
        task.fn();
      };
    } catch { worker = null; }
  }
  return worker;
}

export function sleep(ms) {
  const w = timerWorker();
  if (!w) return new Promise(resolve => setTimeout(resolve, ms));
  return new Promise(resolve => {
    const id = ++nextId;
    pending.set(id, { fn: resolve });
    w.postMessage({ kind: 'sleep', id, ms });
  });
}

export function every(ms, fn) {
  const w = timerWorker();
  if (!w) { const timer = setInterval(fn, ms); return () => clearInterval(timer); }
  const id = ++nextId;
  pending.set(id, { fn, repeat: true });
  w.postMessage({ kind: 'every', id, ms });
  return () => { pending.delete(id); w.postMessage({ kind: 'stop', id }); };
}

export function yieldTask() {
  return new Promise(resolve => {
    const channel = new MessageChannel();
    channel.port1.onmessage = () => { channel.port1.close(); channel.port2.close(); resolve(); };
    channel.port2.postMessage(null);
  });
}
