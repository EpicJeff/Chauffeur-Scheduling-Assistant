import { kitProblems } from './kit.js';
import { templateProblems } from './templates.js';

// Resolve against this module, including when served through HA ingress.
const fetchKitJson = async url => {
  // Shipped files may come from the browser's cache; the saved houses may not.
  const response = await fetch(url, String(url).includes('/api/') ? {cache:'no-store'} : undefined);
  if (!response.ok) throw Error(`Kit fetch failed (${response.status}).`);
  return response.json();
};
const sharedLoads=new WeakMap();
const originals=new WeakMap();
// One library per page (and per injected reader). A poll only refreshes the
// household overlay; failures there must never evict the shipped library.
export function loadKits(fetchJson=fetchKitJson, {refreshCopies=false,from=null}={}) {
  let shared=sharedLoads.get(fetchJson);
  if(shared?.retry&&!refreshCopies&&!shared.refresh)shared=null;
  if(!shared){
    shared={builtins:readKits(fetchJson),result:null,refresh:null,nextRefresh:null,copyRefresh:null,nextCopyRefresh:null,loadingBuiltins:true};
    shared.builtins=shared.builtins.then(result=>{shared.loadingBuiltins=false;return result;});
    sharedLoads.set(fetchJson,shared);
  }
  if(refreshCopies&&shared.loadingBuiltins&&originals.has(from)){
    // A slow kit retry must not hold up a map/woods edit. Its caller can
    // overlay the copies on the shipped plans it already has, independently.
    const base=originals.get(from);
    const startCopyRefresh=()=>{
      const reading=readCopies(base,fetchJson).finally(()=>{if(shared.copyRefresh===reading)shared.copyRefresh=null;});
      shared.copyRefresh=reading;
      return reading;
    };
    if(shared.copyRefresh){
      if(!shared.nextCopyRefresh){
        const prev=shared.copyRefresh;
        const queued=prev.catch(()=>{}).then(()=>{
          if(shared.nextCopyRefresh===queued)shared.nextCopyRefresh=null;
          return startCopyRefresh();
        });
        shared.nextCopyRefresh=queued;
      }
      return shared.nextCopyRefresh;
    }
    return startCopyRefresh();
  }
  const startRefresh=()=>{
    const reading=shared.builtins.then(result=>readCopies(result,fetchJson));
    shared.refresh=reading;
    shared.result=reading.then(result=>{
      shared.retry=!result.kits.size||!!result.kitProblems.length;
      return result;
    },error=>{if(shared.refresh===reading)sharedLoads.delete(fetchJson);throw error;}).finally(()=>{if(shared.refresh===reading)shared.refresh=null;});
    return shared.result;
  };
  if(refreshCopies&&shared.refresh){
    if(!shared.nextRefresh){
      const prev=shared.refresh;
      const queued=prev.catch(()=>{}).then(()=>{
        if(shared.nextRefresh===queued)shared.nextRefresh=null;
        return startRefresh();
      });
      shared.nextRefresh=queued;
    }
    return shared.nextRefresh;
  }
  if(!shared.result||refreshCopies){
    return startRefresh();
  }
  return shared.result;
}
export const planThumbnail = id => new URL(`./templates/thumbs/${id}.webp`,import.meta.url).href;
export const kitThumbnail = id => new URL(`./kits/thumbs/${id}.webp`,import.meta.url).href;

async function readKits(fetchJson) {
  const index = await fetchJson(new URL('./kits/index.json', import.meta.url));
  if (index?.version !== 1 || !Array.isArray(index.kits)) throw Error('Invalid kit index.');
  const kits = new Map(), templates = new Map(), problems = [], plans = new Map();
  for (const id of index.kits) {
    try {
      if (typeof id !== 'string' || !/^[a-z0-9_-]{1,48}$/.test(id)) throw Error('Invalid kit filename.');
      const kit = await fetchJson(new URL(`./kits/${id}.json`, import.meta.url));
      const errors = kitProblems(kit);
      if (kit.id !== id) errors.push('id does not match filename');
      if (kits.has(id)) errors.push('duplicate id');
      if (errors.length) throw Error(errors.join(', '));
      kits.set(id, kit);
      if (kit.templates) {
        const valid = [];
        for (const templateId of kit.templates) {
          try {
            const template = plans.get(templateId) || await fetchJson(new URL(`./templates/${templateId}.json`, import.meta.url));
            const errors = templateProblems(template);
            if (template?.id !== templateId) errors.push('id does not match filename');
            if (errors.length) throw Error(errors.join(', '));
            plans.set(templateId,template);valid.push(template);
          } catch (error) { problems.push(`${id}/${templateId}: ${error.message || error}`); }
        }
        templates.set(id, valid.sort((a,b) => a.id.localeCompare(b.id)));
      }
    } catch (error) { problems.push(`${id}: ${error.message || error}`); }
  }
  return {kits, templates, problems};
}

const lastCopies=new WeakMap();
async function readCopies(builtins,fetchJson) {
  const copies=new Map(),copyProblems=[];
  try {
    // Resolve from the app's static root, retaining ingress and (in the
    // editor) its workspace prefix. This read is on the workspace allowlist.
    const read=async()=>{
      const list=await fetchJson(new URL('../../../api/house/twin/street-houses',import.meta.url));
      if(!Array.isArray(list?.copies))throw Error('Could not read the saved street houses.');
      return list;
    };
    // Nothing asks again until the street changes, so one lost answer gets a second try.
    const list=await read().catch(()=>new Promise(done=>setTimeout(done,500)).then(read));
    const ids=new Set([...builtins.templates.values()].flat().map(t=>t.id));
    for(const row of list.copies){
      try {
        if(!ids.has(row?.id))throw Error('Unknown street plan.');
        if(typeof row.rev!=='string'||!/^[a-f0-9]{64}$/.test(row.rev))throw Error('Invalid street house revision.');
        const errors=templateProblems(row.template);
        if(row.template?.id!==row.id)errors.push('id does not match the street plan');
        if(errors.length)throw Error(errors.join(', '));
        if(copies.has(row.id))throw Error('Duplicate street house copy.');
        const template={...row.template};
        Object.defineProperty(template,'rev',{value:row.rev});
        copies.set(row.id,template);
      } catch(error){copies.delete(row?.id);copyProblems.push(`Street house ${row?.id??'?'}: ${error.message||error}`);}
    }
    lastCopies.set(builtins,copies);
  } catch(error){
    // Still no list: the houses already on the street stay as they are.
    for(const [id,template]of lastCopies.get(builtins)||[])copies.set(id,template);
    copyProblems.push(`Saved street houses: ${error.message||error}`);
  }
  const templates=new Map([...builtins.templates].map(([id,rows])=>[id,rows.map(t=>copies.get(t.id)||t)]));
  const result={kits:builtins.kits,templates,kitProblems:builtins.problems,copyProblems,problems:[...builtins.problems,...copyProblems]};
  originals.set(result,builtins);return result;
}

export const defaultMix = kits => [...kits.keys()].map(kit => ({kit, weight: 1}));
