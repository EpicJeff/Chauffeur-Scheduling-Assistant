import * as THREE from '../../vendor/three-r187/three.module.js';
import { FT } from '../twin_light_math.js';

export const fixturePoint = p => new THREE.Vector3(p[0] * FT, p[2] * FT, -p[1] * FT);
export const facingNormal = facing => Array.isArray(facing) ? [...facing] : facing === 'up' ? [0,0,1] : facing === 'out' ? [0,-1,0] : [0,0,-1];
export function fixtureRotation(emitter, along) {
  let normal = emitter.normal || facingNormal(emitter.facing);
  if (along && ['out', 'in'].includes(emitter.facing) && Math.hypot(along.x, along.z) > 1e-10) {
    const sign = emitter.facing === 'out' ? 1 : -1;
    normal = [-sign * along.z, -sign * along.x, 0];
  }
  const z = new THREE.Vector3(-normal[0], -normal[2], normal[1]).normalize();
  let x = along?.clone() || new THREE.Vector3(1, 0, 0);
  x.addScaledVector(z, -x.dot(z));
  if (x.lengthSq() < 1e-10) x = new THREE.Vector3(0, 1, 0).addScaledVector(z, -z.y);
  if (x.lengthSq() < 1e-10) x.set(0, 0, 1);
  x.normalize();
  if (!along) x.applyAxisAngle(z.clone().negate(), (emitter.rotation_deg || 0) * Math.PI / 180);
  const y = new THREE.Vector3().crossVectors(z, x).normalize();
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
}

export const MAX_LINE_PIECES = 8;
export function linePieces(emitter) {
  const path = emitter.path.map(fixturePoint);
  const runs = path.slice(1).map((end, i) => ({start: path[i], end, length: end.distanceTo(path[i])}))
    .filter(run => run.length > 0);
  const total = runs.reduce((sum, run) => sum + run.length, 0);
  if (total <= 0) return [];
  for (const run of runs) run.count = Math.max(1, Math.ceil(run.length / (4 * FT)));
  const budget = Math.max(MAX_LINE_PIECES, runs.length);
  let count = runs.reduce((sum, run) => sum + run.count, 0);
  while (count > budget) {
    let shortest;
    for (const run of runs) {
      if (run.count > 1 && (!shortest || run.length / run.count < shortest.length / shortest.count)) shortest = run;
    }
    shortest.count--; count--;
  }
  let offset = 0;
  return runs.flatMap(run => {
    const pieces = Array.from({length: run.count}, (_, i) => {
      const start = run.start.clone().lerp(run.end, i / run.count), end = run.start.clone().lerp(run.end, (i + 1) / run.count);
      return {t: (offset + (i + .5) * run.length / run.count) / total, path: [start, end],
        position: start.clone().lerp(end, .5), width: run.length / run.count,
        height: emitter.width_in / 12 * FT, rotation: fixtureRotation(emitter, end.clone().sub(start))};
    });
    offset += run.length;
    return pieces;
  });
}

