// Offline light version of one baked house. `full` is the ordinary
// street bake; `solid` is the same plan baked with no openings.
import {createHash} from 'node:crypto';
import {buildLightHouse as build} from '../static/twin/neighbourhood/light_builder.js';
// lightHash does not include source files; bump when extraction OR the generator changes.
export const BUILDER_VERSION = 3;
// Serialize sorted keys directly: JSON.stringify on a reconstructed object
// would reorder integer-looking keys again, defeating lexical key sorting.
const canonicalJSON = value => {
  if(Array.isArray(value))return '['+value.map(v=>canonicalJSON(v)??'null').join(',')+']';
  if(value&&typeof value==='object')return '{'+Object.keys(value).sort().filter(key=>value[key]!==undefined).map(key=>JSON.stringify(key)+':'+canonicalJSON(value[key])).join(',')+'}';
  return JSON.stringify(value);
};
export function lightHash(template) {
  const data={BUILDER_VERSION};
  for(const key of ['id','plan','accent_finishes','street_slab','elastic','stretch'])data[key]=template[key]??null;
  return createHash('sha256').update(canonicalJSON(data)).digest('hex');
}

// Preserve the offline hash and public API used by --check and tooling.
export async function buildLightHouse(template,kit,options={}) {
  return build(template,kit,{...options,hash:options.hash??lightHash(template)});
}
