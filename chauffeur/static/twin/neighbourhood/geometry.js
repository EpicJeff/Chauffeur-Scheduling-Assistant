// Pure, batched geometry in feet: plan (x,y,h) becomes THREE (x,h,-y).
import * as THREE from 'three';
import { groundSampler, blendedHeight, BLEND_FT } from './contract.js';

// Linear colours, ready for a vertex-colour material (no sRGB conversion here).
export const COVER_COLOURS = Object.freeze(Object.fromEntries(Object.entries({
  ground: [.22, .20, .14], grass: [.19, .27, .105], park: [.16, .26, .095],
  scrub: [.20, .235, .12], crop: [.28, .29, .12], wood: [.075, .15, .065],
  water: [.065, .14, .17],
}).map(([k,v]) => [k, Object.freeze(v)])));
export const TIER_LIMITS = Object.freeze({
  high: Object.freeze({ cards: 6000, ringStepFt: 6, outerStepFt: 24, growFt: 150 }),
  low: Object.freeze({ cards: 1500, ringStepFt: 12, outerStepFt: 48, growFt: 150 }),
});
const EPS = 1e-8, TAU = 2 * Math.PI;
const limits = tier => TIER_LIMITS[tier === 'low' ? 'low' : 'high'];
const mix = (a,b,t) => a.map((v,i) => v + (b[i]-v)*t);
const cross = (a,b,c) => (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
const area = ring => ring.reduce((s,p,i) => {
  const q=ring[(i+1)%ring.length]; return s+p[0]*q[1]-q[0]*p[1];
},0)/2;
const cleanRing = ring => ring.filter((p,i) => !i || distance(p,ring[i-1])>EPS)
  .filter((p,i,a) => i!==a.length-1 || distance(p,a[0])>EPS);
function inRing(x,y,ring) {
  let inside=false;
  for(let i=0,j=ring.length-1;i<ring.length;j=i++) {
    const a=ring[i],b=ring[j];
    if((a[1]>y)!==(b[1]>y) && x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]) inside=!inside;
  }
  return inside;
}
const inCover = (x,y,cover) => inRing(x,y,cover.rings[0]) && !cover.rings.slice(1).some(r=>inRing(x,y,r));
const inRect = (x,y,rect) => rect && x>rect[0] && x<rect[2] && y>rect[1] && y<rect[3];
function bounds(ring) {
  const xs=ring.map(p=>p[0]),ys=ring.map(p=>p[1]);
  return [Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];
}

export function neighbourhoodHeight(data, rect, edgeHeight) {
  const box=Object.freeze([...rect]), sample=groundSampler(data.ground);
  const height=(x,y) => blendedHeight(sample,box,edgeHeight,x,y);
  // Roads/cards have no rect argument. Carry this immutable frame on the
  // sampler, rather than keeping module state or mutating the payload. A plain
  // caller-supplied height function defaults to a stage centred at the origin,
  // with no yard cutout. Renderers should pass this factory's sampler throughout.
  Object.defineProperties(height, {
    rect: {value:box}, centre: {value:Object.freeze([(box[0]+box[2])/2,(box[1]+box[3])/2])},
  });
  return height;
}
function frame(data,height,radiusFt=450,rect=height.rect) {
  return { rect, centre:rect?[(rect[0]+rect[2])/2,(rect[1]+rect[3])/2]:[0,0],
    radius:Math.max(0,Math.min(radiusFt,data.radius_ft)) };
}

// Half-plane clipping and rectangle subtraction operate in plan feet; new
// road vertices are sampled AFTER clipping, so the circle/cutout drape too.
function clip(poly, signed) {
  const out=[];
  for(let i=0;i<poly.length;i++) {
    const a=poly[i],b=poly[(i+1)%poly.length],da=signed(a),db=signed(b);
    if(da>=0) out.push(a);
    if((da>=0)!==(db>=0)) {
      const t=da/(da-db);out.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);
    }
  }
  return out;
}
function outsideRect(poly,rect) {
  if(!rect) return [poly];
  const planes=[p=>p[0]-rect[0],p=>rect[2]-p[0],p=>p[1]-rect[1],p=>rect[3]-p[1]];
  const out=[];let remainder=poly;
  for(const plane of planes) {
    const part=clip(remainder,p=>-plane(p));
    if(part.length>=3 && Math.abs(area(part))>EPS) out.push(part);
    remainder=clip(remainder,plane);
    if(remainder.length<3) break;
  }
  return out;
}
function circleClip(poly,centre,radius) {
  if(poly.every(p=>distance(p,centre)<=radius)) return poly;
  // Inscribed 192-gon: never extends beyond the stage, at most .061 ft
  // inward at 450 ft. Most ribbons never reach this slow boundary path.
  for(let i=0;i<192 && poly.length>=3;i++) {
    const a=TAU*(i+.5)/192,nx=Math.cos(a),ny=Math.sin(a),d=radius*Math.cos(Math.PI/192);
    poly=clip(poly,p=>d-(p[0]-centre[0])*nx-(p[1]-centre[1])*ny);
  }
  return poly;
}

function mesh() { return {positions:[],colours:[]}; }
function triangle(out,a,b,c,colour) {
  const ux=b[0]-a[0],uy=b[1]-a[1],uz=b[2]-a[2];
  const vx=c[0]-a[0],vy=c[1]-a[1],vz=c[2]-a[2];
  if(Math.hypot(uy*vz-uz*vy,uz*vx-ux*vz,ux*vy-uy*vx)<EPS) return;
  out.positions.push(...a,...b,...c);out.colours.push(...colour,...colour,...colour);
}
const world = (p,h) => [p[0],h,-p[1]];
function upTriangle(out,a,b,c,height,colour,lift=0) {
  if(cross(a,b,c)<0) [b,c]=[c,b];
  triangle(out,world(a,height(...a)+lift),world(b,height(...b)+lift),world(c,height(...c)+lift),colour);
}
function geometry(out) {
  const geo=new THREE.BufferGeometry();
  geo.setAttribute('position',new THREE.Float32BufferAttribute(out.positions,3));
  geo.setAttribute('color',new THREE.Float32BufferAttribute(out.colours,3));
  geo.computeVertexNormals();
  return geo;
}

function coverSampler(data,height) {
  const cover=(data.cover||[]).map(c=>({...c,box:bounds(c.rings[0])}));
  const step=data.ground?.step_ft||12,origin=data.ground?.origin||[0,0];
  for(const c of cover) if(c.kind==='water') {
    let min=Infinity;
    const take=(x,y) => {const h=height(x,y);if(Number.isFinite(h)) min=Math.min(min,h);};
    // Boundaries and interior samples include low points in non-planar DEMs.
    for(const ring of c.rings) for(let i=0;i<ring.length;i++) {
      const a=ring[i],b=ring[(i+1)%ring.length],steps=Math.max(1,Math.ceil(distance(a,b)/12));
      for(let j=0;j<steps;j++) take(a[0]+(b[0]-a[0])*j/steps,a[1]+(b[1]-a[1])*j/steps);
      // A bilinear cell's extrema on the polygon boundary can also be at a
      // DEM grid-line crossing. Include those, independently of ring sampling.
      for(let axis=0;axis<2;axis++) {
        const lo=Math.min(a[axis],b[axis]),hi=Math.max(a[axis],b[axis]);
        if(hi-lo<EPS) continue;
        for(let k=Math.ceil((lo-origin[axis])/step);origin[axis]+k*step<=hi;k++) {
          const t=(origin[axis]+k*step-a[axis])/(b[axis]-a[axis]);
          take(a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t);
        }
      }
    }
    const x0=origin[0]+Math.ceil((c.box[0]-origin[0])/step)*step;
    const y0=origin[1]+Math.ceil((c.box[1]-origin[1])/step)*step;
    for(let y=y0;y<=c.box[3];y+=step) for(let x=x0;x<=c.box[2];x+=step)
      if(inCover(x,y,c)) take(x,y);
    c.waterHeight=Number.isFinite(min)?min:0;
  }
  return (x,y) => {
    // Water takes precedence where source land-cover layers overlap.
    let found;
    for(const c of cover) if(x>=c.box[0]&&x<=c.box[2]&&y>=c.box[1]&&y<=c.box[3]&&inCover(x,y,c)) {
      found=c;if(c.kind==='water') break;
    }
    return found;
  };
}

export function terrainGeometry(data, { rect, radiusFt=450, tier='high', height }) {
  const {centre,radius}=frame(data,height,radiusFt,rect), lim=limits(tier);
  const geo=new THREE.BufferGeometry(),positions=[],colours=[],indices=[],lookup=new Map();
  const coverAt=coverSampler(data,height);
  function vertex(p) {
    const key=p.map(v=>v.toFixed(7)).join(',');
    if(lookup.has(key)) return lookup.get(key);
    const [x,y]=p,c=coverAt(x,y),d=Math.hypot(x-Math.max(rect[0],Math.min(rect[2],x)),y-Math.max(rect[1],Math.min(rect[3],y)));
    // The yard seam is authoritative, including when water reaches the yard.
    // Ease a water surface from that edge by the same contract blend band.
    const t=Math.min(1,d/BLEND_FT),s=t*t*(3-2*t);
    const h=c?.kind==='water'?height(x,y)*(1-s)+c.waterHeight*s:height(x,y);
    const index=positions.length/3;positions.push(x,h,-y);
    colours.push(...(COVER_COLOURS[c?.kind]||COVER_COLOURS.ground));lookup.set(key,index);return index;
  }
  function emit(a,b,c) {
    if(Math.abs(cross(a,b,c))<EPS) return;
    if(cross(a,b,c)<0) [b,c]=[c,b];
    indices.push(vertex(a),vertex(b),vertex(c));
  }
  if(radius>0) {
    const angles=new Map();
    const add=p=>{let a=Math.atan2(p[1]-centre[1],p[0]-centre[0]);if(a<0)a+=TAU;angles.set(a.toFixed(12),a);};
    const corners=[[rect[0],rect[1]],[rect[2],rect[1]],[rect[2],rect[3]],[rect[0],rect[3]]];
    for(let k=0;k<4;k++) {
      const a=corners[k],b=corners[(k+1)%4],n=Math.ceil(distance(a,b)/lim.ringStepFt);
      for(let i=0;i<n;i++) add([a[0]+(b[0]-a[0])*i/n,a[1]+(b[1]-a[1])*i/n]);
    }
    const segments=Math.max(8,Math.ceil(TAU*radius/lim.outerStepFt));
    for(let i=0;i<segments;i++) {const a=TAU*i/segments;angles.set(a.toFixed(12),a);}
    const rays=[...angles.values()].sort((a,b)=>a-b).map(a=>{
      const dx=Math.cos(a),dy=Math.sin(a);
      const rx=Math.abs(dx)>EPS?(rect[2]-rect[0])/2/Math.abs(dx):Infinity;
      const ry=Math.abs(dy)>EPS?(rect[3]-rect[1])/2/Math.abs(dy):Infinity;
      return {dx,dy,inner:Math.min(rx,ry)};
    });
    const ring=d=>rays.map(ray=>{
      const r=Math.min(radius,ray.inner+d);
      const p=[centre[0]+ray.dx*r,centre[1]+ray.dy*r];
      if(d===0 && ray.inner<=radius) {p[0]=Math.max(rect[0],Math.min(rect[2],p[0]));p[1]=Math.max(rect[1],Math.min(rect[3],p[1]));}
      return p;
    });
    const rectInCircle=corners.every(p=>distance(p,centre)<=radius);
    function face(a,b,c) {
      if(rectInCircle) emit(a,b,c);
      else for(const poly of outsideRect([a,b,c],rect)) for(let k=1;k<poly.length-1;k++) emit(poly[0],poly[k],poly[k+1]);
    }
    let d=0,previous=ring(0);
    while(d<radius) {
      d=Math.min(radius,d+lim.ringStepFt+(lim.outerStepFt-lim.ringStepFt)*Math.min(1,d/lim.growFt));
      const next=ring(d);
      for(let i=0;i<rays.length;i++) {
        const j=(i+1)%rays.length;
        face(previous[i],next[i],next[j]);face(previous[i],next[j],previous[j]);
      }
      previous=next;
    }
  }
  geo.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
  geo.setAttribute('color',new THREE.Float32BufferAttribute(colours,3));geo.setIndex(indices);
  geo.computeVertexNormals();return geo;
}

export function roadGeometry(data, height, { radiusFt=450 }={}) {
  const f=frame(data,height,radiusFt),out=mesh();
  function fill(poly,colour) {
    if(Math.abs(area(poly))<EPS) return;
    for(const part of outsideRect(poly,f.rect)) {
      const clipped=circleClip(part,f.centre,f.radius);
      for(let i=1;i<clipped.length-1;i++) upTriangle(out,clipped[0],clipped[i],clipped[i+1],height,colour,.15);
    }
  }
  for(const road of data.roads||[]) {
    const pts=road.points.filter((p,i)=>!i||distance(p,road.points[i-1])>EPS);
    if(pts.length<2 || f.radius<=0) continue;
    const half=road.width_ft/2,colour=road.cls==='street_limited'?[.145,.15,.155]:[.105,.11,.12];
    const normals=pts.slice(1).map((p,i)=>{const a=pts[i],len=distance(a,p);return [-(p[1]-a[1])/len,(p[0]-a[0])/len];});
    const offsets=pts.map((p,i)=>{
      if(!i) return normals[0].map(v=>v*half);
      if(i===pts.length-1) return normals.at(-1).map(v=>v*half);
      const a=normals[i-1],b=normals[i],sum=[a[0]+b[0],a[1]+b[1]],den=sum[0]*b[0]+sum[1]*b[1];
      const m=den>EPS?sum.map(v=>v*half/den):null;
      return m && Math.hypot(...m)<=half*2?m:null;
    });
    const shifted=(p,n,sign)=>[p[0]+n[0]*sign,p[1]+n[1]*sign];
    for(let i=0;i<pts.length-1;i++) {
      const a=pts[i],b=pts[i+1],normal=normals[i].map(v=>v*half),oa=offsets[i]||normal,ob=offsets[i+1]||normal;
      const al=shifted(a,oa,1),ar=shifted(a,oa,-1),bl=shifted(b,ob,1),br=shifted(b,ob,-1);
      const n=Math.max(1,Math.ceil(Math.max(distance(al,bl),distance(ar,br))/12));
      const at=(p,q,t)=>[p[0]+(q[0]-p[0])*t,p[1]+(q[1]-p[1])*t];
      for(let j=0;j<n;j++) {
        const l0=at(al,bl,j/n),r0=at(ar,br,j/n),l1=at(al,bl,(j+1)/n),r1=at(ar,br,(j+1)/n);
        fill([l0,r0,r1],colour);fill([l0,r1,l1],colour);
      }
      if(i>0 && !offsets[i]) for(const sign of [-1,1]) fill([a,shifted(a,normals[i-1].map(v=>v*half),sign),shifted(a,normal,sign)],colour);
    }
    // Round filled caps also cover the ends of separately compiled junctions.
    const n=Math.max(8,Math.ceil(TAU*half/12));
    for(const p of [pts[0],pts.at(-1)]) for(let i=0;i<n;i++) {
      const a=TAU*i/n,b=TAU*(i+1)/n;
      fill([p,[p[0]+half*Math.cos(a),p[1]+half*Math.sin(a)],[p[0]+half*Math.cos(b),p[1]+half*Math.sin(b)]],colour);
    }
  }
  return geometry(out);
}

function rotatedRectangle(outline,degrees) {
  function at(angle) {
    const u=[Math.cos(angle),Math.sin(angle)],v=[-u[1],u[0]];
    const local=outline.map(p=>[p[0]*u[0]+p[1]*u[1],p[0]*v[0]+p[1]*v[1]]),box=bounds(local);
    return {u,v,box,area:(box[2]-box[0])*(box[3]-box[1])};
  }
  let best;
  if(degrees!==null && Number.isFinite(degrees)) best=at(degrees*Math.PI/180);
  else for(let i=0;i<outline.length;i++) {
    const p=outline[i],q=outline[(i+1)%outline.length],candidate=at(Math.atan2(q[1]-p[1],q[0]-p[0]));
    if(!best || candidate.area<best.area) best=candidate;
  }
  if(degrees===null && best.box[2]-best.box[0]<best.box[3]-best.box[1])
    best=at(Math.atan2(best.u[1],best.u[0])+Math.PI/2);
  const {u,v,box}=best;
  const point=(a,b)=>[a*u[0]+b*v[0],a*u[1]+b*v[1]];
  return {corners:[[box[0],box[1]],[box[2],box[1]],[box[2],box[3]],[box[0],box[3]]].map(p=>point(...p)),
    point,box,length:box[2]-box[0],width:box[3]-box[1]};
}
function centroid(outline) {
  let x=0,y=0,a=0;
  for(let i=0;i<outline.length;i++) {
    const p=outline[i],q=outline[(i+1)%outline.length],c=p[0]*q[1]-q[0]*p[1];
    a+=c;x+=(p[0]+q[0])*c;y+=(p[1]+q[1])*c;
  }
  return [x/(3*a),y/(3*a)];
}
function wall(out,a,b,bottom,top,colour) {
  triangle(out,world(a,bottom),world(b,bottom),world(b,top),colour);
  triangle(out,world(a,bottom),world(b,top),world(a,top),colour);
}
function insetRing(ring,inset) {
  return ring.map((p,i)=>{
    const before=ring[(i+ring.length-1)%ring.length],after=ring[(i+1)%ring.length];
    const a=distance(before,p),b=distance(p,after),n0=[-(p[1]-before[1])/a,(p[0]-before[0])/a],n1=[-(after[1]-p[1])/b,(after[0]-p[0])/b];
    const sum=[n0[0]+n1[0],n0[1]+n1[1]],den=sum[0]*n1[0]+sum[1]*n1[1];
    const k=den>EPS?Math.min(inset/den,2*inset/Math.max(EPS,Math.hypot(...sum))):0;
    return [p[0]+sum[0]*k,p[1]+sum[1]*k];
  });
}

export function houseGeometry(data, height, { radiusFt=450 }={}) {
  const f=frame(data,height,radiusFt),walls=mesh(),roofs=mesh();
  const siding=[[.46,.34,.235],[.52,.45,.34],[.39,.40,.38],[.28,.34,.39]];
  for(const h of data.houses||[]) {
    let outline=cleanRing(h.outline);
    if(outline.length<3 || Math.abs(area(outline))<EPS) continue;
    if(area(outline)<0) outline=[...outline].reverse();
    const rectangle=rotatedRectangle(outline,h.ridge_deg),cs=rectangle.corners;
    // Dropping a boundary-straddling shell preserves closed roof/wall edges.
    if([...outline,...(h.roof==='flat'?[]:cs)].some(p=>distance(p,f.centre)>f.radius)) continue;
    const base=Math.min(...outline.map(p=>height(...p)),height(...centroid(outline)));
    const rise=h.roof==='flat'?0:Math.max(0,Math.min(Math.min(rectangle.length,rectangle.width)/2*Math.tan(Math.PI/6),h.height_ft-8));
    const wallHeight=h.roof==='flat'?h.height_ft:Math.max(8,h.height_ft-rise),plate=base+wallHeight;
    const t=h.tone*(siding.length-1),i=Math.min(siding.length-2,Math.floor(t));
    let colour=mix(siding[i],siding[i+1],t-i);
    if(h.estimated) colour=mix(colour,[.68,.69,.70],.35);
    const roofColour=mix([.095,.085,.075],[.055,.07,.085],h.tone);
    for(let j=0;j<outline.length;j++) wall(walls,outline[j],outline[(j+1)%outline.length],base-1,plate,colour);
    if(h.roof==='flat') {
      const indices=THREE.ShapeUtils.triangulateShape(outline.map(p=>new THREE.Vector2(...p)),[]);
      for(const [a,b,c] of indices) upTriangle(roofs,outline[a],outline[b],outline[c],()=>plate,roofColour);
      const inner=insetRing(outline,.5);
      for(let j=0;j<outline.length;j++) {
        const k=(j+1)%outline.length;
        wall(roofs,outline[j],outline[k],plate,plate+2,roofColour);
        wall(roofs,inner[k],inner[j],plate,plate+2,roofColour);
        upTriangle(roofs,outline[j],outline[k],inner[k],()=>plate+2,roofColour);
        upTriangle(roofs,outline[j],inner[k],inner[j],()=>plate+2,roofColour);
      }
    } else {
      const {box,point,length,width}=rectangle,mid=(box[1]+box[3])/2;
      const inset=h.roof==='hip'?Math.min(width/2,length/2):0;
      const r0=point(box[0]+inset,mid),r1=point(box[2]-inset,mid),top=plate+rise;
      function face(a,b,c) {
        if(cross(a[0],b[0],c[0])<0) [b,c]=[c,b];
        triangle(roofs,world(a[0],a[1]),world(b[0],b[1]),world(c[0],c[1]),roofColour);
      }
      face([cs[0],plate],[cs[1],plate],[r1,top]);face([cs[0],plate],[r1,top],[r0,top]);
      face([cs[2],plate],[cs[3],plate],[r0,top]);face([cs[2],plate],[r0,top],[r1,top]);
      if(h.roof==='hip') {
        face([cs[1],plate],[cs[2],plate],[r1,top]);face([cs[3],plate],[cs[0],plate],[r0,top]);
      } else {
        // Gable end triangles close the shell at the plate. Their winding
        // follows the same CCW rectangle as the exterior walls.
        triangle(walls,world(cs[1],plate),world(cs[2],plate),world(r1,top),colour);
        triangle(walls,world(cs[3],plate),world(cs[0],plate),world(r0,top),colour);
      }
    }
  }
  return {walls:geometry(walls),roofs:geometry(roofs)};
}

function hash(text) {
  let h=2166136261;
  for(let i=0;i<text.length;i++) {h^=text.charCodeAt(i);h=Math.imul(h,16777619);}
  return h>>>0;
}
function random(seed) {
  let t=(seed+0x6D2B79F5)>>>0;
  t=Math.imul(t^(t>>>15),t|1);t^=t+Math.imul(t^(t>>>7),t|61);
  return ((t^(t>>>14))>>>0)/4294967296;
}
export function woodCards(data, height, { radiusFt=450, tier='high' }={}) {
  const f=frame(data,height,radiusFt),step=Math.sqrt(450),candidates=[];
  for(const cover of data.cover||[]) {
    if(cover.kind!=='wood') continue;
    const seed=hash(JSON.stringify(cover.rings)),box=bounds(cover.rings[0]);
    const minX=Math.max(box[0],f.centre[0]-f.radius),maxX=Math.min(box[2],f.centre[0]+f.radius);
    const minY=Math.max(box[1],f.centre[1]-f.radius),maxY=Math.min(box[3],f.centre[1]+f.radius);
    for(let j=Math.floor(minY/step);j<=Math.floor(maxY/step);j++) for(let i=Math.floor(minX/step);i<=Math.floor(maxX/step);i++) {
      const id=hash(`${seed}:${i}:${j}`),x=(i+.2+.6*random(id))*step,y=(j+.2+.6*random(id^0xAE87))*step;
      if(distance([x,y],f.centre)>f.radius || inRect(x,y,f.rect) || !inCover(x,y,cover)) continue;
      candidates.push({x,y,id});
    }
  }
  const cap=limits(tier).cards;
  // Hash order decorrelates selection from both polygon order and distance.
  // An evenly spaced stride across that order retains the whole wood's spread.
  candidates.sort((a,b)=>a.id-b.id||a.x-b.x||a.y-b.y);
  const count=Math.min(cap,candidates.length),offsets=new Float32Array(count*3),scales=new Float32Array(count),rotations=new Float32Array(count),seeds=new Float32Array(count);
  for(let i=0;i<count;i++) {
    const p=candidates[Math.floor(i*candidates.length/count)],r=random(p.id^0x45D9);
    offsets.set([p.x,height(p.x,p.y),-p.y],i*3);scales[i]=.8+.45*r;
    rotations[i]=TAU*random(p.id^0x71EA);seeds[i]=random(p.id^0xF7A3);
  }
  return {count,offsets,scales,rotations,seeds};
}
