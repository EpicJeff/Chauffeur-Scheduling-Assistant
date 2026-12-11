// Pure anchor helpers for Library Models mode (spec 2026-12-01-model-collections-and-anchors-design.md).
// No DOM dependencies: suggestions, enclosure checks, id allocation, list edits and unit conversion.
import * as THREE from '../../vendor/three-r187/three.module.js';
import { modelPoint, modelDir, orientedAnchor, rotationFromDir, fitsFirebox } from '../model_anchors.js';
import { partKeys } from '../model_parts.js';

export const METRES_PER_INCH = 0.0254;
export const DIRECTIONS = Object.freeze({
  down: Object.freeze([0, -1, 0]),
  up: Object.freeze([0, 1, 0]),
  out: Object.freeze([0, 0, 1]),
  back: Object.freeze([0, 0, -1]),
  left: Object.freeze([-1, 0, 0]),
  right: Object.freeze([1, 0, 0]),
});

const LIGHT_NAME_RE = /bulb|light|lamp|candle|flame/i;
const PENDANT_RE = /pendant|chandelier|ceiling|hanging/i;
const AXIS_DIRS = Object.freeze([
  new THREE.Vector3(1, 0, 0),
  new THREE.Vector3(-1, 0, 0),
  new THREE.Vector3(0, 1, 0),
  new THREE.Vector3(0, -1, 0),
  new THREE.Vector3(0, 0, 1),
  new THREE.Vector3(0, 0, -1),
]);
const DOUBLE_SIDE_MAT = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide });

export const inchesToMetres = inches => Number(inches) * METRES_PER_INCH;
export const metresToInches = metres => Number(metres) / METRES_PER_INCH;

function buildMaterialPartMap(root) {
  const materials = [], seen = new Set();
  root?.traverse(o => {
    if (!o.isMesh || !o.material) return;
    for (const mat of [].concat(o.material)) {
      if (mat && !seen.has(mat)) { seen.add(mat); materials.push(mat); }
    }
  });
  const keys = partKeys(materials.map(m => m.name));
  const map = new Map();
  materials.forEach((mat, i) => map.set(mat, mat.userData?.partKey || keys[i]));
  return map;
}

export function meshPartKey(mesh, face = null, fallbackMap = null) {
  if (!mesh) return null;
  if (mesh.userData?.partKey) return mesh.userData.partKey;
  const mat = Array.isArray(mesh.material) ? mesh.material[face?.materialIndex || 0] : mesh.material;
  return mat?.userData?.partKey || fallbackMap?.get(mat) || null;
}

function meshPartKeys(mesh, fallbackMap) {
  if (!mesh) return [];
  if (mesh.userData?.partKey) return [mesh.userData.partKey];
  const out = [];
  for (const mat of [].concat(mesh.material)) {
    const key = mat?.userData?.partKey || fallbackMap?.get(mat);
    if (key && !out.includes(key)) out.push(key);
  }
  return out;
}

function collectVisibleMeshes(root, out = []) {
  if (!root || !root.visible || root.userData?.helper) return out;
  if (root.isMesh && root.geometry) out.push(root);
  for (const child of root.children || []) collectVisibleMeshes(child, out);
  return out;
}

function isEmissiveMaterial(mat) {
  if (!mat?.emissive) return false;
  const intensity = mat.emissiveIntensity ?? 1;
  return intensity > 0 && (mat.emissive.r > 1e-6 || mat.emissive.g > 1e-6 || mat.emissive.b > 1e-6);
}

export function newAnchorId(kind, anchors = []) {
  const used = new Set((anchors || []).map(a => a?.id).filter(Boolean));
  const base = String(kind || 'anchor').toLowerCase().replace(/[^a-z0-9_-]/g, '').slice(0, 32) || 'anchor';
  if (base === 'mount' && !used.has('mount')) return 'mount';
  let n = base === 'mount' ? 2 : 1;
  while (used.has(`${base}-${n}`)) n++;
  return `${base}-${n}`;
}

export function suggestAnchors(model, record = {}) {
  if (!model) return [];
  model.updateMatrixWorld(true);
  const meshes = collectVisibleMeshes(model);
  const fullBox = new THREE.Box3();
  for (const mesh of meshes) fullBox.expandByObject(mesh);
  if (fullBox.isEmpty()) return [];

  const fallbackMap = buildMaterialPartMap(model);
  const glowSet = new Set(record?.glow || []);
  const partNames = new Map((record?.parts || []).map(p => [p.key, p.name || '']));
  const glowMeshes = [], emissiveMeshes = [], namedMeshes = [];

  for (const mesh of meshes) {
    const keys = meshPartKeys(mesh, fallbackMap);
    const mats = [].concat(mesh.material).filter(Boolean);
    if (keys.some(k => glowSet.has(k))) glowMeshes.push(mesh);
    if (mats.some(isEmissiveMaterial)) emissiveMeshes.push(mesh);
    const nameMatch = LIGHT_NAME_RE.test(mesh.name || '')
      || mats.some(mat => LIGHT_NAME_RE.test(mat.name || ''))
      || keys.some(k => LIGHT_NAME_RE.test(k) || LIGHT_NAME_RE.test(partNames.get(k) || ''));
    if (nameMatch) namedMeshes.push(mesh);
  }

  const lightMeshes = glowMeshes.length ? glowMeshes : emissiveMeshes.length ? emissiveMeshes : namedMeshes;
  let lightBox = fullBox;
  if (lightMeshes.length) {
    lightBox = new THREE.Box3();
    for (const mesh of lightMeshes) lightBox.expandByObject(mesh);
    if (lightBox.isEmpty()) lightBox = fullBox;
  }
  const lightPointCopy = lightBox.getCenter(new THREE.Vector3());

  const fullSize = fullBox.getSize(new THREE.Vector3());
  const fullCentre = fullBox.getCenter(new THREE.Vector3());
  const isPendant = PENDANT_RE.test(record?.name || '') || PENDANT_RE.test(record?.kind || '');
  const isWall = !isPendant && fullSize.z < 0.6 * fullSize.x && fullSize.z < 0.6 * fullSize.y;

  let mountPointCopy, mountDirCopy;
  if (fitsFirebox(record)) {
    mountPointCopy = new THREE.Vector3(fullCentre.x, fullCentre.y, fullBox.min.z);
    mountDirCopy = DIRECTIONS.back;
  } else if (isPendant) {
    mountPointCopy = new THREE.Vector3(fullCentre.x, fullBox.max.y, fullCentre.z);
    mountDirCopy = DIRECTIONS.up;
  } else if (isWall) {
    mountPointCopy = new THREE.Vector3(fullCentre.x, fullCentre.y, fullBox.min.z);
    mountDirCopy = DIRECTIONS.back;
  } else {
    mountPointCopy = new THREE.Vector3(fullCentre.x, fullBox.min.y, fullCentre.z);
    mountDirCopy = DIRECTIONS.down;
  }

  const out = [];
  out.push({
    id: newAnchorId('light', out),
    kind: 'light',
    name: 'Light',
    at: modelPoint(record, lightPointCopy),
    dir: modelDir(record, new THREE.Vector3(...DIRECTIONS.down)),
    share: 1,
  });
  out.push({
    id: newAnchorId('mount', out),
    kind: 'mount',
    name: 'Mount',
    at: modelPoint(record, mountPointCopy),
    dir: modelDir(record, new THREE.Vector3(...mountDirCopy)),
  });
  return out;
}

export function pointInside(model, point, { skipParts } = {}) {
  if (!model || !point) return false;
  const origin = Array.isArray(point)
    ? new THREE.Vector3(point[0], point[1], point[2])
    : new THREE.Vector3(point.x, point.y, point.z);
  if (!Number.isFinite(origin.x) || !Number.isFinite(origin.y) || !Number.isFinite(origin.z)) return false;

  model.updateMatrixWorld(true);
  const skipSet = skipParts instanceof Set ? skipParts : new Set(skipParts || []);
  const fallbackMap = buildMaterialPartMap(model);
  const meshes = collectVisibleMeshes(model);
  const proxies = [];

  for (const mesh of meshes) {
    if (Array.isArray(mesh.material)) {
      const matKeys = mesh.material.map((_, i) => meshPartKey(mesh, { materialIndex: i }, fallbackMap));
      if (matKeys.every(k => k && skipSet.has(k))) continue;
      const proxy = new THREE.Mesh(mesh.geometry, mesh.material.map(() => DOUBLE_SIDE_MAT));
      proxy.userData.matKeys = matKeys;
      proxy.matrixAutoUpdate = false;
      proxy.matrixWorld.copy(mesh.matrixWorld);
      if (mesh.morphTargetInfluences) {
        proxy.morphTargetInfluences = mesh.morphTargetInfluences;
        proxy.morphTargetDictionary = mesh.morphTargetDictionary;
      }
      proxies.push(proxy);
    } else {
      const key = meshPartKey(mesh, null, fallbackMap);
      if (key && skipSet.has(key)) continue;
      const proxy = new THREE.Mesh(mesh.geometry, DOUBLE_SIDE_MAT);
      proxy.matrixAutoUpdate = false;
      proxy.matrixWorld.copy(mesh.matrixWorld);
      if (mesh.morphTargetInfluences) {
        proxy.morphTargetInfluences = mesh.morphTargetInfluences;
        proxy.morphTargetDictionary = mesh.morphTargetDictionary;
      }
      proxies.push(proxy);
    }
  }
  if (!proxies.length) return false;

  const raycaster = new THREE.Raycaster();
  raycaster.near = 1e-6;
  for (const dir of AXIS_DIRS) {
    raycaster.set(origin, dir);
    const hits = raycaster.intersectObjects(proxies, false);
    const validHit = hits.some(hit => {
      const matKeys = hit.object.userData.matKeys;
      if (!matKeys) return true;
      const key = matKeys[hit.face?.materialIndex ?? 0];
      return !(key && skipSet.has(key));
    });
    if (!validHit) return false;
  }
  return true;
}

function cloneAnchor(anchor) {
  const copy = { ...anchor };
  if (Array.isArray(anchor.at)) copy.at = [...anchor.at];
  if (Array.isArray(anchor.to)) copy.to = [...anchor.to];
  if (Array.isArray(anchor.size)) copy.size = [...anchor.size];
  if (Array.isArray(anchor.dir)) copy.dir = [...anchor.dir];
  if (Array.isArray(anchor.rotation_deg)) copy.rotation_deg = [...anchor.rotation_deg];
  return copy;
}

export function withAnchor(anchors, anchor) {
  const list = anchors || [];
  const next = orientedAnchor(cloneAnchor(anchor));
  const match = a => a.id === next.id || (next.kind === 'mount' && a.kind === 'mount');
  const idx = list.findIndex(match);
  if (idx === -1) return [...list, next];
  const out = [];
  for (let i = 0; i < list.length; i++) {
    if (i === idx) out.push(next);
    else if (!match(list[i])) out.push(list[i]);
  }
  return out;
}

export function withoutAnchor(anchors, id) {
  return (anchors || []).filter(a => a.id !== id);
}

export function movedAnchor(anchors, id, changes) {
  return (anchors || []).map(a => {
    if (a.id !== id) return a;
    const next = { ...a, ...changes };
    if (Array.isArray(changes?.at)) next.at = [...changes.at];
    if (Array.isArray(changes?.dir)) next.dir = [...changes.dir];
    if (changes && 'to' in changes) { if(changes.to==null)delete next.to;else next.to=[...changes.to]; }
    for (const key of ['cone_deg','size','glow_part']) if (changes && key in changes && changes[key] == null) delete next[key];
    if (Array.isArray(changes?.size)) next.size = [...changes.size];
    if (changes?.dir && !changes.rotation_deg) next.rotation_deg = rotationFromDir(changes.dir);
    return orientedAnchor(next);
  });
}
