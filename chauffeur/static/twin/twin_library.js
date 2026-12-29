import * as THREE from 'three';
import { modelLoader, colladaTexturesReady, dropEdgeLines } from './import_loaders.js';
import { normaliseModel, modelBudget, mergeByMaterial, singlePassMaterial, heavyStandIn, reapplyObjectMaterials, expandKeepMaterials, sourceMaterialOf } from './objects.js';
import { HDRLoader } from 'three/addons/loaders/HDRLoader.js';
import { tierModel } from './model_lods.js';
import { BUILTIN_LOOKS, builtinMaterial } from './surface_kinds.js';
import { hasModelMaterial, modelMaterialSlot, resolveMaterialSlot, slotLibraryAsset } from './material_slot.js';
import { stampParts } from './model_levels.js';
import { opaqueGltfMaterials, opaqueSourcePartKeys, rememberOpaqueSourcePartKeys, forgetAlphaSources, makeOpaque } from './alpha_source.js';
import { DEFAULT_LOD_PERCENT, DEFAULT_LOD_REDUCE, lodReduce, needsFullLevel, sameLodReduce, resolvePart, fixScale, fixTurnRadians, boxUvFeet, modelUv } from './model_parts.js';
import { builtInCleaner, cleanerKind, cleanerRecord } from './live/cleaner_models.js';
import { builtInModel, mowerKind, mowerRecord } from './live/mower_models.js';
import { requestDeadline } from './request_deadline.js';

export const base = () => window.chfBase ?? '../';
export function libUrl(assetId, name, revision = 0) {
  const url = base() + (assetId.startsWith('import-') ? 'api/house/twin/imports/' : 'api/house/twin/library/') + encodeURIComponent(assetId) + '/' + name.split('/').map(encodeURIComponent).join('/') + (revision ? `?v=${revision}` : '');
  return window.chfAuthUrl ? window.chfAuthUrl(url) : url;
}

const isModelLevel = (name, asset) => /^lod[012]\.glb$/.test(name) && name !== asset.model;

function modelLoadContext(assetId, asset, name, revision = 0) {
  // Authenticate buffers and textures as well as the top-level model. Resolving
  // each resource against a query-free directory avoids token loss on relatives.
  const isImport = assetId.startsWith('import-');
  const directory = new URL(base() + (isImport ? 'api/house/twin/imports/' : 'api/house/twin/library/') + encodeURIComponent(assetId) + '/', window.location.href);
  const manager = new THREE.LoadingManager();
  manager.setURLModifier(raw => {
    if (/^(data:|blob:)/.test(raw)) return raw;
    // The model URL itself is page-relative (libUrl); resources arrive already absolute
    // through setResourcePath. Resolving against the page keeps both right.
    const u = new URL(raw, window.location.href);
    if (u.origin === directory.origin && u.pathname.startsWith(directory.pathname)) {
      const path = decodeURIComponent(u.pathname.slice(directory.pathname.length));
      if (isImport && !Object.hasOwn(asset.files || {}, path)) throw new Error('Imported models must use their included resources.');
      // Match main's resource URL: strip old auth, then authenticate once. Only
      // the selected level file gets its positive content revision back.
      u.search = '';
      if (path === name && revision) u.searchParams.set('v', revision);
      return window.chfAuthUrl ? window.chfAuthUrl(u.href) : u.href;
    }
    if (isImport) throw new Error('Imported models must use their included resources.');
    return raw;
  });
  return { directory, manager };
}

function sourceOpaqueKeys(asset) {
  const { directory, manager } = modelLoadContext(asset.id, asset, asset.model);
  const path = new URL(asset.model.slice(0, asset.model.lastIndexOf('/') + 1), directory).href;
  return opaqueSourcePartKeys(libUrl(asset.id, asset.model), path, manager);
}

function makeOpaqueParts(root, keys) {
  root.traverse(o => {
    if (!o.isMesh) return;
    for (const m of [].concat(o.material)) if (!(m.transmission > 0) && !m.alphaMap
        && keys.has(m.userData.partKey) && (m.alphaTest > 0 || m.transparent)) makeOpaque(m);
  });
}

// A bake snapshot must settle source alpha before hashing, even on pages that
// never load this model. alphaCorrected is local only: preserve the old stamp's
// baseline so an existing non-opaque model re-keys exactly once.
const correctedRecords = new WeakMap();
export async function occluderModelRecord(record) {
  if (!record.id.startsWith('import-') || !/\.(gltf|glb)$/i.test(record.model || '')
      || !record.parts?.some(p => p.opaque === false)) return record;
  const keys = await sourceOpaqueKeys(record);
  if (!keys.size) return record;
  const cached = correctedRecords.get(record);
  if (cached?.keys === keys) return cached.record;
  const corrected = { ...record, parts: record.parts.map(part => part.opaque === false && keys.has(part.key)
    ? { ...part, opaque: true, alphaCorrected: true } : part) };
  correctedRecords.set(record, { keys, record: corrected });
  return corrected;
}

export function materialUrl(path) {
  const parts = path.split('/');
  if (parts[0] !== 'materials' || parts.length < 3 || parts.some(part => {
    const decoded = decodeURIComponent(part);
    return !part || decoded === '.' || decoded === '..' || /[\\/]/.test(decoded);
  })) throw new Error('Choose a valid household material map path.');
  const url = base() + 'api/house/twin/' + parts.map(encodeURIComponent).join('/');
  return window.chfAuthUrl ? window.chfAuthUrl(url) : url;
}

// The page carries the vetted manifest, not a second list of filename guesses.
export function manifest(kit) { return kit?.manifest || window.twinManifest || {}; }

// Optional finishes and furnishings must not hold scene readiness forever when
// a connection stays open without delivering its image, buffer or HDR.
const ASSET_TIMEOUT_MS = 15000;
const modelCache = new Map(), skyCache = new Map(), textureCache = new Map();
// These hold live THREE objects outside userData (Object3D.clone JSON-serialises
// userData). A shallow scene clone still finds its authored state by geometry.
const partOriginals = new WeakMap(), sharedPartMaterials = new WeakSet(), partMaterialCaches = new WeakMap();
// Scene slots are shared too, but retain the scene's normal disposal lifetime.
const standalonePartMaterials = new WeakSet();
const doubleSidedPartMaterials = new WeakMap();
// Cached models share their Skeleton across cloned instances; only disposing the
// cached root itself (e.g. forgetImport) may release its bone texture.
const cachedSkeletons = new WeakMap();
const partUvGeometries = new WeakSet();
const partUvModes = new WeakMap();
const partUvVariants = new WeakMap();
const partWarnings = new Set();
function attributeValues(attr) {
  if (!attr.isInterleavedBufferAttribute && !attr.normalized) return attr.array;
  const values = new Float32Array(attr.count * attr.itemSize);
  for (let i = 0; i < attr.count; i++) for (let c = 0; c < attr.itemSize; c++) values[i * attr.itemSize + c] = attr.getComponent(i, c);
  return values;
}
function loadTexture(url) {
  if (!textureCache.has(url)) {
    const request = new Promise((done, reject) => new THREE.TextureLoader().load(url, done, undefined, reject))
      .catch(() => { if (textureCache.get(url) === request) textureCache.delete(url); return null; });
    textureCache.set(url, request);
  }
  return textureCache.get(url);
}
// The callers told how a request ends, for tests: a request that never ends keeps whatever they hold.
export const modelWaiters = (asset = '') => [...modelCache].reduce((n, [key, entry]) => n + (key.includes(asset) ? entry.waiting.size : 0), 0);
// The request belongs to the cache and outlives its callers, so it is made here, out of sight of what the first one holds.
function assetRequest(cache, key, load, keepDeadline = false, waitForLoad = false) {
  const entry = { waiting: new Set() }; cache.set(key, entry);
  // Issue the request before starting its readiness budget. Completion stays
  // alive after that budget, for this scene and subsequent builds.
  try { entry.complete = Promise.resolve(load()); }
  catch (error) { entry.complete = Promise.reject(error); }
  entry.complete = entry.complete.catch(error => {
    entry.error = error;
    entry.status = error?.response?.status ?? error?.status;
    return null;
  }).then(value => {
    entry.done = true; entry.value = value;
    if (!value && cache.get(key) === entry) cache.delete(key);
    return value;
  });
  entry.complete.then(value => { for (const tell of entry.waiting) tell(value); entry.waiting.clear(); });
  if (waitForLoad) return entry;
  entry.deadline = new Promise(resolve => {
    const timer = setTimeout(() => resolve(null), ASSET_TIMEOUT_MS);
    entry.complete.then(value => {
      if (!value && keepDeadline) return;
      clearTimeout(timer); resolve(value);
    });
  });
  entry.ready = Promise.race([entry.complete, entry.deadline]);
  return entry;
}
// A caller whose `signal` aborts is let go with all it holds.
function optionalAsset(cache, key, load, copy, onLate, onFailure, signal, bakeSignal) {
  if (bakeSignal?.aborted) return Promise.resolve(null);
  const entry = cache.get(key) || assetRequest(cache, key, load, false, !!bakeSignal);
  if (bakeSignal) {
    // A visual placeholder is enough for the first viewer picture. The PC
    // runner must wait for the actual model (or a failed load) before baking.
    return new Promise(resolve => {
      const abort = () => { bakeSignal.removeEventListener('abort', abort); resolve(null); };
      bakeSignal.addEventListener('abort', abort, {once:true});
      entry.complete.then(value => {
        bakeSignal.removeEventListener('abort', abort);
        resolve(value);
      });
    }).then(value => {
      if (bakeSignal.aborted) return null;
      if (value) return copy(value);
      onFailure?.();
      return null;
    });
  }
  // A deadline only releases readiness. Notify every owner only when the
  // underlying request actually fails, including failures after that deadline.
  let overdue = false;
  const tell = async value => { if (!value) onFailure?.(); else if (overdue && onLate) onLate(await copy(value)); };
  if (!entry.done && !signal?.aborted) {
    entry.waiting.add(tell);
    signal?.addEventListener('abort', () => entry.waiting.delete(tell), { once: true });
  }
  return (entry.done ? Promise.resolve(entry.value) : entry.ready).then(value => {
    if (value) return copy(value);
    overdue = true;
    // It came between the deadline and this turn, and the others have been told.
    if (entry.value && !entry.waiting.has(tell) && !signal?.aborted) tell(entry.value);
    return null;
  });
}

function copyModel(source) {
  const model = source.clone(true), geometries = new Map(), materials = new Map(), textures = new Map();
  model.traverse(o => {
    const originalState = o.geometry && partOriginals.get(o.geometry);
    if (o.geometry) {
      if (!geometries.has(o.geometry)) geometries.set(o.geometry, o.geometry.clone());
      const original = partOriginals.get(o.geometry), changedUv = partUvGeometries.has(o.geometry), uvMode = partUvModes.get(o.geometry);
      o.geometry = geometries.get(o.geometry);
      if (original) partOriginals.set(o.geometry, original);
      if (changedUv) partUvGeometries.add(o.geometry);
      if (uvMode) partUvModes.set(o.geometry, uvMode);
    }
    const copy = material => {
      if (sharedPartMaterials.has(material)) return material;
      if (!materials.has(material)) {
        const out = material.clone();
        for (const [key, texture] of Object.entries(out)) if (texture?.isTexture) {
          if (!textures.has(texture)) textures.set(texture, texture.clone());
          out[key] = textures.get(texture);
        }
        materials.set(material, out);
      }
      return materials.get(material);
    };
    if (o.material) o.material = Array.isArray(o.material) ? o.material.map(copy) : copy(o.material);
    if (originalState) {
      const original = partUvGeometries.has(o.geometry) ? originalState.geometry : o.geometry;
      partOriginals.set(o.geometry, { ...originalState, geometry:original,
        uv:original === o.geometry ? o.geometry.attributes.uv : originalState.uv,
        material:copy(originalState.material) });
    }
  });
  return model;
}

// One seamless tile of crossing 45-degree strips, 1.5 in wide / 4 in centres
// measured perpendicular to each strip. No DOM, network or external image.
function latticeTexture() {
  const size = 128, data = new Uint8Array(size * size * 4);
  const distance = v => Math.abs(v - Math.round(v));
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const u = (x + .5) / size, v = (y + .5) / size;
    const strip = Math.min(distance(u + v), distance(u - v)) < 1.5 / 4 / 2;
    const i = (y * size + x) * 4;
    data[i] = data[i + 1] = data[i + 2] = strip ? 255 : 0; data[i + 3] = 255;
  }
  const texture = new THREE.DataTexture(data, size, size);
  texture.name = 'generated lattice: 1.5in strips / 4in centres';
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.setScalar(1 / (Math.SQRT2 * 4 / 12)); // UVs in feet
  texture.magFilter = THREE.LinearFilter; texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.generateMipmaps = true; texture.needsUpdate = true;
  return texture;
}

function applyGraniteShader(material) {
  // Keep a neutral stone response under orange firelight/reflections. Retain
  // the chosen tint and luminance/speckle, rather than baking in a warm cast.
  material.onBeforeCompile = shader => {
    shader.uniforms.graniteTint = { value: material.color };
    shader.fragmentShader = 'uniform vec3 graniteTint;\n' + shader.fragmentShader;
    shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
        vec3 graniteLuma = vec3(.2126,.7152,.0722);
        vec3 neutralStone = vec3(dot(outgoingLight,graniteLuma)) * graniteTint / max(dot(graniteTint,graniteLuma),.001);
        outgoingLight = mix(outgoingLight,neutralStone,.95);
        #include <opaque_fragment>`);
  };
  material.customProgramCacheKey = () => 'granite-neutral-light-1';
}

export function alphaModeOf(entry, ref) {
  return ref?.pattern === 'lattice' ? 'cutout' : entry?.params?.alpha_mode || 'opaque';
}

// Include the receiving role: the bake classifies surfaces by material.name.
export function materialKey(value, role, tier, manifest) {
  const id = value.id || value.asset || role;
  const flags = [role === 'granite' && 'granite', value.pattern === 'lattice' && 'lattice', role === 'roof' && 'roof'].filter(Boolean);
  const key = ['m', id, manifest[id]?.revision ?? 0, tier, role, value.color || null, flags];
  // The lattice flag already belongs to legacy keys. Only a record's new mode
  // extends the key; opaque records and the existing kit keep their old bytes.
  const mode = manifest[id]?.params?.alpha_mode || 'opaque';
  if (value.pattern !== 'lattice' && mode !== 'opaque') key.push(mode);
  return JSON.stringify(key);
}

// params.random_offset: each surface's base `uv` moves by a stable point picked by a
// hash of its piece id, so repeats on neighbouring walls, floors and roofs stop lining
// up. It lives in the geometry, never in the shared material, so batching keeps one
// instance; the lightmap channels are never touched. The range is a fixed 64 ft, not
// the tile, so a tile_ft edit never moves uv (the phase inside any tile stays random).
export const UV_OFFSET_RANGE_FT = 64;
const unitHash = (h, salt) => {
  h = Math.imul(h ^ salt, 0x85ebca6b); h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35); h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
};
export function uvOffsetFor(seedId) {
  let h = 0x811c9dc5;
  for (const ch of String(seedId)) h = Math.imul(h ^ ch.codePointAt(0), 0x01000193);
  return [unitHash(h, 0x9e3779b9) * UV_OFFSET_RANGE_FT, unitHash(h, 0x632be5ab) * UV_OFFSET_RANGE_FT];
}
// Offsets a freshly generated surface in place, once. No seed (a builder without a
// stable piece id) or a material without random_offset leaves it exactly as made.
// Vertical faces (|normal.y| < .5: walls, pool and retaining walls, curb sides) move
// along u only, so brick and siding courses stay registered across corners and
// splits; floors, patios, caps and roofs move on both axes.
export function offsetSurfaceUvs(geometry, material, seedId, offset = null, centre = null) {
  const uv = geometry?.attributes?.uv, normal = geometry?.attributes?.normal;
  if (!uv || Array.isArray(material) || geometry.userData.uvOffsetSeed !== undefined) return geometry;
  if (offset) {
    // Base UVs are feet; texture transforms turn them into repeats. Work in
    // repeat space so a quarter turn also works for a non-square tile. Explicit
    // zero is intentional: it suppresses random_offset without changing a key.
    const tile = material?.userData?.tileFt || [4, 4];
    const sx = Math.max(1e-9, tile[0]), sy = Math.max(1e-9, tile[1]);
    if (!centre) {
      let u0 = Infinity, v0 = Infinity, u1 = -Infinity, v1 = -Infinity;
      for (let i = 0; i < uv.count; i++) {
        u0 = Math.min(u0, uv.getX(i)); u1 = Math.max(u1, uv.getX(i));
        v0 = Math.min(v0, uv.getY(i)); v1 = Math.max(v1, uv.getY(i));
      }
      centre = uv.count ? [(u0 + u1) / 2, (v0 + v1) / 2] : [0, 0];
    }
    const turns = ((offset.rot || 0) / 90) % 4;
    const cos = [1, 0, -1, 0][turns], sin = [0, 1, 0, -1][turns];
    for (let i = 0; i < uv.count; i++) {
      const u = (uv.getX(i) - centre[0]) / sx, v = (uv.getY(i) - centre[1]) / sy;
      uv.setXY(i, centre[0] + (u * cos - v * sin + offset.u) * sx,
        centre[1] + (u * sin + v * cos + offset.v) * sy);
    }
    uv.needsUpdate = true; geometry.userData.uvOffsetSeed = seedId ?? 'explicit';
    return geometry;
  }
  if (!seedId || !material?.userData?.randomOffset) return geometry;
  const [du, dv] = uvOffsetFor(seedId);
  for (let i = 0; i < uv.count; i++) {
    const vertical = normal && Math.abs(normal.getY(i)) < .5;
    uv.setXY(i, uv.getX(i) + du, uv.getY(i) + (vertical ? 0 : dv));
  }
  uv.needsUpdate = true; geometry.userData.uvOffsetSeed = seedId;
  return geometry;
}

// A face can be generated as several pieces around openings or terrain cuts.
// Rotate all of them around the face's one UV centre, before static batching.
export function offsetSurfaceUvParts(parts, settledBounds = []) {
  const groups = new Map();
  for (const part of parts) {
    const key = part.key;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(part);
  }
  for (const rows of groups.values()) {
    let u0 = Infinity, v0 = Infinity, u1 = -Infinity, v1 = -Infinity;
    // Retain the unrotated bounds for subset rebuilds. Unchanged runs still
    // contribute to the level-wide centre without regenerating their buffers.
    for (const { geometry, key } of rows) {
      const uv = geometry.attributes.uv;
      let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity;
      for (let i = 0; i < (uv?.count || 0); i++) {
        a = Math.min(a, uv.getX(i)); c = Math.max(c, uv.getX(i));
        b = Math.min(b, uv.getY(i)); d = Math.max(d, uv.getY(i));
      }
      geometry.userData.surfaceUvBounds = [a,b,c,d];
      geometry.userData.surfaceUvKey = key;
      u0 = Math.min(u0, a); u1 = Math.max(u1, c);
      v0 = Math.min(v0, b); v1 = Math.max(v1, d);
    }
    for (const {key, bounds} of settledBounds) if (key === rows[0].key) {
      u0 = Math.min(u0, bounds[0]); v0 = Math.min(v0, bounds[1]);
      u1 = Math.max(u1, bounds[2]); v1 = Math.max(v1, bounds[3]);
    }
    const centre = Number.isFinite(u0) ? [(u0+u1)/2, (v0+v1)/2] : [0, 0];
    for (const {geometry, material, seed, offset} of rows) offsetSurfaceUvs(geometry, material, seed, offset, centre);
  }
}

// Immutable master URLs are decoded once; each tier image is resized once.
// Material-owned clones share pixels, never repeat/rotation or GPU lifecycle.
const householdTextureCache = new Map();
const householdUrls = new Map(), textureOwners = new Map(), retiredTextures = new Map();
function releaseRetired(url) {
  if (textureOwners.get(url)?.size) return;
  textureOwners.delete(url);
  const retired = retiredTextures.get(url);
  retiredTextures.delete(url);
  for (const request of retired || []) Promise.resolve(request).then(texture => texture?.dispose());
}

// Retire obsolete immutable URLs immediately from both lookup caches. Existing
// material owners (including requests still in flight) retain their pixels until
// disposal; a later undo may load the URL afresh without reviving an old entry.
export function refreshMaterials(ids, known = null) {
  for (const id of ids) {
    const keep = new Set(Object.values(known?.[id]?.maps || {}).map(materialUrl));
    for (const url of householdUrls.get(id) || []) {
      if (keep.has(url)) continue;
      const retired = retiredTextures.get(url) || [];
      if (textureCache.has(url)) { retired.push(textureCache.get(url)); textureCache.delete(url); }
      for (const [key, entry] of householdTextureCache) if (JSON.parse(key)[0] === url) {
        retired.push(entry.complete); householdTextureCache.delete(key);
      }
      retiredTextures.set(url, retired); householdUrls.get(id).delete(url);
      releaseRetired(url);
    }
  }
}

export function currentMaterial(material, known) {
  const id = material.userData.materialId || material.userData.sourceMaterialId;
  const revision = material.userData.materialId ? material.userData.materialRevision : material.userData.sourceMaterialRevision;
  return !id || revision === known[id]?.revision;
}

// Fragment alpha includes opacity: retain the source cutout threshold while fading.
export function scaleStyledFadeAlpha(source, target) {
  target.alphaTest = source.alphaTest * target.opacity;
}

// Copy only the surface values. Viewing opacity/clipping and bake shader hooks
// belong to the receiving clone and must survive a material revision.
export function copyMaterialParams(source, target) {
  for (const key of ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'alphaMap',
    'roughness', 'metalness', 'aoMapIntensity', 'alphaTest', 'side']) target[key] = source[key];
  target.color.copy(source.color);
  if (source.normalScale && target.normalScale) target.normalScale.copy(source.normalScale);
  if (target.userData.viewingOpaque !== undefined) {
    target.userData.viewingOpacity = source.opacity;
    target.userData.viewingDepthWrite = source.depthWrite;
  } else if (!target.userData.styledFade) {
    for (const key of ['transparent', 'opacity', 'depthWrite']) target[key] = source[key];
  }
  if (target.userData.styledFade) scaleStyledFadeAlpha(source, target);
  for (const key of ['materialId', 'materialRevision', 'materialKey', 'materialRef', 'materialRole', 'randomOffset', 'alphaMode', 'bakeMaterialId'])
    target.userData[key] = source.userData[key];
  for (const key of ['sourceMaterialId', 'sourceMaterialRevision', 'sourceMaterialKey'])
    if (source.userData[key] !== undefined) target.userData[key] = source.userData[key];
  target.needsUpdate = true;
}

function householdTexture(path, tier, onLate, onFailure) {
  const url = materialUrl(path), key = JSON.stringify([url, tier]);
  return optionalAsset(householdTextureCache, key, async () => {
    const source = await loadTexture(url);
    if (!source) return null;
    let image = source.image;
    const width = image.width, height = image.height;
    const cap = tier === 'low' ? 512 : tier === 'medium' ? 1024 : 2048;
    if (Math.max(width, height) > cap) {
      const canvas = document.createElement('canvas'), ratio = cap / Math.max(width, height);
      canvas.width = Math.max(1, Math.round(width * ratio)); canvas.height = Math.max(1, Math.round(height * ratio));
      canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
      image = canvas;
    }
    // Texture.clone shares Source; assigning clone.image would resize the master.
    const texture = new THREE.Texture(image); texture.name = url; texture.needsUpdate = true;
    return texture;
  }, texture => texture.clone(), onLate, onFailure);
}

// Also used by the Library preview. Returns immediately; ready is bounded by
// the same optional-asset budget as built-ins and late maps still attach.
export function applyMaterialParams(material, entry, ref, role, tier, lookNormals, richMaps = material.userData.bakedRichMaps === true) {
  if (richMaps) material.userData.bakedRichMaps = true;
  // A preview may apply another revision to the same material while maps load.
  material.userData.releaseMaterialParams?.();
  material.userData.assetFailed = false;
  const params = entry.params || {}, maps = entry.maps || {};
  material.name = role;
  const id = ref.id || ref.asset || role;
  material.userData.materialKey = materialKey(ref, role, tier, { [id]: entry });
  material.userData.materialId = id;
  material.userData.materialRevision = entry.revision;
  material.userData.materialRef = { ...ref };
  material.userData.materialRole = role;
  material.color.set(ref.color || params.tint || '#ffffff');
  // Auto is flat until this tier actually attaches the corresponding map.
  material.roughness = params.roughness ?? .85;
  material.metalness = params.metalness ?? 0;
  material.aoMapIntensity = params.ao_intensity ?? 1;
  const scale = params.normal_scale ?? 1;
  material.normalScale.set(scale, params.normal_convention === 'dx' ? -scale : scale);
  const tile = params.tile_ft || [4, 4];
  // Pavers lay exactly one tile on each stone (paver_geometry.js).
  material.userData.tileFt = tile;
  // Read by the generator and yard when they make geometry (offsetSurfaceUvs).
  material.userData.randomOffset = params.random_offset === true;
  const properties = ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap'];
  for (const property of properties) material[property] = null;
  if (role === 'granite') applyGraniteShader(material);
  let disposed = false;
  const textures = new Set();
  const urls = new Set();
  material.alphaMap = null; material.alphaTest = 0; material.side = material.userData.surfaceDoubleSide ? THREE.DoubleSide : THREE.FrontSide;
  material.transparent = false; material.opacity = 1; material.depthWrite = true;
  const mode = alphaModeOf(entry, ref);
  material.userData.alphaMode = mode;
  if (mode === 'cutout') {
    material.alphaTest = Math.max(params.alpha_cutoff ?? .5, .01); material.side = THREE.DoubleSide;
  } else if (mode === 'blend') {
    material.transparent = true; material.opacity = params.opacity ?? 1; material.depthWrite = false;
  }
  if (ref.pattern === 'lattice') {
    material.alphaMap = latticeTexture(); material.alphaTest = .5; material.side = THREE.DoubleSide;
    textures.add(material.alphaMap);
  }
  const release = () => {
    disposed = true;
    textures.forEach(texture => texture.dispose()); textures.clear();
    for (const url of urls) { textureOwners.get(url)?.delete(material); releaseRetired(url); }
    material.removeEventListener('dispose', release);
  };
  material.userData.releaseMaterialParams = release;
  material.addEventListener('dispose', release);
  const attach = properties => texture => {
    if (disposed) { texture.dispose(); return; }
    textures.add(texture);
    texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
    texture.repeat.set(1 / tile[0], 1 / tile[1]);
    texture.rotation = (params.rotation_deg ?? 0) * Math.PI / 180;
    texture.anisotropy = tier === 'low' ? 1 : 4;
    texture.colorSpace = properties.includes('map') ? THREE.SRGBColorSpace : THREE.NoColorSpace;
    for (const property of properties) material[property] = texture;
    if (properties.includes('roughnessMap')) material.roughness = params.roughness ?? 1;
    if (properties.includes('metalnessMap')) material.metalness = params.metalness ?? 1;
    material.needsUpdate = true;
    material.dispatchEvent({ type: 'materialparamschange' });
  };
  const slots = [['base_color', ['map']]];
  if (mode !== 'opaque' && ref.pattern !== 'lattice') slots.push(['opacity', ['alphaMap']]);
  if (tier !== 'low') {
    if (lookNormals !== false) slots.push(['normal', ['normalMap']]);
    if (maps.orm) slots.push(['orm', lookNormals === undefined ? ['roughnessMap', 'metalnessMap', 'aoMap'] : ['roughnessMap', 'metalnessMap']]);
    else {
      slots.push(['roughness', ['roughnessMap']], ['metalness', ['metalnessMap']]);
      if (lookNormals === undefined) slots.push(['ao', ['aoMap']]);
    }
  } else if (richMaps) {
    if (lookNormals !== false) slots.push(['normal', ['normalMap']]);
    slots.push([maps.orm ? 'orm' : 'roughness', ['roughnessMap']]);
  }
  // Ingested base-colour JPEGs have their alpha stored in the separate opacity
  // texture. Retain older alpha-bearing base maps as well as explicit opacity.
  const used = ([slot]) => maps[slot] && (!material.userData.bakeOnly || slot === 'opacity'
    || slot === 'base_color' && mode !== 'opaque' && !/\.jpe?g$/i.test(maps[slot]));
  if (lookNormals !== undefined) material.userData.lookMaps = slots.filter(used).flatMap(([,properties]) => properties);
  material.userData.ready = Promise.all(slots.filter(used).map(([slot, properties]) => {
    const url = materialUrl(maps[slot]); urls.add(url);
    if (!householdUrls.has(id)) householdUrls.set(id, new Set());
    householdUrls.get(id).add(url);
    if (!textureOwners.has(url)) textureOwners.set(url, new Set());
    textureOwners.get(url).add(material);
    const apply = attach(properties);
    return householdTexture(maps[slot], tier, apply, () => {
      if (!disposed) material.userData.assetFailed = true;
    }).then(texture => { if (texture) apply(texture); });
  }));
  material.needsUpdate = true;
  material.dispatchEvent({ type: 'materialparamschange' });
  return material;
}

const lookKitRefs = new WeakMap();

export function kitMaterial(role, kit, tier, lookNormals, bakedHouse = false) {
  const richMaps = bakedHouse && ['floor', 'counter', 'granite'].includes(role);
  const ref = kit.materials?.[role] || {};
  const id = ref.id || ref.asset;
  const asset = manifest(kit)[id];
  if (asset?.household) {
    const material = new THREE.MeshStandardMaterial({ side: THREE.FrontSide });
    if (kit.bakeOnly) material.userData.bakeOnly = true;
    return applyMaterialParams(material, asset, ref, role, tier, lookNormals, richMaps);
  }
  const material = new THREE.MeshStandardMaterial({
    name: role, color: ref.color || '#c3c6c2', roughness: ref.roughness ?? (role === 'stainless' ? 0.3 : role === 'roof' ? 0.45 : 0.85),
    metalness: ref.metalness ?? (role === 'stainless' ? 0.8 : role === 'roof' ? 0.45 : 0),
    side: THREE.FrontSide,
  });
  lookKitRefs.set(material, {role, ref:{ ...ref }});
  material.userData.alphaMode = alphaModeOf(asset, ref);
  material.userData.bakeMaterialId = id || role;
  // Authored tiles retain their real dimensions; legacy kit maps keep 4 ft
  // (8 for lawn). The generator and neighbourhood bake both use feet UVs.
  material.userData.tileFt = asset?.params?.tile_ft || (role === 'lawn' ? [8, 8] : [4, 4]);
  material.userData.tintable = asset?.tintable !== false;
  if (asset?.source === 'authored') {
    material.roughness = 1; material.metalness = 0;
  }
  if (ref.pattern === 'lattice') {
    material.alphaMap = latticeTexture(); material.alphaTest = .5; material.side = THREE.DoubleSide;
    // r187 WebGLShadowMap caches depth/distance variants by this material's
    // UUID and copies alphaMap/alphaTest/DoubleSide, including after batching.
    // atlasMesh excludes cutouts as both bake receivers and bake occluders.
    return material;
  }
  if (role === 'granite') applyGraniteShader(material);
  if (asset?.kind !== 'material') return material;
  const pending = [];
  // A failed set is entirely plain kit colour, even if another map succeeds.
  let failed = false, disposed = false;
  const textures = new Set();
  const completions = new Set();
  const settle = () => { completions.forEach(resolve => resolve()); completions.clear(); };
  const clear = () => {
    failed = true;
    for (const key of ['map', 'normalMap', 'roughnessMap']) material[key] = null;
    material.color.set(ref.color || '#c3c6c2');
    textures.forEach(t => t.dispose());
    textures.clear();
    material.needsUpdate = true;
    settle();
    if (!disposed) material.dispatchEvent({ type: 'texturesattached' });
  };
  for (const [property, pattern] of [['map', /_diff_/], ['normalMap', /_nor_gl_/], ['roughnessMap', /_rough_/]]) {
    if (tier === 'low' && !richMaps && property !== 'map' || lookNormals === false && property === 'normalMap') continue;
    const name = Object.keys(asset.files || {}).find(n => pattern.test(n));
    if (!name) continue;
    if (lookNormals !== undefined) (material.userData.lookMaps ||= []).push(property);
    pending.push(new Promise(resolve => {
      completions.add(resolve);
      const url = libUrl(id, name, asset.recipe_revision);
      loadTexture(url).then(source => {
        if (!source) {
          if (tier === 'low' && richMaps && property !== 'map') {
            completions.delete(resolve);
            resolve();
            return;
          }
          if (!disposed) material.userData.assetFailed = true;
          clear();
        }
        else if (!failed) {
          const texture = source.clone(); textures.add(texture);
          texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
          const tile = material.userData.tileFt; // generator UVs are in feet
          texture.repeat.set(1 / tile[0], 1 / tile[1]);
          texture.anisotropy = tier === 'low' ? 1 : 4;
          if (property === 'map') texture.colorSpace = THREE.SRGBColorSpace;
          material[property] = texture;
          if (property === 'map') material.color.set(role === 'granite' ? ref.color || '#3b3d40' : ref.tint || asset.source === 'authored' ? ref.color || '#ffffff' : '#ffffff');
          material.needsUpdate = true;
          if (!disposed) material.dispatchEvent({ type: 'texturesattached' });
        }
        completions.delete(resolve);
        resolve();
      });
    }));
  }
  const timer = pending.length ? setTimeout(settle, ASSET_TIMEOUT_MS) : null;
  material.userData.ready = Promise.all(pending).then(() => clearTimeout(timer));
  material.addEventListener('dispose', () => { disposed = true; clear(); });
  return material;
}

// Geometry details must use the same asset as the rendered slot. Built-in looks
// and household materials do not use the library's geometric siding recipes.
export function materialSlotAsset(value, defaultRole, kit) {
  return slotLibraryAsset(value, defaultRole, kit.materials || {}, manifest(kit));
}

// Feature slots share the scene's role cache, including across rebuilds and yard.
// Household instances retain their receiving role; built-in aliases keep their
// original path and appearance, including the kit's special shader behaviour.
export function materialSlot(value, defaultRole, kit, tier, cache, roleMaterial) {
  if (!value) return roleMaterial(defaultRole);
  if (!value.id) value = { id: defaultRole, ...value };
  if (Object.hasOwn(BUILTIN_LOOKS, value.id)) {
    const key = JSON.stringify(['builtin-look', value.id, defaultRole, value.color || null]);
    if (!cache.has(key)) {
      const material = builtinMaterial(value.id, defaultRole);
      if (value.color) material.color.set(value.color);
      cache.set(key, material);
    }
    return cache.get(key);
  }
  const refs = kit.materials || {}, known = manifest(kit);
  const { role, ref, named, household, reuseRole } = resolveMaterialSlot(value, defaultRole, refs, known);
  if (household) {
    const roleRef = refs[defaultRole];
    if (!value.color && (roleRef?.id || roleRef?.asset) === ref.id) {
      const role = roleMaterial(defaultRole);
      if (role?.name === defaultRole && role.userData.materialKey === materialKey(roleRef, defaultRole, tier, known)) return role;
    }
    const key = materialKey(ref, defaultRole, tier, known);
    if (!cache.has(key)) cache.set(key, kitMaterial(defaultRole,
      { ...kit, materials: { ...refs, [defaultRole]: ref } }, tier));
    return cache.get(key);
  }
  const key = JSON.stringify(['material-slot', value.id, value.color || null, named || null]);
  if (!cache.has(key)) {
    const material = reuseRole ? roleMaterial(role)
      : kitMaterial(role, { ...kit, materials: { ...refs, [role]:ref } }, tier);
    cache.set(key, material);
  }
  return cache.get(key);
}

const imported = new Map();
const modelRecords = new Map(), modelReads = new Map(), failedModelReads = new Map(), modelSizes = new Map();
const recoveringRecords = new Map();
const recordRefreshes = new Map();
function clearRecordOwners(refresh) {
  for (const owner of refresh.owners) owner.signal?.removeEventListener('abort', owner.abort);
  refresh.owners.clear();
  clearTimeout(refresh.timer); refresh.timer = null;
}
async function recoverModelRecord(assetId, fallback, onLate, onFailure, signal) {
  let refresh = recordRefreshes.get(assetId);
  if (!refresh) {
    refresh = {owners: new Set(), attempts: 0, timer: null};
    recordRefreshes.set(assetId, refresh);
  }
  const schedule = () => {
    if (refresh.timer || refresh.inFlight || refresh.attempts >= 3 || !refresh.owners.size) return;
    refresh.timer = setTimeout(async () => {
      refresh.timer = null;
      if (!refresh.owners.size) return;
      refresh.attempts++;
      refresh.inFlight = true;
      try {
        const real = await modelRecord(assetId, {refresh:true});
        if (!refresh.owners.size) return;
        const entry = recoveringRecords.get(assetId);
        if (entry) entry.value = real;
        if (JSON.stringify(real) !== JSON.stringify(normaliseModelRecord(refresh.fallback))) {
          for (const current of refresh.owners)
            if (!current.signal?.aborted) current.onLate?.(real);
        }
        clearRecordOwners(refresh);
        refresh.fallback = null;
      } catch { /* Keep the visible fallback until the next bounded attempt. */ }
      finally {
        refresh.inFlight = false;
        if (refresh.attempts >= 3) clearRecordOwners(refresh);
        else if (refresh.fallback) schedule();
      }
    }, 30000 * 2 ** refresh.attempts);
    refresh.timer?.unref?.();
  };
  if (refresh.fallback) schedule();
  let registered = false;
  const watchFallback = () => {
    if (!registered && refresh.fallback && (refresh.attempts < 3 || refresh.inFlight) && !signal?.aborted) {
      registered = true;
      const owner = {onLate, signal};
      owner.abort = () => {
        refresh.owners.delete(owner);
        signal?.removeEventListener('abort', owner.abort);
        if (!refresh.owners.size) { clearTimeout(refresh.timer); refresh.timer = null; }
      };
      refresh.owners.add(owner);
      signal?.addEventListener('abort', owner.abort, {once:true});
      schedule();
    }
  };
  const value = await optionalAsset(recoveringRecords, assetId, async () => {
    for (let attempt = 0; attempt < 5; attempt++) {
      try {
        const real = await modelRecord(assetId, {refresh: attempt > 0});
        refresh.fallback = null;
        clearRecordOwners(refresh);
        return real;
      }
      catch (error) {
        if (!['TimeoutError', 'AbortError'].includes(error.name) || attempt === 4) {
          const known = fallback();
          if (known) { refresh.fallback = known; schedule(); return known; }
          throw error;
        }
        await new Promise(resolve => setTimeout(resolve, 1000 * 2 ** attempt));
      }
    }
  }, record => { watchFallback(); return record; }, onLate, onFailure, signal);
  return value;
}
export function cachedModelRecord(assetId, kit = null) {
  if (!assetId) return null;
  if (cleanerKind(assetId)) return cleanerRecord(assetId);
  if (mowerKind(assetId)) return mowerRecord(assetId);
  const record = modelRecords.get(assetId) || (assetId.startsWith('import-') ? imported.get(assetId) : manifest(kit)[assetId]) || null;
  const size = record?.size || modelSizes.get(assetId);
  if (!record) return size ? { id: assetId, size } : null;
  return size && size !== record.size ? { ...record, size } : record;
}
// Include the metadata used by loadModel (including LOD/file revisions) in
// callers' retained-geometry keys. An unknown import is resolved during load.
export const modelAssetKey = (id, kit) => {
  if (cleanerKind(id)) return cleanerRecord(id);
  if (mowerKind(id)) return mowerRecord(id);
  const asset = id.startsWith('import-') ? imported.get(id) : manifest(kit)[id];
  const record = modelRecords.get(id) || asset;
  if (!record) return undefined;
  const model = asset?.model || Object.keys(asset?.files || {}).find(n => /\.(gltf|glb|dae|kmz)$/i.test(n)) || record.model;
  const reducers = DEFAULT_LOD_PERCENT.map((_, level) => lodReduce(record, level));
  return { ...(id.startsWith('import-') ? { kind: record.kind } : {}), model, files: asset?.files || record.files,
    size: asset?.size || record.size, triangles: asset?.triangles ?? record.triangles,
    revision: record.revision || 0, lod_percent: record.lod_percent || DEFAULT_LOD_PERCENT,
    lods: (record.lods || []).map(l => ({ name:l.name, percent:l.percent ?? DEFAULT_LOD_PERCENT[Number(l.name[3])], revision:l.revision || 0,
      ...(!sameLodReduce(l.reduce ?? DEFAULT_LOD_REDUCE) ? { reduce:l.reduce } : {}) })),
    ...(reducers.some(row => !sameLodReduce(row)) ? { lod_reduce:reducers } : {}),
    fix: record.fix || null, parts_version: record.parts_version || 0, materials: record.materials || {} };
};
// Rendering retention follows material revisions too; these are appearance
// inputs only and never enter the bake's atlas or occluder keys.
export function modelMaterialInputs(id, copyMaterials, kit) {
  const record = modelAssetKey(id, kit), known = manifest(kit);
  return Object.entries({ ...record?.materials, ...copyMaterials }).map(([key, ref]) => [key, ref, known[ref.material]]);
}
let importRead = null;
export function normaliseModelRecord(entry) {
  return { ...entry, revision: entry.revision || 0, parts: entry.parts || [],
    lod_percent: entry.lod_percent || DEFAULT_LOD_PERCENT,
    lod_reduce: DEFAULT_LOD_PERCENT.map((_, level) => lodReduce(entry, level)),
    lods: (entry.lods || []).map(l => ({ ...l, percent: l.percent ?? DEFAULT_LOD_PERCENT[Number(l.name[3])], revision: l.revision || 0 })) };
}

export function rememberImport(entry) {
  failedModelReads.delete(entry.id);
  if ((modelRecords.get(entry.id)?.revision || 0) > (entry.revision || 0)) return;
  imported.set(entry.id, entry);
  // The import catalog/upload response already contains the .asset.json record.
  // Reuse that snapshot, including legacy revision 0, rather than fetch it twice.
  modelRecords.set(entry.id, normaliseModelRecord(entry));
}
// Call with refresh after an out-of-band edit. PATCH/upload replies can instead
// be passed to rememberImport, avoiding another GET before the next PATCH.
export async function modelRecord(assetId, { refresh = false, bakeSignal } = {}) {
  if (cleanerKind(assetId)) return cleanerRecord(assetId);
  if (mowerKind(assetId)) return mowerRecord(assetId);
  const known = modelRecords.get(assetId);
  if (!refresh && known) return known;
  const failure = failedModelReads.get(assetId);
  if (!refresh && !bakeSignal && failure && failure.until > Date.now()) throw failure.error;
  if (refresh) modelReads.delete(assetId);
  if (!modelReads.has(assetId)) {
    const {signal, dispose} = bakeSignal ? {signal:bakeSignal, dispose() {}} : requestDeadline(ASSET_TIMEOUT_MS);
    const pending = fetch(base() + 'api/house/models/' + encodeURIComponent(assetId), {signal}).then(async response => {
      if (!response.ok) throw Object.assign(new Error(`Could not read model (HTTP ${response.status}).`), {status:response.status});
      const record = await response.json();
      if (record.id !== assetId) throw new Error('Could not read the model record.');
      const current = modelRecords.get(assetId);
      if (!current || (record.revision || 0) >= (current.revision || 0)) {
        modelRecords.set(assetId, normaliseModelRecord(record)); if (assetId.startsWith('import-')) imported.set(assetId, record);
      }
      return modelRecords.get(assetId);
    }).catch(error => {
      failedModelReads.set(assetId, { error, until:Date.now() + 30000 }); throw error;
    }).finally(() => {
      dispose();
      if (modelReads.get(assetId) === pending) modelReads.delete(assetId);
    });
    modelReads.set(assetId, pending);
  }
  return modelReads.get(assetId);
}
export function forgetImport(assetId) {
  forgetAlphaSources(assetId);
  for (const [key, cached] of modelCache) if (key.includes(encodeURIComponent(assetId) + '/')) {
    modelCache.delete(key); cached.complete.then(model => { if (model) disposeObject(model); });
  }
  const refresh = recordRefreshes.get(assetId);
  if (refresh) { clearRecordOwners(refresh); recordRefreshes.delete(assetId); }
  modelRecords.delete(assetId); modelReads.delete(assetId); failedModelReads.delete(assetId); recoveringRecords.delete(assetId); modelSizes.delete(assetId); imported.delete(assetId); importRead = null;
}
export async function importedModels(refresh = false) {
  if (refresh) importRead = null;
  importRead ||= fetch(base() + 'api/house/twin/imports').then(async response => {
    if (!response.ok) throw new Error('Could not read imported models.');
    const entries = await response.json(); entries.forEach(rememberImport); return entries;
  }).catch(error => { importRead = null; throw error; });
  return importRead;
}
// Present a heavy stand-in in the same copy frame as a loaded model: identity
// root for placement transforms, fix scale/turn applied once on the child.
function fixedStandIn(size, fix, kind) {
  const inner = heavyStandIn(size, kind);
  inner.scale.setScalar(fixScale(fix, size));
  inner.rotation.y = fixTurnRadians(fix);
  const root = new THREE.Group();
  root.userData.heavyStandIn = true;
  root.userData.modelSize = [...size];
  root.add(inner);
  return root;
}

export async function loadModel(assetId, kit, onLate, options) {
  const bake = kit?.bakeModels;
  if (!bake) return loadModelImpl(assetId, kit, onLate, options);
  const label = modelRecords.get(assetId)?.name || manifest(kit)[assetId]?.name;
  return bake.run(assetId, label, () => loadModelImpl(assetId, kit, onLate, options),
    model => { if (!options?.shared) disposeObject(model); });
}

async function loadModelImpl(assetId, kit, onLate, { tier = 'high', kind, editor = false, shared = false, lodName = null, source = false, onFailure, signal, sourceDecision = null, look = null, lookSource = null, recordOverride = null } = {}) {
  if (lookSource) signal?.throwIfAborted();
  if (kit?.bakeSignal?.aborted) return null;
  if (cleanerKind(assetId)) {
    const model = builtInCleaner(cleanerKind(assetId));
    Object.assign(model.userData, {modelRecord:cleanerRecord(assetId), modelTier:tier});
    return model;
  }
  if (mowerKind(assetId)) {
    const model = builtInModel(mowerKind(assetId));
    Object.assign(model.userData, {modelRecord:mowerRecord(assetId), modelTier:tier});
    model.traverse(o => { if (o.geometry) o.geometry.userData.bakeExcluded = true; });
    return model;
  }
  // Optional models may arrive late or use a tier-specific stand-in/LOD.
  // They remain visible and cast shadows, but cannot own shared lightmap UVs.
  const renderOnly = model => {
    if (model?.isLOD) {
      const origin = model.levels[0].object.userData.modelOffset;
      if (origin) for (const {object} of model.levels.slice(1)) {
        const offset = object.userData.modelOffset;
        if (!offset) continue; // Legacy files were already authored bottom-centred.
        const delta = offset.map((v,i) => v - origin[i]);
        object.position.add(new THREE.Vector3(...delta).sub(new THREE.Vector3(...(object.userData.modelAlignment || [0,0,0]))));
        object.userData.modelAlignment = delta;
      }
      model.userData.modelMaterialKey = model.levels.map(l => l.object.userData.modelMaterialKey);
    }
    if (model) { model.userData.modelRecord = record; model.userData.modelTier = tier;
      model.userData.modelRecordFallback = !!recordRefreshes.get(assetId)?.fallback && !modelRecords.has(assetId); }
    model?.traverse(o => { if (o.geometry) o.geometry.userData.bakeExcluded = true; });
    return model;
  };
  const isImport = assetId.startsWith('import-');
  if (isImport && !lookSource && !kit?.bakeModels && !imported.has(assetId)) {
    try { await importedModels(); }
    catch { onFailure?.(); return null; }
  }
  let record, recordFailed = false;
  try {
    if (recordOverride || lookSource?.record) record = recordOverride || lookSource.record;
    else if (onLate && !kit?.bakeModels && !kit?.bakeOnly && !kit?.bakeSignal && !modelRecords.has(assetId)) {
      record = await recoverModelRecord(assetId, () => isImport ? imported.get(assetId) : manifest(kit)[assetId], async recovered => {
        if (signal?.aborted) return;
        const model = await loadModelImpl(assetId, kit, onLate, {tier, kind, editor, shared, lodName, source, onFailure, signal, sourceDecision, look, lookSource, recordOverride: recovered});
        if (model) { if (signal?.aborted) disposeObject(model); else onLate(model); }
      }, () => {
        recordFailed = true; onFailure?.();
      }, signal);
      if (recordFailed) return null;
      if (!record && recoveringRecords.has(assetId)) return null;
      record ||= isImport ? imported.get(assetId) : manifest(kit)[assetId];
    } else record = await modelRecord(assetId, {bakeSignal:kit?.bakeSignal});
  }
  catch (error) {
    if (kit?.bakeModels) throw error;
    record = isImport ? imported.get(assetId) : manifest(kit)[assetId];
  }
  kit?.bakeModels?.label(assetId, record?.name);
  const asset = record;
  if (look && tier === 'low' && !editor && !source && !lodName && !kit?.bakeOnly) {
    const url = base() + `api/house/looks/${encodeURIComponent(look)}.glb`;
    const key = `${url}:${encodeURIComponent(assetId)}/`;
    const read = () => readModelLook(url, assetId, isImport, kit?.bakeSignal);
    const entry = modelCache.get(key) || assetRequest(modelCache, key, read, true, !!kit?.bakeSignal);
    const copyLook = stored => {
      if (signal?.aborted) return null;
      const copy = shared ? stored.clone(true) : copyModel(stored);
      copy.userData.modelTier = tier;
      copy.userData.modelMaterialKey = [...stored.userData.modelLook.materialKey, look];
      applyPartMaterials(copy, record || {}, {}, kit);
      return renderOnly(copy);
    };
    const warn = () => {
      if (signal?.aborted || entry.warned) return;
      entry.warned = true;
      console.warn(`Model ${assetId}: could not load look ${look}; using the Low model.`);
    };
    if (onLate && !kit?.bakeSignal) {
      if (entry.done && entry.value) return copyLook(entry.value);
      let overdue = false;
      const deliver = model => { if (model && !signal?.aborted) onLate(model); };
      const loaded = new Promise(resolve => {
        if (entry.done || signal?.aborted) { resolve(entry.value); return; }
        const abort = () => { entry.waiting.delete(settle); resolve(null); };
        const settle = value => { signal?.removeEventListener('abort',abort); resolve(value); };
        entry.waiting.add(settle);
        signal?.addEventListener('abort',abort,{once:true});
      });
      const finished = loaded.then(async stored => {
        if (signal?.aborted) return null;
        if (stored) return copyLook(stored);
        warn();
        return loadModel(assetId, kit, deliver, {tier,kind,shared,signal,
          onFailure: (...args) => { if (!signal?.aborted) onFailure?.(...args); }});
      }).then(model => {
        if (!overdue) return signal?.aborted ? null : model;
        deliver(model);
        return null;
      });
      // A failed look and its ordinary fallback share this readiness budget.
      const ready = entry.deadline.then(value => {
        if (value) return finished;
        overdue = true;
        return null;
      });
      return Promise.race([finished,ready]);
    }
    const stored = await optionalAsset(modelCache,key,read,copyLook,undefined,undefined,signal,kit?.bakeSignal);
    if (stored || signal?.aborted || kit?.bakeSignal?.aborted) return stored;
    warn();
  }
  const full = needsFullLevel(asset) ? asset?.lods?.find(l => l.name === 'lod0.glb') : undefined;
  const fullTriangles = full?.triangles ?? asset?.triangles;
  if (!source && isImport && !editor && !lodName && asset?.lods?.length && (tier !== 'low' || asset.lods.some(l => l.name === 'lod2.glb'))) {
    const names = new Set(asset.lods.map(l => l.name));
    if (tier === 'low' && names.has('lod2.glb')) return loadModel(assetId, kit, onLate, { tier, kind, shared, lodName: 'lod2.glb', onFailure, signal, lookSource });
    const levels = [null, null, null]; let initial = true, delivered = false, delivery = null;
    const late = i => model => {
      levels[i] = model;
      if (!initial && !delivered && levels[0] && delivery === null) delivery = setTimeout(() => {
        // A late full level also releases the other levels' alignment waits.
        // Let those ready decodes settle before handing the hierarchy over.
        if (delivered) return;
        delivered = true; onLate?.(renderOnly(tierModel(levels, tier)));
      }, 0);
    };
    const fullLoad = loadModelImpl(assetId, kit, onLate ? late(0) : undefined, { tier: 'high', kind, shared, editor: true, onFailure, signal });
    // When level zero is the original, let its loaded parser classify all the
    // lighter levels too. Geometry-cache hits reuse that source decision.
    const decision = !full && /\.(gltf|glb)$/i.test(asset.model || '')
      ? fullLoad.then(model => kit?.bakeModels && (!model || kit.bakeSignal.aborted)
        ? new Set() : sourceOpaqueKeys(asset)).catch(() => new Set()) : null;
    const far = tier === 'medium' ? null : 'lod2.glb';
    // An object lamp can fall back to the bounds of every drawn lit part.
    const skipFar = kit?.bakeOnly && !kit.bakeFullLods?.has(assetId);
    const loadLevel = async (name, i) => {
      if (i && (!name || !names.has(name))) return;
      const model = i === 0 ? await fullLoad : await loadModelImpl(assetId, kit, onLate ? late(i) : undefined,
        // A lighter level that fails (`true`) leaves the model itself still to come.
        { tier: 'high', kind, shared, editor: true, lodName: name, onFailure: () => onFailure?.(true), signal, sourceDecision: decision });
      if (model) levels[i] = model;
    };
    const loads = [null, 'lod1.glb', skipFar ? null : far].map(loadLevel);
    if (kit?.bakeModels) {
      const results = await Promise.allSettled(loads);
      const failure = results.find(result => result.status === 'rejected');
      if (failure) {
        if (!shared) for (const model of levels) if (model) disposeObject(model);
        throw failure.reason;
      }
    } else await Promise.all(loads);
    initial = false;
    if (levels[0]) { delivered = true; return renderOnly(tierModel(levels, tier)); }
    if (kit?.bakeModels && !shared) for (const model of levels) if (model) disposeObject(model);
    return null;
  }
  if (!source && !editor && !lodName && isImport && tier === 'low' && fullTriangles > 300000 && asset?.size) {
    return renderOnly(fixedStandIn(asset.size, asset.fix, kind || asset.kind));
  }
  const name = lodName || (!source && full?.name) || asset?.model || Object.keys(asset?.files || {}).find(n => /\.(gltf|glb|dae|kmz)$/i.test(n));
  if (!name) { onFailure?.(); return null; }
  const revision = asset?.lods?.find(l => l.name === name)?.revision || 0;
  const { directory, manager } = modelLoadContext(assetId, asset, name, revision);
  const secondary = !source && /^lod[12]\.glb$/.test(name) && revision >= 1;
  const fullIdentity = full ? [full.name, full.percent, full.revision || 0] : [asset?.model,100,0];
  const url = new URL(libUrl(assetId, name), window.location.href);
  if (revision) url.searchParams.set('v', revision);
  const modelUrl = revision ? url.href : libUrl(assetId, name);
  const bakeOnly = !!kit?.bakeOnly && !source;
  const cacheKey = modelUrl + JSON.stringify([asset?.fix || null, secondary ? fullIdentity : null, bakeOnly]);
  // Start with the level, even on a geometry-cache hit: a failed alpha read
  // must retry on the next load instead of pinning the level's old MASK mode.
  const level = isModelLevel(name, asset);
  const sourceKeys = isImport && level && /\.(gltf|glb)$/i.test(asset.model || '')
    ? sourceDecision || sourceOpaqueKeys(asset).catch(() => new Set()) : null;
  if (lookSource) signal?.throwIfAborted();
  const load = modelRead({ assetId, asset, name, lodName, revision, directory, manager, modelUrl, isImport, source, level, sourceKeys, secondary, fullIdentity, bakeOnly, lookSource,
    kit: { manifest: manifest(kit), materials: kit?.materials, bakeOnly, bakeSignal:kit?.bakeSignal, bakeModels:kit?.bakeModels } });
  const cached = modelCache.get(cacheKey);
  const needsLookSource = lookSource && (!cached || cached.value?.userData.modelTextureFailed);
  const cache = source ? new Map() : needsLookSource ? lookSource.cache : modelCache;
  const entry = lookSource && (cache.get(cacheKey) || assetRequest(cache,cacheKey,load));
  const result = optionalAsset(cache, cacheKey, load, async model => {
    if (lookSource?.signal.aborted) return null;
    if (sourceKeys) {
      const keys = await sourceKeys;
      if (lookSource?.signal.aborted) return null;
      if (keys.size) {
        makeOpaqueParts(model, keys);
        const stamped = new Map(stampParts(model).map(part => [part.key, part]));
        model.userData.modelParts = model.userData.modelParts.map(part => keys.has(part.key) ? stamped.get(part.key) || part : part);
      }
    }
    if (!source && !editor && !lodName && isImport && tier === 'low' && fullTriangles > 300000) {
      const size = model.userData.modelSize;
      return renderOnly(size
        ? fixedStandIn(size, asset?.fix, kind || asset.kind)
        : heavyStandIn(new THREE.Box3().setFromObject(model).getSize(new THREE.Vector3()).toArray(), kind || asset.kind));
    }
    const copy = source ? model : shared ? model.clone(true) : copyModel(model);
    copy.userData.modelTier = tier;
    copy.userData.modelMaterialKey = [assetId, name, revision];
    if (!source && !lookSource?.geometryOnly) applyPartMaterials(copy, { ...asset, parts: asset?.parts?.length ? asset.parts : model.userData.modelParts }, lookSource?.materials || {}, kit);
    return renderOnly(copy);
  }, onLate, onFailure, signal, bakeOnly ? kit.bakeSignal : null);
  return entry ? result.then(model => {
    if (!model && entry.error) {
      if (entry.status) throw Object.assign(new Error('The Low model could not be read.'),{status:entry.status});
      throw entry.error;
    }
    return model;
  }) : result;
}

// A look may borrow an already cached source. New sources belong to the look
// alone, including any legacy full-level load used to align the Low file.
export function releaseLookSource(cache) {
  for (const entry of cache.values()) entry.complete.then(model => { if (model) disposeObject(model); });
  cache.clear();
}

async function readModelLook(url, assetId, isImport, signal) {
  const address = window.chfAuthUrl ? window.chfAuthUrl(url) : url;
  const fetchBytes = async () => {
    const response = await fetch(address, signal ? {signal} : undefined);
    if (response.status >= 500) throw Object.assign(new Error('Could not read the model look.'), {status:response.status});
    return response.ok ? await response.arrayBuffer() : null;
  };
  let bytes;
  try { bytes = await fetchBytes(); }
  catch {
    signal?.throwIfAborted();
    await new Promise(resolve => setTimeout(resolve,2000));
    bytes = await fetchBytes();
  }
  if (!bytes) return null;
  if (bytes.byteLength < 12) return null;
  const header = new DataView(bytes);
  if (header.getUint32(0, true) !== 0x46546c67 || header.getUint32(8, true) !== bytes.byteLength) return null;
  const manager = new THREE.LoadingManager();
  let textureFailed = false;
  manager.onError = () => { textureFailed = true; };
  manager.setURLModifier(raw => {
    if (/^(data:|blob:)/.test(raw)) return raw;
    throw new Error('Model looks must contain their own resources.');
  });
  const {scene} = await modelLoader('look.glb', manager, {}).parseAsync(bytes, '');
  const meta = scene.userData.modelLook || scene.children.find(o => o.userData.modelLook)?.userData.modelLook;
  const vector = value => Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);
  if (textureFailed || meta?.version !== 1 || meta.asset !== assetId || !vector(meta.size)
    || meta.offset != null && !vector(meta.offset) || !Array.isArray(meta.parts) || !Array.isArray(meta.materialKey)) {
    disposeObject(scene); return null;
  }
  Object.assign(scene.userData, {modelLook:meta, modelSize:meta.size, modelOffset:meta.offset, modelParts:meta.parts});
  scene.updateMatrixWorld(true);
  let merged = false;
  scene.traverse(mesh => {
    if (!mesh.isMesh || Array.isArray(mesh.material)) return;
    const key = mesh.userData.partKey || mesh.material.userData.partKey;
    const material = mesh.material;
    mesh.material = singlePassMaterial(material);
    if (mesh.material !== material) material.dispose();
    mesh.material.userData.partKey = mesh.userData.partKey = key;
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.geometry.userData.bakeExcluded = true;
    if (key === '@look') merged = true;
    else partOriginals.set(mesh.geometry, {geometry:mesh.geometry, material:mesh.material,
      uv:mesh.geometry.attributes.uv, matrix:isImport ? null : mesh.matrixWorld.clone()});
  });
  if (!merged) { disposeObject(scene); return null; }
  scene.traverse(o => { if (o.isSkinnedMesh && o.skeleton) cachedSkeletons.set(o.skeleton, scene); });
  return scene;
}

// The read a cached request runs. It may never end, so it holds the file's facts and none of the caller's kit or callbacks.
function modelRead({ assetId, asset, name, lodName, revision, directory, manager, modelUrl, isImport, source, level, sourceKeys, secondary, fullIdentity, bakeOnly, kit, lookSource }) {
  return async () => {
    let textureFailed = false;
    manager.onError = () => { textureFailed = true; };
    const loader = modelLoader(name, manager, asset.files || {}, {bakeOnly});
    // Collada returns geometry while its textures are still loading. The
    // runner needs the texture requests to settle, even when decoding fails.
    const bakeSignal = kit.bakeSignal;
    const dae = bakeSignal && /\.dae$/i.test(name);
    const texturesSettled = dae ? new Promise(resolve => { manager.onLoad = resolve; }) : null;
    const releaseWait = () => manager.onLoad?.();
    if (dae) bakeSignal.addEventListener('abort', releaseWait, {once: true});
    let result;
    try {
      result = await loader.setResourcePath(new URL(name.slice(0, name.lastIndexOf('/') + 1), directory).href).loadAsync(modelUrl);
      if (result && /\.(dae|kmz)$/i.test(name)) {
        if (texturesSettled) {
          bakeSignal.throwIfAborted();
          await texturesSettled;
        }
        // Missing/slow images must never discard an already parsed receiver.
        // Texture clones share their Source, so a later image still reaches it.
        else await colladaTexturesReady(result.scene, kit.bakeSignal
          ? {signal:kit.bakeSignal, tolerateMissing:true} : {tolerateMissing:true});
      }
    } catch (error) {
      if (result?.scene) disposeObject(result.scene);
      throw error;
    } finally {
      if (dae) bakeSignal.removeEventListener('abort', releaseWait);
      loader.release?.();
    }
    if (!result) return null;
    if (kit.bakeSignal?.aborted) {
      disposeObject(result.scene);
      return null;
    }
    // Applied on every load, so models imported before this keep no edge lines either.
    if (isImport) dropEdgeLines(result.scene);
    if (isImport && /\.(gltf|glb)$/i.test(name)) {
      const keys = sourceKeys ? await sourceKeys : null;
      let complete = true;
      const opaque = !level ? await opaqueGltfMaterials(result, { onError: () => { complete = false; } }) : null;
      // Preserve per-material fallback on source loads, but don't cache a
      // partial answer: a later source read must retry the failed image.
      if (!level && complete && name === asset.model && result.parser?.json)
        rememberOpaqueSourcePartKeys(libUrl(assetId, asset.model), manager, result, opaque);
      result.scene.traverse(o => {
        if (!o.isMesh) return;
        for (const m of [].concat(o.material)) {
          if (m.transmission > 0 || m.alphaMap) continue;
          const index = result.parser?.associations.get(m)?.materials;
          if (opaque?.has(index) || keys?.has(m.userData.partKey)) makeOpaque(m);
        }
      });
    }
    const parts = stampParts(result.scene);
    const converted = new Map();
    result.scene.traverse(o => {
      if (!o.isMesh) return;
      o.castShadow = o.receiveShadow = true;
      o.material = [].concat(o.material).map(m => {
        if (converted.has(m)) return converted.get(m);
        if (isImport) {
          const out = /\.(dae|kmz)$/i.test(name) && (m.isMeshPhongMaterial || m.isMeshLambertMaterial || m.isMeshBasicMaterial)
            ? new THREE.MeshStandardMaterial({
              name: m.name, color: m.color, map: m.map, normalMap: m.normalMap,
              opacity: m.opacity, transparent: m.transparent, alphaTest: m.alphaTest,
              side: m.side, vertexColors: m.vertexColors, roughness: .7, metalness: 0,
              ...(m.emissive ? { emissive: m.emissive, emissiveMap: m.emissiveMap } : {}),
            }) : singlePassMaterial(m);
          converted.set(m, out);
          out.userData.partKey = m.userData.partKey;
          if (out !== m) m.dispose();
          return out;
        }
        // Library glass is subject to the same single-pass rule as plan glass.
        const out = new THREE.MeshStandardMaterial({
          name: m.name, color: m.color, map: m.map, normalMap: m.normalMap, vertexColors: m.vertexColors,
          roughnessMap: m.roughnessMap, metalnessMap: m.metalnessMap,
          roughness: m.roughness ?? 0.85, metalness: m.metalness || 0,
          transparent: m.transparent || (m.transmission || 0) > 0,
          opacity: (m.transmission || 0) > 0 ? 0.3 : m.opacity,
          alphaTest: m.alphaTest, side: m.side, emissive: m.emissive, emissiveMap: m.emissiveMap, emissiveIntensity: m.emissiveIntensity,
        });
        m.dispose();
        out.userData.partKey = m.userData.partKey;
        converted.set(m, out);
        return out;
      });
      if (o.material.length === 1) o.material = o.material[0];
    });
    let model = result.scene, fullOffset = null, fullSize = null;
    if (!source && isModelLevel(name, asset) && revision >= 1) {
      let anchor;
      model.traverse(o => { if (o.userData.modelLevelAnchor) anchor = o.userData.modelLevelAnchor; });
      if (anchor && (JSON.stringify(anchor.original) === JSON.stringify([asset.model,100,0])
          || (secondary && JSON.stringify(anchor.full) === JSON.stringify(fullIdentity)))) {
        const box = new THREE.Box3(new THREE.Vector3(...anchor.min), new THREE.Vector3(...anchor.max));
        fullSize = box.getSize(new THREE.Vector3()).toArray();
        const centre = box.getCenter(new THREE.Vector3()); centre.y = box.min.y;
        centre.multiplyScalar(fixScale(asset.fix, fullSize)).applyAxisAngle(new THREE.Vector3(0,1,0), fixTurnRadians(asset.fix));
        fullOffset = centre.toArray();
      } else if (secondary && !lookSource?.signal.aborted) {
        // Early stamped files lack anchor extras. Resolve their full level once;
        // ordinary generated files take the metadata-only path above.
        let origin;
        try {
          const options = {editor:true, shared:true, lookSource:lookSource && {...lookSource,geometryOnly:true}};
          if (kit.bakeModels || lookSource) origin = await loadModelImpl(assetId, kit, undefined, options);
          else origin = await new Promise((resolve, reject) => {
            // This is cache work under the outer level's readiness deadline.
            // A late origin must still align that level, never freeze a guessed
            // offset into its cached receiver geometry after the first picture.
            loadModelImpl(assetId, kit, resolve, {...options, onFailure: () => resolve(null)})
              .then(model => { if (model) resolve(model); }, reject);
          });
        } catch (error) {
          disposeObject(result.scene);
          throw error;
        }
        fullOffset = origin?.userData.modelOffset;
        fullSize = origin?.userData.modelSize;
      }
    }
    const authoredSize = new THREE.Box3().setFromObject(model).getSize(new THREE.Vector3()).toArray();
    if (!source && asset?.fix) {
      model.scale.multiplyScalar(fixScale(asset.fix, fullSize || authoredSize)); model.rotation.y += fixTurnRadians(asset.fix);
    }
    if (isImport) {
      modelBudget(model, { resizeTextures: false });
      if (!source && (!lodName || revision >= 1 || asset?.fix)) {
        model = mergeByMaterial(model);
        const box = new THREE.Box3().setFromObject(model), centre = box.getCenter(new THREE.Vector3());
        const offset = fullOffset || [centre.x, box.min.y, centre.z];
        if (fullOffset) {
          model.position.sub(new THREE.Vector3(...offset));
          const wrapper = new THREE.Group(); wrapper.add(model); model = wrapper;
        } else model = normaliseModel(model);
        model.userData.modelOffset = offset;
      }
    } else if (!source && asset?.fix) model = normaliseModel(model);
    model.userData.modelParts = parts;
    model.userData.modelSize = fullSize || authoredSize;
    if (textureFailed) model.userData.modelTextureFailed = true;
    if (!source) modelSizes.set(assetId, [...model.userData.modelSize]);
    model.updateMatrixWorld(true);
    model.traverse(o => {
      if (!source && o.isSkinnedMesh && o.skeleton) cachedSkeletons.set(o.skeleton, model);
      if (o.isMesh && !Array.isArray(o.material)) {
      o.userData.partKey = o.material.userData.partKey;
      o.geometry.userData.bakeExcluded = true;
      // Project in the fixed model's metre coordinates, before a placement
      // converts to feet or stretches an opening. Built-ins retain hierarchy.
      partOriginals.set(o.geometry, { geometry:o.geometry, material: o.material, uv: o.geometry.attributes.uv,
        matrix: isImport && !source ? null : o.matrixWorld.clone() });
    } });
    return model;
  };
}

function doubleSidedPartMaterial(source) {
  if (doubleSidedPartMaterials.has(source)) return doubleSidedPartMaterials.get(source);
  const material = source.clone();
  material.userData.borrowedMaps = true;
  Object.defineProperty(material.userData, 'sourceMaterial', { value:source });
  const sync = () => {
    copyMaterialParams(source, material);
    material.side = THREE.DoubleSide;
    material.dispatchEvent({ type:'materialparamschange' });
  };
  sync();
  source.addEventListener('materialparamschange', sync);
  const release = () => {
    source.removeEventListener('materialparamschange', sync);
    source.removeEventListener('dispose', release);
    doubleSidedPartMaterials.delete(source);
    material.dispose();
  };
  source.addEventListener('dispose', release);
  doubleSidedPartMaterials.set(source, material);
  standalonePartMaterials.add(material);
  return material;
}

export function applyPartMaterials(root, record = root?.userData.modelRecord || {}, copyMaterials = {}, kit = {}) {
  if (!root || root.userData.heavyStandIn) return;
  const known = manifest(kit), parts = record.parts?.length ? record.parts : root.userData.modelParts || [];
  const byKey = new Map(parts.map(p => [p.key, p]));
  const warn = key => {
    const id = `${record.id || 'model'}:${key}`;
    if (!partWarnings.has(id)) { partWarnings.add(id); console.warn(`Model ${record.id || ''}: original material kept for part ${key}; override target is unavailable.`); }
  };
  if (!root.userData.modelLook) {
    for (const key of new Set([...Object.keys(record.materials || {}), ...Object.keys(copyMaterials)])) if (!byKey.has(key)) warn(key);
  }
  root.traverse(mesh => {
    if (!mesh.isMesh || Array.isArray(mesh.material)) return;
    const key = mesh.userData.partKey || mesh.material.userData.partKey;
    if (!key || key === '@look' && root.userData.modelLook) return;
    mesh.userData.partKey = key;
    let original = partOriginals.get(mesh.geometry);
    if (!original) { original = { geometry:mesh.geometry, material: mesh.material, uv: mesh.geometry.attributes.uv }; partOriginals.set(mesh.geometry, original); }
    Object.defineProperty(mesh.userData, 'uvOriginal', { configurable:true, enumerable:false,
      get:() => original.uv ? attributeValues(original.uv) : null });
    const part = byKey.get(key);
    let resolved = part && resolvePart(part, record.materials || {}, copyMaterials);
    if (!part) { if (record.materials?.[key] || copyMaterials[key]) warn(key); resolved = null; }
    if (resolved?.material && !hasModelMaterial(resolved.material, kit.materials || {}, known)) { warn(key); resolved = null; }
    // No override leaves today's tint/lamp material and attributes untouched.
    if (!resolved?.material) {
      if (sharedPartMaterials.has(mesh.material) || mesh.material.userData?.borrowedMaps || resolved?.source === 'copy') mesh.material = original.material;
      if (partUvGeometries.has(mesh.geometry)) {
        mesh.geometry = original.geometry;
      }
      return;
    }
    let material;
    if (kit.modelMaterial) material = kit.modelMaterial(resolved.material);
    else {
      if (!partMaterialCaches.has(kit)) partMaterialCaches.set(kit, new Map());
      const cache = partMaterialCaches.get(kit), tier = root.userData.modelTier || 'high';
      const roleMaterial = role => {
        const key = materialKey(kit.materials?.[role] || {}, role, tier, known);
        if (!cache.has(key)) cache.set(key, kitMaterial(role, kit, tier)); return cache.get(key);
      };
      material = modelMaterialKit(kit, tier, cache, roleMaterial).modelMaterial(resolved.material);
      standalonePartMaterials.add(material);
    }
    if (original.material.userData.lodDoubled) material = doubleSidedPartMaterial(material);
    sharedPartMaterials.add(material); mesh.material = material;
    const useModelUv = original.uv && part.has_uv && resolved.texture === 'model';
    const mode = useModelUv ? JSON.stringify([resolved.tiles, material.userData.tileFt || [4, 4]]) : 'real';
    if (partUvModes.get(mesh.geometry) === mode) return;
    // Share unchanged buffers, and one UV variant across every matching copy.
    // Object3D.clone cannot JSON-copy the authored UVs: the getter is hidden.
    if (!partUvVariants.has(original.geometry)) partUvVariants.set(original.geometry, new Map());
    const variants = partUvVariants.get(original.geometry);
    if (variants.has(mode)) { mesh.geometry = variants.get(mode); return; }
    const geometry = new THREE.BufferGeometry(), authored = original.geometry;
    geometry.attributes = { ...authored.attributes }; geometry.index = authored.index;
    geometry.morphAttributes = authored.morphAttributes; geometry.morphTargetsRelative = authored.morphTargetsRelative;
    geometry.groups = authored.groups.map(g => ({...g})); geometry.drawRange = {...authored.drawRange};
    geometry.boundingBox = authored.boundingBox?.clone() || null; geometry.boundingSphere = authored.boundingSphere?.clone() || null;
    geometry.userData = {...authored.userData, modelPartOverride:true}; mesh.geometry = geometry;
    partOriginals.set(geometry, original); variants.set(mode, geometry);
    partUvGeometries.add(mesh.geometry);
    partUvModes.set(mesh.geometry, mode);
    let uv;
    if (useModelUv) uv = modelUv(attributeValues(original.uv), resolved.tiles, material.userData.tileFt || [4, 4]);
    else uv = realPartUv(original);
    geometry.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  });
  reapplyObjectMaterials(root, record);
}

export function authoredLookPart(mesh) {
  return partOriginals.get(mesh.geometry) || mesh;
}

export function lookKitSource(material) {
  for (let source; (source = sourceMaterialOf(material));) material = source;
  return lookKitRefs.get(material) || {role:material.userData.materialRole, ref:material.userData.materialRef};
}

export function lookKitMaterial(id, entry, material, normals) {
  const source = lookKitSource(material);
  const role = source.role || material.name || 'material';
  const ref = source.ref || {id};
  const kit = {manifest:{[ref.id || ref.asset || id]:entry}, materials:{[role]:ref}};
  return kitMaterial(role,kit,'high',normals);
}

function realPartUv(original) {
  if (!original.boxUv) {
    const projected = original.geometry.clone();
    if (!projected.attributes.normal) projected.computeVertexNormals();
    if (original.matrix) projected.applyMatrix4(original.matrix);
    original.boxUv = boxUvFeet(attributeValues(projected.attributes.position), attributeValues(projected.attributes.normal), 1);
    projected.dispose();
  }
  return original.boxUv;
}

// Source reads preserve the authored geometry and transform for the reducer. A
// comparison places its private copy like a normal Library preview.
export function originalModelPlacement(source) {
  const materials = new Set(), retained = new Set();
  source.traverse(mesh => { if (mesh.material) [].concat(mesh.material).forEach(m => materials.add(m)); });
  const model = mergeByMaterial(source, { perNode: true });
  Object.assign(model.userData, source.userData);
  model.traverse(mesh => { if (mesh.material) [].concat(mesh.material).forEach(m => retained.add(m)); });
  // Undrawn material slots disappeared with the original mesh. Release those
  // private materials while keeping maps still used by the split meshes.
  const unused = [...materials].filter(m => !retained.has(m));
  if (unused.length) disposeObject({ userData: {}, material: unused, children: [] }, { keepMaterials: retained });
  const authored = { position: model.position.clone(), scale: model.scale.clone(), turn: model.rotation.y };
  const size = new THREE.Box3().setFromObject(model).getSize(new THREE.Vector3()).toArray();
  const offset = new THREE.Vector3();
  const place = fix => {
    model.position.copy(authored.position);
    model.scale.copy(authored.scale).multiplyScalar(fixScale(fix, size));
    model.rotation.y = authored.turn + fixTurnRadians(fix);
    const box = new THREE.Box3().setFromObject(model);
    if (box.isEmpty()) throw new Error('The original model has no geometry to compare.');
    box.getCenter(offset); offset.y = box.min.y;
    model.position.sub(offset);
    model.updateWorldMatrix(true, true);
    model.traverse(mesh => {
      if (!mesh.isMesh || Array.isArray(mesh.material)) return;
      let original = partOriginals.get(mesh.geometry);
      if (!original) {
        original = { geometry: mesh.geometry, material: mesh.material, uv: mesh.geometry.attributes.uv };
        partOriginals.set(mesh.geometry, original);
      }
      original.matrix = mesh.matrixWorld.clone();
      original.boxUv = null;
      const real = partUvVariants.get(original.geometry)?.get('real');
      if (real) {
        real.attributes.uv.array.set(realPartUv(original));
        real.attributes.uv.needsUpdate = true;
      }
    });
  };
  return { model, place };
}

// Bind model overrides to the receiving scene's existing wall/slot cache.
export function modelMaterialKit(kit, tier, cache, roleMaterial) {
  return { ...kit, modelMaterial: id => {
    const existing = [...cache.values()].find(m => {
      if ((m?.userData?.materialId || m?.userData?.bakeMaterialId) !== id || m.userData.reflection) return false;
      return Object.hasOwn(BUILTIN_LOOKS, id)
        ? cache.get(JSON.stringify(['builtin-look', id, m.name, null])) === m
        : m.userData.materialKey === materialKey({id}, m.name, tier, manifest(kit));
    });
    if (existing) return existing;
    const known = manifest(kit), { refs, defaultRole, role, reuseRole } = modelMaterialSlot(id, kit.materials || {}, known);
    const clean = { ...kit, materials:refs };
    const resolveRole = r => {
      const ref = refs[r] || {};
      const candidate = roleMaterial(r), key = materialKey(ref, r, tier, known);
      if (candidate?.userData.materialKey === key) return candidate;
      if (!cache.has(key)) cache.set(key, kitMaterial(r, clean, tier)); return cache.get(key);
    };
    // Shared slot keys for asset aliases do not include the building's ref.
    // Use the receiving role's material cache directly for those overrides.
    return reuseRole ? resolveRole(role) : materialSlot({ id }, defaultRole, clean, tier, cache, resolveRole);
  } };
}

export async function loadSky(kit, onLate) {
  const entries = Object.entries(manifest(kit));
  const entry = entries.find(([id, a]) => a.kind === 'hdri' && /partly_cloudy/.test(id)) || entries.find(([, a]) => a.kind === 'hdri');
  if (!entry) return null;
  const name = Object.keys(entry[1].files).find(n => n.endsWith('.hdr'));
  const manager = new THREE.LoadingManager();
  return name ? optionalAsset(skyCache, libUrl(entry[0], name),
    () => new HDRLoader(manager).loadAsync(libUrl(entry[0], name)), texture => texture.clone(), onLate) : null;
}

// Geometry rebuilds of the same asset keep its compiled material instances.
// The caller owns this cache and releases it with the rest of its view.
export function cacheModelMaterials(root, key, cache) {
  const seen = new Map(), retired = new Set(), partCounts = new Map();
  root.traverse(o => {
    const reuse = m => {
      if (sharedPartMaterials.has(m)) return m;
      if (!seen.has(m)) {
        const part = m.userData.partKey, n = partCounts.get(part) || 0;
        if (part) partCounts.set(part, n + 1);
        const sourceKey = m.userData.sourceMaterialKey;
        const id = `model:${key}:${part ? JSON.stringify([part,n]) : seen.size}${sourceKey ? ':' + sourceKey : ''}`, cached = cache.get(id);
        if (cached && cached !== m) retired.add(m);
        const material = cached || m; cache.set(id, material); seen.set(m, material);
      }
      return seen.get(m);
    };
    if (o.material) o.material = Array.isArray(o.material) ? o.material.map(reuse) : reuse(o.material);
  });
  const keepTextures = new Set([...expandKeepMaterials(cache.values())].flatMap(m => Object.values(m).filter(v => v?.isTexture)));
  const textures = new Set();
  for (const m of retired) {
    if (!m.userData?.borrowedMaps)
      for (const value of Object.values(m)) if (value?.isTexture && !keepTextures.has(value)) textures.add(value);
    m.dispose();
  }
  textures.forEach(t => t.dispose()); return root;
}

export function disposeObject(root, { keepMaterials = new Set(), keepGeometries = new Set(), skipMaterials = null, ownedPartSources = false } = {}) {
  const keep = expandKeepMaterials(keepMaterials);
  const geometries = new Set(), materials = new Set(), textures = new Set(), keepTextures = new Set(), skeletons = new Set();
  const keepMaps = material => {
    for (const value of Object.values(material)) if (value?.isTexture) keepTextures.add(value);
  };
  keep.forEach(keepMaps);
  const collectMaterial = m => {
    if (keep.has(m) || standalonePartMaterials.has(m)) { keepMaps(m); return; }
    if (skipMaterials?.has(m)) return;
    materials.add(m);
    if (m.userData?.borrowedMaps) return;
    // Environment maps belong to the view, never to the surface.
    for (const [key, value] of Object.entries(m)) if (value?.isTexture && key !== 'envMap') textures.add(value);
  };
  const collect = o => {
    // Shared model placements own their subtree's resource lifetime.
    if (o.userData.disposeResources) { o.userData.disposeResources({keepMaterials: keep}); return; }
    o.userData.disposed = true;
    o.userData.onDispose?.();
    if (o.isInstancedMesh) o.dispose();
    if (o.isSkinnedMesh && o.skeleton && (!cachedSkeletons.has(o.skeleton) || cachedSkeletons.get(o.skeleton) === root)) skeletons.add(o.skeleton);
    if (o.geometry && !o.geometry.userData.bedVariant && !keepGeometries.has(o.geometry)) geometries.add(o.geometry);
    for (const m of o.material ? [].concat(o.material) : []) collectMaterial(m);
    if (ownedPartSources && o.geometry) {
      const original = partOriginals.get(o.geometry);
      if (original) {
        geometries.add(original.geometry);
        collectMaterial(original.material);
      }
    }
    for (const child of o.children) collect(child);
  };
  collect(root);
  skeletons.forEach(s => s.dispose());
  geometries.forEach(g => g.dispose());
  materials.forEach(m => { skipMaterials?.add(m); m.dispose(); });
  textures.forEach(t => { if (!keepTextures.has(t)) t.dispose(); });
}
