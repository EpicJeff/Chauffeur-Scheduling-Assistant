import { modelCopies, planLooks } from './model_looks.js';
import { base, cachedModelRecord, importedModels, modelRecord } from './twin_library.js';

export async function readLookStore(plan, kit, {
  api = (path, init) => fetch(base() + path, init), signal, refresh = false,
} = {}) {
  const keys = new Set(), records = new Map();
  let body;
  try {
    const response = await api('api/house/looks', {signal, cache:'no-cache'});
    if (!response.ok) return {keys, records};
    body = await response.json();
  } catch { return {keys, records}; }
  if (body?.version !== 1 || !body.looks || signal?.aborted) return {keys, records};
  for (const [key, row] of Object.entries(body.looks)) {
    if (/^[a-f0-9]{32}$/.test(key) && typeof row?.asset === 'string') {
      keys.add(key);
    }
  }
  if (!keys.size) return {keys, records};
  const needed = new Set(modelCopies(plan, kit).map(copy => copy.asset));
  for (const building of plan.buildings || []) for (const run of building.runs || []) {
    if (['ghost','proposal'].includes(run.state)) continue;
    for (const element of run.elements || []) {
      for (const id of [element.model, element.faucet_model, element.upper?.model, ...(element.fixtures || []).map(f => f.model)]) {
        if (id) needed.add(id);
      }
    }
  }
  const imports = [...needed].some(id => id.startsWith('import-') && !cachedModelRecord(id, kit)?.model)
    ? importedModels().catch(() => {}) : null;
  await Promise.all([...needed].map(async id => {
    if (imports && id.startsWith('import-')) await imports;
    if (signal?.aborted) return;
    const cached = cachedModelRecord(id, kit);
    const record = await modelRecord(id, {refresh}).catch(() => refresh ? null : cached);
    if (record) records.set(id, record);
  }));
  return {keys, records};
}

export function resolveLooks(plan, kit, store) {
  if (!store?.keys.size) return null;
  const catalogue = {plantMixes:{}, plantSpecies:{}, ...kit};
  const {byCopy: planned} = planLooks(plan, {kit:catalogue, records:store.records});
  const byCopy = new Map([...planned].filter(([, key]) => store.keys.has(key)));
  return byCopy.size ? {byCopy, keyFor: id => byCopy.get(id) ?? null} : null;
}

export function viewerLooks(looks, kit, tier, {viewing, bakeSource, modelSource, hostFaces} = {}) {
  return looks && viewing && tier === 'low' && !kit?.bakeOnly && !bakeSource && !modelSource && !hostFaces ? looks : null;
}

// Retention callers spread this only when a displayed copy has a stored look.
export function lookKeyInput(key) {
  return key ? [['look', key]] : [];
}
