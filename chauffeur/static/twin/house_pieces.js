// Authored house details, in building-local feet. Shared by the generator and editor.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { isSupported } from './roof_supports.js';
import { sectionFaces } from './twin_roof.js';
import { worldFeetUVs } from './twin_porch_foundation.js';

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
  const box=(w,h,d,z)=>worldFeetUVs(new THREE.BoxGeometry(w,h,d).translate(x,z+h/2,-y));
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
  // A mitre sliver can overwrite the normal at a shared hull vertex.
  // Use the winding of the largest triangle as the reference for this face.
  const n=new THREE.Vector3(), a=new THREE.Vector3(), b=new THREE.Vector3(), c=new THREE.Vector3();
  let largestAreaSq=0;
  for(let i=0;i<pos.count;i+=3) {
    a.fromBufferAttribute(pos,i);
    b.fromBufferAttribute(pos,i+1).sub(a);
    c.fromBufferAttribute(pos,i+2).sub(a);
    const areaSq=b.cross(c).lengthSq();
    if(areaSq>largestAreaSq) {
      largestAreaSq=areaSq;
      n.copy(b);
    }
  }
  if(!largestAreaSq)return [null,null];
  n.normalize();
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
    for(const [name,attr] of attrs) {
      const components=values.flatMap(r=>r.slice(offset,offset+attr.itemSize));
      // Keep intact faces byte-identical because atlas identity hashes normals.
      if(name==='normal' && polygon.some(r=>!(r[offset]*n.x+r[offset+1]*n.y+r[offset+2]*n.z>=.999))) {
        for(let i=0;i<components.length;i+=attr.itemSize)n.toArray(components,i);
      }
      out.setAttribute(name,new THREE.Float32BufferAttribute(components,attr.itemSize));
      offset+=attr.itemSize;
    }
    return out;
  });
}

const SHUTTER_CLEARANCE = .18 + .33/2;
const CASING_DEPTH = .12;

export function shutterBoxes(opening, {start=0,end=Infinity,neighbours=[]}={}) {
  if(opening.kind!=='window' || !opening.shutters)return [];
  const width=opening.u1-opening.u0, height=opening.v1-opening.v0+.66;
  const middle=(opening.v1+opening.v0)/2;
  if(opening.shutters.style==='bahama') {
    const h=THREE.MathUtils.clamp(.35*(opening.v1-opening.v0),1.25,2.5);
    return [{u:(opening.u0+opening.u1)/2,v:opening.v1+SHUTTER_CLEARANCE-h/2,w:width+2*SHUTTER_CLEARANCE,h,d:1.25/12}];
  }
  const panels=Math.max(1,Math.trunc(opening.panels)||1);
  return [-1,1].flatMap(side=>{
    const outer=opening.unit_widths?.[side<0?0:panels-1]??width/panels;
    const chosen=Math.min(opening.shutters.width_ft??width/2,panels>1?outer:Infinity);
    const edge=side<0?opening.u0-SHUTTER_CLEARANCE:opening.u1+SHUTTER_CLEARANCE;
    let limit=side<0?start:end;
    for(const other of neighbours) {
      if(other===opening || other.v1+SHUTTER_CLEARANCE<=middle-height/2 || other.v0-SHUTTER_CLEARANCE>=middle+height/2)continue;
      const shuttered=other.kind==='window' && other.shutters && other.shutters.style!=='bahama';
      if(side<0 && other.u1<=opening.u0)limit=Math.max(limit,shuttered?(edge+other.u1+SHUTTER_CLEARANCE)/2:other.u1+SHUTTER_CLEARANCE);
      if(side>0 && other.u0>=opening.u1)limit=Math.min(limit,shuttered?(edge+other.u0-SHUTTER_CLEARANCE)/2:other.u0-SHUTTER_CLEARANCE);
    }
    // A shutter under half its full width reads as a sliver: drop that side.
    const w=Math.min(chosen,side*(limit-edge));
    if(w<Math.max(.15,chosen/2))return [];
    return [{u:edge+side*w/2,v:middle,w,h:height,d:1.25/12}];
  });
}

// Wall-local feet, depth outward: side shutters start at z=0;
// Bahama panels hinge on the front of the casing.
// Merge once per material; the building batch owns picking and grid lighting.
export function shutterParts(opening, {tier='high',...bounds}={}) {
  const footprints=shutterBoxes(opening,bounds), parts=new Map();
  const T=1.25/12, style=opening.shutters?.style;
  // Scale in feet before rotating, as the generator's boxGeometry does.
  const boxGeometry=(w,h,d)=>{
    const g=new THREE.BoxGeometry(w,h,d),{uv,normal}=g.attributes;
    for(let i=0;i<uv.count;i++) {
      const xFace=Math.abs(normal.getX(i))>.5,yFace=Math.abs(normal.getY(i))>.5;
      uv.setXY(i,uv.getX(i)*(xFace?d:w),uv.getY(i)*(yFace?d:h));
    }
    return g;
  };
  const add=(part,g)=>{
    const plain=g.index?g.toNonIndexed():g;
    if(plain!==g)g.dispose();
    if(!parts.has(part))parts.set(part,[]);
    parts.get(part).push(plain);
  };
  for(const q of footprints) {
    const solids=[];
    const box=(x,y,w,h,d=T,z=d/2)=>{
      if(w>0&&h>0)solids.push(boxGeometry(w,h,d).translate(x,y,z));
    };
    const left=q.u-q.w/2, bottom=q.v-q.h/2, top=q.v+q.h/2;
    if(tier==='low')box(q.u,q.v,q.w,q.h);
    else if(style==='board_batten') {
      const count=q.w<14/12?2:3,gap=.125/12,w=(q.w-(count-1)*gap)/count;
      for(let i=0;i<count;i++)box(left+w/2+i*(w+gap),q.v,w,q.h);
      for(const f of q.h>5?[.15,.5,.85]:[.15,.85])box(q.u,bottom+q.h*f,q.w,3.5/12,.75/12,T+.75/24);
    } else {
      const stile=Math.min(2.25/12,q.w/4),inner=q.w-2*stile;
      const louvred=style==='louvred'||style==='bahama';
      const upper=louvred?2.25/12:3/12,lower=louvred?2.25/12:4/12;
      const rail=2.25/12,lock=louvred?q.v:top-.4*q.h;
      for(const side of [-1,1])box(q.u+side*(q.w-stile)/2,q.v,stile,q.h);
      box(q.u,top-upper/2,inner,upper);box(q.u,bottom+lower/2,inner,lower);
      if(style!=='bahama')box(q.u,lock,inner,rail);
      const fields=style==='bahama'?[[bottom+lower,top-upper]]:
        [[bottom+lower,lock-rail/2],[lock+rail/2,top-upper]];
      for(const [lo,hi] of fields) {
        if(hi<=lo)continue;
        if(louvred) {
          const pitch=1.75/12,count=Math.max(1,Math.floor((hi-lo)/pitch));
          for(let i=0;i<count;i++) {
            const g=tier==='medium'?new THREE.PlaneGeometry(inner,1.5/12):boxGeometry(inner,1.5/12,.25/12);
            if(tier==='medium') {
              const uv=g.attributes.uv;
              for(let j=0;j<uv.count;j++)uv.setXY(j,uv.getX(j)*inner,uv.getY(j)*1.5/12);
            }
            // Thirty degrees from vertical: the lower edge sheds water outward.
            g.rotateX(-Math.PI/6).translate(q.u,lo+(i+.5)*(hi-lo)/count,T/2);
            solids.push(g);
          }
        } else {
          box(q.u,(lo+hi)/2,inner,hi-lo,style==='flat_panel'?T/2:T/3);
          if(style==='panel') {
            const bevel=Math.min(1.25/12,inner/3,(hi-lo)/3),rise=T-.125/12;
            // Both detail tiers share this open-backed four-sided frustum.
            const ring=(inset,z)=>[[-1,-1],[1,-1],[1,1],[-1,1]].map(([x,y])=>
              [q.u+x*(inner/2-inset),(lo+hi)/2+y*((hi-lo)/2-inset),z]);
            const points=[...ring(0,T/3),...ring(bevel,rise)],vertices=[],uv=[];
            const tri=(a,b,c)=>{for(const i of [a,b,c]){vertices.push(...points[i]);uv.push(points[i][0],points[i][1]);}};
            for(let i=0;i<4;i++){const j=(i+1)%4;tri(i,j,j+4);tri(i,j+4,i+4);}
            tri(4,5,6);tri(4,6,7);
            const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));
            g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));g.computeVertexNormals();solids.push(g);
          }
        }
      }
    }
    if(style==='bahama') {
      const tilt=-20*Math.PI/180;
      // Hinge on the casing's front face so the tilted top clears the head trim.
      for(const g of solids)g.translate(0,-top,0).rotateX(tilt).translate(0,top,CASING_DEPTH);
      if(tier!=='low')for(const x of [opening.u0-.165,opening.u1+.165]) {
        const end=new THREE.Vector3(x,-q.h,T/2).applyAxisAngle(new THREE.Vector3(1,0,0),tilt).add(new THREE.Vector3(0,top,0));
        end.z+=CASING_DEPTH;
        // Square-ended horizontal arms butt against the wall without going behind it.
        solids.push(boxGeometry(.75/12,.75/12,end.z).translate(x,end.y,end.z/2));
      }
    }
    for(const g of solids)add('shutter',g);
    if(opening.shutters.dogs&&tier!=='low'&&style!=='bahama') {
      const outer=q.u<(opening.u0+opening.u1)/2?left:left+q.w;
      // Eight path segments, six radial segments: 96 triangles per scroll.
      const curve=new THREE.CatmullRomCurve3(Array.from({length:9},(_,i)=>{
        const t=i/8;return new THREE.Vector3(outer+Math.sin(t*2*Math.PI)/12,
          bottom+3/12+(t-.5)*4/12,.75/12);
      }));
      add('shutter_hardware',new THREE.TubeGeometry(curve,8,.25/12,6,false));
    }
  }
  return [...parts].map(([part,geometries])=>{
    const geometry=mergeGeometries(geometries);
    geometry.userData.bakeExcluded=true;
    for(const g of geometries)g.dispose();
    return {part,geometry};
  });
}
