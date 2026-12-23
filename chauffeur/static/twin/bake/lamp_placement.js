// An object lamp's baked position, from the plan and its model alone. The editor draws full detail
// merged into batches, the bake runner draws LOD models under live transforms, and an edited editor
// carries deformed buffers: a position read back from the drawn scene differs between them, by float
// rounding or by a lower LOD's bounds. A bake signs this position at full precision, so it must be
// the same number wherever the same plan is shown.
import * as THREE from '../../vendor/three-r187/three.module.js';
import { FT } from '../twin_light_math.js';
import { hostPoint, freeObjectPoint } from '../twin_hosts.js';
import { buildingBase, furnitureGround } from '../twin_ground.js';
import { buildingTransformToWorld, hostedLampTransform, hostSurfaceNormal, itemScale } from '../model_anchors.js';
import { litExtents } from '../lit_extents.js';
import { resolveObjectLightPosition } from '../objects.js';

const radians = THREE.MathUtils.degToRad;
const local = (piece, x, y, z) => ({ position: new THREE.Vector3(x * FT, (z + (piece.elevation || 0)) * FT, -y * FT),
  quaternion: new THREE.Quaternion().setFromEuler(new THREE.Euler(radians(piece.pitch || 0), radians(piece.rotation || 0), radians(piece.roll || 0), 'YXZ')),
  scale: itemScale(piece) });

// `owner` is the piece's building, or the plan for a yard piece on a yard surface. The seat is how far
// the canonical host face stands off the stored point (faceSeat): the builder hangs the lamp by the same
// number on every tier.
function hosted(owner, piece, { frame, seat = 0 }) {
  const point = hostPoint(owner, piece.host, piece.offset || 0);
  const normal = seat ? hostSurfaceNormal(owner, piece.host) : null;
  const at = normal ? point.map((v, i) => v + normal[i] * seat) : point;
  return hostedLampTransform(owner, piece, at, frame) || local(piece, ...at);
}

function transformOf(plan, id, record) {
  for (const b of plan?.buildings || []) for (const item of b.items || []) if (`${b.id}:${item.id}` === id) {
    const transform = item.host ? hosted(b, item, record) : local(item, ...freeObjectPoint(b, item));
    return buildingTransformToWorld(b, buildingBase(plan, b), transform);
  }
  const site = plan?.site || {};
  const piece = [...(site.furniture || []), ...(site.planting || [])].find(p => p.at && `site:${p.id || p.at.join(',')}` === id);
  if (!piece) return null;
  return piece.host?.piece?.site === true ? hosted(plan, piece, record) : local(piece, ...piece.at, furnitureGround(plan, piece.at));
}

// World metres of the lamp's light point, or its lit bounds when the model has none, from its placement
// record (lamp_records.js). Null for a lamp the plan does not place (drafted fixtures, fires): the drawn
// scene still answers for those.
export function placedLamp(plan, id, record) {
  if (!record?.point && !record?.lit) return null;
  let transform;
  try { transform = transformOf(plan, id, record); } catch { return null; } // A missing host is not drawn from the plan.
  if (!transform) return null;
  if (record.point) {
    const matrix = new THREE.Matrix4().compose(transform.position, transform.quaternion, new THREE.Vector3(...transform.scale));
    return { position: new THREE.Vector3(...record.point).applyMatrix4(matrix), box: null };
  }
  return { position: null, box: litExtents(record.lit, transform) };
}

// Where a live lamp stands: its drawn light point, or else the lit extremes its bake is signed with.
// `drawn` bounds answer only for a lamp the plan does not place.
export function litLampPosition(plan, id, record, position, drawn) {
  return resolveObjectLightPosition(position, position ? null : placedLamp(plan, id, record)?.box || drawn, record);
}
