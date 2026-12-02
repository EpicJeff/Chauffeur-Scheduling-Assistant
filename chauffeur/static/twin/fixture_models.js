// Site-level lamp copies. Loaded models use metres; the site's parent uses feet.
import * as THREE from 'three';
import { loadModel, disposeObject, modelAssetKey, modelMaterialInputs, modelMaterialKit } from './twin_library.js';
import { fixtureModelTransform } from './model_anchors.js';
import { resolveFixture } from './live/emitters.js';
import { FT } from './twin_light_math.js';

const fixturesOf = plan => Object.values(plan.light_fixtures || {}).flat()
  .filter(f => f.shape === 'model' && f.model);
const placementKey = (fixture, plan) => JSON.stringify([fixture, resolveFixture(fixture, plan).at]);

// Independent from building/yard keys: an unmodelled plan changes neither.
export function fixtureModelsKey(plan, kit = {}, tier, {viewing = false} = {}) {
  return JSON.stringify(fixturesOf(plan).map(f => [f, resolveFixture(f, plan).at,
    modelAssetKey(f.model, kit), modelMaterialInputs(f.model, {}, kit), tier, viewing]));
}

// Copies own their buffers, materials and textures, like loadModel's copy frame.
// A retained neighbour must survive disposal of a replaced fixture.
function cloneModel(source, fixture) {
  const root = source.clone(true), geometries = new Map(), materials = new Map(), textures = new Map();
  const glow = new Set(fixture.model_frame?.glow || []);
  root.traverse(mesh => {
    if (mesh.geometry) {
      if (!geometries.has(mesh.geometry)) geometries.set(mesh.geometry, mesh.geometry.clone());
      mesh.geometry = geometries.get(mesh.geometry);
    }
    const copy = material => {
      const key = mesh.userData.partKey || material.userData.partKey;
      // The same overridden material may serve both a glowing and a dark part.
      const tagged = glow.has(key), cacheKey = `${material.uuid}:${tagged}`;
      if (!materials.has(cacheKey)) {
        const out = tagged && !material.emissive ? new THREE.MeshStandardMaterial(Object.fromEntries(
          ['name', 'color', 'map', 'normalMap', 'alphaMap', 'opacity', 'transparent', 'alphaTest', 'side', 'vertexColors']
            .filter(k => material[k] !== undefined).map(k => [k, material[k]]))) : material.clone();
        out.userData = {...material.userData};
        // Material.clone omits shader hooks used by Library surface looks.
        for (const hook of ['onBeforeCompile', 'customProgramCacheKey'])
          if (Object.hasOwn(material, hook)) out[hook] = material[hook];
        for (const [name, texture] of Object.entries(out)) if (texture?.isTexture) {
          if (!textures.has(texture)) textures.set(texture, texture.clone());
          out[name] = textures.get(texture);
        }
        if (tagged) {
          out.userData.fixtureModelGlow = fixture.id;
          out.emissive ||= new THREE.Color(0);
          out.emissiveIntensity = 0;
          out.userData.castsShadow = false;
        }
        materials.set(cacheKey, out);
      }
      if (tagged) mesh.castShadow = false;
      return materials.get(cacheKey);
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
  const entries = new Map(), loads = new Map(), late = new Map(), pendingModels = [];
  const modelKit = modelMaterialKit(kit, tier, materials, () => null);
  const remember = entry => {
    for (const [i, material] of [...entry.materials].entries())
      materials.set(`fixture-model:${entry.id}:${i}`, material);
  };
  for (const fixture of fixturesOf(plan)) {
    const key = fixtureModelsKey({ ...plan, light_fixtures: {fixture: [fixture]} }, kit, modelTier, {viewing});
    const old = previous?.entries.get(fixture.id);
    if (old?.key === key && !old.failed && old.model && ![...old.materials].some(m => m.userData.assetFailed)) {
      entries.set(fixture.id, old); remember(old); continue;
    }
    const entry = {id: fixture.id, asset: fixture.model, key, model: null, materials: new Set(), failed: false, owner: group, cache: materials};
    const placement = placementKey(fixture, plan);
    entries.set(fixture.id, entry);
    const draw = source => {
      if (entry.owner.userData.disposed || !source) return;
      const model = cloneModel(source, fixture);
      const transform = fixtureModelTransform(resolveFixture(fixture, plan), fixture.model_frame);
      model.position.copy(transform.position); model.quaternion.copy(transform.quaternion);
      if (entry.model) { entry.model.removeFromParent(); disposeObject(entry.model); }
      entry.model = model; entry.failed = false; entry.materials.clear();
      model.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) entry.materials.add(m); });
      for (const [i, material] of [...entry.materials].entries()) entry.cache.set(`fixture-model:${entry.id}:${i}`, material);
      entry.owner.add(model);
    };
    const asset = fixture.model;
    if (!loads.has(asset)) {
      late.set(asset, []);
      loads.set(asset, load(asset, modelKit, source => {
        for (const update of late.get(asset)) update(source);
        if (source) disposeObject(source, {keepMaterials: new Set(materials.values())});
      }, {tier: modelTier, editor: !viewing, onFailure: () => {
        for (const row of entries.values()) if (row.asset === asset) row.failed = true;
        onFailure?.();
      }}));
    }
    late.get(asset).push(draw);
    pendingModels.push(Promise.resolve(loads.get(asset)).then(source => {
      if (!source) entry.failed = true;
      draw(source);
      // Like building copies, resolve newly discovered asset metadata without
      // certifying an authored placement that changed during the asset wait.
      if (placementKey(fixture, plan) === placement)
        entry.key = fixtureModelsKey({...plan, light_fixtures: {fixture: [fixture]}}, kit, modelTier, {viewing});
    }));
  }
  const ready = Promise.all(pendingModels).then(async () => {
    for (const source of await Promise.all(loads.values())) if (source) disposeObject(source, {keepMaterials: new Set(materials.values())});
    for (const entry of entries.values()) remember(entry);
    await Promise.all([...materials.values()].map(m => m.userData.ready));
  });
  return {group, entries, ready, adopt() {
    for (const entry of entries.values()) {
      entry.owner = group; entry.cache = materials;
      if (entry.model) group.add(entry.model);
      remember(entry);
    }
  }};
}
