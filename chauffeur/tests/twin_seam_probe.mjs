// Offline seam diagnostic. Input/output coordinates are building-local feet,
// z up; raycasting uses the generated scene's full metre/world transforms.
import * as THREE from 'three';
import {roofBounds, planes, endKind} from '../static/twin/twin_roof.js';
import {roofPoint} from '../static/twin/roof_supports.js';

const rect = r => [[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]];
const height = (s,p) => Math.min(...planes(s).map(q=>q[0]*p[0]+q[1]*p[1]+q[2]));
const project = (p,a,b) => {
  const d=b.map((v,k)=>v-a[k]), n=d[0]**2+d[1]**2;
  const t=Math.max(0,Math.min(1,((p[0]-a[0])*d[0]+(p[1]-a[1])*d[1])/n));
  return a.map((v,k)=>v+t*d[k]);
};
const inside = (p,poly) => {
  let yes=false;
  for(let i=0,j=poly.length-1;i<poly.length;j=i++){
    const a=poly[i],b=poly[j];
    if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])yes=!yes;
  }return yes;
};
const footprint = s => rect(roofBounds({...s,roof_frame:null})).map(p=>roofPoint(s,p));

// Cancel collinear triangle edges by interval, including T junctions created
// by solid cuts. Only real visible skin boundaries are sampled, not diagonals.
function boundaries(surface,index){
  const edges=[];
  for(let t=0;t<surface.section.length;t++)if(surface.section[t]===index){
    const tri=[0,3,6].map(k=>Array.from(surface.positions.slice(t*9+k,t*9+k+3)));
    for(let j=0;j<3;j++)edges.push([tri[j],tri[(j+1)%3],tri[(j+2)%3]]);
  }
  return edges.flatMap(([a,b,interior],i)=>{
    const dx=b[0]-a[0],dy=b[1]-a[1],n=dx*dx+dy*dy;
    if(n<1e-10)return [];
    let spans=[[0,1]];
    edges.forEach(([c,d],j)=>{
      if(i===j||dx*(d[0]-c[0])+dy*(d[1]-c[1])>=0)return;
      if([c,d].some(p=>Math.abs(dx*(p[1]-a[1])-dy*(p[0]-a[0]))>1e-5*Math.sqrt(n)))return;
      const [lo,hi]=[c,d].map(p=>((p[0]-a[0])*dx+(p[1]-a[1])*dy)/n).sort((a,b)=>a-b);
      spans=spans.flatMap(([u,v])=>[[u,Math.min(v,lo)],[Math.max(u,hi),v]].filter(([u,v])=>v-u>1e-6));
    });
    return spans.map(span=>[...span.map(t=>a.map((v,k)=>v+t*(b[k]-v))),interior]);
  });
}

export function seamGaps(out,building,{reach=1.5,step=.5,lift=.05}={}){
  if(!(reach>0&&step>0&&lift>0))throw new RangeError('positive reach, step and lift required');
  const b=typeof building==='object'?building:null;
  if(!b)throw new TypeError('building must be the structural building record');
  const surface=out.roofSurfaces.get(b.id);
  if(!surface)return [];
  const ss=surface.sections,polys=ss.map(footprint),contacts=[];
  const levels=new Map(b.levels.map(l=>[l.id,l]));
  for(const w of b.walls||[]){
    if(w.state==='ghost'||w.kind==='separator'||Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1])<1e-8)continue;
    const level=levels.get(w.level),floor=level?.elevation||0;
    contacts.push({id:w.id,a:w.from,b:w.to,low:floor,top:()=>floor+(w.height??level?.ceiling??0)});
  }
  ss.forEach((s,i)=>{
    const poly=polys[i];
    poly.forEach((a,j)=>contacts.push({id:s.id,section:i,a,b:poly[(j+1)%4],low:-Infinity,slab:s.thickness_ft??.25,top:p=>height(s,p)}));
    if(!['gable','hip'].includes(s.kind))return;
    const axis=s.ridge==='y'?1:0,other=1-axis;
    for(const end of [0,1]){
      if(!['gable','clip'].includes(endKind(s,`${axis?'y':'x'}${end}`)))continue;
      const a=[],c=[];a[axis]=c[axis]=s.rect[axis+2*end];
      a[other]=s.rect[other];c[other]=s.rect[other+2];
      contacts.push({id:s.id+':gable:'+end,section:i,a:roofPoint(s,a),b:roofPoint(s,c),
        low:levels.get(s.level)?.elevation||0,top:p=>height(s,p)});
    }
  });
  const angle=(b.rotation||0)*Math.PI/180,c=Math.cos(angle),s=Math.sin(angle),pos=b.position||[0,0];
  const level=b.levels[0],base=(out.levelElevations[`${b.id}:${level.id}`]??((b.base||0)+level.elevation))-level.elevation;
  const world=p=>new THREE.Vector3((pos[0]+c*p[0]-s*p[1])*.3048,
    (base+p[2])*.3048,(-pos[1]-s*p[0]-c*p[1])*.3048);
  out.root.updateMatrixWorld(true);
  const meshes=[],saved=new Map();
  out.root.traverse(o=>{
    if(!o.isMesh||o.layers.isEnabled(31)||/rain/i.test(o.name))return;
    const mats=Array.isArray(o.material)?o.material:[o.material];
    if(mats.some(m=>/rain/i.test(m.name)))return;
    // Honour hidden ancestors: cutaway and full-wall copies must not mask gaps.
    for(let p=o;p;p=p.parent)if(!p.visible)return;
    meshes.push(o);
    for(const m of mats)if(!saved.has(m)){saved.set(m,m.side);m.side=THREE.DoubleSide;}
  });
  const gaps=[],ray=new THREE.Raycaster(),seen=new Set();
  try{
    ss.forEach((roof,i)=>{
      for(const [a,b,interior] of boundaries(surface,i)){
        const length=Math.hypot(b[0]-a[0],b[1]-a[1]),n=Math.max(1,Math.ceil(length/step));
        for(let k=0;k<n;k++){
          const t=(k+.5)/n,p=a.map((v,j)=>v+t*(b[j]-v));p[2]+=lift;
          // Float32 corners and metre transforms can put an exact-edge ray a
          // few ulps outside the siding. Move 1e-5 ft into this skin triangle.
          const inward=[interior[0]-p[0],interior[1]-p[1]],len=Math.hypot(...inward);
          p[0]+=inward[0]/len*1e-5;p[1]+=inward[1]/len*1e-5;
          // Hidden dormer/interior edges are task 2's below-parent test, not
          // an outside seam. Test only boundaries exposed to the sky.
          if(ss.some((s,j)=>j!==i&&(s.roof||s.id)===(roof.roof||roof.id)
            &&inside(p,polys[j])&&height(s,p)>p[2]+1e-5))continue;
          for(const contact of contacts){
            if(contact.section===i)continue;
            const q=project(p,contact.a,contact.b),dx=q[0]-p[0],dy=q[1]-p[1],d=Math.hypot(dx,dy);
            if(d<1e-8||d>reach+1e-5||p[2]<contact.low||contact.top(q)<p[2]-1e-5)continue;
            if(contact.slab!==undefined&&contact.top(q)-contact.slab>p[2]+1e-5)continue;
            const origin=world(p),target=world([...q,p[2]]),dir=target.sub(origin).normalize();
            // Stop at this contact: trim or an unrelated wall behind it must
            // not hide an opening in the surface being checked.
            ray.set(origin,dir);ray.near=1e-7;ray.far=Math.min(reach,d+1e-4)*.3048;
            if(ray.intersectObjects(meshes,false).length)continue;
            const key=[i,contact.id,...p.map(v=>v.toFixed(5))].join(':');
            if(!seen.has(key)){seen.add(key);gaps.push({building:building.id,roof:roof.id,against:contact.id,at:p});}
          }
        }
      }
    });
  }finally{for(const [m,side] of saved)m.side=side;}
  return gaps;
}

// Inspect the band under a gable rake from above, with real exterior culling.
// A downward siding bridge must never conceal an absent roof in this probe.
export function elevatedSeamGaps(out, b, lowerId, upperId, {step=.5}={}) {
  const ss=out.roofSurfaces.get(b.id).sections;
  const lower=ss.find(s=>s.id===lowerId),upper=ss.find(s=>s.id===upperId);
  const axis=upper.ridge==='y'?1:0,across=1-axis,bounds=roofBounds(upper);
  const angle=(b.rotation||0)*Math.PI/180,c=Math.cos(angle),s=Math.sin(angle),pos=b.position||[0,0];
  const level=b.levels[0],base=(out.levelElevations[`${b.id}:${level.id}`]??((b.base||0)+level.elevation))-level.elevation;
  const world=p=>new THREE.Vector3((pos[0]+c*p[0]-s*p[1])*.3048,
    (base+p[2])*.3048,(-pos[1]-s*p[0]-c*p[1])*.3048);
  const meshes=[],saved=new Map(),gaps=[],ray=new THREE.Raycaster();
  out.root.updateMatrixWorld(true);
  out.root.traverse(o=>{
    if(!o.isMesh||o.layers.isEnabled(31))return;
    for(let p=o;p;p=p.parent)if(!p.visible)return;
    meshes.push(o);
    for(const m of Array.isArray(o.material)?o.material:[o.material])
      if(!saved.has(m)){saved.set(m,m.side);m.side=THREE.FrontSide;}
  });
  try {
    for(const end of [0,1]){
      const wall=upper.rect[axis+end*2],edge=bounds[axis+end*2],sign=end?1:-1;
      if(endKind(upper,`${axis?'y':'x'}${end}`)==='hip'||Math.abs(wall-edge)<1e-5)continue;
      if(lower.rect[axis]>Math.max(wall,edge)||lower.rect[axis+2]<Math.min(wall,edge))continue;
      const lo=Math.max(lower.rect[across],upper.rect[across]),hi=Math.min(lower.rect[across+2],upper.rect[across+2]);
      const n=Math.ceil((hi-lo)/step);
      for(let k=0;k<n;k++)for(const f of [.1,.5,.9]){
        const target=[];target[across]=lo+(hi-lo)*(k+.5)/n;target[axis]=edge+(wall-edge)*f;
        target[2]=height(lower,target);
        for(const [distance,rise] of [[10,8],[4,3],[0,8]]){
          const eye=[...target];eye[axis]+=sign*distance;eye[2]+=rise;
          const origin=world(eye),delta=world(target).sub(origin);
          ray.set(origin,delta.clone().normalize());ray.near=1e-7;ray.far=delta.length()+1e-4;
          if(!ray.intersectObjects(meshes,false).length)gaps.push({roof:lowerId,against:upperId,at:target,eye});
        }
      }
    }
  } finally {for(const [m,side] of saved)m.side=side;}
  return gaps;
}
