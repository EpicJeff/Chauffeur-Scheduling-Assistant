// Resolve flat-model hosts in building-local feet: x, y, then height.
// Keep these rules in step with services/twin_model_hosts.world_point.
// Outdoor parking follows the lot surface rather than the building platform.
import { buildingBase } from './twin_ground.js';
import { roomFloor, openingFloor } from './twin_floors.js';
import { roomFireplace } from './room_fireplaces.js';
import { pieceFrame, pieceVector, pieceIdentity } from './piece_frames.js';
// Match services/twin_model_hosts.same_host_surface. Position and side are
// coordinates on a surface; a legacy tilt only blocks changing its identity.
export function sameHostSurface(before, after) {
  if (!before || !after || typeof before !== 'object' || typeof after !== 'object'
      || Array.isArray(before) || Array.isArray(after)) return false;
  const keys = ['wall', 'floor', 'ceiling', 'roof', 'ground', 'opening', 'yard_room', 'fireplace', 'piece'];
  const old = keys.filter(key => key in before), next = keys.filter(key => key in after);
  return old.length === 1 && next.length === 1 && old[0] === next[0]
    && (old[0] === 'piece' ? pieceIdentity(before.piece) === pieceIdentity(after.piece) : before[old[0]] === after[next[0]]);
}
// Free building objects retain their building-local position when unhosted.
// `position` includes height; old at-only records use their level elevation.
export function freeObjectPoint(building, piece) {
  const at = piece.position || piece.at || [0, 0];
  const level = building.levels?.find(l => l.id === piece.level);
  return [at[0], at[1], at[2] ?? level?.elevation ?? 0];
}
export function parkingPoint(building, piece, plan, offset = 0, groundAt = () => 0) {
  const point=hostPoint(building,piece.host,offset);
  if(piece.host.ground){
    const a=(building.rotation || 0)*Math.PI/180,p=building.position || [0,0];
    const x=p[0]+Math.cos(a)*point[0]-Math.sin(a)*point[1],y=p[1]+Math.sin(a)*point[0]+Math.cos(a)*point[1];
    point[2]+=groundAt(plan,x,y)-buildingBase(plan,building);
  }
  return point;
}
export function hostPoint(building, host, offset = 0) {
  if ('piece' in host) {
    const frame = pieceFrame(building,host.piece);
    if (!frame) throw new Error('The host piece is missing.');
    const at=pieceVector(frame,host.at), normal=pieceVector(frame,host.normal);
    return frame.origin.map((v,i)=>v+at[i]+normal[i]*offset);
  }
  if ('fireplace' in host) {
    const fp = (building.fireplaces || []).find(f => f.id === host.fireplace && f.state !== 'ghost');
    if (!fp) throw new Error('The host fireplace is missing.');
    const parsed = roomFireplace(fp);
    return hostPoint(building, { ...fp.host, at: fp.at + host.at, z: host.z },
      offset + (parsed.placement === 'breast' ? parsed.depth_ft : 0));
  }
  if (host.ground === true) return [...host.at, offset];
  const wall = (building.walls || []).find(w => w.id === host.wall && w.state !== 'ghost');
  const room = (building.rooms || []).find(r => r.id === (host.floor ?? host.ceiling) && r.state !== 'ghost');
  const roof = (building.roofs || []).find(r => r.id === host.roof && r.state !== 'ghost');
  const surface = 'wall' in host ? wall : 'floor' in host || 'ceiling' in host ? room : roof;
  if (!surface) throw new Error('The host surface is missing.');
  const level = (building.levels || []).find(l => l.id === surface.level) || {};
  const elevation = level.elevation || 0;
  if (room && ('floor' in host || 'ceiling' in host)) {
    const xs = room.polygon.map(p => p[0]), ys = room.polygon.map(p => p[1]);
    const x0 = Math.min(...xs), y0 = Math.min(...ys);
    return [x0 + host.u * (Math.max(...xs) - x0), y0 + host.v * (Math.max(...ys) - y0),
      'ceiling' in host ? elevation + (level.ceiling || 0) - offset : roomFloor(level, room) + offset];
  }
  let a, b;
  if (wall) [a, b] = [wall.from, wall.to];
  else if (Number.isInteger(host.edge) && host.edge >= 0 && host.edge < roof.area.length)
    [a, b] = [roof.area[host.edge], roof.area[(host.edge + 1) % roof.area.length]];
  if (!a || !b) throw new Error('The host surface has no length.');
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (!length) throw new Error('The host surface has no length.');
  const dx = (b[0] - a[0]) / length, dy = (b[1] - a[1]) / length;
  let x = a[0] + dx * host.at, y = a[1] + dy * host.at;
  if (wall) {
    if (['left', 'right'].includes(host.side)) {
      const distance = ((wall.thickness || 0) / 2 + offset) * (host.side === 'left' ? 1 : -1);
      x -= dy * distance; y += dx * distance;
    }
    const reference = 'width' in host && 'head' in host ? openingFloor(building, wall, host.at).offset : 0;
    return [x, y, elevation + reference + (host.sill ?? host.z ?? 0)];
  }
  return [x, y, (roof.plate || 0) + (host.z || 0) + offset];
}
