"""Street-baked geometry regressions for the two mid-century traces."""
import json

from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import DRIVER_SETUP, ROOT, template_kit


DRIVER = DRIVER_SETUP + r"""
const {ROOF_THICKNESS}=await import(file('static/twin/trim_dims.js'));
const ft=.3048;
const section=(body,id)=>body.roof.sections.find(s=>s.id===id);
const partAt=hit=>hit?.object.geometry.userData.partRanges.find(
 r=>hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count)?.kind;

function flatRoofClearance(source,body) {
 const flats=body.roof.sections.filter(s=>s.kind==='flat');
 const failures=[];
 for(const geometry of Object.values(source)){
  const {position}=geometry.attributes;
  for(const range of geometry.userData.partRanges){
   if(!['casing','window_frame','pane','glass','garage_door'].includes(range.kind))continue;
   for(let i=range.start;i<range.start+range.count;i++){
    const k=geometry.index.getX(i);
    const x=position.getX(k)/ft,y=-position.getZ(k)/ft,z=position.getY(k)/ft-body.base;
    for(const flat of flats){
     const [x0,y0,x1,y1]=R.roofBounds(flat);
     if(x<x0||x>x1||y<y0||y>y1)continue;
     if(z>flat.plate-ROOF_THICKNESS+1e-4)failures.push({roof:flat.id,kind:range.kind,x,y,z});
    }
   }
  }
 }
 assert.equal(failures.length,0,JSON.stringify(failures.slice(0,5)));
}

function eichlerJoins(body,cast) {
 const gable=section(body,'court-gable');
 const failures=[];
 for(const [id,sign,side] of [['left-flat',1,2],['right-flat',-1,0]]){
  const wing=section(body,id), seam=wing.rect[side];
  const [,start,,end]=R.roofBounds(gable);
  const stations=[.003,.025,.08,.13,.18,.25,.35,.45,.55,.65,.75,.82,.9,.97,.997]
   .map(fraction=>start+(end-start)*fraction);
  const courtEnd=body.walls.find(w=>w.id==='main-w1').to[1];
  for(const y of [courtEnd,section(body,'left-flat').rect[3]]){
   stations.push(y-.05,y+.05);
  }
  stations.push((gable.rect[1]+courtEnd)/2);
  for(const y of stations){
   for(const z of [wing.plate+.008,wing.plate+.12,wing.plate+.26,(wing.plate+gable.plate)/2,gable.plate-.12]){
    for(const slope of [0,-.003]){
     const h=cast(seam-sign*3,y,z,sign,0,slope);
     const x=h?.point.x/ft;
     const part=partAt(h);
     const closesJoin=['wall_skin','batten','roof','fascia','soffit','gable-skin','roof-step','porch_ceiling'].includes(part)
      ||part?.startsWith('roof-plane:court-gable:');
     const across=sign*(x-seam);
     if(!h||across< -2.1||across>.4||!closesJoin)
      failures.push({id,y,z,slope,x,part:partAt(h)});
    }
   }
  }
 }
 assert.equal(failures.length,0,JSON.stringify(failures.slice(0,8)));
}

function deckRim(body,cast) {
 const flat=section(body,'storage-flat');
 const misses=[];
 for(const [i,dx,dy] of [[0,0,1],[1,-1,0],[2,0,-1],[3,1,0]]){
  const wall=body.walls.find(w=>w.id==='storage-w'+i);
  const length=wallLength(wall);
  for(let u=.5;u<length-.2;u+=.5){
   const x=wall.from[0]+(wall.to[0]-wall.from[0])*u/length;
   const y=wall.from[1]+(wall.to[1]-wall.from[1])*u/length;
   for(const depth of [.08,.16,.24]){
    // The stair guard can occlude the finish on the passage side.
    const h=cast(x-dx,y-dy,flat.plate-depth,dx,dy,0,i===3?'stair:rail':null);
    const finish=h?.object.geometry.userData.slot;
    if(partAt(h)!=='fascia'||finish?.accent!=='#efefeb')
     misses.push({i,u,depth,part:partAt(h),finish});
   }
  }
 }
 assert.equal(misses.length,0,JSON.stringify(misses.slice(0,5)));
}

for(const template of input.templates){
 const id=template.id;
 for(const fit of [0,-1,1]){
  const plan=T.stretchPlan(template.plan,template.elastic,[0,fit*T.axisLimit(template,'y')*template.depth_ft]);
  for(const path of template.accent_finishes||[]){
   path.reduce((record,key)=>record[key],plan).accent=true;
  }
  const body=plan.buildings[0];
  const bake=await bakeType({...plan,neighbourhoodType:{id,own:true}},input.kit,'high');
  const source=bake.source,material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
  const cast=(x,y,z,dx,dy,dz,ignore=null)=>new THREE.Raycaster(
   new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft),
   new THREE.Vector3(dx,dz,-dy).normalize()
  ).intersectObjects(meshes,false).find(hit=>partAt(hit)!==ignore);
  console.log(id,fit,'triangles',meshes.reduce((n,m)=>n+m.geometry.index.count/3,0),'draws',meshes.length);
  try{
   await test(id+' '+fit+' flat roof clearance',()=>flatRoofClearance(source,body));
   await test(id+' '+fit+' derived opening heads',()=>{
    assert.deepEqual(body.openings.filter(o=>o.id.startsWith('derived-')&&o.head<6).map(o=>o.id),[]);
    if(id==='mid_century_b'){
     assert.ok(!body.openings.some(o=>o.wall==='storage-w3'),'storage return is blank');
     for(const wall of ['main-w1','main-w2']){
      const windows=body.openings.filter(o=>o.wall===wall&&o.kind==='window');
      assert.deepEqual(windows.map(o=>[o.width,o.sill,o.head]),[[3.5,2.9,6.7],[3.5,2.9,6.7]]);
     }
    }
   });
   if(id==='mid_century_a'){
    await test(id+' '+fit+' wing joins',()=>eichlerJoins(body,cast));
    await test(id+' '+fit+' grey clerestory',()=>{
     const opening=body.openings.find(o=>o.id==='clerestory');
     const wall=body.walls.find(w=>w.id===opening.wall);
     const h=cast(wall.from[0]+opening.at,wall.from[1]-2,opening.head+.18,0,1,0);
     assert.equal(partAt(h),'casing');
     assert.equal(h.object.geometry.userData.slot.accent,'#64686b');
     assert.ok(Object.values(source).some(g=>g.userData.slot.accent==='#64686b'
      &&g.userData.partRanges.some(r=>r.kind==='window_frame')),'grey window frame survives the bake');
    });
   }
   if(id==='mid_century_b')await test(id+' '+fit+' white deck rim',()=>deckRim(body,cast));
  }finally{
   material.dispose();
   for(const mesh of meshes)mesh.geometry.dispose();
  }
 }
}
console.log(passed+' passed, '+failed+' failed');
process.exitCode=failed?1:0;
"""


if __name__ == '__main__':
    directory = ROOT / 'static/twin/neighbourhood/templates'
    templates = [json.loads((directory / f'mid_century_{letter}.json').read_text(encoding='utf-8'))
                 for letter in 'ab']
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), templates=templates, kit=template_kit()))
    print(output)
    raise SystemExit(code if code is not None else 1)
