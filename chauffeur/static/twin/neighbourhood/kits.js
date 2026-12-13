import { kitProblems } from './kit.js';

// Resolve against this module, including when served through HA ingress.
const fetchKitJson = async url => {
  const response = await fetch(url);
  if (!response.ok) throw Error(`Kit fetch failed (${response.status}).`);
  return response.json();
};
let sharedLoad=null;
export function loadKits(fetchJson=fetchKitJson) {
  if(fetchJson!==fetchKitJson)return readKits(fetchJson);
  if(!sharedLoad)sharedLoad=readKits(fetchJson).then(result=>{
    if(result.problems.length)sharedLoad=null;
    return result;
  },error=>{sharedLoad=null;throw error;});
  return sharedLoad;
}
export const kitThumbnail = id => new URL(`./kits/thumbs/${id}.webp`,import.meta.url).href;

async function readKits(fetchJson) {
  const index = await fetchJson(new URL('./kits/index.json', import.meta.url));
  if (index?.version !== 1 || !Array.isArray(index.kits)) throw Error('Invalid kit index.');
  const kits = new Map(), problems = [];
  for (const id of index.kits) {
    try {
      if (typeof id !== 'string' || !/^[a-z0-9_-]{1,48}$/.test(id)) throw Error('Invalid kit filename.');
      const kit = await fetchJson(new URL(`./kits/${id}.json`, import.meta.url));
      const errors = kitProblems(kit);
      if (kit.id !== id) errors.push('id does not match filename');
      if (kits.has(id)) errors.push('duplicate id');
      if (errors.length) throw Error(errors.join(', '));
      kits.set(id, kit);
    } catch (error) { problems.push(`${id}: ${error.message || error}`); }
  }
  return {kits, problems};
}

export const defaultMix = kits => [...kits.keys()].map(kit => ({kit, weight: 1}));
