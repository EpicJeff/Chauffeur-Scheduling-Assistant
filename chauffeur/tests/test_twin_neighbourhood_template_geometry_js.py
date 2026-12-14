"""Photo defect probes after house_capture's upload/flatten path; scratch in TEMP."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from twin_editor_dom import run_node
from test_twin_neighbourhood_types_js import LOADER
from services import twin_house_saves, twin_store
from services.twin_model_bridge import flatten

DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const R=await import(file('static/twin/twin_roof.js'));
const {sunPosition}=await import(file('static/twin/sky/ephemeris.js'));
const {modelDirection}=await import(file('static/twin/sky/look.js'));
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const ft=.3048;
let passed=0,failed=0;
async function test(name,fn){try{await fn();passed++;console.log('ok '+name);}catch(e){failed++;console.log('FAIL '+name+' '+e.stack);}}
for(const {id,plan}of input.houses){
 const b=plan.buildings[0],out=buildTwin(plan,input.kit,'high',{viewing:true});await out.ready;out.root.updateMatrixWorld(true);
 const meshes=[];out.root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;for(let q=o;q;q=q.parent)if(!q.visible)return;meshes.push(o);});
 const ray=(pos,dir,far=2)=>new THREE.Raycaster(new THREE.Vector3(pos[0]*ft,(pos[2]+b.base)*ft,-pos[1]*ft),new THREE.Vector3(dir[0],dir[2],-dir[1]),0,far*ft).intersectObjects(meshes,false);
 const worldNormal=h=>h.face.normal.clone().transformDirection(h.object.matrixWorld);
 const wall=(pos,dir)=>{
  const h=ray(pos,dir)[0],rayDir=new THREE.Vector3(dir[0],dir[2],-dir[1]).normalize();
  return h?.object.material.name==='siding'&&h.distance<1*ft&&worldNormal(h).dot(rayDir)<-.5;
 };
 try{
 if(id==='neo_traditional_d'){
  await test(id+' uploaded wall returns and upper bay retain outward cladding',()=>{
   // The mudroom's middle has a rule-derived window; probe its clear pier.
   for(const [x,y,z,dx,dy]of [[2,-.5,5,0,1],[2,-.5,14,0,1],[35.5,20.5,5,-1,0]])
    assert.ok(wall([x-17.5,y-26.6,z],[dx,dy,0]),'closed traced wall '+[x,y,z]);
  });
  await test(id+' wrap roof keeps upward normals and one skin on both legs',()=>{
   for(const [x,y]of [[27,7],[34,16],[33.4,8]]){
    const hits=ray([x-17.5,y-26.6,100],[0,0,-1],150).filter(h=>h.object.material.name==='roof');
    assert.ok(hits.length,'roof covers both porch legs');const top=hits[0];
    assert.ok(worldNormal(top).y>.5,'top winds upward');
    for(const i of [top.face.a,top.face.b,top.face.c])assert.ok(new THREE.Vector3().fromBufferAttribute(top.object.geometry.attributes.normal,i).transformDirection(top.object.matrixWorld).y>.5,'stored normal points up');
    assert.equal(hits.filter(h=>Math.abs(h.distance-top.distance)<.001*ft).length,1,'no coincident top skins');
   }
  });
  await test(id+' uploaded openings, vent, cross gable and all five columns have geometry',()=>{
   const ranges=meshes.flatMap(o=>o.userData.snapRanges||o.geometry.userData.snapRanges||[o.userData]);
   for(const o of b.openings)assert.ok(ranges.some(r=>r.pieceId===o.id),'built '+o.id);
   assert.ok(ranges.some(r=>r.pieceId==='left-cross-gable'));
   assert.equal(new Set(ranges.filter(r=>r.kind==='porch_post'&&r.part==='column').map(r=>r.pieceId)).size,5);
   assert.ok(!b.openings.some(o=>o.id==='derived-front-gable-vent-rear'),'internal seam has no invented vent');
  });
  continue;
 }
 await test(id+' roof patch winding, vertex normals and single top skin',()=>{
  const samples={b:[[2.2,-3.3]],c:[[8.1,23.1],[31.1,23.1]],e:[[17.1,3.1],[13.3,7.1]]}[id];
  for(const [x,y]of samples){
   const hits=ray([x,y,100],[0,0,-1],150).filter(h=>h.object.material.name==='roof');
   assert.ok(hits.length,'roof skin exists');const top=hits[0];
   assert.ok(worldNormal(top).y>.5,'top triangle winds upward');
   for(const i of [top.face.a,top.face.b,top.face.c])assert.ok(new THREE.Vector3().fromBufferAttribute(top.object.geometry.attributes.normal,i).transformDirection(top.object.matrixWorld).y>.5,'stored normal points up');
   assert.equal(hits.filter(h=>Math.abs(h.distance-top.distance)<.001*ft).length,1,'no coincident top skins');
  }
 });
 await test(id+' roof patch changes geometric shadow with the clock',()=>{
  const samples={b:[[2.2,-3.3,15,9,'junction-chimney']],
   c:[[31.1,23.1,15,9,'rearupper-w1'],[8.1,23.1,9,15,'rearupper-w3']],
   e:[[17.1,3.1,15,9,'upper-w3'],[13.3,7.1,15,9,'body-rear']]}[id];
  for(const [x,y,blockedHour,clearHour,owner]of samples){
  const top=ray([x,y,100],[0,0,-1],150).find(h=>h.object.material.name==='roof');
  const blockers=hour=>{
   const sun=sunPosition(new Date(`2026-06-15T${String(hour).padStart(2,'0')}:00:00-04:00`),40,-75);
   const dir=new THREE.Vector3(...modelDirection(sun.azimuth,sun.altitude,180));
   assert.ok(worldNormal(top).dot(dir)>0,'patch faces the sun at both clocks');
   return new THREE.Raycaster(top.point.clone().add(new THREE.Vector3(0,.01,0)),dir,0,100*ft)
    .intersectObjects(meshes,false).filter(h=>!h.object.material.transparent);
  };
  const shade=blockers(blockedHour);assert.ok(shade.length,'an opaque object blocks the sun');
  const hit=shade[0],ranges=hit.object.userData.snapRanges||[hit.object.userData];
  assert.ok(ranges.some(r=>r.pieceId===owner&&hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count),'expected shadow caster');
  assert.equal(blockers(clearHour).length,0,'same patch receives sun at the other clock');
  }
 });
 if(id==='c'){
  await test('c uploaded dormer retains one continuous shed and front wall',()=>{
   const roofs=b.roof.sections.filter(s=>s.roof_group==='front-dormer');
   assert.equal(roofs.length,1);const s=roofs[0];assert.equal(s.kind,'shed');assert.equal(s.low_side,'y0');
   assert.deepEqual(s.rect,[-10.5,-19.5,5.5,-1.5]);
   // Start beneath the overhang, ahead of the outer wall at y=-19.75.
   for(const z of [10.9,15.8]){
    // At the upper band, x=-4..4 is the triple window's head casing.
    const xs=z===10.9?[-10,-9,-7,-5.3,-4,0,4,5]:[-10,-9,-7,-5.3,5];
    for(const x of xs)assert.ok(wall([x,-19.9,z],[0,1,0]),`front skin missing at ${x},${z}`);
   }
  });
  await test('c uploaded dormer has siding on the exposed rear wall at y26',()=>{
   const partition=b.walls.filter(w=>w.from[0]===-5.5&&w.to[0]===-5.5&&w.level==='dormer');
   assert.equal(partition.length,1,'one shared interior partition');assert.equal(partition[0].exterior,false);
   const cheek=b.walls.filter(w=>w.from[0]===5.5&&w.to[0]===5.5&&w.exterior&&w.level==='dormer');
   assert.equal(cheek.length,1,'no obsolete y14.5 cheek split');
   for(const x of [-10,-8,-6,-4,-2,0,2,2.5])
    assert.ok(wall([x,-.9,21],[0,-1,0]),`rear siding missing at ${x},21`);
  });
  await test('c uploaded dormer has both exterior cheeks above the parent slope',()=>{
   for(const [x,dx]of [[-11.1,1],[6.1,-1]])for(const y of [-19,-18,-16])
    assert.ok(wall([x,y,15.5],[dx,0,0]),`cheek missing at ${x},${y}`);
   // The shed remains exposed farther uphill than the old hip's y14.5 contact.
   for(const [y,z]of [[-10.5,18.2],[-8.5,19.2]])
    assert.ok(wall([6.1,y,z],[-1,0,0]),`upper right cheek missing at ${y},${z}`);
  });
 }
 if(id==='e')await test('e right gable closes above the lower cross roof',()=>{
  // Independent of gableEnds: it cannot detect a face omitted by that function.
  // These points are in the photographed white opening, above the cross roof
  // and comfortably below the main roof's fascia clearance.
  for(const y of [-8,-5,-2]){
   const z=18+(y+13.95)*8/12-.7;
   assert.ok(wall([13.7,y,z],[-1,0,0]),`open right gable at 13,${y},${z}`);
  }
 });
 if(id==='e')await test('e existing exposed gable faces have outward cladding after upload',()=>{
  const sections=R.tuckedSections(R.mitredSections(R.joinedSections(b.roof.sections)),b.levels,b.roof.sections);
  let checked=0;
  for(let i=0;i<sections.length;i++){
   const s=sections[i];if(!['gable','hip'].includes(s.kind))continue;
   const vs=R.gableEnds(sections,i,10.5),axis=s.ridge==='y'?1:0;
   for(let j=0;j<vs.length;j+=9){
    for(const weights of [[1/3,1/3,1/3],[.1,.1,.8],[.1,.8,.1],[.8,.1,.1],[.45,.45,.1],[.45,.1,.45],[.1,.45,.45]]){
     const c=[0,1,2].map(k=>weights.reduce((sum,w,n)=>sum+w*vs[j+n*3+k],0)),dir=[0,0,0];
     // Ordinary houses reserve .08 ft below the roof for the fascia clearance.
     if(R.heightAt([s],c[0],c[1])-c[2]<.1)continue;
     // Probe solid cladding, outside real apertures and their .2 ft casing.
     // Window trim is correctly the first visible hit near a window head.
     if(b.openings.some(o=>{
      if(!o.wall)return false;
      const w=b.walls.find(w=>w.id===o.wall),dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],l=Math.hypot(dx,dy);
      const along=((c[0]-w.from[0])*dx+(c[1]-w.from[1])*dy)/l;
      const across=Math.abs((c[0]-w.from[0])*dy-(c[1]-w.from[1])*dx)/l;
      const floor=b.levels.find(v=>v.id===w.level).elevation;
      return across<.3&&Math.abs(along-o.at)<o.width/2+.2&&c[2]>floor+o.sill-.2&&c[2]<floor+o.head+.2;
     }))continue;
     dir[axis]=Math.abs(c[axis]-s.rect[axis])<1e-5?1:-1;
     assert.ok(wall(c.map((v,k)=>v-dir[k]*.5),dir),`${s.id} infill missing at ${c}`);checked++;
    }
   }
  }
  assert.ok(checked>=10);console.log('GABLE_PROBES '+checked);
 });
 }finally{disposeBuiltTwin(out);}
}
console.log(`${passed} geometry checks passed; ${failed} failed`);if(failed)process.exitCode=1;
"""


def main():
    houses = []
    with tempfile.TemporaryDirectory(prefix='chauffeur_template_geometry_') as scratch, patch.object(twin_store, 'DATA_DIR', scratch):
        for label in 'bce':
            data = (ROOT / f'tests/fixtures/neighbourhood_template_suburban_1990s_{label}.house.json').read_bytes()
            saved = twin_house_saves.upload(data, None)
            assert not saved['notes'], saved['notes']
            document = twin_house_saves.download(saved['save']['id'])
            model, _, notes = twin_house_saves._normalize(document)  # load() repeats this validation.
            assert not notes, notes
            houses.append(dict(id=label, plan=flatten(model)))
        kit = json.loads((ROOT / 'static/twin/neighbourhood/kits/neo_traditional.json').read_text(encoding='utf-8'))
        for tid in kit.get('templates', []):
            data = (ROOT / f'tests/fixtures/neighbourhood_template_{tid}.house.json').read_bytes()
            saved = twin_house_saves.upload(data, None)
            assert not saved['notes'], saved['notes']
            model, _, notes = twin_house_saves._normalize(twin_house_saves.download(saved['save']['id']))
            assert not notes, notes
            houses.append(dict(id=tid, plan=flatten(model)))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8')).items()}
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), houses=houses, kit=kit), timeout=180)
    print(output)
    assert code is not None, 'Node is required'
    return code


if __name__ == '__main__':
    sys.exit(main())
