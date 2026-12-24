export function encoderCount() {
  return Math.max(1, Math.min(4, (globalThis.navigator?.hardwareConcurrency || 2) - 2));
}

function codecWorker(url, onDeath) {
  const worker = new Worker(url);
  const pending = new Map();
  let serial = 0;
  worker.onmessage = ({data}) => {
    const job = pending.get(data.id);
    if (!job) return;
    pending.delete(data.id);
    if (data.error) job.reject(new Error(data.error));
    else job.resolve(data.result);
  };
  function stop(error = new Error('Lightmap worker stopped.')) {
    worker.terminate();
    for (const job of pending.values()) job.reject(error);
    pending.clear();
  }
  worker.onerror = event => {
    stop(new Error(event.message || 'Lightmap worker failed.'));
    onDeath();
  };
  worker.onmessageerror = worker.onerror;
  return {
    get load() { return pending.size; },
    call(kind, data) {
      return new Promise((resolve, reject) => {
        const id = ++serial;
        pending.set(id, {resolve, reject});
        try {
          // Callers retain their channel buffers.
          worker.postMessage({id, kind, ...data});
        } catch (error) { pending.delete(id); reject(error); }
      });
    },
    stop
  };
}

export function workerCodec({pageReaders = 1} = {}) {
  const plain = new URL('./codec_worker.js', import.meta.url).href;
  let url = plain;
  try { if (import.meta.resolve) url = import.meta.resolve(plain); } catch { /* Use the plain URL. */ }
  const encoders = new Set(), decoders = new Set(), limit = encoderCount();
  let stopped = false;
  function startDecoder() {
    const decoder = codecWorker(url, () => decoders.delete(decoder));
    decoders.add(decoder);
    return decoder;
  }
  startDecoder();
  function read(kind, data) {
    if (stopped) return Promise.reject(new Error('Lightmap worker stopped.'));
    let decoder;
    for (const candidate of decoders) if (!decoder || candidate.load < decoder.load) decoder = candidate;
    if (!decoder || decoder.load && decoders.size < pageReaders) decoder = startDecoder();
    return decoder.call(kind, data);
  }
  function stopEncoders() {
    for (const worker of encoders) worker.stop();
    encoders.clear();
  }
  return {
    async encode(job) {
      if (stopped) throw new Error('Lightmap worker stopped.');
      let worker;
      for (const candidate of encoders) if (!worker || candidate.load < worker.load) worker = candidate;
      if (!worker || worker.load && encoders.size < limit) {
        worker = codecWorker(url, () => encoders.delete(worker));
        encoders.add(worker);
      }
      return worker.call('encode', {job});
    },
    decode: bytes => read('decode', {bytes}),
    transcode: (bytes, format) => read('transcode', {bytes, format}),
    stopEncoders,
    stop() {
      stopped = true;
      for (const decoder of decoders) decoder.stop();
      decoders.clear(); stopEncoders();
    }
  };
}
