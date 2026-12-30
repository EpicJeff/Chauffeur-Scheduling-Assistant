"""Check lower street roofs at taller walls using the baked roof triangles."""
import sys

from twin_neighbourhood_template_gate import DRIVER_SETUP, HORIZONTAL_RAYS, LOWER_ROOF_SIDE, run_template_shards


DRIVER = DRIVER_SETUP + HORIZONTAL_RAYS + LOWER_ROOF_SIDE + r"""
const {typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const {loadKits}=await import(file('static/twin/neighbourhood/kits.js'));
const {kitColours}=await import(file('static/twin/neighbourhood/kit.js'));
const {FASCIA}=await import(file('static/twin/trim_dims.js'));
const {FLOOR_SLAB_FT}=await import(file('static/twin/twin_ceilings.js'));
const {porchRoofEdges}=await import(file('static/twin/porch_beams.js'));
const ft=.3048;
const revisedRoofs={
 contemporary_farmhouse_a:['porch-hip','alley-gable'],
 contemporary_farmhouse_b:['inset-porch-shed','alley-gable'],
 contemporary_farmhouse_c:['front-porch-shed','left-garage-gable','rear-bump-shed'],
 modern_box_a:['porch-shed','alley-shed'],
 modern_box_b:['entry-shed','corner-canopy','rear-shed'],
 split_level_b:['garage-shed','living-hip','living-east-hip','bedroom-gable','rear-gable'],
 split_level_c:['garage-pent','living-hip','right-return-hip'],
 neo_traditional_a:['porch-skirt','garage-wing-roof'],
 neo_traditional_d:['mudroom-hip'],
 suburban_1990s_b:['garage-wall-roof','lower-front'],
 suburban_1990s_c:['rear-wall-saddle'],
 suburban_1990s_d:['left-wing','left-rear-roof','single-roof','garage-skirt'],
 suburban_1990s_e:['garage-roof'],
 suburban_garage_a:['entry-shed','main-hip','upper-cross'],
 suburban_garage_c:['garage-skirt','middle-skirt','right-entry-skirt','back-entry-skirt','right-wing-hip','rear-hip','entry-gable'],
};
// 1990s C's parent roof changed only on the rear facet. Its front dormer
// contact has its own existing upload and cladding probes.
const revisedAt=(body,section,upper)=>revisedRoofs[body.id]?.includes(section.id)||
 body.id==='suburban_1990s_c'&&section.id==='body-main'&&upper.id==='rearupper';

// Existing joints measured at all three depths. Positions are feet from
// the low end of the named roof edge.
const existingJoints={
 craftsman_a:[{joint:'porch-shed / y0',kind:'missing exposed porch fascia',samples:1,max:1,side:'y0',from:11,to:11}],
 suburban_1990s_b:[{joint:'garage-roof / lower-front',kind:'skirt eave above porch roof',samples:10,max:.893,side:'x1',from:.08,to:1.16}],
};
const existingBeamOverruns={
 neo_traditional_d:{'wrap-porch / y0 / 0':.15,'wrap-porch / x1 / 1':.25},
 suburban_1990s_a:{'front-porch / y0 / 0':1.525,'front-porch / y0 / 1':2.225},
 suburban_1990s_e:{'entry-portico / y0 / 0':.25},
 suburban_garage_a:{'entry-porch / y0 / 0':1.725,'entry-porch / y0 / 1':10.675},
};
const templatesWithSharedContacts=new Set([
 'contemporary_farmhouse_a','contemporary_farmhouse_b','contemporary_farmhouse_c','craftsman_a',
 'craftsman_b','craftsman_c','modern_box_a','neo_traditional_a',
 'neo_traditional_c','split_level_b','split_level_c','suburban_1990s_a',
 'suburban_1990s_b','suburban_1990s_d','suburban_1990s_e','suburban_garage_b',
 'suburban_garage_c',
]);

const sidingKinds=new Set(['wall_skin','roof-step','gable-skin']);
function isSiding(hit) {
 const start=hit.object.userData.faceStarts[hit.faceIndex];
 return hit.object.geometry.userData.partRanges.some(r=>start>=r.start&&start<r.start+r.count&&sidingKinds.has(r.kind));
}

// The perpendicular siding ray locates a possible stop. Confirm it along
// the flow direction so a corner beside a sloping roof isn't itself a dam.
function hitsSidingDownhill(body,meshes,skins,contact,point,outward,distance) {
 const {section,height,normal}=contact;
 const grade=Math.hypot(normal.x,normal.z)/normal.y;
 if(grade<=.01)return false;
 const flow=[normal.x,-normal.z].map(v=>v/Math.hypot(normal.x,normal.z));
 const approach=flow.reduce((sum,v,k)=>sum-v*outward[k],0);
 if(approach<=.01)return false;
 const length=distance/approach;
 const base=body.base||0;
 const y=(base+height+.05)*ft;
 const direction=new THREE.Vector3(flow[0],-grade,-flow[1]);
 const ray=new THREE.Raycaster(new THREE.Vector3(point[0]*ft,y,-point[1]*ft),
  direction.clone().normalize(),0,(length+.015)*ft*direction.length());
 const lastY=y-grade*(length+.015)*ft;
 const hits=ray.intersectObjects([...new Set([...skins.at(y),...skins.at(lastY)])],false);
 const hit=hits.find(isSiding);
 if(!hit)return false;
 const run=hit.distance/(ft*direction.length())-.005;
 const near=point.map((v,k)=>v+run*flow[k]);
 const expected=R.sectionHeight(section,...near);
 if(expected===null||Math.abs(expected-height+run*grade)>.014)return false;
 const roof=new THREE.Raycaster(new THREE.Vector3(near[0]*ft,(base+expected+.025)*ft,-near[1]*ft),
  new THREE.Vector3(0,-1,0),0,.04*ft);
 return !!roof.intersectObjects(meshes,false).length;
}

// Follow the retained roof upstream under an overhang. Cover at the wall
// says nothing about whether rain can reach it from farther up the slope.
function rainReaches(body,meshes,skins,contact,point) {
 const {section,normal}=contact;
 const base=body.base||0;
 const rise=[-normal.x/normal.y,normal.z/normal.y];
 const grade=Math.hypot(...rise);
 if(grade<=.01)return false;
 const uphill=rise.map(v=>v/grade);
 const down=new THREE.Raycaster(undefined,new THREE.Vector3(0,-1,0));
 const across=new THREE.Raycaster();
 const [x0,y0,x1,y1]=R.roofBounds(section);
 const limit=Math.hypot(x1-x0,y1-y0);
 let previousHeight=contact.height;
 const covers=new Set();
 for(let distance=0;distance<limit;distance+=.125){
  const at=point.map((v,k)=>v+distance*uphill[k]);
  const height=R.sectionHeight(section,...at);
  if(height===null||Math.abs(height-contact.height-distance*grade)>.012)return false;
  if(distance){
   const z=(base+(height+previousHeight)/2+.015)*ft;
   across.ray.origin.set(at[0]*ft,z,-at[1]*ft);
   across.ray.direction.set(-uphill[0],0,uphill[1]);
   across.far=.125*ft;
   if(across.intersectObjects(skins.at(z),false).some(isSiding))return false;
  }
  // An uphill path that starts under a baked cover ends where the planes
  // cross. Beyond the crossing we would be following a separate catchment.
  for(const other of body.roof.sections){
   if(other===section)continue;
   const cover=R.sectionHeight(other,...at);
   if(cover===null){covers.delete(other);continue;}
   if(cover<=height){
    if(covers.has(other))return false;
    continue;
   }
   if(covers.has(other))continue;
   down.ray.origin.set(at[0]*ft,(base+cover+.025)*ft,-at[1]*ft);
   down.far=.04*ft;
   if(down.intersectObjects(meshes,false).length)covers.add(other);
  }
  down.ray.origin.set(at[0]*ft,(base+height+.025)*ft,-at[1]*ft);
  down.far=.04*ft;
  if(!down.intersectObjects(meshes,false).length)return false;
  down.ray.origin.y=(base+100)*ft;
  down.far=(100-height-.03)*ft;
  if(!down.intersectObjects(meshes,false).length)return true;
  previousHeight=height;
 }
 return false;
}

// Use the baked siding itself for ends without bearing walls. Group faces
// by their vertical plane and outward direction before laying out stations.
function claddingRuns(wallSlots) {
 const runs=new Map();
 for(const geometry of wallSlots){
  const vertices=geometry.attributes.position,index=geometry.index;
  for(const {kind,start,count} of geometry.userData.partRanges){
   if(!sidingKinds.has(kind))continue;
   for(let i=start;i<start+count;i+=3){
    const [a,b,c]=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(vertices,index.getX(i+j)));
    const normal=b.clone().sub(a).cross(c.clone().sub(a)).normalize();
    if(Math.abs(normal.y)>.05||normal.lengthSq()<.5)continue;
    const outward=[normal.x,-normal.z];
    if(Math.abs(outward[0])>.99999)outward.splice(0,2,Math.sign(outward[0]),0);
    if(Math.abs(outward[1])>.99999)outward.splice(0,2,0,Math.sign(outward[1]));
    const along=[-outward[1],outward[0]];
    const d=(a.x*outward[0]-a.z*outward[1])/ft;
    const key=[...outward,d].map(v=>Math.round(v*1000)).join('/');
    const run=runs.get(key)??{outward,along,d,spans:[]};
    runs.set(key,run);
    const stations=[a,b,c].map(v=>(v.x*along[0]-v.z*along[1])/ft);
    run.spans.push([Math.min(...stations),Math.max(...stations)]);
   }
  }
 }
 return [...runs.values()].flatMap(run=>{
  const spans=[];
  for(const span of run.spans.sort((a,b)=>a[0]-b[0])){
   const previous=spans.at(-1);
   if(previous&&span[0]<=previous[1]+.002)previous[1]=Math.max(previous[1],span[1]);
   else spans.push(span);
  }
  return spans.map(([start,end])=>({...run,start,end}));
 });
}

function roofEndFalls(body,meshes,skins,wallSlots) {
 const falls=[],base=body.base||0;
 const down=new THREE.Raycaster(undefined,new THREE.Vector3(0,-1,0));
 const across=new THREE.Raycaster();
 for(const {outward,along,d,start,end} of claddingRuns(wallSlots)){
  const length=end-start;
  if(length<.001)continue;
  const intervals=Math.ceil(length/.25),step=length/intervals;
  const groups=new Map();
  for(let i=0;i<intervals;i++){
   const station=start+(i+.5)*step;
   const border=outward.map((v,k)=>v*d+along[k]*station);
   // Bearing walls, including their mitred ends, have their own probes.
   const withinWall=border.map((v,k)=>v-.015*outward[k]);
   if(body.walls.some(w=>{
    if(w.footprint&&contains(w.footprint,withinWall))return true;
    const tangent=w.to.map((v,k)=>(v-w.from[k])/wallLength(w));
    const alongWall=border.reduce((sum,v,k)=>sum+(v-w.from[k])*tangent[k],0);
    const fromWall=border.reduce((sum,v,k)=>sum+(v-w.from[k])*outward[k],0);
    return Math.abs(tangent[0]*outward[0]+tangent[1]*outward[1])<.01&&
     Math.abs(fromWall)<=(w.footprint?w.thickness/2:0)+.04&&alongWall>=0&&alongWall<=wallLength(w);
   }))continue;
   const point=border.map((v,k)=>v+outward[k]*.038);
   for(const section of body.roof.sections){
    const height=R.sectionHeight(section,...point);
    if(height===null)continue;
    const inner=point.map((v,k)=>v-outward[k]*.015);
    if((R.sectionHeight(section,...inner)??Infinity)>=height-.00015)continue;
    down.ray.origin.set(point[0]*ft,(base+height+.02)*ft,-point[1]*ft);
    down.far=.032*ft;
    const [hit]=down.intersectObjects(meshes,false);
    if(!hit)continue;
    const z=(base+height+.05)*ft;
    across.ray.origin.set(point[0]*ft,z,-point[1]*ft);
    across.ray.direction.set(-outward[0],0,outward[1]);
    across.far=.05*ft;
    const siding=across.intersectObjects(skins.at(z),false).find(isSiding);
    if(!siding)continue;
    const contact={section,height,normal:hit.face.normal};
    if(!hitsSidingDownhill(body,meshes,skins,contact,point,outward,siding.distance/ft)||
     !rainReaches(body,meshes,skins,contact,point))continue;
    if(!groups.has(section.id))groups.set(section.id,[]);
    groups.get(section.id).push(i);
   }
  }
  for(const [section,indices] of groups){
   for(let i=0;i<indices.length;){
    let j=i;
    while(indices[j+1]===indices[j]+1)j++;
    falls.push({section,wall:'roof cladding',side:outward,plane:+d.toFixed(3),
     feet:+((j-i+1)*step).toFixed(4),first:+(start+(indices[i]+.5)*step).toFixed(4),
     last:+(start+(indices[j]+.5)*step).toFixed(4)});
    i=j+1;
   }
  }
 }
 return falls;
}

function wallRoofContacts(body, meshes, skins, wallSlots) {
 const groups=new Map(), rawGroups=new Map(), sills=new Map();
 let checked=0, shared=0;
 const caster=new THREE.Raycaster(undefined,new THREE.Vector3(0,-1,0));
 const base=body.base||0;
 const wallCaster=new THREE.Raycaster();
 const sections=body.roof.sections;
 const hosts=new Map(body.levels.map(l=>[l.id,l]));
 for(const wall of body.walls) {
  const level=body.levels.find(l=>l.id===wall.level);
  const wallRooms=body.rooms.filter(r=>r.level===wall.level&&[wall.from,wall.to]
   .every(p=>r.polygon.some(q=>p.every((v,i)=>v===q[i]))));
  const outline=wallRooms.length===1?wallRooms[0].polygon:level.outline;
  const ceiling=level.elevation+(wall.height??level.ceiling);
  const lower=sections.filter(s=>{
   const host=hosts.get(s.level);
   // The garage and taller living wall can even share the same carrier.
   const adjacent=host.elevation===level.elevation&&s.plate<ceiling;
   return host.elevation<level.elevation||adjacent;
  });
  const length=wallLength(wall), along=wall.to.map((v,i)=>(v-wall.from[i])/length);
  const right=[along[1],-along[0]];
  const offset=(station,distance)=>wall.from.map((v,k)=>v+along[k]*station+right[k]*distance);
  const defaultSide=contains(outline,offset(length/2,.1))?1:0;
  const half=wall.footprint?wall.thickness/2:0;
  const windows=body.openings.filter(o=>o.wall===wall.id&&o.kind==='window');
  const intervals=Math.ceil(length/.25);
  const roofHeights=(roofs,point)=>roofs.flatMap(section=>{
   const height=R.sectionHeight(section,...point);
   return height===null?[]:[{section,height}];
  });
  const bakedContact=(candidates,point,cap=Infinity)=>{
   if(!candidates.length)return null;
   // Start below the upper-storey overhang but above the lower assembly.
   const start=Math.min(cap,Math.max(...candidates.map(c=>c.height))+.02);
   caster.ray.origin.set(point[0]*ft,(start+base)*ft,-point[1]*ft);
   const [hit]=caster.intersectObjects(meshes,false);
   if(!hit)return null;
   const height=hit.point.y/ft-base;
   const owner=candidates.find(c=>Math.abs(c.height-height)<.012);
   return owner?{section:owner.section,height,normal:hit.face.normal}:null;
  };
  function claddingAbove(contact,side,point) {
   const z=(base+contact.height+.05)*ft;
   const sign=side?1:-1;
   wallCaster.ray.origin.set(point[0]*ft,z,-point[1]*ft);
   wallCaster.ray.direction.set(sign*right[0],0,-sign*right[1]);
   wallCaster.far=Math.max(.4,2*half+.06)*ft;
   return wallCaster.intersectObjects(skins.at(z),false).find(isSiding);
  }
  function record(contact,side,i,point,cladding=false) {
   const {section,normal}=contact;
   const outward=right.map(v=>side?-v:v);
   const fall=-(normal.x*outward[0]-normal.z*outward[1])/normal.y;
   if(fall<=.01)return;
   const siding=cladding||claddingAbove(contact,side,point);
   if(!siding)return;
   const key=section.id+' / '+wall.id+' / '+side;
   function add(rows) {
    if(!rows.has(key))rows.set(key,{section:section.id,wall:wall.id,side,step:length/intervals,stations:new Set()});
    rows.get(key).stations.add(i);
   }
   add(rawGroups);
   if(hitsSidingDownhill(body,meshes,skins,contact,point,outward,siding.distance/ft)&&
    rainReaches(body,meshes,skins,contact,point))add(groups);
  }
  // Keep the bearing contacts below upper eaves, and also inspect the
  // roofs from both sides of every wall. A cladding ray above the baked
  // contact sees raised plates and roof ends even above the wall's own top.
  function surveyBothSides(sides,i,alreadySurveyed) {
   for(const [side,point] of sides.entries()){
    const heights=roofHeights(sections,point);
    const candidates=[bakedContact(heights,point)];
    // A higher eave can float above an exposed stretch of a lower roof.
    // Try roofs bearing on this side even if they cross the wall centreline.
    for(const candidate of heights){
     if(candidate.section!==candidates[0]?.section&&inRoofRect(candidate.section,point))
      candidates.push(bakedContact([candidate],point));
    }
    for(const contact of candidates){
     if(!contact||alreadySurveyed.has(`${side}/${contact.section.id}`))continue;
     const siding=claddingAbove(contact,side,point);
     if(!siding)continue;
     if(wall.exterior)checked++;
     else shared++;
     record(contact,side,i,point,siding);
    }
   }
  }
  if(!wall.exterior) {
   // Retain bearing contacts under closed gables, including stations where
   // the cladding ray passes through an opening in the gable above the roof.
   const gables=sections.filter(s=>s.level===wall.level&&!s.porch&&!s.dormer_of).flatMap(s=>{
    const axis=s.ridge==='y'?1:0;
    const from=roofPoint(s,wall.from,true),to=roofPoint(s,wall.to,true);
    if(Math.abs(from[axis]-to[axis])>1e-5)return [];
    return [0,1].flatMap(end=>{
     const key='xy'[axis]+end;
     if(Math.abs(from[axis]-s.rect[axis+2*end])>1e-5||
      !['gable','clip'].includes(R.endKind(s,key))||s.gable_ends?.[key]==='open')return [];
     return [s];
    });
   });
   for(let i=0;i<intervals;i++){
    const station=length*(i+.5)/intervals;
    const sides=[offset(station,half+.03),offset(station,-half-.03)];
    const alreadySurveyed=new Set();
    for(const side of [0,1]){
     const point=sides[side],inside=sides[1-side];
     const carriers=gables.filter(s=>inRoofRect(s,inside)&&!inRoofRect(s,point));
     const approaching=lower.filter(s=>inRoofRect(s,point)&&!inRoofRect(s,inside));
     if(!approaching.length)continue;
     const gableTop=Math.max(...carriers.map(s=>R.sectionHeight(s,...offset(station,0))??-Infinity));
     const top=Math.max(ceiling,gableTop);
     const contact=bakedContact(roofHeights(approaching,point),point,top);
     if(!contact||contact.height>=top-.03)continue;
     if(contact.height>=gableTop-.03&&!claddingAbove(contact,side,point))continue;
     shared++;
     alreadySurveyed.add(`${side}/${contact.section.id}`);
     record(contact,side,i,point);
    }
    surveyBothSides(sides,i,alreadySurveyed);
   }
   continue;
  }
  const sillRoofs=lower.filter(s=>s.level!==level.id);
  // Survey the wall's own storey apart: its main roof can cover a lower roof
  // on another level, and one ray would stop at the upper of the two.
  const surveys=[sillRoofs,lower.filter(s=>s.level===level.id)].filter(g=>g.length);
  for(let i=0;i<intervals;i++) {
   const station=length*(i+.5)/intervals;
   const sides=[offset(station,half+.03),offset(station,-half-.03)];
   // Sill clearance is a separate survey of roofs on the adjoining volumes.
   const atStation=windows.filter(o=>Math.abs(station-o.at)<=o.width/2);
   if(sillRoofs.length&&atStation.length&&!contains(outline,sides[defaultSide])) {
    const contact=bakedContact(roofHeights(sillRoofs,sides[defaultSide]),sides[defaultSide],ceiling);
    if(contact&&(revisedAt(body,contact.section,level)||
     body.id==='neo_traditional_c'&&contact.section.id==='main-gable')) {
     for(const window of atStation) {
      const clearance=level.elevation+window.sill-contact.height;
      if(clearance<1-.01)sills.set(window.id,Math.min(clearance,sills.get(window.id)??Infinity));
     }
    }
   }
   const ambiguous=sides.every(p=>contains(outline,p));
   const alreadySurveyed=new Set();
   for(const roofs of surveys) {
    const side=ambiguous?lowerRoofSide(roofs,sides):defaultSide;
    if(side===null)continue;
    const point=sides[side];
    if(!ambiguous&&contains(outline,point))continue;
    const contact=bakedContact(roofHeights(roofs,point),point,ceiling);
    if(!contact)continue;
    checked++;
    alreadySurveyed.add(`${side}/${contact.section.id}`);
    record(contact,side,i,point);
   }
   surveyBothSides(sides,i,alreadySurveyed);
  }
 }
 return {checked,shared,sills:[...sills],rawFalls:fallRuns(rawGroups),
  falls:[...fallRuns(groups),...roofEndFalls(body,meshes,skins,wallSlots)]};
}

function fallRuns(groups) {
 const falls=[];
 for(const {section,wall,side,step,stations} of groups.values()){
  const indices=[...stations].sort((a,b)=>a-b);
  for(let start=0;start<indices.length;){
   let end=start;
   while(indices[end+1]===indices[end]+1)end++;
   falls.push({section,wall,side,feet:+((end-start+1)*step).toFixed(4),
    first:+((indices[start]+.5)*step).toFixed(4),last:+((indices[end]+.5)*step).toFixed(4)});
   start=end+1;
  }
 }
 return falls;
}

function splitLevelRoofDetails(template, body, skins) {
 const sections=Object.fromEntries(body.roof.sections.map(s=>[s.id,s]));
 const walls=Object.fromEntries(body.walls.map(w=>[w.id,w]));
 const problems=[];
 const check=(ok,description)=>{if(!ok)problems.push(description);};
 if(template.id==='split_level_b'||template.id==='split_level_c') {
  const living=sections['living-hip'];
  const carrier=walls[template.id==='split_level_b'?'garage-w1-1':'living-w9-2'];
  const west=carrier.from[0]-carrier.thickness/2;
  const rake=R.endKind(living,'x0')==='gable'||living.low_side==='y0'&&living.gable_ends?.x0==='closed';
  check(rake&&Math.abs(R.roofBounds(living)[0]-west)<1e-6,
   'living roof terminates at a flush west rake');
  const frontCorner=walls[template.id==='split_level_b'?'upper-left-w1':'upper-w1'].from[1];
  const at=(frontCorner+living.rect[1])/2;
  const top=R.sectionHeight(living,west,at);
  const height=(top+living.plate)/2;
  const origin=new THREE.Vector3((west-.32)*ft,(height+(body.base||0))*ft,-at*ft);
  const hits=new THREE.Raycaster(origin,new THREE.Vector3(1,0,0),0,.43*ft)
   .intersectObjects(skins.at(origin.y),false);
  check(top>living.plate+.1&&hits.length,'cladding closes the projecting west rake');
  if(template.id==='split_level_c') {
   const pent=sections['garage-pent'],westHip=sections['garage-pent-west'];
   const garageEast=walls['garage-w1'].from[0]+walls['garage-w1'].thickness/2;
   const east=R.roofBounds(pent)[2];
   check(pent.low_side==='y0'&&westHip?.low_side==='x0'&&
    pent.gable_ends?.x1==='closed'&&Math.abs(east-garageEast)<1e-6,
    'garage pent keeps the front and west slopes and a flush east rake');
   const y=(pent.rect[1]+carrier.from[1])/2;
   const top=R.sectionHeight(pent,east,y),height=(top+pent.plate)/2;
   const origin=new THREE.Vector3((east+.1)*ft,(height+(body.base||0))*ft,-y*ft);
   const rakeHits=new THREE.Raycaster(origin,new THREE.Vector3(-1,0,0),0,.15*ft)
    .intersectObjects(skins.at(origin.y),false);
   check(top>pent.plate&&rakeHits.length,'garage pent closes above the projecting east wall');
   check(Math.abs(east-carrier.from[0])<=carrier.thickness/2+1e-6&&
    R.sectionHeight(pent,east,carrier.to[1])<body.levels.find(l=>l.id===carrier.level).elevation+carrier.height,
    'garage pent terminates within the taller living wall');
   const side=sections['right-return-hip'];
   check(R.endKind(side,'x0')==='gable'&&R.roofBounds(side)[0]===side.rect[0],
    'return roof terminates against the main roof without a west hip');
   const bounds=R.roofBounds(living);
   const rear=body.openings.filter(o=>o.id.startsWith('derived-left-w2-'));
   check(rear.length&&rear.every(window=>{
    const wall=walls[window.wall],[a,b]=[window.at-window.width/2,window.at+window.width/2];
    return wall.from[0]-a<bounds[0]-1e-6||wall.from[0]-b>bounds[2]+1e-6||wall.from[1]>bounds[3]+1e-6;
   }),'living eave leaves the full derived rear openings clear');
   const upper=sections['bedroom-hip'];
   const peak=Math.max(...R.sectionFaces(living).flatMap(f=>f.polygon.map(p=>R.sectionHeight(living,...p))));
   check(peak<upper.plate-1,'living ridge stays below the bedroom eave');
  }
 }
 if(template.id==='split_level_a') {
  const garage=sections['garage-gable'],arcade=sections['arcade-shed'];
  const leftFace=walls['garage-w3'].from[0]-walls['garage-w3'].thickness/2;
  check(R.roofBounds(garage)[0]>=leftFace-1e-6,'garage left eave ends at the west wall face');
  const join=[R.roofBounds(arcade)[2],arcade.rect[3]];
  check(R.sectionHeight(garage,...join)>R.sectionHeight(arcade,...join)+FASCIA.depthFt,
   'arcade high edge and end trim tuck under the garage slope');
  const centre=sections['loggia-side-gable'],bedroom=sections['bedroom-gable'];
  const wall=walls['left-w1'],outer=wall.from[0]+wall.thickness/2;
  const peak=Math.max(...R.sectionFaces(centre).flatMap(f=>f.polygon.map(p=>R.sectionHeight(centre,...p))));
  check(peak<R.sectionHeight(bedroom,outer,(wall.from[1]+wall.to[1])/2),
   'centre ridge meets the bedroom wall below its eave');
 }
 return problems;
}

function neoTraditionalRoofDetails(body, meshes, cladding, shared) {
 const section=id=>body.roof.sections.find(s=>s.id===id);
 const porch=section('porch-hip'), garage=section('garage-roof');
 const saddle=section('rear-wall-saddle'), main=section('main-gable');
 const front=body.walls.find(w=>w.id==='main-w0');
 const rear=body.walls.find(w=>w.id==='main-w4');
 assert.ok(shared>=Math.ceil(wallLength(rear)/.25),'full shared garage bearing run was surveyed');
 const face=front.from[1]-front.thickness/2;
 const rearFace=rear.from[1]+rear.thickness/2;
 const caster=new THREE.Raycaster(undefined,new THREE.Vector3(0,-1,0));
 function roofAt(x,y,from,distance) {
  caster.ray.origin.set(x*ft,(from+(body.base||0))*ft,-y*ft);
  caster.far=distance*ft;
  const [hit]=caster.intersectObjects(meshes,false);
  return hit?hit.point.y/ft-(body.base||0):null;
 }
 function expectRoof(x,y,height,label) {
  const hit=roofAt(x,y,height+.04,.08);
  assert.ok(hit!==null&&Math.abs(hit-height)<.012,label+' at '+[x,y]);
 }
 assert.equal(porch.pitch,4);
 assert.deepEqual(R.planes(porch).map(p=>p.side).sort(),['x0','x1','y0']);
 assert.ok(R.roofBounds(porch)[3]>=face&&R.roofBounds(porch)[3]<=front.from[1]+front.thickness/2,
  'porch ends inside the wall thickness');
 for(let x=porch.rect[0]+.25;x<porch.rect[2];x+=.5){
  const y=face-.035;
  const height=R.sectionHeight(porch,x,y);
  expectRoof(x,y,height,'porch meets front wall');
  const inside=front.from[1]+front.thickness/2+.04;
  assert.equal(roofAt(x,inside,height+.4,.75),null,'porch skin stays outside occupied space');
 }
 const rake=R.roofBounds(main);
 for(let x=R.roofBounds(porch)[0]+.05;x<porch.rect[2];x+=.25){
  const y=rake[1]+.02;
  assert.ok(R.sectionHeight(main,x,y)-R.sectionHeight(porch,x,y)>.4,'front rake stays above porch');
 }
 for(const [which,lower,y] of [['front',porch,face],['rear',saddle,rearFace+1e-6]]) {
  const windows=body.openings.filter(o=>o.section===main.id&&o.gable===which&&o.kind==='window');
  assert.ok(windows.length,which+' gable window is present');
  for(const window of windows){
   const samples=[window.x-window.width/2,window.x,window.x+window.width/2];
   const ridge=(lower.rect[0]+lower.rect[2])/2;
   if(Math.abs(ridge-window.x)<window.width/2)samples.push(ridge);
   for(const x of samples)assert.ok(R.sectionHeight(lower,x,y)<=main.plate+window.sill-1+1e-6,
    window.id+' has one foot of roof clearance');
  }
 }
 // A saddle eave past the bearing walls hangs under the garage rake as a loose fin.
 const west=body.walls.find(w=>w.id==='garage-w3');
 const east=body.walls.find(w=>w.id==='garage-w1');
 const westFace=west.from[0]-west.thickness/2, eastFace=east.from[0]+east.thickness/2;
 const saddleBounds=R.roofBounds(saddle);
 assert.ok(Math.abs(saddleBounds[1]-rearFace)<1e-6,'saddle meets the outer face of the rear wall');
 assert.ok(saddleBounds[0]>=westFace-1e-6&&saddleBounds[2]<=eastFace+1e-6,'saddle stays inside the garage side walls');
 const rakeMisses=[];
 const rakeLength=wallLength(west), rakeIntervals=Math.ceil(rakeLength/.25);
 const rakeCaster=new THREE.Raycaster(undefined,new THREE.Vector3(0,-1,0));
 const roofAndCladding=[...meshes,...cladding];
 for(let i=0;i<=rakeIntervals;i++){
  const along=Math.max(.01,Math.min(rakeLength-.01,i*rakeLength/rakeIntervals));
  const y=west.from[1]+Math.sign(west.to[1]-west.from[1])*along;
  for(const x of [westFace+.01,(westFace+west.from[0])/2]){
   rakeCaster.ray.origin.set(x*ft,(garage.plate+10+(body.base||0))*ft,-y*ft);
   const [hit]=rakeCaster.intersectObjects(roofAndCladding,false);
   if(!hit||!meshes.includes(hit.object))rakeMisses.push([x,y]);
  }
 }
 // The saddle's ends must cover the tops of both garage side walls too, or a
 // block of siding stands beside the rear wall and dams the saddle's valley.
 assert.ok(Math.abs(saddleBounds[0]-westFace)<1e-6&&Math.abs(saddleBounds[2]-eastFace)<1e-6,
  'saddle ends at the outer faces of both garage side walls');
 const dams=[];
 let damProbes=0;
 for(let y=rearFace+.01;y<rearFace+1;y+=.05)for(let run=.01;run<.5;run+=.04)for(const [x,right] of [[westFace+run,false],[eastFace-run,true]]){
  // Past the seam the garage roof takes over and runs in under the main eave.
  const garageHeight=garage.plate+(y-garage.rect[1])*garage.pitch/12;
  const underEave=right&&garageHeight>saddle.plate+run*saddle.pitch/12;
  rakeCaster.ray.origin.set(x*ft,(main.plate-.05+(body.base||0))*ft,-y*ft);
  const [hit]=rakeCaster.intersectObjects(roofAndCladding,false);
  damProbes++;
  if(!hit||!meshes.includes(hit.object)&&!(underEave&&hit.point.y/ft-(body.base||0)<=garageHeight+.01))dams.push([x,y]);
 }
 assert.ok(damProbes>100,'the strip beside the saddle was probed');
 assert.deepEqual(dams,[],'roof covers the garage side walls beside the saddle');
 assert.deepEqual({flush:Math.abs(R.roofBounds(garage)[0]-westFace)<1e-6,uncovered:rakeMisses.length},
  {flush:true,uncovered:0},'garage left rake reaches and covers the outer wall face');
 assert.equal(garage.ridge,'x');
 assert.equal(R.endKind(garage,'x1'),'gable');
 for(let x=saddle.rect[0]+.3;x<saddle.rect[2]-.25;x+=.5){
  const height=R.sectionHeight(saddle,x,rearFace+.03);
  const seam=garage.rect[1]+(height-garage.plate)*12/garage.pitch;
  for(const dy of [-.025,.025]){
   const y=seam+dy;
   const expected=Math.max(R.sectionHeight(saddle,x,y)??-Infinity,R.sectionHeight(garage,x,y)??-Infinity);
   expectRoof(x,y,expected,'saddle meets garage slope');
  }
 }
}

function garageFrontPlane(body,meshes) {
 const skirt=body.roof.sections.find(s=>s.id==='garage-skirt');
 for(const x of [-.7,-.25,.25,.7].map(v=>skirt.rect[2]+v)) {
  for(const run of [.1,.8]) {
   const y=skirt.rect[1]+run, height=skirt.plate+run*skirt.pitch/12;
   const origin=new THREE.Vector3(x*ft,(height+1+(body.base||0))*ft,-y*ft);
   const [hit]=new THREE.Raycaster(origin,new THREE.Vector3(0,-1,0)).intersectObjects(meshes,false);
   assert.ok(hit&&Math.abs(hit.distance/ft-1)<.005,'continuous shingle plane across both garage bays');
   assert.ok(Math.abs(hit.face.normal.x)<.005,'the hip starts beyond the seam between the bays');
  }
 }
}

function fasciaMeshes(slots, material) {
 return slots.flatMap(g=>{
  const indices=g.userData.partRanges.filter(r=>r.kind==='fascia')
   .flatMap(r=>Array.from(g.index.array.slice(r.start,r.start+r.count)));
  if(!indices.length)return [];
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',g.attributes.position);
  geometry.setIndex(indices);
  return [new THREE.Mesh(geometry,material)];
 });
}

function* bakedParts(slots, kind, base) {
 for(const g of slots)for(const range of g.userData.partRanges.filter(r=>r.kind===kind)) {
  const p=g.attributes.position;
  const points=Array.from(g.index.array.slice(range.start,range.start+range.count),i=>
   [p.getX(i)/ft,-p.getZ(i)/ft,p.getY(i)/ft-base]);
  yield points;
 }
}

function jointProbes(body, roofs, skins, fascia, slots) {
 const cast=(list,[x,y],z,[dx,dy,dz],far)=>new THREE.Raycaster(
  new THREE.Vector3(x*ft,(z+(body.base||0))*ft,-y*ft),new THREE.Vector3(dx,dz,-dy),0,far*ft)
  .intersectObjects(list,false)[0];
 const wallHit=(p,z,dir,far)=>cast(skins.at((z+(body.base||0))*ft),p,z,dir,far);
 const roof=(p,z,far)=>{
  const hit=cast(roofs,p,z,[0,0,-1],far);
  return hit ? hit.point.y/ft-(body.base||0) : null;
 };
 const skinAt=(p,z,far,plane)=>{
  const hits=new THREE.Raycaster(
   new THREE.Vector3(p[0]*ft,(z+(body.base||0))*ft,-p[1]*ft),
   new THREE.Vector3(0,-1,0),0,far*ft).intersectObjects(roofs,false);
  if(!hits.length)return null;
  const height=h=>h.point.y/ft-(body.base||0);
  const first=hits[0],top=height(first);
  // Standing-seam ribs rise 0.08 ft above the metal skin. Require an
  // actual hit on the authored plane below a rib to confirm continuity.
  if(first.object.geometry.userData.slot.id==='standing_seam'&&top>plane+.012&&top<=plane+.10){
   const skin=hits.find(h=>Math.abs(height(h)-plane)<.012);
   if(skin)return height(skin);
  }
  return top;
 };
 const section=id=>body.roof.sections.find(s=>s.id===id);
 const faults=[];
 const note=(joint,kind,value,location)=>{
  const row=faults.find(r=>r.joint===joint&&r.kind===kind);
  if(row){row.samples++;row.max=Math.max(row.max,+value.toFixed(3));if(location)row.locations.push(location);}
  else faults.push({joint,kind,samples:1,max:+value.toFixed(3),...(location&&{locations:[location]})});
 };
 let stations=0, valleyStations=0;
 const exterior=body.walls.filter(w=>w.exterior);
 let halfStations=0, eaveStations=0;
 for(const level of body.levels.filter(l=>l.half)) {
  const lower=body.levels.filter(l=>l.elevation<level.elevation);
  const supporting=lower.filter(l=>l.elevation===Math.max(...lower.map(l=>l.elevation)));
  const under=body.roof.sections.filter(s=>supporting.some(l=>l.id===s.level));
  for(const wall of exterior.filter(w=>w.level===level.id)) {
   const length=wallLength(wall);
   for(let u=.25;u<length-.2;u+=.25) {
    const point=wall.from.map((v,k)=>v+(wall.to[k]-v)*u/length);
    if(supporting.some(l=>contains(l.outline,point)) || exterior.some(w=>
     supporting.some(l=>l.id===w.level)&&w.footprint&&contains(w.footprint,point)))continue;
    const below=under.map(s=>R.sectionHeight(s,...point)).filter(h=>h!==null);
    if(!below.length)continue;
    halfStations++;
    const expected=Math.max(...below), bottom=level.elevation-FLOOR_SLAB_FT;
    if(expected>=bottom-.08)continue;
    const top=roof(point,bottom+.02,bottom-expected+.15);
    if(top===null||top<bottom-.08)note(wall.id,'half-storey overhang above roof',bottom-(top??expected));
   }
  }
 }
 const sections=R.joinedSections(body.roof.sections);
 const base=body.base||0;
 for(const porchRoof of sections.filter(s=>s.porch)) {
  const bounds=R.roofBounds(porchRoof);
  const upper=body.levels.filter(l=>l.elevation>body.levels.find(k=>k.id===porchRoof.level)?.elevation);
  for(const neighbour of sections.filter(s=>s!==porchRoof&&s.level===porchRoof.level)) {
   const other=R.roofBounds(neighbour);
   for(const a of R.planes(porchRoof))for(const b of R.planes(neighbour)) {
    const [dx,dy,d]=a.map((v,i)=>v-b[i]);
    if(Math.hypot(dx,dy)<1e-5)continue;
    const axis=Math.abs(dx)>Math.abs(dy)?0:1, along=1-axis;
    for(let u=Math.max(bounds[along],other[along])+.012;u<Math.min(bounds[along+2],other[along+2])-.006;u+=.035) {
     const p=[0,0];
     p[along]=u;
     p[axis]=-(d+[dx,dy][along]*u)/[dx,dy][axis];
     if(upper.some(l=>l.outline&&contains(l.outline,p)))continue;
     const ha=R.sectionHeight(porchRoof,...p), hb=R.sectionHeight(neighbour,...p);
     if(ha===null||hb===null||Math.abs(ha-hb)>.0001||Math.abs(ha-a[0]*p[0]-a[1]*p[1]-a[2])>.0001)continue;
     if(sections.some(s=>s!==porchRoof&&s!==neighbour&&(R.sectionHeight(s,...p)??-Infinity)>ha+.01))continue;
     for(const offset of [-.025,0,.025]) {
      const sample=[...p];sample[axis]+=offset;
      const expected=Math.max(R.sectionHeight(porchRoof,...sample)??-Infinity,R.sectionHeight(neighbour,...sample)??-Infinity);
      if(!Number.isFinite(expected))continue;
      valleyStations++;
      const top=roof(sample,expected+.07,.13);
      if(top===null||top<expected-.045)
       note(porchRoof.id+' / '+neighbour.id,'valley pinhole',top===null?.06:expected-top);
     }
    }
   }
  }
 }
 const porchRows=porchRoofEdges(body,sections,{fitPosts:true});
 const beams=[...bakedParts(slots,'porch-beam',base)];
 const surveyedEdges=new Set(), beamSurvey=[];
 for(const row of porchRows) {
  const {axis,other,line,edgeLow,edgeHigh,porch}=row;
  const key=porch.id+' / '+row.edgeIndex;
  if(surveyedEdges.has(key))continue;
  surveyedEdges.add(key);
  const posts=(porch.columns||[]).filter(c=>Math.abs(c.at[axis]-line)<.125&&
   c.at[other]>=edgeLow-.5&&c.at[other]<=edgeHigh+.5);
  if(posts.length<2)continue;
  const ends=[Math.min(...posts.map(c=>c.at[other]-c.size/2)),Math.max(...posts.map(c=>c.at[other]+c.size/2))];
  const half=Math.max(...posts.map(c=>c.size/2));
  const spans=beams.filter(points=>points.every(p=>Math.abs(p[axis]-line)<=half+.03)&&
   points.some(p=>p[other]>edgeLow&&p[other]<edgeHigh)).flat();
  if(!spans.length)continue;
  const extent=[Math.min(...spans.map(p=>p[other])),Math.max(...spans.map(p=>p[other]))];
  for(const sign of [-1,1]) {
   const i=sign<0?0:1, overrun=sign*(extent[i]-ends[i]);
   if(overrun<=.04)continue;
   beamSurvey.push({porch:porch.id,side:row.side,end:i,feet:overrun});
   // Ends of an authored post-bearing corner must land on the post. Keep
   // surveying ordinary returns too, including beams terminating at walls.
   const fittedCorner=porchRows.some(r=>r.porch===porch&&r.edgeIndex===row.edgeIndex&&
    (i?r.cornerHigh:r.cornerLow)?.through&&Math.abs((i?r.cornerHigh:r.cornerLow).beamOffset)>.25);
   if(fittedCorner||body.id==='suburban_garage_c')
    note(porch.id+' / '+row.side,'beam end past post face',overrun);
  }
 }
 for(const points of bakedParts(slots,'porch-fascia-extension',base)) {
  for(let i=0;i<points.length;i+=3) {
   const tri=points.slice(i,i+3);
   const axis=Math.abs(tri[0][0]-tri[1][0])+Math.abs(tri[0][0]-tri[2][0])<.001?0:1;
   const owner=porchRows.find(row=>row.axis===axis&&Math.abs(
    R.roofBounds(row.section)[axis+(row.sign>0?2:0)]+row.sign*FASCIA.proudFt-tri[0][axis])<.002);
   if(!owner)continue;
   const along=1-axis, lo=Math.min(...tri.map(p=>p[along])), hi=Math.max(...tri.map(p=>p[along]));
   for(let u=lo+.025;u<hi-.015;u+=.05) {
    const p=tri[0].slice(0,2);
    p[axis]-=owner.sign*(FASCIA.proudFt+.004);
    p[along]=u;
    const h=R.sectionHeight(owner.section,...p);
    if(h===null)continue;
    const top=roof(p,h+.012,.03);
    if(top===null)note(owner.section.id+' / '+owner.side,'porch trim without roof edge',hi-lo);
   }
  }
 }
 for(const s of sections) {
  const bounds=R.roofBounds(s);
  const neighbours=sections.filter(other=>other!==s&&other.level===s.level&&(s.porch||other.porch));
  for(const axis of [0,1])for(const sign of [-1,1]) {
   const side=(axis?'y':'x')+(sign<0?'0':'1');
   if(!R.planes(s).some(p=>p.side===side))continue;
   const along=1-axis, end=bounds[axis+(sign>0?2:0)];
   const point=(u,d)=>axis?[u,end+sign*d]:[end+sign*d,u];
   const inward=axis?[0,-sign,0]:[-sign,0,0];
   for(let u=bounds[along]+.08;u<bounds[along+2]-.06;u+=.12) {
    const inside=point(u,-.02), outside=point(u,.035);
    const edge=R.sectionHeight(s,...inside);
    if(edge===null)continue;
    const covers=neighbours.map(other=>({other,height:R.sectionHeight(other,...outside)}))
     .filter(row=>row.height!==null);
    if(!s.porch&&!covers.length)continue;
    const top=roof(inside,edge+.04,.075);
    if(top===null||Math.abs(top-edge)>.015)continue;
    const board=cast(fascia,outside,edge-FASCIA.depthFt*.67,inward,.075);
    eaveStations++;
    for(const {other,height} of covers) {
     if(s.porch||height>=edge-FASCIA.depthFt-.06)continue;
     const below=roof(outside,height+.04,.075);
     if(below!==null)note(s.id+' / '+other.id,'skirt eave above porch roof',edge-below,{side,along:u-bounds[along]});
    }
    if(!s.porch||board)continue;
    // A flush join replaces the board. A higher overhang can shelter it,
    // but only the other roof's bearing rectangle can bury it.
    if(covers.some(({other,height})=>Math.abs(height-edge)<FASCIA.depthFt+.06 ||
     (height>edge&&outside.every((v,k)=>v>other.rect[k]+.03&&v<other.rect[k+2]-.03))))continue;
    if(exterior.some(w=>w.footprint&&contains(w.footprint,outside)))continue;
    // A ray exactly where two fascia boards meet can fall between their
    // triangles. Both sides still need a physically covered edge.
    if([-.015,.015].every(delta=>cast(fascia,point(u+delta,.035),
     edge-FASCIA.depthFt*.67,inward,.075)))continue;
    note(s.id+' / '+side,'missing exposed porch fascia',1,{side,along:u-bounds[along]});
   }
  }
 }
 for(const wall of exterior) {
  const level=body.levels.find(l=>l.id===wall.level);
  const lower=body.roof.sections.filter(s=>body.levels.some(l=>l.id===s.level&&l.elevation<level.elevation));
  if(!lower.length)continue;
  const length=wallLength(wall), along=wall.to.map((v,i)=>(v-wall.from[i])/length);
  let normal=[along[1],-along[0]];
  if(contains(level.outline,wall.from.map((v,i)=>v+along[i]*length/2+normal[i]*.1)))normal=normal.map(v=>-v);
  const half=wall.footprint?wall.thickness/2:0;
  const backward=[-normal[0],-normal[1],0];
  for(let u=.56;u<length-.55;u+=.12){
   const at=d=>wall.from.map((v,i)=>v+along[i]*u+normal[i]*(half+d));
   if(contains(level.outline,at(.02)))continue;
   const near=at(.02), far=at(.14);
   const pair=lower.flatMap(s=>{
    const a=R.sectionHeight(s,...near),b=R.sectionHeight(s,...far);
    return a===null||b===null?[]:[{s,a,b}];
   }).sort((a,b)=>b.b-a.b)[0];
   if(!pair)continue;
   const {s,a,b}=pair;
   const outer=skinAt(far,b+.055,.075,b);
   if(outer===null||Math.abs(outer-b)>.012)continue;
   // Another roof's authored overlap can replace this skin near a dormer.
   // Check for that surface in the slab-thickness zone before calling a step.
   const inner=skinAt(near,a+.31,.96,a);
   const screened=inner!==null&&inner>a+.05&&body.roof.sections.some(other=>{
    if(lower.includes(other))return false;
    const h=R.sectionHeight(other,...near);
    return h!==null&&Math.abs(h-inner)<.012;
   });
   if(screened)continue;
   stations++;
   const label=s.id+' / '+wall.id;
   if(inner===null||Math.abs(inner-a)>.05)note(label,'roof departure',inner===null?.705:Math.abs(inner-a));
   for(const z of [a+.055,a+.16,level.elevation-.12]){
    if(z<a+.05)continue;
    const hit=wallHit(at(.9),z,backward,.88);
    if(!hit||hit.distance/ft>=.85)continue;
    const point=[hit.point.x/ft,-hit.point.z/ft];
    // A neighbouring wall return or projecting dormer cheek is itself a
    // wall. Its mitre can intersect a ray intended for this facade.
    const hasWall=exterior.some(other=>{
     if(other===wall||!other.footprint)return false;
     const floor=body.levels.find(l=>l.id===other.level);
     return z>=floor.elevation-1e-5&&z<=floor.elevation+(other.height??floor.ceiling??9)+1e-5&&
      [0,.001,-.001].some(nudge=>contains(other.footprint,point.map((v,i)=>v+normal[i]*nudge)));
    });
    if(hasWall)continue;
    const start=hit.object.userData.faceStarts[hit.faceIndex];
    const range=hit.object.geometry.userData.partRanges.find(r=>start>=r.start&&start<r.start+r.count);
    if(['wall_skin','storey_rim','roof-step'].includes(range?.kind)
      && hit.face.normal.dot(new THREE.Vector3(normal[0],0,-normal[1]))>.95)
     note(label,range.kind+' projection',.9-hit.distance/ft,{point,z});
   }
  }
 }

 if(body.id==='neo_traditional_d'){
  const mud=section('mudroom-hip'), wall=body.walls.find(w=>w.id==='upper-w3');
  for(const d of [.1,.2,.3]){
   const p=[wall.from[0]+wall.thickness/2+.03,mud.rect[1]+d];
   const h=R.sectionHeight(mud,...p),top=roof(p,h+2,2.5);
   if(top===null||Math.abs(top-h)>.05)note(mud.id,'separate upper skin',top===null?2.5:Math.abs(top-h));
  }
 }
 if(body.id==='suburban_1990s_d'){
  const wing=section('left-wing'), tower=body.walls.find(w=>w.id==='entryupper-w3');
  const x=tower.from[0]-tower.thickness/2-.08;
  for(const endOffset of [1.4,1.8,2.2,2.6,3,3.4]){
   const p=[x,Math.max(tower.from[1],tower.to[1])-endOffset];
   const h=R.sectionHeight(wing,...p),top=roof(p,h+2,2.5);
   if(top===null||Math.abs(top-h)>.05)note('left-wing / left-rear-roof','tower seam',top===null?2.5:Math.abs(top-h));
  }
 }
 if(body.id==='suburban_garage_c'){
  const garage=section('garage-skirt'), middle=section('middle-skirt');
  const entry=section('entry-gable');
  const ridge=(entry.rect[0]+entry.rect[2])/2;
  const peak=R.sectionHeight(entry,ridge,entry.rect[3]);
  for(const [sign,skirt] of [[-1,middle],[1,section('right-entry-skirt')??middle]]) {
   const front=R.roofBounds(skirt)[1];
   const valleyEnd=skirt.rect[1]+(peak-skirt.plate)*12/skirt.pitch;
   const skirtLine=ridge+sign*.0001;
   const eave=R.sectionHeight(skirt,skirtLine,front);
   for(const clearance of [.05,.12,.2,.5,1,1.35]) {
    const x=ridge+sign*(peak-eave-clearance)*12/entry.pitch;
    if(cast(fascia,[x,front-.12],eave-.1,[0,1,0],.23))
     note(skirt.id,'skirt fascia inside porch valley',clearance);
   }
   const start=Math.max(entry.rect[3],front);
   for(const fraction of [.12,.3,.5,.7,.88]){
    const y=start+fraction*(valleyEnd-start);
    const top=roof([ridge,y],peak+1,3);
    if(top===null||Math.abs(top-peak)>.015)note(entry.id,'ridge ends before valley',top===null?3:Math.abs(top-peak));
    const skirtHeight=R.sectionHeight(skirt,skirtLine,y);
    const offset=(peak-skirtHeight)*12/entry.pitch;
    for(const scale of [.8,1.2]){
     const x=ridge+sign*scale*offset;
     const expected=Math.max(skirtHeight,peak-scale*offset*entry.pitch/12);
     const top=roof([x,y],peak+1,3);
     if(top===null||Math.abs(top-expected)>.015)note(skirt.id,'valley slope',top===null?3:Math.abs(top-expected));
    }
   }
  }
  const right=section('right-wing-hip'), rightEntry=section('right-entry-skirt');
  if(rightEntry)for(const dx of [2,3,4])for(const dy of [.4,1.4,2.4]) {
   const x=right.rect[0]+dx, y=right.rect[1]+dy;
   const h=R.sectionHeight(rightEntry,x,y);
   const expected=Math.max(h,R.sectionHeight(entry,x,y)??-Infinity);
   const top=roof([x,y],expected+1,2);
   if(top===null||Math.abs(R.sectionHeight(right,x,y)-h)>.015||Math.abs(top-expected)>.015)
    note('right-entry-skirt / right-wing-hip','common plane',top===null?2:Math.abs(top-expected));
  }
  if(rightEntry)for(const dx of [-.12,-.04,-.01,0,.01,.04,.12]) {
   const x=rightEntry.rect[2]+dx, y=R.roofBounds(rightEntry)[1];
   const expected=R.sectionHeight(rightEntry,x-dx,y+.01);
   valleyStations++;
   const top=roof([x,y+.01],expected+.03,.065);
   if(top===null||Math.abs(top-expected)>.015)
    note('right-entry-skirt / right-wing-hip','roof gap at the common eave',.035);
   if(!cast(fascia,[x,y-.028],expected-.2,[0,1,0],.055))
    note('right-entry-skirt / right-wing-hip','fascia gap at the common eave',.035);
  }
  for(const d of [1.1,1.5,1.9]){
   const y=garage.rect[1]+d;
   const height=garage.plate+(y-garage.rect[1])*garage.pitch/12;
   for(const x of [middle.rect[0]-.35,middle.rect[0]+.35,middle.rect[0]+6.3]){
    const point=[x,y],top=roof(point,14,5);
    const expected=Math.max(height,R.sectionHeight(entry,...point)??-Infinity);
    if(top===null||Math.abs(top-expected)>.05)
     note('garage-skirt / middle-skirt','common plane',top===null?5:Math.abs(top-expected));
   }
  }
 }
 if(body.id==='suburban_1990s_c'){
  const dormer=section('front-dormer');
  for(const offset of [.08,.16,.26,.4,.65,.9])for(const below of [.55,1.05,1.55]){
   const y=dormer.rect[3]-offset, x=dormer.rect[2]+.25;
   const h=R.sectionHeight(dormer,x,y)-below;
   const hit=wallHit([x+.55,y],h,[-1,0,0],.58);
   if(!hit||Math.abs(hit.distance/ft-.55)>.025)note(dormer.id,'rear cheek slit',hit?Math.abs(hit.distance/ft-.55):.58);
  }
 }
 if(body.id==='neo_traditional_c'){
  const front=body.walls.find(w=>w.id==='main-w0');
  const [x,y]=front.to;
  if(wallHit([x+.12,y-1],8.4,[0,1,0],1.1))
   note(front.id,'wall above right eave',.4);
  const dormer=section('right-dormer'), main=section('main-gable');
  const eave=R.roofBounds(main)[2];
  for(let y=dormer.rect[1]-.8;y<dormer.rect[3]+1;y+=.22) {
   const height=R.sectionHeight(main,eave-.001,y);
   if(!cast(fascia,[eave+.04,y],height-FASCIA.depthFt*.67,[-1,0,0],.075))
    note(main.id,'missing fascia below dormer',1);
  }
  for(const [lo,hi] of [[dormer.rect[2]+.3,main.rect[2]], [main.rect[2],eave-.03]]) {
   if(hi<=lo)note(dormer.id,'no roof strip below dormer',1);
   for(let x=lo;x<hi;x+=.24)for(let y=dormer.rect[1]-.8;y<dormer.rect[3]+1;y+=.22) {
    if(y<=dormer.rect[3]+.75&&y>=dormer.rect[1]-.75&&x<dormer.rect[2]+.78)continue;
    const expected=R.sectionHeight(main,x,y);
    const top=roof([x,y],expected+.025,.065);
    if(top===null||Math.abs(top-expected)>.012)note(dormer.id,'missing roof strip below dormer',.065);
   }
  }
 }
 return {stations,halfStations,eaveStations,valleyStations,beamSurvey,faults};
}

// Count retained top triangles under the occupied footprint separately from
// exposed skin. Avoid the wall's thickness and the baked contact tolerance.
function roofOverlaps(body,meshes) {
 const sections=body.roof.sections.filter(s=>body.levels.some(l=>revisedAt(body,s,l)));
 const overlaps={};
 const levels=new Map(body.levels.map(l=>[l.id,l]));
 const margin=[[.35,0],[-.35,0],[0,.35],[0,-.35]];
 for(const {geometry} of meshes) {
  const {index,attributes:{position}}=geometry;
  for(let i=0;i<index.count;i+=3) {
   const vertices=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(position,index.getX(i+j)));
   if(vertices[1].clone().sub(vertices[0]).cross(vertices[2].clone().sub(vertices[0])).y<=1e-10)continue;
   const centre=vertices[0].clone().add(vertices[1]).add(vertices[2]).divideScalar(3*ft);
   const point=[centre.x,-centre.z],height=centre.y-(body.base||0);
   const section=sections.find(s=>{
    const surface=R.sectionHeight(s,...point);
    return surface!==null&&Math.abs(surface-height)<.002;
   });
   if(!section)continue;
   const upper=body.levels.find(l=>l.elevation>levels.get(section.level).elevation&&revisedAt(body,section,l)&&
    margin.every(offset=>contains(l.outline,point.map((v,k)=>v+offset[k]))));
   if(!upper)continue;
   const row=overlaps[section.id]??={hidden:0,inRoom:0};
   if(height>upper.elevation+.02)row.inRoom++;
   else row.hidden++;
  }
 }
 return overlaps;
}

const {kits,templates:kitTemplates,problems}=await loadKits(url=>JSON.parse(readFileSync(url,'utf8')));
assert.deepEqual(problems,[]);
async function requireBakedFall(plan,section,wall,feet,roofEnd=false) {
 const baked=await bakeType(plan,input.kit,'high');
 const material=new THREE.MeshBasicMaterial();
 const slots=Object.values(baked.source);
 const meshes=slots.filter(g=>g.userData.slot.slot==='roof').map(g=>new THREE.Mesh(g,material));
 const wallSlots=slots.filter(g=>['cladding','walls'].includes(g.userData.slot.slot));
 const skins=horizontalRayMeshes(wallSlots,material);
 try{
  const {falls,rawFalls}=wallRoofContacts(plan.buildings[0],meshes,skins,wallSlots);
  assert.ok(falls.some(f=>f.section===section&&f.wall===wall),
   `rain should reach ${section} / ${wall}: ${JSON.stringify(falls)}`);
  const matching=(roofEnd?falls:rawFalls).filter(f=>f.section===section&&f.wall===wall);
  assert.ok(Math.abs(matching.reduce((sum,f)=>sum+f.feet,0)-feet)<.3,
   `expected about ${feet} ft at ${section} / ${wall}: ${JSON.stringify(matching)}`);
 }finally{skins.dispose();material.dispose();baked.dispose();}
}
if(input.firstShard)await test('a raised plate above a shared wall blocks the lower roof',async()=>{
 // The authored split_level_b junction in isolation, so a later retrace
 // can repair the actual house while this check still exercises the fault.
 const outline=[[-21,-7.55],[7,-7.55],[7,4.45],[21,4.45],[21,19.55],[-21,19.55]];
 const partition={id:'upper-left-w1-1',level:'upper',from:[7,4.45],to:[7,19.55],height:7.25,thickness:.5,
  exterior:false,footprint:[[6.75,4.45],[6.75,19.3],[7.25,19.3],[7.25,4.45]]};
 const roof={level:'upper',kind:'gable',pitch:4,ridge:'y'};
 const body={id:'raised-plate-probe',position:[0,0],rotation:0,base:0,footprint:outline,
  levels:[{id:'upper',elevation:10.25,ceiling:7.25,outline}],walls:[partition],rooms:[],openings:[],roof:{sections:[
   {...roof,id:'bedroom-gable',rect:[-21,-7.55,7,19.55],plate:17.5,overhang:1.5,edges:[{},{overhang_ft:.6},{},{}]},
   {...roof,id:'rear-gable',rect:[7,4.45,21,19.55],plate:19,overhang:1.25,edges:[{},{},{},{overhang_ft:0}]},
  ]}};
 const plan={schema:'chauffeur.twin.plan/2',units:'ft',site:{},materials:{},buildings:[body],
  neighbourhoodType:{id:body.id,own:true}};
 await requireBakedFall(plan,'bedroom-gable','upper-left-w1-1',15.1);
});
let contacts=0,sharedContacts=0,prairieSharedContacts=0,halfStations=0,eaveStations=0,valleyStations=0;
for(const template of input.templates) {
 const [kitId]=[...kitTemplates].find(([,rows])=>rows.some(row=>row.id===template.id));
 const colours=kitColours(kits.get(kitId),template.id);
 const limit=T.axisLimit(template,'y')*template.depth_ft;
 for(const [fit,depth] of [['authored',0],['min',-limit],['max',limit]]) {
  const plan=typePlan({id:template.id,own:true,template,spec:{template:template.id,
   delta:[0,depth],colours,optional:template.optional.map(o=>o.id)}});
  await test(template.id+' '+fit+' lower roofs drain away from taller walls',async()=>{
   const baked=await bakeType(plan,input.kit,'high');
   const material=new THREE.MeshBasicMaterial();
   const slots=Object.values(baked.source);
   const wallSlots=slots.filter(g=>['cladding','walls'].includes(g.userData.slot.slot));
   const skins=horizontalRayMeshes(wallSlots,material);
   try {
    const meshes=slots.filter(g=>g.userData.slot.slot==='roof').map(g=>new THREE.Mesh(g,material));
    const body=plan.buildings[0];
    const {checked,shared,falls,rawFalls,sills}=wallRoofContacts(body,meshes,skins,wallSlots);
    const splitDetails=splitLevelRoofDetails(template,body,skins);
    const overlaps=roofOverlaps(body,meshes);
    contacts+=checked;
    sharedContacts+=shared;
    if(['modern_prairie_a','prairie_a'].includes(template.id))prairieSharedContacts+=shared;
    const triangles=slots.reduce((n,g)=>n+(g.index?.count??g.attributes.position.count)/3,0);
    const fascia=fasciaMeshes(slots,material);
    let joints;
    try {joints=jointProbes(body,meshes,skins,fascia,slots);}
    finally {for(const mesh of fascia)mesh.geometry.dispose();}
    halfStations+=joints.halfStations;
    eaveStations+=joints.eaveStations;
    valleyStations+=joints.valleyStations;
    console.log('DRAINAGE '+JSON.stringify({id:template.id,fit,checked,shared,triangles,draws:slots.length,falls,rawFalls,sills,overlaps,joints,splitDetails}));
    assert.deepEqual(splitDetails,[],'split-level roof details');
    if(template.id==='mid_century_b'){
     const house=body.roof.sections.find(s=>s.id==='house-flat');
     const storage=body.roof.sections.find(s=>s.id==='storage-flat');
     assert.equal(checked,0,'the storage roof is across the stair from the house');
     assert.equal(storage.kind,'flat');
     assert.ok(R.roofBounds(storage)[0]-R.roofBounds(house)[2]>2,'the two roofs keep the side stair gap');
    }else if(template.id!=='craftsman_d')assert.ok(checked>0,'multi-storey template must have visible lower roof contacts');
    if(templatesWithSharedContacts.has(template.id))assert.ok(shared>0,'template must retain shared-wall coverage');
    assert.deepEqual(falls,[],'lower roofs must drain away from taller walls');
    if(template.id==='neo_traditional_c'){
     neoTraditionalRoofDetails(body,meshes,wallSlots.map(g=>new THREE.Mesh(g,material)),shared);
    }
    assert.deepEqual(sills,[],'lower roof must clear upper window sills by 1 ft');
    assert.deepEqual(Object.entries(overlaps).filter(([,row])=>row.inRoom),[],'lower roof crosses upper floor');
    if(template.id==='suburban_1990s_d')garageFrontPlane(body,meshes);
    const pinned=existingJoints[template.id]??[];
    const unexpected=joints.faults.filter(f=>!pinned.some(p=>p.joint===f.joint&&p.kind===f.kind&&
     f.samples<=p.samples&&f.max<=p.max&&f.locations?.length===f.samples&&
     f.locations.every(({side,along})=>side===p.side&&along>=p.from-1e-6&&along<=p.to+1e-6)));
    assert.deepEqual(unexpected,[],'continuous baked roof and wall joints');
    const beamPins=existingBeamOverruns[template.id]??{};
    assert.deepEqual(joints.beamSurvey.filter(({porch,side,end,feet})=>
     feet>(beamPins[porch+' / '+side+' / '+end]??0)+1e-5),[],'no new or larger porch beam overruns');
   }finally{skins.dispose();material.dispose();baked.dispose();}
  });
  if(template.id==='suburban_1990s_b'&&fit==='authored')await test('a closed shed end without a bearing wall blocks rain',async()=>{
   const altered=structuredClone(plan);
   const body=altered.buildings[0];
   body.roof.sections=body.roof.sections.filter(s=>s.id!=='lower-front-return');
   const sections=body.roof.sections;
   sections.find(s=>s.id==='garage-wall-roof').rect[1]+=2.25;
   await requireBakedFall(altered,'garage-roof','roof cladding',2.58,true);
  });
  if(template.id==='suburban_garage_a'&&fit==='authored')await test('a free-standing gable end blocks rain',async()=>{
   const altered=structuredClone(plan);
   const sections=altered.buildings[0].roof.sections;
   sections.find(s=>s.id==='main-hip').pitch=3;
   sections.find(s=>s.id==='upper-cross').rect[3]-=1.5;
   await requireBakedFall(altered,'main-hip','roof cladding',3.47,true);
  });
  if(template.id==='neo_traditional_c'&&fit==='authored')await test('garage roof crossing a shared wall is surveyed',async()=>{
   const altered=structuredClone(plan),body=altered.buildings[0];
   body.roof.sections=body.roof.sections.filter(s=>s.id!=='rear-wall-saddle');
   const garage=body.roof.sections.find(s=>s.id==='garage-roof');
   garage.rect[1]-=1;
   await requireBakedFall(altered,'garage-roof','main-w4',25.1);
  });
 }
}
console.log('SHARD_RESULT '+JSON.stringify({passed,failed,contacts,sharedContacts,prairieSharedContacts,halfStations,eaveStations,valleyStations}));
if(failed)process.exitCode=1;
"""


def main():
    code, reports = run_template_shards(DRIVER, 'DRAINAGE ', 600)
    totals = {key: sum(report[key] for report in reports) for key in
              ('passed', 'failed', 'contacts', 'sharedContacts', 'prairieSharedContacts', 'halfStations', 'eaveStations', 'valleyStations')}
    print(f"{totals['passed']} drainage checks passed; {totals['failed']} failed")
    # Prairie adds three fits per house:121+6; Modern Prairie shared contacts127+128+127=382; Saltbox adds three fits:127+3.
    assert totals['passed'] + totals['failed'] == 130, 'drainage check count'
    assert totals['contacts'] > 0, 'the drainage gate must sample built lower roofs'
    # The full-width split-level rear gable removes 359 contacts. Extending
    # the 1990s B garage-wall roof adds 30 at its new front junction.
    # The cottage's entry rake shares the wall line at four samples per fit.
    assert totals['prairieSharedContacts'] == 382, 'Prairie shared-wall contribution (127+128+127; Prairie A0)'
    # Commit cbe2773b6 stopped building hidden wall panel ends, so 21 contacts on
    # them are no longer counted (6428 at its parent, 6407 at it).
    assert totals['sharedContacts'] - totals['prairieSharedContacts'] == 6407, 'original-roster shared-wall contact count'
    assert totals['halfStations'] > 0 and totals['eaveStations'] > 0, 'the joint gate must sample overhangs and eaves'
    assert totals['valleyStations'] > 0, 'the joint gate must sample intersecting roof planes'
    print('DRAINAGE_TOTALS', totals)
    return code


if __name__ == '__main__':
    sys.exit(main())
