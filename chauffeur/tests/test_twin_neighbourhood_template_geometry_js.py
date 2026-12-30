"""Photo defect probes after house_capture's upload/flatten path; scratch in TEMP."""
import json
from copy import deepcopy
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
from tools.neighbourhood_template import compile_trace
from test_twin_neighbourhood_template_proof_js import GATES

DRIVER = LOADER.split('const {houseTypes', 1)[0] + r"""
const THREE=await import('three');
const R=await import(file('static/twin/twin_roof.js'));
const {sunPosition}=await import(file('static/twin/sky/ephemeris.js'));
const {modelDirection}=await import(file('static/twin/sky/look.js'));
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {bakeType,disposeBuiltTwin,extractExterior}=await import(file('static/twin/neighbourhood/bake.js'));
const ft=.3048;
""" + GATES + r"""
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
 if(id==='neo_traditional_c')await test(id+' both gable apertures have exposed glass',()=>{
  const openings=b.openings.filter(o=>o.section==='main-gable'&&o.kind==='window');
  assert.deepEqual(openings.map(o=>o.id).sort(),['derived-front-upper-pair-rear','front-upper-pair']);
  const slots=extractExterior(out,plan,'high');
  try{for(const o of openings){
   const section=b.roof.sections.find(s=>s.id===o.section),front=o.gable==='front';
   const y=section.rect[front?1:3],outward=front?-1:1,z=section.plate+o.sill+(o.head-o.sill)*.27;
   for(const [offset,expected] of [[-.25,'pane'],[.25,'pane'],[0,'window_frame']]){
    const [first]=ray([o.x+offset*o.width,y+outward,z],[0,-outward,0]);
    const ranges=first?.object.userData.snapRanges||first?.object.geometry.userData.snapRanges||[];
    const part=ranges.find(r=>first.faceIndex*3>=r.start&&first.faceIndex*3<r.start+r.count)||first?.object.userData;
    assert.equal(part?.pieceId,o.id,o.id+' owns the first visible face');
    assert.equal(part?.part,expected,o.id+' exposes two glazed units with a centre frame');
   }
   assert.ok(Object.values(slots).some(g=>g.userData.slot.slot==='glass'
     &&g.userData.partRanges.some(r=>r.openingId===o.id&&r.count>=3)),o.id+' survives the street bake as glass');
  }}finally{Object.values(slots).forEach(g=>g.dispose());}
 });
 if(id.startsWith('minimal-dormer')){
  await test(id+' raised knee storey and walled dormer keep the front carrier continuous',async()=>{
   const {bakeType}=await import(file('static/twin/neighbourhood/bake.js'));
   for(const neighbour of [false,true]){
    const p=structuredClone(plan);if(neighbour)p.neighbourhoodType={template:'minimal-dormer'};
    const baked=await bakeType(p,input.kit,'high');
    try{
     const world=structuredClone(p),body=world.buildings[0],base=body.base;
     for(const l of body.levels)l.elevation=Math.fround((l.elevation+base)*ft)/ft;
     for(const s of body.roof.sections)s.plate+=base;body.base=0;
     world.buildings[0].walls=body.walls.filter(w=>w.id==='main-w0');
     continuity(baked.source,world,'minimal-dormer '+neighbour);
     const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
     try{
      const skins=Object.values(baked.source).filter(g=>['cladding','walls'].includes(g.userData.slot.slot)).map(g=>new THREE.Mesh(g,material));
      for(const x of [-6,-3,0,3])for(const z of id.endsWith('knee')?[11.45,11.49]:[9.05,9.15,9.5,9.95])
       assert.ok(new THREE.Raycaster(new THREE.Vector3(x*ft,(z+base)*ft,16.7*ft),new THREE.Vector3(0,0,-1),0,1.5*ft).intersectObjects(skins,false).length,`under dormer band ${x},${z}, neighbour=${neighbour}`);
     }finally{material.dispose();}
    }finally{baked.dispose();}
   }
  });
  continue;
 }
 await test(id+' uploaded exterior walls close the inter-storey band',()=>{
  let checked=0;
  for(const w of b.walls.filter(w=>w.exterior)){
   const l=b.levels.find(l=>l.id===w.level),next=b.levels.filter(n=>n.elevation>l.elevation).sort((a,c)=>a.elevation-c.elevation)[0];
   if(!next||next.elevation<=l.elevation+w.height)continue;
   const dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],len=Math.hypot(dx,dy),nx=dy/len,ny=-dx/len;
   for(const fraction of [.07,.17,.29,.43,.57,.71,.83,.93]){
    const x=w.from[0]+dx*fraction,y=w.from[1]+dy*fraction;
    // A setback has no upper storey over this wall and needs no floor band.
    const continues=b.walls.some(v=>v.exterior&&v.level===next.id&&Math.abs((x-v.from[0])*(v.to[1]-v.from[1])-(y-v.from[1])*(v.to[0]-v.from[0]))<.001
     &&(x-v.from[0])*(x-v.to[0])+(y-v.from[1])*(y-v.to[1])<=0);
    if(!continues)continue;
    for(const f of [.1,.5,.9]){
     const z=l.elevation+w.height+(next.elevation-l.elevation-w.height)*f;
     const hits=ray([x+nx*.7,y+ny*.7,z],[-nx,-ny,0],1.5);
     assert.ok(hits.some(h=>['siding','interior_wall'].includes(h.object.material.name)),`${w.id} band hole at ${x},${y},${z}`);checked++;
    }
   }
  }
  console.log('BAND_PROBES '+id+' '+checked);
 });
 if(/^(contemporary_farmhouse|craftsman|colonial|mid_century|modern_box|ranch|neo_traditional|raised_ranch|shingle_cottage|split_level|suburban_garage)_/.test(id))await test(id+' uploaded roof covers every exterior wall run',()=>{
  for(const w of b.walls.filter(w=>w.exterior)){
   const dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],len=Math.hypot(dx,dy);
   for(const f of [.17,.5,.83]){
    // Slightly inside the wall avoids an exact float32 eave edge. This also
    // catches C's narrow right projection beyond its main bearing rectangle.
    const x=w.from[0]+dx*f-dy/len*.1,y=w.from[1]+dy*f+dx/len*.1;
    assert.ok(ray([x,y,100],[0,0,-1],150).some(h=>h.object.material.name==='roof'),w.id+' has no roof cover');
   }
  }
 });
 if(id==='suburban_garage_c')await test(id+' uploaded dormer windows expose glass above the skirt',()=>{
  assert.ok(!b.openings.some(o=>o.wall==='upper-w0'),'the main upper front stays blank');
  for(const openingId of ['left-dormer-window','right-dormer-window']){
   const o=b.openings.find(o=>o.id===openingId),w=b.walls.find(w=>w.id===o.wall);
   const l=b.levels.find(l=>l.id===w.level);
   const [hit]=ray([w.from[0]+o.at+o.width*.17,w.from[1]-1,l.elevation+o.sill+.8],[0,1,0]);
   assert.ok(hit,openingId+' exposed aperture');
   const ranges=hit.object.userData.snapRanges||hit.object.geometry.userData.snapRanges||[];
   const part=ranges.find(r=>hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count)||hit.object.userData;
   assert.equal(part.pieceId,openingId);
   assert.equal(part.part,'pane');
  }
 });
 if(id==='suburban_garage_c')await test(id+' upper front and gable have one plaster face behind the dormers',()=>{
  const w=b.walls.find(w=>w.id==='upper-w0');
  const front=w.from[1]-w.thickness/2;
  for(const [split,z] of [[3.5,18],[13,18],[13,20],[19.5,20],[29,20]]){
   for(const offset of [-.02,0,.02]){
    const [hit]=ray([w.from[0]+split+offset,front-.3,z],[0,1,0],.4);
    assert.equal(hit?.object.material.name,'siding',`plaster at former split ${split}, z=${z}, offset=${offset}`);
    assert.ok(Math.abs(hit.distance/ft-.3)<1e-5,'the wall and gable stay on the same face');
   }
  }
 });
 if(id==='suburban_garage_b')await test(id+' entry post is visible beside the garage from the street',()=>{
  const porch=b.porches.find(p=>p.id==='entry-stoop'),post=porch.columns[0];
  const dx=1.9,dy=1.7,length=Math.hypot(dx,dy);
  for(const z of [1,4,7]){
   const [hit]=ray([post.at[0]-dx,post.at[1]-dy,z],[dx/length,dy/length,0],length);
   assert.ok(hit,'entry post has a face at '+z+' ft');
   const ranges=hit.object.userData.snapRanges||hit.object.geometry.userData.snapRanges||[];
   const part=ranges.find(r=>hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count)||hit.object.userData;
   assert.equal(part.kind,'porch_post','the post is visible ahead of the garage corner');
   assert.equal(part.part,'column');
  }
 });
 if(id==='suburban_garage_b')await test(id+' uploaded garage wall and soffit close the street bake',async()=>{
  const upper=b.walls.find(w=>w.id==='upper-w0'),garage=b.walls.find(w=>w.id==='garage-w0');
  const upperFront=upper.from[1]-upper.thickness/2;
  const garageFront=garage.from[1]-garage.thickness/2;
  const slab=b.levels.find(l=>l.id===upper.level).elevation-.8;
  const bake=await bakeType(plan,input.kit,'high');
  const material=new THREE.MeshBasicMaterial();
  try{
   const skin=Object.values(bake.source).filter(g=>['cladding','walls','trim'].includes(g.userData.slot.slot))
    .map(g=>new THREE.Mesh(g,material));
   const streetRay=([x,y,z],[dx,dy,dz],far)=>new THREE.Raycaster(
    new THREE.Vector3(x*ft,(z+b.base)*ft,-y*ft),new THREE.Vector3(dx,dz,-dy),0,far*ft)
    .intersectObjects(skin,false);
   for(const f of [.02,.17,.43,.71,.98]){
    const x=upper.from[0]+(upper.to[0]-upper.from[0])*f;
    assert.ok(streetRay([x,upperFront-.5,slab-.17],[0,1,0],garageFront-upperFront+.51).length,'garage plate at '+x);
    assert.ok(streetRay([x,upperFront+.75,slab-.5],[0,0,1],.51).length,'street soffit at '+x);
   }
  }finally{material.dispose();bake.dispose();}
 });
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
 if(!['b','c','e'].includes(id))continue;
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
        for label in 'abcde':
            data = (ROOT / f'tests/fixtures/neighbourhood_template_suburban_1990s_{label}.house.json').read_bytes()
            saved = twin_house_saves.upload(data, None)
            assert not saved['notes'], saved['notes']
            document = twin_house_saves.download(saved['save']['id'])
            model, _, notes = twin_house_saves._normalize(document)  # load() repeats this validation.
            assert not notes, notes
            houses.append(dict(id=label, plan=flatten(model)))
        for style in ('neo_traditional', 'suburban_garage', 'craftsman', 'contemporary_farmhouse',
                      'modern_box', 'split_level', 'raised_ranch', 'mid_century', 'colonial',
                      'ranch', 'shingle_cottage', 'cape_cod', 'dutch_colonial', 'bungalow', 'tudor_revival', 'foursquare', 'farmhouse', 'transitional', 'modern_prairie', 'prairie', 'saltbox'):
            kit_path = ROOT / f'static/twin/neighbourhood/kits/{style}.json'
            kit = json.loads(kit_path.read_text(encoding='utf-8'))
            for tid in kit['templates']:
                data = (ROOT / f'tests/fixtures/neighbourhood_template_{tid}.house.json').read_bytes()
                saved = twin_house_saves.upload(data, None)
                assert not saved['notes'], saved['notes']
                model, _, notes = twin_house_saves._normalize(twin_house_saves.download(saved['save']['id']))
                assert not notes, notes
                houses.append(dict(id=tid, plan=flatten(model)))
        outline = [[0, 0], [28, 0], [28, 32], [0, 32]]
        dormer = [[6, 0], [20, 0], [20, 12], [6, 12]]
        trace = dict(id='minimal_dormer', **{'class': 'rectangle'}, source={},
                     footprint=outline, base=2, wall_footprints=True, materials={}, porches=[], gable_openings=[],
                     fixed_axes=['x'], elastic=dict(y=[[20, 30]]), max_stretch=.1,
                     levels=[dict(id='main', elevation=0, ceiling=9, outline=outline),
                             dict(id='upper', elevation=10, ceiling=1.5, half=True, outline=outline),
                             dict(id='dormer', elevation=10, ceiling=8, half=True, outline=dormer)],
                     openings={'main-w0': [dict(id='front-window', kind='window', at=4, width=3, sill=2, head=7)]},
                     roof_sections=[dict(id='parent', level='main', kind='gable', rect=[0, 0, 28, 32], ridge='x', plate=9, pitch=9, overhang=.75),
                                    dict(id='front-dormer', level='dormer', roof_group='front-dormer', kind='gable', rect=[6, 0, 20, 12], ridge='y', plate=18, pitch=6, overhang=.75)])
        knee = deepcopy(trace)
        knee['wall_heights'] = {**{f'main-w{i}': 11.5 for i in range(4)},
                                **{f'upper-w{i}': 8 for i in range(4)}}
        knee['levels'][2]['outline'] = [[6, -4], [20, -4], [20, 12], [6, 12]]
        knee['roof_sections'][0].update(level='upper', plate=11.5)
        knee['roof_sections'][1]['rect'] = [6, -4, 20, 12]
        for label, case in [('minimal-dormer', trace), ('minimal-dormer-knee', knee)]:
            plan = compile_trace(case)['plan']
            document = json.loads((ROOT / 'tests/fixtures/neighbourhood_template_neo_traditional_d.house.json').read_text(encoding='utf-8'))
            document['model'] = plan
            saved = twin_house_saves.upload(json.dumps(document).encode(), None)
            assert not saved['notes'], saved['notes']
            houses.append(dict(id=label, plan=flatten(twin_house_saves.download(saved['save']['id'])['model'])))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8')).items()}
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), houses=houses, kit=kit), timeout=180)
    print(output)
    assert code is not None, 'Node is required'
    return code


if __name__ == '__main__':
    sys.exit(main())
