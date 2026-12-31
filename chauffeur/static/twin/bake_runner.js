import { runCookedJob } from './cooked/cook_job.js';
import { loadingBakeStatus } from './bake/progress.js';
import { exportBakedHouse, localBakeBridge, runBakedJob } from './baked/bake_job.js';

const UPDATE_RELOADS = 'chf.bake-runner.update-reloads';
const BAKED_MESSAGE = 'chf.bake-runner.baked-message:';
const HOUSE_ASSET = /^api\/house\/twin\/(imports|library|kit|materials)\/.+/;
const HOUSE_BAKE = /^api\/house\/(atlases\/.+|(?:bakes|looks)(?:\/.*)?)$/;
const MODEL_ASSET = /^api\/house\/(?:models\/([^/]+)$|twin\/(?:imports|library)\/([^/]+)\/)/;
const START_DEADLINE = Symbol('start house download deadline');

// Keep native body readers and clone semantics, including streaming and the
// normal tee when a caller explicitly clones. Forward the fetch-only metadata.
function withFetchMetadata(body, response) {
  for (const name of ['url', 'type', 'redirected', 'headers']) {
    Object.defineProperty(body, name, { value: response[name] });
  }
  Object.defineProperty(body, 'clone', {
    value() { return withFetchMetadata(Response.prototype.clone.call(this), response); },
  });
  return body;
}

function trackDownload(response, signal, idleMs, release, onBytes) {
  const reader = response.body.getReader();
  let idle, finished = false, output;
  const finish = () => {
    finished = true;
    clearTimeout(idle);
    signal?.removeEventListener('abort', abort);
    release();
  };
  const cancel = reason => {
    const closing = reader.cancel(reason);
    finish();
    return closing;
  };
  const fail = error => {
    if (finished) return;
    output.error(error);
    cancel(error).catch(() => {});
  };
  const abort = () => fail(signal.reason);
  // A discarded response (or one left partway through) must hand back its
  // connection. Time only the wait for the consumer, never a pending read.
  const armIdle = () => {
    idle = setTimeout(() => fail(new DOMException('House download body was left unread', 'TimeoutError')), idleMs);
  };
  const body = new ReadableStream({
    type: 'bytes',
    start(controller) { output = controller; },
    async pull(controller) {
      clearTimeout(idle);
      try {
        const { done, value } = await reader.read();
        if (finished) return;
        if (done) {
          controller.close();
          controller.byobRequest?.respond(0);
          finish();
        }
        else {
          if (value.byteLength) onBytes?.();
          controller.enqueue(value); armIdle();
        }
      } catch (error) { fail(error); }
    },
    cancel,
  });
  reader.closed.catch(fail);
  armIdle();
  if (signal?.aborted) abort();
  else signal?.addEventListener('abort', abort, { once: true });
  return withFetchMetadata(new Response(body, {
    status: response.status, statusText: response.statusText, headers: response.headers,
  }), response);
}

// Only the bake page uses this queue. Leave two of the browser's six HTTP/1.1
// connections available for reports, leases and other short requests.
export function limitHouseDownloads(request, appURL, { idleMs = 60000, onBytes } = {}) {
  const app = new URL(appURL), queue = [];
  let active = 0;
  function pump() {
    while (active < 4 && queue.length) {
      const start = queue.shift();
      active++;
      start();
    }
  }
  return (input, init) => {
    const url = new URL(input.url || input, app);
    const method = init?.method ?? input.method ?? 'GET';
    const path = url.pathname.slice(app.pathname.length);
    const startDeadline = init?.[START_DEADLINE];
    const initForRequest = () => {
      if (!startDeadline) return init;
      const {[START_DEADLINE]: _, ...options} = init;
      return {...options, signal: startDeadline()};
    };
    if (method.toUpperCase() !== 'GET' || url.origin !== app.origin || !url.pathname.startsWith(app.pathname) ||
        !(HOUSE_ASSET.test(path) || HOUSE_BAKE.test(path) || MODEL_ASSET.test(path))) return request(input, initForRequest());
    const queuedSignal = init?.signal === undefined ? input.signal : init.signal;
    return new Promise((resolve, reject) => {
      const abort = () => {
        queue.splice(queue.indexOf(start), 1);
        reject(queuedSignal.reason);
      };
      const start = async () => {
        queuedSignal?.removeEventListener('abort', abort);
        const release = () => { active--; pump(); };
        try {
          const options = initForRequest();
          const signal = options?.signal === undefined ? queuedSignal : options.signal;
          const response = await request(input, options);
          if (response.ok && response.body) {
            resolve(trackDownload(response, signal, idleMs, release, onBytes));
            return;
          }
          resolve(response);
        } catch (error) { reject(error); }
        release();
      };
      if (queuedSignal?.aborted) { reject(queuedSignal.reason); return; }
      queue.push(start);
      queuedSignal?.addEventListener('abort', abort, { once: true });
      pump();
    });
  };
}

function bakeModelDownloads(parent) {
  const controller = new AbortController(), {signal} = controller;
  const pending = new Set(), transfers = new Set(), names = new Map(), omitted = new Set();
  let timer, failure;
  const abort = () => { clearTimeout(timer); controller.abort(parent.reason); };
  if (parent.aborted) abort();
  else parent.addEventListener('abort', abort, {once:true});
  const fail = message => {
    clearTimeout(timer);
    failure = new Error(message);
    controller.abort(failure);
  };
  const name = id => names.get(id) || id;
  const onBytes = () => {
    clearTimeout(timer);
    if (transfers.size && !signal.aborted) timer = setTimeout(() => {
      fail(`No download progress for 3 minutes while loading ${name(transfers.values().next().value.id)}.`);
    }, 180000);
  };
  const run = async (id, label, load, disposeModel) => {
    if (omitted.has(id) || signal.aborted) return null;
    if (label) names.set(id, label);
    const entry = {id};
    pending.add(entry);
    let cancel;
    try {
      const stopped = new Promise(resolve => {
        cancel = () => resolve(null);
        signal.addEventListener('abort', cancel, {once:true});
      });
      const loaded = load().then(model => {
        if (model && (signal.aborted || omitted.has(id))) {
          disposeModel(model);
          return null;
        }
        return model;
      });
      const model = await Promise.race([loaded, stopped]);
      if (signal.aborted) return null;
      if (model && !omitted.has(id)) return model;
    } catch {
      if (signal.aborted) return null;
      // A completed download that cannot be decoded is unusable.
    } finally {
      signal.removeEventListener('abort', cancel);
      pending.delete(entry);
    }
    omitted.add(id);
    return null;
  };
  const download = async (path, method, read) => {
    const match = MODEL_ASSET.exec(path);
    const id = match && decodeURIComponent(match[1] || match[2]);
    if (method !== 'GET' || !id) return read();
    signal.throwIfAborted();
    if (![...pending].some(entry => entry.id === id)) return read();
    const transfer = {id};
    transfers.add(transfer);
    if (transfers.size === 1) onBytes();
    try {
      for (let attempt = 0; ; attempt++) {
        signal.throwIfAborted();
        try {
          const response = await read(signal);
          if (response.status === 404) return response;
          if (response.status >= 500 && response.status < 600) {
            response.body?.cancel().catch(() => {});
            throw new Error(`HTTP ${response.status}`);
          }
          if (!response.ok) {
            fail(`Could not download ${name(id)} (HTTP ${response.status}).`);
            throw failure;
          }
          if (!response.body) return response;
          // Buffer one attempt so a broken body can be retried before a loader
          // receives a partial file. The queue still tracks bytes as they arrive.
          return withFetchMetadata(new Response(await response.blob(), {
            status: response.status, statusText: response.statusText, headers: response.headers,
          }), response);
        } catch (error) {
          signal.throwIfAborted();
          if (attempt) {
            fail(`Could not download ${name(id)} after two attempts.`);
            throw failure;
          }
          await new Promise(resolve => {
            const done = () => {
              clearTimeout(delay);
              signal.removeEventListener('abort', done);
              resolve();
            };
            const delay = setTimeout(done, 2000);
            signal.addEventListener('abort', done, {once:true});
          });
        }
      }
    } finally {
      transfers.delete(transfer);
      if (!transfers.size) clearTimeout(timer);
    }
  };
  return {signal, onBytes, run, download,
    label: (id, label) => { if (label) names.set(id, label); },
    check: () => { if (failure) throw failure; },
    message: () => {
      if (!omitted.size) return null;
      const labels = [...omitted].sort().slice(0, 5).map(name);
      const more = omitted.size - labels.length;
      return 'Baked without the shadows of: ' + labels.join(', ') + (more ? ` and ${more} more` : '');
    },
    dispose() { abort(); parent.removeEventListener('abort', abort); }
  };
}

// This module has no eager viewer imports: launch codes are stripped before any
// assets load, and the controller can run under Node with a fake bake adapter.
export function credentials(location, history) {
  const url = new URL(location.href), runner = url.searchParams.get('runner') || 'pc';
  url.searchParams.delete('runner_code');
  history.replaceState(null, '', url.href);
  return { runner };
}

export function runnerFetch({ base, href, fetch: request, on401 = () => {} }) {
  const app = new URL(base, href);
  return async (path, init = {}) => {
    const isRequest = typeof Request !== 'undefined' && path instanceof Request;
    const url = new URL(isRequest ? path.url : path, app);
    const headers = new Headers(init.headers || (isRequest ? path.headers : undefined));
    const response = await request(isRequest ? path : url.href, { ...init, headers, credentials: 'same-origin' });
    if (response.status === 401) {
      response.body?.cancel().catch(() => {});
      on401();
      throw Object.assign(new Error('Runner token refused'), { status: 401 });
    }
    return response;
  };
}

export function snapshotAPI(api, house) {
  return (path, init = {}) => {
    if (!init.method || init.method === 'GET') {
      const name = String(path).split('?')[0];
      const value = name === 'api/house/live' ? house.live : name === 'api/house/twin' ? house
        : name === 'api/house/twin/revision' ? house.revision : undefined;
      if (value !== undefined) return Promise.resolve(new Response(JSON.stringify(value), { headers: { 'Content-Type': 'application/json' } }));
    }
    return api(path, init);
  };
}

export function progressReporter(send, now = Date.now) {
  let last = -Infinity, lastPhase, tail = Promise.resolve();
  return (state, lightFinished = false) => {
    const phase = state.phase?.replace(/^loading:\d+$/, 'loading');
    if (!lightFinished && phase === lastPhase && now() - last < 2000) return tail;
    lastPhase = phase;
    last = now();
    tail = tail.catch(() => {}).then(() => send(state));
    return tail;
  };
}

// The kit and stored manifest GETs go through the house download queue.
export function houseJSON(api, path) {
  return json(api, path, undefined, true);
}

async function json(api, path, body, queued = false) {
  let signal;
  const start = () => signal = AbortSignal.timeout(15000);
  try {
    const deadline = queued ? {[START_DEADLINE]: start} : {signal: start()};
    const response = await api(path, { ...deadline, ...(body === undefined ? {} :
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    if (!response.ok) throw Object.assign(new Error(`The app returned HTTP ${response.status}.`), { status: response.status });
    return await response.json();
  } catch (error) {
    if (!error.status && (signal?.aborted || error.name === 'TimeoutError'))
      throw Object.assign(new Error('The app did not answer in time.'), { retryable: true });
    if (error.name === 'TypeError')
      throw Object.assign(new Error('Could not reach the app.'), { retryable: true });
    if (error.name === 'SyntaxError') throw new Error('The app returned an unreadable response.');
    throw error;
  }
}

function errorText(error) {
  const message = String(error.message || error);
  return error.name === 'TimeoutError' || /signal timed out/i.test(message) ? 'The app did not answer in time.' : message;
}

// Navigation failures must be retried from this live document, not a Chrome error page.
export async function probeThenReload({ location = globalThis.location, fetch = globalThis.fetch,
  status = () => {}, sleep = ms => new Promise(resolve => setTimeout(resolve, ms)) } = {}) {
  for (;;) {
    let code;
    try { code = (await fetch(location.href, { cache: 'no-store', credentials: 'same-origin' })).status; }
    catch (error) { code = error.status; }
    if (code === 200) { location.reload(); return; }
    status(code === 401 ? 'Runner token refused' : 'app unreachable' + (code ? ` (HTTP ${code})` : ''));
    await sleep(code === 401 ? 60000 : 10000);
  }
}

export function gpuRenderer(document = globalThis.document) {
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl) return null;
  try {
    const debug = gl.getExtension('WEBGL_debug_renderer_info');
    return String(gl.getParameter(debug ? debug.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
  } finally { gl.getExtension('WEBGL_lose_context')?.loseContext(); }
}

export async function waitForHouse(view, sleep = ms => new Promise(resolve => setTimeout(resolve, ms)), signal) {
  while (!signal?.aborted && houseSettling(view)) await sleep(50);
  if (!signal?.aborted && view.yardError) throw view.yardError;
}

const houseSettling = view => !view.ready || view.houseSettling || view.yardSettling;

function bakeProgress({done, total, baked, phase = total ? 'bake' : 'preparing'}) {
  const bakedIds = [...new Set(baked)];
  return {done, total, phase, baked: bakedIds.length, baked_ids: bakedIds};
}

export async function waitForBake(controller, { expectedKey, signal, report, readManifest, now = Date.now,
  replaced = () => false, rebuilding = () => false,
  sleep = ms => new Promise(resolve => setTimeout(resolve, ms)) }) {
  let lastManifest = -Infinity, retried = false;
  while (!signal.aborted && !replaced()) {
    if (rebuilding()) { await sleep(100); continue; }
    const state = controller.state();
    if (state.stopped) throw new Error('The PC bake stopped before it finished.');
    if (state.error) throw Object.assign(new Error(state.error), state.mismatch || {});
    if (state.blocked && !state.blocked.startsWith('Checking')) throw new Error(state.blocked);
    await report(bakeProgress(state));
    if (signal.aborted || replaced()) return;
    const afterReport = controller.state();
    if (rebuilding() || afterReport.stopped || afterReport.error) continue;
    if (!afterReport.checking && !afterReport.baking && !afterReport.paused && afterReport.retryAt == null) {
      if (afterReport.settled && afterReport.key === expectedKey) {
        if (now() - lastManifest < 1000) { await sleep(100); continue; }
        lastManifest = now();
        let manifest;
        try { manifest = await readManifest(); }
        catch (error) { if (!replaced() && !signal.aborted && error.status !== 404) throw error; }
        if (signal.aborted || replaced()) return;
        const current = controller.state();
        if (current.stopped || rebuilding()) continue;
        if (!current.settled || current.key !== expectedKey) { await sleep(100); continue; }
        if (manifest?.complete === true) return;
      }
      if (retried) throw new Error('The PC bake did not finish every light.');
      retried = true;
      controller.start();
    }
    await sleep(100);
  }
}

export function createRunner({ api, runner, version, updateStorage, mount, bake, status, reload, now = Date.now, renderer = () => '',
  sleep = ms => new Promise(resolve => setTimeout(resolve, ms)), lastError = '', rememberError = () => {},
  lastMessage = '', rememberMessage = () => {}, bridge, bakerScripts, exportBaked = exportBakedHouse }) {
  const pageId = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte =>
    byte.toString(16).padStart(2, '0')).join('');
  let refused = false, active = null, hardwareRenderer = null;
  let pendingDelete = null, bridgeFailures = 0;
  lastError = errorText(lastError);
  const saveError = error => { lastError = errorText(error).slice(0, 300); rememberError(lastError); return lastError; };
  function refuse() { refused = true; active?.abort(); status('Runner token refused'); }
  const assertAuth = () => { if (refused) throw Object.assign(new Error('Runner token refused'), { status: 401 }); };
  async function removeBridgeJob(id) {
    pendingDelete = id;
    await bridge('/jobs/' + encodeURIComponent(id), {method: 'DELETE'});
    pendingDelete = null;
    try { updateStorage?.removeItem(BAKED_MESSAGE + id); } catch { /* Optional message on reload. */ }
  }
  async function step() {
    let mounted = null, timer = null, fault = null, job = null, lostJob = false;
    let resumed, isBaked = false, isCooked = false, uploaded = false;
    const release = () => { const scene = mounted; mounted = null; scene?.dispose(); };
    refused = false;
    try {
      let baker, gpu;
      if (bridge) {
        let health;
        try { health = await bridge('/'); bridgeFailures = 0; }
        catch (error) { if (!error.connectionLost || ++bridgeFailures < 3) throw error; }
        const deleting = pendingDelete;
        if (health) {
          if (deleting) await removeBridgeJob(deleting);
          baker = health.baker === 'no-blender' ? 'no-blender'
            : health.baker === 'ready' && bakerScripts && health.scripts === bakerScripts ? 'ready' : 'old-launcher';
        }
        if (health?.job && health.job.id !== deleting) {
          const bridgeJob = health.job;
          const {active: queued} = await json(api, 'api/house/bake-queue');
          if (queued?.id === bridgeJob.id && queued.kind === 'baked' && queued.state === 'running' && queued.claimed_by === runner) {
            if (bridgeJob.state === 'receiving') await removeBridgeJob(bridgeJob.id);
            else resumed = bridgeJob;
            job = queued;
          } else await removeBridgeJob(bridgeJob.id);
        }
      }
      if (!resumed) {
        gpu = hardwareRenderer ?? renderer();
        if (gpu === null || /SwiftShader|llvmpipe|Microsoft Basic Render|WARP/i.test(gpu)) {
          status(`No GPU: ${gpu === null ? 'WebGL2 unavailable' : gpu}`); await sleep(60000); return;
        }
        if (gpu) hardwareRenderer = gpu;
      }
      const claim = job ? {job} : await json(api, 'api/house/bake-queue/claim', { runner, version, page_id: pageId,
        kinds: baker === 'ready' ? ['lightmap', 'baked', 'cooked'] : ['lightmap', 'cooked'], ...(baker && {baker}) });
      if (claim.reload === true) {
        const attempts = Number(updateStorage?.getItem(UPDATE_RELOADS)) || 0;
        status('Updating to the new version');
        await sleep(attempts >= 3 ? 60000 : 1000);
        updateStorage?.setItem(UPDATE_RELOADS, String(attempts + 1));
        await reload();
        return 'reload';
      }
      updateStorage?.removeItem(UPDATE_RELOADS);
      ({ job } = claim);
      if (!job) { status('idle' + (gpu ? `; ${gpu}` : '') + (lastError ? `; last error: ${lastError}` : '') + (lastMessage ? `; ${lastMessage}` : '')); await sleep(10000); return; }
      isBaked = job.kind === 'baked';
      isCooked = job.kind === 'cooked';
      uploaded = resumed?.state === 'done';
      lastMessage = ''; rememberMessage(lastMessage);
      active = new AbortController();
      const controller = active, { signal } = controller;
      const path = `api/house/bake-queue/jobs/${encodeURIComponent(job.id)}`;
      let current = { done: 0, total: 0, phase: isCooked ? 'cooked:house' : isBaked ? 'baked:house' : 'loading' };
      if (resumed) {
        current = {done: resumed.done, total: resumed.total,
          phase: ['uploading', 'done'].includes(resumed.state) ? 'baked:upload' : 'baked:light'};
      }
      let lastHeartbeat = now();
      let committed = resumed && ['uploading', 'done'].includes(resumed.state);
      let confirmedPhase;
      const progress = progressReporter(async state => {
        assertAuth();
        if (fault) throw fault;
        status(loadingBakeStatus(state.phase, state) || `Job ${job.id}, round ${job.round}: ${state.done}/${state.total} ${state.phase}`);
        try {
          const answer = await json(api, path + '/progress', { runner, ...state });
          lastHeartbeat = now();
          confirmedPhase = state.phase;
          if (answer.cancel && !((isBaked || isCooked) && committed)) active.abort();
        } catch (error) {
          if (error.status === 401) { refuse(); throw error; }
          if (error.status === 409) {
            lostJob = true;
            fault = error;
          } else if (now() - lastHeartbeat >= 300000) {
            fault = new Error('The app did not answer for 5 minutes.');
          }
          if (fault) { active.abort(); throw fault; }
        }
      }, now);
      const report = (state, finished = false) => { current = state; return progress(state, finished); };
      const beginCommit = async (extra = {}) => {
        const delays = [1000, 3000];
        const started = now();
        let waited = 0;
        const payload = { runner, ...(extra?.cookedKey !== undefined ? { cookedKey: extra.cookedKey } : {}) };
        for (let attempt = 0; !signal.aborted; attempt++) {
          try {
            const answer = await json(api, path + '/begin-commit', payload);
            if (answer.commit === false) controller.abort();
            if (typeof answer.commit !== 'boolean') throw new Error('The app did not confirm the lighting save.');
            if (answer.commit) { committed = true; lastHeartbeat = now(); }
            return answer.commit && !signal.aborted;
          } catch (error) {
            if (error.status === 401) { refuse(); throw error; }
            if (error.status === 409) { lostJob = true; fault = error; controller.abort(); throw error; }
            if (signal.aborted) return false;
            if (!(error.retryable || error.status >= 500 && error.status < 600)) throw error;
            const remaining = 300000 - Math.max(waited, now() - started);
            if (isBaked ? remaining <= 0 : attempt >= delays.length) throw error;
            const delay = isBaked ? Math.min(delays[attempt] ?? 5000, remaining) : delays[attempt];
            await sleep(delay); waited += delay;
          }
        }
        return false;
      };
      let error = null, ok = false, mismatch = null, bakedIds, bakedKey, bakedMessage, cookedResult;
      try { if (resumed) bakedMessage = updateStorage?.getItem(BAKED_MESSAGE + job.id); }
      catch { /* The result can be saved without the warning after a reload. */ }
      const readHouse = () => json(api, path + '/house').catch(error => {
        if (error.status === 409) lostJob = true;
        throw error;
      });
      const mountHouse = async house => {
        signal.throwIfAborted();
        const snapshot = snapshotAPI(api, house);
        mounted = await mount(house, snapshot, count => {
          if (signal.aborted || isBaked || isCooked) return;
          current = {done: 0, total: 0, phase: `loading:${count}`};
          progress(current).catch(() => {});
        }, signal, job.kind);
        assertAuth(); if (fault) throw fault;
        return snapshot;
      };
      try {
        const lamp = isBaked || isCooked ? null : await readHouse();
        await report(current);
        // Heartbeats cover kit/model/atlas loading too, not just the GPU loop.
        timer = setInterval(() => {
          // A stalled main thread is not a failed heartbeat: try sending first.
          progress(current).catch(() => {}); // Terminal replies already abort in progress().
        }, 2000);
        if (isCooked && !signal.aborted) {
          cookedResult = await runCookedJob({api, report, signal, beginCommit, release, sleep, now,
            prepare: async () => {
              const house = await readHouse();
              const snapshot = await mountHouse(house);
              return {view: mounted.view, house, prepareLive: async () => {
                const {mountLive} = await import('./live/live.js');
                const live = await mountLive(mounted.view, {api:snapshot, layout:house.live, liveUpdates:false});
                if (!live) throw new Error('Could not prepare the published house lamps.');
              }, check: settled => {
                mounted.check?.();
                if (settled && mounted.message?.()) throw new Error('Could not load every model for the cooked house. ' + mounted.message());
              }};
            }});
          uploaded = !!cookedResult.cookedKey;
          ok = !signal.aborted;
        } else if (isBaked && !signal.aborted) {
          if (!bridge) throw new Error('Run install.ps1 again on the bake PC.');
          bakedKey = await runBakedJob({bridge, job, resumed, report, signal, beginCommit, release, sleep, now,
            saveMessage: message => {
              bakedMessage = message;
              try { updateStorage?.setItem(BAKED_MESSAGE + job.id, message); } catch { /* Optional message on reload. */ }
            },
            prepare: async exporting => {
              const house = await readHouse();
              const snapshot = await mountHouse(house);
              await waitForHouse(mounted.view, undefined, signal);
              mounted.check?.();
              let waited = 0;
              do {
                signal.throwIfAborted();
                await exporting();
                if (confirmedPhase === 'baked:export') break;
                if (waited >= 300000) throw new Error('The app did not answer for 5 minutes.');
                await sleep(2000); waited += 2000;
              } while (true);
              signal.throwIfAborted();
              return exportBaked(mounted, house, snapshot, signal);
            },
          });
          uploaded = !!bakedKey;
          assertAuth(); if (fault) throw fault;
          ok = !signal.aborted && !!bakedKey;
        } else if (!signal.aborted) {
          const snapshot = await mountHouse(lamp);
          if (!active.signal.aborted) {
            current = { ...current, phase: 'preparing' };
            status(loadingBakeStatus(current.phase));
            await bake(mounted.view, snapshot, report, active.signal, {
              expectedKey: job.key, jobId: job.id, forceRound: job.force === true ? job.id : null, beginCommit,
              setBakedIds: ids => { bakedIds = ids; }
            });
            assertAuth(); if (fault) throw fault;
            ok = !active.signal.aborted;
          }
        }
      } catch (failure) {
        if (failure.status === 401 || lostJob) throw failure;
        if (!signal.aborted || failure !== signal.reason) error = saveError(failure);
        if (failure.message?.startsWith('key-mismatch: ') && Array.isArray(failure.parts))
          mismatch = {key: failure.key, parts: failure.parts};
      }
      if (isBaked && bridge && !ok && !uploaded) {
        try { await removeBridgeJob(job.id); } catch (failure) { status(errorText(failure)); }
      }
      clearInterval(timer); timer = null;
      try { await progress(current); } // Drain any in-flight heartbeat before finishing.
      catch (failure) {
        if (failure.status === 401 || lostJob) throw failure;
        if (!uploaded) { ok = false; error = saveError(failure); mismatch = null; }
      }
      assertAuth();
      if (fault && !uploaded) { ok = false; error = saveError(fault); mismatch = null; }
      if (uploaded) { ok = true; error = null; }
      const message = isBaked ? bakedMessage : mounted?.message?.();
      let waited = 0, finishStarted = now();
      let receipt = false;
      for (;;) {
        try {
          const result = await json(api, path + '/finish', { runner, ok, baked: bakedIds?.length, baked_ids: bakedIds,
            ...(bakedKey ? {bakedKey} : {}), ...cookedResult,
            ...(error ? {error} : {}), ...(mismatch ? {mismatch} : {}), ...(message ? {message} : {}) });
          if (result.state === 'done' && result.baked !== 0 && result.message) {
            lastMessage = result.message;
            rememberMessage(lastMessage);
            status(lastMessage);
          }
          receipt = true;
          break;
        }
        catch (failure) {
          if (failure.status === 401) throw failure;
          if (failure.status === 409) { receipt = true; break; } // No longer assigned here.
          status(errorText(failure));
          const remaining = 300000 - Math.max(waited, now() - finishStarted);
          if (remaining <= 0) { saveError(failure); break; }
          const delay = Math.min(waited ? 30000 : 10000, remaining);
          await sleep(delay); waited += delay;
        }
      }
      if (error) status(`Job ${job.id}, round ${job.round}: ${error}`);
      if (isBaked && bridge && uploaded && receipt) {
        try { await removeBridgeJob(job.id); } catch (failure) { status(errorText(failure)); }
      }
      release(); active = null;
      if (pendingDelete) { await sleep(2000); return; }
      await reload();
      return 'reload';
    } catch (error) {
      active?.abort();
      clearInterval(timer); timer = null; release();
      if (isBaked && bridge && job && (!uploaded || lostJob)) {
        try { await removeBridgeJob(job.id); } catch (failure) { status(errorText(failure)); }
      }
      if (error.status === 401 || refused) { refuse(); await sleep(60000); }
      else {
        status(lostJob ? 'This bake job is no longer assigned to this PC.' : saveError(error));
        if (job && !isBaked) { await reload(); return 'reload'; }
        await sleep(10000);
      }
    } finally { clearInterval(timer); release(); active = null; }
  }
  return { step, refuse };
}

// Same-app images authenticate through the session cookie. Keep this bridge
// through authenticated fetch and blob URLs for loaders that omit credentials.
// FileLoader, ImageBitmapLoader, HDR and atlas transport already use fetch.
export function installImageAuth(THREE, api, appURL) {
  const original = THREE.ImageLoader.prototype.load, app = new URL(appURL);
  THREE.ImageLoader.prototype.load = function (url, onLoad, onProgress, onError) {
    const resolved = new URL(this.manager.resolveURL((this.path || '') + url), app);
    if (resolved.origin !== app.origin || !resolved.pathname.startsWith(app.pathname + 'api/'))
      return original.call(this, url, onLoad, onProgress, onError);
    const image = document.createElementNS('http://www.w3.org/1999/xhtml', 'img');
    const manager = this.manager;
    manager.itemStart(url);
    api(resolved.href).then(async response => {
      if (!response.ok) throw new Error(`Image: HTTP ${response.status}`);
      const blob = URL.createObjectURL(await response.blob());
      image.onload = () => { URL.revokeObjectURL(blob); onLoad?.(image); manager.itemEnd(url); };
      image.onerror = error => { URL.revokeObjectURL(blob); onError?.(error); manager.itemError(url); manager.itemEnd(url); };
      image.src = blob;
    }).catch(error => { onError?.(error); manager.itemError(url); manager.itemEnd(url); });
    return image;
  };
  return () => { THREE.ImageLoader.prototype.load = original; };
}

export async function bootRunner() {
  const host = document.getElementById('runner-scene');
  const output = document.getElementById('runner-status');
  const { runner: name } = credentials(location, history);
  let runner;
  const nativeFetch = globalThis.fetch.bind(globalThis), app = new URL(window.chfBase, location.href);
  const bridge = localBakeBridge(sessionStorage, nativeFetch);
  let houseFiles, models;
  const request = limitHouseDownloads(
    runnerFetch({ base: window.chfBase, href: location.href, fetch: nativeFetch, on401: () => runner?.refuse() }),
    app, {onBytes: () => models?.onBytes()});
  // All viewer dependencies (including model loaders and atlas cache) inherit
  // the session cookie. API paths use base(); resolved fetch URLs stay resolved.
  globalThis.fetch = (input, init) => {
    const url = new URL(typeof input === 'string' ? input : input.url || input, location.href);
    const address = typeof input === 'string' ? url.href : input;
    if (url.origin !== app.origin || !url.pathname.startsWith(app.pathname)) return request(address, init);
    houseFiles?.(url);
    const path = url.pathname.slice(app.pathname.length);
    const read = signal => request(address, signal ? {...init, signal} : init);
    return models ? models.download(path, (init?.method ?? input.method ?? 'GET').toUpperCase(), read) : read();
  };
  const THREE = await import('three');
  installImageAuth(THREE, globalThis.fetch, app.href);
  const [{ mountTwin }, { mountBake }, { base }] = await Promise.all([
    import('./twin_view.js'), import('./bake/runtime.js'), import('./twin_library.js')]);
  const api = (path, init) => globalThis.fetch(base() + path, init);
  const errorKey = 'chf.bake-runner.error';
  const messageKey = 'chf.bake-runner.message';
  // v2.499.1213 remembers the stand-in's 409 as a bake error before reloading.
  if (sessionStorage.getItem(errorKey) === 'HTTP 409: api/house/bake-queue/jobs/runner-update/house')
    sessionStorage.removeItem(errorKey);
  let root, rootVersion = 0;
  runner = createRunner({ api, runner: name, version: window.chfRunnerVersion, updateStorage: sessionStorage,
    bridge, bakerScripts: window.chfBakerScripts,
    status: text => { output.textContent = text; },
    lastError: sessionStorage.getItem(errorKey) || '',
    rememberError: text => sessionStorage.setItem(errorKey, text),
    lastMessage: sessionStorage.getItem(messageKey) || '',
    rememberMessage: text => sessionStorage.setItem(messageKey, text),
    renderer: () => gpuRenderer(),
    reload: () => probeThenReload({ fetch: nativeFetch, status: text => { output.textContent = text; } }),
    mount: async (house, snapshot, reportFiles, signal, kind) => {
      const requests = new Set();
      const downloads = models = bakeModelDownloads(signal);
      houseFiles = url => {
        const path = url.pathname.slice(app.pathname.length);
        if (!HOUSE_ASSET.test(path) || path.endsWith('/manifest')) return;
        if (!requests.has(url.href)) { requests.add(url.href); reportFiles(requests.size); }
      };
      try {
        const kit = await houseJSON(snapshot, 'api/house/twin/kit/' + encodeURIComponent(house.kit_id));
        const plan = house.plan, site = plan.site || {};
        const pieces = [...(plan.buildings || []).flatMap(building => building.items || []),
          ...(site.furniture || []), ...(site.planting || [])];
        const bakeFullLods = new Set(pieces.filter(piece => piece.object_kind === 'lamp')
          .map(piece => (piece.asset || kit.furniture?.[piece.kind] || '').replace(/^polyhaven:/, '')));
        const baked = kind === 'baked', cooked = kind === 'cooked';
        host.style.width = cooked ? '1280px' : '640px';
        host.style.height = cooked ? '720px' : '480px';
        const view = await mountTwin(host, { plan, kit: {...kit, ...(!baked && !cooked && {bakeOnly: true, bakeFullLods}),
          bakeSignal: downloads.signal, bakeModels: downloads}, round: house.round, site: house.site, stage: house.stage,
          tier: cooked ? 'baked' : baked ? 'low' : 'max', bakedSource: baked,
          ...(cooked && {lighting:house.lighting, viewer:true, viewerTier:'baked', bakedRecovery:false}),
          liveUpdates: false, requiredPlants: signal, bake: cooked ? true : { mount: (v, r) => { root = r; rootVersion++; } } });
        view.lighting = house.lighting;
        return {view, root: () => root, check: downloads.check, message: downloads.message, dispose() {
          downloads.dispose(); models = null; view.dispose(); root = null;
        }};
      } catch (error) {
        downloads.dispose(); models = null;
        downloads.check();
        throw error;
      } finally { houseFiles = null; }
    },
    bake: async (view, snapshot, report, signal, { expectedKey, jobId, forceRound, beginCommit, setBakedIds }) => {
      const baked = new Set();
      const ready = async () => {
        await waitForHouse(view, undefined, signal);
        models?.check();
      };
      let done = 0;
      for (let restarts = 0; !signal.aborted; restarts++) {
        if (restarts > 5) throw new Error('The house kept changing during the bake. Try again.');
        let version;
        do {
          version = rootVersion;
          await ready();
          // Batch closely spaced rebuilds before starting another controller.
          if (restarts && !signal.aborted) await new Promise(resolve => setTimeout(resolve, 100));
        } while (!signal.aborted && (version !== rootVersion || houseSettling(view)));
        if (signal.aborted) return;
        if (!restarts) view.holdDrawing();
        const replaced = () => version !== rootVersion;
        const reportProgress = (state, finished = false) => {
          if (replaced() || signal.aborted) return;
          for (const id of state.baked_ids) baked.add(id);
          done = Math.max(done, state.done);
          return report({...state, done: Math.min(state.total, done), baked: baked.size, baked_ids: [...baked]}, finished);
        };
        // A save granted by the queue can outlive a rebuild or a job abort.
        // The abort deadline also fences off further requests by this writer.
        const transport = new AbortController();
        const api = async (path, init) => {
          transport.signal.throwIfAborted();
          const requestSignal = init?.signal ? AbortSignal.any([init.signal, transport.signal]) : transport.signal;
          return snapshot(path, { ...init, signal: requestSignal });
        };
        const controller = mountBake(view, root, { mode: 'auto', api, poll: 0, unattended: true, allowEmpty: true,
          expectedKey, jobId, forceRound, beginCommit,
          modelSource: {root: () => view.scene, ready},
          onLight: state => !state.stopped && reportProgress(bakeProgress(state), true) });
        let deadline, expire;
        const expired = new Promise(resolve => { expire = resolve; });
        const cancel = () => {
          deadline = setTimeout(() => { expire(); transport.abort(); }, 30000);
          controller.cancel();
        };
        signal.addEventListener('abort', cancel, { once: true });
        if (signal.aborted) cancel();
        try {
          await waitForBake(controller, { expectedKey, signal, replaced, rebuilding: () => houseSettling(view),
            report: reportProgress, readManifest: () => houseJSON(snapshot, `api/house/bakes/${expectedKey}`) });
        } finally {
          try {
            for (const id of controller.state().baked) baked.add(id);
            setBakedIds([...baked]);
            await Promise.race([controller.stop(), expired]);
          } finally {
            signal.removeEventListener('abort', cancel);
            clearTimeout(deadline);
          }
        }
        if (signal.aborted || !replaced()) return;
      }
    }
  });
  while (await runner.step() !== 'reload') { /* A reload ends this document's work. */ }
}
