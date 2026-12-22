// The lit parts of a lamp model without a light point, remembered by content. The light stands at the
// top (or under the bottom) of those parts as placed, and a box turned with the lamp is larger than
// the lamp, so its extremes come from the vertices.
//
// Lifetime: a light tag names its points by a text key, because three copies a material's userData as
// JSON. The points themselves hang on the tag's `placed` object through a WeakMap, so they live as long as
// some material carries a tag for them, and one page keeps one copy per distinct lit model. A cloned
// material gets a new `placed` object, so a lamp's materials pass the points on when they are cloned. The
// scene caches keep the materials of lamps no longer drawn; releaseUndrawnLitParts lets go of those.
//
// Each tag keeps the answer for its own turn and scale, so an unchanged lamp is never measured again, however
// many lamps there are. The model keeps a few recent answers too, for a rebuild or a second lamp alike.
import * as THREE from '../vendor/three-r187/three.module.js';

const RECENT = 32;
const models = new Map(); // key -> WeakRef of {key, points, recent}
const retired = new FinalizationRegistry(key => { if (!models.get(key)?.deref()) models.delete(key); });
const keyByGeometry = new WeakMap(), modelOf = new WeakMap(), answerOf = new WeakMap(), sourceOf = new WeakMap();
export const litExtentStats = { scans: 0, get models() { return [...models.values()].filter(ref => ref.deref()).length; } };

function pointsOf(parts) {
  const points = new Float32Array(parts.reduce((n, { geometry }) => n + geometry.attributes.position.count, 0) * 3);
  const v = new THREE.Vector3(); let at = 0;
  for (const { geometry, matrix } of parts) for (let i = 0; i < geometry.attributes.position.count; i++) {
    v.fromBufferAttribute(geometry.attributes.position, i).applyMatrix4(matrix).toArray(points, at); at += 3;
  }
  return points;
}
// Two independent 32-bit sums over the exact float bits, with the length: the same file gives the same
// key on every page.
function contentKey(points) {
  const bits = new Uint32Array(points.buffer); let a = 0x811c9dc5, b = 0x9e3779b9;
  for (const word of bits) { a = Math.imul(a ^ word, 0x01000193); b = Math.imul((b << 13 | b >>> 19) ^ word, 0x85ebca6b); }
  return [points.length / 3, a >>> 0, b >>> 0].join(':');
}

// `parts` are { geometry, matrix } in the model's own frame. Hand the result to holdLitParts at once: nothing
// else keeps it.
export function rememberLitParts(parts) {
  if (!parts.length) return null;
  // Copies of one loaded model share its geometry, so a row of the same lamp is read once.
  const shape = JSON.stringify(parts.map(({ geometry, matrix }) => [geometry.uuid, geometry.attributes.position.version, matrix.elements]));
  const first = parts[0].geometry, known = keyByGeometry.get(first) || new Map();
  const live = models.get(known.get(shape))?.deref();
  if (live) return live;
  const points = pointsOf(parts);
  if (!points.length) return null;
  const key = contentKey(points); let model = models.get(key)?.deref();
  if (!model) {
    model = { key, points, recent: new Map() };
    models.set(key, new WeakRef(model)); retired.register(model, key);
  }
  known.set(shape, key); keyByGeometry.set(first, known);
  return model;
}
export function holdLitParts(placed, model) { placed.lit = model.key; modelOf.set(placed, model); return placed; }

function modelFor(placed) {
  const model = modelOf.get(placed) || models.get(placed.lit)?.deref();
  if (model) modelOf.set(placed, model);
  return model;
}
// Clones of a lamp's material, and their clones, hold its points themselves: they outlive their source.
export function keepLitPartsOnClone(material) {
  if (Object.hasOwn(material, 'clone')) return;
  Object.defineProperty(material, 'clone', { configurable: true, writable: true, value() {
    const copy = Object.getPrototypeOf(this).clone.call(this);
    const from = this.userData.objectLight?.placed, to = copy.userData.objectLight?.placed;
    if (from?.lit && to) { const model = modelFor(from); sourceOf.set(to, from); if (model) modelOf.set(to, model); }
    keepLitPartsOnClone(copy); return copy;
  } });
}

// Call when a scene is adopted. A cached material the scene does not draw gives up its lamp's points; it gets
// new ones from syncObjectLight if a later build draws it again. A drawn clone counts for its source.
export function releaseUndrawnLitParts(cached, roots) {
  const held = new Set();
  for (const material of cached) { const placed = material.userData?.objectLight?.placed; if (modelOf.has(placed)) held.add(placed); }
  if (!held.size) return;
  for (const root of roots) root?.traverse(o => {
    for (const material of o.material ? [].concat(o.material) : [])
      for (const m of [material, material.userData?.unlitSource])
        for (let placed = m?.userData?.objectLight?.placed; placed; placed = sourceOf.get(placed)) held.delete(placed);
  });
  for (const placed of held) modelOf.delete(placed);
}

// World-axis bounds of a tag's lit parts at this position, turn and scale. Null for points this page has not seen.
export function litExtents(placed, { position, quaternion, scale }) {
  const e = new THREE.Matrix4().compose(new THREE.Vector3(), quaternion, new THREE.Vector3(...scale)).elements;
  const turn = [e[0], e[1], e[2], e[4], e[5], e[6], e[8], e[9], e[10]].join();
  let answer = answerOf.get(placed);
  if (answer?.key !== placed.lit || answer.turn !== turn) {
    const model = modelFor(placed);
    if (!model) return null;
    answer = model.recent.get(turn);
    if (!answer) {
      litExtentStats.scans++;
      const { points } = model, min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
      for (let i = 0; i < points.length; i += 3) for (let axis = 0; axis < 3; axis++) {
        const value = e[axis] * points[i] + e[4 + axis] * points[i + 1] + e[8 + axis] * points[i + 2];
        if (value < min[axis]) min[axis] = value;
        if (value > max[axis]) max[axis] = value;
      }
      answer = { key: model.key, turn, min, max };
      if (model.recent.size >= RECENT) model.recent.delete(model.recent.keys().next().value);
      model.recent.set(turn, answer);
    }
    answerOf.set(placed, answer);
  }
  return new THREE.Box3(new THREE.Vector3(...answer.min).add(position), new THREE.Vector3(...answer.max).add(position));
}
