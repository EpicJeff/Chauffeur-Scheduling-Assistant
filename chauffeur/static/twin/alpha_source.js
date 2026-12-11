import { LoaderUtils } from 'three';
import { partKeys } from './model_parts.js';

const pngSignature = [137, 80, 78, 71, 13, 10, 26, 10];
const imageReads = new Map();
const sourceReads = new Map();
const isPng = (mime, uri) => mime === 'image/png' || /\.png(?:[?#]|$)/i.test(uri || '') || /^data:image\/png[;,]/i.test(uri || '');

// Unknown is deliberately distinct from opaque. No pixels are decoded.
export function imageCanCarryAlpha({ mimeType, uri, bytes } = {}) {
  if (mimeType === 'image/jpeg' || /\.jpe?g(?:[?#]|$)/i.test(uri || '') || /^data:image\/jpeg[;,]/i.test(uri || '')) return false;
  if (!bytes) return null;
  const b = bytes instanceof ArrayBuffer ? new Uint8Array(bytes)
    : new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (b.length < 33 || !pngSignature.every((value, i) => b[i] === value)) return null;
  const view = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const name = offset => String.fromCharCode(...b.subarray(offset, offset + 4));
  if (view.getUint32(8) !== 13 || name(12) !== 'IHDR') return null;
  const type = b[25];
  if ([3, 4, 6].includes(type)) return true;
  if (![0, 2].includes(type)) return null;
  for (let offset = 33; offset + 8 <= b.length;) {
    const size = view.getUint32(offset), kind = name(offset + 4);
    if (kind === 'tRNS') return true;
    if (kind === 'IDAT') return false;
    if (size > b.length - offset - 12) return null;
    if (kind === 'IEND') return null;
    offset += size + 12;
  }
  return null;
}

// Shared by the model loader and the material-only Library import.
export async function opaqueMaterialIndices(json, imageAlpha, { strict = false } = {}) {
  const vertexAlpha = new Set();
  for (const mesh of json.meshes || []) for (const p of mesh.primitives || [])
    if (json.accessors?.[p.attributes?.COLOR_0]?.type === 'VEC4') vertexAlpha.add(p.material);
  const decisions = await Promise.all((json.materials || []).map(async (def, index) => {
    if (!['MASK', 'BLEND'].includes(def.alphaMode) || vertexAlpha.has(index)
        || def.extensions?.KHR_materials_transmission?.transmissionFactor > 0) return false;
    const pbr = def.pbrMetallicRoughness || {}, alpha = pbr.baseColorFactor?.[3] ?? 1;
    if (def.alphaMode === 'BLEND' ? alpha !== 1 : !(alpha >= (def.alphaCutoff ?? .5))) return false;
    if (!pbr.baseColorTexture) return true;
    const texture = json.textures?.[pbr.baseColorTexture.index];
    if (!texture || Object.keys(texture.extensions || {}).length || texture.source === undefined) return false;
    try { return await imageAlpha(texture.source) === false; }
    catch (error) { if (strict) throw error; return false; }
  }));
  return new Set(decisions.flatMap((opaque, index) => opaque ? [index] : []));
}

function dataBytes(url) {
  const comma = url.indexOf(',');
  if (comma < 0) throw new Error('Invalid model data URI.');
  const data = url.slice(comma + 1), head = url.slice(0, comma);
  if (/;base64$/i.test(head)) return Uint8Array.from(atob(data), c => c.charCodeAt(0)).buffer;
  const values = [];
  for (let i = 0; i < data.length; i++) {
    if (data[i] === '%') { values.push(parseInt(data.slice(i + 1, i + 3), 16)); i += 2; }
    else values.push(data.charCodeAt(i));
  }
  return new Uint8Array(values).buffer;
}

// Request just enough prefix to reach the first IDAT header, never its pixels.
async function imageAlphaPrefix(image, read) {
  const known = imageCanCarryAlpha(image);
  if (known !== null) return known;
  let length = 33;
  for (;;) {
    const b = new Uint8Array(await read(length));
    const answer = imageCanCarryAlpha({ ...image, bytes: b });
    if (answer !== null) return answer;
    if (b.length < length || !pngSignature.every((v, i) => b[i] === v) || ![0, 2].includes(b[25])) return null;
    const view = new DataView(b.buffer, b.byteOffset, b.byteLength);
    if (view.getUint32(8) !== 13 || String.fromCharCode(...b.subarray(12, 16)) !== 'IHDR') return null;
    let offset = 33;
    while (offset + 8 <= b.length) {
      const size = view.getUint32(offset);
      if (String.fromCharCode(...b.subarray(offset + 4, offset + 8)) === 'IEND') return null;
      offset += size + 12;
    }
    length = offset + 8;
  }
}

export const blobImageCanCarryAlpha = (image, blob) => imageAlphaPrefix(image, n => blob.slice(0, n).arrayBuffer());

async function resourceAlpha(image, parser) {
  const { manager, path = '', requestHeader, crossOrigin } = parser.options;
  const url = manager.resolveURL(LoaderUtils.resolveURL(image.uri, path));
  if (/^data:/i.test(url)) return imageCanCarryAlpha({ ...image, bytes: dataBytes(url) });
  if (!imageReads.has(url)) {
    const pending = (async () => {
      const response = await fetch(url, { headers: requestHeader,
        credentials: crossOrigin === 'use-credentials' ? 'include' : 'same-origin' });
      if (!response.ok) throw new Error('Could not read model alpha source.');
      const reader = response.body?.getReader();
      if (!reader) return imageCanCarryAlpha({ ...image, bytes: await response.arrayBuffer() });
      let bytes = new Uint8Array(), done = false;
      try {
        return await imageAlphaPrefix(image, async n => {
          while (bytes.length < n && !done) {
            const chunk = await reader.read(); done = chunk.done;
            if (chunk.value) {
              const joined = new Uint8Array(bytes.length + chunk.value.length);
              joined.set(bytes); joined.set(chunk.value, bytes.length); bytes = joined;
            }
          }
          return bytes;
        });
      } finally { await reader.cancel(); }
    })().catch(error => { if (imageReads.get(url) === pending) imageReads.delete(url); throw error; });
    imageReads.set(url, pending); // Only false | true | null survives the read.
  }
  return imageReads.get(url);
}

export function forgetAlphaSources(assetId) {
  const segment = encodeURIComponent(assetId) + '/';
  for (const cache of [imageReads, sourceReads]) for (const url of cache.keys()) if (url.includes(segment)) cache.delete(url);
}

export async function opaqueGltfMaterials({ parser }, options = {}) {
  if (!parser?.json) return new Set();
  return opaqueMaterialIndices(parser.json, async index => {
    const image = parser.json.images?.[index];
    if (!image) return null;
    const known = imageCanCarryAlpha(image);
    if (known !== null) return known;
    if (image.bufferView !== undefined) {
      if (parser.imageAlpha) return parser.imageAlpha(image);
      return imageCanCarryAlpha({ ...image, bytes: await parser.getDependency('bufferView', image.bufferView) });
    }
    if (/^data:/i.test(image.uri || '') || isPng(image.mimeType, image.uri)) return resourceAlpha(image, parser);
    return null;
  }, options);
}

export function makeOpaque(material) {
  material.alphaTest = 0;
  material.transparent = false;
  material.depthWrite = true;
  material.opacity = 1;
  material.userData.alphaMode = 'opaque';
  material.needsUpdate = true;
}

// Mirror stampParts' first-appearance order and GLTFLoader's material clones
// from JSON only, including zero-count primitives. Unsupported topology or
// instancing keeps its old level mode.
function sourcePartKeys(json, opaque) {
  const materials = [], seen = new Set();
  let safe = true;
  function visit(index, ancestors = new Set()) {
    if (ancestors.has(index)) { safe = false; return; }
    const node = json.nodes?.[index];
    if (!node) { safe = false; return; }
    if (node.extensions?.EXT_mesh_gpu_instancing) { safe = false; return; }
    const next = new Set(ancestors).add(index);
    for (const p of json.meshes?.[node.mesh]?.primitives || []) {
      if (p.mode !== undefined && p.mode < 4) continue; // dropEdgeLines
      if (p.mode !== undefined && ![4, 5, 6].includes(p.mode)) { safe = false; continue; }
      const a = p.attributes || {};
      const count = json.accessors?.[p.indices ?? a.POSITION]?.count;
      if (count === undefined) { safe = false; continue; }
      const variant = JSON.stringify([p.material ?? null, a.TANGENT === undefined, a.COLOR_0 !== undefined, a.NORMAL === undefined]);
      if (seen.has(variant)) continue;
      seen.add(variant);
      const def = json.materials?.[p.material] || {};
      materials.push({ name: def.name || '', key: def.extras?.partKey, opaque: opaque.has(p.material) });
    }
    for (const child of node.children || []) visit(child, next);
  }
  const scene = json.scenes?.[json.scene ?? 0];
  if (!scene) return new Set();
  for (const node of scene.nodes || []) visit(node);
  if (!safe) return new Set();
  const keys = partKeys(materials.map(m => m.name)), decisions = new Map();
  materials.forEach((m, i) => {
    const key = m.key || keys[i];
    decisions.set(key, (decisions.get(key) ?? true) && m.opaque);
  });
  return new Set([...decisions].filter(([, opaque]) => opaque).map(([key]) => key));
}

// A server without Range support answers 200: retain that full response only
// for this decision, then release it. External .bin buffers are never cached.
function rangeReader(url) {
  let full;
  return async (start, end) => {
    if (full) return full.slice(start, end);
    const response = await fetch(url, { headers: { Range: `bytes=${start}-${end - 1}` } });
    if (!response.ok) throw new Error('Could not read model alpha source.');
    const bytes = await response.arrayBuffer();
    if (response.status === 200) { full = bytes; return full.slice(start, end); }
    const range = response.headers.get('Content-Range');
    if (response.status !== 206 || !range?.startsWith(`bytes ${start}-`) || bytes.byteLength !== end - start)
      throw new Error('Invalid model alpha source range.');
    return bytes;
  };
}

async function readSourcePartKeys(url, path, manager) {
  const read = rangeReader(url);
  let json, binaryStart, binaryLength, binaryHeader;
  if (/\.gltf(?:[?#]|$)/i.test(url)) {
    // Embedded data-URI geometry is unavoidably part of this JSON download.
    const response = await fetch(url);
    if (!response.ok) throw new Error('Could not read model alpha source.');
    json = await response.json();
  } else {
    const header = await read(0, 20), view = new DataView(header);
    if (header.byteLength >= 20 && view.getUint32(0, true) === 0x46546c67) {
      const size = view.getUint32(12, true), total = view.getUint32(8, true);
      if (view.getUint32(4, true) !== 2 || view.getUint32(16, true) !== 0x4e4f534a || 20 + size > total)
        throw new Error('Invalid glTF binary.');
      json = JSON.parse(new TextDecoder().decode(await read(20, 20 + size)));
      binaryStart = 28 + size;
      binaryLength = total - binaryStart;
    } else {
      const response = await fetch(url);
      if (!response.ok) throw new Error('Could not read model alpha source.');
      json = await response.json();
    }
  }
  if (!json) throw new Error('Missing glTF JSON.');
  const buffers = new Map();
  const parser = { json, options: { path, manager }, async imageAlpha(image) {
    const def = json.bufferViews?.[image.bufferView], buffer = json.buffers?.[def?.buffer];
    if (!def || !buffer) throw new Error('Missing glTF image buffer.');
    const start = def.byteOffset || 0;
    if (start + def.byteLength > buffer.byteLength) throw new Error('Invalid glTF image buffer.');
    if (/^data:/i.test(buffer.uri || '')) {
      if (!buffers.has(def.buffer)) buffers.set(def.buffer, dataBytes(buffer.uri));
      const bytes = buffers.get(def.buffer);
      if (start + def.byteLength > bytes.byteLength) throw new Error('Invalid glTF image buffer.');
      return imageAlphaPrefix(image, n => bytes.slice(start, start + Math.min(n, def.byteLength)));
    }
    let imageRead;
    if (buffer.uri) {
      // Scoped to this source read: answers are cached, geometry bytes are not.
      if (!buffers.has(def.buffer)) buffers.set(def.buffer, rangeReader(manager.resolveURL(LoaderUtils.resolveURL(buffer.uri, path))));
      imageRead = buffers.get(def.buffer);
    } else {
      if (binaryStart === undefined || start + def.byteLength > binaryLength) throw new Error('Invalid glTF image buffer.');
      binaryHeader ||= read(binaryStart - 8, binaryStart).then(bytes => {
        const view = new DataView(bytes);
        if (bytes.byteLength !== 8 || view.getUint32(4, true) !== 0x004e4942 || view.getUint32(0, true) !== binaryLength)
          throw new Error('Invalid glTF binary buffer.');
      });
      await binaryHeader;
      imageRead = (from, to) => read(binaryStart + from, binaryStart + to);
    }
    let prefix = new Uint8Array();
    return imageAlphaPrefix(image, async n => {
      const length = Math.min(n, def.byteLength);
      if (length > prefix.length) {
        const suffix = new Uint8Array(await imageRead(start + prefix.length, start + length));
        if (suffix.length !== length - prefix.length) throw new Error('Invalid glTF image buffer.');
        const joined = new Uint8Array(length); joined.set(prefix); joined.set(suffix, prefix.length); prefix = joined;
      }
      return prefix;
    });
  } };
  return sourcePartKeys(json, await opaqueGltfMaterials({ parser }, { strict: true }));
}

// Shared by every bake snapshot and level load. Failures retry on the next read.
export function opaqueSourcePartKeys(url, path, manager) {
  const resolved = manager.resolveURL(url);
  if (!sourceReads.has(resolved)) {
    const pending = readSourcePartKeys(resolved, path, manager).catch(error => {
      if (sourceReads.get(resolved) === pending) sourceReads.delete(resolved);
      throw error;
    });
    sourceReads.set(resolved, pending);
  }
  return sourceReads.get(resolved);
}
