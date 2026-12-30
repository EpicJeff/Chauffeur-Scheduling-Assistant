import * as THREE from 'three';

const TAU=Math.PI*2;
const WET=new Set(['rain','sleet','mix','hail','snow']);
const DRY=Object.freeze({});
const smooth=t=>t*t*(3-2*t);
const smax=(a,b,k)=>0.5*(a+b+Math.sqrt((a-b)*(a-b)+k*k));
const turn=(a,b,u)=>a+Math.atan2(Math.sin(b-a),Math.cos(b-a))*u;
function hash(s){let h=2166136261;for(const c of String(s))h=Math.imul(h^c.charCodeAt(0),16777619);return (h>>>0)/4294967296;}
function segDist2(px,pz,ax,az,bx,bz){
  const dx=bx-ax,dz=bz-az,d2=dx*dx+dz*dz;
  const t=d2>0?Math.max(0,Math.min(1,((px-ax)*dx+(pz-az)*dz)/d2)):0;
  const ex=px-ax-dx*t,ez=pz-az-dz*t;return ex*ex+ez*ez;
}
function rampProgress(elapsed,hold,ramp,dur){
  if(elapsed<=hold)return 0;
  const s=elapsed-hold,L=Math.max(1e-6,dur-hold),r=Math.min(ramp,L),A=Math.max(1e-6,L-0.5*r);
  return s<r?(0.5*s*s/r)/A:Math.min(1,(s-0.5*r)/A);
}

// Crow geometry: 60 triangles, wingspan 3 ft (-1.5..1.5), length 1.5 ft (-0.75..0.75),
// facing -Z, feet at Y=0. One closed connected body (beak+head+neck+torso+tail),
// broad inner wings + bent wrist + swept outer panel with fingered tips, two thin legs.
// birdWing: x = side (-1 left, 0 body/head/legs, +1 right),
//           y = segment (body: 0 torso/tail, 1 head/beak, 2 legs; wing: 1 inner, 2 outer).
export function birdGeometry(){
  const p=[],col=[],wing=[];
  const C={
    beak:[.008,.009,.012],
    head:[.028,.032,.042],
    neck:[.011,.013,.018],
    back:[.021,.024,.033],
    chest:[.015,.017,.024],
    belly:[.010,.012,.016],
    tail:[.016,.018,.025],
    wingIn:[.030,.034,.046],
    wingOut:[.042,.047,.060],
    wingTip:[.050,.055,.068],
    leg:[.009,.010,.013],
  };
  function vtx(pt,c,side,seg){p.push(pt[0],pt[1],pt[2]);col.push(c[0],c[1],c[2]);wing.push(side,seg);}
  function tri(a,b,c,ca,cb,cc,side,sa,sb,sc){vtx(a,ca,side,sa);vtx(b,cb,side,sb);vtx(c,cc,side,sc);}

  // Body rings: [Top, Right, Bottom, Left], facing -Z.
  const beakTip=[0,.445,-0.75];
  const r1=[[0,.50,-.59],[.045,.455,-.59],[0,.415,-.59],[-.045,.455,-.59]];  // beak base
  const r2=[[0,.565,-.46],[.088,.472,-.45],[0,.392,-.45],[-.088,.472,-.45]]; // head crown
  const r3=[[0,.488,-.34],[.068,.425,-.34],[0,.355,-.34],[-.068,.425,-.34]]; // neck pinch
  const r4=[[0,.545,-.06],[.125,.415,-.06],[0,.235,-.11],[-.125,.415,-.06]]; // chest & back
  const r5=[[0,.485,.34],[.066,.44,.34],[0,.385,.34],[-.066,.44,.34]];       // rump
  const tailL=[-.20,.465,.75],tailR=[.20,.465,.75];                          // fanned tail

  const c1=[C.beak,C.beak,C.beak,C.beak];
  const c2=[C.head,C.head,C.chest,C.head];
  const c3=[C.neck,C.neck,C.neck,C.neck];
  const c4=[C.back,C.chest,C.belly,C.chest];
  const c5=[C.back,C.chest,C.belly,C.chest];

  // Beak (4 tris): outward CCW
  for(let k=0;k<4;k++){
    const k2=(k+1)%4;
    tri(beakTip,r1[k],r1[k2],C.beak,c1[k],c1[k2],0,1,1,1);
  }
  // Ring lofts (4 x 8 = 32 tris): outward CCW
  function loft(a,b,ca,cb,sa,sb){
    for(let k=0;k<4;k++){
      const k2=(k+1)%4;
      tri(a[k],b[k],b[k2],ca[k],cb[k],cb[k2],0,sa,sb,sb);
      tri(a[k],b[k2],a[k2],ca[k],cb[k2],ca[k2],0,sa,sb,sa);
    }
  }
  loft(r1,r2,c1,c2,1,1); // face / head (8)
  loft(r2,r3,c2,c3,1,0); // neck line (8)
  loft(r3,r4,c3,c4,0,0); // chest & shoulders (8)
  loft(r4,r5,c4,c5,0,0); // belly & rump (8)

  // Closed fanned tail attached directly to r5 (6 tris): outward CCW
  const [t5,rr5,b5,l5]=r5;
  tri(t5,l5,tailL,C.back,C.tail,C.tail,0,0,0,0);
  tri(t5,tailL,tailR,C.back,C.tail,C.tail,0,0,0,0);
  tri(t5,tailR,rr5,C.back,C.tail,C.tail,0,0,0,0);
  tri(b5,tailL,l5,C.belly,C.tail,C.tail,0,0,0,0);
  tri(b5,tailR,tailL,C.belly,C.tail,C.tail,0,0,0,0);
  tri(b5,rr5,tailR,C.belly,C.tail,C.tail,0,0,0,0);

  // Wings (2 x 7 = 14 tris): consistent +Y upward normal on both left and right.
  for(const s of [-1,1]){
    const wTri=(a,b,c,ca,cb,cc,seg)=>s>0
      ?tri(a,b,c,ca,cb,cc,s,seg,seg,seg)
      :tri(a,c,b,ca,cc,cb,s,seg,seg,seg);
    const sLE=[s*.13,.45,-.22],sTE=[s*.13,.44,.22];
    const wLE=[s*.74,.47,-.30],wTE=[s*.74,.45,.22];
    const oLE=[s*1.20,.48,-.14],oTE=[s*1.20,.46,.20];
    const n1=[s*1.20,.473,-.03],n2=[s*1.20,.467,.08];
    const tip1=[s*1.44,.49,-.12],tip2=[s*1.5,.49,.04],tip3=[s*1.40,.48,.20];
    // Broad inner panel (2)
    wTri(sLE,sTE,wLE,C.wingIn,C.wingIn,C.wingIn,1);
    wTri(sTE,wTE,wLE,C.wingIn,C.wingIn,C.wingIn,1);
    // Swept outer panel from bent wrist (2)
    wTri(wLE,wTE,oLE,C.wingIn,C.wingIn,C.wingOut,2);
    wTri(wTE,oTE,oLE,C.wingIn,C.wingOut,C.wingOut,2);
    // Three splayed primary finger tips (3)
    wTri(oLE,n1,tip1,C.wingOut,C.wingOut,C.wingTip,2);
    wTri(n1,n2,tip2,C.wingOut,C.wingOut,C.wingTip,2);
    wTri(n2,oTE,tip3,C.wingOut,C.wingOut,C.wingTip,2);
  }

  // Two thin crossed legs (2 x 2 = 4 tris): feet at Y=0, visible from side, front & behind.
  for(const s of [-1,1]){
    const lx=s*.042,hip=[lx,.29,.02];
    const fF=[lx,0,-.020],fB=[lx,0,.020];
    if(s>0)tri(fF,fB,hip,C.leg,C.leg,C.leg,0,2,2,2);
    else tri(fB,fF,hip,C.leg,C.leg,C.leg,0,2,2,2);
    tri([lx-.011,0,0],[lx+.011,0,0],hip,C.leg,C.leg,C.leg,0,2,2,2);
  }

  const g=new THREE.BufferGeometry();
  g.setAttribute('position',new THREE.Float32BufferAttribute(p,3));
  g.setAttribute('color',new THREE.Float32BufferAttribute(col,3));
  g.setAttribute('birdWing',new THREE.Float32BufferAttribute(wing,2));
  g.computeVertexNormals();
  return g;
}

// Extract horizontal ridge edges from actual triangles, after their placement.
// A point/flat top is ambiguous and supplies no perch. No frame raycasts.
export function ridgePerches(geometry,matrix,id){const steps=ridgeSteps(geometry,matrix,id);let next;do{next=steps.next();}while(!next.done);return next.value;}
function* ridgeSteps(geometry,matrix,id,range=null){
  const a=geometry.attributes.position,index=geometry.index,result=[],v=new THREE.Vector3(),points=[];
  const first=range?.first??0,vertexCount=range?.count??a.count;
  let highest=-Infinity;
  for(let i=first;i<first+vertexCount;i++){v.fromBufferAttribute(a,i).applyMatrix4(matrix);points.push([v.x,v.y,v.z]);highest=Math.max(highest,v.y);if(i%64===0)yield;}
  const edges=new Map(),start=range?.indexFirst??0,n=range?.indexCount??index?.count??a.count;
  for(let i=start;i<start+n;i+=3){if(i%192===0)yield;for(let k=0;k<3;k++){
    const p=points[(index?index.getX(i+k):i+k)-first],q=points[(index?index.getX(i+(k+1)%3):i+(k+1)%3)-first];
    if(Math.abs(p[1]-highest)>.025||Math.abs(q[1]-highest)>.025||Math.hypot(p[0]-q[0],p[2]-q[2])<6)continue;
    const key=[p,q].map(v=>v.map(n=>n.toFixed(3)).join(':')).sort().join('|');edges.set(key,[p,q]);
  }}
  // A flat roof has several non-collinear highest edges; a ridge has one axis.
  const rows=[...edges.values()];if(!rows.length)return result;
  const [a0,b0]=rows[0],dx=b0[0]-a0[0],dz=b0[2]-a0[2],length=Math.hypot(dx,dz);
  if(rows.some(([a,b])=>Math.abs((b[0]-a[0])*dz-(b[2]-a[2])*dx)>.05*length))return result;
  let longest=rows[0],maxLength=0;
  for(let i=0;i<rows.length;i++){const row=rows[i],d=Math.hypot(row[0][0]-row[1][0],row[0][2]-row[1][2]);if(d>maxLength){maxLength=d;longest=row;}if(i%64===0)yield;}
  const [a1,b1]=longest;
  const count=Math.min(3,Math.floor(Math.hypot(b1[0]-a1[0],b1[2]-a1[2])/6));
  for(let i=0;i<count;i++){const t=(i+.5)/count;result.push({x:a1[0]+(b1[0]-a1[0])*t,y:highest,z:a1[2]+(b1[2]-a1[2])*t,ridge:id});}
  return result;
}

export function* birdPerchSteps(root){
  const perches=[],matrix=new THREE.Matrix4(),point=new THREE.Vector3();
  for(const mesh of root.children){
    for(const row of mesh.userData.birdRidges||[])if(!mesh.isBatchedMesh||mesh.getVisibleAt(row.id)){
      perches.push(...(yield* ridgeSteps(row.geometry??mesh.geometry,row.matrix,row.house,row.geometry?null:row)));
    }
    const ranges=mesh.userData.shellRanges;
    if(ranges&&mesh.geometry){
      mesh.updateMatrix();matrix.copy(mesh.matrix);const a=mesh.geometry.attributes.position,idx=mesh.userData.shellIndices;
      for(const house of new Set(mesh.userData.activeShells||[])){
        const positions=[];
        for(const r of ranges)if(r.house===house)for(let j=r.start;j<r.start+r.count;j++){point.fromBufferAttribute(a,idx[j]);positions.push(point.x,point.y,point.z);if(j%192===0)yield;}
        const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));perches.push(...(yield* ridgeSteps(g,matrix,house)));g.dispose();yield;
      }
    }
    const trees=mesh.userData.woodPlants;
    if(trees)for(let i=0;i<trees.count;i++){
      if(!trees.shrubs?.[i])perches.push({x:trees.offsets[i*3],y:trees.offsets[i*3+1]+trees.heights[i],z:trees.offsets[i*3+2],tree:true,ridge:'tree'+i});
      if(i%64===0)yield;
    }
    yield;
  }
  return perches;
}

// Build a compact O(1) obstacle ceiling grid + spatial hash for exact tree-top queries.
function* buildObstacleIndex(trees,roofs,centre,radiusFt,height){
  const pad=64,cell=20,x0=centre[0]-radiusFt-pad,z0=centre[1]-radiusFt-pad;
  const n=Math.ceil((radiusFt*2+pad*2)/cell)+1;
  const grid=new Float32Array(n*n);grid.fill(-1e9);
  const cellMax=new Float32Array(n*n);cellMax.fill(-1e9);
  const head=new Int32Array(n*n);head.fill(-1);
  const next=new Int32Array(trees.length);
  const tx=new Float32Array(trees.length),ty=new Float32Array(trees.length),tz=new Float32Array(trees.length);
  const clampCell=v=>Math.max(0,Math.min(n-1,v));
  for(let i=0;i<trees.length;i++){
    if(i%64===0)yield;
    const t=trees[i],x=t.x,y=t.y,z=t.z;tx[i]=x;ty[i]=y;tz[i]=z;
    const gx=Math.floor((x-x0)/cell),gz=Math.floor((z-z0)/cell);
    if(gx>=0&&gx<n&&gz>=0&&gz<n){const idx=gz*n+gx;next[i]=head[idx];head[idx]=i;if(y>cellMax[idx])cellMax[idx]=y;}
    const rx0=clampCell(Math.floor((x-15-x0)/cell)),rx1=clampCell(Math.floor((x+15-x0)/cell));
    const rz0=clampCell(Math.floor((z-15-z0)/cell)),rz1=clampCell(Math.floor((z+15-z0)/cell));
    for(let iz=rz0;iz<=rz1;iz++)for(let ix=rx0;ix<=rx1;ix++){const k=iz*n+ix;if(y>grid[k])grid[k]=y;}
  }
  const roofCells=new Map();let maxRoofRadius=22;
  for(let i=0;i<roofs.length;i++){
    if(i%32===0)yield;
    const r=roofs[i],rad=r.r??22,y=r.y;maxRoofRadius=Math.max(maxRoofRadius,rad);
    const key=Math.floor((r.z-z0)/cell)*n+Math.floor((r.x-x0)/cell);
    if(!roofCells.has(key))roofCells.set(key,[]);roofCells.get(key).push(r);
    const rx0=clampCell(Math.floor((r.x-rad-x0)/cell)),rx1=clampCell(Math.floor((r.x+rad-x0)/cell));
    const rz0=clampCell(Math.floor((r.z-rad-z0)/cell)),rz1=clampCell(Math.floor((r.z+rad-z0)/cell));
    for(let iz=rz0;iz<=rz1;iz++)for(let ix=rx0;ix<=rx1;ix++){const k=iz*n+ix;if(y>grid[k])grid[k]=y;}
  }
  function maxTreeOnSegment(ax,az,bx,bz,r,top=-Infinity){
    const r2=r*r,mx=(ax+bx)*.5,mz=(az+bz)*.5;
    const cx=Math.floor((mx-x0)/cell),cz=Math.floor((mz-z0)/cell);
    for(let iz=Math.max(0,cz-1);iz<=Math.min(n-1,cz+1);iz++){
      for(let ix=Math.max(0,cx-1);ix<=Math.min(n-1,cx+1);ix++){
        const k=iz*n+ix;if(cellMax[k]<=top)continue;
        for(let i=head[k];i!==-1;i=next[i]){
          if(ty[i]>top&&segDist2(tx[i],tz[i],ax,az,bx,bz)<=r2)top=ty[i];
        }
      }
    }
    return top;
  }
  function maxObstacleNear(x,z,treeR,roofR,skipA,skipB){
    let top=height(x,-z);
    const tr2=treeR*treeR,cx=Math.floor((x-x0)/cell),cz=Math.floor((z-z0)/cell);
    for(let iz=Math.max(0,cz-1);iz<=Math.min(n-1,cz+1);iz++){
      for(let ix=Math.max(0,cx-1);ix<=Math.min(n-1,cx+1);ix++){
        const k=iz*n+ix;if(cellMax[k]<=top)continue;
        for(let i=head[k];i!==-1;i=next[i]){
          const dx=tx[i]-x,dz=tz[i]-z;
          if(ty[i]>top&&dx*dx+dz*dz<=tr2){
            if(skipA&&Math.hypot(tx[i]-skipA.x,tz[i]-skipA.z)<4)continue;
            if(skipB&&Math.hypot(tx[i]-skipB.x,tz[i]-skipB.z)<4)continue;
            top=ty[i];
          }
        }
      }
    }
    const range=Math.ceil(Math.max(roofR,maxRoofRadius)/cell);
    for(let iz=cz-range;iz<=cz+range;iz++)for(let ix=cx-range;ix<=cx+range;ix++){
      for(const r of roofCells.get(iz*n+ix)||[]){
        const rad=r.r??roofR;if(r.y<=top||Math.hypot(r.x-x,r.z-z)>rad)continue;
        if(skipA&&!skipA.tree&&(r.ridge===skipA.ridge||Math.hypot(r.x-skipA.x,r.z-skipA.z)<4))continue;
        if(skipB&&!skipB.tree&&(r.ridge===skipB.ridge||Math.hypot(r.x-skipB.x,r.z-skipB.z)<4))continue;
        top=r.y;
      }
    }
    return top;
  }
  function ceilingAt(x,z){
    let top=height(x,-z);
    const gx=Math.floor((x-x0)/cell),gz=Math.floor((z-z0)/cell);
    if(gx>=0&&gx<n&&gz>=0&&gz<n){const v=grid[gz*n+gx];if(v>top)top=v;}
    return top;
  }
  function rayCeiling(rx,rz,ux,uz,dist){
    let top=-Infinity;const steps=40;
    for(let k=0;k<=steps;k++){const d=dist*k/steps,v=ceilingAt(rx+ux*d,rz+uz*d);if(v>top)top=v;}
    return top;
  }
  return {maxTreeOnSegment,maxObstacleNear,ceilingAt,rayCeiling};
}

function* sortedPerches(perches,compare){
  let rows=perches.slice(),work=new Array(rows.length);
  for(let width=1;width<rows.length;width*=2){
    let count=0;
    for(let start=0;start<rows.length;start+=2*width){
      const mid=Math.min(start+width,rows.length),end=Math.min(start+2*width,rows.length);let a=start,b=mid;
      for(let k=start;k<end;k++){
        work[k]=a<mid&&(b>=end||compare(rows[a],rows[b])<=0)?rows[a++]:rows[b++];
        if(++count%64===0)yield;
      }
    }
    const swap=rows;rows=work;work=swap;
  }
  return rows;
}

export function birdPlan(options={}){const steps=birdPlanSteps(options);let next;do{next=steps.next();}while(!next.done);return next.value;}
export function* birdPlanSteps({seed=0,tier='high',lotRect=[-50,-50,50,50],height=()=>0,woods=[],perches=[],treeTops=null,roofs=[],radiusFt=450,centre=[0,0]}={}){
  const count=tier==='high'||tier==='max'?14:tier==='medium'?10:6;
  const roll=k=>hash(seed+':'+k),cx=centre[0],cz=centre[1];
  const safe=(x,z,r)=>Math.hypot(x-cx,z-cz)+r+2<=radiusFt &&
    (x+r<lotRect[0]-2||x-r>lotRect[2]+2||z+r<lotRect[1]-2||z-r>lotRect[3]+2);
  const distance=(x,z)=>Math.hypot(Math.max(lotRect[0]-x,0,x-lotRect[2]),Math.max(lotRect[1]-z,0,z-lotRect[3]));
  const centreSafe=(x,z)=>safe(x,z,110)&&distance(x,z)>=150&&distance(x,z)<=300;
  const inside=(x,z,rings)=>{
    if(!rings)return true;
    const ringHas=ring=>{let yes=false;for(let i=0,j=ring.length-1;i<ring.length;j=i++){const a=ring[i],b=ring[j];if((a[1]>z)!==(b[1]>z)&&x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0])yes=!yes;}return yes;};
    return ringHas(rings[0])&&!rings.slice(1).some(ringHas);
  };

  // Full list of woods/yard tree tops and all roof tops for clearance.
  const allTrees=treeTops?treeTops:perches.filter(p=>p.tree);
  const allRoofs=roofs.length?[...perches.filter(p=>!p.tree),...roofs]:perches.filter(p=>!p.tree);
  const obs=yield* buildObstacleIndex(allTrees,allRoofs,centre,radiusFt,height);

  let orbit=null;
  for(const w of [...woods].sort((a,b)=>(b.area||0)-(a.area||0))){
    if(centreSafe(w.x,w.z)&&inside(w.x,w.z,w.rings)){orbit=[w.x,w.z];break;}
    if(w.rings)for(let j=0;j<128;j++){const angle=TAU*(roll('wood')+j/128),d=150+180*roll('woodDistance'+j),x=cx+Math.cos(angle)*d,z=cz+Math.sin(angle)*d;if(centreSafe(x,z)&&inside(x,z,w.rings)){orbit=[x,z];break;}}
    if(orbit)break;
  }
  for(let j=0;!orbit&&j<128;j++){const angle=TAU*(roll('centre')+j/128),d=150+180*roll('distance'+j),x=cx+Math.cos(angle)*d,z=cz+Math.sin(angle)*d;if(centreSafe(x,z))orbit=[x,z];}
  const selected=[],ridges=new Map(),midX=(lotRect[0]+lotRect[2])/2,midZ=(lotRect[1]+lotRect[3])/2;
  for(const p of yield* sortedPerches(perches,(a,b)=>(!!a.tree)-(!!b.tree)||Math.hypot(a.x-midX,a.z-midZ)-Math.hypot(b.x-midX,b.z-midZ))){
    yield;
    if(!safe(p.x,p.z,27)||selected.some(q=>Math.hypot(p.x-q.x,p.z-q.z)<6)||(ridges.get(p.ridge)||0)>=3)continue;
    let clear=true;for(let j=0;j<32;j++){const angle=j/32*TAU;if(height(p.x+12*(1-Math.cos(angle)),-p.z-12*Math.sin(angle))>p.y){clear=false;break;}}if(!clear)continue;
    selected.push(p);ridges.set(p.ridge,(ridges.get(p.ridge)||0)+1);
    if(selected.length>=Math.floor(count/3)*2)break;
  }
  const circling=orbit?count-Math.min(Math.floor(count/3),selected.length):0,actual=Math.min(count,circling+selected.length),birds=[];
  for(let i=0;i<actual;i++){
    const b={phase:roll(i+'phase')*TAU,rx:60+50*roll(i+'rx'),rz:60+50*roll(i+'rz'),speed:.035+.025*roll(i+'speed'),
      alt:49+24*roll(i+'alt'),treeFloor:-Infinity,wait:40+80*roll(i+'wait'),perch:i>=circling?selected[i-circling]:null};
    if(!b.perch&&orbit){
      // Compute tallest tree top within 15 ft beside this bird's ellipse once.
      const N=96;let topMax=-Infinity;
      let px=orbit[0]+b.rx,pz=orbit[1];
      for(let j=1;j<=N;j++){
        if(j%16===0)yield;
        const a=j/N*TAU,nx=orbit[0]+b.rx*Math.cos(a),nz=orbit[1]+b.rz*Math.sin(a);
        topMax=obs.maxTreeOnSegment(px,pz,nx,nz,15,topMax);
        px=nx;pz=nz;
      }
      if(topMax>-Infinity)b.treeFloor=topMax+16+22*roll(i+'clear');
    }
    birds.push(b);
  }
  const perched=actual-circling;
  const evalLoop=(p,q,ang,u)=>{
    const s=smooth(u),a=u*TAU,lx=12*(1-Math.cos(a)),lz=12*Math.sin(a),ca=Math.cos(ang),sa=Math.sin(ang);
    return [p.x+(q.x-p.x)*s+lx*ca-lz*sa,p.z+(q.z-p.z)*s+lx*sa+lz*ca];
  };
  for(let i=0;i<perched;i++){
    const b=birds[circling+i],p=b.perch,q=selected[perched+i];
    let target=p,bestAng=0,bestObs=-Infinity;
    // Check if perch-to-perch flight to q is safe (outside lot, inside stage).
    let canPair=false,pairAng=0,pairObs=-Infinity;
    if(q&&Math.hypot(q.x-p.x,q.z-p.z)<=100){
      // Align loop tangent at midpoint (a=PI) with q-p so velocity never cancels.
      pairAng=Math.atan2(q.x-p.x,-(q.z-p.z));
      canPair=true;
      for(const [aP,bP,ang] of [[p,q,pairAng],[q,p,pairAng+Math.PI]]){
        for(let j=0;j<=64;j++){
          if(j%16===0)yield;
          const u=j/64,[x,z]=evalLoop(aP,bP,ang,u);
          if(!safe(x,z,2)){canPair=false;break;}
          const o=obs.maxObstacleNear(x,z,12,20,p,q);if(o>pairObs)pairObs=o;
        }
        if(!canPair)break;
      }
    }
    if(canPair){target=q;bestAng=pairAng;bestObs=pairObs;}
    else{
      bestObs=Infinity;
      for(let k=0;k<8;k++){
        const ang=k/8*TAU;let ok=true,oMax=-Infinity;
        for(let j=0;j<=48;j++){
          if(j%16===0)yield;
          const [x,z]=evalLoop(p,p,ang,j/48);
          if(!safe(x,z,2)){ok=false;break;}
          const o=obs.maxObstacleNear(x,z,12,20,p,null);if(o>oMax)oMax=o;
        }
        if(ok&&oMax<bestObs){bestObs=oMax;bestAng=ang;}
      }
      if(!Number.isFinite(bestObs))bestObs=Math.max(p.y,height(p.x,-p.z));
    }
    b.perch2=target;b.loopAng=bestAng;
    const minY=Math.min(p.y,target.y),maxY=Math.max(p.y,target.y);
    const cruiseY=Math.max(maxY+18,bestObs+8);
    // Check whether the gentle sin^2 arc already clears every obstacle along both legs.
    let riseFirst=false;
    const legs=target===p?[[p,p,bestAng]]:[[p,target,bestAng],[target,p,bestAng+Math.PI]];
    for(const [aP,bP,ang] of legs){
      for(let j=1;j<64;j++){
        if(j%16===0)yield;
        const u=j/64,[x,z]=evalLoop(aP,bP,ang,u);
        const y=aP.y+(bP.y-aP.y)*smooth(u)+(cruiseY-minY)*Math.sin(Math.PI*u)**2;
        if(obs.maxObstacleNear(x,z,12,20,p,target)+4>y){riseFirst=true;break;}
      }
      if(riseFirst)break;
    }
    b.cruiseY=cruiseY;b.riseFirst=riseFirst;
    const horizDist=Math.hypot(target.x-p.x,target.z-p.z)+12*TAU;
    const climbDist=Math.max(0,cruiseY-minY);
    b.flight=riseFirst
      ?Math.max(14,horizDist/10,climbDist*1.5/(0.22*26))
      :Math.max(12,12+Math.hypot(target.x-p.x,target.y-p.y,target.z-p.z)/12,climbDist*Math.PI/28);
    // Takeoff / landing tangent heading for smooth perched alignment.
    b.takeoffYaw=Math.atan2(Math.sin(bestAng),-Math.cos(bestAng));
  }
  return {count:actual,circling,birds,orbit,height,lotRect,radiusFt,centre,ceilingAt:obs.ceilingAt,rayCeiling:obs.rayCeiling};
}

// out: x,y,z,heading,bank,beat,fold,strength. All frame storage belongs to the caller.
export function birdPose(plan,i,t,out){
  const b=plan.birds[i];
  if(b.perch){
    const cycle=b.wait+b.flight,reverse=Math.floor(t/cycle)%2===1,p=reverse?b.perch2:b.perch,q=reverse?b.perch:b.perch2,u=(t%cycle)-b.wait;
    const same=b.perch2===b.perch;
    const ang=same||!reverse?b.loopAng:b.loopAng+Math.PI;
    const prevAng=same||reverse?b.loopAng:b.loopAng+Math.PI;
    const ca=Math.cos(ang),sa=Math.sin(ang);
    const edgeYaw=Math.atan2(sa,-ca); // velocity at v=0 & v=1 is 12*TAU*(-sa, +ca)
    const landYaw=Math.atan2(Math.sin(prevAng),-Math.cos(prevAng));
    if(u<=0){
      out[0]=p.x;out[1]=p.y;out[2]=p.z;out[4]=out[5]=0;out[6]=1;out[7]=0;
      const resting=u+b.wait;
      out[3]=resting<1.5?turn(landYaw,b.phase,smooth(resting/1.5)):resting>b.wait-1.5?turn(b.phase,edgeYaw,smooth((resting-b.wait+1.5)/1.5)):b.phase;
      return out;
    }
    const v=u/b.flight;
    let h=v,dh=1,ddh=0,y,fold;
    if(b.riseFirst){
      const v0=0.18,v1=0.82,span=v1-v0;
      if(v<=v0){h=0;dh=0;ddh=0;}
      else if(v>=v1){h=1;dh=0;ddh=0;}
      else{const w=(v-v0)/span;h=smooth(w);dh=6*w*(1-w)/span;ddh=6*(1-2*w)/(span*span);}
      const vc=0.22;
      if(v<vc)y=p.y+(b.cruiseY-p.y)*smooth(v/vc);
      else if(v>1-vc)y=q.y+(b.cruiseY-q.y)*smooth((1-v)/vc);
      else y=b.cruiseY;
      fold=v<0.10?1-smooth(v/0.10):v>0.90?smooth((v-0.90)/0.10):0;
    }else{
      const lift=Math.sin(Math.PI*v)**2;
      y=p.y+(q.y-p.y)*smooth(v)+(b.cruiseY-Math.min(p.y,q.y))*lift;
      fold=1-lift;
    }
    const a=h*TAU,s=smooth(h),ds=6*h*(1-h),dds=6*(1-2*h);
    const lx=12*(1-Math.cos(a)),lz=12*Math.sin(a);
    out[0]=p.x+(q.x-p.x)*s+lx*ca-lz*sa;
    out[2]=p.z+(q.z-p.z)*s+lx*sa+lz*ca;
    out[1]=y;
    const dx=q.x-p.x,dz=q.z-p.z;
    const dlx=12*TAU*Math.sin(a),dlz=12*TAU*Math.cos(a);
    const ddlx=12*TAU*TAU*Math.cos(a),ddlz=-12*TAU*TAU*Math.sin(a);
    // Horizontal derivative w.r.t. h
    const vxH=dx*ds+dlx*ca-dlz*sa,vzH=dz*ds+dlx*sa+dlz*ca;
    const axH=dx*dds+ddlx*ca-ddlz*sa,azH=dz*dds+ddlx*sa+ddlz*ca;
    const sp2=vxH*vxH+vzH*vzH;
    out[3]=dh>1e-5&&sp2>1e-6?Math.atan2(-vxH,-vzH):edgeYaw;
    // Signed yaw rate omega = (vz*ax - vx*az) / (vx^2 + vz^2) * (dh / flight);
    // bank > 0 leans LEFT (into omega > 0), bank < 0 leans RIGHT (into omega < 0).
    const omega=dh>1e-5&&sp2>1e-6?((vzH*axH-vxH*azH)/sp2)*(dh/b.flight):0;
    const bankEnv=Math.sin(Math.PI*h)**2;
    out[4]=Math.max(-0.35,Math.min(0.35,omega*0.45))*bankEnv;
    out[5]=t*18+b.phase;
    out[6]=fold;
    out[7]=1;
    return out;
  }
  const a=b.phase+t*b.speed,ca=Math.cos(a),sa=Math.sin(a);
  const x=plan.orbit[0]+b.rx*ca,z=plan.orbit[1]+b.rz*sa;
  const gGround=plan.height(x,-z);
  const baseY=b.treeFloor>-Infinity?smax(gGround+49,b.treeFloor,3):gGround+b.alt;
  out[0]=x;out[1]=baseY+4*Math.sin(a*2+b.phase);out[2]=z;
  // Circling ellipse: vx = -rx*speed*sin(a), vz = +rz*speed*cos(a) -> turns RIGHT (omega < 0),
  // so bank < 0 leans RIGHT into the turn.
  const vx=-b.rx*b.speed*sa,vz=b.rz*b.speed*ca;
  const ax=-b.rx*b.speed*b.speed*ca,az=-b.rz*b.speed*b.speed*sa;
  const omega=(vz*ax-vx*az)/Math.max(1e-6,vx*vx+vz*vz);
  out[3]=Math.atan2(-vx,-vz);
  out[4]=Math.max(-0.30,Math.min(-0.08,omega*3.2));
  out[5]=t*18+b.phase;out[6]=0;
  out[7]=smooth(Math.max(0,Math.min(1,(Math.sin(t*.4+b.phase)-.85)/.08)));
  return out;
}

export function mountBirds(root,options={}){
  if(options.editor)return null;
  const plan=options.plan??birdPlan(options),g=birdGeometry(),m=new THREE.MeshStandardMaterial({vertexColors:true,roughness:.9,side:THREE.DoubleSide});
  m.name='neighbourhood-birds';m.userData.weatherImmune=true;
  m.onBeforeCompile=shader=>{
    shader.vertexShader='attribute vec2 birdWing; attribute vec3 birdMotion;\n'+shader.vertexShader;
    const shared=`float bFold=clamp(birdMotion.z,0.0,1.0);
      float bStr=birdMotion.y;
      float bBeat=birdMotion.x;
      float bPitch=0.61*bFold;
      float bCosP=cos(bPitch);
      float bSinP=sin(bPitch);`;
    const wingAngles=`float bInner=mix(0.14,-0.06,bStr)+0.52*sin(bBeat)*bStr;
      float bOuter=mix(0.08,-0.04,bStr)+0.68*sin(bBeat-0.72)*bStr;`;
    shader.vertexShader=shader.vertexShader.replace('#include <beginnormal_vertex>',`#include <beginnormal_vertex>
      {
        ${shared}
        if(birdWing.x!=0.0){
          ${wingAngles}
          float bAng=birdWing.y>1.5?bOuter:bInner;
          float bCn=cos(bAng);
          float bSn=sin(bAng)*birdWing.x;
          vec3 bFlyN=objectNormal;
          bFlyN.xy=mat2(bCn,bSn,-bSn,bCn)*bFlyN.xy;
          vec3 bFoldN;
          bFoldN=normalize(vec3(birdWing.x*0.92,0.35,0.10));
          objectNormal=normalize(mix(bFlyN,bFoldN,bFold));
          objectNormal.yz=vec2(objectNormal.y*bCosP-objectNormal.z*bSinP,objectNormal.y*bSinP+objectNormal.z*bCosP);
        }else if(birdWing.y<0.5){
          objectNormal.yz=vec2(objectNormal.y*bCosP-objectNormal.z*bSinP,objectNormal.y*bSinP+objectNormal.z*bCosP);
        }
      }`)
      .replace('#include <begin_vertex>',`#include <begin_vertex>
      {
        ${shared}
        if(birdWing.x!=0.0){
          ${wingAngles}
          float bSpan;bSpan=max(0.0,abs(position.x)-0.13);
          float bArm;bArm=min(bSpan,0.61);
          float bHand;bHand=max(0.0,bSpan-0.61);
          vec3 bFlyPos;
          bFlyPos=vec3(
            birdWing.x*(0.13+bArm*cos(bInner)+bHand*cos(bOuter)),
            position.y+bArm*sin(bInner)+bHand*sin(bOuter),
            position.z+0.05*bHand*(1.0-bStr)
          );
          float bU;bU=clamp((abs(position.x)-0.13)/1.37,0.0,1.0);
          float bV;bV=clamp((position.z+0.30)/0.52,0.0,1.0);
          float bBulge=sin(bU*3.14159);
          float bHalfH=0.095*sin(bU*2.5+0.55)*(1.0-0.68*bU)+0.015;
          float bFoldX=mix(0.068,0.032,bU)+0.080*bBulge*(1.0-0.35*bU)-0.022*bV*(1.0-0.5*bU);
          vec3 bFoldPos;
          bFoldPos=vec3(
            birdWing.x*bFoldX,
            mix(0.425,0.462,bU)+(bV-0.5)*2.0*bHalfH,
            -0.23+0.80*bU*(0.42+0.58*bU)+(bV-0.5)*0.04*(1.0-bU)
          );
          transformed=mix(bFlyPos,bFoldPos,bFold);
          float bDy=transformed.y-0.28;
          float bDz=transformed.z;
          transformed.y=0.28+bDy*bCosP-bDz*bSinP;
          transformed.z=bDy*bSinP+bDz*bCosP;
        }else if(birdWing.y>1.5){
          transformed=mix(vec3(position.x*0.3,0.34,0.14),position,bFold*bFold);
        }else if(birdWing.y>0.5){
          float bNewNy=0.28+0.15*bCosP+0.34*bSinP;
          float bNewNz=0.15*bSinP-0.34*bCosP;
          transformed.y+=bNewNy-0.43;
          transformed.z+=bNewNz+0.34;
        }else{
          float bTailT;bTailT=clamp((transformed.z-0.34)/0.41,0.0,1.0);
          transformed.x*=mix(1.0,0.48,bFold*bTailT);
          float bDy=transformed.y-0.28;
          float bDz=transformed.z;
          transformed.y=0.28+bDy*bCosP-bDz*bSinP;
          transformed.z=bDy*bSinP+bDz*bCosP;
        }
      }`);
  };
  m.customProgramCacheKey=()=>'neighbourhood-birds-3';
  const mesh=new THREE.InstancedMesh(g,m,plan.count),motion=new THREE.InstancedBufferAttribute(new Float32Array(plan.count*3),3).setUsage(THREE.DynamicDrawUsage);
  g.setAttribute('birdMotion',motion);mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);mesh.name=m.name;mesh.visible=false;mesh.count=0;mesh.castShadow=mesh.receiveShadow=false;mesh.raycast=()=>{};
  Object.assign(mesh.userData,{neighbourhood:true,distantGround:true,noBake:true,reflectionExclude:true,birds:true});options.tag?.(mesh);
  mesh.boundingSphere=new THREE.Sphere(new THREE.Vector3(plan.centre[0],80,plan.centre[1]),plan.radiusFt+160);root.add(mesh);
  const pose=new Float64Array(8),exit=new Float64Array(plan.count*8),exitMeta=new Float64Array(plan.count*4),retMeta=new Float64Array(plan.count*5);
  retMeta.fill(-Infinity);
  // State: 0 absent, 1 on the planned path, 2 departing, 3 returning.
  // All transition storage is allocated once; packed mesh slots retain bird identity.
  const drawn=new Float64Array(plan.count*8),present=new Uint8Array(plan.count),eligible=new Uint8Array(plan.count),state=new Uint8Array(plan.count),exitDuration=new Float64Array(plan.count),exitAt=new Float64Array(plan.count).fill(-Infinity),arriveAt=new Float64Array(plan.count),ids=new Uint8Array(plan.count);
  mesh.userData.birdIds=ids;
  const matrix=new THREE.Matrix4(),position=new THREE.Vector3(),rotation=new THREE.Quaternion(),euler=new THREE.Euler(0,0,0,'YXZ'),scale=new THREE.Vector3(1,1,1);
  const media=globalThis.window?.matchMedia?.('(prefers-reduced-motion: reduce)');
  let last=null,bad=false,dryAt=-Infinity,returnAt=-Infinity,disposed=false,wasWet=false,birth=0,wasEnabled=true;
  const lotMidX=(plan.lotRect[0]+plan.lotRect[2])/2,lotMidZ=(plan.lotRect[1]+plan.lotRect[3])/2;
  const RET_DUR=9.5;
  return {mesh,plan,reset(){last=null;},update(t,weather=DRY,sunAltDeg=90,enabled=true,winter=false){
    if(disposed||!plan.count)return;
    const reduced=options.reducedMotion??media?.matches??false;
    const wet=weather.rate>0&&WET.has(weather.precip)||weather.thunder>0||weather.clouds?.lightning===true;
    const next=wet||sunAltDeg<3,jump=last===null||Math.abs(t-last)>120;last=t;
    if(jump||!wasEnabled&&enabled){birth=t;bad=next;dryAt=wet?Infinity:-Infinity;returnAt=-Infinity;wasWet=wet;retMeta.fill(-Infinity);
      for(let i=0;i<plan.count;i++){present[i]=0;state[i]=!next&&!(winter&&i%2===0)?1:0;eligible[i]=state[i]===1?1:0;arriveAt[i]=t;exitAt[i]=-Infinity;}
    }
    wasEnabled=enabled;
    if(wet)dryAt=Infinity;else if(wasWet)dryAt=t;wasWet=wet;
    if(next&&!bad){bad=true;}
    else if(!next&&bad){bad=false;returnAt=Math.max(t,dryAt+60);}
    if(reduced&&next){state.fill(0);eligible.fill(0);}
    if(!enabled||reduced&&next){mesh.visible=false;mesh.count=0;present.fill(0);return;}
    const count=plan.count;
    let n=0;
    for(let i=0;i<count;i++){
      if(reduced&&!plan.birds[i].perch){state[i]=0;present[i]=0;continue;}
      const wanted=!next&&!(winter&&i%2===0)&&(!reduced||plan.birds[i].perch);
      if(wanted&&!eligible[i]&&state[i]===0)arriveAt[i]=t;
      eligible[i]=wanted?1:0;
      if(reduced&&!wanted){state[i]=0;present[i]=0;continue;}
      if(!wanted&&present[i]&&state[i]!==2){
        const at=i*8;for(let k=0;k<8;k++)exit[at+k]=drawn[at+k];
        const x=exit[at],y=exit[at+1],z=exit[at+2];
        const dx=x-lotMidX,dz=z-lotMidZ,d=Math.max(.001,Math.hypot(dx,dz)),ux=dx/d,uz=dz/d;
        const px=x-plan.centre[0],pz=z-plan.centre[1],dot=px*ux+pz*uz;
        const target=-dot+Math.sqrt(Math.max(0,dot*dot+(plan.radiusFt+3)**2-px*px-pz*pz));
        const em=i*4;exitMeta[em]=ux;exitMeta[em+1]=uz;exitMeta[em+2]=target;exitMeta[em+3]=Math.max(y+25,plan.rayCeiling(x,z,ux,uz,target)+10);
        const rise=exitMeta[em+3]-y;
        // Allow the climb and its horizontal hold to finish before crossing the edge.
        const climb=rise>30?Math.min(3.5,Math.max(1.8,rise/26)):0;
        exitDuration[i]=Math.min(14,Math.max(2.5,target/30,climb+target/36+0.5));
        exitAt[i]=t;state[i]=2;
      }
      if(state[i]===2&&t-exitAt[i]>=exitDuration[i]){state[i]=0;present[i]=0;arriveAt[i]=t;continue;}
      if(state[i]===0){
        if(!wanted)continue;
        const start=Math.max(arriveAt[i],Number.isFinite(returnAt)?returnAt:-Infinity,Number.isFinite(exitAt[i])&&exitAt[i]>0?exitAt[i]+exitDuration[i]:-Infinity);
        // Wait for every departure, including a shower that cleared mid-exit.
        let flockEnd=-Infinity;for(let j=0;j<count;j++)if(state[j]===2)flockEnd=Math.max(flockEnd,exitAt[j]+exitDuration[j]);
        const due=Math.max(start,flockEnd)+i*20/Math.max(1,count-1);
        if(t<due)continue;
        state[i]=3;arriveAt[i]=t;retMeta[i*5]=-Infinity;
      }
      if(state[i]===3&&t-arriveAt[i]>=RET_DUR)state[i]=1;
      if(state[i]===1||state[i]===3&&reduced)birdPose(plan,i,reduced?0:t-birth,pose);
      const returning=state[i]===3;
      if(returning&&!reduced){
        const age=t-arriveAt[i];
        if(age<RET_DUR){
          birdPose(plan,i,t-birth+RET_DUR-age,pose);
          const rm=i*5;
          if(retMeta[rm]!==arriveAt[i]){
            const dx=pose[0]-lotMidX,dz=pose[2]-lotMidZ,d=Math.max(.001,Math.hypot(dx,dz)),ux=dx/d,uz=dz/d;
            const px=pose[0]-plan.centre[0],pz=pose[2]-plan.centre[1],dot=px*ux+pz*uz;
            const edge=-dot+Math.sqrt(Math.max(0,dot*dot+plan.radiusFt**2-px*px-pz*pz));
            const travel=Math.min(220,edge);
            const obsMax=plan.rayCeiling(pose[0],pose[2],ux,uz,travel);
            retMeta[rm]=arriveAt[i];retMeta[rm+1]=ux;retMeta[rm+2]=uz;retMeta[rm+3]=travel;retMeta[rm+4]=Math.max(pose[1]+20,obsMax+10);
          }
          const ux=retMeta[rm+1],uz=retMeta[rm+2],travel=retMeta[rm+3],cruiseY=retMeta[rm+4];
          const drop=Math.max(0,cruiseY-pose[1]);
          if(drop>25){
            const tDesc=Math.min(3.4,Math.max(1.8,drop/26)),tArr=RET_DUR-tDesc*0.85;
            const remFrac=age<tArr?rampProgress(tArr-age,0,1.0,tArr):0;
            pose[0]+=ux*travel*remFrac;pose[2]+=uz*travel*remFrac;
            pose[1]=age<=RET_DUR-tDesc?cruiseY:pose[1]+drop*(1-smooth((age-(RET_DUR-tDesc))/tDesc));
          }else{
            const v=age/RET_DUR,rem=1-smooth(v);
            pose[0]+=ux*travel*rem;pose[2]+=uz*travel*rem;pose[1]+=drop*rem;
          }
          pose[3]=turn(Math.atan2(ux,uz),pose[3],smooth(Math.max(0,(age-(RET_DUR-2.4))/2.4)));
          pose[4]*=smooth(Math.max(0,(age-(RET_DUR-1.5))/1.5));
          pose[5]=(t-birth)*18+plan.birds[i].phase;
          pose[6]*=smooth(Math.max(0,(age-(RET_DUR-1.2))/1.2));
          pose[7]=pose[7]+(1-pose[7])*(1-smooth(Math.max(0,(age-(RET_DUR-0.8))/0.8)));
        }
      }
      if(state[i]===2){
        const dur=exitDuration[i];
        const elapsed=Math.max(0,Math.min(dur,t-exitAt[i]));
        const at=i*8,em=i*4,x0=exit[at],y0=exit[at+1],z0=exit[at+2];
        const ux=exitMeta[em],uz=exitMeta[em+1],target=exitMeta[em+2],cruiseY=exitMeta[em+3];
        const needRise=Math.max(0,cruiseY-y0);
        let hFrac,y;
        if(needRise>30){
          const tClimb=Math.min(3.5,Math.max(1.8,needRise/26));
          const tHold=Math.min(tClimb*0.85,Math.max(0,dur-target/36-0.5));
          hFrac=rampProgress(elapsed,tHold,1.0,dur);
          y=y0+needRise*smooth(Math.min(1,elapsed/tClimb));
        }else{
          hFrac=rampProgress(elapsed,0,0.8,dur);
          y=y0+needRise*Math.sin((elapsed/dur)*Math.PI/2);
        }
        pose[0]=x0+ux*target*hFrac;pose[2]=z0+uz*target*hFrac;pose[1]=y;
        const turnT=smooth(Math.min(1,elapsed/1.8));
        pose[3]=turn(exit[at+3],Math.atan2(-ux,-uz),turnT);
        pose[4]=exit[at+4]*(1-turnT);
        pose[5]=(t-birth)*18+plan.birds[i].phase;
        pose[6]=exit[at+6]*(1-smooth(Math.min(1,elapsed/1.2)));
        pose[7]=exit[at+7]+(1-exit[at+7])*smooth(Math.min(1,elapsed/1.2));
      }
      present[i]=1;ids[n]=i;for(let k=0;k<8;k++)drawn[i*8+k]=pose[k];
      position.set(pose[0],pose[1],pose[2]);euler.set(0,pose[3],pose[4]);rotation.setFromEuler(euler);matrix.compose(position,rotation,scale);mesh.setMatrixAt(n,matrix);motion.setXYZ(n,reduced?0:pose[5],reduced?0:pose[7],reduced?1:pose[6]);n++;
    }
    mesh.count=n;mesh.visible=n>0;if(n){mesh.instanceMatrix.needsUpdate=true;motion.needsUpdate=true;}
  },dispose(){if(disposed)return;disposed=true;mesh.removeFromParent();g.dispose();m.dispose();mesh.dispose();}};
}
