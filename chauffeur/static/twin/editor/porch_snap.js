// Pure geometry rule for dragging a porch against or across outside walls.
// Mirrors the server's _snap_porch_corners / _porch_outline in
// services/twin_model_ops.py so the preview matches what the server saves.

const EPS = 1e-9;
const REACH = 1;
const MIN_SIZE = 4;

const REASON_NO_HOST = 'Draw the porch against an outside wall.';
const REASON_TOO_SMALL = 'A porch needs at least 4 by 4 feet.';
const REASON_CLIPPED_SMALL = 'Leave at least 4 ft of porch here, or end the drag at the wall.';
const REASON_TURN = 'A porch that turns a corner takes a Shed or no roof.';
const REASON_SHED_SHAPE = "This porch's shape is too irregular for a Shed. Choose None.";
const REASON_SHED_DEPTH = 'The sides of this porch differ too much in depth for one Shed. Choose None.';
const REASON_ENCLOSED = 'Draw the porch without enclosing a room.';
const REASON_CLOSED = 'Draw a closed porch without crossing its edges.';
const REASON_UNSETTLED = 'A porch corner lands just off another corner or wall: end it on that corner or at least 1 ft away.';
const REASON_ANGLED_ROOF = 'On an angled wall, choose None for the porch roof.';

const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const roundInch = v => Math.round(v * 12) / 12;

function clean(v) {
  if (Math.abs(v) < 1e-9) return 0;
  const twelfth = Math.round(v * 12) / 12;
  if (Math.abs(v - twelfth) < 1e-9) return Object.is(twelfth, -0) ? 0 : twelfth;
  const rounded = Math.round(v * 1e9) / 1e9;
  return Object.is(rounded, -0) ? 0 : rounded;
}

const cleanExact = v => (Object.is(v, -0) || Math.abs(v) < 1e-12 ? 0 : v);

function pointInPolygon(poly, [x, y]) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [ax, ay] = poly[j], [bx, by] = poly[i], dx = bx - ax, dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len2)) : 0;
    if (Math.hypot(x - ax - t * dx, y - ay - t * dy) < 1e-7) return true;
    if ((ay > y) !== (by > y) && x < ax + dx * (y - ay) / dy) inside = !inside;
  }
  return inside;
}

function polygonArea(poly) {
  let sum = 0;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    sum += poly[j][0] * poly[i][1] - poly[i][0] * poly[j][1];
  }
  return Math.abs(sum) / 2;
}

function outwardNormal(wall, len, uHat, uClamped, proj, press, drag, rooms) {
  const nLeft = [-uHat[1], uHat[0]];
  const nRight = [uHat[1], -uHat[0]];
  const inset = Math.min(0.25, len / 2);
  const uTest = Math.max(inset, Math.min(len - inset, uClamped));
  const pTest = [wall.from[0] + uTest * uHat[0], wall.from[1] + uTest * uHat[1]];
  const leftIn = rooms.some(r => pointInPolygon(r.polygon, [pTest[0] + 0.25 * nLeft[0], pTest[1] + 0.25 * nLeft[1]]));
  const rightIn = rooms.some(r => pointInPolygon(r.polygon, [pTest[0] + 0.25 * nRight[0], pTest[1] + 0.25 * nRight[1]]));
  if (leftIn && !rightIn) return nRight;
  if (rightIn && !leftIn) return nLeft;
  const dDrag = (drag[0] - proj[0]) * nLeft[0] + (drag[1] - proj[1]) * nLeft[1];
  if (Math.abs(dDrag) > EPS) return dDrag >= 0 ? nLeft : nRight;
  const dPress = (press[0] - proj[0]) * nLeft[0] + (press[1] - proj[1]) * nLeft[1];
  return dPress >= 0 ? nLeft : nRight;
}

export function snapPorchCorners(walls, joints, polygon) {
  const targetsAt = points => points.map(point => {
    let target = null;
    let exactAxes = [false, false];
    let bestDist = Infinity;
    for (const j of joints) {
      const d = dist(j, point);
      if (d < REACH && d < bestDist) {
        bestDist = d;
        target = j;
        exactAxes = [true, true];
      }
    }
    if (target === null) {
      let bestProj = null;
      let bestProjDist = Infinity;
      let bestProjExact = [false, false];
      for (const wall of walls) {
        if (wall.state === 'ghost' || wall.state === 'proposal') continue;
        const a = wall.from, b = wall.to;
        const vx = b[0] - a[0], vy = b[1] - a[1];
        const len2 = vx * vx + vy * vy;
        if (len2 <= EPS) continue;
        const t = ((point[0] - a[0]) * vx + (point[1] - a[1]) * vy) / len2;
        if (t <= 0 || t >= 1) continue;
        const projected = [a[0] + t * vx, a[1] + t * vy];
        const d = dist(point, projected);
        if (d < REACH && d < bestProjDist) {
          bestProjDist = d;
          bestProj = projected;
          bestProjExact = [vx === 0, vy === 0];
        }
      }
      if (bestProj !== null) {
        target = bestProj;
        exactAxes = bestProjExact;
        let bestJoint = null;
        let bestJointDist = Infinity;
        for (const j of joints) {
          const d = dist(j, target);
          if (d < REACH && d < bestJointDist) {
            bestJointDist = d;
            bestJoint = j;
          }
        }
        if (bestJoint !== null) {
          target = bestJoint;
          exactAxes = [true, true];
        }
      }
    }
    return target ? { point: target, exact: exactAxes } : null;
  });

  let cleaned;
  for (let pass = 0; pass < 4; pass++) {
    const targets = targetsAt(polygon);
    const snapped = polygon.map(p => [p[0], p[1]]);
    const exact = polygon.map(() => [false, false]);
    for (const axis of [0, 1]) {
      const remaining = new Set(polygon.map((_, i) => i));
      for (let index = 0; index < polygon.length; index++) {
        if (!remaining.has(index)) continue;
        const shared = [...remaining].sort((a, b) => a - b)
          .filter(i => Math.abs(polygon[i][axis] - polygon[index][axis]) <= EPS);
        for (const i of shared) remaining.delete(i);
        let candidates = shared.filter(i => targets[i] !== null);
        if (candidates.length) {
          // Prefer an actual move on this axis over an on-wall zero move.
          const moving = candidates.filter(i => Math.abs(polygon[i][axis] - targets[i].point[axis]) > EPS);
          if (moving.length) candidates = moving;
          let nearest = candidates[0];
          let bestD = dist(polygon[nearest], targets[nearest].point);
          for (let k = 1; k < candidates.length; k++) {
            const idx = candidates[k];
            const d = dist(polygon[idx], targets[idx].point);
            if (d < bestD) {
              bestD = d;
              nearest = idx;
            }
          }
          for (const i of shared) {
            snapped[i][axis] = targets[nearest].point[axis];
            exact[i][axis] = targets[nearest].exact[axis];
          }
        }
      }
    }

    cleaned = snapped.map((p, i) => [
      exact[i][0] ? cleanExact(p[0]) : clean(p[0]),
      exact[i][1] ? cleanExact(p[1]) : clean(p[1]),
    ]);
    const nextTargets = targetsAt(cleaned);
    if (cleaned.every((p, i) => !nextTargets[i] || dist(p, nextTargets[i].point) <= EPS)) break;
    if (pass === 3) return null;
    polygon = cleaned;
  }

  const outline = [];
  for (const point of cleaned) {
    if (!outline.length || Math.abs(point[0] - outline[outline.length - 1][0]) > EPS
      || Math.abs(point[1] - outline[outline.length - 1][1]) > EPS) {
      outline.push(point);
    }
  }
  if (outline.length > 1
    && Math.abs(outline[0][0] - outline[outline.length - 1][0]) <= EPS
    && Math.abs(outline[0][1] - outline[outline.length - 1][1]) <= EPS) {
    outline.pop();
  }
  return outline;
}

// Planar arrangement difference, mirrored in services/twin_porch_clip.py.
const cross = (a,b) => a[0]*b[1]-a[1]*b[0];
const delta = (a,b) => b.map((v,i)=>v-a[i]);
const signedArea = poly => poly.reduce((sum,p,i)=>sum+cross(p,poly[(i+1)%poly.length]),0)/2;
function inside(poly, [x,y]) {
  let result=false;
  for(let i=0;i<poly.length;i++) {
    const a=poly[i], b=poly[(i+1)%poly.length];
    if((a[1]>y)!==(b[1]>y) && x<a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1])) result=!result;
  }
  return result;
}
function simplify(poly) {
  poly=poly.filter((p,i)=>dist(p,poly[(i+poly.length-1)%poly.length])>EPS);
  while(poly.length>2) {
    const keep=poly.filter((b,i)=>Math.abs(cross(delta(poly[(i+poly.length-1)%poly.length],b),delta(b,poly[(i+1)%poly.length])))>EPS);
    if(keep.length===poly.length) break;
    poly=keep;
  }
  return poly;
}
// Make a sub-foot gap along the middle of a long edge visible to the corner
// snap. These collinear seam points disappear when we trace the boundary again.
function seamPoints(poly, rooms) {
  return poly.flatMap((a,i)=>{
    const b=poly[(i+1)%poly.length], vector=delta(a,b), length2=vector[0]**2+vector[1]**2;
    const cuts=new Map([[0,a]]);
    if(length2>EPS) for(const room of rooms) for(const corner of room) {
      const t=((corner[0]-a[0])*vector[0]+(corner[1]-a[1])*vector[1])/length2;
      const p=a.map((v,j)=>v+t*vector[j]), distance=dist(p,corner);
      if(t>EPS&&t<1-EPS&&distance>EPS&&distance<REACH) cuts.set(t,p);
    }
    return [...cuts].sort(([a],[b])=>a-b).map(([,p])=>p);
  });
}
function difference(polygon, rooms) {
  const bounds=[0,1].map(i=>[Math.min(...polygon.map(p=>p[i])),Math.max(...polygon.map(p=>p[i]))]);
  rooms=rooms.filter(r=>[0,1].every(i=>Math.min(...r.map(p=>p[i]))<bounds[i][1]&&Math.max(...r.map(p=>p[i]))>bounds[i][0]));
  const occupied=p=>inside(polygon,p)&&!rooms.some(room=>inside(room,p));
  const edges=[polygon,...rooms].flatMap(poly=>poly.map((a,i)=>[a,poly[(i+1)%poly.length]]).filter(([a,b])=>dist(a,b)>EPS));
  const key=p=>p.map(v=>Math.round(v*1e8)).join(',');
  const points=new Map(), boundary=new Map();
  for(const [a,b] of edges) {
    const v=delta(a,b), length2=v[0]**2+v[1]**2, length=Math.sqrt(length2), cuts=[0,1];
    for(const [c,d] of edges) {
      const w=delta(c,d), between=delta(a,c), den=cross(v,w);
      if(Math.abs(den)>EPS) {
        const t=cross(between,w)/den, u=cross(between,v)/den;
        if(t>=-EPS && t<=1+EPS && u>=-EPS && u<=1+EPS) cuts.push(Math.max(0,Math.min(1,t)));
      } else if(Math.abs(cross(v,between))<EPS) {
        for(const p of [c,d]) {
          const t=((p[0]-a[0])*v[0]+(p[1]-a[1])*v[1])/length2;
          if(t>0&&t<1) cuts.push(t);
        }
      }
    }
    const ordered=[...new Set(cuts)].sort((x,y)=>x-y);
    for(let i=0;i<ordered.length-1;i++) {
      const lo=ordered[i], hi=ordered[i+1];
      if((hi-lo)*length<EPS) continue;
      const at=t=>t===0?[...a]:t===1?[...b]:a.map((x,j)=>x+t*v[j]);
      let p=at(lo), q=at(hi);
      const middle=p.map((x,j)=>(x+q[j])/2), reach=Math.min(1e-7,dist(p,q)*1e-4);
      const n=[-v[1]/length*reach,v[0]/length*reach];
      const left=occupied(middle.map((x,j)=>x+n[j])), right=occupied(middle.map((x,j)=>x-n[j]));
      if(left===right) continue;
      if(!left) [p,q]=[q,p];
      const ka=key(p), kb=key(q);
      if(!points.has(ka)) points.set(ka,p);
      if(!points.has(kb)) points.set(kb,q);
      boundary.set(ka+';'+kb,[ka,kb]);
    }
  }
  const rings=[];
  while(boundary.size) {
    const [start,first]=boundary.values().next().value;
    boundary.delete(start+';'+first);
    let current=first, previous=start, closed=false;
    let ring=[points.get(start)];
    for(let budget=edges.length**2+1;budget>0;budget--) {
      if(current===start) {closed=true;break;}
      ring.push(points.get(current));
      const choices=[...boundary.values()].filter(([a])=>a===current).map(([,b])=>b);
      if(!choices.length) return null;
      const incoming=delta(points.get(previous),points.get(current));
      const turn=end=>{
        const outgoing=delta(points.get(current),points.get(end));
        return Math.atan2(cross(incoming,outgoing),incoming[0]*outgoing[0]+incoming[1]*outgoing[1]);
      };
      choices.sort((a,b)=>turn(b)-turn(a));
      const end=choices[0]; boundary.delete(current+';'+end);
      previous=current;current=end;
    }
    if(!closed) return null;
    ring=simplify(ring);
    if(ring.length>=3&&Math.abs(signedArea(ring))>EPS) rings.push(ring);
  }
  return rings;
}
function tooThin(poly, host) {
  const length=dist(host.from,host.to), u=delta(host.from,host.to).map(v=>v/length), v=[-u[1],u[0]];
  const local=poly.map(p=>[u,v].map(axis=>Math.round(((p[0]-host.from[0])*axis[0]+(p[1]-host.from[1])*axis[1])*1e8)/1e8));
  if([0,1].some(i=>Math.max(...local.map(p=>p[i]))-Math.min(...local.map(p=>p[i]))<MIN_SIZE-EPS)) return true;
  const edges=local.map((a,i)=>[a,local[(i+1)%local.length]]);
  if(edges.some(([a,b])=>Math.abs(a[0]-b[0])>EPS&&Math.abs(a[1]-b[1])>EPS)) return false;
  for(const axis of [0,1]) {
    const cuts=[...new Set(local.map(p=>p[axis]))].sort((a,b)=>a-b);
    for(let i=0;i<cuts.length-1;i++) {
      const mid=(cuts[i]+cuts[i+1])/2;
      const spans=edges.filter(([a,b])=>Math.min(a[axis],b[axis])<mid&&mid<Math.max(a[axis],b[axis]))
        .map(([a,b])=>a[1-axis]+(mid-a[axis])*(b[1-axis]-a[1-axis])/(b[axis]-a[axis])).sort((a,b)=>a-b);
      for(let j=0;j<spans.length;j+=2) if(spans[j+1]-spans[j]<MIN_SIZE-EPS) return true;
    }
  }
  return false;
}

function segmentOverlap(a, b, c, d) {
  const length=dist(a,b);
  if(length<=EPS) return null;
  const axis=delta(a,b).map(v=>v/length);
  if([c,d].some(p=>Math.abs(cross(axis,delta(a,p)))>EPS)) return null;
  const ends=[c,d].map(p=>(p[0]-a[0])*axis[0]+(p[1]-a[1])*axis[1]).sort((x,y)=>x-y);
  const lo=Math.max(0,ends[0]), hi=Math.min(length,ends[1]);
  return hi-lo>EPS?[lo,hi]:null;
}

function collinearOverlap(wall, polygon) {
  return polygon.reduce((total,c,i)=>{
    const span=segmentOverlap(wall.from,wall.to,c,polygon[(i+1)%polygon.length]);
    return total+(span?span[1]-span[0]:0);
  },0);
}

// Refuse points behind the host or open backs/interior gaps on its line.
// The settled room sharing the host defines inward, independent of wall/room
// winding. Use a unit axis so EPS measures feet, as in _porch_turns_corner.
// Host-line edges need some outside-wall coverage with no interior gap;
// uncovered ends beyond the first/last covered stretch are allowed.
export function porchTurnsCorner(polygon, host, rooms, outside=null) {
  const a=host.from, b=host.to, length=dist(a,b);
  if(length<=EPS) return false;
  const axis=delta(a,b).map(v=>v/length);
  const solidRooms=rooms.filter(r=>r.kind!=='porch');
  for(const {polygon:room} of solidRooms) {
    const winding=signedArea(room);
    for(let i=0;i<room.length;i++) {
      const c=room[i], d=room[(i+1)%room.length];
      if(!segmentOverlap(a,b,c,d)) continue;
      const direction=axis[0]*(d[0]-c[0])+axis[1]*(d[1]-c[1]);
      const inward=winding*direction>0?1:-1;
      if(polygon.some(p=>inward*cross(axis,delta(a,p))>EPS)) return true;
    }
  }
  outside ??= solidRooms.flatMap(({polygon:room})=>room.map((from,i)=>({from,to:room[(i+1)%room.length]})));
  for(let i=0;i<polygon.length;i++) {
    const c=polygon[i], d=polygon[(i+1)%polygon.length];
    if([c,d].some(p=>Math.abs(cross(axis,delta(a,p)))>EPS)) continue;
    const spans=outside.map(w=>segmentOverlap(c,d,w.from,w.to)).filter(Boolean).sort((x,y)=>x[0]-y[0]||x[1]-y[1]);
    if(!spans.length) return true;
    let covered=spans[0][1];
    for(const [lo,hi] of spans.slice(1)) {
      if(lo>covered+EPS) return true;
      covered=Math.max(covered,hi);
    }
  }
  return false;
}

// Corner drawing and the server's unhosted fallback prefer a roofable contact.
// All contacts here belong to this one outline; the roof never changes pieces.
export function porchHost(polygon, walls, rooms, roof='none') {
  const outside=walls.filter(w=>w.exterior&&w.kind!=='separator'&&w.state!=='ghost'&&w.state!=='proposal');
  const settled=rooms.filter(r=>r.state!=='ghost'&&r.state!=='proposal');
  const shared=outside.map(wall=>({wall,contact:collinearOverlap(wall,polygon)}))
    .filter(row=>row.contact>EPS).sort((a,b)=>b.contact-a.contact);
  return (roof!=='none'&&shared.find(row=>!porchTurnsCorner(polygon,row.wall,settled,outside))||shared[0])?.wall;
}

// Exact orthogonal cell grid; mirrors _porch_shed_legs on the server.
export function porchShedLegs(polygon, rooms, outside) {
  // Exact coordinates dedupe lines: room polygons use shared joint positions.
  const lines=[];
  for(const room of rooms.filter(r=>r.kind!=='porch'&&r.state!=='ghost'&&r.state!=='proposal')) {
    const winding=signedArea(room.polygon)>0?1:-1;
    for(let i=0;i<room.polygon.length;i++) {
      const c=room.polygon[i],d=room.polygon[(i+1)%room.polygon.length],axis=Math.abs(c[0]-d[0])<=EPS?0:1;
      if(Math.abs(c[axis]-d[axis])>EPS)continue;
      for(const wall of outside) {
        const ws=segmentOverlap(c,d,wall.from,wall.to);if(!ws)continue;
        for(let j=0;j<polygon.length;j++) {
          const ps=segmentOverlap(c,d,polygon[j],polygon[(j+1)%polygon.length]);
          if(!ps||Math.min(ws[1],ps[1])-Math.max(ws[0],ps[0])<=EPS)continue;
          const normal=winding*(axis===0?d[1]-c[1]:c[0]-d[0]),away=normal>0?1:-1;
          if(!lines.some(l=>l.axis===axis&&l.line===c[axis]&&l.away===away))lines.push({axis,line:c[axis],away});
        }
      }
    }
  }
  const coords=[0,1].map(i=>[...new Set([...polygon.map(p=>p[i]),...lines.filter(l=>l.axis===i).map(l=>l.line)])].sort((a,b)=>a-b));
  const cells=[];
  for(let i=0;i<coords[0].length-1;i++)for(let j=0;j<coords[1].length-1;j++) {
    const r=[coords[0][i],coords[1][j],coords[0][i+1],coords[1][j+1]];
    if(inside(polygon,[(r[0]+r[2])/2,(r[1]+r[3])/2]))cells.push(r);
  }
  const legs=[];
  for(const {axis,line,away} of lines) {
    const part=cells.filter(r=>away*((r[axis]+r[axis+2])/2-line)>EPS);
    if(!part.length)return {reason:REASON_SHED_SHAPE};
    const rect=[Math.min(...part.map(r=>r[0])),Math.min(...part.map(r=>r[1])),Math.max(...part.map(r=>r[2])),Math.max(...part.map(r=>r[3]))];
    if(Math.abs(part.reduce((n,r)=>n+(r[2]-r[0])*(r[3]-r[1]),0)-(rect[2]-rect[0])*(rect[3]-rect[1]))>EPS)return {reason:REASON_SHED_SHAPE};
    legs.push({rect,axis,away,depth:rect[axis+2]-rect[axis]});
  }
  if(legs.length<2||cells.some(r=>!legs.some(l=>[0,1].every(i=>l.rect[i]-EPS<=r[i]&&r[i+2]<=l.rect[i+2]+EPS))))return {reason:REASON_SHED_SHAPE};
  const deepest=Math.max(...legs.map(l=>l.depth));
  for(const leg of legs){leg.pitch=3*deepest/leg.depth;if(leg.pitch>12+EPS)return {reason:REASON_SHED_DEPTH};}
  return {legs};
}

export function porchRoofReason(polygon, host, rooms, walls, roof) {
  if(roof==='none')return undefined;
  if(polygon.some((a,i)=>{const b=polygon[(i+1)%polygon.length];return Math.abs(a[0]-b[0])>EPS&&Math.abs(a[1]-b[1])>EPS;}))return REASON_ANGLED_ROOF;
  const settled=rooms.filter(r=>r.state!=='ghost'&&r.state!=='proposal');
  const outside=walls.filter(w=>w.exterior&&w.kind!=='separator'&&w.state!=='ghost'&&w.state!=='proposal');
  if(porchTurnsCorner(polygon,host,settled,outside))return roof==='gable'?REASON_TURN:porchShedLegs(polygon,settled,outside).reason;
}

export function porchRect(floor, press, drag, { roof = 'none' } = {}) {
  const walls = floor?.walls || [];
  const joints = (floor?.joints || []).filter(j => !j.derived).map(j => j.at ?? j);
  const rooms = (floor?.rooms || []).filter(
    r => r.state !== 'ghost' && r.state !== 'proposal' && r.polygon?.length >= 3
  );
  const outsideWalls = walls.filter(
    w => w.exterior && w.kind !== 'separator' && w.state !== 'ghost' && w.state !== 'proposal'
  );
  const solidWalls = walls.filter(w => w.state !== 'ghost' && w.state !== 'proposal');

  // 1. Host wall: nearest outside wall within 1 ft of press.
  const hostCandidates = [];
  for (const wall of outsideWalls) {
    const dx = wall.to[0] - wall.from[0], dy = wall.to[1] - wall.from[1];
    const len = Math.hypot(dx, dy);
    if (len <= EPS) continue;
    const uHat = [dx / len, dy / len];
    const uPressRaw = (press[0] - wall.from[0]) * uHat[0] + (press[1] - wall.from[1]) * uHat[1];
    const uClamped = Math.max(0, Math.min(len, uPressRaw));
    const proj = [wall.from[0] + uClamped * uHat[0], wall.from[1] + uClamped * uHat[1]];
    const d = dist(press, proj);
    if (d <= REACH + EPS) {
      const uDragRaw = (drag[0] - wall.from[0]) * uHat[0] + (drag[1] - wall.from[1]) * uHat[1];
      const uLo = Math.min(uPressRaw, uDragRaw), uHi = Math.max(uPressRaw, uDragRaw);
      const overlap = Math.max(0, Math.min(len, uHi) - Math.max(0, uLo));
      const vHat = outwardNormal(wall, len, uHat, uClamped, proj, press, drag, rooms);
      const vDrag = (drag[0] - wall.from[0]) * vHat[0] + (drag[1] - wall.from[1]) * vHat[1];
      hostCandidates.push({ wall, len, uHat, vHat, uPressRaw, uDragRaw, overlap, vDrag, d });
    }
  }
  // A wall press keeps its host frame and outward fold. Only open ground
  // starts a free rectangle in building-local axes; room presses stay refused.
  if (!hostCandidates.length && (!outsideWalls.length || rooms.some(r => pointInPolygon(r.polygon, press)))) {
    return { reason: REASON_NO_HOST };
  }

  hostCandidates.sort((a, b) => {
    if (Math.abs(a.d - b.d) > 1e-6) return a.d - b.d;
    if (Math.abs(a.overlap - b.overlap) > 1e-6) return b.overlap - a.overlap;
    return (b.vDrag > 0 ? 1 : 0) - (a.vDrag > 0 ? 1 : 0);
  });
  const chosen = hostCandidates[0];
  let host = chosen?.wall, initialPoly, degenerate;
  if (chosen) {
    const { uHat, vHat } = chosen;
    const origin = host.from;
    const toPlan = (u, v) => [
      clean(origin[0] + u * uHat[0] + v * vHat[0]),
      clean(origin[1] + u * uHat[1] + v * vHat[1]),
    ];

    // Span and folded depth, rounded to 1/12 ft.
    const uPress = roundInch(chosen.uPressRaw);
    const uDrag = roundInch(chosen.uDragRaw);
    const depth = roundInch(Math.abs(chosen.vDrag));
    initialPoly = [toPlan(uPress,0),toPlan(uDrag,0),toPlan(uDrag,depth),toPlan(uPress,depth)];
    degenerate = Math.abs(uDrag-uPress)<=EPS || depth<=EPS;
  } else {
    const [x,y] = press.map(v => clean(roundInch(v)));
    const [u,v] = drag.map(v => clean(roundInch(v)));
    initialPoly = [[x,y],[u,y],[u,v],[x,v]];
    degenerate = Math.abs(u-x)<=EPS || Math.abs(v-y)<=EPS;
  }

  // Clip before snapping: a drag can pass through rooms and retain L/U outlines.
  const invalid=(reason,preview=initialPoly)=>({reason,preview});
  if(degenerate) return invalid(REASON_TOO_SMALL);
  const cutters=rooms.map(r=>r.polygon);
  const rings=difference(initialPoly,cutters);
  if(!rings) return invalid(REASON_CLOSED);
  const clipped=Math.abs(rings.reduce((sum,r)=>sum+signedArea(r),0)-polygonArea(initialPoly))>EPS;
  const holes=rings.filter(r=>signedArea(r)<0), candidates=[];
  // Preserve the original rectangle coordinates/order when there was no cut.
  const pieces=clipped?rings.filter(r=>signedArea(r)>0):[initialPoly];
  for(const piece of pieces) {
    if(holes.some(hole=>inside(piece,hole[0]))) return invalid(REASON_ENCLOSED,piece);
    const snapped=snapPorchCorners(solidWalls,joints,seamPoints(piece,cutters));
    if(!snapped) return invalid(REASON_UNSETTLED,piece);
    const poly=simplify(snapped);
    if(poly.length<3) continue;
    const check=difference(poly,cutters);
    if(!check) return invalid(REASON_CLOSED,poly);
    if(Math.abs(check.reduce((sum,r)=>sum+signedArea(r),0)-polygonArea(poly))>EPS) return invalid(REASON_UNSETTLED,poly);
    // Snapping a thin channel shut can leave disconnected legs. The traced
    // difference removes the collapsed connector before choosing the host leg.
    for(const part of check) {
      if(signedArea(part)<0) {holes.push(part);continue;}
      for(const wall of host?[host]:outsideWalls) {
        const contact=collinearOverlap(wall,part);
        if(contact>EPS) candidates.push({poly:part,contact});
      }
    }
  }
  if(!candidates.length) {
    const snapped=snapPorchCorners(solidWalls,joints,initialPoly);
    if(snapped && (snapped.length<3||polygonArea(snapped)<=EPS)) return invalid(REASON_TOO_SMALL);
    return invalid(REASON_NO_HOST);
  }
  candidates.sort((a,b)=>b.contact-a.contact);
  let finalPoly=candidates[0].poly;
  // Choose a roofable contact only on the winning piece, like the server's
  // unhosted path. A roof must never switch to a smaller disconnected piece.
  host ??= porchHost(finalPoly,outsideWalls,rooms,roof);
  if(holes.some(hole=>inside(finalPoly,hole[0]))) return invalid(REASON_ENCLOSED,finalPoly);
  if(signedArea(finalPoly)*signedArea(initialPoly)<0) finalPoly.reverse();
  let start=0;
  for(let i=1;i<finalPoly.length;i++) if(dist(finalPoly[i],initialPoly[0])<dist(finalPoly[start],initialPoly[0])) start=i;
  finalPoly=[...finalPoly.slice(start),...finalPoly.slice(0,start)];
  if(tooThin(finalPoly,host)) return invalid(clipped||finalPoly.length>4?REASON_CLIPPED_SMALL:REASON_TOO_SMALL,finalPoly);
  const roofReason=porchRoofReason(finalPoly,host,rooms,outsideWalls,roof);
  if(roofReason)return invalid(roofReason,finalPoly);
  return {polygon:finalPoly,host:host.id};
}
