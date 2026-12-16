"""Exercise room fireplace edits through the server and local-preview entry points."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_room_fireplaces_')
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_twin_room_fireplaces_contract import building, fp
from services import twin_model, twin_model_ops as ops, twin_model_bridge as bridge
from twin_live_node_rig import run


def house():
    return twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[building()]))[0]


def command(kind, **fields):
    return dict(op=kind+'_fireplace',building='demo',**fields)


class RoomFireplaces(unittest.TestCase):
    def test_ops_and_local_parity(self):
        model = house(); cases = []
        for op in [command('add',wall='east'),
                   command('update',fireplace='fire:0',placement='flush',mantel={},fire={'on':True}),
                   command('update',fireplace='fire:0',host={'wall':'middle','side':'right'},placement='breast',at=8),
                   command('update',fireplace='fire:0',materials={'upper':{'id':'siding'}}),
                   command('delete',fireplace='fire:0')]:
            saved = copy.deepcopy(model); after, _ = ops.apply(model,op)
            self.assertEqual(model,saved)
            cases.append(dict(plan=bridge.flatten(model),op=op,expected=after['buildings'][0]['fireplaces']))
            model = after
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const saved=structuredClone(c.plan),r=applyLocal(c.plan,c.op);assert.ok(r,JSON.stringify(c.op));assert.deepEqual(c.plan,saved);assert.deepEqual(r.plan.buildings[0].fireplaces,c.expected);}
""",dict(cases=cases)),0)

    def test_refusals_and_models(self):
        for fields, words in [(dict(wall='absent'),'Choose a wall'),(dict(wall='east',side='right'),'inside a room'),
                              (dict(wall='middle',placement='flush'),'outside wall'),(dict(wall='east',at=0),'does not fit'),
                              (dict(wall='east',width_ft=13),'width'),(dict(wall='east',model='missing'),'no fire point')]:
            model=house(); saved=copy.deepcopy(model)
            with self.subTest(fields=fields), patch('services.twin_model_records.get',side_effect=KeyError), self.assertRaisesRegex(ops.Refused,words):
                ops.apply(model,command('add',**fields))
            self.assertEqual(model,saved)
        with patch('services.twin_model_records.get',return_value={'kind':'firebox'}):
            model,_=ops.apply(house(),command('add',wall='east',model='demo'))
        self.assertEqual(model['buildings'][0]['fireplaces'][0]['model'],'demo')
        model,_=ops.apply(house(),command('add',wall='east',at=8))
        for op in [command('add',wall='east',at=8),command('update',fireplace='fire:0',at=1)]:
            with self.assertRaises(ops.Refused): ops.apply(model,op)

    def test_normalize_ghost_recovery_and_wall_delete(self):
        model,_=ops.apply(house(),command('add',wall='east',at=8))
        wall=next(w for w in model['buildings'][0]['walls'] if w['id']=='east'); joint=next(j for j in model['buildings'][0]['joints'] if j['id']==wall['joints'][1])
        old=copy.deepcopy(joint['at']); joint['at']=[20,4]
        normalized,_=twin_model.normalize(model)
        self.assertEqual(normalized['buildings'][0]['fireplaces'][0]['state'],'ghost')
        joint['at']=old
        # Restore the ghost record to prove normalization owns recovery.
        model['buildings'][0]['fireplaces']=normalized['buildings'][0]['fireplaces']
        normalized,_=twin_model.normalize(model)
        self.assertEqual(normalized['buildings'][0]['fireplaces'][0]['state'],'settled')
        self.assertNotIn('why',normalized['buildings'][0]['fireplaces'][0])
        normalized['buildings'][0]['openings']=[dict(id='window',wall='east',at=3,width=2,sill=1,head=3,kind='window')]
        after,_=ops.apply(normalized,dict(op='delete',building='demo',id='east'))
        fire=after['buildings'][0]['fireplaces'][0]
        self.assertEqual(fire['state'],'ghost'); self.assertIn('wall',fire['why'])
        self.assertEqual(after['buildings'][0]['openings'][0]['state'],'ghost')

    def test_cap_ids_and_batch(self):
        model=house(); model['buildings'][0]['fireplaces']=[dict(fp(),id=f'fire:{i}') for i in range(40)]
        with self.assertRaisesRegex(ops.Refused,'40'): ops.apply(model,command('add',wall='east'))
        model,_=ops.apply(house(),dict(op='batch',ops=[command('add',wall='east',at=5,width_ft=3),
                            command('update',fireplace='fire:0',fire={'on':True}),command('add',wall='east',at=12,width_ft=3)]))
        model,_=ops.apply(model,command('delete',fireplace='fire:0'))
        model,_=ops.apply(model,command('add',wall='east',at=5,width_ft=3))
        refs=[f['id'] for f in model['buildings'][0]['fireplaces']]
        self.assertEqual(len(refs),len(set(refs))); self.assertIn('fire:1',refs)
        self.assertTrue(ops.preserves_room_geometry(command('update',fireplace='fire:1',fire={'on':True})))
        self.assertEqual(ops.normalization_buildings(command('add',wall='east'),model),{'demo'})

    def test_wall_move_ops_and_reassembly(self):
        model,_=ops.apply(house(),command('add',wall='east',at=13,width_ft=3))
        for to, state in [([20,8],'ghost'),([20,16],'settled')]:
            model,_=ops.apply(model,dict(op='move_joint',building='demo',joint='j2',to=to))
            self.assertEqual(model['buildings'][0]['fireplaces'][0].get('state'),state)
        rebuilt,_=bridge.assemble(bridge.flatten(model),previous=model)
        self.assertEqual(rebuilt['buildings'][0]['fireplaces'],model['buildings'][0]['fireplaces'])
        after,_=ops.apply(model,dict(op='delete',building='demo',id='fire:0'))
        self.assertEqual(after['buildings'][0]['fireplaces'],[])

    def test_invalid_stored_records_and_atomic_batch(self):
        model=house()
        model['buildings'][0]['fireplaces']=[dict(fp('east'),id='fire:0'),dict(fp(),id='fire:1',host=['bad'])]
        normalized,_=twin_model.normalize(model)
        self.assertEqual(normalized['buildings'][0]['fireplaces'][1]['state'],'ghost')
        for op in [command('add',wall='east',id={}),command('update',fireplace={}),dict(op='add_fireplace',wall='east')]:
            with self.subTest(op=op),self.assertRaises(ops.Refused):
                ops.apply(house(),dict(op='batch',ops=[op,command('add',wall='east')]))
        model=house(); saved=copy.deepcopy(model)
        with self.assertRaises(ops.Refused):
            ops.apply(model,dict(op='batch',ops=[command('add',wall='east'),command('update',fireplace='fire:0',at=0)]))
        self.assertEqual(model,saved)

    def test_http_history_and_argyle(self):
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store, agent_tools_v2 as agent
        with MemoryHouse(house(),persist=True):
            client=TestClient(main.app)
            for operation in [command('add',wall='east'),command('update',fireplace='fire:0',fire={'on':True}),command('delete',fireplace='fire:0')]:
                before=copy.deepcopy(twin_store.current_model()); prior=twin_store.current_id()
                response=client.post('/api/house/editor/op',headers=_people()['parent'],json={'op':operation})
                self.assertEqual(response.status_code,200,response.text)
                after=copy.deepcopy(twin_store.current_model())
                twin_store.revert(prior); self.assertEqual(twin_store.current_model(),before)
                twin_store.revert(response.json()['round']); self.assertEqual(twin_store.current_model(),after)
            result=agent.handle_house_design(dict(action='edit',edit=command('add',wall='east')),{'id':'tester','role':'parent'})
            self.assertEqual(result['status'],'ok',result)


if __name__ == '__main__': unittest.main()
