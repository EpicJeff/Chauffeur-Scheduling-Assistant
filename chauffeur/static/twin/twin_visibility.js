import { Matrix4 } from 'three';

// Keep the editor's existing selection vocabulary; layers use these domains.
const KIND_ALIASES = { tree: 'planting', plants: 'planting', terraces: 'pad',
  retaining_wall: 'pad', beds: 'bed', edges: 'edge', light: 'fixture', light_fixture: 'fixture', effect_fixture: 'effect', floor: 'room',
  porch: 'room', porch_post: 'room', porch_stair: 'room', porch_door: 'room', porch_fireplace: 'room', room_fireplace: 'room', run: 'room', porch_side: 'room', solar_zone: 'roof', dormer: 'roof', spa: 'pool', pool_step: 'pool',
  pool_ledge: 'pool', ledge: 'pool', steps: 'pool', yard_rooms: 'yard_room' };
export const visibilityKind = kind => KIND_ALIASES[kind] || kind;

// No materials or shader hooks. Backups belong to the current buffers, never
// the plan: restore before a deform, then take fresh backups of the result.
export function createPieceVisibility({levelRoot = null} = {}) {
  let ids = new Set(), kinds = new Set(), levels = null;
  let currentRoot = null;
  let seen = new WeakMap();
  const ownerFields = ['pieceId', 'id', 'fixtureId', 'kind', 'visibilityKind', 'parentPieceId', 'buildingId', 'building', 'levelId', 'levelKey'];
  const positions = new Map(), instances = new Map(), objects = new Map(), geometries = new Map();
  const maskWrites = new WeakMap();
  function uploadMask(attribute) {
    attribute.needsUpdate = true;
    const buffer = attribute.data ?? attribute;
    maskWrites.set(buffer, (maskWrites.get(buffer) ?? 0) + 1);
  }
  const ownedRanges = new Map(), hiddenPadHooks = new Set();
  let pendingHiddenPads = null;
  const hidden = data => ids.has(data.pieceId ?? data.id) || ids.has(data.fixtureId) || ids.has(data.parentPieceId) || ids.has(data.buildingId ?? data.building)
    || kinds.has(visibilityKind(data.visibilityKind ?? data.kind))
    || data.kind !== 'roof' && (ids.has(data.levelId) || ids.has(data.levelKey?.split(':').at(-1))
      || levels !== null && data.levelKey && !levels.has(data.levelKey));
  // Level groups already hide their contents. Only room-owned ceiling ranges
  // outside them (in roof batches) need buffer masks for a level-only change.
  const maskRoot = root => !ids.size && !kinds.size && levelRoot ? levelRoot() : root;
  function walk(object) {
    const data = object.userData;
    if (object.isGroup && data.levelKey && hidden(data)) {
      object.traverse(child => {
        if (child.isMesh || child.isSprite || child.isLight || child.isLine) suppress(child);
      });
      return;
    }
    const ranges = data.snapRanges ?? object.geometry?.userData.snapRanges;
    // Shells and unowned helpers cannot change under a level-only mask. Avoid
    // recording their geometry/owner snapshots, but still inspect children.
    if (ids.size || kinds.size || data.levelKey || data.instances || data.instancePiece
        || ranges?.some(range => range.levelKey)) visit(object);
    for (const child of object.children) walk(child);
  }
  function restore({ keepHiddenPads = false } = {}) {
    for (const [attribute, ranges] of positions) {
      for (const { start, values } of ranges) attribute.array.set(values, start);
      uploadMask(attribute);
    }
    for (const [mesh, rows] of instances) {
      for (const [index, matrix] of rows) mesh.setMatrixAt(index, matrix);
      mesh.instanceMatrix.needsUpdate = true;
    }
    for (const [object, value] of objects) {
      if (object.isLight) object.intensity = value;
      else object.visible = value;
    }
    for (const [object, ranges] of ownedRanges) if (!object.userData?.disposed) for (const range of ranges) object.userData.setRangeVisibility(range, true);
    // A rebuild may replace the recorded batch before the next frame enforces
    // visibility. Re-sync its current ranges after restoring source objects.
    currentRoot?.traverse(object => {
      if (object.userData.setRangeVisibility && !object.userData.disposed) for (const range of object.userData.snapRanges || [])
        object.userData.setRangeVisibility(range, true);
    });
    for (const [object, original] of geometries) { object.geometry.dispose(); object.geometry = original; }
    if (!keepHiddenPads) {
      for (const object of hiddenPadHooks) if (!object.userData?.disposed) object.userData.setHiddenPads([]);
      hiddenPadHooks.clear();
    }
    positions.clear(); instances.clear(); objects.clear();
    geometries.clear();
    ownedRanges.clear();
    currentRoot = null;
    seen = new WeakMap();
  }
  function suppress(object) {
    // Removing a light from the render list changes NUM_*_LIGHTS and compiles
    // a new program. Zero its contribution while retaining the light count.
    if (objects.has(object)) return;
    objects.set(object, object.isLight ? object.intensity : object.visible);
    if (object.isLight) object.intensity = 0;
    else object.visible = false;
  }
  function enforce(root) {
    // Optional imports and editor marker layers can arrive after rebuild.
    if (root && (ids.size || kinds.size || levels !== null)) { currentRoot = maskRoot(root); if (currentRoot) walk(currentRoot); }
    // Effect poses and editor marker draws own visible on every frame.
    for (const object of objects.keys()) {
      if (object.isLight) object.intensity = 0;
      else object.visible = false;
    }
  }
  function positionReader(object, attribute) {
    const custom = attribute === object.geometry?.attributes.position ? object.userData.readUnmaskedPosition : null;
    return (vertex, target) => {
      if (custom?.(vertex, target)) return target;
      // Look up the current backup on each read. Masks can change between
      // slices while a caller is copying this same attribute.
      const rows = positions.get(attribute);
      if (rows) {
        const offset = vertex * 3;
        let low = 0, high = rows.length;
        while (low < high) {
          const mid = (low + high) >>> 1;
          const {start, values} = rows[mid];
          if (offset < start) high = mid;
          else if (offset >= start + values.length) low = mid + 1;
          else return target.fromArray(values, offset - start);
        }
      }
      return target.fromBufferAttribute(attribute, vertex);
    };
  }
  function apply(root) {
    restore({ keepHiddenPads: true });
    pendingHiddenPads = new Map();
    try {
      if (root && (ids.size || kinds.size || levels !== null)) {
        currentRoot = maskRoot(root);
        if (currentRoot) walk(currentRoot);
      }
      for (const object of [...hiddenPadHooks]) {
        if (pendingHiddenPads.has(object)) continue;
        if (!object.userData?.disposed) object.userData.setHiddenPads([]);
        hiddenPadHooks.delete(object);
      }
      for (const [object, padIds] of pendingHiddenPads) {
        if (!object.userData?.disposed) {
          object.userData.setHiddenPads(padIds);
          hiddenPadHooks.add(object);
        }
      }
    } finally {
      pendingHiddenPads = null;
    }
  }
  function visit(object) {
      const data = object.userData;
      const previous = seen.get(object);
      if (previous && previous.geometry === object.geometry && ownerFields.every(field => previous[field] === data[field])) return;
      // Editor selection helpers and device markers reuse objects for a new
      // owner. Their draw has already set the new visibility for this frame.
      if (previous) objects.delete(object);
      const pieceMasks = ids.size || kinds.size;
      const expanded = pieceMasks && data.visibilityGeometry?.(hidden);
      if (expanded) { geometries.set(object, object.geometry); object.geometry = expanded; }
      seen.set(object, {geometry:object.geometry, ...Object.fromEntries(ownerFields.map(field => [field, data[field]]))});
      const ranges = data.snapRanges ?? object.geometry?.userData.snapRanges;
      if (pieceMasks && typeof data.setHiddenPads === 'function') {
        const padIds = (data.padIds || []).filter(id => hidden({ kind: 'pad', pieceId: id }));
        if (pendingHiddenPads) {
          if (padIds.length) pendingHiddenPads.set(object, padIds);
        } else if (padIds.length) {
          data.setHiddenPads(padIds);
          hiddenPadHooks.add(object);
        }
      }
      if (data.kind !== 'roof' && ((data.levelId && ids.has(data.levelId)) || (data.levelKey && ids.has(data.levelKey.split(':').at(-1))))) {
        object.traverse(child => { if (child.isMesh || child.isSprite || child.isLight || child.isLine) suppress(child); });
        return;
      }
      if (object.isInstancedMesh && (data.instances || data.instancePiece)) {
        if (data.yardGrass && !pieceMasks) return;
        const rows = [];
        // Grass count grows as the camera approaches. Hide its entire buffer
        // once so newly submitted clumps retain the editor's pad visibility.
        const count=data.yardGrass?object.instanceMatrix.count:object.count;
        for (let index = 0; index < count; index++) {
          const piece = data.instances?.[index] ?? data.instancePiece?.(index);
          if (!piece || !hidden(piece)) continue;
          const matrix = new Matrix4(); object.getMatrixAt(index, matrix); rows.push([index, matrix]);
          const zero = matrix.clone(); zero.elements[0] = zero.elements[1] = zero.elements[2] = 0;
          zero.elements[4] = zero.elements[5] = zero.elements[6] = 0;
          zero.elements[8] = zero.elements[9] = zero.elements[10] = 0;
          object.setMatrixAt(index, zero);
        }
        if (rows.length) { instances.set(object, rows); object.instanceMatrix.needsUpdate = true; }
      } else if (ranges && object.geometry?.attributes.position) {
        if (data.setRangeVisibility) {
          const rows = ranges.filter(range => range.count && hidden(range));
          for (const range of rows) data.setRangeVisibility(range, false);
          if (rows.length) ownedRanges.set(object, rows);
          return;
        }
        const attribute = object.geometry.attributes.position, rows = [];
        // Multiple registry entries can point at the same material batch.
        if (positions.has(attribute)) return;
        for (const range of ranges) {
          if (!hidden(range) || !range.count) continue;
          const start = range.start * 3, end = (range.start + range.count) * 3;
          const values = attribute.array.slice(start, end); rows.push({ start, values });
          for (let i = start; i < end; i++) attribute.array[i] = values[(i - start) % 3];
        }
        if (rows.length) { positions.set(attribute, rows); uploadMask(attribute); }
      } else if (hidden(data)) {
        let lights = false; object.traverse(child => { if (child.isLight) lights = true; });
        if (lights && !object.isLight) object.traverse(child => { if (child.isMesh || child.isSprite || child.isLight) suppress(child); });
        else suppress(object);
      }
  }
  return { set(nextIds, nextKinds) { ids = new Set(nextIds); kinds = new Set([...nextKinds].map(visibilityKind)); },
    setLevels(keys) { levels = keys === null ? null : new Set(keys); },
    setLightIntensity(object, intensity) {
      if (objects.has(object)) { objects.set(object, intensity); object.intensity = 0; }
      else object.intensity = intensity;
    }, hidden, apply, restore, enforce, positionReader,
    // Uploads for hide/show are presentation changes, not copied geometry edits.
    positionVersion(attribute) {
      const buffer = attribute?.data ?? attribute;
      return buffer?.version === undefined ? undefined : buffer.version - (maskWrites.get(buffer) ?? 0);
    } };
}
