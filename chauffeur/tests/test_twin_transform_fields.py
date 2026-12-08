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
    def test_legacy_hosted_tilt_moves_and_cleanup(self):
        from services import twin_model
        for collection, pid in [('items', 'transform-chair'), ('anchors', 'transform-anchor')]:
            source = house()
            b = source['buildings'][0]
            piece = next(p for p in b[collection] if p['id'] == pid)
            piece.update(host={'wall': 'front', 'at': 4, 'z': 2, 'side': 'left'}, pitch=20, roll=-12)
            source = twin_model.normalize(source)[0]
            target = {'building': b['id'], 'id': pid}
            other = next(w['id'] for w in b['walls'] if w['id'] != 'front')
            slide = {'op': 'move_hosted', **target, 'host': {**piece['host'], 'at': 4.25}}
            change_wall = {**slide, 'host': {**piece['host'], 'wall': other}}
            reset = {'op': 'set_object', **target, 'properties': {'pitch': 0, 'roll': 0}}
            moved, _ = twin_model_ops.apply(source, slide)
            with self.assertRaisesRegex(twin_model_ops.Refused, 'Choose a host surface.'):
                twin_model_ops.apply(source, {**slide, 'host': None})
            actual = next(p for p in moved['buildings'][0][collection] if p['id'] == pid)
            self.assertEqual((actual['host']['at'], actual['pitch'], actual['roll']), (4.25, 20, -12))
            with self.assertRaisesRegex(twin_model_ops.Refused, 'Clear pitch and roll before choosing a host surface.'):
                twin_model_ops.apply(source, change_wall)
            for field in ['pitch', 'roll']:
                partial, _ = twin_model_ops.apply(source, {**reset, 'properties': {field: 0}})
                self.assertEqual(next(p for p in partial['buildings'][0][collection] if p['id'] == pid).get(field, 0), 0)
                with self.assertRaisesRegex(twin_model_ops.Refused, 'Pitch and roll belong to free objects.'):
                    twin_model_ops.apply(source, {**reset, 'properties': {field: 1}})
            cleared, _ = twin_model_ops.apply(moved, reset)
            changed, _ = twin_model_ops.apply(cleared, change_wall)
            actual = next(p for p in changed['buildings'][0][collection] if p['id'] == pid)
            self.assertEqual(actual['host']['wall'], other)
            self.assertEqual((actual.get('pitch', 0), actual.get('roll', 0)), (0, 0))
            free = deepcopy(source)
            next(p for p in free['buildings'][0][collection] if p['id'] == pid).pop('host')
            with self.assertRaisesRegex(twin_model_ops.Refused, 'Clear pitch and roll before choosing a host surface.'):
                twin_model_ops.apply(free, slide)
            code, output = run_node(PRELUDE + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
const plan=input.plan,b=plan.buildings[0],piece=b[input.collection].find(p=>p.id===input.pid);
const ref={kind:input.collection==='items'?'item':'anchor',id:piece.id,building:b.id};
const before=structuredClone(plan),moved=applyLocal(plan,input.slide).plan;
assert.equal(applyLocal(plan,{...input.slide,host:null}),null,'explicit null host waits for server refusal');
assert.equal(moved.buildings[0][input.collection].find(p=>p.id===piece.id).host.at,4.25);
const gizmo=transformOperation(plan,ref,{move:[.25,0,0]});
assert.equal(gizmo.op,'move_hosted');assert.ok(applyLocal(plan,gizmo));
assert.throws(()=>applyLocal(plan,input.change_wall),/Clear pitch and roll before choosing a host surface\./);
for(const field of ['pitch','roll']) {
 assert.ok(applyLocal(plan,{...input.reset,properties:{[field]:0}}));
 assert.throws(()=>applyLocal(plan,{...input.reset,properties:{[field]:1}}),/Pitch and roll belong to free objects\./);
}
const cleared=applyLocal(moved,input.reset).plan;
assert.ok(applyLocal(cleared,input.change_wall));
delete piece.host;
assert.throws(()=>applyLocal(plan,input.slide),/Clear pitch and roll before choosing a host surface\./);
piece.host=before.buildings[0][input.collection].find(p=>p.id===piece.id).host;
assert.deepEqual(plan,before,'previews preserve input');
console.log('PASS legacy hosted tilt '+ref.kind);
""", {'root': ROOT.as_posix(), 'plan': twin_model_bridge.flatten(source), 'collection': collection,
      'pid': pid, 'slide': slide, 'change_wall': change_wall, 'reset': reset})
            self.assertEqual(code, 0, output)

    def test_legacy_tilt_surface_identity_and_coordinate_preview(self):
        from services import twin_model_hosts
        self.assertTrue(twin_model_hosts.same_host_surface({'yard_room': 'patio', 'at': [1, 2]}, {'yard_room': 'patio', 'at': [2, 3]}))
        self.assertFalse(twin_model_hosts.same_host_surface({'yard_room': 'patio'}, {'yard_room': 'lawn'}))
        cases = []
        for host, moved, other in [
            ({'wall': 'w', 'at': 4, 'z': 2, 'side': 'left'},
             {'wall': 'w', 'at': 5, 'z': 3, 'side': 'right'}, {'wall': 'w1', 'at': 4, 'z': 2, 'side': 'left'}),
            ({'floor': 'r', 'u': .5, 'v': .5}, {'floor': 'r', 'u': .6, 'v': .4}, {'floor': 'porch', 'u': .5, 'v': .5}),
            ({'ceiling': 'r', 'u': .5, 'v': .5}, {'ceiling': 'r', 'u': .6, 'v': .4}, {'floor': 'r', 'u': .5, 'v': .5}),
            ({'roof': 'gable', 'edge': 0, 'at': 4}, {'roof': 'gable', 'edge': 1, 'at': 5}, {'roof': 'hip', 'edge': 0, 'at': 4}),
            ({'ground': True, 'at': [2, 3]}, {'ground': True, 'at': [3, 4]}, {'floor': 'r', 'u': .5, 'v': .5}),
        ]:
            source = self.structure_model()
            b = source['buildings'][0]
            b['items'].append({'id': 'legacy', 'asset': 'chair', 'host': host, 'pitch': 20, 'roll': -12})
            target = {'building': b['id'], 'id': 'legacy'}
            op = {'op': 'move_hosted', **target, 'host': moved}
            answer, _ = twin_model_ops.apply(source, op)
            with self.assertRaisesRegex(twin_model_ops.Refused, 'Clear pitch and roll before choosing a host surface.'):
                twin_model_ops.apply(source, {**op, 'host': other})
            cases.append({'plan': twin_model_bridge.flatten(source), 'op': op, 'other': other,
                          'answer': twin_model_bridge.flatten(answer)})
        code, output = run_node(PRELUDE + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {sameHostSurface}=await import(file('static/twin/twin_hosts.js'));
const {transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
const {groupTransform,transformOperations}=await import(file('static/twin/editor/group_transform.js'));
assert.ok(sameHostSurface({yard_room:'patio',at:[1,2]},{yard_room:'patio',at:[2,3]}));
assert.ok(!sameHostSurface({yard_room:'patio'},{yard_room:'lawn'}));
for(const c of input.cases) {
 const piece=p=>p.buildings[0].items.find(p=>p.id==='legacy');
 const preview=applyLocal(c.plan,c.op).plan;
 assert.deepEqual(piece(preview).host,piece(c.answer).host);
 assert.equal(piece(preview).pitch,20);assert.equal(piece(preview).roll,-12);
 assert.throws(()=>applyLocal(c.plan,{...c.op,host:c.other}),/Clear pitch and roll before choosing a host surface\./);
 const offset={op:'move_hosted',building:'b',id:'legacy',offset:.25};
 assert.equal(piece(applyLocal(c.plan,offset).plan).offset,.25);
 if(piece(c.plan).host.wall) {
  const coordinate={...offset,at:4.25,z:3};
  const next=piece(applyLocal(c.plan,coordinate).plan);assert.equal(next.host.at,4.25);assert.equal(next.host.z,3);
 }
 if(piece(c.plan).host.floor) {
  const ref={kind:'item',id:'legacy',pieceId:'legacy',building:'b',buildingId:'b'};
  assert.ok(applyLocal(c.plan,transformOperation(c.plan,ref,{move:[1,0,0]})));
  assert.throws(()=>transformOperation(c.plan,ref,{move:[0,-14,0]}),/Clear pitch and roll before choosing a host surface\./);
  assert.throws(()=>transformOperations(groupTransform(c.plan,[ref],'move'),{by:[0,-14]}),/Clear pitch and roll before choosing a host surface\./);
 }
}
console.log('PASS wall/floor/ceiling/roof/ground identity, offsets and gizmo/group refusals');
""", {'root': ROOT.as_posix(), 'cases': cases})
        self.assertEqual(code, 0, output)

    def test_opening_hosted_anchor_preview_uses_opening_wall_level(self):
        code, output = run_node(PRELUDE + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const plan={buildings:[{id:'b',levels:[{id:'lower'},{id:'upper'}],rooms:[],roofs:[],items:[],
 walls:[{id:'upper-wall',level:'upper'}],openings:[{id:'window',wall:'upper-wall'}],
 anchors:[{id:'anchor',host:{opening:'window'},offset:0}]}],site:{}};
const before=structuredClone(plan);
const preview=applyLocal(plan,{op:'move_hosted',building:'b',id:'anchor',offset:.25});
assert.equal(preview.level,'upper','opening host resolves through its wall, not first level');
assert.equal(preview.plan.buildings[0].anchors[0].offset,.25);
assert.deepEqual(preview.plan.buildings[0].anchors[0].host,{opening:'window'});
assert.deepEqual(preview.touched,{anchors:['anchor']});
assert.deepEqual(plan,before,'preview preserves input');
console.log('PASS opening-hosted anchor level');
""", {'root': ROOT.as_posix()})
        self.assertEqual(code, 0, output)

    def test_linked_hosted_anchor_can_only_clear_tilt(self):
        source = house()
        b = source['buildings'][0]
        anchor = next(p for p in b['anchors'] if p['id'] == 'transform-anchor')
        anchor.update(device='sensor.motion', pitch=20, roll=-12)
        op = {'op': 'set_object', 'building': b['id'], 'id': anchor['id'], 'properties': {'pitch': 0, 'roll': 0}}
        answer, _ = twin_model_ops.apply(source, op)
        actual = next(p for p in answer['buildings'][0]['anchors'] if p['id'] == anchor['id'])
        self.assertEqual((actual['pitch'], actual['roll'], actual['device']), (0, 0, 'sensor.motion'))
        for properties in [{'pitch': 1}, {'roll': -1}, {'pitch': 0, 'mirror_x': True}]:
            with self.assertRaises(twin_model_ops.Refused):
                twin_model_ops.apply(source, {**op, 'properties': properties})
        code, output = run_node(PRELUDE + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const piece=applyLocal(input.plan,input.op).plan.buildings[0].anchors.find(p=>p.id===input.op.id);
assert.equal(piece.pitch,0);assert.equal(piece.roll,0);assert.equal(piece.device,'sensor.motion');
console.log('PASS linked anchor cleanup');
""", {'root': ROOT.as_posix(), 'plan': twin_model_bridge.flatten(source), 'op': op})
        self.assertEqual(code, 0, output)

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
