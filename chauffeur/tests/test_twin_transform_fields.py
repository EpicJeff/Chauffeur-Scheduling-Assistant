"""Placed-transform fields through production server operations, with temp data."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_transform_fields_')
os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services import twin_fixtures, twin_model_bridge, twin_model_ops, twin_plan
from twin_editor_dom import PRELUDE, run_node


def house():
    flat = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    model = twin_model_bridge.assemble(twin_plan.normalize(flat)[0])[0]
    b = model['buildings'][0]
    host = {'floor': b['rooms'][0]['id'], 'u': .5, 'v': .5}
    b['items'].append({'id': 'transform-chair', 'asset': 'chair', 'host': host})
    b['anchors'].append({'id': 'transform-anchor', 'kind': 'switch', 'device': None, 'host': host})
    model['site'].update(planting=[{'id': 'transform-tree', 'kind': 'tree', 'at': [1, 2]}],
                         furniture=[{'id': 'transform-bench', 'at': [3, 4]}],
                         beds=[{'id': 'transform-bed', 'polygon': [[1, 1], [3, 1], [3, 3], [1, 3]]}])
    return model


class TransformFields(unittest.TestCase):
    def structure_model(self):
        from test_twin_transform_caps_js import STRUCTURE_COMMON
        from services import twin_model
        code, output = run_node(PRELUDE + STRUCTURE_COMMON + "console.log(JSON.stringify(structure));", {'root': ROOT.as_posix()})
        self.assertEqual(code, 0, output)
        return twin_model.normalize(json.loads(output))[0]

    def test_roof_hosted_wall_and_room_moves_wait_for_server(self):
        source = self.structure_model()
        b = source['buildings'][0]
        b['roofs'] = b['roofs'][:1]
        for edge, wall in zip(b['roofs'][0]['edges'], ['w', 'w1', 'w2', 'w3']):
            edge.update(wall=wall, wall_offset=0)
        b['items'].append({'id': 'roof-chair', 'asset': 'chair', 'host': {'roof': 'gable', 'edge': 0, 'at': 4, 'z': 1}})
        code, output = run_node(PRELUDE + r"""
const {transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
console.log(JSON.stringify([['wall','w',[0,-1,0]],['room','r',[1,0,0]]].map(([kind,id,move])=>{
 const operation=transformOperation(input.plan,{kind,id,building:'b'},{move});
 assert.ok(operation);assert.equal(applyLocal(input.plan,operation),null,'roof hosts defer preview');return operation;
})));
""", {'root': ROOT.as_posix(), 'plan': twin_model_bridge.flatten(source)})
        self.assertEqual(code, 0, output)
        for operation in json.loads(output):
            with self.subTest(op=operation['op']):
                changed, _ = twin_model_ops.apply(source, operation)
                self.assertNotEqual(changed, source)

    def test_properties_plate_render_parity_and_actor(self):
        for rid in ['gable', 'corner']:
            with self.subTest(roof=rid):
                source = self.structure_model()
                b = source['buildings'][0]
                roof = next(r for r in b['roofs'] if r['id'] == rid)
                roof.update(state='settled', src={'sheet': 'fixture', 'page': 1, 'step': 'draft'}, block=[0, 0, 20, 20])
                b['roofs'] = [roof]
                b['openings'] = [o for o in b['openings'] if not o.get('gable')]
                operation = dict(op='set', building='b', id=rid, field='plate', value=10)
                answer, _ = twin_model_ops.apply(source, operation)
                code, output = run_node(PRELUDE + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {planRenderKey}=await import(file('static/twin/scene_parity.js'));
const before=JSON.stringify(input.plan),local=applyLocal(input.plan,input.operation);
assert.ok(local);assert.equal(planRenderKey(local.plan),planRenderKey(input.answer),'Properties plate render parity');
const sections=local.plan.buildings[0].roof.sections;
assert.deepEqual(local.touched.roofs,sections.map(s=>s.id));assert.equal(local.level,'L');
assert.ok(sections.every(s=>s.src.person));
assert.equal(applyLocal(input.plan,{...input.operation,value:9}),null,'unchanged plate');
assert.equal(applyLocal(input.plan,{...input.operation,value:NaN}),null,'nonfinite plate');
assert.equal(JSON.stringify(input.plan),before,'input preserved');
console.log('PASS Properties plate '+input.operation.id);
""", {'root': ROOT.as_posix(), 'plan': twin_model_bridge.flatten(source), 'answer': twin_model_bridge.flatten(answer), 'operation': operation})
                self.assertEqual(code, 0, output)
                automatic, _ = twin_model_ops.apply(source, operation, actor='auto')
                self.assertFalse(automatic['buildings'][0]['roofs'][0].get('src', {}).get('person'))
                for value in [0, -1, 100001, True, float('nan'), float('inf')]:
                    with self.assertRaises(twin_model_ops.Refused):
                        twin_model_ops.apply(source, {**operation, 'value': value})

    def test_auto_foundation_gizmo_lift_server_round_trip(self):
        source = self.structure_model()
        source['buildings'][0]['foundation'] = dict(mode='auto', offset_ft=2, thickness_ft=1)
        code, output = run_node(PRELUDE + r"""
const {transformOperation,transformCaps}=await import(file('static/twin/editor/transform_caps.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const ref={kind:'building',id:'b'},operation=transformOperation(input.plan,ref,{move:[0,0,3]});
assert.equal(operation.op,'set_foundation');const preview=applyLocal(input.plan,operation).plan;
assert.equal(transformCaps(preview,ref).frame.origin[2]-transformCaps(input.plan,ref).frame.origin[2],3);
console.log(JSON.stringify({operation,preview}));
""", {'root': ROOT.as_posix(), 'plan': twin_model_bridge.flatten(source)})
        self.assertEqual(code, 0, output)
        case = json.loads(output)
        answer, _ = twin_model_ops.apply(source, case['operation'])
        self.assertEqual(answer['buildings'][0]['foundation'], case['preview']['buildings'][0]['foundation'])
        self.assertEqual(answer['buildings'][0]['foundation']['offset_ft'], 5)
        self.assertEqual(answer['buildings'][0]['base'], source['buildings'][0]['base'])

    def test_structure_operations_round_trip_and_preview(self):
        from test_twin_transform_caps_js import STRUCTURE_COMMON
        code, output = run_node(PRELUDE + STRUCTURE_COMMON + "console.log(JSON.stringify(structure));", {'root': ROOT.as_posix()})
        self.assertEqual(code, 0, output)
        from services import twin_model
        source = twin_model.normalize(json.loads(output))[0]
        code, output = run_node(PRELUDE + r"""
const {transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const cases=[['building','b',{move:[1,2,1]}],['building','b',{rotate:{axis:'z',deg:20}}],
 ['room','r',{move:[1,1,1]}],['room','porch',{move:[0,-1,1]}],['wall','w',{move:[9,-1,0]}],
 ['opening','door',{move:[1,4,1]}],['opening','window',{scale:{axis:'x',factor:1.2}}],
 ['opening','gable-window',{move:[4,1,1]}],
 ...['gable','hip','shed','flat','corner'].map(id=>['roof',id,{move:[1,2,1]}]),
 ['porch_post','post:porch:0',{move:[1,0,0]}],['porch_stair','pstair:porch:0',{move:[1,0,0]}],
 ['stair','stair',{move:[1,1,0]}],['stair','stair',{rotate:{axis:'z',deg:90}}]];
console.log(JSON.stringify(cases.map(([kind,id,delta])=>{
 const operation=transformOperation(input.plan,{kind,id,building:'b'},delta);
 const preview=applyLocal(input.plan,operation);assert.ok(preview,kind+id);
 return {kind,id,operation,preview:preview.plan};
})));
""", {'root': ROOT.as_posix(), 'plan': twin_model_bridge.flatten(source)})
        self.assertEqual(code, 0, output)
        before = deepcopy(source)
        for case in json.loads(output):
            with self.subTest(kind=case['kind'], id=case['id']):
                changed, _ = twin_model_ops.apply(source, case['operation'])
                expected = case['preview']['buildings'][0]
                actual = twin_model_bridge.flatten(changed)['buildings'][0]
                kind, pid = case['kind'], case['id']
                if kind == 'building':
                    for field in ['base', 'position', 'rotation']:
                        self.assertEqual(actual[field], expected[field])
                elif kind in ('porch_post', 'porch_stair'):
                    detail = next(p for p in changed['buildings'][0]['porches_detail'] if p['id'] == 'porch')
                    preview = next(p for p in expected['porches_detail'] if p['id'] == 'porch')
                    field = 'columns' if kind == 'porch_post' else 'stairs'
                    self.assertEqual(detail[field][0]['at'], preview[field][0]['at'])
                else:
                    field = {'room':'rooms','wall':'walls','opening':'openings','roof':'roofs','stair':'stairs'}[kind]
                    rows = changed['buildings'][0][field] if kind == 'roof' else actual[field]
                    a = next(p for p in rows if p['id'] == pid)
                    e = next(p for p in expected[field] if p['id'] == pid)
                    keys = {'room':['polygon','floor_offset_ft'],'wall':['from','to'],
                            'opening':['at','width','sill','head'],'roof':['area','plate','edges'],
                            'stair':['from','to','rise_to']}[kind]
                    for key in keys:
                        self.assertEqual(a[key], e[key], (kind, pid, key))
                self.assertEqual(source, before)

    def test_emitted_effect_operations_round_trip(self):
        source = house()
        fixtures = [
            {'id': 'effect:00000000-0000-4000-8000-000000000006', 'type': 'fire',
             'shape': 'point', 'ref': 'absolute', 'at': [12, 12, 0]},
            {'id': 'effect:00000000-0000-4000-8000-000000000007', 'type': 'fire',
             'shape': 'line', 'ref': 'absolute', 'path': [[0, 0, 2], [10, 0, 2]]},
        ]
        for fixture in fixtures:
            source, _ = twin_model_ops.apply(source, {'op': 'add_effect_fixture', 'fixture': fixture})
        unchanged = source
        before = deepcopy(source)
        code, output = run_node(PRELUDE + r"""
const {transformOperation} = await import(file('static/twin/editor/transform_caps.js'));
const [point, line] = input.plan.effect_fixtures;
console.log(JSON.stringify([
  transformOperation(input.plan, {kind:'effect_fixture',id:point.id}, {move:[1,2,3]}),
  transformOperation(input.plan, {kind:'effect_fixture',id:line.id}, {rotate:{axis:'z',deg:90}}),
]));
""", {'root': ROOT.as_posix(), 'plan': source})
        self.assertEqual(code, 0, output)
        ops = json.loads(output)
        for op in ops:
            self.assertEqual(op['op'], 'update_effect_fixture')
            self.assertNotIn('rotation_deg', op['change'])
            source, _ = twin_model_ops.apply(source, op)
        point, line = source['effect_fixtures']
        self.assertEqual(point['at'], [13, 14, 3])
        for actual, expected in zip(line['path'], [[5, -5, 2], [5, 5, 2]]):
            for a, e in zip(actual, expected):
                self.assertAlmostEqual(a, e)
        self.assertEqual(unchanged, before)

    def test_missing_singleton_site_shape_refuses(self):
        for name in ['fence', 'pool', 'fire_pit']:
            for target in [{'id': 'deleted'}, {'index': 0}]:
                with self.subTest(name=name, target=target):
                    source = house()
                    source['site'][name] = None
                    before = deepcopy(source)
                    with self.assertRaisesRegex(twin_model_ops.Refused, 'That site item is missing\\.'):
                        twin_model_ops.apply(source, {'op': 'set_object', 'list': name, **target,
                                                      'properties': {'elevation': 2}})
                    self.assertEqual(source, before)

    def test_model_scale_through_add_update_and_validation(self):
        source = house()
        fixture = {'id': 'fixture:00000000-0000-4000-8000-000000000003', 'shape': 'model',
                   'model': 'lamp_a', 'ref': 'absolute', 'at': [3, 3, 6], 'scale': .05}
        added, _ = twin_model_ops.apply(source, {'op': 'add_light_fixture', 'entity_id': 'light.test', 'fixture': fixture})
        self.assertEqual(added['light_fixtures']['light.test'][0]['scale'], .05)
        op = {'op': 'update_light_fixture', 'entity_id': 'light.test', 'id': fixture['id'], 'change': {'scale': 20}}
        changed, _ = twin_model_ops.apply(added, op)
        self.assertEqual(changed['light_fixtures']['light.test'][0]['scale'], 20)
        self.assertEqual(added['light_fixtures']['light.test'][0]['scale'], .05)
        for value in [.049, 20.01, True, '2', float('nan'), float('inf')]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                twin_fixtures.validate({**fixture, 'scale': value})
        for value in [.049, 20.01]:
            with self.subTest(value=value), self.assertRaises(twin_model_ops.Refused):
                twin_model_ops.apply(added, {**op, 'change': {'scale': value}})

    def test_object_elevation_and_axes_on_all_object_placements(self):
        source = house()
        b = source['buildings'][0]
        targets = [({'building': b['id'], 'id': 'transform-chair'}, 'items'),
                   ({'building': b['id'], 'id': 'transform-anchor'}, 'anchors'),
                   ({'list': 'planting', 'id': 'transform-tree'}, 'planting'),
                   ({'list': 'furniture', 'index': 0}, 'furniture')]
        for target, collection in targets:
            def piece(m):
                rows = m['site'][collection] if 'list' in target else m['buildings'][0][collection]
                return next(p for p in rows if p['id'] == target['id']) if 'id' in target else rows[target['index']]
            for axes in [[.05, 2, 20], [20, .05, 1]]:
                properties = {'elevation': 3.5, 'scale_axes': axes}
                changed, _ = twin_model_ops.apply(source, {'op': 'set_object', **target, 'properties': properties})
                self.assertEqual(piece(changed)['elevation'], 3.5)
                self.assertEqual(piece(changed)['scale_axes'], axes)
                self.assertNotIn('scale_axes', piece(source))
                flat = twin_model_bridge.flatten(changed)
                self.assertEqual(piece(flat)['scale_axes'], axes)
            for properties in [{'elevation': float('inf')}, {'elevation': 1001}, {'scale_axes': [.049, 1, 1]},
                               {'scale_axes': [1, 20.01, 1]}, {'scale_axes': [1, True, 1]}, {'scale_axes': [1, 1]}]:
                before = deepcopy(source)
                with self.subTest(target=target, properties=properties), self.assertRaises(twin_model_ops.Refused):
                    twin_model_ops.apply(source, {'op': 'set_object', **target, 'properties': properties})
                self.assertEqual(source, before)

    def test_yard_shape_elevation_uses_existing_shape_validation(self):
        source = house()
        changed, _ = twin_model_ops.apply(source, {'op': 'set_object', 'list': 'beds', 'id': 'transform-bed',
                                                  'properties': {'elevation': 2}})
        self.assertEqual(changed['site']['beds'][0]['elevation'], 2)
        self.assertNotIn('elevation', source['site']['beds'][0])
        with self.assertRaises(twin_model_ops.Refused):
            twin_model_ops.apply(source, {'op': 'set_object', 'list': 'beds', 'id': 'transform-bed',
                                          'properties': {'scale_axes': [1, 2, 1]}})

    def test_linked_anchor_pose_keeps_its_device(self):
        source = house()
        b = source['buildings'][0]
        b['anchors'][-1]['device'] = 'sensor.motion'
        target = {'op': 'set_object', 'building': b['id'], 'id': 'transform-anchor'}
        changed, _ = twin_model_ops.apply(source, {**target, 'properties': {'elevation': 2, 'rotation': 90}})
        anchor = next(p for p in changed['buildings'][0]['anchors'] if p['id'] == 'transform-anchor')
        self.assertEqual(anchor['device'], 'sensor.motion')
        self.assertEqual((anchor['elevation'], anchor['rotation']), (2, 90))
        with self.assertRaises(twin_model_ops.Refused):
            twin_model_ops.apply(source, {**target, 'properties': {'mirror_x': True}})


if __name__ == '__main__':
    unittest.main()
