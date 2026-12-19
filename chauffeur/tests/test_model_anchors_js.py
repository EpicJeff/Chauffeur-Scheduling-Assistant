"""Model anchors contract, client side: frames, fixture model transform, light sources."""
from pathlib import Path
import sys

from twin_live_node_rig import run


DRIVER = r'''
const m = await import(file('static/twin/model_anchors.js'));
const light = {id:'screen',kind:'light',at:[0,.5,0],dir:[0,-1,0]};
for (const extra of [{shape:'point'},{shape:'spot',cone_deg:60},{shape:'area',size:[1.2,.7],glow_part:'screen'},{shape:'line',to:[1,.5,0],width_in:.75}]) {
 const [a]=m.validateAnchors([{...light,...extra}],[{key:'screen'}]);
 for(const [key,v] of Object.entries(extra))assert.deepEqual(a[key],v);
 assert.deepEqual(m.validateAnchors([a],[{key:'screen'}]),[a]);
}
assert.ok(!('shape' in m.validateAnchors([light])[0]));
for(const extra of [{shape:'bad'},{shape:'spot'},{shape:'line'},{shape:'area'},{shape:'area',size:[0,1]},{shape:'area',size:[1,6]},{shape:'area',size:[true,1]},{shape:'area',size:[1,Infinity]},{shape:'area',size:[1,1],glow_part:'missing'}])assert.throws(()=>m.validateAnchors([{...light,...extra}],[{key:'screen'}]));
for (const sample of config.shapeContracts || []) {
 if (!sample.valid) assert.throws(()=>m.validateAnchors([sample.raw],[{key:'screen'}]));
 else {
  const [actual]=m.validateAnchors([sample.raw],[{key:'screen'}]);
  for(const key of Object.keys(sample.expected)) {
   if(key==='dir' || key==='rotation_deg')sample.expected[key].forEach((v,i)=>assert.ok(Math.abs(v-actual[key][i])<1e-6));
   else assert.deepEqual(actual[key],sample.expected[key]);
  }
  assert.deepEqual(Object.keys(actual).sort(),Object.keys(sample.expected).sort());
 }
}
for(const rotation_deg of [[NaN,0,0],[0,Infinity,0],[0,0,-Infinity]])assert.throws(()=>m.validateAnchors([{...light,rotation_deg}]));
console.log('ok light_shape_validation_and_python_agreement');
const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) <= eps, `${a} != ${b}`);
const nearV = (a, b, eps = 1e-6) => b.forEach((v, i) => near(a[i], v, eps));
for(const expected of config.rotations || []) {
 nearV(m.anchorRotation(expected),expected.rotation_deg);
 nearV(m.anchorDirection(expected.rotation_deg),expected.dir);
}
for(const sample of config.hostedModels || []) {
 const before=m.fixtureModelTransform(sample.before,sample.frame),after=m.fixtureModelTransform(sample.after,sample.frame);
 const q=new THREE.Quaternion().setFromEuler(new THREE.Euler(40*Math.PI/180,30*Math.PI/180,-20*Math.PI/180,'YXZ'));
 nearV(after.position.toArray(),before.position.clone().applyQuaternion(q).toArray());
 assert.ok(after.quaternion.angleTo(q.clone().multiply(before.quaternion))<1e-6,'model orientation follows full host rotation');
}
for (const [rotation,dir] of [[[0,0,0],[0,-1,0]],[[180,0,0],[0,1,0]],[[-90,0,0],[0,0,1]],[[90,0,0],[0,0,-1]],[[0,0,-90],[-1,0,0]],[[0,0,90],[1,0,0]]]) {
  nearV(m.anchorDirection(rotation),dir);
  nearV(m.anchorRotation({dir}),m.rotationFromDir(dir));
  assert.equal(m.rotationFromDir(dir)[2],0);
  nearV(m.anchorDirection(m.rotationFromDir(dir)),dir);
}
for(const value of [[0,0],[NaN,0,0],[0,Infinity,0],[true,0,0],['1',0,0]]) assert.throws(()=>m.anchorRotation({rotation_deg:value}));
nearV(m.anchorRotation({rotation_deg:[-180,720,541]}),[180,0,-179]);
console.log('ok anchor_rotation_contract');

// copy_frame_applies_fix: height fix doubles, quarter turn maps +x to -z
const frame = { fix: { height_m: 2, turn: 90 }, size: [1, 1, 1], anchors: [] };
const p = m.copyPoint(frame, [1, 1, 0]);
nearV(p.toArray(), [0, 2, -2]);
nearV(m.copyDir(frame, [1, 0, 0]).toArray(), [0, 0, -1]);
console.log('ok copy_frame_applies_fix');

// model_frame_round_trip: a clicked copy-frame point and direction come back to the model frame
nearV(m.modelPoint(frame, m.copyPoint(frame, [0.3, 0.7, -0.2])), [0.3, 0.7, -0.2]);
nearV(m.modelDir(frame, m.copyDir(frame, [0, 0.6, 0.8])), [0, 0.6, 0.8]);
nearV(m.modelPoint({}, m.copyPoint({}, [1, 2, 3])), [1, 2, 3]);
console.log('ok model_frame_round_trip');

// default_mount_stands_on_floor: no anchors, floor normal up -> identity, root at the fixture
const t0 = m.fixtureModelTransform({ at: [10, 20, 3], mount_normal: [0, 0, 1] }, {});
nearV(t0.position.toArray(), m.lotToWorld([10, 20, 3]).toArray());
near(Math.abs(t0.quaternion.w), 1);
console.log('ok default_mount_stands_on_floor');

// wall_sconce_backs_onto_wall: mount on the back (-z, 0.1 m behind), wall normal +x in the lot
const sconce = { fix: {}, size: [0.3, 0.4, 0.2], anchors: [
  { id: 'mount', kind: 'mount', at: [0, 0.2, -0.1], dir: [0, 0, -1] },
  { id: 'bulb', kind: 'light', at: [0, 0.3, 0.05], dir: [0, 1, 0], share: 1 },
  { id: 'down', kind: 'light', at: [0, 0.1, 0.05], dir: [0, -1, 0], cone_deg: 60, share: 3 },
] };
const fixture = { id: 'fixture:x', at: [5, 5, 6], mount_normal: [1, 0, 0] };
const t = m.fixtureModelTransform(fixture, sconce);
// mount point lands on `at`
nearV(m.worldToLot(m.copyPoint(sconce, [0, 0.2, -0.1]).applyQuaternion(t.quaternion).add(t.position)), [5, 5, 6]);
// the mount direction points into the wall (-x in the lot)
nearV(m.worldToLot(m.copyDir(sconce, [0, 0, -1]).applyQuaternion(t.quaternion)).map(v => v * 0.3048), [-1, 0, 0]);
// up stays up on a wall mount
nearV(m.copyDir(sconce, [0, 1, 0]).applyQuaternion(t.quaternion).toArray(), [0, 1, 0]);
console.log('ok wall_sconce_backs_onto_wall');

// light_sources_split_share_and_aim
const sources = m.modelLightSources(fixture, sconce);
assert.deepEqual(sources.map(s => [s.id, s.shape]), [['fixture:x#bulb', 'point'], ['fixture:x#down', 'spot']]);
near(sources[0].share, 0.25); near(sources[1].share, 0.75);
// bulb: 0.15 m in front of the mount along +x, 0.1 m above it
nearV(sources[0].at, [5 + 0.15 / 0.3048, 5, 6 + 0.1 / 0.3048], 1e-5);
// spot aims straight down, 10 ft away
nearV(sources[1].aim, [sources[1].at[0], sources[1].at[1], sources[1].at[2] - 10], 1e-5);
assert.equal(sources[1].cone_deg, 60);
console.log('ok light_sources_split_share_and_aim');

// spin_about_normal: ceiling pendant turned 90 degrees keeps its mount on `at`
const pendant = { anchors: [{ id: 'mount', kind: 'mount', at: [0, 1, 0], dir: [0, 1, 0] },
  { id: 'arm', kind: 'light', at: [0.5, 0.5, 0], dir: [0, -1, 0] }] };
const hung = { id: 'fixture:p', at: [0, 0, 9], mount_normal: [0, 0, -1], rotation_deg: 90 };
const [arm] = m.modelLightSources(hung, pendant);
near(arm.at[2], 9 - 0.5 / 0.3048, 1e-5);
near(Math.hypot(arm.at[0], arm.at[1]), 0.5 / 0.3048, 1e-5);
const unturned = m.modelLightSources({ ...hung, rotation_deg: 0 }, pendant)[0];
near(unturned.at[0] * arm.at[0] + unturned.at[1] * arm.at[1], 0, 1e-5);
console.log('ok spin_about_normal');

// no_light_points_light_from_mount
assert.deepEqual(m.modelLightSources({ id: 'fixture:n', at: [1, 2, 3] }, {}),
  [{ id: 'fixture:n#mount', shape: 'point', ref: 'absolute', at: [1, 2, 3], share: 1 }]);
console.log('ok no_light_points_light_from_mount');

// wall default mount & hostedLampTransform share mountTransform with fixtureModelTransform
assert.deepEqual(m.DEFAULT_WALL_MOUNT.at, [0, 0, 0]);
assert.deepEqual(m.DEFAULT_WALL_MOUNT.dir, [0, 0, -1]);
assert.equal(m.mountOf({}, m.DEFAULT_WALL_MOUNT), m.DEFAULT_WALL_MOUNT);
assert.deepEqual(m.mountOf(sconce, m.DEFAULT_WALL_MOUNT), sconce.anchors[0]);
const bldg = { position: [10, 20], rotation: 90, walls: [{ id: 'w1', from: [0, 0], to: [10, 0], thickness: 0.5 }] };
nearV(m.hostSurfaceNormal(bldg, { wall: 'w1', side: 'left', at: 5, z: 6 }), [0, 1, 0]);
nearV(m.hostSurfaceNormal(bldg, { wall: 'w1', side: 'right', at: 5, z: 6 }), [0, -1, 0]);
nearV(m.hostSurfaceNormal(bldg, { ceiling: 'r1', u: 0.5, v: 0.5 }), [0, 0, -1]);
assert.equal(m.hostSurfaceNormal(bldg, { floor: 'r1', u: 0.5, v: 0.5 }), null);
assert.equal(m.hostedLampTransform(bldg, { object_kind: 'lamp', host: { floor: 'r1', u: 0.5, v: 0.5 } }, [5, 5, 0], sconce), null);
assert.equal(m.hostedLampTransform(bldg, { object_kind: 'furniture', host: { wall: 'w1', side: 'left', at: 5, z: 6 } }, [5, 0.25, 6], sconce), null);
const wLamp = m.hostedLampTransform(bldg, { object_kind: 'lamp', host: { wall: 'w1', side: 'left', at: 5, z: 6 }, rotation: 0 }, [5, 0.25, 6], sconce);
assert.ok(wLamp);
// Mount point lands on wall face [5, 0.25, 6]
nearV(m.worldToLot(m.copyPoint(sconce, [0, 0.2, -0.1]).applyQuaternion(wLamp.quaternion).add(wLamp.position)), [5, 0.25, 6]);
// Mount dir points into the wall (-y in plan -> +z in three)
nearV(m.copyDir(sconce, [0, 0, -1]).applyQuaternion(wLamp.quaternion).toArray(), [0, 0, 1]);
// Up stays up
nearV(m.copyDir(sconce, [0, 1, 0]).applyQuaternion(wLamp.quaternion).toArray(), [0, 1, 0]);
// No-mount wall default: -z faces into the wall (+z in three for left side of east-west wall)
const wDefault = m.hostedLampTransform(bldg, { object_kind: 'lamp', host: { wall: 'w1', side: 'left', at: 5, z: 6 }, rotation: 0 }, [5, 0.25, 6], {});
nearV(m.copyDir({}, [0, 0, -1]).applyQuaternion(wDefault.quaternion).toArray(), [0, 0, 1]);
nearV(m.copyDir({}, [0, 1, 0]).applyQuaternion(wDefault.quaternion).toArray(), [0, 1, 0]);
nearV(m.worldToLot(wDefault.position), [5, 0.25, 6]);
// With model bounds, default wall mount uses back centre [0, size[1]/2, -size[2]/2] in anchor frame
assert.deepEqual(m.defaultWallMount({ size: [0.2, 0.4, 0.2] }).at, [0, 0.2, -0.1]);
assert.deepEqual(m.mountOf({ size: [0.2, 0.4, 0.2] }, m.DEFAULT_WALL_MOUNT).at, [0, 0.2, -0.1]);
const wSized = m.hostedLampTransform(bldg, { object_kind: 'lamp', host: { wall: 'w1', side: 'left', at: 5, z: 6 }, rotation: 0 }, [5, 0.25, 6], { size: [0.2, 0.4, 0.2] });
nearV(m.worldToLot(m.copyPoint({ size: [0.2, 0.4, 0.2] }, [0, 0.2, -0.1]).applyQuaternion(wSized.quaternion).add(wSized.position)), [5, 0.25, 6]);
// No-mount ceiling default: bottom centre on ceiling, flipped upside down so model hangs below ceiling
const cDefault = m.hostedLampTransform(bldg, { object_kind: 'lamp', host: { ceiling: 'r1', u: 0.5, v: 0.5 }, rotation: 0 }, [5, 5, 9], {});
nearV(m.worldToLot(cDefault.position), [5, 5, 9]);
nearV(m.copyDir({}, [0, 1, 0]).applyQuaternion(cDefault.quaternion).toArray(), [0, -1, 0]);
console.log('ok hostedLampTransform_wall_ceiling_and_defaults');
bldg.fireplaces=[{id:'fire:0',host:{wall:'w1',side:'left'},at:5,depth_ft:2}];
for(const item of [{asset:'import-tv',host:{wall:'w1',side:'left',at:5,z:6}},
                   {asset:'box',host:{fireplace:'fire:0',at:0,z:6}}]) {
 const point=[5,2.25,6], frame={size:[1,2,.2]}, t=m.hostedLampTransform(bldg,item,point,frame);
 assert.ok(t,'wall imports and fireplace models use the shared mounted path');
 nearV(new THREE.Vector3(0,1,-.1).applyQuaternion(t.quaternion).add(t.position).toArray(),m.lotToWorld(point).toArray());
 nearV(new THREE.Vector3(0,0,1).applyQuaternion(t.quaternion).toArray(),[0,0,-1]);
}
console.log('ok fireplace_and_import_mount_back_plane');
{
 // copyBackMount: copy -Z back centre for every library turn; the copy-frame mount dir is always -Z.
 const raw={size:[.4,.8,1]};
 for(const turn of [0,90,180,270]){
  const frame={...raw,fix:{turn,height_m:1.6}},mount=m.copyBackMount(frame);
  nearV(m.copyDir(frame,mount.dir).toArray(),[0,0,-1]);
  const depth=(turn%180?.4:1)*2;
  nearV(m.copyPoint(frame,mount.at).toArray(),[0,.8,-depth/2]);
 }
 assert.equal(m.copyBackMount({}),m.DEFAULT_WALL_MOUNT);
}
console.log('ok copy_back_mount_follows_library_turn');
'''


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from services.twin_model_anchors import validate_anchors
    from services import twin_fixtures
    from copy import deepcopy
    from unittest.mock import patch
    table = [[0, 0, 0], [180, 0, 0], [-90, 0, 0], [90, 0, 0], [17, 41, 63],
             [-180, 720, 541], [89.999, -135, 33], [-77, 145, -91]]
    rotations = [validate_anchors([dict(id='a', kind='light', at=[0, 0, 0], rotation_deg=r)])[0] for r in table]
    shape_contracts = []
    common = dict(id='screen', kind='light', at=[0, .5, 0], rotation_deg=[17, 31, 63])
    for more in ({}, {'cone_deg': 40}, {'shape': 'point'}, {'shape': 'spot', 'cone_deg': 60},
                 {'shape': 'area', 'size': [.01, 5], 'glow_part': 'screen'},
                 {'shape': 'line', 'to': [1, 1, 1], 'width_in': 2},
                 {'shape': None}, {'shape': 'bad'}, {'shape': 'spot'}, {'shape': 'line'},
                 {'shape': 'area', 'size': [0, 1]}, {'shape': 'area', 'size': [1, 6]},
                 {'shape': 'area', 'size': [1, 1], 'glow_part': 'missing'}, {'share': None}):
        raw = {**common, **more}
        try:
            expected = validate_anchors([raw], [{'key': 'screen'}])[0]
            shape_contracts.append(dict(raw=raw, valid=True, expected=expected))
        except ValueError:
            shape_contracts.append(dict(raw=raw, valid=False))
    # Shared save-validation table includes direction magnitude and every JSON rotation type.
    orientation_cases = [{**common, 'rotation_deg': r} for r in
                         (None, [], [0, 0], [True, 0, 0], ['1', 0, 0], [0, None, 0], [720, -541, 180])]
    orientation_cases += [dict(id='a', kind='light', at=[0, 0, 0], dir=d)
                          for d in ([0, 0, 0], [1e-10, 0, 0], [1e-9, 0, 0], [1e-8, 0, 0], [1, 2, 3])]
    for raw in orientation_cases:
        try:
            expected = validate_anchors([raw])[0]
            shape_contracts.append(dict(raw=raw, valid=True, expected=expected))
        except ValueError:
            shape_contracts.append(dict(raw=raw, valid=False))
    samples = []
    for mount_dir in ([0, -1, 0], [0, 0, -1], [1, 2, 3]):
        for normal in ([0, 0, 1], [1, 0, 0], [0, 0, -1]):
            frame = {'anchors': validate_anchors([dict(id='mount', kind='mount', at=[.1, .2, .3], dir=mount_dir)]), 'fix': {'turn': 90}}
            fixture = dict(id='lamp', shape='model', model='demo', ref='absolute', at=[2, 3, 4], mount_normal=normal,
                           rotation_deg=23, anchor=dict(host=dict(kind='furniture', id='host'), local=[2, 3, 4]))
            model = dict(buildings=[], site=dict(furniture=[dict(id='host', asset='chair', at=[0, 0])]), light_fixtures={'light.demo': [fixture]})
            previous = deepcopy(model)
            model['site']['furniture'][0].update(rotation=30, pitch=40, roll=-20)
            with patch('services.twin_model_records.get', return_value=frame):
                twin_fixtures.follow_host_moves(previous, model)
            samples.append(dict(before=previous['light_fixtures']['light.demo'][0], after=fixture, frame=frame))
    sys.exit(run(DRIVER, {'rotations': rotations, 'hostedModels': samples, 'shapeContracts': shape_contracts}, prefix='.model_anchors_', timeout=60))
