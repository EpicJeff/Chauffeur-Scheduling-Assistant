import * as THREE from 'three';

// Replace generated owners inside retained material batches. Base attributes in
// neighbouring ranges survive byte-for-byte; the new ranges get cold-build UVs
// and bake ownership, never stretched trim or an old lightmap allocation.
export function installOpeningPatch(model, patch, owners) {
  const objects = new Set([...owners].flatMap(key => model.pieces.get(key) || []));
  const destinations = new Map();
  for (const key of owners) {
    const old = model.pieceBounds.get(key), fresh = patch.pieceBounds.get(key);
    if (old && fresh) destinations.set(fresh.group, old.group);
  }
  const targetGroup = group => {
    if (destinations.has(group)) return destinations.get(group);
    // A passage may have no frame/record before resizing it.
    const level = group.userData.levelKey;
    return model.groups.levels[level]?.children.find(g => g.userData.levelKey === level);
  };
  const additions = new Map(), loose = [];
  for (const group of new Set([...patch.pieceBounds.values()].map(r => r.group))) {
    const destination = targetGroup(group);
    if (!destination) continue;
    for (const object of [...group.children]) {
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
  for (const object of objects) {
    const geometry = object.geometry, ranges = object.userData.snapRanges;
    if (!ranges) { object.removeFromParent(); geometry?.dispose(); continue; }
    const kept = ranges.filter(r => !owners.has(`${r.buildingId}:${r.pieceId}`));
    const fresh = additions.get(object) || [];
    const chunks = [...kept.map(range => ({geometry, range})), ...fresh.flatMap(o =>
      o.userData.snapRanges.map(range => ({geometry: o.geometry, range})))];
    if (!chunks.length) { object.removeFromParent(); geometry.dispose(); continue; }
    const next = new THREE.BufferGeometry(), nextRanges = [];
    // Atlas attributes are invalid after a wall recut. syncBake rebinds them;
    // position/normal/base UV and weather stay attributable to each owner.
    const names = new Set(chunks.flatMap(c => Object.keys(c.geometry.attributes)));
    for (const name of names) {
      if (['uv2', 'uv3', 'lmRoom', 'lmSkyPage', 'lmLightPage'].includes(name)) continue;
      const sample = chunks.find(c => c.geometry.attributes[name]).geometry.attributes[name];
      const values = new sample.array.constructor(chunks.reduce((n, c) => n + c.range.count, 0) * sample.itemSize);
      let start = 0;
      for (const {geometry: source, range} of chunks) {
        const attribute = source.attributes[name];
        for (let i = 0; i < range.count; i++) for (let c = 0; c < sample.itemSize; c++)
          values[(start + i) * sample.itemSize + c] = attribute ? attribute.getComponent(range.start + i, c) : 0;
        start += range.count;
      }
      next.setAttribute(name, new THREE.BufferAttribute(values, sample.itemSize, sample.normalized).setUsage(sample.usage));
    }
    let start = 0;
    for (const {range} of chunks) { nextRanges.push({...range, start}); start += range.count; }
    next.userData = {...geometry.userData, snapRanges: nextRanges};
    next.computeBoundingBox(); next.computeBoundingSphere();
    object.geometry = next; object.userData.snapRanges = nextRanges;
    geometry.dispose();
  }
  for (const [object, destination] of loose) destination.add(object);
  // Re-index live batches, including shared ones, once all replacements exist.
  for (const key of owners) {
    if (model.pieces.has(key)) model.pieces.get(key).length = 0;
    else model.pieces.set(key, []);
  }
  const live = new Set([...objects].filter(o => o.parent));
  for (const [object] of loose) object.traverse(o => { if (o.isMesh) live.add(o); });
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
    const fresh = patch.pieceBounds.get(key), proxy = patch.pickObjects.get(key), oldProxy = model.pickObjects.get(key);
    if (!fresh || !proxy) continue;
    const group = targetGroup(fresh.group);
    if (oldProxy) {
      oldProxy.geometry.dispose(); oldProxy.geometry = proxy.geometry.clone();
      Object.assign(oldProxy.userData, proxy.userData);
      if (proxy.userData.partObjects) {
        if (oldProxy.userData.partObjects) oldProxy.userData.partObjects.splice(0, oldProxy.userData.partObjects.length, ...proxy.userData.partObjects);
        else Object.defineProperty(oldProxy.userData, 'partObjects', {value: proxy.userData.partObjects});
      }
      if (oldProxy.parent !== group) group.add(oldProxy);
    } else { group.add(proxy); model.pickObjects.set(key, proxy); }
    model.pieceBounds.set(key, {...fresh, group});
  }
  model.pieces.touch();
}
