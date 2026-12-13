// Authored house details, in building-local feet. Shared by the generator and editor.
import * as THREE from 'three';
import { isSupported } from './roof_supports.js';
import { sectionFaces } from './twin_roof.js';

export function gambrelProblem(section) {
  const g = section.gambrel;
  if (g == null) return null;
  if (section.kind !== 'gable' || !g || typeof g !== 'object' || Array.isArray(g)
      || Object.keys(g).sort().join(',') !== 'break_ft,lower_pitch'
      || !Number.isFinite(g.break_ft) || g.break_ft < 1 || g.break_ft > 12
      || !Number.isFinite(g.lower_pitch) || g.lower_pitch < 8 || g.lower_pitch > 30)
    return 'Gambrel needs a gable, Break height from 1 to 12 ft and Lower pitch from 8 to 30 /12.';
  if (isSupported(section)) return 'Gambrel is not available on supported porch roofs.';
  const sides = section.ridge === 'y' ? ['x0', 'x1'] : ['y0', 'y1'];
  if (sides.some(side => !Number.isFinite(section.pitches?.[side] ?? section.pitch ?? 8) || (section.pitches?.[side] ?? section.pitch ?? 8) < 1))
    return 'Gambrel upper pitches must be at least 1 /12.';
  if (sides.some(side => g.lower_pitch <= (section.pitches?.[side] ?? section.pitch ?? 8)))
    return 'Gambrel Lower pitch must be greater than both upper pitches.';
  if ([0, 1].some(i => (section.ends?.[(section.ridge ?? 'x') + i] ?? 'gable') !== 'gable'))
    return 'A gambrel needs two gable ends.';
  return null;
}

export function defaultGambrel(section) {
  const sides = section.ridge === 'y' ? ['x0', 'x1'] : ['y0', 'y1'];
  const a = (section.pitches?.[sides[0]] ?? section.pitch ?? 8) / 12;
  const b = (section.pitches?.[sides[1]] ?? section.pitch ?? 8) / 12;
  const width = section.ridge === 'y' ? section.rect[2]-section.rect[0] : section.rect[3]-section.rect[1];
  return {break_ft: Math.max(1, Math.min(12, .4 * width * a * b / (a+b))),
    lower_pitch: Math.min(30, Math.max(8, 2 * Math.max(a, b) * 12))};
}

function clip(poly, axis, value, sign) {
  const out = [];
  for (let i=0; i<poly.length; i++) {
    const a=poly[i], b=poly[(i+1)%poly.length], da=sign*(a[axis]-value), db=sign*(b[axis]-value);
    if (da >= -1e-9) out.push(a);
    if (da*db < -1e-18) { const t=da/(da-db); out.push(a.map((v,j)=>v+t*(b[j]-v))); }
  }
  return out;
}

export function chimneyTop(record, sections, building = {}) {
  const [x,y]=record.at, [w,d]=record.size_ft || [3,3];
  let highest = null, nearby = null;
  for (const s of sections) for (const face of sectionFaces(s, 0)) {
    const reach=10+Math.max(w,d)/2;
    if([0,1].some(axis=>Math.min(...face.polygon.map(p=>p[axis]))>[x,y][axis]+reach
      ||Math.max(...face.polygon.map(p=>p[axis]))<[x,y][axis]-reach))continue;
    let p=face.polygon;
    for (const [axis,value,sign] of [[0,x-w/2,1],[0,x+w/2,-1],[1,y-d/2,1],[1,y+d/2,-1]]) p=clip(p,axis,value,sign);
    for (const [x,y] of p) {
      const z=face.plane[0]*x+face.plane[1]*y+face.plane[2];
      highest=highest===null?z:Math.max(highest,z);
    }
    // Intersect the face with the stack footprint's rounded 10-ft offset.
    // 128 tangent half-planes approximate its circular corners to < .004 ft;
    // unlike a box expansion this does not count diagonal roofs 14 ft away.
    let near=face.polygon;
    for(let i=0;i<128&&near.length;i++){
      const angle=i*Math.PI/64,a=Math.cos(angle),b=Math.sin(angle);
      const limit=a*x+b*y+Math.abs(a)*w/2+Math.abs(b)*d/2+10,out=[];
      for(let j=0;j<near.length;j++){
        const u=near[j],v=near[(j+1)%near.length],du=limit-a*u[0]-b*u[1],dv=limit-a*v[0]-b*v[1];
        if(du>=-1e-9)out.push(u);
        if(du*dv< -1e-18){const t=du/(du-dv);out.push(u.map((n,k)=>n+t*(v[k]-n)));}
      }
      near=out;
    }
    for(const [px,py] of near){const z=face.plane[0]*px+face.plane[1]*py+face.plane[2];nearby=nearby===null?z:Math.max(nearby,z);}
  }
  if (highest===null) {
    // Valid placements may stand beyond the overhang, or have no roof yet.
    // Use the closest outside wall's eave so the piece stays visible/pickable.
    let nearest=Infinity;
    for (const wall of building.walls || []) {
      if (!wall.exterior || !wall.from || !wall.to) continue;
      const a=wall.from, delta=wall.to.map((v,i)=>v-a[i]), length2=delta.reduce((n,v)=>n+v*v,0);
      const t=Math.max(0,Math.min(1,((x-a[0])*delta[0]+(y-a[1])*delta[1])/(length2||1)));
      const distance=Math.hypot(x-a[0]-t*delta[0],y-a[1]-t*delta[1]);
      if (distance<nearest) {
        nearest=distance;
        const level=building.levels?.find(l=>l.id===wall.level);
        highest=(level?.elevation ?? 0)+(wall.height ?? level?.ceiling ?? 8);
      }
    }
    highest ??= sections[0]?.plate ?? 8;
  }
  // Retain the previous footprint/eave result as a floor for existing pieces.
  return Math.max(highest,nearby??-Infinity)+(record.top_ft ?? 3);
}

export function chimneyGeometry(record, sections, bottom = 0, building = {}) {
  const top=chimneyTop(record,sections,building);
  if (top===null || top<=bottom) return [];
  const [x,y]=record.at,[w,d]=record.size_ft || [3,3];
  const box=(w,h,d,z)=>new THREE.BoxGeometry(w,h,d).toNonIndexed().translate(x,z+h/2,-y);
  return [box(w,top-bottom,d,bottom), ...(record.cap!==false?[box(w+.6,.25,d+.6,top)]:[])];
}

export function lowerCladding(wall, level) {
  return wall.exterior ? (Object.hasOwn(wall,'cladding_split') ? wall.cladding_split : level?.materials?.cladding_split) : null;
}

// Split one convex planar wall face, rather than splitting the solid extrusion.
// Reconstruct its boundary first so the old triangulation diagonal adds no cuts.
export function splitCladdingFace(geometry, height) {
  const pos=geometry.attributes.position;
  const attrs=[['position',pos],...Object.entries(geometry.attributes).filter(([name])=>name!=='position')];
  const rows=Array.from({length:pos.count},(_,i)=>attrs.flatMap(([,a])=>Array.from({length:a.itemSize},(_,j)=>a.getComponent(i,j))));
  const unique=[...new Map(rows.map(r=>[r.slice(0,3).map(v=>v.toFixed(7)).join(','),r])).values()];
  const axis=Math.max(...unique.map(r=>r[0]))-Math.min(...unique.map(r=>r[0]))>1e-8?0:2;
  unique.sort((a,b)=>a[axis]-b[axis] || a[1]-b[1]);
  const cross=(a,b,c)=>(b[axis]-a[axis])*(c[1]-a[1])-(b[1]-a[1])*(c[axis]-a[axis]);
  const half=list=>{const out=[];for(const p of list){while(out.length>1&&cross(out.at(-2),out.at(-1),p)<=1e-9)out.pop();out.push(p);}return out;};
  const polygon=[...half(unique).slice(0,-1),...half([...unique].reverse()).slice(0,-1)];
  const n=new THREE.Vector3().fromBufferAttribute(geometry.attributes.normal,0);
  return [clip(polygon,1,height,-1),clip(polygon,1,height,1)].map(poly=>{
    const values=[];
    for(let i=1;i+1<poly.length;i++) {
      let tri=[poly[0],poly[i],poly[i+1]];
      const a=new THREE.Vector3(...tri[1].slice(0,3)).sub(new THREE.Vector3(...tri[0].slice(0,3)));
      const b=new THREE.Vector3(...tri[2].slice(0,3)).sub(new THREE.Vector3(...tri[0].slice(0,3)));
      if(a.cross(b).lengthSq()<1e-16)continue;
      if(a.dot(n)<0)tri=[tri[0],tri[2],tri[1]];
      values.push(...tri);
    }
    if(!values.length)return null;
    const out=new THREE.BufferGeometry();let offset=0;
    for(const [name,attr] of attrs){out.setAttribute(name,new THREE.Float32BufferAttribute(values.flatMap(r=>r.slice(offset,offset+attr.itemSize)),attr.itemSize));offset+=attr.itemSize;}
    return out;
  });
}

export function shutterBoxes(opening, {high=false,start=0,end=Infinity,neighbours=[]}={}) {
  if(opening.kind!=='window' || !opening.shutters)return [];
  const width=opening.u1-opening.u0, height=opening.v1-opening.v0+.66;
  const middle=(opening.v1+opening.v0)/2;
  return [-1,1].flatMap(side=>{
    const edge=side<0?opening.u0-.33:opening.u1+.33;
    let limit=side<0?start:end;
    for(const other of neighbours) {
      if(other===opening || other.v1+.33<=middle-height/2 || other.v0-.33>=middle+height/2)continue;
      const shuttered=other.kind==='window' && other.shutters;
      if(side<0 && other.u1<=opening.u0)limit=Math.max(limit,shuttered?(edge+other.u1+.33)/2:other.u1+.33);
      if(side>0 && other.u0>=opening.u1)limit=Math.min(limit,shuttered?(edge+other.u0-.33)/2:other.u0-.33);
    }
    // A shutter under half its full width reads as a sliver: drop that side.
    const w=Math.min(width/2,side*(limit-edge));
    if(w<Math.max(.15,width/4))return [];
    const u=edge+side*w/2;
    const rows=[{u,v:middle,w,h:height,d:.1}];
    if(high && opening.shutters.style==='louvred')for(let v=middle-height/2+.15;v<middle+height/2-.1;v+=.2)
      rows.push({u,v,w:w-.1,h:.06,d:.14});
    return rows;
  });
}
