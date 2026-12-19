"""Room-fireplace item hosts: coordinates, validation, following and edit parity."""
import copy
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_fireplace_items_')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from test_twin_room_fireplaces_ops import house, command
from services import twin_model, twin_model_hosts as hosts, twin_model_ops as ops, twin_model_bridge as bridge
from twin_live_node_rig import run


class FireplaceItems(unittest.TestCase):
    def model(self):
        model, _ = ops.apply(house(), command('add', wall='east', at=8, depth_ft=2))
        model, _ = ops.apply(model, command('add', wall='west', at=8, width_ft=3))
        b = model['buildings'][0]
        b['items'] = [dict(id=f'item:{i}', asset='box', rotation=0, scale=1, src={'person': True},
                           host=dict(fireplace=f'fire:{i}', at=1, z=6), offset=.5)
                      for i in range(2)]
        return model

    def test_points_and_follow_in_both_mirrors(self):
        model = self.model(); b = model['buildings'][0]; cases = []
        host = b['items'][0]['host']
        for placement, side, expected in [('breast', 'left', [17.25, 9, 9]),
                                           ('flush', 'left', [19.25, 9, 9]),
                                           ('flush', 'right', [20.75, 9, 9]),
                                           ('breast', 'right', [22.75, 9, 9])]:
            b['fireplaces'][0].update(placement=placement, host=dict(wall='east', side=side))
            self.assertEqual(hosts.world_point(b, host, .5), expected)
            cases.append(dict(building=bridge.flatten(model)['buildings'][0], host=copy.deepcopy(host), expected=expected))
        b['fireplaces'][0].update(placement='breast', host=dict(wall='east', side='left'))
        before = hosts.snapshot(b)
        b['fireplaces'][0].update(at=10, host=dict(wall='south', side='left'), depth_ft=3)
        hosts.follow(b, before)
        self.assertNotEqual(b['items'][0].get('state'), 'ghost')
        self.assertEqual(host, dict(fireplace='fire:0', at=1, z=6))
        self.assertEqual(hosts.world_point(b, host, .5), [11, 3.75, 9])
        cases.append(dict(building=bridge.flatten(model)['buildings'][0], host=host, expected=[11, 3.75, 9]))
        self.assertEqual(run(r"""
const {hostPoint,sameHostSurface}=await import(file('static/twin/twin_hosts.js'));
for(const c of config.cases)assert.deepEqual(hostPoint(c.building,c.host,.5),c.expected);
assert.ok(sameHostSurface({fireplace:'fire:0',at:0,z:1},{fireplace:'fire:0',at:2,z:4}));
assert.ok(!sameHostSurface({fireplace:'fire:0'},{fireplace:'fire:1'}));
""", dict(cases=cases)), 0)

    def test_reversed_merge_keeps_hung_item_world_position(self):
        model = house(); b = model['buildings'][0]
        b['joints'].append(dict(id='split', level='ground', at=[20,8]))
        wall = next(w for w in b['walls'] if w['id'] == 'east')
        wall['joints'] = ['j1','split']
        b['walls'].append(dict(wall,id='east~1',joints=['j2','split']))
        model,_ = ops.apply(model,command('add',wall='east~1',side='right',at=4,width_ft=3))
        b = model['buildings'][0]
        b['items'] = [dict(id='hung',asset='box',host=dict(fireplace='fire:0',at=1,z=6),offset=.5),
                      dict(id='unrelated',asset='box',host=dict(wall='west',side='left',at=5,z=4))]
        before = hosts.world_point(b,b['items'][0]['host'],.5)
        operation = dict(op='delete',building='demo',id='split')
        after,_ = ops.apply(model,operation); ab = after['buildings'][0]
        self.assertEqual(ab['items'][0]['host']['at'],-1)
        self.assertEqual(ab['items'][1]['host'],b['items'][1]['host'])
        self.assertEqual(hosts.world_point(ab,ab['items'][0]['host'],.5),before)
        self.assertEqual(run(r"""
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
// Joint deletion has no local mirror: the queue always takes the server path.
assert.equal(applyLocal(config.before,config.op),null);
for(const p of [config.before,config.after]){const b=p.buildings[0];assert.deepEqual(hostPoint(b,b.items[0].host,.5),config.point);}
""",dict(before=bridge.flatten(model),after=bridge.flatten(after),op=operation,point=before)),0)

    def test_null_host_cascade_and_wall_preview(self):
        from services import twin_room_fireplaces
        model=self.model(); b=model['buildings'][0]
        b['items'].append(dict(id='unhosted',host=None))
        twin_room_fireplaces.apply_op(model,command('delete',fireplace='fire:0'))
        self.assertEqual([i['id'] for i in b['items']],['item:1','unhosted'])
        self.assertEqual(run(r"""
const {piecesOnMovedJoints,moveGesture,movePreview}=await import(file('static/twin/editor/local_ops.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const b=config.plan.buildings[0],wall=b.walls.find(w=>w.id==='east');
const touched=piecesOnMovedJoints(b,wall.joints);
assert.ok(touched.fireplaces.includes('fire:0'));assert.ok(touched.items.includes('item:0'));
assert.ok(!touched.items.includes('item:1'),'unmoved fireplace child stays outside preview');
const gesture=moveGesture(config.plan,{kind:'wall',id:'east',building:b.id});
const next=movePreview(config.plan,gesture,[-1,0]),nb=next.buildings[0],item=nb.items.find(i=>i.id==='item:0');
assert.deepEqual(item.position,hostPoint(nb,item.host,item.offset));
assert.notDeepEqual(item.position,hostPoint(b,b.items[0].host,b.items[0].offset));
""",dict(plan=bridge.flatten(self.model()))),0)

    def test_validation(self):
        b = self.model()['buildings'][0]; valid = dict(fireplace='fire:0', at=0, z=6)
        self.assertIsNone(twin_model._host_error(valid, b))
        self.assertTrue(hosts.same_host_surface(valid, dict(valid, at=2)))
        for patch in [dict(fireplace='missing'), dict(at=math.inf), dict(z=math.nan), dict(at=True)]:
            self.assertIsNotNone(twin_model._host_error(dict(valid, **patch), b))
        b['fireplaces'][0]['state'] = 'ghost'
        self.assertIsNotNone(twin_model._host_error(valid, b))

    def test_items_only_and_one_step_history(self):
        model = self.model()
        for operation in [dict(op='add_anchor',building='demo',kind='sensor',host=dict(fireplace='fire:0',at=0,z=6)),
                          dict(op='place_device',building='demo',device='test',host=dict(fireplace='fire:0',at=0,z=6))]:
            with self.assertRaises(ops.Refused):
                ops.apply(model,operation)
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store
        for operation in [command('delete',fireplace='fire:0'), dict(op='delete',building='demo',id='fire:0')]:
            with MemoryHouse(model,persist=True):
                prior=twin_store.current_id(); before=copy.deepcopy(twin_store.current_model())
                response=TestClient(main.app).post('/api/house/editor/op',headers=_people()['parent'],
                    json={'op':operation})
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual([i['id'] for i in twin_store.current_model()['buildings'][0]['items']],['item:1'])
                twin_store.revert(prior)
                self.assertEqual(twin_store.current_model(),before)

    def test_bake_marker_and_clipboard(self):
        plan=bridge.flatten(self.model())
        self.assertEqual(run(r"""
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const {createClipboard}=await import(file('static/twin/editor/clipboard.js'));
const {createSelection}=await import(file('static/twin/editor/selection.js'));
const {deleteOperations,hosted}=await import(file('static/twin/editor/group_transform.js'));
const plan=config.plan, b=plan.buildings[0], marker='+fireplace-items-1';
const stamp=()=>keyInputs({plan}).generator;
assert.ok(stamp().includes(marker));
const original=structuredClone(b.items);b.items.forEach(i=>i.state='ghost');assert.ok(!stamp().includes(marker));
b.items=original;const selection=createSelection(), batches=[];
const ref={kind:'item',pieceId:b.items[0].id,buildingId:b.id};selection.set([ref]);
const clipboard=createClipboard({getPlan:()=>plan,selection,applyBatch:async ops=>batches.push(ops)});
assert.ok(clipboard.copy().ok);assert.ok((await clipboard.paste()).ok);
assert.equal(batches.at(-1)[0].host.fireplace,'fire:0');
assert.ok((await clipboard.duplicate([ref])).ok);assert.equal(batches.at(-1)[0].host.fireplace,'fire:0');
const moved=hosted({building:b,piece:b.items[0]},[17.25,10]);assert.equal(moved.fireplace,'fire:0');assert.equal(moved.at,2);
const deletes=deleteOperations(plan,[{kind:'room_fireplace',pieceId:'fire:0',buildingId:b.id},ref]);
assert.equal(deletes[0].op,'delete');assert.equal(deletes[1].op,'delete_fireplace');
""", dict(plan=plan)),0)

    def test_add_items_and_selected_child_delete_batch(self):
        model=self.model()
        asset='import-'+'a'*32
        for host in [dict(fireplace='fire:0',at=1,z=6),dict(wall='east',side='left',at=8,z=6)]:
            with patch('services.twin_imports.get',return_value={'id':asset,'kind':'decor'}):
                after,_=ops.apply(model,dict(op='add_item',building='demo',asset=asset,object_kind='decor',host=host))
            self.assertEqual(after['buildings'][0]['items'][-1]['host'],host)
            self.assertEqual(after['buildings'][0]['items'][-1]['object_kind'],'decor')
        deleted,_=ops.apply(model,dict(op='batch',ops=[dict(op='delete',building='demo',id='item:0'),command('delete',fireplace='fire:0')]))
        self.assertEqual([i['id'] for i in deleted['buildings'][0]['items']],['item:1'])

    def test_delete_and_move_edit_parity(self):
        model = self.model(); cases = []
        for operation in [dict(op='delete',building='demo',id='fire:0'),
                          command('delete', fireplace='fire:0'),
                          command('update', fireplace='fire:0', at=5, host=dict(wall='south', side='left')),
                          command('update', fireplace='fire:0', at=8, host=dict(wall='middle', side='right'), depth_ft=3),
                          dict(op='move_hosted', building='demo', id='item:0', host=dict(wall='east',side='left',at=6,z=5)),
                          dict(op='move_hosted', building='demo', id='item:0', host=dict(fireplace='fire:1',at=-1,z=4))]:
            saved = copy.deepcopy(model)
            after, _ = ops.apply(model, operation)
            self.assertEqual(model, saved, 'undo source remains intact')
            if operation['op'] in ('delete','delete_fireplace'):
                self.assertEqual([i['id'] for i in after['buildings'][0]['items']], ['item:1'])
            else:
                self.assertNotEqual(after['buildings'][0]['items'][0].get('state'), 'ghost')
            cases.append(dict(plan=bridge.flatten(model), op=operation, expected=bridge.flatten(after)['buildings'][0],
                              points=[hosts.world_point(after['buildings'][0],i['host'],i['offset']) for i in after['buildings'][0]['items']]))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
for(const c of config.cases){const saved=structuredClone(c.plan),r=applyLocal(c.plan,c.op);assert.ok(r);
 assert.deepEqual(c.plan,saved);assert.deepEqual(r.plan.buildings[0].items,c.expected.items);
 assert.deepEqual(r.plan.buildings[0].fireplaces,c.expected.fireplaces);
 assert.deepEqual(r.plan.buildings[0].items.map(i=>hostPoint(r.plan.buildings[0],i.host,i.offset)),c.points);}
""", dict(cases=cases)), 0)


if __name__ == '__main__':
    unittest.main()
