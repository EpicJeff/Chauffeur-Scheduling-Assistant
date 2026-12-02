// Shared contract for model anchors (spec 2026-12-01-model-collections-and-anchors-design.md).
// services/twin_model_anchors.py validates the same records; keep the two in step.
//
// Frames:
// - model frame: an anchor's `at`/`dir`, metres, +y up, origin at the bottom centre of the
//   original's bounds, BEFORE the size/turn fix;
// - copy frame: the loaded model as twin_library.js returns it (fix applied, bottom centre at 0);
// - lot frame: fixtures, feet, z up; three world = fixturePoint(lot).
import * as THREE from '../vendor/three-r187/three.module.js';
import { fixScale, fixTurnRadians } from './model_parts.js';
import { FT } from './twin_light_math.js';

export const DEFAULT_MOUNT = Object.freeze({ id: 'mount', kind: 'mount', name: 'Mount', at: [0, 0, 0], dir: [0, -1, 0] });
const Y = new THREE.Vector3(0, 1, 0);

export const anchorsOf = (frame, kind) => (frame?.anchors || []).filter(a => a.kind === kind);
export const mountOf = frame => anchorsOf(frame, 'mount')[0] || DEFAULT_MOUNT;
export const lotToWorld = p => new THREE.Vector3(p[0] * FT, p[2] * FT, -p[1] * FT);
export const worldToLot = v => [v.x / FT, -v.z / FT, v.y / FT];
const lotDir = n => new THREE.Vector3(n[0], n[2], -n[1]).normalize();

// Model frame -> copy frame. Directions turn but do not scale.
export function copyPoint(frame, at) {
  return new THREE.Vector3(...at).multiplyScalar(fixScale(frame?.fix, frame?.size)).applyAxisAngle(Y, fixTurnRadians(frame?.fix));
}
export function copyDir(frame, dir) {
  return new THREE.Vector3(...dir).normalize().applyAxisAngle(Y, fixTurnRadians(frame?.fix));
}
// Copy frame -> model frame (a click on the loaded model, stored as an anchor), as arrays.
export function modelPoint(frame, v) {
  const p = v.clone().applyAxisAngle(Y, -fixTurnRadians(frame?.fix)).divideScalar(fixScale(frame?.fix, frame?.size));
  return p.toArray();
}
export function modelDir(frame, v) {
  return v.clone().normalize().applyAxisAngle(Y, -fixTurnRadians(frame?.fix)).toArray();
}

// World transform of a modelled fixture's model root. `fixture.at` is the mount point in
// absolute lot feet (after resolveFixture), `mount_normal` the host surface normal (lot frame,
// out of the surface). The mount's dir is turned to point INTO the surface, then the model
// spins rotation_deg about the normal, then it moves so the mount point sits on `at`.
export function fixtureModelTransform(fixture, frame) {
  const mount = mountOf(frame), normal = lotDir(fixture.mount_normal || [0, 0, 1]);
  const quaternion = new THREE.Quaternion().setFromUnitVectors(copyDir(frame, mount.dir), normal.clone().negate());
  quaternion.premultiply(new THREE.Quaternion().setFromAxisAngle(normal, (fixture.rotation_deg || 0) * Math.PI / 180));
  const position = lotToWorld(fixture.at).sub(copyPoint(frame, mount.at).applyQuaternion(quaternion));
  return { position, quaternion };
}

// One fixture source per light point, in absolute lot feet, for the existing emitter path.
// No light points: one point light at the mount, so a model without anchors still lights.
// `share` is the fraction of the fixture's own weight (sums to 1).
export function modelLightSources(fixture, frame) {
  const { position, quaternion } = fixtureModelTransform(fixture, frame);
  const lights = anchorsOf(frame, 'light');
  if (!lights.length) return [{ id: `${fixture.id}#mount`, shape: 'point', ref: 'absolute', at: [...fixture.at], share: 1 }];
  const total = lights.reduce((sum, a) => sum + (a.share ?? 1), 0);
  return lights.map(a => {
    const at = copyPoint(frame, a.at).applyQuaternion(quaternion).add(position);
    const source = { id: `${fixture.id}#${a.id}`, shape: a.cone_deg ? 'spot' : 'point', ref: 'absolute',
      at: worldToLot(at), share: (a.share ?? 1) / total };
    if (a.cone_deg) {
      const aim = copyDir(frame, a.dir).applyQuaternion(quaternion).multiplyScalar(10 * FT).add(at);
      Object.assign(source, { aim: worldToLot(aim), cone_deg: a.cone_deg, softness: .3 });
    }
    return source;
  });
}
