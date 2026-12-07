import { groupRecord } from './group_transform.js';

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
  if (r.kind === 'effect_fixture') return caps('xyz', 'z');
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

// Implemented in task 2 (Codex). Must return a single plan operation, a
// { op: 'batch', ops } for multi-op changes, or null when the delta changes
// nothing. Throws an Error with a plain sentence when the piece cannot go
// there (e.g. off its surface).
export function transformOperation(plan, ref, delta) {
  throw new Error('transformOperation: not implemented');
}

// Implemented in task 2 (Codex): the gizmo's anchor point, matching what the
// old gizmo's centre() returned for the same piece.
export function transformOrigin(plan, r) {
  return [0, 0, 0];
}

export function transformYaw(r) {
  const p = r.piece;
  return r.kind === 'light_fixture' || r.kind === 'effect_fixture' ? p.rotation_deg || 0 : p.rotation || 0;
}
