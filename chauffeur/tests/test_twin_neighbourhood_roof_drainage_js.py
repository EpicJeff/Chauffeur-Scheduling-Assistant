"""Check lower street roofs at taller walls using the baked roof triangles."""
import json
import sys

from twin_neighbourhood_template_gate import DRIVER_SETUP, HORIZONTAL_RAYS, ROOT, template_kit
from twin_editor_dom import run_node


DRIVER = DRIVER_SETUP + HORIZONTAL_RAYS + r"""
const {typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const {loadKits}=await import(file('static/twin/neighbourhood/kits.js'));
const {kitColours}=await import(file('static/twin/neighbourhood/kit.js'));
const ft=.3048;
const revisedRoofs={
 neo_traditional_a:['porch-skirt','garage-wing-roof'],
 neo_traditional_d:['mudroom-hip'],
 suburban_1990s_b:['garage-wall-roof'],
 suburban_1990s_c:['rear-wall-saddle'],
 suburban_1990s_d:['left-wing','left-rear-roof','single-roof','garage-skirt'],
 suburban_1990s_e:['garage-roof'],
 suburban_garage_c:['garage-skirt','middle-skirt','right-wing-hip','rear-hip'],
};
// 1990s C's parent roof changed only on the rear facet. Its front dormer
// contact has its own existing upload and cladding probes.
const revisedAt=(body,section,upper)=>revisedRoofs[body.id]?.includes(section.id)||
 body.id==='suburban_1990s_c'&&section.id==='body-main'&&upper.id==='rearupper';

function wallRoofContacts(body, meshes) {
 const groups=new Map(), sills=new Map();
 let checked=0;
 const caster=new THREE.Raycaster(undefined,new THREE.Vector3(0,-1,0));
 const base=body.base||0;
 for(const wall of body.walls.filter(w=>w.exterior)) {
  const level=body.levels.find(l=>l.id===wall.level);
  const lower=body.roof.sections.filter(s=>body.levels.find(l=>l.id===s.level).elevation<level.elevation);
  if(!lower.length)continue;
  const length=wallLength(wall), along=wall.to.map((v,i)=>(v-wall.from[i])/length);
  let outward=[along[1],-along[0]];
  const middle=wall.from.map((v,i)=>v+along[i]*length/2+outward[i]*.1);
  if(contains(level.outline,middle))outward=outward.map(v=>-v);
  const half=wall.footprint?wall.thickness/2:0;
  const windows=body.openings.filter(o=>o.wall===wall.id&&o.kind==='window');
  const intervals=Math.ceil(length/.25);
  const ceiling=level.elevation+(wall.height??level.ceiling);
  for(let i=0;i<intervals;i++) {
   const station=length*(i+.5)/intervals;
   const point=wall.from.map((v,k)=>v+along[k]*station+outward[k]*(half+.03));
   if(contains(level.outline,point))continue;
   const candidates=lower.flatMap(s=>{
    const height=R.sectionHeight(s,...point);
    return height===null?[]:[{section:s,height}];
   });
   if(!candidates.length)continue;
   // An upper-storey overhang can screen this point from above while leaving
   // the lower roof exposed from the street. Start just above the lower
   // assembly and use its first upward-facing baked surface.
   const start=Math.min(ceiling,Math.max(...candidates.map(c=>c.height))+.02);
   caster.ray.origin.set(point[0]*ft,(start+base)*ft,-point[1]*ft);
   const [hit]=caster.intersectObjects(meshes,false);
   if(!hit)continue;
   const owner=candidates.find(c=>Math.abs(c.height-(hit.point.y/ft-base))<.012);
   if(!owner)continue;
   const {section}=owner;
   checked++;
   if(revisedAt(body,section,level))for(const window of windows) {
    if(Math.abs(station-window.at)>window.width/2)continue;
    const clearance=level.elevation+window.sill-(hit.point.y/ft-base);
    if(clearance<1-.01)sills.set(window.id,Math.min(clearance,sills.get(window.id)??Infinity));
   }
   const normal=hit.face.normal;
   const fall=-(normal.x*outward[0]-normal.z*outward[1])/normal.y;
   if(fall<=.01)continue;
   const key=section.id+' / '+wall.id;
   if(!groups.has(key))groups.set(key,{section:section.id,wall:wall.id,feet:0,first:station});
   const row=groups.get(key);
   row.feet+=length/intervals;
   row.last=station;
  }
 }
 return {checked,sills:[...sills],falls:[...groups.values()].map(({section,wall,feet,first,last})=>
  ({section,wall,feet:+feet.toFixed(2),first:+first.toFixed(2),last:+last.toFixed(2)}))};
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

function jointProbes(body, roofs, skins, fascia) {
 const cast=(list,[x,y],z,[dx,dy,dz],far)=>new THREE.Raycaster(
  new THREE.Vector3(x*ft,(z+(body.base||0))*ft,-y*ft),new THREE.Vector3(dx,dz,-dy),0,far*ft)
  .intersectObjects(list,false)[0];
 const wallHit=(p,z,dir,far)=>cast(skins.at((z+(body.base||0))*ft),p,z,dir,far);
 const roof=(p,z,far)=>{
  const hit=cast(roofs,p,z,[0,0,-1],far);
  return hit ? hit.point.y/ft-(body.base||0) : null;
 };
 const section=id=>body.roof.sections.find(s=>s.id===id);
 const faults=[];
 const note=(joint,kind,value)=>{
  const row=faults.find(r=>r.joint===joint&&r.kind===kind);
  if(row){row.samples++;row.max=Math.max(row.max,+value.toFixed(3));}
  else faults.push({joint,kind,samples:1,max:+value.toFixed(3)});
 };
 let stations=0;
 const exterior=body.walls.filter(w=>w.exterior);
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
   const outer=roof(far,b+.055,.075);
   if(outer===null||Math.abs(outer-b)>.012)continue;
   // Another roof's authored overlap can replace this skin near a dormer.
   // Check for that surface in the slab-thickness zone before calling a step.
   const inner=roof(near,a+.31,.96);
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
    const hasWall=exterior.some(other=>other!==wall&&other.footprint&&
      [0,.001,-.001].some(nudge=>contains(other.footprint,point.map((v,i)=>v+normal[i]*nudge))));
    if(hasWall)continue;
    const start=hit.object.userData.faceStarts[hit.faceIndex];
    const range=hit.object.geometry.userData.partRanges.find(r=>start>=r.start&&start<r.start+r.count);
    if(['wall_skin','storey_rim','roof-step'].includes(range?.kind)
      && hit.face.normal.dot(new THREE.Vector3(normal[0],0,-normal[1]))>.95)note(label,range.kind+' projection',.9-hit.distance/ft);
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
  const valleyEnd=middle.rect[1]+(peak-middle.plate)*12/middle.pitch;
  const front=R.roofBounds(middle)[1];
  const eave=R.sectionHeight(middle,ridge,front);
  for(const sign of [-1,1])for(const clearance of [.05,.12,.2]){
   const x=ridge+sign*(peak-eave-clearance)*12/entry.pitch;
   const z=eave-.1;
   if(cast(fascia,[x,front-.12],z,[0,1,0],.23))
    note(entry.id,'skirt fascia inside porch valley',clearance);
  }
  for(const fraction of [.2,.5,.8]){
   const y=entry.rect[3]+fraction*(valleyEnd-entry.rect[3]);
   const top=roof([ridge,y],peak+1,3);
   if(top===null||Math.abs(top-peak)>.015)note(entry.id,'ridge ends before valley',top===null?3:Math.abs(top-peak));
   const skirt=R.sectionHeight(middle,ridge,y);
   const offset=(peak-skirt)*12/entry.pitch;
   for(const sign of [-1,1])for(const scale of [.8,1.2]){
    const x=ridge+sign*scale*offset;
    const expected=Math.max(skirt,peak-scale*offset*entry.pitch/12);
    const top=roof([x,y],peak+1,3);
    if(top===null||Math.abs(top-expected)>.015)note(entry.id,'valley slope',top===null?3:Math.abs(top-expected));
   }
  }
  for(const d of [1.1,1.5,1.9]){
   const y=middle.rect[1]+d;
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
  const dormer=section('right-dormer'), rear=dormer.rect[3];
  const hit=wallHit([dormer.rect[2]-.1,rear+1],8.7,[0,-1,0],1.4);
  if(hit){
   const start=hit.object.userData.faceStarts[hit.faceIndex];
   if(hit.object.geometry.userData.partRanges.some(r=>r.kind==='storey_rim'&&start>=r.start&&start<r.start+r.count))
    note(dormer.id,'rim below cantilever',1);
  }
 }
 return {stations,faults};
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
let contacts=0;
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
   const skins=horizontalRayMeshes(slots.filter(g=>['cladding','walls'].includes(g.userData.slot.slot)),material);
   try {
    const meshes=slots.filter(g=>g.userData.slot.slot==='roof').map(g=>new THREE.Mesh(g,material));
    const body=plan.buildings[0];
    const {checked,falls,sills}=wallRoofContacts(body,meshes);
    const overlaps=roofOverlaps(body,meshes);
    contacts+=checked;
    const triangles=slots.reduce((n,g)=>n+(g.index?.count??g.attributes.position.count)/3,0);
    const fascia=slots.filter(g=>g.userData.partRanges.some(r=>r.kind==='fascia')).map(g=>new THREE.Mesh(g,material));
    const joints=jointProbes(body,meshes,skins,fascia);
    console.log('DRAINAGE '+JSON.stringify({id:template.id,fit,checked,triangles,draws:slots.length,falls,sills,overlaps,joints}));
    if(template.id!=='craftsman_d')assert.ok(checked>0,'multi-storey template must have visible lower roof contacts');
    assert.deepEqual(falls.map(({section,wall})=>[section,wall]),[]);
    assert.deepEqual(sills,[],'lower roof must clear upper window sills by 1 ft');
    assert.deepEqual(Object.entries(overlaps).filter(([,row])=>row.inRoom),[],'lower roof crosses upper floor');
    if(template.id==='suburban_1990s_d')garageFrontPlane(body,meshes);
    assert.deepEqual(joints.faults,[],'continuous baked roof-to-wall joints');
   }finally{skins.dispose();material.dispose();baked.dispose();}
  });
 }
}
assert.ok(contacts>0,'the drainage gate must sample built lower roofs');
console.log(`${passed} drainage checks passed; ${failed} failed`);
if(failed)process.exitCode=1;
"""


def main():
    directory = ROOT / 'static/twin/neighbourhood/templates'
    templates = [json.loads(path.read_text(encoding='utf-8')) for path in sorted(directory.glob('*.json'))
                 if not path.name.endswith('.trace.json')]
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), kit=template_kit(), templates=templates), timeout=240)
    print(output, end='')
    assert code is not None, 'Node is required'
    return code


if __name__ == '__main__':
    sys.exit(main())
