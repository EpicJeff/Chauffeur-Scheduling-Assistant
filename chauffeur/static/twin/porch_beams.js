// Plan-space porch edge ownership. Shared by geometry and the roof card contract.
import { allPorches } from './gutter_presence.js';
import { endKind, roofInStorey } from './twin_roof.js';
import { isSupported, roofPoint } from './roof_supports.js';

export const BEAM_WIDTH = .5, BEAM_DEPTH = .75;
const EPS = 1e-5;
const closedRake = (section, side, tracedStreet) => {
  const fill = section.gable_ends?.[side];
  return !!(fill && rakeSides(section).includes(side) && !(tracedStreet && fill === 'open'));
};
const active = p => !['ghost', 'proposal'].includes(p.state);
export function endPorches(building) {
  // Flat plans carry porches; canonical models carry porches_detail. An
  // explicitly present collection wins, including an empty collection.
  const rows=allPorches({...building,porches:building.porches ?? building.porches_detail ?? []});
  for(const room of building.rooms || [])
    if(room.kind==='porch' && !rows.some(p=>p.id===room.id))rows.push(room);
  return rows;
}
export function porchOwner(building, porch) {
  return building.rooms?.find(r => r.id === porch.id && r.kind === 'porch') || porch;
}
export function rakeSides(section) {
  if (isSupported(section) || !section.rect) return [];
  if (section.kind === 'shed') return section.low_side?.[0] === 'x' ? ['y0','y1'] : ['x0','x1'];
  if (!['gable','hip'].includes(section.kind)) return [];
  return [`${section.ridge || 'x'}0`,`${section.ridge || 'x'}1`].filter(s => ['gable','clip'].includes(endKind(section,s)));
}
function walls(building, level) {
  const joints=new Map((building.joints || []).map(j=>[j.id,j.at]));
  return (building.walls || []).filter(w => active(w) && w.level === level && !['porch','separator'].includes(w.kind))
    .map(w => w.from && w.to ? w : {...w,from:w.from || joints.get(w.joints?.[0]),to:w.to || joints.get(w.joints?.[1])})
    .filter(w => w.from && w.to);
}
export function alignedEndWall(building, level, axis, line, low, high) {
  // A continuation can meet the open span at its endpoint (the patio case).
  return walls(building,level).filter(w => w.exterior !== false
    && Math.abs(w.from[axis]-w.to[axis]) < EPS && Math.abs(w.from[axis]-line) <= 1+EPS
    && Math.max(w.from[1-axis],w.to[1-axis]) >= low-1-EPS
    && Math.min(w.from[1-axis],w.to[1-axis]) <= high+1+EPS)
    .sort((a,b)=>Math.abs(a.from[axis]-line)-Math.abs(b.from[axis]-line))[0] || null;
}
export function porchRoofFrame(building, section) {
  if (!section.roof_frame) return building;
  const point=p=>roofPoint(section,p,true);
  const piece=p=>({...p,polygon:p.polygon?.map(point),
    columns:p.columns?.map(c=>c?.at?{...c,at:point(c.at)}:c)});
  return {...building,joints:(building.joints || []).map(j=>({...j,at:point(j.at)})),porch:building.porch&&piece(building.porch),porches:endPorches(building).map(piece),
    rooms:(building.rooms || []).map(piece),walls:(building.walls || []).map(w=>({...w,from:w.from&&point(w.from),to:w.to&&point(w.to)}))};
}
function edgeAxis(a, c) {
  const dx = Math.abs(a[0] - c[0]), dy = Math.abs(a[1] - c[1]), len = Math.hypot(dx, dy);
  if (len <= EPS) return null;
  const tol = Math.min(0.1, 0.02 * len);
  if (dx <= tol) return 0;
  if (dy <= tol) return 1;
  return null;
}
function pointOnWall(pt, w) {
  const dx = w.to[0] - w.from[0], dy = w.to[1] - w.from[1], len = Math.hypot(dx, dy);
  if (len <= EPS) return false;
  const t = ((pt[0] - w.from[0]) * dx + (pt[1] - w.from[1]) * dy) / (len * len);
  const pad = (w.thickness || .5) / 2 + .05;
  if (t * len < -pad || t * len > len + pad) return false;
  const perp = Math.abs((pt[0] - w.from[0]) * dy - (pt[1] - w.from[1]) * dx) / len;
  return perp <= pad;
}
// Authored columns along an open porch edge define one framing line for beam,
// closed-end fill and boxed soffit. Returns null when no column sits on the edge.
function edgePostLine(porch, buildingWalls, axis, other, edgeLine, lo, hi, sign, fitPosts) {
  const cols = (porch.columns || []).filter(c => {
    if (!Array.isArray(c?.at) || c.at.length < 2 || !c.at.every(Number.isFinite)) return false;
    const size = Number.isFinite(c.size) ? c.size : .5;
    // sign only bounds the inward/outward distance window, not the fitted line.
    const outDist = sign * (c.at[axis] - edgeLine);
    const inDist = -outDist;
    if (outDist > size / 2 + .5 + EPS) return false;
    if (inDist > Math.max(1.0, size / 2 + (fitPosts ? .95 : .65)) + EPS) return false;
    return c.at[other] >= lo - .5 - EPS && c.at[other] <= hi + .5 + EPS;
  });
  if (!cols.length) return null;
  const free = cols.length > 1 ? cols.filter(c => !buildingWalls.some(w => pointOnWall(c.at, w))) : cols;
  const pool = free.length ? free : cols;
  const vals = pool.slice().sort((a, b) => a.at[axis] - b.at[axis]);
  let best = [];
  for (let i = 0; i < vals.length; i++) {
    let j = i;
    while (j < vals.length && vals[j].at[axis] - vals[i].at[axis] <= .1 + EPS) j++;
    const cluster = vals.slice(i, j);
    if (cluster.length > best.length) {
      best = cluster;
    } else if (cluster.length === best.length && best.length) {
      const mC = cluster.reduce((s, v) => s + v.at[axis], 0) / cluster.length;
      const mB = best.reduce((s, v) => s + v.at[axis], 0) / best.length;
      if (Math.abs(mC - edgeLine) < Math.abs(mB - edgeLine)) best = cluster;
    }
  }
  const line = best.reduce((s, v) => s + v.at[axis], 0) / best.length;
  const along = best.reduce((s, v) => s + v.at[other], 0) / best.length;
  const variance = best.reduce((s, v) => s + (v.at[other] - along) ** 2, 0);
  // Preserve the small skew of authored post rows instead of snapping their
  // beam to an averaged axis line (the owner rear porch is slightly skewed).
  const spread = Math.max(...best.map(v => v.at[other])) - Math.min(...best.map(v => v.at[other]));
  const span = hi - lo;
  const fitted = spread >= 4 && variance > EPS
    ? best.reduce((s, v) => s + (v.at[other] - along) * (v.at[axis] - line), 0) / variance : 0;
  // A short baseline cannot define the whole beam; even a long fit stays within the cluster tolerance.
  const slope = Math.max(-.1 / span, Math.min(.1 / span, fitted));
  return { line, along, slope, posts: best };
}
export const framingLineAt = (row, u) => row.line + (row.slope || 0) * (u - (row.along || 0));
// Intersection of this beam face with the neighbouring beam's near/far face.
// Keeping both end vertices on that plane also butt-joins skewed post rows.
export function framingCornerAt(row, corner, faceOffset = 0, fill = false) {
  const a = row.slope || 0, c = corner.otherSlope || 0;
  const intercept = row.line - a * (row.along || 0);
  const otherIntercept = corner.otherLine - c * (corner.otherAlong || 0);
  return (otherIntercept + c * (intercept + faceOffset) + (fill ? corner.fillOffset : corner.beamOffset)) / (1 - a * c);
}
function resolvePorchCorners(rows, buildingWalls, fitPosts) {
  const half = BEAM_WIDTH / 2;
  for (const r of rows) {
    r.sign = r.side[1] === '0' ? -1 : 1;
    r.closed = closedRake(r.section, r.side, fitPosts);
    r.beamLow = r.low;
    r.beamHigh = r.high;
    r.fillLow = r.low;
    r.fillHigh = r.high;
    r.cornerLow = null;
    r.cornerHigh = null;
  }
  const groups = new Map();
  for (const r of rows) {
    if (!groups.has(r.porch)) groups.set(r.porch, []);
    groups.get(r.porch).push(r);
  }
  const endDist = (val, other) => Math.min(Math.abs(val - other.edgeLine), Math.abs(val - other.line));
  for (const group of groups.values()) {
    for (let i = 0; i < group.length; i++) {
      for (let j = i + 1; j < group.length; j++) {
        const a = group[i], b = group[j];
        if (a.axis === b.axis) continue;
        const n = a.porch.polygon.length;
        if ((a.edgeIndex + 1) % n !== b.edgeIndex && (b.edgeIndex + 1) % n !== a.edgeIndex) continue;
        const da0 = endDist(a.low, b), da1 = endDist(a.high, b);
        const endA = da0 <= da1 ? 0 : 1, minA = Math.min(da0, da1);
        const db0 = endDist(b.low, a), db1 = endDist(b.high, a);
        const endB = db0 <= db1 ? 0 : 1, minB = Math.min(db0, db1);
        if (minA > 1.5 + EPS || minB > 1.5 + EPS) continue;
        if (Math.abs((endA ? a.high : a.low) - (endA ? a.edgeHigh : a.edgeLow)) > EPS
          || Math.abs((endB ? b.high : b.low) - (endB ? b.edgeHigh : b.edgeLow)) > EPS) continue;
        // Closed-end beam runs through so siding sits over the full corner;
        // otherwise axis 1 (front/rear) runs through and axis 0 butts into it.
        const aThrough = a.closed !== b.closed ? a.closed : a.axis === 1;
        const dirA = endA ? 1 : -1, dirB = endB ? 1 : -1;
        const aRake = rakeSides(a.section).includes(a.side), bRake = rakeSides(b.section).includes(b.side);
        // On traced porches with a shared corner post, the through beam ends
        // on the outside post face. The return still butts into the beam.
        const through = aThrough ? a : b, returning = aThrough ? b : a;
        const post = fitPosts && through.posts.length >= 2
          ? through.posts.find(c => returning.posts.includes(c)) : null;
        const reach = post ? (post.size ?? .5) / 2 : half;
        const infoA = { through: aThrough, otherClosed: b.closed, otherRake: bRake, otherLine: b.line, otherAlong: b.along, otherSlope: b.slope,
          beamOffset: aThrough ? dirA * reach : -dirA * half, fillOffset: dirA * half };
        const infoB = { through: !aThrough, otherClosed: a.closed, otherRake: aRake, otherLine: a.line, otherAlong: a.along, otherSlope: a.slope,
          beamOffset: aThrough ? -dirB * half : dirB * reach, fillOffset: dirB * half };
        const aTarget = framingCornerAt(a, infoA), bTarget = framingCornerAt(b, infoB);
        const aFillTarget = framingCornerAt(a, infoA, a.sign * half, true), bFillTarget = framingCornerAt(b, infoB, b.sign * half, true);
        infoA.farFace = aFillTarget; infoB.farFace = bFillTarget;
        if (endA === 0) { a.beamLow = aTarget; a.fillLow = aFillTarget; a.cornerLow = infoA; }
        else { a.beamHigh = aTarget; a.fillHigh = aFillTarget; a.cornerHigh = infoA; }
        if (endB === 0) { b.beamLow = bTarget; b.fillLow = bFillTarget; b.cornerLow = infoB; }
        else { b.beamHigh = bTarget; b.fillHigh = bFillTarget; b.cornerHigh = infoB; }
      }
    }
    // Extend an unjoined free end if an authored column sits past the polygon edge.
    for (const r of group) {
      const cols = (r.porch.columns || []).filter(c => {
        if (!Array.isArray(c?.at) || c.at.length < 2 || !c.at.every(Number.isFinite)) return false;
        return Math.abs(c.at[r.axis] - framingLineAt(r, c.at[r.other])) <= .25 + EPS;
      });
      // Keep a traced span's end on the post when the post is close to that
      // end and the whole row bears on posts. Long wall-supported bays keep
      // their authored span.
      const endPost = (end, direction) => fitPosts && r.posts.length >= 2
        ? r.posts.find(c => Math.abs(c.at[r.other]-end) <= (c.size ?? .5)/2+2 &&
          !buildingWalls.some(w=>pointOnWall(c.at,w)) &&
          !buildingWalls.some(w=>pointOnWall(r.axis ? [end,r.line] : [r.line,end],w)) &&
          r.posts.every(p=>direction*(p.at[r.other]-c.at[r.other])<=EPS)) : null;
      if (!r.cornerLow && Math.abs(r.low - r.edgeLow) <= EPS) {
        const post = endPost(r.low,-1);
        if (post) r.beamLow = post.at[r.other]-(post.size??.5)/2;
        for (const c of cols) {
          if (Math.abs(c.at[r.other] - r.low) <= 1.25 + EPS && !buildingWalls.some(w => pointOnWall(c.at, w))) {
            const reach = c.at[r.other] - half;
            if (!post && reach < r.beamLow) { r.beamLow = reach; r.fillLow = reach; }
          }
        }
      }
      if (!r.cornerHigh && Math.abs(r.high - r.edgeHigh) <= EPS) {
        const post = endPost(r.high,1);
        if (post) r.beamHigh = post.at[r.other]+(post.size??.5)/2;
        for (const c of cols) {
          if (Math.abs(c.at[r.other] - r.high) <= 1.25 + EPS && !buildingWalls.some(w => pointOnWall(c.at, w))) {
            const reach = c.at[r.other] + half;
            if (!post && reach > r.beamHigh) { r.beamHigh = reach; r.fillHigh = reach; }
          }
        }
      }
    }
  }
}
export function porchRoofEdges(building, sections, { fitPosts = false } = {}) {
  const rows=[];
  const levelWalls = new Map();
  const wallsFor = level => {
    if (!levelWalls.has(level)) levelWalls.set(level, walls(building, level));
    return levelWalls.get(level);
  };
  for (const porch of endPorches(building)) {
    if (!active(porch) || !porch.polygon?.length) continue;
    const owner=porchOwner(building,porch),level=owner.level || porch.level || building.levels?.[0]?.id;
    if (!active(owner)) continue;
    const bWalls = wallsFor(level);
    for (let i=0;i<porch.polygon.length;i++) {
      const a=porch.polygon[i],c=porch.polygon[(i+1)%porch.polygon.length];
      const axis=edgeAxis(a,c);
      if (axis===null) continue;
      const other=1-axis,line=(a[axis]+c[axis])/2,low=Math.min(a[other],c[other]),high=Math.max(a[other],c[other]);
      let spans=[[low,high]];
      for(const w of bWalls) {
        if(edgeAxis(w.from,w.to)!==axis || Math.abs((w.from[axis]+w.to[axis])/2-line)>(w.thickness || .5)/2+.05)continue;
        const lo=Math.min(w.from[other],w.to[other]),hi=Math.max(w.from[other],w.to[other]);
        spans=spans.flatMap(([l,h])=>[[l,Math.min(h,lo)],[Math.max(l,hi),h]].filter(([l,h])=>h-l>EPS));
      }
      // Partition once at roof ends; overlapping roofs never produce two beams.
      const candidates=[];
      for(const section of sections) {
        if(!active(section)||!section.rect||section.roof_frame)continue;
        const lv=building.levels?.find(l=>l.id===level);
        if(section.plate <= (lv?.elevation || 0)+.5)continue;
        if(section.level ? section.level!==level : lv && !roofInStorey(section,lv))continue;
        const r=section.rect;
        for(const end of [0,1]) {
          const side=`${axis?'y':'x'}${end}`;
          if(Math.abs(r[axis+2*end]-line)>1+EPS)continue;
          const lo=Math.max(low,r[other]),hi=Math.min(high,r[other+2]);
          if(hi-lo>EPS)candidates.push({section,side,low:lo,high:hi});
        }
      }
      for(const [lo,hi] of spans) {
        const cuts=[...new Set([lo,hi,...candidates.flatMap(r=>[Math.max(lo,r.low),Math.min(hi,r.high)]).filter(v=>v>lo&&v<hi)])].sort((a,b)=>a-b);
        const spanChoices=[];
        for(let j=0;j+1<cuts.length;j++){
          const segLow=cuts[j],segHigh=cuts[j+1],mid=(segLow+segHigh)/2;
          if(segHigh-segLow<=EPS)continue;
          const choice=candidates.filter(r=>mid>=r.low-EPS&&mid<=r.high+EPS)
            .sort((a,b)=>(a.section.plate-b.section.plate)
              || (Number(rakeSides(a.section).includes(a.side)) - Number(rakeSides(b.section).includes(b.side))))[0];
          if(choice)spanChoices.push({segLow,segHigh,choice});
        }
        if(!spanChoices.length)continue;
        const spanSign=spanChoices[0].choice.side[1]==='0'?-1:1;
        const postLine = edgePostLine(porch, bWalls, axis, other, line, lo, hi, spanSign, fitPosts);
        for(const {segLow,segHigh,choice} of spanChoices){
          const {section,side}=choice,closed=closedRake(section,side,fitPosts);
          const wall=closed?alignedEndWall(building,level,axis,line,segLow,segHigh):null;
          const frameLine = postLine?.line ?? line;
          rows.push({porch,owner,level,axis,other,side,section,edgeIndex:i,low:segLow,high:segHigh,edgeLow:low,edgeHigh:high,edgeLine:line,
            postLine:postLine?.line ?? null,line:frameLine,along:postLine?.along ?? 0,slope:postLine?.slope ?? 0,wall,
            posts:postLine?.posts ?? []});
        }
      }
    }
  }
  resolvePorchCorners(rows, [...levelWalls.values()].flat(), fitPosts);
  // A turned roof still uses its authored side names. Resolve its porch and
  // wall spans in that frame, then let the renderer rotate only the additions.
  for(const section of sections.filter(s=>s.roof_frame)){
    const framed=porchRoofFrame(building,section),plain={...section,roof_frame:null};
    for(const row of porchRoofEdges(framed,[plain],{fitPosts})){
      const index=framed.porches.indexOf(row.porch),porch=endPorches(building)[index];
      rows.push({...row,porch,owner:porchOwner(building,porch),section,
        sourceWall:row.wall&&(building.walls || []).find(w=>w.id===row.wall.id)});
    }
  }
  return rows;
}

export function gableEndChoices(section, building) {
  const rows=porchRoofEdges(building,[section]);
  return Object.fromEntries(rakeSides(section).map(side=>[side,
    ['open',...(rows.some(r=>r.side===side)?['closed']:[]),...(section.kind==='shed'?[]:['pent'])]]));
}

// Old shed pent values still render a closed wall. Both editor panels show
// that effective fill, or Open when the edge no longer admits a closed wall.
export function gableEndValue(section, side, choices, stored = section.gable_ends?.[side]) {
  const value = section.kind === 'shed' && stored === 'pent' ? 'closed' : stored || 'open';
  return choices.includes(value) ? value : 'open';
}
