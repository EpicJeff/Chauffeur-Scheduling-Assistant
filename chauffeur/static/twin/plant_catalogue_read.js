function catalogueFault(catalogue, key) {
  if (!Number.isSafeInteger(catalogue?.revision) || catalogue.revision < 0) return 'invalid catalogue revision';
  const entries = catalogue?.[key];
  if (!entries || typeof entries !== 'object' || Array.isArray(entries)) return `invalid ${key} record map`;
  for (const [id, record] of Object.entries(entries)) {
    if (record?.id !== id) return 'record ID does not match its key';
    if (!Number.isSafeInteger(record.revision)) return 'record is missing a valid integer revision';
  }
  return null;
}

export function validPlantCatalogue(catalogue, key) {
  return !catalogueFault(catalogue, key);
}

export function plantCatalogueValidator(key, label) {
  const reported = new Set();
  return (catalogue, status) => {
    const fault = catalogueFault(catalogue, key);
    if (!fault) reported.clear();
    else if (status === 200 && !reported.has(fault)) {
      reported.add(fault);
      console.error(`${label} catalogue rejected: ${fault}.`);
    }
    return !fault;
  };
}

// Retry quickly while the first read is unanswered. A list or access refusal
// settles startup and starts the ordinary poll. Focus and server events can read sooner.
export function plantReadSchedule(check, signal, required) {
  const delays = [1000, 2000, 4000, 8000, 15000];
  let resolveFirst, answered = false, attempt = 0, retry, poll;
  const first = new Promise(resolve => { resolveFirst = resolve; });
  function settle() {
    if (answered) return;
    answered = true;
    clearTimeout(retry);
    resolveFirst();
    if (!required && !signal.aborted) poll = setInterval(check, 60000);
  }
  signal.addEventListener('abort', () => {
    clearInterval(poll);
    settle();
  }, {once: true});
  return {
    first,
    settle,
    reading: () => clearTimeout(retry),
    retry() {
      if (!required && !answered && !signal.aborted)
        retry = setTimeout(check, delays[Math.min(attempt++, delays.length - 1)]);
    }
  };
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
          result.response.ok && valid(result.catalogue, result.response.status)) return result;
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
