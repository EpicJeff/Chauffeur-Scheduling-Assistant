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

function resolve(stair,start) {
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
  const flights=legs.filter(l=>l.length>1e-6).map(({dir,...f})=>f);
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
  for (let i=0;i<raw.length;i++) {
    if (i+1<raw.length && legs[i+1].length<=1e-6) {
      const dir=legs[i+1].dir,a=path[i+1].map((v,k)=>v-dir[k]*half),b=path[i+2].map((v,k)=>v+dir[k]*half);
      landings.push({polygon:strip({...stair,from:a,to:b}),top:raw[i].top,legs:[i,i+2]});i++;
    } else landings.push(raw[i]);
  }
  for (const f of flights) {
    const rise=f.risers*step;
    if (rise>f.length+1e-9) return [null,'Make the stair longer (maximum pitch is 45 degrees).'];
    if (rise<f.length*Math.tan(20*Math.PI/180)-1e-9) return [null,'Make the stair shorter (minimum pitch is 20 degrees).'];
  }
  return [{flights,landings},null];
}

export function stairFlights(stair,start) { return resolve(stair,start)[0]; }
export function stairPathProblem(stair,start) { return resolve(stair,start)[1]; }
export function stairFootprint(stair,start) {
  const result=stairFlights(stair,start);
  if (!result) return [];
  const pieces=result.flights.map(f=>[f.leg*2,strip({...stair,from:f.from,to:f.to})]);
  pieces.push(...result.landings.map(l=>[l.legs[0]*2+1,l.polygon]));
  return pieces.sort((a,b)=>a[0]-b[0]).map(p=>p[1]);
}
