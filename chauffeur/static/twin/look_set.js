import { modelCopies, planLooks } from './model_looks.js';
import { requestDeadline } from './request_deadline.js';
import { base, cachedModelRecord, importedModels, modelRecord } from './twin_library.js';

export async function readLookStore(plan, kit, {
  api = (path, init) => fetch(base() + path, init), signal, refresh = false, previous,
  retry = false, readList = !retry || !previous,
} = {}) {
  const keys = readList ? new Set() : previous.keys;
  const records = new Map(), checked = new Set(), failed = new Set();
  if (readList) {
    const {signal:listSignal, dispose} = requestDeadline(15000, signal);
    let body;
    try {
      const response = await api('api/house/looks', {signal:listSignal, cache:'no-cache'});
      if (!response.ok) return null;
      body = await response.json();
    } catch { return null; }
    finally { dispose(); }
    if (body?.version !== 1 || !body.looks || typeof body.looks !== 'object'
      || Array.isArray(body.looks) || listSignal.aborted) return null;
    for (const [key, row] of Object.entries(body.looks)) {
      if (!/^[a-f0-9]{32}$/.test(key) || typeof row?.asset !== 'string') return null;
      keys.add(key);
    }
  }
  if (!keys.size) return {keys, records, checked, failed, incomplete:false};
  const needed = [...new Set(modelCopies(plan, kit).map(copy => copy.asset))];
  const pending = needed.filter(id => {
    if (!retry || !previous?.checked.has(id) || previous.failed.has(id)) return true;
    checked.add(id);
    if (previous.records.has(id)) records.set(id, previous.records.get(id));
    return false;
  });
  const imports = pending.some(id => id.startsWith('import-') && !cachedModelRecord(id, kit)?.model)
    ? importedModels().catch(() => {}) : null;
  await Promise.all(pending.map(async id => {
    if (imports && id.startsWith('import-')) await imports;
    if (signal?.aborted) return;
    checked.add(id);
    try {
      const record = await modelRecord(id, {refresh:refresh || !!previous?.failed.has(id)});
      if (record) records.set(id, record);
    } catch (error) {
      if (error.status === 404) return;
      failed.add(id);
      const known = previous?.records.get(id) ?? cachedModelRecord(id, kit);
      if (known) records.set(id, known);
    }
  }));
  return {keys, records, checked, failed, incomplete:failed.size > 0};
}

const resolvedPlans = new WeakMap();

export function resolveLooks(plan, kit, store) {
  if (!store?.keys.size) return null;
  const catalogue = {plantMixes:{}, plantSpecies:{}, ...kit};
  const {byCopy: planned} = planLooks(plan, {kit:catalogue, records:store.records});
  const stamp = JSON.stringify([...store.keys]);
  const cached = resolvedPlans.get(planned);
  if (cached?.stamp === stamp) return cached.result;
  const byCopy = new Map([...planned].filter(([, key]) => store.keys.has(key)));
  const result = byCopy.size ? {byCopy, keyFor: id => byCopy.get(id) ?? null} : null;
  resolvedPlans.set(planned,{stamp,result});
  return result;
}

export function viewerLooks(looks, kit, tier, {viewing, bakeSource, modelSource, hostFaces} = {}) {
  return looks && viewing && tier === 'low' && !kit?.bakeOnly && !bakeSource && !modelSource && !hostFaces ? looks : null;
}

// Retention callers spread this only when a displayed copy has a stored look.
export function lookKeyInput(key) {
  return key ? [['look', key]] : [];
}
