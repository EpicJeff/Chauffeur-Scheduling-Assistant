// Bed-local scene assembly. Uses the hand planting generators and material cache.
import * as THREE from 'three';
import { mergeStatic, FT } from './twin_generator.js';
import { groundAt } from './twin_ground.js';
import { BED_SLAB_TOP_FT } from './yard_surface_constants.js';
import { bedPlantCardFt } from './twin_tiers.js';
import { seasonHash } from './sky/seasons.js';
import { centroid } from './levels.js';
import { rememberBedPlantMetric, bedPlantMaterialKey } from './bed_plant_metrics.js';

const pick = (bed, plant) => ({kind: 'bed', pieceId: bed.id, bedPlantKey: plant.key});
export const bedPlantBase = (plan, bed, at) => groundAt(plan, ...at) + BED_SLAB_TOP_FT + (bed.elevation || 0);

function branchInstance(source, variant) {
  const geometry = new THREE.BufferGeometry();
  geometry.index = source.index; geometry.attributes = {...source.attributes};
  delete geometry.attributes.weatherOpen;
  geometry.boundingBox = source.boundingBox?.clone() || null;
  geometry.boundingSphere = source.boundingSphere?.clone() || null;
  variant.branchInstances.add(geometry);
  geometry.dispose = () => {
    if (!variant.branchInstances.delete(geometry)) return;
    // THREE deletes every attribute's GPU buffer on geometry disposal. Release
    // only private exposure data while another plant still uses shared buffers.
    // Retain one retired shell per source to release those buffers at final use.
    const previous = variant.retiredBranches.get(source);
    if (previous) {
      const attributes = previous.attributes, index = previous.index;
      previous.attributes = Object.fromEntries(Object.entries(attributes).filter(([key, attr]) => attr !== source.attributes[key]));
      previous.index = index === source.index ? null : index;
      try { THREE.BufferGeometry.prototype.dispose.call(previous); }
      finally { previous.attributes = attributes; previous.index = index; }
    }
    variant.retiredBranches.set(source, geometry);
  };
  return geometry;
}

// Imported beds batch one tier's geometry, never several nested model LODs.
export function cloneBedAsset(source, tier) {
  const copy = source.isLOD ? new THREE.Group() : source.clone(false);
  if (source.isLOD) THREE.Object3D.prototype.copy.call(copy, source, false);
  delete copy.userData.modelLod;
  const level = tier === 'low' ? source.levels?.at(-1) : tier === 'medium' ? source.levels?.[1] || source.levels?.[0] : source.levels?.[0];
  for (const child of source.isLOD ? [level?.object].filter(Boolean) : source.children) copy.add(cloneBedAsset(child, tier));
  return copy;
}

// Variant branches are shared; only leaves need private per-plant hue buffers.
// Both the material and the yards using a variant participate in its lifetime.
function variant(look, v, revision, mats, makeTree, standardTree) {
  const key = 'tree:bed-variant:' + JSON.stringify([look.key, v, revision]);
  const cachedOwner = mats.get(key) || [...new Set(mats.values())].find(m => m.bedVariants?.has(key));
  const cached = cachedOwner?.bedVariants?.get(key);
  if (cached) { mats.set(key, cachedOwner); return cached; }
  const tree = makeTree(look.preset, 1000 + v, look.options, look.season);
  standardTree(tree, mats, look.seasonKind, look.speciesLook);
  tree.updateMatrixWorld(true);
  const bounds = new THREE.Box3().setFromObject(tree), size = bounds.getSize(new THREE.Vector3());
  const meshes = [];
  tree.traverse(o => { if (o.isMesh) meshes.push({geometry: o.geometry, matrix: o.matrixWorld.clone(), material: o.material}); });
  const centre = bounds.getCenter(new THREE.Vector3());
  rememberBedPlantMetric(look, 1000 + v, {size:size.toArray(), centre:[centre.x, bounds.min.y, centre.z],
    draws:meshes.reduce((n,m) => n + (Array.isArray(m.material) ? m.geometry.groups.length : 1), 0),
    materials:meshes.flatMap(m => [m.material].flat().map(material => bedPlantMaterialKey(material, look))),
    triangles:meshes.reduce((n, m) => n + (m.geometry.index?.count || m.geometry.attributes.position?.count || 0) / 3, 0)});
  if (!meshes.length) return null;
  const result = {bounds, size, meshes, leaves: tree.seasonLeaves, users: new Set(), branchInstances: new Set(), retiredBranches: new Map()};
  for (const mesh of meshes) if (!mesh.geometry.attributes.seasonLeaf) mesh.geometry.userData.bedVariant = true;
  const owner = meshes[0].material;
  if (!owner.bedVariants) Object.defineProperty(owner, 'bedVariants', {value: new Map()});
  owner.bedVariants.set(key, result); mats.set(key, owner);
  result.dispose = () => {
    if (!owner.bedVariants.delete(key)) return;
    owner.removeEventListener('dispose', result.dispose);
    for (const geometry of [...result.branchInstances, ...result.retiredBranches.values()]) THREE.BufferGeometry.prototype.dispose.call(geometry);
    result.branchInstances.clear(); result.retiredBranches.clear();
    meshes.forEach(m => m.geometry.dispose());
  };
  owner.addEventListener('dispose', result.dispose);
  return result;
}

function carrier(group, plan, bed, plant, data, size, bounds = null) {
  if (plant.look.seasonKind !== 'deciduous' || !data) return;
  const o = new THREE.Object3D(), [w, d, h] = plant.size;
  const sx = w / Math.max(.01, size.x), sy = h / Math.max(.01, size.y), sz = d / Math.max(.01, size.z);
  const centre = bounds?.getCenter(new THREE.Vector3()) || new THREE.Vector3();
  const positions = data.positions.slice(), sizes = data.sizes.slice();
  for (let i = 0; i < positions.length; i += 3) {
    positions[i] = (positions[i] - centre.x) * sx;
    positions[i + 1] = (positions[i + 1] - (bounds?.min.y || 0)) * sy;
    positions[i + 2] = (positions[i + 2] - centre.z) * sz;
  }
  for (let i = 0; i < sizes.length; i += 2) { sizes[i] *= Math.max(sx, sz); sizes[i + 1] *= sy; }
  o.seasonLeaves = {...data, positions, sizes, canopyArea: data.canopyArea * sx * sz};
  o.position.set(plant.at[0] - group.position.x, bedPlantBase(plan, bed, plant.at), -plant.at[1] - group.position.z);
  o.rotation.y = plant.rotation * Math.PI / 180;
  Object.assign(o.userData, {seasonKind: plant.look.seasonKind, seasonPreset: plant.look.preset,
    seasonHue: seasonHash('hue:' + bed.id + ':' + plant.key), plantHeight: h});
  group.add(o);
}

function scheduleIdle(fn) {
  if (typeof globalThis.requestIdleCallback === 'function') {
    const id = globalThis.requestIdleCallback(fn);
    return () => globalThis.cancelIdleCallback?.(id);
  }
  const id = setTimeout(fn, 50);
  return () => clearTimeout(id);
}

export async function buildBedPlantScene(record, {plan, tier, viewing, mats, makeTree, standardTree, cardFor, cardsReady = () => {}, useVariant = () => {}, deferPrebake = false, canPrebake = () => true}) {
  const {bed, mix} = record, plants = record.plants.filter(p => !p.look.asset);
  if (!plants.length) return null;
  const high = new THREE.Group(), cards = new THREE.Group(), low = tier === 'low' || tier === 'medium';
  const group = low ? cards : new THREE.LOD();
  group.userData.bedPlantsFor = bed.id; group.userData.yardPart = 'plants';
  group.userData.truncated = record.truncated;
  const variants = new Set();
  Object.defineProperty(group.userData, 'bedVariants', {value: variants});
  // A bed is its own merge/fade domain, including both independent LOD levels.
  group.userData.viewingTree = viewing;
  if (!low) {
    const centre = centroid(bed.polygon);
    group.position.set(centre[0], 0, -centre[1]);
    group.addLevel(high, 0); group.addLevel(cards, bedPlantCardFt * FT, .1); cards.visible = false;
  }
  const start = performance.now();
  let variantMs = 0;
  const seed0Variants = new Map();
  const uniqueLooks = [], seenLookKeys = new Set();
  for (const plant of plants) {
    if (!seenLookKeys.has(plant.look.key)) {
      seenLookKeys.add(plant.look.key);
      uniqueLooks.push(plant.look);
    }
  }
  if (!low) for (const plant of plants) {
    const variantStart = performance.now();
    const v = plant.seed % 3;
    const source = variant(plant.look, v, mix.revision, mats, makeTree, standardTree);
    if (!source) continue;
    if (v === 0 && !seed0Variants.has(plant.look.key)) seed0Variants.set(plant.look.key, source);
    variants.add(source); useVariant(source);
    variantMs += performance.now() - variantStart;
    const holder = new THREE.Group(), centre = source.bounds.getCenter(new THREE.Vector3()), [w, d, h] = plant.size;
    Object.assign(holder.userData, pick(bed, plant));
    holder.position.set(plant.at[0] - group.position.x, bedPlantBase(plan, bed, plant.at), -plant.at[1] - group.position.z);
    const hue = seasonHash('hue:' + bed.id + ':' + plant.key);
    const transform = new THREE.Matrix4().makeRotationY(plant.rotation * Math.PI / 180)
      .multiply(new THREE.Matrix4().makeScale(w / Math.max(.01, source.size.x), h / Math.max(.01, source.size.y), d / Math.max(.01, source.size.z)))
      .multiply(new THREE.Matrix4().makeTranslation(-centre.x, -source.bounds.min.y, -centre.z));
    for (const mesh of source.meshes) {
      let geometry;
      if (mesh.geometry.attributes.seasonLeaf) geometry = mesh.geometry.clone();
      else {
        // Share the variant's heavy buffers. Each placement needs only a light
        // geometry shell for its own weatherOpen attribute (sampled by position).
        geometry = branchInstance(mesh.geometry, source);
      }
      const attr = geometry.attributes.seasonLeaf;
      if (attr) for (let i = 0; i < attr.count; i++) attr.setY(i, hue);
      const copy = new THREE.Mesh(geometry, mesh.material); copy.castShadow = copy.receiveShadow = true;
      copy.matrixAutoUpdate = false; copy.matrix.copy(transform).multiply(mesh.matrix);
      Object.assign(copy.userData, pick(bed, plant)); holder.add(copy);
    }
    high.add(holder); carrier(group, plan, bed, plant, source.leaves, source.size, source.bounds);
  }
  const mergeStart = performance.now();
  if (viewing && !low) mergeStatic(high);
  const highMs = performance.now() - start;
  const cost = group.userData.bedPlantCost = {highMs, variantMs, mergeMs: performance.now() - mergeStart, cardMs: null};
  const CARD_RETRY_DELAYS_MS = [1000, 5000, 30000];
  const MAX_CARD_TRIES = CARD_RETRY_DELAYS_MS.length + 1;
  let ready = false, busy = null, idleBusy = null, failed = false, failures = 0, bakedMs = 0;
  let cancelIdle = null, retryTimer = null, idleLookIndex = 0;
  const stopIdle = () => {
    if (cancelIdle) { const fn = cancelIdle; cancelIdle = null; fn(); }
    if (retryTimer) { clearTimeout(retryTimer); retryTimer = null; }
  };
  const clearPartialCards = () => {
    while (cards.children.length) {
      const child = cards.children[cards.children.length - 1];
      cards.remove(child);
      child.traverse(o => { if (o.isMesh) o.geometry?.dispose(); });
    }
  };
  let scheduleNextIdle = () => {};
  const recordFailure = error => {
    if (group.userData.disposed) return;
    failures++;
    console.error('Bed plant cards failed:', error);
    if (failures >= MAX_CARD_TRIES) {
      failed = true;
      return;
    }
    if (!low && !retryTimer) {
      const delay = CARD_RETRY_DELAYS_MS[Math.min(failures - 1, CARD_RETRY_DELAYS_MS.length - 1)];
      retryTimer = setTimeout(() => {
        retryTimer = null;
        scheduleNextIdle();
      }, delay);
    }
  };
  Object.defineProperty(group.userData, 'onDispose', {value: stopIdle});
  async function buildCards({yieldBetweenLooks = false} = {}) {
    clearPartialCards();
    const cardByKey = new Map();
    for (let i = 0; i < uniqueLooks.length; i++) {
      if (group.userData.disposed) return;
      if (yieldBetweenLooks && i > 0) {
        await new Promise(resolve => setTimeout(resolve, 0));
        if (group.userData.disposed) return;
      }
      const look = uniqueLooks[i];
      const t0 = performance.now();
      const card = await cardFor(look, group, seed0Variants.get(look.key));
      if (group.userData.disposed || !card) return;
      bakedMs += Number.isFinite(card.bakeMs) ? card.bakeMs : performance.now() - t0;
      cardByKey.set(look.key, card);
    }
    const assembleStart = performance.now();
    for (const plant of plants) {
      if (group.userData.disposed) { clearPartialCards(); return; }
      const card = cardByKey.get(plant.look.key), [w, , h] = plant.size;
      if (!card) { clearPartialCards(); return; }
      for (const angle of [0, Math.PI / 2]) {
        const geometry = new THREE.PlaneGeometry(w, h).translate(0, h / 2, 0).rotateY(angle + plant.rotation * Math.PI / 180);
        const attr = [];
        for (let i = 0; i < geometry.attributes.position.count; i++) attr.push(seasonHash(plant.key + ':card:' + angle), seasonHash('hue:' + bed.id + ':' + plant.key));
        geometry.setAttribute('seasonLeaf', new THREE.Float32BufferAttribute(attr, 2));
        const mesh = new THREE.Mesh(geometry, card.material);
        mesh.position.set(plant.at[0] - group.position.x, bedPlantBase(plan, bed, plant.at), -plant.at[1] - group.position.z);
        mesh.castShadow = mesh.receiveShadow = true; Object.assign(mesh.userData, pick(bed, plant)); cards.add(mesh);
      }
      if (low) carrier(group, plan, bed, plant, card.material.seasonLeaves, new THREE.Vector3(card.aspect, 1, card.aspect));
    }
    if (viewing) mergeStatic(cards);
    cost.cardMs = bakedMs + (performance.now() - assembleStart); ready = true;
    cardsReady(group);
  }
  const ensureCards = opts => {
    stopIdle();
    if (ready || failed) return Promise.resolve();
    if (busy) return busy;
    const inflightIdle = idleBusy;
    let run;
    run = (async () => {
      if (inflightIdle) await inflightIdle;
      if (group.userData.disposed || ready || failed) return;
      await buildCards(opts);
    })().then(() => {
      if (busy === run) busy = null;
    }, error => {
      clearPartialCards();
      if (busy === run) busy = null;
      if (!low) recordFailure(error);
      throw error;
    });
    busy = run;
    return run;
  };
  Object.defineProperty(group.userData, 'ensureBedPlantCards', {value: ensureCards});
  if (low) await ensureCards({yieldBetweenLooks: true});
  else {
    scheduleNextIdle = () => {
      if (group.userData.disposed || ready || busy || idleBusy || failed || cancelIdle || retryTimer || !cardFor) return;
      cancelIdle = scheduleIdle(() => {
        cancelIdle = null;
        if (group.userData.disposed || ready || busy || idleBusy || failed || retryTimer) return;
        if (!canPrebake()) { scheduleNextIdle(); return; }
        if (idleLookIndex < uniqueLooks.length) {
          const look = uniqueLooks[idleLookIndex];
          const t0 = performance.now();
          let step;
          const onIdleDone = card => {
            if (idleBusy === step) idleBusy = null;
            if (group.userData.disposed || !card) return;
            idleLookIndex++;
            bakedMs += Number.isFinite(card.bakeMs) ? card.bakeMs : performance.now() - t0;
            if (!busy) scheduleNextIdle();
          };
          const onIdleFail = error => {
            if (idleBusy === step) idleBusy = null;
            if (!busy) recordFailure(error);
            throw error;
          };
          let call;
          try { call = Promise.resolve(cardFor(look, group, seed0Variants.get(look.key))); }
          catch (error) { call = Promise.reject(error); }
          step = call.then(onIdleDone, onIdleFail);
          idleBusy = step;
          step.catch(() => {});
        } else {
          ensureCards().catch(() => {});
        }
      });
    };
    Object.defineProperty(group.userData, 'scheduleBedPlantCards', {value: scheduleNextIdle});
    if (!deferPrebake && cardFor) scheduleNextIdle();
    const update = group.update;
    group.update = function(camera) {
      update.call(this, camera);
      if (cards.visible && !ready) {
        high.visible = true; cards.visible = false;
        if (!failed && !busy && !retryTimer && !group.userData.disposed) {
          ensureCards().catch(() => {});
        }
      }
    };
  }
  return group;
}
