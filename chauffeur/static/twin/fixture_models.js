// Site-level lamp copies. Loaded models use metres; the site's parent uses feet.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { bakeMatrix } from './objects.js';
import { loadModel, disposeObject, copyMaterialParams, modelAssetKey, modelMaterialInputs, modelMaterialKit } from './twin_library.js';
import { fixtureModelTransform } from './model_anchors.js';
import { fixScale } from './model_parts.js';
import { resolveFixture } from './live/emitters.js';
import { FT } from './twin_light_math.js';
import { ownGlow, emissiveCopy, hostedGlowParts } from './own_glow.js';
import { viewerLooks, lookKeyInput } from './look_set.js';

const fixturesOf = plan => Object.values(plan.light_fixtures || {}).flat()
  .filter(f => f.shape === 'model' && f.model)
  .map(f => ({...f, own_glow:f.own_glow || hostedGlowParts(plan, {kind:'fixture',id:f.id})}));
const placementKey = (fixture, plan) => JSON.stringify([fixture, resolveFixture(fixture, plan).at]);
const assetInputs = (fixture, kit, tier, viewing, look) => JSON.stringify([fixture.model,
  modelAssetKey(fixture.model, kit), modelMaterialInputs(fixture.model, {}, kit), tier, viewing, ...lookKeyInput(look)]);

// Independent from building/yard keys: an unmodelled plan changes neither.
export function fixtureModelsKey(plan, kit = {}, tier, {viewing = false, looks = null, bakeSource, modelSource, hostFaces} = {}) {
  const lookSet = viewerLooks(looks, kit, tier, {viewing,bakeSource,modelSource,hostFaces});
  const entities = new Map(Object.entries(plan.light_fixtures || {}).flatMap(([entity, rows]) => rows.map(f => [f.id, entity])));
  return JSON.stringify(fixturesOf(plan).map(f => [f, resolveFixture(f, plan).at,
    modelAssetKey(f.model, kit), modelMaterialInputs(f.model, {}, kit), tier, viewing, entities.get(f.id),
    ...lookKeyInput(lookSet?.keyFor(`fixture:${f.id}`))]));
}

const materialIdentity = ['releaseMaterialParams', 'materialId', 'materialRevision', 'materialRef', 'materialKey', 'ready'];

// Exposure belongs to a placement, never its shared asset buffers. Weather
// materials are lazy: callers that do not sample cover retain shared finishes.
const fixtureWeather = new WeakMap();
const batchWeather = new WeakMap();
const glowBacking = new WeakMap();
const lodObservers = new WeakMap();
export function setFixtureWeatherOpen(root, exposure) {
  if (batchWeather.has(root)) {
    root.userData.fixtureWeatherOpen ||= {value: exposure};
    root.userData.fixtureWeatherOpen.value = exposure;
    for (const bindings of batchWeather.get(root).values()) for (const {geometry, start, count} of bindings) {
      const attr = geometry.attributes.weatherOpen;
      attr.array.fill(exposure, start, start + count); attr.needsUpdate = true;
    }
    return;
  }
  let state = fixtureWeather.get(root);
  if (!state) fixtureWeather.set(root, state = {uniform: {value: exposure}, materials: new Map(), owned: new Set()});
  state.uniform.value = exposure;
  root.userData.fixtureWeatherOpen = state.uniform;
  root.traverse(mesh => {
    const bind = source => {
      if (source.userData.fixtureWeatherOpen === state.uniform) return source;
      // Glow finishes already belong to this copy and retain their live owner.
      const id = root.userData.fixtureModel, glow = source.userData.fixtureModelGlow;
      if (id && (glow === id || String(glow).startsWith(id + '#') || glowBacking.has(source))) {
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
  const own = new Map([
    ...(fixture.model_frame?.anchors || []).filter(a => a.kind === 'light' && a.shape === 'area' && a.glow_part)
      .map(a => [a.glow_part, `${fixture.id}#${a.id}`]),
    ...(fixture.own_glow || []).map(g => [g.part,g.emitter]),
  ]);
  root.traverse(mesh => {
    const copy = material => {
      backing.add(material);
      const key = mesh.userData.partKey || material.userData.partKey;
      // The same overridden material may serve both a glowing and a dark part.
      if (!glow.has(key) && !own.has(key)) return material;
      const binding = own.get(key) || fixture.id;
      const materialKey = `${material.uuid}:${own.has(key) ? binding : ''}`;
      if (!materials.has(materialKey)) {
        const out = emissiveCopy(material);
        out.userData = {...material.userData};
        // Material.clone omits shader hooks used by Library surface looks.
        for (const hook of ['onBeforeCompile', 'customProgramCacheKey'])
          if (Object.hasOwn(material, hook)) out[hook] = material[hook];
        const stripIdentity = () => { for (const key of materialIdentity) delete out.userData[key]; };
        stripIdentity();
        out.userData.fixtureModelGlow = binding;
        if (own.has(key)) ownGlow(out);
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
        material.userData.ready?.then(sync, () => {});
        glowBacking.set(out, material);
        materials.set(materialKey, out); owned.add(out);
      }
      mesh.castShadow = false;
      return materials.get(materialKey);
    };
    if (mesh.material) mesh.material = Array.isArray(mesh.material) ? mesh.material.map(copy) : copy(mesh.material);
  });
  if(fixture.model_frame?.cord&&fixture.pendant_drop_ft!=null){
    const top=fixture.model_frame.anchors.find(a=>a.kind==='mount').at[1],{bottom:cordBottom,top:cordTop}=fixture.model_frame.cord;
    const delta=fixture.pendant_drop_ft*FT/fixScale(fixture.model_frame?.fix,fixture.model_frame?.size)-top;
    root.traverse(mesh=>{
      if(!mesh.isMesh||!mesh.geometry?.attributes.position||mesh.userData.partKey==='Diffuser'||mesh.material?.userData.partKey==='Diffuser')return;
      mesh.geometry=mesh.geometry.clone();
      const position=mesh.geometry.attributes.position;
      for(let i=0;i<position.count;i++){
        const y=position.getY(i),fraction=Math.max(0,Math.min(1,(y-cordBottom)/(cordTop-cordBottom)));
        position.setY(i,y+delta*fraction);
      }
      position.needsUpdate=true;mesh.geometry.computeVertexNormals();
      mesh.geometry.computeBoundingBox();mesh.geometry.computeBoundingSphere();
    });
  }
  root.name = `fixture-model:${fixture.id}`;
  root.userData.fixtureModel = fixture.id;
  return root;
}

// Bake sources stay on a CPU-only layer. Pick shells share those buffers; only
// the asset batches draw. Neither kind of proxy enters mergeStatic/brick collect.
export const SOURCE_LAYER = 30;
const PICK_LAYER = 31;

function canBatch(source) {
  let supported = true, triangles = 0;
  source.traverse(node => {
    if (node.isSkinnedMesh || node.isInstancedMesh || Object.keys(node.geometry?.morphAttributes || {}).length) supported = false;
  });
  const count = node => {
    if (node.isMesh) {
      const g = node.geometry;
      triangles += Math.max(0, Math.min(g.index?.count ?? g.attributes.position?.count ?? 0,
        g.drawRange.start + g.drawRange.count) - g.drawRange.start) / 3;
    }
    // The full-detail level determines the cost, without counting its LODs twice.
    for (const child of node.isLOD ? [node.levels[0]?.object].filter(Boolean) : node.children) count(child);
  };
  count(source);
  return supported && triangles <= 10000;
}
function batchGeometry(mesh, matrix, start, count) {
  const source = mesh.geometry, index = source.index;
  const geometry = new THREE.BufferGeometry();
  const layout = {position:3, normal:3, uv:2,
    ...Object.fromEntries(Object.entries(source.attributes).filter(([name]) => !['weatherOpen','mvBrick'].includes(name)).map(([name, attr]) => [name,attr.itemSize]))};
  for (const [name, size] of Object.entries(layout)) {
    const attr = source.attributes[name];
    const data = new Float32Array(count * size);
    if (attr) for (let i = 0; i < count; i++) for (let c = 0; c < size; c++)
      data[i * size + c] = attr.getComponent(index ? index.getX(start + i) : start + i, c);
    geometry.setAttribute(name, new THREE.Float32BufferAttribute(data, size));
  }
  if (!source.attributes.normal) geometry.computeVertexNormals();
  geometry.setAttribute('weatherOpen', new THREE.Float32BufferAttribute(new Float32Array(count).fill(1), 1));
  return bakeMatrix(geometry, matrix);
}

function fixtureData(entry) {
  return {kind:'light_fixture', visibilityKind:'fixture', fixtureModel:entry.id,
    fixtureId:entry.id, pieceId:`fixture:${entry.id}`, entity_id:entry.entity,
    building:entry.fixture.building, level:entry.fixture.level};
}

// The ray's face is in the batch's non-indexed buffer. Return the editor's
// fixture identity, never the batch's first owner or its bake copy id.
export function fixtureModelHit(hit) {
  const object = hit?.object;
  if (!object || object.layers.isEnabled(PICK_LAYER) || object.layers.isEnabled(SOURCE_LAYER)) return null;
  if (!object.userData.fixtureModelBatch) {
    for (let owner = object; owner; owner = owner.parent) if (owner.userData.fixtureModel && owner.userData.fixtureId)
      return {...owner.userData, pieceId:owner.userData.fixtureId};
    return null;
  }
  if (hit.faceIndex == null) return null;
  const vertex = hit.faceIndex * 3;
  const range = hit.object.userData.snapRanges?.find(r => vertex >= r.start && vertex < r.start + r.count);
  return range ? {...range, pieceId:range.fixtureId} : null;
}

function prepareSource(model, entry, batched) {
  Object.assign(model.userData, {kind:'light_fixture', visibilityKind:'fixture', fixtureId:entry.id,
    entity_id:entry.entity, building:entry.fixture.building, level:entry.fixture.level});
  const picks = [];
  model.traverse(mesh => {
    if (!mesh.isMesh) return;
    mesh.layers.set(batched ? SOURCE_LAYER : 0);
    const pick = new THREE.Mesh(mesh.geometry, mesh.material);
    pick.layers.set(PICK_LAYER);
    // Pick metadata uses the editor id; bake ranges use fixture:<id>.
    Object.assign(pick.userData, fixtureData(entry), {pieceId:entry.id, fixtureModel:undefined});
    picks.push([mesh, pick]);
  });
  for (const [mesh, pick] of picks) mesh.add(pick);
  if (batched) batchWeather.set(model, new Map());
}

function buildAssetBatch(rows, owner) {
  const root = new THREE.Group(), buckets = new Map(), bindings = new Map();
  root.name = 'fixture-model-batch'; root.userData.fixtureModelBatch = true;
  const owned = new Set(), lodBindings = new Map(), rangeBindings = new Map(), meshStates = new Map();
  const shown = node => {
    for (let p = node; p && p !== owner && p.name !== 'fixture-models'; p = p.parent) if (!p.visible) return false;
    return true;
  };
  const syncRange = b => {
    const visible = b.pieceVisible && shown(b.model) && b.authoredVisible && b.lods.every(l => l.object.visible);
    if (visible === b.visible) return;
    b.visible = visible;
    const attr = b.geometry.attributes.position, offset = b.start * 3;
    if (visible) attr.array.set(b.positions, offset);
    else for (let i = b.start; i < b.start + b.count; i++) attr.array.set(b.positions.subarray(0,3), i * 3);
    attr.addUpdateRange(offset, b.count * 3); attr.needsUpdate = true;
    const state = meshStates.get(b.mesh);
    state.active += visible ? 1 : -1;
    b.mesh.visible = state.active > 0;
  };
  for (const entry of rows) {
    const model = entry.model; bindings.set(model, []);
    const visit = (node, matrix, domain = [], lods = [], visible = true, inherited = {}) => {
      if (node.layers.isEnabled(PICK_LAYER)) return;
      if (node.matrixAutoUpdate) node.updateMatrix();
      matrix = matrix.clone().multiply(node.matrix);
      const data = {...inherited, ...node.userData};
      // The placement root can be hidden by editor visibility at rebuild time;
      // syncRange owns that transient state, rather than authored part visibility.
      const nodeVisible = node === model || node.visible || lods.some(l => l.object === node);
      // Preserve every authored visibility/level domain, without the copy id.
      const visibility = Object.fromEntries(Object.entries(data).filter(([key]) => /level|viewing|visibility|ghost|pendingImport|heavyStandIn|modelTier/i.test(key)));
      if (node.isMesh && node.geometry?.attributes.position) {
        const g = node.geometry, total = g.index?.count || g.attributes.position.count;
        const parts = Array.isArray(node.material) ? g.groups : [{start:0, count:total, materialIndex:0}];
        for (const part of parts) {
          const material = Array.isArray(node.material) ? node.material[part.materialIndex] : node.material;
          if (!material) continue;
          const start = Math.max(part.start, g.drawRange.start), count = Math.min(part.start + part.count, g.drawRange.start + g.drawRange.count, total) - start;
          if (!(count > 0)) continue;
          const backing = glowBacking.get(material) || material, glow = !!material.userData.fixtureModelGlow;
          const geometry = batchGeometry(node, matrix, start, count);
          const key = JSON.stringify([backing.uuid, glow ? entry.entity || `fixture:${entry.id}` : null,
            // Same-anchor screens on one entity can batch, as old lamp glow
            // does. A separately hosted area keeps its own emitter owner.
            material.userData.ownGlow ? material.userData.fixtureModelGlow.startsWith(`${entry.id}#`)
              ? material.userData.fixtureModelGlow.slice(entry.id.length) : material.userData.fixtureModelGlow : null,
            // A zero-share fixture stays dark on the same switch. Its live
            // emissive state differs, so it cannot share that glow material.
            glow ? entry.fixture.share === 0 : null,
            domain, !!g.userData.bakeExcluded, node.castShadow, node.receiveShadow, visible && nodeVisible, visibility,
            Object.entries(geometry.attributes).map(([name, attr]) => [name,attr.itemSize])]);
          if (!buckets.has(key)) buckets.set(key, []);
          buckets.get(key).push({entry, node, geometry, backing, material, glow, lods, visible:visible && nodeVisible, visibility});
        }
      }
      for (const child of node.children) {
        const level = node.isLOD ? node.levels.findIndex(l => l.object === child) : -1;
        visit(child, matrix, level < 0 ? domain : [...domain,level], level < 0 ? lods : [...lods,{lod:node, object:child}],
          visible && nodeVisible, data);
      }
    };
    visit(model, new THREE.Matrix4());
  }
  for (const parts of buckets.values()) {
    const first = parts[0], geometry = mergeGeometries(parts.map(p => p.geometry));
    let material = first.backing;
    if (first.glow) {
      // Reuse the existing finish/live ownership rules, independently of any
      // one source copy's lifetime.
      const source = new THREE.Group(), mesh = new THREE.Mesh(new THREE.BufferGeometry(), first.backing);
      mesh.userData.partKey = 'glow'; source.add(mesh);
      const own = first.material.userData.ownGlow ? first.material : null;
      const clone = cloneModel(source, {id:first.entry.id, model_frame:{glow:own ? [] : ['glow']},
        own_glow:own ? [{part:'glow',emitter:own.userData.fixtureModelGlow}] : []}, new Set(), owned);
      material = clone.children[0].material; mesh.geometry.dispose();
      material.userData.fixtureModelGlowIds = [...new Set(parts.map(p => own ? p.material.userData.fixtureModelGlow : p.entry.id))];
    }
    geometry.userData.bakeExcluded = !!first.node.geometry.userData.bakeExcluded;
    const mesh = new THREE.Mesh(geometry, material), ranges = [];
    geometry.computeBoundingBox(); geometry.computeBoundingSphere();
    Object.assign(mesh.userData, first.visibility, {merged:true, fixtureModelBatch:true, snapRanges:ranges});
    geometry.userData.snapRanges = ranges;
    mesh.visible = first.visible;
    mesh.castShadow = !first.glow && first.node.castShadow; mesh.receiveShadow = first.node.receiveShadow;
    meshStates.set(mesh, {active:parts.length});
    let start = 0;
    for (const part of parts) {
      const count = part.geometry.attributes.position.count;
      part.geometry.computeBoundingBox();
      const box = part.geometry.boundingBox;
      const range = {...fixtureData(part.entry), partKey:part.node.userData.partKey || part.backing.userData.partKey,
        fixtureModelBounds:[...box.min.toArray(), ...box.max.toArray()], start, count};
      ranges.push(range);
      bindings.get(part.entry.model).push({geometry, start, count});
      const binding = {geometry, mesh, model:part.entry.model, start, count, lods:part.lods,
        authoredVisible:part.visible, pieceVisible:true, visible:true,
        positions:geometry.attributes.position.array.slice(start * 3, (start + count) * 3)};
      rangeBindings.set(range, binding);
      for (const {lod} of part.lods) {
        if (!lodBindings.has(lod)) lodBindings.set(lod, new Set());
        lodBindings.get(lod).add(binding);
      }
      geometry.attributes.weatherOpen.array.fill(part.entry.model.userData.fixtureWeatherOpen?.value ?? 1, start, start + count);
      start += count;
      part.geometry.dispose();
    }
    // Visibility delegates fixture ranges here so only this owner writes their
    // positions. Restoring visibility always evaluates the current LOD.
    Object.defineProperty(mesh.userData, 'setRangeVisibility', {value:(range, visible) => {
      const binding = rangeBindings.get(range);
      if (!binding) return;
      binding.pieceVisible = visible; syncRange(binding);
    }});
    Object.defineProperty(mesh.userData, 'readUnmaskedPosition', {value:(vertex, target) => {
      let low = 0, high = ranges.length;
      while (low < high) {
        const mid = (low + high) >>> 1;
        const range = ranges[mid];
        if (vertex < range.start) high = mid;
        else if (vertex >= range.start + range.count) low = mid + 1;
        else {
          const binding = rangeBindings.get(range);
          if (!binding.authoredVisible || !binding.lods.every(l => l.object.visible)) return false;
          target.fromArray(binding.positions, (vertex - range.start) * 3);
          return true;
        }
      }
      return false;
    }});
    root.add(mesh);
  }
  // Three updates each source LOD before traversing these batches. Collapse
  // inactive ranges to degenerate triangles, retaining identity/brick buffers.
  const listeners = new Map();
  for (const [lod, bindings] of lodBindings) {
    // New LODs start with every child visible. Seed the level before the first
    // shadow render, which precedes Three's camera-based LOD update.
    lod.levels.forEach((level,i) => {level.object.visible = i === lod.getCurrentLevel();});
    const syncLods = () => {for (const binding of bindings) syncRange(binding);};
    listeners.set(lod, syncLods);
    let state = lodObservers.get(lod);
    if (!state) {
      state = {update:lod.update, listeners:new Set()}; lodObservers.set(lod, state);
      lod.update = function(camera) {state.update.call(this, camera); for (const sync of state.listeners) sync();};
    }
    state.listeners.add(syncLods);
  }
  let disposed = false;
  Object.defineProperty(root.userData, 'disposeResources', {value:() => {
    if (disposed) return; disposed = true; root.userData.disposed = true;
    for (const model of bindings.keys()) batchWeather.get(model)?.delete(root);
    for (const [lod, syncLods] of listeners) {
      const state = lodObservers.get(lod); state.listeners.delete(syncLods);
      if (!state.listeners.size) {lod.update = state.update; lodObservers.delete(lod);}
    }
    root.traverse(o => {o.userData.disposed = true; if (o.geometry) o.geometry.dispose();});
    owned.forEach(m => m.dispose());
  }});
  for (const [model, ranges] of bindings) batchWeather.get(model).set(root, ranges);
  for (const binding of rangeBindings.values()) syncRange(binding);
  // The first GPU upload sends the whole buffer and leaves updateRanges intact.
  for (const mesh of meshStates.keys()) mesh.geometry.attributes.position.clearUpdateRanges();
  return root;
}

export function buildFixtureModels(plan, kit, tier, {previous = null, viewing = false,
  load = loadModel, onFailure, materials = new Map(), modelTier = tier, looks = null, bakeSource, modelSource, hostFaces, sourceModels = true} = {}) {
  const lookSet = modelTier === 'low' ? viewerLooks(looks, kit, tier, {viewing,bakeSource,modelSource,hostFaces}) : null;
  const group = new THREE.Group(); group.name = 'fixture-models'; group.scale.setScalar(1 / FT);
  const entries = new Map(), assets = new Map(), pendingModels = [];
  const batches = new Map(), queued = new Set();
  const changed = () => {
    let scene = group; while (scene.parent) scene = scene.parent;
    scene.dispatchEvent({type:'twinfixturemodelsrebuilt'});
  };
  const rebuild = resource => {
    if (group.userData.disposed) return;
    const rows = [...entries.values()].filter(e => e.resource === resource && e.batched && e.model && !e.model.userData.disposed);
    const old = batches.get(resource);
    // A retained asset batch changes ownership only when the next scene adopts.
    if (old?.rows.length === rows.length && rows.every((e,i) => e.model === old.rows[i])) return;
    if (old?.root.parent === group) { old.root.removeFromParent(); disposeObject(old.root); }
    if (!rows.length) { batches.delete(resource); changed(); return; }
    const root = buildAssetBatch(rows, group); group.add(root);
    batches.set(resource, {root, rows:rows.map(e => e.model)});
    changed();
  };
  const schedule = resource => {
    if (queued.has(resource)) return;
    queued.add(resource);
    queueMicrotask(() => {queued.delete(resource); rebuild(resource);});
  };
  Object.defineProperty(group.userData, 'rebuildFixtureAsset', {value:schedule});
  const entities = new Map(Object.entries(plan.light_fixtures || {}).flatMap(([entity, rows]) => rows.map(f => [f.id,entity])));
  const entryKey = fixture => fixtureModelsKey({...plan, light_fixtures:{[entities.get(fixture.id) || '']:[fixture]}}, kit, modelTier, {viewing, looks:lookSet});
  const modelKit = modelMaterialKit(kit, tier, materials, () => null);
  const remember = (entry, cache = entry.cache) => {
    for (const key of cache.keys()) if (key.startsWith(`fixture-model:${entry.id}:`)) cache.delete(key);
    for (const [i, material] of [...entry.materials].entries())
      cache.set(`fixture-model:${entry.id}:${i}`, material);
  };
  for (const fixture of sourceModels ? fixturesOf(plan) : []) {
    const look = lookSet?.keyFor(`fixture:${fixture.id}`);
    const key = entryKey(fixture);
    const old = previous?.entries.get(fixture.id);
    if (old?.key === key && !old.failed && !old.resource.failed && old.model && !old.model.userData.disposed
      && ![...old.materials].some(m => m.userData.assetFailed)) {
      entries.set(fixture.id, old); remember(old, materials);
      assets.set(old.assetKey, old.resource); continue;
    }
    const assetKey = assetInputs(fixture, kit, modelTier, viewing, look);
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
        tier: modelTier, editor: !viewing, look, onFailure: () => {
          resource.failed = true;
          for (const row of entries.values()) if (row.resource === resource) row.failed = true;
          onFailure?.();
        },
      })).then(source => {
        if (source) publish(source); else resource.failed = true;
      });
    }
    assets.set(assetKey, resource);
    const entry = {id: fixture.id, fixture, entity:entities.get(fixture.id), asset: fixture.model, assetKey, resource, key, model: null, materials: new Set(), failed: false, owner: group, cache: materials};
    const placement = placementKey(fixture, plan);
    entries.set(fixture.id, entry);
    const draw = state => {
      if (entry.owner.userData.disposed) { resource.subscribers.delete(draw); return; }
      if (state.disposed) return;
      const backing = new Set(), owned = new Set();
      const model = cloneModel(state.source, fixture, backing, owned);
      const transform = fixtureModelTransform(resolveFixture(fixture, plan), fixture.model_frame);
      model.position.copy(transform.position); model.quaternion.copy(transform.quaternion);
      model.scale.multiply(new THREE.Vector3(...transform.scale));
      entry.batched = canBatch(state.source);
      prepareSource(model, entry, entry.batched);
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
        entry.owner.userData.rebuildFixtureAsset?.(resource);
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
      entry.owner.userData.rebuildFixtureAsset?.(resource);
    };
    resource.subscribers.add(draw);
    if (resource.current && !resource.current.disposed) draw(resource.current);
    pendingModels.push(resource.ready.then(() => {
      if (!entry.model) entry.failed = true;
      // Like building copies, resolve newly discovered asset metadata without
      // certifying an authored placement that changed during the asset wait.
      if (placementKey(fixture, plan) === placement) {
        entry.key = entryKey(fixture);
        // Model discovery can fill the manifest during this load. Subsequent
        // placements must find the same resource under its discovered inputs.
        entry.assetKey = assetInputs(fixture, kit, modelTier, viewing, look);
        assets.set(entry.assetKey, resource);
      }
    }));
  }
  for (const resource of new Set(assets.values())) {
    const old = previous?.batches?.get(resource), rows = [...entries.values()].filter(e => e.resource === resource && e.batched && e.model && !e.model.userData.disposed);
    if (old && old.rows.length === rows.length && rows.every((e,i) => e.model === old.rows[i])) batches.set(resource, old);
    else rebuild(resource);
  }
  const ready = Promise.all(pendingModels).then(async () => {
    for (const resource of new Set(assets.values())) rebuild(resource);
    for (const entry of entries.values()) remember(entry, materials);
    await Promise.all([...materials.values()].map(m => m.userData.ready));
  });
  return {group, entries, assets, batches, ready, adopt() {
    for (const entry of entries.values()) {
      entry.owner = group; entry.cache = materials;
      if (entry.model) group.add(entry.model);
      remember(entry);
    }
    for (const batch of batches.values()) group.add(batch.root);
  }};
}
