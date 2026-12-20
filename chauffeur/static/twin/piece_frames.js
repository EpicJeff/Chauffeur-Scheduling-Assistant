// Piece-local feet (x, y, height), with a right-handed plan yaw. No THREE:
// the atlas worker and host resolver must be able to import this graph.
import { runFrame, floorPiece, floorPieceFrame } from './kitchen_runs.js';
import { allPorches } from './gutter_presence.js';
import { porchFireplaceFrame } from './porch_fireplaces.js';
import { porchStairFrame } from './porch_stairs.js';
import { porchDoorFrame } from './porch_doors.js';
import { groundAt } from './twin_ground.js';

export const PIECE_KINDS = ['run', 'porch', 'porch_fireplace', 'porch_post', 'porch_stair', 'porch_door', 'stair', 'chimney'];
export const SITE_PIECE_KINDS = ['pad','retaining_wall','fence','pool','spa','fire_pit','yard_fireplace'];
const live = p => p && !['ghost', 'proposal'].includes(p.state);
const frame = (origin, axis, level) => ({origin, yaw_deg: Math.atan2(axis[1], axis[0]) * 180 / Math.PI, level});
export const pieceIdentity = ref => JSON.stringify([ref?.kind, ref?.id, ref?.porch ?? null,...(ref?.site===true?[true,ref.segment ?? null]:[])]);

export function pieceIdentities(plan) {
  return {site:{pieceIdentities:new Set(sitePieceRefs(plan).map(pieceIdentity))},buildings:(plan.buildings || []).map(b=>{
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
  if(ref?.site===true)return sitePieceRecord(b,ref);
  if (!ref || !PIECE_KINDS.includes(ref.kind)) return null;
  if (ref.kind === 'porch') return allPorches(b).find(p=>p.id===ref.id) || null;
  if (ref.kind.startsWith('porch_')) return allPorches(b).find(p=>p.id===ref.porch)?.[
    {porch_post:'columns',porch_stair:'stairs',porch_door:'doors',porch_fireplace:'fireplaces'}[ref.kind]]?.find(p=>p.id===ref.id) || null;
  return b[{run:'runs',stair:'stairs',chimney:'chimneys'}[ref.kind]]?.find(p=>p.id===ref.id) || null;
}

export function pieceFrame(building, ref) {
  if(ref?.site===true)return sitePieceFrame(building,ref);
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

function segmentChanges(before, after) {
  const changes=new Map();
  for(const [collection,field,kind,closed] of [['fence','polyline','fence',false],['hardscape','points','pad',false],['terraces','polygon','retaining_wall',true]]) {
    for(const old of rows(before.site?.[collection])) {
      const next=rows(after.site?.[collection]).find(p=>p.id===old.id),a=old[field] || [],b=next?.[field] || [];
      if(!a.length || !b.length || Math.abs(a.length-b.length)!==1)continue;
      const inserting=b.length>a.length,[longer,shorter]=inserting?[b,a]:[a,b];
      const vertex=longer.findIndex((_,i)=>JSON.stringify(longer.filter((_,j)=>j!==i))===JSON.stringify(shorter));
      if(vertex<0)continue;
      const segments=p=>Array.from({length:closed?p.length:p.length-1},(_,i)=>[p[i],p[(i+1)%p.length]]);
      const oldSegments=segments(a),newSegments=segments(b),mapping=new Map();
      oldSegments.forEach((ends,i)=>{
        const match=newSegments.findIndex(pair=>JSON.stringify(pair)===JSON.stringify(ends));
        if(match>=0)mapping.set(i,[match]);
        else if(inserting)mapping.set(i,[(vertex-1+b.length)%b.length,vertex]);
        // Terrace edge records follow terrain_tools' outgoing edges.splice.
        else {const removed=closed?vertex:Math.max(0,vertex-1);mapping.set(i,i===removed?[]:[i>removed?i-1:i]);}
      });
      changes.set(JSON.stringify([kind,old.id]),mapping);
    }
  }
  return changes;
}

function polygonFrameChanges(before, after) {
  const changes=new Map();
  for(const ref of sitePieceRefs(before)) {
    if(!['pad','pool','spa'].includes(ref.kind)||'segment' in ref)continue;
    const a=sitePieceRecord(before,ref).polygon || [],b=sitePieceRecord(after,ref)?.polygon || [];
    if(JSON.stringify(a)===JSON.stringify(b))continue;
    const old=pieceFrame(before,ref),next=pieceFrame(after,ref);
    if(!old||!next||old.yaw_deg===next.yaw_deg&&old.origin.every((v,i)=>v===next.origin[i]))continue;
    const turn={yaw_deg:next.yaw_deg-old.yaw_deg};
    const follows=(p,i)=>{const d=pieceVector(turn,[p[0]-a[0][0],p[1]-a[0][1],0]);
      return Math.hypot(b[0][0]+d[0]-b[i][0],b[0][1]+d[1]-b[i][1])<=1e-7;};
    // The same polygon moved rigidly: keep every local host record untouched.
    if(a.length===b.length&&a.every(follows))continue;
    changes.set(JSON.stringify([ref.kind,ref.id]),[old,next]);
  }
  return changes;
}

// Cascade only real deletions. A lost/ghost frame is a check, not deletion.
export function cascadePieceItems(before, after, {reindexSite=true}={}) {
  const exists = (b,ref) => b.pieceIdentities ? b.pieceIdentities.has(pieceIdentity(ref)) : !!pieceRecord(b,ref);
  const siteExists=(p,r)=>p.site?.pieceIdentities ? p.site.pieceIdentities.has(pieceIdentity(r)) : !!sitePieceRecord(p,r)&&siteSegmentExists(p,r);
  const changes=reindexSite?segmentChanges(before,after):new Map();
  const polygonFrames=reindexSite?polygonFrameChanges(before,after):new Map();
  const keepSegment=(r,point,vectors=[])=>{
    if(!r?.site)return true;
    const frames=!('segment' in r)&&polygonFrames.get(JSON.stringify([r.kind,r.id]));
    if(frames&&point){const [old,next]=frames,inverse={yaw_deg:-next.yaw_deg},world=pieceVector(old,point);
      point.splice(0,3,...pieceVector(inverse,world.map((v,i)=>old.origin[i]+v-next.origin[i])));
      for(const v of vectors)if(v)v.splice(0,3,...pieceVector(inverse,pieceVector(old,v)));
    }
    const choices=changes.get(JSON.stringify([r.kind,r.id]))?.get(r.segment);
    if(!choices)return true;if(!choices.length)return false;
    const old=pieceFrame(before,r),world=old&&point?pieceVector(old,point).map((v,i)=>old.origin[i]+v):null;let target=choices[0];
    if(world&&choices.length===2){
      const record=sitePieceRecord(after,r),points=record.polyline || record.points || record.polygon;
      const distance=segment=>{const a=points[segment],b=points[(segment+1)%points.length],d=b.map((v,i)=>v-a[i]);
        const t=Math.max(0,Math.min(1,d.reduce((s,v,i)=>s+(world[i]-a[i])*v,0)/(d.reduce((s,v)=>s+v*v,0)||1)));
        return d.reduce((s,v,i)=>s+(world[i]-a[i]-t*v)**2,0);};
      // Clamped segment projections; strict comparison keeps ties on half 1.
      if(distance(choices[1])<distance(choices[0]))target=choices[1];
    }
    r.segment=target;
    const next=old&&point?pieceFrame(after,r):null;
    if(next&&(old.yaw_deg!==next.yaw_deg||old.origin.some((v,i)=>v!==next.origin[i]))){
      const record=sitePieceRecord(after,r),points=record.polyline || record.points || record.polygon,a=points[target],b=points[(target+1)%points.length];
      const along=pieceVector({yaw_deg:-next.yaw_deg},world.map((v,i)=>v-next.origin[i]))[0];
      // Keep across, height and vectors relative to the turned face.
      point[0]=Math.max(0,Math.min(Math.hypot(b[0]-a[0],b[1]-a[1]),along));
    }
    return true;
  };
  for(const list of ['furniture','devices'])if(after.site?.[list])after.site[list]=after.site[list].filter(i=>{
    const r=i.host?.piece,wasPresent=r?.site&&siteExists(before,r);
    return keepSegment(r,i.host?.at,[i.host?.normal])&&(!wasPresent || siteExists(after,r));
  });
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
    if(h.site===true){Object.assign(ref,{site:true},h.segment!==undefined?{segment:h.segment}:{});const wasPresent=siteExists(before,ref);if(!keepSegment(ref,anchor.local,[anchor.normal,anchor.facing]))return true;if(ref.segment!==undefined)h.segment=ref.segment;return wasPresent&&!siteExists(after,ref);}
    const old=before.buildings?.find(b=>b.id===h.building),next=after.buildings?.find(b=>b.id===h.building);
    return old && exists(old,ref) && (!next || !exists(next,ref));
  };
  for (const [entity,rows] of Object.entries(after.light_fixtures || {}))
    after.light_fixtures[entity]=rows.filter(f=>![f.anchor,...f.anchors || []].some(deleted));
}

const rows=value=>Array.isArray(value)?value:value?[value]:[];
export function sitePieceRecord(plan,ref){
  if(ref?.site!==true || !SITE_PIECE_KINDS.includes(ref.kind) || typeof ref.id!=='string')return null;
  const s=plan?.site || {},k=ref.kind;
  const list=k==='pool'?rows(s.pool):k==='spa'?(s.pool?.features || []).filter(f=>f.kind==='spa'):
    k==='fence'?rows(s.fence):k==='fire_pit'?rows(s.fire_pit):k==='yard_fireplace'?s.fireplaces || []:
    k==='retaining_wall'?s.terraces || []:[...s.terraces || [],...(s.hardscape || []).filter(p=>p.kind==null || p.kind==='pad' || p.kind==='path')];
  const matches=list.filter(p=>p.id===ref.id);return matches.length===1?matches[0]:null;
}
export function siteSegmentExists(plan,ref){
  const p=sitePieceRecord(plan,ref);if(!p)return false;
  const path=ref.kind==='pad'&&p.kind==='path';
  if(!['fence','retaining_wall'].includes(ref.kind)&&!path)return !('segment' in ref);
  const points=p[path?'points':ref.kind==='fence'?'polyline':'polygon'] || [];
  return Number.isInteger(ref.segment)&&ref.segment>=0&&ref.segment<points.length-(ref.kind==='fence'||path?1:0)&&(ref.kind!=='retaining_wall'||!!p.edges?.[ref.segment]?.wall&&p.edges[ref.segment].edge==='sharp');
}
export function sitePieceRefs(plan){
  const s=plan.site || {},refs=[];
  for(const [kind,list] of [['pad',[...s.terraces || [],...(s.hardscape || []).filter(p=>p.kind==null||p.kind==='pad'||p.kind==='path')]],
    ['retaining_wall',s.terraces || []],['fence',rows(s.fence)],['pool',rows(s.pool)],['spa',(s.pool?.features || []).filter(p=>p.kind==='spa')],
    ['fire_pit',rows(s.fire_pit)],['yard_fireplace',s.fireplaces || []]])for(const p of list)if(p.id){
      if(['fence','retaining_wall'].includes(kind)||kind==='pad'&&p.kind==='path')for(let segment=0;segment<(p[p.kind==='path'?'points':kind==='fence'?'polyline':'polygon'] || []).length-(kind==='fence'||p.kind==='path'?1:0);segment++){const ref={kind,id:p.id,site:true,segment};if(siteSegmentExists(plan,ref))refs.push(ref);}
      else refs.push({kind,id:p.id,site:true});
    }
  return refs;
}
export function sitePieceFrame(plan,ref){
  const p=sitePieceRecord(plan,ref);if(!live(p)||!siteSegmentExists(plan,ref))return null;
  const s=plan.site,k=ref.kind,ground=at=>groundAt(plan,...at);
  if(k==='spa'&&!live(s.pool))return null;
  if(k==='pad'&&p.kind==='path'){
    // Swept paving: authored segment start on draped ground + elevation.
    const a=p.points[ref.segment],b=p.points[ref.segment+1];
    return Math.hypot(b[0]-a[0],b[1]-a[1])>1e-9?frame([...a,ground(a)+(p.elevation || 0)],b.map((v,i)=>v-a[i]),null):null;
  }
  if(['fence','retaining_wall'].includes(k)){
    const points=p[k==='fence'?'polyline':'polygon'],i=ref.segment,a=points[i],b=points[(i+1)%points.length];
    if(Math.hypot(b[0]-a[0],b[1]-a[1])<1e-9 || k==='retaining_wall'&&!p.edges?.[i]?.wall)return null;
    // Fence: segment start at draped ground + elevation. Retaining wall:
    // terrace edge start at pad surface, the generator's top datum.
    return frame([...a,ground(a)+(k==='fence'?p.elevation || 0:0)],b.map((v,j)=>v-a[j]),null);
  }
  if(['pad','pool','spa'].includes(k)){
    const points=p.polygon;if(!points || points.length<3 || Math.hypot(...points[1].map((v,j)=>v-points[0][j]))<1e-9)return null;
    // Pad: first polygon vertex on draped ground/elevation. Pool/spa:
    // first outline vertex at shared pool datum; coping is local z.
    const datum=['pool','spa'].includes(k)?s.pool.polygon[0]:points[0],elevation=['pool','spa'].includes(k)?s.pool.elevation || 0:p.elevation || 0;
    const seat=['pool','spa'].includes(k)&&(s.pool.coping ?? 1)>0?.12:0;
    return frame([...points[0],ground(datum)+elevation-seat],points[1].map((v,j)=>v-points[0][j]),null);
  }
  if(k==='yard_fireplace'){
    // Footprint centre at highest body corner, same floor as its generator.
    const w=(p.width_ft ?? 6)/2,d=(p.depth_ft ?? 3)/2,f={yaw_deg:p.rotation || 0};
    const heights=[[-w,-d],[w,-d],[w,d],[-w,d]].map(q=>{const v=pieceVector(f,[...q,0]);return ground([p.at[0]+v[0],p.at[1]+v[1]]);});
    return {origin:[...p.at,Math.max(...heights)],yaw_deg:p.rotation || 0,level:null};
  }
  // Fire pit: ring centroid on ground + elevation, yaw authored on the ring.
  const at=p.polygon?.length?[0,1].map(i=>p.polygon.reduce((sum,q)=>sum+q[i]/p.polygon.length,0)):p.at;
  return at?{origin:[...at,ground(at)+(p.elevation || 0)],yaw_deg:p.rotation || 0,level:null}:null;
}
