import * as THREE from 'three';
import { disposeObject } from './twin_library.js';
import { restoreWeatherBase, retainWeatherRanges } from './sky/sky_cover.js';

// Replace generated owners inside retained material batches. Base attributes in
// neighbouring ranges survive byte-for-byte; the new ranges get cold-build UVs
// and bake ownership, never stretched trim or an old lightmap allocation.
export function installOpeningPatch(model, patch, owners, {domains = null, gableOnly = null, onFireplaceModelLoaded = undefined, onLateItem = undefined} = {}) {
  const keepMaterials = new Set([...model.materials.values(), ...patch.materials.values()]);
  const patched = new Set();
  model.lamps?.take(patch.lamps, owners);
  const gableDomains = gableOnly?.size && domains ? new Set([...(domains.gableFull || []), ...(domains.gableCut || [])]) : null;
  const inGableDomain = object => {
    if (!gableDomains) return false;
    for (let node = object?.parent; node; node = node.parent) if (gableDomains.has(node)) return true;
    return false;
  };
  const objects = new Set([...owners].flatMap(key => {
    const list = model.pieces.get(key) || [];
    return gableOnly?.has(key) ? list.filter(inGableDomain) : list;
  }));
  const retainExposure = domains ? [...objects].map(object => retainWeatherRanges(object, owners)).filter(Boolean) : [];
  if (domains) for (const object of objects) restoreWeatherBase(object);
  const destinations = new Map();
  for (const key of owners) {
    const old = model.pieceBounds.get(key), fresh = patch.pieceBounds.get(key);
    if (old && fresh) destinations.set(fresh.group, old.group);
  }
  // Level containers and their local children share a name. Index the deepest
  // matching domain once, explicitly preserving that local destination.
  const domainGroups = new Map();
  if (domains) {
    const candidates = [...Object.values(model.groups.levels), ...Object.values(domains).flat()];
    const index = (g, depth) => {
      if (g.isGroup && g.name) {
        const key = JSON.stringify([g.name, g.userData.viewingWalls ?? null]);
        if (!domainGroups.has(key) || depth > domainGroups.get(key).depth) domainGroups.set(key, {group: g, depth});
      }
      for (const child of g.children) index(child, depth + 1);
    };
    for (const top of candidates) index(top, 0);
  }
  const targetGroup = group => {
    if (!group) return null;
    if (domains) {
      const match = domainGroups.get(JSON.stringify([group.name, group.userData.viewingWalls ?? null]));
      if (match) return match.group;
      if (destinations.has(group)) return destinations.get(group);
      return targetGroup(group.parent);
    }
    if (destinations.has(group)) return destinations.get(group);
    // A passage may have no frame/record before resizing it.
    const level = group.userData.levelKey;
    return model.groups.levels[level]?.children.find(g => g.userData.levelKey === level);
  };
  // Retained models register their leaf meshes, but their wrapper owns the
  // authored transform and live robot identity. Keep that subtree intact.
  const retainedRoot = (object, source) => {
    if (object.userData.snapRanges) return object;
    const group = source.pieceBounds.get(`${object.userData.buildingId}:${object.userData.pieceId}`)?.group;
    for (let root = object; root?.parent; root = root.parent) if (root.parent === group) return root;
    return object;
  };
  const additions = new Map(), loose = [];
  const patchGroups = domains
    ? new Set([...patch.pieces.values()].flat().map(o => retainedRoot(o, patch).parent))
    : new Set([...patch.pieceBounds.values()].map(r => r.group));
  // Pick boxes are placed one by one below. When a model arrives before its level is batched, its meshes
  // move into the level's batch and leave a group holding only its pick box: installing that group would
  // add a second pick box on every edit.
  const emptied = new Set();
  for (const key of owners) {
    const proxy = patch.pickObjects.get(key), parent = proxy?.parent;
    if (!parent) continue;
    proxy.removeFromParent();
    if (!parent.children.length) emptied.add(parent);
  }
  for (const group of patchGroups) {
    const destination = targetGroup(group);
    if (!destination) continue;
    for (const object of [...group.children]) {
      if (emptied.has(object)) continue;
      // Nested switchable domains (supported roofs) are visited themselves.
      // Moving their container as a loose piece would install their original
      // meshes as well as the replacement ranges copied below.
      if (domains && object.isGroup && patchGroups.has(object)) continue;
      if (object.layers.isEnabled(31)) continue;
      const ranges = object.userData.snapRanges;
      if (!ranges) { loose.push([object, destination]); continue; }
      const keys = new Set(ranges.map(r => `${r.buildingId}:${r.pieceId}`));
      const target = [...objects].find(o => o.parent === destination && o.userData.snapRanges
        && o.material === object.material && !!o.geometry.userData.bakeExcluded === !!object.geometry.userData.bakeExcluded
        && o.userData.snapRanges.some(r => keys.has(`${r.buildingId}:${r.pieceId}`)));
      if (target) {
        if (!additions.has(target)) additions.set(target, []);
        additions.get(target).push(object);
      } else loose.push([object, destination]);
    }
  }
  const removed = new Set(), disposedRoots = new Set();
  // Resolve roots before detaching any of their registered leaf meshes.
  const roots = new Map([...objects].map(o => [o, retainedRoot(o, model)]));
  for (const object of objects) {
    const geometry = object.geometry, ranges = object.userData.snapRanges;
    if (!ranges) {
      const root = roots.get(object); removed.add(object);
      if (!disposedRoots.has(root)) { root.removeFromParent(); disposeObject(root, {keepMaterials}); disposedRoots.add(root); }
      continue;
    }
    const kept = ranges.filter(r => !owners.has(`${r.buildingId}:${r.pieceId}`));
    const fresh = additions.get(object) || [];
    const chunks = [...kept.map(range => ({geometry, range})), ...fresh.flatMap(o =>
      o.userData.snapRanges.map(range => ({geometry: o.geometry, range})))];
    if (!chunks.length) { object.removeFromParent(); geometry.dispose(); continue; }
    // Most wall releases preserve strip topology. Keep the retained buffers
    // and copy only replacement ranges when their layout/counts still fit.
    // Atlas-bound buffers retain the established replacement/disposal path.
    const atlasNames = new Set(['uv2', 'uv3', 'lmRoom', 'lmSkyPage', 'lmLightPage']);
    const rangeKey = r => JSON.stringify([r.buildingId,r.pieceId,r.kind,r.parentPieceId,r.part,r.partKey,r.bakePart,r.surfaceKind]);
    const incoming = new Map();
    for (const source of fresh) for (const range of source.userData.snapRanges) {
      const key = rangeKey(range);
      if (!incoming.has(key)) incoming.set(key, []);
      incoming.get(key).push({geometry: source.geometry, range});
    }
    const replacements = ranges.map(range => owners.has(`${range.buildingId}:${range.pieceId}`)
      ? incoming.get(rangeKey(range))?.shift() : null);
    const fits = !geometry.index && !geometry.groups.length && ![...atlasNames].some(name => geometry.hasAttribute(name))
      && [...incoming.values()].every(rows => !rows.length)
      && ranges.every((range,i) => !owners.has(`${range.buildingId}:${range.pieceId}`) || replacements[i]?.range.count === range.count)
      && replacements.every(source => !source || [...new Set([...Object.keys(geometry.attributes), ...Object.keys(source.geometry.attributes)])]
        .filter(name => !atlasNames.has(name)).every(name => {
          const a = geometry.attributes[name], b = source.geometry.attributes[name];
          return a && b && !a.isInterleavedBufferAttribute && !b.isInterleavedBufferAttribute
            && !a.isFloat16BufferAttribute && !b.isFloat16BufferAttribute && a.itemSize === b.itemSize
            && a.normalized === b.normalized && a.array.constructor === b.array.constructor;
        }));
    if (fits) {
      const nextRanges = ranges.map((range,i) => replacements[i] ? {...replacements[i].range,start:range.start} : range);
      for (const name of atlasNames) geometry.deleteAttribute(name);
      for (let i = 0; i < ranges.length; i++) if (replacements[i]) {
        const {geometry: source, range} = replacements[i];
        for (const [name, attribute] of Object.entries(geometry.attributes)) {
          const size = attribute.itemSize, start = ranges[i].start * size;
          attribute.array.set(source.attributes[name].array.subarray(range.start * size, (range.start + range.count) * size), start);
          attribute.addUpdateRange(start, range.count * size); attribute.needsUpdate = true;
        }
      }
      geometry.userData.snapRanges = object.userData.snapRanges = nextRanges;
      geometry.computeBoundingBox(); geometry.computeBoundingSphere();
      patched.add(object);
      continue;
    }
    const next = new THREE.BufferGeometry(), nextRanges = [];
    // Atlas attributes are invalid after a wall recut. syncBake rebinds them;
    // position/normal/base UV and weather stay attributable to each owner.
    const names = new Set(chunks.flatMap(c => Object.keys(c.geometry.attributes)));
    for (const name of names) {
      if (['uv2', 'uv3', 'lmRoom', 'lmSkyPage', 'lmLightPage'].includes(name)) continue;
      const sample = chunks.find(c => c.geometry.attributes[name]).geometry.attributes[name];
      const storage = new sample.array.constructor(chunks.reduce((n, c) => n + c.range.count, 0) * sample.itemSize);
      const Attribute = sample.isFloat16BufferAttribute ? THREE.Float16BufferAttribute : THREE.BufferAttribute;
      const output = new Attribute(storage, sample.itemSize, sample.normalized).setUsage(sample.usage ?? sample.data?.usage ?? THREE.StaticDrawUsage);
      const values = output.array;
      let start = 0;
      for (const {geometry: source, range} of chunks) {
        const attribute = source.attributes[name];
        if (attribute && !attribute.isInterleavedBufferAttribute && !attribute.isFloat16BufferAttribute
            && !sample.isFloat16BufferAttribute && attribute.normalized === sample.normalized && attribute.itemSize === sample.itemSize
            && attribute.array.constructor === values.constructor) {
          // Copy raw storage, including normalized integers, without decoding it.
          values.set(attribute.array.subarray(range.start * sample.itemSize,
            (range.start + range.count) * sample.itemSize), start * sample.itemSize);
        } else if (attribute) {
          // Interleaved or differently encoded attributes need decoded components.
          // getX/setX (not get/setComponent) also decode and encode half floats.
          for (let i = 0; i < range.count; i++) for (let c = 0; c < sample.itemSize; c++) {
            if (c < 4) output['set' + 'XYZW'[c]](start + i, attribute['get' + 'XYZW'[c]](range.start + i));
            else output.setComponent(start + i, c, attribute.getComponent(range.start + i, c));
          }
        }
        start += range.count;
      }
      next.setAttribute(name, output);
    }
    let start = 0;
    for (const {range} of chunks) { nextRanges.push({...range, start}); start += range.count; }
    next.userData = {...geometry.userData, snapRanges: nextRanges};
    next.computeBoundingBox(); next.computeBoundingSphere();
    patched.add(object);
    object.geometry = next; object.userData.snapRanges = nextRanges;
    geometry.dispose();
  }
  for (const [object, destination] of loose) { destination.add(object); patched.add(object); }
  for (const retain of retainExposure) retain();
  // Re-index live batches, including shared ones, once all replacements exist.
  for (const key of owners) {
    if (gableOnly?.has(key) && model.pieces.has(key)) {
      const kept = model.pieces.get(key).filter(o => !inGableDomain(o));
      model.pieces.get(key).splice(0, model.pieces.get(key).length, ...kept);
    } else if (model.pieces.has(key)) model.pieces.get(key).length = 0;
    else model.pieces.set(key, []);
  }
  const live = new Set([...objects].filter(o => o.parent && !removed.has(o)));
  for (const [object] of loose) object.traverse(o => { if ((o.isMesh || o.isLine) && !o.layers.isEnabled(31)) live.add(o); });
  for (const object of live) {
    const keys = object.userData.snapRanges?.map(r => `${r.buildingId}:${r.pieceId}`)
      || [`${object.userData.buildingId}:${object.userData.pieceId}`];
    for (const key of new Set(keys)) if (owners.has(key)) model.pieces.get(key).push(object);
    if (object.userData.pieceObjectLists) {
      object.userData.pieceObjectLists.clear();
      for (const key of new Set(keys)) if (model.pieces.has(key)) object.userData.pieceObjectLists.add(model.pieces.get(key));
    }
  }
  for (const key of owners) {
    if (gableOnly?.has(key)) continue;
    const fresh = patch.pieceBounds.get(key), proxy = patch.pickObjects.get(key), oldProxy = model.pickObjects.get(key);
    if (!fresh || !proxy) {
      if (oldProxy) { oldProxy.removeFromParent(); oldProxy.geometry.dispose(); }
      model.pickObjects.delete(key);
      if (fresh) model.pieceBounds.set(key, {...fresh, group: targetGroup(fresh.group)});
      else model.pieceBounds.delete(key);
      continue;
    }
    const group = targetGroup(fresh.group);
    if (oldProxy) {
      oldProxy.geometry.dispose(); oldProxy.geometry = proxy.geometry.clone();
      Object.assign(oldProxy.userData, proxy.userData);
      for (const name of ['coverPositions', 'outlinePositions']) {
        if (proxy.userData[name]) Object.defineProperty(oldProxy.userData, name,
          {value: proxy.userData[name], writable: true, configurable: true});
        else if (name === 'coverPositions') delete oldProxy.userData[name];
      }
      if (proxy.userData.partObjects) {
        if (oldProxy.userData.partObjects) oldProxy.userData.partObjects.splice(0, oldProxy.userData.partObjects.length, ...proxy.userData.partObjects);
        else Object.defineProperty(oldProxy.userData, 'partObjects', {value: proxy.userData.partObjects});
      } else oldProxy.userData.partObjects?.splice(0);
      if (oldProxy.parent !== group) group.add(oldProxy);
    } else { group.add(proxy); model.pickObjects.set(key, proxy); }
    model.pieceBounds.set(key, {...fresh, group});
  }
  model.pieces.touch();
  // A structural porch patch also replaces the cold post-height/screen read
  // context. Its later manual post edits must target the retained live maps,
  // not the off-scene generation which the caller is about to dispose.
  for (const [id, generator] of patch.postGeometry || []) {
    if (!owners.has(`${generator.group.userData.buildingId}:${id}`)) continue;
    generator.adopt(targetGroup(generator.group), model.pieceBounds, model.pickObjects);
    model.postGeometry.set(id, generator);
  }
  if (patch.postGeometry?.screenRows) model.postGeometry.screenRows = patch.postGeometry.screenRows;
  if (model.pendingFireplaceModels) {
    for (const [key,existing] of [...model.pendingFireplaceModels]) {
      const owner=existing.ownerKey||key;
      if (!owners.has(owner)||gableOnly?.has(owner)) continue;
      if (existing) {
        existing.cancel?.();
        if (model.pendingFireplaceModels.get(key) === existing) model.pendingFireplaceModels.delete(key);
      }
    }
  }
  for (const [key, pending] of [...(patch.pendingFireplaceModels || [])]) {
    const owner=pending.ownerKey||key;
    if (!owners.has(owner) || gableOnly?.has(owner)) continue;
    const dest = targetGroup(pending.group);
    if (dest) pending.adopt(model, dest, onFireplaceModelLoaded);
    else pending.cancel?.();
  }
  // A model still loading for a replaced or deleted item may no longer be drawn; the patch's own may.
  for (const key of owners) {
    if (gableOnly?.has(key)) continue;
    model.pendingItems?.delete(key);
    patch.pendingItems?.get(key)?.adopt(model, {domains, onLateItem, install: installOpeningPatch});
    model.pendingOpenings?.get(key)?.cancel();
    patch.pendingOpenings?.get(key)?.adopt(model);
  }
  if (model.fireplaceErrors || patch.fireplaceErrors?.size) {
    model.fireplaceErrors ||= new Map();
    for (const key of owners) if (!gableOnly?.has(key)) model.fireplaceErrors.delete(key);
    for (const [key, err] of patch.fireplaceErrors || []) {
      if (owners.has(key) && !gableOnly?.has(key)) model.fireplaceErrors.set(key, err);
    }
  }
  if (model.fireplaceShedChecks || patch.fireplaceShedChecks?.size) {
    model.fireplaceShedChecks ||= new Map();
    for (const key of owners) if (!gableOnly?.has(key)) model.fireplaceShedChecks.delete(key);
    for (const [key, check] of patch.fireplaceShedChecks || []) {
      if (owners.has(key) && !gableOnly?.has(key)) model.fireplaceShedChecks.set(key, check);
    }
  }
  return patched;
}
