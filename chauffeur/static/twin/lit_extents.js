// The lit parts of a lamp model without a light point, remembered by content. The light stands at the
// top (or under the bottom) of those parts as placed, and a box turned with the lamp is larger than
// the lamp, so its extremes come from the vertices. A page keeps one copy of the points per distinct
// lit model, and one answer per turn and scale: a relight, a slide or a second copy reads no vertex.
import * as THREE from '../vendor/three-r187/three.module.js';

const TURNS = 32;
const models = new Map(), keyByGeometry = new WeakMap();
export const litExtentStats = { scans: 0 };

function pointsOf(parts) {
  const points = new Float32Array(parts.reduce((n, { geometry }) => n + geometry.attributes.position.count, 0) * 3);
  const v = new THREE.Vector3(); let at = 0;
  for (const { geometry, matrix } of parts) for (let i = 0; i < geometry.attributes.position.count; i++) {
    v.fromBufferAttribute(geometry.attributes.position, i).applyMatrix4(matrix).toArray(points, at); at += 3;
  }
  return points;
}
// Two independent 32-bit sums over the exact float bits, with the length: the same file gives the same
// key on every page, and the key is plain text because three copies a material's userData as JSON.
function contentKey(points) {
  const bits = new Uint32Array(points.buffer); let a = 0x811c9dc5, b = 0x9e3779b9;
  for (const word of bits) { a = Math.imul(a ^ word, 0x01000193); b = Math.imul((b << 13 | b >>> 19) ^ word, 0x85ebca6b); }
  return [points.length / 3, a >>> 0, b >>> 0].join(':');
}

// `parts` are { geometry, matrix } in the model's own frame. Returns the key to hand to litExtents.
export function rememberLitParts(parts) {
  if (!parts.length) return null;
  // Copies of one loaded model share its geometry, so a row of the same lamp is read once.
  const shape = JSON.stringify(parts.map(({ geometry, matrix }) => [geometry.uuid, geometry.attributes.position.version, matrix.elements]));
  const first = parts[0].geometry, known = keyByGeometry.get(first);
  if (known?.has(shape)) return known.get(shape);
  const points = pointsOf(parts), key = points.length ? contentKey(points) : null;
  if (key && !models.has(key)) models.set(key, { points, turns: new Map() });
  if (!known) keyByGeometry.set(first, new Map([[shape, key]])); else known.set(shape, key);
  return key;
}

// World-axis bounds of the lit parts at this position, turn and scale. Null for a key this page has not seen.
export function litExtents(key, { position, quaternion, scale }) {
  const model = models.get(key);
  if (!model) return null;
  const e = new THREE.Matrix4().compose(new THREE.Vector3(), quaternion, new THREE.Vector3(...scale)).elements;
  const turn = [e[0], e[1], e[2], e[4], e[5], e[6], e[8], e[9], e[10]].join();
  let bounds = model.turns.get(turn);
  if (!bounds) {
    litExtentStats.scans++;
    const { points } = model, min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < points.length; i += 3) for (let axis = 0; axis < 3; axis++) {
      const value = e[axis] * points[i] + e[4 + axis] * points[i + 1] + e[8 + axis] * points[i + 2];
      if (value < min[axis]) min[axis] = value;
      if (value > max[axis]) max[axis] = value;
    }
    bounds = [min, max];
    if (model.turns.size >= TURNS) model.turns.delete(model.turns.keys().next().value);
    model.turns.set(turn, bounds);
  }
  return new THREE.Box3(new THREE.Vector3(...bounds[0]).add(position), new THREE.Vector3(...bounds[1]).add(position));
}
