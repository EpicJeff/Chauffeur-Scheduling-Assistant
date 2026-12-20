// Shared contract for model anchors (spec 2026-12-01-model-collections-and-anchors-design.md).
// services/twin_model_anchors.py validates the same records; keep the two in step.
//
// Frames:
// - model frame: an anchor's `at`/`dir`, metres, +y up, origin at the bottom centre of the
//   original's bounds, BEFORE the size/turn fix;
// - copy frame: the loaded model as twin_library.js returns it (fix applied, bottom centre at 0);
// - lot frame: fixtures, feet, z up; three world = fixturePoint(lot).
import * as THREE from '../vendor/three-r187/three.module.js';
import { pieceFrame, pieceVector } from './piece_frames.js';
import { fixScale, fixTurnRadians } from './model_parts.js';
import { FT } from './twin_light_math.js';
import { fixtureRotation } from './live/fixture_geometry.js';

export const DEFAULT_MOUNT = Object.freeze({ id: 'mount', kind: 'mount', name: 'Mount', at: [0, 0, 0], dir: [0, -1, 0] });
export const DEFAULT_WALL_MOUNT = Object.freeze({ id: 'mount', kind: 'mount', name: 'Mount', at: [0, 0, 0], dir: [0, 0, -1] });

export const modelFrame = record => record ? {anchors:record.anchors||[],glow:record.glow||[],fix:record.fix||{},size:record.size||[],
  ...(record.cord?{cord:record.cord}:{})} : null;
const Y = new THREE.Vector3(0, 1, 0);

export function normalizeRotation(value) {
  if (!Array.isArray(value) || value.length !== 3 || !value.every(v => typeof v === 'number' && Number.isFinite(v)))
    throw new Error('Anchor rotation needs three finite angles.');
  return value.map(v => { const a = ((v % 360) + 360) % 360; return (a > 180 ? a - 360 : a) || 0; });
}
// Model-frame Euler YXZ: Ry(yaw) Rx(pitch) Rz(roll), applied to forward -Y.
// Zero is today's Down; the same order and inverse live in twin_model_anchors.py.
export const anchorQuaternion = rotation => new THREE.Quaternion().setFromEuler(new THREE.Euler(
  ...normalizeRotation(rotation).map(v => v * Math.PI / 180), 'YXZ'));
export const anchorDirection = rotation => new THREE.Vector3(0, -1, 0).applyQuaternion(anchorQuaternion(rotation)).toArray().map(v => Math.abs(v) < 1e-15 ? 0 : v);
export function rotationFromDir(dir) {
  if (!Array.isArray(dir) || dir.length !== 3 || !dir.every(v => typeof v === 'number' && Number.isFinite(v)) || Math.hypot(...dir) <= 1e-9)
    throw new Error('Anchor direction must point somewhere.');
  const [x,y,z] = new THREE.Vector3(...dir).normalize().toArray();
  return normalizeRotation([Math.acos(Math.max(-1, Math.min(1, -y))) * 180 / Math.PI,
    Math.hypot(x,z) < 1e-12 ? 0 : Math.atan2(-x,-z) * 180 / Math.PI, 0]);
}
export const anchorRotation = anchor => anchor.rotation_deg !== undefined ? normalizeRotation(anchor.rotation_deg) : rotationFromDir(anchor.dir || [0,-1,0]);
export function orientedAnchor(anchor) {
  const rotation_deg = anchorRotation(anchor);
  return {...anchor, rotation_deg, dir: anchorDirection(rotation_deg)};
}

export const lightShape = anchor => anchor.shape ?? (anchor.cone_deg != null ? 'spot' : 'point');
// Canonical save contract, mirrored by twin_model_anchors.validate_anchors.
export function validateAnchors(value, parts = []) {
  const finite = (v, label, low, high) => {
    if (typeof v !== 'number' || !Number.isFinite(v) || v < low || v > high)
      throw new Error(`Choose a finite ${label} from ${low} to ${high}.`);
    return v;
  };
  const vec = (v, label) => {
    if (!Array.isArray(v) || v.length !== 3) throw new Error(`${label} needs 3 coordinates.`);
    return v.map(x => finite(x, label, -1e4, 1e4));
  };
  if (!Array.isArray(value) || value.length > 32) throw new Error('A model takes a list of at most 32 anchors.');
  const ids = new Set(); let mounts = 0;
  return value.map(raw => {
    if (!raw || typeof raw !== 'object') throw new Error('Each anchor needs an id, kind, position and direction.');
    if (typeof raw.id !== 'string' || !/^[a-z0-9_-]{1,40}$/.test(raw.id) || ids.has(raw.id)) throw new Error('Each anchor needs its own short id (a-z, 0-9, _ or -).');
    if (typeof raw.kind !== 'string' || !/^[a-z0-9_-]{1,40}$/.test(raw.kind)) throw new Error('Choose an anchor kind.');
    if (typeof ('name' in raw ? raw.name : '') !== 'string' || (raw.name || '').length > 60) throw new Error('An anchor name is at most 60 characters.');
    ids.add(raw.id);
    const rotation = raw.rotation_deg !== undefined ? normalizeRotation(raw.rotation_deg)
      : rotationFromDir(vec(raw.dir, 'Anchor direction'));
    const a = {id:raw.id, kind:raw.kind, name:(raw.name ?? '').trim(), at:vec(raw.at, 'Anchor position'),
      rotation_deg:rotation, dir:anchorDirection(rotation)};
    if (a.kind === 'light') {
      const shape = 'shape' in raw ? raw.shape : lightShape(raw);
      if (!['point','spot','area','line'].includes(shape)) throw new Error('Choose point, spot, area or line for a light anchor.');
      if ('shape' in raw) a.shape = shape;
      if (shape === 'spot' && raw.cone_deg == null) throw new Error('A spot light anchor needs a cone angle.');
      if (raw.cone_deg != null) a.cone_deg = finite(raw.cone_deg, 'cone angle', 10, 160);
      a.share = finite('share' in raw ? raw.share : 1, 'share', 1e-6, 1000);
      if (shape === 'area') {
        if (!Array.isArray(raw.size) || raw.size.length !== 2) throw new Error('An area light anchor needs width and height in metres.');
        a.size = raw.size.map(v => finite(v, 'area size in metres', .01, 5));
        if (raw.glow_part != null) {
          if (typeof raw.glow_part !== 'string' || !parts.some(p => p.key === raw.glow_part)) throw new Error(`No part named ${raw.glow_part} in this model.`);
          a.glow_part = raw.glow_part;
        }
      }
      if (shape === 'line') {
        a.to = vec(raw.to, 'Line end');
        if (Math.hypot(...a.to.map((v,i)=>v-a.at[i])) <= 1e-8) throw new Error('A line light anchor needs a different end point.');
        if (raw.width_in != null) a.width_in = finite(raw.width_in, 'line width in inches', .25, 2);
      }
    } else if (a.kind === 'mount') {
      if (++mounts > 1) throw new Error('A model has at most one mount point.');
    } else if (a.kind === 'effect') {
      if (raw.effect !== 'fire') throw new Error('Choose an effect for the effect point: fire.');
      a.effect = 'fire';
      if (raw.to != null) a.to = vec(raw.to, 'Effect row end');
    }
    return a;
  });
}

// Back centre of the original bounds in the anchor frame (metres, +y up, origin bottom centre, before fix).
export function defaultWallMount(frame) {
  const size = frame?.size;
  if (!Array.isArray(size) || size.length < 3 || !Number.isFinite(size[1]) || !Number.isFinite(size[2])) return DEFAULT_WALL_MOUNT;
  return { id: 'mount', kind: 'mount', name: 'Mount', at: [0, size[1] / 2, -size[2] / 2], dir: [0, 0, -1] };
}

// Back centre of the COPY's bounds (after the size/turn fix), expressed in the anchor frame, so the
// library turn decides which side of an opening-fitted model (firebox) faces out: copy -Z is the back.
export function copyBackMount(frame) {
  const size = frame?.size;
  if (!Array.isArray(size) || size.length < 3 || !size.slice(0, 3).every(Number.isFinite)) return DEFAULT_WALL_MOUNT;
  const turn = fixTurnRadians(frame?.fix), s = fixScale(frame?.fix, size);
  const depth = (Math.abs(Math.cos(turn)) * size[2] + Math.abs(Math.sin(turn)) * size[0]) * s;
  const at = new THREE.Vector3(0, size[1] * s / 2, -depth / 2);
  return { id: 'mount', kind: 'mount', name: 'Mount', at: modelPoint(frame, at), dir: modelDir(frame, new THREE.Vector3(0, 0, -1)) };
}

export const anchorsOf = (frame, kind) => (frame?.anchors || []).filter(a => a.kind === kind);
// Models accepted by an opening's firebox slot, including fire-bearing decor.
export const fitsFirebox = record => ['firebox', 'fireplace'].includes(record?.kind)
  || anchorsOf(record, 'effect').some(a => a.effect === 'fire');
export const mountOf = (frame, fallback = DEFAULT_MOUNT) => anchorsOf(frame, 'mount')[0]
  || (fallback === DEFAULT_WALL_MOUNT ? defaultWallMount(frame) : fallback);
export const lotToWorld = p => new THREE.Vector3(p[0] * FT, p[2] * FT, -p[1] * FT);
export const worldToLot = (v, out = [0, 0, 0]) => {
  out[0] = v.x / FT; out[1] = -v.z / FT; out[2] = v.y / FT;
  return out;
};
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

// Shared surface-mount transform in metres (Three axes): turns the mount dir to point INTO
// `normal` (plan/lot frame, out of the surface), spins `rotationDeg` about that normal,
// then moves so the (optionally scaled) mount point sits on `at` (plan/lot feet).
export function mountTransform({ at, normal = [0, 0, 1], rotationDeg = 0, scale = null, fallbackMount = DEFAULT_MOUNT }, frame) {
  const mount = mountOf(frame, fallbackMount), n = lotDir(normal || [0, 0, 1]);
  const dir = copyDir(frame, mount.dir);
  if (scale) dir.set(dir.x / scale[0], dir.y / scale[1], dir.z / scale[2]).normalize();
  const quaternion = new THREE.Quaternion().setFromUnitVectors(dir, n.clone().negate());
  quaternion.premultiply(new THREE.Quaternion().setFromAxisAngle(n, (rotationDeg || 0) * Math.PI / 180));
  const mountPoint = copyPoint(frame, mount.at);
  if (scale) mountPoint.multiply(new THREE.Vector3(...scale));
  const position = lotToWorld(at).sub(mountPoint.applyQuaternion(quaternion));
  return { position, quaternion };
}

// World transform of a modelled fixture's model root. `fixture.at` is the mount point in
// absolute lot feet (after resolveFixture), `mount_normal` the host surface normal (lot frame,
// out of the surface).
// The bundled pendant has a telescoping cord: shade and canopy keep their
// authored dimensions. Its mount rises with the cord; its bulb stays in shade.
export function fixtureModelFrame(fixture, frame) {
  if(!frame?.cord||fixture.pendant_drop_ft==null)return frame;
  const height=fixture.pendant_drop_ft*FT/fixScale(frame.fix,frame.size);
  return {...frame,anchors:(frame.anchors||[]).map(a=>a.kind==='mount'?{...a,at:[a.at[0],height,a.at[2]]}:a)};
}

export function fixtureModelTransform(fixture, frame) {
  frame = fixtureModelFrame(fixture, frame);
  const scale = (fixture.scale_axes || [1, 1, 1]).map(v => v * (fixture.scale ?? 1));
  return { ...mountTransform({ at: fixture.at, normal: fixture.mount_normal || [0, 0, 1], rotationDeg: fixture.rotation_deg || 0, scale }, frame), scale };
}

export function itemScale(item) {
  const axes = item?.scale_axes || [1, 1, 1], scale = item?.scale ?? 1;
  return [axes[0] * scale * (item?.mirror_x ? -1 : 1), axes[1] * scale, axes[2] * scale * (item?.mirror_y ? -1 : 1)];
}

// Outward host surface normal in building-local plan coordinates for wall or ceiling hosts.
export function hostSurfaceNormal(building, host) {
  if (!host) return null;
  if ('piece' in host) {
    const frame=pieceFrame(building,host.piece);
    return frame ? pieceVector(frame,host.normal) : null;
  }
  if ('fireplace' in host) {
    const fp = building?.fireplaces?.find(f => f.id === host.fireplace && f.state !== 'ghost');
    return fp ? hostSurfaceNormal(building, fp.host) : null;
  }
  if ('ceiling' in host) return [0, 0, -1];
  if ('wall' in host) {
    const wall = (building?.walls || []).find(w => w.id === host.wall && w.state !== 'ghost');
    if (!wall) return null;
    const dx = wall.to[0] - wall.from[0], dy = wall.to[1] - wall.from[1], length = Math.hypot(dx, dy);
    if (!length) return null;
    const sign = host.side === 'right' ? -1 : 1;
    return [(-dy / length) * sign, (dx / length) * sign, 0];
  }
  return null;
}

// Building-local Three.js transform (position in metres, quaternion, unitless item scale)
// for lamps, fireplace items and imported wall items. The historical name is
// retained for generator and bake callers; all share the same mounted path.
export function hostedLampTransform(building, item, point, frame) {
  if (!point || !(item?.object_kind === 'lamp' || item?.host?.fireplace || item?.host?.piece
      || item?.asset?.startsWith('import-') && item?.host?.wall)) return null;
  const normal = hostSurfaceNormal(building, item.host);
  if (!normal) return null;
  const scale = itemScale(item);
  const at = [point[0], point[1], point[2] + (item.elevation || 0)];
  const fallbackMount = 'wall' in item.host || 'fireplace' in item.host
    || item.host.piece && Math.abs(normal[2]) < 1e-6 ? defaultWallMount(frame) : DEFAULT_MOUNT;
  const { position, quaternion } = mountTransform(
    { at, normal, rotationDeg: item.rotation || 0, scale, fallbackMount }, frame);
  return { position, quaternion, scale };
}

// Convert a building-local transform (position in metres) into world metres.
export function buildingTransformToWorld(building, baseFt, { position, quaternion, scale }) {
  const angle = (building?.rotation || 0) * Math.PI / 180, pos = building?.position || [0, 0];
  const buildingQ = new THREE.Quaternion().setFromAxisAngle(Y, angle);
  return {
    position: new THREE.Vector3(pos[0] * FT, (baseFt || 0) * FT, -pos[1] * FT)
      .add(position.clone().applyQuaternion(buildingQ)),
    quaternion: buildingQ.clone().multiply(quaternion),
    scale,
  };
}

// Fire points of a placed model: one { id, from, to } per `effect: 'fire'` anchor, in the
// frame of `transform` (a { position, quaternion, scale } model-root transform in metres, as
// mountTransform/hostedLampTransform return). `to` equals `from` for a single point.
// Empty when the model has no fire point: it shows no fire.
export function modelFirePoints(frame, { position, quaternion, scale = [1, 1, 1] }) {
  const place = at => copyPoint(frame, at).multiply(new THREE.Vector3(...scale)).applyQuaternion(quaternion).add(position);
  return anchorsOf(frame, 'effect').filter(a => a.effect === 'fire')
    .map(a => ({ id: a.id, from: place(a.at), to: place(a.to || a.at) }));
}

// One fixture source per light point, in absolute lot feet, for the existing emitter path.
// No light points: one point light at the mount, so a model without anchors still lights.
// `share` is the fraction of the fixture's own weight (sums to 1).
export function modelLightSources(fixture, frame) {
  frame = fixtureModelFrame(fixture, frame);
  const { position, quaternion, scale } = fixtureModelTransform(fixture, frame);
  const lights = anchorsOf(frame, 'light');
  if (!lights.length) return [{ id: `${fixture.id}#mount`, shape: 'point', ref: 'absolute', at: [...fixture.at], share: 1 }];
  const total = lights.reduce((sum, a) => sum + (a.share ?? 1), 0);
  const place = p => copyPoint(frame, p).multiply(new THREE.Vector3(...scale)).applyQuaternion(quaternion).add(position);
  return lights.map(a => {
    const at = place(a.at);
    const source = { id: `${fixture.id}#${a.id}`, shape: lightShape(a), ref: 'absolute',
      at: worldToLot(at), share: (a.share ?? 1) / total };
    if (source.shape === 'spot') {
      const aim = copyDir(frame, a.dir).applyQuaternion(quaternion).multiplyScalar(10 * FT).add(at);
      Object.assign(source, { aim: worldToLot(aim), cone_deg: a.cone_deg, softness: .3 });
    }
    if (source.shape === 'area' || source.shape === 'line') {
      const normal = copyDir(frame, a.dir || anchorDirection(anchorRotation(a))).applyQuaternion(quaternion);
      source.normal = [normal.x, -normal.z, normal.y]; source.facing = [...source.normal];
      if (source.shape === 'area') {
        source.size_ft = a.size.map(v => v * fixScale(frame?.fix, frame?.size) * scale[0] / FT);
        // fixtureRotation starts with projected world X. Spin it about the emitting
        // normal until it matches anchor X, retaining all three authored angles.
        const x = copyDir(frame, new THREE.Vector3(1,0,0).applyQuaternion(anchorQuaternion(anchorRotation(a))).toArray()).applyQuaternion(quaternion);
        const base = new THREE.Vector3(1,0,0).applyQuaternion(fixtureRotation(source));
        source.rotation_deg = Math.atan2(normal.dot(base.clone().cross(x)), base.dot(x)) * 180 / Math.PI;
        if (a.glow_part) source.glow_part = a.glow_part;
      } else {
        source.path = [worldToLot(at), worldToLot(place(a.to))]; source.width_in = a.width_in ?? .5;
      }
    }
    return source;
  });
}
