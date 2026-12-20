"""Every local operation, including the kept gesture path, against a cold build."""
from pathlib import Path
import json
import re
import sys
import time
from twin_test_pool import PRIORITY, run_cases
from twin_editor_dom import run_node
from test_twin_scene_parity_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DRIVER = PRIORITY + PREFIX + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {fingerprintScene,PARITY_PROVEN,parityOpKey,planContentKey,planRenderKey}=await import(file('static/twin/scene_parity.js'));
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
const {yardKey}=await import(file('static/twin/twin_yard.js'));
// Furnishings must have real, asymmetric geometry: missing assets cannot prove a transform.
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
kit.manifest['test-chair']={model:'model.gltf',files:{'model.gltf':true}};
const {setPlantMixes}=await import(file('static/twin/plant_mixes.js'));
const bedMix={id:'mix-parity',name:'Parity Mix',archived:false,revision:1,fill:1,inset_ft:.5,rows:[{id:'r-parity',plant:{preset:'Bush 1'},height_ft:[2,2],width_ft:[2,2],depth_ft:[2,2],keep_proportions:true,weight:1,clump:[1,1],clump_spread:0,place:'anywhere',edge_band_ft:2,spacing:1,random_facing:false}]};
setPlantMixes([bedMix]);
window.location={href:'http://test/house/twin'};globalThis.fetch=async url=>String(url).endsWith('api/house/twin/plants')
 ?new Response(JSON.stringify({revision:0,species:{}}))
 :String(url).endsWith('api/house/twin/plant-mixes')
 ?new Response(JSON.stringify({revision:1,mixes:{[bedMix.id]:bedMix}})):({ok:false,status:404});
GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(1,2,3),new T.MeshStandardMaterial({name:'chair'})))});
const structureCases=new Set(['move_building','rotate_building','move_roof','move_roof_with_dormer','update_stair','set_building_base','set_room_floor_offset','place_device','set_foundation']);
const structureCase=structureCases.has(input.case?.replace(/_kept$/,''));
function renderDifferences(a,b,path=''){
 if(planRenderKey(a)===planRenderKey(b))return [];
 if(a&&b&&typeof a==='object'&&typeof b==='object')return [...new Set([...Object.keys(a),...Object.keys(b)])]
  .filter(k=>k!=='src').flatMap(k=>renderDifferences(a[k],b[k],path+'.'+k));
 return [{path,local:a,server:b}];
}
const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
const mirrorPlan=fixture(),mirrorBuilding=mirrorPlan.buildings[0],mirrorRun={id:'run:0',kind:'bath',host:{wall:'w0',side:'left'},at:8,elements:[{type:'vanity'}]};
mirrorBuilding.runs=[mirrorRun];
const mirrorFixture={...mirrorFixtures(mirrorPlan,mirrorBuilding,mirrorRun,0,'bar')[0],id:'fixture:00000000-0000-4000-8000-000000000037'};
assert.ok(mirrorFixture.anchor.host.frame==='piece');
const mirrorLights={style:'bar',entity:'light.demo_vanity',ids:[mirrorFixture.id]};
function corpusFixture(){
 if(input.parityPlan)return input.parityPlan;
 const p=fixture(),b=p.buildings[0];
 if(input.case==='update_chimney'||input.case?.startsWith('set_roof_pitch_chimney'))b.chimneys=[{id:'chimney',at:[4,4],size_ft:[3,3],top_ft:3}];
 if(input.case?.startsWith('add_stacked_tower_'))b.rooms[0].ceiling=input.case==='add_stacked_tower_micro'?6.5:8;
 b.joints=square(0,0).map((at,i)=>({id:'j'+i,level:'L1',at}));
 b.walls.forEach((w,i)=>w.joints=['j'+i,'j'+((i+1)%4)]);
 b.rooms[0].joints=b.joints.map(j=>j.id);
 b.levels[0].footprint=b.rooms[0].joints;
 b.levels.push({id:'L2',name:'Upper',elevation:9,ceiling:8,outline:square(0,0)});
 b.rooms.push({id:'upper',level:'L2',polygon:square(0,0),state:'settled'});
 if(input.case==='update_panels'||input.case==='update_forward'||input.case==='update_sink_style'||input.case==='update_upper_microwave')b.runs=[{id:'run:0',kind:'kitchen',host:{wall:'w0',side:'left'},at:8,elements:[{type:input.case==='update_forward'?'base':input.case==='update_sink_style'?'sink':'range',width_in:30}]}];
 if(input.case?.startsWith('update_island_back_'))b.runs=[{id:'run:0',kind:'island',host:{floor:'room'},at:[6,6],faces:'both',back:{depth_in:9,elements:[{type:'base',width_in:36}]},ends:{left:'cabinet',depth_in:15},elements:[{type:'base',width_in:36}]}];
 if(['update_table','table_to_island','table_to_default_island'].includes(input.case))b.runs=[{id:'run:0',kind:'island',form:'table',host:{floor:'room'},at:[6,6],length_in:84}];
 if(['update_bath_element','add_bath_lights','delete_bath_lights'].includes(input.case))b.runs=[{id:'run:0',kind:'bath',host:{wall:'w0',side:'left'},at:8,elements:[{type:'vanity'}]}];
 if(input.case==='update_bath_glass_side')b.runs=[{id:'run:0',kind:'bath',host:{wall:'w0',side:'left'},at:8,elements:[{type:'shower',variant:'walk_in'}]}];
 if(input.case==='delete_bath_lights'){b.runs[0].elements[0].upper={type:'mirror',lights:mirrorLights};p.light_fixtures={'light.demo_vanity':[structuredClone(mirrorFixture)]};}
 if(input.case==='island_to_table')b.runs=[{id:'run:0',kind:'island',host:{floor:'room'},at:[6,6],elements:[{type:'base',width_in:36}],faces:'both'}];
 if(input.case==='rotate_bath_floor')b.runs=[{id:'run:0',kind:'bath_floor',host:{floor:'room'},at:[6,6],elements:[{type:'freestanding_tub',variant:'slipper'}]}];
 if(input.case==='update_island_room')b.runs=[{id:'run:0',kind:'island',host:{floor:'upper'},at:[4,4],elements:[{type:'base',width_in:36}]}];
 b.walls.push(...b.walls.map(w=>({...structuredClone(w),id:'upper-'+w.id,level:'L2',joints:w.joints.map(id=>'upper-'+id)})));
 b.joints.push(...b.joints.map(j=>({...structuredClone(j),id:'upper-'+j.id,level:'L2'})));
 b.roof.sections[0].plate=17;
 b.openings.push({id:'window',wall:'w1',level:'L1',kind:'window',at:6,width:3,sill:3,head:6,state:'settled'});
 if(input.case?.includes('_gable'))b.openings.push({id:'upwin',kind:'window',section:'roof',gable:'rear',x:12,y:6,width:2,sill:1,head:3});
 if(input.case?.includes('_lower_roof')){
  b.roof.sections.push({id:'lean',roof:'roof',kind:'shed',rect:[10.5,0,16,12],plate:13,pitch:3,low_side:'x1',overhang:.5});
  b.openings.push({id:'upwin',wall:'upper-w1',level:'L2',kind:'window',at:6,width:3,sill:1,head:3});
 }
 b.items=[{id:'item',asset:'test-chair',host:{wall:'w2',at:4,height:4},position:[8,12,4]}];
 b.roofs=[{id:'roof',level:'L2',area:square(0,0),edges:[{setting:'sloped',pitch:6},{setting:'gable'},{setting:'sloped',pitch:6},{setting:'gable'}]}];
 b.items.push({id:'roof-item',asset:'test-chair',host:{roof:'roof',edge:0,at:4,z:1}});
 if(input.case?.includes('_room_fireplace')){
  b.fireplaces=[{id:'fire:0',host:{wall:'w0',side:'left'},at:9,width_ft:3,depth_ft:2},
                {id:'fire:1',host:{wall:'w3',side:'left'},at:6,width_ft:3}];
  b.items.push(...[0,1].map(i=>({id:`hung:${i}`,asset:'test-chair',host:{fireplace:`fire:${i}`,at:.5,z:6},offset:.25})));
 }
 if(input.case?.includes('_no_roof_item'))b.items=b.items.filter(p=>p.id!=='roof-item');
 if(input.case?.includes('_roof_')){
  b.rooms.find(r=>r.id==='upper').joints=['upper-j0','upper-j1','upper-j2','upper-j3'];
  b.levels[1].footprint=['upper-j0','upper-j1','upper-j2','upper-j3'];
  if(!input.case.includes('set_roof_kind'))b.openings.push({id:'gable-window',kind:'window',section:'roof',gable:'rear',x:12,y:6,width:2,sill:1,head:3});
  if(input.case.includes('_roof_hip'))b.roof.sections[0].kind='hip';
  if(input.case.includes('_roof_join')||input.case.includes('set_roof_pitch_join'))b.roof.sections.push({id:'join',roof:'join',kind:'shed',rect:[10.5,0,16,12],plate:13,pitch:3,low_side:'x1',overhang:.5});
  if(input.case.includes('_roof_awning')){
   const support={kind:'post',count:2,size_ft:.5};
   b.roof.sections.push({id:'awning',roof:'awning',level:'L2',kind:'shed',rect:[12,0,18,12],area:[[12,0],[18,0],[18,12],[12,12]],plate:16,pitch:3,low_side:'x1',overhang:.5,support});
   b.roofs.push({id:'awning',level:'L2',area:[[12,0],[18,0],[18,12],[12,12]],kind:'shed',support,host:{edge:3}});
  }
  if(input.case.includes('_roof_extension'))b.roof.extensions=[{id:'extension',kind:'shed_continuation',section:'roof',to_x:16,pitch:3,overhang:.5}];
  if(input.case.includes('_roof_dormer')||input.case.includes('set_roof_pitch_dormer')){
   b.dormers=[{id:'dormer',roof:'roof',edge:0,at:6,width:4,pitch:8,plate_offset:0,state:'settled'}];
   b.roof.sections.push({id:'dormer',roof:'roof',kind:'gable',ridge:'y',rect:[4,0,8,6],dormer_of:[0,0,12,12],plate:17,pitch:8,overhang:.5});
  }
 }
 if(input.case?.includes('_stairwell')){
  b.stairs=[{id:'stairs',level:'L1',to_level:'L2',from:[2,4],to:[8,4],width:2,rise_to:9,risers:12,state:'settled',ceiling:'sloped',rail:'both'}];
  b.rooms.find(r=>r.id==='upper').joints=['upper-j0','upper-j1','upper-j2','upper-j3'];
  b.levels[1].footprint=['upper-j0','upper-j1','upper-j2','upper-j3'];
 }
 b.anchors=[{id:'anchor',kind:'outlet',host:{wall:'w3',at:5,height:2},position:[0,7,2]}];
 b.porches=[{id:'porch',level:'L1',polygon:[[0,-5],[12,-5],[12,0],[0,0]],floor:0,screened:false,
  columns:[{id:'post:porch:0',at:[1,-4],size:.5},{id:'post:porch:1',at:[11,-4],size:.5}]}];
 if(input.case?.includes('_porch_clipped') || input.case?.includes('_porch_wrap')){
  // A rectangle clipped around the house's front-right corner, roof None.
  const polygon=[[0,0],[0,-10],[18,-10],[18,6],[12,6],[12,0]], ids=['j0','cp1','cp2','cp3','cp4','j1'];
  for(let i=1;i<5;i++)b.joints.push({id:ids[i],level:'L1',at:[...polygon[i]]});
  b.rooms.push({id:'porch',kind:'porch',level:'L1',joints:ids,polygon,state:'settled'});
  for(let i=0;i<4;i++)b.walls.push({id:'clipped-edge'+i,level:'L1',kind:'separator',state:'settled',
   joints:[ids[i],ids[i+1]],from:[...polygon[i]],to:[...polygon[i+1]],height:8,thickness:.5,exterior:false});
  // Flatten splits the shared house side at cp4; no duplicate separator.
  const east=b.walls.find(w=>w.id==='w1');
  b.walls.push({...structuredClone(east),id:'w1b',from:[12,6],joints:['cp4','j2']});
  east.to=[12,6];east.joints=['j1','cp4'];
  b.rooms[0].joints=['j0','j1','cp4','j2','j3'];
  b.rooms[0].polygon=[[0,0],[12,0],[12,6],[12,12],[0,12]];
  b.levels[0].footprint=[...b.rooms[0].joints];
  b.openings.find(o=>o.id==='window').at=3;
  b.porches[0].polygon=structuredClone(polygon);
  b.porches[0].columns=[{id:'post:porch:0',at:[0,-10],size:.5},{id:'post:porch:1',at:[18,-10],size:.5}];
  if(input.case.includes('_porch_wrap')){
   b.roof.sections.push(...structuredClone(input.serverWrap.sections));
   b.roofs.push(...structuredClone(input.serverWrap.records));
  }
 }
 if(input.case?.includes('_porch_room')){
  b.joints.push({id:'pj0',level:'L1',at:[0,-5]},{id:'pj1',level:'L1',at:[12,-5]});
  b.rooms.push({id:'porch',kind:'porch',level:'L1',joints:['pj0','pj1','j1','j0'],polygon:structuredClone(b.porches[0].polygon),state:'settled'});
  for(const [i,joints] of [['0',['pj0','pj1']],['1',['pj1','j1']],['2',['j0','pj0']]]){
   const positions=new Map(b.joints.map(j=>[j.id,j.at]));
   b.walls.push({id:'porch-edge'+i,kind:'separator',level:'L1',joints,from:positions.get(joints[0]),to:positions.get(joints[1]),exterior:false,height:8,thickness:.5,state:'settled'});
  }
  b.porches[0].floor=1;
  b.porches[0].stairs=[{id:'pstair:porch:0',at:[3,-5],width_ft:3,riser_in:7,tread_in:11,treads:true}];
  b.roof.sections.push({id:'porch-roof',kind:'gable',rect:[0,-5,12,0],plate:8,pitch:4,ridge:'y',overhang:.5,gable_beam:true});
 }
 // Edge posts split real screen panels; the front gable beam bears over them.
 // Keep the unscreened fixture intact so both variants must prove each op.
 if(input.case?.includes('_porch_post_screened') || input.case?.includes('_porch_room_screened')){
  b.porches[0].screened=true;
  b.porches[0].columns.forEach(c=>c.at[1]=-5);
  if(!b.roof.sections.some(s=>s.id==='porch-roof'))b.roof.sections.push({id:'porch-roof',kind:'gable',rect:[0,-5,12,0],plate:8,pitch:4,ridge:'y',overhang:.5,gable_beam:true});
 }
 if(input.case?.includes('_porch_beam') || input.case?.includes('_gable_ends') || input.case?.includes('_closed_end_wall')){
  b.roof.sections.push({id:'porch-roof',roof:'porch-roof',level:'L1',kind:'gable',rect:[0,-5,12,0],plate:8,pitch:4,ridge:'y',overhang:.5,
   ...(input.case.includes('_closed_end_wall')?{gable_ends:{y0:'closed'}}:{})});
  b.roofs.push({id:'porch-roof',level:'L1',kind:'gable',plate:8,pitch:4,ridge:'y',area:[[0,-5],[12,-5],[12,0],[0,0]],edges:[{setting:'gable'},{setting:'sloped'},{setting:'gable'},{setting:'sloped'}],
   ...(input.case.includes('_closed_end_wall')?{gable_ends:{y0:'closed'}}:{})});
  b.walls.push({id:'end-source',level:'L1',from:[-4,-5],to:[0,-5],height:3,thickness:.5,exterior:true,state:'settled'});
 }
 // Edge matching has a one-foot band even when the slab and roof rectangles
 // do not overlap. Keep real posts and steps to catch duplicate owner ranges.
 if(input.case?.includes('_edge_band')){
  const s=b.roof.sections.find(s=>s.id==='porch-roof'),r=b.roofs.find(r=>r.id==='porch-roof');
  s.rect=[0,-10,12,-5.75];s.overhang=input.case.includes('_gable_ends')?0:1;
  if(input.case.includes('_porch_beam'))s.plate=r.plate=9.5;
  r.area=[[0,-10],[12,-10],[12,-5.75],[0,-5.75]];r.overhang=s.overhang;
  b.porches[0].floor=2;
  b.porches[0].stairs=[{id:'pstair:porch:0',at:[3,-5],width_ft:3,riser_in:7,tread_in:11,treads:true}];
 }
 // Main added porch-stair ops after the original corpus. Give those cases a
 // raised porch so both their settled and handle-preview paths draw real steps.
 if(input.case?.includes('_porch_sides')){
  b.porches[0].columns.forEach(c=>c.at[1]=-5);
  b.roof.sections.push({id:'porch-roof',kind:'gable',rect:[0,-5,12,0],plate:8,pitch:4,ridge:'y',overhang:.5,gable_beam:true});
  if(input.case.includes('_open') || input.case.includes('_skip') || input.case.includes('_railing'))b.porches[0].sides={type:'screened'};
  if(input.case.includes('_railing_legacy')){delete b.porches[0].sides;b.porches[0].screened=true;}
  if(input.case.includes('_railing_knee'))b.porches[0].sides={type:'screened',lower:'knee_wall'};
 }
 if(input.case?.includes('_porch_door')){
  b.porches[0].sides={type:'screened'};b.porches[0].doors=[{id:'pdoor:porch:0',at:[3,-5]}];
  if(input.case.includes('_model_none'))b.porches[0].doors[0].model='retired-demo-door';
  b.roof.sections.push({id:'porch-roof',kind:'shed',rect:[0,-5,12,0],plate:8,pitch:2,low_side:'y0',overhang:.5});
 }
 if(input.case?.includes('_porch_fireplace')){
  b.porches[0].sides={type:'screened'};b.porches[0].fireplaces=[{id:'pfire:porch:0',at:[3,-5],width_ft:3}];
  b.porches[0].stairs=[];
  if(input.case.includes('_model_none'))b.porches[0].fireplaces[0].model='retired-demo-door';
  b.roof.sections.push({id:'porch-roof',kind:'shed',rect:[0,-5,12,0],plate:8,pitch:2,low_side:'y0',overhang:.5});
 }
 if(input.case?.includes('_porch_stair')){
  b.porches[0].floor=2;
  b.porches[0].stairs=[{id:'pstair:porch:0',at:[3,-5],width_ft:3,riser_in:7,tread_in:11,treads:true}];
 }
 // A real shared partition: both room loops contain its endpoints.
 if(input.case?.includes('_shared')){
  b.joints.push({id:'j4',level:'L1',at:[6,0]},{id:'j5',level:'L1',at:[6,12]});
  const w0=b.walls.find(w=>w.id==='w0'),w2=b.walls.find(w=>w.id==='w2');
  b.walls.push({...structuredClone(w0),id:'w0b',from:[6,0],joints:['j4','j1']},
   {...structuredClone(w2),id:'w2b',from:[6,12],joints:['j5','j3']},
   {id:'shared',level:'L1',from:[6,0],to:[6,12],joints:['j4','j5'],height:8,thickness:.5,exterior:false,state:'settled'});
  w0.to=[6,0];w0.joints=['j0','j4'];w2.to=[6,12];w2.joints=['j2','j5'];
  b.rooms[0].joints=['j0','j4','j5','j3'];b.rooms[0].polygon=[[0,0],[6,0],[6,12],[0,12]];
  b.rooms.push({id:'right',level:'L1',joints:['j4','j1','j2','j5'],polygon:[[6,0],[12,0],[12,12],[6,12]],state:'settled'});
  b.levels[0].footprint=['j0','j4','j1','j2','j5','j3'];
 }
 // Move the upper slab clear so this room has an actual sloped roof ceiling.
 if(input.case?.includes('_vaulted')){
  b.rooms[0].flat_ceiling=false;b.rooms[0].ceiling_material={id:'ceramic'};
  b.rooms.find(r=>r.id==='upper').polygon=square(30,0);b.levels[1].outline=square(30,0);
  for(const w of b.walls.filter(w=>w.level==='L2')){w.from[0]+=30;w.to[0]+=30;}
  for(const j of b.joints.filter(j=>j.level==='L2'))j.at[0]+=30;
 }
 p.light_fixtures=input.case==='delete_bath_lights'?{'light.demo_vanity':[structuredClone(mirrorFixture)]}:input.case==='add_bath_lights'?{}:{'light.test':[{id:'lamp',shape:'point',ref:'ceiling',building:'a',level:'L1',at:[6,6,0]}]};
 if(input.case?.startsWith('set_bath_')){
  const style=input.case==='set_bath_ceiling'?'pendants':'bar';
  const r={...structuredClone(mirrorRun),elements:[{type:'vanity',upper:{type:'mirror'}}]};b.runs=[r];
  const fixtures=mirrorFixtures(p,b,r,0,style).map((f,i)=>({...f,id:`fixture:00000000-0000-4000-8000-${String(40+i).padStart(12,'0')}`}));
  r.elements[0].upper.lights={style,entity:'light.demo_vanity',ids:fixtures.map(f=>f.id)};
  p.light_fixtures={'light.demo_vanity':fixtures};
 }
 p.effect_fixtures=[{id:'effect',type:'fountain',shape:'point',ref:'ground',at:[25,25,0]}];
 p.site={lot:square(-10,-10,80),terraces:[{id:'pad',polygon:square(18,0,6),height:.5,blend:0}],
  beds:[{id:'bed',polygon:square(24,24,4),elevation:2}],
  hardscape:[{id:'path',kind:'path',points:[[16,0],[16,15]],width:2}],pool:{polygon:square(20,20,10),depth:5,
   features:[{id:'ledge',kind:'ledge',polygon:square(20,20,2),depth_in:10}]},
  furniture:[{id:'chair',asset:'test-chair',at:[30,0]}],look:{lawn:{tint:'#224422',amount:.2}}};
 if(input.case?.includes('bed_plant')){
  p.site.beds=[{id:'bed',polygon:square(35,35,8),elevation:2,plants:{mix:'mix-parity',seed:1,pins:[{row:'r-parity',at:[39,39],size:[2,2,2],rotation:0,seed:1,from:[37,37,1]}]}}];
 }
 if(input.case?.includes('grade_mark'))p.site.grade_marks=[{id:'berm',kind:'line',points:[[40,35],[50,35]],heights:[1,2],blends:[6,8]}];
 if(input.case?.includes('_pad_blend')||input.case?.includes('_pad_zero_rise')||input.case?.includes('_pad_corner')||input.case?.includes('_pad_wall_top'))
  Object.assign(p.site.terraces[0],{rise_ft:[0,1,2,1],blends:[2,4,6,8],edges:Array.from({length:4},()=>({edge:'slope'}))});
 // Saved plans have canonical defaults; the editor copies the latest wall
 // when changing Top, including thickness and the above-ground offset.
 if(input.case?.includes('_pad_wall_top'))p.site.terraces[0].edges=[{edge:'sharp',wall:{material:'block',thickness_in:8,above_in:0,
  ...(!input.case.endsWith('_stepped')?{top:'stepped'}:{})}},{edge:'slope'},{edge:'slope'},{edge:'slope'}];
 if(input.case?.includes('_under_building'))p.site.terraces.push({id:'under-b',polygon:square(39,-1,14),height:1,blend:0});
 if(input.case?.includes('_site_planting')){
  p.site.planting=[{id:'cmp-shrub',kind:'shrub',preset:'shrub',at:[32,20],height:3,seed:7,by:'compose',object_kind:'plant'}];
  // Connected plans preserve cached/notched room outlines across ordinary
  // object edits. A server normalization must not turn this into topology.
  b.stairs=[{id:'stairs',level:'L1',to_level:'L2',from:[2,4],to:[8,4],width:2,rise_to:9,risers:12,state:'settled',ceiling:'sloped',rail:'both'}];
  b.rooms.find(r=>r.id==='upper').polygon=[[0,0],[12,0],[12,12],[0,12],[0,5],[8,5],[8,3],[0,3]];
 }
 if(input.case?.includes('_auto_terrace'))p.site.terraces.push({id:'raised',polygon:square(12.5,0,14),height:2,blend:0});
 if(input.case?.includes('_porch_beam_room'))b.rooms.push({...structuredClone(b.porches[0]),kind:'porch'});
  if(structureCase){
   b.foundation={mode:'fixed',offset_ft:0,thickness_ft:1};
   b.stairs=[{id:'stairs',level:'L1',to_level:'L2',from:[1,4],to:[11,4],width:2,rise_to:9,risers:15,state:'settled',ceiling:'sloped',rail:'both'}];
   for(const [list,id] of [['items','floor-item'],['anchors','floor-anchor'],['devices','floor-device']]){
    (b[list]||=[]).push({id,...(list==='items'?{asset:'test-chair'}:list==='devices'?{device:'sensor.floor'}:{kind:'outlet'}),
     host:{floor:'room',u:.5,v:.5},offset:1,position:[6,6,1]});
   }
   if(input.case.startsWith('move_roof_with_dormer'))b.dormers=[{id:'dormer',roof:'roof',edge:0,at:6,width:4,pitch:8,plate_offset:0,state:'settled'}];
   if(input.case.startsWith('set_foundation'))b.foundation={mode:'auto',offset_ft:0,thickness_ft:1};
  }
 if(['move_yard_fireplace','update_yard_fireplace','delete_yard_fireplace'].includes(input.case))p.site.fireplaces=[{id:'yard_fire:0',at:[25,-12],band_in:4,mantel:{style:'full'},hearth:{}}];
 return p;
}
const cases={
 add_bath_lights:{op:'batch',ops:[{op:'add_light_fixture',entity_id:mirrorLights.entity,fixture:mirrorFixture},{op:'update_run',building:'a',run:'run:0',elements:[{type:'vanity',upper:{type:'mirror',lights:mirrorLights}}]}]},
 delete_bath_lights:{op:'batch',ops:[{op:'delete_light_fixture',entity_id:mirrorLights.entity,id:mirrorFixture.id},{op:'delete_run',building:'a',run:'run:0'}]},
 add_bath_wet_preset:{op:'add_run',building:'a',kind:'bath',wall:'w0',side:'left',at:8,preset:'tub_shower'},
 add_bath_floor:{op:'add_run',building:'a',kind:'bath_floor',room:'room',at:[6,6],elements:[{type:'freestanding_tub',variant:'slipper',filler:'right'}]},
 rotate_bath_floor:{op:'update_run',building:'a',run:'run:0',rotation:397},
 add_bath_preset:{op:'add_run',building:'a',kind:'bath',wall:'w0',side:'left',at:8,preset:'double_vanity'},
 update_bath_glass_side:{op:'update_run',building:'a',run:'run:0',elements:[{type:'shower',variant:'walk_in',glass_side:'right',front:'door',frame:'semi',trim:'metal',tile_top:'glass'}],materials:{frame:{color:'#aa7733'}}},
 update_bath_element:{op:'update_run',building:'a',run:'run:0',elements:[{type:'vessel_vanity',variant:'floating',upper:{type:'medicine',mount:'recessed'}}]},
 add_table:{op:'add_run',building:'a',kind:'island',form:'table',host:{floor:'room'},at:[6,6]},
 update_table:{op:'update_run',building:'a',run:'run:0',length_in:96,width_in:42,height_in:30,legs:'inset'},
 table_to_default_island:{op:'update_run',building:'a',run:'run:0',form:'island'},
 table_to_island:{op:'update_run',building:'a',run:'run:0',form:'island',elements:[{type:'base',width_in:36}]},
 island_to_table:{op:'update_run',building:'a',run:'run:0',form:'table'},
 update_sink_style:{op:'update_run',building:'a',run:'run:0',elements:[{type:'sink',width_in:30,style:'apron'}]},
 add_rangetop:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,elements:[{type:'rangetop',forward_in:2}]},
 update_panels:{op:'update_run',building:'a',run:'run:0',elements:[{type:'dishwasher',panels:'left'}]},
 update_forward:{op:'update_run',building:'a',run:'run:0',elements:[{type:'base',width_in:30,forward_in:3}]},
 update_upper_microwave:{op:'update_run',building:'a',run:'run:0',elements:[{type:'range',width_in:30,upper:{type:'microwave'}}]},
 add_built_in_preset:{op:'add_run',building:'a',wall:'w0',side:'left',kind:'built_in',preset:'mudroom_bench'},
 add_laundry_single:{op:'add_run',building:'a',wall:'w0',side:'left',kind:'built_in',at:8,elements:[{type:'laundry',variant:'single',width_in:27,upper:{type:'cabinet'}}]},
 update_island_back_ends:{op:'update_run',building:'a',run:'run:0',back:{depth_in:12,elements:[{type:'base',width_in:24,variant:'drawers'},{type:'shelves',width_in:12}]},ends:{left:'shelves',right:'full_panel',depth_in:18}},
 update_island_back_even:{op:'update_run',building:'a',run:'run:0',back:{depth_in:24,elements:[]},ends:{left:'panel',right:'panel',depth_in:12}},
 add_island_back_ends:{op:'add_run',building:'a',kind:'island',host:{floor:'room'},at:[6,6],faces:'both',back:{depth_in:12,elements:[{type:'base',width_in:36},{type:'shelves',width_in:24},{type:'base',width_in:18,variant:'drawers'}]},ends:{left:'cabinet',right:'full_panel',depth_in:15}},
 add_island:{op:'add_run',building:'a',kind:'island',host:{floor:'room'},at:[6,6]},
 update_island_room:{op:'update_run',building:'a',run:'run:0',room:'room',at:[6,6]},
 add_stacked_tower:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,elements:[{type:'oven_tower',upper:{type:'stacked'}}]},
 add_stacked_tower_double:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,elements:[{type:'oven_tower',variant:'double_oven',upper:{type:'stacked'}}]},
 add_stacked_tower_micro:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,elements:[{type:'oven_tower',variant:'oven_micro',upper:{type:'stacked'}}]},
 add_stacked_tower_wine:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,elements:[{type:'wine_column',model:'invented',upper:{type:'stacked'}}]},
 add_stacked_glass_solid:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,style:{door:'glass'},elements:[{type:'base',upper:{type:'stacked'}},{type:'base',upper:{type:'stacked',glass:'solid'}}]},
 add_stacked_glass:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,elements:[{type:'base',upper:{type:'stacked',glass:'top'}},{type:'pantry',upper:{type:'stacked',glass:'both'}},{type:'base',upper:{type:'stacked',glass:'lower'}}]},
 add_kitchen_details:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,backsplash:'full',elements:[{type:'base',width_in:36,upper:{type:'stacked'}},{type:'range',width_in:30,upper:{type:'chimney_hood'}},{type:'base',width_in:36,upper:{type:'floating_shelf'}}]},
 add_kitchen_extension:{op:'add_run',building:'a',wall:'w0',side:'left',at:8,elements:[{type:'base',width_in:36}],extension:{end:'end',length_in:48}},
 update_chimney:{op:'update_chimney',building:'a',chimney:'chimney',at:[5,4],top_ft:4,cap:false},
 move_building:{op:'move_building',building:'a',to:[2,3]},
 rotate_building:{op:'rotate_building',building:'a',rotation:30,about:[6,6]},
 move_roof:{op:'move_roof',building:'a',id:'roof',by:[1,2]},
 move_roof_with_dormer:{op:'move_roof',building:'a',id:'roof',by:[1,2]},
 update_stair:{op:'update_stair',building:'a',id:'stairs',from:[1,5],to:[11,5]},
 set_building_base:{op:'set',building:'a',id:'a',field:'base',value:1},
 set_bath_ceiling:{op:'set',building:'a',id:'L1',field:'ceiling',value:10},
 set_bath_wall_thickness:{op:'set',building:'a',id:'w0',field:'thickness',value:.8},
 set_room_floor_offset:{op:'set',building:'a',id:'room',field:'floor_offset_ft',value:1},
 place_device:{op:'place_device',building:'a',device:'sensor.floor',host:{floor:'room',u:.6,v:.5},offset:2},
 set_foundation:{op:'set_foundation',building:'a',foundation:{mode:'auto',offset_ft:1,thickness_ft:1}},
 batch_structure_site:{op:'batch',ops:[{op:'move_joint',building:'a',joint:'j2',to:[13,13]},{op:'move_site_item',list:'furniture',id:'chair',by:[1,0]}]},
 move_wall_stairwell:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 move_room_stairwell:{op:'move_room',building:'a',room:'upper',by:[1,0]},
 move_joint_stairwell:{op:'move_joint',building:'a',joint:'upper-j2',to:[13,13]},
 set_roof_plate_stairwell:{op:'set',building:'a',id:'roof',field:'plate',value:18},
 update_pad_under_building:{op:'update_pad',id:'under-b',height:2},
 set_object_site_planting:{op:'set_object',list:'planting',id:'cmp-shrub',properties:{scale:1.2}},
 set_porch_wrap_pitch:{op:'set',building:'a',id:'wrap-front',field:'pitch',value:5},
 set_porch_wrap:{op:'set',building:'a',id:'wrap-side',field:'overhang',value:.5},
 set_porch_wrap_overhang_zero:{op:'set',building:'a',id:'wrap-side',field:'overhang',value:0},
 move_joint_porch_wrap:{op:'move_joint',building:'a',joint:'j1',to:[13,0]},
 move_joint_porch_clipped:{op:'move_joint',building:'a',joint:'cp2',to:[20,-11]},
 set_porch_beam:{op:'set',building:'a',id:'porch',field:'porch_beam',value:false},
 set_porch_beam_edge_band:{op:'set',building:'a',id:'porch',field:'porch_beam',value:false},
 set_porch_beam_room:{op:'set',building:'a',id:'porch',field:'porch_beam',value:false},
 set_gable_ends:{op:'set',building:'a',id:'porch-roof',field:'gable_ends',value:{y0:'pent'}},
 set_gable_ends_edge_band:{op:'set',building:'a',id:'porch-roof',field:'gable_ends',value:{y1:'closed'}},
 set_closed_end_wall:{op:'set',building:'a',id:'end-source',field:'thickness',value:.8},
 set_roof_plate:{op:'set',building:'a',id:'roof',field:'plate',value:18},
 set_roof_pitch_chimney:{op:'set',building:'a',id:'roof',field:'pitch',value:9},
 set_roof_pitch:{op:'set',building:'a',id:'roof',field:'pitch',value:9},
 set_roof_overhang:{op:'set',building:'a',id:'roof',field:'overhang',value:1.5},
 set_roof_kind:{op:'set',building:'a',id:'roof',field:'kind',value:'hip'},
 set_roof_ridge_gable_window:{op:'set',building:'a',id:'roof',field:'ridge',value:'y'},
 set_roof_pitch_join:{op:'set',building:'a',id:'roof',field:'pitch',value:9},
 set_roof_plate_lower_roof:{op:'set',building:'a',id:'lean',field:'plate',value:14},
 set_roof_pitch_dormer:{op:'set',building:'a',id:'roof',field:'pitch',value:9},
 move_wall_porch_room:{op:'move_wall',building:'a',wall:'w0',by:-1},
 move_joint_porch_room:{op:'move_joint',building:'a',joint:'j0',to:[-1,0]},
 move_room_porch_room:{op:'move_room',building:'a',room:'room',by:[1,0]},
 move_wall_porch_room_screened:{op:'move_wall',building:'a',wall:'w0',by:-1},
 move_wall_roof_gable:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 move_wall_roof_hip:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 move_joint_roof_join:{op:'move_joint',building:'a',joint:'upper-j2',to:[13,13]},
 move_wall_roof_awning:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 move_wall_roof_extension:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 move_wall_roof_dormer:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 move_wall_roof_extension_no_roof_item:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 move_wall_roof_dormer_no_roof_item:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 move_room_roof_room:{op:'move_room',building:'a',room:'upper',by:[1,0]},
 resize_opening_gable:{op:'resize_opening',building:'a',id:'upwin',width:3},
 move_hosted_gable:{op:'move_hosted',building:'a',id:'upwin',sill:2,head:4},
 move_room_fireplace:{op:'update_fireplace',building:'a',fireplace:'fire:0',host:{wall:'w2',side:'left'},at:8,depth_ft:3},
 delete_room_fireplace:{op:'delete_fireplace',building:'a',fireplace:'fire:0'},
 delete_room_fireplace_generic:{op:'delete',building:'a',id:'fire:0'},
 rehost_room_fireplace_item:{op:'move_hosted',building:'a',id:'hung:0',host:{wall:'w2',side:'left',at:5,z:5}},
 mount_room_fireplace_item:{op:'move_hosted',building:'a',id:'item',host:{fireplace:'fire:0',at:-.5,z:6}},
 spin_room_fireplace_item:{op:'set_object',building:'a',id:'hung:0',properties:{rotation:45}},
 move_wall_lower_roof:{op:'move_wall',building:'a',wall:'upper-w1',by:-1},
 resize_opening_lower_roof:{op:'resize_opening',building:'a',id:'upwin',width:4},
 update_porch_post_cancelled:{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4],size:.75},
 move_joint_auto_terrace:{op:'move_joint',building:'a',joint:'j2',to:[13,13]},
 update_porch_sides_screened:{op:'update_porch_sides',building:'a',porch:'porch',type:'screened'},
 update_porch_sides_railing:{op:'update_porch_sides',building:'a',porch:'porch',type:'railing',lower:'cable'},
 update_porch_sides_railing_legacy:{op:'update_porch_sides',building:'a',porch:'porch',type:'railing'},
 update_porch_sides_railing_knee:{op:'update_porch_sides',building:'a',porch:'porch',type:'railing'},
 update_porch_sides_skip:{op:'update_porch_sides',building:'a',porch:'porch',skip:[[6,-5]]},
 update_porch_sides_skip_duplicate:{op:'update_porch_sides',building:'a',porch:'porch',skip:[[6,-5],[6.5,-5],[999,999]]},
 update_porch_sides_open:{op:'update_porch_sides',building:'a',porch:'porch',type:'open'},
 add_porch_door:{op:'add_porch_door',building:'a',porch:'porch',at:[9,-5],id:'pdoor:porch:1'},
 update_porch_door_width:{op:'update_porch_door',building:'a',porch:'porch',door:'pdoor:porch:0',width_ft:5},
 update_porch_door_hinge:{op:'update_porch_door',building:'a',porch:'porch',door:'pdoor:porch:0',hinge:'right'},
 update_porch_door_model_none:{op:'update_porch_door',building:'a',porch:'porch',door:'pdoor:porch:0',model:null},
 delete_porch_door:{op:'delete_porch_door',building:'a',porch:'porch',door:'pdoor:porch:0'},
 add_porch_fireplace:{op:'add_porch_fireplace',building:'a',porch:'porch',at:[9,-5],id:'pfire:porch:1',width_ft:3},
 update_porch_fireplace_width:{op:'update_porch_fireplace',building:'a',porch:'porch',fireplace:'pfire:porch:0',width_ft:5},
 update_porch_fireplace_placement:{op:'update_porch_fireplace',building:'a',porch:'porch',fireplace:'pfire:porch:0',placement:'bump_out'},
 update_porch_fireplace_model_none:{op:'update_porch_fireplace',building:'a',porch:'porch',fireplace:'pfire:porch:0',model:null},
 delete_porch_fireplace:{op:'delete_porch_fireplace',building:'a',porch:'porch',fireplace:'pfire:porch:0'},
 update_porch_fireplace_fire:{op:'update_porch_fireplace',building:'a',porch:'porch',fireplace:'pfire:porch:0',fire:{on:true}},
 add_porch_stair:{op:'add_porch_stair',building:'a',porch:'porch',id:'pstair:porch:1',at:[9,-5],width_ft:3,riser_in:7,tread_in:11,treads:true},
 update_porch_stair:{op:'update_porch_stair',building:'a',porch:'porch',stair:'pstair:porch:0',at:[4,-5]},
 delete_porch_stair:{op:'delete_porch_stair',building:'a',porch:'porch',stair:'pstair:porch:0'},
 add_porch_post:{op:'add_porch_post',building:'a',porch:'porch',at:[6,-4],size:.5},
 delete_porch_post:{op:'delete_porch_post',building:'a',porch:'porch',post:'post:porch:0'},
 add_porch_post_screened:{op:'add_porch_post',building:'a',porch:'porch',at:[6,-5],size:.5},
 delete_porch_post_screened:{op:'delete_porch_post',building:'a',porch:'porch',post:'post:porch:0'},
 update_porch_post_screened:{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-5],size:.75},
 move_hosted_opening:{op:'move_hosted',building:'a',id:'door',at:5},
 move_hosted_item:{op:'move_hosted',building:'a',id:'item',host:{wall:'w2',at:6,height:4}},
 move_hosted_anchor:{op:'move_hosted',building:'a',id:'anchor',host:{wall:'w3',at:7,height:2}},
 move_hosted_roof:{op:'move_hosted',building:'a',id:'roof-item',host:{roof:'roof',edge:0,at:7,z:1}},
 move_joint_shared:{op:'move_joint',building:'a',joint:'j5',to:[7,12]},
 move_wall_shared:{op:'move_wall',building:'a',wall:'shared',by:-1},
 move_room_vaulted:{op:'move_room',building:'a',room:'room',by:[1,0]},
 move_joint:{op:'move_joint',building:'a',joint:'j2',to:[13,13]},
 move_joints:{op:'move_joints',building:'a',joints:[{joint:'j2',to:[13,12]}]},
 move_room:{op:'move_room',building:'a',room:'room',by:[1,0]},
 move_wall:{op:'move_wall',building:'a',wall:'w1',by:-1},
 resize_opening:{op:'resize_opening',building:'a',id:'door',width:4},
 set_object:{op:'set_object',building:'a',id:'item',properties:{scale:1.2}},
 set_object_site:{op:'set_object',list:'furniture',id:'chair',properties:{rotation:45}},
 set_object_rotate:{op:'set_object',building:'a',id:'item',properties:{rotation:45}},
 set_room_kind:{op:'set_room_kind',building:'a',room:'room',kind:'porch'},
 set_yard_look:{op:'set_yard_look',part:'lawn',values:{tint:'#335533'}},
 split_wall:{op:'split_wall',building:'a',wall:'w2',at:6},
 split_wall_porch_room:{op:'split_wall',building:'a',wall:'porch-edge0',at:6,to:[6,-8]},
 update_effect_fixture:{op:'update_effect_fixture',id:'effect',change:{at:[26,25,0]}},
 update_light_fixture:{op:'update_light_fixture',entity_id:'light.test',id:'lamp',change:{at:[7,6,0]}},
 update_pad:{op:'update_pad',id:'pad',height:1},
 add_grade_mark:{op:'add_grade_mark',id:'hill',kind:'point',points:[[40,45]],heights:[2.5],blends:[8]},
 update_grade_mark:{op:'update_grade_mark',id:'berm',points:[[40,36],[50,37]],heights:[1.5,3],blends:[5,7]},
 delete_grade_mark:{op:'delete_grade_mark',id:'berm'},
 update_pad_blend:{op:'update_pad',id:'pad',blend:3},
 update_pad_blend_explicit:{op:'update_pad',id:'pad',blend:3,blends:[1,2,3,4]},
 update_pad_zero_rise:{op:'update_pad',id:'pad',rise_ft:[0,0,0,0]},
 update_pad_corner_height:{op:'update_pad',id:'pad',rise_ft:[0,1,3,1]},
 update_pad_corner_blend:{op:'update_pad',id:'pad',blends:[2,9,6,8]},
 update_pad_wall_top_stepped:{op:'update_pad',id:'pad',edges:[{edge:'sharp',wall:{material:'block',thickness_in:8,above_in:0,top:'stepped'}},{edge:'slope'},{edge:'slope'},{edge:'slope'}]},
 update_pad_wall_top_follow:{op:'update_pad',id:'pad',edges:[{edge:'sharp',wall:{material:'block',thickness_in:8,above_in:0}},{edge:'slope'},{edge:'slope'},{edge:'slope'}]},
 update_pool_feature:{op:'update_pool_feature',id:'ledge',depth_in:20},
 update_porch_post:{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4],size:.75},
 update_site_shape:{op:'update_site_shape',list:'hardscape',id:'path',points:[[16,0],[18,15]]},
 update_site_shape_bed:{op:'update_site_shape',list:'beds',id:'bed',polygon:square(30,30,4)},
 set_bed_plants:{op:'set_bed_plants',list:'beds',id:'bed',plants:{seed:3,holes:[[36,36,1]]}},
 shuffle_bed_plants:{op:'shuffle_bed_plants',list:'beds',id:'bed',seed:9},
 make_bed_plants_editable:{op:'make_bed_plants_editable',list:'beds',id:'bed',entries:[{id:'p-conv-all',asset:'Bush 1',at:[39,39],height:2,seed:1000}]},
 make_bed_plant_editable:{op:'make_bed_plant_editable',list:'beds',id:'bed',entry:{id:'p-conv-one',asset:'Bush 1',at:[39,39],height:2,seed:1000},pin_index:0},
 add_yard_fireplace:{op:'add_site_shape',list:'fireplaces',at:[25,-12],band_in:4,mantel:{style:'full'},hearth:{}},
 move_yard_fireplace:{op:'move_site_item',list:'fireplaces',id:'yard_fire:0',by:[2,3]},
 update_yard_fireplace:{op:'update_site_shape',list:'fireplaces',id:'yard_fire:0',height_ft:9},
 delete_yard_fireplace:{op:'delete_site_item',list:'fireplaces',id:'yard_fire:0'},
 move_site_item:{op:'move_site_item',list:'furniture',id:'chair',by:[1,0]},
 batch:{op:'batch',ops:[{op:'move_hosted',building:'a',id:'door',at:5},{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4]}]},
};
const handled=[...readFileSync(input.root+'/static/twin/editor/local_ops.js','utf8').matchAll(/operation\.op === '([^']+)'/g)].map(m=>m[1]);
if(!['add_bath_floor','rotate_bath_floor','add_bath_preset','add_bath_wet_preset','update_bath_glass_side','add_bath_lights','delete_bath_lights','update_bath_element','add_table','update_table','table_to_island','table_to_default_island','island_to_table','add_built_in_preset','add_laundry_single','add_island','add_island_back_ends','update_island_back_even','update_island_back_ends','update_island_room','add_kitchen_extension','add_stacked_tower','add_stacked_glass','add_stacked_tower_double','add_stacked_tower_micro','add_stacked_tower_wine','add_stacked_glass_solid','add_kitchen_details','update_sink_style','update_upper_microwave','add_rangetop','update_forward','update_panels'].includes(input.case))for(const op of [...handled,'batch'])assert.ok(Object.values(cases).some(c=>c.op===op),'missing corpus op '+op);
// Explicit observations: changes here require reviewing the printed cold/live diffs.
const expected={
  "move_room_fireplace":true,"delete_room_fireplace":true,"delete_room_fireplace_generic":true,"rehost_room_fireplace_item":true,"rehost_room_fireplace_item_kept":true,
  "mount_room_fireplace_item":true,"mount_room_fireplace_item_kept":true,"spin_room_fireplace_item":true,"spin_room_fireplace_item_kept":true,
  "add_yard_fireplace":true,"move_yard_fireplace":true,"update_yard_fireplace":true,"delete_yard_fireplace":true,
  "add_bath_floor":true,
  "rotate_bath_floor":true,
  "add_bath_preset":true,
  "add_bath_wet_preset":true,
  "update_bath_glass_side":true,
  "add_bath_lights":true,
  "delete_bath_lights":true,
  "update_bath_element":true,
  "update_sink_style":true,
  "update_upper_microwave":true,
  "add_rangetop":true,
  "update_forward":true,
  "update_panels":true,
  "add_built_in_preset":true,
  "add_laundry_single":true,
  "add_table":true,
  "update_table":true,
  "table_to_island":true,
  "table_to_default_island":true,
  "island_to_table":true,
  "add_island":true,
  "add_island_back_ends":true,
  "update_island_back_even":true,
  "update_island_back_ends":true,
  "update_island_room":true,
  "add_kitchen_extension":true,
  "add_stacked_tower":true,
  "add_stacked_glass":true,
  "add_stacked_tower_double":true,
  "add_stacked_tower_micro":true,
  "add_stacked_tower_wine":true,
  "add_stacked_glass_solid":true,

  "add_kitchen_details":true,
  "update_chimney":true,
  "add_porch_fireplace":true,"update_porch_fireplace_width":true,"update_porch_fireplace_placement":true,"update_porch_fireplace_fire":true,"update_porch_fireplace_model_none":true,"delete_porch_fireplace":true,
  "update_porch_fireplace_width_kept":true,"update_porch_fireplace_placement_kept":true,"update_porch_fireplace_fire_kept":true,"update_porch_fireplace_model_none_kept":true,

  "update_porch_door_width_kept":true, "update_porch_door_hinge_kept":true, "update_porch_door_model_none_kept":true,
  "add_porch_door":true, "update_porch_door_width":true, "update_porch_door_hinge":true, "update_porch_door_model_none":true, "delete_porch_door":true,
  "update_porch_sides_screened": true,
  "update_porch_sides_railing": true,
  "update_porch_sides_railing_legacy": true,
  "update_porch_sides_railing_knee": true,
  "update_porch_sides_skip": true,
  "update_porch_sides_skip_duplicate": true,
  "update_porch_sides_open": true,
  "batch_structure_site": true,
  "move_wall_stairwell": true,
  "move_wall_stairwell_kept": true,
  "move_room_stairwell": true,
  "move_room_stairwell_kept": true,
  "move_joint_stairwell": true,
  "move_joint_stairwell_kept": true,
  "set_roof_plate_stairwell": true,
  "set_roof_plate_stairwell_kept": true,
  "set_object_site_planting": true,
  "set_object_site_planting_kept": true,
  "update_pad_under_building": true,
  "move_joint_porch_clipped": true,
  "move_joint_porch_clipped_kept": true,
  "split_wall_porch_room": true,
  "set_porch_beam": true,
  "set_porch_beam_edge_band": true,
  "set_porch_beam_room": true,
  "set_gable_ends": true,
  "set_gable_ends_edge_band": true,
  "set_closed_end_wall": true,
  "set_roof_plate": true,
  "set_roof_plate_kept": true,
  "set_roof_pitch_chimney": true,
  "set_roof_pitch_chimney_kept": true,
  "set_roof_pitch": true,
  "set_roof_pitch_kept": true,
  "set_roof_overhang": true,
  "set_roof_overhang_kept": true,
  "set_roof_kind": true,
  "set_roof_kind_kept": true,
  "set_roof_ridge_gable_window": true,
  "set_roof_ridge_gable_window_kept": true,
  "set_roof_pitch_join": true,
  "set_roof_pitch_join_kept": true,
  "set_roof_plate_lower_roof": true,
  "set_roof_plate_lower_roof_kept": true,
  "set_roof_pitch_dormer": true,
  "set_roof_pitch_dormer_kept": true,
  "move_wall_porch_room": true,
  "move_wall_porch_room_kept": true,
  "move_joint_porch_room": true,
  "move_joint_porch_room_kept": true,
  "move_room_porch_room": true,
  "move_room_porch_room_kept": true,
  "move_wall_porch_room_screened": true,
  "move_wall_porch_room_screened_kept": true,
  "move_wall_roof_gable": true,
  "move_wall_roof_gable_kept": true,
  "move_wall_roof_hip": true,
  "move_wall_roof_hip_kept": true,
  "move_joint_roof_join": true,
  "move_joint_roof_join_kept": true,
  "move_wall_roof_awning": true,
  "move_wall_roof_awning_kept": true,
  "move_room_roof_room": true,
  "move_room_roof_room_kept": true,
  "resize_opening_gable": true,
  "resize_opening_gable_kept": true,
  "move_hosted_gable": true,
  "move_hosted_gable_kept": true,
  "move_wall_lower_roof": true,
  "move_wall_lower_roof_kept": true,
  "resize_opening_lower_roof": true,
  "resize_opening_lower_roof_kept": true,
  "update_porch_post_cancelled": true,
  "update_porch_post_cancelled_kept": true,
  "move_joint_auto_terrace": true,
  "move_joint_auto_terrace_kept": true,
  "move_joint_shared": true,
  "move_joint_shared_kept": true,
  "move_wall_shared": true,
  "move_wall_shared_kept": true,
  "move_room_vaulted": true,
  "move_room_vaulted_kept": true,
  "add_porch_stair": true,
  "update_porch_stair": true,
  "update_porch_stair_kept": true,
  "delete_porch_stair": true,
  "add_porch_post": true,
  "delete_porch_post": true,
  "add_porch_post_screened": true,
  "delete_porch_post_screened": true,
  "update_porch_post_screened": true,
  "update_porch_post_screened_kept": true,
  "move_hosted_opening": true,
  "move_hosted_opening_kept": true,
  "move_hosted_item": true,
  "move_hosted_item_kept": true,
  "move_hosted_anchor": true,
  "move_hosted_anchor_kept": true,
  "move_joint": true,
  "move_joint_kept": true,
  "move_joints": true,
  "move_room": true,
  "move_room_kept": true,
  "move_wall": true,
  "move_wall_kept": true,
  "resize_opening": true,
  "resize_opening_kept": true,
  "set_object": true,
  "set_object_kept": true,
  "set_object_rotate": true,
  "set_object_rotate_kept": true,
  "set_object_site": true,
  "set_object_site_kept": true,
  "move_hosted_roof": true,
  "move_hosted_roof_kept": true,
  "update_site_shape_bed": true,
  "set_room_kind": true,
  "set_bath_ceiling": true,
  "set_bath_wall_thickness": true,
  "set_yard_look": true,
  "split_wall": true,
  "update_effect_fixture": true,
  "update_light_fixture": true,
  "update_pad": true,
  "update_pad_blend": true,
  "update_pad_blend_explicit": true,
  "update_pad_zero_rise": true,
  "update_pad_corner_height": true,
  "update_pad_corner_blend": true,
  "update_pad_wall_top_stepped": true,
  "update_pad_wall_top_follow": true,
  "update_pool_feature": true,
  "update_porch_post": true,
  "update_porch_post_kept": true,
  "update_site_shape": true,
  "move_site_item": true,
  "batch": true
};
const keptOps=new Set(['move_wall','move_joint','move_room','move_hosted','resize_opening','update_porch_post','update_porch_stair','update_porch_door','update_porch_fireplace','set_object']);
for(const name of structureCases){expected[name]=true;expected[name+'_kept']=true;}
// These kept previews install only one level and leave other scene domains
// stale. The editor must keep its full refresh for their operation keys.
for(const name of ['move_building','rotate_building','move_roof','move_roof_with_dormer','update_stair','set_building_base','set_foundation'])expected[name+'_kept']=false;
Object.assign(expected,{set_porch_wrap_pitch:true,set_porch_wrap:true,set_porch_wrap_overhang_zero:true,move_joint_porch_wrap:true,move_joint_porch_wrap_kept:true});
Object.assign(expected,{add_grade_mark:true,update_grade_mark:true,delete_grade_mark:true});
Object.assign(expected,{set_bed_plants:true,shuffle_bed_plants:true,make_bed_plants_editable:true,make_bed_plant_editable:true});
Object.assign(expected,{move_wall_roof_extension:true,move_wall_roof_extension_kept:true,move_wall_roof_dormer:true,move_wall_roof_dormer_kept:true});
for(const kind of ['extension','dormer'])for(const kept of [false,true])expected[`move_wall_roof_${kind}_no_roof_item${kept?'_kept':''}`]=true;
const variants=Object.entries(cases).flatMap(([name,operation])=>(structureCases.has(name)||keptOps.has(operation.op)||name.startsWith('set_roof_')?[false,true]:[false]).map(kept=>({id:name+(kept?'_kept':''),operation,kept})));
assert.deepEqual(variants.map(v=>v.id).sort(),Object.keys(expected).sort(),'explicit table covers every variant exactly');
if(input.list){console.log('CASES '+JSON.stringify(variants.map(v=>v.id)));process.exit(0);}
if(input.prepare){console.log('PREPARE '+JSON.stringify({plan:corpusFixture(),operation:cases[input.case.replace(/_kept$/,'')]}));process.exit(0);}
const rows=[];
const yardIdle=async v=>{while(v.yardSettling)await new Promise(r=>setTimeout(r,5));if(v.yardError)throw v.yardError;};
function assertScreenedCoverage(scene){
 const pieces=new Map(),before=fingerprintScene(scene);
 scene.traverseVisible(o=>{
  if(!o.isMesh || o.layers.isEnabled(31))return;
  const g=o.geometry,p=g.attributes.position;
  for(const r of o.userData.snapRanges || [{...o.userData,start:0,count:g.index?.count ?? p.count}]){
   let label=(r.part==='screen'||r.part==='porch_sides')?'screen':r.bakePart==='porch-beam'?'beam':r.kind==='porch_post'?'post':null;
   // The untagged gable beam is the wide box between plate-.65 and plate.
   if(r.pieceId==='porch-roof' && o.material.name==='trim'){
    const vertices=Array.from({length:r.count},(_,i)=>g.index?g.index.getX(r.start+i):r.start+i);
    const xs=vertices.map(i=>p.getX(i)),ys=vertices.map(i=>p.getY(i));
    if(Math.max(...xs)-Math.min(...xs)>12 && Math.abs(Math.min(...ys)-7.35)<1e-4 && Math.abs(Math.max(...ys)-8)<1e-4)label='beam';
   }
   if(label && !pieces.has(label))pieces.set(label,{g,index:g.index?g.index.getX(r.start):r.start});
  }
 });
 for(const label of ['screen','beam','post']){
  assert.ok(pieces.has(label),'screened fixture draws '+label);
  const {g,index}=pieces.get(label);
  for(const name of ['position','weatherOpen']){
   const attr=g.attributes[name];assert.ok(attr,label+' has '+name);
   const value=attr.getX(index);attr.setX(index,value+.25);
   try{assert.notDeepEqual(fingerprintScene(scene),before,label+' '+name+' reaches fingerprint');}
   finally{attr.setX(index,value);}
  }
 }
 assert.deepEqual(fingerprintScene(scene),before,'coverage probes restore geometry and weather');
}
for(const {id,operation,kept} of variants.filter(v=>v.id===input.case)){
 const start=performance.now();let v;
 console.log('CASE '+id);
 try{
  location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);
  let plan=corpusFixture();v=await mountTwin(host,{plan,kit,tier:'low',bake:false});await v.setEditableLevel('a:L1');
  assert.equal((await v.verifyParity()).ok,true,'fixture cold parity');
  if(id.startsWith('move_joint_porch_wrap')){
   const edited=structuredClone(plan),b=edited.buildings[0];
   b.roofs.find(r=>r.id==='wrap-side').overhang=.5;
   b.roof.sections.find(s=>s.id==='wrap-side').overhang=.5;
   await v.settle(edited,{op:'set',buildingId:'a',levelId:'L1',touched:{}});await yardIdle(v);
   assert.equal((await v.verifyParity()).ok,true,'leg roof edit before host joint move');
   plan=edited;
  }
  for(const owner of ['a:item','a:roof-item']) {
   assert.equal([...fingerprintScene(v.scene).values()].some(r=>r.owner===owner),
    owner!=='a:roof-item'||!id.includes('_no_roof_item'),'fixture owner coverage '+owner);
  }
  if(id.includes('_porch_stair'))assert.ok([...fingerprintScene(v.scene).values()].some(r=>r.owner==='a:pstair:porch:0'),'fixture draws stairs');
  if(id.includes('_porch_post_screened'))assertScreenedCoverage(v.scene);
  if(id.includes('_lower_roof')){
   const points=[];
   v.scene.traverse(o=>{
    if(!o.isMesh || o.layers.isEnabled(31))return;
    const g=o.geometry,p=g.attributes.position;
    for(const r of o.userData.snapRanges || [])if(r.buildingId==='a' && r.pieceId==='upper-w1')
     for(let i=r.start;i<r.start+r.count;i++){
      const index=g.index?g.index.getX(i):i;points.push([p.getX(index),p.getY(index)]);
     }
   });
   assert.ok(points.length,'lower roof fixture draws its capped wall');
   const inside=Math.min(...points.map(p=>p[0]));
   const top=Math.max(...points.filter(p=>Math.abs(p[0]-inside)<1e-4).map(p=>p[1]));
   assert.ok(Math.abs(top-13.92)<.02,'inside wall face stops near 13.92 ft, below the upper gable: '+top);
  }
  if(id.includes('_cancelled')){
   const drag=applyLocal(plan,{op:'move_wall',building:'a',wall:'w1',by:-1});
   v.rebuildLevel('a','L1',drag.plan,drag.touched,{keep:true});
   v.rebuildLevel('a','L1',plan,drag.touched,{keep:true});
  }
  // These field edits arrive as saved server plans; they have no gesture or
  // applyLocal path. Exercise the same mounted settle/cold comparison.
  let local;
  if(operation.op==='set' && !id.startsWith('set_bath_') && !structureCase && !id.startsWith('set_roof_') && !id.startsWith('set_porch_wrap')){
   const next=structuredClone(plan),b=next.buildings.find(b=>b.id===operation.building);
   const lists=id.includes('_porch_beam_room')?['rooms']:['porches','walls','roofs'];
   for(const list of lists)for(const p of b[list]||[])if(p.id===operation.id)p[operation.field]=operation.value;
   for(const s of b.roof.sections)if(s.id===operation.id)s[operation.field]=operation.value;
   local={plan:next,building:b.id,level:'L1',touched:{}};
  }else local=applyLocal(plan,operation);
  if(id.startsWith('set_bath_')){
   assert.ok(local,'bath dependency edit previews locally');
   assert.ok(input.answer,'bath dependency edit has server answer');
   const round=v=>JSON.parse(JSON.stringify(v,(k,n)=>typeof n==='number'?Math.round(n*1e8)/1e8:n));
   assert.deepEqual(round(local.plan.light_fixtures),round(input.answer.light_fixtures));
   assert.notDeepEqual(round(local.plan.light_fixtures),round(plan.light_fixtures),'dependency edit re-places owned fixtures');
   // Settle the normalized server answer too, including connected-wall
   // footprints that the local field preview does not regenerate.
   local={...local,plan:input.answer};
  }
  if(['add_bath_lights','delete_bath_lights'].includes(id)){
   assert.ok(input.answer,'mirror lights batch has an authoritative server answer');
   assert.equal(local,null,'fixture batches use the existing server save path');
   local={plan:input.answer,building:'a',level:'L1',touched:null};
   const count=Object.values(local.plan.light_fixtures||{}).flat().length;
   assert.equal(count,id==='add_bath_lights'?1:0,'fixture count after batch');
  }
  if(['add_bath_preset','add_bath_wet_preset','update_bath_glass_side','update_bath_element'].includes(id)){
   assert.ok(input.answer,'bath edit has an authoritative server answer');
   assert.deepEqual(local.plan.buildings[0].runs,input.answer.buildings[0].runs);
   assert.equal(local.plan.buildings[0].runs[0].kind,'bath');
  }
  if(id==='add_built_in_preset'||id==='add_laundry_single'){
   assert.ok(input.answer,'built-in preset corpus has an authoritative server answer');
   assert.deepEqual(local.plan.buildings[0].runs,input.answer.buildings[0].runs,'local built-in preset matches server');
   assert.equal(local.plan.buildings[0].runs[0].kind,'built_in');
  }
  if(['add_table','update_table','table_to_island','table_to_default_island','island_to_table'].includes(id)||id==='update_island_back_ends'||id==='update_island_back_even'||id==='add_island_back_ends'||id==='add_island'||id==='update_island_room'){
   assert.ok(input.answer,'island corpus has an authoritative server answer');
   assert.deepEqual(local.plan.buildings[0].runs,input.answer.buildings[0].runs,'local island matches server');
   assert.equal(local.plan.buildings[0].runs[0].kind,'island');
   if(id==='update_island_room'){
    assert.equal(plan.buildings[0].runs[0].host.floor,'upper');
    assert.deepEqual(local.plan.buildings[0].runs[0].host,{floor:'room'});
    assert.deepEqual(local.plan.buildings[0].runs[0].at,[6,6]);
   }
  }
  if(id==='add_rangetop'||id==='update_panels'||id==='update_forward'||id==='update_sink_style'||id==='update_upper_microwave'){
   assert.ok(input.answer,'fixture edit has server answer');
   assert.deepEqual(local.plan.buildings[0].runs,input.answer.buildings[0].runs);
  }
  if(['add_stacked_tower','add_stacked_glass','add_stacked_tower_double','add_stacked_tower_micro','add_stacked_tower_wine','add_stacked_glass_solid','add_kitchen_details'].includes(id)){
   assert.ok(input.answer,'kitchen details corpus has server answer');
   assert.deepEqual(local.plan.buildings[0].runs,input.answer.buildings[0].runs);
   if(id==='add_kitchen_details')assert.equal(local.plan.buildings[0].runs[0].backsplash,'full');
  }
  if(id==='add_kitchen_extension'){
   assert.ok(input.answer,'kitchen extension corpus has an authoritative server answer');
   assert.deepEqual(local.plan.buildings[0].runs,input.answer.buildings[0].runs,'local kitchen extension matches server');
   assert.deepEqual(local.plan.buildings[0].runs[0].extension,{end:'end',length_in:48});
  }
  if(operation.op==='update_chimney'){
   assert.ok(input.answer,'chimney corpus has an authoritative answer');
   assert.deepEqual(local.plan.buildings[0].chimneys,input.answer.buildings[0].chimneys,'local chimneys match server');
  }
  if(operation.op==='update_porch_sides'){
   assert.ok(local,'porch sides operation previews locally');
   assert.ok(input.answer,'porch sides corpus has an authoritative server answer');
   const porch=p=>p.buildings.find(b=>b.id===operation.building).porches.find(p=>p.id===operation.porch);
   assert.deepEqual(porch(local.plan).sides,porch(input.answer).sides,'local sides match the canonical server record');
   assert.equal(porch(local.plan).screened,undefined,'local write drops legacy screened');
   if(id.includes('_railing_legacy')||id.includes('_railing_knee'))assert.deepEqual(porch(local.plan).sides,{type:'railing'});
   if(id.includes('_skip_duplicate'))assert.deepEqual(porch(local.plan).sides.skip,[[6,-5]]);
  }
  if(operation.op.includes('grade_mark')){
   assert.ok(input.answer,'grade mark corpus has an authoritative server answer');
   assert.deepEqual(local.plan.site.grade_marks,input.answer.site.grade_marks,'local grade marks match server');
  }
  if(structureCase){
   assert.ok(input.answer,'structure corpus has an authoritative server answer');
   assert.ok(local,'structure operation previews locally');
   const differences=renderDifferences(local.plan,input.answer);
   assert.ok(!differences.length,id+' local plan matches server render key: '+JSON.stringify(differences.slice(0,12)));
  }
  if(id.startsWith('update_pad_blend')||id==='update_pad_zero_rise'||id.startsWith('update_pad_corner')||id.startsWith('update_pad_wall_top')){
   assert.ok(input.answer,'pad array corpus has an authoritative server answer');
   const pad=p=>p.site.terraces.find(p=>p.id==='pad');
   for(const key of ['polygon','height','blend','rise_ft','blends','edges'])
    assert.deepEqual(pad(local.plan)[key],pad(input.answer)[key],'local pad '+key+' matches server');
   if(id==='update_pad_blend')assert.ok(!('blends' in pad(local.plan)),'scalar blend clears corner blends');
   if(id==='update_pad_zero_rise')assert.ok(!('rise_ft' in pad(local.plan)),'zero rises normalize away');
  }
  const localPreview=!!local;
  const serverRoofGable=id.startsWith('set_roof_ridge_gable_window');
  const serverPorchWrap=id==='set_porch_wrap'||id==='set_porch_wrap_overhang_zero';
  const answerCase=id.includes('_roof_extension')||id.includes('_roof_dormer')||serverRoofGable||serverPorchWrap;
  let sitePreview=null;
  if(id.includes('_site_planting')){
   sitePreview=local.plan;
   assert.ok(input.answer,'composed planting uses a real server answer');
   local={...local,plan:input.answer};
  }
  if(serverRoofGable){
   assert.ok(input.answer,'real model answer supplied');
   assert.equal(local,null,id+' returns null from applyLocal and stays on the server path');
   assert.equal(input.answer.buildings[0].openings.find(o=>o.id==='gable-window')?.state,'ghost',
    id+' server answer ghosts the displaced gable window');
   local={plan:input.answer,building:'a',level:'L2',touched:null};
  }else if(serverPorchWrap){
   assert.equal(local,null,id+' returns null from applyLocal and stays on the server path');
   const next=structuredClone(plan),b=next.buildings.find(b=>b.id===operation.building);
   const saved=input.serverWrap.answers[id==='set_porch_wrap_overhang_zero'?'overhang_zero':operation.field];
   b.roof.sections=b.roof.sections.filter(s=>!s.roof_group||s.roof_group!=='porch').concat(structuredClone(saved.sections));
   b.roofs=b.roofs.filter(r=>!r.roof_group||r.roof_group!=='porch').concat(structuredClone(saved.records));
   local={plan:next,building:b.id,level:'L1',touched:null};
  }else if(id==='set_porch_wrap_pitch'){
   assert.ok(local,id+' stays local through applyLocal');
   const saved=input.serverWrap.answers.pitch,b=local.plan.buildings.find(b=>b.id===operation.building);
   assert.equal(planRenderKey(b.roof.sections.filter(s=>s.roof_group==='porch')),planRenderKey(saved.sections),id+' local sections match server');
   assert.equal(planRenderKey(b.roofs.filter(r=>r.roof_group==='porch')),planRenderKey(saved.records),id+' local roof records match server');
  }else if(answerCase){
   assert.ok(input.answer,'real model answer supplied');
   assert.equal(localPreview,id.includes('_no_roof_item'),id+' explicitly pins the local preview contract');
   if(localPreview){
    assert.notEqual(planRenderKey(local.plan),planRenderKey(input.answer),'server corrects the dependent roof preview');
    if(kept){
     v.rebuildLevel(local.building,local.level||'L2',local.plan,local.touched,{keep:true});
     assert.equal(v.plan,local.plan,'real local preview installed before the answer');
    }else assert.equal(v.plan,plan,'plain answer has no kept preview');
   }
   // These dependent roof records are authoritative-answer work. Measure both
   // the plain answer and the retained wall preview before that correction.
   if(kept && !localPreview){
    const preview=structuredClone(plan),b=preview.buildings[0],wall=b.walls.find(w=>w.id===operation.wall);
    const by=[operation.by,0];for(const name of ['from','to'])wall[name]=wall[name].map((x,i)=>x+by[i]);
    v.rebuildLevel('a','L2',preview,{walls:[wall.id]},{keep:true});
   }
   local={plan:input.answer,building:'a',level:'L2',touched:null};
   assert.notDeepEqual(plan.buildings[0].roof,input.answer.buildings[0].roof,'answer follows dependent roof geometry');
   if(id.includes('_roof_extension')){
    // The bridge migrates legacy continuations into ordinary shed roofs.
    const shed=plan.buildings[0].roof.sections.find(s=>s.kind==='shed');assert.ok(shed,'fixture retains the migrated shed extension');
    const followed=input.answer.buildings[0].roof.sections.find(s=>s.id===shed.id);assert.ok(followed);
    assert.notDeepEqual(shed.rect,followed.rect,'shed extension follows the moved wall');
   }
   if(id.includes('_roof_dormer'))assert.notDeepEqual(plan.buildings[0].roof.sections.find(s=>s.id==='dormer').dormer_of,input.answer.buildings[0].roof.sections.find(s=>s.id==='dormer').dormer_of,'dormer follows its changed parent');
  }
  assert.ok(local,'local case '+id);assert.notDeepEqual(local.plan,plan,'case must edit '+id);
  if(id.includes('_porch_beam_room')){
   const b=local.plan.buildings[0];assert.equal(b.rooms.find(r=>r.id==='porch').porch_beam,false);
   assert.equal(b.porches[0].porch_beam,undefined,'only room owns the saved value');
   let beams=0;v.scene.traverse(o=>{beams+=(o.userData.snapRanges||[]).filter(r=>r.buildingId==='a'&&r.pieceId==='porch'&&(r.part||r.bakePart)==='porch-beam').length;});
   assert.ok(beams>0,'fixture draws beams before the room edit');
  }
  const previewStart=performance.now();
   if(id==='set_porch_beam_edge_band'){
    let aprons=0;v.scene.traverse(o=>{aprons+=(o.userData.snapRanges||[]).filter(r=>r.buildingId==='a'&&(r.part||r.bakePart)==='porch-fascia-extension').length;});
    assert.ok(aprons>0,'edge-band fixture draws an apron that must be removed');
   }
  const retainedLevel=v.groups.levels['a:L1'],retainedBuilding=v.groups.levels['b:L1'],retainedUpper=v.groups.levels['a:L2'];
  const yardBefore=v.scene.getObjectByName('yard');
  let largest_step_ms=0,lastStep=performance.now();
  const stepTimer=setInterval(()=>{const now=performance.now();largest_step_ms=Math.max(largest_step_ms,now-lastStep);lastStep=now;},0);
  const pieceYRange=pieceId=>{
   let min=Infinity,max=-Infinity;
   v.scene.traverse(o=>{
    if(!o.isMesh||o.layers.isEnabled(31))return;
    const p=o.geometry?.attributes?.position;if(!p)return;
    for(const r of o.userData.snapRanges||[])if(r.buildingId==='a'&&r.pieceId===pieceId)
     for(let i=r.start;i<r.start+r.count;i++){const y=p.getY(i);if(y<min)min=y;if(y>max)max=y;}
   });
   return [min,max];
  };
  const gableBefore=id==='move_hosted_gable_kept'?pieceYRange('upwin'):null;
  if(kept && sitePreview){
   await v.settle(sitePreview,{op:operation.op});await yardIdle(v);
   // A cancelled house gesture can still owe exact generation when the yard
   // object's answer arrives. Site metadata must not promote that debt into
   // a whole-building rebuild.
   const drag=applyLocal(sitePreview,{op:'move_wall',building:'a',wall:'w1',by:-1});
   v.rebuildLevel('a','L1',drag.plan,drag.touched,{keep:true});
   v.rebuildLevel('a','L1',sitePreview,drag.touched,{keep:true});
   assert.equal(v.hasPendingPreview(),true,'cancelled preview debt accompanies the site answer');
  }
  let previewFailure=null;
  if(kept && local.building && !answerCase){
   try{v.rebuildLevel(local.building,local.level||'L1',local.plan,
     operation.op==='update_porch_post'?{columns:[operation.post]}:
      operation.op==='update_porch_stair'?{porch_stairs:[operation.stair]}:local.touched,
     operation.op==='update_porch_post'?{postPreview:true}:{keep:id.startsWith('resize_opening_gable')||id.startsWith('move_hosted_gable')});
   }catch(error){
    // Moving a gable roof currently trips registerRecords' missing cached
    // roof layers. Pin that observation and keep move_roof unproven.
    if(!structureCase||operation.op!=='move_roof'||!(error instanceof TypeError)
      ||error.message!=="Cannot read properties of undefined (reading 'length')"||!error.stack.includes('registerRecords'))throw error;
    previewFailure=error.message;
   }
  }
  if(id==='move_hosted_gable_kept'){
   // Mid-drag preview must already show the gable window at the new sill/head,
   // not wait for release.
   const afterY=pieceYRange('upwin');
   assert.ok(Number.isFinite(afterY[0])&&afterY[0]-gableBefore[0]>0.9&&afterY[1]-gableBefore[1]>0.9,
    'gable preview tracks live mid-drag: '+JSON.stringify({before:gableBefore,after:afterY}));
  }
  const preview_ms=performance.now()-previewStart,releaseStart=performance.now();
  if(kept && ['move_wall','move_joint','move_room'].includes(operation.op))assert.equal(v.hasPendingPreview(),true,'structural preview owes exact generation');
  // Mirror the editor: post previews install the plan but leave screens and
  // rain cover pending, so release settles while the view reports that.
  const settled=planContentKey(v.plan)===planContentKey(local.plan) && !v.hasPendingPreview()?{path:'installed'}:
   await v.settle(local.plan,{op:operation.op,buildingId:local.building,levelId:local.level,touched:local.touched});
  const settle_ms=performance.now()-releaseStart;
  if(id==='split_wall_porch_room')assert.equal(settled.path,'patch','pulled porch corner retains the patch path');
  if(operation.op==='set' && !id.startsWith('set_bath_') && !structureCase)assert.equal(settled.path,serverRoofGable?'rebuild':'patch',
   serverRoofGable?'displaced gable window takes the server rebuild path':'porch beam, gable ends and supplying wall patch');
  await yardIdle(v);const release_ms=performance.now()-releaseStart;
  largest_step_ms=Math.max(largest_step_ms,performance.now()-lastStep);clearInterval(stepTimer);
  if(id.includes('_stairwell')){
   const {structurePatch}=await import(file('static/twin/structure_patch.js'));
   const scope=structurePatch(plan.buildings[0],local.plan.buildings[0]);
   assert.equal(scope.fallback,null);assert.ok(scope.owners.has('stairs'),'stair body, finish and rail owner');
   for(const owner of ['floor:L1','floor:L2','room','upper'])assert.ok(scope.owners.has(owner),'stairwell scopes '+owner);
   assert.equal(settled.path,'patch');assert.ok(v.groups.levels['a:L2']===retainedUpper,'stairwell retains edited upper level');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding);assert.equal(v.hasPendingPreview(),false);
  }
  if(!local.building){
   assert.ok(v.groups.levels['a:L1']===retainedLevel,'site edit retains a');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding,'site edit retains b, including a rigid re-base');
   const yard=v.scene.getObjectByName('yard');
   const beforeKeys=yardBefore.userData.yardPartKeys,afterKeys=yard.userData.yardPartKeys;
   const dirty=Object.keys(afterKeys).filter(k=>beforeKeys[k]!==afterKeys[k]).sort();
   assert.deepEqual(yard===yardBefore?[]:[...yard.userData.yardRebuiltParts].sort(),dirty,'yard rebuilds exactly changed part keys');
   const siteParts={add_yard_fireplace:['fireplaces'],move_yard_fireplace:['fireplaces'],update_yard_fireplace:['fireplaces'],delete_yard_fireplace:['fireplaces'],update_pad:['terrain','plants','fences','hardscape','pool','fire_pits','retaining_walls','furniture'],
    update_pad_under_building:['terrain','plants','fences','hardscape','pool','fire_pits','retaining_walls','furniture'],
    update_site_shape:['hardscape'],update_site_shape_bed:['hardscape'],move_site_item:['furniture'],set_object_site:['furniture'],
    set_bed_plants:['plants','furniture'],shuffle_bed_plants:['plants','furniture'],
    make_bed_plants_editable:['plants','furniture'],make_bed_plant_editable:['plants','furniture'],
    update_pool_feature:['pool'],set_object_site_planting:['plants']};
   const expectedParts=siteParts[id.replace(/_kept$/,'')];
   if(expectedParts)assert.deepEqual(dirty,[...expectedParts].sort(),'site edit rebuilds only its named yard readers');
   if(id.includes('_site_planting')){assert.deepEqual(dirty,['plants']);assert.ok(['patch','installed'].includes(settled.path));assert.equal(v.hasPendingPreview(),false);}
   if(id.includes('_under_building')){assert.equal(settled.path,'patch');assert.equal(local.plan.site.terraces.find(p=>p.id==='under-b').height,2);}
  }
  const porchScope=['add_porch_post','delete_porch_post','update_porch_post','add_porch_stair','update_porch_stair','delete_porch_stair','add_porch_door','update_porch_door','delete_porch_door','add_porch_fireplace','update_porch_fireplace','delete_porch_fireplace','update_porch_sides','set_room_kind','batch'].includes(operation.op)
   || ['set_porch_beam','set_porch_beam_room','set_gable_ends','set_porch_beam_edge_band','set_gable_ends_edge_band'].includes(id);
  if(['add_bath_lights','delete_bath_lights'].includes(id))assert.equal(settled.path,'rebuild','fixture batch uses the existing server rebuild path');
  if(porchScope&&!['add_bath_lights','delete_bath_lights'].includes(id)){
   assert.equal(settled.path,'patch',id+' uses the porch scope');
   assert.equal(v.groups.levels['a:L1'],retainedLevel,'porch patch retains the edited level');
   assert.equal(v.groups.levels['b:L1'],retainedBuilding,'porch patch retains the neighbour');
   assert.equal(v.hasPendingPreview(),false,'porch release pays preview debt');
  }
  if(id.startsWith('set_roof_')||id.startsWith('set_porch_wrap')){
   assert.equal(settled.path,serverRoofGable?'rebuild':'patch',id+(serverRoofGable?' settles on the server path':' settles by scoped roof patch'));
   if(!serverRoofGable)assert.equal(v.groups.levels['a:L1'],retainedLevel,'roof patch retains the edited level');
   assert.equal(v.groups.levels['b:L1'],retainedBuilding,'roof patch retains the neighbour');
   assert.equal(v.hasPendingPreview(),false,'roof release clears preview debt');
  }
  if(['set_object_kept','set_object_rotate_kept'].includes(id)){
   assert.equal(settled.path,'installed','object transforms finish in the preview');
   assert.ok(v.groups.levels['a:L1']===retainedLevel,'transform retains the edited level');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding,'transform retains the neighbour');
  }
  if(['set_object','set_object_rotate'].includes(id)){
   assert.equal(settled.path,'patch',id+' patches without rebuilding the building');
   assert.ok(v.groups.levels['a:L1']===retainedLevel,id+' retains the edited level');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding,id+' retains the neighbour');
  }
  if(id==='move_joints'){
   assert.equal(settled.path,'patch','multi-joint move uses a structure patch');
   assert.equal(v.hasPendingPreview(),false,'move_joints clears preview debt');
   assert.ok(v.groups.levels['a:L1']===retainedLevel,'move_joints retains the edited level');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding,'move_joints retains the neighbour');
  }
  if(['move_wall','move_joint','move_room'].includes(operation.op)){
    const fallback=answerCase&&!id.includes('_roof_extension');
   assert.equal(settled.path,fallback?'rebuild':'patch','scoped wall/room generation or building fallback');
   assert.equal(v.hasPendingPreview(),false,'release clears deferred work');
   assert.equal(v.groups.levels['a:L1']===retainedLevel,!fallback,'only a patch retains the edited level');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding,'patch retains the untouched building');
   if(id.includes('_shared'))for(const room of ['room','right'])
    assert.notDeepEqual(local.plan.buildings[0].rooms.find(r=>r.id===room).polygon,plan.buildings[0].rooms.find(r=>r.id===room).polygon,'both shared-wall rooms follow');
  }
  if(id.startsWith('move_wall_lower_roof')){
   const {structurePatch}=await import(file('static/twin/structure_patch.js'));
   assert.equal(structurePatch(plan.buildings[0],local.plan.buildings[0]).fallback,null);
  }
  if(id.startsWith('resize_opening_lower_roof')){
   assert.equal(settled.path,kept?'installed':'deform','wall-hosted opening uses its opening patch');
   assert.ok(v.groups.levels['a:L1']===retainedLevel,'opening patch retains the building');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding,'opening patch retains the neighbour');
  }
  if(id.startsWith('resize_opening_gable') || id.startsWith('move_hosted_gable')){
   if(kept)assert.ok(['installed','deform'].includes(settled.path),id+' finishes in live gable preview, got '+settled.path);
   else assert.equal(settled.path,'patch',id+' settles by scoped gable patch');
   assert.equal(v.hasPendingPreview(),false,'release clears gable preview work');
   assert.ok(v.groups.levels['a:L1']===retainedLevel,'gable edit retains the edited level');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding,'gable edit retains the neighbour');
  }
  const result=await v.verifyParity();
  if(id.includes('_porch_beam_room')){
   let beams=0;v.scene.traverse(o=>{beams+=(o.userData.snapRanges||[]).filter(r=>r.buildingId==='a'&&r.pieceId==='porch'&&(r.part||r.bakePart)==='porch-beam').length;});
   assert.equal(beams,0,'room-owned false removes porch beams after settle');
  }
  assert.notEqual(result.ok,null,id+' must settle');
  let refresh_ms=null;
  if(!result.ok){
   console.log('DIFF '+id+' '+JSON.stringify(result.diffs));const t=performance.now();
   const other=v.groups.levels['b:L1'],yard=v.scene.getObjectByName('yard');
   const expectedYard=yardKey(local.plan,kit,'low',{viewing:false,stage:v.stage});
   const yardCurrent=yard.userData.yardKey===expectedYard;
   await v.refreshBuildings(local.building?[local.building]:[]);await yardIdle(v);
   refresh_ms=performance.now()-t;const repaired=await v.verifyParity();assert.equal(repaired.ok,true,'refresh '+id+' '+JSON.stringify(repaired.diffs));
   // Compare identities as booleans: dumping a differing Three.js graph in
   // assert.equal's error formatter can exhaust Node's buffer allocation.
   assert.ok(v.groups.levels['b:L1']===other,'refresh retains the untouched building');
   const refreshedYard=v.scene.getObjectByName('yard');
   assert.ok(yardCurrent?refreshedYard===yard:refreshedYard!==yard,
    yardCurrent?'refresh retains the settled yard':'refresh replaces the stale kept-preview yard');
   assert.equal(refreshedYard.userData.yardKey,expectedYard,'refresh installs the final yard');
  }
    rows.push({case:id,op:operation.op,key:parityOpKey(operation,plan),ok:result.ok&&!previewFailure,preview_failure:previewFailure,path:settled.path,answer_patch:answerCase||!!sitePreview,local_preview:localPreview,owners:[...new Set(result.diffs.map(d=>d.owner))],ms:performance.now()-start,preview_ms,settle_ms,release_ms,refresh_ms,largest_step_ms,fallbacks:settled.fallbacks||{},yard_parts:v.scene.getObjectByName('yard')?.userData.yardRebuiltParts});
 }finally{v?.dispose();}
}
console.log('CORPUS '+JSON.stringify(rows));
assert.equal(rows.length,1,'one Node process per case');
assert.equal(rows[0].ok,expected[rows[0].case],rows[0].case+' observed parity');
process.exit(0);
"""

def server_wrap():
    from twin_porch_clip_cases import house
    from services import twin_model_ops as ops, twin_model_bridge as bridge
    model,_ = ops.apply(house([[0,0],[12,0],[12,12],[0,12]]),
                        dict(op='add_porch', building='B1', level='L1', host_wall='cw0', roof='shed',
                             polygon=[[0,0],[0,-10],[18,-10],[18,6],[12,6],[12,0]]))
    b=model['buildings'][0]
    for record in b['roofs']:
        section=ops.roofs.to_sections(record)[0]
        record['id']='wrap-front' if section['low_side']=='y0' else 'wrap-side'
        record['roof_group']='porch'
    def shape(value):
        return dict(records=value['buildings'][0]['roofs'],
                    sections=bridge.flatten(value)['buildings'][0]['roof']['sections'])
    result=shape(model)
    result['answers']={}
    for field,rid,value in [('pitch','wrap-front',5),('overhang','wrap-side',.5),('overhang','wrap-side',0)]:
        changed,_=ops.apply(model,dict(op='set',building='B1',id=rid,field=field,value=value))
        result['answers']['overhang_zero' if field == 'overhang' and value == 0 else field]=shape(changed)
    return result


SERVER_WRAP = server_wrap()


def run_case(case):
    started = time.perf_counter()
    payload = {'root': ROOT.as_posix(), 'case': case, 'serverWrap': SERVER_WRAP}
    structure_case = case.removesuffix('_kept') in {'update_chimney', 'move_building', 'rotate_building', 'move_roof', 'move_roof_with_dormer', 'update_stair', 'set_building_base', 'set_room_floor_offset', 'place_device', 'set_foundation'}
    pad_array_case = case.startswith(('update_pad_blend', 'update_pad_corner', 'update_pad_wall_top')) or case == 'update_pad_zero_rise' or 'grade_mark' in case
    if case in ('add_bath_floor','rotate_bath_floor','add_bath_preset','add_bath_wet_preset','update_bath_glass_side','add_bath_lights','delete_bath_lights','update_bath_element','add_table','update_table','table_to_island','table_to_default_island','island_to_table','add_built_in_preset','add_laundry_single', 'add_island','add_island_back_ends','update_island_back_even','update_island_back_ends', 'update_island_room', 'add_kitchen_extension','add_stacked_tower','add_stacked_glass','add_stacked_tower_double','add_stacked_tower_micro','add_stacked_tower_wine','add_stacked_glass_solid','add_kitchen_details','update_sink_style','update_upper_microwave','add_rangetop','update_forward','update_panels') or case.startswith('set_bath_') or '_room_fireplace' in case or '_yard_fireplace' in case or structure_case or pad_array_case or '_porch_sides' in case or '_porch_door' in case or '_porch_fireplace' in case or '_roof_extension' in case or '_roof_dormer' in case or 'set_roof_ridge_gable_window' in case or '_site_planting' in case:
        code, out = run_node(DRIVER, {**payload, 'prepare': True}, timeout=45)
        if code:
            return case, code, out, time.perf_counter() - started
        prepared = json.loads(next(line[8:] for line in out.splitlines() if line.startswith('PREPARE ')))
        from services import twin_model_bridge as bridge, twin_model_ops as ops
        prepared['plan']['units'] = 'ft'
        model, _ = bridge.assemble(prepared['plan'], previous={'light_fixtures': prepared['plan'].get('light_fixtures', {})} if case in ('add_bath_lights','delete_bath_lights') or case.startswith('set_bath_') else None)
        if structure_case or '_site_planting' in case:
            from services import twin_model
            model, _ = twin_model.normalize(model, preserve_room_polygons=True)
        payload['parityPlan'] = bridge.flatten(model)
        answer, _ = ops.apply(model, prepared['operation'])
        payload['answer'] = bridge.flatten(answer)
        if '_site_planting' in case:
            assert payload['parityPlan']['buildings'] == payload['answer']['buildings'], 'site object answer preserves every building record'
            assert payload['answer']['site']['compose_overrides']['properties']['cmp-shrub']['scale'] == 1.2
    code, out = run_node(DRIVER, payload, timeout=120)
    return case, code, out, time.perf_counter() - started


if __name__ == '__main__':
    started = time.perf_counter()
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'list': True, 'serverWrap': SERVER_WRAP}, timeout=45)
    if code or 'CASES ' not in out:
        print(out)
        sys.exit(code or 1)
    cases = json.loads(next(line[6:] for line in out.splitlines() if line.startswith('CASES ')))
    rows, failed = [], False
    for case, code, out, elapsed in run_cases(run_case, cases):
        print(f'{case}: {elapsed:.2f}s')
        # Keep cold/live diffs in the report, including newly observed variants.
        print(out)
        failed |= bool(code)
        assert 'Plant species read failed' not in out, 'mounted fixture must serve the species catalogue'
        rows.extend(json.loads(line[7:]) for line in out.splitlines() if line.startswith('CORPUS '))
    rows = [r for group in rows for r in group]
    print('| case | parity | path | diff owners | total ms | preview ms | release ms | refresh ms | largest step ms |')
    print('|---|---|---|---|---:|---:|---:|---:|---:|')
    for r in rows:
        refresh = '-' if r['refresh_ms'] is None else f"{r['refresh_ms']:.1f}"
        print(f"| {r['case']} | {'pass' if r['ok'] else 'fail'} | {r['path']} | {', '.join(r['owners']) or '-'} | {r['ms']:.1f} | {r['preview_ms']:.1f} | {r['release_ms']:.1f} | {refresh} | {r['largest_step_ms']:.1f} |")
    # Run cases prove one preset, not every run variant: runs keep the safety refresh.
    RUN_CASE_PREFIXES = ('set_bath_','add_bath_floor','rotate_bath_floor','add_bath_preset','add_bath_wet_preset','update_bath_glass_side','add_bath_lights','delete_bath_lights','update_bath_element','add_table','update_table','table_to_island','table_to_default_island','island_to_table','add_built_in_preset','add_laundry_single', 'add_island','add_island_back_ends','update_island_back_even','update_island_back_ends', 'update_island_room', 'add_kitchen_extension','add_stacked_tower','add_stacked_glass','add_stacked_tower_double','add_stacked_tower_micro','add_stacked_tower_wine','add_stacked_glass_solid','add_kitchen_details','update_sink_style','update_upper_microwave','add_rangetop','update_forward','update_panels')
    ROOM_FIREPLACE_CASE_PREFIXES = ('move_room_fireplace', 'delete_room_fireplace')
    proven = sorted(key for key in {r['key'] for r in rows if not r['case'].startswith(RUN_CASE_PREFIXES + ROOM_FIREPLACE_CASE_PREFIXES)} if key != 'set' and all(r['ok'] for r in rows if r['key'] == key))
    # Exact membership is derived across every variant, never a single happy path.
    source = (ROOT / 'static/twin/scene_parity.js').read_text(encoding='utf-8')
    declared = json.loads(re.search(r'PARITY_PROVEN = new Set\((\[.*?\])\)', source).group(1))
    if sorted(declared) != proven:
        failed = True
        print('PROVEN mismatch: declared', sorted(declared), 'observed', proven)
    print(f'{len(rows)}/{len(cases)} observations; corpus wall time {time.perf_counter()-started:.2f}s')
    sys.exit(bool(failed))
