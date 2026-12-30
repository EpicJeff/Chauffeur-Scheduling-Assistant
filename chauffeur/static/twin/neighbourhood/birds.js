import * as THREE from 'three';

const TAU=Math.PI*2;
const WET=new Set(['rain','sleet','mix','hail','snow']);
const DRY=Object.freeze({});
const smooth=t=>t*t*(3-2*t);
const turn=(a,b,u)=>a+Math.atan2(Math.sin(b-a),Math.cos(b-a))*u;
function hash(s){let h=2166136261;for(const c of String(s))h=Math.imul(h^c.charCodeAt(0),16777619);return (h>>>0)/4294967296;}

// Feet, facing -Z. Feet are at Y=0; all four wing panels share the same shader.
export function birdGeometry(){
  const p=[],col=[],wing=[];
  function tri(a,b,c,side=0,segment=0){for(const v of [a,b,c]){p.push(...v);col.push(...(segment===2?[.027,.029,.033]:[.012,.014,.018]));wing.push(side,segment);}}
  const nose=[0,.22,-.62],back=[0,.2,.48],top=[0,.45,-.05],bottom=[0,.1,0],left=[-.18,.25,0],right=[.18,.25,0];
  for(const side of [left,right]){tri(nose,top,side);tri(top,back,side);tri(back,bottom,side);tri(bottom,nose,side);}
  tri([0,.3,-.85],[-.08,.3,-.58],[.08,.3,-.58]);
  tri([0,.2,.3],[-.3,.16,.65],[.3,.16,.65]);
  for(const s of [-1,1]){
    const a=[s*.13,.3,-.24],b=[s*.13,.3,.22],c=[s*.8,.3,-.12],d=[s*.8,.3,.3],e=[s*1.5,.3,.04],f=[s*1.35,.3,.42];
    tri(a,b,c,s,1);tri(b,d,c,s,1);tri(c,d,e,s,2);tri(d,f,e,s,2);
  }
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(p,3));g.setAttribute('color',new THREE.Float32BufferAttribute(col,3));g.setAttribute('birdWing',new THREE.Float32BufferAttribute(wing,2));g.computeVertexNormals();return g;
}

// Extract horizontal ridge edges from actual triangles, after their placement.
// A point/flat top is ambiguous and supplies no perch. No frame raycasts.
export function ridgePerches(geometry,matrix,id){const steps=ridgeSteps(geometry,matrix,id);let next;do{next=steps.next();}while(!next.done);return next.value;}
function* ridgeSteps(geometry,matrix,id,range=null){
  const a=geometry.attributes.position,index=geometry.index,result=[],v=new THREE.Vector3(),points=[];
  const first=range?.first??0,vertexCount=range?.count??a.count;
  for(let i=first;i<first+vertexCount;i++){v.fromBufferAttribute(a,i).applyMatrix4(matrix);points.push([v.x,v.y,v.z]);if(i%256===0)yield;}
  let highest=-Infinity;for(const p of points)highest=Math.max(highest,p[1]);
  const edges=new Map(),start=range?.indexFirst??0,n=range?.indexCount??index?.count??a.count;
  for(let i=start;i<start+n;i+=3){if(i%768===0)yield;for(let k=0;k<3;k++){
    const p=points[(index?index.getX(i+k):i+k)-first],q=points[(index?index.getX(i+(k+1)%3):i+(k+1)%3)-first];
    if(Math.abs(p[1]-highest)>.025||Math.abs(q[1]-highest)>.025||Math.hypot(p[0]-q[0],p[2]-q[2])<6)continue;
    const key=[p,q].map(v=>v.map(n=>n.toFixed(3)).join(':')).sort().join('|');edges.set(key,[p,q]);
  }}
  // A flat roof has several non-collinear highest edges; a ridge has one axis.
  const rows=[...edges.values()];if(!rows.length)return result;
  const [a0,b0]=rows[0],dx=b0[0]-a0[0],dz=b0[2]-a0[2],length=Math.hypot(dx,dz);
  if(rows.some(([a,b])=>Math.abs((b[0]-a[0])*dz-(b[2]-a[2])*dx)>.05*length))return result;
  const [a1,b1]=rows.sort((a,b)=>Math.hypot(b[0][0]-b[1][0],b[0][2]-b[1][2])-Math.hypot(a[0][0]-a[1][0],a[0][2]-a[1][2]))[0];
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
        for(const r of ranges)if(r.house===house)for(let j=r.start;j<r.start+r.count;j++){point.fromBufferAttribute(a,idx[j]);positions.push(point.x,point.y,point.z);if(j%768===0)yield;}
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

export function birdPlan({seed=0,tier='high',lotRect=[-50,-50,50,50],height=()=>0,woods=[],perches=[],radiusFt=450,centre=[0,0]}={}){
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
  let orbit=null;
  for(const w of [...woods].sort((a,b)=>(b.area||0)-(a.area||0))){
    if(centreSafe(w.x,w.z)&&inside(w.x,w.z,w.rings)){orbit=[w.x,w.z];break;}
    if(w.rings)for(let j=0;j<128;j++){const angle=TAU*(roll('wood')+j/128),d=150+180*roll('woodDistance'+j),x=cx+Math.cos(angle)*d,z=cz+Math.sin(angle)*d;if(centreSafe(x,z)&&inside(x,z,w.rings)){orbit=[x,z];break;}}
    if(orbit)break;
  }
  for(let j=0;!orbit&&j<128;j++){const angle=TAU*(roll('centre')+j/128),d=150+180*roll('distance'+j),x=cx+Math.cos(angle)*d,z=cz+Math.sin(angle)*d;if(centreSafe(x,z))orbit=[x,z];}
  const selected=[],ridges=new Map(),midX=(lotRect[0]+lotRect[2])/2,midZ=(lotRect[1]+lotRect[3])/2;
  for(const p of [...perches].sort((a,b)=>(!!a.tree)-(!!b.tree)||Math.hypot(a.x-midX,a.z-midZ)-Math.hypot(b.x-midX,b.z-midZ))){
    if(!safe(p.x,p.z,27)||selected.some(q=>Math.hypot(p.x-q.x,p.z-q.z)<6)||(ridges.get(p.ridge)||0)>=3)continue;
    let clear=true;for(let j=0;j<32;j++){const angle=j/32*TAU;if(height(p.x+12*(1-Math.cos(angle)),-p.z-12*Math.sin(angle))>p.y){clear=false;break;}}if(!clear)continue;
    selected.push(p);ridges.set(p.ridge,(ridges.get(p.ridge)||0)+1);
    if(selected.length>=Math.floor(count/3)*2)break;
  }
  const circling=orbit?count-Math.min(Math.floor(count/3),selected.length):0,actual=Math.min(count,circling+selected.length),birds=[];
  for(let i=0;i<actual;i++)birds.push({phase:roll(i+'phase')*TAU,rx:60+50*roll(i+'rx'),rz:60+50*roll(i+'rz'),speed:.035+.025*roll(i+'speed'),alt:48+29*roll(i+'alt'),wait:40+80*roll(i+'wait'),perch:i>=circling?selected[i-circling]:null});
  const perched=actual-circling;
  for(let i=0;i<perched;i++){
    const b=birds[circling+i],p=b.perch,q=selected[perched+i];b.perch2=p;b.flight=12;
    if(!q||Math.hypot(q.x-p.x,q.z-p.z)>100||
      !(Math.min(p.x,q.x)>lotRect[2]+27||Math.max(p.x,q.x)<lotRect[0]-27||Math.min(p.z,q.z)>lotRect[3]+27||Math.max(p.z,q.z)<lotRect[1]-27))continue;
    let clear=true;for(let j=0;j<=32;j++){const u=j/32,s=smooth(u),x=p.x+(q.x-p.x)*s+12*(1-Math.cos(u*TAU)),z=p.z+(q.z-p.z)*s+12*Math.sin(u*TAU),y=p.y+(q.y-p.y)*s+18*Math.sin(Math.PI*u)**2;if(height(x,-z)>y){clear=false;break;}}
    if(clear){b.perch2=q;b.flight=12+Math.hypot(q.x-p.x,q.y-p.y,q.z-p.z)/12;}
  }
  return {count:actual,circling,birds,orbit,height,lotRect,radiusFt,centre};
}

// out: x,y,z,heading,bank,beat,fold,strength. All frame storage belongs to the caller.
export function birdPose(plan,i,t,out){
  const b=plan.birds[i];
  if(b.perch){
    const cycle=b.wait+b.flight,reverse=Math.floor(t/cycle)%2===1,p=reverse?b.perch2:b.perch,q=reverse?b.perch:b.perch2,u=(t%cycle)-b.wait;
    if(u<=0){out[0]=p.x;out[1]=p.y;out[2]=p.z;out[3]=b.phase;out[4]=out[5]=0;out[6]=1;out[7]=0;
      const first=Math.PI,last=first;
      const resting=u+b.wait;
      out[3]=resting<1?turn(last,b.phase,smooth(resting)):resting>b.wait-1?turn(b.phase,first,smooth(resting-b.wait+1)):b.phase;
      return out;}
    const v=u/b.flight,a=v*TAU,lift=Math.sin(Math.PI*v)**2,s=smooth(v),ds=6*v*(1-v);
    out[0]=p.x+(q.x-p.x)*s+12*(1-Math.cos(a));out[2]=p.z+(q.z-p.z)*s+12*Math.sin(a);out[1]=p.y+(q.y-p.y)*s+18*lift;
    out[3]=Math.atan2(-(q.x-p.x)*ds-12*TAU*Math.sin(a),-(q.z-p.z)*ds-12*TAU*Math.cos(a));out[4]=-.2*lift;out[5]=t*18+b.phase;out[6]=1-lift;out[7]=1;return out;
  }
  const a=b.phase+t*b.speed,x=plan.orbit[0]+b.rx*Math.cos(a),z=plan.orbit[1]+b.rz*Math.sin(a);
  out[0]=x;out[1]=plan.height(x,-z)+b.alt+5*Math.sin(a*2+b.phase);out[2]=z;
  out[3]=Math.atan2(b.rx*Math.sin(a),-b.rz*Math.cos(a));out[4]=-.15;out[5]=t*18+b.phase;out[6]=0;out[7]=smooth(Math.max(0,Math.min(1,(Math.sin(t*.4+b.phase)-.85)/.08)));return out;
}

export function mountBirds(root,options={}){
  if(options.editor)return null;
  const plan=birdPlan(options),g=birdGeometry(),m=new THREE.MeshStandardMaterial({vertexColors:true,roughness:.9,side:THREE.DoubleSide});
  m.name='neighbourhood-birds';m.userData.weatherImmune=true;
  m.onBeforeCompile=shader=>{
    shader.vertexShader='attribute vec2 birdWing; attribute vec3 birdMotion;\n'+shader.vertexShader;
    const angles=`float beatStrength=birdMotion.y;
      float inner=.45*sin(birdMotion.x)*beatStrength;
      float outer=.45*sin(birdMotion.x-.35)*beatStrength;`;
    shader.vertexShader=shader.vertexShader.replace('#include <begin_vertex>',`#include <begin_vertex>
      if(birdWing.x!=0.0){${angles}
        float span=max(0.0,abs(position.x)-.13),a=min(span,.67),b=max(0.0,span-.67);
        transformed.x=birdWing.x*(.13+a*cos(inner)+b*cos(outer));
        transformed.y=.3+a*sin(inner)+b*sin(outer);
        transformed=mix(transformed,vec3(birdWing.x*(.12+.025*birdWing.y),.22,position.z*.6+.12*birdWing.y),birdMotion.z);
      }`)
      .replace('#include <beginnormal_vertex>',`#include <beginnormal_vertex>
        if(birdWing.x!=0.0){${angles}
          float angle=mix(birdWing.y==2.0?outer:inner,0.0,birdMotion.z);
          float c=cos(angle),s=sin(angle)*birdWing.x;objectNormal.xy=mat2(c,s,-s,c)*objectNormal.xy;
        }`);
  };
  m.customProgramCacheKey=()=> 'neighbourhood-birds-2';
  const mesh=new THREE.InstancedMesh(g,m,plan.count),motion=new THREE.InstancedBufferAttribute(new Float32Array(plan.count*3),3).setUsage(THREE.DynamicDrawUsage);
  g.setAttribute('birdMotion',motion);mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);mesh.name=m.name;mesh.visible=false;mesh.count=0;mesh.castShadow=mesh.receiveShadow=false;mesh.raycast=()=>{};
  Object.assign(mesh.userData,{neighbourhood:true,distantGround:true,noBake:true,reflectionExclude:true,birds:true});options.tag?.(mesh);
  mesh.boundingSphere=new THREE.Sphere(new THREE.Vector3(plan.centre[0],80,plan.centre[1]),plan.radiusFt+160);root.add(mesh);
  const pose=new Float64Array(8),exit=new Float64Array(plan.count*8),matrix=new THREE.Matrix4(),position=new THREE.Vector3(),rotation=new THREE.Quaternion(),euler=new THREE.Euler(0,0,0,'YXZ'),scale=new THREE.Vector3(1,1,1);
  const media=globalThis.window?.matchMedia?.('(prefers-reduced-motion: reduce)');
  let last=null,bad=false,leaving=-Infinity,dryAt=-Infinity,returnAt=-Infinity,disposed=false,wasWet=false,birth=0;
  return {mesh,plan,reset(){last=null;},update(t,weather=DRY,sunAltDeg=90,enabled=true,winter=false){
    if(disposed||!plan.count)return;
    const reduced=options.reducedMotion??media?.matches??false;
    const wet=weather.rate>0&&WET.has(weather.precip)||weather.thunder>0||weather.clouds?.lightning===true;
    const next=wet||sunAltDeg<3,jump=last===null||Math.abs(t-last)>120;last=t;
    if(jump){birth=t;bad=next;leaving=-Infinity;dryAt=wet?Infinity:-Infinity;returnAt=-Infinity;wasWet=wet;}
    if(wet)dryAt=Infinity;else if(wasWet)dryAt=t;wasWet=wet;
    if(next&&!bad){for(let i=0;i<plan.count;i++){birdPose(plan,i,reduced?0:t-birth,pose);for(let k=0;k<8;k++)exit[i*8+k]=pose[k];}leaving=t;bad=true;}
    else if(!next&&bad){bad=false;returnAt=Math.max(t,dryAt+60);}
    if(next&&(!Number.isFinite(leaving)||t-leaving>=14)||!next&&t<returnAt||!enabled||reduced&&next){mesh.visible=false;mesh.count=0;return;}
    const count=plan.count;
    let n=0;
    for(let i=0;i<count;i++){
      if(winter&&i%2===0)continue;
      if(reduced&&!plan.birds[i].perch)continue;
      if(!next&&Number.isFinite(returnAt)&&t-returnAt<i*20/Math.max(1,count-1))continue;
      birdPose(plan,i,reduced?0:t-birth,pose);
      if(!next&&!reduced&&Number.isFinite(returnAt)){
        const age=t-returnAt-i*20/Math.max(1,count-1);
        if(age<7.5){
          birdPose(plan,i,t-birth+7.5-age,pose);
          const dx=pose[0]-(plan.lotRect[0]+plan.lotRect[2])/2,dz=pose[2]-(plan.lotRect[1]+plan.lotRect[3])/2,d=Math.max(.001,Math.hypot(dx,dz)),ux=dx/d,uz=dz/d;
          const px=pose[0]-plan.centre[0],pz=pose[2]-plan.centre[1],dot=px*ux+pz*uz;
          const edge=-dot+Math.sqrt(Math.max(0,dot*dot+plan.radiusFt**2-px*px-pz*pz));
          const travel=Math.min(220,edge),v=age/7.5,remaining=travel*(1-smooth(v));
          pose[0]+=ux*remaining;pose[2]+=uz*remaining;pose[1]+=20*(1-smooth(v));
          pose[3]=turn(Math.atan2(ux,uz),pose[3],smooth(Math.max(0,(v-.75)*4)));pose[4]*=smooth(v);pose[6]*=smooth(v);pose[7]=pose[7]+(1-pose[7])*(1-smooth(Math.max(0,(age-7.1)/.4)));
        }
      }
      if(next){
        const u=Math.max(0,Math.min(1,(t-leaving-i*3/Math.max(1,count-1))/11)),at=i*8,x=exit[at],z=exit[at+2],dx=x-(plan.lotRect[0]+plan.lotRect[2])/2,dz=z-(plan.lotRect[1]+plan.lotRect[3])/2,d=Math.max(.001,Math.hypot(dx,dz)),ux=dx/d,uz=dz/d,px=x-plan.centre[0],pz=z-plan.centre[1],dot=px*ux+pz*uz,target=-dot+Math.sqrt(Math.max(0,dot*dot+(plan.radiusFt+3)**2-px*px-pz*pz));
        pose[0]=x+ux*target*u;pose[2]=z+uz*target*u;pose[1]=exit[at+1]+25*Math.sin(u*Math.PI/2);pose[3]=turn(exit[at+3],Math.atan2(-dx,-dz),smooth(Math.min(1,u*11/1.3)));pose[4]=exit[at+4]*(1-smooth(Math.min(1,u*11/1.3)));pose[5]=(t-birth)*18+plan.birds[i].phase;pose[6]=exit[at+6]*(1-smooth(Math.min(1,u*8)));pose[7]=exit[at+7]+(1-exit[at+7])*smooth(Math.min(1,u*11/1.3));
      }
      position.set(pose[0],pose[1],pose[2]);euler.set(0,pose[3],pose[4]);rotation.setFromEuler(euler);matrix.compose(position,rotation,scale);mesh.setMatrixAt(n,matrix);motion.setXYZ(n,reduced?0:pose[5],reduced?0:pose[7],reduced?1:pose[6]);n++;
    }
    mesh.count=n;mesh.visible=n>0;if(n){mesh.instanceMatrix.needsUpdate=true;motion.needsUpdate=true;}
  },dispose(){if(disposed)return;disposed=true;mesh.removeFromParent();g.dispose();m.dispose();mesh.dispose();}};
}
