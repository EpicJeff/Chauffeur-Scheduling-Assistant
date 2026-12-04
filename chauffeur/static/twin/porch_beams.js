// Plan-space porch edge ownership. Shared by geometry and the roof card contract.
import { allPorches } from './gutter_presence.js';
import { endKind, roofInStorey } from './twin_roof.js';
import { isSupported, roofPoint } from './roof_supports.js';

export const BEAM_WIDTH = .5, BEAM_DEPTH = .75;
const EPS = 1e-5;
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
  const point=p=>roofPoint(section,p,true),piece=p=>({...p,polygon:p.polygon?.map(point)});
  return {...building,joints:(building.joints || []).map(j=>({...j,at:point(j.at)})),porch:building.porch&&piece(building.porch),porches:endPorches(building).map(piece),
    rooms:(building.rooms || []).map(piece),walls:(building.walls || []).map(w=>({...w,from:w.from&&point(w.from),to:w.to&&point(w.to)}))};
}
export function porchRoofEdges(building, sections) {
  const rows=[];
  for (const porch of endPorches(building)) {
    if (!active(porch) || !porch.polygon?.length) continue;
    const owner=porchOwner(building,porch),level=owner.level || porch.level || building.levels?.[0]?.id;
    if (!active(owner)) continue;
    for (let i=0;i<porch.polygon.length;i++) {
      const a=porch.polygon[i],c=porch.polygon[(i+1)%porch.polygon.length];
      const axis=Math.abs(a[0]-c[0])<EPS?0:Math.abs(a[1]-c[1])<EPS?1:null;
      if (axis===null) continue;
      const other=1-axis,line=a[axis],low=Math.min(a[other],c[other]),high=Math.max(a[other],c[other]);
      let spans=[[low,high]];
      for(const w of walls(building,level)) {
        if(Math.abs(w.from[axis]-w.to[axis])>EPS || Math.abs(w.from[axis]-line)>(w.thickness || .5)/2+.05)continue;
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
        for(let j=0;j+1<cuts.length;j++){
          const low=cuts[j],high=cuts[j+1],mid=(low+high)/2;
          if(high-low<=EPS)continue;
          const choice=candidates.filter(r=>mid>=r.low-EPS&&mid<=r.high+EPS).sort((a,b)=>a.section.plate-b.section.plate)[0];
          if(!choice)continue;
          const {section,side}=choice,closed=section.gable_ends?.[side] && rakeSides(section).includes(side);
          const wall=closed?alignedEndWall(building,level,axis,line,low,high):null;
          rows.push({porch,owner,level,axis,other,side,section,low,high,edgeLine:line,line:wall?.from[axis]??line,wall});
        }
      }
    }
  }
  // A turned roof still uses its authored side names. Resolve its porch and
  // wall spans in that frame, then let the renderer rotate only the additions.
  for(const section of sections.filter(s=>s.roof_frame)){
    const framed=porchRoofFrame(building,section),plain={...section,roof_frame:null};
    for(const row of porchRoofEdges(framed,[plain])){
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
