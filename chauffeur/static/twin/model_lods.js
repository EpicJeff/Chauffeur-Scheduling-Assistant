import * as THREE from 'three';
import { MeshoptSimplifier } from '../vendor/meshoptimizer-1.3.0/meshopt_simplifier.js';
import { simplifyMesh, simplifyModel } from './lod_worker.js';
import { DEFAULT_LOD_REDUCE, partKeys, sameLodReduce } from './model_parts.js';

export const LOD_RATIOS = [.25, .05];
export const LOD_TEXTURE_SIZES = [1024, 512];
export const LOD_MAX_ERROR = .01;
export const LOD_SMALL_TRIANGLES = 1000;
export const LOD_FALLBACK_MAX_TRIANGLES = 200000;
const MODEL_WORKER_TIMEOUT = 120000;
export const LOD_NEAR_RADII = 8;
export const LOD_FAR_RADII = 24;
export const LOD_HYSTERESIS = .1;
export const lodLevel = (tier, distance, radius) => tier === 'low' ? 2 : distance < radius * LOD_NEAR_RADII ? 0 : tier === 'medium' || distance < radius * LOD_FAR_RADII ? 1 : 2;

const cancelled = signal => { if (signal?.aborted) throw Object.assign(new Error('Making lighter versions cancelled.'), { cancelled: true }); };
export function idle(signal) {
  cancelled(signal);
  return new Promise((resolve, reject) => {
    const finish = () => { signal?.removeEventListener('abort', abort); try { cancelled(signal); resolve(); } catch (e) { reject(e); } };
    const abort = () => { clearTimeout(timer); if (handle !== null) globalThis.cancelIdleCallback?.(handle); signal?.removeEventListener('abort', abort); reject(Object.assign(new Error('Making lighter versions cancelled.'), { cancelled: true })); };
    let handle = null;
    const timer = setTimeout(finish, 250);
    if (globalThis.requestIdleCallback) handle = requestIdleCallback(() => { clearTimeout(timer); finish(); }, { timeout: 250 });
    signal?.addEventListener('abort', abort, { once: true });
  });
}

// rAF callbacks precede paint; two frames let the dialog/progress actually paint.
export async function frame(signal) {
  cancelled(signal);
  await new Promise((resolve, reject) => {
    const finish = () => { signal?.removeEventListener('abort', abort); resolve(); };
    const abort = () => {
      if (globalThis.requestAnimationFrame) globalThis.cancelAnimationFrame?.(handle); else clearTimeout(handle);
      signal?.removeEventListener('abort', abort);
      reject(Object.assign(new Error('Making lighter versions cancelled.'), { cancelled: true }));
    };
    const handle = globalThis.requestAnimationFrame ? requestAnimationFrame(finish) : setTimeout(finish, 0);
    signal?.addEventListener('abort', abort, { once: true });
  });
  cancelled(signal);
}

function workerSession(signal) {
  let worker, pending, disabled = false, serial = 0;
  const close = () => { worker?.terminate(); worker = null; clearTimeout(pending?.timer); };
  const abort = () => { close(); pending?.reject(Object.assign(new Error('Making lighter versions cancelled.'), { cancelled: true })); pending = null; };
  signal?.addEventListener('abort', abort, { once: true });
  return {
    async run(mesh, model) {
      cancelled(signal);
      const urls = globalThis.window?.chfLodWorker;
      if (disabled || !globalThis.Worker || !urls) return null;
      try {
        if (!worker) {
          worker = new Worker(urls.worker, { type: 'module', name: 'model-lods' });
          worker.onmessage = ({ data }) => {
            if (!pending || data.id !== pending.id) return;
            const job = pending; clearTimeout(job.timer); pending = null;
            data.error ? job.reject(new Error(data.error)) : job.resolve(data);
          };
          worker.onerror = worker.onmessageerror = () => { clearTimeout(pending?.timer); pending?.reject(new Error('Lighter-version worker failed.')); pending = null; };
        }
        return await new Promise((resolve, reject) => {
          const id = ++serial; pending = { id, resolve, reject };
          pending.timer = setTimeout(() => reject(new Error('Lighter-version worker did not answer.')), model ? MODEL_WORKER_TIMEOUT : 60000);
          const inputs = mesh ? [mesh] : model.parts.flatMap(part => part.chunks);
          const transfers = new Set();
          for (const input of inputs) {
            transfers.add(input.indices.buffer);
            for (const attr of Object.values(input.attributes)) transfers.add(attr.array.buffer);
          }
          worker.postMessage({ id, ...(mesh ? { mesh } : { model }), simplifierUrl: urls.simplifier }, [...transfers]);
        });
      } catch (error) {
        close(); pending = null; disabled = true;
        cancelled(signal); return null;
      }
    },
    dispose() { close(); signal?.removeEventListener('abort', abort); },
  };
}

async function meshCopy(source, ratio, signal, error = LOD_MAX_ERROR) {
  const count = source.index?.count || source.attributes.position.count;
  const indices = new Uint32Array(count), attributes = {};
  for (let start = 0; start < count; start += 8192) {
    for (let i = start; i < Math.min(start + 8192, count); ++i) indices[i] = source.index ? source.index.getX(i) : i;
    await frame(signal);
  }
  for (const [name, attr] of Object.entries(source.attributes)) {
    const array = new Float32Array(attr.count * attr.itemSize);
    for (let start = 0; start < attr.count; start += 8192) {
      for (let i = start; i < Math.min(start + 8192, attr.count); ++i)
        for (let c = 0; c < attr.itemSize; ++c) array[i * attr.itemSize + c] = attr.getComponent(i, c);
      await frame(signal);
    }
    attributes[name] = { array, itemSize: attr.itemSize };
  }
  return { indices, attributes, ratio, error, weights: attributes.uv ? [.5, .5, .5, .1, .1] : [.5, .5, .5], lockBorder: true };
}

export async function simplifyGeometry(source, ratio, signal, session, error = LOD_MAX_ERROR, measure) {
  cancelled(signal);
  const triangles = (source.index?.count || source.attributes.position.count) / 3;
  if (triangles < LOD_SMALL_TRIANGLES) return source.clone();
  if (Object.keys(source.morphAttributes).length) throw new Error('Animated models keep their original version.');
  const ownSession = !session; session ||= workerSession(signal);
  const skip = () => { throw Object.assign(new Error('Original kept. Lighter versions skipped: this mesh exceeds 200,000 triangles and a worker is unavailable.'), { lodSkipped: true }); };
  let out;
  try {
    // Reject an oversized fallback BEFORE copying or welding its vertices.
    if (triangles > LOD_FALLBACK_MAX_TRIANGLES && (!globalThis.Worker || !globalThis.window?.chfLodWorker)) skip();
    let result = await session.run(await meshCopy(source, ratio, signal, error));
    if (!result) {
      if (triangles > LOD_FALLBACK_MAX_TRIANGLES) skip();
      // The worker may have detached its inputs before failing. Recopy LOD0.
      result = await simplifyMesh(await meshCopy(source, ratio, signal, error), MeshoptSimplifier, () => frame(signal));
    }
    cancelled(signal);
    out = new THREE.BufferGeometry();
    for (const [name, attr] of Object.entries(source.attributes)) {
      const array = new attr.array.constructor(result.vertices.length * attr.itemSize);
      const copy = new THREE.BufferAttribute(array, attr.itemSize, attr.normalized);
      for (let start = 0; start < result.vertices.length; start += 8192) {
        for (let i = start; i < Math.min(start + 8192, result.vertices.length); ++i)
          for (let c = 0; c < attr.itemSize; ++c) copy.setComponent(i, c, attr.getComponent(result.vertices[i], c));
        await frame(signal);
      }
      out.setAttribute(name, copy);
    }
    if (result.normal) out.setAttribute('normal', new THREE.BufferAttribute(result.normal, 3));
    out.setIndex(new THREE.BufferAttribute(result.indices, 1)); out.computeBoundingBox(); out.computeBoundingSphere();
    measure?.(result.measuredError);
    return out;
  } catch (error) { out?.dispose(); throw error; }
  finally { if (ownSession) session.dispose(); }
}

export async function makeLod(source, level, signal) {
  return generateLevel(source, LOD_RATIOS[level - 1] * 100, signal, LOD_TEXTURE_SIZES[level - 1]);
}

function animated(mesh) {
  return mesh.isSkinnedMesh || mesh.isInstancedMesh || Object.keys(mesh.geometry.morphAttributes).length > 0;
}

function drawnGroups(mesh) {
  const { geometry, material } = mesh, count = geometry.index?.count ?? geometry.attributes.position?.count ?? 0;
  const groups = Array.isArray(material) ? geometry.groups : [{ start: 0, count, materialIndex: 0 }];
  const slots = [].concat(material), drawn = [];
  for (const group of groups) {
    const start = Math.max(group.start, geometry.drawRange.start);
    const end = Math.min(group.start + group.count, geometry.drawRange.start + geometry.drawRange.count, count);
    const length = Math.floor((end - start) / 3) * 3;
    if (slots[group.materialIndex] && length > 0) drawn.push({ start, length, material: slots[group.materialIndex] });
  }
  return drawn;
}

function modelMeshes(source) {
  const meshes = [], transforms = new Map(), materials = new Set();
  source.traverseVisible(node => {
    const matrix = new THREE.Matrix4();
    if (node !== source) {
      if (node.matrixAutoUpdate) matrix.compose(node.position, node.quaternion, node.scale);
      else matrix.copy(node.matrix);
      matrix.premultiply(transforms.get(node.parent));
    }
    transforms.set(node, matrix);
    if (!node.isMesh) return;
    if (animated(node)) throw new Error('Animated models keep their original version.');
    const groups = drawnGroups(node);
    for (const group of groups) materials.add(group.material);
    if (groups.length) meshes.push({ geometry: node.geometry, matrix, groups });
  });
  const unique = [...materials], keys = partKeys(unique.map(material => material.name));
  const byKey = new Map(), parts = [], byMaterial = new Map();
  for (const [i, material] of unique.entries()) {
    const key = material.userData.partKey || keys[i];
    if (!byKey.has(key)) {
      const part = { slot: parts.length, key, material };
      byKey.set(key, part); parts.push(part);
    }
    byMaterial.set(material, byKey.get(key).slot);
  }
  const triangles = meshes.reduce((sum, mesh) => sum + mesh.groups.reduce((n, group) => n + group.length / 3, 0), 0);
  return { meshes, parts, byMaterial, triangles };
}

async function modelCopy(input, percent, reduce, signal) {
  const parts = input.parts.map(({ slot }) => ({ slot, chunks: [] }));
  const vector = new THREE.Vector3();
  for (const { geometry, matrix, groups } of input.meshes) {
    const attributes = {}, normalMatrix = new THREE.Matrix3().getNormalMatrix(matrix);
    for (const name of ['position', 'normal', 'uv', 'uv1', 'uv2', 'uv3', 'color']) {
      const attr = geometry.attributes[name];
      if (!attr) continue;
      const { itemSize } = attr, array = new Float32Array(attr.count * itemSize);
      for (let start = 0; start < attr.count; start += 8192) {
        for (let i = start; i < Math.min(start + 8192, attr.count); ++i) {
          if (name === 'position' || name === 'normal') {
            vector.fromBufferAttribute(attr, i);
            if (name === 'position') vector.applyMatrix4(matrix);
            else vector.applyNormalMatrix(normalMatrix);
            vector.toArray(array, i * itemSize);
          } else {
            for (let k = 0; k < itemSize; ++k) array[i*itemSize+k] = attr.getComponent(i, k);
          }
        }
        await frame(signal);
      }
      attributes[name] = { array, itemSize };
    }
    const mirrored = matrix.determinant() < 0;
    const at = i => geometry.index ? geometry.index.getX(i) : i;
    for (const { start, length, material } of groups) {
      const indices = new Uint32Array(length);
      for (let offset = 0; offset < length; offset += 8190) {
        for (let i = offset; i < Math.min(offset + 8190, length); i += 3) {
          indices[i] = at(start + i);
          indices[i+1] = at(start + i + (mirrored ? 2 : 1));
          indices[i+2] = at(start + i + (mirrored ? 1 : 2));
        }
        await frame(signal);
      }
      parts[input.byMaterial.get(material)].chunks.push({ indices, attributes });
    }
  }
  return { parts, ratio: percent / 100, reduce };
}

async function mergeLevel(source, percent, reduce, session, signal) {
  const input = modelMeshes(source);
  const skip = () => {
    if (input.triangles > LOD_FALLBACK_MAX_TRIANGLES) throw Object.assign(
      new Error('Original kept. Lighter versions skipped: this model exceeds 200,000 triangles and a worker is unavailable.'),
      { lodSkipped: true });
  };
  const copy = () => modelCopy(input, percent, reduce, signal);
  const hasWorker = globalThis.Worker && globalThis.window?.chfLodWorker;
  let result = hasWorker ? await session.run(null, await copy()) : null;
  if (!result) {
    skip();
    result = await simplifyModel(await copy(), MeshoptSimplifier, () => frame(signal));
  }
  cancelled(signal);
  return { ...result, parts: input.parts };
}

const triangleCount = mesh => drawnGroups(mesh).reduce((sum, group) => sum + group.length / 3, 0);

// Full detail may also be simplified. It retains the original texture size.
export async function generateLevel(source, percent, signal, textureSize = Infinity, reduce = DEFAULT_LOD_REDUCE) {
  cancelled(signal);
  const session = workerSession(signal);
  const merged = reduce.method !== 'careful', isDefault = sameLodReduce(reduce);
  const root = merged ? new THREE.Group().copy(source, false) : source.clone(true);
  const materials = new Map(), textures = new Map(), meshes = [];
  root.traverse(o => { if (o.isMesh) meshes.push(o); });
  const textureCopy = async texture => {
    if (!textures.has(texture)) {
      await frame(signal);
      const copy = texture.clone(), image = texture.image, max = textureSize;
      if (image && Math.max(image.width, image.height) > max) {
        const canvas = document.createElement('canvas'), ratio = max / Math.max(image.width, image.height);
        canvas.width = Math.max(1, Math.round(image.width * ratio)); canvas.height = Math.max(1, Math.round(image.height * ratio));
        canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
        // Texture.clone shares its Source; assigning image would shrink LOD0 too.
        copy.source = new THREE.TextureSource(canvas);
      }
      copy.needsUpdate = true; textures.set(texture, copy);
    }
    return textures.get(texture);
  };
  const copy = async material => {
    if (!materials.has(material)) {
      const out = material.clone();
      materials.set(material, out);
      for (const [key, value] of Object.entries(out)) if (value?.isTexture) out[key] = await textureCopy(value);
    }
    return materials.get(material);
  };
  try {
    if (merged) {
      const result = await mergeLevel(source, percent, reduce, session, signal);
      for (const mesh of result.meshes) {
        const part = result.parts[mesh.slot], material = await copy(part.material);
        material.userData.partKey = part.key;
        material.vertexColors = !!mesh.attributes.color;
        if (mesh.doubled || reduce.doubled && material.side === THREE.DoubleSide) {
          material.side = THREE.DoubleSide;
          material.userData.lodDoubled = true;
        }
        const geometry = new THREE.BufferGeometry();
        for (const [name, attr] of Object.entries(mesh.attributes)) {
          geometry.setAttribute(name, new THREE.BufferAttribute(attr.array, attr.itemSize));
        }
        geometry.setIndex(new THREE.BufferAttribute(mesh.indices, 1));
        geometry.computeBoundingBox(); geometry.computeBoundingSphere();
        root.add(new THREE.Mesh(geometry, material));
      }
      root.userData.reduceResult = result.stats;
      cancelled(signal);
      return root;
    }
    let goal = 0, error = 0, modelSize = 0;
    if (!isDefault) {
      const size = new THREE.Box3().setFromObject(root).getSize(new THREE.Vector3());
      modelSize = Math.max(size.x, size.y, size.z);
      root.traverseVisible(mesh => { if (mesh.isMesh) goal += triangleCount(mesh); });
      goal = Math.floor(goal * percent / 100);
    }
    for (const mesh of meshes) {
      await idle(signal);
      if (mesh.isSkinnedMesh || mesh.isInstancedMesh || !isDefault && animated(mesh)) throw new Error('Animated models keep their original version.');
      if (percent === 100) mesh.geometry = mesh.geometry.clone();
      else if (isDefault) mesh.geometry = await simplifyGeometry(mesh.geometry, percent / 100, signal, session);
      else {
        const measure = measured => {
          const size = new THREE.Box3().setFromBufferAttribute(mesh.geometry.attributes.position).getSize(new THREE.Vector3());
          const m = mesh.matrixWorld.elements;
          const scale = Math.max(...[0, 1, 2].map(k => Math.abs(m[k]) + Math.abs(m[k+4]) + Math.abs(m[k+8])));
          if (modelSize) error = Math.max(error, measured * Math.max(size.x, size.y, size.z) * scale / modelSize * 100);
        };
        mesh.geometry = await simplifyGeometry(mesh.geometry, percent / 100, signal, session, reduce.drift / 100, measure);
      }
      const copies = [];
      for (const material of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) copies.push(await copy(material));
      mesh.material = Array.isArray(mesh.material) ? copies : copies[0];
    }
    if (!isDefault) {
      let triangles = 0;
      root.traverseVisible(mesh => { if (mesh.isMesh) triangles += triangleCount(mesh); });
      root.userData.reduceResult = { triangles, goal, error, reached: triangles <= goal };
    }
    cancelled(signal); return root;
  } catch (error) {
    // Unprocessed meshes still reference the original; release only our copies.
    root.traverse(o => { if (o.geometry && !meshes.some(m => m !== o && m.geometry === o.geometry) && !hasGeometry(source, o.geometry)) o.geometry.dispose(); });
    materials.forEach(m => m.dispose()); textures.forEach(t => t.dispose()); throw error;
  } finally { session.dispose(); }
}
function hasGeometry(root, geometry) { let found = false; root.traverse(o => { if (o.geometry === geometry) found = true; }); return found; }

export function tierModel(levels, tier) {
  if (tier === 'low') return levels[2] || levels[0];
  if (!levels[1] && (tier === 'medium' || !levels[2])) return levels[0];
  const radius = Math.max(.01, new THREE.Box3().setFromObject(levels[0]).getBoundingSphere(new THREE.Sphere()).radius);
  const lod = new THREE.LOD(); lod.addLevel(levels[0], 0);
  if (levels[1]) lod.addLevel(levels[1], radius * LOD_NEAR_RADII, LOD_HYSTERESIS);
  if (tier !== 'medium' && levels[2]) lod.addLevel(levels[2], radius * LOD_FAR_RADII, LOD_HYSTERESIS);
  // Flattening these meshes would render every level simultaneously.
  lod.traverse(o => { o.userData.modelLod = true; });
  return lod;
}
