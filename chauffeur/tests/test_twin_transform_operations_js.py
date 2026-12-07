"""Extra transform regressions; the supplied caps/ops expectations stay unchanged."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from test_twin_transform_caps_js import COMMON

ROOT = Path(__file__).resolve().parents[1]
DRIVER = COMMON + r"""
const T = await import('three');
const {applyLocal} = await import(file('static/twin/editor/local_ops.js'));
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
near(transformOperation(plan,effect,{rotate:{axis:'z',deg:90}}).change.rotation_deg,90,'effect yaw');
const area=structuredClone(plan);area.light_fixtures['light.a'][4].facing=[1,0,0];
nearAll(transformOperation(area,light(5),{rotate:{axis:'z',deg:90}}).change.facing,[0,1,0],'area facing');
const yard=structuredClone(plan);yard.site.yard_rooms=[{id:'yard',polygon:[[0,0],[10,0],[10,10],[0,10]]}];
yard.site.devices=[{id:'yard-device',device:'sensor.yard',host:{yard_room:'yard',u:.5,v:.5},offset:2}];
operation=transformOperation(yard,{kind:'device',id:'yard-device'},{move:[2,0,1]});
near(operation.host.u,.7,'yard UV');near(operation.offset,3,'yard height');
near(applyLocal(yard,operation).plan.site.devices[0].offset,3,'yard device preview');
const dev={kind:'device',id:'dev1',building:'b'};
operation=transformOperation(plan,dev,{move:[2,0,1]});
next=applyLocal(plan,operation).plan.buildings[0].devices[0];near(next.host.at,8,'device slides');near(next.offset,6,'device offset');
const openingPlan=structuredClone(plan);openingPlan.buildings[0].openings=[{id:'door',kind:'door',wall:'w',at:5,width:3}];
openingPlan.buildings[0].devices[0].host={opening:'door',side:'in'};
nearAll(transformCaps(openingPlan,dev).frame.origin,[5,5,3.5],'opening-hosted origin');
operation=transformOperation(openingPlan,dev,{move:[1,0,0]});near(operation.host.at,6,'opening device slides along wall');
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

if __name__ == '__main__':
    code, output = run_node(PRELUDE + DRIVER, {'root': ROOT.as_posix()}, timeout=90)
    print(output)
    assert code == 0, output
