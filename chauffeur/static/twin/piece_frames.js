// Piece-local feet (x, y, height), with a right-handed plan yaw. No THREE:
// the atlas worker and host resolver must be able to import this graph.
import { runFrame, floorPiece, floorPieceFrame } from './kitchen_runs.js';
import { allPorches } from './gutter_presence.js';
import { porchFireplaceFrame } from './porch_fireplaces.js';
import { porchStairFrame } from './porch_stairs.js';
import { porchDoorFrame } from './porch_doors.js';

export const PIECE_KINDS = ['run', 'porch_fireplace', 'porch_post', 'porch_stair', 'porch_door', 'stair', 'chimney'];
const live = p => p && !['ghost', 'proposal'].includes(p.state);
const frame = (origin, axis, level) => ({origin, yaw_deg: Math.atan2(axis[1], axis[0]) * 180 / Math.PI, level});
export const pieceIdentity = ref => JSON.stringify([ref?.kind, ref?.id, ref?.porch ?? null]);

export function pieceFrame(building, ref) {
  if (!ref || !PIECE_KINDS.includes(ref.kind) || typeof ref.id !== 'string' || !live(building)) return null;
  const first = [...(building.levels || [])].sort((a,b) => a.elevation-b.elevation)[0];
  if (ref.kind === 'run') {
    const r = building.runs?.find(p => p.id === ref.id && live(p));
    if (!r) return null;
    const f = floorPiece(r) ? floorPieceFrame(building,r) : runFrame(building,r);
    if (!f) return null;
    // Floor runs: authored footprint centre. Wall runs: resolved start on
    // the wall face, unaffected by depth edits (same frame as run geometry).
    return frame([...(floorPiece(r) ? f.centre : f.face), f.floor], f.along, f.room?.level ?? f.wall?.level);
  }
  if (ref.kind.startsWith('porch_')) {
    if (typeof ref.porch !== 'string') return null;
    const po = allPorches(building).find(p => p.id === ref.porch && live(p));
    const room = building.rooms?.find(p => p.id === ref.porch);
    if (!po || room && !live(room)) return null;
    const level = room?.level ?? po.level ?? first?.id;
    const floor = (po.floor ?? building.levels?.find(l => l.id === level)?.elevation ?? 0) + (room?.floor_offset_ft || 0);
    const collection = {porch_post:'columns',porch_stair:'stairs',porch_door:'doors',porch_fireplace:'fireplaces'}[ref.kind];
    // Legacy index-derived pick refs are not stable record ids. Never mint one.
    const p = po[collection]?.find(p => p.id === ref.id && live(p));
    if (!p) return null;
    // Post: centre of its foot; size and roof-height edits leave it fixed.
    if (ref.kind === 'porch_post') return frame([...p.at, floor], [1,0], level);
    const sideRoom = room || {...po,kind:'porch',level};
    const f = ({porch_stair:porchStairFrame,porch_door:porchDoorFrame,porch_fireplace:porchFireplaceFrame}[ref.kind])(building,sideRoom,p);
    if (!f) return null;
    // Stair/door/fireplace: centre on the side line, at the porch floor.
    // Width changes grow around this point; fireplace depth never moves it.
    return frame([...f.a.map((v,i) => v+f.axis[i]*f.length/2),floor], f.axis, level);
  }
  const p = building[ref.kind === 'stair' ? 'stairs' : 'chimneys']?.find(p => p.id === ref.id && live(p));
  if (!p) return null;
  if (ref.kind === 'chimney') {
    // Chimney: footprint centre at building datum, independent of roof/top.
    return frame([...p.at,0],[1,0],first?.id);
  }
  // Interior stair: first flight's foot centre; width/riser edits stay put.
  const start = p.path?.length >= 3 ? p.path[0] : p.from;
  const end = p.path?.length >= 3 ? p.path[1] : p.to;
  if (!start || !end || Math.hypot(end[0]-start[0],end[1]-start[1]) < 1e-9) return null;
  return frame([...start,building.levels?.find(l=>l.id===p.level)?.elevation || 0],end.map((v,i)=>v-start[i]),p.level);
}

export function pieceVector(frame, vector) {
  const a=frame.yaw_deg*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
  return [c*vector[0]-s*vector[1],s*vector[0]+c*vector[1],vector[2]];
}

// Cascade only real deletions. A lost/ghost frame is a check, not deletion.
export function cascadePieceItems(before, after) {
  const exists = (b,ref) => {
    if (!ref || !PIECE_KINDS.includes(ref.kind)) return false;
    if (!ref.kind.startsWith('porch_')) return (b[ref.kind==='run'?'runs':ref.kind==='stair'?'stairs':'chimneys']||[]).some(p=>p.id===ref.id);
    const po=allPorches(b).find(p=>p.id===ref.porch);
    return !!po?.[{porch_post:'columns',porch_stair:'stairs',porch_door:'doors',porch_fireplace:'fireplaces'}[ref.kind]]?.some(p=>p.id===ref.id);
  };
  for (const b of after.buildings || []) {
    const old=before.buildings?.find(p=>p.id===b.id);
    if (old && b.items?.some(i=>i.host?.piece)) {
      const prior=new Set(b.items.map(i=>i.id));
      b.items=b.items.filter(i=>!i.host?.piece || !exists(old,i.host.piece) || exists(b,i.host.piece));
      for(const i of b.items)prior.delete(i.id);
      for(const key of ['flags','checked_flags'])if(b[key])b[key]=b[key].filter(f=>!prior.has(f.piece));
    }
  }
}
