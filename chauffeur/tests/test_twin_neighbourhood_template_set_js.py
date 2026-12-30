"""Every attributed template: normalize, real build, rigid details and bake gates.

Plain script; Node and Python scratch are confined to TEMP.
"""
import json
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.twin_plan import normalize
from tools.neighbourhood_template import compile_trace, derive_openings, stretch_value
from twin_template_elastic import CHECKS
from test_twin_neighbourhood_template_proof_js import GATES
from twin_neighbourhood_template_gate import DRIVER_SETUP, HORIZONTAL_RAYS, run_template_shards

# Photo evidence, deliberately independent of the trace compiler. Cross gables
# are named because a main street-facing gable is not itself a cross gable.
EVIDENCE = {
    'saltbox_a': dict(garage=[9,9], dormers=[], cross=[], columns=6, storeys=3, roofs=['gable','shed','shed','shed','shed','shed'], reference_author='Transformations, Inc. via U.S. DOE'),
    'modern_prairie_a': dict(garage=[16], dormers=[], cross=[], columns=5, storeys=2,
                            roofs=['gable','gable','gable','hip','shed'], front_rail=['front-porch'],
                            reference_author='Thrive Home Builders via U.S. DOE'),
    'prairie_a': dict(garage=[], dormers=['front-dormer'], cross=[], columns=2, storeys=3,
                     roofs=['hip','hip','hip','hip'], photo_author='Ian Poellet'),
    'transitional_a': dict(garage=[16], dormers=[], cross=['middle-cross'], columns=4, storeys=2,
                            roofs=['gable', 'gable', 'hip', 'shed'], reference_author='Thrive Home Builders via U.S. DOE'),
    'transitional_d': dict(garage=[16], dormers=[], cross=[], columns=3, storeys=2,
                            roofs=['hip', 'hip', 'hip', 'hip', 'hip'], front_rail=['front-porch'],
                            reference_author='Noyes Development Co. via U.S. DOE'),
    'farmhouse_a': dict(garage=[], dormers=[], cross=['front-cross'], columns=1, storeys=2,
                        photo_author='Ian Poellet', roofs=['gable', 'gable', 'gable', 'gable']),
    'foursquare_a': dict(garage=[], dormers=['front-dormer'], cross=[], columns=7, storeys=3,
                         photo_author='Warren LeMay', cc0=True, roofs=['hip', 'hip', 'hip']),
    'tudor_revival_a': dict(garage=[], dormers=[], cross=['front-cross', 'entry-cross'],
                           columns=0, storeys=1, photo_author='Ian Poellet', estimated_openings=11,
                           roofs=['gable', 'gable', 'gable', 'gable']),
    'bungalow_a': dict(garage=[], dormers=['front-dormer'], cross=['porch-cross'],
                       columns=2, storeys=2, photo_author='Ian Poellet', estimated_openings=10,
                       roofs=['gable', 'gable', 'gable', 'shed']),
    'cape_cod_a': dict(garage=[], dormers=['left-dormer', 'right-dormer'], cross=[],
                       columns=0, storeys=2, photo_author='Ian Poellet', estimated_openings=9),
    'dutch_colonial_a': dict(garage=[], dormers=['front-dormer'], cross=[],
                             columns=0, storeys=2, photo_author='Ian Poellet',
                             roofs=['flat', 'gable', 'gable', 'shed'], front_rail=['wing-rail']),
    'shingle_cottage_b': dict(garage=[16], dormers=[], cross=['bay-cross', 'entry-cross'],
                              columns=0, storeys=2, front_rail=['garage-balcony'],
                              photo_author='Carl Nurmi / Cascade Painting and Restoration',
                              estimated_openings=8),
    'ranch_b': dict(garage=[], dormers=[], cross=['front-cross'], columns=0, storeys=1,
                    roofs=['gable', 'gable', 'gable'], photo_author='Michael Barera'),
    'colonial_c': dict(garage=[16], dormers=[], cross=[], columns=4, storeys=2,
                       roofs=['flat', 'gable', 'gable'], front_rail=['portico-balustrade'],
                       photo_author='Brookeln (Wikimedia Commons)', public_domain=True),
    'mid_century_b': dict(door_styles=['full_lite', 'flush', 'flush'], garage=[], dormers=[], cross=[], columns=0, storeys=2,
                         roofs=['flat', 'flat'], photo_author='Djharrity (Wikimedia Commons)'),
    'mid_century_a': dict(door_style='flush', garage=[15], dormers=[], cross=[], columns=1, storeys=1,
                         roofs=['flat', 'flat', 'flat', 'gable'], photo_author='User:Los Angeles (Wikimedia Commons)'),
    'raised_ranch_a': dict(door_style='six_panel', garage=[8, 16], dormers=[], cross=[], columns=1, storeys=2,
                           roofs=['hip', 'hip', 'hip', 'shed', 'shed'],
                           photo_author='Carl Nurmi / Cascade Painting and Restoration', entry='upper'),
    'raised_ranch_b': dict(door_style='six_panel', garage=[8, 8], dormers=[], cross=[], columns=0, storeys=2,
                           roofs=['gable'], photo_author='Rick Obst', entry='split'),
    'split_level_a': dict(door_style='six_panel', garage=[16], dormers=[], cross=[], columns=4, storeys=1,
                          roofs=['gable', 'gable', 'gable', 'shed'], photo_author='Carl Nurmi / Cascade Painting and Restoration',
                          stagger=dict(high=['upper-left-slider', 'upper-right-slider'], low=['loggia-picture'],
                                       lower='lower-visible-slider', eaves=['bedroom-gable', 'arcade-shed'])),
    'split_level_b': dict(door_style='flush', garage=[8, 8], dormers=[], cross=[], columns=0, storeys=2,
                          roofs=['gable', 'gable', 'shed', 'shed', 'shed'], photo_author='Rick Obst',
                          stagger=dict(high=['bedroom-slider', 'side-clerestory'], low=['living-pair', 'living-return'],
                                       eaves=['bedroom-gable', 'living-hip'])),
    'split_level_c': dict(door_style='six_panel', garage=[8, 8], dormers=[], cross=[], columns=0, storeys=2,
                          roofs=['hip', 'hip', 'hip', 'hip', 'shed', 'shed'], photo_author='Rick Obst',
                          stagger=dict(high=['bedroom-1', 'bedroom-2', 'bedroom-3'],
                                       low=['living-slider-1', 'living-slider-2', 'living-slider-3'],
                                       bank_span=15, eaves=['bedroom-hip', 'living-hip'])),
    'modern_box_a': dict(door_style='fifteen_lite', garage=[16], dormers=[], cross=[], columns=2, storeys=2,
                         roofs=['shed', 'shed', 'shed', 'shed'],
                         front_rail=['front-porch'], reference_author='Thrive Home Builders via U.S. DOE'),
    'modern_box_b': dict(door_style='full_lite', garage=[], dormers=[], cross=[], columns=2, storeys=2,
                         roofs=['gable', 'shed', 'shed', 'shed', 'shed'],
                         reference_author='Boulder ZED Design Build via U.S. DOE'),
    'contemporary_farmhouse_a': dict(garage=[16], dormers=[], cross=['front-cross'], columns=4,
                                    gable_finish={'front-cross': 'board_and_batten'},
                                    storeys=2, reference_author='Thrive Home Builders via U.S. DOE'),
    'contemporary_farmhouse_b': dict(garage=[16], dormers=[], cross=['left-cross'], columns=3,
                                    gable_finish={'left-cross': 'lap_siding_smooth'}, front_rail=['inset-porch'],
                                    storeys=2, reference_author='Thrive Home Builders via U.S. DOE'),
    'contemporary_farmhouse_c': dict(garage=[9, 9], dormers=[], cross=['left-cross', 'right-cross'], columns=6,
                                    gable_finish=dict.fromkeys(['left-cross', 'right-cross'], 'board_and_batten'),
                                    front_rail=['front-porch'],
                                    storeys=2, reference_author='Fireside Home Construction LLC via U.S. DOE'),
    'craftsman_a': dict(garage=[16], dormers=[], cross=['front-cross', 'entry-cross'], columns=4,
                        front_rail=['front-porch'],
                        storeys=2, reference_author='Thrive Home Builders via U.S. DOE'),
    'craftsman_b': dict(garage=[16], dormers=[], cross=['bay-cross'], columns=4,
                        gable_finish={'bay-cross': 'board_and_batten'}, front_rail=['left-entry', 'right-wrap'],
                        storeys=2, reference_author='Thrive Home Builders via U.S. DOE'),
    'craftsman_c': dict(garage=[16], dormers=[], cross=['left-cross'], columns=2,
                        gable_finish={'left-cross': 'board_and_batten'}, front_rail=['right-porch'],
                        storeys=2, reference_author='Philgreen Construction / Revive Properties via U.S. DOE'),
    'craftsman_d': dict(garage=[], dormers=[], cross=[], columns=2,
                        storeys=1, reference_author='Forge Craft Architecture + Design via U.S. DOE'),
    'neo_traditional_a': dict(garage=[9, 16], dormers=[], cross=['front-cross'], columns=1),
    'neo_traditional_b': dict(garage=[], dormers=['front-dormer'], cross=[], columns=3),
    'neo_traditional_c': dict(garage=[], dormers=['right-dormer'], cross=[], columns=4),
    'neo_traditional_d': dict(garage=[], dormers=[], cross=['left-cross-gable'], columns=5),
    'suburban_1990s_a': dict(garage=[9, 16], dormers=[], cross=['body-cross'], columns=4,
                           front_rail=['front-porch']),
    'suburban_1990s_b': dict(garage=[9, 9, 9], dormers=[], cross=[], columns=2),
    'suburban_1990s_c': dict(garage=[9, 9], dormers=['front-dormer'], cross=[], columns=0,
                           piers=['main-w2', 'main-w6']),
    'suburban_1990s_d': dict(garage=[9, 16], dormers=[], cross=['nested-cross', 'entry-cross'], columns=0),
    # The broad lower living roof is a continuous primary run. Its blank right
    # wall can lengthen; the upper attached gable and portico remain rigid.
    'suburban_1990s_e': dict(garage=[10], dormers=[], cross=['living-cross', 'upper-cross'], columns=2,
                           gable_finish=dict.fromkeys(['living-cross', 'upper-cross'], 'lap_siding_smooth')),
    'suburban_garage_a': dict(garage=[16], dormers=[], cross=['upper-cross'], columns=2),
    'suburban_garage_b': dict(garage=[16], dormers=[], cross=['left-cross', 'right-cross'], columns=1,
                             gable_finish=dict.fromkeys(['left-cross', 'right-cross'], 'lap_siding_smooth'),
                             reference_author='KB Home via U.S. DOE'),
    'suburban_garage_c': dict(garage=[16], dormers=['left-wall-dormer', 'right-wall-dormer'], cross=[], columns=2,
                             reference_author='One Sky Homes via U.S. DOE'),
}

# Evidenced limits of the authored elastic zones: garage runs and tight front
# units stay fixed. The independent optimizer below recomputes the safe range.
STRETCH_EXCEPTIONS = {
    'saltbox_a': (.087227398754, 'Both porches and the entry pediment remain rigid; three between-bay zones approach their compression limit while the shared roof depth stays fixed.'),
    'prairie_a': (.121846215384, 'Rear bay-side derived aperture retains its corner clearance; deep eaves, dormer and front porch remain rigid.'),
    'modern_prairie_a': (.151071464286, 'Fixed-width front, rear garage apertures keep their corner spacing while the rear depth zone compresses.'),
    'transitional_a': (.155979185442, 'The rear-only 9 ft depth zone collapses beyond this fit; the full porch and front gable stay rigid.'),
    'farmhouse_a': (.157170903733, 'Only the 8 ft rear depth zone stretches; the crossed front roofs and angled corners stay rigid.'),
    'foursquare_a': (.136363613636, 'The rear-only 6 ft depth zone collapses beyond this fit; dormer and porch stay rigid.'),
    'tudor_revival_a': (.099999983333,  'Only the rear wing depth zone, source y 42 to 48, stretches; the front roof joins stay rigid.'),
    'bungalow_a': (.11194027985, 'The 6 ft rear-wing depth zone collapses beyond this range; measured front and roof joins stay rigid.'),
    'cape_cod_a': (.1328903322, 'Two 2 ft cuts flank the rigid entry and both dormer/window stacks.'),
    'dutch_colonial_a': (.0357142857, 'A short depth cut keeps the rear shoulder beyond the wing at least 3 ft deep.'),
    'colonial_c': (.0467075345, 'The equal front banks and fixed portico leave two short cuts between shuttered windows.'),
    'neo_traditional_a': (.0617854986, 'main-w0 / left-front: 2 ft start corner; recessed entry porch and front cross stay rigid'),
    'neo_traditional_b': (.0094644409, 'side-attic: 1 ft parent-roof clearance on compression; fixed porch/dormer frontage and 11.5 ft knee plate'),
    'suburban_1990s_a': (.0785340445, 'garage-w0 / garage-double: 2 ft start corner; body-cross and wrap porch rigid'),
    'suburban_1990s_b': (.1281856298, 'garage-w0 / garage-1 / garage-2: 1 ft gap; porch and corner columns rigid'),
    'suburban_1990s_c': (.1777231092, 'main-w0 / wing-front: 2 ft start corner; both brick piers and walled dormer rigid'),
    'suburban_1990s_d': (.1138059894, 'main-w0 / wing-pair: 2 ft start corner; entry and nested gable depths rigid'),
    'suburban_1990s_e': (.1548207010, 'upper-w0 / upper-small-left: 2 ft start corner; upper-cross, portico and side step rigid'),
    'shingle_cottage_b': (.10058966, 'The fitted hip ridge stays between the tall ridge and 3 ft above the bay ridge.'),
}

DRIVER = DRIVER_SETUP + HORIZONTAL_RAYS + r"""
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));
function streetBatchDraws(source,body){
 const palette={wall:'#949088',trim:'#e6e4dd',roof:'#424449',door:'#343a40'};
 const material=new THREE.MeshStandardMaterial();
 const batch=createTypeBatches({assign:{probe:{type:'probe',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette}},
  records:[{id:'probe',outline:body.footprint}],height:()=>0,
  materialFor:()=>({material,colour:'#ffffff'})});
 try{
  batch.add({id:'probe'},{source,slots:Object.fromEntries(Object.entries(source).map(([k,g])=>[k,g.userData.slot])),dispose(){}});
  return batch.meshes.length;
 }finally{batch.dispose();material.dispose();}
}

const tri=g=>(g?.index?.count||g?.attributes.position.count||0)/3;
""" + GATES + CHECKS + r"""
const {gutterPlacement}=await import(file('static/twin/gutters.js'));
const {typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const {openingFloor}=await import(file('static/twin/twin_floors.js'));
const ft=.3048;

function groundSupport(source, body) {
 const floor=Math.min(...body.levels.map(level=>level.elevation));
 const outlines=body.levels.filter(level=>level.elevation===floor).map(level=>level.outline);
 const inside=point=>outlines.some(outline=>contains(outline,point));
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const height=(body.base||0)+floor;
 const supports=horizontalRayMeshes(Object.values(source).filter(g=>
  ['foundation','porch','cladding'].includes(g.userData.slot.slot)),material);
 const heights=height>.1?[.05,height/4,height/2,3*height/4,height-.01]:[.05];
 const misses=[];
 let rays=0;
 try{
  for(const wall of body.walls.filter(w=>w.exterior&&body.levels.some(l=>l.id===w.level&&l.elevation===floor))){
   const length=wallLength(wall), half=wall.thickness/2;
   const [dx,dy]=wall.to.map((v,i)=>(v-wall.from[i])/length);
   const apertures=body.openings.filter(o=>o.wall===wall.id&&!o.gable).map(o=>{
    const floor=height+openingFloor(body,wall,o.at).offset;
    return {low:o.at-o.width/2,high:o.at+o.width/2,sill:floor+o.sill,head:floor+o.head};
   });
   const at=u=>[wall.from[0]+u*dx,wall.from[1]+u*dy];
   const [mx,mz]=at(length/2);
   const outline=body.levels.find(level=>level.id===wall.level).outline;
   const sign=contains(outline,[mx+dy*.025,mz-dx*.025])?-1:1;
   const outward=new THREE.Vector3(sign*dy,0,sign*dx);
   const edge=(wall.footprint||[]).map(([x,z])=>[x-wall.from[0],z-wall.from[1]])
    .filter(([x,z])=>Math.abs(sign*(x*dy-z*dx)-half)<1e-5)
    .map(([x,z])=>x*dx+z*dy).sort((a,b)=>a-b);
   const start=edge.length===2?Math.max(0,edge[0]):0,end=edge.length===2?Math.min(length,edge[1]):length;
   const count=Math.ceil((end-start)/.65);
   const hit=(u,y)=>{
    const [x,z]=at(u),origin=new THREE.Vector3(x*ft,y,-z*ft).addScaledVector(outward,(half+.4)*ft);
    const ray=new THREE.Raycaster(origin,outward.clone().negate(),0,(half+.44)*ft);
    return ray.intersectObjects(supports.at(y),false).length;
   };
   for(let i=0;i<count;i++){
    const along=start+(end-start)*(i+.5)/count;
    const [x,z]=at(along);
    if(inside([x+dy*.025,z-dx*.025])===inside([x-dy*.025,z+dx*.025]))continue;
    for(const h of heights){
     if(apertures.some(o=>along>=o.low-1e-7&&along<=o.high+1e-7&&h>=o.sill-1e-7&&h<=o.head+1e-7))continue;
     rays++;
     // The baked vertices are Float32. At a panel seam, require hits on both
     // sides within .001 ft before treating a single miss as roundoff.
     const y=h*ft;
     if(!hit(along,y)&&!(hit(along-.001,y)&&hit(along+.001,y)))
      misses.push(`${wall.id}@${along.toFixed(2)}:${h.toFixed(2)}`);
    }
   }
  }
 }finally{supports.dispose();material.dispose();}
 return {rays,misses};
}

function foundationClearances(source, body) {
 const base=body.base||0,level=body.levels.reduce((a,b)=>a.elevation<=b.elevation?a:b);
 const lowered=body.rooms.filter(r=>r.level===level.id&&r.state!=='ghost'&&r.floor_offset_ft<0);
 if(!lowered.length)return {garage:0,porch:0};
 const position=[...bakedTriangles(source,'foundation',['foundation'])].flatMap(t=>
  t.points.flatMap(([x,y,z])=>[x*ft,z*ft,-y*ft]));
 assert.ok(position.length,'street foundation is available for clearance probes');
 const geometry=new THREE.BufferGeometry();
 geometry.setAttribute('position',new THREE.Float32BufferAttribute(position,3));
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const slab=new THREE.Mesh(geometry,material),down=new THREE.Vector3(0,-1,0);
 const high=base+level.elevation+.05;
 const clear=(x,y,low)=>{
  const ray=new THREE.Raycaster(new THREE.Vector3(x*ft,high*ft,-y*ft),down,0,(high-low)*ft);
  return !ray.intersectObject(slab,false).length;
 };
 let garage=0,porch=0;
 try{
  for(const room of lowered){
   const probe=(x,y)=>{
    garage++;
    assert.ok(clear(x,y,high-.04+room.floor_offset_ft),'slab above the lowered floor '+[room.id,x,y]);
   };
   const xs=room.polygon.map(p=>p[0]),ys=room.polygon.map(p=>p[1]);
   for(let x=Math.min(...xs)+.55;x<Math.max(...xs);x+=1.25)
    for(let y=Math.min(...ys)+.55;y<Math.max(...ys);y+=1.25)
     if([[-.3,0],[.3,0],[0,-.3],[0,.3]].every(([dx,dy])=>contains(room.polygon,[x+dx,y+dy])))
      probe(x,y);
   for(const o of body.openings.filter(o=>o.kind==='garage')){
    const w=body.walls.find(w=>w.id===o.wall&&w.level===level.id);
    if(!w)continue;
    const [dx,dy]=w.to.map((v,i)=>(v-w.from[i])/wallLength(w));
    for(const f of [-.4,0,.4]){
     const station=o.at+f*o.width,[x,y]=w.from.map((v,k)=>v+station*[dx,dy][k]);
     for(const n of [-1,1]){
      const distance=n*(w.thickness/2+.05),px=x-dy*distance,py=y+dx*distance;
      if(contains(room.polygon,[px,py]))probe(px,py);
     }
    }
   }
  }
  for(const slot of ['porch','foundation'])for(const {points} of bakedTriangles(source,slot,['porch-floor','stair:tread','stair:riser'])){
   const [a,b,c]=points;
   if(Math.max(b[2],c[2],a[2])-Math.min(b[2],c[2],a[2])>1e-5||a[2]>=high-.01)continue;
   if((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])<=0)continue;
   const [x,y]=a.map((v,i)=>(v+b[i]+c[i])/3);
   porch++;
   assert.ok(clear(x,y,a[2]+.01),'slab above a porch or tread '+[x,y,a[2]]);
   // Scan the face interior as well: two triangle centres alone miss a
   // raised foundation intruding at the edge of a large rectangular deck.
   const span=Math.max(...[a,b,c].flatMap(p=>[Math.hypot(p[0]-a[0],p[1]-a[1])])),steps=Math.max(2,Math.ceil(span/.5));
   for(let i=1;i<steps;i++)for(let j=1;j<steps-i;j++){
    const u=i/steps,v=j/steps,px=a[0]+u*(b[0]-a[0])+v*(c[0]-a[0]),py=a[1]+u*(b[1]-a[1])+v*(c[1]-a[1]),pz=a[2]+u*(b[2]-a[2])+v*(c[2]-a[2]);
    // A deck may lap into its bearing wall. That solid wall footprint is
    // not exposed walking surface (the portico on suburban_1990s_e does so).
    if(body.walls.some(w=>w.level===level.id&&w.footprint&&contains(w.footprint,[px,py])))continue;
    porch++;assert.ok(clear(px,py,pz+.01),'slab above porch face grid '+[px,py,pz]);
   }
  }
 }finally{geometry.dispose();material.dispose();}
 return {garage,porch};
}

const {porchRoofEdges}=await import(file('static/twin/porch_beams.js'));
function bungalowFaults(body) {
 const checks=[
  ['A1 single side/rear windows',()=>{
   for(const o of body.openings.filter(o=>o.kind==='window'&&o.wall!=='main-w0'&&!o.wall?.startsWith('front-dormer')))
    assert.ok(o.width<=4,o.id+' is wider than 4 ft');
  }],
  ['A2 supported side beams',()=>{
   const rows=porchRoofEdges(body,body.roof.sections,{fitPosts:true}).filter(r=>r.axis===0);
   assert.equal(rows.length,2,'both return beams exist');
   for(const row of rows)assert.ok(body.porches[0].columns.some(p=>
    Math.abs(row.line-p.at[0])<=p.size/2&&Math.abs(row.beamLow-p.at[1])<=p.size/2+.001),
    'free end over post '+[row.line,row.beamLow]);
  }],
  ['A3 porch roof inside side walls behind front',()=>{
   const porch=body.roof.sections.find(s=>s.id==='porch-cross');
   for(const [side,x]of [[3,porch.rect[0]],[1,porch.rect[2]]]){
    const over=porch.edges?.[side]?.overhang_ft??porch.overhang;
    const main=body.roof.sections.find(s=>s.id==='main-gable');
    assert.ok(side===3?x-over>=main.rect[0]:x+over<=main.rect[2],'porch side eave crosses main wall');
   }
  }]
 ];
 return checks;
}
async function tudorOverhangControl(street,overhang) {
 const plan=structuredClone(street),body=plan.buildings[0];
 const main=body.roof.sections.find(s=>s.id==='main-gable');
 const entry=body.roof.sections.find(s=>s.id==='entry-cross');
 main.overhang=overhang;
 main.edges[0]={...main.edges[0],overhang_ft:overhang};
 const bake=await bakeType(plan,input.kit,'high');
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(bake.source).map(g=>new THREE.Mesh(g,material));
 const misses=[];
 try{
  for(const side of [0,2])for(const dy of [-.9,-.5,-.1])for(const z of [7,7.3,7.55,7.8]){
   const x=entry.rect[side],y=main.rect[1]+dy,sign=side===0?-1:1;
   const start=new THREE.Vector3((x+sign*2)*ft,(z+body.base)*ft,-y*ft);
   const ray=new THREE.Raycaster(start,new THREE.Vector3(-sign,0,0),0,2.2*ft);
   if(!ray.intersectObjects(meshes).some(h=>h.object.geometry.userData.slot.slot==='roof'))misses.push({side,y,z});
  }
  console.log('TUDOR_OVERHANG_CONTROL '+JSON.stringify({overhang,misses}));
  assert.ok(misses.length>0,'an overhanging main eave must remove the entry side slab');
 }finally{material.dispose();bake.dispose();}
}

function tudorProfile(source,body,fit) {
 const main=body.roof.sections.find(s=>s.id==='main-gable');
 const entry=body.roof.sections.find(s=>s.id==='entry-cross');
 const cross=body.roof.sections.find(s=>s.id==='front-cross');
 const bounds=R.roofBounds({...entry,roof_frame:null});
 // Every front overhang tried must be rejected; .24 ft still opened slivers.
 for(const overhang of [.24,.3,1]){
  const altered=structuredClone(main);
  altered.edges[0]={...altered.edges[0],overhang_ft:overhang};
  const b=R.roofBounds({...altered,roof_frame:null});
  assert.ok(b[1]<main.rect[1]&&b[2]>bounds[0]&&b[0]<bounds[2], 'negative control covers entry '+overhang);
 }

 for(const roof of body.roof.sections.filter(s=>s.id.startsWith('main-'))){
  const b=R.roofBounds({...roof,roof_frame:null});
  assert.ok(b[1]>=main.rect[1] || b[2]<=bounds[0] || b[0]>=bounds[2], 'main front eave must not cover entry slab');
 }
 const peak=s=>R.sectionHeight(s,(s.rect[0]+s.rect[2])/2,(s.rect[1]+s.rect[3])/2);
 assert.ok(peak(cross)<=peak(main),'cross ridge stays under main ridge');
 assert.ok(main.rect[1]-entry.rect[1]>=2,'entry projects at least two feet');
 assert.ok(body.chimneys[0].height-body.base>=peak(main)+2,'chimney clears ridge');
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const cast=(a,b)=>{
  const v=p=>new THREE.Vector3(p[0]*ft,(p[2]+body.base)*ft,-p[1]*ft);
  const start=v(a),delta=v(b).sub(start);
  return new THREE.Raycaster(start,delta.clone().normalize(),0,delta.length()).intersectObjects(meshes);
 };
 let rays=0;
 try{
  for(const side of [0,2])for(const dy of [-.9,-.5,-.1])for(const z of [7,7.3,7.55,7.8]){
   const x=entry.rect[side],y=main.rect[1]+dy,sign=side===0?-1:1;
   assert.ok(cast([x+sign*2,y,z],[x-sign*.2,y,z]).some(h=>h.object.geometry.userData.slot.slot==='roof'),'entry side slab '+[side,dy,z]);
  }
  // Source coordinates translated by the compiler's centring offset.
  for(let x=17;x<=31;x+=.35)for(let z=5;z<=18;z+=.25){
   const target=[main.rect[0]+x,entry.rect[1]+.2,z];
   for(const dx of [0,-22,22,-30,30]){
    const hits=cast([target[0]+dx,entry.rect[1]-60,Math.abs(dx)===30?5.5:z],target);
    // Above the entry roof the ray continues to the main front face.
    const end=[target[0],(main.rect[1]+main.rect[3])/2,z];
    assert.ok(hits.length||cast([target[0]+dx,entry.rect[1]-60,Math.abs(dx)===30?5.5:z],end).length,'street shell '+[x,z,dx]);rays++;
   }
  }
  for(const id of ['entry-window','picture-window','front-pair'])windowFromStreet(cast,body,id,entry.rect[1]-60);
  const attic=body.openings.find(o=>o.id==='attic-window');
  const atticVisible=[.27,.43,.68].some(u=>[.33,.49,.64,.79].some(v=>{
   const x=attic.x+(u-.5)*attic.width,z=cross.plate+attic.sill+v*(attic.head-attic.sill);
   const [hit]=cast([x,entry.rect[1]-60,5.5-body.base],[x,cross.rect[1]+.12,z]);
   return hit?.object.geometry.userData.slot.slot==='glass'&&
    hit.object.geometry.userData.partRanges.some(r=>r.openingId===attic.id&&hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count);
  }));
  assert.ok(atticVisible,'attic glass visible');
  const door=body.openings.find(o=>o.id==='front-entry'),wall=body.walls.find(w=>w.id===door.wall);
  assert.ok(cast([wall.from[0]+door.at,entry.rect[1]-60,4],[wall.from[0]+door.at,wall.from[1]+.2,4]).some(h=>h.object.geometry.userData.slot.slot==='door'),'entry door visible');
  for(const roof of [cross,entry,body.roof.sections.find(s=>s.id==='rear-gable')]){
   for(let x=roof.rect[0]+.25;x<roof.rect[2];x+=.4)for(let z=roof.plate+.15;z<R.sectionHeight(roof,x,roof.rect[1])-.3;z+=.3)
    assert.ok(cast([x,roof.rect[1]-60,z],[x,roof.rect[1]+.3,z]).length,'closed front gable '+[roof.id,x,z]);
  }
  const join=(main.rect[1]+main.rect[3])/2,x=(cross.rect[0]+cross.rect[2])/2;
  assert.ok(Math.abs(cross.rect[3]-join)<1e-6,'cross roof ends at main ridge');
  for(const dy of [-.1,-.025,0,.025,.1])
   assert.ok(cast([x,join+dy,peak(main)+1],[x,join+dy,peak(main)-1])
    .some(h=>h.object.geometry.userData.slot.slot==='roof'),'closed ridge seam '+dy);
  console.log('TUDOR_PROFILE '+JSON.stringify({fit,rays}));
 }finally{material.dispose();}
}

function bungalowProfile(source,body,fit) {
 console.log('BUNGALOW_BATCH '+JSON.stringify({fit,draws:streetBatchDraws(source,body)}));
 for(const [,check]of bungalowFaults(body))check();
 const main=body.roof.sections.find(s=>s.id==='main-gable');
 const dormer=body.roof.sections.find(s=>s.id==='front-dormer');
 const porch=body.roof.sections.find(s=>s.id==='porch-cross');
 const peak=R.sectionHeight(main,0,(main.rect[1]+main.rect[3])/2);
 assert.ok(R.sectionHeight(dormer,(dormer.rect[0]+dormer.rect[2])/2,dormer.rect[3])<peak-.05,'dormer stays below ridge');
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const cast=(a,b)=>{
  const v=p=>new THREE.Vector3(p[0]*ft,(p[2]+body.base)*ft,-p[1]*ft);
  const start=v(a),delta=v(b).sub(start);
  return new THREE.Raycaster(start,delta.clone().normalize(),0,delta.length()).intersectObjects(meshes);
 };
 try{
  for(const id of ['dormer-left','dormer-right','picture-window'])windowFromStreet(cast,body,id,-42);
  const door=body.openings.find(o=>o.id==='front-entry'),wall=body.walls.find(w=>w.id===door.wall);
  const x=wall.from[0]+door.at;
  for(const z of [1,3,5,6]){
   const [hit]=cast([x,-60,5.5-body.base],[x,wall.from[1]+.12,z]);
   const range=hit?.object.geometry.userData.partRanges.find(r=>hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count);
   assert.ok(['door','glass'].includes(hit?.object.geometry.userData.slot.slot)&&
    Math.abs(-hit.point.z/ft-wall.from[1])<.35,'door or its upper glazing is visible at the entry plane');
  }
  const posts=body.porches[0].columns;
  assert.equal(posts.length,2);
  for(const post of posts)assert.ok(Math.abs(post.at[0]-(wall.from[0]+door.at))>door.width/2+post.size/2,'post clears door');
  for(let x=porch.rect[0]+.3;x<porch.rect[2];x+=.3){
   const top=R.sectionHeight(porch,x,porch.rect[1])-.3;
   for(let z=8.7;z<top;z+=.2)assert.ok(cast([x,porch.rect[1]-2,z],[x,porch.rect[1]+.3,z]).length,'closed porch face '+[x,z]);
  }
 }finally{material.dispose();}
}



function farmhouseProfile(source,body,fit) {
 const front=body.roof.sections.find(s=>s.id==='front-cross'),wing=body.roof.sections.find(s=>s.id==='wing-left'),right=body.roof.sections.find(s=>s.id==='wing-right');
 for(const [id,section] of [['front-cross',front],['wing-left',wing],['wing-right',right]])assert.ok(section,'farmhouse requires roof section '+id);
 const peak=s=>R.sectionHeight(s,(s.rect[0]+s.rect[2])/2,(s.rect[1]+s.rect[3])/2);
 assert.ok(peak(front)>=peak(wing)+4,'front ridge at least 4 ft above wing');
 assert.ok(Math.abs(peak(right)-peak(wing))<.01,'both wing parts share one ridge');
 // Only the porch part of the wing reaches the street: no skirt across the tall front.
 for(const s of [wing,right])for(let x=7.6;x<24;x+=.4){
  const bounds=R.roofBounds(s),x1=bounds[2]-(body.footprint[0][0]-9.7),y=bounds[1]-front.rect[1];
  assert.ok(x>x1||y>.25,s.id+' roof edge stops before the tall front');
 }
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide}),meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const point=(x,y,z)=>new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft);
 const cast=(a,b)=>{const o=point(...a),d=point(...b).sub(o);return new THREE.Raycaster(o,d.clone().normalize(),0,d.length()).intersectObjects(meshes);};
 const main=body.levels.find(l=>l.id==='main'),upper=body.levels.find(l=>l.id==='upper');
 const x0=body.footprint[0][0]-9.7,y0=upper.outline[0][1];
 try{
  // Sample outside both upper wall faces, relative to the stretched block.
  const xs=upper.outline.map(p=>p[0]),left=Math.min(...xs),rightWall=Math.max(...xs);
  for(const y of [front.rect[1],front.rect[3]])for(const [edge,sign] of [[left,-1],[rightWall,1]]){
   for(let offset=.3;offset<=1.4;offset+=.1)for(let x=edge+sign*offset,top=R.sectionHeight(front,x,(front.rect[1]+front.rect[3])/2)-.4,z=11;z<=top;z+=.15){
    const hits=cast([x,y-2,z],[x,y+.04,z]);
    assert.ok(!hits.some(h=>h.object.geometry.userData.slot.slot==='cladding'&&Math.abs(-h.point.z/ft-y)<.02),
     'no loose siding outside upper wall '+[x,y,z,fit]);
   }
  }
  // Looking up from the right: the wall top must reach the roof where the two roofs meet.
  for(const edge of [right.rect[1],right.rect[3]])for(const from of [5,20])for(let y=edge-.7;y<=edge+.7;y+=.04)for(let z=14.7;z<15.15;z+=.04){
   const a=[rightWall+12,y0+from,5.5-body.base],c=[rightWall+.25,y,z],far=c.map((v,i)=>v+(v-a[i])*.5),[h]=cast(a,far);
   assert.ok(h&&h.point.x/ft>rightWall+.2,'right wall top closed under the roofs '+[y,z,fit]);
  }
  // Close the triangular left porch end above its beam and below the rake.
  const wb=R.roofBounds(wing),midY=(wing.rect[1]+wing.rect[3])/2;
  for(const fraction of [.25,.4,.6,.75]){
   const y=wb[1]+(midY-wb[1])*fraction,top=R.sectionHeight(wing,wing.rect[0],y);
   for(let z=11;z<top-.3;z+=.3)assert.ok(cast([wing.rect[0]-3,y,z],[wing.rect[0]+.04,y,z]).length,
    'left porch end triangle is closed '+[y,z,fit]);
  }
  // The diagonal faces and their soffit must be real geometry, not a square footprint.
  for(const id of ['main-w1','main-w9']){
   const w=body.walls.find(w=>w.id===id);assert.ok(w&&w.from[0]!==w.to[0]&&w.from[1]!==w.to[1],id+' cut corner');
   const x=(w.from[0]+w.to[0])/2,y=(w.from[1]+w.to[1])/2;
   assert.ok(cast([x,y-.25,8.4],[x,y-.25,9.6]).some(h=>Math.abs(h.point.y/ft-body.base-8.5)<.01&&Math.abs(h.face.normal.y)>.9),'closed overhang soffit '+id);
  }
  const door=body.openings.find(o=>o.id==='front-entry'),wall=body.walls.find(w=>w.id===door.wall);
  for(const u of [-.25,0,.25])for(const v of [.25,.4,.7,.85]){
   const x=wall.from[0]+door.at+u*door.width,z=door.sill+v*(door.head-door.sill);
   const [h]=cast([x,y0-48,5.5-body.base],[x,wall.from[1]+.3,z]);
   assert.ok(h&&['door','glass'].includes(h.object.geometry.userData.slot.slot)&&Math.abs(-h.point.z/ft-wall.from[1])<.5,'glazed entry is visible through porch');
  }
  let rays=0;const misses=[];
  // Analytic front silhouette: left porch backs onto y4.5, upper front y0,
  // lower left facet y2.4..0. Sample across the roof/wall join from five street views.
  for(const side of [-30,-22,0,22,30])for(let localX=.06;localX<10;localX+=.19)for(let z=5.03;z<16;z+=.17){
   if(localX<5.9&&z>15.05)continue;
   const y=localX<5.9?4.5:z>=9.3?0:localX<9.7?2.4*(9.7-localX)/3.8:0;
   const target=[x0+localX,y0+y+.28,z],eye=Math.abs(side)===30?.8:5.5-body.base;
   if(!cast([x0+localX+side,y0-48,eye],target).length)misses.push([localX,z,side]);rays++;
  }
  assert.deepEqual(misses.slice(0,10),[],'street silhouette has no slit');
  // The left rear corner, side on: the wing must cover the rear wall's outer face.
  let inside=0;
  const corner=body.walls.find(w=>w.id==='upper-w2').from[1];
  for(const dy of [-10,10])for(let y=-1.9;y<.2;y+=.07)for(let z=9;z<10.2;z+=.12){
   const a=[x0-40,corner+y+dy,z],c=[x0-.24,corner+y,z],[h]=cast(a,[2*c[0]-a[0],2*c[1]-a[1],z]);
   const d=point(...c).sub(point(...a)).normalize();if(h&&h.face.normal.dot(d)>.02)inside++;
  }
  assert.ok(inside<=2,'left rear corner is closed: '+inside);
  console.log('FARMHOUSE_PROFILE '+JSON.stringify({fit,rays,draws:streetBatchDraws(source,body)}));
 }finally{material.dispose();}
}

function foursquareProfile(source,body,fit) {
 const main=body.roof.sections.find(s=>s.id==='main-hip'),dormer=body.roof.sections.find(s=>s.id==='front-dormer'),porch=body.roof.sections.find(s=>s.id==='porch-hip');
 assert.ok(body.levels.filter(l=>l.id!=='front-dormer').every(l=>l.outline.length===8),'two-storey 45 degree side bay');
 const eave=R.roofBounds(main)[2];
 for(const level of body.levels.filter(l=>l.id!=='front-dormer'))for(const p of level.outline)
  assert.ok(p[0]+.25<eave,'bay outer wall face stays inside main eave '+[level.id,p[0]+.25,eave,fit]);
 for(const s of [main,dormer,porch])assert.equal(s.kind,'hip');
 const peak=s=>R.sectionHeight(s,(s.rect[0]+s.rect[2])/2,(s.rect[1]+s.rect[3])/2);
 assert.ok(peak(dormer)<peak(main)-.3,'dormer peak below main peak');
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide}),meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const point=(x,y,z)=>new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft);
 const cast=(a,b)=>{const o=point(...a),d=point(...b).sub(o);return new THREE.Raycaster(o,d.clone().normalize(),0,d.length()).intersectObjects(meshes);};
 try{
  const front=body.walls.find(w=>w.id==='main-w0').from[1];
  assert.ok(R.sectionHeight(porch,(porch.rect[0]+porch.rect[2])/2,front)<13.3,'porch contact under upper sills');
  // The hidden rear of the porch hip must not show as an eave along the side walls.
  const b=R.roofBounds(porch),side=body.walls.filter(w=>w.id==='main-w0')[0];
  assert.ok(b[0]>=side.from[0]-.25&&b[2]<=side.to[0]+.25,'porch eaves stop at the side walls');
  for(const o of body.openings.filter(o=>o.wall==='upper-w0'||o.wall==='front-dormer-w0'))windowFromStreet(cast,body,o.id,front-42);
  const deck=body.porches[0],stair=deck.stairs[0];
  for(const c of deck.columns)assert.ok(Math.abs(c.at[0]-stair.at[0])>=stair.width_ft/2+c.size/2,'stairs clear every column');
  let rays=0;const misses=[];
  // Dense oblique street rays at both cheeks and the foot, including the exact parent intersection.
  for(const side of [-1,0,1])for(let x=dormer.rect[0]+.06;x<dormer.rect[2];x+=.22)for(let z=26.35;z<31.3;z+=.16){
   const y=dormer.rect[1],origin=[x+side*22,front-42,5.5-body.base];
   if(!cast(origin,[x,y+.35,z]).length)misses.push([side,x,y,z]);rays++;
  }
  assert.deepEqual(misses.slice(0,8),[],'dormer sides and foot are closed');
  console.log('FOURSQUARE_PROFILE '+JSON.stringify({fit,rays,draws:streetBatchDraws(source,body)}));
 }finally{material.dispose();}
}



function prairieProfile(source,body,fit,id) {
 const modern=id==='modern_prairie_a',roof=name=>body.roof.sections.find(s=>s.id===name);
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide}),meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const bands=horizontalRayMeshes(Object.values(source),material);
 const point=(x,y,z)=>new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft);
 const cast=(a,b)=>{const origin=point(...a),delta=point(...b).sub(origin);return new THREE.Raycaster(origin,delta.clone().normalize(),0,delta.length()).intersectObjects(Math.abs(a[2]-b[2])<1e-8?bands.at(origin.y):meshes);};
 assert.ok(Object.values(source).reduce((n,g)=>n+g.index.count/3,0)<25000,'full house under 25000 triangles');
 const x0=Math.min(...body.footprint.map(p=>p[0])),front=Math.min(...body.footprint.map(p=>p[1]));
 try {
  const porch=body.porches.find(p=>p.id==='front-porch'),stair=porch.stairs[0];
  assert.ok(porch.columns.every(c=>Math.abs(c.at[0]-stair.at[0])>(c.size+stair.width_ft)/2),'steps clear every pier or pedestal');
  if(modern){
   const main=roof('front-gable');
   for(let x=main.rect[0]+.15;x<main.rect[2];x+=.22){
    const top=R.sectionHeight(main,x,main.rect[1]);
    for(const z of [19.55,20.6,top-.3])if(z<top-.25)assert.ok(cast([x,front-3,z],[x,front+.4,z]).length,'front gable closes at band, glass and rakes '+[x,z,fit]);
   }
   const rear=roof('rear-gable');
   for(let x=main.rect[2]+.3;x<rear.rect[2]-.15;x+=.22){
    const top=R.sectionHeight(rear,x,rear.rect[1]);
    for(let z=15;z<top-.3;z+=.22)assert.ok(cast([x,front-3,z],[x,rear.rect[1]+.4,z]).length,'rear rake closes behind front eave '+[x,z,fit]);
   }
  }else{
   for(const pedestal of body.porches.filter(p=>p.id.startsWith('pedestal-'))){
    const lo=Math.min(...pedestal.polygon.map(p=>p[0])),hi=Math.max(...pedestal.polygon.map(p=>p[0]));
    assert.ok(hi<stair.at[0]-stair.width_ft/2||lo>stair.at[0]+stair.width_ft/2,'steps clear pedestal faces');
   }
   const main=roof('main-hip'),dormer=roof('front-dormer');
   assert.ok(main.overhang>=3,'main eave is at least three feet on all sides');
   assert.ok(dormer.plate-dormer.overhang*dormer.pitch/12>main.plate-main.overhang*main.pitch/12,'dormer eave above main eave');
   for(const side of [0,2])for(let y=dormer.rect[1]+.3;y<dormer.rect[3]-.3;y+=.3){
    const x=dormer.rect[side],sign=side===0?-1:1,low=R.sectionHeight(main,x,y),top=R.sectionHeight(dormer,x,y);
    for(let z=Math.max(low+.25,19.5);z<top-.3;z+=.22)assert.ok(cast([x+sign*3,y,z],[x-sign*.35,y,z]).length,'dormer cheeks close '+[side,y,z,fit]);
   }
  }
  for(const o of body.openings.filter(o=>!o.id.startsWith('derived-')&&o.kind==='window'))windowFromStreet(cast,body,o.id,front-(modern?8:20));
  const entry=body.openings.find(o=>o.id==='front-entry'),wall=body.walls.find(w=>w.id===entry.wall);
  const eye=5.5-body.base;
  assert.ok([.25,.45,.7].some(u=>{const x=wall.from[0]+entry.at+(u-.5)*entry.width,z=(entry.sill+entry.head)/2;
   const [h]=cast([x,front-20,eye],[x,wall.from[1]+.35,z+(z-eye)*.35/(wall.from[1]-front+20)]);
   return ['door','glass'].includes(h?.object.geometry.userData.slot.slot);
  }),'door visible from street eye height');
  for(const o of body.openings.filter(o=>!o.id.startsWith('derived-')&&o.wall?.startsWith('upper-'))){
   const w=body.walls.find(w=>w.id===o.wall),x=w.from[0]+o.at,sill=body.levels.find(l=>l.id===w.level).elevation+o.sill;
   for(const s of body.roof.sections.filter(s=>s.porch||s.id==='wing-hip')){const h=R.heightAt([s],x,w.from[1]);if(h!==null)assert.ok(h<sill,'porch/wing below every upper sill '+o.id);}
  }
  const misses=[];let rays=0;
  for(let px=modern?15:8;px<=(modern?35:28);px+=.3)for(let z=modern?9:6;z<=(modern?22:24);z+=.3){
   const x=x0+px;
   // Find the front boundary of the solid roof envelope at this x and height.
   let y=null;
   for(let depth=modern&&px>19.6&&px<25.5?1.5:0;depth<=18;depth+=.1){
    const py=front+depth;
    const roofs=body.roof.sections.filter(s=>!s.porch&&x>=s.rect[0]&&x<=s.rect[2]&&py>=s.rect[1]&&py<=s.rect[3]);
    if(roofs.some(s=>z<R.sectionHeight(s,x,py)-.28)){y=py;break;}
   }
   if(y===null)continue;
   for(const side of [-25,0,25]){rays++;if(!cast([x+side,front-30,z],[x,y+.4,z]).length)misses.push([px,z,side]);}
   rays++;if(!cast([x,front-10,eye],[x,y+.4,z]).length)misses.push([px,z,'up']);
  }
  assert.deepEqual(misses.slice(0,12),[],'dense street envelope has no holes');
  console.log('PRAIRIE_PROFILE '+JSON.stringify({id,fit,rays,draws:streetBatchDraws(source,body)}));
 }finally{bands.dispose();material.dispose();}
}

function transitionalProfile(source,body,fit) {
 const a=body.roof.sections.some(s=>s.id==='middle-cross'),id=a?'transitional_a':'transitional_d';
 const roof=id=>body.roof.sections.find(s=>s.id===id);
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const bands=horizontalRayMeshes(Object.values(source),material);
 const point=(x,y,z)=>new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft);
 const cast=(a,b)=>{const origin=point(...a),delta=point(...b).sub(origin);return new THREE.Raycaster(origin,delta.clone().normalize(),0,delta.length()).intersectObjects(Math.abs(a[2]-b[2])<1e-8?bands.at(origin.y):meshes);};
 const front=body.walls.filter(w=>w.exterior&&Math.abs(w.from[1]-w.to[1])<1e-6).sort((u,v)=>u.from[1]-v.from[1])[0].from[1];
 try {
  if(a){
   const middle=roof('middle-cross'),main=roof('main-gable');
   assert.ok(R.sectionHeight(middle,(middle.rect[0]+middle.rect[2])/2,middle.rect[1])-R.sectionHeight(main,(main.rect[0]+main.rect[2])/2,(main.rect[1]+main.rect[3])/2)>=2,'middle ridge is at least 2 ft taller');
   const porch=body.porches[0],stairs=porch.stairs[0];
   assert.ok(porch.columns.every(c=>Math.abs(c.at[0]-stairs.at[0])>(c.size+stairs.width_ft)/2),'steps clear every column');
   const gable=middle.rect[1];
   for(let x=middle.rect[0]+.1;x<middle.rect[2];x+=.25){
    const top=R.sectionHeight(middle,x,gable);
    for(const dz of [.2,.45,.8])assert.ok(cast([x,gable-3,top-dz],[x,gable+.3,top-dz]).length,'front gable closes to both rakes '+[x,top-dz,fit]);
   }
  }else{
   assert.ok(roof('tall-hip').plate-roof('middle-hip').plate>=1.5,'tall bay eave is at least 1.5 ft taller');
  }
  for(const o of body.openings.filter(o=>!o.id.startsWith('derived-')&&o.kind==='window'))windowFromStreet(cast,body,o.id,front-8);
  for(const o of body.openings.filter(o=>o.id==='front-entry'||o.id==='front-garage')){
   const w=body.walls.find(w=>w.id===o.wall),floor=body.levels.find(l=>l.id===w.level).elevation+(o.kind==='garage'?(body.rooms||[]).find(r=>r.id==='garage-floor')?.floor_offset_ft||0:0);
   const expected=o.kind==='garage'?['garage','glass']:['door','glass'];
   assert.ok([.22,.4,.65].some(u=>[.2,.45,.7].some(v=>{
    const x=w.from[0]+o.at+(u-.5)*o.width,z=floor+o.sill+v*(o.head-o.sill),eye=5.5-body.base;
    const [hit]=cast([x,front-20,eye],[x,w.from[1]+.2,z+(z-eye)*.2/(w.from[1]-front+20)]);
    return expected.includes(hit?.object.geometry.userData.slot.slot);
   })),o.id+' is visible from street eye height');
  }
  for(const o of body.openings.filter(o=>!o.id.startsWith('derived-')&&(o.wall.startsWith('upper-')||o.wall.startsWith('tall-')))){
   const w=body.walls.find(w=>w.id===o.wall),x=w.from[0]+o.at,z=body.levels.find(l=>l.id===w.level).elevation+o.sill;
   for(const s of body.roof.sections.filter(s=>s.porch||s.id==='garage-skirt')){
    const h=R.heightAt([s],x,w.from[1]);if(h!==null)assert.ok(h<z,'lower roof meets wall below upper sill '+o.id);
   }
  }
  const ox=-Math.min(...body.footprint.map(p=>p[0])),oy=a?-Math.min(...body.footprint.map(p=>p[1]))-.7:-Math.min(...body.footprint.map(p=>p[1]))-1.5;
  const misses=[];let rays=0;
  for(let px=a?8:12;px<=(a?33:27);px+=.3)for(let z=a?17:9;z<=26;z+=.3){
   const x=px-ox,y=(a?(px>=12.3&&px<=29.5?-.7:0):z<11.8?(px<14.4?3:0):px<14.4?-1.5:px<24.5?2:4.4)-oy;
   // The mass envelope ends at bearing walls; an overhanging roof alone is not a wall.
   let roofTop=Math.max(...body.roof.sections.filter(s=>x>=s.rect[0]-1e-6&&x<=s.rect[2]+1e-6&&y>=s.rect[1]-1e-6&&y<=s.rect[3]+1e-6).map(s=>R.sectionHeight(s,x,y)));
   // Ground walls remain part of the mass beneath a neighbouring porch eave.
   if(!a&&z<11.8){const contact=R.heightAt(body.roof.sections,x,y);if(contact!==null)roofTop=Math.max(roofTop,Math.min(11.8,contact));}
   if(z>roofTop-.28)continue;
   // The porch eave overhangs the skirt's end. Above the skirt's front edge there is
   // no wall, only its rising roof, so look as far as that surface. The
   // 11.8 ft ceiling is the underside of transitional_a's porch roof zone,
   // where the garage skirt ends; above it this skirt exception does not apply.
   const skirt=a?null:R.sectionHeight(roof('garage-skirt'),x,y),reach=z<11.8&&skirt!==null&&z>skirt?1:.35;
   for(const side of [-25,0,25]){
    const target=[x,y+reach,z],origin=[x+side,front-30,z];rays++;
    if(!cast(origin,target).length)misses.push([px,z,side]);
   }
   if(!a){rays++;if(!cast([x,front-10,5.5-body.base],[x,y+.35,z]).length)misses.push([px,z,'up']);}
  }
  if(!a){
   const tall=roof('tall-hip'),middle=roof('middle-hip'),x=tall.rect[2];
   // The attic side remains exposed behind the facade step until the main roof rises into it.
   for(let y=tall.rect[1]+.2;y<tall.rect[3]-.2;y+=.25){
    const low=R.sectionHeight(middle,x+.3,y),high=R.sectionHeight(tall,x-.25,y);
    if(low===null||high===null)continue;
    for(let z=low+.35;z<high-.35;z+=.25){rays++;if(!cast([x+12,y,z],[x-.35,y,z]).length)misses.push(['attic-side',y,z]);}
   }
  }
  assert.deepEqual(misses.slice(0,12),[],'dense street envelope has no holes at either step');
  console.log('TRANSITIONAL_PROFILE '+JSON.stringify({id,fit,rays,draws:streetBatchDraws(source,body)}));
 }finally{bands.dispose();material.dispose();}
}

function capeCodProfile(source, body, fit) {
 const [front,rear]=['front-slope','rear-slope'].map(id=>body.roof.sections.find(s=>s.id===id));
 const [left,street,right,ridge]=front.rect, back=rear.rect[3], mid=(left+right)/2;
 const peak=R.sectionHeight(front,mid,ridge);
 assert.ok(rear.plate-front.plate>=6,'rear eave is well above front eave');
 assert.ok(ridge<(street+back)/2,'ridge is ahead of mid-depth');
 assert.ok(Math.abs(peak-R.sectionHeight(rear,mid,ridge))<.00001,'the slope planes meet at the ridge');
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const point=(x,y,z)=>new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft);
 const cast=(a,b)=>{
  const origin=point(...a), delta=point(...b).sub(origin);
  return new THREE.Raycaster(origin,delta.clone().normalize(),0,delta.length()).intersectObjects(meshes);
 };
 try{
  for(const x of [left+.7,mid,right-.7]){
   const hits=cast([x,ridge,peak+1],[x,ridge,peak-.03]);
   assert.ok(hits.some(hit=>hit.object.geometry.userData.slot.slot==='roof'),'ridge is covered at '+x);
  }
  for(const x of [left,right]){
   const outside=x===left?-1:1;
   for(let y=street+.4;y<back-.4;y+=.4){
    const limit=R.sectionHeight(y<ridge?front:rear,x,y)-.28;
    for(const z of [limit,limit-.25,limit-.6]){
     assert.ok(cast([x+2*outside,y,z],[x-.04*outside,y,z]).length,
      'end wall stays closed below the rake '+[x,y,z,fit]);
    }
   }
  }
  for(const id of ['left-dormer','right-dormer']){
   const s=body.roof.sections.find(roof=>roof.id===id), x=(s.rect[0]+s.rect[2])/2;
   assert.ok(R.sectionHeight(s,x,s.rect[1])<peak-.8,id+' remains below ridge');
   windowFromStreet(cast,body,id+'-window',street);
  }
  const entry=body.openings.find(o=>o.id==='front-entry');
  const wall=body.walls.find(w=>w.id===entry.wall);
  entryFromStreet(source,body,entry,wall,entry.sill,'cape_cod_a',fit);
  const x=wall.from[0]+entry.at,y=(street+wall.from[1])/2;
  assert.ok(wall.from[1]-street>=1.4,'entry is set back from the front wall');
  assert.ok(Math.abs(wallLength(wall)-3.75)<.00001,'pilasters leave a 3.75 ft recess');
  for(const edge of [wall.from[0]-.5,wall.to[0]+.5]){
   for(const z of [.1,8]){
    assert.ok(cast([edge,street-1,z],[edge,street+.1,z]).some(hit=>
     hit.object.geometry.userData.slot.accent==='#eee9dd'),'painted pilaster reaches the eave');
   }
  }
  for(const edge of [wall.from[0],wall.to[0]])
   assert.ok(cast([x,y,4],[edge,y,4]).length,'recess return closes at '+edge);
  assert.ok(cast([x,y,7.4],[x,y,10.6]).length,'existing eave closes the top of the recess');
  assert.ok(cast([x,y,.3],[x,y,-.1]).length,'stoop closes the floor of the recess');
 }finally{material.dispose();}
}

function windowFromStreet(cast,body,id,street) {
 const o=body.openings.find(o=>o.id===id);
 const w=body.walls.find(w=>w.id===o.wall);
 const x=w.from[0]+o.at, y=w.from[1], eye=5.5-body.base;
 const panels=o.panels??1,floor=body.levels.find(l=>l.id===w.level).elevation;
 for(let panel=0;panel<panels;panel++){
  const found=[.27,.43,.68].some(u=>[.33,.49,.64,.79].some(v=>{
   const station=x+((panel+u)/panels-.5)*o.width,z=floor+o.sill+v*(o.head-o.sill);
   const [hit]=cast([station,street-18,eye],[station,y+.12,z+(z-eye)*.12/(y-street+18)]);
   const g=hit?.object.geometry;
   return g?.userData.slot.slot==='glass'&&g.userData.partRanges.some(range=>
    range.openingId===id&&hit.faceIndex*3>=range.start&&hit.faceIndex*3<range.start+range.count);
  }));
  assert.ok(found,id+' panel '+(panel+1)+' has exposed glass from standing eye height');
 }
}

function dutchColonialProfile(source,body) {
 const main=body.roof.sections.find(s=>s.id==='main-gambrel');
 const [left,street,right,back]=main.rect, middle=(left+right)/2;
 const breakRun=main.gambrel.break_ft*12/main.gambrel.lower_pitch;
 assert.ok(breakRun>4&&breakRun<5&&street+breakRun<back-breakRun);
 const height=y=>R.sectionHeight(main,middle,y);
 for(const side of [-1,1]){
  const eave=side===1?street:back, shoulder=eave+side*breakRun;
  const lower=(height(shoulder)-height(eave))/breakRun;
  const upper=(height(shoulder+side)-height(shoulder));
  assert.ok(lower>2&&upper>.25&&upper<.7,'steep lower and shallow upper slope at both breaks');
 }
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const point=(x,y,z)=>new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft);
 const cast=(a,b)=>{
  const origin=point(...a),delta=point(...b).sub(origin);
  return new THREE.Raycaster(origin,delta.clone().normalize(),0,delta.length()).intersectObjects(meshes);
 };
 try{
  for(const [wallId, below, band] of [['main-w0',7.55,8.1],['front-dormer-w0',17.15,17.7]]){
   const wall=body.walls.find(w=>w.id===wallId),[x,y]=wall.from;
   const finish=z=>cast([x+.75,y-1,z],[x+.75,y+.1,z]).find(hit=>
    hit.object.geometry.userData.slot.slot==='cladding')?.object.geometry.userData.slot;
   assert.equal(finish(below)?.id,'lap_siding_smooth','palette siding below the frieze');
   assert.equal(finish(band)?.accent,'#e2d9c0','cream frieze above the siding');
  }
  for(const x of [left,right]){
   const outward=x===left?-1:1;
   for(let y=street+.5;y<back-.4;y+=.35){
    const h=height(y);
    for(const z of [h-.28,h-.55,h-.8]){
     assert.ok(cast([x+2*outward,y,z],[x-.06*outward,y,z]).length,
      'gambrel wall reaches the rake '+[x,y,z]);
    }
   }
  }
  for(const o of body.openings.filter(o=>o.kind==='window'&&
   (o.wall==='main-w0'||o.wall==='front-dormer-w0'||o.wall==='wing-w0'))){
   windowFromStreet(cast,body,o.id,street);
  }
  const deck=body.porches.find(p=>p.id==='wing-rail'),wing=body.roof.sections.find(s=>s.id==='wing-roof');
  assert.ok(height((street+back)/2)>wing.plate+15,'left gambrel rake rises above the flat wing');
  assert.ok(Math.abs(deck.floor-wing.plate)<.3,'rail deck bears directly on the flat roof');
  const rail=['trim','porch'].flatMap(slot=>[...bakedTriangles(source,slot,['porch-sides-frame','porch-sides-lower'])])
   .flatMap(t=>t.points)
   .filter(([x])=>x<left-.2);
  const [low,high]=[Math.min,Math.max].map(fn=>fn(...rail.map(p=>p[2])));
  assert.ok(rail.length&&low>=wing.plate+body.base-.01
   &&high>deck.floor+body.base+1.5,'wing rail stands above its roof '+[low,high,deck.floor+body.base]);
 }finally{material.dispose();}
}

function* bakedTriangles(source, slot, kinds) {
 for(const g of Object.values(source)){
  if(g.userData.slot.slot!==slot)continue;
  const position=g.attributes.position;
  for(const range of g.userData.partRanges.filter(r=>kinds.includes(r.kind))){
   for(let i=range.start;i<range.start+range.count;i+=3){
    const points=[i,i+1,i+2].map(j=>{
     const k=g.index.getX(j);
     return [position.getX(k)/ft,-position.getZ(k)/ft,position.getY(k)/ft];
    });
    yield {points,id:g.userData.slot.id};
   }
  }
 }
}

function entryFromStreet(source, body, entry, wall, sill, label, fit) {
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 assert.ok(wall.to[0]>wall.from[0]&&Math.abs(wall.to[1]-wall.from[1])<1e-6,'entry faces the street');
 const front=Math.min(...body.walls.flatMap(w=>[w.from[1],w.to[1]]))-20;
 const misses=[],allowed=[];
 const openings=[entry,...body.openings.filter(o=>o.wall===wall.id&&o.id.startsWith('entry-')&&o.kind==='window')];
 try{
  for(const o of openings){
   const level=sill-entry.sill+(body.base||0),expected=o===entry?'door':'glass';
   // Aim inside the glazing and below the canopy beam at the transom.
   const widths=o===entry?[-.39,-.21,.13,.29]:[-.27,-.1,.1,.27];
   const heights=o.id==='entry-transom'?[.18,.28,.38,.48,.58]:[.08,.28,.52,.76,.91];
   for(const u of widths)for(const v of heights){
    const x=wall.from[0]+o.at+o.width*u,z=level+o.sill+(o.head-o.sill)*v;
    const ray=new THREE.Raycaster(new THREE.Vector3(x*ft,z*ft,-front*ft),new THREE.Vector3(0,0,-1),0,(wall.from[1]-front+.3)*ft);
    const hits=ray.intersectObjects(meshes,false);
    for(const hit of hits){
     const g=hit.object.geometry,slot=g.userData.slot.slot;
     const range=g.userData.partRanges.find(r=>hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count);
     if(!['column','stair:rail','railing'].includes(range?.kind))continue;
     const xs=Array.from({length:range.count},(_,i)=>g.attributes.position.getX(g.index.getX(range.start+i)));
     if(Math.max(...xs)-Math.min(...xs)<entry.width*ft){hit.narrow=true;allowed.push(range.kind);}
    }
    const hit=hits.find(h=>!h.narrow),g=hit?.object.geometry;
    const range=g?.userData.partRanges.find(r=>hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count);
    if(g?.userData.slot.slot!==expected||(expected==='glass'&&range?.openingId!==o.id))
     misses.push(`${o.id} x=${x.toFixed(2)} z=${z.toFixed(2)}: ${g?.userData.slot.slot||'no hit'}/${range?.kind||'-'} y=${hit?(-hit.point.z/ft).toFixed(2):'-'}`);
   }
  }
 }finally{material.dispose();}
 const canopy=body.roof.sections.find(s=>s.id==='entry-shed');
 const beamHeights=canopy?['trim','porch'].flatMap(slot=>[...bakedTriangles(source,slot,['porch-beam'])]
  .flatMap(t=>t.points.map(p=>p[2]-(body.base||0)))):[];
 console.log('ENTRY '+JSON.stringify({id:label,fit,rays:20*openings.length,misses,allowed:[...new Set(allowed)],
  beam:beamHeights.length?[Math.min(...beamHeights),Math.max(...beamHeights)]:null}));
 if(canopy&&(!beamHeights.length||Math.min(...beamHeights)<canopy.plate-1.5||Math.max(...beamHeights)>canopy.plate+.5))
  misses.push('baked landing beam must sit within 1.5 ft below the canopy plate');
 assert.deepEqual(misses,[],'street entry must be visible below its canopy');
}

function eichlerCourt(source, body, fit) {
 const section=body.roof.sections.find(s=>s.id==='court-gable');
 const [left,front,right]=section.rect, center=(left+right)/2;
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const hit=(x,y,z,dy,dz)=>new THREE.Raycaster(
  new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft),new THREE.Vector3(0,dz,-dy).normalize()
 ).intersectObjects(meshes,false)[0];
 try{
  for(const id of ['court-entry','court-glass']){
   const opening=body.openings.find(o=>o.id===id),wall=body.walls.find(w=>w.id===opening.wall);
   const glazed=id==='court-glass';
   for(const u of glazed?[-.375,-.125,.125,.375]:[-.25,0,.25]){
    const h=hit(wall.from[0]+opening.at+opening.width*u,front-20,4,1,0);
    assert.equal(h?.object.geometry.userData.slot.slot,glazed?'glass':'door',id+' '+fit);
    assert.ok(Math.abs(-h.point.z/ft-wall.from[1])<.5,id+' is at the back of the court');
   }
  }
  const clerestory=body.openings.find(o=>o.id==='clerestory');
  const carrier=body.walls.find(w=>w.id===clerestory.wall);
  for(const u of [-.4,0,.4]){
   const x=carrier.from[0]+clerestory.at+clerestory.width*u;
   assert.equal(hit(x,front-20,(clerestory.sill+clerestory.head)/2,1,0)?.object.geometry.userData.slot.slot,'glass','clerestory is visible below its eave');
   assert.equal(hit(x,front-20,4,1,0)?.object.geometry.userData.slot.slot,'cladding','siding below the clerestory is blank');
  }
  const ridge=section.plate+(right-left)*section.pitch/24;
  assert.ok(body.roof.sections.filter(s=>s.kind==='flat').every(s=>ridge-s.plate>4));
  for(const fraction of [.3,.5,.7]){
   const h=hit(left+(right-left)*fraction,front-5,section.plate+.5,1,.35);
   const range=h?.object.geometry.userData.partRanges.find(r=>h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count);
   assert.ok(h&&-h.point.z/ft>=front&&-h.point.z/ft<front+10&&range?.kind==='porch_ceiling',JSON.stringify({fit,fraction,kind:range?.kind,y:h&&-h.point.z/ft}));
  }
  assert.ok(Object.values(source).some(g=>g.userData.partRanges.some(r=>r.kind==='porch-beam')));
 }finally{material.dispose();}
}

function hollinHillsFront(source, body, fit) {
 const lower=body.levels.find(level=>level.id==='main');
 const upper=body.levels.find(level=>level.id==='upper');
 const street=Math.min(...upper.outline.map(([,y])=>y))-20;
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const cast=(x,y,z,direction)=>new THREE.Raycaster(
  new THREE.Vector3(x*ft,(z+body.base)*ft,-y*ft),direction
 ).intersectObjects(meshes,false)[0];
 const forward=new THREE.Vector3(0,0,-1);
 try{
  const frontDepth=[];
  for(const [level,wallId,stations] of [
   [lower,'main-w0',[2,5.9,9.8,13.7,17.6,21.5,25.4,29.3,33.2]],
   [upper,'upper-w0',[11.65,15.55,19.45,23.6,27.5,31.4]]
  ]){
   const wall=body.walls.find(w=>w.id===wallId);
   for(const station of stations)for(const z of [1,4.5]){
    const h=cast(wall.from[0]+station,street,level.elevation+z,forward);
    assert.equal(h?.object.geometry.userData.slot.slot,'glass',JSON.stringify({fit,wallId,station,z}));
    if(station===stations[0]&&z===4.5)frontDepth.push(-h.point.z/ft);
   }
  }
  const [lowerFront,upperFront]=frontDepth;
  assert.ok(Math.abs(lowerFront-upperFront-1.5)<.1,'upper face projects 1.5 feet');
  const x=body.walls.find(w=>w.id==='main-w0').from[0]+16;
  const h=cast(x,(lowerFront+upperFront)/2,upper.elevation-2,new THREE.Vector3(0,1,0));
  assert.ok(h&&Math.abs(h.point.y/ft-body.base-upper.elevation+.8)<.1,'soffit closes the projection');
  const [deck]=body.porches,[stair]=deck.stairs;
  const floor=[...bakedTriangles(source,'porch',['porch-floor'])].flatMap(t=>t.points);
  const stairSlots=[...new Set(Object.values(source).map(g=>g.userData.slot.slot))];
  const treads=stairSlots.flatMap(slot=>[...bakedTriangles(source,slot,['stair:tread','stair:riser'])]).flatMap(t=>t.points);
  const rails=['trim','porch'].flatMap(slot=>[...bakedTriangles(source,slot,
   ['porch-sides-frame','porch-sides-lower'])]).flatMap(t=>t.points);
  assert.ok(floor.some(p=>Math.abs(p[2]-body.base-deck.floor)<1e-5),'deck floor survives the street bake');
  assert.ok(treads.some(p=>Math.abs(p[1]-stair.at[1])<.1),'upper stair meets the deck '+JSON.stringify({at:stair.at,treads:treads.length,range:[Math.min(...treads.map(p=>p[1])),Math.max(...treads.map(p=>p[1]))]}));
  assert.ok(rails.some(p=>p[2]>body.base+deck.floor+2),'deck has guards above its walking surface');
  const glass=Object.values(source).filter(g=>g.userData.slot.slot==='glass').reduce((n,g)=>n+tri(g),0);
  console.log('HOLLIN_HILLS_GLASS '+JSON.stringify({fit,triangles:glass}));
 }finally{material.dispose();}
}

function raisedRanchGarageClearance(root, landing) {
 root.updateMatrixWorld(true);
 const edges={'front-entry':-Infinity,'garage-left':Infinity};
 const world=new THREE.Vector3();
 root.traverse(mesh=>{
  if(!mesh.isMesh||mesh.layers.isEnabled(31))return;
  const {index,attributes:{position}}=mesh.geometry;
  const ranges=mesh.userData.snapRanges||mesh.geometry.userData.snapRanges||
    [{...mesh.userData,start:0,count:index?.count||position.count}];
  for(const {pieceId,part,start,count} of ranges){
   if(part!=='casing'||!Object.hasOwn(edges,pieceId))continue;
   const edge=pieceId==='front-entry'?Math.max:Math.min;
   for(let i=start;i<start+count;i++){
    world.fromBufferAttribute(position,index?index.getX(i):i).applyMatrix4(mesh.matrixWorld);
    edges[pieceId]=edge(edges[pieceId],world.x/ft);
   }
  }
 });
 assert.ok(Object.values(edges).every(Number.isFinite),'both door casings are built');
 const landingEdge=Math.max(...landing.polygon.map(([x])=>x));
 const overlaps=[];
 if(edges['front-entry']>edges['garage-left']+1e-5)overlaps.push('entry and garage casings overlap');
 if(landingEdge>edges['garage-left']+1e-5)overlaps.push('landing covers the garage casing');
 assert.deepEqual(overlaps,[],'clearance at left garage casing');
}

function shingleCottageRoof(body) {
 const byId=id=>body.roof.sections.find(s=>s.id===id);
 const ridge=roof=>{
  const [x0,y0,x1,y1]=roof.rect;
  return R.sectionHeight(roof,roof.ridge==='y'?(x0+x1)/2:x1,(y0+y1)/2);
 };
 const garage=byId('garage-hip'), tall=byId('entry-cross'), bridge=byId('hip-ridge-return');
 assert.equal(tall.pitches?.x0??tall.pitch,tall.pitches?.x1??tall.pitch,'symmetric tall gable');
 const hip=ridge(garage), entry=ridge(tall), bay=ridge(byId('bay-cross'));
 assert.ok(entry-hip>=-1e-8&&entry-hip<=3,'the tall gable meets the hip ridge');
 assert.ok(Math.min(entry,hip)-bay>=3,'both main ridges clear the lower gable');
 for(const y of [bridge.rect[1],(bridge.rect[1]+bridge.rect[3])/2,bridge.rect[3]]){
  assert.ok(Math.abs(R.sectionHeight(bridge,garage.rect[2],y)-R.sectionHeight(garage,garage.rect[2],y))<.0001,
   'hip planes continue across their seam');
 }
}

function shingleCottageFront(source, body) {
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const bands=horizontalRayMeshes(Object.values(source),material);
 const cast=(x,y,z,direction)=>new THREE.Raycaster(new THREE.Vector3(x*ft,z*ft,-y*ft),direction)
  .intersectObjects(direction.y===0?bands.at(z*ft):meshes,false);
 const street=Math.min(...body.footprint.map(p=>p[1]))-20;
 const forward=new THREE.Vector3(0,0,-1), down=new THREE.Vector3(0,-1,0), up=new THREE.Vector3(0,1,0);
 const part=hit=>{
  const start=hit?.object.userData.faceStarts?.[hit.faceIndex]??hit?.faceIndex*3;
  return hit?.object.geometry.userData.partRanges.find(r=>start>=r.start&&start<r.start+r.count);
 };
 const point=id=>{
  const opening=body.openings.find(o=>o.id===id), wall=body.walls.find(w=>w.id===opening.wall);
  const f=opening.at/wallLength(wall), elevation=body.levels.find(l=>l.id===wall.level).elevation;
  return {opening,wall,x:wall.from[0]+f*(wall.to[0]-wall.from[0]),elevation};
 };
 try{
  for(const id of ['balcony-door','balcony-transom','balcony-left','balcony-right','entry-arch','bay-main-low','bay-main-high']){
   const {opening,wall,x,elevation}=point(id);
   const hits=[.28,.42,.62,.8].map(f=>cast(x+.12,street,elevation+opening.sill+f*(opening.head-opening.sill),forward)[0]);
   assert.ok(hits.some(h=>id==='balcony-door'
    ? ['door','glass'].includes(h?.object.geometry.userData.slot.slot)
      &&Math.abs(-h.point.z/ft-wall.from[1])<.5
    : part(h)?.openingId===id&&h.object.geometry.userData.slot.slot==='glass'),
    `${id} visible from street: ${hits.map(h=>part(h)?.openingId||part(h)?.kind)}`);
  }
  const arch=point('entry-arch');
  assert.equal(part(cast(arch.x-.4,street,arch.elevation+arch.opening.head-.3,forward)[0])?.openingId,
   'entry-arch','garage eave clears the head of the entry window');
  const siding=cast(body.footprint[0][0]+2,street,3,forward)[0].object.geometry.userData.slot;
  assert.equal(siding.id,'shingle_siding','front wall shingle');
  for(const [sectionId,ventId] of [['entry-cross','entry-vent'],['bay-cross','bay-vent']]){
   const roof=body.roof.sections.find(s=>s.id===sectionId), [left,y,right]=roof.rect;
   const vent=body.openings.find(o=>o.id===ventId), carrier=vent.wall?point(ventId):null;
   const ventX=carrier?.x??vent.x, ventZ=(carrier?.elevation??roof.plate)+(vent.sill+vent.head)/2;
   assert.ok(Math.abs(ventX-(left+right)/2)<.05,`${ventId} is centred`);
   if(ventId==='bay-vent')assert.ok(Math.abs(ventZ-20)<.75,'lower vent is near z 20 ft');
   assert.ok([-.27,-.16,.16,.27].some(dx=>part(cast(ventX+dx,street,ventZ+.06,forward)[0])?.openingId===ventId),
    `${ventId} is visible in its pediment`);
   const depths=[];
   for(let x=left+.125;x<right;x+=.25){
    const top=R.sectionHeight(roof,x,y)-.28;
    for(let z=roof.plate+.12;z<top;z+=.2){
     const hit=cast(x,street,z,forward)[0], slot=hit?.object.geometry.userData.slot;
     const depth=-hit?.point.z/ft;
     if(slot?.slot==='roof'&&depth<y-.26)continue;
     // The projecting bay and the stepped right shoulder screen the tall
     // triangle. Only skip hits on those surfaces in front of its plane.
     if(sectionId==='entry-cross'&&depth<y-.3){
      const bay=body.roof.sections.find(s=>s.id==='bay-cross');
      const [bx,by,ex,ey]=R.roofBounds(bay);
      if(x>=bx&&x<=ex&&depth>=by-.25&&depth<=ey&&z<=R.sectionHeight(bay,x,depth))continue;
      const shoulder=body.walls.find(w=>w.id==='upper-w14');
      if(x>=shoulder.from[0]-.25&&x<=shoulder.to[0]+.25&&
        Math.abs(depth-(shoulder.from[1]-.25))<=.26&&z<=R.sectionHeight(roof,x,depth))continue;
     }
     if(['trim','fascia'].includes(slot?.slot)||part(hit)?.openingId===ventId)continue;
     assert.deepEqual([slot?.slot,slot?.id],[siding.slot,siding.id],`${sectionId} at ${x}, ${z}, depth ${depth}`);
     depths.push(depth);
    }
   }
   assert.ok(depths.length>50,`${sectionId} has exposed shingle probes`);
   if(sectionId==='entry-cross')assert.ok(depths.every(depth=>Math.abs(depth-(y-.25))<=.025),
    `${sectionId} shingle depths ${Math.min(...depths)} to ${Math.max(...depths)}`);
   else assert.ok(depths.every(depth=>depth<=y+.3),`${sectionId} shingle closes the rake`);
   console.log('COTTAGE_GABLE '+JSON.stringify({section:sectionId,probes:depths.length,
    depths:[Math.min(...depths),Math.max(...depths)]}));
  }
  const garage=body.roof.sections.find(s=>s.id==='garage-hip');
  const front=R.roofBounds(garage)[1];
  const frontTrim=[...bakedTriangles(source,'trim',['fascia'])].flatMap(t=>t.points)
   .filter(([,y,z])=>Math.abs(y-front)<.025&&z>garage.plate-1.25&&z<garage.plate);
  const rightEnd=Math.max(...frontTrim.map(([x])=>x));
  assert.ok(Math.abs(rightEnd-garage.rect[0]-22.9)<.16,'front fascia ends beside the entry');
  const white='#e4e2dc';
  assert.equal(point('balcony-door').opening.materials.door.color,white);
  assert.equal(point('balcony-door').opening.door_style,'full_lite');
  assert.equal(body.materials.door.color,'#282925');
  for(const position of ['left','main','right'])for(const level of ['low','high']){
   const {opening,wall,x,elevation}=point(`bay-${position}-${level}`);
   if(level==='low')assert.deepEqual([opening.sill,opening.head],[2.8,7.4]);
   const glass=cast(x,street,elevation+opening.sill+.3*(opening.head-opening.sill),forward)[0];
   assert.equal(part(glass)?.openingId,opening.id,`${opening.id} glass visible from the street`);
   const panel=cast(x,street,elevation+opening.sill-.45,forward)[0]?.object.geometry.userData.slot;
   assert.equal(panel?.id,'painted_trim',`${opening.id} apron finish`);
  }
  const cap=[...bakedTriangles(source,'cladding',['chimney'])].flatMap(t=>t.points);
  const chimneyTop=Math.max(...cap.map(p=>p[2]))-(body.base||0);
  assert.ok(Math.abs(chimneyTop-22.25)<.002,`chimney cap at ${chimneyTop} ft`);
  const {opening,wall,x,elevation}=point('front-entry');
  const landing=body.porches.find(p=>p.id==='entry-landing'), stair=landing.stairs[0];
  const sill=elevation+opening.sill, face=wall.from[1]-wall.thickness/2;
  assert.equal(landing.floor,sill,'landing meets the threshold');
  assert.ok(sill>4&&sill<5,'entry is between storeys');
  const floor=cast(x,face-.05,sill+.05,down)[0];
  assert.ok(Math.abs(floor?.point.y/ft-sill)<.01,'landing touches the wall at threshold height');
  const steps=cast(stair.at[0],stair.at[1]-.2,sill+.05,down);
  assert.ok(steps.some(h=>part(h)?.kind==='stair:tread'&&sill-h.point.y/ft<.7),'top tread touches landing');
  assert.ok(cast(x,street,sill-.85,forward).some(h=>part(h)?.kind==='foundation'&&-h.point.z/ft<=stair.at[1]+.1),
   'solid support under the landing');
  const balcony=body.porches.find(p=>p.id==='garage-balcony');
  const {x:balconyX,wall:back,opening:balconyDoor,elevation:upper}=point('balcony-door');
  const balconyY=(Math.min(...balcony.polygon.map(p=>p[1]))+back.from[1])/2;
  assert.equal(balcony.floor,upper+balconyDoor.sill);
  assert.ok(Math.abs(cast(balconyX,balconyY,balcony.floor+.1,down)[0]?.point.y/ft-balcony.floor)<.01,'balcony floor');
  assert.equal(part(cast(balconyX,balconyY,balcony.floor+7,up)[0])?.kind,'porch_ceiling','balcony ceiling');
  assert.ok(!cast(balconyX,balconyY,balcony.floor-.75,down).some(h=>part(h)?.kind.startsWith('foundation')),
   'balcony has no foundation supports inside the garage');
  shingleCottageRoof(body);
 }finally{bands.dispose();material.dispose();}
}

function raisedRanchFront(source, body, fit) {
 const [lower,upper]=body.levels;
 const x0=Math.min(...lower.outline.map(([x])=>x));
 const street=Math.min(...upper.outline.map(([,y])=>y))-20;
 const material=new THREE.MeshBasicMaterial();
 const meshes=Object.values(source).map(g=>new THREE.Mesh(g,material));
 const cast=(x,y,z,direction)=>{
  const ray=new THREE.Raycaster(new THREE.Vector3((x0+x)*ft,(z+(body.base||0))*ft,-y*ft),direction);
  return ray.intersectObjects(meshes,false)[0];
 };
 try{
  const front=(x,z)=>-cast(x,street,z,new THREE.Vector3(0,0,-1))?.point.z/ft;
  const upperLeft=front(12,upper.elevation+2), upperRight=front(33,upper.elevation+2);
  const lowerLeft=front(12,lower.elevation+5), besideEntry=front(33,lower.elevation+8);
  const hit=cast(12,lowerLeft-.15,upper.elevation-1.3,new THREE.Vector3(0,1,0));
  const soffit=hit?hit.point.y/ft-(body.base||0):null;
  console.log('RAISED_RANCH_FRONT '+JSON.stringify({fit,upperLeft,upperRight,lowerLeft,besideEntry,soffit}));
  assert.ok(Math.abs(upperRight-upperLeft-1.5)<.1,'upper left projects 1.5 ft');
  assert.ok(Math.max(upperRight,lowerLeft,besideEntry)-Math.min(upperRight,lowerLeft,besideEntry)<.1,
    'lower left, entry wall and upper right share a plane');
  assert.ok(soffit!==null&&Math.abs(soffit-(upper.elevation-.8))<.1,'cantilever underside closes the projecting box');
  const frontLine=street+20, roof=body.roof.sections[0];
  const up=new THREE.Vector3(0,1,0);
  const soffits=[12,40].map(x=>cast(x,frontLine-1.9,roof.plate-2,up));
  assert.ok(soffits.every(h=>h?.object.geometry.userData.slot.slot==='porch'),'straight eave has a soffit across both halves');
  assert.ok(Math.abs(soffits[0].point.y-soffits[1].point.y)<.01*ft,'both halves share one eave height');
  assert.equal(cast(40,frontLine-2.15,roof.plate-2,up),undefined,'front eave ends about 2 ft past the box');
  const slope=roof.pitch/12, underside=y=>roof.plate+(y-(roof.rect[1]-frontLine))*slope-.25;
  const right=new THREE.Vector3(-1,0,0);
  const underRake=cast(52,frontLine+1.1,underside(1.1)-.08,right);
  assert.ok(!underRake||underRake.point.x/ft-x0<49,'no hanging gable triangle ahead of the recessed wall');
  const atWall=cast(52,frontLine+2.5,underside(2.5)-.05,right);
  assert.ok(atWall&&Math.abs(atWall.point.x/ft-x0-51.05)<.1,'right gable closes to the recessed wall under the roof');
 }finally{material.dispose();}
}

function frontGableFinishes(source,body,expected) {
 const counts=Object.fromEntries(Object.keys(expected).map(id=>[id,{}]));
 if(!Object.keys(expected).length)return counts;
 const material=new THREE.MeshBasicMaterial();
 const blockers=horizontalRayMeshes(Object.values(source).filter(g=>
  ['cladding','roof'].includes(g.userData.slot.slot)),material);
 const sections=body.roof.sections.filter(s=>Object.hasOwn(expected,s.id));
 try{
  for(const {points,id} of bakedTriangles(source,'cladding',['wall_skin','batten'])){
   // Cut the aperture at the recorded plate and rake. A wall return behind
   // the shingles or the outer cladding does not supply the visible finish.
   const [a,b,c]=points;
   const outward=(b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]);
   if(outward<1e-7||points.some(p=>Math.abs(p[1]-a[1])>1e-4))continue;
   const x=(a[0]+b[0]+c[0])/3,height=(a[2]+b[2]+c[2])/3,z=height-(body.base||0);
   for(const section of sections){
    const [left,y,right]=section.rect;
    const rise=Math.min(x-left,right-x)*section.pitch/12;
    if(Math.abs(a[1]-y)>.54||rise<=0||z<=section.plate+.01||z>section.plate+rise+.025)continue;
    const origin=new THREE.Vector3(x*ft,height*ft,-(y-.65)*ft);
    const ray=new THREE.Raycaster(origin,new THREE.Vector3(0,0,-1),0,1.3*ft);
    const [hit]=ray.intersectObjects(blockers.at(origin.y),false);
    if(hit&&-hit.point.z/ft<a[1]-.001)continue;
    const row=counts[section.id];row[id]=(row[id]||0)+1;
   }
  }
 }finally{
  blockers.dispose();
  material.dispose();
 }
 return counts;
}

function frontRails(source,body,porchId) {
 const porch=body.porches.find(p=>p.id===porchId);
 const front=Math.min(...porch.polygon.map(p=>p[1]));
 const stairs=(porch.stairs??[]).filter(s=>Math.abs(s.at[1]-front)<.05);
 const [lo,hi]=[Math.min,Math.max].map(fn=>fn(...porch.polygon.filter(p=>p[1]===front).map(p=>p[0])));
 let triangles=0,blocked=0;
 for(const {points} of [...bakedTriangles(source,'trim',['porch-sides-frame','porch-sides-lower']),
                        ...bakedTriangles(source,'porch',['porch-sides-frame','porch-sides-lower'])]){
  if(points.some(p=>Math.abs(p[1]-front)>.35||p[0]<lo-.05||p[0]>hi+.05))continue;
  triangles++;
  const start=Math.min(...points.map(p=>p[0])),end=Math.max(...points.map(p=>p[0]));
  if(stairs.some(s=>start<s.at[0]+s.width_ft/2-.05&&end>s.at[0]-s.width_ft/2+.05))blocked++;
 }
 return {triangles,blocked};
}

function downspoutOverlaps(plan) {
 const body=plan.buildings[0],hits=[];
 const {spouts}=gutterPlacement(plan);
 for(const spout of spouts)for(let i=1;i<spout.path.length;i++){
  const [a,b]=spout.path.slice(i-1,i+1).map(p=>[p[0]/ft,-p[2]/ft,p[1]/ft-(body.base||0)]);
  if(Math.hypot(a[0]-b[0],a[1]-b[1])>1e-5)continue;
  for(const o of body.openings){
   const w=body.walls.find(w=>w.id===o.wall&&w.exterior);
   if(!w)continue;
   const length=wallLength(w),x=(w.to[0]-w.from[0])/length,y=(w.to[1]-w.from[1])/length;
   const dx=a[0]-w.from[0],dy=a[1]-w.from[1];
   // 0.345 ft casing overhang, plus the 3-inch pipe's half width.
   const overlap=o.width/2+.345+.125-Math.abs(dx*x+dy*y-o.at);
   const floor=body.levels.find(l=>l.id===w.level).elevation+(o.floor_reference_ft||0);
   if(overlap>1e-5&&Math.abs(dx*y-dy*x)<w.thickness/2+.12+.085
      &&Math.min(a[2],b[2])<floor+o.head+.345&&Math.max(a[2],b[2])>floor+o.sill-.345){
    hits.push({roof:spout.edge.roof,opening:o.id,overlap:+overlap.toFixed(4)});
   }
  }
 }
 return {spouts:spouts.length,hits};
}

function garageScreensUpperWindows(body) {
 const garage=body.roof.sections.find(s=>s.id==='alley-gable');
 return body.openings.filter(o=>{
  if(!o.id.startsWith('derived-')||o.kind!=='window')return false;
  const w=body.walls.find(w=>w.id===o.wall&&w.level==='upper'&&w.from[1]===w.to[1]&&w.from[0]>w.to[0]);
  if(!w||Math.abs(w.from[1]-garage.rect[1])>1e-6)return false;
  const x=w.from[0]-o.at;
  return x+o.width/2>garage.rect[0]&&x-o.width/2<garage.rect[2];
 }).map(o=>o.id);
}

function garageEaveFinishes(source,body) {
 const roof=body.roof.sections.find(s=>s.id==='alley-gable');
 const [left,front,right,rear]=roof.rect;
 const height=(roof.plate+(body.base||0)-.2)*ft;
 const y=(front+rear)/2;
 const material=new THREE.MeshBasicMaterial();
 const walls=Object.values(source).filter(g=>g.userData.slot.slot==='cladding')
  .map(g=>new THREE.Mesh(g,material));
 try{
  return [[left,-1],[right,1]].map(([x,side])=>{
   const ray=new THREE.Raycaster(new THREE.Vector3((x+side)*ft,height,-y*ft),
    new THREE.Vector3(-side,0,0),0,1.5*ft);
   return ray.intersectObjects(walls,false)[0]?.object.geometry.userData.slot.id;
  });
 }finally{material.dispose();}
}

async function photoDetails(plan,label,evidence,fit) {
 const street={...plan,neighbourhoodType:{id:label,own:true}};
 const spouts=downspoutOverlaps(street);
 await test(label+' downspout clearance '+fit,()=>assert.deepEqual(spouts.hits,[]));
 if(!evidence.gable_finish&&!evidence.front_rail)return;
 const body=street.buildings[0],bake=await bakeType(street,input.kit,'high');
 try{
  const counts=frontGableFinishes(bake.source,body,evidence.gable_finish||{});
  const rails=Object.fromEntries((evidence.front_rail||[]).map(id=>[id,frontRails(bake.source,body,id)]));
  console.log('PHOTO DETAILS '+JSON.stringify({label,fit,counts,rails,spouts}));
  for(const [id,expected] of Object.entries(evidence.gable_finish||{})){
   await test(label+' '+id+' baked gable finish '+fit,()=>{
    assert.deepEqual(Object.keys(counts[id]),[expected],JSON.stringify(counts[id]));
   });
  }
  for(const [id,rail] of Object.entries(rails)){
   await test(label+' '+id+' front railing '+fit,()=>{
    assert.ok(rail.triangles,'front railing has no baked triangles');
    assert.equal(rail.blocked,0,'front railing overlaps the stair gap');
   });
  }
  if(label==='contemporary_farmhouse_a'){
   await test(label+' upper rear windows face the exposed alley bay '+fit,()=>{
    assert.deepEqual(garageScreensUpperWindows(body),[]);
   });
   await test(label+' garage sides are lap below the eave '+fit,()=>{
    assert.deepEqual(garageEaveFinishes(bake.source,body),['lap_siding_smooth','lap_siding_smooth']);
   });
  }
 }finally{bake.dispose();}
}

function cantileverContinuity(source, b, fit, label) {
 const lower=b.levels.find(l=>l.id==='main')??b.levels[0];
 const upper=b.levels.filter(l=>l.elevation>lower.elevation);
 const material=new THREE.MeshBasicMaterial();
 try{
  const skin=Object.values(source).filter(g=>['cladding','walls','trim'].includes(g.userData.slot.slot))
    .map(g=>new THREE.Mesh(g,material));
  const point=(x,y,z)=>new THREE.Vector3(x*.3048,(z+b.base)*.3048,-y*.3048);
  const counts={},gaps=[];
  const probe=(name,start,end)=>{
   const count=counts[name]??={checked:0,gaps:0};
   count.checked++;
   const origin=point(...start),delta=point(...end).sub(origin);
   const ray=new THREE.Raycaster(origin,delta.clone().normalize(),0,delta.length());
   if(!ray.intersectObjects(skin,false).length){
    count.gaps++;
    gaps.push(name+' at '+end.map(v=>v.toFixed(2)));
   }
  };
  const inside=([x,y],poly)=>poly.reduce((hit,[ax,ay],i)=>{
   const [bx,by]=poly[(i+1)%poly.length];
   return (ay>y)!==(by>y)&&x<ax+(bx-ax)*(y-ay)/(by-ay)?!hit:hit;
  },false);
  const samples=[.1,.3,.5,.7,.9];
  const lowerWalls=b.walls.filter(w=>w.level===lower.id&&w.exterior);
  const supports=[lower.outline,...lowerWalls.filter(w=>w.footprint?.length).map(w=>w.footprint)];
  // These plans have orthogonal outlines. Their corners partition the
  // footprint into cells that are wholly supported or wholly overhanging.
  // Sample across every exposed cell, including returns and recessed entries.
  for(const level of upper){
   const corners=[...lower.outline,...level.outline];
   const cuts=[0,1].map(axis=>[...new Set(corners.map(p=>p[axis]))].sort((a,b)=>a-b));
   const grid=cuts.map(axis=>axis.slice(1).flatMap((end,i)=>{
    const start=axis[i],width=end-start,inset=Math.min(.05,width*.05);
    return [start+inset,...samples.map(f=>start+f*width),end-inset];
   }));
   const slab=level.elevation-.8;
   for(const x of grid[0])for(const y of grid[1]){
    if(inside([x,y],level.outline)&&!supports.some(poly=>inside([x,y],poly)))
     probe('underside '+level.id,[x,y,slab-.5],[x,y,slab+.01]);
   }
  }
  if(label==='suburban_garage_b'){
   const wall=id=>b.walls.find(w=>w.id===id);
   const slab=upper[0].elevation-.8;
   const garage=wall('garage-w0'),right=wall('main-w1');
   // Probe each wall segment under the two exposed slab cells. Include oblique
   // approaches from the right side of the pocket and from the street.
   const joins=[
    [garage,garage.from,[wall('upper-w0').to[0],garage.to[1]],[0,-1],[.4,0]],
    [wall('garage-w1'),wall('garage-w1').from,wall('garage-w1').to,[1,0],[0,-.35]],
    [wall('main-w0'),wall('main-w0').from,wall('main-w0').to,[0,-1],[.4,0]],
    [right,right.from,wall('upper-w3').from,[-1,0],[0,-.35]],
   ];
   const first=lower.elevation+Math.min(...lowerWalls.map(w=>w.height))+.02;
   const last=slab-.02;
   const heights=[];
   for(let z=first;z<last-1e-8;z+=.03)heights.push(z);
   heights.push(last);
   for(const [w,from,to,normal,angle] of joins)for(const f of samples){
    const face=from.map((v,i)=>v+f*(to[i]-v)+normal[i]*w.thickness/2);
    const end=face.map((v,i)=>v-normal[i]*.02);
    const start=face.map((v,i)=>v+normal[i]*.5);
    for(const z of heights){
     probe(w.id+' across plate',[...start,z],[...end,z]);
     probe(w.id+' angled',[...start.map((v,i)=>v+angle[i]),z-.14],[...end,z]);
    }
   }
   assert.ok(counts['underside upper']?.checked,'Lancaster must exercise the soffit');
  }
  if(Object.keys(counts).length)console.log('CANTILEVER_PROBES '+JSON.stringify({label,fit,counts}));
  assert.equal(gaps.length,0,'exposed slab and wall joins must be closed: '+gaps.join(', '));
 }finally{material.dispose();}
}
const variants=[];
const bounds=pp=>[Math.min(...pp.map(p=>p[0])),Math.min(...pp.map(p=>p[1])),Math.max(...pp.map(p=>p[0])),Math.max(...pp.map(p=>p[1]))];
const corners=r=>[[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]];
if(input.standalone)await test('downspout clearance detects a trim-only overlap',()=>{
 const outline=corners([0,0,30,20]);
 const section={id:'roof',roof:'roof',level:'main',rect:[0,0,30,20],kind:'gable',ridge:'x',
  plate:10,pitch:6,overhang:0,plane_edges:{y0:0,x1:1,y1:2,x0:3},
  gutters:{y0:true},downspouts:{y0:[{at:.5}]}};
 const body={id:'house',position:[0,0],rotation:0,base:0,
  levels:[{id:'main',elevation:0,ceiling:10,outline}],rooms:[],
  walls:outline.map((from,i)=>({id:'w'+i,from,to:outline[(i+1)%4],exterior:true,thickness:.5,height:10,level:'main'})),
  openings:[{id:'window',kind:'window',wall:'w0',at:16.2,width:2,sill:3,head:7}],
  roof:{sections:[section],extensions:[]},
  roofs:[{id:'roof',area:outline,overhang:0,edges:[
   {setting:'sloped',gutter:true,downspouts:[{at:.5}]},{setting:'gable'},
   {setting:'sloped',gutter:false},{setting:'gable'}]}]};
 const plan={units:'ft',site:{},buildings:[body]};
 const hit=downspoutOverlaps(plan);
 assert.equal(hit.spouts,1);
 assert.ok(hit.hits.some(h=>h.opening==='window'&&h.overlap>.2));
 body.openings[0].at=17;
 assert.deepEqual(downspoutOverlaps(plan),{spouts:1,hits:[]});
});
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const stretchOptimum=template=>elasticOptimum(template,template.id==='shingle_cottage_b'?shingleCottageRoof:undefined);
const donorUnit=(template,wall)=>{
 const body=template.plan.buildings[0],level=id=>body.levels.find(l=>l.id===id).elevation;
 const garages=new Set(body.openings.filter(o=>o.kind==='garage').map(o=>o.wall.replace(/-w.*/,'')));
 const shortest=Math.min(...[-1,0,1].map(sign=>{
  const delta=[sign*T.axisLimit(template,'x')*template.frontage_ft,sign*T.axisLimit(template,'y')*template.depth_ft];
  const a=T.stretchPoints([wall.from,wall.to],(template.elastic??template.stretch),delta);return Math.hypot(a[1][0]-a[0][0],a[1][1]-a[0][1]);
 }));
 const house=body.openings.filter(o=>{
  if(!o.wall||o.id.startsWith('derived-')||o.kind!=='window'||o.width<2||/sidelight|transom/i.test(o.id))return false;
  const w=body.walls.find(w=>w.id===o.wall);
  return !garages.has(w.id.replace(/-w.*/,''))&&w.from[1]===w.to[1]&&w.from[0]<w.to[0]
    &&(shortest>=14-1e-7||o.width<=4&&(o.panels??1)<=1);
 });
 const front=house.filter(o=>level(body.walls.find(w=>w.id===o.wall).level)===level(wall.level));
 const rows=front.length?front:house,key=o=>JSON.stringify([o.width,o.sill,o.head,o.split??null,o.panels??1]),counts=new Map();
 for(const o of rows)counts.set(key(o),(counts.get(key(o))||0)+1);
 const pair=o=>o.width>4||(o.panels??1)>1;
 return [...rows].sort((a,b)=>counts.get(key(b))-counts.get(key(a))||Number(pair(a))-Number(pair(b))||a.width-b.width||a.sill-b.sill||a.head-b.head||String(a.split??'').localeCompare(String(b.split??'')))[0]
  ||{width:3,sill:3,head:7.5,panels:1};
};
if(input.standalone)await test('full-span gates reject hairline splits in every protected feature',()=>{
 const body={roof:{sections:[]},porches:[],chimneys:[],walls:[],openings:[]};
 const zones={x:[[1.01,1.99],[2.01,2.99]],y:[[10,12]]};
 const rect=[1,0,3,4];
 const cases=[
  {...body,porches:[{id:'porch',polygon:corners(rect),columns:[],stairs:[]}]},
  {...body,porches:[{id:'porch',polygon:corners([3,0,7,4]),columns:[{at:[2,2],size:2}],stairs:[]}]},
  {...body,porches:[{id:'porch',polygon:corners([3,0,7,4]),floor:2,columns:[],stairs:[{at:[3,2],width_ft:2}]}]},
  {...body,roof:{sections:[{id:'hosted',rect,dormer_of:[0,0,4,4]}]}},
  {...body,roof:{sections:[{id:'walled/dormer/front',rect}]}},
  {...body,roof:{sections:[{id:'body-cross',rect}]}},
  {...body,chimneys:[{id:'stack',at:[2,2],size_ft:[2,4]}]},
  {...body,walls:[{id:'pier',from:[1,0],to:[3,0]}]},
  {...body,walls:[{id:'step',from:[1.4,0],to:[2.1,0]}]}
 ];
 const expected=i=>i===1?/column span in zone/:i===2?/stair span in zone/:/span in zone/;
 for(const [i,b] of cases.entries())assert.throws(()=>protectedEdges(b,zones,'suburban_1990s_a'),expected(i));
 for(const [i,b] of cases.entries()){
  const swapped=JSON.parse(JSON.stringify(b),(k,v)=>Array.isArray(v)&&v.length===2&&v.every(Number.isFinite)?[v[1],v[0]]:v);
  // Rect coordinate order needs its own axis swap.
  for(const s of swapped.roof.sections)for(const key of ['rect','dormer_of'])if(s[key]){const r=s[key];s[key]=[r[1],r[0],r[3],r[2]];}
  assert.throws(()=>protectedEdges(swapped,{x:zones.y,y:zones.x},'suburban_1990s_a'),expected(i));
 }
});
for(const fixture of input.standalone?input.donorFixtures:[])await test(fixture.id+' Python / JS donor agreement',()=>{
 const body=fixture.template.plan.buildings[0],windows=body.openings.filter(o=>o.id.startsWith('derived-')&&o.kind==='window');
 assert.ok(windows.length);
 for(const o of windows){
  const w=body.walls.find(w=>w.id===o.wall),donor=donorUnit(fixture.template,w);
  const signature=o=>[o.width,o.sill,o.head,o.split??null,o.panels??1];
  if(fixture.id==='synthetic-default')assert.equal(donor.split,undefined,'synthetic split is absent');
  assert.deepEqual(signature(o),fixture.expected,o.id+' compiler donor');
  assert.deepEqual(signature(donor),fixture.expected,o.id+' set-gate donor');
 }
});
for(const template of input.templates){
 const plan=template.plan,b=plan.buildings[0],label=template.id,evidence=input.evidence[label];
 await test(label+' header / footprint / source',()=>{
  assert.deepEqual(T.templateProblems(template),[]);assert.ok(evidence,'add photo evidence table row');
  assert.equal(T.outlineClass(template.fit_outline??T.templateFootprint(template)),template.class);
  const r=bounds(b.walls.flatMap(w=>[w.from,w.to]));close(r[2]-r[0],template.frontage_ft);close(r[3]-r[1],template.depth_ft);
  const inside=(p,poly)=>{let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){
   const a=poly[j],d=poly[i],dx=d[0]-a[0],dy=d[1]-a[1],l=Math.hypot(dx,dy);
   if(l&&Math.abs((p[0]-a[0])*dy-(p[1]-a[1])*dx)<1e-6&&((p[0]-a[0])*dx+(p[1]-a[1])*dy)>=-1e-6&&((p[0]-d[0])*dx+(p[1]-d[1])*dy)<=1e-6)return true;
   if((a[1]>p[1])!==(d[1]>p[1])&&p[0]<(d[0]-a[0])*(p[1]-a[1])/(d[1]-a[1])+a[0])hit=!hit;
  }return hit;};
  for(const w of b.walls)for(const p of [w.from,w.to])assert.ok(inside(p,b.levels.find(l=>l.id===w.level).outline),w.id+' agrees with level outline');
  const s=template.source;assert.match(s.url,/^https:\/\//);assert.ok(s.licence&&s.note&&Number.isInteger(s.era));
  assert.match(s.photo.url,/^https:\/\//);assert.ok(s.photo.licence&&s.photo.author);
  if(evidence.reference_author){
   assert.equal(s.photo.reference_only,true);
   assert.equal(s.photo.author,evidence.reference_author);
   assert.equal(s.photo.licence,'reference only (builder photo, DOE case study)');
  }
  if(evidence.photo_author){
   assert.equal(s.photo.author,evidence.photo_author);
   assert.match(s.photo.licence,evidence.cc0?/^CC0 /:evidence.public_domain?/^Public domain/:/^CC BY(?:-SA)? /);
   assert.equal(s.photo.reference_only,undefined);
   assert.ok(b.openings.filter(o=>o.kind==='window').every(o=>o.window_type));
  }
  assert.deepEqual(T.stretchPlan(plan,(template.elastic??template.stretch),[0,0]),plan);
 });
 await test(label+' stretch range and derived window size',()=>{
  const exception=input.stretchExceptions[label],limit=template.max_stretch??.25,optimum=stretchOptimum(template,evidence);
  console.log('ELASTIC LIMIT '+label+' '+JSON.stringify({limit,optimum,zones:template.elastic}));
  const minimum=/^(contemporary_farmhouse|craftsman|modern_box|neo_traditional|ranch|split_level|suburban_garage)_/.test(label)?.10:.20;
  assert.ok(limit>=minimum||exception,label+' must reach its style minimum or name its evidenced constraint');
  assert.ok(limit<=optimum+1e-8);assert.ok(limit>=optimum-.00002,'use the best safe range');
  if(exception){
   assert.ok(exception[1]);assert.ok(optimum<minimum,'remove unnecessary exception');
   assert.ok(Math.abs(exception[0]-optimum)<1e-6,`exception ${exception[0]} differs from legal optimum ${optimum}`);
   assert.ok(limit<=optimum+1e-8);assert.ok(limit>=optimum-.00002,'use the best safe range');
   console.log('STRETCH EXCEPTION '+label+' '+JSON.stringify({limit,optimum}));
  }
  for(const o of b.openings)if(o.id.startsWith('derived-')&&o.kind==='window'&&o.wall){
   const w=b.walls.find(w=>w.id===o.wall),donor=donorUnit(template,w);
   assert.deepEqual([o.width,o.sill,o.head,o.split,o.panels??1],[donor.width,donor.sill,donor.head,donor.split,donor.panels??1],o.id+' storey donor unit');
  }
 });
 await test(label+' authored cuts clear details and breaks',()=>{
   protectedEdges(b,template.elastic,label);
 });
 const limit=template.max_stretch??.25;
 for(const [sx,sy]of [[0,0],[-1,0],[1,0],[0,-1],[0,1],[-1,-1],[1,1],[-1,1],[1,-1]]){
  const delta=[sx*T.axisLimit(template,'x')*template.frontage_ft,sy*T.axisLimit(template,'y')*template.depth_ft],p=T.stretchPlan(plan,(template.elastic??template.stretch),delta),c=p.buildings[0];
  variants.push(p);
  if(label==='colonial_c')await test(label+' window banks and portico '+[sx,sy],()=>{
   const windows=id=>c.openings.filter(o=>o.wall===id&&o.kind==='window').sort((a,b)=>a.at-b.at);
   const upper=windows('upper-w0'),lower=windows('main-w0');
   const entry=c.openings.find(o=>o.id==='front-entry'),garage=c.walls.find(w=>w.id==='garage-w0');
   const wall=c.walls.find(w=>w.id==='main-w0');
   const roof=c.roof.sections.find(s=>s.id==='portico-roof');
   assert.equal(upper.length,6);
   assert.equal(lower.length,4);
   for(const [i,o] of lower.entries())close(o.at,upper[[0,1,4,5][i]].at);
   close(entry.at,(upper[2].at+upper[3].at)/2);
   for(const bank of [upper,lower]){
    for(const o of bank){
     assert.equal(o.window_type,'double_hung');
     assert.equal(o.shutters.style,'louvred');
    }
    for(const [i,o] of bank.slice(1).entries()){
     const prev=bank[i];
     assert.ok(o.at-prev.at>(o.width+prev.width)/2+o.shutters.width_ft+prev.shutters.width_ft);
    }
   }
   close(wall.from[1]-garage.from[1],7);
   close(roof.rect[3],wall.from[1]);
   assert.ok(roof.plate<c.levels.find(l=>l.id==='upper').elevation+upper[0].sill-1);
   assert.ok(!c.openings.some(o=>o.wall==='upper-w0'&&o.kind!=='window'));
  });
  if(evidence.stagger&&sx===sy)await test(label+' street-facing stagger '+[sx,sy],()=>{
   const {high,low,lower,bank_span,eaves}=evidence.stagger;
   const sill=id=>{
    const o=c.openings.find(o=>o.id===id);
    assert.equal(o.kind,'window');
    const w=c.walls.find(w=>w.id===o.wall);
    assert.ok(w.exterior);
    return c.levels.find(l=>l.id===w.level).elevation+o.sill;
   };
   assert.ok(Math.min(...high.map(sill))-Math.max(...low.map(sill))>=4,'window rows are staggered');
   if(lower)assert.ok(sill(lower)>=1&&sill(lower)<=1.5,'lower sill just above grade');
   if(bank_span){
    const units=low.map(id=>c.openings.find(o=>o.id===id));
    const [first,,last]=units;
    assert.ok(units.every(o=>o.wall===first.wall&&o.width===first.width&&o.window_type==='slider'&&
     o.panels===undefined&&o.sill===1.9&&o.head===7.4),'three equal sliders on one wall');
    assert.ok(Math.abs(last.at-first.at+first.width-bank_span)<1e-5,'bank keeps its overall span');
    for(const [i,o] of units.slice(1).entries())
     assert.ok(Math.abs(o.at-units[i].at-o.width-1)<1e-6,'one foot between sliders');
   }
   const [tall,short]=eaves.map(id=>c.roof.sections.find(s=>s.id===id));
   assert.ok(tall.plate-short.plate>=4,'eaves are staggered');
  });
  await test(label+' openings clear lower-level roofs '+[sx,sy],()=>{
   const buried=[];
   for(const o of c.openings){
    const derived=o.id.startsWith('derived-');
    if(!derived&&!/^(contemporary_farmhouse|craftsman|modern_box|raised_ranch|split_level)_/.test(label))continue;
    const w=c.walls.find(w=>w.id===o.wall),host=c.roof.sections.find(s=>s.id===o.section);
    const level=c.levels.find(l=>l.id===(w||host).level),sill=(w?level.elevation:host.plate)+o.sill;
    const ends=w?[-1,1].map(sign=>w.from.map((v,k)=>v+(w.to[k]-v)*(o.at+sign*o.width/2)/wallLength(w)))
     :[-1,1].map(sign=>{const k=host.ridge==='x'?1:0,p=host.rect.slice(0,2);p[1-k]=host.rect[1-k+(o.gable==='rear'?2:0)];p[k]=o[k?'y':'x']+sign*o.width/2;return p;});
    for(const s of c.roof.sections.filter(s=>c.levels.find(l=>l.id===s.level).elevation<level.elevation)){
     const samples=Array.from({length:17},(_,j)=>j/16);
     for(const k of [0,1])if(Math.abs(ends[1][k]-ends[0][k])>1e-7)
      for(const v of [s.rect[k],(s.rect[k]+s.rect[k+2])/2,s.rect[k+2]])samples.push((v-ends[0][k])/(ends[1][k]-ends[0][k]));
     if(samples.filter(t=>t>=0&&t<=1).some(t=>{
      const point=ends[0].map((v,k)=>v+(ends[1][k]-v)*t);
      if(derived&&point.some((v,k)=>v<s.rect[k]-1e-7||v>s.rect[k+2]+1e-7))return false;
      const h=R.heightAt([derived?{...s,overhang:0}:s],...point);
      return h!==null&&h>sill-1+1e-7;
     }))buried.push(o.id+' under '+s.id);
    }
   }
   assert.deepEqual(buried,[],'openings below lower-level roofs: '+buried.join(', '));
  });
  // A retains its existing proof-specific clearance gate. Check its gable
  // openings here too, including the rear end, at every fit.
  await test(label+' fitted cuts clear '+(label==='suburban_1990s_a'?'gable openings ':'details and breaks ')+[sx,sy],()=>{
    openingClearances(b,c,label);

  });
  const stairParts=['stair:tread','stair:riser'];
  const emittedStairs=Object.fromEntries(stairParts.map(part=>[part,0]));
  await test(label+' real build / rigid parts '+[sx,sy],async()=>{
   assert.equal(T.outlineClass(template.fit_outline?T.stretchPoints(template.fit_outline,template,delta):T.templateFootprint({...template,plan:p})),template.class,'class preserved at every fit');
   for(const o of b.openings){const n=c.openings.find(n=>n.id===o.id);assert.deepEqual([n.kind,n.width,n.sill,n.head],[o.kind,o.width,o.sill,o.head]);if(n.wall){const w=c.walls.find(w=>w.id===n.wall),l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);assert.ok(n.at-n.width/2>=-1e-6&&n.at+n.width/2<=l+1e-6,n.id+' within wall');}}
   for(let i=0;i<b.porches.length;i++){assert.deepEqual(c.porches[i].columns.map(v=>[v.size,v.base_size,v.base_height]),b.porches[i].columns.map(v=>[v.size,v.base_size,v.base_height]));assert.deepEqual((c.porches[i].stairs||[]).map(v=>[v.width_ft,v.riser_in,v.tread_in]),(b.porches[i].stairs||[]).map(v=>[v.width_ft,v.riser_in,v.tread_in]));}
   for(const s of b.roof.sections.filter(s=>isDormer(s,evidence))){const n=c.roof.sections.find(n=>n.id===s.id);close(n.rect[2]-n.rect[0],s.rect[2]-s.rect[0]);close(n.rect[3]-n.rect[1],s.rect[3]-s.rect[1]);}
   for(const chimney of b.chimneys||[]){const n=c.chimneys.find(n=>n.id===chimney.id);assert.deepEqual(n.size_ft,chimney.size_ft);assert.equal(n.top_ft,chimney.top_ft);}
   const out=buildTwin(p,input.kit,'high',{viewing:true});
   try{await out.ready;assert.deepEqual(out.errors||[],[]);const rows=[];out.root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;for(let p=o;p;p=p.parent)if(p.visible===false)return;rows.push(...(o.userData.snapRanges||o.geometry.userData.snapRanges||[o.userData]));});
    for(const o of c.openings)assert.ok(rows.some(r=>r.pieceId===o.id),o.id+' actual geometry');
    if(label==='raised_ranch_b')raisedRanchGarageClearance(out.root,c.porches[0]);
    const doors=c.openings.filter(o=>o.kind==='garage');assert.deepEqual(doors.map(o=>o.width).sort((a,b)=>a-b),evidence.garage);
    if(evidence.door_style||evidence.door_styles)assert.deepEqual(c.openings.filter(o=>o.door_style && (!evidence.entry || o.id==='front-entry')).map(o=>o.door_style),evidence.door_styles??[evidence.door_style]);
    if(evidence.storeys)assert.equal(new Set(c.levels.map(l=>l.elevation)).size,evidence.storeys);
    if(evidence.roofs)assert.deepEqual(c.roof.sections.map(s=>s.kind).sort(),evidence.roofs);
    assert.deepEqual([...new Set(c.roof.sections.filter(s=>isDormer(s,evidence)).map(s=>s.roof_group||s.id))].sort(),[...evidence.dormers].sort());
    assert.deepEqual(c.roof.sections.filter(s=>/cross/.test(s.id)).map(s=>s.id).sort(),[...evidence.cross].sort());
    for(const s of c.roof.sections.filter(s=>isDormer(s,evidence)||evidence.cross.includes(s.id)))assert.ok(rows.some(r=>r.pieceId===s.id),s.id+' actual roof geometry');
    assert.equal(c.porches.reduce((n,p)=>n+p.columns.length,0),evidence.columns);
    assert.equal(new Set(rows.filter(r=>r.kind==='porch_post'&&r.part==='column').map(r=>r.pieceId)).size,evidence.columns,'built column geometry');
    if(label==='dutch_colonial_a'){
     assert.ok(rows.some(r=>r.pieceId==='wing-rail'&&r.bakePart==='porch-sides-frame'));
     assert.ok(!rows.some(r=>r.pieceId==='wing-rail'&&r.bakePart?.startsWith('foundation')),
      'the wing roof carries the rail without supports below');
     assert.equal(new Set(rows.filter(r=>r.pieceId==='entry-hood'&&r.bakePart?.startsWith('support:'))
      .map(r=>r.bakePart)).size,2,'two wall brackets carry the entry hood');
    }
    if(label==='colonial_c'){
     const portico=c.porches.find(p=>p.id==='portico');
     const wall=c.walls.find(w=>w.id==='main-w0'),entry=c.openings.find(o=>o.id==='front-entry');
     const entryX=wall.from[0]+entry.at, front=Math.min(...portico.polygon.map(p=>p[1]));
     const columns=new Map();
     out.root.traverse(mesh=>{
      if(!mesh.isMesh||mesh.layers.isEnabled(31))return;
      const pos=mesh.geometry.attributes.position,indices=mesh.geometry.index;
      for(const r of mesh.userData.snapRanges||mesh.geometry.userData.snapRanges||[]){
       assert.ok(!(r.pieceId==='portico-balustrade'&&r.bakePart?.startsWith('foundation')),
        'no balustrade supports under the portico roof');
       if(r.kind!=='porch_post'||r.part!=='column')continue;
       const box=columns.get(r.pieceId)??new THREE.Box3();
       columns.set(r.pieceId,box);
       for(let i=r.start;i<r.start+r.count;i++){
        const v=new THREE.Vector3().fromBufferAttribute(pos,indices?indices.getX(i):i);
        box.expandByPoint(v);
       }
      }
     });
     assert.equal(columns.size,4);
     for(const box of columns.values()){
      assert.ok(box.min.y>=portico.floor-.01&&box.max.y>portico.floor+6,'column spans the portico');
      assert.ok(-box.max.z>=front-.01&&-box.min.z<front+1,'all four columns are on the front line');
      assert.ok(box.max.x<=entryX-3||box.min.x>=entryX+3,'clear entry centre');
     }
    }
     for(const id of evidence.piers||[]){assert.ok(rows.some(r=>r.pieceId===id),id+' built brick pier');assert.equal(c.walls.find(w=>w.id===id).cladding_split.material.id,'brick_red');close(wallLength(c.walls.find(w=>w.id===id)),2);}
    for(const r of rows){
     if(r.kind==='porch_stair'&&stairParts.includes(r.bakePart))emittedStairs[r.bakePart]+=r.count/3;
    }
    if(c.porches.some(p=>p.stairs?.length)){
     for(const part of stairParts)assert.ok(emittedStairs[part]>0,'built '+part+' geometry');
    }
   }finally{disposeBuiltTwin(out);}
  });
  if(sx===sy)await test(label+' bake quality / walls / roofs '+[sx,sy],async()=>{
   const street=typePlan({id:label,own:true,template,spec:{template:label,delta,
    optional:template.optional.map(o=>o.id),colours:{wall:'#998067',trim:'#e3dac1',door:'#298190',roof:'#42464c'}}});
   const streetBake=await bakeType(street,input.kit,'high');
   let bake=streetBake;
   try{
    const groundBody=street.buildings[0];
    console.log('METRICS '+JSON.stringify({id:label,fit:[sx,sy],triangles:Object.values(streetBake.source).reduce((n,g)=>n+tri(g),0),draws:Object.keys(streetBake.source).length}));
    const support=groundSupport(streetBake.source,groundBody);
    console.log('GROUND_SUPPORT '+JSON.stringify({id:label,fit:[sx,sy],...support}));
    assert.ok(support.rays>0,'probe ground-floor exterior walls');
    assert.equal(support.misses.length,0,'unsupported stations: '+support.misses.slice(0,12));
    console.log('FOUNDATION_CLEARANCES '+JSON.stringify({id:label,fit:[sx,sy],...foundationClearances(streetBake.source,groundBody)}));
    const slab=groundBody.foundation?.materials?.slab;
    if(groundBody.base>0&&(!slab||slab.id==='painted_trim')){
     assert.equal(slab?.id,'painted_trim','raised street concrete has a painted slab finish');
     const colour=slab.color;
     const slabs=Object.values(streetBake.slots).filter(s=>s.slot==='foundation');
     assert.ok(slabs.some(s=>s.id==='painted_trim'&&s.accent===colour),
      'painted foundation retains its authored asset and colour in the street bake: '+JSON.stringify(slabs));
    }
    // Retain the original inputs to the wall, porch and roof evidence below.
    if(!['modern_prairie_a','prairie_a','transitional_a','transitional_d','cape_cod_a','dutch_colonial_a','bungalow_a','tudor_revival_a','foursquare_a','farmhouse_a'].includes(label)){
     streetBake.dispose();
     const traced=evidence.entry||/^(mid_century|colonial|ranch|shingle_cottage)_/.test(label);
     bake=await bakeType(traced?{...p,neighbourhoodType:{id:label,own:true}}:p,input.kit,'high');
    }
    const world=structuredClone(p),body=world.buildings[0],base=body.base||0;
    // Bake stores world metres as Float32. Probe a floor on that same plane.
    for(const l of body.levels)l.elevation=Math.fround((l.elevation+base)*.3048)/.3048;
    for(const s of body.roof.sections)s.plate+=base;body.base=0;
    const bakedStairs=Object.fromEntries(stairParts.map(part=>[part,0]));
    for(const g of Object.values(bake.source)){
     for(const r of g.userData.partRanges){
      if(stairParts.includes(r.kind))bakedStairs[r.kind]+=r.count/3;
     }
    }
    for(const part of stairParts){
     assert.equal(bakedStairs[part],emittedStairs[part],part+' baked triangles: '+bakedStairs[part]+' / '+emittedStairs[part]);
    }
    if(label==='mid_century_b'||label==='raised_ranch_b'||/^(contemporary_farmhouse|craftsman|modern_box|split_level|suburban_garage)_/.test(label))cantileverContinuity(bake.source,c,[sx,sy],label);
    if(evidence.entry){
     const entry=c.openings.find(o=>o.id==='front-entry'),wall=c.walls.find(w=>w.id===entry.wall);
     const sill=c.levels.find(l=>l.id===wall.level).elevation+entry.sill;
     entryFromStreet(bake.source,c,entry,wall,sill,label,[sx,sy]);
     const [lower,upper]=c.levels,porch=c.porches[0],[stair]=porch.stairs;
     assert.equal(porch.floor,sill,'landing meets threshold');
     assert.ok(evidence.entry==='split'?sill>lower.elevation+2&&sill<upper.elevation-2:sill===upper.elevation,
       'entry sill above grade at the photographed level');
     const floor=[...bakedTriangles(bake.source,'porch',['porch-floor'])];
     assert.ok(floor.some(triangle=>triangle.points.every(v=>Math.abs(v[2]-sill)<1e-5)),'baked landing top meets sill');
     if(label==='raised_ranch_b'){
      const concrete=Object.values(bake.source).find(g=>g.userData.slot.naturalFloor
       &&g.userData.partRanges.some(r=>r.kind==='stair:tread'));
      const risers=concrete?.userData.partRanges.filter(r=>r.kind==='stair:riser');
      assert.equal(risers?.reduce((count,r)=>count+r.count/3,0),emittedStairs['stair:riser'],
       'all B risers use the plain concrete finish and keep its colour');
      const face=wall.from[1]-wall.thickness/2;
      close(Math.max(...floor.flatMap(t=>t.points.map(v=>v[1]))),face);
     }
     const treads=[...bakedTriangles(bake.source,'porch',['stair:tread'])];
     const heights=treads.flatMap(triangle=>triangle.points.map(v=>v[2]));
     assert.ok(Math.min(...heights)<=stair.riser_in/12+.025&&Math.max(...heights)>=sill-stair.riser_in/12-1e-5,
       'baked steps reach from grade to the landing: '+[Math.min(...heights),Math.max(...heights)]);
     const slabBottom=Math.min(...floor.flatMap(triangle=>triangle.points.map(v=>v[2])));
     const supports=[...bakedTriangles(bake.source,'foundation',['foundation'])];
     const plinth=supports.filter(triangle=>{
      const heights=triangle.points.map(v=>v[2]);
      return Math.min(...heights)<=0&&Math.abs(Math.max(...heights)-slabBottom)<1e-5;
     });
     assert.ok(plinth.length,'landing support meets the underside of the slab');
     const plinthPoints=plinth.flatMap(t=>t.points);
     if(label==='raised_ranch_a'){
      const garageReturn=c.walls.find(w=>w.id==='main-w1');
      const wallFace=Math.max(...garageReturn.footprint.map(([x])=>x));
      const plinthEdge=Math.min(...plinthPoints.map(([x])=>x));
      assert.ok(Math.abs(plinthEdge-wallFace)<1e-5,
        'landing plinth must meet garage return: '+plinthEdge+' vs '+wallFace+' ft');
     }
     if(label==='raised_ranch_b')
      close(Math.max(...plinthPoints.map(v=>v[1])),wall.from[1]-wall.thickness/2);
    }
    if(label==='ranch_b'){
     const door=c.openings.find(o=>o.id==='front-entry');
     assert.equal(c.materials.fascia.color,'#465966');
     assert.equal(c.materials.trim.color,'#465966');
     for(const [id,cols,rows] of [['gable-pair',3,4],['picture-window',5,5]]){
      const {materials,grille_cols,grille_rows}=c.openings.find(o=>o.id===id);
      assert.deepEqual([grille_cols,grille_rows],[cols,rows],id+' pane grid');
      assert.equal(materials.window_frame.color,'#d5d3c8');
      assert.equal(materials.casing.color,'#d5d3c8');
     }
     const wall=c.walls.find(w=>w.id===door.wall);
     entryFromStreet(bake.source,c,door,wall,door.sill,label,[sx,sy]);
     const main=c.roof.sections.find(s=>s.id==='main-gable');
     assert.equal(R.endKind(main,'x1'),'gable');
     assert.ok(!c.openings.some(o=>o.section===main.id && o.gable==='rear'),'right gable has no evidenced vent to mirror');
     const front=c.roof.sections.find(s=>s.id==='front-cross');
     const rear=c.roof.sections.find(s=>s.id==='rear-gable');
     const peak=s=>R.heightAt([s],(s.rect[0]+s.rect[2])/2,(s.rect[1]+s.rect[3])/2);
     assert.ok(peak(main)>peak(front)+1,'main ridge clears the front ridge');
     const x=(rear.rect[0]+rear.rect[2])/2;
     const joint=rear.rect[1];
     assert.ok(R.heightAt([main],x,joint)>peak(rear),'rear gable starts inside the main roof');
     assert.ok(peak(rear)>R.heightAt([main],x,main.rect[3]),'rear gable rises through the back roof plane');
     assert.ok(!c.openings.some(o=>o.wall==='main-w2-1'),'blank brick run stays blank');
    }
    if(label==='colonial_c'){
     assert.equal(c.materials.shutter.color,'#3f2026');
     const shutters=[...bakedTriangles(bake.source,'trim',['shutter'])];
     for(const o of c.openings.filter(o=>o.shutters)){
      const wall=c.walls.find(w=>w.id===o.wall),x=wall.from[0]+o.at;
      const parts=shutters.filter(t=>t.points.every(v=>Math.abs(v[0]-x)<o.width/2+o.shutters.width_ft+.1 &&
       Math.abs(v[2]-(c.levels.find(l=>l.id===wall.level).elevation+c.base+(o.sill+o.head)/2))<(o.head-o.sill)/2+.1));
      assert.ok(parts.some(t=>t.points.every(v=>v[0]<x-o.width/2+1e-4)),o.id+' left shutter');
      assert.ok(parts.some(t=>t.points.every(v=>v[0]>x+o.width/2-1e-4)),o.id+' right shutter');
     }
    }
    if(label==='tudor_revival_a'){
     tudorProfile(bake.source,c,[sx,sy]);
     for(const overhang of [.24,.3,1])await tudorOverhangControl(street,overhang);
    }
    if(label==='farmhouse_a')farmhouseProfile(bake.source,c,[sx,sy]);
    if(label==='foursquare_a')foursquareProfile(bake.source,c,[sx,sy]);
    if(label==='bungalow_a')bungalowProfile(bake.source,c,[sx,sy]);
    if(['modern_prairie_a','prairie_a'].includes(label))prairieProfile(bake.source,c,[sx,sy],label);
    if(label.startsWith('transitional_'))transitionalProfile(bake.source,c,[sx,sy]);
    if(label==='cape_cod_a')capeCodProfile(bake.source,c,[sx,sy]);
    if(label==='dutch_colonial_a')dutchColonialProfile(bake.source,c);
    if(label==='mid_century_b')hollinHillsFront(bake.source,c,[sx,sy]);
    if(label==='shingle_cottage_b')shingleCottageFront(bake.source,c);
    if(label==='mid_century_a')eichlerCourt(bake.source,c,[sx,sy]);
    if(label==='raised_ranch_b')raisedRanchFront(bake.source,c,[sx,sy]);
    quality(bake,label);continuity(bake.source,world,label,horizontalRayMeshes);roofContinuity(bake.source,world,label);
   }finally{streetBake.dispose();bake.dispose();}
  });
  if(sx===sy){
   await photoDetails(p,label,evidence,[sx,sy]);
   console.log('SET_CASE '+JSON.stringify({id:label,fit:sx===0?'authored':sx<0?'min':'max'}));
  }
 }
}
console.log(`${passed} template-set checks passed; ${failed} failed`);
console.log('SHARD_RESULT '+JSON.stringify({passed,failed,plans:variants}));
if(failed)process.exitCode=1;
"""


def window_unit_regressions():
    trace = json.loads((ROOT / 'static/twin/neighbourhood/templates/suburban_1990s_a.trace.json').read_text(encoding='utf-8'))

    def windows(t, level):
        result = derive_openings(t)
        rows = [o for wall, oo in result['openings'].items() if wall.startswith(level+'-w')
                for o in oo if o.get('derived') == 'rule' and o['kind'] == 'window']
        assert rows, level+' needs derived windows to exercise donor selection'
        return {(o['width'], o['sill'], o['head'], o.get('split')) for o in rows}

    # A narrower eligible front unit must not beat the more frequent width.
    changed = deepcopy(trace)
    changed['openings']['main-w2'][0]['width'] = 2
    assert windows(changed, 'main') == {(3, 2, 7, 'double_hung')}
    # Wide sidelights/transoms are excluded too, even when their width wins.
    changed = deepcopy(trace)
    for row, label in zip(changed['openings']['main-w2'], ('wide-sidelight', 'wide-transom')):
        row.update(id=label, width=4)
    assert windows(changed, 'main') == {(3, 2, 7, 'double_hung')}
    # No eligible front unit on this storey: reuse the house's qualifying unit.
    changed = deepcopy(trace)
    for wall, rows in changed['openings'].items():
        if wall.startswith('upper-'):
            for row in rows:
                if row.get('derived') != 'rule' and row['kind'] == 'window':
                    row['width'] = 1.5
    assert windows(changed, 'upper') == {(3, 2, 7, 'double_hung')}
    # The house fallback has the same 2 ft floor as the storey selection.
    for width in (2.0, 2.25, 2.49):
        gap = deepcopy(changed)
        for wall, rows in gap['openings'].items():
            if wall.startswith('main-'):
                for row in rows:
                    if row.get('derived') != 'rule' and row['kind'] == 'window':
                        row.update(width=width, sill=2.25, head=6.75, split='fixed')
        assert windows(gap, 'upper') == {(width, 2.25, 6.75, 'fixed')}
    # Width alone must not combine three different units into one majority.
    tuples = deepcopy(trace)
    front = [o for wall, rows in tuples['openings'].items() if wall in ('main-w2', 'main-w6')
             for o in rows if o.get('derived') != 'rule' and o['kind'] == 'window']
    for o, width, head in zip(front, (3, 3, 3, 2.5), (6, 6.5, 7, 7)):
        o.update(width=width, head=head)
    assert windows(tuples, 'main') == {(2.5, 2, 7, 'double_hung')}
    # No qualifying house window: a real 3 x 4.5 ft default, with its own height.
    for rows in changed['openings'].values():
        for row in rows:
            if row.get('derived') != 'rule' and row['kind'] == 'window':
                row['width'] = 1.5
    changed['openings']['upper-w1'] = [dict(id='side-unit', kind='window', at=5,
                                          width=2.25, sill=2, head=7, split='fixed')]
    changed['openings']['garage-w0'].append(dict(id='garage-unit', kind='window', at=5,
                                               width=2.25, sill=2, head=7, split='fixed'))
    assert windows(changed, 'main') == {(3, 3, 7.5, None)}
    print('ok 8 window donor frequency / tuples / exclusions / 2.0-2.49 ft fallback / default regressions', flush=True)


def donor_fixtures():
    # Both side runs remain 27 ft or longer, so pairs are eligible. Keep
    # dimensions equal in the majority case to test panels in the count key.
    outline = [[0, 0], [40, 0], [40, 30], [0, 30]]
    def unit(width=4, panels=1, split='fixed'):
        return dict(kind='window', width=width, sill=2, head=7, panels=panels, split=split)
    cases = [
        ('synthetic-default', [], [3, 3, 7.5, None, 1]),
        ('single-before-narrower-pair', [unit(3.5, 2), unit()], [4, 2, 7, 'fixed', 1]),
        ('panels-separate-frequency', [unit(3.5, 2), unit(3.5), unit(4), unit(4)], [4, 2, 7, 'fixed', 1]),
        ('null-split-tie', [unit(split=None), unit(split='fixed')], [4, 2, 7, None, 1]),
    ]
    for name, donors, expected in cases:
        trace = dict(id=name, **{'class': 'rectangle'}, source={}, materials={},
                     footprint=outline, levels=[dict(id='main', elevation=0, ceiling=9, outline=outline)],
                     stretch=dict(x=[20], y=[15]), max_stretch=.1, estimates=[],
                     roof_sections=[], porches=[], openings={'main-w0': [
                         dict(o, id=f'front-{i}', at=5+i*8) for i, o in enumerate(donors)]})
        derived = derive_openings(trace)
        yield dict(id=name, expected=expected, template=compile_trace(derived))


def donor_fixture_regressions():
    fixtures = list(donor_fixtures())
    for fixture in fixtures:
        windows = [o for o in fixture['template']['plan']['buildings'][0]['openings']
                   if o['id'].startswith('derived-') and o['kind'] == 'window']
        assert windows, fixture['id']
        for o in windows:
            assert [o['width'], o['sill'], o['head'], o.get('split'), o.get('panels', 1)] == fixture['expected'], (fixture['id'], o)
    print('ok 4 synthetic default / single-first / panel identity / null split regressions', flush=True)
    return fixtures


def batch_clearance_regression():
    outline = [[0, 0], [60, 0], [60, 30], [0, 30]]
    trace = dict(id='batch-clearance', **{'class': 'rectangle'}, source={}, materials={},
                 footprint=outline, levels=[dict(id='main', elevation=0, ceiling=9, outline=outline)],
                 elastic=dict(x=[[1, 59]], y=[[10, 20]]), max_stretch=.2, estimates=[],
                 roof_sections=[], porches=[], openings={'main-w0': [
                     dict(id=f'front-{i}', kind='window', at=8+i*10, width=4, sill=2, head=7)
                     for i in range(2)]})
    result = derive_openings(trace)
    for wid in ('main-w1', 'main-w3'):
        rows = result['openings'][wid]
        assert len(rows) == 2, (wid, rows)
        for delta in (-6, 0, 6):
            centres = sorted(stretch_value(o['at'], trace['elastic']['y'], delta) for o in rows)
            assert centres[1]-centres[0] >= 5-1e-7, (wid, delta, centres)
    print('ok same-batch openings retain 1 ft separation at compression and expansion', flush=True)


def check_authored_sliders(template_id, openings):
    doubled = [o['id'] for o in openings if o.get('window_type') == 'slider' and 'panels' in o]
    assert not doubled, (template_id, 'one two-sash unit per slider window', doubled)


def main():
    from test_twin_neighbourhood_saltbox_js import main as saltbox_checks
    assert saltbox_checks() == 0
    batch_clearance_regression()
    window_unit_regressions()
    donor_rows = donor_fixture_regressions()
    paths = sorted((ROOT / 'static/twin/neighbourhood/templates').glob('*.json'))
    templates = [json.loads(p.read_text(encoding='utf-8')) for p in paths if not p.name.endswith('.trace.json')]
    assert set(EVIDENCE) <= {t['id'] for t in templates}, 'photo evidence rows must have matching templates'
    assert set(STRETCH_EXCEPTIONS) <= {t['id'] for t in templates}, 'remove stale stretch exceptions'
    compiled = {}
    for t in templates:
        assert normalize(t['plan']) == (t['plan'], []), t['id']
        if t['source']['kind'] == 'osm':
            assert t['source']['attribution'] == '\u00a9 OpenStreetMap contributors', t['id']
        trace_path = ROOT / f'static/twin/neighbourhood/templates/{t["id"]}.trace.json'
        trace = json.loads(trace_path.read_text(encoding='utf-8'))
        compiled[t['id']] = compile_trace(trace)
        assert compiled[t['id']] == t, f'{t["id"]}: offline compiler must reproduce the template'
        evidence = EVIDENCE[t['id']]
        estimated = evidence.get('estimated_openings', 8 if evidence.get('entry') else None)
        if estimated is not None:
            # A connected ground loop with garage cuts is all garage to
            # the derivation rule. These traces record side and rear by hand.
            assert not trace.get('derived_openings_rule'), t['id']
            authored = [o for rows in trace['openings'].values() for o in rows]
            check_authored_sliders(t['id'], authored)
            assert sum(o.get('why', '').startswith('Estimated') for o in authored) == estimated, t['id']
            assert not any(o.get('derived') for o in authored), t['id']
            continue
        derived = derive_openings(trace)
        assert derived == trace, f'{t["id"]}: persisted derived trace must be current'
        if t['id'] == 'craftsman_c':
            patios = [(wall, o['width']) for wall, rows in derived['openings'].items()
                      for o in rows if o['id'].startswith('derived-patio-')]
            assert patios == [('main-w5', 6)], 'Stanley patio slider uses the rear end of the clear left wall'
        for wall, rows in trace['openings'].items():
            evidenced = [o for o in rows if o.get('derived') != 'rule']
            assert [o for o in derived['openings'][wall] if o.get('derived') != 'rule'] == evidenced
        assert all(o.get('derived') == 'rule' for rows in derived['openings'].values()
                   for o in rows if o['id'].startswith('derived-'))
    from services import twin_house_saves, twin_store
    from services.twin_model_bridge import flatten
    from tools.neighbourhood_template import refresh_house_exports
    exports = 0
    with tempfile.TemporaryDirectory(prefix='chauffeur_template_set_') as scratch, patch.object(twin_store, 'DATA_DIR', scratch):
        for t in templates:
            # Use the compiler CLI's exact serializer and platform newlines.
            path = Path(scratch) / f'{t["id"]}.json'
            path.write_text(json.dumps(compiled[t['id']], indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
            assert path.read_bytes() == (ROOT / 'static/twin/neighbourhood/templates' / path.name).read_bytes(), path.name+' compiled byte parity'
        for path in (ROOT / 'tests/fixtures').glob('neighbourhood_template_suburban_1990s_a*.house.json'):
            (Path(scratch) / path.name).write_bytes(path.read_bytes())
        for t in templates:
            refresh_house_exports(t, Path(scratch))
        for path in sorted(Path(scratch).glob('*.house.json')):
            document = json.loads(path.read_text(encoding='utf-8'))
            assert path.read_bytes() == (ROOT / 'tests/fixtures' / path.name).read_bytes(), path.name+' fresh export byte parity'
            saved = twin_house_saves.upload(path.read_bytes(), None)
            assert not saved['notes'], (path.name, saved['notes'])
            uploaded = flatten(twin_house_saves.download(saved['save']['id'])['model'])
            openings = lambda p: [(o['id'], o['kind'], o['width'], o['sill'], o['head'])
                                  for b in p['buildings'] for o in b['openings']]
            assert openings(uploaded) == openings(document['model']), path.name
            exports += 1
    print(f'ok {exports} demo house exports reproduce and pass upload/download validation', flush=True)
    code, reports = run_template_shards(
        DRIVER, 'SET_CASE ', 850, standalone=True, omit=('SHARD_RESULT ',),
        evidence=EVIDENCE, stretchExceptions=STRETCH_EXCEPTIONS,
        donorFixtures=donor_rows)
    assert reports[0]['passed'] + reports[0]['failed'] == 6, 'standalone check count'
    passed = sum(report['passed'] for report in reports)
    failed = sum(report['failed'] for report in reports)
    print(f'{passed} template-set checks passed; {failed} failed')
    # Prairie adds36 checks; Modern Prairie adds39 including three rail checks:1500+75; 18 new variants; Saltbox adds 36:1575+36.
    assert passed + failed == 1611, 'template-set check count'
    plans = [plan for report in reports for plan in report['plans']]
    assert len(plans) == 378, 'stretched plan count'
    for p in plans:
        assert normalize(p) == (p, []), p['buildings'][0]['id']
    print(f'ok {len(templates)} authored and {len(plans)} stretched plans preserve all normalized records and ids')
    return code


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='chauffeur_template_set_data_', ignore_cleanup_errors=True) as data_dir:
        with patch.dict(os.environ, CHAUFFEUR_DATA_DIR=data_dir):
            sys.exit(main())
