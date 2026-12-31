"""Real buildTwin source bake, exterior filters, ownership and demo timings."""
import json
from concurrent.futures import ThreadPoolExecutor
import sys
from test_twin_neighbourhood_types_js import ROOT, LOADER, fixtures
from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import HORIZONTAL_RAYS, run_wall_shards

SETUP = LOADER + r"""
const THREE=await import('three');
const {buildTwin,buildingKey}=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
globalThis.trackTwin=t=>{
 globalThis.bakedTwin=t;
 t.ready=t.ready.then(()=>{
  const geometries=new Set(),materials=new Set();
  t.root.traverse(o=>{if(o.geometry)geometries.add(o.geometry);for(const m of [].concat(o.material||[]))materials.add(m);});
  for(const m of t.materials.values())materials.add(m);
  const counts={g:0,m:0,geometries:geometries.size,materials:materials.size};
  for(const g of geometries)g.addEventListener('dispose',()=>counts.g++);
  for(const m of materials)m.addEventListener('dispose',()=>counts.m++);
  t.disposeCounts=counts;
  globalThis.abortAfterReady?.abort();
 });
 return t;
};
registerHooks({resolve(spec,ctx,next){
 if(spec==='../twin_generator.js'&&ctx.parentURL.endsWith('/neighbourhood/bake.js'))return {url:'data:text/javascript,'+encodeURIComponent(`export * from '${file('static/twin/twin_generator.js')}';import {buildTwin as build,buildTwinSteps as steps} from '${file('static/twin/twin_generator.js')}';export function buildTwin(...args){return globalThis.trackTwin(build(...args));}export function* buildTwinSteps(...args){let complete=false;try{const twin=yield* steps(...args);complete=true;return globalThis.trackTwin(twin);}finally{if(!complete)globalThis.partialTwinClosed=true;}}`),shortCircuit:true};
 return next(spec,ctx);
}});
const {bakeType,extractExterior,SLOTS}=await import(file('static/twin/neighbourhood/bake.js'));
const kit=input.kit;
const tri=g=>(g?.index?.count||g?.attributes.position.count||0)/3;
const sum=s=>Object.values(s||{}).reduce((n,g)=>n+tri(g),0);
const failures=[];
function verify(check){try{check();}catch(error){failures.push(error.message);}}
function quality(b,label){
 assert.equal(b.lods,undefined,`${label} obsolete LODs removed`);
 assert.equal(b.stats.simplify_ms,0);
 for(const [key,g]of Object.entries(b.source)){
  assert.deepEqual(b.slots[key],g.userData.slot);
  assert.ok(Object.values(SLOTS.high).includes(b.slots[key].slot)||b.slots[key].slot==='walls');
  assert.ok(b.slots[key].id&&b.slots[key].role);
  assert.equal(b.stats.triangles.A[key],tri(g));assert.equal(b.stats.triangles.source[key],tri(g));
 }
}
const slotGeometry=(slots,slot)=>Object.values(slots).find(g=>g.userData.slot.slot===slot);
// A gambrel enclosing a half storey begins at that storey's floor. Its
// exterior skin ends at the roof at the OUTER face, not the wall centreline
// (a steep lower slope makes those heights differ by more than .25 ft).
function halfGambrelTop(sections,level,x,y){
 if(!level.half)return Infinity;
 // Only this half floor's own gambrel limits its skin; a lower neighbouring
 // roof must not hide a hole in this volume's wall.
 return R.heightAt(sections.filter(s=>s.gambrel&&s.level===level.id&&s.plate<=level.elevation+.001),x,y)??Infinity;
}
function porchSlabCloses(ray,ceilings,closesAtHit) {
 return ray.intersectObjects(ceilings,false).some(hit=>hit.distance<=.3&&closesAtHit(hit));
}
function continuity(slots,plan,label,makeRayMeshes=(geometries,material)=>{
 const meshes=geometries.map(g=>new THREE.Mesh(g,material));
 return {at:()=>meshes,dispose(){}};
}){
 const building=plan.buildings[0],ft=.3048;
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=makeRayMeshes(Object.values(slots).filter(g=>['cladding','walls','trim','foundation'].includes(g.userData.slot.slot)),material);
 const roofs=makeRayMeshes(Object.values(slots).filter(g=>g.userData.slot.slot==='roof'),material);
 const roofShell=Object.values(slots).filter(g=>['roof','trim'].includes(g.userData.slot.slot)||
  g.userData.slot.role==='porch_ceiling')
  .map(g=>new THREE.Mesh(g,material));
 const shingles=roofShell.filter(m=>m.geometry.userData.slot.slot==='roof');
 const porchCeilings=roofShell.filter(m=>m.geometry.userData.slot.role==='porch_ceiling');
 const sections=R.tuckedSections(R.mitredSections(R.joinedSections(building.roof.sections)),building.levels,building.roof.sections);
 // Include the middle and both sides of every structural rim, as well as
 // regular 10 cm height samples from the foundation top to the top plate.
 try{for(const level of building.levels){
 const outline=level.outline,sign=Math.sign(outline.reduce((n,a,i)=>{const b=outline[(i+1)%outline.length];return n+a[0]*b[1]-a[1]*b[0];},0));
 for(const wall of building.walls.filter(w=>w.level===level.id&&w.exterior)){
  const edge=wall.id,a=wall.from,b=wall.to,length=Math.hypot(b[0]-a[0],b[1]-a[1]),dx=(b[0]-a[0])/length,dy=(b[1]-a[1])/length;
  // Eight vertical wall piers per edge, distributed over the clear runs.
  // Deliberate door/window apertures are not missing wall skin.
  let runs=[[.1,length-.1]];
  for(const o of building.openings.filter(o=>o.wall===wall.id)){
   const wall=building.walls.find(w=>w.id===o.wall),at=o.at+(wall.from[0]-a[0])*dx+(wall.from[1]-a[1])*dy;
   const lo=at-o.width/2-.15,hi=at+o.width/2+.15;
   runs=runs.flatMap(([a,b])=>[[a,Math.min(b,lo)],[Math.max(a,hi),b]].filter(([a,b])=>b-a>.01));
  }
  const clear=runs.reduce((n,[a,b])=>n+b-a,0);assert.ok(clear>0,`${label} edge ${edge} has clear wall piers`);
  for(let sample=0;sample<8;sample++){
   let distance=clear*(sample+.5)/8,along;
   for(const [a,b]of runs){if(distance<=b-a){along=a+distance;break;}distance-=b-a;}
   const outward=new THREE.Vector3(sign*dy,0,sign*dx),inward=outward.clone().negate();
   const origin=new THREE.Vector3((a[0]+dx*along)*ft,0,-(a[1]+dy*along)*ft).addScaledVector(outward,.3);
   const x=a[0]+dx*along,y=a[1]+dy*along;
   const outerX=x+sign*dy*.25,outerY=y-sign*dx*.25;
   const top=Math.min(level.elevation+wall.height,R.lowestRoofAbove(sections,x,y,level.elevation)??Infinity,halfGambrelTop(sections,level,outerX,outerY)),bottom=level.elevation;
   // World-space vertices are Float32. Keep the plate probe just inside the
   // skin even when baking rounds the authored top down by one float step.
   const plateProbe=Math.min(top*ft,Math.fround(top*ft))-1e-7;
   const heights=[bottom*ft,top*ft-.001,plateProbe,...Array.from({length:Math.ceil((top-bottom)*ft/.1)},(_,i)=>bottom*ft+i*.1+.001),...building.levels.slice(1).flatMap(l=>[l.elevation-.79,l.elevation-.4,l.elevation-.01].map(y=>y*ft))].filter(y=>y>=bottom*ft&&y<=top*ft);
   // A rake wall can run uphill with the roof. The horizontal wall ray then
   // runs parallel to both slab faces and cannot hit either. Check the actual
   // slab thickness at the outer face and still require siding up to its bottom.
   let tangentSlab;
   const closesAtTangentSlab=height=>{
    if(tangentSlab===undefined){
     tangentSlab=null;
     const faceDepth=.3-(wall.footprint?wall.thickness/2*ft:0);
     const plumb=origin.clone().addScaledVector(inward,faceDepth-.02*ft);
     plumb.y=top*ft+.015;
     const hits=new THREE.Raycaster(plumb,new THREE.Vector3(0,-1,0),0,.12).intersectObjects(roofShell,false);
     const upper=hits.find(h=>h.object.geometry.userData.slot.slot==='roof'&&h.face.normal.y>.1&&
      Math.abs(h.point.y-top*ft)<.005&&Math.abs(h.face.normal.dot(inward))<.001);
     if(upper){
      const lower=hits.find(h=>h.point.y<upper.point.y-.01&&upper.point.y-h.point.y<.27*ft&&
       h.face.normal.dot(upper.face.normal)<-.999);
      if(lower){
       const pier=origin.clone();pier.y=lower.point.y-.001;
       const skin=new THREE.Raycaster(pier,inward,0,faceDepth+.025).intersectObjects(meshes.at(pier.y),false);
       if(skin.some(h=>Math.abs(h.distance-faceDepth)<.025))tangentSlab=[lower.point.y,upper.point.y];
      }
     }
    }
    // The baked roof margin moves a sloping top by a few Float32 ulps.
    return tangentSlab&&height>=tangentSlab[0]&&height<=tangentSlab[1]+1e-6;
   };
   const closesAtPorchSlab=ray=>porchSlabCloses(ray,porchCeilings,hit=>{
    const normal=hit.face.normal;
    if(normal.y>=-.1)return false;
    const up=new THREE.Raycaster(hit.point,new THREE.Vector3(0,1,0),0,.27*ft);
    if(!up.intersectObjects(shingles,false).some(h=>h.face.normal.y>.1))return false;
    const wallLine=new THREE.Vector3(x*ft,top*ft+.005,-y*ft);
    const down=new THREE.Raycaster(wallLine,new THREE.Vector3(0,-1,0),0,.010);
    if(!down.intersectObjects(shingles,false).some(h=>h.face.normal.y>.1))return false;
    // The underside can end at the valley seam. Extend the plane of the
    // face we hit to find the slab bottom exactly at the wall line.
    wallLine.y=hit.point.y;
    const underside=hit.point.y-normal.dot(wallLine.sub(hit.point))/normal.y;
    const pier=origin.clone();pier.y=underside-.001;
    const faceDepth=.3-(wall.footprint?wall.thickness/2*ft:0);
    return new THREE.Raycaster(pier,inward,0,faceDepth+.025).intersectObjects(meshes.at(pier.y),false)
     .some(h=>Math.abs(h.distance-faceDepth)<.025);
   });
   for(const height of heights){origin.y=height;const ray=new THREE.Raycaster(origin,inward,0,.3+.5*ft+.05);
    // At intersecting lower roofs the sloped slab occupies the last .25 ft
    // of the contact. Require wall skin below it and a closed shell through it.
    assert.ok(ray.intersectObjects(meshes.at(height),false).length||height>=(top-.25)*ft&&
     (ray.intersectObjects(roofs.at(height),false).length||closesAtTangentSlab(height)||closesAtPorchSlab(ray)),
     `${label} ${level.id} edge ${edge} line ${sample} at ${height.toFixed(4)}m has a wall hole`);
   }
  }
 }}}finally{meshes.dispose();roofs.dispose();material.dispose();}
}
function roofContinuity(slots,plan,label){
 const b=plan.buildings[0],sections=R.tuckedSections(R.mitredSections(R.joinedSections(b.roof.sections)),b.levels,b.roof.sections),ft=.3048;
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide}),meshes=Object.values(slots).filter(g=>g.userData.slot.slot==='roof').map(g=>new THREE.Mesh(g,material));
 try{for(const s of sections)for(let i=1;i<8;i++)for(let j=1;j<8;j++){
  const x=s.rect[0]+(s.rect[2]-s.rect[0])*i/8,y=s.rect[1]+(s.rect[3]-s.rect[1])*j/8,h=R.heightAt(sections,x,y);
  if(h===null)continue;
  const hits=new THREE.Raycaster(new THREE.Vector3(x*ft,(h+2)*ft,-y*ft),new THREE.Vector3(0,-1,0),0,4*ft).intersectObjects(meshes,false);
  assert.ok(hits.length,`${label} roof hole at ${x},${y}`);
  assert.ok(Math.abs(hits[0].point.y/ft-h)<.4,`${label} roof penetrates the joined envelope at ${x},${y}`);
 }}finally{material.dispose();}
}
const release=b=>{
 const counts=new Map();
 for(const s of [b.source])for(const g of Object.values(s||{}))if(!counts.has(g)){
  counts.set(g,0);g.addEventListener('dispose',()=>counts.set(g,counts.get(g)+1));
 }
 b.dispose();b.dispose();
 for(const count of counts.values())assert.equal(count,1,'source disposed exactly once');
};
const checkReleased=()=>{const c=globalThis.bakedTwin.disposeCounts;assert.equal(c.g,c.geometries);assert.equal(c.m,c.materials);assert.ok(globalThis.bakedTwin.root.userData.disposed);};
"""

WALL_RAYS = HORIZONTAL_RAYS + r"""
// Test the baked surfaces, not material names or the generator's unfiltered mesh.
// Integer stations avoid the procedural battens at half-foot stations.
function wallCoverage(source,plan){
 const b=plan.buildings[0],ft=.3048,material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const sections=R.tuckedSections(R.mitredSections(R.joinedSections(b.roof.sections)),b.levels,b.roof.sections);
 const meshes=horizontalRayMeshes(Object.values(source).filter(g=>['cladding','trim','glass','door','garage'].includes(g.userData.slot.slot)),material);
 // A lower cross-gable can reach a higher wall storey. Exclude that storey's
 // real apertures too; otherwise recessed glass is misreported as lost siding.
 const apertures=b.openings.map(o=>{const w=b.walls.find(w=>w.id===o.wall),l=b.levels.find(l=>l.id===w.level),length=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
  return {o,w,l,dx:(w.to[0]-w.from[0])/length,dy:(w.to[1]-w.from[1])/length};});
 let hits=0,total=0,gableHits=0,gableTotal=0;const missing=[];
 try{for(const w of b.walls.filter(w=>w.exterior)){
  const level=b.levels.find(l=>l.id===w.level),outline=level.outline;
  const sign=Math.sign(outline.reduce((n,a,i)=>{const c=outline[(i+1)%outline.length];return n+a[0]*c[1]-a[1]*c[0];},0));
  const length=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]),dx=(w.to[0]-w.from[0])/length,dy=(w.to[1]-w.from[1])/length;
  const outward=new THREE.Vector3(sign*dy,0,sign*dx);
  const rows=[2,5,...(b.levels.length>1?[13]:[])].filter(h=>h>=level.elevation&&h<level.elevation+level.ceiling).map(height=>({height}));
  for(const section of b.roof.sections.filter(s=>s.kind==='gable'&&!s.dormer_of&&!s.porch&&s.level===w.level)){
   const axis=section.ridge==='x'?0:1,r=section.rect;
   if(![r[axis],r[axis+2]].some(end=>Math.abs(w.from[axis]-end)<.3&&Math.abs(w.to[axis]-end)<.3))continue;
   const peak=R.heightAt([section],(r[0]+r[2])/2,(r[1]+r[3])/2);
   rows.push({height:section.plate+(peak-section.plate)/3,gable:section});
  }
  for(const {height,gable} of rows)for(let along=1;along<length;along+=1){
   const x=w.from[0]+dx*along,y=w.from[1]+dy*along;
   if(height>halfGambrelTop(sections,level,x+sign*dy*w.thickness/2,y-sign*dx*w.thickness/2)+.001)continue;
   if(gable&&(R.heightAt([gable],x,y)??-Infinity)<=height+.1)continue;
   if(apertures.some(({o,w,l,dx,dy})=>Math.abs((x-w.from[0])*dy-(y-w.from[1])*dx)<1e-6
    &&Math.abs((x-w.from[0])*dx+(y-w.from[1])*dy-o.at)<o.width/2+1e-6&&height>=l.elevation+o.sill&&height<=l.elevation+o.head))continue;
   const origin=new THREE.Vector3((w.from[0]+dx*along)*ft,height*ft,-(w.from[1]+dy*along)*ft).addScaledVector(outward,3*ft);
   // The outer skin sits half the .5 ft wall out from the centreline, so the
   // first surface must be 2.75 ft away: skins on the inner face (walls built
   // inside out) sit at 3.25 ft and fail here.
   const ray=new THREE.Raycaster(origin,outward.clone().negate(),1.5*ft,4.5*ft),first=ray.intersectObjects(meshes.at(origin.y),false)[0];
   total++;if(gable)gableTotal++;
   if(first&&first.distance<=2.85*ft){hits++;if(gable)gableHits++;}else missing.push(`${w.id}@${along},${height}:${first?(first.distance/ft).toFixed(2):'none'}`);
  }
 }}finally{meshes.dispose();material.dispose();}
 return {hits,total,ratio:hits/total,gableHits,gableTotal,missing:missing.slice(0,8)};
}
"""

WALL_DRIVER = SETUP + WALL_RAYS + r"""
const cases=[];
for(const starter of kits.values())for(const seed of ['wall-0','wall-1','wall-2'])for(const host of ['demo','board_and_batten'])for(const shape of ['rectangle','L']){
 cases.push({starter,seed,host,shape,caseId:[starter.id,seed,host,shape].join('/')});
}
assert.equal(cases.length,312,'wall matrix size');
console.log('WALL_CASES '+JSON.stringify(cases.map(c=>c.caseId)));
for(const [i,{starter,seed,host,shape,caseId}] of cases.entries()){
 if(i%input.shards!==input.shard)continue;
 const type=kitFixtures().find(t=>t.spec.kit===starter.id);
 type.spec=houseFromKit(starter,{width_ft:52,depth_ft:36},seed);
 if(shape==='L'){type.record.outline=[[-26,-18],[26,-18],[26,0],[0,0],[0,18],[-26,18]];type.spec=houseFromKit(starter,type.record.outline,seed);}
 const plan=typePlan(type),hostKit=structuredClone(kit);
 if(shape==='L'){
  assert.equal(plan.buildings[0].levels[0].outline.length,6,'reflex corner retained');
  assert.ok(plan.buildings[0].roof.sections.filter(s=>!s.porch&&!s.dormer_of).length>=2,'map volumes get wall rays');
 }
 if(host==='board_and_batten')hostKit.materials.siding={asset:'board_and_batten',color:'#c3c6c2'};
 let emitted;
 const b=await bakeType(plan,hostKit,'high',{beforeExtract(){
  emitted=[];globalThis.bakedTwin.root.traverse(o=>{
   const ranges=o.userData.snapRanges||o.geometry?.userData.snapRanges||[];
   for(const r of ranges)if(r.kind==='wall')emitted.push({part:r.part,bakePart:r.bakePart,material:o.material?.name,id:o.material?.userData.materialId||o.material?.userData.bakeMaterialId});
  });
 }});
 const parts=Object.values(b.source).map(g=>({slot:g.userData.slot,kinds:[...new Set(g.userData.partRanges.map(r=>r.kind))]}));
 const row={caseId,kit:starter.id,seed,host,shape,...wallCoverage(b.source,plan),triangles:sum(b.source),parts,emitted:[...new Map(emitted.map(r=>[JSON.stringify(r),r])).values()]};
 console.log('WALL_COVERAGE '+JSON.stringify(row));
 verify(()=>assert.equal(row.hits,row.total,`${starter.id}/${seed}/${host}/${shape}: wall coverage ${row.hits}/${row.total}, missing ${row.missing}`));
 const ids=Object.values(b.slots).filter(s=>s.slot==='cladding').map(s=>s.id);
 const building=plan.buildings[0],expected=new Set([building.materials.siding.id,...building.levels.flatMap(l=>l.materials?.cladding_split?[l.materials.cladding_split.material.id]:[])]);
 for(const id of expected)verify(()=>assert.ok(ids.includes(id),`${starter.id}/${seed}/${host}: missing cladding ${id}`));
 if(![type.spec.cladding.lower,type.spec.cladding.upper].includes('board_and_batten'))verify(()=>assert.ok(!parts.some(p=>p.kinds.includes('batten')),`${starter.id}/${seed}/${host}: inherited battens`));
 release(b);
}
console.log('QUALITY_FAILURES '+JSON.stringify([...new Set(failures)]));
assert.deepEqual([...new Set(failures)],[],'wall source quality gates');
"""

DRIVER = SETUP + WALL_RAYS + r"""
// Every high role has an explicit low mapping; unknown/interior roles fail closed.
for(const role of Object.keys(SLOTS.high))assert.ok(Object.values(SLOTS.low).includes(SLOTS.low[role]),role);
const root=new THREE.Group(),mats=[],geos=[];
function box(role,size=1,data={},parent=root){const g=new THREE.BoxGeometry(size,size,size),m=new THREE.MeshStandardMaterial({name:role}),o=new THREE.Mesh(g,m);Object.assign(o.userData,data);parent.add(o);mats.push(m);geos.push(g);return o;}
box('siding').position.x=5;box('roof');box('interior_wall');box('floor');box('ceiling');box('unknown');box('trim',.299);box('trim',.3);
box('siding',1,{kind:'room'});box('siding',1,{kind:'wall',pieceId:'inside'});
box('door',1,{kind:'opening',pieceId:'inside-door',buildingId:'b'});
const yard=new THREE.Group();yard.name='site';root.add(yard);box('siding',1,{},yard);
const instances=new THREE.InstancedMesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial({name:'siding'}),1);root.add(instances);
root.updateMatrixWorld(true);
const plan={buildings:[{id:'b',walls:[{id:'inside',exterior:false}],openings:[{id:'inside-door',wall:'inside'}]}]};
const shell=extractExterior({root},plan,'high');
assert.deepEqual(Object.values(shell).map(g=>g.userData.slot.slot).sort(),['cladding','roof','trim']);
assert.equal(tri(slotGeometry(shell,'cladding')),12);assert.equal(tri(slotGeometry(shell,'trim')),12);assert.ok(slotGeometry(shell,'cladding').attributes.position.array.some(x=>x>4));
for(const g of Object.values(shell)){assert.deepEqual(Object.keys(g.attributes).sort(),['normal','position','uv']);g.dispose();}
box('siding',1,{kind:'floor',part:'floor'}); // Exact siding rim; ordinary slab/finish still drop.
box('interior_wall',1,{kind:'floor',part:'floor'});box('floor',1,{kind:'floor',part:'floor'});
const rimShell=extractExterior({root},plan,'high');assert.equal(tri(slotGeometry(rimShell,'cladding')),24);
assert.deepEqual(Object.values(rimShell).map(g=>g.userData.slot.slot).sort(),['cladding','roof','trim']);
for(const g of Object.values(rimShell))g.dispose();
console.log('ok exterior allowlist, rooms/interior/yard/instances dropped, world transforms, .3m boundary');
// Only structural siding from a wall range escapes the small-part cutoff.
const smallParts=new THREE.Group();
for(const [id,role,kind,bakePart] of [
 ['wall-siding','siding','wall'],
 ['wall-batten','siding','wall','batten'],
 ['trim-detail','trim','opening'],
 ['wall-trim','trim','wall'],
 ['non-wall-siding','siding','roof'],
]){
 const mesh=box(role,.2,{kind,bakePart},smallParts);
 mesh.material.userData.materialId=id;
}
const smallShell=extractExterior({root:smallParts},{},'high');
try{
 assert.deepEqual(Object.values(smallShell).map(g=>g.userData.slot.id),['wall-siding'],
   'only wall siding survives the small-part cutoff');
}finally{
 for(const g of Object.values(smallShell))g.dispose();
 for(const g of geos)g.dispose();for(const m of mats)m.dispose();instances.geometry.dispose();instances.material.dispose();instances.dispose();
}
console.log('ok narrow small wall siding exemption');
// Equal slots with distinct library identities must stay separate.
const idsRoot=new THREE.Group();
for(const id of ['brick','plaster']){const g=new THREE.BoxGeometry(),m=new THREE.MeshBasicMaterial({name:'siding'});m.userData.materialId=id;idsRoot.add(new THREE.Mesh(g,m));}
const ids=extractExterior({root:idsRoot},{},'high');assert.equal(Object.keys(ids).length,2);
assert.deepEqual(Object.values(ids).map(g=>g.userData.slot.id).sort(),['brick','plaster']);
for(const g of Object.values(ids))g.dispose();idsRoot.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
console.log('ok library identities retained within cladding slot');

// Coincident authored and palette colours still require separate geometry.
const porchRoot=new THREE.Group();
for(const bakePart of ['porch-floor','stair:tread','stair:riser','porch-beam','foundation']){
 const material=new THREE.MeshBasicMaterial({name:'patio_concrete'});
 material.userData.materialId='concrete_floor_02';
 const mesh=new THREE.Mesh(new THREE.BoxGeometry(),material);
 Object.assign(mesh.userData,{kind:bakePart.startsWith('stair:')?'porch_stair':'porch',bakePart});
 porchRoot.add(mesh);
}
for(const tier of ['high','low']){
 const pieces=extractExterior({root:porchRoot},{},tier);
 const floor=Object.values(pieces).find(g=>g.userData.slot.naturalFloor);
 if(tier==='high'){
  assert.deepEqual(floor?.userData.partRanges.map(r=>r.kind),['porch-floor','stair:tread','stair:riser']);
  assert.equal(tri(floor),36);
 }else assert.equal(floor,undefined,'low keeps folded wall finish');
 assert.equal(sum(pieces),60);
 for(const g of Object.values(pieces))g.dispose();
}
porchRoot.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});

const accentRoot=new THREE.Group(),traced={neighbourhoodType:{id:'accent'}};
for(const accent of [null,'#363638']){
 const mat=new THREE.MeshBasicMaterial({name:'siding',color:'#363638'});
 mat.userData.materialId='plaster';
 if(accent)mat.userData.neighbourAccent=accent;
 accentRoot.add(new THREE.Mesh(new THREE.BoxGeometry(),mat));
}
const accents=extractExterior({root:accentRoot},traced,'high');
assert.deepEqual(Object.keys(accents),['["cladding","plaster"]','["cladding","plaster","#363638"]']);
assert.equal(accents['["cladding","plaster","#363638"]'].userData.slot.accent,'#363638');
assert.equal(sum(accents),24);
for(const g of Object.values(accents))g.dispose();
accentRoot.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
const plane=new THREE.Mesh(new THREE.PlaneGeometry(1,1),new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
const shoot=depth=>{
 plane.position.z=-depth;plane.updateMatrixWorld();
 const ray=new THREE.Raycaster(new THREE.Vector3(),new THREE.Vector3(0,0,-1),0,.5);
 assert.ok(ray.intersectObject(plane).length,'soffit is within the full horizontal probe');
 return porchSlabCloses(ray,[plane],()=>true);
};
assert.ok(shoot(.299));assert.ok(!shoot(.301),'soffit hit behind the wall line cannot close the wall ray');
plane.geometry.dispose();plane.material.dispose();
console.log('ok accent bake key and wall-line bound on the porch soffit hit');

const photoFinishes={
 modern_box_b:[['cladding','white_plaster_02','#363638'],['cladding','lap_siding_cedar','#bd8a5d'],['porch','lap_siding_cedar','#bd8a5d']],
 craftsman_c:[['cladding','board_and_batten','#44536c']],
 neo_traditional_b:[['cladding','shingle_siding','#c6b76d']],
 suburban_garage_a:[],
 suburban_1990s_a:[],
 suburban_garage_b:[['cladding','stacked_stone_wall','#b4aa94'],['cladding','lap_siding_smooth','#525249']],
 suburban_garage_c:[['cladding','stacked_stone_wall','#8e8779']],
};
const photoParts={
 suburban_garage_a:[['shutter','#71756a']],
 suburban_1990s_a:[['shutter','#191a1c']],
 suburban_garage_b:[['shutter','#302929'],['garage_door','#40332c'],['door','#362a24']],
 suburban_garage_c:['porch-beam','column','door','garage_door'].map(part=>[part,'#795237']),
};
for(const [id,expected] of Object.entries(photoFinishes)){
 const template=JSON.parse(readFileSync(input.root+'/static/twin/neighbourhood/templates/'+id+'.json'));
 const original=JSON.stringify(template);
 const plan=typePlan({id,template,spec:{template:id,delta:[0,0],optional:[],colours:{
  wall:'#e0e0e0',trim:'#eeeeee',door:'#ffffff',roof:'#444444',
 }}});
 assert.equal(JSON.stringify(template),original,'runtime marks only the stretched copy');
 assert.equal(plan.buildings[0].materials.siding.color,'#e0e0e0');
 const woodParts=[],gableFascia=[];
 const baked=await bakeType(plan,kit,'high',{beforeExtract(){
  if(id!=='suburban_garage_c')return;
  globalThis.bakedTwin.root.traverse(o=>{
   const ranges=o.userData.snapRanges||o.geometry?.userData.snapRanges||[o.userData];
   for(const r of ranges){
    const part=r.bakePart||r.part;
    const accent=o.material?.userData.neighbourAccent;
    if(accent==='#795237')woodParts.push({part,pieceId:r.pieceId});
    if(r.pieceId==='entry-gable'&&part==='fascia')gableFascia.push(accent);
   }
  });
 }});
 try{
  const descriptors=Object.values(baked.slots);
  for(const [slot,material,accent] of expected)
   assert.ok(descriptors.some(d=>d.slot===slot&&d.id===material&&d.accent===accent),`${id} ${slot} ${material} ${accent}`);
  for(const [part,accent] of photoParts[id]||[])
   verify(()=>assert.ok(Object.values(baked.source).some(g=>g.userData.slot.accent===accent
    &&g.userData.partRanges.some(r=>r.kind===part)),`${id} ${part} must bake with ${accent}`));
  if(id==='suburban_garage_c'){
   verify(()=>assert.ok(gableFascia.length&&gableFascia.every(accent=>accent===undefined),
    'entry-gable rake and fascia are present and follow lot trim'));
   const posts=new Set(woodParts.filter(r=>r.part==='column').map(r=>r.pieceId));
   verify(()=>assert.equal(posts.size,2,'both entry posts use wood'));
   const bakedWood=new Set(Object.values(baked.source).filter(g=>g.userData.slot.accent==='#795237')
    .flatMap(g=>g.userData.partRanges.map(r=>r.kind)));
   verify(()=>assert.deepEqual([...bakedWood].sort(),['column','door','garage_door','porch-beam'],
    'wood is confined to the beam, posts and doors'));
  }
  if(id==='modern_box_b')assert.ok(descriptors.some(d=>d.slot==='cladding'&&d.id==='white_plaster_02'&&!d.accent));
 }finally{baked.dispose();}
}
assert.deepEqual([...new Set(failures)],[],'traced photo accents');
console.log('ok authored trace accents reach real wall, porch, trim, door and garage bakes');
// Unknown material names do not recover structural wall faces by ownership.
// This also fails closed when an interior face has a library material name.
const semanticRoot=new THREE.Group(),semanticPlan={buildings:[{id:'b',walls:[{id:'outer',exterior:true},{id:'inner',exterior:false}]}]};
for(const [pieceId,kind,part,bakePart]of [['outer','wall','wall','right'],['outer','wall',undefined,'left'],['outer','wall',undefined,'body'],['inner','wall','wall','right'],['outer','room','wall','right'],['outer','wall','ceiling','right'],['outer','yard','wall','right'],['unknown','wall','wall','right']]){
 const g=new THREE.BoxGeometry(),m=new THREE.MeshBasicMaterial({name:'library-brick'});m.userData.materialId='red_brick_03';
 const o=new THREE.Mesh(g,m);o.userData={buildingId:'b',pieceId,kind,part,bakePart};semanticRoot.add(o);
}
const semantic=extractExterior({root:semanticRoot},semanticPlan,'high');
assert.equal(sum(semantic),0,'unknown wall body/side roles stay excluded, including exterior owners');
for(const g of Object.values(semantic))g.dispose();semanticRoot.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
// A raised, unsunken brick foundation uses a library material name. Its street
// role is foundation; that exception must not alter the household allowlist.
{
 const root=new THREE.Group(),m=new THREE.MeshBasicMaterial({name:'library-brick'});
 m.userData.materialId='brick_red';const g=new THREE.BoxGeometry(4,2,4),mesh=new THREE.Mesh(g,m);
 mesh.userData={kind:'foundation',pieceId:'foundation',buildingId:'b'};root.add(mesh);
 const household=extractExterior({root},{buildings:[]},'high');
 assert.equal(sum(household),0,'household exterior bytes remain excluded as before');
 const street=extractExterior({root},{neighbourhoodType:{id:'raised-brick'},buildings:[]},'high');
 assert.equal(sum(street),12,'all twelve structural foundation triangles survive');
 assert.deepEqual(Object.values(street).map(g=>g.userData.slot.slot),['foundation']);
 // A foundation finish that already has a street role keeps its old slot.
 m.name='trim';m.userData.materialId='painted_trim';
 const known=extractExterior({root},{neighbourhoodType:{id:'known-role'},buildings:[]},'high');
 assert.deepEqual(Object.values(known).map(g=>g.userData.slot.slot),['trim']);
 for(const result of [household,street,known])for(const part of Object.values(result))part.dispose();g.dispose();m.dispose();
 console.log('ok raised brick foundation survives only the traced street path');
}
const panes=new THREE.Group();for(const id of ['window','door']){const o=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial({name:'pane'}));o.userData={kind:'opening',pieceId:id};panes.add(o);}
const panesSource=extractExterior({root:panes},{buildings:[{id:'b',openings:[{id:'window',kind:'window'},{id:'door',kind:'door'}]}]},'high');
assert.deepEqual(Object.values(panesSource)[0].userData.partRanges.map(r=>r.openingId),['window',undefined],'only actual windows may glow, never door glazing');
for(const g of Object.values(panesSource))g.dispose();panes.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});


// Count actual owned resources, including unattached materials and retained pick meshes.
const fixture=input.fixtures.plan,types=houseTypes(fixture.records,{kits,mix,tier:'low',seed:39}).types;
const p=typePlan(types[0]),t=buildTwin(p,kit,'high',{viewing:true});await t.ready;
const ordinary=structuredClone(p);delete ordinary.neighbourhoodType;
assert.notEqual(buildingKey(p,p.buildings[0],kit,'high',{}),buildingKey(ordinary,ordinary.buildings[0],kit,'high',{}),'roof contact participates in building reuse');
let gDisposed=0,mDisposed=0;const gs=new Set(),ms=new Set();
const collect=o=>{if(o.geometry)gs.add(o.geometry);for(const m of [].concat(o.material||[]))ms.add(m);};
t.root.traverse(collect);for(const m of t.materials.values())ms.add(m);
for(const e of t.buildings.values()){for(const m of e.model.materials.values())ms.add(m);for(const objects of e.model.pieces.values())for(const o of objects)o.traverse(collect);}
for(const g of gs)g.addEventListener('dispose',()=>gDisposed++);for(const m of ms)m.addEventListener('dispose',()=>mDisposed++);
// The exported disposal path is also used in bakeType's finally block.
const {disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));disposeBuiltTwin(t);
assert.equal(gDisposed,gs.size);assert.equal(mDisposed,ms.size);disposeBuiltTwin(t);assert.equal(gDisposed,gs.size);assert.equal(mDisposed,ms.size);
console.log('ok built twin disposed exactly once',gs.size,'geometries',ms.size,'materials');
const measurements=[];

{
 const type=kitFixtures()[0],spec=type.spec;
 spec.parts=[{...spec.parts[0],rect:[-24,-16,24,16],floor_ft:2,storeys:1}];
 spec.garage=null;spec.chimney=null;spec.dormers=null;spec.porch={kind:'stoop',depth_ft:4};
 const plan=typePlan(type);
 assert.ok(plan.buildings[0].porches[0].stairs.length,'the fixture has porch steps');
 for(const tier of ['high','low']){
  const baked=await bakeType(plan,kit,tier);
  try{
   const surfaces=Object.values(baked.source).filter(g=>g.userData.slot.naturalFloor);
   const kinds=surfaces.flatMap(g=>g.userData.partRanges.map(r=>r.kind));
   if(tier==='high'){
    assert.ok(kinds.includes('porch-floor'),'porch slab uses its material colour');
    assert.ok(kinds.some(kind=>kind==='stair:tread'||kind==='stair:riser'),'steps use their material colour');
    assert.ok(!kinds.includes('foundation'),'foundation retains the lot finish');
   }else assert.deepEqual(kinds,[],'low tier uses the existing wall finish');
  }finally{baked.dispose();}
 }
 console.log('ok real porch slab and steps retain their material colours');

 const body=plan.buildings[0], [porch]=body.porches, [level]=body.levels;
 const stairParts=['stair:tread','stair:riser'];
 for(const id of ['brick_red','concrete_floor_02']){
  porch.foundation={type:'solid',materials:{solid:{id}}};
  // The riser inherits the solid finish, and the tread explicitly uses it.
  for(const stair of porch.stairs)stair.materials={tread:{id}};
  for(const tier of ['high','low']){
   const emitted=Object.fromEntries(stairParts.map(part=>[part,0]));
   const baked=await bakeType(plan,kit,tier,{beforeExtract(){
    globalThis.bakedTwin.root.traverse(o=>{
     if(!o.isMesh||o.layers.isEnabled(31))return;
     for(const range of o.userData.snapRanges||o.geometry.userData.snapRanges||[]){
      if(range.kind!=='porch_stair'||!stairParts.includes(range.bakePart))continue;
      assert.ok(!Object.hasOwn(SLOTS[tier],o.material.name),o.material.name+' must exercise the fallback');
      emitted[range.bakePart]+=range.count/3;
     }
    });
   }});
   try{
    const slot=SLOTS[tier].foundation,key=JSON.stringify([slot,id]);
    const geometry=baked.source[key];
    assert.ok(geometry?.userData.partRanges.some(r=>r.kind==='foundation'),id+' foundation retains its key');
    assert.equal(baked.slots[key].naturalFloor,undefined,id+' keeps the foundation tint rule');
    for(const part of stairParts){
     assert.ok(emitted[part]>0,id+' emits '+part);
     const count=geometry.userData.partRanges.filter(r=>r.kind===part).reduce((sum,r)=>sum+r.count/3,0);
     verify(()=>assert.equal(count,emitted[part],id+' '+tier+' '+part+' triangles in '+slot+': '+count+' / '+emitted[part]));
    }
   }finally{baked.dispose();}
  }
 }
 console.log('checked solid porch stairs on both tiers');

 porch.stairs=[];
 body.rooms=[
  {id:porch.id,kind:'porch',level:porch.level,polygon:porch.polygon},
  {id:'interior-floor',kind:'room',level:level.id,polygon:level.outline},
 ];
 const roomBake=await bakeType(plan,kit,'high');
 try{
  const porchFloors=[];
  for(const g of Object.values(roomBake.source)){
   const {slot,partRanges}=g.userData;
   for(const range of partRanges){
    if(range.kind==='porch-floor'){
     assert.ok(slot.naturalFloor,'the porch room uses its material colour');
     porchFloors.push(range);
    }
    if(slot.naturalFloor)assert.equal(range.kind,'porch-floor','no interior floor is flagged');
   }
  }
  assert.equal(porchFloors.length,2,'one porch room slab and one finish, with no standalone slab');
 }finally{roomBake.dispose();}
 console.log('ok porch room slab and finish bake once with their material colour');
}

{
 const type=kitFixtures()[0],spec=type.spec;spec.width_ft=60;spec.depth_ft=40;
 spec.parts=[{...spec.parts[0],rect:[-30,-20,10,20],storeys:2,floor_ft:0},
 {...structuredClone(spec.parts[0]),role:'wing',place:'front',rect:[10,-20,30,20],storeys:1,floor_ft:4}];
 spec.garage=null;spec.chimney=null;spec.dormers=null;spec.porch=null;
 const plan=typePlan(type),building=plan.buildings[0],b=await bakeType(plan,kit,'high');
 assert.ok(building.levels.some(l=>l.id==='V1L0'&&l.elevation===4));
 verify(()=>continuity(b.source,plan,'raised wing',horizontalRayMeshes));verify(()=>roofContinuity(b.source,plan,'raised wing'));
 const check=wallCoverage(b.source,plan);verify(()=>assert.equal(check.hits,check.total,'raised wing wall rays'));
 // The raised wing's explicit concrete foundation reaches from grade to 4 ft.
 const mat=new THREE.MeshBasicMaterial({side:THREE.DoubleSide}),meshes=Object.values(b.source).map(g=>new THREE.Mesh(g,mat));
 for(const h of [.5,2,3.9,4.1,6]){
  const ray=new THREE.Raycaster(new THREE.Vector3(33*.3048,h*.3048,0),new THREE.Vector3(-1,0,0),0,4*.3048);
  assert.ok(ray.intersectObjects(meshes,false).length,'raised foundation/wall at '+h);
 }
 mat.dispose();release(b);console.log('ok split-level real bake, floor 4, foundation and wall rays');
}
for(const type of kitFixtures()){
 const plan=typePlan(type),building=plan.buildings[0];openingChecks(building,type.id);
 const b=await bakeType(plan,kit,'high');checkReleased();quality(b,type.id);verify(()=>continuity(b.source,plan,type.id,horizontalRayMeshes));
 assert.equal(tri(slotGeometry(b.source,'garage'))>0,building.openings.some(o=>o.kind==='garage'),type.id+' planned garage survives bake');
 if(type.spec.chimney)assert.ok(Object.values(b.slots).some(s=>s.slot==='cladding'&&s.id===plan.buildings[0].chimneys[0].material.id),'chimney survives exterior extraction');
 verify(()=>roofContinuity(b.source,plan,type.id));measurements.push({style:'forced',tier:'high',type:type.id,kit:type.spec.kit,...b.stats});release(b);
}
for(const [style,{records}]of Object.entries(input.fixtures))for(const tier of ['high','low']){
 const {types}=houseTypes(records,{kits,mix,tier,seed:39});
 for(const type of types){
  const plan=typePlan(type),b=await bakeType(plan,kit,tier),label=`${style}/${tier}/${type.id}`;
  checkReleased();
  for(const [key,descriptor]of Object.entries(b.slots)){assert.ok(Object.values(SLOTS[tier]).includes(descriptor.slot));assert.ok(b.source[key]);}
  quality(b,label);verify(()=>continuity(b.source,plan,label+' source',horizontalRayMeshes));verify(()=>roofContinuity(b.source,plan,label+' source'));
  measurements.push({style,tier,type:type.id,kit:type.spec.kit,own:type.own,...b.stats});release(b);
 }
 console.log('ok real buildTwin source',style,tier,types.length,'types');
}
const signal=AbortSignal.abort();await assert.rejects(bakeType(p,kit,'low',{signal}),e=>e.name==='AbortError');
globalThis.abortAfterReady=new AbortController();await assert.rejects(bakeType(p,kit,'low',{signal:abortAfterReady.signal}),e=>e.name==='AbortError');checkReleased();delete globalThis.abortAfterReady;
const slicedReference=await bakeType(p,kit,'high');checkReleased();
let pauses=0;
const sliced=await bakeType(p,kit,'high',{pause:async()=>{pauses++;await new Promise(r=>setTimeout(r,0));}});checkReleased();
assert.ok(pauses>0,'the real generator pauses inside its steps');
assert.deepEqual(Object.keys(sliced.source),Object.keys(slicedReference.source));
for(const key of Object.keys(slicedReference.source)){
 for(const name of ['position','normal','uv'])assert.deepEqual(sliced.source[key].attributes[name].array,slicedReference.source[key].attributes[name].array,'sliced '+name);
 assert.deepEqual(sliced.source[key].index.array,slicedReference.source[key].index.array,'sliced indices');
}
release(slicedReference);release(sliced);
const midBuild=new AbortController();globalThis.partialTwinClosed=false;
await assert.rejects(bakeType(p,kit,'high',{signal:midBuild.signal,pause:async()=>{midBuild.abort();}}),e=>e.name==='AbortError');
assert.equal(globalThis.partialTwinClosed,true,'cancelling a pause closes the real unfinished generator');
globalThis.abortAfterReady=new AbortController();
await assert.rejects(bakeType(p,kit,'low',{signal:abortAfterReady.signal,pause:async()=>new Promise(r=>setTimeout(r,0))}),e=>e.name==='AbortError');
checkReleased();delete globalThis.abortAfterReady;
let jobs=0;globalThis.Worker=class{constructor(){jobs++;throw Error('no LOD worker needed');}};
const noWorker=await bakeType(p,kit,'low');checkReleased();assert.equal(jobs,0);quality(noWorker,'worker-free source');release(noWorker);delete globalThis.Worker;
const garage=structuredClone(types[0]);garage.own=true;
garage.spec.parts=[{...garage.spec.parts[0],rect:[-26,-18,6,18],storeys:2},{...structuredClone(garage.spec.parts[0]),role:'garage',place:'front',rect:[6,-18,26,18],storeys:1,floor_ft:0,side_entry:false}];
garage.spec.width_ft=52;garage.spec.depth_ft=36;garage.spec.garage={doors:1,width_ft:9,style:'panel',part:1};
const garageBake=await bakeType(typePlan(garage),kit,'high');checkReleased();
assert.ok(tri(slotGeometry(garageBake.source,'garage'))>0,'closed skinned garage is baked into the garage slot, despite its door fallback material');
assert.equal(garageBake.lods,undefined);release(garageBake);
console.log('ok actual bake resource counts, cancellation, no obsolete simplification worker');
console.log('MEASUREMENTS '+JSON.stringify(measurements));
const kitTris=Object.fromEntries([...kits.keys()].map(id=>{
 const m=measurements.find(m=>m.kit===id&&m.tier==='high');return [id,{triangles:Object.values(m.triangles.source).reduce((a,b)=>a+b,0),build_ms:m.build_ms}];
}));
assert.equal(Object.keys(kitTris).length,26);console.log('KIT_TRIS '+JSON.stringify(kitTris));
console.log('QUALITY_FAILURES '+JSON.stringify([...new Set(failures)]));
assert.deepEqual([...new Set(failures)],[],'source quality gates');
"""

def hook_test():
    from test_twin_building_reuse_js import DRIVER as VIEW
    driver = VIEW.split('await test(', 1)[0] + r"""
for(const query of ['', '?test=1']){
 location.search=query;
 const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);
 const view=await mountTwin(host,{plan:fixture(),kit,tier:'low',bake:false});
 try{
  assert.equal(window.__twin,view);
  assert.equal(!!view.neighbourhoodLab,query==='?test=1');
  if(query){assert.equal(view.kit,kit);assert.deepEqual(Object.keys(view.neighbourhoodLab).sort(),['bakeType','fitHouse','houseTypes','palette','typePlan']);}
 }finally{view.dispose();}
}
console.log('ok mounted __twin hook exposed only with test=1');process.exit(0);
"""
    return run_node(driver, dict(root=ROOT.as_posix()), timeout=90)

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    # Real catalogue identities drive procedural cladding; omit bitmap downloads
    # so this geometry benchmark needs neither a browser nor network/storage.
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {key: {**value, 'files': {}} for key, value in manifest.items()}
    payload = dict(root=ROOT.as_posix(), fixtures=fixtures(), kit=kit)
    with ThreadPoolExecutor(max_workers=1) as pool:
        core = pool.submit(run_node, DRIVER, payload, timeout=1200, below_normal=True)
        wall_code, coverage = run_wall_shards(WALL_DRIVER, payload, 'WALL_CASES ',
                                             'WALL_COVERAGE ', 1200, count=3)
        code, out = core.result()
    print(out)
    if wall_code == 0:
        print('WALL_COVERAGE_TOTAL ' + json.dumps({
            key: sum(row[key] for row in coverage) for key in ('hits', 'total')
        }))
        assert any(row['gableTotal'] > 0 for row in coverage), 'gable infill rows were sampled'
        assert all(row['total'] > 0 for row in coverage if row['shape'] == 'L'), 'L record walls were sampled'
    hook_code, hook_out = hook_test()
    print(hook_out)
    sys.exit(0 if code == 0 and wall_code == 0 and hook_code == 0 else 1)
