// Site-level lamp copies. Loaded models use metres; the site's parent uses feet.
import * as THREE from 'three';
import { loadModel, disposeObject, copyMaterialParams, modelAssetKey, modelMaterialInputs, modelMaterialKit } from './twin_library.js';
import { fixtureModelTransform } from './model_anchors.js';
import { resolveFixture } from './live/emitters.js';
import { FT } from './twin_light_math.js';

const fixturesOf = plan => Object.values(plan.light_fixtures || {}).flat()
  .filter(f => f.shape === 'model' && f.model);
const placementKey = (fixture, plan) => JSON.stringify([fixture, resolveFixture(fixture, plan).at]);
const assetInputs = (fixture, kit, tier, viewing) => JSON.stringify([fixture.model,
  modelAssetKey(fixture.model, kit), modelMaterialInputs(fixture.model, {}, kit), tier, viewing]);

// Independent from building/yard keys: an unmodelled plan changes neither.
export function fixtureModelsKey(plan, kit = {}, tier, {viewing = false} = {}) {
  return JSON.stringify(fixturesOf(plan).map(f => [f, resolveFixture(f, plan).at,
    modelAssetKey(f.model, kit), modelMaterialInputs(f.model, {}, kit), tier, viewing]));
}

const materialIdentity = ['releaseMaterialParams', 'materialId', 'materialRevision', 'materialRef', 'materialKey', 'ready'];

// Exposure belongs to a placement, never its shared asset buffers. Weather
// materials are lazy: callers that do not sample cover retain shared finishes.
const fixtureWeather = new WeakMap();
export function setFixtureWeatherOpen(root, exposure) {
  let state = fixtureWeather.get(root);
  if (!state) fixtureWeather.set(root, state = {uniform: {value: exposure}, materials: new Map(), owned: new Set()});
  state.uniform.value = exposure;
  root.userData.fixtureWeatherOpen = state.uniform;
  root.traverse(mesh => {
    const bind = source => {
      if (source.userData.fixtureWeatherOpen === state.uniform) return source;
      // Glow finishes already belong to this copy and retain their live owner.
      if (root.userData.fixtureModel && source.userData.fixtureModelGlow === root.userData.fixtureModel) {
        source.userData.fixtureWeatherOpen = state.uniform; return source;
      }
      if (state.materials.has(source)) return state.materials.get(source);
      const material = source.clone();
      material.onBeforeCompile = source.onBeforeCompile;
      material.customProgramCacheKey = source.customProgramCacheKey;
      material.userData.fixtureWeatherOpen = state.uniform;
      if (source.emissive) {
        material.emissive = source.emissive;
        Object.defineProperty(material, 'emissiveIntensity', {configurable: true,
          get: () => source.emissiveIntensity, set: value => { source.emissiveIntensity = value; }});
      }
      const stripIdentity = () => { for (const key of materialIdentity) delete material.userData[key]; };
      stripIdentity();
      let disposed = false;
      const sync = () => {
        if (disposed) return;
        copyMaterialParams(source, material); stripIdentity();
        material.dispatchEvent({type: 'materialparamschange'});
      };
      source.addEventListener('materialparamschange', sync);
      source.userData.ready?.then?.(sync, () => {});
      material.addEventListener('dispose', () => {
        disposed = true; source.removeEventListener('materialparamschange', sync);
        state.materials.delete(source); state.owned.delete(material);
      });
      state.materials.set(source, material); state.owned.add(material);
      return material;
    };
    if (mesh.material) mesh.material = Array.isArray(mesh.material) ? mesh.material.map(bind) : bind(mesh.material);
  });
}

// The loaded copy owns the buffers and backing materials. Placements share all
// of them until live emissive state or weather exposure needs a copy material.
function cloneModel(source, fixture, backing, owned) {
  const root = source.clone(true), materials = new Map();
  const glow = new Set(fixture.model_frame?.glow || []);
  root.traverse(mesh => {
    const copy = material => {
      backing.add(material);
      const key = mesh.userData.partKey || material.userData.partKey;
      // The same overridden material may serve both a glowing and a dark part.
      if (!glow.has(key)) return material;
      if (!materials.has(material)) {
        const out = !material.emissive ? new THREE.MeshStandardMaterial(Object.fromEntries(
          ['name', 'color', 'map', 'normalMap', 'alphaMap', 'opacity', 'transparent', 'alphaTest', 'side', 'vertexColors', 'depthWrite', 'depthTest']
            .filter(k => material[k] !== undefined).map(k => [k, material[k]]))) : material.clone();
        out.userData = {...material.userData};
        // Material.clone omits shader hooks used by Library surface looks.
        for (const hook of ['onBeforeCompile', 'customProgramCacheKey'])
          if (Object.hasOwn(material, hook)) out[hook] = material[hook];
        const stripIdentity = () => { for (const key of materialIdentity) delete out.userData[key]; };
        stripIdentity();
        out.userData.fixtureModelGlow = fixture.id;
        out.emissive ||= new THREE.Color(0);
        out.emissiveIntensity = 0;
        out.userData.castsShadow = false;
        let disposed = false;
        const sync = () => {
          if (disposed) return;
          copyMaterialParams(material, out); stripIdentity();
          out.roughness ??= 1; out.metalness ??= 0; out.aoMapIntensity ??= 1;
        };
        material.addEventListener('materialparamschange', sync);
        out.addEventListener('dispose', () => {
          disposed = true; material.removeEventListener('materialparamschange', sync);
        });
        material.userData.ready?.then(sync);
        materials.set(material, out); owned.add(out);
      }
      mesh.castShadow = false;
      return materials.get(material);
    };
    if (mesh.material) mesh.material = Array.isArray(mesh.material) ? mesh.material.map(copy) : copy(mesh.material);
  });
  root.name = `fixture-model:${fixture.id}`;
  root.userData.fixtureModel = fixture.id;
  return root;
}

export function buildFixtureModels(plan, kit, tier, {previous = null, viewing = false,
  load = loadModel, onFailure, materials = new Map(), modelTier = tier} = {}) {
  const group = new THREE.Group(); group.name = 'fixture-models'; group.scale.setScalar(1 / FT);
  const entries = new Map(), assets = new Map(), pendingModels = [];
  const modelKit = modelMaterialKit(kit, tier, materials, () => null);
  const remember = (entry, cache = entry.cache) => {
    for (const key of cache.keys()) if (key.startsWith(`fixture-model:${entry.id}:`)) cache.delete(key);
    for (const [i, material] of [...entry.materials].entries())
      cache.set(`fixture-model:${entry.id}:${i}`, material);
  };
  for (const fixture of fixturesOf(plan)) {
    const key = fixtureModelsKey({ ...plan, light_fixtures: {fixture: [fixture]} }, kit, modelTier, {viewing});
    const old = previous?.entries.get(fixture.id);
    if (old?.key === key && !old.failed && !old.resource.failed && old.model && !old.model.userData.disposed
      && ![...old.materials].some(m => m.userData.assetFailed)) {
      entries.set(fixture.id, old); remember(old, materials);
      assets.set(old.assetKey, old.resource); continue;
    }
    const assetKey = assetInputs(fixture, kit, modelTier, viewing);
    let resource = assets.get(assetKey) || previous?.assets.get(assetKey);
    if (!resource || resource.failed || resource.current?.disposed) {
      resource = {subscribers: new Set(), current: null, failed: false};
      const lateMaterials = new Set();
      const loadKit = { ...modelKit, modelMaterial: id => {
        const before = group.userData.disposed ? new Set(materials.values()) : null;
        const material = modelKit.modelMaterial(id);
        if (before && material && !before.has(material)) lateMaterials.add(material);
        return material;
      } };
      const publish = source => {
        if (!source) return;
        const state = resource.current?.source === source ? resource.current : {source, refs: 0, disposed: false};
        resource.current = state; resource.failed = false;
        for (const draw of resource.subscribers) draw(state);
        // Late arrival after all owners were removed still needs releasing.
        if (!state.refs) {
          const keep = new Set(materials.values());
          for (const material of lateMaterials) {
            keep.delete(material);
            for (const [k, v] of materials) if (v === material) materials.delete(k);
          }
          lateMaterials.clear();
          state.disposed = true; disposeObject(source, {keepMaterials: keep});
        } else {
          lateMaterials.clear();
        }
      };
      resource.ready = Promise.resolve().then(() => load(fixture.model, loadKit, publish, {
        tier: modelTier, editor: !viewing, onFailure: () => {
          resource.failed = true;
          for (const row of entries.values()) if (row.resource === resource) row.failed = true;
          onFailure?.();
        },
      })).then(source => {
        if (source) publish(source); else resource.failed = true;
      });
    }
    assets.set(assetKey, resource);
    const entry = {id: fixture.id, asset: fixture.model, assetKey, resource, key, model: null, materials: new Set(), failed: false, owner: group, cache: materials};
    const placement = placementKey(fixture, plan);
    entries.set(fixture.id, entry);
    const draw = state => {
      if (entry.owner.userData.disposed) { resource.subscribers.delete(draw); return; }
      if (state.disposed) return;
      const backing = new Set(), owned = new Set();
      const model = cloneModel(state.source, fixture, backing, owned);
      const transform = fixtureModelTransform(resolveFixture(fixture, plan), fixture.model_frame);
      model.position.copy(transform.position); model.quaternion.copy(transform.quaternion);
      const replaced = entry.model;
      entry.model = model; entry.failed = false; entry.materials = new Set([...backing, ...owned]);
      remember(entry); state.refs++;
      let disposed = false;
      // disposeObject delegates this subtree to its shared-resource owner.
      Object.defineProperty(model.userData, 'disposeResources', {value: ({keepMaterials}) => {
        if (disposed) return;
        disposed = true;
        // Other passes may replace a placement's buffers/materials. Release
        // those too, while source buffers and their textures remain ref-counted.
        const sourceGeometries = new Set(), sourceMaterials = new Set(), geometries = new Set();
        state.source.traverse(o => {
          if (o.geometry) sourceGeometries.add(o.geometry);
          for (const material of [].concat(o.material || [])) sourceMaterials.add(material);
        });
        const materials = new Set([...owned, ...(fixtureWeather.get(model)?.owned || [])]);
        model.traverse(o => {
          o.userData.disposed = true;
          if (o.geometry && !sourceGeometries.has(o.geometry)) geometries.add(o.geometry);
          for (const material of [].concat(o.material || []))
            if (!sourceMaterials.has(material) && !keepMaterials?.has(material)) materials.add(material);
        });
        geometries.forEach(g => g.dispose());
        materials.forEach(m => m.dispose()); // backing owns textures
        fixtureWeather.delete(model);
        if (entry.model === model) resource.subscribers.delete(draw);
        if (--state.refs === 0) {
          // Library materials also belong to the scene cache/building surfaces.
          // The scene releases them separately after all model copies are gone.
          const keep = new Set(keepMaterials);
          for (const material of backing) if (material.userData.materialId || material.userData.materialKey || material.userData.bakeMaterialId)
            keep.add(material);
          state.disposed = true; disposeObject(state.source, {keepMaterials: keep});
        }
      }});
      // A late redraw keeps the copy's sampled cover until the next weather pass.
      const exposure = replaced?.userData.fixtureWeatherOpen?.value;
      if (replaced) { replaced.removeFromParent(); disposeObject(replaced, {keepMaterials: new Set(entry.cache.values())}); }
      if (exposure !== undefined) setFixtureWeatherOpen(model, exposure);
      entry.owner.add(model);
    };
    resource.subscribers.add(draw);
    if (resource.current && !resource.current.disposed) draw(resource.current);
    pendingModels.push(resource.ready.then(() => {
      if (!entry.model) entry.failed = true;
      // Like building copies, resolve newly discovered asset metadata without
      // certifying an authored placement that changed during the asset wait.
      if (placementKey(fixture, plan) === placement) {
        entry.key = fixtureModelsKey({...plan, light_fixtures: {fixture: [fixture]}}, kit, modelTier, {viewing});
        // Model discovery can fill the manifest during this load. Subsequent
        // placements must find the same resource under its discovered inputs.
        entry.assetKey = assetInputs(fixture, kit, modelTier, viewing);
        assets.set(entry.assetKey, resource);
      }
    }));
  }
  const ready = Promise.all(pendingModels).then(async () => {
    for (const entry of entries.values()) remember(entry, materials);
    await Promise.all([...materials.values()].map(m => m.userData.ready));
  });
  return {group, entries, assets, ready, adopt() {
    for (const entry of entries.values()) {
      entry.owner = group; entry.cache = materials;
      if (entry.model) group.add(entry.model);
      remember(entry);
    }
  }};
}
