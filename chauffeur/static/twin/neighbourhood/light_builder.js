// Shared browser/offline reducer. The caller supplies the light header hash;
// no secure-context browser APIs are required on a plain HTTP HA connection.
import * as THREE from 'three';
import {bakeType} from './bake.js';

// Each checkpoint checks cancellation even when the caller needs no yields.
// Long loops give the UI a turn after at most 25 ms between splittable units.
function controls({pause,signal,onProgress}) {
  const check=()=>{if(signal?.aborted)throw Object.assign(new Error('Saving was cancelled. Your edits are still here.'),{name:'AbortError'});};
  let last=performance.now();
  const rest=async()=>{check();await pause?.();check();last=performance.now();};
  const atomic_ms={};
  return {check,pause:rest,atomic_ms,
    atomic(name,work){const start=performance.now();try{return work();}finally{atomic_ms[name]=Math.max(atomic_ms[name]||0,performance.now()-start);}},
    due:()=>{check();return !!pause&&performance.now()-last>=25;},
    async stage(text){check();onProgress?.(text);await rest();}};
}

const METRES_PER_FOOT=.3048, OPENING_OFFSET=.045;
const WALLS=new Set(['wall_skin','storey_rim','gable-skin','roof-step','dormer-wall']);
const KEEP=new Set(['roof','foundation','fascia','soffit','porch_ceiling','porch-floor','underside','porch-beam','chimney']);
const vertexAt=(g,i)=>new THREE.Vector3().fromBufferAttribute(g.attributes.position,i);
const trianglesInRange=(g,r)=>{const o=[];for(let i=r.start;i<r.start+r.count;i+=3)o.push([0,1,2].map(k=>g.index?g.index.getX(i+k):i+k));return o;};
const triangleCross=(a,b,c)=>b.clone().sub(a).cross(c.clone().sub(a));

function components(g,list) {
  const key=v=>v.toArray().map(x=>Math.round(x*2000)).join(),id=new Map(),up=[];
  const find=i=>{while(up[i]!==i)i=up[i]=up[up[i]];return i;};
  const rows=list.map(t=>{
    const p=t.map(i=>vertexAt(g,i)),n=p.map(v=>{const k=key(v);if(!id.has(k)){id.set(k,up.length);up.push(up.length);}return id.get(k);});
    up[find(n[1])]=find(n[0]);up[find(n[2])]=find(n[0]);return {t,p,n:n[0]};
  });
  const out=new Map();
  for(const r of rows){const k=find(r.n);if(!out.has(k))out.set(k,[]);out.get(k).push(r);}
  return [...out.values()];
}

class MeshWriter {
  constructor(){this.slots=new Map();}
  slot(s){
    const k=JSON.stringify([s.slot,s.id,s.accent||null,!!s.naturalFloor]);
    if(!this.slots.has(k))this.slots.set(k,{slot:s,p:[],n:[],u:[],i:[],ranges:[]});
    return this.slots.get(k);
  }
  tri(s,g,t){
    const o=this.slot(s),b=o.p.length/3,uv=g.attributes.uv,n=g.attributes.normal;
    t.forEach((i,k)=>{o.p.push(...vertexAt(g,i).toArray());o.n.push(n.getX(i),n.getY(i),n.getZ(i));o.u.push(uv?.getX(i)??0,uv?.getY(i)??0);o.i.push(b+k);});
  }
  quad(s,q,n,openingId){
    const o=this.slot(s),b=o.p.length/3,start=o.i.length,t=new THREE.Vector3(n.z,0,-n.x);
    if(t.lengthSq()<1e-6)t.set(1,0,0);
    t.normalize();const up=n.clone().cross(t);
    for(const v of q){o.p.push(...v.toArray());o.n.push(...n.toArray());o.u.push(v.dot(t)/METRES_PER_FOOT,(Math.abs(n.y)>.7?v.dot(up):v.y)/METRES_PER_FOOT);}
    const f=triangleCross(q[0],q[1],q[2]).dot(n)>0?[0,1,2,0,2,3]:[0,2,1,0,3,2];
    o.i.push(...f.map(x=>x+b));if(openingId)o.ranges.push({openingId,start,count:6});
  }
}

// Upright rectangle on a facade: frame {o,t,n}, x along t, y is world height.
function emitRectangle(out,s,f,[x0,y0,x1,y1],d,id) {
  if(x1-x0<.01||y1-y0<.01)return;
  const at=(x,y)=>f.o.clone().addScaledVector(f.t,x).addScaledVector(f.n,d).setY(y);
  out.quad(s,[at(x0,y0),at(x1,y0),at(x1,y1),at(x0,y1)],f.n,id);
}
function emitGarageGroove(out,s,f,[x0,y0,x1,y1],d) {
  emitRectangle(out,s,f,[x0,y0,x1,y1],d);const o=out.slot(s);
  for(let i=o.n.length-12;i<o.n.length;i+=3){o.n[i]=f.n.x*.2;o.n[i+1]=-.98;o.n[i+2]=f.n.z*.2;}
}
function facadeBounds(f,pts) {
  const b=[1e9,1e9,-1e9,-1e9];
  for(const v of pts){const x=v.clone().sub(f.o).dot(f.t);b[0]=Math.min(b[0],x);b[2]=Math.max(b[2],x);b[1]=Math.min(b[1],v.y);b[3]=Math.max(b[3],v.y);}
  return b;
}
const boundsUnion=b=>b.length?[Math.min(...b.map(x=>x[0])),Math.min(...b.map(x=>x[1])),Math.max(...b.map(x=>x[2])),Math.max(...b.map(x=>x[3]))]:null;

function componentBox(rows) { // upright box along the longest horizontal edge
  const faces=new Map();
  for(const r of rows){const n=triangleCross(...r.p),a=n.length();if(a<1e-10)continue;n.divideScalar(a);if(Math.abs(n.y)>.3)continue;
    n.y=0;n.normalize();if(n.x<-1e-3||Math.abs(n.x)<=1e-3&&n.z<0)n.negate();const k=n.x.toFixed(2)+','+n.z.toFixed(2),e=faces.get(k)||{n,a:0};e.a+=a;faces.set(k,e);}
  const face=[...faces.values()].sort((a,b)=>b.a-a.a)[0]?.n||new THREE.Vector3(0,0,1),best=new THREE.Vector3(face.z,0,-face.x);
  const t=best.normalize(),n=new THREE.Vector3(-t.z,0,t.x),b=[1e9,1e9,1e9,-1e9,-1e9,-1e9];
  for(const r of rows)for(const v of r.p)[v.dot(t),v.y,v.dot(n)].forEach((x,k)=>{b[k]=Math.min(b[k],x);b[k+3]=Math.max(b[k+3],x);});
  return {t,n,b};
}
function emitComponentBox(out,s,{t,n,b},bottom) {
  const at=(x,y,z)=>t.clone().multiplyScalar(x).addScaledVector(n,z).setY(y),[x0,y0,z0,x1,y1,z1]=b;
  const up=new THREE.Vector3(0,1,0),neg=v=>v.clone().negate();
  out.quad(s,[at(x0,y0,z1),at(x1,y0,z1),at(x1,y1,z1),at(x0,y1,z1)],n);
  out.quad(s,[at(x0,y0,z0),at(x1,y0,z0),at(x1,y1,z0),at(x0,y1,z0)],neg(n));
  out.quad(s,[at(x1,y0,z0),at(x1,y0,z1),at(x1,y1,z1),at(x1,y1,z0)],t);
  out.quad(s,[at(x0,y0,z0),at(x0,y0,z1),at(x0,y1,z1),at(x0,y1,z0)],neg(t));
  out.quad(s,[at(x0,y1,z0),at(x1,y1,z0),at(x1,y1,z1),at(x0,y1,z1)],up);
  if(bottom)out.quad(s,[at(x0,y0,z0),at(x1,y0,z0),at(x1,y0,z1),at(x0,y0,z1)],neg(up));
}

function simplifyRailing(out,s,g,list,log,keep) {
  const comps=[];
  for(const c of components(g,list)){const x=componentBox(c),b=x.b,front=c.reduce((a,r)=>a+Math.abs(triangleCross(...r.p).dot(x.n))/2,0)/2;
    if(front<.7*(b[3]-b[0])*(b[4]-b[1])&&c.length>12)c.forEach(r=>keep.tri(s,g,r.t));else comps.push(x);}
  const size=({b})=>[b[3]-b[0],b[4]-b[1],b[5]-b[2]];
  const isPicket=x=>{const [a,h,d]=size(x);return h>.4&&a<.07&&d<.07;},pickets=comps.filter(isPicket);
  for(const x of comps)if(!isPicket(x)&&Math.max(...size(x))>=.15)emitComponentBox(out,s,x,x.b[1]>1.5);
  const mid=x=>x.t.clone().multiplyScalar((x.b[0]+x.b[3])/2).addScaledVector(x.n,(x.b[2]+x.b[5])/2).setY(0);
  // Every third picket, three times as wide: the same cover at a distance.
  pickets.forEach((x,i)=>{
    if(pickets.length<4){emitComponentBox(out,s,x,false);return;}
    if(i%3!==1)return;
    const near=pickets[i+1]||pickets[i-1];
    const [a,,d]=size(x),w=1.5*Math.max(a,d),c=mid(x),run=mid(near).sub(c);
    if(run.lengthSq()<1e-6)return;run.normalize();const n=new THREE.Vector3(-run.z,0,run.x);
    const at=(k,y)=>c.clone().addScaledVector(run,k*w).setY(y),q=[at(-1,x.b[1]),at(1,x.b[1]),at(1,x.b[4]),at(-1,x.b[4])];
    out.quad(s,q,n);out.quad(s,q,n.clone().negate());
  });
}

function emitOpening(out,id,parts,skins,log) {
  const pts=k=>parts.filter(k).flatMap(p=>p.list.flatMap(t=>t.map(i=>vertexAt(p.g,i))));
  const isLeaf=p=>['glass','door','garage'].includes(p.s.slot)&&p.kind!=='door_hardware',leaf=pts(isLeaf);
  if(!leaf.length){log.missed.push(id+': no leaf');return;}
  const c=new THREE.Box3().setFromPoints(leaf).getCenter(new THREE.Vector3()),areas=new Map();
  for(const p of parts.filter(isLeaf))for(const t of p.list){
    const n=triangleCross(...t.map(i=>vertexAt(p.g,i))),a=n.length();if(a<1e-9)continue;n.divideScalar(a);if(Math.abs(n.y)>.5)continue;
    if(n.x<-1e-3||Math.abs(n.x)<=1e-3&&n.z<0)n.negate();
    const k=[n.x,n.z].map(v=>v.toFixed(2)).join(),e=areas.get(k)||{n,a:0};e.a+=a;areas.set(k,e);
  }
  const axis=[...areas.values()].sort((a,b)=>b.a-a.a)[0]?.n;
  if(!axis){log.missed.push(id+': no axis');return;}
  let hit=null,best=.6,lean=-1e9;
  for(const w of skins){
    if(Math.abs(w.n.dot(axis))<.98)continue;
    const d=w.p[0].clone().sub(c).dot(w.n),out2=w.n.dot(c.clone().sub(skins.centre));if(Math.abs(d)>best+.02||Math.abs(d)>best-.02&&out2<=lean)continue;
    const q=c.clone().addScaledVector(w.n,d);if(!new THREE.Triangle(...w.p).containsPoint(q))continue;
    best=Math.abs(d);lean=out2;hit={n:w.n.clone().setY(0).normalize(),o:q};
  }
  if(!hit){
    // Shared walls between adjacent storey volumes disappear in the exterior
    // visibility cut. Keep the opening at its authored skin, behind that shell.
    for(const w of skins.hidden||[]){
      if(Math.abs(w.n.dot(axis))<.98)continue;
      const d=w.p[0].clone().sub(c).dot(w.n),q=c.clone().addScaledVector(w.n,d);
      if(Math.abs(d)<best&&new THREE.Triangle(...w.p).containsPoint(q)){
        best=Math.abs(d);hit={n:w.n.clone().setY(0).normalize(),o:q};
      }
    }
    if(hit)(log.occludedOpenings??=[]).push(id);
  }
  if(!hit){log.missed.push(id+': no wall');return;}
  const f={o:hit.o,n:hit.n,t:new THREE.Vector3(hit.n.z,0,-hit.n.x)};
  const trim=parts.find(p=>p.kind==='casing')||parts.find(p=>p.kind==='window_frame');
  const glass=parts.filter(p=>p.s.slot==='glass'),slab=parts.find(p=>p.s.slot==='garage')||parts.find(p=>p.kind==='door');
  const panes=glass.flatMap(p=>components(p.g,p.list).map(c=>facadeBounds(f,c.flatMap(x=>x.p))));
  const casing=pts(p=>p.kind==='casing'||p.kind==='window_frame'),outer=casing.length?facadeBounds(f,casing):null;
  let inner=boundsUnion(panes);
  if(slab){
    const l=inner=facadeBounds(f,pts(p=>p.s.slot===slab.s.slot&&p.kind!=='door_hardware'));if(slab.s.slot==='garage'){const n=4,h=(l[3]-l[1])/n,g=.03;
      for(let i=0;i<n;i++){emitRectangle(out,slab.s,f,[l[0],l[1]+i*h+(i?g:0),l[2],l[1]+(i+1)*h],OPENING_OFFSET);
        if(i)emitGarageGroove(out,slab.s,f,[l[0],l[1]+i*h,l[2],l[1]+i*h+g],OPENING_OFFSET);}}
    else emitRectangle(out,slab.s,f,l,OPENING_OFFSET);
    const rows=panes.map(b=>[...b]);
    for(let again=true;again;){again=false;
      for(let i=0;i<rows.length&&!again;i++)for(let j=0;j<i&&!again;j++){const a=rows[i],b=rows[j];
        if(a[0]-b[2]<.06&&b[0]-a[2]<.06&&a[1]-b[3]<.06&&b[1]-a[3]<.06){rows[j]=boundsUnion([a,b]);rows.splice(i,1);again=true;}}}
    for(const b of rows){const side=b[0]<l[0]-.05||b[2]>l[2]+.05||b[3]>l[3]+.05;emitRectangle(out,glass[0].s,f,b,side?OPENING_OFFSET:OPENING_OFFSET+.012,glass[0].openingId);}
  }else if(inner){
    emitRectangle(out,glass[0].s,f,inner,OPENING_OFFSET,glass[0].openingId);
    const gaps=k=>{const cuts=[],iv=panes.map(b=>[b[k],b[k+2]]).sort((a,b)=>a[0]-b[0]);let end=iv[0][1];
      for(const [a,b] of iv.slice(1)){if(a>end+.02)cuts.push([end,a]);end=Math.max(end,b);}return cuts;};
    if(trim){const across=gaps(1);
      for(const [a,b] of across)if(b-a>.03||across.length===1)emitRectangle(out,trim.s,f,[inner[0],a,inner[2],b],OPENING_OFFSET+.012);
      for(const [a,b] of gaps(0))if(b-a>.05)emitRectangle(out,trim.s,f,[a,inner[1],b,inner[3]],OPENING_OFFSET+.012);}
  }
  if(trim&&outer&&inner){const a=outer,b=inner,d=OPENING_OFFSET+(slab ? .004 : 0);
    for(const q of [[a[0],a[1],b[0],a[3]],[b[2],a[1],a[2],a[3]],[b[0],a[1],b[2],b[1]],[b[0],b[3],b[2],a[3]]])emitRectangle(out,trim.s,f,q,d);}
  if(inner&&glass.length&&panes.length===1){
    // A slider's meeting stile is connected to its perimeter frame. Looking
    // for separate components loses it; collect narrow upright face bounds.
    const bars=new Map();
    for(const part of parts.filter(p=>p.kind==='window_frame'))for(const triangle of part.list){
      const points=triangle.map(i=>vertexAt(part.g,i)),normal=triangleCross(...points).normalize();
      if(Math.abs(normal.dot(f.n))<.98)continue;
      const bounds=facadeBounds(f,points),width=bounds[2]-bounds[0],height=bounds[3]-bounds[1];
      if(width<.2&&height>.5&&bounds[0]>inner[0]+.02&&bounds[2]<inner[2]-.02){
        const key=[bounds[0],bounds[2]].map(v=>Math.round(v*1000)).join();
        const old=bars.get(key);bars.set(key,{slot:part.s,bounds:old?boundsUnion([old.bounds,bounds]):bounds});
      }
    }
    for(const {slot,bounds} of bars.values())emitRectangle(out,slot,f,bounds,OPENING_OFFSET+.018);
    if(bars.size)(log.sliderBars??=[]).push({id,count:bars.size});
  }
  const sh=parts.filter(p=>p.kind==='shutter');
  if(sh.length&&inner){
    const cs=sh.flatMap(p=>components(p.g,p.list).map(c=>facadeBounds(f,c.flatMap(x=>x.p)))),mid=(inner[0]+inner[2])/2;
    for(const side of [cs.filter(b=>(b[0]+b[2])/2<mid),cs.filter(b=>(b[0]+b[2])/2>=mid)])if(side.length)emitRectangle(out,sh[0].s,f,boundsUnion(side),OPENING_OFFSET+.02);
  }
}

// Join every coplanar run of triangles into its outline and cut it again.
// Returns null when the pieces overlap, so the caller keeps the original.
async function flattenPlane(group, ctl, union=false) {
  const {n,rows}=group,t=Math.abs(n.y)>.99?new THREE.Vector3(1,0,0):new THREE.Vector3(n.z,0,-n.x).normalize(),up=n.clone().cross(t);
  const G=1000,pts=new Map(),key=p=>p[0]+','+p[1];let area=0;
  const flat=rows.map(p=>p.map(v=>{const q=[Math.round(v.dot(t)*G),Math.round(v.dot(up)*G)];pts.set(key(q),q);return q;}));
  const all=[...pts.values()],edges=new Map();
  if(union){
    // Overlapping storey skins have crossing edges, not just shared vertices.
    // Split those crossings and retain only edges on the union boundary.
    const cross=(a,b)=>a[0]*b[1]-a[1]*b[0];
    const sub=(a,b)=>[a[0]-b[0],a[1]-b[1]];
    const faces=flat.filter(f=>Math.abs(cross(sub(f[1],f[0]),sub(f[2],f[0])))>2).map(f=>cross(sub(f[1],f[0]),sub(f[2],f[0]))<0?[f[0],f[2],f[1]]:f);
    const segments=faces.flatMap(f=>f.map((a,i)=>[a,f[(i+1)%3]]));
    const inside=p=>faces.some(f=>f.every((a,i)=>cross(sub(f[(i+1)%3],a),sub(p,a))>=-1e-5));
    for(const [a,b] of segments){
      if(ctl.due())await ctl.pause();
      const d=sub(b,a),length=Math.hypot(...d),cuts=[0,1];
      for(const [c,e] of segments){
        if(ctl.due())await ctl.pause();
        const v=sub(e,c),w=sub(c,a),det=cross(d,v);
        if(Math.abs(det)>1e-9){const t=cross(w,v)/det,u=cross(w,d)/det;if(t>0&&t<1&&u>=0&&u<=1)cuts.push(t);}
        else if(Math.abs(cross(w,d))<1e-5)for(const p of [c,e]){const t=((p[0]-a[0])*d[0]+(p[1]-a[1])*d[1])/(length*length);if(t>0&&t<1)cuts.push(t);}
      }
      cuts.sort((a,b)=>a-b);
      for(let i=1;i<cuts.length;i++){
        const lo=cuts[i-1],hi=cuts[i];if((hi-lo)*length<.01)continue;
        const mid=(lo+hi)/2,right=[a[0]+d[0]*mid+d[1]/length*.01,a[1]+d[1]*mid-d[0]/length*.01];
        if(inside(right))continue;
        const at=t=>[a[0]+d[0]*t,a[1]+d[1]*t].map(v=>Math.round(v*100)/100);
        const c=at(lo),e=at(hi);edges.set(key(c)+'|'+key(e),{a:c,b:e,w:1});
      }
    }
  }

  if(!union)for(const f of flat){
    if(ctl.due())await ctl.pause();
    const a2=(f[1][0]-f[0][0])*(f[2][1]-f[0][1])-(f[1][1]-f[0][1])*(f[2][0]-f[0][0]);if(Math.abs(a2)<2)continue;area+=Math.abs(a2)/2;
    const q=a2<0?[f[0],f[2],f[1]]:f;
    for(let k=0;k<3;k++){const a=q[k],b=q[(k+1)%3],dx=b[0]-a[0],dy=b[1]-a[1],l2=dx*dx+dy*dy;if(!l2)continue;
      const on=all.filter(c=>{const u=((c[0]-a[0])*dx+(c[1]-a[1])*dy)/l2;return u>1e-9&&u<1-1e-9&&Math.abs((c[0]-a[0])*dy-(c[1]-a[1])*dx)/Math.sqrt(l2)<1.5;})
        .sort((c,d)=>(c[0]-d[0])*dx+(c[1]-d[1])*dy);
      const run=[a,...on,b];
      for(let m=0;m<run.length-1;m++){const c=run[m],d=run[m+1],k1=key(c)+'|'+key(d),k2=key(d)+'|'+key(c);
        if((edges.get(k2)?.w||0)>0){edges.get(k2).w--;}else{const e=edges.get(k1)||{a:c,b:d,w:0};e.w++;edges.set(k1,e);}}}
  }
  const next=new Map();
  for(const e of edges.values())for(let w=0;w<e.w;w++){const k=key(e.a);if(!next.has(k))next.set(k,[]);next.get(k).push(e);}
  const loops=[];
  for(const k0 of next.keys())while(next.get(k0).length){
    if(ctl.due())await ctl.pause();
    const loop=[];let e=next.get(k0).pop();
    for(let guard=0;guard<20000;guard++){if(ctl.due())await ctl.pause();loop.push(e.a);const kb=key(e.b);if(kb===k0)break;
      const c=next.get(kb);if(!c?.length)return null;
      // tightest left turn keeps loops that touch at a corner apart
      let pick=0,bestTurn=-1e9;c.forEach((x,m)=>{const ax=e.b[0]-e.a[0],ay=e.b[1]-e.a[1],bx=x.b[0]-x.a[0],by=x.b[1]-x.a[1],turn=Math.atan2(ax*by-ay*bx,ax*bx+ay*by);if(turn>bestTurn){bestTurn=turn;pick=m;}});
      e=c.splice(pick,1)[0];}
    let ch=true,l=loop;while(ch&&l.length>3){ch=false;for(let m=0;m<l.length;m++){if(ctl.due())await ctl.pause();const a=l[(m+l.length-1)%l.length],b=l[m],c=l[(m+1)%l.length],len=Math.hypot(c[0]-a[0],c[1]-a[1]);
      if(!len||Math.abs((c[0]-a[0])*(b[1]-a[1])-(c[1]-a[1])*(b[0]-a[0]))/len<2){l=l.filter((_,x)=>x!==m);ch=true;break;}}}
    if(l.length>=3)loops.push(l);
  }
  const signed=l=>l.reduce((s,a,m)=>{const b=l[(m+1)%l.length];return s+a[0]*b[1]-b[0]*a[1];},0)/2;
  const inside=(l,p)=>{let r=false;for(let m=0,j=l.length-1;m<l.length;j=m++){const a=l[j],b=l[m];if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])r=!r;}return r;};
  const outer=loops.filter(l=>signed(l)>40).map(l=>({l,holes:[]})),holes=loops.filter(l=>signed(l)<-40);
  for(const h of holes){const p=h.reduce((s,v)=>[s[0]+v[0]/h.length,s[1]+v[1]/h.length],[0,0]),o=outer.filter(o=>inside(o.l,p)).sort((a,b)=>signed(a.l)-signed(b.l))[0];if(o)o.holes.push(h);}
  const d=rows[0][0].dot(n),result=[];let made=0;
  for(const o of outer){const vec=l=>l.map(v=>new THREE.Vector2(...v)),v=[o.l,...o.holes].flat();
    for(const f of ctl.atomic('triangulate',()=>THREE.ShapeUtils.triangulateShape(vec(o.l),o.holes.map(vec)))){const q=f.map(i=>v[i]);made+=Math.abs((q[1][0]-q[0][0])*(q[2][1]-q[0][1])-(q[1][1]-q[0][1])*(q[2][0]-q[0][0]))/2;
      const w=q.map(([x,y])=>t.clone().multiplyScalar(x/G).addScaledVector(up,y/G).addScaledVector(n,d));if(triangleCross(...w).dot(n)<0)w.reverse();result.push(w);}}
  return (union ? made>0 : Math.abs(made-area)<=Math.max(area*.01,2000))?result:null;
}
async function remeshPlanes(o,log,ctl) {
  const groups=new Map();
  for(let i=0;i<o.i.length;i+=3){
    if(ctl.due())await ctl.pause();
    const ix=[0,1,2].map(k=>o.i[i+k]),p=ix.map(j=>new THREE.Vector3(...o.p.slice(j*3,j*3+3))),n=triangleCross(...p);if(n.length()<2e-6)continue;n.normalize();
    const uv=ix.map(j=>o.u.slice(j*2,j*2+2)),upright=Math.abs(n.y)<.02;
    let k=n.toArray().map(x=>Math.round(x*200)).join()+'|'+Math.round(p[0].dot(n)*250);
    if(!groups.has(k))groups.set(k,{n,rows:[],src:[],upright});const g=groups.get(k);g.rows.push(p);g.src.push({p,uv,n:ix.map(j=>o.n.slice(j*3,j*3+3))});
  }
  const r={slot:o.slot,p:[],n:[],u:[],i:[],ranges:[]};
  for(const g of groups.values()){
    if(ctl.due())await ctl.pause();
    const made=await flattenPlane(g,ctl)||await flattenPlane(g,ctl,true),list=made&&made.length<g.rows.length?made:g.rows;if(!made)log.overlap=(log.overlap||0)+g.rows.length;
    // one uv frame for the plane, from its largest triangle
    const big=g.src.reduce((a,b)=>triangleCross(...b.p).length()>triangleCross(...a.p).length()?b:a),[A,B,C]=big.p,e1=B.clone().sub(A),e2=C.clone().sub(A),a=e1.dot(e1),b=e1.dot(e2),c=e2.dot(e2),det=a*c-b*b;
    const t=new THREE.Vector3(g.n.z,0,-g.n.x).normalize();
    for(const w of list){if(ctl.due())await ctl.pause();const base=r.p.length/3;for(const v of w){r.p.push(...v.toArray());r.n.push(...g.n.toArray());
      if(g.upright)r.u.push(v.dot(t)/METRES_PER_FOOT,v.y/METRES_PER_FOOT);
      else{const q=v.clone().sub(A),x=(c*q.dot(e1)-b*q.dot(e2))/det,y=(a*q.dot(e2)-b*q.dot(e1))/det;for(let k=0;k<2;k++)r.u.push(big.uv[0][k]+x*(big.uv[1][k]-big.uv[0][k])+y*(big.uv[2][k]-big.uv[0][k]));}}
      r.i.push(base,base+1,base+2);}
  }
  return r;
}

// Drop triangles no outside view can reach: inner wall faces and buried pieces.
async function cullHiddenFaces(meshes,log,ctl) {
  const T=[];for(const m of meshes)for(let i=0;i<m.i.length;i+=3){const p=[0,1,2].flatMap(k=>m.p.slice(m.i[i+k]*3,m.i[i+k]*3+3));T.push(p);}
  const N=T.length,E=new Float64Array(N*9);T.forEach((p,i)=>{for(let k=0;k<3;k++){E[i*9+k]=p[k];E[i*9+3+k]=p[3+k]-p[k];E[i*9+6+k]=p[6+k]-p[k];}});
  const dirs=[];for(const el of [-.35,-.08,.12,.45,1])for(let a=0;a<16;a++){const w=(a+(el>0?.37:.11))*Math.PI/8;dirs.push([Math.cos(w)*Math.cos(el),Math.sin(el),Math.sin(w)*Math.cos(el)]);}dirs.push([.02,1,.03]);
  let last=0;
  const hits=(j,o,d)=>{const b=j*9,e1x=E[b+3],e1y=E[b+4],e1z=E[b+5],e2x=E[b+6],e2y=E[b+7],e2z=E[b+8],px=d[1]*e2z-d[2]*e2y,py=d[2]*e2x-d[0]*e2z,pz=d[0]*e2y-d[1]*e2x,det=e1x*px+e1y*py+e1z*pz;
    if(Math.abs(det)<1e-12)return false;const tx=o[0]-E[b],ty=o[1]-E[b+1],tz=o[2]-E[b+2],u=(tx*px+ty*py+tz*pz)/det;if(u<-1e-6||u>1.000001)return false;
    const qx=ty*e1z-tz*e1y,qy=tz*e1x-tx*e1z,qz=tx*e1y-ty*e1x,v=(d[0]*qx+d[1]*qy+d[2]*qz)/det;if(v<-1e-6||u+v>1.000001)return false;return (e2x*qx+e2y*qy+e2z*qz)/det>1e-4;};
  const open=(o,d,self)=>{if(last!==self&&hits(last,o,d))return false;for(let j=0;j<N;j++)if(j!==self&&hits(j,o,d)){last=j;return false;}return true;};
  let t=0,cut=0;
  for(const m of meshes){const keep=[];for(let i=0;i<m.i.length;i+=3,t++){
      if(ctl.due())await ctl.pause();const p=T[t],a=p.slice(0,3),b=p.slice(3,6),c=p.slice(6,9),n=triangleCross(new THREE.Vector3(...a),new THREE.Vector3(...b),new THREE.Vector3(...c)),area=n.length()/2;n.normalize();
      const w=[[1/3,1/3],[.08,.08],[.84,.08],[.08,.84]];if(area>.5)w.push([.45,.45],[.45,.1],[.1,.45]);if(area>4)for(let k=1;k<6;k++)for(let l=1;l<6-k;l++)w.push([k/6,l/6]);
      let seen=false;for(const [u,v] of w){
      if(ctl.due())await ctl.pause();const o=[0,1,2].map(k=>a[k]*(1-u-v)+b[k]*u+c[k]*v+n.getComponent(k)*.004);for(const d of dirs)if(d[0]*n.x+d[1]*n.y+d[2]*n.z>.02&&open(o,d,t)){seen=true;break;}if(seen)break;}
      if(seen)keep.push(m.i[i],m.i[i+1],m.i[i+2]);else cut++;}
    m.i=keep;}
  log.cut=cut;
}

async function reduceHouse(full,solid,ctl) {
  const out=new MeshWriter(),keep=new MeshWriter(),log={missed:[]},skins=[],openings=new Map();
  for(const g of Object.values(solid.source))for(const r of g.userData.partRanges){
      if(ctl.due())await ctl.pause();
    if(!WALLS.has(r.kind))continue;
    for(const t of trianglesInRange(g,r)){keep.tri(g.userData.slot,g,t);}
  }
  for(const g of Object.values(full.source)){
    const s=g.userData.slot;
    for(const r of g.userData.partRanges){
      if(ctl.due())await ctl.pause();
      const list=trianglesInRange(g,r);
      if(r.pieceId){if(!openings.has(r.pieceId))openings.set(r.pieceId,[]);openings.get(r.pieceId).push({s,kind:r.kind,g,list,openingId:r.openingId});continue;}
      if(WALLS.has(r.kind)||r.kind==='batten')continue;
      if(s.slot==='roof'&&s.id==='standing_seam'){ // ribs are thin separate strips
        for(const c of ctl.atomic('roof_components',()=>components(g,list))){if(ctl.due())await ctl.pause();const {b}=componentBox(c),area=c.reduce((a,x)=>a+triangleCross(...x.p).length()/2,0);
          if(area/Math.hypot(b[3]-b[0],b[4]-b[1],b[5]-b[2])>=.12)c.forEach(x=>keep.tri(s,g,x.t));}
        continue;
      }
      if(KEEP.has(r.kind)||s.slot==='roof'||list.length<=12&&!/porch-sides|rail/.test(r.kind)){list.forEach(t=>keep.tri(s,g,t));continue;}
      ctl.atomic('railing',()=>simplifyRailing(out,s,g,list,log,keep));
    }
  }
  await ctl.stage('Joining wall faces…');
  const flat=[];for(const k of keep.slots.values()){if(ctl.due())await ctl.pause();flat.push(await remeshPlanes(k,log,ctl));}
  skins.hidden=[];
  for(const m of flat)if(m.slot.slot!=='roof')for(let i=0;i<m.i.length;i+=3){
    const p=[0,1,2].map(k=>new THREE.Vector3(...m.p.slice(m.i[i+k]*3,m.i[i+k]*3+3))),n=triangleCross(...p).normalize();
    if(Math.abs(n.y)<.1)skins.hidden.push({p,n});
  }
  await ctl.stage('Removing hidden faces…');
  await cullHiddenFaces(flat,log,ctl);
  for(const m of flat)if(m.slot.slot!=='roof')for(let i=0;i<m.i.length;i+=3){const p=[0,1,2].map(k=>new THREE.Vector3(...m.p.slice(m.i[i+k]*3,m.i[i+k]*3+3))),n=triangleCross(...p).normalize();if(Math.abs(n.y)<.1)skins.push({p,n});}
  skins.centre=new THREE.Box3().setFromPoints(skins.flatMap(w=>w.p)).getCenter(new THREE.Vector3());
  await ctl.stage('Adding doors and windows…');
  for(const [id,parts] of openings){if(ctl.due())await ctl.pause();ctl.atomic('opening',()=>emitOpening(out,id,parts,skins,log));}
  for(const m of flat){const k=m,o=out.slot(k.slot),b=o.p.length/3;
    for(const v of m.p)o.p.push(v);for(const v of m.n)o.n.push(v);for(const v of m.u)o.u.push(v);for(const v of m.i)o.i.push(v+b);}
  const meshes=[];
  log.smallWallTriangles=[];
  for(const o of out.slots.values()){
      if(ctl.due())await ctl.pause();
    const mesh={slot:o.slot,position:[],normal:[],uv:[],index:[],ranges:[]},vertices=new Map();
    for(let i=0;i<o.i.length;i+=3){
      if(ctl.due())await ctl.pause();
      const old=o.i.slice(i,i+3),p=old.map(j=>new THREE.Vector3(...o.p.slice(j*3,j*3+3)).multiplyScalar(500).round().divideScalar(500));
      const area=triangleCross(...p).length()/2;
      if(area<1e-10)continue;
      const width=2*area/Math.max(p[0].distanceTo(p[1]),p[1].distanceTo(p[2]),p[2].distanceTo(p[0]));
      if(o.slot.slot==='cladding'&&(area/METRES_PER_FOOT**2<.02||width/METRES_PER_FOOT<.03))log.smallWallTriangles.push({areaFt2:area/METRES_PER_FOOT**2,widthFt:width/METRES_PER_FOOT,points:p.map(v=>v.toArray())});
      const range=o.ranges.find(r=>i>=r.start&&i<r.start+r.count);
      if(range){const last=mesh.ranges.at(-1);if(last?.openingId===range.openingId&&last.start+last.count===mesh.index.length)last.count+=3;else mesh.ranges.push({openingId:range.openingId,start:mesh.index.length,count:3});}
      for(let k=0;k<3;k++){
        const j=old[k],normal=new THREE.Vector3(...o.n.slice(j*3,j*3+3)).normalize().toArray(),uv=o.u.slice(j*2,j*2+2),position=p[k].toArray(),key=JSON.stringify([position,normal,uv]);
        if(!vertices.has(key)){vertices.set(key,mesh.position.length/3);mesh.position.push(...position);mesh.normal.push(...normal);mesh.uv.push(...uv);}
        mesh.index.push(vertices.get(key));
      }
    }
    if(mesh.index.length)meshes.push(mesh);
  }
  return {meshes,log};
}

// The sampled visibility cut is conservative in most views, but a floor rim
// or recessed wall can be missed. Retain the original face when a street-grid
// probe finds no light surface within the contract's three-quarter foot.
async function retainCoverage(full, result,ctl) {
  const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  const owned=[],light=[];
  const bands=async(geometries)=>{
    const rows=new Map();
    for(const geometry of geometries){
      const buckets=new Map(),position=geometry.attributes.position;
      for(let i=0;i<geometry.index.count;i+=3){
        if(ctl.due())await ctl.pause();
        const ids=[0,1,2].map(k=>geometry.index.getX(i+k)),ys=ids.map(j=>position.getY(j));
        for(let band=Math.floor((Math.min(...ys)-1e-7)/.5);band<=Math.floor((Math.max(...ys)+1e-7)/.5);band++){
          if(!buckets.has(band))buckets.set(band,{indices:[],starts:[]});
          buckets.get(band).indices.push(...ids);buckets.get(band).starts.push(i);
        }
      }
      for(const [band,bucket] of buckets){
        if(ctl.due())await ctl.pause();
        const slice=new THREE.BufferGeometry();owned.push(slice);slice.setAttribute('position',position);slice.setIndex(bucket.indices);
        const mesh=new THREE.Mesh(slice,material);mesh.userData={source:geometry,starts:bucket.starts};
        if(!rows.has(band))rows.set(band,[]);rows.get(band).push(mesh);
      }
    }
    return {at:y=>rows.get(Math.floor(y/.5))||[]};
  };
  const original=Object.values(full.source),bounds=new THREE.Box3(),restored=new Map();
  try{
    for(const m of result.meshes){
      if(ctl.due())await ctl.pause();
      const g=new THREE.BufferGeometry();light.push(g);g.setAttribute('position',new THREE.Float32BufferAttribute(m.position,3));g.setIndex(m.index);
    }
    const before=await bands(original),after=await bands(light);
    original.forEach(g=>{g.computeBoundingBox();bounds.union(g.boundingBox);});
    await ctl.pause();
    for(let side=0;side<4;side++){
      const axis=side%2,direction=new THREE.Vector3(axis?0:side<2?1:-1,0,axis?side<2?1:-1:0);
      const min=axis?bounds.min.x:bounds.min.z,max=axis?bounds.max.x:bounds.max.z;
      for(let y=.5*METRES_PER_FOOT;y<bounds.max.y;y+=METRES_PER_FOOT)for(let station=Math.ceil(min/METRES_PER_FOOT)*METRES_PER_FOOT+.137;station<max;station+=METRES_PER_FOOT){
        if(ctl.due())await ctl.pause();
        const origin=axis?new THREE.Vector3(station,y,side<2?bounds.min.z-2:bounds.max.z+2):new THREE.Vector3(side<2?bounds.min.x-2:bounds.max.x+2,y,station);
        const ray=new THREE.Raycaster(origin,direction),hit=ctl.atomic('coverage_ray',()=>ray.intersectObjects(before.at(y),false))[0];if(!hit)continue;
        const geometry=hit.object.userData.source,start=hit.object.userData.starts[hit.faceIndex],range=geometry.userData.partRanges.find(r=>start>=r.start&&start<r.start+r.count);
        if(!range||!WALLS.has(range.kind)&&!['glass','door','garage'].includes(geometry.userData.slot.slot))continue;
        if(ctl.atomic('coverage_ray',()=>ray.intersectObjects(after.at(y),false)).some(h=>Math.abs(h.distance-hit.distance)<=.75*METRES_PER_FOOT))continue;
        if(!restored.has(geometry))restored.set(geometry,new Set());restored.get(geometry).add(start);
      }
    }
    let count=0;
    for(const [geometry,starts] of restored){
      const slot=geometry.userData.slot;
      const slotKey=s=>JSON.stringify([s.slot,s.id,s.accent||null,!!s.naturalFloor]);
      let mesh=result.meshes.find(m=>slotKey(m.slot)===slotKey(slot));
      if(!mesh){mesh={slot,position:[],normal:[],uv:[],index:[],ranges:[]};result.meshes.push(mesh);}
      for(const start of starts){
        if(ctl.due())await ctl.pause();
        const ids=[0,1,2].map(k=>geometry.index.getX(start+k)),authored=ids.map(j=>vertexAt(geometry,j));
        // Offset each edge, rather than scaling radially: radial padding
        // barely widens the ends of a tall, narrow wall-return triangle.
        const faceNormal=triangleCross(...authored).normalize(),tangent=authored[1].clone().sub(authored[0]).normalize(),up=faceNormal.clone().cross(tangent);
        const candidates=authored.flatMap(p=>[-.004,.004].flatMap(x=>[-.004,.004].map(y=>[p.dot(tangent)+x,p.dot(up)+y]))).sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
        const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
        const half=points=>{const out=[];for(const p of points){while(out.length>1&&cross(out.at(-2),out.at(-1),p)<=0)out.pop();out.push(p);}out.pop();return out;};
        const hull=[...half(candidates),...half([...candidates].reverse())],distance=authored[0].dot(faceNormal);
        const polygon=hull.map(([x,y])=>tangent.clone().multiplyScalar(x).addScaledVector(up,y).addScaledVector(faceNormal,distance).multiplyScalar(500).round().divideScalar(500));
        const range=geometry.userData.partRanges.find(r=>start>=r.start&&start<r.start+r.count),originalTriangle=new THREE.Triangle(...authored);
        for(let i=1;i<polygon.length-1;i++){
          const points=[polygon[0],polygon[i],polygon[i+1]];
          if(triangleCross(...points).length()<1e-9)continue;
          if(range.openingId)mesh.ranges.push({openingId:range.openingId,start:mesh.index.length,count:3});
          for(const point of points){
            const weights=originalTriangle.getBarycoord(point,new THREE.Vector3());
            mesh.index.push(mesh.position.length/3);mesh.position.push(...point.toArray());mesh.normal.push(...faceNormal.toArray());
            for(let k=0;k<2;k++)mesh.uv.push(ids.reduce((sum,j,n)=>sum+geometry.attributes.uv.getComponent(j,k)*weights.getComponent(n),0));
          }
          count++;
        }
      }
    }
    result.log.restoredCoverageTriangles=count;
  }finally{owned.forEach(g=>g.dispose());light.forEach(g=>g.dispose());material.dispose();}
}

// Wall tops end 5 to 12 mm under the roof surface, about one depth step at
// 100 m, so they flicker through as dots. Lift the whole roof instead of
// cutting the walls: every roof face moves together, no triangle is added,
// and the walls still end inside its 76 mm shell.
// Fascia and rake boards finish flush with the roof: their top points rise
// with it, or the dark roof edge shows above them as a black line.
const ROOF_LIFT=.04,FLUSH=.006;
async function liftRoof(result,ctl) {
  const up=(m,i)=>{m.position[i]=Math.round((m.position[i]+ROOF_LIFT)*500)/500;},faces=[];
  for(const m of result.meshes)if(m.slot.slot==='roof')for(let i=0;i<m.index.length;i+=3){
    if(ctl.due())await ctl.pause();
    const [a,b,c]=[0,1,2].map(k=>m.position.slice(m.index[i+k]*3,m.index[i+k]*3+3));
    const det=(b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]);if(det<-1e-9)faces.push({a,b,c,det});
  }
  const flush=p=>faces.some(({a,b,c,det})=>{
    const x=p[0]-a[0],z=p[2]-a[2],u=(x*(c[2]-a[2])-z*(c[0]-a[0]))/det,v=((b[0]-a[0])*z-(b[2]-a[2])*x)/det;
    if(Math.abs(a[1]+u*(b[1]-a[1])+v*(c[1]-a[1])-p[1])>FLUSH)return false;
    // On the roof, or within 20 mm of its edge.
    if(u>=0&&v>=0&&u+v<=1)return true;
    return [[a,b],[b,c],[c,a]].some(([e,f])=>{const ex=f[0]-e[0],ez=f[2]-e[2],t=Math.max(0,Math.min(1,((p[0]-e[0])*ex+(p[2]-e[2])*ez)/(ex*ex+ez*ez)));
      return Math.hypot(p[0]-e[0]-t*ex,p[2]-e[2]-t*ez)<=.02;});
  });
  result.log.liftedTrimPoints=0;
  for(const m of result.meshes)if(m.slot.slot==='trim')for(let i=0;i<m.position.length;i+=3){
    if(ctl.due())await ctl.pause();
    if(flush(m.position.slice(i,i+3))){up(m,i+1);result.log.liftedTrimPoints++;}
  }
  for(const m of result.meshes)if(m.slot.slot==='roof')for(let i=1;i<m.position.length;i+=3){if(ctl.due())await ctl.pause();up(m,i);}
}

export async function buildLightHouse(template, kit, options={}) {
  const ctl=controls(options);ctl.check();
  if(template.optional?.length)throw Error(`${template.id}: non-empty optional list is not supported`);
  const plan=structuredClone(template.plan);
  for(const path of template.accent_finishes||[])path.reduce((value,key)=>value[key],plan).accent=true;
  plan.buildings[0].id=template.id;
  plan.neighbourhoodType={id:template.id,template:template.id,...(template.natural_bricks?{naturalBricks:template.natural_bricks}:{})};
  const bare=structuredClone(plan);
  for(const building of bare.buildings)building.openings=[];
  let full,solid;
  const stats={atomic_ms:ctl.atomic_ms};
  try {
    await ctl.stage('Building the house…');
    full=await bakeType(plan,kit,'high',{signal:options.signal,pause:options.pause?ctl.pause:undefined,beforeExtract:ctl.pause});
    stats.full=full.stats;
    await ctl.stage('Building closed walls…');
    solid=await bakeType(bare,kit,'high',{signal:options.signal,pause:options.pause?ctl.pause:undefined,beforeExtract:ctl.pause});
    stats.solid=solid.stats;
    await ctl.stage('Collecting the outside…');
    const result=await reduceHouse(full,solid,ctl);
    await ctl.stage('Lifting the roof…');
    const start=performance.now();await liftRoof(result,ctl);stats.roof_ms=performance.now()-start;
    await ctl.stage('Checking wall coverage…');
    await retainCoverage(full,result,ctl);
    await ctl.stage('Finishing the light house…');
    result.log.fullTriangles=Object.values(full.source).reduce((sum,g)=>sum+g.index.count/3,0);
    return {id:template.id,hash:options.hash??'edited-house',...result,stats};
  } finally {full?.dispose();solid?.dispose();}
}
