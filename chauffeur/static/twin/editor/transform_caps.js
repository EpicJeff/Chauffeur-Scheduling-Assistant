import { groupRecord, hosted, resolvedHost, transformOperations } from './group_transform.js';
import { hostPoint } from '../twin_hosts.js';
import { groundAt } from '../twin_ground.js';
import { fixtureReference } from '../live/emitters.js';
import { objectOperation } from '../objects.js';
import { shapeCentre, transformShape, shapeOperation } from './site_shapes.js';

const clamp = v => Math.max(.05, Math.min(20, v));
const wrap = v => (v % 360 + 360) % 360;
const same = (a, b) => typeof a === 'number' && typeof b === 'number' ? Math.abs(a - b) < 1e-8
  : Array.isArray(a) && Array.isArray(b) ? a.length === b.length && a.every((v, i) => same(v, b[i]))
    : a && b && typeof a === 'object' && typeof b === 'object' ? Object.keys(a).length === Object.keys(b).length && Object.keys(a).every(k => same(a[k], b[k])) : a === b;
const batch = ops => ops.length > 1 ? { op: 'batch', ops } : ops[0] || null;
const objectOp = (r, properties) => ({ ...objectOperation(r, properties), ...(r.piece.id !== undefined ? { id: r.piece.id } : {}) });

// The gizmo's contract. `transformCaps` says which axes a selected piece can
// take; `transformOperation` turns one gizmo delta into the plan operation
// the edit queue already knows. The gizmo never reads piece data itself.
//
// Axes are plan axes: x and y on the ground, z up, in feet. A building piece's
// delta is in its building's local frame; everything else is in site feet.
// The gizmo resolves World/Local into these axes before calling in.
//
// Delta shapes (exactly one key):
//   { move: [dx, dy, dz] }
//   { rotate: { axis: 'x' | 'y' | 'z', deg } }      z = yaw; x/y = tilt
//   { scale: { axis: 'uniform' | 'x' | 'y' | 'z', factor } }

const none = () => ({ move: { x: false, y: false, z: false }, rotate: { x: false, y: false, z: false }, scale: { uniform: false, x: false, y: false, z: false } });
const caps = (move, rotate = '', scale = '') => {
  const c = none();
  for (const a of move) c.move[a] = true;
  for (const a of rotate) c.rotate[a] = true;
  for (const a of scale.split(',').filter(Boolean)) c.scale[a] = true;
  return c;
};

// Piece 1: placed things. Piece 2 adds structure; piece 3 adds x/y tilt for
// items and yard models. Keep this table in step with the design doc.
function capsFor(r) {
  const p = r.piece;
  if (r.kind === 'light_fixture') {
    if (p.shape === 'model') return caps('xyz', 'xyz', 'uniform');
    if (p.shape === 'area') return caps('xyz', 'z', 'x,y');
    return caps('xyz', 'z');
  }
  if (r.kind === 'effect_fixture') return caps('xyz', p.path ? 'z' : '');
  if (r.kind === 'device') return caps('xyz', 'z');
  if (['item', 'anchor'].includes(r.kind)) return p.device ? caps('xyz', 'z') : caps('xyz', 'z', 'uniform,x,y,z');
  if (['planting', 'furniture'].includes(r.kind)) return caps('xyz', 'z', 'uniform,x,y,z');
  if (r.shape) return caps('xyz', 'z', 'x,y');
  return null;
}

export function transformRecord(plan, ref) {
  if (!plan || !ref) return null;
  const r = groupRecord(plan, { ...ref, pieceId: ref.pieceId ?? ref.id, buildingId: ref.buildingId ?? ref.building ?? null });
  return r && r.piece.state !== 'ghost' ? r : null;
}

// Returns null when the piece takes no gizmo at all.
// { kind, frame: { origin: [x, y, z], yaw, building }, move, rotate, scale }
// origin is in the delta's frame (building-local or site feet); yaw is the
// piece's own heading in that frame, for Local mode.
export function transformCaps(plan, ref) {
  const r = transformRecord(plan, ref); if (!r) return null;
  const c = capsFor(r); if (!c) return null;
  return { kind: r.kind, frame: { origin: transformOrigin(plan, r), yaw: transformYaw(r), building: r.building?.id ?? null }, ...c };
}

// Returns a single plan operation, a
// { op: 'batch', ops } for multi-op changes, or null when the delta changes
// nothing. Throws an Error with a plain sentence when the piece cannot go
// there (e.g. off its surface).
export function transformOperation(plan, ref, delta) {
  const r = transformRecord(plan, ref), c = r && capsFor(r);
  if (!c) throw new Error('Choose a placed piece to transform.');
  if (!delta || Object.keys(delta).length !== 1) throw new Error('Choose one transform at a time.');
  const p = r.piece, origin = transformOrigin(plan, r);
  const angle = (r.building?.rotation || 0) * Math.PI / 180;
  const world = q => [q[0] * Math.cos(angle) - q[1] * Math.sin(angle), q[0] * Math.sin(angle) + q[1] * Math.cos(angle)];
  const xy = world(origin), pos = r.building?.position || [0, 0];
  const group = tool => ({ plan, records: [r], tool, centre: [xy[0] + pos[0], xy[1] + pos[1], origin[2]] });
  const fixtureOp = change => Object.entries(change).every(([key, value]) => same(value, p[key] ?? ({ mount_normal: [0, 0, 1], scale: 1, rotation_deg: 0 }[key] ?? null))) ? null
    : ({ op: r.effect ? 'update_effect_fixture' : 'update_light_fixture', ...(!r.effect ? { entity_id: r.entity_id } : {}), id: p.id, change });
  const device = r.kind === 'device';
  const deviceOp = (host, offset = p.offset || 0, rotation = p.rotation || 0) => ({
    op: 'place_device', device: p.device, ...(r.building ? { building: r.building.id } : {}), host, offset,
    rotation, ...Object.fromEntries(['facing_deg', 'orientation'].filter(k => p[k] !== undefined).map(k => [k, p[k]])) });
  if (delta.move) {
    const by = delta.move;
    if (!Array.isArray(by) || by.length !== 3 || !by.every(Number.isFinite)) throw new Error('Choose three finite move distances.');
    if (by.every(v => v === 0)) return null;
    if (r.fixture) {
      // Keep the group's path, aim and host-follow rules. A single run has no
      // selected host, so moving it releases both forms of binding.
      const change = transformOperations(group('move'), { by: by.slice(0, 2) })[0].change;
      for (const key of ['at', 'aim']) if (change[key]) change[key][2] += by[2];
      if (change.path) { change.path = change.path.map(q => [q[0], q[1], q[2] + by[2]]); change.snap = null; change.anchors = null; }
      return fixtureOp(change);
    }
    const ops = [];
    if (device) {
      let host = p.host;
      if (by[0] || by[1]) host = r.building ? hosted(r, origin.slice(0, 2).map((v, i) => v + by[i]), { strict: true }) : yardHost(plan, r, origin.map((v, i) => v + by[i]));
      return same(host, p.host) && !by[2] ? null : deviceOp(host, (p.offset || 0) + by[2]);
    }
    if (by[0] || by[1]) {
      if (r.building) ops.push({ op: 'move_hosted', building: r.building.id, id: p.id,
        host: hosted(r, origin.slice(0, 2).map((v, i) => v + by[i]), { strict: true }) });
      else ops.push(...transformOperations(group('move'), { by: world(by) }));
    }
    // Terrain pads hold an absolute height rather than an above-surface elevation.
    if (by[2]) ops.push(r.kind === 'terraces' ? { op: 'update_pad', id: p.id, height: (p.height || 0) + by[2] }
      : objectOp(r, { elevation: (p.elevation || 0) + by[2] }));
    return batch(ops.filter(op => op.op !== 'move_hosted' || !same(op.host, p.host)));
  }
  if (delta.rotate) {
    const { axis, deg } = delta.rotate;
    if (r.effect && !p.path) return null;
    if (!c.rotate[axis] || !Number.isFinite(deg)) throw new Error('Choose a supported turn and a finite angle.');
    if (wrap(deg) === 0) return null;
    if (axis !== 'z') {
      const n = p.mount_normal || [0, 0, 1], a = deg * Math.PI / 180, s = Math.sin(a), co = Math.cos(a);
      return fixtureOp({ mount_normal: axis === 'x' ? [n[0], n[1] * co - n[2] * s, n[1] * s + n[2] * co]
        : [n[0] * co + n[2] * s, n[1], -n[0] * s + n[2] * co] });
    }
    if (device) {
      const op = deviceOp(p.host, p.offset || 0, wrap((p.rotation || 0) + deg));
      for (const key of ['facing_deg', 'orientation']) if (p[key] !== undefined) op[key] = wrap(p[key] + deg);
      return op;
    }
    if (!r.fixture && !r.shape) return objectOp(r, { rotation: wrap((p.rotation || 0) + deg) });
    const ops = transformOperations(group('rotate'), { angle: deg });
    if (r.fixture) {
      const change = ops[0].change;
      if (p.path) { change.snap = null; change.anchors = null; }
      else if (!r.effect) change.rotation_deg = wrap((p.rotation_deg || 0) + deg);
      // Match the old spot gizmo: its absolute aim height stays fixed as the
      // aim turns over a sloping ground reference.
      if (p.aim) change.aim[2] += fixtureReference(plan, p, p.aim) - fixtureReference(plan, p, change.aim);
      return fixtureOp(change);
    }
    return batch(ops.filter(op => !['move_hosted', 'move_site_item'].includes(op.op)));
  }
  if (delta.scale) {
    const { axis, factor } = delta.scale;
    if (!c.scale[axis] || !Number.isFinite(factor)) throw new Error('Choose a supported size and a finite factor.');
    if (p.shape === 'area' && factor <= 0) throw new Error('Choose a positive area size.');
    if (factor === 1) return null;
    let change;
    if (r.fixture) {
      change = p.shape === 'model' ? { scale: clamp((p.scale ?? 1) * factor) }
        : { size_ft: p.size_ft.map((v, i) => v * (i === (axis === 'x' ? 0 : 1) ? factor : 1)) };
    } else if (r.shape) {
      const size = clamp(factor);
      change = transformShape(p, { scale: axis === 'x' ? [size, 1] : [1, size] });
      if (!p.polygon && !p.points && !p.polyline && p.radius) change.radius = p.radius * size;
    } else if (axis === 'uniform') change = { scale: clamp((p.scale ?? 1) * factor) };
    else {
      const axes = [...(p.scale_axes || [1, 1, 1])], i = { x: 0, z: 1, y: 2 }[axis];
      axes[i] = clamp(axes[i] * factor); change = { scale_axes: axes };
    }
    if (Object.entries(change).every(([key, value]) => same(value, p[key] ?? (key === 'scale' ? 1 : key === 'scale_axes' ? [1, 1, 1] : undefined)))) return null;
    if (r.shape) return r.kind === 'terraces' ? { op: 'update_pad', id: p.id, ...change } : { ...shapeOperation(r, change), id: p.id };
    return r.fixture ? fixtureOp(change) : objectOp(r, change);
  }
  throw new Error('Choose a move, turn or size change.');
}

// The gizmo's anchor point, matching what the
// old gizmo's centre() returned for the same piece.
export function transformOrigin(plan, r) {
  const p = r.piece;
  if (r.fixture) {
    const points = (p.path || [p.at]).map(q => [q[0], q[1], q[2] + fixtureReference(plan, p, q) + (p.offset_ft || 0)]);
    return [0, 1, 2].map(i => (Math.min(...points.map(q => q[i])) + Math.max(...points.map(q => q[i]))) / 2);
  }
  if (r.building) { const at = hostPoint(r.building, resolvedHost(r.building, p.host), p.offset || 0); at[2] += p.elevation || 0; return at; }
  let at;
  if (r.kind === 'device') {
    const room = plan.site?.yard_rooms?.find(q => q.id === p.host?.yard_room);
    if (!room) throw new Error('The host surface is missing.');
    at = [0, 1].map(i => { const v = room.polygon.map(q => q[i]), lo = Math.min(...v); return lo + (Math.max(...v) - lo) * p.host[i === 0 ? 'u' : 'v']; });
  } else at = r.shape ? shapeCentre(p) : p.at;
  return [...at, groundAt(plan, ...at) + (p.elevation || 0) + (r.kind === 'device' ? p.offset || 0 : 0)];
}

function yardHost(plan, r, at) {
  const room = plan.site?.yard_rooms?.find(q => q.id === r.piece.host?.yard_room);
  // Reuse the floor-host containment and UV rules for yard rooms too.
  const host = hosted({ ...r, piece: { ...r.piece, host: { floor: room?.id } }, building: { rooms: plan.site?.yard_rooms || [] } }, at.slice(0, 2));
  return { yard_room: host.floor, u: host.u, v: host.v };
}

export function transformYaw(r) {
  const p = r.piece;
  if (r.kind === 'device') return p.facing_deg ?? p.orientation ?? p.rotation ?? 0;
  return r.kind === 'light_fixture' || r.kind === 'effect_fixture' ? p.rotation_deg || 0 : p.rotation || 0;
}
