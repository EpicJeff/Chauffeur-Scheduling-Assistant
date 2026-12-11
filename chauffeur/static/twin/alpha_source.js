import { LoaderUtils } from 'three';
import { partKeys } from './model_parts.js';

const pngSignature = [137, 80, 78, 71, 13, 10, 26, 10];
const imageReads = new Map();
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
  for (let offset = 33; offset + 12 <= b.length;) {
    const size = view.getUint32(offset), kind = name(offset + 4);
    if (size > b.length - offset - 12) return null;
    if (kind === 'tRNS') return true;
    if (kind === 'IDAT') return false;
    if (kind === 'IEND') return null;
    offset += size + 12;
  }
  return null;
}

// Shared by the model loader and the material-only Library import.
export async function opaqueMaterialIndices(json, imageAlpha) {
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
    catch { return false; }
  }));
  return new Set(decisions.flatMap((opaque, index) => opaque ? [index] : []));
}

async function resourceBytes(uri, parser) {
  const { manager, path = '', requestHeader, crossOrigin } = parser.options;
  const url = manager.resolveURL(LoaderUtils.resolveURL(uri, path));
  if (/^data:/i.test(url)) {
    const comma = url.indexOf(',');
    if (comma < 0) return null;
    const data = url.slice(comma + 1), head = url.slice(0, comma);
    if (/;base64$/i.test(head)) return Uint8Array.from(atob(data), c => c.charCodeAt(0)).buffer;
    const values = [];
    for (let i = 0; i < data.length; i++) {
      if (data[i] === '%') { values.push(parseInt(data.slice(i + 1, i + 3), 16)); i += 2; }
      else values.push(data.charCodeAt(i));
    }
    return new Uint8Array(values).buffer;
  }
  if (!imageReads.has(url)) imageReads.set(url, fetch(url, {
    headers: requestHeader, credentials: crossOrigin === 'use-credentials' ? 'include' : 'same-origin',
  }).then(response => {
    if (!response.ok) throw new Error('Could not read model alpha source.');
    return response.arrayBuffer();
  }).catch(() => null));
  return imageReads.get(url);
}

export async function opaqueGltfMaterials({ parser }) {
  if (!parser?.json) return new Set();
  return opaqueMaterialIndices(parser.json, async index => {
    const image = parser.json.images?.[index];
    if (!image) return null;
    const known = imageCanCarryAlpha(image);
    if (known !== null) return known;
    let bytes;
    if (image.bufferView !== undefined) bytes = await parser.getDependency('bufferView', image.bufferView);
    else if (/^data:/i.test(image.uri || '') || isPng(image.mimeType, image.uri)) bytes = await resourceBytes(image.uri, parser);
    return imageCanCarryAlpha({ ...image, bytes });
  });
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
// from JSON only. Unsupported topology/instancing keeps its old level mode.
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
      if (count === 0) continue;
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

// Only JSON, image headers and their containing buffers are read. In particular
// Draco geometry and texture pixels are never decoded to repair an old level.
export async function opaqueSourcePartKeys(url, path, manager) {
  const response = await fetch(manager.resolveURL(url));
  if (!response.ok) throw new Error('Could not read model alpha source.');
  const bytes = await response.arrayBuffer(), view = new DataView(bytes);
  let json, binary;
  if (bytes.byteLength >= 12 && view.getUint32(0, true) === 0x46546c67) {
    if (view.getUint32(4, true) !== 2 || view.getUint32(8, true) !== bytes.byteLength) throw new Error('Invalid glTF binary.');
    for (let offset = 12; offset + 8 <= bytes.byteLength;) {
      const size = view.getUint32(offset, true), type = view.getUint32(offset + 4, true);
      if (offset + 8 + size > bytes.byteLength) throw new Error('Invalid glTF chunk.');
      const chunk = new Uint8Array(bytes, offset + 8, size);
      if (type === 0x4e4f534a) json = JSON.parse(new TextDecoder().decode(chunk));
      else if (type === 0x004e4942) binary = chunk;
      offset += size + 8;
    }
  } else json = JSON.parse(new TextDecoder().decode(bytes));
  if (!json) throw new Error('Missing glTF JSON.');
  const buffers = new Map();
  const parser = { json, options: { path, manager }, async getDependency(kind, index) {
    const def = json.bufferViews?.[index];
    if (kind !== 'bufferView' || !def) throw new Error('Missing glTF image buffer.');
    if (!buffers.has(def.buffer)) {
      const buffer = json.buffers?.[def.buffer];
      buffers.set(def.buffer, buffer?.uri ? resourceBytes(buffer.uri, parser) : Promise.resolve(binary));
    }
    const data = await buffers.get(def.buffer), start = def.byteOffset || 0;
    if (!data || start + def.byteLength > data.byteLength) throw new Error('Invalid glTF image buffer.');
    return data.slice(start, start + def.byteLength);
  } };
  return sourcePartKeys(json, await opaqueGltfMaterials({ parser }));
}
