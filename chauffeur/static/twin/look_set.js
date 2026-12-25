import { modelCopies, planLooks } from './model_looks.js';
import { base, cachedModelRecord, importedModels, modelRecord } from './twin_library.js';

export async function readLookStore(plan, kit, {
  api = (path, init) => fetch(base() + path, init), signal, refresh = false, previous,
} = {}) {
  const keys = new Set(), records = new Map();
  let body;
  try {
    const response = await api('api/house/looks', {signal, cache:'no-cache'});
    if (!response.ok) return null;
    body = await response.json();
  } catch { return null; }
  if (body?.version !== 1 || !body.looks || typeof body.looks !== 'object'
    || Array.isArray(body.looks) || signal?.aborted) return null;
  for (const [key, row] of Object.entries(body.looks)) {
    if (!/^[a-f0-9]{32}$/.test(key) || typeof row?.asset !== 'string') return null;
    keys.add(key);
  }
  if (!keys.size) return {keys, records, incomplete:false};
  let incomplete = false;
  const needed = new Set(modelCopies(plan, kit).map(copy => copy.asset));
  const imports = [...needed].some(id => id.startsWith('import-') && !cachedModelRecord(id, kit)?.model)
    ? importedModels().catch(() => {}) : null;
  await Promise.all([...needed].map(async id => {
    if (imports && id.startsWith('import-')) await imports;
    if (signal?.aborted) return;
    try {
      const record = await modelRecord(id, {refresh});
      if (record) records.set(id, record);
    } catch (error) {
      if (error.status === 404) return;
      incomplete = true;
      const known = previous?.records.get(id) ?? cachedModelRecord(id, kit);
      if (known) records.set(id, known);
    }
  }));
  return {keys, records, incomplete};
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
