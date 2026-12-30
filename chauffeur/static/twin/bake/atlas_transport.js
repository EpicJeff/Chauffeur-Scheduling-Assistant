import * as THREE from '../../vendor/three-r187/three.module.js';
import {loadingPause} from '../loading_budget.js';
import { packBanks, fingerprint, atlasMesh, heightfieldExtent, prepareReceivers, roomData } from './atlas.js';
import { authoredGeometry, plantRevisions } from './geometry_key.js';
import { plantSpeciesMap } from '../plant_species.js';
import { plantMixMap } from '../plant_mixes.js';
import { bakeSource, bakeSourceAsync, bakeSourceGuard, evictBakeSource, bakeReceiverRoots } from './source.js';
import { bindReceivers } from './bindings.js';
import { ATLAS_VERSION, ATLAS_WORKER_VERSION, chimneyFeetStamp } from './atlas_versions.js';
import { atlasParts, receiverPart } from './atlas_parts.js';

export function covered(root) {
  const meshes = [];
  root.traverse(m => { if (atlasMesh(m)) meshes.push(m); });
  return meshes;
}
export function geometryData(g, copy = true) {
  return { attributes: Object.fromEntries(Object.entries(g.attributes).map(([name, a]) =>
    [name, { array: copy ? a.array.slice() : a.array, itemSize: a.itemSize, normalized: a.normalized }])),
    index: g.index ? (copy ? g.index.array.slice() : g.index.array) : null, userData: g.userData };
}
export function geometryFrom(data) {
  const g = new THREE.BufferGeometry();
  for (const [name, a] of Object.entries(data.attributes)) g.setAttribute(name, new THREE.BufferAttribute(a.array, a.itemSize, a.normalized));
  if (data.index) g.setIndex(new THREE.BufferAttribute(data.index, 1));
  g.userData = data.userData; return g;
}
export function buffers(data) {
  const list = [];
  const visit = v => {
    if (!v || typeof v !== 'object') return;
    if (ArrayBuffer.isView(v)) { if (!list.includes(v.buffer)) list.push(v.buffer); }
    else for (const x of Object.values(v)) visit(x);
  };
  visit(data); return list;
}
export function atlasJob(root,plan,layout) {
  const steps=atlasJobSteps(root,plan,layout,bakeSource(root));let step;
  do {step=steps.next();}while(!step.done);return step.value;
}
export async function atlasJobAsync(root,plan,layout,{signal,pause=loadingPause({signal,maxSlice:1000})}={}) {
  const check=()=>{if(signal?.aborted || root.userData.disposed)throw new Error('Atlas cancelled.');};
  for(let attempt=0;attempt<2;attempt++) {
    check();
    const source=await bakeSourceAsync(root,{signal,pause});
    const valid=bakeSourceGuard(root,source);
    if(!valid()){evictBakeSource(root,source);continue;}
    const steps=atlasJobSteps(root,plan,layout,source);
    try {
      let step;
      while(!(step=steps.next()).done){check();valid.check();if(!pause.due || pause.due())await pause(step.value);check();valid.check();}
      check();if(valid())return step.value;
      evictBakeSource(root,source);
    } catch(error) {check();valid.check();throw error;}
    finally {steps.return();}
  }
  check();return atlasJob(root,plan,layout);
}
function* atlasJobSteps(root, plan, layout, source) {
  const neutral=source!==root;root=source;
  root.updateMatrixWorld(true);
  const meshes = [];
  for (const m of covered(root)) {
    let buildingId;
    for (let p = m; p && !buildingId; p = p.parent) buildingId = p.userData.buildingId;
    const geometry={attributes:{},index:null,userData:m.geometry.userData};
    const copy=function* (array) {
      const result=new array.constructor(array.length), size=Math.max(1,Math.floor(262144/array.BYTES_PER_ELEMENT));
      for(let i=0;i<array.length;i+=size){result.set(array.subarray(i,i+size),i);yield 'copy-buffer';}
      return result;
    };
    for(const [name,a] of Object.entries(m.geometry.attributes))geometry.attributes[name]={array:yield* copy(a.array),itemSize:a.itemSize,normalized:a.normalized};
    if(m.geometry.index)geometry.index=yield* copy(m.geometry.index.array);
    meshes.push({geometry,matrix:m.matrixWorld.toArray(),name:m.material.name,buildingId,atlasPart:receiverPart(m)});
    yield 'copy-mesh';
  }
  const hash = fingerprint(), uvs = fingerprint();
  function* add(hash,value) {
    if(typeof value==='string'){hash.add(value);return;}
    const bytes=new Uint8Array(value.buffer,value.byteOffset,value.byteLength);
    for(let i=0;i<bytes.length;i+=65536){hash.add(bytes.subarray(i,i+65536));yield 'hash-buffer';}
  }
  // Geometry and room outlines drive the cache. Device movement does not.
  hash.add(ATLAS_WORKER_VERSION); hash.add(authoredGeometry(plan)); hash.add(JSON.stringify(layout));
  for (const m of meshes) {
    hash.add(JSON.stringify([m.matrix, m.name, m.buildingId]));
    // Graded terrain's grid is tiered; its shape is authored (lot, terraces): one key per house.
    if (m.geometry.userData?.bakeHeightfield) { hash.add(JSON.stringify(['heightfield', heightfieldExtent(geometryFrom(m.geometry))])); continue; }
    // Base uv is hashed once, into uvKey, which the input key then folds in.
    for (const [name, a] of Object.entries(m.geometry.attributes)) { hash.add(name); if (name !== 'uv') yield* add(hash,a.array); }
    if (m.geometry.index) yield* add(hash,m.geometry.index);
    yield* add(uvs,m.geometry.attributes.uv?.array || new Float32Array(0)); uvs.add('|');yield 'hash-mesh';
  }
  // Neutral buffers share topology across render tiers. Keep that shared key
  // while invalidating stored pre-feet chimney UVs once.
  const chimneyStamp = neutral ? chimneyFeetStamp(plan) : '';
  const uvKey = neutral ? 'neutral-surface-topology' + chimneyStamp : uvs.key();
  if (!neutral || chimneyStamp) hash.add('uv:' + uvKey);
  // The layout key ignores base uv, but the cached result carries clipped geometry with
  // it: uvKey says which base uv that geometry holds (see loadAtlas).
  const terrainStep=Math.max(1,...meshes.filter(m=>m.geometry.userData?.bakeHeightfield)
    .map(m=>m.geometry.userData.bakeTerrainStep || 1));
  const revisions = plantRevisions(plan);
  const plantSpecies = Object.fromEntries(Object.entries({...revisions.plant_species, ...revisions.mix_species})
    .filter(([id]) => plantSpeciesMap()[id]).map(([id, revision]) => [id, {id, revision}]));
  const plantMixes = Object.fromEntries(Object.keys(revisions.plant_mixes || {}).filter(id => plantMixMap()[id]).map(id => [id, plantMixMap()[id]]));
  return { meshes, plan, layout, plantSpecies, plantMixes, plantRevisions: revisions, terrainStep, cacheKey: hash.key(), uvKey };
}
export function packAtlas(atlas, meshes) {
  if (atlas.sourceRoot) meshes=atlas.transportMeshes || covered(atlas.sourceRoot);
  const charts = list => list.map(c => ({ ...c, mesh: meshes.indexOf(c.mesh),
    ...(c.proxies ? { proxies: c.proxies.map(p => ({ ...p, mesh: meshes.indexOf(p.mesh) })) } : {}) }));
  return { key: atlas.key, parts: atlas.parts,
    room: { pages: atlas.room.pages, rooms: atlas.room.rooms, plan: atlas.room.plan, charts: charts(atlas.room.charts) },
    geometries: meshes.map(m => geometryData(m.geometry)) };
}
export function applyAtlas(data, root, layout, {source = bakeSource(root), meshes = covered(source)} = {}) {
  const charts = data.room.charts.map(c => ({ ...c, mesh: meshes[c.mesh],
    ...(c.proxies ? { proxies: c.proxies.map(p => ({ ...p, mesh: meshes[p.mesh] })) } : {}) }));
  if (data.geometries.length !== meshes.length || charts.some(c => !c.mesh || c.proxies?.some(p => !p.mesh)))
    throw new Error('Atlas meshes do not match the house.');
  const geometries = data.geometries.map(geometryFrom);
  geometries.forEach((g, i) => { const old = meshes[i].geometry; meshes[i].geometry = g; old.dispose(); });
  const room = { ...data.room, charts };
  room.packBanks = (lights, slots) => packBanks(room, lights, layout.room, slots);
  const atlas={key:data.key,parts:data.parts,room};
  if(source!==root){atlas.sourceRoot=source;bindReceivers(atlas,bakeReceiverRoots(root).flatMap(node=>prepareReceivers(node,room.plan)),layout.room?.page ?? 2048);}
  return atlas;
}

// Existing caches retain the same key and geometry. Derive missing diagnostics
// from their already prepared buffers, using today's hierarchy and names.
export function cachedAtlasParts(data, job) {
  const ro = {density: 4, page: 2048, gutter: 2, ...job.layout?.room}, rooms = roomData(job.plan);
  const parts = atlasParts(job.plan, authoredGeometry(job.plan), JSON.stringify([
    ATLAS_VERSION, job.plan.generatorVersion ?? null, ro, [...rooms.buildings], rooms.rooms,
  ]), job.generator);
  data.geometries.forEach((g, i) => {
    const mesh = job.meshes[i], hash = fingerprint();
    hash.add(mesh.name || ''); hash.add(JSON.stringify(mesh.matrix));
    if (g.userData?.bakeHeightfield) {
      const geometry = geometryFrom(g);
      hash.add(JSON.stringify(['heightfield', heightfieldExtent(geometry)])); geometry.dispose();
    } else for (const name of ['position', 'normal']) if (g.attributes[name]) hash.add(g.attributes[name].array);
    parts.add(mesh.atlasPart, hash.key());
  });
  return parts.finish();
}

// ATL1: magic (4 bytes), little-endian JSON byte length (4), UTF-8 header,
// padding to 8 bytes, then one buffer. Paths in a separate descriptor table
// preserve arbitrary userData objects, even ones resembling array descriptors.
const arrayTypes = Object.fromEntries([Int8Array, Uint8Array, Uint8ClampedArray,
  Int16Array, Uint16Array, Int32Array, Uint32Array, Float32Array, Float64Array]
  .map(Type => [Type.name, Type]));
const aligned = n => Math.ceil(n / 8) * 8;
export const MAX_ATLAS_BYTES = 64 * 1024 * 1024;
// Bound inflation separately: the owner's 7 MiB upload expands to about 60 MiB.
const MAX_EXPANDED_BYTES = 256 * 1024 * 1024;
const cancelled = signal => { if (signal?.aborted) throw new Error('Atlas cancelled.'); };

async function streamBytes(stream, signal, limit = MAX_EXPANDED_BYTES, pause) {
  const reader = stream.getReader(), parts = [];
  let length = 0;
  const abort = () => { reader.cancel().catch(() => {}); };
  signal?.addEventListener('abort', abort, { once: true });
  try {
    cancelled(signal);
    while (true) {
      const { value, done } = await reader.read();
      pause?.progress?.();
      cancelled(signal);
      if (done) break;
      length += value.byteLength;
      if (length > limit) throw new Error('Atlas container exceeds its size limit.');
      parts.push(value);
    }
    const bytes = new Uint8Array(length); let offset = 0;
    for (const part of parts) {
      if (pause) await pause();
      bytes.set(part, offset);
      offset += part.byteLength;
    }
    return bytes;
  } finally { abort(); signal?.removeEventListener('abort', abort); }
}

export async function encodeAtlas(data, { signal, compress = true } = {}) {
  cancelled(signal);
  const arrays = [], chunks = []; let size = 0;
  const visit = (value, path = []) => {
    if (ArrayBuffer.isView(value)) {
      if (!Object.hasOwn(arrayTypes, value.constructor.name)) throw new Error('Unsupported atlas array.');
      size = aligned(size);
      arrays.push({ path, type: value.constructor.name, offset: size, length: value.length });
      chunks.push({ offset: size, bytes: new Uint8Array(value.buffer, value.byteOffset, value.byteLength) });
      size += value.byteLength;
      return null;
    }
    if (Array.isArray(value)) return value.map((v, i) => visit(v, [...path, i]));
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, visit(v, [...path, k])]));
    return value;
  };
  const header = new TextEncoder().encode(JSON.stringify({ data: visit(data), arrays }));
  const start = aligned(8 + header.length);
  if (start + size > MAX_EXPANDED_BYTES) throw new Error('Expanded atlas exceeds 256 MiB.');
  const bytes = new Uint8Array(start + size);
  bytes.set([65, 84, 76, 49]); new DataView(bytes.buffer).setUint32(4, header.length, true);
  bytes.set(header, 8);
  for (const chunk of chunks) bytes.set(chunk.bytes, start + chunk.offset);
  cancelled(signal);
  if (compress && globalThis.CompressionStream) {
    return streamBytes(new Blob([bytes]).stream().pipeThrough(new CompressionStream('gzip')), signal, MAX_ATLAS_BYTES);
  }
  if (bytes.length > MAX_ATLAS_BYTES) throw new Error('Atlas exceeds 64 MiB without compression.');
  return bytes;
}

export async function decodeAtlas(input, { signal, pause } = {}) {
  pause ??= loadingPause({signal});
  cancelled(signal);
  let bytes = new Uint8Array(input);
  if (bytes.length > MAX_ATLAS_BYTES) throw new Error('Atlas exceeds 64 MiB.');
  if (bytes[0] === 31 && bytes[1] === 139) {
    bytes = await streamBytes(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')),
      signal, MAX_EXPANDED_BYTES, pause);
  }
  if (bytes.length < 8 || bytes.length > MAX_EXPANDED_BYTES ||
      bytes[0] !== 65 || bytes[1] !== 84 || bytes[2] !== 76 || bytes[3] !== 49) throw new Error('Invalid atlas container.');
  const length = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength).getUint32(4, true);
  const start = aligned(8 + length);
  if (start > bytes.length) throw new Error('Truncated atlas header.');
  const { data, arrays } = JSON.parse(new TextDecoder().decode(bytes.subarray(8, 8 + length)));
  for (const { path, type, offset, length: count } of arrays) {
    if (pause) await pause();
    const Type = Object.hasOwn(arrayTypes, type) && arrayTypes[type];
    if (!Type || !Number.isSafeInteger(offset) || offset < 0 || offset % 8 ||
        !Number.isSafeInteger(count) || count < 0 || start + offset + count * Type.BYTES_PER_ELEMENT > bytes.length ||
        !Array.isArray(path) || !path.length) throw new Error('Invalid atlas array.');
    let parent = data;
    for (const key of path.slice(0, -1)) {
      if (!parent || !Object.hasOwn(parent, key)) throw new Error('Invalid atlas array path.');
      parent = parent[key];
    }
    const key = path.at(-1);
    if (!parent || !Object.hasOwn(parent, key) || parent[key] !== null) throw new Error('Invalid atlas array path.');
    // Own each array independently, as the worker transport/IndexedDB do today.
    Object.defineProperty(parent, key, { value: new Type(bytes.buffer.slice(bytes.byteOffset + start + offset,
      bytes.byteOffset + start + offset + count * Type.BYTES_PER_ELEMENT)), enumerable: true, writable: true, configurable: true });
  }
  cancelled(signal);
  return data;
}
