"""Prove wall continuity at the authored suburban_1990s_e portico valley."""
import json
import sys

from test_twin_neighbourhood_bake_js import SETUP, WALL_RAYS
from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import ROOT, template_kit


DRIVER = SETUP + WALL_RAYS + r"""
const plan=input.template.plan,world=structuredClone(plan),body=world.buildings[0],ft=.3048;
const base=body.base||0;
for(const level of body.levels)level.elevation=Math.fround((level.elevation+base)*ft)/ft;
for(const section of body.roof.sections)section.plate+=base;
body.base=0;

// main-w1, the second of eight equally spaced samples in the clear run.
const wall=body.walls.find(w=>w.id==='main-w1');
const [x,start]=wall.from;
const y=start+.1+(wall.to[1]-start-.2)*1.5/8;
const top=(base+wall.height)*ft;
const wallLine=new THREE.Vector3(x*ft,top+.005,-y*ft);
const down=new THREE.Vector3(0,-1,0),inward=new THREE.Vector3(-1,0,0);
const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
const bake=await bakeType(plan,kit,'high');
const source=bake.source;
const slot=g=>g.userData.slot.slot;
const porch=g=>g.userData.slot.role==='porch_ceiling';
const rayHits=(ray,select)=>ray.intersectObjects(Object.values(source).filter(select)
 .map(g=>new THREE.Mesh(g,material)),false);

// Remove exactly the intersected triangles, leaving the baked positions and
// the original geometry available for each independent mutation.
function withoutHits(hits,check){
 assert.ok(hits.length,'mutation must remove baked triangles');
 const removed=new Map(),modified={...source},copies=[];
 for(const hit of hits){
  const g=hit.object.geometry;
  if(!removed.has(g))removed.set(g,new Set());
  removed.get(g).add(hit.faceIndex);
 }
 try{
  for(const [key,g] of Object.entries(source)){
   const faces=removed.get(g);
   if(!faces)continue;
   const indices=[];
   for(let i=0;i<g.index.count;i+=3)if(!faces.has(i/3))indices.push(g.index.getX(i),g.index.getX(i+1),g.index.getX(i+2));
   const copy=new THREE.BufferGeometry();copies.push(copy);
   copy.setAttribute('position',g.attributes.position);
   copy.userData=g.userData;
   copy.setIndex(indices);
   modified[key]=copy;
  }
  check(modified);
 }finally{for(const g of copies)g.dispose();}
}

try{
 const roofHits=rayHits(new THREE.Raycaster(wallLine,down,0,.010),g=>slot(g)==='roof');
 // At this valley the wall-line underside is 0.25 ft below the plate.
 const pier=wallLine.clone();pier.x+=.3;pier.y=top-.25*ft-.001;
 const faceDepth=.3-wall.thickness*ft/2;
 const skinHits=rayHits(new THREE.Raycaster(pier,inward,0,faceDepth+.025),
  g=>['cladding','walls','trim','foundation'].includes(slot(g)));
 const probe=wallLine.clone();probe.x+=.3;probe.y=top-.001;
 const soffit=rayHits(new THREE.Raycaster(probe,inward,0,.3),porch).find(h=>h.face.normal.y<-.1);
 assert.ok(soffit,'plate probe must hit a porch soffit before the wall line');
 const aboveHits=rayHits(new THREE.Raycaster(soffit.point,down.clone().negate(),0,.27*ft),g=>slot(g)==='roof')
  .filter(h=>h.face.normal.y>.1 && !roofHits.some(r=>r.object.geometry===h.object.geometry && r.faceIndex===h.faceIndex));
 assert.ok(aboveHits.length,'the shingles over the soffit and wall line must be independently removable');
 const check=slots=>continuity(slots,world,'authored portico',horizontalRayMeshes);
 const rejected=slots=>assert.throws(()=>check(slots),error=>{
  assert.match(error.message,/main edge main-w1 line 1 at 3\.0470m has a wall hole/);
  console.log(error.message);
  return true;
 });
 const cases=[
  ['a as baked',()=>check(source)],
  ['b roof removed over the wall line',()=>withoutHits(roofHits,rejected)],
  ['c porch ceiling removed',()=>rejected(Object.fromEntries(Object.entries(source).filter(([,g])=>!porch(g))))],
  ['d wall skin removed below the slab',()=>withoutHits(skinHits,rejected)],
  ['e shingles above the soffit hit removed',()=>withoutHits(aboveHits,rejected)],
 ];
 let passed=0;
 for(const [name,run] of cases){
  try{run();passed++;console.log(`ok ${name}: ${name[0]==='a'?'accepted':'rejected'}`);}
  catch(error){console.log(`FAIL ${name}: ${error.message}`);process.exitCode=1;}
 }
 console.log(`${passed} porch-slab checks passed; ${cases.length-passed} failed`);
}finally{bake.dispose();material.dispose();}
"""


if __name__ == '__main__':
    path = ROOT / 'static/twin/neighbourhood/templates/suburban_1990s_e.json'
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), kit=template_kit(),
                                         template=json.loads(path.read_text(encoding='utf-8'))))
    print(output, end='')
    sys.exit(1 if code is None else code)
