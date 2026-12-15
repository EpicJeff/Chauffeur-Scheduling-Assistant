"""Real generator/atlas geometry, legacy bytes, rail pitch and derived doorway steps."""
import json
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node
from twin_solid_normals import NORMAL_CHECKS

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + NORMAL_CHECKS + r"""
const THREE=await import(three);
const {buildTwin,buildStructurePatch,buildingKey,boxGeometry,polygon,stairHoles}=await import(file('static/twin/twin_generator.js'));
const {stairGeometry,railingStretches,guardStretches,doorwaySteps,headClearance}=await import(file('static/twin/twin_stairs.js'));
const {structurePatch}=await import(file('static/twin/structure_patch.js'));
const {stairOpening,HEADROOM_FT,FLOOR_SLAB_FT}=await import(file('static/twin/twin_ceilings.js'));
const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
const {authoredGeometry}=await import(file('static/twin/bake/geometry_key.js'));
function legacyStairGeometry(s, elevation, box) {
  const dx = s.to[0] - s.from[0], dy = s.to[1] - s.from[1], length = Math.hypot(dx, dy), angle = Math.atan2(dy, dx);
  const rise = s.rise_to - elevation, run = length / s.risers, step = rise / s.risers, parts = [];
  if (!(length > 0 && rise > 0 && s.risers > 0)) return parts;
  const open = s.style === 'open';
  for (let i = 0; i < s.risers; i++) {
    const height = rise * (i + 1) / s.risers, thickness = open ? Math.min(.15, step / 3) : height;
    parts.push({ part: open ? 'tread' : 'solid', role: 'floor', kind: 'stair_tread', geometry: box(run, thickness, s.width).rotateY(angle)
      .translate(s.from[0] + dx * (i + .5) / s.risers, elevation + height - thickness / 2, -s.from[1] - dy * (i + .5) / s.risers) });
  }
  const point = (u, side, z) => new THREE.Vector3(s.from[0] + dx / length * u - dy / length * side,
    elevation + z, -s.from[1] - dy / length * u - dx / length * side);
  const beam = (a, b, width, depth, part, role) => {
    const direction = b.clone().sub(a), geometry = box(width, direction.length(), depth);
    geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.normalize()));
    geometry.translate(...a.clone().add(b).multiplyScalar(.5).toArray());
    parts.push({ part, role, kind: 'stair_rail', geometry });
  };
  if (open) for (const side of [-1, 1]) {
    const across = side * (s.width / 2 - .2);
    beam(point(0, across, -.2), point(length, across, rise - .2), .18, .25, 'stringer', 'porch_ceiling');
  }
  const sides = { none: [], left: [1], right: [-1], both: [-1, 1] }[s.rail || 'none'] || [];
  for (const side of sides) {
    const across = side * (s.width / 2 - .08), end = Math.max(0, length - run);
    const posts = Math.max(1, Math.ceil(end / 4));
    for (let i = 0; i <= posts; i++) {
      const u = end * i / posts, z = step + u / length * rise;
      beam(point(u, across, z), point(u, across, z + 3), .12, .12, 'post', 'porch_ceiling');
    }
    beam(point(0, across, step + 3), point(end, across, rise + 3), .16, .16, 'handrail', 'porch_ceiling');
  }
  return parts;
}


const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);
const square=(a,b,c,d)=>[[a,b],[c,b],[c,d],[a,d]];
const stair={id:'stairs',level:'L1',from:[2,4],to:[14,4],width:3,rise_to:9,risers:15};
// Clip coplanar triangles in an orthonormal face frame; joined, opposite-facing
// internal contact faces are intentional. Co-facing overlaps cause z-fighting.
function coplanarOverlap(a,b){
 if(a.normal.dot(b.normal)<1-1e-8||!b.vertices.every(v=>Math.abs(a.normal.dot(v.clone().sub(a.vertices[0])))<=1e-4))return 0;
 const origin=a.vertices[0],u=a.vertices[1].clone().sub(origin).normalize(),v=new THREE.Vector3().crossVectors(a.normal,u);
 const project=p=>{const d=p.clone().sub(origin);return [d.dot(u),d.dot(v)];};
 const clip=a.vertices.map(project);let poly=b.vertices.map(project);
 for(let i=0;i<3&&poly.length;i++){
  const p=clip[i],q=clip[(i+1)%3],distance=r=>(q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0]);
  const next=[];
  for(let j=0;j<poly.length;j++){
   const x=poly[j],y=poly[(j+1)%poly.length],dx=distance(x),dy=distance(y);
   if(dx>=0)next.push(x);
   if((dx>=0)!==(dy>=0)){const t=dx/(dx-dy);next.push(x.map((n,k)=>n+t*(y[k]-n)));}
  }
  poly=next;
 }
 return Math.abs(poly.reduce((sum,p,i)=>{const q=poly[(i+1)%poly.length];return sum+p[0]*q[1]-p[1]*q[0];},0))/2;
}
function noCoplanarOverlap(parts){
 const faces=parts.map(p=>trianglesOf(p.geometry));
 for(let i=0;i<parts.length;i++)for(let j=i+1;j<parts.length;j++)for(const a of faces[i])for(const b of faces[j])
  assert.ok(coplanarOverlap(a,b)<=1e-6,`${parts[i].part}/${parts[j].part}: overlapping coplanar exposed faces`);
}
// Prove the overlap check rejects positive area and accepts edge-only contact.
const face=points=>trianglesOf(new THREE.BufferGeometry().setFromPoints(points.map(p=>new THREE.Vector3(...p))))[0];
const probe=face([[0,0,0],[2,0,0],[0,2,0]]);
near(coplanarOverlap(probe,probe),2);
near(coplanarOverlap(probe,face([[2,0,0],[2,2,0],[0,2,0]])),0);
// Compare every attribute byte with the pre-feature loop, including arbitrary rotation.
for(const s of [stair,{...stair,from:[1.3,4.7],to:[12.55,15.125]}]){
 const parts=stairGeometry(s,0,boxGeometry);assert.equal(parts.length,s.risers);
 const dx=s.to[0]-s.from[0],dy=s.to[1]-s.from[1],length=Math.hypot(dx,dy),angle=Math.atan2(dy,dx);
 for(let i=0;i<s.risers;i++){
  const run=length/s.risers,height=(s.rise_to-0)*(i+1)/s.risers;
  const old=boxGeometry(run,height,s.width).rotateY(angle).translate(s.from[0]+dx*(i+.5)/s.risers,height/2,-s.from[1]-dy*(i+.5)/s.risers);
  for(const key of Object.keys(old.attributes))assert.deepEqual(Buffer.from(parts[i].geometry.attributes[key].array.buffer),Buffer.from(old.attributes[key].array.buffer),key);
  assert.deepEqual(parts[i].geometry.index.array,old.index.array);
 }
}

// Frozen pre-closed implementation: every attribute, index and record is unchanged.
for(const style of [undefined,'solid','open'])for(const rail of ['none','left','right','both'])
 for(const elevation of [0,7])for(const [from,to] of [[[2,4],[14,4]],[[12.55,15.125],[1.3,4.7]]]){
 const s={...stair,from,to,style,rail,rise_to:elevation+9};
 const actual=stairGeometry(s,elevation,boxGeometry),old=legacyStairGeometry(s,elevation,boxGeometry);
 assert.equal(actual.length,old.length);
 for(let i=0;i<old.length;i++){
  for(const key of ['part','role','kind'])assert.equal(actual[i][key],old[i][key]);
  assert.deepEqual(Object.keys(actual[i].geometry.attributes),Object.keys(old[i].geometry.attributes));
  for(const [key,a] of Object.entries(old[i].geometry.attributes))
   assert.deepEqual(Buffer.from(actual[i].geometry.attributes[key].array.buffer),Buffer.from(a.array.buffer),style+' '+rail+' '+key);
  assert.deepEqual(actual[i].geometry.index.array,old[i].geometry.index.array);
 }
}
for(const elevation of [0,7])for(const [from,to] of [[[2,4],[14,4]],[[12.55,15.125],[1.3,4.7]]]){
 const s={...stair,from,to,style:'closed',rail:'none',rise_to:elevation+9};
 const parts=stairGeometry(s,elevation,boxGeometry),count=part=>parts.filter(p=>p.part===part);
 assert.equal(parts.length,33);assert.equal(count('tread').length,15);assert.equal(count('riser').length,15);
 assert.equal(count('stringer').length,2);assert.equal(count('underside').length,1);
 const dx=to[0]-from[0],dy=to[1]-from[1],length=Math.hypot(dx,dy),run=length/s.risers,step=9/s.risers;
 const pitch=9/length,norm=Math.hypot(1,pitch),nosing=1/12;
 const local=v=>({u:(v.x-from[0])*dx/length+(-v.z-from[1])*dy/length,
  side:-(v.x-from[0])*dy/length+(-v.z-from[1])*dx/length,z:v.y-elevation});
 const vertices=p=>Array.from({length:p.geometry.attributes.position.count},(_,i)=>local(new THREE.Vector3().fromBufferAttribute(p.geometry.attributes.position,i)));
 const bounds=p=>{const vs=vertices(p);return Object.fromEntries(['u','side','z'].map(k=>[k,[Math.min(...vs.map(v=>v[k])),Math.max(...vs.map(v=>v[k]))]]));};
 const nosingHeight=u=>step+pitch*(u+nosing);
 for(let i=0;i<15;i++){
  const tread=bounds(count('tread')[i]),riser=bounds(count('riser')[i]);
  near(tread.u[0],i*run-nosing);near(tread.u[1],(i+1)*run);near(tread.z[1],step*(i+1));near(tread.z[1]-tread.z[0],1/12);
  near(riser.u[0]-tread.u[0],nosing);near(riser.u[1]-riser.u[0],1/16);
  near(riser.z[0],step*i);near(riser.z[1],tread.z[0]);near(riser.side[1]-riser.side[0],s.width-2/8);
  near(tread.side[1]-tread.side[0],s.width-2/8);
 }
 for(const p of parts){
  assert.ok(vertices(p).every(v=>v.z<=9+1e-5),'closed body ends at upper floor');
  assert.equal(p.kind,p.part==='tread'?'stair_tread':p.part==='underside'?'ceiling':'stair_riser');
  assert.equal(p.role,p.part==='tread'?'floor':p.part==='underside'?'ceiling':'trim');
  p.geometry.computeBoundingBox();const centre=p.geometry.boundingBox.getCenter(new THREE.Vector3());
  for(const t of trianglesOf(p.geometry))assert.ok(t.normal.dot(t.centre.clone().sub(centre))>1e-7,p.part+' faces outward');
  // Each triangle has UV distances in feet, including the slope and prism edges.
  const pos=p.geometry.attributes.position,uv=p.geometry.attributes.uv,ix=p.geometry.index;
  for(let i=0;i<(ix?.count??pos.count);i+=3)for(const [a,b] of [[0,1],[1,2],[2,0]]){
   const ia=ix?ix.getX(i+a):i+a,ib=ix?ix.getX(i+b):i+b;
   const distance=new THREE.Vector3().fromBufferAttribute(pos,ia).distanceTo(new THREE.Vector3().fromBufferAttribute(pos,ib));
   near(Math.hypot(uv.getX(ia)-uv.getX(ib),uv.getY(ia)-uv.getY(ib)),distance);
  }
 }
 for(const p of count('stringer')){
  const b=bounds(p);near(b.side[1]-b.side[0],1/8);near(b.u[0],0);near(b.u[1],length);near(b.z[0],0);
  for(const v of vertices(p)){
   assert.ok(v.z>=-1e-5&&v.u>=-1e-5&&v.u<=length+1e-5,'stringer clipped at foot/head');
   const offset=(v.z-nosingHeight(v.u))/norm;
   assert.ok(Math.abs(offset-2/12)<1e-5||Math.abs(offset+11/12)<1e-5||Math.abs(v.z)<1e-5||Math.abs(v.z-9)<1e-5,'stringer pitch band clipped at both floors');
  }
 }
 const soffit=count('underside')[0],sv=vertices(soffit),under=bounds(soffit);
 near(under.z[0],0);near(under.u[1],length);near(under.z[1],9-1/12);near(under.side[1]-under.side[0],s.width-2/8);
 const floorMeet=((11/12)*norm-step)/pitch-nosing;near(under.u[0],floorMeet);
 for(const v of sv)assert.ok(Math.abs((nosingHeight(v.u)-v.z)/norm-11/12)<.01||Math.abs(v.z)<1e-5||Math.abs(v.u-length)<1e-5,'underside 11 inches square to nosings or floor/head');
 assert.equal(trianglesOf(soffit.geometry).length,4,'only sloped underside and vertical head closure');
 noCoplanarOverlap(parts);
 const holeRay=new THREE.Raycaster(new THREE.Vector3(from[0]+dx*.8,elevation+.05,-from[1]-dy*.8),new THREE.Vector3(0,-1,0));
 assert.equal(holeRay.intersectObjects(parts.map(p=>new THREE.Mesh(p.geometry,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}))),false).length,0,'hollow below underside');
 if(elevation===0&&from[0]===2)console.log('Closed 15-riser flight (no rails): '+JSON.stringify(Object.fromEntries(['tread','riser','stringer','underside'].map(part=>[part,{parts:count(part).length,triangles:count(part).reduce((n,p)=>n+trianglesOf(p.geometry).length,0)}]))));
}
const shortClosed=stairGeometry({...stair,to:[2.7,4],rise_to:.5,risers:1,style:'closed',rail:'none'},0,boxGeometry);
assert.ok(!shortClosed.some(p=>p.part==='underside'),'no empty underside for a sunken-room step');
assert.ok(shortClosed.every(p=>p.geometry.attributes.position.count>0),'every closed part has faces');
for(const s of [
 {...stair,from:[0,0],to:[13/18,0],rise_to:13/24,risers:1},
 {...stair,from:[0,0],to:[(1+2*Math.SQRT2)/6,0],rise_to:(1+2*Math.SQRT2)/6,risers:2},
 {...stair,to:[2.7,4],rise_to:.5,risers:1},
]){
 const parts=stairGeometry({...s,style:'closed',rail:'none'},0,boxGeometry);
 for(const p of parts){
  const pos=p.geometry.attributes.position,uv=p.geometry.attributes.uv,normal=p.geometry.attributes.normal,ix=p.geometry.index;
  p.geometry.computeBoundingBox();const centre=p.geometry.boundingBox.getCenter(new THREE.Vector3());
  for(let i=0;i<normal.count;i++)assert.ok(new THREE.Vector3().fromBufferAttribute(normal,i).length()>.99,'nonzero normal');
  for(const t of trianglesOf(p.geometry)){
   assert.ok(t.vertices[1].clone().sub(t.vertices[0]).cross(t.vertices[2].clone().sub(t.vertices[0])).length()>1e-9,'positive triangle area');
   assert.ok(t.normal.dot(t.centre.clone().sub(centre))>1e-9,p.part+' outward normal');
  }
  for(let i=0;i<(ix?.count??pos.count);i+=3)for(const [a,b] of [[0,1],[1,2],[2,0]]){
   const ia=ix?ix.getX(i+a):i+a,ib=ix?ix.getX(i+b):i+b;
   near(Math.hypot(uv.getX(ia)-uv.getX(ib),uv.getY(ia)-uv.getY(ib)),new THREE.Vector3().fromBufferAttribute(pos,ia).distanceTo(new THREE.Vector3().fromBufferAttribute(pos,ib)));
  }
 }
 noCoplanarOverlap(parts);
}
const closedRails=stairGeometry({...stair,style:'closed',rail:'both'},0,boxGeometry).filter(p=>p.kind==='stair_rail');
const oldRails=legacyStairGeometry({...stair,style:'solid',rail:'both'},0,boxGeometry).filter(p=>p.kind==='stair_rail');
assert.equal(closedRails.length,oldRails.length);
for(let i=0;i<oldRails.length;i++)for(const key of Object.keys(oldRails[i].geometry.attributes))
 assert.deepEqual(closedRails[i].geometry.attributes[key].array,oldRails[i].geometry.attributes[key].array,'rails unchanged');

const open=stairGeometry({...stair,style:'open',rail:'both'},0,boxGeometry);
assert.equal(open.filter(p=>p.part==='tread').length,15);
assert.equal(open.filter(p=>p.part==='stringer').length,2);
assert.equal(open.filter(p=>p.part==='solid'||p.part==='riser').length,0);
assert.equal(open.filter(p=>p.part==='handrail').length,2);
for(const part of open){
 part.geometry.computeBoundingBox();const centre=part.geometry.boundingBox.getCenter(new THREE.Vector3());
 for(const t of trianglesOf(part.geometry))assert.ok(t.normal.dot(t.centre.clone().sub(centre))>0,'closed box faces outward');
}
for(const rail of open.filter(p=>p.part==='handrail')){
 const p=rail.geometry.attributes.position;
 for(let i=0;i<p.count;i++){
  // At every nosing, pitch line = first rise + rise/run * distance.
  const above=(p.getY(i)-(.6+(p.getX(i)-2)*9/12))*12;
  assert.ok(above>=34&&above<=38,`handrail ${above} inches above nosings`);
 }
}
for(const [rail,count] of [['none',0],['left',1],['right',1],['both',2]])
 assert.equal(stairGeometry({...stair,style:'open',rail},0,boxGeometry).filter(p=>p.part==='handrail').length,count);
const outline=square(0,0,30,20);
const b={id:'b',position:[0,0],base:0,levels:[{id:'L1',elevation:0,ceiling:9,outline},{id:'L2',elevation:9,ceiling:9,outline}],
 rooms:[{id:'high',level:'L1',polygon:square(0,0,15,20)},
  {id:'low',level:'L1',polygon:square(15,0,30,20),floor_offset_ft:-1.5,floor_material:{id:'wood_floor',color:'#987654'}},
  {id:'upper',level:'L2',polygon:outline}],
 walls:[{id:'shared',from:[15,0],to:[15,20],thickness:.5,height:9,level:'L1'}],
 openings:[{id:'door',wall:'shared',kind:'door',at:10,width:3,sill:0,head:7}],
 stairs:[{...stair,style:'open',rail:'both'}],roof:{sections:[]},anchors:[],items:[],fixtures:[]};
const plan={buildings:[b],site:{},materials:{}};
const steps=doorwaySteps(b,b.openings[0]);assert.equal(steps.length,3);
for(const s of steps){
 near(s.riser,.5);assert.equal(s.room.id,'low');assert.ok(s.polygon.every(p=>p[0]>=15.25));
 near(Math.max(...s.polygon.map(p=>p[1]))-Math.min(...s.polygon.map(p=>p[1])),3);
 near(Math.max(...s.polygon.map(p=>p[0]))-Math.min(...s.polygon.map(p=>p[0])),11/12);
 checkBoundaryNormals(polygon(s.polygon,s.bottom,s.top),s.polygon,{bottom:s.bottom,top:s.top,label:'door step'});
}
assert.equal(doorwaySteps(b,{...b.openings[0],kind:'window',step_down_ft:1.5}).length,0);
const reversed=structuredClone(b);reversed.walls[0].from=[15,20];reversed.walls[0].to=[15,0];
assert.ok(doorwaySteps(reversed,reversed.openings[0]).every(s=>s.polygon.every(p=>p[0]>=15.25)),'wall direction does not pick the side');
const swapped=structuredClone(b);swapped.rooms[0].floor_offset_ft=-3;
assert.ok(doorwaySteps(swapped,swapped.openings[0]).every(s=>s.polygon.every(p=>p[0]<=14.75)),'left lower room');
const flat=structuredClone(b);flat.rooms[1].floor_offset_ft=0;
assert.equal(doorwaySteps(flat,flat.openings[0]).length,0);
const edited=structuredClone(plan);edited.buildings[0].stairs[0].to=[18,6];edited.buildings[0].stairs[0].width=4;
assert.notDeepEqual(stairHoles(b,b.levels[1]),stairHoles(edited.buildings[0],b.levels[1]));
assert.equal(stairHoles(b,b.levels[0]).length,0);
const highStair={...stair,level:'L2',rise_to:18};
assert.equal(stairHoles({...b,stairs:[highStair]},b.levels[1]).length,0,'starting floor never gets a hole');
const make=async(p,tier='low')=>{const twin=buildTwin(p,input.kit,tier,{editableLevel:'b:L1'});await twin.ready;twin.root.updateMatrixWorld(true);return twin;};
const stackPlan=structuredClone(plan),sb=stackPlan.buildings[0];
sb.walls=[];sb.openings=[];sb.rooms=[{id:'lower',level:'L1',polygon:outline},{id:'upper',level:'L2',polygon:outline},{id:'top',level:'L3',polygon:outline}];
sb.levels.push({...sb.levels[1],id:'L3',elevation:18});
const lowerFlight={...stair,style:'closed',opening:'headroom',rail:'none'};
const upperFlight={...lowerFlight,id:'upperFlight',level:'L2',rise_to:18};
sb.stairs=[lowerFlight,upperFlight];
// The trimmed slab must meet the actual nosing line at a tight 80 inches.
for(const style of ['closed','solid'])for(const risers of [15,18]){
 const flight={...lowerFlight,style,risers};
 const clearance=headClearance({...sb,levels:sb.levels.slice(0,2),stairs:[flight]},flight);
 assert.ok(clearance>=HEADROOM_FT-1e-6,`${style}/${risers}: ${clearance} ft below 80 inches`);
 assert.ok(Math.abs(clearance-HEADROOM_FT)<=1/12,`${style}/${risers}: trim over-cut`);
 console.log(`Headroom ${style}/${risers}: ${clearance} ft (${clearance*12} inches)`);
}
const u0=(9-FLOOR_SLAB_FT-HEADROOM_FT-9/15)/(9/12)-1/12;
near(stairHoles(sb,{elevation:9})[0][0][0],2+u0);
assert.deepEqual(stairOpening(stair,0,{start:0,elevation:9}),stairOpening(stair),'legacy full unchanged');
// Slab clearance ends at the trimmed edge; the closed nosing line includes its tread/nosing offsets.
const nosingOffset=9/15+(9/12)/12;
near(headClearance({...sb,levels:sb.levels.slice(0,2),stairs:[lowerFlight]},lowerFlight),HEADROOM_FT);
assert.equal(headClearance({...sb,levels:[sb.levels[0]],stairs:[lowerFlight]},lowerFlight),Infinity);
const expectedUnder=9-11/12*Math.hypot(1,9/12);
// Full opening removes the limiting slab, leaving the upper flight as the obstruction.
const fullLower={...lowerFlight,opening:'full'};
const sunkenAbove={...sb,levels:sb.levels.slice(0,2),rooms:[{id:'sunken',level:'L2',polygon:outline,floor_offset_ft:-.5}],stairs:[fullLower]};
near(headClearance(sunkenAbove,fullLower),9-.5-FLOOR_SLAB_FT-nosingOffset,'sunken overhead slab lowers clearance');
const flightOnly={...sb,levels:sb.levels.map(l=>({...l,outline:[]})),rooms:[]};
near(headClearance({...flightOnly,stairs:[fullLower,upperFlight]},fullLower),expectedUnder);
near(headClearance(sb,lowerFlight),HEADROOM_FT,'slab remains the limiting clearance of this headroom stack');
near(headClearance({...flightOnly,stairs:[fullLower,{...upperFlight,style:'solid'}]},fullLower),0);
near(headClearance({...flightOnly,stairs:[fullLower,{...upperFlight,style:'open'}]},fullLower),9-.15-nosingOffset);
assert.equal(headClearance({...flightOnly,stairs:[fullLower,{...upperFlight,state:'ghost'}]},fullLower),Infinity);
assert.equal(headClearance({...flightOnly,stairs:[fullLower,{...upperFlight,from:[2,14],to:[14,14]}]},fullLower),Infinity,'nonoverlapping stair is not overhead');
near(headClearance({...sb,levels:sb.levels.slice(0,2),stairs:[fullLower]},fullLower),9-FLOOR_SLAB_FT-nosingOffset,'closed nosing overhang is included');
const oneNosing={...lowerFlight,from:[0,0],to:[13/18,0],rise_to:13/24,risers:1};
near(headClearance({...sb,levels:sb.levels.map(l=>({...l,outline:square(-5,-5,30,20)})),rooms:[],stairs:[oneNosing]},oneNosing),9-FLOOR_SLAB_FT-13/24,'one riser is a line, not an empty polygon');
const rotatedStack=structuredClone(sb),turn=p=>[30+p[0]*Math.cos(.37)-p[1]*Math.sin(.37),-8+p[0]*Math.sin(.37)+p[1]*Math.cos(.37)];
for(const l of rotatedStack.levels){l.outline=l.outline.map(turn);l.elevation+=5;}
for(const r of rotatedStack.rooms)r.polygon=r.polygon.map(turn);
for(const s of rotatedStack.stairs){s.from=turn(s.from);s.to=turn(s.to);s.rise_to+=5;}
near(headClearance(rotatedStack,rotatedStack.stairs[0]),headClearance(sb,lowerFlight),'rotation and elevation preserve clearance');
const stackedTwin=await make(stackPlan);
const stackFloor=stackedTwin.pieces.get('b:upper').filter(o=>o.isMesh&&!o.layers.isEnabled(31)&&o.material.name==='floor');
const floorHit=x=>new THREE.Raycaster(new THREE.Vector3(x*.3048,9.1*.3048,-4*.3048),new THREE.Vector3(0,-1,0),0,.2*.3048).intersectObjects(stackFloor,false).length>0;
assert.ok(floorHit(2.2),'real L2 floor beneath upper foot');assert.ok(!floorHit(2+u0+.2),'trimmed L2 hole past headroom boundary');

// Exercise actual generator material routing, not just kind names on raw parts.
const closedPlan=structuredClone(plan),cb=closedPlan.buildings[0];
cb.stairs=[{...stair,style:'closed',rail:'none'}];
cb.materials={ceiling:{id:'ceiling',color:'#123456'},trim:{id:'trim',color:'#654321'}};
const closedTwin=await make(closedPlan);
const closedMeshes=closedTwin.pieces.get('b:stairs').filter(o=>o.isMesh&&!o.layers.isEnabled(31));
assert.ok(closedMeshes.some(o=>o.material.name==='ceiling'&&o.material.color.getHexString()==='123456'),'underside uses building ceiling');
assert.ok(closedMeshes.some(o=>o.material.name==='trim'&&o.material.color.getHexString()==='654321'),'risers and stringers use trim fallback');
const riserMeshes=closedMeshes.filter(o=>o.userData.snapRanges?.some(r=>r.part==='stair_riser'));
assert.equal(riserMeshes.length,1,'risers and stringers merge into one mesh');
assert.equal(riserMeshes[0].userData.snapRanges.filter(r=>r.part==='stair_riser').length,17,'15 risers and 2 stringers retain snap ranges');
assert.ok(riserMeshes[0].userData.merged);assert.equal(riserMeshes[0].geometry.index,null);
const upperClosedPlan=structuredClone(closedPlan),ub=upperClosedPlan.buildings[0];
ub.levels.push({...ub.levels[1],id:'L3',elevation:18});
ub.rooms.push({id:'top',level:'L3',polygon:outline});
ub.stairs=[{...stair,style:'closed',rail:'none',level:'L2',rise_to:18}];
const upperClosedTwin=await make(upperClosedPlan),ceilingMeshes=[];
upperClosedTwin.groups.levels['b:L2'].traverse(o=>{if(o.isMesh&&o.userData.part==='ceiling')ceilingMeshes.push(o);});
assert.equal(ceilingMeshes.length,1,'L2 underside shares the L2 ceiling bucket');
const ceilingRanges=ceilingMeshes[0].userData.snapRanges;
assert.ok(ceilingRanges.some(r=>r.pieceId==='stairs'),'upper flight underside in ceiling batch');
assert.ok(ceilingRanges.some(r=>r.pieceId!=='stairs'),'room ceiling in same batch');
for(const [t,p] of [[closedTwin,closedPlan],[upperClosedTwin,upperClosedPlan]]){
 const baked=buildAtlas(t.root,p,{room:{density:1,page:512}});assert.ok(baked.key,'closed plan builds an atlas');
 const meshes=t.pieces.get('b:stairs').filter(o=>o.isMesh&&!o.layers.isEnabled(31));
 assert.ok(meshes.length);
 for(const mesh of meshes)for(const name of ['uv3','lmRoom','lmLightPage']){
  const attr=mesh.geometry.attributes[name];assert.ok(attr,`${name} on stair mesh`);
  assert.equal(attr.count,mesh.geometry.attributes.position.count);assert.ok([...attr.array].every(Number.isFinite));
 }
}
cb.stairs[0].materials={stair_riser:{id:'trim',color:'#abcdef'}};
const ownTwin=await make(closedPlan);
assert.ok(ownTwin.pieces.get('b:stairs').some(o=>o.isMesh&&o.material.name==='trim'&&o.material.color.getHexString()==='abcdef'),'stair riser override resolves through kindMat');

const twin=await make(plan);
const drawnSteps=twin.pieces.get('b:door').filter(o=>o.isMesh&&!o.layers.isEnabled(31)&&o.material.name==='floor');
assert.ok(drawnSteps.some(o=>o.material.color.getHexString()==='987654'),'steps use lower room floor material');
const windowPlan=structuredClone(plan);windowPlan.buildings[0].openings[0].kind='window';
const windowTwin=await make(windowPlan);
assert.equal((windowTwin.pieces.get('b:door')||[]).filter(o=>o.isMesh&&!o.layers.isEnabled(31)&&o.material.name==='floor').length,0,'generator draws no window steps');
const key=p=>authoredGeometry(p);
assert.notEqual(key(plan),key(edited));
const headroomOnly=structuredClone(plan);headroomOnly.buildings[0].stairs[0].opening='headroom';
const fullOnly=structuredClone(headroomOnly);fullOnly.buildings[0].stairs[0].opening='full';
for(const [before,after] of [[plan,headroomOnly],[headroomOnly,fullOnly]]){
 assert.notEqual(buildingKey(before,before.buildings[0],input.kit,'low'),buildingKey(after,after.buildings[0],input.kit,'low'),'opening-only edit invalidates building reuse');
 assert.notEqual(key(before),key(after),'opening-only edit invalidates authored bake geometry');
}
const offset=structuredClone(plan);offset.buildings[0].rooms[1].floor_offset_ft=0;
assert.notEqual(key(plan),key(offset));
const atlas=(t,p)=>buildAtlas(t.root,p,{room:{density:1,page:512}}).key;
assert.notEqual(atlas(twin,plan),atlas(await make(edited),edited));
assert.notEqual(atlas(twin,plan),atlas(await make(offset),offset),'room offset that creates doorway steps invalidates actual atlas');
const tierKeys=[];
for(const tier of ['low','medium','high']){
 const t=await make(plan,tier);tierKeys.push(buildAtlas(t.root,plan,{room:{density:1,page:512}}).key);
 const stepMesh=t.pieces.get('b:door').filter(o=>o.isMesh&&!o.layers.isEnabled(31)&&o.material.name==='floor');
 assert.ok(stepMesh.length,'derived steps drawn by generator in every tier');
}
assert.equal(new Set(tierKeys).size,1,'same authored stair/step bake across tiers');
// Test the real generated upper floor via a downward ray, including the edited hole.
for(const [p,x,expected] of [[plan,15.5,true],[edited,15.5,false]]){
 const t=await make(p);const floor=t.pieces.get('b:upper').filter(o=>o.isMesh&&!o.layers.isEnabled(31)&&o.material.name==='floor');
 const ray=new THREE.Raycaster(new THREE.Vector3(x*.3048,12*.3048,-5*.3048),new THREE.Vector3(0,-1,0));
 assert.equal(ray.intersectObjects(floor,false).length>0,expected,'edited stair arrival cuts actual floor');
}
// Auto sides are plan-space geometry, including walls on other storeys.
const rf={id:'railed',level:'L1',from:[0,0],to:[15,0],width:3,rise_to:9,risers:15,style:'closed',rail:'both',
 railing:{look:'wood_spindles',left:'auto',right:'auto',guard:false}};
const rb={levels:[{id:'L1',elevation:0,ceiling:20},{id:'L2',elevation:12,ceiling:9}],openings:[],
 walls:[{id:'left',level:'L1',from:[0,1.5],to:[15,1.5],thickness:.5},
 {id:'right',level:'L1',from:[0,-1.5],to:[7,-1.5],thickness:.5}]};
assert.deepEqual(railingStretches(rb,rf).left,[{u0:0,u1:14,kind:'wall'}]);
const right=railingStretches(rb,rf).right;
assert.deepEqual(right.map(s=>s.kind),['wall','open']);assert.ok(Math.abs(right[0].u1-7)<=.25);
near(right[0].u1,right[1].u0);near(right[1].u1,14);
const wallCases=[
 [{...rb.walls[0],level:'L2'},'open'],
 [{...rb.walls[0],from:[0,1.5],to:[0,15]},'open'],
 [{...rb.walls[0],to:[.75,1.5]},'open'],
 ...['ghost','proposal'].map(state=>[{...rb.walls[0],state},'open']),
 [{...rb.walls[0],kind:'separator'},'open'],
 [{...rb.walls[0],from:[0,3],to:[15,3]},'open'],
 [{...rb.walls[0],height:2},'open'],
 [{...rb.walls[0],from:[15,1.5],to:[0,1.5]},'wall'],
];
for(const [wall,kind] of wallCases)assert.deepEqual(railingStretches({...rb,walls:[wall]},rf).left,[{u0:0,u1:14,kind}]);
const door={id:'door',wall:'left',at:6,width:3,sill:0,head:12};
assert.deepEqual(railingStretches({...rb,openings:[door]},rf).left.map(s=>s.kind),['wall','open','wall']);
assert.deepEqual(railingStretches({...rb,openings:[{...door,state:'ghost'}]},rf).left.map(s=>s.kind),['wall']);
assert.deepEqual(railingStretches({...rb,openings:[{...door,state:'proposal'}]},rf).left.map(s=>s.kind),['wall']);
const doorRuns=[{u0:0,u1:4.375,kind:'wall'},{u0:4.375,u1:7.625,kind:'open'},{u0:7.625,u1:14,kind:'wall'}];
assert.deepEqual(railingStretches({...rb,openings:[door]},rf).left,doorRuns);
assert.deepEqual(railingStretches({...rb,walls:[{...rb.walls[0],from:[15,1.5],to:[0,1.5]}],
 openings:[{...door,at:9}]},rf).left,doorRuns,'reversed wall opening keeps physical stretch bounds');
for(const invalid of [{to:rf.from},{risers:0},{risers:-1}])
 assert.deepEqual(railingStretches(rb,{...rf,...invalid}),{left:[],right:[]});
assert.deepEqual(railingStretches({...rb,openings:[{...door,head:2}]},rf).left.map(s=>s.kind),['wall']);
for(const mode of ['wall','open','none'])assert.deepEqual(railingStretches(rb,{...rf,railing:{...rf.railing,left:mode}}).left,
 mode==='none'?[]:[{u0:0,u1:14,kind:mode}]);
assert.deepEqual(railingStretches(null,rf),{left:[{u0:0,u1:14,kind:'open'}],right:[{u0:0,u1:14,kind:'open'}]});
const upperWall={...rb.walls[0],level:'L2'};
const upperSides=railingStretches({...rb,levels:[rb.levels[0],{...rb.levels[1],elevation:9}],walls:[upperWall]},rf).left;
assert.deepEqual(upperSides.map(s=>s.kind),['open','wall'],'an upper-storey wall counts where it covers rail height');
for(const degrees of [9,11]){
 const radians=degrees*Math.PI/180,wall={...rb.walls[0],to:[15*Math.cos(radians),1.5+15*Math.sin(radians)]};
 const kinds=railingStretches({...rb,walls:[wall]},rf).left.map(s=>s.kind);
 assert.equal(kinds.includes('wall'),degrees===9,'parallel tolerance is ten degrees');
}
// Preserve intervals under arbitrary rotation and level elevation.
const rotatedR=structuredClone(rb),rotateR=p=>[8+p[0]*Math.cos(.7)-p[1]*Math.sin(.7),3+p[0]*Math.sin(.7)+p[1]*Math.cos(.7)];
rotatedR.levels.forEach(l=>l.elevation+=4);rotatedR.walls.forEach(w=>{w.from=rotateR(w.from);w.to=rotateR(w.to);});
assert.deepEqual(railingStretches(rotatedR,{...rf,from:rotateR(rf.from),to:rotateR(rf.to),rise_to:13}),railingStretches(rb,rf));
const rKinds=['stair_rail','stair_baluster','stair_newel','stair_knee_wall'];
const rParts=s=>stairGeometry(s,0,boxGeometry,rb).filter(p=>rKinds.includes(p.kind));
const rVertices=g=>Array.from({length:g.attributes.position.count},(_,i)=>new THREE.Vector3().fromBufferAttribute(g.attributes.position,i));
// Upstairs guards read the opening, walls at guard height and real outside floor.
const gs={...rf,railing:{look:'wood_spindles',left:'open',right:'none',guard:true}};
const gb={levels:[{id:'L1',elevation:0},{id:'L2',elevation:9,ceiling:9,outline:square(-5,-5,20,5)}],
 rooms:[{id:'landing',level:'L2',polygon:square(-5,-5,20,5)}],walls:[],openings:[]};
const edges=guardStretches(gb,gs);
assert.deepEqual(edges.map(e=>[e.edge,e.stretches]),[
 ['left',[{t0:0,t1:15}]],['right',[{t0:0,t1:15}]],['foot',[{t0:0,t1:3}]]]);
assert.deepEqual(guardStretches(gb,{...gs,railing:{...gs.railing,guard:false}}),[]);
assert.deepEqual(guardStretches({...gb,levels:[gb.levels[0]]},gs),[]);
for(const state of ['ghost','proposal'])assert.deepEqual(guardStretches({...gb,levels:[gb.levels[0],{...gb.levels[1],state}]},gs),[]);
const gw={id:'guard-wall',level:'L2',from:[0,1.5],to:[15,1.5],height:9,thickness:.5};
assert.deepEqual(guardStretches({...gb,walls:[gw]},gs)[0].stretches,[]);
const gd={id:'guard-door',wall:gw.id,at:7,width:3,sill:0,head:7};
assert.deepEqual(guardStretches({...gb,walls:[gw],openings:[gd]},gs)[0].stretches,[{t0:5.375,t1:8.625}]);
assert.deepEqual(guardStretches({...gb,walls:[gw],openings:[{...gd,head:2}]},gs)[0].stretches,[]);
assert.deepEqual(guardStretches({...gb,rooms:[{...gb.rooms[0],polygon:square(-5,-5,20,1.5)}]},gs)[0].stretches,[]);
assert.deepEqual(guardStretches({...gb,rooms:[]},gs),edges,'no-room outline fallback');
assert.deepEqual(guardStretches({...gb,rooms:[],levels:[gb.levels[0],{...gb.levels[1],outline:undefined}]},gs).map(e=>e.stretches),[[],[],[]]);
assert.deepEqual(guardStretches({...gb,walls:[{...gw,from:[.5,1.5]}]},gs)[0].stretches,[],'drop short guard runs');
const halfGuard=stairGeometry({...gs,railing:{...gs.railing,left:'none'}},0,boxGeometry,{...gb,walls:[gw],openings:[gd]}).find(p=>p.kind==='stair_newel');
const halfGuardV=rVertices(halfGuard.geometry);
for(const i of [0,72])near(Math.max(...halfGuardV.slice(i,i+36).map(v=>v.z))-Math.min(...halfGuardV.slice(i,i+36).map(v=>v.z)),2.5/12);
// Full/headroom openings, elevated storeys and arbitrary plan rotations use
// the same outward frame. Guard-only geometry cannot sneak over the hole.
for(const opening of ['full','headroom'])for(const angle of [0,.71])for(const base of [0,7])for(const look of ['posts','wood_spindles','metal_spindles','knee_wall']){
 const c=Math.cos(angle),sn=Math.sin(angle),rotate=p=>[5+p[0]*c-p[1]*sn,8+p[0]*sn+p[1]*c];
 const building=structuredClone(gb);building.levels.forEach(l=>{l.elevation+=base;if(l.outline)l.outline=l.outline.map(rotate);});building.rooms.forEach(r=>r.polygon=r.polygon.map(rotate));
 const s={...gs,opening,from:rotate(gs.from),to:rotate(gs.to),rise_to:gs.rise_to+base,railing:{look,left:'none',right:'none',guard:true}};
 const hole=stairOpening({...gs,opening},0,{start:0,elevation:9}),foot=hole[0][0];
 const parts=stairGeometry(s,base,boxGeometry,building).filter(p=>rKinds.includes(p.kind));
 const local=v=>[(v.x-5)*c+(-v.z-8)*sn,-(v.x-5)*sn+(-v.z-8)*c];
 for(const p of parts)for(const v of rVertices(p.geometry)){
  const [x,y]=local(v);assert.ok(!(x>foot+.01&&x<14.99&&y>-1.49&&y<1.49),look+' rotated guard on slab');
  assert.ok(v.y>=base+9-1e-5);assert.ok(Number.isFinite(v.x+v.y+v.z));
 }
 const rail=parts.find(p=>p.kind==='stair_rail');assert.equal(rail.geometry.attributes.position.count,108,'three rails, never a head rail');
 near(Math.max(...rVertices(rail.geometry).map(v=>v.y)),base+12);
}
const guardCosts={};
for(const look of ['posts','wood_spindles','metal_spindles','knee_wall']){
 const only={...gs,railing:{look,left:'none',right:'none',guard:true}};
 const parts=stairGeometry(only,0,boxGeometry,gb).filter(p=>rKinds.includes(p.kind));
 assert.equal(new Set(parts.map(p=>p.kind)).size,parts.length);assert.ok(parts.length<=4);
 for(const p of parts)for(const v of rVertices(p.geometry)){
  assert.ok(v.y>=9-1e-5,'guard rests on upper floor');
  assert.ok(!(v.x>.01&&v.x<14.99&&-v.z>-1.49&&-v.z<1.49),look+' every guard vertex on slab');
 }
 near(Math.max(...rVertices(parts.find(p=>p.kind==='stair_rail').geometry).map(v=>v.y)),12);
 const railFaces=trianglesOf(parts.find(p=>p.kind==='stair_rail').geometry).filter(t=>t.vertices.every(v=>Math.abs(v.y-12)<1e-5));
 for(let i=0;i<railFaces.length;i++)for(let j=i+1;j<railFaces.length;j++)assert.ok(coplanarOverlap(railFaces[i],railFaces[j])<=1e-6,'guard corner rails meet without overlapping top faces');
 const uprightFaces=parts.filter(p=>['stair_baluster','stair_newel'].includes(p.kind)).flatMap(p=>trianglesOf(p.geometry));
 for(let i=0;i<uprightFaces.length;i++)for(let j=i+1;j<uprightFaces.length;j++)
  assert.ok(coplanarOverlap(uprightFaces[i],uprightFaces[j])<=1e-6,look+' guard uprights have no coplanar overlap');
 const newel=parts.find(p=>p.kind==='stair_newel');
 if(newel){assert.equal(newel.geometry.attributes.position.count/72,4,'shared corners counted once');near(Math.max(...rVertices(newel.geometry).map(v=>v.y)),12+4/12);}
 if(['wood_spindles','metal_spindles'].includes(look)){
  const offset=Math.max((look==='wood_spindles'?1.75/12:.5/12)/2+.5/12,2.5/24+.01,5/24+.01);
  const centre=vs=>new THREE.Box3().setFromPoints(vs).getCenter(new THREE.Vector3());
  const onLine=p=>Math.min(Math.abs(p.x+offset),Math.abs(p.z-1.5-offset),Math.abs(p.z+1.5+offset))<=1e-6;
  const newels=rVertices(newel.geometry),centres=[];
  for(let i=0;i<newels.length;i+=72){const p=centre(newels.slice(i,i+36));assert.ok(onLine(p),'newel on shared centreline');centres.push(p);}
  const rail=rVertices(parts.find(p=>p.kind==='stair_rail').geometry);
  for(let i=0;i<rail.length;i+=36)for(const pair of [[18,23],[19,20]]){
   const p=rail[i+pair[0]].clone().add(rail[i+pair[1]]).multiplyScalar(.5);
   assert.ok(onLine(p),'rail on shared centreline');
   assert.ok(centres.some(n=>Math.hypot(n.x-p.x,n.z-p.z)<=1e-6),'rail end/mitre meets newel centre');
  }
  const balusters=rVertices(parts.find(p=>p.kind==='stair_baluster').geometry),stride=look==='wood_spindles'?24:36;
  for(let i=0;i<balusters.length;i+=stride){
   const p=centre(balusters.slice(i,i+stride));assert.ok(onLine(p),'baluster on shared centreline');
   assert.ok(centres.every(n=>Math.hypot(n.x-p.x,n.z-p.z)>=3.5/24+(look==='wood_spindles'?1.75/24:.5/24)-1e-6),'baluster clears actual shifted newel');
  }
 }
 const withFlight=stairGeometry({...gs,railing:{...gs.railing,look}},0,boxGeometry,gb).filter(p=>rKinds.includes(p.kind));
 guardCosts[look]={parts:withFlight.length,triangles:withFlight.reduce((n,p)=>n+trianglesOf(p.geometry).length,0)};
 if(look==='wood_spindles'){
  assert.ok(guardCosts[look].triangles<=1200,'flight plus full guard budget');
  const nv=rVertices(withFlight.find(p=>p.kind==='stair_newel').geometry);
  assert.equal(nv.length/72,6,'bottom, flight head and four guard newels');
  const noGuard=stairGeometry({...gs,railing:{...gs.railing,guard:false}},0,boxGeometry,gb);
  assert.ok(rVertices(noGuard.find(p=>p.kind==='stair_rail').geometry).every(v=>v.x>=5/24-1e-5),'bottom handrail dies into newel centre');
 }
}
console.log('Guard costs, 15-riser closed, one open side, three-edge guard: '+JSON.stringify(guardCosts));
for(const style of ['solid','open','closed'])for(const look of ['wood_spindles','metal_spindles']){
 const s={...gs,style,railing:{...gs.railing,look}};
 const parts=stairGeometry(s,0,boxGeometry,gb);
 const head=rVertices(parts.find(p=>p.kind==='stair_newel').geometry).slice(72,144);
 assert.equal(head.length,72);
 for(const v of head)assert.ok(v.x>=14-1e-6&&v.x<=15+1e-6,'whole head newel footprint over top tread');
 near(Math.min(...head.map(v=>v.y)),9,'head newel rests on top tread');
 const flightRail=rVertices(parts.find(p=>p.kind==='stair_rail').geometry).filter(v=>Math.abs(v.z)<1.5&&v.y>9);
 near(Math.max(...flightRail.map(v=>v.x)),14+5/24,'flight handrail ends at seated head newel centre');
 const noUpper=stairGeometry(s,0,boxGeometry,{...gb,levels:[gb.levels[0]]}).find(p=>p.kind==='stair_newel');
 assert.equal(noUpper.geometry.attributes.position.count,72,'no guard-driven head newel without upper level');
}
// Exercise every look/style at the float cliff and after a plan rotation.
for(const style of ['solid','closed','open'])for(const look of ['posts','wood_spindles','metal_spindles','knee_wall'])
for(const angle of [0,Math.PI/6]){
 const length=12,cos=Math.cos(angle),sin=Math.sin(angle),from=[2,3];
 const s={...rf,style,from,to:[from[0]+length*cos,from[1]+length*sin],
  railing:{look,left:'wall',right:'open'}};
 const local=v=>({u:(v.x-from[0])*cos+(-v.z-from[1])*sin,
  side:-(v.x-from[0])*sin+(-v.z-from[1])*cos,z:v.y});
 const parts=rParts(s),label=`${style}/${look}/${angle}`;
 for(const p of parts){
  assert.ok(Object.values(p.geometry.attributes).every(a=>[...a.array].every(Number.isFinite)),label+' finite attributes');
  for(const v of rVertices(p.geometry).map(local))assert.ok(Math.abs(v.side)<=s.width/2+1e-5,label+' within side lines');
 }
 // Open stringers share the handrail bucket; their vertices are below the rail.
 const rail=rVertices(parts.find(p=>p.kind==='stair_rail').geometry).map(local);
 for(const side of [-1,1])near(Math.max(...rail.filter(v=>Math.sign(v.side)===side).map(v=>v.z-.6-.75*v.u)),3);
 if(look==='posts'){
  const posts=rVertices(parts.find(p=>p.kind==='stair_baluster').geometry).map(local);
  near(Math.min(...posts.slice(-36).map(v=>v.z)),9,'last post stands on top tread');
 }
 if(look==='wood_spindles'||look==='metal_spindles'){
  const nv=rVertices(parts.find(p=>p.kind==='stair_newel').geometry).map(local);
  near(Math.min(...nv.map(v=>v.z)),0,'bottom newel stands on floor');
  assert.ok(nv.every(v=>v.u>=-1e-5),'bottom newel fully over flight');
 }
}
// An open, wall-free legacy flight must keep its key; railing finishes must invalidate it.
const keyPlan={...plan,buildings:[{id:'rail-key',levels:[{id:'L1',elevation:0,ceiling:9}],
 rooms:[],walls:[],openings:[],stairs:[{...rf,style:'open',railing:undefined}]}]},keyB=keyPlan.buildings[0];
for(const role of ['trim','interior_wall']){
 const changedKit=structuredClone(input.kit);changedKit.materials[role]={...changedKit.materials[role],color:'#019283'};
 assert.equal(buildingKey(keyPlan,keyB,input.kit,'low'),buildingKey(keyPlan,keyB,changedKit,'low'),'legacy key omits unused '+role);
 keyB.stairs[0].railing={...rf.railing,look:'wood_spindles'};
 assert.notEqual(buildingKey(keyPlan,keyB,input.kit,'low'),buildingKey(keyPlan,keyB,changedKit,'low'),'railing key reads '+role);
 delete keyB.stairs[0].railing;
}
const costs={};
for(const look of ['posts','wood_spindles','metal_spindles','knee_wall']){
 const s={...rf,railing:{...rf.railing,look,left:'wall',right:'open'}},parts=rParts(s);
 assert.equal(new Set(parts.map(p=>p.kind)).size,parts.length,'one merged part per kind');
 assert.ok(parts.length>=2);assert.ok(parts.length<=3);
 for(const p of parts){
  assert.equal(p.geometry.index,null);assert.deepEqual(Object.keys(p.geometry.attributes).sort(),['normal','position','uv']);
  assert.ok(Object.values(p.geometry.attributes).every(a=>[...a.array].every(Number.isFinite)));
  assert.equal(p.part,{stair_rail:'handrail',stair_baluster:'baluster',stair_newel:'newel',stair_knee_wall:'knee_wall'}[p.kind]);
  assert.equal(p.role,{stair_rail:'porch_ceiling',stair_baluster:'trim',stair_newel:'porch_ceiling',stair_knee_wall:'interior_wall'}[p.kind]);
 }
 const rail=parts.find(p=>p.kind==='stair_rail'),vs=rVertices(rail.geometry);
 assert.ok(vs.every(p=>p.y-(.6+.6*p.x+3)<.01),'rail tops never exceed 36 inches');
 for(const sign of [-1,1])near(Math.max(...vs.filter(p=>Math.sign(-p.z)===sign).map(p=>p.y-.6-.6*p.x)),3);
 const baluster=parts.find(p=>p.kind==='stair_baluster');
 if(baluster){
  assert.ok(rVertices(baluster.geometry).every(p=>Math.abs(p.z)<=1.5-.125+1e-5),'balusters inside closed stringers');
  // One box/cylinder per spindle; all bases actually stand on their own tread.
  const stride=36,vertices=rVertices(baluster.geometry);
  const count=vertices.length/stride;
  if(look!=='posts'){
   assert.equal(count,14*(look==='wood_spindles'?2:3)-1,'one spindle omitted where the floor-supported newel now stands');
   for(let i=0;i<count;i++){
    const piece=vertices.slice(i*stride,(i+1)*stride),u=(Math.min(...piece.map(p=>p.x))+Math.max(...piece.map(p=>p.x)))/2;
    near(Math.min(...piece.map(p=>p.y)),.6*(Math.floor(u)+1));
    assert.ok(piece.every(p=>p.y<=.6+.6*u+3-2.25/12+1e-5));
   }
  }
 }
 const knee=parts.find(p=>p.kind==='stair_knee_wall');
 if(knee){
  assert.equal(trianglesOf(knee.geometry).length,12,'closed six-face knee wall');
  knee.geometry.computeBoundingBox();const centre=knee.geometry.boundingBox.getCenter(new THREE.Vector3());
  for(const t of trianglesOf(knee.geometry))assert.ok(t.normal.dot(t.centre.clone().sub(centre))>1e-7,'knee wall outward');
  const pos=knee.geometry.attributes.position,uv=knee.geometry.attributes.uv;
  for(let i=0;i<pos.count;i+=3)for(const [a,b] of [[0,1],[1,2],[2,0]])near(
   Math.hypot(uv.getX(i+a)-uv.getX(i+b),uv.getY(i+a)-uv.getY(i+b)),
   new THREE.Vector3().fromBufferAttribute(pos,i+a).distanceTo(new THREE.Vector3().fromBufferAttribute(pos,i+b)));
 }
 costs[look]={parts:parts.length,triangles:parts.reduce((n,p)=>n+trianglesOf(p.geometry).length,0),
  kinds:Object.fromEntries(parts.map(p=>[p.kind,trianglesOf(p.geometry).length]))};
 if(look==='wood_spindles')assert.ok(costs[look].triangles<=700,'15-riser wood railing triangle budget');
}
console.log('Railing costs, 15-riser closed, wall/open sides: '+JSON.stringify(costs));
const transition=rParts({...rf,railing:{...rf.railing,left:'open',right:'auto'}}).find(p=>p.kind==='stair_newel');
const nv=rVertices(transition.geometry);
assert.equal(nv.length,144,'full newel and half newel, each with a cap');
const extent=(vs,key)=>Math.max(...vs.map(p=>p[key]))-Math.min(...vs.map(p=>p[key]));
const [fullStem,fullCap,halfStem,halfCap]=[0,36,72,108].map(i=>nv.slice(i,i+36));
near(extent(fullStem,'x'),3.5/12);near(extent(fullStem,'z'),3.5/12);
near(extent(fullCap,'x'),5/12);near(extent(fullCap,'z'),5/12);near(extent(fullCap,'y'),1.5/12);
near(extent(halfStem,'x'),3.5/12);near(extent(halfStem,'z'),2.5/12);
near(Math.max(...fullCap.map(p=>p.y)),.6+3+4/12);
near((Math.min(...halfStem.map(p=>p.x))+Math.max(...halfStem.map(p=>p.x)))/2,right[0].u1);
assert.ok(Math.max(...halfStem.map(p=>p.z))<1.5-1/8-1e-5,'half newel inside stringer inner face');
assert.ok(Math.max(...halfCap.map(p=>p.z))<1.5-1/8-1e-5,'half cap inside stringer inner face');
const halfCentre=(Math.min(...halfStem.map(p=>p.z))+Math.max(...halfStem.map(p=>p.z)))/2;
near(halfCentre,1.5-(1/8+(2.5/12)/2+1/96),'half newel aligns with the rail');
assert.ok(Math.min(...halfCap.map(p=>p.z))<=halfCentre-1.25/12+1e-5,'cap covers full rail width');
const transitions=rParts({...rf,railing:{...rf.railing,left:'open',right:'auto'}}).find(p=>p.kind==='stair_baluster');
const tv=rVertices(transitions.geometry);
for(let i=0;i<tv.length;i+=36){
 const piece=tv.slice(i,i+36),u=(Math.min(...piece.map(p=>p.x))+Math.max(...piece.map(p=>p.x)))/2;
 const newelU=piece[0].z<0?5/24:right[0].u1;
 assert.ok(Math.abs(u-newelU)>=3.5/24+1.75/24-1e-5,'spindle clears newel plus its own half width');
}
// Railing opt-in never changes a closed flight's already-shipped body.
const closedBody=stairGeometry({...rf,railing:undefined,rail:'none'},0,boxGeometry);
const newBody=stairGeometry(rf,0,boxGeometry,rb).filter(p=>!rKinds.includes(p.kind));
assert.equal(closedBody.length,newBody.length);
for(let i=0;i<closedBody.length;i++)for(const key of Object.keys(closedBody[i].geometry.attributes))
 assert.deepEqual(newBody[i].geometry.attributes[key].array,closedBody[i].geometry.attributes[key].array,'closed body attribute bytes');
for(const style of ['solid','open','closed']){
 const parts=rParts({...rf,style});
 assert.equal(new Set(parts.map(p=>p.kind)).size,parts.length,'including open-flight structural rails');
}
// Actual generator must pass wall context and patch dependent stairs.
const rp=structuredClone(plan),rpb=rp.buildings[0];
rpb.walls=[{...rb.walls[0],id:'side',height:20,from:[2,5.5],to:[17,5.5]}];rpb.openings=[];
rpb.stairs=[{...rf,from:[2,4],to:[17,4],railing:{...rf.railing,right:'none'}}];
const rt=await make(rp);
assert.ok(rt.pieces.get('b:railed').some(o=>o.isMesh&&o.userData.snapRanges?.some(r=>r.part==='stair_rail')));
assert.ok(!rt.pieces.get('b:railed').some(o=>o.userData.snapRanges?.some(r=>r.part==='stair_baluster')),'real wall suppresses spindles');
const oldRpb=structuredClone(rpb);oldRpb.walls[0].thickness=.6;
const patch=structurePatch(oldRpb,rpb),callerOwners=[...patch.owners];
const patched=buildStructurePatch(rp,rpb,patch,input.kit,'low');await patched.ready;
assert.ok(patched.structureOwners.has('railed'),'wall patch includes auto stair');
assert.deepEqual([...patch.owners],callerOwners,'caller scope is not mutated');
assert.ok(patched.pieces.get('b:railed')?.some(o=>o.isMesh),'patch builds actual stair meshes');
const childPatch=buildStructurePatch(rp,rpb,{...patch,owners:new Set(['side']),childrenOnly:true},input.kit,'low');await childPatch.ready;
assert.ok(!childPatch.structureOwners.has('railed'),'children-only patch preserves existing stair');
for(const look of ['posts','wood_spindles','metal_spindles','knee_wall']){
 rpb.stairs[0].railing={look,left:'wall',right:'open'};
 const generated=await make(rp),atlas=buildAtlas(generated.root,rp,{room:{density:1,page:512}});
 assert.ok(atlas.key,look+' builds atlas');
 const meshes=generated.pieces.get('b:railed').filter(o=>o.isMesh&&!o.layers.isEnabled(31));assert.ok(meshes.length);
 for(const mesh of meshes)for(const name of ['uv3','lmRoom','lmLightPage']){
  const attr=mesh.geometry.attributes[name];assert.ok(attr,look+' '+name);
  assert.equal(attr.count,mesh.geometry.attributes.position.count);assert.ok([...attr.array].every(Number.isFinite));
 }
}
rpb.materials={trim:{id:'trim',color:'#123456'},porch_ceiling:{id:'porch_ceiling',color:'#234567'},interior_wall:{id:'interior_wall',color:'#345678'}};
for(const look of ['wood_spindles','metal_spindles','knee_wall']){
 rpb.stairs[0].railing={...rf.railing,look,left:'wall',right:'open'};
 const generated=await make(rp),meshes=generated.pieces.get('b:railed').filter(o=>o.isMesh&&!o.layers.isEnabled(31));
 const has=(kind,color)=>meshes.some(o=>o.material.color.getHexString()===color&&o.userData.snapRanges?.some(r=>r.part===kind));
 assert.ok(has('stair_rail','234567'),'real generator resolves rail fallback');
 if(look==='knee_wall')assert.ok(has('stair_knee_wall','345678'),'knee wall uses interior wall');
 else {assert.ok(has('stair_baluster','123456'),'balusters use trim');assert.ok(has('stair_newel','234567'),'newels use porch ceiling');}
 rpb.stairs[0].materials={stair_rail:{id:'trim',color:'#456789'},stair_baluster:{id:'trim',color:'#56789a'},stair_newel:{id:'trim',color:'#6789ab'},stair_knee_wall:{id:'trim',color:'#789abc'}};
 const own=await make(rp),ownMeshes=own.pieces.get('b:railed').filter(o=>o.isMesh&&!o.layers.isEnabled(31));
 for(const kind of look==='knee_wall'?['stair_rail','stair_knee_wall']:['stair_rail','stair_baluster','stair_newel'])
  assert.ok(ownMeshes.some(o=>o.material.color.getHexString()===rpb.stairs[0].materials[kind].color.slice(1)&&o.userData.snapRanges?.some(r=>r.part===kind)),kind+' item material override');
 delete rpb.stairs[0].materials;
}
console.log('Passed: legacy bytes, closed body, headroom and stack, auto railing stretches, four merged looks, spindle bases/counts, normals/UVs, triangle budget, wall context and structure patch');
"""


if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit})
    print(output)
    sys.exit(code or 0)
