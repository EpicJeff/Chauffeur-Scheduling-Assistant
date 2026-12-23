// The lit parts of a lamp model without a light point, remembered by content. The light stands at the
// top (or under the bottom) of those parts as placed, and a box turned with the lamp is larger than
// the lamp, so its extremes come from the vertices.
//
// Lifetime: the lamp records in use (lamp_records.js) hold a model's points by count, so one page keeps one
// copy per distinct lit model, and none once the last lamp that uses it is gone.
//
// Each lamp keeps the answer for its own turn and scale, so an unchanged lamp is never measured again, however
// many lamps there are. The model keeps a few recent answers too, for a rebuild or a second lamp alike.
import * as THREE from '../vendor/three-r187/three.module.js';

const RECENT = 32;
const models = new Map(), keyByGeometry = new WeakMap();
export const litExtentStats = { scans: 0, get models() { return models.size; } };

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

// `parts` are { geometry, matrix } in the model's own frame. One lamp's points: { model, answer }, null without any.
export function litPoints(parts) {
  if (!parts.length) return null;
  // Copies of one loaded model share its geometry, so a row of the same lamp is read once.
  const shape = JSON.stringify(parts.map(({ geometry, matrix }) => [geometry.uuid, geometry.attributes.position.version, matrix.elements]));
  const first = parts[0].geometry, known = keyByGeometry.get(first) || new Map();
  let model = models.get(known.get(shape));
  if (!model) {
    const points = pointsOf(parts);
    if (!points.length) return null;
    const key = contentKey(points);
    model = models.get(key) || { key, points, recent: new Map(), users: 0 };
    known.set(shape, key); keyByGeometry.set(first, known);
  }
  return { model, answer: null };
}
export function holdLitPoints(lit) { if (lit && !lit.model.users++) models.set(lit.model.key, lit.model); }
export function releaseLitPoints(lit) {
  if (lit && !--lit.model.users && models.get(lit.model.key) === lit.model) models.delete(lit.model.key);
}

// World-axis bounds of a lamp's lit parts at this position, turn and scale.
export function litExtents(lit, { position, quaternion, scale }) {
  const e = new THREE.Matrix4().compose(new THREE.Vector3(), quaternion, new THREE.Vector3(...scale)).elements;
  const turn = [e[0], e[1], e[2], e[4], e[5], e[6], e[8], e[9], e[10]].join(), { model } = lit;
  if (lit.answer?.turn !== turn) {
    let answer = model.recent.get(turn);
    if (!answer) {
      litExtentStats.scans++;
      const { points } = model, min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
      for (let i = 0; i < points.length; i += 3) for (let axis = 0; axis < 3; axis++) {
        const value = e[axis] * points[i] + e[4 + axis] * points[i + 1] + e[8 + axis] * points[i + 2];
        if (value < min[axis]) min[axis] = value;
        if (value > max[axis]) max[axis] = value;
      }
      answer = { turn, min, max };
      if (model.recent.size >= RECENT) model.recent.delete(model.recent.keys().next().value);
      model.recent.set(turn, answer);
    }
    lit.answer = answer;
  }
  const { min, max } = lit.answer;
  return new THREE.Box3(new THREE.Vector3(...min).add(position), new THREE.Vector3(...max).add(position));
}
