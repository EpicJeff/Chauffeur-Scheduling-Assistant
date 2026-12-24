export function validPlantCatalogue(catalogue, key) {
  const entries = catalogue?.[key];
  return Number.isSafeInteger(catalogue?.revision) && catalogue.revision >= 0 &&
    entries && typeof entries === 'object' && !Array.isArray(entries) &&
    Object.entries(entries).every(([id, record]) => record?.id === id && Number.isSafeInteger(record.revision));
}

export async function readPlantCatalogue(api, path, halt, timeout, label) {
  let signal, deadline, relay, abort;
  if (AbortSignal.any && AbortSignal.timeout) {
    signal = AbortSignal.any([halt, AbortSignal.timeout(timeout)]);
  } else {
    const limit = new AbortController();
    relay = () => limit.abort(halt.reason);
    if (halt.aborted) relay();
    else halt.addEventListener('abort', relay, { once: true });
    deadline = setTimeout(() => limit.abort(new DOMException(`${label} read timed out`, 'TimeoutError')), timeout);
    signal = limit.signal;
  }
  try {
    signal.throwIfAborted();
    // The deadline also covers a response body or a transport that ignores abort.
    return await Promise.race([
      (async () => {
        const response = await api(path, { signal });
        return { response, catalogue: response.ok ? await response.json() : null };
      })(),
      new Promise((_, reject) => {
        abort = () => reject(signal.reason);
        if (signal.aborted) abort();
        else signal.addEventListener('abort', abort, { once: true });
      }),
    ]);
  } finally {
    clearTimeout(deadline);
    if (relay) halt.removeEventListener('abort', relay);
    if (abort) signal.removeEventListener('abort', abort);
  }
}

export async function readRequiredPlants(read, signal, valid) {
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const result = await read(30000);
      signal.throwIfAborted();
      if ([401, 403].includes(result.response.status) ||
          result.response.ok && valid(result.catalogue)) return result;
    } catch (error) {
      if ([401, 403].includes(error.status)) throw error;
      signal.throwIfAborted();
    }
    if (attempt < 2) {
      await new Promise((resolve, reject) => {
        const abort = () => { clearTimeout(timer); reject(signal.reason); };
        const timer = setTimeout(() => {
          signal.removeEventListener('abort', abort);
          resolve();
        }, 2000);
        signal.addEventListener('abort', abort, { once: true });
      });
    }
  }
  throw new Error('Could not load the plants for this house. Try the bake again.');
}
