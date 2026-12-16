"""Extra transform regressions, including review fixes and local previews."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from test_twin_transform_caps_js import COMMON, STRUCTURE_COMMON

ROOT = Path(__file__).resolve().parents[1]
DRIVER = COMMON + r"""
const T = await import('three');
const {applyLocal} = await import(file('static/twin/editor/local_ops.js'));
const {resolvedHost, hosted} = await import(file('static/twin/editor/group_transform.js'));
const {fixtureModelTransform, modelLightSources, copyPoint, lotToWorld} = await import(file('static/twin/model_anchors.js'));
const {placedCopies, occluderHash} = await import(file('static/twin/bake/model_occluders.js'));
const {buildFixtureModels} = await import(file('static/twin/fixture_models.js'));
const before = JSON.stringify(plan);
for (const [ref, delta, field, expected] of [
  [light(3), {scale:{axis:'uniform',factor:3}}, 'scale', 3],
  [light(3), {rotate:{axis:'y',deg:90}}, 'mount_normal', [1,0,0]],
  [light(5), {scale:{axis:'y',factor:2}}, 'size_ft', [2,8]],
  [light(4), {move:[0,0,2]}, 'path', [[0,0,11],[10,0,11]]],
]) {
  const operation = transformOperation(plan, ref, delta);
  const preview = applyLocal(plan, operation).plan.light_fixtures['light.a'].find(f=>f.id===ref.id);
  if (Array.isArray(expected) && typeof expected[0] === 'number') nearAll(preview[field],expected,field);
  else assert.deepEqual(preview[field],expected);
}
const chair = {kind:'item',id:'chair',building:'b'}, tree = {kind:'planting',id:'tree'};
let operation = transformOperation(plan,chair,{move:[2,3,4]});
let next = applyLocal(plan,operation).plan.buildings[0].items[0];
assert.deepEqual(next.host.at,[7,8]); assert.equal(next.elevation,4);
next = applyLocal(plan,transformOperation(plan,tree,{move:[0,0,3]})).plan.site.planting[0];
assert.equal(next.elevation,3);
for (const [axis,index] of [['x',0],['z',1],['y',2]]) {
  const axes=transformOperation(plan,chair,{scale:{axis,factor:100}}).properties.scale_axes;
  near(axes[index],20,'axis clamp'); near(axes[(index+1)%3],1,'other axis');
}
const capped = structuredClone(plan); capped.buildings[0].items[0].scale=20;
assert.equal(transformOperation(capped,chair,{scale:{axis:'uniform',factor:2}}),null);
near(transformOperation(plan,chair,{scale:{axis:'uniform',factor:0}}).properties.scale,.05,'minimum size');
assert.equal(transformOperation(plan,light(2),{rotate:{axis:'z',deg:360}}),null);
operation=transformOperation(plan,light(2),{rotate:{axis:'z',deg:90}});
nearAll(operation.change.at,[0,0,8],'spot stays put');nearAll(operation.change.aim,[0,10,0],'spot yaw');
const turned=structuredClone(plan);turned.buildings[0].rotation=75;turned.buildings[0].position=[40,-20];
operation=transformOperation(turned,chair,{move:[2,3,0]});assert.deepEqual(operation.host.at,[7,8]);
const hostedPlan=structuredClone(plan);hostedPlan.buildings[0].items[0].host={floor:'r',u:.5,v:.5};
assert.throws(()=>transformOperation(hostedPlan,chair,{move:[30,0,0]}),/surface/);
const wallChair=structuredClone(plan);wallChair.buildings[0].items[0].host={wall:'w',at:5};
assert.throws(()=>transformOperation(wallChair,chair,{move:[30,0,0]}),/surface/);
assert.equal(transformOperation(wallChair,chair,{move:[0,2,0]}),null,'wall normal projects to no move');
for (const delta of [{scale:{axis:'x',factor:2}},{rotate:{axis:'x',deg:20}},{move:[NaN,0,0]}])
  assert.throws(()=>transformOperation(plan,light(1),delta),Error);
const bound=structuredClone(plan);bound.light_fixtures['light.a'][3].snap={host:{kind:'wall',id:'w'},edge:{from:[0,0],to:[10,0]}};
bound.light_fixtures['light.a'][3].anchors=[null,null];
for (const delta of [{move:[0,0,2]},{rotate:{axis:'z',deg:90}}]) {
  operation=transformOperation(bound,light(4),delta);assert.equal(operation.change.snap,null);assert.equal(operation.change.anchors,null);
  const f=applyLocal(bound,operation).plan.light_fixtures['light.a'][3];assert.ok(!('snap' in f));assert.ok(!('anchors' in f));
}
const effect={kind:'effect_fixture',id:F(6)};
assert.equal(transformOperation(plan,effect,{rotate:{axis:'z',deg:90}}),null,'point effects have no yaw');
const lineEffect=structuredClone(plan);
lineEffect.effect_fixtures[0]={id:F(6),type:'fire',shape:'line',ref:'absolute',path:[[0,0,2],[10,0,2]]};
assert.deepEqual(transformCaps(lineEffect,effect).rotate,{x:false,y:false,z:true});
operation=transformOperation(lineEffect,effect,{rotate:{axis:'z',deg:90}});
nearAll(operation.change.path[0],[5,-5,2],'line effect start');
nearAll(operation.change.path[1],[5,5,2],'line effect end');
assert.equal('rotation_deg' in operation.change,false);
const area=structuredClone(plan);area.light_fixtures['light.a'][4].facing=[1,0,0];
// A single area light spins about its own normal (as the old gizmo did); facing stays.
assert.equal('facing' in transformOperation(area,light(5),{rotate:{axis:'z',deg:90}}).change,false,'area facing kept');
const yard=structuredClone(plan);yard.site.yard_rooms=[{id:'yard',polygon:[[0,0],[10,0],[10,10],[0,10]]}];
yard.site.devices=[{id:'yard-device',device:'sensor.yard',host:{yard_room:'yard',u:.5,v:.5},offset:2}];
operation=transformOperation(yard,{kind:'device',id:'yard-device'},{move:[2,0,1]});
near(operation.host.u,.7,'yard UV');near(operation.offset,3,'yard height');
near(applyLocal(yard,operation).plan.site.devices[0].offset,3,'yard device preview');
yard.site.yard_rooms.push({id:'adjacent',polygon:[[10,0],[20,0],[20,10],[10,10]]});
operation=transformOperation(yard,{kind:'device',id:'yard-device'},{move:[7,0,0]});
assert.equal(operation.host.yard_room,'adjacent');near(operation.host.u,.2,'adjacent yard UV');
assert.equal(applyLocal(yard,operation).plan.site.devices[0].host.yard_room,'adjacent');
const dev={kind:'device',id:'dev1',building:'b'};
operation=transformOperation(plan,dev,{move:[2,0,1]});
next=applyLocal(plan,operation).plan.buildings[0].devices[0];near(next.host.at,8,'device slides');near(next.offset,6,'device offset');
const aimed=structuredClone(plan);
Object.assign(aimed.buildings[0].devices[0],{device:'camera.aimed',rotation:300,facing_deg:350,orientation:280});
near(transformCaps(aimed,dev).frame.yaw,350,'camera local yaw uses facing');
operation=transformOperation(aimed,dev,{rotate:{axis:'z',deg:90}});
near(operation.rotation,30,'device rotation wraps');near(operation.facing_deg,80,'camera facing rotates');near(operation.orientation,10,'device orientation rotates');
next=applyLocal(aimed,operation).plan.buildings[0].devices[0];near(next.facing_deg,80,'camera preview facing');
delete aimed.buildings[0].devices[0].facing_deg;
near(transformCaps(aimed,dev).frame.yaw,280,'device orientation fallback');
aimed.buildings[0].devices[0].facing_deg=0;
near(transformCaps(aimed,dev).frame.yaw,0,'zero facing takes precedence');
assert.equal('facing_deg' in transformOperation(plan,dev,{rotate:{axis:'z',deg:90}}),false,'do not invent facing');
const openingPlan=structuredClone(plan);openingPlan.buildings[0].openings=[{id:'door',kind:'door',wall:'w',at:5,width:3}];
openingPlan.buildings[0].devices[0].host={opening:'door',side:'in'};
nearAll(transformCaps(openingPlan,dev).frame.origin,[5,5,3.5],'opening-hosted origin');
operation=transformOperation(openingPlan,dev,{move:[1,0,0]});near(operation.host.at,6,'opening device slides along wall');
// Lift/yaw keeps the opening attachment and must refresh its actual level.
openingPlan.buildings[0].levels.push({id:'upper',elevation:10,ceiling:9});
openingPlan.buildings[0].walls[0].level='upper';
for (const delta of [{move:[0,0,1]},{rotate:{axis:'z',deg:90}}]) {
  operation=transformOperation(openingPlan,dev,delta);
  const preview=applyLocal(openingPlan,operation);
  assert.equal(preview.level,'upper');assert.equal(preview.plan.buildings[0].devices[0].host.opening,'door');
}
const roofPlan=structuredClone(plan);
roofPlan.buildings[0].roofs=[{id:'roof',level:'upper',area:[[0,0],[20,0],[20,20],[0,20]]}];
roofPlan.buildings[0].devices[0].host={roof:'roof',edge:0,at:5};
assert.equal(applyLocal(roofPlan,{op:'place_device',building:'b',device:'sensor.motion',host:{roof:'roof',edge:0,at:5},offset:6}).level,'upper');
assert.equal(applyLocal(plan,{op:'place_device',building:'b',device:'sensor.motion',host:{ground:true,at:[5,5]},offset:6}).level,'L');
// Missing/ghost hosts refuse plainly; side sampling crosses the wall's thickness.
for (const collection of ['openings','walls']) {
  const ghost=structuredClone(openingPlan);ghost.buildings[0][collection][0].state='ghost';
  assert.throws(()=>resolvedHost(ghost.buildings[0],ghost.buildings[0].devices[0].host),/The host door or window is missing\./);
  assert.throws(()=>transformOperation(ghost,dev,{move:[1,0,0]}),/The host door or window is missing\./);
}
const thick=structuredClone(openingPlan),thickBuilding=thick.buildings[0];
thickBuilding.walls[0].thickness=1;
Object.assign(thickBuilding.rooms[0],{level:'upper',polygon:[[0,.5],[20,.5],[20,20],[0,20]]});
assert.equal(resolvedHost(thickBuilding,{opening:'door',side:'in'}).side,'left');
assert.equal(resolvedHost(thickBuilding,{opening:'door',side:'out'}).side,'right');
const zero=structuredClone(openingPlan),zeroBuilding=zero.buildings[0];zeroBuilding.walls[0].to=[0,0];
assert.throws(()=>resolvedHost(zeroBuilding,{opening:'door',side:'in'}),/The host surface has no length\./);
for (const strict of [false,true]) {
  assert.throws(()=>hosted({building:zeroBuilding,piece:{host:{wall:'w',at:5}}},[1,0],{strict}),/The host surface has no length\./);
  assert.throws(()=>hosted({building:{walls:[],roofs:[{id:'zero',area:[[0,0],[0,0],[1,1]]}]},piece:{host:{roof:'zero',edge:0,at:0}}},[1,0],{strict}),/The host surface has no length\./);
}
// Axis-only path scaling preserves rounded corners/widths and suppresses no-ops.
const shapes=structuredClone(plan);
shapes.site.hardscape=[{id:'path',kind:'path',points:[[0,0],[10,0]],radius:1,width:3,widths:[2,4]}];
const pathRef={kind:'hardscape',id:'path'};
operation=transformOperation(shapes,pathRef,{scale:{axis:'x',factor:.05}});
assert.equal('radius' in operation,false);assert.equal('width' in operation,false);assert.equal('widths' in operation,false);
nearAll(operation.points[0],[4.75,0],'path shrinks along x');
assert.equal(applyLocal(shapes,operation).plan.site.hardscape[0].radius,1);
assert.equal(transformOperation(shapes,pathRef,{scale:{axis:'y',factor:2}}),null,'degenerate path axis is a no-op');
shapes.site.fence={id:'fence',polyline:[[0,0],[10,0]]};
assert.equal(transformOperation(shapes,{kind:'fence',id:'fence'},{scale:{axis:'y',factor:2}}),null,'degenerate fence axis is a no-op');
shapes.site.fire_pit={id:'pit',at:[5,5],radius:2};
near(transformOperation(shapes,{kind:'fire_pit',id:'pit'},{scale:{axis:'x',factor:2}}).radius,4,'plain radius scales');
const idless=structuredClone(plan);delete idless.site.planting[0].id;
operation=transformOperation(idless,{kind:'planting',id:'planting:0'},{move:[0,0,2]});
assert.equal(Object.hasOwn(operation,'id'),false);assert.equal(operation.index,0);
near(applyLocal(idless,operation).plan.site.planting[0].elevation,2,'id-less lift preview');
shapes.site.terraces=[{id:'pad',polygon:[[0,0],[2,0],[2,2],[0,2]]}];
near(transformOperation(shapes,{kind:'terraces',id:'pad'},{move:[0,0,2]}).height,2,'missing pad height defaults to zero');
const linked=structuredClone(plan);linked.buildings[0].anchors=[{id:'linked',device:'sensor.linked',host:{ground:true,at:[2,3]}}];
operation=transformOperation(linked,{kind:'anchor',id:'linked',building:'b'},{move:[1,0,2]});
next=applyLocal(linked,operation).plan.buildings[0].anchors[0];assert.equal(next.device,'sensor.linked');near(next.elevation,2,'linked anchor lift');
assert.equal(JSON.stringify(plan),before,'operations never mutate their input');

// A scaled lamp keeps its mount fixed, scales emitted points and changes its bake key.
const frame={anchors:[{id:'mount',kind:'mount',at:[0,.5,0],dir:[0,-1,0]},
  {id:'bulb',kind:'light',at:[0,1,0],dir:[0,1,0]}]};
const fixture={...plan.light_fixtures['light.a'][2],model_frame:frame,scale:2};
const pose=fixtureModelTransform(fixture,frame);
const mount=copyPoint(frame,frame.anchors[0].at).multiplyScalar(2).applyQuaternion(pose.quaternion).add(pose.position);
nearAll(mount.toArray(),lotToWorld(fixture.at).toArray(),'scaled mount');
near(modelLightSources(fixture,frame)[0].at[2],fixture.at[2]+1/.3048,'scaled bulb');
const lamps=scale=>({buildings:[],site:{},light_fixtures:{'light.a':[{...fixture,scale}]}});
const copies=placedCopies(lamps(2));assert.deepEqual(copies[0].scale,[2,2,2]);
assert.notEqual(occluderHash(copies,{x:0,y:0,z:0},100),occluderHash(placedCopies(lamps(1)),{x:0,y:0,z:0},100));
const built=buildFixtureModels(lamps(2),{},'high',{load:async()=>new T.Group()});await built.ready;
nearAll(built.entries.get(fixture.id).model.scale.toArray(),[2,2,2],'rendered scale');
const axial=structuredClone(plan);axial.light_fixtures['light.a'][2].mount_normal=[1,0,0];
assert.equal(transformOperation(axial,light(3),{rotate:{axis:'x',deg:30}}),null,'axial normal does not change');
console.log('PASS extended transform operations, previews, lamp anchors and bake scale');
"""

STRUCTURE_DRIVER = STRUCTURE_COMMON + r"""
const {applyLocal,moveProblem,stairProblem} = await import(file('static/twin/editor/local_ops.js'));
const original=JSON.stringify(structure);
const op=(kind,id,delta)=>transformOperation(structure,sr(kind,id),delta);
const preview=o=>{assert.ok(o);const result=applyLocal(structure,o);assert.ok(result,'local preview for '+JSON.stringify(o));return result.plan.buildings[0];};
let o=op('building','b',{move:[2,3,1]});assert.equal(o.op,'batch');let n=preview(o);nearAll(n.position,[42,-17],'site move');near(n.base,3,'base');
o=op('building','b',{rotate:{axis:'z',deg:90}});n=preview(o);near(n.rotation,120,'building yaw');
// The building turns about its footprint centre, as the lot editor does.
nearAll(transformCaps({...structure,buildings:[n]},sr('building','b')).frame.origin,transformCaps(structure,sr('building','b')).frame.origin,'building pivot stays');
for(const id of ['r','porch']) {o=op('room',id,{move:[0,0,1]});assert.equal(o.field,'floor_offset_ft');near(preview(o).rooms.find(r=>r.id===id).floor_offset_ft,(id==='r'?.5:-.5)+1,'floor lift');}
o=op('room','r',{move:[1,1,0]});assert.equal(o.op,'move_room');nearAll(preview(o).joints.find(j=>j.id==='j0').at,[1,1],'room move');
o=op('wall','w',{move:[7,-1,9]});assert.equal(o.op,'move_wall');nearAll(o.by,[0,-1],'wall normal projection');nearAll(preview(o).walls[0].from,[0,-1],'wall preview');
assert.equal(op('wall','w',{move:[7,0,2]}),null);
o=op('opening','window',{move:[9,2,1]});assert.equal(o.op,'resize_opening');n=preview(o);const w=n.openings[1];near(w.at,12,'along wall');near(w.sill,3,'sill');near(w.head,7,'head follows lift');
o=op('opening','door',{scale:{axis:'x',factor:2}});near(preview(o).openings[0].width,6,'width');
assert.equal(op('opening','window',{move:[9,0,0]}),null);
o=op('opening','gable-window',{move:[4,1,1]});n=preview(o);near(n.openings[2].at,11,'gable slide');near(n.openings[2].head,4,'gable lift');
for(const id of ['gable','hip','shed','flat','corner']) {o=op('roof',id,{move:[2,3,1]});assert.equal(o.op,'batch');n=preview(o);const roof=n.roofs.find(r=>r.id===id);nearAll(roof.area[0],[2,3],id+' moves');near(roof.plate,10,id+' lifts');}
const legacyRoof=structuredClone(structure);delete legacyRoof.buildings[0].roofs[0].plate;
legacyRoof.buildings[0].roof={sections:[{id:'gable',rect:[0,0,20,20],plate:9}]};
n=applyLocal(legacyRoof,{op:'set',building:'b',id:'gable',field:'plate',value:10}).plan.buildings[0];
near(n.roof.sections[0].plate,10,'legacy cached roof plate');
near(transformCaps(legacyRoof,sr('roof','gable')).frame.origin[2],9,'legacy origin plate fallback');
near(transformOperation(legacyRoof,sr('roof','gable'),{move:[0,0,1]}).value,10,'legacy lift plate fallback');
assert.equal(applyLocal(legacyRoof,{op:'set',building:'b',id:'gable',field:'plate',value:9}),null,'plate unchanged');
delete legacyRoof.buildings[0].roof.sections[0].plate;
assert.equal(applyLocal(legacyRoof,{op:'set',building:'b',id:'gable',field:'plate',value:10}),null,'missing plate cannot preview');
assert.ok(transformOperation(legacyRoof,sr('roof','gable'),{move:[1,0,0]}),'missing local preview still emits a legal server op');
const auto=structuredClone(structure);auto.buildings[0].foundation={mode:'auto',offset_ft:2,thickness_ft:1};
const lift=transformOperation(auto,sr('building','b'),{move:[0,0,3]});
assert.equal(lift.op,'set_foundation');near(lift.foundation.offset_ft,5,'auto foundation lift');
const lifted=applyLocal(auto,lift).plan;
near(transformCaps(lifted,sr('building','b')).frame.origin[2]-transformCaps(auto,sr('building','b')).frame.origin[2],3,'auto lift moves drawn origin');
for(const state of ['ghost','proposal']){
 const unavailable=structuredClone(structure);unavailable.buildings[0].rooms[0].state=state;
 assert.equal(applyLocal(unavailable,{op:'set',building:'b',id:'r',field:'floor_offset_ft',value:1}),null,state+' floor');
}
assert.equal(applyLocal(structure,{op:'set',building:'b',id:'r',field:'floor_offset_ft',value:.5}),null,'unchanged floor');
const floorHosted=structuredClone(structure);
for(const list of ['items','anchors','devices'])floorHosted.buildings[0][list]=[{id:list,host:{floor:'r',u:.5,v:.5},offset:2,position:[10,10,2.5]}];
const raised=applyLocal(floorHosted,{op:'set',building:'b',id:'r',field:'floor_offset_ft',value:1.5}).plan.buildings[0];
for(const list of ['items','anchors','devices'])near(raised[list][0].position[2],3.5,list+' cached floor height');
// Two disjoint gable ends share x=20; the flattened second-wing opening
// must resolve the overlapping section span rather than the first edge.
const wings=structuredClone(structure),wb=wings.buildings[0];
wb.roofs[0].area=[[0,0],[20,0],[20,5],[10,5],[10,15],[20,15],[20,20],[0,20]];
wb.roofs[0].edges=Array.from({length:8},()=>({setting:'gable'}));
wb.roof={sections:[{id:'wing',roof:'gable',ridge:'x',rect:[0,15,20,20],plate:9}]};
wb.openings.push({id:'wing-window',kind:'window',section:'wing',gable:'rear',x:20,y:17.5,width:1,sill:1,head:3});
nearAll(transformCaps(wings,sr('opening','wing-window')).frame.origin,[20,17.5,11],'second collinear gable edge');
near(transformOperation(wings,sr('opening','wing-window'),{move:[0,.25,0]}).at,2.75,'second wing projection');
// Existing contact may slide parallel, while a newly crossed wall still refuses.
const flush=structuredClone(structure);flush.buildings[0].walls.push({id:'flush',level:'L',from:[0,11.5],to:[20,11.5],height:9,thickness:.5});
assert.ok(transformOperation(flush,sr('stair'),{move:[1,0,0]}),'stair slides beside an existing wall');
// A legacy L stair whose foot sits over the opening below may move clear with the gizmo:
// the check must see the path moved with its ends, not the old path.
const stacked=structuredClone(structure),sb=stacked.buildings[0];sb.levels.push({id:'L2',elevation:10,ceiling:9});
sb.stairs=[{id:'low',level:'L',from:[2,5],to:[14,5],width:3,rise_to:10,style:'closed'},
 {id:'up',level:'L2',from:[10,5],to:[18,15],path:[[10,5],[10,15],[18,15]],width:3,rise_to:20,style:'closed'}];
assert.match(stairProblem(sb,sb.stairs[1]),/foot/,'legacy foot over the opening');
o=transformOperation(stacked,sr('stair','up'),{move:[6,0,0]});assert.equal(o.op,'update_stair');
nearAll(applyLocal(stacked,o).plan.buildings[0].stairs[1].path[0],[16,5],'L stair moves clear with its path');
const passage=structuredClone(structure),pb=passage.buildings[0];
pb.stairs=[{id:'pass',level:'L',from:[0,0],to:[12,0],width:2,rise_to:9}];
pb.walls=[{id:'pass-wall',level:'L',from:[6,-10],to:[6,10],height:12,thickness:.5}];
pb.openings=[{id:'pass-door',wall:'pass-wall',at:10,width:4,sill:0,head:11}];
pb.rooms=[{id:'raised',level:'L',polygon:[[-1,-11],[13,-11],[13,11],[-1,11]],floor_offset_ft:5}];
assert.match(stairProblem(pb,pb.stairs[0]),/wall/,'opening floor offset blocks low stair');
pb.rooms[0].floor_offset_ft=0;
assert.equal(stairProblem(pb,pb.stairs[0]),null,'same opening passes at level floor');
o=op('porch_post','post:porch:0',{move:[1,0,7]});assert.equal(o.op,'update_porch_post');preview(o);
o=op('porch_stair','pstair:porch:0',{move:[1,0,7]});assert.equal(o.op,'update_porch_stair');nearAll(preview(o).porches_detail[0].stairs[0].at,[11,-8],'porch stair moves');
assert.equal(op('porch_stair','pstair:porch:0',{move:[0,.5,0]}),null,'snapped porch stair does not change');
o=op('stair','stair',{move:[1,1,2]});assert.equal(o.op,'update_stair');nearAll(preview(o).stairs[0].from,[5,11],'stair move');
o=op('stair','stair',{rotate:{axis:'z',deg:90}});n=preview(o);nearAll(n.stairs[0].from,[10,4],'stair turn from');nearAll(n.stairs[0].to,[10,16],'stair turn to');
for(const [kind,id] of [['building','b'],['room','r'],['wall','w'],['opening','door'],['roof','gable'],['porch_post','post:porch:0'],['porch_stair','pstair:porch:0'],['stair','stair']]) {
 assert.equal(op(kind,id,{move:[0,0,0]}),null);
 assert.throws(()=>op(kind,id,{move:[NaN,0,0]}),/finite/);
}
assert.equal(op('stair','stair',{rotate:{axis:'z',deg:360}}),null);
assert.equal(op('opening','door',{scale:{axis:'x',factor:1}}),null);
const blockedStair=structuredClone(structure);
blockedStair.buildings[0].walls.push({id:'blocker',level:'L',from:[0,5],to:[20,5],height:9,thickness:.5});
assert.throws(()=>transformOperation(blockedStair,sr('stair'),{rotate:{axis:'z',deg:90}}),/wall/,'stair cannot turn through a wall');
const diagonal=structuredClone(structure);diagonal.buildings[0].walls[1].to=[40,20];
near(transformCaps(diagonal,sr('opening','window')).frame.yaw,45,'diagonal opening frame');
near(transformOperation(diagonal,sr('opening','window'),{move:[3,1,0]}).at,10+Math.sqrt(8),'diagonal opening projects in building feet');
for(const [kind,id,delta,reason] of [
 ['opening','door',{move:[-10,0,0]},/wall/],['opening','door',{move:[0,0,-1]},/sill|floor/],
 ['opening','door',{scale:{axis:'x',factor:10}},/wall/],['opening','door',{scale:{axis:'x',factor:0}},/positive/],
 ['porch_stair','pstair:porch:0',{move:[0,-10,0]},/side|porch/],
 ['stair','stair',{move:[0,-10,0]},/wall/],['building','b',{move:[0,0,60]},/50/],
 ['room','r',{move:[0,0,20]},/10/],['roof','gable',{move:[0,0,-10]},/positive/],
 ['room','r',{rotate:{axis:'z',deg:10}},/supported/]]) assert.throws(()=>op(kind,id,delta),reason);
assert.equal(JSON.stringify(structure),original,'immutable structure operations');
console.log('PASS structure operations, previews, projections, refusals and no-ops');
"""

if __name__ == '__main__':
    code, output = run_node(PRELUDE + DRIVER, {'root': ROOT.as_posix()}, timeout=90)
    print(output)
    assert code == 0, output

    code, output = run_node(PRELUDE + STRUCTURE_DRIVER, {'root': ROOT.as_posix()}, timeout=90)
    print(output)
    assert code == 0, output
