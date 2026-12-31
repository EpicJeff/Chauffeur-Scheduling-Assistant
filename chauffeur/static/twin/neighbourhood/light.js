import * as THREE from 'three';
import { stretchPoints } from './templates.js';

// Light houses (design revision 9): one compact file per template plan, made
// offline by tools/neighbourhood_light.py and shipped beside the plans. This
// module owns the file format and turns a file into the same shape bakeType
// returns, so both kinds of house share the batches, tints and lit windows.
//
// Layout, little endian:
//   u32 magic, u32 header length, header JSON padded with spaces to 4 bytes,
//   then per mesh: positions i16 x 3 (2 mm), uvs i16 x 2 (mesh scale),
//   indices u16, normals i8 x 3, padded to 4 bytes.
// Frame: the street bake's own, metres, x right, y up, street towards +z.
export const LIGHT_VERSION = 1;
const MAGIC = 0x314c424e; // "NBL1"
const FT = .3048, STEP = .002;
const pad4 = n => (n + 3) & ~3;
const meshBytes = m => pad4(m.vertices*(6 + 4 + 3) + m.indices*2);
const slotKey = s => JSON.stringify([s.slot, s.id, s.accent ?? (s.naturalFloor ? 'natural-floor' : null)]);

// meshes: [{slot, position, normal, uv, index, ranges:[{openingId,start,count}]}]
export function encodeLight({id, hash, meshes}) {
  if (!id || !hash || !meshes?.length) throw Error('A light house needs an id, a plan hash and meshes.');
  const rows = meshes.map(m => {
    const vertices = m.position.length/3, indices = m.index.length;
    if (!vertices || !indices || indices%3 || vertices > 65535 || m.normal.length !== vertices*3 || m.uv.length !== vertices*2) throw Error(`Light house ${id}: bad mesh ${slotKey(m.slot)}.`);
    if ([m.position, m.normal, m.uv].some(a => a.some(v => !Number.isFinite(v)))) throw Error(`Light house ${id}: non-finite vertex data.`);
    if (m.position.some(v => Math.abs(v/STEP) > 32767)) throw Error(`Light house ${id}: position outside the format's range.`);
    if (m.index.some(i => i < 0 || i >= vertices)) throw Error(`Light house ${id}: index outside its mesh.`);
    return {slot: m.slot, vertices, indices, uvScale: Math.max(1e-6, m.uv.reduce((n, v) => Math.max(n, Math.abs(v)), 0)),
      ranges: (m.ranges || []).map(r => [r.openingId, r.start, r.count])};
  });
  if (new Set(rows.map(r => slotKey(r.slot))).size !== rows.length) throw Error(`Light house ${id}: duplicate slot.`);
  const json = new TextEncoder().encode(JSON.stringify({version: LIGHT_VERSION, id, hash, meshes: rows}));
  const start = 8 + pad4(json.length), out = new Uint8Array(start + rows.reduce((n, r) => n + meshBytes(r), 0)).fill(32, 8, start);
  const view = new DataView(out.buffer);
  view.setUint32(0, MAGIC, true); view.setUint32(4, pad4(json.length), true); out.set(json, 8);
  let at = start;
  rows.forEach((r, k) => {
    const m = meshes[k]; let p = at;
    for (const v of m.position) { view.setInt16(p, Math.round(v/STEP), true); p += 2; }
    for (const v of m.uv) { view.setInt16(p, Math.round(v/r.uvScale*32767), true); p += 2; }
    for (const v of m.index) { view.setUint16(p, v, true); p += 2; }
    for (const v of m.normal) view.setInt8(p++, Math.round(Math.max(-1, Math.min(1, v))*127));
    at += meshBytes(r);
  });
  return out;
}

export function decodeLight(bytes) {
  const a = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes), view = new DataView(a.buffer, a.byteOffset, a.byteLength);
  if (a.length < 8 || view.getUint32(0, true) !== MAGIC) throw Error('Not a light house file.');
  const start = 8 + view.getUint32(4, true);
  if (start > a.length) throw Error('Truncated light house file.');
  const header = JSON.parse(new TextDecoder().decode(a.subarray(8, start)));
  if (header.version !== LIGHT_VERSION) throw Error(`Light house file version ${header.version} is not supported.`);
  if (start + header.meshes.reduce((n, m) => n + meshBytes(m), 0) !== a.length) throw Error('Truncated light house file.');
  let at = start;
  const meshes = header.meshes.map(m => {
    let p = at; at += meshBytes(m);
    const read = (n, size, get) => Float32Array.from({length: n}, () => { const v = get(p); p += size; return v; });
    const position = read(m.vertices*3, 2, q => view.getInt16(q, true)*STEP);
    const uv = read(m.vertices*2, 2, q => view.getInt16(q, true)/32767*m.uvScale);
    const index = Uint16Array.from({length: m.indices}, () => { const v = view.getUint16(p, true); p += 2; return v; });
    const normal = read(m.vertices*3, 1, q => view.getInt8(q)/127);
    return {slot: m.slot, position, uv, index, normal, ranges: m.ranges.map(([openingId, start, count]) => ({openingId, start, count}))};
  });
  return {id: header.id, hash: header.hash, meshes};
}

// One light house stretched to a neighbour type (types.js). The caller owns
// the geometries and frees them through dispose(), exactly as with bakeType.
export function lightBake(type, house) {
  if (house.id !== type.spec.template) throw Error(`Light house ${house.id} is not ${type.spec.template}.`);
  const source = {}, slots = {};
  for (const m of house.meshes) {
    const geometry = new THREE.BufferGeometry(), position = m.position.slice(), plan = [];
    for (let i = 0; i < position.length; i += 3) plan.push([position[i]/FT, -position[i+2]/FT]);
    stretchPoints(plan, type.template, type.spec.delta).forEach(([x, y], i) => { position[i*3] = x*FT; position[i*3+2] = -y*FT; });
    geometry.setAttribute('position', new THREE.BufferAttribute(position, 3));
    geometry.setAttribute('normal', new THREE.BufferAttribute(m.normal.slice(), 3));
    geometry.setAttribute('uv', new THREE.BufferAttribute(m.uv.slice(), 2));
    geometry.setIndex(new THREE.BufferAttribute(m.index.slice(), 1));
    geometry.userData.slot = {...m.slot}; geometry.userData.partRanges = m.ranges.map(r => ({...r}));
    const key = slotKey(m.slot); source[key] = geometry; slots[key] = geometry.userData.slot;
  }
  let disposed = false;
  return {source, slots, stats: {build_ms: 0, extract_ms: 0, dispose_ms: 0},
    dispose() { if (disposed) return; disposed = true; Object.values(source).forEach(g => g.dispose()); }};
}

const fetchLight = async url => {
  const response = await fetch(url);
  if (!response.ok) throw Error(`Light house fetch failed (${response.status}).`);
  return response.arrayBuffer();
};
const shared = new Map();
// Decoded files are shared by every view on the page; a failure is retried.
export const lightKey = (id,rev) => rev ? `${id}@${rev}` : id;
export function loadLight(id, fetchBytes = fetchLight, rev) {
  if (!/^[a-z0-9_-]{1,48}$/.test(id)) return Promise.reject(Error('Invalid light house id.'));
  if (rev !== undefined && (typeof rev !== 'string' || !/^[a-f0-9]{64}$/.test(rev))) return Promise.reject(Error('Invalid street house revision.'));
  const key=lightKey(id,rev);
  const load = () => Promise.resolve().then(()=>fetchBytes(new URL(rev ? `../../../api/house/twin/street-houses/${id}/${rev}.bin` : `./light/${id}.bin`, import.meta.url))).then(bytes => {
    const house = decodeLight(bytes);
    if (house.id !== id) throw Error(`Light house file ${id} holds ${house.id}.`);
    return house;
  });
  if (fetchBytes !== fetchLight) return load();
  if (!shared.has(key)) shared.set(key, load().catch(error => { shared.delete(key); throw error; }));
  return shared.get(key);
}
