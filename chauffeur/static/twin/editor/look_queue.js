import { LOOK_VERSION, modelCopies, planLooks } from '../model_looks.js';
import { base, disposeObject, loadModel, modelMaterialKit, normaliseModelRecord, releaseLookSource } from '../twin_library.js';

const LIST = 'api/house/looks';
const DEBOUNCE = 5000, QUIET = 3000;
const idle = () => ({running:false,done:0,total:0,current:null,failed:[]});
const signedOut = error => error?.status === 401 || error?.status === 403;
const sameKeys = (a,b) => a.size === b.size && [...a.keys()].every(key => b.has(key));

// An injected loader or encoder may finish even after cancellation. Release
// its result on arrival without holding the lock or the queue open.
function interrupted(work, signal, release = () => {}) {
  return new Promise((resolve,reject) => {
    const abort = () => reject(signal.reason);
    if (signal.aborted) abort();
    else signal.addEventListener('abort',abort,{once:true});
    Promise.resolve(work).then(value => {
      if (signal.aborted) release(value);
      else resolve(value);
    },reject).finally(() => signal.removeEventListener('abort',abort));
  });
}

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
  view, busy, api = (path,init) => fetch(base() + path,init), load = loadModel,
  make = async (...args) => (await import('../look_maker.js')).makeLook(...args), onChange = () => {},
}) {
  const life = new AbortController(), {signal} = life;
  const failures = new Map(), pointers = new Set();
  let value = idle(), lastInput = -Infinity, timer, due = 0, requested = 0;
  let running = false, pendingPlan, currentRun;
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
  const available = () => !document.hidden && !!view();
  const delay = ms => new Promise(resolve => {
    if (signal.aborted) return resolve();
    const finish = () => { clearTimeout(timeout); signal.removeEventListener('abort',finish); resolve(); };
    const timeout = setTimeout(finish,ms);
    signal.addEventListener('abort',finish,{once:true});
  });
  async function waitForQuiet(version) {
    while (!signal.aborted && version === requested) {
      const quiet = performance.now() - lastInput;
      if (available() && !busy() && !pointers.size && quiet >= QUIET) return;
      await delay(200);
    }
  }

  async function put(path,body,keepalive = false) {
    const deadline = AbortSignal.timeout(120000);
    const writing = keepalive ? deadline : AbortSignal.any([signal,deadline]);
    writing.throwIfAborted();
    const response = await interrupted(api(path,{method:'PUT',keepalive,
      ...(!keepalive && {signal:writing}),
      headers:{'Content-Type':path === LIST ? 'application/json' : 'model/gltf-binary'},body}),writing);
    if (!response.ok) throw Object.assign(new Error(`Could not save the model look (HTTP ${response.status}).`),{status:response.status});
  }

  function saveRows(run, partial) {
    const rows = {...run.old,...run.added};
    const looks = partial ? rows : Object.fromEntries(Object.entries(rows).filter(([key]) => run.plan.looks.has(key)));
    if (run.saved || sameKeys(new Map(Object.entries(looks)),new Map(Object.entries(run.old)))) return Promise.resolve(looks);
    run.saved = true;
    return put(LIST,JSON.stringify({version:LOOK_VERSION,looks}),partial).then(() => looks);
  }

  async function prepare(key, look, plan) {
    const {copy,kit} = plan.sources.get(key), record = plan.records.get(look.asset);
    const cache = new Map(), materials = new Map(), dressedKit = modelMaterialKit(kit,'low',materials,() => null);
    const releaseModel = model => { if (model) disposeObject(model,{keepMaterials:new Set(materials.values()),ownedPartSources:true}); };
    const releaseResult = result => { if (result?.root) disposeObject(result.root); };
    let model, result;
    try {
      model = await interrupted(load(look.asset,dressedKit,undefined,{tier:'low',signal,
        lookSource:{record,cache,signal,materials:copy.host.kind === 'fixture' ? {} : copy.piece.model_materials}}),
      signal,releaseModel);
      if (!model || model.userData.heavyStandIn) throw new Error('The Low model did not arrive in time.');
      const modelMaterials = new Set(materials.values());
      model.traverse(node => {
        for (const material of [].concat(node.material || [])) modelMaterials.add(material);
      });
      await interrupted(Promise.all([...modelMaterials].map(material => material.userData.ready)),signal);
      if ([...modelMaterials].some(material => material.userData.assetFailed))
        throw new Error('A model texture did not load.');
      result = await interrupted(make(model,look,{signal}),signal,releaseResult);
      signal.throwIfAborted();
      await put(`${LIST}/${key}.glb`,result.bytes);
      const {width,height,triangles,draws} = result.info;
      return {asset:look.asset,bytes:result.bytes.byteLength,width,height,triangles,draws,density:look.density};
    } finally {
      releaseResult(result); releaseModel(model);
      for (const material of materials.values()) material.dispose();
      releaseLookSource(cache);
    }
  }

  function startPlanning() {
    if (!pendingPlan || pendingPlan.version !== requested) {
      const version = requested;
      // Keep a rejection observed until the current make reaches its boundary.
      const task = readPlan(api,signal,view()).then(plan => ({plan}),error => ({error}));
      pendingPlan = {version,task};
    }
    return pendingPlan.task;
  }

  async function latest() {
    while (!signal.aborted) {
      const version = requested, remaining = due - performance.now();
      if (!available()) { await delay(200); continue; }
      if (remaining > 0) { await delay(Math.min(remaining,200)); continue; }
      const {plan,error} = await startPlanning();
      if (version !== requested) continue;
      if (error) throw error;
      return {plan,version};
    }
    signal.throwIfAborted();
  }

  async function run() {
    const manifest = await read(api,LIST,signal);
    if (manifest.version !== LOOK_VERSION || !manifest.looks) throw new Error('The model look list could not be read.');
    let old = manifest.looks, {plan,version} = await latest();
    while (!signal.aborted) {
      const run = currentRun = {old,plan,added:{},saved:false};
      const missing = [...plan.looks].filter(([key]) => !Object.hasOwn(old,key));
      const failed = missing.flatMap(([key]) => failures.has(key) ? [failures.get(key)] : []);
      const todo = missing.filter(([key]) => !failures.has(key));
      let done = 0, next = null;
      for (const [key,look] of todo) {
        while (!signal.aborted) {
          await waitForQuiet(version);
          if (requested === version) break;
          const fresh = await latest();
          version = fresh.version;
          if (!sameKeys(plan.looks,fresh.plan.looks)) { next = fresh.plan; break; }
        }
        if (next || signal.aborted) break;
        const name = plan.records.get(look.asset)?.name || look.asset;
        update({running:true,done,total:todo.length,current:name,failed:[...failed]});
        try { run.added[key] = await prepare(key,look,plan); }
        catch (error) {
          if (signal.aborted || signedOut(error)) throw error;
          const failure = {asset:look.asset,name,reason:error.message || 'The model look could not be made.'};
          failures.set(key,failure); failed.push(failure);
        }
        done++;
        if (!signal.aborted) update({running:true,done,total:todo.length,current:null,failed:[...failed]});
      }
      if (signal.aborted) return;
      if (!next && version !== requested) {
        const fresh = await latest();
        version = fresh.version;
        if (!sameKeys(plan.looks,fresh.plan.looks)) next = fresh.plan;
      }
      old = await interrupted(saveRows(run,!!next),signal);
      currentRun = null;
      if (value.running || failed.length !== value.failed.length || failed.some((entry,i) => entry !== value.failed[i]))
        update({...idle(),failed});
      if (!next) {
        // A request can arrive while the manifest PUT is in flight.
        if (version === requested) return;
        ({plan,version} = await latest());
      } else plan = next;
    }
  }

  async function launch() {
    if (signal.aborted || running) return;
    if (!available()) { timer = setTimeout(launch,200); return; }
    running = true;
    const work = async lock => {
      if (!lock || signal.aborted) return;
      try { await run(); }
      catch (error) {
        if (!signal.aborted && !signedOut(error)) {
          if (currentRun && !currentRun.saved) await saveRows(currentRun,true).catch(() => {});
          console.warn('Could not prepare Low model looks:',error);
        }
        if (!signal.aborted && value.running) update(idle());
      } finally { currentRun = null; }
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
    }
  }

  function request(_reason) {
    if (signal.aborted) return;
    requested++;
    due = performance.now() + DEBOUNCE;
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (running && available()) startPlanning();
      else launch();
    },DEBOUNCE);
  }
  function dispose() {
    if (signal.aborted) return;
    clearTimeout(timer);
    life.abort();
    if (currentRun) saveRows(currentRun,true).catch(() => {});
    if (value.running || value.failed.length) update(idle());
  }
  return {request,state:() => value,dispose};
}
