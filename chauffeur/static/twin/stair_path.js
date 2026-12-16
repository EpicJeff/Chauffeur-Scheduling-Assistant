// Pure plan-foot path model. Keep arithmetic and refusal order in twin_stairs.py.
const SHAPE = 'Give an L or U stair 3 to 5 points.';
const TURN = 'Each turn of the stair must be 90 degrees.';
const SHORT = 'Make each leg of the stair longer than its landings.';
const RISERS = 'Add more rise or fewer turns.';
const CROSS = 'The stair would cross itself.';
// Explicit operations also match Python at tied riser remainders; hypot may
// differ between runtimes by one ulp and assign the extra riser differently.
const distance = (a,b) => { const dx=b[0]-a[0],dy=b[1]-a[1];return Math.sqrt(dx*dx+dy*dy); };

export function stairPathShapeProblem(path) {
  if (!Array.isArray(path) || path.length < 2 || path.length > 5
    || path.some(p => !Array.isArray(p) || p.length !== 2 || p.some(v => !Number.isFinite(v)))) return SHAPE;
  const directions = [];
  for (let i=0;i<path.length-1;i++) {
    const size=distance(path[i],path[i+1]);
    if (size<=1e-6) return TURN;
    directions.push(path[i].map((v,k)=>(path[i+1][k]-v)/size));
  }
  if (directions.some((d,i)=>i && Math.abs(d[0]*directions[i-1][0]+d[1]*directions[i-1][1])>1e-6)) return TURN;
  return null;
}

export function moveStairPath(stair,a,b) {
  const oldA=stair.from, oldB=stair.to, oldSize=distance(oldA,oldB), size=distance(a,b);
  if (Math.abs(size-oldSize)>1e-6 || oldSize<=1e-6) return null;
  const [x,y]=oldA.map((v,k)=>(oldB[k]-v)/oldSize), [u,v]=a.map((w,k)=>(b[k]-w)/size);
  const c=x*u+y*v, s=x*v-y*u;
  return stair.path.map(p=>[a[0]+c*(p[0]-oldA[0])-s*(p[1]-oldA[1]), a[1]+s*(p[0]-oldA[0])+c*(p[1]-oldA[1])]);
}

export function stairShape(stair) {
  const p=stair.path;
  if (!(p?.length>=3)) return 'straight';
  if (p.length===3) return 'L';
  if (p.length===4) {
    const a=p[1].map((v,k)=>v-p[0][k]),b=p[3].map((v,k)=>v-p[2][k]);
    if (a[0]*b[0]+a[1]*b[1]<0 && Math.abs(a[0]*b[1]-a[1]*b[0])<1e-6*Math.hypot(...a)*Math.hypot(...b)) return 'U';
  }
  return 'custom';
}

export function stairTurn(stair) {
  const p=stair.path;
  return p?.length>=3 && (p[1][0]-p[0][0])*(p[2][1]-p[1][1])-(p[1][1]-p[0][1])*(p[2][0]-p[1][0])<0 ? 'right' : 'left';
}

// Convert flight run, rather than centreline length, so landings add no rise.
// A turn-only edit reflects the existing path, preserving unequal legs/wells.
export function stairShapePath(stair,shape,turn='left',start=0) {
  const path=stair.path?.length>=3?stair.path:[stair.from,stair.to],foot=path[0];
  const length=distance(foot,path[1]);
  if (!(length>0)) return null;
  const d=path[1].map((v,k)=>(v-foot[k])/length);
  if (shape===stairShape(stair) && shape!=='straight') {
    if (turn===stairTurn(stair)) return path.map(p=>[...p]);
    return path.map(p=>{const delta=p.map((v,k)=>v-foot[k]),along=delta[0]*d[0]+delta[1]*d[1];
      return foot.map((v,k)=>v+2*along*d[k]-delta[k]);});
  }
  const run=stairFlights(stair,start,false)?.flights.reduce((n,f)=>n+f.length,0);
  if (!Number.isFinite(run)) return null;
  const at=(p,axis,n)=>p.map((v,k)=>v+axis[k]*n);
  if (shape==='straight') return [[...foot],at(foot,d,run)];
  if (!['L','U'].includes(shape)) return null;
  const side=turn==='right'?-1:1,n=[-d[1]*side,d[0]*side],leg=run/2+stair.width/2;
  const corner=at(foot,d,leg),head=at(corner,n,shape==='L'?leg:stair.width);
  return shape==='L'?[[...foot],corner,head]:[[...foot],corner,head,at(head,d,-leg)];
}

export function dragStairLanding(path,index,delta) {
  if (!(index>0&&index<path.length-1)) return path.map(p=>[...p]);
  const length=distance(path[index-1],path[index]),d=path[index].map((v,k)=>(v-path[index-1][k])/length);
  const along=delta[0]*d[0]+delta[1]*d[1];
  return path.map((p,i)=>p.map((v,k)=>v+(i>=index?d[k]*along:0)));
}

// Clockwise strip; independent of the ceiling/opening policy.
function strip(stair) {
  const a=stair.from,b=stair.to,size=distance(a,b);
  if (!(size>0)) return [];
  const nx=-(b[1]-a[1])/size*stair.width/2, ny=(b[0]-a[0])/size*stair.width/2;
  return [[a[0]+nx,a[1]+ny],[b[0]+nx,b[1]+ny],[b[0]-nx,b[1]-ny],[a[0]-nx,a[1]-ny]];
}

export function stairPolygonOverlap(a,b) {
  if (!a || a.length<3 || !b || b.length<3) return 0;
  let poly=b;
  for (let i=0;i<a.length;i++) {
    const p=a[i],q=a[(i+1)%a.length], dist=r=>(q[1]-p[1])*(r[0]-p[0])-(q[0]-p[0])*(r[1]-p[1]);
    const out=[];
    for (let j=0;j<poly.length;j++) {
      const x=poly[j],y=poly[(j+1)%poly.length],dx=dist(x),dy=dist(y);
      if (dx>=0) out.push(x);
      if ((dx>=0)!==(dy>=0)) out.push(x.map((v,k)=>v+(y[k]-v)*dx/(dx-dy)));
    }
    poly=out;
  }
  return Math.abs(poly.reduce((n,p,i)=>{const q=poly[(i+1)%poly.length];return n+p[0]*q[1]-p[1]*q[0];},0))/2;
}

function resolve(stair,start,checkPitch=true) {
  const path=stair.path;
  if (path!=null) { const problem=stairPathShapeProblem(path); if (problem) return [null,problem]; }
  const rise=stair.rise_to-start;
  if (rise<=0) return [null,'The stair must reach above its starting level.'];
  const n=stair.risers>0?stair.risers:Math.ceil(rise/(7.5/12));
  if (path==null || path.length<3) return [{flights:[{leg:0,from:stair.from,to:stair.to,length:distance(stair.from,stair.to),
    risers:n,base:start,top:stair.rise_to}],landings:[]},null];
  const half=stair.width/2,legs=[];
  for (let i=0;i<path.length-1;i++) {
    const a=path[i],b=path[i+1],size=distance(a,b),dir=a.map((v,k)=>(b[k]-v)/size);
    const first=i===0?0:half,last=i===path.length-2?0:half,length=size-first-last;
    if (length< -1e-6 || ((i===0 || i===path.length-2) && length<=1e-6)) return [null,SHORT];
    legs.push({leg:i,from:a.map((v,k)=>v+dir[k]*first),to:b.map((v,k)=>v-dir[k]*last),length,dir});
  }
  if (legs.some((l,i)=>i && l.length<=1e-6 && legs[i-1].length<=1e-6)) return [null,SHORT];
  // A switchback's cross leg spans its level half landing, including a well.
  // A dogleg with parallel forward directions still has three rising flights.
  const halfLanding=legs.length===3&&legs[0].dir[0]*legs[2].dir[0]+legs[0].dir[1]*legs[2].dir[1]<-1+1e-6;
  const flights=legs.filter(l=>l.length>1e-6&&!(halfLanding&&l.leg===1)).map(({dir,...f})=>f);
  if (n<flights.length) return [null,RISERS];
  const total=flights.reduce((n,f)=>n+f.length,0),targets=flights.map(f=>n*f.length/total);
  const shares=targets.map(t=>Math.max(1,Math.floor(t+1e-9))), sum=()=>shares.reduce((a,b)=>a+b,0);
  while (sum()<n) {
    let index=0;
    for (let i=1;i<shares.length;i++) if (targets[i]-shares[i]>targets[index]-shares[index]) index=i;
    shares[index]++;
  }
  while (sum()>n) {
    let index=-1;
    for (let i=0;i<shares.length;i++) if (shares[i]>1 && (index<0 || targets[i]-shares[i]<=targets[index]-shares[index])) index=i;
    shares[index]--;
  }
  const step=(stair.rise_to-start)/n;
  let used=0;
  flights.forEach((f,i)=>{Object.assign(f,{risers:shares[i],base:start+step*used,top:start+step*(used+shares[i])});used+=shares[i];});
  const raw=[],landings=[];
  for (let i=1;i<path.length-1;i++) {
    const d=legs[i-1].dir,at=path[i];
    const polygon=[[-half,half],[half,half],[half,-half],[-half,-half]].map(([u,v])=>[at[0]+d[0]*u-d[1]*v,at[1]+d[1]*u+d[0]*v]);
    const top=flights.findLast(f=>f.leg<i).top;
    raw.push({polygon,top,legs:[i-1,i]});
  }
  const pieces=[];
  for (const leg of legs) {
    if (leg.length>1e-6) pieces.push(strip({...stair,from:leg.from,to:leg.to}));
    if (leg.leg<raw.length) pieces.push(raw[leg.leg].polygon);
  }
  if (pieces.some((a,i)=>pieces.slice(i+2).some(b=>stairPolygonOverlap(a,b)>1e-6))) return [null,CROSS];
  if (!stairOutline(stair,pieces).length) return [null,'The stair cannot loop back onto itself.'];
  for (let i=0;i<raw.length;i++) {
    if (i+1<raw.length && (legs[i+1].length<=1e-6 || halfLanding)) {
      const dir=legs[i+1].dir,a=path[i+1].map((v,k)=>v-dir[k]*half),b=path[i+2].map((v,k)=>v+dir[k]*half);
      landings.push({polygon:strip({...stair,from:a,to:b}),top:raw[i].top,legs:[i,i+2]});i++;
    } else landings.push(raw[i]);
  }
  for (const f of checkPitch ? flights : []) {
    const rise=f.risers*step;
    if (rise>f.length+1e-9) return [null,'Make the stair longer (maximum pitch is 45 degrees).'];
    if (rise<f.length*Math.tan(20*Math.PI/180)-1e-9) return [null,'Make the stair shorter (minimum pitch is 20 degrees).'];
  }
  return [{flights,landings},null];
}

export function stairFlights(stair,start,checkPitch=true) { return resolve(stair,start,checkPitch)[0]; }
export function stairPathProblem(stair,start) { return resolve(stair,start)[1]; }
export function stairFootprint(stair,start) {
  const result=stairFlights(stair,start);
  if (!result) return [];
  const pieces=result.flights.map(f=>[f.leg*2,strip({...stair,from:f.from,to:f.to})]);
  pieces.push(...result.landings.map(l=>[l.legs[0]*2+1,l.polygon]));
  return pieces.sort((a,b)=>a[0]-b[0]).map(p=>p[1]);
}

// Union disjoint flight/landing rectangles in the first leg's frame. An inset
// is a square erosion of this union, not separate insets of the constituent
// rectangles (which would leave cracks at every landing). Keep in Python order.
export function stairOutline(stair,pieces,inset=0) {
  if (!pieces.length) return [];
  const origin=stair.path[0],next=stair.path[1],size=distance(origin,next);
  const d=next.map((v,i)=>(v-origin[i])/size);
  const rects=pieces.filter(p=>p.length>=3).map(poly=>{
    const local=poly.map(p=>[(p[0]-origin[0])*d[0]+(p[1]-origin[1])*d[1],
      -(p[0]-origin[0])*d[1]+(p[1]-origin[1])*d[0]]);
    return [Math.min(...local.map(p=>p[0])),Math.min(...local.map(p=>p[1])),
      Math.max(...local.map(p=>p[0])),Math.max(...local.map(p=>p[1]))];
  });
  if (!rects.length) return [];
  const unique=values=>values.sort((a,b)=>a-b).filter((v,i,a)=>!i||v-a[i-1]>1e-8);
  const xs=unique(rects.flatMap(r=>[r[0]-inset,r[0]+inset,r[2]-inset,r[2]+inset]));
  const ys=unique(rects.flatMap(r=>[r[1]-inset,r[1]+inset,r[3]-inset,r[3]+inset]));
  const cells=new Set(),key=(x,y)=>`${x},${y}`;
  for(let i=0;i<xs.length-1;i++)for(let j=0;j<ys.length-1;j++){
    const x=(xs[i]+xs[i+1])/2,y=(ys[j]+ys[j+1])/2;
    const covered=inset>0 ? rects.reduce((a,r)=>a+Math.max(0,Math.min(x+inset,r[2])-Math.max(x-inset,r[0]))
      *Math.max(0,Math.min(y+inset,r[3])-Math.max(y-inset,r[1])),0)>=4*inset*inset*(1-1e-8)
      : rects.some(r=>r[0]<x&&x<r[2]&&r[1]<y&&y<r[3]);
    if(covered)cells.add(key(i,j));
  }
  const edges=new Map();
  const edge=(a,b)=>edges.set(key(...a),b);
  for(const cell of cells){const [i,j]=cell.split(',').map(Number);
    if(!cells.has(key(i-1,j)))edge([i,j],[i,j+1]);
    if(!cells.has(key(i,j+1)))edge([i,j+1],[i+1,j+1]);
    if(!cells.has(key(i+1,j)))edge([i+1,j+1],[i+1,j]);
    if(!cells.has(key(i,j-1)))edge([i+1,j],[i,j]);
  }
  if(!edges.size)return [];
  const first=[...edges.keys()].map(k=>k.split(',').map(Number)).sort((a,b)=>a[0]-b[0]||a[1]-b[1])[0];
  const ring=[];let at=first;
  do {ring.push(at);const k=key(...at);at=edges.get(k);edges.delete(k);if(!at)return [];}while(key(...at)!==key(...first));
  if(edges.size)return []; // An inset collapsed/disconnected the single opening.
  const corners=ring.filter((p,i)=>{const a=ring[(i+ring.length-1)%ring.length],b=ring[(i+1)%ring.length];
    return (p[0]-a[0])*(b[1]-p[1])!==(p[1]-a[1])*(b[0]-p[0]);});
  return corners.map(([i,j])=>[origin[0]+d[0]*xs[i]-d[1]*ys[j],origin[1]+d[1]*xs[i]+d[0]*ys[j]]);
}
