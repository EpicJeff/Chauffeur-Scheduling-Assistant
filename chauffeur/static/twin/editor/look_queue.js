import { interrupted, lookSizeWarning, prepareLook } from '../prepare_look.js';
import { LOOK_VERSION, modelCopies, planLooks } from '../model_looks.js';
import { base, disposeObject, loadModel, normaliseModelRecord } from '../twin_library.js';

const LIST = 'api/house/looks';
const DEBOUNCE = 5000, QUIET = 3000, RETRY = 30000;
const idle = () => ({running:false,done:0,total:0,current:null,failed:[],halved:[]});
const signedOut = error => error?.status === 401 || error?.status === 403;
const transient = error => error?.retryable || error?.status >= 500
  || error?.name === 'TimeoutError' || error instanceof TypeError;
const sameKeys = (a,b) => a.size === b.size && [...a.keys()].every(key => b.has(key));

const read = async (api,path,signal,{missing = false} = {}) => {
  signal = AbortSignal.any([signal,AbortSignal.timeout(15000)]);
  signal.throwIfAborted();
  const response = await interrupted(api(path,{signal,cache:'no-cache'}),signal);
  if (missing && response.status === 404) return null;
  if (!response.ok) throw Object.assign(new Error(`Could not read ${path} (HTTP ${response.status}).`),{status:response.status});
  return interrupted(response.json(),signal);
};

async function readPlan(api,signal,view) {
  // withDraft() is deliberately absent. The mounted editor shows a draft.
  const snapshot = await read(api,'api/house/twin',signal);
  const plan = snapshot.plan || {};
  if (!snapshot.plan) return {...planLooks(plan),records:new Map()};
  const hasBeds = plan.site?.beds?.some(bed => bed.plants?.mix);
  const [style,catalogue,mixes,species] = await Promise.all([
    read(api,'api/house/twin/kit/' + encodeURIComponent(snapshot.kit_id),signal),
    read(api,'api/house/twin/materials/manifest',signal),
    hasBeds ? read(api,'api/house/twin/plant-mixes',signal) : null,
    hasBeds ? read(api,'api/house/twin/plants',signal) : null,
  ]);
  const builtIn = Object.fromEntries(Object.entries(style.manifest || view.materialManifest || {})
    .filter(([,entry]) => !entry.household));
  const kit = {...style,manifest:{...builtIn,...catalogue.entries},plantMixes:mixes?.mixes || {},plantSpecies:species?.species || {}};
  const assets = [...new Set(modelCopies(plan,kit).map(copy => copy.asset))];
  const records = new Map();
  for (let i = 0; i < assets.length; i += 4) {
    await Promise.all(assets.slice(i,i+4).map(async asset => {
      const record = await read(api,'api/house/models/' + encodeURIComponent(asset),signal,{missing:true});
      if (record) records.set(asset,normaliseModelRecord(record));
    }));
  }
  return {...planLooks(plan,{kit,records}),records};
}

export function createLookQueue({
  view, busy, baking = busy, api = (path,init) => fetch(base() + path,init), load = loadModel,
  make, onChange = () => {},
}) {
  const life = new AbortController(), {signal} = life;
  const failures = new Map(), pointers = new Set(), halved = new Map();
  let value = idle(), lastInput = -Infinity, timer, due = 0, requested = 0;
  let running = false, pendingPlan, currentRun, runSignal, retryAt = 0, readVersion = 0;
  const update = next => { value = next; onChange(next); };
  const listen = (target,type,fn) => target.addEventListener(type,fn,{signal,capture:true,passive:true});
  const input = event => {
    lastInput = performance.now();
    if (event.type === 'pointerdown') pointers.add(event.pointerId);
    else if (event.type === 'pointercancel' || event.type === 'pointerup') pointers.delete(event.pointerId);
  };
  for (const type of ['pointerdown','pointermove','pointerup','pointercancel','wheel','keydown','keyup'])
    listen(document,type,input);
  listen(window,'blur',() => pointers.clear());
  listen(window,'pagehide',dispose);
  const available = () => !document.hidden && !!view() && !baking();
  const delay = (ms, signal) => new Promise(resolve => {
    if (signal.aborted) return resolve();
    const finish = () => { clearTimeout(timeout); signal.removeEventListener('abort',finish); resolve(); };
    const timeout = setTimeout(finish,ms);
    signal.addEventListener('abort',finish,{once:true});
  });
  async function waitForQuiet(version) {
    while (!runSignal.aborted && version === requested) {
      const quiet = performance.now() - lastInput;
      if (available() && !busy() && !pointers.size && quiet >= QUIET) return;
      await delay(200,runSignal);
    }
  }

  async function put(path,body,keepalive = false,owner = signal) {
    const deadline = AbortSignal.timeout(path === LIST ? 15000 : 120000);
    const writing = keepalive ? deadline : AbortSignal.any([owner,deadline]);
    writing.throwIfAborted();
    const response = await interrupted(api(path,{method:'PUT',keepalive,
      ...(!keepalive && {signal:writing}),
      headers:{'Content-Type':path === LIST ? 'application/json' : 'model/gltf-binary'},body}),writing);
    if (!response.ok) throw Object.assign(new Error(`Could not save the model look (HTTP ${response.status}).`),{status:response.status});
    if (path === LIST) return interrupted(response.json(),writing);
  }

  async function saveRows(run, partial, {keepalive = false, owner = signal} = {}) {
    const add = run.added;
    const remove = partial ? [] : [...run.initialKeys].filter(key => !run.plan.looks.has(key) && Object.hasOwn(run.old,key));
    if (run.saved || (!remove.length && !Object.keys(add).length)) return {looks:run.old, missing:[]};
    const result = await put(LIST,JSON.stringify({version:LOOK_VERSION,add,remove}),keepalive,owner);
    if (!result?.looks || !Array.isArray(result.missing)) throw new Error('The model look list could not be saved.');
    run.saved = true;
    document.dispatchEvent(new Event('twin-looks-changed'));
    return result;
  }

  async function prepare(key, look, plan) {
    const {copy,kit} = plan.sources.get(key), record = plan.records.get(look.asset);
    const result = await prepareLook(look,{record,kit,signal:runSignal,load,make,
      maxTextureSize:view()?.renderer3?.capabilities?.maxTextureSize,
      partMaterials:copy.host.kind === 'fixture' ? {} : copy.piece.model_materials});
    try {
      const warning = lookSizeWarning(result.bytes.byteLength);
      if (warning) throw Object.assign(new Error(warning), {oversized:true});
      await put(`${LIST}/${key}.glb`,result.bytes,false,runSignal);
      const {width,height,triangles,draws,originalDraws,halved} = result.info;
      return {row:{asset:look.asset,bytes:result.bytes.byteLength,width,height,triangles,draws,original_draws:originalDraws,density:look.density},halved};
    } finally { disposeObject(result.root); }
  }

  function startPlanning() {
    if (!pendingPlan || pendingPlan.version !== requested) {
      const version = requested;
      // Keep a rejection observed until the current make reaches its boundary.
      const task = readPlan(api,runSignal,view()).then(plan => ({plan}),error => ({error}));
      pendingPlan = {version,task};
    }
    return pendingPlan.task;
  }

  async function latest() {
    while (!runSignal.aborted) {
      const version = requested, remaining = due - performance.now();
      if (!available()) { await delay(200,runSignal); continue; }
      if (remaining > 0) { await delay(Math.min(remaining,200),runSignal); continue; }
      const {plan,error} = await startPlanning();
      if (version !== requested) continue;
      readVersion = version;
      if (error) throw error;
      return {plan,version};
    }
    runSignal.throwIfAborted();
  }

  function noteMissing(run, missing, failed) {
    for (const key of missing) {
      const look = run.plan.looks.get(key);
      if (!look) continue;
      halved.delete(key);
      failed.push({asset:look.asset,name:run.plan.records.get(look.asset)?.name || look.asset,
        reason:'The uploaded model look file is missing or damaged.'});
    }
  }

  async function run() {
    const manifest = await read(api,LIST,runSignal);
    if (manifest.version !== LOOK_VERSION || !manifest.looks) throw new Error('The model look list could not be read.');
    const initialKeys = new Set(Object.keys(manifest.looks));
    let old = manifest.looks, {plan,version} = await latest();
    while (!runSignal.aborted) {
      const run = currentRun = {old,plan,initialKeys,added:{},saved:false};
      const missing = [...plan.looks].filter(([key]) => !Object.hasOwn(old,key));
      const failed = missing.flatMap(([key]) => failures.has(key) ? [failures.get(key)] : []);
      const todo = missing.filter(([key]) => !failures.has(key));
      let done = 0, next = null;
      const names = () => [...new Set([...plan.looks.keys()].flatMap(key => halved.has(key) ? [halved.get(key)] : []))];
      const progress = current => update({running:true,done,total:todo.length,current,failed:[...failed],halved:names()});
      for (const [key,look] of todo) {
        while (!runSignal.aborted) {
          await waitForQuiet(version);
          if (requested === version) break;
          const fresh = await latest();
          version = fresh.version;
          if (!sameKeys(plan.looks,fresh.plan.looks)) { next = fresh.plan; break; }
        }
        runSignal.throwIfAborted();
        if (next) break;
        const name = plan.records.get(look.asset)?.name || look.asset;
        progress(name);
        try {
          const made = await prepare(key,look,plan);
          run.added[key] = made.row;
          if (made.halved) halved.set(key,name);
          else halved.delete(key);
        } catch (error) {
          if (runSignal.aborted || signedOut(error)) throw error;
          const failure = {asset:look.asset,name,reason:error.message || 'The model look could not be made.'};
          if (error.oversized) failure.oversized = true;
          if (!transient(error)) failures.set(key,failure);
          failed.push(failure);
        }
        done++;
        progress(null);
      }
      runSignal.throwIfAborted();
      if (!next && version !== requested) {
        const fresh = await latest();
        version = fresh.version;
        if (!sameKeys(plan.looks,fresh.plan.looks)) next = fresh.plan;
      }
      const result = await saveRows(run,!!next,{owner:runSignal});
      old = result.looks;
      noteMissing(run,result.missing,failed);
      currentRun = null;
      const notices = names();
      if (value.running || failed.length !== value.failed.length || failed.some((entry,i) => entry !== value.failed[i])
        || notices.length !== value.halved.length || notices.some((name,i) => name !== value.halved[i]))
        update({...idle(),failed,halved:notices});
      if (!next) {
        if (version === requested) return;
        ({plan,version} = await latest());
      } else plan = next;
    }
  }

  function schedule() {
    clearTimeout(timer);
    if (!signal.aborted) timer = setTimeout(launch,Math.max(0,(retryAt || due)-performance.now()));
  }

  async function launch() {
    if (signal.aborted) return;
    if (running) {
      if (currentRun && available() && !runSignal.aborted) startPlanning();
      return;
    }
    if (!available()) { timer = setTimeout(launch,200); return; }
    running = true;
    let paused = false, unauthorized = false;
    readVersion = requested;
    const work = async lock => {
      if (signal.aborted) return;
      if (!lock) { retryAt = performance.now() + RETRY; return; }
      retryAt = 0;
      const controller = new AbortController();
      runSignal = AbortSignal.any([signal,controller.signal]);
      let unavailableSince = null, monitor;
      const check = () => {
        const now = performance.now();
        if (unavailableSince !== null && now - unavailableSince >= RETRY) {
          paused = true;
          controller.abort();
          return;
        }
        unavailableSince = available() ? null : unavailableSince ?? now;
        monitor = setTimeout(check,200);
      };
      const visibility = () => { clearTimeout(monitor); check(); };
      document.addEventListener('visibilitychange',visibility,{signal:runSignal});
      runSignal.addEventListener('abort',() => clearTimeout(monitor),{once:true});
      check();
      try { await run(); }
      catch (error) {
        unauthorized = signedOut(error);
        if (!signal.aborted && !unauthorized) {
          const saved = currentRun && await interrupted(saveRows(currentRun,true),signal).catch(() => null);
          const failed = [...value.failed];
          if (saved) noteMissing(currentRun,saved.missing,failed);
          if (value.running) update({...value,running:false,current:null,failed});
          if (!paused) console.warn('Could not prepare Low model looks:',error);
        } else if (!signal.aborted && value.running) update(idle());
      } finally {
        clearTimeout(monitor);
        controller.abort();
        currentRun = null;
      }
    };
    try {
      const locks = globalThis.navigator?.locks;
      if (locks) await locks.request('chf-low-model-looks',{ifAvailable:true},work);
      else await work(true);
    } catch (error) {
      if (!signal.aborted) console.warn('Could not start preparing Low model looks:',error);
    } finally {
      running = false;
      pendingPlan = null;
      if (paused || retryAt || (!unauthorized && requested !== readVersion)) schedule();
    }
  }

  function request(_reason) {
    if (signal.aborted) return;
    requested++;
    due = performance.now() + DEBOUNCE;
    schedule();
  }
  function dispose() {
    if (signal.aborted) return;
    clearTimeout(timer);
    life.abort();
    if (currentRun) saveRows(currentRun,true,{keepalive:true}).catch(() => {});
    if (value.running || value.failed.length || value.halved.length) update(idle());
  }
  return {request,state:() => value,dispose};
}
