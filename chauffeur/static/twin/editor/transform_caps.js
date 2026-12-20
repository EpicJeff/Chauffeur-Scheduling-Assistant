import { floorPiece, runFrame, islandFrame, runError, runSlideAt } from '../kitchen_runs.js';
import { roomFireplaceFrame, roomFireplaceError } from '../room_fireplaces.js';
import { findPorchFireplace, porchFireplaceOverlapError } from '../porch_fireplaces.js';
import { chimneyTop } from '../house_pieces.js';
import { findPorchDoor, porchDoorFrame } from '../porch_doors.js';
import { groupRecord, hosted, resolvedHost, transformOperations } from './group_transform.js';
import { hostPoint, freeObjectPoint } from '../twin_hosts.js';
import { groundAt, buildingGround } from '../twin_ground.js';
import { fixtureReference, resolveFixture } from '../live/emitters.js';
import { objectOperation } from '../objects.js';
import { shapeCentre, transformShape, shapeOperation } from './site_shapes.js';
import { openingFloor, roomFloor } from '../twin_floors.js';
import { contains } from '../twin_generator.js';
import { roofPoint } from '../roof_supports.js';
import { findPorchStair, stairSide, porchStairFrame } from '../porch_stairs.js';
import { moveStairPath } from '../stair_path.js';
import { applyLocal, moveGesture, movePreview, moveProblem, stairProblem, roofPlate } from './local_ops.js';
import { findBedPlant, moveBedPlantOp } from '../bed_plants.js';
import { bedPlantBase } from '../bed_plant_scene.js';
import { plantMixMap } from '../plant_mixes.js';
import { movePieceHost } from './lot_frame.js';

const clamp = v => Math.max(.05, Math.min(20, v));
const wrap = v => (v % 360 + 360) % 360;
const same = (a, b) => typeof a === 'number' && typeof b === 'number' ? Math.abs(a - b) < 1e-8
  : Array.isArray(a) && Array.isArray(b) ? a.length === b.length && a.every((v, i) => same(v, b[i]))
    : a && b && typeof a === 'object' && typeof b === 'object' ? Object.keys(a).length === Object.keys(b).length && Object.keys(a).every(k => same(a[k], b[k])) : a === b;
const batch = ops => ops.length > 1 ? { op: 'batch', ops } : ops[0] || null;
const objectOp = (r, properties) => ({ ...objectOperation(r, properties), ...(r.piece.id !== undefined ? { id: r.piece.id } : {}) });

// Match applyObject's Three-space YXZ orientation: Ry(yaw) Rx(pitch) Rz(roll).
// Pre-multiplication turns about a plan-frame axis mapped to [x, height, -y].
// Kept numeric so the operation contract needs no Three import.
function rotateObject(p, deg, about) {
  const rad = Math.PI / 180;
  const multiply = ([x, y, z, w], [a, b, c, d]) => [w*a+x*d+y*c-z*b, w*b-x*c+y*d+z*a, w*c+x*b-y*a+z*d, w*d-x*a-y*b-z*c];
  const axisAngle = (axis, angle) => [...axis.map(v => v * Math.sin(angle / 2)), Math.cos(angle / 2)];
  const before = multiply(multiply(axisAngle([0, 1, 0], (p.rotation || 0) * rad),
    axisAngle([1, 0, 0], (p.pitch || 0) * rad)), axisAngle([0, 0, 1], (p.roll || 0) * rad));
  const length = Math.hypot(...about), axis = [about[0], about[2], -about[1]].map(v => v / length);
  const q = multiply(axisAngle(axis, deg * rad), before), norm = Math.hypot(...q);
  const [x, y, z, w] = q.map(v => v / norm);
  const m11 = 1 - 2 * (y*y + z*z), m13 = 2 * (x*z + y*w);
  const m21 = 2 * (x*y + z*w), m22 = 1 - 2 * (x*x + z*z), m23 = 2 * (y*z - x*w);
  const m31 = 2 * (x*z - y*w), m33 = 1 - 2 * (x*x + y*y);
  // atan2 retains precision near +/-90. Only at the singularity do yaw and
  // roll collapse to one angle; choosing roll=0 reproduces the orientation.
  const cosine = Math.hypot(m21, m22), pitch = Math.atan2(-m23, cosine);
  const yaw = cosine > 1e-10 ? Math.atan2(m13, m33) : Math.atan2(-m31, m11);
  const roll = cosine > 1e-10 ? Math.atan2(m21, m22) : 0;
  const round = v => Math.round(v * 1e6) / 1e6;
  const signed = v => { const a = wrap(round(v / rad)); return round(a > 180 ? a - 360 : a) || 0; };
  const result = { pitch: signed(pitch), rotation: round(wrap(round(yaw / rad))) || 0, roll: signed(roll) };
  return Object.entries(result).every(([k, v]) => same(v, p[k] || 0)) ? null : result;
}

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
//   { rotate: { axis: 'x' | 'y' | 'z', deg, about?: [x, y, z] } }  z = yaw; x/y = tilt (about: optional unit axis in delta frame)
//   { scale: { axis: 'uniform' | 'x' | 'y' | 'z', factor } }

const none = () => ({ move: { x: false, y: false, z: false }, rotate: { x: false, y: false, z: false }, scale: { uniform: false, x: false, y: false, z: false } });
const caps = (move, rotate = '', scale = '') => {
  const c = none();
  for (const a of move) c.move[a] = true;
  for (const a of rotate) c.rotate[a] = true;
  for (const a of scale.split(',').filter(Boolean)) c.scale[a] = true;
  return c;
};

// Free items/anchors and rendered yard models (including preset plants) hold
// full tilt. Hosts, linked devices and parking outlines stay yaw-only.
// Keep the design in step.
function capsFor(r) {
  const p = r.piece;
  if(p.host?.piece)return caps('xy','z',r.kind==='device'||p.device?'':'uniform,x,y,z');
  if(r.kind==='fireplaces')return caps('xy','z');
  if (r.kind === 'bed_plant') return caps('xy');
  if (r.kind === 'building') return caps('xyz', 'z');
  if (r.kind === 'chimney') return caps('xy');
  if(r.kind==='run')return caps('xy',floorPiece(p)?'z':'');
  if(r.kind==='room_fireplace')return caps('xy');
  if (r.kind === 'room' || r.kind === 'roof') return caps('xyz');
  if (r.kind === 'wall') return caps('y');
  if (r.kind === 'opening') return caps('xz', '', 'x');
  if (['porch_post','porch_stair','porch_door','porch_fireplace'].includes(r.kind)) return caps('xy');
  if (r.kind === 'stair') return caps('xy', 'z');
  if (r.kind === 'light_fixture') {
    if (p.shape === 'model') return caps('xyz', 'xyz', 'uniform');
    if (p.shape === 'area') return caps('xyz', 'z', 'x,y');
    return caps('xyz', 'z');
  }
  if (r.kind === 'effect_fixture') return caps('xyz', p.path ? 'z' : '');
  if (r.kind === 'device') return caps('xyz', 'z');
  if (['item', 'anchor'].includes(r.kind)) return p.device ? caps('xyz', 'z') : caps('xyz', p.host || r.kind === 'anchor' && p.kind === 'parking' ? 'z' : 'xyz', 'uniform,x,y,z');
  if (['planting', 'furniture'].includes(r.kind)) return caps('xyz',
    r.kind === 'furniture' || p.asset?.startsWith('import-') || p.preset && p.height > 0 ? 'xyz' : 'z', 'uniform,x,y,z');
  if (r.shape) return caps('xyz', 'z', 'x,y');
  return null;
}

export function transformRecord(plan, ref) {
  if (!plan || !ref) return null;
  if (ref.kind === 'bed_plant') {
    const found = findBedPlant(plan, ref, plantMixMap());
    return found ? { ...found, ref } : null;
  }
  const id = ref.pieceId ?? ref.id, bid = ref.buildingId ?? ref.building;
  if(ref.kind==='run'){
    const building=plan.buildings?.find(b=>b.id===bid),piece=building?.runs?.find(p=>p.id===id),f=piece&&(floorPiece(piece)?islandFrame(building,piece):runFrame(building,piece));
    return f?.room&&!['ghost','proposal'].includes(piece.state)?{kind:'run',building,piece,ref,level:floorPiece(piece)?f.room.level:f.wall.level,room:f.room}:null;
  }
  if(ref.kind==='room_fireplace'){
    const building=plan.buildings?.find(b=>b.id===bid),piece=building?.fireplaces?.find(p=>p.id===id),f=piece&&roomFireplaceFrame(building,piece);
    return f?.room&&!['ghost','proposal'].includes(piece.state)?{kind:'room_fireplace',building,piece,ref,level:f.wall.level,room:f.room}:null;
  }
  if(ref.kind==='chimney') {
    const building=plan.buildings?.find(b=>b.id===bid),piece=building?.chimneys?.find(p=>p.id===id);
    return piece?{kind:'chimney',building,piece,ref}:null;
  }
  let r;
  if (ref.kind === 'building') {
    const piece = plan.buildings?.find(b => b.id === id);
    r = piece && { kind: 'building', piece, ref };
  } else if (['room', 'porch', 'roof', 'stair', 'porch_stair', 'porch_door','porch_fireplace'].includes(ref.kind)) {
    const building = plan.buildings?.find(b => b.id === bid);
    if (building && ['porch_stair','porch_door','porch_fireplace'].includes(ref.kind)) {
      const stair = (ref.kind==='porch_fireplace'?findPorchFireplace:ref.kind==='porch_door'?findPorchDoor:findPorchStair)(building, id);
      r = stair && { ...stair, piece: { ...stair.piece, id: stair.id }, building, ref };
    } else {
      const kind = ref.kind === 'porch' ? 'room' : ref.kind, list = { room: 'rooms', roof: 'roofs', stair: 'stairs' }[kind];
      const piece = building?.[list]?.find(p => p.id === id);
      r = piece && { kind, piece, building, list, ref };
    }
  } else r = groupRecord(plan, { ...ref, pieceId: id, buildingId: bid ?? null });
  const room = r?.porchId && r.building.rooms?.find(p => p.id === r.porchId);
  return r && ![r.piece, r.porch, room].some(p => ['ghost', 'proposal'].includes(p?.state)) ? r : null;
}

// Returns null when the piece takes no gizmo at all.
// { kind, frame: { origin: [x, y, z], yaw, building }, move, rotate, scale }
// origin is in the delta's frame (building-local or site feet); yaw is the
// piece's own heading in that frame, for Local mode.
export function transformCaps(plan, ref) {
  const r = transformRecord(plan, ref); if (!r) return null;
  const c = capsFor(r); if (!c) return null;
  if(r.kind==='run'){const f=floorPiece(r.piece)?islandFrame(r.building,r.piece):runFrame(r.building,r.piece);return {kind:r.kind,frame:{origin:transformOrigin(plan,r),yaw:Math.atan2(f.along[1],f.along[0])*180/Math.PI,building:r.building.id},...c};}
  if(r.kind==='room_fireplace'){const f=roomFireplaceFrame(r.building,r.piece);return {kind:r.kind,frame:{origin:[...f.face,f.floor],yaw:Math.atan2(f.along[1],f.along[0])*180/Math.PI,building:r.building.id},...c};}
  const tilt = !r.fixture && c.rotate.x ? { pitch: r.piece.pitch || 0, roll: r.piece.roll || 0 } : {};
  return { kind: r.kind, frame: { origin: transformOrigin(plan, r), yaw: transformYaw(r), ...tilt, building: r.building?.id ?? null }, ...c };
}

// Returns a single plan operation, a
// { op: 'batch', ops } for multi-op changes, or null when the delta changes
// nothing. Throws an Error with a plain sentence when the piece cannot go
// there (e.g. off its surface).
export function transformOperation(plan, ref, delta) {
  const r = transformRecord(plan, ref), c = r && capsFor(r);
  if (!c) throw new Error('Choose a piece to transform.');
  if (!delta || Object.keys(delta).length !== 1) throw new Error('Choose one transform at a time.');
  if(r.piece.host?.piece && delta.move) {
    const p=r.piece,by=delta.move;
    if(!Array.isArray(by)||by.length!==3||!by.every(Number.isFinite))throw new Error('Choose three finite move distances.');
    const host=movePieceHost(r.building || plan,p,by);
    if(!r.building)return same(host,p.host)?null:r.kind==='device'?{op:'place_device',device:p.device,host,offset:p.offset || 0}:{op:'move_site_item',list:'furniture',id:p.id,host};
    return same(host,p.host)?null:r.kind==='device'?{op:'place_device',device:p.device,building:r.building.id,host,offset:p.offset || 0}
      : {op:'move_hosted',building:r.building.id,id:p.id,host};
  }
  if (r.kind === 'bed_plant') {
    if (!Array.isArray(delta.move) || delta.move.length !== 3 || !delta.move.every(Number.isFinite) || delta.move[2])
      throw new Error('Move the plant inside its bed.');
    if (Math.abs(delta.move[0]) < 1e-8 && Math.abs(delta.move[1]) < 1e-8) return null;
    const { nextKey, ...operation } = moveBedPlantOp(r.bed, r.plant, [r.plant.at[0] + delta.move[0], r.plant.at[1] + delta.move[1]], r.row);
    return operation;
  }
  if(r.kind==='run'){
    if(floorPiece(r.piece)){
      const name=r.piece.kind==='bath_floor'?'tub':'island';
      const patch={};
      if(delta.move){
        if(!Array.isArray(delta.move)||delta.move.length!==3||!delta.move.every(Number.isFinite)||delta.move[2])throw new Error(`Move the ${name} on its room floor.`);
        if(delta.move.slice(0,2).some(v=>Math.abs(v)>=1e-8))patch.at=r.piece.at.map((v,i)=>v+delta.move[i]);
        const holds=room=>room.level===r.level&&!['ghost','proposal'].includes(room.state)&&contains(room.polygon,patch.at);
        const host=r.building.rooms.find(room=>room.id===r.piece.host.floor);
        const room=patch.at&&(host&&holds(host)?host:r.building.rooms.find(holds));
        if(room&&room.id!==r.piece.host.floor)patch.host={floor:room.id};
      }
      if(delta.rotate){
        if(delta.rotate.axis!=='z'||!Number.isFinite(delta.rotate.deg))throw new Error(`Turn the ${name} about its vertical axis.`);
        if(wrap(delta.rotate.deg))patch.rotation=wrap((r.piece.rotation||0)+delta.rotate.deg);
      }
      if(delta.scale)throw new Error(`Change ${name} widths in its card.`);
      if(!Object.keys(patch).length)return null;
      const reason=runError(r.building,{...r.piece,...patch});if(reason)throw new Error(reason);
      return {op:'update_run',building:r.building.id,run:r.piece.id,...patch};
    }
    if(!Array.isArray(delta.move)||delta.move.length!==3||!delta.move.every(Number.isFinite)||delta.move[2])throw new Error(`Slide the ${r.piece.kind==='built_in'?'built-in':'kitchen'} along its wall.`);
    const f=runFrame(r.building,r.piece),by=delta.move.reduce((n,v,i)=>n+v*(f.along[i]||0),0);
    if(Math.abs(by)<1e-8)return null;
    const at=runSlideAt(r.piece,f,r.piece.at+by);if(Math.abs(at-r.piece.at)<1e-8)return null;
    const reason=runError(r.building,{...r.piece,at});if(reason)throw new Error(reason);
    return {op:'update_run',building:r.building.id,run:r.piece.id,at};
  }
  if(r.kind==='fireplaces'){
    const patch={};
    if(delta.move){if(!Array.isArray(delta.move)||delta.move.length!==3||!delta.move.every(Number.isFinite)||delta.move[2])throw new Error('Move the fireplace on the ground.');if(delta.move.some(Boolean))patch.at=r.piece.at.map((v,i)=>v+delta.move[i]);}
    if(delta.rotate){if(delta.rotate.axis!=='z'||!Number.isFinite(delta.rotate.deg))throw new Error('Turn the fireplace about its vertical axis.');if(wrap(delta.rotate.deg))patch.rotation=wrap((r.piece.rotation||0)+delta.rotate.deg);}
    if(delta.scale)throw new Error('Change fireplace dimensions in its card.');
    return Object.keys(patch).length?{op:'update_site_shape',list:'fireplaces',id:r.piece.id,...patch}:null;
  }
  if(r.kind==='room_fireplace'){
    if(!Array.isArray(delta.move)||delta.move.length!==3||!delta.move.every(Number.isFinite)||delta.move[2])throw new Error('Slide the fireplace along its wall.');
    const f=roomFireplaceFrame(r.building,r.piece),by=delta.move.reduce((n,v,i)=>n+v*(f.along[i]||0),0);
    if(Math.abs(by)<1e-8)return null;
    const at=r.piece.at+by,reason=roomFireplaceError(r.building,{...r.piece,at});if(reason)throw new Error(reason);
    return {op:'update_fireplace',building:r.building.id,fireplace:r.piece.id,at};
  }
  if(r.kind==='chimney') {
    if(!Array.isArray(delta.move)||delta.move.length!==3||!delta.move.every(Number.isFinite)||delta.move[2])throw new Error('Move the chimney across the building.');
    if(!delta.move.some(v=>v!==0))return null;
    return {op:'update_chimney',building:r.building.id,chimney:r.piece.id,at:r.piece.at.map((v,i)=>v+delta.move[i])};
  }
  if (['building', 'room', 'wall', 'opening', 'roof', 'porch_post', 'porch_stair', 'porch_door','porch_fireplace', 'stair'].includes(r.kind))
    return structureOperation(plan, r, c, delta);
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
      if (p.anchor) change.anchor=null;
      return fixtureOp(change);
    }
    const ops = [];
    if (device) {
      let host = p.host;
      if (by[0] || by[1]) host = r.building ? hosted(r, origin.slice(0, 2).map((v, i) => v + by[i]), { strict: true }) : yardHost(plan, r, origin.map((v, i) => v + by[i]));
      return same(host, p.host) && !by[2] ? null : deviceOp(host, (p.offset || 0) + by[2]);
    }
    if (by[0] || by[1]) {
      if (r.building) {
        if (!p.host) throw new Error('Choose a host surface before moving this piece sideways.');
        ops.push({ op: 'move_hosted', building: r.building.id, id: p.id,
          host: hosted(r, origin.slice(0, 2).map((v, i) => v + by[i]), { strict: true }) });
      } else ops.push(...transformOperations(group('move'), { by: world(by) }));
    }
    // Terrain pads hold an absolute height rather than an above-surface elevation.
    if (by[2]) ops.push(r.kind === 'terraces' ? { op: 'update_pad', id: p.id, height: (p.height || 0) + by[2] }
      : objectOp(r, { elevation: (p.elevation || 0) + by[2] }));
    return batch(ops.filter(op => op.op !== 'move_hosted' || !same(op.host, p.host)));
  }
  if (delta.rotate) {
    const { axis, deg, about } = delta.rotate;
    if (r.effect && !p.path) return null;
    if (!c.rotate[axis] || !Number.isFinite(deg)) throw new Error('Choose a supported turn and a finite angle.');
    let aboutUnit = null;
    if (about !== undefined) {
      if (!Array.isArray(about) || about.length !== 3 || !about.every(Number.isFinite))
        throw new Error('Choose a finite rotation axis.');
      const len = Math.hypot(about[0], about[1], about[2]);
      if (len < 1e-8) throw new Error('Choose a non-zero rotation axis.');
      aboutUnit = [about[0] / len, about[1] / len, about[2] / len];
    }
    if (wrap(deg) === 0) return null;
    if (!r.fixture && !r.shape && !device && !p.device && (axis !== 'z' || c.rotate.x && (aboutUnit || p.pitch || p.roll))) {
      const properties = rotateObject(p, deg, aboutUnit || (axis === 'z' ? [0, 0, 1] : axis === 'x' ? [1, 0, 0] : [0, 1, 0]));
      return properties ? objectOp(r, properties) : null;
    }
    if (axis !== 'z') {
      const n = p.mount_normal || [0, 0, 1], a = deg * Math.PI / 180, s = Math.sin(a), co = Math.cos(a);
      if (aboutUnit) {
        const [kx, ky, kz] = aboutUnit;
        const dot = kx * n[0] + ky * n[1] + kz * n[2];
        const cx = ky * n[2] - kz * n[1];
        const cy = kz * n[0] - kx * n[2];
        const cz = kx * n[1] - ky * n[0];
        const omc = 1 - co;
        return fixtureOp({ mount_normal: [
          n[0] * co + cx * s + kx * dot * omc,
          n[1] * co + cy * s + ky * dot * omc,
          n[2] * co + cz * s + kz * dot * omc,
        ] });
      }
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
      // Area rotate spins about the fixture's own normal via rotation_deg;
      // keep array facing fixed instead of inheriting group_transform's world-Z yaw.
      if (p.shape === 'area') delete change.facing;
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
  if (r.kind === 'bed_plant') return [r.plant.at[0], r.plant.at[1], bedPlantBase(plan, r.bed, r.plant.at)];
  if(r.kind==='run'){if(floorPiece(r.piece)){const f=islandFrame(r.building,r.piece);return [...f.centre,f.floor];}const f=runFrame(r.building,r.piece);return [...f.face.map((v,i)=>v+f.along[i]*(r.piece.host.side==='left'?-1:1)*f.width_ft/2),f.floor];}
  if(r.kind==='room_fireplace'){const f=roomFireplaceFrame(r.building,r.piece);return [...f.face,f.floor];}
  const p = r.piece;
  if(p.host?.piece?.site===true){const at=hostPoint(plan,p.host,p.offset || 0);at[2]+=p.elevation || 0;return at;}
  if(r.kind==='chimney')return [...p.at,chimneyTop(p,r.building.roof?.sections || [],r.building)];
  if (r.kind === 'building') {
    const points = buildingFootprint(p), centre = [0, 1].map(i => (Math.min(...points.map(q => q[i])) + Math.max(...points.map(q => q[i]))) / 2);
    const a = (p.rotation || 0) * Math.PI / 180, pos = p.position || [0, 0];
    return [pos[0] + centre[0] * Math.cos(a) - centre[1] * Math.sin(a), pos[1] + centre[0] * Math.sin(a) + centre[1] * Math.cos(a), (p.base || 0) + buildingGround(plan, p)];
  }
  const level = r.building?.levels?.find(l => l.id === p.level);
  if (r.kind === 'room') {
    let centre = meanPoint(p.polygon);
    if (!contains(p.polygon, centre)) centre = p.polygon[0].map((v, i) => v * .99 + centre[i] * .01);
    return [...centre, roomFloor(level, p)];
  }
  if (r.kind === 'wall') return [...meanPoint([p.from, p.to]), level?.elevation || 0];
  if (r.kind === 'opening') {
    const w = openingWall(r), d = wallAxis(w), at = openingAt(p, w);
    return [w.from[0] + d[0] * at, w.from[1] + d[1] * at,
      (w.gable ? w.plate : (r.building.levels.find(l => l.id === w.level)?.elevation || 0) + openingFloor(r.building, w, at).offset) + (p.sill + p.head) / 2];
  }
  if (r.kind === 'roof') return [...roofPoint(p, meanPoint(p.area)), roofPlate(r.building, p)];
  if (['porch_post','porch_stair','porch_door','porch_fireplace'].includes(r.kind)) {
    const room = r.building.rooms?.find(q => q.id === r.porchId), l = r.building.levels?.find(l => l.id === (room?.level || r.porch.level));
    return [...p.at, (r.porch.floor ?? l?.elevation ?? 0) + (room?.floor_offset_ft || 0)];
  }
  if (r.kind === 'stair') return [...meanPoint([p.from, p.to]), ((level?.elevation || 0) + p.rise_to) / 2];
  if (r.fixture) {
    if (['point', 'spot'].includes(p.shape)) return resolveFixture(p, plan).at;
    const points = (p.path || [p.at]).map(q => [q[0], q[1], q[2] + fixtureReference(plan, p, q) + (p.offset_ft || 0)]);
    return [0, 1, 2].map(i => (Math.min(...points.map(q => q[i])) + Math.max(...points.map(q => q[i]))) / 2);
  }
  if (r.building) {
    const at = p.host ? hostPoint(r.building, resolvedHost(r.building, p.host), p.offset || 0) : freeObjectPoint(r.building, p);
    at[2] += p.elevation || 0; return at;
  }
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
  if (r.kind === 'wall' || r.kind === 'opening') {
    const axis = wallAxis(r.kind === 'wall' ? p : openingWall(r));
    return Math.atan2(axis[1], axis[0]) * 180 / Math.PI;
  }
  if (r.kind === 'stair') return Math.atan2(p.to[1] - p.from[1], p.to[0] - p.from[0]) * 180 / Math.PI;
  if (r.kind === 'roof') return (p.roof_frame?.angle || 0) * 180 / Math.PI;
  if (r.kind === 'device') return p.facing_deg ?? p.orientation ?? p.rotation ?? 0;
  return r.kind === 'light_fixture' || r.kind === 'effect_fixture' ? p.rotation_deg || 0 : p.rotation || 0;
}

const meanPoint = points => [0, 1].map(i => points.reduce((n, q) => n + q[i], 0) / points.length);
function buildingFootprint(b) {
  const level = [...(b.levels || [])].sort((a, z) => a.elevation - z.elevation)[0];
  return level?.outline?.length ? level.outline : (b.walls || []).flatMap(w => [w.from, w.to]).length
    ? b.walls.flatMap(w => [w.from, w.to]) : [[0, 0]];
}
function openingWall(r) {
  const b = r.building, p = r.piece, wall = b.walls.find(w => w.id === p.wall && w.state !== 'ghost');
  if (wall) return wall;
  // Gable openings use the same line as handles.js, whether the caller has
  // the connected roof/edge host or the flattened section/front/rear host.
  const section = b.roof?.sections?.find(s => s.id === p.section);
  const roof = b.roofs?.find(q => q.id === (p.gable?.roof || section?.roof || section?.id) && q.state !== 'ghost');
  let edge = p.gable?.edge, area = roof?.area;
  if (!Number.isInteger(edge) && section?.rect?.length === 4) {
    const axis = section.ridge === 'y' ? 1 : 0, other = 1 - axis, end = section.rect[axis + (p.gable === 'front' ? 0 : 2)];
    edge = area?.findIndex((a, i) => {
      const z = area[(i + 1) % area.length];
      return Math.abs(a[axis] - end) < 1e-4 && Math.abs(z[axis] - end) < 1e-4
        && Math.max(a[other], z[other]) > section.rect[other] - 1e-4 && Math.min(a[other], z[other]) < section.rect[other + 2] + 1e-4;
    });
    if (edge == null || edge < 0) {
      const other = 1 - axis, lo = section.rect[other], hi = section.rect[other + 2], front = p.gable === 'front';
      area = axis === 0 ? [[end, front ? hi : lo], [end, front ? lo : hi]] : [[front ? lo : hi, end], [front ? hi : lo, end]];
      edge = 0;
    }
  }
  if (!p.gable || !area?.[edge] || !area[(edge + 1) % area.length]) throw new Error('The opening wall is missing.');
  const line = { from: area[edge], to: area[(edge + 1) % area.length], level: roof?.level || section?.level,
    plate: roof?.plate ?? section?.plate, gable: true };
  const setting = roof?.edges?.[edge]?.setting;
  if (setting === 'clip' || setting === 'clipped') {
    const pitches = section?.pitches || {}, axis = section?.ridge || roof.ridge || 'x', sides = axis === 'x' ? ['y0', 'y1'] : ['x0', 'x1'];
    const [a, z] = sides.map(s => (pitches[s] ?? section?.pitch ?? roof.pitch ?? 4) / 12);
    line.maxHead = Math.hypot(...line.to.map((v, i) => v - line.from[i])) * a * z / (a + z) * 2 / 3;
  }
  return line;
}
function openingAt(p, line) {
  if (Number.isFinite(p.at)) return p.at;
  const other = Math.abs(line.to[0] - line.from[0]) < 1e-8 ? 1 : 0;
  return Math.abs((p[other ? 'y' : 'x'] ?? (line.from[other] + line.to[other]) / 2) - line.from[other]);
}
function wallAxis(w) {
  const d = w.to.map((v, i) => v - w.from[i]), length = Math.hypot(...d);
  if (length < 1e-8) throw new Error('The wall has no length.');
  return d.map(v => v / length);
}

function structureOperation(plan, r, c, delta) {
  const p = r.piece, b = r.building || p, target = { building: b.id, id: p.id };
  const set = (field, value) => ({ op: 'set', ...target, field, value });
  let operation;
  if (delta.move) {
    const by = delta.move;
    if (!Array.isArray(by) || by.length !== 3 || !by.every(Number.isFinite)) throw new Error('Choose three finite move distances.');
    const ops = [], xy = by.slice(0, 2);
    if (r.kind === 'wall') {
      const a = wallAxis(p), normal = [-a[1], a[0]], distance = xy[0] * normal[0] + xy[1] * normal[1];
      if (Math.abs(distance) > 1e-8) ops.push({ op: 'move_wall', building: b.id, wall: p.id, by: normal.map(v => v * distance) });
    } else if (r.kind === 'opening') {
      const line = openingWall(r), a = wallAxis(line), along = xy[0] * a[0] + xy[1] * a[1];
      if (Math.abs(along) > 1e-8) ops.push({ op: 'move_hosted', ...target, at: openingAt(p, line) + along });
    } else if (xy.some(v => v !== 0)) {
      if (r.kind === 'building') ops.push({ op: 'move_building', building: b.id, to: (p.position || [0, 0]).map((v, i) => v + xy[i]) });
      if (r.kind === 'room') ops.push({ op: 'move_room', building: b.id, room: p.id, by: xy });
      if (r.kind === 'roof') ops.push({ op: 'move_roof', ...target, by: xy });
      if (r.kind === 'porch_post') ops.push({ op: 'update_porch_post', building: b.id, porch: r.porchId, post: p.id, at: p.at.map((v, i) => v + xy[i]) });
      if (r.kind === 'porch_door') ops.push({ op:'update_porch_door',building:b.id,porch:r.porchId,door:p.id,at:p.at.map((v,i)=>v+xy[i]) });
      if (r.kind === 'porch_fireplace') ops.push({ op:'update_porch_fireplace',building:b.id,porch:r.porchId,fireplace:p.id,at:p.at.map((v,i)=>v+xy[i]) });
      if (r.kind === 'porch_stair') ops.push({ op: 'update_porch_stair', building: b.id, porch: r.porchId, stair: p.id, at: p.at.map((v, i) => v + xy[i]) });
      if (r.kind === 'stair') ops.push({ op: 'update_stair', ...target, from: p.from.map((v, i) => v + xy[i]), to: p.to.map((v, i) => v + xy[i]) });
    }
    if (by[2] && c.move.z) {
      const field = { building: 'base', room: 'floor_offset_ft', roof: 'plate' }[r.kind];
      if (r.kind === 'building' && p.foundation?.mode === 'auto') {
        const foundation = { ...p.foundation, offset_ft: (p.foundation.offset_ft || 0) + by[2] };
        if (Math.abs(foundation.offset_ft) > 50) throw new Error('Keep the foundation offset from -50 to 50 ft.');
        ops.push({ op: 'set_foundation', building: b.id, foundation });
      } else if (field) {
        const value = (field === 'plate' ? roofPlate(b, p) : p[field] || 0) + by[2];
        if (field === 'base' && Math.abs(value) > 50) throw new Error('Keep the building base from -50 to 50 ft.');
        if (field === 'floor_offset_ft' && Math.abs(value) > 10) throw new Error('Keep the floor offset from -10 to 10 ft.');
        if (field === 'plate' && value <= 0) throw new Error('Choose a positive roof plate height.');
        ops.push(set(field, value));
      } else ops.push({ op: 'resize_opening', ...target, sill: p.sill + by[2], head: p.head + by[2] });
    }
    // One resize can slide and lift an opening atomically, avoiding an
    // invalid intermediate head height when crossing a floor offset.
    operation = r.kind === 'opening' && ops.length > 1 ? { ...ops[1], at: ops[0].at } : batch(ops);
  } else if (delta.rotate) {
    const { axis, deg } = delta.rotate;
    if (!c.rotate[axis] || !Number.isFinite(deg)) throw new Error('Choose a supported turn and a finite angle.');
    if (wrap(deg) === 0) return null;
    if (r.kind === 'building') operation = { op: 'rotate_building', building: b.id, rotation: wrap((p.rotation || 0) + deg), about: transformOrigin(plan, r).slice(0, 2) };
    else {
      const centre = meanPoint([p.from, p.to]), a = wrap(deg) * Math.PI / 180;
      const turn = q => { const x = q[0] - centre[0], y = q[1] - centre[1]; return [centre[0] + x * Math.cos(a) - y * Math.sin(a), centre[1] + x * Math.sin(a) + y * Math.cos(a)]; };
      operation = { op: 'update_stair', ...target, from: turn(p.from), to: turn(p.to) };
    }
  } else if (delta.scale) {
    const { axis, factor } = delta.scale;
    if (!c.scale[axis] || !Number.isFinite(factor)) throw new Error('Choose a supported size and a finite factor.');
    if (factor <= 0) throw new Error('Choose a positive opening width.');
    if (same(p.width * factor, p.width)) return null;
    operation = { op: 'resize_opening', ...target, width: p.width * factor };
  } else throw new Error('Choose a move, turn or size change.');
  if (!operation) return null;
  const finite = v => typeof v === 'number' ? Number.isFinite(v) && Math.abs(v) <= 1e5
    : v && typeof v === 'object' ? Object.values(v).every(finite) : true;
  if (!finite(operation)) throw new Error('Choose finite transform distances within 100000 ft.');
  // Geometry validity and preview eligibility are separate: applyLocal may
  // defer dependent geometry to the authoritative server answer.
  for (const member of operation.op === 'batch' ? operation.ops : [operation]) {
    if (['move_room', 'move_wall'].includes(member.op)) {
      const kind = member.op === 'move_room' ? 'room' : 'wall';
      const gesture = moveGesture(plan, { kind, building: b.id, id: member[kind] });
      const reason = moveProblem(plan, movePreview(plan, gesture, member.by, false), b.id);
      if (reason) throw new Error(reason);
    }
    if (r.kind === 'stair') {
      // An L/U stair's path moves rigidly with its ends; check the moved path, not the old one.
      const candidate = { ...p, ...member };
      if (p.path?.length >= 3) {
        const path = moveStairPath(p, member.from || p.from, member.to || p.to);
        if (path) candidate.path = path;
      }
      const reason = stairProblem(b, candidate, b);
      if (reason) throw new Error(reason);
    }
    if (['porch_fireplace','porch_door','porch_stair'].includes(r.kind)) {
      const outline=b.rooms?.find(q=>q.id===r.porchId)||{...r.porch,kind:'porch'};
      const collection={porch_fireplace:'fireplaces',porch_door:'doors',porch_stair:'stairs'}[r.kind];
      const next={...r.porch,[collection]:r.porch[collection].map((p,i)=>i===r.index?{...p,at:member.at}:p)};
      const reason=porchFireplaceOverlapError(b,outline,next);
      if(reason)throw new Error(reason);
      if(r.kind==='porch_fireplace'&&!stairSide(b,outline,{...p,at:member.at}))throw new Error('Keep the fireplace on an open porch side.');
    }
    if (r.kind === 'porch_door') {
      const outline = b.rooms?.find(q => q.id === r.porchId) || { ...r.porch, kind: 'porch' };
      const moved = { ...p, at: member.at }, frame = porchDoorFrame(b, outline, moved);
      if (!stairSide(b, outline, moved) || !frame || (r.porch.doors || []).some((s, i) => {
        if (i === r.index) return false;
        const other = porchDoorFrame(b, outline, s);
        return other && other.edge === frame.edge && Math.min(frame.start + frame.length, other.start + other.length) > Math.max(frame.start, other.start) + 1e-9;
      })) throw new Error('Keep the door on a clear open porch side.');
    }
    if (r.kind === 'porch_stair') {
      const outline = b.rooms?.find(q => q.id === r.porchId) || { ...r.porch, kind: 'porch' };
      const moved = { ...p, at: member.at }, frame = porchStairFrame(b, outline, moved);
      if (!stairSide(b, outline, moved) || !frame || (r.porch.stairs || []).some((s, i) => {
        if (i === r.index) return false;
        const other = porchStairFrame(b, outline, s);
        return other && other.edge === frame.edge && Math.min(frame.start + frame.length, other.start + other.length) > Math.max(frame.start, other.start) + 1e-9;
      })) throw new Error('Keep the stairs on a clear open porch side.');
    }
  }
  if (r.kind === 'opening') {
    const next = structuredClone(b), opening = next.openings.find(q => q.id === p.id);
    for (const key of ['at', 'width', 'sill', 'head']) if (key in operation) opening[key] = operation[key];
    validateOpening(next, p.id);
  }
  const preview = applyLocal(plan, operation);
  if (!preview) return operation;
  if (['porch_post', 'porch_stair', 'porch_door','porch_fireplace'].includes(r.kind) && same(transformRecord(preview.plan, r.ref)?.piece.at, p.at)) return null;
  if (r.kind === 'room' || r.kind === 'wall') {
    const reason = moveProblem(plan, preview.plan, b.id); if (reason) throw new Error(reason);
  }
  if (r.kind === 'stair') {
    const next = preview.plan.buildings.find(q => q.id === b.id);
    const reason = stairProblem(next, next.stairs.find(q => q.id === p.id), b); if (reason) throw new Error(reason);
  }
  if (r.kind === 'opening') validateOpening(preview.plan.buildings.find(q => q.id === b.id), p.id);
  return operation;
}

function validateOpening(b, id) {
  const p = b.openings.find(q => q.id === id), w = openingWall({ building: b, piece: p }), length = Math.hypot(...w.to.map((v, i) => v - w.from[i]));
  const at = openingAt(p, w);
  if (p.width <= 0) throw new Error('Choose a positive opening width.');
  if (at - p.width / 2 < .5 - 1e-8 || at + p.width / 2 > length - .5 + 1e-8) throw new Error('The opening must fit its wall with half a foot clear on each side.');
  if (p.sill < 0 || p.head <= p.sill) throw new Error('Keep the opening sill above the floor and below its head.');
  if (w.gable) { if (p.head > (w.maxHead ?? Infinity) + 1e-8) throw new Error('Keep the opening below the clipped gable height.'); return; }
  const floor = openingFloor(b, w, p.at).offset, level = b.levels.find(l => l.id === w.level);
  if (p.head + floor > (w.height || level?.ceiling || 8) + 1e-8) throw new Error('The opening must fit below the wall top.');
}
