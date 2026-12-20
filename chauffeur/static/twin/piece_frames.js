// Piece-local feet (x, y, height), with a right-handed plan yaw. No THREE:
// the atlas worker and host resolver must be able to import this graph.
import { runFrame, floorPiece, floorPieceFrame } from './kitchen_runs.js';
import { allPorches } from './gutter_presence.js';
import { porchFireplaceFrame } from './porch_fireplaces.js';
import { porchStairFrame } from './porch_stairs.js';
import { porchDoorFrame } from './porch_doors.js';

export const PIECE_KINDS = ['run', 'porch', 'porch_fireplace', 'porch_post', 'porch_stair', 'porch_door', 'stair', 'chimney'];
const live = p => p && !['ghost', 'proposal'].includes(p.state);
const frame = (origin, axis, level) => ({origin, yaw_deg: Math.atan2(axis[1], axis[0]) * 180 / Math.PI, level});
export const pieceIdentity = ref => JSON.stringify([ref?.kind, ref?.id, ref?.porch ?? null]);

export function pieceIdentities(plan) {
  return {buildings:(plan.buildings || []).map(b=>{
    const refs=[];
    for(const [kind,list] of [['run','runs'],['stair','stairs'],['chimney','chimneys']])
      for(const p of b[list] || [])if(p.id)refs.push({kind,id:p.id});
    for(const p of allPorches(b))if(p.id) {
      refs.push({kind:'porch',id:p.id});
      for(const [kind,list] of [['porch_post','columns'],['porch_stair','stairs'],['porch_door','doors'],['porch_fireplace','fireplaces']])
        for(const child of p[list] || [])if(child.id)refs.push({kind,id:child.id,porch:p.id});
    }
    return {id:b.id,pieceIdentities:new Set(refs.map(pieceIdentity))};
  })};
}

export function pieceRecord(b, ref) {
  if (!ref || !PIECE_KINDS.includes(ref.kind)) return null;
  if (ref.kind === 'porch') return allPorches(b).find(p=>p.id===ref.id) || null;
  if (ref.kind.startsWith('porch_')) return allPorches(b).find(p=>p.id===ref.porch)?.[
    {porch_post:'columns',porch_stair:'stairs',porch_door:'doors',porch_fireplace:'fireplaces'}[ref.kind]]?.find(p=>p.id===ref.id) || null;
  return b[{run:'runs',stair:'stairs',chimney:'chimneys'}[ref.kind]]?.find(p=>p.id===ref.id) || null;
}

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
  if (ref.kind === 'porch' || ref.kind.startsWith('porch_')) {
    const porchId = ref.kind === 'porch' ? ref.id : ref.porch;
    if (typeof porchId !== 'string') return null;
    const po = allPorches(building).find(p => p.id === porchId && live(p));
    const room = building.rooms?.find(p => p.id === porchId);
    if (!po || room && !live(room)) return null;
    const level = room?.level ?? po.level ?? first?.id;
    const floor = (po.floor ?? building.levels?.find(l => l.id === level)?.elevation ?? 0) + (room?.floor_offset_ft || 0);
    if (ref.kind === 'porch') {
      const polygon = po.polygon || room?.polygon;
      return polygon?.length >= 3 && Math.hypot(...polygon[1].map((v,i)=>v-polygon[0][i])) > 1e-9
        ? frame([...polygon[0],floor],polygon[1].map((v,i)=>v-polygon[0][i]),level) : null;
    }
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

// A wall merge may reverse a run frame while its physical face stays put.
// Contract mirror of server reframe_piece_items; wall merges are server-authoritative, so only tests import this.
export function reframePieceItems(building, before, ref, fixtures = []) {
  const old = pieceFrame(before, ref), next = pieceFrame(building, ref);
  if (!old || !next) return;
  const inverse = {yaw_deg:-next.yaw_deg};
  const point = at => {
    const v=pieceVector(old,at);
    return pieceVector(inverse,v.map((x,i)=>old.origin[i]+x-next.origin[i]));
  };
  const vector = v => pieceVector(inverse,pieceVector(old,v));
  for (const item of [...building.items || [], ...building.devices || []]) {
    const h=item.host;
    if (!h?.piece || pieceIdentity(h.piece)!==pieceIdentity(ref)) continue;
    h.at=point(h.at);h.normal=vector(h.normal);
  }
  for (const fixture of fixtures) for (const anchor of [fixture.anchor,...fixture.anchors || []]) {
    const h=anchor?.host;
    if (h?.kind!=='piece' || h.building!==building.id || h.piece_kind!==ref.kind || h.id!==ref.id || h.porch!==ref.porch) continue;
    anchor.local=point(anchor.local);
    for (const field of ['normal','facing']) if (anchor[field]) anchor[field]=vector(anchor[field]);
  }
}

// Cascade only real deletions. A lost/ghost frame is a check, not deletion.
export function cascadePieceItems(before, after) {
  const exists = (b,ref) => b.pieceIdentities ? b.pieceIdentities.has(pieceIdentity(ref)) : !!pieceRecord(b,ref);
  for (const b of after.buildings || []) {
    const old=before.buildings?.find(p=>p.id===b.id);
    if (old) {
      const prior=new Set();
      for (const list of ['items','devices']) if (b[list]) {
        b[list]=b[list].filter(i=>{
          if (!i.host?.piece || !exists(old,i.host.piece) || exists(b,i.host.piece)) return true;
          prior.add(i.id); return false;
        });
      }
      for(const key of ['flags','checked_flags'])if(b[key])b[key]=b[key].filter(f=>!prior.has(f.piece));
    }
  }
  const deleted = anchor => {
    const h=anchor?.host;if(h?.kind!=='piece')return false;
    const ref={kind:h.piece_kind,id:h.id,...(h.porch?{porch:h.porch}:{})};
    const old=before.buildings?.find(b=>b.id===h.building),next=after.buildings?.find(b=>b.id===h.building);
    return old && exists(old,ref) && (!next || !exists(next,ref));
  };
  for (const [entity,rows] of Object.entries(after.light_fixtures || {}))
    after.light_fixtures[entity]=rows.filter(f=>![f.anchor,...f.anchors || []].some(deleted));
}
