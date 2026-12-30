"""Check gable joins and farmhouse finishes in the traced street mesh."""
import sys

from twin_neighbourhood_template_gate import DRIVER_SETUP, HORIZONTAL_RAYS, run_template_shards


DRIVER = DRIVER_SETUP + HORIZONTAL_RAYS + r"""
const ft=.3048;
const lap='lap_siding_smooth', battens='board_and_batten';
const {typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const {loadKits}=await import(file('static/twin/neighbourhood/kits.js'));
const {kitColours}=await import(file('static/twin/neighbourhood/kit.js'));
const {ROOF_THICKNESS,FASCIA}=await import(file('static/twin/trim_dims.js'));
const {isSupported,roofPoint}=await import(file('static/twin/roof_supports.js'));

function gableApertureGaps(body, source) {
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=horizontalRayMeshes(Object.values(source),material);
 const gaps=[];
 let openings=0,rays=0;
 try{
  for(const o of body.openings.filter(o=>o.kind==='window')){
   const wall=body.walls.find(w=>w.id===o.wall);
   const level=body.levels.find(l=>l.id===wall?.level);
   const section=body.roof.sections.find(s=>{
    if(o.section)return s.id===o.section;
    if(!wall?.exterior||s.level!==wall.level||!['gable','hip'].includes(s.kind))return false;
    const axis=s.ridge==='y'?1:0;
    if(level.elevation+o.head<=s.plate)return false;
    const along=1-axis;
    return [0,1].some(end=>R.endKind(s,(s.ridge??'x')+end)==='gable'&&
     Math.abs(wall.from[axis]-s.rect[axis+2*end])<.001&&
     Math.abs(wall.to[axis]-s.rect[axis+2*end])<.001)&&
     Math.min(wall.from[along],wall.to[along])<s.rect[along+2]&&
     Math.max(wall.from[along],wall.to[along])>s.rect[along];
   });
   if(!section)continue;
   const axis=section.ridge==='y'?1:0, along=1-axis;
   const end=wall?Number(Math.abs(wall.from[axis]-section.rect[axis+2])<.001):Number(o.gable==='rear');
   const outward=end?1:-1, station=section.rect[axis+2*end];
   const centre=wall?wall.from[along]+Math.sign(wall.to[along]-wall.from[along])*o.at:o[axis===0?'y':'x'];
   const floor=level?.elevation??section.plate;
   const toWorld=(a,b,z)=>{
    const [x,y]=roofPoint(section,axis===0?[a,b]:[b,a]);
    return new THREE.Vector3(x*ft,z*ft,-y*ft);
   };
   const misses=[];
   openings++;
   // A 0.035 ft vertical step puts at least two rays through a 0.08 ft slit.
   for(let z=o.sill+.0175;z<o.head;z+=.035)for(let u=-o.width/2+.03;u<o.width/2;u+=.06){
    const h=body.base+floor+z;
    const start=toWorld(station+1.5*outward,centre+u,h);
    const delta=toWorld(station-.45*outward,centre+u,h).sub(start);
    const ray=new THREE.Raycaster(start,delta.clone().normalize(),0,delta.length());
    rays++;
    if(!ray.intersectObjects(meshes.at(start.y),false).length)misses.push([+(centre+u).toFixed(3),+(floor+z).toFixed(3)]);
   }
   if(misses.length)gaps.push({id:o.id,section:section.id,misses:misses.length,first:misses[0],last:misses.at(-1)});
  }
 }finally{meshes.dispose();material.dispose();}
 return {openings,rays,gaps};
}

function frontGableGaps(body, source, recheck=true) {
 const material=new THREE.MeshBasicMaterial();
 const mesh=horizontalRayMeshes(Object.values(source),material);
 const gaps=[];
 try {
  for(const section of body.roof.sections) {
   if(section.ridge!=='y'||!['gable','clip'].includes(R.endKind(section,'y0'))
    ||section.gable_ends?.y0==='open')continue;
   const [left,front,right]=section.rect;
   const misses=[];
   let tested=0;
   for(let u=left+.25;u<right;u+=.5) {
    const [x,y]=roofPoint(section,[u,front]);
    const eave=roofPoint(section,[u,R.roofBounds({...section,roof_frame:null})[1]]);
    const ceiling=R.sectionHeight(section,x,y)-ROOF_THICKNESS;
    for(let z=section.plate+.12;z<ceiling-.025;z+=.3) {
     const h=((body.base||0)+z)*ft;
     const street=Math.min(y,...body.footprint.map(p=>p[1]))-10;
     const cast=(dx=0,dh=0)=>new THREE.Raycaster(new THREE.Vector3((x+dx)*ft,h+dh*ft,-street*ft),
      new THREE.Vector3(0,0,-1),0,(y+.3-street)*ft).intersectObjects(mesh.at(h+dh*ft),false)[0];
     let hit=cast();
     // A ray exactly along a shared triangle edge can miss both triangles.
     // It is closed only when every neighbour .003 ft away hits the wall.
     if(!hit&&recheck){
      const near=[[-.003,-.003],[.003,-.003],[-.003,.003],[.003,.003]].map(v=>cast(...v));
      if(near.every(Boolean))hit=near.find(n=>n.object.geometry.userData.slot.slot!=='cladding')??near[0];
     }
     const slot=hit?.object.geometry.userData.slot.slot;
     // A projecting roof can screen the gable at this height.
     if(slot==='roof'&&-hit.point.z/ft<Math.min(y,eave[1])+.02)continue;
     // So can the solid ceiling of a porch that stands in front of it.
     if(slot==='porch'&&hit.object.geometry.userData.slot.role==='porch_ceiling'&&
      -hit.point.z/ft<Math.min(y,eave[1])-1)continue;
     tested++;
     if(!['cladding','trim','glass','roof','gable','fascia'].includes(slot))
      misses.push([+x.toFixed(2),+y.toFixed(2),+z.toFixed(2)]);
    }
   }
   if(misses.length)gaps.push({section:section.id,missed:misses.length,tested,first:misses[0]});
  }
 }finally{mesh.dispose();material.dispose();}
 return gaps;
}

function balconyEdgeGaps(body, source) {
 const balcony=body.porches.find(p=>p.id==='garage-balcony');
 const [left,right]=[Math.min,Math.max].map(extreme=>extreme(...balcony.polygon.map(p=>p[0])));
 const front=Math.min(...balcony.polygon.map(p=>p[1]));
 const material=new THREE.MeshBasicMaterial();
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const gaps=[];
 try {
  for(let x=left+.04;x<right;x+=.23)for(const rise of [0,.1]) {
   for(const drop of [.72,.61,.5]) {
    const z=(body.base||0)+balcony.floor-drop;
    const ray=new THREE.Raycaster(new THREE.Vector3(x*ft,(z-rise*2)*ft,-(front-2)*ft),
     new THREE.Vector3(0,rise,-1).normalize(),0,2.04*ft);
    if(!ray.intersectObjects(meshes,false).length)gaps.push([+x.toFixed(2),drop,rise]);
   }
  }
 }finally{material.dispose();}
 return gaps.length?{missed:gaps.length,first:gaps[0]}:{};
}

// The garage roof end is fully covered by portico-roof and upper-cross.
const flushBearingEaves={suburban_1990s_e:['garage-roof/x0/garage-w3-1']};

function uncoveredBearingEaves(body) {
 const faults=[];
 for(const s of body.roof.sections.filter(s=>!s.porch&&!isSupported(s))) {
  const level=body.levels.find(l=>l.id===s.level);
  const bounds=R.roofBounds({...s,roof_frame:null});
  for(const side of ['y0','x1','y1','x0']) {
   const rake=(s.ridge??'x')===side[0]&&['gable','clip'].includes(R.endKind(s,side));
   if(s.kind==='shed'?s.low_side!==side:rake)continue;
   const axis=side[0]==='x'?0:1, along=1-axis, sign=side[1]==='0'?-1:1;
   const edge=axis+(sign>0?2:0);
   for(const w of body.walls.filter(w=>w.exterior&&w.level===s.level)) {
    const [a,b]=[w.from,w.to].map(p=>roofPoint(s,p,true));
    if(Math.abs(a[axis]-b[axis])>.001)continue;
    const half=w.footprint?w.thickness/2:0;
    if(Math.min(Math.abs(s.rect[edge]-a[axis]),Math.abs(s.rect[edge]-a[axis]-sign*half))>.001)continue;
    const lo=Math.max(s.rect[along],Math.min(a[along],b[along]));
    const hi=Math.min(s.rect[along+2],Math.max(a[along],b[along]));
    if(hi-lo<.1||Math.abs(level.elevation+(w.height??level.ceiling)-s.plate)>.05)continue;
    const face=a[axis]+sign*half;
    if(sign*(bounds[edge]-face)>=-.001)continue;
    const taller=body.walls.some(v=>{
     const host=body.levels.find(l=>l.id===v.level);
     if(v===w||host.elevation+(v.height??host.ceiling)<=s.plate+.05) return false;
     const [p,q]=[v.from,v.to].map(p=>roofPoint(s,p,true));
     return [p,q].every(p=>Math.abs(p[axis]-bounds[edge])<.001)&&
      Math.min(p[along],q[along])<=lo+.001&&Math.max(p[along],q[along])>=hi-.001;
    });
    if(!taller)faults.push(`${s.id}/${side}/${w.id}`);
   }
  }
 }
 return faults;
}

function triangles(source, slot, kind) {
 const faces=[];
 for(const geometry of Object.values(source)){
  if(geometry.userData.slot.slot!==slot)continue;
  const {index,attributes:{position}}=geometry;
  for(const range of geometry.userData.partRanges.filter(r=>!kind||r.kind===kind)){
   for(let i=range.start;i<range.start+range.count;i+=3){
    faces.push([i,i+1,i+2].map(j=>{
     const k=index.getX(j);
     return [position.getX(k)/ft,-position.getZ(k)/ft,position.getY(k)/ft];
    }));
   }
  }
 }
 return faces;
}

function buriedEnds(body) {
 const ends=[];
 for(const section of body.roof.sections){
  const outline=body.levels.find(l=>l.id===section.level)?.outline;
  if(!outline || !['x','y'].includes(section.ridge))continue;
  const axis=section.ridge==='x'?0:1, other=1-axis;
  const mid=(section.rect[other]+section.rect[other+2])/2;
  for(const [end,sign] of [[0,-1],[1,1]]){
   const kind=R.endKind(section,section.ridge+end);
   if(!['gable','clip'].includes(kind))continue;
   const station=section.rect[axis+end*2];
   const point=(along,across)=>axis===0?[along,across]:[across,along];
   if(!contains(outline,point(station+sign*.01,mid)))continue;
   ends.push({section,end,axis,other,mid,station,point});
  }
 }
 return ends;
}

function crossbarClearance(body, source, buried, expectedEnds=[]) {
 const trim=triangles(source,'trim','trim');
 const findings={};
 const required=new Set(expectedEnds);
 const base=body.base||0;
 for(const roof of body.roof.sections.filter(s=>s.gable_beam)){
  const axis=roof.ridge==='x'?0:1, across=1-axis;
  for(const end of [0,1]){
   if(R.endKind(roof,roof.ridge+end)==='hip'||buried.some(e=>e.section===roof&&e.end===end))continue;
   const station=roof.rect[axis+2*end], low=roof.rect[across], high=roof.rect[across+2];
   const faces=trim.filter(face=>face.every(p=>Math.abs(p[axis]-station)<=.351
    && p[across]>=low-.351&&p[across]<=high+.351
    && p[2]>=base+roof.plate-.651&&p[2]<=base+roof.plate+.001)
    && face.some(p=>p[2]>base+roof.plate-.649));
   const planes=R.planes(roof);
   const clearance=([x,y,z])=>z-base-Math.min(...planes.map(([a,b,c])=>a*x+b*y+c))+ROOF_THICKNESS;
   const vertices=faces.flat();
   const maximum=Math.max(...vertices.map(clearance));
   if(maximum>.002)findings[roof.id+'/'+end]=+maximum.toFixed(4);
   for(const [label,edge] of [['low',low-.35],['high',high+.35]]){
    const points=vertices.filter(p=>Math.abs(p[across]-edge)<.001);
    if(expectedEnds.includes(roof.id+'/'+end))assert.ok(points.length,roof.id+' retains its crossbar '+label+' tip');
    if(!points.length)continue;
    const proud=Math.max(...points.map(clearance));
    const heights=points.map(p=>p[2]-base);
    console.log('CROSSBAR '+JSON.stringify({roof:roof.id,end,label,edge,station,
     bottom:Math.min(...heights),top:Math.max(...heights),proud}));
   }
   required.delete(roof.id+'/'+end);
  }
 }
 assert.deepEqual([...required],[],'required gable ends retain their crossbars');
 return findings;
}

function crossEaves(body, source, buried) {
 const fascia=triangles(source,'trim','fascia');
 const roofFaces=triangles(source,'roof');
 const base=body.base||0;
 const findings={};
 for(const gable of body.roof.sections){
  const axis=gable.ridge==='x'?0:1, across=1-axis;
  for(const [end,sign] of [[0,-1],[1,1]]){
   if(R.endKind(gable,gable.ridge+end)!=='gable'||buried.some(e=>e.section===gable&&e.end===end))continue;
   const i=axis+end*2, rake=R.roofBounds(gable)[i];
   const low=gable.rect[across], high=gable.rect[across+2];
   for(const cross of body.roof.sections){
    if(cross.level!==gable.level||cross.ridge===gable.ridge||Math.abs(cross.plate-gable.plate)>.02)continue;
    const edge=R.roofBounds(cross)[i], protrusion=sign*(edge-rake);
    if(Math.abs(cross.rect[i]-gable.rect[i])>.02||protrusion<=.015)continue;
    const line=edge+sign*FASCIA.proudFt;
    const length=face=>Math.min(high,Math.max(...face.map(p=>p[across])))
      -Math.max(low,Math.min(...face.map(p=>p[across])));
    const eave=R.planes(cross).find(p=>p.side===`${'xy'[axis]}${end}`);
    if(!eave)continue;
    const drop=([x,y,z])=>z-base-(eave[0]*x+eave[1]*y+eave[2]);
    const board=fascia.some(face=>length(face)>.05&&face.every(p=>
     Math.abs(p[axis]-line)<.002&&Math.abs(drop(p))<FASCIA.depthFt+.02));
    const skin=roofFaces.some(face=>{
     const lip=face.filter(p=>Math.abs(p[axis]-edge)<.002&&Math.abs(drop(p))<.002);
     return lip.length>=2&&length(lip)>.05;
    });
    if(board||skin){
     findings[gable.id+'/'+end+'/'+cross.id]=+protrusion.toFixed(4);
    }
   }
  }
 }
 return findings;
}

function exposedLegs(body, ends, source) {
 const trim=triangles(source,'trim','trim');
 const found=[];
 for(const {section,end,other,station,point} of ends){
  if(!section.gable_beam)continue;
  for(const across of [section.rect[other],section.rect[other+2]]){
   const centre=point(station,across);
   const walls=body.walls.filter(w=>{
    if(!w.exterior) return false;
    const length=wallLength(w), dir=w.to.map((v,i)=>(v-w.from[i])/length);
    const [x,y]=centre.map((v,i)=>v-w.from[i]);
    const along=x*dir[0]+y*dir[1], normal=x*dir[1]-y*dir[0];
    return Math.abs(normal)<.31 && along>.31 && along<length-.31;
   });
   if(!walls.length)continue;
   if(trim.some(face=>face.every(p=>Math.hypot(p[0]-centre[0],p[1]-centre[1])<.44)
    && Math.max(...face.map(p=>p[2]))-Math.min(...face.map(p=>p[2]))>section.plate-.7)){
    found.push({end:section.id+'/'+end,centre,walls:walls.map(w=>w.id)});
   }
  }
 }
 return found;
}

function farSlope(body, ends) {
 const exposed={};
 for(const {section,end,axis,mid,station,point} of ends){
  const otherRoofs=body.roof.sections.filter(s=>s!==section&&s.level===section.level);
  const rake=R.roofBounds(section)[axis+end*2];
  const samples=[station,rake].map(along=>{
   const at=point(along,mid);
   const own=Math.min(...R.planes(section).map(([a,b,c])=>a*at[0]+b*at[1]+c));
   const host=R.heightAt(otherRoofs,...at);
   return host===null?0:own-host;
  });
  const rise=Math.max(...samples);
  if(rise>.025)exposed[section.id+'/'+end]=+rise.toFixed(4);
 }
 return exposed;
}

function rayHit(source, slots, [x,y,z], direction, distance=3) {
 const material=new THREE.MeshBasicMaterial();
 try{
  const meshes=Object.values(source).filter(g=>slots.includes(g.userData.slot.slot))
   .map(g=>new THREE.Mesh(g,material));
  const ray=new THREE.Raycaster(new THREE.Vector3(x*ft,z*ft,-y*ft),
   new THREE.Vector3(direction[0],direction[2],-direction[1]),0,distance*ft);
  const [hit]=ray.intersectObjects(meshes,false);
  return hit&&{id:hit.object.geometry.userData.slot.id,height:hit.point.y/ft,
   normal:hit.face.normal.toArray()};
 }finally{material.dispose();}
}

function shedDetails(id, body, source, fit) {
 const base=body.base||0;
 for(const section of body.roof.sections.filter(s=>s.kind==='shed')){
  const axis=section.low_side[0]==='x'?0:1;
  const bounds=R.roofBounds(section);
  for(const across of [axis,1-axis])for(const end of [0,1]){
   const side=2*end+across,along=1-across,direction=end?1:-1;
   const depth=Math.abs(bounds[side]-section.rect[side]);
   for(const fraction of [.13,.37,.63,.87]){
    const point=[0,0];
    point[along]=section.rect[along]+fraction*(section.rect[along+2]-section.rect[along]);
    if(depth>.05){
     point[across]=section.rect[side]+direction*depth*.68;
     const height=R.sectionHeight(section,...point);
     const above=body.roof.sections.some(other=>other!==section&&
      (R.sectionHeight(other,...point)??-Infinity)>height+.01);
     if(!above){
      const underside=rayHit(source,['roof','trim','porch'],[...point,base+height-ROOF_THICKNESS-.13],[0,0,1],.38);
      assert.ok(underside?.normal[1]<-.1,`${id} ${fit} ${section.id} open overhang underside at ${point}`);
     }
    }
   }
   if(section.porch||across===axis&&section.low_side[1]===String(end))continue;
   for(const wall of body.walls.filter(w=>w.exterior&&w.level===section.level&&
    Math.sign(w.to[along]-w.from[along])*(across===0?1:-1)===direction&&
    Math.abs(w.from[across]-w.to[across])<1e-6)){
    const start=Math.max(section.rect[along],Math.min(wall.from[along],wall.to[along]));
    const finish=Math.min(section.rect[along+2],Math.max(wall.from[along],wall.to[along]));
    if(finish-start<.1)continue;
    for(const fraction of [.13,.37,.63,.87]){
     const point=[0,0],inward=[0,0,0];
     point[along]=start+fraction*(finish-start);
     point[across]=wall.from[across]+direction*wall.thickness/2;
     const height=R.sectionHeight(section,...point);
     if(height===null)continue;
     const z=height-ROOF_THICKNESS-.045;
     const storey=body.levels.find(l=>l.id===wall.level);
     if(body.openings.some(o=>o.wall===wall.id&&
      Math.abs(Math.abs(point[along]-wall.from[along])-o.at)<o.width/2+.05&&
      z>=storey.elevation+o.sill-.05&&z<=storey.elevation+o.head+.05))continue;
     point[across]+=direction*.18;
     inward[across]=-direction;
     const closure=rayHit(source,['cladding','roof','trim'],[...point,base+z],inward,.24);
     assert.ok(closure,`${id} ${fit} ${section.id} ${wall.id} open wall top at ${point},${z}`);
    }
   }
  }
 }
}

function lowShedEdges(body, source) {
 const [left,right]=['left-shed','right-shed'].map(id=>body.roof.sections.find(s=>s.id===id));
 const seam=left.rect[2];
 assert.equal(seam,right.rect[0]);
 assert.equal(left.plate,right.plate);
 assert.deepEqual([left.low_side,right.low_side],['x1','x0']);
 for(const fraction of [.09,.31,.57,.83,.94]){
  const y=right.rect[1]+fraction*(left.rect[3]-right.rect[1]);
  for(const offset of [-.16,-.03,0,.03,.16]){
   const x=seam+offset,section=offset<=0?left:right;
   const z=R.sectionHeight(section,x,y)+(body.base||0);
   const hit=rayHit(source,['roof'],[x,y,z+.07],[0,0,-1],.14);
   assert.ok(hit&&Math.abs(hit.height-z)<.015,`open shed valley at ${x},${y}`);
  }
 }
}

function modernGableFinish(body, source) {
 const roof=body.roof.sections.find(s=>s.id==='main-gable');
 const x0=roof.rect[0],y=roof.rect[1],base=body.base||0;
 for(const [x,id] of [[x0+4,'white_plaster_02'],[x0+8,'lap_siding_cedar'],
  [x0+13,'lap_siding_cedar'],[x0+20,'white_plaster_02']]){
  const top=R.sectionHeight(roof,x,y);
  for(const z of [roof.plate+.38,top-ROOF_THICKNESS-.13]){
   assert.equal(rayHit(source,['cladding'],[x,y-.8,base+z],[0,1,0],1)?.id,id,
    `finish above gable plate at ${x},${z}`);
  }
 }
}

async function farmhouseDetails(id, body, source, fit) {
 const [x0,y0,x1]=body.roof.sections[0].rect;
 const base=body.base||0;
 const byId=name=>body.roof.sections.find(s=>s.id===name);
 const front=(x,y,z)=>rayHit(source,['cladding'],[x,y-1,z+base],[0,1,0])?.id;
 if(id.endsWith('_a')){
  const main=byId('main-side-gable'), garage=byId('alley-gable'), bay=byId('front-cross');
  await test(id+' '+fit+' side and garage pediments are lap',()=>{
   const middle=(main.rect[1]+main.rect[3])/2;
   const height=main.plate+base+2;
   const left=rayHit(source,['cladding'],[x0-1,middle,height],[1,0,0]);
   const right=rayHit(source,['cladding'],[x1+1,middle,height],[-1,0,0]);
   const rear=rayHit(source,['cladding'],[(garage.rect[0]+garage.rect[2])/2,garage.rect[3]+1,garage.plate+base+2],[0,-1,0]);
   assert.deepEqual([left?.id,right?.id,rear?.id],[lap,lap,lap]);
  });
  await test(id+' '+fit+' bay front and returns are battens',()=>{
   const [left,frontY,right]=bay.rect;
   const y=(frontY+y0)/2;
   const finishes=[front(left+3,frontY,16),front((left+right)/2,frontY,20)];
   for(const z of [5,15]){
    finishes.push(rayHit(source,['cladding'],[left-.5,y,z+base],[1,0,0],1)?.id);
    finishes.push(rayHit(source,['cladding'],[right+.5,y,z+base],[-1,0,0],1)?.id);
   }
   assert.deepEqual(finishes,Array(6).fill(battens));
  });
 }
 if(id.endsWith('_b')){
  const gable=byId('left-cross'), y=gable.rect[1];
  const x=x0+26.5;
  const main=byId('body-mixed-roof'), frontY=main.rect[1];
  const porch=body.porches.find(p=>p.id==='inset-porch');
  await test(id+' '+fit+' one front slope to the right of the gable',()=>{
   const hits=Array.from({length:24},(_,i)=>rayHit(source,['roof'],
    [x0+23+i,frontY-.6,base+gable.plate+12],[0,0,-1],15));
   assert.ok(hits[0],'roof at x23');
   for(const [i,hit] of hits.entries()){
    assert.ok(hit&&Math.abs(hit.height-hits[0].height)<.005
     &&hit.normal.every((v,k)=>Math.abs(v-hits[0].normal[k])<.001),JSON.stringify({x:23+i,hit,first:hits[0]}));
   }
   assert.ok(Math.abs(hits[0].normal[0])<.001&&hits[0].normal[2]>.4);
  });
  await test(id+' '+fit+' front walls step by at most 1.1 ft',()=>{
   for(const level of body.levels){
    const [bay,right]=[x0+10,x0+40].map(x=>level.outline.find((p,i)=>{
     const q=level.outline[(i+1)%level.outline.length];
     return p[1]===q[1]&&p[0]<x&&q[0]>x;
    })[1]);
    assert.ok(right-bay>=0&&right-bay<=1.1,JSON.stringify({bay,right}));
   }
  });
  await test(id+' '+fit+' porch roof and floor project in front of the bay',()=>{
   const shed=byId('inset-porch-shed');
   const point=[x0+44,y-1,base+2];
   assert.ok(contains(porch.polygon,point)&&y>Math.min(...porch.polygon.map(p=>p[1]))+1);
   assert.ok(rayHit(source,['porch','foundation'],point,[0,0,-1],4),'porch floor');
   const roof=rayHit(source,['roof'],[point[0],point[1],base+15],[0,0,-1],12);
   assert.ok(roof&&Math.abs(roof.height-base-R.sectionHeight(shed,...point))<.01,'porch roof');
   assert.ok(porch.columns.some(c=>c.at[0]<shed.rect[0]+.8),'left porch post');
   const railing=rayHit(source,['porch','trim'],[shed.rect[0]-1,shed.rect[1]+3,base+2.96],[1,0,0],1.5);
   assert.ok(railing,'left porch railing');
  });
  await test(id+' '+fit+' lap ends at the narrow gable',()=>{
   assert.deepEqual([front(x0+10.5,y,21),front(x0+5,y,17),front(x,y,17)],[lap,battens,battens]);
   assert.ok(Math.abs(gable.rect[2]-x0-21)<.1,'21 ft gable wall');
   assert.ok(R.roofBounds(gable)[2]<x0+23.5,'rake clears stair window');
  });
  await test(id+' '+fit+' level front eave spans the wall step and west hip',()=>{
   const target=gable.plate+base;
   const probes=[[x,y+.02],[x0+29.18,y+.02],[x0+29.22,y+.02],[x0+.02,y0+3]];
   for(const [x,y] of probes){
    const hit=rayHit(source,['roof'],[x,y,target+12],[0,0,-1],15);
    assert.ok(hit&&Math.abs(hit.height-target)<.06,JSON.stringify({x,y,hit,target}));
   }
   assert.equal(rayHit(source,['cladding'],[x0-1,y0+3,target-.5],[1,0,0])?.id,battens);
  });
  await test(id+' '+fit+' recessed upper wall meets the front soffit',()=>{
   const rightWall=body.walls.find(w=>w.id==='upper-w2');
   for(const x of [x0+31,x0+40,x0+46]){
    const wallY=rightWall.from[1];
    const soffit=R.sectionHeight(main,x,wallY)-ROOF_THICKNESS;
    assert.equal(front(x,wallY,soffit-.14),battens,JSON.stringify({x,wallY,soffit}));
   }
  });
  await test(id+' '+fit+' brick runs to grade',()=>{
   assert.equal(rayHit(source,['cladding','foundation','porch','trim'],[x0+10,y-2,base-1],[0,1,0])?.id,'brick_red');
  });
 }
 if(id.endsWith('_c')){
  const trim=triangles(source,'trim','fascia').flat();
  await test(id+' '+fit+' front gable corners clear the main fascia',()=>{
   const findings={};
   for(const [name,sign] of [['left-cross',-1],['right-cross',1]]){
    const cross=byId(name), edge=R.roofBounds(cross)[sign<0?0:2];
    const frontY=R.roofBounds(cross)[1];
    const nearby=trim.filter(([x,y])=>Math.abs(x-edge)<.36&&Math.abs(y-frontY)<.23);
    assert.ok(nearby.length,name+' keeps its own rake');
    const plane=R.planes(cross).find(p=>p.side===(sign<0?'x0':'x1'));
    const proud=Math.max(...nearby.map(([x,y,z])=>z-base-(plane[0]*x+plane[1]*y+plane[2])));
    if(proud>.025)findings[name]=+proud.toFixed(4);
   }
   assert.deepEqual(findings,{});
  });
  await test(id+' '+fit+' keeps the middle eave and side rakes',()=>{
   const main=byId('main-side-gable'), [left,yFront,right,yRear]=R.roofBounds(main);
   const midX=(byId('left-cross').rect[2]+byId('right-cross').rect[0])/2;
   const midY=(yFront+yRear)/2;
   for(const [x,y,dx,dy] of [[midX,yFront,0,1],[left,midY,1,0],[right,midY,-1,0]]){
    const z=R.sectionHeight(main,x,y)+base-.18;
    assert.ok(rayHit(source,['trim'],[x-dx,y-dy,z],[dx,dy,0],1.2),JSON.stringify({x,y,z}));
   }
  });
 }
}

if(input.firstShard)await test('a removed projecting porch ceiling exposes the gable hole',()=>{
 const body={base:0,footprint:[[0,0],[8,0],[8,8],[0,8]],roof:{sections:[
  {id:'control',kind:'gable',ridge:'y',rect:[0,0,8,8],plate:1,pitch:12,overhang:0}]}};
 const screen=new THREE.BoxGeometry(8*ft,6*ft,.1*ft);
 screen.translate(4*ft,3*ft,3*ft);
 screen.userData={slot:{slot:'porch',role:'porch_ceiling'}};
 try{
  assert.deepEqual(frontGableGaps(body,{screen}),[],'projecting opaque ceiling screens the hole');
  const gaps=frontGableGaps(body,{});
  assert.ok(gaps.some(g=>g.section==='control'&&g.missed>0),'without ceiling the missing gable wall must fail');
  screen.userData.slot.role='porch_floor';
  assert.ok(frontGableGaps(body,{screen}).length,'another porch part is no screen');
  screen.userData.slot.role='porch_ceiling';
  screen.translate(0,0,-2.5*ft);
  assert.ok(frontGableGaps(body,{screen}).length,'a ceiling half a foot ahead is no screen');
 }finally{screen.dispose();}
});

if(input.firstShard)await test('a thin open slit in a gable fails even on a triangle edge',()=>{
 const body={base:0,footprint:[[0,0],[8,0],[8,8],[0,8]],roof:{sections:[
  {id:'control',kind:'gable',ridge:'y',rect:[0,0,8,8],plate:1,pitch:12,overhang:0}]}};
 // The probe stations fall on x=4.25, the shared edge of the two halves.
 const wall=(from,to)=>{
  const half=new THREE.BoxGeometry((to-from)*ft,8*ft,.1*ft);
  half.translate((from+to)/2*ft,4*ft,0);
  half.userData={slot:{slot:'cladding',role:'siding'}};
  return half;
 };
 const parts=[wall(0,4.25),wall(4.25,8),wall(0,4.245),wall(4.255,8),wall(0,4.249),wall(4.251,8)];
 try{
  assert.deepEqual(frontGableGaps(body,{left:parts[0],right:parts[1]}),[],'touching halves are closed');
  // A hairline inside the recheck's reach: the plain ray misses, the recheck closes it.
  assert.ok(frontGableGaps(body,{left:parts[4],right:parts[5]},false).length,'a plain ray misses the hairline');
  assert.deepEqual(frontGableGaps(body,{left:parts[4],right:parts[5]}),[],'the recheck closes the hairline');
  assert.ok(frontGableGaps(body,{left:parts[2],right:parts[3]}).length,'a .01 ft slit is open');
 }finally{parts.forEach(part=>part.dispose());}
});

const {kits,templates:kitTemplates,problems}=await loadKits(url=>JSON.parse(readFileSync(url,'utf8')));
assert.deepEqual(problems,[]);
for(const template of input.templates){
 const {id}=template;
 const depth=T.axisLimit(template,'y')*template.depth_ft;
 const width=depth===0?T.axisLimit(template,'x')*template.frontage_ft:0;
 const [kitId]=[...kitTemplates].find(([,rows])=>rows.some(row=>row.id===id));
 const colours=kitColours(kits.get(kitId),id);
 for(const [fit,direction] of [['authored',0],['min',-1],['max',1]]){
  const plan=typePlan({id,own:true,template,spec:{template:id,delta:[direction*width,direction*depth],
    colours,optional:template.optional.map(o=>o.id)}});
  const body=plan.buildings[0], ends=buriedEnds(body);
  await test(id+' '+fit+' roof eaves cover their bearing walls',()=>{
   assert.deepEqual(uncoveredBearingEaves(body),flushBearingEaves[id]??[]);
   if(id==='neo_traditional_b'&&fit==='authored'){
    const altered=structuredClone(body);
    altered.roof.sections.find(s=>s.id==='front-dormer').edges=[{},{},{},{overhang_ft:0}];
    assert.ok(uncoveredBearingEaves(altered).includes('front-dormer/x0/dormer-w3'),
     'the round 1 edge order leaves the west dormer cheek uncovered');
   }
  });
  const bake=await bakeType(plan,input.kit,'high');
  try{
   const source=bake.source;
   const slots=Object.values(source);
   const triangles=slots.reduce((n,g)=>n+g.index.count/3,0);
   console.log('DETAIL '+JSON.stringify({id,fit,triangles,draws:slots.length}));
   if(fit==='authored')await test(id+' gable apertures have no frame slits',()=>{
    const result=gableApertureGaps(body,source);
    console.log('GABLE_APERTURES '+JSON.stringify({id,...result}));
    if(id==='craftsman_c')assert.ok(result.openings>0,'the Stanley gable vent is covered by the fine grid');
    assert.deepEqual(result.gaps,[]);
   });
   await test(id+' '+fit+' exposed front gables are solid',()=>{
    const gaps=frontGableGaps(body,source);
    if(gaps.length)console.log('FRONT_GABLE_GAPS '+JSON.stringify({id,fit,gaps}));
    assert.deepEqual(gaps,[]);
   });
   if(id==='shingle_cottage_b')await test(id+' '+fit+' balcony edge is solid from the street',
    ()=>assert.deepEqual(balconyEdgeGaps(body,source),{}));
   await test(id+' '+fit+' buried trim legs',()=>assert.deepEqual(exposedLegs(body,ends,source),[]));
   await test(id+' '+fit+' buried rake clearance',()=>{
    assert.deepEqual(farSlope(body,ends),input.farSlopePins[id]?.[fit]||{});
   });
   await test(id+' '+fit+' gable crossbars stay below their roof',()=>{
    const expected={contemporary_farmhouse_c:['left-cross/0','right-cross/0'],
     craftsman_a:['front-cross/0','entry-cross/0']}[id]||[];
    assert.deepEqual(crossbarClearance(body,source,ends,expected),{});
   });
   await test(id+' '+fit+' cross eaves clear exposed gables',()=>{
    assert.deepEqual(crossEaves(body,source,ends),
     id==='craftsman_a'?{'front-cross/0/body-side-gable':.5}:{});
   });
   if(id.startsWith('contemporary_farmhouse_'))await farmhouseDetails(id,body,source,fit);
   if(id.startsWith('modern_box_'))await test(id+' '+fit+' shed wall tops, rakes and soffits',
    ()=>shedDetails(id,body,source,fit));
   if(id==='modern_box_a')await test(id+' '+fit+' both sheds meet at the open valley',
    ()=>lowShedEdges(body,source));
   if(id==='modern_box_b')await test(id+' '+fit+' cedar and stucco follow the gable rake',
    ()=>modernGableFinish(body,source));
  }finally{bake.dispose();}
  if(id==='contemporary_farmhouse_c'&&fit==='authored'){
   await test('traced trim skips a buried gable even when its rake is exposed',async()=>{
    // Reopen the rear gable to exercise the generator independently of the
    // production trace, which now hips that end into the rear ell.
    const gable=body.roof.sections.find(s=>s.id==='right-cross');
    assert.equal(gable.gable_beam,true);
    delete gable.ends.y1;
    const ends=buriedEnds(body);
    assert.ok(ends.some(e=>e.section===gable&&e.end===1));
    const street=await bakeType(plan,input.kit,'high');
    try{
     assert.deepEqual(exposedLegs(body,ends,street.source),[]);
     const trim=rayHit(street.source,['trim'],[(gable.rect[0]+gable.rect[2])/2,
      gable.rect[1]-1,(body.base||0)+gable.plate-.3],[0,1,0],.9);
     assert.equal(trim?.id,'painted_trim','front beam still carries its trim');
    }finally{street.dispose();}
   });
  }
 }
}
if(input.firstShard)await test('traced x-ridge crossbars clear both roof ends',async()=>{
 const outline=[[0,0],[24,0],[24,16],[0,16]];
 const roof={id:'gable',level:'main',kind:'gable',ridge:'x',rect:[0,0,24,16],
  plate:9,pitch:10,overhang:1.1,gable_beam:true};
 const body={id:'gable-crossbar-probe',position:[0,0],rotation:0,base:0,footprint:outline,
  levels:[{id:'main',elevation:0,ceiling:9,outline}],walls:[],rooms:[],openings:[],
  roof:{sections:[roof]}};
 const plan={schema:'chauffeur.twin.plan/2',units:'ft',site:{},materials:{},buildings:[body],
  neighbourhoodType:{id:body.id,own:true}};
 const bake=await bakeType(plan,input.kit,'high');
 try{
  assert.deepEqual(crossbarClearance(body,bake.source,[],['gable/0','gable/1']),{});
 }finally{bake.dispose();}
});
console.log('SHARD_RESULT '+JSON.stringify({passed,failed}));
if(failed)process.exitCode=1;
"""

# Existing traced roof junctions that require a separate retrace. Values are
# the maximum ridge heights above the other same-storey roofs, in feet.
FAR_SLOPE_PINS = {
    # The photo shows the rear parallel rake; the entry pediment stops ahead of the tall wall to drain outward.
    'modern_prairie_a': dict.fromkeys(('authored', 'min', 'max'), {'rear-gable/0': .3667}),
    # The two wing parts share one ridge and meet at x 7.2: this end is buried by its twin.
    'farmhouse_a': dict.fromkeys(('authored', 'min', 'max'), {'wing-right/0': 2.1665}),
    'craftsman_a': {fit: {'entry-cross/1': .7542, 'front-cross/1': height}
                   for fit, height in zip(('authored', 'min', 'max'), (4.5625, 5.7878, 3.3372))},
    'neo_traditional_a': dict.fromkeys(('authored', 'min', 'max'), {'main-gable/0': 11}),
    'neo_traditional_c': dict.fromkeys(('authored', 'min', 'max'), {'main-gable/1': 15.7083}),
    'neo_traditional_d': dict.fromkeys(('authored', 'min', 'max'),
                                      {'main-front-gable/0': 9.8667, 'main-rear-gable/0': 1.6, 'mudroom-hip/0': .0322}),
    'suburban_1990s_a': dict.fromkeys(('authored', 'min', 'max'), {'garage-double-roof/0': 1.75}),
    # The full-width split-level rear roof stands above the bedroom roof.
    'split_level_b': dict.fromkeys(('authored', 'min', 'max'), {'rear-gable/0': 6.6771}),
    # The exposed entry pediment rises above the lower bay roof in front of it.
    'shingle_cottage_b': dict.fromkeys(('authored', 'min', 'max'), {'entry-cross/0': 7.745}),
    'suburban_1990s_c': dict.fromkeys(('authored', 'min', 'max'), {'rear-wall-saddle/1': 1.0875}),
    'suburban_1990s_d': dict.fromkeys(('authored', 'min', 'max'),
                                     {'main-gable/0': 2.9167, 'main-gable/1': 1.75}),
    'suburban_1990s_e': {
        'authored': {'body-main/0': 10.3333, 'body-rear/0': 2.6, 'body-rear/1': 1.2667},
        'min': {'body-main/0': 8.171, 'body-rear/0': 2.6, 'body-rear/1': 1.2667, 'body-right-rear/1': 8.5877},
        'max': {'body-rear/0': 2.6, 'body-rear/1': 1.2667},
    },
    'suburban_garage_c': {fit: {'entry-gable/1': height}
                         for fit, height in zip(('authored', 'min', 'max'), (.7463, .7462, .7463))},
}


def main():
    code, reports = run_template_shards(DRIVER, 'DETAIL ', 600, farSlopePins=FAR_SLOPE_PINS)
    passed = sum(report['passed'] for report in reports)
    failed = sum(report['failed'] for report in reports)
    print(f'{passed} gable detail checks passed; {failed} failed')
    # Prairie adds 19 checks per house (six per fit plus an authored aperture survey):792+38, and one slit control; Saltbox adds 19:831+19.
    assert passed + failed == 850, 'gable detail check count'
    return code


if __name__ == '__main__':
    sys.exit(main())
